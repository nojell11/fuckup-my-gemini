#!/usr/bin/env python3
"""
check_script.py — Mechanical Checker & Fact Ledger Validator for editorial-motion v10.2.

Usage:
  python check_script.py <demo.html> [ledger.md] [--strict] [--lang id|en]

Checks:
  1. Per-scene narration word rate (ID: 1.8-2.6 w/s, EN: 2.1-2.8 w/s; empty "" allowed if dur >= 1.5s)
  2. Em dashes in BOTH narration and canvas strings
  3. Full-script canvas string scan (including helper functions above renderScene, object props
     tag/sub/title/year, string pair arrays, fillText, drawTapeReveal, drawSerifPunch)
  4. Suspicious archival-ID / fake-clause patterns (fixed REF: regex)
  5. Beat length (>5 words) & narration-to-screen duplication
  6. Whole-token Fact Ledger check against ledger.md (no substring false positives like '20' in '2010')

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
    r'(?:^|[^A-Za-z0-9])(?:DWG\s*NO\.?|TAPE\s*#|REF:|CLAUSE\s+\d|STRATEGIC\s+ROLE|ACQUIRING\s+PARTY|SRC:\s*NETFLIX\s+MEMOIR)(?:$|[^A-Za-z0-9])',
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


def extract_all_canvas_strings(js: str):
    """Scan ENTIRE inline JS (including helper functions above renderScene!) for screen strings."""
    # Exclude SCENES/mountEditorialPreview metadata (name/camLabel/summary/narration) from canvas strings
    # while keeping ALL helper functions and renderScene body!
    body = re.sub(r'const\s+SCENES\s*=\s*\[.*?\];', '', js, flags=re.S)
    body = re.sub(r'(?:title|presetBadge|moodLabel|summary|defaultBgm):\s*[\'"][^\'"]*[\'"]', '', body)

    strings = []
    patterns = [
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
    for pat in patterns:
        for match in re.findall(pat, body):
            items = match if isinstance(match, tuple) else (match,)
            for s in items:
                clean = re.sub(r'\$\{[^}]+\}', '', s).strip()
                if clean and not clean.startswith('#') and not clean.startswith('assets/'):
                    strings.append(clean)
    # Deduplicate preserving order
    seen, unique = set(), []
    for s in strings:
        if s not in seen:
            seen.add(s)
            unique.append(s)
    return unique


def token_in_ledger(token: str, ledger_low: str) -> bool:
    """Whole-token check so '20' does NOT falsely match '2010'."""
    pat = r'(?<![A-Za-z0-9.,])' + re.escape(token.lower()) + r'(?![A-Za-z0-9.,])'
    return bool(re.search(pat, ledger_low))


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
    canvas_strings = extract_all_canvas_strings(js)
    ledger_low = open(args.ledger_path, encoding='utf-8').read().lower() if (args.ledger_path and os.path.exists(args.ledger_path)) else ''

    warnings = []
    print(f'=== check_script.py: {os.path.basename(args.html_path)} ({len(scenes)} scenes, lang={args.lang}) ===')

    all_narr_tokens = set()
    all_claims = set()
    for sc in scenes:
        nar = sc['narration'].strip()
        dur = sc['dur']
        if '\u2014' in nar:
            warnings.append(f"Scene {sc['id']}: em dash found in narration")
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

    overlay_calls = len(re.findall(r'\b(?:drawTapeReveal|drawSerifPunch)\s*\(', js))
    print(f'  Canvas strings scanned (full JS): {len(canvas_strings)} | overlay helper calls: {overlay_calls}')

    for s in canvas_strings:
        if '\u2014' in s:
            warnings.append(f'Em dash in canvas string: {s!r}')
        if ARCHIVAL_ID_RE.search(s):
            warnings.append(f'Unverified archival ID / strategy label on canvas: {s!r}')
        words_s = [w for w in re.findall(r'[A-Za-z0-9$%.,]+', s) if w]
        if len(words_s) > 5 and not s.lower().startswith('source:'):
            warnings.append(f'Canvas line >5 words ({len(words_s)}w): {s!r}')
        s_toks = {t for t in re.findall(r'[A-Za-z0-9]+', s.lower()) if len(t) >= 5 and t not in STOPWORDS}
        overlap = s_toks & all_narr_tokens
        if len(overlap) >= 3 and not s.lower().startswith('source:'):
            warnings.append(f'Potential narration/screen duplication ({sorted(overlap)}): {s!r}')
        for num in re.findall(r'\b\d[\d.,]*\b', s):
            if len(num) >= 2:
                all_claims.add(num)

    if not ledger_low:
        warnings.append(f'No ledger.md provided; {len(all_claims)} numeric claims need verification: {sorted(all_claims)}')
    else:
        missing_claims = [c for c in sorted(all_claims) if not token_in_ledger(c, ledger_low)]
        if missing_claims:
            warnings.append(f'Numeric claims missing (whole-token) from {os.path.basename(args.ledger_path)}: {missing_claims}')

    if warnings:
        print(f'  WARNINGS ({len(warnings)}):')
        for w in warnings:
            print(f'    - {w}')
        sys.exit(1 if args.strict else 0)

    print('  PASS: zero warnings.')
    sys.exit(0)


if __name__ == '__main__':
    main()
