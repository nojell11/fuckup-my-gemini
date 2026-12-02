#!/usr/bin/env python3
"""Comprehensive Negative & Positive Test Suite for Editorial Motion v13 Visual Enforcement.

Proves mechanically that:
  - PPT-like slide manifests, PIL noise textures, fallback-flagged assets, cutouts without alpha,
    bounding-box cutouts, severe halo cutouts, 17s beats, low unique asset density / template spam,
    out-of-range DOF/parallax/FPS, disallowed/repeated transitions, fillRect/UI-card scene code,
    and static rendered frames ALL FAIL `--visual-gate` (non-zero exit).
  - `fetch_texturelabs.py` and `cutout_pipeline.py` exit 42 and emit `BLOCKED.json` (zero silent fallback).
  - `editorial_engine.js` blocks flat primitives & invalid manifests at runtime.
  - `render/render.mjs` refuses missing/invalid manifests and refuses full render without matching `APPROVAL.json`.
  - `approval_gate.py` enforces state transitions and invalidates stale hashes after manifest edits.
  - A valid 6-layer manifest + real assets + dynamic motion PASSES with full numeric proof.
"""
from __future__ import annotations

import json
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

import numpy as np
from PIL import Image, ImageFilter

REPO_ROOT = Path(__file__).resolve().parent.parent
SCRIPTS_DIR = REPO_ROOT / "skills" / "editorial-motion" / "scripts"
ENGINE_JS = REPO_ROOT / "engine" / "editorial_engine.js"
RENDER_MJS = REPO_ROOT / "render" / "render.mjs"

if str(SCRIPTS_DIR) not in sys.path:
    sys.path.insert(0, str(SCRIPTS_DIR))

import approval_gate as ag_mod  # noqa: E402
import asset_pipeline as ap_mod  # noqa: E402
import fetch_texturelabs as ft_mod  # noqa: E402
import visual_gate as vg_mod  # noqa: E402
from _v13_test_fixture import (  # noqa: E402
    make_organic_cutout_png,
    make_tactile_texture_jpg,
    write_valid_visual_fixture,
)


def _write_clean_demo_and_ledger(td: Path, extra_js: str = "") -> tuple[Path, Path]:
    html_p = td / "04_demo.html"
    ledger_p = td / "ledger.md"
    html_p.write_text(
        "<script>const SCENES=[{id:0,dur:2.5,name:'01',narration:'The lunar lander carried 72 kilobytes.'}];"
        f"{extra_js}</script>",
        encoding="utf-8",
    )
    ledger_p.write_text(
        "## 04. Demo\n"
        "| Claim / Screen Text | Source | Status |\n"
        "| :--- | :--- | :--- |\n"
        "| 72 kilobytes lander memory | https://www.nasa.gov/apollo11 | verified |\n",
        encoding="utf-8",
    )
    return html_p, ledger_p


def _run_check_script(*args: str) -> subprocess.CompletedProcess[str]:
    return subprocess.run(
        [sys.executable, str(SCRIPTS_DIR / "check_script.py"), *args],
        capture_output=True,
        text=True,
        check=False,
    )


class TestVisualGateNegativeAndPositive(unittest.TestCase):
    def test_negative_ppt_slide_manifest_fails_visual_gate(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            tdp = Path(td)
            fx = write_valid_visual_fixture(tdp, fmt="short", beats_count=2)
            # Corrupt manifest into a flat PPT-style slide deck (missing core layers + hard cut)
            manifest = json.loads(fx["manifest"].read_text(encoding="utf-8"))
            manifest["beats"][0]["layers"] = [
                {"type": "background", "asset_id": "bg_00", "speed": 0.3},
            ]
            manifest["beats"][1]["transition"] = "T01_hardCut"
            fx["manifest"].write_text(json.dumps(manifest, indent=2), encoding="utf-8")

            html_p, ledger_p = _write_clean_demo_and_ledger(tdp)
            r = _run_check_script(str(html_p), str(ledger_p), "--visual-gate")
            self.assertNotEqual(r.returncode, 0, r.stdout)
            self.assertIn("missing required core layer", r.stdout)
            self.assertIn("not in allowed 4 Non-PPT transitions", r.stdout)

    def test_negative_pil_noise_textures_and_solid_fill_fail(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            tdp = Path(td)
            rng = np.random.default_rng(7)
            raw_noise = tdp / "pil_gray_noise.png"
            g = np.clip(rng.normal(128, 20, (512, 512)), 0, 255).astype(np.uint8)
            Image.fromarray(g, mode="L").save(raw_noise)

            blur_noise = tdp / "pil_blur_noise.png"
            Image.fromarray(g, mode="L").filter(ImageFilter.GaussianBlur(1.0)).save(blur_noise)

            solid = tdp / "flat_solid.png"
            Image.new("RGB", (512, 512), (240, 240, 240)).save(solid)

            self.assertFalse(ap_mod.analyze_texture(raw_noise)["passed"])
            self.assertFalse(ap_mod.analyze_texture(blur_noise)["passed"])
            self.assertFalse(ap_mod.analyze_texture(solid)["passed"])

            # Wire PIL noise into manifest + registry and confirm --visual-gate FAILS
            fx = write_valid_visual_fixture(tdp / "proj", fmt="short", beats_count=2)
            reg = json.loads(fx["registry"].read_text(encoding="utf-8"))
            for item in reg["assets"]:
                if item["id"] == "tex_paper":
                    dst = (tdp / "proj" / "assets" / "pil_noise.png")
                    Image.fromarray(g, mode="L").save(dst)
                    item["path"] = "assets/pil_noise.png"
                    item["sha256"] = ap_mod.sha256_file(dst)
            fx["registry"].write_text(json.dumps(reg, indent=2), encoding="utf-8")

            html_p, ledger_p = _write_clean_demo_and_ledger(tdp / "proj")
            r = _run_check_script(str(html_p), str(ledger_p), "--visual-gate")
            self.assertNotEqual(r.returncode, 0, r.stdout)
            self.assertIn("texture QA failed", r.stdout)

    def test_negative_fallback_texture_status_blocks_visual_gate(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            tdp = Path(td)
            fx = write_valid_visual_fixture(tdp, fmt="short", beats_count=2)
            reg = json.loads(fx["registry"].read_text(encoding="utf-8"))
            for item in reg["assets"]:
                if item["id"] == "tex_paper":
                    item["status"] = "fallback"
            fx["registry"].write_text(json.dumps(reg, indent=2), encoding="utf-8")

            html_p, ledger_p = _write_clean_demo_and_ledger(tdp)
            r = _run_check_script(str(html_p), str(ledger_p), "--visual-gate")
            self.assertNotEqual(r.returncode, 0, r.stdout)
            self.assertIn("status='fallback'", r.stdout)

    def test_negative_cutout_no_alpha_bbox_and_halo_fail(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            tdp = Path(td)
            # 1. Opaque RGB PNG (no alpha channel)
            no_alpha = tdp / "opaque_rgb.png"
            Image.new("RGB", (256, 256), (90, 120, 150)).save(no_alpha)
            r_no_alpha = ap_mod.analyze_cutout(no_alpha)
            self.assertFalse(r_no_alpha["passed"])

            # 2. Rectangular bounding-box cutout (transparent margin around solid rectangle)
            bbox_arr = np.zeros((256, 256, 4), dtype=np.uint8)
            bbox_arr[32:224, 32:224, :3] = (80, 110, 140)
            bbox_arr[32:224, 32:224, 3] = 255
            bbox_p = tdp / "bbox_rect.png"
            Image.fromarray(bbox_arr, mode="RGBA").save(bbox_p)
            r_bbox = ap_mod.analyze_cutout(bbox_p)
            self.assertFalse(r_bbox["passed"])
            self.assertIn("bounding-box", " ".join(r_bbox["errors"]))

            # 3. Severe white halo around dark circle
            yy, xx = np.mgrid[0:256, 0:256]
            dist = np.hypot(xx - 128, yy - 128)
            halo_arr = np.zeros((256, 256, 4), dtype=np.uint8)
            halo_arr[dist <= 75, :3] = (35, 40, 50)
            halo_arr[(dist > 72) & (dist <= 78), :3] = (252, 252, 252)
            halo_arr[dist <= 78, 3] = 255
            halo_p = tdp / "white_halo.png"
            Image.fromarray(halo_arr, mode="RGBA").save(halo_p)
            r_halo = ap_mod.analyze_cutout(halo_p)
            self.assertFalse(r_halo["passed"])
            self.assertIn("white edge halo", " ".join(r_halo["errors"]))

            # Wire no-alpha cutout into manifest and confirm --visual-gate FAILS
            fx = write_valid_visual_fixture(tdp / "proj", fmt="short", beats_count=2)
            reg = json.loads(fx["registry"].read_text(encoding="utf-8"))
            for item in reg["assets"]:
                if item["id"] == "subj_00":
                    dst = tdp / "proj" / "assets" / "bad_no_alpha.png"
                    Image.new("RGB", (256, 256), (90, 120, 150)).save(dst)
                    item["path"] = "assets/bad_no_alpha.png"
                    item["sha256"] = ap_mod.sha256_file(dst)
            fx["registry"].write_text(json.dumps(reg, indent=2), encoding="utf-8")

            html_p, ledger_p = _write_clean_demo_and_ledger(tdp / "proj")
            r = _run_check_script(str(html_p), str(ledger_p), "--visual-gate")
            self.assertNotEqual(r.returncode, 0, r.stdout)
            self.assertIn("no alpha channel", r.stdout)

    def test_negative_17s_beat_duration_fails_for_short_and_long(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            tdp = Path(td)
            for fmt in ("short", "long"):
                proj = tdp / fmt
                fx = write_valid_visual_fixture(proj, fmt=fmt, beats_count=2)
                manifest = json.loads(fx["manifest"].read_text(encoding="utf-8"))
                manifest["beats"][0]["start"] = 0.0
                manifest["beats"][0]["end"] = 17.0
                manifest["beats"][1]["start"] = 17.0
                manifest["beats"][1]["end"] = 22.0 if fmt == "long" else 19.5
                fx["manifest"].write_text(json.dumps(manifest, indent=2), encoding="utf-8")

                html_p, ledger_p = _write_clean_demo_and_ledger(proj)
                r = _run_check_script(str(html_p), str(ledger_p), "--visual-gate")
                self.assertNotEqual(r.returncode, 0, r.stdout)
                self.assertIn("17.00s outside", r.stdout)

    def test_negative_low_assets_and_template_reuse_and_param_bounds(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            tdp = Path(td)
            fx = write_valid_visual_fixture(tdp, fmt="short", beats_count=6)
            manifest = json.loads(fx["manifest"].read_text(encoding="utf-8"))
            # Force all 6 beats to reuse same template + same assets + out-of-range DOF/speed/FPS + repeated transition
            for idx, b in enumerate(manifest["beats"]):
                b["template"] = "same_ppt_template"
                for layer in b["layers"]:
                    if layer["type"] == "background":
                        layer["asset_id"] = "bg_00"
                        layer["speed"] = 0.85  # outside 0.2-0.4
                    elif layer["type"] == "subject":
                        layer["asset_id"] = "subj_00"
                    elif layer["type"] == "foreground_dof":
                        layer["asset_id"] = "fg_00"
                        layer["speed"] = 1.0  # outside 1.3-1.8
                        layer["blur_px"] = 4  # outside 8-18
                    elif layer["type"] == "grain":
                        layer["fps"] = 3  # outside 8-12
                b["prop"] = {"asset_id": "prop_00", "fps": 2}  # outside 6-12
                if idx > 0:
                    b["transition"] = "continuous_world_pan"  # consecutive repeat!
            fx["manifest"].write_text(json.dumps(manifest, indent=2), encoding="utf-8")

            res = vg_mod.run_visual_gate(manifest_path=fx["manifest"])
            self.assertFalse(res["passed"])
            joined = "\n".join(res["errors"])
            self.assertIn("background.speed=0.85", joined)
            self.assertIn("foreground_dof.speed=1.0", joined)
            self.assertIn("foreground_dof.blur_px=4.0", joined)
            self.assertIn("grain.fps=3.0", joined)
            self.assertIn("prop.fps=2.0", joined)
            self.assertIn("repeats consecutively", joined)
            self.assertIn("Template reuse", joined)

    def test_negative_scene_code_lint_catches_fillrect_ui_card_and_boxy_photo(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            tdp = Path(td)
            fx = write_valid_visual_fixture(tdp, fmt="short", beats_count=2)
            bad_js = (
                "function renderScene(ctx, id) {"
                "  ctx.fillRect(0, 0, 400, 200);"
                "  drawUiCard(ctx, 10, 10);"
                "  EM.drawRectCover(ctx, img, 0, 0, 300, 300);"
                "  ctx.filter = 'blur(8px)';"
                "  ctx.drawImage(img, 0, 0, 300, 300);"
                "}"
            )
            html_p, ledger_p = _write_clean_demo_and_ledger(tdp, extra_js=bad_js)
            r = _run_check_script(str(html_p), str(ledger_p), "--visual-gate")
            self.assertNotEqual(r.returncode, 0, r.stdout)
            self.assertIn("flat_fillRect", r.stdout)
            self.assertIn("ui_card_or_button", r.stdout)
            self.assertIn("boxy_drawRectCover", r.stdout)
            self.assertIn("per_frame_ctx_filter", r.stdout)
            self.assertIn("raw_boxy_photo_drawImage", r.stdout)

    def test_negative_static_frames_fail_motion_energy_and_dynamic_frames_pass(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            tdp = Path(td)
            fx = write_valid_visual_fixture(tdp, fmt="short", beats_count=2)

            # Static frames -> FAIL
            static_dir = tdp / "static_frames"
            static_dir.mkdir()
            img = make_tactile_texture_jpg(tdp / "base.jpg", seed=5)
            for i in range(4):
                Image.open(img).save(static_dir / f"beat_0_{i:02d}.png")
            r_static = vg_mod.run_visual_gate(manifest_path=fx["manifest"], preview_dir=static_dir)
            self.assertFalse(r_static["passed"])
            self.assertIn("Static scene detected", "\n".join(r_static["errors"]))

            # Dynamic moving frames -> PASS
            dyn_dir = tdp / "dyn_frames"
            dyn_dir.mkdir()
            base_arr = np.asarray(Image.open(img).convert("RGB"), dtype=np.uint8)
            for i in range(4):
                shifted = np.roll(base_arr, shift=i * 24, axis=1)
                Image.fromarray(shifted, mode="RGB").save(dyn_dir / f"beat_0_{i:02d}.png")
            r_dyn = vg_mod.run_visual_gate(manifest_path=fx["manifest"], preview_dir=dyn_dir)
            self.assertTrue(r_dyn["passed"], r_dyn["errors"])
            self.assertGreater(r_dyn["metrics"]["motion_energy"]["min_mean_mad"], 1.2)

    def test_fail_closed_blocked_json_for_texturelabs_and_cutout_pipeline(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            tdp = Path(td)
            # 1. TextureLabs captcha detection + BLOCKED.json writer
            reason = ft_mod.detect_block_reason(202, "SG-Captcha: challenge", "<html>sgcaptcha</html>", None)
            self.assertIsNotNone(reason)
            blocked_tex = tdp / "tex_out" / "BLOCKED.json"
            ft_mod.write_blocked_report(
                str(blocked_tex),
                query="paper",
                url="https://texturelabs.org/?s=paper",
                http_status=202,
                reason=reason,
                out_dir=str(tdp / "tex_out"),
            )
            payload = json.loads(blocked_tex.read_text(encoding="utf-8"))
            self.assertEqual(payload["exit_code"], 42)
            self.assertTrue(payload["silent_fallback_prohibited"])
            self.assertGreaterEqual(len(payload["options"]), 3)

            # 2. cutout_pipeline.py exits 42 + writes BLOCKED.json when rembg is absent (or input empty)
            in_dir = tdp / "raw_photos"
            in_dir.mkdir()
            make_tactile_texture_jpg(in_dir / "photo1.jpg", seed=3)
            out_cut = tdp / "cutouts_out"
            proc = subprocess.run(
                [
                    sys.executable,
                    str(SCRIPTS_DIR / "cutout_pipeline.py"),
                    "--input", str(in_dir),
                    "--out", str(out_cut),
                ],
                capture_output=True,
                text=True,
                check=False,
            )
            self.assertEqual(proc.returncode, 42, proc.stderr)
            self.assertTrue((out_cut / "BLOCKED.json").exists())
            c_blocked = json.loads((out_cut / "BLOCKED.json").read_text(encoding="utf-8"))
            self.assertEqual(c_blocked["exit_code"], 42)
            self.assertEqual(list(out_cut.glob("*_cutout.png")), [])

    def test_engine_js_runtime_guards_and_manifest_rejection(self) -> None:
        node_script = r"""
const fs = require('node:fs');
const vm = require('node:vm');
const code = fs.readFileSync(process.argv[1], 'utf8');
const ctxObj = { console, Math, Number, String, Array, Object, Map, Set, WeakMap, Symbol, Promise, Error, Date, RegExp, parseFloat, parseInt, isFinite };
ctxObj.window = ctxObj;
ctxObj.globalThis = ctxObj;
vm.runInNewContext(code, ctxObj);
const EM = ctxObj.EM;
if (!EM) throw new Error('EM not exported');
if (EM.drawRectCover !== undefined) throw new Error('drawRectCover must be removed from EM');

// Guarded scene context must throw on fillRect, strokeRect, roundRect
const rawCtx = { fillRect() {}, strokeRect() {}, roundRect() {}, save() {}, restore() {} };
const guarded = EM.createGuardedSceneContext(rawCtx);
for (const fn of ['fillRect', 'strokeRect', 'roundRect']) {
  let threw = false;
  try { guarded[fn](0, 0, 10, 10); } catch (e) { threw = /blocked/.test(e.message); }
  if (!threw) throw new Error('Expected guarded ctx.' + fn + ' to throw');
}

// Incomplete manifest rejected
const badRes = EM.validateSceneManifest({ format: 'short', beats: [{ id: 0, start: 0, end: 17, layers: [{ type: 'background', speed: 0.9 }] }] });
if (badRes.valid) throw new Error('Expected invalid manifest to fail');

// Fallback texture rejected
const fbRes = EM.validateSceneManifest({
  format: 'short',
  assets: [{ id: 't1', status: 'fallback' }],
  beats: [{
    id: 0, start: 0, end: 2.5,
    layers: [
      { type: 'background', asset_id: 'b1', speed: 0.3 },
      { type: 'subject', asset_id: 's1', speed: 1.0 },
      { type: 'foreground_dof', asset_id: 'f1', speed: 1.5, blur_px: 12 },
      { type: 'z_sandwich_text', text: '1969' },
      { type: 'texture', asset_id: 't1' },
      { type: 'grain', asset_id: 'g1', fps: 10 }
    ]
  }]
});
if (fbRes.valid || !fbRes.errors.some(e => e.includes('fallback'))) throw new Error('Expected fallback texture rejection');

// Non-PPT transition enforcement
let transThrew = false;
try { EM.compositeNonPptTransition(rawCtx, {}, {}, 'T01_hardCut', 0.5, 1.0); } catch (e) { transThrew = true; }
if (!transThrew) throw new Error('Expected compositeNonPptTransition to reject T01_hardCut');

// DOF blur & grain/puppet FPS bounds enforcement
let dofThrew = false;
try { EM.drawForegroundDofLayer(rawCtx, { naturalWidth: 100, naturalHeight: 100 }, {}, 1.5, 4, 0.5, 2.5); } catch (e) { dofThrew = true; }
if (!dofThrew) throw new Error('Expected drawForegroundDofLayer to reject blurPx=4');

let grainThrew = false;
try { EM.drawGrainBoil(rawCtx, { naturalWidth: 100, naturalHeight: 100 }, 1.0, 4); } catch (e) { grainThrew = true; }
if (!grainThrew) throw new Error('Expected drawGrainBoil to reject fps=4');

let puppetThrew = false;
try { EM.drawCutoutPuppet(rawCtx, [], 1.0, 3); } catch (e) { puppetThrew = true; }
if (!puppetThrew) throw new Error('Expected drawCutoutPuppet to reject fps=3');

console.log('ENGINE_V13_GUARDS_OK');
"""
        proc = subprocess.run(["node", "-e", node_script, str(ENGINE_JS)], capture_output=True, text=True, check=False)
        self.assertEqual(proc.returncode, 0, f"stderr:\n{proc.stderr}\nstdout:\n{proc.stdout}")
        self.assertIn("ENGINE_V13_GUARDS_OK", proc.stdout)

    def test_render_mjs_blocks_missing_manifest_and_missing_or_stale_approval(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            tdp = Path(td)
            demo_html = tdp / "demo.html"
            demo_html.write_text("<html><body></body></html>", encoding="utf-8")

            # 1. Missing scene_manifest.json -> BLOCKED
            r_noman = subprocess.run(
                ["node", str(RENDER_MJS), "--demo", str(demo_html), "--stills"],
                capture_output=True,
                text=True,
                check=False,
            )
            self.assertNotEqual(r_noman.returncode, 0)
            self.assertIn("MANIFEST CONTRACT BLOCKED", r_noman.stderr)

            # 2. Valid manifest but missing APPROVAL.json -> full render BLOCKED
            fx = write_valid_visual_fixture(tdp, fmt="short", beats_count=2)
            r_noapp = subprocess.run(
                ["node", str(RENDER_MJS), "--demo", str(demo_html), "--manifest", str(fx["manifest"])],
                capture_output=True,
                text=True,
                check=False,
            )
            self.assertNotEqual(r_noapp.returncode, 0)
            self.assertIn("APPROVAL GATE BLOCKED", r_noapp.stderr)

            # 3. Stale APPROVAL.json (manifest edited after signing) -> full render BLOCKED
            ap_file = tdp / "APPROVAL.json"
            ap_file.write_text(
                json.dumps({
                    "status": "APPROVED",
                    "approver": "owner",
                    "manifest_sha256": "0" * 64,
                }),
                encoding="utf-8",
            )
            r_stale = subprocess.run(
                ["node", str(RENDER_MJS), "--demo", str(demo_html), "--manifest", str(fx["manifest"])],
                capture_output=True,
                text=True,
                check=False,
            )
            self.assertNotEqual(r_stale.returncode, 0)
            self.assertIn("Manifest hash mismatch", r_stale.stderr)

    def test_approval_gate_state_machine_and_positive_control_pass_with_numbers(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            tdp = Path(td)
            fx = write_valid_visual_fixture(tdp, fmt="short", beats_count=5)
            html_p, ledger_p = _write_clean_demo_and_ledger(tdp)

            # 1. Generate Dark+Light cutout QA sheet
            reg_res = ap_mod.validate_registry(fx["registry"], verify_files=True)
            self.assertTrue(reg_res["passed"], reg_res["errors"])
            qa_items = [
                (aid, ap_mod.resolve_asset_disk_path(entry, tdp), reg_res["cutout_reports"][aid])
                for aid, entry in reg_res["assets_by_id"].items()
                if entry["kind"] in ("cutout", "prop")
            ]
            qa_sheet = ap_mod.render_cutout_qa_sheet(qa_items, tdp / "cutout_qa_sheet.png")
            self.assertTrue(qa_sheet.exists())

            # 2. Generate stills + stitched contact sheet
            stills_dir = tdp / "stills"
            stills_dir.mkdir()
            for i in range(5):
                make_tactile_texture_jpg(stills_dir / f"still_{i:02d}.png", seed=100 + i)
            cs_path = ag_mod.build_contact_sheet(stills_dir, tdp / "contact_sheet.png", manifest_path=fx["manifest"])
            self.assertTrue(cs_path.exists())

            # 3. Generate moving preview frames for motion energy check
            prev_dir = tdp / "preview_clips"
            prev_dir.mkdir()
            base_arr = np.asarray(Image.open(stills_dir / "still_00.png").convert("RGB"), dtype=np.uint8)
            for i in range(4):
                Image.fromarray(np.roll(base_arr, shift=i * 22, axis=1), mode="RGB").save(prev_dir / f"beat_0_{i:02d}.png")

            # 4. Positive control: check_script.py --final passes with numeric proof
            r_ok = _run_check_script(
                str(html_p),
                str(ledger_p),
                "--preview-dir", str(prev_dir),
                "--final",
            )
            self.assertEqual(r_ok.returncode, 0, f"stdout:\n{r_ok.stdout}\nstderr:\n{r_ok.stderr}")
            self.assertIn("VISUAL GATE: PASS", r_ok.stdout)
            self.assertIn("6-layer complete beats=5/5", r_ok.stdout)
            self.assertIn("unique_visual_assets=", r_ok.stdout)

            # 5. State machine: prepare-package -> AWAITING_HUMAN_APPROVAL -> approve -> APPROVED -> mutate -> STALE
            pkg = ag_mod.prepare_package(tdp, html_path=html_p)
            self.assertEqual(pkg["state"], "AWAITING_HUMAN_APPROVAL")
            self.assertTrue(pkg["package_ready"])

            app = ag_mod.approve_project(tdp, approver="owner", note="Short visuals approved", html_path=html_p)
            self.assertEqual(app["status"], "APPROVED")
            st_ok = ag_mod.evaluate_state(tdp)
            self.assertEqual(st_ok["state"], "APPROVED")
            self.assertTrue(st_ok["can_full_render"])

            # Mutate manifest after approval -> MUST flip to STALE_REAPPROVAL_REQUIRED
            manifest = json.loads(fx["manifest"].read_text(encoding="utf-8"))
            manifest["beats"][0]["name"] = "Beat 1 Edited After Approval"
            fx["manifest"].write_text(json.dumps(manifest, indent=2), encoding="utf-8")
            st_stale = ag_mod.evaluate_state(tdp)
            self.assertEqual(st_stale["state"], "STALE_REAPPROVAL_REQUIRED")
            self.assertFalse(st_stale["can_full_render"])


if __name__ == "__main__":
    unittest.main()
