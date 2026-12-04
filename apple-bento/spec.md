# BentoKit Specification (20x12 Grid & v3.1 Primitives)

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
4. **Labels: short, sentence case, honest.** SF Pro Medium `48 px` (`52 px` on carousels), noun phrases of `1 to 5` words (max `6`), sentence case (`brand.json` `proper_nouns` lists capitalized brand/feature names), `"and"` never `"&"`, curly quotes/apostrophes only, zero em dashes (`U+2014`). One label per non-hero tile (no subtitles; only the version lockup carries a 2-line headline). Narrow tiles wrap onto two balanced lines (`"wrap": "balance"`) rather than shrinking font size.
5. **Real Liquid Glass only.** The hero wordmark uses real macOS SwiftUI `.glassEffect` rendered offscreen through Core Animation `CARenderer` (`bin/glassword`), never fake CSS/Photoshop bevels or blurs. Always verify the auto-generated `hero-proof.png` (400% refraction comparison against `hero-noglass.png`).
6. **Clean edges, zero outlines, no fake borders, and authentic Icon Composer icons.** Every floating layer must fade cleanly to transparent (`alpha == 0`) along its outer `2 px` ring on every non-bleeding side (`bin/compose` refuses clipped shadows or dirty borders). Never draw outline/stroke borders around cards, pills, or inner boxes, never wrap a real UI component in an artificial frame, and ALWAYS author/render macOS app and tool icons through Apple Icon Composer (`tools/make_icon.py` -> `ictool --design-generation 27`), never flat CSS boxes.
7. **Horizontal gradient type.** Brand gradient text runs left-to-right across the entire block ink box (`gradient_dir: "horizontal"`) and is reserved for the version lockup (no type-only filler tiles).

## 3. Tile Recipes (R1 to R12)

| Id | Recipe | Visual Pattern | `kind` in `tiles.json` |
|---|---|---|---|
| R1 | Icon tile | Large crisp app/feature icon (~296 px in 538x496 tile), label below | `icon` |
| R2 | Floating object | One real UI card/widget floating whole (55-80% fill) with soft shadow | `render-float` |
| R3 | Edge peek | One real UI surface bleeding cleanly off top, bottom, left, or right edge; label on opposite edge | `render-peek` |
| R4 | Liquid Glass glyph row | 5 to 8 real `.glassEffect` SF Symbols sweeping left-to-right across your brand gradient (`bin/glyph --row`) | `icon-row` |
| R5 | Icon row | 4 to 8 real feature/plugin icons spaced evenly across a wide tile | `icon-row` |
| R6 | Single UI control, big | One control pill, toggle row, or search bar rendered large so its UI text approaches label size | `render-float` |
| R7 | Wall + floating element | Distinct accent wallpaper or procedural backdrop + ONE floating UI element + white label | `wall-float` |
| R8 | Full-bleed capture | Edge-to-edge photo or full-screen UI frame with optional subtle edge scrim (`"scrim": true`) | `full-bleed` |
| R9 | Side / version lockup | App icon beside (or stacked above) brand-gradient release title + channel/version | `version-lockup` / `icon-beside` |
| R10 | Card sequence | 3+ related cards/covers side by side at uniform height | `card-sequence` |
| R11 | Text UI | Real typographic UI component (command output, lyrics, transcript, code snippet) rendered large | `render-float` / `render-peek` |
| R12 | Procedural studio effects | Soft code-drawn `bg.rings`, `bg.dot_matrix`, `bg.radial_ticks`, `bg.caustic_bands`, `bg.sonic_arcs`, or `bg.pulse_rings` behind one focal icon, device, glyph row, or control | `icon` / `icon-row` / `render-float` / `render-peek` |
| R13 | Photorealistic hardware bezel | Transparent-screen Apple hardware bezel (`tools/bezel.py` + `apple-bento/bezels/` with fail-closed `--screenshot-cutout`: MacBook Pro ProLED/Notch, MacBook Neo, Studio Display XDR, iMac, iPhone) rendered **large and bold**, peeking cleanly from a tile corner/edge (`bottom-right`, `bottom`) with the label anchored opposite | `render-peek` |
| R14 | 3D tilted UI stage | Real app UI screenshot rendered in crisp 3D perspective (`bin/tilt3d`: `left`, `right`, `hero-back`, `isometric`, `fan-stack`), peeking boldly from a corner/edge (`top-right` bleeding off both top and right edges, or `top` center-top) | `render-peek` / `render-float` |
| R15 | Liquid Glass keycaps | Real `.glassEffect` shortcut keycaps (`bin/keycaps`) over a coloured studio wall or white tile | `wall-float` / `render-float` |
| R16 | Staggered portrait pills | 3 full-scale horizontal control pills stacked cleanly inside a tall/portrait tile, alternating Right -> Left -> Right edge peeks above the bottom label | `staggered-pills` |
| Hero | Liquid Glass wordmark | Brand + major version (e.g. `"Lumina 2"`) in real `.glassEffect`, vertically centred (`capmid=0.49`) over hero wallpaper | `hero` |

## 4. Hero & Accent Wallpapers

Configure your wallpapers once in `brand.json`:
- `assets.hero_wallpaper`: high-resolution (`>= 1600 px` wide, ideally `3840x2160`) atmospheric or studio wallpaper for the centre hero tile. If left empty, `tools/hero.sh` generates a deterministic studio backdrop with `bin/backdrop`.
- `assets.accent_wallpapers`: named dictionary (e.g. `"ocean"`, `"dusk"`, `"slate"`) referenced in `tiles.json` as `"bg": {"wallpaper": "ocean"}`. Never repeat the same wallpaper on two non-hero tiles.
- Procedural palettes built into `bin/backdrop`: `aurora`, `cobalt`, `ocean`, `dusk`, `sky`, `indigo`, `ember`, `forest`, `obsidian`, `graphite`. Reference them as `"bg": {"palette": "ocean"}`.
- Keep the Liquid Glass hero single-pass and zero-shadow using `.regular` tinted pure white (`1,1,1` at `0.55`, `stack=1`, `shadow=0`). Never use `.clear` on hero wordmarks (unfrosted caustics crease down narrow letter strokes), never use `--stack 2`, and never add muddy shadow halos behind hero glass letters.

## 5. 4-Panel Social Carousel (`4800 x 1500`)

Designed for X, Threads, and Instagram swipe posts:
- One continuous `4800 x 1500` canvas cut at `x = 1200, 2400, 3600` into four `1200 x 1500` panels (`panel-1.png` .. `panel-4.png`).
- Same scale, radius (`72 px`), and gutter (`32 px`, split `16 px` each side of a seam) as the 16:9 Bento, so the exact same UI renders drop right in.
- Labels use `52 px` so they remain crisp (~17 pt) on 390 pt phone screens.
- **Panel 1** is a standalone cover holding the tall hero (`1148 x 694`) plus your headline feature.
- **At least two of the three seams** must be bridged (`"seam_bridge": true`) by a tile whose visual splits cleanly at a natural gap (a wall flowing across while the UI sits whole inside one panel, or an icon/card row split between items).
- A seam may NEVER slice through text, an icon, a face, a UI control, or the Liquid Glass hero word.
- Templates: `templates/carousel-{a,b,c}.json` (`carousel-b` recommended for bold zero-void framing; strip preview uses crisp 6 px dark dividers). Run via `render_bento.py --carousel carousel-b` or `tools/carousel.py`.

## 6. Review Gate

Before publishing any Bento or carousel:
1. Run `tools/lint.py` and fix every error (`0` errors required).
2. Inspect `hero-proof.png` at 400% to verify crisp Liquid Glass rim refraction and clean letter counters.
3. Generate a review pack (`--review-dir review`) and inspect every 100% tile crop (`review/tiles/*-100.png`) plus `downsample-1600.png` and `downsample-1600-labels.png`.
4. Verify every label honestly describes what is visually shown in its tile.
