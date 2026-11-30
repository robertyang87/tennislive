"""Curated story cards (tournament archives + player spotlights) with reviewed facts."""

from __future__ import annotations

import json
import unicodedata
from dataclasses import dataclass
from datetime import date, timedelta
from pathlib import Path

from ..digest import Digest


ASSETS = Path(__file__).resolve().parents[3] / "assets" / "venues"
PLAYER_ASSETS = Path(__file__).resolve().parents[3] / "assets" / "players"

# 同一赛事的故事 30 天内只讲一次（一届赛事约一周，避免赛期内天天重复）
STATE_PATH = Path(__file__).resolve().parents[3] / "data" / "story_state.json"
COOLDOWN_DAYS = 30

# 每个班次的排序结果落在**当日目录**（不是 knowledge/ 里），逐班追加。
# 两条都是 7/25 那次丢失换来的：daily.yml 同日重跑会 `rm -rf "$OUT_DIR/knowledge"`，
# 而第二班次被 pinned 分支直接命中已定的故事、一次拒绝都不会发生——
# 写在里面会被删掉，覆盖写会把上一班的证据擦掉。
SELECTION_LOG_NAME = "story_selection.json"


@dataclass(frozen=True)
class ChampionMoment:
    date: str
    player: str
    age: str
    headline: str
    detail: str
    source_url: str


@dataclass(frozen=True)
class TournamentStory:
    slug: str
    aliases: tuple[str, ...]
    title: str
    location: str
    level: str
    surface: str
    founded: str
    hero_fact: str
    facts: tuple[str, ...]
    moments: tuple[ChampionMoment, ...]
    venue: str
    image: Path
    image_credit: str
    source_url: str
    image_source_url: str
    # kind="player" 时字段语义复用：venue=身份行，level/surface/founded=标签行
    kind: str = "tournament"
    source_label: str = "ATP/WTA 官方资料"
    evidence_urls: tuple[str, ...] = ()
    # Rules must declare a topic-specific diagram. Supported renderers are
    # intentionally explicit so CI fails instead of silently using a stock photo.
    diagram_type: str = ""
    # Explicit cover marker wins over prose inference. Use four digits for years.
    hero_marker: str = ""
    # Optional semantic roles for facts; the renderer still has a keyword fallback.
    fact_roles: tuple[str, ...] = ()


# ⚠️ **下面那些 fact 的「压在 120 字以内」现在没有闸了。**
#
# 那条限制原来由 `knowledge._validate_copy_for_publish` 执行——知识帖把每条 fact
# 铺成一段卡片正文，超了排不下。**2026-09-15 图文知识帖那条线整个停产**（账号所有者：
# 「旧样式图片式的知识讲解内容线都移除吧」），校验器连同生成器一起删了。
#
# 这些字数注释**故意留着**：它们是当年为什么这么写的来路，而且这张表还活着
# （`research/visual_sources.py` 和几个工具在用）。但要知道**现在没有东西会拦你写长**。
# 下面各处写「见上面那条 120 字的说明」指的就是这一段。

# ---- 故事数据（P1 数据出代码第二刀，依据 docs/system/06）----
# STORIES 的 76 条数据已迁到 specs/stories/<slug>.json（index.json 是
# 装载清单），由 tools/extract_tournament_stories.py 提取：改数据改 JSON
# 或重跑工具，不要把字面量写回本文件。加载器只按 index 顺序装载，
# STORIES 仍是 import 期建好的元组、顺序与构成不变，公开接口不变。
# ⚠️ 只突变不重绑的账在这里更简单：STORIES 是元组，本模块只在 import
# 期拼两次（下面一段 + trivia 工厂段），外部 from-import 绑到的就是
# 最终元组；将来谁要往 STORIES 里加运行时条目，必须在本文件内、且在
# 任何外部 import 发生之前，别在别的模块里重绑这个名字。
_STORY_DATA_DIR = Path(__file__).resolve().parents[3] / "specs" / "stories"
_REPO_ROOT = Path(__file__).resolve().parents[3]

#: TournamentStory 的元组字段（JSON 存数组，装载时还原元组）。
_STORY_TUPLE_FIELDS = ("aliases", "facts", "moments", "evidence_urls",
                       "fact_roles")
#: _trivia_story 的元组参数。
_TRIVIA_TUPLE_FIELDS = ("chips", "facts", "moments", "image_keys",
                        "evidence_urls", "fact_roles")


def _load_story_entries() -> list[tuple[str, dict]]:
    """读 index + 逐条 JSON，返回 [(factory, kwargs)]（保持原顺序）。"""
    if not _STORY_DATA_DIR.is_dir():
        raise FileNotFoundError(
            f"故事数据目录缺失：{_STORY_DATA_DIR}——specs/stories 未检出"
            "（sparse-checkout 需包含 specs），或数据出代码未落地")
    index = json.loads(
        (_STORY_DATA_DIR / "index.json").read_text(encoding="utf-8"))
    entries = []
    for entry in index["stories"]:
        payload = json.loads(
            (_STORY_DATA_DIR / entry["file"]).read_text(encoding="utf-8"))
        entries.append((payload["factory"], payload["kwargs"]))
    return entries


def _story_kwargs(raw: dict) -> dict:
    kwargs = dict(raw)
    for field in _STORY_TUPLE_FIELDS:
        if field in kwargs:
            kwargs[field] = tuple(kwargs[field])
    kwargs["moments"] = tuple(
        ChampionMoment(**moment) for moment in kwargs["moments"])
    # JSON 里 image 是仓根相对路径（提取时由 ASSETS/PLAYER_ASSETS 等
    # 拼接表达式归一），装载时以仓根拼回 Path。
    kwargs["image"] = _REPO_ROOT / kwargs["image"]
    return kwargs


_STORY_ENTRIES = _load_story_entries()

STORIES = tuple(
    TournamentStory(**_story_kwargs(kwargs))
    for factory, kwargs in _STORY_ENTRIES if factory == "story"
)


# ---- 网球冷知识（kind="trivia"）：没有赛事/球员可讲时的兜底，板块永不空着 ----
# 配图从已入库的场馆图中就近取用，署名跟随所选图片

_STOCK_IMAGES = {
    "umag": (
        ASSETS / "umag-goran-ivanisevic-centre-court.jpg",
        "Silverije / Wikimedia Commons · CC BY-SA 4.0",
    ),
    "washington": (
        ASSETS / "washington-fitzgerald-tennis-center.jpg",
        "Asolsma1988 / Wikimedia Commons · CC0",
    ),
    "canada": (
        ASSETS / "canada-sobeys-centre-court.jpg",
        "Raysonho / Wikimedia Commons · CC BY 3.0",
    ),
    "cincinnati": (
        ASSETS / "cincinnati-centre-court-full.jpg",
        "RandyFitz / Wikimedia Commons · CC0",
    ),
    "usopen": (
        ASSETS / "usopen-arthur-ashe-stadium.jpg",
        "manalahmadkhan / Wikimedia Commons · CC BY 2.0",
    ),
}


TRIVIA_ASSETS = Path(__file__).resolve().parents[3] / "assets" / "trivia"


def _stock_image(*keys: str) -> tuple[Path, str]:
    """按偏好顺序取第一张已存在的库存图（乌马格图随仓库分发，始终可用）."""
    for key in (*keys, "umag"):
        path, credit = _STOCK_IMAGES[key]
        if path.exists():
            return path, credit
    return _STOCK_IMAGES["umag"]


def _trivia_story(
    slug: str,
    title: str,
    subtitle: str,
    identity: str,
    chips: tuple[str, str, str],
    hero: str,
    facts: tuple[str, ...],
    moments: tuple[ChampionMoment, ...],
    image_keys: tuple[str, ...],
    source_label: str,
    source_url: str,
    image_credit: str = "Wikimedia Commons",
    evidence_urls: tuple[str, ...] = (),
    diagram_type: str = "",
    hero_marker: str = "",
    fact_roles: tuple[str, ...] = (),
) -> TournamentStory:
    # 优先用主题相关的专属图（assets/trivia/，由 fetch_venues.py 抓取）；
    # 未入库时仅在场馆库存图与主题贴合时兜底（image_keys 为空 = 宁缺毋滥，
    # 图缺失则该故事暂不参选），署名永远跟随实际所用图片
    dedicated = TRIVIA_ASSETS / f"trivia-{slug}.jpg"
    image_source_url = source_url
    if dedicated.exists() or not image_keys:
        image, credit = dedicated, image_credit
        try:
            credits = json.loads((TRIVIA_ASSETS / "credits.json").read_text(encoding="utf-8"))
            image_source_url = str((credits.get(dedicated.name) or {}).get("page") or source_url)
        except (OSError, ValueError):
            pass
    else:
        image, credit = _stock_image(*image_keys)
    return TournamentStory(
        slug=slug,
        aliases=(),
        title=title,
        location=subtitle,
        level=chips[0],
        surface=chips[1],
        founded=chips[2],
        hero_fact=hero,
        facts=facts,
        moments=moments,
        venue=identity,
        image=image,
        image_credit=credit,
        source_url=source_url,
        image_source_url=image_source_url,
        kind="trivia",
        source_label=source_label,
        evidence_urls=evidence_urls,
        diagram_type=diagram_type,
        hero_marker=hero_marker,
        fact_roles=fact_roles,
    )


# ---- 网球冷知识 / 专题故事（常青，不绑日期）----
def _trivia_kwargs(raw: dict) -> dict:
    kwargs = dict(raw)
    for field in _TRIVIA_TUPLE_FIELDS:
        if field in kwargs:
            kwargs[field] = tuple(kwargs[field])
    kwargs["moments"] = tuple(
        ChampionMoment(**moment) for moment in kwargs["moments"])
    return kwargs


# trivia 条目只存工厂参数、装载时仍调真 _trivia_story：它按
# assets/trivia/trivia-<slug>.jpg 是否存在选图并读 credits.json，
# 这份文件系统行为与原字面量版逐字一致，不许把成品图路径冻进 JSON。
STORIES = STORIES + tuple(
    _trivia_story(**_trivia_kwargs(kwargs))
    for factory, kwargs in _STORY_ENTRIES if factory == "trivia"
)


def _load_state() -> dict[str, str]:
    try:
        return json.loads(STATE_PATH.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return {}


def _recently_used(slug: str, today: date, state: dict[str, str] | None = None) -> bool:
    last_str = (state if state is not None else _load_state()).get(slug)
    if not last_str:
        return False
    try:
        last = date.fromisoformat(last_str)
    except ValueError:
        return False
    return (today - last).days < COOLDOWN_DAYS


def find_story_by_slug(slug: str) -> TournamentStory | None:
    """Look up a curated story by its exact slug, for ad-hoc/manual generation
    outside the normal editorial-relevance ranking."""
    return next((story for story in STORIES if story.slug == slug), None)


def mark_story_used(slug: str, today: date) -> None:
    """记录故事已使用（由 CLI 在生成成功后调用，data/ 随 workflow 提交）."""
    state = _load_state()
    state[slug] = today.isoformat()
    STATE_PATH.parent.mkdir(parents=True, exist_ok=True)
    STATE_PATH.write_text(
        json.dumps(state, ensure_ascii=False, indent=1), encoding="utf-8"
    )


# Reserved (non-slug) marker keys in story_state.json. The leading/trailing
# underscores keep them out of the slug namespace so slug lookups
# (`state.get(story.slug)`) never collide with them.
ADHOC_KNOWLEDGE_KEY = "__knowledge_adhoc_date__"


def mark_adhoc_knowledge_published(today: date) -> None:
    """Record that the manual / hotspot ad-hoc flow published a knowledge post today.

    The daily digest auto-selects and pushes its own knowledge post; the
    manual ad-hoc flow is a second, independent producer. Without a shared
    signal both can land the same day, so a deliberate ad-hoc post gets
    shadowed by an auto-selected one (the owner's "怎么又推了一条" surprise).

    Only the ad-hoc flow WRITES this marker, and only the daily flow READS it
    (see ``adhoc_knowledge_published_on``): the daily auto-knowledge steps down
    when an ad-hoc post already covered today, while a hotspot ad-hoc post can
    always go out regardless of what the daily flow did.
    """
    state = _load_state()
    state[ADHOC_KNOWLEDGE_KEY] = today.isoformat()
    STATE_PATH.parent.mkdir(parents=True, exist_ok=True)
    STATE_PATH.write_text(
        json.dumps(state, ensure_ascii=False, indent=1), encoding="utf-8"
    )


def adhoc_knowledge_published_on(today: date) -> bool:
    """True if the ad-hoc flow already published a knowledge post on ``today``."""
    return _load_state().get(ADHOC_KNOWLEDGE_KEY) == today.isoformat()


# 素材预检退避（2026-08-26）。来路：knowledge-adhoc 2026-08-18~08-24 九天里
# 六天红在同一句「知识帖素材预检失败：候选故事均没有完整高质量图片包」——
# 预检被拒**没有任何记忆**，第二天同样的排序端出同样的坏候选（trivia-queue、
# trivia-rufus 反复被同两条 year/visual 判据拒掉），每日知识栏目约一半天数
# 静默停更。被拒的 slug 记一个短退避，候选排序把退避中的**降到队尾**——
# 不剔除：池子真空了还轮得到它，而素材包修好之后它自己就回来了。
VISUAL_BACKOFF_KEY = "__visual_backoff__"
# 3 天：素材包不会自己修好（同一批 curated 图第二天还是那批），但会有人
# 顺着失败告警去补图/换图——退避太长会把修好的选题多压一周。
VISUAL_BACKOFF_DAYS = 3


def mark_visual_backoff(slugs, today: date) -> None:
    """记下这些 slug 今天没过素材预检；顺手清掉早已过期的旧条目。"""
    slugs = [s for s in slugs if s]
    if not slugs:
        return
    state = _load_state()
    backoff = dict(state.get(VISUAL_BACKOFF_KEY) or {})
    for slug in slugs:
        backoff[slug] = today.isoformat()
    cutoff = today - timedelta(days=VISUAL_BACKOFF_DAYS * 2)
    kept = {}
    for slug, day_str in backoff.items():
        try:
            if date.fromisoformat(str(day_str)) >= cutoff:
                kept[slug] = day_str
        except ValueError:
            continue
    state[VISUAL_BACKOFF_KEY] = kept
    STATE_PATH.parent.mkdir(parents=True, exist_ok=True)
    STATE_PATH.write_text(
        json.dumps(state, ensure_ascii=False, indent=1), encoding="utf-8"
    )


def clear_visual_backoff(slug: str) -> None:
    """预检通过/发布成功就把退避摘掉——素材包显然已经够格了。"""
    state = _load_state()
    backoff = dict(state.get(VISUAL_BACKOFF_KEY) or {})
    if slug not in backoff:
        return
    del backoff[slug]
    state[VISUAL_BACKOFF_KEY] = backoff
    STATE_PATH.parent.mkdir(parents=True, exist_ok=True)
    STATE_PATH.write_text(
        json.dumps(state, ensure_ascii=False, indent=1), encoding="utf-8"
    )


def mark_visual_backoff_from_report(outdir, today: date) -> list[str]:
    """从 generate 落的 visual_sources.json 读被拒候选并记退避，返回记了谁。

    拒绝名单的唯一出处就是这份报告——成功换题和整趟失败两条路它都在
    （`rejected_candidates`），别再另攒一份名单（一个数写两处必分叉）。
    读不到/坏 JSON 按「这一趟没有拒绝记录」处置，不抛：这条路跑在失败
    收尾上，抛异常会把真正的失败原因盖掉。
    """
    try:
        report = json.loads(
            (Path(outdir) / "visual_sources.json").read_text("utf-8"))
    except (OSError, ValueError):
        return []
    slugs = [r.get("story_slug")
             for r in (report.get("rejected_candidates") or [])
             if r.get("story_slug")]
    if slugs:
        mark_visual_backoff(slugs, today)
    return slugs


def visual_backoff_active(slug: str, today: date,
                          state: dict | None = None) -> bool:
    backoff = ((state if state is not None else _load_state())
               .get(VISUAL_BACKOFF_KEY) or {})
    day_str = backoff.get(slug)
    if not day_str:
        return False
    try:
        last = date.fromisoformat(str(day_str))
    except ValueError:
        return False
    return (today - last).days < VISUAL_BACKOFF_DAYS


def _norm(text: str) -> str:
    """去音符 + casefold，与 ESPN 无音符英文名对得上（Świątek → swiatek）."""
    return "".join(
        ch
        for ch in unicodedata.normalize("NFKD", text)
        if not unicodedata.combining(ch)
    ).casefold()


def _matched(aliases: tuple[str, ...], names: set[str]) -> bool:
    return any(alias in name for alias in aliases for name in names)


def story_matches_match(story: TournamentStory, match) -> bool:
    """Only attach a story when it directly explains the daily lead match."""
    if story.kind == "trivia":
        return False
    aliases = tuple(_norm(alias) for alias in story.aliases)
    if story.kind == "player":
        subjects = {_norm(player.name) for player in match.home + match.away}
    else:
        subjects = {
            _norm(match.tournament.name),
            _norm(getattr(match.tournament, "name_zh", "") or ""),
        }
    return _matched(aliases, subjects)


def direct_story_for_match(
    match,
    *,
    prefer_player: bool = True,
) -> TournamentStory | None:
    """Return reviewed context directly connected to one match.

    Unlike ``pick_tournament_story`` this helper is deterministic and ignores
    cooldown state, so previews, covers, and evidence pages can reuse the same
    verified player or tournament identity without rotating to unrelated lore.
    """
    matches = [story for story in STORIES if story_matches_match(story, match)]
    if not matches:
        return None
    matches.sort(
        key=lambda story: (
            0 if (prefer_player and story.kind == "player") else 1,
            0 if story.kind == "tournament" else 1,
        )
    )
    return matches[0]


def _match_drama(m) -> float:
    """比赛本身的事件性：伤退、爆冷、鏖战——这些热度同样属于输球一方."""
    from ..models import MatchStatus
    from .rating import is_upset, went_to_deciding_set

    drama = 0.0
    if m.status is MatchStatus.RETIRED:
        drama += 1.5  # 伤退：坚持到退赛的一方往往才是新闻主角
    try:
        if is_upset(m):
            drama += 1.0  # 爆冷：被掀翻的种子也是话题
    except Exception:  # noqa: BLE001
        pass
    sets = m.sets or []
    if went_to_deciding_set(m):
        drama += 0.4  # 打满盘数
        last = sets[-1]
        super_tb = {last.home, last.away} == {1, 0}
        if super_tb or max(last.home, last.away) == 7 or last.home_tiebreak is not None:
            drama += 0.5  # 决胜盘抢七/抢十
    return drama


# 输球方也值得讲的事件性阈值（伤退或爆冷即达标）
DRAMA_THRESHOLD = 1.0


_TRIVIA_TOPIC_TERMS: dict[str, tuple[str, ...]] = {
    "scoring-history": (
        "15-30-40",
        "deuce",
        "scoring system",
        "计分",
        "平分",
    ),
    "yellow-ball": ("yellow ball", "white ball", "ball colour", "黄球", "白球"),
    "longest-match": (
        "isner",
        "mahut",
        "longest match",
        "marathon match",
        "70-68",
        "five-set",
        "五盘",
        "长盘",
        "马拉松",
    ),
    "hawkeye": (
        "hawk-eye",
        "hawkeye",
        "electronic line calling",
        "line call",
        "challenge system",
        "鹰眼",
        "电子司线",
        "误判",
    ),
    "golden-slam": (
        "golden slam",
        "olympic",
        "steffi graf",
        "gold medal",
        "金满贯",
        "奥运",
        "格拉芙",
    ),
    "surfaces": (
        "clay court",
        "grass court",
        "hard court",
        "red clay",
        "红土",
        "草地",
        "硬地",
    ),
    "big-three": (
        "federer",
        "nadal",
        "djokovic",
        "费德勒",
        "纳达尔",
        "德约科维奇",
    ),
    "china-tennis": (
        "zheng qinwen",
        "li na",
        "wang xinyu",
        "yuan yue",
        "zhang zhizhen",
        "郑钦文",
        "李娜",
        "王欣瑜",
        "袁悦",
        "张之臻",
    ),
}

# 没有可靠实时信号时，优先选择普通读者一眼能理解、天然有悬念的主题。
_TRIVIA_VIRAL_PRIOR: dict[str, float] = {
    "longest-match": 10.0,
    "golden-slam": 9.0,
    "big-three": 8.0,
    "china-tennis": 7.0,
    "hawkeye": 6.0,
    "scoring-history": 5.0,
    "surfaces": 4.0,
    "yellow-ball": 3.0,
}


def _trivia_topic_score(story: TournamentStory, digest: Digest) -> float:
    """Rank evergreen knowledge by live relevance, then natural shareability."""
    score = _TRIVIA_VIRAL_PRIOR.get(story.slug, 0.0)
    terms = tuple(_norm(term) for term in _TRIVIA_TOPIC_TERMS.get(story.slug, ()))
    best_live_signal = 0.0
    for match in digest.results + digest.live + digest.schedule:
        signals = [item for item in match.trend_signals if isinstance(item, dict)]
        signal_text = " ".join(
            str(value)
            for signal in signals
            for value in signal.values()
            if isinstance(value, (str, int, float))
        )
        players = [*match.home, *match.away]
        context = _norm(
            " ".join(
                [
                    match.tournament.name,
                    *(player.name for player in players),
                    signal_text,
                ]
            )
        )
        heat = min(70.0, float(match.media_heat + match.search_heat))
        source_bonus = min(12.0, len(signals) * 3.0)
        hits = sum(1 for term in terms if term and term in context)
        live_signal = 0.0
        if hits:
            live_signal = 36.0 + heat + source_bonus + min(12.0, hits * 3.0)

        countries = {str(player.country or "").upper() for player in players}
        if story.slug == "china-tennis" and "CHN" in countries:
            live_signal = max(live_signal, 42.0 + heat + source_bonus)
        if story.slug == "longest-match":
            long_set = any(max(item.home, item.away) > 7 for item in (match.sets or []))
            if len(match.sets or []) >= 5 or long_set:
                live_signal = max(live_signal, 38.0 + heat + source_bonus)

        best_live_signal = max(best_live_signal, live_signal)

    # 相关新闻本身也是热点：命中选题关键词的官方/媒体新闻，即使没有绑定到
    # 当日任何一场比赛，也应把该选题顶上来（例如某球员退役公告、某项纪录被
    # 打破、某条规则改革见报）。
    # ⚠️ 这个全局池原来由 `cmd_digest` 从趋势雷达写入，而 cmd_digest 在
    # 2026-07-31 随日报一起删了——**现在没有任何调用方填它**，这一段恒为空。
    # 代码留着是因为它本身是对的（谁填谁受益）。
    #
    # **2026-08-02 账号所有者定了：不接。** 知识帖是常青内容不是新闻；而真正
    # 影响中国观众的那点当日相关性，不吃趋势信号的三条规则已经抓到了——选题词
    # 命中当天赛事/球员名、有中国球员上场 +42、出现五盘或长盘 +38。为一条每天
    # 只出一条、现在跑得稳的线加联网依赖（选题那一刻要抓 feed，慢且会抖）
    # 不划算。所以这一段**是故意空着的，不是漏了**。
    #
    # ⚠️ 哪天改主意，别选「让内容雷达把信号落盘、知识帖读那个文件」那条路——
    # 它看着最省事，但正是 golden-slam 那个 bug 的形状：一条线写、另一条线读
    # 同一份状态，出事的时候两边都觉得自己没错。要接就让这条线自己去抓。
    news_pool = getattr(digest, "trend_signals", None) or []
    news_signal = 0.0
    for signal in news_pool:
        if not isinstance(signal, dict):
            continue
        text = _norm(
            " ".join(
                str(value)
                for value in signal.values()
                if isinstance(value, (str, int, float))
            )
        )
        hits = sum(1 for term in terms if term and term in text)
        if not hits:
            continue
        base = 34.0 if str(signal.get("kind", "")) == "official-news" else 30.0
        news_signal = max(news_signal, base + min(12.0, hits * 4.0))
    best_live_signal = max(best_live_signal, news_signal)
    return score + best_live_signal


def story_selection_evidence(story: TournamentStory, digest: Digest) -> dict:
    """Explain the deterministic editorial signals used by GitHub Actions."""
    evidence = {
        "kind": story.kind,
        "candidate_slug": story.slug,
        "result_count": len(digest.results),
        "live_count": len(digest.live),
        "schedule_count": len(digest.schedule),
    }
    if story.kind != "trivia":
        evidence["selection_basis"] = (
            "current player or tournament relevance, match news value, and recency"
        )
        return evidence

    prior = _TRIVIA_VIRAL_PRIOR.get(story.slug, 0.0)
    topic_score = _trivia_topic_score(story, digest)
    matches = digest.results + digest.live + digest.schedule
    signal_count = sum(len(match.trend_signals) for match in matches)
    heat_total = float(sum(match.media_heat + match.search_heat for match in matches))
    # 说清楚是哪一支在排序。`media_heat` / `search_heat` / `trend_signals`
    # 只有 apply_trend_signals() 会写，而它只挂在 `tennislive content` 上；
    # 知识帖这条路不跑它，于是这三维恒为空——**兜底那一支 100% 命中，
    # 而原来的话术说的是「信号优先」**。两句写死成一句的时候，
    # 「今天没有信号」和「这条路从不看信号」在台账上长得一模一样，
    # 2026-08-02 金满贯那次就是这么混过去的（trend_signal_count 记着 0，
    # 而 basis 还写着 live signals first，没人看得出差别在哪）。
    evidence.update(
        {
            "selection_basis": (
                "live media/search signals first; intrinsic curiosity and "
                "shareability provide the no-signal fallback"
                if signal_count or heat_total
                else "no media/search signals attached on this path; ranked on "
                "match context, intrinsic curiosity, shareability and cooldown"
            ),
            "viral_prior": prior,
            "topic_score": topic_score,
            "live_relevance_score": max(0.0, topic_score - prior),
            "trend_signal_count": signal_count,
            "media_search_heat": heat_total,
        }
    )
    return evidence


def _result_heat(
    digest: Digest,
) -> tuple[dict[str, float], dict[str, float], set[str]]:
    """昨日热度：球员/赛事 -> 最重要一场比赛的评分 + 事件戏剧性.

    返回 (球员热度, 赛事热度, 高事件性比赛的输球方)——伤退、遭爆冷、
    鏖战惜败的一方与胜者同样有新闻价值。
    """
    from .rating import match_score

    player_heat: dict[str, float] = {}
    tournament_heat: dict[str, float] = {}
    newsworthy_losers: set[str] = set()
    for m in digest.results:
        try:
            base = float(match_score(m, cn_boost=False))
        except Exception:  # noqa: BLE001
            base = 0.0
        drama = _match_drama(m)
        heat = base + drama + (m.media_heat + m.search_heat) / 5
        key = _norm(m.tournament.name)
        tournament_heat[key] = max(heat, tournament_heat.get(key, 0.0))
        for p in m.winner_players() or []:
            name = _norm(p.name)
            player_heat[name] = max(heat, player_heat.get(name, 0.0))
        if drama >= DRAMA_THRESHOLD:
            for p in m.loser_players() or []:
                name = _norm(p.name)
                player_heat[name] = max(heat, player_heat.get(name, 0.0))
                newsworthy_losers.add(name)
    return player_heat, tournament_heat, newsworthy_losers


def _alias_heat(aliases: tuple[str, ...], heat: dict[str, float]) -> float:
    return max(
        (value for name, value in heat.items() if any(a in name for a in aliases)),
        default=0.0,
    )


def pick_tournament_story(digest: Digest) -> TournamentStory | None:
    """按新闻价值选故事，板块永不空着.

    昨日高光球员特写 3（赢球，或虽败但比赛本身是事件——伤退/遭爆冷/
    鏖战）> 进行中赛事档案 2 > 仅出场的球员特写 1 > 冷知识兜底 0；
    同级候选按前一天比赛的热度分排序（决赛/爆冷/伤退优先），
    全部处于冷却期时，重讲距上次最久的一条，而不是留白。
    """
    candidates = tournament_story_candidates(digest)
    return candidates[0] if candidates else None


def story_ranking(digest: Digest) -> list[dict]:
    """每条故事的参选结果：分档、得分、名次，落选的带原因。

    单独抽出来是因为产物里只留"谁赢了"不够：落盘的 `rejected_candidates` 曾经
    是空的——离线复算全部通过的候选，根本没被生产环节试过。只记胜者的时候，
    "今天没有候选"和"有但没轮到它"长得一模一样。
    """
    matches = digest.results + digest.live + digest.schedule
    tournaments = {_norm(m.tournament.name) for m in matches}
    winners = {
        _norm(p.name) for m in digest.results for p in (m.winner_players() or [])
    }
    todays = {_norm(p.name) for m in matches for p in m.home + m.away}
    player_heat, tournament_heat, newsworthy_losers = _result_heat(digest)
    headliners = winners | newsworthy_losers
    state = _load_state()
    today_iso = digest.today.isoformat()

    # 同日重跑幂等：当天已定的故事直接复用，避免重生成时轮换换卡。
    pinned_slugs = {
        story.slug
        for story in STORIES
        if state.get(story.slug) == today_iso and story.image.exists()
    }

    records: list[dict] = []
    for order, story in enumerate(STORIES):
        # 每条都带齐同一套字段（落选的 rank/score 留 None）——读这份台账的
        # jq 不该为了"这个键在不在"分两种写法。
        record: dict = {
            "story_slug": story.slug,
            "title": story.title,
            "kind": story.kind,
            "pinned": story.slug in pinned_slugs,
            "last_used": state.get(story.slug, ""),
            "rank": None,
            "score": None,
            "heat": None,
            "reason": "",
        }

        def drop(reason: str) -> None:
            records.append({**record, "bucket": "excluded", "reason": reason})

        if not story.image.exists():
            drop("配图不在仓库里")
            continue
        aliases = tuple(_norm(alias) for alias in story.aliases)
        if story.kind == "player":
            if _matched(aliases, headliners):
                score = 3
            elif _matched(aliases, todays):
                score = 1
            else:
                drop("这名球员今天没有比赛")
                continue
            heat = _alias_heat(aliases, player_heat)
        elif story.kind == "trivia":
            score = 0
            heat = _trivia_topic_score(story, digest)
        else:
            if not _matched(aliases, tournaments):
                drop("这项赛事今天没有比赛")
                continue
            score = 2
            heat = _alias_heat(aliases, tournament_heat)

        if _recently_used(story.slug, digest.today, state):
            bucket = "cooling"
        else:
            bucket = "fresh"
        records.append(
            {**record, "bucket": bucket, "score": score, "heat": round(float(heat), 4)}
        )

    by_slug = {record["story_slug"]: record for record in records}
    order_of = {story.slug: index for index, story in enumerate(STORIES)}

    def picked(bucket: str) -> list[dict]:
        return [r for r in records if r["bucket"] == bucket]

    # 当天已定的故事照样参选，**即使它今天本来会落选**——这是原有的同日重跑
    # 幂等行为，不能因为重算而换卡。分档改标成 pinned（reason 留着），
    # 否则台账里会出现「excluded 却有名次」这种自相矛盾的行。
    pinned = []
    for slug in sorted(pinned_slugs, key=lambda s: order_of[s]):
        record = by_slug[slug]
        record["bucket"] = "pinned"
        pinned.append(record)
    fresh = sorted(
        picked("fresh"),
        key=lambda r: (-r["score"], -r["heat"], order_of[r["story_slug"]]),
    )
    # ISO 日期字符串最小 = 距上次讲述最久；仍保留新闻分作为次级排序。
    cooling = sorted(
        picked("cooling"),
        key=lambda r: (
            r["last_used"],
            -r["score"],
            -r["heat"],
            order_of[r["story_slug"]],
        ),
    )

    rank = 0
    seen: set[str] = set()
    for record in [*pinned, *fresh, *cooling]:
        if record["story_slug"] in seen:
            continue
        seen.add(record["story_slug"])
        rank += 1
        record["rank"] = rank
    return records


def record_story_selection(
    day_dir: Path | str,
    digest: Digest,
    ranking: list[dict],
    *,
    selected_slug: str | None,
    error: str = "",
) -> Path:
    """把这一班次的排序结果追加进当日目录的 `story_selection.json`.

    刻意不写进 `knowledge/`、刻意不覆盖——理由见 `SELECTION_LOG_NAME` 上面那段。
    """
    from datetime import datetime, timezone

    path = Path(day_dir) / SELECTION_LOG_NAME
    try:
        payload = json.loads(path.read_text(encoding="utf-8"))
        shifts = list(payload.get("shifts") or [])
    except (OSError, ValueError):
        shifts = []

    shifts.append(
        {
            "recorded_at": datetime.now(timezone.utc).isoformat(),
            "selected": selected_slug or "",
            "error": error,
            "ranking": sorted(
                ranking,
                key=lambda record: (record.get("rank") or 10_000, record["story_slug"]),
            ),
        }
    )
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(
        json.dumps(
            {
                "schema_version": 1,
                "published_for": digest.today.isoformat(),
                "shifts": shifts,
            },
            ensure_ascii=False,
            indent=2,
        ),
        encoding="utf-8",
    )
    return path


def tournament_story_candidates(digest: Digest) -> list[TournamentStory]:
    """Return stories in editorial order so rendering can skip weak visual packages.

    Selection and production are deliberately separate: the hottest subject is
    tried first, but a story without a complete, precisely matched visual set
    must not block a lower-ranked story that can be published well.
    """
    by_slug = {story.slug: story for story in STORIES}
    ranked = [record for record in story_ranking(digest) if record.get("rank")]
    ranked.sort(key=lambda record: record["rank"])
    # 素材预检退避中的候选降到队尾（保持各自相对顺序）：生成端只试前
    # TENNISLIVE_VISUAL_CANDIDATES 个候选，昨天刚被素材闸拒过的排在最前
    # 就是把当天的尝试名额白白烧在一个已知会拒的选题上——连续六天同因
    # 拦停就是这么来的。不剔除：真轮到它说明池子已经空了，试一次不亏。
    state = _load_state()
    fresh = [r for r in ranked
             if not visual_backoff_active(r["story_slug"], digest.today, state)]
    backing_off = [r for r in ranked
                   if visual_backoff_active(r["story_slug"], digest.today, state)]
    return [by_slug[record["story_slug"]] for record in [*fresh, *backing_off]]


WISHLIST_PATH = Path(__file__).resolve().parents[3] / "data" / "story_wishlist.json"


def _drama_note(m, loser: bool) -> str:
    """事件标注：为什么这场比赛/这名球员有热度."""
    from ..models import MatchStatus
    from .rating import is_upset

    notes = []
    if m.status is MatchStatus.RETIRED:
        notes.append("伤退惜败" if loser else "对手伤退")
    try:
        if is_upset(m):
            notes.append("遭遇爆冷" if loser else "爆冷取胜")
    except Exception:  # noqa: BLE001
        pass
    if len(m.sets or []) >= 3:
        notes.append("鏖战")
    return " · ".join(notes)


def record_story_wishlist(digest: Digest, top_n: int = 3) -> None:
    """昨日最热、但库里还没有故事的主角记入扩库清单（data/ 随 workflow 提交）.

    选题跟着巡回赛的实际热度走：不但记胜者，伤退/遭爆冷/鏖战惜败的
    输球方同样是新闻主角。清单里 hits 高的球员就是下一批该补写
    "球员特写"的对象，附赛果证据与事件标注，便于核实后成稿。
    """
    from .rating import match_score

    covered = tuple(
        _norm(alias) for story in STORIES for alias in story.aliases if alias
    )
    singles = [
        m for m in digest.results if m.is_singles and m.winner_players() is not None
    ]
    singles.sort(
        key=lambda m: match_score(m, cn_boost=False) + _match_drama(m), reverse=True
    )

    try:
        wishlist = json.loads(WISHLIST_PATH.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        wishlist = {}

    changed = False
    # 旧版本在 workflow 重试时会把同一场证据重复计数。先就地归一化，
    # hits 只扣除能明确识别的重复项，不影响已经滚出最近 5 条的历史累计。
    for entry in wishlist.values():
        evidence = entry.get("evidence") or []
        unique: list[dict] = []
        seen: set[str] = set()
        for item in evidence:
            key = json.dumps(item, ensure_ascii=False, sort_keys=True)
            if key not in seen:
                seen.add(key)
                unique.append(item)
        duplicates = len(evidence) - len(unique)
        if duplicates:
            entry["evidence"] = unique[-5:]
            entry["hits"] = len(unique)
            changed = True

    for m in singles[:top_n]:
        sides = [(m.winner_players() or [], False)]
        if _match_drama(m) >= DRAMA_THRESHOLD:
            sides.append((m.loser_players() or [], True))
        for players, is_loser in sides:
            for p in players:
                key = _norm(p.name)
                if any(alias in key for alias in covered):
                    continue
                entry = wishlist.setdefault(
                    key, {"name": p.name, "hits": 0, "evidence": []}
                )
                evidence = {
                    "date": digest.today.isoformat(),
                    "tournament": m.tournament.name,
                    "round": str(m.round_name or ""),
                    "score": m.score_display(),
                }
                note = _drama_note(m, loser=is_loser)
                if note:
                    evidence["note"] = note
                evidence_key = json.dumps(evidence, ensure_ascii=False, sort_keys=True)
                existing = {
                    json.dumps(item, ensure_ascii=False, sort_keys=True)
                    for item in entry["evidence"]
                }
                if evidence_key not in existing:
                    entry["hits"] += 1
                    entry["evidence"] = (entry["evidence"] + [evidence])[-5:]
                    changed = True
    if changed:
        WISHLIST_PATH.parent.mkdir(parents=True, exist_ok=True)
        WISHLIST_PATH.write_text(
            json.dumps(wishlist, ensure_ascii=False, indent=1), encoding="utf-8"
        )
