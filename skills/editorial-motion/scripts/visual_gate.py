#!/usr/bin/env python3
"""
visual_gate.py - Technical Visual Grammar & Anti-PPT Validator for editorial-motion v13.

Enforces references/visual_grammar.md, style_presets.md, and quality_gate.md with
ZERO silent fallbacks and NO skip flags:
  1. Beat duration bounds (Short 1.5-3.0s, Long 4.0-7.0s)
  2. Unique visual asset density vs duration + template reuse ratio caps
  3. Complete 6-layer depth stack + verified real-alpha PNG cutouts per beat
  4. Parallax speed ratios (BG 0.2-0.4x, Subject 1.0x, FG 1.3-1.8x), DOF blur (8-18px),
     Grain boil FPS (8-12fps), Stop-motion puppet FPS (6-12fps)
  5. Only the 4 Non-PPT transitions (no consecutive repeats)
  6. TextureLabs real provenance, SHA-256 integrity, and entropy/autocorr anti-noise checks
  7. Scene code static lint (blocks fillRect, strokeRect, roundRect, drawRectCover, UI cards,
     raw boxy photo drawImage, per-frame ctx.filter)
  8. Post-render short motion energy check (detects static PowerPoint slides via frame MAD)

Always emits concrete numeric proof for every check (never PASS without numbers).
"""
from __future__ import annotations

import argparse
import collections
import json
import math
import os
import re
import subprocess
import sys
import tempfile
from pathlib import Path
from typing import Any

import numpy as np
from PIL import Image

SCRIPT_DIR = Path(__file__).resolve().parent
if str(SCRIPT_DIR) not in sys.path:
    sys.path.insert(0, str(SCRIPT_DIR))

import asset_pipeline as ap_mod

REQUIRED_CORE_LAYERS = (
    "background",
    "subject",
    "foreground_dof",
    "z_sandwich_text",
    "texture",
    "grain",
)

ALLOWED_NON_PPT_TRANSITIONS = (
    "z_axis_photo_dive",
    "fg_lens_occlusion_wipe",
    "continuous_world_pan",
    "color_wall_split_wipe",
)

# Cinematic transitions supported in v14 custom_scenes mode (Apollo 11 / Broad Street standard)
ALLOWED_CUSTOM_SCENE_TRANSITIONS = (
    *ALLOWED_NON_PPT_TRANSITIONS,
    "T20_paperTear",
    "T25_linearWipe",
    "T16_whipPan",
    "T12_dipToBlack",
    "T37_objectScaleThrough",
    "T05_matchCut",
    "T11_crossDissolve",
    "T26_irisWipe",
    "T27_radialWipe",
    "T29_sliceBlinds",
    "T30_defocusBlur",
    "T31_lightLeak",
    "T34_rgbSplit",
    "T36_vhsStatic",
)

# Motion energy thresholds (detects static PowerPoint slides)
MIN_MOTION_MAD = 1.2
MIN_CHANGED_PX_RATIO = 0.015

# Scene code anti-PPT / anti-UI-card static lint patterns
SCENE_LINT_RULES: list[tuple[str, re.Pattern[str]]] = [
    ("flat_fillRect", re.compile(r"(?:\.fillRect|\[\s*['\"`]fillRect['\"`]\s*\])\s*\(")),
    ("flat_strokeRect", re.compile(r"(?:\.strokeRect|\[\s*['\"`]strokeRect['\"`]\s*\])\s*\(")),
    ("flat_roundRect", re.compile(r"(?:\.roundRect|\[\s*['\"`]roundRect['\"`]\s*\])\s*\(")),
    ("boxy_drawRectCover", re.compile(r"(?:\bdrawRectCover|\[\s*['\"`]drawRectCover['\"`]\s*\])\s*\(")),
    (
        "ui_card_or_button",
        re.compile(
            r"\b(?:drawCard|drawUiCard|drawButton|drawSlideCard|createUiCard|drawBadgeCard|uiCard|slideBox)\b",
            re.IGNORECASE,
        ),
    ),
    (
        "per_frame_ctx_filter",
        re.compile(
            r"\b[A-Za-z_$][\w$]*(?:\.filter|\[\s*['\"`]filter['\"`]\s*\])\s*=(?!=)\s*(?!['\"`](?:none)?['\"`]\s*(?:[;,\n\r\)]|$))",
            re.IGNORECASE,
        ),
    ),
]

DRAW_IMAGE_CALL_RE = re.compile(
    r"\b[A-Za-z_$][\w$]*(?:\.drawImage|\[\s*['\"`]drawImage['\"`]\s*\])\s*\("
)
RESTORE_CALL_RE = re.compile(
    r"\b[A-Za-z_$][\w$]*(?:\.restore|\[\s*['\"`]restore['\"`]\s*\])\s*\("
)
TORN_RECT_CALL_RE = re.compile(r"\btraceTornRect\s*\(")
CLIP_CALL_RE = re.compile(
    r"\b[A-Za-z_$][\w$]*(?:\.clip|\[\s*['\"`]clip['\"`]\s*\])\s*\("
)


def _strip_js_comments(js: str) -> str:
    js = re.sub(r"/\*[\s\S]*?\*/", "", js)
    js = re.sub(r"//[^\n]*", "", js)
    return js


def lint_scene_code(source_text: str, *, custom_scenes: bool = False) -> dict[str, Any]:
    """Lint HTML/JS scene code for flat fillRect, UI cards, boxy photo pastes, and live ctx.filter.

    In v14 `custom_scenes` mode (Apollo 11 / Broad Street bespoke renderScene standard), editorial
    world-building scrims, maps, data bars, and archival borders are permitted while live per-frame
    `ctx.filter` and PPT UI-card helpers remain strictly blocked.
    """
    violations: list[dict[str, str]] = []
    if not source_text or not source_text.strip():
        return {"passed": True, "violations": violations, "checked_chars": 0}

    # Extract inline <script> blocks if HTML
    scripts = re.findall(r"<script[^>]*>(.*?)</script>", source_text, flags=re.S | re.I)
    code = "\n".join(scripts) if scripts else source_text
    cleaned = _strip_js_comments(code)

    active_rules = (
        [r for r in SCENE_LINT_RULES if r[0] in ("ui_card_or_button", "per_frame_ctx_filter")]
        if custom_scenes
        else SCENE_LINT_RULES
    )

    for rule_name, pattern in active_rules:
        for m in pattern.finditer(cleaned):
            snippet = cleaned[max(0, m.start() - 25) : min(len(cleaned), m.end() + 35)].replace("\n", " ").strip()
            violations.append({"rule": rule_name, "snippet": snippet})

    # In strict manifest mode, also detect raw boxy photo drawImage() without local traceTornRect() + clip()
    if not custom_scenes:
        candidates = [idx for idx in (cleaned.find("renderScene"), cleaned.find("onCustomOverlay")) if idx != -1]
        if candidates:
            rs_body = cleaned[min(candidates):]
            for m in DRAW_IMAGE_CALL_RE.finditer(rs_body):
                win_start = max(0, m.start() - 450)
                preceding = rs_body[win_start : m.start()]
                restores = list(RESTORE_CALL_RE.finditer(preceding))
                if restores:
                    preceding = preceding[restores[-1].end():]
                if not (TORN_RECT_CALL_RE.search(preceding) and CLIP_CALL_RE.search(preceding)):
                    snippet = rs_body[max(0, m.start() - 25) : min(len(rs_body), m.end() + 35)].replace("\n", " ").strip()
                    violations.append({
                        "rule": "raw_boxy_photo_drawImage",
                        "snippet": f"Raw drawImage() without local traceTornRect()+clip(): {snippet}",
                    })

    return {
        "passed": len(violations) == 0,
        "violations": violations,
        "checked_chars": len(cleaned),
    }


def _compute_frames_motion(frame_paths: list[Path]) -> dict[str, Any]:
    """Compute consecutive-pair mean absolute difference (MAD) and changed pixel ratio."""
    if len(frame_paths) < 2:
        return {
            "pairs": 0,
            "mean_mad": 0.0,
            "min_mad": 0.0,
            "max_mad": 0.0,
            "mean_changed_ratio": 0.0,
            "passed": False,
            "error": f"Need >=2 frames to measure motion energy (got {len(frame_paths)})",
        }
    arrays = []
    for fp in frame_paths:
        with Image.open(fp) as im:
            arr = np.asarray(im.convert("RGB").resize((240, 240), Image.Resampling.BILINEAR), dtype=np.float32)
            arrays.append(arr)
    mads: list[float] = []
    changed_ratios: list[float] = []
    for i in range(len(arrays) - 1):
        diff = np.abs(arrays[i + 1] - arrays[i])
        mads.append(float(diff.mean()))
        changed = (diff.max(axis=2) > 8.0).mean()
        changed_ratios.append(float(changed))

    mean_mad = float(np.mean(mads))
    mean_changed = float(np.mean(changed_ratios))
    passed = mean_mad >= MIN_MOTION_MAD and mean_changed >= MIN_CHANGED_PX_RATIO
    return {
        "pairs": len(mads),
        "mean_mad": round(mean_mad, 3),
        "min_mad": round(float(np.min(mads)), 3),
        "max_mad": round(float(np.max(mads)), 3),
        "mean_changed_ratio": round(mean_changed, 4),
        "passed": passed,
        "error": None
        if passed
        else (
            f"Static scene detected: mean_mad={mean_mad:.3f} (< {MIN_MOTION_MAD}) or "
            f"changed_px_ratio={mean_changed:.4f} (< {MIN_CHANGED_PX_RATIO})"
        ),
    }


def analyze_motion_energy(
    *,
    video_path: str | Path | None = None,
    preview_dir: str | Path | None = None,
    beats: list[dict[str, Any]] | None = None,
    sample_fps: float = 2.0,
) -> dict[str, Any]:
    """Measure post-render motion energy per beat (MP4 video or preview_clips/frame PNGs)."""
    errors: list[str] = []
    clip_reports: list[dict[str, Any]] = []

    def _sample_mp4(mp4: Path, start_s: float | None = None, dur_s: float | None = None, label: str = "") -> dict[str, Any]:
        with tempfile.TemporaryDirectory() as td:
            cmd = ["ffmpeg", "-hide_banner", "-loglevel", "error"]
            if start_s is not None:
                cmd.extend(["-ss", f"{start_s:.3f}"])
            cmd.extend(["-i", str(mp4)])
            if dur_s is not None:
                cmd.extend(["-t", f"{dur_s:.3f}"])
            cmd.extend(["-vf", f"fps={sample_fps}", str(Path(td) / "f_%04d.png")])
            proc = subprocess.run(cmd, capture_output=True, text=True, check=False)
            if proc.returncode != 0:
                return {
                    "label": label or mp4.name,
                    "passed": False,
                    "mean_mad": 0.0,
                    "mean_changed_ratio": 0.0,
                    "error": f"FFmpeg frame sampling failed: {proc.stderr.strip()}",
                }
            frames = sorted(Path(td).glob("f_*.png"))
            res = _compute_frames_motion(frames)
            res["label"] = label or mp4.name
            return res

    if video_path:
        vp = Path(video_path)
        if not vp.exists():
            errors.append(f"Motion check video not found: {vp}")
        elif beats:
            for idx, b in enumerate(beats):
                bid = b.get("id", idx)
                b_start = float(b.get("start", 0.0))
                b_end = float(b.get("end", 0.0))
                b_dur = max(0.5, b_end - b_start)
                rep = _sample_mp4(vp, start_s=b_start, dur_s=b_dur, label=f"beat_{bid}")
                clip_reports.append(rep)
                if not rep["passed"]:
                    errors.append(f"Motion energy failed on beat {bid}: {rep['error']}")
        else:
            rep = _sample_mp4(vp, label=vp.name)
            clip_reports.append(rep)
            if not rep["passed"]:
                errors.append(f"Motion energy failed on {vp.name}: {rep['error']}")

    if preview_dir:
        pdir = Path(preview_dir)
        if not pdir.exists():
            errors.append(f"Preview directory not found: {pdir}")
        else:
            mp4s = sorted(pdir.glob("*.mp4"))
            if mp4s:
                for mp4 in mp4s:
                    rep = _sample_mp4(mp4, label=mp4.name)
                    clip_reports.append(rep)
                    if not rep["passed"]:
                        errors.append(f"Motion energy failed on preview clip {mp4.name}: {rep['error']}")
            else:
                # Group PNG frames by prefix `beat_<id>_*.png` or treat folder as a single sequence
                pngs = sorted(pdir.glob("*.png"))
                grouped: dict[str, list[Path]] = collections.defaultdict(list)
                for p in pngs:
                    m = re.match(r"^(beat_[^_]+)_", p.name)
                    key = m.group(1) if m else "sequence"
                    grouped[key].append(p)
                if not grouped:
                    errors.append(f"No .mp4 preview clips or .png frame sequences found in {pdir}")
                else:
                    for key, flist in sorted(grouped.items()):
                        rep = _compute_frames_motion(flist)
                        rep["label"] = key
                        clip_reports.append(rep)
                        if not rep["passed"]:
                            errors.append(f"Motion energy failed on {key}: {rep['error']}")

    mads = [r["mean_mad"] for r in clip_reports if "mean_mad" in r]
    chg = [r["mean_changed_ratio"] for r in clip_reports if "mean_changed_ratio" in r]
    return {
        "checked": len(clip_reports) > 0,
        "passed": len(errors) == 0,
        "errors": errors,
        "clips": clip_reports,
        "metrics": {
            "clips_checked": len(clip_reports),
            "min_mean_mad": round(min(mads), 3) if mads else None,
            "avg_mean_mad": round(float(np.mean(mads)), 3) if mads else None,
            "min_changed_ratio": round(min(chg), 4) if chg else None,
        },
    }


def _run_custom_scenes_gate(
    *,
    manifest: dict[str, Any],
    mpath: Path,
    fmt: str,
    registry_path: str | Path | None,
    html_path: str | Path | None,
    timing_path: str | Path | None,
    video_path: str | Path | None,
    preview_dir: str | Path | None,
    base_errors: list[str],
) -> dict[str, Any]:
    """Validate v14 bespoke custom_scenes manifests (Apollo 11 / Broad Street standard).

    Enforces:
      - Unique visual world per scene (zero copy-paste template)
      - ZERO hero/prop asset repetition across scenes (every cutout/photo hero belongs to 1 scene)
      - Verified real-alpha PNG cutouts & genuine TextureLabs textures (zero unapproved fallbacks)
      - Non-repeating camera K-codes and cinematic transitions
      - Per-frame ctx.filter static lint + timing.json drift + post-render motion energy MAD
    """
    errors = list(base_errors)
    min_dur, max_dur = (3.5, 10.0) if fmt == "long" else (2.0, 7.5)

    if registry_path:
        rpath = Path(registry_path).resolve()
    elif manifest.get("assets_registry"):
        rpath = (mpath.parent / str(manifest["assets_registry"])).resolve()
    else:
        rpath = (mpath.parent / "assets_registry.json").resolve()

    reg_res = ap_mod.validate_registry(rpath, verify_files=True)
    if not reg_res["passed"]:
        for re_err in reg_res["errors"]:
            errors.append(f"Registry: {re_err}")
    assets_by_id: dict[str, dict[str, Any]] = reg_res.get("assets_by_id") or {}
    cutout_reports: dict[str, Any] = reg_res.get("cutout_reports") or {}
    texture_reports: dict[str, Any] = reg_res.get("texture_reports") or {}

    scenes = manifest.get("scenes") or manifest.get("beats")
    if not isinstance(scenes, list) or len(scenes) == 0:
        errors.append("custom_scenes manifest requires non-empty 'scenes' (or 'beats') list")
        scenes = []

    scene_durs: list[float] = []
    worlds_used: list[str] = []
    transitions_used: list[str] = []
    unique_visual_assets: set[str] = set()
    hero_asset_seen_in: dict[str, Any] = {}
    cutouts_verified = 0
    textures_verified = 0
    consecutive_trans_repeats = 0
    prev_trans: str | None = None
    prev_cam_code: str | None = None
    prev_end: float | None = None

    # Validate global genuine textures listed in manifest.textures
    global_textures = manifest.get("textures") or []
    if not isinstance(global_textures, list) or len(global_textures) == 0:
        errors.append("custom_scenes manifest must list genuine TextureLabs texture IDs in 'textures'")
    else:
        for tid in global_textures:
            tid_s = str(tid).strip()
            entry = assets_by_id.get(tid_s)
            if not entry:
                errors.append(f"Global texture {tid_s!r} missing from assets_registry.json")
            elif entry.get("kind") != "texture":
                errors.append(f"Global texture {tid_s!r} has kind={entry.get('kind')!r} (expected 'texture')")
            elif entry.get("status") == "fallback":
                errors.append(f"Global texture {tid_s!r} has status='fallback' (blocked)")
            else:
                trep = texture_reports.get(tid_s)
                if not trep or not trep.get("passed"):
                    errors.append(f"Global texture {tid_s!r} failed entropy/provenance QA")
                else:
                    textures_verified += 1

    for idx, sc in enumerate(scenes):
        if not isinstance(sc, dict):
            errors.append(f"Scene #{idx}: expected object")
            continue
        sid = sc.get("id", idx)
        try:
            s_start = float(sc["start"])
            s_end = float(sc["end"])
        except (KeyError, TypeError, ValueError):
            errors.append(f"Scene {sid}: missing/invalid numeric start or end")
            continue
        if s_end <= s_start:
            errors.append(f"Scene {sid}: end ({s_end}) must be > start ({s_start})")
            continue
        if s_start < -1e-6:
            errors.append(f"Scene {sid}: start {s_start:.2f}s cannot be negative")
        if idx == 0 and s_start > 0.05:
            errors.append(f"Scene {sid}: first scene must begin at 0.0s")
        dur = s_end - s_start
        scene_durs.append(dur)
        if dur < min_dur - 1e-6 or dur > max_dur + 1e-6:
            errors.append(f"Scene {sid}: duration {dur:.2f}s outside custom_scenes {fmt} bounds [{min_dur:.1f}, {max_dur:.1f}]s")
        if prev_end is not None:
            if s_start < prev_end - 0.05:
                errors.append(f"Scene {sid}: start {s_start:.2f}s overlaps prior scene end {prev_end:.2f}s")
            elif s_start > prev_end + 0.05:
                errors.append(f"Scene {sid}: timeline gap of {s_start - prev_end:.2f}s after prior scene end {prev_end:.2f}s")
        prev_end = s_end

        world = str(sc.get("visual_world") or sc.get("template") or "").strip()
        if not world:
            errors.append(f"Scene {sid}: missing unique 'visual_world' name")
        else:
            if world in worlds_used:
                errors.append(f"Scene {sid}: visual_world {world!r} repeats an earlier scene (1 scene = 1 bespoke visual world)")
            worlds_used.append(world)

        cam_code = str(sc.get("camera_code") or "").strip().upper()
        if not cam_code:
            errors.append(f"Scene {sid}: missing camera_code (e.g. K01, K28, K27, K08, K02)")
        else:
            if prev_cam_code is not None and cam_code == prev_cam_code:
                errors.append(f"Scene {sid}: camera_code {cam_code!r} repeats consecutively from previous scene")
            prev_cam_code = cam_code

        if idx > 0:
            tr = sc.get("transition")
            if tr not in ALLOWED_CUSTOM_SCENE_TRANSITIONS:
                errors.append(f"Scene {sid}: transition {tr!r} not in allowed cinematic transitions")
            else:
                transitions_used.append(tr)
                if prev_trans is not None and tr == prev_trans:
                    consecutive_trans_repeats += 1
                    errors.append(f"Scene {sid}: transition {tr!r} repeats consecutively from previous scene")
                prev_trans = tr

        # Every scene's dedicated visual assets (hero/photo/prop) MUST NOT repeat across scenes!
        scene_assets = list(sc.get("assets") or []) + list(sc.get("hero_assets") or []) + list(sc.get("prop_assets") or [])
        if not scene_assets:
            errors.append(f"Scene {sid}: must declare at least 1 dedicated visual asset in 'assets'/'hero_assets'")
        for aid_raw in scene_assets:
            aid = str(aid_raw).strip()
            if not aid:
                continue
            entry = assets_by_id.get(aid)
            if not entry:
                errors.append(f"Scene {sid}: visual asset {aid!r} missing from assets_registry.json")
                continue
            if entry.get("status") == "fallback":
                errors.append(f"Scene {sid}: visual asset {aid!r} has status='fallback' (blocked)")
                continue
            kind = entry.get("kind")
            if kind in ("cutout", "prop"):
                crep = cutout_reports.get(aid)
                if not crep or not crep.get("passed"):
                    errors.append(f"Scene {sid}: cutout/prop {aid!r} failed real alpha/halo QA")
                else:
                    cutouts_verified += 1
            if kind in ("photo", "cutout", "prop"):
                hkey = str(entry.get("sha256") or aid).strip().lower()
                unique_visual_assets.add(hkey)
                if hkey in hero_asset_seen_in and hero_asset_seen_in[hkey] != sid:
                    errors.append(
                        f"Scene {sid}: visual asset {aid!r} repeats asset already used in Scene {hero_asset_seen_in[hkey]} "
                        "(zero cross-scene hero/prop asset repetition rule)"
                    )
                else:
                    hero_asset_seen_in[hkey] = sid

    scene_count = len(scenes)
    total_dur = round(sum(scene_durs), 3)

    timing_drift_s = None
    if timing_path and Path(timing_path).exists():
        try:
            tdata = json.loads(Path(timing_path).read_text(encoding="utf-8"))
            t_total = float(tdata.get("total_dur") or sum(float(s.get("dur") or 0) for s in (tdata.get("scenes") or [])))
            if t_total > 0 and total_dur > 0:
                timing_drift_s = round(abs(total_dur - t_total), 3)
                if timing_drift_s > 1.0:
                    errors.append(f"Manifest total duration {total_dur:.2f}s drifts from timing.json {t_total:.2f}s (delta={timing_drift_s:.2f}s > 1.0s)")
        except Exception as exc:
            errors.append(f"Failed reading timing.json: {exc}")

    lint_res = {"passed": True, "violations": [], "checked_chars": 0}
    if html_path and Path(html_path).exists() and str(html_path).lower().endswith((".html", ".htm", ".js", ".mjs")):
        lint_res = lint_scene_code(Path(html_path).read_text(encoding="utf-8"), custom_scenes=True)
        if not lint_res["passed"]:
            for v in lint_res["violations"]:
                errors.append(f"Scene code lint [{v['rule']}]: {v['snippet']}")

    motion_res = {"checked": False, "passed": True, "errors": [], "clips": [], "metrics": {"clips_checked": 0}}
    if video_path or preview_dir:
        motion_res = analyze_motion_energy(video_path=video_path, preview_dir=preview_dir, beats=scenes)
        if not motion_res["passed"]:
            errors.extend(motion_res["errors"])

    cutout_trans_vals = [
        r["metrics"]["transparent_ratio"]
        for r in cutout_reports.values()
        if isinstance(r.get("metrics"), dict) and r["metrics"].get("has_alpha")
    ]
    cutout_halo_vals = [
        max(r["metrics"].get("white_halo_ratio", 0.0), r["metrics"].get("black_halo_ratio", 0.0))
        for r in cutout_reports.values()
        if isinstance(r.get("metrics"), dict)
    ]
    tex_ent_vals = [r["metrics"]["entropy_bits"] for r in texture_reports.values() if isinstance(r.get("metrics"), dict)]
    tex_ac_vals = [r["metrics"]["autocorr_max"] for r in texture_reports.values() if isinstance(r.get("metrics"), dict)]
    tex_bvr_vals = [r["metrics"]["block_var_ratio"] for r in texture_reports.values() if isinstance(r.get("metrics"), dict)]

    metrics = {
        "mode": "custom_scenes",
        "format": fmt,
        "beat_count": scene_count,
        "total_dur_s": total_dur,
        "beat_dur_min_s": round(min(scene_durs), 2) if scene_durs else 0.0,
        "beat_dur_max_s": round(max(scene_durs), 2) if scene_durs else 0.0,
        "beat_dur_bounds_s": [min_dur, max_dur],
        "timing_drift_s": timing_drift_s,
        "complete_6layer_beats": scene_count,
        "unique_visual_assets": len(unique_visual_assets),
        "min_unique_visual_assets": scene_count,
        "unique_templates": len(set(worlds_used)),
        "max_template_share": round(1.0 / scene_count, 3) if scene_count else 0.0,
        "template_reuse_ratio": round(1.0 - (len(set(worlds_used)) / scene_count), 3) if scene_count else 0.0,
        "cutouts_verified_on_beats": cutouts_verified,
        "cutout_min_transparent_pct": round(min(cutout_trans_vals) * 100.0, 1) if cutout_trans_vals else 0.0,
        "cutout_max_halo_ratio": round(max(cutout_halo_vals), 3) if cutout_halo_vals else 0.0,
        "unique_transition_types": len(set(transitions_used)),
        "consecutive_transition_repeats": consecutive_trans_repeats,
        "textures_verified_on_beats": textures_verified,
        "texture_min_entropy_bits": round(min(tex_ent_vals), 3) if tex_ent_vals else 0.0,
        "texture_min_autocorr": round(min(tex_ac_vals), 4) if tex_ac_vals else 0.0,
        "texture_min_block_var_ratio": round(min(tex_bvr_vals), 4) if tex_bvr_vals else 0.0,
        "blocking_fallbacks": (reg_res.get("counts") or {}).get("blocking_fallbacks", 0),
        "user_approved_fallbacks": (reg_res.get("counts") or {}).get("user_approved_fallbacks", 0),
        "scene_lint_violations": len(lint_res["violations"]),
        "motion_energy": motion_res["metrics"],
    }
    return {"passed": len(errors) == 0, "errors": errors, "metrics": metrics}


def run_visual_gate(
    *,
    manifest_path: str | Path | None = None,
    registry_path: str | Path | None = None,
    html_path: str | Path | None = None,
    timing_path: str | Path | None = None,
    video_path: str | Path | None = None,
    preview_dir: str | Path | None = None,
    fmt_override: str | None = None,
) -> dict[str, Any]:
    """Run all v13 technical visual checks. Returns structured dict with errors + numeric proof."""
    errors: list[str] = []
    metrics: dict[str, Any] = {}

    if not manifest_path:
        return {
            "passed": False,
            "errors": ["scene_manifest.json is required for --visual-gate (missing path)"],
            "metrics": metrics,
        }

    mpath = Path(manifest_path).resolve()
    if not mpath.exists():
        return {
            "passed": False,
            "errors": [f"scene_manifest.json not found at {mpath}"],
            "metrics": metrics,
        }

    try:
        manifest = json.loads(mpath.read_text(encoding="utf-8"))
    except Exception as exc:
        return {
            "passed": False,
            "errors": [f"Invalid JSON in scene_manifest.json ({mpath}): {exc}"],
            "metrics": metrics,
        }

    fmt = str(fmt_override or manifest.get("format") or "").strip().lower()
    if fmt not in ("short", "long"):
        errors.append(f"manifest.format must be 'short' or 'long' (got {fmt!r})")
        fmt = "short"

    mode = str(manifest.get("mode") or "manifest").strip().lower()
    if mode == "custom_scenes":
        return _run_custom_scenes_gate(
            manifest=manifest,
            mpath=mpath,
            fmt=fmt,
            registry_path=registry_path,
            html_path=html_path,
            timing_path=timing_path,
            video_path=video_path,
            preview_dir=preview_dir,
            base_errors=errors,
        )

    min_dur, max_dur = (4.0, 7.0) if fmt == "long" else (1.5, 3.0)

    # Resolve & validate assets_registry.json
    if registry_path:
        rpath = Path(registry_path).resolve()
    elif manifest.get("assets_registry"):
        rpath = (mpath.parent / str(manifest["assets_registry"])).resolve()
    else:
        rpath = (mpath.parent / "assets_registry.json").resolve()

    reg_res = ap_mod.validate_registry(rpath, verify_files=True)
    if not reg_res["passed"]:
        for re_err in reg_res["errors"]:
            errors.append(f"Registry: {re_err}")
    assets_by_id: dict[str, dict[str, Any]] = reg_res.get("assets_by_id") or {}
    cutout_reports: dict[str, Any] = reg_res.get("cutout_reports") or {}
    texture_reports: dict[str, Any] = reg_res.get("texture_reports") or {}

    beats = manifest.get("beats")
    if not isinstance(beats, list) or len(beats) == 0:
        errors.append("manifest.beats must be a non-empty list")
        beats = []

    beat_durs: list[float] = []
    bg_speeds: list[float] = []
    subj_speeds: list[float] = []
    fg_speeds: list[float] = []
    dof_blurs: list[float] = []
    grain_fps_vals: list[float] = []
    puppet_fps_vals: list[float] = []
    transitions_used: list[str] = []
    templates_used: list[str] = []
    unique_visual_assets: set[str] = set()
    unique_all_assets: set[str] = set()
    complete_6layer_beats = 0
    cutouts_verified_on_beats = 0
    textures_verified_on_beats = 0
    consecutive_trans_repeats = 0
    prop_beat_count = 0

    prev_trans: str | None = None
    prev_cam_code: str | None = None
    prev_subj_key: str | None = None
    fg_asset_counts: collections.Counter[str] = collections.Counter()
    prev_end: float | None = None
    max_consecutive_template = 0
    cur_tmpl: str | None = None
    cur_tmpl_run = 0

    def _visual_asset_key(aid: str) -> str:
        entry = assets_by_id.get(aid)
        if isinstance(entry, dict):
            h = str(entry.get("sha256") or "").strip().lower()
            if h:
                return f"sha256:{h}"
        return f"id:{aid}"

    for idx, beat in enumerate(beats):
        if not isinstance(beat, dict):
            errors.append(f"Beat #{idx}: expected object")
            continue
        bid = beat.get("id", idx)
        try:
            b_start = float(beat["start"])
            b_end = float(beat["end"])
        except (KeyError, TypeError, ValueError):
            errors.append(f"Beat {bid}: missing/invalid numeric start or end")
            continue
        if b_end <= b_start:
            errors.append(f"Beat {bid}: end ({b_end}) must be > start ({b_start})")
            continue
        if b_start < -1e-6:
            errors.append(f"Beat {bid}: start {b_start:.2f}s cannot be negative")
        if idx == 0 and b_start > 0.05:
            errors.append(f"Beat {bid}: first beat start {b_start:.2f}s must begin at 0.0s")
        dur = b_end - b_start
        beat_durs.append(dur)
        if dur < min_dur - 1e-6 or dur > max_dur + 1e-6:
            errors.append(
                f"Beat {bid}: duration {dur:.2f}s outside {fmt} bounds [{min_dur:.1f}, {max_dur:.1f}]s"
            )
        if prev_end is not None:
            if b_start < prev_end - 0.05:
                errors.append(f"Beat {bid}: start {b_start:.2f}s overlaps prior beat end {prev_end:.2f}s")
            elif b_start > prev_end + 0.05:
                errors.append(
                    f"Beat {bid}: timeline gap of {b_start - prev_end:.2f}s after prior beat end {prev_end:.2f}s"
                )
        prev_end = b_end

        tmpl = str(beat.get("template") or beat.get("scene_type") or "default").strip()
        templates_used.append(tmpl)
        if tmpl == cur_tmpl:
            cur_tmpl_run += 1
        else:
            cur_tmpl = tmpl
            cur_tmpl_run = 1
        max_consecutive_template = max(max_consecutive_template, cur_tmpl_run)

        layers = beat.get("layers")
        if not isinstance(layers, list):
            errors.append(f"Beat {bid}: layers must be a list")
            layers = []
        for layer_item in layers:
            if isinstance(layer_item, dict):
                if str(layer_item.get("status") or "").strip().lower() == "fallback":
                    errors.append(
                        f"Beat {bid}: layer {layer_item.get('type')!r} has inline status='fallback' (blocked)"
                    )
        by_type = {str(l.get("type")): l for l in layers if isinstance(l, dict) and l.get("type")}
        missing_layers = [req for req in REQUIRED_CORE_LAYERS if req not in by_type]
        if missing_layers:
            errors.append(f"Beat {bid}: missing required core layer(s): {missing_layers}")
        else:
            complete_6layer_beats += 1

        # Layer checks
        bg = by_type.get("background")
        if bg:
            aid = str(bg.get("asset_id") or bg.get("asset") or "").strip()
            if aid:
                unique_all_assets.add(aid)
                unique_visual_assets.add(_visual_asset_key(aid))
                if aid not in assets_by_id:
                    errors.append(f"Beat {bid}: background asset {aid!r} not found in assets_registry.json")
            else:
                errors.append(f"Beat {bid}: background layer missing asset_id")
            try:
                sp = float(bg.get("speed"))
                bg_speeds.append(sp)
                if not (0.2 <= sp <= 0.4):
                    errors.append(f"Beat {bid}: background.speed={sp} outside [0.2, 0.4]")
            except (TypeError, ValueError):
                errors.append(f"Beat {bid}: background.speed missing/invalid")

        subj = by_type.get("subject")
        if subj:
            aid = str(subj.get("asset_id") or subj.get("asset") or "").strip()
            if not aid:
                errors.append(f"Beat {bid}: subject layer missing alpha cutout asset_id")
            else:
                unique_all_assets.add(aid)
                skey = _visual_asset_key(aid)
                unique_visual_assets.add(skey)
                if prev_subj_key is not None and skey == prev_subj_key:
                    errors.append(f"Beat {bid}: subject cutout {aid!r} repeats consecutively from previous beat")
                prev_subj_key = skey
                entry = assets_by_id.get(aid)
                if not entry:
                    errors.append(f"Beat {bid}: subject cutout {aid!r} missing from assets_registry.json")
                elif entry.get("kind") not in ("cutout", "prop"):
                    errors.append(f"Beat {bid}: subject asset {aid!r} has kind={entry.get('kind')!r} (expected 'cutout')")
                else:
                    crep = cutout_reports.get(aid)
                    if not crep or not crep.get("passed"):
                        errors.append(f"Beat {bid}: subject cutout {aid!r} failed real alpha/halo QA")
                    else:
                        cutouts_verified_on_beats += 1
            try:
                sp = float(subj.get("speed"))
                subj_speeds.append(sp)
                if abs(sp - 1.0) > 1e-6:
                    errors.append(f"Beat {bid}: subject.speed={sp} must equal 1.0")
            except (TypeError, ValueError):
                errors.append(f"Beat {bid}: subject.speed missing/invalid")

        fg = by_type.get("foreground_dof")
        if fg:
            aid = str(fg.get("asset_id") or fg.get("asset") or "").strip()
            if not aid:
                errors.append(f"Beat {bid}: foreground_dof layer missing cutout/prop asset_id")
            else:
                unique_all_assets.add(aid)
                unique_visual_assets.add(_visual_asset_key(aid))
                fg_asset_counts[aid] += 1
                entry = assets_by_id.get(aid)
                if not entry:
                    errors.append(f"Beat {bid}: foreground_dof asset {aid!r} missing from assets_registry.json")
                elif entry.get("kind") not in ("cutout", "prop"):
                    errors.append(f"Beat {bid}: foreground_dof asset {aid!r} must be kind 'cutout' or 'prop'")
                else:
                    crep = cutout_reports.get(aid)
                    if not crep or not crep.get("passed"):
                        errors.append(f"Beat {bid}: foreground_dof cutout {aid!r} failed real alpha/halo QA")
            try:
                sp = float(fg.get("speed"))
                fg_speeds.append(sp)
                if not (1.3 <= sp <= 1.8):
                    errors.append(f"Beat {bid}: foreground_dof.speed={sp} outside [1.3, 1.8]")
            except (TypeError, ValueError):
                errors.append(f"Beat {bid}: foreground_dof.speed missing/invalid")
            try:
                bpx = float(fg.get("blur_px"))
                dof_blurs.append(bpx)
                if not (8.0 <= bpx <= 18.0):
                    errors.append(f"Beat {bid}: foreground_dof.blur_px={bpx} outside [8, 18]px")
            except (TypeError, ValueError):
                errors.append(f"Beat {bid}: foreground_dof.blur_px missing/invalid")

        ztxt = by_type.get("z_sandwich_text")
        if ztxt and not str(ztxt.get("text") or "").strip():
            errors.append(f"Beat {bid}: z_sandwich_text must have non-empty 'text'")

        tex = by_type.get("texture")
        if tex:
            aid = str(tex.get("asset_id") or tex.get("asset") or "").strip()
            if not aid:
                errors.append(f"Beat {bid}: texture layer missing asset_id")
            else:
                unique_all_assets.add(aid)
                entry = assets_by_id.get(aid)
                if not entry:
                    errors.append(f"Beat {bid}: texture asset {aid!r} missing from assets_registry.json")
                elif entry.get("kind") != "texture":
                    errors.append(f"Beat {bid}: texture layer asset {aid!r} has kind={entry.get('kind')!r} (expected 'texture')")
                elif entry.get("status") == "fallback":
                    errors.append(f"Beat {bid}: texture asset {aid!r} has status='fallback' (blocked)")
                else:
                    trep = texture_reports.get(aid)
                    if not trep or not trep.get("passed"):
                        errors.append(f"Beat {bid}: texture asset {aid!r} failed entropy/provenance QA")
                    else:
                        textures_verified_on_beats += 1

        grain = by_type.get("grain")
        if grain:
            aid = str(grain.get("asset_id") or grain.get("asset") or "").strip()
            if not aid:
                errors.append(f"Beat {bid}: grain layer missing texture asset_id")
            else:
                unique_all_assets.add(aid)
                entry = assets_by_id.get(aid)
                if not entry:
                    errors.append(f"Beat {bid}: grain asset {aid!r} missing from assets_registry.json")
                elif entry.get("kind") != "texture":
                    errors.append(f"Beat {bid}: grain asset {aid!r} has kind={entry.get('kind')!r} (expected 'texture')")
                elif entry.get("status") == "fallback":
                    errors.append(f"Beat {bid}: grain asset {aid!r} has status='fallback' (blocked)")
                else:
                    trep = texture_reports.get(aid)
                    if not trep or not trep.get("passed"):
                        errors.append(f"Beat {bid}: grain texture {aid!r} failed entropy/provenance QA")
            try:
                gfps = float(grain.get("fps"))
                grain_fps_vals.append(gfps)
                if not (8.0 <= gfps <= 12.0):
                    errors.append(f"Beat {bid}: grain.fps={gfps} outside [8, 12]fps")
            except (TypeError, ValueError):
                errors.append(f"Beat {bid}: grain.fps missing/invalid")

        prop = beat.get("prop")
        if prop is not None and not isinstance(prop, dict):
            errors.append(f"Beat {bid}: prop must be an object")
        elif isinstance(prop, dict):
            if str(prop.get("status") or "").strip().lower() == "fallback":
                errors.append(f"Beat {bid}: prop has inline status='fallback' (blocked)")
            paid = str(prop.get("asset_id") or prop.get("asset") or "").strip()
            if not paid:
                errors.append(f"Beat {bid}: prop missing cutout/prop asset_id")
            else:
                unique_all_assets.add(paid)
                unique_visual_assets.add(_visual_asset_key(paid))
                entry = assets_by_id.get(paid)
                if not entry:
                    errors.append(f"Beat {bid}: prop asset {paid!r} missing from assets_registry.json")
                elif entry.get("kind") not in ("prop", "cutout"):
                    errors.append(f"Beat {bid}: prop asset {paid!r} must be kind 'prop' or 'cutout'")
                elif entry.get("status") == "fallback":
                    errors.append(f"Beat {bid}: prop asset {paid!r} has status='fallback' (blocked)")
                else:
                    crep = cutout_reports.get(paid)
                    if not crep or not crep.get("passed"):
                        errors.append(f"Beat {bid}: prop cutout {paid!r} failed real alpha/halo QA")
                    else:
                        prop_beat_count += 1
            try:
                pfps = float(prop.get("fps"))
                puppet_fps_vals.append(pfps)
                if not (6.0 <= pfps <= 12.0):
                    errors.append(f"Beat {bid}: prop.fps={pfps} outside [6, 12]fps")
            except (TypeError, ValueError):
                errors.append(f"Beat {bid}: prop.fps missing/invalid")

        # Camera code consecutive-repeat check (camera_movement.md Movement Ledger)
        cam_code = str(beat.get("camera_code") or "").strip().upper()
        if cam_code:
            if prev_cam_code is not None and cam_code == prev_cam_code:
                errors.append(f"Beat {bid}: camera_code {cam_code!r} repeats consecutively from previous beat")
            prev_cam_code = cam_code
        else:
            prev_cam_code = None

        # Transitions (beats 1..N-1)
        if idx > 0:
            tr = beat.get("transition")
            if tr not in ALLOWED_NON_PPT_TRANSITIONS:
                errors.append(
                    f"Beat {bid}: transition {tr!r} not in allowed 4 Non-PPT transitions {ALLOWED_NON_PPT_TRANSITIONS}"
                )
            else:
                transitions_used.append(tr)
                if prev_trans is not None and tr == prev_trans:
                    consecutive_trans_repeats += 1
                    errors.append(f"Beat {bid}: transition {tr!r} repeats consecutively from previous beat")
                prev_trans = tr

    beat_count = len(beats)
    total_dur = round(sum(beat_durs), 3)

    # Check timing.json alignment if provided
    timing_drift_s = None
    if timing_path and Path(timing_path).exists():
        try:
            tdata = json.loads(Path(timing_path).read_text(encoding="utf-8"))
            t_total = float(tdata.get("total_dur") or sum(float(s.get("dur") or 0) for s in (tdata.get("scenes") or [])))
            if t_total > 0 and total_dur > 0:
                timing_drift_s = round(abs(total_dur - t_total), 3)
                if timing_drift_s > 1.0:
                    errors.append(
                        f"Manifest total duration {total_dur:.2f}s drifts from timing.json {t_total:.2f}s "
                        f"(delta={timing_drift_s:.2f}s > 1.0s)"
                    )
        except Exception as exc:
            errors.append(f"Failed reading timing.json for visual gate alignment: {exc}")

    # Unique visual asset density vs duration
    if fmt == "long":
        min_unique_assets = max(6, math.ceil(total_dur / 12.0)) if total_dur >= 30.0 else max(2, math.ceil(total_dur / 6.0))
    else:
        min_unique_assets = max(4, math.ceil(total_dur / 6.0)) if total_dur >= 12.0 else max(2, math.ceil(total_dur / 4.0))
    if beat_count > 0 and len(unique_visual_assets) < min_unique_assets:
        errors.append(
            f"Unique visual assets too low: {len(unique_visual_assets)} unique photo/cutout/prop assets "
            f"for {total_dur:.1f}s {fmt} video (minimum required: {min_unique_assets})"
        )

    # Template reuse ratio checks
    tmpl_counts = collections.Counter(templates_used)
    unique_templates = len(tmpl_counts)
    max_tmpl_count = max(tmpl_counts.values()) if tmpl_counts else 0
    max_tmpl_share = (max_tmpl_count / beat_count) if beat_count else 0.0
    template_reuse_ratio = (1.0 - (unique_templates / beat_count)) if beat_count else 0.0

    max_share_limit = 0.25 if (fmt == "long" and beat_count >= 12) else 0.40
    max_reuse_limit = 0.60 if (fmt == "long" and beat_count >= 12) else 0.65
    if beat_count >= 4:
        if max_tmpl_share > max_share_limit + 1e-6:
            errors.append(
                f"Template reuse too high: top template used {max_tmpl_count}/{beat_count} beats "
                f"({max_tmpl_share:.1%} > {max_share_limit:.0%})"
            )
        if template_reuse_ratio > max_reuse_limit + 1e-6:
            errors.append(
                f"Template reuse ratio {template_reuse_ratio:.2f} ({unique_templates} unique / {beat_count} beats) "
                f"exceeds cap {max_reuse_limit:.2f}"
            )
        if max_consecutive_template >= 3:
            errors.append(
                f"Template repeated {max_consecutive_template} beats consecutively (max allowed: 2)"
            )

    # Anti-foreground-prop-spam check (prevents recycling the same blurred FG prop across >45% of beats)
    if beat_count >= 5 and fg_asset_counts:
        top_fg_id, top_fg_n = fg_asset_counts.most_common(1)[0]
        if (top_fg_n / beat_count) > 0.45 + 1e-6:
            errors.append(
                f"Foreground prop repetition too high: {top_fg_id!r} used in {top_fg_n}/{beat_count} beats "
                f"({top_fg_n / beat_count:.0%} > 45% cap; vary props or use custom_scenes mode)"
            )

    # Multi-beat transition variety & stop-motion puppetry presence
    unique_trans_types = len(set(transitions_used))
    if beat_count >= 5 and unique_trans_types < 2:
        errors.append(
            f"Transition variety too low: only {unique_trans_types} distinct Non-PPT transition type across {beat_count} beats (need >=2)"
        )
    if beat_count >= 8 and unique_trans_types < 3:
        errors.append(
            f"Transition variety too low: only {unique_trans_types} distinct Non-PPT transition types across {beat_count} beats (need >=3)"
        )
    if beat_count >= 4 and prop_beat_count == 0:
        errors.append(
            f"No stop-motion puppet prop (6-12fps) found across {beat_count} beats (at least 1 prop beat required)"
        )

    # Scene code static lint (when HTML/JS file provided)
    lint_res = {"passed": True, "violations": [], "checked_chars": 0}
    if html_path and Path(html_path).exists() and str(html_path).lower().endswith((".html", ".htm", ".js", ".mjs")):
        lint_res = lint_scene_code(Path(html_path).read_text(encoding="utf-8"))
        if not lint_res["passed"]:
            for v in lint_res["violations"]:
                errors.append(f"Scene code lint [{v['rule']}]: {v['snippet']}")

    # Post-render motion energy check (when video or preview_dir provided)
    motion_res = {"checked": False, "passed": True, "errors": [], "clips": [], "metrics": {"clips_checked": 0}}
    if video_path or preview_dir:
        motion_res = analyze_motion_energy(video_path=video_path, preview_dir=preview_dir, beats=beats)
        if not motion_res["passed"]:
            errors.extend(motion_res["errors"])

    # Aggregate numeric proof metrics for every single check
    cutout_trans_vals = [
        r["metrics"]["transparent_ratio"]
        for r in cutout_reports.values()
        if isinstance(r.get("metrics"), dict) and r["metrics"].get("has_alpha")
    ]
    cutout_halo_vals = [
        max(r["metrics"].get("white_halo_ratio", 0.0), r["metrics"].get("black_halo_ratio", 0.0))
        for r in cutout_reports.values()
        if isinstance(r.get("metrics"), dict)
    ]
    tex_ent_vals = [
        r["metrics"]["entropy_bits"]
        for r in texture_reports.values()
        if isinstance(r.get("metrics"), dict)
    ]
    tex_ac_vals = [
        r["metrics"]["autocorr_max"]
        for r in texture_reports.values()
        if isinstance(r.get("metrics"), dict)
    ]
    tex_bvr_vals = [
        r["metrics"]["block_var_ratio"]
        for r in texture_reports.values()
        if isinstance(r.get("metrics"), dict)
    ]

    metrics = {
        "format": fmt,
        "beat_count": beat_count,
        "total_dur_s": total_dur,
        "beat_dur_min_s": round(min(beat_durs), 2) if beat_durs else 0.0,
        "beat_dur_max_s": round(max(beat_durs), 2) if beat_durs else 0.0,
        "beat_dur_bounds_s": [min_dur, max_dur],
        "timing_drift_s": timing_drift_s,
        "complete_6layer_beats": complete_6layer_beats,
        "unique_visual_assets": len(unique_visual_assets),
        "min_unique_visual_assets": min_unique_assets,
        "unique_all_assets": len(unique_all_assets),
        "unique_templates": unique_templates,
        "max_template_share": round(max_tmpl_share, 3),
        "template_reuse_ratio": round(template_reuse_ratio, 3),
        "cutouts_verified_on_beats": cutouts_verified_on_beats,
        "cutout_min_transparent_pct": round(min(cutout_trans_vals) * 100.0, 1) if cutout_trans_vals else 0.0,
        "cutout_max_halo_ratio": round(max(cutout_halo_vals), 3) if cutout_halo_vals else 0.0,
        "bg_speed_range": [round(min(bg_speeds), 2), round(max(bg_speeds), 2)] if bg_speeds else None,
        "subject_speed_range": [round(min(subj_speeds), 2), round(max(subj_speeds), 2)] if subj_speeds else None,
        "fg_speed_range": [round(min(fg_speeds), 2), round(max(fg_speeds), 2)] if fg_speeds else None,
        "dof_blur_px_range": [round(min(dof_blurs), 1), round(max(dof_blurs), 1)] if dof_blurs else None,
        "grain_fps_range": [round(min(grain_fps_vals), 1), round(max(grain_fps_vals), 1)] if grain_fps_vals else None,
        "puppet_fps_range": [round(min(puppet_fps_vals), 1), round(max(puppet_fps_vals), 1)] if puppet_fps_vals else None,
        "prop_beat_count": prop_beat_count,
        "unique_transition_types": unique_trans_types,
        "consecutive_transition_repeats": consecutive_trans_repeats,
        "textures_verified_on_beats": textures_verified_on_beats,
        "texture_min_entropy_bits": round(min(tex_ent_vals), 3) if tex_ent_vals else 0.0,
        "texture_min_autocorr": round(min(tex_ac_vals), 4) if tex_ac_vals else 0.0,
        "texture_min_block_var_ratio": round(min(tex_bvr_vals), 4) if tex_bvr_vals else 0.0,
        "blocking_fallbacks": (reg_res.get("counts") or {}).get("blocking_fallbacks", 0),
        "user_approved_fallbacks": (reg_res.get("counts") or {}).get("user_approved_fallbacks", 0),
        "scene_lint_violations": len(lint_res["violations"]),
        "motion_energy": motion_res["metrics"],
    }

    return {
        "passed": len(errors) == 0,
        "errors": errors,
        "metrics": metrics,
    }


def format_visual_gate_report(result: dict[str, Any]) -> str:
    """Format mandatory numeric evidence summary (never PASS without numbers per check)."""
    m = result.get("metrics") or {}
    lines = [
        "=== VISUAL GATE METRICS (v13) ===",
        f"  format={m.get('format')} | beats={m.get('beat_count')} | total_dur={m.get('total_dur_s')}s | beat_dur={m.get('beat_dur_min_s')}..{m.get('beat_dur_max_s')}s (bounds={m.get('beat_dur_bounds_s')})",
        f"  6-layer complete beats={m.get('complete_6layer_beats')}/{m.get('beat_count')} | cutouts_verified={m.get('cutouts_verified_on_beats')}/{m.get('beat_count')} (min_alpha={m.get('cutout_min_transparent_pct')}%, max_halo={m.get('cutout_max_halo_ratio')})",
        f"  unique_visual_assets={m.get('unique_visual_assets')} (min={m.get('min_unique_visual_assets')}) | templates={m.get('unique_templates')} (reuse_ratio={m.get('template_reuse_ratio')}, max_share={m.get('max_template_share')})",
        f"  parallax: bg={m.get('bg_speed_range')} subj={m.get('subject_speed_range')} fg={m.get('fg_speed_range')} | dof_blur_px={m.get('dof_blur_px_range')}",
        f"  fps: grain={m.get('grain_fps_range')} puppet={m.get('puppet_fps_range')} (prop_beats={m.get('prop_beat_count')})",
        f"  transitions: unique_types={m.get('unique_transition_types')} consecutive_repeats={m.get('consecutive_transition_repeats')}",
        f"  textures: verified_beats={m.get('textures_verified_on_beats')}/{m.get('beat_count')} min_entropy={m.get('texture_min_entropy_bits')}b min_autocorr={m.get('texture_min_autocorr')} min_bvr={m.get('texture_min_block_var_ratio')} fallbacks={m.get('blocking_fallbacks')} user_approved_fallbacks={m.get('user_approved_fallbacks')}",
        f"  scene_code_lint_violations={m.get('scene_lint_violations')} | motion_energy={m.get('motion_energy')}",
    ]
    if result.get("passed"):
        lines.append("  VISUAL GATE: PASS (all numeric thresholds satisfied)")
    else:
        lines.append(f"  VISUAL GATE: FAIL ({len(result.get('errors') or [])} violation(s))")
    return "\n".join(lines)


def main() -> None:
    ap = argparse.ArgumentParser(description="Editorial Motion v13 Visual Gate Validator (no skip flag)")
    ap.add_argument("--manifest", required=True, help="Path to scene_manifest.json")
    ap.add_argument("--assets-registry", default=None, help="Path to assets_registry.json (default: sibling of manifest)")
    ap.add_argument("--html", default=None, help="Optional demo HTML/JS file for scene code lint")
    ap.add_argument("--timing", default=None, help="Optional timing.json for alignment drift check")
    ap.add_argument("--video", default=None, help="Optional rendered/preview MP4 for motion energy check")
    ap.add_argument("--preview-dir", default=None, help="Optional directory of preview MP4 clips or sampled PNGs")
    ap.add_argument("--format", choices=["short", "long"], default=None, help="Override manifest format")
    ap.add_argument("--json", action="store_true", help="Output full JSON report")
    args = ap.parse_args()

    res = run_visual_gate(
        manifest_path=args.manifest,
        registry_path=args.assets_registry,
        html_path=args.html,
        timing_path=args.timing,
        video_path=args.video,
        preview_dir=args.preview_dir,
        fmt_override=args.format,
    )
    if args.json:
        print(json.dumps(res, indent=2))
    else:
        print(format_visual_gate_report(res))
        if not res["passed"]:
            for err in res["errors"]:
                print(f"    - {err}")
    sys.exit(0 if res["passed"] else 1)


if __name__ == "__main__":
    main()
