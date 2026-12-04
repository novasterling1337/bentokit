#!/usr/bin/env python3
"""Review pack for a composed Bento or carousel: 100 % tile crops, 1600w downsample + 200 % label legibility sheet,
guides overlay, lint report, carousel phone/strip previews, and optional side-by-side comparison.

usage: review_pack.py out.png layout.json [--brand brand.json] [--manifest m.json] [--guides g.png]
                      [--ref path1.png,path2.png] [--carousel] [--out DIR] [--title "MyApp 2.0"]"""
import argparse
import json
import os
import shutil
import subprocess
import sys

from PIL import Image, ImageDraw, ImageFont

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
from brand_config import load_brand  # noqa: E402

FONT = '/Library/Fonts/SF-Pro-Display-Medium.otf'


def font(px):
    try:
        return ImageFont.truetype(FONT, px)
    except OSError:
        return ImageFont.load_default()


def caption(im, text, px=26):
    out = Image.new('RGB', (im.width, im.height + px + 18), (255, 255, 255))
    out.paste(im, (0, px + 18))
    ImageDraw.Draw(out).text((6, 6), text, fill=(60, 60, 64), font=font(px))
    return out


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument('image')
    ap.add_argument('layout')
    ap.add_argument('--brand')
    ap.add_argument('--manifest')
    ap.add_argument('--guides')
    ap.add_argument('--ref', default='', help='Optional comma-separated reference image paths for side-by-side comparison')
    ap.add_argument('--carousel', action='store_true', default=None)
    ap.add_argument('--out')
    ap.add_argument('--title')
    a = ap.parse_args()

    brand = load_brand(a.brand) if a.brand else load_brand()
    title = a.title or f"{brand.get('name', 'MyApp')} {brand.get('version', '')}".strip()
    handle = brand.get('social_handle', '@myapp')

    im = Image.open(a.image).convert('RGB')
    L = json.load(open(a.layout))
    W, H = im.size
    carousel = a.carousel if a.carousel is not None else (W, H) == (4800, 1500)
    out = a.out or os.path.join(os.path.dirname(os.path.abspath(a.image)), 'review')
    os.makedirs(os.path.join(out, 'tiles'), exist_ok=True)
    files = []

    def add(path, what):
        files.append((os.path.relpath(path, out), what))

    # Every tile at 100 %
    for t in L['tiles']:
        x, y, w, h = [int(round(v)) for v in t['rect']]
        p = os.path.join(out, 'tiles', f'{t["id"]}-100.png')
        im.crop((x, y, x + w, y + h)).save(p)
    add(os.path.join(out, 'tiles'), f'{len(L["tiles"])} tiles at 100 %: inspect crispness, shadows, text crops, and subject fill')

    # Optional side-by-side comparison against local reference slides
    refs = [os.path.expanduser(p.strip()) for p in a.ref.split(',') if p.strip() and os.path.exists(os.path.expanduser(p.strip()))]
    if refs:
        ours_w = round(W * 0.5) if carousel else 1920
        ours = im.resize((ours_w, round(H * ours_w / W)), Image.LANCZOS)
        panes = [caption(ours, f'ours {W}x{H}')]
        for rp in refs:
            rim = Image.open(rp).convert('RGB')
            panes.append(caption(rim.resize((1920, round(1920 * rim.height / rim.width)), Image.LANCZOS), os.path.basename(rp)))
        sw = max(p.width for p in panes)
        sbs = Image.new('RGB', (sw, sum(p.height for p in panes) + 30 * (len(panes) - 1)), (255, 255, 255))
        yy = 0
        for p_ in panes:
            sbs.paste(p_, (0, yy))
            yy += p_.height + 30
        p = os.path.join(out, 'side-by-side.png')
        sbs.save(p)
        add(p, 'side-by-side comparison against local reference slides')

    # 1600w downsample + 200% label sheet
    ds = im.resize((1600, round(H * 1600 / W)), Image.LANCZOS)
    p = os.path.join(out, 'downsample-1600.png')
    ds.save(p)
    add(p, 'whole image at 1600 wide (typical web/social display size)')

    k = 1600 / W
    inks = {}
    if a.manifest and os.path.exists(a.manifest):
        for mt in json.load(open(a.manifest)).get('tiles', []):
            inks[mt['id']] = [i for i in mt.get('text', []) if i.get('key') == 'label']
    crops = []
    lp = L.get('defaults', {}).get('label_px', 48)
    for t in L['tiles']:
        if not t.get('label'):
            continue
        x, y, w, h = t['rect']
        if inks.get(t['id']):
            ix, iy, iw, ih = inks[t['id']][0]['ink']
            box = (x + ix - 10, y + iy - 10, x + ix + iw + 10, y + iy + ih + 14)
        else:
            pos = t['label'].get('pos', 'bottom') if isinstance(t['label'], dict) else 'bottom'
            band = lp * 2.2
            box = (x, y + h - band, x + w, y + h) if pos == 'bottom' else (x, y, x + w, y + band) if pos == 'top' else \
                (x, y + h / 2 - band / 2, x + w, y + h / 2 + band / 2)
        c = ds.crop(tuple(int(round(v * k)) for v in box))
        crops.append(c.resize((c.width * 2, c.height * 2), Image.NEAREST))
    if crops:
        cw = max(c.width for c in crops)
        sheet = Image.new('RGB', (cw, sum(c.height + 8 for c in crops)), (255, 255, 255))
        yy = 0
        for c in crops:
            sheet.paste(c, (0, yy))
            yy += c.height + 8
        p = os.path.join(out, 'downsample-1600-labels.png')
        sheet.save(p)
        add(p, f'every label from the 1600 downsample at 200 %: {lp:g} px at {W} -> {lp * k:.1f} px')

    if carousel:
        from carousel import phone_preview, slice_panels, strip_preview
        panels = slice_panels(im)
        p = strip_preview(panels, os.path.join(out, 'strip.png'))
        add(p, 'four carousel panels in post order')
        p = phone_preview(panels, os.path.join(out, 'phone.png'), title=title, handle=handle, label_px=lp)
        add(p, '390 pt phone swipe feeds with the next panel peeking')

    if a.guides and os.path.exists(a.guides):
        p = os.path.join(out, 'guides.png')
        shutil.copy(a.guides, p)
        add(p, 'bin/compose guides: tile bounds and text ink boxes')

    lint_cmd = [sys.executable, os.path.join(HERE, 'lint.py'), a.layout]
    if a.brand:
        lint_cmd += ['--brand', a.brand]
    if carousel:
        lint_cmd += ['--carousel']
    if a.manifest and os.path.exists(a.manifest):
        lint_cmd += ['--manifest', a.manifest]
    r = subprocess.run(lint_cmd, capture_output=True, text=True)
    p = os.path.join(out, 'lint.txt')
    open(p, 'w').write(r.stdout + r.stderr)
    add(p, f'lint (exit {r.returncode}): {r.stdout.count(chr(10) + "  ")} finding(s)')

    with open(os.path.join(out, 'index.md'), 'w') as fidx:
        fidx.write(f'# Review pack: {os.path.basename(a.image)}\n\n{W} x {H}, {len(L["tiles"])} tiles, '
                   f'layout `{os.path.basename(a.layout)}`.\n\n')
        for rel, what in files:
            fidx.write(f'- `{rel}`: {what}\n')
        fidx.write('\nInspect every 100 % tile crop and the 400 % hero glass proof before shipping.\n')
    print(f'review pack: {out}/index.md ({len(files)} entries), lint exit {r.returncode}')


if __name__ == '__main__':
    main()
