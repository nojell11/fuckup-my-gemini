# TextureLabs, Cutouts & Automatic Royalty-Free Audio/SFX (`editorial-motion`)

This skill sources tactile surfaces from **TextureLabs.org** via **`/browser`** (visible Chrome session, saved into the reusable local archive `D:\Channel\_assets\textures\`) and fetches 100% login-free commercial royalty-free music & SFX from **Mixkit** using `scripts/fetch_audio.py` (while also supporting local **Epidemic Sound** tracks if you drop them in `D:\Channel\_assets\`).

---

## 1. TextureLabs Acquisition via `/browser` (`https://texturelabs.org/`)
> **Policy (v13+):** Do **NOT** use `scripts/fetch_texturelabs.py` for normal downloads — automated `curl` requests trigger SiteGround anti-bot (`sgcaptcha`). Always check the local archive first, and download missing textures directly via **`/browser`** in the user's visible Chrome window.

### Workflow:
1. **Check local archive first:** Look in `D:\Channel\_assets\textures\` (`paper/`, `wood/`, `halftone/`, `film_grain/`, `grunge/`) for genuine pre-downloaded TextureLabs textures that already pass `asset_pipeline.py` entropy/autocorrelation QA.
2. **Download missing textures via `/browser`:**
   - Ensure `/browser` is connected to the user's Google Chrome (`chrome://inspect/#remote-debugging`, `127.0.0.1:9222`).
   - Open `https://texturelabs.org/` directly in Chrome. If a SiteGround/Cloudflare security check requires user interaction, **STOP and let the user complete it directly in Chrome** (never attempt to bypass or solve CAPTCHAs).
   - Browse the needed category URL directly and download the full-resolution JPG/PNG into `D:\Channel\_assets\textures\<category>\`:
     - **Paper:** `https://texturelabs.org/?ct=666` → `D:\Channel\_assets\textures\paper\`
     - **Wood:** `https://texturelabs.org/?ct=673` → `D:\Channel\_assets\textures\wood\`
     - **Film:** `https://texturelabs.org/?ct=681` → `D:\Channel\_assets\textures\film_grain\`
     - **Grunge:** `https://texturelabs.org/?ct=663` (or Subtle Grunge `?tagid=515`) → `D:\Channel\_assets\textures\grunge\`
     - **Halftones:** `https://texturelabs.org/?tagid=805` → `D:\Channel\_assets\textures\halftone\`
     - **Ink/Paint & Print Distress:** `?ct=669` / `?tagid=509`
3. **Log exact provenance:** Record each downloaded file's exact `https://texturelabs.org/textures/<slug>/` page URL, `TextureLabs Free License`, `sha256`, and `status: "real"` in `assets_registry.json` and `assets_ledger.md`, then verify with `scripts/asset_pipeline.py validate`.
4. **Zero Silent Fallback:** If `/browser` is unavailable or blocked, **STOP and ask the user** (`A`: use verified local archive, `B`: enable `/browser` or download manually in Chrome, `C`: approve an alternate real photographic CC0 source tagged `USER_APPROVED_FALLBACK`). Never generate synthetic PIL/NumPy noise.

| Folder | What to Download from TextureLabs.org | How to Apply in Scenes |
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

## 3. 3-Category Cutout & Prop Asset Preparation (`D:\Channel\_assets\cutouts\`)
Combine **authentic archival/editorial photos** (Public Domain / Wikimedia) with **parallel bespoke studio stills from the `image-generator` subagent** so no episode falls back to sparse boxed photos or primitive Canvas drawings.

### Mandatory 3 Asset Categories per Video
1. **Hero Subject Cutouts (`1.0×` speed):** Focal objects, machines, artifacts, or figures isolated on clean solid backdrops (`#FFFFFF` or `#000000`) so they can overlap giant Z-Sandwich typography cleanly.
2. **Contextual Foreground DOF Props (`1.3–1.8×` speed, pre-baked `8–18px` blur):** Near-lens contextual props (e.g. rear-view period crowd, overhead coffee mug, magnifying glass, desk rim) that enter, animate, and sweep across the lens for `fg_lens_occlusion_wipe` transitions.
3. **Grounded Interactive / Puppetry Props (`6–12fps` stepped stop-motion):** Articulated props split into separate PNG parts when needed (`hand_left` + `hand_right`, `crowd_left` + `crowd_right`, `hand_pen`) and **always paired with their physical anchor** (e.g. typing hands positioned directly over a real `keyboard` cutout, writing hand touching the document — never floating in empty air).

### Prompting, Segmentation & Provenance Rules
- **Clean Solid Backdrop Prompts:** When invoking `image-generator`, explicitly request an isolated editorial/archival studio photograph centered on a **clean solid `#FFFFFF` (white) or `#000000` (black) background** matching the episode's era & lighting (never ask `image-generator` for TextureLabs base surfaces — textures MUST come from TextureLabs via `/browser` or verified local archive).
- **Real Alpha Segmentation & Dark/Light QA:** Segment every archival and `image-generator` image with `scripts/cutout_pipeline.py` (`rembg` + alpha-masked halo decontamination), inspect `cutout_qa_sheet.png` on **both dark AND light checkerboards**, and verify zero white/black halos or rectangular bounding-box masks.
- **Registry Provenance:** Record each bespoke cutout/prop in `assets_registry.json` with `kind: "cutout"` or `"prop"`, `source: "subagent:image-generator (<subject>)"`, `license: "AI studio asset (project-owned)"`, `sha256`, and `status: "real"` (avoid wording like `"pil"`, `"synthetic"`, `"generated"`, or `"fallback"` in `source` so it is cleanly distinguished from forbidden synthetic texture fallbacks), and log it in `assets_ledger.md`.
- **Scene Lighting Match:** Match every cutout to the scene via consistent color grade (e.g., B&W halftone for `vox-editorial-grid`, warm Kodak tone for `retro-cutout-desk`) and grounded contact/drop shadow (`rgba(0,0,0,0.35)` matching scene light direction).
