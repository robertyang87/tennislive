"""仓库卫生止血闸（治理 P0）——08 CI 映射表第 1 / 2 / 6 行的新增部分。

来路：2026-11-30 全仓深度 Review（docs/system/00–08）。这个仓的胖法是
「每做一集加一层、从来没有退场」：data/ 149 MB 入仓、一次性 workflow 19 条
与单集脚本约 17 件躺在主干、出画面文件只有 19/352 真接了 design_tokens。
P0 不治存量（那是 P1/P2 的拆分与迁移），只**止血**——从今天起不许再往大里长：

1. **体积闸（08 #1，扩 `test_git_staged_size` 的口径）**：原判据只看暂存区，
   绕过暂存的字节照样进仓。这里改成**工作区全量扫描**：单文件 ≤1 MiB，
   白名单只认 `docs/system/exceptions.md` 的「体积白名单」一节（03 §3 总登记），
   登记文件不存在时白名单为空表——不许靠「表不在」放行。
   ⚠️ 这一条对存量**立即生效**，所以首跑必红：红的清单就是 P2 资源迁移的
   输入清单，不是误报。`output/` 不扫：它是发布层交付归档（L1），不是仓内
   内容，口径与 ci.yml 的 sparse-checkout 一致。
2. **sunset 登记闸（08 #6，04 §6）**：一次性 workflow/脚本靠名字模式识别
   （import/land/noskova 家族 + import-*-source(s)/anims、build-*-anims、
   voice-review-* 同族件 + 带单集 token 的 build/package/prepare 等）。
   存量候选必须**全部**在 `docs/system/sunset-registry.md` 里有登记行
   （存量首批登记已随本闸一并提交）；**新增**候选（不在存量底册里的）
   还必须在文件头带 `sunset: YYYY-MM-DD` 一行（04 §6.1 的就地标记），
   缺任一处即红。「先只对新增生效」指的只是文件头这一半，登记表这一半
   对存量同样生效——否则登记表永远补不齐（03 §3.3）。
3. **出画面新文件闸（08 #2 的增量）**：`src/tennislive/render/` 与
   `src/tennislive/video/` 下**新增**的 .py（不在存量底册里的）必须带
   `design-tokens: enforced` 标记（与 `test_design_tokens.py` 同一正则），
   或同文件带 `token-exempt:` 豁免行、或在 exceptions.md 总登记里有行。
   存量 58 个文件的接 token 进度由 `test_design_tokens.py` 的
   `_ENFORCED_FLOOR` 管，本闸只守增量——新文件不许再裸奔进场。

底册（`_SUNSET_STOCK` / `_VISUAL_STOCK`）是 2026-11-30 基线实测名单，
性质与 `test_design_tokens._ENFORCED_FLOOR` 相同：是快照，不是豁免——
底册里的文件该退场的退场（sunset 表）、该接 token 的接 token（WP 清单），
底册只决定「哪一半判据对它生效」。底册只许随退场/拆分**删行**，
新增文件想进底册 = 绕闸，review 拦下。

自证（03 §2 元规则 1：不能失败的闸不是闸）：每个判定函数都有一条
「喂假数据必须抓到」的自检测试，报告里必须带现象计数（候选数、扫描数）。
另可直接运行看当前状态报告：`python3 tests/test_repo_hygiene.py --report`
"""

from __future__ import annotations

import re
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
EXCEPTIONS_MD = ROOT / "docs" / "system" / "exceptions.md"
SUNSET_MD = ROOT / "docs" / "system" / "sunset-registry.md"

MAX_BYTES = 1024 * 1024  # 1 MiB，08 #1 的「1 MB」按 MiB 执行（见总报告口径注）
_SKIP_DIRS = {".git", "__pycache__", ".pytest_cache", ".venv", "node_modules", "output"}
_PATH_IN_TEXT = re.compile(r"((?:\.github/workflows|tools|src|data|specs|assets)/[^\s`|]+)")


# ── 登记表解析 ────────────────────────────────────────────────────────────
def _paths_in(text: str) -> set[str]:
    """登记表里出现的仓内路径（反引号或裸写都认）。"""
    return {m.group(1).rstrip(".,;") for m in _PATH_IN_TEXT.finditer(text)}


def size_whitelist(exceptions_text: str | None) -> set[str]:
    """体积白名单：只认 exceptions.md 里「体积白名单」一节的路径。

    文件不存在（`None`）或没有这一节 → 空表。总登记表里视觉等其他条款的
    豁免行**不**自动兼作体积豁免——一体积一登记（03 §3.2）。
    """
    if not exceptions_text:
        return set()
    m = re.search(r"^#{1,4}[^\n]*体积白名单[^\n]*$", exceptions_text, re.M)
    if m:
        rest = exceptions_text[m.end():]
        nxt = re.search(r"^#{1,3}\s", rest, re.M)
        section = rest[: nxt.start()] if nxt else rest
        return _paths_in(section)
    # 没有专节时退一步：总登记表里条款列写明体积/08 #1 的行
    out = set()
    for line in exceptions_text.splitlines():
        if line.lstrip().startswith("|") and ("体积" in line or "08 #1" in line or "1 MiB" in line):
            out |= _paths_in(line)
    return out


def registered_paths(registry_text: str | None) -> set[str]:
    """sunset 登记表里登记过的对象路径；表不存在 → 空集（全部算未登记）。"""
    if not registry_text:
        return set()
    return _paths_in(registry_text)


def _read(path: Path) -> str | None:
    return path.read_text(encoding="utf-8", errors="replace") if path.is_file() else None


# ── 1. 体积闸 ─────────────────────────────────────────────────────────────
def oversized_files(root: Path, whitelist: set[str]) -> list[tuple[str, int]]:
    """工作区里超过 1 MiB、又不在白名单上的文件（相对路径, 字节数）。"""
    bad: list[tuple[str, int]] = []
    for p in sorted(root.rglob("*")):
        if not p.is_file() or _SKIP_DIRS & set(p.relative_to(root).parts):
            continue
        rel = p.relative_to(root).as_posix()
        size = p.stat().st_size
        if size > MAX_BYTES and rel not in whitelist:
            bad.append((rel, size))
    return bad


def test_工作区单文件不许超过1MiB():
    whitelist = size_whitelist(_read(EXCEPTIONS_MD))
    bad = oversized_files(ROOT, whitelist)
    assert not bad, (
        f"工作区有 {len(bad)} 个文件超过 1 MiB 且不在体积白名单上（08 #1）：\n"
        + "\n".join(f"  {rel}  {size / 1048576:.2f} MiB" for rel, size in bad)
        + "\n修法：字节迁出到温/冷层（05 资源管理），仓内只留 manifest；"
          "确属必须留仓的，按 03 §3 在 exceptions.md「体积白名单」登记（带到期日）。")


def test_体积白名单解析_认得出登记的路径():
    """判据自证：专节里的路径要认得出、其他条款的行不许混进来、
    表不存在时必须是空表（不许默认放行）。"""
    sample = (
        "# 豁免总登记\n\n| id | 对象 | 条款 |\n|---|---|---|\n"
        "| EX-1 | `src/tennislive/video/x.py` TOPIC 值 | 01 §1.1 |\n\n"
        "## 体积白名单（08 #1）\n\n| 对象 | 条款 | 到期日 |\n|---|---|---|\n"
        "| `assets/fonts/big.ttf` | 08 #1 | 2027-02-28 |\n")
    assert size_whitelist(sample) == {"assets/fonts/big.ttf"}
    assert size_whitelist(None) == set()
    assert size_whitelist("# 只有标题\n") == set()


# ── 2. sunset 登记闸 ──────────────────────────────────────────────────────
_WF_ONE_OFF = re.compile(
    r"^(import-approved-|import-.+-release|import-hangzhou-|land-.+-approved"
    r"|noskova-|source-.+-review|publish-.+-approved"
    r"|import-.+-sources?|import-.+-anims|build-.+-anims|voice-review-)"
    r"|\-visual-diagnostic")
_TOOL_ONE_OFF = re.compile(
    r"^(import_approved_|import_.+_release$|import_hangzhou_|publish_.+_approved$)")
_TOOL_EPISODE_TOKENS = ("nishikori", "zheng", "shelton", "chengdu", "vacherot",
                        "noskova", "medvedev24", "icons")
_TOOL_EPISODE_PREFIX = re.compile(r"^(build_|package_|prepare_|make_|refresh_|check_|review_|audit_)")
_SUNSET_HEAD = re.compile(r"^\s*#?\s*sunset:\s*(\d{4}-\d{2}-\d{2}|推送后\s*\d+\s*天)")


def is_one_off(rel: str) -> bool:
    """名字模式判一次性件：与 02 分册 §6.1 的 19 条口径同源，模式宁窄勿宽，
    漏网的靠 04 §5 命名审查在 PR 里拦；模式新形态出现时先扩这里再建文件。"""
    p = Path(rel)
    if p.parent.as_posix() == ".github/workflows" and p.suffix == ".yml":
        return bool(_WF_ONE_OFF.search(p.name))
    if p.parent.as_posix() == "tools" and p.suffix == ".py":
        if _TOOL_ONE_OFF.match(p.stem):
            return True
        return bool(_TOOL_EPISODE_PREFIX.match(p.stem)
                    and any(t in p.stem for t in _TOOL_EPISODE_TOKENS))
    return False


def sunset_candidates(root: Path) -> list[str]:
    out = []
    for base in (root / ".github" / "workflows", root / "tools"):
        if not base.is_dir():
            continue
        for p in sorted(base.iterdir()):
            if p.is_file():
                rel = p.relative_to(root).as_posix()
                if is_one_off(rel):
                    out.append(rel)
    return out


def has_sunset_header(text: str) -> bool:
    """04 §6.1 的就地标记：文件头 60 行内有一行 `sunset: YYYY-MM-DD`。"""
    return any(_SUNSET_HEAD.match(ln) for ln in text.splitlines()[:60])


#: 存量底册：2026-11-30 基线实测的一次性候选全集（49 件）。
#: 这些文件只受「登记表」一半管辖；文件头标记只管底册之外的新增件。
#: P3 批 0（2026-11-30）扩模式增补：import-*-source(s)/anims、build-*-anims、
#: voice-review-* 四族在基线时已存在、只是不在原模式内的存量 workflow 23 件，
#: 与首批同口径入册（只受登记表一半管辖），底册共 72 件。
_SUNSET_STOCK = frozenset({
    ".github/workflows/import-approved-china.yml",
    ".github/workflows/import-approved-laver.yml",
    ".github/workflows/import-approved-rna10.yml",
    ".github/workflows/import-approved-speech.yml",
    ".github/workflows/import-approved-zheng-andreeva-beijing.yml",
    ".github/workflows/import-approved-zheng-mertens-beijing.yml",
    ".github/workflows/import-approved-zhou-musetti.yml",
    ".github/workflows/import-djokovic34-release.yml",
    ".github/workflows/import-hangzhou-masters.yml",
    ".github/workflows/import-nishikori-release.yml",
    ".github/workflows/land-bu-approved.yml",
    ".github/workflows/land-djokovic-approved.yml",
    ".github/workflows/land-khachanov-approved.yml",
    ".github/workflows/land-tabilo-approved.yml",
    ".github/workflows/land-yuan-approved.yml",
    ".github/workflows/land-zhang-approved.yml",
    ".github/workflows/noskova-final-render.yml",
    ".github/workflows/noskova-final-review-export.yml",
    ".github/workflows/noskova-final-source-review.yml",
    ".github/workflows/noskova-svitolina-source-probe.yml",
    ".github/workflows/publish-medvedev24-approved.yml",
    ".github/workflows/source-yuan-review.yml",
    ".github/workflows/build-alternate-anims.yml",
    ".github/workflows/build-hotmic-anims.yml",
    ".github/workflows/build-slot8-anims.yml",
    ".github/workflows/import-bucsa-source.yml",
    ".github/workflows/import-china-anims.yml",
    ".github/workflows/import-pdn-anims.yml",
    ".github/workflows/import-rg89-chang-lendl-source.yml",
    ".github/workflows/import-slot8-sources.yml",
    ".github/workflows/import-sun-cvetkovic-source-rename.yml",
    ".github/workflows/import-sun-cvetkovic-source.yml",
    ".github/workflows/import-title-run-source-v2.yml",
    ".github/workflows/import-title-run-source.yml",
    ".github/workflows/import-walkover-aligned-sources.yml",
    ".github/workflows/import-walkover-anim-sources.yml",
    ".github/workflows/import-walkover-tlm-sources.yml",
    ".github/workflows/import-walkover-v2-sources.yml",
    ".github/workflows/import-wawrinka-basel-sources.yml",
    ".github/workflows/import-zv-anims.yml",
    ".github/workflows/import-zv-sources.yml",
    ".github/workflows/voice-review-money-story.yml",
    ".github/workflows/voice-review-no1-vs-top10.yml",
    ".github/workflows/voice-review-rybakina-almaty.yml",
    ".github/workflows/voice-review-sabalenka.yml",
    ".github/workflows/wang-vekic-visual-diagnostic.yml",
    "tools/audit_zheng_presser_minimax.py",
    "tools/build_nishikori_career_farewell.py",
    "tools/build_nishikori_opening_candidate.py",
    "tools/build_nishikori_story.py",
    "tools/build_shelton_ncaa_story.py",
    "tools/build_zheng_wildcard_story.py",
    "tools/check_shelton_release.py",
    "tools/import_approved_china.py",
    "tools/import_approved_laver.py",
    "tools/import_approved_rna10.py",
    "tools/import_approved_speech.py",
    "tools/import_approved_zheng_andreeva_beijing.py",
    "tools/import_approved_zheng_mertens_beijing.py",
    "tools/import_approved_zhou_musetti.py",
    "tools/import_djokovic34_release.py",
    "tools/import_hangzhou_master.py",
    "tools/import_nishikori_release.py",
    "tools/make_chengdu_ng_cards.py",
    "tools/package_nishikori_farewell.py",
    "tools/package_zheng_wildcard_story.py",
    "tools/prepare_icons_story_source.py",
    "tools/prepare_vacherot_story.py",
    "tools/publish_medvedev24_approved.py",
    "tools/refresh_icons_approved_cover.py",
    "tools/review_noskova_audio.py",
    "tools/review_zheng_rebuild.py",
})


def test_一次性件都登记在sunset表里():
    candidates = sunset_candidates(ROOT)
    # 下限随退场批同步重钉（P3 批 1 后候选基线 38）：候选只减不增是退场在
    # 推进的信号，下限钉死在旧基线会把「退场成功」误报成「判据失效」。
    # 每次删候选的批次落地，下限 = 当批后实测候选数 - 3，一并写进该批清单。
    assert len(candidates) >= 35, (
        f"判据失效：只扫到 {len(candidates)} 个一次性候选（现基线应为 38）——"
        "模式或目录口径坏了，先查口径再下判读（03 §2 元规则 1）")
    registered = registered_paths(_read(SUNSET_MD))
    missing = [c for c in candidates if c not in registered]
    assert not missing, (
        f"{len(missing)} 个一次性件没在 docs/system/sunset-registry.md 登记（04 §6）：\n"
        + "\n".join(f"  {c}" for c in missing)
        + "\n修法：建时登记——登记行写对象/用途/关联 slug/退场日/退场动作，缺登记不许合并。")


def test_新增一次性件必须带sunset文件头():
    candidates = sunset_candidates(ROOT)
    new = [c for c in candidates if c not in _SUNSET_STOCK]
    registered = registered_paths(_read(SUNSET_MD))
    bad = []
    for rel in new:
        text = (ROOT / rel).read_text(encoding="utf-8", errors="replace")
        if rel not in registered:
            bad.append(f"{rel}：没登记")
        elif not has_sunset_header(text):
            bad.append(f"{rel}：文件头没有 sunset: 一行")
    assert not bad, "新增一次性件缺 sunset 登记/标记（04 §6.1）：\n" + "\n".join(bad)


def test_sunset判定_缺登记的新文件会被抓到():
    """判据自证：模式要认得出家族新成员、认不出通用件；没登记就是没登记。"""
    assert is_one_off(".github/workflows/import-approved-newguy.yml")
    assert is_one_off(".github/workflows/land-newguy-approved.yml")
    assert is_one_off(".github/workflows/noskova-whatever.yml")
    assert is_one_off("tools/import_approved_newguy.py")
    assert is_one_off("tools/build_zheng_new_story.py")
    assert is_one_off(".github/workflows/import-newguy-source.yml")
    assert is_one_off(".github/workflows/import-newguy-sources.yml")
    assert is_one_off(".github/workflows/import-newguy-anims.yml")
    assert is_one_off(".github/workflows/build-newguy-anims.yml")
    assert is_one_off(".github/workflows/voice-review-newguy.yml")
    assert not is_one_off(".github/workflows/import-approved.yml")
    assert not is_one_off(".github/workflows/import-source.yml")
    assert not is_one_off(".github/workflows/voice-review.yml")
    assert not is_one_off(".github/workflows/build-anims.yml")
    assert not is_one_off(".github/workflows/match-reel.yml")
    assert not is_one_off("tools/build_match_reel.py")
    assert not is_one_off("tools/check_reel_cuts.py")
    assert has_sunset_header("# sunset: 2027-02-28\nprint(1)\n")
    assert has_sunset_header("name: x\n# sunset: 推送后 7 天\n")
    assert not has_sunset_header("print('sunset: 2027-02-28')\n")
    assert registered_paths(None) == set()
    assert "tools/x.py" in registered_paths("| `tools/x.py` | 用途 |\n")


# ── 3. 出画面新文件闸 ─────────────────────────────────────────────────────
_MARKER = re.compile(r"^\s*(?:#|//|/\*|\*|<!--)\s*design-tokens:\s*enforced\b")
_EXEMPT_LINE = re.compile(r"(?:token-exempt|system-exempt):\s*\S")
_VISUAL_DIRS = ("src/tennislive/render", "src/tennislive/video")

#: 存量底册：2026-11-30 基线实测的出画面 .py 全集（58 件）。
#: 存量的接 token 进度归 test_design_tokens 的 _ENFORCED_FLOOR 管；
#: 本闸只管底册之外的新增件。底册只许随文件退场/改名删行。
_VISUAL_STOCK = frozenset({
    "src/tennislive/render/__init__.py",
    "src/tennislive/render/ai_disclosure.py",
    "src/tennislive/render/cards.py",
    "src/tennislive/render/common.py",
    "src/tennislive/render/content_package.py",
    "src/tennislive/render/context.py",
    "src/tennislive/render/copy_title.py",
    "src/tennislive/render/coverage.py",
    "src/tennislive/render/editorial_memory.py",
    "src/tennislive/render/flags.py",
    "src/tennislive/render/flashcard.py",
    "src/tennislive/render/focus.py",
    "src/tennislive/render/hashtags.py",
    "src/tennislive/render/hotspot.py",
    "src/tennislive/render/image_output.py",
    "src/tennislive/render/knowledge.py",
    "src/tennislive/render/knowledge_visual_qa.py",
    "src/tennislive/render/narrative.py",
    "src/tennislive/render/newsbrief.py",
    "src/tennislive/render/push_style.py",
    "src/tennislive/render/pushmsg.py",
    "src/tennislive/render/rating.py",
    "src/tennislive/render/schedule_post.py",
    "src/tennislive/render/schedule_time.py",
    "src/tennislive/render/sensitivity.py",
    "src/tennislive/render/story.py",
    "src/tennislive/render/terminal.py",
    "src/tennislive/render/textfit.py",
    "src/tennislive/render/titles.py",
    "src/tennislive/render/tournament_story.py",
    "src/tennislive/render/venue_assets.py",
    "src/tennislive/render/video_page.py",
    "src/tennislive/render/webcards.py",
    "src/tennislive/render/xiaohongshu.py",
    "src/tennislive/video/__init__.py",
    "src/tennislive/video/azure_tts.py",
    "src/tennislive/video/crop_policy.py",
    "src/tennislive/video/diagram_palette.py",
    "src/tennislive/video/explainer.py",
    "src/tennislive/video/explainer_card_palette.py",
    "src/tennislive/video/heat_cards.py",
    "src/tennislive/video/masters_grid.py",
    "src/tennislive/video/no1_charts.py",
    "src/tennislive/video/numeral_halves.py",
    "src/tennislive/video/official.py",
    "src/tennislive/video/outro_page.py",
    "src/tennislive/video/pipeline.py",
    "src/tennislive/video/promo_fee_cards.py",
    "src/tennislive/video/pronounce.py",
    "src/tennislive/video/qualifier_charts.py",
    "src/tennislive/video/rulebook_cards.py",
    "src/tennislive/video/serve_clock_cards.py",
    "src/tennislive/video/source_story_cards.py",
    "src/tennislive/video/story_rule_graphics.py",
    "src/tennislive/video/subtitle_text.py",
    "src/tennislive/video/topbar_icon.py",
    "src/tennislive/video/tts.py",
    "src/tennislive/video/watermark.py",
})


def visual_files(root: Path) -> list[str]:
    out = []
    for d in _VISUAL_DIRS:
        base = root / d
        if base.is_dir():
            out += [p.relative_to(root).as_posix() for p in sorted(base.rglob("*.py"))]
    return out


def visual_file_ok(text: str, rel: str, exceptions_text: str | None) -> bool:
    """新出画面文件的三种合规形态：enforced 标记 / 就地豁免行 / 总登记有行。"""
    if any(_MARKER.match(ln) for ln in text.splitlines()):
        return True
    if any(_EXEMPT_LINE.search(ln) for ln in text.splitlines()):
        return True
    return rel in _paths_in(exceptions_text or "")


def test_新增出画面文件必须带enforced标记或豁免():
    files = visual_files(ROOT)
    assert len(files) >= 50, (
        f"判据失效：出画面目录只扫到 {len(files)} 个 .py（基线应为 58）——先查口径")
    exceptions_text = _read(EXCEPTIONS_MD)
    new = [f for f in files if f not in _VISUAL_STOCK]
    bad = [rel for rel in new
           if not visual_file_ok((ROOT / rel).read_text(encoding="utf-8", errors="replace"),
                                 rel, exceptions_text)]
    assert not bad, (
        "新增出画面文件既没打 design-tokens: enforced 标记、也没豁免登记（01 §1 / 08 #2）：\n"
        + "\n".join(f"  {b}" for b in bad)
        + "\n修法：接 design_tokens 后在文件头打标记并登记 _ENFORCED_FLOOR；"
          "真要保留字面值的，同行 token-exempt 且在 exceptions.md 总登记。")


def test_出画面判定_没标记的新文件会被抓到():
    """判据自证：三种合规形态都认，没标记没豁免的必须判不合格。"""
    assert visual_file_ok("# design-tokens: enforced\nX = 1\n", "src/tennislive/render/a.py", None)
    assert visual_file_ok('X = "#fff"  # token-exempt: 测试\n', "src/tennislive/render/a.py", None)
    assert visual_file_ok("X = 1\n", "src/tennislive/render/a.py",
                          "| `src/tennislive/render/a.py` | 01 §1 |\n")
    assert not visual_file_ok('X = "#123456"\n', "src/tennislive/render/a.py", None)
    assert not visual_file_ok("# 文中提到 design-tokens: enforced 不算\n",
                              "src/tennislive/render/a.py", None)


# ── 状态报告（--report） ──────────────────────────────────────────────────
def _report() -> int:
    whitelist = size_whitelist(_read(EXCEPTIONS_MD))
    bad = oversized_files(ROOT, whitelist)
    print(f"[1] 体积闸：白名单 {len(whitelist)} 条，超 1 MiB 未豁免 {len(bad)} 个")
    for rel, size in bad:
        print(f"    RED {rel}  {size / 1048576:.2f} MiB")
    candidates = sunset_candidates(ROOT)
    registered = registered_paths(_read(SUNSET_MD))
    missing = [c for c in candidates if c not in registered]
    new = [c for c in candidates if c not in _SUNSET_STOCK]
    print(f"[2] sunset 闸：候选 {len(candidates)}（底册 {len(_SUNSET_STOCK)}），"
          f"未登记 {len(missing)}，底册外新增 {len(new)}")
    for c in missing:
        print(f"    RED 未登记 {c}")
    files = visual_files(ROOT)
    exceptions_text = _read(EXCEPTIONS_MD)
    new_v = [f for f in files if f not in _VISUAL_STOCK]
    bad_v = [rel for rel in new_v
             if not visual_file_ok((ROOT / rel).read_text(encoding="utf-8", errors="replace"),
                                   rel, exceptions_text)]
    unenforced_stock = [
        f for f in files if f in _VISUAL_STOCK
        and not any(_MARKER.match(ln) for ln in
                    (ROOT / f).read_text(encoding="utf-8", errors="replace").splitlines())]
    print(f"[3] 出画面闸：存量 {len(files)} 个 .py，其中未打 enforced 标记 "
          f"{len(unenforced_stock)} 个（归 _ENFORCED_FLOOR/WP 管，本闸不拦）；"
          f"底册外新增 {len(new_v)}，不合格 {len(bad_v)}")
    for rel in bad_v:
        print(f"    RED 新增无标记 {rel}")
    return 1 if (bad or missing or bad_v) else 0


if __name__ == "__main__":
    if "--report" in sys.argv:
        raise SystemExit(_report())
    print(__doc__)
