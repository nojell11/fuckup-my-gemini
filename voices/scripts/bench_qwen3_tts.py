#!/usr/bin/env python3
"""Colab T4 Benchmark Script for Qwen3-TTS (CustomVoice 0.6B, VoiceDesign 1.7B, Base 0.6B).

Official HuggingFace / GitHub model card findings (verified against QwenLM/Qwen3-TTS):
- Official 0.6B checkpoints on HuggingFace:
  * Qwen/Qwen3-TTS-12Hz-0.6B-CustomVoice (9 preset speakers; Instruction Control = No on official table)
  * Qwen/Qwen3-TTS-12Hz-0.6B-Base (3-second zero-shot voice cloning via create_voice_clone_prompt)
- Official VoiceDesign checkpoint:
  * Qwen/Qwen3-TTS-12Hz-1.7B-VoiceDesign (NO official 0.6B-VoiceDesign exists; 1.7B is ~3.4 GB in fp16,
    which fits on a 15 GB Colab T4 when loaded/unloaded cleanly between phases).
- Official native English CustomVoice speakers (2 of 9):
  * Ryan  — Dynamic male voice with a strong rhythmic drive (Native: English)
  * Aiden — Sunny American male voice with a clear midrange (Native: English)
  (The other 7 preset speakers are native Chinese/dialects, Japanese, or Korean.)
- Tesla T4 (Turing sm_75) notes:
  * FlashAttention-2 requires Ampere (sm_80+). On T4 sm_75, flash_attention_2 is unsupported and
    PyTorch native SDPA (attn_implementation="sdpa") is used.
  * T4 lacks native BF16 Tensor Cores; --dtype auto selects float16 on sm < 80 and bfloat16 on sm >= 80.
  * qwen-tts pins transformers==4.57.3 (conflicts with chatterbox-tts which pins transformers==4.46.3);
    run Qwen3-TTS and Chatterbox in separate Colab runtimes or virtualenvs.

HARD POLICY:
- NEVER uses any real human voice clip. The clone-reuse stability benchmark clones ONLY the synthetic
  voice generated in-run by Qwen3-TTS VoiceDesign itself ("design once -> save prompt -> reuse").
"""
from __future__ import annotations

import argparse
import array
import dataclasses
import gc
import hashlib
import importlib.metadata
import json
import math
import platform
import random
import re
import shutil
import statistics
import subprocess
import sys
import time
import wave
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

REPO_ROOT = Path(__file__).resolve().parent.parent.parent
DEFAULT_TEST_TEXTS = REPO_ROOT / "voices" / "audition" / "test_texts.md"
DEFAULT_PREVIEW_DIR = REPO_ROOT / "voices" / "previews" / "qwen3_t4"
DEFAULT_WAV_DIR = "/content/drive/MyDrive/editorial_motion_bench/qwen3_wavs"

OFFICIAL_QWEN3_TTS_METADATA: dict[str, Any] = {
    "github_repo": "https://github.com/QwenLM/Qwen3-TTS",
    "hf_collection": "https://huggingface.co/collections/Qwen/qwen3-tts",
    "license": "Apache-2.0",
    "python_package": "qwen-tts",
    "package_dependencies_note": (
        "qwen-tts 0.1.1 pins transformers==4.57.3, accelerate==1.12.0, librosa, torchaudio, "
        "soundfile, sox, onnxruntime, einops (install system `sox` via apt-get on Colab)."
    ),
    "models": {
        "custom_voice_06b": {
            "id": "Qwen/Qwen3-TTS-12Hz-0.6B-CustomVoice",
            "url": "https://huggingface.co/Qwen/Qwen3-TTS-12Hz-0.6B-CustomVoice",
            "instruction_control": False,
            "streaming": True,
        },
        "base_06b": {
            "id": "Qwen/Qwen3-TTS-12Hz-0.6B-Base",
            "url": "https://huggingface.co/Qwen/Qwen3-TTS-12Hz-0.6B-Base",
            "instruction_control": False,
            "streaming": True,
        },
        "voice_design_17b": {
            "id": "Qwen/Qwen3-TTS-12Hz-1.7B-VoiceDesign",
            "url": "https://huggingface.co/Qwen/Qwen3-TTS-12Hz-1.7B-VoiceDesign",
            "instruction_control": True,
            "streaming": True,
            "note": "No official 0.6B-VoiceDesign model exists; VoiceDesign is released at 1.7B only.",
        },
        "custom_voice_17b": {
            "id": "Qwen/Qwen3-TTS-12Hz-1.7B-CustomVoice",
            "url": "https://huggingface.co/Qwen/Qwen3-TTS-12Hz-1.7B-CustomVoice",
            "instruction_control": True,
            "streaming": True,
        },
        "base_17b": {
            "id": "Qwen/Qwen3-TTS-12Hz-1.7B-Base",
            "url": "https://huggingface.co/Qwen/Qwen3-TTS-12Hz-1.7B-Base",
            "instruction_control": False,
            "streaming": True,
        },
        "tokenizer": {
            "id": "Qwen/Qwen3-TTS-Tokenizer-12Hz",
            "url": "https://huggingface.co/Qwen/Qwen3-TTS-Tokenizer-12Hz",
        },
    },
    "native_english_custom_voice_speakers": [
        {
            "speaker": "Ryan",
            "native_language": "English",
            "description": "Dynamic male voice with a strong rhythmic drive",
        },
        {
            "speaker": "Aiden",
            "native_language": "English",
            "description": "Sunny American male voice with a clear midrange",
        },
    ],
    "other_custom_voice_speakers_non_english_native": [
        "Vivian (Chinese)",
        "Serena (Chinese)",
        "Uncle_Fu (Chinese)",
        "Dylan (Chinese / Beijing Dialect)",
        "Eric (Chinese / Sichuan Dialect)",
        "Ono_Anna (Japanese)",
        "Sohee (Korean)",
    ],
}

NARRATOR_DESCRIPTIONS: list[dict[str, str]] = [
    {
        "id": "calm_authoritative",
        "label": "Calm authoritative narrator",
        "instruct": (
            "Calm, authoritative male documentary narrator in his late 30s, steady unhurried cadence, "
            "clear American English articulation, resonant low-mid timbre, composed and informative."
        ),
    },
    {
        "id": "warm_narrator",
        "label": "Warm narrator",
        "instruct": (
            "Warm, approachable documentary narrator with a friendly conversational tone, "
            "clear natural English diction, gentle midrange warmth, engaging without sounding theatrical."
        ),
    },
    {
        "id": "flat_documentary",
        "label": "Flat documentary narrator",
        "instruct": (
            "Flat, restrained, matter-of-fact investigative documentary narrator, neutral objective tone, "
            "dry even delivery, crisp English pronunciation, minimal pitch variation."
        ),
    },
]


def load_text_a(test_texts_path: Path | str = DEFAULT_TEST_TEXTS) -> str:
    """Parse canonical '## Text A' spoken passage from voices/audition/test_texts.md."""
    path = Path(test_texts_path)
    if not path.exists():
        raise FileNotFoundError(f"Test texts file not found: {path}")
    raw = path.read_text(encoding="utf-8")
    m = re.search(
        r"^##\s+Text\s+A\b[^\n]*\n(.*?)(?=^##\s+|\Z)",
        raw,
        flags=re.MULTILINE | re.DOTALL,
    )
    if not m:
        raise ValueError(f"Could not find '## Text A' section in {path}")
    lines = [ln.strip() for ln in m.group(1).splitlines() if ln.strip()]
    text = re.sub(r"\s+", " ", " ".join(lines)).strip()
    if not text:
        raise ValueError(f"'## Text A' section in {path} is empty")
    return text


def count_spoken_words(text: str) -> dict[str, int]:
    """Count spoken-form words (splits hyphenated compounds like 'seventy-two' -> 2)."""
    whitespace_count = len(text.split())
    normalized = text.replace("—", " ").replace("–", " ").replace("-", " ")
    tokens = re.findall(r"[A-Za-z0-9]+(?:'[A-Za-z0-9]+)?", normalized)
    return {
        "spoken_word_count": len(tokens),
        "whitespace_word_count": whitespace_count,
    }


def _pkg_version(name: str) -> str:
    try:
        return importlib.metadata.version(name)
    except importlib.metadata.PackageNotFoundError:
        return "not_installed"
    except Exception as exc:
        return f"error:{exc}"


def _probe_nvidia_smi() -> dict[str, Any]:
    smi_bin = shutil.which("nvidia-smi")
    info: dict[str, Any] = {
        "binary": smi_bin,
        "available": False,
        "returncode": None,
        "driver_version": None,
        "cuda_runtime_version": None,
        "gpus": [],
        "error": None,
    }
    if not smi_bin:
        info["error"] = "nvidia-smi not found in PATH"
        return info
    try:
        res_full = subprocess.run([smi_bin], capture_output=True, text=True, timeout=15, check=False)
        info["returncode"] = res_full.returncode
        if res_full.returncode != 0:
            info["error"] = (res_full.stderr or res_full.stdout or "").strip() or (
                f"nvidia-smi exited with code {res_full.returncode}"
            )
            return info
        info["available"] = True
        drv_m = re.search(r"Driver Version:\s*([0-9.]+)", res_full.stdout)
        cuda_m = re.search(r"CUDA Version:\s*([0-9.]+)", res_full.stdout)
        if drv_m:
            info["driver_version"] = drv_m.group(1)
        if cuda_m:
            info["cuda_runtime_version"] = cuda_m.group(1)
        res_q = subprocess.run(
            [
                smi_bin,
                "--query-gpu=name,driver_version,memory.total,memory.free",
                "--format=csv,noheader",
            ],
            capture_output=True,
            text=True,
            timeout=15,
            check=False,
        )
        if res_q.returncode == 0 and res_q.stdout.strip():
            for line in res_q.stdout.strip().splitlines():
                parts = [p.strip() for p in line.split(",")]
                if len(parts) >= 4:
                    info["gpus"].append(
                        {
                            "name": parts[0],
                            "driver_version": parts[1],
                            "memory_total": parts[2],
                            "memory_free": parts[3],
                        }
                    )
                    if not info["driver_version"]:
                        info["driver_version"] = parts[1]
    except Exception as exc:
        info["error"] = str(exc)
    return info


def collect_environment() -> dict[str, Any]:
    """Log exact Python, PyTorch, CUDA, driver, GPU, and package versions without hiding errors."""
    warnings: list[str] = []
    nvidia_smi = _probe_nvidia_smi()

    torch_info: dict[str, Any] = {
        "installed": False,
        "version": None,
        "cuda_available": False,
        "version_cuda": None,
        "cudnn_version": None,
        "device_count": 0,
        "gpu_name": None,
        "gpu_compute_capability": None,
        "gpu_sm": None,
        "gpu_total_vram_mb": None,
        "bf16_supported": False,
        "import_error": None,
    }
    try:
        import torch  # type: ignore

        torch_info["installed"] = True
        torch_info["version"] = str(getattr(torch, "__version__", "unknown"))
        torch_info["version_cuda"] = getattr(torch.version, "cuda", None)
        cuda_ok = bool(torch.cuda.is_available())
        torch_info["cuda_available"] = cuda_ok
        if hasattr(torch.backends, "cudnn") and torch.backends.cudnn.is_available():
            torch_info["cudnn_version"] = torch.backends.cudnn.version()
        if cuda_ok:
            torch_info["device_count"] = int(torch.cuda.device_count())
            props = torch.cuda.get_device_properties(0)
            major, minor = int(props.major), int(props.minor)
            torch_info["gpu_name"] = str(props.name)
            torch_info["gpu_compute_capability"] = [major, minor]
            torch_info["gpu_sm"] = f"sm_{major}{minor}"
            torch_info["gpu_total_vram_mb"] = round(props.total_memory / (1024.0 * 1024.0), 2)
            try:
                torch_info["bf16_supported"] = bool(torch.cuda.is_bf16_supported())
            except Exception:
                torch_info["bf16_supported"] = major >= 8
    except Exception as exc:
        torch_info["import_error"] = str(exc)
        warnings.append(f"PyTorch not importable: {exc}")

    if nvidia_smi["available"] and torch_info["installed"] and not torch_info["cuda_available"]:
        warnings.append(
            "CRITICAL: nvidia-smi detects GPU "
            f"(driver={nvidia_smi['driver_version']}, cuda_runtime={nvidia_smi['cuda_runtime_version']}), "
            f"but torch.cuda.is_available() is False (torch={torch_info['version']}, "
            f"torch.version.cuda={torch_info['version_cuda']}). "
            "Likely outdated Colab NVIDIA driver or mismatched PyTorch CUDA wheel."
        )
    if nvidia_smi["driver_version"] and torch_info["version_cuda"]:
        try:
            drv_major = int(str(nvidia_smi["driver_version"]).split(".")[0])
            if drv_major < 525:
                warnings.append(
                    f"OLD_NVIDIA_DRIVER: driver {nvidia_smi['driver_version']} (< 525) may break CUDA 12.x PyTorch."
                )
        except ValueError:
            pass
    if not nvidia_smi["available"]:
        warnings.append(f"nvidia-smi unavailable: {nvidia_smi['error']}")

    pkg_names = [
        "qwen-tts",
        "torch",
        "torchaudio",
        "transformers",
        "accelerate",
        "flash-attn",
        "librosa",
        "soundfile",
        "sox",
        "onnxruntime",
        "einops",
        "numpy",
        "scipy",
        "pyloudnorm",
        "resemblyzer",
    ]
    packages = {p: _pkg_version(p) for p in pkg_names}
    binaries = {
        "ffmpeg": shutil.which("ffmpeg"),
        "ffprobe": shutil.which("ffprobe"),
        "sox": shutil.which("sox"),
    }
    if not binaries["ffmpeg"]:
        warnings.append("ffmpeg binary not found in PATH (needed for 64kbps mono MP3 preview export).")
    if not binaries["sox"]:
        warnings.append("system sox binary not found in PATH (qwen-tts audio utilities may expect sox on Linux).")

    return {
        "timestamp_utc": datetime.now(timezone.utc).isoformat(),
        "python_version": sys.version.split()[0],
        "platform": platform.platform(),
        "torch": torch_info,
        "nvidia_smi": nvidia_smi,
        "packages": packages,
        "binaries": binaries,
        "warnings": warnings,
    }


def probe_flash_attn(env_info: dict[str, Any]) -> dict[str, Any]:
    """Check whether flash_attention_2 is supported on the detected GPU (explicitly flags T4 sm_75)."""
    torch_info = env_info.get("torch", {})
    cc = torch_info.get("gpu_compute_capability")
    gpu_sm = torch_info.get("gpu_sm")
    gpu_name = torch_info.get("gpu_name")
    fa_ver = env_info.get("packages", {}).get("flash-attn", _pkg_version("flash-attn"))
    fa_installed = fa_ver != "not_installed" and not str(fa_ver).startswith("error:")

    if not torch_info.get("cuda_available"):
        return {
            "flash_attn_installed": fa_installed,
            "flash_attn_version": fa_ver,
            "gpu_name": gpu_name,
            "gpu_sm": gpu_sm,
            "supported_on_gpu": False,
            "usable": False,
            "recommended_backend": "sdpa",
            "reason": (
                "torch.cuda.is_available() is False; flash_attention_2 requires NVIDIA Ampere (sm_80+). "
                "Falling back to PyTorch sdpa."
            ),
        }

    if isinstance(cc, list) and len(cc) >= 2 and cc[0] < 8:
        return {
            "flash_attn_installed": fa_installed,
            "flash_attn_version": fa_ver,
            "gpu_name": gpu_name,
            "gpu_sm": gpu_sm,
            "supported_on_gpu": False,
            "usable": False,
            "recommended_backend": "sdpa",
            "reason": (
                f"FlashAttention-2 requires NVIDIA Ampere (sm_80) or newer. "
                f"Detected {gpu_name or 'GPU'} with compute capability {cc[0]}.{cc[1]} ({gpu_sm}, Turing / Tesla T4), "
                f"which does NOT support FlashAttention-2 kernels. Using PyTorch native sdpa fallback."
            ),
        }

    if not fa_installed:
        return {
            "flash_attn_installed": False,
            "flash_attn_version": fa_ver,
            "gpu_name": gpu_name,
            "gpu_sm": gpu_sm,
            "supported_on_gpu": True,
            "usable": False,
            "recommended_backend": "sdpa",
            "reason": (
                f"GPU {gpu_name} ({gpu_sm}) supports FlashAttention-2, but flash-attn is not installed. "
                f"Using PyTorch native sdpa fallback."
            ),
        }

    return {
        "flash_attn_installed": True,
        "flash_attn_version": fa_ver,
        "gpu_name": gpu_name,
        "gpu_sm": gpu_sm,
        "supported_on_gpu": True,
        "usable": True,
        "recommended_backend": "flash_attention_2",
        "reason": f"GPU {gpu_name} ({gpu_sm}) supports FlashAttention-2 and flash-attn {fa_ver} is installed.",
    }


def select_torch_dtype_name(dtype_arg: str, env_info: dict[str, Any]) -> str:
    """Resolve 'auto': bfloat16 on CUDA (including T4 sm_75, since float16 overflows logits into CUDA_ERROR_ASSERT on Qwen3-TTS), float32 on CPU."""
    arg = (dtype_arg or "auto").strip().lower()
    mapping = {
        "fp16": "float16",
        "float16": "float16",
        "bf16": "bfloat16",
        "bfloat16": "bfloat16",
        "fp32": "float32",
        "float32": "float32",
    }
    if arg in mapping:
        return mapping[arg]
    torch_info = env_info.get("torch", {})
    if not torch_info.get("cuda_available"):
        return "float32"
    return "bfloat16"


def set_all_seeds(seed: int) -> None:
    random.seed(seed)
    try:
        import numpy as np  # type: ignore

        np.random.seed(seed)
    except Exception:
        pass
    try:
        import torch  # type: ignore

        torch.manual_seed(seed)
        if torch.cuda.is_available():
            torch.cuda.manual_seed_all(seed)
    except Exception:
        pass


def reset_cuda_vram() -> None:
    gc.collect()
    try:
        import torch  # type: ignore

        if torch.cuda.is_available():
            torch.cuda.synchronize()
            torch.cuda.empty_cache()
            torch.cuda.reset_peak_memory_stats()
    except Exception:
        pass


def cuda_vram_snapshot() -> dict[str, float | None]:
    try:
        import torch  # type: ignore

        if torch.cuda.is_available():
            torch.cuda.synchronize()
            mib = 1024.0 * 1024.0
            return {
                "allocated_mb": round(torch.cuda.memory_allocated() / mib, 2),
                "reserved_mb": round(torch.cuda.memory_reserved() / mib, 2),
                "max_allocated_mb": round(torch.cuda.max_memory_allocated() / mib, 2),
                "max_reserved_mb": round(torch.cuda.max_memory_reserved() / mib, 2),
            }
    except Exception:
        pass
    return {
        "allocated_mb": None,
        "reserved_mb": None,
        "max_allocated_mb": None,
        "max_reserved_mb": None,
    }


def _to_float_list(samples: Any) -> list[float]:
    if hasattr(samples, "detach"):
        samples = samples.detach().cpu().numpy()
    if hasattr(samples, "reshape"):
        samples = samples.reshape(-1).astype("float32").tolist()
    return [float(x) for x in samples]


def write_wav_pcm16(samples: Any, sr: int, out_path: Path | str) -> Path:
    path = Path(out_path)
    path.parent.mkdir(parents=True, exist_ok=True)
    vals = _to_float_list(samples)
    if not vals:
        raise RuntimeError("Empty audio buffer cannot be written to WAV.")
    pcm = array.array("h", (int(max(-1.0, min(1.0, v)) * 32767.0) for v in vals))
    with wave.open(str(path), "wb") as wf:
        wf.setnchannels(1)
        wf.setsampwidth(2)
        wf.setframerate(int(sr))
        wf.writeframes(pcm.tobytes())
    return path


def export_preview_mp3(
    wav_path: Path | str,
    mp3_path: Path | str,
    bitrate: str = "64k",
    sr: int = 24000,
) -> dict[str, Any]:
    src = Path(wav_path)
    dst = Path(mp3_path)
    dst.parent.mkdir(parents=True, exist_ok=True)
    ffmpeg = shutil.which("ffmpeg")
    if not ffmpeg:
        return {"exported": False, "path": str(dst), "size_bytes": None, "error": "ffmpeg not found in PATH"}
    cmd = [
        ffmpeg,
        "-y",
        "-loglevel",
        "error",
        "-i",
        str(src),
        "-ac",
        "1",
        "-ar",
        str(int(sr)),
        "-codec:a",
        "libmp3lame",
        "-b:a",
        bitrate,
        str(dst),
    ]
    res = subprocess.run(cmd, capture_output=True, text=True, check=False)
    if res.returncode != 0 or not dst.exists():
        return {
            "exported": False,
            "path": str(dst),
            "size_bytes": None,
            "error": (res.stderr or f"ffmpeg exited {res.returncode}").strip(),
        }
    return {"exported": True, "path": str(dst), "size_bytes": dst.stat().st_size, "error": None}


def _percentile(sorted_vals: list[float], pct: float) -> float:
    if not sorted_vals:
        return 0.0
    if len(sorted_vals) == 1:
        return float(sorted_vals[0])
    idx = (pct / 100.0) * (len(sorted_vals) - 1)
    lo = int(math.floor(idx))
    hi = min(len(sorted_vals) - 1, lo + 1)
    frac = idx - lo
    return float(sorted_vals[lo] * (1.0 - frac) + sorted_vals[hi] * frac)


def _estimate_pitch_fallback(vals: list[float], sr: int) -> dict[str, Any]:
    min_lag = max(1, int(sr / 400.0))
    max_lag = max(min_lag + 1, int(sr / 60.0))
    frame_len = max(max_lag * 2, int(sr * 0.04))
    hop = max(1, int(sr * 0.02))
    f0s: list[float] = []
    total_frames = 0
    try:
        import numpy as np  # type: ignore

        arr = np.asarray(vals, dtype=np.float32)
        for start in range(0, max(1, arr.size - frame_len + 1), hop):
            frame = arr[start : start + frame_len]
            if frame.size < frame_len:
                break
            total_frames += 1
            if float(np.mean(frame * frame)) < 1e-5:
                continue
            fz = frame - float(np.mean(frame))
            ac = np.correlate(fz, fz, mode="full")[frame_len - 1 :]
            if ac[0] <= 1e-9:
                continue
            seg = ac[min_lag : min(max_lag + 1, ac.size)]
            if seg.size == 0:
                continue
            best_idx = int(np.argmax(seg))
            if float(seg[best_idx] / ac[0]) >= 0.35:
                f0s.append(float(sr / (min_lag + best_idx)))
    except ImportError:
        step = max(1, int(sr / 8000))
        sub = vals[::step]
        sub_sr = sr / step
        s_min = max(1, int(sub_sr / 400.0))
        s_max = max(s_min + 1, int(sub_sr / 60.0))
        s_frame = max(s_max * 2, int(sub_sr * 0.04))
        s_hop = max(1, int(sub_sr * 0.02))
        for start in range(0, max(1, len(sub) - s_frame + 1), s_hop):
            frame = sub[start : start + s_frame]
            if len(frame) < s_frame:
                break
            total_frames += 1
            e0 = sum(x * x for x in frame)
            if e0 / s_frame < 1e-5:
                continue
            best_lag, best_corr = -1, 0.0
            for lag in range(s_min, min(s_max + 1, s_frame // 2)):
                c = sum(frame[i] * frame[i + lag] for i in range(s_frame - lag))
                norm = c / e0
                if norm > best_corr:
                    best_corr, best_lag = norm, lag
            if best_corr >= 0.35 and best_lag > 0:
                f0s.append(float(sub_sr / best_lag))

    voiced_ratio = round(len(f0s) / max(1, total_frames), 4)
    if not f0s:
        return {
            "p10_hz": None,
            "p50_hz": None,
            "p90_hz": None,
            "span_p10_p90_hz": None,
            "voiced_ratio": voiced_ratio,
            "method": "autocorr_fallback",
        }
    f0s.sort()
    p10, p50, p90 = _percentile(f0s, 10.0), _percentile(f0s, 50.0), _percentile(f0s, 90.0)
    return {
        "p10_hz": round(p10, 2),
        "p50_hz": round(p50, 2),
        "p90_hz": round(p90, 2),
        "span_p10_p90_hz": round(p90 - p10, 2),
        "voiced_ratio": voiced_ratio,
        "method": "autocorr_fallback",
    }


def _spectral_signature_fallback(vals: list[float], sr: int, n_bands: int = 20) -> tuple[list[float], str]:
    try:
        import numpy as np  # type: ignore

        arr = np.asarray(vals, dtype=np.float32)
        n_fft, hop = 1024, 512
        if arr.size < n_fft:
            arr = np.pad(arr, (0, n_fft - arr.size))
        win = np.hanning(n_fft).astype(np.float32)
        n_frames = max(1, 1 + (arr.size - n_fft) // hop)
        acc = np.zeros(n_fft // 2 + 1, dtype=np.float64)
        for i in range(n_frames):
            seg = arr[i * hop : i * hop + n_fft] * win
            acc += np.abs(np.fft.rfft(seg)) ** 2
        acc /= max(1, n_frames)
        edges = np.geomspace(1, acc.size, n_bands + 1).astype(int)
        vec = []
        for b in range(n_bands):
            lo = int(edges[b])
            hi = max(lo + 1, int(edges[b + 1]))
            vec.append(math.log10(float(np.mean(acc[lo:hi])) + 1e-10))
        return vec, "numpy_log_spec_20band"
    except ImportError:
        freqs = [100.0 * (1.22**i) for i in range(n_bands)]
        sub = vals[: min(len(vals), sr * 2)]
        if not sub:
            return [0.0] * n_bands, "pure_python_20band"
        step = max(1, len(sub) // 2048)
        sub = sub[::step]
        eff_sr = sr / step
        n = len(sub)
        vec = []
        for f in freqs:
            if f >= eff_sr * 0.48:
                vec.append(-10.0)
                continue
            w = 2.0 * math.pi * f / eff_sr
            re_acc = sum(x * math.cos(w * idx) for idx, x in enumerate(sub))
            im_acc = sum(-x * math.sin(w * idx) for idx, x in enumerate(sub))
            power = (re_acc * re_acc + im_acc * im_acc) / max(1, n * n)
            vec.append(math.log10(power + 1e-10))
        return vec, "pure_python_20band"


def _try_speaker_embedding(vals: list[float], sr: int) -> tuple[list[float] | None, str]:
    try:
        import numpy as np  # type: ignore
        from resemblyzer import VoiceEncoder, preprocess_wav  # type: ignore

        encoder = getattr(_try_speaker_embedding, "_encoder", None)
        if encoder is None:
            encoder = VoiceEncoder()
            setattr(_try_speaker_embedding, "_encoder", encoder)
        wav_proc = preprocess_wav(np.asarray(vals, dtype=np.float32), source_sr=sr)
        emb = encoder.embed_utterance(wav_proc)
        return [float(x) for x in emb.tolist()], "resemblyzer_dvector"
    except Exception:
        return None, "not_installed"


def analyze_audio(
    samples: Any,
    sr: int,
    spoken_word_count: int,
    compute_speaker_embedding: bool = True,
) -> dict[str, Any]:
    """Compute duration, spoken_wps, loudness, pitch p10-p90, MFCC/spectral vector, and optional speaker embedding."""
    vals = _to_float_list(samples)
    n = len(vals)
    duration_s = n / float(sr) if sr > 0 else 0.0
    spoken_wps = (spoken_word_count / duration_s) if duration_s > 0 else 0.0
    rms = math.sqrt(sum(v * v for v in vals) / max(1, n))
    peak = max((abs(v) for v in vals), default=0.0)
    rms_dbfs = round(20.0 * math.log10(rms + 1e-12), 2)
    peak_dbfs = round(20.0 * math.log10(peak + 1e-12), 2)

    approx_lufs = rms_dbfs
    lufs_method = "rms_dbfs_approx"
    try:
        import numpy as np  # type: ignore
        import pyloudnorm as pyln  # type: ignore

        lufs_val = float(pyln.Meter(sr).integrated_loudness(np.asarray(vals, dtype=np.float32)))
        if math.isfinite(lufs_val):
            approx_lufs = round(lufs_val, 2)
            lufs_method = "pyloudnorm_itu_bs1770"
    except Exception:
        pass

    pcm = array.array("h", (int(max(-1.0, min(1.0, v)) * 32767.0) for v in vals))
    pcm16_sha256 = hashlib.sha256(pcm.tobytes()).hexdigest()

    try:
        import librosa  # type: ignore
        import numpy as np  # type: ignore

        arr_np = np.asarray(vals, dtype=np.float32)
        f0 = librosa.yin(arr_np, fmin=60.0, fmax=400.0, sr=sr)
        rms_f = librosa.feature.rms(y=arr_np)[0]
        m = min(f0.size, rms_f.size)
        valid = np.isfinite(f0[:m]) & (f0[:m] > 65.0) & (f0[:m] < 395.0) & (rms_f[:m] > 0.01)
        voiced = f0[:m][valid]
        vr = round(float(np.mean(valid)) if m > 0 else 0.0, 4)
        if voiced.size > 0:
            p10, p50, p90 = [float(x) for x in np.percentile(voiced, [10, 50, 90])]
            pitch_info = {
                "p10_hz": round(p10, 2),
                "p50_hz": round(p50, 2),
                "p90_hz": round(p90, 2),
                "span_p10_p90_hz": round(p90 - p10, 2),
                "voiced_ratio": vr,
                "method": "librosa_yin",
            }
        else:
            pitch_info = {
                "p10_hz": None,
                "p50_hz": None,
                "p90_hz": None,
                "span_p10_p90_hz": None,
                "voiced_ratio": vr,
                "method": "librosa_yin",
            }
        mfcc = librosa.feature.mfcc(y=arr_np, sr=sr, n_mfcc=20)
        vec_np = np.concatenate([np.mean(mfcc, axis=1), np.std(mfcc, axis=1)])
        spectral_vec = [float(x) for x in vec_np.tolist()]
        spectral_method = "librosa_mfcc20_mean_std"
    except Exception:
        pitch_info = _estimate_pitch_fallback(vals, sr)
        spectral_vec, spectral_method = _spectral_signature_fallback(vals, sr, n_bands=20)

    spk_emb, spk_method = _try_speaker_embedding(vals, sr) if compute_speaker_embedding else (None, "not_requested")
    return {
        "sample_rate": int(sr),
        "num_samples": n,
        "duration_s": round(duration_s, 4),
        "spoken_word_count": int(spoken_word_count),
        "spoken_wps": round(spoken_wps, 4),
        "rms_dbfs": rms_dbfs,
        "peak_dbfs": peak_dbfs,
        "approx_lufs": approx_lufs,
        "lufs_method": lufs_method,
        "pitch_hz": pitch_info,
        "pcm16_sha256": pcm16_sha256,
        "spectral_method": spectral_method,
        "_spectral_vector": spectral_vec,
        "speaker_embedding_method": spk_method,
        "_speaker_embedding": spk_emb,
    }


def cosine_similarity(a: list[float], b: list[float]) -> float:
    n = min(len(a), len(b))
    if n == 0:
        return 0.0
    dot = sum(a[i] * b[i] for i in range(n))
    na = math.sqrt(sum(a[i] * a[i] for i in range(n)))
    nb = math.sqrt(sum(b[i] * b[i] for i in range(n)))
    if na <= 1e-12 or nb <= 1e-12:
        return 0.0
    return max(-1.0, min(1.0, dot / (na * nb)))


def _scalar_stats(values: list[float | None]) -> dict[str, float | None]:
    clean = [float(v) for v in values if v is not None and math.isfinite(float(v))]
    if not clean:
        return {"mean": None, "min": None, "max": None, "std": None}
    std_val = statistics.pstdev(clean) if len(clean) > 1 else 0.0
    return {
        "mean": round(statistics.fmean(clean), 4),
        "min": round(min(clean), 4),
        "max": round(max(clean), 4),
        "std": round(std_val, 4),
    }


def compute_pairwise_similarity(run_metrics: list[dict[str, Any]]) -> dict[str, Any]:
    n = len(run_metrics)
    spec_pairs: list[dict[str, Any]] = []
    emb_pairs: list[dict[str, Any]] = []
    for i in range(n):
        for j in range(i + 1, n):
            sim = round(
                cosine_similarity(
                    run_metrics[i].get("_spectral_vector") or [],
                    run_metrics[j].get("_spectral_vector") or [],
                ),
                6,
            )
            spec_pairs.append({"pair": [i + 1, j + 1], "cosine_similarity": sim})
            ea = run_metrics[i].get("_speaker_embedding")
            eb = run_metrics[j].get("_speaker_embedding")
            if ea is not None and eb is not None:
                emb_pairs.append({"pair": [i + 1, j + 1], "cosine_similarity": round(cosine_similarity(ea, eb), 6)})

    hashes = [m.get("pcm16_sha256") for m in run_metrics if m.get("pcm16_sha256")]
    return {
        "num_runs": n,
        "bitwise_identical_all": len(hashes) == n and len(set(hashes)) == 1 if n > 1 else None,
        "spectral_method": run_metrics[0].get("spectral_method") if run_metrics else None,
        "spectral_cosine_pairs": spec_pairs,
        "spectral_cosine_summary": _scalar_stats([p["cosine_similarity"] for p in spec_pairs]),
        "speaker_embedding_method": run_metrics[0].get("speaker_embedding_method") if run_metrics else "not_available",
        "speaker_embedding_cosine_pairs": emb_pairs if emb_pairs else None,
        "speaker_embedding_cosine_summary": (
            _scalar_stats([p["cosine_similarity"] for p in emb_pairs]) if emb_pairs else None
        ),
        "duration_s_stats": _scalar_stats([m.get("duration_s") for m in run_metrics]),
        "spoken_wps_stats": _scalar_stats([m.get("spoken_wps") for m in run_metrics]),
        "pitch_p10_hz_stats": _scalar_stats([(m.get("pitch_hz") or {}).get("p10_hz") for m in run_metrics]),
        "pitch_p50_hz_stats": _scalar_stats([(m.get("pitch_hz") or {}).get("p50_hz") for m in run_metrics]),
        "pitch_p90_hz_stats": _scalar_stats([(m.get("pitch_hz") or {}).get("p90_hz") for m in run_metrics]),
    }


def strip_private(d: dict[str, Any]) -> dict[str, Any]:
    return {k: v for k, v in d.items() if not k.startswith("_")}


def generate_synthetic_voice_wave(
    sr: int = 24000,
    duration_s: float = 1.6,
    base_f0_hz: float = 125.0,
    seed: int = 42,
    timbre_jitter: float = 0.0,
) -> list[float]:
    """Deterministic speech-like harmonic wave for local --dry-run testing."""
    rng = random.Random(seed)
    f0 = base_f0_hz * (1.0 + rng.uniform(-timbre_jitter, timbre_jitter))
    h2 = max(0.05, 0.45 + rng.uniform(-timbre_jitter, timbre_jitter))
    h3 = max(0.05, 0.25 + rng.uniform(-timbre_jitter, timbre_jitter))
    h4 = max(0.02, 0.12 + rng.uniform(-timbre_jitter, timbre_jitter))
    n = max(1, int(sr * duration_s))
    two_pi = 2.0 * math.pi
    out: list[float] = []
    for i in range(n):
        t = i / float(sr)
        mod_f0 = f0 * (1.0 + 0.07 * math.sin(two_pi * 1.4 * t))
        env = 0.55 + 0.45 * abs(math.sin(two_pi * 3.1 * t))
        ph = two_pi * mod_f0 * t
        s = (
            0.50 * math.sin(ph)
            + h2 * math.sin(2.0 * ph + 0.3)
            + h3 * math.sin(3.0 * ph + 0.7)
            + h4 * math.sin(4.0 * ph + 1.1)
        )
        out.append(max(-0.95, min(0.95, 0.32 * env * s)))
    return out


def _move_to_cpu_recursive(obj: Any) -> Any:
    if hasattr(obj, "detach") and hasattr(obj, "cpu"):
        return obj.detach().cpu()
    if isinstance(obj, dict):
        return {k: _move_to_cpu_recursive(v) for k, v in obj.items()}
    if isinstance(obj, list):
        return [_move_to_cpu_recursive(v) for v in obj]
    if isinstance(obj, tuple):
        return tuple(_move_to_cpu_recursive(v) for v in obj)
    return obj


def _load_qwen_model(
    model_id: str, dtype_name: str, attn_impl: str, device: str
) -> tuple[Any, float, dict[str, float | None]]:
    import torch  # type: ignore
    from qwen_tts import Qwen3TTSModel  # type: ignore

    dtype_obj = {"float16": torch.float16, "bfloat16": torch.bfloat16, "float32": torch.float32}[dtype_name]
    reset_cuda_vram()
    t0 = time.perf_counter()
    try:
        model = Qwen3TTSModel.from_pretrained(
            model_id,
            device_map=device,
            dtype=dtype_obj,
            attn_implementation=attn_impl,
        )
    except TypeError:
        model = Qwen3TTSModel.from_pretrained(
            model_id,
            device_map=device,
            torch_dtype=dtype_obj,
            attn_implementation=attn_impl,
        )
    load_s = round(time.perf_counter() - t0, 4)
    vram = cuda_vram_snapshot()
    return model, load_s, vram


def _save_voice_clone_prompt(prompt_items: Any, out_pt: Path) -> dict[str, Any]:
    """Serialize VoiceClonePromptItem list to CPU tensors on disk (dataclass-safe)."""
    import torch  # type: ignore

    out_pt.parent.mkdir(parents=True, exist_ok=True)
    if isinstance(prompt_items, (list, tuple)) and prompt_items and dataclasses.is_dataclass(prompt_items[0]):
        payload = {
            "format": "dataclass_list",
            "items": [_move_to_cpu_recursive(dataclasses.asdict(it)) for it in prompt_items],
        }
    else:
        payload = {"format": "raw", "items": _move_to_cpu_recursive(prompt_items)}
    torch.save(payload, str(out_pt))
    return {"path": str(out_pt), "size_bytes": out_pt.stat().st_size, "format": payload["format"]}


def _load_voice_clone_prompt(in_pt: Path) -> Any:
    """Reload serialized VoiceClonePromptItem list from disk for true cross-session reuse testing."""
    import torch  # type: ignore

    payload = torch.load(str(in_pt), map_location="cpu", weights_only=False)
    if isinstance(payload, dict) and payload.get("format") == "dataclass_list":
        from qwen_tts import VoiceClonePromptItem  # type: ignore

        return [VoiceClonePromptItem(**item) for item in payload["items"]]
    if isinstance(payload, dict) and "items" in payload:
        return payload["items"]
    return payload


def _compare_two_metrics(a: dict[str, Any], b: dict[str, Any]) -> dict[str, Any]:
    sim = round(
        cosine_similarity(a.get("_spectral_vector") or [], b.get("_spectral_vector") or []),
        6,
    )
    emb_sim = None
    if a.get("_speaker_embedding") is not None and b.get("_speaker_embedding") is not None:
        emb_sim = round(cosine_similarity(a["_speaker_embedding"], b["_speaker_embedding"]), 6)
    pa = (a.get("pitch_hz") or {}).get("p50_hz")
    pb = (b.get("pitch_hz") or {}).get("p50_hz")
    return {
        "duration_diff_s": round(float(a["duration_s"]) - float(b["duration_s"]), 4),
        "rtf_diff": (
            round(float(a["rtf"]) - float(b["rtf"]), 4)
            if a.get("rtf") is not None and b.get("rtf") is not None
            else None
        ),
        "pitch_p50_diff_hz": round(float(pa) - float(pb), 2) if pa is not None and pb is not None else None,
        "spectral_cosine_similarity": sim,
        "speaker_embedding_cosine_similarity": emb_sim,
    }


def _build_stability_comparison(direct_sim: dict[str, Any], clone_sim: dict[str, Any]) -> dict[str, Any]:
    d_cos = (direct_sim.get("spectral_cosine_summary") or {}).get("mean")
    c_cos = (clone_sim.get("spectral_cosine_summary") or {}).get("mean")
    d_dur_std = (direct_sim.get("duration_s_stats") or {}).get("std")
    c_dur_std = (clone_sim.get("duration_s_stats") or {}).get("std")
    d_f0_std = (direct_sim.get("pitch_p50_hz_stats") or {}).get("std")
    c_f0_std = (clone_sim.get("pitch_p50_hz_stats") or {}).get("std")
    cos_gain = round(float(c_cos) - float(d_cos), 6) if d_cos is not None and c_cos is not None else None
    more_stable = (cos_gain >= 0.0) if cos_gain is not None else None
    return {
        "direct_mean_spectral_cosine": d_cos,
        "clone_reuse_mean_spectral_cosine": c_cos,
        "spectral_cosine_gain_from_clone_reuse": cos_gain,
        "direct_duration_std_s": d_dur_std,
        "clone_reuse_duration_std_s": c_dur_std,
        "direct_pitch_p50_std_hz": d_f0_std,
        "clone_reuse_pitch_p50_std_hz": c_f0_std,
        "clone_reuse_more_stable": more_stable,
    }


def _populate_dry_run(
    report: dict[str, Any],
    speakers: list[str],
    spoken_words: int,
    args: argparse.Namespace,
    wav_dir: Path,
    preview_dir: Path,
) -> None:
    sr = 24000
    report["attention_backend_check"]["backends_tested"] = ["sdpa (dry_run)"]

    for idx, spk in enumerate(speakers):
        wav = generate_synthetic_voice_wave(
            sr=sr, duration_s=1.8 + 0.15 * idx, base_f0_hz=118.0 + 18.0 * idx, seed=args.seed + idx
        )
        wav_path = write_wav_pcm16(wav, sr, wav_dir / f"dryrun_qwen3_custom__{spk.lower()}.wav")
        mp3_info = export_preview_mp3(
            wav_path, preview_dir / f"dryrun_qwen3_custom__{spk.lower()}.mp3", sr=sr
        )
        m = analyze_audio(wav, sr, spoken_words, compute_speaker_embedding=False)
        report["custom_voice_runs"].append(
            {
                "model_id": args.custom_voice_model,
                "speaker": spk,
                "attn_backend": "sdpa",
                "dtype": report["runtime_config"]["dtype"],
                "load_time_s": None,
                "load_vram_mb": cuda_vram_snapshot(),
                "gen_time_s": None,
                "gen_vram_mb": cuda_vram_snapshot(),
                "rtf": None,
                "wav_path": str(wav_path),
                "preview_mp3": mp3_info,
                **strip_private(m),
            }
        )

    base_f0_map = {"calm_authoritative": 112.0, "warm_narrator": 135.0, "flat_documentary": 122.0}
    for idx, desc in enumerate(NARRATOR_DESCRIPTIONS):
        wav = generate_synthetic_voice_wave(
            sr=sr, duration_s=2.0 + 0.1 * idx, base_f0_hz=base_f0_map[desc["id"]], seed=args.seed + 10 + idx
        )
        wav_path = write_wav_pcm16(wav, sr, wav_dir / f"dryrun_qwen3_vd__{desc['id']}.wav")
        mp3_info = export_preview_mp3(
            wav_path, preview_dir / f"dryrun_qwen3_vd__{desc['id']}.mp3", sr=sr
        )
        m = analyze_audio(wav, sr, spoken_words, compute_speaker_embedding=False)
        report["voice_design_narrators"].append(
            {
                "id": desc["id"],
                "label": desc["label"],
                "instruct": desc["instruct"],
                "model_id": args.voice_design_model,
                "attn_backend": "sdpa",
                "dtype": report["runtime_config"]["dtype"],
                "load_time_s": None,
                "load_vram_mb": cuda_vram_snapshot(),
                "gen_time_s": None,
                "gen_vram_mb": cuda_vram_snapshot(),
                "rtf": None,
                "wav_path": str(wav_path),
                "preview_mp3": mp3_info,
                **strip_private(m),
            }
        )

    direct_full: list[dict[str, Any]] = []
    clone_full: list[dict[str, Any]] = []
    for run_idx in range(1, args.repro_runs + 1):
        d_wav = generate_synthetic_voice_wave(
            sr=sr,
            duration_s=1.9 + 0.14 * (run_idx - 1),
            base_f0_hz=112.0,
            seed=args.seed + 100 + run_idx,
            timbre_jitter=0.18,
        )
        dm = analyze_audio(d_wav, sr, spoken_words, compute_speaker_embedding=False)
        direct_full.append(dm)
        report["reproducibility"]["direct_voice_design"]["runs"].append(
            {"run_index": run_idx, "seed": args.seed + run_idx - 1, "gen_time_s": None, "rtf": None, **strip_private(dm)}
        )

        c_wav = generate_synthetic_voice_wave(
            sr=sr,
            duration_s=1.9 + 0.02 * (run_idx - 1),
            base_f0_hz=112.0,
            seed=args.seed + 200 + run_idx,
            timbre_jitter=0.015,
        )
        cm = analyze_audio(c_wav, sr, spoken_words, compute_speaker_embedding=False)
        clone_full.append(cm)
        report["reproducibility"]["design_once_clone_reuse"]["runs"].append(
            {"run_index": run_idx, "seed": args.seed + run_idx - 1, "gen_time_s": None, "rtf": None, **strip_private(cm)}
        )

    d_sim = compute_pairwise_similarity(direct_full)
    c_sim = compute_pairwise_similarity(clone_full)
    report["reproducibility"]["direct_voice_design"]["similarity"] = d_sim
    report["reproducibility"]["design_once_clone_reuse"]["prompt_artifact"] = {
        "path": str(wav_dir / "dryrun_voice_clone_prompt.pt"),
        "format": "dry_run_simulated",
        "size_bytes": 0,
    }
    report["reproducibility"]["design_once_clone_reuse"]["similarity"] = c_sim
    report["reproducibility"]["stability_comparison"] = _build_stability_comparison(d_sim, c_sim)


def run_benchmark(args: argparse.Namespace) -> dict[str, Any]:
    text_a = load_text_a(args.test_texts)
    wc = count_spoken_words(text_a)
    spoken_words = wc["spoken_word_count"]

    env_info = collect_environment()
    fa_probe = probe_flash_attn(env_info)
    dtype_name = select_torch_dtype_name(args.dtype, env_info)
    speakers = [s.strip() for s in args.speakers.split(",") if s.strip()]
    wav_dir = Path(args.wav_dir)
    preview_dir = Path(args.preview_dir)
    wav_dir.mkdir(parents=True, exist_ok=True)
    preview_dir.mkdir(parents=True, exist_ok=True)

    report: dict[str, Any] = {
        "benchmark": "qwen3_tts_t4",
        "schema_version": 1,
        "dry_run": bool(args.dry_run),
        "official_metadata": OFFICIAL_QWEN3_TTS_METADATA,
        "policy_check": {
            "unauthorized_human_reference_clip_used": False,
            "clone_source": "self_generated_voice_design_only",
        },
        "environment": env_info,
        "runtime_config": {
            "custom_voice_model": args.custom_voice_model,
            "voice_design_model": args.voice_design_model,
            "base_model": args.base_model,
            "speakers": speakers,
            "dtype": dtype_name,
            "repro_runs": args.repro_runs,
            "seed": args.seed,
            "skip_voice_design": bool(args.skip_voice_design),
            "wav_dir": str(wav_dir),
            "preview_dir": str(preview_dir),
        },
        "text_a": {
            "source_file": str(Path(args.test_texts)),
            "text": text_a,
            **wc,
        },
        "attention_backend_check": {
            "probe": fa_probe,
            "primary_backend_used": "sdpa" if not fa_probe["usable"] else "flash_attention_2",
            "backends_tested": [],
            "flash_vs_sdpa_comparison": None,
        },
        "custom_voice_runs": [],
        "voice_design_narrators": [],
        "reproducibility": {
            "instruction_used": NARRATOR_DESCRIPTIONS[0],
            "direct_voice_design": {"runs": [], "similarity": None},
            "design_once_clone_reuse": {
                "prompt_artifact": None,
                "base_model": args.base_model,
                "runs": [],
                "similarity": None,
            },
            "stability_comparison": None,
        },
        "errors": [],
    }

    if args.dry_run:
        _populate_dry_run(report, speakers, spoken_words, args, wav_dir, preview_dir)
        return report

    if not env_info["torch"]["installed"]:
        raise RuntimeError("PyTorch is not installed. Run inside Colab T4 or pass --dry-run locally.")
    device = "cuda:0" if env_info["torch"]["cuda_available"] else "cpu"
    if device == "cpu":
        report["errors"].append("CUDA unavailable — running on CPU (will be slow; check environment.warnings).")

    primary_attn = "flash_attention_2" if (fa_probe["usable"] and args.attn_backend != "sdpa") else "sdpa"
    if args.attn_backend in ("sdpa", "flash_attention_2"):
        if args.attn_backend == "flash_attention_2" and not fa_probe["usable"]:
            report["errors"].append(f"Requested flash_attention_2 unavailable: {fa_probe['reason']}; using sdpa.")
            primary_attn = "sdpa"
        else:
            primary_attn = args.attn_backend
    report["attention_backend_check"]["primary_backend_used"] = primary_attn

    backends_to_test = ["sdpa"]
    if fa_probe["usable"] and args.attn_backend == "auto":
        backends_to_test = ["sdpa", "flash_attention_2"]
    elif primary_attn not in backends_to_test:
        backends_to_test = [primary_attn]
    report["attention_backend_check"]["backends_tested"] = backends_to_test

    backend_first_speaker_metrics: dict[str, dict[str, Any]] = {}
    for backend in backends_to_test:
        model, load_s, load_vram = _load_qwen_model(args.custom_voice_model, dtype_name, backend, device)
        supported_speakers = (
            list(model.get_supported_speakers()) if hasattr(model, "get_supported_speakers") else None
        )
        run_speakers = speakers if backend == backends_to_test[0] else speakers[:1]
        for spk in run_speakers:
            set_all_seeds(args.seed)
            reset_cuda_vram()
            t0 = time.perf_counter()
            wavs, sr = model.generate_custom_voice(
                text=text_a,
                language="English",
                speaker=spk,
            )
            gen_s = round(time.perf_counter() - t0, 4)
            gen_vram = cuda_vram_snapshot()
            wav = wavs[0]
            stem = f"qwen3_custom__{spk.lower()}__{backend}"
            wav_path = write_wav_pcm16(wav, sr, wav_dir / f"{stem}.wav")
            mp3_info = (
                export_preview_mp3(wav_path, preview_dir / f"qwen3_06b_custom__{spk.lower()}.mp3", sr=sr)
                if backend == backends_to_test[0]
                else None
            )
            m = analyze_audio(wav, sr, spoken_words)
            rtf = round(gen_s / m["duration_s"], 4) if m["duration_s"] > 0 else None
            entry = {
                "model_id": args.custom_voice_model,
                "speaker": spk,
                "attn_backend": backend,
                "dtype": dtype_name,
                "supported_speakers_reported": supported_speakers,
                "load_time_s": load_s,
                "load_vram_mb": load_vram,
                "gen_time_s": gen_s,
                "gen_vram_mb": gen_vram,
                "rtf": rtf,
                "wav_path": str(wav_path),
                "preview_mp3": mp3_info,
                **strip_private(m),
            }
            report["custom_voice_runs"].append(entry)
            if spk == speakers[0]:
                backend_first_speaker_metrics[backend] = {**m, "rtf": rtf}

        del model
        reset_cuda_vram()

    if "sdpa" in backend_first_speaker_metrics and "flash_attention_2" in backend_first_speaker_metrics:
        report["attention_backend_check"]["flash_vs_sdpa_comparison"] = _compare_two_metrics(
            backend_first_speaker_metrics["flash_attention_2"],
            backend_first_speaker_metrics["sdpa"],
        )

    if not args.skip_voice_design:
        vd_model, vd_load_s, vd_load_vram = _load_qwen_model(
            args.voice_design_model, dtype_name, primary_attn, device
        )
        direct_metrics_full: list[dict[str, Any]] = []
        ref_wav_for_clone: Path | None = None

        for desc in NARRATOR_DESCRIPTIONS:
            set_all_seeds(args.seed)
            reset_cuda_vram()
            t0 = time.perf_counter()
            wavs, sr = vd_model.generate_voice_design(
                text=text_a,
                language="English",
                instruct=desc["instruct"],
            )
            gen_s = round(time.perf_counter() - t0, 4)
            gen_vram = cuda_vram_snapshot()
            wav = wavs[0]
            wav_path = write_wav_pcm16(wav, sr, wav_dir / f"qwen3_voicedesign__{desc['id']}.wav")
            mp3_info = export_preview_mp3(
                wav_path, preview_dir / f"qwen3_voicedesign__{desc['id']}.mp3", sr=sr
            )
            m = analyze_audio(wav, sr, spoken_words)
            rtf = round(gen_s / m["duration_s"], 4) if m["duration_s"] > 0 else None
            report["voice_design_narrators"].append(
                {
                    "id": desc["id"],
                    "label": desc["label"],
                    "instruct": desc["instruct"],
                    "model_id": args.voice_design_model,
                    "attn_backend": primary_attn,
                    "dtype": dtype_name,
                    "load_time_s": vd_load_s,
                    "load_vram_mb": vd_load_vram,
                    "gen_time_s": gen_s,
                    "gen_vram_mb": gen_vram,
                    "rtf": rtf,
                    "wav_path": str(wav_path),
                    "preview_mp3": mp3_info,
                    **strip_private(m),
                }
            )
            if desc["id"] == NARRATOR_DESCRIPTIONS[0]["id"]:
                ref_wav_for_clone = wav_path
                direct_metrics_full.append(m)
                report["reproducibility"]["direct_voice_design"]["runs"].append(
                    {
                        "run_index": 1,
                        "seed": args.seed,
                        "gen_time_s": gen_s,
                        "gen_vram_mb": gen_vram,
                        "rtf": rtf,
                        "wav_path": str(wav_path),
                        **strip_private(m),
                    }
                )

        repro_desc = NARRATOR_DESCRIPTIONS[0]
        for run_idx in range(2, args.repro_runs + 1):
            run_seed = args.seed + (run_idx - 1)
            set_all_seeds(run_seed)
            reset_cuda_vram()
            t0 = time.perf_counter()
            wavs, sr = vd_model.generate_voice_design(
                text=text_a,
                language="English",
                instruct=repro_desc["instruct"],
            )
            gen_s = round(time.perf_counter() - t0, 4)
            gen_vram = cuda_vram_snapshot()
            wav = wavs[0]
            wav_path = write_wav_pcm16(
                wav, sr, wav_dir / f"qwen3_voicedesign__{repro_desc['id']}__repro_r{run_idx}.wav"
            )
            m = analyze_audio(wav, sr, spoken_words)
            rtf = round(gen_s / m["duration_s"], 4) if m["duration_s"] > 0 else None
            direct_metrics_full.append(m)
            report["reproducibility"]["direct_voice_design"]["runs"].append(
                {
                    "run_index": run_idx,
                    "seed": run_seed,
                    "gen_time_s": gen_s,
                    "gen_vram_mb": gen_vram,
                    "rtf": rtf,
                    "wav_path": str(wav_path),
                    **strip_private(m),
                }
            )

        report["reproducibility"]["direct_voice_design"]["similarity"] = compute_pairwise_similarity(
            direct_metrics_full
        )
        del vd_model
        reset_cuda_vram()

        if ref_wav_for_clone is not None:
            base_model, base_load_s, base_load_vram = _load_qwen_model(
                args.base_model, dtype_name, primary_attn, device
            )
            t_prompt0 = time.perf_counter()
            prompt_items = base_model.create_voice_clone_prompt(
                ref_audio=str(ref_wav_for_clone),
                ref_text=text_a,
                x_vector_only_mode=False,
            )
            prompt_extract_s = round(time.perf_counter() - t_prompt0, 4)
            prompt_pt = wav_dir / f"qwen3__{repro_desc['id']}_voice_clone_prompt.pt"
            prompt_meta = _save_voice_clone_prompt(prompt_items, prompt_pt)
            prompt_meta["extract_time_s"] = prompt_extract_s
            prompt_meta["ref_audio_source"] = str(ref_wav_for_clone)
            prompt_meta["load_time_s"] = base_load_s
            prompt_meta["load_vram_mb"] = base_load_vram
            report["reproducibility"]["design_once_clone_reuse"]["prompt_artifact"] = prompt_meta

            reloaded_prompt = _load_voice_clone_prompt(prompt_pt)
            clone_metrics_full: list[dict[str, Any]] = []
            for run_idx in range(1, args.repro_runs + 1):
                run_seed = args.seed + (run_idx - 1)
                set_all_seeds(run_seed)
                reset_cuda_vram()
                t0 = time.perf_counter()
                wavs, sr = base_model.generate_voice_clone(
                    text=text_a,
                    language="English",
                    voice_clone_prompt=reloaded_prompt,
                )
                gen_s = round(time.perf_counter() - t0, 4)
                gen_vram = cuda_vram_snapshot()
                wav = wavs[0]
                wav_path = write_wav_pcm16(
                    wav, sr, wav_dir / f"qwen3_clone_reuse__{repro_desc['id']}__r{run_idx}.wav"
                )
                mp3_info = (
                    export_preview_mp3(
                        wav_path, preview_dir / f"qwen3_06b_clone_reuse__{repro_desc['id']}.mp3", sr=sr
                    )
                    if run_idx == 1
                    else None
                )
                m = analyze_audio(wav, sr, spoken_words)
                rtf = round(gen_s / m["duration_s"], 4) if m["duration_s"] > 0 else None
                clone_metrics_full.append(m)
                report["reproducibility"]["design_once_clone_reuse"]["runs"].append(
                    {
                        "run_index": run_idx,
                        "seed": run_seed,
                        "gen_time_s": gen_s,
                        "gen_vram_mb": gen_vram,
                        "rtf": rtf,
                        "wav_path": str(wav_path),
                        "preview_mp3": mp3_info,
                        **strip_private(m),
                    }
                )

            report["reproducibility"]["design_once_clone_reuse"]["similarity"] = compute_pairwise_similarity(
                clone_metrics_full
            )
            report["reproducibility"]["stability_comparison"] = _build_stability_comparison(
                report["reproducibility"]["direct_voice_design"]["similarity"],
                report["reproducibility"]["design_once_clone_reuse"]["similarity"],
            )
            del base_model
            reset_cuda_vram()

    return report


def parse_args(argv: list[str] | None = None) -> argparse.Namespace:
    p = argparse.ArgumentParser(
        description="Colab T4 feasibility & reproducibility benchmark for Qwen3-TTS."
    )
    p.add_argument("--test-texts", default=str(DEFAULT_TEST_TEXTS), help="Path to audition/test_texts.md")
    p.add_argument(
        "--custom-voice-model",
        default="Qwen/Qwen3-TTS-12Hz-0.6B-CustomVoice",
        help="Official HuggingFace CustomVoice model ID",
    )
    p.add_argument(
        "--voice-design-model",
        default="Qwen/Qwen3-TTS-12Hz-1.7B-VoiceDesign",
        help="Official HuggingFace VoiceDesign model ID (1.7B only; no official 0.6B VoiceDesign exists)",
    )
    p.add_argument(
        "--base-model",
        default="Qwen/Qwen3-TTS-12Hz-0.6B-Base",
        help="Official HuggingFace Base model ID for design-once -> voice_clone_prompt reuse test",
    )
    p.add_argument(
        "--speakers",
        default="Ryan,Aiden",
        help="Comma-separated native English CustomVoice speakers (official native EN: Ryan,Aiden)",
    )
    p.add_argument("--dtype", default="auto", choices=["auto", "fp16", "bf16", "fp32", "float16", "bfloat16", "float32"])
    p.add_argument("--attn-backend", default="auto", choices=["auto", "sdpa", "flash_attention_2"])
    p.add_argument("--repro-runs", type=int, default=3, help="Number of repeatability runs per mode (default: 3)")
    p.add_argument("--seed", type=int, default=42, help="Base RNG seed")
    p.add_argument("--skip-voice-design", action="store_true", help="Skip 1.7B VoiceDesign + clone-reuse phase")
    p.add_argument("--preview-dir", default=str(DEFAULT_PREVIEW_DIR), help="Directory for mono 64kbps MP3 previews")
    p.add_argument(
        "--wav-dir",
        default=DEFAULT_WAV_DIR,
        help="Directory outside git (e.g. Google Drive) for raw WAVs & saved voice_clone_prompt.pt",
    )
    p.add_argument("--report", default="qwen3_t4_report.json", help="Output path for structured JSON report")
    p.add_argument("--dry-run", action="store_true", help="Run locally with synthetic waves (no GPU/model download)")
    return p.parse_args(argv)


def main(argv: list[str] | None = None) -> int:
    args = parse_args(argv)
    if args.dry_run:
        report_parent = Path(args.report).resolve().parent
        if args.wav_dir == DEFAULT_WAV_DIR:
            args.wav_dir = str(report_parent / "_dryrun_qwen3_wavs")
        if args.preview_dir == str(DEFAULT_PREVIEW_DIR):
            args.preview_dir = str(report_parent / "_dryrun_qwen3_previews")

    report = run_benchmark(args)
    report_path = Path(args.report)
    report_path.parent.mkdir(parents=True, exist_ok=True)
    report_path.write_text(json.dumps(report, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")

    env = report["environment"]
    fa = report["attention_backend_check"]["probe"]
    stab = report["reproducibility"].get("stability_comparison") or {}
    print(f"[bench_qwen3_tts] dry_run={report['dry_run']} report={report_path}")
    print(
        f"  env: python={env['python_version']} torch={env['torch']['version']} "
        f"cuda_avail={env['torch']['cuda_available']} gpu={env['torch']['gpu_name']} "
        f"sm={env['torch']['gpu_sm']} driver={env['nvidia_smi']['driver_version']}"
    )
    print(f"  attn_probe: usable_fa2={fa['usable']} recommended={fa['recommended_backend']} ({fa['reason']})")
    print(
        f"  text_a: spoken_words={report['text_a']['spoken_word_count']} "
        f"custom_voice_runs={len(report['custom_voice_runs'])} "
        f"voice_design_narrators={len(report['voice_design_narrators'])}"
    )
    if stab:
        print(
            f"  repro: direct_cos={stab.get('direct_mean_spectral_cosine')} "
            f"clone_reuse_cos={stab.get('clone_reuse_mean_spectral_cosine')} "
            f"clone_more_stable={stab.get('clone_reuse_more_stable')}"
        )
    if env["warnings"]:
        for w in env["warnings"]:
            print(f"  WARNING: {w}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
