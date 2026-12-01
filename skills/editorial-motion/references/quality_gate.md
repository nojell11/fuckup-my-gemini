# Quality Gate & Export Checklist (`editorial-motion` v12 — Audio-First)

Run this checklist before building visuals (Stages 1–3) and again before locking any final MP4 export (Stage 6).

## 0. Hard Audio-First Gate (Must Pass BEFORE Any Visual Build)
- [ ] **`script.json` exists as single source of truth:** Contains `scenes[{id, narration, narration_spoken, on_screen}]` with numbers, years, acronyms, and codes spelled cleanly in `narration_spoken` (`1202` → `twelve oh two`, `AGC` → `A G C`, `72 KB` → `seventy-two kilobytes`).
- [ ] **`timing.json` generated BEFORE building visuals:** Synthesized locally via `align_tts.py` (`--engine kokoro` primary or `--engine chatterbox` expressive; `edge` for drafts only; **OmniVoice strictly forbidden**).
- [ ] **Zero `atempo` time-stretching:** `timing.json` confirms `time_stretch_applied: false`. Every scene plays at 1.0× natural speed plus breath pause. If pacing fails, **trim/rewrite the script** — never speed up voice audio.
- [ ] **Measured audio pacing check passes:** `python skills/editorial-motion/scripts/check_script.py <script_or_demo> <ledger.md> --timing timing.json` reports natural speaking rates inside **2.1–2.8 words/sec (English default)** or **1.8–2.6 words/sec (Indonesian `--lang id`)** and natural scene durations inside channel pacing bounds (`2.5–6.5s` default).

## 1. Story, Facts & Humanizer Gate
- [ ] **Fact Ledger complete:** Every date, figure, name, quote, and diegetic document line is listed in `[Claim / Screen Text | Source | Status]`. Accepted status aliases: `verified` (`terverifikasi`), `needs verification` (`perlu verifikasi`), `illustrative prop` (`properti ilustratif`). `--final` blocks export if any non-illustrative row lacks `verified` + an `http(s)` primary source URL. Fabricated clauses, fake memo quotes, synthetic archival IDs (`DWG NO.`, `TAPE #`), and paraphrased quotations are strictly forbidden.
- [ ] **Humanizer v6.0 + Forensic Clean:** Script passes `../../humanizer/SKILL.md` §0 + **English Documentary Narration for TTS** (zero narrator cliches, zero em dashes/parentheses/semicolons in spoken narration, zero unverified motives, max 1 stock connector per video) and produces clean output from `../../humanizer/scripts/forensic_residue.py`.
- [ ] **On-Screen Text Discipline:** Max **5 words per beat**, max **2 beats per scene**, max **1 kinetic beat per scene**, kinetic beats on **<=50% of scenes**, combined frame cap **<=12 words**, zero moral/conclusion sentences on screen, and zero narration/screen duplication.
- [ ] **Channel Governance, Visual Identity & Voice Uniqueness:** `check_script.py --channel-root ... --account ... --video-meta ... --final` confirms non-empty `unique_angle`, allowed structures/K/T codes, **`palette` matches the channel bible's `primary_palette`**, **`font_set` is within the channel bible's `font_sets`**, cross-video originality over `lookback_n`, valid commercial-safe `voice_profile`, and **no two channels sharing an identical `voice_profile`**.

## 2. Camera & Movement Ledger Gate
- [ ] **Movement Ledger (`[scene | K | T]`) verified:**
  - No identical `K` camera code in two consecutive scenes.
  - No `K` code used more than `2×` per 20–60s video (`K18` Dolly Zoom max `1×`).
  - Decorative transitions (beyond `T01` Hard Cut / `T11` Cross Dissolve) **max 3 distinct codes per video**, and **never two glitch codes (`T33–T36`) in the same video**.
  - Starting from 1 Mood Matrix row, **at least 1 `K` and 1 `T` are intentionally swapped** outside that row with a written narrative reason.
- [ ] **Zero empty canvas corners:** Whenever applying `K07` roll or `K25` impact shake, background scale is `>=1.14×`.

## 3. Visual Craft, Cutout Edge QA & Typography Gate
- [ ] **6-Layer Parallax & Tactile Surfaces:** Every scene separates Background (`0.2–0.4×`), Subject (`1.0×`), Foreground (`1.3–1.8×`), Diegetic Text, TextureLabs overlay, and 35mm film grain boil (`8–12fps`). Zero raw flat un-textured solid colors.
- [ ] **Cutout Edge QA (Dark + Light Test):** Every PNG cutout is inspected on **both dark AND light backgrounds** for zero white/black halos, zero color fringing, and smooth anti-aliased alpha.
- [ ] **Font Pairing Diversity & Linux Parity:** Video uses a font set from the channel bible's `font_sets` (drawn from `data/visual_catalog.json`), and `--stills` QA confirms `[FONT OK]` metrics in Chromium across every `headline_stack` and `accent_stack` font before full render.
- [ ] **60fps Pre-Baked Preview:** Zero per-frame `ctx.filter` calls inside live render loops (pre-bake blur/grayscale once on load).

## 4. Alignment, Audio, Licensing & Accessibility Sidecar Gate
- [ ] **Owner-Approved BGM + Synced SFX:** At least 2–3 documentary BGM options auditioned; visual impacts/transitions have synced SFX; BGM ducks `-14` to `-18 dB` under voiceover.
- [ ] **Word-Level Alignment (`timing.json`):** Kinetic beats anchor to `anchorWord` from Whisper forced alignment (`offset: -0.05s`, `hold >= 0.30s`).
- [ ] **Mandatory Sidecar Captions (`narration.srt` / `.vtt`):** Final export emits off-canvas sidecar captions from viewer-facing `narration` (never burned onto the canvas).
- [ ] **Assets & TTS License Clearance (`assets_ledger.md`):** Every media file, TTS model (Kokoro Apache 2.0 / Chatterbox MIT + PerTh watermark), and any voice cloning reference clip (written consent/commercial license required) is logged in `assets_ledger.md`.
