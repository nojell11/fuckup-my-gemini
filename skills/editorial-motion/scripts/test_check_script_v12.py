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


if __name__ == '__main__':
    unittest.main()
