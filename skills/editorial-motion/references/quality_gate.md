# Quality Gate & Export Checklist (`editorial-motion` v10)

Run this checklist before locking any video preview or final MP4 export.

## 1. Story, Facts & Humanizer Gate
- [ ] **Fact Ledger complete (Warning Mode):** Every date, figure, name, quote, and diegetic document line is listed in `[text | source or "perlu verifikasi" | status]`. Unverified items emit a clear warning before render (non-blocking), **while fabricated document clauses, fake memo sentences, and paraphrased quotes inside quotation marks are strictly forbidden** and must be replaced with neutral labels or removed.
- [ ] **Positive Voice + Anti-Slop Pass:** Script passes `../../humanizer/SKILL.md` §0 (topic-swap test, start with event, 1 new fact per sentence, varied sentence length, zero unverified emotion/motive claims, max 1 stock connector per video) and produces clean output from `../../humanizer/scripts/forensic_residue.py`.
- [ ] **Automated Mechanical Checker:** Run `python ../scripts/check_script.py <demo.html> [ledger.md]` (warning mode exits 0; pass `--strict` to block final MP4 export on unverified ledger entries or pacing/duplication errors).
- [ ] **Mechanical Per-Scene Pacing Check:**
  - Indonesian narration rate: **1.8–2.6 words/sec** per scene (English: **2.1–2.8 words/sec**). Silent visual pause scenes (`narration: ""`, >=1.5s) are valid.
  - On-screen text: **max 5 words per beat**, **max 2 beats per scene**, **max 1 kinetic beat per scene**, kinetic beats on **<=50% of scenes**, never two consecutive scenes using the same text format, and **zero moral/conclusion sentences on screen**.
  - **Zero duplication:** Screen text gives labels (date, number, place, artifact); narration explains cause and connection.
- [ ] **Non-Templated Hook & Ending:** Opening hook is NOT the same hook type as the previous video; ending lands cleanly on a concrete fact (Type-A seamless loop is optional and ONLY allowed if the closing sentence is grammatically complete without hanging `...`).

## 2. Camera & Movement Ledger Gate
- [ ] **Movement Ledger (`[scene | K | T]`) verified:**
  - No identical `K` camera code in two consecutive scenes.
  - No `K` code used more than `2×` per 20–60s video (`K18` Dolly Zoom max `1×`).
  - Decorative transitions (beyond `T01` Hard Cut / `T11` Cross Dissolve) **max 3 distinct codes per video**, and **never two glitch codes (`T33–T36`) in the same video**.
  - Starting from 1 Mood Matrix row, **at least 1 `K` and 1 `T` are intentionally swapped** outside that row with a written narrative reason.
  - Codes used in the previous video in the same project are downweighted.
- [ ] **Zero empty canvas corners:** Whenever applying `K07` roll or `K25` impact shake, background scale is `>=1.14×`.

## 3. Visual Craft, Cutout Edge QA & Typography Gate
- [ ] **6-Layer Parallax & Tactile Surfaces:** Every scene separates Background (`0.2–0.4×`), Subject (`1.0×`), Foreground (`1.3–1.8×`), Diegetic Text, TextureLabs overlay, and 35mm film grain boil (`8–12fps`). Zero raw flat un-textured solid colors.
- [ ] **Cutout Edge QA (Dark + Light Test):** Every PNG cutout is inspected on **both dark AND light backgrounds** for zero white/black halos, zero color fringing, and smooth anti-aliased alpha. Fix failed edges via 1–2px alpha erosion, 0.5–1px feather, and edge color decontamination — or replace the cutout (never hide messy edges under heavy drop shadows).
- [ ] **Font Pairing Diversity:** Video uses 1 of the 3 preset font sets (`visual_grammar.md` §6) with declared cross-OS fallbacks, rotated away from the previous video's set.
- [ ] **60fps Pre-Baked Preview:** Zero per-frame `ctx.filter` calls inside live render loops (pre-bake blur/grayscale once on load).

## 4. Alignment, Audio & Accessibility Sidecar Gate
- [ ] **Owner-Approved BGM + Synced SFX:** At least 2–3 documentary BGM options presented and selected; visual impacts/transitions have synced SFX.
- [ ] **Word-Level Alignment (`words`):** Final MP4 renders anchor every kinetic beat to `anchorWord` from forced alignment (`offset: -0.05s`, `hold >= 0.3s`). Previews without `words` are explicitly labeled **draft timing**.
- [ ] **Mandatory Sidecar Captions (`narration.srt` / `.vtt`):** Final export generates a separate sidecar caption file containing the full spoken narration (never burned onto the canvas, uploaded as platform closed-caption track for muted viewers and accessibility).
