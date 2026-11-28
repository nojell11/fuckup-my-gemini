# Editorial Motion (v10) & Humanizer (v5.1) Skills

Agent skills for producing 2.5D editorial documentary and photo-collage motion videos, paired with an anti-slop humanizer skill and forensic residue checker.

## Repository Structure

```text
.
├── skills/
│   ├── editorial-motion/          # Core editorial documentary skill (v10)
│   │   ├── SKILL.md               # 6-stage workflow & export status
│   │   ├── references/
│   │   │   ├── visual_grammar.md      # 6-layer parallax, cutouts, 3 rotating font sets
│   │   │   ├── camera_movement.md     # K01-K30, T01-T39, Movement Ledger & Mood Matrix
│   │   │   ├── style_presets.md       # 4 editorial visual presets
│   │   │   ├── script_and_loop_hook.md# Pacing (1.8-2.6 w/s), Fact Ledger, word alignment
│   │   │   ├── quality_gate.md        # Consolidated pre-ship QA, Cutout Edge QA, SRT sidecar
│   │   │   └── assets_and_audio.md    # TextureLabs & Mixkit BGM/SFX map
│   │   └── scripts/
│   │       ├── fetch_texturelabs.py   # Auto-fetch tactile surface textures
│   │       └── fetch_audio.py         # Auto-fetch Mixkit BGM & tactile SFX
│   └── humanizer/                 # Anti-slop writing & narration skill (v5.1)
│       ├── SKILL.md               # §0 Positive Voice Tests + blader/jooray + ID doc rules
│       └── scripts/
│           └── forensic_residue.py    # Automated machine-residue scanner
├── engine/
│   ├── editorial_engine.js        # 60fps Canvas2D camera rig & 20 transitions (T01-T37)
│   └── preview.css                # Preview player layout
└── examples/                      # 5 code-only HTML/JS demos (for reading/review)
    ├── index.html
    ├── 01_tulip_mania.html
    ├── 02_apollo_11_code.html
    ├── 03_mona_lisa_heist.html
    ├── 04_blockbuster_netflix.html
    └── 05_voyager_golden_record.html
```

## Notes
- `examples/` contains **code-only** HTML/JS files for lightweight reading and review. Binary media assets (PNG cutouts, TextureLabs JPGs, Mixkit MP3s) are omitted from git; running a preview locally requires placing `editorial_engine.js`, `preview.css`, and an `assets/` folder beside the HTML files.
- Updated to **v10** incorporating external review feedback: Fact Ledger (warning mode, zero fabricated clauses/quotes), §0 Positive Voice Tests, strict `1.8-2.6 w/s` Indonesian pacing, Movement Ledger (<=3 decorative transitions, zero double-glitch), word-level alignment contract, Cutout Edge QA, 3 rotating font sets, and off-canvas `narration.srt` sidecar requirement.
