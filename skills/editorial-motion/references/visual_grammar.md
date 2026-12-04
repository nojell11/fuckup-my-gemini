# Visual Grammar & Anti-Slop Rules (`editorial-motion` v14 — Bespoke Custom Scenes Standard)

These craft rules separate amateur "AI-generated boxes" and repetitive single-template loops from studio-grade editorial motion graphics (*Apollo 11 AGC* / *Broad Street 1854* / *Manuscripter v2* / *Vox* / *Johnny Harris*).

## 0. The Bespoke Custom-Scene Standard (`mode: "custom_scenes"` — Primary Architecture)
> **Approved Reference Bar:** *`02_apollo_11_code.mp4`* & *`001-1854-broad-street-pump-handle` v2* (`mountEditorialPreview` + custom `renderScene` per scene).

- **1 Scene = 1 Distinct Visual World (Zero Cookie-Cutter Loops):** Never force all scenes through one identical centered Z-Sandwich + corner-blur formula. Build each scene as its own motivated physical stage:
  - *Atmospheric Hook Stage* (e.g. foggy street + Z-Sandwich year behind hero cutout + swinging DOF lantern)
  - *Archival Desk & Investigation Stage* (mahogany surface + pinned engraving + open ledger + tally bar + animated hand with pen + ink stamp)
  - *Map / Blueprint Path-Tracking Stage (`K27` / `K16`)* (high-res real map/schematic tracked to exact real coordinates + erupting data markers + see-through magnifying glass / reticle)
  - *Two-World Horizontal Whip-Pan Comparison (`K08`)* (2160px side-by-side contrasting worlds connected by one fluid camera whip)
  - *Museum / Archival Closure Stage (`K02`)* (spotlight evidence tray + brass registration frame + calm pull-out closure)
- **Strict Zero Hero/Prop Asset Repetition Across Scenes:** Every bespoke cutout hero, archival scene photo, and contextual foreground prop belongs to **1 dedicated scene only**. Never recycle the same blurred crowd or lantern across 3–5 scenes just to fill a layer slot.
- **Z-Sandwich & Shallow DOF Are Tools, Not Mandates on Every Frame:** Use Z-Sandwich typography + shallow foreground DOF where it serves the story (typically 1–2 hook/climax scenes), not mechanically copied across 10 consecutive beats.
- **Whisper Anchor-Driven Stage Action (`getAnchorLocalT`):** `timing.json` word timestamps MUST trigger concrete visual events on stage (reticle lock, ink stamp slam, map bars erupting, whip pan trigger, evidence drop) rather than merely popping up static text.
- **Mandatory Vision QA Before User Handoff:** Always capture at least 2–3 keyframes per scene (before cue → word entrance + camera axis → climax) via headless Playwright and visually inspect the contact sheet with `read_file` before presenting to the user.

## 0B. v14.2 Craft Standards: Multi-Axis Camera, Word-Synced Entrances, Transition Variety & Diegetic SFX
1. **Anti-Zoom-Loop Camera Discipline:** Never default every scene to slow `zoom: 1.00 -> 1.14`. Assign visibly distinct camera axes across consecutive scenes (e.g. `K25` Crane-Down + Dutch Tilt → `K14` Vertical Tilt-Down Crane → `K08` Horizontal Whip-Pan Track → `K11` 2.5D Orbital Roll Sweep → `K12` Macro Slide-to-Overhead Crane-Out). Oversize backgrounds/scrims (`-800..W+800`) so wide pans/rolls never expose black edges.
2. **Word-Synced Foreground & Hero Entrances:** Never leave secondary heroes or foreground DOF props parked passively from `lt = 0.0`. Keep them off-screen until `getAnchorLocalT(sc, '<spoken_word>')`, then animate their physical arrival right as the narrator speaks that word (e.g. warning beacon enters on `"alarm"`, radar scope rises on `"ground radar"`, red phone slams in on `"strike alert"`, satellite glides in on `"Oko"`).
3. **Full Cinematic Transition Variety:** Rotate boldly across all allowed custom-scene transitions (`T34_rgbSplit`, `T29_sliceBlinds`, `T31_lightLeak`, `T30_defocusBlur`, `T20_paperTear`, `T25_linearWipe`, `T16_whipPan`, `T26_irisWipe`, `T27_radialWipe`, `T36_vhsStatic`, `T37_objectScaleThrough`) with zero consecutive repeats and low overlap vs prior channel episodes.
4. **Bespoke Diegetic SFX (`sfx_cues.json`) + Voice-First Audio Mix:** Disable lazy 1-generic-SFX-per-scene boundary hits (`sfx: null`). Synthesize or source story-specific diegetic SFX (klaxons, radar sonar pings, rotary phone bells, countdown ticks, rubber stamp slams, orbital shimmers) synced to exact Whisper word timestamps in `sfx_cues.json`, wired identically in both interactive preview and FFmpeg final mix. Keep narration dominant (`-14.0 LUFS` broadcast master), with diegetic SFX tucked cleanly at `vol: 0.16–0.28` and BGM at `0.10–0.13` so SFX never mask the voiceover.

## 1. Multi-Speed Depth Parallax & Real Cutout Craft (NEVER Use Flat Images)
> **Core Rule:** *Vox doesn't use flat images. Every scene is layers: **background, subject, foreground, then text, texture, and grain on top**. The layers move at slightly different speeds, which gives it depth. One flat collage cut apart looks papery.*

Every single shot MUST be engineered as a separated 6-layer depth stack with differential camera motion (parallax):
1. **Background Layer (`0.2x–0.4x` camera speed):** Distant environment or tactile surface, slightly softer/darker to push it back in Z-space.
2. **Subject Layer (`1.0x` camera speed):** Sharp photographic/AI PNG cutout (`cutouts/`) with grounded contact shadow and consistent color grade — **NEVER** draw real-world objects (mugs, crowds, keyboards, hands, consoles) using crude flat Canvas/SVG primitives (`ctx.arc`, `ctx.fillRect`).
3. **Foreground Layer (`1.3x–1.8x` camera speed):** Real photographic PNG prop near the lens edge (blurred crowd, coffee mug, joystick, basketball, microphones) moving slightly faster than the subject AND given subtle independent life (bob/tilt).
4. **Text Layer (Integrated — NO Generic Subtitle Boxes):** **NEVER** place a generic dark rectangular subtitle box at the bottom of the screen. Integrate typography directly into negative space, over dark clothing/subjects, or **depth-masked between Background and Subject** (`1983`, `SECOND`), revealing **word-by-word** in sync with narration.
5. **Texture Layer (Global Overlay):** Subtle TextureLabs paper/halftone/grunge texture (`Multiply`/`Overlay`, `10–25%`) binding all visual planes together.
6. **Grain Layer (Topmost):** Animated 35mm film grain (`4–8%` opacity, shifting at 8–12fps) so every layer feels captured on the same physical film stock.

## 1B. Cutout Puppetry, Narrative Prop Grounding & Stepped Stop-Motion (Never Static Stickers!)
Static photo cutouts MUST feel alive AND physically grounded in the narrative:
- **Narrative Prop Grounding Rule (Zero Floating/Meaningless Elements):** Every prop and shape MUST have a real physical & narrative reason to exist:
  - Hands typing MUST sit directly over a real **laptop/keyboard** cutout (never typing in empty air).
  - A writing hand MUST physically touch the paper/quote being circled or underlined.
  - A yellow redaction bar is ONLY allowed when deliberately redacting **eyes or classified text** — never drop a decorative yellow rectangle floating aimlessly over a photo.
- **Hero Subject Physical Entrance:** Never leave a hero foreground cutout frozen in place — give it motivated physical entry (e.g., a rocket rising smoothly from bottom like liftoff, a console settling onto the desk, a newspaper dropping into frame).
- **Anchored Digit-by-Digit / Letter-by-Letter Reveals:** When revealing hero years (`1962`, `1983`, `2014`), stamp each digit sequentially (`1 → 19 → 196 → 1962`) anchored to the full string's bounding box so digits never shift sideways mid-reveal.
- **Pivot-Point Puppetry & Stepped Stop-Motion (`6–12 fps`):** Split interactive subjects into movable parts (*left hand + right hand*, *arm + pen*, *crowd groups*) and animate subtle rotation (`±1.5°–4°`) and bounce (`±4–10px`) on stepped frames (`Math.floor(t * 8)` or `10 fps`) around anatomical pivots.
- **Physical Paper & Torn Edges:** Documents, newspapers, and archival cards must feature organic torn/deckled edges and dense realistic columns.

## 1C. Zero-PPT Continuous Transitions (Overlap Compositing & Foreground Motivation)
**Never cut like isolated PowerPoint slides.** In real editorial video (Vox / Manuscripter v2), scenes flow inside one continuous camera world:
- **Overlap Both Scenes During Transitions (`0.35–0.50s`):** Render the outgoing shot AND incoming shot simultaneously during transitions — never cut to a blank frame or slide an isolated card over emptiness.
- **Motivated Camera & Object Transitions (Mix All 4):**
  1. **Z-Axis Photo/Detail Dive:** Zoom aggressively (`1.0× → 2.8×`) straight into a photo, newspaper image, clock center, or laptop screen in Shot A to seamlessly emerge inside Shot B.
  2. **Foreground Lens-Occlusion Wipe:** Accelerate a blurred foreground prop (crowd rising across lens, coffee mug sweeping past, hand wiping across) to physically conceal the cut into the next topic.
  3. **Continuous World Camera Pan / Dolly:** Place Shot A and Shot B side-by-side in one virtual canvas and pan smoothly across (`tx: 0 → -W`) with zero seam, letting foreground props exit at `1.8×` speed.
  4. **Color-Wall / Split-Curtain Wipe:** Swipe a bold halftone accent wall (like *Jordan → 17 MONTHS*) or split-screen panels directly across the live outgoing shot while it is still moving.
- **Foreground Enter → Act → Exit Rule (Never Glued!):** Every foreground prop (`crowd`, `mug`, `hands`, `pen`) MUST enter on a spring/ease curve (`0.0–0.45s`), perform stepped stop-motion life in the middle, and **actively exit or sweep across the lens (`last 0.45s`) to usher in the next shot**.
- **Staggered Choreography:** Never pop all elements in at `t=0` — stagger beats (`0.0s` BG + Subject → `0.35s` tape label → `0.75s` highlighter sweep / hand-drawn arrow → `1.2s` word-by-word punch phrase).

## 2. Tactile Surface Rule (TextureLabs Always On)
- **Never** leave a raw flat `#FFFFFF`, `#000000`, or `#F5F5F5` background.
- Every shot must sit on a physical-feeling surface from **TextureLabs.org**:
  - *Grid paper / newsprint* for investigative & tech stories
  - *Dark wood grain* for retro tech, history, and desk storytelling
  - *Electric blue / cream halftone* for high-contrast comparisons & sports/business
  - *Fine lined archival paper + 35mm film grain* for biographies & philosophy
- Overlay a subtle `3–6%` animated film grain or paper texture at 8–12fps (*texture boil*) across the entire frame to glue all layers together.

## 3. Depth Masking (The Z-Sandwich)
Create instant 3D cinematic depth in 2D space by sandwiching typography between layers:
1. **Layer 1 (Back):** Tactile background (slightly blurred or darkened).
2. **Layer 2 (Middle):** Giant hero number or word (`1983`, `2014`, `SECOND`, `$6.3B`) with subtle drop shadow or distressed ink texture.
3. **Layer 3 (Front):** Sharp PNG cutout of the hero subject (person, console, hand holding artifact) overlapping the lower/middle portion of the text.

## 4. Foreground Shallow Depth-of-Field (DOF) Blur
Place one contextual object close to the "camera lens" at the bottom/side edges with `gaussian blur (8–18px)`:
- Examples: blurred crowd holding phones, blurred basketball edge, blurred Atari joystick, blurred coffee mug rim, blurred press microphones.
- Move the foreground blurred object slightly faster than the midground during camera pans (*2.5D parallax*).

## 5. Strict Functional Color Discipline
Never use rainbow colors. Lock each video to a monochrome/neutral base + **1 to 3 functional accents**:
- **Yellow (`#FACC15` / `#FDE047`):** Highlighter sweeps, redacted eye bars, money counters, time wedges.
- **Red (`#DC2626` / `#EF4444`):** Antagonist silhouette (*selective color*), danger/malware, emotional serif emphasis, date badges (`1995`, `2026`).
- **Cobalt Blue (`#2563EB`):** Hand-drawn arrows, dotted connection paths, circled annotations.

## 6. High-Contrast Editorial Typography (3 Rotating Font Pairings)
Never hardcode the same `Impact + Georgia + Consolas` trio into every video. Pick **one** of these 3 pairing sets per video (and never reuse the previous video's set in the same project), always declaring cross-OS system fallbacks:
1. **Set A — Grotesque + Editorial Serif (Investigative / Modern Finance):**
   - Labels/Headlines: `'Inter', 'Helvetica Neue', 'Segoe UI', Arial, sans-serif` (weight `800–900`, tight uppercase tape-strip)
   - Narrative Punch: `'Playfair Display', 'Georgia', 'Times New Roman', serif` (`italic 700`)
2. **Set B — Slab / Technical + Archival Mono (Engineering, Space, Science, Blueprints):**
   - Labels/Headlines: `'Rockwell', 'Roboto Slab', 'Cambria', Georgia, serif` (`700–900`)
   - Data/Callouts: `'JetBrains Mono', 'Consolas', 'Courier New', monospace` (`600–700`)
3. **Set C — Condensed Impact + Handwritten / Archival Script (Crime, Vintage Media, Business Versus):**
   - Labels/Headlines: `'Oswald', 'Arial Narrow', 'Impact', 'Arial Black', sans-serif` (`800–900`)
   - Annotations/Notes: `'Caveat', 'Segoe Script', 'Brush Script MT', Georgia, serif` (or crisp archival italic serif)

- **Micro Source Citations:** Tiny muted italic serif in the top-left corner (`Source: NASA, July 1969`) — only cite verified sources from the Fact Ledger.

## 7. Tactile Transitions & Micro-Motion
- **Whip-Pan + Motion Blur:** Fast directional slide between scenes (150–250ms) with horizontal/vertical blur and subtle **Chromatic Aberration (RGB split)** at peak velocity.
- **Physical Metaphors:** Instead of fading out, *tear* a photo in half, *shatter* a folder with jagged crack lines, *sweep* a yellow highlighter left-to-right, *spin* an analog clock sector, or *drop* cutouts with light bounce physics.
- **Rack Focus:** Blur out the current shot while fading/sharpening into the next (ideal for emotional/archival stories).

## 8. Pacing Discipline
- **Shorts / Reels (9:16):** New visual beat every **1.5–3.0 seconds**. Never hold a static frame longer than 3 seconds without a zoom, highlight, new cutout, or camera shift.
- **YouTube Long-Form (16:9):** New visual beat every **4–7 seconds**, with a major visual/chapter reset every **45–60 seconds**.
