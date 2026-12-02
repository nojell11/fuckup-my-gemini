#!/usr/bin/env python3
"""Integration tests for Fase 4: check_script.py --channel-root/--account + unified ledger + post-render record-video."""

from __future__ import annotations

import json
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parent.parent
SCRIPTS_DIR = REPO_ROOT / "skills" / "editorial-motion" / "scripts"
if str(SCRIPTS_DIR) not in sys.path:
    sys.path.insert(0, str(SCRIPTS_DIR))

import align_tts  # noqa: E402
import channel_manager as cm  # noqa: E402
import check_script as cs  # noqa: E402
from _v13_test_fixture import write_valid_visual_fixture  # noqa: E402


class TestChannelGateIntegration(unittest.TestCase):
    def _run_check(self, *args: str) -> subprocess.CompletedProcess[str]:
        return subprocess.run(
            [sys.executable, str(SCRIPTS_DIR / "check_script.py"), *args],
            capture_output=True,
            text=True,
            check=False,
        )

    def _run_cm(self, *args: str) -> subprocess.CompletedProcess[str]:
        return subprocess.run(
            [sys.executable, str(SCRIPTS_DIR / "channel_manager.py"), *args],
            capture_output=True,
            text=True,
            check=False,
        )

    def _run_align(self, *args: str) -> subprocess.CompletedProcess[str]:
        return subprocess.run(
            [sys.executable, str(SCRIPTS_DIR / "align_tts.py"), *args],
            capture_output=True,
            text=True,
            check=False,
        )

    def _write_clean_script_and_ledger(self, td: Path, stem: str = "02_apollo_clip") -> tuple[Path, Path]:
        write_valid_visual_fixture(td)
        script_path = td / f"{stem}.script.json"
        ledger_md = td / "ledger.md"
        script_path.write_text(
            json.dumps({
                "video_id": stem,
                "title": "Apollo 11 AGC",
                "lang": "en",
                "scenes": [
                    {
                        "id": 0,
                        "dur": 3.4,
                        "name": "01 Hook",
                        "narration": "The lunar lander carried 72 kilobytes of memory.",
                        "narration_spoken": "The lunar lander carried seventy-two kilobytes of memory.",
                        "on_screen": ["72 KB"],
                    }
                ],
            }),
            encoding="utf-8",
        )
        ledger_md.write_text(
            "## 02. Apollo\n"
            "| Claim / Screen Text | Source | Status |\n"
            "| :--- | :--- | :--- |\n"
            "| 72 kilobytes / 72 KB lunar lander memory | https://www.nasa.gov/apollo11 | verified |\n",
            encoding="utf-8",
        )
        return script_path, ledger_md

    def test_check_script_uses_channel_root_and_unified_short_long_ledger(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            td_path = Path(td)
            root = td_path / "Channel"

            # Create Long account + linked Short companion
            cm.create_channel(
                root,
                platform="youtube-long",
                name="Orbital Brief",
                niche="science-space",
                sub_niche="space-missions",
                tone="calm-authoritative",
                voice_id="am_michael",
                structures=["technical-failure-recovery", "cosmic-artifact-journey", "mechanism-dissection"],
            )
            cm.link_channel(
                root,
                parent_account_id="orbital-brief",
                target_platform="youtube-short",
                structures=["technical-failure-recovery", "mechanism-dissection"],
                duration_range_s="20-40",
                source_mode="clip_from_long",
            )

            # Record a rendered Long video using timing.json auto-duration
            timing_long = td_path / "long_timing.json"
            timing_long.write_text(json.dumps({"total_dur": 312.4, "scenes": [{"id": 0, "dur": 312.4}]}), encoding="utf-8")
            p_rec = self._run_cm(
                "--channel-root", str(root), "record-video",
                "--account", "orbital-brief",
                "--video-id", "001-apollo-long",
                "--topic", "Apollo 11 Full Mission Code",
                "--unique-angle", "Deep walkthrough of AGC priority scheduler.",
                "--hook-type", "stark_number",
                "--structure", "technical-failure-recovery",
                "--palette", "blueprint-navy-cyan",
                "--font-set", "set-b-slab-mono",
                "--k-codes", "K16,K14,K15,K10",
                "--t-codes", "T37,T25,T05",
                "--timing", str(timing_long),
                "--format", "long",
            )
            self.assertEqual(p_rec.returncode, 0, p_rec.stderr)
            rec_out = json.loads(p_rec.stdout)
            self.assertEqual(rec_out["entry"]["duration_s"], 312.4)
            self.assertEqual(rec_out["entry"]["format"], "long")

            script_path, ledger_md = self._write_clean_script_and_ledger(td_path, "02_short_clip")

            # Short #1 repeating immediately preceding Long's hook_type + palette -> MUST FAIL under --strict
            meta_repeat = td_path / "meta_repeat.json"
            meta_repeat.write_text(
                json.dumps({
                    "video_id": "002-apollo-short",
                    "format": "short",
                    "derived_from": "001-apollo-long",
                    "unique_angle": "Isolate the 72 KB ROM ceiling in 30 seconds.",
                    "hook_type": "stark_number",
                    "structure": "mechanism-dissection",
                    "palette": "blueprint-navy-cyan",
                    "font_set": "set-a-grotesque-serif",
                    "k_codes": ["K01", "K02", "K05"],
                    "t_codes": ["T01", "T11"],
                }),
                encoding="utf-8",
            )
            res_fail = self._run_check(
                str(script_path), str(ledger_md),
                "--channel-root", str(root),
                "--account", "orbital-brief",
                "--video-meta", str(meta_repeat),
                "--strict",
            )
            self.assertNotEqual(res_fail.returncode, 0, res_fail.stdout)
            self.assertIn("hook_type", res_fail.stdout)
            self.assertIn("palette", res_fail.stdout)

            # Short #2 with distinct hook_type, palette, structure, font_set, K/T -> MUST PASS under --strict
            meta_ok = td_path / "meta_ok.json"
            meta_ok.write_text(
                json.dumps({
                    "video_id": "002-apollo-short",
                    "format": "short",
                    "derived_from": "001-apollo-long",
                    "unique_angle": "Isolate the 72 KB ROM ceiling in 30 seconds.",
                    "hook_type": "physical_object",
                    "structure": "mechanism-dissection",
                    "palette": "archival-cream-crimson",
                    "font_set": "set-a-grotesque-serif",
                    "k_codes": ["K01", "K02", "K05"],
                    "t_codes": ["T01", "T11"],
                }),
                encoding="utf-8",
            )
            res_ok = self._run_check(
                str(script_path), str(ledger_md),
                "--channel-root", str(root),
                "--account", "orbital-brief",
                "--video-meta", str(meta_ok),
                "--strict",
            )
            self.assertEqual(res_ok.returncode, 0, f"stdout:\n{res_ok.stdout}\nstderr:\n{res_ok.stderr}")

    def test_check_script_rejects_duplicate_voice_profile_across_registry(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            td_path = Path(td)
            root = td_path / "Channel"

            cm.create_channel(
                root,
                platform="youtube-long",
                name="Account One",
                niche="science-space",
                sub_niche="space-missions",
                tone="calm-authoritative",
                voice_id="am_michael",
                structures=["mechanism-dissection"],
            )
            # Create second distinct account in a DIFFERENT platform folder, then tamper its voice_profile to collide
            cm.create_channel(
                root,
                platform="tiktok",
                name="Account Two",
                niche="business-brands",
                sub_niche="brand-rivalries",
                tone="dry-wit",
                voice_id="af_heart",
                structures=["business-versus-timeline"],
            )
            b2_path = root / "Tiktok" / "account-two" / "channel_bible.json"
            b2 = json.loads(b2_path.read_text(encoding="utf-8"))
            b2["voice_profile"]["voice_id"] = "am_michael"
            b2_path.write_text(json.dumps(b2, indent=2), encoding="utf-8")

            script_path, ledger_md = self._write_clean_script_and_ledger(td_path, "02_apollo_dup")
            meta_ok = td_path / "meta.json"
            meta_ok.write_text(
                json.dumps({
                    "video_id": "001-apollo",
                    "unique_angle": "Distinct angle.",
                    "hook_type": "physical_object",
                    "structure": "mechanism-dissection",
                    "palette": "archival-cream-crimson",
                    "font_set": "set-a-grotesque-serif",
                    "k_codes": ["K01", "K02"],
                    "t_codes": ["T01", "T11"],
                }),
                encoding="utf-8",
            )

            res = self._run_check(
                str(script_path), str(ledger_md),
                "--channel-root", str(root),
                "--account", "account-one",
                "--video-meta", str(meta_ok),
                "--strict",
            )
            self.assertNotEqual(res.returncode, 0, res.stdout)
            self.assertIn("share an identical voice_profile", res.stdout)

    def test_check_timing_pacing_expected_wps_tolerance(self) -> None:
        scenes_fast = [{"id": 0, "dur": 3.74, "narration": "word " * 10, "narration_spoken": "word " * 10}]
        timing_fast = {
            "scenes": [
                {"id": 0, "spoken_word_count": 10, "clip_dur": round(10 / 2.95, 4), "breath_pause": 0.35, "dur": 3.74}
            ]
        }
        warns_ok, lines_ok = cs.check_timing_pacing(scenes_fast, timing_fast, lang="en", expected_wps=3.0)
        self.assertEqual(warns_ok, [], f"2.95 w/s should pass expected_wps=3.0 +/-10%: {warns_ok}")
        self.assertTrue(any("expected_wps=3.00" in ln for ln in lines_ok), lines_ok)

        scenes_slow = [{"id": 0, "dur": 4.35, "narration": "word " * 10, "narration_spoken": "word " * 10}]
        timing_slow = {
            "scenes": [
                {"id": 0, "spoken_word_count": 10, "clip_dur": 4.0, "breath_pause": 0.35, "dur": 4.35}
            ]
        }
        warns_slow, _ = cs.check_timing_pacing(scenes_slow, timing_slow, lang="en", expected_wps=3.0)
        self.assertEqual(len(warns_slow), 1, warns_slow)
        self.assertIn("2.70-3.30", warns_slow[0])
        self.assertIn("expected_wps=3.00", warns_slow[0])

    def test_check_timing_pacing_fallback_global_when_expected_wps_none(self) -> None:
        scenes_en_ok = [{"id": 0, "dur": 4.35, "narration": "word " * 10, "narration_spoken": "word " * 10}]
        timing_en_ok = {
            "scenes": [{"id": 0, "spoken_word_count": 10, "clip_dur": 4.0, "breath_pause": 0.35, "dur": 4.35}]
        }
        w_en_ok, _ = cs.check_timing_pacing(scenes_en_ok, timing_en_ok, lang="en", expected_wps=None)
        self.assertEqual(w_en_ok, [])

        scenes_en_fast = [{"id": 0, "dur": 3.74, "narration": "word " * 10, "narration_spoken": "word " * 10}]
        timing_en_fast = {
            "scenes": [{"id": 0, "spoken_word_count": 10, "clip_dur": round(10 / 2.95, 4), "breath_pause": 0.35, "dur": 3.74}]
        }
        w_en_fast, _ = cs.check_timing_pacing(scenes_en_fast, timing_en_fast, lang="en", expected_wps=None)
        self.assertEqual(len(w_en_fast), 1, w_en_fast)
        self.assertIn("2.1-2.8", w_en_fast[0])

        scenes_id_ok = [{"id": 0, "dur": 4.56, "narration": "kata " * 8, "narration_spoken": "kata " * 8}]
        timing_id_ok = {
            "scenes": [{"id": 0, "spoken_word_count": 8, "clip_dur": round(8 / 1.90, 4), "breath_pause": 0.35, "dur": 4.56}]
        }
        w_id_ok, _ = cs.check_timing_pacing(scenes_id_ok, timing_id_ok, lang="id", expected_wps=None)
        self.assertEqual(w_id_ok, [])

        scenes_id_fast = [{"id": 0, "dur": 4.05, "narration": "kata " * 10, "narration_spoken": "kata " * 10}]
        timing_id_fast = {
            "scenes": [{"id": 0, "spoken_word_count": 10, "clip_dur": round(10 / 2.70, 4), "breath_pause": 0.35, "dur": 4.05}]
        }
        w_id_fast, _ = cs.check_timing_pacing(scenes_id_fast, timing_id_fast, lang="id", expected_wps=None)
        self.assertEqual(len(w_id_fast), 1, w_id_fast)
        self.assertIn("1.8-2.6", w_id_fast[0])

    def test_check_script_cli_reads_expected_wps_from_channel_root_account(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            td_path = Path(td)
            root = td_path / "Channel"
            cm.create_channel(
                root,
                platform="youtube-long",
                name="Fast Brief",
                niche="science-space",
                sub_niche="space-missions",
                tone="calm-authoritative",
                voice_id="am_puck",
                expected_wps=3.0,
                structures=["mechanism-dissection"],
            )
            script_path, ledger_md = self._write_clean_script_and_ledger(td_path, "02_apollo_fast")
            meta_ok = td_path / "meta.json"
            meta_ok.write_text(
                json.dumps({
                    "video_id": "001-apollo-fast",
                    "unique_angle": "Fast narrator pacing check.",
                    "hook_type": "physical_object",
                    "structure": "mechanism-dissection",
                    "palette": "archival-cream-crimson",
                    "font_set": "set-a-grotesque-serif",
                    "k_codes": ["K01", "K02"],
                    "t_codes": ["T01", "T11"],
                }),
                encoding="utf-8",
            )

            # 8 spoken words / 2.712s = 2.95 w/s -> passes expected_wps=3.0 (+/-10%: 2.70-3.30)
            timing_fast = td_path / "timing_fast.json"
            timing_fast.write_text(
                json.dumps({
                    "scenes": [
                        {"id": 0, "spoken_word_count": 8, "clip_dur": 2.712, "breath_pause": 0.35, "dur": 3.062}
                    ]
                }),
                encoding="utf-8",
            )
            res_pass = self._run_check(
                str(script_path), str(ledger_md),
                "--channel-root", str(root),
                "--account", "fast-brief",
                "--timing", str(timing_fast),
                "--video-meta", str(meta_ok),
                "--strict",
            )
            self.assertEqual(res_pass.returncode, 0, f"stdout:\n{res_pass.stdout}\nstderr:\n{res_pass.stderr}")
            self.assertIn("expected_wps=3.00", res_pass.stdout)

            # 8 spoken words / 3.20s = 2.50 w/s -> fails expected_wps=3.0 (< 2.70) despite global 2.1-2.8
            timing_slow = td_path / "timing_slow.json"
            timing_slow.write_text(
                json.dumps({
                    "scenes": [
                        {"id": 0, "spoken_word_count": 8, "clip_dur": 3.20, "breath_pause": 0.35, "dur": 3.55}
                    ]
                }),
                encoding="utf-8",
            )
            res_fail = self._run_check(
                str(script_path), str(ledger_md),
                "--channel-root", str(root),
                "--account", "fast-brief",
                "--timing", str(timing_slow),
                "--video-meta", str(meta_ok),
                "--strict",
            )
            self.assertNotEqual(res_fail.returncode, 0, res_fail.stdout)
            self.assertIn("2.70-3.30", res_fail.stdout)
            self.assertIn("expected_wps=3.00", res_fail.stdout)

            # Secondary fallback: timing.json expected_wps when no bible is passed
            timing_fallback = td_path / "timing_fallback.json"
            timing_fallback.write_text(
                json.dumps({
                    "expected_wps": 3.0,
                    "scenes": [
                        {"id": 0, "spoken_word_count": 8, "clip_dur": 2.712, "breath_pause": 0.35, "dur": 3.062}
                    ],
                }),
                encoding="utf-8",
            )
            res_fb = self._run_check(
                str(script_path), str(ledger_md),
                "--timing", str(timing_fallback),
                "--strict",
            )
            self.assertEqual(res_fb.returncode, 0, f"stdout:\n{res_fb.stdout}\nstderr:\n{res_fb.stderr}")
            self.assertIn("expected_wps=3.00", res_fb.stdout)

    def test_align_tts_stage3_expected_wps_pacing_and_fallback(self) -> None:
        sc_fast = {
            "id": 0,
            "narration": "word " * 10,
            "narration_spoken": "word " * 10,
            "clip_dur": round(10 / 2.95, 3),
            "breath_pause": 0.35,
            "dur": 3.74,
            "planned_dur": 3.74,
        }
        self.assertEqual(align_tts.evaluate_pacing([dict(sc_fast)], lang="en", expected_wps=3.0), [])
        w_global_fast = align_tts.evaluate_pacing([dict(sc_fast)], lang="en", expected_wps=None)
        self.assertEqual(len(w_global_fast), 1, w_global_fast)
        self.assertEqual(w_global_fast[0]["severity"], "rate_out_of_range")
        self.assertEqual(w_global_fast[0]["target_range"], [2.1, 2.8])

        sc_slow = {
            "id": 0,
            "narration": "word " * 10,
            "narration_spoken": "word " * 10,
            "clip_dur": 4.0,
            "breath_pause": 0.35,
            "dur": 4.35,
            "planned_dur": 4.35,
        }
        w_exp_slow = align_tts.evaluate_pacing([dict(sc_slow)], lang="en", expected_wps=3.0)
        self.assertEqual(len(w_exp_slow), 1, w_exp_slow)
        self.assertEqual(w_exp_slow[0]["severity"], "rate_out_of_range")
        self.assertEqual(w_exp_slow[0]["target_range"], [2.7, 3.3])
        self.assertEqual(w_exp_slow[0]["expected_wps"], 3.0)
        self.assertEqual(align_tts.evaluate_pacing([dict(sc_slow)], lang="en", expected_wps=None), [])
        self.assertEqual(align_tts.resolve_pacing_range(lang="id", expected_wps=None), (1.8, 2.6, None))

        with tempfile.TemporaryDirectory() as td:
            td_path = Path(td)
            script_path = td_path / "02_apollo_align.script.json"
            script_path.write_text(
                json.dumps({
                    "scenes": [
                        {
                            "id": 0,
                            "dur": 3.3,
                            "name": "01 Hook",
                            "narration": "The lunar lander carried 72 kilobytes of memory.",
                            "narration_spoken": "The lunar lander carried seventy-two kilobytes of memory.",
                        }
                    ]
                }),
                encoding="utf-8",
            )
            bible_path = td_path / "channel_bible.json"
            bible_path.write_text(
                json.dumps({
                    "voice_profile": {"engine": "kokoro", "voice_id": "am_puck", "expected_wps": 3.0}
                }),
                encoding="utf-8",
            )
            out_bible = td_path / "out_bible"
            p1 = self._run_align(
                "--script", str(script_path),
                "--channel-bible", str(bible_path),
                "--out-dir", str(out_bible),
                "--dry-run",
            )
            self.assertEqual(p1.returncode, 0, p1.stderr)
            t1 = json.loads((out_bible / "timing.json").read_text(encoding="utf-8"))
            self.assertEqual(t1["expected_wps"], 3.0)
            self.assertEqual(t1["pacing_range_wps"], [2.7, 3.3])
            self.assertEqual(t1["pacing_warnings"], [])

            out_global = td_path / "out_global"
            p2 = self._run_align(
                "--script", str(script_path),
                "--out-dir", str(out_global),
                "--dry-run",
            )
            self.assertEqual(p2.returncode, 0, p2.stderr)
            t2 = json.loads((out_global / "timing.json").read_text(encoding="utf-8"))
            self.assertIsNone(t2["expected_wps"])
            self.assertEqual(t2["pacing_range_wps"], [2.1, 2.8])
            self.assertEqual(t2["pacing_warnings"], [])

    def test_check_script_final_enforces_primary_palette_and_font_sets(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            td_path = Path(td)
            root = td_path / "Channel"
            created = cm.create_channel(
                root,
                platform="youtube-long",
                name="Final Gate Lab",
                niche="science-space",
                sub_niche="space-missions",
                tone="calm-authoritative",
                voice_id="am_michael",
                structures=["mechanism-dissection"],
            )
            bible = created["bible"]
            primary_pal = bible["primary_palette"]
            allowed_fset = bible["font_sets"][0]
            other_pal = next(p for p in bible["palette"] if p != primary_pal)

            script_path, ledger_md = self._write_clean_script_and_ledger(td_path, "02_apollo_final")

            # 1. Matching primary_palette + allowed font_set -> PASS under --final
            meta_ok = td_path / "meta_ok.json"
            meta_ok.write_text(
                json.dumps({
                    "video_id": "02_apollo_final",
                    "unique_angle": "Verified primary palette and font set.",
                    "hook_type": "physical_object",
                    "structure": "mechanism-dissection",
                    "palette": primary_pal,
                    "font_set": allowed_fset,
                    "k_codes": ["K01", "K02"],
                    "t_codes": ["T01", "T11"],
                }),
                encoding="utf-8",
            )
            r_ok = self._run_check(
                str(script_path), str(ledger_md),
                "--channel-root", str(root),
                "--account", "final-gate-lab",
                "--video-meta", str(meta_ok),
                "--final",
            )
            self.assertEqual(r_ok.returncode, 0, f"stdout:\n{r_ok.stdout}\nstderr:\n{r_ok.stderr}")

            # 2. Non-primary palette (even though in bible['palette']) -> FAIL under --final
            meta_wrong_pal = td_path / "meta_wrong_pal.json"
            meta_wrong_pal.write_text(
                json.dumps({
                    "video_id": "02_apollo_final",
                    "unique_angle": "Wrong palette test.",
                    "hook_type": "physical_object",
                    "structure": "mechanism-dissection",
                    "palette": other_pal,
                    "font_set": allowed_fset,
                    "k_codes": ["K01", "K02"],
                    "t_codes": ["T01", "T11"],
                }),
                encoding="utf-8",
            )
            r_pal = self._run_check(
                str(script_path), str(ledger_md),
                "--channel-root", str(root),
                "--account", "final-gate-lab",
                "--video-meta", str(meta_wrong_pal),
                "--final",
            )
            self.assertNotEqual(r_pal.returncode, 0, r_pal.stdout)
            self.assertIn("primary_palette", r_pal.stdout)

            # 3. Missing or disallowed font_set -> FAIL under --final
            meta_bad_font = td_path / "meta_bad_font.json"
            meta_bad_font.write_text(
                json.dumps({
                    "video_id": "02_apollo_final",
                    "unique_angle": "Disallowed font_set test.",
                    "hook_type": "physical_object",
                    "structure": "mechanism-dissection",
                    "palette": primary_pal,
                    "font_set": "set-z-unapproved",
                    "k_codes": ["K01", "K02"],
                    "t_codes": ["T01", "T11"],
                }),
                encoding="utf-8",
            )
            r_font = self._run_check(
                str(script_path), str(ledger_md),
                "--channel-root", str(root),
                "--account", "final-gate-lab",
                "--video-meta", str(meta_bad_font),
                "--final",
            )
            self.assertNotEqual(r_font.returncode, 0, r_font.stdout)
            self.assertIn("font_set", r_font.stdout)

            # 4. Missing --video-meta under --final with channel bible -> FAIL
            r_nometa = self._run_check(
                str(script_path), str(ledger_md),
                "--channel-root", str(root),
                "--account", "final-gate-lab",
                "--final",
            )
            self.assertNotEqual(r_nometa.returncode, 0, r_nometa.stdout)
            self.assertIn("primary_palette", r_nometa.stdout)

    def test_check_script_final_video2_same_primary_palette_passes_without_deadlock(self) -> None:
        """Opsi A: Video #2 using the channel's own primary_palette MUST pass --final when hook/structure/font/K-T rotate."""
        with tempfile.TemporaryDirectory() as td:
            td_path = Path(td)
            root = td_path / "Channel"
            created = cm.create_channel(
                root,
                platform="youtube-long",
                name="Consistent Brand Lab",
                niche="science-space",
                sub_niche="space-missions",
                tone="calm-authoritative",
                voice_id="am_michael",
                structures=["technical-failure-recovery", "mechanism-dissection"],
            )
            bible = created["bible"]
            primary_pal = bible["primary_palette"]
            fset_1 = bible["font_sets"][0]
            fset_2 = bible["font_sets"][1] if len(bible["font_sets"]) > 1 else bible["font_sets"][0]
            k_pool = bible["allowed_k_codes"]
            t_pool = bible["allowed_t_codes"]

            # Record Video #1 using primary_palette
            p_rec = self._run_cm(
                "--channel-root", str(root), "record-video",
                "--account", "consistent-brand-lab",
                "--video-id", "001-first-episode",
                "--topic", "Apollo 11 AGC",
                "--unique-angle", "Priority scheduler saved the landing.",
                "--hook-type", "stark_number",
                "--structure", "technical-failure-recovery",
                "--palette", primary_pal,
                "--font-set", fset_1,
                "--k-codes", ",".join(k_pool[:3]),
                "--t-codes", ",".join(t_pool[:2]),
                "--duration-s", "42.0",
                "--format", "long",
            )
            self.assertEqual(p_rec.returncode, 0, p_rec.stderr)

            script_path, ledger_md = self._write_clean_script_and_ledger(td_path, "02_second_episode")

            # Video #2 uses SAME primary_palette, but rotates hook_type, structure, font_set, K/T -> MUST PASS --final!
            meta_v2 = td_path / "meta_v2.json"
            meta_v2.write_text(
                json.dumps({
                    "video_id": "002-second-episode",
                    "unique_angle": "Distinct angle on magnetic core rope memory.",
                    "hook_type": "physical_object",
                    "structure": "mechanism-dissection",
                    "palette": primary_pal,
                    "font_set": fset_2,
                    "k_codes": k_pool[-3:],
                    "t_codes": t_pool[-2:],
                }),
                encoding="utf-8",
            )
            r_v2 = self._run_check(
                str(script_path), str(ledger_md),
                "--channel-root", str(root),
                "--account", "consistent-brand-lab",
                "--video-meta", str(meta_v2),
                "--final",
            )
            self.assertEqual(r_v2.returncode, 0, f"stdout:\n{r_v2.stdout}\nstderr:\n{r_v2.stderr}")

            # Repeating hook_type on Video #2 MUST STILL FAIL --final
            meta_v2_dup_hook = td_path / "meta_v2_dup_hook.json"
            meta_v2_dup_hook.write_text(
                json.dumps({
                    "video_id": "002-second-episode",
                    "unique_angle": "Distinct angle on magnetic core rope memory.",
                    "hook_type": "stark_number",
                    "structure": "mechanism-dissection",
                    "palette": primary_pal,
                    "font_set": fset_2,
                    "k_codes": k_pool[-3:],
                    "t_codes": t_pool[-2:],
                }),
                encoding="utf-8",
            )
            r_dup = self._run_check(
                str(script_path), str(ledger_md),
                "--channel-root", str(root),
                "--account", "consistent-brand-lab",
                "--video-meta", str(meta_v2_dup_hook),
                "--final",
            )
            self.assertNotEqual(r_dup.returncode, 0, r_dup.stdout)
            self.assertIn("hook_type", r_dup.stdout)

    def test_render_mjs_font_self_test_and_colab_notebook_cover_visual_catalog(self) -> None:
        vcat = json.loads(
            (REPO_ROOT / "skills" / "editorial-motion" / "data" / "visual_catalog.json").read_text(encoding="utf-8")
        )
        p = subprocess.run(
            ["node", str(REPO_ROOT / "render" / "render.mjs"), "--print-font-checks"],
            capture_output=True,
            text=True,
            check=False,
        )
        self.assertEqual(p.returncode, 0, f"stderr:\n{p.stderr}\nstdout:\n{p.stdout}")
        plan = json.loads(p.stdout)
        checks = plan["checks"]

        # Every font_set in visual_catalog.json must have both headline_stack & accent_stack checked
        checked_pairs = {(c["fontSetId"], c["stackRole"]) for c in checks}
        for fs_obj in vcat["font_sets"]:
            self.assertIn((fs_obj["id"], "headline_stack"), checked_pairs)
            self.assertIn((fs_obj["id"], "accent_stack"), checked_pairs)

        # All 6 newly added visual_catalog.json draft fonts must be present in render.mjs checks AND colab_render.ipynb
        checked_families = {c["family"] for c in checks}
        nb_text = (REPO_ROOT / "render" / "colab_render.ipynb").read_text(encoding="utf-8")
        nb_json = json.loads(nb_text)
        self.assertIn("cells", nb_json)
        for fam in (
            "Merriweather",
            "Libre Baskerville",
            "Barlow Condensed",
            "IBM Plex Mono",
            "Source Sans 3",
            "Courier Prime",
        ):
            self.assertIn(fam, checked_families, f"{fam} missing from render.mjs catalog font self-test")
            self.assertIn(fam.replace(" ", "+"), nb_text, f"{fam} missing from render/colab_render.ipynb GOOGLE_FAMILIES")

    def test_nvenc_probe_resolution_and_cuda_cu12_whisper_setup(self) -> None:
        render_src = (REPO_ROOT / "render" / "render.mjs").read_text(encoding="utf-8")
        nb_src = (REPO_ROOT / "render" / "colab_render.ipynb").read_text(encoding="utf-8")
        self.assertIn("color=black:s=256x256:d=0.1", render_src)
        self.assertNotIn("color=black:s=64x64:d=0.1", render_src)
        self.assertIn("color=black:s=256x256:d=0.1", nb_src)
        self.assertNotIn("color=black:s=64x64:d=0.1", nb_src)
        self.assertIn("nvidia-cublas-cu12", nb_src)
        self.assertIn("nvidia-cudnn-cu12", nb_src)
        self.assertIn("av<17", nb_src)
        # Safe no-op check on current OS
        res = align_tts.preload_cuda_cu12_libs()
        self.assertIsInstance(res, list)

    def test_check_script_final_works_on_next_video_per_video_ledger_and_script_json(self) -> None:
        """Bug #1 regression: next-video creates videos/001-<slug>/{script.json, ledger.md} without NN_ prefix."""
        with tempfile.TemporaryDirectory() as td:
            root = Path(td) / "Channel"
            cr = cm.create_channel(
                root,
                platform="youtube-short",
                name="Next Video Flow",
                niche="science-space",
                sub_niche="space-missions",
                tone="calm-authoritative",
                voice_id="am_michael",
                structures=["mechanism-dissection"],
            )
            nv = cm.create_next_video(root, account_id="next-video-flow", topic="Apollo 11 Memory")
            vdir = Path(nv["video_dir"])
            write_valid_visual_fixture(vdir, fmt="short")

            sc = json.loads((vdir / "script.json").read_text(encoding="utf-8"))
            sc["scenes"] = [{
                "id": 0,
                "dur": 3.4,
                "name": "01 Hook",
                "narration": "The lunar lander carried 72 kilobytes of memory.",
                "narration_spoken": "The lunar lander carried seventy-two kilobytes of memory.",
                "on_screen": ["72 KB"],
            }]
            (vdir / "script.json").write_text(json.dumps(sc, indent=2), encoding="utf-8")

            led = (vdir / "ledger.md").read_text(encoding="utf-8")
            led = led.replace(
                "|  |  |  |",
                "| 72 kilobytes / 72 KB lunar lander memory | https://www.nasa.gov/apollo11 | verified |",
            )
            (vdir / "ledger.md").write_text(led, encoding="utf-8")

            # Record entry in video_ledger.json to ALSO test auto video_id resolution without --video-meta!
            p_rec = self._run_cm(
                "--channel-root", str(root), "record-video",
                "--account", "next-video-flow",
                "--video-id", nv["video_id"],
                "--topic", "Apollo 11 Memory",
                "--unique-angle", "Isolate the 72 KB woven rope memory constraint.",
                "--hook-type", "stark_number",
                "--structure", "mechanism-dissection",
                "--palette", cr["bible"]["primary_palette"],
                "--font-set", cr["bible"]["font_sets"][0],
                "--k-codes", ",".join(cr["bible"]["allowed_k_codes"][:2]),
                "--t-codes", ",".join(cr["bible"]["allowed_t_codes"][:2]),
                "--duration-s", "30.0",
                "--format", "short",
            )
            self.assertEqual(p_rec.returncode, 0, p_rec.stderr)

            r_final = self._run_check(
                str(vdir / "script.json"),
                str(vdir / "ledger.md"),
                "--channel-root", str(root),
                "--account", "next-video-flow",
                "--final",
            )
            self.assertEqual(r_final.returncode, 0, f"stdout:\n{r_final.stdout}\nstderr:\n{r_final.stderr}")
            self.assertIn("VISUAL GATE: PASS", r_final.stdout)


if __name__ == "__main__":
    unittest.main()
