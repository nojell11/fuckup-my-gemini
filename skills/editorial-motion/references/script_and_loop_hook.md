# Scriptwriting, Pacing, Humanizer Audit & Loop Hooks (`editorial-motion` v9)

Editorial documentaries hold retention through **concrete facts + spoken reporter rhythm + visual proof**, never puffed-up philosophy or chatbot drama.

Every script and on-screen text string in `editorial-motion` v9 must pass the **Humanizer Two-Pass Audit** (from the `humanizer` skill) before rendering.

---

## 1. Word-Count & Pacing Targets

Natural calm documentary narration runs at **~2.3 to 2.7 words per second** (English) or **~2.0 to 2.4 words per second** (Indonesian):

- **20–23s Short/Reel (5 scenes):** ~45–55 words total (**8–12 words per 4–5s scene**)
- **35s Short/Reel:** ~80–95 words (12–16 visual beats)
- **50s Short/Reel:** ~115–135 words (18–24 visual beats)

Leave **0.4–0.7s of breathing room** on major visual slams (stamps, smash cuts, alarm flashes) so the viewer hears the SFX and reads the artifact instead of getting talked over.

---

## 2. The 5-Beat Editorial Narrative Arc

1. **0–3s: The Concrete Paradox Hook**
   - Drop straight into a specific year, room, object, or impossible price. Zero throat-clearing (`Let's explore`, `Pernahkah kamu tahu`, `Di era modern ini`).
   - *Examples:*
     - *"Februari 1637. Satu umbi bunga di Amsterdam harganya lebih mahal dari rumah tepi kanal."*
     - *"In 1983, Atari dug a trench in New Mexico and buried its own unsold cartridges."*
     - *"Senin pagi, 21 Agustus 1911. Empat kait besi di Louvre kosong, dan tidak ada yang sadar."*
2. **Proof & Grounding (Seconds 3–10)**
   - Anchor with a real date, place, price, or archival artifact (`Haarlem, 3 Februari 1637`, `MIT Instrumentation Lab, 1969`, `Dallas, September 2000`, `Source: BBC`).
3. **Escalation / Mechanism (Middle 50%)**
   - Show *how* it happened step by step through physical objects and numbers: paper contract -> empty auction room -> 99% plunge; radar spam -> Alarm 1202 -> Priority Executive drops low-priority task; $50M term sheet -> $800M late fees -> red envelope.
   - Never explain an abstract theme when you can name the physical mechanism.
4. **The Twist / Climax (Final 25%)**
   - Reveal the concrete human or numerical consequence: 28 hours before anyone noticed the Mona Lisa was gone; 30 seconds of lunar fuel left; $0 bankrupt vs $300B market cap; 15,4 miliar mil dari Bumi.
5. **The Loop Hook Ending (Final 2–4s)**
   - **Never end on a symmetrical moral epigram** (`X fell. Y endured.`, `Bunganya layu. Polanya abadi.`). End on a sharp concrete fact or a clean loop:
   - **Type A (Seamless Infinite Loop, best for Shorts/Reels):** The final spoken clause flows grammatically back into the opening line (e.g., end: *"...semuanya berawal dari satu rapat di Dallas pada..."* -> start: *"September 2000. Netflix datang menawarkan diri seharga 50 juta dolar."*).
   - **Type B (Circular Fact / Open Question):** Return to the opening frame with one concrete twist that reframes it (e.g., *"Sampai hari ini, Voyager 1 masih melaju 61 ribu kilometer per jam, membawa salam berbahasa Indonesia di luar Tata Surya."*).

---

## 3. Integrated Editorial Typography Rules (NO Separate Bottom Subtitle Track)

Reference pieces like Vox, Johnny Harris, *Binance Heist*, and *Atari E.T.* never glue a permanent CapCut subtitle bar across the bottom glass. Text *is* part of the graphic design:

- **Zero Redundancy (Document = Text):** When an archival ledger, term sheet, DSKY display, or police dossier is on screen, let the artifact carry the numbers and labels. Do not repeat the same sentence as a bottom caption.
- **Diegetic Camera-Space Placement (`inside withCam`):** Typography pans, zooms, tilts, and shakes inside the camera world.
- **2–5 Words Max per Visual Beat:** Pair a crisp archival tag or tape-strip (`HAARLEM • 3 FEB 1637`, `ALARM 1202`) with a short italic serif line (`Tak ada yang menawar.`, `28 jam tak disadari.`).
- **Complementary Split (`On-Screen Copy` vs `SCENES[i].narration`):**
  - **On-screen diegetic copy** = visual anchor (date, figure, artifact label, 2–4 word factual punch).
  - **`narration` field** = the human reporter voice connecting *why* and *how* between those anchors. Never copy-paste the exact screen text into `narration`, and never dump a 20-word paragraph onto the canvas.
- **Dynamic Negative-Space & 9:16 Safe Margins:** Keep hero typography inside the center 70% vertical safe zone (clear of the bottom 20% Shorts/Reels UI and right-edge action icons).

---

## 4. The Humanizer Two-Pass Editorial Audit (Mandatory in v9)

Before locking any `SCENES` array (both diegetic strings and `narration` fields), run the Humanizer two-pass loop:

### Pass 1: Strip AI Slop Patterns
1. **Zero Not-X-but-Y contrasts:** Kill `Not just X, but Y`, `Bukan sekadar X, melainkan Y`, `Bukan hanya X, tapi juga Y`. State the real thing directly.
2. **Zero symmetrical mic-drop epigrams:** Kill `X wilted. Y endured.`, `X built an empire, and destroyed it.`, `Satu kode. Menyelamatkan pendaratan.` Replace with what literally happened.
3. **Zero puffed-up significance or fake morals:** Kill `menjadi pengingat abadi`, `pelajaran dari krisis pertama`, `mengubah segalanya selamanya`, `created a global icon`, `di balik gemerlap`, `sebuah simbol`, `a golden horizon cast into the dark`.
4. **Zero em dashes (`—`) in spoken scripts or editorial punchlines:** Replace with a period, comma, or clean visual divider (`•`, `:`) in HUD/archival tags.
5. **Zero decorative arrows (`→`) or chatbot buzzwords in copy:** Avoid `ignites pivot`, `zero margin for error`, `dekade disrupsi`, `poetic cosmic odyssey`.
6. **Zero anaphoric negated staccato runs:** Kill `No broken glass. No alarm ever rang.` or `No signup, no tracking, no ads.` State the concrete detail instead (`Ia cukup melepas empat kait besi dan keluar lewat pintu belakang.`).
7. **Zero fabricated facts:** Never invent a quote, dollar figure, or date just to sound specific. Only use verified historical facts.
8. **Protect real historical quotes:** Do NOT alter genuine attributed quotes (`"The Eagle has landed."`, Carl Sagan's `"a bottle cast into the cosmic ocean"`). Strip the AI fluff *around* them, not the quote itself.

### Pass 2: The Coffee Table Read-Aloud Test
Read the entire 5-scene `narration` track aloud at normal speaking speed as if telling a curious friend over coffee:
- Would a real journalist actually say *"Bunganya layu. Polanya abadi."* out loud? No. Would they say *"Tiga bulan kemudian, harga bunga itu tinggal 50 gulden. Banyak kontrak tak pernah dibayar."*? Yes.
- Check **sentence length variety**: mix a 12-word setup with a 5-word factual turn. If every scene has the exact same two-clause cadence, break it.
- Check **language consistency**: keep Indonesian narration in natural spoken Indonesian (using `ternyata`, `padahal`, `justru`, `lalu` where natural, and Indonesian number separators `5.200`, `15,4 miliar`), while authentic historical artifacts (`MUSÉE DU LOUVRE`, `ALARM 1202`, `OFFER: $50,000,000`) may remain in their original archival English/French.

---

## 5. BAD (AI Slop) vs GOOD (Human Reporter Voice) Playbook

### A. Indonesian Spoken Narration (`SCENES[i].narration`)

- **Tulip Mania (1637)**
  - **BAD (AI Slop):** `Tulip bukan sekadar bunga biasa, melainkan sebuah simbol keserakahan manusia. Bunganya layu, namun polanya tetap abadi menjadi pengingat di era modern.`
  - **GOOD (Human Reporter):** `Februari 1637 di Amsterdam, satu umbi Semper Augustus ditawar 5.200 gulden. Lebih mahal dari rumah tepi kanal. Tiga bulan kemudian, harganya jatuh ke 50 gulden dan pasar lelang langsung macet.`

- **Apollo 11 AGC (1969)**
  - **BAD (AI Slop):** `Di balik gemerlap pendaratan Bulan, tersembunyi keajaiban kode yang mengubah segalanya selamanya. Tanpa ruang untuk kesalahan, satu baris kode menyelamatkan sejarah.`
  - **GOOD (Human Reporter):** `Tiga menit sebelum menyentuh Bulan, komputer Apollo yang memorinya cuma 72 kilobyte tiba-tiba penuh. Untungnya, tim Margaret Hamilton sudah menulis aturan prioritas: buang data radar yang tak perlu, jaga mesin pendarat tetap jalan.`

- **Mona Lisa Heist (1911)**
  - **BAD (AI Slop):** `Tak ada kaca pecah. Tak ada alarm berbunyi. Pencurian paling berani ini mengubah lukisan biasa menjadi ikon global yang tak lekang oleh waktu.`
  - **GOOD (Human Reporter):** `Senin pagi, 21 Agustus 1911, saat Louvre tutup untuk perawatan, Vincenzo Peruggia tinggal mengangkat Mona Lisa dari empat kait besinya. Baru 28 jam kemudian petugas sadar dindingnya kosong, karena mereka mengira lukisannya sedang difoto.`

- **Blockbuster vs Netflix (2000)**
  - **BAD (AI Slop):** `Denda keterlambatan membangun kerajaan mereka, sekaligus menghancurkannya. Ini bukan sekadar soal bisnis film, melainkan pelajaran abadi tentang disrupsi.`
  - **GOOD (Human Reporter):** `September 2000, pendiri Netflix terbang ke Dallas dan menawarkan perusahaannya ke Blockbuster seharga 50 juta dolar. Eksekutif Blockbuster menolaknya sambil tertawa. Saat itu, 800 juta dolar setahun masih masuk dari denda telat kaset.`

- **Voyager Golden Record (1977)**
  - **BAD (AI Slop):** `Meluncur menembus kegelapan kosmos yang puitis, piringan emas ini menjadi bukti nyata keindahan kemanusiaan di tengah kesunyian abadi antarbintang.`
  - **GOOD (Human Reporter):** `Tahun 1977, NASA memasang piringan tembaga berlapis emas selebar 30 sentimeter di badan Voyager 1. Isinya rekaman 90 menit musik, detak jantung manusia, dan salam dalam 55 bahasa, termasuk bahasa Indonesia.`

### B. English Spoken Narration (Vox / Johnny Harris Register)

- **BAD (AI Slop):** `It wasn't just a heist; it was a watershed moment that forever reshaped the cultural landscape. No shattered glass. No blaring sirens. Just an empty wall.`
- **GOOD (Human Reporter):** `On a Monday morning in August 1911, while the Louvre was closed for cleaning, a former handyman lifted the Mona Lisa off four iron hooks, hid it under his white smock, and walked out the front door. Nobody noticed for 28 hours.`

- **BAD (AI Slop):** `At its core, the $50 million meeting reveals a timeless truth: legacy giants fail when efficiency becomes a trap.`
- **GOOD (Human Reporter):** `In September 2000, Reed Hastings flew to Dallas and offered to sell Netflix to Blockbuster for $50 million. Blockbuster passed. Late fees were bringing in $800 million a year, and nobody in that room wanted to kill the golden goose.`

### C. Diegetic On-Screen Copy (2–5 Words per Beat)

| Context | BAD (AI Slop on Canvas) | GOOD (Concrete Editorial Screen Copy) |
| :--- | :--- | :--- |
| Tulip Mania closing | `Bunganya layu. / Polanya abadi.` | `Mei 1637: turun ke 50 fl.` / `Utangnya tak pernah dibayar.` |
| Tulip Mania tape | `PELAJARAN DARI KRISIS PERTAMA` | `AMSTERDAM • MEI 1637` |
| Apollo 11 closing | `Satu prioritas kode. / Menyelamatkan pendaratan.` | `Tugas radar dibuang.` / `Eagle mendarat dengan 30 detik bahan bakar.` |
| Apollo 11 callout | `→ ZERO MARGIN FOR ERROR` | `4 KB RAM • 72 KB ROM` |
| Mona Lisa opener | `No broken glass. / No alarm ever rang.` | `Louvre tutup hari Senin.` / `Empat kait besi kosong.` |
| Mona Lisa footer | `THE THEFT THAT CREATED A GLOBAL ICON` | `HILANG 2 TAHUN • DITEMUKAN DI FLORENCE, 1913` |
| Blockbuster clash | `LATE FEES BUILT AN EMPIRE — AND DESTROYED IT.` | `$800M DARI DENDA TELAT` / `TERLALU BESAR UNTUK DILEPAS` |
| Blockbuster opener | `NETFLIX WALKED IN TO SELL. / Blockbuster held the remote.` | `TAWARAN $50 JUTA` / `DITOLAK DALAM 45 MENIT` |
| Voyager opener | `A golden horizon cast into the dark.` | `Piringan tembaga 30 cm, diluncurkan 1977.` |

---

## 6. Scene Object Contract (`SCENES` Array)

Every `editorial-motion` v9 HTML demo should attach its humanized spoken voiceover directly to each scene object so reviewers, TTS pipelines, and preview HUDs share one source of truth:

- `id`, `start`, `dur`, `name`, `camLabel`, `trans`, `sfx` (existing engine fields)
- `narration`: 8–12 words of plain, concrete, read-aloud-tested Indonesian (or English) documentary narration synced to that scene's visual beat.

---

## 7. Pre-Ship Anti-Slop Checklist

Before approving any script or demo file, verify all seven items:

1. **Zero em dashes (`—`)** in `narration`, `drawSerifPunch`, `drawTapeReveal`, titles, and summaries.
2. **Zero banned cliches** (`not just... but`, `bukan sekadar... melainkan`, `tak ayal`, `pengingat abadi`, `di balik gemerlap`, `mengubah segalanya`, `sebuah simbol`).
3. **Zero symmetrical mic-drop closers** (`X fell. Y endured.`, `X layu. Y abadi.`). Every ending lands on a real date, number, consequence, or seamless loop.
4. **Zero fabricated specifics** (every figure, date, and quote is verified; real quotes stay intact).
5. **Diegetic + Narration synergy:** On-screen copy stays 2–5 words and complements `narration` without repeating it verbatim.
6. **Natural pacing & rhythm:** 8–12 Indonesian words per 4–5s scene, varied sentence length, passes the coffee-table read-aloud test.
7. **Forensic residue clean:** No invisible Unicode (`U+200B`, `U+00AD`), no Cyrillic/Greek homoglyphs, no chatbot tokens (`oai_citation`, `utm_source=chatgpt.com`), no unfilled `[placeholders]`.
