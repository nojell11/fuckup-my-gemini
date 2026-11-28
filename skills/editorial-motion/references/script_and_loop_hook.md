# Scriptwriting, Fact Ledger, Alignment & Humanizer Gate (`editorial-motion` v10)

Editorial documentaries hold retention through **verified facts + spoken reporter rhythm + visual proof**, never puffed-up philosophy, fabricated archival clauses, or chatbot drama.

Every script and viewer-facing screen string in `editorial-motion` v10 must pass the **Fact Ledger**, **Mechanical Pacing Check**, and **Humanizer Positive + Two-Pass Audit** (`../../humanizer/SKILL.md`).

> **Scope:** Anti-slop punctuation rules apply to **viewer-facing text** (narration, on-screen editorial copy, titles, summaries). Internal UI/telemetry labels (`camLabel`, scene jump buttons) may use compact technical symbols (`2000-2010`, `↔`).

---

## 1. Word-Count, Pacing & Edge-Case Targets

Natural documentary narration runs at **1.8 to 2.6 words per second** (Indonesian) or **2.1 to 2.8 words per second** (English):
- **Under 20s Micro-Short:** 2–3 scenes, 1 concrete fact per scene, no loop required.
- **20–23s Short/Reel (5 scenes):** ~38–52 words total (**8–11 Indonesian words per 4–5s scene**).
- **35s Short/Reel:** ~68–88 words (10–14 visual beats).
- **50s Short/Reel:** ~95–125 words (15–20 visual beats).
- **Silent Visual Beat (`narration: ""`):** Valid! Minimum `1.5s`, ideal after a heavy visual slam, reveal, or smash cut.
- **Non-Historical Topics (tech, data, products today):** Open with a strange number, physical object, or concrete question; dates are optional.

---

## 2. Anti-Template Narrative Structure (5 Rotating Hook Types & Optional Loop)

Do NOT force every video into a fixed "Date+Place → Newspaper → Moral" template.

### Opening Hook (0–3s) — Rotate Among 5 Types
Choose 1 of these 5 hooks (and **never use the same hook type in two consecutive videos**):
1. **Event with date/place:** *"Senin pagi, 21 Agustus 1911, Mona Lisa hilang dari Louvre."*
2. **Strange or stark number:** *"Komputer pendarat Bulan cuma punya memori 72 kilobyte."*
3. **Physical object in a room:** *"Empat kait besi di dinding Louvre kosong."*
4. **Verified document quote or alarm:** *"Beberapa menit sebelum mendarat, alarm menyala di kokpit. Kode 1202."*
5. **Concrete question answered in the video:** *"Kenapa satu umbi bunga pernah lebih mahal dari rumah kanal?"*

Open with the **event**, never with a summary or conclusion.

### Ending Rule (Final 2–4s)
- End on the **last concrete fact** (number, date, or observable consequence).
- **Type-A Seamless Loop is OPTIONAL:** Use it ONLY if the closing sentence is **grammatically complete** on its own without a hanging clause (`...berawal dari rapat di...` is banned because TTS reads it awkwardly).
- Never use the exact same closing pattern two videos in a row.

---

## 3. Text Format Priority Ladder (NO Bottom Subtitle Track)

Never glue a generic CapCut caption bar to the bottom glass. Pick on-screen text format per scene using this strict priority order:

1. **Document / Screen / Number Artifact present → `Document = Text`** (no extra duplicate copy on screen).
2. **Hero number/year + foreground subject cutout → `Depth-Masked Typography`** (max `1×` per 10 seconds).
3. **One key fact that cannot be shown purely visually → `Kinetic Beat`** (2–5 words max).
4. **Otherwise → No on-screen text.** A clean visual scene without overlay text is valid and gives the eye room to breathe.

**Definition & Frame Cap (`Beat` vs `Artefak`):**
- **"Beat"** = viewer-directed overlay text (`tape-strip`, `kinetic`, `depth-masked`). A title/versus panel (e.g., `STORES VS MAIL`) counts as 1 beat.
- **"Artefak"** = text printed directly on a physical prop (VHS label, envelope stamp, DSKY screen). Artefak text is not counted as a beat, **but is still governed by the Fact Ledger**.
- **Combined Frame Cap:** Total simultaneously readable overlay + artefak text MUST NOT exceed **12 words per frame**.

**Hard Limits on Kinetic Beats:**
- Max **1 Kinetic Beat per scene**, max **2 text beats total per scene**, and Kinetic Beats on **at most 50% of scenes** in a video.
- Never use the same text format in two consecutive scenes.
- Never add a beat just to fill empty negative space, and **never place a moral/conclusion sentence on screen**.
- **Complementary Split:** On-screen text supplies **labels** (date, number, place, artifact); `narration` supplies **cause and action**. Never repeat the same clause in both.

---

## 4. Humanizer Gate & Rule 9: Fact Ledger (Warning Mode)

Before rendering, run **`../../humanizer/SKILL.md` §0 (7 Positive Voice Tests)** + **Two-Pass Audit**, plus:

1. **Zero Not-X-but-Y contrasts** (`not just X, but Y`, `bukan sekadar X, melainkan Y`).
2. **Zero symmetrical mic-drop epigrams** (`Bunganya layu. Polanya abadi.`, `Satu kode. Menyelamatkan pendaratan.`).
3. **Zero puffed-up significance or fake morals** (`pengingat abadi`, `mengubah segalanya`, `global icon`).
4. **Zero em dashes (`—`)** in viewer-facing narration or screen copy.
5. **Zero colon-reveal crutches or stock connector spam:** Cap `untungnya`, `ternyata`, `justru`, `langsung` at **max 1 per video**.
6. **Zero unverified emotion/motive claims:** Only write *"sambil tertawa"* or *"tak sanggup melepas"* if backed by a cited source in the Fact Ledger; otherwise write the action (*"menolak"*).
7. **Protect real historical quotes:** Never paraphrase inside quotation marks; keep verified quotes (`"A bottle cast into the cosmic ocean."`) intact.
8. **Allow max 1 short fact-grounded observation per video** (e.g. *"Angka itu kecil."*) so scripts stay human without sounding sterile.
9. **Fact Ledger (Mandatory Before Render — Warning Mode):** List every figure, name, date, quote, and diegetic document line in a table before rendering:
   ```text
   | Teks / Klaim | Sumber (dari user atau "perlu verifikasi") | Status |
   ```
   - Unverified items emit a **clear warning** before render (non-blocking for drafts/previews).
   - **Hard Ban on Fabricated Documents & Archival IDs:** Diegetic documents (clauses, memos, stamps, police cards) may NEVER contain invented clauses, fake rejection quotes (`"TOO NICHE"`), or fictional meeting minutes. Archival-looking ID numbers (`TAPE #`, `DWG NO.`, `REF`, clause numbers) and strategic/role lines (`STRATEGIC ROLE`, `ACQUIRING PARTY`) count as factual claims and MUST exist in `ledger.md` or be removed. Non-claim UI chrome (`PLAY ►`, `CH 03`) is allowed. If a source is missing, use a plain neutral label (`OFFER: $50,000,000`, `DECLINED`) or delete the text element.

---

## 5. BAD vs GOOD Reference Examples (Indonesian)

- **Apollo 11 (Starts with 72 KB fact, then Alarm 1202 event, 1.8–2.6 w/s, zero colon-reveal):**
  - **BAD:** `Di balik gemerlap pendaratan Bulan, satu baris kode mengubah sejarah. Untungnya, tim Margaret Hamilton menulis aturan prioritas: buang data radar, jaga mesin jalan.`
  - **GOOD:** `Komputer pendarat cuma punya 72 kilobyte memori. Radar mulai menghabiskannya. Beberapa menit sebelum mendarat, alarm menyala di kokpit. Kode 1202.`
- **Blockbuster vs Netflix (Observable actions, neutral document labels, complete ending):**
  - **BAD:** `Mereka mau menjual perusahaan seharga 50 juta dolar. Eksekutif menolaknya sambil tertawa. Blockbuster bangkrut 2010, berawal dari rapat di...`
  - **GOOD:** `September 2000 di Dallas, Netflix menawarkan perusahaannya ke Blockbuster seharga 50 juta dolar. Blockbuster menolak. Tahun 2010, Blockbuster mengajukan kebangkrutan.`

---

## 6. Scene Object & Word-Level Alignment Contract (`SCENES`)

```js
{
  id: 0, start: 0.0, dur: 4.6,
  name: '01 72KB Blueprint (K16)',
  camLabel: 'K16 Top-Down Blueprint Pan',
  trans: null, sfx: 'pop',
  narration: 'Komputer pendarat cuma punya 72 kilobyte memori. Radar mulai menghabiskannya.',
  // Optional in HTML draft previews; REQUIRED for final MP4 render:
  words: [{ w: '72', t0: 1.40, t1: 1.72 }, { w: 'kilobyte', t0: 1.75, t1: 2.25 }],
  beats: [{ text: '72 KB ROM', anchorWord: '72', offset: -0.05, hold: 0.60 }]
}
```
- **Alignment Rule:** In final MP4 renders, every kinetic beat MUST anchor to `anchorWord` from forced-aligned `words` (`Whisper` / `aeneas`), appearing `0.05s` before the spoken word and holding `>=0.30s`. Without `words`, the preview is explicitly a **draft timing** build.
- **Sidecar Captions:** Final MP4 export MUST emit off-canvas `narration.srt` (and `.vtt`) from `words` containing the full spoken narration for muted viewers and accessibility.

---

## 7. Pre-Ship Mechanical Checker

Before shipping any script or demo, run these mechanical checks (fail = rewrite, never squeeze):
1. **Word rate:** `words(narration) / dur` is `1.8–2.6` w/s (Indonesian) or `2.1–2.8` w/s (English), or `narration === ""` (`dur >= 1.5s`).
2. **Screen beat cap:** Max `5` words per beat, max `2` beats per scene, max `1` kinetic beat per scene, kinetic beats on `<=50%` of scenes, zero moral conclusions on screen.
3. **Zero duplication:** Screen shows label (number/date/place); narration explains action/cause.
4. **Zero fabricated document text:** No invented clauses, fake quotes, or unsourced stats dressed as official memos.
5. **Forensic & Automated Script Check:** Run `python ../../humanizer/scripts/forensic_residue.py` AND `python ../scripts/check_script.py <demo.html> [ledger.md]` (default exits 0 with warnings; use `--strict` to fail final renders).
