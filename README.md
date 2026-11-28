# Editorial Motion (v11) & Humanizer (v5.1) Skills

Agent skills, Canvas2D preview/export engine, governance checker, and headless render pipeline for producing 2.5D editorial documentary and photo-collage motion videos, paired with an anti-slop humanizer skill and forensic residue scanner.

## Repository Structure

```text
.
├── assets_ledger.md                        # 37-asset provenance inventory & license compliance review
├── README.md
├── channels/                               # Per-channel originality & style governance configs
│   ├── example_channel_bible.json          # Sample channel bible (niche, structures, K/T subsets, lookback)
│   └── video_ledger.json                   # Append-only log of published/draft videos for anti-repetition
├── engine/
│   ├── editorial_engine.js                 # v11 Canvas2D rig (60fps preview + ?export=1, 9:16 & 16:9, channelConfig)
│   └── preview.css                         # Interactive browser preview player layout
├── render/                                 # Decoupled headless MP4 & forced-alignment pipeline
│   ├── render.mjs                          # Playwright + FFmpeg deterministic MP4 & scene-still renderer
│   ├── colab_render.ipynb                  # Google Colab T4 GPU/EGL resumable render notebook (Drive cache)
│   ├── align_tts.py                        # TTS + Whisper forced alignment -> words.json, narration.srt/.vtt
│   └── fontconfig_colab.conf               # Linux/Colab fontconfig mapping for cross-OS font parity
├── examples/                               # 5 code-only HTML/JS showcase demos + fact ledger
│   ├── index.html
│   ├── ledger.md                           # Fact ledger (verified rows for demos 02/04/05 + audit notes for 01/03)
│   ├── 01_tulip_mania.html
│   ├── 02_apollo_11_code.html
│   ├── 03_mona_lisa_heist.html
│   ├── 04_blockbuster_netflix.html
│   └── 05_voyager_golden_record.html
└── skills/
    ├── editorial-motion/                   # Core editorial documentary skill (v11)
    │   ├── SKILL.md                        # 6-stage (+ Stage 1.5 Originality Brief) workflow & export pipeline
    │   ├── references/
    │   │   ├── visual_grammar.md           # 6-layer parallax, cutouts, 3 rotating font sets
    │   │   ├── camera_movement.md          # K01-K30, T01-T39, Movement Ledger & Mood Matrix
    │   │   ├── style_presets.md            # 4 editorial visual presets
    │   │   ├── channel_bible.md            # Channel Bible, Stage 1.5 Originality Brief & Video Ledger spec
    │   │   ├── script_and_loop_hook.md     # Pacing (1.8-2.6 w/s), Fact Ledger, word alignment
    │   │   ├── quality_gate.md             # Consolidated pre-ship QA, Cutout Edge QA, SRT sidecar
    │   │   └── assets_and_audio.md         # TextureLabs & Mixkit BGM/SFX map
    │   └── scripts/
    │       ├── check_script.py             # v11.0 mechanical, fact-ledger & channel-governance checker
    │       ├── fetch_texturelabs.py        # Auto-fetch tactile surface textures (TextureLabs.org)
    │       ├── fetch_audio.py              # Auto-fetch Mixkit BGM & tactile SFX
    │       └── test_check_script*.py       # Unit tests for mechanical checks & v11 governance rules
    └── humanizer/                          # Anti-slop writing & narration skill (v5.1)
        ├── SKILL.md                        # §0 Positive Voice Tests + blader/jooray + ID doc rules
        └── scripts/
            └── forensic_residue.py         # Automated machine-residue scanner
```

## Quick Commands

### 1. Automated Script, Fact Ledger & Channel Governance Checker (`check_script.py` v11.0)
```bash
# Draft warning mode (exits 0 with warnings)
python skills/editorial-motion/scripts/check_script.py examples/02_apollo_11_code.html examples/ledger.md

# Strict mode (exits 1 on any warning/violation)
python skills/editorial-motion/scripts/check_script.py examples/02_apollo_11_code.html examples/ledger.md --strict

# Final publish gate (implies --strict; requires every non-illustrative row to be "terverifikasi" with an http(s) URL)
python skills/editorial-motion/scripts/check_script.py examples/02_apollo_11_code.html examples/ledger.md --final

# Channel Bible + Video Ledger originality governance check against the last N videos
python skills/editorial-motion/scripts/check_script.py examples/02_apollo_11_code.html examples/ledger.md \
  --channel-bible channels/example_channel_bible.json \
  --video-ledger channels/video_ledger.json
```

### 2. Forced Alignment & Headless MP4 Render (`render/`)
```bash
# Generate TTS + Whisper word timestamps (words.json) and off-canvas captions (narration.srt / .vtt)
python render/align_tts.py --demo examples/02_apollo_11_code.html --out-dir ./out/02_apollo

# Capture scene-midpoint QA stills or render final MP4 via Playwright + FFmpeg
node render/render.mjs --demo examples/02_apollo_11_code.html --assets D:/Channel/_editorial_showcase/assets --engine-dir engine --stills --work-dir ./out/02_apollo
node render/render.mjs --demo examples/02_apollo_11_code.html --assets D:/Channel/_editorial_showcase/assets --engine-dir engine --out ./out/02_apollo.mp4 --fps 30
```
For GPU/EGL rendering with Google Drive segment caching, open [render/colab_render.ipynb](./render/colab_render.ipynb) (uses [render/fontconfig_colab.conf](./render/fontconfig_colab.conf) for consistent typography on Linux).

## Notes
- `examples/` contains **code-only** HTML/JS files for lightweight reading and review. Binary media assets (PNG cutouts, TextureLabs JPGs, Mixkit MP3s) are omitted from git and tracked in [assets_ledger.md](./assets_ledger.md); running a local preview requires placing `editorial_engine.js`, `preview.css`, and an `assets/` folder beside the HTML files.
- **v11 Highlights:**
  - `editorial_engine.js` v11: clean `?export=1` / `window.__EDITORIAL_EXPORT__` capture mode, configurable `9:16` / `16:9` canvas dimensions, `channelConfig` injection, non-silent asset loading (`window.__EDITORIAL_ASSETS__`), and render metadata exports (`window.__EDITORIAL_META__`, `window.__EDITORIAL_SCENES__`).
  - `render/` decoupled export pipeline (`render.mjs`, `colab_render.ipynb`, `align_tts.py`, `fontconfig_colab.conf`).
  - **Stage 1.5 Originality Brief**, `references/channel_bible.md`, `channels/` configs, and `check_script.py` v11.0 governance flags (`--channel-bible`, `--video-ledger`, `--strict`, `--final`).
  - Fact-checked corrections applied to demos `02`, `04`, and `05` in `examples/` + full 37-file license review in `assets_ledger.md`.
