"""Build only local artifacts. No login, CLI or upload."""
from base64 import b64encode
from pathlib import Path
from zipfile import ZipFile, ZipInfo, ZIP_DEFLATED
import hashlib, re

ROOT = Path(__file__).resolve().parent
SRC, DIST = ROOT / "src", ROOT / "dist"
DIST.mkdir(exist_ok=True)
files = ["index.html", "style.css", "app.js", "sound.js", "tokens.css"]
files += ["img/" + n + ".jpg" for n in "artist calculator clutch defender dive elegant hero queen cover murray monfils sabalenka".split()]
files.append("img/logo.png")
assert len(files) == len(set(files)) == 18
brand = ROOT.parent / "assets/logo/brand/account/avatar-ballfill-1024.png"
if brand.is_file():
    assert (SRC / "img/logo.png").read_bytes() == brand.read_bytes(), "Check the Xiaohongshu account avatar"
for name in files:
    p = SRC / name
    assert p.is_file() and not p.is_symlink() and p.resolve() == p and p.stat().st_size > 0
html, css, js, sound = [(SRC / n).read_text(encoding="utf8") for n in files[:4]]
assert not re.search(r'<base\b|\son\w+\s*=|<script(?! src=)', html, re.I)
assert not re.search(r'https?://|navigator\.clipboard|execCommand|fetch\(|XMLHttpRequest|localStorage|eval\(', html+css+js+sound)
assert set(re.findall(r'img/[\w.-]+', html+js)) == set(files[5:])
assert all(n in html for n in files[1:4])
audio_path = SRC / "music.mp3"
assert audio_path.is_file() and not audio_path.is_symlink() and audio_path.stat().st_size
music = b64encode(audio_path.read_bytes()).decode()
html = html.replace('src="music.mp3"', 'src="data:audio/mpeg;base64,'+music+'"')
zip_path = DIST / "Tennis-Manga-1.0.3.zip"
with ZipFile(zip_path,"w") as z:
    for name in files:
        z.writestr(ZipInfo(name), html.encode() if name == "index.html" else (SRC / name).read_bytes(),compress_type=ZIP_DEFLATED,compresslevel=9)
with ZipFile(zip_path) as z:
    assert not z.testzip() and z.namelist() == files
    total = sum(i.file_size for i in z.infolist())
    assert total <= 30*1024**2 and zip_path.stat().st_size <= 10*1024**2
    print(len(files), "files;", zip_path.stat().st_size, "zipped;",total,"unpacked;",hashlib.sha256(zip_path.read_bytes()).hexdigest())
# Browser preview only. Preserve the ZIP's relative paths and external scripts.
preview = html.replace('<link rel="stylesheet" href="style.css">','<style>'+css+'</style>')
preview = preview.replace('<link rel="stylesheet" href="tokens.css">','<style>'+(SRC/'tokens.css').read_text(encoding='utf8')+'</style>')
assets = {}
for name in files[5:]:
    mime = 'image/png' if name.endswith('.png') else 'image/jpeg'
    assets[name] = 'data:' + mime + ';base64,' + b64encode((SRC/name).read_bytes()).decode()
    preview = preview.replace('src="'+name+'"', 'src="'+assets[name]+'"')
js = js.replace('function asset(path){return path}', 'const assets='+repr(assets)+';\nfunction asset(path){return assets[path]}')
for name,code in [('app.js',js),('sound.js',sound)]:
    preview = preview.replace('<script src="'+name+'"></script>','<script>'+code+'</script>')
(DIST / "Tennis-Manga-1.0.3.html").write_text(preview, encoding="utf8")
