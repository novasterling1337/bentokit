#!/usr/bin/env python3
"""Tile kinds: turn a content entry (id, label, kind, sources) and a template slot into a layout.json tile.

Every placement is computed from the slot's rect, uniform and never above 1:1 (bin/compose refuses upscaling).
Reads brand.json (when passed to build_layout) for accent gradients, surface/ink colors, and named wallpapers.

Kinds:
  hero            hero render (tools/hero.sh output) as the tile background, no label
  icon            one icon, Apple's icon tile proportions (296 px in a 538x496 tile)
  icon-row        a row of icons or glyphs (~115 px tall, pitch ~155); splits cleanly across carousel seams
  icon-beside     icon on one side, label centred in the other half
  icon-grid       2x2 or 3x2 crisp Apple icon grid inside square/wide tiles
  render-float    one real UI render floating whole above the label (55 to 80 % of the tile)
  render-peek     one render bleeding off an edge (peek "top" default, or "bottom", "left", "right"); label opposite
  render-stack    2 to 3 real UI renders layered in an overlapping depth cascade (back-to-front)
  render-pair     2 real UI/device visuals side-by-side or staggered (optional peek "bottom", seam-aware)
  render-beside   1 real UI render anchored on left/right (optional peek_edge), label centered in opposite half
  wall-float      a wallpaper or procedural backdrop with one element floating on it, white label
  full-bleed      a captured full-bleed photo/screen covering the tile (cover crop <= 1:1), white label
  card-sequence   cards in a row at one height; splits cleanly between cards on a carousel seam bridge
  staggered-pills tall/portrait tile alternating edge-peeking pills (Row 1 right, Row 2 left, Row 3 right)
  pill-wall       2 rows of staggered real UI pills bleeding cleanly off left and right edges above label
  spotlight-crop  bold native-resolution focal detail view (<= 1:1) peeking cleanly with label breathing room
  version-lockup  the app icon beside (or stacked above, if wide) a two-line headline (brand gradient + version)"""
import hashlib
import math
import os
import re
import subprocess
import sys

from PIL import Image

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
from brand_config import ensure_compiled  # noqa: E402
from palette_math import is_light_hex, parse_color, relative_luminance  # noqa: E402

AB = os.path.normpath(os.path.join(HERE, '..'))
INK, WHITE = '#1D1D1F', '#FFFFFF'
DEFAULT_GRADIENT = ['#1D4ED8', '#3B82F6', '#06B6D4']
COLOUR_KINDS = ('wall-float', 'full-bleed', 'hero')
PROCEDURAL_BG_KEYS = (
    'rings', 'ripples', 'sonic_arcs', 'pulse_rings', 'dot_matrix', 'radial_ticks', 'caustic_bands',
    'studio_spotlight', 'conic_prism', 'contour_waves', 'grid_perspective', 'glass_ribbons',
    'radial_glow', 'halftone_bloom', 'chromatic_mist', 'specular_arc',
)
DARK_DEFAULT_OVERLAYS = ('studio_spotlight', 'pulse_rings', 'radial_glow', 'specular_arc')
KIND_FALLBACKS = {
    'icon-grid': ('icon', 'icon-row', 'render-float'),
    'render-stack': ('render-float', 'wall-float', 'card-sequence', 'render-peek'),
    'render-pair': ('card-sequence', 'render-float', 'wall-float', 'icon-row'),
    'render-beside': ('icon-beside', 'icon-row', 'render-float', 'wall-float'),
    'pill-wall': ('icon-row', 'card-sequence', 'render-float', 'wall-float'),
    'spotlight-crop': ('render-peek', 'render-float', 'full-bleed', 'wall-float'),
    'staggered-pills': ('render-peek', 'render-float', 'wall-float'),
}
_BRAND_ALPHA_RE = re.compile(r'^\$brand\.([a-z_]+)([0-9A-Fa-f]{2})$')
notes = []


def note(msg):
    notes.append(msg)


def _hex_lum(h):
    """Return WCAG relative luminance for hex/CSS color strings."""
    norm = parse_color(h) if isinstance(h, str) else None
    if not norm:
        return 1.0
    return relative_luminance(norm)


def resolve_brand_tokens(obj, brand):
    """Recursively interpolate $brand.* symbolic tokens inside tile bg dicts/lists/strings."""
    if obj is None:
        return None
    colors = (brand or {}).get('colors') or {}
    grad = list(colors.get('accent_gradient') or DEFAULT_GRADIENT)
    mapping = {
        '$brand.primary': colors.get('primary', '#2563EB'),
        '$brand.secondary': colors.get('secondary', '#06B6D4'),
        '$brand.surface_light': colors.get('surface_light', WHITE),
        '$brand.surface_dark': colors.get('surface_dark', '#111218'),
        '$brand.field': colors.get('field', '#E9E9E9'),
        '$brand.ink_light': colors.get('ink_light', INK),
        '$brand.ink_dark': colors.get('ink_dark', WHITE),
        '$brand.accent_gradient': grad,
    }
    for idx, gcol in enumerate(grad):
        mapping[f'$brand.accent_gradient.{idx}'] = gcol

    def _walk(val):
        if isinstance(val, str):
            if val in mapping:
                res = mapping[val]
                return list(res) if isinstance(res, list) else res
            m = _BRAND_ALPHA_RE.match(val)
            if m:
                base_key = f'$brand.{m.group(1)}'
                if base_key in mapping and isinstance(mapping[base_key], str):
                    return mapping[base_key] + m.group(2).upper()
            return val
        if isinstance(val, list):
            return [_walk(item) for item in val]
        if isinstance(val, dict):
            return {k: _walk(v) for k, v in val.items()}
        return val

    return _walk(obj)


def _bg_is_light(bg, kind):
    """Return True when the tile background is light (WCAG luminance >= 0.55) and needs dark ink."""
    if kind in COLOUR_KINDS:
        return False
    if bg is None:
        return True
    if isinstance(bg, str):
        return is_light_hex(bg, 0.55)
    if isinstance(bg, dict):
        # Step 1 bases take precedence over Step 2 procedural overlay defaults
        if bg.get('backdrop') or bg.get('backdrop_meta') or bg.get('wallpaper') or bg.get('image') or bg.get('palette'):
            return False
        if 'linear' in bg and isinstance(bg['linear'], dict):
            stops = [c if isinstance(c, str) else c.get('color', '#808080') for c in bg['linear'].get('stops', [])]
            if stops:
                avg_l = sum(_hex_lum(c) for c in stops) / len(stops)
                return avg_l >= 0.55
        if 'mesh' in bg and isinstance(bg['mesh'], dict):
            cols = [c for c in bg['mesh'].get('colors', []) if isinstance(c, str)]
            if cols:
                avg_l = sum(_hex_lum(c) for c in cols) / len(cols)
                return avg_l >= 0.55
        if 'gradient' in bg and isinstance(bg['gradient'], list) and bg['gradient']:
            avg_l = sum(_hex_lum(c) for c in bg['gradient'] if isinstance(c, str)) / max(1, len(bg['gradient']))
            return avg_l >= 0.55
        if isinstance(bg.get('solid') or bg.get('color'), str):
            return is_light_hex(bg.get('solid') or bg.get('color'), 0.55)
        # Step 2 procedural overlay defaults when no explicit Step 1 base is set
        pk = next((k for k in PROCEDURAL_BG_KEYS if k in bg), None)
        if pk is not None:
            cfg = bg[pk] if isinstance(bg[pk], dict) else {}
            default_hex = '#0C0E14' if pk in DARK_DEFAULT_OVERLAYS else '#FFFFFF'
            raw_base = cfg.get('base')
            base_col = (parse_color(raw_base) if isinstance(raw_base, str) else None) or default_hex
            return is_light_hex(base_col, 0.55)
        return False
    return True


def src(entry, base):
    d = {'image': entry} if isinstance(entry, str) else dict(entry)
    p = os.path.expanduser(d['image'])
    d['image'] = p if os.path.isabs(p) else os.path.normpath(os.path.join(base, p))
    if os.path.exists(d['image']):
        with Image.open(d['image']) as im:
            iw, ih = im.size
    else:
        note(f'missing source {d["image"]}')
        iw, ih = 1000, 1000
    d.setdefault('crop', [0, 0, iw, ih])
    return d


def layer(s, k, x, y, shadow=None):
    k = min(1.0, k)
    out = {kk: v for kk, v in s.items() if kk not in ('focus',)}
    out.update(scale=round(k, 5), at=[round(x, 2), round(y, 2)])
    if shadow:
        out['shadow'] = shadow
    return out


def size(s):
    return s['crop'][2], s['crop'][3]


def fit_k(s, max_w, max_h, tid, floor=None, hard_w=None, hard_h=None):
    w, h = size(s)
    want = min(max_w / w, max_h / h)
    if want > 1:
        note(f'{tid}: {os.path.basename(s["image"])} is smaller than its slot wants ({want:.2f}x); kept at 1:1')
    k = min(1.0, want)
    pt, rs = s.get('min_text_pt'), s.get('render_scale')
    if floor and pt and rs and pt * rs * k < floor:
        need = math.ceil(floor / (pt * rs) * 1e5) / 1e5
        if need <= 1 and w * need <= (hard_w or max_w) and h * need <= (hard_h or max_h):
            note(f'{tid}: grew {os.path.basename(s["image"])} from {k:.3f} to {need:.3f} to keep {pt} pt text at {floor:.0f} px')
            k = need
        else:
            note(f'{tid}: {os.path.basename(s["image"])} cannot reach the {floor:.0f} px text floor here ({pt * rs * k:.1f} px): '
                 'crop tighter, peek, or use a bigger slot')
    return k


def label(text, pos='bottom', color=INK, box=None, **kw):
    d = {'text': text, 'pos': pos, 'color': color}
    if box:
        d['box'] = box
    d.update(kw)
    return d


def _cover_crop(img_path, rect, focus=(0.5, 0.5), tid='tile'):
    _, _, w, h = rect
    with Image.open(img_path) as im:
        iw, ih = im.size
    k = max(w / iw, h / ih)
    if k > 1.0005:
        note(f'{tid}: {os.path.basename(img_path)} ({iw}x{ih}) is smaller than {w}x{h}: would upscale')
    cw, ch = w / k, h / k
    cx0 = max(0.0, min(iw - cw, iw * focus[0] - cw / 2))
    cy0 = max(0.0, min(ih - ch, ih * focus[1] - ch / 2))
    return [round(cx0, 2), round(cy0, 2), round(cw, 2), round(ch, 2)]


def wall_bg(entry, rect, work, tid, base, brand=None):
    """Resolve bg (with $brand.* token interpolation):
    - {"backdrop": {...}} -> renders brand-adaptive backdrop via bin/backdrop with hashed cache filename
    - {"wallpaper": "key"} -> looks up brand.json assets.accent_wallpapers[key] (or relative/abs path)
    - {"image": path} -> computes exact cover crop if crop not provided
    - {"palette": name} -> renders once with bin/backdrop at tile size
    - {"rings": {...}} / {"studio_spotlight": {...}} / {"linear": {...}} / "#hex" -> passed straight through to bin/compose"""
    bg = resolve_brand_tokens(entry.get('bg'), brand)
    if isinstance(bg, dict) and 'backdrop' in bg:
        bd_raw = bg['backdrop']
        bd = {'style': bd_raw} if isinstance(bd_raw, str) else dict(bd_raw or {})
        bdef = (brand or {}).get('backdrop_defaults') or {}
        bcol = (brand or {}).get('colors') or {}
        style = str(bd.get('style') or bdef.get('style') or 'aurora')
        mood = str(bd.get('mood') or bdef.get('mood') or 'vivid')
        seed = bd.get('seed', 1)
        colors_spec = bd.get('colors')
        if bd.get('palette') and colors_spec != 'brand' and not bd.get('primary'):
            primary = str(bd['palette'])
            secondary = str(bd.get('secondary') or '')
            cmd_args = [str(bd['palette']), f'style={style}', f'mood={mood}', f'seed={seed}']
        else:
            if isinstance(colors_spec, list) and len(colors_spec) >= 2:
                primary = str(colors_spec[0])
                secondary = str(colors_spec[1])
            else:
                primary = str(bd.get('primary') or bcol.get('primary', '#2563EB'))
                secondary = str(bd.get('secondary') or bcol.get('secondary', '#06B6D4'))
            cmd_args = ['brand', f'style={style}', f'primary={primary}', f'secondary={secondary}', f'mood={mood}', f'seed={seed}']
        skip_keys = {'style', 'primary', 'secondary', 'mood', 'seed', 'colors', 'palette', 'scrim'}
        for k in sorted(bd.keys()):
            if k in skip_keys:
                continue
            v = bd[k]
            if isinstance(v, (int, float, str)) and not isinstance(v, bool):
                cmd_args.append(f'{k}={v}')
        sig = f'{rect[2]}x{rect[3]}|' + '|'.join(cmd_args)
        h8 = hashlib.sha256(sig.encode('utf-8')).hexdigest()[:8]
        ensure_compiled(AB, ['backdrop'])
        os.makedirs(work, exist_ok=True)
        out = os.path.join(work, f'bg-{tid}-{h8}.png')
        if not os.path.exists(out):
            subprocess.run([os.path.join(AB, 'bin', 'backdrop'), out, str(rect[2]), str(rect[3])] + cmd_args, check=True)
        res = {
            'image': out,
            'crop': [0, 0, rect[2], rect[3]],
            'backdrop_meta': {
                'style': style,
                'mood': mood,
                'primary': primary,
                'secondary': secondary,
                'seed': seed,
            },
        }
        scrim = bg.get('scrim') or bd.get('scrim')
        if scrim:
            res['scrim'] = scrim
        return res
    if isinstance(bg, dict) and bg.get('wallpaper'):
        wp = bg['wallpaper']
        acc = ((brand or {}).get('assets') or {}).get('accent_wallpapers') or {}
        if wp in acc:
            img_path = acc[wp]
        else:
            p = os.path.expanduser(wp)
            img_path = p if os.path.isabs(p) else os.path.normpath(os.path.join(base, p))
        focus = bg.get('focus', entry.get('focus', (0.5, 0.5)))
        out = {'image': img_path, 'crop': bg.get('crop') or _cover_crop(img_path, rect, focus, tid)}
        if bg.get('scrim'):
            out['scrim'] = bg['scrim']
        return out
    if isinstance(bg, dict) and bg.get('image'):
        p = os.path.expanduser(bg['image'])
        img_path = p if os.path.isabs(p) else os.path.normpath(os.path.join(base, p))
        out = dict(bg)
        out['image'] = img_path
        if not out.get('crop') and os.path.exists(img_path):
            focus = bg.get('focus', entry.get('focus', (0.5, 0.5)))
            out['crop'] = _cover_crop(img_path, rect, focus, tid)
        return out
    if isinstance(bg, dict) and bg.get('palette'):
        ensure_compiled(AB, ['backdrop'])
        os.makedirs(work, exist_ok=True)
        sig = f'{rect[2]}x{rect[3]}|{bg["palette"]}'
        h8 = hashlib.sha256(sig.encode('utf-8')).hexdigest()[:8]
        out = os.path.join(work, f'bg-{tid}-{h8}.png')
        if not os.path.exists(out):
            subprocess.run([os.path.join(AB, 'bin', 'backdrop'), out, str(rect[2]), str(rect[3]), bg['palette']], check=True)
        res = {'image': out, 'crop': [0, 0, rect[2], rect[3]]}
        if bg.get('scrim'):
            res['scrim'] = bg['scrim']
        return res
    return bg


def _default_bg(e, slot, work, tid, base, brand, bg_resolved, surface_light):
    if isinstance(bg_resolved, dict):
        return wall_bg(e, slot['rect'], work, tid, base, brand)
    return bg_resolved or surface_light


def build_tile(slot, e, ctx, base, work, brand=None):
    x, y, w, h = slot['rect']
    s = ctx['s']
    tid = e.get('id', slot['id'])
    kind = e.get('kind', slot['kinds'][0])
    srcs = [src(v, base) for v in e.get('sources', [])]
    band = ctx['band']
    lbox = slot.get('label_box')
    colors = (brand or {}).get('colors', {})
    surface_light = colors.get('surface_light', WHITE)
    ink_light = colors.get('ink_light', INK)
    ink_dark = colors.get('ink_dark', WHITE)
    brand_grad = colors.get('accent_gradient', DEFAULT_GRADIENT)

    t = {'id': tid, 'rect': slot['rect'], 'slot': slot['id']}
    if slot.get('seam_bridge'):
        t['seam_bridge'] = True

    bg_resolved = resolve_brand_tokens(e.get('bg'), brand)
    on_colour = not _bg_is_light(bg_resolved, kind)
    ink = e.get('label_color') or (ink_dark if on_colour else ink_light)
    pos = e.get('label_pos', 'bottom')
    # Clean Apple depth: subtle grounding shadow on coloured/wallpaper tiles, zero muddy halo on white tiles unless explicitly opted in
    if e.get('shadow') is False:
        sh = None
    elif isinstance(e.get('shadow'), dict):
        sh = resolve_brand_tokens(e['shadow'], brand)
    elif e.get('shadow') is True or on_colour:
        sh = {'y': round(14 * s), 'blur': round(32 * s), 'alpha': 0.22 if on_colour else 0.12}
    else:
        sh = None

    if kind == 'hero':
        hs = srcs[0] if srcs else None
        t.update(kind='hero', bg={'image': hs['image'] if hs else 'hero.png', 'crop': [0, 0, w, h]})
        return t

    box_w = lbox[2] if lbox else w - 2 * 36 * ctx['W'] / 3840
    two_lines = bool(e.get('label')) and label_width(e['label'], ctx['label_px']) > box_w

    if kind == 'icon':
        gap = ctx['label_inset'] + ctx['cap'] + 59 * s + (ctx['label_px'] * 1.08 if two_lines else 0)
        sz = min(0.593 * h, 0.55 * w, h - gap - 36 * s, 296 * s * 1.6)
        k = fit_k(srcs[0], sz, sz, tid)
        iw, ih = size(srcs[0])
        top = (h - gap - ih * k) if pos == 'bottom' else gap
        t['bg'] = _default_bg(e, slot, work, tid, base, brand, bg_resolved, surface_light)
        t['layers'] = [layer(srcs[0], k, (w - iw * k) / 2, top)]
    elif kind == 'icon-row':
        n = len(srcs)
        if n == 1:
            # Pre-rendered glyph strip (e.g. bin/glyph --row) placed as a single centered layer
            k = fit_k(srcs[0], w * 0.86, (h - band - 36 * s) * 0.88, tid)
            iw, ih = size(srcs[0])
            cy = (24 * s + (h - band)) / 2 if pos == 'bottom' else (band + h - 24 * s) / 2
            t['layers'] = [layer(srcs[0], k, (w - iw * k) / 2, cy - ih * k / 2)]
        else:
            gh = min(115 * s * max(1, h / (323 * s)) ** 0.5, (h - band - 50 * s) * 0.82)
            pitch = gh * 155 / 115
            parts = _parts(slot, w)
            t['layers'] = []
            if len(parts) == 1:
                groups = [(parts[0], srcs)]
            else:
                tot = sum(b - a for a, b in parts)
                nl = max(1, min(n - 1, round(n * (parts[0][1] - parts[0][0]) / tot)))
                groups = [(parts[0], srcs[:nl]), (parts[1], srcs[nl:])]
            for (a, b), grp in groups:
                room = (b - a) - 2 * 40 * s
                pp = min(pitch, room / max(1, len(grp)))
                row_w = pp * (len(grp) - 1) + gh
                x0 = a + (b - a - row_w) / 2
                cy = (24 * s + (h - band)) / 2 if pos == 'bottom' else (band + h - 24 * s) / 2
                for i, sv in enumerate(grp):
                    iw, ih = size(sv)
                    k = fit_k(sv, gh, gh, tid)
                    t['layers'].append(layer(sv, k, x0 + i * pp + (gh - iw * k) / 2, cy - ih * k / 2))
        t['bg'] = _default_bg(e, slot, work, tid, base, brand, bg_resolved, surface_light)
    elif kind == 'icon-grid':
        # 2x2 or 3x2 crisp Apple icon grid optically centered above or below the label
        n = len(srcs)
        cols = int(e.get('cols') or (2 if n <= 4 else 3))
        rows = max(1, math.ceil(n / cols))
        icon_gap = float(e.get('icon_gap', 28)) * s
        pad_x = max(36 * s, w * 0.08)
        avail_w = max(40 * s, w - 2 * pad_x)
        y_min = 32 * s if pos == 'bottom' else band + 20 * s
        y_max = (h - band - 20 * s) if pos == 'bottom' else (h - 32 * s)
        avail_h = max(40 * s, y_max - y_min)
        cell = min(
            (avail_w - icon_gap * max(cols - 1, 0)) / max(cols, 1),
            (avail_h - icon_gap * max(rows - 1, 0)) / max(rows, 1),
            220 * s,
        )
        grid_h = rows * cell + icon_gap * max(rows - 1, 0)
        gy0 = y_min + (avail_h - grid_h) / 2
        t['layers'] = []
        for r in range(rows):
            row_srcs = srcs[r * cols:(r + 1) * cols]
            rc = len(row_srcs)
            row_w = rc * cell + icon_gap * max(rc - 1, 0)
            gx0 = (w - row_w) / 2
            for c_idx, sv in enumerate(row_srcs):
                k = fit_k(sv, cell, cell, tid)
                iw, ih = size(sv)
                cx = gx0 + c_idx * (cell + icon_gap) + (cell - iw * k) / 2
                cy = gy0 + r * (cell + icon_gap) + (cell - ih * k) / 2
                t['layers'].append(layer(sv, k, cx, cy, sh if e.get('shadow') is True or isinstance(e.get('shadow'), dict) else None))
        t['bg'] = _default_bg(e, slot, work, tid, base, brand, bg_resolved, surface_light)
    elif kind == 'icon-beside':
        sz = min(0.62 * h, 0.4 * w)
        k = fit_k(srcs[0], sz, sz, tid)
        iw, ih = size(srcs[0])
        side = e.get('icon_side', 'right')
        half = w / 2
        ix = half + (half - iw * k) / 2 if side == 'right' else (half - iw * k) / 2
        t['bg'] = _default_bg(e, slot, work, tid, base, brand, bg_resolved, surface_light)
        t['layers'] = [layer(srcs[0], k, ix, (h - ih * k) / 2)]
        lb = [40 * s, 0, half - 40 * s, h] if side == 'right' else [half, 0, half - 40 * s, h]
        t['label'] = label(e['label'], 'center', ink, lb, wrap='balance')
        return _finish(t, e, kind)
    elif kind in ('render-float', 'wall-float'):
        a, b = _keep_part(slot, w) if (lbox and kind == 'wall-float') else (0.0, float(w))
        k = fit_k(srcs[0], (b - a) * 0.84, (h - band - 40 * s) * 0.92, tid, ctx['floor'], (b - a) * 0.96, h - band - 8 * s)
        iw, ih = size(srcs[0])
        ex = (a + (b - a - iw * k) / 2) if (lbox and kind == 'wall-float') else ((w - iw * k) / 2)
        top = (h - band - ih * k) / 2 + 12 * s if pos == 'bottom' else band + (h - band - ih * k) / 2 - 12 * s
        if kind == 'wall-float':
            t['bg'] = wall_bg(e, slot['rect'], work, tid, base, brand) or wall_bg({'bg': {'palette': 'aurora'}}, slot['rect'], work, tid, base, brand)
        else:
            t['bg'] = _default_bg(e, slot, work, tid, base, brand, bg_resolved, surface_light)
        t['layers'] = [layer(srcs[0], k, ex, top, sh)]
    elif kind == 'render-stack':
        # 2 to 3 real UI renders layered in an overlapping depth cascade (back-to-front draw order, srcs[0] frontmost)
        n = len(srcs)
        stack_dir = e.get('stack_dir', 'up-right')
        step = float(e.get('stack_scale_step', 0.07))
        def_dx = 46.0 if stack_dir in ('up-right', 'down-right') else 0.0
        def_dy = -34.0 if stack_dir == 'up-right' else (34.0 if stack_dir == 'down-right' else -44.0)
        dx = float(e.get('stack_dx', def_dx)) * s
        dy = float(e.get('stack_dy', def_dy)) * s
        pad_x = max(36 * s, w * 0.07)
        y_min = 28 * s if pos == 'bottom' else band + 18 * s
        y_max = (h - band - 18 * s) if pos == 'bottom' else (h - 28 * s)
        avail_w = max(60 * s, w - 2 * pad_x)
        avail_h = max(60 * s, y_max - y_min)
        span_x = abs(dx) * max(n - 1, 0)
        span_y = abs(dy) * max(n - 1, 0)
        card_max_w = max(60 * s, avail_w - span_x)
        card_max_h = max(60 * s, avail_h - span_y)
        base_k = min(fit_k(sv, card_max_w, card_max_h, tid, ctx['floor'], avail_w, avail_h) for sv in srcs)
        # Compute bounding box of the stacked cascade relative to front card center (0, 0)
        placed = []
        min_x, min_y, max_x, max_y = 1e9, 1e9, -1e9, -1e9
        for depth, sv in enumerate(srcs):
            kd = min(1.0, base_k * max(0.55, 1.0 - depth * step))
            iw, ih = size(sv)
            cw, ch = iw * kd, ih * kd
            cx = depth * dx
            cy = depth * dy
            rx0, ry0 = cx - cw / 2, cy - ch / 2
            min_x = min(min_x, rx0)
            min_y = min(min_y, ry0)
            max_x = max(max_x, rx0 + cw)
            max_y = max(max_y, ry0 + ch)
            placed.append((depth, sv, kd, rx0, ry0))
        grp_w = max_x - min_x
        grp_h = max_y - min_y
        off_x = (w - grp_w) / 2 - min_x
        off_y = y_min + (avail_h - grp_h) / 2 - min_y
        if e.get('shadow') is False:
            stack_sh = None
        elif isinstance(e.get('shadow'), dict):
            stack_sh = sh
        else:
            stack_sh = {'y': round(12 * s), 'blur': round(28 * s), 'alpha': 0.24 if on_colour else 0.16}
        t['layers'] = []
        # Emit back-to-front so srcs[0] renders cleanly on top
        for depth, sv, kd, rx0, ry0 in reversed(placed):
            t['layers'].append(layer(sv, kd, rx0 + off_x, ry0 + off_y, stack_sh))
        t['bg'] = _default_bg(e, slot, work, tid, base, brand, bg_resolved, surface_light)
    elif kind == 'render-pair':
        # 2 real UI/device visuals side-by-side or staggered; optional peek "bottom"/"top"; carousel seam-aware
        pair = srcs[:2]
        pair_layout = e.get('pair_layout', 'side-by-side')
        gap = float(e.get('pair_gap', 28)) * s
        peek = e.get('peek')
        if peek == 'bottom':
            pos = e.get('label_pos', 'top')
        elif peek == 'top':
            pos = e.get('label_pos', 'bottom')
        parts = _parts(slot, w)
        is_bridge = bool(slot.get('seam_bridge')) and len(parts) >= 2 and len(pair) == 2
        y_min = 28 * s if pos == 'bottom' else band + 18 * s
        y_max = (h - band - 18 * s) if pos == 'bottom' else (h - 28 * s)
        avail_h = max(60 * s, y_max - y_min)
        stagger = min(22 * s, avail_h * 0.08) if pair_layout == 'staggered' else 0.0
        t['layers'] = []
        if is_bridge:
            for idx, (sv, (pa, pb)) in enumerate(zip(pair, (parts[0], parts[-1]))):
                room_w = max(40 * s, (pb - pa) - 36 * s)
                max_vh = (avail_h * 1.18) if peek in ('bottom', 'top') else (avail_h - 2 * stagger)
                k = fit_k(sv, room_w, max_vh, tid, ctx['floor'], room_w * 1.05, max_vh * 1.08)
                iw, ih = size(sv)
                px = pa + (pb - pa - iw * k) / 2
                if peek == 'bottom':
                    cut = float(e.get('peek_cut', 40)) * s
                    py = max(band + 16 * s, h - ih * k + cut + (-stagger if idx == 0 else stagger))
                elif peek == 'top':
                    cut = float(e.get('peek_cut', 40)) * s
                    py = min(h - band - 16 * s - ih * k, -cut + (-stagger if idx == 0 else stagger))
                else:
                    py = y_min + (avail_h - ih * k) / 2 + (-stagger if idx == 0 else stagger)
                t['layers'].append(layer(sv, k, px, py, sh))
        else:
            n = max(1, len(pair))
            room_w = w * 0.88
            slot_w = (room_w - gap * (n - 1)) / n
            max_vh = (avail_h * 1.22) if peek in ('bottom', 'top') else (avail_h - 2 * stagger)
            ks = [fit_k(sv, slot_w, max_vh, tid, ctx['floor'], slot_w * 1.06, max_vh * 1.10) for sv in pair]
            if e.get('uniform_scale', True) and len(ks) == 2:
                k_uni = min(ks)
                ks = [k_uni, k_uni]
            widths = [size(sv)[0] * k for sv, k in zip(pair, ks)]
            tot_w = sum(widths) + gap * max(len(pair) - 1, 0)
            xx = (w - tot_w) / 2
            for idx, (sv, k, vw) in enumerate(zip(pair, ks, widths)):
                vh = size(sv)[1] * k
                dy_s = (-stagger if idx == 0 else stagger) if len(pair) == 2 else 0.0
                if peek == 'bottom':
                    cut = float(e.get('peek_cut', 44)) * s
                    py = max(band + 16 * s, h - vh + cut + dy_s)
                elif peek == 'top':
                    cut = float(e.get('peek_cut', 44)) * s
                    py = min(h - band - 16 * s - vh, -cut + dy_s)
                else:
                    py = y_min + (avail_h - vh) / 2 + dy_s
                t['layers'].append(layer(sv, k, xx, py, sh))
                xx += vw + gap
        t['bg'] = _default_bg(e, slot, work, tid, base, brand, bg_resolved, surface_light)
    elif kind == 'render-beside':
        # 1 real UI render anchored on right (default) or left; optional peek_edge; label centered in opposite half
        side = e.get('visual_side', 'right')
        peek_edge = bool(e.get('peek_edge', False))
        vis_frac = max(0.42, min(0.64, float(e.get('visual_frac', 0.54))))
        vis_w = w * vis_frac
        lab_w = w - vis_w
        if peek_edge:
            bleed_frac = float(e.get('peek_bleed', 0.10))
            max_vw = vis_w / max(0.5, 1.0 - bleed_frac)
            k = fit_k(srcs[0], max_vw, h * 0.86, tid, ctx['floor'], max_vw * 1.15, h * 0.94)
            iw, ih = size(srcs[0])
            vw, vh = iw * k, ih * k
            vx = (w - vw + vw * bleed_frac) if side == 'right' else (-vw * bleed_frac)
        else:
            k = fit_k(srcs[0], vis_w - 40 * s, h * 0.84, tid, ctx['floor'], vis_w - 16 * s, h * 0.92)
            iw, ih = size(srcs[0])
            vw, vh = iw * k, ih * k
            vx = (lab_w + (vis_w - vw) / 2) if side == 'right' else ((vis_w - vw) / 2)
        vy = (h - vh) / 2
        t['bg'] = _default_bg(e, slot, work, tid, base, brand, bg_resolved, surface_light)
        t['layers'] = [layer(srcs[0], k, vx, vy, sh)]
        lb = [40 * s, 0, lab_w - 48 * s, h] if side == 'right' else [vis_w + 8 * s, 0, lab_w - 48 * s, h]
        t['label'] = label(e['label'], 'center', ink, lb, wrap='balance')
        return _finish(t, e, kind)
    elif kind == 'render-peek':
        peek = e.get('peek', 'top')
        cut = e.get('peek_cut', 0) * s
        inset = e.get('peek_inset', 48) * s
        if peek in ('left', 'right'):
            k = fit_k(srcs[0], 10 ** 6, (h - band - 40 * s) * 0.92, tid, ctx['floor'], 10 ** 6, h - band - 12 * s)
            iw, ih = size(srcs[0])
            x0 = -cut if peek == 'left' else w - iw * k + cut
            y0 = (h - band - ih * k) / 2 + 10 * s if pos == 'bottom' else band + (h - band - ih * k) / 2 - 10 * s
        elif peek in ('bottom-right', 'bottom-left', 'top-right', 'top-left'):
            is_top = peek.startswith('top')
            is_left = peek.endswith('left')
            pos = e.get('label_pos', 'bottom' if is_top else 'top')
            if pos in ('right', 'left'):
                wf = e.get('peek_width_frac', 0.68)
                hf = e.get('peek_height_frac', 1.18)
                k = fit_k(srcs[0], w * wf, h * hf, tid, ctx['floor'], w * max(0.84, wf), h * max(1.35, hf))
                iw, ih = size(srcs[0])
                cut_x = e.get('peek_cut_x', e.get('peek_cut', 0)) * s
                cut_y = e.get('peek_cut_y', e.get('peek_cut', 0)) * s
                if cut_x == 0 and 'peek_cut_x' not in e and 'peek_cut' not in e:
                    cut_x = iw * k * 0.08
                if cut_y == 0 and 'peek_cut_y' not in e and 'peek_cut' not in e:
                    cut_y = ih * k * 0.08
                x0 = -cut_x if is_left else w - iw * k + cut_x
                y0 = -cut_y if is_top else h - ih * k + cut_y
                t['bg'] = _default_bg(e, slot, work, tid, base, brand, bg_resolved, surface_light)
                t['layers'] = [layer(srcs[0], k, x0, y0, sh if (e.get('shadow') is True or isinstance(e.get('shadow'), dict)) else None)]
                if pos == 'right':
                    lx = max(w * 0.56, x0 + iw * k + 24 * s)
                    lb = [lx, 0, max(120 * s, w - lx - 36 * s), h]
                else:
                    rx = min(w * 0.44, x0 - 24 * s)
                    lb = [36 * s, 0, max(120 * s, rx - 36 * s), h]
                wrap_mode = e.get('wrap', 'balance')
                lkw = {'wrap': wrap_mode} if wrap_mode else {}
                t['label'] = label(e['label'], 'center', ink, lb, **lkw)
                return _finish(t, e, kind)
            wf = e.get('peek_width_frac', 0.92)
            hf = e.get('peek_height_frac', 1.18)
            k = fit_k(srcs[0], w * wf, (h - band) * hf, tid, ctx['floor'], w * max(1.08, wf), (h - band) * max(1.35, hf))
            iw, ih = size(srcs[0])
            cut_x = e.get('peek_cut_x', e.get('peek_cut', 0)) * s
            cut_y = e.get('peek_cut_y', e.get('peek_cut', 0)) * s
            if cut_x == 0 and 'peek_cut_x' not in e and 'peek_cut' not in e:
                cut_x = iw * k * 0.08
            if cut_y == 0 and 'peek_cut_y' not in e and 'peek_cut' not in e:
                cut_y = ih * k * 0.08
            x0 = -cut_x if is_left else w - iw * k + cut_x
            y0 = -cut_y if is_top else h - ih * k + cut_y
            _ = inset
        else:
            peek_w = w * e.get('peek_width_frac', 0.84)
            k = fit_k(srcs[0], peek_w, 10 ** 6, tid, ctx['floor'], w * 0.96, 10 ** 6)
            iw, ih = size(srcs[0])
            pos = e.get('label_pos', 'bottom' if peek == 'top' else 'top')
            x0 = (w - iw * k) / 2
            y0 = -cut if peek == 'top' else h - ih * k + cut
            free = (h - band - 20 * s) if peek == 'top' else (band + 20 * s)
            if (peek == 'top' and y0 + ih * k > free) or (peek == 'bottom' and y0 < free):
                note(f'{tid}: peeking render reaches into label band: crop tighter or use a taller slot')
        t['bg'] = _default_bg(e, slot, work, tid, base, brand, bg_resolved, surface_light)
        t['layers'] = [layer(srcs[0], k, x0, y0, sh if (e.get('shadow') is True or isinstance(e.get('shadow'), dict)) else None)]
    elif kind == 'spotlight-crop':
        # Native-resolution focal detail view (<= 1.0 scale) peeking cleanly with label breathing room
        s0 = srcs[0]
        iw, ih = size(s0)
        fx, fy = e.get('focus', [0.5, 0.5])
        peek = e.get('peek', 'bottom')
        is_bottom = peek in ('bottom', 'bottom-right', 'bottom-left')
        is_top = peek in ('top', 'top-right', 'top-left')
        if is_bottom:
            pos = e.get('label_pos', 'top')
        elif is_top:
            pos = e.get('label_pos', 'bottom')
        avail_h = max(80 * s, h - band - 26 * s)
        wf = float(e.get('width_frac', 0.90))
        target_w = w * wf
        target_h = avail_h * (1.06 if (is_bottom or is_top) else 0.90)
        zoom = max(0.5, min(1.0, float(e.get('zoom', 1.0))))
        k = min(1.0, zoom)
        cw = min(float(iw), target_w / k)
        ch = min(float(ih), target_h / k)
        cx0 = s0['crop'][0] + max(0.0, min(iw - cw, iw * fx - cw / 2))
        cy0 = s0['crop'][1] + max(0.0, min(ih - ch, ih * fy - ch / 2))
        sub = dict(s0, crop=[round(cx0, 2), round(cy0, 2), round(cw, 2), round(ch, 2)])
        vw, vh = cw * k, ch * k
        cut = float(e.get('peek_cut', 20)) * s
        if peek == 'bottom':
            x0 = (w - vw) / 2
            y0 = max(band + 16 * s, h - vh + cut)
        elif peek == 'top':
            x0 = (w - vw) / 2
            y0 = min(h - band - 16 * s - vh, -cut)
        elif peek == 'right':
            x0 = w - vw + cut
            y0 = (h - band - vh) / 2 + 10 * s if pos == 'bottom' else band + (h - band - vh) / 2 - 10 * s
        elif peek == 'left':
            x0 = -cut
            y0 = (h - band - vh) / 2 + 10 * s if pos == 'bottom' else band + (h - band - vh) / 2 - 10 * s
        elif peek == 'top-right':
            x0 = w - vw + cut
            y0 = min(h - band - 16 * s - vh, -cut)
        elif peek == 'top-left':
            x0 = -cut
            y0 = min(h - band - 16 * s - vh, -cut)
        elif peek == 'bottom-right':
            x0 = w - vw + cut
            y0 = max(band + 16 * s, h - vh + cut)
        elif peek == 'bottom-left':
            x0 = -cut
            y0 = max(band + 16 * s, h - vh + cut)
        else:
            x0 = (w - vw) / 2
            y0 = (h - band - vh) / 2 + 10 * s if pos == 'bottom' else band + (h - band - vh) / 2 - 10 * s
        t['bg'] = _default_bg(e, slot, work, tid, base, brand, bg_resolved, surface_light)
        if e.get('scrim') and isinstance(t['bg'], dict) and 'scrim' not in t['bg']:
            dark = '#000000'
            t['bg']['scrim'] = ({'colors': [dark + '00', dark + '78'], 'y0': 0.65, 'y1': 1.0} if pos == 'bottom'
                                else {'colors': [dark + '78', dark + '00'], 'y0': 0.0, 'y1': 0.35})
        t['layers'] = [layer(sub, k, x0, y0, sh)]
    elif kind == 'full-bleed':
        s0 = srcs[0]
        iw, ih = size(s0)
        k = max(w / iw, h / ih)
        if k > 1:
            note(f'{tid}: {os.path.basename(s0["image"])} {iw}x{ih} is smaller than {w}x{h}: needs a bigger capture')
        cw, ch = w / k, h / k
        fx, fy = e.get('focus', [0.5, 0.5])
        cx0 = s0['crop'][0] + max(0, min(iw - cw, iw * fx - cw / 2))
        cy0 = s0['crop'][1] + max(0, min(ih - ch, ih * fy - ch / 2))
        t['bg'] = {'image': s0['image'], 'crop': [round(cx0, 2), round(cy0, 2), round(cw, 2), round(ch, 2)]}
        if e.get('scrim'):
            dark = '#000000'
            t['bg']['scrim'] = ({'colors': [dark + '00', dark + '78'], 'y0': 0.65, 'y1': 1.0} if pos == 'bottom'
                                else {'colors': [dark + '78', dark + '00'], 'y0': 0.0, 'y1': 0.35})
        t['bg_is_visual'] = True
    elif kind == 'card-sequence':
        n = len(srcs)
        ch = (h - band - 60 * s)
        gap = 40 * s
        ks = [fit_k(sv, 10 ** 6, ch, tid) for sv in srcs]
        widths = [size(sv)[0] * k for sv, k in zip(srcs, ks)]
        parts = _parts(slot, w)
        t['layers'] = []
        if len(parts) == 1:
            tot = sum(widths) + gap * (n - 1)
            f = min(1.0, w * 0.9 / tot)
            ks = [k * f for k in ks]
            widths = [wd * f for wd in widths]
            xx = (w - (sum(widths) + gap * (n - 1))) / 2
            for sv, k, wd in zip(srcs, ks, widths):
                t['layers'].append(layer(sv, k, xx, (h - band - size(sv)[1] * k) / 2 + 10 * s, sh))
                xx += wd + gap
        else:
            (a0, a1), (b0, b1) = parts[0], parts[-1]
            nl = max(1, n // 2)
            left, right = list(zip(srcs, ks, widths))[:nl], list(zip(srcs, ks, widths))[nl:]
            f = min(1.0, (a1 - a0 - 40 * s) / (sum(wd for _, _, wd in left) + gap * (len(left) - 1)),
                    (b1 - b0 - 40 * s) / max(1, sum(wd for _, _, wd in right) + gap * (len(right) - 1)))
            xx = a1 - gap / 2 - sum(wd * f for _, _, wd in left) - gap * (len(left) - 1)
            for sv, k, wd in left:
                t['layers'].append(layer(sv, k * f, xx, (h - band - size(sv)[1] * k * f) / 2 + 10 * s, sh))
                xx += wd * f + gap
            xx = b0 + gap / 2
            for sv, k, wd in right:
                t['layers'].append(layer(sv, k * f, xx, (h - band - size(sv)[1] * k * f) / 2 + 10 * s, sh))
                xx += wd * f + gap
        t['bg'] = _default_bg(e, slot, work, tid, base, brand, bg_resolved, surface_light)
    elif kind == 'staggered-pills':
        # Tall/portrait tile alternating edge-peeking pills: Row 1 right, Row 2 left, Row 3 right
        n = len(srcs)
        avail_h = h - band - 48 * s
        gap = e.get('pill_gap', 28) * s
        max_ph = (avail_h - gap * max(n - 1, 0)) / max(n, 1)
        wf = e.get('pill_width_frac', 0.96)
        bleed_frac = e.get('peek_bleed', 0.14)
        ks = [fit_k(sv, w * wf, max_ph, tid, ctx['floor'], w * max(1.12, wf), max_ph * 1.12) for sv in srcs]
        k_uni = min(ks) if e.get('uniform_scale', True) else None
        if k_uni is not None:
            ks = [k_uni] * n
        hs = [size(sv)[1] * k for sv, k in zip(srcs, ks)]
        tot_h = sum(hs) + gap * max(n - 1, 0)
        y0 = (h - band - tot_h) / 2 + 12 * s if pos == 'bottom' else band + (h - band - tot_h) / 2 - 12 * s
        t['layers'] = []
        yy = y0
        for i, (sv, k, ph) in enumerate(zip(srcs, ks, hs)):
            pw = size(sv)[0] * k
            bleed = pw * bleed_frac
            # Alternating Right -> Left -> Right edge peeks
            x0 = (w - pw + bleed) if (i % 2 == 0) else (-bleed)
            t['layers'].append(layer(sv, k, x0, yy, sh))
            yy += ph + gap
        t['bg'] = _default_bg(e, slot, work, tid, base, brand, bg_resolved, surface_light)
    elif kind == 'pill-wall':
        # Multi-row (default 2) staggered UI pills bleeding cleanly off left and right tile edges above label
        n = len(srcs)
        num_rows = max(1, int(e.get('rows', 2)))
        row_gap = float(e.get('row_gap', 22)) * s
        pill_gap = float(e.get('pill_gap', 20)) * s
        bleed_frac = float(e.get('peek_bleed', 0.16))
        avail_h = max(60 * s, h - band - 44 * s)
        max_ph = (avail_h - row_gap * max(num_rows - 1, 0)) / num_rows
        per_row = max(1, math.ceil(n / num_rows))
        rows_list = [srcs[r * per_row:(r + 1) * per_row] for r in range(num_rows)]
        rows_list = [r for r in rows_list if r]
        target_row_w = w * (1.0 + bleed_frac)
        ks_all = []
        for row_srcs in rows_list:
            rc = len(row_srcs)
            est_w = (target_row_w - pill_gap * max(rc - 1, 0)) / max(rc, 1)
            for sv in row_srcs:
                ks_all.append(fit_k(sv, est_w, max_ph, tid, ctx['floor'], est_w * 1.15, max_ph * 1.08))
        k_uni = min(ks_all) if (ks_all and e.get('uniform_scale', True)) else None
        row_heights = []
        row_items = []
        idx_flat = 0
        for row_srcs in rows_list:
            items = []
            rh = 0.0
            for sv in row_srcs:
                k = k_uni if k_uni is not None else ks_all[idx_flat]
                idx_flat += 1
                pw, ph = size(sv)[0] * k, size(sv)[1] * k
                rh = max(rh, ph)
                items.append((sv, k, pw, ph))
            row_heights.append(rh)
            row_items.append(items)
        tot_h = sum(row_heights) + row_gap * max(len(row_items) - 1, 0)
        yy = (h - band - tot_h) / 2 + 10 * s if pos == 'bottom' else band + (h - band - tot_h) / 2 - 10 * s
        t['layers'] = []
        for r_idx, (items, rh) in enumerate(zip(row_items, row_heights)):
            row_w = sum(it[2] for it in items) + pill_gap * max(len(items) - 1, 0)
            bleed_px = min(w * bleed_frac * 0.55, max(24 * s, (row_w - w) * 0.5 + 36 * s))
            if r_idx % 2 == 0:
                xx = -bleed_px
            else:
                xx = w - row_w + bleed_px
            for sv, k, pw, ph in items:
                t['layers'].append(layer(sv, k, xx, yy + (rh - ph) / 2, sh))
                xx += pw + pill_gap
            yy += rh + row_gap
        t['bg'] = _default_bg(e, slot, work, tid, base, brand, bg_resolved, surface_light)
    elif kind == 'version-lockup':
        title_px = round(ctx['label_px'] * 1.17, 2)
        sub_px = ctx['label_px']
        title_txt = e['label']
        sub_txt = e.get('sublabel', '')
        max_txt_w = max(label_width(title_txt, title_px), label_width(sub_txt, sub_px) if sub_txt else 0.0)
        sz_side = min(0.55 * h, 0.30 * w)
        k_side = fit_k(srcs[0], sz_side, sz_side, tid)
        iw, ih = size(srcs[0])
        side_total_w = iw * k_side + 32 * s + max_txt_w
        t['bg'] = _default_bg(e, slot, work, tid, base, brand, bg_resolved, surface_light)
        t['kind'] = 'version-lockup'
        sub_ink = ink_dark if on_colour else ink_light
        lines = [{'text': title_txt, 'px': title_px, 'weight': 'semibold', 'gradient': brand_grad}]
        if sub_txt:
            lines.append({'text': sub_txt, 'px': sub_px, 'weight': 'medium', 'color': sub_ink})

        # Exact compose.swift text block height math:
        #   blockH = firstCap + (sub_px * leading if sub_txt else 0)
        #   pos == "center" sets firstBaseline = box.midY - blockH/2 + firstCap
        #   so cap top = box.midY - blockH/2 and last baseline = box.midY + blockH/2.
        #   Visual bottom includes descender room (~0.25 * last_line_px) below last baseline.
        side_leading = 1.18
        stack_leading = 1.15
        first_cap = title_px * 0.705
        last_px = sub_px if sub_txt else title_px
        descender = last_px * 0.25
        min_pad = max(24.0, float(int(h * 0.10)))

        if side_total_w <= w - 72 * s:
            gx = (w - side_total_w) / 2
            t['layers'] = [layer(srcs[0], k_side, gx, (h - ih * k_side) / 2, {'y': round(7 * s), 'blur': round(20 * s), 'alpha': 0.16})]
            bx = gx + iw * k_side + 32 * s
            t['headline'] = {'lines': lines, 'leading': side_leading, 'align': 'left', 'pos': 'center',
                             'box': [round(bx, 2), 0, round(w - bx - 30 * s, 2), h]}
        else:
            adv_h = (sub_px * stack_leading) if sub_txt else 0.0
            compose_block_h = first_cap + adv_h
            visual_text_h = compose_block_h + descender
            avail_h = max(visual_text_h + 48.0, h - 2.0 * min_pad)

            gap_y = min(32.0 * s, max(12.0, h * 0.065))
            sz_top = min(0.42 * h, 0.44 * w)
            k_top = fit_k(srcs[0], sz_top, sz_top, tid)
            icon_h = ih * k_top

            if icon_h + gap_y + visual_text_h > avail_h:
                gap_y = max(12.0, min(gap_y, (avail_h - visual_text_h) * 0.16))
                max_icon_h = max(48.0, avail_h - gap_y - visual_text_h)
                sz_top = min(sz_top, max_icon_h)
                k_top = fit_k(srcs[0], sz_top, sz_top, tid)
                icon_h = ih * k_top
                if icon_h + gap_y + visual_text_h > avail_h:
                    gap_y = max(12.0, avail_h - icon_h - visual_text_h)

            group_h = icon_h + gap_y + visual_text_h
            top_y = max(min_pad, (h - group_h) / 2.0)
            # Clamp top_y so bottom of descenders never crosses h - min_pad
            if top_y + group_h > h - min_pad:
                top_y = max(8.0, h - min_pad - group_h)
            text_top = top_y + icon_h + gap_y

            t['layers'] = [layer(srcs[0], k_top, (w - iw * k_top) / 2, top_y, {'y': round(7 * s), 'blur': round(20 * s), 'alpha': 0.16})]
            # Box height = compose_block_h puts cap-top at exact text_top and descender bottom at text_top + visual_text_h
            t['headline'] = {'lines': lines, 'leading': stack_leading, 'align': 'center', 'pos': 'center',
                             'box': [round(30 * s, 2), round(text_top, 2), round(w - 60 * s, 2), round(compose_block_h, 2)]}
        return _finish(t, e, kind)
    else:
        raise SystemExit(f'{tid}: unknown kind {kind}')

    t['label'] = label(e['label'], pos, ink, lbox)
    if two_lines:
        t['label']['wrap'] = 'balance'
        words = e['label'].split()
        two = min((max(label_width(' '.join(words[:i]), ctx['label_px']), label_width(' '.join(words[i:]), ctx['label_px']))
                   for i in range(1, len(words))), default=label_width(e['label'], ctx['label_px']))
        note(f'{tid}: "{e["label"]}" is wider than its {box_w:.0f} px box: ' +
             ('wraps to two balanced lines' if two <= box_w else 'does not fit even on two lines: cut words or move it'))
    return _finish(t, e, kind)


def label_width(text, px):
    try:
        from PIL import ImageFont
        return ImageFont.truetype('/Library/Fonts/SF-Pro-Display-Medium.otf', max(1, round(px))).getlength(text)
    except OSError:
        return 0.55 * px * len(text)


def _finish(t, e, kind):
    for k in ('note', 'role'):
        if e.get(k):
            t[k] = e[k]
    t['content_kind'] = kind
    return t


def _parts(slot, w):
    seams = slot.get('seams_local') or []
    if not seams:
        return [(0.0, float(w))]
    edges = [0.0] + list(seams) + [float(w)]
    return [(edges[i] + (15 if i else 0), edges[i + 1] - (15 if i + 1 < len(edges) - 1 else 0)) for i in range(len(edges) - 1)]


def _keep_part(slot, w):
    parts = _parts(slot, w)
    side = slot.get('bridge', {}).get('keep_whole', 'left')
    return parts[0] if side == 'left' else parts[-1]


def assign(template, entries):
    slots = {s['id']: s for s in template['slots']}
    taken, out = set(), {}
    for e in entries:
        if e.get('slot'):
            if e['slot'] not in slots:
                raise SystemExit(f'{e["id"]}: no slot {e["slot"]} in template {template["name"]}')
            out[e['slot']] = e
            taken.add(e['slot'])
    for e in entries:
        if e.get('slot'):
            continue
        kind = e.get('kind')
        if kind == 'hero':
            cand = [s for s in template['slots'] if s['size_class'] == 'hero' and s['id'] not in taken]
        else:
            cand = [s for s in template['slots'] if s['id'] not in taken and s['size_class'] != 'hero' and kind in s['kinds']]
            if not cand and kind in KIND_FALLBACKS:
                compat = KIND_FALLBACKS[kind]
                cand = [s for s in template['slots'] if s['id'] not in taken and s['size_class'] != 'hero'
                        and any(ck in s['kinds'] for ck in compat)]
        if not cand:
            note(f'{e["id"]}: no free slot takes kind {kind}; give it a "slot"')
            continue
        def _kind_rank(s):
            if kind in s['kinds']:
                return s['kinds'].index(kind)
            for idx, ck in enumerate(KIND_FALLBACKS.get(kind, ())):
                if ck in s['kinds']:
                    return len(s['kinds']) + idx
            return 999
        best = max(cand, key=lambda s: (s['rect'][2] * s['rect'][3] if e.get('prefer') != 'small' else -s['rect'][2] * s['rect'][3],
                                        -_kind_rank(s)))
        out[best['id']] = e
        taken.add(best['id'])
    return out


def build_layout(template, entries, base, work, meta=None, brand=None):
    del notes[:]
    W = template['W']
    carousel = template.get('type') == 'carousel'
    s = 1.0 * W / 4800 if carousel else W / 3840
    ctx = {'s': s, 'label_px': template['label_px'], 'label_inset': template['label_inset'],
           'cap': template['label_px'] * 0.705, 'band': template['label_band'],
           'floor': 20 * W / 3840, 'W': W}
    chosen = assign(template, entries)
    tiles = []
    for slot in template['slots']:
        e = chosen.get(slot['id'])
        if e is None:
            if slot['size_class'] == 'hero':
                note('no hero entry: add {"id": "hero", "kind": "hero", "sources": ["work-{profile}/hero.png"]}')
            tiles.append({'id': slot['id'], 'slot': slot['id'], 'rect': slot['rect'], 'bg': WHITE,
                          'label': label(f'todo {slot["id"]}', 'center'),
                          **({'seam_bridge': True} if slot.get('seam_bridge') else {})})
            continue
        tiles.append(build_tile(slot, e, ctx, base, work, brand=brand))
    lay = template.layout(tiles, meta=dict(meta or {}, type=template.get('type', 'bento')), brand=brand)
    lay['meta']['notes'] = list(notes)
    return lay


def load_tiles(path_or_folder):
    import json
    if os.path.isfile(path_or_folder):
        return json.load(open(path_or_folder))
    pj = os.path.join(path_or_folder, 'tiles.json')
    if os.path.exists(pj):
        return json.load(open(pj))
    raise SystemExit(f'no tiles.json found at {path_or_folder}')
