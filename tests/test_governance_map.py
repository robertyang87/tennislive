"""治理映射表元守卫（00 总纲 / 03 §3 / 07 §3 / 08 CI 映射表）。

职责：
1. `docs/system/08-CI映射表.md` 中所有非「待建」行点名的 `tests/*.py` 和
   `.github/workflows/*.yml`（含裸写的 `*.yml` 工作流名）必须真实存在于仓库。
2. 表中「规范条款」列引用的分册编号（`00`–`11`）必须对应 `docs/system/<NN>-*.md`。
3. `docs/system/exceptions.md` 中所有登记行的到期日必须为合法 `YYYY-MM-DD`，
   且不允许存在逾期超过 30 天的未处置豁免（03 §3.3 软闸升硬闸红线）。
4. 判据自证（03 §2 元规则 1）：喂假映射行和超期豁免行必须被抓到。
"""

from __future__ import annotations

import re
from datetime import date
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
SYSTEM_DIR = ROOT / "docs" / "system"
MAP_MD = SYSTEM_DIR / "08-CI映射表.md"
EXCEPTIONS_MD = SYSTEM_DIR / "exceptions.md"

_TEST_REF = re.compile(r"`?(tests/test_[A-Za-z0-9_]+\.py)`?")
_WF_REF = re.compile(r"`?(?:\.github/workflows/)?([a-z0-9][a-z0-9_-]*\.yml)`?")
_DOC_NUM = re.compile(r"(?<!\d)(0\d|1[01])\s*(?:§|第)")
_DATE_CELL = re.compile(r"^\d{4}-\d{2}-\d{2}$")


def parse_map_rows(text: str) -> list[dict[str, str]]:
    rows: list[dict[str, str]] = []
    for line in text.splitlines():
        s = line.strip()
        if not s.startswith("|"):
            continue
        cells = [c.strip() for c in s.strip("|").split("|")]
        if len(cells) < 5 or not cells[0].isdigit():
            continue
        rows.append({
            "id": cells[0],
            "clause": cells[1],
            "check": cells[2],
            "consequence": cells[3],
            "kind": cells[4],
        })
    return rows


def check_map_integrity(root: Path, map_text: str) -> list[str]:
    rows = parse_map_rows(map_text)
    if not rows:
        return ["08-CI映射表.md 未解析到任何表行——格式损坏"]
    system_dir = root / "docs" / "system"
    existing_nums = {
        m.group(1)
        for p in system_dir.glob("[0-9][0-9]-*.md")
        if (m := re.match(r"^(\d{2})-", p.name))
    }
    errors: list[str] = []
    for row in rows:
        for num in _DOC_NUM.findall(row["clause"]):
            if num not in existing_nums:
                errors.append(f"第 {row['id']} 行引用不存在的分册 {num}")
        if "待建" in row["kind"]:
            continue
        tests = _TEST_REF.findall(row["check"])
        wfs = _WF_REF.findall(row["check"])
        if not tests and not wfs:
            errors.append(f"第 {row['id']} 行（{row['kind']}）未指明具体 test 或 workflow 路径")
        for rel in tests:
            if not (root / rel).is_file():
                errors.append(f"第 {row['id']} 行指向不存在的测试：{rel}")
        for wf in wfs:
            if not (root / ".github" / "workflows" / wf).is_file():
                errors.append(f"第 {row['id']} 行指向不存在的 workflow：.github/workflows/{wf}")
    return errors


def check_exceptions_expiry(exceptions_text: str, *, today: date | None = None) -> list[str]:
    now = today or date.today()
    errors: list[str] = []
    for lineno, line in enumerate(exceptions_text.splitlines(), start=1):
        s = line.strip()
        if not s.startswith("| EX-"):
            continue
        cells = [c.strip() for c in s.strip("|").split("|")]
        if len(cells) < 8:
            errors.append(f"exceptions.md:{lineno} 列数不足 8 列：{cells[0]}")
            continue
        ex_id, expiry_raw = cells[0], cells[5]
        if not _DATE_CELL.match(expiry_raw):
            errors.append(f"exceptions.md:{lineno} {ex_id} 到期日格式非法：{expiry_raw!r}")
            continue
        expiry = date.fromisoformat(expiry_raw)
        overdue_days = (now - expiry).days
        if overdue_days > 30:
            errors.append(
                f"exceptions.md:{lineno} {ex_id} 已于 {expiry_raw} 到期且逾期 {overdue_days} 天（>30 天升硬闸，03 §3.3）"
            )
    return errors


def test_governance_map_checks_exist():
    text = MAP_MD.read_text(encoding="utf-8")
    rows = parse_map_rows(text)
    assert len(rows) >= 10, f"判据失效：只解析到 {len(rows)} 行映射"
    errors = check_map_integrity(ROOT, text)
    assert not errors, "08-CI映射表存在悬空映射：\n" + "\n".join(f"  - {e}" for e in errors)


def test_exceptions_dates_valid_and_not_hard_overdue():
    text = EXCEPTIONS_MD.read_text(encoding="utf-8")
    errors = check_exceptions_expiry(text)
    assert not errors, "exceptions.md 到期校验失败：\n" + "\n".join(f"  - {e}" for e in errors)


def test_governance_map_self_check():
    fake_map = (
        "| # | 规范条款 | 机器检查 | 后果 | 类型 |\n"
        "|---|---|---|---|---|\n"
        "| 1 | 测试条款（05 §1） | `tests/test_definitely_missing_xyz.py` | 红 | 复用 |\n"
        "| 2 | 规划项（05 §2） | `tests/test_planned_future.py` | 红 | 待建 |\n"
    )
    errs = check_map_integrity(ROOT, fake_map)
    assert any("test_definitely_missing_xyz.py" in e for e in errs)
    assert not any("test_planned_future.py" in e for e in errs)

    fake_ex = (
        "| id | 对象 | 条款 | 理由 | 登记日 | 到期日 | 批准人 | 处置 |\n"
        "|---|---|---|---|---|---|---|---|\n"
        "| EX-9999-001 | `tools/x.py` | 01 §1 | test | 2020-01-01 | 2020-03-01 | Robert | 修复 |\n"
    )
    ex_errs = check_exceptions_expiry(fake_ex, today=date(2026, 12, 22))
    assert any("EX-9999-001" in e for e in ex_errs)
