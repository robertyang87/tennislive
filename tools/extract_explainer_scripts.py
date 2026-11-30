#!/usr/bin/env python3
"""把 `explainer._SCRIPTS` 从代码里提出来，落成 `specs/explainers/scripts/<slug>.json`。

为什么（P1「数据出代码」试点，依据 docs/system/06-代码与仓库.md 红线）：

- `_SCRIPTS` 在 `explainer.py` 里占 6,317 行（L3600–9916，文件的 43%），
  它是**内容**不是引擎：改一条稿子要动 14,593 行的渲染器文件，
  220 个文本断言测试还盯着这个文件的源码，拆分顺序被它锁死。
- 仓里已有先例：`_DEFAULT_EPISODE` 就是从 `video/episodes/*.json` 读一条
  集子再拼成同样的 beat 元组。本工具把同一件事推广到全部存量稿。

⚠️ **`_SCRIPTS` 不是纯字面量，不能 `ast.literal_eval` 了事**（实测）：
6,317 行里有 100 个名字引用（76 个模块级示意图常量，如 `_FILS_LIST_DIAGRAM`，
外加兄弟模块的示意图生成函数）和 24 处函数调用（`who_may_pay()`、
`weeks_at_no1_chart()` 等，来自 `rulebook_cards` / `no1_charts` /
`masters_grid` 等）。所以本工具分工：

- **AST 只做定位与审计**：找到赋值、量出行号跨度、逐 beat 逐字段记
  「出处」（literal / const:<名> / call:<函数>），出处写进每条 JSON 的
  `diagram_sources`，将来想恢复符号引用时有账可查；
- **值以运行时为准**：import 目标模块读 `module._SCRIPTS`（引用已全部
  解析成字符串），这也是等价验证要比的那一份「原值」。

只导出**字面量块里有的 slug**。运行时多出来的（`_DEFAULT_SLUG` 那条，
模块在 L11554 自己从 episodes JSON 拼的）本来就是数据驱动的，不重复
导出，工具会在报告里点名。

导出的 beat 形状与 `episodes/*.json` 先例一致（具名键），字段顺序即
`ExplainerSegment` 的位置参数顺序：kind / label / title / narration /
image / credit / points / diagram / question。原元组有几项就写几项
（7–9 项），回读时按原长度还原，不补默认值——深等验证比的是原值本身。

用法：
    python tools/extract_explainer_scripts.py \
        --explainer src/tennislive/video/explainer.py \
        --src src --out specs/explainers/scripts
"""

from __future__ import annotations

import argparse
import ast
import hashlib
import json
import sys
from pathlib import Path

#: ExplainerSegment 的位置字段顺序（explainer.py L135 起的 dataclass）。
#: ⚠️ 只许往后加，不许插中间——`_SCRIPTS` 的 beat 是按位置解包的。
FIELDS = ("kind", "label", "title", "narration", "image", "credit",
          "points", "diagram", "question")


def locate_scripts(source: str) -> tuple[ast.Dict, dict]:
    """AST 定位 `_SCRIPTS` 赋值并审计组成。返回 (Dict 节点, 审计 dict)。"""
    tree = ast.parse(source)
    node = None
    for stmt in tree.body:
        if (isinstance(stmt, ast.AnnAssign)
                and isinstance(stmt.target, ast.Name)
                and stmt.target.id == "_SCRIPTS"):
            node = stmt.value
            break
    if not isinstance(node, ast.Dict):
        raise SystemExit("_SCRIPTS 不是顶层 Dict 赋值，结构变了，先人工看")

    def provenance(expr: ast.expr) -> str:
        if isinstance(expr, ast.Constant):
            return "literal"
        if isinstance(expr, ast.Name):
            return f"const:{expr.id}"
        if isinstance(expr, ast.Call) and isinstance(expr.func, ast.Name):
            return f"call:{expr.func.id}()"
        if isinstance(expr, ast.Tuple):
            return "tuple"
        return f"other:{type(expr).__name__}"

    audit = {"lines": [node.lineno, node.end_lineno],
             "span": node.end_lineno - node.lineno + 1,
             "slugs": [], "non_literal": []}
    for key_node, beats_node in zip(node.keys, node.values):
        slug = key_node.value  # type: ignore[attr-defined]
        audit["slugs"].append(slug)
        for i, beat in enumerate(beats_node.elts):  # type: ignore[attr-defined]
            for j, field_expr in enumerate(beat.elts):
                kind = provenance(field_expr)
                if kind not in ("literal", "tuple"):
                    audit["non_literal"].append(
                        {"slug": slug, "beat": i,
                         "field": FIELDS[j] if j < len(FIELDS) else str(j),
                         "source": kind})
    return node, audit


def beat_to_json(beat: tuple) -> dict:
    """位置元组 → 具名 dict（points 元组转 list，其余须为 str）。"""
    out = {}
    for j, value in enumerate(beat):
        name = FIELDS[j]
        if name == "points":
            out[name] = list(value)
        elif value is None:
            # 实测 8 屏的 diagram 字面写的是 None（不是 ""），原样记 null，
            # 回读还原成 None——深等比的是原值，不许顺手「规范化」。
            out[name] = None
        elif isinstance(value, str):
            out[name] = value
        else:
            raise SystemExit(f"字段 {name} 不是 str/None：{type(value)}")
    return out


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("--explainer", required=True, type=Path,
                    help="explainer.py 路径")
    ap.add_argument("--src", required=True, type=Path,
                    help="包根（tennislive 的父目录，进 sys.path 用）")
    ap.add_argument("--out", required=True, type=Path,
                    help="输出目录（每 slug 一个 json + index.json）")
    args = ap.parse_args()

    source = args.explainer.read_text(encoding="utf-8")
    _node, audit = locate_scripts(source)

    sys.path.insert(0, str(args.src.resolve()))
    from tennislive.video import explainer as E

    runtime: dict = E._SCRIPTS
    literal_slugs = audit["slugs"]
    missing = [s for s in literal_slugs if s not in runtime]
    if missing:
        raise SystemExit(f"字面量里有、运行时没有：{missing}")
    excluded = sorted(set(runtime) - set(literal_slugs))

    args.out.mkdir(parents=True, exist_ok=True)
    # 每条稿子里非字面量的 diagram 出处，按 beat 下标记账。
    prov_by_slug: dict[str, dict[int, str]] = {}
    for item in audit["non_literal"]:
        prov_by_slug.setdefault(item["slug"], {})[item["beat"]] = item["source"]

    index = {"schema": 1,
             "source": {"file": str(args.explainer),
                        "lines": audit["lines"], "span": audit["span"]},
             "fields": list(FIELDS),
             "excluded_runtime_slugs": excluded,
             "slugs": []}
    total_beats = 0
    for slug in literal_slugs:
        beats = runtime[slug]
        payload = {"slug": slug,
                   "beats": [beat_to_json(b) for b in beats]}
        if slug in prov_by_slug:
            payload["diagram_sources"] = {
                str(i): s for i, s in sorted(prov_by_slug[slug].items())}
        text = json.dumps(payload, ensure_ascii=False, indent=1) + "\n"
        path = args.out / f"{slug}.json"
        path.write_text(text, encoding="utf-8")
        total_beats += len(beats)
        index["slugs"].append({
            "slug": slug, "file": path.name, "beats": len(beats),
            "bytes": len(text.encode("utf-8")),
            "sha256": hashlib.sha256(text.encode("utf-8")).hexdigest()})
    (args.out / "index.json").write_text(
        json.dumps(index, ensure_ascii=False, indent=1) + "\n",
        encoding="utf-8")
    print(f"导出 {len(literal_slugs)} 条稿 / {total_beats} 屏 → {args.out}")
    print(f"非字面量字段 {len(audit['non_literal'])} 处"
          f"（出处已记进各条 JSON 的 diagram_sources）")
    print(f"运行时独有、未导出：{excluded}（本就是数据驱动的那条）")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
