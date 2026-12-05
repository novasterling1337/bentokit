---
name: bentokit
description: "Create Apple-grade release Bentos (3840x2160 20x12 grid) and 4-panel social carousels (4800x1500) using BentoKit v4: multi-source brand ingestion, smart style auto-curator, Apple Icon Composer (ictool --design-generation 27) icons, 46 photorealistic multi-colorway Apple hardware frames + composite-duo, 8 OKLCH brand-adaptive wallpaper geometries x 4 moods, 16 composable procedural tile effects, 9 3D tilt presets, 1:1 WWDC25 Liquid Glass hero/glyphs/keycaps, zero outlines/slop, and automated linting."
---

# BentoKit: Apple-Grade Bento Cards & Carousels

Build crisp, Apple-keynote-grade release Bentos (`3840 x 2160`, `3200 x 2000`) and 4-panel swipeable social carousels (`4800 x 1500` -> four `1200 x 1500` panels) customized for any product via `brand.json`.

Before composing a slide, read `apple-bento/spec.md` and `CATALOG.md`.

## 0. One-Prompt Autonomous Workflow (`"Use BentoKit for my next release"`)

When the user says `"use BentoKit for my next release"` (or `"make a Bento and carousel for v2.4"`) in ANY repository, execute end-to-end without asking for boilerplate:

1. **Ingest the brand and discover repo context first:**
   - Run `python3 apple-bento/tools/ingest_brand.py --repo <repo_root> --out ./brand-out --generate-wallpapers` (also accepts `--app`, `--web-dir`, `--url`, or `--package`) or `python3 apple-bento/tools/discover_brand.py <repo_root> --write-brand brand.json`.
   - Read every discovered brand doc (`AGENTS.md`, `CLAUDE.md`, `DESIGN*.md`, existing `brand.json`).
   - **NEVER override an existing brand with generic defaults.** Adopt the project's existing on-brand wallpapers, color palette, custom fonts, and real `.icon` / app icons automatically.
2. **Autonomously curate template, hardware, wallpapers, and anti-clone variety:**
   - Run `python3 apple-bento/tools/curate_style.py --brand brand.json --prompt "<product/release summary>" --avoid-template <previous_templates> --write-plan curated-plan.json` (defaults to `--template auto`).
   - **Anti-Clone Template Rotation Rule:** NEVER clone the previous release or demo Bento's grid! Always pass `--avoid-template` with previously used templates (e.g. `watchos,ios`) so `curate_style.py` selects a fresh 20x12 geometry, distinct spatial slot directives, matched hardware colorways from all 46 bezels, OKLCH wallpaper styles/moods, and procedural effects.
3. **Identify what is genuinely new:** Read the discovered `release/notes/upcoming.md`, `CHANGELOG.md`, and recent `git log <last-tag>..HEAD` so every tile showcases real new/upgraded features.
4. **Capture real app UI (never fake mockups):** Follow `project.ui_capture_strategy` (offscreen compiled SwiftUI/AppKit views for macOS/iOS at 3x; real 2x-3x headless element captures for web; real 3x terminal output for CLI).
5. **Rotate template & vary tile craft:** Pick `template_rotation.recommended_next_template` so consecutive Bentos never repeat the same 20x12 grid. Mix composable procedural backgrounds (16 effects + `vignette`/`film_grain` + `$brand.*` tokens), OKLCH brand backdrops (`bg.backdrop`), cutout-matched bezels or `composite-duo` (`tools/bezel.py`), 9 `tilt3d` presets, and varied card kinds (`icon-grid`, `render-stack`, `render-pair`, `render-beside`, `pill-wall`, `spotlight-crop`, `staggered-pills`, 8-direction `render-peek`).
6. **Render, lint, and visually inspect everything:** Render 4K Bento (`3840 x 2160`) + 1600w web card + 4-panel social carousel (`carousel-b`), verify `lint.py` exits `0` with **0 errors and 0 warnings**, inspect `hero-proof.png` at 400% and every rendered Bento/carousel image directly before handing off.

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
   - Keep `"shadow": false` on tonal pills/cards sitting on white tiles (`#F2F4F8` tonal fill on `#FFFFFF` tile gives crisp Apple contrast without dirty grey halos). Reserve soft or dual-pass tinted contact shadows for floating elements over coloured wallpapers or dark tiles.
4. **ZERO clipped or wrapped micro-text.**
   - Every timer, metric, keycap, and badge MUST use single-line tabular numerals (`monospacedDigit`, `lineLimit(1)`, `white-space: nowrap; font-variant-numeric: tabular-nums`) so numbers like `24:00` NEVER wrap across lines.
   - Never slice mid-line through text or icons on an edge peek (`render-peek`); adjust `peek_cut` and `peek_width_frac` so the cut lands cleanly below the focal rows or in a natural gap.
5. **46 Photorealistic Hardware Bezels + Strict Cutout Matching (`proled` / `proled-nopill` / `notch` / `notchless` / `dynamic-island` / `punch-camera`) + Bold Edge-Peeks.**
   - NEVER use low-poly plastic procedural 3D laptops. ALWAYS composite real screenshots into the **46 bundled photorealistic multi-colorway hardware frames** across 8 families (`apple-bento/bezels/` via `apple-bento/tools/bezel.py list`, `composite`, and `composite-duo`: iMac 24" M4 x7, MacBook Neo x4, MacBook Air 13" M5 x4, MacBook Pro 16" ProLED & Notch x4, Studio Display XDR x2, iPad Pro/Air/A16 x12, iPhone 18 Pro/17 Pro/17 + real `iphone-titanium` x9, Foldable iPhone Duo x4) or crisp 3D-tilted real UI stages (`bin/tilt3d`).
   - **100% Cutout-Match Rule (fail-closed):** Always pass `--screenshot-cutout` to `bezel.py` so hardware and screenshot cutouts match 1:1 (`notch` ONLY in `mbp16-black-notch` / `macbook-air-*`; `proled` / `proled-nopill` / `notchless` in ProLED MBPs, MacBook Neo, iMac, Studio Display XDR, iPad, or open iPhone Duo; `dynamic-island` in iPhone 18 Pro / 17 Pro / 17; `punch-camera` in closed iPhone Duo).
   - **Edge-to-Edge Screen Fill & Bold Edge-Peeks:** Always pass edge-to-edge full-screen captures (NEVER wrapped in dark window padding that fakes a thick bezel!). Render hardware bezels and tilted UI cards **larger and bolder** and let them peek neatly out of a tile edge or corner (`bottom-right` for MacBooks/Studio Displays, `top-right` for 3D tilted cards bleeding off BOTH top and right edges, `bottom` for iPhone over sonic arcs or `composite-duo` pairings).
6. **1:1 Pure Native Apple WWDC25 Liquid Glass Heroes (`glass-milky`, single-pass `.regular`).**
   - Always use pure native single-pass `.glassEffect(.regular)` (`stack=1`, `shadow=0`, glyph winding normalization, zero synthetic `.stroke()` bevels) via `tools/hero.sh` (`--scheme light | dark | obsidian`), and verify on 400% `hero-proof.png`.
   - NEVER use `.clear` on hero wordmarks, NEVER use `--stack 2`, NEVER add fake inner stroke bevels, and NEVER add dark drop-shadow halos behind hero glass letters.
7. **ZERO AI slop copy or decoration.**
   - No ALL-CAPS eyebrow labels (`NEW FEATURE`), no sparkle icons/emojis, no redundant status badges, no fake CSS-drawn MacBooks/notches, no `"&"` (write `"and"`), no straight quotes (use `’`, `“`, `”`), and zero em dashes (`U+2014`).
8. **Calm Apple Restraint (Zero Effect Scatter).**
   - Never put a procedural background effect on every tile. Keep at least 50-65% of non-hero tiles pure, calm solid surfaces (`#FFFFFF` light / `#12161C` dark) and reserve subtle surface effects (`rings`, `radial_ticks`, `studio_spotlight`, `sonic_arcs`, etc.) for **3 to 4 focal tiles per Bento** only.
9. **Exact Device Menu Bar & Dynamic Island Alignment.**
   - On macOS desktop bezel screens (`iMac`, `MacBook`, `Studio Display`), compensate for `bezel.py`'s `3 px` top bleed so `visible_top_pad == visible_bottom_pad`, and match horizontal corner padding to top padding (`left_pad == right_pad == visible_top_pad`, hugging corners like real macOS rather than pushing menu items 30-45 px inwards).
   - On iPhone screens, vertically center `"9:41"` and status icons on the exact hardware Dynamic Island pill centerline with `59 pt` safe-area clearance above app headers.

## 2. Brand Setup (`brand.json`)

Read `brand.json` first for:
- `name`, `hero_word` (include major version on releases, e.g. `"Droppy 10"` or `"reddit"`), `version`, `channel`, `social_handle`.
- `colors`: `primary`, `secondary`, `accent_gradient` (horizontal left-to-right stops for version lockup and glyph rows), `field` (`#E9E9E9`), `surface_light`, `surface_dark`, `ink_light`, `ink_dark`.
- `typography`: `display` (`"SF Pro"`, `"SF Pro Rounded"`, `"SF Mono"`, `"New York"`, or custom font family), `label_weight` (`"medium"`), `hero_weight` (`"semibold"`).
- `assets`: `icon` (rendered via `ictool --design-generation 27`), `hero_wallpaper`, `hero_focus_y`, `hero_recipe`, and `accent_wallpapers`.
- `proper_nouns`: product and feature names allowed to stay capitalized inside sentence-case labels.

## 3. Ready-to-Pick v4 Primitives (`apple-bento/`)

Combine at least 6 distinct visual recipes across your 12 to 20 tiles (see `CATALOG.md` for copy-paste JSON and CLI commands):

- **Multi-Source Brand Ingestion & Autonomous Style Curator (`tools/ingest_brand.py`, `tools/curate_style.py`):** Ingest `--package`, `--repo`, `--app`, `--web-dir`, or `--url` with `--generate-wallpapers`, then autonomously select a non-cloned template (`--template auto`, `--prompt`, `--avoid-template`, `--write-plan`), matched bezels, OKLCH styles, effects, and spatial slot directives.
- **1:1 WWDC25 Liquid Glass Hero (`tools/hero.sh` -> `bin/glassword`):** Pure native `.glassEffect(.regular)` with winding normalization and `--scheme light | dark | obsidian` (zero synthetic `.stroke()` bevels), always verified with 400% `hero-proof.png`.
- **Real Icon Composer Icons (`tools/make_icon.py` -> `ictool --design-generation 27`):** App icon lockup (`version-lockup`), single icon tiles (`icon`), 4 to 8 tool icon rows (`icon-row`), and 2x2 / 3x2 icon grids (`icon-grid`). Supports `Default`, `Dark`, `ClearLight`, `ClearDark`.
- **46 Photorealistic Hardware Bezels + `composite-duo` (`tools/bezel.py`):** 8 official Apple device families with fail-closed cutout matching (`proled`, `proled-nopill`, `notch`, `notchless`, `dynamic-island`, `punch-camera`) and paired studio mockups (`staggered`, `side-by-side`, `fan-pair`).
- **9 Hardware-Accelerated 3D Tilted UI Stages (`bin/tilt3d`):** `left`, `right`, `hero-back`, `isometric`, `fan-stack`, `float-slight`, `hero-lift`, `cascade`, and `duo-angle` with `--specular-rim` and `--shadow-color`.
- **Expanded Card Layouts (`tools/kinds.py`):** 8-direction `render-peek`, `staggered-pills`, symmetric `version-lockup`, plus 6 new v4 kinds: `icon-grid`, `render-stack`, `render-pair`, `render-beside`, `pill-wall`, and `spotlight-crop`.
- **8 Perceptual OKLCH Brand-Adaptive Wallpaper Geometries x 4 Moods (`bin/backdrop` via `bg.backdrop`):** `aurora`, `sheets`, `silk`, `prism`, `studio-horizon`, `mesh-flow`, `glass-folds`, `dusk-bloom` x `vivid`, `light`, `deep`, `obsidian` (plus 11 classic `bg.palette` walls and `$brand.*` token interpolation).
- **16 Composable Procedural Effects + 4-Step BG Pipeline (`bin/compose`):** Stack base fills/wallpapers with `chromatic_mist`, `studio_spotlight`, `radial_glow`, `conic_prism`, `glass_ribbons`, `caustic_bands`, `specular_arc`, `rings`/`ripples`, `sonic_arcs`, `pulse_rings`, `contour_waves`, `grid_perspective`, `dot_matrix`, `halftone_bloom`, `radial_ticks`, and `mesh`/`linear`, finish with `vignette`, `film_grain`, and vertical/angled/radial `scrim`, plus dual-pass tinted contact shadows and `opacity`/`blend_mode` layers.
- **Halo-Free Liquid Glass SF Symbol Row (`bin/glyph --row`):** 0 px halo `.glassEffect` or 3D jelly SF Symbols sweeping horizontally across your brand gradient.
- **2x Retina Liquid Glass Keycaps (`bin/keycaps`):** Crisp 2x Retina SF Symbol shortcut keycaps (`--scheme light | dark`) with specular rims and zero outline borders.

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
1. Confirm `tools/lint.py` exits `0` with **0 errors and 0 warnings**.
2. Inspect `hero-proof.png` at 400% to verify crisp Liquid Glass inner bevel, rim refraction, and clean letter counters.
3. Visually inspect the full rendered Bento PNG AND key 100% tile crops (`review/tiles/*-100.png`) to verify authentic Icon Composer icons, zero outlines/card borders, crisp 3D hardware/tilts, zero wrapped timers or cut text, and truthful labels.
