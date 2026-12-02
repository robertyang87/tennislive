#!/usr/bin/env python3
"""EP17 covers (run on DGX, vtov): A = dual-figure racket-arc frame (clean
base from master.ts), B = full-curve frame from the finished film.
Verticals: scene re-rendered natively at 1080x1440 (cap_ts w/h), NOT crops.
Hooks: A-1/B-1 on the images; alternates listed in the delivery receipt."""
import os, subprocess, sys
import numpy as np
import skia

EP = os.path.dirname(os.path.abspath(__file__))
FULL = os.path.join(EP, 'full')
sys.path.insert(0, EP)
import overlay_full as OVF

FF = '/home/arm/vt-bin/ffmpeg'
SANS = OVF.SANS
MONO = OVF.MONO
GOLD = OVF.GOLD
CYAN = OVF.CYAN
WHITE = OVF.WHITE
GRAYB = OVF.GRAYB
P = OVF.P
F = OVF.F
LB = '【'
RB = '】'


def rich(c, s, x, y, size, a=1.0, align='l'):
    parts = []
    cur = ''
    acc = False
    for ch in s:
        if ch == LB:
            parts.append((cur, acc))
            cur = ''
            acc = True
        elif ch == RB:
            parts.append((cur, acc))
            cur = ''
            acc = False
        else:
            cur += ch
    parts.append((cur, acc))
    f = F(SANS, size)
    widths = [f.measureText(p) for p, _ in parts]
    total = sum(widths)
    if align == 'l':
        cx = x
    elif align == 'c':
        cx = x - total / 2
    else:
        cx = x - total
    for (p, ac), w in zip(parts, widths):
        if p:
            cc = GOLD if ac else WHITE
            c.drawString(p, cx, y, f, P((0, 0, 0), a * 0.7, blur=size * 0.16))
            c.drawString(p, cx, y, f, P(cc, a, blur=0))
        cx += w
    return total


def shade_bottom(c, W, H, frac=0.52, alpha=0.55):
    n = int(H * frac)
    for i in range(n):
        y = H - n + i
        a = alpha * (i / n) ** 1.6
        c.drawRect(skia.Rect.MakeXYWH(0, y, W, 1.2), P((0, 0, 0), a))


def grab_ts(ts, frame_idx, W, H):
    raw = '/tmp/cov.raw'
    vf = 'select=eq(n\\,%d)' % frame_idx
    subprocess.run([FF, '-y', '-v', 'error', '-i', ts, '-vf', vf,
                    '-frames:v', '1', '-f', 'rawvideo', '-pix_fmt', 'rgba', raw], check=True)
    return np.fromfile(raw, dtype=np.uint8).reshape(H, W, 4).copy()


def grab_film(t, W, H):
    raw = '/tmp/cov.raw'
    film = os.path.join(EP, 'vibetennis-backhand-2026.mp4')
    subprocess.run([FF, '-y', '-v', 'error', '-ss', str(t), '-i', film,
                    '-frames:v', '1', '-f', 'rawvideo', '-pix_fmt', 'rgba', raw], check=True)
    return np.fromfile(raw, dtype=np.uint8).reshape(H, W, 4).copy()


def save(arr, name):
    s = skia.Surface(arr)
    img = s.makeImageSnapshot()
    data = img.encodeToData(skia.EncodedImageFormat.kJPEG, 92)
    out = os.path.join(EP, name)
    with open(out, 'wb') as fp:
        fp.write(bytes(data))
    print('cover:', out, os.path.getsize(out), img.width(), img.height())


W, H = 1920, 1080
# ---- horizontal A: S13 racket-arc dual frame, clean base ----
arr = grab_ts(os.path.join(EP, 'r3d_full', 'seg_full', 'master.ts'), 2399, W, H)
s = skia.Surface(arr)
c = s.getCanvas()
shade_bottom(c, W, H)
OVF.brand(c)
rich(c, '单反，', 150, 838, 96)
rich(c, LB + '输' + RB + '在哪？', 150, 962, 96)
save(arr, 'cover_A.jpg')
# ---- horizontal B: completed curve frame from the finished film ----
arr = grab_film(20.6, W, H)
s = skia.Surface(arr)
c = s.getCanvas()
shade_bottom(c, W, H, frac=0.40, alpha=0.5)
rich(c, '四强里的单反，', 150, 856, 92)
rich(c, '为什么' + LB + '归零' + RB + '？', 150, 976, 92)
save(arr, 'cover_B.jpg')
# ---- vertical A: native 3:4 re-render of the arc scene ----
VW, VH = 1080, 1440
arr = grab_ts(os.path.join(FULL, 'cover_vA2.ts'), 29, VW, VH)
s = skia.Surface(arr)
c = s.getCanvas()
shade_bottom(c, VW, VH)
c.save()
c.translate(84 - OVF.BRAND_X, 0)
OVF.brand(c)
c.restore()
rich(c, '单反，', 84, 1148, 100)
rich(c, LB + '输' + RB + '在哪？', 84, 1282, 100)
save(arr, 'cover_A_vertical.jpg')
# ---- vertical B: native 3:4 court frame + portrait curve composition ----
arr = grab_ts(os.path.join(FULL, 'cover_vB.ts'), 5, VW, VH)
s = skia.Surface(arr)
c = s.getCanvas()
c.save()
c.translate(84 - OVF.BRAND_X, 0)
OVF.brand(c)
c.restore()
OVF.text(c, '四强里的单反人次', 84, 300, 34, GRAYB, 0.95, SANS, align='l')
x0, x1, yb, yt = 90, 990, 1020, 470
vals = [16, 9, 6, 5, 7, 1, 0]
years = ['1905', '1985', '1995', '2005', '2015', '2025', '2026']
pts = [(x0 + i * (x1 - x0) / 6, yb - (yb - yt) * v / 16) for i, v in enumerate(vals)]
c.drawLine(x0, yb, x1, yb, P(GRAYB, 0.55, stroke=2))
for i in range(6):
    (ax, ay), (bx, by) = pts[i], pts[i + 1]
    c.drawLine(ax, ay, bx, by, P(CYAN, 0.9, stroke=4))
for i, (px, py) in enumerate(pts):
    cc = GOLD if i == 4 else CYAN
    c.drawCircle(px, py, 22, P(cc, 0.2, blur=7))
    c.drawCircle(px, py, 11, P(cc, 1))
    OVF.text(c, str(vals[i]), px, py - 40, 40, cc, 1, MONO, align='c', glow=0.4)
    OVF.text(c, years[i], px, yb + 42, 22, GRAYB, 1, MONO, align='c')
OVF.text(c, '费德勒 · 瓦林卡一代', pts[4][0], pts[4][1] - 92, 28, GOLD, 1, SANS, align='c', glow=0.3)
shade_bottom(c, VW, VH, frac=0.30, alpha=0.5)
rich(c, '四强里的单反，', 84, 1210, 88)
rich(c, '为什么' + LB + '归零' + RB + '？', 84, 1336, 88)
save(arr, 'cover_B_vertical.jpg')
print('COVERS_DONE')
