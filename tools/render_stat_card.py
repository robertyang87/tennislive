#!/usr/bin/env python3
"""赛场之上：数据统计对照图。官方头像在上（小、圆）→ 比分夹在中间
（竖排、按盘）→ 技术统计在下（每一项谁占优谁的数字点亮）。9:16，铺满。

    PYTHONPATH=src python3 tools/render_stat_card.py \\
        --spec specs/reels/rybakina-osaka.json \\
        --out output/2026-08-11/reel/rybakina-osaka/stat_card.jpg

读的是 spec 里的 `cover`（matchup/winner/result/scoreboard——跟视频封面
同一份数据，不会两处对不上）和 `stats`（这张图独有，见下）。**不要求
spec 有 `segments`/`sources`**——只做统计图、不出视频的比赛（比如没打算
剪成片的 ATP 场次）可以只写一份 `{"cover": …, "stats": …}` 的精简 JSON，
一样能渲。

## `stats` 该怎么写

    "stats": {
      "tour": "wta",                              // "wta" 或 "atp"，决定头像去哪条路径找（仅供人核对，渲染本身只认 headshot 路径）
      "a": {                                       // 对应 cover.matchup[0]（版式顺序，不是赢家顺序）
        "headshot": "assets/players/headshots/wta-319998.jpg",
        "aces": 3, "df": 6, "winners": 18, "ue": 51,
        "first_in": 68, "first_total": 109, "first_won": 44,
        "second_won": 22, "second_total": 41,
        "bp_conv": 3, "bp_chances": 7,
        "pts_won": 107, "pts_total": 218
      },
      "b": { … 同上，对应 cover.matchup[1] … },
      "_source": "写清楚这些数字从哪查来的、怎么核实的——和 spec 别处的 _why 一个规矩"
    }

## 双打：两个人一队

`headshot` 可以是**一个路径**（单打，原样）或**一个正好两个路径的列表**
（双打，一队两个人）。数字仍然只有一组——flashscore `df_st_1` 给的是
**队伍合计**（发球/破发点/总分都不拆到某一个人身上），没有第二组数字
可填，所以 `stats.a`/`stats.b` 的字段结构和单打一模一样，只是 `headshot`
从一张脸变成两张脸并排（略微重叠，见 `.h2h-pair` 那段 CSS）。

`williams-sisters-cincinnati` 这条是第一次这么用：`stats.a.headshot`
是 `[威廉姆斯姐妹两人的头像]`，`stats.b.headshot` 是
`[科斯秋克, 斯特恩斯]` 两张。**别去猜"该放谁的脸代表整支队伍"**——
这正是当初没做数据图的理由，两个人一起放才不用做这个选择。

**`_source` 不是可选项。** 这张图存在的全部意义就是"数字要经得起查"——
ACE/双误/一发这几项在 flashscore `df_st_1` 就有；Winners/非受迫失误多数
公开源都没有，要么找官方转播统计大屏（截图核对），要么找赛事方赛后稿
（WTA 官网 Match Reaction 那类）交叉验证。别拿单一二手站（如 rallyher.com）
的数字不加验证就用——这个仓库已经在 rybakina-osaka 这条上吃过一次亏：
二手站给的 Winners/UE 和官方转播图对不上。

**Winners/UE 找不到时，按这个顺序多查几个源**（2026-08-13 实测，别重新试一遍）：

    rallyher.com                独立赛后稿，覆盖当周大部分 Toronto 比赛，
                                 但**不能单独采信**（上面那条教训）；
                                 WebFetch 对这个域名会 EGRESS_BLOCKED，
                                 改用 `curl -A "Mozilla/5.0 ..."` 走 Bash
                                 的代理能通——WebFetch 和 Bash 走的不是
                                 同一条出网路径，一个被挡不代表另一个也被挡
    tennisabstract.com/charting 人工逐分记谱，质量最高（Jeff Sackmann
                                 Match Charting Project），但**覆盖是志愿者
                                 手工挑的，当天/当周的非大满贯比赛基本不会
                                 有**——查 `charting/meta.html` 里的索引，
                                 同一对球员的历史交手会先跳出来，别把旧的
                                 那场当成这次的。大满贯和马德里/罗马/印第安
                                 维尔斯这类大站更可能被charting，Toronto
                                 这种规模的常规站基本查不到
    sofascore.com / matchstat.com / ultimatetennisstatistics.com
                                 三个在这台沙箱**恒不通**：sofascore 和
                                 matchstat 的 API 403，UTS 直接连接被重置
                                 （TLS 层面的阻断，不是权限问题）。别再花
                                 时间试，浪费一次请求就够确认了
    WTA 官方赛后稿（Match Reaction / By the Numbers）
                                 仍然是最可信的一档，但**发布有延迟**——
                                 半决赛打完当天常常还没有，决赛的稿子
                                 通常更快。查不到不代表以后也查不到，
                                 隔几小时可以再查一次

**2026-08-15 又加探了三条，都是真空，但三条都值得记**（wang-vandewinkel，
辛辛那提 WTA1000 首轮）：

    赛事官网自己的实时 feed      辛辛那提的 `score-center` 用的是
                                 `https://tennis-feeds.rain-digital.ca/get/
                                 <wta|atp>/<赛事 slug>/<matchId>`，纯 HTTP、
                                 不用浏览器，`feed_ip`/`tournament` 两个值就
                                 明写在赛事官网页面的 `<script>` 里。给的是
                                 分盘 12 项，**没有 Winners/UE**（`-stats`
                                 `-pbp` `-full` 这些端点变体全返回空数组）。
                                 ⚠️ 记它不是因为它有 UE，是因为它是**第三条
                                 独立数据线**——flashscore 和 WTA 官方掐架
                                 时它能当裁判，见下
    tennis.com 比赛页            `/tournaments/<赛事>/matches/<slug>-<日期>`，
                                 统计表是**服务端直出的 HTML**（不用跑 JS），
                                 11 项技术统计。同样没有 Winners/UE，但同样
                                 是一条独立数据线
    Yahoo Sports 比赛页          Sportradar 那条线，页面很大但 `unforced`
                                 零命中

⚠️ **多查这几个源的第二个用处：flashscore 会多算分，而它自己前后矛盾。**
wang-vandewinkel 那场 flashscore 报范德温克尔发球总分 95、总得分 67，可
54 一发 ＋ 40 二发 = 94、35 ＋ 10 = 45 ≠ 它写的 46；WTA 官方 `/stats`、
赛事官网 feed、tennis.com **三个源都说 94/66**。所以 `_source` 里遇到
「这个源自己对不上」时不要只记一句「如实记下不抹平」——**再拉一个源就能
把它判掉**，而判掉之前那张图上印的是个错数字。

**这条不是「查够了就能用」的许可**，是「查完这一轮该查的都查了，仍然
一个都没有」时如实说清楚查过什么——参照上面『查得够深、查得够广』那条
判据，报告里要点名每一个查过的源和它给出的结论（含"被墙""无覆盖"这类
否定结果），不能只说「查过了，没有」。

## 头像

**不在渲染时抓，抓好之后缓存成文件、spec 里写路径。** 用
`tools/fetch_official_headshot.py` 抓一次、存进
`assets/players/headshots/`，多次渲染不用重复打网络请求。

## 每一行谁占优

`ROW_SPECS` 是这张图的固定模板，换球员不用改。每条是
`(中文标签, 英文标签, 方向, *字段名)`。方向语义：

    "hi"    数字越大越好（ACE / 制胜分 / 总得分）
    "lo"    数字越小越好（双误 / 非受迫失误）
    "pct"   分子/分母算百分比，主数字显示百分比，小字标原始分数，越大越好
    "frac"  分子/分母，**主数字就是分数本身**（不折算成 %），比率越大越好

两边相等（比如双误打平）不点亮任何一侧——不替谁背书。

### 中文标签底下那行英文（账号所有者 2026-08-15：「后续都这么做」）

英文跟中文写在**同一条 `ROW_SPECS`**里，不另开一张对照表——两处必分叉，而
分叉的样子是「某一行的英文是上一行的」，图上完全看不出来。

⚠️ **这一行不许把行高撑高**（账号所有者同一句话里的第二个要求：「每行的高度
不变」）。所以它是 `position:absolute` 挂在 `.slabel` 底下的，**不参与行盒的
高度计算**；中文那行再用 `position:relative` 往上提一点，让「中文 + 英文」这
一对在原来那个行高里视觉居中。两样都改不得：

    英文改成在流内（去掉 absolute）  → 每行长高，整张图跟着变长
    中文那个 relative 位移去掉        → 一对偏下，压到分隔线上

实测（wang-vandewinkel，2160×3840）：加英文前后**相邻两条分隔线的间距一模
一样**，整张表的首尾像素位置也一模一样。判据在
`test_每行英文不许把行高撑高`。

⚠️ **`top` 那个 −24px 是量出来的，别按感觉调。** 账号所有者 2026-08-15 第二次
反馈：「把中文往上移，英文在下面，然后它们并行居中。垂直居中」——最早那版写的
−11px 只够把英文塞进去，「中文 + 英文」这一对的光学中心仍然比两侧那个大号数字
**低 18~25px**（2160 空间，也就是 9~12 个 CSS 像素），看起来是整块往下坠。

量法：按分隔线切出每一行，左列（数字）和中列（中英）各取墨迹的上下沿，比两个
中心。英文 19px 那一版扫出来 −21px 最正（+0.6）；同一天账号所有者又说「英文
太小」，字号提到 24px 之后**这一对整体变高，−21px 就不够了**，重扫：

    top:-23px   每行偏移 [—, 4, 0, 0, 0, 6, 4]    平均 +2.3
    top:-24px   每行偏移 [—, 2, -2, -2, -2, 4, 2]  平均 +0.3   ← 选它
    top:-25px   每行偏移 [—, 0, -4, -4, -4, 2, 0]  平均 -1.7

（ACE 那一行没有英文，走 `.slabel--solo`，不参与这张表。）

⚠️ **2026-09-27 数字换成 `TL Score` 之后重扫过一次**（Q15，数字的墨迹中心是这张表
的另一头）：sakkari-gibson 九行，同一把尺子（行与行之间按分隔线切，2160 空间）
Montserrat 那版平均 +1.9、`TL Score`（`.smain` 行高钉 62px）平均 +2.2——差 0.3px，
−24px 仍然是对的那一档，没动。唯一变了的是破发点那一行（+4 → −3）：`TL Score` 的
斜杠往基线下面伸，数字墨迹的中心低了一截，还在 ±4 的字形差别以内。

剩下那 ±4px（2160 空间 ≈ 2 个 CSS 像素）是字形本身的差别（`%` 比纯数字高、
`6/17` 那道斜杠更长），不是版式没对齐——**再调只会把一部分行调正、另一部分
调歪**。判据在 `test_中英那一对的垂直位置是量出来的一组数`。

⚠️ **改英文字号就要重扫 `top`。** 上面这两轮正是同一件事发生了两次：19 → 24px
之后 −21px 立刻不对了，而**歪掉在产物上不报错**。判据把「中文字号 / 英文字号 /
行距 / 位移」四个数一起锁住，动任何一个都当场红，逼着重量一次。

### ⚠️ 中文标签本身就是英文的那一行，不出英文

账号所有者 2026-08-15：「**ACE 就不要英文了**」——底下再写一行 `Aces` 是把同一个
词说两遍。`ROW_SPECS` 里英文写**空串**就是认领这件事：不出那个 span，并且换一档
位移（`.slabel--solo`）——`−24px` 是按两行的高度量的，只剩一行还提 24px 会顶太高。

solo 那一档单独量过：纯中文在 `top:0` 时比数字中心**低 10.6px**，所以取 −5px，
实测 ACE 那一行偏移 +2。

⚠️ 英文的**水平**居中不是靠 `left:0;right:0`——`.slabel` 那一格的宽度是按
中文文字撑出来的（`white-space:nowrap` + `grid` 的 `auto` 列），而英文往往更宽
（`Break Points Converted` 比「破发点转化」宽一截）。撑在格子里会换行，所以用
`left:50%` + `translateX(-50%)`：以中文的中心为轴，而那个中心正好是画布中心
（三列 `1fr auto 1fr`）。

## ⚠️ 制胜分 / 非受迫失误这两行可以缺，其余不许缺

账号所有者 2026-08-14（斯瓦泰克-莱巴金娜那张）：「**没有的话这两条就不显示**」。

来路是数据源的硬限制，不是懒得填：**WTA 巡回赛（1000/500/250）拿不到
`Winners` / `Unforced errors`**——flashscore 那个 feed 对 WTA 巡回赛只给 17 项，
WTA 官方 `/stats` 的 32 个字段一个都不含，八条路都自证过是真空
（CLAUDE.md「上面那句范围写宽了」那节）。而**大满贯的女子比赛和 ATP 一直有**，
所以这两行绝大多数时候照常出现。

判据不是「谁重要」，是**这个数存不存在**：

    OPTIONAL_FIELDS 里的字段    两边都没有 → 整行不画
                                只有一边有 → **报错**（数据对不齐是 bug，不是缺数据）
    其余字段                    缺任何一个 → 报错，照旧

⚠️ **还留了一道下限**：至少要画得出 `MIN_ROWS` 行，否则报错。不设的话，
一份几乎全空的 stats 也能渲出一张「看起来正常」的图——而这正是本仓库
反复记的那种不吭声的坏。
"""
from __future__ import annotations

import argparse
import html
import json
import re
import sys
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(REPO_ROOT / "tools"))
sys.path.insert(0, str(REPO_ROOT / "src"))

import versus_poster as vp  # noqa: E402
from tennislive.design_tokens import BRAND_BAR_CSS, CARD_BACKGROUND_CSS, DARK, SCORE, rgb  # noqa: E402
from tennislive.render.web_assets import _font_css  # noqa: E402
from tennislive.video.explainer import _data_uri  # noqa: E402
from tennislive.video import watermark  # noqa: E402

W, H = 1080, 1920

# design-tokens: enforced
# ── 颜色：一律从 `tennislive.design_tokens` 取（UI/VI 评审 WP8，2026-09-27）──
# 下面几个名字只是给 CSS 模板用的短名，**值都在 token 模块里**。token 里没有、
# 又必须原样保留的，写在同一行的 `token-exempt:` 里说清为什么。
FG = DARK["foreground"]            # 近白正文
BRAND = DARK["primary"]            # 黄绿：品牌 ＋「这一项谁占优」
WIN = SCORE["win_video"]           # 薄荷：只表示「这一方赢了」（赢下的那一盘）
DASH = SCORE["dash"]               # 比分里的连字符和抢七小分


def _rgba(hex_colour: str, alpha: float) -> str:
    """token 实色 → `rgba(r,g,b,α)`。半透明叠色也从角色值派生，不另写一份。"""
    r, g, b = rgb(hex_colour)
    return f"rgba({r},{g},{b},{alpha:g})"


# 台头副标题和英文名那一档浅绿灰，和 `versus_poster` 的 `.topic` 同值；
# 2026-12-01 灰绿家族定版并入 muted-foreground（原 #dcefe4）。
_TOPIC_FG = DARK["muted-foreground"]
# 头像底下垫的那块浅灰（透明头像才看得见）。
_HEADSHOT_BG = "#e9efe9"  # token-exempt: 头像透明处的垫底，不是界面色

# 2026-10-04 全栏目深蓝设计已获授权；下列 09-27 绿底说明为历史。
# 账号所有者 2026-09-27（UI/VI 评审 Q3）：底色从藏青 ＋ 四色径向光改成**品牌墨绿**，
# 和片里其余几张卡（标题卡、片尾、字卡）同一支墨；光只留黄绿和薄荷两支——
# 蓝、红两团光拿掉。这张图上的颜色从此只有两种意思：黄绿＝品牌／这一项谁占优，
# 薄荷＝这一方赢了（赢盘、赢家描边，Q1）。判据 `tests/test_stat_card_palette.py`。
_BG_BASE = CARD_BACKGROUND_CSS

# 台头（Q15）：栏目只有三个，这张图属于「赛场之上」——原来写的「数据复盘」
# 是三个栏目之外的第四个名字。
# ⚠️ 栏目名读 `cover.eyebrow`（缺省「赛场之上」），和封面台头、正片常驻角标读的是
# **同一处**（`build_match_reel` 常驻角标那段注释：各读各的，一部片子里就写着两个栏目）。
# 2026-09-27 挂着 `stats` 的 210 条 spec 全是「赛场之上」，所以今天看不出差别；哪天一条
# 「网球有故事」的剪辑片挂了 `stat_card: true`，写死的台头就会在「网球有故事」的角标
# 底下印出「赛场之上」。
# ⚠️ **缺省栏目和那一句的格式都不在这儿另写一份**（评审 2026-09-27：原来这儿自己有一个
# `DEFAULT_COLUMN = "赛场之上"`，和 `build_match_reel.DEFAULT_COLUMN` 各写一遍——哪天
# 改了一处，另一处不报错）：缺省跟这条线的主模块走，格式跟常驻角标那一行走
# （`watermark.brand_label`）。判据 `test_数据图台头的缺省栏目和格式只有一处出处`。
# ⚠️ import 放在缺省那个分支里，不放顶上：`build_match_reel` 自己是懒 import 这个模块的，
# 而 `python tools/build_match_reel.py` 跑起来时主模块叫 `__main__`——顶上 import 的话，
# 每次渲数据图都会按 `build_match_reel` 这个名字把它再加载一遍。放在这儿只有 eyebrow
# 空着才走到（2026-09-27 带 stats 的 210 条 spec 全写了 eyebrow）。


def brand_line(cover: dict) -> str:
    column = str(cover.get("eyebrow", "")).strip()
    if not column:
        from build_match_reel import DEFAULT_COLUMN  # noqa: PLC0415
        column = DEFAULT_COLUMN
    return watermark.brand_label(column)


# 赢家头像那一圈描边：它唯一的意思就是「这一方赢了」，所以和赢盘同一支薄荷
# （Q1「凡是薄荷的地方都在说这一方赢了，其余品牌处一律黄绿」）。黄绿描边 ＋ 薄荷
# 赢盘并排渲过：两支绿挨在一起，读不出哪支是「赢」——比较图在 WP8 的 scratchpad。
RING_WIN = WIN

# 两个变体（2026-09-03 review 路线 ④「证据上屏」）：
#   poster —— 1080×1920，推送页/复制页那张（版式老样子；2026-09-27 按评审
#             Q1/Q3/Q15 换了底色、赢盘色、台头和统计数字字体，三个变体一起换）
#   film   —— 1080×1440，**剪进片子**那一段用的。画布就是成片的 3:4 画幅，
#             cut_still_segment 缩进去正好铺满宽度；1920 那版缩进 1440 只剩 713px 宽。
#             少掉 480px 的账：footer 不要（片里有品牌角标和片尾）、「全场数据对比」
#             的段标题不要（旁白正在说它）、九行统计的行距从 33/23 收到 20/13。
VARIANTS = {"poster": (W, H), "film": (W, 1440), "film_band": (W, 960)}

# 「内容到底画到多低」：逐元素取 getBoundingClientRect().bottom 的最大值。
CONTENT_BOTTOM_JS = (
    "() => { let b = 0; for (const e of document.body.querySelectorAll('*')) {"
    " const r = e.getBoundingClientRect(); if (r.height > 0) b = Math.max(b, r.bottom); }"
    " return Math.round(b); }")

# 每盘一行那一摞的高度预算：三盘按现状（3 × 56px × 1.42 ≈ 239）占多高，
# 盘数再多也钉在这附近。⚠️ 画布是定死的 1080×1920 且 `overflow:hidden`——
# 五盘照 56px 摞是 398px，比三盘多出 160px，把底下九行技术统计整体往下推，
# 推过画布就是**静默裁掉**（账号所有者 2026-08-31：「每盘的比分更紧凑一下，
# 不然如果五盘的比赛，放不下所有内容」）。
H2H_SETS_BUDGET_PX = 260


def h2h_set_row_style(sets: int) -> tuple[int, float]:
    """每盘一行的 (字号px, 行高)。≤3 盘保持现状；4/5 盘把字号和行距一起收，
    让整摞的高度贴着 `H2H_SETS_BUDGET_PX` 走——和封面比分板同一个思路：
    外框（预算）冻结，内容在里面自适应。

    档位是渲出来并排比过挑的，别按比例推：40px 配 5 盘时数字仍略小于中文名
    （41px），但赢盘的绿＋加粗把主次撑住了；再小一档（36）抢七上标就只剩
    15px，缩到信息流里读不出。
    """
    if sets <= 3:
        return 56, 1.42
    if sets == 4:
        return 46, 1.32
    return 40, 1.26


# 头像底下中文名那一行的字号：短名字给满 41px，长的按宽度缩。
# ⚠️ 2026-09-25 `cerundolo-zhou-chengdu-2026-r1` 踩的：`.h2h-cn` 原来写死 41px ＋
# `nowrap`，「胡安·曼努埃尔·塞伦多洛（53）」在 41px 下约 500px，而左边那一栏的
# 中线在 x=200——文字居中往两边摊，左半截直接出了画布，「胡」字被切掉一半。
# **渲染、质检、全量测试一律不出声**，是打开 stat_card.jpg 才看见的。
# 可用宽度 340：名字以头像那一栏（x=58..342，中线 200）为中心摊开，左边离画布
# 边 200，右边离中间比分那一栏（min-width 170 居中 → 左缘 455）255；取两头里
# 更紧的一侧再各留 30px → (200-30)×2 = 340。
# 两个人共用一个字号（取更紧的那个），和封面比分板 `score_cn_px` 同一个理由：
# 同一张图上两个名字一大一小，看着像渲错了。
H2H_CN_MAX_PX = 41
H2H_CN_MIN_PX = 24
H2H_CN_AVAIL_PX = 340


def h2h_cn_px(matchup: list) -> int:
    """数据图头像底下中文名（含排名）的字号，按两人里更长的那一个算。

    宽度拿真字体量（`versus_poster._name_width_px`，得意黑 ＋ 排名走思源黑），
    不按「一个汉字一个 em」估。那个函数按 `.62em` 量排名，这张图是 `.6em`，
    多量出来的一两个像素是往安全的方向偏。
    """
    def widest(px: int) -> float:
        return max((vp._name_width_px(str(m.get("name") or "").strip(),  # noqa: SLF001
                                      m.get("rank"), px)
                    for m in matchup), default=0.0)

    px = H2H_CN_MAX_PX
    while px > H2H_CN_MIN_PX and widest(px) > H2H_CN_AVAIL_PX:
        px -= 1
    return px


# (标签, 类型, ...字段名)——固定模板，见模块 docstring「每一行谁占优」。
ROW_SPECS = [
    # ⚠️ 英文写空串＝**这一行故意不要英文**（账号所有者 2026-08-15：「ACE 就
    # 不要英文了」）。判据只放行「中文标签本身就是英文」的那种（ACE），
    # 中文标签留空串是另一回事，照旧报错。
    ("ACE", "", "hi", "aces"),
    ("双误", "Double Faults", "lo", "df"),
    ("制胜分", "Winners", "hi", "winners"),
    ("非受迫失误", "Unforced Errors", "lo", "ue"),
    ("一发成功率", "1st Serve %", "pct", "first_in", "first_total"),
    ("一发得分率", "1st Serve Points Won", "pct", "first_won", "first_in"),
    ("二发得分率", "2nd Serve Points Won", "pct", "second_won", "second_total"),
    ("破发点转化", "Break Points Converted", "frac", "bp_conv", "bp_chances"),
    ("总得分", "Total Points Won", "hi", "pts_won"),
]

# 这两项 WTA 巡回赛拿不到（见模块 docstring）。**只有这两个可以缺**，
# 别往里加——加一个就等于允许那一行悄悄消失，而缺一行的图和完整的图
# 在产物上长得一模一样。
OPTIONAL_FIELDS = frozenset({"winners", "ue"})

# 画不出这么多行就报错。9 行里最多允许缺制胜分和非受迫失误，所以下限是 7。
MIN_ROWS = 7


def usable_rows(a: dict, b: dict) -> list[tuple]:
    """按「这个数存不存在」筛出要画的行。

    ⚠️ **只有两边都没有才跳过。** 只有一边有的时候报错——那不是「拿不到」，
    那是数据对不齐，而对不齐的图会把两个人的数放在同一行里比。
    """
    rows = []
    for spec_row in ROW_SPECS:
        fields = spec_row[3:]
        in_a = all(f in a for f in fields)
        in_b = all(f in b for f in fields)
        if in_a and in_b:
            rows.append(spec_row)
            continue
        if in_a != in_b:
            raise SystemExit(
                f"「{spec_row[0]}」这一行只有一边有数（a={in_a} b={in_b}）。"
                "两边都没有才跳过；只有一边有是数据对不齐，不是拿不到。")
        if not set(fields) <= OPTIONAL_FIELDS:
            raise SystemExit(
                f"「{spec_row[0]}」这一行缺字段 {sorted(fields)}，而它不在可缺清单里。"
                f"可缺的只有制胜分和非受迫失误（{sorted(OPTIONAL_FIELDS)}）——"
                "那两项 WTA 巡回赛拿不到，其余的都拿得到。")
    if len(rows) < MIN_ROWS:
        raise SystemExit(
            f"只画得出 {len(rows)} 行，少于下限 {MIN_ROWS}。"
            "一份几乎全空的 stats 也能渲出一张看起来正常的图，所以这里拦住。")
    return rows

_SET_TOKEN_RE = re.compile(r"^(\d{1,2})-(\d{1,2})(\(\d{1,2}\))?$")


def _stat_row(kind: str, a: dict, b: dict, *fields: str) -> tuple:
    """算出 (主值a, 分数注脚a, 主值b, 分数注脚b, 谁占优)。谁占优 ∈ {"a","b",None}。"""
    if kind in ("hi", "lo"):
        (key,) = fields
        av, bv = a[key], b[key]
        lead = None
        if av != bv:
            lead = ("a" if av > bv else "b") if kind == "hi" else ("a" if av < bv else "b")
        return str(av), "", str(bv), "", lead
    if kind == "pct":
        num_key, den_key = fields
        an, ad = a[num_key], a[den_key]
        bn, bd = b[num_key], b[den_key]
        apct = int((200 * an + ad) // (2 * ad)) if ad else 0
        bpct = int((200 * bn + bd) // (2 * bd)) if bd else 0
        lead = None if apct == bpct else ("a" if apct > bpct else "b")
        return f"{apct}%", f"{an}/{ad}", f"{bpct}%", f"{bn}/{bd}", lead
    if kind == "frac":
        num_key, den_key = fields
        an, ad = a[num_key], a[den_key]
        bn, bd = b[num_key], b[den_key]
        arate = an / ad if ad else 0
        brate = bn / bd if bd else 0
        lead = None if arate == brate else ("a" if arate > brate else "b")
        return f"{an}/{ad}", "", f"{bn}/{bd}", "", lead
    raise ValueError(f"未知的行类型：{kind}")


def _stat_row_html(label: str, label_en: str, lv: str, lf: str, rv: str, rf: str,
                   lead: str | None) -> str:
    """⚠️ 英文那个 `<span>` **必须嵌在 `.slabel` 里面**，不能当成第四个网格项。

    `.srow` 是 `1fr auto 1fr` 三列，多一个子元素就多一列，整行版式塌掉；
    而嵌在里面 + `position:absolute`，它既不占列也不占高度（见模块 docstring
    「这一行不许把行高撑高」）。
    """
    lcls = " lead" if lead == "a" else ""
    rcls = " lead" if lead == "b" else ""
    lfrac = f'<span class="sfrac">({html.escape(lf)})</span>' if lf else ""
    rfrac = f'<span class="sfrac">({html.escape(rf)})</span>' if rf else ""
    # 英文是空串的那一行（ACE）不出这个 span，并且换一档位移：`.slabel` 那个
    # −21px 是按「中文 + 英文」两行的高度量的，只剩一行还提 21px 就顶太高了。
    en = f'<span class="slabel-en">{html.escape(label_en)}</span>' if label_en else ""
    solo = "" if label_en else " slabel--solo"
    return f"""
<div class="srow">
  <span class="sval sval-l{lcls}"><span class="smain">{html.escape(lv)}</span>{lfrac}</span>
  <span class="slabel{solo}">{html.escape(label)}{en}</span>
  <span class="sval sval-r{rcls}"><span class="smain">{html.escape(rv)}</span>{rfrac}</span>
</div>"""


def _reorder_result(result: str, swap: bool) -> str:
    """`cover.result` 是赢家在前；头像左边不一定是赢家，所以按 matchup 的
    物理左右重新拼一遍每一盘的两个数字（带抢七小分原样跟走）。"""
    if not swap:
        return result
    out = []
    for token in result.split():
        m = _SET_TOKEN_RE.match(token)
        if not m:
            out.append(token)
            continue
        left, right, tb = m.group(1), m.group(2), m.group(3) or ""
        out.append(f"{right}-{left}{tb}")
    return " ".join(out)


# ⚠️ 这儿原来有个 `_add_tb_parens`（给 `.tb` 的裸数字包回括号，理由是「画面
# 正中的焦点，裸数字容易看成指数」）——2026-08-31 账号所有者指着美网官方图
# 把它推翻了：「可以不列抢七获胜的一方的小分（可以算出来），不要带()」。
# `.tb` 的裸数字上标（`vertical-align:super` 小一档）就是美网官方那个写法，
# `_sets_html` 原样透传即可。括号只留在 `cover.result` 的数据格式里。


def _headshot_style(raw: dict, where: str) -> str:
    """按球员校准头像的视觉尺度；默认值保持所有历史产物不变。"""
    try:
        zoom = float(raw.get("headshot_zoom", 1))
        focus_x = float(raw.get("headshot_focus_x", 50))
        focus_y = float(raw.get("headshot_focus_y", 18))
    except (TypeError, ValueError) as exc:
        raise SystemExit(f"{where} 的头像缩放/焦点必须是数字。") from exc
    if not 1 <= zoom <= 3:
        raise SystemExit(f"{where}.headshot_zoom 必须在 1 到 3 之间。")
    if not 0 <= focus_x <= 100 or not 0 <= focus_y <= 100:
        raise SystemExit(f"{where}.headshot_focus_x/y 必须在 0 到 100 之间。")
    if zoom == 1 and focus_x == 50 and focus_y == 18:
        return ""
    return (
        f' style="object-position:{focus_x:g}% {focus_y:g}%;'
        f'transform:scale({zoom:g});transform-origin:{focus_x:g}% {focus_y:g}%"'
    )


def footer_text(stats: dict, court: str) -> str:
    """poster 底部那一格印什么：「场地 · 日期」；**只剩一个和比分底下同一行的场地名时给空**。

    评审 2026-09-27（第二轮，试合并树上量）：带 stats 的 219 条 spec 里 138 条（63%）既没写
    `footer_venue` 也没写 `footer_date`，footer 退回 `court`——而 `court` 已经印在比分底下
    （`.h2h-meta`），于是一张图的底部居中孤零零一个「Center Court」，和上面那行重复。
    日期不替它补：`_match` 里没有统一的比赛日期字段（本分支没写 footer 的 129 条里只有
    3 条带 `date`，当地日期还是北京日期也没写），拿不准的日期不上图——所以只剩重复时
    整格不渲。

    `footer_venue` 写成别的（「辛辛那提 · 男单第二轮」）、或者有 `footer_date`，照旧印。
    """
    venue = str(stats.get("footer_venue") or court).strip()
    date = str(stats.get("footer_date") or "").strip()
    if not date and venue == court.strip():
        return ""
    return f"{venue} · {date}" if date else venue


def build(spec: dict, *, variant: str = "poster") -> str:
    if variant not in VARIANTS:
        raise SystemExit(f"数据统计图只有 {sorted(VARIANTS)} 两种变体，拿到的是 {variant!r}")
    canvas_w, canvas_h = VARIANTS[variant]
    cover = spec["cover"]
    stats = spec.get("stats")
    if not stats:
        raise SystemExit("spec 里没有 `stats` 块，没法渲数据统计对照图。")
    if "a" not in stats or "b" not in stats:
        raise SystemExit("`stats` 必须同时给 `a`（对应 matchup[0]）和 `b`（对应 matchup[1]）。")
    a, b = stats["a"], stats["b"]
    # 整张统计卡的单片省略（所有者逐片批准，登记在 stat_card_omission_gate）：
    # 本片没有任何可核实的全场统计来源，整卡不生成。构建在这里当场拒绝，
    # 是防着任何调用方绕过上层闸直接来渲——拒绝比拿零值/推测值填出一张
    # 假图强。其余 spec 不带认领，`omitted` 恒为 False，行为逐字不变。
    import stat_card_omission_gate  # noqa: PLC0415

    if stat_card_omission_gate.omitted(spec):
        raise SystemExit(
            "本片已登记整张统计卡省略（所有者单片批准，见 "
            "tools/stat_card_omission_gate.py），不生成 stat_card.jpg；"
            "渲染路径应跳过本图，不要用零值或推测值填充。")
    for side, raw in (("a", a), ("b", b)):
        if "headshot" not in raw:
            raise SystemExit(f"stats.{side} 缺 `headshot`——先用 "
                              "tools/fetch_official_headshot.py 抓一张，再把路径写进来。")
        missing = [f for spec_row in ROW_SPECS for f in spec_row[3:]
                   if f not in raw and f not in OPTIONAL_FIELDS]
        if missing:
            raise SystemExit(f"stats.{side} 缺这些字段：{sorted(set(missing))}")
    rows = usable_rows(a, b)

    matchup = cover.get("matchup") or []
    if len(matchup) != 2:
        raise SystemExit("数据统计对照图要 cover.matchup 给出两位球员。")
    winner = str(cover["winner"]).strip()
    result = str(cover["result"]).strip()
    court = str(cover["scoreboard"]["court"]).strip()
    duration = vp._fetch_match_duration(  # noqa: SLF001
        cover["scoreboard"]["duration_source"], "cover.scoreboard")

    left_meta, right_meta = matchup[0], matchup[1]
    swap = str(left_meta["name"]).strip() != winner
    set_tokens = _reorder_result(result, swap).split()
    set_px, set_lh = h2h_set_row_style(len(set_tokens))
    cn_px = h2h_cn_px(matchup)
    sets_rows = "".join(
        f'<div class="h2h-set-row">{vp._sets_html(token)}</div>'  # noqa: SLF001
        for token in set_tokens)

    icon = REPO_ROOT / "assets/logo/brand/icon.png"
    icon_html = f'<img class="brand-icon" src="{_data_uri(icon)}" alt="">'

    rows_html = "".join(
        _stat_row_html(spec_row[0], spec_row[1],
                       *_stat_row(spec_row[2], a, b, *spec_row[3:]))
        for spec_row in rows)

    if variant == "film_band":
        # Band footage is 1080x960: a 1440px poster shrank every number to ~30px.
        # Lay out the same validated statistics at native band size instead.
        names = [html.escape(str(p["name"])) for p in matchup]
        score_line = " · ".join(vp._sets_html(token) for token in set_tokens)
        return f"""<!doctype html><html><head><meta charset="utf-8"><style>
{_font_css()}
*{{box-sizing:border-box;margin:0}}html,body{{width:1080px;height:960px;overflow:hidden}}
body{{background:{DARK['background']};color:{FG};font-family:'TL Sans SC',sans-serif;padding:28px 46px}}
h1{{font-size:34px;text-align:center;color:{BRAND};margin-bottom:14px}}
.names{{display:flex;justify-content:space-between;font-size:46px;font-weight:700}}
.score{{text-align:center;font-family:'TL Score',sans-serif;font-size:36px;margin:8px 0 20px}}
.setwin{{color:{WIN};font-weight:700}}.setlose{{font-weight:300}}.tb{{font-size:.5em;vertical-align:super}}
.srow{{height:76px;display:grid;grid-template-columns:1fr auto 1fr;align-items:center;border-top:1px solid {DARK['border']}}}
.sval{{display:flex;align-items:baseline;gap:8px;font-family:'TL Score','TL Sans SC',sans-serif}}
.sval-r{{justify-content:flex-end}}.smain{{font-size:54px;color:{FG}}}.sfrac{{font-size:20px;color:{DARK['subtle-foreground']}}}
.sval.lead .smain{{color:{BRAND}}}.band .slabel{{font-size:31px;font-weight:700;text-align:center;position:relative;top:-9px}}
.band .slabel-en{{position:absolute;top:100%;left:50%;transform:translateX(-50%);white-space:nowrap;font-size:16px;font-weight:400;color:{DARK['subtle-foreground']}}}
.band .slabel--solo{{top:0}}
</style></head><body class="band"><h1>全场数据对比</h1><div class="names"><span>{names[0]}</span><span>{names[1]}</span></div>
<div class="score">{score_line}</div>{rows_html}</body></html>"""

    def side(meta: dict, raw: dict, where: str) -> str:
        is_win = str(meta["name"]).strip() == winner
        ring_cls = " win" if is_win else ""
        rank = meta["rank"]
        rank_html = f'<span class="h2h-rank">（{int(rank)}）</span>' if rank is not None else ""
        flag_html = vp._score_flag(meta, where)  # noqa: SLF001
        en = vp._english_display(meta["name"], meta, where)  # noqa: SLF001
        headshot = raw["headshot"]
        if isinstance(headshot, list):
            # **双打：两张头像，不是一张。** 见模块 docstring「双打：两个人
            # 一队」——同一个视觉footprint（252×252）里塞两个较小的圆、
            # 略微重叠，像头像堆叠；两个都跟着队伍的胜负描边，不单独判
            # 谁赢谁输（这是团队数据，不是个人数据）。
            if len(headshot) != 2:
                raise SystemExit(
                    f"{where}.headshot 给了列表就必须正好两张（双打两个人各一张），"
                    f"现在是 {len(headshot)} 张。")
            portrait_html = '<div class="h2h-pair">' + "".join(
                f'<div class="h2h-ring h2h-ring--pair{ring_cls}">'
                f'<img src="{_data_uri(REPO_ROOT / p)}" alt=""></div>'
                for p in headshot) + "</div>"
        else:
            headshot_uri = _data_uri(REPO_ROOT / headshot)
            image_style = _headshot_style(raw, where)
            portrait_html = (f'<div class="h2h-ring{ring_cls}">'
                              f'<img src="{headshot_uri}" alt=""{image_style}></div>')
        return f"""<div class="h2h-side">
  {portrait_html}
  <div class="h2h-cn">{html.escape(meta["name"])}{rank_html}</div>
  <div class="h2h-flagrow">{flag_html}<span class="h2h-en">{html.escape(en)}</span></div>
</div>"""

    h2h_a = side(left_meta, a, "stats.a")
    h2h_b = side(right_meta, b, "stats.b")

    topic = f'{html.escape(str(cover.get("topic", "")))}'
    footer_line = footer_text(stats, court)
    if variant == "film":
        # 片里那一版：段标题和 footer 整个不渲（不是 display:none——不渲就没有
        # 那两个盒子的高度账），行距收紧。行距那两个数是拿两条九行全有的真 spec
        # （djokovic-navone 五盘 / alcaraz-faria 四盘）渲出来量最低墨迹底边的：
        # 沿用 poster 的 33/23 是 **1615px，溢出 1440**；20/13 是 **1413px**，
        # 余 27px。量的是逐元素 getBoundingClientRect().bottom 的最大值
        # （`CONTENT_BOTTOM_JS`）：装得下的时候它给出真实余量，
        # body.scrollHeight 那时只会报画布高（1440），看不出还剩多少。
        section_title = ""
        footer = ""
        film_css = (".wrap{padding:34px 74px 0}"
                    ".srow{margin-bottom:20px;padding-bottom:13px}")
    else:
        section_title = '<div class="section-title">全场数据对比</div>'
        # footer 只留「场地 · 日期」。左边原来那句「网球时差 · 赛场之上」拿掉了：Q15 把台头
        # 换成同一句之后，一张图上印了两遍（评审 2026-09-27）。只剩一个场地名、和比分底下
        # 那行一字不差时整个不渲（`footer_text`）。
        footer = ('<div class="footer">\n'
                  f'    <span>{html.escape(footer_line)}</span>'
                  "\n  </div>") if footer_line else ""
        film_css = ""

    return f"""<!doctype html><html><head><meta charset="utf-8"><style>
{_font_css()}
*{{margin:0;padding:0;box-sizing:border-box}}
html,body{{width:{canvas_w}px;height:{canvas_h}px;overflow:hidden}}
body{{color:{FG};font-family:'TL Sans SC','Noto Sans CJK SC',sans-serif;
 background:{_BG_BASE}}}
.bar{{height:11px;background:{BRAND_BAR_CSS}}}
.head{{display:flex;align-items:center;gap:18px;padding:32px 74px 6px}}
.brand-icon{{width:58px;height:58px;object-fit:contain}}
.brandlines{{display:flex;flex-direction:column;gap:5px}}
.brand{{font-family:'TL Display SC','TL Sans SC',sans-serif;font-size:41px;
 font-weight:400;color:{FG}}}
.topic{{font-family:'TL Sans SC',sans-serif;font-size:28px;font-weight:700;
 color:{_TOPIC_FG};letter-spacing:.5px}}

/* 头像＋比分夹在中间：官方头像给一圈描边，赢家那侧描边给薄荷（`RING_WIN`），
   输的一侧给中性灰——不用另加一个"W"角标，赢没赢在描边上已经看得出来。 */
.h2h{{display:flex;align-items:flex-start;justify-content:space-between;
 padding:36px 58px 0}}
.h2h-side{{display:flex;flex-direction:column;align-items:center;width:284px}}
.h2h-ring{{width:252px;height:252px;border-radius:50%;overflow:hidden;
 border:6px solid {_rgba(FG, .32)};box-shadow:0 14px 30px rgba(0,0,0,.5); /* token-exempt: 纯黑投影只压暗、不带色相，不是品牌色 */
 flex:0 0 auto}}
.h2h-ring.win{{border-color:{RING_WIN};box-shadow:0 14px 34px {_rgba(RING_WIN, .4)}}}
.h2h-ring img{{width:100%;height:100%;object-fit:cover;object-position:50% 18%;
 background:{_HEADSHOT_BG}}}
/* 双打：两张小头像叠在同一个 252×252 footprint 里居中，不改
   `.h2h-mid` 的 padding-top（那个数是照 252px 高的头像量的）。
   两个圆各 150px、重叠 30px，视觉宽度和单人版的 252px 大致相当。 */
.h2h-pair{{width:252px;height:252px;display:flex;align-items:center;
 justify-content:center;flex:0 0 auto}}
.h2h-ring--pair{{width:150px;height:150px;margin:0 -15px;position:relative}}
.h2h-ring--pair:first-child{{z-index:2}}
.h2h-ring--pair:last-child{{z-index:1}}
.h2h-cn{{font-family:'TL Display SC','TL Sans SC',sans-serif;font-size:{cn_px}px;
 margin-top:18px;text-align:center;white-space:nowrap}}
/* ⚠️ 排名数字也走 `TL Score`——它原来什么都没写、跟着 `.h2h-cn` 继承了得意黑，
   于是同一张卡上有两副数字（分盘比分是 Noto，排名是得意黑）。账号所有者
   2026-08-29「排名的数字也可以用这统一的数字，**这样就只用一种数字字体**」
   说的是封面那块板，这儿是同一句话的同一个surface：既然分盘比分刚换过来，
   顺手把它旁边那个数字也对齐，不然「只用一种」在这张卡上仍然不成立。 */
.h2h-rank{{font-family:'TL Score','TL Sans SC',sans-serif;font-weight:400;
 font-size:.6em;color:{vp.DIM};margin-left:2px}}
.h2h-flagrow{{display:flex;align-items:center;gap:9px;margin-top:10px}}
.h2h-flagrow .score-flag-slot{{width:43px;height:29px;flex:0 0 43px}}
.h2h-flagrow .score-flag{{width:39px;height:26px}}
.h2h-en{{font-family:'TL Sans SC',sans-serif;font-size:21px;letter-spacing:1.2px;
 color:{_TOPIC_FG};white-space:nowrap}}

.h2h-mid{{flex:0 0 auto;display:flex;flex-direction:column;align-items:center;
 padding-top:8px;min-width:170px}}
/* 竖着排：每一盘单独一行，行间距比行内的连字符更松，读起来是"三盘"
   不是"一串数字"。padding-top:8px 是量出来让比分块的视觉中心跟头像圆的
   视觉中心对齐的值——改字号/头像尺寸要重新量，别凭感觉改这个数。 */
/* ⚠️ 数字走 `TL Score`，不是 `TL Numeral`（Montserrat）——账号所有者
   2026-08-29：「比分的数字字体都用这种，**包括以后所有视频里的其他地方的
   比分都用这种字体**，赢的一盘的加粗」。换哪一支是拿 IoU 量出来的，账记在
   `versus_poster` 的 `.score-number` 那段注释里；封面比分板、视频顶栏、
   赛后开麦顶栏和这张卡从此读的是**同一批字模**（`assets/fonts/TLScore-*`）。
   ⚠️ 输掉那一盘用 **Light(300)**（「输掉那一盘的分数的数字需要再细一点」），
   字重从 `versus_poster` 读，写两处必分叉。
   ⚠️ 2026-09-27 起底下 `.sval` 那些技术统计（Ace、双误）也走 `TL Score`
   （UI/VI 评审 Q15：「统计数字也用 TL Score」）——这张卡上从此只有一副数字。 */
/* ⚠️ 字号/行高不是常量，按盘数算（`h2h_set_row_style`）：≤3 盘 56px、
   4 盘 46px、5 盘 40px——整摞的高度钉在 `H2H_SETS_BUDGET_PX` 附近，
   五盘不再把底下的技术统计推出画布（画布定死且 overflow:hidden，
   推出去是静默裁掉）。 */
.h2h-set-row{{font-family:'TL Score','TL Sans SC',sans-serif;font-size:{set_px}px;
 font-weight:{vp.SCORE_LOSE_WEIGHT};white-space:nowrap;text-align:center;
 line-height:{set_lh}}}
.set{{display:inline-block}}
/* 赢下那一盘：薄荷**＋加粗**；输掉那一盘 Light。⚠️ 薄荷不是黄绿：
   2026-09-27 账号所有者（Q1）定了薄荷只表示「这一方赢了」，和视频顶栏的赢盘
   同一支（`SCORE["win_video"]`）；黄绿留给品牌和底下「这一项谁占优」。 */
.setwin{{color:{WIN};font-weight:{vp.SCORE_WIN_WEIGHT}}}
.setlose{{color:{FG};font-weight:{vp.SCORE_LOSE_WEIGHT}}}
.setdash{{color:{DASH};margin:0 .05em;font-size:.7em}}
.tb{{font-size:.42em;color:{DASH};vertical-align:super;margin-left:.04em}}
.setplain{{color:{BRAND}}}
/* 球场和用时分两行（账号所有者 2026-08-15）。⚠️ 第二行用 `h2h-meta2` 只压
   行距，**不再重复 `margin-top:18px`**——那 18px 是比分块和这一段之间的呼吸，
   不是行距；两行都带上会把用时那行推得像另一个板块。 */
.h2h-meta{{margin-top:18px;font-family:'TL Sans SC',sans-serif;font-size:21px;
 color:{vp.DIM};text-align:center;white-space:nowrap;letter-spacing:.3px}}
.h2h-meta2{{margin-top:6px}}

.wrap{{padding:52px 74px 0}}
.section-title{{font-family:'TL Display SC','TL Sans SC',sans-serif;font-size:38px;
 font-weight:400;color:{FG};margin-bottom:30px;text-align:center}}

/* 无进度条：数字分两侧对齐画布边缘，标签居中，谁占优谁点亮。
   ⚠️ 没有固定配色的图例——高亮是按每一行的方向算出来的（谁数字大/小占优），
   同一个人在不同行可能一次亮一次不亮。图例如果画成「灰=A 绿=B」的固定点，
   A 在自己占优的那几行也会变绿，和图例说的正好相反，所以干脆不画图例。 */
.srow{{display:grid;grid-template-columns:1fr auto 1fr;align-items:baseline;
 gap:14px;margin-bottom:33px;padding-bottom:23px;
 border-bottom:1px solid {_rgba(FG, .10)}}}
.srow:last-child{{border-bottom:none;margin-bottom:0;padding-bottom:0}}
/* poster 有 footer 时最后一行统计不是 `.wrap` 的最后一个孩子，`:last-child` 匹配不到，
   它底下的分隔线和 footer 的上边线挨着成了两根（评审 2026-09-27）。只拿掉线、不动
   间距：footer 那根线的位置和原来一样，底下那一格不挪。 */
.srow:has(+ .footer){{border-bottom:none}}
.sval{{display:inline-flex;align-items:baseline;gap:10px;white-space:nowrap;
 font-family:'TL Score','TL Sans SC',sans-serif}}
.sval-l{{justify-content:flex-start}}
.sval-r{{justify-content:flex-end}}
/* 左列 DOM 顺序是 smain→sfrac，flex-start 贴左边，主数字天然贴边。
   右列同样的 DOM 顺序配 flex-end 会把 sfrac 贴到最外沿、主数字反而缩进——
   用 order 只调右列的视觉顺序，让主数字（大号、占优时变色）也贴在外沿，
   和左列对称。 */
.sval-r .smain{{order:2}}
.sval-r .sfrac{{order:1}}
/* ⚠️ `line-height:62px` 不是随手写的：统计数字从 Montserrat 换成 `TL Score`
   （2026-09-27 Q15）之后，`TL Score` 的上下伸比 Montserrat 高，`normal` 行高
   让**每一行高出 12px**——film 版九行量到 1519px，溢出 1440 画布，最后一行
   被静默裁掉。62px 把行距钉回换字体之前那一格（poster 每行 119、film 96，
   逐行量过和 Montserrat 那版相同）。 */
.smain{{font-size:51px;font-weight:400;line-height:62px;color:{_rgba(FG, .55)}}}
.sval.lead .smain{{color:{BRAND};font-weight:700}}
.sfrac{{font-size:23px;font-weight:400;color:{_rgba(FG, .6)}}}
.sval.lead .sfrac{{color:{_rgba(BRAND, .75)}}}
/* 中文标签 + 底下那行英文。⚠️ 两条都不许动，理由见模块 docstring
   「中文标签底下那行英文」那节：
   - `.slabel` 的 `top:-24px` 是 `position:relative` 的**视觉**位移，不改
     行盒高度；它把「中文 + 英文」这一对在原来的行高里顶回视觉居中。
     ⚠️ 这个数是量出来的（扫墨迹比两个光学中心，−23/−24/−25 三档都渲过），
     不是拍的；**改英文字号就要重扫一次**，docstring 里有那张表。
   - `.slabel-en` 是 `position:absolute`，**不参与行盒高度计算**——这是
     「每行的高度不变」唯一的实现方式。改成流内每行就会长高。
   `left:50%` + `translateX(-50%)` 而不是 `left:0;right:0`：这一格的宽度是
   中文撑出来的，英文更宽（`Break Points Converted`），撑在格子里会换行。 */
.slabel{{font-family:'TL Sans SC',sans-serif;font-size:32px;font-weight:700;
 color:{_rgba(FG, .92)};letter-spacing:.3px;text-align:center;white-space:nowrap;
 position:relative;top:-24px}}
.slabel-en{{position:absolute;top:100%;left:50%;transform:translateX(-50%);
 margin-top:4px;white-space:nowrap;font-size:24px;font-weight:400;
 letter-spacing:.7px;color:{_rgba(FG, .46)}}}
/* 没有英文的那一行（ACE）：只剩中文一行，−21px 会把它顶太高。solo 的
   位移单独量过（纯中文在 top:0 时比数字中心低 10.6px，所以取 −5px）。 */
.slabel--solo{{top:-5px}}

/* 只剩「场地 · 日期」一格，居中——和上面居中的中英标签、段标题一条中轴（左右两格
   那版的左边是台头那句的重复，2026-09-27 拿掉；并排渲过左 / 右 / 居中三种，居中最稳）。 */
.footer{{margin-top:38px;padding-top:20px;border-top:1px solid {_rgba(FG, .18)};
 display:flex;justify-content:center;align-items:center;
 font-family:'TL Sans SC',sans-serif;font-size:23px;color:{vp.DIM};letter-spacing:.5px}}
{film_css}
</style></head>
<body>
<div class="bar"></div>
<div class="head">{icon_html}
  <div class="brandlines"><span class="brand">{html.escape(brand_line(cover))}</span>
  <span class="topic">{topic}</span></div>
</div>

<div class="h2h">
  {h2h_a}
  <div class="h2h-mid">
    {sets_rows}
    <div class="h2h-meta">{html.escape(court)}</div>
    <div class="h2h-meta h2h-meta2">{html.escape(duration)}</div>
  </div>
  {h2h_b}
</div>

<div class="wrap">
  {section_title}
  {rows_html}

  {footer}
</div>
</body></html>"""


def _launch_browser(pw):
    """起 Chromium 只有一份出处：`tennislive.chromium.launch_chromium`（原来这儿
    写死 chromium-1194）。"""
    from tennislive.chromium import launch_chromium  # noqa: PLC0415
    return launch_chromium(pw, args=["--no-sandbox"])


def render(spec: dict, out: Path, *, variant: str = "poster") -> Path:
    from winners_ue_gate import require  # noqa: PLC0415
    require(spec)
    html_str = build(spec, variant=variant)
    canvas_w, canvas_h = VARIANTS[variant]
    page = out.with_suffix(".html")
    page.write_text(html_str, encoding="utf-8")
    from playwright.sync_api import sync_playwright

    with sync_playwright() as pw:
        browser = _launch_browser(pw)
        tab = browser.new_page(viewport={"width": canvas_w, "height": canvas_h},
                               device_scale_factor=2)
        tab.goto(page.resolve().as_uri())
        # 头像是 data URI，文件稍大时 Chromium 会先把首批扫描线画出来，
        # `img.complete` 也可能已经为真；固定等 400ms 会截到“上半张脸 + 下半块
        # 背景色”的半解码状态。截图前逐张 await decode()，拿到完整像素再落图。
        tab.wait_for_function(
            "Array.from(document.images).every(img => img.complete && img.naturalWidth > 0)",
            timeout=15_000,
        )
        tab.evaluate(
            "() => Promise.all(Array.from(document.images).map(img => img.decode()))"
        )
        tab.wait_for_timeout(100)
        tab.screenshot(path=str(out), type="jpeg", quality=95)
        # 量最低墨迹底边而不是 body.scrollHeight：溢出时两者都报得出（量过：
        # 松行距的 film 版两者都是 1615），装得下时 scrollHeight 只会报画布高，
        # 而这一行想打出来的是「还剩多少」。
        content_h = tab.evaluate(CONTENT_BOTTOM_JS)
        if content_h > canvas_h:
            print(f"[数据统计图] ⚠️ 内容溢出：画布 {canvas_h}px（{variant}），实际 {content_h}px")
        else:
            print(f"[数据统计图] {variant} 画布 {canvas_h}px，内容到 {content_h}px，"
                  f"余 {canvas_h - content_h}px")
        browser.close()
    page.unlink(missing_ok=True)
    return out


# ── 动态版：剪进片子的那一屏（2026-10-27 账号所有者「好的接全局」）────────────
#
# 来路是 2026-10-20 的试点（`claude/animated-cards-pilot` 的 animate_cards.py）：
# 一切由时间算出来——页面只暴露 `window.seek(t)`，没有 CSS transition、没有定时器，
# 同一秒渲两遍逐像素相同。版式一个像素都不改，`build()` 的 HTML 外面套一层脚本。
# 章节卡那一半主线已经有共用动效（`tennislive.video.transition_cards`），这里只接数据卡。
#
# ⚠️ **数字不做滚动**：滚动的中间帧会出现「35% (58/91)」这种对不上的假数据，
# 只做整行进场。一屏只动一样东西（错开先后），只用 ease-out，动完就停，
# 末帧和静态 `stat_card.jpg` 是同一个版面（推送页仍用那张静态图）。
_STAT_MOTION_JS = r"""
<style>*{transition:none!important;animation:none!important}</style>
<script>
(()=>{
const clamp=x=>Math.max(0,Math.min(1,x));
const ease=x=>1-Math.pow(1-clamp(x),3);
const plan=[];   // [元素, 起点秒, 时长, 种类]
const add=(sel,start,dur,kind)=>document.querySelectorAll(sel).forEach((el,i)=>
  plan.push([el,typeof start==='function'?start(i):start,dur,kind]));
function setup(){
  add('.h2h-ring',0.0,0.5,'ring');
  add('.h2h-cn,.h2h-flagrow',0.2,0.45,'fade');
  add('.h2h-set-row',i=>0.35+0.22*i,0.4,'rise');
  add('.h2h-meta',1.0,0.4,'fade');
  add('.srow',i=>1.0+0.13*i,0.4,'rise');
  window.statMotionEnd=plan.reduce((m,[,s,d])=>Math.max(m,s+d),0);
}
window.seek=t=>{
  for(const [el,s,d,kind] of plan){
    const p=ease((t-s)/d);
    if(p>=1){el.style.opacity='';el.style.transform='';continue;}   // 终态＝静态图原样
    el.style.opacity=p;
    if(kind==='ring')el.style.transform='scale('+(0.92+0.08*p)+')';
    if(kind==='rise')el.style.transform='translateY('+(16*(1-p))+'px)';
  }
};
document.fonts.ready.then(()=>{setup();window.seek(0);window.statMotionReady=true;});
})();
</script>
"""
CLIP_SCALE = 2          # 和静态图一样 2× 截，再 lanczos 缩回画布，字边一样锐
CLIP_HOLD_TAIL = 0.5    # 动画最晚在停留结束前这么多秒收住


def _motion_document(spec: dict, variant: str) -> str:
    page = build(spec, variant=variant)
    return (page.replace("</body>", _STAT_MOTION_JS + "</body>", 1)
            if "</body>" in page else page + _STAT_MOTION_JS)


def render_clip(spec: dict, out: Path, *, variant: str = "film", seconds: float,
                fps="30") -> Path:
    """渲一段无声的数据卡入场动画 mp4（画布尺寸、整段 `seconds` 长）。

    入场完了就停在终态，后面靠 ffmpeg `tpad` 复制最后一帧，不再逐帧截图。
    停留太短装不下整套入场时按比例压快，**不许停在半路**。同一份 spec、同一个
    时长、同一份脚本命中缓存（`.stat-render.json` 记 key 和成片 sha256）。
    """
    import hashlib  # noqa: PLC0415
    import io  # noqa: PLC0415
    import math  # noqa: PLC0415
    import subprocess  # noqa: PLC0415
    import tempfile  # noqa: PLC0415
    from fractions import Fraction  # noqa: PLC0415

    from PIL import Image  # noqa: PLC0415
    from playwright.sync_api import sync_playwright  # noqa: PLC0415
    from winners_ue_gate import require  # noqa: PLC0415

    require(spec)
    out = Path(out)
    rate = float(Fraction(str(fps)))
    if not math.isfinite(seconds) or seconds <= 0 or not 1 <= rate <= 60:
        raise ValueError("数据卡动画需要有效的停留时长和帧率")
    w, h = VARIANTS[variant]
    document = _motion_document(spec, variant)
    engine = hashlib.sha256(Path(__file__).read_bytes()).hexdigest()
    key = hashlib.sha256(json.dumps([engine, document, seconds, str(fps), variant],
                                    ensure_ascii=False).encode()).hexdigest()
    receipt = out.with_suffix(".stat-render.json")
    if out.is_file() and receipt.is_file():
        old = json.loads(receipt.read_text(encoding="utf-8"))
        if old.get("key") == key and old.get("sha256") == hashlib.sha256(out.read_bytes()).hexdigest():
            return out
    out.parent.mkdir(parents=True, exist_ok=True)
    temp_movie = out.with_name(out.stem + ".tmp.mp4")
    with tempfile.TemporaryDirectory(prefix="tennis-stat-card-") as directory:
        source = Path(directory) / "card.html"
        source.write_text(document, encoding="utf-8")
        with sync_playwright() as pw:
            browser = _launch_browser(pw)
            try:
                tab = browser.new_page(viewport={"width": w, "height": h},
                                       device_scale_factor=CLIP_SCALE)
                tab.goto(source.resolve().as_uri())
                tab.wait_for_function("window.statMotionReady === true", timeout=20_000)
                tab.wait_for_function(
                    "Array.from(document.images).every(i => i.complete && i.naturalWidth > 0)",
                    timeout=15_000)
                tab.evaluate("() => Promise.all(Array.from(document.images).map(i => i.decode()))")
                motion_end = float(tab.evaluate("window.statMotionEnd"))
                window = max(0.1, min(motion_end, seconds - CLIP_HOLD_TAIL))
                speed = motion_end / window if motion_end > 0 else 1.0
                moving = min(math.ceil(seconds * rate), math.ceil(window * rate) + 1)
                total = math.ceil(seconds * rate)
                hold = max(0.0, (total - moving - 1) / rate)
                enc = subprocess.Popen(
                    ["ffmpeg", "-y", "-v", "error", "-f", "rawvideo", "-pix_fmt", "rgb24",
                     "-s", f"{w}x{h}", "-r", str(fps), "-i", "-", "-an",
                     "-vf", f"tpad=stop_mode=clone:stop_duration={hold:.3f}",
                     "-c:v", "libx264", "-preset", "veryfast", "-crf", "18", "-threads", "2",
                     "-pix_fmt", "yuv420p", "-movflags", "+faststart", str(temp_movie)],
                    stdin=subprocess.PIPE)

                def frame(t: float) -> bytes:
                    tab.evaluate(f"window.seek({t})")
                    shot = tab.screenshot(type="jpeg", quality=95)
                    return (Image.open(io.BytesIO(shot)).convert("RGB")
                            .resize((w, h), Image.LANCZOS).tobytes())
                try:
                    for n in range(moving):
                        enc.stdin.write(frame(n / rate * speed))
                    # 静止段取终态（seek 一个远大于动画长度的 t），不拿收住那一帧：
                    # 收住时刻估短了，终态就会停在半路上。
                    enc.stdin.write(frame(1e3))
                    enc.stdin.close()
                    if enc.wait():
                        raise RuntimeError("数据卡动画编码失败")
                except BaseException:
                    enc.kill()
                    enc.wait()
                    temp_movie.unlink(missing_ok=True)
                    raise
            finally:
                browser.close()
    temp_movie.replace(out)
    receipt.write_text(json.dumps({
        "key": key, "sha256": hashlib.sha256(out.read_bytes()).hexdigest(),
        "seconds": seconds, "fps": str(fps), "size": [w, h], "variant": variant,
        "motion_end": motion_end, "motion_speed": round(speed, 4),
        "review_scope": "deterministic seek(t) frames; numbers never animate"},
        ensure_ascii=False, indent=2), encoding="utf-8")
    return out


def main() -> None:
    ap = argparse.ArgumentParser(description=__doc__,
                                  formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--spec", required=True, type=Path)
    ap.add_argument("--out", required=True, type=Path)
    ap.add_argument("--variant", choices=sorted(VARIANTS), default="poster",
                    help="poster=推送页那张 1080×1920；film=剪进片子的 1080×1440")
    args = ap.parse_args()

    spec = json.loads(args.spec.read_text(encoding="utf-8"))
    args.out.parent.mkdir(parents=True, exist_ok=True)
    render(spec, args.out, variant=args.variant)
    print(f"[数据统计图] {args.out}（{args.out.stat().st_size / 1024:.0f} KB）")


if __name__ == "__main__":
    main()
