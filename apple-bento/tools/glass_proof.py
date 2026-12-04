#!/usr/bin/env python3
"""Real-glass refraction proof: a 400 % crop of a letter rim where the backdrop refracts at the glyph edge,
side-by-side with the same frame rendered without glass.
usage: glass_proof.py hero.png hero-noglass.png out.png [x y size]"""
import sys
import numpy as np
from PIL import Image

a = Image.open(sys.argv[1]).convert('RGB')
b = Image.open(sys.argv[2]).convert('RGB')
A = np.asarray(a).astype(float)
B = np.asarray(b).astype(float)
size = int(sys.argv[6]) if len(sys.argv) > 6 else 120

if len(sys.argv) > 5:
    x, y = int(sys.argv[4]), int(sys.argv[5])
else:
    glyph = np.abs(A - B).sum(2) > 24
    L = B.sum(2)
    edge = (np.abs(np.diff(L, axis=0, prepend=L[:1])) + np.abs(np.diff(L, axis=1, prepend=L[:, :1]))) > 28
    best, x, y = -1, 0, 0
    for yy in range(0, A.shape[0] - size, 6):
        for xx in range(0, A.shape[1] - size, 6):
            g = glyph[yy:yy + size, xx:xx + size]
            e = edge[yy:yy + size, xx:xx + size]
            inside, outside = (e & g).sum(), (e & ~g).sum()
            v = min(inside, outside) * (0.3 < g.mean() < 0.7)
            if v > best:
                best, x, y = v, xx, yy
    if best <= 0:
        LA = A.sum(2)
        rim = (np.abs(np.diff(LA, axis=0, prepend=LA[:1])) + np.abs(np.diff(LA, axis=1, prepend=LA[:, :1])))
        best = -1
        for yy in range(0, A.shape[0] - size, 6):
            for xx in range(0, A.shape[1] - size, 6):
                g = glyph[yy:yy + size, xx:xx + size]
                gm = g.mean()
                if 0.30 < gm < 0.70:
                    v = float(rim[yy:yy + size, xx:xx + size].sum())
                    if v > best:
                        best, x, y = v, xx, yy

z = 4
ca = a.crop((x, y, x + size, y + size)).resize((size * z, size * z), Image.NEAREST)
cb = b.crop((x, y, x + size, y + size)).resize((size * z, size * z), Image.NEAREST)
out = Image.new('RGB', (size * z * 2 + 20, size * z), (255, 255, 255))
out.paste(cb, (0, 0))
out.paste(ca, (size * z + 20, 0))
out.save(sys.argv[3])
print(f'proof crop at x={x} y={y} size={size} (left: no glass, right: real glass), 400 %')
