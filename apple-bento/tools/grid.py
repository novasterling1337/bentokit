"""Apple Bento v3 20x12 module grid and 4-panel social carousel grid helper.

All numbers are defined at 3840x2160 and scale cleanly with canvas width (s = W / 3840); row height comes
from canvas height so 16:10 (3200x2000) or 4800x1500 canvases re-proportion the same rhythm instead of
stretching it. Rects are [x, y, w, h] in canvas px.

Exact 20x12 Bento module at 3840x2160:
  margins 36 (sides) / 40 (top & bottom), gutter 32, column pitch 190, row pitch 176, continuous radius 72.
  Column groups: 6 | 8 | 6 columns (1108 | 1488 | 1108).
  Hero: columns 6..14, rows 4..8 -> 1488 x 672 at (1176, 744).

4-panel social carousel (X / Threads / Instagram):
  4800 x 1500 cut into four 1200 x 1500 panels on the same scale and gutter rhythm (radius 72, gutter 32
  centred on each seam, 52 px labels for 390 pt phone legibility)."""
import json
import math
import os
from fractions import Fraction

HERE = os.path.dirname(os.path.abspath(__file__))
TEMPLATES = os.path.normpath(os.path.join(HERE, '..', 'templates'))
FIELD = '#E9E9E9'


class AppleGrid:
    MX, MY, GT, R = 36, 40, 32, 72
    GROUPS = (1108, 1488, 1108)
    LABEL_PX, LABEL_INSET = 48, 44
    FIELD = FIELD

    def __init__(self, W, H):
        self.W, self.H = W, H
        self.s = s = W / 3840.0
        self.mx, self.my, self.gt = self.MX * s, self.MY * s, self.GT * s
        avail = W - 2 * self.mx - 2 * self.gt
        tot = sum(self.GROUPS)
        self.gw = [g / tot * avail for g in self.GROUPS]
        self.radius = round(self.R * s, 2)
        self.label_px = round(self.LABEL_PX * s, 2)
        self.label_inset = round(self.LABEL_INSET * s, 2)
        self.headline_px = round(84 * s, 2)
        self.field = FIELD

    def col(self, i):
        x = self.mx + sum(self.gw[:i]) + i * self.gt
        return (x, self.gw[i])

    def stack(self, heights):
        avail = self.H - 2 * self.my - (len(heights) - 1) * self.gt
        k = avail / sum(heights)
        out, y = [], self.my
        for h in heights:
            out.append((y, h * k))
            y += h * k + self.gt
        return out

    def sub(self, col, i, n=2):
        x, w = col
        cw = (w - (n - 1) * self.gt) / n
        return (x + i * (cw + self.gt), cw)

    def rect(self, col, row):
        x0, y0 = round(col[0]), round(row[0])
        return [x0, y0, round(col[0] + col[1]) - x0, round(row[0] + row[1]) - y0]

    def cap(self, px):
        return px * 0.705

    def label_band(self):
        return self.label_inset + self.cap(self.label_px) + 42 * self.s

    def split(self, col, units):
        return split_units(col, units, self.gt)

    def split_v(self, row, units):
        return split_units(row, units, self.gt)

    def module(self):
        return Module.bento(self.W, self.H, 'apple')

    def cell(self, c0, r0, c1, r1):
        return self.module().rect(c0, r0, c1, r1)

    def describe(self):
        return {'W': self.W, 'H': self.H, 'margin': [self.mx, self.my], 'gutter': self.gt,
                'radius': self.radius, 'groups': [round(w, 2) for w in self.gw]}


SPLIT_PRESETS = {
    'halves': (1, 1), 'thirds': (1, 2), 'thirds-r': (2, 1),
    'third-twothirds': (1, 2), 'twothirds-third': (2, 1),
    'centre-3-5': (3, 5), 'centre-5-3': (5, 3), 'quarters': (1, 1, 1, 1),
}


def _as_units(units):
    if isinstance(units, str):
        units = SPLIT_PRESETS[units]
    vals = []
    for u in units:
        if isinstance(u, str):
            u = Fraction(u)
        vals.append(u)
    if all(isinstance(v, int) for v in vals):
        return vals
    fr = [Fraction(v).limit_denominator(12) for v in vals]
    den = math.lcm(*[f.denominator for f in fr])
    return [int(f * den) for f in fr]


def split_units(span, units, gt):
    x, w = span
    us = _as_units(units)
    n = sum(us)
    u = (w - (n - 1) * gt) / n
    out, xx = [], x
    for k in us:
        ww = k * u + (k - 1) * gt
        out.append((xx, ww))
        xx += ww + gt
    return out


SKELETONS = {
    'apple': {'mx': 36, 'my': 40, 'gt': 32, 'groups': (1108, 1488, 1108), 'radius': 72},
    'apple-pushed': {'mx': 26.77, 'my': 34.90, 'gt': 32.157, 'groups': (1113.43, 1495.29, 1113.43), 'radius': 72.35},
}
GROUP_COLS = (6, 8, 6)
ROWS = 12


class Module:
    def __init__(self, xspans, yspans, gt):
        self.gt = gt
        self.xl, self.xr, self.yt, self.yb = [], [], [], []
        for (start, length, n) in xspans:
            p = (length + gt) / n
            for i in range(n):
                self.xl.append(start + i * p)
                self.xr.append(start + i * p + p - gt)
        for (start, length, n) in yspans:
            p = (length + gt) / n
            for i in range(n):
                self.yt.append(start + i * p)
                self.yb.append(start + i * p + p - gt)
        self.cols, self.rows = len(self.xl), len(self.yt)

    @classmethod
    def bento(cls, W, H, skeleton='apple', group_cols=GROUP_COLS, rows=ROWS):
        sk = SKELETONS[skeleton] if isinstance(skeleton, str) else skeleton
        s = W / 3840.0
        mx, my, gt = sk['mx'] * s, sk['my'] * s, sk['gt'] * s
        groups = sk['groups']
        avail = W - 2 * mx - (len(groups) - 1) * gt
        gw = [g / sum(groups) * avail for g in groups]
        xs, x = [], mx
        for w, n in zip(gw, group_cols):
            xs.append((x, w, n))
            x += w + gt
        m = cls(xs, [(my, H - 2 * my, rows)], gt)
        m.skeleton, m.s, m.mx, m.my, m.gw = skeleton, s, mx, my, gw
        m.radius = round(sk['radius'] * s, 2)
        return m

    def rect(self, c0, r0, c1, r1):
        x0, y0 = round(self.xl[c0]), round(self.yt[r0])
        return [x0, y0, round(self.xr[c1 - 1]) - x0, round(self.yb[r1 - 1]) - y0]

    def exact(self, c0, r0, c1, r1):
        return [self.xl[c0], self.yt[r0], self.xr[c1 - 1] - self.xl[c0], self.yb[r1 - 1] - self.yt[r0]]

    def describe(self):
        return {'cols': self.cols, 'rows': self.rows, 'gutter': round(self.gt, 3),
                'col_pitch': sorted({round(self.xl[i + 1] - self.xl[i], 3) for i in range(self.cols - 1)}),
                'row_pitch': round(self.yt[1] - self.yt[0], 3) if self.rows > 1 else None}


class CarouselGrid:
    PANEL_W = 1200
    PANELS = 4
    PANEL_COLS = 6
    ROWS = 8
    FIELD = FIELD

    def __init__(self, W=4800, H=1500):
        self.W, self.H = W, H
        self.s = s = W / 4800.0
        self.MX, self.MY, self.GT, self.R = 36 * s, 40 * s, 32 * s, 72 * s
        self.LABEL_PX, self.LABEL_INSET = 52.0 * s, 48.0 * s
        self.PANEL_W = W / self.PANELS
        self.SEAMS = tuple(round(self.PANEL_W * i, 3) for i in range(1, self.PANELS))
        self.half_gt = self.GT / 2
        self.cap_h = self.LABEL_PX * 0.705
        self.band = self.LABEL_INSET + self.cap_h + 42.0 * self.s
        self.mx, self.my, self.gt = self.MX, self.MY, self.GT
        self.radius, self.label_px, self.label_inset, self.field = self.R, self.LABEL_PX, self.LABEL_INSET, FIELD

    def panel_col(self, panel_idx):
        x0 = self.MX if panel_idx == 0 else panel_idx * self.PANEL_W + self.half_gt
        x1 = self.W - self.MX if panel_idx == self.PANELS - 1 else (panel_idx + 1) * self.PANEL_W - self.half_gt
        return (x0, x1 - x0)

    def module(self):
        xs = [(x, w, self.PANEL_COLS) for (x, w) in (self.panel_col(i) for i in range(self.PANELS))]
        m = Module(xs, [(self.MY, self.H - 2 * self.MY, self.ROWS)], self.GT)
        m.radius = self.R
        return m

    def cell(self, c0, r0, c1, r1):
        return self.module().rect(c0, r0, c1, r1)

    def seams_in(self, rect):
        x, _, w, _ = rect
        return [sx - x for sx in self.SEAMS if x < sx < x + w]

    def panel_of(self, x):
        return min(self.PANELS - 1, max(0, int(x // self.PANEL_W)))

    def describe(self):
        return {'W': self.W, 'H': self.H, 'margin': [self.MX, self.MY], 'gutter': self.GT,
                'radius': self.R, 'label_px': self.LABEL_PX, 'label_inset': self.LABEL_INSET,
                'seams': list(self.SEAMS),
                'panels': [[round(v, 2) for v in self.panel_col(i)] for i in range(self.PANELS)]}


def template_path(name):
    if os.path.sep in name or name.endswith('.json'):
        return os.path.expanduser(name)
    return os.path.join(TEMPLATES, name + '.json')


def list_templates():
    return sorted(f[:-5] for f in os.listdir(TEMPLATES) if f.endswith('.json'))


class Template(dict):
    def slot(self, sid):
        for s in self['slots']:
            if s['id'] == sid:
                return s
        raise KeyError(sid)

    def layout(self, tiles=None, meta=None, brand=None):
        colors = (brand or {}).get('colors', {})
        typo = (brand or {}).get('typography', {})
        field = colors.get('field', FIELD)
        ink = colors.get('ink_light', '#1D1D1F')
        brand_grad = colors.get('accent_gradient', ['#1D4ED8', '#3B82F6', '#06B6D4'])
        if tiles is None:
            tiles = []
            for s in self['slots']:
                t = {'id': s['id'], 'rect': s['rect'], 'bg': colors.get('surface_light', '#FFFFFF'),
                     'label': {'text': f"{s['id']} {s['size_class']}", 'pos': 'bottom'}}
                if s['size_class'] == 'hero':
                    t.update(kind='hero', bg=colors.get('primary', '#2563EB'),
                             label={'text': 'hero', 'pos': 'center', 'color': '#FFFFFF'})
                if s.get('label_box'):
                    t['label']['box'] = s['label_box']
                tiles.append(t)
        carousel = self.get('type') == 'carousel'
        extra = {'label_inset_x': 36} if carousel else {}
        if typo.get('display'):
            extra['font_family'] = typo['display']
        return {
            'canvas': {'w': self['W'], 'h': self['H'], 'field': field, 'version': 3},
            'radius': self['radius'],
            'defaults': {
                'label_px': self['label_px'],
                'label_inset': self['label_inset'],
                'label_weight': typo.get('label_weight', 'medium'),
                'label_color': ink,
                'gradient_dir': 'horizontal',
                'brand_gradient': brand_grad,
                **extra,
                'headline_px': round(84 * self['W'] / (4800 if carousel else 3840), 2),
            },
            'meta': dict({'template': self['name'], 'skeleton': self['skeleton'], 'grid': self['grid']}, **(meta or {})),
            'tiles': tiles,
        }


def load_template(name, W=None, H=None, skeleton='apple'):
    with open(template_path(name)) as f:
        t = Template(json.load(f))
    if t.get('type') == 'carousel':
        W, H = W or 4800, H or 1500
        cg = CarouselGrid(W, H)
        m = cg.module()
        t.update(W=W, H=H, skeleton='carousel-v3', grid=dict(cg.describe(), module=m.describe()),
                 radius=round(cg.R, 2), label_px=round(cg.LABEL_PX, 2),
                 label_inset=round(cg.LABEL_INSET, 2), label_band=round(cg.band, 2))
        for s in t['slots']:
            s['rect'] = m.rect(s['col'][0], s['row'][0], s['col'][1], s['row'][1])
            s['seams_local'] = [round(v, 2) for v in cg.seams_in(s['rect'])]
            x, y, w, h = s['rect']
            s['panels'] = sorted({cg.panel_of(x), cg.panel_of(x + w - 1)})
            s['label_box'] = _carousel_label_box(s, cg)
        return t
    W, H = W or 3840, H or 2160
    m = Module.bento(W, H, skeleton)
    g = AppleGrid(W, H)
    t.update(W=W, H=H, skeleton=skeleton if isinstance(skeleton, str) else 'custom',
             grid=dict(g.describe(), module=m.describe()), radius=m.radius,
             label_px=g.label_px, label_inset=g.label_inset, label_band=round(g.label_band(), 2))
    for s in t['slots']:
        s['rect'] = m.rect(s['col'][0], s['row'][0], s['col'][1], s['row'][1])
    return t


def _carousel_label_box(slot, cg):
    seams = slot.get('seams_local') or []
    if not seams:
        return None
    x, y, w, h = slot['rect']
    edges = [0.0] + [v for v in seams] + [float(w)]
    parts = [(edges[i], edges[i + 1]) for i in range(len(edges) - 1)]
    br = slot.get('bridge', {})
    side = br.get('label_side', br.get('keep_whole', 'left'))
    a, b = parts[0] if side == 'left' else parts[-1] if side == 'right' else parts[int(side)]
    side_in, seam_in = 36 * cg.s, cg.half_gt + 36 * cg.s
    a = a + (seam_in if a > 0 else side_in)
    b = b - (seam_in if b < w else side_in)
    return [round(a, 2), 0, round(b - a, 2), h]


if __name__ == '__main__':
    import sys
    args = sys.argv[1:]
    if not args:
        print('templates:', ', '.join(list_templates()))
        sys.exit(0)
    W = int(args[1]) if len(args) > 1 else None
    H = int(args[2]) if len(args) > 2 else None
    t = load_template(args[0], W, H)
    print(f"{t['name']} {t['W']}x{t['H']} {t['skeleton']}  {len(t['slots'])} slots")
    for s in t['slots']:
        extra = f"  seams {s['seams_local']} label_box {s['label_box']}" if s.get('seams_local') else ''
        print(f"  {s['id']:<14} {s['size_class']:<13} {s['span']:<4} {s['rect']}{extra}")
