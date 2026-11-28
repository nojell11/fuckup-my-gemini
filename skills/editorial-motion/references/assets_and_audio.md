# TextureLabs, Cutouts & Automatic Royalty-Free Audio/SFX (`editorial-motion`)

This skill automatically fetches tactile surfaces from **TextureLabs.org** and 100% login-free commercial royalty-free music & SFX from **Mixkit** using the bundled scripts in `scripts/` (while also supporting local **Epidemic Sound** tracks if you drop them in `D:\Channel\_assets\`).

---

## 1. Automatic TextureLabs Fetcher (`https://texturelabs.org/`)
Run the bundled script to download free textures automatically into `D:\Channel\_assets\textures\`:

```bash
python C:\Users\A\.gemini\config\skills\editorial-motion\scripts\fetch_texturelabs.py --query paper --limit 3 --out D:\Channel\_assets\textures\paper
python C:\Users\A\.gemini\config\skills\editorial-motion\scripts\fetch_texturelabs.py --query wood --limit 2 --out D:\Channel\_assets\textures\wood
python C:\Users\A\.gemini\config\skills\editorial-motion\scripts\fetch_texturelabs.py --query halftone --limit 2 --out D:\Channel\_assets\textures\halftone
python C:\Users\A\.gemini\config\skills\editorial-motion\scripts\fetch_texturelabs.py --query film --limit 2 --out D:\Channel\_assets\textures\film_grain
```

| Folder | What to Fetch from TextureLabs.org | How to Apply in Scenes |
| :--- | :--- | :--- |
| `textures/paper/` | Grid paper, vintage newsprint, crumpled paper, fine archival stock | Base background (`100%` opacity) + subtle torn-edge paper masks for headlines |
| `textures/wood/` | Dark walnut / aged desk wood grain | Overhead/tabletop background with radial vignette (`darken edges 35%`) |
| `textures/halftone/` | Halftone dot screens, newsprint dots, distressed ink | Multiply/overlay (`15–35%` opacity) over cobalt blue/cream backgrounds & B&W cutouts |
| `textures/film_grain/` | 35mm film grain, subtle dust & scratches | Global top overlay (`Screen` or `Overlay` blend mode, `4–8%` opacity, shifted randomly at 8–12fps) |
| `textures/grunge/` | Distressed ink, concrete, canvas weave | Alpha mask on giant display numbers (`17 MONTHS`, `1983`) so text feels printed, not sterile |

---

## 2. Automatic Login-Free Royalty-Free Music & SFX (`Mixkit` / Optional `Epidemic Sound`)

### Mandatory Owner Music Selection Gate
**Never lock a single BGM silently.** Before final audio mixing, always fetch **2–3 documentary / background music candidates** (`--limit 3`) and present them to the owner with clickable file links, mood description, and recommended fit so the owner can listen and choose their preferred soundtrack:

```bash
# Fetch 3 documentary/BGM options for the owner to pick from:
python C:\Users\A\.gemini\config\skills\editorial-motion\scripts\fetch_audio.py music --query dramatic --limit 3 --out D:\Channel\_assets\music
# (Also try: cinematic, suspense, calm, funky, dark, uplifting)

# Tactile SFX by keyword (whoosh, paper, pop, click, camera, clock, boom, glitch)
python C:\Users\A\.gemini\config\skills\editorial-motion\scripts\fetch_audio.py sfx --query whoosh --limit 2 --out D:\Channel\_assets\sfx
python C:\Users\A\.gemini\config\skills\editorial-motion\scripts\fetch_audio.py sfx --query paper --limit 2 --out D:\Channel\_assets\sfx
```

### Music Selection by Mood
- **Investigative / Crime / Crypto (`vox-editorial-grid`):** Minimal pulsing bass, muted pluck, subtle ticking percussion (95–115 BPM) — builds tension without fighting the voice.
- **Retro / Gaming / Pop History (`retro-cutout-desk`):** Warm analog synth groove or lighthearted documentary pluck (100–120 BPM).
- **Biography / Philosophy (`monochrome-archival`):** Sparse neo-classical piano, soft cello/strings, generous silence on emotional beats.
- **Versus / Sports / Business (`halftone-versus`):** Punchy funk/hip-hop instrumental groove with crisp snare hits (105–125 BPM) — cut shots directly on the snare/beat!

### Mandatory Sound-to-Motion SFX Cue Map
**Rule:** Every major visual entrance or transition MUST have a paired tactile SFX (mixed `-12dB` to `-18dB` below voice so it feels crisp, never harsh):

| Visual Event | Required SFX Type (Epidemic Sound) |
| :--- | :--- |
| Whip-pan / fast slide transition | `whoosh_fast` / `swish_paper` |
| Newspaper / document / folder appears | `paper_rustle` / `page_flip` |
| Yellow highlighter sweeps text | `marker_swipe` / `chalk_stroke` |
| Number / tape label / cutout pops in | `soft_pop` / `camera_shutter` / `typewriter_key` |
| Plot twist / malware split / shock stat | `low_boom` / `glass_crack` / `glitch_hit` |
| Money counter / clock spinning | `cash_counter_tick` / `clock_wind_fast` |
| Emotional silence / rack-focus pause | Brief **music dip / mute (0.5–1.0s)** + subtle room tone |

### Audio Mix Targets
- **Narration (Voice):** Dominant center (`-14 LUFS` target), crisp high-pass at `80Hz`, light compression.
- **BGM:** Ducked automatically `-14dB` to `-18dB` under speech; swells gently `+4dB` during 0.5–1.5s visual pauses or transitions.
- **SFX:** Short, dry, tactile peaks aligned to the **exact frame** (`±1 frame`) of visual impact.

---

## 3. Cutout Asset Preparation (`D:\Channel\_assets\cutouts\`)
- Prefer **authentic archival/editorial photos** (or generate bespoke studio stills with `image-generator` using clean neutral backgrounds for easy cutout).
- Remove background cleanly to transparent `.png` (feathered edge `0.5–1px` so edges never look jagged).
- Match every cutout to the scene's lighting via:
  1. Consistent color grade (e.g., B&W halftone for `vox-editorial-grid`, warm Kodak tone for `retro-cutout-desk`).
  2. Soft contact/drop shadow (`rgba(0,0,0,0.35)`, offset matching the scene's light direction).
