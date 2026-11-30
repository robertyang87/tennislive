#!/usr/bin/env python3
"""把 `explainer._OPENINGS` / `_CAPTIONS` 从代码里提出来，落成
`specs/explainers/openings.json` 与 `specs/explainers/captions.json`。

为什么（P1「数据出代码」第三刀，依据 docs/system/06-代码与仓库.md 红线，
配方与第一刀 `extract_explainer_scripts.py` 同）：

- `_OPENINGS`（1,014 行）与 `_CAPTIONS`（473 行）是**内容**不是引擎：
  每条片子的开场问句/旁白与小红书钩子/标签，改一条要动渲染器文件。
- 两张表都是 dict-of-dict，没有 `_SCRIPTS` 那种位置元组问题，但也不是
  纯字面量（实测，AST 审计为准）：
  - `_CAPTIONS` 是纯字面量（52 条），只有 `tags` 有 tuple/list 混用
    （51 条 tuple、1 条 list——`ranking-math`）；
  - `_OPENINGS`（53 条）有 7 处非字面量，全在 `diagram` 字段：5 个模块级
    示意图常量引用（`_APLUS_DRAW_DIAGRAM` 等，定义留在代码区不迁，R3）、
    1 处生成函数调用 `word_in_the_book()`、1 条内联字符串；另有 `tags`
    （tuple 11 / list 3）与 `fixture.players`（tuple）要逐值保真。
- 所以分工与第一刀同：**AST 只做定位与审计**（行号跨度、非字面量出处
  记进 JSON 的 `diagram_sources`），**值以运行时为准**（import 目标模块
  读解析后的成品字符串）。

tuple 编码：JSON 没有 tuple，而两张表里 tuple 与 list **混用且语义有别**
（回读必须逐值还原成原类型，深等比的是原值）。编码定为：tuple →
`{"$tuple": [...]}`，list → 普通数组，dict/标量原样。加载器递归解码，
本工具落盘前先自检 `decode(encode(v)) == v` 逐条成立才写文件。

只导出**字面量块里有的 slug**。运行时多出来的 3 条
（`medvedev-beijing-default-2026` 与两条 djokovic-basel，模块尾部从
`video/episodes/*.json` 拼装后 setitem 进两张表）本就是数据驱动的，
不重复导出，工具会在报告与 JSON 的 `excluded_runtime_slugs` 里点名。

用法：
    python tools/extract_explainer_registries.py \
        --explainer src/tennislive/video/explainer.py \
        --src src --out specs/explainers
"""

from __future__ import annotations

import argparse
import ast
import hashlib
import json
import sys
from pathlib import Path

#: 两张注册表 → 输出文件名。加载器按同名文件读（explainer._load_registry）。
REGISTRIES = {"_OPENINGS": "openings.json", "_CAPTIONS": "captions.json"}

TUPLE_MARK = "$tuple"


def locate_registries(source: str) -> dict[str, tuple[ast.Dict, dict]]:
    """AST 定位两张表的顶层 Dict 赋值并审计组成。"""
    tree = ast.parse(source)
    found: dict[str, ast.Dict] = {}
    for stmt in tree.body:
        if (isinstance(stmt, ast.AnnAssign)
                and isinstance(stmt.target, ast.Name)
                and stmt.target.id in REGISTRIES
                and isinstance(stmt.value, ast.Dict)):
            found[stmt.target.id] = stmt.value
    missing = set(REGISTRIES) - set(found)
    if missing:
        raise SystemExit(f"顶层 Dict 赋值没找到：{sorted(missing)}，结构变了，先人工看")

    def audit(node: ast.Dict) -> dict:
        out = {"lines": [node.lineno, node.end_lineno],
               "span": node.end_lineno - node.lineno + 1,
               "slugs": [], "non_literal": [], "tuple_paths": []}

        def walk(expr: ast.expr, slug: str, path: str) -> None:
            if isinstance(expr, ast.Constant):
                return
            if isinstance(expr, ast.Name):
                out["non_literal"].append(
                    {"slug": slug, "path": path, "source": f"const:{expr.id}"})
                return
            if isinstance(expr, ast.Call) and isinstance(expr.func, ast.Name):
                out["non_literal"].append(
                    {"slug": slug, "path": path,
                     "source": f"call:{expr.func.id}()"})
                return
            if isinstance(expr, ast.Tuple):
                out["tuple_paths"].append({"slug": slug, "path": path})
                for i, elt in enumerate(expr.elts):
                    walk(elt, slug, f"{path}[{i}]")
                return
            if isinstance(expr, ast.List):
                for i, elt in enumerate(expr.elts):
                    walk(elt, slug, f"{path}[{i}]")
                return
            if isinstance(expr, ast.Dict):
                for k, v in zip(expr.keys, expr.values):
                    walk(v, slug, f"{path}.{k.value}" if path else str(k.value))  # type: ignore[attr-defined]
                return
            out["non_literal"].append(
                {"slug": slug, "path": path,
                 "source": f"other:{type(expr).__name__}"})

        for key_node, entry in zip(node.keys, node.values):
            slug = key_node.value  # type: ignore[attr-defined]
            out["slugs"].append(slug)
            walk(entry, slug, "")
        return out

    return {name: (node, audit(node)) for name, node in found.items()}


def encode(value):
    """运行时值 → JSON 值：tuple 逐值标记，其余原样。"""
    if isinstance(value, dict):
        return {k: encode(v) for k, v in value.items()}
    if isinstance(value, tuple):
        return {TUPLE_MARK: [encode(v) for v in value]}
    if isinstance(value, list):
        return [encode(v) for v in value]
    if value is None or isinstance(value, (str, int, float, bool)):
        return value
    raise SystemExit(f"不可编码的叶子类型：{type(value)}")


def decode(value):
    """encode 的逆运算（与 explainer 里的 `_decode_registry_value` 同义）。"""
    if isinstance(value, dict):
        if set(value) == {TUPLE_MARK}:
            return tuple(decode(v) for v in value[TUPLE_MARK])
        return {k: decode(v) for k, v in value.items()}
    if isinstance(value, list):
        return [decode(v) for v in value]
    return value


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("--explainer", required=True, type=Path,
                    help="explainer.py 路径")
    ap.add_argument("--src", required=True, type=Path,
                    help="包根（tennislive 的父目录，进 sys.path 用）")
    ap.add_argument("--out", required=True, type=Path,
                    help="输出目录（openings.json / captions.json 落这里）")
    args = ap.parse_args()

    source = args.explainer.read_text(encoding="utf-8")
    located = locate_registries(source)

    sys.path.insert(0, str(args.src.resolve()))
    from tennislive.video import explainer as E

    args.out.mkdir(parents=True, exist_ok=True)
    for name, filename in REGISTRIES.items():
        _node, audit = located[name]
        runtime: dict = getattr(E, name)
        literal_slugs = audit["slugs"]
        missing = [s for s in literal_slugs if s not in runtime]
        if missing:
            raise SystemExit(f"{name} 字面量里有、运行时没有：{missing}")
        excluded = sorted(set(runtime) - set(literal_slugs))

        entries = {}
        for slug in literal_slugs:
            encoded = encode(runtime[slug])
            if decode(encoded) != runtime[slug]:
                raise SystemExit(f"{name}[{slug}] 编码回读不深等，停手")
            entries[slug] = encoded
        diagram_sources = {
            item["slug"]: item["source"] for item in audit["non_literal"]
            if item["path"].endswith("diagram")}
        payload = {"schema": 1,
                   "registry": name,
                   "source": {"file": str(args.explainer),
                              "lines": audit["lines"], "span": audit["span"]},
                   "tuple_encoding": f"tuple → {{\"$tuple\": [...]}}，list → 数组",
                   "excluded_runtime_slugs": excluded,
                   "diagram_sources": diagram_sources,
                   "entries": entries}
        text = json.dumps(payload, ensure_ascii=False, indent=1) + "\n"
        path = args.out / filename
        path.write_text(text, encoding="utf-8")
        print(f"{name}：导出 {len(literal_slugs)} 条 → {path}"
              f"（{len(text.encode('utf-8'))} B，"
              f"sha256 {hashlib.sha256(text.encode('utf-8')).hexdigest()[:16]}）")
        print(f"  非字面量 {len(audit['non_literal'])} 处"
              f"（diagram 出处 {len(diagram_sources)} 条已记账），"
              f"tuple 路径 {len(audit['tuple_paths'])} 处逐值标记")
        print(f"  运行时独有、未导出：{excluded}（本就是 episodes JSON 驱动的）")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
