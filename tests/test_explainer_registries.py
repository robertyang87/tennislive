"""判据（P1 第三刀，R5 同理）：`specs/explainers/{openings,captions}.json`
是 `_OPENINGS`/`_CAPTIONS` 的唯一数据源，结构漂移必须当场红。

单文件设计没有 index 可对账（与 scripts/ 的多文件集不同），所以判据落在
两头：JSON 本身的结构（每条必备核心键、条目形状），以及与运行时模块状态
的对账（JSON 里每条 slug 在模块里逐值相等、tuple/list 类型保真；
`excluded_runtime_slugs` 是 episodes JSON 驱动的，不许在注册表里重复登记，
否则两处数据源会互相覆盖）。数据由 `tools/extract_explainer_registries.py`
生成，改数据走工具，不手编 JSON。
"""
import json
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1] / "specs" / "explainers"

#: 每条条目的必备核心键（渲染器无兜底地读它们，缺了就是坏数据）。
CORE_KEYS = {"openings.json": ("topic", "question", "narration"),
             "captions.json": ("hook", "tags")}


def _decode(value):
    """与 explainer._decode_registry_value 同义（$tuple 标记还原）。"""
    if isinstance(value, dict):
        if set(value) == {"$tuple"}:
            return tuple(_decode(v) for v in value["$tuple"])
        return {k: _decode(v) for k, v in value.items()}
    if isinstance(value, list):
        return [_decode(v) for v in value]
    return value


def _payload(filename):
    return json.loads((ROOT / filename).read_text(encoding="utf-8"))


def test_注册表结构完整():
    for filename, core in CORE_KEYS.items():
        payload = _payload(filename)
        entries = payload["entries"]
        assert entries, filename
        for slug, entry in entries.items():
            assert isinstance(entry, dict), (filename, slug)
            for key in core:
                assert key in entry, (filename, slug, key)
        for slug in payload["excluded_runtime_slugs"]:
            assert slug not in entries, (filename, slug)


def test_注册表与运行时模块逐值相等():
    from tennislive.video import explainer
    for filename, registry in (("openings.json", explainer._OPENINGS),
                               ("captions.json", explainer._CAPTIONS)):
        entries = _payload(filename)["entries"]
        for slug, entry in entries.items():
            assert slug in registry, (filename, slug)
            assert _decode(entry) == registry[slug], (filename, slug)
