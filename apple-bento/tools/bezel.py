#!/usr/bin/env python3
"""Photorealistic hardware bezel compositor with strict cutout-type matching.

Composites ANY real app screenshot into a bundled transparent-screen Apple hardware bezel
(MacBook Pro ProLED, MacBook Pro Notch, MacBook Neo, MacBook Air, Studio Display XDR,
iMac, iPad Pro/Air/A16, iPhone 18 Pro / 17 Pro / 17, foldable iPhone Duo), optionally
applying crisp 3D studio tilt via bin/tilt3d or composing studio multi-device duo pairs.

Fails closed when a screenshot's cutout type mismatches the target bezel
(e.g., placing a notchless/proled screenshot inside a physical-notch MacBook bezel).

usage:
  bezel.py list [--family <name>] [--json]
  bezel.py composite <screen.png> <out.png>
                     --bezel mbp16-proled-black-nopill
                     [--screenshot-cutout proled-nopill|proled|notch|notchless|dynamic-island|punch-camera]
                     [--tilt none|left|right|hero-back]
                     [--width 1800] [--pad 24]
  bezel.py composite-duo <screen_left.png> <screen_right.png> <out.png>
                         --bezel-left iphone-18-pro-silver --bezel-right iphone-18-pro-black
                         [--screenshot-cutout-left dynamic-island]
                         [--screenshot-cutout-right dynamic-island]
                         [--layout staggered|side-by-side|fan-pair]
                         [--width 1400] [--pad 28]
"""
import argparse
import json
import os
import subprocess
import sys
import tempfile

import numpy as np
from PIL import Image, ImageDraw, ImageFilter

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
    'punch-camera': {'punch-camera', 'notchless'},
}

CUTOUT_CHOICES = ['', 'proled', 'proled-nopill', 'notch', 'notchless', 'dynamic-island', 'punch-camera']


def load_manifest():
    if not os.path.isfile(MANIFEST_PATH):
        raise SystemExit(f'bezel: missing bezel manifest at {MANIFEST_PATH}')
    return json.load(open(MANIFEST_PATH))['bezels']


def make_screen_mask(bw, bh, radius, corner_radii=None):
    """Build screen rounded-rect clip mask supporting symmetric corner_radius or asymmetric [tl, tr, br, bl]."""
    smask = Image.new('L', (bw, bh), 0)
    d = ImageDraw.Draw(smask)
    if corner_radii and len(corner_radii) == 4:
        tl, tr, br, bl = [int(v) for v in corner_radii]
        # Asymmetric left/right rounded halves (exact for foldable iPhone Duo Closed hinge vs outer rim)
        if tl == bl and tr == br and tl != tr:
            r_left, r_right = max(2, tl), max(2, tr)
            d.rounded_rectangle((0, 0, bw // 2 + r_left, bh - 1), radius=r_left, fill=255)
            d.rounded_rectangle((bw // 2 - r_right, 0, bw - 1, bh - 1), radius=r_right, fill=255)
            return smask
        # General 4-corner fallback via quadrant rounded rects
        mx, my = bw // 2, bh // 2
        d.rectangle((mx - 2, 0, mx + 2, bh - 1), fill=255)
        d.rectangle((0, my - 2, bw - 1, my + 2), fill=255)
        for (x0, y0, x1, y1, r) in [
            (0, 0, mx + max(2, tl), my + max(2, tl), tl),
            (mx - max(2, tr), 0, bw - 1, my + max(2, tr), tr),
            (mx - max(2, br), my - max(2, br), bw - 1, bh - 1, br),
            (0, my - max(2, bl), mx + max(2, bl), bh - 1, bl),
        ]:
            d.rounded_rectangle((x0, y0, x1, y1), radius=max(2, r), fill=255)
        return smask
    d.rounded_rectangle((0, 0, bw - 1, bh - 1), radius=max(4, int(radius)), fill=255)
    return smask


def render_bezel_image(screen_path, bezel_name, screenshot_cutout=None, anchor='top', fit='auto', bezels=None):
    """Validate cutout compatibility and composite a screenshot cleanly into its hardware bezel.

    Returns (trimmed_rgba_image, meta_dict).
    """
    if bezels is None:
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
                f'Pick a matching hardware bezel (proled / notch / notchless / dynamic-island / punch-camera).'
            )

    bezel_img = Image.open(os.path.join(BEZELS_DIR, meta['file'])).convert('RGBA')
    scr = Image.open(screen_path).convert('RGBA')
    sx, sy, sw, sh = meta['screen_rect']
    radius = int(meta.get('corner_radius', 12))
    corner_radii = meta.get('corner_radii')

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

    # Continuous rounded screen mask (symmetric or asymmetric per-corner radii)
    smask = make_screen_mask(bw, bh, radius, corner_radii)

    canvas = Image.new('RGBA', bezel_img.size, (0, 0, 0, 0))
    canvas.paste(scr_crop, (bx, by), smask)
    # Composite photorealistic bezel hardware OVER the screen glass
    canvas = Image.alpha_composite(canvas, bezel_img)

    # Trim outer transparent margin cleanly
    bb = canvas.getbbox()
    if bb:
        canvas = canvas.crop(bb)
    return canvas, meta


def composite_bezel(screen_path, out_png, bezel_name, screenshot_cutout=None,
                    tilt='none', target_width=0, pad=24, anchor='top', fit='auto'):
    canvas, meta = render_bezel_image(
        screen_path, bezel_name, screenshot_cutout=screenshot_cutout, anchor=anchor, fit=fit
    )
    bezel_cutout = meta['cutout_type']

    if target_width is not None and target_width > 0 and target_width < canvas.width:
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


def _rotate_supersampled(im, angle_deg_ccw, supersample=2):
    """Rotate an RGBA device image cleanly with supersampled BICUBIC filtering for razor-sharp rims."""
    pad = 24
    padded = Image.new('RGBA', (im.width + 2 * pad, im.height + 2 * pad), (0, 0, 0, 0))
    padded.paste(im, (pad, pad), im)

    # Supersample up when source is modest; cap to avoid huge allocations on 2K+ frames
    eff_ss = supersample if max(padded.width, padded.height) <= 2400 else 1
    if eff_ss > 1:
        hi = padded.resize((padded.width * eff_ss, padded.height * eff_ss), Image.LANCZOS)
        rot_hi = hi.rotate(angle_deg_ccw, resample=Image.BICUBIC, expand=True)
        rot = rot_hi.resize((round(rot_hi.width / eff_ss), round(rot_hi.height / eff_ss)), Image.LANCZOS)
    else:
        rot = padded.rotate(angle_deg_ccw, resample=Image.BICUBIC, expand=True)

    # Zero ultra-faint interpolation alpha ringing (<= 2) so bounding boxes and outer rings stay spotless
    arr = np.array(rot)
    ring_noise = arr[:, :, 3] <= 2
    arr[ring_noise] = [0, 0, 0, 0]
    cleaned = Image.fromarray(arr, mode='RGBA')
    bb = cleaned.getbbox()
    return cleaned.crop(bb) if bb else cleaned


def _cast_contact_shadow_onto_back(canvas_size, back_layer, front_img, front_pos,
                                   offset_xy, blur_radius, shadow_opacity=0.34):
    """Cast a soft Gaussian inter-device contact shadow from front_img strictly onto back_layer.

    Clipping the shadow alpha to back_layer's opaque alpha mask ensures zero shadow pixels ever
    leak outside the device silhouettes into the surrounding transparent margin.
    """
    cw, ch = canvas_size
    fx, fy = front_pos
    ox, oy = offset_xy

    # Build front silhouette mask on the shared canvas at the shadow offset
    front_alpha = Image.new('L', (cw, ch), 0)
    front_alpha.paste(front_img.split()[3], (fx + ox, fy + oy))
    blurred = front_alpha.filter(ImageFilter.GaussianBlur(radius=blur_radius))

    # Intersect shadow strictly with the rear device alpha so exterior stays alpha=0
    b_arr = np.asarray(blurred, dtype=np.float32) / 255.0
    back_a = np.asarray(back_layer.split()[3], dtype=np.float32) / 255.0
    # Subtle depth darkening strictly on back_layer pixels
    sh_a = np.clip(b_arr * back_a * shadow_opacity * 255.0, 0.0, 255.0).astype(np.uint8)

    shadow_rgba = np.zeros((ch, cw, 4), dtype=np.uint8)
    shadow_rgba[:, :, 0] = 6
    shadow_rgba[:, :, 1] = 8
    shadow_rgba[:, :, 2] = 16
    shadow_rgba[:, :, 3] = sh_a
    return Image.fromarray(shadow_rgba, mode='RGBA')


def composite_duo(screen_left, screen_right, out_png, bezel_left, bezel_right,
                  screenshot_cutout_left=None, screenshot_cutout_right=None,
                  layout='staggered', target_width=1400, pad=28,
                  anchor_left='top', anchor_right='top'):
    """Composite two real screenshots into a studio multi-device hardware pair."""
    bezels = load_manifest()
    img_l, meta_l = render_bezel_image(
        screen_left, bezel_left, screenshot_cutout=screenshot_cutout_left, anchor=anchor_left, bezels=bezels
    )
    img_r, meta_r = render_bezel_image(
        screen_right, bezel_right, screenshot_cutout=screenshot_cutout_right, anchor=anchor_right, bezels=bezels
    )

    # Harmonize heights cleanly by downscaling the taller bezel (never upscaling)
    if img_l.height != img_r.height:
        ref_h = min(img_l.height, img_r.height)
        if img_l.height > ref_h:
            img_l = img_l.resize((round(img_l.width * ref_h / img_l.height), ref_h), Image.LANCZOS)
        if img_r.height > ref_h:
            img_r = img_r.resize((round(img_r.width * ref_h / img_r.height), ref_h), Image.LANCZOS)

    ref_w = max(img_l.width, img_r.width)
    ref_h = max(img_l.height, img_r.height)

    if layout == 'side-by-side':
        gap = max(14, round(ref_w * 0.065))
        cw = img_l.width + gap + img_r.width
        ch = max(img_l.height, img_r.height)
        canvas = Image.new('RGBA', (cw, ch), (0, 0, 0, 0))
        yl = (ch - img_l.height) // 2
        yr = (ch - img_r.height) // 2
        canvas.alpha_composite(img_l, (0, yl))
        canvas.alpha_composite(img_r, (img_l.width + gap, yr))

    elif layout == 'staggered':
        # Rear companion phone on left tucked slightly higher & behind; hero front phone on right
        back_scale = 0.965
        back_l = img_l.resize(
            (round(img_l.width * back_scale), round(img_l.height * back_scale)), Image.LANCZOS
        )
        overlap = round(ref_w * 0.20)
        stagger_y = round(ref_h * 0.07)

        lx, ly = 0, 0
        rx = max(0, back_l.width - overlap)
        ry = stagger_y

        cw = max(lx + back_l.width, rx + img_r.width)
        ch = max(ly + back_l.height, ry + img_r.height)
        canvas = Image.new('RGBA', (cw, ch), (0, 0, 0, 0))
        canvas.alpha_composite(back_l, (lx, ly))

        # Cast subtle soft Gaussian inter-device contact shadow strictly onto back_l
        blur_r = max(14, round(ref_w * 0.032))
        ox = -max(8, round(ref_w * 0.022))
        oy = max(4, round(ref_h * 0.008))
        shadow = _cast_contact_shadow_onto_back(
            (cw, ch), canvas, img_r, (rx, ry), (ox, oy), blur_r, shadow_opacity=0.34
        )
        canvas = Image.alpha_composite(canvas, shadow)
        canvas.alpha_composite(img_r, (rx, ry))

    elif layout == 'fan-pair':
        # Gentle opposing studio tilt: -5 deg visual left (CCW +5 in PIL), +5 deg visual right (CW -5 in PIL)
        back_scale = 0.975
        pre_l = img_l.resize(
            (round(img_l.width * back_scale), round(img_l.height * back_scale)), Image.LANCZOS
        )
        rot_l = _rotate_supersampled(pre_l, angle_deg_ccw=5.0, supersample=2)
        rot_r = _rotate_supersampled(img_r, angle_deg_ccw=-5.0, supersample=2)

        # Overlap enough so the two fanned phones tuck together as a cohesive sculptural pair
        overlap = round(ref_w * 0.24)
        stagger_y = round(ref_h * 0.025)

        lx, ly = 0, 0
        rx = max(0, rot_l.width - overlap)
        ry = stagger_y

        cw = max(lx + rot_l.width, rx + rot_r.width)
        ch = max(ly + rot_l.height, ry + rot_r.height)
        canvas = Image.new('RGBA', (cw, ch), (0, 0, 0, 0))
        canvas.alpha_composite(rot_l, (lx, ly))

        blur_r = max(14, round(ref_w * 0.030))
        ox = -max(8, round(ref_w * 0.020))
        oy = max(4, round(ref_h * 0.008))
        shadow = _cast_contact_shadow_onto_back(
            (cw, ch), canvas, rot_r, (rx, ry), (ox, oy), blur_r, shadow_opacity=0.32
        )
        canvas = Image.alpha_composite(canvas, shadow)
        canvas.alpha_composite(rot_r, (rx, ry))

    else:
        raise SystemExit(f'bezel: unknown duo layout "{layout}"')

    # Trim cleanly and downscale to target_width (never upscaling)
    bb = canvas.getbbox()
    if bb:
        canvas = canvas.crop(bb)

    if target_width is not None and target_width > 0 and target_width < canvas.width:
        th = round(canvas.height * target_width / canvas.width)
        canvas = canvas.resize((target_width, th), Image.LANCZOS)

    out_dir = os.path.dirname(os.path.abspath(out_png))
    os.makedirs(out_dir, exist_ok=True)
    final = Image.new('RGBA', (canvas.width + 2 * pad, canvas.height + 2 * pad), (0, 0, 0, 0))
    final.paste(canvas, (pad, pad), canvas)
    final.save(out_png)

    im_out = Image.open(out_png)
    print(
        f'bezel: wrote {out_png} {im_out.width}x{im_out.height} '
        f'(duo={bezel_left}+{bezel_right}, layout={layout}, '
        f'cutouts={meta_l["cutout_type"]}+{meta_r["cutout_type"]})'
    )


def cmd_list(family=None, as_json=False):
    bezels = load_manifest()
    if family:
        fam_norm = family.strip().lower()
        filtered = {k: v for k, v in bezels.items() if str(v.get('family', '')).lower() == fam_norm}
        if not filtered:
            fams = sorted({str(v.get('family', '')) for v in bezels.values() if v.get('family')})
            raise SystemExit(f'bezel: no bezels in family "{family}". Available families: {", ".join(fams)}')
    else:
        filtered = bezels

    if as_json:
        fams = sorted({str(v.get('family', '')) for v in filtered.values() if v.get('family')})
        print(json.dumps({'count': len(filtered), 'families': fams, 'bezels': filtered}, indent=2))
        return

    for k, v in sorted(filtered.items()):
        fam = v.get('family', '-')
        cw = v.get('colorway', '-')
        print(
            f'{k:30s} family={fam:14s} cutout={v["cutout_type"]:14s} '
            f'{v["size"][0]}x{v["size"][1]:<5d} [{cw}] {v["label"]}'
        )


def main():
    ap = argparse.ArgumentParser(description='Composite real screenshots into bundled photorealistic Apple hardware bezels')
    sub = ap.add_subparsers(dest='cmd', required=True)

    p_l = sub.add_parser('list', help='List all bundled hardware bezels and their cutout types')
    p_l.add_argument('--family', default='', help='Filter by hardware family (imac, macbook-neo, macbook-air, macbook-pro, studio-display, ipad, iphone, iphone-duo)')
    p_l.add_argument('--json', action='store_true', help='Emit machine-readable JSON output')

    p_c = sub.add_parser('composite', help='Composite a screenshot into a hardware bezel')
    p_c.add_argument('screen', help='Path to real screenshot PNG/WEBP')
    p_c.add_argument('out', help='Output transparent RGBA PNG')
    p_c.add_argument('--bezel', required=True, help='Bezel key from bezels/manifest.json')
    p_c.add_argument('--screenshot-cutout', default='',
                     choices=CUTOUT_CHOICES,
                     help='Cutout type of the input screenshot (verified against bezel cutout_type)')
    p_c.add_argument('--tilt', default='none', choices=['none', 'left', 'right', 'hero-back'],
                     help='Optional subtle 3D perspective tilt via bin/tilt3d')
    p_c.add_argument('--width', type=int, default=1800, help='Max output width before padding (never upscales)')
    p_c.add_argument('--pad', type=int, default=24, help='Outer transparent alpha=0 ring padding')
    p_c.add_argument('--anchor', default='top', choices=['top', 'center'],
                     help='Vertical crop anchor when aspect-filling screen (top keeps menu bar / notch aligned)')
    p_c.add_argument('--fit', default='auto', choices=['auto', 'cover', 'width'],
                     help='Fit mode: auto preserves symmetric left/right menu-bar edges within 8%% AR delta')

    p_d = sub.add_parser('composite-duo', help='Composite two real screenshots into a studio paired hardware mockup')
    p_d.add_argument('screen_left', help='Path to left / rear screenshot PNG/WEBP')
    p_d.add_argument('screen_right', help='Path to right / front hero screenshot PNG/WEBP')
    p_d.add_argument('out', help='Output transparent RGBA PNG')
    p_d.add_argument('--bezel-left', required=True, help='Left bezel key from bezels/manifest.json')
    p_d.add_argument('--bezel-right', required=True, help='Right bezel key from bezels/manifest.json')
    p_d.add_argument('--screenshot-cutout-left', default='',
                     choices=CUTOUT_CHOICES,
                     help='Cutout type of left input screenshot')
    p_d.add_argument('--screenshot-cutout-right', default='',
                     choices=CUTOUT_CHOICES,
                     help='Cutout type of right input screenshot')
    p_d.add_argument('--layout', default='staggered', choices=['staggered', 'side-by-side', 'fan-pair'],
                     help='Studio duo composition layout (default: staggered)')
    p_d.add_argument('--width', type=int, default=1400, help='Max output width before padding (never upscales)')
    p_d.add_argument('--pad', type=int, default=28, help='Outer transparent alpha=0 ring padding')
    p_d.add_argument('--anchor-left', default='top', choices=['top', 'center'],
                     help='Vertical crop anchor for left screen')
    p_d.add_argument('--anchor-right', default='top', choices=['top', 'center'],
                     help='Vertical crop anchor for right screen')

    a = ap.parse_args()
    if a.cmd == 'list':
        cmd_list(family=a.family or None, as_json=a.json)
    elif a.cmd == 'composite':
        composite_bezel(a.screen, a.out, a.bezel, a.screenshot_cutout or None, a.tilt, a.width, a.pad, a.anchor, a.fit)
    elif a.cmd == 'composite-duo':
        composite_duo(
            a.screen_left, a.screen_right, a.out,
            a.bezel_left, a.bezel_right,
            screenshot_cutout_left=a.screenshot_cutout_left or None,
            screenshot_cutout_right=a.screenshot_cutout_right or None,
            layout=a.layout,
            target_width=a.width,
            pad=a.pad,
            anchor_left=a.anchor_left,
            anchor_right=a.anchor_right,
        )


if __name__ == '__main__':
    main()
