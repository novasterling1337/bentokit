#!/usr/bin/env python3
"""One-command Apple Bento v3 renderer + visual linter.

usage:
  render_bento.py --tiles tiles.json --brand brand.json --template macos --out bento.png
                  [--also-16x10] [--export-1600] [--carousel carousel-a --carousel-dir carousel]
                  [--work-dir work] [--review-dir review] [--hero-word "MyApp 2"] [--rehero]

Steps performed:
  1. Auto-compiles native Swift binaries in apple-bento/bin/ if missing.
  2. Resolves tiles.json onto the chosen 20x12 template using brand.json tokens.
  3. Renders the real SwiftUI .glassEffect hero (+ 400 % glass refraction proof).
  4. Composes the 3840x2160 Bento PNG with bin/compose (+ manifest & guides).
  5. Runs tools/lint.py (exits non-zero if any errors are found).
  6. Optionally exports 16:10 (3200x2000), 1600x1000 web PNG, 4-panel carousel, and a review pack."""
import argparse
import json
import os
import subprocess
import sys

from PIL import Image

HERE = os.path.dirname(os.path.abspath(__file__))
AB = os.path.normpath(os.path.join(HERE, '..'))
sys.path.insert(0, HERE)
from brand_config import ensure_compiled, load_brand  # noqa: E402
from carousel import compose_and_slice  # noqa: E402
from grid import load_template  # noqa: E402
from kinds import build_layout, load_tiles  # noqa: E402
from lint import lint  # noqa: E402


def filter_entries(raw_entries, profile, carousel=False):
    out = []
    for e in raw_entries:
        e = json.loads(json.dumps(e).replace('{profile}', profile))
        if e.get('carousel' if carousel else 'bento') is False:
            continue
        if carousel:
            e.pop('slot', None)
            if e.get('carousel_slot'):
                e['slot'] = e['carousel_slot']
            if e.get('carousel_kind'):
                e['kind'] = e['carousel_kind']
        out.append(e)
    return out


def render_hero(hero_out, w, h, brand_path=None, brand=None, hero_word=None, rehero=False):
    if os.path.exists(hero_out) and not rehero:
        return
    cmd = ['bash', os.path.join(AB, 'tools', 'hero.sh'), hero_out, str(w), str(h)]
    if hero_word:
        cmd.append(hero_word)
    if brand_path:
        cmd += ['--brand', brand_path]
    env = os.environ.copy()
    assets = (brand or {}).get('assets') or {}
    hero_wall = assets.get('hero_wallpaper') or ''
    if not hero_wall or not os.path.isfile(hero_wall):
        colors = (brand or {}).get('colors') or {}
        bdef = (brand or {}).get('backdrop_defaults') or {}
        if colors.get('primary'):
            env.setdefault('HERO_PRIMARY', str(colors['primary']))
        if colors.get('secondary'):
            env.setdefault('HERO_SECONDARY', str(colors['secondary']))
        if bdef.get('style'):
            env.setdefault('HERO_STYLE', str(bdef['style']))
        if bdef.get('mood'):
            env.setdefault('HERO_MOOD', str(bdef['mood']))
    subprocess.run(cmd, check=True, env=env)


def main():
    ap = argparse.ArgumentParser(description='Render and lint an Apple Bento v3 slide (and optional 4-panel carousel)')
    ap.add_argument('--tiles', required=True, help='Path to tiles.json')
    ap.add_argument('--brand', default='', help='Path to brand.json')
    ap.add_argument('--template', default='macos', help='Bento template: macos, ios, ipados, tvos, visionos, watchos')
    ap.add_argument('--out', required=True, help='Output 16:9 PNG path (3840x2160)')
    ap.add_argument('--also-16x10', action='store_true', help='Also render a 3200x2000 (16:10) Bento')
    ap.add_argument('--export-1600', action='store_true', help='Also write a 1600w web/social PNG')
    ap.add_argument('--carousel', default='', help='Optional carousel template: carousel-a, carousel-b, carousel-c')
    ap.add_argument('--carousel-dir', default='', help='Output directory for 4-panel carousel')
    ap.add_argument('--work-dir', default='', help='Directory for intermediate layout/hero/manifest files')
    ap.add_argument('--review-dir', default='', help='Optional review pack output directory')
    ap.add_argument('--hero-word', default='', help='Override hero word from brand.json')
    ap.add_argument('--rehero', action='store_true', help='Force re-rendering the hero even if cached')
    a = ap.parse_args()

    ensure_compiled(AB)
    tiles_path = os.path.abspath(a.tiles)
    base_dir = os.path.dirname(tiles_path)
    out_16x9 = os.path.abspath(a.out)
    out_dir = os.path.dirname(out_16x9)
    os.makedirs(out_dir, exist_ok=True)
    work_root = os.path.abspath(a.work_dir) if a.work_dir else os.path.join(out_dir, '.bento-work')
    os.makedirs(work_root, exist_ok=True)

    brand_path = os.path.abspath(a.brand) if a.brand else None
    brand = load_brand(brand_path)
    raw_entries = load_tiles(tiles_path)

    profiles = [('16x9', 3840, 2160, out_16x9)]
    if a.also_16x10:
        stem = os.path.splitext(out_16x9)[0]
        profiles.append(('16x10', 3200, 2000, f'{stem}-16x10.png'))

    lint_errors = 0
    for prof, W, H, out_png in profiles:
        pwork = os.path.join(work_root, f'work-{prof}')
        os.makedirs(pwork, exist_ok=True)
        hero_png = os.path.join(pwork, 'hero.png')

        # Ensure a hero entry exists and points to pwork/hero.png
        entries = filter_entries(raw_entries, prof, carousel=False)
        for e in entries:
            if e.get('kind') == 'hero':
                e['sources'] = [hero_png]
        if not any(e.get('kind') == 'hero' for e in entries):
            entries.insert(0, {'id': 'hero', 'kind': 'hero', 'slot': 'hero', 'sources': [hero_png]})

        tmpl = load_template(a.template, W, H)
        hero_slot = next(s for s in tmpl['slots'] if s['size_class'] == 'hero')
        hw, hh = hero_slot['rect'][2], hero_slot['rect'][3]
        render_hero(hero_png, hw, hh, brand_path=brand_path, brand=brand, hero_word=a.hero_word or None, rehero=a.rehero)

        layout = build_layout(tmpl, entries, base_dir, pwork, meta={'profile': prof}, brand=brand)
        layout_path = os.path.join(pwork, f'layout-{prof}.json')
        with open(layout_path, 'w') as f:
            json.dump(layout, f, indent=1)
        for n in layout['meta'].get('notes', []):
            print(f'note [{prof}]: {n}')

        manifest_path = os.path.join(pwork, 'manifest.json')
        guides_path = os.path.join(pwork, 'guides.png')
        subprocess.run([
            os.path.join(AB, 'bin', 'compose'),
            layout_path, out_png,
            '--manifest', manifest_path,
            '--guides', guides_path,
        ], check=True)

        R, info = lint(layout_path, carousel=False, manifest=manifest_path, brand=brand)
        print(f'lint [{prof}]: {info["W"]}x{info["H"]} bento, {info["tiles"]} tiles, white share {info["white_share"]:.0%}, '
              f'{len(R.errors)} error(s), {len(R.warnings)} warning(s)')
        for err in R.errors:
            print(f'  ERROR: {err}')
        for warn in R.warnings:
            print(f'  WARN:  {warn}')
        lint_errors += len(R.errors)

        if prof == '16x9' and a.review_dir:
            subprocess.run([
                sys.executable, os.path.join(AB, 'tools', 'review_pack.py'),
                out_png, layout_path,
                '--manifest', manifest_path,
                '--guides', guides_path,
                '--out', os.path.abspath(a.review_dir),
            ] + (['--brand', brand_path] if brand_path else []), check=True)

    if a.export_1600:
        src_img = profiles[-1][3]
        im = Image.open(src_img).convert('RGB')
        target_h = round(1600 * im.height / im.width)
        stem = os.path.splitext(out_16x9)[0]
        exp_path = f'{stem}-1600x{target_h}.png'
        im.resize((1600, target_h), Image.LANCZOS).save(exp_path)
        print(f'export: wrote {exp_path}')

    if a.carousel:
        cdir = os.path.abspath(a.carousel_dir or os.path.join(out_dir, 'carousel'))
        cwork = os.path.join(work_root, 'work-carousel')
        os.makedirs(cwork, exist_ok=True)
        hero_png = os.path.join(cwork, 'hero.png')
        ctmpl = load_template(a.carousel)
        hero_slot = next(s for s in ctmpl['slots'] if s['size_class'] == 'hero')
        render_hero(hero_png, hero_slot['rect'][2], hero_slot['rect'][3],
                    brand_path=brand_path, brand=brand, hero_word=a.hero_word or None, rehero=a.rehero)
        entries = filter_entries(raw_entries, 'carousel', carousel=True)
        for e in entries:
            if e.get('kind') == 'hero':
                e['sources'] = [hero_png]
        layout = build_layout(ctmpl, entries, base_dir, cwork, meta={'profile': 'carousel'}, brand=brand)
        clayout_path = os.path.join(cwork, 'layout-carousel.json')
        with open(clayout_path, 'w') as f:
            json.dump(layout, f, indent=1)
        R, info = lint(clayout_path, carousel=True, brand=brand)
        print(f'lint [carousel]: {info["tiles"]} tiles, bridged seams {info.get("bridged_seams")}, '
              f'{len(R.errors)} error(s), {len(R.warnings)} warning(s)')
        for err in R.errors:
            print(f'  ERROR: {err}')
        lint_errors += len(R.errors)
        title = f"{brand.get('name', 'MyApp')} {brand.get('version', '')}".strip()
        compose_and_slice(clayout_path, cdir, title=title, handle=brand.get('social_handle', '@myapp'))

    if lint_errors:
        raise SystemExit(f'render_bento: failed with {lint_errors} lint error(s)')
    print('render_bento: all checks passed with 0 errors')


if __name__ == '__main__':
    main()
