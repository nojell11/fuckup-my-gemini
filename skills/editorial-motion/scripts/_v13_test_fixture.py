#!/usr/bin/env python3
"""Shared self-contained valid v13 visual fixture generator for unit tests.

Builds a genuinely compliant scene_manifest.json + assets_registry.json + real-alpha
organic silhouette PNG cutouts + multi-scale tactile surface textures in a temp dir
so `--final` tests can exercise full `--visual-gate` enforcement without any bypass.
"""
from __future__ import annotations

import json
import math
from pathlib import Path
from typing import Any

import numpy as np
from PIL import Image

import asset_pipeline as ap_mod


def make_organic_cutout_png(path: Path, *, seed: int = 1, color: tuple[int, int, int] = (70, 95, 130)) -> Path:
    """Create a 256x256 RGBA PNG with an organic non-rectangular silhouette and clean anti-aliased edge."""
    h, w = 256, 256
    yy, xx = np.mgrid[0:h, 0:w].astype(np.float32)
    cy, cx = h * 0.52, w * 0.5
    ang = np.arctan2(yy - cy, xx - cx)
    dist = np.hypot(xx - cx, (yy - cy) * 0.85)
    # Organic multi-lobe silhouette (non-bounding-box, ~55-65% transparent)
    rad = 68.0 + 16.0 * np.sin(3 * ang + seed) + 10.0 * np.cos(5 * ang - seed * 0.7)
    alpha = np.clip((rad - dist) * 28.0 + 128.0, 0, 255).astype(np.uint8)
    rgba = np.zeros((h, w, 4), dtype=np.uint8)
    shade = (0.75 + 0.25 * np.sin((xx + yy) / 28.0 + seed)).astype(np.float32)
    rgba[:, :, 0] = np.clip(color[0] * shade, 25, 220).astype(np.uint8)
    rgba[:, :, 1] = np.clip(color[1] * shade, 25, 220).astype(np.uint8)
    rgba[:, :, 2] = np.clip(color[2] * shade, 25, 220).astype(np.uint8)
    rgba[:, :, 3] = alpha
    path.parent.mkdir(parents=True, exist_ok=True)
    Image.fromarray(rgba, mode="RGBA").save(path, format="PNG")
    return path


def make_tactile_texture_jpg(path: Path, *, seed: int = 1) -> Path:
    """Create a 512x512 multi-scale tactile surface image (wood/paper fiber macro+micro structure)."""
    h, w = 512, 512
    yy, xx = np.mgrid[0:h, 0:w].astype(np.float32)
    rng = np.random.default_rng(1000 + seed)
    # Multi-scale macro illumination + wood/paper fiber waves + subtle fine grain
    macro = (
        128.0
        + 36.0 * np.sin(xx / 62.0 + seed) * np.cos(yy / 75.0 - seed * 0.5)
        + 24.0 * np.sin((xx * 0.7 + yy * 0.25) / 19.0 + seed * 1.3)
        + 14.0 * np.cos((yy - xx * 0.2) / 9.5 + seed * 2.1)
    )
    fine = rng.normal(0.0, 4.0, (h, w)).astype(np.float32)
    base = np.clip(macro + fine, 10, 245)
    rgb = np.stack(
        [
            np.clip(base * 1.04, 0, 255),
            np.clip(base * 0.99, 0, 255),
            np.clip(base * 0.91, 0, 255),
        ],
        axis=2,
    ).astype(np.uint8)
    path.parent.mkdir(parents=True, exist_ok=True)
    Image.fromarray(rgb, mode="RGB").save(path, format="JPEG", quality=92)
    return path


def write_valid_visual_fixture(
    target_dir: Path,
    *,
    fmt: str = "short",
    beats_count: int = 1,
    beat_dur: float | None = None,
) -> dict[str, Path]:
    """Write a complete valid scene_manifest.json + assets_registry.json + real assets into target_dir."""
    target_dir = Path(target_dir)
    assets_dir = target_dir / "assets"
    assets_dir.mkdir(parents=True, exist_ok=True)

    dur = beat_dur if beat_dur is not None else (5.0 if fmt == "long" else 2.5)
    transitions = [
        "z_axis_photo_dive",
        "fg_lens_occlusion_wipe",
        "continuous_world_pan",
        "color_wall_split_wipe",
    ]
    templates = [
        "hero_z_sandwich",
        "desk_archival_reveal",
        "split_versus_frame",
        "timeline_pan_beat",
        "artifact_closeup",
    ]

    tex_paper = make_tactile_texture_jpg(assets_dir / "tl_paper_fixture.jpg", seed=1)
    tex_grain = make_tactile_texture_jpg(assets_dir / "tl_film_grain_fixture.jpg", seed=2)

    entries: list[dict[str, Any]] = [
        ap_mod.build_registry_entry(
            asset_id="tex_paper",
            kind="texture",
            file_path=tex_paper,
            source="https://texturelabs.org/textures/paper-fixture/",
            license_str="TextureLabs Free Commercial",
            status="real",
            relative_to=target_dir,
        ),
        ap_mod.build_registry_entry(
            asset_id="tex_grain",
            kind="texture",
            file_path=tex_grain,
            source="https://texturelabs.org/textures/film-grain-fixture/",
            license_str="TextureLabs Free Commercial",
            status="real",
            relative_to=target_dir,
        ),
    ]

    beats: list[dict[str, Any]] = []
    # Ensure sufficient unique visual assets for any beat_count
    for i in range(beats_count):
        bg_p = make_tactile_texture_jpg(assets_dir / f"bg_{i:02d}.jpg", seed=10 + i)
        subj_p = make_organic_cutout_png(assets_dir / f"subj_{i:02d}_cutout.png", seed=20 + i, color=(65 + i * 7, 90, 130))
        fg_p = make_organic_cutout_png(assets_dir / f"fg_{i:02d}_cutout.png", seed=40 + i, color=(120, 85, 65))
        prop_p = make_organic_cutout_png(assets_dir / f"prop_{i:02d}_cutout.png", seed=60 + i, color=(150, 120, 50))

        bg_id = f"bg_{i:02d}"
        subj_id = f"subj_{i:02d}"
        fg_id = f"fg_{i:02d}"
        prop_id = f"prop_{i:02d}"

        for aid, kind, fp in [
            (bg_id, "photo", bg_p),
            (subj_id, "cutout", subj_p),
            (fg_id, "cutout", fg_p),
            (prop_id, "prop", prop_p),
        ]:
            entries.append(
                ap_mod.build_registry_entry(
                    asset_id=aid,
                    kind=kind,
                    file_path=fp,
                    source=f"https://commons.wikimedia.org/wiki/File:{aid}",
                    license_str="Public Domain",
                    status="real",
                    relative_to=target_dir,
                )
            )

        start = round(i * dur, 3)
        end = round((i + 1) * dur, 3)
        beat: dict[str, Any] = {
            "id": i,
            "name": f"Beat {i + 1}",
            "start": start,
            "end": end,
            "template": templates[i % len(templates)],
            "layers": [
                {"type": "background", "asset_id": bg_id, "speed": 0.3},
                {"type": "z_sandwich_text", "text": f"19{60 + i}", "y": 720, "color": "#F8FAFC"},
                {"type": "subject", "asset_id": subj_id, "speed": 1.0},
                {"type": "foreground_dof", "asset_id": fg_id, "speed": 1.5, "blur_px": 12},
                {"type": "texture", "asset_id": "tex_paper", "blend": "multiply", "opacity": 0.18},
                {"type": "grain", "asset_id": "tex_grain", "fps": 10, "opacity": 0.07},
            ],
            "prop": {"asset_id": prop_id, "fps": 8, "rot_amp_deg": 3.0, "bob_amp_px": 6},
        }
        if i > 0:
            beat["transition"] = transitions[(i - 1) % len(transitions)]
        beats.append(beat)

    reg_path = target_dir / "assets_registry.json"
    reg_path.write_text(json.dumps({"version": "13.0", "assets": entries}, indent=2) + "\n", encoding="utf-8")

    manifest_path = target_dir / "scene_manifest.json"
    manifest_path.write_text(
        json.dumps(
            {
                "version": "13.0",
                "format": fmt,
                "assets_registry": "assets_registry.json",
                "beats": beats,
            },
            indent=2,
        )
        + "\n",
        encoding="utf-8",
    )
    return {"manifest": manifest_path, "registry": reg_path, "assets_dir": assets_dir}
