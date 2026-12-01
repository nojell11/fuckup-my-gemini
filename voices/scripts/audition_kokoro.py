#!/usr/bin/env python3
"""
Kokoro Voice Library Audition Runner (TUGAS 2)

Auditions eligible Kokoro voices (primary_candidate + secondary_candidate) on fixed
test texts A, B, C from voices/audition/test_texts.md:
  - Synthesizes each text at speed=1.0 (ZERO time-stretch / atempo), 24 kHz mono WAV.
  - Saves raw WAVs ONLY to --wav-dir (outside the git repository, e.g. Google Drive).
  - Reuses align_tts.py (TTSSynthesizer, decode_audio_16k_mono_f32,
    map_display_to_spoken_tokens, align_whisper_to_script) without rewriting alignment logic.
  - Measures per-clip & overall:
      * clip duration (s)
      * spoken word count (counted on expanded spoken form, e.g. "twelve oh two" = 3 words,
        hyphenated compounds like "sixty-nine" / "seventy-two" = 2 spoken words,
        possessives like "Hamilton's" = 1 spoken word)
      * spoken_wps = total_spoken_words(A+B+C) / (clip_dur_A + clip_dur_B + clip_dur_C)
        (raw clip durations only; excludes synthetic inter-clip pauses in the preview MP3)
      * integrated loudness (LUFS) & true peak via ffmpeg ebur128=peak=true
      * pitch range p10..p90 (Hz) via pure-numpy vectorized YIN f0 estimation
      * faster-whisper transcript aligned against test text via align_tts.py, honestly
        recording every unmatched or misrecognized word without hiding discrepancies
  - Exports concatenated A+B+C mono 64 kbps MP3 preview (with 0.5s silence between clips)
    to voices/previews/kokoro__<voice_id>.mp3 and checks the 15 MB preview budget.
  - Updates ONLY measured.*, preview, and status (unaudited -> audited) in voices/voices.json.
    HARD RULE: NEVER touches human.* and NEVER sets status to approved or rejected.
  - Generates voices/audition/review_sheet.md with empty human review columns.
"""

from __future__ import annotations

import argparse
import copy
import datetime as dt
import json
import math
import re
import subprocess
import sys
import wave
from pathlib import Path
from typing import Any

import numpy as np  # type: ignore

REPO_ROOT = Path(__file__).resolve().parents[2]
ALIGN_SCRIPTS_DIR = REPO_ROOT / "skills" / "editorial-motion" / "scripts"
if str(ALIGN_SCRIPTS_DIR) not in sys.path:
    sys.path.insert(0, str(ALIGN_SCRIPTS_DIR))

import align_tts  # noqa: E402

DEFAULT_VOICES_JSON = REPO_ROOT / "voices" / "voices.json"
DEFAULT_TEST_TEXTS = REPO_ROOT / "voices" / "audition" / "test_texts.md"
DEFAULT_PREVIEW_DIR = REPO_ROOT / "voices" / "previews"
DEFAULT_REVIEW_SHEET = REPO_ROOT / "voices" / "audition" / "review_sheet.md"
DEFAULT_TONES_JSON = REPO_ROOT / "skills" / "editorial-motion" / "data" / "tones.json"

CANDIDATE_ELIGIBILITIES = ("primary_candidate", "secondary_candidate")
REQUIRED_TEXT_IDS = ("A", "B", "C")
PREVIEW_SIZE_WARN_MB = 15.0
SPOKEN_WPS_FORMULA = (
    "sum(spoken_word_count for texts A, B, C) / sum(raw_clip_dur_s for texts A, B, C); "
    "excludes synthetic inter-clip silence in preview MP3"
)

_UNIT_SPOKEN = {
    "kb": "kilobytes",
    "mb": "megabytes",
    "gb": "gigabytes",
    "km": "kilometers",
    "sec": "seconds",
}

_ORDINAL_WORDS = {
    1: "first", 2: "second", 3: "third", 4: "fourth", 5: "fifth",
    6: "sixth", 7: "seventh", 8: "eighth", 9: "ninth", 10: "tenth",
    11: "eleventh", 12: "twelfth", 13: "thirteenth", 14: "fourteenth",
    15: "fifteenth", 16: "sixteenth", 17: "seventeenth", 18: "eighteenth",
    19: "nineteenth", 20: "twentieth", 21: "twenty-first", 22: "twenty-second",
    23: "twenty-third", 24: "twenty-fourth", 25: "twenty-fifth", 26: "twenty-sixth",
    27: "twenty-seventh", 28: "twenty-eighth", 29: "twenty-ninth", 30: "thirtieth",
    31: "thirty-first",
}

# Spoken -> compact display replacements so align_tts.map_display_to_spoken_tokens
# recognizes Whisper digit/acronym normalizations ("1969", "1202", "72", "20th", "30", "AGC")
# as exact equivalents while still flagging genuine misreads (e.g. "AGC" -> "agency").
_SPOKEN_TO_DISPLAY_PATTERNS: list[tuple[re.Pattern[str], str]] = [
    (re.compile(r"\bnineteen\s+sixty[- ]nine\b", re.I), "1969"),
    (re.compile(r"\btwelve\s+oh\s+two\b", re.I), "1202"),
    (re.compile(r"\bseventy[- ]two\b", re.I), "72"),
    (re.compile(r"\btwentieth\b", re.I), "20th"),
    (re.compile(r"\bthirty\b", re.I), "30"),
    (re.compile(r"\bA\s+G\s+C\b"), "AGC"),
]


# ============================================================================
# Spoken-form parsing & word counting (reusing align_tts number/token helpers)
# ============================================================================

def _expand_integer_to_spoken(digits: str) -> str:
    """Expand a numeric string into spoken English words using align_tts helpers."""
    if not digits.isdigit():
        return digits
    val = int(digits)
    if val < 100:
        return "-".join(align_tts._two_digit_words(val))
    if 100 <= val <= 999:
        h, rem = val // 100, val % 100
        if rem == 0:
            return f"{align_tts._ONES[h]} hundred"
        return f"{align_tts._ONES[h]} hundred {'-'.join(align_tts._two_digit_words(rem))}"
    if 1000 <= val <= 2099:
        hi, lo = val // 100, val % 100
        hi_words = "-".join(align_tts._two_digit_words(hi))
        if lo == 0:
            if hi % 10 == 0:
                return f"{align_tts._ONES.get(hi // 10, str(hi // 10))} thousand"
            return f"{hi_words} hundred"
        if lo < 10:
            return f"{hi_words} oh {align_tts._ONES[lo]}"
        lo_words = "-".join(align_tts._two_digit_words(lo))
        return f"{hi_words} {lo_words}"
    return " ".join("oh" if ch == "0" else align_tts._ONES[int(ch)] for ch in digits)


def to_spoken_form(text: str) -> str:
    """Normalize text into exact spoken form (numbers, ordinals, units, uppercase acronyms).

    Already-spoken texts (such as voices/audition/test_texts.md) pass through cleanly
    with normalized whitespace. Unexpanded digits/abbreviations like '1202', '72 KB',
    '1969', '20th', or 'AGC' are expanded into spoken tokens.
    """
    collapsed = re.sub(r"\s+", " ", (text or "").strip())
    if not collapsed:
        return ""

    out_tokens: list[str] = []
    for tok in collapsed.split(" "):
        m = re.match(r"^([^\w]*)([\w'-]+)([^\w]*)$", tok)
        if not m:
            out_tokens.append(tok)
            continue
        lead, core, trail = m.groups()

        # Ordinals like 20th -> twentieth
        m_ord = re.fullmatch(r"(\d+)(st|nd|rd|th)", core, re.I)
        if m_ord:
            num = int(m_ord.group(1))
            spoken = _ORDINAL_WORDS.get(num, _expand_integer_to_spoken(m_ord.group(1)))
            out_tokens.append(f"{lead}{spoken}{trail}")
            continue

        # Pure integers like 1202 -> twelve oh two, 72 -> seventy-two, 1969 -> nineteen sixty-nine
        if core.isdigit():
            spoken = _expand_integer_to_spoken(core)
            out_tokens.append(f"{lead}{spoken}{trail}")
            continue

        # Common measurement abbreviations like KB -> kilobytes
        if core.lower() in _UNIT_SPOKEN and (core.isupper() or (out_tokens and core.lower() in ("kb", "mb", "gb"))):
            out_tokens.append(f"{lead}{_UNIT_SPOKEN[core.lower()]}{trail}")
            continue

        # Uppercase initialisms of 2-5 letters like AGC -> A G C
        if core.isupper() and 2 <= len(core) <= 5 and core.isalpha():
            out_tokens.append(f"{lead}{' '.join(core)}{trail}")
            continue

        out_tokens.append(tok)

    return re.sub(r"\s+", " ", " ".join(out_tokens)).strip()


def tokenize_spoken_words(text: str) -> list[str]:
    """Return spoken word tokens from spoken-form text.

    Rules:
      - Expands any unexpanded numbers/acronyms via to_spoken_form first.
      - Splits hyphenated spoken compounds ('sixty-nine' -> ['sixty', 'nine'],
        'seventy-two' -> ['seventy', 'two'], 'low-priority' -> ['low', 'priority']).
      - Preserves contractions/possessives ("Hamilton's") as a single spoken word.
      - 'twelve oh two' -> ['twelve', 'oh', 'two'] (3 spoken words).
      - 'A G C' -> ['A', 'G', 'C'] (3 spoken words).
    """
    spoken = to_spoken_form(text)
    return re.findall(r"[A-Za-z0-9]+(?:'[A-Za-z0-9]+)*", spoken)


def count_spoken_words(text: str) -> int:
    """Count spoken words in text using tokenize_spoken_words."""
    return len(tokenize_spoken_words(text))


def build_alignment_display_form(spoken_text: str) -> str:
    """Derive a display form paired with spoken_text for align_tts.map_display_to_spoken_tokens.

    Allows align_tts.align_whisper_to_script to recognize Whisper digit/acronym renderings
    (e.g. '1202' for 'twelve oh two', '1969' for 'nineteen sixty-nine', 'AGC' for 'A G C')
    as exact matches without hiding actual misrecognitions.
    """
    display = spoken_text
    for pat, repl in _SPOKEN_TO_DISPLAY_PATTERNS:
        display = pat.sub(repl, display)
    return display


def parse_test_texts(
    md_path: Path,
    text_ids: tuple[str, ...] = REQUIRED_TEXT_IDS,
) -> dict[str, dict[str, Any]]:
    """Parse audition texts (A, B, C, ...) from voices/audition/test_texts.md."""
    raw = md_path.read_text(encoding="utf-8")
    sections: dict[str, dict[str, Any]] = {}
    heading_re = re.compile(r"^##\s+Text\s+([A-Z])\s*:\s*(.+?)\s*$", re.M)

    for m in heading_re.finditer(raw):
        tid = m.group(1).strip().upper()
        title = m.group(2).strip()
        start = m.end()
        next_h2 = re.search(r"^##\s+", raw[start:], re.M)
        end = start + next_h2.start() if next_h2 else len(raw)
        body_lines = [ln.strip() for ln in raw[start:end].splitlines() if ln.strip()]
        paragraph = re.sub(r"\s+", " ", " ".join(body_lines)).strip()
        spoken_text = to_spoken_form(paragraph)
        spoken_tokens = tokenize_spoken_words(spoken_text)
        display_text = build_alignment_display_form(spoken_text)

        sections[tid] = {
            "id": tid,
            "title": title,
            "raw_text": paragraph,
            "spoken_text": spoken_text,
            "display_text": display_text,
            "spoken_words": spoken_tokens,
            "spoken_word_count": len(spoken_tokens),
        }

    missing = [tid for tid in text_ids if tid not in sections or not sections[tid]["spoken_text"]]
    if missing:
        raise ValueError(f"Missing or empty test text section(s) {missing} in {md_path}")

    return {tid: sections[tid] for tid in text_ids}


# ============================================================================
# Catalog selection & path safety
# ============================================================================

def load_voices_catalog(voices_json: Path) -> dict[str, Any]:
    data = json.loads(voices_json.read_text(encoding="utf-8"))
    if not isinstance(data, dict) or not isinstance(data.get("voices"), list):
        raise ValueError(f"Invalid voices catalog schema in {voices_json}")
    return data


def select_candidate_voices(
    catalog: dict[str, Any],
    eligibilities: tuple[str, ...] = CANDIDATE_ELIGIBILITIES,
    engine: str = "kokoro",
    only_ids: list[str] | None = None,
) -> list[dict[str, Any]]:
    """Select eligible candidate voices (default: primary_candidate + secondary_candidate)."""
    candidates = [
        v for v in catalog.get("voices", [])
        if v.get("engine") == engine and v.get("eligibility") in eligibilities
    ]
    if only_ids:
        want = [x.strip() for x in only_ids if x.strip()]
        by_vid = {v["voice_id"]: v for v in candidates}
        unknown = [x for x in want if x not in by_vid]
        if unknown:
            raise ValueError(f"Requested --voices not in eligible candidates: {unknown}")
        candidates = [by_vid[x] for x in want]
    return candidates


def ensure_wav_dir_outside_repo(wav_dir: Path, repo_root: Path = REPO_ROOT) -> Path:
    """Guardrail: refuse to save raw audition WAVs inside the git repository."""
    resolved_wav = wav_dir.resolve()
    resolved_repo = repo_root.resolve()
    try:
        resolved_wav.relative_to(resolved_repo)
    except ValueError:
        return resolved_wav
    raise ValueError(
        f"--wav-dir ({resolved_wav}) is inside the git repository ({resolved_repo}). "
        f"Save raw WAVs outside git (e.g. Google Drive or /tmp/audition_wavs)."
    )


# ============================================================================
# Acoustic measurements: duration, ebur128 LUFS, pure-numpy YIN pitch p10-p90
# ============================================================================

def measure_wav_duration(wav_path: Path) -> float:
    """Measure WAV duration using align_tts.probe_audio_duration with wave fallback."""
    dur = align_tts.probe_audio_duration(wav_path)
    if dur > 0.0:
        return round(dur, 4)
    with wave.open(str(wav_path), "rb") as wf:
        frames = wf.getnframes()
        sr = wf.getframerate()
    if sr <= 0:
        return 0.0
    return round(frames / float(sr), 4)


def load_mono_wav_f32(wav_path: Path) -> tuple[np.ndarray, int]:
    """Read a PCM WAV file into a mono float32 numpy array in [-1, 1]."""
    with wave.open(str(wav_path), "rb") as wf:
        channels = wf.getnchannels()
        sampwidth = wf.getsampwidth()
        sample_rate = wf.getframerate()
        raw = wf.readframes(wf.getnframes())

    if sampwidth == 2:
        arr = np.frombuffer(raw, dtype="<i2").astype(np.float32) / 32768.0
    elif sampwidth == 4:
        arr = np.frombuffer(raw, dtype="<i4").astype(np.float32) / 2147483648.0
    elif sampwidth == 1:
        arr = (np.frombuffer(raw, dtype=np.uint8).astype(np.float32) - 128.0) / 128.0
    else:
        raise ValueError(f"Unsupported WAV sample width: {sampwidth} bytes in {wav_path}")

    if channels > 1:
        arr = arr.reshape(-1, channels).mean(axis=1)
    return arr, int(sample_rate)


def parse_ebur128_output(stderr_text: str) -> dict[str, float | None]:
    """Parse FFmpeg ebur128=peak=true Summary block for Integrated LUFS, LRA, and True Peak."""
    summary_idx = stderr_text.rfind("Summary:")
    block = stderr_text[summary_idx:] if summary_idx != -1 else stderr_text

    m_i = re.search(
        r"Integrated\s+loudness:\s*(?:\r?\n)+\s*I:\s*([+-]?\d+(?:\.\d+)?)\s*LUFS",
        block,
        re.I,
    )
    m_lra = re.search(
        r"Loudness\s+range:\s*(?:\r?\n)+\s*LRA:\s*([+-]?\d+(?:\.\d+)?)\s*LU\b",
        block,
        re.I,
    )
    m_peak = re.search(
        r"True\s+peak:\s*(?:\r?\n)+\s*Peak:\s*([+-]?\d+(?:\.\d+)?)\s*dBFS",
        block,
        re.I,
    )

    if m_i is None:
        raise ValueError("Could not parse Integrated loudness (I: ... LUFS) from ffmpeg ebur128 output.")

    return {
        "integrated_lufs": round(float(m_i.group(1)), 1),
        "lra_lu": round(float(m_lra.group(1)), 1) if m_lra else None,
        "true_peak_dbfs": round(float(m_peak.group(1)), 1) if m_peak else None,
    }


def measure_ebur128(audio_path: Path) -> dict[str, float | None]:
    """Run ffmpeg ebur128=peak=true on an audio file and parse loudness metrics."""
    res = subprocess.run(
        [
            "ffmpeg", "-nostdin", "-hide_banner",
            "-i", str(audio_path),
            "-filter_complex", "ebur128=peak=true",
            "-f", "null", "-",
        ],
        capture_output=True,
        text=True,
        check=False,
    )
    if res.returncode != 0:
        raise RuntimeError(f"ffmpeg ebur128 failed for {audio_path}: {res.stderr.strip()}")
    return parse_ebur128_output(res.stderr)


def estimate_pitch_p10_p90(
    samples: np.ndarray,
    sample_rate: int,
    fmin: float = 65.0,
    fmax: float = 420.0,
    hop_ms: float = 10.0,
    yin_threshold: float = 0.15,
) -> dict[str, Any]:
    """Estimate voiced f0 p10..p90 (Hz) using pure-numpy vectorized YIN (de Cheveigne & Kawahara 2002).

    Zero external dependencies beyond numpy; fast and accurate on speech & synthetic tones.
    """
    sig = np.asarray(samples, dtype=np.float64).reshape(-1)
    if sig.size == 0 or sample_rate <= 0:
        return {"pitch_hz_p10_p90": None, "p50_hz": None, "voiced_frames": 0, "total_frames": 0}

    global_rms = float(np.sqrt(np.mean(sig * sig)))
    if global_rms < 1e-5:
        return {"pitch_hz_p10_p90": None, "p50_hz": None, "voiced_frames": 0, "total_frames": 0}

    tau_min = max(2, int(math.floor(sample_rate / fmax)))
    tau_max = int(math.ceil(sample_rate / fmin))
    window_w = max(int(round(0.025 * sample_rate)), tau_max)
    frame_len = window_w + tau_max + 2
    hop = max(1, int(round((hop_ms / 1000.0) * sample_rate)))

    if sig.size < frame_len:
        return {"pitch_hz_p10_p90": None, "p50_hz": None, "voiced_frames": 0, "total_frames": 0}

    n_frames = 1 + (sig.size - frame_len) // hop
    idx = np.arange(frame_len)[None, :] + (np.arange(n_frames) * hop)[:, None]
    frames = sig[idx]

    frames = frames - np.mean(frames, axis=1, keepdims=True)
    rms = np.sqrt(np.mean(frames * frames, axis=1))
    energy_floor = max(1e-3, 0.02 * global_rms)
    active_frames = frames[rms >= energy_floor]

    if active_frames.shape[0] == 0:
        return {"pitch_hz_p10_p90": None, "p50_hz": None, "voiced_frames": 0, "total_frames": int(n_frames)}

    # Vectorized YIN difference function via FFT cross-correlation:
    # d(tau) = E0 + E_tau - 2 * sum_{j=0}^{W-1} x[j] * x[j+tau]
    n_fft = 1 << int(math.ceil(math.log2(window_w + tau_max + window_w + 1)))
    a = active_frames[:, :window_w]
    b = active_frames[:, :window_w + tau_max + 1]

    fa = np.fft.rfft(a, n=n_fft, axis=1)
    fb = np.fft.rfft(b, n=n_fft, axis=1)
    corr = np.fft.irfft(np.conj(fa) * fb, n=n_fft, axis=1)[:, :tau_max + 1]

    sq = b * b
    cs = np.concatenate([np.zeros((sq.shape[0], 1), dtype=np.float64), np.cumsum(sq, axis=1)], axis=1)
    e0 = cs[:, window_w:window_w + 1]
    taus = np.arange(tau_max + 1)
    e_tau = cs[:, taus + window_w] - cs[:, taus]

    diff = np.maximum(0.0, e0 + e_tau - 2.0 * corr)

    cmndf = np.ones_like(diff)
    cum = np.cumsum(diff[:, 1:], axis=1)
    tau_idx = np.arange(1, tau_max + 1, dtype=np.float64)[None, :]
    cmndf[:, 1:] = diff[:, 1:] * tau_idx / np.maximum(cum, 1e-12)

    voiced_f0: list[float] = []
    for row in cmndf:
        tau_best = -1
        t = tau_min
        while t <= tau_max:
            if row[t] < yin_threshold:
                while t + 1 <= tau_max and row[t + 1] < row[t]:
                    t += 1
                tau_best = t
                break
            t += 1
        if tau_best == -1:
            continue

        tau_interp = float(tau_best)
        if tau_min < tau_best < tau_max:
            s0, s1, s2 = row[tau_best - 1], row[tau_best], row[tau_best + 1]
            denom = 2.0 * (s0 - 2.0 * s1 + s2)
            if abs(denom) > 1e-12:
                delta = (s0 - s2) / denom
                if -0.5 <= delta <= 0.5:
                    tau_interp = tau_best + delta

        f0 = sample_rate / tau_interp
        if fmin <= f0 <= fmax:
            voiced_f0.append(f0)

    if len(voiced_f0) < 3:
        return {
            "pitch_hz_p10_p90": None,
            "p50_hz": None,
            "voiced_frames": len(voiced_f0),
            "total_frames": int(n_frames),
        }

    arr_f0 = np.asarray(voiced_f0, dtype=np.float64)
    p10 = int(round(float(np.percentile(arr_f0, 10))))
    p50 = int(round(float(np.percentile(arr_f0, 50))))
    p90 = int(round(float(np.percentile(arr_f0, 90))))
    return {
        "pitch_hz_p10_p90": [p10, p90],
        "p50_hz": p50,
        "voiced_frames": int(arr_f0.size),
        "total_frames": int(n_frames),
    }


# ============================================================================
# Whisper transcription & alignment (reusing align_tts.py)
# ============================================================================

def _is_exact_item_match(item: dict[str, Any], whisper_str: str) -> bool:
    """Return True iff whisper_str is an exact canonical/spoken/numeric match for item."""
    if not whisper_str:
        return False
    w_norms = [align_tts._norm_token(tok) for tok in whisper_str.split() if align_tts._norm_token(tok)]
    if not w_norms:
        return False
    joined = "".join(w_norms)
    canon_joined = align_tts._canonical_whisper_key(joined)
    forms = item.get("forms") or set()
    d_norm = align_tts._norm_token(item["w"])

    if joined in forms or canon_joined in forms or joined == d_norm or canon_joined == d_norm:
        return True

    if len(w_norms) == 1:
        w0 = w_norms[0]
        if w0.isdigit():
            if w0 in forms:
                return True
            w_forms = align_tts._number_spoken_forms(w0)
            if w_forms & forms:
                return True
    return False


def align_clip_transcript(
    display_text: str,
    spoken_text: str,
    clip_dur: float,
    whisper_words: list[dict[str, Any]],
) -> dict[str, Any]:
    """Align Whisper word timestamps to a test clip using align_tts.align_whisper_to_script.

    Honestly reports BOTH unmatched words (dropped/wildly misheard) AND fuzzy substitutions
    (matched by DP but not an exact lexical/numeric/acronym equivalent).
    """
    scene = {
        "id": 0,
        "start": 0.0,
        "dur": max(0.1, float(clip_dur)),
        "narration": display_text,
        "narration_spoken": spoken_text,
        "anchors": [],
    }
    aligned_scenes, _aligned_words, alignment_warnings = align_tts.align_whisper_to_script(
        [scene],
        whisper_words,
    )
    items = align_tts.map_display_to_spoken_tokens(display_text, spoken_text)
    sc_words = aligned_scenes[0]["words"]

    mismatches: list[dict[str, Any]] = []
    exact_count = 0
    for item, entry in zip(items, sc_words):
        expected_clean = align_tts._clean_token(entry["w"]) or entry["w"]
        spoken_raw = str(entry.get("spoken_w") or expected_clean)
        spoken_clean = align_tts._clean_token(spoken_raw) or spoken_raw
        if not entry.get("matched"):
            mismatches.append({
                "expected": expected_clean,
                "expected_spoken": spoken_clean,
                "heard": None,
                "kind": "unmatched",
                "label": f"{spoken_clean} (missed)",
            })
        else:
            heard = str(entry.get("whisper_w") or "").strip()
            heard_clean = align_tts._clean_token(heard) or heard
            if _is_exact_item_match(item, heard):
                exact_count += 1
            else:
                mismatches.append({
                    "expected": expected_clean,
                    "expected_spoken": spoken_clean,
                    "heard": heard_clean,
                    "kind": "substituted",
                    "label": f"{spoken_clean} -> {heard_clean}",
                })

    total_items = len(items)
    raw_transcript = " ".join(str(w.get("w", "")).strip() for w in whisper_words if str(w.get("w", "")).strip())
    return {
        "whisper_transcript": raw_transcript,
        "total_items": total_items,
        "exact_matched_items": exact_count,
        "word_accuracy": round(exact_count / total_items, 4) if total_items else 1.0,
        "whisper_recovered_all": len(mismatches) == 0,
        "mismatches": mismatches,
        "unmatched_words": list(aligned_scenes[0].get("unmatched_words") or []),
        "alignment_warnings": alignment_warnings,
    }


class SharedWhisperTranscriber:
    """Loads faster-whisper once across all audition clips while reusing align_tts audio decode."""

    def __init__(self, model_size: str = "base", lang: str = "en"):
        self.model_size = model_size
        self.lang = lang
        self._model = None
        self.backend = "faster-whisper"
        self.device = "cpu"
        self.compute_type = "int8"

    def _ensure_model(self):
        if self._model is not None:
            return self._model
        align_tts.preload_cuda_cu12_libs()
        from faster_whisper import WhisperModel  # type: ignore

        device = "cpu"
        compute_type = "int8"
        try:
            import ctranslate2  # type: ignore
            if ctranslate2.get_cuda_device_count() > 0:
                device = "cuda"
                compute_type = "float16"
        except Exception:
            pass

        try:
            print(f"[WHISPER] Loading faster-whisper ({self.model_size}, {device}/{compute_type})...")
            self._model = WhisperModel(self.model_size, device=device, compute_type=compute_type)
            self.device = device
            self.compute_type = compute_type
        except RuntimeError as exc:
            if device == "cuda":
                print(f"[WARN] faster-whisper CUDA failed ({exc}); falling back to cpu/int8...")
                self._model = WhisperModel(self.model_size, device="cpu", compute_type="int8")
                self.device = "cpu"
                self.compute_type = "int8"
            else:
                raise
        return self._model

    def transcribe(self, wav_path: Path) -> list[dict[str, Any]]:
        model = self._ensure_model()
        audio_f32 = align_tts.decode_audio_16k_mono_f32(wav_path)
        for attempt in range(2):
            try:
                segments, _info = model.transcribe(
                    audio_f32,
                    language=self.lang,
                    word_timestamps=True,
                    vad_filter=True,
                )
                words: list[dict[str, Any]] = []
                for seg in segments:
                    for w in (seg.words or []):
                        tok = (w.word or "").strip()
                        if not tok:
                            continue
                        t0 = round(float(w.start), 3)
                        t1 = round(max(float(w.end), t0 + 0.05), 3)
                        words.append({"w": tok, "t0": t0, "t1": t1, "scene_id": 0})
                return words
            except RuntimeError as exc:
                if attempt == 0 and self.device == "cuda":
                    from faster_whisper import WhisperModel  # type: ignore
                    print(f"[WARN] faster-whisper CUDA transcribe failed ({exc}); falling back to cpu/int8...")
                    self._model = WhisperModel(self.model_size, device="cpu", compute_type="int8")
                    self.device = "cpu"
                    self.compute_type = "int8"
                    model = self._model
                    continue
                raise
        return []


# ============================================================================
# Audio concatenation, preview MP3 export & 15 MB size guardrail
# ============================================================================

def concat_wavs_with_silence(
    wav_paths: list[Path],
    out_wav: Path,
    pause_s: float = 0.5,
    sample_rate: int = 24000,
) -> float:
    """Concatenate mono WAV clips with clean digital silence gaps; write 24 kHz mono PCM16 WAV."""
    if not wav_paths:
        raise ValueError("No WAV paths provided for concatenation.")

    silence = np.zeros(max(0, int(round(pause_s * sample_rate))), dtype=np.float32)
    parts: list[np.ndarray] = []
    for i, wp in enumerate(wav_paths):
        arr, sr = load_mono_wav_f32(wp)
        if sr != sample_rate:
            raise ValueError(f"Expected {sample_rate} Hz WAV, got {sr} Hz for {wp}")
        if i > 0 and silence.size > 0:
            parts.append(silence)
        parts.append(arr.astype(np.float32))

    full = np.concatenate(parts)
    out_wav.parent.mkdir(parents=True, exist_ok=True)
    align_tts._write_float32_wav(full, sample_rate, out_wav)
    return round(full.size / float(sample_rate), 4)


def export_preview_mp3(concat_wav: Path, out_mp3: Path, bitrate: str = "64k") -> int:
    """Export mono 64 kbps MP3 preview via FFmpeg (no atempo/speed modification)."""
    out_mp3.parent.mkdir(parents=True, exist_ok=True)
    res = subprocess.run(
        [
            "ffmpeg", "-nostdin", "-hide_banner", "-loglevel", "error", "-y",
            "-i", str(concat_wav),
            "-ac", "1", "-ar", "24000",
            "-c:a", "libmp3lame", "-b:a", bitrate,
            str(out_mp3),
        ],
        capture_output=True,
        text=True,
        check=False,
    )
    if res.returncode != 0 or not out_mp3.exists():
        raise RuntimeError(f"FFmpeg MP3 export failed for {out_mp3}: {res.stderr.strip()}")
    return int(out_mp3.stat().st_size)


def compute_previews_size_mb(
    preview_dir: Path,
    warn_limit_mb: float = PREVIEW_SIZE_WARN_MB,
) -> dict[str, Any]:
    """Compute total size of MP3 previews in preview_dir and flag if > warn_limit_mb."""
    mp3s = sorted(preview_dir.glob("*.mp3")) if preview_dir.exists() else []
    total_bytes = sum(p.stat().st_size for p in mp3s)
    total_mb = total_bytes / (1024.0 * 1024.0)
    exceeds = total_mb > warn_limit_mb
    if exceeds:
        print(
            f"[WARNING] Previews directory {preview_dir} is {total_mb:.2f} MB "
            f"({len(mp3s)} files), EXCEEDING the {warn_limit_mb:.1f} MB git budget!",
            file=sys.stderr,
        )
    return {
        "file_count": len(mp3s),
        "total_bytes": total_bytes,
        "total_mb": round(total_mb, 3),
        "limit_mb": warn_limit_mb,
        "exceeds_limit": exceeds,
    }


# ============================================================================
# Safe voices.json updater & review_sheet.md generator
# ============================================================================

def apply_audition_results_to_catalog(
    catalog: dict[str, Any],
    results: dict[str, Any],
    measured_on: str | None = None,
) -> dict[str, Any]:
    """Update ONLY measured.*, preview, and status (unaudited -> audited) in voices.json.

    HARD RULES:
      - NEVER touch human.* (character_tags, suited_niches, avoid_niches, notes, reviewed_by, reviewed_on).
      - NEVER set status to 'approved' or 'rejected'.
      - NEVER touch official.*, eligibility, or non-audited voices.
    """
    updated = copy.deepcopy(catalog)
    run_date = measured_on or str(results.get("measured_on") or dt.date.today().isoformat())
    test_text_id = str(results.get("test_text_id") or "A+B+C")

    by_voice_id = {
        str(entry["voice_id"]): entry
        for entry in results.get("voices", [])
        if isinstance(entry, dict) and entry.get("voice_id")
    }

    for voice in updated.get("voices", []):
        vid = str(voice.get("voice_id") or "")
        if vid not in by_voice_id:
            continue
        res = by_voice_id[vid]
        orig_human = copy.deepcopy(voice.get("human"))
        orig_status = voice.get("status")

        measured = voice.setdefault("measured", {})
        measured["spoken_wps"] = res["spoken_wps"]
        measured["pitch_hz_p10_p90"] = res["pitch_hz_p10_p90"]
        measured["integrated_lufs"] = res["integrated_lufs"]
        measured["test_text_id"] = str(res.get("test_text_id") or test_text_id)
        measured["measured_on"] = str(res.get("measured_on") or run_date)

        if res.get("preview"):
            voice["preview"] = str(res["preview"])

        # Status lifecycle: ONLY unaudited -> audited (never approved / rejected)
        if orig_status == "unaudited":
            voice["status"] = "audited"
        elif orig_status in ("approved", "rejected"):
            voice["status"] = orig_status
        else:
            voice["status"] = "audited"

        # Strict post-condition invariants
        if voice.get("human") != orig_human:
            raise AssertionError(f"HARD RULE VIOLATION: human.* mutated for {vid}")
        if orig_status == "unaudited" and voice.get("status") != "audited":
            raise AssertionError(f"HARD RULE VIOLATION: expected audited status for {vid}, got {voice.get('status')}")
        if orig_status not in ("approved", "rejected") and voice.get("status") in ("approved", "rejected"):
            raise AssertionError(f"HARD RULE VIOLATION: script attempted to set human decision status on {vid}")

    json.loads(json.dumps(updated, ensure_ascii=False))
    return updated


def _escape_md_cell(text: str) -> str:
    return text.replace("|", "\\|").replace("\n", " ").strip()


_FALLBACK_PREFERRED_TAGS: tuple[str, ...] = (
    "archival", "articulate", "authoritative", "calm", "cinematic", "clean", "clear",
    "conversational", "crisp", "curious", "deep", "documentary", "dry", "engaging",
    "friendly", "gentle", "intimate", "journalistic", "measured", "neutral", "precise",
    "reflective", "serious", "sharp", "slow", "steady", "suspenseful", "warm", "witty",
)
_FALLBACK_AVOID_TAGS: tuple[str, ...] = (
    "aggressive", "announcer", "breathy", "bubbly", "cartoonish", "cold", "fast",
    "harsh", "hyper", "melodramatic", "monotone-flat", "overly-emotional", "perky",
    "robotic", "rushed", "sleepy", "theatrical", "whispery",
)


def _load_tone_tag_vocabulary(tones_json: Path = DEFAULT_TONES_JSON) -> tuple[list[str], list[str]]:
    """Collect sorted unique preferred_human_tags & avoid_human_tags from tones.json."""
    preferred: set[str] = set()
    avoid: set[str] = set()
    try:
        if tones_json.is_file():
            data = json.loads(tones_json.read_text(encoding="utf-8"))
            for tone in data.get("tones", []):
                criteria = (tone or {}).get("kriteria_voice") or {}
                for tag in criteria.get("preferred_human_tags") or []:
                    t = str(tag).strip()
                    if t:
                        preferred.add(t)
                for tag in criteria.get("avoid_human_tags") or []:
                    t = str(tag).strip()
                    if t:
                        avoid.add(t)
    except Exception:
        pass
    if not preferred:
        preferred = set(_FALLBACK_PREFERRED_TAGS)
    if not avoid:
        avoid = set(_FALLBACK_AVOID_TAGS)
    return sorted(preferred), sorted(avoid)


def generate_review_sheet_md(
    catalog: dict[str, Any],
    results: dict[str, Any] | None = None,
    preview_summary: dict[str, Any] | None = None,
    tones_json: Path = DEFAULT_TONES_JSON,
) -> str:
    """Generate voices/audition/review_sheet.md for human review by ear.

    All human columns (Character Tags, Suited Niches, Avoid Niches, Decision, Notes)
    are left strictly EMPTY for a person to fill after listening.
    """
    candidates = select_candidate_voices(catalog)
    res_by_vid: dict[str, dict[str, Any]] = {}
    if results:
        for entry in results.get("voices", []):
            if isinstance(entry, dict) and entry.get("voice_id"):
                res_by_vid[str(entry["voice_id"])] = entry

    measured_on = (results or {}).get("measured_on") or "pending"
    test_text_id = (results or {}).get("test_text_id") or "A+B+C"
    preferred_tags, avoid_tags = _load_tone_tag_vocabulary(tones_json)
    pref_str = ", ".join(f"`{t}`" for t in preferred_tags)
    avoid_str = ", ".join(f"`{t}`" for t in avoid_tags)

    lines = [
        "# Kokoro Voice Audition — Human Review Sheet",
        "",
        f"- **Audition date:** {measured_on}",
        "- **Settings:** Kokoro-82M, `speed=1.0`, ZERO time-stretch/`atempo`, 24 kHz mono WAV -> 64 kbps mono MP3 (0.5s pause between Texts A, B, C).",
        f"- **Test texts:** `{test_text_id}` from [test_texts.md](./test_texts.md)",
        f"- **`spoken_wps` formula:** `{SPOKEN_WPS_FORMULA}`",
    ]
    if preview_summary:
        budget_flag = "WARNING: EXCEEDS 15 MB BUDGET" if preview_summary.get("exceeds_limit") else "within 15 MB budget"
        lines.append(
            f"- **Previews total size:** `{preview_summary['total_mb']:.2f} MB` "
            f"({preview_summary['file_count']} MP3 files; {budget_flag})"
        )
    lines.extend([
        "",
        "> **Human Review Instructions:** Listen to each MP3 preview in order, then fill the five empty columns on the right. "
        "Agents NEVER fill `human.*` or set `approved`/`rejected`.",
        "",
        "## Tag Vocabulary (for `Character Tags`)",
        "",
        "Sourced from `skills/editorial-motion/data/tones.json` (`preferred_human_tags` & `avoid_human_tags`) so manual review tags align with automated tone matching:",
        f"- **Preferred tags:** {pref_str}",
        f"- **Avoid / caution tags:** {avoid_str}",
        "",
        "| voice_id | Eligibility | Official Grade | Preview | spoken_wps | Integrated LUFS | Pitch p10-p90 (Hz) | Misread / Misrecognized Words | Character Tags | Suited Niches | Avoid Niches | Decision (approve/reject) | Notes |",
        "|---|---|---|---|---:|---:|---|---|---|---|---|---|---|",
    ])

    for v in candidates:
        vid = str(v["voice_id"])
        elig = str(v.get("eligibility") or "")
        grade = str((v.get("official") or {}).get("grade") or "-")
        measured = v.get("measured") or {}
        res = res_by_vid.get(vid, {})

        raw_preview = str(res.get("preview") or v.get("preview") or "").strip()
        if raw_preview.startswith("/"):
            preview_link = f"`{Path(raw_preview).name}` (Drive)"
        elif raw_preview:
            rel_preview = raw_preview if raw_preview.startswith("../") else f"../{raw_preview.lstrip('./')}"
            preview_link = f"[{Path(raw_preview).name}]({rel_preview})"
        else:
            rel_preview = f"../previews/kokoro__{vid}.mp3"
            preview_link = f"[kokoro__{vid}.mp3]({rel_preview})"

        wps_val = res.get("spoken_wps", measured.get("spoken_wps"))
        wps_str = f"{float(wps_val):.2f}" if wps_val is not None else "-"

        lufs_val = res.get("integrated_lufs", measured.get("integrated_lufs"))
        lufs_str = f"{float(lufs_val):.1f}" if lufs_val is not None else "-"

        pitch_val = res.get("pitch_hz_p10_p90", measured.get("pitch_hz_p10_p90"))
        if isinstance(pitch_val, (list, tuple)) and len(pitch_val) == 2:
            pitch_str = f"{pitch_val[0]}-{pitch_val[1]}"
        else:
            pitch_str = "-"

        misreads = res.get("misread_words")
        if misreads is None:
            misread_str = "-"
        elif len(misreads) == 0:
            misread_str = "None"
        else:
            misread_str = _escape_md_cell("; ".join(str(m) for m in misreads))

        lines.append(
            f"| `{vid}` | {elig} | {grade} | {preview_link} | {wps_str} | {lufs_str} | {pitch_str} | {misread_str} |  |  |  |  |  |"
        )

    lines.append("")
    return "\n".join(lines)


# ============================================================================
# Full audition execution (Colab Python 3.12 Kokoro venv)
# ============================================================================

def run_full_audition(
    catalog: dict[str, Any],
    candidates: list[dict[str, Any]],
    texts: dict[str, dict[str, Any]],
    wav_dir: Path,
    preview_dir: Path,
    whisper_model: str = "base",
    pause_s: float = 0.5,
) -> dict[str, Any]:
    """Synthesize A/B/C for every candidate voice, measure acoustics & Whisper alignment, export MP3s."""
    wav_dir.mkdir(parents=True, exist_ok=True)
    preview_dir.mkdir(parents=True, exist_ok=True)

    shared_pipes: dict[str, Any] = {}
    whisper_runner = SharedWhisperTranscriber(model_size=whisper_model, lang="en")
    measured_on = dt.date.today().isoformat()

    voice_results: list[dict[str, Any]] = []
    for idx, v in enumerate(candidates, start=1):
        vid = str(v["voice_id"])
        lcode = align_tts._kokoro_lang_code("en", vid)
        print(f"\n[{idx}/{len(candidates)}] Auditioning Kokoro voice: {vid} (lang_code={lcode!r}, speed=1.0, zero atempo)")

        synth = align_tts.TTSSynthesizer(engine="kokoro", voice=vid, lang="en", speed=1.0)
        if lcode in shared_pipes:
            synth._kokoro_pipe = shared_pipes[lcode]

        clip_wavs: list[Path] = []
        clips_report: dict[str, dict[str, Any]] = {}
        all_misread_labels: list[str] = []
        total_spoken_words = 0
        total_clip_dur = 0.0

        for tid in REQUIRED_TEXT_IDS:
            t_info = texts[tid]
            clip_stem = wav_dir / f"kokoro__{vid}__{tid}"
            wav_path = synth.synthesize(t_info["spoken_text"], clip_stem)
            shared_pipes[lcode] = synth._kokoro_pipe
            clip_wavs.append(wav_path)

            clip_dur = measure_wav_duration(wav_path)
            if clip_dur <= 0:
                raise RuntimeError(f"Zero duration WAV generated for {vid} text {tid}: {wav_path}")

            spoken_wc = int(t_info["spoken_word_count"])
            clip_wps = round(spoken_wc / clip_dur, 2)
            total_spoken_words += spoken_wc
            total_clip_dur += clip_dur

            ebur = measure_ebur128(wav_path)
            samples, sr = load_mono_wav_f32(wav_path)
            pitch_info = estimate_pitch_p10_p90(samples, sr)

            whisper_words = whisper_runner.transcribe(wav_path)
            align_info = align_clip_transcript(
                display_text=t_info["display_text"],
                spoken_text=t_info["spoken_text"],
                clip_dur=clip_dur,
                whisper_words=whisper_words,
            )
            for mm in align_info["mismatches"]:
                all_misread_labels.append(f"[{tid}] {mm['label']}")

            clips_report[tid] = {
                "wav_file": str(wav_path),
                "clip_dur_s": round(clip_dur, 3),
                "spoken_word_count": spoken_wc,
                "spoken_wps": clip_wps,
                "integrated_lufs": ebur["integrated_lufs"],
                "lra_lu": ebur["lra_lu"],
                "true_peak_dbfs": ebur["true_peak_dbfs"],
                "pitch_hz_p10_p90": pitch_info["pitch_hz_p10_p90"],
                "pitch_p50_hz": pitch_info["p50_hz"],
                "whisper_transcript": align_info["whisper_transcript"],
                "word_accuracy": align_info["word_accuracy"],
                "whisper_recovered_all": align_info["whisper_recovered_all"],
                "mismatches": align_info["mismatches"],
            }
            print(
                f"  Text {tid}: {clip_dur:.2f}s | {spoken_wc}w ({clip_wps:.2f} w/s) | "
                f"{ebur['integrated_lufs']:.1f} LUFS | pitch={pitch_info['pitch_hz_p10_p90']} Hz | "
                f"mismatches={len(align_info['mismatches'])}"
            )

        concat_wav = wav_dir / f"kokoro__{vid}__ABC_concat.wav"
        preview_dur_s = concat_wavs_with_silence(clip_wavs, concat_wav, pause_s=pause_s, sample_rate=24000)

        overall_ebur = measure_ebur128(concat_wav)
        concat_samples, concat_sr = load_mono_wav_f32(concat_wav)
        overall_pitch = estimate_pitch_p10_p90(concat_samples, concat_sr)
        overall_wps = round(total_spoken_words / total_clip_dur, 2)

        preview_mp3 = preview_dir / f"kokoro__{vid}.mp3"
        mp3_bytes = export_preview_mp3(concat_wav, preview_mp3, bitrate="64k")

        voice_results.append({
            "id": v["id"],
            "voice_id": vid,
            "official_grade": (v.get("official") or {}).get("grade"),
            "eligibility": v.get("eligibility"),
            "spoken_word_count_total": total_spoken_words,
            "raw_clip_dur_total_s": round(total_clip_dur, 3),
            "preview_dur_s": round(preview_dur_s, 3),
            "spoken_wps": overall_wps,
            "pitch_hz_p10_p90": overall_pitch["pitch_hz_p10_p90"],
            "pitch_p50_hz": overall_pitch["p50_hz"],
            "integrated_lufs": overall_ebur["integrated_lufs"],
            "lra_lu": overall_ebur["lra_lu"],
            "true_peak_dbfs": overall_ebur["true_peak_dbfs"],
            "test_text_id": "+".join(REQUIRED_TEXT_IDS),
            "measured_on": measured_on,
            "preview": f"previews/kokoro__{vid}.mp3",
            "preview_bytes": mp3_bytes,
            "misread_words": all_misread_labels,
            "whisper_recovered_all": len(all_misread_labels) == 0,
            "clips": clips_report,
        })
        print(
            f"  => OVERALL {vid}: {overall_wps:.2f} w/s | {overall_ebur['integrated_lufs']:.1f} LUFS | "
            f"pitch={overall_pitch['pitch_hz_p10_p90']} Hz | preview={mp3_bytes / 1024:.1f} KB"
        )

    preview_summary = compute_previews_size_mb(preview_dir, warn_limit_mb=PREVIEW_SIZE_WARN_MB)
    return {
        "schema_version": 1,
        "engine": "kokoro",
        "speed": 1.0,
        "time_stretch_applied": False,
        "sample_rate_hz": 24000,
        "preview_bitrate": "64k",
        "inter_clip_pause_s": pause_s,
        "whisper_model": whisper_model,
        "whisper_backend": f"{whisper_runner.backend} ({whisper_runner.device}/{whisper_runner.compute_type})",
        "measured_on": measured_on,
        "test_text_id": "+".join(REQUIRED_TEXT_IDS),
        "spoken_wps_formula": SPOKEN_WPS_FORMULA,
        "test_texts": {
            tid: {
                "title": texts[tid]["title"],
                "spoken_word_count": texts[tid]["spoken_word_count"],
                "spoken_text": texts[tid]["spoken_text"],
            }
            for tid in REQUIRED_TEXT_IDS
        },
        "previews_summary": preview_summary,
        "voices": voice_results,
    }


# ============================================================================
# CLI
# ============================================================================

def build_arg_parser() -> argparse.ArgumentParser:
    p = argparse.ArgumentParser(
        description="Audition eligible Kokoro voices (speed=1.0, zero atempo), measure acoustics & Whisper alignment, export 64kbps mono previews."
    )
    p.add_argument("--voices-json", type=Path, default=DEFAULT_VOICES_JSON, help="Path to voices/voices.json")
    p.add_argument("--test-texts", type=Path, default=DEFAULT_TEST_TEXTS, help="Path to voices/audition/test_texts.md")
    p.add_argument("--preview-dir", type=Path, default=DEFAULT_PREVIEW_DIR, help="Output directory for mono 64kbps preview MP3s")
    p.add_argument("--review-sheet", type=Path, default=DEFAULT_REVIEW_SHEET, help="Output path for voices/audition/review_sheet.md")
    p.add_argument(
        "--wav-dir",
        type=Path,
        default=None,
        help="External directory (OUTSIDE git repo, e.g. Google Drive) for raw 24kHz mono WAVs",
    )
    p.add_argument("--results-out", type=Path, default=None, help="Where to save detailed audition_results.json (default: <wav-dir>/audition_results.json)")
    p.add_argument("--whisper-model", default="base", help="faster-whisper model size (default: base)")
    p.add_argument("--pause-s", type=float, default=0.5, help="Silence gap (seconds) between texts A, B, C in preview MP3 (default: 0.5)")
    p.add_argument("--voices", default=None, help="Optional comma-separated subset of eligible voice_ids (e.g. af_heart,bm_george)")
    p.add_argument("--dry-run", action="store_true", help="Validate schemas, test_texts.md, spoken word counts, candidates, and paths without Kokoro/GPU")
    p.add_argument(
        "--apply-results",
        type=Path,
        default=None,
        help="Apply a saved audition_results.json (e.g. from Colab) to voices.json and generate review_sheet.md",
    )
    p.add_argument("--no-update-catalog", action="store_true", help="Skip updating voices.json & review_sheet.md after a full run")
    return p


def main(argv: list[str] | None = None) -> int:
    parser = build_arg_parser()
    args = parser.parse_args(argv)

    catalog = load_voices_catalog(args.voices_json)
    texts = parse_test_texts(args.test_texts, REQUIRED_TEXT_IDS)
    only_ids = [s.strip() for s in args.voices.split(",") if s.strip()] if args.voices else None
    candidates = select_candidate_voices(catalog, CANDIDATE_ELIGIBILITIES, engine="kokoro", only_ids=only_ids)

    # Mode 1: --apply-results <audition_results.json>
    if args.apply_results is not None:
        results_path = args.apply_results.resolve()
        if not results_path.exists():
            print(f"[ERROR] --apply-results file not found: {results_path}", file=sys.stderr)
            return 1
        results = json.loads(results_path.read_text(encoding="utf-8"))
        updated_catalog = apply_audition_results_to_catalog(catalog, results)
        args.voices_json.write_text(json.dumps(updated_catalog, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")

        preview_summary = compute_previews_size_mb(args.preview_dir, warn_limit_mb=PREVIEW_SIZE_WARN_MB)
        if preview_summary["file_count"] == 0 and isinstance(results.get("preview_summary"), dict) and results["preview_summary"].get("file_count", 0) > 0:
            preview_summary = results["preview_summary"]
        md = generate_review_sheet_md(updated_catalog, results=results, preview_summary=preview_summary)
        args.review_sheet.parent.mkdir(parents=True, exist_ok=True)
        args.review_sheet.write_text(md, encoding="utf-8")

        print(f"[APPLY] Updated {args.voices_json} ({len(results.get('voices', []))} voices -> measured.* + status=audited; human.* untouched)")
        print(f"[APPLY] Generated {args.review_sheet}")
        print(f"[PREVIEWS] {preview_summary['file_count']} MP3 files, total {preview_summary['total_mb']:.3f} MB (limit {PREVIEW_SIZE_WARN_MB:.1f} MB)")
        return 0

    # Mode 2: --dry-run (strictly side-effect-free validation)
    if args.dry_run:
        if args.wav_dir is not None:
            ensure_wav_dir_outside_repo(args.wav_dir)

        primary = [v for v in candidates if v.get("eligibility") == "primary_candidate"]
        secondary = [v for v in candidates if v.get("eligibility") == "secondary_candidate"]
        total_words = sum(texts[tid]["spoken_word_count"] for tid in REQUIRED_TEXT_IDS)

        print("=== KOKORO AUDITION DRY-RUN ===")
        print(f"align_tts reused  : {Path(align_tts.__file__).resolve()}")
        print(f"voices.json       : {args.voices_json.resolve()} (schema_version={catalog.get('schema_version')}, total_voices={len(catalog['voices'])})")
        print(f"eligible voices   : {len(candidates)} ({len(primary)} primary_candidate + {len(secondary)} secondary_candidate)")
        if only_ids is None and len(candidates) != 15:
            print(f"[WARN] Expected 15 eligible Kokoro voices, found {len(candidates)}!", file=sys.stderr)
        for v in candidates:
            grade = (v.get("official") or {}).get("grade")
            print(f"  - {v['voice_id']:14s} | {v['eligibility']:19s} | grade={str(grade):3s} | preview=previews/kokoro__{v['voice_id']}.mp3")

        print(f"test_texts.md     : {args.test_texts.resolve()}")
        for tid in REQUIRED_TEXT_IDS:
            ti = texts[tid]
            print(f"  - Text {tid}: {ti['spoken_word_count']:2d} spoken words | {ti['title']}")
        print(f"  - Total A+B+C   : {total_words} spoken words")
        print(f"spoken_wps formula: {SPOKEN_WPS_FORMULA}")
        print(f"preview_dir       : {args.preview_dir.resolve()}")
        print(f"review_sheet      : {args.review_sheet.resolve()}")
        print(f"wav_dir           : {args.wav_dir.resolve() if args.wav_dir else '(required for live run; must be outside git repo)'}")

        _ = generate_review_sheet_md(catalog)
        print("[PASS] Dry-run validation succeeded (zero files modified).")
        return 0

    # Mode 3: Full live audition run
    if args.wav_dir is None:
        print(
            "[ERROR] --wav-dir is required for live audition runs (must point outside the git repo, e.g. Google Drive).",
            file=sys.stderr,
        )
        return 2

    wav_dir = ensure_wav_dir_outside_repo(args.wav_dir)
    results = run_full_audition(
        catalog=catalog,
        candidates=candidates,
        texts=texts,
        wav_dir=wav_dir,
        preview_dir=args.preview_dir,
        whisper_model=args.whisper_model,
        pause_s=args.pause_s,
    )

    results_out = args.results_out if args.results_out else (wav_dir / "audition_results.json")
    results_out.parent.mkdir(parents=True, exist_ok=True)
    results_out.write_text(json.dumps(results, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")
    print(f"\n[SAVED] Detailed audition report: {results_out}")

    if not args.no_update_catalog:
        updated_catalog = apply_audition_results_to_catalog(catalog, results)
        args.voices_json.write_text(json.dumps(updated_catalog, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")
        md = generate_review_sheet_md(
            updated_catalog,
            results=results,
            preview_summary=results["previews_summary"],
        )
        args.review_sheet.parent.mkdir(parents=True, exist_ok=True)
        args.review_sheet.write_text(md, encoding="utf-8")
        print(f"[UPDATED] {args.voices_json} (measured.* + preview + status=audited; human.* untouched)")
        print(f"[UPDATED] {args.review_sheet}")

    ps = results["previews_summary"]
    print(f"[PREVIEWS] {ps['file_count']} MP3 files, total {ps['total_mb']:.3f} MB (budget <= {PREVIEW_SIZE_WARN_MB:.1f} MB)")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
