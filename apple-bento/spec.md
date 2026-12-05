# BentoKit Specification (20x12 Grid & v4 Visual System)

A brand-agnostic, deterministic Bento card and 4-panel social carousel system modeled on Apple's keynote "all the features" recap slides. Every geometry value, legibility floor, and composition rule is enforced in code (`bin/compose` and `tools/lint.py`).

## 1. The 20 x 12 Module Grid

All six Bento templates (`templates/{macos,ios,ipados,tvos,visionos,watchos}.json`) sit on ONE exact 20 x 12 module at `3840 x 2160`:

- **Canvas field:** `#E9E9E9` (configurable via `brand.json`)
- **Margins:** `36 px` left/right, `40 px` top/bottom
- **Gutter:** `32 px` both horizontally and vertically
- **Column pitch:** `190 px` (module width `158 px`); **Row pitch:** `176 px` (module height `144 px`)
- **Tile sizes:** a tile spanning `n` columns by `m` rows is `(190n - 32)` by `(176m - 32)` px (widths `348, 538, 728, 918, 1108, 1488`; heights `320, 496, 672, 848`)
- **Column groups:** `6 | 8 | 6` columns (`1108 | 1488 | 1108 px`)
- **Hero tile:** columns `6..14`, rows `4..8` -> `1488 x 672 px` at `(1176, 744)`
- **Continuous corner radius:** `72 px` (SwiftUI `.continuous` squircle)
- **Aspect re-proportioning:** `3200 x 2000` (16:10) re-fits column widths with `W` and row pitch with `H` while keeping gutters even (never stretched).

Rotate templates across releases (`macos`, `ios`, `ipados`, `tvos`, `visionos`, `watchos`) so announcements stay visually fresh.

## 2. Core Visual Rules (Enforced by Composer & Linter)

1. **One component per tile, shown big.** Crop to the single UI component that proves the feature and capture/render it natively at or above placed size (never upscaled). Primary UI text should be `>= 28 px` at 3840; hard floor is `20 px` (`25 px` on carousels). Declare `min_text_pt` and `render_scale` on every UI layer (`0` for non-text visuals). Never paste an entire window, settings pane, or tiny multi-screenshot collage into a tile.
2. **Mostly crisp white tiles.** At least `55%` of non-hero tiles must be white (target `65-75%`). At most `2` near-black tiles, never edge-adjacent. Never place two edge-adjacent coloured tiles on the same background or palette.
3. **12 to 20 tiles, 6+ distinct recipes.** Every tile communicates one distinct feature or upgrade. Never reuse the same capture or wallpaper across multiple non-hero tiles. Cap bare icon tiles around 1 in 5 (linter errors above `34%` on Bentos, `40%` on carousels).
4. **Labels: short, sentence case, honest.** Optically ink-centered SF Pro Display Medium `48 px` (`52 px` on carousels; also supports `SF Pro Rounded`, `SF Mono`, `New York`, or custom installed families via `defaults.font_family`), noun phrases of `1 to 5` words (max `6`), sentence case (`brand.json` `proper_nouns` lists capitalized brand/feature names), `"and"` never `"&"`, curly quotes/apostrophes only, zero em dashes (`U+2014`). One label per non-hero tile (no subtitles; only the symmetric `version-lockup` carries a 2-line headline). Narrow tiles wrap onto two balanced lines (`"wrap": "balance"`) rather than shrinking font size.
5. **1:1 Pure Native Apple WWDC25 Liquid Glass only.** The hero wordmark uses pure native macOS SwiftUI `.glassEffect(.regular)` rendered offscreen through Core Animation `CARenderer` (`bin/glassword`, `tint=0.50`, `stack=1`, `shadow=0`, zero synthetic `.stroke()` bevels) with glyph winding normalization and `light`/`dark`/`obsidian` schemes, never fake CSS/Photoshop bevels or blurs. Always verify the auto-generated `hero-proof.png` (400% refraction comparison against `hero-noglass.png`).
6. **Clean edges, zero outlines, no fake borders, and authentic Icon Composer icons.** Every floating layer must fade cleanly to transparent (`alpha == 0`) along its outer `2 px` ring on every non-bleeding side (`bin/compose` refuses clipped shadows or dirty borders). Never draw outline/stroke borders around cards, pills, or inner boxes, never wrap a real UI component in an artificial frame, and ALWAYS author/render macOS app and tool icons through Apple Icon Composer (`tools/make_icon.py` -> `ictool --design-generation 27`), never flat CSS boxes.
7. **Horizontal gradient type.** Brand gradient text runs left-to-right across the entire block ink box (`gradient_dir: "horizontal"`) and is reserved for the version lockup (no type-only filler tiles).

## 3. Tile Recipes (R1 to R22)

| Id | Recipe | Visual Pattern | `kind` in `tiles.json` |
|---|---|---|---|
| R1 | Icon tile | Large crisp app/feature icon (~296 px in 538x496 tile), label below | `icon` |
| R2 | Floating object | One real UI card/widget floating whole (55-80% fill) with optional dual-pass tinted contact shadow | `render-float` |
| R3 | Edge peek | One real UI surface bleeding cleanly off any of 8 edges/corners (`top`, `bottom`, `left`, `right`, `bottom-right`, `bottom-left`, `top-right`, `top-left`); label opposite | `render-peek` |
| R4 | Liquid Glass glyph row | 5 to 8 halo-free `.glassEffect` or 3D jelly SF Symbols sweeping left-to-right across your brand gradient (`bin/glyph --row`) | `icon-row` |
| R5 | Icon row | 4 to 8 real feature/plugin icons spaced evenly across a wide tile | `icon-row` |
| R6 | Single UI control, big | One control pill, toggle row, or search bar rendered large so its UI text approaches label size | `render-float` |
| R7 | Wall + floating element | Distinct accent wallpaper, OKLCH brand backdrop, or procedural surface + ONE floating UI element + white label | `wall-float` |
| R8 | Full-bleed capture | Edge-to-edge photo or full-screen UI frame with optional directional or radial scrim (`bg.scrim`) | `full-bleed` |
| R9 | Side / version lockup | App icon beside or symmetrically stacked above brand-gradient release title + channel/version | `version-lockup` / `icon-beside` |
| R10 | Card sequence | 3+ related cards/covers side by side at uniform height | `card-sequence` |
| R11 | Text UI | Real typographic UI component (command output, lyrics, transcript, code snippet) rendered large | `render-float` / `render-peek` |
| R12 | Procedural studio effects | 16 composable procedural surface, lighting, and depth effects (`compose.swift`) + `vignette` + `film_grain` + `$brand.*` token interpolation | `icon` / `icon-row` / `render-float` / `render-peek` |
| R13 | Photorealistic hardware bezel | 46 multi-colorway official Apple hardware frames across 8 families (`tools/bezel.py` + `composite-duo` with fail-closed cutout matching: `proled`, `proled-nopill`, `notch`, `notchless`, `dynamic-island`, `punch-camera`) rendered **large and bold**, peeking cleanly from a tile corner/edge | `render-peek` / `render-pair` |
| R14 | 3D tilted UI stage | Real app UI screenshot rendered in crisp 3D perspective (`bin/tilt3d`: `left`, `right`, `hero-back`, `isometric`, `fan-stack`, `float-slight`, `hero-lift`, `cascade`, `duo-angle` with `--specular-rim` and `--shadow-color`) | `render-peek` / `render-float` |
| R15 | 2x Retina Liquid Glass keycaps | Crisp `.glassEffect` SF Symbol shortcut keycaps (`bin/keycaps`, `--scheme light \| dark`) over a coloured studio wall or white tile | `wall-float` / `render-float` |
| R16 | Staggered portrait pills | 3 full-scale horizontal control pills stacked cleanly inside a tall/portrait tile, alternating Right -> Left -> Right edge peeks above the bottom label | `staggered-pills` |
| R17 | Icon grid | Optically centered 2x2 or 3x2 grid of Icon Composer icons above or below label (`cols`, `icon_gap`) | `icon-grid` |
| R18 | Layered depth stack | 2 to 3 real UI renders layered in an overlapping depth cascade (`stack_dir`: `up-right \| down-right \| up`, `stack_scale_step`) | `render-stack` |
| R19 | Paired visuals | 2 real UI or hardware visuals side-by-side or staggered (`pair_layout`: `side-by-side \| staggered`, optional `peek`, carousel seam-aware) | `render-pair` |
| R20 | Split beside tile | 1 real UI render anchored right or left (`visual_side`, `visual_frac`, optional `peek_edge`) with label centered in the opposite half | `render-beside` |
| R21 | Multi-row pill wall | Multi-row staggered UI pills bleeding off both left and right tile edges above label (`rows`, `row_gap`, `pill_gap`, `peek_bleed`) | `pill-wall` |
| R22 | Native spotlight crop | Native-resolution (`<= 1:1`, never upscaled) focal detail crop around `focus: [fx, fy]` peeking cleanly with label breathing room | `spotlight-crop` |
| Hero | Liquid Glass wordmark | Brand + major version (e.g. `"Droppy 10"` or `"reddit"`) in calibrated `.glassEffect(.regular)`, vertically centred (`capmid=0.49`) over hero wallpaper | `hero` |

## 4. 4-Step Composable Tile Background Pipeline (`bin/compose`)

Every tile `"bg"` dictionary supports symbolic `$brand.*` token interpolation (`$brand.primary`, `$brand.secondary`, `$brand.surface_light`, `$brand.surface_dark`, `$brand.accent_gradient`, plus 2-digit hex alpha suffixes like `$brand.primary22`) and executes in four composable stages:

1. **Base layer:** solid hex (`solid`/`color`), `gradient`, `linear`, `mesh`, or raster `image` (including `wallpaper`, `backdrop`, and `palette` resolved by `tools/kinds.py`).
2. **Surface, lighting, and depth overlays (16 procedural effects total with `mesh`/`linear`):** `chromatic_mist`, `studio_spotlight`, `radial_glow`, `conic_prism`, `glass_ribbons`, `caustic_bands`, `specular_arc`, `rings` (`ripples`), `sonic_arcs`, `pulse_rings`, `contour_waves`, `grid_perspective`, `dot_matrix`, `halftone_bloom`, and `radial_ticks`. Each runs standalone on its `base` hex OR layers cleanly over Step 1.
3. **Atmospheric finish modifiers:** `vignette` (smooth edge darkening/tinting) and `film_grain` (2-octave micro-grain clipped cleanly inside the squircle).
4. **Upgraded `scrim`:** vertical (`y0`, `y1`), angled (`angle`), or radial (`radial: true`, `center`, `r0`, `r1`, `locations`).

Image layers additionally support `opacity` (`0..1`), `blend_mode` (`normal`, `multiply`, `screen`, `plusLighter`, `softLight`), and dual-pass tinted contact shadows (`shadow` with nested `contact: {x, y, blur, color, alpha}`).

## 5. Brand-Adaptive OKLCH Wallpapers & Brand Ingestion

Configure your brand automatically via `tools/ingest_brand.py` (`--package`, `--repo`, `--app`, `--web-dir`, `--url`, `--generate-wallpapers`) or `tools/discover_brand.py`, and curate matched hardware colorways and tile craft via `tools/curate_style.py`:

- `assets.hero_wallpaper`: high-resolution (`>= 1600 px` wide, ideally `3840x2160`) atmospheric or studio wallpaper for the centre hero tile. If left empty, `tools/hero.sh` generates a deterministic OKLCH studio backdrop with `bin/backdrop`.
- `assets.accent_wallpapers`: named dictionary referenced in `tiles.json` as `"bg": {"wallpaper": "ocean"}`. Never repeat the same wallpaper on two non-hero tiles.
- **8 perceptual OKLCH brand-adaptive wallpaper geometries (`bin/backdrop` via `bg.backdrop`):** `aurora`, `sheets`, `silk`, `prism`, `studio-horizon`, `mesh-flow`, `glass-folds`, `dusk-bloom` across **4 moods** (`vivid`, `light`, `deep`, `obsidian`) with deterministic `seed`.
- **11 classic named palettes (`bg.palette`):** `aurora`, `cobalt`, `ocean`, `teal`, `dusk`, `sky`, `indigo`, `ember`, `forest`, `obsidian`, `graphite`.
- Keep the Liquid Glass hero single-pass and zero-shadow using pure native `.regular` (`tint=0.50`, `stack=1`, `shadow=0`, zero synthetic `.stroke()` bevels). Never use `.clear` on hero wordmarks, never use `--stack 2`, and never add muddy shadow halos behind hero glass letters.

## 6. 4-Panel Social Carousel (`4800 x 1500`)

Designed for X, Threads, and Instagram swipe posts:
- One continuous `4800 x 1500` canvas cut at `x = 1200, 2400, 3600` into four `1200 x 1500` panels (`panel-1.png` .. `panel-4.png`).
- Same scale, radius (`72 px`), and gutter (`32 px`, split `16 px` each side of a seam) as the 16:9 Bento, so the exact same UI renders drop right in.
- Labels use `52 px` so they remain crisp (~17 pt) on 390 pt phone screens.
- **Panel 1** is a standalone cover holding the tall hero (`1148 x 694`) plus your headline feature.
- **At least two of the three seams** must be bridged (`"seam_bridge": true`) by a tile whose visual splits cleanly at a natural gap (a wall flowing across while the UI sits whole inside one panel, or an icon/card/pair row split between items).
- A seam may NEVER slice through text, an icon, a face, a UI control, or the Liquid Glass hero word.
- Templates: `templates/carousel-{a,b,c}.json` (`carousel-b` recommended for bold zero-void framing; strip preview uses crisp 6 px dark dividers). Run via `render_bento.py --carousel carousel-b` or `tools/carousel.py`.

## 7. Review Gate

Before publishing any Bento or carousel:
1. Run `tools/lint.py` and fix every error and warning (`0` errors, `0` warnings).
2. Inspect `hero-proof.png` at 400% to verify crisp Liquid Glass inner bevel, rim refraction, and clean letter counters.
3. Generate a review pack (`--review-dir review`) and inspect every 100% tile crop (`review/tiles/*-100.png`) plus `downsample-1600.png` and `downsample-1600-labels.png`.
4. Verify every label honestly describes what is visually shown in its tile.
