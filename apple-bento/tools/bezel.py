#!/usr/bin/env python3
"""Photorealistic hardware bezel compositor with strict cutout-type matching.

Composites ANY real app screenshot into a bundled transparent-screen Apple hardware bezel
(MacBook Pro ProLED, MacBook Pro Notch, MacBook Neo, MacBook Air, Studio Display XDR,
iMac, iPhone Pro), optionally applying crisp 3D studio tilt via bin/tilt3d.

Fails closed when a screenshot's cutout type mismatches the target bezel
(e.g., placing a notchless/proled screenshot inside a physical-notch MacBook bezel).

usage:
  bezel.py list
  bezel.py composite <screen.png> <out.png>
                     --bezel mbp16-proled-black-nopill
                     [--screenshot-cutout proled-nopill|proled|notch|notchless|dynamic-island]
                     [--tilt none|left|right|hero-back]
                     [--width 1800] [--pad 24]
"""
import argparse
import json
import os
import subprocess
import sys
import tempfile

from PIL import Image, ImageDraw

HERE = os.path.dirname(os.path.abspath(__file__))
AB = os.path.normpath(os.path.join(HERE, '..'))
BEZELS_DIR = os.path.join(AB, 'bezels')
MANIFEST_PATH = os.path.join(BEZELS_DIR, 'manifest.json')

# Strict hardware <-> screenshot cutout compatibility table (fail closed on mismatch!)
COMPATIBLE_CUTOUTS = {
    'proled': {'proled', 'notchless'},
    'proled-nopill': {'proled-nopill', 'proled', 'notchless'},
    'notch': {'notch'},
    'notchless': {'notchless', 'proled-nopill'},
    'dynamic-island': {'dynamic-island'},
}


def load_manifest():
    if not os.path.isfile(MANIFEST_PATH):
        raise SystemExit(f'bezel: missing bezel manifest at {MANIFEST_PATH}')
    return json.load(open(MANIFEST_PATH))['bezels']


def composite_bezel(screen_path, out_png, bezel_name, screenshot_cutout=None,
                    tilt='none', target_width=0, pad=24, anchor='top', fit='auto'):
    bezels = load_manifest()
    if bezel_name not in bezels:
        raise SystemExit(f'bezel: unknown bezel "{bezel_name}". Available: {", ".join(sorted(bezels))}')
    meta = bezels[bezel_name]
    bezel_cutout = meta['cutout_type']

    if screenshot_cutout:
        allowed = COMPATIBLE_CUTOUTS.get(bezel_cutout, {bezel_cutout})
        if screenshot_cutout not in allowed:
            raise SystemExit(
                f'bezel: CUTOUT MISMATCH! Screenshot cutout "{screenshot_cutout}" does not match '
                f'bezel "{bezel_name}" (cutout_type="{bezel_cutout}", allowed={sorted(allowed)}). '
                f'Pick a matching hardware bezel (proled / notch / notchless / dynamic-island).'
            )

    bezel_img = Image.open(os.path.join(BEZELS_DIR, meta['file'])).convert('RGBA')
    scr = Image.open(screen_path).convert('RGBA')
    sx, sy, sw, sh = meta['screen_rect']
    radius = int(meta.get('corner_radius', 12))

    # Bleed 3 px under the opaque bezel inner edge so corners never show even a 1 px hairline seam
    bleed = 3
    bx = max(0, sx - bleed)
    by = max(0, sy - bleed)
    bw = min(bezel_img.width - bx, sw + 2 * bleed)
    bh = min(bezel_img.height - by, sh + 2 * bleed)

    # Aspect-fit screenshot cleanly into the screen opening.
    # In 'auto' mode, if a macOS desktop capture (e.g. 16:10 = 1.60 AR) is slightly wider than a
    # MacBook Pro 16" opening (1.546 AR, <= 8% delta), fit width-first so the left Apple/app icon
    # and right menu-bar clock are NEVER cropped off, extending the bottom edge seamlessly if needed.
    scr_ar = scr.width / scr.height
    hole_ar = bw / bh
    if fit == 'width' or (fit == 'auto' and anchor == 'top' and 1.0 < scr_ar / hole_ar <= 1.08):
        dw = bw
        dh = round(bw / scr_ar)
        scr_fit = scr.resize((dw, dh), Image.LANCZOS)
        if dh >= bh:
            scr_crop = scr_fit.crop((0, 0, bw, bh))
        else:
            scr_crop = Image.new('RGBA', (bw, bh), (0, 0, 0, 255))
            scr_crop.paste(scr_fit, (0, 0))
            last_row = scr_fit.crop((0, dh - 1, bw, dh))
            for y_fill in range(dh, bh):
                scr_crop.paste(last_row, (0, y_fill))
    else:
        scale = max(bw / scr.width, bh / scr.height)
        dw = round(scr.width * scale)
        dh = round(scr.height * scale)
        scr_fit = scr.resize((dw, dh), Image.LANCZOS)
        cx = (dw - bw) // 2
        cy = 0 if anchor == 'top' else (dh - bh) // 2
        scr_crop = scr_fit.crop((cx, cy, cx + bw, cy + bh))

    # Continuous rounded screen mask (slightly larger than cutout, cleanly masked by bezel overlay)
    smask = Image.new('L', (bw, bh), 0)
    ImageDraw.Draw(smask).rounded_rectangle((0, 0, bw - 1, bh - 1), radius=max(4, radius), fill=255)

    canvas = Image.new('RGBA', bezel_img.size, (0, 0, 0, 0))
    canvas.paste(scr_crop, (bx, by), smask)
    # Composite photorealistic bezel hardware OVER the screen glass
    canvas = Image.alpha_composite(canvas, bezel_img)

    # Trim outer transparent margin cleanly and add guaranteed clean alpha=0 pad ring
    bb = canvas.getbbox()
    if bb:
        canvas = canvas.crop(bb)

    if target_width and target_width < canvas.width:
        th = round(canvas.height * target_width / canvas.width)
        canvas = canvas.resize((target_width, th), Image.LANCZOS)

    out_dir = os.path.dirname(os.path.abspath(out_png))
    os.makedirs(out_dir, exist_ok=True)

    if tilt and tilt != 'none':
        with tempfile.NamedTemporaryFile(suffix='.png', delete=False) as tf:
            tmp_path = tf.name
        try:
            canvas.save(tmp_path)
            tilt_bin = os.path.join(AB, 'bin', 'tilt3d')
            subprocess.run([
                tilt_bin, tmp_path, os.path.abspath(out_png),
                '--angle', tilt, '--radius', '0', '--sheen', '0.0', '--shadow', '0.18',
                '--pad', str(max(48, pad)),
            ], check=True)
        finally:
            if os.path.exists(tmp_path):
                os.remove(tmp_path)
    else:
        final = Image.new('RGBA', (canvas.width + 2 * pad, canvas.height + 2 * pad), (0, 0, 0, 0))
        final.paste(canvas, (pad, pad), canvas)
        final.save(out_png)

    im_out = Image.open(out_png)
    print(f'bezel: wrote {out_png} {im_out.width}x{im_out.height} (bezel={bezel_name}, cutout={bezel_cutout}, tilt={tilt})')


def main():
    ap = argparse.ArgumentParser(description='Composite real screenshots into bundled photorealistic Apple hardware bezels')
    sub = ap.add_subparsers(dest='cmd', required=True)

    sub.add_parser('list', help='List all bundled hardware bezels and their cutout types')

    p_c = sub.add_parser('composite', help='Composite a screenshot into a hardware bezel')
    p_c.add_argument('screen', help='Path to real screenshot PNG/WEBP')
    p_c.add_argument('out', help='Output transparent RGBA PNG')
    p_c.add_argument('--bezel', required=True, help='Bezel key from bezels/manifest.json')
    p_c.add_argument('--screenshot-cutout', default='',
                     choices=['', 'proled', 'proled-nopill', 'notch', 'notchless', 'dynamic-island'],
                     help='Cutout type of the input screenshot (verified against bezel cutout_type)')
    p_c.add_argument('--tilt', default='none', choices=['none', 'left', 'right', 'hero-back'],
                     help='Optional subtle 3D perspective tilt via bin/tilt3d')
    p_c.add_argument('--width', type=int, default=1800, help='Max output width before padding (never upscales)')
    p_c.add_argument('--pad', type=int, default=24, help='Outer transparent alpha=0 ring padding')
    p_c.add_argument('--anchor', default='top', choices=['top', 'center'],
                     help='Vertical crop anchor when aspect-filling screen (top keeps menu bar / notch aligned)')
    p_c.add_argument('--fit', default='auto', choices=['auto', 'cover', 'width'],
                     help='Fit mode: auto preserves symmetric left/right menu-bar edges within 8%% AR delta')

    a = ap.parse_args()
    if a.cmd == 'list':
        for k, v in sorted(load_manifest().items()):
            print(f'{k:28s} cutout={v["cutout_type"]:14s} {v["size"][0]}x{v["size"][1]}  {v["label"]}')
    else:
        composite_bezel(a.screen, a.out, a.bezel, a.screenshot_cutout or None, a.tilt, a.width, a.pad, a.anchor, a.fit)


if __name__ == '__main__':
    main()
