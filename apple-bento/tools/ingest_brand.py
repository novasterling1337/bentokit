#!/usr/bin/env python3
"""Multi-Source Brand-Asset Ingestion Engine for BentoKit.

Ingests brand identity, icons, colors, typography, wallpapers, logos, and screenshots from ANY
combination of:
  --package <dir>       existing brand package directory (brand.json, tokens.json, palette.json, CSS, assets)
  --repo <dir>          code repository (.icon, .appiconset, .icns, .colorset, Swift, CSS, Tailwind, images)
  --app <MyApp.app>     installed macOS .app bundle (Info.plist, .icon/.icns, bundled fonts & wallpapers)
  --web-dir <dir>       local web app / static site (index.html, manifest.json, CSS, Tailwind, images)
  --url <https://...>   live website (strict http/https allowlist, 10s timeout, 2MB cap, untrusted data)

Writes:
  <out>/brand.json
  <out>/brand-assets/...
  <out>/brand-ingestion-report.json

usage:
  python3 apple-bento/tools/ingest_brand.py --repo /path/to/repo --out ./brand-out [--generate-wallpapers]
"""
import argparse
import hashlib
import ipaddress
import json
import os
import plistlib
import re
import shutil
import socket
import subprocess
import sys
import tempfile
import urllib.parse
import urllib.request
from html.parser import HTMLParser

from PIL import Image

HERE = os.path.dirname(os.path.abspath(__file__))
AB = os.path.normpath(os.path.join(HERE, '..'))
sys.path.insert(0, HERE)

from brand_config import DEFAULT_BRAND, ensure_compiled  # noqa: E402
from palette_math import harmonize_brand_palette, parse_color  # noqa: E402

SKIP_DIRS = {
    '.git', 'node_modules', '.build', 'DerivedData', 'build', 'dist', '.next', '.nuxt',
    'target', '__pycache__', '.venv', 'venv', 'Pods', 'Carthage', '.swiftpm', '.cache',
    'brand-assets', '.bento-work',
}
IMG_EXTS = {'.png', '.jpg', '.jpeg', '.webp'}
FONT_EXTS = {'.otf', '.ttf', '.woff2'}
SCREENSHOT_DIR_HINTS = ('screenshots', 'screenshot', 'docs/assets', 'docs/images', 'public', 'fastlane', 'captures', 'previews')
WALLPAPER_HINTS = ('wall', 'backdrop', 'hero', 'sky', 'gradient', 'banner', 'bg', 'cover')
LOGO_HINTS = ('logo', 'wordmark', 'mark', 'brand')

CSS_VAR_RE = re.compile(r'(--[A-Za-z0-9_-]+)\s*:\s*([^;}{]+);')
CSS_FONT_FAMILY_RE = re.compile(r'font-family\s*:\s*([^;}{]+);', re.IGNORECASE)
CSS_FONT_FACE_RE = re.compile(r'@font-face\s*\{([^}]+)\}', re.IGNORECASE | re.DOTALL)
HEX_RE = re.compile(r'#([0-9A-Fa-f]{6})\b')
SWIFT_RGB_RE = re.compile(
    r'(?:Color|NSColor|UIColor)\s*\([^)]*?(?:srgbRed|red)\s*:\s*([0-9.]+)(?:\s*/\s*255(?:\.0)?)?\s*,\s*green\s*:\s*([0-9.]+)(?:\s*/\s*255(?:\.0)?)?\s*,\s*blue\s*:\s*([0-9.]+)(?:\s*/\s*255(?:\.0)?)?',
    re.IGNORECASE,
)
SWIFT_HEX_CALL_RE = re.compile(r'(?:Color|NSColor|UIColor)\s*\(\s*(?:hex\s*:\s*)?["\'](#?[0-9A-Fa-f]{6})["\']')
SWIFT_DECL_LINE_RE = re.compile(r'(?:let|var|static\s+let)\s+([A-Za-z0-9_]+)\s*(?::[^=]+)?=\s*(.+)')
TAILWIND_KV_RE = re.compile(r'["\']?([A-Za-z0-9_-]+)["\']?\s*:\s*["\'](#?[0-9A-Fa-f]{3,8}|(?:rgba?|hsla?|oklch)\([^)]+\))["\']')

MAX_HTTP_BYTES = 2 * 1024 * 1024
HTTP_TIMEOUT = 10
USER_AGENT = 'BentoKit-BrandIngest/4.0 (+https://gitlab.com/droppyformac1/bentokit)'


def _safe_filename(name, default='asset'):
    base = os.path.basename(str(name or '')).strip()
    cleaned = re.sub(r'[^A-Za-z0-9._-]+', '-', base).strip('.-')
    return cleaned or default


def _safe_contained_path(root_dir, rel_or_path, base_dir=None):
    """Resolve rel_or_path strictly inside root_dir, rejecting traversal and escaping symlinks."""
    if not isinstance(rel_or_path, str):
        return None
    raw = rel_or_path.strip()
    if not raw or '\x00' in raw:
        return None
    real_root = os.path.realpath(root_dir)
    if os.path.isabs(raw):
        cand = raw
    else:
        join_base = base_dir if base_dir is not None else root_dir
        cand = os.path.join(join_base, raw)
    real_cand = os.path.realpath(cand)
    try:
        if os.path.commonpath([real_root, real_cand]) != real_root:
            return None
    except ValueError:
        return None
    if real_cand == real_root:
        return None
    return real_cand


def _sanitize_text(val, max_len=160):
    if not isinstance(val, str):
        return ''
    cleaned = re.sub(r'[\x00-\x1f\x7f]+', ' ', val).strip()
    cleaned = cleaned.replace('\u2014', '-').replace('\u2013', '-')
    return cleaned[:max_len].strip()


def _file_sha256(path):
    h = hashlib.sha256()
    with open(path, 'rb') as f:
        for chunk in iter(lambda: f.read(65536), b''):
            h.update(chunk)
    return h.hexdigest()


def _image_size(path):
    try:
        with Image.open(path) as im:
            im.load()
            return im.width, im.height
    except Exception:
        return None


def _walk_files(root_dir, max_depth=5):
    root_dir = os.path.abspath(root_dir)
    base_depth = root_dir.rstrip(os.sep).count(os.sep)
    for root, dirs, files in os.walk(root_dir):
        depth = root.rstrip(os.sep).count(os.sep) - base_depth
        dirs[:] = sorted(d for d in dirs if d not in SKIP_DIRS and not d.startswith('.git'))
        if depth >= max_depth:
            dirs[:] = []
        yield root, dirs, sorted(files)


def _find_ictool():
    env_p = os.environ.get('ICTOOL')
    if env_p and os.path.isfile(env_p) and os.access(env_p, os.X_OK):
        return env_p
    try:
        dev = subprocess.check_output(['xcode-select', '-p'], text=True, stderr=subprocess.DEVNULL, timeout=4).strip()
        cand = os.path.normpath(os.path.join(dev, '..', 'Applications', 'Icon Composer.app', 'Contents', 'Executables', 'ictool'))
        if os.path.isfile(cand) and os.access(cand, os.X_OK):
            return cand
    except Exception:
        pass
    for p in (
        '/Applications/Xcode.app/Contents/Applications/Icon Composer.app/Contents/Executables/ictool',
        '/Applications/Xcode-beta.app/Contents/Applications/Icon Composer.app/Contents/Executables/ictool',
        '/Applications/Icon Composer.app/Contents/Executables/ictool',
    ):
        if os.path.isfile(p) and os.access(p, os.X_OK):
            return p
    return None


def _render_icon_bundle(icon_bundle, out_png, width=512):
    if not _find_ictool():
        return False, 'ictool not installed'
    make_icon_py = os.path.join(HERE, 'make_icon.py')
    if not os.path.isfile(make_icon_py):
        return False, 'make_icon.py missing'
    try:
        r = subprocess.run(
            [sys.executable, make_icon_py, 'render', icon_bundle, out_png, '--width', str(width)],
            capture_output=True, text=True, timeout=30, check=False,
        )
        if r.returncode == 0 and _image_size(out_png):
            return True, 'rendered via ictool'
        return False, (r.stderr or r.stdout or f'exit {r.returncode}').strip()[:200]
    except Exception as e:
        return False, str(e)


def _convert_icns_to_png(icns_path, out_png):
    sips = shutil.which('sips')
    if not sips:
        return False, 'sips not available'
    try:
        os.makedirs(os.path.dirname(os.path.abspath(out_png)), exist_ok=True)
        r = subprocess.run(
            [sips, '-s', 'format', 'png', icns_path, '--out', out_png],
            capture_output=True, text=True, timeout=15, check=False,
        )
        if r.returncode == 0 and _image_size(out_png):
            return True, 'extracted via sips'
        return False, (r.stderr or r.stdout or f'exit {r.returncode}').strip()[:200]
    except Exception as e:
        return False, str(e)


def _pick_best_appiconset_png(appiconset_dir):
    contents = os.path.join(appiconset_dir, 'Contents.json')
    candidates = []
    if os.path.isfile(contents):
        try:
            data = json.load(open(contents, encoding='utf-8'))
            for item in data.get('images') or []:
                fn = item.get('filename')
                if not fn:
                    continue
                fp = _safe_contained_path(appiconset_dir, fn)
                if fp and os.path.isfile(fp):
                    sz = _image_size(fp)
                    if sz:
                        candidates.append((sz[0] * sz[1], sz[0], fp))
        except Exception:
            pass
    if not candidates:
        for fn in os.listdir(appiconset_dir):
            if fn.lower().endswith('.png'):
                fp = os.path.join(appiconset_dir, fn)
                sz = _image_size(fp)
                if sz:
                    candidates.append((sz[0] * sz[1], sz[0], fp))
    if not candidates:
        return None
    candidates.sort(key=lambda x: (-x[0], -x[1]))
    return candidates[0][2]


def _parse_xcassets_component(val):
    if isinstance(val, (int, float)):
        v = float(val)
        return v if v <= 1.0 else v / 255.0
    s = str(val).strip()
    if s.lower().startswith('0x'):
        return int(s, 16) / 255.0
    v = float(s)
    return v if v <= 1.0 else v / 255.0


def _parse_colorset(colorset_dir):
    """Parse an Xcode .colorset/Contents.json into semantic color candidates."""
    contents = os.path.join(colorset_dir, 'Contents.json')
    if not os.path.isfile(contents):
        return []
    token_name = os.path.splitext(os.path.basename(colorset_dir))[0]
    out = []
    try:
        data = json.load(open(contents, encoding='utf-8'))
    except Exception:
        return []
    for entry in data.get('colors') or []:
        col = entry.get('color') or {}
        comps = col.get('components') or {}
        if not comps:
            continue
        apps = [a.get('value', '') for a in (entry.get('appearances') or []) if isinstance(a, dict)]
        suffix = '-dark' if 'dark' in apps else '-universal'
        try:
            r = _parse_xcassets_component(comps.get('red', 0))
            g = _parse_xcassets_component(comps.get('green', 0))
            b = _parse_xcassets_component(comps.get('blue', 0))
            hx = parse_color(f'srgb:{r:.6f},{g:.6f},{b:.6f}')
            if hx:
                out.append({
                    'hex': hx,
                    'source': 'xcassets',
                    'name': f'{token_name}{suffix}',
                    'weight': 2.0 if suffix == '-universal' else 1.2,
                    'origin': contents,
                })
        except Exception:
            continue
    return out


def _parse_css_text(css_text, origin):
    colors = []
    fonts = []
    for m in CSS_VAR_RE.finditer(css_text):
        var_name = m.group(1).strip()
        raw_val = m.group(2).strip()
        hx = parse_color(raw_val)
        if not hx:
            # Check for embedded hex or functional color inside a shorthand value
            mh = HEX_RE.search(raw_val)
            if mh:
                hx = '#' + mh.group(1).upper()
        if hx:
            low = var_name.lower()
            is_semantic = any(k in low for k in ('primary', 'accent', 'brand', 'secondary', 'surface', 'bg', 'background', 'tint', 'ink', 'text', 'theme'))
            colors.append({
                'hex': hx,
                'source': 'css_token' if is_semantic else 'raw_hex',
                'name': var_name,
                'weight': 2.5 if is_semantic else 0.8,
                'origin': origin,
            })
    for m in CSS_FONT_FACE_RE.finditer(css_text):
        fm = CSS_FONT_FAMILY_RE.search(m.group(1))
        if fm:
            fam = fm.group(1).split(',')[0].strip().strip('"\'')
            if fam:
                fonts.append(fam)
    for m in CSS_FONT_FAMILY_RE.finditer(css_text):
        for raw_fam in m.group(1).split(','):
            fam = raw_fam.strip().strip('"\'')
            low = fam.lower()
            if not fam or low in ('sans-serif', 'serif', 'monospace', 'system-ui', '-apple-system', 'blinkmacsystemfont', 'ui-sans-serif', 'ui-monospace', 'inherit', 'initial'):
                continue
            if fam.startswith('var('):
                continue
            fonts.append(fam)
            break
    return colors, fonts


def _parse_swift_colors(text, origin):
    out = []
    for line in text.splitlines():
        name = ''
        dm = SWIFT_DECL_LINE_RE.search(line)
        if dm:
            name = dm.group(1)
        m = SWIFT_RGB_RE.search(line)
        if m:
            try:
                vals = [float(m.group(i)) for i in (1, 2, 3)]
                if '/ 255' in m.group(0) or '/255' in m.group(0) or max(vals) > 1.0:
                    r, g, b = vals
                else:
                    r, g, b = [v * 255.0 for v in vals]
                hx = parse_color(f'rgb({r:.2f}, {g:.2f}, {b:.2f})')
                if hx:
                    out.append({'hex': hx, 'source': 'swift_token', 'name': name or 'swift_rgb', 'weight': 1.8, 'origin': origin})
            except Exception:
                pass
            continue
        hm = SWIFT_HEX_CALL_RE.search(line)
        if hm:
            hx = parse_color(hm.group(1))
            if hx:
                out.append({'hex': hx, 'source': 'swift_token', 'name': name or 'swift_hex', 'weight': 2.0, 'origin': origin})
    return out


def _parse_tailwind_config(text, origin):
    out = []
    for m in TAILWIND_KV_RE.finditer(text):
        key, val = m.group(1), m.group(2)
        hx = parse_color(val)
        if hx:
            out.append({'hex': hx, 'source': 'tailwind', 'name': key, 'weight': 2.0, 'origin': origin})
    return out


def _parse_w3c_design_tokens(obj, origin, prefix=''):
    """Recursively extract colors and fonts from W3C Design Tokens (tokens.json / palette.json)."""
    colors = []
    fonts = []
    if isinstance(obj, dict):
        val = obj.get('$value') if '$value' in obj else obj.get('value')
        typ = str(obj.get('$type') or obj.get('type') or '').lower()
        if isinstance(val, str):
            hx = parse_color(val)
            if hx and (typ in ('', 'color', 'colour') or 'color' in prefix.lower() or 'brand' in prefix.lower() or 'primary' in prefix.lower() or 'accent' in prefix.lower() or 'surface' in prefix.lower()):
                colors.append({'hex': hx, 'source': 'design_token', 'name': prefix or 'token', 'weight': 2.5, 'origin': origin})
            elif typ in ('fontfamily', 'font-family') or 'font' in prefix.lower():
                if not hx and len(val) < 64:
                    fonts.append(val.split(',')[0].strip().strip('"\''))
        elif isinstance(val, list) and (typ in ('fontfamily', 'font-family') or 'font' in prefix.lower()):
            for item in val:
                if isinstance(item, str) and item.strip():
                    fonts.append(item.strip().strip('"\''))
                    break
        for k, v in obj.items():
            if k.startswith('$') or k in ('value', 'type', 'description'):
                continue
            sub_prefix = f'{prefix}.{k}' if prefix else k
            if isinstance(v, str):
                hx = parse_color(v)
                if hx:
                    colors.append({'hex': hx, 'source': 'design_token', 'name': sub_prefix, 'weight': 2.2, 'origin': origin})
            elif isinstance(v, (dict, list)):
                sc, sf = _parse_w3c_design_tokens(v, origin, sub_prefix)
                colors.extend(sc)
                fonts.extend(sf)
    elif isinstance(obj, list):
        for idx, v in enumerate(obj):
            if isinstance(v, str):
                hx = parse_color(v)
                if hx:
                    colors.append({'hex': hx, 'source': 'design_token', 'name': f'{prefix}[{idx}]', 'weight': 1.5, 'origin': origin})
            elif isinstance(v, dict):
                sc, sf = _parse_w3c_design_tokens(v, origin, f'{prefix}[{idx}]')
                colors.extend(sc)
                fonts.extend(sf)
    return colors, fonts


class _HTMLBrandParser(HTMLParser):
    def __init__(self):
        super().__init__(convert_charrefs=True)
        self.in_title = False
        self.in_style = False
        self.title_parts = []
        self.styles = []
        self.meta = {}
        self.links = []

    def handle_starttag(self, tag, attrs):
        t = tag.lower()
        ad = {k.lower(): (v or '') for k, v in attrs}
        if t == 'title':
            self.in_title = True
        elif t == 'style':
            self.in_style = True
        elif t == 'meta':
            name = (ad.get('name') or ad.get('property') or '').lower().strip()
            content = ad.get('content', '').strip()
            if name and content and name not in self.meta:
                self.meta[name] = content
        elif t == 'link':
            rel = (ad.get('rel') or '').lower().strip()
            href = (ad.get('href') or '').strip()
            if rel and href:
                self.links.append({'rel': rel, 'href': href, 'sizes': ad.get('sizes', ''), 'type': ad.get('type', '')})

    def handle_endtag(self, tag):
        t = tag.lower()
        if t == 'title':
            self.in_title = False
        elif t == 'style':
            self.in_style = False

    def handle_data(self, data):
        if self.in_title:
            self.title_parts.append(data)
        elif self.in_style:
            self.styles.append(data)

    @property
    def title(self):
        return _sanitize_text(' '.join(self.title_parts))


def _validate_public_http_url(url):
    parsed = urllib.parse.urlparse(url)
    if parsed.scheme.lower() not in ('http', 'https'):
        raise ValueError(f'disallowed URL scheme: {parsed.scheme!r} (only http and https allowed)')
    host = (parsed.hostname or '').strip().lower()
    if not host or host in ('localhost', 'localhost.localdomain') or host.endswith('.local'):
        raise ValueError(f'disallowed host: {host!r}')
    try:
        infos = socket.getaddrinfo(host, parsed.port or (443 if parsed.scheme == 'https' else 80), type=socket.SOCK_STREAM)
    except socket.gaierror as e:
        raise ValueError(f'cannot resolve host {host!r}: {e}')
    for _, _, _, _, sockaddr in infos:
        ip = ipaddress.ip_address(sockaddr[0])
        if isinstance(ip, ipaddress.IPv6Address) and ip.ipv4_mapped is not None:
            ip = ip.ipv4_mapped
        if (not ip.is_global or ip.is_private or ip.is_loopback or ip.is_link_local
                or ip.is_multicast or ip.is_reserved or ip.is_unspecified):
            raise ValueError(f'disallowed non-public IP address for host {host!r}')
    return parsed.geturl()


class _SafeRedirectHandler(urllib.request.HTTPRedirectHandler):
    def redirect_request(self, req, fp, code, msg, headers, newurl):
        joined = urllib.parse.urljoin(req.full_url, newurl)
        _validate_public_http_url(joined)
        return super().redirect_request(req, fp, code, msg, headers, joined)


def _http_fetch(url, max_bytes=MAX_HTTP_BYTES, timeout=HTTP_TIMEOUT):
    safe_url = _validate_public_http_url(url)
    opener = urllib.request.build_opener(_SafeRedirectHandler())
    req = urllib.request.Request(safe_url, headers={'User-Agent': USER_AGENT, 'Accept': '*/*'})
    with opener.open(req, timeout=timeout) as resp:
        final_url = _validate_public_http_url(resp.geturl())
        ctype = (resp.headers.get('Content-Type') or '').lower()
        data = resp.read(max_bytes + 1)
        if len(data) > max_bytes:
            raise ValueError(f'response exceeded {max_bytes} byte cap')
        return data, ctype, final_url


class BrandIngestor:
    def __init__(self, out_dir):
        self.out_dir = os.path.abspath(out_dir)
        self.assets_dir = os.path.join(self.out_dir, 'brand-assets')
        os.makedirs(self.assets_dir, exist_ok=True)
        self.seen_hashes = {}
        self.meta = {
            'name': '',
            'hero_word': '',
            'version': '',
            'channel': 'Release',
            'tagline': '',
            'social_handle': '',
            'bundle_id': '',
            'proper_nouns': [],
        }
        self.existing_brand = None
        self.color_candidates = []
        self.fonts = []
        self.staged_fonts = []
        self.icon_path = ''
        self.icon_provenance = None
        self.logos = []
        self.wallpapers = []
        self.screenshots = []
        self.sources_ingested = []
        self.warnings = []
        self.provenance = {
            'icons': [],
            'logos': [],
            'wallpapers': [],
            'screenshots': [],
            'fonts': [],
            'tokens': [],
        }

    def _stage_file(self, src_path, dest_name, category, origin_desc):
        if not os.path.isfile(src_path):
            return ''
        sha = _file_sha256(src_path)
        if sha in self.seen_hashes and category != 'icon':
            return self.seen_hashes[sha]
        safe_name = _safe_filename(dest_name)
        dst = os.path.join(self.assets_dir, safe_name)
        if os.path.exists(dst) and _file_sha256(dst) != sha and category != 'icon':
            stem, ext = os.path.splitext(safe_name)
            dst = os.path.join(self.assets_dir, f'{stem}-{sha[:6]}{ext}')
        shutil.copy2(src_path, dst)
        rel = os.path.relpath(dst, self.out_dir)
        self.seen_hashes[sha] = rel
        rec = {'staged': rel, 'source': origin_desc, 'sha256': sha[:16]}
        sz = _image_size(dst)
        if sz:
            rec['size'] = [sz[0], sz[1]]
        self.provenance.setdefault(category, []).append(rec)
        return rel

    def _stage_icon_from_path(self, src_path, origin_desc, priority=50):
        if self.icon_provenance and self.icon_provenance.get('priority', 0) >= priority:
            return False
        dst = os.path.join(self.assets_dir, 'app-icon.png')
        low = src_path.lower()
        ok = False
        method = ''
        if os.path.isdir(src_path) and low.endswith('.icon'):
            ok, method = _render_icon_bundle(src_path, dst, width=512)
        elif os.path.isdir(src_path) and low.endswith('.appiconset'):
            best = _pick_best_appiconset_png(src_path)
            if best:
                shutil.copy2(best, dst)
                ok, method = True, f'appiconset ({os.path.basename(best)})'
        elif low.endswith('.icns'):
            ok, method = _convert_icns_to_png(src_path, dst)
        elif os.path.isfile(src_path) and _image_size(src_path):
            try:
                with Image.open(src_path) as im:
                    im.convert('RGBA').save(dst, format='PNG')
                ok, method = True, 'direct image'
            except Exception as e:
                ok, method = False, str(e)
        if ok and _image_size(dst):
            rel = os.path.relpath(dst, self.out_dir)
            sz = _image_size(dst)
            self.icon_path = dst
            self.icon_provenance = {
                'staged': rel,
                'source': origin_desc,
                'method': method,
                'size': list(sz),
                'priority': priority,
            }
            self.provenance['icons'].append(dict(self.icon_provenance))
            return True
        if method:
            self.warnings.append(f'icon skipped ({origin_desc}): {method}')
        return False

    def _add_colors(self, items):
        for item in items:
            hx = parse_color(item.get('hex') or item.get('value') or '')
            if not hx:
                continue
            rec = {
                'hex': hx,
                'source': item.get('source', 'raw_hex'),
                'name': item.get('name', ''),
                'weight': float(item.get('weight', 1.0)),
                'origin': item.get('origin', ''),
            }
            self.color_candidates.append(rec)
            if len(self.provenance['tokens']) < 80:
                self.provenance['tokens'].append(rec)

    def _set_meta_if_empty(self, key, val):
        cleaned = _sanitize_text(val) if isinstance(val, str) else val
        if cleaned and not self.meta.get(key):
            self.meta[key] = cleaned

    def _maybe_stage_image(self, full_path, rel_hint, origin_label):
        sz = _image_size(full_path)
        if not sz:
            return
        w, h = sz
        low = rel_hint.lower()
        base = os.path.basename(full_path)
        if any(k in low for k in LOGO_HINTS) and max(w, h) >= 128 and len(self.logos) < 8:
            rel = self._stage_file(full_path, f'logo-{base}', 'logos', origin_label)
            if rel and rel not in self.logos:
                self.logos.append(rel)
            if w == h and w >= 128:
                self._stage_icon_from_path(full_path, origin_label, priority=40)
            return
        if any(k in low for k in WALLPAPER_HINTS) and w >= 1200 and h >= 650 and len(self.wallpapers) < 6:
            rel = self._stage_file(full_path, f'wallpaper-{len(self.wallpapers) + 1}-{base}', 'wallpapers', origin_label)
            if rel and rel not in self.wallpapers:
                self.wallpapers.append(rel)
            return
        if any(k in low for k in SCREENSHOT_DIR_HINTS) and w >= 500 and h >= 300 and len(self.screenshots) < 12:
            rel = self._stage_file(full_path, f'screenshot-{len(self.screenshots) + 1}-{base}', 'screenshots', origin_label)
            if rel and rel not in self.screenshots:
                self.screenshots.append(rel)

    def _ingest_brand_json_file(self, bp, root_dir, origin_prefix, raw_data=None):
        raw = raw_data if raw_data is not None else json.load(open(bp, encoding='utf-8'))
        if not isinstance(raw, dict):
            return
        if raw.get('name') and not self.existing_brand:
            cleaned_name = _sanitize_text(raw['name'])
            if cleaned_name:
                self.meta['name'] = cleaned_name
        self.existing_brand = raw
        for k in ('name', 'hero_word', 'version', 'channel', 'tagline', 'social_handle'):
            self._set_meta_if_empty(k, raw.get(k, ''))
        if isinstance(raw.get('proper_nouns'), list):
            self.meta['proper_nouns'].extend(str(x) for x in raw['proper_nouns'] if x)
        cols = raw.get('colors') or {}
        for ck in ('primary', 'secondary', 'surface_dark', 'surface_light'):
            if cols.get(ck):
                self._add_colors([{'hex': cols[ck], 'source': 'brand_json', 'name': ck, 'weight': 4.0, 'origin': bp}])
        for idx, gcol in enumerate(cols.get('accent_gradient') or []):
            self._add_colors([{'hex': gcol, 'source': 'brand_json', 'name': f'accent_gradient_{idx}', 'weight': 2.5, 'origin': bp}])
        typo = raw.get('typography') or {}
        if typo.get('display'):
            self.fonts.insert(0, str(typo['display']))
        assets = raw.get('assets') or {}
        if assets.get('icon'):
            ip = _safe_contained_path(root_dir, assets['icon'])
            if ip is None:
                self.warnings.append(f'ignored escaping icon path in {origin_prefix}: {assets["icon"]}')
            elif os.path.exists(ip):
                self._stage_icon_from_path(ip, f'{origin_prefix}:icon', priority=95)
        if assets.get('hero_wallpaper'):
            wp = _safe_contained_path(root_dir, assets['hero_wallpaper'])
            if wp is None:
                self.warnings.append(f'ignored escaping hero_wallpaper path in {origin_prefix}: {assets["hero_wallpaper"]}')
            elif os.path.isfile(wp):
                rel = self._stage_file(wp, f'wallpaper-hero{os.path.splitext(wp)[1] or ".png"}', 'wallpapers', f'{origin_prefix}:hero_wallpaper')
                if rel and rel not in self.wallpapers:
                    self.wallpapers.insert(0, rel)
        for ak, av in (assets.get('accent_wallpapers') or {}).items():
            ap_ = _safe_contained_path(root_dir, av)
            if ap_ is None:
                self.warnings.append(f'ignored escaping accent_wallpaper path in {origin_prefix} ({ak}): {av}')
            elif os.path.isfile(ap_):
                rel = self._stage_file(ap_, f'wallpaper-{_safe_filename(ak)}{os.path.splitext(ap_)[1] or ".png"}', 'wallpapers', f'{origin_prefix}:accent:{ak}')
                if rel and rel not in self.wallpapers:
                    self.wallpapers.append(rel)

    def ingest_package(self, pkg_dir):
        pkg_dir = os.path.abspath(pkg_dir)
        if not os.path.isdir(pkg_dir):
            raise SystemExit(f'ingest_brand: package directory not found: {pkg_dir}')
        self.sources_ingested.append({'type': 'package', 'path': pkg_dir})

        # 1. Existing brand.json
        for bn in ('brand.json', 'brand.example.json'):
            bp = _safe_contained_path(pkg_dir, bn)
            if bp and os.path.isfile(bp):
                try:
                    self._ingest_brand_json_file(bp, pkg_dir, origin_prefix=f'package:{bn}')
                    break
                except Exception as e:
                    self.warnings.append(f'package brand.json parse error ({bp}): {e}')

        # 2. Walk package files for design tokens, CSS, icons, wallpapers, screenshots, fonts
        for root, dirs, files in _walk_files(pkg_dir, max_depth=4):
            for d in list(dirs):
                full_d = os.path.join(root, d)
                safe_d = _safe_contained_path(pkg_dir, full_d)
                if not safe_d:
                    dirs.remove(d)
                    continue
                if d.endswith('.icon') and os.path.isfile(os.path.join(safe_d, 'icon.json')):
                    self._stage_icon_from_path(safe_d, f'package:{os.path.relpath(full_d, pkg_dir)}', priority=90)
                    dirs.remove(d)
                elif d.endswith('.appiconset'):
                    self._stage_icon_from_path(safe_d, f'package:{os.path.relpath(full_d, pkg_dir)}', priority=85)
                    dirs.remove(d)
            for fn in files:
                full = os.path.join(root, fn)
                safe_full = _safe_contained_path(pkg_dir, full)
                if not safe_full:
                    continue
                rel = os.path.relpath(full, pkg_dir)
                low = fn.lower()
                ext = os.path.splitext(low)[1]
                if low in ('tokens.json', 'design-tokens.json', 'palette.json', 'colors.json', 'theme.json'):
                    try:
                        data = json.load(open(safe_full, encoding='utf-8'))
                        cs, fs = _parse_w3c_design_tokens(data, f'package:{rel}')
                        self._add_colors(cs)
                        self.fonts.extend(fs)
                    except Exception as e:
                        self.warnings.append(f'token file parse error ({rel}): {e}')
                elif ext in ('.css', '.scss'):
                    try:
                        txt = open(safe_full, 'r', encoding='utf-8', errors='ignore').read(131072)
                        cs, fs = _parse_css_text(txt, f'package:{rel}')
                        self._add_colors(cs)
                        self.fonts.extend(fs)
                    except Exception:
                        pass
                elif ext == '.icns':
                    self._stage_icon_from_path(safe_full, f'package:{rel}', priority=80)
                elif ext == '.svg' and any(k in low for k in LOGO_HINTS + ('icon',)):
                    staged = self._stage_file(safe_full, f'logo-{fn}', 'logos', f'package:{rel}')
                    if staged and staged not in self.logos:
                        self.logos.append(staged)
                elif ext in FONT_EXTS:
                    staged = self._stage_file(safe_full, f'font-{fn}', 'fonts', f'package:{rel}')
                    if staged:
                        self.staged_fonts.append(staged)
                elif ext in IMG_EXTS:
                    if 'icon' in low:
                        sz = _image_size(safe_full)
                        if sz and sz[0] == sz[1] and sz[0] >= 128:
                            self._stage_icon_from_path(safe_full, f'package:{rel}', priority=75)
                    self._maybe_stage_image(safe_full, rel, f'package:{rel}')

    def ingest_repo(self, repo_dir):
        repo_dir = os.path.abspath(repo_dir)
        if not os.path.isdir(repo_dir):
            raise SystemExit(f'ingest_brand: repo directory not found: {repo_dir}')
        self.sources_ingested.append({'type': 'repo', 'path': repo_dir})
        self._set_meta_if_empty('name', os.path.basename(repo_dir))

        # Check package.json for web/JS metadata
        pkg_json = os.path.join(repo_dir, 'package.json')
        if os.path.isfile(pkg_json):
            try:
                pj = json.load(open(pkg_json, encoding='utf-8'))
                if pj.get('displayName') or pj.get('name'):
                    self.meta['name'] = _sanitize_text(pj.get('displayName') or pj.get('name'))
                self._set_meta_if_empty('version', str(pj.get('version') or ''))
                self._set_meta_if_empty('tagline', str(pj.get('description') or ''))
            except Exception:
                pass

        # Git latest tag for version fallback
        if not self.meta['version']:
            try:
                r = subprocess.run(['git', '-C', repo_dir, 'describe', '--tags', '--abbrev=0'],
                                   capture_output=True, text=True, timeout=4, check=False)
                if r.returncode == 0 and r.stdout.strip():
                    self._set_meta_if_empty('version', r.stdout.strip().lstrip('vV'))
            except Exception:
                pass

        for root, dirs, files in _walk_files(repo_dir, max_depth=5):
            for d in list(dirs):
                full_d = os.path.join(root, d)
                rel_d = os.path.relpath(full_d, repo_dir)
                if d.endswith('.icon') and os.path.isfile(os.path.join(full_d, 'icon.json')):
                    self._stage_icon_from_path(full_d, f'repo:{rel_d}', priority=88)
                    dirs.remove(d)
                elif d.endswith('.appiconset'):
                    self._stage_icon_from_path(full_d, f'repo:{rel_d}', priority=82)
                    dirs.remove(d)
                elif d.endswith('.colorset'):
                    self._add_colors(_parse_colorset(full_d))
                    dirs.remove(d)

            for fn in files:
                full = os.path.join(root, fn)
                rel = os.path.relpath(full, repo_dir)
                low = fn.lower()
                ext = os.path.splitext(low)[1]

                if low == 'info.plist' and not self.meta.get('bundle_id'):
                    try:
                        pl = plistlib.load(open(full, 'rb'))
                        dn = pl.get('CFBundleDisplayName') or pl.get('CFBundleName')
                        if isinstance(dn, str) and not dn.startswith('$('):
                            self.meta['name'] = _sanitize_text(dn)
                        ver = pl.get('CFBundleShortVersionString')
                        if isinstance(ver, str) and not ver.startswith('$('):
                            self._set_meta_if_empty('version', ver)
                        bid = pl.get('CFBundleIdentifier')
                        if isinstance(bid, str) and not bid.startswith('$('):
                            self._set_meta_if_empty('bundle_id', bid)
                    except Exception:
                        pass
                elif low in ('brand.json', 'tokens.json', 'design-tokens.json', 'palette.json'):
                    try:
                        data = json.load(open(full, encoding='utf-8'))
                        if low == 'brand.json' and isinstance(data, dict) and data.get('name'):
                            self._ingest_brand_json_file(full, os.path.dirname(full), origin_prefix=f'repo:{rel}', raw_data=data)
                        else:
                            cs, fs = _parse_w3c_design_tokens(data, f'repo:{rel}')
                            self._add_colors(cs)
                            self.fonts.extend(fs)
                    except Exception:
                        pass
                elif low.startswith('tailwind.config.') and ext in ('.js', '.ts', '.mjs', '.cjs'):
                    try:
                        txt = open(full, 'r', encoding='utf-8', errors='ignore').read(131072)
                        self._add_colors(_parse_tailwind_config(txt, f'repo:{rel}'))
                    except Exception:
                        pass
                elif ext in ('.css', '.scss'):
                    try:
                        txt = open(full, 'r', encoding='utf-8', errors='ignore').read(131072)
                        cs, fs = _parse_css_text(txt, f'repo:{rel}')
                        self._add_colors(cs)
                        self.fonts.extend(fs)
                    except Exception:
                        pass
                elif ext == '.swift' and any(k in rel.lower() for k in ('color', 'theme', 'brand', 'style', 'design', 'palette', 'appearance', 'token')):
                    try:
                        txt = open(full, 'r', encoding='utf-8', errors='ignore').read(131072)
                        self._add_colors(_parse_swift_colors(txt, f'repo:{rel}'))
                    except Exception:
                        pass
                elif ext == '.icns':
                    self._stage_icon_from_path(full, f'repo:{rel}', priority=76)
                elif ext in FONT_EXTS and len(self.staged_fonts) < 8:
                    staged = self._stage_file(full, f'font-{fn}', 'fonts', f'repo:{rel}')
                    if staged:
                        self.staged_fonts.append(staged)
                elif ext in IMG_EXTS:
                    if ('icon' in low or 'appicon' in low):
                        sz = _image_size(full)
                        if sz and sz[0] == sz[1] and sz[0] >= 128:
                            self._stage_icon_from_path(full, f'repo:{rel}', priority=60)
                    self._maybe_stage_image(full, rel, f'repo:{rel}')

    def ingest_app(self, app_path):
        app_path = os.path.abspath(app_path)
        if not os.path.isdir(app_path):
            raise SystemExit(f'ingest_brand: .app bundle not found: {app_path}')
        self.sources_ingested.append({'type': 'app', 'path': app_path})

        contents = os.path.join(app_path, 'Contents')
        res_dir = os.path.join(contents, 'Resources')
        plist_path = os.path.join(contents, 'Info.plist')
        icon_file_hint = ''
        icon_name_hint = ''

        if os.path.isfile(plist_path):
            try:
                pl = plistlib.load(open(plist_path, 'rb'))
                name = pl.get('CFBundleDisplayName') or pl.get('CFBundleName') or os.path.splitext(os.path.basename(app_path))[0]
                self._set_meta_if_empty('name', str(name))
                ver = pl.get('CFBundleShortVersionString') or pl.get('CFBundleVersion') or ''
                self._set_meta_if_empty('version', str(ver))
                self._set_meta_if_empty('bundle_id', str(pl.get('CFBundleIdentifier') or ''))
                icon_file_hint = str(pl.get('CFBundleIconFile') or '')
                icon_name_hint = str(pl.get('CFBundleIconName') or '')
            except Exception as e:
                self.warnings.append(f'Info.plist parse error ({plist_path}): {e}')
        else:
            self._set_meta_if_empty('name', os.path.splitext(os.path.basename(app_path))[0])

        if os.path.isdir(res_dir):
            # 1. Try .icon bundle first (highest quality macOS 26/27 icon)
            for item in sorted(os.listdir(res_dir)):
                full = _safe_contained_path(res_dir, item)
                if full and item.endswith('.icon') and os.path.isfile(os.path.join(full, 'icon.json')):
                    self._stage_icon_from_path(full, f'app:{item}', priority=92)
                    break

            # 2. Try declared CFBundleIconFile / CFBundleIconName .icns
            icns_candidates = []
            for hint in (icon_file_hint, icon_name_hint):
                if not hint:
                    continue
                if os.path.isabs(hint) or hint.startswith(('/', '\\')):
                    self.warnings.append(f'ignored unsafe Info.plist icon path: {hint}')
                    continue
                fn = hint if hint.lower().endswith('.icns') else f'{hint}.icns'
                cand = _safe_contained_path(res_dir, fn)
                if cand is None:
                    self.warnings.append(f'ignored escaping Info.plist icon path: {hint}')
                elif os.path.isfile(cand):
                    icns_candidates.append(cand)
            for item in sorted(os.listdir(res_dir)):
                if item.lower().endswith('.icns'):
                    p = _safe_contained_path(res_dir, item)
                    if p and p not in icns_candidates:
                        icns_candidates.append(p)
            for ic in icns_candidates:
                if self._stage_icon_from_path(ic, f'app:{os.path.basename(ic)}', priority=85):
                    break

            # 3. Scan Resources for bundled fonts & wallpapers
            for root, dirs, files in _walk_files(res_dir, max_depth=3):
                for fn in files:
                    full = os.path.join(root, fn)
                    rel = os.path.relpath(full, res_dir)
                    ext = os.path.splitext(fn.lower())[1]
                    if ext in FONT_EXTS and len(self.staged_fonts) < 8:
                        staged = self._stage_file(full, f'font-{fn}', 'fonts', f'app:Resources/{rel}')
                        if staged:
                            self.staged_fonts.append(staged)
                    elif ext in IMG_EXTS:
                        self._maybe_stage_image(full, rel, f'app:Resources/{rel}')

    def ingest_web_dir(self, web_dir):
        web_dir = os.path.abspath(web_dir)
        if not os.path.isdir(web_dir):
            raise SystemExit(f'ingest_brand: web directory not found: {web_dir}')
        self.sources_ingested.append({'type': 'web_dir', 'path': web_dir})

        # Parse index.html if present
        index_html = None
        for cand in ('index.html', 'public/index.html', 'src/index.html', 'docs/index.html'):
            p = os.path.join(web_dir, cand)
            if os.path.isfile(p):
                index_html = p
                break
        if index_html:
            self._ingest_html_local(index_html, web_dir)

        # Parse manifest.json / site.webmanifest
        for mf in ('manifest.json', 'site.webmanifest', 'public/manifest.json', 'public/site.webmanifest'):
            mp = os.path.join(web_dir, mf)
            if os.path.isfile(mp):
                self._ingest_manifest_local(mp, web_dir)

        # Scan CSS, Tailwind configs, and hero/OG/screenshot images
        for root, dirs, files in _walk_files(web_dir, max_depth=4):
            for fn in files:
                full = os.path.join(root, fn)
                rel = os.path.relpath(full, web_dir)
                low = fn.lower()
                ext = os.path.splitext(low)[1]
                if ext in ('.css', '.scss'):
                    try:
                        txt = open(full, 'r', encoding='utf-8', errors='ignore').read(131072)
                        cs, fs = _parse_css_text(txt, f'web:{rel}')
                        self._add_colors(cs)
                        self.fonts.extend(fs)
                    except Exception:
                        pass
                elif low.startswith('tailwind.config.') and ext in ('.js', '.ts', '.mjs', '.cjs'):
                    try:
                        txt = open(full, 'r', encoding='utf-8', errors='ignore').read(131072)
                        self._add_colors(_parse_tailwind_config(txt, f'web:{rel}'))
                    except Exception:
                        pass
                elif ext in IMG_EXTS:
                    if 'apple-touch-icon' in low or 'icon' in low:
                        sz = _image_size(full)
                        if sz and sz[0] == sz[1] and sz[0] >= 128:
                            self._stage_icon_from_path(full, f'web:{rel}', priority=68)
                    self._maybe_stage_image(full, rel, f'web:{rel}')

    def _resolve_web_local(self, href, html_dir, web_root):
        clean = href.split('?', 1)[0].split('#', 1)[0].strip()
        if not clean or clean.startswith(('http://', 'https://', 'data:', '//')):
            return None
        if clean.startswith('/'):
            cand = _safe_contained_path(web_root, clean.lstrip('/'))
        else:
            cand = _safe_contained_path(web_root, clean, base_dir=html_dir)
        return cand if (cand and os.path.isfile(cand)) else None

    def _ingest_html_local(self, html_path, web_root):
        try:
            html_text = open(html_path, 'r', encoding='utf-8', errors='ignore').read(MAX_HTTP_BYTES)
        except Exception as e:
            self.warnings.append(f'cannot read {html_path}: {e}')
            return
        parser = _HTMLBrandParser()
        parser.feed(html_text)
        html_dir = os.path.dirname(html_path)

        if parser.title:
            self._set_meta_if_empty('name', parser.title.split('|')[0].split(' - ')[0].strip())
        if parser.meta.get('description'):
            self._set_meta_if_empty('tagline', parser.meta['description'])
        if parser.meta.get('theme-color'):
            self._add_colors([{'hex': parser.meta['theme-color'], 'source': 'theme_color', 'name': 'theme-color', 'weight': 2.5, 'origin': html_path}])
        for st in parser.styles:
            cs, fs = _parse_css_text(st, f'web:{os.path.relpath(html_path, web_root)}:inline-style')
            self._add_colors(cs)
            self.fonts.extend(fs)
        og_img = parser.meta.get('og:image')
        if og_img:
            local_og = self._resolve_web_local(og_img, html_dir, web_root)
            if local_og:
                self._maybe_stage_image(local_og, 'hero-og-' + os.path.basename(local_og), f'web:{og_img}')
        for lk in parser.links:
            rel = lk['rel']
            local = self._resolve_web_local(lk['href'], html_dir, web_root)
            if not local:
                continue
            if 'stylesheet' in rel:
                try:
                    txt = open(local, 'r', encoding='utf-8', errors='ignore').read(131072)
                    cs, fs = _parse_css_text(txt, f'web:{os.path.relpath(local, web_root)}')
                    self._add_colors(cs)
                    self.fonts.extend(fs)
                except Exception:
                    pass
            elif 'manifest' in rel:
                self._ingest_manifest_local(local, web_root)
            elif 'apple-touch-icon' in rel or 'icon' in rel:
                self._stage_icon_from_path(local, f'web:{rel}:{lk["href"]}', priority=74 if 'apple-touch-icon' in rel else 62)

    def _ingest_manifest_local(self, manifest_path, web_root):
        try:
            data = json.load(open(manifest_path, encoding='utf-8'))
        except Exception as e:
            self.warnings.append(f'manifest parse error ({manifest_path}): {e}')
            return
        self._set_meta_if_empty('name', str(data.get('short_name') or data.get('name') or ''))
        self._set_meta_if_empty('tagline', str(data.get('description') or ''))
        if data.get('theme_color'):
            self._add_colors([{'hex': data['theme_color'], 'source': 'manifest', 'name': 'theme_color', 'weight': 2.5, 'origin': manifest_path}])
        if data.get('background_color'):
            self._add_colors([{'hex': data['background_color'], 'source': 'manifest', 'name': 'background_color', 'weight': 1.2, 'origin': manifest_path}])
        best_icon = None
        best_px = 0
        for ic in data.get('icons') or []:
            src_u = ic.get('src') or ''
            local = self._resolve_web_local(src_u, os.path.dirname(manifest_path), web_root)
            if not local:
                continue
            sz = _image_size(local)
            if sz and sz[0] > best_px:
                best_px = sz[0]
                best_icon = local
        if best_icon:
            self._stage_icon_from_path(best_icon, f'manifest:{os.path.relpath(best_icon, web_root)}', priority=72)

    def ingest_url(self, url):
        try:
            safe_url = _validate_public_http_url(url)
            raw_html, ctype, final_url = _http_fetch(safe_url)
        except Exception as e:
            raise SystemExit(f'ingest_brand: URL fetch blocked or failed for {url}: {e}')

        self.sources_ingested.append({'type': 'url', 'url': final_url})
        html_text = raw_html.decode('utf-8', errors='ignore')
        parser = _HTMLBrandParser()
        parser.feed(html_text)

        if parser.title:
            self._set_meta_if_empty('name', parser.title.split('|')[0].split(' - ')[0].strip())
        if parser.meta.get('description') or parser.meta.get('og:description'):
            self._set_meta_if_empty('tagline', parser.meta.get('description') or parser.meta.get('og:description'))
        if parser.meta.get('theme-color'):
            self._add_colors([{'hex': parser.meta['theme-color'], 'source': 'theme_color', 'name': 'theme-color', 'weight': 2.5, 'origin': final_url}])
        for st in parser.styles:
            cs, fs = _parse_css_text(st, f'{final_url}#inline-style')
            self._add_colors(cs)
            self.fonts.extend(fs)

        # Fetch up to 4 linked CSS stylesheets
        css_urls = []
        icon_urls = []
        manifest_url = None
        for lk in parser.links:
            rel = lk['rel']
            abs_u = urllib.parse.urljoin(final_url, lk['href'])
            if 'stylesheet' in rel and abs_u not in css_urls:
                css_urls.append(abs_u)
            elif 'manifest' in rel and not manifest_url:
                manifest_url = abs_u
            elif 'apple-touch-icon' in rel:
                icon_urls.insert(0, (abs_u, 76))
            elif 'icon' in rel and not lk['href'].lower().endswith('.ico'):
                icon_urls.append((abs_u, 64))

        for cu in css_urls[:4]:
            try:
                cdata, _, cfinal = _http_fetch(cu)
                cs, fs = _parse_css_text(cdata.decode('utf-8', errors='ignore'), cfinal)
                self._add_colors(cs)
                self.fonts.extend(fs)
            except Exception as e:
                self.warnings.append(f'CSS fetch skipped ({cu}): {e}')

        if manifest_url:
            try:
                mdata, _, mfinal = _http_fetch(manifest_url)
                mj = json.loads(mdata.decode('utf-8', errors='ignore'))
                if isinstance(mj, dict):
                    self._set_meta_if_empty('name', str(mj.get('short_name') or mj.get('name') or ''))
                    self._set_meta_if_empty('tagline', str(mj.get('description') or ''))
                    if mj.get('theme_color'):
                        self._add_colors([{'hex': mj['theme_color'], 'source': 'manifest', 'name': 'theme_color', 'weight': 2.5, 'origin': mfinal}])
                    for ic in sorted(mj.get('icons') or [], key=lambda x: str(x.get('sizes', '')), reverse=True)[:2]:
                        if ic.get('src'):
                            icon_urls.append((urllib.parse.urljoin(mfinal, ic['src']), 72))
            except Exception as e:
                self.warnings.append(f'manifest fetch skipped ({manifest_url}): {e}')

        # Download and validate best icon
        with tempfile.TemporaryDirectory() as tmpd:
            for iu, pri in icon_urls[:4]:
                if self.icon_provenance and self.icon_provenance.get('priority', 0) >= pri:
                    continue
                try:
                    idata, _, ifinal = _http_fetch(iu)
                    tmp_p = os.path.join(tmpd, _safe_filename(urllib.parse.urlparse(ifinal).path or 'icon.png', 'icon.png'))
                    with open(tmp_p, 'wb') as f:
                        f.write(idata)
                    sz = _image_size(tmp_p)
                    if sz and sz[0] >= 64 and sz[1] >= 64:
                        if self._stage_icon_from_path(tmp_p, ifinal, priority=pri):
                            break
                except Exception as e:
                    self.warnings.append(f'icon fetch skipped ({iu}): {e}')

            og_img = parser.meta.get('og:image') or parser.meta.get('twitter:image')
            if og_img:
                og_abs = urllib.parse.urljoin(final_url, og_img)
                try:
                    odata, _, ofinal = _http_fetch(og_abs)
                    tmp_og = os.path.join(tmpd, _safe_filename(urllib.parse.urlparse(ofinal).path or 'og-image.png', 'og-image.png'))
                    with open(tmp_og, 'wb') as f:
                        f.write(odata)
                    sz = _image_size(tmp_og)
                    if sz and sz[0] >= 800 and sz[1] >= 400:
                        dest = 'og-hero' + (os.path.splitext(tmp_og)[1] or '.png')
                        rel = self._stage_file(tmp_og, dest, 'screenshots', ofinal)
                        if rel and rel not in self.screenshots:
                            self.screenshots.append(rel)
                        if sz[0] >= 1200 and sz[1] >= 650 and not self.wallpapers:
                            rel_w = self._stage_file(tmp_og, 'wallpaper-og' + (os.path.splitext(tmp_og)[1] or '.png'), 'wallpapers', ofinal)
                            if rel_w:
                                self.wallpapers.append(rel_w)
                except Exception as e:
                    self.warnings.append(f'og:image fetch skipped ({og_abs}): {e}')

    def finalize(self, name_override='', version_override='', generate_wallpapers=False):
        name = _sanitize_text(name_override or self.meta.get('name') or 'MyApp')
        version = _sanitize_text(version_override or self.meta.get('version') or '1.0.0').lstrip('vV')
        major = version.split('.')[0] if version and version[0].isdigit() else ''
        hero_word = _sanitize_text(self.meta.get('hero_word') or (f'{name} {major}'.strip() if major else name))

        wall_abs = os.path.join(self.out_dir, self.wallpapers[0]) if self.wallpapers else None
        harmonized = harmonize_brand_palette(
            self.color_candidates,
            icon_path=self.icon_path or None,
            wallpaper_path=wall_abs,
        )
        colors = harmonized['colors']
        backdrop_defaults = {
            'style': harmonized['backdrop_defaults']['style'],
            'mood': harmonized['backdrop_defaults']['mood'],
        }
        accent_recipes = harmonized['backdrop_defaults']['accent_styles']

        # Optional cohesive 3-wallpaper generation when source lacks wallpapers
        generated_walls = []
        if generate_wallpapers and len(self.wallpapers) < 3:
            try:
                ensure_compiled(AB, ['backdrop'])
                bd_bin = os.path.join(AB, 'bin', 'backdrop')
                specs = [
                    ('wallpaper-hero.png', 1920, 1080, backdrop_defaults['style'], colors['primary'], colors['secondary'], backdrop_defaults['mood'], 1),
                    ('wallpaper-accent-1.png', 1400, 900, accent_recipes[0]['style'], accent_recipes[0]['primary'], accent_recipes[0]['secondary'], accent_recipes[0]['mood'], accent_recipes[0]['seed']),
                    ('wallpaper-accent-2.png', 1400, 900, accent_recipes[1]['style'], accent_recipes[1]['primary'], accent_recipes[1]['secondary'], accent_recipes[1]['mood'], accent_recipes[1]['seed']),
                ]
                for fname, ww, hh, st, pcol, scol, md, sd in specs:
                    dst = os.path.join(self.assets_dir, fname)
                    rel = os.path.relpath(dst, self.out_dir)
                    if fname == 'wallpaper-hero.png' and self.wallpapers:
                        continue
                    cmd = [bd_bin, dst, str(ww), str(hh), 'brand', f'style={st}', f'primary={pcol}', f'secondary={scol}', f'mood={md}', f'seed={sd}']
                    r = subprocess.run(cmd, capture_output=True, text=True, timeout=60, check=False)
                    if r.returncode == 0 and _image_size(dst):
                        if fname == 'wallpaper-hero.png':
                            self.wallpapers.insert(0, rel)
                        else:
                            self.wallpapers.append(rel)
                        rec = {'staged': rel, 'source': f'generated:backdrop:{st}:{md}:seed={sd}', 'size': [ww, hh]}
                        self.provenance['wallpapers'].append(rec)
                        generated_walls.append(rel)
                    else:
                        self.warnings.append(f'backdrop generation failed for {fname}: {(r.stderr or r.stdout).strip()[:160]}')
            except Exception as e:
                self.warnings.append(f'wallpaper generation error: {e}')

        display_font = self.fonts[0] if self.fonts else DEFAULT_BRAND['typography']['display']
        hero_wall = self.wallpapers[0] if self.wallpapers else ''
        accent_walls = {f'accent_{i + 1}': w for i, w in enumerate(self.wallpapers[1:4])}
        proper_nouns = []
        for pn in [name] + list(self.meta.get('proper_nouns') or []):
            s = _sanitize_text(pn)
            if s and s not in proper_nouns:
                proper_nouns.append(s)

        brand = {
            'name': name,
            'hero_word': hero_word,
            'version': version,
            'channel': self.meta.get('channel') or 'Release',
            'tagline': self.meta.get('tagline') or f'{name} for macOS',
            'social_handle': self.meta.get('social_handle') or '@' + re.sub(r'[^a-z0-9]+', '', name.lower()),
            'colors': colors,
            'backdrop_defaults': backdrop_defaults,
            'typography': {
                'display': display_font,
                'label_weight': 'medium',
                'hero_weight': 'semibold',
            },
            'assets': {
                'icon': os.path.relpath(self.icon_path, self.out_dir) if self.icon_path else '',
                'hero_wallpaper': hero_wall,
                'hero_focus_y': 0.50,
                'hero_recipe': 'glass-milky',
                'accent_wallpapers': accent_walls,
                'screenshots': self.screenshots,
                'logos': self.logos,
            },
            'ingestion': {
                'sources': self.sources_ingested,
                'contrast': harmonized['contrast'],
                'accent_backdrop_recipes': accent_recipes,
                'staged_fonts': self.staged_fonts,
                'generated_wallpapers': generated_walls,
            },
            'proper_nouns': proper_nouns,
        }

        brand_path = os.path.join(self.out_dir, 'brand.json')
        with open(brand_path, 'w', encoding='utf-8') as f:
            json.dump(brand, f, indent=2)
            f.write('\n')

        report = {
            'out_dir': self.out_dir,
            'brand_json': brand_path,
            'sources_ingested': self.sources_ingested,
            'detected_meta': self.meta,
            'palette_synthesis': {
                'colors': colors,
                'backdrop_defaults': harmonized['backdrop_defaults'],
                'contrast': harmonized['contrast'],
                'ranked_candidates': harmonized['ranked_candidates'],
            },
            'detected_fonts': list(dict.fromkeys(self.fonts))[:12],
            'provenance': self.provenance,
            'warnings': self.warnings,
        }
        report_path = os.path.join(self.out_dir, 'brand-ingestion-report.json')
        with open(report_path, 'w', encoding='utf-8') as f:
            json.dump(report, f, indent=2)
            f.write('\n')
        return brand, report


def ingest_brand(out_dir, package=None, repo=None, app=None, web_dir=None, url=None,
                 name='', version='', generate_wallpapers=False):
    ing = BrandIngestor(out_dir)
    if package:
        ing.ingest_package(package)
    if repo:
        ing.ingest_repo(repo)
    if app:
        ing.ingest_app(app)
    if web_dir:
        ing.ingest_web_dir(web_dir)
    if url:
        ing.ingest_url(url)
    return ing.finalize(name_override=name, version_override=version, generate_wallpapers=generate_wallpapers)


def main():
    ap = argparse.ArgumentParser(description='Multi-source brand asset ingestion engine for BentoKit')
    ap.add_argument('--package', default='', help='Import an existing brand package directory')
    ap.add_argument('--repo', default='', help='Ingest a project repository (.icon, .appiconset, .icns, .colorset, Swift, CSS, Tailwind)')
    ap.add_argument('--app', default='', help='Ingest an installed macOS .app bundle')
    ap.add_argument('--web-dir', default='', help='Ingest a local web app or static site directory')
    ap.add_argument('--url', default='', help='Ingest a live http/https website (10s timeout, 2MB cap)')
    ap.add_argument('--out', required=True, help='Output directory for brand.json, brand-assets/, and brand-ingestion-report.json')
    ap.add_argument('--name', default='', help='Optional explicit brand name override')
    ap.add_argument('--version', default='', help='Optional explicit version override')
    ap.add_argument('--generate-wallpapers', action='store_true', help='Render a 3-wallpaper brand suite with bin/backdrop if wallpapers are missing')
    ap.add_argument('--json', action='store_true', help='Print ingestion report JSON to stdout')
    args = ap.parse_args()

    if not any((args.package, args.repo, args.app, args.web_dir, args.url)):
        raise SystemExit('ingest_brand: provide at least one of --package, --repo, --app, --web-dir, or --url')

    brand, report = ingest_brand(
        out_dir=args.out,
        package=args.package or None,
        repo=args.repo or None,
        app=args.app or None,
        web_dir=args.web_dir or None,
        url=args.url or None,
        name=args.name,
        version=args.version,
        generate_wallpapers=args.generate_wallpapers,
    )
    if args.json:
        print(json.dumps(report, indent=2))
    else:
        print(f"ingest_brand: wrote {report['brand_json']}")
        print(f"  brand: {brand['name']} ({brand['version']}) | primary={brand['colors']['primary']} secondary={brand['colors']['secondary']}")
        print(f"  icon: {brand['assets']['icon'] or '(none)'} | wallpapers={len(brand['assets']['accent_wallpapers']) + (1 if brand['assets']['hero_wallpaper'] else 0)} | screenshots={len(brand['assets']['screenshots'])}")
        print(f"  contrast: light={report['palette_synthesis']['contrast']['light_ratio']}:1 dark={report['palette_synthesis']['contrast']['dark_ratio']}:1")
        if report['warnings']:
            print(f"  warnings: {len(report['warnings'])} (see brand-ingestion-report.json)")


if __name__ == '__main__':
    main()
