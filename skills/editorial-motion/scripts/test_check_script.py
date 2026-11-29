#!/usr/bin/env python3
"""Unit tests for check_script.py (v10.5)."""
import os
import subprocess
import sys
import tempfile
import unittest

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import check_script as cs

SCRIPT_PATH = os.path.join(os.path.dirname(os.path.abspath(__file__)), 'check_script.py')


class TestCheckScript(unittest.TestCase):
    def test_token_in_ledger_punctuation_and_boundaries(self):
        ledger = '72 kb rom, 4 kb ram, alarm 1202, 20 juli 1969, 15, 5.200 gulden, 2010. 450 gulden.'
        self.assertTrue(cs.token_in_ledger('1202', ledger))
        self.assertTrue(cs.token_in_ledger('1969', ledger))
        self.assertTrue(cs.token_in_ledger('15', ledger))
        self.assertTrue(cs.token_in_ledger('5.200', ledger))
        self.assertTrue(cs.token_in_ledger('2010', ledger))
        self.assertFalse(cs.token_in_ledger('200', ledger))
        self.assertFalse(cs.token_in_ledger('50', ledger))
        self.assertFalse(cs.token_in_ledger('201', ledger))

    def test_archival_id_regex(self):
        self.assertIsNotNone(cs.ARCHIVAL_ID_RE.search('TAPE #09-2000'))
        self.assertIsNotNone(cs.ARCHIVAL_ID_RE.search('CLAUSE 21: test'))
        self.assertIsNotNone(cs.ARCHIVAL_ID_RE.search('REF: BB-2000'))
        self.assertIsNotNone(cs.ARCHIVAL_ID_RE.search('DWG NO. 2003100-B'))
        self.assertIsNone(cs.ARCHIVAL_ID_RE.search('PLAY ► CH 03'))

    def test_motive_and_laughter_regex(self):
        self.assertIsNotNone(cs.MOTIVE_LAUGH_RE.search('Blockbuster laughs'))
        self.assertIsNotNone(cs.MOTIVE_LAUGH_RE.search('menolaknya sambil tertawa'))
        self.assertIsNotNone(cs.MOTIVE_LAUGH_RE.search('DEAL REJECTED • "TOO NICHE"'))
        self.assertIsNone(cs.MOTIVE_LAUGH_RE.search('Blockbuster menolak tawaran itu.'))

    def test_ledger_section_strips_heading_and_scopes_demo(self):
        full_ledger = (
            '## 01. tulip\n| 1637 | src | perlu verifikasi |\n\n'
            '## 04. blockbuster vs netflix\n| 2010 | https://sec.gov/example | terverifikasi |\n'
        )
        sec04 = cs.ledger_section(full_ledger, '04_blockbuster_netflix.html')
        self.assertTrue(cs.token_in_ledger('2010', sec04))
        self.assertFalse(cs.token_in_ledger('1637', sec04))
        # Heading words ("blockbuster", "netflix") must NOT count unless present in a table row
        self.assertFalse(cs.token_in_ledger('blockbuster', sec04))

    def test_row_status_and_unverified_detection(self):
        section = '\n'.join([
            '| Teks / Klaim | Sumber | Status |',
            '|---|---|---|',
            '| 2010 | https://example.com/filing (perlu verifikasi arsip) | terverifikasi |',
            '| 2000 | Catatan generik tanpa URL | terverifikasi |',
            '| 9000 | https://example.com/report | perlu verifikasi |',
            '| CH 03 | Properti layar | properti ilustratif |',
        ]).lower()
        bad = cs.find_unverified_rows(section)
        self.assertEqual(len(bad), 2)
        self.assertTrue(any('tanpa url' in r for r in bad))
        self.assertTrue(any('9000' in r for r in bad))

    def test_proper_nouns_sentence_initial_and_mid(self):
        names = cs.extract_proper_nouns('Blockbuster menolak. Eagle mendarat di Laut Ketenangan.')
        self.assertIn('Blockbuster', names)
        self.assertIn('Eagle', names)
        self.assertIn('Ketenangan', names)

    def test_final_gate_strict_summary_fonts_connectors_and_missing_ledger(self):
        with tempfile.TemporaryDirectory() as td:
            html_p = os.path.join(td, '04_demo.html')
            led_p = os.path.join(td, 'ledger.md')
            code = """<script>
const SCENES = [
  { id: 0, dur: 4.0, name: '01', narration: 'Untungnya Blockbuster menolak tawaran 2010. Ternyata Netflix lanjut.' }
];
mountEditorialPreview({
  summary: 'Ringkasan — ditolak sambil tertawa.',
  renderScene(ctx, id) {
    if (id === 0) {
      ctx.font = '900 40px Impact, sans-serif';
      ctx.fillText('ONE TWO THREE FOUR FIVE SIX SEVEN EIGHT NINE TEN ELEVEN TWELVE THIRTEEN', 0, 0);
    }
  }
});
</script>"""
            with open(html_p, 'w', encoding='utf-8') as f:
                f.write(code)
            with open(led_p, 'w', encoding='utf-8') as f:
                f.write('## 04. Demo\n| 2010, Blockbuster, Netflix | https://example.com | terverifikasi |\n')

            # --final without ledger must exit 1
            r_no_led = subprocess.run([sys.executable, SCRIPT_PATH, html_p, '--final'], capture_output=True, text=True)
            self.assertEqual(r_no_led.returncode, 1)

            # --final with verified ledger MUST STILL fail because --final implies --strict
            # and catches em dash/motive in summary, >1 stock connectors, hardcoded ctx.font, and >12 words
            r_final = subprocess.run([sys.executable, SCRIPT_PATH, html_p, led_p, '--lang', 'id', '--final'], capture_output=True, text=True)
            self.assertEqual(r_final.returncode, 1)
            self.assertIn('Em dash found in summary', r_final.stdout)
            self.assertIn('Stock connector cap exceeded', r_final.stdout)
            self.assertIn('Hardcoded ctx.font', r_final.stdout)
            self.assertIn('12-word/frame cap', r_final.stdout)


if __name__ == '__main__':
    unittest.main()
