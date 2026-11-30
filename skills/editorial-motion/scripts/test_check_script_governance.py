#!/usr/bin/env python3
"""Unit tests for v11.0 Channel Bible and Video Ledger Originality Governance."""
import json
import os
import subprocess
import sys
import tempfile
import unittest

HERE = os.path.dirname(os.path.abspath(__file__))
REPO_ROOT = os.path.abspath(os.path.join(HERE, '..', '..', '..'))
sys.path.insert(0, HERE)
import check_script as cs

SCRIPT = os.path.join(HERE, 'check_script.py')

SAMPLE_BIBLE = {
    'channel_id': 'arsip-fakta-id',
    'niche': 'Dokumenter sejarah & teknologi Indonesia',
    'voice_persona': 'Reporter dokumenter lugas',
    'allowed_structures': [
        'price-escalation-crash',
        'technical-failure-recovery',
        'mystery-reconstruction',
        'business-versus-timeline',
        'cosmic-artifact-journey',
    ],
    'palette': {
        'archival-cream-crimson': {'bg': '#F2EBDC', 'ink': '#1C1917', 'accents': ['#DC2626']},
        'blueprint-navy-cyan': {'bg': '#070D19', 'ink': '#F8FAFC', 'accents': ['#38BDF8']},
        'monochrome-sepia-gold': {'bg': '#090908', 'ink': '#F8F4E8', 'accents': ['#FACC15']},
        'cobalt-halftone-red': {'bg': '#0B3BE6', 'ink': '#FFFFFF', 'accents': ['#DC2626']},
        'cosmos-obsidian-gold': {'bg': '#02040A', 'ink': '#FCF9F2', 'accents': ['#FDE047']},
    },
    'font_sets': ['set-a-grotesque-serif', 'set-b-slab-mono', 'set-c-condensed-script'],
    'allowed_k_codes': [
        'K01', 'K02', 'K03', 'K04', 'K05', 'K06', 'K07', 'K08', 'K10',
        'K11', 'K12', 'K14', 'K15', 'K16', 'K17', 'K18', 'K19', 'K21',
        'K24', 'K25', 'K27', 'K28',
    ],
    'allowed_t_codes': [
        'T01', 'T03', 'T05', 'T11', 'T12', 'T13', 'T16', 'T20',
        'T23', 'T25', 'T26', 'T27', 'T29', 'T30', 'T31', 'T36', 'T37',
    ],
    'banned_patterns': [
        r'\bbukan\s+sekadar\b',
        r'\bmengubah\s+segalanya\b',
        r'\btahukah\s+kamu\b',
    ],
    'lookback_n': 3,
}

SAMPLE_LEDGER = [
    {
        'video_id': '01_tulip_mania',
        'date': '2026-11-24',
        'topic': 'Tulip Mania 1637',
        'unique_angle': 'Skala harga umbi Semper Augustus melawan barang nyata hingga Mei 1637.',
        'hook_type': 'concrete_question',
        'structure': 'price-escalation-crash',
        'font_set': 'set-a-grotesque-serif',
        'palette': 'archival-cream-crimson',
        'k_codes': ['K28', 'K21', 'K05', 'K07', 'K25', 'K04', 'K02'],
        't_codes': ['T20', 'T03', 'T13', 'T01'],
    },
    {
        'video_id': '02_apollo_11_code',
        'date': '2026-11-25',
        'topic': 'Apollo 11 Alarm 1202',
        'unique_angle': 'Prioritas Executive AGC membuang tugas radar saat pendaratan 1969.',
        'hook_type': 'stark_number',
        'structure': 'technical-failure-recovery',
        'font_set': 'set-b-slab-mono',
        'palette': 'blueprint-navy-cyan',
        'k_codes': ['K16', 'K14', 'K15', 'K10', 'K02'],
        't_codes': ['T37', 'T25', 'T05', 'T11'],
    },
    {
        'video_id': '03_mona_lisa_heist',
        'date': '2026-11-26',
        'topic': 'Pencurian Mona Lisa 1911',
        'unique_angle': 'Jeda 28 jam dan rute tangga dinas Vincenzo Peruggia di Louvre.',
        'hook_type': 'physical_object',
        'structure': 'mystery-reconstruction',
        'font_set': 'set-a-grotesque-serif',
        'palette': 'monochrome-sepia-gold',
        'k_codes': ['K01', 'K18', 'K27', 'K19', 'K06'],
        't_codes': ['T03', 'T12', 'T27', 'T26'],
    },
]


class TestChannelBibleGovernance(unittest.TestCase):
    def test_clean_entry_passes_channel_bible(self):
        entry = {
            'video_id': '04_blockbuster_netflix',
            'unique_angle': 'Model bisnis denda telat Blockbuster melawan DVD-by-mail Netflix.',
            'structure': 'business-versus-timeline',
            'font_set': 'set-c-condensed-script',
            'palette': 'cobalt-halftone-red',
            'k_codes': ['K05', 'K21', 'K08', 'K03', 'K25'],
            't_codes': ['T36', 'T16', 'T29', 'T01'],
        }
        warns = cs.check_channel_bible(
            entry,
            SAMPLE_BIBLE,
            texts=['Awal 2000 di Dallas, Netflix menawarkan perusahaannya ke Blockbuster.'],
        )
        self.assertEqual(warns, [])

    def test_catches_missing_unique_angle(self):
        entry = dict(SAMPLE_LEDGER[0], unique_angle='   ')
        warns = cs.check_channel_bible(entry, SAMPLE_BIBLE)
        self.assertTrue(any('unique_angle' in w for w in warns), warns)

    def test_catches_disallowed_structure_and_kt_codes(self):
        entry = {
            'video_id': '06_bad',
            'unique_angle': 'Angle unik terverifikasi.',
            'structure': 'generic-listicle',
            'font_set': 'set-z-comic-sans',
            'palette': 'neon-rainbow',
            'k_codes': ['K01', 'K22', 'K29'],
            't_codes': ['T01', 'T33', 'T38'],
        }
        warns = cs.check_channel_bible(entry, SAMPLE_BIBLE)
        joined = '\n'.join(warns)
        self.assertIn('generic-listicle', joined)
        self.assertIn('set-z-comic-sans', joined)
        self.assertIn('neon-rainbow', joined)
        self.assertIn('K22', joined)
        self.assertIn('K29', joined)
        self.assertIn('T33', joined)
        self.assertIn('T38', joined)

    def test_catches_banned_patterns_in_narration_and_canvas(self):
        entry = dict(SAMPLE_LEDGER[1])
        warns = cs.check_channel_bible(
            entry,
            SAMPLE_BIBLE,
            texts=[
                'Tahukah kamu kode ini bukan sekadar baris biasa?',
                'MENGUBAH SEGALANYA 1969',
            ],
        )
        self.assertEqual(len(warns), 3, warns)


class TestVideoOriginalityGovernance(unittest.TestCase):
    def test_distinct_new_video_passes_originality(self):
        new_vid = {
            'video_id': '04_blockbuster_netflix',
            'unique_angle': 'Model bisnis denda telat Blockbuster melawan Netflix.',
            'hook_type': 'event_date_place',
            'structure': 'business-versus-timeline',
            'font_set': 'set-c-condensed-script',
            'palette': 'cobalt-halftone-red',
            'k_codes': ['K05', 'K21', 'K08', 'K03', 'K25'],
            't_codes': ['T36', 'T16', 'T29', 'T01'],
        }
        warns = cs.check_video_originality(new_vid, SAMPLE_LEDGER, lookback=3)
        self.assertEqual(warns, [])

    def test_catches_immediate_repeated_hook_and_palette(self):
        new_vid = {
            'video_id': '04_repeat',
            'hook_type': 'physical_object',        # repeats 03_mona_lisa_heist
            'structure': 'cosmic-artifact-journey',
            'font_set': 'set-c-condensed-script',
            'palette': 'monochrome-sepia-gold',    # repeats 03_mona_lisa_heist
            'k_codes': ['K17', 'K12', 'K11'],
            't_codes': ['T23', 'T31', 'T30'],
        }
        warns = cs.check_video_originality(new_vid, SAMPLE_LEDGER, lookback=3)
        joined = '\n'.join(warns)
        self.assertIn('hook_type', joined)
        self.assertIn('palette', joined)

    def test_non_immediate_hook_and_palette_do_not_warn(self):
        # Reusing 01_tulip_mania's hook_type & palette after 02 and 03 is allowed (only immediate prev blocked)
        new_vid = {
            'video_id': '04_fresh_structure',
            'hook_type': 'concrete_question',
            'structure': 'cosmic-artifact-journey',
            'font_set': 'set-c-condensed-script',
            'palette': 'archival-cream-crimson',
            'k_codes': ['K17', 'K12', 'K11'],
            't_codes': ['T23', 'T31', 'T30'],
        }
        warns = cs.check_video_originality(new_vid, SAMPLE_LEDGER, lookback=3)
        self.assertEqual(warns, [])

    def test_catches_repeated_structure_font_pair_within_lookback(self):
        new_vid = {
            'video_id': '04_pair_repeat',
            'hook_type': 'event_date_place',
            'structure': 'price-escalation-crash',   # matches 01_tulip_mania within lookback=3
            'font_set': 'set-a-grotesque-serif',     # matches 01_tulip_mania within lookback=3
            'palette': 'cobalt-halftone-red',
            'k_codes': ['K17', 'K12', 'K11'],
            't_codes': ['T23', 'T31', 'T30'],
        }
        warns = cs.check_video_originality(new_vid, SAMPLE_LEDGER, lookback=3)
        self.assertTrue(any('(structure, font_set)' in w for w in warns), warns)

        # Outside lookback=2, 01_tulip_mania is no longer in window
        warns_lb2 = cs.check_video_originality(new_vid, SAMPLE_LEDGER, lookback=2)
        self.assertEqual(warns_lb2, [])

    def test_catches_high_kt_jaccard_overlap(self):
        # 4 of 5 K-codes shared with 02_apollo_11_code -> Jaccard 4/5 = 0.80 >= 0.75
        # 3 of 4 T-codes shared with 02_apollo_11_code -> Jaccard 3/4 = 0.75 >= 0.75
        new_vid = {
            'video_id': '04_kt_clone',
            'hook_type': 'event_date_place',
            'structure': 'cosmic-artifact-journey',
            'font_set': 'set-c-condensed-script',
            'palette': 'cobalt-halftone-red',
            'k_codes': ['K16', 'K14', 'K15', 'K10'],
            't_codes': ['T37', 'T25', 'T05'],
        }
        warns = cs.check_video_originality(new_vid, SAMPLE_LEDGER, lookback=3)
        joined = '\n'.join(warns)
        self.assertIn('k_codes Jaccard', joined)
        self.assertIn('t_codes Jaccard', joined)

    def test_excludes_self_by_video_id_chronologically(self):
        # Checking an existing entry in the ledger must NOT compare against itself or later entries
        for entry in SAMPLE_LEDGER:
            self.assertEqual(cs.check_video_originality(entry, SAMPLE_LEDGER, lookback=3), [])

    def test_real_channels_files_pass_governance(self):
        bible_path = os.path.join(REPO_ROOT, 'skills', 'editorial-motion', 'templates', 'channel_bible.template.json')
        ledger_path = os.path.join(REPO_ROOT, 'skills', 'editorial-motion', 'templates', 'video_ledger.template.json')
        if not (os.path.exists(bible_path) and os.path.exists(ledger_path)):
            self.skipTest('template channel files not present in this checkout')
        with open(bible_path, encoding='utf-8') as bf:
            bible = json.load(bf)
        with open(ledger_path, encoding='utf-8') as lf:
            entries = cs.load_ledger_entries(json.load(lf))
        self.assertEqual(len(entries), 5)
        lookback = bible.get('lookback_n', 3)
        for entry in entries:
            self.assertEqual(cs.check_channel_bible(entry, bible), [], entry['video_id'])
            self.assertEqual(cs.check_video_originality(entry, entries, lookback=lookback), [], entry['video_id'])


class TestGovernanceCLI(unittest.TestCase):
    def test_cli_pass_and_fail_with_bible_and_video_ledger(self):
        with tempfile.TemporaryDirectory() as td:
            html_p = os.path.join(td, '04_blockbuster_netflix.html')
            led_md = os.path.join(td, 'ledger.md')
            bible_p = os.path.join(td, 'bible.json')
            vled_p = os.path.join(td, 'video_ledger.json')
            meta_bad_p = os.path.join(td, 'bad_meta.json')

            html_clean = (
                "<script>"
                "const SCENES=[{id:0,dur:3.5,name:'01',"
                "narration:'Awal 2000 di Dallas, Netflix menawarkan perusahaannya ke Blockbuster.'}];"
                "</script>"
            )
            with open(html_p, 'w', encoding='utf-8') as f:
                f.write(html_clean)
            with open(led_md, 'w', encoding='utf-8') as f:
                f.write('## 04. Demo\n| 2000, Dallas, Netflix, Blockbuster | https://example.org | terverifikasi |\n')
            with open(bible_p, 'w', encoding='utf-8') as f:
                json.dump(SAMPLE_BIBLE, f)

            full_ledger = {
                'channel_id': 'arsip-fakta-id',
                'videos': SAMPLE_LEDGER + [{
                    'video_id': '04_blockbuster_netflix',
                    'date': '2026-11-27',
                    'topic': 'Blockbuster vs Netflix',
                    'unique_angle': 'Denda telat Blockbuster melawan DVD-by-mail Netflix.',
                    'hook_type': 'event_date_place',
                    'structure': 'business-versus-timeline',
                    'font_set': 'set-c-condensed-script',
                    'palette': 'cobalt-halftone-red',
                    'k_codes': ['K05', 'K21', 'K08', 'K03', 'K25'],
                    't_codes': ['T36', 'T16', 'T29', 'T01'],
                }],
            }
            with open(vled_p, 'w', encoding='utf-8') as f:
                json.dump(full_ledger, f)

            # 1. Clean demo auto-matched by filename stem passes --strict
            r_ok = subprocess.run(
                [sys.executable, SCRIPT, html_p, led_md,
                 '--channel-bible', bible_p, '--video-ledger', vled_p, '--strict'],
                capture_output=True, text=True,
            )
            self.assertEqual(r_ok.returncode, 0, r_ok.stdout)
            self.assertIn('v11.0', r_ok.stdout)

            # 2. Bad meta with repeated hook/palette + missing unique_angle fails --strict
            bad_meta = {
                'video_id': '05_clone',
                'unique_angle': '',
                'hook_type': 'event_date_place',
                'structure': 'unknown-template',
                'font_set': 'set-c-condensed-script',
                'palette': 'cobalt-halftone-red',
                'k_codes': ['K05', 'K21', 'K08', 'K03', 'K25'],
                't_codes': ['T36', 'T16', 'T29', 'T01'],
            }
            with open(meta_bad_p, 'w', encoding='utf-8') as f:
                json.dump(bad_meta, f)

            r_bad = subprocess.run(
                [sys.executable, SCRIPT, html_p, led_md,
                 '--channel-bible', bible_p, '--video-ledger', vled_p,
                 '--video-meta', meta_bad_p, '--strict'],
                capture_output=True, text=True,
            )
            self.assertEqual(r_bad.returncode, 1, r_bad.stdout)
            self.assertIn('unique_angle', r_bad.stdout)
            self.assertIn('unknown-template', r_bad.stdout)
            self.assertIn('hook_type', r_bad.stdout)
            self.assertIn('k_codes Jaccard', r_bad.stdout)


if __name__ == '__main__':
    unittest.main()
