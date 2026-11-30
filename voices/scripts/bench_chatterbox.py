#!/usr/bin/env python3
"""Colab T4 Benchmark Script for Resemble AI Chatterbox TTS (Default Built-in Voice ONLY).

Measures on Text A from voices/audition/test_texts.md:
1. Exact runtime environment: Python, PyTorch, CUDA availability/version, GPU name/SM/VRAM,
   nvidia-smi driver & CUDA runtime version (explicit warnings on driver/CUDA mismatches).
2. Baseline default built-in voice (conds.pt, audio_prompt_path omitted):
   load time, peak VRAM (max_memory_allocated + max_memory_reserved), wall time, audio duration, RTF.
3. Parameter grid test: exaggeration x cfg_weight (default 0.3, 0.5, 0.7 x 0.3, 0.5, 0.7 = 9 combos)
   with fixed seed to empirically measure spoken_wps & duration and settle conflicting community docs
   on cfg_weight pacing effects (with grouped stats + Pearson r).
4. Fixed-seed reproducibility: 3 runs with identical seed & params, comparing duration, spoken_wps,
   pitch p10-p90, PCM16 SHA-256 bitwise determinism, waveform L2/max diff, and MFCC/spectral similarity.

HARD POLICY RULES:
- ALWAYS uses Chatterbox's official bundled default voice (conds.pt; audio_prompt_path omitted).
- NEVER accepts or uses any external/unauthorized real human reference voice clip.
- Output carries Resemble AI's PerTh watermark (MIT license).
- Dependency note: chatterbox-tts pins transformers==4.46.3 & numpy<1.26 (conflicts with qwen-tts
  which pins transformers==4.57.3); run in a separate Colab runtime or virtualenv from Qwen3-TTS.
"""
from __future__ import annotations

import argparse
import array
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
DEFAULT_PREVIEW_DIR = REPO_ROOT / "voices" / "previews" / "chatterbox_t4"
DEFAULT_WAV_DIR = "/content/drive/MyDrive/editorial_motion_bench/chatterbox_wavs"

OFFICIAL_CHATTERBOX_METADATA: dict[str, Any] = {
    "github_repo": "https://github.com/resemble-ai/chatterbox",
    "hf_repo": "https://huggingface.co/ResembleAI/chatterbox",
    "python_package": "chatterbox-tts",
    "license": "MIT",
    "watermark": "PerTh neural audio watermark (resemble-perth)",
    "default_voice_mechanism": (
        "Bundled default speaker conditionals loaded automatically from conds.pt when "
        "audio_prompt_path is omitted/None."
    ),
    "dependency_pin_note": (
        "chatterbox-tts pins transformers==4.46.3, diffusers==0.29.0, numpy>=1.24.0,<1.26.0, "
        "librosa==0.11.0, resemble-perth==1.0.1, conformer==0.3.2, s3tokenizer. On Colab Python 3.11+, "
        "if pip hits numpy build conflicts, install compatible deps first and `pip install chatterbox-tts --no-deps`."
    ),
}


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
    """Collect explicit Python, PyTorch, CUDA, GPU, driver, and package diagnostics."""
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
    except Exception as exc:
        torch_info["import_error"] = str(exc)
        warnings.append(f"PyTorch not importable: {exc}")

    if nvidia_smi["available"] and torch_info["installed"] and not torch_info["cuda_available"]:
        warnings.append(
            "CRITICAL: nvidia-smi detects GPU "
            f"(driver={nvidia_smi['driver_version']}, cuda_runtime={nvidia_smi['cuda_runtime_version']}), "
            f"but torch.cuda.is_available() is False (torch={torch_info['version']}, "
            f"torch.version.cuda={torch_info['version_cuda']}). "
            "Check for outdated Colab NVIDIA driver or PyTorch CUDA mismatch."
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
        "chatterbox-tts",
        "torch",
        "torchaudio",
        "transformers",
        "diffusers",
        "resemble-perth",
        "s3tokenizer",
        "conformer",
        "safetensors",
        "librosa",
        "numpy",
        "scipy",
        "soundfile",
        "pyloudnorm",
        "resemblyzer",
    ]
    packages = {p: _pkg_version(p) for p in pkg_names}
    binaries = {
        "ffmpeg": shutil.which("ffmpeg"),
        "ffprobe": shutil.which("ffprobe"),
    }
    if not binaries["ffmpeg"]:
        warnings.append("ffmpeg binary not found in PATH (needed for 64kbps mono MP3 preview export).")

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


def analyze_audio(samples: Any, sr: int, spoken_word_count: int) -> dict[str, Any]:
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


def pearson_r(xs: list[float], ys: list[float]) -> float | None:
    if len(xs) != len(ys) or len(xs) < 2:
        return None
    mx = statistics.fmean(xs)
    my = statistics.fmean(ys)
    num = sum((x - mx) * (y - my) for x, y in zip(xs, ys))
    dx = math.sqrt(sum((x - mx) ** 2 for x in xs))
    dy = math.sqrt(sum((y - my) ** 2 for y in ys))
    if dx <= 1e-12 or dy <= 1e-12:
        return None
    return round(num / (dx * dy), 4)


def compute_repro_similarity(run_metrics: list[dict[str, Any]], waveforms: list[list[float]]) -> dict[str, Any]:
    n = len(run_metrics)
    spec_pairs: list[dict[str, Any]] = []
    wav_diffs: list[dict[str, Any]] = []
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
            wa, wb = waveforms[i], waveforms[j]
            mlen = min(len(wa), len(wb))
            if mlen > 0:
                diffs = [abs(wa[k] - wb[k]) for k in range(mlen)]
                max_abs = max(diffs)
                rms_diff = math.sqrt(sum(d * d for d in diffs) / mlen)
            else:
                max_abs, rms_diff = 0.0, 0.0
            wav_diffs.append(
                {
                    "pair": [i + 1, j + 1],
                    "length_diff_samples": abs(len(wa) - len(wb)),
                    "max_abs_diff": round(max_abs, 6),
                    "rms_diff": round(rms_diff, 6),
                }
            )
    hashes = [m.get("pcm16_sha256") for m in run_metrics if m.get("pcm16_sha256")]
    return {
        "num_runs": n,
        "bitwise_identical_all": len(hashes) == n and len(set(hashes)) == 1 if n > 1 else None,
        "spectral_method": run_metrics[0].get("spectral_method") if run_metrics else None,
        "spectral_cosine_pairs": spec_pairs,
        "spectral_cosine_summary": _scalar_stats([p["cosine_similarity"] for p in spec_pairs]),
        "waveform_diffs": wav_diffs,
        "duration_s_stats": _scalar_stats([m.get("duration_s") for m in run_metrics]),
        "spoken_wps_stats": _scalar_stats([m.get("spoken_wps") for m in run_metrics]),
        "pitch_p10_hz_stats": _scalar_stats([(m.get("pitch_hz") or {}).get("p10_hz") for m in run_metrics]),
        "pitch_p50_hz_stats": _scalar_stats([(m.get("pitch_hz") or {}).get("p50_hz") for m in run_metrics]),
        "pitch_p90_hz_stats": _scalar_stats([(m.get("pitch_hz") or {}).get("p90_hz") for m in run_metrics]),
    }


def summarize_grid_pacing(grid_runs: list[dict[str, Any]]) -> dict[str, Any]:
    """Summarize exaggeration x cfg_weight grid to settle cfg_weight pacing effects objectively."""
    by_cfg: dict[str, dict[str, Any]] = {}
    by_exag: dict[str, dict[str, Any]] = {}

    cfg_vals = sorted({float(r["cfg_weight"]) for r in grid_runs})
    exag_vals = sorted({float(r["exaggeration"]) for r in grid_runs})

    for cfg in cfg_vals:
        sub = [r for r in grid_runs if abs(float(r["cfg_weight"]) - cfg) < 1e-9]
        by_cfg[f"{cfg:g}"] = {
            "count": len(sub),
            "spoken_wps": _scalar_stats([r.get("spoken_wps") for r in sub]),
            "duration_s": _scalar_stats([r.get("duration_s") for r in sub]),
        }

    for ex in exag_vals:
        sub = [r for r in grid_runs if abs(float(r["exaggeration"]) - ex) < 1e-9]
        by_exag[f"{ex:g}"] = {
            "count": len(sub),
            "spoken_wps": _scalar_stats([r.get("spoken_wps") for r in sub]),
            "duration_s": _scalar_stats([r.get("duration_s") for r in sub]),
        }

    xs_cfg = [float(r["cfg_weight"]) for r in grid_runs if r.get("spoken_wps") is not None]
    xs_ex = [float(r["exaggeration"]) for r in grid_runs if r.get("spoken_wps") is not None]
    ys_wps = [float(r["spoken_wps"]) for r in grid_runs if r.get("spoken_wps") is not None]
    ys_dur = [float(r["duration_s"]) for r in grid_runs if r.get("duration_s") is not None]

    r_cfg_wps = pearson_r(xs_cfg, ys_wps)
    r_cfg_dur = pearson_r(xs_cfg, ys_dur)
    r_ex_wps = pearson_r(xs_ex, ys_wps)

    if r_cfg_wps is None:
        trend = "insufficient_data"
    elif r_cfg_wps > 0.3:
        trend = "higher_cfg_faster"
    elif r_cfg_wps < -0.3:
        trend = "higher_cfg_slower"
    else:
        trend = "flat_or_mixed"

    return {
        "community_docs_hypothesis": (
            "Official Resemble AI guidance states lower cfg_weight (~0.3) slows pacing to balance high "
            "exaggeration, whereas some community notes report the opposite or negligible effect. "
            "Empirical correlation on Text A settles the direction for the default built-in voice."
        ),
        "by_cfg_weight": by_cfg,
        "by_exaggeration": by_exag,
        "pearson_r_cfg_weight_vs_spoken_wps": r_cfg_wps,
        "pearson_r_cfg_weight_vs_duration_s": r_cfg_dur,
        "pearson_r_exaggeration_vs_spoken_wps": r_ex_wps,
        "observed_cfg_weight_pacing_trend": trend,
    }


def strip_private(d: dict[str, Any]) -> dict[str, Any]:
    return {k: v for k, v in d.items() if not k.startswith("_")}


def generate_synthetic_chatterbox_wave(
    sr: int = 24000,
    exaggeration: float = 0.5,
    cfg_weight: float = 0.5,
    seed: int = 42,
) -> list[float]:
    """Deterministic speech-like wave for --dry-run reflecting exaggeration/cfg_weight changes."""
    # Simulate slightly faster delivery at higher cfg_weight & slight prosodic span growth with exaggeration
    duration_s = round(max(1.2, 2.25 - 0.35 * cfg_weight - 0.08 * exaggeration), 3)
    base_f0 = 128.0 + 14.0 * (exaggeration - 0.5)
    mod_depth = 0.06 + 0.08 * exaggeration
    rng = random.Random(seed)
    phase_jit = rng.uniform(0.0, 0.25)
    n = max(1, int(sr * duration_s))
    two_pi = 2.0 * math.pi
    out: list[float] = []
    for i in range(n):
        t = i / float(sr)
        f0 = base_f0 * (1.0 + mod_depth * math.sin(two_pi * 1.5 * t + phase_jit))
        env = 0.55 + 0.45 * abs(math.sin(two_pi * 3.0 * t))
        ph = two_pi * f0 * t
        s = 0.52 * math.sin(ph) + 0.38 * math.sin(2.0 * ph + 0.25) + 0.22 * math.sin(3.0 * ph + 0.6)
        out.append(max(-0.95, min(0.95, 0.32 * env * s)))
    return out


def _generate_default_voice(
    model: Any,
    text: str,
    exaggeration: float,
    cfg_weight: float,
    temperature: float,
) -> tuple[list[float], int]:
    """HARD POLICY WRAPPER: calls ChatterboxTTS.generate() strictly WITHOUT any reference clip."""
    wav_tensor = model.generate(
        text,
        exaggeration=float(exaggeration),
        cfg_weight=float(cfg_weight),
        temperature=float(temperature),
    )
    sr = int(getattr(model, "sr", 24000))
    return _to_float_list(wav_tensor), sr


def _parse_float_grid(raw: str) -> list[float]:
    vals = [float(x.strip()) for x in raw.split(",") if x.strip()]
    if not vals:
        raise ValueError(f"Empty float grid specification: {raw!r}")
    return vals


def run_benchmark(args: argparse.Namespace) -> dict[str, Any]:
    text_a = load_text_a(args.test_texts)
    wc = count_spoken_words(text_a)
    spoken_words = wc["spoken_word_count"]

    env_info = collect_environment()
    exag_grid = _parse_float_grid(args.exaggeration_grid)
    cfg_grid = _parse_float_grid(args.cfg_grid)
    wav_dir = Path(args.wav_dir)
    preview_dir = Path(args.preview_dir)
    wav_dir.mkdir(parents=True, exist_ok=True)
    preview_dir.mkdir(parents=True, exist_ok=True)

    report: dict[str, Any] = {
        "benchmark": "chatterbox_t4",
        "schema_version": 1,
        "dry_run": bool(args.dry_run),
        "official_metadata": OFFICIAL_CHATTERBOX_METADATA,
        "policy_check": {
            "default_voice_only": True,
            "reference_clip_used": False,
            "unauthorized_human_voice_clip": False,
            "perth_watermarked": True,
        },
        "environment": env_info,
        "runtime_config": {
            "voice_mode": "default_builtin_conds_pt",
            "exaggeration_grid": exag_grid,
            "cfg_grid": cfg_grid,
            "temperature": args.temperature,
            "seed": args.seed,
            "repro_runs": args.repro_runs,
            "wav_dir": str(wav_dir),
            "preview_dir": str(preview_dir),
        },
        "text_a": {
            "source_file": str(Path(args.test_texts)),
            "text": text_a,
            **wc,
        },
        "model_load": {
            "device": None,
            "load_time_s": None,
            "load_vram_mb": cuda_vram_snapshot(),
            "sample_rate": None,
        },
        "baseline_default_run": None,
        "grid_runs": [],
        "cfg_weight_pacing_analysis": None,
        "fixed_seed_reproducibility": {
            "seed": args.seed,
            "exaggeration": 0.5,
            "cfg_weight": 0.5,
            "temperature": args.temperature,
            "runs": [],
            "similarity": None,
        },
        "errors": [],
    }

    if args.dry_run:
        _populate_dry_run(report, exag_grid, cfg_grid, spoken_words, args, wav_dir, preview_dir)
        return report

    if not env_info["torch"]["installed"]:
        raise RuntimeError("PyTorch is not installed. Run inside Colab T4 or pass --dry-run locally.")
    device = "cuda" if env_info["torch"]["cuda_available"] else "cpu"
    if device == "cpu":
        report["errors"].append("CUDA unavailable — running on CPU (will be slow; check environment.warnings).")

    from chatterbox.tts import ChatterboxTTS  # type: ignore

    reset_cuda_vram()
    t_load0 = time.perf_counter()
    model = ChatterboxTTS.from_pretrained(device=device)
    load_s = round(time.perf_counter() - t_load0, 4)
    load_vram = cuda_vram_snapshot()
    sr = int(getattr(model, "sr", 24000))
    report["model_load"] = {
        "device": device,
        "load_time_s": load_s,
        "load_vram_mb": load_vram,
        "sample_rate": sr,
    }

    # 1. Grid test (exaggeration x cfg_weight) with fixed seed on built-in default voice
    baseline_entry: dict[str, Any] | None = None
    for ex in exag_grid:
        for cfg in cfg_grid:
            set_all_seeds(args.seed)
            reset_cuda_vram()
            t0 = time.perf_counter()
            wav, wav_sr = _generate_default_voice(
                model, text_a, exaggeration=ex, cfg_weight=cfg, temperature=args.temperature
            )
            gen_s = round(time.perf_counter() - t0, 4)
            gen_vram = cuda_vram_snapshot()
            tag = f"ex{ex:g}_cfg{cfg:g}"
            wav_path = write_wav_pcm16(wav, wav_sr, wav_dir / f"chatterbox_default__{tag}.wav")
            mp3_info = export_preview_mp3(
                wav_path, preview_dir / f"chatterbox_default__{tag}.mp3", sr=wav_sr
            )
            m = analyze_audio(wav, wav_sr, spoken_words)
            rtf = round(gen_s / m["duration_s"], 4) if m["duration_s"] > 0 else None
            entry = {
                "tag": tag,
                "exaggeration": ex,
                "cfg_weight": cfg,
                "temperature": args.temperature,
                "seed": args.seed,
                "gen_time_s": gen_s,
                "gen_vram_mb": gen_vram,
                "rtf": rtf,
                "wav_path": str(wav_path),
                "preview_mp3": mp3_info,
                **strip_private(m),
            }
            report["grid_runs"].append(entry)
            if abs(ex - 0.5) < 1e-9 and abs(cfg - 0.5) < 1e-9:
                baseline_entry = entry

    if baseline_entry is None:
        set_all_seeds(args.seed)
        reset_cuda_vram()
        t0 = time.perf_counter()
        wav, wav_sr = _generate_default_voice(
            model, text_a, exaggeration=0.5, cfg_weight=0.5, temperature=args.temperature
        )
        gen_s = round(time.perf_counter() - t0, 4)
        gen_vram = cuda_vram_snapshot()
        wav_path = write_wav_pcm16(wav, wav_sr, wav_dir / "chatterbox_default__ex0.5_cfg0.5.wav")
        mp3_info = export_preview_mp3(
            wav_path, preview_dir / "chatterbox_default__ex0.5_cfg0.5.mp3", sr=wav_sr
        )
        m = analyze_audio(wav, wav_sr, spoken_words)
        rtf = round(gen_s / m["duration_s"], 4) if m["duration_s"] > 0 else None
        baseline_entry = {
            "tag": "ex0.5_cfg0.5",
            "exaggeration": 0.5,
            "cfg_weight": 0.5,
            "temperature": args.temperature,
            "seed": args.seed,
            "gen_time_s": gen_s,
            "gen_vram_mb": gen_vram,
            "rtf": rtf,
            "wav_path": str(wav_path),
            "preview_mp3": mp3_info,
            **strip_private(m),
        }

    report["baseline_default_run"] = baseline_entry
    report["cfg_weight_pacing_analysis"] = summarize_grid_pacing(report["grid_runs"])

    # 2. Fixed-seed reproducibility: 3 runs with identical seed & default params
    repro_metrics: list[dict[str, Any]] = []
    repro_wavs: list[list[float]] = []
    for run_idx in range(1, args.repro_runs + 1):
        set_all_seeds(args.seed)
        reset_cuda_vram()
        t0 = time.perf_counter()
        wav, wav_sr = _generate_default_voice(
            model, text_a, exaggeration=0.5, cfg_weight=0.5, temperature=args.temperature
        )
        gen_s = round(time.perf_counter() - t0, 4)
        gen_vram = cuda_vram_snapshot()
        wav_path = write_wav_pcm16(wav, wav_sr, wav_dir / f"chatterbox_default__repro_seed{args.seed}_r{run_idx}.wav")
        m = analyze_audio(wav, wav_sr, spoken_words)
        rtf = round(gen_s / m["duration_s"], 4) if m["duration_s"] > 0 else None
        repro_metrics.append(m)
        repro_wavs.append(wav)
        report["fixed_seed_reproducibility"]["runs"].append(
            {
                "run_index": run_idx,
                "seed": args.seed,
                "exaggeration": 0.5,
                "cfg_weight": 0.5,
                "temperature": args.temperature,
                "gen_time_s": gen_s,
                "gen_vram_mb": gen_vram,
                "rtf": rtf,
                "wav_path": str(wav_path),
                **strip_private(m),
            }
        )

    report["fixed_seed_reproducibility"]["similarity"] = compute_repro_similarity(repro_metrics, repro_wavs)
    del model
    reset_cuda_vram()
    return report


def _populate_dry_run(
    report: dict[str, Any],
    exag_grid: list[float],
    cfg_grid: list[float],
    spoken_words: int,
    args: argparse.Namespace,
    wav_dir: Path,
    preview_dir: Path,
) -> None:
    sr = 24000
    report["model_load"]["device"] = "dry_run"
    report["model_load"]["sample_rate"] = sr

    baseline_entry: dict[str, Any] | None = None
    for ex in exag_grid:
        for cfg in cfg_grid:
            wav = generate_synthetic_chatterbox_wave(
                sr=sr, exaggeration=ex, cfg_weight=cfg, seed=args.seed
            )
            tag = f"ex{ex:g}_cfg{cfg:g}"
            wav_path = write_wav_pcm16(wav, sr, wav_dir / f"dryrun_chatterbox__{tag}.wav")
            mp3_info = export_preview_mp3(wav_path, preview_dir / f"dryrun_chatterbox__{tag}.mp3", sr=sr)
            m = analyze_audio(wav, sr, spoken_words)
            entry = {
                "tag": tag,
                "exaggeration": ex,
                "cfg_weight": cfg,
                "temperature": args.temperature,
                "seed": args.seed,
                "gen_time_s": None,
                "gen_vram_mb": cuda_vram_snapshot(),
                "rtf": None,
                "wav_path": str(wav_path),
                "preview_mp3": mp3_info,
                **strip_private(m),
            }
            report["grid_runs"].append(entry)
            if abs(ex - 0.5) < 1e-9 and abs(cfg - 0.5) < 1e-9:
                baseline_entry = entry

    report["baseline_default_run"] = baseline_entry or (report["grid_runs"][0] if report["grid_runs"] else None)
    report["cfg_weight_pacing_analysis"] = summarize_grid_pacing(report["grid_runs"])

    repro_metrics: list[dict[str, Any]] = []
    repro_wavs: list[list[float]] = []
    for run_idx in range(1, args.repro_runs + 1):
        wav = generate_synthetic_chatterbox_wave(sr=sr, exaggeration=0.5, cfg_weight=0.5, seed=args.seed)
        m = analyze_audio(wav, sr, spoken_words)
        repro_metrics.append(m)
        repro_wavs.append(wav)
        report["fixed_seed_reproducibility"]["runs"].append(
            {
                "run_index": run_idx,
                "seed": args.seed,
                "exaggeration": 0.5,
                "cfg_weight": 0.5,
                "temperature": args.temperature,
                "gen_time_s": None,
                "gen_vram_mb": cuda_vram_snapshot(),
                "rtf": None,
                **strip_private(m),
            }
        )
    report["fixed_seed_reproducibility"]["similarity"] = compute_repro_similarity(repro_metrics, repro_wavs)


def parse_args(argv: list[str] | None = None) -> argparse.Namespace:
    p = argparse.ArgumentParser(
        description="Colab T4 benchmark for Chatterbox TTS (default built-in voice ONLY; zero reference clips)."
    )
    p.add_argument("--test-texts", default=str(DEFAULT_TEST_TEXTS), help="Path to audition/test_texts.md")
    p.add_argument("--exaggeration-grid", default="0.3,0.5,0.7", help="Comma-separated exaggeration values")
    p.add_argument("--cfg-grid", default="0.3,0.5,0.7", help="Comma-separated cfg_weight values")
    p.add_argument("--temperature", type=float, default=0.8, help="Sampling temperature (default: 0.8)")
    p.add_argument("--seed", type=int, default=42, help="Fixed RNG seed for grid & reproducibility runs")
    p.add_argument("--repro-runs", type=int, default=3, help="Fixed-seed reproducibility run count (default: 3)")
    p.add_argument("--preview-dir", default=str(DEFAULT_PREVIEW_DIR), help="Directory for mono 64kbps MP3 previews")
    p.add_argument(
        "--wav-dir",
        default=DEFAULT_WAV_DIR,
        help="Directory outside git (e.g. Google Drive) for raw WAV files",
    )
    p.add_argument("--report", default="chatterbox_t4_report.json", help="Output path for structured JSON report")
    p.add_argument("--dry-run", action="store_true", help="Run locally with synthetic waves (no GPU/model download)")
    return p.parse_args(argv)


def main(argv: list[str] | None = None) -> int:
    args = parse_args(argv)
    if args.dry_run:
        report_parent = Path(args.report).resolve().parent
        if args.wav_dir == DEFAULT_WAV_DIR:
            args.wav_dir = str(report_parent / "_dryrun_chatterbox_wavs")
        if args.preview_dir == str(DEFAULT_PREVIEW_DIR):
            args.preview_dir = str(report_parent / "_dryrun_chatterbox_previews")

    report = run_benchmark(args)
    report_path = Path(args.report)
    report_path.parent.mkdir(parents=True, exist_ok=True)
    report_path.write_text(json.dumps(report, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")

    env = report["environment"]
    pacing = report.get("cfg_weight_pacing_analysis") or {}
    repro = (report.get("fixed_seed_reproducibility") or {}).get("similarity") or {}
    print(f"[bench_chatterbox] dry_run={report['dry_run']} report={report_path}")
    print(
        f"  env: python={env['python_version']} torch={env['torch']['version']} "
        f"cuda_avail={env['torch']['cuda_available']} gpu={env['torch']['gpu_name']} "
        f"driver={env['nvidia_smi']['driver_version']}"
    )
    print(
        f"  grid: combos={len(report['grid_runs'])} "
        f"r(cfg,wps)={pacing.get('pearson_r_cfg_weight_vs_spoken_wps')} "
        f"trend={pacing.get('observed_cfg_weight_pacing_trend')}"
    )
    print(
        f"  repro: runs={repro.get('num_runs')} bitwise_identical={repro.get('bitwise_identical_all')} "
        f"mean_cos={(repro.get('spectral_cosine_summary') or {}).get('mean')}"
    )
    if env["warnings"]:
        for w in env["warnings"]:
            print(f"  WARNING: {w}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
