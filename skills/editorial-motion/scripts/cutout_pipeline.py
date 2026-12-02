#!/usr/bin/env python3
"""
cutout_pipeline.py - Colab/Local Real Alpha Cutout Segmentation + QA Pipeline
for editorial-motion v13.

Generates genuine RGBA PNG cutouts via `rembg` (e.g. isnet-general-use / birefnet-general
on Colab T4), applies edge halo decontamination, runs automatic cutout QA (transparent%,
non-bounding-box check, white/black halo check), renders the Dark+Light QA sheet, and
updates assets_registry.json with SHA-256 provenance.

ZERO SILENT FALLBACK:
  - If `rembg` is unavailable or segmentation fails, NEVER generates a fake bounding-box
    alpha mask. Writes BLOCKED.json with explicit options and exits with EXIT_BLOCKED (42).
"""
from __future__ import annotations

import argparse
import datetime
import json
import os
import sys
from pathlib import Path
from typing import Any

import numpy as np
from PIL import Image, ImageFilter

SCRIPT_DIR = Path(__file__).resolve().parent
if str(SCRIPT_DIR) not in sys.path:
    sys.path.insert(0, str(SCRIPT_DIR))

import asset_pipeline as ap_mod

EXIT_BLOCKED = 42


def write_blocked_json(blocked_path: Path, *, reason: str, inputs: list[str], out_dir: Path) -> None:
    payload = {
        "status": "BLOCKED",
        "exit_code": EXIT_BLOCKED,
        "stage": "cutout_pipeline",
        "timestamp": datetime.datetime.now(datetime.timezone.utc).isoformat(),
        "reason": reason,
        "inputs": inputs,
        "out_dir": str(out_dir.resolve()),
        "silent_fallback_prohibited": True,
        "options": [
            {
                "id": "A",
                "label": "Run the Colab Cutout Segmentation cell in render/colab_render.ipynb (GPU rembg isnet-general-use / birefnet-general)",
                "registry_status": "real",
            },
            {
                "id": "B",
                "label": "Install rembg locally (pip install rembg onnxruntime) and re-run cutout_pipeline.py",
                "registry_status": "real",
            },
            {
                "id": "C",
                "label": "Supply verified pre-segmented transparent PNG cutouts that pass asset_pipeline.py check-cutout",
                "registry_status": "real",
            },
        ],
    }
    blocked_path.parent.mkdir(parents=True, exist_ok=True)
    blocked_path.write_text(json.dumps(payload, indent=2) + "\n", encoding="utf-8")


def _gaussian_blur_f32(arr: np.ndarray, radius: float) -> np.ndarray:
    """Separable 2D Gaussian blur on float32 2D array (Pillow GaussianBlur does not support mode='F')."""
    k = max(1, int(np.ceil(radius * 3.0)))
    xs = np.arange(-k, k + 1, dtype=np.float32)
    kernel = np.exp(-0.5 * (xs / float(radius)) ** 2)
    kernel /= kernel.sum()
    pad_x = np.pad(arr, ((0, 0), (k, k)), mode="edge")
    h_out = np.zeros_like(arr, dtype=np.float32)
    w_len = arr.shape[1]
    for i, w in enumerate(kernel):
        h_out += w * pad_x[:, i : i + w_len]
    pad_y = np.pad(h_out, ((k, k), (0, 0)), mode="edge")
    v_out = np.zeros_like(arr, dtype=np.float32)
    h_len = arr.shape[0]
    for i, w in enumerate(kernel):
        v_out += w * pad_y[i : i + h_len, :]
    return v_out


def decontaminate_edge_halo(rgba_img: Image.Image) -> Image.Image:
    """Reduce bright/dark background color bleed on semi-transparent boundary pixels without clipping the silhouette."""
    rgba = np.asarray(rgba_img.convert("RGBA"), dtype=np.uint8).copy()
    alpha = rgba[:, :, 3]
    # Soft 0.6px feather on alpha for clean anti-aliased edge
    alpha_im = Image.fromarray(alpha, mode="L").filter(ImageFilter.GaussianBlur(radius=0.6))
    alpha_soft = np.asarray(alpha_im, dtype=np.uint8)
    # Preserve solid interior & full transparency
    alpha_out = np.where(alpha < 10, 0, np.where(alpha > 245, 255, alpha_soft)).astype(np.uint8)
    rgba[:, :, 3] = alpha_out

    # Alpha-masked (normalized-convolution) foreground blur:
    # Only sample opaque interior foreground RGB (never transparent background RGB)
    # so white/black backdrop pixels outside alpha cannot bleed back into edge pixels.
    semi = (alpha_out >= 10) & (alpha_out <= 235)
    if int(semi.sum()) > 0:
        fg_mask = (alpha_out > 235).astype(np.float32)
        if float(fg_mask.sum()) < 1.0:
            fg_mask = (alpha_out >= 128).astype(np.float32)
        if float(fg_mask.sum()) >= 1.0:
            radius = 2.5
            w_blur = _gaussian_blur_f32(fg_mask, radius=radius)
            valid = semi & (w_blur > 1e-4)
            if int(valid.sum()) > 0:
                rgb_f = rgba[:, :, :3].astype(np.float32)
                for ch in range(3):
                    ch_blur = _gaussian_blur_f32(rgb_f[:, :, ch] * fg_mask, radius=radius)
                    clean_ch = np.clip(np.rint(ch_blur / np.maximum(w_blur, 1e-4)), 0.0, 255.0).astype(np.uint8)
                    rgba[valid, ch] = clean_ch[valid]
    return Image.fromarray(rgba, mode="RGBA")


def segment_image_with_rembg(
    src_path: Path,
    dst_path: Path,
    model_name: str = "isnet-general-use",
    session: Any = None,
) -> None:
    try:
        import rembg  # type: ignore
    except ImportError as exc:
        raise RuntimeError(f"rembg package is not installed: {exc}") from exc

    active_session = session if session is not None else rembg.new_session(model_name)
    with Image.open(src_path) as im:
        src_rgb = im.convert("RGB")
        cutout = rembg.remove(src_rgb, session=active_session, alpha_matting=False)
    cleaned = decontaminate_edge_halo(cutout)
    dst_path.parent.mkdir(parents=True, exist_ok=True)
    cleaned.save(dst_path, format="PNG")


def collect_input_images(input_path: Path) -> list[Path]:
    if input_path.is_file():
        return [input_path]
    if input_path.is_dir():
        exts = {".jpg", ".jpeg", ".png", ".webp"}
        return sorted(p for p in input_path.iterdir() if p.is_file() and p.suffix.lower() in exts)
    return []


def main() -> None:
    ap = argparse.ArgumentParser(description="Real alpha cutout segmentation & QA pipeline (Colab/local rembg)")
    ap.add_argument("--input", required=True, help="Source image file or directory of archival photos")
    ap.add_argument("--out", required=True, help="Output directory for RGBA cutout PNGs")
    ap.add_argument("--model", default="isnet-general-use", help="rembg segmentation model (default: isnet-general-use)")
    ap.add_argument("--qa-sheet", default=None, help="Output path for Dark+Light cutout QA sheet (default: <out>/cutout_qa_sheet.png)")
    ap.add_argument("--blocked-out", default=None, help="Output path for BLOCKED.json on failure")
    args = ap.parse_args()

    in_path = Path(args.input).resolve()
    out_dir = Path(args.out).resolve()
    out_dir.mkdir(parents=True, exist_ok=True)
    blocked_path = Path(args.blocked_out).resolve() if args.blocked_out else (out_dir / "BLOCKED.json")
    qa_sheet_path = Path(args.qa_sheet).resolve() if args.qa_sheet else (out_dir / "cutout_qa_sheet.png")

    inputs = collect_input_images(in_path)
    if not inputs:
        reason = f"No input images found at {in_path}"
        write_blocked_json(blocked_path, reason=reason, inputs=[str(in_path)], out_dir=out_dir)
        print(f"[BLOCKED] {reason}", file=sys.stderr)
        sys.exit(EXIT_BLOCKED)

    try:
        import rembg  # type: ignore
        rembg_session = rembg.new_session(args.model)
    except ImportError as exc:
        reason = f"rembg is unavailable in this environment ({exc}); refusing to fake bounding-box alpha cutouts"
        write_blocked_json(blocked_path, reason=reason, inputs=[str(p) for p in inputs], out_dir=out_dir)
        print(f"[BLOCKED] {reason}", file=sys.stderr)
        print(f"[BLOCKED] Wrote {blocked_path}. STOP and ask user (zero silent fallback).", file=sys.stderr)
        sys.exit(EXIT_BLOCKED)

    qa_items: list[tuple[str, Path, dict[str, Any]]] = []
    failed_items: list[str] = []
    results: list[dict[str, Any]] = []

    for src in inputs:
        stem = src.stem
        aid = f"cutout_{stem}"
        dst = out_dir / f"{stem}_cutout.png"
        try:
            segment_image_with_rembg(src, dst, model_name=args.model, session=rembg_session)
        except Exception as exc:
            failed_items.append(f"{src.name}: segmentation error ({exc})")
            continue
        rep = ap_mod.analyze_cutout(dst)
        qa_items.append((aid, dst, rep))
        results.append({
            "id": aid,
            "source_file": str(src),
            "cutout_path": str(dst),
            "sha256": ap_mod.sha256_file(dst),
            "qa": rep,
        })
        if not rep["passed"]:
            failed_items.append(f"{dst.name}: {'; '.join(rep['errors'])}")

    if qa_items:
        ap_mod.render_cutout_qa_sheet(qa_items, qa_sheet_path)

    if failed_items:
        reason = f"{len(failed_items)}/{len(inputs)} cutout(s) failed segmentation or alpha/halo QA: " + " | ".join(failed_items)
        write_blocked_json(blocked_path, reason=reason, inputs=[str(p) for p in inputs], out_dir=out_dir)
        print(json.dumps({"passed": False, "qa_sheet": str(qa_sheet_path), "results": results, "errors": failed_items}, indent=2))
        sys.exit(EXIT_BLOCKED)

    if blocked_path.exists():
        blocked_path.unlink()
    print(json.dumps({"passed": True, "qa_sheet": str(qa_sheet_path), "results": results}, indent=2))


if __name__ == "__main__":
    main()
