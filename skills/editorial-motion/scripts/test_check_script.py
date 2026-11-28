#!/usr/bin/env python3
"""Unit tests for check_script.py (v10.4)."""
import os
import subprocess
import sys
import tempfile
import unittest

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import check_script as cs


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

    def test_ledger_section_scoping(self):
        full_ledger = (
            '## 01. tulip\n| 1637 | src | perlu verifikasi |\n\n'
            '## 04. blockbuster\n| 2010 | src | perlu verifikasi |\n'
        )
        sec04 = cs.ledger_section(full_ledger, '04_blockbuster_netflix.html')
        self.assertTrue(cs.token_in_ledger('2010', sec04))
        self.assertFalse(cs.token_in_ledger('1637', sec04))

    def test_final_flag_blocks_unverified_ledger(self):
        script_path = os.path.join(os.path.dirname(os.path.abspath(__file__)), 'check_script.py')
        with tempfile.TemporaryDirectory() as td:
            html_p = os.path.join(td, '04_demo.html')
            led_p = os.path.join(td, 'ledger.md')
            open(html_p, 'w', encoding='utf-8').write(
                "<script>const SCENES=[{id:0,dur:4.0,name:'01',narration:'Tahun 2010 Blockbuster mengajukan kebangkrutan di Dallas.'}];</script>"
            )
            open(led_p, 'w', encoding='utf-8').write(
                "## 04. Demo\n| 2010, Blockbuster, Dallas | sumber | perlu verifikasi |\n"
            )
            r_warn = subprocess.run([sys.executable, script_path, html_p, led_p], capture_output=True, text=True)
            self.assertEqual(r_warn.returncode, 0)
            r_final = subprocess.run([sys.executable, script_path, html_p, led_p, '--final'], capture_output=True, text=True)
            self.assertEqual(r_final.returncode, 1)
            self.assertIn('perlu verifikasi', r_final.stdout)


if __name__ == '__main__':
    unittest.main()
