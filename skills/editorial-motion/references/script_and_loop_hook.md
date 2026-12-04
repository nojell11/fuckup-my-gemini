# Scriptwriting, Fact Ledger, Audio-First Timing & Humanizer Gate (`editorial-motion` v12)

Editorial documentaries hold retention through **verified facts + spoken reporter rhythm + visual proof**, never puffed-up philosophy, fabricated archival clauses, or chatbot drama.

Every script and viewer-facing screen string in `editorial-motion` v12 must pass the **Fact Ledger**, **Audio-First Pacing Check (`timing.json`)**, and **Humanizer Positive + Two-Pass Audit** (`../../humanizer/SKILL.md`).

> **Scope:** Anti-slop punctuation rules apply to **viewer-facing text** (narration, on-screen editorial copy, titles, summaries). Internal UI/telemetry labels (`camLabel`, scene jump buttons) may use compact technical symbols (`2000-2010`, `↔`).

---

## 1. Audio-First Pacing & Word-Count Targets (English Default)

Natural English documentary narration targets **2.1 to 2.8 words per second** (Indonesian secondary mode: `1.8–2.6` w/s).

> **P1 Rule — Measure From Real TTS Audio, Never Estimates:** Word-count ranges below are drafting guides only. Actual scene pacing and durations MUST be measured from synthesized TTS audio in **`timing.json`** (via `align_tts.py`). **Never speed up audio (`atempo`) to force a line into a handwritten duration.** If a scene runs too long or too short in `timing.json`, **trim or rewrite the script** (or adjust the scene duration to match the natural voice clip + breath pause).

- **Under 20s Micro-Short:** 2–3 scenes, 1 concrete fact per scene, no loop required.
- **20–26s Short/Reel (5 scenes):** ~45–65 words total (**9–13 English words per 4–5s scene**).
- **35s Short/Reel:** ~75–98 words (10–14 visual beats).
- **50s Short/Reel:** ~105–140 words (15–20 visual beats).
- **Silent Visual Beat (`narration: ""`):** Valid! Minimum `1.5s`, ideal after a heavy visual slam, reveal, or smash cut.
- **Non-Historical Topics (tech, data, products today):** Open with a stark number, physical object, or concrete question; dates are optional.

---

## 2. Anti-Template Narrative Structure (5 Rotating Hook Types & Optional Loop)

Do NOT force every video into a fixed "Date+Place → Newspaper → Moral" template.

### Opening Hook (0–3s) — Rotate Among 5 Types
Choose 1 of these 5 hooks (and **never use the same hook type in two consecutive videos**):
1. **Event with date/place:** *"Monday morning, August 21, 1911, the Mona Lisa vanished from the Louvre."*
2. **Strange or stark number:** *"The Apollo 11 lunar lander carried 72 kilobytes of program memory."*
3. **Physical object in a room:** *"Four iron hooks on a Louvre wall sat empty."*
4. **Verified document quote or alarm:** *"Minutes before touchdown, an alarm flashed in the cockpit. Code 1202."*
5. **Concrete question answered in the video:** *"How did one tulip bulb sell for 5,200 gulden in 1637?"*

Open with the **event, tension, or mystery**, never with a flat summary or a spoiler that repeats the final scene's conclusion without a curiosity gap.

### Mid-Video Micro-Challenge & Closing Dilemma Prompt (Interactive Engagement — Anti-Cliché)
Hold viewer attention and drive organic discussion using **story-grounded interactive questions** (especially on Shorts/Reels and Long-Form chapter pivots):
- **Mid-Video Micro-Challenge (Recommended before the Twist/Anomaly Reveal):** Pose 1 tight, fact-grounded puzzle right before showing the answer in the next scene:
  - *Example (Broad Street 1854):* *"Neighbors died on every side, except 70 men at the brewery next door. Can you guess why?"*
  - *Example (Apollo 11):* *"Three minutes from the Moon, the computer overloaded. Which job would you drop first?"*
  - Pay off the answer visually on the very next beat (`1–2s` curiosity payoff).
- **Closing Dilemma Question (Optional Companion After the Final Fact):** After stating the final concrete date, number, or observable outcome, you may end with **1 specific perspective question** tied directly to the story's conflict (*"When every doctor blamed the air, would you have trusted one map?"*).
- **Hard Ban on Generic Bot CTAs:** NEVER use `"What do you think?"`, `"Comment below!"`, `"Let me know in the comments!"`, or `"Don't forget to like and subscribe!"` (`check_script.py` flags these automatically).

### Ending Rule (Final 2–4s)
- Land the **last concrete fact** (number, date, or observable consequence), optionally followed by **1 sharp story-specific dilemma question** (never a generic CTA or fake moral).
- **Type-A Seamless Loop is OPTIONAL:** Use it ONLY if the closing sentence is **grammatically complete** on its own without a hanging clause (`...all started in a meeting in...` is banned because TTS reads it awkwardly).
- Never use the exact same closing pattern two videos in a row.

---

## 3. Text Format Priority Ladder (NO Bottom Subtitle Track)

Never glue a generic CapCut caption bar to the bottom glass. Pick on-screen text format per scene using this strict priority order:

1. **Document / Screen / Number Artifact present → `Document = Text`** (no extra duplicate copy on screen).
2. **Hero number/year + foreground subject cutout → `Depth-Masked Typography`** (max `1×` per 10 seconds).
3. **One key fact that cannot be shown purely visually → `Kinetic Beat`** (2–5 words max).
4. **Otherwise → No on-screen text.** A clean visual scene without overlay text is valid and gives the eye room to breathe.

**Definition & Frame Cap (`Beat` vs `Artifact`):**
- **"Beat"** = viewer-directed overlay text (`tape-strip`, `kinetic`, `depth-masked`). A title/versus panel (e.g., `STORES VS MAIL`) counts as 1 beat.
- **"Artifact"** = text printed directly on a physical prop (VHS label, envelope stamp, DSKY screen). Artifact text is not counted as a beat, **but is still governed by the Fact Ledger**.
- **Combined Frame Cap:** Total simultaneously readable overlay + artifact text MUST NOT exceed **12 words per frame**.

**Hard Limits on Kinetic Beats:**
- Max **1 Kinetic Beat per scene**, max **2 text beats total per scene**, and Kinetic Beats on **at most 50% of scenes** in a video.
- Never use the same text format in two consecutive scenes.
- Never add a beat just to fill empty negative space, and **never place a moral/conclusion sentence on screen**.
- **Complementary Split:** On-screen text supplies **labels** (date, number, place, artifact); `narration` supplies **cause and action**. Never repeat the same clause in both.

---

## 4. Humanizer Gate & Rule 9: Fact Ledger (Warning Mode)

Before building visuals or rendering, run **`../../humanizer/SKILL.md` §0 (7 Positive Voice Tests)** + **English Documentary Narration for TTS** + **Two-Pass Audit**, plus:

1. **Zero Not-X-but-Y contrasts** (`not just X, but Y`, `it's not X, it's Y`).
2. **Zero symmetrical mic-drop epigrams** (`The flower wilted. The pattern endured.`, `One priority rule. Saved the landing.`).
3. **Zero puffed-up significance or fake morals** (`changed history forever`, `stands as a testament`, `global icon`).
4. **Zero em dashes (`—`), parentheses, or semicolons** in spoken narration.
5. **Zero colon-reveal crutches or stock connector spam:** Cap English stock connectors (`interestingly`, `notably`, `surprisingly`, `ironically`, `suddenly`, `turns out`, `in fact`, `little did`) at **max 1 per video**.
6. **Zero unverified emotion/motive claims:** Only write *"laughed them out of the room"* or *"couldn't let go"* if backed by a cited source in the Fact Ledger; otherwise report only the observable action (*"declined the offer"*).
7. **Protect real historical quotes:** Never paraphrase inside quotation marks; keep verified quotes (`"A bottle cast into the cosmic ocean."`) intact.
8. **Allow max 1 short fact-grounded observation per video** (e.g. *"Twenty-eight hours passed before anyone noticed."*) so scripts stay human without sounding sterile.
9. **Fact Ledger (Mandatory Before Visual Build — Warning Mode):** List every figure, name, date, quote, and diegetic document line in a table:
   ```text
   | Claim / Screen Text | Source (URL or "needs verification") | Status |
   ```
   - Accepted statuses (bilingual aliases): `verified` (= `terverifikasi`), `needs verification` (= `perlu verifikasi`), `illustrative prop` (= `properti ilustratif`).
   - Unverified items emit a **clear warning** before render (blocking under `--final`).
   - **Hard Ban on Fabricated Documents & Archival IDs:** Diegetic documents (clauses, memos, stamps, police cards) may NEVER contain invented clauses, fake rejection quotes (`"TOO NICHE"`), or fictional meeting minutes. Archival-looking ID numbers (`TAPE #`, `DWG NO.`, `REF`, clause numbers) and strategic/role lines (`STRATEGIC ROLE`, `ACQUIRING PARTY`) count as factual claims and MUST exist in `ledger.md` or be removed. Non-claim UI chrome (`PLAY ►`, `CH 03`) is allowed. If a source is missing, use a plain neutral label (`OFFER: $50,000,000`, `DECLINED`) or delete the text element.

---

## 5. BAD vs GOOD Reference Examples (English)

- **Apollo 11 (Starts with 72 KB fact, then Alarm 1202 event, zero narrator cliches, facts match `examples/ledger.md`):**
  - **BAD:** `In a world of giant computers, one line of code changed history forever. Interestingly, Margaret Hamilton's team wrote a priority rule: drop radar data, keep the engine running. Turns out, the rest is history.`
  - **GOOD:** `The lunar lander held 72 kilobytes of program memory. Radar data flooded it. Minutes before touchdown, an alarm lit up the cockpit. Code 1202.`
- **Blockbuster vs Netflix (Observable actions, neutral document labels, complete ending, facts match `examples/ledger.md`):**
  - **BAD:** `Netflix offered to sell for $50 million. Blockbuster executives laughed them out of the room. Blockbuster went bankrupt in 2010, all starting in a meeting in...`
  - **GOOD:** `In September 2000 in Dallas, Netflix offered to sell the company to Blockbuster for $50 million. Blockbuster passed. In September 2010, Blockbuster filed for Chapter 11 bankruptcy.`

---

## 6. Single Source of Truth (`script.json`) & Audio-First Timing (`timing.json`)

Every video starts with **`script.json`** separating viewer-facing text from TTS-spoken text:

```json
{
  "video_id": "02_apollo_11_code",
  "title": "02. Apollo 11 AGC (1969): 72 KB to the Moon",
  "lang": "en",
  "scenes": [
    {
      "id": 0,
      "name": "01 72KB Blueprint (K16)",
      "narration": "The lunar lander carried 72 KB of program memory. Radar data flooded the AGC.",
      "narration_spoken": "The lunar lander carried seventy-two kilobytes of program memory. Radar data flooded the A G C.",
      "on_screen": ["72 KB", "AGC ROM", "APOLLO 11"]
    }
  ]
}
```

- **`narration`:** Exact viewer-facing copy used for `narration.srt`, `narration.vtt`, and Fact Ledger verification.
- **`narration_spoken`:** Exact phonetic-friendly string fed to Kokoro/Chatterbox TTS (spells out codes like `"1202"` → `"twelve oh two"`, `"AGC"` → `"A G C"`, `"72 KB"` → `"seventy-two kilobytes"`, plus channel-bible `pronunciation_overrides`).
- **`timing.json` (generated by `align_tts.py` BEFORE building visuals):** Emits natural `clip_dur`, `breath_pause`, natural `start`/`dur`, Whisper-aligned `words[]`, and `anchorWord` beats (`offset: -0.05`, `hold >= 0.30`).
- **Sidecar Captions:** Final MP4 export MUST emit off-canvas `narration.srt` and `narration.vtt` from `narration` + aligned timings.

---

## 7. Pre-Ship Mechanical Checker

Before building visuals and again before final render, run:
```bash
python ../../humanizer/scripts/forensic_residue.py <script_or_demo>
python ../scripts/check_script.py <demo.html> [ledger.md] --timing <timing.json> [--final]
```
1. **Measured audio pacing (`--timing`):** Verify actual `words / clip_dur` and natural scene duration from `timing.json`, and reject any `time_stretch_applied` (`atempo`).
2. **Screen beat cap:** Max `5` words per beat, max `2` beats per scene, max `1` kinetic beat per scene, kinetic beats on `<=50%` of scenes, zero moral conclusions on screen.
3. **Zero duplication:** Screen shows label (number/date/place); narration explains action/cause.
4. **Zero fabricated document text:** No invented clauses, fake quotes, or unsourced stats dressed as official memos.

---

## Appendix: Indonesian Reference Examples (`--lang id`)

For secondary Bahasa Indonesia channels (`--lang id`, target `1.8–2.6` words/second, Indonesian stock connectors capped at 1: `untungnya`, `ternyata`, `justru`, `langsung`):

### Rotating Opening Hooks (Indonesian)
1. **Event with date/place:** *"Senin pagi, 21 Agustus 1911, Mona Lisa hilang dari Louvre."*
2. **Strange or stark number:** *"Komputer pendarat Bulan cuma punya memori 72 kilobyte."*
3. **Physical object in a room:** *"Empat kait besi di dinding Louvre kosong."*
4. **Verified document quote or alarm:** *"Beberapa menit sebelum mendarat, alarm menyala di kokpit. Kode 1202."*
5. **Concrete question answered in the video:** *"Kenapa satu umbi bunga pernah dijual 5.200 gulden?"*

### BAD vs GOOD Examples (Indonesian)
- **Apollo 11:**
  - **BAD:** `Di balik gemerlap pendaratan Bulan, satu baris kode mengubah sejarah. Untungnya, tim Margaret Hamilton menulis aturan prioritas: buang data radar, jaga mesin jalan.`
  - **GOOD:** `Komputer pendarat cuma punya 72 kilobyte memori. Radar mulai menghabiskannya. Beberapa menit sebelum mendarat, alarm menyala di kokpit. Kode 1202.`
- **Blockbuster vs Netflix:**
  - **BAD:** `Mereka mau menjual perusahaan seharga 50 juta dolar. Eksekutif menolaknya sambil tertawa. Blockbuster bangkrut 2010, berawal dari rapat di...`
  - **GOOD:** `September 2000 di Dallas, Netflix menawarkan perusahaannya ke Blockbuster seharga 50 juta dolar. Blockbuster menolak. Tahun 2010, Blockbuster mengajukan kebangkrutan.`
