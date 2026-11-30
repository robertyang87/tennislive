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
