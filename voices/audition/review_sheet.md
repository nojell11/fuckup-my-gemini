# Kokoro Voice Audition — Human Review Sheet

- **Audition date:** 2026-11-30
- **Settings:** Kokoro-82M, `speed=1.0`, ZERO time-stretch/`atempo`, 24 kHz mono WAV -> 64 kbps mono MP3 (0.5s pause between Texts A, B, C).
- **Test texts:** `A+B+C` from [test_texts.md](./test_texts.md)
- **`spoken_wps` formula:** `sum(spoken_word_count for texts A, B, C) / sum(raw_clip_dur_s for texts A, B, C); excludes synthetic inter-clip silence in preview MP3`
- **Previews total size:** `0.00 MB` (0 MP3 files; within 15 MB budget)

> **Human Review Instructions:** Listen to each MP3 preview in order, then fill the five empty columns on the right. Agents NEVER fill `human.*` or set `approved`/`rejected`.

## Tag Vocabulary (for `Character Tags`)

Sourced from `skills/editorial-motion/data/tones.json` (`preferred_human_tags` & `avoid_human_tags`) so manual review tags align with automated tone matching:
- **Preferred tags:** `archival`, `articulate`, `authoritative`, `calm`, `cinematic`, `clean`, `clear`, `conversational`, `crisp`, `curious`, `deep`, `documentary`, `dry`, `engaging`, `friendly`, `gentle`, `intimate`, `journalistic`, `measured`, `neutral`, `precise`, `reflective`, `serious`, `sharp`, `slow`, `steady`, `suspenseful`, `warm`, `witty`
- **Avoid / caution tags:** `aggressive`, `announcer`, `breathy`, `bubbly`, `cartoonish`, `cold`, `fast`, `harsh`, `hyper`, `melodramatic`, `monotone-flat`, `overly-emotional`, `perky`, `robotic`, `rushed`, `sleepy`, `theatrical`, `whispery`

| voice_id | Eligibility | Official Grade | Preview | spoken_wps | Integrated LUFS | Pitch p10-p90 (Hz) | Misread / Misrecognized Words | Character Tags | Suited Niches | Avoid Niches | Decision (approve/reject) | Notes |
|---|---|---|---|---:|---:|---|---|---|---|---|---|---|
| `af_heart` | primary_candidate | A | [kokoro__af_heart.mp3](../previews/kokoro__af_heart.mp3) | 2.87 | -25.2 | 166-250 | [A] A G C (missed) |  |  |  |  |  |
| `af_bella` | primary_candidate | A- | [kokoro__af_bella.mp3](../previews/kokoro__af_bella.mp3) | 2.71 | -24.0 | 172-248 | [A] A G C (missed); [A] alarm -> alarmed |  |  |  |  |  |
| `af_nicole` | primary_candidate | B- | [kokoro__af_nicole.mp3](../previews/kokoro__af_nicole.mp3) | 1.87 | -24.7 | 139-178 | None |  |  |  |  |  |
| `af_aoede` | primary_candidate | C+ | [kokoro__af_aoede.mp3](../previews/kokoro__af_aoede.mp3) | 2.93 | -21.4 | 153-233 | [A] A G C -> GC |  |  |  |  |  |
| `af_kore` | primary_candidate | C+ | [kokoro__af_kore.mp3](../previews/kokoro__af_kore.mp3) | 2.96 | -22.0 | 118-210 | [A] A G C -> GC; [A] alarm -> alarmed |  |  |  |  |  |
| `af_sarah` | primary_candidate | C+ | [kokoro__af_sarah.mp3](../previews/kokoro__af_sarah.mp3) | 2.86 | -23.9 | 147-258 | None |  |  |  |  |  |
| `af_alloy` | secondary_candidate | C | [kokoro__af_alloy.mp3](../previews/kokoro__af_alloy.mp3) | 3.18 | -26.3 | 120-172 | [A] A G C -> GC |  |  |  |  |  |
| `af_nova` | secondary_candidate | C | [kokoro__af_nova.mp3](../previews/kokoro__af_nova.mp3) | 3.23 | -30.3 | 138-197 | None |  |  |  |  |  |
| `am_fenrir` | primary_candidate | C+ | [kokoro__am_fenrir.mp3](../previews/kokoro__am_fenrir.mp3) | 3.00 | -22.4 | 101-215 | [A] alarm -> alarmed |  |  |  |  |  |
| `am_michael` | primary_candidate | C+ | [kokoro__am_michael.mp3](../previews/kokoro__am_michael.mp3) | 2.60 | -27.1 | 93-160 | [A] the (missed) |  |  |  |  |  |
| `am_puck` | primary_candidate | C+ | [kokoro__am_puck.mp3](../previews/kokoro__am_puck.mp3) | 3.07 | -22.5 | 90-178 | [A] A G C -> GC |  |  |  |  |  |
| `bf_emma` | primary_candidate | B- | [kokoro__bf_emma.mp3](../previews/kokoro__bf_emma.mp3) | 3.01 | -23.3 | 155-212 | [A] A G C (missed) |  |  |  |  |  |
| `bf_isabella` | secondary_candidate | C | [kokoro__bf_isabella.mp3](../previews/kokoro__bf_isabella.mp3) | 2.99 | -21.3 | 173-240 | [A] the (missed); [A] program -> programme |  |  |  |  |  |
| `bm_fable` | secondary_candidate | C | [kokoro__bm_fable.mp3](../previews/kokoro__bm_fable.mp3) | 3.20 | -26.1 | 83-154 | [A] the (missed) |  |  |  |  |  |
| `bm_george` | secondary_candidate | C | [kokoro__bm_george.mp3](../previews/kokoro__bm_george.mp3) | 2.74 | -25.0 | 110-168 | [A] A G C -> GC |  |  |  |  |  |
