# Voice Library

A catalog of narrator voices for the editorial-motion skill. It exists so an agent can propose a
narrator that fits a channel's niche and tone, while a human keeps the final say (voices are judged by ear).

Status: **audited (Kokoro 15 candidates) / awaiting human review**. Official Kokoro data and T4 engine benchmarks are recorded; Kokoro previews live on Google Drive until copied locally, and no voice has been human-reviewed yet.

## Layout

```text
voices/
  README.md            this file
  voices.json          one entry per voice (engine, official data, measured data, human tags, status)
  engines.json         engines allowed / under evaluation / excluded, with licence and sources
  audition/
    test_texts.md      the fixed texts every voice must read (fair comparison)
  previews/            small mono mp3 previews, named <engine>__<voice_id>.mp3 (not generated yet)
```

## Who fills what

| Block in voices.json | Filled by | Rule |
|---|---|---|
| `official` | agent, from the model's published data | cite the source; re-verify when the model version changes |
| `measured` | audition script | same test text, speed 1.0, no time-stretching |
| `human` (tags, niches, notes) | **a person, after listening** | agents never write these; they cannot hear audio |
| `status` | audition script, then a person | unaudited -> audited -> approved or rejected |
| `used_by_channels` | channel creation workflow | one entry per channel using the voice |

## Status lifecycle

1. `unaudited`: seeded from official data only.
2. `audited`: `measured.*` is filled from the audition run and the preview MP3 exists at the path recorded in `preview` (either locally under `voices/previews/` or on Google Drive until copied into the repo).
3. `approved` or `rejected`: set by a person after listening. Only `approved` voices may be offered as defaults; while none are `approved`, audited `primary_candidate` voices may be offered labeled as unreviewed (`belum direview`) alongside their preview path.

## Eligibility defaults (editable)

Derived from the official Kokoro quality grade: A to C+ is `primary_candidate`, C is `secondary_candidate`,
below C is `excluded_low_grade`, and voices with no published grade are `grade_unknown`.
The best male English Kokoro voices only reach C+, so expect female or blended voices to carry
channels that need the highest quality. A human may override this in `human.notes`.

## Using the library in the channel workflow

1. Niche -> recommended tones (data in a future `niches.json`).
2. Tone -> candidate voices: only `approved` voices whose `human.suited_niches` match, not already used by another channel (a used voice is marked, not hidden).
3. Show 2 to 3 previews and let the user pick.
4. Write the chosen `voice_profile` (engine, voice_id, speed, blend, seed, pronunciation_overrides) into the channel bible.
5. `check_script.py` already rejects two channels with identical `voice_profile`.

Variants (different speed or a blend of two voices) are separate entries with `variant_of` set.
The pool of good English voices is small, so variants are how many channels stay distinguishable.

## Licensing guardrails

- Only engines marked `active` or `candidate` in `engines.json` may be used for published videos.
- Re-check the licence on the model card before publishing. The notes here come from model cards and a vendor roundup read on 2026-11-30.
- Never clone a real person's voice without explicit, documented consent. Reference clips need a licence or consent record in `assets_ledger.md`.
- Record the engine, model version and licence of every voice used in a published video in `assets_ledger.md`.

## Open tasks

- [ ] Audition script: render `audition/test_texts.md` with every `primary_candidate` and `secondary_candidate` Kokoro voice, export previews, fill `measured`. Measure speaking rate from the spoken word count, not the on-screen word count.
- [ ] Colab T4 feasibility test for Qwen3-TTS 0.6B (VRAM, speed, CUDA driver, reproducibility of a designed voice) and for Chatterbox. Record the result in `engines.json` (`t4_status`).
- [ ] Human review pass: listen, fill `human.*`, set `status`.
- [ ] Add `niches.json` (niche -> tones -> structures -> visual presets, with risk notes).
- [ ] Decide whether previews live in git (small mp3) or are regenerated on demand.
