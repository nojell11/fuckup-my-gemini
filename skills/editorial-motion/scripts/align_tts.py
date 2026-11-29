#!/usr/bin/env python3
"""
Editorial Motion v12 — Audio-First TTS Synthesis, Whisper Forced Alignment & timing.json

Audio-first workflow:
  script.json (or demo HTML) -> TTS (Kokoro primary / Chatterbox expressive / Edge draft)
  -> natural-speed voiceover.wav (ZERO atempo speed-up)
  -> Whisper word-level forced alignment
  -> timing.json (natural per-scene clip_dur + breath_pause, words[], anchorWord, pacing warnings)
  -> words.json + off-canvas narration.srt / narration.vtt

TTS Engine Policy:
  - kokoro     (default): Local neural TTS via official `kokoro` library (Apache 2.0)
  - chatterbox (optional): Local expressive TTS via `chatterbox-tts` (MIT; PerTh watermarked output)
  - edge       (drafts only): Unofficial Microsoft Edge read-aloud wrapper for fast drafts
  - omnivoice  (FORBIDDEN): Non-commercial CC-BY-NC weights — rejected by policy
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
    # English
    'the', 'and', 'for', 'with', 'from', 'into', 'onto', 'over', 'under', 'that', 'this',
    'these', 'those', 'were', 'was', 'are', 'has', 'had', 'have', 'not', 'but', 'its',
    'his', 'her', 'their', 'our', 'your', 'they', 'them', 'she', 'him', 'about', 'after',
    'before', 'during', 'since', 'until', 'just', 'only', 'then', 'when', 'while', 'where',
    'there', 'here', 'what', 'who', 'which', 'than', 'also', 'even', 'very', 'could', 'would',
    # Indonesian (secondary)
    'yang', 'dan', 'di', 'ke', 'dari', 'pada', 'untuk', 'dengan', 'atau', 'ini', 'itu',
    'adalah', 'oleh', 'dalam', 'tidak', 'tak', 'bukan', 'juga', 'sudah', 'akan', 'bisa',
    'cuma', 'hanya', 'lebih', 'sebelum', 'sesudah', 'setelah', 'saat', 'kini', 'masih',
    'lalu', 'tapi', 'namun', 'karena', 'jika', 'kalau', 'mereka', 'dia', 'kami', 'kita',
    'beberapa', 'sebuah', 'tetap', 'mulai', 'sempat', 'punya', 'tersisa',
}

DEFAULT_VOICES = {
    'kokoro': 'bm_george',
    'chatterbox': 'default',
    'edge': 'en-US-AndrewNeural',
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
    """Extract a JS string property value (handles escaped quotes, double quotes, and template literals)."""
    m = re.search(rf"\b{re.escape(key)}\s*:\s*(['\"`])", obj)
    if not m:
        return ''
    quote = m.group(1)
    i = m.end()
    buf = []
    escaped = False
    while i < len(obj):
        ch = obj[i]
        if escaped:
            mapping = {'n': ' ', 'r': ' ', 't': ' ', "'": "'", '"': '"', '`': '`', '\\': '\\'}
            buf.append(mapping.get(ch, ch))
            escaped = False
        elif ch == '\\':
            escaped = True
        elif ch == quote:
            return re.sub(r'\s+', ' ', ''.join(buf)).strip()
        else:
            buf.append(ch)
        i += 1
    return ''


def _extract_js_number(obj: str, key: str, default: float = 0.0) -> float:
    m = re.search(rf"\b{key}\s*:\s*(-?[0-9]+(?:\.[0-9]+)?)", obj)
    return float(m.group(1)) if m else default


def parse_scenes_from_html(html_path: Path) -> list[dict]:
    """Read SCENES array ({id, start, dur, name, narration, narration_spoken}) from a demo HTML file."""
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
        narration_spoken = _extract_js_string(obj, 'narration_spoken') or narration
        scenes.append({
            'id': sc_id,
            'start': round(start, 3),
            'dur': round(dur, 3),
            'planned_start': round(start, 3),
            'planned_dur': round(dur, 3),
            'name': name,
            'narration': narration,
            'narration_spoken': narration_spoken,
            'on_screen': [],
        })
        running_start = start + dur
    return scenes


def parse_scenes_from_script_json(script_path: Path) -> list[dict]:
    """Read single-source-of-truth script.json ({scenes: [{id, narration, narration_spoken, on_screen}]})."""
    data = json.loads(script_path.read_text(encoding='utf-8'))
    raw_scenes = data.get('scenes') if isinstance(data, dict) else data
    if not isinstance(raw_scenes, list) or not raw_scenes:
        raise ValueError(f'No scenes[] found in {script_path}')

    scenes = []
    running_start = 0.0
    for idx, sc in enumerate(raw_scenes):
        sc_id = int(sc.get('id', idx))
        planned_dur = float(sc.get('dur', 0.0))
        planned_start = float(sc.get('start', running_start))
        narration = str(sc.get('narration') or '').strip()
        narration_spoken = str(sc.get('narration_spoken') or narration).strip()
        scenes.append({
            'id': sc_id,
            'start': round(planned_start, 3),
            'dur': round(planned_dur, 3),
            'planned_start': round(planned_start, 3),
            'planned_dur': round(planned_dur, 3),
            'name': str(sc.get('name') or f'Scene {sc_id}'),
            'narration': narration,
            'narration_spoken': narration_spoken,
            'on_screen': list(sc.get('on_screen') or []),
        })
        running_start = planned_start + planned_dur
    return scenes


def apply_pronunciation_overrides(text: str, overrides: dict[str, str] | None) -> str:
    """Apply channel-bible pronunciation_overrides safely (longer keys first, whole-token boundaries)."""
    if not text or not overrides:
        return text
    out = text
    for src, spoken in sorted(overrides.items(), key=lambda kv: len(kv[0]), reverse=True):
        if not src:
            continue
        pat = re.compile(rf'(?<![A-Za-z0-9]){re.escape(src)}(?![A-Za-z0-9])')
        out = pat.sub(str(spoken), out)
    return out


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


# ============================================================================
# TTS Engine Abstraction: kokoro (default) | chatterbox | edge (drafts only)
# ============================================================================

def _kokoro_lang_code(lang: str, voice: str) -> str:
    """Map language + Kokoro voice prefix ('a'=American, 'b'=British) to KPipeline lang_code."""
    if lang.startswith('en'):
        prefix = (voice or '')[:1].lower()
        return 'b' if prefix == 'b' else 'a'
    return lang[:1].lower()


def _write_float32_wav(samples, sample_rate: int, out_wav: Path) -> None:
    import numpy as np  # type: ignore

    arr = np.asarray(samples, dtype=np.float32).reshape(-1)
    if arr.size == 0:
        raise RuntimeError('TTS engine produced empty audio buffer.')
    clipped = np.clip(arr, -1.0, 1.0)
    pcm16 = (clipped * 32767.0).astype('<i2')
    with wave.open(str(out_wav), 'wb') as wf:
        wf.setnchannels(1)
        wf.setsampwidth(2)
        wf.setframerate(sample_rate)
        wf.writeframes(pcm16.tobytes())


class TTSSynthesizer:
    """Unified TTS synthesizer abstraction for kokoro, chatterbox, and edge."""

    def __init__(
        self,
        engine: str,
        voice: str,
        lang: str = 'en',
        speed: float = 1.0,
        ref_audio: str | None = None,
    ):
        self.engine = engine.strip().lower()
        if self.engine == 'omnivoice':
            raise ValueError(
                'Engine "omnivoice" is forbidden by policy (CC-BY-NC non-commercial model weights). '
                'Use --engine kokoro (Apache 2.0) or --engine chatterbox (MIT).'
            )
        if self.engine not in ('kokoro', 'chatterbox', 'edge'):
            raise ValueError(f'Unsupported TTS engine: {engine!r} (choose kokoro, chatterbox, or edge)')

        self.voice = voice or DEFAULT_VOICES[self.engine]
        self.lang = lang
        self.speed = float(speed)
        self.ref_audio = ref_audio
        self._kokoro_pipe = None
        self._chatterbox_model = None

    def _ensure_kokoro(self):
        if self._kokoro_pipe is None:
            from kokoro import KPipeline  # type: ignore
            lcode = _kokoro_lang_code(self.lang, self.voice)
            print(f'[TTS] Initializing Kokoro KPipeline (lang_code={lcode!r}, voice={self.voice!r}, speed={self.speed})...')
            self._kokoro_pipe = KPipeline(lang_code=lcode)
        return self._kokoro_pipe

    def _ensure_chatterbox(self):
        if self._chatterbox_model is None:
            import torch  # type: ignore
            from chatterbox.tts import ChatterboxTTS  # type: ignore
            device = 'cuda' if torch.cuda.is_available() else 'cpu'
            print(f'[TTS] Initializing ChatterboxTTS on {device} (MIT license; output carries PerTh watermark)...')
            self._chatterbox_model = ChatterboxTTS.from_pretrained(device=device)
        return self._chatterbox_model

    def synthesize(self, text: str, out_path: Path) -> Path:
        if self.engine == 'kokoro':
            import numpy as np  # type: ignore

            pipe = self._ensure_kokoro()
            chunks = []
            for _gs, _ps, audio in pipe(text, voice=self.voice, speed=self.speed):
                if audio is not None and len(audio) > 0:
                    chunks.append(np.asarray(audio, dtype=np.float32))
            if not chunks:
                raise RuntimeError(f'Kokoro returned zero audio frames for text: {text!r}')
            full = np.concatenate(chunks)
            wav_path = out_path.with_suffix('.wav')
            _write_float32_wav(full, 24000, wav_path)
            return wav_path

        if self.engine == 'chatterbox':
            import numpy as np  # type: ignore

            model = self._ensure_chatterbox()
            kwargs = {}
            if self.ref_audio:
                kwargs['audio_prompt_path'] = str(Path(self.ref_audio).resolve())
            wav_tensor = model.generate(text, **kwargs)
            arr = wav_tensor.detach().cpu().numpy().reshape(-1)
            wav_path = out_path.with_suffix('.wav')
            _write_float32_wav(arr, int(getattr(model, 'sr', 24000)), wav_path)
            return wav_path

        # Draft-only: edge-tts
        mp3_path = out_path.with_suffix('.mp3')
        pct = int(round((self.speed - 1.0) * 100))
        rate_str = f'{pct:+d}%'
        self._synthesize_edge(text, self.voice, rate_str, mp3_path)
        return mp3_path

    @staticmethod
    def _synthesize_edge(text: str, voice: str, rate: str, out_mp3: Path) -> None:
        async def _run():
            import edge_tts  # type: ignore
            comm = edge_tts.Communicate(text=text, voice=voice, rate=rate)
            await comm.save(str(out_mp3))

        try:
            asyncio.run(_run())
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

        raise RuntimeError('edge-tts is not installed. Run `pip install edge-tts` or use --engine kokoro.')


def build_natural_voiceover(
    scenes: list[dict],
    out_dir: Path,
    synth: TTSSynthesizer,
    breath_pause: float = 0.35,
    pronunciation_overrides: dict[str, str] | None = None,
) -> tuple[Path, list[dict]]:
    """Synthesize per-scene clips at 1.0x natural speed (ZERO atempo!) and assemble natural timeline WAV.

    Returns (master_wav_path, updated_scenes_with_natural_timing).
    """
    clips_dir = out_dir / '_tts_clips'
    clips_dir.mkdir(parents=True, exist_ok=True)

    placed_clips = []
    cursor = 0.0
    updated_scenes = []

    for sc in scenes:
        sc_copy = dict(sc)
        nar_display = sc_copy['narration'].strip()
        nar_spoken = apply_pronunciation_overrides(
            (sc_copy.get('narration_spoken') or nar_display).strip(),
            pronunciation_overrides,
        )
        sc_copy['narration_spoken'] = nar_spoken

        if not nar_spoken:
            dur = max(1.5, float(sc_copy.get('planned_dur') or sc_copy.get('dur') or 1.5))
            sc_copy['start'] = round(cursor, 3)
            sc_copy['clip_dur'] = 0.0
            sc_copy['breath_pause'] = 0.0
            sc_copy['dur'] = round(dur, 3)
            sc_copy['delta_s'] = round(dur - float(sc_copy.get('planned_dur') or 0.0), 3)
            cursor += dur
            updated_scenes.append(sc_copy)
            continue

        clip_stem = clips_dir / f"scene_{sc_copy['id']:02d}"
        print(f"[TTS:{synth.engine}] Scene {sc_copy['id']}: {nar_spoken}")
        clip_file = synth.synthesize(nar_spoken, clip_stem)
        clip_dur = probe_audio_duration(clip_file)
        if clip_dur <= 0:
            raise RuntimeError(f"Synthesized clip for scene {sc_copy['id']} has zero duration: {clip_file}")

        pause = round(max(0.0, float(breath_pause)), 3)
        nat_dur = round(clip_dur + pause, 3)
        sc_copy['start'] = round(cursor, 3)
        sc_copy['clip_dur'] = round(clip_dur, 3)
        sc_copy['breath_pause'] = pause
        sc_copy['dur'] = nat_dur
        planned = float(sc_copy.get('planned_dur') or 0.0)
        sc_copy['delta_s'] = round(nat_dur - planned, 3) if planned > 0 else 0.0

        placed_clips.append({
            'scene_id': sc_copy['id'],
            'path': clip_file,
            'start_s': cursor,
        })
        cursor += nat_dur
        updated_scenes.append(sc_copy)

    total_dur = max(0.5, round(cursor, 3))
    master_wav = out_dir / 'voiceover.wav'
    sample_rate = 48000
    channels = 2
    total_frames = max(1, int(round(total_dur * sample_rate)))
    mix_buf = [0] * (total_frames * channels)

    for clip in placed_clips:
        cmd = [
            'ffmpeg', '-nostdin', '-hide_banner', '-loglevel', 'error',
            '-i', str(clip['path']),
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

        start_sample = int(round(clip['start_s'] * sample_rate)) * channels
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
    print(f'[INFO] Assembled natural-speed voiceover (zero atempo): {master_wav} ({total_dur:.2f}s)')
    return master_wav, updated_scenes


def evaluate_pacing(
    scenes: list[dict],
    lang: str = 'en',
    min_scene_dur: float = 2.5,
    max_scene_dur: float = 6.5,
) -> list[dict]:
    """Compute actual words/sec and emit pacing warnings when scenes are too long/short (never speed up audio)."""
    min_wps, max_wps = (1.8, 2.6) if lang == 'id' else (2.1, 2.8)
    warnings = []
    for sc in scenes:
        nar = sc['narration'].strip()
        wc = len(nar.split()) if nar else 0
        clip_dur = float(sc.get('clip_dur') or 0.0)
        breath = float(sc.get('breath_pause') or 0.0)
        nat_dur = float(sc.get('dur') or 0.0)
        planned = float(sc.get('planned_dur') or 0.0)
        actual_wps = round(wc / clip_dur, 2) if (wc > 0 and clip_dur > 0) else 0.0
        sc['word_count'] = wc
        sc['actual_wps'] = actual_wps

        if wc == 0:
            if nat_dur < 1.5:
                msg = f"Scene {sc['id']} silent beat ({nat_dur:.2f}s) < 1.50s — lengthen pause."
                print(f'[PACING WARN] {msg}')
                warnings.append({'scene_id': sc['id'], 'severity': 'too_short', 'message': msg})
            continue

        if nat_dur > max_scene_dur:
            msg = (
                f"Scene {sc['id']} too long ({nat_dur:.2f}s = {clip_dur:.2f}s clip + {breath:.2f}s breath > {max_scene_dur:.2f}s) "
                f"— trim narration or split into 2 scenes; never speed up audio."
            )
            print(f'[PACING WARN] {msg}')
            warnings.append({
                'scene_id': sc['id'],
                'severity': 'too_long',
                'clip_dur': clip_dur,
                'breath_pause': breath,
                'natural_dur': nat_dur,
                'limit': max_scene_dur,
                'message': msg,
            })
        elif nat_dur < min_scene_dur:
            msg = (
                f"Scene {sc['id']} too short ({nat_dur:.2f}s < {min_scene_dur:.2f}s) "
                f"— add factual context or merge with an adjacent scene."
            )
            print(f'[PACING WARN] {msg}')
            warnings.append({
                'scene_id': sc['id'],
                'severity': 'too_short',
                'clip_dur': clip_dur,
                'breath_pause': breath,
                'natural_dur': nat_dur,
                'limit': min_scene_dur,
                'message': msg,
            })

        if actual_wps and not (min_wps <= actual_wps <= max_wps):
            msg = (
                f"Scene {sc['id']} actual speaking rate {actual_wps:.2f} w/s ({wc}w / {clip_dur:.2f}s) "
                f"outside {min_wps}-{max_wps} w/s target — adjust script phrasing/punctuation."
            )
            print(f'[PACING WARN] {msg}')
            warnings.append({
                'scene_id': sc['id'],
                'severity': 'rate_out_of_range',
                'word_count': wc,
                'clip_dur': clip_dur,
                'actual_wps': actual_wps,
                'target_range': [min_wps, max_wps],
                'message': msg,
            })

        if planned > 0 and abs(nat_dur - planned) > 0.75:
            msg = (
                f"Scene {sc['id']} natural dur ({nat_dur:.2f}s) differs from handwritten dur ({planned:.2f}s) "
                f"by {nat_dur - planned:+.2f}s — update scene dur from timing.json or trim script."
            )
            print(f'[PACING WARN] {msg}')
            warnings.append({
                'scene_id': sc['id'],
                'severity': 'drift_from_planned',
                'natural_dur': nat_dur,
                'planned_dur': planned,
                'delta_s': round(nat_dur - planned, 3),
                'message': msg,
            })

    return warnings


def estimate_scenes_and_words_dry_run(
    scenes: list[dict],
    lang: str = 'en',
    breath_pause: float = 0.35,
) -> tuple[list[dict], list[dict]]:
    """Deterministic natural-rate dry-run estimate (~2.45 w/s EN, ~2.2 w/s ID) + breath pause."""
    target_wps = 2.2 if lang == 'id' else 2.45
    cursor = 0.0
    updated_scenes = []
    words = []
    for sc in scenes:
        sc_copy = dict(sc)
        nar = sc_copy['narration'].strip()
        tokens = nar.split() if nar else []
        planned = float(sc_copy.get('planned_dur') or sc_copy.get('dur') or 0.0)
        if not tokens:
            dur = max(1.5, planned or 1.5)
            sc_copy['start'] = round(cursor, 3)
            sc_copy['clip_dur'] = 0.0
            sc_copy['breath_pause'] = 0.0
            sc_copy['dur'] = round(dur, 3)
            sc_copy['delta_s'] = round(dur - planned, 3) if planned > 0 else 0.0
            cursor += dur
            updated_scenes.append(sc_copy)
            continue

        clip_dur = round(max(0.8, len(tokens) / target_wps), 3)
        pause = round(max(0.0, breath_pause), 3)
        nat_dur = round(clip_dur + pause, 3)
        sc_copy['start'] = round(cursor, 3)
        sc_copy['clip_dur'] = clip_dur
        sc_copy['breath_pause'] = pause
        sc_copy['dur'] = nat_dur
        sc_copy['delta_s'] = round(nat_dur - planned, 3) if planned > 0 else 0.0

        weights = [max(2, len(re.sub(r'[^\w]', '', tok))) for tok in tokens]
        total_w = sum(weights)
        w_cur = cursor
        for tok, wgt in zip(tokens, weights):
            seg = clip_dur * (wgt / total_w)
            t0 = round(w_cur, 3)
            t1 = round(min(cursor + clip_dur, w_cur + seg * 0.92), 3)
            words.append({
                'w': tok,
                't0': t0,
                't1': max(t0 + 0.05, t1),
                'scene_id': sc_copy['id'],
            })
            w_cur += seg

        cursor += nat_dur
        updated_scenes.append(sc_copy)

    return updated_scenes, words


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
    _, est_words = estimate_scenes_and_words_dry_run(scenes, lang=lang)
    return 'proportional-fallback', est_words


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


def build_beats_and_attach(scenes: list[dict], words: list[dict]) -> list[dict]:
    """Build kinetic beat anchors (offset: -0.05, hold: 0.6) and attach per-scene words & anchorWord."""
    by_scene: dict[int, list[dict]] = {}
    for w in words:
        by_scene.setdefault(w.get('scene_id', 0), []).append(w)

    beats = []
    for sc in scenes:
        sc_words = by_scene.get(sc['id'], [])
        sc['words'] = [{'w': w['w'], 't0': w['t0'], 't1': w['t1']} for w in sc_words]
        if not sc_words:
            sc['anchorWord'] = None
            continue

        best_idx = max(range(len(sc_words)), key=lambda i: _anchor_score(sc_words[i]['w']))
        anchor = sc_words[best_idx]
        anchor_clean = _clean_token(anchor['w']) or anchor['w']

        start_i = max(0, best_idx - 1)
        end_i = min(len(sc_words), start_i + 3)
        phrase = ' '.join(_clean_token(w['w']) or w['w'] for w in sc_words[start_i:end_i]).strip()
        if not phrase:
            phrase = anchor_clean

        t_anchor = round(float(anchor['t0']), 3)
        t_in = round(max(sc['start'], t_anchor - 0.05), 3)
        beat = {
            'scene_id': sc['id'],
            'text': phrase.upper(),
            'anchorWord': anchor_clean,
            't_anchor': t_anchor,
            't_in': t_in,
            'offset': -0.05,
            'hold': 0.6,
        }
        sc['anchorWord'] = anchor_clean
        sc['t_anchor'] = t_anchor
        sc['t_in'] = t_in
        sc['offset'] = -0.05
        sc['hold'] = 0.6
        beats.append(beat)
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
    """Generate clean off-canvas subtitle cues from viewer-facing `narration` + aligned timings."""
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
        description='Audio-first TTS synthesis (Kokoro/Chatterbox/Edge), Whisper forced alignment, and timing.json emission.'
    )
    src_group = parser.add_mutually_exclusive_group(required=True)
    src_group.add_argument('--script', default=None, help='Path to single-source-of-truth script.json (preferred)')
    src_group.add_argument('--demo', default=None, help='Path to demo HTML file containing SCENES')
    parser.add_argument('--out-dir', default=None, help='Output directory (default: ./align_out/<stem>)')
    parser.add_argument('--engine', default='kokoro', help='TTS engine: kokoro (default) | chatterbox | edge (draft only)')
    parser.add_argument('--voice', default=None, help='Voice ID (default: bm_george for kokoro, default for chatterbox, en-US-AndrewNeural for edge)')
    parser.add_argument('--speed', type=float, default=1.0, help='Base TTS speaking speed (default: 1.0; no post-hoc atempo allowed)')
    parser.add_argument('--lang', default='en', help='Language code (default: en; secondary: id)')
    parser.add_argument('--breath-pause', type=float, default=0.35, help='Natural breath pause in seconds after each scene clip (default: 0.35)')
    parser.add_argument('--min-scene-dur', type=float, default=2.5, help='Minimum natural scene duration before pacing warning (default: 2.5)')
    parser.add_argument('--max-scene-dur', type=float, default=6.5, help='Maximum natural scene duration before pacing warning (default: 6.5)')
    parser.add_argument('--whisper-model', default='base', help='Whisper model size (default: base)')
    parser.add_argument('--ref-audio', default=None, help='Optional licensed/consented reference audio for Chatterbox voice conditioning')
    parser.add_argument('--channel-bible', default=None, help='Optional Channel Bible JSON (loads voice_profile defaults + pronunciation_overrides)')
    parser.add_argument('--audio', default=None, help='Existing voiceover audio (.wav/.mp3) to skip TTS synthesis')
    parser.add_argument('--dry-run', action='store_true', help='Skip TTS/Whisper and generate deterministic natural-rate timing.json')
    args = parser.parse_args()

    # Load optional Channel Bible voice_profile & pronunciation_overrides
    overrides: dict[str, str] = {}
    if args.channel_bible:
        bible_path = Path(args.channel_bible).resolve()
        if not bible_path.exists():
            print(f'[ERROR] Channel bible not found: {bible_path}', file=sys.stderr)
            return 1
        bible = json.loads(bible_path.read_text(encoding='utf-8'))
        vp = bible.get('voice_profile') or {}
        if isinstance(vp, dict):
            if args.engine == 'kokoro' and vp.get('engine'):
                args.engine = str(vp['engine'])
            if args.voice is None and vp.get('voice_id'):
                args.voice = str(vp['voice_id'])
            if args.speed == 1.0 and vp.get('speed') is not None:
                args.speed = float(vp['speed'])
            if isinstance(vp.get('pronunciation_overrides'), dict):
                overrides = {str(k): str(v) for k, v in vp['pronunciation_overrides'].items()}

    engine = args.engine.strip().lower()
    if engine == 'omnivoice':
        print('[ERROR] Engine "omnivoice" is forbidden (CC-BY-NC non-commercial weights). Use kokoro or chatterbox.', file=sys.stderr)
        return 1
    if engine not in ('kokoro', 'chatterbox', 'edge'):
        print(f'[ERROR] Unsupported --engine {engine!r} (choose kokoro, chatterbox, or edge)', file=sys.stderr)
        return 1

    voice = args.voice or DEFAULT_VOICES[engine]

    source_path = Path(args.script or args.demo).resolve()
    if not source_path.exists():
        print(f'[ERROR] Source file not found: {source_path}', file=sys.stderr)
        return 1

    stem = source_path.stem
    if stem.endswith('.script'):
        stem = stem[:-7]
    out_dir = Path(args.out_dir).resolve() if args.out_dir else (Path.cwd() / 'align_out' / stem)
    out_dir.mkdir(parents=True, exist_ok=True)

    if args.script:
        scenes = parse_scenes_from_script_json(source_path)
    else:
        scenes = parse_scenes_from_html(source_path)

    planned_total = round(sum(sc['planned_dur'] for sc in scenes), 3)
    print(f'[INFO] Parsed {len(scenes)} scenes from {source_path.name} (planned={planned_total:.2f}s, lang={args.lang}, engine={engine}, voice={voice})')

    audio_path: Path | None = None
    if args.dry_run:
        engine_name = 'dry-run'
        scenes, words = estimate_scenes_and_words_dry_run(scenes, lang=args.lang, breath_pause=args.breath_pause)
        print(f'[DRY-RUN] Generated {len(words)} natural-rate word timestamps (zero atempo).')
    else:
        if args.audio:
            audio_path = Path(args.audio).resolve()
            if not audio_path.exists():
                print(f'[ERROR] Specified --audio file not found: {audio_path}', file=sys.stderr)
                return 1
            print(f'[INFO] Using existing audio: {audio_path}')
            engine_name, words = align_with_whisper(audio_path, args.lang, args.whisper_model, scenes)
            # Infer natural clip_dur from aligned words when external audio is supplied
            by_sc: dict[int, list[dict]] = {}
            for w in words:
                by_sc.setdefault(w['scene_id'], []).append(w)
            for sc in scenes:
                sw = by_sc.get(sc['id'], [])
                if sw:
                    sc['clip_dur'] = round(max(0.2, sw[-1]['t1'] - sw[0]['t0']), 3)
                    sc['breath_pause'] = round(max(0.0, sc['dur'] - sc['clip_dur']), 3)
                else:
                    sc['clip_dur'] = 0.0
                    sc['breath_pause'] = 0.0
        else:
            synth = TTSSynthesizer(
                engine=engine,
                voice=voice,
                lang=args.lang,
                speed=args.speed,
                ref_audio=args.ref_audio,
            )
            audio_path, scenes = build_natural_voiceover(
                scenes,
                out_dir,
                synth,
                breath_pause=args.breath_pause,
                pronunciation_overrides=overrides,
            )
            engine_name, words = align_with_whisper(audio_path, args.lang, args.whisper_model, scenes)
        print(f'[INFO] Aligned {len(words)} words via {engine_name}')

    total_dur = round(sum(sc['dur'] for sc in scenes), 3)
    pacing_warnings = evaluate_pacing(
        scenes,
        lang=args.lang,
        min_scene_dur=args.min_scene_dur,
        max_scene_dur=args.max_scene_dur,
    )
    beats = build_beats_and_attach(scenes, words)
    cues = build_caption_cues(scenes, words)

    timing_payload = {
        'version': '12.0',
        'source': source_path.name,
        'audio': audio_path.name if audio_path else None,
        'engine': None if (args.audio or args.dry_run) else engine,
        'voice': None if (args.audio or args.dry_run) else voice,
        'speed': args.speed,
        'lang': args.lang,
        'alignment_engine': engine_name,
        'time_stretch_applied': False,
        'breath_pause_s': round(args.breath_pause, 3),
        'pacing_bounds_s': {'min': args.min_scene_dur, 'max': args.max_scene_dur},
        'planned_total_dur': planned_total,
        'total_dur': total_dur,
        'pacing_warnings': pacing_warnings,
        'scenes': scenes,
        'words': [{'w': w['w'], 't0': w['t0'], 't1': w['t1'], 'scene_id': w['scene_id']} for w in words],
        'beats': beats,
    }

    timing_json = out_dir / 'timing.json'
    words_json = out_dir / 'words.json'
    srt_path = out_dir / 'narration.srt'
    vtt_path = out_dir / 'narration.vtt'

    timing_json.write_text(json.dumps(timing_payload, indent=2, ensure_ascii=False) + '\n', encoding='utf-8')
    # Backward-compatible words.json mirror
    words_json.write_text(json.dumps(timing_payload, indent=2, ensure_ascii=False) + '\n', encoding='utf-8')
    write_srt(cues, srt_path)
    write_vtt(cues, vtt_path)

    print(f'[DONE] Wrote {timing_json} (total natural dur={total_dur:.2f}s, {len(pacing_warnings)} pacing warning(s))')
    print(f'[DONE] Wrote {words_json}')
    print(f'[DONE] Wrote {srt_path} ({len(cues)} cues, off-canvas sidecar)')
    print(f'[DONE] Wrote {vtt_path} ({len(cues)} cues, off-canvas sidecar)')
    return 0


if __name__ == '__main__':
    raise SystemExit(main())
