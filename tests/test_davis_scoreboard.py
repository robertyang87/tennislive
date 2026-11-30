"""Real Final 8 positives, graphic withdrawal and court-background negatives."""
import json
import sys
from pathlib import Path
from types import SimpleNamespace

import numpy as np
import pytest
from PIL import Image

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "tools"))
import davis_scoreboard as D
from build_match_reel import ReelError, scoreboard_profile

FIXTURES = ROOT / "tests/fixtures/davis-final8"
ROWS = json.loads((FIXTURES / "annotations.json").read_text())


@pytest.mark.parametrize("row", ROWS, ids=[r["file"] for r in ROWS])
def test_real_graphic_and_absent_frames(row):
    band = np.asarray(Image.open(FIXTURES / row["file"]))
    edge = D.board_edge(band)
    assert (edge is not None) == row["present"]
    if edge:
        assert abs(edge - row["measured_edge"]) <= 1
        mask = D.frame_mask(band)
        # Both rows, including the lower country's glyphs and score, survive.
        assert mask[20:38, 80:130].mean() == 255
        assert mask[65:87, 80:130].mean() == 255
        assert not mask[:, edge:].any()
        assert not mask[:5, :5].any()  # outside the actual rounded contour


def test_lime_object_alone_is_not_a_board():
    band = np.zeros((102, 884, 3), np.uint8)
    band[:] = (90, 160, 115)
    band[:, 175:211] = (160, 245, 20)
    assert D.frame_mask(band) is None


def test_final8_profile_does_not_claim_qualifier_graphics():
    spec = {"topbar":{"line1":"2026 戴维斯杯总决赛 决赛"},
            "segments":[{"score_inset":True}]}
    assert scoreboard_profile(spec) == "itf-davis-finals"
    spec["layout"] = "band"
    assert scoreboard_profile(spec) == "itf-davis-finals"
    spec.pop("layout")
    spec["topbar"]["line1"] = "2026 戴维斯杯资格赛 第二轮"
    with pytest.raises(ReelError):
        scoreboard_profile(spec)


def test_davis_band_requires_native_mask_evidence_but_legacy_band_does_not(tmp_path):
    from check_reel_landed import scoreboard_evidence_expected, scoreboard_geometry_problem
    spec = {"layout": "band", "topbar": {"line1": "2026 戴维斯杯总决赛 决赛"},
            "segments": [{"score_inset": True}]}
    assert scoreboard_evidence_expected(spec)
    # An absent native audit must block, even for the band layout.
    assert scoreboard_geometry_problem(tmp_path / 'film.mp4', tmp_path / 'spec.json', spec)
    spec['segments'][0]['score_inset'] = False
    assert not scoreboard_evidence_expected(spec)
    spec['segments'][0]['score_inset'] = True
    spec['topbar']['line1'] = 'Legacy unknown broadcast'
    assert not scoreboard_evidence_expected(spec)


def test_masks_preserve_live_rows_and_disappear(tmp_path, monkeypatch):
    band = np.asarray(Image.open(FIXTURES / "final_d-370.png"))
    mask = D.frame_mask(band)
    monkeypatch.setattr(D,"scan",lambda *a,**k:([mask,mask,None,None],884))
    seg = SimpleNamespace(score_inset=(76,928,430,1030), source="main",
                          start=0,end=.16,speed=1)
    D.resolve_masks({"main":Path("unused")},[seg],tmp_path,"25",0)
    import subprocess
    raw = subprocess.check_output(["ffmpeg","-v","error","-i",seg.score_inset_mask,
                                   "-pix_fmt","gray","-f","rawvideo","-"])
    frames=np.frombuffer(raw,np.uint8).reshape(4,102,-1)
    assert frames[0,20:38,80:130].all()
    assert frames[1,65:87,80:130].all()
    assert not frames[2:].any()


def test_native_720_source_is_measured_after_declared_decode_transform(tmp_path):
    import subprocess
    from scoreboard_mask_cache import resolve_masks_cached
    frame = Image.new('RGB', (1920, 1080), (90, 160, 115))
    frame.paste(Image.open(FIXTURES / 'final_d-370.png'), (76, 928))
    photo = tmp_path / 'frame.png'
    frame.save(photo)
    source = tmp_path / 'native720.mp4'
    subprocess.run(['ffmpeg', '-v', 'error', '-y', '-loop', '1', '-i', str(photo),
                    '-t', '0.2', '-vf', 'scale=1280:720', '-r', '25',
                    '-c:v', 'libx264', '-threads', '1', '-pix_fmt', 'yuv420p', str(source)], check=True)
    segment = SimpleNamespace(score_inset=(76,928,430,1030), source='qf',
                              start=0, end=.2, speed=1)
    result = resolve_masks_cached('itf-davis-finals', {'qf': source}, [segment],
                                 tmp_path / 'out', '25', 0, cache_root=tmp_path / 'cache',
                                 decode_transforms={'qf': {'size': [1920,1080],
                                                          'vf': 'scale=1920:1080'}})
    assert result.is_file()
    raw = subprocess.check_output(['ffmpeg', '-v', 'error', '-i', segment.score_inset_mask,
                                   '-pix_fmt', 'gray', '-f', 'rawvideo', '-'])
    frames = np.frombuffer(raw, np.uint8).reshape(5,102,-1)
    assert frames[:,20:38,80:130].all()
    assert frames[:,65:87,80:130].all()
