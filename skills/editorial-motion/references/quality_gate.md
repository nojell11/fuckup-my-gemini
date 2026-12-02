# Quality Gate & Export Checklist (`editorial-motion` v13 — Technically Enforced)

Run this checklist before building visuals (Stages 1–3), before requesting Human Visual Approval (Stage 6A), and before locking any final MP4 export (Stage 6B). Every visual rule below is enforced mechanically by `check_script.py --visual-gate`, `check_script.py --final`, `asset_pipeline.py`, `approval_gate.py`, `editorial_engine.js`, and `render/render.mjs`. **There is no skip flag.**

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

## 2. Camera, Movement Ledger & Non-PPT Transitions Gate (Enforced by `visual_gate.py` & `editorial_engine.js`)
- [ ] **Movement Ledger (`[scene | K | T]`) verified:**
  - No identical `K` camera code in two consecutive scenes.
  - No `K` code used more than `2×` per 20–60s video (`K18` Dolly Zoom max `1×`).
  - Starting from 1 Mood Matrix row, **at least 1 `K` and 1 `T` are intentionally swapped** outside that row with a written narrative reason.
- [ ] **4 Enforced Non-PPT Overlap Transitions (`scene_manifest.json`):** Every beat transition (`beat[1..N-1].transition`) MUST be one of `z_axis_photo_dive`, `fg_lens_occlusion_wipe`, `continuous_world_pan`, `color_wall_split_wipe`, with **zero consecutive repeats** and multi-type variety (`>=2` distinct for >=5 beats, `>=3` distinct for >=8 beats).
- [ ] **Zero empty canvas corners:** Whenever applying `K07` roll or `K25` impact shake, background scale is `>=1.14×`.

## 3. Technical Visual Grammar Gate (`check_script.py --visual-gate` / `--final`, NO Skip Flag)
- [ ] **Valid `scene_manifest.json` Contract:** Every beat defines `id`, `start`/`end` aligned to `timing.json`, `template`, complete 6-layer stack (`background`, `subject`, `foreground_dof`, `z_sandwich_text`, `texture`, `grain`), stop-motion `prop`, and Non-PPT `transition`. `render/render.mjs` refuses to run without a valid manifest.
- [ ] **Beat Duration & Density Discipline:**
  - Short (`9:16`): every beat **1.5–3.0s**. Long (`16:9`): every beat **4.0–7.0s**.
  - Unique visual assets meet duration floor (prevents sparse-image shortcuts).
  - Template reuse stays below cap (`max_template_share <= 40%` Short / `<= 25%` Long >=12 beats; `template_reuse_ratio <= 0.65` Short / `<= 0.60` Long; max 2 consecutive identical templates).
- [ ] **6-Layer Multi-Speed Parallax, DOF, Grain & Puppetry Bounds:**
  - Background speed `0.2–0.4×`, Subject cutout speed `1.0×`, Foreground DOF speed `1.3–1.8×`.
  - Foreground shallow DOF blur strictly **8–18px** (pre-baked once on load; zero live per-frame `ctx.filter`).
  - Z-Sandwich typography depth-masked behind Subject PNG alpha mask.
  - Film grain boil **8–12fps**; stop-motion prop puppetry **6–12fps** (at least 1 prop beat on videos >=4 beats).
- [ ] **Asset Provenance Registry & Zero Silent Fallback (`asset_pipeline.py`):**
  - `assets_registry.json` logs `id`, `kind` (`photo|cutout|texture|prop`), `path`, `source`, `license`, 64-char `sha256`, and `status` (`real` or `USER_APPROVED_FALLBACK` with `approval_note`). Any `status: "fallback"` is **blocking**.
  - Real TextureLabs surfaces are sourced from the verified local archive (`D:\Channel\_assets\textures\`) or downloaded directly via **`/browser`** (`https://texturelabs.org/`, logging exact texture page URLs) instead of automated `curl` scraping (`fetch_texturelabs.py` is deprecated/fail-closed only: exits `42` + writes `BLOCKED.json`, never generates synthetic PIL noise).
  - Every texture passes statistical entropy/autocorrelation QA (`entropy >= 3.2 bits`, `std_dev >= 5.0`, `autocorr_max >= 0.18`, `block_var_ratio >= 0.015`, `block64_var_ratio >= 0.005`) and non-synthetic provenance check.
- [ ] **Automated Cutout Alpha/Edge/Halo QA + Dark/Light QA Sheet (`cutout_pipeline.py` / `asset_pipeline.py`):**
  - Episode includes all 3 visual asset categories (Hero Subject Cutouts, Contextual Foreground DOF Props, Grounded Interactive/Puppetry Props) built from authentic archival photos and/or bespoke solid-backdrop studio stills via the `image-generator` subagent (never sparse boxed photos alone or raw Canvas shapes).
  - Every `cutout` / `prop` PNG has real alpha channel, `5–92%` transparent pixels, `>=4%` opaque pixels, non-bounding-box silhouette (`bbox_fill_ratio <= 0.985`), and low halo (`white_halo_ratio <= 0.35`, `black_halo_ratio <= 0.35`).
  - Dark + Light checkerboard `cutout_qa_sheet.png` rendered for human inspection.
- [ ] **Anti-PPT Scene Code Lint & Runtime Context Guard:**
  - `editorial_engine.js` removes `drawRectCover` and wraps scene contexts with `createGuardedSceneContext` blocking `fillRect`, `strokeRect`, `roundRect`.
  - `visual_gate.py` static lint confirms zero `fillRect`/`strokeRect`/`roundRect`/`drawRectCover`/UI card/raw boxy `ctx.drawImage`/live `ctx.filter` hits.
- [ ] **Post-Render Short Motion Energy Check:** Sampling frames across preview clips / beats confirms non-static motion (`mean_mad >= 1.2` and `changed_px_ratio >= 0.015` per beat).
- [ ] **Numeric Proof Output:** `PASS` is valid ONLY when concrete numeric metrics are printed for every check above.
- [ ] **Font Pairing Diversity & Linux Parity:** Video uses a font set from the channel bible's `font_sets` (`data/visual_catalog.json`), and `--stills` confirms `[FONT OK]` metrics in Chromium before full render.

## 4. Human Visual Approval Gate (`approval_gate.py` & `render/render.mjs`)
- [ ] **State Machine Complete (`AWAITING_HUMAN_APPROVAL`):**
  1. Valid `scene_manifest.json`
  2. Valid `assets_registry.json` + Dark/Light `cutout_qa_sheet.png`
  3. Midpoint stills + stitched `contact_sheet.png`
  4. Short 3–5s preview clips per scene type (`render.mjs --stills --preview-clips`) verified for motion energy
- [ ] **Signed `APPROVAL.json` Hash Lock:** Full render is BLOCKED until human owner approves and `approval_gate.py approve` writes `APPROVAL.json` containing exact `manifest_sha256` and `registry_sha256`. Any edit to `scene_manifest.json` or `assets_registry.json` flips state to `STALE_REAPPROVAL_REQUIRED` and causes `render.mjs` to refuse full render until re-approved.

## 5. Alignment, Audio, Licensing & Accessibility Sidecar Gate
- [ ] **Owner-Approved BGM + Synced SFX:** At least 2–3 documentary BGM options auditioned; visual impacts/transitions have synced SFX; final master `-14.0 LUFS` / `-1.5 dBTP` via 2-pass loudnorm (`render.mjs` untouched).
- [ ] **Word-Level Alignment (`timing.json`):** Kinetic beats anchor to `anchorWord` from Whisper forced alignment (`offset: -0.05s`, `hold >= 0.30s`).
- [ ] **Mandatory Sidecar Captions (`narration.srt` / `.vtt`):** Final export emits off-canvas sidecar captions from viewer-facing `narration` (never burned onto the canvas).
- [ ] **Assets & TTS License Clearance (`assets_ledger.md`):** Every media file, TTS model (Kokoro Apache 2.0 / Chatterbox MIT + PerTh watermark), and any voice cloning reference clip (written consent/commercial license required) is logged in `assets_ledger.md`.
