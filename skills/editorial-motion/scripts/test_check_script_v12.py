#!/usr/bin/env python3
"""Unit tests for v12 check_script.py upgrades:
- Apostrophe/escape/double-quote/template-literal parsing in parse_scenes
- Default --lang en, English stock connectors, English pacing (2.1-2.8 w/s)
- Bilingual ledger status aliases (verified/needs verification/illustrative prop)
- Measured audio pacing via --timing timing.json (and atempo rejection)
- Channel Bible voice_profile validation (OmniVoice ban + cross-channel uniqueness)
"""
import json
import os
import subprocess
import sys
import tempfile
import unittest

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
import check_script as cs

SCRIPT = os.path.join(HERE, 'check_script.py')


class TestParseScenesStrings(unittest.TestCase):
    def test_parse_scenes_handles_apostrophes_escapes_double_quotes_and_templates(self):
        js = r"""
const SCENES = [
  {
    id: 0, start: 0.0, dur: 4.5,
    name: '01 Apollo\'s Memory',
    narration: 'Apollo\'s computer didn\'t crash when radar data flooded it.',
    words: [{ w: 'Apollo\'s', t0: 0.0, t1: 0.4 }]
  },
  {
    id: 1, start: 4.5, dur: 4.0,
    name: "02 Hamilton's Rules",
    narration: "Margaret Hamilton's team didn't panic; Eagle kept descending."
  },
  {
    id: 2, start: 8.5, dur: 4.0,
    name: `03 Eagle's Landing`,
    narration: `Eagle's engine didn't stop until touchdown on July 20, 1969.`
  }
];
"""
        scenes = cs.parse_scenes(js)
        self.assertEqual(len(scenes), 3)
        self.assertEqual(scenes[0]['narration'], "Apollo's computer didn't crash when radar data flooded it.")
        self.assertEqual(scenes[0]['name'], "01 Apollo's Memory")
        self.assertTrue(scenes[0]['has_words'])
        self.assertEqual(scenes[1]['narration'], "Margaret Hamilton's team didn't panic; Eagle kept descending.")
        self.assertEqual(scenes[2]['narration'], "Eagle's engine didn't stop until touchdown on July 20, 1969.")


class TestEnglishDefaultsAndLedgerAliases(unittest.TestCase):
    def test_bilingual_ledger_statuses(self):
        section = '\n'.join([
            '| Claim | Source | Status |',
            '|---|---|---|',
            '| 1969 | https://nasa.gov/apollo11 | verified |',
            '| 1202 | https://nasa.gov/agc | terverifikasi |',
            '| PLAY | Visual label | illustrative prop |',
            '| CH 03 | Screen label | properti ilustratif |',
            '| 9999 | https://example.com | needs verification |',
            '| 8888 | No URL here | verified |',
        ]).lower()
        bad = cs.find_unverified_rows(section)
        self.assertEqual(len(bad), 2)
        self.assertTrue(any('9999' in r for r in bad))
        self.assertTrue(any('8888' in r for r in bad))

    def test_english_stock_connectors_and_pacing_by_default(self):
        with tempfile.TemporaryDirectory() as td:
            hp = os.path.join(td, '02_apollo.html')
            lp = os.path.join(td, 'ledger.md')
            html = """<script>
const SCENES = [
  { id: 0, dur: 4.0, name: '01', narration: "Interestingly, Apollo's lander carried 72 kilobytes. Turns out radar flooded it." }
];
</script>"""
            with open(hp, 'w', encoding='utf-8') as f:
                f.write(html)
            with open(lp, 'w', encoding='utf-8') as f:
                f.write('## 02. Apollo\n| 72, Apollo | https://nasa.gov/apollo | verified |\n')

            # Default --lang en must catch English stock connectors (>1) AND allow English pacing (11w/4.0s = 2.75 w/s)
            r = subprocess.run([sys.executable, SCRIPT, hp, lp, '--final'], capture_output=True, text=True)
            self.assertEqual(r.returncode, 1, r.stdout)
            self.assertIn('lang=en', r.stdout)
            self.assertIn('Stock connector cap exceeded', r.stdout)
            self.assertNotIn('word rate', r.stdout)

    def test_english_pacing_rejects_too_slow_below_2_1_wps(self):
        with tempfile.TemporaryDirectory() as td:
            hp = os.path.join(td, '02_apollo.html')
            lp = os.path.join(td, 'ledger.md')
            # 7 words / 4.0s = 1.75 w/s (too slow for English 2.1-2.8)
            html = """<script>
const SCENES = [
  { id: 0, dur: 4.0, name: '01', narration: "Apollo's computer held 72 kilobytes of memory." }
];
</script>"""
            with open(hp, 'w', encoding='utf-8') as f:
                f.write(html)
            with open(lp, 'w', encoding='utf-8') as f:
                f.write('## 02. Apollo\n| 72, Apollo | https://nasa.gov/apollo | verified |\n')

            r = subprocess.run([sys.executable, SCRIPT, hp, lp, '--strict'], capture_output=True, text=True)
            self.assertEqual(r.returncode, 1, r.stdout)
            self.assertIn('outside 2.1-2.8', r.stdout)


class TestTimingJsonPacingAndVoiceProfiles(unittest.TestCase):
    def test_timing_json_measured_audio_pacing_and_atempo_rejection(self):
        scenes = [
            {'id': 0, 'dur': 4.6, 'narration': 'The lunar lander carried 72 kilobytes of program memory.'},
        ]
        # Good natural timing: 9 words / 3.8s clip = 2.37 w/s, total 4.15s within [2.5, 6.5]
        good_timing = {
            'time_stretch_applied': False,
            'pacing_bounds_s': {'min': 2.5, 'max': 6.5},
            'scenes': [{'id': 0, 'clip_dur': 3.8, 'breath_pause': 0.35, 'dur': 4.15}],
        }
        warns_ok, lines_ok = cs.check_timing_pacing(scenes, good_timing, lang='en')
        self.assertEqual(warns_ok, [], warns_ok)
        self.assertTrue(any('[timing.json]' in ln for ln in lines_ok))

        # Bad timing: time_stretch_applied=True AND clip too long (7.2s)
        bad_timing = {
            'time_stretch_applied': True,
            'pacing_bounds_s': {'min': 2.5, 'max': 6.5},
            'scenes': [{'id': 0, 'clip_dur': 7.2, 'breath_pause': 0.35, 'dur': 7.55}],
        }
        warns_bad, _ = cs.check_timing_pacing(scenes, bad_timing, lang='en')
        joined = '\n'.join(warns_bad)
        self.assertIn('time_stretch_applied', joined)
        self.assertIn('trim script', joined)

    def test_voice_profile_omnivoice_ban_and_duplicate_channel_rejection(self):
        b_omni = {
            'channel_id': 'bad-ch',
            'voice_profile': {'engine': 'omnivoice', 'voice_id': 'v1', 'speed': 1.0, 'blend': None},
        }
        w_omni = cs.check_channel_bible({'unique_angle': 'ok'}, b_omni)
        self.assertTrue(any('omnivoice' in w.lower() for w in w_omni), w_omni)

        b1 = {
            'channel_id': 'channel-alpha',
            'voice_profile': {'engine': 'kokoro', 'voice_id': 'bm_george', 'speed': 1.0, 'blend': None},
        }
        b2 = {
            'channel_id': 'channel-beta',
            'voice_profile': {'engine': 'kokoro', 'voice_id': 'bm_george', 'speed': 1.0, 'blend': None},
        }
        b3 = {
            'channel_id': 'channel-gamma',
            'voice_profile': {'engine': 'kokoro', 'voice_id': 'am_fenrir', 'speed': 1.0, 'blend': None},
        }
        self.assertEqual(cs.check_voice_profiles_unique([b1, b3]), [])
        dup_warns = cs.check_voice_profiles_unique([b1, b2])
        self.assertEqual(len(dup_warns), 1, dup_warns)
        self.assertIn('channel-alpha', dup_warns[0])
        self.assertIn('channel-beta', dup_warns[0])

    def test_check_timing_pacing_uses_spoken_word_count_and_narration_spoken(self):
        # 1. Explicit spoken_word_count:
        # Display: "Eagle landed July 20, 1969, with 30 seconds left." = 9 display words
        # Spoken:  "Eagle landed July twentieth, nineteen sixty-nine, with thirty seconds left." = 10 spoken words
        # With clip_dur=4.5s: display 9/4.5=2.00 (<2.1 FAIL), spoken 10/4.5=2.22 (OK!)
        scenes_date = [{
            'id': 0,
            'dur': 4.85,
            'narration': 'Eagle landed July 20, 1969, with 30 seconds left.',
            'narration_spoken': 'Eagle landed July twentieth, nineteen sixty-nine, with thirty seconds left.',
        }]
        timing_explicit = {
            'time_stretch_applied': False,
            'pacing_bounds_s': {'min': 2.5, 'max': 6.5},
            'scenes': [{
                'id': 0,
                'spoken_word_count': 10,
                'clip_dur': 4.5,
                'breath_pause': 0.35,
                'dur': 4.85,
            }],
        }
        w1, lines1 = cs.check_timing_pacing(scenes_date, timing_explicit, lang='en')
        self.assertEqual(w1, [], w1)
        self.assertTrue(any('10 spoken w / 4.50s clip' in ln for ln in lines1), lines1)

        # 2. Fallback to timing scene's narration_spoken ("72 KB" / "AGC" expanded):
        # Display: "The AGC held 72 KB of memory." = 7 display words
        # Spoken:  "The A G C held seventy-two kilobytes of memory." = 9 spoken words
        # With clip_dur=3.5s: display 7/3.5=2.00 (<2.1 FAIL), spoken 9/3.5=2.57 (OK!)
        scenes_agc = [{
            'id': 0,
            'dur': 3.85,
            'narration': 'The AGC held 72 KB of memory.',
            'narration_spoken': 'The A G C held seventy-two kilobytes of memory.',
        }]
        timing_ts_spoken = {
            'time_stretch_applied': False,
            'pacing_bounds_s': {'min': 2.5, 'max': 6.5},
            'scenes': [{
                'id': 0,
                'narration_spoken': 'The A G C held seventy-two kilobytes of memory.',
                'clip_dur': 3.5,
                'breath_pause': 0.35,
                'dur': 3.85,
            }],
        }
        w2, lines2 = cs.check_timing_pacing(scenes_agc, timing_ts_spoken, lang='en')
        self.assertEqual(w2, [], w2)
        self.assertTrue(any('9 spoken w / 3.50s clip' in ln for ln in lines2), lines2)

        # 3. Fallback to scene's narration_spoken when timing.json omits both spoken_word_count and narration_spoken:
        timing_sc_fallback = {
            'time_stretch_applied': False,
            'pacing_bounds_s': {'min': 2.5, 'max': 6.5},
            'scenes': [{
                'id': 0,
                'clip_dur': 3.5,
                'breath_pause': 0.35,
                'dur': 3.85,
            }],
        }
        w3, lines3 = cs.check_timing_pacing(scenes_agc, timing_sc_fallback, lang='en')
        self.assertEqual(w3, [], w3)
        self.assertTrue(any('9 spoken w / 3.50s clip' in ln for ln in lines3), lines3)

        # 4. Out-of-range rate warning clearly prints spoken word count:
        timing_too_fast = {
            'time_stretch_applied': False,
            'pacing_bounds_s': {'min': 2.5, 'max': 6.5},
            'scenes': [{
                'id': 0,
                'spoken_word_count': 9,
                'clip_dur': 2.5,
                'breath_pause': 0.35,
                'dur': 2.85,
            }],
        }
        w4, _ = cs.check_timing_pacing(scenes_agc, timing_too_fast, lang='en')
        self.assertTrue(any('9 spoken w / 2.50s clip' in w for w in w4), w4)

    def test_check_timing_pacing_surfaces_alignment_warnings(self):
        scenes = [{
            'id': 0,
            'dur': 3.85,
            'narration': 'The AGC held 72 KB of memory.',
            'narration_spoken': 'The A G C held seventy-two kilobytes of memory.',
        }]
        # Top-level alignment_warnings (both string and dict forms)
        timing_top_warn = {
            'time_stretch_applied': False,
            'pacing_bounds_s': {'min': 2.5, 'max': 6.5},
            'alignment_warnings': [
                'Scene 0: anchor "1202" unmatched in Whisper transcript',
                {'scene_id': 0, 'word': 'Radar', 'message': 'Scene 0: unmatched script word "Radar"'},
            ],
            'scenes': [{
                'id': 0,
                'spoken_word_count': 9,
                'clip_dur': 3.5,
                'breath_pause': 0.35,
                'dur': 3.85,
            }],
        }
        warns_top, _ = cs.check_timing_pacing(scenes, timing_top_warn, lang='en')
        joined_top = '\n'.join(warns_top)
        self.assertIn('1202', joined_top)
        self.assertIn('Radar', joined_top)

        # Per-scene unmatched_words / unresolved anchors fallback when top-level alignment_warnings is absent
        timing_scene_warn = {
            'time_stretch_applied': False,
            'pacing_bounds_s': {'min': 2.5, 'max': 6.5},
            'scenes': [{
                'id': 0,
                'spoken_word_count': 9,
                'clip_dur': 3.5,
                'breath_pause': 0.35,
                'dur': 3.85,
                'unmatched_words': ['kilobytes'],
                'anchors': {'72': {'word': '72', 't0': None, 't1': None, 't_in': None, 'matched': False}},
            }],
        }
        warns_sc, _ = cs.check_timing_pacing(scenes, timing_scene_warn, lang='en')
        joined_sc = '\n'.join(warns_sc)
        self.assertIn('kilobytes', joined_sc)
        self.assertIn('unresolved anchors', joined_sc)
        self.assertIn('72', joined_sc)

    def test_cli_script_json_with_timing_json_spoken_and_alignment_warnings(self):
        with tempfile.TemporaryDirectory() as td:
            sp = os.path.join(td, '02_apollo.script.json')
            lp = os.path.join(td, 'ledger.md')
            tp_ok = os.path.join(td, 'timing_ok.json')
            tp_warn = os.path.join(td, 'timing_warn.json')

            script_payload = {
                'scenes': [{
                    'id': 0,
                    'dur': 3.85,
                    'name': '01 AGC',
                    'narration': 'The AGC held 72 KB of memory.',
                    'narration_spoken': 'The A G C held seventy-two kilobytes of memory.',
                }]
            }
            with open(sp, 'w', encoding='utf-8') as f:
                json.dump(script_payload, f)
            with open(lp, 'w', encoding='utf-8') as f:
                f.write('## 02. Apollo\n| 72, AGC, KB | https://nasa.gov/agc | verified |\n')

            timing_ok = {
                'time_stretch_applied': False,
                'pacing_bounds_s': {'min': 2.5, 'max': 6.5},
                'alignment_warnings': [],
                'scenes': [{
                    'id': 0,
                    'clip_dur': 3.5,
                    'breath_pause': 0.35,
                    'dur': 3.85,
                }],
            }
            with open(tp_ok, 'w', encoding='utf-8') as f:
                json.dump(timing_ok, f)

            r_ok = subprocess.run(
                [sys.executable, SCRIPT, sp, lp, '--timing', tp_ok, '--strict'],
                capture_output=True, text=True,
            )
            self.assertEqual(r_ok.returncode, 0, r_ok.stdout)
            self.assertIn('9 spoken w / 3.50s clip', r_ok.stdout)

            timing_bad = dict(
                timing_ok,
                alignment_warnings=['Scene 0: unresolved anchor "72"'],
            )
            with open(tp_warn, 'w', encoding='utf-8') as f:
                json.dump(timing_bad, f)

            r_bad = subprocess.run(
                [sys.executable, SCRIPT, sp, lp, '--timing', tp_warn, '--strict'],
                capture_output=True, text=True,
            )
            self.assertEqual(r_bad.returncode, 1, r_bad.stdout)
            self.assertIn('unresolved anchor', r_bad.stdout)

    def test_parse_scenes_captures_narration_spoken(self):
        js = r"""
const SCENES = [
  {
    id: 0, start: 0.0, dur: 4.5,
    name: '01 AGC',
    narration: 'The AGC held 72 KB of memory.',
    narration_spoken: 'The A G C held seventy-two kilobytes of memory.'
  },
  {
    id: 1, start: 4.5, dur: 4.0,
    name: '02 Plain',
    narration: 'Radar data flooded the executive queue.'
  }
];
"""
        scenes = cs.parse_scenes(js)
        self.assertEqual(len(scenes), 2)
        self.assertEqual(scenes[0]['narration_spoken'], 'The A G C held seventy-two kilobytes of memory.')
        self.assertEqual(scenes[1]['narration_spoken'], '')


class TestAlignTtsSpokenAndWhisperAlignment(unittest.TestCase):
    def test_align_tts_narration_spoken_pacing_calculation(self):
        import align_tts as at

        # Display = 9 words, Spoken = 10 words; clip_dur = 4.5s -> 10/4.5 = 2.22 w/s (OK), vs display 9/4.5 = 2.00 (<2.1)
        scenes = [{
            'id': 0,
            'start': 0.0,
            'clip_dur': 4.5,
            'breath_pause': 0.35,
            'dur': 4.85,
            'planned_dur': 4.85,
            'narration': 'Eagle landed July 20, 1969, with 30 seconds left.',
            'narration_spoken': 'Eagle landed July twentieth, nineteen sixty-nine, with thirty seconds left.',
        }]
        warns = at.evaluate_pacing(scenes, lang='en')
        self.assertEqual(warns, [], warns)
        self.assertEqual(scenes[0]['word_count'], 9)
        self.assertEqual(scenes[0]['spoken_word_count'], 10)
        self.assertEqual(scenes[0]['actual_wps'], 2.22)

        # Dry-run estimation also uses narration_spoken token count (10 / 2.45 = 4.082s, not 9 / 2.45 = 3.673s)
        dry_scenes, _ = at.estimate_scenes_and_words_dry_run([{
            'id': 0,
            'narration': 'Eagle landed July 20, 1969, with 30 seconds left.',
            'narration_spoken': 'Eagle landed July twentieth, nineteen sixty-nine, with thirty seconds left.',
        }], lang='en', breath_pause=0.35)
        self.assertAlmostEqual(dry_scenes[0]['clip_dur'], round(10 / 2.45, 3), places=3)

        # Out-of-range pacing warning reports spoken_word_count and spoken wording
        fast_scenes = [{
            'id': 1,
            'start': 0.0,
            'clip_dur': 2.5,
            'breath_pause': 0.35,
            'dur': 2.85,
            'planned_dur': 2.85,
            'narration': 'The AGC held 72 KB of memory.',
            'narration_spoken': 'The A G C held seventy-two kilobytes of memory.',
        }]
        fast_warns = at.evaluate_pacing(fast_scenes, lang='en')
        rate_warns = [w for w in fast_warns if w.get('severity') == 'rate_out_of_range']
        self.assertEqual(len(rate_warns), 1, fast_warns)
        self.assertEqual(rate_warns[0]['spoken_word_count'], 9)
        self.assertIn('9 spoken w / 2.50s', rate_warns[0]['message'])

    def test_align_whisper_to_script_tolerates_mishears_and_uses_script_anchor(self):
        import align_tts as at

        script_scenes = [
            {
                'id': 0,
                'start': 0.0,
                'dur': 4.5,
                'narration': 'Lander carried 72 KB. Alarm 1202.',
                'narration_spoken': 'Lander carried seventy-two kilobytes. Alarm twelve oh two.',
                'anchors': ['72', '1202'],
            },
            {
                'id': 3,
                'start': 14.0,
                'dur': 4.5,
                'narration': 'The AGC restarted, and Eagle kept firing its descent engine.',
                'narration_spoken': 'The A G C restarted, and Eagle kept firing its descent engine.',
                'anchors': ['restarted', 'Eagle'],
            },
        ]
        whisper_words = [
            {'w': 'Lander', 't0': 0.10, 't1': 0.40},
            {'w': 'carried', 't0': 0.45, 't1': 0.80},
            {'w': '72', 't0': 0.85, 't1': 1.35},
            {'w': 'kilobita', 't0': 1.40, 't1': 1.95},
            {'w': 'Alarm', 't0': 2.10, 't1': 2.50},
            {'w': '12002', 't0': 2.55, 't1': 3.20},
            {'w': 'Though', 't0': 14.05, 't1': 14.42},
            {'w': 'restarted', 't0': 14.48, 't1': 15.02},
            {'w': 'and', 't0': 15.06, 't1': 15.22},
            {'w': 'Eagle', 't0': 15.25, 't1': 15.65},
            {'w': 'kept', 't0': 15.68, 't1': 15.95},
            {'w': 'firing', 't0': 15.98, 't1': 16.34},
            {'w': 'its', 't0': 16.36, 't1': 16.52},
            {'w': 'descent', 't0': 16.55, 't1': 16.95},
            {'w': 'engine.', 't0': 16.98, 't1': 17.45},
        ]

        aligned_scenes, _aligned_words, _align_warns = at.align_whisper_to_script(script_scenes, whisper_words)
        sc0, sc3 = aligned_scenes[0], aligned_scenes[1]

        self.assertTrue(sc0['anchors']['72']['matched'])
        self.assertAlmostEqual(sc0['anchors']['72']['t0'], 0.85, places=3)
        self.assertAlmostEqual(sc0['anchors']['72']['t_in'], 0.80, places=3)
        self.assertTrue(sc0['anchors']['1202']['matched'])
        self.assertEqual(sc0['anchors']['1202']['word'], '1202')
        self.assertAlmostEqual(sc0['anchors']['1202']['t0'], 2.55, places=3)
        self.assertAlmostEqual(sc0['anchors']['1202']['t_in'], 2.50, places=3)
        self.assertNotEqual(sc0['anchorWord'], '12002')

        self.assertNotEqual(sc3['anchorWord'], 'Though')
        self.assertEqual(sc3['anchorWord'], 'Eagle')
        self.assertAlmostEqual(sc3['t_anchor'], 15.25, places=3)
        self.assertAlmostEqual(sc3['t_in'], 15.20, places=3)
        self.assertTrue(all(w['w'] != 'Though' for w in sc3['words']))
        self.assertTrue(sc3['anchors']['restarted']['matched'])
        self.assertAlmostEqual(sc3['anchors']['restarted']['t0'], 14.48, places=3)
        self.assertTrue(sc3['anchors']['Eagle']['matched'])
        self.assertAlmostEqual(sc3['anchors']['Eagle']['t0'], 15.25, places=3)

    def test_align_whisper_to_script_unmatched_word_warns_with_null_timestamp(self):
        import align_tts as at

        script_scenes = [{
            'id': 0,
            'start': 0.0,
            'dur': 3.5,
            'clip_dur': 3.15,
            'breath_pause': 0.35,
            'narration': 'Eagle landed safely.',
            'narration_spoken': 'Eagle landed safely.',
            'anchors': ['Eagle', 'Houston'],
        }]
        whisper_words = [
            {'w': 'Eagle', 't0': 0.20, 't1': 0.60},
            {'w': 'safely.', 't0': 1.00, 't1': 1.50},
        ]

        aligned_scenes, _aligned_words, align_warns = at.align_whisper_to_script(script_scenes, whisper_words)
        sc0 = aligned_scenes[0]

        by_w = {w['w']: w for w in sc0['words']}
        self.assertFalse(by_w['landed']['matched'])
        self.assertIsNone(by_w['landed']['t0'])
        self.assertIsNone(by_w['landed']['t1'])
        self.assertIsNone(by_w['landed']['whisper_w'])
        self.assertIn('landed', sc0['unmatched_words'])

        self.assertFalse(sc0['anchors']['Houston']['matched'])
        self.assertIsNone(sc0['anchors']['Houston']['t0'])
        self.assertIsNone(sc0['anchors']['Houston']['t_in'])

        severities = {w['severity'] for w in align_warns}
        self.assertIn('unmatched_words', severities)
        self.assertIn('unmatched_anchor', severities)

        timing_payload = {
            'time_stretch_applied': False,
            'pacing_bounds_s': {'min': 2.5, 'max': 6.5},
            'alignment_warnings': align_warns,
            'scenes': aligned_scenes,
        }
        cs_warns, _ = cs.check_timing_pacing(script_scenes, timing_payload, lang='en')
        joined = '\n'.join(cs_warns)
        self.assertIn('landed', joined)
        self.assertIn('Houston', joined)


if __name__ == '__main__':
    unittest.main()
