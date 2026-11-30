#!/usr/bin/env python3
"""Unit tests for voices/scripts/audition_kokoro.py (TUGAS 2)."""

from __future__ import annotations

import copy
import json
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

import numpy as np  # type: ignore

REPO_ROOT = Path(__file__).resolve().parents[1]
SCRIPTS_DIR = REPO_ROOT / "voices" / "scripts"
if str(SCRIPTS_DIR) not in sys.path:
    sys.path.insert(0, str(SCRIPTS_DIR))

import audition_kokoro as ak  # noqa: E402


class TestAuditionKokoro(unittest.TestCase):
    def test_parse_test_texts_abc_and_spoken_words(self):
        texts = ak.parse_test_texts(ak.DEFAULT_TEST_TEXTS)
        self.assertEqual(tuple(texts.keys()), ("A", "B", "C"))

        # Exact spoken-word checks matching test_texts.md rules
        self.assertEqual(ak.tokenize_spoken_words("twelve oh two"), ["twelve", "oh", "two"])
        self.assertEqual(ak.count_spoken_words("twelve oh two"), 3)
        self.assertEqual(ak.count_spoken_words("alarm 1202"), 4)
        self.assertEqual(ak.to_spoken_form("alarm 1202"), "alarm twelve oh two")
        self.assertEqual(ak.to_spoken_form("72 KB"), "seventy-two kilobytes")
        self.assertEqual(ak.to_spoken_form("the AGC"), "the A G C")
        self.assertEqual(ak.to_spoken_form("July 20th, 1969"), "July twentieth, nineteen sixty-nine")
        self.assertEqual(ak.count_spoken_words("Margaret Hamilton's team"), 3)
        self.assertEqual(ak.count_spoken_words("nineteen sixty-nine"), 3)
        self.assertEqual(ak.count_spoken_words("seventy-two"), 2)

        # Verify actual counts from voices/audition/test_texts.md
        self.assertEqual(texts["A"]["spoken_word_count"], 60)
        self.assertEqual(texts["B"]["spoken_word_count"], 25)
        self.assertEqual(texts["C"]["spoken_word_count"], 27)
        self.assertIn("twelve oh two", texts["A"]["spoken_text"])
        self.assertIn("A G C", texts["A"]["spoken_text"])
        self.assertIn("1202", texts["A"]["display_text"])
        self.assertIn("AGC", texts["A"]["display_text"])

    def test_candidate_selection_count_is_15(self):
        catalog = ak.load_voices_catalog(ak.DEFAULT_VOICES_JSON)
        candidates = ak.select_candidate_voices(catalog)
        self.assertEqual(len(candidates), 15)
        elig_set = {v["eligibility"] for v in candidates}
        self.assertEqual(elig_set, {"primary_candidate", "secondary_candidate"})
        # Excluded voices like af_sky, am_santa, bm_lewis must NOT be included
        vids = {v["voice_id"] for v in candidates}
        self.assertNotIn("af_sky", vids)
        self.assertNotIn("am_santa", vids)
        self.assertNotIn("bm_lewis", vids)
        self.assertIn("af_heart", vids)
        self.assertIn("bm_george", vids)

    def test_pitch_estimator_synthetic_sine_and_dual_tone(self):
        sr = 24000
        t = np.arange(sr, dtype=np.float64) / sr  # 1.0 s

        # Pure 200 Hz sine wave
        sine_200 = 0.5 * np.sin(2.0 * np.pi * 200.0 * t)
        res_200 = ak.estimate_pitch_p10_p90(sine_200, sr)
        self.assertIsNotNone(res_200["pitch_hz_p10_p90"])
        p10, p90 = res_200["pitch_hz_p10_p90"]
        self.assertAlmostEqual(p10, 200, delta=2)
        self.assertAlmostEqual(p90, 200, delta=2)

        # Pure 125 Hz sine wave (low male voice range)
        sine_125 = 0.4 * np.sin(2.0 * np.pi * 125.0 * t)
        res_125 = ak.estimate_pitch_p10_p90(sine_125, sr)
        self.assertAlmostEqual(res_125["pitch_hz_p10_p90"][0], 125, delta=2)
        self.assertAlmostEqual(res_125["pitch_hz_p10_p90"][1], 125, delta=2)

        # Dual-tone (0.5s 120 Hz + 0.5s 240 Hz) -> p10 ~ 120, p90 ~ 240
        half = np.arange(sr // 2, dtype=np.float64) / sr
        dual = np.concatenate([
            0.5 * np.sin(2.0 * np.pi * 120.0 * half),
            0.5 * np.sin(2.0 * np.pi * 240.0 * half),
        ])
        res_dual = ak.estimate_pitch_p10_p90(dual, sr)
        self.assertAlmostEqual(res_dual["pitch_hz_p10_p90"][0], 120, delta=3)
        self.assertAlmostEqual(res_dual["pitch_hz_p10_p90"][1], 240, delta=3)

        # Pure silence -> None
        res_sil = ak.estimate_pitch_p10_p90(np.zeros(sr, dtype=np.float32), sr)
        self.assertIsNone(res_sil["pitch_hz_p10_p90"])

    def test_parse_ebur128_output(self):
        sample_stderr = (
            "[Parsed_ebur128_0 @ 0x55a] t: 0.199958 TARGET:-23 LUFS M: -22.1 S: -22.1 I: -22.1 LUFS LRA: 0.0 LU\n"
            "[Parsed_ebur128_0 @ 0x55a] Summary:\n\n"
            "  Integrated loudness:\n"
            "    I:         -21.4 LUFS\n"
            "    Threshold: -31.5 LUFS\n\n"
            "  Loudness range:\n"
            "    LRA:         3.2 LU\n"
            "    Threshold: -41.7 LUFS\n"
            "    LRA low:   -23.1 LUFS\n"
            "    LRA high:  -19.9 LUFS\n\n"
            "  True peak:\n"
            "    Peak:       -1.2 dBFS\n"
        )
        parsed = ak.parse_ebur128_output(sample_stderr)
        self.assertEqual(parsed["integrated_lufs"], -21.4)
        self.assertEqual(parsed["lra_lu"], 3.2)
        self.assertEqual(parsed["true_peak_dbfs"], -1.2)

        with self.assertRaises(ValueError):
            ak.parse_ebur128_output("no ebur128 summary here")

    def test_align_clip_transcript_reuses_align_tts_and_flags_misreads(self):
        texts = ak.parse_test_texts(ak.DEFAULT_TEST_TEXTS)
        t_a = texts["A"]

        # Case 1: Whisper emits clean digits/acronym (20th, 1969, AGC, 72, 1202) -> 0 misreads
        clean_tokens = [
            "On", "July", "20th,", "1969,", "the", "Apollo", "guidance", "computer,",
            "the", "AGC,", "had", "about", "72", "kilobytes", "of", "program", "memory.",
            "Then", "alarm", "1202", "flashed", "on", "the", "display.",
            "Why", "did", "the", "landing", "keep", "going?",
            "Because", "the", "software", "dropped", "the", "low-priority", "work", "first",
            "and", "kept", "the", "critical", "work", "running.",
            "Margaret", "Hamilton's", "team", "had", "built", "it", "that", "way.",
        ]
        whisper_clean = [
            {"w": tok, "t0": round(i * 0.3, 3), "t1": round(i * 0.3 + 0.25, 3), "scene_id": 0}
            for i, tok in enumerate(clean_tokens)
        ]
        res_clean = ak.align_clip_transcript(t_a["display_text"], t_a["spoken_text"], 20.0, whisper_clean)
        self.assertTrue(res_clean["whisper_recovered_all"])
        self.assertEqual(res_clean["mismatches"], [])

        # Case 2: Whisper mishears "AGC" as "agency" and drops "flashed" -> must be flagged honestly
        bad_tokens = list(clean_tokens)
        bad_tokens[9] = "agency,"
        bad_tokens.remove("flashed")
        whisper_bad = [
            {"w": tok, "t0": round(i * 0.3, 3), "t1": round(i * 0.3 + 0.25, 3), "scene_id": 0}
            for i, tok in enumerate(bad_tokens)
        ]
        res_bad = ak.align_clip_transcript(t_a["display_text"], t_a["spoken_text"], 20.0, whisper_bad)
        self.assertFalse(res_bad["whisper_recovered_all"])
        labels = [m["label"] for m in res_bad["mismatches"]]
        self.assertTrue(any("A G C" in lb for lb in labels), f"Expected A G C mismatch in {labels}")
        self.assertTrue(any("flashed" in lb for lb in labels), f"Expected flashed mismatch in {labels}")

    def test_update_voices_json_preserves_human_and_never_sets_decision(self):
        catalog = ak.load_voices_catalog(ak.DEFAULT_VOICES_JSON)
        # Seed a synthetic pre-existing human note on one voice to prove zero mutation
        catalog_with_human = copy.deepcopy(catalog)
        for v in catalog_with_human["voices"]:
            v["status"] = "unaudited"
            v["measured"] = {
                "spoken_wps": None,
                "pitch_hz_p10_p90": None,
                "integrated_lufs": None,
                "test_text_id": None,
                "measured_on": None,
            }
            if v["voice_id"] == "af_heart":
                v["human"]["notes"] = "DO NOT OVERWRITE"
                v["human"]["character_tags"] = ["warm"]

        fake_results = {
            "measured_on": "2026-11-30",
            "test_text_id": "A+B+C",
            "voices": [
                {
                    "voice_id": "af_heart",
                    "spoken_wps": 2.48,
                    "pitch_hz_p10_p90": [155, 245],
                    "integrated_lufs": -21.3,
                    "preview": "previews/kokoro__af_heart.mp3",
                    "misread_words": [],
                },
                {
                    "voice_id": "bm_george",
                    "spoken_wps": 2.34,
                    "pitch_hz_p10_p90": [98, 152],
                    "integrated_lufs": -20.8,
                    "preview": "previews/kokoro__bm_george.mp3",
                    "misread_words": ["[A] A G C -> agency"],
                },
            ],
        }
        updated = ak.apply_audition_results_to_catalog(catalog_with_human, fake_results)

        by_vid = {v["voice_id"]: v for v in updated["voices"]}
        orig_by_vid = {v["voice_id"]: v for v in catalog_with_human["voices"]}

        # Audited voices updated strictly in measured.*, preview, status=audited
        self.assertEqual(by_vid["af_heart"]["status"], "audited")
        self.assertEqual(by_vid["af_heart"]["measured"]["spoken_wps"], 2.48)
        self.assertEqual(by_vid["af_heart"]["measured"]["pitch_hz_p10_p90"], [155, 245])
        self.assertEqual(by_vid["af_heart"]["measured"]["integrated_lufs"], -21.3)
        self.assertEqual(by_vid["af_heart"]["measured"]["test_text_id"], "A+B+C")
        self.assertEqual(by_vid["af_heart"]["measured"]["measured_on"], "2026-11-30")
        self.assertEqual(by_vid["af_heart"]["preview"], "previews/kokoro__af_heart.mp3")
        self.assertEqual(by_vid["af_heart"]["human"], orig_by_vid["af_heart"]["human"])

        self.assertEqual(by_vid["bm_george"]["status"], "audited")
        self.assertEqual(by_vid["bm_george"]["human"], orig_by_vid["bm_george"]["human"])

        # Non-audited voices untouched, and NO voice has approved/rejected
        for vid, v in by_vid.items():
            self.assertNotIn(v["status"], ("approved", "rejected"))
            self.assertEqual(v["human"], orig_by_vid[vid]["human"])
            self.assertEqual(v["official"], orig_by_vid[vid]["official"])
            if vid not in ("af_heart", "bm_george"):
                self.assertEqual(v["status"], "unaudited")
                self.assertIsNone(v["measured"]["spoken_wps"])

    def test_generate_review_sheet_md(self):
        catalog = ak.load_voices_catalog(ak.DEFAULT_VOICES_JSON)
        fake_results = {
            "measured_on": "2026-11-30",
            "test_text_id": "A+B+C",
            "voices": [
                {
                    "voice_id": "bm_george",
                    "spoken_wps": 2.34,
                    "pitch_hz_p10_p90": [98, 152],
                    "integrated_lufs": -20.8,
                    "preview": "previews/kokoro__bm_george.mp3",
                    "misread_words": ["[A] A G C -> agency"],
                }
            ],
        }
        md = ak.generate_review_sheet_md(
            catalog,
            results=fake_results,
            preview_summary={"file_count": 15, "total_mb": 5.4, "exceeds_limit": False},
        )
        self.assertIn("../previews/kokoro__bm_george.mp3", md)
        self.assertIn("../previews/kokoro__af_heart.mp3", md)
        self.assertIn("Character Tags", md)
        self.assertIn("Suited Niches", md)
        self.assertIn("Avoid Niches", md)
        self.assertIn("Decision (approve/reject)", md)
        self.assertIn("[A] A G C -> agency", md)

        # Verify 15 data rows and all 5 human columns are strictly empty on every row
        data_rows = [ln for ln in md.splitlines() if ln.startswith("| `")]
        self.assertEqual(len(data_rows), 15)
        for row in data_rows:
            cells = [c.strip() for c in row.strip("|").split("|")]
            self.assertEqual(len(cells), 13)
            self.assertEqual(cells[-5:], ["", "", "", "", ""])

    def test_wav_dir_guardrail_rejects_inside_repo(self):
        with self.assertRaises(ValueError):
            ak.ensure_wav_dir_outside_repo(REPO_ROOT / "voices" / "raw_wavs")
        with tempfile.TemporaryDirectory() as td:
            ok = ak.ensure_wav_dir_outside_repo(Path(td))
            self.assertEqual(ok, Path(td).resolve())

    def test_dry_run_and_apply_results_cli(self):
        # 1. --dry-run against real repo voices.json (must exit 0 and not mutate voices.json)
        before_bytes = ak.DEFAULT_VOICES_JSON.read_bytes()
        proc = subprocess.run(
            [sys.executable, str(SCRIPTS_DIR / "audition_kokoro.py"), "--dry-run"],
            capture_output=True,
            text=True,
            check=False,
        )
        self.assertEqual(proc.returncode, 0, msg=f"stderr:\n{proc.stderr}\nstdout:\n{proc.stdout}")
        self.assertIn("15 (10 primary_candidate + 5 secondary_candidate)", proc.stdout)
        self.assertIn("Text A: 60 spoken words", proc.stdout)
        self.assertIn("Text B: 25 spoken words", proc.stdout)
        self.assertIn("Text C: 27 spoken words", proc.stdout)
        self.assertIn("Total A+B+C   : 112 spoken words", proc.stdout)
        self.assertEqual(ak.DEFAULT_VOICES_JSON.read_bytes(), before_bytes)

        # 2. --apply-results on temp copies
        with tempfile.TemporaryDirectory() as td:
            td_path = Path(td)
            tmp_voices = td_path / "voices.json"
            tmp_voices.write_bytes(before_bytes)
            tmp_previews = td_path / "previews"
            tmp_previews.mkdir()
            (tmp_previews / "kokoro__af_heart.mp3").write_bytes(b"0" * 1024)
            tmp_review = td_path / "review_sheet.md"
            tmp_results = td_path / "audition_results.json"
            tmp_results.write_text(
                json.dumps({
                    "measured_on": "2026-11-30",
                    "test_text_id": "A+B+C",
                    "voices": [{
                        "voice_id": "af_heart",
                        "spoken_wps": 2.45,
                        "pitch_hz_p10_p90": [150, 240],
                        "integrated_lufs": -21.0,
                        "preview": "previews/kokoro__af_heart.mp3",
                        "misread_words": [],
                    }],
                }),
                encoding="utf-8",
            )
            proc2 = subprocess.run(
                [
                    sys.executable, str(SCRIPTS_DIR / "audition_kokoro.py"),
                    "--voices-json", str(tmp_voices),
                    "--preview-dir", str(tmp_previews),
                    "--review-sheet", str(tmp_review),
                    "--apply-results", str(tmp_results),
                ],
                capture_output=True,
                text=True,
                check=False,
            )
            self.assertEqual(proc2.returncode, 0, msg=f"stderr:\n{proc2.stderr}\nstdout:\n{proc2.stdout}")
            updated = json.loads(tmp_voices.read_text(encoding="utf-8"))
            af_heart = next(v for v in updated["voices"] if v["voice_id"] == "af_heart")
            self.assertEqual(af_heart["status"], "audited")
            self.assertEqual(af_heart["measured"]["spoken_wps"], 2.45)
            self.assertEqual(af_heart["human"]["character_tags"], [])
            self.assertTrue(tmp_review.exists())
            self.assertIn("../previews/kokoro__af_heart.mp3", tmp_review.read_text(encoding="utf-8"))


if __name__ == "__main__":
    unittest.main()
