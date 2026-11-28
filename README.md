# Editorial Motion & Humanizer Skills

Collection of Antigravity / agent skills for producing 2.5D editorial documentary and photo-collage motion videos (Vox / Johnny Harris / Manuscripter style), paired with an anti-slop humanizer skill for narration and on-screen copy.

## Repository Structure

```text
.
├── skills/
│   ├── editorial-motion/          # Core animation & editorial documentary skill (v9)
│   │   ├── SKILL.md               # 6-stage production workflow & quality gate
│   │   ├── references/
│   │   │   ├── visual_grammar.md      # 6-layer parallax stack, cutouts, textures, diegetic text
│   │   │   ├── camera_movement.md     # K01-K30 camera catalog, T01-T39 transitions, Mood Matrix
│   │   │   ├── style_presets.md       # 4 editorial visual presets
│   │   │   ├── script_and_loop_hook.md# Pacing, loop hooks, spoken narration & humanizer gate
│   │   │   └── assets_and_audio.md    # TextureLabs & royalty-free BGM/SFX map
│   │   └── scripts/
│   │       ├── fetch_texturelabs.py   # Auto-fetch tactile surface textures
│   │       └── fetch_audio.py         # Auto-fetch Mixkit BGM & tactile SFX
│   └── humanizer/                 # Anti-slop writing & narration skill (v5)
│       ├── SKILL.md               # Synthesizes blader/humanizer + jooray/humanizer + ID doc rules
│       └── scripts/
│           └── forensic_residue.py    # Automated machine-residue scanner
├── engine/
│   ├── editorial_engine.js        # Shared 60fps Canvas2D camera rig & 20 PDF transitions (T01-T37)
│   └── preview.css                # Preview player layout
└── examples/                      # 5 non-template showcase demos (HTML/JS code)
    ├── index.html
    ├── 01_tulip_mania.html        # Finance Crisis (K28, K21, K07, K25, K04 / T20, T03, T13, T01)
    ├── 02_apollo_11_code.html     # Technical Blueprint (K16, K14, K15, K10, K02 / T37, T25, T05, T11)
    ├── 03_mona_lisa_heist.html    # Crime & Mystery (K01, K18, K27, K19, K06 / T03, T12, T27, T26)
    ├── 04_blockbuster_netflix.html# Energetic Business & VHS (K05, K21, K08, K03, K25 / T36, T16, T29, T34)
    └── 05_voyager_golden_record.html # Cosmic Reflection (K17, K12, K11, K02, K24 / T23, T31, T30, T14)
```

## Notes for Reviewing Agents

Areas where feedback and suggestions are most useful:
1. **Skill architecture (`skills/editorial-motion/SKILL.md` + `references/`):** Are any rules conflicting, too rigid, or missing edge cases for real documentary production?
2. **Camera & transition diversity (`camera_movement.md` & `engine/editorial_engine.js`):** How can the Canvas2D / WebGL rig better avoid repetitive pacing and improve motion quality?
3. **Humanizer integration (`skills/humanizer/SKILL.md` & `script_and_loop_hook.md`):** Are the Indonesian documentary narration rules tight enough to prevent AI cliches without making scripts dry?
