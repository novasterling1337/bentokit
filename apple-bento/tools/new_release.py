#!/usr/bin/env python3
"""Scaffold a new Bento release folder on a 20x12 template (and optional 4-panel carousel).

usage: new_release.py --name v2.4.0 --template macos [--carousel carousel-a] [--brand brand.json] [--out DIR] [--force]"""
import argparse
import json
import os
import stat
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
AB = os.path.normpath(os.path.join(HERE, '..'))
sys.path.insert(0, HERE)
from brand_config import load_brand  # noqa: E402
from grid import load_template  # noqa: E402

MAKE_TEMPLATE = '''#!/usr/bin/env bash
# {name}: builds layouts, renders Liquid Glass hero, composes 16:9 + 16:10 (+ optional 4-panel carousel),
# lints with zero-error discipline, and builds a full review pack.
set -euo pipefail
cd "$(dirname "$0")"

AB="${{APPLE_BENTO_ROOT:-{ab_rel}}}"
BRAND="${{BENTO_BRAND:-{brand_rel}}}"
TEMPLATE="{template}"
CAROUSEL="{carousel}"

ARGS=(--tiles tiles.json --template "$TEMPLATE" --out "bento-{name}-16x9.png" --also-16x10 --export-1600 --review-dir "review-16x9")
[ -f "$BRAND" ] && ARGS+=(--brand "$BRAND")
[ -n "$CAROUSEL" ] && ARGS+=(--carousel "$CAROUSEL" --carousel-dir "carousel")

python3 "$AB/tools/render_bento.py" "${{ARGS[@]}}"
'''


def placeholder_tiles(t, brand, ct=None):
    out = []
    app_name = brand.get('name', 'MyApp')
    ver = brand.get('version', '2.0.0')
    chan = brand.get('channel', 'Release')
    for s in t['slots']:
        if s['size_class'] == 'hero':
            out.append({
                'id': 'hero',
                'kind': 'hero',
                'slot': s['id'],
                'sources': ['work-{profile}/hero.png'],
                **({'carousel_slot': 'hero'} if ct else {}),
            })
            continue
        e = {
            'id': s['id'],
            'slot': s['id'],
            'label': 'Feature ' + s['id'],
            'kind': s['kinds'][0],
            'sources': [{'image': f'sources/{s["id"]}.png', 'min_text_pt': 0}],
            '_slot': f'{s["size_class"]} {s["span"]} {s["rect"][2]}x{s["rect"][3]}, fits {", ".join(s["kinds"])}',
        }
        if e['kind'] == 'version-lockup':
            e.update(label=f'{app_name} {ver}', sublabel=chan)
        out.append(e)
    return out


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument('--name', required=True, help='Release folder name (e.g. v2.4.0)')
    ap.add_argument('--template', default='macos', help='Bento template: macos, ios, ipados, tvos, visionos, watchos')
    ap.add_argument('--carousel', default='', help='Optional carousel template: carousel-a, carousel-b, carousel-c')
    ap.add_argument('--brand', default='', help='Path to brand.json')
    ap.add_argument('--out', default='./releases', help='Parent directory for the new release folder')
    ap.add_argument('--force', action='store_true')
    a = ap.parse_args()

    brand = load_brand(a.brand) if a.brand else load_brand()
    t = load_template(a.template)
    ct = load_template(a.carousel) if a.carousel else None
    d = os.path.abspath(os.path.join(os.path.expanduser(a.out), a.name))
    make_path = os.path.join(d, 'make.sh')
    if os.path.exists(make_path) and not a.force:
        raise SystemExit(f'{d} already has make.sh (pass --force to rewrite make.sh; tiles.json is never overwritten)')

    os.makedirs(os.path.join(d, 'sources'), exist_ok=True)
    ab_rel = os.path.relpath(AB, d)
    brand_rel = os.path.relpath(os.path.abspath(a.brand), d) if a.brand else os.path.relpath(os.path.join(AB, '..', 'brand.json'), d)

    with open(make_path, 'w') as f:
        f.write(MAKE_TEMPLATE.format(name=a.name, ab_rel=ab_rel, brand_rel=brand_rel, template=a.template, carousel=a.carousel))
    os.chmod(make_path, os.stat(make_path).st_mode | stat.S_IXUSR)

    tj = os.path.join(d, 'tiles.json')
    if not os.path.exists(tj):
        with open(tj, 'w') as f:
            f.write('[\n' + ',\n'.join('  ' + json.dumps(e) for e in placeholder_tiles(t, brand, ct)) + '\n]\n')

    print(f'scaffolded: {d}')
    print(f'  template: {a.template} ({len(t["slots"])} slots)' + (f', carousel: {a.carousel} ({len(ct["slots"])} slots)' if ct else ''))
    print('  next: drop real UI renders into sources/, edit tiles.json, then run ./make.sh')


if __name__ == '__main__':
    main()
