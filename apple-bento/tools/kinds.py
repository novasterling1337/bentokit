#!/usr/bin/env python3
"""Tile kinds: turn a content entry (id, label, kind, sources) and a template slot into a layout.json tile.

Every placement is computed from the slot's rect, uniform and never above 1:1 (bin/compose refuses upscaling).
Reads brand.json (when passed to build_layout) for accent gradients, surface/ink colors, and named wallpapers.

Kinds:
  hero            hero render (tools/hero.sh output) as the tile background, no label
  icon            one icon, Apple's icon tile proportions (296 px in a 538x496 tile)
  icon-row        a row of icons or glyphs (~115 px tall, pitch ~155); splits cleanly across carousel seams
  icon-beside     icon on one side, label centred in the other half
  render-float    one real UI render floating whole above the label (55 to 80 % of the tile)
  render-peek     one render bleeding off an edge (peek "top" default, or "bottom", "left", "right"); label opposite
  wall-float      a wallpaper or procedural backdrop with one element floating on it, white label
  full-bleed      a captured full-bleed photo/screen covering the tile (cover crop <= 1:1), white label
  card-sequence   cards in a row at one height; splits cleanly between cards on a carousel seam bridge
  version-lockup  the app icon beside (or stacked above, if wide) a two-line headline (brand gradient + version)"""
import math
import os
import subprocess
import sys

from PIL import Image

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
from brand_config import ensure_compiled  # noqa: E402

AB = os.path.normpath(os.path.join(HERE, '..'))
INK, WHITE = '#1D1D1F', '#FFFFFF'
DEFAULT_GRADIENT = ['#1D4ED8', '#3B82F6', '#06B6D4']
COLOUR_KINDS = ('wall-float', 'full-bleed', 'hero')
notes = []


def note(msg):
    notes.append(msg)


def _hex_lum(h):
    h = h.lstrip('#')
    if len(h) < 6:
        return 1.0
    r, g, b = [int(h[i:i + 2], 16) / 255.0 for i in (0, 2, 4)]
    return 0.2126 * r + 0.7152 * g + 0.0722 * b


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
    """Resolve bg:
    - {"wallpaper": "key"} -> looks up brand.json assets.accent_wallpapers[key] (or relative/abs path)
    - {"image": path} -> computes exact cover crop if crop not provided
    - {"palette": name} -> renders once with bin/backdrop at tile size
    - {"rings": {...}} / {"linear": {...}} / "#hex" -> passed straight through to bin/compose"""
    bg = entry.get('bg')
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
        out = os.path.join(work, f'bg-{tid}.png')
        if not os.path.exists(out):
            subprocess.run([os.path.join(AB, 'bin', 'backdrop'), out, str(rect[2]), str(rect[3]), bg['palette']], check=True)
        res = {'image': out, 'crop': [0, 0, rect[2], rect[3]]}
        if bg.get('scrim'):
            res['scrim'] = bg['scrim']
        return res
    return bg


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

    bg_raw = e.get('bg')
    proc_light_key = next((k for k in ('rings', 'ripples', 'sonic_arcs', 'pulse_rings', 'dot_matrix', 'radial_ticks', 'caustic_bands') if isinstance(bg_raw, dict) and k in bg_raw), None)
    is_proc_light = bool(proc_light_key) and _hex_lum(bg_raw[proc_light_key].get('base', '#FFFFFF')) >= 0.7
    is_dark_hex = isinstance(bg_raw, str) and _hex_lum(bg_raw) < 0.35
    on_colour = (kind in COLOUR_KINDS) or is_dark_hex or (isinstance(bg_raw, dict) and not is_proc_light and kind not in ('hero',))
    ink = e.get('label_color') or (ink_dark if on_colour else ink_light)
    pos = e.get('label_pos', 'bottom')
    # Clean Apple depth: subtle grounding shadow on coloured/wallpaper tiles, zero muddy halo on white tiles unless explicitly opted in
    if e.get('shadow') is False:
        sh = None
    elif isinstance(e.get('shadow'), dict):
        sh = e['shadow']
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
        t['bg'] = wall_bg(e, slot['rect'], work, tid, base, brand) if isinstance(bg_raw, dict) else (bg_raw or surface_light)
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
        t['bg'] = wall_bg(e, slot['rect'], work, tid, base, brand) if isinstance(bg_raw, dict) else (bg_raw or surface_light)
    elif kind == 'icon-beside':
        sz = min(0.62 * h, 0.4 * w)
        k = fit_k(srcs[0], sz, sz, tid)
        iw, ih = size(srcs[0])
        side = e.get('icon_side', 'right')
        half = w / 2
        ix = half + (half - iw * k) / 2 if side == 'right' else (half - iw * k) / 2
        t['bg'] = wall_bg(e, slot['rect'], work, tid, base, brand) if isinstance(bg_raw, dict) else (bg_raw or surface_light)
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
            t['bg'] = wall_bg(e, slot['rect'], work, tid, base, brand) if isinstance(bg_raw, dict) else (bg_raw or surface_light)
        t['layers'] = [layer(srcs[0], k, ex, top, sh)]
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
        t['bg'] = wall_bg(e, slot['rect'], work, tid, base, brand) if isinstance(bg_raw, dict) else (bg_raw or surface_light)
        t['layers'] = [layer(srcs[0], k, x0, y0, sh if e.get('shadow') is True else None)]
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
        t['bg'] = wall_bg(e, slot['rect'], work, tid, base, brand) if isinstance(bg_raw, dict) else (bg_raw or surface_light)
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
        t['bg'] = wall_bg(e, slot['rect'], work, tid, base, brand) if isinstance(bg_raw, dict) else (bg_raw or surface_light)
    elif kind == 'version-lockup':
        title_px = round(ctx['label_px'] * 1.17, 2)
        sub_px = ctx['label_px']
        title_txt = e['label']
        sub_txt = e.get('sublabel', '')
        max_txt_w = max(label_width(title_txt, title_px), label_width(sub_txt, sub_px))
        sz_side = min(0.55 * h, 0.30 * w)
        k_side = fit_k(srcs[0], sz_side, sz_side, tid)
        iw, ih = size(srcs[0])
        side_total_w = iw * k_side + 32 * s + max_txt_w
        t['bg'] = e.get('bg', surface_light)
        t['kind'] = 'version-lockup'
        lines = [
            {'text': title_txt, 'px': title_px, 'weight': 'semibold', 'gradient': brand_grad},
            {'text': sub_txt, 'px': sub_px, 'weight': 'medium', 'color': ink_light},
        ]
        if side_total_w <= w - 72 * s:
            gx = (w - side_total_w) / 2
            t['layers'] = [layer(srcs[0], k_side, gx, (h - ih * k_side) / 2, {'y': round(7 * s), 'blur': round(20 * s), 'alpha': 0.16})]
            bx = gx + iw * k_side + 32 * s
            t['headline'] = {'lines': lines, 'leading': 1.18, 'align': 'left', 'pos': 'center',
                             'box': [round(bx, 2), 0, round(w - bx - 30 * s, 2), h]}
        else:
            # Stack icon cleanly above two centered lines and optically center the ENTIRE lockup group together
            sz_top = min(0.38 * h, 0.42 * w)
            k_top = fit_k(srcs[0], sz_top, sz_top, tid)
            icon_h = ih * k_top
            gap_y = min(28 * s, h * 0.065)
            txt_h = (title_px * 1.15 + sub_px) if sub_txt else title_px
            group_h = icon_h + gap_y + txt_h
            iy = max(20 * s, (h - group_h) * 0.46)
            t['layers'] = [layer(srcs[0], k_top, (w - iw * k_top) / 2, iy, {'y': round(7 * s), 'blur': round(20 * s), 'alpha': 0.16})]
            ty = iy + icon_h + gap_y
            t['headline'] = {'lines': lines, 'leading': 1.14, 'align': 'center', 'pos': 'center',
                             'box': [round(30 * s, 2), round(ty, 2), round(w - 60 * s, 2), round(txt_h + 10 * s, 2)]}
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
        if not cand:
            note(f'{e["id"]}: no free slot takes kind {kind}; give it a "slot"')
            continue
        best = max(cand, key=lambda s: (s['rect'][2] * s['rect'][3] if e.get('prefer') != 'small' else -s['rect'][2] * s['rect'][3],
                                        -s['kinds'].index(kind)))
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
