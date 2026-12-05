<div align="center">
  <img src="assets/bentokit-icon.png" width="112" height="112" alt="BentoKit">
  <h1>BentoKit, by <a href="https://getdroppy.app">Droppy for Mac</a></h1>
  <p>Apple-grade 20x12 Bento grids, 1:1 WWDC25 Liquid Glass, Icon Composer icons, 46 photorealistic multi-colorway hardware bezels, and brand-adaptive OKLCH studio wallpapers for macOS apps and AI coding agents.</p>
  <p>
    <a href="LICENSE"><img src="https://img.shields.io/badge/License-MIT-1219ED?style=flat-square" alt="MIT License"></a>
    <img src="https://img.shields.io/badge/Platform-macOS%2026%2B-1D1D1F?style=flat-square" alt="macOS 26+">
    <img src="https://img.shields.io/badge/Swift-Swift%206-F05138?style=flat-square" alt="Swift 6">
    <img src="https://img.shields.io/badge/Agents-Claude%20Code%20%7C%20Codex%20%7C%20Antigravity%20%7C%20Cursor-06B6D4?style=flat-square" alt="AI Agents">
    <a href="https://gitlab.com/droppyformac1/bentokit"><img src="https://img.shields.io/badge/GitLab-droppyformac1%2Fbentokit-FC6D26?style=flat-square" alt="GitLab Repo"></a>
  </p>
</div>

<p align="center">
  <a href="assets/bentokit-hero.png">
    <img src="assets/bentokit-hero-1600.png" alt="BentoKit Hero Showcase" width="100%">
  </a>
</p>

## One Prompt: `"Use BentoKit for my next release"`

Install `skill/bentokit/` into Claude Code, Codex, Antigravity, or Cursor and ask your agent to build your release Bento and 4-panel social carousel. Multi-source brand ingestion (`apple-bento/tools/ingest_brand.py`), repo discovery (`apple-bento/tools/discover_brand.py`), and smart style curation (`apple-bento/tools/curate_style.py`) automatically pull brand assets, colors, fonts, icons, and changelog deltas from your repo, installed `.app` bundle, web directory, live URL, or brand package, then pick brand-matched hardware colorways, OKLCH studio wallpapers, procedural effects, and a rotated 20x12 template with zero boilerplate.

```bash
# Ingest brand assets from any repo, .app bundle, web directory, live URL, or package:
python3 apple-bento/tools/ingest_brand.py \
  --repo /path/to/your/repo \
  --out ./brand-out \
  --generate-wallpapers

# Or run lightweight repo auto-discovery directly:
python3 apple-bento/tools/discover_brand.py /path/to/your/repo --write-brand brand.json

# Auto-curate template (default: auto), hardware colorways, wallpapers, effects, and spatial plan:
python3 apple-bento/tools/curate_style.py \
  --brand brand.json \
  --prompt "macOS audio synth studio release" \
  --avoid-template watchos,ios \
  --write-plan curated-plan.json
```

## Showcase

### 1. [Droppy](https://getdroppy.app)

Built in production for [Droppy](https://getdroppy.app) on the `macos` 20x12 template with Clear Sky Ultramarine wallpapers, real compiled SwiftUI UI renders, native `.glassEffect(.regular)` hero glass, Apple Icon Composer icons, and a cutout-matched MacBook Pro ProLED bezel.

<a href="examples/droppy/droppy-bento.png">
  <img src="assets/droppy-bento-1600.png" alt="Droppy Release Bento" width="100%">
</a>

### 2. X (Dark Mode Showcase)

Runnable open-source example (`examples/x/`) on the `ios` 20x12 template with first-class dark theme support (`#000000` obsidian field, calm solid `#12161C` majority tiles with selective focal effects, `#1D9BF0` X Blue accents), 1:1 WWDC25 Liquid Glass `𝕏` monogram over obsidian-blue `aurora`, photorealistic MacBook Pro Space Black, Studio Display XDR Dark, and iPhone 18 Pro Black bezels, 3D tilted analytics, high-contrast smoked Liquid Glass keycaps, and multi-layer Icon Composer icons.

<a href="examples/x/x-bento.png">
  <img src="assets/x-bento-1600.png" alt="X Dark Brand Bento Showcase" width="100%">
</a>

### 3. Reddit (Warm Editorial Showcase)

Runnable open-source example (`examples/reddit/`) on the `macos` 20x12 template with signature Reddit Orange-Red (`#FF4500`), calm crisp white majority tiles, and deep Reddit charcoal (`#0B1416`) contrast, combining a 1:1 WWDC25 Liquid Glass `reddit` hero over warm `silk`, Orange iMac M4, Paired Two-iPhone Fan-Pair (`composite-duo`), bespoke Snoo, Upvotes, and Saved Icon Composer icons, `pill-wall` custom feeds, `render-stack` live threads, and `top-left` corner-peeking 3D Mod Tools.

<a href="examples/reddit/reddit-bento.png">
  <img src="assets/reddit-bento-1600.png" alt="Reddit Brand Bento Showcase" width="100%">
</a>

### 4. Facebook: Flowing 4-Panel Social Media Carousel (`4800 x 1500`)

One command slices a seamless `4800 x 1500` canvas into four `1200 x 1500` panels (`examples/carousel/panel-{1,2,3,4}.png`) ready for X, Threads, and Instagram, bridging tiles across seams without cutting through text, icons, controls, or the 1:1 WWDC25 Liquid Glass hero. Shown below in signature Facebook Blue (`#0866FF`) on `carousel-b` with Sky Blue MacBook Air, Deep Blue iPhone 17 Pro, symmetric `version-lockup`, and brand-adaptive `silk` seam bridging.

<a href="assets/bentokit-carousel-preview.png">
  <img src="assets/bentokit-carousel-preview.png" alt="Facebook Four-Panel Flowing Social Media Carousel" width="100%">
</a>

```bash
python3 apple-bento/tools/render_bento.py \
  --tiles examples/reddit/tiles.json \
  --brand examples/reddit/brand.json \
  --template macos \
  --out examples/reddit/reddit-bento.png
```

### 5. Apple-Grade Procedural Tile Effects & Composable BG Pipeline

BentoKit's Swift CoreGraphics composer (`bin/compose`) includes a 4-step composable background pipeline with 16 Apple-grade procedural surface, lighting, and depth effects (including `dot_matrix`, `radial_ticks`, `caustic_bands`, `sonic_arcs`, `pulse_rings`, `studio_spotlight`, `conic_prism`, `contour_waves`, `grid_perspective`, `glass_ribbons`, `radial_glow`, `halftone_bloom`, `chromatic_mist`, `specular_arc`, `rings`, and `mesh`/`linear`), composable `vignette` and `film_grain` finishes, directional/radial `scrim`, dual-pass tinted contact shadows, and layer `opacity`/`blend_mode` blending, all rendered natively with triangular dithering and zero banding.

<a href="assets/bentokit-effects-preview.png">
  <img src="assets/bentokit-effects-preview.png" alt="Procedural Apple-Grade Tile Effects" width="100%">
</a>

### 6. Visual System v4 Preview Sheets

Full-resolution contact sheets covering every new v4 hardware colorway, procedural surface/lighting effect, card layout, OKLCH brand-adaptive wallpaper, Liquid Glass calibration, and brand ingestion workflow:

- [Hardware Gallery: Mac & iPad](assets/previews/preview-01-hardware-mac-ipad.png) - iMac 24" M4 (7), MacBook Neo (4), MacBook Air 13" M5 (4), MacBook Pro 16" ProLED/Notch (4), Studio Display XDR (2), and iPad Pro/Air/A16 (12)
- [Hardware Gallery: iPhone & Studio Duos](assets/previews/preview-02-hardware-iphone-duo.png) - iPhone 18 Pro / 17 Pro / 17 (9), Foldable iPhone Duo (4), and `bezel.py composite-duo` pairings
- [16 Procedural Effects & 9 3D Tilt Stages](assets/previews/preview-03-effects-and-3d.png) - 4-step composable BG pipeline, `vignette`, `film_grain`, radial/angled `scrim`, dual-pass shadows, and `bin/tilt3d`
- [Card Layout Variations](assets/previews/preview-04-card-layouts.png) - `icon-grid`, `render-stack`, `render-pair`, `render-beside`, `pill-wall`, and `spotlight-crop`
- [OKLCH Brand Wallpapers & 1:1 WWDC25 Liquid Glass](assets/previews/preview-05-brand-wallpapers-and-glass.png) - 8 geometries x 4 moods, 1:1 WWDC25 SDF Fresnel `glassword`, halo-free `glyph`, and 2x Retina `keycaps`
- [Multi-Source Brand Ingestion & Smart Auto-Curator](assets/previews/preview-06-brand-ingestion-and-curator.png) - `tools/ingest_brand.py` and `tools/curate_style.py` end-to-end visual summary

## What's Inside

- **Multi-source brand ingestion & autonomous style curator (`tools/ingest_brand.py`, `tools/discover_brand.py`, `tools/curate_style.py`)**: ingest icons, color tokens, wallpapers, and fonts from `--package`, `--repo`, `--app`, `--web-dir`, or `--url`, auto-generate a 3-wallpaper OKLCH brand suite (`--generate-wallpapers`), and autonomously pick a non-cloned template (`--template auto`, `--prompt`, `--avoid-template`, `--write-plan`), matched hardware colorways, tile effects, and spatial slot directives.
- **46 photorealistic multi-colorway official Apple hardware frames (`apple-bento/bezels/` + `tools/bezel.py`)**: 8 device families with fail-closed cutout matching (`proled`, `proled-nopill`, `notch`, `notchless`, `dynamic-island`, `punch-camera`):
  - **iMac 24" M4 (7):** Blue, Green, Orange, Pink, Purple, Silver, Yellow
  - **MacBook Neo (4):** Blush, Citrus, Indigo, Silver
  - **MacBook Air 13" M5 (4):** Midnight, Silver, Sky Blue, Starlight
  - **MacBook Pro 16" (4):** ProLED Space Black (Camera Island and Clean Screen), ProLED Silver, and Space Black Physical Notch
  - **Studio Display XDR (2):** Silver and Dark
  - **iPad (12):** iPad Pro 13" M5 (Silver and Space Black, Landscape and Portrait), iPad Air 13" M4 (Blue, Purple, Space Gray, Starlight), and iPad A16 (Blue, Pink, Silver, Yellow)
  - **iPhone (9):** iPhone 18 Pro (Black, Burgundy, Glacier, Silver, plus real `iphone-titanium` alias), iPhone 17 Pro (Cosmic Orange, Deep Blue), and iPhone 17 (Lavender, Sage)
  - **Foldable iPhone Duo (4):** Night Sky and Star White (Closed Outer Portrait with `punch-camera` and Open Inner Landscape)
  - Plus **`bezel.py composite-duo`** for paired studio hardware mockups (`staggered`, `side-by-side`, `fan-pair`).
- **8 perceptual OKLCH brand-adaptive wallpaper geometries x 4 moods (`bin/backdrop`) + `$brand.*` token interpolation**: `aurora`, `sheets`, `silk`, `prism`, `studio-horizon`, `mesh-flow`, `glass-folds`, and `dusk-bloom` across `vivid`, `light`, `deep`, and `obsidian` moods (plus 11 classic named studio palettes), with symbolic `$brand.primary`, `$brand.secondary`, and `$brand.accent_gradient` tokens in `tiles.json`.
- **1:1 Apple WWDC25 Typography & Liquid Glass (`bin/glassword`, `bin/compose`, `bin/glyph`, `bin/keycaps`)**: 1:1 WWDC25 optical SDF Fresnel Liquid Glass heroes (translucent wallpaper-tinted crystal interior, luminous specular rim, subtle ambient grounding shadow, `--svg` brand mark & built-in `𝕏` support, 400% refraction proofs), optical ink-centered typography across SF Pro Display, SF Pro Rounded, SF Mono, New York, or custom brand fonts, halo-free native Liquid Glass SF Symbol strips, high-contrast 2x Retina SF Symbol light/dark keycaps, and exact symmetric `version-lockup` alignment.
- **16 procedural surface/lighting/depth effects + 4-step composable BG pipeline + Calm Apple Restraint**: stack base gradients/wallpapers with selective focal lighting/geometry overlays (`curate_style.py` and `lint.py` enforce calm majority solid tiles with 3-4 focal effects per Bento), `vignette`, `film_grain`, directional/radial `scrim`, dual-pass tinted contact shadows, and `opacity`/`blend_mode` layers.
- **Expanded card layout recipes (`tools/kinds.py`) and 9 hardware-accelerated 3D tilt presets (`bin/tilt3d`)**: includes `icon-grid`, `render-stack`, `render-pair`, `render-beside`, `pill-wall`, `spotlight-crop`, `staggered-pills`, and 8-direction `render-peek` (including `label_pos: "right"|"left"` on corner peeks), plus `tilt3d` angles `left`, `right`, `hero-back`, `isometric`, `fan-stack`, `float-slight`, `hero-lift`, `cascade`, and `duo-angle` with `--specular-rim` and `--shadow-color`.
- **Six Apple 20x12 Bento templates and three 4-panel carousels**: `macos`, `ios`, `ipados`, `tvos`, `visionos`, `watchos` (`3840 x 2160` 16:9 and `3200 x 2000` 16:10) plus `carousel-a`, `carousel-b`, `carousel-c` (`4800 x 1500` -> four `1200 x 1500` panels).
- **SOTA multi-layer Apple Icon Composer builder (`tools/make_icon.py`)**: authors overlapping vector SVG `.icon` bundles and renders them via Xcode's `ictool --platform macOS --design-generation 27` (`Default`, `Dark`, `ClearLight`, `ClearDark`).
- **Automated zero-upscale composer and visual linter (`bin/compose`, `tools/lint.py`)**: enforces 1:1 sharpness, clean transparent edges, UI text legibility floors (`>= 20 px` on Bentos, `>= 25 px` on carousels), white-tile balance, sentence case, and carousel seam safety.

## Quickstart

Requires **macOS 26+**, **Xcode 26+** (for SwiftUI `.glassEffect` and Apple Icon Composer `ictool`), and Python 3 with `pillow` and `numpy`.

```bash
# 1. Clone and install Python dependencies
git clone https://gitlab.com/droppyformac1/bentokit.git
cd bentokit
python3 -m pip install pillow numpy

# 2. Ingest your brand (or test directly with examples/reddit/brand.json or examples/x/brand.json)
python3 apple-bento/tools/ingest_brand.py --repo /path/to/your/repo --out ./brand-out --generate-wallpapers

# 3. Compile native Swift renderers, compose, and run the visual linter
python3 apple-bento/tools/render_bento.py \
  --tiles examples/reddit/tiles.json \
  --brand examples/reddit/brand.json \
  --template macos \
  --out reddit-preview.png \
  --export-1600 \
  --review-dir review
```

Expect `0 error(s), 0 warning(s)` and a full `review/` inspection pack containing 100% tile crops, label legibility sheets, guides, and the 400% Liquid Glass refraction proof.

## Use as an AI Agent Skill

Drop `skill/bentokit/` straight into your coding agent so it follows the 20x12 grid, SOTA multi-layer Icon Composer rules, 46 cutout-matched hardware bezels, OKLCH brand-adaptive wallpapers, and visual lint gates automatically:

```bash
# Claude Code
mkdir -p ~/.claude/skills/bentokit && cp -R skill/bentokit/* ~/.claude/skills/bentokit/

# Codex
mkdir -p ~/.codex/skills/bentokit && cp -R skill/bentokit/* ~/.codex/skills/bentokit/

# Antigravity
mkdir -p ~/.gemini/config/skills/bentokit && cp -R skill/bentokit/* ~/.gemini/config/skills/bentokit/

# Cursor
mkdir -p .cursor/rules && cp skill/bentokit/SKILL.md .cursor/rules/bentokit.mdc
```

## Documentation

- [CATALOG.md](CATALOG.md) - Copy-paste CLI and JSON recipes for all 46 bezels, `composite-duo`, 16 procedural effects, OKLCH brand wallpapers, 9 `tilt3d` stages, 6 new card layouts, brand ingestion, and auto-curation
- [apple-bento/spec.md](apple-bento/spec.md) - Full 20x12 grid geometry, tile recipe table, 4-step composable BG pipeline, typography, and carousel seam specification
- [CONTRIBUTING.md](CONTRIBUTING.md) - Craft standards and contribution guide
- [LICENSE](LICENSE) - MIT License, Copyright (c) 2026 Droppy / Jordy Spruit
