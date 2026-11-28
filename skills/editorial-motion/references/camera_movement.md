# Camera Movement & 2D Transition System (`editorial-motion` v10 — Anti-Template Guide)

> **Anti-Template Golden Rule:** NEVER clone the same scene skeleton, camera moves, or transitions across different videos. First lock the video's **Story Mood (Suasana Cerita)**, then pick **ONE primary camera vocabulary** (from `K01–K30`) and **ONE coherent transition language** (from `T01–T39`: `Hard Cut` / `Dissolve` as backbone + only **2–3 decorative transitions** matching that mood). One shot = one main camera motivation.

---

## 1. Complete Camera Movement Catalog (`K01–K30`)

### 1A. Basic Transform (`Position`, `Scale`, `Rotation`)
- **`K01` Push In:** Scale `100% → 112–125%` toward focal anchor. Builds focus, intimacy, rising tension.
- **`K02` Pull Out:** Scale `125–140% → 100%` ease-out. Reveals context, scale of problem, or loneliness.
- **`K03` Pan Horizontal:** Steady X-axis glide across a wide panorama/timeline (L→R = forward in time).
- **`K04` Tilt Vertikal:** Y-axis travel. Tilt Up = awe/power; Tilt Down = fall/crash/detail below.
- **`K05` Diagonal Drift:** Separate X/Y easing + subtle `100–108%` scale for organic calm motion.
- **`K06` Ken Burns Effect:** Very slow archival pan+zoom (`3–8%/s` over 4–10s) for nostalgic historical photos.
- **`K07` Camera Roll (Dutch Angle):** Rotation `3–15°` (scale `108–115%` to hide edges) for crisis/instability; return to `0°` for resolution.
- **`K08` Whip Pan:** Ultra-fast 6–10 frame X pan + directional blur inside ONE wide canvas (`whoosh` SFX).

### 1B. Parallax & Multi-Plane 2.5D
- **`K09` Parallax Multi-Plane:** 3–6 layers at distinct Z depths (`BG 0.25×`, `Mid 0.65×`, `Subject 1.0×`, `FG 1.45×`).
- **`K10` Dolly In / Dolly Out 2.5D:** True Z-axis advance where foreground exits faster than background.
- **`K11` Orbit / Arc Shot 2.5D:** Curved `15–35°` arc around a hero object with shifting parallax + specular sheen.
- **`K12` Fly-Through:** Camera punches through foreground mist/clouds/text layers that scale past & fade out.
- **`K13` Photo Parallax:** Separated subject/background photo moving `20–80px` at `108–112%` scale.
- **`K14` Z-Space Typography:** Camera glides through sequential 3D depth text planes (`Z = 0, -400, -800`).

### 1C. Perspective & Viewpoint
- **`K15` 3D Tilt (Perspective Card Tilt):** Tilted `10–30°` floating cards/UI/documents with drop shadows.
- **`K16` Top-Down / Isometric:** Analytical bird's-eye view for blueprints, maps, systems, and architecture.
- **`K17` Crane Up / Crane Down 2.5D:** Pedestal Y lift + gentle perspective reveal for grand openings/closings.
- **`K18` Dolly Zoom (Vertigo Effect):** Subject stays constant size while background stretches/compresses drastically (**use max 1× per video at climax!**).

### 1D. Lens & Focus Simulation
- **`K19` Rack Focus (Focus Pull):** Shift focus from foreground to background (or vice-versa) in ONE continuous shot using pre-baked blur layers.
- **`K20` Shallow DOF / Tilt-Shift:** Crisp center strip + blurred periphery for miniature/analytical scale.
- **`K21` Crash Zoom (Snap Zoom):** `100% → 150–250%` in 3–6 frames with sharp ease-out + radial blur + brief hold + `whoosh/hit`.
- **`K22` Lens Distortion (Fisheye/Barrel):** Subjective POV, claustrophobia, surveillance, paranoia.

### 1E. Organic & Handheld
- **`K23` Handheld Shake:** Controlled `1–2 Hz`, `8–20px` wiggle + `±0.6°` roll (scale `105%`) ONLY for raw field/crisis reconstructions.
- **`K24` Floating / Breathing Camera:** Gentle `0.3 Hz` idle drift (`100–102%` breathing) so reflective shots never freeze dead.
- **`K25` Impact Shake:** Decaying damped sinusoid `amp * exp(-decay*t) * sin(freq*t*2π)` for 8–15 frames on crashes, bangs, or shock numbers.

### 1F. Flow & Subject Tracking
- **`K26` Follow / Subject Tracking:** Camera lags slightly behind a moving subject with lead room.
- **`K27` Path Follow / Route Tracking:** Camera zoomed `150–250%` tracking a drawing route line across a map/floorplan (includes Vox **Document/Map Pan**).
- **`K28` Scroll Tracking:** Vertical/horizontal infographic scroll with ease-out → hold → ease-in rhythm.
- **`K29` Infinite Zoom:** Exponential multi-scale dive (`scale = exp(k*t)`) across macro→micro worlds.
- **`K30` Match Move:** Graphics/labels pinned directly onto moving surfaces.

---

## 2. Complete 2D Transition Catalog (`T01–T39`)

- **2A Basic Cuts:** `T01` Hard Cut · `T02` Jump Cut (`100→115%`) · `T03` Smash Cut (silence→loud contrast) · `T04` Cutaway/Insert
- **2B Editing Cuts:** `T05` Match Cut (shape/color/motion) · `T06` Match on Action · `T07` J-Cut · `T08` L-Cut · `T09` Cross-Cut (A-B-A-B) · `T10` Montage/Rhythmic Cut
- **2C Fade & Dissolve:** `T11` Cross Dissolve · `T12` Dip to Black · `T13` Dip to White (Flash Frame) · `T14` Additive/Film Dissolve
- **2D Motion:** `T15` Slide/Push · `T16` Whip Pan Transition · `T17` Zoom Through · `T18` Spin/Rotation · `T19` Speed Ramp
- **2E Archival & Texture 2D:** `T20` Paper Tear · `T21` Ink Bleed · `T22` Page Turn · `T23` Film Burn · `T24` Brush Stroke Wipe
- **2F Geometric & Shape:** `T25` Linear Wipe (`0°/45°/90°`) · `T26` Iris Wipe · `T27` Radial/Clock Wipe · `T28` Shape Reveal · `T29` Slice/Blinds
- **2G Lens & Optical:** `T30` Blur/Defocus · `T31` Light Leak / Lens Flare · `T32` Fisheye Warp
- **2H Digital & Glitch:** `T33` Glitch · `T34` RGB Split · `T35` Pixelate/Mosaic · `T36` TV Static / VHS Tracking
- **2I Object & Motion Graphics:** `T37` Object Scale-Through (enter a frame/screen/window) · `T38` Liquid/Fluid Matte · `T39` Shape Morph / Stinger

---

## 3. Anti-Template Mood Matrix (Mandatory Selection Table)

Before writing a single scene, pick the matching row — **never mix conflicting styles** (e.g., never mix VHS Glitch + Paper Tear + Liquid in one film):

| Story Mood (Suasana Cerita) | Primary Camera Moves | Coherent Transition Language |
| :--- | :--- | :--- |
| **Nostalgia & Sejarah** (Warm, reflective) | `K06` Ken Burns, `K13` Photo Parallax, `K24` Floating, slow `K01` | `T11` Cross Dissolve, `T14` Additive Dissolve, `T23` Film Burn, `T20` Paper Tear |
| **Ketegangan & Misteri** (True-crime, sharp contrast) | Slow `K01`, `K19` Rack Focus, `K18` Dolly Zoom (1×), `K27` Route Tracking | `T03` Smash Cut, `T12` Dip to Black, `T27` Clock/Radial Wipe, `T26` Iris Wipe |
| **Energik & Informatif Cepat** (Business, versus, modern) | `K08` Whip Pan, `K21` Crash Zoom, `K28` Scroll Tracking, `K03` Pan | `T15` Slide/Push, `T16` Whip Pan, `T29` Slice/Blinds, `T36` VHS / `T34` RGB Split |
| **Sains & Penjelasan Teknis** (Engineering, systems) | `K16` Top-Down/Blueprint, `K15` 3D Tilt, `K14` Z-Space Type, `K10` Dolly 2.5D | `T37` Object Scale-Through, `T25` Linear Wipe, `T05` Match Cut, `T01` Hard Cut |
| **Kekacauan & Krisis** (Market crash, disaster) | `K28` Escalation Scroll, `K21` Crash Zoom, `K07` Camera Roll, `K25` Impact Shake, `K04` Tilt Down | `T03` Smash Cut, `T20` Paper Tear, `T13` Dip to White (Flash), `T01` Hard Cut |
| **Reflektif & Kosmik / Filosofis** (Awe, space, poetry) | `K17` Crane Up 2.5D, `K12` Fly-Through, `K11` Orbit 2.5D, `K02` Pull Out, `K24` Breathing | `T23` Film Burn, `T31` Light Leak, `T30` Defocus Blur, `T14` Additive Dissolve |

---

## 4. Non-Negotiable Execution Rules
1. **No Repeated Video Skeleton:** Vary opening hooks and structures (don't start every video with `Year + Cutout + Newspaper + Board + Quote`).
2. **Screen Direction Consistency:** Keep horizontal travel direction consistent across cuts (L->R = forward/future; R->L = flashback).
3. **Zero Empty Canvas Edges:** Whenever rotating (`K07`) or shaking (`K25`), scale background layers `114-120%`.
4. **Readability Hold:** Allow at least `0.3s` per important word before moving/transitioning away.
5. **Pre-Baked 60fps Performance:** Never call `ctx.filter` per-frame inside live loops; pre-bake blurred/grayscale layers once on load.
6. **Movement Ledger (Mandatory Before Coding Scenes):** Create a `[scene | K | T]` table before writing scene code and enforce:
   - **(a)** No identical `K` code in two consecutive scenes.
   - **(b)** No `K` code used more than `2×` per 20-60s video (`K18` Dolly Zoom max `1×`).
   - **(c)** Decorative transitions (anything other than `T01` Hard Cut / `T11` Cross Dissolve) capped at **max 3 distinct codes per video**, and **never combine two glitch-family codes (`T33-T36`)** in the same video.
   - **(d)** Mood Matrix is a starting point, NOT a deterministic template: pick 1 Mood Matrix row, then deliberately swap **at least 1 `K` and 1 `T`** with codes outside that row, noting the narrative reason in the ledger.
   - **(e)** Downweight `K` and `T` codes already used in the previous video of the same project.
