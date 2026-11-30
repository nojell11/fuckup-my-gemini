#!/usr/bin/env python3
"""Unit tests & --dry-run CLI checks for TUGAS 3 Colab T4 benchmark scripts."""
from __future__ import annotations

import importlib.util
import json
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parent.parent
SCRIPTS_DIR = REPO_ROOT / "voices" / "scripts"
TEST_TEXTS_PATH = REPO_ROOT / "voices" / "audition" / "test_texts.md"
QWEN_SCRIPT = SCRIPTS_DIR / "bench_qwen3_tts.py"
CHATTERBOX_SCRIPT = SCRIPTS_DIR / "bench_chatterbox.py"


def _load_module(name: str, path: Path):
    spec = importlib.util.spec_from_file_location(name, str(path))
    if spec is None or spec.loader is None:
        raise RuntimeError(f"Unable to load module {name} from {path}")
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


class TestT4BenchScripts(unittest.TestCase):
    @classmethod
    def setUpClass(cls) -> None:
        cls.qwen = _load_module("bench_qwen3_tts", QWEN_SCRIPT)
        cls.cbox = _load_module("bench_chatterbox", CHATTERBOX_SCRIPT)

    def test_load_text_a_and_spoken_word_count(self) -> None:
        text_q = self.qwen.load_text_a(TEST_TEXTS_PATH)
        text_c = self.cbox.load_text_a(TEST_TEXTS_PATH)
        self.assertEqual(text_q, text_c)
        self.assertIn("On July twentieth, nineteen sixty-nine", text_q)
        self.assertIn("the A G C", text_q)
        self.assertIn("twelve oh two", text_q)
        self.assertIn("Margaret Hamilton's", text_q)

        wc = self.qwen.count_spoken_words(text_q)
        # 57 whitespace words + 3 hyphenated compounds (sixty-nine, seventy-two, low-priority) = 60 spoken words
        self.assertEqual(wc["whitespace_word_count"], 57)
        self.assertEqual(wc["spoken_word_count"], 60)

    def test_probe_flash_attn_t4_sm75_vs_ampere_sm80(self) -> None:
        t4_env = {
            "torch": {
                "cuda_available": True,
                "gpu_name": "Tesla T4",
                "gpu_compute_capability": [7, 5],
                "gpu_sm": "sm_75",
            },
            "packages": {"flash-attn": "2.7.0"},
        }
        probe_t4 = self.qwen.probe_flash_attn(t4_env)
        self.assertFalse(probe_t4["supported_on_gpu"])
        self.assertFalse(probe_t4["usable"])
        self.assertEqual(probe_t4["recommended_backend"], "sdpa")
        self.assertIn("sm_75", probe_t4["reason"])

        a100_env = {
            "torch": {
                "cuda_available": True,
                "gpu_name": "NVIDIA A100-SXM4-40GB",
                "gpu_compute_capability": [8, 0],
                "gpu_sm": "sm_80",
            },
            "packages": {"flash-attn": "2.7.0"},
        }
        probe_a100 = self.qwen.probe_flash_attn(a100_env)
        self.assertTrue(probe_a100["supported_on_gpu"])
        self.assertTrue(probe_a100["usable"])
        self.assertEqual(probe_a100["recommended_backend"], "flash_attention_2")

        a100_no_fa = {
            "torch": a100_env["torch"],
            "packages": {"flash-attn": "not_installed"},
        }
        probe_a100_no_fa = self.qwen.probe_flash_attn(a100_no_fa)
        self.assertTrue(probe_a100_no_fa["supported_on_gpu"])
        self.assertFalse(probe_a100_no_fa["usable"])
        self.assertEqual(probe_a100_no_fa["recommended_backend"], "sdpa")

    def test_select_torch_dtype_auto(self) -> None:
        t4_env = {"torch": {"cuda_available": True, "gpu_compute_capability": [7, 5]}}
        a100_env = {"torch": {"cuda_available": True, "gpu_compute_capability": [8, 0]}}
        cpu_env = {"torch": {"cuda_available": False, "gpu_compute_capability": None}}
        self.assertEqual(self.qwen.select_torch_dtype_name("auto", t4_env), "bfloat16")
        self.assertEqual(self.qwen.select_torch_dtype_name("auto", a100_env), "bfloat16")
        self.assertEqual(self.qwen.select_torch_dtype_name("auto", cpu_env), "float32")
        self.assertEqual(self.qwen.select_torch_dtype_name("fp16", t4_env), "float16")

    def test_qwen3_pairwise_similarity_and_stability_comparison(self) -> None:
        w1 = self.qwen.generate_synthetic_voice_wave(sr=16000, duration_s=1.0, base_f0_hz=120.0, seed=7, timbre_jitter=0.0)
        identical = [self.qwen.analyze_audio(w1, 16000, 60, compute_speaker_embedding=False) for _ in range(3)]
        sim_ident = self.qwen.compute_pairwise_similarity(identical)
        self.assertTrue(sim_ident["bitwise_identical_all"])
        self.assertGreaterEqual(sim_ident["spectral_cosine_summary"]["mean"], 0.9999)
        self.assertEqual(sim_ident["duration_s_stats"]["std"], 0.0)

        drifted = [
            self.qwen.analyze_audio(
                self.qwen.generate_synthetic_voice_wave(
                    sr=16000, duration_s=1.0 + 0.25 * i, base_f0_hz=110.0 + 35.0 * i, seed=10 + i, timbre_jitter=0.25
                ),
                16000,
                60,
                compute_speaker_embedding=False,
            )
            for i in range(3)
        ]
        sim_drift = self.qwen.compute_pairwise_similarity(drifted)
        self.assertFalse(sim_drift["bitwise_identical_all"])
        self.assertGreater(sim_drift["duration_s_stats"]["std"], 0.0)

        comp = self.qwen._build_stability_comparison(sim_drift, sim_ident)
        self.assertTrue(comp["clone_reuse_more_stable"])
        self.assertGreaterEqual(comp["spectral_cosine_gain_from_clone_reuse"], 0.0)

    def test_chatterbox_pearson_r_and_grid_pacing_summary(self) -> None:
        self.assertEqual(self.cbox.pearson_r([0.3, 0.5, 0.7], [2.0, 2.5, 3.0]), 1.0)
        self.assertEqual(self.cbox.pearson_r([0.3, 0.5, 0.7], [3.0, 2.5, 2.0]), -1.0)

        faster_grid = [
            {"exaggeration": ex, "cfg_weight": cfg, "spoken_wps": 2.0 + cfg, "duration_s": 60.0 / (2.0 + cfg)}
            for ex in (0.3, 0.5, 0.7)
            for cfg in (0.3, 0.5, 0.7)
        ]
        summary_fast = self.cbox.summarize_grid_pacing(faster_grid)
        self.assertEqual(summary_fast["observed_cfg_weight_pacing_trend"], "higher_cfg_faster")
        self.assertEqual(set(summary_fast["by_cfg_weight"].keys()), {"0.3", "0.5", "0.7"})
        self.assertEqual(set(summary_fast["by_exaggeration"].keys()), {"0.3", "0.5", "0.7"})

        slower_grid = [
            {"exaggeration": ex, "cfg_weight": cfg, "spoken_wps": 3.0 - cfg, "duration_s": 60.0 / (3.0 - cfg)}
            for ex in (0.3, 0.5, 0.7)
            for cfg in (0.3, 0.5, 0.7)
        ]
        summary_slow = self.cbox.summarize_grid_pacing(slower_grid)
        self.assertEqual(summary_slow["observed_cfg_weight_pacing_trend"], "higher_cfg_slower")

    def test_bench_qwen3_dry_run_subprocess(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            td_path = Path(td)
            report_path = td_path / "qwen3_t4_report.json"
            wav_dir = td_path / "wavs"
            preview_dir = td_path / "previews"
            res = subprocess.run(
                [
                    sys.executable,
                    str(QWEN_SCRIPT),
                    "--dry-run",
                    "--test-texts",
                    str(TEST_TEXTS_PATH),
                    "--report",
                    str(report_path),
                    "--wav-dir",
                    str(wav_dir),
                    "--preview-dir",
                    str(preview_dir),
                ],
                capture_output=True,
                text=True,
                check=False,
            )
            self.assertEqual(res.returncode, 0, msg=f"stderr={res.stderr}\nstdout={res.stdout}")
            self.assertTrue(report_path.exists())
            data = json.loads(report_path.read_text(encoding="utf-8"))

            self.assertTrue(data["dry_run"])
            self.assertEqual(data["benchmark"], "qwen3_tts_t4")
            self.assertFalse(data["policy_check"]["unauthorized_human_reference_clip_used"])
            self.assertEqual(data["text_a"]["spoken_word_count"], 60)

            models = data["official_metadata"]["models"]
            self.assertEqual(models["custom_voice_06b"]["id"], "Qwen/Qwen3-TTS-12Hz-0.6B-CustomVoice")
            self.assertEqual(models["base_06b"]["id"], "Qwen/Qwen3-TTS-12Hz-0.6B-Base")
            self.assertEqual(models["voice_design_17b"]["id"], "Qwen/Qwen3-TTS-12Hz-1.7B-VoiceDesign")

            native_en = [s["speaker"] for s in data["official_metadata"]["native_english_custom_voice_speakers"]]
            self.assertEqual(native_en, ["Ryan", "Aiden"])

            self.assertEqual(len(data["custom_voice_runs"]), 2)
            self.assertEqual(
                [n["id"] for n in data["voice_design_narrators"]],
                ["calm_authoritative", "warm_narrator", "flat_documentary"],
            )
            self.assertEqual(len(data["reproducibility"]["direct_voice_design"]["runs"]), 3)
            self.assertEqual(len(data["reproducibility"]["design_once_clone_reuse"]["runs"]), 3)
            self.assertIsNotNone(data["reproducibility"]["stability_comparison"])
            self.assertGreaterEqual(len(list(wav_dir.glob("*.wav"))), 5)

    def test_bench_chatterbox_dry_run_subprocess(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            td_path = Path(td)
            report_path = td_path / "chatterbox_t4_report.json"
            wav_dir = td_path / "wavs"
            preview_dir = td_path / "previews"
            res = subprocess.run(
                [
                    sys.executable,
                    str(CHATTERBOX_SCRIPT),
                    "--dry-run",
                    "--test-texts",
                    str(TEST_TEXTS_PATH),
                    "--report",
                    str(report_path),
                    "--wav-dir",
                    str(wav_dir),
                    "--preview-dir",
                    str(preview_dir),
                ],
                capture_output=True,
                text=True,
                check=False,
            )
            self.assertEqual(res.returncode, 0, msg=f"stderr={res.stderr}\nstdout={res.stdout}")
            self.assertTrue(report_path.exists())
            data = json.loads(report_path.read_text(encoding="utf-8"))

            self.assertTrue(data["dry_run"])
            self.assertEqual(data["benchmark"], "chatterbox_t4")
            self.assertTrue(data["policy_check"]["default_voice_only"])
            self.assertFalse(data["policy_check"]["reference_clip_used"])
            self.assertFalse(data["policy_check"]["unauthorized_human_voice_clip"])
            self.assertEqual(data["text_a"]["spoken_word_count"], 60)

            self.assertEqual(len(data["grid_runs"]), 9)
            combos = {(r["exaggeration"], r["cfg_weight"]) for r in data["grid_runs"]}
            expected = {(ex, cfg) for ex in (0.3, 0.5, 0.7) for cfg in (0.3, 0.5, 0.7)}
            self.assertEqual(combos, expected)

            pacing = data["cfg_weight_pacing_analysis"]
            self.assertEqual(set(pacing["by_cfg_weight"].keys()), {"0.3", "0.5", "0.7"})
            self.assertIsNotNone(pacing["pearson_r_cfg_weight_vs_spoken_wps"])
            self.assertEqual(data["baseline_default_run"]["exaggeration"], 0.5)
            self.assertEqual(data["baseline_default_run"]["cfg_weight"], 0.5)

            repro = data["fixed_seed_reproducibility"]
            self.assertEqual(len(repro["runs"]), 3)
            self.assertTrue(repro["similarity"]["bitwise_identical_all"])
            self.assertGreaterEqual(repro["similarity"]["spectral_cosine_summary"]["mean"], 0.9999)
            self.assertEqual(len(list(wav_dir.glob("*.wav"))), 9)

    def test_policy_no_unauthorized_human_reference_clip(self) -> None:
        with self.assertRaises(SystemExit):
            self.cbox.parse_args(["--ref-audio", "someone.wav"])
        with self.assertRaises(SystemExit):
            self.cbox.parse_args(["--audio-prompt", "someone.wav"])

        cbox_src = CHATTERBOX_SCRIPT.read_text(encoding="utf-8")
        self.assertNotIn("audio_prompt_path=", cbox_src)

        with self.assertRaises(SystemExit):
            self.qwen.parse_args(["--ref-audio", "someone.wav"])


if __name__ == "__main__":
    unittest.main()
