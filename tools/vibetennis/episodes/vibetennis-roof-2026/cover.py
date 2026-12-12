from pathlib import Path
from PIL import Image,ImageDraw,ImageFont
def font(n,en=False):
 return ImageFont.truetype('/usr/share/fonts/truetype/artifacts/barlow-condensed/BarlowCondensed_700Bold.ttf' if en else '/usr/share/fonts/opentype/noto/NotoSansCJK-Bold.ttc',n,index=0 if en else 2)
def txt(d,x,y,s,n,co='white',anchor='lm',en=False):
 d.text((x,y),s,font=font(n,en),anchor=anchor,fill=co,stroke_width=1,stroke_fill='#070e1a80')
im=Image.open(Path(__file__).with_name('court.png'));d=ImageDraw.Draw(im)
d.ellipse((55,53,102,100),'#d7e85b')
d.arc((57,42,100,69),20,160,'#faffcd',3);d.arc((57,87,100,112),196,344,'#faffcd',3)
d.line((64,69,78,80,92,68),'#101b26',3)
txt(d,116,75,'网球时差',39,'#ffcc62')
txt(d,1020,75,'V I B E T E N N I S   /   18',30,'white','rm',True)
txt(d,540,213,'B E N E A T H     T H E     R O O F',32,'#c6ecff','mm',True)
txt(d,540,677,'关上顶棚',125,'#ffce62','mm')
txt(d,540,812,'比赛为什么会变样？',91,'#ffffff','mm')
im.save('poster.jpg',quality=95,subsampling=0)
