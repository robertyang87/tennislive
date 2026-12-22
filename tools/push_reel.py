#!/usr/bin/env python3
"""把竖版短片推到微信：成片链接 + 小红书标题文案（整段可复制）。

三件事是踩过坑之后定的：

- **复制页要在提交之前写，所以这个脚本分两段跑**。`--stage page` 只把
  `copy.html` 落进 outdir，由工作流的提交步骤带进仓库；`--stage push`（默认）
  才发微信。之前两件事挤在同一步里，而那一步排在提交**之后**——文件只存在于
  runner 的工作区，从来没被 commit 过，GitHub Pages 自然是 404
  （run 30342567879：推送步骤 success，链接打开 404）。**又一次「查信号不查产物」**

- **成片优先走 jsDelivr，超过 20 MB 只能回 raw**。`github.com/<repo>/raw/...`
  会 302 到 raw.githubusercontent.com，国内没有 CDN，下载慢——所以能走 jsDelivr
  就走。但 **jsDelivr 对单文件卡 20 MB**，超了直接
  `403 File size exceeded the configured limit of 20 MB`；1080×1920 / crf 18
  的七十秒成片是 35 MB，一次都过不去。`wait_for_images` 于是二十次探活全失败，
  整条推送被取消（run 30339377013）。**慢链接也比 403 强**，所以按文件大小选：
  ≤20 MB 用 jsDelivr，超了用 raw。别为了迁就 CDN 去压成片的画质
- **同一份文案只印一遍**。之前给推送加"可复制文案"时，正文印一遍、灰底复制块
  又印一遍，字符串断言全过，人一看整页才发现。所以正文只讲片子，
  文案只在复制块里出现一次

用法（两段，中间隔着工作流的 git commit）：

    python tools/push_reel.py --stage page --outdir output/2026-07-28/reel/… \\
        --matchup "锦织圭 vs 商竣程" --copy specs/reels/nishikori-shang.xhs.txt
    # …提交产物…
    python tools/push_reel.py --outdir output/2026-07-28/reel/… \\
        --matchup "锦织圭 vs 商竣程" --copy specs/reels/nishikori-shang.xhs.txt
"""

from __future__ import annotations

# design-tokens: enforced
import argparse
import html
import json
import os
import re
import sys
import time
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

import requests

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "src"))

# jsDelivr 的主机名只有一处出处（tennislive/cdn.py，默认 gcore 镜像，
# 可用 TENNISLIVE_JSDELIVR_HOST 覆盖）。这里不许再写死 cdn.jsdelivr.net——
# 那个入口在国内备案被撤销后一律绕境外，写死等于把镜像开关废掉一半：
# 海报/成片链接停在旧域名，而校验和钉版本早就按 .jsdelivr.net 认了，
# 分叉不报错，只是国内取图慢。
from tennislive.cdn import jsdelivr_base  # noqa: E402
from tennislive.publish.pushplus import push, write_receipt  # noqa: E402
from tennislive.render import push_style as ps  # noqa: E402
from tennislive.render.copy_title import copy_title, make_copy_title  # noqa: E402
from tennislive.render.hashtags import (  # noqa: E402
    MAX_HASHTAGS,
    hashtag_count,
    with_campaign_tags,
)
from tennislive.render.pushmsg import (  # noqa: E402
    _PAGES,
    XHS_BODY_MAX,
    PagesWatchdog,
    split_xhs,
    to_copy_page,
    trigger_pages_build,
)

REPO = os.environ.get("GITHUB_REPOSITORY", "robertyang87/tennislive")
# 日期从 outdir 里取（output/YYYY-MM-DD/...），别另传一个参数——两处日期
# 迟早会对不上，而目录名是产物自己的位置，不会说谎。
_DATE_IN_PATH = re.compile(r"/(\d{4})-(\d{2})-(\d{2})/")
BRANCH = os.environ.get("GITHUB_REF_NAME", "main")
# jsDelivr 的 /gh/ 单文件上限。超过就是 403，不是慢，是打不开。
JSDELIVR_MAX_BYTES = 20 * 1024 * 1024
# 标题**整句**的上限，单位是小红书字位（全角 1、半角 0.5）。标题是给人扫的，
# 不是给人读的——和「卡片上每条不超过 16 字」同一个道理。
TITLE_MAX = 20
# 末尾那一格自己还有个上限，比整句更紧：前面的日期和栏目已经占掉七个多字位。
SUMMARY_MAX = 13
# 小红书正文那一格的硬上限。超了**粘不进去**，复制页的按钮点了也没用。
# 不是编辑口味，是平台定的——要长就去提炼，别来改这个数。
# ⚠️ **出处在 `pushmsg.XHS_BODY_MAX`，这儿只是个别名。** 2026-09-15 之前这儿
# 自己写着一个 1000，而解说片那条线（走 `to_copy_page`）压根没有这道闸——
# 「一个数写两处必分叉」，而这次分叉的样子是**一条线拦得住、另一条线拦不住**。
BODY_MAX = XHS_BODY_MAX
# 封面海报的文件名，和 `build_match_reel.POSTER_NAME` 是同一个。推送正文的
# 第一屏就是它——**没有它的推送只有两个按钮，看不出这是谁打谁**。
POSTER_NAME = "poster.jpg"
STAT_CARD_NAME = "stat_card.jpg"


def released_video_url(outdir: Path) -> str:
    """成片如果大到进不了 git，它在 Release 上——链接记在 `render.json` 里。

    **git 有个 100 MiB 的服务端硬上限**，而账号所有者定的是「保证内容和画面
    质量，文件多大都没关系」「不要砍片长」。所以超过 95 MiB 的成片改传 GitHub
    Release 附件（单个 2 GB），工作流把链接写进 `render.json`，这儿优先读它。

    **不能靠「仓库里有没有这个 mp4」来判断走哪条路**：走了 Release 之后本地
    那份就删了，按文件大小算链接会直接 `FileNotFoundError`；而更坏的一种是
    算出一个 raw 链接发出去——那个路径上根本没有文件，微信里是个 404。
    """
    meta = outdir / "render.json"
    if not meta.is_file():
        return ""
    try:
        url = str(json.loads(meta.read_text(encoding="utf-8")).get("video_url") or "")
    except json.JSONDecodeError:
        return ""
    if url:
        print(f"[链接] 成片走 Release 附件：{url}")
    return url


def video_url(outdir: Path, name: str) -> str:
    """成片链接：够小走 jsDelivr（国内快），超 20 MB 回 raw，超 95 MiB 走 Release。"""
    released = released_video_url(outdir)
    if released:
        return released
    size = (outdir / name).stat().st_size
    path = f"{outdir.as_posix()}/{name}"
    if size <= JSDELIVR_MAX_BYTES:
        return f"{jsdelivr_base(REPO, asset_ref())}/{path}"
    print(f"[链接] 成片 {size / 1e6:.1f} MB 超过 jsDelivr 的 20 MB 上限，改用 raw")
    return f"https://raw.githubusercontent.com/{REPO}/{BRANCH}/{path}"


def copy_page_url(outdir: Path) -> str:
    """复制页由 GitHub Pages 提供——raw 和 jsDelivr 都按纯文本发 .html，
    点开是一屏源码，按钮和 JS 都不会生效。"""
    return f"{_PAGES}/{outdir.as_posix()}/copy.html"


def wait_for_copy_page(url: str, expect: str = "", *, attempts: int = 30,
                       delay: float = 20.0, timeout: int = 15) -> None:
    """等 Pages 把**这一版**的复制页发出来，等不到就别推。

    `expect` 传这一版的标题：**只查 200 是不够的**。这个 URL 上一版就存在，
    Pages 还没重新发布时照样立刻返回 200，于是探活一次就过、推送照发，
    人点开复制到的还是上一版的标题和正文（2026-07-28 就是这么翻的车）。
    「打得开」是信号，「内容是这一版」才是产物。

    提交完到 Pages 重新发布之间有一两分钟，所以要等；但**等不到就必须报错**，
    不能带着一个指向旧内容的按钮把消息发出去——微信那条消息发出去就收不回来了。

    **预算给足。** 原来是 12 次 × 15 秒 = 3 分钟，2026-07-29 王欣瑜那条就是这么
    黄的：十二次全 404、exit 1、微信一个字没发出去，而复制页在这一步放弃之后
    才发布出来（我在沙箱里探到 200，内容正是那一版）。**「等不到」和「没等够」
    长得一模一样**，而两边的代价完全不对称——多等几分钟只是让 runner 空转，
    等不够就是整条推送作废、六分钟的渲染白跑。现在 30 次 × 20 秒 = 10 分钟。
    上限 `min(30, …)` 也跟着提到 60，否则环境变量调不上去。
    """
    attempts = max(1, min(60, int(os.environ.get("TENNISLIVE_COPYPAGE_ATTEMPTS",
                                                 attempts))))
    delay = max(0.0, min(60.0, float(os.environ.get(
        "TENNISLIVE_COPYPAGE_RETRY_SECONDS", delay))))
    want = html.escape(expect.strip())
    last = ""
    # **先点一下部署，再开始探。** 工作流自己 commit + push 的复制页**不会**
    # 触发 Pages（`GITHUB_TOKEN` 推的 push 不创建 workflow run），不点的话
    # 这个循环注定探满全程——见 `trigger_pages_build` 里那张运行记录表。
    trigger_pages_build()
    # 2026-09-24：派出去的那趟部署自己卡在队里、占着并发锁不放，这个循环就会
    # 一直探到 job 超时。等够 6 分钟还没上线，就查一次队列、清掉卡死的那趟。
    watchdog = PagesWatchdog()
    for attempt in range(attempts):
        watchdog.tick()
        try:
            response = requests.get(url, timeout=timeout,
                                    headers={"Cache-Control": "no-cache"})
            if response.status_code != 200:
                last = f"HTTP {response.status_code}"
            elif want and want not in response.text:
                # **这一支就是那次翻车**：URL 上一版就存在，Pages 还没重新发布，
                # 200 立刻到手（日志「第 1 次探活拿到 200」），推送照发，
                # 人点开复制到的还是上一版的标题和正文。
                last = "打得开，但还是上一版的内容（Pages 尚未重新发布）"
            else:
                print(f"[复制页] 第 {attempt + 1} 次探活：已是这一版的内容")
                return
        except requests.RequestException as exc:  # 网络抖动也算没起来
            last = f"{type(exc).__name__}: {exc}"
        print(f"[复制页] 第 {attempt + 1}/{attempts} 次探活 {last}，{delay:.0f}s 后重试")
        if attempt + 1 < attempts:
            time.sleep(delay)
    raise SystemExit(
        f"复制页 {url} 没等到这一版（{last}）。两种可能：copy.html 没被提交进仓库"
        "（它必须由 --stage page 在提交步骤之前写出来），或者 Pages 迟迟没发布。"
    )


def wait_for_video(url: str, *, attempts: int = 8, delay: float = 15.0,
                   timeout: int = 20) -> None:
    """探一次成片链接，取不到就别推——那个 ▶ 按钮是这条推送的全部。

    **这条链接从来没有被校验过**，而且不是偶尔漏掉，是**一次都没有**：
    `pushplus.wait_for_images` 只校 `<img>` 和 **jsDelivr 域名**的 `<a>`
    （`jsdelivr_link_sources`），而成片超过 20 MB 就退回
    `raw.githubusercontent.com`——量过，仓库里十条成片 28~54 MB，**十条全超**。
    也就是说这个 `if` 分支在真实数据上从来没走到过 jsDelivr 那一支，
    校验对成片等于不存在。又一次「兜底出事的时候不吭声」。

    复制页那道闸取不到时只摘按钮、正文照发（`drop_dead_copy_button`），
    **这里不能那么办**：文案没了还有正文，片子没了这条推送就没有内容了。
    所以取不到就 exit 1，一个字都不发——这条工作流三分钟一轮，重跑不心疼。

    用 `Range: bytes=0-1023` 探：真文件回 206，缺文件回 404，而**只下 1 KB**，
    不用为了探活把 52 MB 拉一遍。
    """
    last = ""
    for attempt in range(max(1, attempts)):
        try:
            response = requests.get(url, timeout=timeout, stream=True,
                                    headers={"Range": "bytes=0-1023"})
            response.close()
            if response.status_code in (200, 206):
                print(f"[成片] 第 {attempt + 1} 次探活：链接可取")
                return
            last = f"HTTP {response.status_code}"
        except requests.RequestException as exc:
            last = f"{type(exc).__name__}: {exc}"
        print(f"[成片] 第 {attempt + 1}/{attempts} 次探活 {last}，{delay:.0f}s 后重试")
        if attempt + 1 < attempts:
            time.sleep(delay)
    raise SystemExit(
        f"成片链接 {url} 取不到（{last}）。多半是这一版还没进 main——"
        "先把渲染那条 PR 合进去再推。带着一个打不开的 ▶ 按钮发出去，"
        "微信那条消息收不回来。")


def wait_for_delivery(copy_url: str, title: str, video_url: str) -> None:
    """同时等复制页和成片；两道现有门禁都通过之后才允许发送。

    Pages 部署和 Release/CDN 可取是互不依赖的读取，固定只用两个 worker。
    保留各自的重试预算、标题比对和看门狗，不保存上一次探活的成功结果。
    退出时收束所有 worker；即使其中一个失败，也没有后台任务继续越过发送闸。
    """
    with ThreadPoolExecutor(max_workers=2, thread_name_prefix="reel-delivery") as pool:
        page = pool.submit(wait_for_copy_page, copy_url, title)
        video = pool.submit(wait_for_video, video_url)
        # 原先先查复制页：两者都失败时仍先报告复制页的原因。
        page.result()
        video.result()


def headline(outdir: Path, column: str, matchup: str, score: str = "",
             event: str = "", summary: str = "", date: str = "") -> str:
    """Reel copy titles follow the 20-character, no-whitespace publishing rule.

    Other columns keep their established generator until their independently
    reviewed title-policy migration lands. Rendering and film inputs are unchanged.
    """
    if column != "赛场之上":
        return _legacy_headline(outdir, column, matchup, score, event, summary, date)
    if date and not re.fullmatch(r"\d{4}-\d{2}-\d{2}", date):
        raise SystemExit(f"--date 要写成 YYYY-MM-DD，收到 {date!r}")
    if summary.strip():
        pair = summary
    else:
        pair = matchup.replace(" vs ", f" {score} ") if score and " vs " in matchup \
            else (f"{matchup} {score}".strip() if score else matchup)
        # Preserve set-score boundaries before removing whitespace.
        pair = re.sub(r"(?<=\d)\s+(?=\d+[-:])", "，", pair)
    return copy_title(pair)


def publication_title(outdir: Path, column: str, matchup: str = "", score: str = "",
                      summary: str = "", date: str = "", slug: str = "") -> str:
    """Final date+column+|+hook contract, separate from intermediate headlines."""
    from datetime import date as Date  # noqa: PLC0415

    if not date:
        found = _DATE_IN_PATH.search(f"/{outdir.as_posix()}/")
        if not found:
            raise SystemExit("最终发布标题缺少日期；请传 --date YYYY-MM-DD")
        date = "-".join(found.groups())
    try:
        when = Date.fromisoformat(date)
    except ValueError as exc:
        raise SystemExit(f"--date 要写成有效 YYYY-MM-DD，收到 {date!r}") from exc
    pair = summary if summary.strip() else (
        matchup.replace(" vs ", f" {score} ") if score and " vs " in matchup
        else (f"{matchup} {score}".strip() if score else matchup))
    return make_copy_title(f"{when.month}.{when.day}", column, pair, slug=slug)


def _legacy_headline(outdir: Path, column: str, matchup: str, score: str = "",
                     event: str = "", summary: str = "", date: str = "") -> str:
    """`7.28 赛场之上 | 华盛顿 ATP500 首轮 | 锦织圭 2:1 商竣程`。

    末尾那一格有两种写法，按这条片子哪种更说得清选：

    - **对阵 + 比分**（默认）。给了赛果就把「vs」换成比分——网球的写法本来就是
      赢家在前、比分居中，谁赢了不用再猜；没给赛果（比如赛前前瞻）就保留「vs」
    - **一句话概括赛果**（传 `summary`）。比分说不清的时候用，例如退赛、
      三盘大战里的某个转折、或者一条不以胜负为重点的片子

    两道字数闸门，超了直接报错，别让它悄悄溜出去：末尾那一格 `SUMMARY_MAX`，
    整句 `TITLE_MAX`（见 `_fits`）。**讲不完的不要硬塞进标题**——用 `--lead`
    放到正文第一行去详细概括，那儿有的是地方。
    """
    # **日期优先用显式给的那个。** 赛场之上的产物按日期分目录
    # （`output/2026-07-28/reel/…`），所以从路径里解得出来；而「赛后开麦」
    # 按 slug 存（`output/interviews/<slug>/`）——同一场采访哪天发都可能，
    # 目录里没有日期是**故意的**，不是漏了。缺日期就报错等于把这条线整个挡在
    # 门外，所以给一条显式的路：`--date`。
    if date:
        if not re.fullmatch(r"\d{4}-\d{2}-\d{2}", date):
            raise SystemExit(f"--date 要写成 YYYY-MM-DD，收到 {date!r}")
        found = re.match(r"(\d{4})-(\d{2})-(\d{2})", date)
    else:
        found = _DATE_IN_PATH.search(f"/{outdir.as_posix()}/")
    if not found:
        raise SystemExit(
            f"从 {outdir} 里取不到日期，目录该长成 output/YYYY-MM-DD/…；"
            "产物不按日期分目录的线（如 output/interviews/<slug>/）请显式传 --date")
    _, month, day = found.groups()
    if summary.strip():
        from tennislive.render.xiaohongshu import xhs_title_len  # noqa: PLC0415
        pair = summary.strip()
        # ⚠️ **量的是「字位」不是 `len()`**：全角 1、半角 0.5，和 `_fits` 那把尺
        # 一样。`SUMMARY_MAX` 上面那句注释写的就是字位（「日期和栏目已经占掉
        # 七个多字位」），而实现原来用 `len()`——两把尺不一致，代价是**半角的
        # 标题被按全角算，白白吃掉一半格子**：`Queen Wen is back` 十七个字符
        # 其实只占 8.5 个字位，渲出来比一句六个汉字的中文标题还短。
        # 2026-08-31 账号所有者点名标题要用 `Queen Wen is back !` 才咬到。
        # 放宽不会让标题变长——整句仍然卡在 `_fits` 的 20 字位上。
        if xhs_title_len(pair) > SUMMARY_MAX:
            raise SystemExit(
                f"标题末尾那句 {xhs_title_len(pair):g} 个字位，超过 {SUMMARY_MAX}："
                f"{pair}\n（全角 1、半角 0.5）\n"
                "标题是给人扫的，不是给人读的——提炼到一个最硬的事实上。"
            )
    else:
        pair = matchup.replace(" vs ", f" {score} ") if score and " vs " in matchup \
            else (f"{matchup} {score}".strip() if score else matchup)
    parts = [f"{int(month)}.{int(day)} {column}"]
    if event:
        parts.append(event)
    parts.append(pair)
    return _fits(" | ".join(parts))


def spec_of(copy_path: Path) -> dict:
    """`specs/reels/<slug>.xhs.txt` 旁边那份 `<slug>.json`。"""
    slug = copy_path.name.split(".")[0]
    spec = copy_path.parent / f"{slug}.json"
    if not spec.is_file():
        raise SystemExit(f"找不到 {spec}，取不到栏目名和推送元数据。要么放好 spec，"
                         "要么在命令行上把每一项都显式传齐")
    return json.loads(spec.read_text(encoding="utf-8"))


def pin_comment(spec: dict) -> str:
    """末屏那一问 → 发布后的置顶评论候选。

    **来路。** `docs/short-video-benchmark-strategy.md` 行动清单 B-2：末屏一问
    是这类短片换评论区的唯一抓手，而问出去之后没人接第一句，评论区就是冷的。
    发布 SOP 里本来就有「回复前 10 条有效评论」，这里把「第 0 条」也备好——
    复制页多一格「置顶评论」，发完顺手粘上去。

    抽取是机械的：**最后一个带旁白的段里，收尾处的连续问句串**。

    - 连抛两问整串都要（鹰眼那条本来就连抛两问，那是写稿的选择不是重复）；
    - 问句后面跟着的「评论区聊聊。」是邀请不是问题，不带——图文线的规矩
      本来就禁这类空话进正文，评论里同样多余；
    - **问句不在收尾就不算**（只认落在最后两句里的问句串）：中段的设问是
      行文，不是留给读者的那一问。「收尾要落在一问上」那条测试保证合规
      spec 都抽得到；抽不到的（老片、interview 线）返回空串，调用方要出声。
    """
    segs = [s for s in (spec.get("segments") or [])
            if str(s.get("narration") or "").strip()]
    if not segs:
        return ""
    text = str(segs[-1]["narration"]).strip()
    sents = [m.strip() for m in re.findall(r"[^。！？]+[。！？]?", text) if m.strip()]
    runs: list[list[str]] = []
    cur: list[str] = []
    for s in sents:
        if s.endswith("？"):
            cur.append(s)
        else:
            if cur:
                runs.append(cur)
            cur = []
    if cur:
        runs.append(cur)
    if not runs:
        return ""
    last = runs[-1]
    # 问句串的最后一问必须落在全文最后两句里（自己收尾，或后面只跟一句邀请）
    if last[-1] not in sents[-2:]:
        return ""
    return "".join(last)


# 推送元数据里能从 spec 自己算出来的那几项，命令行只作覆盖。
_META_FIELDS = ("matchup", "score", "event", "summary", "lead")

# `push` 块里除了上面那五项文案字段，还认一个开关。**它不进 `meta`**：
# meta 装的是「标题和正文里的字」，`auto` 说的是「合进 main 之后要不要自己发」，
# 两回事，混进去会跟着走 `resolve_meta` 的命令行覆盖循环。
_PUSH_FLAGS = ("auto",)


def push_is_auto(copy_path: Path) -> bool:
    """这条片子允不允许「合进 main 就自动发微信」。

    **默认是不允许**，要在 spec 的 `push` 块里写 `"auto": true` 显式认领——
    和 `mixed_fps` / `silent_source` / `rank: null` 一个形状：认领这一步把
    「想清楚了」和「凑合一下」分开。微信那条消息发出去收不回来，所以这个
    开关的默认方向只能是关。

    ⚠️ **写错类型要报错，不许悄悄当成假。** `"auto": "true"`（字符串）
    在 Python 里是真值，而 `is True` 判它是假——两种处理都说得通，但
    「悄悄不发」和「这条本来就没开」长得一模一样，又是一次不吭声的兜底。
    """
    block = (spec_of(copy_path).get("push") or {})
    if "auto" not in block:
        return False
    value = block["auto"]
    if not isinstance(value, bool):
        raise SystemExit(
            f"{copy_path.name.split('.')[0]} 的 push.auto 写成了 {value!r}——"
            "它只能是 true 或 false（JSON 的布尔量，不带引号）。\n"
            "写成字符串会被判成「没开」，而那和「本来就没开」长得一模一样。")
    return value


def _legacy_result(cover: dict, names: list) -> tuple[list, str] | None:
    """老写法的赛果：`cover.score` 是一整句「赢家 比分 输家」。

    斜切那两条已发布的片子（`eala-zheng` / `nishikori-shang`）没有
    `result` / `winner`，只有 `score: "伊埃拉 4-6 6-4 6-1 郑钦文"`——海报把
    这一整句原样印出来（`versus_poster._result_block` 的 `if not result` 那一支）。

    不认它的代价是**赛果反着说**：`versus.names` 是版式顺序（这条 spec 里是
    `["郑钦文", "伊埃拉"]`，输的那个在前），于是标题算出来是
    「郑钦文 vs 伊埃拉」——比分整个丢了，而且按这个栏目「赢家在前」的规矩，
    读起来是郑钦文赢了。**海报和标题在同一条推送里说反**，和
    `wang-samsonova` 那次是同一个毛病，只是从新字段换到了老字段。

    判据是「两个名字都在这句里」：找不到就返回 None 走原路，别硬猜。
    """
    legacy = str(cover.get("score") or "").strip()
    if len(names) < 2 or not all(n in legacy for n in names[:2]):
        return None
    first, second = sorted(names[:2], key=legacy.index)
    middle = legacy[legacy.index(first) + len(first):legacy.index(second)].strip()
    if not middle:
        return None
    return [first, second], middle


def push_meta(copy_path: Path) -> dict:
    """推送元数据的出处是 spec，不是命令行。

    **对阵和比分本来就在 spec 里**：海报的两个名字读 `cover.versus.names`，
    比分读 `cover.result`。而工作流一直让人在 `--matchup "黄泽林 vs 布鲁克斯比"
    --score "6-1 7-5"` 里把同样两件事再打一遍——`column_of` 那条注释讲的
    「栏目只有一个出处」，在这两项上一直没做。

    两处写的代价不是抽象的：**这个工作流的输入默认值是上一条片子的**
    （`伊埃拉 vs 郑钦文` / `郑钦文首轮出局`），漏传一项就会拿另一场球的
    标题把这条片子发出去，而微信那条消息发出去就收不回来。

    还有一层：复制页（`--stage page`）和微信正文（`--stage push`）现在分在
    两次 run 里跑，`wait_for_copy_page(expect=title)` 要求两次算出**同一句
    标题**。从 spec 读就必然相同；靠人两次都把同样的参数敲对，不必然。

    `summary` / `lead` 是这条片子的编辑决定，算不出来，写在 spec 的 `push`
    块里。缺了不报错——没有 `summary` 就退回「对阵 + 比分」，那是 `headline`
    本来就支持的写法。
    """
    spec = spec_of(copy_path)
    cover = spec.get("cover") or {}
    # **两个出处，`matchup` 优先。** 2026-08-04 起「赛场之上」一律 solo，
    # 而 solo 没有 `versus`——两个名字改挂在 `cover.matchup` 上（封面标题
    # 底下那行带国旗的赛果就是从它渲的）。
    #
    # ⚠️ 这一改**必须做**，不是顺手。CLAUDE.md 记着同一个坑：换成单人封面之后
    # 「solo 没有 versus 也没有 result，退路一空，标题当场变成 `8.2 赛场之上 | `」。
    # 现在 solo 有 result 了，可名字仍然只从 `versus.names` 取——**对阵会是空的，
    # 而且不报错**：有 `summary` 的时候 `headline` 根本不看 matchup，
    # 于是它会一直「正常」，直到哪条 spec 忘了写 summary 才现形。
    names = [str(n).strip() for n in
             ((cover.get("versus") or {}).get("names") or []) if str(n).strip()]
    if not names:
        names = [str(p.get("name", "")).strip()
                 for p in (cover.get("matchup") or [])
                 if str(p.get("name", "")).strip()]
        # `matchup` 是版式顺序，`winner` 才是赛果顺序——赢家排前面，
        # 否则标题会把输的那个写成赢家（wang-samsonova 那次的老账）。
        winner = str(cover.get("winner", "")).strip()
        if winner in names:
            names.sort(key=lambda n: n != winner)
    score = str(cover.get("result") or "").strip()
    winner = str(cover.get("winner") or "").strip()

    # **顺序按 `winner` 排，和海报同一个出处。**
    #
    # `versus.names` 是**版式顺序**（上格/下格），不是赛果顺序——海报的比分行
    # 读的是 `cover.winner`（`versus_poster.py:555`：`loser = 另一个名字`）。
    # 我第一版按 `names` 的顺序拼 matchup，于是 `wang-samsonova` 上两边打架：
    # names[0] 是王欣瑜，而 winner 是萨姆索诺娃——**海报说萨姆索诺娃赢，
    # 标题说王欣瑜赢**（`headline` 把比分插在两个名字中间，而这个栏目的规矩是
    # 「赢家在前」）。同一条推送里两种赛果，而消息发出去收不回来。
    #
    # 没有 `winner` 就只能按 names 排——但那时也没有 `result`（判据钉住了
    # 「有 result 就必须有 winner」），标题里是中性的「A vs B」，不声称谁赢。
    if winner and winner in names:
        loser = next((n for n in names if n != winner), "")
        names = [winner, loser] if loser else [winner]
    elif not score:
        names, score = _legacy_result(cover, names) or (names, score)

    meta = {
        "matchup": " vs ".join(names[:2]) if len(names) >= 2 else "",
        "score": score,
        "event": "",
        "summary": "",
        "lead": "",
    }
    block = spec.get("push") or {}
    if not isinstance(block, dict):
        raise SystemExit(f"{copy_path.parent}/{copy_path.name.split('.')[0]}.json "
                         "的 push 不是一个对象")
    # `_` 开头的是写给下一个人的备注（仓库里到处都是 `_why`），不是字段。
    # 认不出来的字段要报错：写成 `sumary` 悄悄不生效，标题就退回「对阵 + 比分」，
    # 而那和「这条片子本来就没写 summary」长得一模一样。
    unknown = ({k for k in block if not k.startswith("_")}
               - set(_META_FIELDS) - set(_PUSH_FLAGS))
    if unknown:
        raise SystemExit(f"spec 的 push 块里有认不出来的字段：{sorted(unknown)}\n"
                         f"只认这几项：{list(_META_FIELDS + _PUSH_FLAGS)}")
    # 开关不进 meta：`auto` 是「要不要自动发」，不是标题里的字。
    # 混进去会被 `resolve_meta` 当成一项文案去找同名的命令行参数。
    meta.update({k: str(v).strip() for k, v in block.items()
                 if not k.startswith("_") and k not in _PUSH_FLAGS})
    return meta


def resolve_meta(copy_path: Path, args) -> dict:
    """spec 打底，命令行覆盖，**覆盖了要出声**。

    命令行留着是为了临时改一句标题不用先改 spec 再提交。但它一旦生效，
    复制页那次和推送那次就可能算出不同的标题（两次 run 之间参数敲得不一样），
    `wait_for_copy_page` 会等一句永远不出现的话——所以每次覆盖都印出来，
    真出这事的时候日志里看得见是谁改的。
    """
    meta = push_meta(copy_path)
    for field in _META_FIELDS:
        value = str(getattr(args, field, "") or "").strip()
        if value and value != meta[field]:
            print(f"[元数据] --{field} 覆盖了 spec：「{meta[field]}」→「{value}」")
            meta[field] = value
    if not (meta["matchup"] or meta["summary"]):
        raise SystemExit(
            "标题末尾那一格是空的：spec 里既没有 cover.versus.names（对阵），"
            "也没有 push.summary（一句话概括）。补一个再推——"
            "不带对阵的标题让人看不出这是哪一场。")
    return meta


def column_of(copy_path: Path) -> str:
    """栏目名从 spec 的 `cover.eyebrow` 读，别在命令行上另写一遍。

    **原来这儿默认 `赛场之上`，而工作流一个字都没传**——于是休伊特那条
    「网球有故事」的片子，海报台头印着网球有故事，微信标题却写赛场之上。
    同一条推送里两个栏目名，而推送发出去就收不回来。

    这是「栏目决定封面模板」那条的另一半：**栏目只有一个出处**，海报和标题
    都从它来。读不到就报错——悄悄退回一个默认值，正是上面那个错本身。
    """
    doc = spec_of(copy_path)
    # 两条线把栏目名放在不同字段：赛场之上（`specs/reels/`）写 `cover.eyebrow`
    # ——海报台头就是从它渲的；赛后开麦（`specs/interviews/`）写顶层 `column`。
    # **在这儿收口，别让工作流各传一个 `--column`**：命令行上另写一遍，
    # 就是休伊特那次「海报印网球有故事、标题写赛场之上」的来路。
    eyebrow = (str((doc.get("cover") or {}).get("eyebrow", "")).strip()
               or str(doc.get("column", "")).strip())
    if not eyebrow:
        raise SystemExit(f"{copy_path} 对应的 spec 里既没有 cover.eyebrow "
                         "也没有 column——"
                         "海报台头印什么，标题就该写什么，这一个值两处共用")
    return eyebrow


def _fits(title: str) -> str:
    """标题**整句**不超过 20 个汉字，超了直接报错。

    账号所有者的原话：「标题控制在 20 个汉字内，言简意赅直达重点，精炼内容。
    讲不完的放到副标题，可以放到正文第一行，详细总结概括。」

    所以这里卡的是**整句**，不是末尾那一格——以前只卡 `summary` 的 20 字，
    前面还挂着日期、栏目、赛事轮次，加起来 25 个字位，通知栏里根本读不完。

    量的是**小红书的字位**（`xhs_title_len`：全角记 1，半角记 0.5），不是
    `len()`。「7.29 」五个半角只占 2.5 个字位，按 `len()` 算会白白吃掉两格。
    两处用同一把尺，标题才不会在这儿过、到小红书又超。

    讲不完的那半句交给 `--lead`——它就印在正文第一行，位置正好。
    """
    from tennislive.render.xiaohongshu import xhs_title_len  # noqa: PLC0415

    width = xhs_title_len(title)
    if width > TITLE_MAX:
        raise SystemExit(
            f"标题 {width:g} 个字位，超过 {TITLE_MAX}：{title}\n"
            f"（半角算半个字位；日期+栏目已经占掉 "
            f"{xhs_title_len(title.split(' | ')[0]) + 1.5:g} 个）\n"
            "标题只留最硬的那个结果，剩下的用 --lead 放到正文第一行去详细概括。")
    return title


def cut_at_tags(copy_text: str) -> str:
    """**文案到 tag 那一行为止，后面的一概不发。**

    账号所有者：「推送的正文复制文案里有不需要的东西，**tag 之后就不要了**」。

    `wong-brooksby.xhs.txt` 末尾挂着一段「素材来源（写给下一个人）」——写给
    仓库里的下一个人的备注，471 字，跟着正文一起进了微信推送和复制页。而复制页
    正是账号所有者往小红书粘贴的那个出口，等于把内部备忘发给读者。

    tag 行是小红书文案天然的结尾，判据不用另定：**最后一个 `#` 标签所在的行
    就是终点**。后面无论写了什么（素材来源、待办、分隔线），都是仓库的事。

    砍掉的**要打印出来**，不能默默吃掉——「兜底出事的时候不吭声」是这个仓库
    反复踩的那个坑。真有一天正文被误判砍掉，日志里看得见砍了什么。
    """
    lines = copy_text.splitlines()
    last = max((i for i, ln in enumerate(lines)
                if hashtag_count(ln)), default=-1)
    if last < 0 or not "\n".join(lines[last + 1:]).strip():
        return copy_text.strip()
    dropped = "\n".join(lines[last + 1:]).strip()
    head = dropped.splitlines()[0][:40]
    print(f"[文案] tag 之后还有 {len(dropped)} 字，不发：「{head}…」")
    return "\n".join(lines[:last + 1]).strip()


def copy_body_only(text: str, title: str) -> str:
    """Drop a standalone dated column headline; keep real opening paragraphs.

    ⭐ 也去掉**只是把标题再说一遍**的那一行（账号所有者 2026-09-25：「以后标题里有
    的内容，正文第一句话就不要写了，重复了」）。标题是「9.26 赛场之上 | 鲁德抢十
    扳回柏林旧账」，`.xhs.txt` 首行是「鲁德抢十扳回柏林旧账🎾」——原来只比整条标题，
    日期栏目前缀和表情一挡，永远对不上。现在按「`|` 后面那半截」去掉表情和标点
    比：**只删一字不差的重复**，带新内容的开头一个字都不动（那种由
    `spec_wording.title_echo_problem` 在 dry-run 管）。
    """
    lines = text.strip().splitlines()
    dated = re.compile(r"^(?:🎾\s*)?\d{1,2}[./月]\d{1,2}(?:日)?\s*(?:赛场之上|赛后开麦|网球有故事|vibetennis)\s*[|｜·丨]")
    tail = re.split(r"[|｜丨]", title)[-1]

    def bare(s: str) -> str:
        s = re.sub(r"[\U0001F000-\U0001FFFF\u2600-\u27BF]", "", s)
        return re.sub(r"[^\w]", "", s)

    while lines:
        first = lines[0].strip()
        if (not first or first == title.strip() or dated.match(first)
                or (bare(first) and bare(first) == bare(tail))):
            lines.pop(0)
        else:
            break
    return "\n".join(lines).strip()


def split_copy(copy_text: str) -> tuple[str, str]:
    """文案的第一行是标题，空一行之后是正文——和 `to_copy_page` 同一套切法。

    两处必须用同一套，否则推送里印的和复制页里复制到的会不是同一段。

    **正文卡在 `BODY_MAX` 字。** 账号所有者：「之前你给的那个文案里的正文
    超过了 1000 字，然后不能直接复制」——小红书那一格就是 1000 字上限，
    超了**粘不进去**，于是复制页那个按钮点了也没用，整条推送的出口等于没有。

    闸装在这儿是因为**两条路共用它**：推送正文印的和复制页里复制到的，
    切法必须是同一套（见上）。装一处，两边都拦得住。

    ⚠️ 这不是编辑口味，是平台的硬限制。真要长，办法是**提炼**不是放宽——
    见 `docs/post-match-interview-sources.md`「文案分两段」那节。

    ⚠️ **2026-08-15 起正文里不再有 AI 生成合成内容标识**（账号所有者：
    「以后不要出现这些东西」，见 `render.ai_disclosure` 顶上那段）。所以这
    1000 字**整个都是正文自己的**，不用再从里面扣 47 字。

    ⚠️ **2026-09-15 起实现搬进了 `pushmsg.split_xhs`，这儿只剩一层委托。**
    原因是这道闸当时只护着竖版短片这一条线：解说片走
    `cli.py` → `explainer_xiaohongshu()` → `to_copy_page()`，一道长度闸都不过，
    于是 `second-serve-clock` 带着 1118 字的正文发了出去。规矩是跨线的（同一个
    小红书账号、同一个 1000 字的格子），而闸是按线装的——收进四条线共用的那个
    出口才护得全。
    """
    return split_xhs(copy_text)


def asset_ref() -> str:
    """图片 URL 该钉在哪个 ref 上。

    ⚠️⚠️ **钉 commit，不能停在 `@main`——而这一处 2026-09-22 之前是漏的。**
    同一条片子重渲，海报和数据图的路径一模一样
    （`output/<date>/reel/<slug>/poster.jpg`），而**微信的图片缓存按路径算**：
    URL 停在 `@main` 的话，第二次、第三次推出去的还是第一次那张图，**而且不吭声**。

    `auto-push-reel.yml` 早就把 `TENNISLIVE_ASSET_REV: ${{ github.sha }}` 设上了，
    **而这两个函数写死的是 `BRANCH`**，于是变量设了等于没设。
    `bouzkova-kartal` 那条片子连推三次才量出来——三条消息里
    `[数据图] 带上这一屏：…tennislive@main/…`，而同一步的环境里
    `TENNISLIVE_ASSET_REV: 606db061b5…` 明明印在日志上。

    这正是本仓库反复记的「**一个数写两处必分叉**」：`pushplus._jsdelivr_delivery`
    读了这个变量，`push_reel` 这两处没读——**而分叉的样子是「配好了」**
    （yml 里有、注释里也写着为什么要有），只有把真发出去的 URL 抠出来才看得见。

    判据 `test_push_reel_asset_ref.py`。
    """
    return os.environ.get("TENNISLIVE_ASSET_REV") or BRANCH


def poster_url(outdir: Path, name: str = POSTER_NAME) -> str:
    """封面海报的图片链接。海报只有几百 KB，稳走 jsDelivr。"""
    return f"{jsdelivr_base(REPO, asset_ref())}/{outdir.as_posix()}/{name}"


def stat_card_omitted_for_film(copy_path: Path) -> bool:
    """本片是否已登记整张统计卡省略（所有者逐片批准）。

    登记与身份核验只有一份出处：`tools/stat_card_omission_gate.py`。
    spec 读不到、认领对不上，一律 False——回到「缺图拒发」的原闸，
    读不出来不许当成批了（fail-closed）。
    """
    try:
        sys.path.insert(0, str(Path(__file__).resolve().parent))
        import stat_card_omission_gate  # noqa: PLC0415

        return stat_card_omission_gate.omitted(spec_of(copy_path))
    except (Exception, SystemExit):  # noqa: BLE001 - 读不到就照原闸拒发，不放行
        return False


def stat_card_url(outdir: Path, name: str = STAT_CARD_NAME) -> str:
    """数据统计对照图的图片链接，和海报同一条 CDN 路径规则（同样只有几百 KB）。"""
    return f"{jsdelivr_base(REPO, asset_ref())}/{outdir.as_posix()}/{name}"


def build_html(video_url: str, copy_url: str, lead: str, copy_text: str,
               poster: str, column: str, *, stat_card: str = "") -> str:
    """推送正文，**版式照着知识解说那条推送**（账号所有者指定的参照）：

        白卡（顶上一条 #ff2442 红边）
          台头小药丸（栏目名）  →  大标题  →  「☝️ 标题，长按这一行即可复制」
          海报，**铺满整卡宽，左右不留白边**
          灰色「原图 ↗」（图没显示时的回退）
          「👇 正文全文如下，长按整段即可复制」
          正文（pre-wrap，一整段）
          ── 分隔线 ──
          ▶ 打开竖版成片
          分别复制标题 / 正文
          图片长按保存

    ⚠️ **样子不在这儿配**（2026-09-27 UI 评审 WP2）：药丸、标题、提示行、「原图 ↗」、
    视频按钮都从 `render/push_style.py` 的同一组函数出，颜色跟随系统 `design_tokens.LIGHT` / `DARK`
    ——和字卡那条推送（`knowledge_push_html_from_parts`）、复制页同一套。
    **只有卡底那颗红按钮是字面写在这儿的**，逐字节不动（账号所有者 2026-08-31
    「微信推送的红色按钮不要改了」），判据 `tests/test_push_visual.py` 拿真产出和
    金样逐字节比。

    两处和参照不同，都是这条线自己的教训：

    - **海报要铺满**。参照里那几张 slide 是 3:4 的卡片图，缩在 16px 内边距里
      正好；海报是这条片子的第一眼，账号所有者的原话是「海报要铺满全屏的」。
      所以白卡的 `padding` 拆开写——文字块各自带左右内边距，海报单独一行
      顶到卡边。用负 margin 抵消内边距在微信里不可靠，**结构上让它没有内边距**
    - **同一段只印一遍**。以前正文印一遍、灰底复制块又印一遍，字符串断言全过，
      人一看整页才发现。「分开复制」交给复制页——微信里放不了能点的 JS 按钮

    - ⚠️ **复制页打不开的时候，消息本身要留得住文案。** 正文本来就整段内联
      （「长按整段即可复制」），但**标题只活在那个按钮后面**——账号所有者反馈
      「文案标题和正文复制按钮打开失败 404」时，正文还在，标题没了。
      复制页走 `github.io`，那条链路**沙箱量不到**（这里探是 200），所以不能
      指望它一定通。现在大标题底下加一行「长按这一行即可复制」——**不另印一遍**
      （那是「同一段印两遍」那个老毛病），只是把已经在页面上的那一行标成出口

    ⚠️ **台头小药丸要跟着栏目走，而且不留默认值。** 它原来写死「赛场之上」，
    而这个工作流现在也发「开球之前」「网球有故事」——卡片会顶着别的栏目名，
    标题里写的却是对的，同一条推送两个栏目名。给个默认值等于把这个错留在原地
    不吭声，所以 `column` 是必传的，和 `column_of` 算出来的那一个值共用。

    **`stat_card` 是可选的一屏**（账号所有者 2026-08-12：「以后出视频的同时
    输出这个图，推微信时候也带上」）——`spec.stats` 显式认领字段才会渲出
    `stat_card.jpg`，没有这个字段的 spec（大多数存量片子）这一屏就不出现，
    退回原来的正文。放在正文之后、按钮之前：先讲故事，再给数据，不占开头
    第一屏（那是海报的位置）。`<img>` 走的是和海报一模一样的 jsDelivr URL
    规则，`prepare_image_delivery`/`wait_for_images` 通用扫描 `<img>` 标签，
    不用另外注册。
    """
    title, body = split_copy(copy_text)
    pad = "padding:0 16px"
    # **导语给空就不占那一行。** 详细概括现在写在文案正文的第一行（账号所有者的
    # 要求：标题精炼，讲不完的放正文第一行详细总结），导语再印一遍同样的意思
    # 就是「同一段印两遍」那个老毛病。
    lead_el = (f'<div style="{ps.LEAD}">{html.escape(lead.strip())}</div>'
               if lead.strip() else "")
    img = ""
    if poster:
        img = (ps.image(poster, html.escape(title), ps.POSTER_RATIO, rounded=False)
               + ps.original_link(poster, f";{pad}"))

    # 和海报一样铺满整卡宽（不留左右白边），但排在正文之后——先讲故事，
    # 再给数据，第一屏仍然留给海报。
    stat_card_el = ""
    if stat_card:
        stat_card_el = (
            ps.section_label("📊 数据统计对照", pad)
            + ps.image(stat_card, "数据统计对照图", ps.STAT_CARD_RATIO, rounded=False)
            + ps.original_link(stat_card, f";{pad}"))

    # ⚠️ 红按钮：这个函数和它产出的那一串**逐字节不动**，只给红按钮用。
    def btn(url: str, text: str, bg: str, fg: str = "#ffffff") -> str:  # token-exempt: 红按钮的白字，逐字节不动
        return (f'<a href="{url}" style="display:block;background-color:{bg};'
                f'color:{fg};text-align:center;text-decoration:none;'
                f'font-weight:bold;padding:13px 16px;border-radius:6px;'
                f'margin:0 0 7px">{text}</a>')

    red = btn(copy_url, "分别复制标题 / 正文", "#ff2442")  # token-exempt: 红按钮逐字节不动（2026-08-31）

    return f"""<div lang="zh-CN" class="tl-push" style="{ps.PAGE}">{ps.system_theme_style()}
<div style="{ps.card("18px 0 22px")}">
<div style="{pad}">{ps.pill(column)}
{ps.title_block(html.escape(title))}
{ps.title_hint()}</div>
{img}
<div style="{pad}">
{lead_el}
{ps.body_block(body)}
</div>
{stat_card_el}
<div style="{pad}">
<div style="{ps.DIVIDER}"></div>
{ps.video_button(video_url)}
{red}
{ps.foot()}
</div></div></div>"""


def prepare_copy(copy_path: Path, outdir: Path, *, column: str = "", date: str = "",
                 args=None) -> tuple[str, str, str]:
    """三个 stage 共用的那一段：文案收口、tag 上限、标题两道字数闸、正文去标题。

    返回 `(栏目, 标题, 去掉标题之后的正文)`；哪一道不过都是 SystemExit。

    ⚠️ **本地 `--dry-run` 调的也是这一个函数**（`reel_asset_gates.push_copy_check`）。
    原来 dry-run 自己拼标题，拿 `--outdir /tmp/dryrun` 调 `headline()`——那个目录
    里没有日期，于是**每一次**都撞上「取不到日期」的 SystemExit、退回占位标题，
    标题的两道字数闸在本地一次都没跑过，只有 runner 上的 `production_preflight`
    会拦（2026-09-27 返工取证：medvedev-royer 抄一份把 `push.summary` 写到
    26 字位，dry-run 退出 0，`--stage check` 退出 1）。本地和 runner 从此是同一段代码。
    """
    # **三个 stage 共用这一处读**：复制页（`--stage page`）和微信正文
    # （`--stage push`）必须是同一段字，否则推送里印的和复制页里粘到的对不上。
    # 所以收口也收在这儿，别在下游各切一次。
    copy_text = cut_at_tags(Path(copy_path).read_text(encoding="utf-8"))
    if not copy_text:
        raise SystemExit("文案是空的")
    # **正文里的 tag 最多五个**，和知识帖那条线共用同一个上限。
    # reel 的文案是手写的 spec，不像知识帖那样过 `limit_hashtags`，所以在这儿
    # 拦一道——**发出去就收不回来**，宁可在推送之前报错。
    tags = hashtag_count(copy_text)
    if tags > MAX_HASHTAGS:
        raise SystemExit(
            f"{copy_path} 里有 {tags} 个 tag，超过 {MAX_HASHTAGS} 个。\n"
            "删到五个以内再推——留最能被搜到的那几个（人名、赛事、账号）。")
    # 活动期必带的 tag 在**上限检查之后**补：手写超了照旧报错（那是写的人的事），
    # 没超的由这儿腾位置接上。复制页和微信正文都从这一段字出，spec 里手写的
    # `.xhs.txt` 不用逐条改。补成什么样打印出来，别默默改。
    # 栏目先定下来：有的栏目（vibetennis）不带活动 tag、另有必带 tag，见
    # `hashtags.COLUMN_REQUIRED_TAGS` / `CAMPAIGN_EXEMPT_COLUMNS`。
    column = column or column_of(Path(copy_path))
    before = copy_text
    copy_text = with_campaign_tags(copy_text, column=column)
    if copy_text != before:
        print(f"[文案] 活动/栏目 tag 已补齐：{copy_text.splitlines()[-1]}")

    # 格式化标题（`7.28 赛场之上 | 华盛顿 ATP500 首轮 | 锦织圭 2:1 商竣程`）
    # **就是这条帖子的标题**：微信通知栏、推送正文顶部、复制页那一格，三处同一句。
    # 标题单独复制；正文不再带一遍日期、栏目和标题。
    # **算一次，两处共用。** 标题走 column_of、药丸另取一个默认值，就又回到了
    # 「同一条推送里两个栏目名」——那正是 column_of 要修的那个错。
    # （`column` 已在上面补 tag 之前定好。）
    # 而对阵/比分/概括的出处是 **spec**，命令行只作覆盖（`resolve_meta`）：
    # 工作流那几个输入曾经挂着上一条片子的默认值，漏传一项就拿另一场球的
    # 标题发出去。
    meta = resolve_meta(Path(copy_path), args if args is not None else argparse.Namespace())
    if date and not re.fullmatch(r"\d{4}-\d{2}-\d{2}", date):
        raise SystemExit(f"--date 要写成 YYYY-MM-DD，收到 {date!r}")
    title = publication_title(outdir, column, meta["matchup"], meta["score"],
                              meta["summary"], date, Path(copy_path).name.split(".")[0])
    copy_text = copy_body_only(copy_text, title)
    if not copy_text:
        raise SystemExit("正文去掉标题后为空")
    return column, title, copy_text


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    ap.add_argument("--stage", choices=("check", "page", "push"), default="push",
                    help="page=只写复制页（须排在 git commit 之前）；push=发微信")
    ap.add_argument("--outdir", required=True, help="成片所在目录（仓库相对路径）")
    ap.add_argument("--video", default=None, help="成片文件名，默认取目录里唯一的 mp4")
    ap.add_argument("--column", default="",
                    help="栏目名。默认不传——从 spec 的 cover.eyebrow 读，"
                         "海报印的是哪个栏目，标题就写哪个")
    # 这五项默认从 spec 读（对阵和比分就是海报用的那两个值，见 `push_meta`），
    # 命令行只作临时覆盖。原来 `--matchup` 是必填，于是工作流给它挂了个
    # 上一条片子的默认值——漏传一次就拿另一场球的标题发出去。
    ap.add_argument("--matchup", default="",
                    help="对阵，如「锦织圭 vs 商竣程」。默认取 cover.versus.names")
    ap.add_argument("--score", default="",
                    help="赛果，赢家在前。默认取 cover.result")
    ap.add_argument("--event", default="", help="赛事与轮次，如「华盛顿 ATP500 首轮」")
    ap.add_argument("--summary", default="",
                    help="一句话概括赛果，给了就顶掉标题末尾的「对阵 + 比分」")
    ap.add_argument("--lead", default="", help="正文那一句")
    ap.add_argument("--copy", required=True, help="小红书文案文件")
    ap.add_argument("--date", default="",
                    help="标题里的日期 YYYY-MM-DD。产物按日期分目录的线不用传"
                         "（从路径解）；按 slug 存的线（output/interviews/…）必须传")
    ap.add_argument("--receipt-out", default="",
                    help="PushPlus 成功后把流水号写入这个 JSON（供发布账本落证）")
    ap.add_argument("--title-prefix", default="",
                    help="只给**发出去那条消息**的标题加个前缀（`pushplus-selftest` "
                         "的 C 路用它把一条真推送体标成自检）。⚠️ 探活和复制页比对"
                         "一律用**原标题**——加了前缀去比，`wait_for_copy_page` 会等"
                         "一句永远不出现的话。")
    args = ap.parse_args()

    outdir = Path(args.outdir)
    column, title, copy_text = prepare_copy(
        Path(args.copy), outdir, column=args.column, date=args.date, args=args)
    if args.stage == "check":
        print(f"[preflight] title/tags/copy pass: {title}")
        return 0
    copy_text = f"{title}\n\n{copy_text}"
    page = outdir / "copy.html"
    copy_url = copy_page_url(outdir)

    if args.stage == "page":
        # **它不依赖成片**，只依赖 spec 里的文案和标题——所以这一步可以（而且
        # 应该）排在渲染**之前**跑并当场提交：Pages 的发布就和七分钟的渲染
        # 并行了。原来它排在渲染之后，提交完 Pages 才开始发布，推送那一步于是
        # 原地探 404 探掉四分钟（run 30624808733：连续 12 次 404，第 13 次才中）。
        #
        # 置顶评论两种情况都要出声：默默空着的话，「这条没有末屏一问」和
        # 「抽取坏了」长得一模一样。
        pin = pin_comment(spec_of(Path(args.copy)))
        if pin:
            print(f"[置顶评论] 已抽出末屏一问：{pin}")
        else:
            print("[置顶评论] spec 里没抽到收尾问句，复制页不带置顶评论")
        page.parent.mkdir(parents=True, exist_ok=True)
        page.write_text(to_copy_page(copy_text, pinned_comment=pin or None),
                        encoding="utf-8")
        print(f"已写复制页：{page}（{len(copy_text)} 字）\n  发布后是 {copy_url}\n"
              "  这一步必须排在 git commit 之前，否则它进不了仓库。")
        return 0

    # Message-only corrections keep the original QC/spec/video immutable.
    # Their own exact delivery identity must be durably reserved before any POST.
    revision = None
    revision_repo = Path.cwd()
    from publication_revision import claim_post, has_revision, resolve as resolve_revision
    if has_revision(revision_repo, outdir):
        from auto_push_gate import validate_qc
        run_url = (f"{os.environ.get('GITHUB_SERVER_URL', 'https://github.com')}/"
                   f"{os.environ.get('GITHUB_REPOSITORY', '')}/actions/runs/"
                   f"{os.environ.get('GITHUB_RUN_ID', '')}")
        if (not os.environ.get("GITHUB_RUN_ID") or not os.environ.get("GITHUB_REPOSITORY")
                or not os.environ.get("RUNNER_TEMP")):
            raise SystemExit("消息修订只能由已预占的原生发布工作流发送")
        film_hash = validate_qc(revision_repo, outdir.name, outdir)
        revision = resolve_revision(revision_repo, outdir.name, outdir, film_hash,
                                    phase="send", run_url=run_url)
        canonical = prepare_copy(revision_repo / "specs/reels" / f"{outdir.name}.xhs.txt", outdir)
        if ((column, title, copy_text) != (canonical[0], canonical[1],
                                          f"{canonical[1]}\n\n{canonical[2]}")
                or args.lead or args.title_prefix
                or Path(args.copy).resolve() != (revision_repo / "specs/reels" / f"{outdir.name}.xhs.txt").resolve()):
            raise SystemExit("消息修订不允许临时覆盖已经绑定的标题、正文或导语")
    # A verified message-only revision keeps the already published immutable
    # film; resolve_revision/validate_qc above must succeed before this exception.
    if revision is None:
        from voice_quality_gate import VoiceQualityError, require_publish
        try:
            require_publish(outdir)
        except VoiceQualityError as exc:
            raise SystemExit(f"waiting_voice_quality_review: {exc}") from exc
    stat_name = revision.stat_card_name if revision else STAT_CARD_NAME

    # 走了 Release 的片子**不在仓库里**，所以先问 render.json 再找文件。
    released = released_video_url(outdir)
    name = args.video
    if not name and not released:
        mp4s = sorted(p.name for p in outdir.glob("*.mp4"))
        if len(mp4s) != 1:
            raise SystemExit(f"{outdir} 里有 {len(mp4s)} 个 mp4，用 --video 指明是哪个")
        name = mp4s[0]
    if not released and not (outdir / str(name)).is_file():
        raise SystemExit(f"找不到成片 {outdir / str(name)}")
    if not page.is_file():
        raise SystemExit(f"{page} 不在——先跑一次 --stage page，且要排在提交之前")

    url = released or video_url(outdir, str(name))
    # 海报没进仓库就别硬塞一个链接进去——那就是「推送正文里的每个链接，
    # 指向的文件都必须在推送之前进仓库」那条踩过两次的规矩。缺了就退回无图版，
    # 并且**说出来**，别让它悄悄少一屏。
    poster = ""
    if (outdir / POSTER_NAME).is_file():
        poster = poster_url(outdir)
    else:
        print(f"[封面] {outdir / POSTER_NAME} 不在，这次推送没有海报那一屏")
    # 账号所有者 2026-08-25 定：赛场之上的微信推送必须带全场技术统计图。
    # 这道闸放在真正发送之前，查产物而不是查 spec：即使上游误删了 `stats`
    # 字段，也不能让一条缺数据图的消息静默发出去。其他栏目仍按原规则可选。
    if column == "赛场之上" and not (outdir / stat_name).is_file():
        # 整张统计卡的单片省略（所有者逐片批准，登记在
        # stat_card_omission_gate）：只有登记里那一部片、身份逐字相符时，
        # 缺这张图才不拒发；其余任何片子照旧拒发。
        if stat_card_omitted_for_film(Path(args.copy)):
            print("[数据图] 本片已登记整张统计卡省略（所有者单片批准），"
                  "这次推送不带数据图")
        else:
            raise SystemExit(
                f"赛场之上推微信必须带全场技术统计图：缺少 "
                f"{outdir / stat_name}。补齐 spec.stats 和双方头像、重新 render 后再推。"
            )
    # 非赛场之上栏目仍是可选的一屏；有文件就带上。
    stat_card = ""
    if (outdir / stat_name).is_file():
        stat_card = stat_card_url(outdir, stat_name)
        print(f"[数据图] 带上这一屏：{stat_card}")
    body = build_html(url, copy_url, args.lead, copy_text, poster,
                      column=column, stat_card=stat_card)
    # 本地缺统计图或文案超限先报错，别先空等部署；发送仍必须等两道远端闸全过。
    wait_for_delivery(copy_url, title, url)
    # ⚠️ 前缀**只作用在这一处**。`wait_for_delivery(copy_url, title, url)` 和
    # 复制页里印的都是裸 `title`——前缀混进去就是「等一句永远不出现的话」。
    if revision:
        # Recheck after Pages/CDN waits: no changed bytes may borrow the reservation.
        resolve_revision(revision_repo, outdir.name, outdir, film_hash,
                         phase="send", run_url=run_url)
        claim_post(revision, run_url, Path(os.environ["RUNNER_TEMP"]))
    else:
        # Revalidate after network waits: byte identity may have changed while
        # Pages/CDN deployed. This still performs no synthesis or approval.
        try:
            require_publish(outdir)
        except VoiceQualityError as exc:
            raise SystemExit(f"waiting_voice_quality_review: {exc}") from exc
    receipt = push(f"{args.title_prefix}{title}", body, asset_dir=outdir)
    if args.receipt_out:
        # 流水号和消息网页一起落：「记下已推送」那一步把它写进 pushed.json，
        # 会话推完照着 `tools/push_link.py` 把网页链接发进对话。
        receipt_path = write_receipt(args.receipt_out, receipt)
        print(f"[PushPlus] 流水号凭据已写入：{receipt_path}")
    # ⚠️ 印的是**正文**的字数，不是 copy_text 的长度——后者含标题和那行空行，
    # 比正文多二十几字。而受 1000 字硬限制（`split_copy` 的 `BODY_MAX`）的只有
    # 正文；印 copy_text 的长度会得到一个「1004 字」这样跨过上限的数，读日志的
    # 人会以为那道闸漏了，而它量的根本是另一个量纲。走到这儿说明 `build_html`
    # 里那次 `split_copy` 已经放行过，这里再切一次不会抛。
    # ⚠️ 别叫 `body`——上面几行那个 `body` 是推送的 HTML，两个只差一层意思的
    # 名字挨在一起，改的人迟早会拿错一个。
    _, caption_body = split_copy(copy_text)
    print(f"已推送：{title}\n  成片 {url}\n  复制页 {copy_url}\n"
          f"  正文 {len(caption_body)}/{BODY_MAX} 字")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
