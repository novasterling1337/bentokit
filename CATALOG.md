# BentoKit Visual Primitive & Recipe Catalog

Pick and mix any of these ready-to-use Apple-grade primitives directly in your `tiles.json` or CLI pipeline. Every primitive works natively with `brand.json`, supports `$brand.*` token interpolation, refuses upscaling, and passes `lint.py` with zero slop.

---

## 1. Multi-Source Brand Ingestion & Smart Auto-Curator

### Ingest Any Brand Source (`tools/ingest_brand.py`)

Pull icons, color palettes, typography hints, and wallpapers from a project repo, installed macOS `.app` bundle, local web directory, live URL, or existing brand package, and optionally generate a matching 3-wallpaper OKLCH suite (`--generate-wallpapers`):

```bash
# Ingest a code repository (.icon, .appiconset, .icns, .colorset, Swift, CSS, Tailwind):
python3 apple-bento/tools/ingest_brand.py \
  --repo /path/to/repo \
  --out ./brand-out \
  --generate-wallpapers

# Ingest an installed macOS .app bundle:
python3 apple-bento/tools/ingest_brand.py --app "/Applications/MyApp.app" --out ./brand-out --generate-wallpapers

# Ingest a local website directory, live URL (10s timeout, 2MB cap), or brand package:
python3 apple-bento/tools/ingest_brand.py --web-dir ./site --out ./brand-out
python3 apple-bento/tools/ingest_brand.py --url "https://example.com" --out ./brand-out --json
python3 apple-bento/tools/ingest_brand.py --package ./brand-kit --out ./brand-out --name "MyApp" --version "3.0"
```

Writes `brand.json`, `brand-assets/`, and `brand-ingestion-report.json` to `--out`. For lightweight repo-only discovery, `python3 apple-bento/tools/discover_brand.py /path/to/repo --write-brand brand.json` also remains available.

### Autonomous Style Auto-Curator (`tools/curate_style.py`)

Given any `brand.json`, autonomously selects a non-cloned 20x12 template (`--template auto` default, with `--avoid-template` anti-clone rotation and optional `--prompt` product/release description), brand-matched hardware colorways from all 46 bezels, OKLCH wallpaper styles and moods, procedural tile effects, and spatial slot directives (`--write-plan`):

```bash
# Autonomous template selection with anti-clone rotation and saved JSON plan:
python3 apple-bento/tools/curate_style.py \
  --brand brand.json \
  --prompt "macOS audio synth studio release" \
  --avoid-template watchos,ios \
  --write-plan curated-plan.json

# Or target a specific template and emit JSON to stdout:
python3 apple-bento/tools/curate_style.py --brand brand.json --template macos --json
```

Preview sheet: [Brand Ingestion & Smart Auto-Curator](assets/previews/preview-06-brand-ingestion-and-curator.png).

---

## 2. SOTA Multi-Layer Liquid Glass Icons (`tools/make_icon.py`)

Never draw flat rounded-rectangle boxes for macOS app or feature icons, and NEVER stamp a white SF Symbol onto a generic circle or rounded-square backplate. Sculpt 2 to 4 unique overlapping vector SVG layers (`custom` subcommand) and render through Apple Icon Composer (`ictool --platform macOS --design-generation 27`) so light visibly refracts across the overlapping glass shapes:

```bash
# Author a bespoke multi-layer sculpted Liquid Glass .icon bundle from a JSON layer spec:
python3 apple-bento/tools/make_icon.py custom icon-spec.json \
  --out assets/MyApp.icon \
  --render assets/app-icon.png \
  --width 512

# Export all 4 macOS 27 renditions (Default, Dark, ClearLight, ClearDark):
python3 apple-bento/tools/make_icon.py custom icon-spec.json \
  --out assets/MyApp.icon \
  --all-renditions assets/renditions \
  --width 512

# Render an existing .icon bundle you authored in Xcode Icon Composer:
python3 apple-bento/tools/make_icon.py render assets/MyApp.icon assets/app-icon.png --width 512 --rendition Default
```

Use in `tiles.json` as `kind: "icon"`, `kind: "icon-row"`, `kind: "icon-grid"`, or `kind: "version-lockup"`.

---

## 3. 46 Photorealistic Hardware Bezels & Studio Duos (`tools/bezel.py`)

Composite ANY real screenshot into **46 bundled photorealistic multi-colorway Apple hardware frames** across **8 families**, with strict fail-closed cutout matching (`proled`, `proled-nopill`, `notch`, `notchless`, `dynamic-island`, `punch-camera`) and optional 3D perspective tilt (`--tilt none | left | right | hero-back`):

```bash
# List all 46 bundled hardware bezels, families, colorways, and cutout types:
python3 apple-bento/tools/bezel.py list

# MacBook Pro 16" ProLED (Space Black or Silver; Camera Island or Clean Screen):
python3 apple-bento/tools/bezel.py composite raw/app-screen.png assets/device-macbook.png \
  --bezel mbp16-proled-black-nopill --screenshot-cutout proled-nopill --width 1800

python3 apple-bento/tools/bezel.py composite raw/app-screen.png assets/device-macbook-silver.png \
  --bezel mbp16-proled-silver --screenshot-cutout proled --width 1800

# MacBook Air 13" M5 or MacBook Pro 16" (physical notch screenshot ONLY):
python3 apple-bento/tools/bezel.py composite raw/notch-screen.png assets/device-mba.png \
  --bezel macbook-air-sky-blue --screenshot-cutout notch --width 1800

# MacBook Neo, iMac 24" M4, Studio Display XDR, or iPad Pro/Air/A16 (notchless):
python3 apple-bento/tools/bezel.py composite raw/studio.png assets/device-neo.png \
  --bezel macbook-neo-citrus --screenshot-cutout notchless --width 1680

python3 apple-bento/tools/bezel.py composite raw/ipad-ui.png assets/device-ipad.png \
  --bezel ipad-pro-space-black --screenshot-cutout notchless --width 1600

# iPhone 18 Pro / 17 Pro / 17 (Dynamic Island screenshot):
python3 apple-bento/tools/bezel.py composite raw/ios-screen.png assets/device-iphone.png \
  --bezel iphone-17-pro-cosmic-orange --screenshot-cutout dynamic-island --width 820

# Foldable iPhone Duo (outer closed portrait with punch-camera, or inner open landscape):
python3 apple-bento/tools/bezel.py composite raw/duo-outer.png assets/device-duo-closed.png \
  --bezel iphone-duo-night-sky-closed --screenshot-cutout punch-camera --width 820

python3 apple-bento/tools/bezel.py composite raw/duo-inner.png assets/device-duo-open.png \
  --bezel iphone-duo-night-sky-open --screenshot-cutout notchless --width 1500
```

### Paired Studio Hardware Duos (`bezel.py composite-duo`)

Composite two real screenshots into a single studio-aligned paired hardware mockup (`--layout staggered | side-by-side | fan-pair`):

```bash
python3 apple-bento/tools/bezel.py composite-duo \
  raw/desktop-screen.png raw/iphone-screen.png assets/device-duo.png \
  --bezel-left studio-xdr-dark \
  --bezel-right iphone-18-pro-silver \
  --screenshot-cutout-left notchless \
  --screenshot-cutout-right dynamic-island \
  --layout staggered \
  --width 1800
```

### Complete 46-Bezel Reference

| Family | Count | Cutout(s) | Bezel IDs |
|---|---|---|---|
| **iMac 24" M4** | 7 | `notchless` | `imac-blue`, `imac-green`, `imac-orange`, `imac-pink`, `imac-purple`, `imac-silver`, `imac-yellow` |
| **MacBook Neo** | 4 | `notchless` | `macbook-neo-blush`, `macbook-neo-citrus`, `macbook-neo-indigo`, `macbook-neo-silver` |
| **MacBook Air 13" M5** | 4 | `notch` | `macbook-air-midnight`, `macbook-air-silver`, `macbook-air-sky-blue`, `macbook-air-starlight` |
| **MacBook Pro 16"** | 4 | `proled`, `proled-nopill`, `notch` | `mbp16-proled-black`, `mbp16-proled-black-nopill`, `mbp16-proled-silver`, `mbp16-black-notch` |
| **Studio Display XDR** | 2 | `notchless` | `studio-xdr-light`, `studio-xdr-dark` |
| **iPad Pro / Air / A16** | 12 | `notchless` | `ipad-pro-silver`, `ipad-pro-silver-portrait`, `ipad-pro-space-black`, `ipad-pro-space-black-portrait`, `ipad-air-blue`, `ipad-air-purple`, `ipad-air-space-gray`, `ipad-air-starlight`, `ipad-blue`, `ipad-pink`, `ipad-silver`, `ipad-yellow` |
| **iPhone 18 Pro / 17 Pro / 17** | 9 | `dynamic-island` | `iphone-18-pro-black`, `iphone-18-pro-burgundy`, `iphone-18-pro-glacier`, `iphone-18-pro-silver`, `iphone-17-pro-cosmic-orange`, `iphone-17-pro-deep-blue`, `iphone-17-lavender`, `iphone-17-sage`, `iphone-titanium` |
| **Foldable iPhone Duo** | 4 | `punch-camera`, `notchless` | `iphone-duo-night-sky-closed`, `iphone-duo-night-sky-open`, `iphone-duo-star-white-closed`, `iphone-duo-star-white-open` |

Preview sheets: [Mac & iPad Hardware Gallery](assets/previews/preview-01-hardware-mac-ipad.png) and [iPhone & Studio Duos Gallery](assets/previews/preview-02-hardware-iphone-duo.png).

---

## 4. Real 3D Tilted App & UI Stages (`bin/tilt3d`)

Give ANY real UI screenshot, popover, widget, or multi-card stack crisp hardware-accelerated 3D perspective with optional specular rim lighting and brand-tinted shadows (100% real app pixels):

```bash
# Single UI card tilted cleanly in 3D space with specular rim and tinted shadow
./apple-bento/bin/tilt3d raw/inspector.png assets/ui-inspector-3d.png \
  --angle right --radius 52 --sheen 0.14 --specular-rim 0.25 --shadow 0.22 --shadow-color "#1D4ED8"

# Subtle floating lift for dark or studio cards
./apple-bento/bin/tilt3d raw/player.png assets/ui-lift.png \
  --angle hero-lift --radius 48 --sheen 0.16 --specular-rim 0.30 --shadow 0.26

# Cascading multi-card 3D depth stack (comma-separated real PNGs)
./apple-bento/bin/tilt3d raw/card1.png,raw/card2.png,raw/card3.png assets/ui-cascade.png \
  --angle cascade --radius 44 --sheen 0.12 --shadow 0.24
```

All 9 `--angle` presets: `left`, `right`, `hero-back`, `isometric`, `fan-stack`, `float-slight`, `hero-lift`, `cascade`, `duo-angle` (or override `--rx`, `--ry`, `--rz`, `--perspective`, `--pad`). Preview sheet: [Effects & 3D Tilt Stages](assets/previews/preview-03-effects-and-3d.png).

---

## 5. Card Layout Variations (`tiles.json` `kind`)

In addition to `hero`, `icon`, `icon-row`, `icon-beside`, `render-float`, `render-peek`, `wall-float`, `full-bleed`, `card-sequence`, `staggered-pills`, and `version-lockup`, BentoKit v4 adds 6 Apple-grade card layouts:

### Icon Grid (`kind: "icon-grid"`)
Optically centered 2x2 or 3x2 grid of Icon Composer icons above or below the label:
```json
{
  "id": "plugin-grid",
  "slot": "l2",
  "label": "Six modular plugins",
  "kind": "icon-grid",
  "cols": 3,
  "icon_gap": 28,
  "sources": [
    {"image": "assets/tool-1.png", "min_text_pt": 0},
    {"image": "assets/tool-2.png", "min_text_pt": 0},
    {"image": "assets/tool-3.png", "min_text_pt": 0},
    {"image": "assets/tool-4.png", "min_text_pt": 0}
  ]
}
```

### Layered Depth Cascade (`kind: "render-stack"`)
2 to 3 real UI renders layered in an overlapping depth cascade (`srcs[0]` frontmost, `stack_dir: "up-right" | "down-right" | "up"`):
```json
{
  "id": "preset-stack",
  "slot": "r2",
  "label": "Layered preset cards",
  "kind": "render-stack",
  "stack_dir": "up-right",
  "stack_scale_step": 0.07,
  "sources": [
    {"image": "assets/ui-card-front.png", "render_scale": 3, "native": true, "min_text_pt": 14},
    {"image": "assets/ui-card-mid.png", "render_scale": 3, "native": true, "min_text_pt": 14},
    {"image": "assets/ui-card-back.png", "render_scale": 3, "native": true, "min_text_pt": 14}
  ]
}
```

### Paired Visuals (`kind: "render-pair"`)
2 real UI or device visuals placed side-by-side or staggered (`pair_layout: "side-by-side" | "staggered"`, optional `peek: "bottom" | "top"`, automatically carousel seam-aware):
```json
{
  "id": "sync-pair",
  "slot": "c1",
  "label": "Mac and iPhone sync",
  "kind": "render-pair",
  "pair_layout": "staggered",
  "pair_gap": 28,
  "peek": "bottom",
  "sources": [
    {"image": "assets/device-ipad.png", "min_text_pt": 0},
    {"image": "assets/device-iphone.png", "min_text_pt": 0}
  ]
}
```

### Split Horizontal Tile (`kind: "render-beside"`)
1 real UI render anchored on the right (default) or left (`visual_side: "right" | "left"`, `visual_frac`, optional `peek_edge: true`), with the label optically centered in the opposite half:
```json
{
  "id": "live-sidebar",
  "slot": "l2",
  "label": "Live inspector",
  "kind": "render-beside",
  "visual_side": "right",
  "visual_frac": 0.56,
  "peek_edge": true,
  "peek_bleed": 0.10,
  "sources": [
    {"image": "assets/ui-sidebar.png", "render_scale": 3, "native": true, "min_text_pt": 14}
  ]
}
```

### Multi-Row Pill Wall (`kind: "pill-wall"`)
Multi-row staggered UI pills bleeding cleanly off both left and right tile edges above the label (`rows`, `row_gap`, `pill_gap`, `peek_bleed`, `uniform_scale`):
```json
{
  "id": "quick-chips",
  "slot": "c4",
  "label": "Instant filter chips",
  "kind": "pill-wall",
  "rows": 2,
  "row_gap": 22,
  "pill_gap": 20,
  "peek_bleed": 0.16,
  "shadow": false,
  "sources": [
    {"image": "assets/chip-1.png", "render_scale": 3, "native": true, "min_text_pt": 18},
    {"image": "assets/chip-2.png", "render_scale": 3, "native": true, "min_text_pt": 18},
    {"image": "assets/chip-3.png", "render_scale": 3, "native": true, "min_text_pt": 18},
    {"image": "assets/chip-4.png", "render_scale": 3, "native": true, "min_text_pt": 18}
  ]
}
```

### Native Focal Detail Crop (`kind: "spotlight-crop"`)
Crops a high-res UI screenshot around a normalized focal point (`focus: [fx, fy]`) at native `<= 1:1` scale (never upscaled) and peeks cleanly off an edge:
```json
{
  "id": "timeline-detail",
  "slot": "r3",
  "label": "Frame-accurate scrub",
  "kind": "spotlight-crop",
  "focus": [0.52, 0.38],
  "peek": "bottom",
  "width_frac": 0.92,
  "zoom": 1.0,
  "peek_cut": 20,
  "sources": [
    {"image": "assets/ui-timeline-3x.png", "render_scale": 3, "native": true, "min_text_pt": 14}
  ]
}
```

### Directional Edge-Peek (`kind: "render-peek"`) & Staggered Portrait Pills (`kind: "staggered-pills"`)

- `render-peek` supports all 8 directions: `"bottom"`, `"top"`, `"left"`, `"right"`, `"bottom-right"`, `"bottom-left"`, `"top-right"`, `"top-left"` with `peek_width_frac`, `peek_height_frac`, `peek_cut`, `peek_cut_x`, `peek_cut_y`.
- `staggered-pills` stacks 3 full-scale horizontal control pills inside tall/portrait tiles alternating Right -> Left -> Right edge peeks (`pill_width_frac`, `pill_gap`, `peek_bleed`).

**Hardware & Tilted UI Edge-Peek Rule:** Always feed edge-to-edge screenshots into `tools/bezel.py` (never padded inside a dark frame that thickens the bezel). Render photorealistic hardware bezels and `tilt3d` cards large and bold, letting them peek cleanly from a corner or edge (`bottom-right` for laptops/displays, `top-right` for tilted cards bleeding off both top and right edges, `bottom` for iPhones over sonic arcs). Preview sheet: [Card Layout Variations](assets/previews/preview-04-card-layouts.png).

---

## 6. Perceptual OKLCH Brand-Adaptive Wallpapers (`bin/backdrop`) & `$brand.*` Tokens

Generate zero-banding deterministic studio wallpapers directly from your brand's colors in perceptual OKLCH space across **8 geometries** and **4 moods**:

- **8 geometries (`style=`):** `aurora`, `sheets`, `silk`, `prism`, `studio-horizon`, `mesh-flow`, `glass-folds`, `dusk-bloom`
- **4 moods (`mood=`):** `vivid`, `light`, `deep`, `obsidian`
- **Classic named palettes (still supported):** `aurora`, `cobalt`, `ocean`, `teal`, `dusk`, `sky`, `indigo`, `ember`, `forest`, `obsidian`, `graphite`

```bash
# CLI usage:
./apple-bento/bin/backdrop assets/wallpaper-hero.png 3840 2160 brand \
  style=glass-folds primary=#2563EB secondary=#06B6D4 mood=vivid seed=2

./apple-bento/bin/backdrop assets/wallpaper-dark.png 1600 1200 brand \
  style=studio-horizon primary=#10B981 secondary=#F59E0B mood=obsidian seed=4
```

Use directly inside any tile's `"bg"` in `tiles.json` (automatically reads `brand.json` colors and caches by hashed spec):

```json
"bg": {
  "backdrop": {
    "style": "silk",
    "mood": "deep",
    "seed": 3
  }
}
```

### Symbolic `$brand.*` Token Interpolation

Any hex color inside `"bg"` can reference `brand.json` symbolically (with optional 2-digit hex alpha suffix like `$brand.primary24`):
- `$brand.primary`, `$brand.secondary`, `$brand.surface_light`, `$brand.surface_dark`, `$brand.field`, `$brand.ink_light`, `$brand.ink_dark`
- `$brand.accent_gradient` (full array) and `$brand.accent_gradient.0`, `$brand.accent_gradient.1`, ...

---

## 7. 16 Procedural Tile Effects & 4-Step Composable BG Pipeline (`bin/compose`)

Every tile's `"bg"` executes a **4-step composable pipeline**:
1. **Base layer:** solid hex (`solid`/`color`), `gradient`, `linear`, `mesh`, or `image`/`wallpaper`/`backdrop`/`palette`.
2. **Surface, lighting, and depth overlays** (standalone OR layered over Step 1):
   - `bg.chromatic_mist` - silky two-tone atmospheric mist wash
   - `bg.studio_spotlight` - soft elliptical studio key light + subtle floor bounce
   - `bg.radial_glow` - multi-lobe Gaussian ambient aura behind focal hardware/UI
   - `bg.conic_prism` - smooth angular optical spectral sweep with radial fade
   - `bg.glass_ribbons` - curved overlapping translucent optical glass sheets with specular rim highlights
   - `bg.caustic_bands` - sweeping Liquid Glass optical caustic light ribbons
   - `bg.specular_arc` - subtle curved optical lens/horizon glass arc
   - `bg.rings` (alias `bg.ripples`) - crisp concentric ripples
   - `bg.sonic_arcs` - bilateral acoustic or wireless arcs
   - `bg.pulse_rings` - dark or light luminous concentric halo rings with soft center glow
   - `bg.contour_waves` - anti-aliased topographic / acoustic iso-lines
   - `bg.grid_perspective` - architectural perspective floor or orthographic grid
   - `bg.dot_matrix` - studio micro-dot grid with radial vignette and optional `inner_clear`
   - `bg.halftone_bloom` - variable-radius micro-dot halftone bloom radiating from focal center
   - `bg.radial_ticks` - chronograph / precision dial major + minor radial ticks
   - Plus `bg.mesh` and `bg.linear` dithered gradients in Step 1.
3. **Atmospheric finishes:** `bg.vignette` (smooth edge darkening/tinting) and `bg.film_grain` (subtle 2-octave photographic micro-grain).
4. **Upgraded `bg.scrim`:** vertical (`y0`, `y1`), angled (`angle`), or radial (`radial: true`, `center`, `r0`, `r1`, `locations`).

```json
"bg": {
  "solid": "$brand.surface_dark",
  "studio_spotlight": {
    "color": "$brand.primary",
    "accent_color": "$brand.secondary",
    "center": [0.5, 0.24],
    "opacity": 0.28,
    "floor_bounce": 0.08
  },
  "vignette": {"color": "#000000", "strength": 0.28},
  "film_grain": {"strength": 0.012}
}
```

### Dual-Pass Tinted Contact Shadows & Layer Blending

Every image layer supports `opacity` (`0..1`), `blend_mode` (`"normal" | "multiply" | "screen" | "plusLighter" | "softLight"`), and a two-pass `shadow` (broad ambient shadow + crisp tight `contact` shadow, both supporting tinted `color` hex):

```json
"shadow": {
  "x": 0, "y": 18, "blur": 36, "color": "#0F172A", "alpha": 0.18,
  "contact": {"x": 0, "y": 4, "blur": 10, "color": "#0F172A", "alpha": 0.26}
}
```

---

## 8. 1:1 Apple WWDC25 Liquid Glass & Typography

### Liquid Glass Hero Wordmark (`tools/hero.sh` -> `bin/glassword`)
```bash
./apple-bento/tools/hero.sh work/hero.png 1488 672 "reddit" glass-milky examples/reddit/assets/reddit-hero-wall.png
```
Pure native single-pass `.glassEffect(.regular)` (`stack=1`, `shadow=0`, zero synthetic `.stroke()` bevels) with glyph winding normalization and `--scheme light | dark | obsidian`. Always inspect `work/hero-proof.png` (400% rim refraction side-by-side).

### Halo-Free Liquid Glass SF Symbol Strip (`bin/glyph`)
```bash
./apple-bento/bin/glyph assets/glyph-row.png \
  --row "dial.medium.fill,bolt.fill,waveform,eyedropper.halffull,slider.horizontal.3,square.stack.3d.up.fill,command" \
  --height 115 --pitch 155 --stops "#1D4ED8,#3B82F6,#06B6D4" --bg "#FFFFFF"
```
Supports `--mode glass | jelly | gradient | flat` with 0 px halo and 3D jelly skylight shading.

### 2x Retina Liquid Glass Keycaps (`bin/keycaps`)
```bash
./apple-bento/bin/keycaps assets/ui-shortcuts.png \
  --keys "⇧,⌘,P" --size 168 --gap 32 --scheme dark --tint 0.34 --bg "#2638A8"
```
Renders 2x Retina SF Symbol modifier and letter glyphs in `--scheme light | dark` with crisp specular rims and zero outline borders.

### Optical Ink-Centered Typography (`bin/compose`)
Set `typography.display` in `brand.json` (or per-block `font` in `layout.json`) to `"SF Pro"` (default), `"SF Pro Rounded"`, `"SF Mono"`, `"New York"`, or any installed custom font family. All tile labels and symmetric `version-lockup` stacks are optically ink-centered. Preview sheet: [OKLCH Brand Wallpapers & 1:1 WWDC25 Liquid Glass](assets/previews/preview-05-brand-wallpapers-and-glass.png).

---

## 9. Templates Included

- **16:9 / 16:10 Bento Slides (`20x12` module):** `macos`, `ios`, `ipados`, `tvos`, `visionos`, `watchos`
- **4-Panel Social Carousels (`4800x1500` -> four `1200x1500` panels):** `carousel-a`, `carousel-b`, `carousel-c`
