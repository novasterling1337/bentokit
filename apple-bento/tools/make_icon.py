#!/usr/bin/env python3
"""Apple Icon Composer (.icon + ictool --design-generation 27) builder and renderer.

Generates SOTA multi-layer Liquid Glass .icon bundles and renders them through Apple's
ictool with --design-generation 27 (Default, Dark, ClearLight, ClearDark).

Design principle (Apple macOS 27 Icon Composer craft):
- NEVER stamp a white SF Symbol onto a generic circle or rounded-square backplate.
- The icon tile itself IS the background fill (`fill-specializations`); never paint an inner plate.
- Sculpt 2 to 4 unique overlapping vector SVG object layers (`custom` subcommand) where a
  translucent refracting front glass group overlaps 15 to 40% over a coloured back body so
  ictool's optical glass engine bends light naturally across the object intersection.

usage:
  # Render an existing .icon bundle:
  make_icon.py render MyApp.icon out.png [--width 512] [--rendition Default|Dark|ClearLight|ClearDark]

  # Author a bespoke multi-layer sculpted .icon bundle from a JSON spec and render it:
  make_icon.py custom spec.json --out MyApp.icon [--render out.png] [--all-renditions DIR] [--width 512]

  # Quick SF Symbol icon (direct foreground glass glyph on tile, NO generic backplate by default):
  make_icon.py make --symbol waveform --bg "#34D399,#047857" --out MyApp.icon [--render out.png]
"""
import argparse
import json
import os
import subprocess
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
AB = os.path.normpath(os.path.join(HERE, '..'))
sys.path.insert(0, HERE)
from brand_config import ensure_compiled  # noqa: E402

ICTOOL_CANDIDATES = [
    '/Applications/Xcode.app/Contents/Applications/Icon Composer.app/Contents/Executables/ictool',
    '/Applications/Xcode-beta.app/Contents/Applications/Icon Composer.app/Contents/Executables/ictool',
    '/Applications/Icon Composer.app/Contents/Executables/ictool',
]
RENDITIONS = ('Default', 'Dark', 'ClearLight', 'ClearDark')


def find_ictool():
    env_p = os.environ.get('ICTOOL')
    if env_p and os.path.isfile(env_p) and os.access(env_p, os.X_OK):
        return env_p
    try:
        dev = subprocess.check_output(['xcode-select', '-p'], text=True, stderr=subprocess.DEVNULL).strip()
        cand = os.path.normpath(os.path.join(dev, '..', 'Applications', 'Icon Composer.app', 'Contents', 'Executables', 'ictool'))
        if os.path.isfile(cand) and os.access(cand, os.X_OK):
            return cand
    except Exception:
        pass
    for p in ICTOOL_CANDIDATES:
        if os.path.isfile(p) and os.access(p, os.X_OK):
            return p
    raise SystemExit('make_icon: Apple Icon Composer ictool not found. Install Xcode 26+ (Icon Composer.app) or set ICTOOL.')


def hex_to_srgb(h, alpha=1.0):
    h = h.strip().lstrip('#')
    if len(h) == 8:
        alpha = int(h[6:8], 16) / 255.0
        h = h[:6]
    if len(h) != 6:
        raise SystemExit(f'make_icon: invalid hex colour #{h}')
    r = int(h[0:2], 16) / 255.0
    g = int(h[2:4], 16) / 255.0
    b = int(h[4:6], 16) / 255.0
    return f'srgb:{r:.5f},{g:.5f},{b:.5f},{alpha:.5f}'


def _make_fill_val(fill_spec):
    """Turn '#AABBCC,#112233' or ['#AABBCC', '#112233'] or dict into an Icon Composer fill value."""
    if isinstance(fill_spec, dict):
        return fill_spec
    if isinstance(fill_spec, str):
        if fill_spec in ('system-light', 'system-dark'):
            return fill_spec
        if fill_spec.startswith('srgb:') or fill_spec.startswith('gray:'):
            return {'solid': fill_spec}
        parts = [s.strip() for s in fill_spec.split(',') if s.strip()]
    else:
        parts = list(fill_spec)
    if len(parts) == 1:
        return {'solid': hex_to_srgb(parts[0])}
    return {
        'linear-gradient': [hex_to_srgb(p) for p in parts],
        'orientation': {'start': {'x': 0.5, 'y': 0.0}, 'stop': {'x': 0.5, 'y': 1.0}},
    }


def _validate_svg(svg_text, group_name):
    """Sanity-check SVG markup for Icon Composer 1024x1024 vector hygiene."""
    if not svg_text or '<svg' not in svg_text:
        raise SystemExit(f'make_icon: group "{group_name}" does not contain valid <svg> markup')
    if 'viewBox' not in svg_text:
        sys.stderr.write(
            f'make_icon: warning: group "{group_name}" SVG has no viewBox; '
            'recommended viewBox="0 0 1024 1024" for optical alignment\n'
        )


def validate_rendered_png(out_png, pad=8):
    """Verify rendered icon PNG resolution, clean outer transparent ring, and optical centering."""
    from PIL import Image
    im = Image.open(out_png).convert('RGBA')
    w, h = im.size
    alpha = im.getchannel('A')
    bbox = alpha.getbbox()
    if bbox is None:
        raise SystemExit(f'make_icon: rendered icon {out_png} is completely transparent')

    if pad >= 2:
        # Check the outer 2px ring around all 4 edges is completely transparent.
        rings = [
            alpha.crop((0, 0, w, 2)),
            alpha.crop((0, h - 2, w, h)),
            alpha.crop((0, 0, 2, h)),
            alpha.crop((w - 2, 0, w, h)),
        ]
        outer2_max = max(r.getextrema()[1] for r in rings)
        if outer2_max != 0:
            raise SystemExit(
                f'make_icon: rendered icon {out_png} has dirty outer 2px ring '
                f'(max alpha={outer2_max}, expected 0 with pad={pad})'
            )

    cx = (bbox[0] + bbox[2]) / 2.0
    cy = (bbox[1] + bbox[3]) / 2.0
    dx = abs(cx - w / 2.0)
    dy = abs(cy - h / 2.0)
    if dx > 4.0 or dy > 4.0:
        sys.stderr.write(
            f'make_icon: warning: {out_png} tile bbox center ({cx:.1f}, {cy:.1f}) '
            f'drifts from canvas center ({w / 2.0:.1f}, {h / 2.0:.1f})\n'
        )
    return {'width': w, 'height': h, 'bbox': bbox, 'center': (cx, cy)}


def render_icon(icon_bundle, out_png, width=512, rendition='Default', platform='macOS', pad=8):
    if not os.path.isdir(icon_bundle) or not os.path.isfile(os.path.join(icon_bundle, 'icon.json')):
        raise SystemExit(f'make_icon: invalid .icon bundle (missing icon.json): {icon_bundle}')
    ictool = find_ictool()
    os.makedirs(os.path.dirname(os.path.abspath(out_png)), exist_ok=True)
    cmd = [
        ictool,
        os.path.abspath(icon_bundle),
        '--export-image',
        '--output-file', os.path.abspath(out_png),
        '--platform', platform,
        '--rendition', rendition,
        '--width', str(width),
        '--height', str(width),
        '--scale', '1',
        '--design-generation', '27',
    ]
    r = subprocess.run(cmd, capture_output=True, text=True)
    if r.returncode != 0:
        sys.stderr.write(r.stdout + r.stderr)
        raise SystemExit(f'make_icon: ictool failed ({r.returncode})')
    if pad > 0:
        from PIL import Image
        im = Image.open(out_png).convert('RGBA')
        out = Image.new('RGBA', (im.width + 2 * pad, im.height + 2 * pad), (0, 0, 0, 0))
        out.paste(im, (pad, pad))
        out.save(out_png)
    validate_rendered_png(out_png, pad=pad)
    print(f'make_icon: rendered {out_png} ({width}x{width}, pad={pad}, {rendition}, design-generation 27)')


def build_custom_icon(out_bundle, spec):
    """Author a bespoke multi-layer SOTA Liquid Glass .icon bundle from a spec dict.

    spec schema:
      {
        "bg": ["#4F8BFF", "#1219ED"] | "system-light" | "system-dark",
        "bg_dark": "system-dark",
        "groups": [   # frontmost group FIRST (Icon Composer z-order!)
          {
            "name": "FrontGlass",
            "svg": "<svg xmlns=... viewBox='0 0 1024 1024'>...</svg>",  # or "svg_path": "..."
            "fill": ["#FFFFFFFA", "#EEF4FFE0"],
            "fill_dark": ["#60A5FAFF", "#2563EBFF"],
            "glass": true,
            "translucency": 0.38,
            "refractivity": 0.58,
            "depth": 0.30,
            "blur": 0.0,
            "shadow": 0.45,
            "specular": true
          }
        ]
      }
    """
    if not isinstance(spec, dict) or 'bg' not in spec or not spec.get('groups'):
        raise SystemExit('make_icon: spec must be a JSON object with "bg" and a non-empty "groups" list')

    assets_dir = os.path.join(out_bundle, 'Assets')
    os.makedirs(assets_dir, exist_ok=True)
    # Remove stale SVGs if rebuilding in place
    for existing in os.listdir(assets_dir):
        if existing.endswith('.svg'):
            os.remove(os.path.join(assets_dir, existing))

    default_tinted_ladder = (0.96, 0.62, 0.44, 0.36)
    groups = []
    for idx, g in enumerate(spec['groups']):
        if not isinstance(g, dict) or not g.get('name'):
            raise SystemExit(f'make_icon: group at index {idx} must be an object with a "name"')
        svg_name = f'{idx + 1:02d}-{g["name"].lower().replace(" ", "-")}.svg'
        svg_dst = os.path.join(assets_dir, svg_name)
        if g.get('svg'):
            svg_text = g['svg']
        elif g.get('svg_path'):
            if not os.path.isfile(g['svg_path']):
                raise SystemExit(f'make_icon: group "{g["name"]}" svg_path not found: {g["svg_path"]}')
            with open(g['svg_path']) as src_f:
                svg_text = src_f.read()
        else:
            raise SystemExit(f'make_icon: group "{g["name"]}" missing svg or svg_path')
        _validate_svg(svg_text, g['name'])
        with open(svg_dst, 'w') as dst_f:
            dst_f.write(svg_text)

        fill_specs = [{'value': _make_fill_val(g.get('fill', ['#FFFFFFFF', '#FFFFFFE0']))}]
        if g.get('fill_dark'):
            fill_specs.append({'appearance': 'dark', 'value': _make_fill_val(g['fill_dark'])})
        default_tinted = default_tinted_ladder[min(idx, len(default_tinted_ladder) - 1)]
        tinted_alpha = float(g.get('tinted_alpha', default_tinted))
        fill_specs.append({'appearance': 'tinted', 'value': {'solid': f'gray:1.000,{tinted_alpha:.3f}'}})

        use_glass = g.get('glass', True)
        grp = {
            'name': g['name'],
            'layers': [{
                'image-name': svg_name,
                'name': g['name'].lower(),
                'glass': use_glass,
                'fill-specializations': fill_specs,
            }],
            'shadow-specializations': [
                {'value': {'kind': 'neutral', 'opacity': float(g.get('shadow', 0.45))}},
                {'appearance': 'dark', 'value': {'kind': 'layer-color', 'opacity': float(g.get('shadow_dark', 0.32))}},
            ],
            'position': {'scale': float(g.get('scale', 1.0)), 'translation-in-points': g.get('offset', [0, 0])},
        }
        if use_glass:
            t_specs = [{'value': {'enabled': True, 'value': float(g.get('translucency', 0.38))}}]
            if 'translucency_dark' in g:
                t_specs.append({'appearance': 'dark', 'value': {'enabled': True, 'value': float(g['translucency_dark'])}})
            grp['translucency-specializations'] = t_specs
            grp['specular'] = bool(g.get('specular', True))
            grp['refractivity'] = True
            grp['refractivity-strength'] = float(g.get('refractivity', 0.58))
            grp['refractivity-depth'] = float(g.get('depth', 0.30))
            if g.get('blur', 0) > 0:
                grp['blur-material'] = float(g['blur'])
        groups.append(grp)

    bg_val = _make_fill_val(spec['bg'])
    bg_dark_val = _make_fill_val(spec.get('bg_dark', 'system-dark'))
    doc = {
        'fill-specializations': [
            {'value': bg_val},
            {'appearance': 'dark', 'value': bg_dark_val},
        ],
        'groups': groups,
        'supported-platforms': {'circles': ['watchOS'], 'squares': 'shared'},
    }
    with open(os.path.join(out_bundle, 'icon.json'), 'w') as f:
        json.dump(doc, f, indent=2)
        f.write('\n')
    print(f'make_icon: authored multi-layer {out_bundle} ({len(groups)} group(s))')


def make_icon(out_bundle, symbol, bg_stops, weight='semibold', symbol_size=540):
    """Quick single-symbol Liquid Glass .icon directly on the tile (NO generic circle/square backplate)."""
    ensure_compiled(AB, ['sym2svg'])
    stops = [s.strip() for s in bg_stops.split(',') if s.strip()]
    if len(stops) == 1:
        stops = [stops[0], stops[0]]
    assets_dir = os.path.join(out_bundle, 'Assets')
    os.makedirs(assets_dir, exist_ok=True)
    sym_svg = os.path.join(assets_dir, '01-glyph.svg')
    subprocess.run([os.path.join(AB, 'bin', 'sym2svg'), sym_svg, symbol, str(symbol_size), weight], check=True)
    svg_txt = open(sym_svg).read()
    build_custom_icon(out_bundle, {
        'bg': stops,
        'bg_dark': 'system-dark',
        'groups': [{
            'name': 'HeroGlyph',
            'svg': svg_txt,
            'fill': ['#FFFFFFFF', '#FFFFFFE0'],
            'fill_dark': stops,
            'glass': True,
            'translucency': 0.38,
            'refractivity': 0.58,
            'depth': 0.30,
            'shadow': 0.45,
            'specular': True,
        }],
    })


def main():
    ap = argparse.ArgumentParser(description='Build and render SOTA Apple Icon Composer (.icon) Liquid Glass icons via ictool')
    sub = ap.add_subparsers(dest='cmd', required=True)

    p_ren = sub.add_parser('render', help='Render an existing .icon bundle via ictool --design-generation 27')
    p_ren.add_argument('bundle')
    p_ren.add_argument('out')
    p_ren.add_argument('--width', type=int, default=512)
    p_ren.add_argument('--rendition', default='Default', choices=list(RENDITIONS) + ['TintedLight', 'TintedDark'])
    p_ren.add_argument('--platform', default='macOS')
    p_ren.add_argument('--pad', type=int, default=8)

    p_cu = sub.add_parser('custom', help='Build a bespoke multi-layer sculpted Liquid Glass .icon bundle from a JSON spec')
    p_cu.add_argument('spec', help='Path to multi-layer icon spec JSON')
    p_cu.add_argument('--out', required=True, help='Output .icon bundle path')
    p_cu.add_argument('--render', default='', help='Optional single output PNG path rendered via ictool')
    p_cu.add_argument('--all-renditions', default='', help='Optional folder to export Default, Dark, ClearLight, ClearDark PNGs')
    p_cu.add_argument('--width', type=int, default=512)
    p_cu.add_argument('--rendition', default='Default', choices=list(RENDITIONS) + ['TintedLight', 'TintedDark'])
    p_cu.add_argument('--pad', type=int, default=8)

    p_mk = sub.add_parser('make', help='Quick direct SF Symbol Liquid Glass .icon (no generic backplate)')
    p_mk.add_argument('--symbol', required=True, help='SF Symbol name (e.g. waveform)')
    p_mk.add_argument('--bg', required=True, help='Top,bottom hex stops (e.g. "#60A5FA,#1D4ED8")')
    p_mk.add_argument('--out', required=True, help='Output .icon bundle path')
    p_mk.add_argument('--render', default='', help='Optional single output PNG path rendered via ictool')
    p_mk.add_argument('--all-renditions', default='', help='Optional folder to export Default, Dark, ClearLight, ClearDark PNGs')
    p_mk.add_argument('--width', type=int, default=512)
    p_mk.add_argument('--rendition', default='Default', choices=list(RENDITIONS) + ['TintedLight', 'TintedDark'])
    p_mk.add_argument('--weight', default='semibold')
    p_mk.add_argument('--symbol-size', type=int, default=540)
    p_mk.add_argument('--pad', type=int, default=8)

    a = ap.parse_args()
    if a.cmd == 'render':
        render_icon(a.bundle, a.out, width=a.width, rendition=a.rendition, platform=a.platform, pad=a.pad)
    elif a.cmd == 'custom':
        spec = json.load(open(a.spec))
        build_custom_icon(a.out, spec)
        if a.render:
            render_icon(a.out, a.render, width=a.width, rendition=a.rendition, pad=a.pad)
        if a.all_renditions:
            stem = os.path.splitext(os.path.basename(a.out.rstrip('/')))[0]
            os.makedirs(a.all_renditions, exist_ok=True)
            for rend in RENDITIONS:
                render_icon(a.out, os.path.join(a.all_renditions, f'{stem}-{rend}.png'), width=a.width, rendition=rend, pad=a.pad)
    else:
        make_icon(a.out, a.symbol, a.bg, weight=a.weight, symbol_size=a.symbol_size)
        if a.render:
            render_icon(a.out, a.render, width=a.width, rendition=a.rendition, pad=a.pad)
        if a.all_renditions:
            stem = os.path.splitext(os.path.basename(a.out.rstrip('/')))[0]
            os.makedirs(a.all_renditions, exist_ok=True)
            for rend in RENDITIONS:
                render_icon(a.out, os.path.join(a.all_renditions, f'{stem}-{rend}.png'), width=a.width, rendition=rend, pad=a.pad)


if __name__ == '__main__':
    main()
