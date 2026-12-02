#!/usr/bin/env python3
"""Tests for v10.7: sentence-initial name handling without a demo-tuned word list."""
import os
import subprocess
import sys
import tempfile
import unittest

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
import check_script as cs
from _v13_test_fixture import write_valid_visual_fixture

SCRIPT = os.path.join(HERE, 'check_script.py')


def run(td, narration, dur, ledger, *flags):
    hp = os.path.join(td, '04_demo.html')
    lp = os.path.join(td, 'ledger.md')
    with open(hp, 'w', encoding='utf-8') as f:
        f.write("<script>const SCENES=[{id:0,dur:%s,name:'01',narration:'%s'}];</script>" % (dur, narration))
    with open(lp, 'w', encoding='utf-8') as f:
        f.write(ledger)
    return subprocess.run([sys.executable, SCRIPT, hp, lp, *flags], capture_output=True, text=True)


class TestStarters(unittest.TestCase):
    def test_split_mid_vs_initial(self):
        mid, initial = cs.split_name_candidates('Pelakunya menolak. Blockbuster menolak di Dallas.')
        self.assertEqual(mid, {'Dallas'})
        self.assertEqual(initial, {'Pelakunya', 'Blockbuster'})

    def test_function_starters_are_ignored(self):
        mid, initial = cs.split_name_candidates('Mereka bertemu. Ketika itu Netflix datang.')
        self.assertEqual(initial, set())
        self.assertEqual(mid, {'Netflix'})

    def test_label_mode_counts_every_capitalized_word(self):
        mid, initial = cs.split_name_candidates('Margaret Hamilton', is_sentence=False)
        self.assertEqual(mid, {'Margaret', 'Hamilton'})
        self.assertEqual(initial, set())

    def test_legacy_wrapper_still_includes_initial_names(self):
        names = cs.extract_proper_nouns('Blockbuster menolak. Eagle mendarat di Laut Ketenangan.')
        self.assertTrue({'Blockbuster', 'Eagle', 'Ketenangan'} <= names)

    def test_uncorroborated_initial_word_is_review_only(self):
        ledger = '## 04. Demo\n| Dallas, Netflix | https://example.org/a | terverifikasi |\n'
        with tempfile.TemporaryDirectory() as td:
            write_valid_visual_fixture(td)
            r = run(td, 'Pelakunya mengajukan tawaran di Dallas. Netflix menolak.', '3.5', ledger, '--lang', 'id', '--final')
            self.assertEqual(r.returncode, 0, r.stdout)
            self.assertIn('[review]', r.stdout)
            self.assertIn('Pelakunya', r.stdout)

    def test_corroborated_initial_word_must_be_in_ledger(self):
        ledger = '## 04. Demo\n| Dallas | https://example.org/a | terverifikasi |\n'
        with tempfile.TemporaryDirectory() as td:
            r = run(td, 'Hastings menolak tawaran. Mereka bertemu Hastings di Dallas.', '4.0', ledger, '--final')
            self.assertEqual(r.returncode, 1, r.stdout)
            self.assertIn('Hastings', r.stdout)


if __name__ == '__main__':
    unittest.main()
