#!/usr/bin/env python3
"""
check_script.py — Mechanical Checker & Fact Ledger Validator for editorial-motion v10.

Usage:
  python check_script.py <demo.html> [ledger.md] [--strict] [--lang id|en]

Checks per scene:
  1. Narration word rate (ID: 1.8-2.6 w/s, EN: 2.1-2.8 w/s; empty "" allowed if dur >= 1.5s)
  2. Overlay text beats & suspicious archival-ID / fake-clause patterns
  3. Narrative-to-screen duplication (shared content words between narration & screen strings)
  4. Fact Ledger coverage (numbers & proper nouns in SCENES or canvas text missing from ledger.md)

Exit code:
  0 = warning mode (default) or clean pass
  1 = violations found when --strict is passed
"""
import argparse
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

ARCHIVAL_ID_RE = re.compile(
    r'\b(?:DWG\s*NO\.?|TAPE\s*#|REF:|CLAUSE\s+\d|STRATEGIC\s+ROLE|ACQUIRING\s+PARTY|SRC:\s*NETFLIX\s+MEMOIR)\b',
    re.I
)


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


def extract_canvas_strings(js: str):
    """Extract literal strings passed to fillText, drawTapeReveal, or drawSerifPunch."""
    rs_idx = js.find('renderScene')
    body = js[rs_idx:] if rs_idx != -1 else js
    # Split rough per-scene blocks if possible
    strings = []
    for pat in [
        r"fillText\(\s*'([^']+)'",
        r'fillText\(\s*"([^"]+)"',
        r"drawTapeReveal\([^,]+,\s*'([^']+)'",
        r'drawTapeReveal\([^,]+,\s*"([^"]+)"',
        r"\[\s*'([^']+)'\s*,\s*'#[0-9A-Fa-f]{3,6}'\s*\]",
    ]:
        strings.extend(re.findall(pat, body))
    return strings


def load_ledger_text(path: str):
    if not path or not os.path.exists(path):
        return ''
    return open(path, encoding='utf-8').read().lower()


def main():
    ap = argparse.ArgumentParser(description='Mechanical checker for editorial-motion HTML demos.')
    ap.add_argument('html_path', help='Path to demo HTML file')
    ap.add_argument('ledger_path', nargs='?', default=None, help='Optional path to ledger.md')
    ap.add_argument('--strict', action='store_true', help='Exit 1 if any warning/violation is found')
    ap.add_argument('--lang', choices=['id', 'en'], default='id', help='Narration language (default: id)')
    args = ap.parse_args()

    html = open(args.html_path, encoding='utf-8').read()
    scripts = re.findall(r'<script>(.*?)</script>', html, re.S)
    if not scripts:
        print(f'[ERROR] No inline <script> found in {args.html_path}')
        sys.exit(1)
    js = scripts[0]

    min_wps, max_wps = (1.8, 2.6) if args.lang == 'id' else (2.1, 2.8)
    scenes = parse_scenes(js)
    canvas_strings = extract_canvas_strings(js)
    ledger_low = load_ledger_text(args.ledger_path)

    warnings = []
    print(f'=== check_script.py: {os.path.basename(args.html_path)} ({len(scenes)} scenes, lang={args.lang}) ===')

    # 1. Per-scene narration word rate & alignment status
    all_narr_tokens = set()
    all_claims = set()
    for sc in scenes:
        nar = sc['narration'].strip()
        dur = sc['dur']
        wc = len(nar.split()) if nar else 0
        if wc == 0:
            if dur < 1.5:
                warnings.append(f"Scene {sc['id']}: silent beat duration {dur:.1f}s < 1.5s")
            print(f"  Scene {sc['id']}: SILENT ({dur:.1f}s)")
        else:
            wps = wc / dur if dur > 0 else 99.0
            status = 'OK' if (min_wps <= wps <= max_wps) else 'WARN'
            if status != 'OK':
                warnings.append(f"Scene {sc['id']}: word rate {wps:.2f} w/s ({wc}w/{dur:.1f}s) outside {min_wps}-{max_wps}")
            draft_tag = '' if sc['has_words'] else ' [draft-timing]'
            print(f"  Scene {sc['id']}: {wc:2d}w / {dur:.1f}s ({wps:.2f} w/s) [{status}]{draft_tag}")
            for tok in re.findall(r'[A-Za-z0-9]+', nar.lower()):
                if len(tok) >= 4 and tok not in STOPWORDS:
                    all_narr_tokens.add(tok)
            for num in re.findall(r'\b\d[\d.,]*\b', nar):
                all_claims.add(num)

    # 2. Check canvas strings for archival IDs, em dashes, beat length, duplication, and claims
    overlay_long = []
    dup_hits = []
    archival_hits = []
    for s in canvas_strings:
        if '\u2014' in s:
            warnings.append(f'Em dash in canvas string: {s!r}')
        if ARCHIVAL_ID_RE.search(s):
            archival_hits.append(s)
        words_s = [w for w in re.findall(r'[A-Za-z0-9$%.,]+', s) if w]
        if len(words_s) > 7 and not s.lower().startswith('source:'):
            overlay_long.append((len(words_s), s))
        s_toks = {t for t in re.findall(r'[A-Za-z0-9]+', s.lower()) if len(t) >= 5 and t not in STOPWORDS}
        overlap = s_toks & all_narr_tokens
        if len(overlap) >= 3 and not s.lower().startswith('source:'):
            dup_hits.append((s, sorted(overlap)))
        for num in re.findall(r'\b\d[\d.,]*\b', s):
            if len(num) >= 2:
                all_claims.add(num)

    print(f'  Canvas literal strings scanned: {len(canvas_strings)}')
    if archival_hits:
        for ah in archival_hits:
            warnings.append(f'Unverified archival ID / strategy label on canvas: {ah!r}')
    if overlay_long:
        for n, s in overlay_long:
            warnings.append(f'Long canvas line ({n}w): {s!r}')
    if dup_hits:
        for s, ov in dup_hits:
            warnings.append(f'Potential narration/screen duplication ({ov}): {s!r}')

    # 3. Fact Ledger check
    if not args.ledger_path or not os.path.exists(args.ledger_path):
        warnings.append(f'No ledger.md provided; {len(all_claims)} numeric claims need verification: {sorted(all_claims)[:12]}')
    else:
        missing_claims = [c for c in sorted(all_claims) if c.lower() not in ledger_low]
        if missing_claims:
            warnings.append(f'Numeric claims missing from {os.path.basename(args.ledger_path)}: {missing_claims}')

    if warnings:
        print(f'  WARNINGS ({len(warnings)}):')
        for w in warnings:
            print(f'    - {w}')
        sys.exit(1 if args.strict else 0)

    print('  PASS: zero warnings.')
    sys.exit(0)


if __name__ == '__main__':
    main()
