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
import difflib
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


def _extract_js_string_array(obj: str, key: str) -> list[str]:
    """Extract a JS array of strings property (e.g. anchors: ['72', 'Radar'])."""
    body = _extract_js_array_body(obj, rf"\b{re.escape(key)}\s*:\s*\[")
    if not body:
        return []
    out = []
    for m in re.finditer(r"(['\"`])((?:\\.|(?!\1).)*)\1", body):
        val = m.group(2).replace("\\'", "'").replace('\\"', '"').strip()
        if val:
            out.append(val)
    return out


def parse_scenes_from_html(html_path: Path) -> list[dict]:
    """Read SCENES array ({id, start, dur, name, narration, narration_spoken, anchors}) from a demo HTML file."""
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
        anchors = _extract_js_string_array(obj, 'anchors')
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
            'anchors': anchors,
        })
        running_start = start + dur
    return scenes


def parse_scenes_from_script_json(script_path: Path) -> list[dict]:
    """Read single-source-of-truth script.json ({scenes: [{id, narration, narration_spoken, on_screen, anchors}]})."""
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
        raw_anchors = sc.get('anchors')
        anchors = [str(a).strip() for a in raw_anchors if str(a).strip()] if isinstance(raw_anchors, list) else []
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
            'anchors': anchors,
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


def _trim_edge_silence(
    samples,
    sample_rate: int,
    threshold_db: float = -45.0,
    head_pad_s: float = 0.03,
    tail_pad_s: float = 0.04,
    fade_s: float = 0.01,
):
    """Trim leading and trailing digital silence from a synthesized TTS clip.

    Kokoro-82M (and similar neural TTS models) routinely pad ~0.4s head silence
    and ~0.6s tail silence onto every utterance. Trimming ONLY dead edge silence
    (never altering internal speech or playback speed) keeps scene hooks crisp
    and ensures --breath-pause produces the intended inter-scene pause rather
    than ~1.4s of stacked dead air.
    """
    n = len(samples)
    if n == 0 or sample_rate <= 0:
        return samples
    thr = 10.0 ** (threshold_db / 20.0)
    try:
        import numpy as np  # type: ignore

        arr = np.asarray(samples, dtype=np.float32).reshape(-1)
        idx = np.flatnonzero(np.abs(arr) > thr)
        if idx.size == 0:
            return arr
        start = max(0, int(idx[0]) - int(round(head_pad_s * sample_rate)))
        end = min(arr.size, int(idx[-1]) + 1 + int(round(tail_pad_s * sample_rate)))
        trimmed = arr[start:end].copy()
        fade_n = min(int(round(fade_s * sample_rate)), trimmed.size // 4)
        if fade_n > 1:
            ramp = np.linspace(0.0, 1.0, fade_n, dtype=np.float32)
            if start > 0:
                trimmed[:fade_n] *= ramp
            if end < arr.size:
                trimmed[-fade_n:] *= ramp[::-1]
        return trimmed
    except ImportError:
        nz = [i for i, v in enumerate(samples) if abs(v) > thr]
        if not nz:
            return samples
        start = max(0, nz[0] - int(round(head_pad_s * sample_rate)))
        end = min(n, nz[-1] + 1 + int(round(tail_pad_s * sample_rate)))
        trimmed = list(samples[start:end])
        fade_n = min(int(round(fade_s * sample_rate)), len(trimmed) // 4)
        if fade_n > 1:
            for k in range(fade_n):
                g = k / float(fade_n - 1)
                if start > 0:
                    trimmed[k] *= g
                if end < n:
                    trimmed[-1 - k] *= g
        return trimmed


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
                    chunks.append(_trim_edge_silence(np.asarray(audio, dtype=np.float32), 24000))
            if not chunks:
                raise RuntimeError(f'Kokoro returned zero audio frames for text: {text!r}')
            if len(chunks) == 1:
                full = chunks[0]
            else:
                # Join multi-sentence chunks with a natural 0.22s inter-sentence breath
                # instead of Kokoro's ~1.04s stacked dead padding between sentences.
                gap = np.zeros(int(round(0.22 * 24000)), dtype=np.float32)
                stitched = []
                for idx_c, ch in enumerate(chunks):
                    if idx_c > 0:
                        stitched.append(gap)
                    stitched.append(ch)
                full = np.concatenate(stitched)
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
            sr = int(getattr(model, 'sr', 24000))
            arr = _trim_edge_silence(wav_tensor.detach().cpu().numpy().reshape(-1), sr)
            wav_path = out_path.with_suffix('.wav')
            _write_float32_wav(arr, sr, wav_path)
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


def _parse_expected_wps(val) -> float | None:
    """Return positive float expected_wps or None if absent/invalid/non-positive."""
    if val is None or isinstance(val, bool):
        return None
    try:
        fval = float(val)
    except (TypeError, ValueError):
        return None
    return fval if fval > 0 else None


def resolve_pacing_range(
    lang: str = 'en',
    expected_wps: float | None = None,
) -> tuple[float, float, float | None]:
    """Return (min_wps, max_wps, resolved_expected_wps).

    Uses `[expected_wps * 0.90, expected_wps * 1.10]` (+/-10%) when `expected_wps` is positive,
    falling back to global language bounds (`2.1-2.8` en / `1.8-2.6` id) otherwise.
    """
    ewps = _parse_expected_wps(expected_wps)
    if ewps is not None:
        return round(ewps * 0.90, 2), round(ewps * 1.10, 2), ewps
    min_wps, max_wps = (1.8, 2.6) if lang == 'id' else (2.1, 2.8)
    return min_wps, max_wps, None


def evaluate_pacing(
    scenes: list[dict],
    lang: str = 'en',
    min_scene_dur: float = 2.5,
    max_scene_dur: float = 6.5,
    expected_wps: float | None = None,
) -> list[dict]:
    """Compute actual words/sec from narration_spoken and emit pacing warnings (never speed up audio)."""
    min_wps, max_wps, ewps = resolve_pacing_range(lang=lang, expected_wps=expected_wps)
    warnings = []
    for sc in scenes:
        nar_display = str(sc.get('narration') or '').strip()
        nar_spoken = str(sc.get('narration_spoken') or nar_display).strip()
        wc = len(nar_display.split()) if nar_display else 0
        spoken_wc = len(nar_spoken.split()) if nar_spoken else 0
        clip_dur = float(sc.get('clip_dur') or 0.0)
        breath = float(sc.get('breath_pause') or 0.0)
        nat_dur = float(sc.get('dur') or 0.0)
        planned = float(sc.get('planned_dur') or 0.0)
        actual_wps = round(spoken_wc / clip_dur, 2) if (spoken_wc > 0 and clip_dur > 0) else 0.0
        sc['word_count'] = wc
        sc['spoken_word_count'] = spoken_wc
        sc['actual_wps'] = actual_wps

        if spoken_wc == 0:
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
            if ewps is not None:
                range_desc = f'{min_wps:.2f}-{max_wps:.2f} w/s (expected_wps={ewps:.2f} +/-10%)'
            else:
                range_desc = f'{min_wps}-{max_wps} w/s target'
            msg = (
                f"Scene {sc['id']} actual speaking rate {actual_wps:.2f} w/s "
                f"({spoken_wc} spoken w / {clip_dur:.2f}s) "
                f"outside {range_desc} — adjust script phrasing/punctuation."
            )
            print(f'[PACING WARN] {msg}')
            warn_entry = {
                'scene_id': sc['id'],
                'severity': 'rate_out_of_range',
                'spoken_word_count': spoken_wc,
                'word_count': wc,
                'clip_dur': clip_dur,
                'actual_wps': actual_wps,
                'target_range': [min_wps, max_wps],
                'message': msg,
            }
            if ewps is not None:
                warn_entry['expected_wps'] = ewps
            warnings.append(warn_entry)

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
    pronunciation_overrides: dict[str, str] | None = None,
    expected_wps: float | None = None,
) -> tuple[list[dict], list[dict]]:
    """Deterministic natural-rate dry-run estimate (~2.45 w/s EN, ~2.2 w/s ID, or expected_wps) from narration_spoken + breath pause."""
    ewps = _parse_expected_wps(expected_wps)
    target_wps = ewps if ewps is not None else (2.2 if lang == 'id' else 2.45)
    cursor = 0.0
    updated_scenes = []
    words = []
    for sc in scenes:
        sc_copy = dict(sc)
        nar_display = str(sc_copy.get('narration') or '').strip()
        nar_spoken = apply_pronunciation_overrides(
            str(sc_copy.get('narration_spoken') or nar_display).strip(),
            pronunciation_overrides,
        )
        sc_copy['narration_spoken'] = nar_spoken
        spoken_tokens = nar_spoken.split() if nar_spoken else []
        planned = float(sc_copy.get('planned_dur') or sc_copy.get('dur') or 0.0)
        if not spoken_tokens:
            dur = max(1.5, planned or 1.5)
            sc_copy['start'] = round(cursor, 3)
            sc_copy['clip_dur'] = 0.0
            sc_copy['breath_pause'] = 0.0
            sc_copy['dur'] = round(dur, 3)
            sc_copy['delta_s'] = round(dur - planned, 3) if planned > 0 else 0.0
            cursor += dur
            updated_scenes.append(sc_copy)
            continue

        clip_dur = round(max(0.8, len(spoken_tokens) / target_wps), 3)
        pause = round(max(0.0, breath_pause), 3)
        nat_dur = round(clip_dur + pause, 3)
        sc_copy['start'] = round(cursor, 3)
        sc_copy['clip_dur'] = clip_dur
        sc_copy['breath_pause'] = pause
        sc_copy['dur'] = nat_dur
        sc_copy['delta_s'] = round(nat_dur - planned, 3) if planned > 0 else 0.0

        weights = [max(2, len(re.sub(r'[^\w]', '', tok))) for tok in spoken_tokens]
        total_w = sum(weights)
        w_cur = cursor
        for tok, wgt in zip(spoken_tokens, weights):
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
    """Assign a Whisper word midpoint to its scene using the silence-gap midpoint
    between adjacent scenes when clip_dur is known (absorbs +/-0.2s Whisper drift
    on long-form audio so scene-initial words are never stolen into the prior pause)."""
    for idx in range(len(scenes) - 1, -1, -1):
        sc = scenes[idx]
        if idx > 0:
            prev = scenes[idx - 1]
            prev_clip = float(prev.get('clip_dur') or 0.0)
            if prev_clip > 0.0:
                prev_end = float(prev['start']) + prev_clip
                cutoff = 0.5 * (prev_end + float(sc['start']))
            else:
                cutoff = float(sc['start']) - 0.05
        else:
            cutoff = float(sc['start']) - 0.05
        if t_mid >= cutoff:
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


def preload_cuda_cu12_libs() -> list[str]:
    """Preload pip-installed nvidia-cublas-cu12 / nvidia-cudnn-cu12 shared libraries on Linux.

    Allows ctranslate2/faster-whisper (built for CUDA 12) to run on GPU in Colab CUDA 13
    environments where only libcublas.so.13 exists on the system path. Safe no-op elsewhere.
    """
    if sys.platform != 'linux':
        return []
    import ctypes
    import site

    search_roots: list[Path] = []
    try:
        search_roots.extend(Path(p) for p in site.getsitepackages())
    except Exception:
        pass
    for p in sys.path:
        if p and 'site-packages' in p:
            search_roots.append(Path(p))

    target_libs = (
        ('cublas', 'libcublasLt.so.12'),
        ('cublas', 'libcublas.so.12'),
        ('cudnn', 'libcudnn_ops.so.9'),
        ('cudnn', 'libcudnn_cnn.so.9'),
    )
    loaded: list[str] = []
    seen_dirs: set[Path] = set()
    for root in search_roots:
        nvidia_dir = root / 'nvidia'
        if not nvidia_dir.is_dir() or nvidia_dir in seen_dirs:
            continue
        seen_dirs.add(nvidia_dir)
        for pkg, lib_name in target_libs:
            if lib_name in loaded:
                continue
            so_path = nvidia_dir / pkg / 'lib' / lib_name
            if so_path.is_file():
                try:
                    ctypes.CDLL(str(so_path), mode=ctypes.RTLD_GLOBAL)
                    loaded.append(lib_name)
                except OSError:
                    pass
    return loaded


def align_with_whisper(audio_path: Path, lang: str, model_size: str, scenes: list[dict]) -> tuple[str, list[dict]]:
    """Run word-level forced alignment via faster-whisper (preferred) or openai-whisper."""
    # 1. Preferred: faster-whisper
    try:
        preload_cuda_cu12_libs()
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

        clips_dir = audio_path.parent / '_tts_clips'
        per_scene_clips = []
        if clips_dir.is_dir() and len(scenes) > 1:
            all_found = True
            for sc in scenes:
                if not str(sc.get('narration_spoken') or sc.get('narration') or '').strip():
                    per_scene_clips.append((sc, None))
                    continue
                cand_wav = clips_dir / f"scene_{sc['id']:02d}.wav"
                cand_mp3 = clips_dir / f"scene_{sc['id']:02d}.mp3"
                clip_p = cand_wav if cand_wav.is_file() else (cand_mp3 if cand_mp3.is_file() else None)
                if clip_p is None:
                    all_found = False
                    break
                per_scene_clips.append((sc, clip_p))
            if not all_found:
                per_scene_clips = []

        audio_input = None if per_scene_clips else decode_audio_16k_mono_f32(audio_path)

        def _run_fw(dev: str, ctype: str) -> list[dict]:
            mode_tag = f'per-scene x{len(per_scene_clips)}' if per_scene_clips else 'full-stream'
            print(f'[ALIGN] Running faster-whisper ({model_size}, {dev}/{ctype}, lang={lang}, {mode_tag})...')
            model = WhisperModel(model_size, device=dev, compute_type=ctype)
            out_words = []
            if per_scene_clips:
                for sc, clip_p in per_scene_clips:
                    if clip_p is None:
                        continue
                    sc_audio = decode_audio_16k_mono_f32(clip_p)
                    sc_start = float(sc.get('start') or 0.0)
                    segments, _info = model.transcribe(
                        sc_audio,
                        language=lang,
                        word_timestamps=True,
                        vad_filter=False,
                    )
                    for seg in segments:
                        for w in (seg.words or []):
                            tok = (w.word or '').strip()
                            if not tok:
                                continue
                            t0 = round(sc_start + float(w.start), 3)
                            t1 = round(max(sc_start + float(w.end), t0 + 0.05), 3)
                            out_words.append({
                                'w': tok,
                                't0': t0,
                                't1': t1,
                                'scene_id': sc['id'],
                            })
            else:
                segments, _info = model.transcribe(
                    audio_input,
                    language=lang,
                    word_timestamps=True,
                    vad_filter=True,
                )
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


def _norm_token(tok: str) -> str:
    return re.sub(r'[^a-z0-9]+', '', tok.lower())


_ONES = {
    0: 'zero', 1: 'one', 2: 'two', 3: 'three', 4: 'four',
    5: 'five', 6: 'six', 7: 'seven', 8: 'eight', 9: 'nine',
    10: 'ten', 11: 'eleven', 12: 'twelve', 13: 'thirteen', 14: 'fourteen',
    15: 'fifteen', 16: 'sixteen', 17: 'seventeen', 18: 'eighteen', 19: 'nineteen',
}
_TENS = {
    20: 'twenty', 30: 'thirty', 40: 'forty', 50: 'fifty',
    60: 'sixty', 70: 'seventy', 80: 'eighty', 90: 'ninety',
}
_ORDINALS = {
    1: 'first', 2: 'second', 3: 'third', 4: 'fourth', 5: 'fifth',
    6: 'sixth', 7: 'seventh', 8: 'eighth', 9: 'ninth', 10: 'tenth',
    11: 'eleventh', 12: 'twelfth', 13: 'thirteenth', 14: 'fourteenth',
    15: 'fifteenth', 16: 'sixteenth', 17: 'seventeenth', 18: 'eighteenth',
    19: 'nineteenth', 20: 'twentieth', 21: 'twentyfirst', 22: 'twentysecond',
    23: 'twentythird', 24: 'twentyfourth', 25: 'twentyfifth', 26: 'twentysixth',
    27: 'twentyseventh', 28: 'twentyeighth', 29: 'twentyninth', 30: 'thirtieth',
    31: 'thirtyfirst',
}
_UNIT_EQUIV = {
    'kb': {'kb', 'kilobyte', 'kilobytes'},
    'mb': {'mb', 'megabyte', 'megabytes'},
    'gb': {'gb', 'gigabyte', 'gigabytes'},
    'km': {'km', 'kilometer', 'kilometers', 'kilometre', 'kilometres'},
    's': {'s', 'sec', 'second', 'seconds'},
    'sec': {'sec', 'second', 'seconds'},
    'us': {'us', 'usa', 'unitedstates'},
    'uk': {'uk', 'unitedkingdom'},
}


def _two_digit_words(n: int) -> list[str]:
    if n < 20:
        return [_ONES[n]]
    t = (n // 10) * 10
    r = n % 10
    return [_TENS[t]] if r == 0 else [_TENS[t], _ONES[r]]


def _number_spoken_forms(digits: str) -> set[str]:
    """Generate common spoken English normalized forms for a numeric string (cardinal, ordinal, year, code)."""
    forms = {digits}
    if not digits.isdigit():
        return forms
    val = int(digits)
    if val in _ORDINALS:
        forms.add(_ORDINALS[val])
        # e.g. '20th', '1st', '2nd', '3rd'
        suffix = 'th' if 11 <= (val % 100) <= 13 else {1: 'st', 2: 'nd', 3: 'rd'}.get(val % 10, 'th')
        forms.add(f'{val}{suffix}')
    if val < 100:
        w = _two_digit_words(val)
        forms.add(''.join(w))
        forms.update(w)
    elif 1000 <= val <= 2099:
        hi, lo = val // 100, val % 100
        if lo == 0:
            if hi % 10 == 0:
                forms.add(f'{_ONES.get(hi // 10, "")}thousand')
            else:
                forms.add(''.join(_two_digit_words(hi)) + 'hundred')
        elif lo < 10:
            hi_w = ''.join(_two_digit_words(hi))
            forms.add(f'{hi_w}oh{_ONES[lo]}')
            forms.add(f'{hi_w}o{_ONES[lo]}')
            forms.add(f'{hi_w}zero{_ONES[lo]}')
            forms.add(f'{hi_w}{_ONES[lo]}')
        else:
            hi_w = ''.join(_two_digit_words(hi))
            lo_w = ''.join(_two_digit_words(lo))
            forms.add(hi_w + lo_w)
    # Digit-by-digit reading for codes like 1202 -> onetwozerotwo / onetwoohtwo
    if 2 <= len(digits) <= 4:
        forms.add(''.join(_ONES[int(d)] for d in digits))
        forms.add(''.join('oh' if d == '0' else _ONES[int(d)] for d in digits))
    return forms


def _item_candidate_forms(display_w: str, spoken_tokens: list[str]) -> set[str]:
    """Collect normalized forms representing a display token + its spoken expansion."""
    d_norm = _norm_token(display_w)
    forms: set[str] = set()
    if d_norm:
        forms.add(d_norm)
    if d_norm in _UNIT_EQUIV:
        forms.update(_UNIT_EQUIV[d_norm])
    if d_norm.isdigit():
        forms.update(_number_spoken_forms(d_norm))
    else:
        m_ord = re.fullmatch(r'(\d+)(st|nd|rd|th)', d_norm)
        if m_ord:
            forms.add(m_ord.group(1))
            forms.update(_number_spoken_forms(m_ord.group(1)))
    if spoken_tokens:
        s_norms = [_norm_token(t) for t in spoken_tokens if _norm_token(t)]
        if s_norms:
            joined = ''.join(s_norms)
            forms.add(joined)
            if len(s_norms) == 1:
                forms.add(s_norms[0])
    return forms


def _token_belongs_to_display(display_w: str, spoken_tok: str) -> bool:
    """Heuristic hint for splitting a multi-token display/spoken replace block."""
    d_norm = _norm_token(display_w)
    s_norm = _norm_token(spoken_tok)
    if not d_norm or not s_norm:
        return False
    if d_norm == s_norm:
        return True
    if d_norm in _UNIT_EQUIV and s_norm in _UNIT_EQUIV[d_norm]:
        return True
    if d_norm.isdigit():
        num_forms = _number_spoken_forms(d_norm)
        if s_norm in num_forms:
            return True
        # Component words of hyphenated/multi-word numbers (e.g. 'nineteen', 'sixty', 'nine', 'twelve', 'oh', 'two')
        for f in num_forms:
            if len(s_norm) >= 2 and s_norm in f:
                return True
        # Sub-tokens of hyphenated spoken token like 'seventy-two' or 'sixty-nine'
        sub_parts = [_norm_token(p) for p in re.split(r'[-/]+', spoken_tok) if _norm_token(p)]
        if sub_parts and all(any(p in f for f in num_forms) for p in sub_parts):
            return True
    # Spelled-out acronym: 'AGC' <-> 'A', 'G', 'C'
    clean_disp = _clean_token(display_w)
    if clean_disp.isupper() and 2 <= len(clean_disp) <= 5 and len(s_norm) == 1 and s_norm in clean_disp.lower():
        return True
    return False


def map_display_to_spoken_tokens(narration: str, narration_spoken: str) -> list[dict]:
    """Map display narration tokens to their corresponding spoken token spans.

    Example:
      '72 KB' <-> 'seventy-two kilobytes'  =>  '72'->['seventy-two'], 'KB'->['kilobytes']
      'alarm 1202.' <-> 'alarm twelve oh two.' => '1202.'->['twelve', 'oh', 'two.']
      'The AGC restarted' <-> 'The A G C restarted' => 'AGC'->['A', 'G', 'C']
    """
    d_tokens = narration.split() if narration else []
    s_tokens = narration_spoken.split() if narration_spoken else list(d_tokens)
    if not d_tokens:
        return []
    if not s_tokens or d_tokens == s_tokens:
        return [
            {
                'w': tok,
                'spoken_w': tok,
                'spoken_tokens': [tok],
                'forms': _item_candidate_forms(tok, [tok]),
            }
            for tok in d_tokens
        ]

    d_norms = [_norm_token(t) for t in d_tokens]
    s_norms = [_norm_token(t) for t in s_tokens]
    sm = difflib.SequenceMatcher(None, d_norms, s_norms, autojunk=False)
    items: list[dict] = []

    for tag, i1, i2, j1, j2 in sm.get_opcodes():
        if tag == 'equal':
            for di, sj in zip(range(i1, i2), range(j1, j2)):
                dw = d_tokens[di]
                sw = s_tokens[sj]
                items.append({
                    'w': dw,
                    'spoken_w': sw,
                    'spoken_tokens': [sw],
                    'forms': _item_candidate_forms(dw, [sw]),
                })
        elif tag == 'delete':
            for di in range(i1, i2):
                dw = d_tokens[di]
                items.append({
                    'w': dw,
                    'spoken_w': dw,
                    'spoken_tokens': [],
                    'forms': _item_candidate_forms(dw, []),
                })
        elif tag == 'replace':
            d_slice = d_tokens[i1:i2]
            s_slice = s_tokens[j1:j2]
            if len(d_slice) == 1:
                dw = d_slice[0]
                items.append({
                    'w': dw,
                    'spoken_w': ' '.join(s_slice),
                    'spoken_tokens': list(s_slice),
                    'forms': _item_candidate_forms(dw, s_slice),
                })
            else:
                # Partition s_slice across d_slice in order using domain hints
                s_idx = 0
                for k, dw in enumerate(d_slice):
                    remaining_d = len(d_slice) - k - 1
                    max_end = len(s_slice) - remaining_d
                    if s_idx >= len(s_slice):
                        span = []
                    elif remaining_d == 0:
                        span = s_slice[s_idx:]
                        s_idx = len(s_slice)
                    else:
                        end = s_idx
                        while end < max_end:
                            tok = s_slice[end]
                            next_dw = d_slice[k + 1]
                            # Stop before a token clearly belonging to the next display token
                            if end > s_idx and _token_belongs_to_display(next_dw, tok) and not _token_belongs_to_display(dw, tok):
                                break
                            if _token_belongs_to_display(dw, tok):
                                end += 1
                            else:
                                if end == s_idx:
                                    end += 1
                                break
                        span = s_slice[s_idx:end]
                        s_idx = end
                    items.append({
                        'w': dw,
                        'spoken_w': ' '.join(span) if span else dw,
                        'spoken_tokens': list(span),
                        'forms': _item_candidate_forms(dw, span),
                    })
        # tag == 'insert': extra spoken tokens not mapped to display are ignored here

    return items


def _canonical_whisper_key(tok: str) -> str:
    """Normalize a Whisper word for coarse SequenceMatcher anchoring."""
    n = _norm_token(tok)
    if not n:
        return ''
    for short, eqs in _UNIT_EQUIV.items():
        if n in eqs:
            return short
    m_ord = re.fullmatch(r'(\d+)(st|nd|rd|th)', n)
    if m_ord:
        return m_ord.group(1)
    for num, ord_word in _ORDINALS.items():
        if n == ord_word:
            return str(num)
    return n


def _score_item_against_span(item: dict, w_span: list[dict]) -> float:
    """Return similarity score in [0, 1] between one script item and 1..K contiguous Whisper tokens."""
    if not w_span:
        return 0.0
    w_norms = [_norm_token(w.get('w', '')) for w in w_span]
    w_norms = [n for n in w_norms if n]
    if not w_norms:
        return 0.0
    joined = ''.join(w_norms)
    canon_joined = _canonical_whisper_key(joined)

    forms = item.get('forms') or set()
    d_norm = _norm_token(item['w'])

    # Exact match against any display/spoken/numeric/unit form
    if joined in forms or canon_joined in forms or joined == d_norm or canon_joined == d_norm:
        return 1.0

    # Handle Whisper emitting a single digit token like '20th' or '72' for a numeric display word
    if len(w_norms) == 1:
        w0 = w_norms[0]
        if w0.isdigit() and w0 in forms:
            return 1.0
        w_forms = _number_spoken_forms(w0) if w0.isdigit() else set()
        if w_forms and (w_forms & forms):
            return 1.0

    # Fuzzy similarity against best candidate form (tolerate mishears like '12002' for '1202', 'kilobita' for 'kilobytes')
    best = 0.0
    for cand in forms:
        if not cand:
            continue
        # Don't fuzzy-match a multi-word span against a tiny 1-2 char form
        if len(w_span) > 1 and len(cand) <= 3:
            continue
        r = difflib.SequenceMatcher(None, cand, joined).ratio()
        if r > best:
            best = r

    # Strict length-aware threshold so unrelated words (e.g. 'Though' for 'The'/'AGC') never false-match
    ref_len = max(len(d_norm), len(joined))
    if ref_len <= 1:
        min_thresh = 1.0
    elif ref_len <= 3:
        min_thresh = 0.78
    else:
        min_thresh = 0.62

    return best if best >= min_thresh else 0.0


def _align_gap_dp(gap_items: list[dict], gap_w: list[dict]) -> dict[int, tuple[int, int]]:
    """Optimal monotonic span alignment within a SequenceMatcher replace gap."""
    m, n = len(gap_items), len(gap_w)
    if m == 0 or n == 0:
        return {}
    # Guard against huge degenerate gaps
    if m * n > 2500:
        return {}

    dp = [[0.0] * (n + 1) for _ in range(m + 1)]
    back: list[list[tuple[int, int, bool] | None]] = [[None] * (n + 1) for _ in range(m + 1)]

    for i in range(1, m + 1):
        item = gap_items[i - 1]
        max_span = min(4, max(2, len(item.get('spoken_tokens') or []) + 1))
        for j in range(1, n + 1):
            # Option 1: skip item i-1
            best_val = dp[i - 1][j]
            best_bp: tuple[int, int, bool] = (i - 1, j, False)

            # Option 2: skip whisper token j-1
            if dp[i][j - 1] > best_val:
                best_val = dp[i][j - 1]
                best_bp = (i, j - 1, False)

            # Option 3: match item i-1 to whisper span [j-span : j]
            for span in range(1, min(max_span, j) + 1):
                sim = _score_item_against_span(item, gap_w[j - span:j])
                if sim > 0.0:
                    # Slight tie-break favoring exact / cleaner spans
                    cand_val = dp[i - 1][j - span] + sim + (0.002 if sim == 1.0 else 0.0)
                    if cand_val > best_val:
                        best_val = cand_val
                        best_bp = (i - 1, j - span, True)

            dp[i][j] = best_val
            back[i][j] = best_bp

    mapping: dict[int, tuple[int, int]] = {}
    ci, cj = m, n
    while ci > 0 and cj > 0:
        bp = back[ci][cj]
        if bp is None:
            break
        pi, pj, matched = bp
        if matched:
            mapping[pi] = (pj, cj)
        ci, cj = pi, pj
    return mapping


def _scope_whisper_words_for_scene(
    sc: dict,
    all_scenes: list[dict],
    whisper_words: list[dict],
    margin: float = 0.15,
) -> list[dict]:
    """Select Whisper words inside [sc.start - margin, sc.end + margin] without stealing from neighboring scenes."""
    sc_start = float(sc.get('start', 0.0))
    sc_dur = float(sc.get('dur', 0.0))
    sc_end = sc_start + sc_dur if sc_dur > 0 else float('inf')

    # If whisper words carry explicit scene_id and no timing bounds, use scene_id fallback
    scoped = []
    for ww in whisper_words:
        t0 = ww.get('t0')
        t1 = ww.get('t1')
        if t0 is None:
            continue
        t0_f = float(t0)
        t1_f = float(t1) if t1 is not None else t0_f
        mid = (t0_f + t1_f) / 2.0
        if sc_start <= mid <= sc_end:
            scoped.append(ww)
        elif (sc_start - margin) <= mid <= (sc_end + margin):
            # Include boundary margin word only if not strictly inside another scene
            in_other = any(
                other['id'] != sc['id']
                and float(other.get('dur', 0.0)) > 0
                and float(other.get('start', 0.0)) <= mid <= (float(other.get('start', 0.0)) + float(other.get('dur', 0.0)))
                for other in all_scenes
            )
            if not in_other:
                scoped.append(ww)
    return scoped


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


def _find_anchor_word_entry(anchor_key: str, sc_words: list[dict]) -> dict | None:
    """Locate a requested anchor key inside a scene's aligned script words (case-insensitive)."""
    k_norm = _norm_token(anchor_key)
    if not k_norm:
        return None

    # 1. Exact match on display word norm
    for w in sc_words:
        if _norm_token(w['w']) == k_norm:
            return w

    # 2. Exact match on spoken word norm or individual spoken token
    for w in sc_words:
        sp = str(w.get('spoken_w') or '')
        if _norm_token(sp) == k_norm:
            return w
        if any(_norm_token(st) == k_norm for st in sp.split()):
            return w

    # 3. Possessive/prefix match (e.g. 'Hamilton' -> "Hamilton's")
    if len(k_norm) >= 4:
        for w in sc_words:
            clean_low = _clean_token(w['w']).lower()
            if clean_low.startswith(k_norm) and (len(clean_low) == len(k_norm) or clean_low[len(k_norm):] in ("'s", "s")):
                return w

    return None


def align_whisper_to_script(
    script_scenes: list[dict],
    whisper_words: list[dict],
) -> tuple[list[dict], list[dict], list[dict]]:
    """Align Whisper word timestamps to script scenes using SequenceMatcher + fuzzy span DP.

    Guarantees:
      - Script words (never raw Whisper mishears) are emitted as `w` and `anchorWord`.
      - Unmatched script words and unresolved requested anchors NEVER receive guessed timestamps:
        they get `t0=None, t1=None, matched=False` and emit entries in `alignment_warnings`.

    Returns:
      (aligned_scenes, aligned_words, alignment_warnings)
    """
    aligned_scenes: list[dict] = []
    aligned_words: list[dict] = []
    alignment_warnings: list[dict] = []

    for sc in script_scenes:
        sc_out = dict(sc)
        nar_display = str(sc_out.get('narration') or '').strip()
        nar_spoken = str(sc_out.get('narration_spoken') or nar_display).strip()
        sc_start = float(sc_out.get('start', 0.0))

        # Preserve requested anchor keys if provided as list (or keys of existing dict)
        raw_req = sc_out.get('anchors')
        if isinstance(raw_req, list):
            requested_anchors = [str(a).strip() for a in raw_req if str(a).strip()]
        elif isinstance(raw_req, dict):
            requested_anchors = [str(k).strip() for k in raw_req.keys() if str(k).strip()]
        else:
            requested_anchors = []

        items = map_display_to_spoken_tokens(nar_display, nar_spoken)
        if not items:
            sc_out['words'] = []
            sc_out['unmatched_words'] = []
            sc_out['anchorWord'] = None
            sc_out['t_anchor'] = None
            sc_out['t_in'] = None
            sc_out['anchors'] = {}
            aligned_scenes.append(sc_out)
            continue

        sc_whisper = _scope_whisper_words_for_scene(sc_out, script_scenes, whisper_words, margin=0.15)

        # Pass 1: Coarse monotonic SequenceMatcher anchoring
        item_keys = [_canonical_whisper_key(it['w']) for it in items]
        w_keys = [_canonical_whisper_key(ww.get('w', '')) for ww in sc_whisper]
        sm = difflib.SequenceMatcher(None, item_keys, w_keys, autojunk=False)

        matched_spans: dict[int, tuple[int, int]] = {}
        for tag, i1, i2, j1, j2 in sm.get_opcodes():
            if tag == 'equal':
                for di, wj in zip(range(i1, i2), range(j1, j2)):
                    matched_spans[di] = (wj, wj + 1)
            elif tag == 'replace':
                gap_map = _align_gap_dp(items[i1:i2], sc_whisper[j1:j2])
                for local_i, (lj0, lj1) in gap_map.items():
                    matched_spans[i1 + local_i] = (j1 + lj0, j1 + lj1)

        # Build aligned script words for this scene
        sc_words: list[dict] = []
        unmatched_words: list[str] = []
        for idx, it in enumerate(items):
            span = matched_spans.get(idx)
            if span is not None:
                wj0, wj1 = span
                w_slice = sc_whisper[wj0:wj1]
                t0 = round(float(w_slice[0]['t0']), 3)
                t1_raw = w_slice[-1].get('t1', t0 + 0.05)
                t1 = round(max(float(t1_raw), t0 + 0.05), 3)
                whisper_str = ' '.join(str(x.get('w', '')).strip() for x in w_slice).strip()
                entry = {
                    'w': it['w'],
                    'spoken_w': it['spoken_w'],
                    'whisper_w': whisper_str,
                    't0': t0,
                    't1': t1,
                    'matched': True,
                }
            else:
                clean_u = _clean_token(it['w']) or it['w']
                unmatched_words.append(clean_u)
                entry = {
                    'w': it['w'],
                    'spoken_w': it['spoken_w'],
                    'whisper_w': None,
                    't0': None,
                    't1': None,
                    'matched': False,
                }
            sc_words.append(entry)
            aligned_words.append({**entry, 'scene_id': sc_out['id']})

        if unmatched_words:
            msg = (
                f"Scene {sc_out['id']} unmatched script word(s) in Whisper audio: "
                f"{', '.join(unmatched_words)} (t0=None)."
            )
            print(f'[ALIGN WARN] {msg}')
            alignment_warnings.append({
                'scene_id': sc_out['id'],
                'severity': 'unmatched_words',
                'words': list(unmatched_words),
                'message': msg,
            })

        # Resolve requested anchors (or auto-select from matched script words ONLY)
        anchors_map: dict[str, dict] = {}
        matched_requested_entries: list[tuple[str, dict]] = []
        for req_key in requested_anchors:
            w_entry = _find_anchor_word_entry(req_key, sc_words)
            if w_entry is not None and w_entry['matched'] and w_entry['t0'] is not None:
                w_clean = _clean_token(w_entry['w']) or w_entry['w']
                t0 = w_entry['t0']
                t1 = w_entry['t1']
                t_in = round(max(sc_start, t0 - 0.05), 3)
                anchors_map[req_key] = {
                    'word': w_clean,
                    't0': t0,
                    't1': t1,
                    't_in': t_in,
                    'matched': True,
                }
                matched_requested_entries.append((req_key, w_entry))
            else:
                anchors_map[req_key] = {
                    'word': req_key,
                    't0': None,
                    't1': None,
                    't_in': None,
                    'matched': False,
                }
                if req_key not in unmatched_words:
                    unmatched_words.append(req_key)
                msg = (
                    f"Scene {sc_out['id']} requested anchor {req_key!r} could not be matched "
                    f"to Whisper audio (t0=None)."
                )
                print(f'[ALIGN WARN] {msg}')
                alignment_warnings.append({
                    'scene_id': sc_out['id'],
                    'severity': 'unmatched_anchor',
                    'anchor': req_key,
                    'message': msg,
                })

        # Primary scene anchorWord from matched script words ONLY (never raw Whisper!)
        matched_only = [w for w in sc_words if w['matched'] and w['t0'] is not None]
        primary_word = None
        if matched_requested_entries:
            _, primary_word = max(
                matched_requested_entries,
                key=lambda pair: _anchor_score(pair[1]['w']),
            )
        elif matched_only:
            primary_word = max(matched_only, key=lambda w: _anchor_score(w['w']))

        if primary_word is not None:
            anchor_clean = _clean_token(primary_word['w']) or primary_word['w']
            t_anchor = round(float(primary_word['t0']), 3)
            t_in = round(max(sc_start, t_anchor - 0.05), 3)
            sc_out['anchorWord'] = anchor_clean
            sc_out['t_anchor'] = t_anchor
            sc_out['t_in'] = t_in
            sc_out['offset'] = -0.05
            sc_out['hold'] = 0.6
            if not anchors_map:
                anchors_map[anchor_clean] = {
                    'word': anchor_clean,
                    't0': primary_word['t0'],
                    't1': primary_word['t1'],
                    't_in': t_in,
                    'matched': True,
                }
        else:
            sc_out['anchorWord'] = None
            sc_out['t_anchor'] = None
            sc_out['t_in'] = None
            sc_out['offset'] = -0.05
            sc_out['hold'] = 0.6

        sc_out['words'] = sc_words
        sc_out['anchors'] = anchors_map
        sc_out['unmatched_words'] = unmatched_words
        aligned_scenes.append(sc_out)

    return aligned_scenes, aligned_words, alignment_warnings


def build_beats_and_attach(scenes: list[dict], words: list[dict] | None = None) -> list[dict]:
    """Build kinetic beat summary entries from already-aligned script scenes (offset: -0.05, hold: 0.6)."""
    beats = []
    for sc in scenes:
        sc_words = sc.get('words') or []
        anchor_clean = sc.get('anchorWord')
        t_anchor = sc.get('t_anchor')
        t_in = sc.get('t_in')
        if not anchor_clean or t_anchor is None or t_in is None:
            continue

        matched_words = [w for w in sc_words if w.get('matched', True) and w.get('t0') is not None]
        if not matched_words:
            continue

        anchor_idx = 0
        for idx, w in enumerate(matched_words):
            if (_clean_token(w['w']) or w['w']).lower() == anchor_clean.lower():
                anchor_idx = idx
                break

        start_i = max(0, anchor_idx - 1)
        end_i = min(len(matched_words), start_i + 3)
        phrase = ' '.join(_clean_token(w['w']) or w['w'] for w in matched_words[start_i:end_i]).strip()
        if not phrase:
            phrase = anchor_clean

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
    """Generate clean off-canvas subtitle cues from viewer-facing `narration` + matched aligned timings."""
    by_scene: dict[int, list[dict]] = {}
    for w in words:
        if w.get('matched', True) and w.get('t0') is not None and w.get('t1') is not None:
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
    expected_wps: float | None = None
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
            expected_wps = _parse_expected_wps(vp.get('expected_wps'))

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
        scenes, whisper_words = estimate_scenes_and_words_dry_run(
            scenes,
            lang=args.lang,
            breath_pause=args.breath_pause,
            pronunciation_overrides=overrides,
            expected_wps=expected_wps,
        )
        print(f'[DRY-RUN] Generated {len(whisper_words)} natural-rate spoken word timestamps (zero atempo).')
    else:
        if args.audio:
            audio_path = Path(args.audio).resolve()
            if not audio_path.exists():
                print(f'[ERROR] Specified --audio file not found: {audio_path}', file=sys.stderr)
                return 1
            for sc in scenes:
                sc['narration_spoken'] = apply_pronunciation_overrides(
                    str(sc.get('narration_spoken') or sc.get('narration') or '').strip(),
                    overrides,
                )
            print(f'[INFO] Using existing audio: {audio_path}')
            engine_name, whisper_words = align_with_whisper(audio_path, args.lang, args.whisper_model, scenes)
            # Infer natural clip_dur from aligned words when external audio is supplied
            by_sc: dict[int, list[dict]] = {}
            for w in whisper_words:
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
            engine_name, whisper_words = align_with_whisper(audio_path, args.lang, args.whisper_model, scenes)
        print(f'[INFO] Transcribed {len(whisper_words)} Whisper words via {engine_name}')

    total_dur = round(sum(sc['dur'] for sc in scenes), 3)
    min_wps, max_wps, resolved_expected_wps = resolve_pacing_range(
        lang=args.lang,
        expected_wps=expected_wps,
    )
    pacing_warnings = evaluate_pacing(
        scenes,
        lang=args.lang,
        min_scene_dur=args.min_scene_dur,
        max_scene_dur=args.max_scene_dur,
        expected_wps=resolved_expected_wps,
    )
    scenes, words, alignment_warnings = align_whisper_to_script(scenes, whisper_words)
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
        'expected_wps': resolved_expected_wps,
        'pacing_range_wps': [min_wps, max_wps],
        'planned_total_dur': planned_total,
        'total_dur': total_dur,
        'pacing_warnings': pacing_warnings,
        'alignment_warnings': alignment_warnings,
        'scenes': scenes,
        'words': [
            {
                'w': w['w'],
                'spoken_w': w['spoken_w'],
                'whisper_w': w['whisper_w'],
                't0': w['t0'],
                't1': w['t1'],
                'matched': w['matched'],
                'scene_id': w['scene_id'],
            }
            for w in words
        ],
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

    print(
        f'[DONE] Wrote {timing_json} (total natural dur={total_dur:.2f}s, '
        f'{len(pacing_warnings)} pacing warning(s), {len(alignment_warnings)} alignment warning(s))'
    )
    print(f'[DONE] Wrote {words_json}')
    print(f'[DONE] Wrote {srt_path} ({len(cues)} cues, off-canvas sidecar)')
    print(f'[DONE] Wrote {vtt_path} ({len(cues)} cues, off-canvas sidecar)')
    return 0


if __name__ == '__main__':
    raise SystemExit(main())
