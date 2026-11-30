#!/usr/bin/env python3
"""把 `tournament_story.STORIES` 从代码里提出来，落成 `specs/stories/<slug>.json`。

为什么（P1「数据出代码」第二刀，依据 docs/system/06-代码与仓库.md 红线）：

- `STORIES` 在 `render/tournament_story.py` 里占 4,724 行（L78–4801，
  文件的 85%）：一段是 `TournamentStory(...)` 直构（22 条），一段是
  `_trivia_story(...)` 工厂调用（54 条）。它和 explainer 的 `_SCRIPTS`
  一样是**内容**不是引擎——改一条故事要动 5,573 行的模块，而且
  选故事/冷却/回退那套引擎逻辑被埋在数据里难读难审。
- 落点与第一刀对齐：`specs/stories/`（与 `specs/explainers/scripts/`
  平级），每条一个 JSON + `index.json` 装载清单。

与第一刀的关键差别（实测，别套旧经验）：

- 第一段不是纯字面量：每条的 `image=` 都是路径拼接表达式
  （`ASSETS / "…"`、`ASSETS.parent / "…"`、`PLAYER_ASSETS / "…"`、
  `Path(__file__).resolve().parents[3] / "assets" / …` 四种形状）。
  本工具把它们逐条**归一成仓根相对路径**记进 JSON（出处形状记账在
  index 的 `image_forms`），加载器以仓根拼回 `Path`。出现第五种形状
  直接报错，先人工看。
- 第二段 `_trivia_story(...)` 的参数是 **100% 纯字面量**（含嵌套的
  `ChampionMoment(...)`），但工厂本身有文件系统副作用（按
  `assets/trivia/trivia-<slug>.jpg` 是否存在选图、读 credits.json）——
  所以 JSON 只存**工厂参数**，加载时仍调真工厂，选图行为与原版
  逐字一致；绝不能把运行时成品图路径冻进 JSON。
- 第一段同理只存构造参数（`image` 除外，如上归一），默认值不写：
  源里没写的 kwargs JSON 里也没有，加载时走 dataclass 默认值。

校验（不过不落盘）：提取后当场 import 原模块，按 JSON 重建全部条目
（第一段直构、第二段调原工厂），与运行时 `STORIES` 做规范形深等
（dataclasses.asdict + Path 转仓根相对 posix），逐条 `==` 才写文件。
⚠️ 重建比对依赖 assets 存在性与原模块 import 时一致——请在完整检出
（含 assets/）下运行本工具；部分检出下 trivia 选图会变，比对会红，
那是保护不是误报。

用法：
    python tools/extract_tournament_stories.py \
        --story src/tennislive/render/tournament_story.py \
        --src src --out specs/stories
"""

from __future__ import annotations

import argparse
import ast
import hashlib
import json
import sys
from pathlib import Path

#: TournamentStory 的元组字段（JSON 里存数组，加载时还原元组）。
STORY_TUPLE_FIELDS = ("aliases", "facts", "moments", "evidence_urls", "fact_roles")
#: _trivia_story 的元组参数。
TRIVIA_TUPLE_FIELDS = ("chips", "facts", "moments", "image_keys",
                       "evidence_urls", "fact_roles")

_BASE_PREFIXES = {
    "ASSETS": "assets/venues",
    "PLAYER_ASSETS": "assets/players",
}


def _path_join_to_rel(node: ast.expr, ctx: str) -> tuple[str, str]:
    """路径拼接表达式 → (仓根相对 posix 路径, 形状名)。只认审计过的形状。"""
    parts: list[str] = []
    cur = node
    while isinstance(cur, ast.BinOp) and isinstance(cur.op, ast.Div):
        if not (isinstance(cur.right, ast.Constant)
                and isinstance(cur.right.value, str)):
            raise SystemExit(f"{ctx}：路径拼接右项不是字符串常量，先人工看")
        parts.append(cur.right.value)
        cur = cur.left
    parts.reverse()
    if isinstance(cur, ast.Name) and cur.id in _BASE_PREFIXES:
        return "/".join([_BASE_PREFIXES[cur.id], *parts]), cur.id
    if (isinstance(cur, ast.Attribute) and cur.attr == "parent"
            and isinstance(cur.value, ast.Name) and cur.value.id == "ASSETS"):
        return "/".join(["assets", *parts]), "ASSETS.parent"
    if isinstance(cur, ast.Subscript):
        # Path(__file__).resolve().parents[3] / "assets" / …
        return "/".join(parts), "parents[3]"
    raise SystemExit(f"{ctx}：未审计的路径基：{ast.dump(cur)[:120]}，先人工看")


def _literal(node: ast.expr, ctx: str):
    """纯字面量 → JSON 值（元组转数组，ChampionMoment 转具名 dict）。"""
    if isinstance(node, ast.Constant):
        return node.value
    if isinstance(node, (ast.Tuple, ast.List)):
        return [_literal(e, ctx) for e in node.elts]
    if (isinstance(node, ast.Call) and isinstance(node.func, ast.Name)
            and node.func.id == "ChampionMoment" and not node.args):
        return {kw.arg: _literal(kw.value, ctx) for kw in node.keywords}
    raise SystemExit(f"{ctx}：非字面量 {type(node).__name__}："
                     f"{ast.dump(node)[:120]}，先人工看")


def locate_stories(source: str) -> tuple[list[dict], dict]:
    """AST 定位两段 STORIES 赋值并逐字段审计。返回 (条目列表, 审计 dict)。"""
    tree = ast.parse(source)
    entries: list[dict] = []
    audit: dict = {"segments": [], "image_forms": {}}
    seen = 0
    for stmt in tree.body:
        if not (isinstance(stmt, ast.Assign)
                and any(isinstance(t, ast.Name) and t.id == "STORIES"
                        for t in stmt.targets)):
            continue
        seen += 1
        if isinstance(stmt.value, ast.Tuple):
            factory, calls = "story", stmt.value.elts
        elif (isinstance(stmt.value, ast.BinOp)
                and isinstance(stmt.value.op, ast.Add)
                and isinstance(stmt.value.right, ast.Tuple)):
            factory, calls = "trivia", stmt.value.right.elts
        else:
            raise SystemExit("STORIES 赋值形状变了（不是元组/元组拼接），先人工看")
        audit["segments"].append(
            {"factory": factory, "lines": [stmt.lineno, stmt.end_lineno],
             "count": len(calls)})
        for call in calls:
            want = "TournamentStory" if factory == "story" else "_trivia_story"
            if not (isinstance(call, ast.Call)
                    and isinstance(call.func, ast.Name)
                    and call.func.id == want and not call.args):
                raise SystemExit(
                    f"L{call.lineno}：期望 {want}(...) 纯 kwargs 调用，先人工看")
            kwargs: dict = {}
            slug = "?"
            for kw in call.keywords:
                if kw.arg == "slug" and isinstance(kw.value, ast.Constant):
                    slug = str(kw.value.value)
                if factory == "story" and kw.arg == "image":
                    rel, form = _path_join_to_rel(
                        kw.value, f"{slug}.image")
                    kwargs["image"] = rel
                    audit["image_forms"].setdefault(form, []).append(slug)
                else:
                    kwargs[kw.arg] = _literal(kw.value, f"{slug}.{kw.arg}")
            entries.append({"slug": slug, "factory": factory,
                            "kwargs": kwargs})
    if seen != 2:
        raise SystemExit(f"STORIES 赋值应为 2 段，实测 {seen} 段，先人工看")
    slugs = [e["slug"] for e in entries]
    if len(set(slugs)) != len(slugs):
        raise SystemExit("slug 有重复，先人工看")
    return entries, audit


def _canonical(stories, root: Path) -> str:
    """规范形：dataclasses.asdict + Path 转仓根相对 posix，键排序后序列化。"""
    import dataclasses

    def norm(value):
        if isinstance(value, Path):
            return value.resolve().relative_to(root.resolve()).as_posix()
        if isinstance(value, dict):
            return {k: norm(v) for k, v in value.items()}
        if isinstance(value, (list, tuple)):
            return [norm(v) for v in value]
        return value

    rows = [norm(dataclasses.asdict(s)) for s in stories]
    return json.dumps(rows, ensure_ascii=False, sort_keys=True)


def _rebuild(entries: list[dict], module, root: Path):
    """按提取条目重建 STORIES（第一段直构、第二段调原工厂）。"""
    out = []
    for entry in entries:
        kwargs = dict(entry["kwargs"])
        fields = (STORY_TUPLE_FIELDS if entry["factory"] == "story"
                  else TRIVIA_TUPLE_FIELDS)
        for field in fields:
            if field in kwargs:
                kwargs[field] = tuple(kwargs[field])
        kwargs["moments"] = tuple(
            module.ChampionMoment(**m) for m in kwargs["moments"])
        if entry["factory"] == "story":
            kwargs["image"] = root / kwargs["image"]
            out.append(module.TournamentStory(**kwargs))
        else:
            out.append(module._trivia_story(**kwargs))
    return tuple(out)


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("--story", required=True, type=Path,
                    help="tournament_story.py 路径")
    ap.add_argument("--src", required=True, type=Path,
                    help="包根（tennislive 的父目录，进 sys.path 用）")
    ap.add_argument("--out", required=True, type=Path,
                    help="输出目录（每 slug 一个 json + index.json）")
    args = ap.parse_args()

    source = args.story.read_text(encoding="utf-8")
    entries, audit = locate_stories(source)

    sys.path.insert(0, str(args.src.resolve()))
    from tennislive.render import tournament_story as T

    root = args.story.resolve().parents[3]
    rebuilt = _rebuild(entries, T, root)
    if _canonical(rebuilt, root) != _canonical(T.STORIES, root):
        raise SystemExit(
            "重建与运行时 STORIES 深等失败——不落盘。"
            "先查 assets 存在性是否与完整检出一致（trivia 选图依赖它）")
    print(f"深等通过：{len(entries)} 条逐条 == 运行时 STORIES")

    args.out.mkdir(parents=True, exist_ok=True)
    index = {"schema": 1,
             "source": {"file": str(args.story),
                        "segments": audit["segments"]},
             "image_forms": audit["image_forms"],
             "stories": []}
    for entry in entries:
        payload = {"slug": entry["slug"], "factory": entry["factory"],
                   "kwargs": entry["kwargs"]}
        text = json.dumps(payload, ensure_ascii=False, indent=1) + "\n"
        path = args.out / f"{entry['slug']}.json"
        path.write_text(text, encoding="utf-8")
        index["stories"].append({
            "slug": entry["slug"], "file": path.name,
            "factory": entry["factory"],
            "bytes": len(text.encode("utf-8")),
            "sha256": hashlib.sha256(text.encode("utf-8")).hexdigest()})
    (args.out / "index.json").write_text(
        json.dumps(index, ensure_ascii=False, indent=1) + "\n",
        encoding="utf-8")
    counts: dict[str, int] = {}
    for e in entries:
        counts[e["factory"]] = counts.get(e["factory"], 0) + 1
    print(f"导出 {len(entries)} 条（{counts}）→ {args.out}")
    print(f"image 形状记账："
          f"{ {k: len(v) for k, v in audit['image_forms'].items()} }")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
