#!/usr/bin/env python3
"""
Editorial Motion v11 — TTS Synthesis, Whisper Forced Alignment & Off-Canvas Captions

Reads SCENES from a demo HTML file, optionally synthesizes per-scene voiceover
using edge-tts locked to the scene timeline, runs word-level forced alignment
via faster-whisper (fallback: openai-whisper), and outputs:
  - voiceover.wav   (timeline-locked 48kHz stereo master VO, when synthesized)
  - words.json      (quality_gate.md §4 contract: words[{w,t0,t1}] + beats[{text,anchorWord,offset,hold}])
  - narration.srt   (mandatory off-canvas SubRip captions, never burned onto canvas)
  - narration.vtt   (mandatory off-canvas WebVTT captions, never burned onto canvas)

NOTE FOR MONETIZED CHANNELS:
  edge-tts is an unofficial wrapper around Microsoft Edge's read-aloud endpoint intended
  for rapid drafts and testing only. For monetized production channels (and to avoid
  factory-voice sameness across channels), record human VO or use a licensed/local model
  (e.g. Chatterbox TTS) and pass it via --audio <voiceover.wav>.
"""
import argparse
import array
import asyncio
import json
import os
import re
import shutil
import subprocess
import sys
import tempfile
import wave
from pathlib import Path

STOPWORDS = {
    'yang', 'dan', 'di', 'ke', 'dari', 'pada', 'untuk', 'dengan', 'atau', 'ini', 'itu',
    'adalah', 'oleh', 'dalam', 'tidak', 'tak', 'bukan', 'juga', 'sudah', 'akan', 'bisa',
    'cuma', 'hanya', 'lebih', 'sebelum', 'sesudah', 'setelah', 'saat', 'kini', 'masih',
    'lalu', 'tapi', 'namun', 'karena', 'jika', 'kalau', 'mereka', 'dia', 'kami', 'kita',
    'beberapa', 'sebuah', 'tetap', 'mulai', 'sempat', 'punya', 'tersisa',
    'the', 'and', 'for', 'with', 'from', 'into', 'that', 'this', 'were', 'was', 'are',
    'has', 'had', 'not', 'but', 'its', 'his', 'her', 'their', 'about', 'after', 'before',
    'just', 'only', 'then', 'when', 'while', 'they', 'them', 'there', 'here'
}


def _extract_js_array_body(text: str, marker_re: str) -> str:
    """Return content inside `[...]` following `marker_re` using bracket depth tracking."""
    m = re.search(marker_re, text, re.S)
    if not m:
        return ''
    start = m.end()
    depth = 1
    in_str = None
    escaped = False
    i = start
    while i < len(text) and depth > 0:
        ch = text[i]
        if in_str:
            if escaped:
                escaped = False
            elif ch == '\\':
                escaped = True
            elif ch == in_str:
                in_str = None
        else:
            if ch in ("'", '"', '`'):
                in_str = ch
            elif ch == '[':
                depth += 1
            elif ch == ']':
                depth -= 1
                if depth == 0:
                    return text[start:i]
        i += 1
    return ''


def _split_top_level_objects(array_body: str) -> list[str]:
    """Split top-level `{...}` object literals inside a JS array body."""
    objs = []
    depth = 0
    in_str = None
    escaped = False
    obj_start = -1
    for i, ch in enumerate(array_body):
        if in_str:
            if escaped:
                escaped = False
            elif ch == '\\':
                escaped = True
            elif ch == in_str:
                in_str = None
            continue
        if ch in ("'", '"', '`'):
            in_str = ch
        elif ch == '{':
            if depth == 0:
                obj_start = i + 1
            depth += 1
        elif ch == '}':
            depth -= 1
            if depth == 0 and obj_start != -1:
                objs.append(array_body[obj_start:i])
                obj_start = -1
    return objs


def _extract_js_string(obj: str, key: str) -> str:
    """Extract a JS string property value (handles escaped quotes)."""
    pat = rf"\b{key}\s*:\s*(['\"`])((?:\\.|(?!\1).)*)\1"
    m = re.search(pat, obj, re.S)
    if not m:
        return ''
    raw = m.group(2)
    raw = raw.replace("\\'", "'").replace('\\"', '"').replace('\\n', ' ').replace('\\\\', '\\')
    return re.sub(r'\s+', ' ', raw).strip()


def _extract_js_number(obj: str, key: str, default: float = 0.0) -> float:
    m = re.search(rf"\b{key}\s*:\s*(-?[0-9]+(?:\.[0-9]+)?)", obj)
    return float(m.group(1)) if m else default


def parse_scenes_from_html(html_path: Path) -> list[dict]:
    """Read SCENES array ({id, start, dur, name, narration}) from a demo HTML file."""
    text = html_path.read_text(encoding='utf-8')
    body = _extract_js_array_body(text, r'const\s+SCENES\s*=\s*\[')
    if not body:
        raise ValueError(f'Could not find `const SCENES = [...]` in {html_path}')

    scenes = []
    running_start = 0.0
    for idx, obj in enumerate(_split_top_level_objects(body)):
        sc_id = int(_extract_js_number(obj, 'id', idx))
        dur = _extract_js_number(obj, 'dur', 0.0)
        start = _extract_js_number(obj, 'start', running_start)
        name = _extract_js_string(obj, 'name') or f'Scene {sc_id}'
        narration = _extract_js_string(obj, 'narration')
        scenes.append({
            'id': sc_id,
            'start': round(start, 3),
            'dur': round(dur, 3),
            'name': name,
            'narration': narration,
        })
        running_start = start + dur
    return scenes


def probe_audio_duration(audio_path: Path) -> float:
    res = subprocess.run(
        [
            'ffprobe', '-v', 'error',
            '-show_entries', 'format=duration',
            '-of', 'default=noprint_wrappers=1:nokey=1',
            str(audio_path),
        ],
        capture_output=True,
        text=True,
        check=False,
    )
    if res.returncode != 0 or not res.stdout.strip():
        return 0.0
    try:
        return float(res.stdout.strip())
    except ValueError:
        return 0.0


async def _synthesize_edge_tts_async(text: str, voice: str, rate: str, out_mp3: Path) -> None:
    import edge_tts  # type: ignore
    communicate = edge_tts.Communicate(text=text, voice=voice, rate=rate)
    await communicate.save(str(out_mp3))


def synthesize_clip(text: str, voice: str, rate: str, out_mp3: Path) -> None:
    try:
        asyncio.run(_synthesize_edge_tts_async(text, voice, rate, out_mp3))
        return
    except ImportError:
        pass

    cli = shutil.which('edge-tts')
    if cli:
        cmd = [cli, '--voice', voice, '--rate', rate, '--text', text, '--write-media', str(out_mp3)]
        res = subprocess.run(cmd, capture_output=True, text=True, check=False)
        if res.returncode == 0 and out_mp3.exists():
            return
        raise RuntimeError(f'edge-tts CLI failed: {res.stderr.strip()}')

    raise RuntimeError(
        'edge-tts is not installed. Run `pip install edge-tts` or pass --audio / --dry-run.'
    )


def build_timeline_voiceover(scenes: list[dict], out_dir: Path, voice: str, rate: str) -> Path:
    """Synthesize per-scene edge-tts audio and lock each clip to its scene start via FFmpeg."""
    clips_dir = out_dir / '_tts_clips'
    clips_dir.mkdir(parents=True, exist_ok=True)
    total_dur = max(0.5, sum(sc['dur'] for sc in scenes))

    placed_clips = []
    for sc in scenes:
        nar = sc['narration'].strip()
        if not nar:
            continue
        raw_mp3 = clips_dir / f"scene_{sc['id']:02d}.mp3"
        print(f"[TTS] Scene {sc['id']} ({sc['start']:.2f}s–{sc['start'] + sc['dur']:.2f}s): {nar}")
        synthesize_clip(nar, voice, rate, raw_mp3)

        clip_dur = probe_audio_duration(raw_mp3)
        budget = max(0.4, sc['dur'] - 0.12)
        tempo = 1.0
        if clip_dur > budget and budget > 0:
            needed = clip_dur / budget
            tempo = min(1.35, needed)
            if needed > 1.35:
                print(
                    f"[WARN] Scene {sc['id']} TTS ({clip_dur:.2f}s) exceeds budget ({budget:.2f}s); "
                    f"clamping atempo to 1.35x."
                )
        placed_clips.append({
            'scene_id': sc['id'],
            'path': raw_mp3,
            'start_ms': max(0, int(round(sc['start'] * 1000))),
            'tempo': tempo,
        })

    master_wav = out_dir / 'voiceover.wav'
    sample_rate = 48000
    channels = 2
    total_frames = max(1, int(round(total_dur * sample_rate)))
    mix_buf = [0] * (total_frames * channels)

    for clip in placed_clips:
        af_chain = ['aformat=sample_rates=48000:channel_layouts=stereo']
        if clip['tempo'] > 1.01:
            af_chain.append(f"atempo={clip['tempo']:.4f}")
        cmd = [
            'ffmpeg', '-nostdin', '-hide_banner', '-loglevel', 'error',
            '-i', str(clip['path']),
            '-af', ','.join(af_chain),
            '-f', 's16le', '-acodec', 'pcm_s16le', '-ar', str(sample_rate), '-ac', str(channels),
            'pipe:1',
        ]
        res = subprocess.run(cmd, capture_output=True, check=False)
        if res.returncode != 0:
            err_txt = res.stderr.decode('utf-8', 'ignore').strip()
            raise RuntimeError(f"FFmpeg decode failed for scene {clip['scene_id']}: {err_txt}")

        samples = array.array('h')
        samples.frombytes(res.stdout)
        if sys.byteorder == 'big':
            samples.byteswap()

        start_sample = int(round((clip['start_ms'] / 1000.0) * sample_rate)) * channels
        limit = min(len(samples), len(mix_buf) - start_sample)
        for i in range(max(0, limit)):
            mix_buf[start_sample + i] += samples[i]

    out_pcm = array.array('h', (max(-32768, min(32767, v)) for v in mix_buf))
    if sys.byteorder == 'big':
        out_pcm.byteswap()

    local_wav = Path(tempfile.gettempdir()) / f'editorial_vo_{os.getpid()}.wav'
    with wave.open(str(local_wav), 'wb') as wf:
        wf.setnchannels(channels)
        wf.setsampwidth(2)
        wf.setframerate(sample_rate)
        wf.writeframes(out_pcm.tobytes())

    shutil.copyfile(local_wav, master_wav)
    local_wav.unlink(missing_ok=True)
    print(f'[INFO] Assembled timeline-locked voiceover: {master_wav} ({total_dur:.2f}s)')
    return master_wav


def estimate_words_from_scenes(scenes: list[dict]) -> list[dict]:
    """Deterministic proportional word timestamps for --dry-run or Whisper-less fallback."""
    words = []
    for sc in scenes:
        nar = sc['narration'].strip()
        if not nar or sc['dur'] <= 0:
            continue
        tokens = nar.split()
        if not tokens:
            continue
        pad_start = sc['start'] + min(0.15, sc['dur'] * 0.05)
        span = max(0.2, sc['dur'] - min(0.30, sc['dur'] * 0.12))
        weights = [max(2, len(re.sub(r'[^\w]', '', tok))) for tok in tokens]
        total_w = sum(weights)
        cur = pad_start
        for tok, wgt in zip(tokens, weights):
            seg = span * (wgt / total_w)
            t0 = round(cur, 3)
            t1 = round(min(sc['start'] + sc['dur'], cur + seg * 0.92), 3)
            words.append({
                'w': tok,
                't0': t0,
                't1': max(t0 + 0.05, t1),
                'scene_id': sc['id'],
            })
            cur += seg
    return words


def assign_scene_id(t_mid: float, scenes: list[dict]) -> int:
    for sc in reversed(scenes):
        if t_mid >= sc['start'] - 0.05:
            return sc['id']
    return scenes[0]['id'] if scenes else 0


def decode_audio_16k_mono_f32(audio_path: Path):
    """Decode any audio file to 16kHz mono float32 numpy array via FFmpeg (avoids PyAV incompatibilities)."""
    import numpy as np  # type: ignore

    res = subprocess.run(
        [
            'ffmpeg', '-nostdin', '-hide_banner', '-loglevel', 'error',
            '-i', str(audio_path),
            '-ar', '16000', '-ac', '1', '-f', 'f32le', 'pipe:1',
        ],
        capture_output=True,
        check=False,
    )
    if res.returncode != 0:
        err = res.stderr.decode('utf-8', 'ignore').strip()
        raise RuntimeError(f'FFmpeg 16kHz decode failed for {audio_path}: {err}')
    return np.frombuffer(res.stdout, dtype=np.float32).copy()


def align_with_whisper(audio_path: Path, lang: str, model_size: str, scenes: list[dict]) -> tuple[str, list[dict]]:
    """Run word-level forced alignment via faster-whisper (preferred) or openai-whisper."""
    # 1. Preferred: faster-whisper
    try:
        from faster_whisper import WhisperModel  # type: ignore

        device = 'cpu'
        compute_type = 'int8'
        try:
            import ctranslate2  # type: ignore
            if ctranslate2.get_cuda_device_count() > 0:
                device = 'cuda'
                compute_type = 'float16'
        except Exception:
            pass

        audio_input = decode_audio_16k_mono_f32(audio_path)

        def _run_fw(dev: str, ctype: str) -> list[dict]:
            print(f'[ALIGN] Running faster-whisper ({model_size}, {dev}/{ctype}, lang={lang})...')
            model = WhisperModel(model_size, device=dev, compute_type=ctype)
            segments, _info = model.transcribe(
                audio_input,
                language=lang,
                word_timestamps=True,
                vad_filter=True,
            )
            out_words = []
            for seg in segments:
                for w in (seg.words or []):
                    tok = (w.word or '').strip()
                    if not tok:
                        continue
                    t0 = round(float(w.start), 3)
                    t1 = round(max(float(w.end), t0 + 0.05), 3)
                    out_words.append({
                        'w': tok,
                        't0': t0,
                        't1': t1,
                        'scene_id': assign_scene_id((t0 + t1) / 2.0, scenes),
                    })
            return out_words

        try:
            words = _run_fw(device, compute_type)
        except RuntimeError as cuda_err:
            if device == 'cuda':
                print(f'[WARN] faster-whisper CUDA failed ({cuda_err}); falling back to cpu/int8...')
                words = _run_fw('cpu', 'int8')
            else:
                raise
        return 'faster-whisper', words
    except ImportError:
        pass

    # 2. Fallback: openai-whisper
    try:
        import whisper  # type: ignore

        print(f'[ALIGN] Running openai-whisper ({model_size}, lang={lang})...')
        model = whisper.load_model(model_size)
        result = model.transcribe(str(audio_path), language=lang, word_timestamps=True)
        words = []
        for seg in result.get('segments', []):
            for w in seg.get('words', []):
                tok = (w.get('word') or '').strip()
                if not tok:
                    continue
                t0 = round(float(w.get('start', 0.0)), 3)
                t1 = round(max(float(w.get('end', t0 + 0.1)), t0 + 0.05), 3)
                words.append({
                    'w': tok,
                    't0': t0,
                    't1': t1,
                    'scene_id': assign_scene_id((t0 + t1) / 2.0, scenes),
                })
        return 'openai-whisper', words
    except ImportError:
        pass

    print(
        '[WARN] Neither faster-whisper nor openai-whisper is installed; '
        'falling back to proportional draft timing.'
    )
    return 'proportional-fallback', estimate_words_from_scenes(scenes)


def _clean_token(tok: str) -> str:
    return re.sub(r'^[^\w]+|[^\w]+$', '', tok)


def _anchor_score(tok: str) -> tuple[int, int]:
    clean = _clean_token(tok)
    if not clean:
        return (0, 0)
    low = clean.lower()
    if any(ch.isdigit() for ch in clean):
        return (4, len(clean))
    if clean[0].isupper() and low not in STOPWORDS:
        return (3, len(clean))
    if low not in STOPWORDS and len(clean) >= 4:
        return (2, len(clean))
    return (1, len(clean))


def build_beats(scenes: list[dict], words: list[dict]) -> list[dict]:
    """Build kinetic beat anchors matching quality_gate.md §4 (offset: -0.05, hold: 0.6, <=5 words)."""
    by_scene: dict[int, list[dict]] = {}
    for w in words:
        by_scene.setdefault(w.get('scene_id', 0), []).append(w)

    beats = []
    for sc in scenes:
        sc_words = by_scene.get(sc['id'], [])
        if not sc_words:
            continue

        best_idx = max(range(len(sc_words)), key=lambda i: _anchor_score(sc_words[i]['w']))
        anchor = sc_words[best_idx]
        anchor_clean = _clean_token(anchor['w']) or anchor['w']

        # Build concise <= 4-word kinetic label around anchor word
        start_i = max(0, best_idx - 1)
        end_i = min(len(sc_words), start_i + 3)
        phrase = ' '.join(_clean_token(w['w']) or w['w'] for w in sc_words[start_i:end_i]).strip()
        if not phrase:
            phrase = anchor_clean

        t_anchor = round(float(anchor['t0']), 3)
        t_in = round(max(sc['start'], t_anchor - 0.05), 3)
        beats.append({
            'scene_id': sc['id'],
            'text': phrase.upper(),
            'anchorWord': anchor_clean,
            't_anchor': t_anchor,
            't_in': t_in,
            'offset': -0.05,
            'hold': 0.6,
        })
    return beats


def _fmt_ts(sec: float, sep: str) -> str:
    sec = max(0.0, sec)
    ms_total = int(round(sec * 1000))
    hrs, rem = divmod(ms_total, 3_600_000)
    mins, rem = divmod(rem, 60_000)
    secs, ms = divmod(rem, 1000)
    return f'{hrs:02d}:{mins:02d}:{secs:02d}{sep}{ms:03d}'


def _wrap_caption(text: str, width: int = 42) -> str:
    words = text.split()
    lines, cur = [], []
    for w in words:
        candidate = ' '.join(cur + [w])
        if cur and len(candidate) > width:
            lines.append(' '.join(cur))
            cur = [w]
        else:
            cur.append(w)
    if cur:
        lines.append(' '.join(cur))
    return '\n'.join(lines)


def build_caption_cues(scenes: list[dict], words: list[dict]) -> list[dict]:
    """Generate clean off-canvas subtitle cues from full spoken narration + aligned timings."""
    by_scene: dict[int, list[dict]] = {}
    for w in words:
        by_scene.setdefault(w.get('scene_id', 0), []).append(w)

    cues = []
    prev_end = 0.0
    for sc in scenes:
        nar = sc['narration'].strip()
        if not nar:
            continue
        sc_words = by_scene.get(sc['id'], [])
        if sc_words:
            t0 = max(prev_end, min(sc['start'] + sc['dur'] - 0.2, sc_words[0]['t0']))
            t1 = min(sc['start'] + sc['dur'], max(t0 + 0.5, sc_words[-1]['t1'] + 0.12))
        else:
            t0 = max(prev_end, sc['start'])
            t1 = max(t0 + 0.5, sc['start'] + sc['dur'] - 0.05)
        cues.append({
            'index': len(cues) + 1,
            'start': round(t0, 3),
            'end': round(t1, 3),
            'text': _wrap_caption(nar, width=42),
        })
        prev_end = t1
    return cues


def write_srt(cues: list[dict], out_path: Path) -> None:
    blocks = []
    for c in cues:
        blocks.append(
            f"{c['index']}\n"
            f"{_fmt_ts(c['start'], ',')} --> {_fmt_ts(c['end'], ',')}\n"
            f"{c['text']}\n"
        )
    out_path.write_text('\n'.join(blocks), encoding='utf-8')


def write_vtt(cues: list[dict], out_path: Path) -> None:
    blocks = ['WEBVTT\n']
    for c in cues:
        blocks.append(
            f"{_fmt_ts(c['start'], '.')} --> {_fmt_ts(c['end'], '.')}\n"
            f"{c['text']}\n"
        )
    out_path.write_text('\n'.join(blocks), encoding='utf-8')


def main() -> int:
    parser = argparse.ArgumentParser(
        description='Synthesize TTS narration, run Whisper forced alignment, and emit words.json + .srt/.vtt.'
    )
    parser.add_argument('--demo', required=True, help='Path to demo HTML file containing SCENES')
    parser.add_argument('--out-dir', default=None, help='Output directory (default: ./align_out/<demo_stem>)')
    parser.add_argument('--voice', default='id-ID-ArdiNeural', help='edge-tts voice (default: id-ID-ArdiNeural)')
    parser.add_argument('--rate', default='+0%', help='edge-tts speaking rate (default: +0%%)')
    parser.add_argument('--lang', default='id', help='Whisper language code (default: id)')
    parser.add_argument('--whisper-model', default='base', help='Whisper model size (default: base)')
    parser.add_argument('--audio', default=None, help='Existing voiceover audio (.wav/.mp3) to skip TTS synthesis')
    parser.add_argument('--dry-run', action='store_true', help='Skip TTS/Whisper and generate synthetic alignment')
    args = parser.parse_args()

    demo_path = Path(args.demo).resolve()
    if not demo_path.exists():
        print(f'[ERROR] Demo file not found: {demo_path}', file=sys.stderr)
        return 1

    out_dir = Path(args.out_dir).resolve() if args.out_dir else (Path.cwd() / 'align_out' / demo_path.stem)
    out_dir.mkdir(parents=True, exist_ok=True)

    scenes = parse_scenes_from_html(demo_path)
    total_dur = round(sum(sc['dur'] for sc in scenes), 3)
    print(f'[INFO] Parsed {len(scenes)} scenes from {demo_path.name} (total {total_dur:.2f}s)')

    audio_path: Path | None = None
    if args.dry_run:
        engine_name = 'dry-run'
        words = estimate_words_from_scenes(scenes)
        print(f'[DRY-RUN] Generated {len(words)} synthetic word timestamps.')
    else:
        if args.audio:
            audio_path = Path(args.audio).resolve()
            if not audio_path.exists():
                print(f'[ERROR] Specified --audio file not found: {audio_path}', file=sys.stderr)
                return 1
            print(f'[INFO] Using existing audio: {audio_path}')
        else:
            audio_path = build_timeline_voiceover(scenes, out_dir, args.voice, args.rate)

        engine_name, words = align_with_whisper(audio_path, args.lang, args.whisper_model, scenes)
        print(f'[INFO] Aligned {len(words)} words via {engine_name}')

    beats = build_beats(scenes, words)
    cues = build_caption_cues(scenes, words)

    words_payload = {
        'version': '11.0',
        'demo': demo_path.name,
        'audio': audio_path.name if audio_path else None,
        'voice': None if (args.audio or args.dry_run) else args.voice,
        'alignment_engine': engine_name,
        'total_dur': total_dur,
        'words': [{'w': w['w'], 't0': w['t0'], 't1': w['t1']} for w in words],
        'beats': beats,
        'scenes': scenes,
    }

    words_json = out_dir / 'words.json'
    srt_path = out_dir / 'narration.srt'
    vtt_path = out_dir / 'narration.vtt'

    words_json.write_text(json.dumps(words_payload, indent=2, ensure_ascii=False) + '\n', encoding='utf-8')
    write_srt(cues, srt_path)
    write_vtt(cues, vtt_path)

    print(f'[DONE] Wrote {words_json}')
    print(f'[DONE] Wrote {srt_path} ({len(cues)} cues, off-canvas sidecar)')
    print(f'[DONE] Wrote {vtt_path} ({len(cues)} cues, off-canvas sidecar)')
    return 0


if __name__ == '__main__':
    raise SystemExit(main())
