"""specs/ 纯文本与单文件体积闸（05 §1 / 04 §2 / 08 #5）。

要求：
1. `specs/` 下只允许纯文本文件（`.json` / `.txt` / `.md`），严禁混入图片/音视频/压缩包等二进制字节。
2. 所有 `specs/**/*.json` 必须为合法 UTF-8 JSON。
3. 单文件不超过 100 KiB（存量超线底册仅允许缩减，不允许新增）。
"""

from __future__ import annotations

import json
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
SPECS_DIR = ROOT / "specs"
ALLOWED_SUFFIXES = frozenset({".json", ".txt", ".md"})
MAX_SPEC_BYTES = 100 * 1024  # 100 KiB

# 2026-12-22 基线唯一存量超线文件（104.3 KiB）；只许减不许增。
_OVERSIZED_STOCK = frozenset({
    "specs/reels/rebirth-2026.json",
})


def test_specs_contains_only_text_files():
    files = [p for p in sorted(SPECS_DIR.rglob("*")) if p.is_file()]
    assert len(files) >= 50, f"判据失效：specs/ 下仅扫到 {len(files)} 个文件"
    bad = [
        p.relative_to(ROOT).as_posix()
        for p in files
        if p.suffix.lower() not in ALLOWED_SUFFIXES
    ]
    assert not bad, f"specs/ 下混入非纯文本文件（08 #5）：{bad}"


def test_specs_json_files_are_valid_utf8_json():
    json_files = sorted(SPECS_DIR.rglob("*.json"))
    assert len(json_files) >= 50, f"判据失效：specs/ 下仅扫到 {len(json_files)} 个 JSON"
    bad: list[str] = []
    for path in json_files:
        try:
            json.loads(path.read_text(encoding="utf-8"))
        except (OSError, UnicodeDecodeError, json.JSONDecodeError) as exc:
            bad.append(f"{path.relative_to(ROOT).as_posix()}: {exc}")
    assert not bad, "specs/ 下存在损坏 JSON：\n" + "\n".join(bad[:20])


def test_specs_single_file_size_limit():
    oversized = [
        (p.relative_to(ROOT).as_posix(), p.stat().st_size)
        for p in sorted(SPECS_DIR.rglob("*"))
        if p.is_file()
        and p.stat().st_size > MAX_SPEC_BYTES
        and p.relative_to(ROOT).as_posix() not in _OVERSIZED_STOCK
    ]
    assert not oversized, (
        "specs/ 下新增文件超过 100 KiB（08 #5）：\n"
        + "\n".join(f"  {rel}: {sz / 1024:.1f} KiB" for rel, sz in oversized)
    )
