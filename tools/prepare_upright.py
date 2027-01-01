"""Prepare private, render-only OPPO Sans faces. Never include font data in releases."""
from __future__ import annotations

import argparse
import hashlib
import io
import os
from pathlib import Path
import subprocess
import sys
import tarfile
import tempfile
import urllib.request

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "src"))
from tennislive import design_tokens as dt  # noqa: E402

URL = "https://registry.npmjs.org/@fontpkg/oppo-sans-4-0/-/oppo-sans-4-0-1.700.0.tgz"
DIGEST = "6c7d5864c661516e1f400d9f21e4297f2e2a0719909691e29607cc4ef484a9f4"


def source(path: Path | None) -> bytes:
    if path:
        raw = path.read_bytes()
    else:
        with urllib.request.urlopen(URL, timeout=60) as response:
            buf = response.read(32 << 20)
        with tarfile.open(fileobj=io.BytesIO(buf), mode="r:gz") as pkg:
            face = pkg.getmember("package/OPPO Sans 4.0.ttf")
            if not face.isfile() or face.size > 32 << 20:
                raise ValueError("invalid OPPO font package")
            raw = pkg.extractfile(face).read()
    if hashlib.sha256(raw).hexdigest() != DIGEST:
        raise ValueError("OPPO Sans 4.0 v1.700 font checksum mismatch")
    return raw


def prepare(path: Path | None = None) -> None:
    from fontTools.ttLib import TTFont
    from fontTools.varLib.instancer import instantiateVariableFont

    raw = source(path)
    directory = dt.UPRIGHT_DIR
    directory.mkdir(parents=True, exist_ok=True)
    for name, weight in dt.UPRIGHT_FACES:
        font = TTFont(io.BytesIO(raw), recalcTimestamp=False)
        instantiateVariableFont(font, {"wght": weight}, inplace=True)
        # Preserve existing ASS line boxes at the same font size. Width is set
        # in ASS/CSS, never baked into the glyphs or the source variable font.
        font["OS/2"].usWinAscent, font["OS/2"].usWinDescent = 1160, 288
        names = font["name"]
        ps = name.replace(" ", "")
        for key, value in {1:name, 2:"Regular", 3:ps, 4:name, 6:ps,
                           16:name, 17:"Regular"}.items():
            names.removeNames(nameID=key)
            names.setName(value, key, 3, 1, 1033)
        with tempfile.TemporaryDirectory(dir=directory) as tmp:
            staged = Path(tmp) / (ps + ".ttf")
            font.save(staged)
            os.replace(staged, directory / staged.name)
        font.close()
    subprocess.run(["fc-cache", "-f", str(directory)], check=True)
    for name, _ in dt.UPRIGHT_FACES:
        match = subprocess.check_output(["fc-match", "-f", "%{family}", name], text=True)
        if name not in match.split(","):
            raise RuntimeError(f"fontconfig substituted {match} for {name}")


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--source", type=Path, help="Path to OPPO Sans 4.0 v1.700 TTF")
    prepare(parser.parse_args().source)
