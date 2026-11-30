"""判据（P1 第二刀 R5）：`specs/stories/` 目录文件集必须与 index.json 登记集一致。

新加一条故事 JSON 忘了更新 index（或反之）= 静默不可见/静默残留，这条
测试让它当场红。index 由 `tools/extract_tournament_stories.py` 生成，
改数据走工具重提或同步改 index，不手编一半。
"""
import json
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1] / "specs" / "stories"


def test_目录文件集与index登记集一致():
    index = json.loads((ROOT / "index.json").read_text(encoding="utf-8"))
    registered = {entry["file"] for entry in index["stories"]} | {"index.json"}
    on_disk = {p.name for p in ROOT.glob("*.json")}
    assert on_disk == registered, (
        f"未登记: {sorted(on_disk - registered)}; 缺文件: {sorted(registered - on_disk)}")


def test_index里每条sha与bytes对得上():
    import hashlib
    index = json.loads((ROOT / "index.json").read_text(encoding="utf-8"))
    for entry in index["stories"]:
        raw = (ROOT / entry["file"]).read_bytes()
        assert len(raw) == entry["bytes"], entry["file"]
        assert hashlib.sha256(raw).hexdigest() == entry["sha256"], entry["file"]
