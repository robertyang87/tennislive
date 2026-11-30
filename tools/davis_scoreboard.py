"""Davis Cup Final 8 emerald/lime two-row graphic, measured on 2026 originals.

The lime current-set column must span both player rows, with white country
letters in both rows on the adjoining emerald container. Court green alone is
never a board. Alpha follows each observed row contour; no rectangular court
patch survives the broadcast graphic's withdrawal.
"""
from __future__ import annotations

import hashlib
import json
import subprocess
from pathlib import Path

import numpy as np

PROFILE = "davis-final8-emerald-v1"
HINT_SLACK = 1.3


def _colours(band):
    r, g, b = (band[:, :, i].astype(np.int16) for i in range(3))
    emerald = (r < 70) & (g - r > 15) & (g - b > -15)
    lime = (r > 105) & (g > 185) & (g - b > 100) & (r - b > 55)
    white = (np.minimum.reduce([r, g, b]) > 155) & (
        np.maximum.reduce([r, g, b]) - np.minimum.reduce([r, g, b]) < 65)
    return emerald, lime, white


def frame_mask(band):
    h, w = band.shape[:2]
    if h < 35 or w < 2 * h:
        return None
    green, lime, white = _colours(band)
    # A current-set cell extends from top to bottom, unlike a tennis ball,
    # country flag or BREAK POINT label in just one row.
    columns = lime[6:h-6].mean(0) > .55
    columns[:int(1.3*h)] = False
    columns[int(4*h):] = False
    indices = np.flatnonzero(columns)
    if indices.size < max(6, int(.12*h)):
        return None
    names = slice(int(.75*h), int(1.35*h))
    if not (white[8:h//2, names].mean() > .025
            and white[h//2:h-6, names].mean() > .025
            and green[8:h-6, 25:int(1.6*h)].mean() > .45):
        return None
    anchor = int(indices[-1]) + 1
    limit = min(w, anchor + int(1.15*h))
    signature = green | lime
    fraction = signature.mean(0)
    edge = None
    for x in range(anchor + 2, limit - 4):
        if (fraction[x:x+4] < .25).all():
            edge = x
            break
    if edge is None:
        return None  # no observable boundary: never guess a large green patch
    mask = np.zeros((h, w), np.uint8)
    for y in range(h):
        xs = np.flatnonzero(signature[y, :edge])
        if xs.size >= 6:
            left, right = max(0, int(xs[0])-1), min(edge, int(xs[-1])+2)
            mask[y, left:right] = 255
    if np.count_nonzero(mask) < h * anchor * .65:
        return None
    return mask


def board_edge(band, cap=None):
    mask = frame_mask(band)
    if mask is None:
        return None
    return int(np.flatnonzero(mask.any(0))[-1]) + 1


def scan(source, box, start, seconds, fps, decode_transform=None):
    x0, y0, x1, y1 = box
    sw = int(subprocess.check_output([
        "ffprobe", "-v", "error", "-select_streams", "v:0", "-show_entries",
        "stream=width", "-of", "csv=p=0", str(source)], text=True).split(",")[0])
    prefilter = ""
    if decode_transform:
        sw = int(decode_transform["size"][0])
        prefilter = str(decode_transform["vf"]).rstrip(",") + ","
    width = min(sw-x0, max(int((x1-x0)*HINT_SLACK), sw//2-x0))
    h = y1-y0
    cmd = ["ffmpeg", "-v", "error", "-threads", "1", "-ss", str(start),
           "-t", str(seconds), "-i", str(source), "-an", "-sn", "-vf",
           f"{prefilter}format=rgb24,crop={width}:{h}:{x0}:{y0},fps={fps}", "-f", "rawvideo", "-"]
    proc = subprocess.Popen(cmd, stdout=subprocess.PIPE, stderr=subprocess.PIPE)
    frames = []
    try:
        while True:
            raw = proc.stdout.read(width*h*3)
            if not raw:
                break
            if len(raw) != width*h*3:
                raise RuntimeError("Incomplete Davis Cup score scan frame")
            frames.append(frame_mask(np.frombuffer(raw, np.uint8).reshape(h, width, 3)))
        err = proc.stderr.read()
        if proc.wait():
            raise RuntimeError(err.decode(errors="replace"))
    finally:
        if proc.poll() is None:
            proc.kill()
    if not frames:
        raise RuntimeError("Davis Cup score scan decoded no frames")
    return frames, width


def _write(frames, width, h, fps, dest):
    dest.parent.mkdir(parents=True, exist_ok=True)
    enc = subprocess.Popen([
        "ffmpeg", "-v", "error", "-y", "-f", "rawvideo", "-pixel_format", "gray",
        "-video_size", f"{width}x{h}", "-framerate", fps, "-i", "-", "-an",
        "-c:v", "ffv1", "-threads", "1", str(dest)],
        stdin=subprocess.PIPE, stderr=subprocess.PIPE)
    blank = np.zeros((h, width), np.uint8)
    try:
        for mask in frames:
            enc.stdin.write((blank if mask is None else mask[:, :width]).tobytes())
        enc.stdin.close()
        err = enc.stderr.read()
        if enc.wait():
            raise RuntimeError(err.decode(errors="replace"))
    finally:
        if enc.poll() is None:
            enc.kill()


def resolve_masks(sources, segments, outdir, fps, tail, *, decode_transforms=None):
    records = []
    for i, seg in enumerate(segments):
        if not seg.score_inset:
            continue
        box = seg.score_inset
        frames, _ = scan(Path(sources[seg.source]), box, seg.start,
                         seg.end-seg.start+tail*seg.speed, fps,
                         (decode_transforms or {}).get(seg.source))
        live = [m for m in frames if m is not None]
        if not live:
            raise RuntimeError(f"Segment {i+1}: no calibrated Davis Cup graphic")
        edges = [int(np.flatnonzero(m.any(0))[-1])+1 for m in live]
        right = max(edges)
        right += right % 2
        dest = Path(outdir)/"score_masks"/f"segment-{i+1:02d}.mkv"
        _write(frames, right, box[3]-box[1], fps, dest)
        seg.score_inset = (box[0], box[1], box[0]+right, box[3])
        seg.score_inset_mask = str(dest.resolve())
        seg.score_inset_spans = None
        records.append({"segment":i, "frames":len(frames), "present_frames":len(live),
                        "board_edges":[min(edges),max(edges)], "right":right,
                        "mask":str(dest), "mask_sha256":hashlib.sha256(dest.read_bytes()).hexdigest()})
        print(f"[score-mask] Davis Cup segment {i+1}: {len(live)}/{len(frames)} frames, width {min(edges)}–{max(edges)}")
    p = Path(outdir)/"scoreboard_qc.json"
    p.write_text(json.dumps({"status":"pass","profile":PROFILE,"segments":records},indent=2)+"\n")
    return p
