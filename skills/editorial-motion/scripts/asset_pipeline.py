#!/usr/bin/env python3
"""
asset_pipeline.py - Asset Provenance Registry, Cutout Alpha/Edge/Halo QA,
Dark+Light QA Sheet Renderer, and Texture Entropy/Autocorrelation Validator
for editorial-motion v13.

ZERO SILENT FALLBACK:
  - Assets with status == "fallback" are strictly BLOCKING.
  - Only status == "real" or explicitly approved "USER_APPROVED_FALLBACK" (with
    non-empty approval_note) are accepted.
  - Synthetic PIL gray noise and flat solid fills are mathematically rejected.
"""
from __future__ import annotations

import argparse
import hashlib
import json
import math
import os
import re
import sys
from pathlib import Path
from typing import Any

import numpy as np
from PIL import Image, ImageDraw, ImageFont

VALID_KINDS = ("photo", "cutout", "texture", "prop")
VALID_STATUSES = ("real", "fallback", "USER_APPROVED_FALLBACK")
SHA256_HEX_RE = re.compile(r"^[0-9a-f]{64}$")
SYNTHETIC_SOURCE_RE = re.compile(
    r"(?<![a-z0-9])(?:pil|pillow|synthetic|generated|procedural|random[_\s-]?noise|dummy|placeholder|fallback)(?![a-z0-9])",
    re.IGNORECASE,
)

# Cutout QA thresholds
CUTOUT_MIN_TRANSPARENT_RATIO = 0.05
CUTOUT_MAX_TRANSPARENT_RATIO = 0.92
CUTOUT_MIN_OPAQUE_RATIO = 0.04
CUTOUT_MAX_BBOX_FILL_RATIO = 0.985
CUTOUT_MAX_HALO_RATIO = 0.35

# Texture real-vs-noise thresholds
TEXTURE_MIN_ENTROPY_BITS = 3.2
TEXTURE_MIN_STD_DEV = 5.0
TEXTURE_MIN_AUTOCORR = 0.18
TEXTURE_MIN_BLOCK_VAR_RATIO = 0.015
TEXTURE_MIN_BLOCK64_VAR_RATIO = 0.005


def sha256_file(file_path: str | Path) -> str:
    h = hashlib.sha256()
    with open(file_path, "rb") as fh:
        for chunk in iter(lambda: fh.read(65536), b""):
            h.update(chunk)
    return h.hexdigest()


def resolve_asset_disk_path(asset_entry: dict[str, Any], registry_dir: Path) -> Path:
    raw = str(asset_entry.get("path") or "").strip()
    p = Path(raw)
    if p.is_absolute():
        return p
    return (registry_dir / p).resolve()


def analyze_cutout(image_path: str | Path) -> dict[str, Any]:
    """Inspect a PNG cutout for real alpha transparency, non-bounding-box shape, and halo fringing."""
    p = Path(image_path)
    errors: list[str] = []
    metrics: dict[str, Any] = {
        "file": str(p),
        "width": 0,
        "height": 0,
        "has_alpha": False,
        "transparent_ratio": 0.0,
        "opaque_ratio": 0.0,
        "bbox_fill_ratio": 1.0,
        "bbox_border_opaque_ratio": 1.0,
        "white_halo_ratio": 0.0,
        "black_halo_ratio": 0.0,
    }

    if not p.exists() or not p.is_file():
        return {"passed": False, "errors": [f"Cutout file not found: {p}"], "metrics": metrics}
    if p.suffix.lower() != ".png":
        errors.append(f"Cutout must be a .png file (got {p.suffix!r})")

    try:
        im = Image.open(p)
        im.load()
    except Exception as exc:
        return {"passed": False, "errors": [f"Cannot open cutout image {p}: {exc}"], "metrics": metrics}

    metrics["width"], metrics["height"] = im.size
    has_alpha = ("A" in im.getbands()) or (im.mode == "P" and "transparency" in im.info)
    metrics["has_alpha"] = bool(has_alpha)
    if not has_alpha:
        errors.append(f"Cutout {p.name} has no alpha channel (mode={im.mode})")
        return {"passed": False, "errors": errors, "metrics": metrics}

    rgba = np.asarray(im.convert("RGBA"), dtype=np.uint8)
    alpha = rgba[:, :, 3]
    total_px = int(alpha.size)
    if total_px == 0:
        return {"passed": False, "errors": ["Cutout image has zero pixels"], "metrics": metrics}

    trans_mask = alpha < 20
    opaque_mask = alpha > 235
    fg_mask = alpha >= 20

    trans_ratio = float(trans_mask.mean())
    opaque_ratio = float(opaque_mask.mean())
    metrics["transparent_ratio"] = round(trans_ratio, 4)
    metrics["opaque_ratio"] = round(opaque_ratio, 4)

    if trans_ratio < CUTOUT_MIN_TRANSPARENT_RATIO:
        errors.append(
            f"Cutout {p.name} transparent pixel ratio {trans_ratio:.1%} < {CUTOUT_MIN_TRANSPARENT_RATIO:.0%} "
            f"(not segmented / opaque rectangle)"
        )
    if trans_ratio > CUTOUT_MAX_TRANSPARENT_RATIO:
        errors.append(
            f"Cutout {p.name} transparent pixel ratio {trans_ratio:.1%} > {CUTOUT_MAX_TRANSPARENT_RATIO:.0%} "
            f"(nearly empty mask)"
        )
    if opaque_ratio < CUTOUT_MIN_OPAQUE_RATIO:
        errors.append(
            f"Cutout {p.name} opaque pixel ratio {opaque_ratio:.1%} < {CUTOUT_MIN_OPAQUE_RATIO:.0%} "
            f"(subject too faint/empty)"
        )

    # Non-bounding-box silhouette check
    ys, xs = np.where(fg_mask)
    if len(ys) > 0:
        y0, y1 = int(ys.min()), int(ys.max()) + 1
        x0, x1 = int(xs.min()), int(xs.max()) + 1
        bbox_fg = fg_mask[y0:y1, x0:x1]
        bbox_fill = float(bbox_fg.mean())
        top_row = float(bbox_fg[0, :].mean())
        bot_row = float(bbox_fg[-1, :].mean())
        left_col = float(bbox_fg[:, 0].mean())
        right_col = float(bbox_fg[:, -1].mean())
        border_opaque = float(np.mean([top_row, bot_row, left_col, right_col]))
        metrics["bbox_fill_ratio"] = round(bbox_fill, 4)
        metrics["bbox_border_opaque_ratio"] = round(border_opaque, 4)
        if bbox_fill > CUTOUT_MAX_BBOX_FILL_RATIO and border_opaque > 0.96:
            errors.append(
                f"Cutout {p.name} appears to be a flat rectangular bounding-box mask "
                f"(bbox_fill={bbox_fill:.3f}, border_opaque={border_opaque:.3f})"
            )

    # Halo / fringe check along the outer boundary ring of the foreground
    # Boundary = foreground pixels adjacent to a transparent pixel OR semi-transparent pixels (20 <= alpha <= 235)
    padded_trans = np.pad(trans_mask, 1, mode="constant", constant_values=True)
    adj_trans = (
        padded_trans[:-2, 1:-1]
        | padded_trans[2:, 1:-1]
        | padded_trans[1:-1, :-2]
        | padded_trans[1:-1, 2:]
    )
    edge_ring = (fg_mask & adj_trans) | ((alpha >= 20) & (alpha <= 235))
    interior_mask = opaque_mask & (~adj_trans)

    if int(edge_ring.sum()) >= 20 and int(interior_mask.sum()) >= 50:
        rgb = rgba[:, :, :3].astype(np.float32)
        lum = 0.299 * rgb[:, :, 0] + 0.587 * rgb[:, :, 1] + 0.114 * rgb[:, :, 2]
        sat = rgb.max(axis=2) - rgb.min(axis=2)

        edge_lum = lum[edge_ring]
        edge_sat = sat[edge_ring]
        int_lum_mean = float(lum[interior_mask].mean())

        # White halo: high-luminance desaturated pixels along edge when interior is noticeably darker
        white_edge = (edge_lum > 240.0) & (edge_sat < 22.0)
        white_halo_ratio = float(white_edge.mean()) if int_lum_mean < 210.0 else 0.0

        # Black halo: near-black edge pixels when interior is noticeably brighter
        black_edge = (edge_lum < 12.0) & (edge_sat < 20.0)
        black_halo_ratio = float(black_edge.mean()) if int_lum_mean > 45.0 else 0.0

        metrics["white_halo_ratio"] = round(white_halo_ratio, 4)
        metrics["black_halo_ratio"] = round(black_halo_ratio, 4)

        if white_halo_ratio > CUTOUT_MAX_HALO_RATIO:
            errors.append(
                f"Cutout {p.name} has severe white edge halo (white_halo_ratio={white_halo_ratio:.2f} > {CUTOUT_MAX_HALO_RATIO:.2f})"
            )
        if black_halo_ratio > CUTOUT_MAX_HALO_RATIO:
            errors.append(
                f"Cutout {p.name} has severe dark edge halo (black_halo_ratio={black_halo_ratio:.2f} > {CUTOUT_MAX_HALO_RATIO:.2f})"
            )

    return {"passed": len(errors) == 0, "errors": errors, "metrics": metrics}


def analyze_texture(image_path: str | Path) -> dict[str, Any]:
    """Validate that a texture image is a real photographic surface, not flat color or synthetic PIL noise."""
    p = Path(image_path)
    errors: list[str] = []
    metrics: dict[str, Any] = {
        "file": str(p),
        "width": 0,
        "height": 0,
        "entropy_bits": 0.0,
        "std_dev": 0.0,
        "autocorr_x": 0.0,
        "autocorr_y": 0.0,
        "autocorr_max": 0.0,
        "block_var_ratio": 0.0,
        "block64_var_ratio": 0.0,
    }
    if not p.exists() or not p.is_file():
        return {"passed": False, "errors": [f"Texture file not found: {p}"], "metrics": metrics}

    try:
        im = Image.open(p)
        im.load()
    except Exception as exc:
        return {"passed": False, "errors": [f"Cannot open texture image {p}: {exc}"], "metrics": metrics}

    metrics["width"], metrics["height"] = im.size
    if im.size[0] < 128 or im.size[1] < 128:
        errors.append(f"Texture {p.name} resolution too small ({im.size[0]}x{im.size[1]} < 128x128)")

    gray_im = im.convert("L").resize((512, 512), Image.Resampling.BILINEAR)
    arr = np.asarray(gray_im, dtype=np.float32)

    hist, _ = np.histogram(arr, bins=256, range=(0.0, 256.0))
    probs = hist[hist > 0] / float(hist.sum())
    entropy_bits = float(-(probs * np.log2(probs)).sum())
    std_dev = float(arr.std())
    var = float(arr.var())

    if var < 1e-6:
        cx, cy, block_var_ratio, block64_var_ratio = 0.0, 0.0, 0.0, 0.0
    else:
        centered = arr - arr.mean()
        cx = float((centered[:, :-1] * centered[:, 1:]).mean() / var)
        cy = float((centered[:-1, :] * centered[1:, :]).mean() / var)
        # 16x16 and 64x64 block mean variance ratios: pure or lightly blurred pixel noise collapses at 64x64
        blocks = arr.reshape(32, 16, 32, 16).mean(axis=(1, 3))
        block_var_ratio = float(blocks.var() / var)
        blocks64 = arr.reshape(8, 64, 8, 64).mean(axis=(1, 3))
        block64_var_ratio = float(blocks64.var() / var)

    autocorr_max = max(cx, cy)
    metrics["entropy_bits"] = round(entropy_bits, 3)
    metrics["std_dev"] = round(std_dev, 2)
    metrics["autocorr_x"] = round(cx, 4)
    metrics["autocorr_y"] = round(cy, 4)
    metrics["autocorr_max"] = round(autocorr_max, 4)
    metrics["block_var_ratio"] = round(block_var_ratio, 4)
    metrics["block64_var_ratio"] = round(block64_var_ratio, 4)

    if entropy_bits < TEXTURE_MIN_ENTROPY_BITS:
        errors.append(
            f"Texture {p.name} Shannon entropy {entropy_bits:.2f} bits < {TEXTURE_MIN_ENTROPY_BITS:.1f} "
            f"(flat/solid or overly synthetic surface)"
        )
    if std_dev < TEXTURE_MIN_STD_DEV:
        errors.append(
            f"Texture {p.name} std_dev {std_dev:.2f} < {TEXTURE_MIN_STD_DEV:.1f} (flat surface)"
        )
    if autocorr_max < TEXTURE_MIN_AUTOCORR:
        errors.append(
            f"Texture {p.name} lag-1 spatial autocorrelation {autocorr_max:.3f} < {TEXTURE_MIN_AUTOCORR:.2f} "
            f"(looks like synthetic random PIL noise, not a real photographic texture)"
        )
    if block_var_ratio < TEXTURE_MIN_BLOCK_VAR_RATIO:
        errors.append(
            f"Texture {p.name} macro block variance ratio {block_var_ratio:.4f} < {TEXTURE_MIN_BLOCK_VAR_RATIO:.3f} "
            f"(uncorrelated synthetic noise detected)"
        )
    if block64_var_ratio < TEXTURE_MIN_BLOCK64_VAR_RATIO:
        errors.append(
            f"Texture {p.name} 64x64 macro block variance ratio {block64_var_ratio:.4f} < {TEXTURE_MIN_BLOCK64_VAR_RATIO:.3f} "
            f"(blurred synthetic noise without photographic macro structure detected)"
        )

    return {"passed": len(errors) == 0, "errors": errors, "metrics": metrics}


def validate_registry(registry_path: str | Path, *, verify_files: bool = True) -> dict[str, Any]:
    """Validate assets_registry.json provenance, SHA-256 hashes, status rules, cutout alpha QA, and texture entropy."""
    reg_p = Path(registry_path).resolve()
    errors: list[str] = []
    cutout_reports: dict[str, Any] = {}
    texture_reports: dict[str, Any] = {}

    if not reg_p.exists():
        return {
            "passed": False,
            "errors": [f"Asset registry not found: {reg_p}"],
            "assets_by_id": {},
            "cutout_reports": cutout_reports,
            "texture_reports": texture_reports,
            "counts": {},
        }

    try:
        data = json.loads(reg_p.read_text(encoding="utf-8"))
    except Exception as exc:
        return {
            "passed": False,
            "errors": [f"Invalid JSON in asset registry {reg_p}: {exc}"],
            "assets_by_id": {},
            "cutout_reports": cutout_reports,
            "texture_reports": texture_reports,
            "counts": {},
        }

    assets = data.get("assets")
    if not isinstance(assets, list) or len(assets) == 0:
        return {
            "passed": False,
            "errors": ["assets_registry.json must contain a non-empty 'assets' list"],
            "assets_by_id": {},
            "cutout_reports": cutout_reports,
            "texture_reports": texture_reports,
            "counts": {},
        }

    reg_dir = reg_p.parent
    assets_by_id: dict[str, dict[str, Any]] = {}
    kind_counts = {k: 0 for k in VALID_KINDS}
    fallback_count = 0
    approved_fallback_count = 0

    for idx, entry in enumerate(assets):
        if not isinstance(entry, dict):
            errors.append(f"Asset entry #{idx} is not an object")
            continue
        aid = str(entry.get("id") or "").strip()
        kind = str(entry.get("kind") or "").strip().lower()
        source = str(entry.get("source") or "").strip()
        status = str(entry.get("status") or "").strip()
        declared_hash = str(entry.get("sha256") or "").strip().lower()

        if not aid:
            errors.append(f"Asset entry #{idx}: missing 'id'")
            continue
        if aid in assets_by_id:
            errors.append(f"Duplicate asset id {aid!r} in registry")
            continue
        assets_by_id[aid] = entry

        if kind not in VALID_KINDS:
            errors.append(f"Asset {aid!r}: invalid kind {kind!r} (expected one of {VALID_KINDS})")
        else:
            kind_counts[kind] += 1

        if not source:
            errors.append(f"Asset {aid!r}: missing provenance 'source'")
        elif status == "real" and SYNTHETIC_SOURCE_RE.search(source):
            errors.append(
                f"Asset {aid!r}: {kind or 'asset'} provenance source {source!r} indicates synthetic/fallback origin "
                f"while marked status='real'"
            )

        if status not in VALID_STATUSES:
            errors.append(f"Asset {aid!r}: invalid status {status!r} (expected one of {VALID_STATUSES})")
        elif status == "fallback":
            fallback_count += 1
            errors.append(
                f"Asset {aid!r}: status='fallback' is BLOCKING (zero silent fallback policy; "
                f"replace with real asset or obtain explicit USER_APPROVED_FALLBACK)"
            )
        elif status == "USER_APPROVED_FALLBACK":
            approved_fallback_count += 1
            note = str(entry.get("approval_note") or "").strip()
            if not note:
                errors.append(
                    f"Asset {aid!r}: status='USER_APPROVED_FALLBACK' requires non-empty 'approval_note'"
                )

        if not declared_hash or not SHA256_HEX_RE.match(declared_hash):
            errors.append(f"Asset {aid!r}: missing or invalid 64-char hex 'sha256'")

        disk_path = resolve_asset_disk_path(entry, reg_dir)
        if verify_files:
            if not disk_path.exists():
                errors.append(f"Asset {aid!r}: file missing on disk at {disk_path}")
                continue
            actual_hash = sha256_file(disk_path)
            if declared_hash and SHA256_HEX_RE.match(declared_hash) and actual_hash != declared_hash:
                errors.append(
                    f"Asset {aid!r}: sha256 mismatch (registry={declared_hash[:12]} != disk={actual_hash[:12]})"
                )
            if kind in ("cutout", "prop"):
                creport = analyze_cutout(disk_path)
                cutout_reports[aid] = creport
                if not creport["passed"]:
                    for ce in creport["errors"]:
                        errors.append(f"Asset {aid!r} cutout QA failed: {ce}")
            elif kind == "texture":
                treport = analyze_texture(disk_path)
                texture_reports[aid] = treport
                if not treport["passed"]:
                    for te in treport["errors"]:
                        errors.append(f"Asset {aid!r} texture QA failed: {te}")
            elif kind == "photo":
                try:
                    with Image.open(disk_path) as pim:
                        pim.load()
                        if pim.size[0] < 128 or pim.size[1] < 128:
                            errors.append(
                                f"Asset {aid!r} photo resolution too small ({pim.size[0]}x{pim.size[1]} < 128x128)"
                            )
                except Exception as exc:
                    errors.append(f"Asset {aid!r} photo unreadable: {exc}")

    return {
        "passed": len(errors) == 0,
        "errors": errors,
        "assets_by_id": assets_by_id,
        "cutout_reports": cutout_reports,
        "texture_reports": texture_reports,
        "counts": {
            "total": len(assets_by_id),
            **kind_counts,
            "blocking_fallbacks": fallback_count,
            "user_approved_fallbacks": approved_fallback_count,
        },
    }


def _make_checkerboard(width: int, height: int, c1: tuple[int, int, int], c2: tuple[int, int, int], cell: int = 16) -> Image.Image:
    ys = (np.arange(height) // cell)[:, None]
    xs = (np.arange(width) // cell)[None, :]
    pattern = ((ys + xs) % 2 == 0)[:, :, None]
    arr = np.where(pattern, np.array(c1, dtype=np.uint8), np.array(c2, dtype=np.uint8))
    return Image.fromarray(arr, mode="RGB")


def render_cutout_qa_sheet(
    items: list[tuple[str, Path, dict[str, Any]]],
    out_path: str | Path,
    *,
    tile_w: int = 320,
    tile_h: int = 320,
) -> Path:
    """Render side-by-side DARK and LIGHT background QA sheet for all cutouts/props."""
    out_p = Path(out_path)
    out_p.parent.mkdir(parents=True, exist_ok=True)
    if not items:
        raise ValueError("Cannot render cutout QA sheet with zero cutout items")

    pad = 24
    header_h = 64
    label_h = 54
    pair_w = tile_w * 2 + 12
    row_h = tile_h + label_h + pad
    cols = 2 if len(items) > 1 else 1
    rows = math.ceil(len(items) / cols)

    sheet_w = pad + cols * (pair_w + pad)
    sheet_h = header_h + pad + rows * row_h
    sheet = Image.new("RGB", (sheet_w, sheet_h), (18, 22, 30))
    draw = ImageDraw.Draw(sheet)

    try:
        font_title = ImageFont.truetype("arial.ttf", 24)
        font_label = ImageFont.truetype("arial.ttf", 15)
    except OSError:
        font_title = ImageFont.load_default()
        font_label = ImageFont.load_default()

    passed_n = sum(1 for _, _, rep in items if rep.get("passed"))
    draw.text(
        (pad, 18),
        f"CUTOUT ALPHA & EDGE QA SHEET (DARK + LIGHT)  |  {passed_n}/{len(items)} PASSED",
        fill=(248, 250, 252),
        font=font_title,
    )

    dark_bg_base = _make_checkerboard(tile_w, tile_h, (15, 23, 42), (30, 41, 59), cell=16)
    light_bg_base = _make_checkerboard(tile_w, tile_h, (248, 250, 252), (226, 232, 240), cell=16)

    for idx, (aid, fpath, report) in enumerate(items):
        r = idx // cols
        c = idx % cols
        ox = pad + c * (pair_w + pad)
        oy = header_h + pad + r * row_h

        dark_tile = dark_bg_base.copy()
        light_tile = light_bg_base.copy()

        try:
            src = Image.open(fpath).convert("RGBA")
            scale = min((tile_w - 24) / max(1, src.width), (tile_h - 24) / max(1, src.height))
            nw = max(1, int(round(src.width * scale)))
            nh = max(1, int(round(src.height * scale)))
            resized = src.resize((nw, nh), Image.Resampling.LANCZOS)
            px = (tile_w - nw) // 2
            py = (tile_h - nh) // 2
            dark_tile.paste(resized, (px, py), resized)
            light_tile.paste(resized, (px, py), resized)
        except Exception:
            pass

        sheet.paste(dark_tile, (ox, oy))
        sheet.paste(light_tile, (ox + tile_w + 12, oy))

        # Tile corner tags
        draw.rectangle([ox, oy, ox + 70, oy + 22], fill=(0, 0, 0))
        draw.text((ox + 8, oy + 3), "DARK", fill=(250, 204, 21), font=font_label)
        lx = ox + tile_w + 12
        draw.rectangle([lx, oy, lx + 74, oy + 22], fill=(15, 23, 42))
        draw.text((lx + 8, oy + 3), "LIGHT", fill=(248, 250, 252), font=font_label)

        m = report.get("metrics") or {}
        ok = bool(report.get("passed"))
        badge_col = (22, 163, 74) if ok else (220, 38, 38)
        status_txt = "PASS" if ok else "FAIL"
        draw.rectangle([ox, oy + tile_h + 4, ox + pair_w, oy + tile_h + label_h], fill=(30, 41, 59))
        draw.rectangle([ox, oy + tile_h + 4, ox + 72, oy + tile_h + label_h], fill=badge_col)
        draw.text((ox + 14, oy + tile_h + 18), status_txt, fill=(255, 255, 255), font=font_label)

        line1 = f"{aid} ({fpath.name})"
        line2 = (
            f"alpha={m.get('transparent_ratio', 0.0):.1%}  "
            f"bbox={m.get('bbox_fill_ratio', 0.0):.3f}  "
            f"w_halo={m.get('white_halo_ratio', 0.0):.2f}  "
            f"b_halo={m.get('black_halo_ratio', 0.0):.2f}"
        )
        draw.text((ox + 82, oy + tile_h + 8), line1[:62], fill=(248, 250, 252), font=font_label)
        draw.text((ox + 82, oy + tile_h + 29), line2, fill=(148, 163, 184), font=font_label)

    sheet.save(out_p, format="PNG")
    return out_p


def build_registry_entry(
    *,
    asset_id: str,
    kind: str,
    file_path: str | Path,
    source: str,
    license_str: str,
    status: str = "real",
    approval_note: str | None = None,
    relative_to: Path | None = None,
) -> dict[str, Any]:
    p = Path(file_path).resolve()
    if kind not in VALID_KINDS:
        raise ValueError(f"Invalid asset kind {kind!r}")
    if status not in VALID_STATUSES:
        raise ValueError(f"Invalid asset status {status!r}")
    if not p.exists():
        raise FileNotFoundError(f"Asset file not found: {p}")
    rel = os.path.relpath(p, relative_to).replace("\\", "/") if relative_to else str(p).replace("\\", "/")
    entry: dict[str, Any] = {
        "id": asset_id,
        "kind": kind,
        "path": rel,
        "source": source,
        "license": license_str,
        "sha256": sha256_file(p),
        "status": status,
    }
    if approval_note:
        entry["approval_note"] = approval_note
    return entry


def main() -> None:
    ap = argparse.ArgumentParser(description="Editorial Motion v13 Asset Provenance & Cutout/Texture QA")
    sub = ap.add_subparsers(dest="cmd", required=True)

    p_val = sub.add_parser("validate", help="Validate assets_registry.json (provenance, hashes, cutout QA, texture entropy)")
    p_val.add_argument("--registry", required=True, help="Path to assets_registry.json")
    p_val.add_argument("--qa-sheet", default=None, help="Optional output PNG path for Dark+Light cutout QA sheet")

    p_cut = sub.add_parser("check-cutout", help="Run alpha/bbox/halo QA on one PNG cutout")
    p_cut.add_argument("image", help="Path to PNG cutout")

    p_tex = sub.add_parser("check-texture", help="Run entropy/autocorrelation QA on one texture image")
    p_tex.add_argument("image", help="Path to texture image")

    args = ap.parse_args()

    if args.cmd == "check-cutout":
        res = analyze_cutout(args.image)
        print(json.dumps(res, indent=2))
        sys.exit(0 if res["passed"] else 1)

    if args.cmd == "check-texture":
        res = analyze_texture(args.image)
        print(json.dumps(res, indent=2))
        sys.exit(0 if res["passed"] else 1)

    if args.cmd == "validate":
        res = validate_registry(args.registry, verify_files=True)
        if args.qa_sheet:
            reg_dir = Path(args.registry).resolve().parent
            qa_items = []
            for aid, entry in res["assets_by_id"].items():
                if entry.get("kind") in ("cutout", "prop") and aid in res["cutout_reports"]:
                    qa_items.append((aid, resolve_asset_disk_path(entry, reg_dir), res["cutout_reports"][aid]))
            if qa_items:
                render_cutout_qa_sheet(qa_items, args.qa_sheet)
                res["qa_sheet"] = str(Path(args.qa_sheet).resolve())
        summary = {
            "passed": res["passed"],
            "counts": res["counts"],
            "errors": res["errors"],
            "qa_sheet": res.get("qa_sheet"),
            "cutout_metrics": {k: v["metrics"] for k, v in res["cutout_reports"].items()},
            "texture_metrics": {k: v["metrics"] for k, v in res["texture_reports"].items()},
        }
        print(json.dumps(summary, indent=2))
        sys.exit(0 if res["passed"] else 1)


if __name__ == "__main__":
    main()
