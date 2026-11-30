# Channel Bible, Originality Brief & Video Ledger (`editorial-motion` v11)

Governance specification for multi-video documentary Shorts channels. Prevents template fatigue, enforces coherent channel identity, and verifies cross-video originality mechanically through `scripts/check_script.py` (v11.0).

---

## 1. Channel Bible JSON (1 Identity File per Account)

Store private per-channel files outside git under `CHANNEL_ROOT` (default Google Drive `/content/drive/MyDrive/Channel`; gitignored locally as `Channel/`). Reference templates live at `skills/editorial-motion/templates/channel_bible.template.json` and `skills/editorial-motion/templates/video_ledger.template.json`.

### Schema

| Field | Type | Required | Purpose |
| :--- | :--- | :---: | :--- |
| `account_id` | `string` | Yes | Unique identity ID per YouTube/social account (e.g. `archive-brief-en`). Shared across linked Long+Short folders. |
| `channel_id` | `string` | Yes | Unique kebab-case channel slug (matches `account_id` on home folder). |
| `platform` | `string` | Yes | One of `youtube-long`, `youtube-short`, `tiktok`, `instagram`, `facebook`. |
| `home` | `string` | Yes | Relative home directory inside `CHANNEL_ROOT` where the canonical `channel_bible.json` and unified `video_ledger.json` live (e.g. `Youtube-Long/archive-brief-en`). |
| `linked_accounts` | `array` | Yes | Companion format directories linked to this identity (e.g. `Youtube-Short/<slug>` holding `channel_link.json` + `short_overrides.json`). |
| `niche` | `string` | Yes | Niche ID or editorial scope (e.g. `history-events`). |
| `voice_persona` | `string` | Yes | Spoken register, pacing, and narrative stance (plain documentary reporter, zero hype). |
| `voice_profile` | `object` | Yes | Distinct TTS synthesis identity: `{ engine, voice_id, expected_wps, blend, pronunciation_overrides }` (no speed-variant hacks). Allowed engines: `kokoro` (primary, Apache 2.0), `chatterbox` (expressive optional, MIT), `qwen3-tts` (candidate, Apache 2.0), `edge` (drafts only). **OmniVoice is forbidden**. Two distinct accounts MUST NOT share an identical `voice_profile`. |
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
  "voice_id": "bm_george",
  "expected_wps": 2.74,
  "blend": null,
  "pronunciation_overrides": {
    "AGC": "A G C",
    "1202": "twelve oh two",
    "72 KB": "seventy-two kilobytes"
  }
}
```
- `check_script.py` validates `voice_profile` and **rejects any two accounts with an identical `(engine, voice_id, blend)` signature** across the channel registry (`--channel-root` or `--channels-dir`).
- `pronunciation_overrides` are automatically applied by `align_tts.py` when preparing `narration_spoken` for TTS.

---

## 2. Stage 1.5 — Mandatory Originality Brief (Pre-Script Gate)

**Before writing a single line of script or scene code**, fill out this 4-line Originality Brief and verify it against the account's channel bible and the last `lookback_n` entries in its unified `video_ledger.json` (template: `skills/editorial-motion/templates/video_ledger.template.json`):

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

## 3. Video Ledger (`video_ledger.json`)

An **append-only** chronological log stored in the account's home directory (`<CHANNEL_ROOT>/<home>/video_ledger.json`, template: `skills/editorial-motion/templates/video_ledger.template.json`). Combined across linked Long + Short formats for the same account.

### Schema

Top-level object with `account_id`, `channel_id`, and chronological `videos` array (a plain JSON array of video objects is also accepted by `check_script.py`):

```json
{
  "account_id": "archive-brief-en",
  "channel_id": "archive-brief-en",
  "videos": [
    {
      "video_id": "01_tulip_mania",
      "date": "2026-11-24",
      "format": "short",
      "derived_from": null,
      "duration_s": 24.0,
      "topic": "Tulip Mania 1637",
      "unique_angle": "Comparing one Semper Augustus bulb (5,200 gulden) against real goods up to the May 1637 contract freeze.",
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
3. **Format & Derivation:** Set `format` to `"long"` or `"short"`; set `derived_from` to the parent `video_id` when a Short is cut from an existing Long video (or `null` for standalone topics).
4. **Non-empty `unique_angle`:** Copy directly from Line 1 of the Stage 1.5 Originality Brief.

---

## 4. Automated Checks (`scripts/check_script.py`)

Run governance checks alongside the standard script & fact-ledger checks:

```bash
python skills/editorial-motion/scripts/check_script.py \
  examples/05_voyager_golden_record.html \
  examples/ledger.md \
  --channel-bible skills/editorial-motion/templates/channel_bible.template.json \
  --video-ledger skills/editorial-motion/templates/video_ledger.template.json \
  --lookback 3 \
  --strict
```

For a new draft not yet appended to `video_ledger.json`, pass `--video-meta draft_meta.json`:

```bash
python skills/editorial-motion/scripts/check_script.py \
  examples/06_new_demo.html \
  examples/ledger.md \
  --channel-bible skills/editorial-motion/templates/channel_bible.template.json \
  --video-ledger skills/editorial-motion/templates/video_ledger.template.json \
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
