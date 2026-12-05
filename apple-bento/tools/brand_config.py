#!/usr/bin/env python3
"""Shared brand.json loader for Apple Bento v3/v4 Kit.

Resolves relative asset paths against the directory containing brand.json, and provides safe defaults
when no brand.json is supplied."""
import copy
import json
import os

DEFAULT_BRAND = {
    'name': 'MyApp',
    'hero_word': 'MyApp 2',
    'version': '2.0.0',
    'channel': 'Release',
    'tagline': 'Fast, calm native tools',
    'social_handle': '@myapp',
    'colors': {
        'primary': '#2563EB',
        'secondary': '#06B6D4',
        'accent_gradient': ['#1D4ED8', '#3B82F6', '#06B6D4'],
        'field': '#E9E9E9',
        'surface_light': '#FFFFFF',
        'surface_dark': '#111218',
        'ink_light': '#1D1D1F',
        'ink_dark': '#FFFFFF',
    },
    'backdrop_defaults': {
        'style': 'aurora',
        'mood': 'vivid',
    },
    'typography': {
        'display': 'SF Pro',
        'label_weight': 'medium',
        'hero_weight': 'semibold',
    },
    'assets': {
        'icon': '',
        'hero_wallpaper': '',
        'hero_focus_y': 0.50,
        'hero_recipe': 'glass-refractive',
        'accent_wallpapers': {},
        'screenshots': [],
        'logos': [],
    },
    'ingestion': {},
    'proper_nouns': [],
}


def _deep_merge(base, override):
    out = copy.deepcopy(base)
    for k, v in (override or {}).items():
        if isinstance(v, dict) and isinstance(out.get(k), dict):
            out[k] = _deep_merge(out[k], v)
        else:
            out[k] = copy.deepcopy(v)
    return out


def resolve_asset(path, base_dir):
    if not path:
        return ''
    p = os.path.expanduser(path)
    if os.path.isabs(p):
        return p
    return os.path.normpath(os.path.join(base_dir, p))


def _resolve_asset_list(items, base_dir):
    out = []
    for item in (items or []):
        if isinstance(item, str):
            resolved = resolve_asset(item, base_dir)
            if resolved:
                out.append(resolved)
        elif isinstance(item, dict):
            entry = dict(item)
            if entry.get('path'):
                entry['path'] = resolve_asset(entry['path'], base_dir)
            out.append(entry)
    return out


def load_brand(path=None):
    """Load brand.json (explicit path, BENTO_BRAND env var, or defaults). Returns a normalized dict."""
    chosen = path or os.environ.get('BENTO_BRAND') or ''
    if not chosen:
        data = _deep_merge(DEFAULT_BRAND, {})
        data['_base_dir'] = os.getcwd()
        data['_path'] = None
        return data
    abs_path = os.path.abspath(os.path.expanduser(chosen))
    base_dir = os.path.dirname(abs_path)
    with open(abs_path) as f:
        raw = json.load(f)
    data = _deep_merge(DEFAULT_BRAND, raw)
    data['_base_dir'] = base_dir
    data['_path'] = abs_path
    assets = data.get('assets', {})
    if assets.get('icon'):
        assets['icon'] = resolve_asset(assets['icon'], base_dir)
    if assets.get('hero_wallpaper'):
        assets['hero_wallpaper'] = resolve_asset(assets['hero_wallpaper'], base_dir)
    acc = {}
    for k, v in (assets.get('accent_wallpapers') or {}).items():
        acc[k] = resolve_asset(v, base_dir)
    assets['accent_wallpapers'] = acc
    assets['screenshots'] = _resolve_asset_list(assets.get('screenshots'), base_dir)
    assets['logos'] = _resolve_asset_list(assets.get('logos'), base_dir)
    data['assets'] = assets
    return data


def ensure_compiled(ab_root, names=None):
    """Auto-compile any missing or stale Swift binaries under apple-bento/bin/ via tools/compile.sh."""
    import subprocess
    bin_dir = os.path.join(ab_root, 'bin')
    src_dir = os.path.join(ab_root, 'src')
    if names is None:
        names = [os.path.splitext(f)[0] for f in os.listdir(src_dir) if f.endswith('.swift')]
    stale = []
    for n in names:
        bin_path = os.path.join(bin_dir, n)
        src_path = os.path.join(src_dir, f'{n}.swift')
        if not os.path.isfile(bin_path):
            stale.append(n)
        elif os.path.isfile(src_path) and os.path.getmtime(src_path) > os.path.getmtime(bin_path):
            stale.append(n)
    if stale:
        compile_sh = os.path.join(ab_root, 'tools', 'compile.sh')
        subprocess.run(['bash', compile_sh] + stale, check=True)
