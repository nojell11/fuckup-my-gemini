#!/usr/bin/env python3
"""Tests for the v10.6 gap fixes: fail-closed ledger scoping and ALL-CAPS canvas names."""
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
NARR = 'Tahun 2010 Blockbuster mengajukan kebangkrutan di Dallas.'
LEDGER = (
    '## 04. Demo\n'
    '| 2010, Blockbuster, Dallas | https://example.org/a | terverifikasi |\n'
)


def html(extra=''):
    return ("<script>const SCENES=[{id:0,dur:3.0,name:'01',narration:'%s'}];%s</script>"
            % (NARR, extra))


def run(td, name, body, ledger, *flags):
    hp = os.path.join(td, name)
    lp = os.path.join(td, 'ledger.md')
    with open(hp, 'w', encoding='utf-8') as f:
        f.write(body)
    with open(lp, 'w', encoding='utf-8') as f:
        f.write(ledger)
    return subprocess.run([sys.executable, SCRIPT, hp, lp, *flags], capture_output=True, text=True)


class TestGaps(unittest.TestCase):
    def test_ledger_section_fails_closed(self):
        led = '## 01. a\n| 1637 | x | y |\n## 04. b\n| 2010 | x | y |\n'
        self.assertIsNone(cs.ledger_section(led, '06_new.html'))
        self.assertIsNone(cs.ledger_section(led, 'demo.html'))
        self.assertIn('2010', cs.ledger_section(led, '04_b.html'))

    def test_uppercase_words(self):
        self.assertEqual(cs.extract_uppercase_words('REED HASTINGS \u2022 DALLAS \u2022 SEP 2000'),
                         {'reed', 'hastings', 'dallas'})
        self.assertEqual(cs.extract_uppercase_words('PLAY \u25ba REC'), set())
        self.assertEqual(cs.extract_uppercase_words('Margaret Hamilton'), set())

    def test_final_blocks_demo_without_section(self):
        with tempfile.TemporaryDirectory() as td:
            r = run(td, '06_demo.html', html(), LEDGER, '--final')
            self.assertEqual(r.returncode, 1)
            self.assertIn('section', r.stdout)

    def test_final_blocks_unledgered_uppercase_name(self):
        extra = "drawTapeReveal(ctx, 'JOHN ANTIOCO', 1, 2);"
        with tempfile.TemporaryDirectory() as td:
            r = run(td, '04_demo.html', html(extra), LEDGER, '--final')
            self.assertEqual(r.returncode, 1)
            self.assertIn('antioco', r.stdout)

    def test_control_clean_demo_passes_final(self):
        with tempfile.TemporaryDirectory() as td:
            write_valid_visual_fixture(td)
            r = run(td, '04_demo.html', html(), LEDGER, '--final')
            self.assertEqual(r.returncode, 0, r.stdout)
            self.assertIn('VISUAL GATE: PASS', r.stdout)


if __name__ == '__main__':
    unittest.main()
