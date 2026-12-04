---
name: bentokit
description: "Create Apple-grade release Bentos (3840x2160 20x12 grid) and 4-panel social carousels (4800x1500) using BentoKit: Apple Icon Composer (ictool --design-generation 27) icons, real 3D MacBook/iPhone/iPad/Studio Display hardware frames, 3D tilted real UI stages, directional edge-peeks, concentric ripples/sonic arcs, real SwiftUI Liquid Glass hero/glyphs/keycaps, zero outlines/slop, and automated linting."
---

# BentoKit: Apple-Grade Bento Cards & Carousels

Build crisp, Apple-keynote-grade release Bentos (`3840 x 2160`, `3200 x 2000`) and 4-panel swipeable social carousels (`4800 x 1500` -> four `1200 x 1500` panels) customized for any product via `brand.json`.

Before composing a slide, read `apple-bento/spec.md` and `CATALOG.md`.

## 0. One-Prompt Autonomous Workflow (`"Use BentoKit for my next release"`)

When the user says `"use BentoKit for my next release"` (or `"make a Bento and carousel for v2.4"`) in ANY repository, execute end-to-end without asking for boilerplate:

1. **Auto-discover the repo first:** Run `python3 apple-bento/tools/discover_brand.py <repo_root> --write-brand brand.json`.
   - Read every discovered brand doc (`AGENTS.md`, `CLAUDE.md`, `DESIGN*.md`, existing `brand.json`).
   - **NEVER override an existing brand with generic defaults.** Adopt the project's existing on-brand wallpapers, color palette, custom fonts, and real `.icon` / app icons automatically.
2. **Identify what is genuinely new:** Read the discovered `release/notes/upcoming.md`, `CHANGELOG.md`, and recent `git log <last-tag>..HEAD` so every tile showcases real new/upgraded features.
3. **Capture real app UI (never fake mockups):** Follow `project.ui_capture_strategy` (offscreen compiled SwiftUI/AppKit views for macOS/iOS at 3x; real 2x-3x headless element captures for web; real 3x terminal output for CLI).
4. **Rotate template & vary tile craft:** Pick `template_rotation.recommended_next_template` so consecutive Bentos never repeat the same 20x12 grid. Mix subtle procedural backgrounds (`bg.rings`, `bg.dot_matrix`, `bg.radial_ticks`, `bg.caustic_bands`, `bg.sonic_arcs`, `bg.pulse_rings`), cutout-matched bezels (`tools/bezel.py`), dual-edge corner peeks, and `staggered-pills` on tall control tiles.
5. **Render, lint, and visually inspect everything:** Render 4K Bento (`3840 x 2160`) + 1600w web card + 4-panel social carousel (`carousel-b`), verify `lint.py` exits `0` with `0` errors, inspect `hero-proof.png` at 400% and every rendered Bento/carousel image directly before handing off.

## 1. Mandatory Anti-Slop & Icon Composer Gate (NON-NEGOTIABLE)

Every tile is rejected if ANY of the following appear:

1. **SOTA Multi-Layer Apple Icon Composer (`ictool --design-generation 27`) ONLY for app and tool icons.**
   - NEVER use flat CSS, HTML, or SVG rounded rectangles as macOS/iOS app or tool icons.
   - NEVER stamp a white SF Symbol onto a generic circle or rounded-square backplate (cookie-cutter icon slop!). The icon tile itself IS the background fill (`fill-specializations`); never paint an inner plate.
   - NEVER author crude primitive clip-art (triangles, stick figures, rings with dots). Follow Apple Icon Composer craft: 2 to 4 overlapping semantic groups (`glass: true`, front translucency `0.36-0.44`, `refractivity: 0.55-0.65`, `depth: 0.30-0.35`, back body translucency `0.15-0.22`, flat `glass: false` rules/pointers/dots), 600-820 keylines centered on `(512, 512)`, and real `sym2svg` CoreGlyphs or precision hardware silhouettes via `apple-bento/tools/make_icon.py custom spec.json` rendered with `ictool --platform macOS --design-generation 27`.
2. **ZERO outlines and ZERO card borders anywhere.**
   - NEVER put stroke borders (`strokeBorder`, `1px solid`, `border`) around cards, pills, inner boxes, or dark focal elements.
   - NEVER wrap a floating UI element inside an extra bordered card box (float the element directly on the tile with clean tonal contrast and subtle depth).
3. **ZERO muddy drop shadows on white tiles.**
   - Keep `"shadow": false` on tonal pills/cards sitting on white tiles (`#F2F4F8` tonal fill on `#FFFFFF` tile gives crisp Apple contrast without dirty grey halos). Reserve soft shadows for floating elements over coloured wallpapers or dark tiles.
4. **ZERO clipped or wrapped micro-text.**
   - Every timer, metric, keycap, and badge MUST use single-line tabular numerals (`monospacedDigit`, `lineLimit(1)`, `white-space: nowrap; font-variant-numeric: tabular-nums`) so numbers like `24:00` NEVER wrap across lines.
   - Never slice mid-line through text or icons on an edge peek (`render-peek`); adjust `peek_cut` and `peek_width_frac` so the cut lands cleanly below the focal rows or in a natural gap.
5. **Photorealistic Hardware Bezels + Strict Cutout Matching (`proled` / `notch` / `notchless` / `dynamic-island`) + Bold Edge-Peeks.**
   - NEVER use low-poly plastic procedural 3D laptops. ALWAYS composite real screenshots into the bundled photorealistic transparent-screen hardware bezels (`apple-bento/bezels/` via `apple-bento/tools/bezel.py`: `mbp16-proled-black`, `mbp16-proled-black-nopill`, `mbp16-black-notch`, `macbook-neo-citrus`, `macbook-air-midnight`, `studio-xdr-light`, `studio-xdr-dark`, `imac-green`, `iphone-titanium`) or crisp 3D-tilted real UI stages (`bin/tilt3d`).
   - **100% Cutout-Match Rule (fail-closed):** Always pass `--screenshot-cutout` to `bezel.py` so hardware and screenshot cutouts match 1:1. Put physical-notch screenshots ONLY in `notch` bezels (`mbp16-black-notch`, `macbook-air-midnight`), ProLED / notchless / Dynamic Island desktop screenshots ONLY in `proled`, `proled-nopill`, or `notchless` bezels (`mbp16-proled-black-nopill`, `macbook-neo-citrus`, `studio-xdr-light`, `studio-xdr-dark`, `imac-green`), and iPhone screenshots in `iphone-titanium`.
   - **Edge-to-Edge Screen Fill & Bold Edge-Peeks:** Always pass edge-to-edge full-screen captures (NEVER wrapped in dark window padding that fakes a thick bezel!). Never shrink hardware bezels or tilted UI cards into tiny centered stamps floating in empty whitespace. Render them **larger and bolder** and let them **peek neatly out of a tile edge or corner**: `bottom-right` for MacBooks/Studio Displays with label cleanly above; `top` center-top for tall cards like Floating Player or fanned 3D stacks with label centered below; `top-right` for 3D tilted UI cards (accounting for `tilt3d`'s transparent shadow margin so the card visibly bleeds off **BOTH the top edge AND the right edge**, zero awkward top white gap); `bottom` for iPhone over sonic arcs or full-width hardware duos.
6. **Smooth Native Apple WWDC25 Liquid Glass Heroes (`glass-milky`, single-pass `.regular` white `0.55`).**
   - Always use single-pass `.glassEffect(.regular)` tinted pure white `0.55`, `stack=1`, `shadow=0` via `tools/hero.sh` so macOS 27 Core Animation renders smooth frosted Apple WWDC25 Liquid Glass with crisp glowing specular rims and soft optical wave transmission (verify on 400% `hero-proof.png`).
   - NEVER use `.clear` on hero wordmarks (`.clear` runs an unfrosted caustic that collides down narrow letter strokes like `K`, `o`, `r`, `a`, `3` into chiseled plastic creases), NEVER use `--stack 2`, and NEVER add dark drop-shadow halos behind hero glass letters.
7. **ZERO AI slop copy or decoration.**
   - No ALL-CAPS eyebrow labels (`NEW FEATURE`), no sparkle icons/emojis, no redundant status badges, no fake CSS-drawn MacBooks/notches, no `"&"` (write `"and"`), no straight quotes (use `’`, `“`, `”`), and zero em dashes (`U+2014`).

## 2. Brand Setup (`brand.json`)

Read `brand.json` first for:
- `name`, `hero_word` (include major version on releases, e.g. `"Lumina 2"`), `version`, `channel`, `social_handle`.
- `colors`: `primary`, `secondary`, `accent_gradient` (horizontal left-to-right stops for version lockup and glyph rows), `field` (`#E9E9E9`), `surface_light`, `surface_dark`, `ink_light`, `ink_dark`.
- `typography`: `display` (`"SF Pro"` default), `label_weight` (`"medium"`), `hero_weight` (`"semibold"`).
- `assets`: `icon` (rendered via `ictool --design-generation 27`), `hero_wallpaper`, `hero_focus_y`, `hero_recipe`, and `accent_wallpapers`.
- `proper_nouns`: product and feature names allowed to stay capitalized inside sentence-case labels.

## 3. Ready-to-Pick v3.1 Primitives (`apple-bento/`)

Combine at least 6 distinct visual recipes across your 12 to 20 tiles (see `CATALOG.md` for copy-paste JSON and CLI commands):

- **Real Liquid Glass Hero (`tools/hero.sh` -> `bin/glassword`):** Brand + major version in real SwiftUI `.glassEffect`, vertically centred (`capmid=0.49`), always verified with `hero-proof.png` (400% refraction check).
- **Real Icon Composer Icons (`tools/make_icon.py` -> `ictool --design-generation 27`):** App icon lockup (`version-lockup`), single icon tiles (`icon`), and 4 to 8 tool icon rows (`icon-row`). Supports `Default`, `Dark`, `ClearLight`, `ClearDark`.
- **Photorealistic Hardware Bezels (`tools/bezel.py` + `apple-bento/bezels/`):** 9 transparent-screen Apple hardware frames (MacBook Pro 16" ProLED / Notch, MacBook Neo Citrus, MacBook Air Midnight, Studio Display XDR Silver / Dark, iMac 24", iPhone Pro Titanium) with fail-closed `--screenshot-cutout` validation and optional 3D tilt.
- **Real 3D Tilted UI Stages (`bin/tilt3d`):** Hardware-accelerated 3D perspective (`left | right | hero-back | isometric | fan-stack`) of ANY real app screenshot PNG with subtle studio sheen and natural grounded shadow.
- **7-Direction Edge Peeks (`kind: "render-peek"`):** `peek: "bottom" | "top" | "left" | "right" | "bottom-right" | "bottom-left" | "top-right" | "top-left"` with `peek_cut` and `peek_width_frac`, label automatically opposite the bleed.
- **Staggered Portrait Pills (`kind: "staggered-pills"`):** In tall/portrait tiles (`height >= 0.85 * width`), NEVER float one lonely horizontal toggle or pill in empty whitespace. Stack **3 full-scale borderless pills underneath each other**, alternating edge peeks (**Row 1 peeking off the right edge, Row 2 peeking off the left edge, Row 3 peeking off the right edge**) cleanly above the bottom label.
- **Optically Centered Stacked Lockups (`kind: "version-lockup"`):** When a narrow tile stacks the app icon above two centered headline lines, `kinds.py` optically centers the entire `[icon + tight gap + text]` lockup together (never pinning the icon to the top edge).
- **Procedural Tile Effects (`compose.swift`):**
  - `bg.rings` / `bg.ripples`: crisp concentric ripples on white tiles
  - `bg.dot_matrix`: Apple precision studio micro-dot grid with smooth radial vignette
  - `bg.radial_ticks`: Apple chronograph / dial major + minor radial ticks (ideal behind timers/tempo/HUD icons)
  - `bg.caustic_bands`: delicate sweeping Liquid Glass optical light ribbons on white or obsidian tiles
  - `bg.sonic_arcs`: bilateral directional acoustic/signal arcs
  - `bg.pulse_rings`: luminous concentric halos on dark or light tiles
  - `bg.mesh` / `bg.linear`: zero-banding dithered studio gradients
  - `bg.palette`: deterministic sheet walls (`aurora`, `cobalt`, `ocean`, `dusk`, `sky`, `indigo`, `ember`, `forest`, `obsidian`, `graphite`)
- **Real Liquid Glass SF Symbol Row (`bin/glyph --row`):** Real `.glassEffect` SF Symbols sweeping horizontally across your brand gradient.
- **Real Liquid Glass Keycaps (`bin/keycaps`):** Crisp `.glassEffect` shortcut keycaps (e.g. `⇧,⌘,P`) with zero outline borders.

## 4. Grid, Balance, and Carousel Discipline

1. **Exact 20 x 12 module grid (`3840 x 2160`):** margins `36 / 40`, gutter `32`, continuous squircle radius `72`, groups `1108 | 1488 | 1108`, hero `1488 x 672` at `(1176, 744)`. Rotate the six templates (`macos`, `ios`, `ipados`, `tvos`, `visionos`, `watchos`) across releases.
2. **Mostly crisp white:** `>= 55%` of non-hero tiles white (target `65-75%`), `<= 2` dark tiles (never edge-adjacent), coloured accent tiles spread across all three columns with no repeated wallpapers.
3. **One component per tile, big:** Native resolution (`>=` placed size, never upscaled). Primary UI text `>= 28 px` at 3840 (floor `20 px` on Bentos, `25 px` on carousels). Declare `min_text_pt` + `render_scale` (`0` for icons/3D hardware/glyphs).
4. **4-panel social carousel (`4800 x 1500`):** `templates/carousel-{a,b,c}.json` (`carousel-b` recommended for bold zero-void framing) -> four `1200 x 1500` panels (`panel-1.png`..`panel-4.png`) + crisp 6 px divided strip preview + 390 pt phone swipe preview. Fill 65-85% of every tile with bold visuals (`>= 25 px` text floor), put hero + top feature in Panel 1, bridge at least 2 of 3 seams at natural gaps, and never slice text, icons, controls, or the hero word across a seam.

## 5. End-to-End Workflow & Mandatory Visual Review Gate

```bash
python3 apple-bento/tools/render_bento.py \
  --tiles tiles.json \
  --brand brand.json \
  --template macos \
  --out bento-16x9.png \
  --also-16x10 \
  --export-1600 \
  --review-dir review
```

Before sharing ANY Bento or carousel:
1. Confirm `tools/lint.py` exits `0` with **0 errors** (and resolve all layout/peek warnings).
2. Inspect `hero-proof.png` at 400% to verify crisp Liquid Glass rim refraction and clean letter counters.
3. Visually inspect the full rendered Bento PNG AND key 100% tile crops (`review/tiles/*-100.png`) to verify authentic Icon Composer icons, zero outlines/card borders, crisp 3D hardware/tilts, zero wrapped timers or cut text, and truthful labels.
