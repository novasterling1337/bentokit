#!/usr/bin/env python3
"""4-panel social carousel v3 (X / Threads / Instagram): compose the 4800 x 1500 canvas with bin/compose,
slice into four 1200 x 1500 panels, and write strip and 390 pt phone swipe previews.

usage: carousel.py layout-carousel.json OUT_DIR [--brand brand.json] [--title "MyApp 2.0"] [--handle "@myapp"] [--no-compose]"""
import argparse
import json
import os
import shutil
import subprocess
import sys

from PIL import Image, ImageDraw, ImageFont

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
from brand_config import ensure_compiled, load_brand  # noqa: E402

AB = os.path.normpath(os.path.join(HERE, '..'))
COMPOSE = os.path.join(AB, 'bin', 'compose')
FONT = '/Library/Fonts/SF-Pro-Display-Medium.otf'
PANEL_W, PANEL_H, PANELS = 1200, 1500, 4


def compose(layout_path, out_png, manifest=None, guides=None, layers=None):
    ensure_compiled(AB, ['compose'])
    cmd = [COMPOSE, layout_path, out_png]
    for flag, val in (('--manifest', manifest), ('--guides', guides), ('--layers', layers)):
        if val:
            cmd += [flag, val]
    r = subprocess.run(cmd, capture_output=True, text=True)
    if r.returncode != 0:
        sys.stderr.write(r.stdout + r.stderr)
        raise SystemExit(f'compose failed ({r.returncode})')
    return r.stdout + r.stderr


def slice_panels(canvas, out_dir=None):
    im = canvas if isinstance(canvas, Image.Image) else Image.open(canvas)
    im = im.convert('RGB')
    pw = im.width // PANELS
    panels = [im.crop((i * pw, 0, (i + 1) * pw, im.height)) for i in range(PANELS)]
    if out_dir:
        for i, p in enumerate(panels):
            p.save(os.path.join(out_dir, f'panel-{i + 1}.png'), optimize=True)
    return panels


def strip_preview(panels, path, gap=6, panel_w=800):
    pw, ph = panel_w, round(panel_w * panels[0].height / panels[0].width)
    out = Image.new('RGB', (len(panels) * pw + (len(panels) + 1) * gap, ph + 2 * gap), (12, 12, 14))
    for i, p in enumerate(panels):
        out.paste(p.resize((pw, ph), Image.LANCZOS), (gap + i * (pw + gap), gap))
    out.save(path)
    return path


def phone_preview(panels, path, title='MyApp', handle='@myapp', label_px=52, scale=2):
    vp_w, vp_h, card_w, gap, top = 390, 560, 340, 8, 70
    card_h = round(card_w * panels[0].height / panels[0].width)
    S = scale
    pad = 24
    n = len(panels) - 1
    out = Image.new('RGB', ((n * vp_w + (n + 1) * pad) * S, (vp_h + 2 * pad + 30) * S), (24, 24, 28))
    d = ImageDraw.Draw(out)
    try:
        f = ImageFont.truetype(FONT, 13 * S)
        fs = ImageFont.truetype(FONT, 11 * S)
    except OSError:
        f = fs = ImageFont.load_default()
    pt = label_px * card_w / panels[0].width
    for i in range(n):
        ox, oy = (pad + i * (vp_w + pad)) * S, (pad + 22) * S
        d.text((ox, (pad - 2) * S), f'panel {i + 1}, panel {i + 2} peeking', fill=(200, 200, 206), font=fs)
        d.rounded_rectangle([ox, oy, ox + vp_w * S, oy + vp_h * S], radius=34 * S, fill=(0, 0, 0),
                            outline=(60, 60, 68), width=2 * S)
        d.text((ox + 18 * S, oy + 18 * S), handle, fill=(242, 242, 247), font=f)
        d.text((ox + 18 * S, oy + 38 * S), title, fill=(160, 160, 168), font=fs)
        cx, cy = ox + 14 * S, oy + top * S
        cur = panels[i].resize((card_w * S, card_h * S), Image.LANCZOS)
        nxt = panels[i + 1].resize((card_w * S, card_h * S), Image.LANCZOS)
        peek = vp_w - 14 - card_w - gap
        mask = Image.new('L', cur.size, 0)
        ImageDraw.Draw(mask).rounded_rectangle([0, 0, cur.width - 1, cur.height - 1], radius=14 * S, fill=255)
        out.paste(cur, (cx, cy), mask)
        pm = mask.crop((0, 0, peek * S, card_h * S))
        out.paste(nxt.crop((0, 0, peek * S, card_h * S)), (cx + (card_w + gap) * S, cy), pm)
        d.text((ox + 18 * S, cy + (card_h + 12) * S), f'label {label_px} px = {pt:.1f} pt on this phone',
               fill=(160, 160, 168), font=fs)
    out.save(path)
    return path


def compose_and_slice(layout, out_dir, name='carousel', title='MyApp', handle='@myapp', compose_canvas=True):
    os.makedirs(out_dir, exist_ok=True)
    rev = os.path.join(out_dir, 'review')
    os.makedirs(rev, exist_ok=True)
    if isinstance(layout, dict):
        lp = os.path.join(out_dir, 'layout-carousel.json')
        with open(lp, 'w') as f:
            json.dump(layout, f, indent=1)
        L = layout
    else:
        lp = layout
        L = json.load(open(lp))
        if os.path.dirname(os.path.abspath(lp)) != os.path.abspath(out_dir):
            shutil.copy(lp, os.path.join(out_dir, os.path.basename(lp)))
    W, H = L['canvas']['w'], L['canvas']['h']
    canvas = os.path.join(out_dir, f'{name}-canvas-{W}x{H}.png')
    manifest = os.path.join(out_dir, 'manifest.json')
    guides = os.path.join(rev, f'guides-{W}x{H}.png')
    if compose_canvas:
        compose(lp, canvas, manifest=manifest, guides=guides)
    im = Image.open(canvas).convert('RGB')
    panels = slice_panels(im, out_dir)
    lpx = L.get('defaults', {}).get('label_px', 52)
    return {
        'canvas': canvas,
        'panels': [os.path.join(out_dir, f'panel-{i + 1}.png') for i in range(PANELS)],
        'strip': strip_preview(panels, os.path.join(rev, 'strip.png')),
        'phone': phone_preview(panels, os.path.join(rev, 'phone.png'), title=title, handle=handle, label_px=lpx),
        'manifest': manifest,
        'guides': guides,
    }


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument('layout')
    ap.add_argument('out_dir')
    ap.add_argument('--brand')
    ap.add_argument('--name', default='carousel')
    ap.add_argument('--title')
    ap.add_argument('--handle')
    ap.add_argument('--no-compose', action='store_true')
    a = ap.parse_args()
    brand = load_brand(a.brand) if a.brand else load_brand()
    title = a.title or f"{brand.get('name', 'MyApp')} {brand.get('version', '')}".strip()
    handle = a.handle or brand.get('social_handle', '@myapp')
    r = compose_and_slice(a.layout, a.out_dir, a.name, title, handle, not a.no_compose)
    for k, v in r.items():
        print(f'{k}: {v}')


if __name__ == '__main__':
    main()
