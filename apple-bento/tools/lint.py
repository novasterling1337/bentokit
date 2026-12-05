#!/usr/bin/env python3
"""Lint a Bento or carousel layout.json against the Apple Bento v3 visual & typographic rules.

usage: lint.py layout.json [--brand brand.json] [--carousel] [--manifest m.json] [--json report.json] [--quiet]
  --brand      optional brand.json (adds brand proper_nouns and tracks configured wallpapers)
  --carousel   enforce 4-panel seam rules (auto-enabled on 4800 x 1500 canvases)
  --manifest   bin/compose manifest for exact text ink boxes
Exit 0 when there are zero errors (warnings printed separately), 1 on errors, 2 on bad input."""
import argparse
import json
import os
import re
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
from brand_config import load_brand  # noqa: E402
from kinds import PROCEDURAL_BG_KEYS  # noqa: E402
from palette_math import parse_color, relative_luminance  # noqa: E402

NOUNS = os.path.normpath(os.path.join(HERE, '..', 'templates', 'proper-nouns.txt'))
FONTS = {'medium': '/Library/Fonts/SF-Pro-Display-Medium.otf', 'semibold': '/Library/Fonts/SF-Pro-Display-Semibold.otf',
         'bold': '/Library/Fonts/SF-Pro-Display-Bold.otf', 'regular': '/Library/Fonts/SF-Pro-Display-Regular.otf'}
PALETTES = ('aurora', 'cobalt', 'ocean', 'teal', 'dusk', 'sky', 'indigo', 'ember', 'forest', 'obsidian', 'graphite', 'night', 'ice')
BACKDROP_STYLES = ('aurora', 'sheets', 'silk', 'prism', 'studio-horizon', 'mesh-flow', 'glass-folds', 'dusk-bloom')
NON_ICON_KINDS = frozenset({
    'icon-grid', 'icon-row', 'render-stack', 'render-pair', 'render-beside',
    'pill-wall', 'spotlight-crop', 'staggered-pills', 'card-sequence',
    'render-float', 'render-peek', 'wall-float', 'full-bleed', 'version-lockup',
})
WALL_HINTS = ('bg-', 'wall-', 'wallpaper', 'backdrop', 'gradient')
VERSION_RE = re.compile(r'(\d+\.\d+)|(\bbeta\s*\d+)|(\bnightly\b)|(\brelease\b)', re.I)
DARK_DEFAULT_OVERLAYS = ('studio_spotlight', 'pulse_rings', 'radial_glow', 'specular_arc')


class Report:
    def __init__(self):
        self.errors, self.warnings = [], []

    def err(self, tid, msg):
        self.errors.append(f'{tid}: {msg}')

    def warn(self, tid, msg):
        self.warnings.append(f'{tid}: {msg}')


def load_nouns(brand=None):
    out = []
    if os.path.exists(NOUNS):
        for line in open(NOUNS):
            line = line.strip()
            if line and not line.startswith('#'):
                out.append(line.split())
    if brand:
        for item in brand.get('proper_nouns') or []:
            if item and isinstance(item, str):
                out.append(item.strip().split())
        if brand.get('name'):
            out.append(str(brand['name']).strip().split())
    return sorted(out, key=len, reverse=True)


def block_text(b):
    if not b:
        return ''
    if isinstance(b, str):
        return b
    if b.get('text'):
        return b['text']
    parts = []
    for ln in b.get('lines', []):
        parts.append(ln if isinstance(ln, str) else ln.get('text', ''))
    return ' '.join(parts)


def sentence_case_problems(text, nouns):
    raw = re.findall(r"[^\s]+", text)
    toks = [re.sub(r"^[\"'(\[]+|[\"'),.:;!?\]]+$", '', t) for t in raw]
    toks = [re.sub(r"['\u2019]s$", '', t) for t in toks]
    covered = [False] * len(toks)
    i = 0
    while i < len(toks):
        hit = 0
        for ph in nouns:
            if toks[i:i + len(ph)] == ph:
                hit = len(ph)
                break
        if hit:
            for k in range(i, i + hit):
                covered[k] = True
            i += hit
        else:
            i += 1
    bad = []
    for i, t in enumerate(toks):
        if covered[i] or not t:
            continue
        parts = t.split('-')
        for j, p in enumerate(parts):
            if not p or any(ch.isdigit() for ch in p):
                continue
            if len(p) >= 2 and p.isupper():
                continue
            first_word = i == 0 and j == 0
            if first_word:
                if p[0].islower():
                    bad.append(f'"{p}" (first word not capitalised)')
                elif any(ch.isupper() for ch in p[1:]):
                    bad.append(f'"{p}"')
            elif any(ch.isupper() for ch in p):
                bad.append(f'"{p}"')
    return bad


_font_cache = {}


def text_width(text, px, weight='medium'):
    try:
        from PIL import ImageFont
        key = (weight, round(px))
        if key not in _font_cache:
            _font_cache[key] = ImageFont.truetype(FONTS.get(str(weight), FONTS['medium']), max(1, round(px)))
        return _font_cache[key].getlength(text)
    except Exception:
        return 0.55 * px * len(text)


def balanced_width(text, px):
    words = text.split()
    if len(words) < 2:
        return text_width(text, px)
    return min(max(text_width(' '.join(words[:i]), px), text_width(' '.join(words[i:]), px)) for i in range(1, len(words)))


def ink_spans(tile, key, block, canvas_w, defaults, manifest_inks):
    if manifest_inks is not None:
        for ink in manifest_inks:
            if ink.get('key') == key:
                x, y, w, h = ink['ink']
                return [(x, x + w)]
    x, y, w, h = tile['rect']
    is_label = key == 'label'
    px0 = block.get('px', defaults.get('label_px', 48) if is_label else defaults.get('headline_px', 84))
    inset_x = block.get('inset_x', 36 if is_label else 60) * canvas_w / 3840
    bx, bw = (block['box'][0], block['box'][2]) if block.get('box') else (inset_x, w - 2 * inset_x)
    align = block.get('align', 'center')
    lines = block.get('lines') or [block.get('text', '')]
    spans = []
    for ln in lines:
        t = ln if isinstance(ln, str) else ln.get('text', '')
        px = px0 if isinstance(ln, str) else ln.get('px', px0)
        wt = block.get('weight', 'medium' if is_label else 'bold') if isinstance(ln, str) else ln.get('weight', 'medium')
        lw = min(text_width(t, px, wt), bw)
        x0 = bx if align == 'left' else bx + bw - lw if align == 'right' else bx + (bw - lw) / 2
        spans.append((x0, x0 + lw))
    return spans


def hex_rgb(h):
    h = h.lstrip('#')
    return tuple(int(h[i:i + 2], 16) for i in (0, 2, 4))


def lum(rgb):
    r, g, b = [c / 255 for c in rgb]
    return 0.2126 * r + 0.7152 * g + 0.0722 * b


def resolve(path, base):
    p = os.path.expanduser(path)
    return p if os.path.isabs(p) else os.path.join(base, p)


def classify_bg(bg, base):
    if bg is None:
        return 'white', '#FFFFFF', 1.0
    if isinstance(bg, str):
        L = lum(hex_rgb(bg))
        return ('white' if L >= 0.92 else 'dark' if L <= 0.13 else 'coloured'), bg.upper()[:7], L
    if 'backdrop' in bg or 'backdrop_meta' in bg:
        bd = bg.get('backdrop_meta') if isinstance(bg.get('backdrop_meta'), dict) else (
            bg['backdrop'] if isinstance(bg.get('backdrop'), dict) else {'style': str(bg.get('backdrop') or 'aurora')}
        )
        style = str(bd.get('style') or 'aurora')
        mood = str(bd.get('mood') or 'vivid')
        primary = str(bd.get('primary') or bd.get('palette') or 'brand').upper()
        seed = str(bd.get('seed', 1))
        key = f'backdrop:{style}:{mood}:{primary}:{seed}'
        img = bg.get('image', '')
        path = resolve(img, base) if img else ''
        if path and os.path.exists(path):
            try:
                from PIL import Image, ImageStat
                im = Image.open(path).convert('RGB')
                if bg.get('crop'):
                    sx, sy, sw, sh = bg['crop']
                    im = im.crop((int(sx), int(sy), int(sx + sw), int(sy + sh)))
                im.thumbnail((160, 160))
                st = ImageStat.Stat(im)
                L = lum(st.mean)
                sat = max(st.mean) - min(st.mean)
                cls = 'white' if L >= 0.92 and sat < 12 else 'dark' if L <= 0.16 else 'coloured'
                return cls, key, L
            except Exception:
                pass
        if mood.lower() in ('dark', 'obsidian', 'night'):
            return 'dark', key, None
        return 'coloured', key, None
    # Step 1 bases take precedence over Step 2 procedural overlay defaults
    img = bg.get('image', '')
    if isinstance(img, str) and img:
        name = os.path.basename(img).lower()
        pal = next((p for p in PALETTES if p in name), None)
        style_hint = next((st for st in BACKDROP_STYLES if st in name), None)
        if pal:
            key = 'palette:' + pal
        elif style_hint and is_generated_wall(img):
            key = 'backdrop-img:' + os.path.normpath(resolve(img, base))
        else:
            key = 'image:' + os.path.normpath(resolve(img, base))
        path = resolve(img, base)
        if os.path.exists(path):
            try:
                from PIL import Image, ImageStat
                im = Image.open(path).convert('RGB')
                if bg.get('crop'):
                    sx, sy, sw, sh = bg['crop']
                    im = im.crop((int(sx), int(sy), int(sx + sw), int(sy + sh)))
                im.thumbnail((160, 160))
                st = ImageStat.Stat(im)
                L = lum(st.mean)
                sat = max(st.mean) - min(st.mean)
                cls = 'white' if L >= 0.92 and sat < 12 else 'dark' if L <= 0.16 else 'coloured'
                return cls, key, L
            except Exception:
                pass
        if any(k in name for k in ('obsidian', 'graphite', 'night', 'black', 'dark', 'slate')):
            return 'dark', key, None
        return 'coloured', key, None
    if 'linear' in bg and isinstance(bg['linear'], dict):
        stops = [c if isinstance(c, str) else c.get('color', '#808080') for c in bg['linear'].get('stops', [])]
        key = 'linear:' + ','.join(stops)
        stops = stops or ['#808080']
        wcag_L = sum(relative_luminance(parse_color(c) or '#808080') for c in stops) / len(stops)
        srgb_L = sum(lum(hex_rgb(parse_color(c) or '#808080')) for c in stops) / len(stops)
        return ('white' if wcag_L >= 0.55 else 'dark' if srgb_L < 0.20 else 'coloured'), key, srgb_L
    if 'mesh' in bg and isinstance(bg['mesh'], dict):
        stops = [c for c in bg['mesh'].get('colors', []) if isinstance(c, str)]
        key = 'mesh:' + ','.join(stops)
        stops = stops or ['#808080']
        wcag_L = sum(relative_luminance(parse_color(c) or '#808080') for c in stops) / len(stops)
        srgb_L = sum(lum(hex_rgb(parse_color(c) or '#808080')) for c in stops) / len(stops)
        return ('white' if wcag_L >= 0.55 else 'dark' if srgb_L < 0.20 else 'coloured'), key, srgb_L
    if 'gradient' in bg and isinstance(bg['gradient'], list) and bg['gradient']:
        cols = [hex_rgb(parse_color(c) or '#808080') for c in bg['gradient']]
        L = sum(lum(c) for c in cols) / len(cols)
        return ('white' if L >= 0.92 else 'dark' if L <= 0.13 else 'coloured'), 'gradient:' + ','.join(str(c) for c in bg['gradient']), L
    if isinstance(bg.get('solid') or bg.get('color'), str):
        hx = parse_color(bg.get('solid') or bg.get('color')) or '#FFFFFF'
        wcag_L = relative_luminance(hx)
        srgb_L = lum(hex_rgb(hx))
        return ('white' if wcag_L >= 0.55 else 'dark' if srgb_L < 0.20 else 'coloured'), hx, srgb_L
    # Step 2 procedural overlay defaults when no explicit Step 1 base is set
    pk = next((k for k in PROCEDURAL_BG_KEYS if k in bg), None)
    if pk is not None:
        r = bg[pk] if isinstance(bg[pk], dict) else {}
        key = f'{pk}:' + ','.join(str(c) for c in (r.get('base'), r.get('color'), r.get('accent')) if isinstance(c, str))
        default_hex = '#0C0E14' if pk in DARK_DEFAULT_OVERLAYS else '#FFFFFF'
        raw_base = r.get('base')
        base_hex = (parse_color(raw_base) if isinstance(raw_base, str) else None) or default_hex
        wcag_L = relative_luminance(base_hex)
        srgb_L = lum(hex_rgb(base_hex))
        return ('white' if wcag_L >= 0.55 else 'dark' if srgb_L < 0.20 else 'coloured'), key, srgb_L
    return 'white', '#FFFFFF', 1.0


def is_generated_wall(img):
    n = os.path.basename(img).lower()
    return any(n.startswith(h) for h in WALL_HINTS) or n.startswith('hero')


def is_wallpaper(img, brand_walls=None):
    n = os.path.basename(img).lower()
    p = img.replace('\\', '/').lower()
    if brand_walls and os.path.realpath(img) in brand_walls:
        return True
    return '/wallpapers/' in p or 'wallpaper' in n


def edge_adjacent(a, b, gutter):
    ax, ay, aw, ah = a
    bx, by, bw, bh = b
    tol = gutter * 1.6
    ov_y = min(ay + ah, by + bh) - max(ay, by)
    ov_x = min(ax + aw, bx + bw) - max(ax, bx)
    horiz = (0 <= bx - (ax + aw) <= tol or 0 <= ax - (bx + bw) <= tol) and ov_y > 60
    vert = (0 <= by - (ay + ah) <= tol or 0 <= ay - (by + bh) <= tol) and ov_x > 60
    return horiz or vert


def overlap(a, b):
    ax, ay, aw, ah = a
    bx, by, bw, bh = b
    return min(ax + aw, bx + bw) - max(ax, bx) > 1 and min(ay + ah, by + bh) - max(ay, by) > 1


def layer_box(l):
    ax, ay = l.get('at', [0, 0])
    sc = l.get('scale', 1)
    cw, ch = (l['crop'][2], l['crop'][3]) if l.get('crop') else (0, 0)
    return ax, ay, ax + cw * sc, ay + ch * sc


def is_lockup(t):
    if t.get('kind') == 'version-lockup' or t.get('lockup') or t.get('role') == 'version':
        return True
    for k in ('headline', 'label', 'text'):
        if VERSION_RE.search(block_text(t.get(k))):
            return k != 'label' or bool(t.get('headline') or t.get('text'))
    return False


def lint(layout_path, carousel=None, manifest=None, brand=None):
    L = json.load(open(layout_path))
    base = os.path.dirname(os.path.abspath(layout_path))
    W, H = L['canvas']['w'], L['canvas']['h']
    s = W / 3840
    defaults = L.get('defaults', {})
    tiles = L.get('tiles', [])
    if carousel is None:
        carousel = (W, H) == (4800, 1500) or L.get('meta', {}).get('type') == 'carousel'
    gutter = 32 * (1 if carousel else s)
    inks = {}
    if manifest:
        for mt in json.load(open(manifest)).get('tiles', []):
            inks[mt['id']] = mt.get('text', [])
    nouns = load_nouns(brand)
    brand_walls = set()
    if brand:
        assets = brand.get('assets', {})
        if assets.get('hero_wallpaper'):
            brand_walls.add(os.path.realpath(assets['hero_wallpaper']))
        for v in (assets.get('accent_wallpapers') or {}).values():
            if v:
                brand_walls.add(os.path.realpath(v))

    R = Report()
    heroes = [t for t in tiles if t.get('kind') == 'hero' or t.get('id') == 'hero']
    info = {'tiles': len(tiles), 'W': W, 'H': H, 'carousel': carousel}

    # Labels
    for t in tiles:
        tid = t.get('id', '?')
        if t in heroes:
            continue
        lock = is_lockup(t)
        lab = block_text(t.get('label'))
        extra = [k for k in ('headline', 'text', 'text2', 'text3') if t.get(k)]
        if not lab and not lock:
            R.err(tid, 'no label: every non-hero tile carries exactly one label' +
                  (f' (it has {", ".join(extra)} instead; type-only tiles are not allowed)' if extra else ''))
        if extra and not lock:
            R.err(tid, f'second text block ({", ".join(extra)}) next to the label: no subtitles, one label per tile')
        texts = [('label', lab)] if lab else []
        if lock:
            texts += [(k, block_text(t.get(k))) for k in extra]
        for key, txt in texts:
            if '&' in txt:
                R.err(tid, f'{key} "{txt}": use "and" instead of "&"')
            if '\u2014' in txt:
                R.err(tid, f'{key} "{txt}": em dash (U+2014) is forbidden')
            if "'" in txt or '"' in txt:
                R.err(tid, f'{key} "{txt}": straight quote or apostrophe (use curly \u2019 and \u201c \u201d)')
            if '\u2013' in txt:
                R.warn(tid, f'{key} "{txt}": en dash')
            if key != 'label':
                continue
            n = len(txt.split())
            if not 1 <= n <= 6:
                R.err(tid, f'label "{txt}": {n} words (keep 1 to 6)')
            bad = sentence_case_problems(txt, nouns)
            if bad:
                R.err(tid, f'label "{txt}": not sentence case: {", ".join(bad)} (add brand names to brand.json proper_nouns)')
        lb = t.get('label') or {}
        if lab and isinstance(lb, dict) and not lb.get('wrap') and not lb.get('lines'):
            x_, y_, w_, h_ = t['rect']
            bw = lb['box'][2] if lb.get('box') else w_ - 2 * lb.get('inset_x', 36) * W / 3840
            lpx = lb.get('px', defaults.get('label_px', 48))
            lw = text_width(lab, lpx)
            if lw > bw:
                R.warn(tid, f'label "{lab}" is {lw:.0f} px in a {bw:.0f} px box: cut words or add "wrap": "balance"')
        if lab and isinstance(lb, dict) and lb.get('wrap') == 'balance':
            x_, y_, w_, h_ = t['rect']
            bw = lb['box'][2] if lb.get('box') else w_ - 2 * lb.get('inset_x', 36) * W / 3840
            two = balanced_width(lab, lb.get('px', defaults.get('label_px', 48)))
            if two > bw:
                R.err(tid, f'label "{lab}" does not fit its {bw:.0f} px box even on two balanced lines ({two:.0f} px)')
        if isinstance(lb, dict) and lb.get('px') and abs(lb['px'] - defaults.get('label_px', 48)) > 0.5:
            R.warn(tid, f'label px {lb["px"]} differs from default {defaults.get("label_px")}')
    want_px = 52 if carousel else 48 * s
    if defaults.get('label_px', 48) < want_px - 0.5:
        R.err('defaults', f'label_px {defaults.get("label_px")} < {want_px:g}')

    # Composition
    cls = {t.get('id'): classify_bg(t.get('bg'), base) for t in tiles}
    nh = [t for t in tiles if t not in heroes]
    field_hex = L['canvas'].get('field', '#E9E9E9')
    is_dark_theme = ((brand or {}).get('theme') == 'dark') or (isinstance(field_hex, str) and field_hex.startswith('#') and lum(hex_rgb(field_hex)) <= 0.16)
    whites = [t for t in nh if cls[t.get('id')][0] == 'white']
    darks = [t for t in nh if cls[t.get('id')][0] == 'dark']
    share = len(whites) / len(nh) if nh else 1
    dark_share = len(darks) / len(nh) if nh else 0
    info.update(white_share=round(share, 2), dark_theme=is_dark_theme, classes={k: v[0] for k, v in cls.items()})
    if is_dark_theme:
        if dark_share < 0.55:
            R.err('composition', f'dark surface tiles {len(darks)}/{len(nh)} = {dark_share:.0%} of non-hero tiles (dark theme rule >= 55 %)')
        base_surface = ((brand or {}).get('colors') or {}).get('surface_light', '#12161C').upper()[:7]
        acc = [t for t in nh if cls[t.get('id')][1] != base_surface]
        for i, a in enumerate(acc):
            for b in acc[i + 1:]:
                if edge_adjacent(a['rect'], b['rect'], gutter) and cls[a['id']][1] == cls[b['id']][1]:
                    R.err('composition', f'{a["id"]} and {b["id"]} are neighbours on the same background ({cls[a["id"]][1]})')
    else:
        if share < 0.55:
            R.err('composition', f'white tiles {len(whites)}/{len(nh)} = {share:.0%} of non-hero tiles (rule >= 55 %)')
        if len(darks) > 2:
            R.err('composition', f'{len(darks)} near-black tiles ({", ".join(t["id"] for t in darks)}): at most 2')
        for i, a in enumerate(darks):
            for b in darks[i + 1:]:
                if edge_adjacent(a['rect'], b['rect'], gutter):
                    R.err('composition', f'near-black tiles {a["id"]} and {b["id"]} are edge-adjacent')
        col = [t for t in nh if cls[t.get('id')][0] != 'white']
        for i, a in enumerate(col):
            for b in col[i + 1:]:
                if edge_adjacent(a['rect'], b['rect'], gutter) and cls[a['id']][1] == cls[b['id']][1]:
                    R.err('composition', f'{a["id"]} and {b["id"]} are neighbours on the same background ({cls[a["id"]][1]})')
    if len(heroes) != 1:
        R.err('composition', f'{len(heroes)} hero tiles (need exactly one)')
    else:
        hx, hy, hw, hh = heroes[0]['rect']
        if carousel:
            if hx + hw > W / 4:
                R.err('hero', 'the hero must sit inside panel 1 (the cover)')
            if hw < 1130 or not 640 <= hh <= 720:
                R.warn('hero', f'hero {hw}x{hh}: recommended cover hero is >= 1130 wide and 640 to 720 tall')
        else:
            if abs(hx + hw / 2 - W / 2) > W * 0.01 or abs(hy + hh / 2 - H / 2) > H * 0.02:
                R.err('hero', f'hero centre ({hx + hw / 2:.0f}, {hy + hh / 2:.0f}) is not the canvas centre ({W / 2:.0f}, {H / 2:.0f})')
    if not carousel and not 12 <= len(tiles) <= 20:
        R.err('composition', f'{len(tiles)} tiles (keep 12 to 20 on a Bento)')
    if carousel and not 10 <= len(tiles) <= 16:
        R.warn('composition', f'{len(tiles)} tiles on the carousel (templates use 12 to 13)')

    for t in nh:
        tid = t.get('id')
        imgs = [l for l in t.get('layers', []) if l.get('image')]
        bg = t.get('bg')
        bg_img = resolve(bg['image'], base) if isinstance(bg, dict) and bg.get('image') else ''
        bg_visual = (bool(bg_img) and (t.get('bg_is_visual') or not (is_generated_wall(bg_img) or is_wallpaper(bg_img, brand_walls))))
        if not imgs and not bg_visual:
            R.err(tid, 'no visual: every tile needs one label plus one real visual layer (never a bare wallpaper)')

    used = {}
    for t in nh:
        srcs = [l['image'] for l in t.get('layers', []) if l.get('image')]
        bg = t.get('bg')
        if isinstance(bg, dict) and bg.get('image') and not is_generated_wall(bg['image']):
            srcs.append(bg['image'])
        for s_item in set(os.path.realpath(resolve(x, base)) for x in srcs):
            used.setdefault(s_item, []).append(t.get('id'))
    for src_path, ids in used.items():
        if len(ids) > 1:
            R.err('repetition', f'{os.path.basename(src_path)} is used by {len(ids)} tiles ({", ".join(map(str, ids))})')

    def icon_only(t):
        ck = t.get('content_kind')
        if ck in NON_ICON_KINDS:
            return False
        ims = [l for l in t.get('layers', []) if l.get('image')]
        if ck == 'icon' and len(ims) <= 1:
            return True
        if t.get('recipe') in ('R1', 'icon') and len(ims) <= 1:
            return True
        return len(ims) == 1 and re.search(r'(^|[-_/])icon|-1024|\.icon', os.path.basename(ims[0]['image']).lower()) is not None

    ic = [t.get('id') for t in nh if not is_lockup(t) and icon_only(t)]
    ic_share = len(ic) / max(1, len(nh))
    if ic_share > (0.40 if carousel else 0.34):
        R.err('composition', f'{len(ic)} of {len(nh)} tiles are bare icons ({ic_share:.0%}: {", ".join(map(str, ic))}); show real UI')
    elif ic_share > 0.25:
        R.warn('composition', f'{len(ic)} of {len(nh)} tiles are bare icons ({ic_share:.0%}); aim for ~1 in 5')

    # Calm Apple Restraint: warn when too many non-hero tiles scatter procedural background effects
    fx_tiles = [
        t for t in nh
        if isinstance(t.get('bg'), dict)
        and (any(k in t['bg'] for k in PROCEDURAL_BG_KEYS) or 'film_grain' in t['bg'])
    ]
    info['procedural_effect_tiles'] = len(fx_tiles)
    fx_warn_limit = max(5, int(len(nh) * 0.45))
    if nh and len(fx_tiles) > fx_warn_limit:
        R.warn(
            'restraint',
            f'{len(fx_tiles)}/{len(nh)} non-hero tiles use procedural effects (> 45%); '
            'keep at least half of non-hero tiles calm solid surfaces like Apple WWDC25 slides',
        )

    for i, a in enumerate(tiles):
        x, y, w, h = a['rect']
        if x < 0 or y < 0 or x + w > W or y + h > H:
            R.err(a.get('id'), f'rect {a["rect"]} leaves the {W}x{H} canvas')
        for b in tiles[i + 1:]:
            if overlap(a['rect'], b['rect']):
                R.err(a.get('id'), f'overlaps {b.get("id")}')

    # Legibility
    floor = L['canvas'].get('min_ui_text_px', 20 * s)
    undeclared = []
    for t in tiles:
        for l in t.get('layers', []):
            if not l.get('image'):
                continue
            nm = os.path.basename(l['image'])
            if 'min_text_pt' in l:
                if not l['min_text_pt']:
                    continue
                rs = l.get('render_scale')
                if rs is None:
                    R.err(t.get('id'), f'{nm}: min_text_pt without render_scale')
                    continue
                placed = l['min_text_pt'] * rs * l.get('scale', 1)
                if placed < floor:
                    R.err(t.get('id'), f'{nm}: smallest text {l["min_text_pt"]} pt x {rs} x {l.get("scale", 1):.3f} = {placed:.1f} px < {floor:.1f} px')
            else:
                undeclared.append(f'{t.get("id")}/{nm}')
    if undeclared:
        R.warn('legibility', f'{len(undeclared)} image layers without min_text_pt (declare 0 for no text): ' + ', '.join(undeclared))

    # Bleed vs label edge
    for t in nh:
        lb = t.get('label')
        if not isinstance(lb, dict):
            continue
        pos = lb.get('pos', 'bottom')
        x, y, w, h = t['rect']
        for l in t.get('layers', []):
            x0, y0, x1, y1 = layer_box(l)
            if pos == 'bottom' and y1 > h + 1:
                R.warn(t.get('id'), f'label at bottom while {os.path.basename(l.get("image", ""))} bleeds off bottom edge')
            if pos == 'top' and y0 < -1:
                R.warn(t.get('id'), f'label at top while {os.path.basename(l.get("image", ""))} bleeds off top edge')

    # Carousel seam rules
    if carousel:
        seams = [W * k / 4 for k in (1, 2, 3)]
        bridged = set()
        for t in tiles:
            tid = t.get('id')
            x, y, w, h = t['rect']
            inside = [k for k, sx in enumerate(seams) if x < sx < x + w]
            if inside:
                if t in heroes:
                    R.err(tid, 'the hero crosses a seam (the glass word is never cut)')
                elif not t.get('seam_bridge'):
                    R.err(tid, f'crosses seam {", ".join(str(k + 1) for k in inside)} without "seam_bridge": true')
                else:
                    bridged.update(inside)
            for key in ('label', 'headline', 'text', 'text2', 'text3'):
                b = t.get(key)
                if not b:
                    continue
                if isinstance(b, str):
                    b = {'text': b}
                for (a0, a1) in ink_spans(t, key, b, W, defaults, inks.get(tid)):
                    for k, sx in enumerate(seams):
                        if x + a0 - 4 < sx < x + a1 + 4:
                            R.err(tid, f'{key} "{block_text(b)}" crosses seam {k + 1} at x={sx:.0f}; put it in a panel-local box')
            for l in t.get('layers', []):
                if l.get('seam') == 'never':
                    x0, y0, x1, y1 = layer_box(l)
                    for k, sx in enumerate(seams):
                        if x + x0 < sx < x + x1:
                            R.err(tid, f'{os.path.basename(l.get("image", ""))} (seam: never) crosses seam {k + 1}')
        info['bridged_seams'] = sorted(k + 1 for k in bridged)
        if len(bridged) < 2:
            R.err('carousel', f'{len(bridged)} seam(s) bridged ({info["bridged_seams"]}): bridge at least two of the three')

    return R, info


def main():
    ap = argparse.ArgumentParser(description='Lint a Bento or carousel layout.json')
    ap.add_argument('layout')
    ap.add_argument('--brand')
    ap.add_argument('--carousel', action='store_true', default=None)
    ap.add_argument('--manifest')
    ap.add_argument('--json')
    ap.add_argument('--quiet', action='store_true')
    a = ap.parse_args()
    brand = load_brand(a.brand) if a.brand else None
    try:
        R, info = lint(a.layout, a.carousel, a.manifest, brand=brand)
    except (OSError, ValueError, KeyError) as e:
        print(f'lint: cannot read {a.layout}: {e}', file=sys.stderr)
        return 2
    print(f'{a.layout}: {info["W"]}x{info["H"]} {"carousel" if info["carousel"] else "bento"}, {info["tiles"]} tiles, '
          f'white share {info["white_share"]:.0%}' + (f', bridged seams {info.get("bridged_seams")}' if info['carousel'] else ''))
    print(f'ERRORS ({len(R.errors)})')
    for e in R.errors:
        print('  ' + e)
    if not a.quiet:
        print(f'WARNINGS ({len(R.warnings)})')
        for w in R.warnings:
            print('  ' + w)
    if a.json:
        json.dump({'layout': a.layout, 'info': info, 'errors': R.errors, 'warnings': R.warnings}, open(a.json, 'w'), indent=1)
    return 1 if R.errors else 0


if __name__ == '__main__':
    sys.exit(main())
