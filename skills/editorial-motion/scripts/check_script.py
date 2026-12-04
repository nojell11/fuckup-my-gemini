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
    # Indonesian function words
    'yang', 'dan', 'di', 'ke', 'dari', 'pada', 'untuk', 'dengan', 'atau', 'ini', 'itu',
    'adalah', 'oleh', 'dalam', 'tidak', 'tak', 'bukan', 'juga', 'sudah', 'akan', 'bisa',
    'cuma', 'hanya', 'lebih', 'sebelum', 'sesudah', 'setelah', 'saat', 'kini', 'masih',
    # English function words
    'the', 'and', 'for', 'with', 'from', 'into', 'onto', 'over', 'under', 'that', 'this',
    'these', 'those', 'were', 'was', 'are', 'has', 'had', 'have', 'not', 'but', 'its',
    'his', 'her', 'their', 'our', 'your', 'they', 'them', 'she', 'him', 'about', 'after',
    'before', 'during', 'since', 'until', 'while', 'when', 'where', 'why', 'how', 'what',
    'who', 'which', 'through', 'between', 'against', 'without', 'within', 'across', 'around',
    'behind', 'above', 'below', 'than', 'then', 'once', 'here', 'there', 'only', 'just',
    'still', 'also', 'even', 'very', 'too', 'can', 'could', 'would', 'should', 'will',
    'does', 'did', 'been', 'being', 'both', 'each', 'few', 'more', 'most', 'some', 'such',
    'all', 'any', 'same', 'other', 'own', 'every', 'never', 'always', 'nearly', 'roughly',
    'almost', 'because', 'though', 'although', 'unless', 'instead', 'now', 'still',
    # UI / typography keywords
    'source', 'play', 'loop', 'left', 'right', 'mode', 'font', 'sans', 'serif', 'mono',
    'impact', 'georgia', 'consolas', 'oswald', 'caveat', 'roboto', 'slab', 'jetbrains',
    'arial', 'black', 'helvetica', 'courier', 'times', 'roman', 'cambria', 'rockwell'
}

# Pure UI chrome words that never need a ledger row (keep this list minimal).
UI_CHROME = {'play', 'rec', 'archive', 'auto', 'tracking', 'mode', 'source', 'fig'}

# Function words that open sentences in any script (not tied to any demo). Everything else that
# starts a sentence is handled by the corroboration rule, not by a word list.
FUNCTION_STARTERS = {
    # Indonesian sentence starters
    'kenapa', 'mengapa', 'bagaimana', 'apa', 'siapa', 'kapan', 'dimana', 'tiga', 'dua', 'empat',
    'lima', 'satu', 'beberapa', 'banyak', 'mereka', 'dia', 'ia', 'kami', 'kita', 'sekarang',
    'hingga', 'sampai', 'saat', 'ketika', 'sejak', 'setelah', 'sebelum', 'lalu', 'kemudian',
    'namun', 'tetapi', 'tapi', 'jika', 'kalau', 'karena', 'sebuah', 'ada', 'di', 'ke', 'pada',
    # English sentence starters
    'the', 'this', 'that', 'these', 'those', 'its', 'they', 'their', 'them', 'his', 'her',
    'our', 'your', 'you', 'she', 'when', 'while', 'where', 'why', 'how', 'what', 'who',
    'which', 'after', 'before', 'during', 'since', 'until', 'with', 'without', 'within',
    'from', 'into', 'over', 'under', 'across', 'behind', 'beneath', 'between', 'beyond',
    'inside', 'outside', 'then', 'next', 'later', 'soon', 'still', 'even', 'only', 'just',
    'now', 'here', 'there', 'but', 'and', 'nor', 'yet', 'for', 'because', 'although',
    'though', 'unless', 'instead', 'meanwhile', 'today', 'yesterday', 'nearly', 'roughly',
    'about', 'almost', 'around', 'every', 'each', 'some', 'many', 'most', 'few', 'several',
    'both', 'all', 'none', 'neither', 'one', 'two', 'three', 'four', 'five', 'six', 'seven',
    'eight', 'nine', 'ten', 'twenty', 'thirty', 'forty', 'fifty', 'hundred', 'hundreds',
    'thousands', 'millions', 'billions', 'seconds', 'minutes', 'hours', 'days', 'weeks',
    'months', 'years', 'decades'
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

STOCK_CONNECTOR_RE_EN = re.compile(
    r'\b(?:interestingly|notably|surprisingly|ironically|suddenly|turns\s+out|in\s+fact|little\s+did)\b',
    re.I
)
STOCK_CONNECTOR_RE_ID = re.compile(r'\b(?:untungnya|ternyata|justru|langsung)\b', re.I)
STOCK_CONNECTOR_RE = STOCK_CONNECTOR_RE_EN


def get_stock_connector_re(lang: str = 'en'):
    return STOCK_CONNECTOR_RE_ID if lang == 'id' else STOCK_CONNECTOR_RE_EN


VERIFIED_STATUSES = {'verified', 'terverifikasi'}
ILLUSTRATIVE_STATUSES = {'illustrative prop', 'properti ilustratif'}
NEEDS_VERIFICATION_STATUSES = {'needs verification', 'perlu verifikasi'}

STRING_PATTERNS = [
    r"fillText\(\s*'((?:\\.|[^'\\])+)'",
    r'fillText\(\s*"((?:\\.|[^"\\])+)"',
    r"fillText\(\s*`((?:\\.|[^`\\])+)`",
    r"drawTapeReveal\([^,]+,\s*'((?:\\.|[^'\\])+)'",
    r'drawTapeReveal\([^,]+,\s*"((?:\\.|[^"\\])+)"',
    r"\[\s*'((?:\\.|[^'\\])+)'\s*,\s*'#[0-9A-Fa-f]{3,6}'\s*\]",
    r"\b(?:tag|sub|title|year)\s*:\s*'((?:\\.|[^'\\])+)'",
    r'\b(?:tag|sub|title|year)\s*:\s*"((?:\\.|[^"\\])+)"',
    r"\[\s*'((?:\\.|[^'\\]){2,60})'\s*,\s*'((?:\\.|[^'\\]){2,80})'\s*\]",
]


def _extract_js_array_body(text: str, marker_re: str) -> str:
    """Return content inside `[...]` following `marker_re` using quote- and escape-aware scanning."""
    m = re.search(marker_re, text, re.S)
    if not m:
        return ''
    start = m.end()
    depth = 1
    in_str = None
    escaped = False
    i = start
    while i < len(text) and depth > 0:
        ch = text[i]
        if in_str:
            if escaped:
                escaped = False
            elif ch == '\\':
                escaped = True
            elif ch == in_str:
                in_str = None
        else:
            if ch in ("'", '"', '`'):
                in_str = ch
            elif ch == '[':
                depth += 1
            elif ch == ']':
                depth -= 1
                if depth == 0:
                    return text[start:i]
        i += 1
    return ''


def _split_top_level_objects(array_body: str):
    """Split top-level `{...}` object literals inside a JS array body (handles nested objects/strings)."""
    objs = []
    depth = 0
    in_str = None
    escaped = False
    obj_start = -1
    for i, ch in enumerate(array_body):
        if in_str:
            if escaped:
                escaped = False
            elif ch == '\\':
                escaped = True
            elif ch == in_str:
                in_str = None
            continue
        if ch in ("'", '"', '`'):
            in_str = ch
        elif ch == '{':
            if depth == 0:
                obj_start = i + 1
            depth += 1
        elif ch == '}':
            depth -= 1
            if depth == 0 and obj_start != -1:
                objs.append(array_body[obj_start:i])
                obj_start = -1
    return objs


def _unescape_js_string(raw: str) -> str:
    """Unescape common JS escape sequences inside single, double, or template strings."""
    def _rep(match):
        esc = match.group(1)
        mapping = {'n': '\n', 'r': '\r', 't': '\t', "'": "'", '"': '"', '`': '`', '\\': '\\'}
        return mapping.get(esc, esc)
    return re.sub(r'\\(.)', _rep, raw)


def _extract_js_string(obj: str, key: str):
    """Extract a JS string property (single, double, or template literal with escapes); None if absent."""
    m = re.search(rf"\b{re.escape(key)}\s*:\s*(['\"`])", obj)
    if not m:
        return None
    quote = m.group(1)
    i = m.end()
    buf = []
    escaped = False
    while i < len(obj):
        ch = obj[i]
        if escaped:
            buf.append('\\' + ch)
            escaped = False
        elif ch == '\\':
            escaped = True
        elif ch == quote:
            return _unescape_js_string(''.join(buf))
        else:
            buf.append(ch)
        i += 1
    return None


def parse_scenes(js: str):
    body = _extract_js_array_body(js, r'const\s+SCENES\s*=\s*\[')
    if not body:
        return []
    scenes = []
    for obj in _split_top_level_objects(body):
        id_m = re.search(r'\bid\s*:\s*(\d+)', obj)
        dur_m = re.search(r'\bdur\s*:\s*([0-9.]+)', obj)
        start_m = re.search(r'\bstart\s*:\s*([0-9.]+)', obj)
        name_val = _extract_js_string(obj, 'name')
        nar_val = _extract_js_string(obj, 'narration')
        nar_spoken_val = _extract_js_string(obj, 'narration_spoken')
        trans_val = _extract_js_string(obj, 'trans')
        scenes.append({
            'id': int(id_m.group(1)) if id_m else len(scenes),
            'start': float(start_m.group(1)) if start_m else None,
            'dur': float(dur_m.group(1)) if dur_m else 0.0,
            'name': name_val if name_val is not None else '',
            'narration': nar_val if nar_val is not None else '',
            'narration_spoken': nar_spoken_val if nar_spoken_val is not None else '',
            'trans': trans_val,
            'has_words': bool(re.search(r'\bwords\s*:', obj)),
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
    """Return the scoped body of ledger.md for a demo or per-video workspace.

    Two supported ledger layouts (fail-closed on mismatch):
      1. Multi-demo showcase ledger containing '## NN.' headings: requires filename
         prefix 'NN_' matching a '## NN.' section; returns None if missing.
      2. Single-video ledger created by `channel_manager.py next-video` (no '## NN.'
         headings, starts with / contains '# fact ledger'): returns body after heading.
    """
    has_numbered_sections = bool(re.search(r'(?m)^## \d{2}\.', ledger_low))
    if has_numbered_sections:
        m = re.match(r'(\d{2})_', os.path.basename(html_path))
        if not m:
            return None
        for part in re.split(r'(?m)^## ', ledger_low):
            if part.startswith(m.group(1) + '.'):
                return part.split('\n', 1)[1] if '\n' in part else ''
        return None

    m_single = re.search(r'(?m)^#\s+fact ledger\b[^\n]*\n?', ledger_low)
    if m_single:
        return ledger_low[m_single.end():]
    return None


def row_status(line: str):
    """Extract (status, source) from a Markdown table row '| Claim | Source | Status |'."""
    cells = [c.strip() for c in line.strip().strip('|').split('|')]
    return (cells[-1] if cells else ''), (cells[1] if len(cells) > 2 else '')


def find_unverified_rows(section_low: str):
    """Return ledger rows that are not illustrative props and lack verified status + URL.

    Accepts bilingual status aliases:
      verified == terverifikasi
      illustrative prop == properti ilustratif
      needs verification == perlu verifikasi
    """
    unverified = []
    for line in section_low.splitlines():
        s = line.strip()
        if not s.startswith('|') or re.fullmatch(r'[\|\s:\-]+', s):
            continue
        status, source = row_status(s)
        if status in ('status',) or status in ILLUSTRATIVE_STATUSES:
            continue
        if status not in VERIFIED_STATUSES or 'http' not in source:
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


def check_channel_bible(video_entry: dict, bible: dict, texts=None, final: bool = False):
    """Validate a video entry (and optional narration/canvas texts) against a Channel Bible.

    When `final=True` (--final publish gate), strictly requires `palette` to match the
    channel bible's `primary_palette` (when defined) and `font_set` to be present and
    within `bible['font_sets']`.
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
    cur_font = entry.get('font_set')
    if allowed_fonts:
        font_keys = list(allowed_fonts.keys()) if isinstance(allowed_fonts, dict) else list(allowed_fonts)
        allowed_f_low = {str(f).strip().lower() for f in font_keys}
        if final and (not isinstance(cur_font, str) or not cur_font.strip()):
            warnings.append(
                f"Channel bible (--final): font_set is missing or empty (must be one of {font_keys})"
            )
        elif cur_font and str(cur_font).strip().lower() not in allowed_f_low:
            warnings.append(
                f"Channel bible: font_set {cur_font!r} not in allowed font_sets {font_keys}"
            )

    bible_palette = bible.get('palette')
    primary_palette = str(bible.get('primary_palette') or '').strip()
    cur_palette = entry.get('palette')
    if final and (primary_palette or bible_palette):
        if not isinstance(cur_palette, str) or not cur_palette.strip():
            warnings.append(
                f"Channel bible (--final): palette is missing or empty (expected primary_palette {primary_palette!r})"
            )
        elif primary_palette and cur_palette.strip().lower() != primary_palette.lower():
            warnings.append(
                f"Channel bible (--final): palette {cur_palette!r} does not match channel primary_palette {primary_palette!r}"
            )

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

    vp = bible.get('voice_profile')
    if vp is not None:
        if not isinstance(vp, dict):
            warnings.append('Channel bible: voice_profile must be a JSON object')
        else:
            eng = str(vp.get('engine') or '').strip().lower()
            vid = str(vp.get('voice_id') or '').strip()
            if eng == 'omnivoice':
                warnings.append(
                    'Channel bible: voice_profile.engine "omnivoice" is forbidden (CC-BY-NC non-commercial weights)'
                )
            elif eng and eng not in ('kokoro', 'chatterbox', 'qwen3-tts', 'edge'):
                warnings.append(
                    f'Channel bible: voice_profile.engine {eng!r} not in allowed engines (kokoro, chatterbox, qwen3-tts, edge)'
                )
            if not vid:
                warnings.append('Channel bible: voice_profile.voice_id is missing or empty')

    return warnings


def _voice_profile_signature(vp: dict):
    """Canonical signature for comparing two channel voice_profiles for factory-voice duplication."""
    if not isinstance(vp, dict):
        return None
    eng = str(vp.get('engine') or '').strip().lower()
    vid = str(vp.get('voice_id') or '').strip().lower()
    if not eng and not vid:
        return None
    try:
        speed = round(float(vp.get('speed', 1.0)), 3)
    except (TypeError, ValueError):
        speed = 1.0
    blend = vp.get('blend')
    if isinstance(blend, dict):
        blend_norm = tuple(sorted((str(k).strip().lower(), round(float(v), 4)) for k, v in blend.items()))
    elif isinstance(blend, list):
        blend_norm = tuple(str(x).strip().lower() for x in blend)
    elif blend:
        blend_norm = str(blend).strip().lower()
    else:
        blend_norm = None
    return (eng, vid, speed, blend_norm)


def check_voice_profiles_unique(bibles):
    """Reject any two distinct channels sharing an identical voice_profile.

    `bibles` is an iterable of channel bible dicts (each with `channel_id` and `voice_profile`).
    """
    warnings = []
    seen = {}
    for idx, b in enumerate(bibles or []):
        if not isinstance(b, dict):
            continue
        cid = str(b.get('account_id') or b.get('channel_id') or f'channel_{idx}').strip()
        sig = _voice_profile_signature(b.get('voice_profile'))
        if sig is None:
            continue
        if sig in seen and seen[sig] != cid:
            warnings.append(
                f"Channel governance: channels {seen[sig]!r} and {cid!r} share an identical "
                f"voice_profile (engine={sig[0]!r}, voice_id={sig[1]!r}, speed={sig[2]}, blend={sig[3]!r}); "
                f"assign distinct voice_profiles to avoid factory-voice sameness"
            )
        else:
            seen[sig] = cid
    return warnings


def _parse_expected_wps(val):
    """Return positive float expected_wps or None if missing/invalid/non-positive."""
    if val is None or isinstance(val, bool):
        return None
    try:
        fval = float(val)
    except (TypeError, ValueError):
        return None
    return fval if fval > 0 else None


def check_timing_pacing(scenes, timing_data: dict, lang: str = 'en', expected_wps=None):
    """Validate pacing from measured TTS audio durations in timing.json (audio-first P1-H).

    Measures words/sec from `narration_spoken` (`spoken_word_count` if present) rather than
    abbreviated display `narration`, and surfaces any `alignment_warnings` from timing.json.
    When `expected_wps` is provided and positive, allows `[expected_wps * 0.90, expected_wps * 1.10]`
    (+/-10% tolerance) instead of the global language band (`2.1-2.8` en / `1.8-2.6` id).
    Returns (warnings, per_scene_lines). Never allows time-stretching (atempo); recommends
    trimming the script or adjusting scene duration to match natural voice audio.
    """
    warnings = []
    lines = []
    if not isinstance(timing_data, dict):
        return ['Invalid timing.json payload (expected JSON object)'], lines

    if timing_data.get('time_stretch_applied'):
        warnings.append(
            'Audio-first violation: timing.json has time_stretch_applied=true (atempo speed-up is forbidden; trim the script or adjust scene duration to audio)'
        )

    top_align_warns = timing_data.get('alignment_warnings') or []
    for aw in top_align_warns:
        if isinstance(aw, str) and aw.strip():
            warnings.append(f'Alignment warning: {aw.strip()}')
        elif isinstance(aw, dict):
            msg = str(aw.get('message') or '').strip()
            if msg:
                warnings.append(f'Alignment warning: {msg}')
            else:
                aw_sid = aw.get('scene_id')
                aw_tok = aw.get('word') or aw.get('anchor') or aw.get('key') or ''
                prefix = f'Scene {aw_sid}: ' if aw_sid is not None else ''
                warnings.append(f'Alignment warning: {prefix}unmatched script word/anchor {aw_tok!r}')

    ewps = _parse_expected_wps(expected_wps)
    if ewps is not None:
        min_wps = round(ewps * 0.90, 2)
        max_wps = round(ewps * 1.10, 2)
        range_label = f'{min_wps:.2f}-{max_wps:.2f} (expected_wps={ewps:.2f} +/-10%)'
        pacing_tag = f' [expected_wps={ewps:.2f}]'
    else:
        min_wps, max_wps = (1.8, 2.6) if lang == 'id' else (2.1, 2.8)
        range_label = f'{min_wps}-{max_wps}'
        pacing_tag = ''
    bounds = timing_data.get('pacing_bounds_s') or {}
    min_dur = float(bounds.get('min', 2.5))
    max_dur = float(bounds.get('max', 6.5))

    t_scenes_by_id = {
        int(ts['id']): ts
        for ts in (timing_data.get('scenes') or [])
        if isinstance(ts, dict) and 'id' in ts
    }

    for sc in scenes:
        sid = sc['id']
        ts = t_scenes_by_id.get(sid)
        if ts is None:
            warnings.append(f'Scene {sid}: missing from timing.json')
            continue

        raw_spoken_wc = ts.get('spoken_word_count')
        if raw_spoken_wc is not None:
            spoken_wc = int(raw_spoken_wc)
        else:
            ts_spoken = str(ts.get('narration_spoken') or '').strip()
            if ts_spoken:
                spoken_wc = len(ts_spoken.split())
            else:
                sc_spoken = str(sc.get('narration_spoken') or sc.get('narration') or '').strip()
                spoken_wc = len(sc_spoken.split()) if sc_spoken else 0

        if not top_align_warns:
            unmatched = ts.get('unmatched_words') or []
            if unmatched:
                warnings.append(
                    f'Scene {sid}: alignment warning — unmatched script words in timing.json: {list(unmatched)}'
                )
            anchors = ts.get('anchors')
            if isinstance(anchors, dict):
                unresolved = [
                    k for k, v in anchors.items()
                    if isinstance(v, dict) and (v.get('matched') is False or v.get('t0') is None)
                ]
                if unresolved:
                    warnings.append(
                        f'Scene {sid}: alignment warning — unresolved anchors in timing.json: {unresolved}'
                    )

        clip_dur = float(ts.get('clip_dur') or 0.0)
        breath = float(ts.get('breath_pause') or 0.0)
        nat_dur = float(ts.get('dur') or (clip_dur + breath))
        html_dur = float(sc.get('dur') or 0.0)

        if spoken_wc == 0:
            if nat_dur < 1.5:
                warnings.append(f'Scene {sid}: silent beat natural duration {nat_dur:.2f}s < 1.5s')
            lines.append(f'  Scene {sid}: SILENT ({nat_dur:.2f}s audio-first)')
            continue

        if clip_dur <= 0:
            warnings.append(f'Scene {sid}: timing.json has non-positive clip_dur ({clip_dur})')
            continue

        wps = spoken_wc / clip_dur
        rate_ok = (min_wps <= wps <= max_wps)
        dur_ok = (min_dur <= nat_dur <= max_dur)
        status = 'OK' if (rate_ok and dur_ok) else 'WARN'
        if not rate_ok:
            warnings.append(
                f'Scene {sid}: measured audio rate {wps:.2f} w/s ({spoken_wc} spoken w / {clip_dur:.2f}s clip) '
                f'outside {range_label} (trim/rewrite script, do not speed up audio)'
            )
        if nat_dur > max_dur:
            warnings.append(
                f'Scene {sid}: natural audio duration {nat_dur:.2f}s (clip {clip_dur:.2f}s + breath {breath:.2f}s) '
                f'> {max_dur:.2f}s — trim script or split scene, never speed up audio'
            )
        elif nat_dur < min_dur:
            warnings.append(
                f'Scene {sid}: natural audio duration {nat_dur:.2f}s < {min_dur:.2f}s — '
                f'expand script or merge scene for readable pacing'
            )
        if html_dur > 0 and abs(nat_dur - html_dur) > 0.75:
            warnings.append(
                f'Scene {sid}: HTML dur {html_dur:.2f}s drifts from timing.json natural dur {nat_dur:.2f}s '
                f'(delta {nat_dur - html_dur:+.2f}s) — sync scene dur to timing.json or trim script'
            )
        lines.append(
            f'  Scene {sid}: {spoken_wc:2d} spoken w / {clip_dur:.2f}s clip (+{breath:.2f}s breath = {nat_dur:.2f}s) '
            f'({wps:.2f} w/s) [{status}] [timing.json]{pacing_tag}'
        )

    return warnings, lines


def check_video_originality(video_entry: dict, ledger_entries, lookback: int = 3, primary_palette: str | None = None):
    """Check a video entry against the previous `lookback` videos in the ledger.

    Excludes the video itself when already present by `video_id` (evaluating only entries
    strictly preceding it). Under Opsi A channel branding, repeating the channel's own
    `primary_palette` across consecutive videos is expected and allowed; repeating a
    non-primary palette (or any palette when `primary_palette` is unset) still warns.
    Returns a list of warning strings (empty list means pass).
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
    primary_pal_norm = _norm(primary_palette)
    if cur_pal and imm_pal and cur_pal == imm_pal and not (primary_pal_norm and cur_pal == primary_pal_norm):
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


BOT_CTA_RE = re.compile(
    r'\b(?:comment\s+below|let\s+(?:me|us)\s+know\s+in\s+the\s+comments?|like\s+and\s+subscribe|subscribe\s+for\s+more|what\s+do\s+you\s+think\??)\b',
    re.I,
)


def main():
    ap = argparse.ArgumentParser(description='Mechanical checker for editorial-motion HTML demos and scripts.')
    ap.add_argument('html_path', help='Path to demo HTML file (or script.json)')
    ap.add_argument('ledger_path', nargs='?', default=None, help='Optional path to ledger.md')
    ap.add_argument('--strict', action='store_true', help='Exit 1 if any warning/violation is found')
    ap.add_argument('--final', action='store_true', help='Publish gate (implies --strict and --visual-gate; no skip flag)')
    ap.add_argument('--visual-gate', action='store_true', help='Enforce v13 visual grammar gate (manifest, cutouts, textures, DOF/parallax, Non-PPT transitions, lint, motion energy; exit non-zero on failure)')
    ap.add_argument('--manifest', default=None, help='Path to scene_manifest.json (auto-detected beside input if omitted)')
    ap.add_argument('--assets-registry', default=None, help='Path to assets_registry.json (auto-detected beside manifest if omitted)')
    ap.add_argument('--preview-dir', default=None, help='Optional directory of short preview MP4 clips or sampled PNGs for motion energy check')
    ap.add_argument('--video', default=None, help='Optional rendered/preview MP4 for per-beat motion energy check')
    ap.add_argument('--format', choices=['short', 'long'], default=None, help='Override video format for visual gate (short|long)')
    ap.add_argument('--lang', choices=['id', 'en'], default='en', help='Narration language (default: en)')
    ap.add_argument('--timing', default=None, help='Optional path to timing.json from align_tts.py (measures pacing from real TTS audio)')
    ap.add_argument('--channel-root', default=None, help='Path to private Channel/ root (replaces manual bible/ledger paths when used with --account)')
    ap.add_argument('--account', default=None, help='Account ID under --channel-root (resolves canonical bible, unified Short+Long ledger, and full registry voice uniqueness)')
    ap.add_argument('--channel-bible', default=None, help='Optional path to Channel Bible JSON')
    ap.add_argument('--channels-dir', default=None, help='Optional directory of Channel Bible JSONs to check cross-channel voice_profile uniqueness')
    ap.add_argument('--video-ledger', default=None, help='Optional path to video_ledger.json')
    ap.add_argument('--video-meta', default=None, help='Optional path to single-video metadata JSON')
    ap.add_argument('--lookback', type=int, default=None, help='Lookback window N for originality checks (default: bible.lookback_n or 3)')
    args = ap.parse_args()
    if args.final:
        args.strict = True
        args.visual_gate = True

    js = ''
    script_data = None
    summary_txt = ''
    all_canvas_strings = []
    scene_blocks = {}
    if args.html_path.lower().endswith('.json'):
        with open(args.html_path, encoding='utf-8') as fh:
            script_data = json.load(fh)
        scenes = []
        for idx, sc in enumerate(script_data.get('scenes', [])):
            scenes.append({
                'id': int(sc.get('id', idx)),
                'start': sc.get('start'),
                'dur': float(sc.get('dur', 0.0)),
                'name': str(sc.get('name') or f'Scene {idx}'),
                'narration': str(sc.get('narration') or ''),
                'narration_spoken': str(sc.get('narration_spoken') or ''),
                'trans': sc.get('trans'),
                'has_words': bool(sc.get('words')),
            })
            for item in (sc.get('on_screen') or []):
                if isinstance(item, str) and item.strip():
                    all_canvas_strings.append(item.strip())
        summary_txt = str(script_data.get('summary') or '')
    else:
        with open(args.html_path, encoding='utf-8') as fh:
            html = fh.read()
        scripts = re.findall(r'<script>(.*?)</script>', html, re.S)
        if not scripts:
            print(f'[ERROR] No inline <script> found in {args.html_path}')
            sys.exit(1)
        js = scripts[0]
        scenes = parse_scenes(js)
        scene_blocks = split_scene_blocks(js)
        summary_txt = _extract_js_string(js, 'summary') or ''
        body_clean = re.sub(r'const\s+SCENES\s*=\s*\[.*?\];', '', js, flags=re.S)
        body_clean = re.sub(
            r"(?:title|presetBadge|moodLabel|summary|defaultBgm)\s*:\s*(?:'(?:\\.|[^'\\])*'|\"(?:\\.|[^\"\\])*\"|`(?:\\.|[^`\\])*`)",
            '',
            body_clean,
        )
        all_canvas_strings = extract_strings_from_code(body_clean)

    min_wps, max_wps = (1.8, 2.6) if args.lang == 'id' else (2.1, 2.8)
    connector_re = get_stock_connector_re(args.lang)

    warnings = []
    if summary_txt:
        if '\u2014' in summary_txt:
            warnings.append('Em dash found in summary')
        if MOTIVE_LAUGH_RE.search(summary_txt):
            warnings.append(f'Unverified motive/laughter claim in summary: {summary_txt!r}')

    timing_data = None
    if args.timing:
        if os.path.exists(args.timing):
            try:
                with open(args.timing, encoding='utf-8') as tfh:
                    timing_data = json.load(tfh)
            except (OSError, json.JSONDecodeError) as exc:
                warnings.append(f'Failed to read timing.json {args.timing}: {exc}')
        else:
            warnings.append(f'Timing file not found: {args.timing}')

    # v11.0+ / Fase 4 Channel Gate Resolution (--channel-root + --account) & Bible Loading
    bible = None
    registry_bible_paths = []
    if args.account or args.channel_root:
        try:
            script_dir = os.path.dirname(os.path.abspath(__file__))
            if script_dir not in sys.path:
                sys.path.insert(0, script_dir)
            import channel_manager as cm
            croot = cm.resolve_channel_root(args.channel_root)
            scanned_root = cm.scan_channels(croot)
            for serr in scanned_root.get('errors', []):
                warnings.append(f'Channel registry scan error: {serr}')
            registry_bible_paths = [c['bible_path'] for c in scanned_root.get('channels', [])]
            if args.account:
                acc_info = cm.resolve_account(croot, args.account)
                if not args.channel_bible:
                    args.channel_bible = acc_info['bible_path']
                if not args.video_ledger:
                    args.video_ledger = acc_info['ledger_path']
        except Exception as exc:
            warnings.append(f'Failed to resolve channel account/root: {exc}')

    if args.channel_bible:
        if os.path.exists(args.channel_bible):
            try:
                with open(args.channel_bible, encoding='utf-8') as bfh:
                    bible = json.load(bfh)
            except (OSError, json.JSONDecodeError) as exc:
                warnings.append(f'Failed to read channel bible {args.channel_bible}: {exc}')
        else:
            warnings.append(f'Channel bible file not found: {args.channel_bible}')

    expected_wps = None
    if isinstance(bible, dict):
        vp = bible.get('voice_profile')
        if isinstance(vp, dict):
            expected_wps = _parse_expected_wps(vp.get('expected_wps'))
    if expected_wps is None and isinstance(timing_data, dict):
        expected_wps = _parse_expected_wps(timing_data.get('expected_wps'))

    ledger_low = ''
    if args.ledger_path and os.path.exists(args.ledger_path):
        with open(args.ledger_path, encoding='utf-8') as lfh:
            ledger_low = lfh.read().lower()
    section_low = ledger_section(ledger_low, args.html_path) if ledger_low else ''

    print(f'=== check_script.py v11.0: {os.path.basename(args.html_path)} ({len(scenes)} scenes, lang={args.lang}) ===')

    if timing_data is not None:
        t_warns, t_lines = check_timing_pacing(scenes, timing_data, lang=args.lang, expected_wps=expected_wps)
        warnings.extend(t_warns)
        for line in t_lines:
            print(line)

    all_claims = set()
    all_proper_nouns = set()
    initial_words = set()
    all_upper_words = set()
    stock_connectors = []
    for sc in scenes:
        sid = sc['id']
        nar = sc['narration'].strip()
        nar_spoken = str(sc.get('narration_spoken') or '').strip()
        dur = sc['dur']
        if '\u2014' in nar or '\u2014' in nar_spoken:
            warnings.append(f'Scene {sid}: em dash found in narration')
        if ';' in nar or ';' in nar_spoken:
            warnings.append(f'Scene {sid}: semicolon ";" forbidden in spoken narration (split into short sentences)')
        if '(' in nar or ')' in nar or '(' in nar_spoken or ')' in nar_spoken:
            warnings.append(f'Scene {sid}: parentheses forbidden in spoken narration')
        if BOT_CTA_RE.search(nar):
            warnings.append(f'Scene {sid}: generic bot CTA forbidden in narration (use story-specific micro-challenge/dilemma): {nar!r}')
        if nar.endswith('...') or nar.endswith('\u2026'):
            warnings.append(f'Scene {sid}: hanging "..." loop ending in narration: {nar!r}')
        if MOTIVE_LAUGH_RE.search(nar):
            warnings.append(f'Scene {sid}: unverified motive/laughter claim in narration: {nar!r}')
        stock_connectors.extend(connector_re.findall(nar))
        mid_n, init_n = split_name_candidates(nar)
        all_proper_nouns.update(mid_n)
        initial_words.update(init_n)

        wc = len(nar.split()) if nar else 0
        if timing_data is None:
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

        if wc > 0:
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

    hardcoded_fonts = re.findall(r"ctx\.font\s*=\s*['\"][^'\"]+['\"]", js) if js else []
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
            warnings.append(f'ALL-CAPS canvas words missing from demo section in {os.path.basename(args.ledger_path)} (add a row, or mark pure decoration as "illustrative prop" / "properti ilustratif"): {missing_upper}')
        review = [w for w in uncorroborated if not token_in_ledger(w, section_low)]
        if review:
            print(f'  [review] sentence-initial capitalized words not corroborated elsewhere and not in ledger (not blocking; names here would slip past the check): {review}')
        unverified = find_unverified_rows(section_low)
        if args.final and unverified:
            warnings.append(f'{len(unverified)} ledger rows lack status "verified"/"terverifikasi" + source URL (--final)')

    # Validate cross-channel voice_profile uniqueness across full registry (--channel-root) OR sibling directory
    if registry_bible_paths:
        registry_bibles = []
        for bp in registry_bible_paths:
            try:
                with open(bp, encoding='utf-8') as sfh:
                    payload = json.load(sfh)
                if isinstance(payload, dict) and 'voice_profile' in payload:
                    registry_bibles.append(payload)
            except (OSError, json.JSONDecodeError):
                continue
        if len(registry_bibles) >= 2:
            warnings.extend(check_voice_profiles_unique(registry_bibles))
    else:
        scan_channels_dir = args.channels_dir or (os.path.dirname(os.path.abspath(args.channel_bible)) if args.channel_bible and os.path.exists(args.channel_bible) else None)
        if scan_channels_dir and os.path.isdir(scan_channels_dir):
            sibling_bibles = []
            for fname in sorted(os.listdir(scan_channels_dir)):
                if not fname.lower().endswith('.json'):
                    continue
                fpath = os.path.join(scan_channels_dir, fname)
                try:
                    with open(fpath, encoding='utf-8') as sfh:
                        payload = json.load(sfh)
                    if isinstance(payload, dict) and ('account_id' in payload or 'channel_id' in payload) and 'voice_profile' in payload:
                        sibling_bibles.append(payload)
                except (OSError, json.JSONDecodeError):
                    continue
            if len(sibling_bibles) >= 2:
                warnings.extend(check_voice_profiles_unique(sibling_bibles))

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
        if stem.endswith('.script'):
            stem = stem[:-7]
        candidate_ids = []
        if args.html_path.lower().endswith('.json') and isinstance(script_data, dict):
            _sc_vid = str(script_data.get('video_id') or '').strip()
            if _sc_vid:
                candidate_ids.append(_sc_vid)
        if stem and stem not in candidate_ids:
            candidate_ids.append(stem)
        parent_name = os.path.basename(os.path.dirname(os.path.abspath(args.html_path)))
        if re.match(r'^\d{3,}-', parent_name) and parent_name not in candidate_ids:
            candidate_ids.append(parent_name)

        video_entry = None
        for cid in candidate_ids:
            video_entry = next(
                (e for e in ledger_entries if str(e.get('video_id') or '').strip() == cid),
                None
            )
            if video_entry is not None:
                break
        if video_entry is None:
            warnings.append(
                f"Video '{candidate_ids[0] if candidate_ids else stem}' not found in {os.path.basename(args.video_ledger)} "
                f"(add an entry or pass --video-meta)"
            )

    governance_texts = [sc['narration'].strip() for sc in scenes if sc['narration'].strip()]
    if summary_txt:
        governance_texts.append(summary_txt)
    governance_texts.extend(all_canvas_strings)

    if bible is not None:
        if video_entry is not None:
            warnings.extend(check_channel_bible(video_entry, bible, texts=governance_texts, final=bool(args.final)))
        else:
            if args.final:
                warnings.append(
                    'Channel bible (--final): video metadata (--video-meta or matching video_ledger.json entry) '
                    'is required to verify palette against primary_palette and font_set against font_sets'
                )
            warnings.extend(
                check_channel_bible(
                    {'unique_angle': '_no_meta_provided_'},
                    {
                        'banned_patterns': bible.get('banned_patterns', []),
                        'voice_profile': bible.get('voice_profile'),
                    },
                    texts=governance_texts,
                    final=False,
                )
            )

    if ledger_entries is not None and video_entry is not None:
        eff_lookback = (
            args.lookback
            if args.lookback is not None
            else int(bible.get('lookback_n', 3)) if isinstance(bible, dict) else 3
        )
        bible_primary_pal = str(bible.get('primary_palette') or '').strip() if isinstance(bible, dict) else None
        warnings.extend(
            check_video_originality(
                video_entry,
                ledger_entries,
                lookback=eff_lookback,
                primary_palette=bible_primary_pal or None,
            )
        )

    vg_failed = False
    vg_res = None
    if args.visual_gate:
        script_dir = os.path.dirname(os.path.abspath(__file__))
        if script_dir not in sys.path:
            sys.path.insert(0, script_dir)
        import visual_gate as vg

        manifest_path = args.manifest
        if not manifest_path:
            candidate_manifest = os.path.join(
                os.path.dirname(os.path.abspath(args.html_path)),
                'scene_manifest.json',
            )
            if os.path.exists(candidate_manifest):
                manifest_path = candidate_manifest

        vg_res = vg.run_visual_gate(
            manifest_path=manifest_path,
            registry_path=args.assets_registry,
            html_path=args.html_path,
            timing_path=args.timing,
            video_path=args.video,
            preview_dir=args.preview_dir,
            fmt_override=args.format,
        )
        print(vg.format_visual_gate_report(vg_res))
        if not vg_res['passed']:
            vg_failed = True
            for verr in vg_res['errors']:
                warnings.append(f'Visual gate: {verr}')

    if warnings:
        print(f'  WARNINGS ({len(warnings)}):')
        for w in warnings:
            print(f'    - {w}')
        sys.exit(1 if (args.strict or vg_failed) else 0)

    print(
        f'  PASS: zero warnings '
        f'(scenes={len(scenes)}, canvas_strings={len(all_canvas_strings)}, '
        f'claims={len(all_claims)}, visual_gate={"PASS" if vg_res else "not_requested"}).'
    )
    sys.exit(0)


if __name__ == '__main__':
    main()
