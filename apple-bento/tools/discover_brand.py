#!/usr/bin/env python3
"""Zero-config brand, asset, icon, wallpaper, and release-delta discovery for BentoKit.

Point at any project repository and generate a clean JSON manifest so an AI coding agent
(or developer) can immediately adopt the project's existing brand guidelines, color palette,
fonts, real `.icon` bundles, high-res wallpapers, real UI capture strategy, release changes,
and next rotated Apple 20x12 template with a single prompt.

usage:
  python3 apple-bento/tools/discover_brand.py /path/to/repo [--out brand.discovered.json]
"""
import argparse
import glob
import json
import os
import re
import subprocess
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
if HERE not in sys.path:
    sys.path.insert(0, HERE)

from palette_math import harmonize_brand_palette  # noqa: E402

SKIP_DIRS = {
    '.git', 'node_modules', '.build', 'DerivedData', 'build', 'dist', '.next', '.nuxt',
    'target', '__pycache__', '.venv', 'venv', 'Pods', 'Carthage', '.swiftpm', '.cache',
}
IMG_EXTS = {'.png', '.jpg', '.jpeg', '.webp'}
TEMPLATES = ['macos', 'ios', 'ipados', 'tvos', 'visionos', 'watchos']
HEX_RE = re.compile(r'#([0-9A-Fa-f]{6})\b')
BRAND_DOC_PATTERNS = (
    'AGENTS.md', 'CLAUDE.md', 'BRAND*.md', 'DESIGN*.md', 'brand.json', 'brand.example.json',
    'docs/brand*', 'docs/design*', 'art/*/DESIGN*.md', 'art/DESIGN*.md',
)


def run_git(repo, *args):
    try:
        r = subprocess.run(
            ['git', '-C', repo, *args],
            capture_output=True, text=True, timeout=5, check=False,
        )
        return r.stdout.strip() if r.returncode == 0 else ''
    except Exception:
        return ''


def walk_files(repo, max_depth=5):
    repo = os.path.abspath(repo)
    base_depth = repo.rstrip(os.sep).count(os.sep)
    for root, dirs, files in os.walk(repo):
        depth = root.rstrip(os.sep).count(os.sep) - base_depth
        dirs[:] = sorted(d for d in dirs if d not in SKIP_DIRS and not d.startswith('.git'))
        if depth >= max_depth:
            dirs[:] = []
        yield root, dirs, sorted(files)


def image_size(path):
    try:
        from PIL import Image
        with Image.open(path) as im:
            return im.width, im.height
    except Exception:
        return None


def discover_project_type(repo):
    entries = set(os.listdir(repo)) if os.path.isdir(repo) else set()
    has_xcodeproj = any(e.endswith('.xcodeproj') or e.endswith('.xcworkspace') for e in entries)
    has_spm = 'Package.swift' in entries
    has_pkg_json = 'package.json' in entries
    has_cargo = 'Cargo.toml' in entries
    has_pyproject = 'pyproject.toml' in entries or 'setup.py' in entries

    platforms = []
    strategy = 'Capture real native app UI at 2x-3x resolution (never hand-coded mockups).'
    if has_xcodeproj or has_spm:
        platforms.append('apple-swift')
        # Check whether macOS / iOS targets exist
        swift_hint = []
        for root, dirs, files in walk_files(repo, max_depth=3):
            for f in files:
                if f.endswith('.swift'):
                    swift_hint.append(os.path.join(root, f))
                    if len(swift_hint) >= 40:
                        break
            if len(swift_hint) >= 40:
                break
        joined = ' '.join(swift_hint).lower()
        if 'ios' in joined or 'companion' in joined or 'uikit' in joined:
            platforms.append('ios')
        if 'appkit' in joined or 'macos' in joined or 'nswindow' in joined or has_xcodeproj:
            platforms.append('macos')
        strategy = (
            'Render real compiled SwiftUI/AppKit views offscreen at 3x (or Xcode Preview / Simulator '
            '3x captures for iOS) and composite screenshots into cutout-matched hardware bezels via '
            'apple-bento/tools/bezel.py.'
        )
    if has_pkg_json:
        platforms.append('web')
        if not has_xcodeproj:
            strategy = (
                'Capture real rendered web UI elements at 2x-3x deviceScaleFactor via headless browser '
                '(or local dev server screenshots) with clean transparent or tonal surfaces.'
            )
    if has_cargo or has_pyproject:
        platforms.append('cli-or-backend')
        if not platforms[:-1]:
            strategy = 'Render crisp 3x terminal/UI captures showing real command output and results.'
    return {
        'platforms': sorted(set(platforms)) or ['generic'],
        'ui_capture_strategy': strategy,
    }


def discover_brand_docs(repo):
    found = []
    for pat in BRAND_DOC_PATTERNS:
        for p in sorted(glob.glob(os.path.join(repo, pat))):
            rel = os.path.relpath(p, repo)
            if rel not in found:
                found.append(rel)
    return found


def discover_icons(repo):
    icon_bundles = []
    appiconsets = []
    icns_files = []
    icon_pngs = []
    for root, dirs, files in walk_files(repo, max_depth=5):
        for d in list(dirs):
            full = os.path.join(root, d)
            rel = os.path.relpath(full, repo)
            if d.endswith('.icon') and os.path.isfile(os.path.join(full, 'icon.json')):
                icon_bundles.append(rel)
                dirs.remove(d)
            elif d.endswith('.appiconset'):
                appiconsets.append(rel)
                dirs.remove(d)
        for f in files:
            low = f.lower()
            full = os.path.join(root, f)
            rel = os.path.relpath(full, repo)
            if low.endswith('.icns'):
                icns_files.append(rel)
            elif low.endswith('.png') and ('icon' in low or 'logo' in low) and len(icon_pngs) < 25:
                sz = image_size(full)
                if sz and sz[0] == sz[1] and sz[0] >= 128:
                    icon_pngs.append({'path': rel, 'size': list(sz)})
    return {
        'icon_composer_bundles': icon_bundles[:30],
        'appiconsets': appiconsets[:10],
        'icns': icns_files[:10],
        'square_png_icons': icon_pngs[:20],
    }


def discover_wallpapers(repo):
    candidates = []
    for root, dirs, files in walk_files(repo, max_depth=5):
        for f in files:
            ext = os.path.splitext(f)[1].lower()
            if ext not in IMG_EXTS:
                continue
            low = (os.path.relpath(os.path.join(root, f), repo)).lower()
            if not any(k in low for k in ('wall', 'backdrop', 'hero', 'sky', 'gradient', 'banner', 'bg')):
                continue
            full = os.path.join(root, f)
            sz = image_size(full)
            if sz and sz[0] >= 1200 and sz[1] >= 650:
                candidates.append({'path': os.path.relpath(full, repo), 'size': list(sz)})
            if len(candidates) >= 24:
                return candidates
    return candidates


def discover_colors_and_fonts(repo):
    color_counts = {}
    font_candidates = []
    token_files = []
    for root, dirs, files in walk_files(repo, max_depth=4):
        for f in files:
            low = f.lower()
            full = os.path.join(root, f)
            if low.endswith(('.otf', '.ttf', '.woff2')):
                font_candidates.append(os.path.relpath(full, repo))
            elif low in ('brand.json', 'tailwind.config.js', 'tailwind.config.ts', 'tokens.json', 'theme.json') or \
                 (low.endswith(('.css', '.scss', '.swift', '.md')) and any(k in low for k in ('theme', 'brand', 'color', 'design', 'style', 'token'))):
                token_files.append(full)
    ignore_hex = {'000000', 'FFFFFF', 'E9E9E9', 'F5F5F7', '1D1D1F', '111111', '222222', '333333', '666666', '999999', 'CCCCCC'}
    for tf in token_files[:25]:
        try:
            text = open(tf, 'r', encoding='utf-8', errors='ignore').read(65536)
        except Exception:
            continue
        for m in HEX_RE.finditer(text):
            hx = m.group(1).upper()
            if hx not in ignore_hex:
                color_counts[hx] = color_counts.get(hx, 0) + 1
    top_colors = ['#' + k for k, _ in sorted(color_counts.items(), key=lambda kv: (-kv[1], kv[0]))[:8]]
    return {
        'detected_brand_hex': top_colors,
        'bundled_fonts': sorted(set(font_candidates))[:12],
        'color_source_files': [os.path.relpath(p, repo) for p in token_files[:10]],
    }


def discover_release_notes(repo):
    notes = {}
    for rel in ('release/notes/upcoming.md', 'CHANGELOG.md', 'CHANGES.md', 'RELEASE_NOTES.md'):
        p = os.path.join(repo, rel)
        if os.path.isfile(p):
            try:
                lines = [ln.rstrip() for ln in open(p, 'r', encoding='utf-8', errors='ignore').readlines()[:60]]
                notes[rel] = [ln for ln in lines if ln.strip()][:30]
            except Exception:
                pass
    last_tag = run_git(repo, 'describe', '--tags', '--abbrev=0')
    log_range = f'{last_tag}..HEAD' if last_tag else '-n 20'
    commits_raw = run_git(repo, 'log', '--oneline', log_range) if last_tag else run_git(repo, 'log', '--oneline', '-n', '20')
    commits = [ln for ln in commits_raw.splitlines() if ln.strip()][:20]
    return {
        'last_tag': last_tag or None,
        'release_files': notes,
        'recent_commits': commits,
    }


def discover_previous_templates(repo):
    used = []
    for root, dirs, files in walk_files(repo, max_depth=4):
        for f in files:
            if 'bento' in f.lower() and f.endswith('.json'):
                try:
                    data = json.load(open(os.path.join(root, f)))
                    tpl = data.get('template') or (data.get('canvas') or {}).get('template')
                    if isinstance(tpl, str) and tpl in TEMPLATES:
                        used.append(tpl)
                except Exception:
                    pass
    remaining = [t for t in TEMPLATES if t not in used]
    recommended = remaining[0] if remaining else TEMPLATES[len(used) % len(TEMPLATES)]
    return {
        'previously_used': used,
        'recommended_next_template': recommended,
        'all_templates': TEMPLATES,
    }


def build_brand_draft(repo, existing_brand, colors, icons, wallpapers, release):
    name = os.path.basename(os.path.abspath(repo))
    if isinstance(existing_brand, dict) and existing_brand.get('name'):
        return existing_brand
    hx = colors['detected_brand_hex']
    icon_src = (
        icons['icon_composer_bundles'][0] if icons['icon_composer_bundles']
        else (icons['square_png_icons'][0]['path'] if icons['square_png_icons'] else '')
    )
    icon_abs = os.path.join(repo, icon_src) if (icon_src and not icon_src.endswith('.icon')) else None
    hero_wall = wallpapers[0]['path'] if wallpapers else ''
    wall_abs = os.path.join(repo, hero_wall) if hero_wall else None
    cands = [{'hex': c, 'source': 'css_token', 'weight': max(1.0, 4.0 - idx * 0.4)} for idx, c in enumerate(hx)]
    harmonized = harmonize_brand_palette(cands, icon_path=icon_abs, wallpaper_path=wall_abs)
    accent_walls = {f'accent_{i + 1}': w['path'] for i, w in enumerate(wallpapers[1:4])}
    version = (release.get('last_tag') or '1.0').lstrip('vV')
    major = version.split('.')[0] if version and version[0].isdigit() else ''
    bdef = harmonized['backdrop_defaults']
    return {
        'name': name,
        'hero_word': f'{name} {major}'.strip() if major else name,
        'version': version,
        'channel': 'Release',
        'colors': harmonized['colors'],
        'backdrop_defaults': {
            'style': bdef['style'],
            'mood': bdef['mood'],
        },
        'typography': {
            'display': 'SF Pro',
            'label_weight': 'medium',
            'hero_weight': 'semibold',
        },
        'assets': {
            'icon': icon_src,
            'hero_wallpaper': hero_wall,
            'hero_focus_y': 0.50,
            'hero_recipe': 'glass-milky',
            'accent_wallpapers': accent_walls,
            'screenshots': [],
            'logos': [],
        },
        'proper_nouns': [name],
    }


def main():
    ap = argparse.ArgumentParser(description='Discover brand guidelines, icons, wallpapers, and release changes for BentoKit')
    ap.add_argument('repo', nargs='?', default='.', help='Path to target project repository (default: current directory)')
    ap.add_argument('--out', default='', help='Optional output path to write the discovery JSON manifest')
    ap.add_argument('--write-brand', default='', help='Optional path to write a ready-to-use brand.json draft')
    ap.add_argument('--package', default='', help='Passthrough to ingest_brand.py: existing brand package directory')
    ap.add_argument('--app', default='', help='Passthrough to ingest_brand.py: installed macOS .app bundle')
    ap.add_argument('--web-dir', default='', help='Passthrough to ingest_brand.py: local web app / static site directory')
    ap.add_argument('--url', default='', help='Passthrough to ingest_brand.py: live http/https website')
    ap.add_argument('--ingest-out', default='', help='Output directory for multi-source ingestion (required if using --package/--app/--web-dir/--url without --write-brand)')
    ap.add_argument('--generate-wallpapers', action='store_true', help='Generate a 3-wallpaper brand suite during ingestion if none found')
    args = ap.parse_args()

    # Multi-source ingestion passthrough when any extended source flag is supplied
    if any((args.package, args.app, args.web_dir, args.url, args.ingest_out)):
        from ingest_brand import ingest_brand  # noqa: E402
        out_dir = args.ingest_out or (os.path.dirname(os.path.abspath(args.write_brand)) if args.write_brand else os.path.join(os.getcwd(), 'brand-ingested'))
        repo_arg = os.path.abspath(args.repo) if (args.repo and args.repo != '.' and os.path.isdir(args.repo)) else None
        brand, report = ingest_brand(
            out_dir=out_dir,
            package=args.package or None,
            repo=repo_arg,
            app=args.app or None,
            web_dir=args.web_dir or None,
            url=args.url or None,
            generate_wallpapers=args.generate_wallpapers,
        )
        if args.write_brand and os.path.abspath(args.write_brand) != os.path.abspath(report['brand_json']):
            os.makedirs(os.path.dirname(os.path.abspath(args.write_brand)), exist_ok=True)
            with open(args.write_brand, 'w', encoding='utf-8') as f:
                json.dump(brand, f, indent=2)
                f.write('\n')
        text = json.dumps(report, indent=2)
        if args.out:
            os.makedirs(os.path.dirname(os.path.abspath(args.out)), exist_ok=True)
            with open(args.out, 'w', encoding='utf-8') as f:
                f.write(text + '\n')
            print(f'discover_brand: wrote ingestion report -> {args.out}', file=sys.stderr)
        else:
            print(text)
        return

    repo = os.path.abspath(args.repo)
    if not os.path.isdir(repo):
        raise SystemExit(f'discover_brand: directory not found: {repo}')

    existing_brand = None
    for candidate in ('brand.json', 'docs/brand.json'):
        cp = os.path.join(repo, candidate)
        if os.path.isfile(cp):
            try:
                existing_brand = json.load(open(cp))
                break
            except Exception:
                pass

    proj = discover_project_type(repo)
    docs = discover_brand_docs(repo)
    icons = discover_icons(repo)
    wallpapers = discover_wallpapers(repo)
    colors = discover_colors_and_fonts(repo)
    release = discover_release_notes(repo)
    templates = discover_previous_templates(repo)
    brand_draft = build_brand_draft(repo, existing_brand, colors, icons, wallpapers, release)

    manifest = {
        'repo_name': os.path.basename(repo),
        'project': proj,
        'existing_brand_docs': docs,
        'icons': icons,
        'wallpapers': wallpapers,
        'colors_and_fonts': colors,
        'release_context': release,
        'template_rotation': templates,
        'recommended_effects': [
            'rings', 'dot_matrix', 'radial_ticks', 'caustic_bands', 'sonic_arcs', 'pulse_rings',
            'studio_spotlight', 'conic_prism', 'contour_waves', 'grid_perspective', 'glass_ribbons',
            'radial_glow', 'halftone_bloom', 'chromatic_mist', 'specular_arc',
        ],
        'brand_draft': brand_draft,
    }

    if args.write_brand:
        os.makedirs(os.path.dirname(os.path.abspath(args.write_brand)), exist_ok=True)
        json.dump(brand_draft, open(args.write_brand, 'w'), indent=2)
        print(f'discover_brand: wrote brand draft -> {args.write_brand}', file=sys.stderr)

    text = json.dumps(manifest, indent=2)
    if args.out:
        os.makedirs(os.path.dirname(os.path.abspath(args.out)), exist_ok=True)
        with open(args.out, 'w') as f:
            f.write(text + '\n')
        print(f'discover_brand: wrote discovery manifest -> {args.out}', file=sys.stderr)
    else:
        print(text)


if __name__ == '__main__':
    main()
