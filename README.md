# Editorial Motion (v12 Audio-First) & Humanizer (v6.0) Skills

Agent skills, Canvas2D preview/export engine, audio-first local TTS + Whisper forced-alignment pipeline (`Kokoro` / `Chatterbox` → `timing.json`), governance checker, and headless Google Colab MP4 render pipeline for producing 2.5D editorial documentary and photo-collage motion videos for international English audiences (with Indonesian as secondary `--lang id` mode).

## Audio-First Workflow (Mandatory Order)

```text
script.json (narration + narration_spoken)
  -> align_tts.py (Kokoro/Chatterbox at 1.0x natural speed, ZERO atempo + Whisper)
  -> timing.json (natural per-scene clip_dur + breath_pause, words[], anchorWord)
  -> check_script.py --timing timing.json (trim script if pacing warns; never speed up voice)
  -> build HTML/Canvas visuals locked to timing.json
  -> render.mjs --timing timing.json --vo voiceover.wav --resume -> final 1080x1920 MP4 + .srt/.vtt
```

> **Hard Rule:** Never build scene visuals before `timing.json` exists and passes pacing checks. Never apply `atempo` speed-up to force narration into a scene.

## Repository Structure

```text
.
├── assets_ledger.md                        # 37-asset provenance inventory + TTS model licensing & cloning policy
├── README.md
├── engine/
│   ├── editorial_engine.js                 # v12 Canvas2D rig (English UI, ?export=1, 9:16/16:9, __EDITORIAL_TIMING__)
│   └── preview.css                         # Interactive browser preview player layout
├── render/                                 # Decoupled headless MP4 & Colab pipeline
│   ├── render.mjs                          # Playwright + FFmpeg deterministic MP4 renderer (--stills, --resume, --timing, --vo)
│   ├── colab_render.ipynb                  # Google Colab T4 notebook (setup, Voice Audition cell, Kokoro+Whisper, render)
│   ├── align_tts.py                        # Wrapper delegating to skills/editorial-motion/scripts/align_tts.py
│   └── fontconfig_colab.conf               # Linux/Colab fontconfig mapping (Impact->Anton, Georgia->Gelasio, etc.)
├── examples/                               # 5 code-only English HTML/JS showcase demos + script.json + fact ledger
│   ├── index.html
│   ├── ledger.md                           # English Fact Ledger (verified/needs verification/illustrative prop)
│   ├── 02_apollo_11_code.script.json       # Pilot single-source script (narration + narration_spoken + on_screen)
│   ├── 01_tulip_mania.html
│   ├── 02_apollo_11_code.html
│   ├── 03_mona_lisa_heist.html
│   ├── 04_blockbuster_netflix.html
│   └── 05_voyager_golden_record.html
├── voices/                                 # Narrator voice library, engine registry, audition texts & previews
└── skills/
    ├── editorial-motion/                   # Core editorial documentary skill (v12 Audio-First + Stage 0 Channel Gate)
    │   ├── SKILL.md                        # Stage 0 Channel Gate + Audio-first 6-stage (+ Stage 1.5) workflow
    │   ├── data/                           # Draft Channel Gate catalogs (niches.json, tones.json, structures.json)
    │   ├── templates/                      # Channel bible, unified video ledger, CHANNEL_ROOT config & blank video templates
    │   ├── references/
    │   │   ├── visual_grammar.md           # 6-layer parallax, cutouts, 3 rotating font sets
    │   │   ├── camera_movement.md          # K01-K30, T01-T39, Movement Ledger & Mood Matrix
    │   │   ├── style_presets.md            # 4 editorial visual presets
    │   │   ├── channel_bible.md            # Channel Bible (voice_profile), Stage 1.5 Originality Brief & Video Ledger
    │   │   ├── script_and_loop_hook.md     # English pacing (2.1-2.8 w/s), script.json, timing.json, ID appendix
    │   │   ├── quality_gate.md             # Audio-first pre-visual gate, Cutout Edge QA, sidecar SRT/VTT
    │   │   └── assets_and_audio.md         # TextureLabs & Mixkit BGM/SFX map
    │   └── scripts/
    │       ├── channel_manager.py          # Deterministic Channel Gate CLI (init, scan, create, link, validate, next-video, record-video)
    │       ├── align_tts.py                # Kokoro/Chatterbox/Edge TTS + Whisper forced alignment -> timing.json + .srt/.vtt
    │       ├── check_script.py             # Mechanical, Fact Ledger, --timing pacing & --channel-root/--account governance checker
    │       ├── fetch_texturelabs.py        # Auto-fetch tactile surface textures (TextureLabs.org)
    │       ├── fetch_audio.py              # Auto-fetch Mixkit BGM & tactile SFX
    │       └── test_check_script*.py       # Unit tests (parser, English connectors, timing.json, voice_profile, ledger)
    └── humanizer/                          # Anti-slop writing & narration skill (v6.0 English-First)
        ├── SKILL.md                        # §0 Positive Voice Tests + English Documentary TTS rules + ID appendix
        └── scripts/
            └── forensic_residue.py         # Automated machine-residue scanner
```

## Quick Commands

### 1. Stage 3 — Audio-First Local TTS + Whisper Forced Alignment (`align_tts.py`)
```bash
# Dry-run natural-rate timing.json check (no TTS/GPU needed)
python skills/editorial-motion/scripts/align_tts.py \
  --script examples/02_apollo_11_code.script.json \
  --out-dir ./out/02_apollo --dry-run

# Local Kokoro TTS (Apache 2.0, primary) + Whisper word alignment -> voiceover.wav + timing.json + .srt/.vtt
python skills/editorial-motion/scripts/align_tts.py \
  --script examples/02_apollo_11_code.script.json \
  --channel-bible skills/editorial-motion/templates/channel_bible.template.json \
  --engine kokoro --voice bm_george --lang en \
  --out-dir ./out/02_apollo

# Optional expressive Chatterbox TTS (MIT, PerTh watermarked)
python skills/editorial-motion/scripts/align_tts.py \
  --script examples/02_apollo_11_code.script.json \
  --engine chatterbox --lang en --out-dir ./out/02_apollo
```

### 2. Automated Script, Fact Ledger, Measured Audio Pacing & Governance Checker (`check_script.py`)
```bash
# Default English (--lang en) check against Fact Ledger
python skills/editorial-motion/scripts/check_script.py examples/02_apollo_11_code.html examples/ledger.md

# Audio-first pacing check using real measured durations from timing.json
python skills/editorial-motion/scripts/check_script.py examples/02_apollo_11_code.html examples/ledger.md \
  --timing ./out/02_apollo/timing.json --strict

# Final publish gate via Channel Gate (--channel-root + --account resolves bible, unified Short+Long ledger & registry voice uniqueness)
python skills/editorial-motion/scripts/check_script.py examples/02_apollo_11_code.html examples/ledger.md \
  --timing ./out/02_apollo/timing.json \
  --channel-root "$CHANNEL_ROOT" --account <account_id> --video-meta <video_meta.json> \
  --final

# Channel Gate management (init, scan, create, link, validate, next-video, record-video)
python skills/editorial-motion/scripts/channel_manager.py --channel-root "$CHANNEL_ROOT" init
python skills/editorial-motion/scripts/channel_manager.py --channel-root "$CHANNEL_ROOT" scan
python skills/editorial-motion/scripts/channel_manager.py --channel-root "$CHANNEL_ROOT" validate

# Run full unit test suites
python -m unittest discover -s tests -p "test_*.py" -v
python -m unittest discover -s skills/editorial-motion/scripts -p "test_*.py" -v
```

### 3. Headless MP4 Render (`render/render.mjs` & Google Colab T4)
```bash
# Fast scene-midpoint stills QA (verifies [FONT OK] metrics and 13/13 assets)
node render/render.mjs --demo examples/02_apollo_11_code.html --assets <assets_dir> --engine-dir engine --work-dir ./out/02_apollo --stills

# Full resumable MP4 render locked to timing.json + voiceover.wav (BGM ducked -16 dB + scene SFX)
node render/render.mjs --demo examples/02_apollo_11_code.html --assets <assets_dir> --engine-dir engine \
  --work-dir ./out/02_apollo --timing ./out/02_apollo/timing.json --vo ./out/02_apollo/voiceover.wav \
  --out ./out/02_apollo_11_code.mp4 --fps 30 --resume
```
For Google Colab T4 GPU execution—including the **Voice Audition cell** (comparing multiple Kokoro voices + a Chatterbox sample saved to Drive)—open [render/colab_render.ipynb](./render/colab_render.ipynb).

## Voice Library (`voices/`)
The [voices/](./voices/README.md) directory is the canonical narrator catalog and TTS engine registry for channel setup, keeping official model metadata (`voices/voices.json`), commercial-safety and T4 feasibility status per engine (`voices/engines.json`), standardized audition texts (`voices/audition/test_texts.md`), and compact audition previews (`voices/previews/`) in one place. Consult `voices/README.md` for the `unaudited -> audited -> approved | rejected` lifecycle and licensing guardrails before selecting a channel `voice_profile`; only human-approved voices should be proposed for production channels.

## Notes
- `examples/` contains **code-only** HTML/JS/JSON files. Binary media assets (PNG cutouts, TextureLabs JPGs, Mixkit MP3s) are omitted from git and documented in [assets_ledger.md](./assets_ledger.md).
- **TTS License Policy:** **Kokoro** (Apache 2.0) is primary; **Chatterbox** (MIT, embeds PerTh watermark) is optional for expressive reads; **`edge-tts`** is for fast drafts only; **OmniVoice is strictly forbidden** due to CC-BY-NC non-commercial model weights.
