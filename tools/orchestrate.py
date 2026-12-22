#!/usr/bin/env python3
"""无人值守编排器：扫赛果/焦点场 → 打分路由 → 去重 → 并行 dispatch 生产工作流。

这是「半小时出片协议」（docs/thirty-minute-pipeline.md）里一直缺的那层
**检测 + 路由**。之前热点/赛果扫到了，「做哪条」仍靠人决定、手动 dispatch；
这个工具把这一层机械化：

  1. `build_digest()` 拉今日赛果 + 近期赛程
  2. `rating.match_score()` 打分，过门槛且 ≥250 的入选
  3. 完赛 → 赛场之上（reel）；未开赛的焦点场 → 开球之前（preview）
  4. 去重：`data/orchestration_state.json` 记已 dispatch 过的 slug，不重复点
  5. 默认 `--dry-run` 只打印计划；`--apply` 才真的 `gh workflow run`（一场一个
     run，GitHub Actions 按 slug 分组并发，天然并行）

口径（账号所有者 2026-08-15 定）：无人值守，全自动推微信，推完再看。

用法：
    python tools/orchestrate.py                  # 干跑，打印今天该做哪几条
    python tools/orchestrate.py --apply --max 8  # 真点 run，最多 8 场
    python tools/orchestrate.py --column reel    # 只看赛场之上
"""
from __future__ import annotations

import argparse
import json
import os
import re
import sys
from datetime import date, datetime, timedelta, timezone
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "src"))

from tennislive.digest import build_digest  # noqa: E402
from tennislive.names import surname_en  # noqa: E402
from tennislive.models import MatchStatus  # noqa: E402
from tennislive.render.rating import (  # noqa: E402
    TOUR_FOCUS_LEVELS, UPSET_LOSER_MAX_RANK, _level_of, is_upset, match_score)
from tennislive.zh import player_name_en  # noqa: E402
from tennislive.zh.terms import round_zh  # noqa: E402

import probe_claims  # noqa: E402  按视频 id 查「这条源片别人 probe 过没有」
import slam_feed  # noqa: E402  大满贯官方 feed 补 round/court

# 编排器按**北京时间**的「今天」抓 digest——凌晨结束的欧美比赛在 flashscore 算
# 昨天，build_digest 自己会把昨日也并进 results，这里只负责给它「今天」这个锚点。
def _beijing_today() -> date:
    return (datetime.now(timezone.utc) + timedelta(hours=8)).date()

# 250 及以上才算「巡回赛级别」，读者认得出来（docs/columns.md 的选题门槛）。
# ⚠️ **这张表要按级别解析器的产出写，不能按档位口语写。**
# `tournament_level()`（src/tennislive/zh/tournaments.py `_resolve_level_token`）
# 吐出来的是 `ATP500/WTA500/ATP250/WTA250` 这类**全称**，从来不产裸的
# "500"/"250"——第一版这里写了裸档位名，整个 500/250 档被静默过滤，而漏掉的
# 样子和「今天没有 500/250 的候选」一模一样（实跑验证过）。所以从
# `rating.TOUR_FOCUS_LEVELS`（同一个 `_level_of` 的消费者）推导，**一个出处**，
# 只补一个它没有的 TeamCup。判据 `test_ATP500这一档不许被裸档位名静默筛掉`。
TOUR_LEVELS = frozenset(TOUR_FOCUS_LEVELS) | {"TeamCup"}
STATE_PATH = Path("data/orchestration_state.json")
SPECS_DIR = Path("specs/reels")
# 单次点 run 的上限：账号所有者 2026-08-18 定「最大任务放开到 8」——好多比赛
# 可能同时结束，3 条会让后面几场排到下一班（30 分钟后），时效性高的场次等不起。
# 8 条并发在 Actions 并发额度内（免费档默认 20 个并发 job）；错一片的风险由
# 「推微信 = 账号所有者审核通道」兜着，不在调度层再压。
DEFAULT_MAX = 8

# 「上一个比赛日的不要做了」（账号所有者 2026-08-17，CLAUDE.md 有专节）落到
# 机器上：完赛超过这个小时数的一律不入候选。20 不是拍的：flashscore 的换日
# 刀口实测在傍晚（19:10Z~22:45Z 之间日场整批翻页，CLAUDE.md「换日的那一刀
# 在傍晚」），一场球从开打到「过期」最长约一个比赛日＋夜场尾巴；20 小时
# 盖得住「昨晚夜场今早备料」，又不会把整整一天前的日场（≥24h）放进来。
FRESH_RESULT_HOURS = 20

# 调度侧热度预筛的名次线。⚠️ **必须和渲染侧 `build_match_reel.HEAT_TOP_RANK`
# 是同一个数**——两侧不同的话，调度放行的候选注定死在下游 `--dry-run` 的
# `_players_are_worth_a_reel` 闸上，白烧一趟 probe（正是这道预筛要防的事）。
# 不直接 import 是因为 orchestrate.yml 只装 `pip install -e .`，不该为一个
# 整数背上 build_match_reel 顶层依赖漂移的风险；等值由
# `test_调度侧热度线和渲染侧那道闸是同一个数` 钉住。
HEAT_TOP_RANK = 20

# 热点名单（CLAUDE.md「⭐⭐ 而热点长什么样」那节，账号所有者逐个点名的四个人）：
# 赫瓦林斯卡 Chwalinska / 霍达尔 Jodar / 伊埃拉 Eala / 丰塞卡 Fonseca。
# ⚠️ 霍达尔是 **Jodar**（Rafael Jodar，19 岁打进大师赛半决赛那位），
# **不是 Fils**——菲斯才是 Fils，按音译猜会认错人（`player_zh()` 核过：
# "Rafael Jodar"→霍达尔、"Arthur Fils"→菲斯）。按姓匹配（和 slug 同一套
# surname 提取）、小写。名单是四个已点过名的例子不是上限：不在名单上的热点
# 由人工 spec 的 `cover._heat_why` 认领（渲染侧那道闸的 ③ 出口）。
HOT_SURNAMES = frozenset({"chwalinska", "jodar", "eala", "fonseca"})

# 去重条目的寿命。7 天后过期清掉——同一个 slug（同对手再交手、或者
# 王曦雨/王欣瑜这类同姓撞 slug）不该被一条老记录**永久**压住。
STATE_TTL_DAYS = 7


def _surname(name: str) -> str:
    """英文名取姓——出处只有一份 `tennislive.names.surname_en`。两种形状，姓的位置
    相反：`Alexandra Eala` → 最后一个词；`Kenin S.` / `Wolf J.J.`（缩写名）→
    第一个词。不修这个，ESPN 缩写名会产出 `s.-e.` 这种垃圾 slug，同一场比赛还和
    全名版各得一个 slug，去重失效、dispatch 点错目录。
    ⚠️ 2026-09-03 之前这个文件里它**定义了两遍**（后一份静默盖掉前一份，
    两份的缩写规则还不一样），判据在 tests/test_no_duplicate_defs.py。"""
    return surname_en(name)


def _slug_part(raw: str) -> str:
    cleaned = re.sub(r"[^a-z0-9]+", "-", raw.lower()).strip("-")
    return cleaned or "unknown"


def slug_for(m) -> str:
    """从两个球员的英文名取姓，拼成 slug（和 specs/reels/<slug>.json 一个形状）。"""
    return f"{_slug_part(_surname(m.home[0].name))}-{_slug_part(_surname(m.away[0].name))}"


def route(m) -> str:
    """完赛 → 赛场之上（reel）；未开赛 → 开球之前（preview）。

    赛后开麦（interview）不在这一层：它走采访源检测（oncourt-interviews），
    二期再并进来——采访片依赖「采访视频上线」，和「赛果出来」是两个钟。
    ⚠️ 进行中（live）的比赛**不该被路由**——它既不是能复盘的完赛，也不是
    能前瞻的未开赛。`candidates()` 里已把它排除，这里返回空串。
    """
    if m.status.is_final:
        return "reel"
    if m.status == MatchStatus.SCHEDULED:
        return "preview"
    return ""


def _stale_result(m, now: datetime) -> bool:
    """完赛超过 `FRESH_RESULT_HOURS` 的算上一个比赛日，不做。

    ⚠️ `start_utc` 缺失**不算过期**——「判不了」和「过期了」是两回事，
    缺时间就全 drop 的样子和「今天没有候选」一模一样（空结果先自证是真空）。
    """
    if m.start_utc is None:
        return False
    start = m.start_utc
    if start.tzinfo is None:
        start = start.replace(tzinfo=timezone.utc)
    return (now - start) > timedelta(hours=FRESH_RESULT_HOURS)


def hot_enough(m) -> str:
    """调度侧热度预筛：返回命中的理由（空串＝不够热，别入候选）。

    镜像渲染侧 `build_match_reel._players_are_worth_a_reel`（中国球员 / 世界
    前 20 / 显式认领）——**两侧不是同一套的话，调度放行的候选注定死在下游
    `--dry-run` 的热度闸上，白烧一趟 probe**（W1000 R64 双无名种子 45 分就
    过打分门槛，正是这个形状）。调度侧没有 spec 可写 `cover._heat_why`，
    认领那一档换成三条机器判得动的：热点名单、轮次≥半决赛（账号所有者
    2026-08-12「半决赛级别的都要做」）、爆冷。
    """
    players = m.home + m.away
    if any((p.country or "").upper() == "CHN" for p in players):
        return "中国球员"
    if any(p.rank is not None and p.rank <= HEAT_TOP_RANK for p in players):
        return f"世界前{HEAT_TOP_RANK}"
    if any(_surname(p.name).lower() in HOT_SURNAMES for p in players):
        return "热点名单"
    if (round_zh(m.round_name) or "") in {"决赛", "半决赛"}:
        return "半决赛及以上"
    if m.status.is_final and _upset_worth_telling(m):
        return "爆冷"
    return ""


def _upset_worth_telling(m) -> bool:
    """`is_upset` 之上再要一条：**输的那个人得排得进前 30**。

    ⚠️ 来路是量出来的，不是拍的。2026-08-25 拿 8 天真实赛果扫了一遍
    `hot_enough` 判成「爆冷」的场次，**6 场里 5 场只靠 `is_upset` 的种子支
    中**——而那条支路（`l.seed and not w.seed`）一个名次差都不要求：

        #92 胜 #88（差 4 位）   #29 胜 #23（差 6 位）
        #50 胜 #36（差 14 位）  #92 胜 #72（差 20 位）   ? 胜 #86

    这些是巡回赛首轮的常态，不是冷门。`is_upset` 自己的 docstring 就写着
    「标准太松会让"爆冷"标签泛滥失去意义」——种子支恰好绕过了它为此设的
    那道 30 位线。而账号所有者 2026-08-15 点名否掉过同一个形状：
    「博尔特这种没有话题啊，排名也不高没必要做」（#71 对 #89 首轮），
    2026-08-16 又明说**「他是种子」不许当 `_heat_why`**。

    **门槛不是新发明的**：`UPSET_LOSER_MAX_RANK` 就是 `is_upset` 名次支
    本来就在用的那个 30，这里只是让种子支也守同一条线。那 6 场样本里
    名次落在 25 和 36 之间是一道干净的缝——留下的两场（输家 #23 的凯斯、
    输家 #25 的波塔波娃）都是真做得出片子的，被拦的四场都不是。

    ⚠️ **排名读不出来时按「不算爆冷」处置。** 「没依据」不该变成「放行」
    ——这条支路的噪音正是这么来的。而排名整条断掉的情形不会静默：
    `_report_rank_coverage` 会当场把覆盖率喊出来（0% 时还带 ::warning::）。

    ⚠️ **只收紧调度侧，`rating.is_upset` 一个字没动**——内容雷达的评分还按
    老口径用它，这里问的是更窄的一个问题：这条值不值得做成一条片子。
    """
    if not is_upset(m):
        return False
    losers = m.loser_players() or []
    if not losers:
        return False
    rank = getattr(losers[0], "rank", None)
    return rank is not None and rank <= UPSET_LOSER_MAX_RANK


def _match_date(m) -> str:
    """这场球的比赛日（UTC 日期）。没有 start_utc 就退回北京今天——
    去重键要一个日期，缺了宁可粗一点也不能没有。"""
    if m.start_utc is not None:
        return m.start_utc.date().isoformat()
    return _beijing_today().isoformat()


def candidates(digest) -> list[dict]:
    """扫 digest，返回过门槛的候选（按分降序）。只认单打巡回赛级别。

    ⚠️ 只扫 results（完赛）+ schedule（未开赛），**不扫 live**——进行中的比赛
    既不能复盘也不能前瞻，别给一场正在打的比赛发内容。
    """
    out = []
    now = datetime.now(timezone.utc)
    for m in digest.results + digest.schedule:
        if _level_of(m) not in TOUR_LEVELS:
            continue
        if len(m.home) != 1 or len(m.away) != 1:
            continue                      # 双打/团队赛不做（选题优先级规矩）
        if m.status.is_final and _stale_result(m, now):
            continue                      # 上一个比赛日的不做
        heat = hot_enough(m)
        if not heat:
            continue                      # 调度侧热度预筛，见 hot_enough
        score = match_score(m)
        if score < 38:                    # 和内容雷达同一道热度门槛
            continue
        out.append({
            "slug": slug_for(m),
            "column": route(m),
            "score": score,
            "heat": heat,
            "level": _level_of(m),
            "round": round_zh(m.round_name) or m.round_name or "",
            # ⚠️ 缩写名还原成全名再往下传——detect_highlights 的搜索词和
            # assemble 的译名都要全名，缩写（Kovacevic A.）直接拿去搜会搜错。
            "home": player_name_en(m.home[0].name),
            "away": player_name_en(m.away[0].name),
            "home_country": m.home[0].country or "",
            "away_country": m.away[0].country or "",
            "home_rank": m.home[0].rank,
            "away_rank": m.away[0].rank,
            "status": str(m.status),
            # T0 探测的搜索词要用：赛事名（剥赞助商前缀）+ 年份。
            "event": m.tournament.name,
            "year": m.start_utc.year if m.start_utc else date.today().year,
            "court": m.court or "",
            # 去重用的比赛日：state 里按它分辨「同一场」和「同对手再交手」。
            "date": _match_date(m),
        })
    # 同一场比赛会在 digest 里出现两次（一个源给全名、一个源给缩写），slug_for
    # 归一之后两者同 slug。按 slug 去重，**优先留全名版**——home/away 名字越长、
    # 越不含缩写点的那条才是 assemble 和 detect_highlights 要的全名。
    dedup: dict[str, dict] = {}

    def _fuller(a: dict, b: dict) -> dict:
        return a if _name_fullness(a) >= _name_fullness(b) else b

    for c in out:
        prev = dedup.get(c["slug"])
        dedup[c["slug"]] = c if prev is None else _fuller(prev, c)
    return sorted(dedup.values(), key=lambda c: c["score"], reverse=True)


def _name_fullness(c: dict) -> int:
    """名字越长、越不含缩写点，越是 assemble / detect_highlights 要的全名版。"""
    return (len(c["home"]) + len(c["away"])
            - (c["home"].count(".") + c["away"].count(".") + c["slug"].count(".")))


def _prior_finder(key: str, surnames: list[str]) -> list:
    """编排器那份检出是稀疏的，`output/` 不在工作区：probe 目录按 HEAD 的 git 对象
    读，认领按工作区的 `data/probe_claims/` 读（`data` 在稀疏范围里）。"""
    return probe_claims.find_priors(key, refs=["HEAD"], root=Path("."), surnames=surnames)


def _pair_names(c: dict) -> list[str]:
    """两个人的**整个姓**（`probe_claims.family_name`）——拿去认 slug。`_surname` 只取一个词，
    复姓就丢了一半：`Jessica Bouzas Maneiro` 给 `maneiro`，会话的 slug 是 `muchova-bouzas-…`。"""
    return [probe_claims.family_name(c.get("home", "")), probe_claims.family_name(c.get("away", ""))]


def _same_match(a: dict, b: dict) -> bool:
    """同一条源片上的两个候选是不是同一场：至少有一个人对得上。全名／缩写两个 slug
    总有一边的姓一样（`ka.-shnaider` / `pliskova-shnaider`、`bouzas-rybakina` /
    `maneiro-rybakina`）；合集视频里的另一场一个人都对不上——不查的话它会被当成
    同一场挡下，而且挡它的 probe／认领还在，就一直挡着（`state["blocked"]` 只复查先例）。"""
    return (probe_claims.names_hit(_pair_names(a), b["slug"])
            or probe_claims.names_hit(_pair_names(b), a["slug"]))


def _own_priors(state: dict | None, key: str, c: dict, priors: list, now: datetime) -> tuple[set, list]:
    """编排器 state 里按**同一条源片**点过的别的 slug（`mark_dispatched` 记了 `video`）。

    编排器只点赛场之上，所以它们一定是这一场的 match probe——两个源一个全名一个
    缩写（`ka.-shnaider` 上一班点了，这一班 `pliskova-shnaider` 才冒出来），slug
    认不出、命名规则也认不出，只有 state 认得出。

    ⚠️ 同样不许压死：那一趟被取消／超时的话，state 条目摘不掉（自愈那步挂在
    `failure()` 上）。所以只在「它的 probe／认领还看得见」或「点出去不到
    `CLAIM_STALE_MINUTES` 分钟」时算数——和认领作废同一个钟。
    ⚠️ 同一条源片不等于同一场（合集视频）：那个 slug 里至少要有这场的一个姓。
    """
    own: set[str] = set()
    extra = []
    seen = {p.slug for p in priors}
    names = _pair_names(c)
    for slug, entry in ((state or {}).get("dispatched") or {}).items():
        if (slug == c["slug"] or not isinstance(entry, dict) or entry.get("video") != key
                or not _same_match_day(entry.get("date"), c.get("date"))
                or not probe_claims.names_hit(names, slug)):
            continue
        if slug in seen:
            own.add(slug)
            continue
        at = probe_claims._claimed_at({"claimed_at": entry.get("dispatched_at")})
        if at is not None and now - at <= timedelta(minutes=probe_claims.CLAIM_STALE_MINUTES):
            own.add(slug)
            extra.append(probe_claims.Prior(
                slug=slug, kind="state", where=f"output/<日期>/reel/{slug}", ref="state",
                at=at.strftime("%Y-%m-%dT%H:%MZ"), column=probe_claims.MATCH_COLUMN))
    return own, extra


def _remember_block(state: dict | None, c: dict, url: str, via: str, key, by: str) -> None:
    """被挡下的候选记进 `state["blocked"]`：下一班直接拿这次探到的源片复查先例，
    **不再跑一遍 `find_highlight`**（yt-dlp 搜索 ＋ vet，一场几秒到十几秒，每 10 分钟
    一班）。只在新挡下、或挡它的换了人时才写——每班都刷时刻，state 就每班都要提交。"""
    if state is None or not isinstance(key, str):
        return
    blocked = state.setdefault("blocked", {})
    prev = blocked.get(c["slug"]) or {}
    if prev.get("by") == by and prev.get("url") == url:
        return
    blocked[c["slug"]] = {
        "date": c.get("date") or date.today().isoformat(), "url": url, "via": via,
        "video": key, "by": by,
        "at": datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")}


def drop_already_probed(dispatchable: list[tuple[dict, str, str]], *,
                        finder=None, state: dict | None = None,
                        now: datetime | None = None) -> list[tuple[dict, str, str]]:
    """按**源片的视频 id** 去重：别的 slug 已经 probe／认领过这条源片，就不再点 run。

    ⚠️ **放在 `find_highlight` 之后，不在 `dispatch_plan` 里**：视频 id 只有探到
    源片之后才有，而 `dispatch_plan` 排在探测之前（它的去重是为了省探测）。

    两层，都是 2026-09-27 回放历史 144 趟带自动备料的 probe 量出来的（8 趟撞了先例）：

    1. **同一批里**两个 slug 指着同一条源片：两个源一个给全名一个给缩写，
       `slug_for` 拼出 `bouzas-rybakina` / `maneiro-rybakina`、`pliskova-shnaider`
       / `ka.-shnaider`——按 slug 去重认不出，按视频 id 一眼就是同一场。留全名那条
    2. **别人先做了**：会话（或上一班）在 main 上认领／落了 probe 目录，而且
       `probe_claims.blocks_dispatch` 有正面证据说那是这一场的赛场之上
       （`wang-prozorova` 23 分钟、`swiatek-zheng` 8 分钟、`fernandez-chwalinska`
       34 分钟、`zheng-liutova` 113 分钟之后编排器又点了一遍）；编排器自己上一班
       按同一条源片点过的别的 slug 也算（`_own_priors`）

    给了 `state` 就把挡下的记进 `state["blocked"]`（`_remember_block`），放行的摘掉。

    ⚠️ 查不出来（git 读挂了）**按没做过处理并出声**：宁可重复一趟 probe，也别
    因为一个读错把整班候选都吞掉——那和「今天没有候选」长得一模一样。
    """
    finder = finder or _prior_finder
    now = probe_claims._aware(now or datetime.now(timezone.utc))
    # 同一条源片、又至少有一个人对得上（`_same_match`）才合成一组；认不出视频 id 的
    # （brightcove 等）各自一组，原样放行。列表保序＝保分数顺序
    groups: list[tuple[str | None, list[tuple[dict, str, str]]]] = []
    for item in dispatchable:
        key = probe_claims.video_key(item[1])
        for gkey, group in groups:
            if key is not None and gkey == key and any(_same_match(item[0], it[0]) for it in group):
                group.append(item)
                break
        else:
            groups.append((key, [item]))
    kept = []
    for key, group in groups:
        best = max(group, key=lambda it: _name_fullness(it[0]))
        for c, u, v in group:
            if c is not best[0]:
                print(f"  [{c['slug']}] 和 {best[0]['slug']} 是同一条源片（{key}），"
                      "同一场两个 slug——只点全名那条")
                _remember_block(state, c, u, v, key, best[0]["slug"])
        c, url, via = best
        if not isinstance(key, str):
            kept.append(best)
            continue
        surnames = _pair_names(c)
        try:
            priors = list(finder(key, surnames))
        except Exception as exc:  # noqa: BLE001 —— 查不出来按没做过处理，但要出声
            print(f"::warning::[{c['slug']}] 查源片 {key} 的认领失败"
                  f"（{type(exc).__name__}: {exc}），按没人做过处理，照常点 run")
            priors = []
        own, extra = _own_priors(state, key, c, priors, now)
        block = [p for p in priors + extra
                 if probe_claims.blocks_dispatch(p, c["slug"], surnames, own=own)]
        if block:
            print(f"  [{c['slug']}] 这条源片（{key}）{block[0].describe()}——不再点 probe，接着用它")
            _remember_block(state, c, url, via, key, block[0].slug)
            continue
        if state is not None:
            (state.get("blocked") or {}).pop(c["slug"], None)
        kept.append(best)
    return kept


def load_state() -> dict:
    """读 state 并顺手做过期清理：条目超过 `STATE_TTL_DAYS` 天就清掉。

    ⚠️ **键仍然是裸 slug，不带日期**——match-reel.yml 的失败自愈步骤
    （probe 失败把 slug 从 state 摘掉那段）按裸 slug 查，改键格式会把那条
    路打哑（「SLUG 不在 state 里」恒真）。「同对手再交手」靠条目里的
    `date` 字段分辨，见 `dispatch_plan`。
    """
    if not STATE_PATH.is_file():
        return {"dispatched": {}}
    state = json.loads(STATE_PATH.read_text(encoding="utf-8"))
    cutoff = date.today() - timedelta(days=STATE_TTL_DAYS)
    # `blocked`（被别人的 probe 挡下的候选，缓存着探到的源片）跟 `dispatched` 同一个寿命；
    # 没有这一栏就不凭空加（state 文件不变，就不多一次提交）
    for part in ("dispatched", "blocked"):
        if part == "blocked" and part not in state:
            continue
        kept: dict = {}
        for slug, entry in (state.get(part) or {}).items():
            try:
                d = date.fromisoformat(str((entry or {}).get("date", "")))
            except (ValueError, AttributeError):
                print(f"[state] {slug} 的 date 读不出来，按过期清掉")
                continue
            if d >= cutoff:
                kept[slug] = entry
        state[part] = kept
    return state


def save_state(state: dict) -> None:
    STATE_PATH.parent.mkdir(parents=True, exist_ok=True)
    payload = json.dumps(state, ensure_ascii=False, indent=2)
    tmp = STATE_PATH.with_name(f".{STATE_PATH.name}.{os.getpid()}.tmp")
    tmp.write_text(payload, encoding="utf-8")
    os.replace(tmp, STATE_PATH)


def _same_match_day(a: str | None, b: str | None) -> bool:
    """两个比赛日算不算「同一场」的日期。±1 天算同一场——跨午夜的夜场在
    两个源/两次扫描里会落到相邻两天；真正的「同对手再交手」（换一站）至少
    隔好几天。读不出日期按「同一场」处置（宁可漏点一条，别重复点 run）。"""
    try:
        da = date.fromisoformat(str(a))
        db = date.fromisoformat(str(b))
    except ValueError:
        return True
    return abs((da - db).days) <= 1


def _already_specced(slug: str) -> Path | None:
    """人工会话可能已经做过这一场：正式 spec、pending 候车室、pending 草稿，
    任一存在就不用再 dispatch probe 备料。"""
    for p in (SPECS_DIR / f"{slug}.json",
              SPECS_DIR / "pending" / f"{slug}.json",
              SPECS_DIR / "pending" / f"{slug}.draft.json"):
        if p.is_file():
            return p
    return None


def _specced_surname_pairs() -> dict[frozenset[str], Path]:
    """扫一遍 `specs/reels/*.json`，从 `cover.matchup` 里认出「这两个姓已经
    有人做过」——**不按文件名**，按比赛双方的姓（不分先后）。

    ⚠️ **`_already_specced` 只按裸 slug（`slug_for(m)` 生成的
    `<home姓>-<away姓>`）比对，而人工 spec 的文件名几乎从不长这样**——
    这个仓库自己的命名习惯是赢家在前（不是 home/away 顺序），还常常带赛事
    轮次后缀（`-cincinnati-2026-sf` 这类）。2026-08-23 干跑就实测撞上了：
    `gauff-bejlek-cincinnati-2026-sf.json` 刚合并进 main，`--dry-run` 还是
    把「贝莱克 vs 高芙」报成一条全新候选（`slug_for` 拼出来的是
    `bejlek-gauff`，和真实文件名一个字都对不上）。`--apply` 真跑起来的话，
    这就是一次白白的重复 dispatch——而且不报错，看起来和「这是条新比赛」
    一模一样。

    所以再加一层**按姓的集合**去比对，姓来自 `cover.matchup[].name_en`
    ——`name` 那一栏是中文（"高芙"这种），`_surname()` 是按英文名的空格/
    缩写规则写的，拿中文喂它只会取整个中文名当"姓"，没用也不会错判，
    干脆只认 `name_en`。只扫 `specs/reels/`——`pending/` 那两处仍然靠
    `_already_specced` 的精确文件名，草稿本来就该按 orchestrator 自己
    生成的 slug 存放。
    """
    out: dict[frozenset[str], Path] = {}
    for p in sorted(SPECS_DIR.glob("*.json")):
        try:
            spec = json.loads(p.read_text(encoding="utf-8"))
        except (json.JSONDecodeError, OSError):
            continue
        matchup = (spec.get("cover") or {}).get("matchup") or []
        surnames = set()
        for m in matchup:
            if not isinstance(m, dict):
                continue
            sn = _surname(str(m.get("name_en") or "")).lower()
            if sn:
                surnames.add(sn)
        if len(surnames) == 2:
            out[frozenset(surnames)] = p
    return out


def enrich_slam_fields(cands: list[dict], *, lookup=None) -> None:
    """大满贯期间从官方 feed 补 round / court——就地改 cands，缺一个字段才查。

    来路：promote 闸要这两个字段，而 flashscore 不给、ESPN 对 runner 403，
    美网期间 49 份 pending 草稿 49/49 卡在「缺 court」。只对 `slam_feed.SLAM_FEEDS`
    认得的赛事查；查不到、feed 挂了都**出声继续**，不许把整班带崩。
    `TENNISLIVE_SLAM_FEED=0` 关掉（单元测试的 conftest 默认关，免得跑测试真去联网）。
    """
    import os
    if os.environ.get("TENNISLIVE_SLAM_FEED", "1") == "0":
        return
    look = lookup or slam_feed.lookup
    for c in cands:
        if c.get("round") and c.get("court"):
            continue
        if slam_feed.feed_for(c.get("event") or "") is None:
            continue
        try:
            res = look(c["event"], c["year"], _surname(c["home"]), _surname(c["away"]))
        except Exception as exc:  # 网络/形状——一场的失败不许拖死同批
            print(f"  [{c['slug']}] 官方 feed 补 round/court 失败：{type(exc).__name__}: {exc}")
            continue
        if not res:
            print(f"  [{c['slug']}] 官方 feed 里没找到这一场（{c['home']} vs {c['away']}），round/court 照旧空着")
            continue
        filled = []
        for key in ("round", "court"):
            if not c.get(key) and res.get(key):
                c[key] = res[key]
                filled.append(f"{key}={res[key]}")
        if res.get("duration"):
            c.setdefault("duration", res["duration"])
        print(f"  [{c['slug']}] 官方 feed 补上 {'、'.join(filled) or '（两项本来就有）'}"
              + (f"（{res.get('source')}）" if res.get("source") else ""))


def dispatch_plan(cands: list[dict], state: dict) -> list[dict]:
    """过滤已 dispatch 的和已有 spec 的，返回「真正要点 run」的那几条。

    去重键是 slug ＋ 比赛日期（state 条目里的 `date`）：同 slug 但日期差了
    不止一天，就是**同对手再交手**（或同姓撞 slug），不许被老条目永久压住
    ——老版本按裸 slug 永久去重，`date` 字段写了从来没读过。

    ⚠️ **按姓的集合再查一遍，不止查裸 slug。** `_already_specced` 只认
    orchestrator 自己生成的那个 slug（home 姓-away 姓），而人工/AI 会话
    起的文件名几乎从不长这样——赢家在前、常带赛事轮次后缀。裸 slug 查不到
    不等于真没人做过，`_specced_surname_pairs()` 从每条 spec 的
    `cover.matchup` 里认人，跟文件名怎么起无关。

    ⚠️ **这一层不比对日期**（`_specced_surname_pairs` 没有日期可比——spec
    本身不存这个字段）。风险是这两位球员真的**短期内又打了一场**会被误判
    成"已经做过"而漏掉——但这个风险比"重复 dispatch 同一场"小得多（同一
    对手短期内再碰头本来就罕见），而且和上面 `_same_match_day` 那句
    "读不出日期按同一场处置，宁可漏点一条，别重复点 run"是同一个偏向，
    不是这次新引入的判断。
    """
    done = state.get("dispatched", {})
    specced_pairs = _specced_surname_pairs()
    fresh = []
    for c in cands:
        entry = done.get(c["slug"])
        if entry is not None and _same_match_day(entry.get("date"), c.get("date")):
            continue
        spec = _already_specced(c["slug"])
        if spec is not None:
            print(f"  [{c['slug']}] 已有 spec（{spec}），人工大概已经做过，跳过")
            continue
        pair = frozenset({_surname(c.get("home", "")).lower(),
                          _surname(c.get("away", "")).lower()})
        by_pair = specced_pairs.get(pair) if len(pair) == 2 else None
        if by_pair is not None:
            print(f"  [{c['slug']}] 这两位选手已经有 spec（{by_pair}，"
                  "文件名不一样但是同一对球员），跳过")
            continue
        fresh.append(c)
    return fresh


def mark_dispatched(state: dict, dispatched: list[dict]) -> None:
    """记已 dispatch 的 slug，**并记一个不过期的「最近一次真的点过 run」**。

    ⚠️ `last_dispatch_at` 是给监控用的，不是给去重用的。为什么单独记：
    `dispatched` 里的条目 `STATE_TTL_DAYS` 天后会被 `load_state` 清掉，于是
    「从来没点过」和「点过但都过期了」在 state 上长得一模一样——而这两件事
    差着一整条产线。2026-08-25 量出来 orchestrate 定时跑了 330 趟、趟趟
    success，state 却始终是 `{"dispatched": {}}`：**它每一趟都成功地什么都
    没做，而没有任何东西能看见这件事**（`pipeline_health` 盯的是工作流绿不绿，
    而绿正是它坏掉的样子）。这个字段就是那个「看得见」。
    """
    STATE_PATH.parent.mkdir(parents=True, exist_ok=True)
    stamp = datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")
    if dispatched:
        state["last_dispatch_at"] = stamp
    for c in dispatched:
        entry = {
            "column": c["column"],
            "score": c["score"],
            # ⚠️ 记**比赛日期**不是 dispatch 日期——`dispatch_plan` 按它分辨
            # 「同一场」和「再交手」；记今天的话，跨午夜的场次下一班就对不上、
            # 同一场重复点 run。
            "date": c.get("date") or date.today().isoformat(),
            # 源片视频 id ＋ 点出去的时刻：下一班同一条源片换了个 slug（全名／缩写）
            # 也认得出是自己点过的（`_own_priors`），过了认领作废的钟就不再算
            "dispatched_at": stamp,
        }
        if c.get("video"):
            entry["video"] = c["video"]
        state.setdefault("dispatched", {})[c["slug"]] = entry
        (state.get("blocked") or {}).pop(c["slug"], None)
    STATE_PATH.write_text(json.dumps(state, ensure_ascii=False, indent=2),
                          encoding="utf-8")


def _workflow_for(column: str) -> str:
    # 赛场之上（reel）走 match-reel.yml。开球之前（preview）原来走**独立的**
    # preview-reel.yml（账号所有者 08-08 定），P3 批 4（2026-11-30，SUN-2026-105）
    # 解耦退场：preview 候选在 main() 的闸上**只报不 dispatch**（spec 还没自动
    # 生成），这张映射从来没有真派发过 preview——派发循环发的 inputs
    # （mode=probe/slug/url）本就是 match-reel 的形状，preview-reel 根本不认。
    # 故 preview 落点改指 match-reel.yml：将来真开自动 dispatch 时，先走
    # match-reel 的 probe 备料，再谈独立管线；preview-reel.yml 不再回来。
    return {"reel": "match-reel.yml", "preview": "match-reel.yml"}.get(
        column, "match-reel.yml")


def _report_rank_coverage(dig) -> None:
    """把「这一轮打分到底有没有排名这一维」打出来。

    ⚠️ **来路：排名整条取不到，而它一个字都不吭声。** 2026-08-25 量出来
    `sources/rankings.py` 走的 ESPN 接口 runner 和沙箱都 403，于是每个球员的
    `rank` 都是 `None`——而 `match_score()` 的热度分档（`top_rank<=10`/`<=30`）
    和爆冷判定（`w.rank - l.rank >= 30`）全靠它。**打分是瞎的，而候选列表照样
    打印得整整齐齐**，跟正常那天长得一模一样。

    `fetch_rankings` 失败时只有一句 `logger.warning`，而这条线上没人读日志——
    「只在成功时出声的检查，没法证明它真的看过」的又一个面。这一行是那个
    「看得见」：0% 就是在瞎打分，该当场知道。
    """
    # ⚠️ **这是仪器，不是闸**：喂进来什么形状都不许把编排器带崩
    #（和 `tools/pipeline_timing.py` 同一条——会让生产失败的埋点，
    # 下一个人一定会把它拆掉）。
    tot = hit = 0
    by: dict[str, list[int]] = {}
    matches = []
    for attr in ("results", "live", "schedule"):
        matches += list(getattr(dig, attr, None) or [])
    for m in matches:
        for p in list(getattr(m, "home", None) or []) + list(getattr(m, "away", None) or []):
            tot += 1
            tour = getattr(getattr(m, "tour", None), "value", "?")
            row = by.setdefault(tour, [0, 0])
            row[1] += 1
            if getattr(p, "rank", None) is not None:
                hit += 1
                row[0] += 1
    if not tot:
        return
    detail = "，".join(f"{k} {v[0]}/{v[1]}" for k, v in sorted(by.items()))
    print(f"[排名] 覆盖 {hit}/{tot} 名球员（{detail}）")
    if not hit:
        print("::warning::一个球员都没有排名——`match_score` 的热度分档和爆冷"
              "判定这一轮全是瞎的，候选顺序不可信。先查 sources/rankings.py。")


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    ap.add_argument("--apply", action="store_true",
                    help="真的 gh workflow run；不给就是干跑只打印")
    ap.add_argument("--max", type=int, default=DEFAULT_MAX,
                    help="单次最多点几条 run（无人值守防错一片，默认 %(default)s）")
    ap.add_argument("--column", choices=["reel", "preview"], default=None,
                    help="只看某一栏")
    ap.add_argument("--no-assemble", action="store_true",
                    help="dispatch probe 时不传 home/away，跳过工作流里的自动备料写草稿")
    args = ap.parse_args()

    dig = build_digest(_beijing_today())
    _report_rank_coverage(dig)
    cands = candidates(dig)
    if args.column:
        cands = [c for c in cands if c["column"] == args.column]
    state = load_state()
    fresh = dispatch_plan(cands, state)
    # 只给还没 dispatch 的补——已做过的那批 round/court 用不上了，2026-09-03
    # 干跑时 25 条全查是 50 次白花的请求（每班一次）。
    enrich_slam_fields(fresh)

    if not cands:
        print("今天没有过门槛的候选（≥250 单打、本比赛日、热度预筛、分 ≥38）。")
        return 0
    print(f"{len(cands)} 条候选（门槛之上），其中 {len(fresh)} 条还没 dispatch：")
    blocked = state.get("blocked") or {}
    for c in cands:
        mark = "→ 点 run" if c in fresh else "  （已做过）"
        if c in fresh and c["slug"] in blocked:
            mark = f"→ 复查（上一班被 {blocked[c['slug']].get('by')} 挡下）"
        print(f"  [{c['column']:8}] {c['score']:3}分  {c['slug']:30} "
              f"{c['home']} vs {c['away']}{mark}")

    if not args.apply:
        print("\n这是干跑。要真点 run 加 --apply。")
        return 0

    for c in fresh:
        if c["column"] != "reel":
            # 开球之前：没有单条集锦、spec 还没生成，先只报不 dispatch。
            print(f"  [{c['slug']}] 开球之前暂不自动 dispatch（spec 待生成）")
    reel_todo = [c for c in fresh if c["column"] == "reel"]
    if not reel_todo:
        print("没有新场次要 dispatch。")
        return 0

    import subprocess
    from concurrent.futures import ThreadPoolExecutor

    # **走 `find_highlight`，不要自己拼「搜一次然后挑一条」**——优先级链
    # （主路 YouTube → 备选 Tennis TV 免费短集锦）只有那一处实现，写两处必分叉，
    # 而分叉的样子是「手动跑说探到了，自动班次说没探到」。
    from detect_highlights import HighlightSourceError, find_highlight

    # ⚠️ **探测并行，dispatch 串行。** 探测是 IO 密集（yt-dlp 搜索 + Tennis TV
    # 翻页，一场可能几秒到十几秒），多场串行探测会线性累加，比赛时效性高的
    # 时候这就是延迟。并行探测把 N 场的探测时间压成「最慢那一场」。
    # dispatch 保持串行——gh workflow run 本身快（1~2 秒），而且要顺序写 state、
    # 顺序点 run，并行 dispatch 反而容易撞 concurrency 和 state 写入。
    blocked_before = json.dumps(state.get("blocked") or {}, sort_keys=True)

    def _probe(c: dict) -> tuple[dict, str | None, str, str]:
        hit = (state.get("blocked") or {}).get(c["slug"])
        if (isinstance(hit, dict) and hit.get("url")
                and _same_match_day(hit.get("date"), c.get("date"))):
            # 上一班探到了、被别人的 probe 挡下：源片不会变，只复查先例（几次 git 读），
            # 不再跑一遍 yt-dlp 搜索 ＋ vet
            print(f"  [{c['slug']}] 上一班被 `{hit.get('by')}` 挡下，复用那次探到的源片复查")
            return c, hit["url"], hit.get("via") or "cached", ""
        try:
            url, via = find_highlight(c["home"], c["away"], c["event"], c["year"])
            return c, url, via, ""
        except HighlightSourceError as exc:
            # 一场源站错误不许取消同批其他场次：探测仍然并行跑完，能做的照做；
            # 但错误也不能伪装成「没资源」，循环末返回非零让工作流告警。
            return c, None, "", str(exc)

    with ThreadPoolExecutor(max_workers=min(8, len(reel_todo))) as pool:
        results = list(pool.map(_probe, reel_todo))

    # ⚠️ **配额切片要排在「真的会 dispatch」的过滤之后**——老版本先切
    # `[:max]` 再逐条跳过探不到源的，探不到的白占配额，探得到的反而排不进。
    dispatchable: list[tuple[dict, str, str]] = []
    probe_errors: list[tuple[dict, str]] = []
    for c, url, via, error in results:
        if error:
            probe_errors.append((c, error))
            print(f"  [{c['slug']}] 资源探测故障：{error}")
            continue
        if not url:
            print(f"  [{c['slug']}] 集锦还没探到，跳过，下次再探")
            continue
        dispatchable.append((c, url, via))
    # 同一条源片别人已经 probe／认领过就不再点——**排在配额切片之前**，
    # 被去重掉的不许白占本班配额（和上面「探不到的不占配额」同一个道理）
    dispatchable = drop_already_probed(dispatchable, state=state)
    if json.dumps(state.get("blocked") or {}, sort_keys=True) != blocked_before:
        save_state(state)
    overflow = len(dispatchable) - args.max
    if overflow > 0:
        skipped = "、".join(c["slug"] for c, _u, _v in dispatchable[args.max:])
        print(f"  超出本班配额（--max {args.max}）的 {overflow} 条留给下一班：{skipped}")

    dispatched: list[dict] = []
    for c, url, via in dispatchable[: args.max]:
        wf = _workflow_for(c["column"])
        # 走了哪条路要进日志：短集锦是定长 2 分半的剪短版，和 YouTube 那批
        # 2~8 分钟的不是一回事，写 spec 的人要知道自己拿到的是哪一种。
        print(f"  [{c['slug']}] 源片走 {via}")
        cmd = ["gh", "workflow", "run", wf, "--ref", "main",
               "-f", "mode=probe", "-f", f"slug={c['slug']}", "-f", f"url={url}"]
        # home/away/event/year 传给 probe，触发工作流里的「自动备料写 spec 草稿」。
        # --no-assemble 就不传这几个，probe 只出缩略图墙不备料——手动控制开关。
        if not args.no_assemble:
            cmd += ["-f", f"home={c['home']}", "-f", f"away={c['away']}",
                    "-f", f"event={c['event']}", "-f", f"year={c['year']}",
                    "-f", f"round={c.get('round', '')}",
                    "-f", f"court={c.get('court', '')}",
                    "-f", f"home_country={c.get('home_country', '')}",
                    "-f", f"away_country={c.get('away_country', '')}"]
            if c.get("home_rank") is not None:
                cmd += ["-f", f"home_rank={c['home_rank']}"]
            if c.get("away_rank") is not None:
                cmd += ["-f", f"away_rank={c['away_rank']}"]
            cmd += ["-f", "received_at=" + datetime.now(timezone.utc).strftime(
                "%Y-%m-%dT%H:%M:%SZ")]
        print(f"[dispatch] {' '.join(cmd)}")
        subprocess.run(cmd, check=True, timeout=60)
        # ⚠️ **每条 dispatch 成功立即落盘**，不是循环完再记：第 N 条 gh 失败时
        # 前 N-1 条已经点出去了——攒到最后一次性记的话，一条失败就让之前全部
        # 失忆，下一班同一场 probe 重复点。state 提交回仓库仍在工作流末尾一次。
        dispatched.append(c)
        c["video"] = probe_claims.video_key(url)
        mark_dispatched(state, [c])
        # 备料不再在编排器本地跑——它没有 captions（probe 还没落库）。编排器
        # 只负责 dispatch probe 并把 home/away/event/year 传进去。
    print(f"已点 {len(dispatched)} 条 run 并记入 state。")
    if probe_errors:
        slugs = "、".join(c["slug"] for c, _ in probe_errors)
        print(f"资源探测故障共 {len(probe_errors)} 场（{slugs}）；"
              "其他场次已继续处理，本班返回失败以触发告警。")
        return 2
    return 0


if __name__ == "__main__":
    sys.exit(main())
