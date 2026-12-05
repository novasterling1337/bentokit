#!/usr/bin/env python3
"""Smart Brand-Adaptive Style Curator for Apple Bento v4.

Reads brand.json + apple-bento/bezels/manifest.json and analyzes primary, secondary,
and dark surface colors in perceptual OKLCH space plus user prompt / brand signals to curate:
  1. Autonomous template selection (macos, ios, ipados, tvos, visionos, watchos) with anti-clone rotation
  2. Best-matching hardware colorways across every bezel family + complementary iPhone duo pair
  3. Brand-adaptive wallpaper suite (hero style/mood + 2 complementary accent tile bg.backdrop recipes)
  4. Surface effect rotation (light-base and dark-base compose.swift procedural effects using $brand.*)
  5. Per-slot layout variety + peeking, stacking, hovering, and 3D tilt directives guaranteeing
     >= 65% white share and <= 2 non-adjacent dark tiles

usage:
  curate_style.py --brand path/to/brand.json
                  [--prompt "macOS audio synth studio release"]
                  [--template auto|macos|ios|ipados|watchos|tvos|visionos]
                  [--avoid-template watchos,ios]
                  [--write-plan path/to/plan.json]
                  [--json]
"""
import argparse
import copy
import json
import math
import os
import re
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
AB = os.path.normpath(os.path.join(HERE, '..'))
MANIFEST_PATH = os.path.join(AB, 'bezels', 'manifest.json')
TEMPLATES_DIR = os.path.join(AB, 'templates')

sys.path.insert(0, HERE)
from brand_config import load_brand  # noqa: E402
from palette_math import (  # noqa: E402
    clamp,
    hex_to_oklch,
    hue_distance,
    oklch_to_hex,
    parse_color,
    relative_luminance,
)

TEMPLATE_CHOICES = ('macos', 'ios', 'ipados', 'watchos', 'tvos', 'visionos')
CLI_TEMPLATE_CHOICES = ('auto',) + TEMPLATE_CHOICES
FAMILIES_ORDER = (
    'imac',
    'macbook-neo',
    'macbook-air',
    'macbook-pro',
    'ipad',
    'iphone',
    'iphone-duo',
    'studio-display',
)

# Neutral colorway temperature bias: warm neutrals vs cool neutrals vs dark anchors
WARM_NEUTRALS = frozenset({'starlight', 'star-white'})
COOL_NEUTRALS = frozenset({'silver', 'space-gray'})
DARK_NEUTRALS = frozenset({'space-black', 'black', 'midnight', 'dark', 'night-sky'})

# Alias ids excluded from primary picks (kept in manifest only for backwards compatibility)
ALIAS_BEZEL_IDS = frozenset({'iphone-titanium'})

# Template keyword weights for autonomous product-to-grid matching.
# Multi-word phrases and domain cues are matched as case-insensitive word-boundary patterns.
TEMPLATE_SIGNALS = {
    'macos': [
        ('macos', 18.0), ('macbook', 14.0), ('imac', 12.0), ('desktop', 12.0),
        ('mac app', 14.0), ('for mac', 14.0), ('mac', 8.0), ('menubar', 14.0),
        ('menu bar', 14.0), ('notch', 10.0), ('finder', 12.0), ('xcode', 12.0),
        ('audio', 10.0), ('synth', 12.0), ('synthesis', 12.0), ('daw', 12.0),
        ('midi', 10.0), ('audio units', 12.0), ('studio', 8.0), ('ide', 12.0),
        ('developer', 10.0), ('terminal', 12.0), ('cli', 10.0), ('code editor', 12.0),
        ('productivity', 8.0), ('workspace', 7.0), ('utility', 9.0),
    ],
    'ios': [
        ('ios', 18.0), ('iphone', 16.0), ('mobile', 14.0), ('social', 12.0),
        ('companion', 12.0), ('camera', 10.0), ('stories', 10.0), ('reels', 10.0),
        ('feed', 9.0), ('messaging', 11.0), ('messenger', 11.0), ('chat', 8.0),
        ('pocket', 10.0), ('habit', 10.0), ('fitness', 8.0), ('wallet', 9.0),
        ('on the go', 10.0), ('phone', 10.0),
    ],
    'ipados': [
        ('ipados', 18.0), ('ipad', 15.0), ('tablet', 14.0), ('apple pencil', 14.0),
        ('saas', 14.0), ('analytics', 14.0), ('dashboard', 12.0), ('platform', 11.0),
        ('web app', 10.0), ('web', 6.0), ('suite', 12.0), ('multi-app', 14.0),
        ('modular', 8.0), ('metrics', 11.0), ('enterprise', 12.0), ('crm', 12.0),
        ('canvas', 10.0), ('whiteboard', 12.0), ('collaboration', 11.0), ('docs', 9.0),
        ('kanban', 11.0), ('workflow', 8.0), ('reporting', 10.0), ('bi', 10.0),
    ],
    'tvos': [
        ('tvos', 20.0), ('apple tv', 18.0), ('streaming', 16.0), ('stream', 10.0),
        ('4k', 14.0), ('hdr', 12.0), ('cinema', 14.0), ('video', 10.0),
        ('player', 10.0), ('movie', 12.0), ('movies', 12.0), ('film', 10.0),
        ('media', 8.0), ('broadcast', 12.0), ('theater', 12.0), ('episodes', 12.0),
        ('channel', 6.0), ('living room', 14.0), ('tv', 12.0),
    ],
    'visionos': [
        ('visionos', 22.0), ('vision pro', 20.0), ('spatial computing', 18.0),
        ('volumetric', 16.0), ('immersive', 14.0), ('mixed reality', 16.0),
        ('headset', 14.0), ('hologram', 14.0), ('3d scene', 12.0), ('xr', 14.0),
        ('vr', 12.0), ('ar', 10.0), ('spatial', 6.0), ('multi-window', 10.0),
    ],
    'watchos': [
        ('watchos', 22.0), ('apple watch', 20.0), ('wearable', 16.0), ('wrist', 16.0),
        ('complication', 16.0), ('complications', 16.0), ('workout', 12.0),
        ('heart rate', 14.0), ('health tracker', 14.0), ('watch face', 16.0),
    ],
}

TEMPLATE_DESCRIPTIONS = {
    'macos': '15-tile desktop showcase rhythm with twin 6x4 hero flanks, wide control strips, and balanced 3x3 detail squares',
    'ios': '15-tile mobile-first rhythm with 6x5 phone showcase flanks, four 3x4 portrait slots, and crisp companion squares',
    'ipados': '19-tile multi-pane workspace grid with dense modular cards ideal for rich SaaS platforms, analytics, and multi-app suites',
    'tvos': '13-tile widescreen cinema rhythm with oversized 6x5, 6x4, and 5x4 media showcase slots for streaming and video apps',
    'visionos': '19-tile spatial multi-window mosaic balancing medium-wide panels, depth cards, and compact utility tiles',
    'watchos': '15-tile compact vertical pill and dial rhythm reserved for wearable and Apple Watch releases',
}


def load_bezels():
    if not os.path.isfile(MANIFEST_PATH):
        raise SystemExit(f'curate_style: missing bezel manifest at {MANIFEST_PATH}')
    return json.load(open(MANIFEST_PATH))['bezels']


def load_template(name):
    path = os.path.join(TEMPLATES_DIR, f'{name}.json')
    if not os.path.isfile(path):
        raise SystemExit(f'curate_style: unknown template "{name}" (expected {path})')
    return json.load(open(path))


def _parse_avoid_templates(raw):
    if not raw:
        return []
    if isinstance(raw, (list, tuple, set)):
        items = [str(x).strip().lower() for x in raw if str(x).strip()]
    else:
        items = [p.strip().lower() for p in str(raw).split(',') if p.strip()]
    out = []
    for item in items:
        if item not in TEMPLATE_CHOICES:
            raise SystemExit(
                f'curate_style: unknown template "{item}" in --avoid-template '
                f'(valid: {", ".join(TEMPLATE_CHOICES)})'
            )
        if item not in out:
            out.append(item)
    return out


def _match_signal_score(text, signals):
    if not text:
        return 0.0, []
    low = text.lower()
    score = 0.0
    hits = []
    for phrase, weight in signals:
        pat = r'(?<![a-z0-9])' + re.escape(phrase) + r'(?![a-z0-9])'
        if re.search(pat, low):
            score += weight
            hits.append(phrase)
    return score, hits


def choose_template(brand, prompt='', avoid_templates=None, explicit_template=None):
    """Autonomously choose the best Bento template for this brand + user prompt.

    Applies strict penalties to any template in avoid_templates and guards against
    lazily cloning the watchos layout when the product is not a wearable/watch app.
    """
    avoid = _parse_avoid_templates(avoid_templates)

    if explicit_template and explicit_template != 'auto':
        return {
            'selected': explicit_template,
            'mode': 'explicit',
            'avoided': avoid,
            'prompt': prompt or '',
            'rationale': f'Explicitly selected "{explicit_template}" via --template ({TEMPLATE_DESCRIPTIONS[explicit_template]})',
            'matched_signals': [],
            'scores': {explicit_template: 100.0},
        }

    # Build weighted brand metadata corpus
    brand_parts = [
        str(brand.get('name') or ''),
        str(brand.get('tagline') or ''),
        str(brand.get('channel') or ''),
        ' '.join(str(p) for p in (brand.get('proper_nouns') or []) if p),
    ]
    for s_item in ((brand.get('assets') or {}).get('screenshots') or []):
        if isinstance(s_item, str):
            brand_parts.append(os.path.basename(s_item))
        elif isinstance(s_item, dict):
            brand_parts.append(os.path.basename(str(s_item.get('path') or '')))
            brand_parts.append(str(s_item.get('label') or ''))
    brand_text = ' '.join(p for p in brand_parts if p)

    scores = {}
    hits_by_tpl = {}
    prompt_hits_by_tpl = {}

    for tpl in TEMPLATE_CHOICES:
        p_score, p_hits = _match_signal_score(prompt, TEMPLATE_SIGNALS[tpl])
        b_score, b_hits = _match_signal_score(brand_text, TEMPLATE_SIGNALS[tpl])
        # User prompt carries 2.4x authority over passive brand tokens
        total = p_score * 2.4 + b_score * 1.0

        # Small baseline tie-breaker preference for classic Apple keynote grids (never watchos)
        if tpl == 'macos':
            total += 4.0
        elif tpl == 'ipados':
            total += 2.5
        elif tpl == 'ios':
            total += 2.0
        elif tpl == 'tvos':
            total += 1.5
        elif tpl == 'visionos':
            total += 1.0

        # Anti-clone guard: penalize watchos heavily unless explicitly signaled as a watch/wearable product
        if tpl == 'watchos' and p_score == 0.0 and b_score < 16.0:
            total -= 28.0

        # Strict penalty for any template in --avoid-template
        if tpl in avoid:
            total -= 1000.0

        scores[tpl] = round(total, 2)
        prompt_hits_by_tpl[tpl] = p_hits
        merged = []
        for h in p_hits + b_hits:
            if h not in merged:
                merged.append(h)
        hits_by_tpl[tpl] = merged

    # Pick highest-scoring template (deterministic tie-break via TEMPLATE_CHOICES order)
    ranked = sorted(TEMPLATE_CHOICES, key=lambda t: (-scores[t], TEMPLATE_CHOICES.index(t)))
    chosen = ranked[0]
    runner_up = ranked[1] if len(ranked) > 1 else None
    matched = hits_by_tpl[chosen]

    if matched:
        sig_str = ', '.join(matched[:6])
        rationale = (
            f'Selected "{chosen}" (score {scores[chosen]:.1f}) from signals [{sig_str}]: '
            f'{TEMPLATE_DESCRIPTIONS[chosen]}'
        )
    else:
        rationale = (
            f'Selected "{chosen}" (score {scores[chosen]:.1f}) as balanced default showcase grid '
            f'(non-watchos anti-clone guard active): {TEMPLATE_DESCRIPTIONS[chosen]}'
        )
    if avoid:
        rationale += f' (avoided: {", ".join(avoid)})'

    return {
        'selected': chosen,
        'mode': 'autonomous',
        'avoided': avoid,
        'prompt': prompt or '',
        'runner_up': runner_up,
        'matched_signals': matched,
        'rationale': rationale,
        'scores': {t: scores[t] for t in ranked},
    }


def describe_brand_tone(primary_hex, secondary_hex, surface_dark_hex):
    """Analyze brand OKLCH character (hue band, temperature, chroma energy, dark surface gravity)."""
    Lp, Cp, Hp = hex_to_oklch(primary_hex)
    Ls, Cs, Hs = hex_to_oklch(secondary_hex)
    Ld, Cd, Hd = hex_to_oklch(surface_dark_hex)

    if Cp < 0.042:
        temperature = 'neutral'
        hue_family = 'monochrome'
    elif Hp < 35.0 or Hp >= 335.0:
        temperature = 'warm'
        hue_family = 'red-coral'
    elif Hp < 68.0:
        temperature = 'warm'
        hue_family = 'orange-terracotta'
    elif Hp < 108.0:
        temperature = 'warm'
        hue_family = 'amber-gold'
    elif Hp < 155.0:
        temperature = 'balanced'
        hue_family = 'green-lime'
    elif Hp < 200.0:
        temperature = 'cool'
        hue_family = 'emerald-teal'
    elif Hp < 255.0:
        temperature = 'cool'
        hue_family = 'azure-blue'
    elif Hp < 300.0:
        temperature = 'cool'
        hue_family = 'indigo-violet'
    else:
        temperature = 'warm'
        hue_family = 'magenta-berry'

    chroma_energy = 'monochrome' if Cp < 0.042 else ('muted' if Cp < 0.11 else 'vivid')
    dark_gravity = 'deep-obsidian' if Ld < 0.20 else 'slate-dark'
    prefers_dark_hardware = (Ld < 0.175 and (Lp < 0.72 or temperature == 'warm'))

    return {
        'primary': {'hex': primary_hex, 'oklch': [round(Lp, 4), round(Cp, 4), round(Hp, 1)]},
        'secondary': {'hex': secondary_hex, 'oklch': [round(Ls, 4), round(Cs, 4), round(Hs, 1)]},
        'surface_dark': {'hex': surface_dark_hex, 'oklch': [round(Ld, 4), round(Cd, 4), round(Hd, 1)]},
        'hue_family': hue_family,
        'temperature': temperature,
        'chroma_energy': chroma_energy,
        'dark_gravity': dark_gravity,
        'prefers_dark_hardware': prefers_dark_hardware,
        'primary_luminance': round(relative_luminance(primary_hex), 4),
    }


def _score_bezel(bezel_id, meta, tone, prefer_orientation='landscape'):
    """Score a single bezel entry against the brand's OKLCH tone. Returns (score, reason)."""
    hx = meta.get('chassis_hex') or '#D2D4D8'
    cw = (meta.get('colorway') or '').lower()
    fam = (meta.get('family') or '').lower()
    cutout = (meta.get('cutout_type') or '').lower()

    Lp, Cp, Hp = tone['primary']['oklch']
    Ls, Cs, Hs = tone['secondary']['oklch']
    Ld, _, _ = tone['surface_dark']['oklch']
    Lb, Cb, Hb = hex_to_oklch(hx)

    is_chromatic = Cb >= 0.032 and cw not in DARK_NEUTRALS and cw not in COOL_NEUTRALS and cw not in WARM_NEUTRALS
    temp = tone['temperature']
    prefers_dark = tone['prefers_dark_hardware']

    score = 0.0
    reason = ''

    w, h = meta.get('size', [1800, 1200])
    if fam == 'ipad':
        if prefer_orientation == 'landscape' and w >= h:
            score += 6.0
        elif prefer_orientation == 'portrait' and h > w:
            score += 6.0
        if bezel_id.startswith('ipad-pro-'):
            score += 2.5
        elif bezel_id.startswith('ipad-air-'):
            score += 1.5
    elif fam == 'macbook-pro':
        if cutout == 'proled':
            score += 8.0
        elif cutout == 'proled-nopill':
            score += 7.0
        else:
            score -= 6.0
    elif fam == 'iphone':
        if bezel_id.startswith('iphone-18-pro-'):
            score += 3.0
        elif bezel_id.startswith('iphone-17-pro-'):
            score += 2.5
    elif fam == 'iphone-duo':
        if bezel_id.endswith('-open'):
            score += 5.0

    if is_chromatic:
        dh_p = hue_distance(Hp, Hb)
        dh_s = hue_distance(Hs, Hb) if Cs >= 0.045 else 180.0
        if Cp < 0.042:
            score += 12.0 - Cb * 120.0
            reason = f'Subtle {cw} tint stays restrained for a monochrome palette'
        elif dh_p <= 46.0:
            hue_score = 92.0 * (1.0 - (dh_p / 76.0))
            sec_bonus = 12.0 * max(0.0, 1.0 - dh_s / 65.0)
            score += hue_score + sec_bonus
            reason = (
                f'Anodized {cw} finish ({hx}, H={Hb:.0f} deg) harmonizes directly with '
                f'brand primary {tone["primary"]["hex"]} (delta-H {dh_p:.0f} deg)'
            )
        elif dh_s <= 32.0 and Cs >= 0.08:
            hue_score = 66.0 * (1.0 - (dh_s / 56.0))
            score += hue_score
            reason = (
                f'Anodized {cw} finish ({hx}, H={Hb:.0f} deg) echoes '
                f'brand secondary {tone["secondary"]["hex"]} (delta-H {dh_s:.0f} deg)'
            )
        else:
            score += 8.0 - min(dh_p, dh_s) * 0.15
            reason = f'Contrasting {cw} accent (delta-H {min(dh_p, dh_s):.0f} deg)'
    else:
        base_neutral = 44.0
        if cw in DARK_NEUTRALS:
            dark_fit = 14.0 if prefers_dark else 7.0
            if cw in ('midnight', 'night-sky') and temp == 'cool':
                dark_fit += 6.0
            elif cw in ('space-black', 'black', 'dark') and Ld < 0.16:
                dark_fit += 6.0
            score += base_neutral + dark_fit
            reason = (
                f'Deep {cw} chassis ({hx}) anchors brand dark surface {tone["surface_dark"]["hex"]} '
                f'and lets vivid {tone["hue_family"]} UI pop'
            )
        elif cw in WARM_NEUTRALS:
            warm_fit = 15.0 if temp == 'warm' else (8.0 if temp == 'balanced' else 4.0)
            score += base_neutral + warm_fit
            reason = (
                f'Warm {cw} aluminum ({hx}) complements {tone["temperature"]} {tone["hue_family"]} '
                f'tones without competing with UI chroma'
            )
        else:
            cool_fit = 15.0 if temp in ('cool', 'neutral') else (11.0 if not prefers_dark else 7.0)
            score += base_neutral + cool_fit
            reason = (
                f'Neutral {cw} anodized chassis ({hx}) frames {tone["hue_family"]} screens '
                f'with clean studio luminance'
            )

    return score, reason


def curate_hardware(bezels, tone):
    """Curate best-matching bezel in every family plus a studio iPhone duo pair."""
    by_family = {fam: [] for fam in FAMILIES_ORDER}
    for bid, meta in sorted(bezels.items()):
        if bid in ALIAS_BEZEL_IDS:
            continue
        fam = meta.get('family')
        if fam in by_family:
            by_family[fam].append((bid, meta))

    picks = {}
    for fam in FAMILIES_ORDER:
        items = by_family.get(fam) or []
        if not items:
            continue
        scored = []
        for bid, meta in items:
            sc, reason = _score_bezel(bid, meta, tone)
            scored.append((sc, bid, meta, reason))
        scored.sort(key=lambda t: (-t[0], t[1]))
        best_sc, best_id, best_meta, best_reason = scored[0]

        entry = {
            'bezel': best_id,
            'label': best_meta['label'],
            'colorway': best_meta.get('colorway', ''),
            'chassis_hex': best_meta.get('chassis_hex', ''),
            'cutout_type': best_meta['cutout_type'],
            'rationale': best_reason,
        }
        if len(scored) > 1:
            for alt_sc, alt_id, alt_meta, _ in scored[1:]:
                if alt_meta.get('colorway') != best_meta.get('colorway'):
                    entry['alternate'] = alt_id
                    break
        if fam == 'iphone-duo':
            cw = best_meta.get('colorway', '')
            closed_id = f'iphone-duo-{cw}-closed'
            open_id = f'iphone-duo-{cw}-open'
            if closed_id in bezels and open_id in bezels:
                entry['open_bezel'] = open_id
                entry['closed_bezel'] = closed_id
        picks[fam] = entry

    # Curate complementary iPhone duo pair [left_rear, right_hero] for bezel.py composite-duo
    iphone_items = by_family.get('iphone', [])
    hero_phone = picks.get('iphone', {}).get('bezel', 'iphone-18-pro-silver')
    hero_meta = bezels.get(hero_phone, {})
    hero_cw = hero_meta.get('colorway', '')
    hero_hex = hero_meta.get('chassis_hex', '#D2D4D8')
    Lh, Ch, _ = hex_to_oklch(hero_hex)

    partner_id = None
    partner_reason = ''
    if Ch >= 0.032 and hero_cw not in DARK_NEUTRALS and hero_cw not in COOL_NEUTRALS:
        want_dark = (Lh >= 0.56) or tone['prefers_dark_hardware']
        preferred_order = (
            ['iphone-18-pro-black', 'iphone-18-pro-silver']
            if want_dark
            else ['iphone-18-pro-silver', 'iphone-18-pro-black']
        )
        for cand in preferred_order:
            if cand in bezels and cand != hero_phone:
                partner_id = cand
                break
        partner_reason = (
            f'Pairs hero {hero_cw} front phone with clean {bezels[partner_id]["colorway"]} '
            f'companion behind it for crisp figure-ground separation in staggered/fan-pair renders'
        )
    else:
        if hero_cw in DARK_NEUTRALS and 'iphone-18-pro-silver' in bezels:
            partner_id = 'iphone-18-pro-silver'
        elif 'iphone-18-pro-black' in bezels and hero_phone != 'iphone-18-pro-black':
            partner_id = 'iphone-18-pro-black'
        else:
            partner_id = iphone_items[0][0] if iphone_items else hero_phone
        partner_reason = (
            f'High-contrast tonal pair ({bezels[partner_id]["colorway"]} rear + {hero_cw} front) '
            f'keeps dual-screen compositions balanced'
        )

    duo_layout = 'staggered' if tone['chroma_energy'] == 'vivid' else 'fan-pair'
    picks['iphone_duo_pair'] = {
        'pair': [partner_id, hero_phone],
        'left_rear': partner_id,
        'right_hero': hero_phone,
        'recommended_layout': duo_layout,
        'rationale': partner_reason,
    }
    return picks


def curate_wallpapers(tone):
    """Curate hero wallpaper style/mood + 2 distinct complementary accent tile bg.backdrop recipes.

    Prefers smooth silky hero wallpapers (aurora, silk, dusk-bloom, sheets) so multi-letter
    Liquid Glass hero wordmarks always read cleanly without busy high-frequency background stripes.
    """
    primary_hex = tone['primary']['hex']
    secondary_hex = tone['secondary']['hex']
    Lp, Cp, Hp = tone['primary']['oklch']
    Ls, Cs, Hs = tone['secondary']['oklch']

    if Cp < 0.045:
        hero_style, hero_mood = 'silk', 'obsidian'
        hero_why = 'Monochrome palette shines on obsidian silk ribbon folds with crisp specular sheen'
    elif 195.0 <= Hp <= 275.0:
        hero_style, hero_mood = 'aurora', 'vivid'
        hero_why = 'Cool blue/indigo hue sings with smooth luminous aurora glass gradients'
    elif 125.0 <= Hp < 195.0:
        hero_style, hero_mood = 'sheets', 'vivid'
        hero_why = 'Emerald/green primary stays clean and airy across smooth layered studio sheets'
    elif 275.0 < Hp <= 345.0:
        hero_style, hero_mood = 'silk', 'vivid'
        hero_why = 'Violet/magenta chroma glides cleanly over silky ribbon gradients behind glass type'
    elif Hp < 68.0 or Hp >= 345.0:
        hero_style, hero_mood = 'dusk-bloom', 'vivid'
        hero_why = 'Warm red/orange/amber primary radiates naturally with smooth dusk-bloom studio warmth'
    else:
        hero_style, hero_mood = 'sheets', 'vivid'
        hero_why = 'Golden/citrus primary stays luminous and calm across smooth translucent sheets'

    deep_partner = oklch_to_hex(
        clamp(Lp * 0.68, 0.24, 0.46),
        clamp(Cp * 1.04, 0.07, 0.24),
        (Hp - 18.0) % 360.0,
    )
    warm_partner = oklch_to_hex(
        clamp(Ls * 0.94, 0.42, 0.72),
        clamp(max(Cs, Cp) * 0.92, 0.08, 0.24),
        (Hs + 24.0) % 360.0,
    )

    # Keep glass-folds strictly as a rare fallback accent (never a primary multi-letter hero wall)
    if tone['temperature'] == 'warm':
        pool = ('studio-horizon', 'silk', 'sheets', 'prism', 'glass-folds')
    elif tone['temperature'] == 'cool':
        pool = ('sheets', 'studio-horizon', 'silk', 'mesh-flow', 'prism')
    else:
        pool = ('silk', 'sheets', 'studio-horizon', 'prism', 'mesh-flow')
    alt_styles = [s for s in pool if s != hero_style][:2]

    accent_tiles = [
        {
            'key': 'accent_deep',
            'role': 'Rich deep-mood accent backdrop for a focal feature tile',
            'bg': {
                'backdrop': {
                    'style': alt_styles[0],
                    'mood': 'deep',
                    'seed': 2,
                    'primary': '$brand.primary',
                    'secondary': deep_partner,
                }
            },
            'resolved_preview': {
                'primary': primary_hex,
                'secondary': deep_partner,
            },
        },
        {
            'key': 'accent_luminous',
            'role': 'Secondary-led studio horizon / silk wall for visual contrast across the grid',
            'bg': {
                'backdrop': {
                    'style': alt_styles[1],
                    'mood': 'obsidian' if tone['prefers_dark_hardware'] else 'light',
                    'seed': 5,
                    'primary': '$brand.secondary',
                    'secondary': warm_partner,
                }
            },
            'resolved_preview': {
                'primary': secondary_hex,
                'secondary': warm_partner,
            },
        },
    ]

    return {
        'hero': {
            'style': hero_style,
            'mood': hero_mood,
            'seed': 1,
            'primary': primary_hex,
            'secondary': secondary_hex,
            'rationale': hero_why,
            'bg': {
                'backdrop': {
                    'style': hero_style,
                    'mood': hero_mood,
                    'seed': 1,
                    'primary': '$brand.primary',
                    'secondary': '$brand.secondary',
                }
            },
        },
        'accent_backdrops': accent_tiles,
    }


def _build_all_effects():
    """Return canonical compose.swift light-base and dark-base procedural surface effect libraries."""
    all_light = {
        'chromatic_mist': {
            'name': 'chromatic_mist',
            'character': 'Silky atmospheric wash along a diagonal axis',
            'bg': {
                'solid': '$brand.surface_light',
                'chromatic_mist': {
                    'color': '$brand.primary',
                    'accent_color': '$brand.secondary',
                    'angle': 135,
                    'softness': 0.68,
                    'opacity': 0.14,
                },
            },
        },
        'caustic_bands': {
            'name': 'caustic_bands',
            'character': 'Delicate Liquid Glass optical caustic light ribbons',
            'bg': {
                'solid': '$brand.surface_light',
                'caustic_bands': {
                    'color': '$brand.primary',
                    'accent_color': '$brand.secondary',
                    'angle': -24,
                    'bands': 3,
                    'curve': 0.18,
                    'opacity': 0.12,
                },
            },
        },
        'glass_ribbons': {
            'name': 'glass_ribbons',
            'character': 'Curved translucent glass sheets with soft specular rims',
            'bg': {
                'solid': '$brand.surface_light',
                'glass_ribbons': {
                    'color': '$brand.primary',
                    'accent_color': '$brand.secondary',
                    'bands': 3,
                    'angle': -20,
                    'curve': 0.22,
                    'sheen': 0.20,
                    'opacity': 0.14,
                    'seed': 2,
                },
            },
        },
        'dot_matrix': {
            'name': 'dot_matrix',
            'character': 'Precision studio micro-dot field with soft radial vignette',
            'bg': {
                'solid': '$brand.surface_light',
                'dot_matrix': {
                    'color': '$brand.primary',
                    'spacing': 26,
                    'dot_radius': 2.4,
                    'opacity': 0.13,
                    'center': [0.5, 0.44],
                    'falloff': 0.44,
                    'inner_clear': 0.14,
                },
            },
        },
        'contour_waves': {
            'name': 'contour_waves',
            'character': 'Topographic / acoustic smooth anti-aliased iso-lines',
            'bg': {
                'solid': '$brand.surface_light',
                'contour_waves': {
                    'color': '$brand.primary',
                    'accent_color': '$brand.secondary',
                    'lines': 8,
                    'frequency': 3.0,
                    'amplitude': 0.32,
                    'width': 1.6,
                    'opacity': 0.13,
                    'angle': -14,
                    'seed': 1,
                },
            },
        },
        'radial_ticks': {
            'name': 'radial_ticks',
            'character': 'Chronograph precision dial hairlines behind icons or gauges',
            'bg': {
                'solid': '$brand.surface_light',
                'radial_ticks': {
                    'color': '$brand.primary',
                    'count': 60,
                    'major_every': 5,
                    'inner_r': 148,
                    'outer_r': 236,
                    'opacity': 0.18,
                    'center': [0.5, 0.42],
                },
            },
        },
        'sonic_arcs': {
            'name': 'sonic_arcs',
            'character': 'Directional bilateral signal arcs radiating from center',
            'bg': {
                'solid': '$brand.surface_light',
                'sonic_arcs': {
                    'color': '$brand.primary',
                    'count': 5,
                    'spacing': 52,
                    'width': 11,
                    'opacity': 0.14,
                    'start': 108,
                    'spread': 40,
                    'bilateral': True,
                },
            },
        },
        'halftone_bloom': {
            'name': 'halftone_bloom',
            'character': 'Variable-radius studio halftone micro-dot bloom',
            'bg': {
                'solid': '$brand.surface_light',
                'halftone_bloom': {
                    'color': '$brand.primary',
                    'spacing': 22,
                    'max_radius': 4.6,
                    'min_radius': 0.8,
                    'opacity': 0.14,
                    'center': [0.5, 0.42],
                    'falloff': 0.46,
                    'inner_clear': 0.12,
                },
            },
        },
        'conic_prism': {
            'name': 'conic_prism',
            'character': 'Smooth angular spectral sweep with soft radial fade',
            'bg': {
                'solid': '$brand.surface_light',
                'conic_prism': {
                    'colors': ['$brand.primary', '$brand.secondary', '$brand.primary'],
                    'center': [0.5, 0.44],
                    'angle': 25,
                    'opacity': 0.13,
                    'inner_r': 0.08,
                    'falloff': 0.50,
                },
            },
        },
        'grid_perspective': {
            'name': 'grid_perspective',
            'character': 'Architectural receding perspective floor grid',
            'bg': {
                'solid': '$brand.surface_light',
                'grid_perspective': {
                    'color': '$brand.primary',
                    'mode': 'perspective',
                    'spacing': 48,
                    'line_width': 1.3,
                    'opacity': 0.12,
                    'horizon_y': 0.34,
                    'fade': 0.48,
                },
            },
        },
    }

    all_dark = {
        'studio_spotlight': {
            'name': 'studio_spotlight',
            'character': 'Elliptical studio key light with subtle floor bounce and fine film grain',
            'bg': {
                'solid': '$brand.surface_dark',
                'studio_spotlight': {
                    'color': '$brand.primary',
                    'accent_color': '$brand.secondary',
                    'center': [0.5, 0.22],
                    'radius_x': 0.65,
                    'radius_y': 0.52,
                    'opacity': 0.26,
                    'floor_bounce': 0.08,
                },
                'film_grain': {
                    'strength': 0.010,
                    'seed': 3,
                },
            },
        },
        'specular_arc': {
            'name': 'specular_arc',
            'character': 'Curved optical horizon lens arc with crisp specular crest and fine film grain',
            'bg': {
                'solid': '$brand.surface_dark',
                'specular_arc': {
                    'color': '$brand.primary',
                    'accent_color': '#FFFFFF',
                    'center': [0.5, 1.15],
                    'radius': 0.88,
                    'thickness': 0.14,
                    'opacity': 0.24,
                    'span': 1.2,
                },
                'film_grain': {
                    'strength': 0.010,
                    'seed': 5,
                },
            },
        },
        'pulse_rings': {
            'name': 'pulse_rings',
            'character': 'Luminous concentric halo rings with soft center glow and fine film grain',
            'bg': {
                'solid': '$brand.surface_dark',
                'pulse_rings': {
                    'color': '$brand.primary',
                    'center': [0.5, 0.44],
                    'count': 5,
                    'spacing': 62,
                    'width': 20,
                    'opacity': 0.22,
                    'start': 90,
                    'glow': 0.24,
                },
                'film_grain': {
                    'strength': 0.010,
                    'seed': 7,
                },
            },
        },
        'radial_glow': {
            'name': 'radial_glow',
            'character': 'Multi-lobe soft Gaussian ambient aura with fine film grain behind dark UI',
            'bg': {
                'solid': '$brand.surface_dark',
                'radial_glow': {
                    'colors': ['$brand.primary', '$brand.secondary'],
                    'centers': [[0.48, 0.40], [0.64, 0.56]],
                    'radii': [0.52, 0.42],
                    'opacity': 0.24,
                },
                'film_grain': {
                    'strength': 0.010,
                    'seed': 9,
                },
            },
        },
    }
    return all_light, all_dark


def curate_surface_effects(tone):
    """Curate brand-harmonized light-base and dark-base compose.swift procedural surface effects."""
    temp = tone['temperature']
    hue_fam = tone['hue_family']
    all_light, all_dark = _build_all_effects()

    if temp == 'warm':
        light_keys = ['chromatic_mist', 'caustic_bands', 'halftone_bloom', 'glass_ribbons', 'sonic_arcs']
        dark_keys = ['studio_spotlight', 'specular_arc', 'radial_glow']
    elif hue_fam in ('emerald-teal', 'green-lime'):
        light_keys = ['contour_waves', 'sonic_arcs', 'dot_matrix', 'caustic_bands', 'radial_ticks']
        dark_keys = ['pulse_rings', 'radial_glow', 'studio_spotlight']
    elif hue_fam in ('indigo-violet', 'magenta-berry'):
        light_keys = ['conic_prism', 'glass_ribbons', 'chromatic_mist', 'dot_matrix', 'sonic_arcs']
        dark_keys = ['radial_glow', 'specular_arc', 'studio_spotlight']
    elif temp == 'cool':
        light_keys = ['caustic_bands', 'grid_perspective', 'dot_matrix', 'glass_ribbons', 'sonic_arcs']
        dark_keys = ['studio_spotlight', 'pulse_rings', 'radial_glow']
    else:
        light_keys = ['dot_matrix', 'grid_perspective', 'radial_ticks', 'chromatic_mist', 'sonic_arcs']
        dark_keys = ['studio_spotlight', 'specular_arc', 'pulse_rings']

    return {
        'light_base': [all_light[k] for k in light_keys],
        'dark_base': [all_dark[k] for k in dark_keys],
        'max_effect_tiles': 4,
        'rotation_rule': (
            'Calm Apple Restraint: assign procedural surface effects to at most 3 to 4 focal tiles '
            'across the entire Bento (~20-28% of non-hero tiles), never place identical effects on '
            'edge-adjacent tiles, and leave all other white/dark tiles pure calm solid surfaces.'
        ),
    }


def _slots_adjacent(a, b):
    """Return True if two template slots share a horizontal or vertical grid edge."""
    ac0, ac1 = a['col']
    ar0, ar1 = a['row']
    bc0, bc1 = b['col']
    br0, br1 = b['row']
    horiz_touch = (ac1 == bc0 or bc1 == ac0) and (min(ar1, br1) > max(ar0, br0))
    vert_touch = (ar1 == br0 or br1 == ar0) and (min(ac1, bc1) > max(ac0, bc0))
    return horiz_touch or vert_touch


def _slot_archetype(slot):
    """Classify a template slot into a spatial archetype for peeking/stacking/hovering directives."""
    sc = slot.get('size_class', '')
    c0, c1 = slot['col']
    r0, r1 = slot['row']
    cw, rh = c1 - c0, r1 - r0

    if sc == 'hero':
        return 'hero'
    if sc in ('full-wide', 'big', 'wide-row', 'medium-wide'):
        return 'wide-hardware'
    if sc in ('tall', 'tall-wide', 'tall-narrow'):
        return 'tall-portrait'
    if sc in ('square', 'medium', 'narrow'):
        return 'square-card'
    if sc in ('wide', 'wide-short', 'short', 'small', 'medium-short'):
        return 'wide-feature'
    return 'wide-hardware' if cw >= rh * 1.4 else ('tall-portrait' if rh > cw else 'square-card')


def _preferred_kinds_for_slot(slot, is_dark=False):
    """Return ordered rich v4 layout kinds well-suited to a slot's archetype and surface."""
    arch = _slot_archetype(slot)
    sc = slot.get('size_class', '')
    if arch == 'hero':
        return ['hero']
    if is_dark:
        # Focal dark jewels showcase hovering hardware/UI cards with dual-pass tinted shadows
        if arch in ('wide-hardware', 'wide-feature'):
            return ['render-pair', 'render-stack', 'render-peek', 'spotlight-crop']
        if arch == 'tall-portrait':
            return ['render-peek', 'render-stack', 'spotlight-crop']
        return ['render-stack', 'render-peek', 'spotlight-crop']

    if arch == 'wide-hardware':
        return ['render-peek', 'render-pair', 'spotlight-crop', 'render-stack']
    if arch == 'tall-portrait':
        return ['render-peek', 'staggered-pills', 'render-stack', 'spotlight-crop']
    if arch == 'square-card':
        return ['render-peek', 'render-stack', 'icon-grid', 'spotlight-crop']
    if sc in ('short', 'small'):
        return ['staggered-pills', 'render-beside', 'pill-wall', 'render-pair']
    if arch == 'wide-feature':
        return ['pill-wall', 'render-beside', 'render-pair', 'staggered-pills', 'render-stack']
    return ['render-peek', 'render-beside', 'spotlight-crop']


def _dual_pass_hover_shadow(tinted=True):
    """Canonical compose.swift dual-pass tinted contact shadow for hovering focal jewels."""
    return {
        'y': 18,
        'blur': 44,
        'alpha': 0.34 if tinted else 0.24,
        'color': '$brand.primary' if tinted else '#000000',
        'contact': {
            'y': 5,
            'blur': 12,
            'alpha': 0.42 if tinted else 0.28,
            'color': '#000000',
        },
    }


def _build_slot_directives(slot, kind, surface, hardware, wide_hw_idx, tall_idx, sq_tilt_idx, template_name):
    """Synthesize concrete peeking, stacking, hovering, 3D tilt, and bezel directives for one slot."""
    arch = _slot_archetype(slot)
    c0, c1 = slot['col']
    is_right_flank = c0 >= 14

    if surface == 'hero':
        return {
            'treatment': 'glass-hero-word',
            'label_pos': 'none',
            'shadow': False,
        }

    # Pick rotating wide hardware bezels so sibling wide slots show varied Apple hardware
    if template_name == 'tvos':
        wide_bezels = [
            hardware.get('studio-display', {}).get('bezel'),
            hardware.get('imac', {}).get('bezel'),
            hardware.get('macbook-pro', {}).get('bezel'),
            hardware.get('ipad', {}).get('bezel'),
        ]
    elif template_name == 'ipados':
        wide_bezels = [
            hardware.get('ipad', {}).get('bezel'),
            hardware.get('macbook-pro', {}).get('bezel'),
            hardware.get('imac', {}).get('bezel'),
            hardware.get('studio-display', {}).get('bezel'),
        ]
    else:
        wide_bezels = [
            hardware.get('macbook-pro', {}).get('bezel'),
            hardware.get('imac', {}).get('bezel'),
            hardware.get('macbook-air', {}).get('bezel'),
            hardware.get('studio-display', {}).get('bezel'),
            hardware.get('ipad', {}).get('bezel'),
        ]
    wide_bezels = [b for b in wide_bezels if b]
    picked_wide_bezel = wide_bezels[wide_hw_idx % len(wide_bezels)] if wide_bezels else 'mbp16-proled-black'

    iphone_bezel = hardware.get('iphone', {}).get('bezel', 'iphone-18-pro-silver')
    duo_pair = hardware.get('iphone_duo_pair', {})
    duo_pair_ids = duo_pair.get('pair', ['iphone-18-pro-black', iphone_bezel])
    duo_layout = duo_pair.get('recommended_layout', 'staggered')

    # Focal dark jewel slots (<= 2, non-adjacent): luminous depth + dual-pass tinted contact hover shadow
    if surface == 'dark':
        if kind == 'render-peek':
            if arch == 'tall-portrait':
                return {
                    'treatment': 'dark-jewel-portrait-peek',
                    'peek': 'bottom',
                    'label_pos': 'top',
                    'peek_width_frac': 0.88,
                    'peek_cut': 52,
                    'hover_depth': True,
                    'shadow': _dual_pass_hover_shadow(tinted=True),
                    'recommended_bezel': iphone_bezel,
                    'bg_overlay_hint': 'specular_arc or pulse_rings + film_grain',
                }
            return {
                'treatment': 'dark-jewel-hardware-peek',
                'peek': 'bottom-right',
                'label_pos': 'top',
                'peek_width_frac': 0.94,
                'peek_height_frac': 1.20,
                'peek_cut_x': 56,
                'peek_cut_y': 44,
                'hover_depth': True,
                'shadow': _dual_pass_hover_shadow(tinted=True),
                'recommended_bezel': picked_wide_bezel,
                'bg_overlay_hint': 'studio_spotlight or radial_glow + film_grain',
            }
        if kind == 'render-pair':
            return {
                'treatment': 'dark-jewel-hover-pair',
                'pair_layout': duo_layout,
                'peek': 'bottom',
                'peek_cut': 44,
                'label_pos': 'top',
                'hover_depth': True,
                'shadow': _dual_pass_hover_shadow(tinted=True),
                'tilt3d': {'angle': 'hero-lift', 'sheen': 0.16, 'specular_rim': 0.30, 'shadow': 0.0},
                'recommended_duo_pair': duo_pair_ids,
                'recommended_duo_layout': duo_layout,
                'bg_overlay_hint': 'studio_spotlight / pulse_rings / radial_glow + film_grain',
            }
        if kind == 'render-stack':
            return {
                'treatment': 'dark-jewel-hover-stack',
                'stack_dir': 'up-right',
                'stack_scale_step': 0.07,
                'stack_dx': 46,
                'stack_dy': -34,
                'label_pos': 'bottom',
                'hover_depth': True,
                'shadow': _dual_pass_hover_shadow(tinted=True),
                'tilt3d': {'angle': 'hero-lift', 'sheen': 0.16, 'specular_rim': 0.28, 'shadow': 0.0},
                'bg_overlay_hint': 'studio_spotlight / pulse_rings / radial_glow + film_grain',
            }
        return {
            'treatment': 'dark-jewel-hover-spotlight',
            'peek': 'bottom',
            'peek_cut': 24,
            'width_frac': 0.90,
            'label_pos': 'top',
            'hover_depth': True,
            'shadow': _dual_pass_hover_shadow(tinted=True),
            'tilt3d': {'angle': 'hero-lift', 'sheen': 0.14, 'specular_rim': 0.26, 'shadow': 0.0},
            'bg_overlay_hint': 'studio_spotlight / pulse_rings / radial_glow + film_grain',
        }

    # Accent wallpaper floating tiles
    if surface == 'accent-wall' or kind == 'wall-float':
        return {
            'treatment': 'wallpaper-hover-float',
            'label_pos': 'bottom',
            'hover_depth': True,
            'shadow': _dual_pass_hover_shadow(tinted=False),
            'tilt3d': {'angle': 'float-slight', 'sheen': 0.12, 'specular_rim': 0.18, 'shadow': 0.0},
            'recommended_bezel': picked_wide_bezel if arch == 'wide-hardware' else None,
        }

    # Light-surface slots: tailored by archetype + kind
    if kind == 'render-peek':
        if arch == 'wide-hardware':
            return {
                'treatment': 'wide-hardware-corner-peek',
                'peek': 'bottom-right',
                'label_pos': 'top',
                'shadow': False,
                'peek_width_frac': 0.94,
                'peek_height_frac': 1.20,
                'peek_cut_x': 56,
                'peek_cut_y': 44,
                'recommended_bezel': picked_wide_bezel,
            }
        if arch == 'tall-portrait':
            use_duo = (slot.get('size_class') == 'tall-wide') or (tall_idx % 2 == 1 and template_name == 'ios')
            d = {
                'treatment': 'tall-portrait-hardware-peek',
                'peek': 'bottom',
                'label_pos': 'top',
                'shadow': False,
                'peek_width_frac': 0.88,
                'peek_cut': 52,
                'bg_overlay_hint': 'sonic_arcs',
            }
            if use_duo:
                d['recommended_duo_pair'] = duo_pair_ids
                d['recommended_duo_layout'] = duo_layout
            else:
                d['recommended_bezel'] = iphone_bezel
            return d
        # Square / tall-square UI card: top-right 3D tilted peek!
        tilt_angle = 'right' if (sq_tilt_idx % 2 == 0) else 'hero-lift'
        return {
            'treatment': 'square-3d-corner-peek',
            'peek': 'top-right',
            'label_pos': 'bottom',
            'shadow': False,
            'peek_width_frac': 0.92,
            'peek_height_frac': 1.16,
            'peek_cut_x': 42,
            'peek_cut_y': 36,
            'tilt3d': {
                'angle': tilt_angle,
                'sheen': 0.14,
                'specular_rim': 0.24,
                'shadow': 0.22,
            },
        }

    if kind == 'render-stack':
        return {
            'treatment': 'depth-cascade-stack',
            'stack_dir': 'up-right',
            'stack_scale_step': 0.07,
            'stack_dx': 46,
            'stack_dy': -34,
            'label_pos': 'bottom',
            'hover_depth': True,
            'shadow': {'y': 12, 'blur': 28, 'alpha': 0.16},
        }

    if kind == 'icon-grid':
        return {
            'treatment': 'icon-grid-2x2',
            'cols': 2,
            'grid_shape': '2x2',
            'label_pos': 'bottom',
            'shadow': {'y': 8, 'blur': 20, 'alpha': 0.14},
        }

    if kind == 'staggered-pills':
        return {
            'treatment': 'alternating-edge-pills',
            'shadow': False,
            'peek_bleed': 0.14,
            'pill_width_frac': 0.96,
            'label_pos': 'bottom',
        }

    if kind == 'pill-wall':
        return {
            'treatment': 'multi-row-edge-bleed-pills',
            'rows': 2,
            'peek_bleed': 0.16,
            'shadow': False,
            'label_pos': 'bottom',
        }

    if kind == 'render-beside':
        side = 'left' if is_right_flank else 'right'
        return {
            'treatment': 'edge-peeking-split-feature',
            'visual_side': side,
            'visual_frac': 0.56,
            'peek_edge': True,
            'peek_bleed': 0.12,
            'shadow': False,
            'label_pos': 'right' if side == 'left' else 'left',
        }

    if kind == 'render-pair':
        return {
            'treatment': 'paired-device-showcase',
            'pair_layout': duo_layout,
            'peek': 'bottom',
            'peek_cut': 44,
            'label_pos': 'top',
            'shadow': False,
            'recommended_duo_pair': duo_pair_ids,
            'recommended_duo_layout': duo_layout,
        }

    # spotlight-crop
    return {
        'treatment': 'native-detail-spotlight-crop',
        'peek': 'bottom',
        'peek_cut': 24,
        'width_frac': 0.90,
        'label_pos': 'top',
        'shadow': False,
    }


def curate_layout_plan(template_name, wallpapers, effects, hardware=None):
    """Build a slot-by-slot layout variety & spatial directives plan for any Bento template.

    Guarantees:
      - white_share >= 0.65 across non-hero tiles
      - <= 2 dark tiles and strictly 0 edge-adjacent dark pairs
      - distinct accent wallpapers on non-adjacent tiles
      - zero adjacent duplicate surface effects
      - rich variety across render-peek, render-pair, render-stack, render-beside,
        pill-wall, staggered-pills, icon-grid, spotlight-crop, wall-float
      - explicit peeking, stacking, hovering, 3D tilt, and bezel directives per slot
    """
    hardware = hardware or {}
    tpl = load_template(template_name)
    slots = tpl['slots']
    adj = {s['id']: set() for s in slots}
    for i, sa in enumerate(slots):
        for sb in slots[i + 1:]:
            if _slots_adjacent(sa, sb):
                adj[sa['id']].add(sb['id'])
                adj[sb['id']].add(sa['id'])

    nh_slots = [s for s in slots if s.get('size_class') != 'hero']
    n_nh = len(nh_slots)
    min_white = int(math.ceil(n_nh * 0.65))
    non_white_budget = max(0, n_nh - min_white)

    target_dark = min(2, non_white_budget // 2) if non_white_budget >= 2 else (1 if non_white_budget == 1 else 0)
    target_wall = min(2, non_white_budget - target_dark)

    def slot_area(s):
        return (s['col'][1] - s['col'][0]) * (s['row'][1] - s['row'][0])

    dark_candidates = sorted(
        nh_slots,
        key=lambda s: (
            0 if s.get('size_class') in ('wide', 'full-wide', 'big', 'medium', 'medium-wide', 'wide-short') else 1,
            -slot_area(s),
            s['id'],
        ),
    )
    dark_ids = []
    for cand in dark_candidates:
        if len(dark_ids) >= target_dark:
            break
        cid = cand['id']
        if any(cid in adj[d] for d in dark_ids):
            continue
        if len(dark_ids) == 1:
            first_slot = next(s for s in nh_slots if s['id'] == dark_ids[0])
            if (first_slot['col'][0] < 6 and cand['col'][0] < 6) or (first_slot['col'][0] >= 14 and cand['col'][0] >= 14):
                continue
        dark_ids.append(cid)
    if len(dark_ids) < target_dark:
        for cand in dark_candidates:
            if len(dark_ids) >= target_dark:
                break
            cid = cand['id']
            if cid not in dark_ids and not any(cid in adj[d] for d in dark_ids):
                dark_ids.append(cid)

    wall_candidates = sorted(
        [s for s in nh_slots if s['id'] not in dark_ids],
        key=lambda s: (
            0 if 'wall-float' in (s.get('kinds') or []) else 1,
            0 if s.get('size_class') in ('full-wide', 'big', 'wide-row', 'wide', 'medium-wide') else 1,
            -slot_area(s),
            s['id'],
        ),
    )
    wall_ids = []
    for cand in wall_candidates:
        if len(wall_ids) >= target_wall:
            break
        cid = cand['id']
        if any(cid in adj[w] for w in wall_ids):
            continue
        wall_ids.append(cid)

    target_palette = [
        'render-peek',
        'render-pair',
        'render-stack',
        'render-beside',
        'pill-wall',
        'staggered-pills',
        'icon-grid',
        'spotlight-crop',
        'wall-float',
    ]
    kind_counts = {k: 0 for k in target_palette}
    assigned_kind = {}
    assigned_surface = {}
    assigned_effect = {}

    all_light_lib, all_dark_lib = _build_all_effects()
    light_fx = effects['light_base']
    dark_fx = effects['dark_base']
    accent_walls = wallpapers['accent_backdrops']

    # Calm Apple Restraint Budget: at most 3 to 4 procedural effect tiles total across a 13-19 tile Bento
    max_effect_tiles = 4
    effect_budget = min(max_effect_tiles, max(3 if n_nh >= 12 else 1, int(round(n_nh * 0.25))))
    used_effect_tiles = 0

    for s in slots:
        sid = s['id']
        if s.get('size_class') == 'hero':
            assigned_kind[sid] = 'hero'
            assigned_surface[sid] = 'hero'
            assigned_effect[sid] = f"backdrop:{wallpapers['hero']['style']}"
        elif sid in wall_ids:
            idx = wall_ids.index(sid)
            w_recipe = accent_walls[idx % len(accent_walls)]
            assigned_kind[sid] = 'wall-float'
            kind_counts['wall-float'] += 1
            assigned_surface[sid] = 'accent-wall'
            assigned_effect[sid] = f"backdrop:{w_recipe['bg']['backdrop']['style']} ({w_recipe['key']})"
        elif sid in dark_ids:
            idx = dark_ids.index(sid)
            # Only the primary focal dark tile carries a subtle dark procedural effect;
            # any secondary dark tile stays a calm solid dark surface.
            if idx == 0 and used_effect_tiles < effect_budget:
                if _slot_archetype(s) == 'tall-portrait':
                    assigned_effect[sid] = 'specular_arc'
                else:
                    assigned_effect[sid] = dark_fx[0]['name']
                used_effect_tiles += 1
            else:
                assigned_effect[sid] = 'pure-dark'
            assigned_surface[sid] = 'dark'
        else:
            assigned_surface[sid] = 'white'

    # Assign kinds with balanced diversity across the target v4 layout palette
    dark_kinds_used = set()
    for s in nh_slots:
        sid = s['id']
        if sid in assigned_kind:
            continue
        is_dark = (assigned_surface[sid] == 'dark')
        prefs = _preferred_kinds_for_slot(s, is_dark=is_dark)
        prefs = [k for k in prefs if k != 'wall-float'] or ['render-peek']
        neighbor_kinds = {assigned_kind[n] for n in adj[sid] if n in assigned_kind}

        def rank_kind(k):
            in_target = 0 if k in kind_counts else 1
            cnt = kind_counts.get(k, 99)
            adj_pen = 10 if k in neighbor_kinds else 0
            dark_dup = 8 if (is_dark and k in dark_kinds_used) else 0
            pref_idx = prefs.index(k)
            return (adj_pen + dark_dup, cnt, in_target, pref_idx)

        best_k = min(prefs, key=rank_kind)
        assigned_kind[sid] = best_k
        kind_counts[best_k] = kind_counts.get(best_k, 0) + 1
        if is_dark:
            dark_kinds_used.add(best_k)

    # Calm Apple Restraint: reserve subtle light-base effects for the remaining focal budget only,
    # leaving all other white tiles pure calm solid #FFFFFF surfaces.
    white_slots = [s for s in nh_slots if assigned_surface[s['id']] == 'white']
    for s in white_slots:
        assigned_effect[s['id']] = 'pure-white'

    remaining_fx = max(0, effect_budget - used_effect_tiles)
    fx_cursor = 0

    # Priority 1: at most one tall-portrait hardware peek gets subtle sonic_arcs within the budget
    if remaining_fx > 0:
        for s in white_slots:
            sid = s['id']
            if _slot_archetype(s) == 'tall-portrait' and assigned_kind[sid] == 'render-peek':
                neighbor_fx = {assigned_effect.get(n) for n in adj[sid]}
                if 'sonic_arcs' not in neighbor_fx:
                    assigned_effect[sid] = 'sonic_arcs'
                    used_effect_tiles += 1
                    remaining_fx -= 1
                    break

    # Priority 2: distribute remaining focal light effects evenly across non-adjacent white slots
    if remaining_fx > 0 and white_slots:
        eligible = [s for s in white_slots if assigned_effect[s['id']] == 'pure-white']
        if eligible:
            if remaining_fx == 1:
                pick_indices = [len(eligible) // 2]
            else:
                pick_indices = sorted({
                    int(round(i * (len(eligible) - 1) / max(1, remaining_fx - 1)))
                    for i in range(remaining_fx)
                })
            # Prefer non-adjacent focal slots first, then fall back to remaining eligible slots if needed
            ordered_cands = [eligible[i] for i in pick_indices] + [
                s for idx, s in enumerate(eligible) if idx not in pick_indices
            ]
            for s in ordered_cands:
                if remaining_fx <= 0:
                    break
                sid = s['id']
                if assigned_effect[sid] != 'pure-white':
                    continue
                neighbor_fx = {assigned_effect.get(n) for n in adj[sid]}
                # Avoid clumping procedural effects on adjacent white tiles
                if any(
                    nfx not in (None, 'pure-white', 'pure-dark') and not str(nfx).startswith('backdrop:')
                    for nfx in neighbor_fx
                ):
                    continue
                chosen = None
                for step in range(len(light_fx)):
                    cand_fx = light_fx[(fx_cursor + step) % len(light_fx)]['name']
                    if cand_fx not in neighbor_fx:
                        chosen = cand_fx
                        fx_cursor = (fx_cursor + step + 1) % len(light_fx)
                        break
                if chosen:
                    assigned_effect[sid] = chosen
                    used_effect_tiles += 1
                    remaining_fx -= 1

    # Assemble ordered slot plan with explicit peeking/stacking/hovering/3D tilt directives
    slot_plan = []
    wide_hw_idx = 0
    tall_idx = 0
    sq_tilt_idx = 0
    for s in slots:
        sid = s['id']
        surf = assigned_surface[sid]
        fx_name = assigned_effect[sid]
        kind = assigned_kind[sid]
        arch = _slot_archetype(s)

        directives = _build_slot_directives(
            s, kind, surf, hardware, wide_hw_idx, tall_idx, sq_tilt_idx, template_name
        )
        if fx_name in ('pure-white', 'pure-dark'):
            directives.pop('bg_overlay_hint', None)
        if arch == 'wide-hardware' and surf != 'hero':
            wide_hw_idx += 1
        if arch == 'tall-portrait':
            tall_idx += 1
        if arch == 'square-card' and kind == 'render-peek':
            sq_tilt_idx += 1

        item = {
            'slot': sid,
            'span': s['span'],
            'size_class': s['size_class'],
            'archetype': arch,
            'kind': kind,
            'surface': surf,
            'effect': fx_name,
            'directives': directives,
        }
        if surf == 'white' and fx_name != 'pure-white':
            fx_obj = next((f['bg'] for f in light_fx if f['name'] == fx_name), None)
            if fx_obj is None and fx_name in all_light_lib:
                fx_obj = all_light_lib[fx_name]['bg']
            item['bg_recipe'] = copy.deepcopy(fx_obj) if fx_obj else '$brand.surface_light'
        elif surf == 'white':
            item['bg_recipe'] = '$brand.surface_light'
        elif surf == 'dark' and fx_name == 'pure-dark':
            item['bg_recipe'] = '$brand.surface_dark'
        elif surf == 'dark':
            fx_obj = next((f['bg'] for f in dark_fx if f['name'] == fx_name), None)
            if fx_obj is None and fx_name in all_dark_lib:
                fx_obj = all_dark_lib[fx_name]['bg']
            item['bg_recipe'] = copy.deepcopy(fx_obj)
        elif surf == 'accent-wall':
            idx = wall_ids.index(sid)
            item['bg_recipe'] = copy.deepcopy(accent_walls[idx % len(accent_walls)]['bg'])
        elif surf == 'hero':
            item['bg_recipe'] = copy.deepcopy(wallpapers['hero']['bg'])
        slot_plan.append(item)

    white_count = sum(1 for s in nh_slots if assigned_surface[s['id']] == 'white')
    dark_count = len(dark_ids)
    white_share = white_count / max(1, n_nh)
    dark_adj_pairs = sum(
        1 for i, a in enumerate(dark_ids) for b in dark_ids[i + 1:] if b in adj[a]
    )
    calm_solid_tiles = sum(
        1 for s in nh_slots if assigned_effect[s['id']] in ('pure-white', 'pure-dark')
    )
    procedural_effect_tiles = sum(
        1
        for s in nh_slots
        if assigned_effect[s['id']] not in ('pure-white', 'pure-dark')
        and not str(assigned_effect[s['id']]).startswith('backdrop:')
    )
    backdrop_tiles = len(wall_ids)
    restraint_summary = {
        'max_effect_tiles': max_effect_tiles,
        'calm_solid_tiles': calm_solid_tiles,
        'procedural_effect_tiles': procedural_effect_tiles,
        'backdrop_tiles': backdrop_tiles,
        'non_hero_tiles': n_nh,
        'calm_solid_share': round(calm_solid_tiles / max(1, n_nh), 4),
        'procedural_effect_share': round(procedural_effect_tiles / max(1, n_nh), 4),
    }

    used_kinds = {k: v for k, v in sorted(kind_counts.items()) if v > 0}
    peek_slots = sum(1 for r in slot_plan if r['directives'].get('peek') or r['directives'].get('peek_edge'))
    tilt_slots = sum(1 for r in slot_plan if r['directives'].get('tilt3d'))
    hover_slots = sum(1 for r in slot_plan if r['directives'].get('hover_depth'))

    assert white_share >= 0.65, f'Internal invariant violation: white_share={white_share:.2%}'
    assert dark_count <= 2 and dark_adj_pairs == 0, 'Internal invariant violation: dark tiles'
    assert procedural_effect_tiles <= max_effect_tiles, (
        f'Internal invariant violation: procedural_effect_tiles={procedural_effect_tiles} > {max_effect_tiles}'
    )

    return {
        'template': template_name,
        'restraint_summary': restraint_summary,
        'summary': {
            'total_tiles': len(slots),
            'non_hero_tiles': n_nh,
            'white_tiles': white_count,
            'white_share': round(white_share, 4),
            'accent_wall_tiles': len(wall_ids),
            'dark_tiles': dark_count,
            'dark_adjacent_pairs': dark_adj_pairs,
            'calm_solid_tiles': calm_solid_tiles,
            'procedural_effect_tiles': procedural_effect_tiles,
            'backdrop_tiles': backdrop_tiles,
            'distinct_kinds': len(used_kinds),
            'kind_counts': used_kinds,
            'peeking_slots': peek_slots,
            'tilt3d_slots': tilt_slots,
            'hover_depth_slots': hover_slots,
        },
        'slots': slot_plan,
    }


def curate_brand_style(brand_path, template_name='auto', prompt='', avoid_templates=None):
    brand = load_brand(brand_path)
    bezels = load_bezels()
    colors = brand.get('colors') or {}

    primary_hex = parse_color(colors.get('primary', '#2563EB')) or '#2563EB'
    secondary_hex = parse_color(colors.get('secondary', '#06B6D4')) or '#06B6D4'
    surface_dark_hex = parse_color(colors.get('surface_dark', '#111218')) or '#111218'

    selection = choose_template(
        brand,
        prompt=prompt,
        avoid_templates=avoid_templates,
        explicit_template=template_name,
    )
    chosen_template = selection['selected']

    tone = describe_brand_tone(primary_hex, secondary_hex, surface_dark_hex)
    hardware = curate_hardware(bezels, tone)
    wallpapers = curate_wallpapers(tone)
    effects = curate_surface_effects(tone)
    layout_plan = curate_layout_plan(chosen_template, wallpapers, effects, hardware=hardware)

    return {
        'brand': {
            'name': brand.get('name', 'MyApp'),
            'hero_word': brand.get('hero_word', brand.get('name', 'MyApp')),
            'path': brand.get('_path'),
        },
        'template_selection': selection,
        'color_analysis': tone,
        'hardware': hardware,
        'wallpapers': wallpapers,
        'surface_effects': effects,
        'restraint_summary': layout_plan['restraint_summary'],
        'layout_plan': layout_plan,
    }


def _summarize_directive(d):
    parts = []
    if d.get('peek'):
        parts.append(f"peek={d['peek']}")
    elif d.get('peek_edge'):
        parts.append(f"peek_edge={d.get('visual_side', 'right')}")
    if d.get('stack_dir'):
        parts.append(f"stack={d['stack_dir']}")
    if d.get('grid_shape'):
        parts.append(f"grid={d['grid_shape']}")
    if d.get('tilt3d'):
        parts.append(f"tilt3d={d['tilt3d']['angle']}")
    if d.get('hover_depth'):
        parts.append('hover-shadow')
    if d.get('recommended_bezel'):
        parts.append(f"bezel={d['recommended_bezel']}")
    elif d.get('recommended_duo_pair'):
        parts.append(f"duo={'+'.join(d['recommended_duo_pair'])}")
    return ' | '.join(parts)


def print_human_report(plan):
    b = plan['brand']
    ts = plan['template_selection']
    ca = plan['color_analysis']
    hw = plan['hardware']
    wp = plan['wallpapers']
    fx = plan['surface_effects']
    lp = plan['layout_plan']
    sm = lp['summary']

    print(f"=== Bento Style Curation: {b['name']} ({lp['template']} template, mode={ts['mode']}) ===")
    print(f"Template Choice: {ts['rationale']}")
    if ts.get('prompt'):
        print(f"Prompt: \"{ts['prompt']}\"")
    p_l, p_c, p_h = ca['primary']['oklch']
    s_l, s_c, s_h = ca['secondary']['oklch']
    print(
        f"Palette: primary={ca['primary']['hex']} (OKLCH L={p_l:.2f} C={p_c:.3f} H={p_h:.0f} deg) | "
        f"secondary={ca['secondary']['hex']} (H={s_h:.0f} deg) | "
        f"dark={ca['surface_dark']['hex']}"
    )
    print(
        f"Character: {ca['hue_family']} | temperature={ca['temperature']} | "
        f"chroma={ca['chroma_energy']} | dark_gravity={ca['dark_gravity']}"
    )

    print('\n1. Hardware Colorway Picks')
    for fam in FAMILIES_ORDER:
        if fam not in hw:
            continue
        item = hw[fam]
        alt = f" (alt: {item['alternate']})" if item.get('alternate') else ''
        print(f"  {fam:15s} -> {item['bezel']:30s} [{item['colorway']} {item['chassis_hex']}]{alt}")
        print(f"                     {item['rationale']}")
    duo = hw.get('iphone_duo_pair')
    if duo:
        print(
            f"  {'iphone-duo-pair':15s} -> {duo['pair'][0]} + {duo['pair'][1]} "
            f"(layout={duo['recommended_layout']})"
        )
        print(f"                     {duo['rationale']}")

    print('\n2. Brand-Adaptive Wallpaper Suite')
    h = wp['hero']
    print(f"  hero            -> style={h['style']} mood={h['mood']} seed={h['seed']}")
    print(f"                     {h['rationale']}")
    for acc in wp['accent_backdrops']:
        bd = acc['bg']['backdrop']
        pv = acc['resolved_preview']
        print(
            f"  {acc['key']:15s} -> style={bd['style']} mood={bd['mood']} seed={bd['seed']} "
            f"({pv['primary']} -> {pv['secondary']})"
        )

    print('\n3. Surface Effect Rotation (compose.swift)')
    print('  Light-base: ' + ', '.join(item['name'] for item in fx['light_base']))
    print('  Dark-base : ' + ', '.join(item['name'] for item in fx['dark_base']))

    rs = lp.get('restraint_summary') or plan.get('restraint_summary') or {}
    print(
        f"\n4. Layout Variety & Calm Restraint ({lp['template']}: {sm['white_tiles']}/{sm['non_hero_tiles']} white "
        f"= {sm['white_share']:.0%}, {sm['dark_tiles']} dark [adj={sm['dark_adjacent_pairs']}], "
        f"{sm['accent_wall_tiles']} accent walls, {rs.get('calm_solid_tiles', 0)} calm solid, "
        f"{rs.get('procedural_effect_tiles', 0)}/{rs.get('max_effect_tiles', 4)} procedural effects, "
        f"{sm['distinct_kinds']} kinds, peek={sm['peeking_slots']}, tilt3d={sm['tilt3d_slots']}, hover={sm['hover_depth_slots']})"
    )
    for row in lp['slots']:
        d_str = _summarize_directive(row['directives'])
        extra = f"  [{d_str}]" if d_str else ''
        print(
            f"  {row['slot']:5s} ({row['span']:3s} {row['size_class']:11s}) "
            f"{row['kind']:16s}  surface={row['surface']:11s}  effect={row['effect']}{extra}"
        )


def main():
    ap = argparse.ArgumentParser(
        description='Autonomously curate template, hardware colorways, wallpapers, effects, and spatial slot directives'
    )
    ap.add_argument('--brand', required=True, help='Path to brand.json')
    ap.add_argument(
        '--template',
        default='auto',
        choices=CLI_TEMPLATE_CHOICES,
        help='Target Bento template or "auto" for autonomous selection (default: auto)',
    )
    ap.add_argument(
        '--prompt',
        default='',
        help='Optional user description of the bento/product (e.g. "macOS audio synth studio release")',
    )
    ap.add_argument(
        '--avoid-template',
        default='',
        help='Comma-separated templates to avoid for anti-clone rotation (e.g. watchos,ios)',
    )
    ap.add_argument(
        '--write-plan',
        default='',
        help='Optional output path to write the full curated JSON plan',
    )
    ap.add_argument('--json', action='store_true', help='Emit machine-readable JSON output to stdout')
    a = ap.parse_args()

    plan = curate_brand_style(
        a.brand,
        template_name=a.template,
        prompt=a.prompt,
        avoid_templates=a.avoid_template,
    )

    if a.write_plan:
        out_path = os.path.abspath(os.path.expanduser(a.write_plan))
        out_dir = os.path.dirname(out_path)
        if out_dir:
            os.makedirs(out_dir, exist_ok=True)
        with open(out_path, 'w', encoding='utf-8') as f:
            json.dump(plan, f, indent=2)
            f.write('\n')

    if a.json:
        print(json.dumps(plan, indent=2))
    else:
        print_human_report(plan)
        if a.write_plan:
            print(f'\nWrote curated plan JSON -> {os.path.abspath(os.path.expanduser(a.write_plan))}')


if __name__ == '__main__':
    main()
