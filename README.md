<div align="center">
  <img src="assets/bentokit-icon.png" width="112" height="112" alt="BentoKit">
  <h1>BentoKit, by <a href="https://getdroppy.app">Droppy for Mac</a></h1>
  <p>Apple-grade 20x12 Bento grids, native Liquid Glass, Icon Composer icons, and photorealistic hardware bezels for macOS apps and AI coding agents.</p>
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

Install `skill/bentokit/` into Claude Code, Codex, Antigravity, or Cursor and ask your agent to build your release Bento and 4-panel social carousel. Built-in `apple-bento/tools/discover_brand.py` automatically scans your repository for existing brand docs, color tokens, fonts, `.icon` bundles, high-resolution wallpapers, changelog deltas, and previously used templates so your agent adopts your real brand and real rendered app UI automatically with zero boilerplate.

```bash
python3 apple-bento/tools/discover_brand.py /path/to/your/repo --write-brand brand.json
```

## Showcase

### 1. [Droppy](https://getdroppy.app)

Built in production for [Droppy](https://getdroppy.app) on the `macos` 20x12 template with Clear Sky Ultramarine wallpapers, real compiled SwiftUI UI renders, native `.glassEffect(.regular)` hero glass, Apple Icon Composer icons, and a cutout-matched MacBook Pro ProLED bezel.

<a href="examples/droppy/droppy-bento.png">
  <img src="assets/droppy-bento-1600.png" alt="Droppy Release Bento" width="100%">
</a>

### 2. X (Dark Mode Showcase)

Runnable open-source example (`examples/x/`) on the `ios` 20x12 template with first-class dark theme support (`#000000` obsidian field, `#12161C` charcoal tiles, `#1D9BF0` X Blue accents), native `.glassEffect(.regular)` hero glass, MacBook Pro Space Black and Studio Display XDR Dark bezels, 3D tilted analytics, Liquid Glass keycaps, and multi-layer Icon Composer icons.

<a href="examples/x/x-bento.png">
  <img src="assets/x-bento-1600.png" alt="X Dark Brand Bento Showcase" width="100%">
</a>

### 3. Reddit (Warm Editorial Showcase)

Runnable open-source example (`examples/reddit/`) on the `watchos` 20x12 template with signature Reddit Orange-Red (`#FF4500`), crisp white tiles, and deep Reddit charcoal (`#0B1416`) contrast, combining bespoke Snoo and Upvotes Icon Composer icons, staggered custom-feed pills, dark pulse rings, chronograph radial ticks, and 3D Mod Tools.

<a href="examples/reddit/reddit-bento.png">
  <img src="assets/reddit-bento-1600.png" alt="Reddit Brand Bento Showcase" width="100%">
</a>

### 4. Facebook: Flowing 4-Panel Social Media Carousel (`4800 x 1500`)

One command slices a seamless `4800 x 1500` canvas into four `1200 x 1500` panels (`examples/carousel/panel-{1,2,3,4}.png`) ready for X, Threads, and Instagram, bridging tiles across seams without cutting through text, icons, controls, or the Liquid Glass hero. Shown below in signature Facebook Blue (`#0866FF`) on `carousel-b`.

<a href="assets/bentokit-carousel-preview.png">
  <img src="assets/bentokit-carousel-preview.png" alt="Facebook Four-Panel Flowing Social Media Carousel" width="100%">
</a>

```bash
python3 apple-bento/tools/render_bento.py \
  --tiles examples/reddit/tiles.json \
  --brand examples/reddit/brand.json \
  --template watchos \
  --out examples/reddit/reddit-bento.png
```

### 5. Apple-Grade Procedural Tile Effects

Beyond concentric ripples, BentoKit's Swift CoreGraphics composer renders precision studio dot matrices (`bg.dot_matrix`), chronograph dial ticks (`bg.radial_ticks`), sweeping Liquid Glass optical caustics (`bg.caustic_bands`), bilateral sonic arcs (`bg.sonic_arcs`), and dark pulse rings (`bg.pulse_rings`) natively with triangular dithering and zero banding.

<a href="assets/bentokit-effects-preview.png">
  <img src="assets/bentokit-effects-preview.png" alt="Procedural Apple-Grade Tile Effects" width="100%">
</a>

## What's Inside

- **Zero-config brand and release auto-discovery (`tools/discover_brand.py`)**: inspects any Mac, iOS, web, or CLI repo for brand guidelines, `.icon` bundles, wallpapers, color tokens, changelog changes, and template rotation.
- **Six Apple 20x12 Bento templates and three 4-panel carousels**: `macos`, `ios`, `ipados`, `tvos`, `visionos`, `watchos` (`3840 x 2160` 16:9 and `3200 x 2000` 16:10, showcased above across `tvos`, `macos`, `watchos`, and `ios`) plus `carousel-a`, `carousel-b`, `carousel-c` (`4800 x 1500` -> four `1200 x 1500` panels).
- **Native macOS 27 Liquid Glass (`bin/glassword`, `bin/glyph`, `bin/keycaps`)**: offscreen Metal `CARenderer` captures of smooth `.glassEffect(.regular)` hero wordmarks with automatic 400% rim refraction proofs, brand-gradient SF Symbol strips, and borderless shortcut keycaps.
- **SOTA multi-layer Apple Icon Composer builder (`tools/make_icon.py`)**: authors overlapping vector SVG `.icon` bundles and renders them via Xcode's `ictool --platform macOS --design-generation 27` (`Default`, `Dark`, `ClearLight`, `ClearDark`).
- **Nine bundled photorealistic hardware bezels (`apple-bento/bezels/` + `tools/bezel.py`)**: MacBook Pro 16" ProLED (with and without Camera Island), MacBook Pro 16" Notch, MacBook Neo Citrus, MacBook Air, Studio Display XDR (Silver and Dark), iMac 24", and iPhone Pro Natural Titanium, with fail-closed cutout matching (`proled`, `notch`, `notchless`, `dynamic-island`).
- **Core Animation 3D tilted UI stages (`bin/tilt3d`) and staggered portrait pills (`staggered-pills`)**: hardware-accelerated 3D perspective stages (`left`, `right`, `hero-back`, `isometric`, `fan-stack`) plus alternating Right -> Left -> Right edge-peeking control stacks for tall tiles.
- **7-direction edge peeks and procedural backgrounds**: `top`, `bottom`, `left`, `right`, `bottom-right`, `bottom-left`, `top-right`, `top-left` peeks plus `bg.rings`, `bg.dot_matrix`, `bg.radial_ticks`, `bg.caustic_bands`, `bg.sonic_arcs`, `bg.pulse_rings`, `bg.mesh`, and 10 studio wave backdrops (`bin/backdrop`).
- **Automated zero-upscale composer and visual linter (`bin/compose`, `tools/lint.py`)**: enforces 1:1 sharpness, clean transparent edges, UI text legibility floors (`>= 20 px` on Bentos, `>= 25 px` on carousels), white-tile balance, sentence case, and carousel seam safety.

## Quickstart

Requires **macOS 26+**, **Xcode 26+** (for SwiftUI `.glassEffect` and Apple Icon Composer `ictool`), and Python 3 with `pillow` and `numpy`.

```bash
# 1. Clone and install Python dependencies
git clone https://gitlab.com/droppyformac1/bentokit.git
cd bentokit
python3 -m pip install pillow numpy

# 2. Customize brand.json (or test directly with examples/reddit/brand.json or examples/x/brand.json)
cp brand.example.json brand.json

# 3. Compile native Swift renderers, compose, and run the visual linter
python3 apple-bento/tools/render_bento.py \
  --tiles examples/reddit/tiles.json \
  --brand examples/reddit/brand.json \
  --template watchos \
  --out reddit-preview.png \
  --export-1600 \
  --review-dir review
```

Expect `0 error(s), 0 warning(s)` and a full `review/` inspection pack containing 100% tile crops, label legibility sheets, guides, and the 400% Liquid Glass refraction proof.

## Use as an AI Agent Skill

Drop `skill/bentokit/` straight into your coding agent so it follows the 20x12 grid, SOTA multi-layer Icon Composer rules, cutout-matched hardware bezels, and visual lint gates automatically:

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

- [CATALOG.md](CATALOG.md) - Copy-paste CLI recipes for icons, bezels, 3D tilts, edge peeks, procedural backgrounds, and Liquid Glass strips
- [apple-bento/spec.md](apple-bento/spec.md) - Full 20x12 grid geometry, recipe table, and carousel seam specification
- [CONTRIBUTING.md](CONTRIBUTING.md) - Craft standards and contribution guide
- [LICENSE](LICENSE) - MIT License, Copyright (c) 2026 Droppy / Jordy Spruit
