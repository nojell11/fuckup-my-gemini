#!/usr/bin/env python3
"""Unit tests for skills/editorial-motion/scripts/channel_manager.py (FASE 2)."""

from __future__ import annotations

import json
import os
import re
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path
from unittest import mock

REPO_ROOT = Path(__file__).resolve().parent.parent
SCRIPTS_DIR = REPO_ROOT / "skills" / "editorial-motion" / "scripts"
if str(SCRIPTS_DIR) not in sys.path:
    sys.path.insert(0, str(SCRIPTS_DIR))

import channel_manager as cm  # noqa: E402


class TestChannelManager(unittest.TestCase):
    def _run_cli(self, *args: str) -> subprocess.CompletedProcess[str]:
        return subprocess.run(
            [sys.executable, str(SCRIPTS_DIR / "channel_manager.py"), *args],
            capture_output=True,
            text=True,
            check=False,
        )

    def test_empty_root_init_idempotent_and_scan_validate(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            root = Path(td) / "Channel"
            # Empty non-existent root: scan & validate succeed cleanly
            s0 = cm.scan_channels(root)
            self.assertEqual(s0["channels"], [])
            self.assertEqual(s0["links"], [])
            v0 = cm.validate_channel_root(root)
            self.assertTrue(v0["ok"])

            # First init creates root + all 5 platform folders
            r1 = cm.init_channel_root(root)
            self.assertIn(".", r1["created"])
            for d in ("Youtube-Long", "Youtube-Short", "Tiktok", "Instagram", "Facebook"):
                self.assertTrue((root / d).is_dir())
                self.assertIn(d, r1["created"])

            # Put sentinel file to verify second init is idempotent and non-destructive
            sentinel = root / "Youtube-Long" / ".keep_test"
            sentinel.write_text("ok", encoding="utf-8")
            r2 = cm.init_channel_root(root)
            self.assertEqual(r2["created"], [])
            self.assertEqual(len(r2["existing"]), 6)
            self.assertEqual(sentinel.read_text(encoding="utf-8"), "ok")

    def test_duplicate_channel_voice_and_account_rejected(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            root = Path(td) / "Channel"
            cm.create_channel(
                root,
                platform="youtube-long",
                name="Orbital Archive",
                niche="science-space",
                sub_niche="space-missions",
                tone="calm-authoritative",
                voice_id="am_michael",
                structures=["technical-failure-recovery"],
            )

            # 1. Exact duplicate channel overwrite refused
            with self.assertRaises(cm.ChannelManagerError):
                cm.create_channel(
                    root,
                    platform="youtube-long",
                    name="Orbital Archive",
                    niche="science-space",
                    sub_niche="space-missions",
                    tone="calm-authoritative",
                    voice_id="af_heart",
                )

            # 2. Different channel sharing identical voice_profile refused
            with self.assertRaises(cm.ChannelManagerError) as ctx_vp:
                cm.create_channel(
                    root,
                    platform="youtube-short",
                    name="Second Channel",
                    niche="business-brands",
                    sub_niche="brand-rivalries",
                    tone="dry-wit",
                    voice_id="am_michael",
                )
            self.assertIn("Duplicate voice_profile", str(ctx_vp.exception))

            # 3. Different platform but duplicate account_id refused
            with self.assertRaises(cm.ChannelManagerError) as ctx_acc:
                cm.create_channel(
                    root,
                    platform="tiktok",
                    name="Another Name",
                    account_id="orbital-archive",
                    niche="history-events",
                    sub_niche="archival-documents",
                    tone="calm-authoritative",
                    voice_id="af_heart",
                )
            self.assertIn("Duplicate account_id", str(ctx_acc.exception))

            # 4. Forbidden engine OmniVoice refused
            with self.assertRaises(cm.ChannelManagerError):
                cm.create_channel(
                    root,
                    platform="tiktok",
                    name="Forbidden Engine",
                    niche="history-events",
                    sub_niche="archival-documents",
                    tone="calm-authoritative",
                    voice_engine="omnivoice",
                    voice_id="v1",
                )

            # 5. Manually injected duplicate account_id & voice_profile caught by validate()
            dup_dir = root / "Tiktok" / "rogue-clone"
            dup_dir.mkdir(parents=True)
            orig_bible = json.loads((root / "Youtube-Long" / "orbital-archive" / "channel_bible.json").read_text(encoding="utf-8"))
            orig_bible["platform"] = "tiktok"
            orig_bible["home"] = "Tiktok/rogue-clone"
            (dup_dir / "channel_bible.json").write_text(json.dumps(orig_bible), encoding="utf-8")
            (dup_dir / "video_ledger.json").write_text('{"videos":[]}', encoding="utf-8")

            val = cm.validate_channel_root(root)
            self.assertFalse(val["ok"])
            codes = {e["code"] for e in val["errors"]}
            self.assertIn("DUPLICATE_ACCOUNT_ID", codes)
            self.assertIn("DUPLICATE_VOICE_PROFILE", codes)

    def test_corrupt_bible_detected_by_scan_and_validate(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            root = Path(td) / "Channel"
            cm.init_channel_root(root)

            # Case A: invalid JSON syntax
            bad1 = root / "Youtube-Short" / "broken-json"
            bad1.mkdir(parents=True)
            (bad1 / "channel_bible.json").write_text("{not valid json", encoding="utf-8")

            # Case B: valid JSON but missing required fields
            bad2 = root / "Instagram" / "incomplete-schema"
            bad2.mkdir(parents=True)
            (bad2 / "channel_bible.json").write_text(json.dumps({"account_id": "incomplete"}), encoding="utf-8")

            sc = cm.scan_channels(root)
            self.assertEqual(len(sc["errors"]), 1)

            val = cm.validate_channel_root(root)
            self.assertFalse(val["ok"])
            codes = {e["code"] for e in val["errors"]}
            self.assertIn("BROKEN_BIBLE", codes)
            self.assertIn("BROKEN_BIBLE_SCHEMA", codes)

    def test_orphan_link_and_missing_parent_caught(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            root = Path(td) / "Channel"
            cm.init_channel_root(root)

            # Linking to non-existent parent must fail
            with self.assertRaises(cm.ChannelManagerError):
                cm.link_channel(root, parent_account_id="ghost-parent", target_platform="youtube-short")

            # Create parent, link short, then delete parent bible -> validate MUST report ORPHAN_LINK
            cm.create_channel(
                root,
                platform="youtube-long",
                name="Deep Ledger",
                niche="economics-finance-history",
                sub_niche="historical-bubbles",
                tone="investigative-matter-of-fact",
                voice_id="af_bella",
            )
            cm.link_channel(
                root,
                parent_account_id="deep-ledger",
                target_platform="youtube-short",
                structures=["single-fact-reveal"],
                duration_range_s="20-40",
                source_mode="clip_from_long",
            )
            self.assertTrue(cm.validate_channel_root(root)["ok"])

            # Simulate missing parent
            (root / "Youtube-Long" / "deep-ledger" / "channel_bible.json").unlink()
            val = cm.validate_channel_root(root)
            self.assertFalse(val["ok"])
            codes = {e["code"] for e in val["errors"]}
            self.assertIn("ORPHAN_LINK", codes)

    def test_slug_sanitization_and_collision_detection(self) -> None:
        self.assertEqual(cm.sanitize_slug("  Apollo's 11 / Code!! "), "apollo-s-11-code")
        self.assertEqual(cm.sanitize_slug("../../etc/passwd"), "etc-passwd")
        with self.assertRaises(cm.ChannelManagerError):
            cm.sanitize_slug("   !!!   ")

        with tempfile.TemporaryDirectory() as td:
            root = Path(td) / "Channel"
            cm.create_channel(
                root,
                platform="youtube-long",
                name="Ledger Lab",
                niche="tech-history",
                sub_niche="computing-milestones",
                tone="calm-authoritative",
                voice_id="am_fenrir",
            )
            # Standalone short channel occupies Youtube-Short/ledger-lab
            cm.create_channel(
                root,
                platform="youtube-short",
                name="Ledger Lab",
                account_id="ledger-lab-short",
                niche="tech-history",
                sub_niche="computing-milestones",
                tone="dry-wit",
                voice_id="af_sarah",
            )
            # Attempting to link Long onto the colliding Short slug must fail
            with self.assertRaises(cm.ChannelManagerError) as ctx:
                cm.link_channel(root, parent_account_id="ledger-lab", target_platform="youtube-short")
            self.assertIn("Slug collision", str(ctx.exception))

            # Manually placing channel_link.json inside a folder that already has channel_bible.json
            (root / "Youtube-Short" / "ledger-lab" / "channel_link.json").write_text(
                json.dumps({"parent_account_id": "ledger-lab", "parent_home": "Youtube-Long/ledger-lab", "platform": "youtube-short"}),
                encoding="utf-8",
            )
            val = cm.validate_channel_root(root)
            self.assertFalse(val["ok"])
            self.assertIn("SLUG_COLLISION_BIBLE_AND_LINK", {e["code"] for e in val["errors"]})

    def test_suggest_voices_policy_unreviewed_fallback_and_approved_priority(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            root = Path(td) / "Channel"
            cm.init_channel_root(root)
            before_voices_bytes = cm.DEFAULT_VOICES_JSON.read_bytes()

            # 1. Against real repo voices.json (0 approved -> must offer audited primary_candidate with 'belum direview')
            res = cm.suggest_voices_for_tone("calm-authoritative", root, limit=3)
            self.assertTrue(res["using_unreviewed_fallback"])
            self.assertEqual(len(res["candidates"]), 3)
            for c in res["candidates"]:
                self.assertEqual(c["status"], "audited")
                self.assertEqual(c["eligibility"], "primary_candidate")
                self.assertEqual(c["review_label"], "belum direview")
                self.assertTrue(c["preview"])
            # voices.json must NEVER be mutated
            self.assertEqual(cm.DEFAULT_VOICES_JSON.read_bytes(), before_voices_bytes)

            # 2. Once a channel uses one of the voices, it is MARKED ('dipakai di ...') and NOT hidden
            chosen_vid = res["candidates"][0]["voice_id"]
            cm.create_channel(
                root,
                platform="youtube-long",
                name="History Vault",
                niche="history-events",
                sub_niche="historical-turning-points",
                tone="calm-authoritative",
                voice_id=chosen_vid,
            )
            res_after = cm.suggest_voices_for_tone("calm-authoritative", root, limit=15)
            matched = [c for c in res_after["candidates"] if c["voice_id"] == chosen_vid]
            self.assertEqual(len(matched), 1)
            self.assertIn("dipakai di History Vault", matched[0]["usage_label"])

            # 3. With a temp voices.json containing an 'approved' voice, ONLY approved voices are offered
            tmp_vj = Path(td) / "voices.json"
            vdata = json.loads(before_voices_bytes.decode("utf-8"))
            for v in vdata["voices"]:
                if v["voice_id"] == "bm_george":
                    v["status"] = "approved"
            tmp_vj.write_text(json.dumps(vdata), encoding="utf-8")

            res_app = cm.suggest_voices_for_tone("calm-authoritative", root, voices_json_path=tmp_vj, limit=5)
            self.assertFalse(res_app["using_unreviewed_fallback"])
            self.assertEqual([c["voice_id"] for c in res_app["candidates"]], ["bm_george"])
            self.assertEqual(res_app["candidates"][0]["review_label"], "approved")

    def test_scripted_end_to_end_channel_gate_simulation_cli(self) -> None:
        """Simulate the complete Stage 0 Channel Gate flow via scripted CLI calls."""
        with tempfile.TemporaryDirectory() as td:
            root = Path(td) / "Channel"
            answers_file = Path(td) / "answers.json"
            answers_file.write_text(
                json.dumps({
                    "platform": "youtube-long",
                    "name": "Orbital Brief",
                    "niche": "science-space",
                    "sub_niche": "space-missions",
                    "tone": "calm-authoritative",
                    "voice_engine": "kokoro",
                    "voice_id": "am_michael",
                    "structures": ["technical-failure-recovery", "cosmic-artifact-journey"],
                }),
                encoding="utf-8",
            )

            # Step 1: init -> scan (empty)
            p_init = self._run_cli("--channel-root", str(root), "init")
            self.assertEqual(p_init.returncode, 0, p_init.stderr)
            p_scan0 = self._run_cli("--channel-root", str(root), "scan")
            self.assertEqual(p_scan0.returncode, 0, p_scan0.stderr)
            self.assertEqual(json.loads(p_scan0.stdout)["channels"], [])

            # Step 2: create Long channel from scripted answers
            p_cr = self._run_cli("--channel-root", str(root), "create", "--answers-json", str(answers_file))
            self.assertEqual(p_cr.returncode, 0, p_cr.stderr)
            cr_out = json.loads(p_cr.stdout)
            self.assertEqual(cr_out["home"], "Youtube-Long/orbital-brief")
            self.assertNotIn("speed", cr_out["bible"]["voice_profile"])
            self.assertEqual(cr_out["bible"]["voice_profile"]["expected_wps"], 2.6)
            self.assertTrue((root / "Youtube-Long" / "orbital-brief" / "voice").is_dir())
            self.assertTrue((root / "Youtube-Long" / "orbital-brief" / "videos").is_dir())
            self.assertTrue((root / "_registry.json").is_file())

            # Step 3: next-video on Long -> creates 001-apollo-alarm-1202 with 4 template files
            p_nv1 = self._run_cli(
                "--channel-root", str(root), "next-video",
                "--account", "orbital-brief",
                "--topic", "Apollo Alarm 1202",
            )
            self.assertEqual(p_nv1.returncode, 0, p_nv1.stderr)
            nv1 = json.loads(p_nv1.stdout)
            self.assertEqual(nv1["video_id"], "001-apollo-alarm-1202")
            self.assertEqual(nv1["format"], "long")
            vdir1 = Path(nv1["video_dir"])
            for f in ("brief.md", "script.json", "ledger.md", "publish.md"):
                self.assertTrue((vdir1 / f).is_file())

            # Step 4: record rendered Long video into unified ledger
            p_rv1 = self._run_cli(
                "--channel-root", str(root), "record-video",
                "--account", "orbital-brief",
                "--video-id", "001-apollo-alarm-1202",
                "--topic", "Apollo Alarm 1202",
                "--unique-angle", "Priority software rules dropped radar tasks while keeping descent thrust.",
                "--hook-type", "stark_number",
                "--structure", "technical-failure-recovery",
                "--palette", "blueprint-navy-cyan",
                "--font-set", "set-b-slab-mono",
                "--k-codes", "K16,K14,K15",
                "--t-codes", "T37,T25,T05",
                "--duration-s", "420.5",
                "--format", "long",
            )
            self.assertEqual(p_rv1.returncode, 0, p_rv1.stderr)

            # Step 5: link Short companion inheriting parent identity
            p_lk = self._run_cli(
                "--channel-root", str(root), "link",
                "--parent-account", "orbital-brief",
                "--target-platform", "youtube-short",
                "--structures", "single-fact-reveal,technical-failure-recovery",
                "--duration-range", "25-40",
                "--source-mode", "clip_from_long",
                "--derived-from-video", "001-apollo-alarm-1202",
            )
            self.assertEqual(p_lk.returncode, 0, p_lk.stderr)
            short_dir = root / "Youtube-Short" / "orbital-brief"
            self.assertTrue((short_dir / "channel_link.json").is_file())
            self.assertTrue((short_dir / "short_overrides.json").is_file())
            self.assertFalse((short_dir / "channel_bible.json").exists())
            self.assertFalse((short_dir / "video_ledger.json").exists())

            # Step 6: next-video on linked Short -> numbers sequentially as 002-... and tracks derived_from
            p_nv2 = self._run_cli(
                "--channel-root", str(root), "next-video",
                "--account", "orbital-brief",
                "--platform", "youtube-short",
                "--topic", "72 KB Memory Hook",
                "--derived-from", "001-apollo-alarm-1202",
            )
            self.assertEqual(p_nv2.returncode, 0, p_nv2.stderr)
            nv2 = json.loads(p_nv2.stdout)
            self.assertEqual(nv2["video_id"], "002-72-kb-memory-hook")
            self.assertEqual(nv2["format"], "short")
            self.assertEqual(nv2["derived_from"], "001-apollo-alarm-1202")
            sc2 = json.loads((Path(nv2["video_dir"]) / "script.json").read_text(encoding="utf-8"))
            self.assertEqual(sc2["derived_from"], "001-apollo-alarm-1202")

            # Step 7: record rendered Short into the SAME unified ledger
            p_rv2 = self._run_cli(
                "--channel-root", str(root), "record-video",
                "--account", "orbital-brief",
                "--video-id", "002-72-kb-memory-hook",
                "--topic", "72 KB Memory Hook",
                "--unique-angle", "Focus solely on 72 KB ROM ceiling vs radar interrupts.",
                "--hook-type", "physical_object",
                "--structure", "single-fact-reveal",
                "--palette", "archival-cream-crimson",
                "--font-set", "set-a-grotesque-serif",
                "--k-codes", "K01,K10,K02",
                "--t-codes", "T01,T11",
                "--duration-s", "31.2",
                "--format", "short",
                "--derived-from", "001-apollo-alarm-1202",
            )
            self.assertEqual(p_rv2.returncode, 0, p_rv2.stderr)
            self.assertEqual(json.loads(p_rv2.stdout)["total_videos"], 2)

            # Step 8: validate & registry-rebuild succeed cleanly (and scan ignores corrupt _registry.json cache!)
            (root / "_registry.json").write_text("{CORRUPT CACHE", encoding="utf-8")
            p_scan1 = self._run_cli("--channel-root", str(root), "scan")
            self.assertEqual(p_scan1.returncode, 0, p_scan1.stderr)
            self.assertEqual(len(json.loads(p_scan1.stdout)["channels"]), 1)

            p_reg = self._run_cli("--channel-root", str(root), "registry-rebuild")
            self.assertEqual(p_reg.returncode, 0, p_reg.stderr)

            p_val = self._run_cli("--channel-root", str(root), "validate")
            self.assertEqual(p_val.returncode, 0, p_val.stderr)
            val_out = json.loads(p_val.stdout)
            self.assertTrue(val_out["ok"])
            self.assertEqual(val_out["checked_accounts"], 1)
            self.assertEqual(val_out["checked_links"], 1)

    def test_suggest_voices_ignores_target_wps_range(self) -> None:
        # Verify tones.json has no target_wps_range in any tone criteria
        tones_cat = cm.load_catalog("tones")
        for tone in tones_cat.get("tones", []):
            criteria = tone.get("kriteria_voice") or {}
            self.assertNotIn("target_wps_range", criteria, f"target_wps_range still present in tone {tone['id']}")

        # Two voices with identical pitch & tags, vastly different WPS: scoring must NOT prefer 2.5 over 3.9
        with tempfile.TemporaryDirectory() as td:
            td_path = Path(td)
            root = td_path / "Channel"
            cm.init_channel_root(root)
            tmp_vj = td_path / "voices.json"
            tmp_vj.write_text(
                json.dumps({
                    "schema_version": 1,
                    "voices": [
                        {
                            "id": "kokoro:aa_fast",
                            "engine": "kokoro",
                            "voice_id": "aa_fast",
                            "status": "approved",
                            "eligibility": "primary_candidate",
                            "measured": {"spoken_wps": 3.95, "pitch_hz_p10_p90": [100, 175]},
                            "human": {"character_tags": ["calm", "authoritative"]},
                            "used_by_channels": [],
                            "preview": "/tmp/aa_fast.mp3",
                        },
                        {
                            "id": "kokoro:zz_mid",
                            "engine": "kokoro",
                            "voice_id": "zz_mid",
                            "status": "approved",
                            "eligibility": "primary_candidate",
                            "measured": {"spoken_wps": 2.50, "pitch_hz_p10_p90": [100, 175]},
                            "human": {"character_tags": ["calm", "authoritative"]},
                            "used_by_channels": [],
                            "preview": "/tmp/zz_mid.mp3",
                        },
                    ],
                }),
                encoding="utf-8",
            )
            res = cm.suggest_voices_for_tone("calm-authoritative", root, voices_json_path=tmp_vj, limit=2)
            # Identical pitch + identical tags + both unused -> tie broken alphabetically: aa_fast MUST come first
            self.assertEqual([c["voice_id"] for c in res["candidates"]], ["aa_fast", "zz_mid"])

    def test_create_rejects_unknown_niche_tone_structure_without_fallback(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            root = Path(td) / "Channel"

            with self.assertRaises(cm.ChannelManagerError) as ctx_n:
                cm.create_channel(
                    root,
                    platform="youtube-long",
                    name="Bad Niche Channel",
                    niche="nonexistent-niche",
                    sub_niche="whatever",
                    tone="calm-authoritative",
                    voice_id="am_michael",
                    structures=["mechanism-dissection"],
                )
            self.assertIn("Unknown niche", str(ctx_n.exception))
            self.assertFalse((root / "Youtube-Long" / "bad-niche-channel").exists())

            with self.assertRaises(cm.ChannelManagerError) as ctx_t:
                cm.create_channel(
                    root,
                    platform="youtube-long",
                    name="Bad Tone Channel",
                    niche="science-space",
                    sub_niche="space-missions",
                    tone="nonexistent-tone",
                    voice_id="am_michael",
                    structures=["mechanism-dissection"],
                )
            self.assertIn("Unknown tone", str(ctx_t.exception))
            self.assertFalse((root / "Youtube-Long" / "bad-tone-channel").exists())

            with self.assertRaises(cm.ChannelManagerError) as ctx_s:
                cm.create_channel(
                    root,
                    platform="youtube-long",
                    name="Bad Structure Channel",
                    niche="science-space",
                    sub_niche="space-missions",
                    tone="calm-authoritative",
                    voice_id="am_michael",
                    structures=["mechanism-dissection", "totally-fake-structure"],
                )
            self.assertIn("Unknown structure", str(ctx_s.exception))
            self.assertFalse((root / "Youtube-Long" / "bad-structure-channel").exists())

    def test_create_warns_on_missing_or_unverified_voice_status(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            td_path = Path(td)
            root = td_path / "Channel"
            before_bytes = cm.DEFAULT_VOICES_JSON.read_bytes()

            # 1. Audited voice in repo voices.json -> zero warnings
            r_ok = cm.create_channel(
                root,
                platform="youtube-long",
                name="Audited Voice Ch",
                niche="science-space",
                sub_niche="space-missions",
                tone="calm-authoritative",
                voice_id="am_michael",
                structures=["mechanism-dissection"],
            )
            self.assertEqual(r_ok["warnings"], [])

            # 2. Missing voice_id -> explicit warning (still creates channel, never crashes)
            r_miss = cm.create_channel(
                root,
                platform="youtube-short",
                name="Missing Voice Ch",
                niche="science-space",
                sub_niche="space-missions",
                tone="calm-authoritative",
                voice_id="ghost_voice_999",
                structures=["mechanism-dissection"],
            )
            self.assertEqual(len(r_miss["warnings"]), 1)
            self.assertIn("not found", r_miss["warnings"][0])

            # 3. Unaudited voice in repo voices.json (am_echo) -> explicit warning
            r_unaud = cm.create_channel(
                root,
                platform="tiktok",
                name="Unaudited Voice Ch",
                niche="history-events",
                sub_niche="archival-documents",
                tone="calm-authoritative",
                voice_id="am_echo",
                structures=["mystery-reconstruction"],
            )
            self.assertEqual(len(r_unaud["warnings"]), 1)
            self.assertIn("unaudited", r_unaud["warnings"][0])

            # 4. Rejected voice via CLI -> exit 0 + WARNING printed to stderr
            tmp_vj = td_path / "voices_rej.json"
            vdata = json.loads(before_bytes.decode("utf-8"))
            vdata["voices"].append({
                "id": "kokoro:rejected_voice",
                "engine": "kokoro",
                "voice_id": "rejected_voice",
                "status": "rejected",
                "eligibility": "excluded_low_grade",
                "measured": {},
                "human": {},
            })
            tmp_vj.write_text(json.dumps(vdata), encoding="utf-8")

            p_cli = self._run_cli(
                "--channel-root", str(root), "create",
                "--platform", "instagram",
                "--name", "Rejected Voice CLI",
                "--niche", "history-events",
                "--sub-niche", "archival-documents",
                "--tone", "calm-authoritative",
                "--voice-id", "rejected_voice",
                "--structures", "mystery-reconstruction",
                "--voices-json", str(tmp_vj),
            )
            self.assertEqual(p_cli.returncode, 0, p_cli.stderr)
            self.assertIn("WARNING:", p_cli.stderr)
            self.assertIn("rejected", p_cli.stderr)
            out_json = json.loads(p_cli.stdout)
            self.assertEqual(len(out_json["warnings"]), 1)

            # Repo voices.json must remain strictly untouched
            self.assertEqual(cm.DEFAULT_VOICES_JSON.read_bytes(), before_bytes)

    def test_visual_variation_seeded_by_account_id_and_validate_duplicate_warning(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            root = Path(td) / "Channel"
            names_and_voices = [
                ("Atlas One", "am_michael"),
                ("Beacon Two", "af_heart"),
                ("Cipher Three", "af_bella"),
                ("Delta Four", "am_fenrir"),
                ("Epoch Five", "af_sarah"),
                ("Fulcrum Six", "bm_george"),
            ]
            identities: set[tuple[str, str]] = set()
            k_subsets: set[tuple[str, ...]] = set()
            t_subsets: set[tuple[str, ...]] = set()

            for ch_name, vid in names_and_voices:
                res = cm.create_channel(
                    root,
                    platform="youtube-long",
                    name=ch_name,
                    niche="science-space",
                    sub_niche="space-missions",
                    tone="calm-authoritative",
                    voice_id=vid,
                    structures=["mechanism-dissection"],
                )
                b = res["bible"]
                self.assertEqual(b["primary_palette"], next(iter(b["palette"].keys())))
                self.assertEqual(b["primary_font_set"], b["font_sets"][0])
                identities.add((b["primary_palette"], b["primary_font_set"]))
                k_subsets.add(tuple(b["allowed_k_codes"]))
                t_subsets.add(tuple(b["allowed_t_codes"]))

            # Across 6 distinct accounts in the same niche, must have genuine variation
            self.assertGreaterEqual(len(identities), 3, f"Expected varied (palette, font_set), got {identities}")
            self.assertGreaterEqual(len(k_subsets), 4, "Expected varied per-channel K-code subsets")
            self.assertGreaterEqual(len(t_subsets), 4, "Expected varied per-channel T-code subsets")

            # Deterministic check: same account_id produces identical derivation
            d1 = cm._derive_visual_and_persona("science-space", "calm-authoritative", ["mechanism-dissection"], account_id="atlas-one")
            d2 = cm._derive_visual_and_persona("science-space", "calm-authoritative", ["mechanism-dissection"], account_id="atlas-one")
            self.assertEqual(d1, d2)

            # Force two accounts to share identical (primary_palette, primary_font_set) -> validate emits warning
            b2_path = root / "Youtube-Long" / "beacon-two" / "channel_bible.json"
            b1 = json.loads((root / "Youtube-Long" / "atlas-one" / "channel_bible.json").read_text(encoding="utf-8"))
            b2 = json.loads(b2_path.read_text(encoding="utf-8"))
            b2["primary_palette"] = b1["primary_palette"]
            b2["primary_font_set"] = b1["primary_font_set"]
            b2_path.write_text(json.dumps(b2, indent=2), encoding="utf-8")

            val = cm.validate_channel_root(root)
            self.assertTrue(val["ok"], f"Duplicate visual identity should be a warning, not error: {val['errors']}")
            warn_codes = {w["code"] for w in val["warnings"]}
            self.assertIn("DUPLICATE_VISUAL_IDENTITY", warn_codes)

    def test_resolve_channel_root_outside_colab_is_outside_repo(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            fake_drive = Path(td) / "no_such_drive"
            custom_env = Path(td) / "explicit_env_channels"
            with mock.patch.object(cm, "COLAB_DRIVE_ROOT", fake_drive):
                with mock.patch.dict(os.environ, {}, clear=False):
                    os.environ.pop("CHANNEL_ROOT", None)
                    default_root = cm.resolve_channel_root(None)
                    self.assertFalse(
                        cm._is_within_dir(default_root, cm.REPO_ROOT),
                        f"Default root {default_root} must NEVER be inside REPO_ROOT {cm.REPO_ROOT}",
                    )
                    self.assertEqual(default_root, (Path.home() / cm.DEFAULT_LOCAL_CHANNEL_DIRNAME).resolve())

                with mock.patch.dict(os.environ, {"CHANNEL_ROOT": str(custom_env)}, clear=False):
                    self.assertEqual(cm.resolve_channel_root(None), custom_env.resolve())

    def test_default_banned_patterns_predominantly_english_from_humanizer(self) -> None:
        patterns = cm.DEFAULT_BANNED_PATTERNS
        self.assertGreaterEqual(len(patterns), 15)
        compiled = [re.compile(p, re.I) for p in patterns]

        # Must match core English humanizer anti-slop tells
        must_match = [
            "It was not just a mission, but a triumph.",
            "It's not luck, it's math.",
            "That decision changed history forever.",
            "The tower stands as a testament to ambition.",
            "Let's delve into the records.",
            "The rest is history.",
            "Little did they know what awaited.",
            "In a world where silence ruled.",
        ]
        for sample in must_match:
            self.assertTrue(
                any(rx.search(sample) for rx in compiled),
                f"Expected DEFAULT_BANNED_PATTERNS to catch English slop: {sample!r}",
            )

        # Predominantly English: >=80% English patterns
        id_markers = ("bukan", "mengubah", "pengingat", "gemerlap", "tahukah", "siapa")
        id_count = sum(1 for p in patterns if any(tok in p.lower() for tok in id_markers))
        en_ratio = (len(patterns) - id_count) / len(patterns)
        self.assertGreaterEqual(en_ratio, 0.80, f"Expected >=80% English patterns, got {en_ratio:.2%}")


if __name__ == "__main__":
    unittest.main()
