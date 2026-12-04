<div align="center">
  <img src="assets/bentokit-icon.png" width="112" height="112" alt="BentoKit">
  <h1>BentoKit</h1>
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

## Showcase

### 1. [Droppy](https://getdroppy.app)

Built in production for [Droppy](https://getdroppy.app) on the `macos` 20x12 template with Clear Sky Ultramarine wallpapers, real compiled SwiftUI UI renders, native `.glassEffect(.regular)` hero glass, Apple Icon Composer icons, and a cutout-matched MacBook Pro ProLED bezel.

<a href="examples/droppy/droppy-bento.png">
  <img src="assets/droppy-bento-1600.png" alt="Droppy Release Bento" width="100%">
</a>

### 2. Lumina 2 (Creative Studio)

Runnable open-source example (`examples/lumina/`) on the `watchos` 20x12 template showcasing bespoke multi-layer Icon Composer studio icons, concentric ripples, dark pulse rings, a 3D-tilted color inspector, and Liquid Glass keycaps.

<a href="examples/lumina/lumina-bento.png">
  <img src="assets/lumina-bento-1600.png" alt="Lumina 2 Release Bento" width="100%">
</a>

### 3. Kora 3 (Spatial Audio Studio)

Runnable open-source example (`examples/kora/`) on the `ios` 20x12 template with a warm emerald, obsidian, and amber-gold palette, MacBook Neo Citrus and Studio Display XDR bezels, isometric EQ stage, and bespoke acoustic Icon Composer icons.

<a href="examples/kora/kora-bento.png">
  <img src="assets/kora-bento-1600.png" alt="Kora 3 Release Bento" width="100%">
</a>

### 4. Flowing 4-Panel Social Media Carousels (`4800 x 1500`)

One command slices a seamless `4800 x 1500` canvas into four `1200 x 1500` panels (`examples/carousel/panel-{1,2,3,4}.png`) ready for X, Threads, and Instagram, bridging tiles across seams without cutting through text, icons, controls, or the Liquid Glass hero.

<a href="assets/bentokit-carousel-preview.png">
  <img src="assets/bentokit-carousel-preview.png" alt="Four-Panel Flowing Social Media Carousel" width="100%">
</a>

```bash
python3 apple-bento/tools/render_bento.py \
  --tiles examples/lumina/tiles.json \
  --brand examples/lumina/brand.json \
  --template watchos \
  --carousel carousel-b \
  --carousel-dir examples/carousel \
  --out examples/lumina/lumina-bento.png
```

## What's Inside

- **Six Apple 20x12 Bento templates and three 4-panel carousels**: `macos`, `ios`, `ipados`, `tvos`, `visionos`, `watchos` (`3840 x 2160` 16:9 and `3200 x 2000` 16:10, showcased above across `tvos`, `macos`, `watchos`, and `ios`) plus `carousel-a`, `carousel-b`, `carousel-c` (`4800 x 1500` -> four `1200 x 1500` panels).
- **Native macOS 27 Liquid Glass (`bin/glassword`, `bin/glyph`, `bin/keycaps`)**: offscreen Metal `CARenderer` captures of smooth `.glassEffect(.regular)` hero wordmarks with automatic 400% rim refraction proofs, brand-gradient SF Symbol strips, and borderless shortcut keycaps.
- **SOTA multi-layer Apple Icon Composer builder (`tools/make_icon.py`)**: authors overlapping vector SVG `.icon` bundles and renders them via Xcode's `ictool --platform macOS --design-generation 27` (`Default`, `Dark`, `ClearLight`, `ClearDark`).
- **Nine bundled photorealistic hardware bezels (`apple-bento/bezels/` + `tools/bezel.py`)**: MacBook Pro 16" ProLED (with and without Camera Island), MacBook Pro 16" Notch, MacBook Neo Citrus, MacBook Air Midnight, Studio Display XDR (Silver and Dark), iMac 24", and iPhone Pro Natural Titanium, with fail-closed cutout matching (`proled`, `notch`, `notchless`, `dynamic-island`).
- **Core Animation 3D tilted UI stages (`bin/tilt3d`)**: hardware-accelerated 3D perspective transforms (`left`, `right`, `hero-back`, `isometric`, `fan-stack`) with studio sheen and soft grounded shadows.
- **7-direction edge peeks and procedural backgrounds**: `top`, `bottom`, `left`, `right`, `bottom-right`, `bottom-left`, `top-right`, `top-left` peeks plus concentric ripples (`bg.rings`), bilateral sonic arcs (`bg.sonic_arcs`), luminous pulse rings (`bg.pulse_rings`), dithered meshes (`bg.mesh`), and 10 studio wave backdrops (`bin/backdrop`).
- **Automated zero-upscale composer and visual linter (`bin/compose`, `tools/lint.py`)**: enforces 1:1 sharpness, clean transparent edges, UI text legibility floors (`>= 20 px` on Bentos, `>= 25 px` on carousels), white-tile balance, sentence case, and carousel seam safety.

## Quickstart

Requires **macOS 26+**, **Xcode 26+** (for SwiftUI `.glassEffect` and Apple Icon Composer `ictool`), and Python 3 with `pillow` and `numpy`.

```bash
# 1. Clone and install Python dependencies
git clone https://gitlab.com/droppyformac1/bentokit.git
cd bentokit
python3 -m pip install pillow numpy

# 2. Customize brand.json (or test directly with examples/lumina/brand.json)
cp brand.example.json brand.json

# 3. Compile native Swift renderers, compose, and run the visual linter
python3 apple-bento/tools/render_bento.py \
  --tiles examples/lumina/tiles.json \
  --brand examples/lumina/brand.json \
  --template watchos \
  --out lumina-preview.png \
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
