"""Render the 2026 income episode in native 1080×1440 from verified media.

Use --bundle with the HD production ZIP(s) for an offline render. Without local
archives the repository asset resolver retrieves the corresponding Release items.
"""

# sunset: 2027-03-06
from __future__ import annotations
import shutil
import sys
import zipfile
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
from PIL import Image, ImageDraw, ImageFont, ImageOps
import argparse
import hashlib
import json
import subprocess as sp

REPO = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(REPO / "tools"))
from resolve_assets import load_manifest, resolve_id, sha256_of

SLUG = "tennis-income-2026"
FONTS = REPO / "assets/fonts"
W, H, FPS = 1080, 1440, 25


def prepare_inputs(manifest, inventory, local_bundles, work):
    """Verify component digests before exposing media paths to FFmpeg."""
    package_ids = sorted({record["package"] for record in inventory.values()})
    supplied = {p.name: p.resolve(strict=True) for p in local_bundles}
    recorded = {item["id"]: item for item in manifest["items"]}
    expected_names = {recorded[key]["uri"].rsplit("/", 1)[-1] for key in package_ids}
    unused = sorted(supplied.keys() - expected_names)
    if unused:
        raise ValueError(f"Unexpected production archive(s): {unused}")
    outputs = {}
    dest_root = work / "verified-inputs"
    dest_root.mkdir(parents=True, exist_ok=True)
    for package_id in package_ids:
        row = recorded[package_id]
        filename = row["uri"].rsplit("/", 1)[-1]
        archive_path = supplied.get(filename)
        if archive_path is None:
            archive_path = resolve_id(manifest, package_id, REPO)
        if (
            archive_path.stat().st_size != row["bytes"]
            or sha256_of(archive_path) != row["sha256"]
        ):
            raise ValueError(
                f"Production package differs from the manifest: {filename}"
            )
        with zipfile.ZipFile(archive_path) as package:
            for key, record in inventory.items():
                if record["package"] != package_id:
                    continue
                entry = package.getinfo(record["member"])
                if entry.is_dir() or entry.file_size != record["bytes"]:
                    raise ValueError(f"Invalid packaged asset: {key}")
                suffix = Path(entry.filename).suffix
                dest = dest_root / (record["sha256"] + suffix)
                if not dest.is_file() or sha256_of(dest) != record["sha256"]:
                    partial = dest.with_suffix(suffix + ".part")
                    with package.open(entry) as src, partial.open("wb") as dst:
                        shutil.copyfileobj(src, dst)
                    if sha256_of(partial) != record["sha256"]:
                        partial.unlink()
                        raise ValueError(
                            f"Media digest differs from the manifest: {key}"
                        )
                    partial.replace(dest)
                outputs[key] = dest
    return outputs


def bind_inputs(value, inputs):
    if isinstance(value, dict):
        return {key: bind_inputs(subvalue, inputs) for key, subvalue in value.items()}
    if isinstance(value, list):
        return [bind_inputs(subvalue, inputs) for subvalue in value]
    if isinstance(value, str) and value in inputs:
        return str(inputs[value])
    return value


def run(args):
    return sp.run([str(a) for a in args], check=True, stdout=sp.PIPE).stdout


def probe(path):
    return json.loads(
        run(
            [
                "ffprobe",
                "-v",
                "error",
                "-select_streams",
                "v:0",
                "-show_entries",
                "stream=width,height,nb_frames,duration",
                "-of",
                "json",
                path,
            ]
        )
    )["streams"][0]


def source_rect(sw, sh, w, h, center):
    # center uses a source-normalized focal point rather than a fraction of spare margin.
    unit = min(sw / w, sh / h)
    cw, ch = int(w * unit) // 2 * 2, int(h * unit) // 2 * 2
    x = min(max(0, int(center[0] * sw - cw / 2)), sw - cw) // 2 * 2
    y = min(max(0, int(center[1] * sh - ch / 2)), sh - ch) // 2 * 2
    if cw < w or ch < h:
        raise ValueError(
            f"source {sw}x{sh} crop {cw}x{ch} cannot natively fill {w}x{h}"
        )
    return x, y, cw, ch


def plate(record, output):
    # A rights/source caption and a clear boundary belong to each archive insert.
    im = Image.new("RGB", (W, H), "#080e1d")
    dr = ImageDraw.Draw(im)
    top, bottom = (26, 42, 64), (8, 14, 29)
    for y in range(H):
        frac = y / (H - 1)
        col = tuple(int(a * (1 - frac) + b * frac) for a, b in zip(top, bottom))
        dr.line((0, y, W, y), fill=col)
    if record:
        pos, en, cn = record
        dr.rectangle((68, pos + 2, 137, pos + 6), fill="#c9f46b")
        f = ImageFont.truetype(str(FONTS / "BarlowCondensed-SemiBold.ttf"), 37)
        dr.text((68, pos + 19), en, font=f, fill="#e6efda")
        if cn:
            f = ImageFont.truetype(str(FONTS / "NotoSansSC-Regular-sub.ttf"), 25)
            dr.text((70, pos + 69), cn, font=f, fill="#c7d5c9")
    im.save(output)


def process(job):
    i, j, scene, cut = job
    tag = f"{i:02d}-{j:02d}"
    output = OUT / f"shot-{tag}.mp4"
    digest = hashlib.sha256(
        json.dumps([scene["af"], cut, scene["overlay"]], sort_keys=True).encode()
        + Path(__file__).read_bytes()
    ).hexdigest()
    marker = output.with_suffix(".sha")
    if output.is_file() and marker.is_file() and marker.read_text() == digest:
        return output
    n = cut["frames"]
    offset = cut["offset"]
    args = [
        "ffmpeg",
        "-hide_banner",
        "-loglevel",
        "error",
        "-y",
        "-filter_complex_threads",
        "1",
    ]
    chain = []
    audit = []
    streams = []
    idx = 0

    def inputfile(flags, path):
        nonlocal idx
        args.extend(["-threads", "1", *flags, "-i", path])
        idx += 1
        return idx - 1

    full = cut["layers"][0]["box"] == [0, 0, W, H]
    if not full:
        bg = OUT / f"plate-{tag}.png"
        plate(cut.get("credit"), bg)
        k = inputfile(["-loop", "1", "-framerate", FPS], bg)
        chain.append(f"[{k}:v]format=yuv420p,setsar=1[plane]")
        streams.append("plane")
    for q, layer in enumerate(cut["layers"]):
        source = Path(layer["src"])
        x, y, w, h = layer["box"]
        cx = layer.get("center", [0.5, 0.5])
        if source.suffix.lower() in (".jpg", ".jpeg", ".png", ".webp"):
            with Image.open(source) as original:
                im = ImageOps.exif_transpose(original).convert("RGB")
            sw, sh = im.size
            a, b, cw, ch = source_rect(sw, sh, w, h, cx)
            im = im.crop((a, b, a + cw, b + ch))
            zoom = layer.get("zoom", 0)
            factor = min(cw / w, ch / h, 1.20 if zoom else 1)
            tw, th = int(w * factor) // 2 * 2, int(h * factor) // 2 * 2
            zoom = min(zoom, max(0, min(tw / w, th / h) - 1))
            still = OUT / f"picture-{tag}-{q}.png"
            im.resize((tw, th), Image.Resampling.LANCZOS).save(still, compress_level=1)
            if zoom:
                k = inputfile(["-framerate", FPS], still)
                transform = (
                    f"zoompan=z='1+{zoom:.5f}*on/{max(n - 1, 1)}':x='iw/2-iw/zoom/2':"
                    f"y='ih/2-ih/zoom/2':d={n}:s={w}x{h}:fps={FPS}"
                )
            else:
                k = inputfile(["-loop", "1", "-framerate", FPS], still)
                transform = f"scale={w}:{h}:flags=lanczos"
        else:
            meta = probe(source)
            sw, sh = meta["width"], meta["height"]
            a, b, cw, ch = source_rect(sw, sh, w, h, cx)
            start = layer.get("start", 0)
            if start + n / FPS > float(meta["duration"]) + 0.055:
                raise ValueError((tag, source, start, n / FPS, meta["duration"]))
            k = inputfile(["-ss", f"{start:.6f}"], source)
            transform = f"fps={FPS},crop={cw}:{ch}:{a}:{b},scale={w}:{h}:flags=lanczos"
            zoom = 0
        name = f"L{q}"
        chain.append(
            f"[{k}:v]{transform},setsar=1,setpts=PTS-STARTPTS,format=yuv420p[{name}]"
        )
        if not streams:
            streams.append(name)
        else:
            new = f"P{q}"
            chain.append(
                f"[{streams[-1]}][{name}]overlay={x}:{y}:eof_action=pass[{new}]"
            )
            streams.append(new)
        audit.append(
            dict(
                source=str(source),
                source_wh=[sw, sh],
                source_crop_xywh=[a, b, cw, ch],
                display_xywh=[x, y, w, h],
                source_in=layer.get("start", 0),
                max_zoom=zoom,
            )
        )
    name = streams[-1]

    def add_overlay(path, title, condition=""):
        nonlocal name
        k = inputfile(["-loop", "1", "-framerate", FPS], path)
        chain.append(f"[{name}][{k}:v]overlay=0:0{condition}[{title}]")
        name = title

    if scene.get("document"):
        add_overlay(
            inputs["graphic/itf-w15-table"],
            "evidence",
            ":enable='between(t,3.35,7.80)'",
        )
    overlay = Path(scene["overlay"])
    if i in (17, 18):
        # The old enlarged press screencaps lived in this overlay. The new native images
        # are mounted as independent, measured sources.
        base = Image.open(overlay).convert("RGBA")
        base.paste((0, 0, 0, 0), (0, 316, W, H))
        overlay = OUT / f"clean-{tag}.png"
        base.save(overlay)
    add_overlay(overlay, "branded")
    ass = scene["captions"]
    chain.append(
        f"[{name}]setpts=PTS+{offset}/({FPS}*TB),subtitles='{ass}':fontsdir='{FONTS}',setpts=PTS-STARTPTS,format=yuv420p[final]"
    )
    args += [
        "-filter_complex",
        ";".join(chain),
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
        "15",
        "-color_primaries",
        "bt709",
        "-color_trc",
        "bt709",
        "-colorspace",
        "bt709",
        "-video_track_timescale",
        "25000",
        "-movflags",
        "+faststart",
        output,
    ]
    run(args)
    if int(probe(output)["nb_frames"]) != n:
        raise ValueError((tag, "frame count mismatch"))
    (OUT / f"audit-{tag}.json").write_text(
        json.dumps(
            dict(scene=i, cut=j, af=scene["af"] + offset, frames=n, layers=audit),
            indent=2,
        )
    )
    marker.write_text(digest)
    print("Rendered", tag, n, "frames", flush=True)
    return output


def main():
    global V, OUT, inputs
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--jobs", type=int, default=3)
    parser.add_argument(
        "--only", nargs="*", type=int, help="Render selected zero-based scene numbers"
    )
    parser.add_argument(
        "--bundle",
        type=Path,
        nargs="*",
        default=[],
        help="Offline HD production archive(s)",
    )
    parser.add_argument(
        "--work", type=Path, default=REPO / "output/explainers" / SLUG / "hd-work"
    )
    parser.add_argument(
        "--output",
        type=Path,
        default=REPO / "output/explainers" / SLUG / f"{SLUG}-hd.mp4",
    )
    parser.add_argument("--verify-only", action="store_true")
    parser.add_argument(
        "--remux-locked",
        action="store_true",
        help="Assemble the approved encoded picture cuts and frozen sound without re-encoding",
    )
    args = parser.parse_args()
    V = args.work.resolve()
    OUT = V / "render"
    OUT.mkdir(parents=True, exist_ok=True)
    destination = args.output.resolve()
    destination.parent.mkdir(parents=True, exist_ok=True)
    manifest = load_manifest(REPO / "manifests/explainers" / f"{SLUG}.json")
    inventory = json.loads(
        (REPO / "data/facts" / SLUG / "source-index.json").read_text()
    )
    inputs = prepare_inputs(manifest, inventory, args.bundle, V)
    if args.verify_only:
        print(f"Verified {len(inputs)} production inputs.")
        return
    episode = json.loads((REPO / "specs/explainers" / f"{SLUG}.json").read_text())
    spec = bind_inputs(episode["hd_edit"], inputs)
    tasks = [
        (i, j, sc, c)
        for i, sc in enumerate(spec["scenes"])
        if args.only is None or i in args.only
        for j, c in enumerate(sc["cuts"])
    ]
    if args.remux_locked:
        files = [Path(cut["approved_picture"]) for _, _, _, cut in tasks]
    else:
        with ThreadPoolExecutor(args.jobs) as pool:
            files = list(pool.map(process, tasks))
    if args.only is not None:
        return
    files.append(Path(spec["outro"]))
    playlist = OUT / "concat.txt"
    counts = [job[3]["frames"] for job in tasks] + [int(probe(files[-1])["nb_frames"])]
    playlist.write_text(
        "".join(
            "file '" + str(f.resolve()) + "'\nduration " + f"{n / FPS:.6f}\n"
            for f, n in zip(files, counts)
        )
    )
    run(
        [
            "ffmpeg",
            "-hide_banner",
            "-v",
            "error",
            "-y",
            "-f",
            "concat",
            "-safe",
            "0",
            "-i",
            playlist,
            "-i",
            spec["audio"],
            "-map",
            "0:v:0",
            "-map",
            "1:a:0",
            "-c",
            "copy",
            "-bsf:v",
            "setts=pts=PTS:dts=DTS:duration=1000",
            "-video_track_timescale",
            "25000",
            "-movflags",
            "+faststart",
            "-metadata",
            "title=奖金之外｜网球有故事",
            "-metadata",
            "artist=网球时差",
            destination,
        ]
    )
    if args.remux_locked:
        master = next(row for row in manifest["items"] if row["id"] == "misc/film")
        if sha256_of(destination) != master["sha256"]:
            raise ValueError("Remuxed master digest differs from the locked master.")
        print(f"Verified locked master: {master['sha256']}")
        return
    reports = [
        json.loads((OUT / f"audit-{i:02d}-{j:02d}.json").read_text())
        for i, j, _, _ in tasks
    ]
    (V / "pixel-audit.json").write_text(
        json.dumps(reports, ensure_ascii=False, indent=2)
    )
    print(probe(destination))


if __name__ == "__main__":
    main()
