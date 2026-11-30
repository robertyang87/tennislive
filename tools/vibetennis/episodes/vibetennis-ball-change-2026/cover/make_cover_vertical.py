#!/usr/bin/env python3
"""EP16 vertical cover (1080x1440, 3:4): same pipeline register as
make_covers.py cover A — same base frame (full/base_t196.png, the
un-titled base render at t=19.6s), reframed for 3:4, same brand/title
machinery from overlay_ball (brand icon+wordmark, rich() with GOLD
emphasis on 第7局/换新球, bottom-left two-line full question)."""
import os, sys
import numpy as np
import skia
from PIL import Image

EP = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
FULL = os.path.join(EP, 'full')
sys.path.insert(0, EP)
os.environ.setdefault('VT_WORK', EP)
import overlay_ball as OV

VW, VH = 1080, 1440

# ---- reframe the A base frame for 3:4 ----
# Subject (figure + glowing tube + net post) spans source x~700-920,
# full height. Crop a 3:4 window (810x1080) centred on the subject and
# scale to the portrait canvas: figure stays whole, net glow runs off
# the left edge, title zone at the bottom stays clear of the feet
# (source feet y~790 -> 1053 on canvas; title cap top ~1073).
src = Image.open(os.path.join(FULL, 'base_t196.png')).convert('RGB')
crop = src.crop((405, 0, 1215, 1080)).resize((VW, VH), Image.LANCZOS)
arr = np.array(crop.convert('RGBA'))

s = skia.Surface(arr)
c = s.getCanvas()

# bottom shade, same register as make_covers.shade_bottom (frac.52, a.55)
for i in range(int(VH * 0.52)):
    y = VH - int(VH * 0.52) + i
    a = 0.55 * (i / (VH * 0.52)) ** 1.6
    c.drawRect(skia.Rect.MakeXYWH(0, y, VW, 1.2), OV.P((0, 0, 0), a))

# brand: identical drawing as cover A (OV.brand), translated so the
# icon sits on the portrait left margin (84, aligned with title edge)
c.save()
c.translate(84 - OV.BRAND_X, 0)
OV.brand(c)
c.restore()

# title: same text/split/emphasis as cover A, sized for the 1080 canvas
SIZE = 104
OV.rich(c, "为什么打到【第7局】，", 84, 1148, SIZE, 1.0, OV.SANS, align='l')
OV.rich(c, "就要【换新球】？", 84, 1282, SIZE, 1.0, OV.SANS, align='l')

img = s.makeImageSnapshot()
data = img.encodeToData(skia.EncodedImageFormat.kJPEG, 92)
out = os.path.join(EP, 'cover_A_vertical.jpg')
with open(out, 'wb') as f:
    f.write(bytes(data))
print('cover:', out, os.path.getsize(out), img.width(), img.height())
