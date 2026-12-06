"""Rebuild the 2026 income explainer from its approved cut list and frozen audio.

Run from an installed tennislive checkout with ffmpeg, libass/libx264, Noto Sans CJK, and Pillow.
The offline production archive and its Release copy use the same digest.

    python tools/episodes/tennis-income-2026.py --bundle /path/to/tennis-income-2026-production.zip
"""

# sunset: 2027-03-06
from __future__ import annotations

import argparse
import concurrent.futures as futures
import hashlib
import json
import pathlib
import shutil
import subprocess
import sys
import zipfile

from PIL import Image, ImageDraw, ImageFont, ImageOps

N = pathlib.Path(__file__).resolve().parents[2]
sys.path[:0] = [str(N / "src"), str(N / "tools")]
import build_match_reel as native
from render_story_info_band import render as corner_label
from resolve_assets import load_manifest, resolve_id, sha256_of
from tennislive.design_tokens import DARK, rgb
from tennislive.video.explainer import write_subtitles
from tennislive.video.watermark import brand_watermark, watermark_xy

SLUG = "tennis-income-2026"
FACTS = N / "data/facts" / SLUG
W, H, FPS = 1080, 1440, 25
STAMP = "locked-income-2026"
ryba = "source/rybakina-us-open"
zheng = "source/zheng-beijing"


def read_json(file):
    return json.loads(file.read_text(encoding="utf-8"))


def prepare_inputs(bundle_override, work):
    manifest = load_manifest(N / "manifests/explainers" / f"{SLUG}.json")
    bundle_spec = next(
        item for item in manifest["items"] if item["id"] == "source/production-bundle"
    )
    bundle = (
        pathlib.Path(bundle_override).resolve()
        if bundle_override
        else resolve_id(manifest, bundle_spec["id"], N)
    )
    if (
        bundle.stat().st_size != bundle_spec["bytes"]
        or sha256_of(bundle) != bundle_spec["sha256"]
    ):
        raise ValueError(
            f"Production bundle identity differs from manifest: {bundle.name}"
        )
    inputs = {}
    archive_index = {**source_index, **read_json(FACTS / "frozen-takes.json")}
    with zipfile.ZipFile(bundle) as archive:
        for key, record in archive_index.items():
            member = archive.getinfo(record["member"])
            if member.is_dir() or member.file_size != record["bytes"]:
                raise ValueError(f"Invalid production member: {key}")
            suffix = pathlib.Path(member.filename).suffix
            output = work / "inputs" / (record["sha256"] + suffix)
            if not output.is_file() or sha256_of(output) != record["sha256"]:
                output.parent.mkdir(parents=True, exist_ok=True)
                temporary = output.with_suffix(output.suffix + ".part")
                with archive.open(member) as src, temporary.open("wb") as dst:
                    shutil.copyfileobj(src, dst)
                if sha256_of(temporary) != record["sha256"]:
                    temporary.unlink()
                    raise ValueError(f"Input identity differs from source index: {key}")
                temporary.replace(output)
            inputs[key] = output
    return inputs, resolve_id(manifest, "source/brand-outro", N)


def path(asset_id):
    return inputs[asset_id]


def run(args):
    subprocess.run([str(a) for a in args], check=True)


def probe(p):
    return json.loads(
        subprocess.check_output(
            [
                "ffprobe",
                "-v",
                "error",
                "-select_streams",
                "v:0",
                "-show_entries",
                "stream=width,height,duration,nb_frames",
                "-of",
                "json",
                str(p),
            ]
        )
    )["streams"][0]


froot = N / "assets/fonts"
primary = rgb(DARK["primary"])
fg = rgb(DARK["foreground"])
bg = rgb(DARK["background"])


def fonts(kind, size):
    if kind == "cn":
        return ImageFont.truetype(
            "/usr/share/fonts/opentype/noto/NotoSansCJK-Bold.ttc", size, index=2
        )
    fname = {
        "brand": "SmileySans-Oblique.ttf",
        "number": "TLScore-Bold.ttf",
        "latin": "BarlowCondensed-SemiBold.ttf",
    }[kind]
    return ImageFont.truetype(str(froot / fname), size)


def text(d, x, y, value, sty, sz, col=fg, anchor="lt"):
    d.text((x, y), value, font=fonts(sty, sz), fill=col, anchor=anchor)


def statbox(im, kind):
    if not kind:
        return
    d = ImageDraw.Draw(im)
    # Same dark token as the native reel, translucent so the authentic court remains visible.
    data = {
        "open": (
            "全球女运动员收入榜 · 前两名",
            "Sportico 2026　税前估算 / 万美元",
            [("01", "高芙", "4,180"), ("02", "小威廉姆斯", "4,020")],
        ),
        "ranks": (
            "全球女运动员收入榜 · 第三至第五",
            "Sportico 2026　税前估算 / 万美元",
            [
                ("03", "萨巴伦卡", "3,060"),
                ("04", "谷爱凌", "2,730"),
                ("05", "郑钦文", "2,450"),
            ],
        ),
        "estimate": (
            "两种收入，合成一张榜单",
            "Sportico 2026　税前全年估算",
            [("01", "赛场内", "比赛奖金"), ("02", "赛场外", "商业收入")],
        ),
        "compare": (
            "同样的场外收入，差在奖金",
            "Sportico 2026　单位 / 万美元",
            [("", "萨巴伦卡", "860  +  2,200"), ("", "郑钦文", "250  +  2,200")],
        ),
        "reversal": (
            "郑钦文比莱巴金娜多赚了多少？",
            "Sportico 2026　差额 / 万美元",
            [
                ("", "赛场奖金", "-860"),
                ("", "场外收入", "+1,600"),
                ("", "总收入", "+740"),
            ],
        ),
        "pyramid": (
            "同是单打冠军，奖金相差约 2,338 倍",
            "ITF 2026 规程·第185页 / USTA　单位 / 美元",
            [("", "W15 · 32签", "2,352"), ("", "美网女单", "5,500,000")],
        ),
        "top3": (
            "换个算法，榜首就换人",
            "Sportico 2026　单位 / 万美元",
            [
                ("", "总收入 · 高芙", "4,180"),
                ("", "场外收入 · 小威", "4,000"),
                ("", "比赛奖金 · 莱巴金娜", "1,110"),
            ],
        ),
    }
    title, src, rows = data[kind]
    xl, xr = 70, 1010
    h = 85 + len(rows) * 58 + 55
    y = 1122 - h
    d.rounded_rectangle((xl, y, xr, 1122), radius=15, fill=(*bg, 220))
    d.rectangle((xl + 1, y + 22, xl + 7, y + 70), fill=primary)
    text(d, xl + 32, y + 20, title, "brand", 40)
    yy = y + 80
    for i, (num, l, val) in enumerate(rows):
        if i:
            d.line((xl + 30, yy - 8, xr - 30, yy - 8), fill=(*fg, 42), width=2)
        if num:
            text(d, xl + 32, yy, num, "number", 37, primary)
        text(d, xl + (105 if num else 32), yy, l, "cn", 34)
        style = "number" if not any("\u3400" <= c <= "\u9fff" for c in val) else "cn"
        text(
            d,
            xr - 31,
            yy - 1,
            val,
            style,
            47 if style == "number" else 35,
            primary,
            "rt",
        )
        yy += 58
    text(d, xl + 32, yy + 7, src, "cn", 23, (*fg, 218))


def still(src, cx=0.5, cy=0.38):
    image = ImageOps.exif_transpose(Image.open(path(src))).convert("RGB")
    return ImageOps.fit(
        image, (W, H), method=Image.Resampling.LANCZOS, centering=(cx, cy)
    )


def make_document():
    src = Image.open(path("source/itf-w15")).convert("RGB")
    w, h = src.size
    clip = Image.open(path("source/itf-w15-winner-column")).convert("RGB")
    clip = clip.resize(
        (770, round(clip.height * 770 / clip.width)), Image.Resampling.LANCZOS
    )
    if clip.height > 775:
        clip.thumbnail((825, 775), Image.Resampling.LANCZOS)
    im = Image.new("RGBA", (W, H))
    d = ImageDraw.Draw(im)
    x, y = (W - clip.width) // 2, 360
    d.rounded_rectangle(
        (x - 16, y - 16, x + clip.width + 16, y + clip.height + 82),
        radius=14,
        fill=(*bg, 233),
    )
    im.paste(clip, (x, y))
    text(
        d,
        x + 8,
        y + clip.height + 24,
        "ITF 2026 规程 · 印刷第178页 / PDF第185页",
        "cn",
        24,
    )
    return im


def exhibit_panel(src):
    im = Image.new("RGBA", (W, H))
    d = ImageDraw.Draw(im)
    s = ImageOps.exif_transpose(Image.open(path(src))).convert("RGB")
    if src == "source/tea-order":
        s = s.crop((0, 0, s.width, s.height - 46))
    maxw, maxh = 710, 756
    sz = min(maxw / s.width, maxh / s.height)
    s = s.resize((round(s.width * sz), round(s.height * sz)), Image.Resampling.LANCZOS)
    x = (W - s.width) // 2
    y = (H - s.height) // 2 - 15
    d.rounded_rectangle(
        (x - 4, y - 4, x + s.width + 4, y + s.height + 4), radius=4, fill=(*fg, 244)
    )
    im.paste(s, (x, y))
    return im


def make_overlay(s, index):
    im = Image.new("RGBA", (W, H))
    if s["typ"] == "cover":
        return im
    if s["typ"] == "exhibit":
        im = Image.alpha_composite(im, exhibit_panel(s["src"]))
    if s["typ"] == "document":
        pass
    statbox(im, s["chart"])
    brand = Image.open(logo).convert("RGBA")
    im.alpha_composite(brand, watermark_xy(0))
    if s["labels"]:
        head, kicker, detail = s["labels"]
        band = OUT / f"corner-{index}.png"
        corner_label(kicker, head, detail, band)
        b = Image.open(band).convert("RGBA")
        b = b.resize((648, round(b.height * 648 / b.width)), Image.Resampling.LANCZOS)
        im.alpha_composite(b, (W - 36 - 648, 144))
    return im


def render_single(item):
    i, s = item
    n = s["bf"] - s["af"]
    target = OUT / f"base_{i:02d}.mp4"
    if n <= 0:
        raise ValueError((s, n))
    overlay = make_overlay(s, i)
    op = OUT / f"overlay_{i:02d}.png"
    overlay.save(op)
    args = [
        "ffmpeg",
        "-v",
        "error",
        "-y",
        "-filter_complex_threads",
        "1",
        "-threads",
        "1",
    ]
    actual = s["src"]
    kind = s["typ"]
    cx = s["cx"]
    sec = s["lo"]
    duration = n / FPS
    trail = 0.48
    if kind == "document":
        ph = OUT / f"photo_{i:02d}.jpg"
        still("source/w15-gaborone", 0.98, 0.22).save(ph, quality=96)
        args += ["-loop", "1", "-framerate", FPS, "-i", ph]
        transform = f"scale=1350:1800,zoompan=z='1+0.035*(1-exp(-on/120))':x='iw/2-iw/zoom/2':y='ih/2-ih/zoom/2':d=1:s=1080x1440:fps={FPS},setsar=1"
    elif kind == "cover":
        args += ["-loop", "1", "-framerate", FPS, "-i", path(actual)]
        transform = "scale=1080:1440,setsar=1"
    elif kind in ("video", "document", "exhibit"):
        if kind == "document":
            # Neutral sporting background from the official match recording, fully blurred behind the regulation.
            actual = ryba
            sec = 3
            cx = 0.5
        if kind == "exhibit":
            actual = "source/tea-shop"
            sec = 0.2 if "promotion" in s["src"] else 10.6
            cx = 0.5
        actualpath = path(actual)
        m = probe(actualpath)
        cw, ch, x, y = native.native_source_crop_window(m["width"], m["height"], cx=cx)
        if actual == zheng and not (31.55 <= sec and sec + duration + 0.48 <= 43.65):
            raise ValueError(
                f"Zheng scene {i}: {sec} + {duration}; only upright trophy windows allowed"
            )
        if actual == ryba and sec + duration + trail > 59.0:
            sec = max(0, 59 - duration - trail)
        elif m.get("duration") and sec + duration + trail > float(m["duration"]):
            sec = max(0, float(m["duration"]) - duration - trail)
        args += ["-ss", f"{sec:.4f}", "-i", actualpath]
        transform = f"crop={cw}:{ch}:{x}:{y},scale=1080:1440:flags=lanczos,fps={FPS},setpts=PTS-STARTPTS,setsar=1"
        if kind in ("document", "exhibit"):
            transform += ",gblur=sigma=14,eq=brightness=-0.12:saturation=0.66"
        elif s["chart"]:
            transform += ",gblur=sigma=2,eq=brightness=-0.06:saturation=0.93"
    elif kind == "photo":
        ph = OUT / f"photo_{i:02d}.jpg"
        still(s["src"], s["cx"], s["cy"]).save(ph, quality=97)
        args += ["-loop", "1", "-framerate", FPS, "-i", ph]
        transform = f"scale=1350:1800,zoompan=z='1+0.045*(1-exp(-on/{max(n * 0.5, 1):.2f}))':x='iw/2-iw/zoom/2':y='ih/2-ih/zoom/2':d=1:s=1080x1440:fps={FPS},setsar=1"
    else:
        raise ValueError(kind)
    args += ["-loop", "1", "-framerate", FPS, "-i", op]
    graph = f"[0:v]{transform}[base];[base][1:v]overlay=0:0,format=yuv420p[out]"
    if kind == "document":
        doc = OUT / "itf-document.png"
        make_document().save(doc)
        args += ["-loop", "1", "-framerate", FPS, "-i", doc]
        graph = f"[0:v]{transform}[base];[base][2:v]overlay=0:0:enable='between(t,3.35,7.80)'[evidence];[evidence][1:v]overlay=0:0,format=yuv420p[out]"
    args += [
        "-filter_complex",
        graph,
        "-map",
        "[out]",
        "-frames:v",
        n + 12,
        "-an",
        "-c:v",
        "libx264",
        "-threads",
        "2",
        "-preset",
        "ultrafast",
        "-crf",
        "13",
        "-video_track_timescale",
        "25000",
        target,
    ]
    key = hashlib.sha256(
        (STAMP + str(s) + str(args) + source_index[actual]["sha256"]).encode()
    ).hexdigest()
    old = target.with_suffix(".key")
    if old.is_file() and old.read_text() == key and target.is_file():
        return
    run(args)
    old.write_text(key)
    print("BASE", i, s["scene"], round(duration, 2), flush=True)


def captions_for(t0, t1, cues, output):
    rows = [
        (max(c["start"], t0) - t0, min(c["end"], t1) - t0, c["text"])
        for c in cues
        if c["start"] < t1 - 0.007 and c["end"] > t0 + 0.007
    ]
    write_subtitles(
        rows, output, height=H, margin_v=1284, outline=3, shadow=1, bottom_margin=136
    )


def finish_single(item):
    i, s, parts, cues = item
    n = s["bf"] - s["af"]
    ss = n / FPS
    b = OUT / f"base_{i:02d}.mp4"
    dest = OUT / f"out_{i:02d}.mp4"
    a = OUT / f"sub_{i:02d}.ass"
    captions_for(s["af"] / FPS, s["bf"] / FPS, cues, a)
    args = [
        "ffmpeg",
        "-v",
        "error",
        "-y",
        "-filter_complex_threads",
        "1",
        "-threads",
        "1",
    ]
    if i and s["blend"]:
        prev = OUT / f"base_{i - 1:02d}.mp4"
        old = parts[i - 1]
        last = (old["bf"] - old["af"]) / FPS
        args += ["-ss", f"{last:.3f}", "-i", prev, "-threads", "1", "-i", b]
        graph = "[0:v]setpts=PTS-STARTPTS,format=yuva420p,fade=t=out:st=0:d=0.48:alpha=1[old];[1:v]setpts=PTS-STARTPTS[now];[now][old]overlay=eof_action=pass:repeatlast=0[scene];"
    else:
        args += ["-i", b]
        graph = "[0:v]setpts=PTS-STARTPTS[scene];"
    if s["typ"] == "cover":
        graph += "[scene]format=yuv420p[final]"
    else:
        graph += f"[scene]subtitles='{a}':fontsdir='{froot}',format=yuv420p[final]"
    args += [
        "-filter_complex",
        graph,
        "-map",
        "[final]",
        "-frames:v",
        n,
        "-an",
        "-c:v",
        "libx264",
        "-threads",
        "2",
        "-preset",
        "veryfast",
        "-crf",
        "17",
        "-color_primaries",
        "bt709",
        "-color_trc",
        "bt709",
        "-colorspace",
        "bt709",
        "-video_track_timescale",
        "25000",
        dest,
    ]
    key = hashlib.sha256(
        (
            STAMP
            + str(s)
            + a.read_text()
            + str(b.stat().st_mtime_ns)
            + str((OUT / f"base_{max(0, i - 1):02d}.mp4").stat().st_mtime_ns)
            + str(args)
        ).encode()
    ).hexdigest()
    old = dest.with_suffix(".key")
    if old.is_file() and old.read_text() == key and dest.is_file():
        return
    run(args)
    old.write_text(key)
    print("FINAL", i, s["scene"], round(ss, 2), flush=True)


def master(parts):
    outro = brand_outro
    op = OUT / "outro-picture.mp4"
    dur = (parts[-1]["bf"]) / FPS
    run(
        [
            "ffmpeg",
            "-v",
            "error",
            "-y",
            "-i",
            outro,
            "-vf",
            "fps=25,setsar=1,format=yuv420p",
            "-an",
            "-c:v",
            "libx264",
            "-preset",
            "veryfast",
            "-crf",
            "17",
            "-threads",
            "2",
            "-video_track_timescale",
            25000,
            op,
        ]
    )
    for i, s in enumerate(parts):
        f = OUT / f"out_{i:02d}.mp4"
        p = probe(f)
        if int(p["nb_frames"]) != s["bf"] - s["af"]:
            raise RuntimeError((f, p["nb_frames"], s))
    f = OUT / "concat.txt"
    f.write_text(
        "".join(
            "file '"
            + str(OUT / f"out_{i:02d}.mp4")
            + "'\nduration "
            + f"{(s['bf'] - s['af']) / FPS:.5f}\n"
            for i, s in enumerate(parts)
        )
        + "file '"
        + str(op)
        + "'\n"
    )
    dest = destination
    run(
        [
            "ffmpeg",
            "-v",
            "error",
            "-y",
            "-f",
            "concat",
            "-safe",
            "0",
            "-i",
            f,
            "-i",
            path("audio/narration-mix"),
            "-i",
            outro,
            "-filter_complex",
            f"[1:a]aresample=48000,apad,atrim=duration={dur:.3f},asetpts=PTS-STARTPTS[a];[2:a]aresample=48000,asetpts=PTS-STARTPTS[b];[a][b]concat=n=2:v=0:a=1[aout]",
            "-map",
            "0:v",
            "-map",
            "[aout]",
            "-c:v",
            "copy",
            "-bsf:v",
            "setts=pts=PTS:dts=DTS:duration=1000",
            "-video_track_timescale",
            "25000",
            "-c:a",
            "aac",
            "-b:a",
            "208k",
            "-ar",
            "48000",
            "-movflags",
            "+faststart",
            "-metadata",
            "title=高芙第一，郑钦文第五｜网球有故事",
            "-metadata",
            "artist=网球时差",
            dest,
        ]
    )
    print("MASTER", dest, flush=True)


if __name__ == "__main__":
    cli = argparse.ArgumentParser(description=__doc__)
    cli.add_argument(
        "--bundle",
        type=pathlib.Path,
        help="Local copy of the immutable Release production archive",
    )
    cli.add_argument(
        "--work", type=pathlib.Path, default=N / "output/explainers" / SLUG / "work"
    )
    cli.add_argument(
        "--output",
        type=pathlib.Path,
        default=N / "output/explainers" / SLUG / f"{SLUG}.mp4",
    )
    cli.add_argument(
        "--verify-only",
        action="store_true",
        help="Verify every input without rendering",
    )
    args = cli.parse_args()
    source_index = read_json(FACTS / "source-index.json")
    spec = read_json(N / "specs/explainers" / f"{SLUG}.json")
    timeline = read_json(FACTS / "timeline.json")
    inputs, brand_outro = prepare_inputs(args.bundle, args.work.resolve())
    if args.verify_only:
        print(
            f"{len(inputs)} frozen inputs verified against the bundle and asset manifest."
        )
        sys.exit(0)
    OUT = args.work.resolve() / "render"
    OUT.mkdir(parents=True, exist_ok=True)
    destination = args.output.resolve()
    destination.parent.mkdir(parents=True, exist_ok=True)
    logo = OUT / "mark.png"
    brand_watermark(logo, "网球有故事", spec["topic"])
    parts = spec["cuts"]
    cues = timeline["cues"]
    with futures.ThreadPoolExecutor(4) as pool:
        list(pool.map(render_single, enumerate(parts)))
    with futures.ThreadPoolExecutor(4) as pool:
        list(
            pool.map(
                finish_single, ((i, shot, parts, cues) for i, shot in enumerate(parts))
            )
        )
    master(parts)
