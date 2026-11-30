#!/usr/bin/env python3
"""EP16 covers: frames from the finished film (same pipeline output) +
EP13-case title treatment via overlay_ball's brand/font machinery.
A: full question hook. B: short hook variant."""
import os, subprocess, sys
import numpy as np
import skia

EP = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
FULL = os.path.join(EP, 'full')
sys.path.insert(0, EP)
os.environ.setdefault('VT_WORK', EP)
import overlay_ball as OV

MASTER = os.path.join(EP, 'vibetennis-ball-change-2026.mp4')
W, H = OV.W, OV.H


def grab(t, name):
    p = os.path.join(FULL, name)
    subprocess.run(['ffmpeg', '-y', '-loglevel', 'error', '-ss', str(t), '-i', MASTER,
                    '-frames:v', '1', '-f', 'rawvideo', '-pix_fmt', 'rgba', p + '.raw'],
                   check=True)
    arr = np.fromfile(p + '.raw', dtype=np.uint8).reshape(H, W, 4).copy()
    os.remove(p + '.raw')
    return arr, p


def shade_bottom(c, frac=0.52, alpha=0.55):
    # gentle bottom gradient for title legibility (same register as EP13 covers)
    for i in range(int(H * frac)):
        y = H - int(H * frac) + i
        a = alpha * (i / (H * frac)) ** 1.6
        c.drawRect(skia.Rect.MakeXYWH(0, y, W, 1.2), OV.P((0, 0, 0), a))


def save(arr, path):
    surf = skia.Surface(arr)
    img = surf.makeImageSnapshot()
    data = img.encodeToData(skia.EncodedImageFormat.kJPEG, 92)
    with open(path, 'wb') as f:
        f.write(bytes(data))
    print('cover:', path, os.path.getsize(path))


# ---- A: tube close-up frame, full question ----
arr, _ = grab(19.6, 'coverA_src')
s = skia.Surface(arr)
c = s.getCanvas()
shade_bottom(c)
OV.brand(c)
OV.rich(c, "为什么打到【第7局】，", 150, 838, 96, 1.0, OV.SANS, align='l')
OV.rich(c, "就要【换新球】？", 150, 962, 96, 1.0, OV.SANS, align='l')
save(arr, os.path.join(EP, 'cover_A.jpg'))

# ---- B: serve flight frame, short hook ----
arr, _ = grab(89.5, 'coverB_src')
s = skia.Surface(arr)
c = s.getCanvas()
shade_bottom(c)
OV.brand(c)
OV.rich(c, "第一换，", 150, 838, 96, 1.0, OV.SANS, align='l')
OV.rich(c, "为什么是【7】？", 150, 962, 96, 1.0, OV.SANS, align='l')
save(arr, os.path.join(EP, 'cover_B.jpg'))
print('COVERS_DONE')
