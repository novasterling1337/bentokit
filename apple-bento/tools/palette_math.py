#!/usr/bin/env python3
"""Perceptual color math, WCAG contrast, image color extraction, and brand palette harmonization.

Uses Python stdlib + PIL + numpy (no extra pip dependencies).
"""
import math
import os
import re

import numpy as np
from PIL import Image

HEX_SHORT_RE = re.compile(r'^#?([0-9A-Fa-f]{3}|[0-9A-Fa-f]{4})$')
HEX_FULL_RE = re.compile(r'^#?([0-9A-Fa-f]{6}|[0-9A-Fa-f]{8})$')
FUNC_COLOR_RE = re.compile(r'^\s*(rgba?|hsla?|oklch)\s*\(([^)]+)\)\s*$', re.IGNORECASE)
SRGB_COLON_RE = re.compile(r'^\s*srgb\s*:\s*([0-9.]+)\s*,\s*([0-9.]+)\s*,\s*([0-9.]+)(?:\s*,\s*[0-9.]+)?\s*$', re.IGNORECASE)

NEUTRAL_IGNORE = frozenset({
    '#000000', '#FFFFFF', '#E9E9E9', '#F5F5F7', '#1D1D1F',
    '#111111', '#222222', '#333333', '#444444', '#555555',
    '#666666', '#777777', '#888888', '#999999', '#AAAAAA',
    '#BBBBBB', '#CCCCCC', '#DDDDDD', '#EEEEEE', '#F8F9FA',
    '#FAFAFA', '#F3F4F6', '#E5E7EB', '#D1D5DB', '#1F2937',
    '#111827', '#0F172A', '#18181B', '#27272A',
})

SOURCE_PRIORITY = {
    'brand_json': 120.0,
    'design_token': 110.0,
    'xcassets': 105.0,
    'css_token': 100.0,
    'tailwind': 92.0,
    'swift_token': 90.0,
    'theme_color': 78.0,
    'manifest': 75.0,
    'icon': 65.0,
    'logo': 62.0,
    'wallpaper': 42.0,
    'og_image': 36.0,
    'raw_hex': 20.0,
}

PRIMARY_NAME_HINTS = ('primary', 'brand', 'accent', 'tint', 'main', 'key', 'cta', 'action', 'hero')
SECONDARY_NAME_HINTS = ('secondary', 'highlight', 'glow', 'complement', 'alt', 'cyan', 'teal', 'violet', 'gradient')
SURFACE_DARK_HINTS = ('surface-dark', 'surface_dark', 'dark-bg', 'bg-dark', 'canvas-dark', 'obsidian')
SURFACE_LIGHT_HINTS = ('surface-light', 'surface_light', 'light-bg', 'bg-light', 'canvas-light')


def clamp(v, lo=0.0, hi=1.0):
    return lo if v < lo else hi if v > hi else v


def rgb_to_hex(r, g, b):
    ri = int(round(clamp(r, 0, 255)))
    gi = int(round(clamp(g, 0, 255)))
    bi = int(round(clamp(b, 0, 255)))
    return f'#{ri:02X}{gi:02X}{bi:02X}'


def hex_to_rgb(hx):
    norm = normalize_hex(hx)
    if not norm:
        return (255, 255, 255)
    h = norm[1:]
    return (int(h[0:2], 16), int(h[2:4], 16), int(h[4:6], 16))


def normalize_hex(value):
    if not isinstance(value, str):
        return None
    s = value.strip()
    m = HEX_FULL_RE.match(s)
    if m:
        return '#' + m.group(1)[:6].upper()
    m = HEX_SHORT_RE.match(s)
    if m:
        digits = m.group(1)[:3]
        return '#' + ''.join(c * 2 for c in digits).upper()
    return None


def _split_css_args(body):
    # Support both comma-separated and CSS Color 4 space/slash syntax
    if '/' in body:
        body = body.split('/', 1)[0]
    if ',' in body:
        parts = [p.strip() for p in body.split(',') if p.strip()]
    else:
        parts = [p.strip() for p in body.split() if p.strip()]
    return parts


def _parse_rgb_channel(tok):
    t = tok.strip()
    if t.endswith('%'):
        return clamp(float(t[:-1]) / 100.0) * 255.0
    v = float(t)
    return clamp(v, 0.0, 255.0)


def _parse_angle_deg(tok):
    t = tok.strip().lower()
    if t.endswith('deg'):
        return float(t[:-3]) % 360.0
    if t.endswith('rad'):
        return math.degrees(float(t[:-3])) % 360.0
    if t.endswith('grad'):
        return (float(t[:-4]) * 0.9) % 360.0
    if t.endswith('turn'):
        return (float(t[:-4]) * 360.0) % 360.0
    return float(t) % 360.0


def _hsl_to_rgb(h_deg, s, l):
    h = (h_deg % 360.0) / 360.0
    s = clamp(s)
    l = clamp(l)
    if s == 0.0:
        v = l * 255.0
        return (v, v, v)
    q = l * (1.0 + s) if l < 0.5 else l + s - l * s
    p = 2.0 * l - q

    def hue2rgb(t):
        if t < 0.0:
            t += 1.0
        if t > 1.0:
            t -= 1.0
        if t < 1.0 / 6.0:
            return p + (q - p) * 6.0 * t
        if t < 0.5:
            return q
        if t < 2.0 / 3.0:
            return p + (q - p) * (2.0 / 3.0 - t) * 6.0
        return p

    return (hue2rgb(h + 1.0 / 3.0) * 255.0, hue2rgb(h) * 255.0, hue2rgb(h - 1.0 / 3.0) * 255.0)


def srgb_to_linear(c):
    c = clamp(c)
    return c / 12.92 if c <= 0.04045 else ((c + 0.055) / 1.055) ** 2.4


def linear_to_srgb(c):
    c = clamp(c)
    return 12.92 * c if c <= 0.0031308 else 1.055 * (c ** (1.0 / 2.4)) - 0.055


def rgb_to_oklab(r, g, b):
    rl = srgb_to_linear(r / 255.0)
    gl = srgb_to_linear(g / 255.0)
    bl = srgb_to_linear(b / 255.0)
    l = 0.4122214708 * rl + 0.5363325363 * gl + 0.0514459929 * bl
    m = 0.2119034982 * rl + 0.6806995451 * gl + 0.1073969566 * bl
    s = 0.0883024619 * rl + 0.2817188376 * gl + 0.6299787005 * bl
    l_ = math.copysign(abs(l) ** (1.0 / 3.0), l)
    m_ = math.copysign(abs(m) ** (1.0 / 3.0), m)
    s_ = math.copysign(abs(s) ** (1.0 / 3.0), s)
    L = 0.2104542553 * l_ + 0.7936177850 * m_ - 0.0040720468 * s_
    a = 1.9779984951 * l_ - 2.4285922050 * m_ + 0.4505937099 * s_
    b_ = 0.0259040371 * l_ + 0.7827717662 * m_ - 0.8086757660 * s_
    return (L, a, b_)


def _oklab_to_linear_rgb(L, a, b):
    l_ = L + 0.3963377774 * a + 0.2158037573 * b
    m_ = L - 0.1055613458 * a - 0.0638541728 * b
    s_ = L - 0.0894841775 * a - 1.2914855480 * b
    l = l_ * l_ * l_
    m = m_ * m_ * m_
    s = s_ * s_ * s_
    rl = +4.0767416621 * l - 3.3077115913 * m + 0.2309699292 * s
    gl = -1.2684380046 * l + 2.6097574011 * m - 0.3413193965 * s
    bl = -0.0041960863 * l - 0.7034186147 * m + 1.7076147010 * s
    return (rl, gl, bl)


def _in_srgb_gamut(rl, gl, bl, eps=1e-5):
    return -eps <= rl <= 1.0 + eps and -eps <= gl <= 1.0 + eps and -eps <= bl <= 1.0 + eps


def rgb_to_oklch(r, g, b):
    L, a, b_ = rgb_to_oklab(r, g, b)
    C = math.hypot(a, b_)
    H = (math.degrees(math.atan2(b_, a)) + 360.0) % 360.0 if C > 1e-7 else 0.0
    return (L, C, H)


def oklch_to_rgb(L, C, H):
    L = clamp(L, 0.0, 1.0)
    C = max(0.0, C)
    rad = math.radians(H % 360.0)
    cos_h, sin_h = math.cos(rad), math.sin(rad)
    rl, gl, bl = _oklab_to_linear_rgb(L, C * cos_h, C * sin_h)
    if not _in_srgb_gamut(rl, gl, bl):
        lo, hi = 0.0, C
        for _ in range(18):
            mid = 0.5 * (lo + hi)
            tr, tg, tb = _oklab_to_linear_rgb(L, mid * cos_h, mid * sin_h)
            if _in_srgb_gamut(tr, tg, tb):
                lo = mid
            else:
                hi = mid
        rl, gl, bl = _oklab_to_linear_rgb(L, lo * cos_h, lo * sin_h)
    return (
        int(round(linear_to_srgb(rl) * 255.0)),
        int(round(linear_to_srgb(gl) * 255.0)),
        int(round(linear_to_srgb(bl) * 255.0)),
    )


def hex_to_oklch(hx):
    return rgb_to_oklch(*hex_to_rgb(hx))


def oklch_to_hex(L, C, H):
    return rgb_to_hex(*oklch_to_rgb(L, C, H))


def parse_color(value):
    """Parse hex, rgb(), rgba(), hsl(), hsla(), oklch(), or srgb:r,g,b,a into #RRGGBB."""
    if not isinstance(value, str):
        return None
    s = value.strip()
    if not s:
        return None
    if s.startswith('#'):
        return normalize_hex(s)
    m = SRGB_COLON_RE.match(s)
    if m:
        try:
            r, g, b = float(m.group(1)), float(m.group(2)), float(m.group(3))
            if max(r, g, b) <= 1.0:
                return rgb_to_hex(r * 255.0, g * 255.0, b * 255.0)
            return rgb_to_hex(r, g, b)
        except ValueError:
            return None
    m = FUNC_COLOR_RE.match(s)
    if not m:
        if len(s) in (6, 8) and all(c in '0123456789abcdefABCDEF' for c in s):
            return '#' + s[:6].upper()
        return None
    kind = m.group(1).lower()
    parts = _split_css_args(m.group(2))
    if len(parts) < 3:
        return None
    try:
        if kind in ('rgb', 'rgba'):
            r = _parse_rgb_channel(parts[0])
            g = _parse_rgb_channel(parts[1])
            b = _parse_rgb_channel(parts[2])
            return rgb_to_hex(r, g, b)
        if kind in ('hsl', 'hsla'):
            h = _parse_angle_deg(parts[0])
            sat = float(parts[1].rstrip('%')) / (100.0 if '%' in parts[1] else 1.0)
            lig = float(parts[2].rstrip('%')) / (100.0 if '%' in parts[2] else 1.0)
            return rgb_to_hex(*_hsl_to_rgb(h, sat, lig))
        if kind == 'oklch':
            l_tok, c_tok, h_tok = parts[0], parts[1], parts[2]
            L = float(l_tok[:-1]) / 100.0 if l_tok.endswith('%') else float(l_tok)
            C = float(c_tok[:-1]) * 0.4 / 100.0 if c_tok.endswith('%') else float(c_tok)
            H = 0.0 if h_tok.lower() == 'none' else _parse_angle_deg(h_tok)
            return oklch_to_hex(L, C, H)
    except (ValueError, ZeroDivisionError):
        return None
    return None


def relative_luminance(hx):
    """WCAG 2.1 relative luminance in [0.0, 1.0]."""
    r, g, b = hex_to_rgb(hx)
    rl = srgb_to_linear(r / 255.0)
    gl = srgb_to_linear(g / 255.0)
    bl = srgb_to_linear(b / 255.0)
    return 0.2126 * rl + 0.7152 * gl + 0.0722 * bl


def srgb_luma(hx):
    """Direct sRGB perceptual luma (matches existing lint.py/kinds.py dark thresholds)."""
    r, g, b = hex_to_rgb(hx)
    return 0.2126 * (r / 255.0) + 0.7152 * (g / 255.0) + 0.0722 * (b / 255.0)


def contrast_ratio(hex1, hex2):
    """WCAG 2.1 contrast ratio in [1.0, 21.0]."""
    l1 = relative_luminance(hex1)
    l2 = relative_luminance(hex2)
    hi, lo = (l1, l2) if l1 >= l2 else (l2, l1)
    return (hi + 0.05) / (lo + 0.05)


def is_light_hex(hx, threshold=0.55):
    """Return True when a hex surface is light enough for dark ink (WCAG relative luminance >= threshold)."""
    norm = parse_color(hx) if isinstance(hx, str) else None
    if not norm:
        return True
    return relative_luminance(norm) >= threshold


def hue_distance(h1, h2):
    d = abs((h1 - h2) % 360.0)
    return min(d, 360.0 - d)


def _oklch_lerp(c1, c2, t):
    L1, C1, H1 = c1
    L2, C2, H2 = c2
    dh = ((H2 - H1 + 540.0) % 360.0) - 180.0
    L = L1 + (L2 - L1) * t
    C = C1 + (C2 - C1) * t
    H = (H1 + dh * t) % 360.0
    return (L, C, H)


def extract_image_colors(image_path, max_colors=6, mode='icon'):
    """Extract dominant vibrant brand colors from an app icon, logo, or wallpaper image.

    Filters out transparent, near-black, near-white, and dull grey pixels, then clusters
    in OKLCH hue/chroma space.
    """
    if not image_path or not os.path.isfile(image_path):
        return []
    try:
        with Image.open(image_path) as im:
            im = im.convert('RGBA')
            im.thumbnail((96, 96), Image.LANCZOS)
            arr = np.asarray(im, dtype=np.float32)
    except Exception:
        return []

    alpha = arr[..., 3]
    mask = alpha >= 128.0
    if not np.any(mask):
        return []
    rgb = arr[mask][..., :3] / 255.0

    # Vectorized sRGB -> linear -> OKLab -> OKLCH
    lin = np.where(rgb <= 0.04045, rgb / 12.92, np.power((rgb + 0.055) / 1.055, 2.4))
    r, g, b = lin[:, 0], lin[:, 1], lin[:, 2]
    l = np.cbrt(np.clip(0.4122214708 * r + 0.5363325363 * g + 0.0514459929 * b, 0.0, None))
    m = np.cbrt(np.clip(0.2119034982 * r + 0.6806995451 * g + 0.1073969566 * b, 0.0, None))
    s = np.cbrt(np.clip(0.0883024619 * r + 0.2817188376 * g + 0.6299787005 * b, 0.0, None))

    L = 0.2104542553 * l + 0.7936177850 * m - 0.0040720468 * s
    A = 1.9779984951 * l - 2.4285922050 * m + 0.4505937099 * s
    B = 0.0259040371 * l + 0.7827717662 * m - 0.8086757660 * s
    C = np.hypot(A, B)
    H = (np.degrees(np.arctan2(B, A)) + 360.0) % 360.0

    min_c = 0.045 if mode == 'icon' else 0.035
    min_l = 0.14 if mode == 'icon' else 0.12
    max_l = 0.94 if mode == 'icon' else 0.95
    vib = (C >= min_c) & (L >= min_l) & (L <= max_l)

    if np.count_nonzero(vib) < max(12, int(len(L) * 0.01)):
        # Monochrome or subtle icon fallback: keep mid-tone non-extreme pixels
        vib = (L >= 0.18) & (L <= 0.86)
        if not np.any(vib):
            return []

    Lv, Cv, Hv = L[vib], C[vib], H[vib]
    # Weight strongly by chroma and balanced mid-range lightness
    weights = np.power(np.maximum(Cv, 0.015), 1.35) * (1.0 - np.abs(Lv - 0.56) * 0.55)
    weights = np.maximum(weights, 1e-4)

    # 24 hue bins (15 deg each)
    bins = np.floor(Hv / 15.0).astype(np.int32) % 24
    bin_scores = np.bincount(bins, weights=weights, minlength=24)

    # Collect non-empty bins sorted by score and merge adjacent bins within 22 degrees
    order = np.argsort(-bin_scores)
    clusters = []
    for bidx in order:
        if bin_scores[bidx] <= 0:
            continue
        sel = bins == bidx
        w_sel = weights[sel]
        w_sum = float(np.sum(w_sel))
        if w_sum <= 0:
            continue
        mean_L = float(np.sum(Lv[sel] * w_sel) / w_sum)
        mean_C = float(np.sum(Cv[sel] * w_sel) / w_sum)
        rad = np.radians(Hv[sel])
        mean_H = float((math.degrees(math.atan2(float(np.sum(np.sin(rad) * w_sel)),
                                                float(np.sum(np.cos(rad) * w_sel)))) + 360.0) % 360.0)
        merged = False
        for cl in clusters:
            if hue_distance(cl['H'], mean_H) < 22.0:
                tot = cl['weight'] + w_sum
                cl['L'] = (cl['L'] * cl['weight'] + mean_L * w_sum) / tot
                cl['C'] = (cl['C'] * cl['weight'] + mean_C * w_sum) / tot
                # Circular hue blend
                a1 = math.radians(cl['H'])
                a2 = math.radians(mean_H)
                sx = math.cos(a1) * cl['weight'] + math.cos(a2) * w_sum
                sy = math.sin(a1) * cl['weight'] + math.sin(a2) * w_sum
                cl['H'] = (math.degrees(math.atan2(sy, sx)) + 360.0) % 360.0
                cl['weight'] = tot
                merged = True
                break
        if not merged:
            clusters.append({'L': mean_L, 'C': mean_C, 'H': mean_H, 'weight': w_sum})

    total_w = sum(c['weight'] for c in clusters) or 1.0
    clusters.sort(key=lambda c: -c['weight'])
    out = []
    for cl in clusters[:max_colors]:
        hx = oklch_to_hex(cl['L'], cl['C'], cl['H'])
        out.append({
            'hex': hx,
            'weight': round(cl['weight'] / total_w, 4),
            'oklch': [round(cl['L'], 4), round(cl['C'], 4), round(cl['H'], 2)],
            'chroma': round(cl['C'], 4),
            'lightness': round(cl['L'], 4),
            'hue': round(cl['H'], 2),
        })
    return out


def _score_candidate(cand):
    hx = cand['hex']
    src = cand.get('source', 'raw_hex')
    name = (cand.get('name') or '').lower()
    base_pri = SOURCE_PRIORITY.get(src, 20.0)
    L, C, H = hex_to_oklch(hx)

    # Boost semantic primary/brand/accent token names
    name_bonus = 0.0
    if any(k in name for k in PRIMARY_NAME_HINTS):
        name_bonus += 24.0
    elif any(k in name for k in SECONDARY_NAME_HINTS):
        name_bonus += 10.0

    # Penalize near-neutral or extreme lightness for brand accent selection
    chroma_factor = clamp(C / 0.14, 0.0, 1.35)
    light_penalty = 0.0
    if L < 0.18 or L > 0.92:
        light_penalty = -30.0
    elif L < 0.25 or L > 0.86:
        light_penalty = -12.0

    weight = float(cand.get('weight', 1.0))
    weight_bonus = min(18.0, math.log1p(max(0.0, weight)) * 8.0)

    neutral_penalty = -60.0 if (hx in NEUTRAL_IGNORE or C < 0.032) else 0.0
    return base_pri + name_bonus + chroma_factor * 18.0 + weight_bonus + light_penalty + neutral_penalty


def _recommend_backdrop(primary_hex, secondary_hex):
    Lp, Cp, Hp = hex_to_oklch(primary_hex)
    Ls, Cs, Hs = hex_to_oklch(secondary_hex)

    # Pick hero style & mood harmonized with backdrop.swift brand styles:
    # styles: aurora | sheets | silk | prism | studio-horizon | mesh-flow | glass-folds | dusk-bloom
    # moods:  vivid | light | deep | obsidian
    if Cp < 0.045:
        style, mood = 'silk', 'obsidian'
    elif 195.0 <= Hp <= 275.0:
        style, mood = 'aurora', 'vivid'
    elif 125.0 <= Hp < 195.0:
        style, mood = 'glass-folds', 'vivid'
    elif 275.0 < Hp <= 345.0:
        style, mood = 'prism', 'vivid'
    elif Hp < 65.0 or Hp > 345.0:
        style, mood = 'dusk-bloom', 'vivid'
    else:
        style, mood = 'mesh-flow', 'vivid'

    # Synthesize 3 distinct complementary wallpaper recipes for accent tiles
    alt_deep = oklch_to_hex(clamp(Lp * 0.72, 0.26, 0.48), clamp(Cp * 1.05, 0.08, 0.24), (Hp - 18.0) % 360.0)
    alt_warm = oklch_to_hex(clamp(Ls * 0.95, 0.44, 0.70), clamp(max(Cs, Cp) * 0.95, 0.09, 0.24), (Hs + 28.0) % 360.0)
    alt_dark = oklch_to_hex(0.24, clamp(Cp * 0.75, 0.04, 0.14), (Hp + 10.0) % 360.0)

    style_pool = [s for s in ('silk', 'prism', 'sheets', 'glass-folds', 'studio-horizon', 'mesh-flow', 'dusk-bloom', 'aurora') if s != style]
    accent_styles = [
        {
            'name': 'accent_1',
            'style': style_pool[0],
            'mood': 'deep',
            'seed': 2,
            'primary': primary_hex,
            'secondary': alt_deep,
        },
        {
            'name': 'accent_2',
            'style': style_pool[1],
            'mood': 'vivid',
            'seed': 3,
            'primary': secondary_hex,
            'secondary': alt_warm,
        },
        {
            'name': 'accent_3',
            'style': style_pool[2],
            'mood': 'obsidian',
            'seed': 5,
            'primary': alt_dark,
            'secondary': primary_hex,
        },
    ]
    return {
        'style': style,
        'mood': mood,
        'accent_styles': accent_styles,
    }


def _build_brand_obsidian(primary_hex, ink_dark='#FFFFFF', min_contrast=7.0):
    _, Cp, Hp = hex_to_oklch(primary_hex)
    tint_c = clamp(Cp * 0.12, 0.008, 0.022)
    L = 0.145
    surface = oklch_to_hex(L, tint_c, Hp)
    while contrast_ratio(ink_dark, surface) < min_contrast and L > 0.05:
        L -= 0.015
        surface = oklch_to_hex(L, tint_c, Hp)
    return surface


def _ensure_surface_contrast(surface_hex, ink_hex, is_dark_surface, min_contrast=7.0):
    if contrast_ratio(ink_hex, surface_hex) >= min_contrast:
        return surface_hex
    L, C, H = hex_to_oklch(surface_hex)
    step = -0.025 if is_dark_surface else 0.025
    for _ in range(30):
        L = clamp(L + step, 0.03, 0.99)
        cand = oklch_to_hex(L, C * 0.85, H)
        if contrast_ratio(ink_hex, cand) >= min_contrast:
            return cand
    return '#0B0C10' if is_dark_surface else '#FFFFFF'


def harmonize_brand_palette(candidates, icon_path=None, wallpaper_path=None):
    """Rank semantic color candidates + extracted icon/wallpaper clusters and synthesize a cohesive palette.

    Returns:
      {
        "colors": {primary, secondary, accent_gradient, field, surface_light, surface_dark, ink_light, ink_dark},
        "backdrop_defaults": {style, mood, accent_styles},
        "contrast": {light_ratio, dark_ratio, primary_on_light, primary_on_dark},
        "ranked_candidates": [...],
      }
    """
    normalized = []
    explicit_surface_dark = None
    explicit_surface_light = None

    for item in (candidates or []):
        if isinstance(item, str):
            hx = parse_color(item)
            if hx:
                normalized.append({'hex': hx, 'source': 'raw_hex', 'name': '', 'weight': 1.0})
        elif isinstance(item, dict):
            raw_val = item.get('hex') or item.get('value') or item.get('color') or ''
            hx = parse_color(raw_val)
            if not hx:
                continue
            name_low = (item.get('name') or '').lower()
            src = item.get('source', 'raw_hex')
            if any(k in name_low for k in SURFACE_DARK_HINTS) and srgb_luma(hx) < 0.25:
                explicit_surface_dark = explicit_surface_dark or hx
            elif any(k in name_low for k in SURFACE_LIGHT_HINTS) and relative_luminance(hx) >= 0.80:
                explicit_surface_light = explicit_surface_light or hx
            normalized.append({
                'hex': hx,
                'source': src,
                'name': item.get('name', ''),
                'weight': float(item.get('weight', 1.0)),
            })

    # Boost icon extraction when code tokens are absent or sparse
    code_tokens = [c for c in normalized if c['source'] in ('brand_json', 'design_token', 'xcassets', 'css_token', 'tailwind', 'swift_token') and c['hex'] not in NEUTRAL_IGNORE]
    icon_boost = 28.0 if len(code_tokens) == 0 else (12.0 if len(code_tokens) == 1 else 0.0)

    if icon_path:
        for idx, cl in enumerate(extract_image_colors(icon_path, max_colors=5, mode='icon')):
            normalized.append({
                'hex': cl['hex'],
                'source': 'icon',
                'name': f'icon_cluster_{idx + 1}',
                'weight': cl['weight'] * (4.0 if idx == 0 else 2.0),
                '_extra_boost': icon_boost,
            })

    if wallpaper_path:
        for idx, cl in enumerate(extract_image_colors(wallpaper_path, max_colors=4, mode='wallpaper')):
            normalized.append({
                'hex': cl['hex'],
                'source': 'wallpaper',
                'name': f'wallpaper_cluster_{idx + 1}',
                'weight': cl['weight'] * 2.0,
            })

    # Deduplicate by hex, keeping highest-scoring entry
    by_hex = {}
    for c in normalized:
        score = _score_candidate(c) + float(c.get('_extra_boost', 0.0))
        entry = {
            'hex': c['hex'],
            'source': c['source'],
            'name': c.get('name', ''),
            'weight': c.get('weight', 1.0),
            'score': round(score, 2),
        }
        prev = by_hex.get(c['hex'])
        if prev is None or entry['score'] > prev['score']:
            by_hex[c['hex']] = entry

    ranked = sorted(by_hex.values(), key=lambda x: (-x['score'], x['hex']))
    vibrant = [c for c in ranked if c['hex'] not in NEUTRAL_IGNORE and hex_to_oklch(c['hex'])[1] >= 0.038]

    if vibrant:
        primary = vibrant[0]['hex']
        Lp, Cp, Hp = hex_to_oklch(primary)
        # Preserve explicit brand/code tokens as-is; normalize extreme lightness only for raw/extracted colors
        if vibrant[0]['source'] in ('icon', 'wallpaper', 'raw_hex') and (Lp < 0.28 or Lp > 0.80):
            primary = oklch_to_hex(clamp(Lp, 0.38, 0.66), clamp(Cp, 0.10, 0.26), Hp)
            Lp, Cp, Hp = hex_to_oklch(primary)
    else:
        # Neutral / monochrome brand fallback
        primary = '#2563EB'
        Lp, Cp, Hp = hex_to_oklch(primary)

    # Pick distinct secondary candidate (hue separation >= 24 deg or noticeable L/C contrast)
    secondary = None
    for cand in vibrant[1:]:
        Lc, Cc, Hc = hex_to_oklch(cand['hex'])
        hd = hue_distance(Hp, Hc)
        if hd >= 24.0 or (hd >= 12.0 and abs(Lp - Lc) >= 0.14):
            secondary = cand['hex']
            break
    if not secondary:
        # Synthesize analogous/luminous OKLCH partner
        shift = 34.0 if not (35.0 <= Hp <= 95.0) else -32.0
        sec_L = clamp(Lp + (0.10 if Lp < 0.58 else -0.10), 0.42, 0.74)
        sec_C = clamp(Cp * 0.92, 0.09, 0.24)
        secondary = oklch_to_hex(sec_L, sec_C, (Hp + shift) % 360.0)

    Ls, Cs, Hs = hex_to_oklch(secondary)
    # Cohesive 3-stop OKLCH gradient: rich anchor -> bright luminous midpoint -> secondary accent
    stop_0 = oklch_to_hex(clamp(Lp * 0.88, 0.32, 0.56), clamp(Cp * 1.04, 0.08, 0.28), (Hp - 6.0) % 360.0)
    mid_L, mid_C, mid_H = _oklch_lerp((Lp, Cp, Hp), (Ls, Cs, Hs), 0.48)
    stop_1 = oklch_to_hex(clamp(mid_L + 0.04, 0.44, 0.72), clamp(max(mid_C, (Cp + Cs) * 0.52), 0.09, 0.26), mid_H)
    stop_2 = secondary

    ink_light = '#1D1D1F'
    ink_dark = '#FFFFFF'
    surface_light = _ensure_surface_contrast(explicit_surface_light or '#FFFFFF', ink_light, is_dark_surface=False, min_contrast=7.0)
    surface_dark = _ensure_surface_contrast(
        explicit_surface_dark or _build_brand_obsidian(primary, ink_dark, min_contrast=7.0),
        ink_dark,
        is_dark_surface=True,
        min_contrast=7.0,
    )

    colors = {
        'primary': primary,
        'secondary': secondary,
        'accent_gradient': [stop_0, stop_1, stop_2],
        'field': '#E9E9E9',
        'surface_light': surface_light,
        'surface_dark': surface_dark,
        'ink_light': ink_light,
        'ink_dark': ink_dark,
    }
    backdrop_defaults = _recommend_backdrop(primary, secondary)
    contrast = {
        'light_ratio': round(contrast_ratio(ink_light, surface_light), 2),
        'dark_ratio': round(contrast_ratio(ink_dark, surface_dark), 2),
        'primary_on_light': round(contrast_ratio(primary, surface_light), 2),
        'primary_on_dark': round(contrast_ratio(primary, surface_dark), 2),
    }
    return {
        'colors': colors,
        'backdrop_defaults': backdrop_defaults,
        'contrast': contrast,
        'ranked_candidates': ranked[:12],
    }
