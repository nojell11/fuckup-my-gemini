#!/usr/bin/env python3
"""
check_script.py - Mechanical Checker, Fact Ledger & Channel Governance Validator
for editorial-motion v11.0.

Usage:
  python check_script.py <demo.html> [ledger.md] [--strict] [--final] [--lang id|en]
                         [--channel-bible <path.json>] [--video-ledger <path.json>]
                         [--video-meta <path.json>] [--lookback <N>]

Flags:
  --strict         Exit 1 if any warning/violation is found.
  --final          Publish gate (implies --strict): fails if ledger.md is missing, if the demo
                   has no matching '## NN.' ledger section (file must be named NN_*.html), or if
                   any non-illustrative row in that section does not have status "terverifikasi"
                   WITH an http(s) URL in the Source column.
  --channel-bible  Optional Channel Bible JSON path (checks allowed structures, K/T subsets,
                   unique_angle, font_set/palette catalog, and banned_patterns).
  --video-ledger   Optional video_ledger.json path (checks cross-video originality against the
                   previous N videos).
  --video-meta     Optional single-video metadata JSON path (overrides lookup by HTML filename
                   stem inside --video-ledger).
  --lookback       Override lookback window N for originality checks (default: channel bible's
                   lookback_n or 3).

Name detection (v10.7+):
  * Capitalized words in the MIDDLE of a narration sentence are names and must be in the ledger.
  * A capitalized word that only ever STARTS a sentence is ambiguous (Indonesian sentences often
    open with ordinary nouns). It is treated as a name only if it is corroborated, i.e. the same
    word also appears capitalized mid-sentence elsewhere. Uncorroborated ones are printed as
    [review] notes and never block.
  * Short canvas labels are not sentences, so every capitalized word in them counts as a name.
"""
import argparse
import json
import os
import re
import sys

STOPWORDS = {
    'yang', 'dan', 'di', 'ke', 'dari', 'pada', 'untuk', 'dengan', 'atau', 'ini', 'itu',
    'adalah', 'oleh', 'dalam', 'tidak', 'tak', 'bukan', 'juga', 'sudah', 'akan', 'bisa',
    'cuma', 'hanya', 'lebih', 'sebelum', 'sesudah', 'setelah', 'saat', 'kini', 'masih',
    'the', 'and', 'for', 'with', 'from', 'into', 'that', 'this', 'were', 'was', 'are',
    'has', 'had', 'not', 'but', 'its', 'his', 'her', 'their', 'about', 'after', 'before',
    'source', 'play', 'loop', 'left', 'right', 'mode', 'font', 'sans', 'serif', 'mono',
    'impact', 'georgia', 'consolas', 'oswald', 'caveat', 'roboto', 'slab', 'jetbrains',
    'arial', 'black', 'helvetica', 'courier', 'times', 'roman', 'cambria', 'rockwell'
}

# Pure UI chrome words that never need a ledger row (keep this list minimal).
UI_CHROME = {'play', 'rec', 'archive', 'auto', 'tracking', 'mode', 'source', 'fig'}

# Function words that open sentences in any script (not tied to any demo). Everything else that
# starts a sentence is handled by the corroboration rule, not by a word list.
FUNCTION_STARTERS = {
    'kenapa', 'mengapa', 'bagaimana', 'apa', 'siapa', 'kapan', 'dimana', 'tiga', 'dua', 'empat',
    'lima', 'satu', 'beberapa', 'banyak', 'mereka', 'dia', 'ia', 'kami', 'kita', 'sekarang',
    'hingga', 'sampai', 'saat', 'ketika', 'sejak', 'setelah', 'sebelum', 'lalu', 'kemudian',
    'namun', 'tetapi', 'tapi', 'jika', 'kalau', 'karena', 'sebuah', 'ada', 'di', 'ke', 'pada',
    'the', 'when', 'while', 'after', 'before', 'in', 'on', 'they', 'then', 'but', 'and', 'it',
    'there', 'this', 'that'
}

ARCHIVAL_ID_RE = re.compile(
    r'(?<![A-Za-z0-9])(?:DWG\s*NO\b\.?|TAPE\s*#|REF\s*:|CLAUSE\s+\d|'
    r'STRATEGIC\s+ROLE|ACQUIRING\s+PARTY|SRC\s*:\s*NETFLIX\s+MEMOIR)',
    re.I
)

MOTIVE_LAUGH_RE = re.compile(
    r'\b(?:laugh\w*|tertawa\w*|ditertawa\w*|too\s+niche)\b',
    re.I
)

STOCK_CONNECTOR_RE = re.compile(r'\b(?:untungnya|ternyata|justru|langsung)\b', re.I)

STRING_PATTERNS = [
    r"fillText\(\s*'([^']+)'",
    r'fillText\(\s*"([^"]+)"',
    r"fillText\(\s*`([^`]+)`",
    r"drawTapeReveal\([^,]+,\s*'([^']+)'",
    r'drawTapeReveal\([^,]+,\s*"([^"]+)"',
    r"\[\s*'([^']+)'\s*,\s*'#[0-9A-Fa-f]{3,6}'\s*\]",
    r"\b(?:tag|sub|title|year)\s*:\s*'([^']+)'",
    r'\b(?:tag|sub|title|year)\s*:\s*"([^"]+)"',
    r"\[\s*'([^']{2,60})'\s*,\s*'([^']{2,80})'\s*\]",
]


def parse_scenes(js: str):
    m = re.search(r'const\s+SCENES\s*=\s*\[(.*?)\];', js, re.S)
    if not m:
        return []
    scenes = []
    for obj in re.findall(r'\{(.*?)\}', m.group(1), re.S):
        id_m = re.search(r'id:\s*(\d+)', obj)
        dur_m = re.search(r'dur:\s*([0-9.]+)', obj)
        name_m = re.search(r"name:\s*'([^']*)'|name:\s*\"([^\"]*)\"", obj)
        nar_m = re.search(r"narration:\s*'([^']*)'|narration:\s*\"([^\"]*)\"", obj)
        trans_m = re.search(r"trans:\s*'([^']*)'|trans:\s*\"([^\"]*)\"", obj)
        scenes.append({
            'id': int(id_m.group(1)) if id_m else len(scenes),
            'dur': float(dur_m.group(1)) if dur_m else 0.0,
            'name': (name_m.group(1) or name_m.group(2)) if name_m else '',
            'narration': (nar_m.group(1) or nar_m.group(2)) if nar_m else '',
            'trans': (trans_m.group(1) or trans_m.group(2)) if trans_m else None,
            'has_words': 'words:' in obj,
        })
    return scenes


def extract_strings_from_code(code: str):
    strings = []
    for pat in STRING_PATTERNS:
        for match in re.findall(pat, code):
            items = match if isinstance(match, tuple) else (match,)
            for s in items:
                clean = re.sub(r'\$\{[^}]+\}', '', s).strip()
                if clean and not clean.startswith('#') and not clean.startswith('assets/'):
                    strings.append(clean)
    seen, unique = set(), []
    for s in strings:
        if s not in seen:
            seen.add(s)
            unique.append(s)
    return unique


def split_scene_blocks(js: str):
    rs_idx = js.find('renderScene')
    if rs_idx == -1:
        return {}
    body = js[rs_idx:]
    matches = list(re.finditer(r'(?:else\s+)?if\s*\(\s*id\s*===\s*(\d+)\s*\)', body))
    blocks = {}
    for i, m in enumerate(matches):
        sid = int(m.group(1))
        start = m.start()
        end = matches[i + 1].start() if i + 1 < len(matches) else len(body)
        blocks[sid] = body[start:end]
    return blocks


def ledger_section(ledger_low: str, html_path: str):
    """Return the body (heading removed) of the '## NN.' section for NN_*.html.

    Fails closed: returns None when the file name has no NN_ prefix or when no matching
    section exists, so a demo can never be validated against other demos' rows.
    """
    m = re.match(r'(\d{2})_', os.path.basename(html_path))
    if not m:
        return None
    for part in re.split(r'(?m)^## ', ledger_low):
        if part.startswith(m.group(1) + '.'):
            return part.split('\n', 1)[1] if '\n' in part else ''
    return None


def row_status(line: str):
    """Extract (status, source) from a Markdown table row '| Claim | Source | Status |'."""
    cells = [c.strip() for c in line.strip().strip('|').split('|')]
    return (cells[-1] if cells else ''), (cells[1] if len(cells) > 2 else '')


def find_unverified_rows(section_low: str):
    """Return ledger rows that are not 'properti ilustratif' and lack status=='terverifikasi' + URL."""
    unverified = []
    for line in section_low.splitlines():
        s = line.strip()
        if not s.startswith('|') or s.startswith('|---'):
            continue
        status, source = row_status(s)
        if status in ('status', 'properti ilustratif'):
            continue
        if status != 'terverifikasi' or 'http' not in source:
            unverified.append(s)
    return unverified


def token_in_ledger(token: str, section_low: str) -> bool:
    """Punctuation-safe whole-token check (matches '1202,' but not '20' in '2010' or '200' in '5.200')."""
    t = re.escape(token.lower().strip('.,'))
    return bool(re.search(
        r'(?<![A-Za-z0-9])(?<![0-9][.,])' + t + r'(?![A-Za-z0-9])(?![.,][0-9])',
        section_low
    ))


def split_name_candidates(text: str, is_sentence: bool = True):
    """Return (mid, initial): capitalized words found mid-sentence vs. only at sentence start.

    For short canvas labels (is_sentence=False) every capitalized word is a name candidate.
    Sentence-initial words listed in FUNCTION_STARTERS are ignored.
    """
    mid, initial = set(), set()
    for sent in re.split(r'[.!?]+', text):
        words = re.findall(r'\b[A-Za-zÀ-ÿ]+\b', sent.strip())
        for idx, w in enumerate(words):
            if not w[0].isupper() or len(w) < 3 or w.lower() in STOPWORDS:
                continue
            if idx == 0 and is_sentence:
                if w.lower() not in FUNCTION_STARTERS:
                    initial.add(w)
            else:
                mid.add(w)
    return mid, initial


split_proper_nouns = split_name_candidates


def extract_proper_nouns(text: str):
    """Back-compat wrapper: all capitalized candidates, sentence-initial included."""
    mid, initial = split_name_candidates(text)
    return mid | initial


def extract_uppercase_words(text: str):
    """Words (>=4 letters) from ALL-CAPS canvas strings such as tape-strips, minus UI chrome.

    Tape-strip text is upper-case by design, so mixed-case name detection never sees it.
    Every such word must appear in the demo's ledger section (add label rows there, marked
    'properti ilustratif', for pure decoration).
    """
    if not text.isupper():
        return set()
    return {w.lower() for w in re.findall(r'[A-Z]{4,}', text)
            if w.lower() not in STOPWORDS and w.lower() not in UI_CHROME}


# ============================================================================
# v11.0 Channel Bible & Cross-Video Originality Governance Helpers
# ============================================================================

def load_ledger_entries(ledger_data):
    """Normalize a video_ledger.json payload (list or dict with 'videos'/'entries') into a list."""
    if isinstance(ledger_data, list):
        return [e for e in ledger_data if isinstance(e, dict)]
    if isinstance(ledger_data, dict):
        for key in ('videos', 'entries'):
            val = ledger_data.get(key)
            if isinstance(val, list):
                return [e for e in val if isinstance(e, dict)]
    return []


def jaccard_similarity(codes_a, codes_b) -> float:
    """Compute case-insensitive Jaccard similarity in [0.0, 1.0] for two K/T code iterables."""
    set_a = {str(c).strip().upper() for c in (codes_a or []) if str(c).strip()}
    set_b = {str(c).strip().upper() for c in (codes_b or []) if str(c).strip()}
    if not set_a or not set_b:
        return 0.0
    return len(set_a & set_b) / len(set_a | set_b)


def _collect_entry_texts(video_entry, extra_texts=None):
    """Gather narration, canvas strings, summary, topic, and extra texts for banned-pattern checks."""
    collected = []
    if isinstance(video_entry, dict):
        for key in ('narration', 'summary', 'topic', 'unique_angle'):
            val = video_entry.get(key)
            if isinstance(val, str) and val.strip():
                collected.append(val)
            elif isinstance(val, (list, tuple)):
                collected.extend(str(x) for x in val if str(x).strip())
        for key in ('canvas_strings', 'canvas', 'texts', 'scenes'):
            val = video_entry.get(key)
            if isinstance(val, str) and val.strip():
                collected.append(val)
            elif isinstance(val, (list, tuple)):
                for item in val:
                    if isinstance(item, str) and item.strip():
                        collected.append(item)
                    elif isinstance(item, dict) and item.get('narration'):
                        collected.append(str(item['narration']))
    if extra_texts is not None:
        if isinstance(extra_texts, str):
            if extra_texts.strip():
                collected.append(extra_texts)
        else:
            for item in extra_texts:
                if isinstance(item, str) and item.strip():
                    collected.append(item)
    return collected


def check_channel_bible(video_entry: dict, bible: dict, texts=None):
    """Validate a video entry (and optional narration/canvas texts) against a Channel Bible.

    Returns a list of warning strings (empty list means pass).
    """
    warnings = []
    if not isinstance(bible, dict):
        return warnings
    entry = video_entry if isinstance(video_entry, dict) else {}

    angle = entry.get('unique_angle')
    if not isinstance(angle, str) or not angle.strip():
        warnings.append(
            'Channel bible: unique_angle is missing or empty (Stage 1.5 Originality Brief required)'
        )

    allowed_structures = bible.get('allowed_structures') or []
    if allowed_structures:
        allowed_s_low = {str(s).strip().lower() for s in allowed_structures}
        cur_struct = entry.get('structure')
        if not cur_struct or str(cur_struct).strip().lower() not in allowed_s_low:
            warnings.append(
                f"Channel bible: structure {cur_struct!r} not in allowed_structures {list(allowed_structures)}"
            )

    allowed_fonts = bible.get('font_sets')
    if allowed_fonts:
        font_keys = list(allowed_fonts.keys()) if isinstance(allowed_fonts, dict) else list(allowed_fonts)
        allowed_f_low = {str(f).strip().lower() for f in font_keys}
        cur_font = entry.get('font_set')
        if cur_font and str(cur_font).strip().lower() not in allowed_f_low:
            warnings.append(
                f"Channel bible: font_set {cur_font!r} not in allowed font_sets {font_keys}"
            )

    bible_palette = bible.get('palette')
    cur_palette = entry.get('palette')
    if cur_palette and bible_palette:
        palette_keys = None
        if isinstance(bible_palette, list):
            palette_keys = [str(p) for p in bible_palette]
        elif isinstance(bible_palette, dict) and any(
            isinstance(v, (dict, list)) for v in bible_palette.values()
        ):
            palette_keys = list(bible_palette.keys())
        if palette_keys is not None:
            if str(cur_palette).strip().lower() not in {p.strip().lower() for p in palette_keys}:
                warnings.append(
                    f"Channel bible: palette {cur_palette!r} not in allowed palette catalog {palette_keys}"
                )

    allowed_k = bible.get('allowed_k_codes') or []
    if allowed_k:
        allowed_k_set = {str(k).strip().upper() for k in allowed_k}
        cur_k = [str(k).strip().upper() for k in (entry.get('k_codes') or []) if str(k).strip()]
        disallowed_k = sorted(k for k in set(cur_k) if k not in allowed_k_set)
        if disallowed_k:
            warnings.append(f"Channel bible: k_codes outside allowed_k_codes: {disallowed_k}")

    allowed_t = bible.get('allowed_t_codes') or []
    if allowed_t:
        allowed_t_set = {str(t).strip().upper() for t in allowed_t}
        cur_t = [str(t).strip().upper() for t in (entry.get('t_codes') or []) if str(t).strip()]
        disallowed_t = sorted(t for t in set(cur_t) if t not in allowed_t_set)
        if disallowed_t:
            warnings.append(f"Channel bible: t_codes outside allowed_t_codes: {disallowed_t}")

    banned = bible.get('banned_patterns') or []
    if banned:
        scan_texts = _collect_entry_texts(entry, texts)
        for pat in banned:
            if not isinstance(pat, str) or not pat.strip():
                continue
            try:
                rx = re.compile(pat, re.I)
            except re.error:
                rx = re.compile(re.escape(pat), re.I)
            for txt in scan_texts:
                m = rx.search(txt)
                if m:
                    warnings.append(
                        f"Channel bible: banned pattern {pat!r} matched {m.group(0)!r} in {txt!r}"
                    )
                    break

    return warnings


def check_video_originality(video_entry: dict, ledger_entries, lookback: int = 3):
    """Check a video entry against the previous `lookback` videos in the ledger.

    Excludes the video itself when already present by `video_id` (evaluating only entries
    strictly preceding it). Returns a list of warning strings (empty list means pass).
    """
    warnings = []
    if not isinstance(video_entry, dict) or lookback <= 0:
        return warnings

    entries = load_ledger_entries(ledger_entries)
    cur_id = str(video_entry.get('video_id') or '').strip()

    if cur_id:
        self_idx = next(
            (i for i, e in enumerate(entries)
             if str(e.get('video_id') or '').strip() == cur_id),
            None
        )
        prior = entries[:self_idx] if self_idx is not None else entries
    else:
        prior = entries

    if not prior:
        return warnings

    recent = prior[-lookback:]
    imm = recent[-1]
    imm_id = imm.get('video_id') or 'previous'

    def _norm(val):
        return str(val or '').strip().lower()

    cur_hook = _norm(video_entry.get('hook_type'))
    imm_hook = _norm(imm.get('hook_type'))
    if cur_hook and imm_hook and cur_hook == imm_hook:
        warnings.append(
            f"Originality: hook_type {video_entry.get('hook_type')!r} repeats immediately previous video {imm_id!r}"
        )

    cur_pal = _norm(video_entry.get('palette'))
    imm_pal = _norm(imm.get('palette'))
    if cur_pal and imm_pal and cur_pal == imm_pal:
        warnings.append(
            f"Originality: palette {video_entry.get('palette')!r} repeats immediately previous video {imm_id!r}"
        )

    cur_struct = _norm(video_entry.get('structure'))
    cur_font = _norm(video_entry.get('font_set'))
    for prev in recent:
        prev_id = prev.get('video_id') or 'recent'
        if cur_struct and cur_font:
            if cur_struct == _norm(prev.get('structure')) and cur_font == _norm(prev.get('font_set')):
                warnings.append(
                    f"Originality: (structure, font_set) pair "
                    f"({video_entry.get('structure')!r}, {video_entry.get('font_set')!r}) "
                    f"repeats recent video {prev_id!r} (within lookback={lookback})"
                )

        k_jacc = jaccard_similarity(video_entry.get('k_codes'), prev.get('k_codes'))
        if k_jacc >= 0.75:
            warnings.append(
                f"Originality: k_codes Jaccard overlap {k_jacc:.2f} >= 0.75 with recent video {prev_id!r}"
            )

        t_jacc = jaccard_similarity(video_entry.get('t_codes'), prev.get('t_codes'))
        if t_jacc >= 0.75:
            warnings.append(
                f"Originality: t_codes Jaccard overlap {t_jacc:.2f} >= 0.75 with recent video {prev_id!r}"
            )

    return warnings


def main():
    ap = argparse.ArgumentParser(description='Mechanical checker for editorial-motion HTML demos.')
    ap.add_argument('html_path', help='Path to demo HTML file')
    ap.add_argument('ledger_path', nargs='?', default=None, help='Optional path to ledger.md')
    ap.add_argument('--strict', action='store_true', help='Exit 1 if any warning/violation is found')
    ap.add_argument('--final', action='store_true', help='Publish gate (implies --strict): requires verified ledger with URLs')
    ap.add_argument('--lang', choices=['id', 'en'], default='id', help='Narration language (default: id)')
    ap.add_argument('--channel-bible', default=None, help='Optional path to Channel Bible JSON')
    ap.add_argument('--video-ledger', default=None, help='Optional path to video_ledger.json')
    ap.add_argument('--video-meta', default=None, help='Optional path to single-video metadata JSON')
    ap.add_argument('--lookback', type=int, default=None, help='Lookback window N for originality checks (default: bible.lookback_n or 3)')
    args = ap.parse_args()
    if args.final:
        args.strict = True

    with open(args.html_path, encoding='utf-8') as fh:
        html = fh.read()
    scripts = re.findall(r'<script>(.*?)</script>', html, re.S)
    if not scripts:
        print(f'[ERROR] No inline <script> found in {args.html_path}')
        sys.exit(1)
    js = scripts[0]

    min_wps, max_wps = (1.8, 2.6) if args.lang == 'id' else (2.1, 2.8)
    scenes = parse_scenes(js)
    scene_blocks = split_scene_blocks(js)

    warnings = []
    summary_txt = ''
    sum_m = re.search(r"summary:\s*'([^']*)'|summary:\s*\"([^\"]*)\"", js)
    if sum_m:
        summary_txt = sum_m.group(1) or sum_m.group(2)
        if '\u2014' in summary_txt:
            warnings.append('Em dash found in summary')
        if MOTIVE_LAUGH_RE.search(summary_txt):
            warnings.append(f'Unverified motive/laughter claim in summary: {summary_txt!r}')

    body_clean = re.sub(r'const\s+SCENES\s*=\s*\[.*?\];', '', js, flags=re.S)
    body_clean = re.sub(r'(?:title|presetBadge|moodLabel|summary|defaultBgm):\s*[\'"][^\'"]*[\'"]', '', body_clean)
    all_canvas_strings = extract_strings_from_code(body_clean)

    ledger_low = ''
    if args.ledger_path and os.path.exists(args.ledger_path):
        with open(args.ledger_path, encoding='utf-8') as lfh:
            ledger_low = lfh.read().lower()
    section_low = ledger_section(ledger_low, args.html_path) if ledger_low else ''

    print(f'=== check_script.py v11.0: {os.path.basename(args.html_path)} ({len(scenes)} scenes, lang={args.lang}) ===')

    all_claims = set()
    all_proper_nouns = set()
    initial_words = set()
    all_upper_words = set()
    stock_connectors = []
    for sc in scenes:
        sid = sc['id']
        nar = sc['narration'].strip()
        dur = sc['dur']
        if '\u2014' in nar:
            warnings.append(f'Scene {sid}: em dash found in narration')
        if nar.endswith('...') or nar.endswith('\u2026'):
            warnings.append(f'Scene {sid}: hanging "..." loop ending in narration: {nar!r}')
        if MOTIVE_LAUGH_RE.search(nar):
            warnings.append(f'Scene {sid}: unverified motive/laughter claim in narration: {nar!r}')
        stock_connectors.extend(STOCK_CONNECTOR_RE.findall(nar))
        mid_n, init_n = split_name_candidates(nar)
        all_proper_nouns.update(mid_n)
        initial_words.update(init_n)

        wc = len(nar.split()) if nar else 0
        if wc == 0:
            if dur < 1.5:
                warnings.append(f'Scene {sid}: silent beat duration {dur:.1f}s < 1.5s')
            print(f'  Scene {sid}: SILENT ({dur:.1f}s)')
        else:
            wps = wc / dur if dur > 0 else 99.0
            status = 'OK' if (min_wps <= wps <= max_wps) else 'WARN'
            if status != 'OK':
                warnings.append(f'Scene {sid}: word rate {wps:.2f} w/s ({wc}w/{dur:.1f}s) outside {min_wps}-{max_wps}')
            draft_tag = '' if sc['has_words'] else ' [draft-timing]'
            print(f'  Scene {sid}: {wc:2d}w / {dur:.1f}s ({wps:.2f} w/s) [{status}]{draft_tag}')
            for num in re.findall(r'\b\d[\d.,]*\b', nar):
                all_claims.add(num)

        if sid in scene_blocks:
            sc_strings = [s for s in extract_strings_from_code(scene_blocks[sid]) if not s.lower().startswith('source:')]
            sc_word_total = sum(len(re.findall(r'[A-Za-z0-9$%.,]+', s)) for s in sc_strings)
            if sc_word_total > 12:
                warnings.append(f'Scene {sid}: total static screen strings = {sc_word_total} words (review against 12-word/frame cap)')
            nar_toks = {t for t in re.findall(r'[A-Za-z0-9]+', nar.lower()) if len(t) >= 4 and t not in STOPWORDS}
            for s in sc_strings:
                s_toks = {t for t in re.findall(r'[A-Za-z0-9]+', s.lower()) if len(t) >= 5 and t not in STOPWORDS}
                overlap = s_toks & nar_toks
                if len(overlap) >= 3:
                    warnings.append(f'Scene {sid}: narration/screen duplication ({sorted(overlap)}): {s!r}')

    if len(stock_connectors) > 1:
        warnings.append(f'Stock connector cap exceeded ({len(stock_connectors)} > 1): {stock_connectors}')

    hardcoded_fonts = re.findall(r"ctx\.font\s*=\s*['\"][^'\"]+['\"]", js)
    if hardcoded_fonts:
        warnings.append(f'Hardcoded ctx.font strings found ({len(hardcoded_fonts)}; prefer FONT_SET template literals)')

    print(f'  Canvas strings scanned (full JS): {len(all_canvas_strings)}')
    for s in all_canvas_strings:
        if '\u2014' in s:
            warnings.append(f'Em dash in canvas string: {s!r}')
        if ARCHIVAL_ID_RE.search(s):
            warnings.append(f'Unverified archival ID / strategy label on canvas: {s!r}')
        if MOTIVE_LAUGH_RE.search(s):
            warnings.append(f'Unverified motive/laughter claim on canvas: {s!r}')
        words_s = [w for w in re.findall(r'[A-Za-z0-9$%.,]+', s) if w]
        if len(words_s) > 5 and not s.lower().startswith('source:'):
            warnings.append(f'Canvas line >5 words ({len(words_s)}w): {s!r}')
        for num in re.findall(r'\b\d[\d.,]*\b', s):
            if len(num) >= 2:
                all_claims.add(num)
        if not s.lower().startswith('source:'):
            if s.isupper():
                all_upper_words.update(extract_uppercase_words(s))
            else:
                mid_c, init_c = split_name_candidates(s, is_sentence=False)
                all_proper_nouns.update(mid_c)
                all_proper_nouns.update(init_c)

    # Sentence-initial words count as names only when corroborated by a mid-sentence/label use.
    known_lower = {n.lower() for n in all_proper_nouns}
    corroborated = {w for w in initial_words if w.lower() in known_lower}
    uncorroborated = sorted({w for w in initial_words if w.lower() not in known_lower})
    all_proper_nouns.update(corroborated)

    if section_low is None:
        warnings.append(
            f'No "## NN." section in {os.path.basename(args.ledger_path or "ledger.md")} matches '
            f'{os.path.basename(args.html_path)} (name the demo NN_*.html and add its section); '
            f'ledger cannot be scoped')
    elif not section_low:
        warnings.append(f'No ledger.md provided; {len(all_claims)} numeric claims need verification: {sorted(all_claims)}')
    else:
        missing_claims = [c for c in sorted(all_claims) if not token_in_ledger(c, section_low)]
        if missing_claims:
            warnings.append(f'Numeric claims missing from demo section in {os.path.basename(args.ledger_path)}: {missing_claims}')
        missing_names = [n for n in sorted(all_proper_nouns) if not token_in_ledger(n, section_low)]
        if missing_names:
            warnings.append(f'Proper nouns missing from demo section in {os.path.basename(args.ledger_path)}: {missing_names}')
        missing_upper = [w for w in sorted(all_upper_words) if not token_in_ledger(w, section_low)]
        if missing_upper:
            warnings.append(f'ALL-CAPS canvas words missing from demo section in {os.path.basename(args.ledger_path)} (add a row, or mark pure decoration as "properti ilustratif"): {missing_upper}')
        review = [w for w in uncorroborated if not token_in_ledger(w, section_low)]
        if review:
            print(f'  [review] sentence-initial capitalized words not corroborated elsewhere and not in ledger (not blocking; names here would slip past the check): {review}')
        unverified = find_unverified_rows(section_low)
        if args.final and unverified:
            warnings.append(f'{len(unverified)} ledger rows lack status "terverifikasi" + source URL (--final)')

    # v11.0 Channel Bible & Video Ledger Originality Governance
    bible = None
    if args.channel_bible:
        if os.path.exists(args.channel_bible):
            try:
                with open(args.channel_bible, encoding='utf-8') as bfh:
                    bible = json.load(bfh)
            except (OSError, json.JSONDecodeError) as exc:
                warnings.append(f'Failed to read channel bible {args.channel_bible}: {exc}')
        else:
            warnings.append(f'Channel bible file not found: {args.channel_bible}')

    ledger_entries = None
    if args.video_ledger:
        if os.path.exists(args.video_ledger):
            try:
                with open(args.video_ledger, encoding='utf-8') as vfh:
                    ledger_entries = load_ledger_entries(json.load(vfh))
            except (OSError, json.JSONDecodeError) as exc:
                warnings.append(f'Failed to read video ledger {args.video_ledger}: {exc}')
        else:
            warnings.append(f'Video ledger file not found: {args.video_ledger}')

    video_entry = None
    if args.video_meta:
        if os.path.exists(args.video_meta):
            try:
                with open(args.video_meta, encoding='utf-8') as mfh:
                    video_entry = json.load(mfh)
            except (OSError, json.JSONDecodeError) as exc:
                warnings.append(f'Failed to read video meta {args.video_meta}: {exc}')
        else:
            warnings.append(f'Video meta file not found: {args.video_meta}')
    elif ledger_entries is not None:
        stem = os.path.splitext(os.path.basename(args.html_path))[0]
        video_entry = next(
            (e for e in ledger_entries if str(e.get('video_id') or '').strip() == stem),
            None
        )
        if video_entry is None:
            warnings.append(
                f"Video '{stem}' not found in {os.path.basename(args.video_ledger)} "
                f"(add an entry or pass --video-meta)"
            )

    governance_texts = [sc['narration'].strip() for sc in scenes if sc['narration'].strip()]
    if summary_txt:
        governance_texts.append(summary_txt)
    governance_texts.extend(all_canvas_strings)

    if bible is not None:
        if video_entry is not None:
            warnings.extend(check_channel_bible(video_entry, bible, texts=governance_texts))
        else:
            warnings.extend(
                check_channel_bible(
                    {'unique_angle': '_no_meta_provided_'},
                    {'banned_patterns': bible.get('banned_patterns', [])},
                    texts=governance_texts,
                )
            )

    if ledger_entries is not None and video_entry is not None:
        eff_lookback = (
            args.lookback
            if args.lookback is not None
            else int(bible.get('lookback_n', 3)) if isinstance(bible, dict) else 3
        )
        warnings.extend(check_video_originality(video_entry, ledger_entries, lookback=eff_lookback))

    if warnings:
        print(f'  WARNINGS ({len(warnings)}):')
        for w in warnings:
            print(f'    - {w}')
        sys.exit(1 if args.strict else 0)

    print('  PASS: zero warnings.')
    sys.exit(0)


if __name__ == '__main__':
    main()
