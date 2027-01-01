"""Check single-elimination topology without network access."""
import importlib.util
import json
from pathlib import Path

import pytest


ROOT = Path(__file__).resolve().parents[1] / "skills" / "tennis-draw-preview"
module = importlib.util.spec_from_file_location("plan_draw", ROOT / "scripts" / "plan_draw.py")
planner = importlib.util.module_from_spec(module)
module.loader.exec_module(planner)


@pytest.fixture()
def draw():
    return json.loads((ROOT / "references" / "brisbane-2027.json").read_text(encoding="utf-8"))


def test_pair_by_slot_and_not_seed(draw):
    draw["players"].reverse()
    plan = planner.plan(draw)
    assert [p["side"] for p in plan["board"]] == ["left"] * 4 + ["right"] * 4
    assert plan["focus_quarter"] == 2
    assert plan["board"][3]["focus"]
    assert plan["predictions"]["final"][0]["winner"] == "安德烈耶娃"


@pytest.mark.parametrize("size", [16, 32, 64, 128])
def test_unseeded_and_focus_eliminated_early(draw, size):
    draw.update(draw_size=size, focus_slot=2, champion=1,
                players=[dict(slot=i * (size // 8) + 1, name=str(i)) for i in range(8)],
                quarter_winners=[i * (size // 4) + 1 for i in range(4)],
                semi_winners=[1, 1 + size // 2])
    assert not planner.plan(draw)["focus_in_quarters"]


@pytest.mark.parametrize(("key", "bad"), [
    ("quarter_winners", [1, 17, 49, 64]), ("semi_winners", [48, 64]),
    ("champion", 17), ("draw_size", 48), ("focus_slot", 0),
])
def test_invalid_advancement(draw, key, bad):
    with pytest.raises(ValueError):
        planner.plan({**draw, key: bad})


def test_meet_before_qf(draw):
    draw["players"][-1]["slot"] = 50
    with pytest.raises(ValueError, match="提前相遇"):
        planner.plan(draw)
