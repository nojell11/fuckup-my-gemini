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

import channel_manager as cm  # noqa: E402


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

    def _write_clean_script_and_ledger(self, td: Path, stem: str = "02_apollo_clip") -> tuple[Path, Path]:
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


if __name__ == "__main__":
    unittest.main()
