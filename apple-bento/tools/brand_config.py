#!/usr/bin/env python3
"""Shared brand.json loader for Apple Bento v3 Kit.

Resolves relative asset paths against the directory containing brand.json, and provides safe defaults
when no brand.json is supplied."""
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
    },
    'proper_nouns': [],
}


def _deep_merge(base, override):
    out = dict(base)
    for k, v in (override or {}).items():
        if isinstance(v, dict) and isinstance(out.get(k), dict):
            out[k] = _deep_merge(out[k], v)
        else:
            out[k] = v
    return out


def resolve_asset(path, base_dir):
    if not path:
        return ''
    p = os.path.expanduser(path)
    if os.path.isabs(p):
        return p
    return os.path.normpath(os.path.join(base_dir, p))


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
    data['assets'] = assets
    return data


def ensure_compiled(ab_root, names=None):
    """Auto-compile any missing Swift binaries under apple-bento/bin/ via tools/compile.sh."""
    import subprocess
    bin_dir = os.path.join(ab_root, 'bin')
    src_dir = os.path.join(ab_root, 'src')
    if names is None:
        names = [os.path.splitext(f)[0] for f in os.listdir(src_dir) if f.endswith('.swift')]
    missing = [n for n in names if not os.path.isfile(os.path.join(bin_dir, n))]
    if missing:
        compile_sh = os.path.join(ab_root, 'tools', 'compile.sh')
        subprocess.run(['bash', compile_sh] + missing, check=True)
