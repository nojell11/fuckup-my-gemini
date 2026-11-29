# Channel Bible, Originality Brief & Video Ledger (`editorial-motion` v11)

Governance specification for multi-video documentary Shorts channels. Prevents template fatigue, enforces coherent channel identity, and verifies cross-video originality mechanically through `scripts/check_script.py` (v11.0).

---

## 1. Channel Bible JSON (1 File per Channel)

Store one JSON file per channel under `channels/<channel_id>.json` (reference example: `channels/example_channel_bible.json`).

### Schema

| Field | Type | Required | Purpose |
| :--- | :--- | :---: | :--- |
| `channel_id` | `string` | Yes | Unique kebab-case identifier for the channel (e.g. `archive-brief-en`). |
| `niche` | `string` | Yes | Editorial scope and format focus (e.g. English historical & tech documentary Shorts). |
| `voice_persona` | `string` | Yes | Spoken register, pacing, and narrative stance (plain documentary reporter, zero hype). |
| `voice_profile` | `object` | Yes | Distinct TTS synthesis identity for the channel: `{ engine, voice_id, speed, blend, pronunciation_overrides }`. Allowed engines: `kokoro` (primary, Apache 2.0), `chatterbox` (expressive optional, MIT), `edge` (drafts only). **OmniVoice is forbidden** (CC-BY-NC non-commercial weights). Two channels MUST NOT share an identical `voice_profile`. |
| `allowed_structures` | `string[]` | Yes | Approved narrative arc IDs allowed on this channel. |
| `palette` | `object` or `string[]` | Yes | Named channel palette catalog (keyed by palette ID with `bg`, `ink`, `accents`). |
| `font_sets` | `string[]` or `object` | Yes | Approved font pairing IDs from `references/visual_grammar.md` §6 (`set-a-grotesque-serif`, `set-b-slab-mono`, `set-c-condensed-script`). |
| `allowed_k_codes` | `string[]` | Yes | Curated subset of camera moves (`K01`–`K30`) matching the channel's visual taste. |
| `allowed_t_codes` | `string[]` | Yes | Curated subset of transitions (`T01`–`T39`) excluding off-brand effects. |
| `banned_patterns` | `string[]` | Yes | Case-insensitive regex or literal phrases banned across narration, summaries, and canvas labels (AI clichés, clickbait hooks, hype fillers). |
| `lookback_n` | `integer` | No | Rolling window of previous videos checked for repetition (default: `3`). |

### `voice_profile` Sub-Schema (Anti-Factory Voice Uniqueness)

```json
"voice_profile": {
  "engine": "kokoro",
  "voice_id": "am_fenrir",
  "speed": 1.0,
  "blend": null,
  "pronunciation_overrides": {
    "AGC": "A G C",
    "1202": "twelve oh two",
    "72 KB": "seventy-two kilobytes",
    "gulden": "guilders"
  }
}
```
- `check_script.py` validates `voice_profile` and **rejects any two channels with an identical `(engine, voice_id, speed, blend)` signature** (via `--channels-dir` or automatic sibling scan next to `--channel-bible`).
- `pronunciation_overrides` are automatically applied by `align_tts.py` when preparing `narration_spoken` for TTS.

---

## 2. Stage 1.5 — Mandatory Originality Brief (Pre-Script Gate)

**Before writing a single line of script or scene code**, fill out this 4-line Originality Brief and verify it against the channel bible and the last `lookback_n` entries in `channels/video_ledger.json`:

```markdown
### Originality Brief (Stage 1.5)
1. **Apa angle unik video ini?** <1 kalimat konkret sudut pandang spesifik yang membedakan dari ringkasan umum>
2. **Hook type & struktur apa yang dipilih (berbeda dari N video terakhir)?** `<hook_type>` + `<structure>` + `<font_set>` + `<palette>`
3. **Subset K/T + swap di luar Mood Matrix?** `K: [...]`, `T: [...]` (Swap: ganti `Kxx -> Kyy` / `Txx -> Tyy` karena <alasan naratif>)
4. **Fakta utama apa yang membedakannya?** <angka, tanggal, atau dokumen primer terverifikasi yang menjadi tulang punggung episode>
```

### Canonical `hook_type` Values (from `script_and_loop_hook.md` §2)
- `event_date_place` — Specific dated event and location
- `stark_number` — Surprising or stark verified figure
- `physical_object` — Concrete physical artifact or missing object in a room
- `document_quote_alarm` — Real archival document, etched artifact, alarm code, or verbatim quote
- `concrete_question` — Specific factual question answered directly in the video

---

## 3. Video Ledger (`channels/video_ledger.json`)

An **append-only** chronological log recording every produced video for the channel. Used by `check_script.py` to detect repetitive hooks, structures, palettes, and camera/transition reuse across consecutive uploads.

### Schema

Top-level object with `channel_id` and chronological `videos` array (a plain JSON array of video objects is also accepted by `check_script.py`):

```json
{
  "channel_id": "arsip-fakta-id",
  "videos": [
    {
      "video_id": "01_tulip_mania",
      "date": "2026-11-24",
      "topic": "Tulip Mania 1637",
      "unique_angle": "Membandingkan satu umbi Semper Augustus (5.200 gulden) melawan skala barang nyata hingga dekret pengadilan Mei 1637.",
      "hook_type": "concrete_question",
      "structure": "price-escalation-crash",
      "font_set": "set-a-grotesque-serif",
      "palette": "archival-cream-crimson",
      "k_codes": ["K28", "K21", "K05", "K07", "K25", "K04", "K02"],
      "t_codes": ["T20", "T03", "T13", "T01"]
    }
  ]
}
```

### Rules
1. **Append only:** Never delete or reorder past entries; always append new videos at the end in publish order.
2. **`video_id` matches HTML filename stem:** e.g. `06_enigma_bombe` for `06_enigma_bombe.html`, allowing automatic lookup without passing `--video-meta`.
3. **Non-empty `unique_angle`:** Copy directly from Line 1 of the Stage 1.5 Originality Brief.

---

## 4. Automated Checks (`scripts/check_script.py` v11.0)

Run governance checks alongside the standard script & fact-ledger checks:

```bash
python skills/editorial-motion/scripts/check_script.py \
  examples/05_voyager_golden_record.html \
  examples/ledger.md \
  --channel-bible channels/example_channel_bible.json \
  --video-ledger channels/video_ledger.json \
  --lookback 3 \
  --strict
```

For a new draft not yet appended to `video_ledger.json`, pass `--video-meta draft_meta.json`:

```bash
python skills/editorial-motion/scripts/check_script.py \
  examples/06_new_demo.html \
  examples/ledger.md \
  --channel-bible channels/example_channel_bible.json \
  --video-ledger channels/video_ledger.json \
  --video-meta draft_meta.json \
  --strict
```

### What `check_script.py` Enforces

1. **Channel Bible Validation (`check_channel_bible`):**
   - `unique_angle` must be present and non-empty.
   - `structure` must be listed in `allowed_structures`.
   - `font_set` and `palette` (when provided) must belong to the channel's configured sets/catalog.
   - Every code in `k_codes` and `t_codes` must belong to `allowed_k_codes` / `allowed_t_codes`.
   - Zero matches against `banned_patterns` in narration, summary, canvas strings, or metadata text.

2. **Cross-Video Originality (`check_video_originality`, window = `lookback`):**
   - Excludes the video itself if its `video_id` is already in the ledger (comparing only against entries strictly preceding it).
   - **`hook_type`** must NOT repeat the immediately previous video (`n - 1`).
   - **`palette`** must NOT repeat the immediately previous video (`n - 1`).
   - **`(structure, font_set)`** pair must NOT repeat any video within the last `lookback` videos.
   - **`k_codes` Jaccard similarity** (`|A ∩ B| / |A ∪ B|`) must be `< 0.75` against each of the last `lookback` videos.
   - **`t_codes` Jaccard similarity** (`|A ∩ B| / |A ∪ B|`) must be `< 0.75` against each of the last `lookback` videos.
