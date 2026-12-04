# BentoKit Visual Primitive & Recipe Catalog

Pick and mix any of these ready-to-use Apple-grade primitives directly in your `tiles.json` or CLI pipeline. Every primitive works natively with `brand.json`, refuses upscaling, and passes `lint.py` with zero slop.

---

## 1. SOTA Multi-Layer Liquid Glass Icons (`tools/make_icon.py`)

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

Use in `tiles.json` as `kind: "icon"`, `kind: "icon-row"`, or `kind: "version-lockup"`.

---

## 2. Photorealistic Hardware Bezels (`tools/bezel.py` + `apple-bento/bezels/`)

Composite ANY real screenshot into the 9 bundled transparent-screen Apple hardware bezels with strict fail-closed cutout matching (`proled` / `proled-nopill` / `notch` / `notchless` / `dynamic-island`) and optional 3D perspective tilt:

```bash
# List all 9 bundled hardware bezels and their cutout types:
python3 apple-bento/tools/bezel.py list

# MacBook Pro 16" ProLED Space Black (notchless / Camera Island screenshot):
python3 apple-bento/tools/bezel.py composite raw/app-screen.png assets/device-macbook.png \
  --bezel mbp16-proled-black-nopill --screenshot-cutout proled-nopill --width 1800

# MacBook Pro 16" Space Black (physical notch screenshot ONLY):
python3 apple-bento/tools/bezel.py composite raw/notch-screen.png assets/device-mbp-notch.png \
  --bezel mbp16-black-notch --screenshot-cutout notch --width 1800

# MacBook Neo Citrus or Apple Studio Display XDR (notchless desktop screenshot):
python3 apple-bento/tools/bezel.py composite raw/studio.png assets/device-neo.png \
  --bezel macbook-neo-citrus --screenshot-cutout notchless --width 1680

python3 apple-bento/tools/bezel.py composite raw/studio.png assets/device-xdr.png \
  --bezel studio-xdr-light --screenshot-cutout notchless --width 1680

# iPhone Pro Natural Titanium (Dynamic Island screenshot):
python3 apple-bento/tools/bezel.py composite raw/ios-screen.png assets/device-iphone.png \
  --bezel iphone-titanium --screenshot-cutout dynamic-island --width 820
```

Bundled bezels: `mbp16-proled-black`, `mbp16-proled-black-nopill`, `mbp16-black-notch`, `macbook-neo-citrus`, `macbook-air-midnight`, `studio-xdr-light`, `studio-xdr-dark`, `imac-green`, `iphone-titanium`.
Optional `--tilt`: `none` (default), `left`, `right`, `hero-back`.

---

## 3. Real 3D Tilted App & UI Stages (`bin/tilt3d`)

Give ANY real UI screenshot, popover, widget, or card stack crisp hardware-accelerated 3D perspective with subtle studio sheen and natural grounded shadow (100% real app pixels):

```bash
# Single UI card tilted cleanly in 3D space
./apple-bento/bin/tilt3d raw/inspector.png assets/ui-inspector-3d.png \
  --angle right --radius 52 --sheen 0.14 --shadow 0.22

# Isometric showcase tilt
./apple-bento/bin/tilt3d raw/dashboard.png assets/ui-iso.png \
  --angle isometric --radius 48 --sheen 0.16 --shadow 0.26

# Fanned 3-card 3D depth stack (comma-separated real PNGs)
./apple-bento/bin/tilt3d raw/card1.png,raw/card2.png,raw/card3.png assets/ui-stack-3d.png \
  --angle fan-stack --radius 44 --sheen 0.12 --shadow 0.24
```

Supported `--angle` presets: `left`, `right`, `hero-back`, `isometric`, `fan-stack` (or override `--rx`, `--ry`, `--rz`, `--perspective`).

---

## 4. Directional Edge-Peek Tiles (`kind: "render-peek"`)

Let any real UI component or 3D device frame peek cleanly off an edge of its squircle tile, with the label automatically placed on the opposite edge:

Supported `peek` values: `"bottom"`, `"top"`, `"left"`, `"right"`, `"bottom-right"`, `"bottom-left"`, `"top-right"`, `"top-left"`.

```json
{
  "id": "quick-palette",
  "slot": "l2",
  "label": "Quick Palette",
  "kind": "render-peek",
  "peek": "bottom",
  "peek_width_frac": 0.84,
  "peek_cut": 180,
  "sources": [
    {"image": "assets/ui-palette.png", "render_scale": 3, "native": true, "min_text_pt": 14}
  ]
}
```

Tip: Always set `peek_cut` (or `peek_cut_x` / `peek_cut_y` on corner peeks) so the cut falls cleanly in a natural gap between rows or below the focal area, never mid-line through text.

**Hardware & Tilted UI Edge-Peek Rule:** Always feed edge-to-edge screenshots into `tools/bezel.py` (never padded inside a dark frame that thickens the bezel). Never shrink photorealistic hardware bezels (MacBook Pro, MacBook Neo, Studio Display XDR, iMac, iPhone) or `tilt3d` angled cards into small centered thumbnails floating in whitespace. Render them **larger and bolder** (`--width 1800` for laptops/displays) and let them peek cleanly out of a corner or edge: `peek: "bottom-right"` for MacBooks/Studio Displays with the label cleanly above, `peek: "top"` center-top for tall cards (Floating Player) or 3D fan stacks with the label centered below, `peek: "top-right"` for tilted 3D cards bleeding off **BOTH** top and right edges (setting `peek_cut_x` / `peek_cut_y` past `tilt3d`'s transparent shadow pad), or `peek: "bottom"` for iPhone over sonic arcs and full-width hardware duos.

---

## 5. Procedural Tile Effects (Zero Banding, Pure Code)

Drop any of these directly into a tile's `"bg"` object:

### Concentric Ripples (`bg.rings` / `bg.ripples`)
Ideal behind an `ictool` timer, audio, alert, or sync icon on a crisp white tile (still counts toward the `>= 55%` white tile share):
```json
"bg": {
  "rings": {
    "base": "#FFFFFF",
    "color": "#F97316",
    "center": [0.5, 0.42],
    "count": 7,
    "spacing": 42,
    "width": 16,
    "opacity": 0.13,
    "start": 95,
    "falloff": 0.25
  }
}
```

### Precision Studio Dot Matrix (`bg.dot_matrix`)
Ultra-clean micro-dot grid fading smoothly toward the tile edges (razor-sharp on white or obsidian technical/pro tiles):
```json
"bg": {
  "dot_matrix": {
    "base": "#FFFFFF",
    "color": "#1D4ED8",
    "spacing": 26,
    "dot_radius": 2.6,
    "opacity": 0.16,
    "center": [0.5, 0.42],
    "falloff": 0.46
  }
}
```

### Chronograph Radial Ticks (`bg.radial_ticks`)
Precision major + minor radial dial tick marks around an icon (ideal for timers, tempo, audio dials, or telemetry):
```json
"bg": {
  "radial_ticks": {
    "base": "#FFFFFF",
    "color": "#059669",
    "count": 60,
    "major_every": 5,
    "inner_r": 146,
    "outer_r": 236,
    "opacity": 0.24,
    "center": [0.5, 0.42],
    "falloff": 0.30
  }
}
```

### Liquid Glass Optical Caustics (`bg.caustic_bands`)
Delicate sweeping translucent optical light ribbons across a crisp white or obsidian tile (zero harsh neon, zero borders):
```json
"bg": {
  "caustic_bands": {
    "base": "#FFFFFF",
    "color": "#2563EB",
    "accent_color": "#06B6D4",
    "angle": -26,
    "bands": 3,
    "opacity": 0.14,
    "curve": 0.18
  }
}
```

### Staggered Portrait Pills (`kind: "staggered-pills"`)
For tall/portrait tiles showcasing horizontal toggles or chips, NEVER float one lonely pill. Stack 3 full-scale pills alternating Right -> Left -> Right edge peeks:
```json
{
  "id": "metal-toggle",
  "slot": "c6",
  "label": "Instant toggle controls",
  "kind": "staggered-pills",
  "pill_width_frac": 1.04,
  "pill_gap": 28,
  "peek_bleed": 0.14,
  "shadow": false,
  "sources": [
    {"image": "assets/ui-toggle-pill.png", "render_scale": 3, "native": true, "min_text_pt": 23},
    {"image": "assets/ui-toggle-2.png", "render_scale": 3, "native": true, "min_text_pt": 23},
    {"image": "assets/ui-toggle-3.png", "render_scale": 3, "native": true, "min_text_pt": 23}
  ]
}
```

### Directional Sonic / Wireless Arcs (`bg.sonic_arcs`)
Bilateral acoustic or signal arcs radiating cleanly left and right behind a device, speaker, or AirPods tile:
```json
"bg": {
  "sonic_arcs": {
    "base": "#FFFFFF",
    "color": "#2563EB",
    "center": [0.5, 0.72],
    "count": 4,
    "spacing": 52,
    "width": 12,
    "opacity": 0.14,
    "start": 130,
    "spread": 40
  }
}
```

### Dark Luminous Pulse Rings (`bg.pulse_rings`)
Soft glowing concentric halos on a deep obsidian surface (ideal for dark focal tools like Color Loupe, Focus, or Night Mode):
```json
"bg": {
  "pulse_rings": {
    "base": "#0C0E14",
    "color": "#3B82F6",
    "center": [0.5, 0.36],
    "count": 5,
    "spacing": 72,
    "width": 24,
    "opacity": 0.16,
    "start": 96,
    "glow": 0.22
  }
}
```

### Smooth Studio Mesh Gradient (`bg.mesh`)
Multi-point triangular-dithered studio mesh gradient:
```json
"bg": {
  "mesh": {
    "colors": ["#1D4ED8", "#06B6D4", "#4F46E5", "#0F172A"],
    "points": [[0.15, 0.2], [0.85, 0.25], [0.25, 0.85], [0.85, 0.8]]
  }
}
```

### Linear Gradient (`bg.linear`)
CSS-angle linear gradient (`180` = top to bottom):
```json
"bg": {
  "linear": {
    "angle": 155,
    "stops": ["#1D4ED8", "#3B82F6", "#06B6D4"]
  }
}
```

### Studio Sheet Wallpapers (`bin/backdrop` via `bg.palette`)
Built-in deterministic curved translucent studio backdrops: `aurora`, `cobalt`, `ocean`, `teal`, `dusk`, `sky`, `indigo`, `ember`, `forest`, `obsidian`, `graphite`.
```json
"bg": {"palette": "indigo"}
```

---

## 6. Real SwiftUI Liquid Glass Elements

### Liquid Glass Hero Wordmark (`tools/hero.sh`)
```bash
./apple-bento/tools/hero.sh work/hero.png 1488 672 "Lumina 2" glass-milky assets/wallpaper-hero.png
```
Uses single-pass `.glassEffect(.regular)` pure white `0.55` (`stack=1`, `shadow=0`) for smooth frosted Apple WWDC25 glass with zero `.clear` caustic creases. Always inspect `work/hero-proof.png` (400% rim refraction side-by-side).

### Liquid Glass SF Symbol Strip (`bin/glyph --row`)
```bash
./apple-bento/bin/glyph assets/glyph-row.png \
  --row "dial.medium.fill,bolt.fill,waveform,eyedropper.halffull,slider.horizontal.3,square.stack.3d.up.fill,command" \
  --height 115 --pitch 155 --stops "#1D4ED8,#3B82F6,#06B6D4" --bg "#FFFFFF"
```

### Liquid Glass Keyboard Shortcuts (`bin/keycaps`)
```bash
./apple-bento/bin/keycaps assets/ui-shortcuts.png \
  --keys "⇧,⌘,P" --size 168 --gap 32 --scheme dark --tint 0.34 --bg "#2638A8"
```

---

## 7. Zero-Config Repo Auto-Discovery (`tools/discover_brand.py`)

```bash
python3 apple-bento/tools/discover_brand.py /path/to/your/repo --write-brand brand.json
```

## 8. Templates Included

- **16:9 / 16:10 Bento Slides (`20x12` module):** `macos`, `ios`, `ipados`, `tvos`, `visionos`, `watchos`
- **4-Panel Social Carousels (`4800x1500` -> four `1200x1500` panels):** `carousel-a`, `carousel-b`, `carousel-c`
