"""AI-narrated knowledge explainer video — image-first, for topics photos can't
easily carry.

Some knowledge topics are abstract (how Hawk-Eye works): there is no
licensable, high-relevance photo of "electronic line calling", so the strict
photo deck can't publish them. A short narrated video fits them: it explains
rather than illustrates.

The video walks an arc the audience can follow — background, how it works,
where it stands today — in as many beats as the story needs; more beats means
more pictures, which is what carries an explainer.

Each beat is one 3:4 brand card whose HERO is a real, verified, licensed photo
(or, where no fitting photo exists, an original labelled schematic — clearly a
diagram, never fabricated footage). Over the image sit a short title and 2-3
distilled key lines; the full explanation is spoken by a Chinese TTS voice, so
the slide is the skeleton and the narration is the flesh.

Two rules the photos must hold to:
  - the hero must match what its beat claims (a Wimbledon grass frame cannot
    illustrate "only Roland-Garros still keeps human line judges"), and
  - which tournament a frame shows comes from the source's own description and
    categories, never from our reading of the pixels.

The 3:4 card is centred on a 9:16 video canvas with brand bands. Provenance is
recorded in assets/explainer/<slug>/credits.json, not painted on the frame.
"""

from __future__ import annotations

import base64
import html
import json
import mimetypes
import math
import os
import re
import shutil
import subprocess
import tempfile
import dataclasses
from dataclasses import dataclass
from pathlib import Path
from typing import Callable, Sequence
from collections.abc import MutableMapping
from ..cdn import jsdelivr_base
from ..design_tokens import MOTION as _MOTION
from ..render.hashtags import with_campaign_tags
from .numeral_halves import other_half_is_arabic
from .pronounce import apply as _apply_homophones
from .subtitle_text import drop_punctuation

# The card/image keeps the brand 3:4 (1080x1440); the video canvas is 9:16
# (1080x1920) with that 3:4 card centred on brand-colour bands.
W, H = 1080, 1440  # slide / image (3:4)
VIDEO_W, VIDEO_H = 1080, 1920  # video canvas (9:16)
_BAND_COLOR = "0x061c14"
# 卡片在 9:16 画布上的位置。原来是上下居中（黑边各 240px），字幕只能挤在最底下，
# 而那正是小红书/抖音盖住文案和按钮的地方。把卡片抬高，下边条从 240 变成 384：
# 字幕贴在这条宽边的顶部，底部 240px 留给 app 的界面，画面一个像素也没被压。
CARD_H = VIDEO_W * 4 // 3           # 3:4 的卡在 1080 宽下有多高
# 卡片在画布上**居中**。一度把它抬到 CARD_TOP=88 好在下面腾地方放字幕，结果
# 卡片顶上那行「网球时差 · 开球之前」钻进了 app 顶部的返回键/状态栏里——
# 上下各 240px 的对称留白就是躲开两头 UI 的，动它得不偿失。
CARD_TOP = (VIDEO_H - CARD_H) // 2  # = 240
# 卡上的文字块（小标 / 大标题 / 要点 / 末屏那一问）离卡片下沿留这么多。
# 原来 120px；为了在卡片内部腾一条给字幕先抬到 300px，**抬过头了**——整摞字被推高，
# 要点块压在人物胸口和球拍上，字幕底下却空出 132px 卡片 + 240px 黑边。
# 230px 是渲三档比出来的：文字整体下移 50px，画面主体让出来，字幕下面仍留 78px。
CARD_COPY_BOTTOM = 230

_REPO = Path(__file__).resolve().parents[3]
_REPOSITORY = os.environ.get("GITHUB_REPOSITORY", "robertyang87/tennislive")
_PAGES_URL = os.environ.get(
    "TENNISLIVE_PAGES_URL",
    "https://{}.github.io/{}".format(*_REPOSITORY.split("/", 1)),
).rstrip("/")


# 卡片截图的 JPEG 质量。82 是下限（深绿底上的浅色小字开始出现块状噪点），
# 86 与无损 PNG 逐像素比过看不出差别。改这个数要重新渲一屏文字最密的
# 示意图，放大对比，别按比例推。
_SLIDE_JPEG_QUALITY = 86

# 卡片是 **2160×2880** 截的（`device_scale_factor=2`），而成片画布只有
# 1080 宽——所以每一屏都要被**整整缩小一半**才进得了视频。缩小用哪个滤镜，
# 决定了字的笔画还剩多少。
#
# 账号所有者 2026-08-16：「文字卡做成视频之后，上面的文字虚化了不少，
# 看起来不是太清晰和做渲染之前」。把 `weeks-at-no1` 第 ③ 屏（那张连续
# 周数榜，全片字最密的一屏）拆成三段分别量了一遍，量的是示意图那一块
# （y 100~1200，避开烧进去的字幕）的**拉普拉斯方差**——高频能量，笔画
# 越实这个数越大：
#
#     无损源 → lanczos 下采样（上限，不编码）      1302.6
#     q86 源 → lanczos 下采样                     1274.3   ← JPEG 只花掉 2.2%
#     q86 源 → **bicubic** 下采样（swscale 缺省）  1100.7   ← **少了 13.6%**
#     q86 源 → bicubic → crf 26（改之前的成片）    1129.7
#     q86 源 → lanczos → crf 26（现在）            1299.9
#
# 三条结论，都是量出来的：
#
# · **虚的不是编码，是下采样。** `crf 26` 一点高频都没吃掉（1100.7 → 1129.7，
#   PSNR 40.5 dB）；试过 crf 20，体积涨 41%、高频原地不动（1284.1）——
#   那句「crf 别再往上推」照旧成立，但**往下调也买不到清晰度**，别去动它
# · **q86 的 JPEG 也不是主因**（2.2%），是 bicubic 的六分之一。不用为了
#   视频再多渲一份无损卡
# · **轻锐化是陷阱**：`unsharp` 能把这个数刷到 2100，而 PSNR 掉到 35.3——
#   涨的是振铃不是细节。和封面那条「锐化能把 779 刷到 1727 而细节并没有
#   回来」是同一个坑
#
# 代价只有体积 **+1.3%**（同一屏两秒：78595 → 79606 字节）。
#
# ⚠️ 仓库里另一条线（`build_match_reel.py`）**早就一路写着 `flags=lanczos`**，
# 只有解说片这条漏了——不是有人权衡过，是这一行从来没被量过。
_SCALE_FLAGS = "lanczos"


class _Unset:
    """「这个参数没传」的哨兵，用来和「传了 None」区分开。

    复制页的 URL 上，两者含义相反：没传＝调用方没探过，按老规矩自己拼一个；
    传 None＝调用方探过了、链接取不到，别放那个按钮。用 None 当默认值就把
    这两件事压成一件，「没探」会被当成「探过了没有」，按钮无声消失。
    """


_UNSET = _Unset()


class ExplainerVideoError(RuntimeError):
    pass


@dataclass(frozen=True)
class ExplainerSegment:
    kind: str  # cause / mechanism / today
    label: str  # 前因后果 / 技术原理 / 当今现状
    title: str  # short on-screen caption
    narration: str  # full spoken text (TTS only)
    image: str = ""  # repo-relative photo path; "" -> use `diagram`
    credit: str = ""  # provenance for records; never painted on the frame
    # 2-3 distilled key lines shown on-screen. The narration says it in full;
    # these give the eye the skeleton (dates, numbers, the verdict) so the
    # viewer can follow with the sound off or read along with it.
    points: tuple[str, ...] = ()
    # Original SVG used when no photo can honestly carry the beat. Drawing
    # our own is the only truthful option for a moment nobody holds a
    # licensable frame of: it states the date, place and players outright
    # and imitates no real footage.
    diagram: str = ""
    # A closing question on the final beat: a short explainer earns its
    # reach in the comments, so end by asking rather than concluding.
    question: str = ""
    # 封面上那两行小字，只有「开球之前」有：
    #     7.30  09:00  ATP250 洛斯卡沃斯  16 强
    #     黄泽林  VS  莱赫奇卡
    # 赛前片的封面被单独截图转发时，大问题本身说不清「哪一场、几点」——
    # 这两行把比赛坐标钉在同一屏上。由 `_fixture_lines()` 从结构化字段拼出来，
    # 不手写，免得日期和轮次在几处各写各的。
    # ⚠️ 「开球之前」2026-09-15 撤掉了（见 `_RETIRED_COLUMNS`），所以这一路
    # **只剩存量在用**：新片子写了 `fixture` 会被判据拦下（常青栏目的封面
    # 不许印比赛坐标），它留着是为了那 9 条已发的片子还渲得出当年那张卡。
    fixture: tuple[str, ...] = ()
    # 封面大标题底下的一行小字，用来给标题里的缩写或行话当场作注。
    # 和 `fixture` 分开是因为那一路被钉死给「开球之前」了（常青栏目的封面
    # 不该印比赛坐标），而作注这件事和赛前片没关系。
    # **加在最后**：`_SCRIPTS` 里的 beat 是按位置解包的，插中间会整体错位。
    gloss: str = ""
    # 封面文案摆在哪儿。默认 ""＝贴底（`.copy` 的基准锚点）。
    #
    # ⚠️⚠️ **这个字段是一次翻面的产物，翻的方向和当初那次正好相反，而理由
    # 是同一个「别挡住人」**，所以两次都记下来：
    #
    #   原来  `top:50%` 垂直居中
    #   翻面  账号所有者「这个文案移到底部，类似之前『赛场之上』的双人封面」
    #         ——居中那一版正好压在人脸那一带（`.cover .title` 那段注释里的账）
    #   现在  账号所有者 2026-09-16「钩子文案移到中间吧，这样不遮挡人物」
    #
    # **不矛盾，因为几何变了**：这一条的封面是两张实拍上下拼的，正中间是那条
    # 接缝，是整张图里唯一没有人的一条带；而单人封面的正中间就是脸。
    # 所以它是**逐条认领的开关，不是把全局翻回去**——全局翻回去会把其余
    # 那四十几条重新弄坏一遍，那正是上一次翻面要修的东西。
    copy_at: str = ""
    # Opt-in source-led layouts; existing positional scripts keep their shape.
    visual: dict | None = None


# Original, labelled schematic for the "how Hawk-Eye works" beat — clearly a
# diagram (cameras triangulating the ball), not fabricated footage.
_HAWKEYE_DIAGRAM = """
<svg viewBox="0 0 900 660" xmlns="http://www.w3.org/2000/svg">
  <!-- Court drawn to the real 78x36 ft proportions: doubles lines, singles
       lines, service boxes, centre marks and the net across the middle, so it
       reads as a tennis court rather than a plain rectangle. -->
  <rect x="90" y="150" width="720" height="332" rx="4"
        fill="rgba(55,226,154,.07)" stroke="#37e29a" stroke-width="4"/>
  <line x1="90" y1="191" x2="810" y2="191" stroke="#37e29a" stroke-width="3"/>
  <line x1="90" y1="441" x2="810" y2="441" stroke="#37e29a" stroke-width="3"/>
  <line x1="256" y1="191" x2="256" y2="441" stroke="#37e29a" stroke-width="3"/>
  <line x1="644" y1="191" x2="644" y2="441" stroke="#37e29a" stroke-width="3"/>
  <line x1="256" y1="316" x2="644" y2="316" stroke="#37e29a" stroke-width="3"/>
  <line x1="90" y1="308" x2="90" y2="324" stroke="#37e29a" stroke-width="4"/>
  <line x1="810" y1="308" x2="810" y2="324" stroke="#37e29a" stroke-width="4"/>
  <line x1="450" y1="132" x2="450" y2="500" stroke="#dff3e8" stroke-width="6"/>
  <g stroke="#dff3e8" stroke-width="3" opacity=".75">
    <line x1="450" y1="150" x2="450" y2="482" stroke-dasharray="3 9"/>
  </g>
  <circle cx="450" cy="132" r="7" fill="#dff3e8"/>
  <circle cx="450" cy="500" r="7" fill="#dff3e8"/>
  <!-- cameras ringing the court, triangulating one bounce -->
  <g fill="#9fb4aa">
    <circle cx="150" cy="86" r="12"/><circle cx="450" cy="62" r="12"/>
    <circle cx="750" cy="86" r="12"/><circle cx="846" cy="316" r="12"/>
    <circle cx="750" cy="548" r="12"/><circle cx="450" cy="572" r="12"/>
    <circle cx="150" cy="548" r="12"/><circle cx="54" cy="316" r="12"/>
  </g>
  <g stroke="#c6f65a" stroke-width="2" stroke-dasharray="5 7" opacity=".75">
    <line x1="150" y1="86" x2="690" y2="420"/><line x1="450" y1="62" x2="690" y2="420"/>
    <line x1="750" y1="86" x2="690" y2="420"/><line x1="846" y1="316" x2="690" y2="420"/>
    <line x1="150" y1="548" x2="690" y2="420"/><line x1="54" y1="316" x2="690" y2="420"/>
  </g>
  <path d="M300 250 Q520 300 676 408" fill="none" stroke="#ffe08a"
        stroke-width="3" stroke-dasharray="3 8"/>
  <circle cx="690" cy="420" r="13" fill="#c6f65a" stroke="#fff" stroke-width="3"/>
  <text x="450" y="628" text-anchor="middle" fill="#e7f3ec"
        font-size="30" font-weight="700">8–12 台摄像机 · 三角测量落点</text>
</svg>
"""

# The 2004 US Open quarter-final has no freely-licensed photograph (Commons
# categories and file search, Openverse, the Wikipedia articles' own image
# lists, official media and Flickr all come back empty). Rather than run a
# near-miss frame under it, beat 1 draws the incident itself: a ball down
# inside the line, called out.
# The subject of this beat is a calendar, not a place — no photograph shows
# "seven of nine events grew to twelve days". Draw it instead, and label it.
_MASTERS_FORMAT_DIAGRAM = """
<svg viewBox="0 0 900 660" xmlns="http://www.w3.org/2000/svg">
  <text x="70" y="58" fill="#9fb4aa" font-size="27" font-weight="700">赛期</text>
  <text x="70" y="118" fill="#e7f3ec" font-size="30" font-weight="700">过去</text>
  <rect x="200" y="92" width="182" height="38" rx="6" fill="rgba(55,226,154,.35)"
        stroke="#37e29a" stroke-width="3"/>
  <text x="398" y="120" fill="#37e29a" font-size="29" font-weight="800">7 天</text>
  <text x="70" y="196" fill="#e7f3ec" font-size="30" font-weight="700">现在</text>
  <rect x="200" y="170" width="312" height="38" rx="6" fill="rgba(198,246,90,.30)"
        stroke="#c6f65a" stroke-width="3"/>
  <text x="528" y="198" fill="#c6f65a" font-size="29" font-weight="800">12 天</text>

  <line x1="70" y1="250" x2="830" y2="250" stroke="rgba(159,180,170,.35)" stroke-width="2"/>

  <text x="70" y="296" fill="#9fb4aa" font-size="27" font-weight="700">正赛签表</text>
  <text x="248" y="312" fill="#e7f3ec" font-size="44" font-weight="800">56</text>
  <text x="320" y="312" fill="#9fb4aa" font-size="36" font-weight="700">&#8594;</text>
  <text x="378" y="312" fill="#c6f65a" font-size="44" font-weight="800">96</text>
  <text x="452" y="312" fill="#9fb4aa" font-size="25" font-weight="700">人（2025 起）</text>

  <line x1="70" y1="352" x2="830" y2="352" stroke="rgba(159,180,170,.35)" stroke-width="2"/>

  <text x="70" y="412" fill="#9fb4aa" font-size="27" font-weight="700">九站大师赛</text>
  <g>
    <rect x="70"  y="446" width="72" height="52" rx="7" fill="rgba(198,246,90,.32)" stroke="#c6f65a" stroke-width="3"/>
    <rect x="156" y="446" width="72" height="52" rx="7" fill="rgba(198,246,90,.32)" stroke="#c6f65a" stroke-width="3"/>
    <rect x="242" y="446" width="72" height="52" rx="7" fill="rgba(198,246,90,.32)" stroke="#c6f65a" stroke-width="3"/>
    <rect x="328" y="446" width="72" height="52" rx="7" fill="rgba(198,246,90,.32)" stroke="#c6f65a" stroke-width="3"/>
    <rect x="414" y="446" width="72" height="52" rx="7" fill="rgba(198,246,90,.32)" stroke="#c6f65a" stroke-width="3"/>
    <rect x="500" y="446" width="72" height="52" rx="7" fill="rgba(198,246,90,.32)" stroke="#c6f65a" stroke-width="3"/>
    <rect x="586" y="446" width="72" height="52" rx="7" fill="rgba(198,246,90,.32)" stroke="#c6f65a" stroke-width="3"/>
    <rect x="672" y="446" width="72" height="52" rx="7" fill="none" stroke="#9fb4aa" stroke-width="3" stroke-dasharray="6 6"/>
    <rect x="758" y="446" width="72" height="52" rx="7" fill="none" stroke="#9fb4aa" stroke-width="3" stroke-dasharray="6 6"/>
  </g>
  <text x="70"  y="540" fill="#c6f65a" font-size="26" font-weight="800">7 站已改 12 天</text>
  <text x="600" y="540" fill="#9fb4aa" font-size="26" font-weight="700">2 站仍一周</text>
  <text x="450" y="614" text-anchor="middle" fill="#e7f3ec"
        font-size="29" font-weight="700">仍为一周的是：巴黎 · 蒙特卡洛</text>
</svg>
"""


# The whole argument of the "ten women's champions, five men's" deck is two
# lists side by side, and no photograph can hold two lists. Drawing it is not
# a fallback here — it *is* the evidence: ten rows of ten names against ten
# rows that collapse into five blocks. Every name is the champion the year's
# own Wikipedia article names (2016-2026; 2020 was cancelled, so ten).
_TEN_CHAMPIONS_DIAGRAM = """
<svg viewBox="0 0 900 700" xmlns="http://www.w3.org/2000/svg">
  <text x="70"  y="66" fill="#9fb4aa" font-size="26" font-weight="700">年份</text>
  <text x="196" y="66" fill="#c6f65a" font-size="27" font-weight="800">女单冠军</text>
  <text x="560" y="66" fill="#37e29a" font-size="27" font-weight="800">男单冠军</text>
  <line x1="70" y1="86" x2="830" y2="86" stroke="rgba(159,180,170,.35)" stroke-width="2"/>

  <g fill="rgba(231,243,236,.04)">
    <rect x="60" y="104" width="780" height="46"/>
    <rect x="60" y="196" width="780" height="46"/>
    <rect x="60" y="288" width="780" height="46"/>
    <rect x="60" y="380" width="780" height="46"/>
    <rect x="60" y="472" width="780" height="46"/>
  </g>

  <g fill="#9fb4aa" font-size="25" font-weight="700">
    <text x="70" y="136">2016</text>
    <text x="70" y="182">2017</text>
    <text x="70" y="228">2018</text>
    <text x="70" y="274">2019</text>
    <text x="70" y="320">2021</text>
    <text x="70" y="366">2022</text>
    <text x="70" y="412">2023</text>
    <text x="70" y="458">2024</text>
    <text x="70" y="504">2025</text>
    <text x="70" y="550">2026</text>
  </g>

  <g fill="#c6f65a">
    <circle cx="178" cy="129" r="5"/><circle cx="178" cy="175" r="5"/>
    <circle cx="178" cy="221" r="5"/><circle cx="178" cy="267" r="5"/>
    <circle cx="178" cy="313" r="5"/><circle cx="178" cy="359" r="5"/>
    <circle cx="178" cy="405" r="5"/><circle cx="178" cy="451" r="5"/>
    <circle cx="178" cy="497" r="5"/><circle cx="178" cy="543" r="5"/>
  </g>
  <g fill="#e7f3ec" font-size="27" font-weight="700">
    <text x="198" y="138">小威</text>
    <text x="198" y="184">穆古鲁扎</text>
    <text x="198" y="230">科贝尔</text>
    <text x="198" y="276">哈勒普</text>
    <text x="198" y="322">巴蒂</text>
    <text x="198" y="368">莱巴金娜</text>
    <text x="198" y="414">万卓索娃</text>
    <text x="198" y="460">克雷吉茨科娃</text>
    <text x="198" y="506">斯瓦泰克</text>
    <text x="198" y="552">诺斯科娃</text>
  </g>

  <!-- One box per man, spanning the years he held it: four boxes for
       Djokovic's four, two apiece for Alcaraz and Sinner. -->
  <g fill="rgba(55,226,154,.16)" stroke="#37e29a" stroke-width="3">
    <rect x="540" y="108" width="290" height="38" rx="7"/>
    <rect x="540" y="154" width="290" height="38" rx="7"/>
    <rect x="540" y="200" width="290" height="176" rx="7"/>
    <rect x="540" y="384" width="290" height="84" rx="7"/>
    <rect x="540" y="476" width="290" height="84" rx="7"/>
  </g>
  <g fill="#e7f3ec" font-size="27" font-weight="700" text-anchor="middle">
    <text x="685" y="136">穆雷</text>
    <text x="685" y="182">费德勒</text>
    <text x="685" y="297">德约科维奇 ×4</text>
    <text x="685" y="435">阿尔卡拉斯 ×2</text>
    <text x="685" y="527">辛纳 ×2</text>
  </g>

  <line x1="70" y1="584" x2="830" y2="584" stroke="rgba(159,180,170,.35)" stroke-width="2"/>
  <text x="198" y="634" fill="#c6f65a" font-size="33" font-weight="800">女单 10 个人</text>
  <text x="560" y="634" fill="#37e29a" font-size="33" font-weight="800">男单 5 个人</text>
  <text x="450" y="682" text-anchor="middle" fill="#9fb4aa"
        font-size="24" font-weight="700">2016-2026 共十届，2020 年停办</text>
</svg>
"""


# Two closures, both for "insufficient light", both in the first week of July,
# fifty minutes apart on the clock. No photograph can hold two timestamps side
# by side, so the argument is drawn: one axis, two markers, and the rule's own
# wording underneath. Only times confirmed on the record are plotted — the
# Sinner closure has no published clock time, so it is named in the narration
# instead of guessed at here.
_ROOF_DIAGRAM = """
<svg viewBox="0 0 900 620" xmlns="http://www.w3.org/2000/svg">
  <text x="450" y="40" text-anchor="middle" fill="#9fb4aa"
        font-size="27" font-weight="700">同样是「光线不足」，关顶时间差了 50 分钟</text>

  <line x1="90" y1="330" x2="810" y2="330" stroke="#9fb4aa" stroke-width="4"/>
  <g fill="#9fb4aa" font-size="24" font-weight="700" text-anchor="middle">
    <text x="90"  y="380">19:00</text>
    <text x="450" y="380">20:00</text>
    <text x="810" y="380">21:00</text>
  </g>
  <g stroke="#9fb4aa" stroke-width="3">
    <line x1="90" y1="316" x2="90" y2="344"/>
    <line x1="450" y1="316" x2="450" y2="344"/>
    <line x1="810" y1="316" x2="810" y2="344"/>
  </g>

  <!-- 2026-07-07, Djokovic v Auger-Aliassime: 19:40, before the third set -->
  <line x1="330" y1="168" x2="330" y2="330" stroke="#c6f65a" stroke-width="5"/>
  <circle cx="330" cy="330" r="13" fill="#c6f65a"/>
  <text x="330" y="152" text-anchor="middle" fill="#c6f65a"
        font-size="40" font-weight="800">19:40</text>
  <text x="330" y="110" text-anchor="middle" fill="#e7f3ec"
        font-size="25" font-weight="700">2026 · 德约 对 阿利亚西姆</text>
  <text x="330" y="204" text-anchor="middle" fill="#9fb4aa"
        font-size="23" font-weight="700">1/4 决赛，第三盘开始前</text>

  <!-- 2025-07-07, Dimitrov v Sinner: 20:30, after the second set -->
  <line x1="630" y1="330" x2="630" y2="470" stroke="#37e29a" stroke-width="5"/>
  <circle cx="630" cy="330" r="13" fill="#37e29a"/>
  <text x="630" y="516" text-anchor="middle" fill="#37e29a"
        font-size="40" font-weight="800">20:30</text>
  <text x="630" y="552" text-anchor="middle" fill="#e7f3ec"
        font-size="25" font-weight="700">2025 · 迪米特洛夫 对 辛纳</text>
  <text x="630" y="586" text-anchor="middle" fill="#9fb4aa"
        font-size="23" font-weight="700">第四轮，第二盘打完</text>

  <path d="M330 264 L630 264" stroke="#e7f3ec" stroke-width="3" stroke-dasharray="8 8"/>
  <text x="480" y="252" text-anchor="middle" fill="#e7f3ec"
        font-size="27" font-weight="800">相差 50 分钟</text>
</svg>
"""


# The whole point of the ball-change beat is that 7 and 9 are different
# numbers and the missing two games happened before the match started. A
# photograph of balls cannot say that; three rows of game boxes can, with the
# warm-up drawn as part of the first row.
_BALL_CHANGE_DIAGRAM = """
<svg viewBox="0 0 900 620" xmlns="http://www.w3.org/2000/svg">
  <text x="450" y="42" text-anchor="middle" fill="#9fb4aa"
        font-size="27" font-weight="700">一场比赛里，球什么时候换</text>

  <!-- first set of balls: the warm-up is drawn inside the row, because that
       is exactly where the two "missing" games went -->
  <rect x="70" y="96" width="118" height="58" rx="9" fill="none"
        stroke="#9fb4aa" stroke-width="3" stroke-dasharray="7 7"/>
  <text x="129" y="133" text-anchor="middle" fill="#9fb4aa"
        font-size="25" font-weight="700">热身</text>
  <g fill="rgba(55,226,154,.30)" stroke="#37e29a" stroke-width="3">
    <rect x="202" y="96" width="52" height="58" rx="8"/>
    <rect x="260" y="96" width="52" height="58" rx="8"/>
    <rect x="318" y="96" width="52" height="58" rx="8"/>
    <rect x="376" y="96" width="52" height="58" rx="8"/>
    <rect x="434" y="96" width="52" height="58" rx="8"/>
    <rect x="492" y="96" width="52" height="58" rx="8"/>
    <rect x="550" y="96" width="52" height="58" rx="8"/>
  </g>
  <text x="628" y="133" fill="#e7f3ec" font-size="30" font-weight="800">7 局</text>
  <text x="716" y="133" fill="#c6f65a" font-size="29" font-weight="800">→ 换球</text>

  <!-- second and third sets: nine clean games each -->
  <g fill="rgba(198,246,90,.28)" stroke="#c6f65a" stroke-width="3">
    <rect x="70"  y="266" width="52" height="58" rx="8"/>
    <rect x="128" y="266" width="52" height="58" rx="8"/>
    <rect x="186" y="266" width="52" height="58" rx="8"/>
    <rect x="244" y="266" width="52" height="58" rx="8"/>
    <rect x="302" y="266" width="52" height="58" rx="8"/>
    <rect x="360" y="266" width="52" height="58" rx="8"/>
    <rect x="418" y="266" width="52" height="58" rx="8"/>
    <rect x="476" y="266" width="52" height="58" rx="8"/>
    <rect x="534" y="266" width="52" height="58" rx="8"/>
  </g>
  <text x="612" y="303" fill="#e7f3ec" font-size="30" font-weight="800">9 局</text>
  <text x="700" y="303" fill="#c6f65a" font-size="29" font-weight="800">→ 换球</text>

  <g fill="rgba(198,246,90,.28)" stroke="#c6f65a" stroke-width="3">
    <rect x="70"  y="392" width="52" height="58" rx="8"/>
    <rect x="128" y="392" width="52" height="58" rx="8"/>
    <rect x="186" y="392" width="52" height="58" rx="8"/>
    <rect x="244" y="392" width="52" height="58" rx="8"/>
    <rect x="302" y="392" width="52" height="58" rx="8"/>
    <rect x="360" y="392" width="52" height="58" rx="8"/>
    <rect x="418" y="392" width="52" height="58" rx="8"/>
    <rect x="476" y="392" width="52" height="58" rx="8"/>
    <rect x="534" y="392" width="52" height="58" rx="8"/>
  </g>
  <text x="612" y="429" fill="#e7f3ec" font-size="30" font-weight="800">9 局</text>
  <text x="700" y="429" fill="#c6f65a" font-size="29" font-weight="800">→ 换球</text>

  <text x="70" y="192" fill="#9fb4aa" font-size="23" font-weight="700">第一批球从热身就开始磨</text>
  <text x="70" y="500" fill="#9fb4aa" font-size="23" font-weight="700">之后每一批都是净打九局</text>
  <text x="450" y="572" text-anchor="middle" fill="#e7f3ec"
        font-size="30" font-weight="800">首次 7 局，此后每 9 局</text>
</svg>
"""


# The whole argument of the shot-clock deck is *when the twenty-five seconds
# start*, and that is invisible: no photograph distinguishes a clock that
# began at the umpire's call from one that began the instant the point ended.
# Two axes, same length, different starting gun.
_SHOT_CLOCK_DIAGRAM = """
<svg viewBox="0 0 900 640" xmlns="http://www.w3.org/2000/svg">
  <text x="450" y="40" text-anchor="middle" fill="#9fb4aa"
        font-size="27" font-weight="700">25 秒没变，变的是从哪一秒开始数</text>

  <!-- 2018-2025: the clock is started by the chair umpire, after the call -->
  <text x="70" y="112" fill="#e7f3ec" font-size="27" font-weight="800">2018 起</text>
  <circle cx="150" cy="168" r="11" fill="#9fb4aa"/>
  <text x="150" y="146" text-anchor="middle" fill="#9fb4aa"
        font-size="22" font-weight="700">一分结束</text>
  <line x1="150" y1="168" x2="300" y2="168" stroke="#9fb4aa" stroke-width="4"
        stroke-dasharray="7 7"/>
  <text x="225" y="204" text-anchor="middle" fill="#9fb4aa"
        font-size="21" font-weight="700">掌声 · 主裁报分</text>
  <circle cx="300" cy="168" r="11" fill="#37e29a"/>
  <rect x="300" y="150" width="470" height="36" rx="8"
        fill="rgba(55,226,154,.28)" stroke="#37e29a" stroke-width="3"/>
  <text x="535" y="176" text-anchor="middle" fill="#37e29a"
        font-size="26" font-weight="800">25 秒</text>
  <text x="790" y="176" fill="#9fb4aa" font-size="22" font-weight="700">发球</text>

  <line x1="70" y1="250" x2="830" y2="250" stroke="rgba(159,180,170,.35)" stroke-width="2"/>

  <!-- 2026 ATP: automatic, and it starts at the point, not at the call -->
  <text x="70" y="296" fill="#e7f3ec" font-size="27" font-weight="800">2026 · ATP</text>
  <circle cx="150" cy="364" r="11" fill="#c6f65a"/>
  <text x="150" y="342" text-anchor="middle" fill="#c6f65a"
        font-size="22" font-weight="700">一分结束</text>
  <rect x="150" y="346" width="470" height="36" rx="8"
        fill="rgba(198,246,90,.28)" stroke="#c6f65a" stroke-width="3"/>
  <text x="385" y="372" text-anchor="middle" fill="#c6f65a"
        font-size="26" font-weight="800">25 秒</text>
  <text x="640" y="372" fill="#9fb4aa" font-size="22" font-weight="700">发球</text>
  <text x="150" y="416" fill="#9fb4aa" font-size="21" font-weight="700">全自动起算，不等报分</text>

  <path d="M300 214 L300 330" stroke="#ff5a6a" stroke-width="3" stroke-dasharray="7 7"/>
  <path d="M150 214 L150 330" stroke="#ff5a6a" stroke-width="3" stroke-dasharray="7 7"/>
  <text x="225" y="452" text-anchor="middle" fill="#ff5a6a"
        font-size="25" font-weight="800">少掉的就是这一段</text>

  <line x1="70" y1="490" x2="830" y2="490" stroke="rgba(159,180,170,.35)" stroke-width="2"/>
  <text x="70" y="548" fill="#9fb4aa" font-size="24" font-weight="700">超时罚则</text>
  <text x="240" y="548" fill="#e7f3ec" font-size="25" font-weight="800">第一次警告</text>
  <text x="440" y="548" fill="#9fb4aa" font-size="30" font-weight="700">&#8594;</text>
  <text x="490" y="548" fill="#ff5a6a" font-size="25" font-weight="800">之后每次罚掉一个一发</text>
  <text x="450" y="604" text-anchor="middle" fill="#e7f3ec"
        font-size="24" font-weight="700">大满贯此前是 20 秒，2018 年起统一为 25 秒</text>
</svg>
"""


# A preview, not an explainer, so the argument is a comparison across three
# years: two ranking lines that swap places, hung on the one match these two
# have already played. Nobody holds a photograph of a ranking, and the Asian
# Games semi-final is not in any reachable free archive either, so the beat
# that carries both is drawn.
_ZHENG_EALA_DIAGRAM = """
<svg viewBox="0 0 900 640" xmlns="http://www.w3.org/2000/svg">
  <text x="450" y="40" text-anchor="middle" fill="#e7f3ec"
        font-size="30" font-weight="800">三年里，两条线换了位置</text>

  <line x1="286" y1="76" x2="338" y2="76" stroke="#e0938f" stroke-width="7"/>
  <text x="348" y="85" fill="#e7f3ec" font-size="25" font-weight="800">郑钦文</text>
  <line x1="496" y1="76" x2="548" y2="76" stroke="#a8cf7d" stroke-width="7"/>
  <text x="558" y="85" fill="#e7f3ec" font-size="25" font-weight="800">伊埃拉</text>

  <g stroke="rgba(159,180,170,.18)" stroke-width="2">
    <line x1="150" y1="150" x2="810" y2="150"/>
    <line x1="150" y1="252" x2="810" y2="252"/>
    <line x1="150" y1="386" x2="810" y2="386"/>
  </g>
  <g fill="#9fb4aa" font-size="21" font-weight="700" text-anchor="end">
    <text x="138" y="157">第 4</text>
    <text x="138" y="259">第 28</text>
    <text x="138" y="393">第 100</text>
  </g>

  <line x1="150" y1="470" x2="810" y2="470" stroke="rgba(159,180,170,.40)" stroke-width="3"/>
  <g fill="#9fb4aa" font-size="22" font-weight="700" text-anchor="middle">
    <text x="200" y="504">2023</text>
    <text x="400" y="504">2024</text>
    <text x="600" y="504">2025</text>
    <text x="782" y="504">现在</text>
  </g>

  <path d="M200 440 L612 424" fill="none" stroke="#a8cf7d" stroke-width="5"
        stroke-dasharray="9 9" opacity=".45"/>
  <path d="M612 424 L782 252" fill="none" stroke="#a8cf7d" stroke-width="8"/>
  <circle cx="612" cy="424" r="9" fill="#a8cf7d"/>
  <circle cx="782" cy="252" r="14" fill="#a8cf7d" stroke="#061c14" stroke-width="4"/>
  <text x="602" y="452" text-anchor="end" fill="#9fb4aa"
        font-size="21" font-weight="700">2025 年 3 月 · 第 140</text>
  <text x="762" y="232" text-anchor="end" fill="#e7f3ec"
        font-size="27" font-weight="800">第 28 · 生涯新高</text>

  <path d="M200 214 L678 150" fill="none" stroke="#e0938f" stroke-width="8"/>
  <path d="M678 150 L752 430" fill="none" stroke="#e0938f" stroke-width="8"/>
  <path d="M752 430 L782 402" fill="none" stroke="#e0938f" stroke-width="8"/>
  <circle cx="200" cy="214" r="9" fill="#e0938f"/>
  <circle cx="678" cy="150" r="14" fill="#e0938f" stroke="#061c14" stroke-width="4"/>
  <circle cx="752" cy="430" r="8" fill="#e0938f" opacity=".55"/>
  <circle cx="782" cy="402" r="14" fill="#e0938f" stroke="#061c14" stroke-width="4"/>
  <text x="214" y="250" fill="#9fb4aa" font-size="21" font-weight="700">2023 年底 · 第 15</text>
  <text x="678" y="126" text-anchor="middle" fill="#e7f3ec"
        font-size="27" font-weight="800">生涯最高 第 4</text>
  <text x="782" y="456" text-anchor="middle" fill="#e7f3ec"
        font-size="26" font-weight="800">跌出前 100</text>

  <text x="450" y="572" text-anchor="middle" fill="#e7f3ec"
        font-size="25" font-weight="800">线尾那一小段，是两周前的雅典八强</text>
  <text x="450" y="612" text-anchor="middle" fill="#9fb4aa"
        font-size="20" font-weight="700">7 月 27 日是两人第二次交手 · 标注点均为公开排名</text>
</svg>
"""

# 2022 澳网那一场：这一屏画的是**一个悖论**，而悖论没有照片。
# 三个数摆在一起才成立：她拿走了第一盘、对面那一盘双误十二次、全场总得分
# 她还多一分——每一个单看都只是个数字，摞起来才是「差一点」。
#
# ⚠️ 总分那两根条**故意画得几乎一样长**（84 : 83），因为「几乎一样长」就是
# 这一屏要说的话；条形图上不写字（CLAUDE.md），数字排在条的右边。
# 强调色只给王欣瑜那一侧（`LIME`），对手一侧一律用 `FILL` 的薄荷绿当底。
# ⚠️ **viewBox 高度钉在 640，落点两行钉在 y=568 / 608**——这两个数是渲出来
# 对着卡片调的，不是拍的。SVG 按宽度铺满（920px），所以它在卡上的实际高度是
# `920 × H/900`：第一版写 660 高、落点 y=586，算出来比 `_ZHENG_EALA_DIAGRAM`
# 那张（640 / 572）低 14px，**正好撞进序号药丸那一行**，注脚的头几个字被
# 「② 唯一一次」盖住。四道闸门和全量测试对这个一点声音都没有——
# **只有渲出来打开看才看得见**。改这张图要连高度一起看。
_WANG_SABALENKA_AO2022_DIAGRAM = """
<svg viewBox="0 0 900 640" xmlns="http://www.w3.org/2000/svg">
  <text x="450" y="40" text-anchor="middle" fill="#f4fbf7"
        font-size="32" font-weight="800">2022 年 1 月 · 澳网次轮 · 罗德·拉沃尔球场</text>

  <g fill="#cfe6d8" font-size="22" font-weight="700" text-anchor="middle">
    <text x="440" y="98">第一盘</text><text x="580" y="98">第二盘</text><text x="720" y="98">第三盘</text>
  </g>

  <rect x="378" y="112" width="124" height="62" rx="8"
        fill="rgba(198,246,90,.16)" stroke="#c6f65a" stroke-width="4"/>
  <text x="150" y="154" fill="#f4fbf7" font-size="27" font-weight="800">王欣瑜</text>
  <g font-size="40" font-weight="800" text-anchor="middle">
    <text x="440" y="157" fill="#c6f65a">6</text>
    <text x="580" y="157" fill="#cfe6d8">4</text>
    <text x="720" y="157" fill="#cfe6d8">2</text>
  </g>
  <text x="150" y="220" fill="#f4fbf7" font-size="27" font-weight="800">萨巴伦卡</text>
  <g font-size="40" font-weight="800" text-anchor="middle" fill="#cfe6d8">
    <text x="440" y="223">1</text><text x="580" y="223">6</text><text x="720" y="223">6</text>
  </g>

  <line x1="140" y1="262" x2="810" y2="262" stroke="rgba(207,230,216,.35)" stroke-width="2"/>

  <text x="140" y="314" fill="#f4fbf7" font-size="27" font-weight="800">双误</text>
  <rect x="330" y="292" width="98" height="30" rx="6" fill="#c6f65a"/>
  <text x="444" y="317" fill="#f4fbf7" font-size="28" font-weight="800">7</text>
  <rect x="330" y="336" width="266" height="30" rx="6" fill="#8fd6a8"/>
  <text x="612" y="361" fill="#f4fbf7" font-size="28" font-weight="800">19</text>
  <text x="140" y="362" fill="#cfe6d8" font-size="21" font-weight="700">其中首盘 12</text>

  <line x1="140" y1="396" x2="810" y2="396" stroke="rgba(207,230,216,.35)" stroke-width="2"/>

  <text x="140" y="448" fill="#f4fbf7" font-size="27" font-weight="800">全场总得分</text>
  <rect x="330" y="426" width="424" height="30" rx="6" fill="#c6f65a"/>
  <text x="770" y="451" fill="#f4fbf7" font-size="28" font-weight="800">84</text>
  <rect x="330" y="470" width="419" height="30" rx="6" fill="#8fd6a8"/>
  <text x="765" y="495" fill="#f4fbf7" font-size="28" font-weight="800">83</text>

  <text x="450" y="568" text-anchor="middle" fill="#f4fbf7"
        font-size="30" font-weight="800">多的那一分在她手上，她还是输了</text>
  <text x="450" y="608" text-anchor="middle" fill="#cfe6d8"
        font-size="20" font-weight="700">全场 1 小时 56 分 · 数据出自 flashscore</text>
</svg>
"""

# 这一屏回答的是「明天要面对的到底是什么」，而它是两个赛季战绩的**比例**——
# 照片给不了比例。条长＝硬地胜率，数字排在条外（条上不写字）。
# 阿尼西莫娃这一年：一条线，二月见顶之后一路平。
# 「她还没走回去」是**一段时间里发生的事**，单张照片说不出来；把每一站的
# 最好轮次点在同一条轴上，那个平段自己就现形了。
_ANISIMOVA_2026_DIAGRAM = """
<svg viewBox="0 0 900 620" xmlns="http://www.w3.org/2000/svg">
  <text x="450" y="42" text-anchor="middle" fill="#f4fbf7"
        font-size="34" font-weight="800">阿尼西莫娃的 2026：二月之后</text>
  <text x="450" y="80" text-anchor="middle" fill="#cfe6d8"
        font-size="21" font-weight="700">每个点＝那一站走到的最后一轮</text>

  <g stroke="rgba(207,230,216,.18)" stroke-width="2">
    <line x1="150" y1="140" x2="836" y2="140"/>
    <line x1="150" y1="212" x2="836" y2="212"/>
    <line x1="150" y1="284" x2="836" y2="284"/>
    <line x1="150" y1="356" x2="836" y2="356"/>
  </g>
  <g fill="#cfe6d8" font-size="21" font-weight="700" text-anchor="end">
    <text x="138" y="147">四强</text>
    <text x="138" y="219">八强</text>
    <text x="138" y="291">16 强</text>
    <text x="138" y="363">第三轮</text>
  </g>

  <line x1="150" y1="410" x2="836" y2="410" stroke="rgba(207,230,216,.40)" stroke-width="3"/>
  <g fill="#cfe6d8" font-size="21" font-weight="700" text-anchor="middle">
    <text x="196" y="444">1 月</text>
    <text x="290" y="444">2 月</text>
    <text x="430" y="444">3 月</text>
    <text x="570" y="444">5 月</text>
    <text x="664" y="444">6 月</text>
    <text x="758" y="444">7 月</text>
    <text x="836" y="444">8 月</text>
  </g>

  <path d="M196 212 L290 140 L384 284 L478 284 L570 356 L664 212 L758 356 L836 284"
        fill="none" stroke="#8fd6a8" stroke-width="6"/>
  <g fill="#8fd6a8">
    <circle cx="196" cy="212" r="9"/><circle cx="384" cy="284" r="9"/>
    <circle cx="478" cy="284" r="9"/><circle cx="570" cy="356" r="9"/>
    <circle cx="664" cy="212" r="9"/><circle cx="758" cy="356" r="9"/>
    <circle cx="836" cy="284" r="9"/>
  </g>
  <circle cx="290" cy="140" r="15" fill="#c6f65a" stroke="#061c14" stroke-width="4"/>
  <text x="290" y="116" text-anchor="middle" fill="#c6f65a"
        font-size="25" font-weight="800">迪拜 四强</text>
  <text x="196" y="192" text-anchor="middle" fill="#cfe6d8"
        font-size="20" font-weight="700">澳网 八强</text>
  <!-- ⚠️ 六月那个点必须标出来是**八强**。它在图上是二月之后最高的一个尖峰，
       而这一屏的要点第三条写着「2 月之后再没打进过四强」——不标的话两者读起来
       像在打架，其实八强比四强还差一轮。渲出来看才发现的。 -->
  <text x="664" y="192" text-anchor="middle" fill="#cfe6d8"
        font-size="20" font-weight="700">女王 八强</text>

  <text x="450" y="536" text-anchor="middle" fill="#f4fbf7"
        font-size="30" font-weight="800">半年过去，那条线再没抬起来过</text>
  <text x="450" y="580" text-anchor="middle" fill="#cfe6d8"
        font-size="20" font-weight="700">今年 18 胜 10 负 · 去年整季 48 胜 19 负</text>
</svg>
"""

# A losing streak is the one thing in this deck no photograph can hold: it is
# not a moment, it is the absence of moments. Drawing it also puts the two
# facts that matter side by side — her last win and the start of the streak
# happened at the same tournament, one round apart.
_VENUS_STREAK_DIAGRAM = """
<svg viewBox="0 0 900 580" xmlns="http://www.w3.org/2000/svg">
  <text x="52" y="44" fill="#e7f3ec" font-size="38" font-weight="800">那场胜利之后，十一连败</text>
  <text x="52" y="80" fill="#a9bcb2" font-size="23" font-weight="700">条长＝这一场她拿到的局数占比</text>

  <text x="450" y="110" text-anchor="middle" fill="#a9bcb2"
        font-size="21" font-weight="700">一半</text>
  <line x1="450" y1="120" x2="450" y2="368" stroke="rgba(199,216,208,.5)"
        stroke-width="2" stroke-dasharray="7 7"/>

  <text x="52" y="164" fill="#e7f3ec" font-size="30" font-weight="800">2025.7.22 华盛顿首轮</text>
  <text x="848" y="164" text-anchor="end" fill="#a8cf7d" font-size="30" font-weight="800">6-3 6-4</text>
  <rect x="52" y="180" width="796" height="44" rx="22" fill="rgba(231,243,236,.10)"/>
  <rect x="52" y="180" width="503" height="44" rx="22" fill="#a8cf7d"/>

  <text x="52" y="300" fill="#e7f3ec" font-size="30" font-weight="800">2026.1 奥克兰 · 利内特</text>
  <text x="848" y="300" text-anchor="end" fill="#e7f3ec" font-size="30" font-weight="800">4-6 6-4 2-6</text>
  <rect x="52" y="316" width="796" height="44" rx="22" fill="rgba(231,243,236,.10)"/>
  <rect x="52" y="316" width="341" height="44" rx="22" fill="rgba(231,243,236,.42)"/>

  <text x="52" y="410" fill="#a9bcb2" font-size="24" font-weight="700">
    这是有公开比分的几场里，她咬得最紧的一场
  </text>
  <text x="52" y="444" fill="#a9bcb2" font-size="24" font-weight="700">
    其余各场——辛辛那提、美网、澳网、迈阿密、洪堡——均止步首轮
  </text>

  <rect x="40" y="478" width="820" height="80" rx="14"
        fill="none" stroke="rgba(231,243,236,.6)" stroke-width="3" stroke-dasharray="10 8"/>
  <text x="64" y="516" fill="#e7f3ec" font-size="30" font-weight="800">2026.7.27 华盛顿首轮</text>
  <text x="64" y="546" fill="#a9bcb2" font-size="22" font-weight="700">又是这一站</text>
  <text x="832" y="532" text-anchor="end" fill="#e7f3ec" font-size="46" font-weight="800">？</text>
</svg>
"""

# 「一百二十八个签位怎么分」这件事没有任何一张照片能表达：签表照片能证明
# 某一行写着 WC（那一屏就用照片），但拍不出 104/16/8 这个比例，更拍不出
# 「换成 108+12 或 112+8，外卡那一栏纹丝不动」。规则书 Z.2.e 的构成表本身
# 就是一张图，画出来比念三串数字快得多。
#
# 一屏一个强调色：只有外卡那一段给品牌绿，其余两段一律中性半透明白，靠
# 长度说话；条上一个字都不写，算式写在条的上一行。
_DRAW_SPLIT_DIAGRAM = """
<svg viewBox="0 0 900 580" xmlns="http://www.w3.org/2000/svg">
  <text x="52" y="46" fill="#e7f3ec" font-size="38" font-weight="800">128 个签位，规则书给了三种分法</text>
  <text x="52" y="82" fill="#a9bcb2" font-size="24" font-weight="700">条长＝签位数　绿色＝外卡</text>

  <line x1="795" y1="104" x2="795" y2="474" stroke="rgba(199,216,208,.55)"
        stroke-width="2" stroke-dasharray="8 8"/>

  <text x="52" y="152" fill="#e7f3ec" font-size="30" font-weight="800">直接进入 104　＋　资格赛 16　＋　外卡 8</text>
  <rect x="52"  y="164" width="641" height="54" rx="10" fill="rgba(231,243,236,.34)"/>
  <rect x="701" y="164" width="89"  height="54" rx="10" fill="rgba(231,243,236,.15)"
        stroke="rgba(231,243,236,.34)" stroke-width="1.5"/>
  <rect x="800" y="164" width="48"  height="54" rx="10" fill="#a8cf7d"/>

  <text x="52" y="272" fill="#e7f3ec" font-size="30" font-weight="800">直接进入 108　＋　资格赛 12　＋　外卡 8</text>
  <rect x="52"  y="284" width="666" height="54" rx="10" fill="rgba(231,243,236,.34)"/>
  <rect x="726" y="284" width="64"  height="54" rx="10" fill="rgba(231,243,236,.15)"
        stroke="rgba(231,243,236,.34)" stroke-width="1.5"/>
  <rect x="800" y="284" width="48"  height="54" rx="10" fill="#a8cf7d"/>

  <text x="52" y="392" fill="#e7f3ec" font-size="30" font-weight="800">直接进入 112　＋　资格赛 8　＋　外卡 8</text>
  <rect x="52"  y="404" width="690" height="54" rx="10" fill="rgba(231,243,236,.34)"/>
  <rect x="750" y="404" width="40"  height="54" rx="10" fill="rgba(231,243,236,.15)"
        stroke="rgba(231,243,236,.34)" stroke-width="1.5"/>
  <rect x="800" y="404" width="48"  height="54" rx="10" fill="#a8cf7d"/>

  <text x="52" y="514" fill="#a9bcb2" font-size="25" font-weight="700">
    前两栏一直在变，外卡那一栏三种分法都是 8
  </text>
  <text x="52" y="550" fill="#a9bcb2" font-size="25" font-weight="700">
    资格赛签表另发 8–9 张；一届大满贯发出去的外卡，三十张出头
  </text>
</svg>
"""

# 「空出来的位置给谁」——**照片讲不清的那一类**：它是一条按时刻分岔的流程，
# 不是一个能被拍下来的瞬间。两条路的判据是同一个时刻（资格赛打完那一刻正赛空没空），
# 所以画成一条主干往下分叉。一屏一个强调色：只有「抽签」那一支给品牌绿。
_LUCKY_LOSER_PICK_DIAGRAM = """
<svg viewBox="0 0 900 580" xmlns="http://www.w3.org/2000/svg">
  <text x="450" y="46" text-anchor="middle" fill="#e7f3ec"
        font-size="36" font-weight="800">资格赛打完那一刻，正赛空没空</text>

  <path d="M450 70 L450 150 M210 150 L690 150 M210 150 L210 190 M690 150 L690 190"
        stroke="#9fb4aa" stroke-width="4" fill="none"/>

  <text x="210" y="232" text-anchor="middle" fill="#9fb4aa"
        font-size="28" font-weight="700">还没空出来</text>
  <text x="690" y="232" text-anchor="middle" fill="#c6f65a"
        font-size="28" font-weight="700">已经空着了</text>
  <text x="210" y="282" text-anchor="middle" fill="#e7f3ec"
        font-size="33" font-weight="800">按排名排队</text>
  <text x="690" y="282" text-anchor="middle" fill="#e7f3ec"
        font-size="33" font-weight="800">前两名抽签</text>

  <rect x="96"  y="316" width="228" height="54" rx="10" fill="rgba(231,243,236,.34)"/>
  <rect x="96"  y="384" width="228" height="54" rx="10" fill="rgba(231,243,236,.12)"
        stroke="rgba(231,243,236,.30)" stroke-width="1.5"/>
  <rect x="96"  y="452" width="228" height="54" rx="10" fill="rgba(231,243,236,.12)"
        stroke="rgba(231,243,236,.30)" stroke-width="1.5"/>
  <text x="210" y="552" text-anchor="middle" fill="#9fb4aa"
        font-size="27" font-weight="700">排最前的那个进</text>

  <rect x="576" y="316" width="106" height="54" rx="10" fill="rgba(231,243,236,.12)"
        stroke="#c6f65a" stroke-width="2"/>
  <rect x="698" y="316" width="106" height="54" rx="10" fill="rgba(231,243,236,.12)"
        stroke="#c6f65a" stroke-width="2"/>
  <path d="M629 378 L690 430 M751 378 L690 430" stroke="#9fb4aa"
        stroke-width="3" fill="none" stroke-dasharray="7 7"/>
  <rect x="637" y="436" width="106" height="54" rx="10" fill="#c6f65a"/>
  <text x="690" y="552" text-anchor="middle" fill="#c6f65a"
        font-size="27" font-weight="700">抽中的那个进</text>
</svg>
"""

# 「大满贯七轮，第四轮到顶」——同样拍不出来：它是一个**没有发生过**的纪录。
# 条上一个字都不写（轮次标在条的上一行），一屏一个强调色。
_LUCKY_LOSER_WALL_DIAGRAM = """
<svg viewBox="0 0 900 520" xmlns="http://www.w3.org/2000/svg">
  <text x="450" y="46" text-anchor="middle" fill="#e7f3ec"
        font-size="36" font-weight="800">大满贯打七轮，他们最远只到第四轮</text>
  <text x="450" y="90" text-anchor="middle" fill="#9fb4aa"
        font-size="27" font-weight="700">绿色＝有人到过　空格＝至今没有人</text>

  <g fill="#9fb4aa" font-size="26" font-weight="700" text-anchor="middle">
    <text x="118" y="186">首轮</text>
    <text x="228" y="186">2 轮</text>
    <text x="338" y="186">3 轮</text>
    <text x="448" y="186">4 轮</text>
    <text x="562" y="186">8 强</text>
    <text x="672" y="186">4 强</text>
    <text x="782" y="186">决赛</text>
  </g>

  <rect x="68"  y="206" width="100" height="88" rx="12" fill="#c6f65a"/>
  <rect x="178" y="206" width="100" height="88" rx="12" fill="#c6f65a"/>
  <rect x="288" y="206" width="100" height="88" rx="12" fill="#c6f65a"/>
  <rect x="398" y="206" width="100" height="88" rx="12" fill="#c6f65a"/>
  <rect x="512" y="206" width="100" height="88" rx="12" fill="rgba(231,243,236,.10)"
        stroke="rgba(231,243,236,.34)" stroke-width="2"/>
  <rect x="622" y="206" width="100" height="88" rx="12" fill="rgba(231,243,236,.10)"
        stroke="rgba(231,243,236,.34)" stroke-width="2"/>
  <rect x="732" y="206" width="100" height="88" rx="12" fill="rgba(231,243,236,.10)"
        stroke="rgba(231,243,236,.34)" stroke-width="2"/>

  <line x1="505" y1="190" x2="505" y2="310" stroke="#e7f3ec"
        stroke-width="4" stroke-dasharray="10 8"/>
  <text x="505" y="352" text-anchor="middle" fill="#e7f3ec"
        font-size="31" font-weight="800">这条线还没人越过</text>

  <text x="450" y="430" text-anchor="middle" fill="#9fb4aa"
        font-size="27" font-weight="700">摸到第 4 轮的：1995 诺曼 · 2023 阿瓦涅相</text>
  <text x="450" y="472" text-anchor="middle" fill="#9fb4aa"
        font-size="27" font-weight="700">2025 利斯 · 2025 谢拉 · 2026 德容</text>
</svg>
"""


# 大满贯的递补顺序——它是一条流程，没有任何一张照片能表达。
# 出处：2026 Grand Slam Rule Book（ITF）Article III.h「Lucky Losers and
# Substitutions」：最后一轮输掉的人里排名最高的四个**抽签**定顺序，之后按排名；
# 每天签到截止是当天第一场开打前半小时；男子五分钟内准备上场。
# 「美网用扑克筹码抽」「今年第一天九女五男」出自 ESPN 2026-09-02 那篇现场稿
# （裁判长办公室，10:30 闹钟一响就收表）。一屏一个强调色。
_LL_SLAM_PICK_DIAGRAM = """
<svg viewBox="0 0 900 600" xmlns="http://www.w3.org/2000/svg">
  <text x="450" y="44" text-anchor="middle" fill="#f4fbf7"
        font-size="36" font-weight="800">大满贯的空位，按这个顺序给</text>
  <text x="450" y="80" text-anchor="middle" fill="#cfe6d8"
        font-size="23" font-weight="700">资格赛最后一轮输掉的 16 个人</text>

  <rect x="48" y="104" width="804" height="118" rx="14"
        fill="rgba(143,214,168,.16)"/>
  <text x="72" y="140" fill="#cfe6d8" font-size="22" font-weight="700">第一步</text>
  <text x="72" y="182" fill="#f4fbf7" font-size="30" font-weight="800">排名最高的 4 个人，抽签定顺序</text>
  <text x="72" y="210" fill="#cfe6d8" font-size="21" font-weight="700">美网用的是扑克筹码　·　第 5 个起按排名排队</text>

  <rect x="48" y="240" width="804" height="118" rx="14"
        fill="rgba(207,230,216,.07)" stroke="rgba(207,230,216,.30)" stroke-width="2"/>
  <text x="72" y="276" fill="#cfe6d8" font-size="22" font-weight="700">每天早上</text>
  <text x="72" y="318" fill="#f4fbf7" font-size="30" font-weight="800">第一场开打前半小时，到裁判长办公室签到</text>
  <text x="72" y="346" fill="#cfe6d8" font-size="21" font-weight="700">今年美网正赛第一天：截止 10:30，签到的有 9 女 5 男</text>

  <rect x="48" y="376" width="804" height="118" rx="14"
        fill="rgba(207,230,216,.07)" stroke="rgba(207,230,216,.30)" stroke-width="2"/>
  <text x="72" y="412" fill="#cfe6d8" font-size="22" font-weight="700">然后等</text>
  <text x="72" y="454" fill="#f4fbf7" font-size="30" font-weight="800">留在场馆里，有人退赛就顶上</text>
  <text x="72" y="482" fill="#cfe6d8" font-size="21" font-weight="700">男子 5 分钟内准备好　·　第一轮打完就不再递补</text>

  <rect x="48" y="514" width="804" height="64" rx="14"
        fill="rgba(198,246,90,.10)" stroke="#c6f65a" stroke-width="2" stroke-dasharray="8 6"/>
  <text x="450" y="556" text-anchor="middle" fill="#c6f65a"
        font-size="27" font-weight="800">2026 美网第一天：14 个人签到，空出来 1 个位置</text>
</svg>
"""

# 奖金那一屏：一张阶梯。数出自 Flashscore 的 2026 美网奖金表（资格赛末轮
# 66,000 / 首轮 140,000 / 次轮 190,000 / 第三轮 290,000 / 第四轮 480,000 /
# 八强 780,000 美元）；「现场退赛拿首轮一半」出自 2026 Grand Slam Rule Book
# Article I（2018 年起执行，ESPN 2017-11 那篇解读）。条上不写字，
# 数字钉在右边（`text-anchor="end"`），一屏一个强调色。
_LL_MONEY_DIAGRAM = """
<svg viewBox="0 0 900 600" xmlns="http://www.w3.org/2000/svg">
  <text x="450" y="44" text-anchor="middle" fill="#f4fbf7"
        font-size="36" font-weight="800">2026 美网单打奖金（美元）</text>
  <text x="450" y="80" text-anchor="middle" fill="#cfe6d8"
        font-size="23" font-weight="700">递补进正赛，起点就从资格赛末轮跳到首轮</text>

  <g font-size="26" font-weight="700">
    <text x="72" y="140" fill="#cfe6d8">资格赛末轮输</text>
    <rect x="290" y="118" width="62" height="30" rx="8" fill="rgba(207,230,216,.34)"/>
    <text x="852" y="140" text-anchor="end" fill="#cfe6d8">66,000</text>

    <text x="72" y="196" fill="#f4fbf7">正赛首轮输</text>
    <rect x="290" y="174" width="131" height="30" rx="8" fill="#c6f65a"/>
    <text x="852" y="196" text-anchor="end" fill="#c6f65a" font-weight="800">140,000</text>

    <text x="72" y="252" fill="#f4fbf7">第二轮输</text>
    <rect x="290" y="230" width="178" height="30" rx="8" fill="#8fd6a8"/>
    <text x="852" y="252" text-anchor="end" fill="#f4fbf7">190,000</text>

    <text x="72" y="308" fill="#f4fbf7">第三轮输</text>
    <rect x="290" y="286" width="272" height="30" rx="8" fill="#8fd6a8"/>
    <text x="852" y="308" text-anchor="end" fill="#f4fbf7">290,000</text>

    <text x="72" y="364" fill="#f4fbf7">第四轮输</text>
    <rect x="290" y="342" width="450" height="30" rx="8" fill="#8fd6a8"/>
    <text x="852" y="364" text-anchor="end" fill="#f4fbf7">480,000</text>
  </g>

  <rect x="48" y="404" width="804" height="170" rx="14"
        fill="rgba(198,246,90,.10)" stroke="#c6f65a" stroke-width="2" stroke-dasharray="8 6"/>
  <text x="72" y="442" fill="#c6f65a" font-size="24" font-weight="800">退赛那一头：2018 年起的规矩</text>
  <text x="72" y="484" fill="#f4fbf7" font-size="27" font-weight="800">开赛前在现场被赛会医生认定不能打，退赛拿首轮的一半</text>
  <text x="72" y="522" fill="#cfe6d8" font-size="22" font-weight="700">今年美网就是 70,000 美元　·　每人每年最多用两次</text>
  <text x="72" y="556" fill="#cfe6d8" font-size="22" font-weight="700">顶上来的幸运落败者，按正赛打到的轮次拿钱</text>
</svg>
"""

# 「第四轮是墙」——同一堵墙上一期画过（`_LUCKY_LOSER_WALL_DIAGRAM`），这一期
# 把人数摆上去：女子那七个是 WTA 官方数的（谢拉那篇：the seventh lucky loser
# in the Open Era to reach the women's singles Round of 16），男子那一栏
# 澳网官方 2025-01 数到 12 个，之后加德容；「男女加起来二十个上下」是
# 两个官方源相加，两个源对女子的计数差一个，所以旁白和图上都不说死。
# 「零人进八强」两个源：Olympics.com 2026-06 德容那篇（one win short of the
# first lucky loser ever to reach a men's Grand Slam quarter-final）、
# WTA 谢拉那篇（女子最远第四轮）。
_LL_WALL_COUNT_DIAGRAM = """
<svg viewBox="0 0 900 580" xmlns="http://www.w3.org/2000/svg">
  <text x="450" y="44" text-anchor="middle" fill="#f4fbf7"
        font-size="36" font-weight="800">公开赛年代，幸运落败者在大满贯走到哪儿</text>
  <text x="450" y="80" text-anchor="middle" fill="#cfe6d8"
        font-size="23" font-weight="700">绿格＝有人到过　·　数字＝到过这一轮之后没再往前的人</text>

  <g fill="#cfe6d8" font-size="24" font-weight="700" text-anchor="middle">
    <text x="118" y="150">首轮</text>
    <text x="228" y="150">2 轮</text>
    <text x="338" y="150">3 轮</text>
    <text x="448" y="150">4 轮</text>
    <text x="562" y="150">8 强</text>
    <text x="672" y="150">4 强</text>
    <text x="782" y="150">决赛</text>
  </g>

  <rect x="68"  y="170" width="100" height="96" rx="12" fill="#8fd6a8"/>
  <rect x="178" y="170" width="100" height="96" rx="12" fill="#8fd6a8"/>
  <rect x="288" y="170" width="100" height="96" rx="12" fill="#8fd6a8"/>
  <rect x="398" y="170" width="100" height="96" rx="12" fill="#c6f65a"/>
  <rect x="512" y="170" width="100" height="96" rx="12" fill="rgba(207,230,216,.08)"
        stroke="rgba(207,230,216,.34)" stroke-width="2"/>
  <rect x="622" y="170" width="100" height="96" rx="12" fill="rgba(207,230,216,.08)"
        stroke="rgba(207,230,216,.34)" stroke-width="2"/>
  <rect x="732" y="170" width="100" height="96" rx="12" fill="rgba(207,230,216,.08)"
        stroke="rgba(207,230,216,.34)" stroke-width="2"/>

  <text x="448" y="232" text-anchor="middle" fill="#062018"
        font-size="40" font-weight="800">≈20</text>
  <text x="562" y="232" text-anchor="middle" fill="#f4fbf7"
        font-size="40" font-weight="800">0</text>
  <text x="672" y="232" text-anchor="middle" fill="#cfe6d8"
        font-size="40" font-weight="800">0</text>
  <text x="782" y="232" text-anchor="middle" fill="#cfe6d8"
        font-size="40" font-weight="800">0</text>

  <line x1="505" y1="160" x2="505" y2="290" stroke="#f4fbf7"
        stroke-width="4" stroke-dasharray="10 8"/>
  <text x="505" y="330" text-anchor="middle" fill="#f4fbf7"
        font-size="30" font-weight="800">这条线，男女都还没人越过</text>

  <text x="72" y="398" fill="#cfe6d8" font-size="24" font-weight="700">女子 · WTA 数的 7 个</text>
  <text x="72" y="436" fill="#f4fbf7" font-size="25" font-weight="700">1980 年到 1993 年 4 个　·　2023 法网 阿瓦涅相</text>
  <text x="72" y="472" fill="#f4fbf7" font-size="25" font-weight="700">2025 澳网 利斯　·　2025 温网 谢拉</text>

  <text x="72" y="524" fill="#cfe6d8" font-size="24" font-weight="700">男子 · 最近三个</text>
  <text x="72" y="560" fill="#f4fbf7" font-size="25" font-weight="700">2014 澳网 罗贝尔　·　2022 美网 穆泰　·　2026 法网 德容</text>
</svg>
"""


#: 「保护排名」到底替你做什么、不替你做什么。这件事没有任何一张照片能表达——
#: 它是一张权限表，不是一个瞬间。两栏对照，只给"能用"那一栏上品牌绿。
_PR_SCOPE_DIAGRAM = """
<svg viewBox="0 0 900 520" xmlns="http://www.w3.org/2000/svg">
  <text x="450" y="46" text-anchor="middle" fill="#e7f3ec"
        font-size="36" font-weight="800">它替你报名，别的一概不管</text>
  <text x="450" y="90" text-anchor="middle" fill="#9fb4aa"
        font-size="27" font-weight="700">绿色＝可以用它　空格＝一律按真实排名</text>

  <text x="245" y="156" text-anchor="middle" fill="#c6f65a"
        font-size="30" font-weight="800">能用</text>
  <text x="655" y="156" text-anchor="middle" fill="#9fb4aa"
        font-size="30" font-weight="800">不能用</text>

  <rect x="70" y="182" width="350" height="76" rx="12" fill="#c6f65a"/>
  <text x="245" y="230" text-anchor="middle" fill="#0d2a1c"
        font-size="29" font-weight="800">报名正赛</text>
  <rect x="70" y="272" width="350" height="76" rx="12" fill="#c6f65a"/>
  <text x="245" y="320" text-anchor="middle" fill="#0d2a1c"
        font-size="29" font-weight="800">报名资格赛</text>
  <rect x="70" y="362" width="350" height="76" rx="12" fill="#c6f65a"/>
  <text x="245" y="410" text-anchor="middle" fill="#0d2a1c"
        font-size="29" font-weight="800">特殊豁免位</text>

  <rect x="480" y="182" width="350" height="76" rx="12" fill="rgba(231,243,236,.10)"
        stroke="rgba(231,243,236,.34)" stroke-width="2"/>
  <text x="655" y="230" text-anchor="middle" fill="#e7f3ec"
        font-size="29" font-weight="800">种子</text>
  <rect x="480" y="272" width="350" height="76" rx="12" fill="rgba(231,243,236,.10)"
        stroke="rgba(231,243,236,.34)" stroke-width="2"/>
  <text x="655" y="320" text-anchor="middle" fill="#e7f3ec"
        font-size="29" font-weight="800">幸运落败者顺位</text>
  <rect x="480" y="362" width="350" height="76" rx="12" fill="rgba(231,243,236,.10)"
        stroke="rgba(231,243,236,.34)" stroke-width="2"/>
  <text x="655" y="410" text-anchor="middle" fill="#e7f3ec"
        font-size="29" font-weight="800">你的世界排名</text>

  <text x="450" y="490" text-anchor="middle" fill="#9fb4aa"
        font-size="27" font-weight="700">ATP 规则书原话：for Entry, Not Seeding</text>
</svg>
"""

#: 26 周为什么不能拆。两截各自量、各自不够，而合计比门槛还多——
#: 这个"加起来够了却一分不算"只有并排画出来才一眼看得懂。
#: 横轴 0–32 周映射到 x 150–780，即 1 周 ≈ 19.7px；26 周落在 x=662。
_PR_GAP_DIAGRAM = """
<svg viewBox="0 0 900 560" xmlns="http://www.w3.org/2000/svg">
  <text x="450" y="48" text-anchor="middle" fill="#e7f3ec"
        font-size="36" font-weight="800">26 周必须是连着的一段</text>
  <text x="450" y="92" text-anchor="middle" fill="#9fb4aa"
        font-size="27" font-weight="700">虚线＝门槛　中网那两场把它切成了两截</text>

  <text x="60" y="162" fill="#9fb4aa" font-size="27" font-weight="700">温网结束 → 中网复出</text>
  <rect x="60" y="180" width="211" height="86" rx="12" fill="rgba(231,243,236,.18)"
        stroke="rgba(231,243,236,.38)" stroke-width="2"/>
  <text x="291" y="236" fill="#e7f3ec" font-size="30" font-weight="800">10.7 周</text>

  <text x="60" y="308" fill="#9fb4aa" font-size="27" font-weight="700">中网结束 → 多哈复出</text>
  <rect x="60" y="340" width="357" height="86" rx="12" fill="rgba(231,243,236,.18)"
        stroke="rgba(231,243,236,.38)" stroke-width="2"/>
  <text x="437" y="396" fill="#e7f3ec" font-size="30" font-weight="800">18.1 周</text>

  <line x1="572" y1="150" x2="572" y2="446" stroke="#e7f3ec"
        stroke-width="4" stroke-dasharray="10 8"/>
  <text x="572" y="484" text-anchor="middle" fill="#e7f3ec"
        font-size="30" font-weight="800">26 周</text>

  <text x="450" y="538" text-anchor="middle" fill="#c6f65a"
        font-size="32" font-weight="800">两截加起来 28.8 周，一分不算</text>
</svg>
"""


#: 手术之后那个春天，德约科维奇的排名一路往下。照片拍不出「排名」，
#: 而这条片子的第一段全靠这个数字的分量——12 年来第一次跌出前 20。
_MIDDLE_FALL_DIAGRAM = """
<svg viewBox="0 0 900 520" xmlns="http://www.w3.org/2000/svg">
  <text x="450" y="46" text-anchor="middle" fill="#e7f3ec"
        font-size="36" font-weight="800">手术之后的那个春天</text>
  <text x="450" y="90" text-anchor="middle" fill="#9fb4aa"
        font-size="27" font-weight="700">他的世界排名，2018 年 2 月到 5 月</text>

  <polyline points="120,160 300,160 300,250 520,250 520,340 780,340"
            fill="none" stroke="#c6f65a" stroke-width="7"
            stroke-linejoin="round" stroke-linecap="round"/>
  <circle cx="120" cy="160" r="11" fill="#c6f65a"/>
  <circle cx="300" cy="250" r="11" fill="#c6f65a"/>
  <circle cx="520" cy="340" r="11" fill="#c6f65a"/>
  <circle cx="780" cy="340" r="13" fill="#c6f65a"/>

  <text x="120" y="140" fill="#e7f3ec" font-size="29" font-weight="800">第 14</text>
  <text x="300" y="300" fill="#e7f3ec" font-size="29" font-weight="800">第 18</text>
  <text x="540" y="392" fill="#e7f3ec" font-size="29" font-weight="800">第 22</text>

  <text x="120" y="440" fill="#9fb4aa" font-size="26" font-weight="700">2 月动刀</text>
  <text x="272" y="440" fill="#9fb4aa" font-size="26" font-weight="700">马德里</text>
  <text x="492" y="440" fill="#9fb4aa" font-size="26" font-weight="700">罗马</text>

  <text x="450" y="496" text-anchor="middle" fill="#e7f3ec"
        font-size="31" font-weight="800">上一次跌出前 20，是 2006 年 10 月</text>
</svg>
"""

#: 两条轨迹并排。这是整条片子的论点，而且**没有任何一张照片能表达**——
#: 它要同时呈现两个人、四年时间，以及「中段重叠」这件事本身。
#: 一屏一个强调色：回来的那条给品牌绿，没回来的那条留中性白。
_MIDDLE_SAME_DIAGRAM = """
<svg viewBox="0 0 900 500" xmlns="http://www.w3.org/2000/svg">
  <text x="450" y="46" text-anchor="middle" fill="#e7f3ec"
        font-size="36" font-weight="800">两条路，前半段一模一样</text>
  <text x="450" y="90" text-anchor="middle" fill="#9fb4aa"
        font-size="27" font-weight="700">横轴＝手术之后过了多久</text>

  <rect x="96" y="126" width="212" height="286" rx="14"
        fill="rgba(231,243,236,.10)" stroke="rgba(231,243,236,.30)" stroke-width="2"/>
  <text x="202" y="176" text-anchor="middle" fill="#e7f3ec"
        font-size="28" font-weight="800">这一段</text>
  <text x="202" y="214" text-anchor="middle" fill="#e7f3ec"
        font-size="28" font-weight="800">分不出来</text>

  <polyline points="120,340 200,398 292,376 470,254 700,220 812,220"
            fill="none" stroke="#c6f65a" stroke-width="7"
            stroke-linejoin="round" stroke-linecap="round"/>
  <text x="612" y="166" fill="#c6f65a" font-size="30" font-weight="800">德约科维奇</text>
  <text x="612" y="202" fill="#c6f65a" font-size="26" font-weight="700">拿了温网</text>

  <polyline points="120,340 200,398 294,380 434,326 566,356 700,414 812,420"
            fill="none" stroke="rgba(231,243,236,.62)" stroke-width="7"
            stroke-dasharray="14 10" stroke-linejoin="round" stroke-linecap="round"/>
  <text x="640" y="326" fill="#e7f3ec" font-size="30" font-weight="800">锦织圭</text>
  <text x="640" y="362" fill="#9fb4aa" font-size="26" font-weight="700">再没回去</text>

  <text x="112" y="466" fill="#9fb4aa" font-size="26" font-weight="700">动刀</text>
  <text x="424" y="466" fill="#9fb4aa" font-size="26" font-weight="700">半年</text>
  <text x="676" y="466" fill="#9fb4aa" font-size="26" font-weight="700">三四年</text>
</svg>
"""


#: 老规矩里的「打够了就可以少打」——2022 版 ATP 规则书 1.08，逐字：
#: `A player's number of ATP Tour Masters 1000 commitment tournaments shall be
#: reduced by one (1) tournament for reaching each of the following milestones:
#: 600 matches / 12 years of service / 30 years of age`，接着一句
#: `If all three (3) conditions are met then the player has a complete exemption`。
#: **注意最后一档不是 8−3＝5，是直接归零**——这个跳跃是文字列不出来的，
#: 三根条一比就看见：前两档只少一站，第三档整条空掉。
#: 几何：横轴 0–8 站映射到 x 250–810，即 1 站 = 70px。
#: 一年下来，参赛国是怎么从 157 收到 8 的。照片拍不出「漏斗」这件事本身，
#: 而这条片子的第 ① 屏就是在回答「八张门票哪儿来的」。
#: 几何：底槽固定 500px＝157 国，填充按真实比例（1 国 = 3.18px），所以
#: 「28 队」那条只有 89px、「8 队」那条只剩 26px——越往下越窄这一层是
#: 文字列不出来的，画出来才一眼看见「这条路有多挤」。


#: 戴维斯杯的四层楼。⚠️ 这张图专治一个常见的记反：**资格赛在世界组上面**
#: （CLAUDE.md「戴维斯杯的档次」那条记过一次），名字听着像预赛，实际是
#: 离奖杯最近的那一层。照片讲不清层级和升降级，只能画。


_EXEMPTION_LADDER_DIAGRAM = """
<svg viewBox="0 0 900 560" xmlns="http://www.w3.org/2000/svg">
  <text x="450" y="46" text-anchor="middle" fill="#e7f3ec"
        font-size="36" font-weight="800">打够了，就可以少打</text>
  <text x="450" y="92" text-anchor="middle" fill="#9fb4aa"
        font-size="26" font-weight="700">三条里程碑：正赛 600 场　服务 12 年　年满 30 岁</text>

  <text x="250" y="136" fill="#9fb4aa" font-size="24" font-weight="700">本来要打的 8 站</text>

  <text x="60" y="196" fill="#9fb4aa" font-size="28" font-weight="700">达成 1 条</text>
  <rect x="250" y="154" width="500" height="62" rx="10" fill="rgba(231,243,236,.08)"
        stroke="rgba(231,243,236,.22)" stroke-width="2"/>
  <rect x="250" y="154" width="438" height="62" rx="10" fill="rgba(231,243,236,.32)"/>
  <text x="870" y="196" text-anchor="end" fill="#e7f3ec"
        font-size="30" font-weight="800">7 站</text>

  <text x="60" y="294" fill="#9fb4aa" font-size="28" font-weight="700">达成 2 条</text>
  <rect x="250" y="252" width="500" height="62" rx="10" fill="rgba(231,243,236,.08)"
        stroke="rgba(231,243,236,.22)" stroke-width="2"/>
  <rect x="250" y="252" width="375" height="62" rx="10" fill="rgba(231,243,236,.32)"/>
  <text x="870" y="294" text-anchor="end" fill="#e7f3ec"
        font-size="30" font-weight="800">6 站</text>

  <text x="60" y="392" fill="#c6f65a" font-size="28" font-weight="800">三条全占</text>
  <rect x="250" y="350" width="500" height="62" rx="10" fill="none"
        stroke="#c6f65a" stroke-width="3" stroke-dasharray="12 9"/>
  <text x="870" y="392" text-anchor="end" fill="#c6f65a"
        font-size="30" font-weight="800">0 站</text>

  <text x="450" y="470" text-anchor="middle" fill="#9fb4aa"
        font-size="25" font-weight="700">2023 年起 ATP 取消了这套，只有 2022 年底前挣到的人还留着</text>
  <text x="450" y="532" text-anchor="middle" fill="#c6f65a"
        font-size="32" font-weight="800">可它管的是「用不用报名」</text>
</svg>
"""


#: 缺席强制大师赛的奖金池扣减阶梯（ATP 2026 规则书 1.08.H.1.f 的那张表）。
#: 照片拍不出「罚了多少」，而这条片子的全部落点就是那个数。
#: 深色＝无论如何都要扣的，浅色＝到场做推广活动能拿回来的——规则书给的三档是
#: 缺 1 站 25%→12.5%（做 1 次）、缺 2 站 50%→25%（做 2 次）、缺 3 站 75%→50%，
#: 缺 4 站及以上一律 100% 且没有减免。**浅色那截越往下越短，到第四行归零**，
#: 这一层「越躲越买不回来」是文字列不出来的，画出来才一眼看见。
#: 几何：横轴 0–100% 映射到 x 210–730，即 1% = 5.2px。
_MANDATORY_BILL_DIAGRAM = """
<svg viewBox="0 0 900 570" xmlns="http://www.w3.org/2000/svg">
  <text x="450" y="46" text-anchor="middle" fill="#e7f3ec"
        font-size="36" font-weight="800">缺席强制赛，奖金池扣多少</text>
  <text x="450" y="92" text-anchor="middle" fill="#9fb4aa"
        font-size="26" font-weight="700">深色＝一定要扣的　浅色＝到场做推广能拿回来的</text>

  <text x="60" y="212" fill="#9fb4aa" font-size="28" font-weight="700">缺 1 站</text>
  <rect x="210" y="170" width="65" height="62" rx="10" fill="rgba(231,243,236,.30)"/>
  <rect x="275" y="170" width="65" height="62" rx="10" fill="rgba(231,243,236,.10)"
        stroke="rgba(231,243,236,.30)" stroke-width="2" stroke-dasharray="8 6"/>
  <text x="870" y="212" text-anchor="end" fill="#e7f3ec"
        font-size="30" font-weight="800">−25%</text>

  <text x="60" y="296" fill="#9fb4aa" font-size="28" font-weight="700">缺 2 站</text>
  <rect x="210" y="254" width="130" height="62" rx="10" fill="rgba(231,243,236,.30)"/>
  <rect x="340" y="254" width="130" height="62" rx="10" fill="rgba(231,243,236,.10)"
        stroke="rgba(231,243,236,.30)" stroke-width="2" stroke-dasharray="8 6"/>
  <text x="870" y="296" text-anchor="end" fill="#e7f3ec"
        font-size="30" font-weight="800">−50%</text>

  <text x="60" y="380" fill="#9fb4aa" font-size="28" font-weight="700">缺 3 站</text>
  <rect x="210" y="338" width="260" height="62" rx="10" fill="rgba(231,243,236,.30)"/>
  <rect x="470" y="338" width="130" height="62" rx="10" fill="rgba(231,243,236,.10)"
        stroke="rgba(231,243,236,.30)" stroke-width="2" stroke-dasharray="8 6"/>
  <text x="870" y="380" text-anchor="end" fill="#e7f3ec"
        font-size="30" font-weight="800">−75%</text>

  <text x="60" y="464" fill="#9fb4aa" font-size="28" font-weight="700">缺 4 站</text>
  <rect x="210" y="422" width="520" height="62" rx="10" fill="rgba(231,243,236,.30)"/>
  <text x="870" y="464" text-anchor="end" fill="#e7f3ec"
        font-size="30" font-weight="800">−100%</text>

  <text x="450" y="548" text-anchor="middle" fill="#c6f65a"
        font-size="32" font-weight="800">排名那一笔记 0，推广活动一分赎不回</text>
</svg>
"""


#: 辛辛那提这个零和多伦多那个零不是同一回事。照片拍不出「去年这里排名进账
#: 多少、今年进账多少」，而这条片子唯一的落点就是这个对比：多伦多的零换掉的
#: 是去年同一站**也是零**（净变化为零），辛辛那提的零换掉的是去年那站**真的
#: 打进了决赛**。虚线空槽＝零分（呼应 `_EXEMPTION_LADDER_DIAGRAM` 里「0 站」
#: 同一种画法），实心条＝真实战绩。
_CINCINNATI_AGAIN_DIAGRAM = """
<svg viewBox="0 0 900 480" xmlns="http://www.w3.org/2000/svg">
  <text x="450" y="46" text-anchor="middle" fill="#e7f3ec"
        font-size="36" font-weight="800">辛辛那提，去年和今年</text>
  <text x="450" y="90" text-anchor="middle" fill="#9fb4aa"
        font-size="26" font-weight="700">同一站，两种结局都要算进排名</text>

  <text x="60" y="212" fill="#9fb4aa" font-size="28" font-weight="700">2025</text>
  <rect x="220" y="170" width="560" height="62" rx="10" fill="rgba(231,243,236,.30)"/>
  <text x="240" y="212" fill="#e7f3ec" font-size="27" font-weight="800">打进决赛，0 比 5 时因病退赛</text>

  <text x="60" y="326" fill="#c6f65a" font-size="28" font-weight="800">2026</text>
  <rect x="220" y="284" width="560" height="62" rx="10" fill="none"
        stroke="#c6f65a" stroke-width="3" stroke-dasharray="12 9"/>
  <text x="870" y="326" text-anchor="end" fill="#c6f65a"
        font-size="30" font-weight="800">0</text>

  <text x="450" y="410" text-anchor="middle" fill="#9fb4aa"
        font-size="25" font-weight="700">多伦多那个零，换掉的是去年同一站也是零</text>
  <text x="450" y="452" text-anchor="middle" fill="#c6f65a"
        font-size="32" font-weight="800">这一次，换掉的是一场决赛</text>
</svg>
"""


#: 三条报名截止线。条文写在两本规则书里（WTA 2026 第三节、ATP 2026 的 7.03），
#: 大满贯六周、巡回赛正赛四周、资格赛三周——**条越长＝要提前越久报名**。
#: 照片拍不出「一条画在六周之前的线」，而这条片子的全部落点就是那条线。
#: 几何：赛事周周一钉在 x=800，往左每周 90px。
_ENTRY_DEADLINE_DIAGRAM = """
<svg viewBox="0 0 900 500" xmlns="http://www.w3.org/2000/svg">
  <text x="450" y="46" text-anchor="middle" fill="#e7f3ec"
        font-size="36" font-weight="800">名单在开赛前多久就定了</text>
  <text x="450" y="90" text-anchor="middle" fill="#9fb4aa"
        font-size="26" font-weight="700">条越长＝要提前越久报名</text>

  <text x="60" y="176" fill="#c6f65a" font-size="28" font-weight="800">大满贯正赛</text>
  <rect x="260" y="140" width="540" height="54" rx="10" fill="rgba(198,246,90,.26)"
        stroke="#c6f65a" stroke-width="2"/>
  <text x="272" y="176" fill="#c6f65a" font-size="30" font-weight="800">6 周</text>

  <text x="60" y="266" fill="#9fb4aa" font-size="28" font-weight="700">巡回赛正赛</text>
  <rect x="440" y="230" width="360" height="54" rx="10" fill="rgba(231,243,236,.28)"/>
  <text x="452" y="266" fill="#e7f3ec" font-size="30" font-weight="800">4 周</text>

  <text x="60" y="356" fill="#9fb4aa" font-size="28" font-weight="700">资格赛</text>
  <rect x="530" y="320" width="270" height="54" rx="10" fill="rgba(231,243,236,.28)"/>
  <text x="542" y="356" fill="#e7f3ec" font-size="30" font-weight="800">3 周</text>

  <line x1="800" y1="120" x2="800" y2="394" stroke="#e7f3ec" stroke-width="3"/>
  <text x="800" y="112" text-anchor="end" fill="#9fb4aa"
        font-size="24" font-weight="700">赛事周周一</text>

  <text x="450" y="472" text-anchor="middle" fill="#c6f65a"
        font-size="32" font-weight="800">之后涨的用不上，跌的也不还</text>
</svg>
"""


#: 2026 美网那张名单在 7 月 20 日那天的样子。一条排名轴、一道直入线、三个点——
#: 「差了 22 位」和「差了 46 位」这种距离感，文字列不出来，画出来一眼就看见。
#: 几何：排名 1 在 x=180，排名 160 在 x=820，即 1 位 = 4.025px。
_ENTRY_CUTLINE_DIAGRAM = """
<svg viewBox="0 0 900 470" xmlns="http://www.w3.org/2000/svg">
  <text x="450" y="46" text-anchor="middle" fill="#e7f3ec"
        font-size="36" font-weight="800">7 月 20 日那天的男子名单</text>
  <text x="450" y="90" text-anchor="middle" fill="#9fb4aa"
        font-size="26" font-weight="700">虚线左边直入正赛，右边不在名单上</text>

  <line x1="180" y1="250" x2="820" y2="250" stroke="rgba(231,243,236,.30)" stroke-width="4"/>
  <text x="180" y="300" text-anchor="middle" fill="#9fb4aa" font-size="24" font-weight="700">第 1</text>

  <line x1="582" y1="150" x2="582" y2="330" stroke="#c6f65a"
        stroke-width="4" stroke-dasharray="11 8"/>
  <text x="582" y="138" text-anchor="middle" fill="#c6f65a"
        font-size="30" font-weight="800">直入线 101</text>

  <circle cx="582" cy="250" r="12" fill="#c6f65a"/>
  <text x="560" y="300" text-anchor="end" fill="#e7f3ec" font-size="24" font-weight="700">科梅萨尼亚</text>

  <circle cx="671" cy="250" r="12" fill="rgba(231,243,236,.72)"/>
  <text x="671" y="358" text-anchor="middle" fill="#e7f3ec" font-size="26" font-weight="800">郑钦文 123</text>

  <circle cx="768" cy="250" r="12" fill="rgba(231,243,236,.72)"/>
  <text x="768" y="300" text-anchor="middle" fill="#e7f3ec" font-size="26" font-weight="800">德雷珀 147</text>

  <text x="450" y="440" text-anchor="middle" fill="#c6f65a"
        font-size="32" font-weight="800">名单只认这一天的排名</text>
</svg>
"""


#: 同一周、同一片大陆的两站，种子表并排。**这一屏要一眼推翻的是「低级别对手更强」**——
#: ATP250 的 8 号种子比挑战赛的 1 号种子还高 36 位。照片拍不出「一张签表有多深」。
#: 几何：排名 1 在 x=150，排名 160 在 x=830，即 1 位 = 4.25px。
_CLIMB_FIELD_DIAGRAM = """
<svg viewBox="0 0 900 540" xmlns="http://www.w3.org/2000/svg">
  <text x="450" y="46" text-anchor="middle" fill="#e7f3ec"
        font-size="36" font-weight="800">同一周，两站的种子有多强</text>
  <text x="450" y="90" text-anchor="middle" fill="#9fb4aa"
        font-size="26" font-weight="700">左边＝排名越高　每条的两端是 1 号种子和 8 号种子</text>

  <text x="60" y="164" fill="#c6f65a" font-size="27" font-weight="800">ATP250 洛斯卡沃斯</text>
  <line x1="197" y1="196" x2="435" y2="196" stroke="#c6f65a" stroke-width="9" stroke-linecap="round"/>
  <circle cx="197" cy="196" r="10" fill="#c6f65a"/><circle cx="435" cy="196" r="10" fill="#c6f65a"/>
  <text x="197" y="234" text-anchor="middle" fill="#c6f65a" font-size="25" font-weight="800">12</text>
  <text x="435" y="234" text-anchor="middle" fill="#c6f65a" font-size="25" font-weight="800">67</text>

  <text x="60" y="288" fill="#9fb4aa" font-size="27" font-weight="700">挑战赛 125 温哥华</text>
  <line x1="583" y1="320" x2="783" y2="320" stroke="rgba(231,243,236,.72)" stroke-width="9" stroke-linecap="round"/>
  <circle cx="583" cy="320" r="10" fill="rgba(231,243,236,.72)"/><circle cx="783" cy="320" r="10" fill="rgba(231,243,236,.72)"/>
  <text x="583" y="358" text-anchor="middle" fill="#e7f3ec" font-size="25" font-weight="800">103</text>
  <text x="783" y="358" text-anchor="middle" fill="#e7f3ec" font-size="25" font-weight="800">150</text>

  <line x1="435" y1="180" x2="435" y2="336" stroke="rgba(198,246,90,.45)"
        stroke-width="3" stroke-dasharray="9 7"/>
  <line x1="583" y1="180" x2="583" y2="336" stroke="rgba(231,243,236,.35)"
        stroke-width="3" stroke-dasharray="9 7"/>
  <text x="509" y="410" text-anchor="middle" fill="#e7f3ec"
        font-size="27" font-weight="800">差 36 位</text>
  <text x="509" y="446" text-anchor="middle" fill="#9fb4aa"
        font-size="24" font-weight="700">两条中间没有交叠</text>

  <text x="450" y="512" text-anchor="middle" fill="#c6f65a"
        font-size="32" font-weight="800">低级别的对手，其实没有更强</text>
</svg>
"""


#: 兑换率。同样是「赢五场」，在挑战赛换 125 分，而在 ATP250 只要赢两场就有 100。
#: 这一层是纯算术，照片讲不出来。条越长＝分越多；括号里是要赢几场。
#: 几何：0–260 分映射到 x 300–830，即 1 分 ≈ 2.04px。
_CLIMB_POINTS_DIAGRAM = """
<svg viewBox="0 0 900 520" xmlns="http://www.w3.org/2000/svg">
  <text x="450" y="46" text-anchor="middle" fill="#e7f3ec"
        font-size="36" font-weight="800">同样的力气，换来的分不一样</text>
  <text x="450" y="90" text-anchor="middle" fill="#9fb4aa"
        font-size="26" font-weight="700">条越长＝分越多　左边括号里是要赢几场</text>

  <text x="60" y="176" fill="#9fb4aa" font-size="26" font-weight="700">挑战赛 125 冠军（赢 5 场）</text>
  <rect x="300" y="196" width="255" height="52" rx="10" fill="rgba(231,243,236,.30)"/>
  <text x="573" y="234" fill="#e7f3ec" font-size="29" font-weight="800">125 分</text>

  <text x="60" y="300" fill="#c6f65a" font-size="26" font-weight="800">ATP250 四强（赢 2 场）</text>
  <rect x="300" y="320" width="204" height="52" rx="10" fill="rgba(198,246,90,.30)"
        stroke="#c6f65a" stroke-width="2"/>
  <text x="522" y="358" fill="#c6f65a" font-size="29" font-weight="800">100 分</text>

  <text x="60" y="424" fill="#9fb4aa" font-size="26" font-weight="700">挑战赛输第一轮</text>
  <rect x="300" y="444" width="6" height="52" rx="3" fill="rgba(231,243,236,.30)"/>
  <text x="324" y="482" fill="#e7f3ec" font-size="29" font-weight="800">0 分</text>
</svg>
"""


#: 钱。ATP 从 2024 年起给前 250 设了保底（图上是 2025 年的档），
#: 而打一年的开销从最省的四万到带教练的二十万。**地板确实修了，只是只够一个人站**——
#: 这个「够不够」是两条数叠在一起才看得见的，列成文字看不出来。
#: 几何：0–20 万美元映射到 x 300–830，即 1 万美元 = 26.5px。
_CLIMB_MONEY_DIAGRAM = """
<svg viewBox="0 0 900 540" xmlns="http://www.w3.org/2000/svg">
  <text x="450" y="46" text-anchor="middle" fill="#e7f3ec"
        font-size="36" font-weight="800">地板修了，只是只够一个人站</text>
  <text x="450" y="90" text-anchor="middle" fill="#9fb4aa"
        font-size="26" font-weight="700">单位：万美元／年　保底档位为 2025 年口径</text>

  <text x="60" y="176" fill="#c6f65a" font-size="26" font-weight="800">排名 176–250 保底</text>
  <rect x="300" y="196" width="265" height="52" rx="10" fill="rgba(198,246,90,.30)"
        stroke="#c6f65a" stroke-width="2"/>
  <text x="583" y="234" fill="#c6f65a" font-size="29" font-weight="800">10 万</text>

  <text x="60" y="290" fill="#9fb4aa" font-size="26" font-weight="700">最省的一年</text>
  <rect x="300" y="310" width="106" height="46" rx="9" fill="rgba(231,243,236,.28)"/>
  <text x="424" y="344" fill="#e7f3ec" font-size="27" font-weight="800">4 万</text>

  <text x="60" y="382" fill="#9fb4aa" font-size="26" font-weight="700">常见开销（不带教练）</text>
  <rect x="300" y="402" width="186" height="46" rx="9" fill="rgba(231,243,236,.28)"/>
  <text x="504" y="436" fill="#e7f3ec" font-size="27" font-weight="800">7 万</text>

  <text x="60" y="474" fill="#9fb4aa" font-size="26" font-weight="700">带教练和体能师</text>
  <rect x="300" y="494" width="530" height="30" rx="8" fill="none"
        stroke="rgba(231,243,236,.55)" stroke-width="3" stroke-dasharray="12 8"/>
  <text x="560" y="516" text-anchor="middle" fill="#e7f3ec" font-size="26" font-weight="800">20 万</text>
</svg>
"""


#: 保护排名的额度表。两档、四个数，而**关键是那个「或」**——两个上限同时在倒计时，
#: 谁先到算谁。照片没法表达「两个计时器并排跑」，所以画。
#: 几何：两档各占一行，站数用格子（数得出来），月数用一根横条（时间是连续的）。
_PR_ALLOWANCE_DIAGRAM = """
<svg viewBox="0 0 900 520" xmlns="http://www.w3.org/2000/svg">
  <text x="450" y="46" text-anchor="middle" fill="#e7f3ec"
        font-size="36" font-weight="800">停多久，给多少</text>
  <text x="450" y="90" text-anchor="middle" fill="#9fb4aa"
        font-size="26" font-weight="700">两个上限同时在走，谁先到算谁</text>

  <text x="52" y="168" fill="#9fb4aa" font-size="27" font-weight="700">停 6–12 个月</text>
  <g fill="rgba(198,246,90,.30)" stroke="#c6f65a" stroke-width="2">
    <rect x="270" y="140" width="34" height="38" rx="6"/>
    <rect x="312" y="140" width="34" height="38" rx="6"/>
    <rect x="354" y="140" width="34" height="38" rx="6"/>
    <rect x="396" y="140" width="34" height="38" rx="6"/>
    <rect x="438" y="140" width="34" height="38" rx="6"/>
    <rect x="480" y="140" width="34" height="38" rx="6"/>
    <rect x="522" y="140" width="34" height="38" rx="6"/>
    <rect x="564" y="140" width="34" height="38" rx="6"/>
    <rect x="606" y="140" width="34" height="38" rx="6"/>
  </g>
  <text x="660" y="168" fill="#c6f65a" font-size="30" font-weight="800">9 站</text>
  <text x="52" y="232" fill="#9fb4aa" font-size="27" font-weight="700">或者</text>
  <rect x="270" y="204" width="370" height="38" rx="10" fill="rgba(198,246,90,.30)"
        stroke="#c6f65a" stroke-width="2"/>
  <text x="660" y="232" fill="#c6f65a" font-size="30" font-weight="800">9 个月</text>

  <line x1="52" y1="286" x2="848" y2="286" stroke="rgba(231,243,236,.22)" stroke-width="2"/>

  <text x="52" y="356" fill="#9fb4aa" font-size="27" font-weight="700">停 12 个月以上</text>
  <g fill="rgba(231,243,236,.26)">
    <rect x="270" y="328" width="34" height="38" rx="6"/>
    <rect x="312" y="328" width="34" height="38" rx="6"/>
    <rect x="354" y="328" width="34" height="38" rx="6"/>
    <rect x="396" y="328" width="34" height="38" rx="6"/>
    <rect x="438" y="328" width="34" height="38" rx="6"/>
    <rect x="480" y="328" width="34" height="38" rx="6"/>
    <rect x="522" y="328" width="34" height="38" rx="6"/>
    <rect x="564" y="328" width="34" height="38" rx="6"/>
    <rect x="606" y="328" width="34" height="38" rx="6"/>
    <rect x="648" y="328" width="34" height="38" rx="6"/>
    <rect x="690" y="328" width="34" height="38" rx="6"/>
    <rect x="732" y="328" width="34" height="38" rx="6"/>
  </g>
  <text x="786" y="356" fill="#e7f3ec" font-size="30" font-weight="800">12 站</text>
  <text x="52" y="420" fill="#9fb4aa" font-size="27" font-weight="700">或者</text>
  <rect x="270" y="392" width="496" height="38" rx="10" fill="rgba(231,243,236,.26)"/>
  <text x="786" y="420" fill="#e7f3ec" font-size="30" font-weight="800">12 个月</text>

  <text x="450" y="492" text-anchor="middle" fill="#c6f65a"
        font-size="32" font-weight="800">每个大满贯，还只能用一次</text>
</svg>
"""


#: 商竣程那两段空白，以及中间那次「冻结」。这一屏要讲的是**时间被按了暂停**——
#: 一根从左走到右的钟，中间挖掉一段。文字排不出「挖掉」这个动作，所以画。
#: 几何：2025-07-28 复出在 x=110，39 周走完在 x=790，即 1 周 ≈ 17.4px。
_PR_FREEZE_DIAGRAM = """
<svg viewBox="0 0 900 480" xmlns="http://www.w3.org/2000/svg">
  <text x="450" y="46" text-anchor="middle" fill="#e7f3ec"
        font-size="36" font-weight="800">那 9 个月的钟，可以按暂停</text>
  <text x="450" y="90" text-anchor="middle" fill="#9fb4aa"
        font-size="26" font-weight="700">再伤停满 3 个月，剩下的原样留着</text>

  <text x="110" y="160" fill="#9fb4aa" font-size="24" font-weight="700">复出</text>
  <text x="110" y="188" fill="#e7f3ec" font-size="26" font-weight="800">2025.7</text>
  <rect x="110" y="210" width="412" height="46" rx="10" fill="rgba(231,243,236,.26)"/>
  <text x="316" y="296" text-anchor="middle" fill="#9fb4aa"
        font-size="26" font-weight="700">走掉约 30 周</text>

  <rect x="530" y="210" width="120" height="46" rx="10" fill="none"
        stroke="#c6f65a" stroke-width="3" stroke-dasharray="10 8"/>
  <text x="590" y="160" text-anchor="middle" fill="#c6f65a"
        font-size="24" font-weight="700">再伤，冻结</text>
  <text x="590" y="188" text-anchor="middle" fill="#c6f65a"
        font-size="26" font-weight="800">2026.2</text>
  <text x="590" y="296" text-anchor="middle" fill="#c6f65a"
        font-size="26" font-weight="800">停 5 个月</text>

  <rect x="658" y="210" width="132" height="46" rx="10" fill="rgba(231,243,236,.26)"/>
  <text x="790" y="160" text-anchor="end" fill="#9fb4aa" font-size="24" font-weight="700">接着走</text>
  <text x="790" y="188" text-anchor="end" fill="#e7f3ec" font-size="26" font-weight="800">2026.7</text>
  <text x="724" y="296" text-anchor="middle" fill="#9fb4aa"
        font-size="26" font-weight="700">还剩约 9 周</text>

  <text x="450" y="392" text-anchor="middle" fill="#e7f3ec"
        font-size="28" font-weight="800">最多冻两次</text>
  <text x="450" y="452" text-anchor="middle" fill="#c6f65a"
        font-size="30" font-weight="800">而那三年的总时效，一天都不会停</text>
</svg>
"""


#: 「能用来干嘛」那一屏。三件能做、两件不能做——**照片没法表达一条禁令**，
#: 所以画。左右两栏对照，能做的给强调色，不能做的压成中性并划一道斜杠。
#: 「代价」那一屏。这一屏讲的是**他没打**——而没打是拍不出来的：
#: 一张空球场证明不了「本可以站上去的人选择了不站」。CLAUDE.md 那条
#: 「示意图的触发条件是照片讲不清，不是照片找不到」，这里是最干净的一例。
#:
#: 画出来才看得见的那件事：**整届温网（6.30–7.13）正好占满这段等待的最后 13 天。**
#: 六个月满在 7 月 13 日，而温网决赛也是 7 月 13 日——他要是打了，
#: 断的是终点线前的最后十三天。日期两头都核过（维基 2025 温网 30 June – 13 July）。
_PR_BLANK_DIAGRAM = """
<svg viewBox="0 0 900 470" xmlns="http://www.w3.org/2000/svg">
  <text x="450" y="46" text-anchor="middle" fill="#e7f3ec"
        font-size="36" font-weight="800">温网开赛那天，他还差 13 天</text>
  <text x="450" y="90" text-anchor="middle" fill="#9fb4aa"
        font-size="26" font-weight="700">门槛：连续 6 个月不打任何比赛，表演赛也算</text>

  <text x="615" y="156" text-anchor="middle" fill="#9fb4aa"
        font-size="26" font-weight="700">法网 5.25</text>
  <text x="615" y="188" text-anchor="middle" fill="#9fb4aa"
        font-size="26" font-weight="700">缺席</text>
  <line x1="615" y1="204" x2="615" y2="248" stroke="#9fb4aa" stroke-width="3"/>

  <text x="784" y="156" text-anchor="middle" fill="#c6f65a"
        font-size="26" font-weight="800">温网 6.30</text>
  <text x="784" y="188" text-anchor="middle" fill="#c6f65a"
        font-size="26" font-weight="800">他能打，没打</text>
  <line x1="784" y1="204" x2="784" y2="248" stroke="#c6f65a" stroke-width="3"/>

  <rect x="90" y="248" width="720" height="52" rx="10" fill="rgba(231,243,236,.18)"/>
  <rect x="758" y="248" width="52" height="52" rx="10" fill="rgba(198,246,90,.85)"/>

  <text x="90" y="346" fill="#9fb4aa" font-size="26" font-weight="700">2025.1.13</text>
  <text x="90" y="378" fill="#9fb4aa" font-size="26" font-weight="700">澳网首轮，停赛前最后一场</text>
  <text x="810" y="346" text-anchor="end" fill="#e7f3ec"
        font-size="26" font-weight="800">7.13</text>
  <text x="810" y="378" text-anchor="end" fill="#e7f3ec"
        font-size="26" font-weight="800">六个月满</text>

  <text x="450" y="446" text-anchor="middle" fill="#c6f65a"
        font-size="30" font-weight="800">整届温网，正好压在最后 13 天里</text>
</svg>
"""


_PR_USE_DIAGRAM = """
<svg viewBox="0 0 900 470" xmlns="http://www.w3.org/2000/svg">
  <text x="450" y="46" text-anchor="middle" fill="#e7f3ec"
        font-size="36" font-weight="800">它只管进门，不管座次</text>

  <text x="60" y="120" fill="#c6f65a" font-size="28" font-weight="800">能用来</text>
  <g font-size="27" font-weight="700" fill="#e7f3ec">
    <rect x="60" y="140" width="360" height="52" rx="10" fill="rgba(198,246,90,.26)"
          stroke="#c6f65a" stroke-width="2"/>
    <text x="80" y="174" fill="#c6f65a">进正赛</text>
    <rect x="60" y="204" width="360" height="52" rx="10" fill="rgba(198,246,90,.26)"
          stroke="#c6f65a" stroke-width="2"/>
    <text x="80" y="228" fill="#c6f65a">进资格赛</text>
    <rect x="60" y="268" width="360" height="52" rx="10" fill="rgba(198,246,90,.26)"
          stroke="#c6f65a" stroke-width="2"/>
    <text x="80" y="302" fill="#c6f65a">占特殊豁免位</text>
  </g>

  <text x="480" y="120" fill="#9fb4aa" font-size="28" font-weight="800">不能用来</text>
  <g font-size="27" font-weight="700">
    <rect x="480" y="140" width="360" height="52" rx="10" fill="rgba(231,243,236,.16)"/>
    <text x="500" y="174" fill="#9fb4aa">当种子</text>
    <line x1="496" y1="166" x2="824" y2="166" stroke="rgba(159,180,170,.75)" stroke-width="2"/>
    <rect x="480" y="204" width="360" height="52" rx="10" fill="rgba(231,243,236,.16)"/>
    <text x="500" y="228" fill="#9fb4aa">排幸运落败者顺位</text>
    <line x1="496" y1="230" x2="824" y2="230" stroke="rgba(159,180,170,.75)" stroke-width="2"/>
  </g>

  <text x="450" y="392" text-anchor="middle" fill="#9fb4aa"
        font-size="26" font-weight="700">这个数＝停赛后头 3 个月排名的平均值</text>
  <text x="450" y="446" text-anchor="middle" fill="#c6f65a"
        font-size="30" font-weight="800">抽签还是按你真实的排名摆</text>
</svg>
"""


#: 「同一场雨，两个城市的日程对不上」——**照片讲不了这件事**：一张雨的照片
#: 只能说华盛顿下雨了，说不了「而加拿大那边资格赛已经打完」。跨城市、跨日期的
#: 关系正是「照片讲不清」那一档（跟保护排名那条的「温网正好压在最后 13 天」同族）。
#: 日期是北京时间，四天的场次数由 `fetch_day` 核过（见 docs/rain-delay-research.md 第七节）。
_SE_CHAIN_DIAGRAM = """
<svg viewBox="0 0 900 500" xmlns="http://www.w3.org/2000/svg">
  <text x="450" y="46" text-anchor="middle" fill="#e7f3ec"
        font-size="36" font-weight="800">同一场雨，两个城市的日程对不上</text>
  <text x="450" y="88" text-anchor="middle" fill="#9fb4aa"
        font-size="26" font-weight="700">北京时间</text>

  <g text-anchor="middle" fill="#9fb4aa" font-size="27" font-weight="700">
    <text x="255" y="132">8 月 1 日</text>
    <text x="427" y="132">8 月 2 日</text>
    <text x="599" y="132">8 月 3 日</text>
    <text x="771" y="132">8 月 4 日</text>
  </g>

  <text x="40" y="200" fill="#e7f3ec" font-size="28" font-weight="800">华盛顿</text>
  <g font-size="26" font-weight="700" text-anchor="middle" fill="#e7f3ec">
    <rect x="180" y="158" width="150" height="64" rx="10" fill="rgba(231,243,236,.16)"/>
    <text x="255" y="198">半决赛</text>
    <rect x="352" y="158" width="150" height="64" rx="10" fill="rgba(231,243,236,.16)"/>
    <text x="427" y="198">决赛遇雨</text>
    <rect x="524" y="158" width="150" height="64" rx="10" fill="rgba(231,243,236,.16)"/>
    <text x="599" y="198">还没打完</text>
    <rect x="696" y="158" width="150" height="64" rx="10" fill="rgba(231,243,236,.16)"/>
    <text x="771" y="198">周一补打</text>
  </g>

  <text x="40" y="352" fill="#e7f3ec" font-size="28" font-weight="800">加拿大站</text>
  <g font-size="26" font-weight="700" text-anchor="middle">
    <rect x="180" y="310" width="150" height="64" rx="10" fill="rgba(198,246,90,.26)"
          stroke="#c6f65a" stroke-width="2"/>
    <text x="255" y="350" fill="#c6f65a">资格赛</text>
    <rect x="352" y="310" width="150" height="64" rx="10" fill="rgba(198,246,90,.26)"
          stroke="#c6f65a" stroke-width="2"/>
    <text x="427" y="350" fill="#c6f65a">资格赛</text>
    <rect x="524" y="310" width="150" height="64" rx="10" fill="rgba(231,243,236,.16)"/>
    <text x="599" y="350" fill="#e7f3ec">正赛首轮</text>
    <rect x="696" y="310" width="150" height="64" rx="10" fill="rgba(231,243,236,.16)"/>
    <text x="771" y="350" fill="#e7f3ec">正赛首轮</text>
  </g>

  <path d="M180 288 L180 268 L502 268 L502 288" stroke="#c6f65a"
        stroke-width="3" fill="none"/>
  <text x="341" y="256" text-anchor="middle" fill="#c6f65a"
        font-size="25" font-weight="700">这两天打完，过期不补</text>

  <text x="450" y="442" text-anchor="middle" fill="#e7f3ec"
        font-size="31" font-weight="800">还在华盛顿打的人，赶不上加拿大的资格赛</text>
</svg>
"""


#: 「一个位置」——留出来的席位拍不出来。96 是大师赛正赛的签表人数，
#: 一格一个名额、只有一格是亮的，「整站只有一个」这句话就不用读者做除法。
#: ⚠️ 故意不画「直接入围/资格赛/外卡各多少」——那几个数没核到，
#: 而画上去就是替签表声明了一件没核过的事。
_SE_SLOT_DIAGRAM = """
<svg viewBox="0 0 900 490" xmlns="http://www.w3.org/2000/svg">
  <text x="450" y="46" text-anchor="middle" fill="#e7f3ec"
        font-size="36" font-weight="800">大师赛九十六个正赛名额</text>
  <text x="450" y="88" text-anchor="middle" fill="#9fb4aa"
        font-size="26" font-weight="700">一格＝一个名额　亮的那格＝特殊豁免</text>

  <g fill="rgba(231,243,236,.20)">
    <rect x="69"  y="120" width="42" height="34" rx="6"/>
    <rect x="117" y="120" width="42" height="34" rx="6"/>
    <rect x="165" y="120" width="42" height="34" rx="6"/>
    <rect x="213" y="120" width="42" height="34" rx="6"/>
    <rect x="261" y="120" width="42" height="34" rx="6"/>
    <rect x="309" y="120" width="42" height="34" rx="6"/>
    <rect x="357" y="120" width="42" height="34" rx="6"/>
    <rect x="405" y="120" width="42" height="34" rx="6"/>
    <rect x="453" y="120" width="42" height="34" rx="6"/>
    <rect x="501" y="120" width="42" height="34" rx="6"/>
    <rect x="549" y="120" width="42" height="34" rx="6"/>
    <rect x="597" y="120" width="42" height="34" rx="6"/>
    <rect x="645" y="120" width="42" height="34" rx="6"/>
    <rect x="693" y="120" width="42" height="34" rx="6"/>
    <rect x="741" y="120" width="42" height="34" rx="6"/>
    <rect x="789" y="120" width="42" height="34" rx="6"/>

    <rect x="69"  y="162" width="42" height="34" rx="6"/>
    <rect x="117" y="162" width="42" height="34" rx="6"/>
    <rect x="165" y="162" width="42" height="34" rx="6"/>
    <rect x="213" y="162" width="42" height="34" rx="6"/>
    <rect x="261" y="162" width="42" height="34" rx="6"/>
    <rect x="309" y="162" width="42" height="34" rx="6"/>
    <rect x="357" y="162" width="42" height="34" rx="6"/>
    <rect x="405" y="162" width="42" height="34" rx="6"/>
    <rect x="453" y="162" width="42" height="34" rx="6"/>
    <rect x="501" y="162" width="42" height="34" rx="6"/>
    <rect x="549" y="162" width="42" height="34" rx="6"/>
    <rect x="597" y="162" width="42" height="34" rx="6"/>
    <rect x="645" y="162" width="42" height="34" rx="6"/>
    <rect x="693" y="162" width="42" height="34" rx="6"/>
    <rect x="741" y="162" width="42" height="34" rx="6"/>
    <rect x="789" y="162" width="42" height="34" rx="6"/>

    <rect x="69"  y="204" width="42" height="34" rx="6"/>
    <rect x="117" y="204" width="42" height="34" rx="6"/>
    <rect x="165" y="204" width="42" height="34" rx="6"/>
    <rect x="213" y="204" width="42" height="34" rx="6"/>
    <rect x="261" y="204" width="42" height="34" rx="6"/>
    <rect x="309" y="204" width="42" height="34" rx="6"/>
    <rect x="357" y="204" width="42" height="34" rx="6"/>
    <rect x="405" y="204" width="42" height="34" rx="6"/>
    <rect x="501" y="204" width="42" height="34" rx="6"/>
    <rect x="549" y="204" width="42" height="34" rx="6"/>
    <rect x="597" y="204" width="42" height="34" rx="6"/>
    <rect x="645" y="204" width="42" height="34" rx="6"/>
    <rect x="693" y="204" width="42" height="34" rx="6"/>
    <rect x="741" y="204" width="42" height="34" rx="6"/>
    <rect x="789" y="204" width="42" height="34" rx="6"/>

    <rect x="69"  y="246" width="42" height="34" rx="6"/>
    <rect x="117" y="246" width="42" height="34" rx="6"/>
    <rect x="165" y="246" width="42" height="34" rx="6"/>
    <rect x="213" y="246" width="42" height="34" rx="6"/>
    <rect x="261" y="246" width="42" height="34" rx="6"/>
    <rect x="309" y="246" width="42" height="34" rx="6"/>
    <rect x="357" y="246" width="42" height="34" rx="6"/>
    <rect x="405" y="246" width="42" height="34" rx="6"/>
    <rect x="453" y="246" width="42" height="34" rx="6"/>
    <rect x="501" y="246" width="42" height="34" rx="6"/>
    <rect x="549" y="246" width="42" height="34" rx="6"/>
    <rect x="597" y="246" width="42" height="34" rx="6"/>
    <rect x="645" y="246" width="42" height="34" rx="6"/>
    <rect x="693" y="246" width="42" height="34" rx="6"/>
    <rect x="741" y="246" width="42" height="34" rx="6"/>
    <rect x="789" y="246" width="42" height="34" rx="6"/>

    <rect x="69"  y="288" width="42" height="34" rx="6"/>
    <rect x="117" y="288" width="42" height="34" rx="6"/>
    <rect x="165" y="288" width="42" height="34" rx="6"/>
    <rect x="213" y="288" width="42" height="34" rx="6"/>
    <rect x="261" y="288" width="42" height="34" rx="6"/>
    <rect x="309" y="288" width="42" height="34" rx="6"/>
    <rect x="357" y="288" width="42" height="34" rx="6"/>
    <rect x="405" y="288" width="42" height="34" rx="6"/>
    <rect x="453" y="288" width="42" height="34" rx="6"/>
    <rect x="501" y="288" width="42" height="34" rx="6"/>
    <rect x="549" y="288" width="42" height="34" rx="6"/>
    <rect x="597" y="288" width="42" height="34" rx="6"/>
    <rect x="645" y="288" width="42" height="34" rx="6"/>
    <rect x="693" y="288" width="42" height="34" rx="6"/>
    <rect x="741" y="288" width="42" height="34" rx="6"/>
    <rect x="789" y="288" width="42" height="34" rx="6"/>

    <rect x="69"  y="330" width="42" height="34" rx="6"/>
    <rect x="117" y="330" width="42" height="34" rx="6"/>
    <rect x="165" y="330" width="42" height="34" rx="6"/>
    <rect x="213" y="330" width="42" height="34" rx="6"/>
    <rect x="261" y="330" width="42" height="34" rx="6"/>
    <rect x="309" y="330" width="42" height="34" rx="6"/>
    <rect x="357" y="330" width="42" height="34" rx="6"/>
    <rect x="405" y="330" width="42" height="34" rx="6"/>
    <rect x="453" y="330" width="42" height="34" rx="6"/>
    <rect x="501" y="330" width="42" height="34" rx="6"/>
    <rect x="549" y="330" width="42" height="34" rx="6"/>
    <rect x="597" y="330" width="42" height="34" rx="6"/>
    <rect x="645" y="330" width="42" height="34" rx="6"/>
    <rect x="693" y="330" width="42" height="34" rx="6"/>
    <rect x="741" y="330" width="42" height="34" rx="6"/>
    <rect x="789" y="330" width="42" height="34" rx="6"/>
  </g>

  <rect x="453" y="204" width="42" height="34" rx="6" fill="#c6f65a"/>

  <text x="450" y="416" text-anchor="middle" fill="#c6f65a"
        font-size="32" font-weight="800">整站就这一个</text>
  <text x="450" y="466" text-anchor="middle" fill="#9fb4aa"
        font-size="26" font-weight="700">500 赛也是 1 个　250 赛和挑战赛 2 个</text>
</svg>
"""


#: 「认不认雨」——两本规则书的条文差别，照片没有语法去表达。
#: 左边给强调色，因为这一屏的落点是「WTA 那本把天气写进了条文」。
_SE_BOOKS_DIAGRAM = """
<svg viewBox="0 0 900 520" xmlns="http://www.w3.org/2000/svg">
  <text x="450" y="46" text-anchor="middle" fill="#e7f3ec"
        font-size="36" font-weight="800">同一件事，两本规则书写得不一样</text>

  <text x="250" y="110" text-anchor="middle" fill="#c6f65a"
        font-size="32" font-weight="800">WTA</text>
  <rect x="60" y="130" width="380" height="284" rx="14"
        fill="rgba(198,246,90,.16)" stroke="#c6f65a" stroke-width="2"/>
  <text x="250" y="186" text-anchor="middle" fill="#9fb4aa"
        font-size="26" font-weight="700">条文原文里就有</text>
  <text x="250" y="242" text-anchor="middle" fill="#c6f65a"
        font-size="40" font-weight="800">因天气</text>
  <line x1="110" y1="282" x2="390" y2="282" stroke="rgba(198,246,90,.45)" stroke-width="2"/>
  <text x="250" y="330" text-anchor="middle" fill="#9fb4aa"
        font-size="26" font-weight="700">而且</text>
  <text x="250" y="382" text-anchor="middle" fill="#e7f3ec"
        font-size="31" font-weight="800">进了决赛就够格</text>

  <text x="650" y="110" text-anchor="middle" fill="#9fb4aa"
        font-size="32" font-weight="800">ATP</text>
  <rect x="460" y="130" width="380" height="284" rx="14" fill="rgba(231,243,236,.14)"/>
  <text x="650" y="186" text-anchor="middle" fill="#9fb4aa"
        font-size="26" font-weight="700">全文找不到</text>
  <text x="650" y="242" text-anchor="middle" fill="#9fb4aa"
        font-size="40" font-weight="800">天气</text>
  <line x1="520" y1="282" x2="780" y2="282" stroke="rgba(159,180,170,.4)" stroke-width="2"/>
  <text x="650" y="330" text-anchor="middle" fill="#9fb4aa"
        font-size="26" font-weight="700">靠这个定义兜住</text>
  <text x="650" y="382" text-anchor="middle" fill="#e7f3ec"
        font-size="31" font-weight="800">开始或恢复一场比赛</text>

  <text x="450" y="484" text-anchor="middle" fill="#e7f3ec"
        font-size="30" font-weight="800">两场决赛分属两个协会，条文不能混着讲</text>
</svg>
"""


#: 「一小时」——一段倒计时拍不出来。**两条按同一把尺子画**：赛事那头准备两天
#: （48 小时 = 576px，12px/小时），球员这头只有 1 小时 = 12px。那道细缝就是论点，
#: 所以不许为了「看得清」把它画粗——那样就成了「条形图上写字」那一类的谎。
_SE_HOUR_DIAGRAM = """
<svg viewBox="0 0 900 502" xmlns="http://www.w3.org/2000/svg">
  <text x="450" y="46" text-anchor="middle" fill="#e7f3ec"
        font-size="36" font-weight="800">那头准备两天，你这头只有一小时</text>
  <text x="450" y="88" text-anchor="middle" fill="#9fb4aa"
        font-size="26" font-weight="700">两条按同一把尺子画</text>

  <text x="60" y="162" fill="#9fb4aa" font-size="27" font-weight="700">赛事那头</text>
  <rect x="60" y="182" width="576" height="60" rx="10" fill="rgba(231,243,236,.28)"/>
  <text x="656" y="224" fill="#e7f3ec" font-size="36" font-weight="800">48 小时</text>
  <text x="60" y="284" fill="#9fb4aa" font-size="26" font-weight="700">周三、周四列名单，监督挨个联系</text>

  <text x="60" y="376" fill="#c6f65a" font-size="27" font-weight="800">你这头</text>
  <rect x="60" y="396" width="12" height="60" rx="3" fill="#c6f65a"/>
  <path d="M82 426 L640 426" stroke="rgba(198,246,90,.45)" stroke-width="2"
        fill="none" stroke-dasharray="8 8"/>
  <text x="656" y="420" fill="#c6f65a" font-size="36" font-weight="800">1 小时</text>
  <text x="60" y="498" fill="#9fb4aa" font-size="26" font-weight="700">赢下那场决定性的球之后</text>
</svg>
"""


_ACADEMY_COUNT_DIAGRAM = """
<svg viewBox="0 0 900 470" xmlns="http://www.w3.org/2000/svg">
  <text x="450" y="46" text-anchor="middle" fill="#e7f3ec"
        font-size="36" font-weight="800">同时进前一百的学院球员</text>
  <text x="450" y="88" text-anchor="middle" fill="#9fb4aa"
        font-size="26" font-weight="700">一格＝一个人　亮的那格＝八月三日新增</text>

  <text x="90" y="168" fill="#9fb4aa" font-size="28" font-weight="700">6 月 9 日</text>
  <g fill="rgba(231,243,236,.22)">
    <rect x="300" y="140" width="60" height="44" rx="8"/>
    <rect x="368" y="140" width="60" height="44" rx="8"/>
    <rect x="436" y="140" width="60" height="44" rx="8"/>
    <rect x="504" y="140" width="60" height="44" rx="8"/>
    <rect x="572" y="140" width="60" height="44" rx="8"/>
    <rect x="640" y="140" width="60" height="44" rx="8"/>
  </g>
  <text x="740" y="172" fill="#e7f3ec" font-size="32" font-weight="800">6</text>
  <text x="300" y="212" fill="#9fb4aa" font-size="26" font-weight="700">学院发公告：史上第一次</text>

  <line x1="300" y1="266" x2="820" y2="266" stroke="rgba(231,243,236,.18)" stroke-width="2"/>

  <text x="90" y="336" fill="#9fb4aa" font-size="28" font-weight="700">8 月 3 日</text>
  <g fill="rgba(231,243,236,.22)">
    <rect x="300" y="308" width="60" height="44" rx="8"/>
    <rect x="368" y="308" width="60" height="44" rx="8"/>
    <rect x="436" y="308" width="60" height="44" rx="8"/>
    <rect x="504" y="308" width="60" height="44" rx="8"/>
    <rect x="572" y="308" width="60" height="44" rx="8"/>
    <rect x="640" y="308" width="60" height="44" rx="8"/>
  </g>
  <rect x="708" y="308" width="60" height="44" rx="8" fill="#c6f65a"/>
  <text x="800" y="340" fill="#c6f65a" font-size="32" font-weight="800">7</text>
  <text x="300" y="390" fill="#e7f3ec" font-size="26" font-weight="700">黄泽林进前一百　八周之后</text>

  <text x="450" y="444" text-anchor="middle" fill="#9fb4aa"
        font-size="24" font-weight="700">第七个是我们按学院自己的口径数的</text>
</svg>
"""


# ⚠️ **轴上每一个名字都从译名表取，一个都不许手打**（`_zh()`）。
#   上一版七个名字是手敲进去的，于是 `Solana Sierra` 被写成「西埃拉」——
#   而 `players.py` 里一直写着**谢拉**。它躲过了 `test_人名要以译名表为准`：
#   那条判据**只查四个字以上**的近似串（三个字的窗口会撞上普通词），
#   而「谢拉」两个字、「西埃拉」三个字，两头都够不着。
#   判据宁可窄不可宽是对的，**所以另一头要堵在源头**：名字不手打就不会写错。
# ⚠️ 同一批还查出「科尔涅耶娃」（表里是**科尔涅娃**）。两个错都是同一个原因：
#   我照着中文维基敲，没调 `player_zh()`。CLAUDE.md 早写着「判断改没改对，
#   不要看文件内容，直接调 player_zh()」——这次连查都没查。
# ⚠️ 上一版那句注释还写着「西埃拉查不到中文源」——**表里一直有**。
#   又一次「空结果先自证是真空」，而这次的空结果是我根本没去查。
# ⚠️ 中文维基那页把伊埃拉写成「亚历克莎·埃亚拉」——**别照抄**。仓库早就把
#   埃亚拉改成伊埃拉了，译名表说了算。
# ⚠️ **科尔涅娃到学院的年纪根本没查到**，所以她不站在轴上，单独摆在右边打问号
#   （虚线圈）。把「没查到」画出来，比把她悄悄漏掉诚实。
def _academy_span_diagram() -> str:
    """入校时间轴，头像**一上一下落在轴两侧**，各自站在自己真实的年份位置上。

    ⚠️ 横轴是**入校那一年**，不是入校年纪。原来按年纪排，伊埃拉 13 岁排最左，
    读起来就是「她最早来的」——**而最早的是穆纳尔（2017）**。账号所有者点出来的。

    ⚠️ 上一版是「头像等距排一行 + 引线指回真实年份」，因为挨着放会叠。
    账号所有者：「头像可以一上一下在时间轴两侧」——**一上一下把横向空间翻倍**，
    相邻两个人分居轴的两侧就不会碰，于是头像可以直接站在真实位置上，
    引线整个不需要了。**能不decouple就不decouple**。

    年份并进每人的标签（「2018 · 13 岁」），省掉单独一行年份刻度。

    头像出处见 assets/explainer/nadal-academy/faces/credits.json。
    """
    from ..zh import player_zh as _zh

    def uri(name: str) -> str:
        # 只渲这一屏时才读头像。字幕等共享调用方 import 本模块时不该依赖素材。
        return f"asset://assets/explainer/nadal-academy/faces/{name}.jpg"

    AXIS = 248
    # (真实年份位置 x, 英文名, 年份·年纪, 文件名, 在轴上方?)
    #
    # ⚠️ 兰达卢塞那个年份是**推的**：他 2006 年生，「14 岁去的」只见二手转述，
    #   哪一年没核到。所以标签写「2020 前后」而不是「2020」——
    #   轴按年份排之后，一个没核过的年份会被读成核过的。
    people = [
        (90,  "Jaume Munar",      "2017 · 20 岁",      "munar",     True),
        (170, "Alexandra Eala",   "2018 · 13 岁",      "eala",      False),
        (250, "Casper Ruud",      "2018 · 19 岁",      "ruud",      True),
        (350, "Martin Landaluce", "2020 前后 · 14 岁", "landaluce", False),
        (430, "Coleman Wong",     "2021 · 17 岁",      "wong",      True),
    ]
    defs, art = [], []
    for x, name_en, meta, key, up in people:
        name = _zh(name_en)
        cy = 130 if up else 372
        # ⚠️ clipPath 放 defs，**<image> 必须放在正文里**——`<defs>` 里的内容
        # 不渲染。上一版靠 `<use href="#i…">` 引用它，改成一上一下时我把 <use>
        # 删了、<image> 却留在 defs 里，于是五个圈全是空的，而 SVG 不报任何错。
        # 又一次「兜底出事的时候不吭声」，只是这次不吭声的是 SVG 本身。
        defs.append(f'<clipPath id="c{key}"><circle cx="{x}" cy="{cy}" r="40"/></clipPath>')
        ny, my = (198, 222) if up else (306, 330)
        art.append(
            f'<image href="{uri(key)}" x="{x-40}" y="{cy-40}" width="80" height="80" '
            f'preserveAspectRatio="xMidYMid slice" clip-path="url(#c{key})"/>'
            f'<circle cx="{x}" cy="{cy}" r="40" fill="none" stroke="#c6f65a" stroke-width="3"/>'
            f'<text x="{x}" y="{ny}" text-anchor="middle" fill="#e7f3ec" font-size="24" '
            f'font-weight="800">{name}</text>'
            f'<text x="{x}" y="{my}" text-anchor="middle" fill="#c6f65a" font-size="21" '
            f'font-weight="800">{meta}</text>'
            f'<line x1="{x}" y1="{cy + (40 if up else -40)}" x2="{x}" '
            f'y2="{AXIS - 12 if up else AXIS + 12}" stroke="rgba(231,243,236,.22)" stroke-width="2"/>'
            f'<circle cx="{x}" cy="{AXIS}" r="9" fill="#c6f65a"/>'
        )
    return (
        '<svg viewBox="0 0 900 500" xmlns="http://www.w3.org/2000/svg">'
        + "<defs>" + "".join(defs) + "</defs>"
        + '<text x="450" y="40" text-anchor="middle" fill="#e7f3ec" font-size="33" '
          'font-weight="800">他们哪一年到的学院</text>'
        + f'<line x1="50" y1="{AXIS}" x2="860" y2="{AXIS}" '
          'stroke="rgba(231,243,236,.28)" stroke-width="3"/>'
        + "".join(art)
        + f'<circle cx="660" cy="{AXIS}" r="8" fill="rgba(231,243,236,.34)"/>'
        + '<text x="660" y="306" text-anchor="middle" fill="#9fb4aa" font-size="21" '
          f'font-weight="800">{_zh("Solana Sierra")}</text>'
        + '<text x="660" y="330" text-anchor="middle" fill="#9fb4aa" font-size="19" '
          'font-weight="700">2025 · 21 岁</text>'
        + f'<circle cx="830" cy="{AXIS}" r="8" fill="none" stroke="rgba(231,243,236,.34)" '
          'stroke-width="2" stroke-dasharray="4 4"/>'
        + '<text x="830" y="306" text-anchor="middle" fill="#9fb4aa" font-size="21" '
          f'font-weight="800">{_zh("Alina Korneeva")}</text>'
        + '<text x="830" y="330" text-anchor="middle" fill="#9fb4aa" font-size="19" '
          'font-weight="700">没查到</text>'
        + '<text x="450" y="452" text-anchor="middle" fill="#e7f3ec" font-size="27" '
          'font-weight="800">同一年到的两个人，一个 13 岁，一个 19 岁</text>'
        + '<text x="450" y="486" text-anchor="middle" fill="#9fb4aa" font-size="23" '
          'font-weight="700">公告里都算「学院培养的」</text>'
        + "</svg>"
    )


_ACADEMY_SPAN_DIAGRAM = _academy_span_diagram()


# 合进 main 就自动推微信的选题，**默认一条都没有**。
#
# ⚠️ 认领这一步把「想清楚了」和「凑合一下」分开，和 `mixed_fps` / `silent_source`
# 一个形状。竖版短片那条线把它写在 spec 的 `push.auto` 里，而解说片的脚本活在
# 代码里、没有 per-slug 的 JSON 可写，所以认领落在这儿。
#
# ⚠️ 加进来之前先问一句：这条片子**验过了吗**。加进来之后它就不再经过人的手，
# 而微信那条消息发出去收不回来。
AUTO_PUSH_SLUGS: frozenset[str] = frozenset({
    # Owner-requested Davis Cup forecast; sealed speech and final-film gates apply.
    "davis-cup-preview-2026",
    # Owner-requested 2026 season review annual special (transferred); sealed speech and final-film gates apply.
    "season-review-2026",
    # Account-requested ATP preview; custom explainer with sealed actual speech.
    "atp-finals-preview-2026",
    # Renoise process remake, run 40881358677, SHA 74a0dbd5baba: 212.433s,
    # 1080x1440/30fps H264 High 4:2:0; 25 actual frames, logo/fonts and
    # fixed32 draw/queue/unused-slot/seed motions verified. Frozen speech and
    # whole final decoded PCM equal reviewed film; fresh native voice gate passed.
    # Evidence: output/2026-10-29/explainer/djokovic-basel-wildcard-animation-2026/qc_attestation.json.
    "djokovic-basel-wildcard-animation-2026",
    # Final run 40867828797: SHA cd522e616764, 212.433s, 1080x1440/30fps,
    # mobile H.264 High / 4:2:0, AV delta 51ms; 25 actual frames reviewed.
    # Native sealed speech suite and read-only publication gate passed; all 12
    # actual AAC sections match approved sources, zero offset; actual outro ASR passed.
    # Exact evidence: output/2026-10-29/explainer/djokovic-basel-wildcard-2026/qc_attestation.json.
    "djokovic-basel-wildcard-2026",
    # run 37368614614 的实际3:4成片已抽帧、字幕与原声质检；见 docs/research/medvedev-beijing-default-2026-qc.json。
    "medvedev-beijing-default-2026",
    # 2026-10-01：run 36808709110 的 133.67s 成片已逐屏、字幕与音量质检；见 docs/research/atp250-medvedev-hangzhou-2026-qc.json。
    "atp250-medvedev-hangzhou-2026",
    # 2026-09-26 验过才加进来的。**第二趟**的数（第一趟 run 36249638228 抽帧看见
    # 字幕「弗里茨第十 蒂亚福第12」半中半洋，旁白改写后作废，并补了判据
    # `test_同一句里的排名不许一个中文一个阿拉伯数字`）：
    # 在分支上渲的 **run 36250119375**（explainer.yml push=false）落库成功，微信那步没跑。
    # 成片从 Release 拉回本地量过——**236.87 秒、1080×1440、6,680,460 字节**
    # （和 `render.json` 逐位相同）；音画差 **0.04 秒**（236.867 / 236.829）；
    # 全片 mean −24.0 / max −4.1 dB，七个采样窗峰值 −6.6~−4.1 dB，**没有哑场**。
    # `check_explainer_voice` 确认云健 `zh-CN-YunjianNeural +22%`、9 段。
    # 九屏本地逐屏渲出来看过；字幕逐行回读，排名全是阿拉伯数字
    # （「阿尔卡拉斯世界第3」「500赛的常规外卡有3个名额」）。
    # ⚠️ 2026-09-26 同日重做（补「先例」屏、写明问题出在选手这一边）再验一次：
    # run 36251845082 落库成功；成片 **263.47 秒、7,235,616 字节**（和 render.json
    # 逐位相同），音画差 0.04 秒，六个采样窗峰值 −8.4~−5.0 dB 无哑场，10 段；
    # 字幕回读「问题出在选手这一边的报名手续上」整句一行。同日目录，
    # `pushed.json` 删掉让合并重推（CLAUDE.md 2026-09-22「重渲默认重推」）。
    "fils-tokyo-qualifying",
    # 2026-09-21 验过才加进来的（账号所有者当天追问「他本来够名额，为什么没报名」
    # 和「外卡作废了人不够怎么办」，两屏补完之后重渲的第二趟）：
    # 在分支上渲的 **run 35612160319**（explainer.yml push=false）落库成功，
    # 微信那步没跑（push=false，对的）。head 是 730ff56，同一个 head 上的
    # `ci` run 35612154861 也是 success。
    # 成片从 Release 拉回本地量过——**285.80 秒、1080×1440、30fps、8,261,537 字节**
    # （和 `render.json` 记的字节数逐位相同）；音画等长（视频 285.800 /
    # 音频 285.757，差 **0.043 秒**）；全片 mean −24.0 / max −3.4 dB，
    # 十三个采样窗峰值 **−7.1~−4.5 dB，没有哑场**（数字静音是 −91）。
    # `check_explainer_voice` 确认云健 `zh-CN-YunjianNeural +22% +0Hz`、
    # **10 段**（封面 ＋ 9 屏）、字幕开。
    # `check_explainer_landed` 逐词查过（「线下还排着队」「资格赛没开打」
    # 「挡住勒纳」「拉沃杯」「布拉格」「官方签表上他没有任何标记」全部已落地），
    # ⚠️ **并拿「羽毛球世界排名」做过负对照**，它报「一个文件都没有」。
    # 十屏本地逐屏渲出来看过；成片另抽 4 帧（108s/205s/250s/272s）确认
    # **示意图和字幕真的烧进了画面**——第 ④ 屏那条三站时间线、第 ⑦ 屏那条
    # 带「正赛线」虚线的替补队列，字幕是「他在布拉格替美国队出战」
    # 「那个位置递补给了资格赛输球的」。
    # ⚠️ 留一条给下一个人：`sub_02.ass` 里是「世界第 **59**」而旁白底稿写的是
    # 「第五十九」——这是 `arabic_numerals` 那一道在干活，不是两处写法打架。
    "a-plus-wildcard",
    # 2026-09-20 重做之后重验（账号所有者：「重新做视频／不要有逻辑漏洞和让人误解
    # 的地方／把专业性内容讲透」）：在分支上渲的 **run 35508110551**
    # （explainer.yml push=false）落库成功，微信那步没跑（push=false，对的）。
    # 成片从 Release 拉回本地量过——**363.43 秒、1080×1440、30fps、12,127,945 字节**；
    # ⚠️ 前一趟 run 35507491281 量的是同一条片子的另一次编码（12,132,134 字节，
    # 时长／音画差／dB 全部相同）——**字节数会因编码不确定性变几千**，
    # 别拿它当「是不是同一版」的判据，判据是 `narration.json` 和成片本身。
    # 音画等长（视频 363.433 / 音频 363.385，差 **0.048 秒**）；
    # 全片 mean −24.2 / max −3.9 dB，十个采样窗峰值 **−7.5~−5.2 dB，没有哑场**
    # （数字静音是 −91）。`check_explainer_voice` 确认云健
    # `zh-CN-YunjianNeural +22% +0Hz`、**11 段**（封面 ＋ 10 屏）。
    # `check_explainer_landed` 逐词查过（「18 个必算」「满 18 岁」「同一个结构」全部
    # 已落地），⚠️ **并拿「羽毛球世界排名」做过负对照**，它报「一个文件都没有」。
    # 十一屏本地逐屏渲出来看过，成片另抽 4 帧确认**示意图标题和字幕真的烧进了画面**
    # （第 ⑦ 屏「一年最多能打几站职业赛」、第 ③ 屏「必算的 18 个格子，两边一样多」，
    # 字幕是阿拉伯数字：「15岁10站 16岁12站 17岁16站」「11个钉死 剩7个自己挑」）。
    # ⚠️ **这一版修掉的最重一条是事实错**：原来第 ⑧ 屏说「年终总决赛两边的算法正好
    # 相反」——回两本规则书原文核，**两边都是 18 个必算 ＋ 总决赛额外加一个**，
    # 差别只在 ATP 把它算进了对外报的那个数。账在 docs/ranking-rules-research.md。
    # ⚠️ 留一条给下一个人：**画布是 1080×1440**，不是 `finals-venues` 那条记的 1920
    # ——`canvas_height()` 默认返回 `CARD_H`(1440)，只有 `_OPENINGS` 里显式写
    # `"canvas": "9:16"` 才是 1920，而活着的那批一条都没写。
    # ⚠️ 语速按 **5.94 字/秒** 走（2157 字 / 363.4 秒）——比 `finals-venues` 实测的
    # 4.90 快一档，拿 4.90 去估这条会高估一分多钟。
    "ranking-math",
    # 2026-09-16 验过才加进来的（下面那句「加进来之前先问一句：这条片子验过了吗」）：
    # 在分支上渲的**第四趟**（run 35126806203，explainer.yml push=false）落库成功，
    # 工作流自带的两道闸都过了、微信那步 skipped（push=false，对的）。
    # 成片从 Release 拉回本地量过——242.33 秒、1080×1920、30fps、8,900,390 字节；
    # 音画等长（差 0.06 秒）；全片 mean −24.2 / max −3.5 dB，九个采样窗峰值
    # −8.1~−4.5 dB，**没有哑场**；`narration.json` 确认是代码默认的云健 +22%。
    # 九屏本地逐屏渲出来看过，另从成片抽九帧拼墙逐格看过。
    # ⚠️ 前三趟各修掉一件事，都是**看产物**才发现的，不是判据报的：
    #   ① 地上的 RIYADH 被序号药丸压掉前两个字母（裁源图上沿 560px）
    #   ② 字幕半中半洋（`二〇二五到2027年` / `一万6000人`）——补了转换器两个形状
    #   ③ 最后一处「三条标准」——`条` 不在量词表里
    # 第四趟把这三处逐条回读确认：`3条标准` / `16000人` / `2025年到2027年`。
    "finals-venues",
    # 2026-09-16 验过才加进来的（同上那句「加进来之前先问一句：这条片子验过了吗」）。
    # ⚠️ 记的是**第二趟**的数：第一趟（run 35128704061）之后按 CLAUDE.md
    # 「给人看的字一律阿拉伯数字」把上屏文字全改了，那一版作废，重渲了一趟。
    # 第二趟 run 35132768293（explainer.yml push=false）落库成功，4 分 38 秒；
    # `check_explainer_landed --ref <分支> --says 替补第 7 / 5 个身份 / 0 分` 报「已落地」，
    # `check_explainer_voice` 确认是代码默认的云健 `zh-CN-YunjianNeural +22% +0Hz`、七段。
    # 成片从 Release 拉回本地量过——285.60 秒、1080×1920、30fps、7,618,797 字节，
    # 音画差 0.051 秒（视频 285.600 / 音频 285.549）；八个 30 秒采样窗全程
    # −3.7~−5.5 dB、整片 mean −24.0 dB，**没有数字静音**；
    # 六屏本地逐屏渲出来看过（据此修掉两处版式 bug：第 ③ 屏日期标签叠成
    # 「101周日0 日」、第 ⑤ 屏罚款表两列相撞且整图压进序号药丸），
    # 成片再抽五帧**逐格确认阿拉伯数字真的烧进了画面**（封面「替补第 7」、
    # ①「43 个」、②「7 个人／8 个」、⑤「5 个身份／0 分」、⑥「10 月 10 号／3 条路」）；
    # 225 种多字切词扫过，没有读音变了的假词。
    # ⚠️ 留两条给下一个人：
    #   ① 旁白「正赛周周一往前推四周」念出来是 zhèng-sài-zhōu zhōu-yī，容易听成
    #      「每周周一」。没有闸拦它（不是假词，读音没变），后一句「十月十二号周一
    #      开打，倒推四周」把它兜住了，所以没为它重渲。
    #   ② 封面大标题是「替补第 7」而它底下的字幕是「替补第七」——`arabic_numerals`
    #      的「排名」只认「世界第N」，详见那个函数的 docstring。
    "wuhan-alternate",
    "zheng-china-wuhan-wildcards-v2",  # Authorized editorial correction; separate delivery receipt.
    # 2026-09-08: local full decode and 15 illustrated native cards reviewed; user authorizes QC -> WeChat.
    "zheng-china-wuhan-wildcards",
    "gauff-right-coco",
    "kostyuk-champion-test",
    # 2026-08-26 验过才加进来的（上面那句「加进来之前先问一句：这条片子验过了吗」）：
    # run 33000045583 success，工作流自带的两道闸都过了（这一版是谁配的音、
    # 这一版的字有没有真烧进产物）；成片从 Release 拉回本地量过——226.8 秒、
    # 1080×1920、音画差 0.038 秒、十屏逐屏抽帧看过、全程 −22~−27 dB 没有哑场。
    "wawrinka-wildcard",
    # 2026-08-30 验过才加进来的（同上那句「加进来之前先问一句：这条片子验过了吗」）：
    # 在分支上渲的那趟（explainer.yml push=false）落库成功，工作流自带的两道闸都过了；
    # 成片从 Release 拉回本地量过——142.8 秒、1080×1920、音画差 0.047 秒、
    # 六屏逐屏抽帧看过（字幕逐条读过，数字都转成了阿拉伯数字、没有假词）、
    # 全程 −23~−27 dB 没有哑场；`check_explainer_landed` 报「已落地」、
    # `check_explainer_voice` 确认是代码默认的云健 +22%。
    "qualifier-ceiling",
    # 2026-09-03 验过才加进来的（同上那句）：在分支上渲的第二趟
    #（run 33736115929，explainer.yml push=false）落库成功，工作流自带的两道闸都过了；
    # 成片从 Release 拉回本地量过——226.0 秒、1080×1920、音画差 0.04 秒、
    # 五个采样窗全程 −23~−25 dB 没有哑场、六屏抽帧墙逐格看过（字幕逐条读过，
    # 数字都转成了阿拉伯数字）；第一趟报出来的四处假词（「讲布｜云朝」「定首｜轮」
    # 「辛辛那｜提伤」「了兹维列夫」）在第二趟的 words.json 里一处都没有了。
    "bu-lucky-loser",
    # 2026-09-14 验过才加进来的（同上那句「加进来之前先问一句：这条片子验过了吗」）：
    # 账号所有者当天已确认最终修订版并授权合入主线、沿用既有网页模板推送微信
    # （docs/reviews/shelton-ncaa-story/delivery.md）。成片走 Release，本地拉回来量过——
    # 329.76 秒、1080×1440、22,403,105 字节，sha256 和 render.json 的 video_sha256
    # 逐字相同；`silencedetect -60dB` 全片 **0 处**数字静音（max −1.5 / mean −19.4 dB）；
    # 十帧抽帧墙逐格看过（24 页顶栏一致、示意图的七分制和小红书正文对得上、收尾落在一问上）。
    # ⚠️ 这条**不是** `_SCRIPTS` 产的，是 `tools/build_shelton_ncaa_story.py` 单独渲的；
    # `AUTO_PUSH_SLUGS` 只管「这条片子准不准自动发」，和谁渲的无关。
    "shelton-ncaa-story",
    # 2026-09-16 验过才加进来的（同上那句「加进来之前先问一句：这条片子验过了吗」）：
    # 在分支上渲的**第二趟**（run 35063801507，explainer.yml push=false）落库成功，
    # 工作流自带的产物闸（第 12 步）过了、微信那步 skipped（push=false，对的）；
    # 成片从 Release 拉回本地量过——191.60 秒、1080×1920、6,029,828 字节和
    # render.json 的 video_bytes 逐位相同、音画差 0.034 秒、全片 mean −24.0 /
    # max −4.0 dB，24 个 8 秒窗逐窗量过（−4.0 ~ −6.7），没有哑场；
    # 八屏逐屏抽帧看过（封面拼图两张脸都没被钩子带压住、规则书那屏的高亮条文读得清、
    # 四张卡的数字都烧对了）；`check_explainer_landed` 七条小标全部报「已落地」、
    # `check_explainer_voice` 确认是代码默认的云健 +22%。
    #
    # ⚠️ **第一趟（run 35062135492）上面这些全是绿的，而它念错了两个词。**
    # 读它自己的 `voice_NN.words.json` 才看得见：`规则 ｜ 书写 ｜ 着`（「书写」念
    # shūxiě）和 `间 ｜ 接给`（「间」落单念 jiān）。dB、音画差、抽帧、两个 checker
    # **一个都拦不住**——渲出来一个像素都看不出来。第二趟的 words.json 里两处都没了，
    # 判据补在 `test_旁白里不许出现读音会变的假词`。
    "promotional-fees",
    # 2026-09-15 验过才加进来的（同上那句「加进来之前先问一句：这条片子验过了吗」）：
    # 在分支上渲的那趟（run 34924032694，explainer.yml push=false）落库成功；成片从
    # Release 拉回本地量过——316.07 秒、1080×1920、8,757,721 字节和 render.json 的
    # video_bytes 逐位相同、音画差 0.033 秒、全片 mean −24.1 / max −2.4 dB；
    # 九屏抽帧墙逐格看过（字幕逐条读过，四个小数 58.5% / 21.5秒 / 26.3% / 40.2秒
    # 都烧对了，没有假词）；`check_explainer_landed --ref HEAD` 报「已落地」，
    # `narration.json` 是代码默认的云健 +22%。
    #
    # ⚠️ **哑场这一栏别照抄上面那几条的「全片 0 处数字静音」——那句话用这条命令
    # 复现不出来。** `silencedetect=noise=-60dB:d=1` 在这条片子上报 2 处
    # （309.69 +2.37 和 314.87 +1.21），而**两处都在品牌片尾那一段**：前一处是
    # 末屏最后一个字到片尾出声之间的空当（≈ LEAD 0.6 ＋ TAIL 1.5），后一处就是
    # 片尾本身的收尾静音。判它不是缺陷靠的是**控制组**：同一条命令跑已经推送过的
    # `shelton-ncaa-story`，报 **16 处**，而且尾巴那两处形状一模一样
    # （324.68 +1.03 / 328.55 +1.15）。比它少，不是多。
    "second-serve-clock",
    # 2026-09-15 验过才加进来的（同上那句「加进来之前先问一句：这条片子验过了吗」）：
    # 在分支上渲的那趟落库成功；成片从 Release 拉回本地量过——120.13 秒、1080×1920、
    # 4,161,309 字节和 render.json 的 video_bytes 逐位相同；六屏抽帧墙逐格看过
    # （三张示意图的数都对得上：条长按周数线性 600/912＝282/428＝156/237＝0.658，
    # 末屏那张 viewBox 收到 500 之后序号药丸不再压住「12 德约科维奇」那一行）；
    # `check_explainer_landed --local` 报「已落地」，五条小标全命中；
    # 小红书正文 964 字，过得了 #899 那道 1000 字的闸。
    #
    # ⚠️ **全量测试是在本地跑的，而且必须在本地跑**：渲染产物那条提交是 bot 用
    # GITHUB_TOKEN 推的，CI 给它的 run（34933367750）是 `action_required`、**0 秒空跑**
    # ——也就是这棵树从没拿到过 CI。本地跑在**渲染之后那棵树**上：3326 passed / 0 failed
    # （判据是那一行统计，不是退出码）。
    #
    # ⚠️ 哑场照 `second-serve-clock` 那条读，别照抄更上面那几条的「全片 0 处」：
    # `silencedetect -60dB:d=0.4` 报的长空当只有两处（113.76 +2.35、118.91 +1.20），
    # **两处都在品牌片尾那一段**，正是 LEAD 0.6 ＋ TAIL 1.5 那个形状；逐秒扫下来
    # 低于 −60 dB 的只有 114/115/119/120 这四秒，全片 mean −24.3 / max −4.6 dB。
    #
    # ⚠️ **同名的 `big-three` 知识帖 2026-09-06 发过一条**（`story_state.json` 记着），
    # 讲的是「三巨头的数字」（66 冠 / 18 年年终第一 / 2008 温网 / 2012 澳网）。
    # 这条讲的是 9-14 那期排名把三个人一起挤出前十，材料零重叠——底下那张今日前十
    # 的示意图里「24 个大满贯」是唯一一处碰到旧片子的数，一句带过，不是铺开重讲。
    "big-three",
})


#: 同工同酬这条的四张图。**这条选题的画面天生是数字，照片给不了**——
#: 奖金、营收、路线图，没有任何一张实拍能表达，正是 CLAUDE.md 那条
#: 「示意图的触发条件是照片讲不清，不是照片找不到」。
#:
#: 数据出处逐条记在 `docs/equal-pay-research.md` 第六之三节的核验状态表里，
#: 这四张图用到的**全部是 🟢 主源或 🟡 两处独立互印**，没有一条单一来源。

#: 封面。**这条选题没有诚实的封面照片**——它讲的是一张奖金表，
#: 而任何一张球员实拍都只会把「第一轮出局的那些人」缩回到某一张脸上。
#: 所以封面就是那两个数本身：两根长度成 2.11 倍的条，不写百分比。
#: （CLAUDE.md 那条「封面用真实照片」防的是拿视频抽帧凑数，
#: 不是要求一个没有实拍可言的话题去硬找一张脸。）
_PAY_COVER_DIAGRAM = """
<svg viewBox="0 0 900 560" xmlns="http://www.w3.org/2000/svg">
  <text x="450" y="52" text-anchor="middle" fill="#9fb4aa"
        font-size="30" font-weight="700">同一站比赛，第一轮就输</text>

  <text x="120" y="150" fill="#9fb4aa" font-size="32" font-weight="700">男选手</text>
  <rect x="120" y="176" width="660" height="86" rx="14" fill="rgba(231,243,236,.62)"/>
  <text x="150" y="228" fill="#0f2a1c" font-size="52" font-weight="800">23760</text>

  <text x="120" y="340" fill="#c6f65a" font-size="32" font-weight="700">女选手</text>
  <rect x="120" y="366" width="313" height="86" rx="14" fill="#c6f65a"/>
  <text x="150" y="428" fill="#0f2a1c" font-size="52" font-weight="800">11270</text>

  <text x="450" y="516" text-anchor="middle" fill="#e7f3ec"
        font-size="34" font-weight="800">单位：美元</text>
</svg>
"""

#: 第 ① 屏。辛辛那提 2025 男女逐轮奖金之比，从冠军那一格一路走到首轮。
#: **横轴故意反着排**（左＝冠军，右＝首轮）：这一屏说的是「越往签表下方
#: 走差得越多」，让线**往下掉**才和那句话同向。八格单调下降，脚本验过。
#: WTA 那一列出自赛事官方页，ATP 那一列两处独立来源互印。
#: 几何：y = 150 + (70 − 百分比) × 10，即纵轴一格 1% ＝ 10px。
_PAY_ROUND_DIAGRAM = """
<svg viewBox="0 0 900 540" xmlns="http://www.w3.org/2000/svg">
  <text x="450" y="46" text-anchor="middle" fill="#e7f3ec"
        font-size="36" font-weight="800">女子拿到男子的百分之多少</text>
  <text x="450" y="90" text-anchor="middle" fill="#9fb4aa"
        font-size="27" font-weight="700">同一站比赛，从冠军数到第一轮</text>

  <line x1="100" y1="181" x2="830" y2="181"
        stroke="rgba(231,243,236,.18)" stroke-width="2"/>
  <line x1="100" y1="376" x2="830" y2="376"
        stroke="rgba(231,243,236,.18)" stroke-width="2"/>

  <polyline points="120,181 218,195 316,230 414,285 512,301 610,306 708,334 806,376"
            fill="none" stroke="#c6f65a" stroke-width="7"
            stroke-linejoin="round" stroke-linecap="round"/>
  <circle cx="120" cy="181" r="12" fill="#c6f65a"/>
  <circle cx="218" cy="195" r="9" fill="#c6f65a"/>
  <circle cx="316" cy="230" r="9" fill="#c6f65a"/>
  <circle cx="414" cy="285" r="9" fill="#c6f65a"/>
  <circle cx="512" cy="301" r="9" fill="#c6f65a"/>
  <circle cx="610" cy="306" r="9" fill="#c6f65a"/>
  <circle cx="708" cy="334" r="9" fill="#c6f65a"/>
  <circle cx="806" cy="376" r="14" fill="#c6f65a"/>

  <text x="120" y="152" text-anchor="middle" fill="#e7f3ec"
        font-size="31" font-weight="800">66.9%</text>
  <text x="806" y="422" text-anchor="middle" fill="#e7f3ec"
        font-size="31" font-weight="800">47.4%</text>

  <text x="120" y="470" text-anchor="middle" fill="#9fb4aa"
        font-size="27" font-weight="700">冠军</text>
  <text x="463" y="470" text-anchor="middle" fill="#9fb4aa"
        font-size="27" font-weight="700">中间六轮，一路往下</text>
  <text x="806" y="470" text-anchor="middle" fill="#9fb4aa"
        font-size="27" font-weight="700">第一轮</text>

  <text x="450" y="516" text-anchor="middle" fill="#e7f3ec"
        font-size="30" font-weight="800">第一轮那一格，人最多</text>
</svg>
"""

#: 第 ② 屏。把反方的账本和实际奖金摆在一起。**这一屏是替对方说话的**——
#: 不摆它，整条片子就只是一句「应该同酬」的表态。
#: 一屏一个强调色：给「奖金份额」那根，因为反常的是它（它高于收入份额）。
#: 几何：0–100% 映射到 x 260–820，即 1% ＝ 5.6px。
_PAY_SHARE_DIAGRAM = """
<svg viewBox="0 0 900 500" xmlns="http://www.w3.org/2000/svg">
  <text x="450" y="46" text-anchor="middle" fill="#e7f3ec"
        font-size="36" font-weight="800">女子这边占男子的几成</text>
  <text x="450" y="90" text-anchor="middle" fill="#9fb4aa"
        font-size="27" font-weight="700">左边是一整年的账，右边是一站比赛</text>

  <text x="260" y="164" fill="#9fb4aa" font-size="27" font-weight="700">全年进账</text>
  <rect x="260" y="180" width="560" height="52" rx="10"
        fill="rgba(231,243,236,.12)"/>
  <rect x="260" y="180" width="272" height="52" rx="10"
        fill="rgba(231,243,236,.62)"/>
  <text x="556" y="220" fill="#e7f3ec" font-size="32" font-weight="800">48.6%</text>

  <text x="260" y="300" fill="#c6f65a" font-size="27" font-weight="700">这一站的奖金</text>
  <rect x="260" y="316" width="560" height="52" rx="10"
        fill="rgba(231,243,236,.12)"/>
  <rect x="260" y="316" width="314" height="52" rx="10" fill="#c6f65a"/>
  <text x="598" y="356" fill="#e7f3ec" font-size="32" font-weight="800">56.0%</text>

  <text x="450" y="440" text-anchor="middle" fill="#e7f3ec"
        font-size="31" font-weight="800">按「谁挣得多谁拿得多」算</text>
  <text x="450" y="478" text-anchor="middle" fill="#c6f65a"
        font-size="31" font-weight="800">女子现在拿的，反而偏多</text>
</svg>
"""

#: 第 ③ 屏。这条选题的思想内核：合并赛事没法按性别拆收入。
#: 画的是**结构不是数据**——一块场地、一张票、一路转播信号，进来的钱是一笔。
#: 没有任何照片能表达「这笔钱分不开」，而这正是全片的落点。
_PAY_ONE_GATE_DIAGRAM = """
<svg viewBox="0 0 900 520" xmlns="http://www.w3.org/2000/svg">
  <text x="450" y="46" text-anchor="middle" fill="#e7f3ec"
        font-size="36" font-weight="800">这笔钱，是谁挣的</text>

  <rect x="150" y="86" width="600" height="196" rx="18"
        fill="rgba(231,243,236,.08)" stroke="rgba(231,243,236,.28)" stroke-width="2"/>
  <text x="450" y="128" text-anchor="middle" fill="#9fb4aa"
        font-size="27" font-weight="700">同一周，同一块场地</text>
  <rect x="196" y="156" width="234" height="88" rx="12"
        fill="rgba(231,243,236,.14)"/>
  <text x="313" y="210" text-anchor="middle" fill="#e7f3ec"
        font-size="30" font-weight="800">男子比赛</text>
  <rect x="470" y="156" width="234" height="88" rx="12"
        fill="rgba(231,243,236,.14)"/>
  <text x="587" y="210" text-anchor="middle" fill="#e7f3ec"
        font-size="30" font-weight="800">女子比赛</text>

  <path d="M450 282 L450 330" stroke="#c6f65a" stroke-width="6"
        stroke-linecap="round"/>
  <path d="M436 316 L450 332 L464 316" fill="none" stroke="#c6f65a"
        stroke-width="6" stroke-linejoin="round" stroke-linecap="round"/>

  <rect x="228" y="342" width="444" height="66" rx="14" fill="#c6f65a"/>
  <text x="450" y="386" text-anchor="middle" fill="#0f2a1c"
        font-size="31" font-weight="800">一张票　一路转播信号</text>

  <text x="450" y="456" text-anchor="middle" fill="#e7f3ec"
        font-size="32" font-weight="800">进来的钱是一笔</text>
  <text x="450" y="498" text-anchor="middle" fill="#9fb4aa"
        font-size="28" font-weight="700">两个巡回赛自己也没分明白</text>
</svg>
"""

#: 第 ④ 屏。路线图只有两个终点，中间什么都没有。
#: **空白本身就是这一屏的内容**，所以中段刻意留空并写明「没有刻度」——
#: 一份到 2033 年才验收、中途无从对表的承诺，是这条片子的收尾。
_PAY_ROADMAP_DIAGRAM = """
<svg viewBox="0 0 900 460" xmlns="http://www.w3.org/2000/svg">
  <text x="450" y="46" text-anchor="middle" fill="#e7f3ec"
        font-size="36" font-weight="800">这张时间表上只有两个点</text>
  <text x="450" y="90" text-anchor="middle" fill="#9fb4aa"
        font-size="27" font-weight="700">女子巡回赛 2023 年定下的路线图</text>

  <line x1="110" y1="212" x2="820" y2="212"
        stroke="rgba(231,243,236,.28)" stroke-width="6" stroke-linecap="round"/>

  <circle cx="150" cy="212" r="10" fill="rgba(231,243,236,.55)"/>
  <text x="150" y="176" text-anchor="middle" fill="#9fb4aa"
        font-size="27" font-weight="700">2023</text>
  <text x="150" y="262" text-anchor="middle" fill="#9fb4aa"
        font-size="25" font-weight="700">定下</text>

  <circle cx="520" cy="212" r="14" fill="#c6f65a"/>
  <text x="520" y="176" text-anchor="middle" fill="#c6f65a"
        font-size="30" font-weight="800">2027</text>
  <text x="520" y="266" text-anchor="middle" fill="#e7f3ec"
        font-size="27" font-weight="700">男女同场的站</text>

  <circle cx="800" cy="212" r="14" fill="#c6f65a"/>
  <text x="800" y="176" text-anchor="middle" fill="#c6f65a"
        font-size="30" font-weight="800">2033</text>
  <text x="800" y="266" text-anchor="middle" fill="#e7f3ec"
        font-size="27" font-weight="700">女子单独办的站</text>

  <text x="335" y="336" text-anchor="middle" fill="#9fb4aa"
        font-size="27" font-weight="700">中间没有任何刻度</text>
  <text x="335" y="374" text-anchor="middle" fill="#9fb4aa"
        font-size="27" font-weight="700">没有分年目标</text>

  <text x="450" y="432" text-anchor="middle" fill="#e7f3ec"
        font-size="31" font-weight="800">到点没到点，只能等 2033 年才知道</text>
</svg>
"""

#: 医疗暂停认哪几种情况——四行从「能给」到「不算治疗」依次列开，抽筋那一行
#: 单独用琥珀色标出（它比非急性伤还要少一档：非急性伤好歹能在换边处理，
#: 抽筋一样只能换边处理，但连「能不能算非急性伤」都要另外声明清楚）。
_CRAMP_RULE_DIAGRAM = """
<svg viewBox="0 0 900 600" xmlns="http://www.w3.org/2000/svg">
  <text x="450" y="46" text-anchor="middle" fill="#e7f3ec"
        font-size="36" font-weight="800">医疗暂停，认哪几种情况</text>
  <text x="450" y="90" text-anchor="middle" fill="#9fb4aa"
        font-size="27" font-weight="700">绿色＝能给暂停　其余都不能</text>

  <text x="270" y="180" text-anchor="end" fill="#c6f65a"
        font-size="30" font-weight="800">急性伤</text>
  <rect x="300" y="146" width="530" height="68" rx="12" fill="#c6f65a"/>
  <text x="565" y="190" text-anchor="middle" fill="#0d2a1c"
        font-size="28" font-weight="800">医疗暂停，3 分钟</text>

  <text x="270" y="280" text-anchor="end" fill="#e7f3ec"
        font-size="30" font-weight="800">非急性伤</text>
  <rect x="300" y="246" width="530" height="68" rx="12" fill="rgba(231,243,236,.10)"
        stroke="rgba(231,243,236,.34)" stroke-width="2"/>
  <text x="565" y="290" text-anchor="middle" fill="#e7f3ec"
        font-size="28" font-weight="800">只能换边／盘间处理</text>

  <text x="270" y="380" text-anchor="end" fill="#ffe08a"
        font-size="30" font-weight="800">肌肉抽筋</text>
  <rect x="300" y="346" width="530" height="68" rx="12" fill="rgba(255,224,138,.10)"
        stroke="#ffe08a" stroke-width="3"/>
  <text x="565" y="390" text-anchor="middle" fill="#ffe08a"
        font-size="28" font-weight="800">换边／盘间处理，不给暂停</text>

  <text x="270" y="480" text-anchor="end" fill="#9fb4aa"
        font-size="30" font-weight="800">一般疲劳</text>
  <rect x="300" y="446" width="530" height="68" rx="12" fill="none"
        stroke="rgba(159,180,170,.34)" stroke-width="2" stroke-dasharray="6 6"/>
  <text x="565" y="490" text-anchor="middle" fill="#9fb4aa"
        font-size="28" font-weight="800">规则里不算治疗情况</text>

  <text x="450" y="566" text-anchor="middle" fill="#e7f3ec"
        font-size="24" font-weight="700">ATP 规则书原话：Players may not receive a</text>
  <text x="450" y="596" text-anchor="middle" fill="#e7f3ec"
        font-size="24" font-weight="700">medical time-out for muscle cramping</text>
</svg>
"""

# 这条片子讲的是**球的规格**（每站换牌子），不是 `ball-pick` 讲的换球**节奏**
# （每 7 局 / 9 局）。两条同栏目，判据是「这一屏在回答哪个问题」：那条问
# 「为什么要换」，这条问「为什么每站不一样」。⚠️ 末尾那一屏会提到 5/7 局，
# 那是**因为伤病要改的新数字**，不是把那条的来龙去脉再铺一遍。
_BALL_COUNT_DIAGRAM = """
<svg viewBox="0 0 900 600" xmlns="http://www.w3.org/2000/svg">
  <text x="450" y="52" text-anchor="middle" fill="#e7f3ec"
        font-size="38" font-weight="800">一年里，球换过多少种</text>
  <text x="450" y="96" text-anchor="middle" fill="#a9bcb2"
        font-size="26" font-weight="700">2023 赛季 · 女子巡回赛</text>

  <text x="150" y="192" text-anchor="middle" fill="#a9bcb2"
        font-size="27" font-weight="700">品牌</text>
  <text x="150" y="268" text-anchor="middle" fill="#e7f3ec"
        font-size="86" font-weight="800">10</text>

  <text x="450" y="192" text-anchor="middle" fill="#a9bcb2"
        font-size="27" font-weight="700">型号</text>
  <text x="450" y="268" text-anchor="middle" fill="#c6f65a"
        font-size="86" font-weight="800">19</text>

  <text x="750" y="192" text-anchor="middle" fill="#a9bcb2"
        font-size="27" font-weight="700">美网前四周</text>
  <text x="750" y="268" text-anchor="middle" fill="#e7f3ec"
        font-size="86" font-weight="800">4</text>

  <line x1="70" y1="330" x2="830" y2="330"
        stroke="rgba(231,243,236,.20)" stroke-width="2"/>

  <text x="70" y="400" fill="#a9bcb2" font-size="26" font-weight="700">
    男子巡回赛的数字与此相仿</text>
  <text x="70" y="452" fill="#e7f3ec" font-size="29" font-weight="800">
    选哪一家的球，由每站赛事自己决定</text>
  <text x="70" y="504" fill="#e7f3ec" font-size="29" font-weight="800">
    那是赞助合同的一部分，不是技术标准</text>
</svg>
"""


_BALL_LOAD_DIAGRAM = """
<svg viewBox="0 0 900 600" xmlns="http://www.w3.org/2000/svg">
  <text x="450" y="52" text-anchor="middle" fill="#e7f3ec"
        font-size="38" font-weight="800">球变重之后，力去了哪里</text>
  <text x="450" y="96" text-anchor="middle" fill="#a9bcb2"
        font-size="26" font-weight="700">同样的球速与旋转，代价换了个地方付</text>

  <rect x="60" y="150" width="230" height="96" rx="14"
        fill="rgba(231,243,236,.10)" stroke="rgba(231,243,236,.30)" stroke-width="2"/>
  <text x="175" y="196" text-anchor="middle" fill="#e7f3ec"
        font-size="28" font-weight="800">打上十几局</text>
  <text x="175" y="230" text-anchor="middle" fill="#a9bcb2"
        font-size="25" font-weight="700">气压往下掉</text>

  <text x="312" y="208" text-anchor="middle" fill="#a9bcb2"
        font-size="34" font-weight="800">&#8594;</text>

  <rect x="335" y="150" width="230" height="96" rx="14"
        fill="rgba(231,243,236,.10)" stroke="rgba(231,243,236,.30)" stroke-width="2"/>
  <text x="450" y="196" text-anchor="middle" fill="#e7f3ec"
        font-size="28" font-weight="800">球变软、变重</text>
  <text x="450" y="230" text-anchor="middle" fill="#a9bcb2"
        font-size="25" font-weight="700">同样挥拍，球更慢</text>

  <text x="587" y="208" text-anchor="middle" fill="#a9bcb2"
        font-size="34" font-weight="800">&#8594;</text>

  <rect x="610" y="150" width="230" height="96" rx="14" fill="#c6f65a"/>
  <text x="725" y="196" text-anchor="middle" fill="#0d2a1c"
        font-size="28" font-weight="800">球员自己加力</text>
  <text x="725" y="230" text-anchor="middle" fill="#0d2a1c"
        font-size="25" font-weight="700">补回那份速度</text>

  <text x="450" y="322" text-anchor="middle" fill="#a9bcb2"
        font-size="26" font-weight="700">加出来的那一份力，落在这四个地方</text>

  <rect x="70" y="356" width="180" height="74" rx="12"
        fill="rgba(198,246,90,.16)" stroke="#c6f65a" stroke-width="2"/>
  <text x="160" y="403" text-anchor="middle" fill="#c6f65a"
        font-size="30" font-weight="800">手腕</text>
  <rect x="273" y="356" width="180" height="74" rx="12"
        fill="rgba(198,246,90,.16)" stroke="#c6f65a" stroke-width="2"/>
  <text x="363" y="403" text-anchor="middle" fill="#c6f65a"
        font-size="30" font-weight="800">肘</text>
  <rect x="476" y="356" width="180" height="74" rx="12"
        fill="rgba(198,246,90,.16)" stroke="#c6f65a" stroke-width="2"/>
  <text x="566" y="403" text-anchor="middle" fill="#c6f65a"
        font-size="30" font-weight="800">前臂</text>
  <rect x="679" y="356" width="151" height="74" rx="12"
        fill="rgba(198,246,90,.16)" stroke="#c6f65a" stroke-width="2"/>
  <text x="754" y="403" text-anchor="middle" fill="#c6f65a"
        font-size="30" font-weight="800">肩</text>

  <text x="450" y="500" text-anchor="middle" fill="#e7f3ec"
        font-size="28" font-weight="800">而下一站换了牌子，这条链子要重走一遍</text>
</svg>
"""


# 第④屏讲的是「他缺席了整个草地赛季」，而**缺席拍不出来**——一张他在场上
# 的照片正好把这一屏说反。这是「示意图的触发条件是照片讲不清，不是照片
# 找不到」那条的标准实例（保护排名那条的「代价」屏同理）。⚠️ 这一屏把四个
# 人摆在一起，靠的正是照片给不了的东西：同一个赛季里的时间跨度。
_BALL_HURT_DIAGRAM = """
<svg viewBox="0 0 900 600" xmlns="http://www.w3.org/2000/svg">
  <text x="450" y="52" text-anchor="middle" fill="#e7f3ec"
        font-size="38" font-weight="800">2026 赛季，手臂上的伤</text>
  <text x="450" y="96" text-anchor="middle" fill="#a9bcb2"
        font-size="26" font-weight="700">没有人证明过这些伤和球有因果</text>

  <rect x="60" y="140" width="780" height="112" rx="14"
        fill="rgba(198,246,90,.14)" stroke="#c6f65a" stroke-width="2"/>
  <text x="86" y="182" fill="#c6f65a" font-size="30" font-weight="800">阿尔卡拉斯</text>
  <text x="86" y="212" fill="#e7f3ec" font-size="27" font-weight="700">
    4 月 14 日巴塞罗那首轮赛后伤腕，诊断腱鞘炎</text>
  <text x="814" y="182" text-anchor="end" fill="#c6f65a"
        font-size="27" font-weight="800">缺席 法网 · 女王 · 温网</text>
  <text x="814" y="222" text-anchor="end" fill="#a9bcb2"
        font-size="25" font-weight="700">2020 打职业以来第一次缺温网</text>

  <rect x="60" y="276" width="780" height="72" rx="12"
        fill="rgba(231,243,236,.08)" stroke="rgba(231,243,236,.26)" stroke-width="2"/>
  <text x="86" y="308" fill="#e7f3ec" font-size="29" font-weight="800">德约科维奇</text>
  <text x="814" y="322" text-anchor="end" fill="#a9bcb2"
        font-size="27" font-weight="700">右手腕</text>

  <rect x="60" y="364" width="780" height="72" rx="12"
        fill="rgba(231,243,236,.08)" stroke="rgba(231,243,236,.26)" stroke-width="2"/>
  <text x="86" y="410" fill="#e7f3ec" font-size="29" font-weight="800">诺里</text>
  <text x="814" y="410" text-anchor="end" fill="#a9bcb2"
        font-size="27" font-weight="700">手腕</text>

  <rect x="60" y="452" width="780" height="72" rx="12"
        fill="rgba(231,243,236,.08)" stroke="rgba(231,243,236,.26)" stroke-width="2"/>
  <text x="86" y="498" fill="#e7f3ec" font-size="29" font-weight="800">弗里茨</text>
  <text x="814" y="498" text-anchor="end" fill="#a9bcb2"
        font-size="27" font-weight="700">前臂</text>

  <text x="450" y="566" text-anchor="middle" fill="#e7f3ec"
        font-size="28" font-weight="800">能确定的只有一件：说这话的人越来越多</text>
</svg>
"""


_BALL_FIX_DIAGRAM = """
<svg viewBox="0 0 900 600" xmlns="http://www.w3.org/2000/svg">
  <text x="450" y="52" text-anchor="middle" fill="#e7f3ec"
        font-size="38" font-weight="800">两年里，真正动过的两刀</text>
  <text x="450" y="96" text-anchor="middle" fill="#a9bcb2"
        font-size="26" font-weight="700">绿色＝已经落地　灰色＝当时只是承诺</text>

  <line x1="118" y1="170" x2="118" y2="520"
        stroke="rgba(231,243,236,.22)" stroke-width="3"/>

  <circle cx="118" cy="196" r="13" fill="rgba(231,243,236,.34)"/>
  <text x="166" y="188" fill="#a9bcb2" font-size="26" font-weight="700">2024 澳网开赛前</text>
  <text x="166" y="228" fill="#e7f3ec" font-size="30" font-weight="800">
    宣布对网球做一次战略评估</text>
  <text x="166" y="266" fill="#a9bcb2" font-size="25" font-weight="700">
    同时说明：2025 年之前不会有变化</text>

  <circle cx="118" cy="336" r="13" fill="#c6f65a"/>
  <text x="166" y="328" fill="#c6f65a" font-size="26" font-weight="700">2025</text>
  <text x="166" y="368" fill="#e7f3ec" font-size="30" font-weight="800">
    选球厂的权力从赛事手里收上来</text>
  <text x="166" y="406" fill="#a9bcb2" font-size="25" font-weight="700">
    改成统一指定供应商</text>

  <circle cx="118" cy="472" r="13" fill="#c6f65a"/>
  <text x="166" y="464" fill="#c6f65a" font-size="26" font-weight="700">挑战赛试行中</text>
  <text x="166" y="504" fill="#e7f3ec" font-size="30" font-weight="800">
    首次换球提前到第 5 局，之后每 7 局</text>
</svg>
"""


from .masters_grid import (
    atp_table_future,
    nine_masters_grid,
    two_tours_grid,
    wta_table_drift,
)
from .heat_cards import heat_ladder, wbgt_recipe, where_it_came_from
from .no1_charts import goolagong_gap, margin_ladder, weeks_at_no1_chart
from .qualifier_charts import (
    ceiling_cover,
    draw_format,
    men_semifinal_timeline,
    qualifier_board,
)

#: 「资格赛最远打到哪儿」的封面。**这条选题没有诚实的封面照片**——
#: 它讲的是八个格子摆在一起时的样子，而任何一张球员实拍都只讲得了一个格子。
#: 画的是最硬的那一个对比：女子那条到冠军，男子那条停在半决赛。
_QUALIFIER_COVER_DIAGRAM = ceiling_cover()

from .serve_clock_cards import (
    gap_timeline,
    next_gen_lab,
    rule_quotes,
    slow_play_history,
)
from .promo_fee_cards import (
    audit_power,
    penalty_ladder,
    who_may_pay,
)
from .rulebook_cards import (
    shoe_rule,
    time_structure,
    toilet_rule,
    two_violations,
    word_in_the_book,
)

_GAUFF_RIGHT_COCO_TIMELINE = """
<svg viewBox="0 0 900 660" xmlns="http://www.w3.org/2000/svg">
  <rect x="52" y="42" width="796" height="572" rx="34"
        fill="rgba(5,27,19,.88)" stroke="rgba(55,226,154,.35)" stroke-width="3"/>
  <line x1="154" y1="142" x2="154" y2="516" stroke="#37e29a" stroke-width="5"/>
  <g font-family="Noto Sans CJK SC, sans-serif">
    <circle cx="154" cy="152" r="18" fill="#c6f65a"/>
    <text x="212" y="137" fill="#c6f65a" font-size="28" font-weight="800">2023.09</text>
    <text x="212" y="180" fill="#eef7f1" font-size="34" font-weight="850">高芙已解释过歌词原意</text>
    <text x="212" y="217" fill="#a8bbb1" font-size="25" font-weight="650">“CoCo”并不是在唱她的名字</text>

    <circle cx="154" cy="332" r="18" fill="#ffb86c"/>
    <text x="212" y="317" fill="#ffb86c" font-size="28" font-weight="800">2026.08.19</text>
    <text x="212" y="360" fill="#eef7f1" font-size="34" font-weight="850">克耶高斯事件进入新闻</text>
    <text x="212" y="397" fill="#a8bbb1" font-size="25" font-weight="650">这是一条独立发生的新闻线</text>

    <circle cx="154" cy="512" r="18" fill="#37e29a"/>
    <text x="212" y="497" fill="#37e29a" font-size="28" font-weight="800">2026.08.22</text>
    <text x="212" y="540" fill="#eef7f1" font-size="34" font-weight="850">“right Coco”出现在采访</text>
    <text x="212" y="577" fill="#a8bbb1" font-size="25" font-weight="650">网友把两条线连在一起</text>
  </g>
  <rect x="552" y="76" width="242" height="58" rx="29" fill="rgba(198,246,90,.12)"
        stroke="#c6f65a" stroke-width="2"/>
  <text x="673" y="114" text-anchor="middle" fill="#c6f65a" font-size="27"
        font-weight="850" font-family="Noto Sans CJK SC, sans-serif">相邻 ≠ 指向</text>
</svg>
"""

_GAUFF_PUBLIC_SOCIAL_AUDIT = """
<svg viewBox="0 0 900 660" xmlns="http://www.w3.org/2000/svg">
  <rect x="52" y="42" width="796" height="572" rx="34"
        fill="rgba(5,27,19,.9)" stroke="rgba(55,226,154,.35)" stroke-width="3"/>
  <g font-family="Noto Sans CJK SC, sans-serif">
    <text x="450" y="105" text-anchor="middle" fill="#c6f65a" font-size="27"
          font-weight="800">截至 2026.08.22 · 可公开核查范围</text>
    <g transform="translate(105 145)">
      <rect width="690" height="92" rx="22" fill="rgba(255,255,255,.055)"/>
      <text x="34" y="58" fill="#eef7f1" font-size="34" font-weight="900">X</text>
      <text x="126" y="55" fill="#eef7f1" font-size="28" font-weight="760">未见针对该事件的公开表态</text>
      <circle cx="646" cy="46" r="14" fill="#37e29a"/>
    </g>
    <g transform="translate(105 258)">
      <rect width="690" height="92" rx="22" fill="rgba(255,255,255,.055)"/>
      <text x="34" y="57" fill="#eef7f1" font-size="31" font-weight="900">Instagram</text>
      <text x="240" y="55" fill="#eef7f1" font-size="27" font-weight="760">公开主页未见相关发帖</text>
      <circle cx="646" cy="46" r="14" fill="#37e29a"/>
    </g>
    <g transform="translate(105 371)">
      <rect width="690" height="92" rx="22" fill="rgba(255,255,255,.055)"/>
      <text x="34" y="57" fill="#eef7f1" font-size="31" font-weight="900">Threads</text>
      <text x="210" y="55" fill="#eef7f1" font-size="27" font-weight="760">当天活动与该事件无关</text>
      <circle cx="646" cy="46" r="14" fill="#37e29a"/>
    </g>
    <text x="450" y="524" text-anchor="middle" fill="#eef7f1" font-size="29"
          font-weight="850">准确口径：未发现可核实的直接表态</text>
    <text x="450" y="566" text-anchor="middle" fill="#9fb4aa" font-size="23"
          font-weight="650">限公开可见内容；登录受限的 Stories / 点赞不作全量断言</text>
  </g>
</svg>
"""

# 「八张外卡去了哪儿」——**照片讲不清的那一类**：外卡是一份名单，
# 没有任何一帧能拍下「名单上没有谁」。⚠️ 一屏只留一个强调色：只有最后那一行
# （空着的那一格）给品牌绿，八个拿到的人一律中性——这一屏的内容是那个空位。
# ⚠️ 名单照抄美网官方两篇稿子（8/18 七张 ＋ 8/22 第八张），不删不改，
# 「五个美国年轻人」是主办方的常规做法，如实摆出来让人自己看。
_WAWRINKA_EIGHT_WC_DIAGRAM = """
<svg viewBox="0 0 900 600" xmlns="http://www.w3.org/2000/svg">
  <text x="450" y="40" text-anchor="middle" fill="#f4fbf7"
        font-size="36" font-weight="800">美网男单正赛，八张外卡</text>
  <text x="450" y="76" text-anchor="middle" fill="#cfe6d8"
        font-size="22" font-weight="700">8 月 18 日公布七张，8 月 22 日补上第八张</text>
  <text x="450" y="108" text-anchor="middle" fill="#c6f65a"
        font-size="23" font-weight="800">其中两张是换来的，美网自己能给的只有六张</text>

  <rect x="48" y="132" width="804" height="152" rx="14"
        fill="rgba(207,230,216,.07)" stroke="rgba(207,230,216,.30)" stroke-width="2"/>
  <text x="72" y="166" fill="#cfe6d8" font-size="22" font-weight="700">交换名额 · 不是美网挑的</text>
  <text x="72" y="200" fill="#f4fbf7" font-size="27" font-weight="800">孟菲尔斯（法国）</text>
  <text x="392" y="200" fill="#cfe6d8" font-size="23" font-weight="700">← 和法网互换</text>
  <text x="72" y="246" fill="#f4fbf7" font-size="27" font-weight="800">波皮林（澳大利亚）</text>
  <text x="392" y="246" fill="#cfe6d8" font-size="23" font-weight="700">← 和澳网互换</text>
  <text x="72" y="274" fill="#cfe6d8" font-size="20" font-weight="700">美网让出这两张，换回美国人打法网、澳网的名额</text>

  <rect x="48" y="300" width="804" height="150" rx="14" fill="rgba(143,214,168,.16)"/>
  <text x="72" y="334" fill="#cfe6d8" font-size="22" font-weight="700">美网自己的六张</text>
  <text x="72" y="376" fill="#f4fbf7" font-size="27" font-weight="800">迈克尔·郑　马丁·达姆　肯尼迪</text>
  <text x="72" y="414" fill="#f4fbf7" font-size="27" font-weight="800">戈尔兹尼　沃尔夫　基普森</text>
  <text x="72" y="440" fill="#c6f65a" font-size="21" font-weight="800">六张，全是美国人</text>

  <rect x="48" y="466" width="804" height="100" rx="14"
        fill="rgba(198,246,90,.10)" stroke="#c6f65a" stroke-width="2" stroke-dasharray="8 6"/>
  <text x="450" y="506" text-anchor="middle" fill="#c6f65a" font-size="27" font-weight="800">
    瑞士没有这种交换协议
  </text>
  <text x="450" y="544" text-anchor="middle" fill="#f4fbf7" font-size="24" font-weight="700">
    2016 年在这块场地夺冠的那个人，一条通道都不在
  </text>
</svg>
"""


_WAWRINKA_THREE_DAYS_DIAGRAM = """
<svg viewBox="0 0 900 600" xmlns="http://www.w3.org/2000/svg">
  <text x="450" y="40" text-anchor="middle" fill="#f4fbf7"
        font-size="36" font-weight="800">八天，名单上换了一个名字</text>
  <text x="450" y="76" text-anchor="middle" fill="#cfe6d8"
        font-size="22" font-weight="700">瓦林卡没报资格赛，外卡是唯一一条路</text>
  <text x="450" y="110" text-anchor="middle" fill="#c6f65a"
        font-size="24" font-weight="800">不是名单选中了他，是名单空出了一格</text>

  <line x1="112" y1="142" x2="112" y2="536" stroke="rgba(207,230,216,.22)" stroke-width="4"/>

  <circle cx="112" cy="168" r="13" fill="rgba(207,230,216,.28)"/>
  <text x="156" y="160" fill="#f4fbf7" font-size="27" font-weight="800">8 月 18 日</text>
  <text x="156" y="194" fill="#cfe6d8" font-size="24" font-weight="700">先公布七张，没有他</text>

  <circle cx="112" cy="262" r="13" fill="rgba(207,230,216,.28)"/>
  <text x="156" y="254" fill="#f4fbf7" font-size="27" font-weight="800">8 月 22 日</text>
  <text x="156" y="288" fill="#cfe6d8" font-size="24" font-weight="700">第八张给了基普森，还是没有他</text>
  <text x="156" y="318" fill="#ffd166" font-size="23" font-weight="800">网上开始有人质疑这个决定</text>

  <circle cx="112" cy="386" r="13" fill="rgba(207,230,216,.28)"/>
  <text x="156" y="378" fill="#f4fbf7" font-size="27" font-weight="800">8 月 25 日</text>
  <text x="156" y="412" fill="#cfe6d8" font-size="24" font-weight="700">他自己发长文告别纽约</text>
  <text x="156" y="442" fill="#cfe6d8" font-size="23" font-weight="700">「永远感激，永远纽约」</text>

  <circle cx="112" cy="512" r="15" fill="#c6f65a"/>
  <text x="156" y="504" fill="#c6f65a" font-size="27" font-weight="800">8 月 26 日</text>
  <text x="156" y="516" fill="#f4fbf7" font-size="24" font-weight="700">基普森因伤退赛，位置转给他</text>
</svg>
"""


# ⚠️ **表里只摆记录，不写「不是 2014 美网」那种纠正**——账号所有者
# 2026-08-26：「不要在内容里写不是 2014」「我记错了，这不是要在内容里说的」。
# 三行摆在一起，读者自己看得出哪座是哪座，不用替他更正一遍。
# ⚠️ **这一屏原来写的是「三次大满贯决赛，三次都赢」，那是假的**（账号所有者
# 2026-08-27 指出）。瓦林卡打过**四次**大满贯决赛，第四次是 2017 法网决赛
# 2-6 3-6 1-6 负于纳达尔——「一共只进过三次」「三次全赢」是**全称断言**，
# 一个反例就倒，而反例就在他自己的生涯统计里。两个独立源核过：
#   维基生涯统计   https://en.wikipedia.org/wiki/Stan_Wawrinka_career_statistics
#                  四次决赛 3 胜 1 负，负的那次列着 2017 RG / Nadal / 2-6 3-6 1-6
#   2017 法网男单  https://en.wikipedia.org/wiki/2017_French_Open_%E2%80%93_Men%27s_singles
#                  纳达尔 6-2 6-3 6-1 夺第十冠；同页种子表：1 穆雷 2 德约 3 瓦林卡 4 纳达尔
# ⚠️ **法网输给纳达尔不止决赛那一次**（账号所有者 2026-08-27 追问）：2013 法网
# **八强**纳达尔也赢过他，而且比分和 2017 决赛**一模一样**都是 6-2 6-3 6-1
#   2013 男单签表  https://en.wikipedia.org/wiki/2013_French_Open_%E2%80%93_Men%27s_singles
#                  原始数字 6,6,6 / 2,3,1；瓦林卡词条同页写「首进八强，直落三盘负于纳达尔」
# ⚠️ 但那是**八强不是决赛**，所以这张「四次决赛」的表不收它——收进来就把
# 这一屏从「决赛」改成了「交手记录」，是另一件事。旁白里带一句就够。
# ⚠️ **「对面都是世界第一」只对他赢下的那三次成立**——第四次决赛纳达尔是 4 号种子，
# 那年的世界第一是穆雷。所以表里第四行压暗、排名写「世界第 4」，把范围亮出来，
# 而不是把它藏掉：藏掉就又变成一句一个反例就倒的话。
# ⚠️ 注脚的落点钉在 y=572（实际像素 920×572/900 ＝ 585px）——再往下就撞进
# 「④ 三座奖杯」那颗序号药丸，本文件「viewBox 的高度也有上限」记过这个坑，
# 这一轮我又踩了一次（先写成 600 ＝ 613px，渲出来注脚被药丸盖住半句）。
_WAWRINKA_FINALS_DIAGRAM = """
<svg viewBox="0 0 900 640" xmlns="http://www.w3.org/2000/svg">
  <text x="450" y="44" text-anchor="middle" fill="#f4fbf7"
        font-size="36" font-weight="800">四次大满贯决赛，赢下三次</text>
  <text x="450" y="82" text-anchor="middle" fill="#cfe6d8"
        font-size="22" font-weight="700">赢下的那三次，对面站着的都是当时的世界第一</text>

  <g fill="#cfe6d8" font-size="22" font-weight="700">
    <text x="60"  y="124">哪一年，哪一站</text>
    <text x="392" y="124">决赛对手</text>
    <text x="700" y="124">对手当时排名</text>
  </g>
  <line x1="60" y1="140" x2="840" y2="140" stroke="rgba(207,230,216,.22)" stroke-width="2"/>

  <rect x="60" y="162" width="780" height="80" rx="12" fill="rgba(143,214,168,.16)"/>
  <text x="80"  y="200" fill="#f4fbf7" font-size="30" font-weight="800">2014 澳网</text>
  <text x="80"  y="228" fill="#cfe6d8" font-size="21" font-weight="700">墨尔本 · 夺冠</text>
  <text x="392" y="212" fill="#f4fbf7" font-size="30" font-weight="800">纳达尔</text>
  <text x="700" y="212" fill="#c6f65a" font-size="34" font-weight="800">世界第 1</text>

  <rect x="60" y="258" width="780" height="80" rx="12" fill="rgba(143,214,168,.16)"/>
  <text x="80"  y="296" fill="#f4fbf7" font-size="30" font-weight="800">2015 法网</text>
  <text x="80"  y="324" fill="#cfe6d8" font-size="21" font-weight="700">巴黎 · 夺冠</text>
  <text x="392" y="308" fill="#f4fbf7" font-size="30" font-weight="800">德约科维奇</text>
  <text x="700" y="308" fill="#c6f65a" font-size="34" font-weight="800">世界第 1</text>

  <rect x="60" y="354" width="780" height="80" rx="12" fill="rgba(143,214,168,.16)"/>
  <text x="80"  y="392" fill="#f4fbf7" font-size="30" font-weight="800">2016 美网</text>
  <text x="80"  y="420" fill="#cfe6d8" font-size="21" font-weight="700">纽约 · 夺冠</text>
  <text x="392" y="404" fill="#f4fbf7" font-size="30" font-weight="800">德约科维奇</text>
  <text x="700" y="404" fill="#c6f65a" font-size="34" font-weight="800">世界第 1</text>

  <rect x="60" y="450" width="780" height="80" rx="12" fill="rgba(207,230,216,.07)"
        stroke="rgba(207,230,216,.22)" stroke-width="2"/>
  <text x="80"  y="488" fill="#cfe6d8" font-size="30" font-weight="800">2017 法网</text>
  <text x="80"  y="516" fill="#cfe6d8" font-size="21" font-weight="700">巴黎 · 负</text>
  <text x="392" y="500" fill="#cfe6d8" font-size="30" font-weight="800">纳达尔</text>
  <text x="700" y="500" fill="#cfe6d8" font-size="34" font-weight="800">世界第 4</text>

  <text x="450" y="572" text-anchor="middle" fill="#cfe6d8" font-size="24" font-weight="700">
    四巨头最强的那些年，他把头号种子拉下来三次
  </text>
</svg>
"""


# 「上一次是什么时候」这一屏：2002 年 10 月和今天并排。
# 照片讲不清「那一年的世界什么样」——这一屏要的正好是两列可以逐行对读的
# 事实，所以画。四个年龄都是按出生日期算的（纳达尔 1986-06-03、德约
# 1987-05-22），不是抄来的。
_BIG3_THEN_NOW_DIAGRAM = """
<svg viewBox="0 0 900 640" xmlns="http://www.w3.org/2000/svg">
  <text x="450" y="40" text-anchor="middle" font-size="34" font-weight="700" fill="#f4fbf7">上一次前十没有他们仨</text>
  <text x="450" y="76" text-anchor="middle" font-size="26" fill="#cfe6d8">中间隔了二十四年</text>

  <rect x="286" y="100" width="258" height="330" rx="12" fill="#8fd6a8" fill-opacity="0.07"/>
  <rect x="576" y="100" width="258" height="330" rx="12" fill="#c6f65a" fill-opacity="0.10"/>

  <text x="415" y="140" text-anchor="middle" font-size="27" font-weight="700" fill="#cfe6d8">2002 年 10 月</text>
  <text x="705" y="140" text-anchor="middle" font-size="27" font-weight="700" fill="#c6f65a">2026 年 9 月</text>

  <text x="66" y="202" font-size="27" fill="#cfe6d8">世界第一</text>
  <text x="415" y="202" text-anchor="middle" font-size="28" fill="#f4fbf7">休伊特</text>
  <text x="705" y="202" text-anchor="middle" font-size="28" fill="#f4fbf7">辛纳</text>

  <text x="66" y="264" font-size="27" fill="#cfe6d8">费德勒</text>
  <text x="415" y="264" text-anchor="middle" font-size="28" fill="#f4fbf7">刚进前十</text>
  <text x="705" y="264" text-anchor="middle" font-size="28" fill="#f4fbf7">退役四年</text>

  <text x="66" y="326" font-size="27" fill="#cfe6d8">纳达尔</text>
  <text x="415" y="326" text-anchor="middle" font-size="28" fill="#f4fbf7">十六岁</text>
  <text x="705" y="326" text-anchor="middle" font-size="28" fill="#f4fbf7">退役两年</text>

  <text x="66" y="388" font-size="27" fill="#cfe6d8">德约科维奇</text>
  <text x="415" y="388" text-anchor="middle" font-size="28" fill="#f4fbf7">十五岁</text>
  <text x="705" y="388" text-anchor="middle" font-size="28" font-weight="700" fill="#c6f65a">第 12</text>

  <line x1="66" y1="466" x2="834" y2="466" stroke="#8fd6a8" stroke-width="2" stroke-opacity="0.45"/>
  <text x="450" y="516" text-anchor="middle" font-size="28" fill="#f4fbf7">那年的世界第一休伊特，儿子今年十七岁</text>
  <text x="450" y="560" text-anchor="middle" font-size="26" fill="#c6f65a">克鲁兹·休伊特已经在打职业巡回赛</text>
</svg>
"""

# 三个人各自的纪录。条长按周数线性，**条上不写字**，数字右对齐钉在右边——
# 左对齐排出去会顶出 900 的画布。副标题那句「不是一张排行榜」不能省：
# 三个数来自三套不同的算法，摆在一起容易被读成名次。
_BIG3_REIGN_DIAGRAM = """
<svg viewBox="0 0 900 640" xmlns="http://www.w3.org/2000/svg">
  <text x="450" y="40" text-anchor="middle" font-size="34" font-weight="700" fill="#f4fbf7">他们在顶上待了多久</text>
  <text x="450" y="76" text-anchor="middle" font-size="26" fill="#cfe6d8">三种不同的纪录，不是一张排行榜</text>

  <text x="66" y="142" font-size="27" fill="#cfe6d8">纳达尔 · 连续待在前十</text>
  <rect x="66" y="158" width="600" height="48" rx="8" fill="#8fd6a8"/>
  <text x="834" y="196" text-anchor="end" font-size="34" font-weight="700" fill="#c6f65a">912 周</text>

  <text x="66" y="272" font-size="27" fill="#cfe6d8">德约科维奇 · 累计世界第一</text>
  <rect x="66" y="288" width="282" height="48" rx="8" fill="#8fd6a8" fill-opacity="0.72"/>
  <text x="834" y="326" text-anchor="end" font-size="34" font-weight="700" fill="#f4fbf7">428 周</text>

  <text x="66" y="402" font-size="27" fill="#cfe6d8">费德勒 · 连续世界第一</text>
  <rect x="66" y="418" width="156" height="48" rx="8" fill="#8fd6a8" fill-opacity="0.72"/>
  <text x="834" y="456" text-anchor="end" font-size="34" font-weight="700" fill="#f4fbf7">237 周</text>

  <line x1="66" y1="512" x2="834" y2="512" stroke="#8fd6a8" stroke-width="2" stroke-opacity="0.45"/>
  <text x="450" y="560" text-anchor="middle" font-size="26" fill="#cfe6d8">纳达尔那一段从 2005 年 4 月到 2023 年 3 月</text>
</svg>
"""

# 收尾那一屏：把今天的前十整份列出来，德约单独排在框外。
# 「名单上没有他们」这件事，任何一张照片都表达不了，只有名单本身能。
_BIG3_TODAY_TEN_DIAGRAM = """
<svg viewBox="0 0 900 500" xmlns="http://www.w3.org/2000/svg">
  <text x="450" y="36" text-anchor="middle" font-size="34" font-weight="700" fill="#f4fbf7">2026 年 9 月 14 日 · ATP 前十</text>
  <text x="450" y="70" text-anchor="middle" font-size="26" fill="#cfe6d8">这份名单上，三巨头一个都没有</text>

  <rect x="56" y="90" width="788" height="268" rx="14" fill="#8fd6a8" fill-opacity="0.07" stroke="#8fd6a8" stroke-width="3"/>

  <text x="128" y="134" text-anchor="end" font-size="26" fill="#cfe6d8">1</text>
  <text x="152" y="134" font-size="28" fill="#f4fbf7">辛纳</text>
  <text x="528" y="134" text-anchor="end" font-size="26" fill="#cfe6d8">6</text>
  <text x="552" y="134" font-size="28" fill="#f4fbf7">梅德韦德夫</text>

  <text x="128" y="178" text-anchor="end" font-size="26" fill="#cfe6d8">2</text>
  <text x="152" y="178" font-size="28" fill="#f4fbf7">兹维列夫</text>
  <text x="528" y="178" text-anchor="end" font-size="26" fill="#cfe6d8">7</text>
  <text x="552" y="178" font-size="28" fill="#f4fbf7">科博利</text>

  <text x="128" y="222" text-anchor="end" font-size="26" fill="#cfe6d8">3</text>
  <text x="152" y="222" font-size="28" fill="#f4fbf7">阿尔卡拉斯</text>
  <text x="528" y="222" text-anchor="end" font-size="26" fill="#cfe6d8">8</text>
  <text x="552" y="222" font-size="28" fill="#f4fbf7">蒂亚福</text>

  <text x="128" y="266" text-anchor="end" font-size="26" fill="#cfe6d8">4</text>
  <text x="152" y="266" font-size="28" fill="#f4fbf7">谢尔顿</text>
  <text x="528" y="266" text-anchor="end" font-size="26" fill="#cfe6d8">9</text>
  <text x="552" y="266" font-size="28" fill="#f4fbf7">德米纳尔</text>

  <text x="128" y="310" text-anchor="end" font-size="26" fill="#cfe6d8">5</text>
  <text x="152" y="310" font-size="28" fill="#f4fbf7">阿利亚西姆</text>
  <text x="528" y="310" text-anchor="end" font-size="26" fill="#cfe6d8">10</text>
  <text x="552" y="310" font-size="28" fill="#f4fbf7">弗里茨</text>

  <text x="128" y="420" text-anchor="end" font-size="30" font-weight="700" fill="#c6f65a">12</text>
  <text x="152" y="420" font-size="32" font-weight="700" fill="#c6f65a">德约科维奇</text>
  <text x="834" y="420" text-anchor="end" font-size="26" fill="#cfe6d8">24 个大满贯</text>

  <text x="450" y="476" text-anchor="middle" font-size="26" fill="#cfe6d8">辛纳和阿尔卡拉斯今年都因伤缺席过大满贯</text>
</svg>
"""



# ── finals-venues（网球有故事）的四张示意图 ────────────────────────────────
#
# ⚠️⚠️ 这条片子的主语是「**为什么**变来变去」，不是「第 N 年去了哪」。
# 第一版按编年史写，账号所有者当场顶回来：「要讲出为什么会变来变去」。
# 所以四张图分工是「一条因果链的四截」，不是四段流水账：
#
#   B 没有家（结构）→ C 标书第一条是钱（机制）→ D 断了之后什么样（后果）
#   A 只是把后果摆出来当开场证据
#
# 全套出处在 research/wta-finals-venues-2026.md，改之前先读那份。

# 开场的证据：近八届落在七座城市。**它是后果，不是原因**——原因在 B 和 C。
_FINALS_CITIES_DIAGRAM = """
<svg viewBox="0 0 900 540" xmlns="http://www.w3.org/2000/svg">
  <text x="450" y="40" text-anchor="middle" font-size="34" font-weight="700" fill="#f4fbf7">2019 年以来，7 座城市</text>
  <text x="450" y="76" text-anchor="middle" font-size="26" fill="#cfe6d8">2020 年因疫情停办</text>

  <text x="190" y="150" text-anchor="end" font-size="26" fill="#cfe6d8">2019</text>
  <text x="212" y="150" font-size="30" fill="#c6f65a">深圳</text>
  <text x="190" y="214" text-anchor="end" font-size="26" fill="#cfe6d8">2021</text>
  <text x="212" y="214" font-size="30" fill="#f4fbf7">瓜达拉哈拉</text>
  <text x="190" y="278" text-anchor="end" font-size="26" fill="#cfe6d8">2022</text>
  <text x="212" y="278" font-size="30" fill="#f4fbf7">沃斯堡</text>
  <text x="190" y="342" text-anchor="end" font-size="26" fill="#cfe6d8">2023</text>
  <text x="212" y="342" font-size="30" fill="#f4fbf7">坎昆</text>

  <text x="608" y="150" text-anchor="end" font-size="26" fill="#cfe6d8">2024</text>
  <text x="630" y="150" font-size="30" fill="#f4fbf7">利雅得</text>
  <text x="608" y="214" text-anchor="end" font-size="26" fill="#cfe6d8">2025</text>
  <text x="630" y="214" font-size="30" fill="#f4fbf7">利雅得</text>
  <text x="608" y="278" text-anchor="end" font-size="26" fill="#cfe6d8">2026</text>
  <text x="630" y="278" font-size="30" fill="#f4fbf7">印第安维尔斯</text>
  <text x="608" y="342" text-anchor="end" font-size="26" fill="#cfe6d8">2027</text>
  <text x="630" y="342" font-size="30" fill="#c6f65a">夏洛特</text>

  <line x1="66" y1="404" x2="834" y2="404" stroke="#8fd6a8" stroke-width="2" stroke-opacity="0.45"/>
  <text x="450" y="456" text-anchor="middle" font-size="26" fill="#cfe6d8">而在这之前，新加坡连办了 5 年</text>
</svg>
"""

# ⚠️ 这儿原来还有第三张 `_FINALS_NO_HOME_DIAGRAM`（温网/法网/美网/澳网 各自
# 「XXXX 年起，同一块地」＋ 年终总决赛「15 座城市」的五行对照表）。
# 账号所有者 2026-09-16：「**多用图片少用文字**」——而这一条恰好是**用一张照片
# 讲得更好**的那种：温网中央球场满场那张，本身就是「这块地一百年没挪过窝」。
# 四个年份退回旁白里讲，屏幕上不再摆表。
#
# ⚠️ 留下的两张示意图是**照片讲不清**的那两件事（CLAUDE.md「示意图的触发条件
# 是照片讲不清，不是照片找不到」）：哪一年在哪座城（名单），和奖金的跳法（数）。

# 第二层：标书第一条是钱，所以奖金每换一个东家就跳一次。
# ⚠️ 条上不写字（CLAUDE.md「条形图上不要写字」），数字一律摆在条右边。
_FINALS_PRIZE_DIAGRAM = """
<svg viewBox="0 0 900 560" xmlns="http://www.w3.org/2000/svg">
  <text x="450" y="40" text-anchor="middle" font-size="34" font-weight="700" fill="#f4fbf7">谁撑得起奖金，谁拿走这一周</text>
  <text x="450" y="76" text-anchor="middle" font-size="26" fill="#cfe6d8">总奖金，单位：万美元</text>

  <text x="66" y="150" font-size="28" fill="#cfe6d8">新加坡</text>
  <rect x="240" y="128" width="212" height="30" rx="6" fill="#8fd6a8" fill-opacity="0.72"/>
  <text x="834" y="150" text-anchor="end" font-size="28" fill="#f4fbf7">700</text>

  <text x="66" y="212" font-size="28" fill="#cfe6d8">深圳</text>
  <rect x="240" y="190" width="424" height="30" rx="6" fill="#8fd6a8"/>
  <text x="834" y="212" text-anchor="end" font-size="28" fill="#f4fbf7">1400</text>

  <text x="66" y="274" font-size="28" fill="#cfe6d8">瓜达拉哈拉</text>
  <rect x="240" y="252" width="152" height="30" rx="6" fill="#8fd6a8" fill-opacity="0.72"/>
  <text x="834" y="274" text-anchor="end" font-size="28" fill="#c6f65a">500</text>

  <text x="66" y="336" font-size="28" fill="#cfe6d8">沃斯堡</text>
  <rect x="240" y="314" width="152" height="30" rx="6" fill="#8fd6a8" fill-opacity="0.72"/>
  <text x="834" y="336" text-anchor="end" font-size="28" fill="#c6f65a">500</text>

  <text x="66" y="398" font-size="28" fill="#cfe6d8">坎昆</text>
  <rect x="240" y="376" width="273" height="30" rx="6" fill="#8fd6a8" fill-opacity="0.72"/>
  <text x="834" y="398" text-anchor="end" font-size="28" fill="#f4fbf7">900</text>

  <text x="66" y="460" font-size="28" fill="#cfe6d8">利雅得</text>
  <rect x="240" y="438" width="462" height="30" rx="6" fill="#8fd6a8"/>
  <text x="834" y="460" text-anchor="end" font-size="28" fill="#f4fbf7">1525</text>

  <text x="450" y="524" text-anchor="middle" font-size="26" fill="#cfe6d8">招标第一条：有没有能力出资办一场世界级赛事</text>
</svg>
"""

# 后果那一屏。⚠️ 引语一字不许改：萨巴伦卡的原话是
# 「another level of disrespect」，出处见 research 那份第三节。
_FINALS_CANCUN_DIAGRAM = """
<svg viewBox="0 0 900 550" xmlns="http://www.w3.org/2000/svg">
  <text x="450" y="40" text-anchor="middle" font-size="34" font-weight="700" fill="#f4fbf7">2023 年，坎昆</text>
  <text x="450" y="76" text-anchor="middle" font-size="26" fill="#cfe6d8">球场是临时搭在一家酒店的场地上</text>

  <text x="90" y="166" font-size="30" fill="#f4fbf7">4300 个座位，这项赛事史上最小</text>
  <text x="90" y="238" font-size="30" fill="#f4fbf7">看台和场地，开赛前几天才完工</text>
  <text x="90" y="310" font-size="30" fill="#f4fbf7">风雨不断，决赛被推到了周一</text>

  <line x1="66" y1="368" x2="834" y2="368" stroke="#8fd6a8" stroke-width="2" stroke-opacity="0.45"/>

  <text x="450" y="436" text-anchor="middle" font-size="32" font-weight="700" fill="#c6f65a">「另一个层级的不尊重」</text>
  <text x="450" y="486" text-anchor="middle" font-size="26" fill="#cfe6d8">——萨巴伦卡，当时的世界第一</text>
</svg>
"""


# ── 武网替补那条片子的四张示意图 ──────────────────────────────────────────
# 这四屏讲的东西照片都表达不了：一张签表怎么切、两年的退赛数、两站日程咬在
# 一起、以及规则书那句话的主语是谁。CLAUDE.md「示意图的触发条件是照片讲不清，
# 不是照片找不到」说的正是这一类。

# 56 个签位怎么分。数字全部来自 2026 WTA 规则书：V.A.5.d（56 签 8 个轮空）、
# III.C.2.a.i（48/56 签的 1000 强制赛 4 张外卡）、V.A.4 那张表（56 签配 32 签
# 两轮资格赛、出 8 个）、V.A.4.a.vii（每站 1 个特殊豁免）。43 是减出来的，
# 而武网官方公布的「43 个直接入围名额」与它逐字对上——两个独立源。
_WUHAN_DRAW_DIAGRAM = """
<svg viewBox="0 0 900 560" xmlns="http://www.w3.org/2000/svg">
  <text x="450" y="42" text-anchor="middle" font-size="34" font-weight="700" fill="#f4fbf7">武网正赛 56 个签位</text>
  <text x="450" y="78" text-anchor="middle" font-size="26" fill="#cfe6d8">按排名直接入围的，只有 43 个</text>

  <text x="66" y="146" font-size="27" fill="#cfe6d8">按排名直接入围</text>
  <rect x="66" y="162" width="600" height="46" rx="8" fill="#8fd6a8"/>
  <text x="834" y="199" text-anchor="end" font-size="34" font-weight="700" fill="#f4fbf7">43</text>

  <text x="66" y="262" font-size="27" fill="#cfe6d8">资格赛打上来</text>
  <rect x="66" y="278" width="112" height="46" rx="8" fill="#8fd6a8" fill-opacity="0.72"/>
  <text x="834" y="315" text-anchor="end" font-size="34" font-weight="700" fill="#f4fbf7">8</text>

  <text x="66" y="378" font-size="27" fill="#cfe6d8">外卡</text>
  <rect x="66" y="394" width="56" height="46" rx="8" fill="#8fd6a8" fill-opacity="0.72"/>
  <text x="834" y="431" text-anchor="end" font-size="34" font-weight="700" fill="#f4fbf7">4</text>

  <text x="66" y="482" font-size="27" fill="#cfe6d8">特殊豁免</text>
  <rect x="66" y="486" width="14" height="46" rx="6" fill="#8fd6a8" fill-opacity="0.72"/>
  <text x="834" y="523" text-anchor="end" font-size="34" font-weight="700" fill="#c6f65a">1</text>
</svg>
"""

# 两年的实际退赛数，以及她需要的那个数。条上不写字（CLAUDE.md「条形图上不要
# 写字，一个字都别写」），数字一律收在右端条外。
# 2024=17 人、2025=10 人（其中 8 人退在资格赛之前、2 人的空位补的是幸运落败者）
# 逐行数自维基 2024/2025 Wuhan Open – Singles 的 Withdrawals 表。
_WUHAN_WITHDRAWALS_DIAGRAM = """
<svg viewBox="0 0 900 520" xmlns="http://www.w3.org/2000/svg">
  <text x="450" y="42" text-anchor="middle" font-size="34" font-weight="700" fill="#f4fbf7">武网赛前退赛，这两年的真实数字</text>
  <text x="450" y="78" text-anchor="middle" font-size="26" fill="#cfe6d8">她需要 7 个，去年那一档是 8 个</text>

  <text x="66" y="150" font-size="27" fill="#cfe6d8">2024 年 · 全部退赛</text>
  <rect x="66" y="166" width="612" height="44" rx="8" fill="#8fd6a8" fill-opacity="0.72"/>
  <text x="834" y="202" text-anchor="end" font-size="34" font-weight="700" fill="#f4fbf7">17</text>

  <text x="66" y="266" font-size="27" fill="#cfe6d8">2025 年 · 全部退赛</text>
  <rect x="66" y="282" width="360" height="44" rx="8" fill="#8fd6a8" fill-opacity="0.72"/>
  <text x="834" y="318" text-anchor="end" font-size="34" font-weight="700" fill="#f4fbf7">10</text>

  <text x="66" y="382" font-size="27" fill="#cfe6d8">其中 退在资格赛开打之前</text>
  <rect x="66" y="398" width="288" height="44" rx="8" fill="#8fd6a8"/>
  <text x="834" y="434" text-anchor="end" font-size="34" font-weight="700" fill="#c6f65a">8</text>

  <line x1="66" y1="466" x2="834" y2="466" stroke="#8fd6a8" stroke-width="2" stroke-opacity="0.45"/>
  <text x="450" y="504" text-anchor="middle" font-size="26" fill="#cfe6d8">去年那张退赛表上，有一行写着郑钦文</text>
</svg>
"""

# 两站日程咬在一起——特殊豁免那条路的全部前提。日期来自 WTA 官方赛历
# （中网 9/30–10/11、武网 10/12–18）与武网官方公告（资格赛 10/10–11）。
_WUHAN_CLASH_DIAGRAM = """
<svg viewBox="0 0 900 480" xmlns="http://www.w3.org/2000/svg">
  <text x="450" y="42" text-anchor="middle" font-size="34" font-weight="700" fill="#f4fbf7">两站咬在一起的那两天</text>
  <text x="450" y="78" text-anchor="middle" font-size="26" fill="#cfe6d8">中网还没打完，武网资格赛已经开打</text>

  <text x="66" y="150" font-size="27" fill="#cfe6d8">中网正赛</text>
  <rect x="66" y="166" width="560" height="44" rx="8" fill="#8fd6a8" fill-opacity="0.72"/>
  <text x="66" y="238" font-size="26" fill="#cfe6d8">9 月 30 日</text>
  <text x="626" y="238" text-anchor="end" font-size="26" fill="#cfe6d8">10 月 11 日</text>

  <text x="66" y="308" font-size="27" fill="#cfe6d8">武网资格赛</text>
  <rect x="540" y="324" width="86" height="44" rx="8" fill="#c6f65a"/>
  <text x="583" y="396" text-anchor="middle" font-size="26" fill="#c6f65a">10 月 10、11 日</text>

  <line x1="66" y1="428" x2="834" y2="428" stroke="#8fd6a8" stroke-width="2" stroke-opacity="0.45"/>
  <text x="450" y="464" text-anchor="middle" font-size="26" fill="#cfe6d8">打进中网四强，才会压到这两天</text>
</svg>
"""

# 规则书那句话的主语，以及晚退赛罚款按排名分的档。
# 原文：2026 WTA 规则书 Section II.A（Player Commitment）与 IV.A.3.b.ii（罚款表）。
_WUHAN_COMMITMENT_DIAGRAM = """
<svg viewBox="0 0 900 560" xmlns="http://www.w3.org/2000/svg">
  <text x="450" y="42" text-anchor="middle" font-size="34" font-weight="700" fill="#f4fbf7">强制参赛，管的是谁</text>

  <rect x="56" y="70" width="788" height="126" rx="14" fill="#8fd6a8" fill-opacity="0.07" stroke="#8fd6a8" stroke-width="3"/>
  <text x="450" y="108" text-anchor="middle" font-size="26" fill="#cfe6d8">2026 WTA 规则书 第二章 A 节</text>
  <text x="450" y="146" text-anchor="middle" font-size="28" fill="#f4fbf7">报名截止那天够得上直接进正赛的人</text>
  <text x="450" y="184" text-anchor="middle" font-size="28" font-weight="700" fill="#c6f65a">必须参赛，缺席记 0 分</text>

  <text x="450" y="248" text-anchor="middle" font-size="27" fill="#cfe6d8">她那天排在替补第 7，这一条管不着她</text>

  <line x1="66" y1="278" x2="834" y2="278" stroke="#8fd6a8" stroke-width="2" stroke-opacity="0.45"/>
  <text x="450" y="318" text-anchor="middle" font-size="28" fill="#f4fbf7">但同一条写着 5 个身份都必须打</text>
  <text x="450" y="354" text-anchor="middle" font-size="26" fill="#cfe6d8">直接入围 · 资格赛出线 · 特殊豁免</text>
  <text x="450" y="388" text-anchor="middle" font-size="26" fill="#cfe6d8">幸运落败者 · 特殊排名</text>

  <line x1="66" y1="418" x2="834" y2="418" stroke="#8fd6a8" stroke-width="2" stroke-opacity="0.45"/>
  <text x="450" y="454" text-anchor="middle" font-size="26" fill="#cfe6d8">进去之后再退，罚款按报名截止那天的排名</text>
  <text x="170" y="506" font-size="28" fill="#f4fbf7">第 1 到 10</text>
  <text x="730" y="506" text-anchor="end" font-size="28" font-weight="700" fill="#f4fbf7">20000 美元</text>
  <text x="170" y="546" font-size="28" fill="#f4fbf7">第 51 到 100</text>
  <text x="730" y="546" text-anchor="end" font-size="28" font-weight="700" fill="#c6f65a">2500 美元</text>
</svg>
"""


# ── 「ATP 500 的第 4 张外卡」六张示意图 ───────────────────────────────
# 这一条整条是规则题：签表构成表、资格门槛、位置的来去、两个截止时间——
# **全是结构，没有一样拍得出来**（CLAUDE.md「示意图的触发条件是照片讲不清，
# 不是照片找不到」）。两张实拍留给「人」那两屏，其余六屏靠图说话。
# 调色和 `ranking-math` 那两张对齐，每屏只有一处 #c6f65a 强调色。

_APLUS_DRAW_DIAGRAM = """\
<svg viewBox="0 0 900 600" xmlns="http://www.w3.org/2000/svg">
  <text x="450" y="52" text-anchor="middle" fill="#f4fbf7"
        font-size="38" font-weight="800">中网男单正赛，一共 32 个位置</text>
  <text x="450" y="100" text-anchor="middle" fill="#cfe6d8"
        font-size="28" font-weight="700">ATP 500 的签表怎么分，规则书里写死了</text>

  <rect x="101" y="158" width="38" height="46" rx="7" fill="#8fd6a8"/>
  <rect x="145" y="158" width="38" height="46" rx="7" fill="#8fd6a8"/>
  <rect x="189" y="158" width="38" height="46" rx="7" fill="#8fd6a8"/>
  <rect x="233" y="158" width="38" height="46" rx="7" fill="#8fd6a8"/>
  <rect x="277" y="158" width="38" height="46" rx="7" fill="#8fd6a8"/>
  <rect x="321" y="158" width="38" height="46" rx="7" fill="#8fd6a8"/>
  <rect x="365" y="158" width="38" height="46" rx="7" fill="#8fd6a8"/>
  <rect x="409" y="158" width="38" height="46" rx="7" fill="#8fd6a8"/>
  <rect x="453" y="158" width="38" height="46" rx="7" fill="#8fd6a8"/>
  <rect x="497" y="158" width="38" height="46" rx="7" fill="#8fd6a8"/>
  <rect x="541" y="158" width="38" height="46" rx="7" fill="#8fd6a8"/>
  <rect x="585" y="158" width="38" height="46" rx="7" fill="#8fd6a8"/>
  <rect x="629" y="158" width="38" height="46" rx="7" fill="#8fd6a8"/>
  <rect x="673" y="158" width="38" height="46" rx="7" fill="#8fd6a8"/>
  <rect x="717" y="158" width="38" height="46" rx="7" fill="#8fd6a8"/>
  <rect x="761" y="158" width="38" height="46" rx="7" fill="#8fd6a8"/>
  <rect x="101" y="214" width="38" height="46" rx="7" fill="#8fd6a8"/>
  <rect x="145" y="214" width="38" height="46" rx="7" fill="#8fd6a8"/>
  <rect x="189" y="214" width="38" height="46" rx="7" fill="#8fd6a8"/>
  <rect x="233" y="214" width="38" height="46" rx="7" fill="#8fd6a8"/>
  <rect x="277" y="214" width="38" height="46" rx="7" fill="#8fd6a8"/>
  <rect x="321" y="214" width="38" height="46" rx="7" fill="#8fd6a8"/>
  <rect x="365" y="214" width="38" height="46" rx="7" fill="#8fd6a8"/>
  <rect x="409" y="214" width="38" height="46" rx="7" fill="#8fd6a8" opacity="0.5"/>
  <rect x="453" y="214" width="38" height="46" rx="7" fill="#8fd6a8" opacity="0.5"/>
  <rect x="497" y="214" width="38" height="46" rx="7" fill="#8fd6a8" opacity="0.5"/>
  <rect x="541" y="214" width="38" height="46" rx="7" fill="#8fd6a8" opacity="0.5"/>
  <rect x="585" y="214" width="38" height="46" rx="7" fill="none" stroke="rgba(244,251,247,.38)" stroke-width="2.5"/>
  <rect x="629" y="214" width="38" height="46" rx="7" fill="none" stroke="rgba(244,251,247,.38)" stroke-width="2.5"/>
  <rect x="673" y="214" width="38" height="46" rx="7" fill="none" stroke="rgba(244,251,247,.38)" stroke-width="2.5"/>
  <rect x="717" y="214" width="38" height="46" rx="7" fill="#c6f65a"/>
  <rect x="761" y="214" width="38" height="46" rx="7" fill="#8fd6a8" opacity="0.22"/>
  <rect x="101" y="316" width="32" height="32" rx="6" fill="#8fd6a8"/>
  <text x="153" y="341" fill="#cfe6d8" font-size="27" font-weight="700">直接入围 23-25 个（按排名）</text>
  <rect x="101" y="368" width="32" height="32" rx="6" fill="#8fd6a8" opacity="0.5"/>
  <text x="153" y="393" fill="#cfe6d8" font-size="27" font-weight="700">资格赛 4 个</text>
  <rect x="101" y="420" width="32" height="32" rx="6" fill="none" stroke="rgba(244,251,247,.38)" stroke-width="2.5"/>
  <text x="153" y="445" fill="#cfe6d8" font-size="27" font-weight="700">赛事自己的外卡 3 张</text>
  <rect x="101" y="472" width="32" height="32" rx="6" fill="#c6f65a"/>
  <text x="153" y="497" fill="#cfe6d8" font-size="27" font-weight="700">额外那 1 张：只能给 A+ 球员</text>
  <rect x="101" y="524" width="32" height="32" rx="6" fill="#8fd6a8" opacity="0.22"/>
  <text x="153" y="549" fill="#cfe6d8" font-size="27" font-weight="700">特殊豁免 0-1 个</text>
</svg>
"""

_APLUS_CARDS_DIAGRAM = """\
<svg viewBox="0 0 900 600" xmlns="http://www.w3.org/2000/svg">
  <text x="450" y="52" text-anchor="middle" fill="#f4fbf7"
        font-size="38" font-weight="800">男单 4 张外卡，3 张归中国球员</text>
  <text x="450" y="100" text-anchor="middle" fill="#cfe6d8"
        font-size="28" font-weight="700">第 4 张走的是另一条规则，不占那 3 张</text>

  <rect x="60" y="160" width="190" height="230" rx="16" fill="#8fd6a8" opacity="0.14" stroke="#8fd6a8" stroke-width="2.5"/>
  <text x="155" y="252" text-anchor="middle" fill="#f4fbf7" font-size="30" font-weight="800">布云朝克特</text>
  <text x="155" y="316" text-anchor="middle" fill="#cfe6d8" font-size="27" font-weight="700">赛事外卡</text>
  <rect x="270" y="160" width="190" height="230" rx="16" fill="#8fd6a8" opacity="0.14" stroke="#8fd6a8" stroke-width="2.5"/>
  <text x="365" y="252" text-anchor="middle" fill="#f4fbf7" font-size="34" font-weight="800">张之臻</text>
  <text x="365" y="316" text-anchor="middle" fill="#cfe6d8" font-size="27" font-weight="700">赛事外卡</text>
  <rect x="480" y="160" width="190" height="230" rx="16" fill="#8fd6a8" opacity="0.14" stroke="#8fd6a8" stroke-width="2.5"/>
  <text x="575" y="252" text-anchor="middle" fill="#f4fbf7" font-size="34" font-weight="800">商竣程</text>
  <text x="575" y="316" text-anchor="middle" fill="#cfe6d8" font-size="27" font-weight="700">赛事外卡</text>
  <rect x="690" y="160" width="190" height="230" rx="16" fill="#c6f65a" opacity="0.16" stroke="#c6f65a" stroke-width="3"/>
  <text x="785" y="252" text-anchor="middle" fill="#c6f65a" font-size="34" font-weight="800">勒纳·钱</text>
  <text x="785" y="316" text-anchor="middle" fill="#c6f65a" font-size="27" font-weight="700">A+ 外卡</text>
  <text x="450" y="452" text-anchor="middle" fill="#cfe6d8" font-size="29" font-weight="700">这 3 张一张没少，全给了中国球员</text>
  <text x="450" y="506" text-anchor="middle" fill="#c6f65a" font-size="29" font-weight="800">第 4 张在规则上只能给 A+ 球员</text>
</svg>
"""

_APLUS_ENTRY_DIAGRAM = """\
<svg viewBox="0 0 900 600" xmlns="http://www.w3.org/2000/svg">
  <text x="450" y="52" text-anchor="middle" fill="#f4fbf7"
        font-size="38" font-weight="800">9 月 1 日的参赛名单，23 个人</text>
  <text x="450" y="100" text-anchor="middle" fill="#cfe6d8"
        font-size="28" font-weight="700">名单按赛事周周一往前推约 28 天的排名生成</text>

  <rect x="148" y="158" width="38" height="46" rx="7" fill="#8fd6a8"/>
  <rect x="192" y="158" width="38" height="46" rx="7" fill="#8fd6a8"/>
  <rect x="236" y="158" width="38" height="46" rx="7" fill="#8fd6a8"/>
  <rect x="280" y="158" width="38" height="46" rx="7" fill="#8fd6a8"/>
  <rect x="324" y="158" width="38" height="46" rx="7" fill="#8fd6a8"/>
  <rect x="368" y="158" width="38" height="46" rx="7" fill="#8fd6a8"/>
  <rect x="412" y="158" width="38" height="46" rx="7" fill="#8fd6a8"/>
  <rect x="456" y="158" width="38" height="46" rx="7" fill="#8fd6a8"/>
  <rect x="500" y="158" width="38" height="46" rx="7" fill="#8fd6a8"/>
  <rect x="544" y="158" width="38" height="46" rx="7" fill="#8fd6a8"/>
  <rect x="588" y="158" width="38" height="46" rx="7" fill="#8fd6a8"/>
  <rect x="632" y="158" width="38" height="46" rx="7" fill="#8fd6a8"/>
  <rect x="676" y="158" width="38" height="46" rx="7" fill="#8fd6a8"/>
  <rect x="720" y="158" width="38" height="46" rx="7" fill="#8fd6a8"/>
  <rect x="148" y="214" width="38" height="46" rx="7" fill="#8fd6a8"/>
  <rect x="192" y="214" width="38" height="46" rx="7" fill="#8fd6a8"/>
  <rect x="236" y="214" width="38" height="46" rx="7" fill="#8fd6a8"/>
  <rect x="280" y="214" width="38" height="46" rx="7" fill="#8fd6a8"/>
  <rect x="324" y="214" width="38" height="46" rx="7" fill="#8fd6a8"/>
  <rect x="368" y="214" width="38" height="46" rx="7" fill="#8fd6a8"/>
  <rect x="412" y="214" width="38" height="46" rx="7" fill="#8fd6a8"/>
  <rect x="456" y="214" width="38" height="46" rx="7" fill="#8fd6a8"/>
  <rect x="500" y="214" width="38" height="46" rx="7" fill="#8fd6a8"/>
  <text x="450" y="322" text-anchor="middle" fill="#cfe6d8" font-size="28" font-weight="700">辛纳、兹维列夫、德约科维奇都在上面</text>
  <rect x="250" y="368" width="400" height="96" rx="14" fill="none" stroke="rgba(244,251,247,.38)" stroke-width="2.5"/>
  <text x="450" y="416" text-anchor="middle" fill="#c6f65a" font-size="34" font-weight="800">名单上没有勒纳·钱</text>
  <text x="450" y="450" text-anchor="middle" fill="#cfe6d8" font-size="26" font-weight="700">他当时世界第 13</text>
  <text x="450" y="524" text-anchor="middle" fill="#cfe6d8" font-size="28" font-weight="700">规则：承诺球员报了名，就自动进 500 赛正赛</text>
</svg>
"""

_APLUS_TIER_DIAGRAM = """\
<svg viewBox="0 0 900 600" xmlns="http://www.w3.org/2000/svg">
  <text x="450" y="52" text-anchor="middle" fill="#f4fbf7"
        font-size="38" font-weight="800">A+ 的资格，写死在规则书末尾</text>
  <text x="450" y="100" text-anchor="middle" fill="#cfe6d8"
        font-size="28" font-weight="700">「顶级球员规程」，全书只此一处定义</text>

  <rect x="60" y="152" width="370" height="170" rx="16" fill="#8fd6a8" opacity="0.14" stroke="#8fd6a8" stroke-width="2.5"/>
  <text x="245" y="218" text-anchor="middle" fill="#cfe6d8" font-size="28" font-weight="700">上一年年终排名</text>
  <text x="245" y="268" text-anchor="middle" fill="#f4fbf7" font-size="33" font-weight="800">前 30 的承诺球员</text>
  <rect x="470" y="152" width="370" height="170" rx="16" fill="#8fd6a8" opacity="0.14" stroke="#8fd6a8" stroke-width="2.5"/>
  <text x="655" y="218" text-anchor="middle" fill="#cfe6d8" font-size="28" font-weight="700">当下持有</text>
  <text x="655" y="268" text-anchor="middle" fill="#f4fbf7" font-size="33" font-weight="800">前 10 的保护排名</text>
  <text x="450" y="372" text-anchor="middle" fill="#cfe6d8" font-size="28" font-weight="700">两条占一条就行</text>
  <rect x="212" y="404" width="476" height="112" rx="16" fill="#c6f65a" opacity="0.16" stroke="#c6f65a" stroke-width="3"/>
  <text x="450" y="452" text-anchor="middle" fill="#c6f65a" font-size="34" font-weight="800">勒纳·钱 2025 年终第 28</text>
  <text x="450" y="494" text-anchor="middle" fill="#cfe6d8" font-size="26" font-weight="700">压在线里面，够得上第一条</text>
</svg>
"""

_APLUS_SLOT_DIAGRAM = """\
<svg viewBox="0 0 900 600" xmlns="http://www.w3.org/2000/svg">
  <text x="450" y="52" text-anchor="middle" fill="#f4fbf7"
        font-size="38" font-weight="800">第 4 张外卡，占的是谁的位置</text>
  <text x="450" y="100" text-anchor="middle" fill="#cfe6d8"
        font-size="28" font-weight="700">它从「直接入围」那一栏让出来，不是从外卡那栏</text>

  <text x="230" y="176" text-anchor="middle" fill="#cfe6d8" font-size="28" font-weight="700">用了这张卡</text>
  <text x="670" y="176" text-anchor="middle" fill="#cfe6d8" font-size="28" font-weight="700">不用这张卡</text>
  <rect x="60" y="208" width="340" height="80" rx="14" fill="#8fd6a8" opacity="0.12" stroke="#8fd6a8" stroke-width="2.5"/>
  <text x="90" y="260" fill="#f4fbf7" font-size="30" font-weight="800">直接入围</text>
  <text x="370" y="260" text-anchor="end" fill="#f4fbf7" font-size="34" font-weight="800">24</text>
  <rect x="60" y="304" width="340" height="80" rx="14" fill="#c6f65a" opacity="0.16" stroke="#c6f65a" stroke-width="3"/>
  <text x="90" y="356" fill="#f4fbf7" font-size="30" font-weight="800">外卡</text>
  <text x="370" y="356" text-anchor="end" fill="#c6f65a" font-size="34" font-weight="800">4</text>
  <rect x="500" y="208" width="340" height="80" rx="14" fill="#8fd6a8" opacity="0.12" stroke="#8fd6a8" stroke-width="2.5"/>
  <text x="530" y="260" fill="#f4fbf7" font-size="30" font-weight="800">直接入围</text>
  <text x="810" y="260" text-anchor="end" fill="#f4fbf7" font-size="34" font-weight="800">25</text>
  <rect x="500" y="304" width="340" height="80" rx="14" fill="#8fd6a8" opacity="0.12" stroke="#8fd6a8" stroke-width="2.5"/>
  <text x="530" y="356" fill="#f4fbf7" font-size="30" font-weight="800">外卡</text>
  <text x="810" y="356" text-anchor="end" fill="#f4fbf7" font-size="34" font-weight="800">3</text>
  <text x="450" y="452" text-anchor="middle" fill="#cfe6d8" font-size="28" font-weight="700">赛事不用它，位置回到入围名单</text>
  <text x="450" y="508" text-anchor="middle" fill="#f4fbf7" font-size="30" font-weight="800">回到名单，不是变成第 4 张外卡</text>
</svg>
"""

_APLUS_CLOCK_DIAGRAM = """\
<svg viewBox="0 0 900 600" xmlns="http://www.w3.org/2000/svg">
  <text x="450" y="52" text-anchor="middle" fill="#f4fbf7"
        font-size="38" font-weight="800">两张外卡，两个截止时间</text>
  <text x="450" y="100" text-anchor="middle" fill="#cfe6d8"
        font-size="28" font-weight="700">晚出来的那扇窗，是规则自己留的</text>

  <line x1="90" y1="250" x2="810" y2="250" stroke="rgba(244,251,247,.30)" stroke-width="3"/>
  <circle cx="170" cy="250" r="14" fill="#8fd6a8"/>
  <text x="170" y="206" text-anchor="middle" fill="#f4fbf7" font-size="29" font-weight="800">报名名单</text>
  <text x="170" y="304" text-anchor="middle" fill="#cfe6d8" font-size="26" font-weight="700">赛事周前约 28 天</text>
  <circle cx="450" cy="250" r="14" fill="#8fd6a8"/>
  <text x="450" y="206" text-anchor="middle" fill="#f4fbf7" font-size="29" font-weight="800">抽签日</text>
  <text x="450" y="304" text-anchor="middle" fill="#cfe6d8" font-size="26" font-weight="700">常规外卡必须报名字</text>
  <circle cx="730" cy="250" r="14" fill="#c6f65a"/>
  <text x="730" y="206" text-anchor="middle" fill="#c6f65a" font-size="29" font-weight="800">赛事周前的周五</text>
  <text x="730" y="304" text-anchor="middle" fill="#cfe6d8" font-size="26" font-weight="700">上午 10 点（美东）</text>
  <text x="450" y="400" text-anchor="middle" fill="#c6f65a" font-size="31" font-weight="800">A+ 外卡的截止，比常规外卡晚一大截</text>
  <text x="450" y="466" text-anchor="middle" fill="#cfe6d8" font-size="27" font-weight="700">星号里那句「来自该区域」——</text>
  <text x="450" y="514" text-anchor="middle" fill="#cfe6d8" font-size="27" font-weight="700">「区域」在规则书里从没为这张卡定义过</text>
</svg>
"""

_APLUS_CALENDAR_DIAGRAM = """\
<svg viewBox="0 0 900 600" xmlns="http://www.w3.org/2000/svg">
  <text x="450" y="52" text-anchor="middle" fill="#f4fbf7"
        font-size="38" font-weight="800">报名截止那天，他日程上有什么</text>
  <text x="450" y="100" text-anchor="middle" fill="#cfe6d8"
        font-size="28" font-weight="700">布拉格、伦敦、北京，3 周跨 2 块大陆</text>
  <line x1="100" y1="268" x2="800" y2="268" stroke="rgba(244,251,247,.30)" stroke-width="3"/>
  <circle cx="170" cy="268" r="15" fill="#8fd6a8"/>
  <text x="170" y="196" text-anchor="middle" fill="#f4fbf7" font-size="31" font-weight="800">9 / 18</text>
  <text x="170" y="236" text-anchor="middle" fill="#f4fbf7" font-size="29" font-weight="800">布拉格</text>
  <text x="170" y="324" text-anchor="middle" fill="#cfe6d8" font-size="26" font-weight="700">戴维斯杯资格赛</text>
  <circle cx="450" cy="268" r="15" fill="#8fd6a8"/>
  <text x="450" y="196" text-anchor="middle" fill="#f4fbf7" font-size="31" font-weight="800">9 / 25-27</text>
  <text x="450" y="236" text-anchor="middle" fill="#f4fbf7" font-size="29" font-weight="800">伦敦</text>
  <text x="450" y="324" text-anchor="middle" fill="#cfe6d8" font-size="26" font-weight="700">拉沃杯（首次入选）</text>
  <circle cx="740" cy="268" r="15" fill="#c6f65a"/>
  <text x="740" y="196" text-anchor="middle" fill="#c6f65a" font-size="31" font-weight="800">9 / 30</text>
  <text x="740" y="236" text-anchor="middle" fill="#f4fbf7" font-size="29" font-weight="800">北京</text>
  <text x="740" y="324" text-anchor="middle" fill="#cfe6d8" font-size="26" font-weight="700">中网开打</text>
  <text x="450" y="416" text-anchor="middle" fill="#cfe6d8" font-size="28" font-weight="700">拉沃杯名单 6 月 25 日就公布了</text>
  <text x="450" y="462" text-anchor="middle" fill="#cfe6d8" font-size="28" font-weight="700">比中网报名截止早了两个多月</text>
  <text x="450" y="524" text-anchor="middle" fill="#f4fbf7" font-size="27" font-weight="800">⚠️ 这是日程，不是他给的理由——双方都没说过</text>
</svg>
"""

_APLUS_QUEUE_DIAGRAM = """\
<svg viewBox="0 0 900 600" xmlns="http://www.w3.org/2000/svg">
  <text x="450" y="52" text-anchor="middle" fill="#f4fbf7"
        font-size="38" font-weight="800">这张卡作废，正赛会少一个人吗</text>
  <text x="450" y="100" text-anchor="middle" fill="#cfe6d8"
        font-size="28" font-weight="700">不会——线下面一直排着队</text>
  <text x="215" y="170" text-anchor="middle" fill="#f4fbf7" font-size="30" font-weight="800">入围名单</text>
  <rect x="120" y="194" width="190" height="26" rx="6" fill="#8fd6a8" opacity="0.85"/>
  <rect x="120" y="228" width="190" height="26" rx="6" fill="#8fd6a8" opacity="0.85"/>
  <rect x="120" y="262" width="190" height="26" rx="6" fill="#8fd6a8" opacity="0.85"/>
  <rect x="120" y="296" width="190" height="26" rx="6" fill="#8fd6a8" opacity="0.85"/>
  <rect x="120" y="330" width="190" height="26" rx="6" fill="#8fd6a8" opacity="0.85"/>
  <rect x="120" y="364" width="190" height="26" rx="6" fill="#8fd6a8" opacity="0.85"/>
  <line x1="106" y1="400" x2="324" y2="400" stroke="#c6f65a" stroke-width="3" stroke-dasharray="9 7"/>
  <text x="336" y="408" fill="#c6f65a" font-size="25" font-weight="800">正赛线</text>
  <rect x="120" y="410" width="190" height="26" rx="6" fill="none" stroke="rgba(244,251,247,.38)" stroke-width="2.5"/>
  <rect x="120" y="444" width="190" height="26" rx="6" fill="none" stroke="rgba(244,251,247,.38)" stroke-width="2.5"/>
  <rect x="120" y="478" width="190" height="26" rx="6" fill="none" stroke="rgba(244,251,247,.38)" stroke-width="2.5"/>
  <rect x="120" y="512" width="190" height="26" rx="6" fill="none" stroke="rgba(244,251,247,.38)" stroke-width="2.5"/>
  <text x="215" y="568" text-anchor="middle" fill="#cfe6d8" font-size="25" font-weight="700">线下面还排着队</text>
  <rect x="430" y="186" width="380" height="104" rx="14" fill="#8fd6a8" opacity="0.12" stroke="#8fd6a8" stroke-width="2.5"/>
  <text x="620" y="230" text-anchor="middle" fill="#cfe6d8" font-size="27" font-weight="700">资格赛还没开打</text>
  <text x="620" y="270" text-anchor="middle" fill="#f4fbf7" font-size="30" font-weight="800">名单往下顺延一个</text>
  <rect x="430" y="314" width="380" height="104" rx="14" fill="#8fd6a8" opacity="0.12" stroke="#8fd6a8" stroke-width="2.5"/>
  <text x="620" y="358" text-anchor="middle" fill="#cfe6d8" font-size="27" font-weight="700">资格赛已经开打</text>
  <text x="620" y="398" text-anchor="middle" fill="#f4fbf7" font-size="30" font-weight="800">补一个幸运落败者</text>
  <text x="620" y="470" text-anchor="middle" fill="#cfe6d8" font-size="26" font-weight="700">2025 年中网就有一例：</text>
  <text x="620" y="508" text-anchor="middle" fill="#cfe6d8" font-size="26" font-weight="700">埃切维里伤退 → 林德克内希递补</text>
</svg>
"""


# ── fils-tokyo-qualifying（网球有故事）的六张示意图 ─────────────────────────
# 全套出处写在 `_SCRIPTS["fils-tokyo-qualifying"]` 开头那段注释里：
# 名单与排名抄东京官网参赛名单原件（排名截至 2026-08-31），规则抄 2026 ATP
# 规则书第七章原文。⚠️ 图里的排名都是**那份名单上印着的数**，不是今天的排名。
_FILS_LIST_DIAGRAM = """\
<svg viewBox="0 0 900 600" xmlns="http://www.w3.org/2000/svg">
  <text x="450" y="52" text-anchor="middle" fill="#f4fbf7"
        font-size="38" font-weight="800">东京站正赛名单，24 个直接入围</text>
  <text x="450" y="98" text-anchor="middle" fill="#cfe6d8"
        font-size="28" font-weight="700">排名按 8 月 31 日那一期</text>

  <rect x="150" y="128" width="600" height="46" rx="10" fill="#8fd6a8" opacity="0.12"/>
  <text x="180" y="160" fill="#f4fbf7" font-size="28" font-weight="800">1　阿尔卡拉斯</text>
  <text x="720" y="160" text-anchor="end" fill="#f4fbf7" font-size="28" font-weight="800">第 3</text>
  <rect x="150" y="182" width="600" height="46" rx="10" fill="#8fd6a8" opacity="0.12"/>
  <text x="180" y="214" fill="#f4fbf7" font-size="28" font-weight="800">2　弗里茨</text>
  <text x="720" y="214" text-anchor="end" fill="#f4fbf7" font-size="28" font-weight="800">第 10</text>
  <rect x="150" y="236" width="600" height="46" rx="10" fill="none" stroke="#c6f65a" stroke-width="3" stroke-dasharray="10 8"/>
  <text x="180" y="268" fill="#c6f65a" font-size="28" font-weight="800">菲斯 不在名单上</text>
  <text x="720" y="268" text-anchor="end" fill="#c6f65a" font-size="28" font-weight="800">第 11</text>
  <rect x="150" y="290" width="600" height="46" rx="10" fill="#8fd6a8" opacity="0.12"/>
  <text x="180" y="322" fill="#f4fbf7" font-size="28" font-weight="800">3　蒂亚福</text>
  <text x="720" y="322" text-anchor="end" fill="#f4fbf7" font-size="28" font-weight="800">第 12</text>
  <text x="450" y="366" text-anchor="middle" fill="#cfe6d8" font-size="28" font-weight="700">……</text>
  <rect x="150" y="384" width="600" height="46" rx="10" fill="#8fd6a8" opacity="0.12"/>
  <text x="180" y="416" fill="#f4fbf7" font-size="28" font-weight="800">22　米切尔森</text>
  <text x="720" y="416" text-anchor="end" fill="#f4fbf7" font-size="28" font-weight="800">第 46</text>
  <rect x="150" y="438" width="600" height="46" rx="10" fill="#8fd6a8" opacity="0.12"/>
  <text x="180" y="470" fill="#f4fbf7" font-size="28" font-weight="800">24　鲁内（承诺球员）</text>
  <text x="720" y="470" text-anchor="end" fill="#f4fbf7" font-size="28" font-weight="800">第 133</text>
  <text x="450" y="540" text-anchor="middle" fill="#cfe6d8" font-size="27" font-weight="700">剩下 8 个位置：外卡 3 · 资格赛 4 · 特殊豁免 1</text>
</svg>
"""

_FILS_DEADLINE_DIAGRAM = """\
<svg viewBox="0 0 900 600" xmlns="http://www.w3.org/2000/svg">
  <text x="450" y="52" text-anchor="middle" fill="#f4fbf7"
        font-size="38" font-weight="800">东京站的几个截止时间</text>
  <text x="450" y="98" text-anchor="middle" fill="#cfe6d8"
        font-size="28" font-weight="700">都按美东时间，从赛事周周一 9 月 28 日倒推</text>

  <line x1="200" y1="140" x2="200" y2="552" stroke="rgba(244,251,247,.38)" stroke-width="3"/>
  <circle cx="200" cy="160" r="10" fill="#8fd6a8"/>
  <text x="90" y="170" fill="#cfe6d8" font-size="28" font-weight="700">8/23</text>
  <text x="236" y="170" fill="#f4fbf7" font-size="28" font-weight="700">他拿下辛辛那提冠军</text>
  <circle cx="200" cy="236" r="14" fill="#c6f65a"/>
  <text x="90" y="246" fill="#c6f65a" font-size="28" font-weight="800">8/31</text>
  <text x="236" y="246" fill="#c6f65a" font-size="30" font-weight="800">正赛报名截止（前 28 天中午）</text>
  <circle cx="200" cy="312" r="10" fill="#8fd6a8"/>
  <text x="90" y="322" fill="#cfe6d8" font-size="28" font-weight="700">9/7</text>
  <text x="236" y="322" fill="#f4fbf7" font-size="28" font-weight="700">资格赛报名截止（前 21 天）</text>
  <circle cx="200" cy="388" r="10" fill="#8fd6a8"/>
  <text x="90" y="398" fill="#cfe6d8" font-size="28" font-weight="700">9/25</text>
  <text x="236" y="398" fill="#f4fbf7" font-size="28" font-weight="700">额外那张 A+ 外卡截止</text>
  <circle cx="200" cy="464" r="10" fill="#8fd6a8"/>
  <text x="90" y="474" fill="#cfe6d8" font-size="28" font-weight="700">9/28</text>
  <text x="236" y="474" fill="#f4fbf7" font-size="28" font-weight="700">资格赛开打，两天打完</text>
  <circle cx="200" cy="540" r="10" fill="#8fd6a8"/>
  <text x="90" y="550" fill="#cfe6d8" font-size="28" font-weight="700">9/30</text>
  <text x="236" y="550" fill="#f4fbf7" font-size="28" font-weight="700">正赛开打</text>
</svg>
"""

_FILS_DOORS_DIAGRAM = """\
<svg viewBox="0 0 900 600" xmlns="http://www.w3.org/2000/svg">
  <text x="450" y="52" text-anchor="middle" fill="#f4fbf7"
        font-size="38" font-weight="800">截止之后才报名，只剩 3 种身份</text>
  <text x="450" y="98" text-anchor="middle" fill="#cfe6d8"
        font-size="28" font-weight="700">ATP 规则书 7.03 A.6「晚报名」，原文就这一句</text>

  <rect x="60" y="150" width="240" height="260" rx="18" fill="#8fd6a8" opacity="0.12" stroke="#8fd6a8" stroke-width="2.5"/>
  <text x="180" y="236" text-anchor="middle" fill="#f4fbf7" font-size="38" font-weight="800">外卡</text>
  <text x="180" y="300" text-anchor="middle" fill="#cfe6d8" font-size="27" font-weight="700">赛事说了算</text>
  <rect x="330" y="150" width="240" height="260" rx="18" fill="#c6f65a" opacity="0.14" stroke="#c6f65a" stroke-width="3"/>
  <text x="450" y="236" text-anchor="middle" fill="#c6f65a" font-size="38" font-weight="800">资格赛</text>
  <text x="450" y="300" text-anchor="middle" fill="#cfe6d8" font-size="27" font-weight="700">自己打进去</text>
  <rect x="600" y="150" width="240" height="260" rx="18" fill="#8fd6a8" opacity="0.12" stroke="#8fd6a8" stroke-width="2.5"/>
  <text x="720" y="236" text-anchor="middle" fill="#f4fbf7" font-size="38" font-weight="800">特殊豁免</text>
  <text x="720" y="300" text-anchor="middle" fill="#cfe6d8" font-size="27" font-weight="700">要够条件</text>
  <text x="450" y="484" text-anchor="middle" fill="#f4fbf7" font-size="30" font-weight="800">没有第 4 种</text>
  <text x="450" y="530" text-anchor="middle" fill="#cfe6d8" font-size="27" font-weight="700">排名再高，也补不回那份名单</text>
</svg>
"""

_FILS_WILDCARD_DIAGRAM = """\
<svg viewBox="0 0 900 600" xmlns="http://www.w3.org/2000/svg">
  <text x="450" y="52" text-anchor="middle" fill="#f4fbf7"
        font-size="38" font-weight="800">东京的外卡，一张也轮不到他</text>
  <text x="450" y="98" text-anchor="middle" fill="#cfe6d8"
        font-size="28" font-weight="700">3 张常规外卡 ＋ 1 张额外的 A+ 外卡</text>

  <text x="200" y="164" text-anchor="middle" fill="#cfe6d8" font-size="28" font-weight="700">常规 3 张：赛事定</text>
  <rect x="60" y="186" width="280" height="62" rx="12" fill="#8fd6a8" opacity="0.12"/>
  <text x="84" y="228" fill="#f4fbf7" font-size="28" font-weight="800">岛袋将</text>
  <text x="316" y="228" text-anchor="end" fill="#cfe6d8" font-size="27" font-weight="700">第 88</text>
  <rect x="60" y="258" width="280" height="62" rx="12" fill="#8fd6a8" opacity="0.12"/>
  <text x="84" y="300" fill="#f4fbf7" font-size="28" font-weight="800">坂本怜</text>
  <text x="316" y="300" text-anchor="end" fill="#cfe6d8" font-size="27" font-weight="700">第 157</text>
  <rect x="60" y="330" width="280" height="62" rx="12" fill="#8fd6a8" opacity="0.12"/>
  <text x="84" y="372" fill="#f4fbf7" font-size="28" font-weight="800">锦织圭</text>
  <text x="316" y="372" text-anchor="end" fill="#cfe6d8" font-size="27" font-weight="700">第 481</text>

  <text x="630" y="164" text-anchor="middle" fill="#cfe6d8" font-size="28" font-weight="700">A+ 那张：看去年年终排名</text>
  <line x1="420" y1="300" x2="840" y2="300" stroke="rgba(244,251,247,.6)" stroke-width="3" stroke-dasharray="10 8"/>
  <text x="836" y="288" text-anchor="end" fill="#f4fbf7" font-size="27" font-weight="800">前 30 这条线</text>
  <rect x="420" y="200" width="300" height="62" rx="12" fill="#8fd6a8" opacity="0.12"/>
  <text x="444" y="242" fill="#f4fbf7" font-size="28" font-weight="800">勒纳·钱 第 28</text>
  <rect x="420" y="330" width="300" height="62" rx="12" fill="#c6f65a" opacity="0.16" stroke="#c6f65a" stroke-width="3"/>
  <text x="444" y="372" fill="#c6f65a" font-size="28" font-weight="800">菲斯 第 39</text>

  <text x="450" y="468" text-anchor="middle" fill="#cfe6d8" font-size="27" font-weight="700">勒纳·钱同一周在北京就是拿这张卡进的正赛</text>
  <text x="450" y="516" text-anchor="middle" fill="#f4fbf7" font-size="29" font-weight="800">菲斯 2025 背伤，年终掉到第 39</text>
</svg>
"""

_FILS_EXEMPT_DIAGRAM = """\
<svg viewBox="0 0 900 600" xmlns="http://www.w3.org/2000/svg">
  <text x="450" y="52" text-anchor="middle" fill="#f4fbf7"
        font-size="38" font-weight="800">特殊豁免，只救排名不够的人</text>
  <text x="450" y="98" text-anchor="middle" fill="#cfe6d8"
        font-size="28" font-weight="700">ATP 规则书 7.10，两个条件要同时满足</text>

  <rect x="80" y="146" width="740" height="120" rx="16" fill="#8fd6a8" opacity="0.12" stroke="#8fd6a8" stroke-width="2.5"/>
  <text x="120" y="198" fill="#cfe6d8" font-size="28" font-weight="700">条件一</text>
  <text x="120" y="244" fill="#f4fbf7" font-size="30" font-weight="800">上一周还在别的比赛里，赶不上资格赛</text>
  <rect x="80" y="290" width="740" height="120" rx="16" fill="#c6f65a" opacity="0.14" stroke="#c6f65a" stroke-width="3"/>
  <text x="120" y="342" fill="#cfe6d8" font-size="28" font-weight="700">条件二</text>
  <text x="120" y="388" fill="#c6f65a" font-size="30" font-weight="800">截止那天的排名，本来够不上直接入围</text>
  <text x="450" y="476" text-anchor="middle" fill="#cfe6d8" font-size="28" font-weight="700">东京靠排名直接进的最后一个：第 46</text>
  <text x="450" y="526" text-anchor="middle" fill="#f4fbf7" font-size="30" font-weight="800">菲斯第 11，第二条就不成立</text>
</svg>
"""

_FILS_QUALIFYING_DIAGRAM = """\
<svg viewBox="0 0 900 600" xmlns="http://www.w3.org/2000/svg">
  <text x="450" y="52" text-anchor="middle" fill="#f4fbf7"
        font-size="38" font-weight="800">资格赛：连赢 2 场才进正赛</text>
  <text x="450" y="98" text-anchor="middle" fill="#cfe6d8"
        font-size="28" font-weight="700">东京的资格赛，4 个正赛名额</text>

  <rect x="60" y="160" width="220" height="130" rx="16" fill="#8fd6a8" opacity="0.12" stroke="#8fd6a8" stroke-width="2.5"/>
  <text x="170" y="214" text-anchor="middle" fill="#cfe6d8" font-size="27" font-weight="700">9 月 28 日</text>
  <text x="170" y="262" text-anchor="middle" fill="#f4fbf7" font-size="32" font-weight="800">第一轮</text>
  <text x="315" y="238" text-anchor="middle" fill="#cfe6d8" font-size="40" font-weight="800">→</text>
  <rect x="350" y="160" width="220" height="130" rx="16" fill="#8fd6a8" opacity="0.12" stroke="#8fd6a8" stroke-width="2.5"/>
  <text x="460" y="214" text-anchor="middle" fill="#cfe6d8" font-size="27" font-weight="700">9 月 29 日</text>
  <text x="460" y="262" text-anchor="middle" fill="#f4fbf7" font-size="32" font-weight="800">第二轮</text>
  <text x="605" y="238" text-anchor="middle" fill="#cfe6d8" font-size="40" font-weight="800">→</text>
  <rect x="640" y="160" width="200" height="130" rx="16" fill="#c6f65a" opacity="0.14" stroke="#c6f65a" stroke-width="3"/>
  <text x="740" y="214" text-anchor="middle" fill="#cfe6d8" font-size="27" font-weight="700">9 月 30 日</text>
  <text x="740" y="262" text-anchor="middle" fill="#c6f65a" font-size="32" font-weight="800">正赛</text>

  <rect x="110" y="346" width="680" height="96" rx="14" fill="none" stroke="rgba(244,251,247,.38)" stroke-width="2.5"/>
  <text x="450" y="390" text-anchor="middle" fill="#f4fbf7" font-size="29" font-weight="800">资格赛第一个球打出去之后</text>
  <text x="450" y="428" text-anchor="middle" fill="#cfe6d8" font-size="27" font-weight="700">这一周他不能再接受任何外卡（7.12）</text>
  <text x="450" y="516" text-anchor="middle" fill="#cfe6d8" font-size="27" font-weight="700">资格赛报名截止在赛事周前 21 天，比正赛晚一周</text>
</svg>
"""


_FILS_PRECEDENT_DIAGRAM = """\
<svg viewBox="0 0 900 600" xmlns="http://www.w3.org/2000/svg">
  <text x="450" y="52" text-anchor="middle" fill="#f4fbf7"
        font-size="38" font-weight="800">前 20 打资格赛，以前有过</text>
  <text x="450" y="98" text-anchor="middle" fill="#cfe6d8"
        font-size="28" font-weight="700">两次都是资格赛头号种子</text>

  <rect x="60" y="134" width="780" height="104" rx="14" fill="#8fd6a8" opacity="0.12"/>
  <text x="90" y="178" fill="#cfe6d8" font-size="27" font-weight="700">2018 伊斯特本</text>
  <text x="90" y="220" fill="#f4fbf7" font-size="30" font-weight="800">索克：资格赛第一轮就输了</text>
  <rect x="60" y="254" width="780" height="150" rx="14" fill="#8fd6a8" opacity="0.12"/>
  <text x="90" y="298" fill="#cfe6d8" font-size="27" font-weight="700">2023 女王杯</text>
  <text x="90" y="340" fill="#f4fbf7" font-size="30" font-weight="800">保罗：连赢 2 场，打进正赛</text>
  <text x="90" y="382" fill="#cfe6d8" font-size="27" font-weight="700">同一张签表的 4 号种子：19 岁的菲斯</text>
  <rect x="60" y="420" width="780" height="104" rx="14" fill="#c6f65a" opacity="0.14" stroke="#c6f65a" stroke-width="3"/>
  <text x="90" y="464" fill="#cfe6d8" font-size="27" font-weight="700">2026 东京</text>
  <text x="90" y="506" fill="#c6f65a" font-size="30" font-weight="800">菲斯：世界第 11</text>
  <text x="450" y="566" text-anchor="middle" fill="#cfe6d8" font-size="26" font-weight="700">TennisTemple：2007 年以来排名最高的一次</text>
</svg>
"""

# ── 字卡稿数据（P1：数据出代码）─────────────────────────────
# 原 6,317 行 `_SCRIPTS` 字面量已迁 `specs/explainers/scripts/<slug>.json`
# （提取：`tools/extract_explainer_scripts.py`；形状与 `episodes/*.json` 先例一致，
# 字段顺序即 `ExplainerSegment` 的位置参数）。公开接口不变：`_SCRIPTS` 仍是
# 可变映射，`.get/[]/in/迭代/setitem` 全照旧——`_DEFAULT_SLUG` 在下面照常
# 往里加它那条，测试的 `monkeypatch.setitem` 也照常。首次访问才读盘。
# ⚠️ R1：`_SCRIPTS` 只许突变（setitem），不许重绑定成新 dict——仓里有
# `from … import _SCRIPTS` 直接绑对象的调用方，重绑会让它们静默漏掉新条目。
_SCRIPTS_FIELDS = ("kind", "label", "title", "narration", "image", "credit",
                   "points", "diagram", "question")


def _script_beat(row: dict) -> tuple:
    """JSON 的具名 beat → 原位置元组（points 的 list 转回 tuple，原长度还原）。"""
    return tuple(
        tuple(row[field]) if field == "points" else row[field]
        for field in _SCRIPTS_FIELDS
        if field in row
    )

class _LazyScripts(MutableMapping):
    """首次访问才读盘的 `_SCRIPTS`（接口约束见数据文件索引与提取工具）。"""

    def __init__(self, root: Path):
        self._root = Path(root)
        self._data: dict | None = None

    def _load(self) -> dict:
        if self._data is None:
            try:
                index = json.loads(
                    (self._root / "index.json").read_text(encoding="utf-8"))
            except FileNotFoundError:
                raise FileNotFoundError(
                    f"字卡稿数据不在 {self._root}——specs/explainers/scripts "
                    "未检出（sparse-checkout 漏了 specs/？）或数据未随仓发布"
                ) from None
            data = {}
            for entry in index["slugs"]:
                payload = json.loads(
                    (self._root / entry["file"]).read_text(encoding="utf-8"))
                data[payload["slug"]] = tuple(
                    _script_beat(beat) for beat in payload["beats"])
            self._data = data
        return self._data

    def __getitem__(self, slug):
        return self._load()[slug]

    def __setitem__(self, slug, beats):
        self._load()[slug] = beats

    def __delitem__(self, slug):
        del self._load()[slug]

    def __iter__(self):
        return iter(self._load())

    def __len__(self):
        return len(self._load())


_SCRIPTS: dict[str, tuple[tuple, ...]] = _LazyScripts(
    _REPO / "specs" / "explainers" / "scripts")


# The caption's opening hook and its hashtags belong to the topic, not to the
# function. They used to be literals inside the caption builder, written for
# Hawk-Eye — so the moment a second deck existed, the yellow-ball post opened
# with a line about line calls and tagged itself #鹰眼 #电子司线 #法网.
# 小红书的标签**要放满五个**，账号所有者定的。这组是兜底，正常每条片子都该在
# `_CAPTIONS` 里写自己的五个——但兜底本身也必须是五个，否则漏写条目的那条会
# 无声地少两个标签。thiem-football 就是这么发出去只带三个的：它在 _CAPTIONS
# 里没有条目，而当时的默认组只有三个，其余 15 条各自写满了，光看别的条看不出
# 这个洞。判据落在 test_每条片子的标签都放满五个。
_DEFAULT_TAGS = ("网球", "网球时差", "网球冷知识", "网球科普", "网球运动")
_CAPTIONS: dict[str, dict] = {
    'atp250-medvedev-hangzhou-2026': {'hook': '梅总杭州夺冠：赛事级别、参赛任务和排名积分，是三件事。用费德勒、纳达尔、阿尔卡拉斯、德约等真实先例讲清楚。',
     'tags': ('网球', '网球时差', '梅德韦德夫', '杭州公开赛', '网球冷知识')},

    "fils-tokyo-qualifying": {
        # ⚠️ 小红书正文卡 1000 字，要点那部分自动拼进来就占五百多字（第一版
        # 1031 字当场红），所以这里只写结论和那几个数，规则细节交给要点。
        "hook": (
            "2024 年东京冠军菲斯，这次不在东京站的正赛名单上。官网注脚：因为选手这边"
            "报名手续上的原因，预定从资格赛出场。正赛报名截止是美东 8 月 31 日中午，"
            "他 8 天前刚拿下辛辛那提冠军。\n"
            "ATP 规则书 7.03 A.6：截止之后才报名，只能靠外卡、资格赛、特殊豁免进正赛。"
            "A+ 外卡要去年年终前 30，他 2025 背伤后年终第 39；特殊豁免只给排名够不上直入的人。"
            "同一张名单上，第 133 的鲁内是承诺球员，报了名就自动进正赛。"
        ),
        "tags": ("网球", "网球时差", "菲斯", "东京", "网球冷知识"),
    },
    "a-plus-wildcard": {
        # ⚠️ 小红书正文卡 1000 字，而正文 = 这段 hook ＋ 七屏要点 ＋ 收尾 ＋ tag，
        # **自动那部分就占四百多字**。所以这里只写结论和那几个可核的数，
        # 别把旁白整段搬过来。
        "hook": (
            "中网男单 4 张正赛外卡，3 张给了中国球员，第 4 张给了世界第 13 的"
            "勒纳·钱。为什么？\n"
            "因为这第 4 张在 ATP 规则书里不在赛事那一栏。ATP 500 的签表"
            "构成表写着：32 签 ＝ 直入 23-25 ＋ 资格赛 4 ＋ 外卡 3-4 ＋ 特殊豁免 "
            "0-1。「3-4」后面挂着星号——第 4 张是额外的，只能给「A+ 球员」："
            "上一年年终前 30，或持有前 10 保护排名。勒纳·钱 2025 年终第 28。\n"
            "世界第 13 为什么还要外卡？ATP 9 月 1 日公布的北京站参赛名单 23 人，"
            "没有他——挡住他的是报名，不是排名。\n"
            "它挤掉人了吗？挤掉了——让出的是直入那一栏的最后一个，"
            "不是任何一张中国外卡。"
        ),
        "tags": ("网球", "网球时差", "中网", "勒纳·钱", "网球冷知识"),
    },
    "ranking-math": {
        "hook": "ATP 说一年数 19 个成绩，WTA 说 18 个——其实两边都是 18 个必算的"
        "格子，再加一个年终总决赛，差别只在于谁把总决赛算进了对外说的那个数。\n"
        "而这 18 个里，男子有 12 个、女子有 11 个是规则书钉死的，剩下那几个才轮到"
        "自己挑。\n"
        "中网和武网都在中国，却不在同一个桶里：中网是男女合办，7 个里取 6 个；"
        "武网是女子独办，3 个里取 1 个。没被取中的不作废，掉进自选池接着抢。",
        "tags": ["网球", "网球时差", "ATP", "WTA", "网球冷知识"],
    },
    "finals-venues": {
        # ⚠️ 两行讲的是**因果**不是编年史：第一行摆反常（十五座城市 vs 温网一百年
        # 没挪过），第二行把原因说出来（招标第一条就是出资）。
        "hook": (
            "年终总决赛去过 15 座城市——温网在同一块地上打了 100 多年，"
            "而它一次都没留住过。\n"
            "根子不在网球：WTA 招标的第一条标准就是「有没有能力出资」，"
            "而撑住那笔奖金的，从来不是赛事自己挣的。"
        ),
        "tags": ("网球", "网球时差", "年终总决赛", "深圳", "网球冷知识"),
    },
    "wuhan-alternate": {
        # ⚠️ 小红书正文卡 1000 字（平台定的，不是可调的），而正文 = 这段 hook
        # ＋ 六屏要点 ＋ 收尾 ＋ tag，**自动那部分就占 483 字**。所以这里只写
        # 结论和那个最耐人寻味的细节，**数字交给底下的要点那几行**——把旁白
        # 整段搬过来正是超标的原因（第一版 887 字，合起来 1370，当场红）。
        "hook": (
            "武网正赛入围名单已出，郑钦文替补第 7 位，还有机会进正赛吗？\n"
            "9 月 16 日武网公布首批 43 人名单，世界前 10 悉数出战。郑钦文不在这 43 个人里，"
            "以世界第 52 排在正赛替补第 7 位。报名截止那天是 9 月 14 日，"
            "她刚靠美网八强从第 121 涨回第 52，还是差 7 位。\n"
            "3 条路：等 7 个直接入围的人退赛递补；靠中网打进四强，拿到整站唯一那个特殊豁免；"
            "或者 10 月 10 日自己去打资格赛连赢 2 场。"
            "而且第一条和第三条不冲突——规则允许她两头挂着。\n"
            "最耐人寻味的是去年：2025 武网那张退赛名单上，有一行写着郑钦文。"
            "右肘手术后没能恢复，她退出武网，位置递补给了博萨斯·马内罗。"
            "今年她站在同一张名单的另一头。\n"
            "还有很多人问的那个：武网是强制千分赛，不去会记 0 分吗？"
            "规则书那句话的主语是「报名截止那天够得上直接进正赛的人」——她那天够不上，"
            "所以不去不记 0 分。但从那 3 条路里任何一条进去的那一刻，这一条立刻生效。"
            "对她来说，强制参赛不是一道门槛，是一副手铐。"
        ),
        "tags": ("网球", "网球时差", "郑钦文", "武网", "网球冷知识"),
    },
    "big-three": {
        "hook": (
            "9 月 14 日新一期 ATP 排名，德约科维奇从第 5 掉到第 12——"
            "前十里，费德勒、纳达尔、德约科维奇一个都没有了。\n"
            "上一次出现这种情况是 2002 年 10 月：那个月的世界第一还是休伊特，"
            "费德勒才刚刚第一次挤进前十，纳达尔 16 岁、德约科维奇 15 岁，都还没出道。\n"
            "二十四年里他们把顶上那几个位置坐满了：纳达尔连续 912 周待在前十"
            "（2005 年 4 月到 2023 年 3 月，将近十八年没掉出去过），"
            "费德勒连续 237 周排在世界第一，德约科维奇累计 428 周。"
            "这三个数来自三种不同的算法，摆在一起不是一张排行榜，是同一件事的三个样子。\n"
            "费德勒 2022 年在拉沃尔杯退役，41 岁，职业生涯最后一场打的是双打，搭档是纳达尔；"
            "两年后纳达尔在戴维斯杯告别，38 岁。现在只剩德约科维奇还在打，39 岁。\n"
            "半个月前的美网首轮，他输给世界第 49 的纳沃内，"
            "那是他职业生涯第一次在美网第一轮就出局。赛后他说：过去那些成就他一直很骄傲，"
            "但是现在就是现在。走出球场的时候，人群里有人举着一块牌子——谢谢你曾经激励过我。\n"
            "而今天排在前十的那些人里，辛纳和阿尔卡拉斯今年都因为伤病缺席过大满贯，"
            "阿尔卡拉斯还说往后打算多给自己留一点休息。"
        ),
        "tags": ("网球", "网球时差", "德约科维奇", "三巨头", "网球冷知识"),
    },
    "promotional-fees": {
        "hook": (
            "九月三十号那一周，辛纳在北京，阿尔卡拉斯在东京——"
            "同一天开打，同一天结束，都是 ATP500。\n"
            "翻开 ATP 二〇二六年的规则书，第一章一点一六条，标题是「推广费」。"
            "默认是一分都不许收；而整本书只给了一个例外："
            "ATP500 和 ATP250 这两档赛事，可以支付推广服务费。\n"
            "也就是说大满贯不许，大师赛不许——不是因为它们更干净，"
            "是因为那几档强制参赛，人本来就得来，不用买。"
            "而这两档不强制，这把工具是它们唯一能抢人的东西。\n"
            "规矩有牙：违规给钱，球员那头罚到六万美元并追缴，最多停赛三年；"
            "赛事那头要交出全部记录接受查账，不交罚十万、可以终止会籍。\n"
            "可整本书里有一个数字自始至终没出现——到底给了多少。那一栏从来不公布。\n"
            # ⚠️ 这一段是整条文案的安全阀，**不许删**：全片没有、也不能有任何
            # 一句说这两个人拿了钱。查下来没有一手报道把出场费和这两人这两站
            # 连起来；阿卡本人给的理由是想去个没打过的球场，而且他是去卫冕。
            "最后说清楚一句：这条片子讲的是规则本身。"
            "辛纳和阿尔卡拉斯为什么各去一站，他们自己给的理由是赛程和球场，"
            "没有任何公开记录说这里面有推广费。"
        ),
        "tags": ("网球", "网球时差", "网球规则", "ATP500", "网球冷知识"),
    },
    "second-serve-clock": {
        "hook": (
            "谢尔顿在美网决赛后要求给二发设个时限——"
            "而规则书里，二发那一段本来就没有钟。\n"
            "发球计时器只对一发生效：25 秒算到「一发被击出」为止，"
            "一发失误之后的擦汗、走动、拍二十下球，"
            "都不落在任何一个计时窗口里。\n"
            "但没有钟不等于没人管：拖得算不算太久由主裁自由裁量，"
            "兹维列夫本届半决赛和决赛各吃过一次时间违例。\n"
            "罗迪克在自己的播客里说：二发也需要一块钟——"
            "你不能在一发和二发之间拍二十几下球，"
            "然后在凌晨三点收场的时候一脸震惊。\n"
            # ⚠️ 这两件事原来占了两行 225 字，把第 ⑦⑧ 屏的内容整段搬进了
            # 正文，正文因此涨到 1118 字——**超过小红书那一格的 1000 字上限，
            # 粘不进去**（账号所有者 2026-09-15：「可复制的正文超出 1000 字
            # 了，后续要改进」）。收成一行之后 973 字。
            # ⚠️ 三个统计数字**不在这儿重印**：第 ⑦ 屏的要点里本来就逐条印着
            # （20 秒 58.5%/21.5s、25 秒 26.3%/21.6s、澳网整分 40.2→41.0），
            # 同一组数在同一份正文里说两遍正是超标的直接原因。hook 的职责是
            # 钩子不是摘要——全库别的 hook 都是 2~4 行，这条原来 6 行是异常值。
            # 出处写在 `_SCRIPTS` 那一屏的注释里（两篇论文 ＋ Tennis
            # Abstract）；**正文里不挂「数据来源：」注脚**（CLAUDE.md
            # 2026-09-03 那条，来源写进注解不写进文案）。
            # ⚠️「试了三届」＝ 2023 首试 ＋ 2024、2025 沿用，出处同在第 ⑧ 屏。
            "不过钟并没有让比赛变快：20 秒换成 25 秒，"
            "松的是违规的定义，球员花的时间只差 0.1 秒"
            "——而给二发设限这条路，ATP 在新生代总决赛已经试了三届。"
        ),
        "tags": ("网球", "网球时差", "谢尔顿", "网球规则", "美网"),
    },
    "qualifier-ceiling": {
        "hook": (
            "郑钦文从美网资格赛打回正赛。那从资格赛出发的人，最远能走到哪儿？\n"
            "公开赛年代 58 年：女子出过 1 个冠军（拉杜卡努 2021 美网）"
            "和 1 个亚军（赫瓦林斯卡今年法网）；\n"
            "男子只有 5 个人进过半决赛，一个决赛都没有——美网那一格到今天还是空的。"
        ),
        "tags": ("网球", "网球时差", "郑钦文", "资格赛", "网球冷知识"),
    },
    "wawrinka-wildcard": {
        "hook": (
            "美网八张男单外卡里，有两张根本不是美网自己能给的——孟菲尔斯和波皮林"
            "走的是和法网、澳网的互换名额。美网真正能决定的六张，全给了美国人。\n"
            "瑞士没有这种协议。2016 年在这块场地上夺冠的那个人，一条通道都不在。\n"
            "8 月 25 日他发文告别纽约；第二天，拿到第八张的人因伤退赛，位置才空出来。"
        ),
        "tags": ("网球", "网球时差", "瓦林卡", "美网", "外卡"),
    },

    "gauff-right-coco": {
        "hook": (
            "现场原话里没有克耶高斯——把他加进来的是评论区。\n"
            "更关键的是：同一首歌的双关，高芙在 2023 年美网发布会上就已经解释过。"
        ),
        "tags": ("网球", "网球时差", "高芙", "rightCoco", "网球有故事"),
    },
    "kostyuk-champion-test": {
        "hook": (
            "从法网到辛辛那提，科斯秋克连续四次输球；\n"
            "击败她的四个人，最后全部捧起了当站奖杯。"
        ),
        "tags": ("网球", "网球时差", "科斯秋克", "高芙", "WTA"),
    },
    "wang-sabalenka": {
        "hook": (
            "四年前的澳网次轮，王欣瑜在罗德·拉沃尔球场 6-1 拿走了萨巴伦卡的第一盘——\n"
            "那场球的总得分是 84 比 83，多的那一分在她手上，她还是输了。"
        ),
        "tags": ("网球", "网球时差", "王欣瑜", "萨巴伦卡", "辛辛那提"),
    },
    "eala-anisimova": {
        "hook": (
            "一个 6 月在柏林赢下莱巴金娜、8 月拿到生涯第一个冠军；\n"
            "另一个排到过世界第三，今年最好的成绩停在二月的一个四强。两人第一次交手。"
        ),
        "tags": ("网球", "网球时差", "伊埃拉", "阿尼西莫娃", "辛辛那提"),
    },
    "fonseca-oconnell": {
        "hook": (
            "三个月前的法网第三轮，19 岁的丰塞卡两盘落后，在菲利普·夏蒂埃打了 4 小时 57 分，"
            "把德约科维奇翻了过来。\n"
            "明天对面站着的这个人 32 岁、世界第 129，是从资格赛打起、四场才走到第三轮的。"
        ),
        "tags": ("网球", "网球时差", "丰塞卡", "奥康奈尔", "ATP1000"),
    },
    "equal-pay": {
        "hook": (
            "同一站比赛、同一块场地，第一轮就输：男选手 23760 美元，女选手 11270。\n"
            "而差得最多的不是冠军那一格——是人最多的第一轮。"
        ),
        "tags": ("网球", "网球时差", "奖金", "同工同酬", "WTA"),
    },
    "nadal-academy": {
        "hook": (
            "纳达尔学院宣布「史上第一次六人同时进前 100」，八周之后这个数字就不对了——\n"
            "第七个是黄泽林。而七个人到那儿时，从 13 岁到 21 岁都有。"
        ),
        "tags": ("网球", "网球时差", "黄泽林", "纳达尔学院", "伊埃拉"),
    },
    "special-exempt": {
        "hook": (
            "华盛顿两场决赛被雨推到周一，而加拿大站的资格赛两天前就打完了。\n"
            "规则给这件事留了一个位置叫特殊豁免——大师赛和 500 赛，整站只有一个。"
        ),
        "tags": ("网球", "网球时差", "布云朝克特", "特殊豁免", "网球冷知识"),
    },
    "pr-allowance": {
        "hook": (
            "保护排名不是年卡：停 6–12 个月给 9 站或 9 个月，两个上限同时倒计时。\n"
            "而且进了签表就扣一站，不看输赢——商竣程为了够到它，放弃了 2025 年的温网。"
        ),
        "tags": ("网球", "网球时差", "商竣程", "保护排名", "网球冷知识"),
    },
    "svitolina-handshake": {
        "hook": (
            "8 月 7 日多伦多，斯维托丽娜赢下波塔波娃后转身离场，没有握手——这不是 WTA 的规定，"
            "是她 4 年没变过的界限。\n"
            "但这条线不是按国籍画的：2018 年战前改籍的，她握手；"
            "只有战后才改籍、又没表过态的，不握。"
        ),
        "tags": ("网球", "网球时差", "斯维托丽娜", "网球礼仪", "多伦多"),
    },
    "challenger-climb": {
        "hook": (
            "同一周，ATP250 的 8 号种子比挑战赛的 1 号种子还高 36 位——低级别的对手没有更强。\n"
            "难的是兑换率：挑战赛冠军赢 5 场 125 分，ATP250 赢 2 场就有 100 分。"
        ),
        "tags": ("网球", "网球时差", "张之臻", "挑战赛", "网球冷知识"),
    },
    "entry-deadline": {
        "hook": (
            "2026 美网的正赛名单，7 月 20 日就锁上了——正赛周周一往前推六周。\n"
            "男子直入线第 101，女子第 102；之后涨的用不上，跌的也不还。"
        ),
        "tags": ("网球", "网球时差", "商竣程", "郑钦文", "网球冷知识"),
    },
    "weeks-at-no1": {
        "hook": (
            "世界第一设榜五十年，只有 29 个人坐上去过——连续最久的格拉芙和小威廉姆斯各 186 周。\n"
            "最少的那一个一辈子只坐过两周，而且她是三十一年之后才知道的：当年的成绩单漏录进了电脑。"
        ),
        "tags": ("网球", "网球时差", "莱巴金娜", "世界第一", "网球冷知识"),
    },
    "golden-masters": {
        "hook": (
            "男子集齐九站大师赛有个名字，叫金大师，吉尼斯世界纪录有正式条目。\n"
            "女子这边找不到对应的说法——要拿满，先得有一张固定的表，"
            "而女子那十站到 2024 年才定下来。"
        ),
        "tags": ("网球", "网球时差", "斯瓦泰克", "金大师", "网球冷知识"),
    },
    "gamesmanship": {
        "hook": (
            "「盘外招」不是球迷发明的词——gamesmanship 就写在 ATP 规则书里，全书出现 3 次。\n"
            "而鞋那一条更细：坏了主裁应当停表，没坏想换不准；分界是坏没坏，不是换不换。"
        ),
        "tags": ("网球", "网球时差", "霍达尔", "网球规则", "网球冷知识"),
    },
    "heat-rule": {
        "hook": (
            "德约倒下那天，辛辛那提的气温只有 28.6 度——听起来一点都不吓人。\n"
            "而今年起 ATP 判「太热」不看气温：新规则那个数里，湿球占七成，气温只占一成。"
        ),
        "tags": ("网球", "网球时差", "德约科维奇", "高温规则", "网球冷知识"),
    },
    "mandatory-1000": {
        "hook": (
            "辛纳今年把打过的五个大师赛全赢了，蒙特利尔、辛辛那提两个没去——大师赛是强制的。\n"
            "ATP 规则书写着：处罚自动生效、不可申诉。可算下来，那一笔是零。"
        ),
        "tags": ("网球", "网球时差", "辛纳", "大师赛", "网球冷知识"),
    },    "comeback-middle": {
        "hook": (
            "同一个部位、几乎同一台手术，一个五个月后拿了温网，一个再没回去。\n"
            "而在中段那几个月，两条路长得一模一样——郑钦文现在正走在那一段里。"
        ),
        "tags": ("网球", "网球时差", "德约科维奇", "郑钦文", "网球冷知识"),
    },
    "protected-ranking": {
        "hook": (
            "「保护排名」这四个字翻拧了——ATP 规则书里它叫 Entry Protection，进赛保护。\n"
            "它替你报名，一个字都不保你的排名，而且只保护彻底停下来的人。"
        ),
        "tags": ("网球", "网球时差", "郑钦文", "保护排名", "网球冷知识"),
    },
    "lucky-loser": {
        "hook": (
            "资格赛输掉的人，可以因为别人退赛递补进正赛——这个身份叫幸运落败者。\n"
            "卢布列夫和高芙的第一个冠军，都是这么来的。"
        ),
        "tags": ("网球", "网球时差", "幸运落败者", "卢布列夫", "网球冷知识"),
    },
    "bu-lucky-loser": {
        "hook": (
            "五天前资格赛出局、机票都订好的人，因为一次伤退被叫回来，然后只让 12 号种子拿了 4 局。\n"
            "幸运落败者在大满贯怎么补、拿多少钱、最远走到哪儿——这一期用布云朝克特这一张讲清楚。"
        ),
        "tags": ("网球", "网球时差", "布云朝克特", "幸运落败者", "美网"),
    },
    "hawkeye": {
        "hook": (
            "一颗球压没压线，网球用了一百年才把这句话从人眼交给摄像机。\n"
            "现在四大满贯里，只剩一个地方还没交。"
        ),
        "tags": ("网球", "网球时差", "鹰眼", "电子司线", "网球冷知识"),
    },
    "masters-format": {
        "hook": (
            "世界第一辛纳、德约科维奇同一天退出蒙特利尔大师赛。\n"
            "赛事方这次没忍住——问题出在赛程，还是出在球员？"
        ),
        "tags": ("网球", "网球时差", "ATP", "大师赛", "辛纳"),
    },
    "queue": {
        "hook": (
            "四大满贯里只有温网和法网，当天排队还能坐进中央球场。\n"
            "代价是：在草地上睡一晚。"
        ),
        "tags": ("网球", "网球时差", "温网", "排队", "网球冷知识"),
    },
    "rufus": {
        "hook": (
            "温网有一名员工，工牌上的职位写着「赶鸟员」。\n"
            "它是一只鹰。2012 年，它还被人偷走过三天。"
        ),
        "tags": ("网球", "网球时差", "温网", "猛禽", "网球冷知识"),
    },
    "wimbledon-whites": {
        "hook": (
            "温网所有人都穿白，这条规矩管到什么程度？内衣也得是白的。\n"
            "直到 2023 年，才松了一道口子。"
        ),
        "tags": ("网球", "网球时差", "温网", "网球规则", "网球冷知识"),
    },
    "longest-match": {
        "hook": (
            "2010 年温网首轮，一片外场，两个没什么人关注的名字。\n"
            "他们在那里打了三天，11 小时 5 分钟——记分牌先撑不住了。"
        ),
        "tags": ("网球", "网球时差", "温网", "网球纪录", "网球冷知识"),
    },
    "yellow-ball": {
        "hook": (
            "网球是黄色的，这件事其实还不到六十年。\n"
            "在那之前，它白了将近一百年——把它改成黄色的不是球员，是电视。"
        ),
        "tags": ("网球", "网球时差", "网球冷知识", "温网", "网球历史"),
    },
    "roof": {
        "hook": (
            "温网中央球场的屋顶，规则只写了两种情况可以关：下雨，或者光线不足。\n"
            "2025 年八点半关，2026 年七点四十关——同一周的伦敦，差了五十分钟。"
        ),
        "tags": ("网球", "网球时差", "温网", "德约科维奇", "网球规则"),
    },
    "ten-champions": {
        "hook": (
            "维纳斯玫瑰露水盘的盘座上，十年刻了十个名字，一个都没重复。\n"
            "同样这十届，男单只有五个人在轮着抱杯——这算好事还是坏事？"
        ),
        "tags": ("网球", "网球时差", "温网", "诺斯科娃", "女子网球"),
    },
    "ball-pick": {
        "hook": (
            "球童递上来三四个球，球员只留两个——那两眼在看什么？\n"
            "答案是毛。而换球的两个数字更怪：先打 7 局，之后每 9 局。"
        ),
        "tags": ("网球", "网球时差", "网球规则", "网球冷知识", "发球"),
    },
    "shot-clock": {
        "hook": (
            "发球只有 25 秒，这条规矩你大概知道。\n"
            "但今年它悄悄变了一处：钟不再等主裁报分，一分打完就自己开始走。"
        ),
        "tags": ("网球", "网球时差", "网球规则", "阿尔卡拉斯", "ATP"),
    },
    "zheng-eala": {
        "hook": (
            "三年前的亚运会半决赛，郑钦文赢了对面那个人，然后拿走金牌。那一年钦文 21 岁。\n"
            "三年后再见，对手也 21 岁，是生涯新高世界第 28；钦文自己要靠一张外卡才能进正赛。\n"
            "排名会掉，人还在场上。"
        ),
        "tags": ("网球", "网球时差", "郑钦文", "伊埃拉", "WTA"),
    },
    "eala-mcnally": {
        "hook": (
            "一个刚拿下自己第一个巡回赛冠军，从世界第 28 跳到第 20。\n"
            "一个刚从跌出前一千位的肘伤里爬回来，本站又淘汰了卫冕温网冠军。\n"
            "两人从来没交过手——第三轮，第一次见面就是对方。"
        ),
        "tags": ("网球", "网球时差", "伊埃拉", "麦克纳莉", "WTA"),
    },
    "shang-nishikori": {
        "hook": (
            "锦织圭宣布了：2026 年打完就退役。\n"
            "他是公开赛年代唯一一个代表亚洲国家打进大满贯男单决赛的球员——2014 年美网。\n"
            "7 月 27 日华盛顿首轮，对面站着 21 岁的商竣程；两年前在成都，是他把锦织圭淘汰的。"
        ),
        "tags": ("网球", "网球时差", "商竣程", "锦织圭", "ATP"),
    },
    "venus-potapova": {
        "hook": (
            "去年这一站，45 岁的维纳斯赢了一场，那是 2004 年之后 WTA 最年长的单打胜利。\n"
            "赛后被问为什么回来，她说：我得回来上保险，我天天跑医院。\n"
            "然后她补了一句：说到底就是爱，够爱就会去付出。\n"
            "今年她 46 岁，又回到同一块场地，手里又是一张外卡。"
        ),
        "tags": ("网球", "网球时差", "维纳斯威廉姆斯", "WTA", "华盛顿站"),
    },
    "wong-lehecka": {
        "hook": (
            "世界第 108 打世界第 12，中间差了 96 位。\n"
            "但公开赛年代第一个打进大满贯正赛、第一个赢下大满贯正赛、"
            "第一个打进第三轮的香港男子，都是黄泽林一个人。\n"
            "2023 年杭州亚运会，他救了 5 个赛点淘汰吴易昺；"
            "2025 年迈阿密，他赢过世界第 14 的谢尔顿。\n"
            "7 月 30 日 09:00，洛斯卡沃斯中心球场第一场。"
        ),
        "tags": ("网球", "网球时差", "黄泽林", "莱赫奇卡", "洛斯卡沃斯"),
    },
    "wildcard": {
        "hook": (
            "签表上那两个字母 WC，是主办方直接发的正赛资格：不看排名，也不用打资格赛。\n"
            "规则书写得很直白——一名球员能拿到几张外卡，不设任何限制。\n"
            "今年七月，一个人靠它打进温网四强；另一个人在等一张始终没等到的外卡。"
        ),
        "tags": ("网球", "网球时差", "网球规则", "郑钦文", "温网"),
    },
    "thiem-football": {
        "hook": (
            "2020 年 9 月 13 日，他在纽约 0-2 落后翻盘，拿下生涯唯一一座大满贯。\n"
            "五年后的同一天，他在奥地利第八级联赛替补上场，12 分钟后打进一球。\n"
            "中间那几年叫手腕伤——31 岁那年他退役了。\n"
            "今年 7 月，他在足协重新登记成了球员。踢球的。"
        ),
        # 人名一律查译名表：player_zh("Dominic Thiem") → 蒂姆。
        "tags": ("网球", "网球时差", "蒂姆", "美网", "足球"),
    },
    "cramp-timeout": {
        "hook": (
            "三个赛点，勒纳·钱在腿抽筋的那一局全丢了——最后还是赢下了比赛。\n"
            "ATP 规则书写得很直白：球员不能为抽筋申请医疗暂停，只能趁换边治疗。"
        ),
        "tags": ("网球", "网球时差", "勒纳·钱", "医疗暂停", "网球冷知识"),
    },
    "tour-balls": {
        "hook": (
            "美网之前的四个星期，球员要打四种不一样的球——2023 年那一年，女子巡回赛用过 19 种型号。\n"
            "球打软了会变重，想打出原来的速度就得自己加力，那份力压在手腕、肘和肩上。"
        ),
        "tags": ("网球", "网球时差", "网球肘", "阿尔卡拉斯", "网球冷知识"),
    },
}


#: 全称断言的出处认领：`{slug: {"<把那句话抄进键里>": "…核过的记录… https://A/… ；https://B/…"}}`。
#:
#: 「零胜／唯一一个／史上第一／从来没有」和「一共只进过三次决赛，三次全部拿下」这一族
#: **一个反例就倒**，写了就要两个不同主机的穷举出处——和竖版短片 spec 的 `_claims`
#: 同一个口径、同一份判据（`tools/absolute_claims.py`）。这张表 2026-09-27 才有：
#: 之前解说片这条线一道闸都没有，`wawrinka-wildcard`「一共只进过三次大满贯决赛」
#: 推了微信才被指出是四次（f58553ef）。装闸之前的存量挂在
#: `absolute_claims.EXPLAINER_LEGACY`，只许减不许加；`tools/explainer_preflight.py`
#: 在渲染之前就查（`explainer.yml` 第一步）。
_CLAIMS: dict[str, dict[str, str]] = {}


@dataclass(frozen=True)
class Column:
    """A named strand of the account, printed on every card it produces.

    A column is a promise, not a decoration: the reader who sees 网球有故事
    expects something that will still be true next year. Mixing promises costs
    the label its meaning — a match preview published under 网球有故事 would be
    stale the moment play begins, and nothing on the card would have said so.

    ⚠️ 2026-09-15 起解说视频这条线**只剩 `网球有故事` 一个**（见 `COLUMNS`）。
    `perishable` 这一维是「开球之前」留下来的，撤掉的那个栏目还在
    `_RETIRED_COLUMNS` 里给已发的片子用，所以这个字段照旧要有。
    """

    name: str
    promise: str
    # Does the piece expire? Evergreen columns can be re-shared any time;
    # a perishable one is only true until the match starts, so its copy has
    # to say when that is.
    perishable: bool


COLUMNS: dict[str, Column] = {
    "网球有故事": Column(
        name="网球有故事",
        promise="一个人人见过、没人讲得清的网球现象，讲清它的来历和现在。",
        perishable=False,
    ),
    # ⚠️ **2026-09-15 账号所有者把栏目收敛到三个**：只保留「赛场之上」「赛后开麦」
    # 「网球有故事」，而且「**不光是停掉，还要将代码和配套的测试都拿掉**」。
    # 解说视频这条线名下原来有两个，「开球之前」（比赛前瞻）2026-08-17 就不再做
    # 新的了，现在从这张表里整个拿掉——**不在这张表里 ＝ 生产不出来**：
    # `column_of` 查不到就抛 KeyError，`_OPENINGS` 里写上它也挂不上去。
    # 它名下已经发出去的 9 条挂在 `_RETIRED_COLUMNS` / `_ARCHIVED_DECKS` 底下，
    # 那儿写着为什么那 9 条留着。判据 `test_解说视频的栏目只剩网球有故事一个`。
    #
    # 一度还有 First Serve / Second Serve 两个英文栏目（专收「讲一个人」的片子），
    # 以及「握手之后」（一场刚打完的比赛对两个人各意味着什么）。三个都撤了，
    # 理由是同一条：**五个栏目读者记不住**。栏目是承诺，多一个就薄一分。
    #
    # 「握手之后」撤得最干净——**名下一条片子都没有**。它和「赛场之上」的界线本来
    # 按握手划（后者管比赛本身，它管这场对两个人的意义），但一年下来没有一条片子
    # 真的需要那条界线：想讲意义的时候，把意义讲进「赛场之上」的配音里就够了，
    # 读者并不需要为此多记一个名字。
    #
    # 那类片子现在去哪儿：夺冠、复出、告别本身都是一场刚打完的比赛，归「赛场之上」，
    # 只是配音的重心往前推到他这些年。真到了「塞不进去」的那天再重开，
    # 设计和取舍都在 git 历史里，不用重想一遍。
    #
    # ⚠️ **「赛场之上」和「赛后开麦」不在这个表里**：这个表只管解说视频卡面上印的
    # 台头，那两条是另外的生产线（集锦视频 / 采访视频），台头在各自的渲染里。
    # 全账号的栏目总表在 docs/columns.md。**加栏目要两处一起改**——曾经因为
    # push_reel.py 的默认值和这里对不上，休伊特那条片子海报印「网球有故事」、
    # 微信标题却写「赛场之上」。
}

DEFAULT_COLUMN = "网球有故事"

#: 撤掉的栏目，**只为已经发出去的片子留着**——不是一张「还能用」的表。
#:
#: 「开球之前」2026-08-17 停止做新的、2026-09-15 整个撤销（账号所有者把栏目
#: 收敛到三个）。它名下 9 条片子已经推送出去了，卡上印的就是这个名字，所以
#: 这条记录还要查得到：`column_of` 对**那 9 条**照旧返回当年那份承诺，别的
#: 一律抛 KeyError。换句话说这张表**只许减不许加**，而且它不参与生产——
#: `COLUMNS` 才是「现在还能做哪些栏目」的那张表。
_RETIRED_COLUMNS: dict[str, Column] = {
    "开球之前": Column(
        name="开球之前",
        promise="一场还没开打的比赛，把两边这几年的来路摆在一起；不预测结果。",
        perishable=True,
    ),
}

#: 挂在撤掉的栏目名下、**已经推送出去**的那些片子。**只许减不许加。**
#:
#: ⚠️ 为什么这 9 条的 deck 定义没跟着栏目一起删掉：`_SCRIPTS` 里的 slug 是
#: **别处名单的主语**——`tests/test_explainer_budget.py` 的 `_OVER_BUDGET` /
#: `_COVER_TWO_LINES`、`tests/test_cover_resolution.py` 的 `_UNDERSIZED` 和那条
#: 「够铺满但推不动」的集合里各挂着其中几条，那些名单都有「名单里的片子必须
#: 真的存在」的自检。把 deck 删掉，那两条线的判据当场红，而红的原因跟它们要
#: 守的事一点关系都没有。删它们要和那两个文件一起改，不是这一处的事。
_ARCHIVED_DECKS = frozenset({
    "eala-anisimova", "eala-mcnally", "fonseca-oconnell", "shang-nishikori",
    "shang-rublev", "venus-potapova", "wang-sabalenka", "wong-lehecka",
    "zheng-eala",
})


def explainer_column(slug: str) -> str:
    """The column a deck is published under."""
    return (_OPENINGS.get(slug) or {}).get("column") or DEFAULT_COLUMN


def column_of(slug: str) -> Column:
    """The column record behind a deck. Raises on a name nobody registered."""
    name = explainer_column(slug)
    if name in COLUMNS:
        return COLUMNS[name]
    # 撤掉的栏目只认它名下**已经发出去**的那几条：新片子挂上去要当场炸，
    # 否则「这个栏目不做了」就只是一句写在文档里的话。
    if name in _RETIRED_COLUMNS and slug in _ARCHIVED_DECKS:
        return _RETIRED_COLUMNS[name]
    if name in _RETIRED_COLUMNS:
        raise KeyError(
            f"「{name}」这个栏目撤掉了，不再往里加新的片子（{slug}）——"
            "球打完做「赛场之上」，只讲来路做「网球有故事」"
        )
    # a typo here would silently invent a column nobody promised
    raise KeyError(
        f"{slug} 声明的栏目「{name}」没有登记在 COLUMNS 里"
    )


# The first seconds decide whether anyone stays, and a deck that opens on
# beat one makes the viewer work out the subject for themselves. Every deck
# now opens on the question it answers, said out loud and set large.
_OPENINGS: dict[str, dict] = {
    'atp250-medvedev-hangzhou-2026': {'topic': '世界前十，也打 ATP 250',
     'question': '梅总来杭州夺冠\n大牌也能打小比赛？',
     'narration': '世界第六的梅总，在杭州夺冠了。大牌球员，为什么能来打二百五十级别的比赛？',
     'image': 'assets/explainer/atp250-medvedev-hangzhou-2026/medvedev-hangzhou-r2.jpg',
     'credit': 'Tennis TV official / 2026-09-26 Hangzhou second round',
     'gloss': '250 冠军积分 · 500 参赛任务',
     'cards_why': '用户明确要求「最好用图片配合字卡的形式讲」「规则也可以用一些图表做展示」「多找几个案例啊」。案例用对应年份赛事实拍或原始签表信息，抽象的参赛任务与积分替换用原创图表。',
     'canvas': '3:4'},

    "fils-tokyo-qualifying": {
        "topic": "世界第 11，要从资格赛打起",
        "question": "世界第 11\n为什么要打资格赛？",
        # ⚠️ 第一句 16 字，落在 5 秒决定窗口里。第二句把「两年前在这儿捧杯」
        # 提到最前面——那是这条片子的情绪落点，别让它等到第 ② 屏。
        "narration": "世界第十一，为什么要打资格赛？东京站下周开打，"
        "两年前在这里捧杯的菲斯，这次不在正赛名单上。"
        "他的排名一点问题都没有——卡住他的，是报名那一步。",
        "gloss": "ATP 规则书里的「晚报名」",
        # 封面用人，不用示意图：这一问的反差就在人身上——一个刚捧起大师赛奖杯
        # 的人，下周要去打资格赛。规则结构交给正文六张示意图。
        # ⚠️ 原图 2560×1707 横构图，封面是居中裁；居中裁会切掉他半边身子，所以
        # **入库前预裁成 3:4**（x=300..1580，整高 1707），人和奖杯落在正中，
        # 铺满 1080×1440 只要 0.84×，不放大。
        "image": "assets/explainer/fils-tokyo-qualifying/fils_cincinnati_2026_trophy.jpg",
        "credit": "辛辛那提公开赛官网官方图 · 2026 年 8 月 23 日，"
                  "菲斯夺得辛辛那提男单冠军后抱着奖杯",
        "tags": ("网球", "网球时差", "菲斯", "东京", "网球冷知识"),
        # 2026-09-26 认领：走**字卡**。账号所有者点名要「字卡配图片」，而且题材
        # 本身属于 2026-08-09 定的第一种例外——**天然图表题材**：主语是一条规则
        # （7.03 A.6 晚报名只剩三种身份）和三扇门各自的门槛、四个截止时间，
        # 是结构不是动作。何况这件事**还没打**：资格赛 9/28 才开始，没有任何比赛
        # 画面拍得到「他不在名单上」。
        "cards_why": "账号所有者点名要字卡配图片；题材也是天然图表题材：讲的是"
        "ATP 规则书「晚报名只剩外卡、资格赛、特殊豁免三种身份」和三扇门各自的门槛、"
        "东京站的四个截止时间，是结构不是动作，而资格赛还没开打、没有比赛画面可剪；"
        "六张示意图承担主要信息，三张官方实拍负责让人看见当事人。",
    },
    "a-plus-wildcard": {
        "topic": "ATP 500 的第 4 张外卡，只能给一种人",
        "question": "中网外卡为什么给了美国人？",
        "narration": "中网外卡为什么给了美国人？男单四张正赛外卡，前三张给了"
        "中国球员，第四张给了世界第十三的勒纳·钱。可这第四张，在 ATP 的规则书里"
        "本来就不在赛事自己那一栏——它有自己的门槛，也有自己的截止时间。",
        "gloss": "规则书里的「A+ 外卡」",
        # 封面画的是**标题问的那个东西**：32 个正赛位置怎么分，第 4 张外卡从哪儿来。
        # 和 `ranking-math`（19 个格子）同一个做法——答案是一个**可数的结构**，
        # 一张球员实拍只能证明「有人在打球」，说不出「位置就这么多、第 4 张是额外的」。
        # ⚠️ 和第 ⑤ 屏那张不重复：那张是「用 / 不用」两栏数字的对照（24 对 25），
        # 这张是**可数的格子**（一共 32 个，各自属于哪一类）。
        "diagram": _APLUS_DRAW_DIAGRAM,
        # 2026-09-21 认领：走**字卡**而不是默认的视频剪辑那条路。
        # 属于 2026-08-09 定死的第一种例外——**天然图表题材**。
        # 这一条的主语是一条规则的构造：签表构成表（32 个位置怎么分）、A+ 的
        # 资格门槛（年终前 30 ／ 前 10 保护排名）、那个位置的来去（用了从直入
        # 让一个、不用退回名单）、以及两个差了三周的截止时间。**全是结构不是动作**，
        # 没有任何一段比赛画面拍得出「这一张是额外的、只能给这种人」。
        # 和 `ranking-math` / `mandatory-1000` / `pr-allowance` 同族（规则原文
        # ＋ 数据对比）。两张实拍留给「人」那两屏（去年的亚军盘），不占规则屏。
        "cards_why": "天然图表题材：讲的是 ATP 500 签表构成表的结构（32 ＝ 直入 "
        "23-25 ＋ 资格赛 4 ＋ 外卡 3-4 ＋ 特殊豁免 0-1）、A+ 的两条资格门槛、"
        "额外那张外卡的位置来去，以及两个相差三周的截止时间，是结构不是动作，"
        "比赛画面拍不出来；六张示意图承担主要信息，两张实拍只负责让人看见当事人。",
    },
    "ranking-math": {
        "topic": "积分不是加法：打得多，不等于算得多",
        "question": "打了一年，为什么只算19个？",
        "narration": "打了一年，为什么只算十九个？网球的世界排名，不是把一年"
        "打下来的分数全加起来——男子女子都只有十八个必算的格子，再加一个年终"
        "总决赛。多打出来的那些能不能算上，要看它够不够好。",
        "gloss": "18 个必算 ＋ 年终总决赛",
        # 2026-09-19 账号所有者：「封面换一个能表示积分的图片」。
        # 原来是郑钦文举拳的官方实拍——那张表达的是「赢球」，不是「积分」。
        # 积分是**结构**，照片拍不出来（CLAUDE.md「示意图的触发条件是照片讲不清，
        # 不是照片找不到」），所以封面改画这 19 个 / 18 个格子本身：标题问
        # 「为什么只算 19 个」，图里就是那 19 个格。
        # 和 `gamesmanship` 封面画规则书原文摘句同一个做法——「证据本身比一张脸
        # 更抓人，不是退而求其次」。⚠️ 和第 ② 屏那张不重复：那张是按长度比例的
        # 条形（谁占多少），这张是**可数的格子**（一共几个）。
        "diagram": '<svg viewBox="0 0 900 600" xmlns="http://www.w3.org/2000/svg">\n  <text x="450" y="48" text-anchor="middle" fill="#f4fbf7"\n        font-size="38" font-weight="800">算进排名的，就这么多格</text>\n  <text x="450" y="96" text-anchor="middle" fill="#cfe6d8"\n        font-size="28" font-weight="700">打了多少个不重要，够不够好才重要</text>\n\n  <text x="60" y="172" fill="#f4fbf7" font-size="32" font-weight="800">ATP</text>\n  <text x="60" y="208" fill="#cfe6d8" font-size="27" font-weight="700">18 个必算</text>\n  <rect x="200" y="146" width="30" height="60" rx="7" fill="#8fd6a8"/>\n  <rect x="233" y="146" width="30" height="60" rx="7" fill="#8fd6a8"/>\n  <rect x="266" y="146" width="30" height="60" rx="7" fill="#8fd6a8"/>\n  <rect x="299" y="146" width="30" height="60" rx="7" fill="#8fd6a8"/>\n  <rect x="332" y="146" width="30" height="60" rx="7" fill="#8fd6a8" opacity=".62"/>\n  <rect x="365" y="146" width="30" height="60" rx="7" fill="#8fd6a8" opacity=".62"/>\n  <rect x="398" y="146" width="30" height="60" rx="7" fill="#8fd6a8" opacity=".62"/>\n  <rect x="431" y="146" width="30" height="60" rx="7" fill="#8fd6a8" opacity=".62"/>\n  <rect x="464" y="146" width="30" height="60" rx="7" fill="#8fd6a8" opacity=".62"/>\n  <rect x="497" y="146" width="30" height="60" rx="7" fill="#8fd6a8" opacity=".62"/>\n  <rect x="530" y="146" width="30" height="60" rx="7" fill="#8fd6a8" opacity=".62"/>\n  <rect x="563" y="146" width="30" height="60" rx="7" fill="#8fd6a8" opacity=".62"/>\n  <rect x="596" y="146" width="30" height="60" rx="7" fill="none" stroke="rgba(244,251,247,.38)" stroke-width="2.5"/>\n  <rect x="629" y="146" width="30" height="60" rx="7" fill="none" stroke="rgba(244,251,247,.38)" stroke-width="2.5"/>\n  <rect x="662" y="146" width="30" height="60" rx="7" fill="none" stroke="rgba(244,251,247,.38)" stroke-width="2.5"/>\n  <rect x="695" y="146" width="30" height="60" rx="7" fill="none" stroke="rgba(244,251,247,.38)" stroke-width="2.5"/>\n  <rect x="728" y="146" width="30" height="60" rx="7" fill="none" stroke="rgba(244,251,247,.38)" stroke-width="2.5"/>\n  <rect x="761" y="146" width="30" height="60" rx="7" fill="none" stroke="rgba(244,251,247,.38)" stroke-width="2.5"/>\n  <rect x="824" y="146" width="30" height="60" rx="7" fill="#c6f65a"/>\n  <text x="60" y="308" fill="#f4fbf7" font-size="32" font-weight="800">WTA</text>\n  <text x="60" y="344" fill="#cfe6d8" font-size="27" font-weight="700">18 个必算</text>\n  <rect x="200" y="282" width="30" height="60" rx="7" fill="#8fd6a8"/>\n  <rect x="233" y="282" width="30" height="60" rx="7" fill="#8fd6a8"/>\n  <rect x="266" y="282" width="30" height="60" rx="7" fill="#8fd6a8"/>\n  <rect x="299" y="282" width="30" height="60" rx="7" fill="#8fd6a8"/>\n  <rect x="332" y="282" width="30" height="60" rx="7" fill="#8fd6a8" opacity=".62"/>\n  <rect x="365" y="282" width="30" height="60" rx="7" fill="#8fd6a8" opacity=".62"/>\n  <rect x="398" y="282" width="30" height="60" rx="7" fill="#8fd6a8" opacity=".62"/>\n  <rect x="431" y="282" width="30" height="60" rx="7" fill="#8fd6a8" opacity=".62"/>\n  <rect x="464" y="282" width="30" height="60" rx="7" fill="#8fd6a8" opacity=".62"/>\n  <rect x="497" y="282" width="30" height="60" rx="7" fill="#8fd6a8" opacity=".62"/>\n  <rect x="530" y="282" width="30" height="60" rx="7" fill="#8fd6a8" opacity=".62"/>\n  <rect x="563" y="282" width="30" height="60" rx="7" fill="none" stroke="rgba(244,251,247,.38)" stroke-width="2.5"/>\n  <rect x="596" y="282" width="30" height="60" rx="7" fill="none" stroke="rgba(244,251,247,.38)" stroke-width="2.5"/>\n  <rect x="629" y="282" width="30" height="60" rx="7" fill="none" stroke="rgba(244,251,247,.38)" stroke-width="2.5"/>\n  <rect x="662" y="282" width="30" height="60" rx="7" fill="none" stroke="rgba(244,251,247,.38)" stroke-width="2.5"/>\n  <rect x="695" y="282" width="30" height="60" rx="7" fill="none" stroke="rgba(244,251,247,.38)" stroke-width="2.5"/>\n  <rect x="728" y="282" width="30" height="60" rx="7" fill="none" stroke="rgba(244,251,247,.38)" stroke-width="2.5"/>\n  <rect x="761" y="282" width="30" height="60" rx="7" fill="none" stroke="rgba(244,251,247,.38)" stroke-width="2.5"/>\n  <rect x="824" y="282" width="30" height="60" rx="7" fill="#c6f65a"/>\n  <rect x="200" y="424" width="32" height="32" rx="6" fill="#8fd6a8"/>\n  <text x="248" y="450" fill="#cfe6d8" font-size="27" font-weight="700">4 个大满贯</text>\n  <rect x="520" y="424" width="32" height="32" rx="6" fill="#8fd6a8" opacity=".62"/>\n  <text x="568" y="450" fill="#cfe6d8" font-size="27" font-weight="700">强制的 1000</text>\n\n  <rect x="200" y="504" width="32" height="32" rx="6" fill="none"\n        stroke="rgba(244,251,247,.38)" stroke-width="2.5"/>\n  <text x="248" y="530" fill="#cfe6d8" font-size="27" font-weight="700">自己挑最好的</text>\n  <rect x="520" y="504" width="32" height="32" rx="6" fill="#c6f65a"/>\n  <text x="568" y="530" fill="#cfe6d8" font-size="27" font-weight="700">年终总决赛（额外加）</text>\n</svg>',
        # 2026-09-19 认领：走**字卡**而不是默认的视频剪辑那条路。
        # 属于 2026-08-09 定死的第一种例外——**天然图表题材**。
        # 这一条的主语是两套积分公式（ATP 19 项 / WTA 18 项的构成、7 选 6、
        # 3 选 1、落选的转进自选池），**是结构不是动作**：没有任何一段比赛画面
        # 拍得出「这 6 个位置钉死、那 7 个要抢」，而两张示意图一眼就说清了。
        # 和 `mandatory-1000` / `pr-allowance` 同族（规则原文 ＋ 数据对比）。
        "cards_why": "天然图表题材：讲的是两套积分公式的构成（19 项 / 18 项、"
        "7 选 6、3 选 1、落选转进自选池），是结构不是动作，比赛画面拍不出来；"
        "两张示意图承担主要信息，照片只负责让人看见当事人。",
    },
    "finals-venues": {
        # ⚠️ 台头挂在每一屏上，所以它得自己说得清。不写「它从来就没有自己的家」
        # ——裸的「它」在台头里没有指代对象。摆事实那一句才站得住
        # （和 `一发有钟，二发没有`、`28 度也能叫极端高温` 同一个形状）。
        "topic": "总决赛去过 15 座城市",
        # ⚠️⚠️ 大标题第二行问的是**为什么**，不是「又换了一次」。账号所有者
        # 2026-09-16：「要讲出为什么会变来变去」——封面这一问就是那句话，
        # 片子里 ②③④ 三屏分三层回答它。
        # 两行各 10/11 字，都在一行 16 字的上限里。
        "question": "总决赛去过 15 座城市\n为什么没有一座留得住？",
        # 口播自带语境（只听声音的人看不见台头），所以比画面上那一问长一截。
        "narration": "总决赛去过十五座城市，为什么没有一座留得住？"
                     "根子不在网球——它从来就没有过自己的场地，"
                     "举办权每隔几年，就要重新招一次标。",
        # ⚠️ 封面是 `background-size:cover` **一律铺满、居中裁**
        # （`letterbox = wide and not cover`），所以挑的是这张近景：
        # 4000×2449 裁成 3:4（x=1082..2918）奖杯从底座到顶饰整支在框内。
        # 那张印着 RIYADH 的全景**不能当封面**——居中裁只剩中间 50%，
        # 地上那个城市名会被切成「IYAD」；它改在第 ④ 屏当证据，
        # 正片的宽图走信箱式，一个字都不裁。
        "image": "assets/explainer/finals-venues/rybakina-trophy-riyadh-2025.jpg",
        "credit": "WTA 官方图 · 2025 年 11 月 8 日利雅得，"
                  "莱巴金娜亲吻比利·简·金杯冠军奖杯",
        # ⚠️ 标签必须专属，`test_文案的开场和标签属于它自己的选题` 会当场红。
        "tags": ["网球", "网球时差", "年终总决赛", "深圳", "网球冷知识"],
    },
    "wuhan-alternate": {
        "topic": "43 人直接入围，郑钦文不在其中",
        # ⚠️ 两行的断点**自己钉死**，不交给浏览器：中文没有词边界，浏览器可以在
        # 任意两个汉字之间断，`_COVER_TWO_LINES` 那条注释记的就是被劈开的样子。
        # 按最长那行算 96px，高于 84px 的门槛（14 字一行只有 82px，差 2px 就断词）。
        "question": "武网正赛入围名单已出\n郑钦文替补第 7 进得去吗？",
        # ⚠️ 第一句 24 字，落在 26 字的 5 秒决定窗口内。量过再写的。
        "narration": (
            "武网正赛入围名单已出，郑钦文替补第七，还进得去吗？"
            "今天公布的首批名单里，四十三个直接入围的名额没有她。"
            "而去年武网，因为退赛把位置让给别人的那个人，正是她自己。"
        ),
        "image": "assets/explainer/wuhan-alternate/zheng_uso2026_day9_hands.jpg",
        "credit": "WTA 官方图（photoresources.wtatennis.com）· 2026 年 9 月 7 日美网第九比赛日，郑钦文胜斯瓦泰克后",
        "tags": ("网球", "网球时差", "郑钦文", "武网", "网球冷知识"),
    },
    "big-three": {
        "topic": "三巨头一起跌出了前十",
        # ⚠️ 封面这一问指向**上一次是哪一年**（2002 年 10 月），末屏那一问指向
        # **新一代能待多久**——两件事。回声那道判据按字集重合度算。
        # 封面每一屏都带着台头「三巨头一起跌出了前十」，所以大标题不必再说一遍
        # 主语——和台头连读是「三巨头一起跌出了前十／上一次这样，是哪一年？」。
        # ⚠️ 上一版写的是「前十多久没有他们仨了？」：一句里叠了两层铺垫
        # （前十／多久），又插了个代词「他们仨」，念出来不顺。
        # 2026-09-15 账号所有者定的两行：**选题也要进大标题**。原来它只在左上角
        # 那行小台头里，而台头在信息流的缩略图里读不出来（#726 量过 8.2px），
        # 于是刷到这一屏的人看得见钩子、看不见这条片子在讲谁。
        # 两行各 10/11 字，都在一行 16 字的上限里。
        "question": "三巨头一起跌出了前十\n上一次这样，是哪一年？",
        # 口播要自带语境（只听声音的人没有台头可看），所以比画面上那一问长一截。
        "narration": "三巨头一起跌出前十，上一次是哪一年？"
        "答案是二〇〇二年十月——那个月，费德勒才刚刚第一次挤进去。",
        # 账号所有者点名用三巨头合体的拼图当封面。1080×1440 正好铺满 3:4，
        # 放大 1.00 倍，不用写 _low_res_why。
        "image": "assets/trivia/trivia-big-three.jpg",
        "credit": "Getty Images／Imagn via Sports Illustrated · "
        "费德勒 2017 温网第八冠、纳达尔 2022 法网第十四冠、德约科维奇 2012 澳网决赛后",
        # ⚠️ 标签必须专属：默认那五个和别的冷知识片一字不差，
        # `test_文案的开场和标签属于它自己的选题` 会当场红。
        "tags": ("网球", "网球时差", "德约科维奇", "三巨头", "网球冷知识"),
    },
    "promotional-fees": {
        # ⚠️ 这一行**每一屏的台头上都挂着**，所以它得自己说得清。原来写的是
        # 「请得动球星的那条规则」——一个抽象标签，不看完不知道在说什么。
        # 仓库里同类的台头都是直接把那个反常的事实摆出来（`一发有钟，二发没有`、
        # `28 度也能叫极端高温`、`规则书里真有「盘外招」这个词`），照这个写。
        "topic": "只有两档赛事可以花钱请人",
        # ⚠️⚠️ **封面放他俩的脸，那这一问就不能带指控**——这两件事是一对，
        # 改一个必须动另一个。账号所有者 2026-09-16 要「封面图用两个人拼接在
        # 一起」，原来那一问「花钱请球星来，**犯规**吗？」就不能再用了：
        # 「犯规」是负面判断，两张脸压在它下面，合成语义是「这两个人收了钱」，
        # 而**没有任何一手证据支持那句话**（见 `_SCRIPTS` 那条注释）。
        #
        # 现在这一问是账号所有者自己给的方向，而它**恰好落在分界的另一边**：
        # CLAUDE.md 那条的判据是「这句话指向事情本身，还是指向画面上这个人」
        # ——「**请得来**吗」问的是这钱管不管用（答案：管，但只有两档赛事能用），
        # 不含任何负面判断，也没说这两个人收过。脸承载得起。
        # ⚠️ 9 个字排一行 129px，过 `_COVER_MIN_ONE_LINE_PX = 84`。
        "question": "花钱请得来球星吗？",
        "narration": "花钱请得来球星吗？请得来。"
                     "但整本规则书里，只有两档赛事可以这么做——"
                     "大满贯和大师赛，一分都不许给。",
        "image": "assets/explainer/promotional-fees/split-cover.jpg",
        # 账号所有者 2026-09-16：「钩子文案移到中间吧，这样不遮挡人物」。
        # 这张封面是两张实拍上下拼的，**正中间那条接缝是整张图里唯一没有人的
        # 一条带**——所以居中在这一条上恰恰是「不挡人」，和当初把文案从居中
        # 挪到贴底的那次不矛盾（那次针对的是单人封面，正中间就是脸）。
        # 完整的两次翻面记在 `ExplainerSegment.copy_at` 的注释里。
        "copy_at": "middle",
        "credit": "ATP 官方图 · 2025 年北京与东京，辛纳与阿尔卡拉斯各自捧杯",
        "tags": ["网球", "网球时差", "网球规则", "ATP500", "网球冷知识"],
    },
    "second-serve-clock": {
        "topic": "一发有钟，二发没有",
        # ⚠️ 这一问原来写的是「12040 下球，算违规吗？」，账号所有者一句
        # 「绝大部分人不知道 12040 是啥啊」退回来——一个裸的大数没有语境，
        # 读者第一眼不知道它在说什么，而封面唯一的职责就是让人一眼知道内容。
        # 换成的这个数是**人人秒懂而且不需要任何限定**的：ESPN 决赛稿正文
        # 「Zverev bounces the ball many times -- sometimes as many as 20」，
        # 谢尔顿原话也是「20 to 25 times」「never does less than 10 bounces」。
        # ⚠️ 中文数字那版「二发前拍二十下球」排一行只有 82px，**差 84 这道线
        # 两个像素**，渲出来断成「二发前拍二十下 / 球，算违规吗？」——把
        # 「二十下球」劈开了。换成半角「20」是 88px，一行排得下，而且它和
        # 图上「25 秒 · 有钟」那一格正好形成对照。配音仍念中文（见 narration）。
        "question": "二发前拍20下球，算违规吗？",
        "narration": "二发前拍二十下球，算违规吗？不算。"
                     "因为发球的钟只管一发——"
                     "二发那一段，规则里一个数都没有。",
        "image": "assets/explainer/second-serve-clock/zverev-serve.jpg",
        "credit": "usopen.org 官方图 · Simon Bruty/USTA · "
                  "2026 美网男单决赛，兹维列夫发球",
        "tags": ["网球", "网球时差", "网球规则", "美网", "网球冷知识"],
    },
    "wawrinka-wildcard": {
        "topic": "美网外卡的这出戏",
        # ⚠️ 13 个字符排一行 88.8px，过 `_COVER_MIN_ONE_LINE_PX = 84`。
        # 账号所有者 2026-08-26 两次点这条标题：先是「看不出最后又获得」，
        # 改成「八张外卡，瓦林卡怎么进的？」之后又说「标题不行」「应该讲出
        # 外卡风波的波折」。前一版只问结果，看不出中间那八天。
        # 现在「说完再见」是波折本身，「才来」是反转，一句话装下两拍。
        # 用「没有」不用「绕开」：后者暗示故意，而没有任何证据说美网是故意的
        # ——调侃的是这个流程有多荒诞，不是指控谁（CLAUDE.md 那条封面语义）。
        "question": "瓦林卡说完再见，外卡才来？",
        # ⚠️ 首句 18 字 ≈ 3.4 秒，落在 5 秒的决定窗口里。原来那句先报日期
        # 再报结论（29 字），把最硬的那个事实压到了第二句后面。
        "narration": "美网发了八张外卡，一张都没给瓦林卡。"
                     "而二〇一六年在这块场地上夺冠的，正是他。"
                     "更要命的是，八张里有两张根本不是美网自己能给的。"
                     "他没报资格赛，那条路本来就断了。"
                     "八天之后，名单上空出一格，他才补了进来。"
                     "瓦林卡说完再见，外卡才来？",
        # ⚠️ 封面故意不用 2016 那张捧杯——那张讲的是「赢」，而封面问的是
        # 「他被留在名单外」。CLAUDE.md「先问情绪对不对题，在都对题的几张里
        # 再挑近景那张」：这张 2026 法网谢场是今年的、是告别的、也是近景。
        # 原图 7471×4981，横向裁成 3:4 得 3735×4981，一个像素都不用放大。
        "image": "assets/explainer/wawrinka-wildcard/roland_garros_2026.jpg",
        "credit": "AP Photo/Thibault Camus · 2026 年 5 月 25 日巴黎，"
                  "法网男单首轮打完，瓦林卡手按胸口向全场致意",
        "tags": ("网球", "网球时差", "瓦林卡", "美网", "外卡"),
    },

    "gauff-right-coco": {
        "topic": "高芙的「right Coco」",
        "question": "评论区为何想到克耶高斯？",
        "narration": "评论区为何想到克耶高斯？先听高芙说完这句话，"
                     "再把双关、时间线和本人表态分开。",
        # 这张是本场 WTA 官方视频页的 6023×4015 原图；封面只问“评论区为何
        # 联想”，不把克耶高斯的脸放进来，避免把待核查的联系做成视觉事实。
        "image": "assets/reel/gauff-kostyuk-cincinnati-2026-qf.jpg",
        "credit": "WTA 官方视频页 / Getty Images · 2026 辛辛那提女单 1/4 决赛，高芙",
        # 直接复用已经纠正镜像、色彩和对比度并烧好双语字幕的“赛后开麦”成片。
        # 82–101 秒完整保留：看台口号 → “right Coco” → 她笑着说下一个问题。
        "intro_url": (
            "https://github.com/robertyang87/tennislive/releases/download/"
            "interview-gauff-kostyuk-cincinnati-2026-qf/"
            "gauff-kostyuk-cincinnati-2026-qf.mp4"
        ),
        "intro_start": 82.0,
        "intro_end": 101.0,
        "intro_cx": 0.5,
        # intro 本身就是 1080×1440，显式走 3:4 才不会二次裁窄。
        "canvas": "3:4",
        "tags": ("网球", "网球时差", "高芙", "rightCoco", "网球有故事"),
    },
    "kostyuk-champion-test": {
        "topic": "科斯秋克：冠军试金石",
        "question": "击败科斯秋克的人，都夺冠？",
        "narration": (
            "击败科斯秋克的人，都夺冠？高芙刚刚在辛辛那提捧杯，"
            "也让 WTA 今年一条离谱规律第四次应验："
            "科斯秋克最近四次输球，赢她的人最后全成了冠军。"
        ),
        "image": "assets/reel/kostyuk-cincinnati-2026-r16.jpg",
        "credit": "WTA 官方赛后稿 / Getty Images · 2026 辛辛那提，科斯秋克",
        "tags": ("网球", "网球时差", "科斯秋克", "高芙", "WTA"),
    },
    "equal-pay": {
        # 台头先亮硬事实，不描述格式（`nadal-academy` 那条踩过：
        # 「七个人，七条来时路」是在讲片子长什么样，读者一个字信息都没拿到）。
        # 「两倍」是不用换算就能感觉到的量，百分比留给图。
        "topic": "同一站比赛，男的拿两倍",
        # ⚠️ 封面这一问不许和末屏那一问重合（末屏问的是「冠军还是第一轮」）。
        # 这一问指向**差距的形状**，末屏那一问指向**同酬的定义**，两件事。
        "question": "差得最多的，是冠军吗？",
        "narration": "差得最多的，是冠军吗？二零二五年的辛辛那提，"
                     "男子和女子在同一块场地打。第一轮就输的人，"
                     "男选手拿两万三千七百六十美元，女选手拿一万一千二百七十。",
        "diagram": _PAY_COVER_DIAGRAM,
        "credit": "示意图 · 网球时差绘制",
    },
    "shang-rublev": {
        "column": "开球之前",
        "topic": "商竣程 VS 卢布列夫：蒙特利尔第二轮前瞻",
        "question": "赢了半年来第一场，然后呢？",
        "narration": "赢了半年来第一场，然后呢？八月二日，商竣程六比三、六比三"
                     "赢下蒙特利尔首轮，那是他一百九十五天来的第一场胜利。"
                     "而第二轮在等他的，是世界第十六。",
        "fixture": {
            "date": "8.5",
            # ⚠️ **带星号，不是裸时刻。** ESPN 和 flashscore 都给 02:00，两源一致，
            # 可那不是这一场的时刻：同一格里塞着九场（多伦多蒙特利尔一起，
            # 都是美东 14:00 开场），官方 Order of Play 四个路径全 404、站点
            # 导航里根本没有这一项。按「一个时刻有三种口径，别压成一种」，
            # 这是 order-estimate 那一档，印一个裸的 02:00 等于告诉熬夜的人
            # 到点开电视。星号本身就是标记，和海报上那一行同一个写法。
            "time": "02:00*",
            "level": "ATP1000",
            "site": "蒙特利尔",
            "round": "第二轮",
            "players": ("商竣程", "卢布列夫"),
        },
        # 封面是 tools/versus_poster.py 渲的 VS 海报，不是从某一屏借的照片，
        # 所以出处自己写一行。素材授权见 assets/explainer/shang-rublev/credits.json。
        "image": "assets/explainer/shang-rublev/cover.jpg",
        "credit": "网球时差绘制 · ATP 官方棚拍抠图 + 2026 年 8 月 2 日蒙特利尔 IGA 球场（加拿大通讯社）",
    },
    "wang-sabalenka": {
        "column": "开球之前",
        "topic": "王欣瑜 VS 萨巴伦卡：辛辛那提第三轮",
        # ⚠️ 这一问指向**过程**（那一盘怎么拿下的），不是身份。「世界第一 VS
        # 世界第三十六」两个排名，海报下面那行 fixture 已经印着了，钩子再写
        # 一遍就是白占那几个字（CLAUDE.md「钩子要有剧情的跌宕」那条）。
        # ⚠️ 12 个字位，不是 14。原来写「那一盘六比一，**还能再来一次**吗？」，
        # `test_封面那一问要能排进一行` 量出来只有 77px（门槛 84px）——字号是按
        # 字数算的，多两个字就掉到会在词中间断行的那一档。砍掉「一次」不丢信息。
        "question": "那一盘六比一，能再来吗？",
        "narration": "那一盘六比一，能再来吗？二〇二二年一月的墨尔本，"
                     "王欣瑜在罗德·拉沃尔球场从萨巴伦卡手里拿走了第一盘。"
                     "四年多过去，两个人第二次碰面。",
        "fixture": {
            "date": "8.18",
            # ⚠️ **带星号，和 `shang-rublev` 同一个理由。** flashscore 的
            # `AD` 和 tennisexplorer 都给 UTC 14:00（＝北京 22:00），两源一致；
            # 但同一格里塞着辛辛那提当天 8 场女单，全部标着同一个时刻——
            # 那是**这一节的开场时间**，不是这一场的开球时刻。赛事官网的
            # Order of Play 在本环境恒 403（CLAUDE.md 记过），拿不到确切时刻。
            # 按「一个时刻有三种口径，别压成一种」，这是 order-estimate 那一档。
            "time": "22:00*",
            "level": "WTA1000",
            "site": "辛辛那提",
            "round": "第三轮",
            "players": ("王欣瑜", "萨巴伦卡"),
        },
        # 封面就是第 ③ 屏那张 WTA 官方实拍（4000×2725，铺 1080×1440 是 0.53 倍
        # **缩小**，不放大）——`_opening_segment` 会按图路径自动借用那一屏的署名。
        # ⚠️ 不抽帧：CLAUDE.md 2026-08-17「高清大图是前置条件」。
        # ⚠️ 封面放王欣瑜不放萨巴伦卡：中国球员是这条线的第 ① 档，
        # 「放刷到这条的人是冲谁来的那个」。
        "image": "assets/reel/wang-cincinnati-2026-r2.jpg",
    },
    "eala-anisimova": {
        "column": "开球之前",
        "topic": "伊埃拉 VS 阿尼西莫娃：辛辛那提第三轮",
        # 这一问指向两条**轨迹的方向**，而片子四屏正是在铺这两条轨迹；
        # 末屏那一问收在阿尼西莫娃那条线的具体一点上（二月之后没进过四强），
        # 两问不重合。
        "question": "谁的这一年，是往上走的？",
        "narration": "谁的这一年，是往上走的？一个六月在柏林赢下莱巴金娜，"
                     "八月拿到生涯第一个冠军；另一个曾经排到世界第三，"
                     "今年最好的成绩停在二月的一个四强。八月十八号，她们第一次碰面。",
        "fixture": {
            "date": "8.18",
            # ⚠️ 同上，带星号。flashscore 给 UTC 00:30（＝北京 8/18 08:30，
            # 当地 8/17 晚 20:30 的夜场），tennisexplorer 的阿尼西莫娃页给
            # 02:30 GMT+2 ＝ 同一个 UTC 时刻，两源一致；但官方 Order of Play
            # 取不到，仍是 order-estimate 那一档。
            "time": "08:30*",
            "level": "WTA1000",
            "site": "辛辛那提",
            "round": "第三轮",
            "players": ("伊埃拉", "阿尼西莫娃"),
        },
        # 封面用这张竖构图（2000×3000，铺 1080×1440 是 0.54 倍缩小）。
        # ⚠️ 封面放伊埃拉：她是账号所有者点过名的热点球员，刷到这条的人多半是
        # 冲她来的。
        # ⚠️ **署名必须自己写一行**：`_opening_segment` 只有在封面图和某个 beat
        # 的图**是同一个路径**时才自动借用它的 credit。第一版这张同时是第 ④ 屏
        # 那一屏（于是借得到），后来第 ④ 屏换成了 `…_stretch.jpg`（两屏一模一样
        # 太重复），封面就借不到了——`test_每个成稿选题都要有可查证的图片出处`
        # 当场红。和 `svitolina-handshake` 那条注释记的是同一件事。
        "image": "assets/explainer/eala-anisimova/eala_cincinnati_2026_serve.jpg",
        "credit": "Albert Cesare / The Enquirer · 2026 年 8 月 15 日辛辛那提女单第二轮，"
                  "伊埃拉发球",
    },
    "fonseca-oconnell": {
        "column": "开球之前",
        "topic": "丰塞卡 VS 奥康奈尔：辛辛那提第三轮",
        # ⚠️ 这一问指向**两条路**（一个打了四场，一个打了一场），不是身份。
        # 世界第 27 对世界第 129 那两个排名，海报下面那行 fixture 已经印着了。
        # ⚠️ **第一版写的是「四场打上来，挡得住他吗？」，渲出来看才发现代词指错了人**：
        # 封面上只有一张脸（丰塞卡），而「四场打上来」说的是奥康奈尔——快读会把
        # 两半都挂到照片上那个人身上，而他这一站只打了一场。改成「…的人」，
        # 主语落在那个没露脸的人身上，宾语由底下那行 `丰塞卡 VS 奥康奈尔` 接住，
        # 整句一个代词都没有。这是昨天在 `wang-sabalenka` / `eala-anisimova` 上
        # 连着抓到两次的同一个坑（标题里的「她」指向上一屏那个人）。
        # 13 个字，算出来 89px，在 `_COVER_MIN_ONE_LINE_PX = 84` 之上，排得进一行；
        # 带名字的那几版（「挡得住丰塞卡吗？」）都是 82px，会断成两行。
        "question": "四场打上来的人，挡得住吗？",
        "narration": "四场打上来的人，挡得住吗？三十二岁的奥康奈尔从资格赛打起，"
                     "六小时四十三分钟才走到第三轮；等着他的是十九岁的丰塞卡，"
                     "三个月前在法网把德约科维奇留在场上四小时五十七分。"
                     "八月十八号，两个人第一次交手。",
        "fixture": {
            "date": "8.18",
            # ⚠️ **带星号，和 `wang-sabalenka` / `shang-rublev` 同一个理由。**
            # flashscore 的 `AD` 给 1787061600 ＝ UTC 14:00 ＝ 北京 22:00；
            # tennisexplorer 的对阵页显示 `18.08. 16:00`，而它的站内时钟当时是
            # `17.08. 13:33` 而真实 UTC 是 11:33——也就是它那个「GMT+1」的标注
            # 实际是 +2，换算回去同样是 UTC 14:00，两源一致。
            # 但赛事官网的 Order of Play 在本环境恒 403（CLAUDE.md 记过），
            # 拿不到「这一场」的确切开球时刻，按「一个时刻有三种口径，别压成一种」，
            # 这是 order-estimate 那一档。
            "time": "22:00*",
            "level": "ATP1000",
            "site": "辛辛那提",
            "round": "第三轮",
            "players": ("丰塞卡", "奥康奈尔"),
        },
        # 封面就是第 ② 屏那张赛事官方实拍——`_opening_segment` 会按图路径自动
        # 借用那一屏的署名，所以这儿不用再写一行 credit。
        # ⚠️ **不抽帧**：CLAUDE.md 2026-08-17「高清大图是前置条件」。
        # ⚠️ 封面放丰塞卡不放奥康奈尔：账号所有者 2026-08-17 点过名
        # 「丰塞卡的热度很高呀，他是 05 年之后热度很高的球员」——
        # 「放刷到这条的人是冲谁来的那个」。
        # ⚠️ 这张 2000×1334，铺 1080×1440 是 0.93 倍，**要放大 8%**，所以它
        # 认领在 `tests/test_cover_resolution.py` 的 `_UNDERSIZED` 里。
        # 不是懒得找更大的：这一站他的三张比赛照全是 2000 像素、`-scaled` 变体
        # 三个各探一次全 404，媒体库里够高的那 87 张逐条读过 alt 没有一张是他。
        # 完整取舍写在 credits.json 的 `_cover_is_underscale_why`。
        "image": "assets/explainer/fonseca-oconnell/fonseca_cincinnati_2026_fist.jpg",
    },
    "nadal-academy": {
        # ⚠️ 原来写「纳达尔学院：七个人，七条来时路」——账号所有者 2026-08-04
        # 一句「这里文案太普通了」。毛病是它在**描述格式**（几个人、几条路），
        # 不是在讲事实，读者一个字的信息都拿不到。换成片子的落点本身：
        # 「差八岁」是 21−13 算出来的——但账号所有者又退回来一次：「这个文案也不太好，
        # 需要体现出纳达尔学院的厉害之处」。对的，**台头是门面，该先把厉害亮出来**，
        # 我那句一上来就在挑刺。现在亮的是这条线上最硬的成绩：同时七个人在世界前一百。
        # ⚠️ 想过写「一个小镇，七个世界前一百」（马纳科尔才四万人，反差最大），
        # **不能用**——会被读成「七个人都是这个小镇出的」，而他们来自马尼拉、香港、
        # 奥斯陆。第一是精准，第二才是引爆。
        # 顺带：门面亮成绩、片子再把这五个字拆开，两者不冲突——正是「最硬的那个
        # 事实放第 ① 屏」，先给人看的理由，再给人想的东西。
        "topic": "纳达尔学院：同时七个世界前一百",
        # ⚠️ 卡的是**排一行的像素宽**（≥84px），不是字数。见 test_封面那一问要能排进一行。
        "question": "六个人的纪录，八周就破了？",
        "narration": "六个人的纪录，八周就破了？而破它的那个人，来自中国香港。",
        "gloss": "Rafa Nadal Academy = 拉法·纳达尔学院",
        # ⚠️ 封面不用抽帧，也不用学院的场地照——这条片子讲的是**人怎么来的**，
        # 场地照讲不了这件事。首选伊埃拉华盛顿捧杯（8/3 那天，且捧杯优先于击球中），
        # 尺寸要够裁 1080×1440 而不放大。见 assets/explainer/nadal-academy/credits.json。
        "image": "assets/explainer/nadal-academy/eala_washington_2026_final.jpg",
        "credit": "Getty Images / WTA 官方图库 · 2026 年 8 月 3 日华盛顿女单决赛，伊埃拉夺冠后庆祝",
    },
    "special-exempt": {
        "topic": "特殊豁免：整站只留一个位置",
        # ⚠️ 卡的是**排一行的像素宽**（≥84px），不是字数：
        # 「上一站还没打完，下一站怎么办？」只有 77px，会在词中间断成两行。
        # 这一句 89px。见 test_封面那一问要能排进一行。
        "question": "雨没停，下一站还赶得上吗？",
        "narration": "雨没停，下一站还赶得上吗？规则给这件事留了一个位置，整站只有一个。",
        "gloss": "Special Exempt = 特殊豁免",
        # ⚠️ **封面不用抽帧。** 一开始挂的是第 ⑥ 屏那张 1920×1080 的集锦帧，
        # 而封面要铺满 1080×1440 的 3:4——横帧裁完只有 810×1080，**得放大 133%**，
        # `test_封面图不许被放大` 当场判红。CLAUDE.md 那条「封面用真实照片，
        # 不要从视频里抽帧……封面又是唯一决定人点不点的那一屏」说的就是这个。
        # 换成 Commons 上 4000×6000 的原图，裁 3:4 之后还剩 1.85 倍余量。
        # 年份和这条片子讲的 2025 不同，所以写在署名里（照 pr-allowance 的做法：
        # 封面那张任何一屏都不用，借不到出处，自己写一行）。
        "image": "assets/explainer/special-exempt/cazaux_usopen_2023_forehand.jpg",
        "credit": "Hameltion / Wikimedia Commons · CC BY-SA 4.0 · 2023 年美网，卡佐正手伸展",
    },
    "pr-allowance": {
        "topic": "保护排名：9 站或 9 个月，先到先算",
        "question": "保护排名，能用几次？",
        "narration": "保护排名，能用几次？答案不是一个数，是两个上限同时在倒计时。",
        "gloss": "Entry Protection = 保护排名",
        # 封面这张没有任何一屏在用，借不到出处，自己写一行。
        # 选双脚离地那一帧：这条片子讲的是「额度」，而额度买来的正是**站上场**
        # 这件事本身。照片是 2023 年美网，年份写在卡上——他现在的处境是 2026 年的，
        # 但 Commons 上他 2025 年之后的比赛照一张都没有（探过，见 credits）。
        "image": "assets/explainer/pr-allowance/stephens_usopen_2017_lift.jpg",
        "credit": "WTA 官方图库 · 2017 年 9 月 9 日美网女单决赛，斯蒂芬斯举起奖杯",
    },
    "svitolina-handshake": {
        "topic": "她握谁的手，不握谁的手",
        # ⚠️ 卡的是**排一行的像素宽**（≥84px），不是字数：原来那句「都是俄罗斯
        # 出身，为什么握手的只有一个？」只有 60px。见 test_封面那一问要能排进一行。
        "question": "握谁的手，不握谁的手？",
        "narration": "握谁的手，不握谁的手？八月七号，多伦多，"
                     "斯维托丽娜赢下波塔波娃之后转身离场，没有握手。",
        # ⚠️ 不能用第 ① 屏那张多伦多记分牌照——1920×1080 的抽帧铺 1080×1440
        # 只有 0.75x，会被 test_封面图不许被放大 拦下；这张（裁过）和林茨那张
        # （3 屏原图）是仅有的两张过 1.00x 门槛的。
        # 封面走单独裁切的版本，不直接用 beat④ 那张原图——background-size:cover
        # 会按几何中心走，原图的中心只落得住安德烈耶娃一个人，斯维托丽娜被
        # 挤到只剩一条边（渲出来验证过：run 31287628102 的 slide_00）。图路径
        # 和 beat④ 不同，_opening_segment 的 credit 自动借用就借不到了，
        # 必须显式写一份——见 credits.json 里 ao2026_r4_andreeva_cover.jpg。
        "image": "assets/explainer/svitolina-handshake/ao2026_r4_andreeva_cover.jpg",
        "credit": "Getty Images，经 GB News 转载 · 2026 年 1 月澳网第四轮，"
                  "安德烈耶娃转身离场，斯维托丽娜留在网前，未握手（封面裁切版）",
    },
    "challenger-climb": {
        "topic": "挑战赛：难的不是对手，是兑换率",
        "question": "赢五场，不如赢两场？",
        "narration": "赢五场，不如赢两场？低级别为什么爬不上来——先说结论："
                     "不是那一档的人更凶。",
        "gloss": "Challenger = 挑战赛",
        # 封面这张没有任何一屏在用，借不到出处，自己写一行。
        # 选张之臻是因为**他就是这条片子的题目**：曾经世界前 30，
        # 现在第 158，在一站挑战赛里是 9 号种子。照片拍于他还在巡回赛上的
        # 2023 年美网——反差本身就是内容，卡上的年份写清楚。
        "image": "assets/explainer/challenger-climb/zhang_usopen_2023.jpg",
        "credit": "Wikimedia Commons · CC BY-SA 4.0 · 2023 年美网首轮，张之臻发球",
    },
    "entry-deadline": {
        "topic": "报名截止线：名单在六周之前就锁上了",
        "question": "排名涨了，为什么用不上？",
        "narration": "排名涨了，为什么用不上？因为那张名单，在开赛整整六周之前"
                     "就已经锁上了。",
        "gloss": "Entry Deadline = 报名截止线",
        # 封面这张没有任何一屏在用，借不到出处，所以自己写一行。
        # 选它是因为**原图 1023×1365 正好 3:4**，铺满 1.0x，零垫层零虚化；
        # 而商竣程正是这条片子里「用凭证够着了那条线」的那个人。
        "image": "assets/explainer/entry-deadline/us_open_court_34.jpg",
        "credit": "美网官方 · 亚瑟·阿什球场（原图 4032×3024，居中裁为 3:4）",
    },
    "mandatory-1000": {
        "topic": "强制赛：不去的代价，是一个可以算出来的数",
        "question": "强制赛，为什么可以不去？",
        "narration": "强制赛，为什么可以不去？规则书写着自动生效、不可申诉——"
                     "可算下来，那一笔罚在世界第一身上是零。",
        "gloss": "Zero-Pointer = 罚成零分",
        # 封面这张没有任何一屏在用，借不到出处，所以自己写一行。
        # 选它是因为**原图 1121×1495 正好 3:4**，铺满 1.0x，一个像素的垫层都不用；
        # 而且它就是这条片子的起点：三周前他在这儿举起奖杯，这一周他没去蒙特利尔。
        "image": "assets/explainer/ten-champions/sinner.jpg",
        "credit": "AELTC / Joel Marklund · 2026 年 7 月 12 日，辛纳温网卫冕",
    },
    "comeback-middle": {
        "topic": "中段：谁回得来，当时看不出来",
        "question": "伤好了打不出来，是低谷还是终点？",
        "narration": "伤好了打不出来，这是低谷，还是终点？"
                     "有两个人给过完全相反的答案，而当时谁也分不出来。",
        "image": "assets/explainer/comeback-middle/djokovic_ao_2018.jpg",
        "credit": "Joshua Sadli · Wikimedia Commons · CC BY-SA 2.0 · 2018 年 1 月 15 日，墨尔本",
    },
    "protected-ranking": {
        "topic": "保护排名：它保的是报名，不是排名",
        "question": "不打球，排名为什么还在掉？",
        "narration": "不打球，排名为什么还在掉？那个叫「保护排名」的东西，"
                     "一个字都没保住排名。",
        "gloss": "PR = Protected Ranking",
        "image": "assets/explainer/zheng-eala/zheng_fistpump.jpg",
        # 封面这张没有任何一屏在用，所以借不到出处，必须自己写一行。
        # 选它是因为**原图 1184×1579 正好 3:4**，铺满 1.096x，一个像素的垫层都不用
        # ——上一条片子的封面顶部虚化占了 15.6%，这条是 0。
        "credit": "账号所有者提供 · 郑钦文回望球员席",
    },
    "lucky-loser": {
        "topic": "幸运落败者：输了才有的名额",
        "question": "资格赛输了，怎么还在正赛？",
        "narration": "资格赛输了，怎么还在正赛？他自己管这叫——输的那个人，是幸运的。",
        "gloss": "LL = Lucky Loser",
        "image": "assets/explainer/lucky-loser/rublev_umag_2017_trophy.jpg",
    },
    "bu-lucky-loser": {
        "topic": "幸运落败者：布云朝克特的第七次",
        # 13 个全角字，排一行约 89px，过 `_COVER_MIN_ONE_LINE_PX = 84`。
        # 「五天」对「五天」是这条片子的全部反差：8 月 28 日（当地）资格赛末轮出局，
        # 9 月 2 日正赛首轮赢下 12 号种子。
        "question": "五天前出局，五天后赢种子？",
        # 首句 17 字，落在 5 秒的决定窗口里。
        "narration": "五天前出局，五天后赢了十二号种子？"
                     "这不是穿越，是网球规则里一个正经的身份，幸运落败者。"
                     "上一期讲过它怎么来，这一期，主角是布云朝克特。",
        "gloss": "LL = Lucky Loser",
        # ⚠️ 1280×720，铺满 1080×1440 是 2.0 倍放大——这是美网官方图片接口的
        # 天花板，不是没找（四类源都跑过，记在 credits.json 的 `_low_res_why`），
        # 例外登记在 tests/test_cover_resolution.py 的 `_UNDERSIZED`。封面主体只能
        # 是他：那一问的主语就是他，而这张是六张里脸最大、眼睛睁着、最用力的一张。
        "image": "assets/explainer/bu-lucky-loser/bu_us_open_2026_qual_forehand.jpg",
        "credit": "Chris Krusberg/USTA · usopen.org 官方图 · 2026 美网资格赛决胜轮，布云朝克特",
    },
    "hawkeye": {
        "topic": "鹰眼的来历：源于一次误判",
        "question": "球压没压线，到底谁说了算？",
        "narration": "球压没压线，到底谁说了算？这件事，网球用了一百年才交出去。",
        "image": "assets/explainer/hawkeye/us_open_court.jpg",
    },
    "yellow-ball": {
        "topic": "网球改色史：源于彩色电视",
        "question": "网球为什么是黄色的？",
        "narration": "网球为什么是黄色的？而且它变成黄色，还不到六十年。",
        "image": "assets/explainer/yellow-ball/optic_yellow.jpg",
    },
    "longest-match": {
        "topic": "史上最长的比赛：源于第五盘没有抢七",
        "question": "一场网球，最长能打多久？",
        "narration": "一场网球最长能打多久？答案是十一小时五分钟，分三天打完。",
        "image": "assets/explainer/longest-match/scoreboard.jpg",
    },
    "wimbledon-whites": {
        "topic": "温网的白衣规矩：成文于 1963 年",
        "question": "温网为什么只准穿白？",
        "narration": "温网为什么只准穿白？这条规矩，一直管到内衣。",
        "image": "assets/explainer/wimbledon-whites/headtotoe.jpg",
    },
    "rufus": {
        "topic": "温网的赶鸟员：源于中央球场的鸽子",
        "question": "温网为什么雇了一只鹰？",
        "narration": "温网有一名员工是一只鹰。它为什么在那儿上班？",
        "image": "assets/explainer/rufus/patrol.jpg",
    },
    "queue": {
        "topic": "温网的排队文化：源于当天发售的门票",
        "question": "温网的票为什么要排一晚？",
        "narration": "温网的票，为什么要在草地上排一晚？",
        "image": "assets/explainer/queue/queue.jpg",
    },
    "masters-format": {
        "topic": "大师赛的退赛潮：源于赛期从一周变十二天",
        "question": "大师赛为什么变成两周？",
        "narration": "大师赛为什么变成了两周？而顶尖球员，正在一个接一个退赛。",
        "image": "assets/explainer/masters-format/sinner.jpg",
    },
    "roof": {
        "topic": "温网屋顶的争议：源于「光线不足」没有时间",
        "question": "温网的屋顶，谁说了算？",
        "narration": "温网的屋顶，到底谁说了算？规则只写了两种情况可以关。",
        "image": "assets/explainer/roof/aerial.jpg",
    },
    "ten-champions": {
        "topic": "温网的十年：女单十个冠军，男单五个",
        "question": "女单十冠，男单五冠？",
        "narration": "同样十届温网，女单十冠，男单五冠。这差别是怎么来的？",
        "image": "assets/explainer/ten-champions/noskova.jpg",
    },
    "ball-pick": {
        "topic": "挑球：每个发球局都在发生的选择",
        "question": "发球前，他们在挑什么？",
        "narration": "球童递上来三四个球，球员只留两个。那两眼，到底在挑什么？",
        "image": "assets/explainer/ball-pick/djokovic_serve.jpg",
        "credit": "AELTC/Felix Diemer · wimbledon.com 官方图 · 2026 温网 1/4 决赛，德约科维奇发球",
    },
    "shot-clock": {
        "topic": "发球 25 秒：一条改了两次的规则",
        "question": "发球的 25 秒，谁在计时？",
        "narration": "发球的二十五秒，到底是谁在计时？这条规矩你大概知道，但那块钟今年换了主人。",
        "image": "assets/explainer/shot-clock/umpire.jpg",
    },
    "zheng-eala": {
        "column": "开球之前",
        "topic": "郑钦文 VS 伊埃拉：华盛顿站首轮前瞻",
        # 「她」has no safe antecedent on this cover: both players are women and
        # the picture shows one of them, so a viewer can read it either way.
        # Every line here names whoever it means.
        "question": "三年前钦文赢了那个人，这次呢？",
        "narration": "三年前的亚运会半决赛，郑钦文赢了对面那个人，然后一路拿走金牌。"
        "三年后再见，对手升到了生涯新高世界第二十八，郑钦文自己要靠一张外卡才能进正赛。"
        "三年前钦文赢了那个人，这次呢？",
        # The cover frame comes from the account owner, who states it is
        # recent. Its background is an out-of-focus sponsor board, so unlike
        # the other candidates it commits to no surface and cannot contradict
        # a hard-court preview. No date is burned into the slide because none
        # is documented: the file carries only container EXIF — no capture
        # time, no author — and the board behind her is too blurred to read.
        # The two older photos in the deck stay where they are because their
        # dates are the point: the Olympic beat needs the gold, and the
        # "three years ago" beat needs 2023.
        # 这三条是 2026-07-27 已经推送出去的，封面小字是后加的版式，
        # 只在下次重渲时才会出现——「改的是以后，不动已经发出去的」。
        # `time` 留空：当时没有记下官方开赛时刻，宁可不印也不猜。
        "fixture": {
            "date": "7.27",
            "level": "WTA500",
            "site": "华盛顿",
            "round": "首轮",
            "players": ("郑钦文", "伊埃拉"),
        },
        "image": "assets/explainer/zheng-eala/zheng_fistpump.jpg",
        "credit": "账号所有者提供 · 摄影师与出处未标注（unknown / unverified）· 郑钦文",
    },
    "eala-mcnally": {
        "column": "开球之前",
        "topic": "伊埃拉 VS 麦克纳莉：多伦多站第三轮前瞻",
        # ⚠️ **原来的问句「从来没交过手，轮到谁先破局？」排一行只有 82px，
        # 差 84px 那道线 2 个像素**（`test_封面那一问要能排进一行`），会在词中间
        # 断成两行。去掉「从来」两个字，96px，过。
        "question": "没交过手，轮到谁先破局？",
        # ⚠️ **时间先说，按用户要求「先预报比赛的时间」放在 narration 第一句。**
        # 但**第一句**要单独扛住 `HOOK_BUDGET`（决定窗口 5 秒、扣掉 0.6 秒片头
        # 静音，≤26 字——抖音 5 秒内走掉 62%）。原来第一句把时间、跟在谁之后、
        # 赛事、轮次、对阵全挤在一句里，33 字，`test_封面第一句要在决定窗口里
        # 说完` 当场判红。`_HOOK_TOO_LONG` 那份是**祖父名单**（立预算之前就有的
        # 片子才免检，注释写得很明白），新写的片子不能往里加，只能真的把第一句
        # 砍进预算——所以拆成两句：第一句只留「几号、谁对谁」（19 字），
        # 更细的「几点、跟在谁之后」挪到第二句，仍然排在任何背景故事之前。
        #
        # WTA 官方接口（tournaments/806/2026/matches）给这场的是
        # `NotBefore: "Followed By"`、`Unscheduled: true`——没有官方钟点，
        # 只知道排在萨卡里对高芙之后（那场官方给的是「不早于 19:00」北京时间）。
        # ⚠️ **账号所有者 2026-08-07 定的口径：这是「不早于」，不是「预计」。**
        # 第一版我把 philstar.com 当天预告的 "scheduled for 8:10 a.m. Manila
        # time"（马尼拉时间同为 UTC+8，不用换算）当成了单源估计，写成
        # `08:10*`——但这场比赛结构上就是「跟在另一场之后」，没有它自己的开赛
        # 时刻，`不早于` 才是诚实的读法（三档口径里的 `official-not-before`，
        # 不是 `official-order-estimate`）：它一定不会比这个时刻更早开始，
        # 但具体几点开都可能。
        # ⚠️ 2026-08-07 加的开场一句：「内容也需要介绍一下，不然话突兀」。
        # 片头那 16 秒实拍（伊埃拉上一轮赛后满场欢呼）全程没有旁白——现场声
        # 撑得住那一段，配音会跟呐喊声抢戏。可这么一来，整条片子第一句
        # 说出口的话直接是「北京时间八月八号」，跟观众刚看完的画面没有任何
        # 关系，听感上像是突然从另一条片子里插播了一句。补一句只交代
        # 「这是什么画面」，不重复后面「满场」那一屏要讲的票务细节
        # （5000 张票、万人中心球场、10077 人——那些留给那一屏）。13 字，
        # 单独也在 HOOK_BUDGET 之内，`_first_sentence` 抠出来的是这一句
        # 而不是后面那句「北京时间…」。
        "narration": "赢下上一轮，全场为她沸腾。"
        "北京时间八月八号，伊埃拉对阵麦克纳莉。"
        "不早于上午八点十分，跟在萨卡里对高芙之后登场。"
        "多伦多网球公开赛女子第三轮。"
        "一个刚拿下自己第一个巡回赛冠军，一个刚把排名从一千开外拉回前七十。"
        "没交过手，轮到谁先破局？",
        "fixture": {
            "date": "8.8",
            "time": "不早于08:10",
            "level": "WTA1000",
            "site": "多伦多",
            "round": "第三轮",
            "players": ("伊埃拉", "麦克纳莉"),
        },
        # 封面不用任何一个内页 beat 已经用过的照片（避免「同一条片子里封面和
        # 内页撞同一张图，等于白占一屏」）。
        # ⚠️ 原来想用场馆全景（assets/venues/canada-sobeys-centre-court.jpg）
        # 当封面，`tools/check_cover_resolution.py` 当场判红：1920×1281 铺满
        # 1080×1440 的卡只有 0.89x，已经在放大。换成伊埃拉这张站内高清图
        # （2880×1888，fill=1.31x，还留 31% 余量），场馆图挪去给「这一场」
        # 那个 beat 当背景——那儿不受这道分辨率闸管，是氛围镜头不是脸。
        "image": "assets/explainer/eala-mcnally/eala_toronto_2026.jpg",
        "credit": "Getty Images / WTA 官方图库 · 2026 年 8 月 6 日多伦多女单第二轮，"
        "伊埃拉胜帕克斯赛后庆祝",
        # 账号所有者原话：「可以用前几轮的视频做拼接」。这是本条线第一次接
        # 真实视频当冷开场——`assemble_explainer_video` 新增的 `intro` 参数，
        # 对称于早已有的 `outro`。
        # ⚠️ **第一版剪自本账号自己已发的 eala-parks.mp4，被账号所有者纠正**：
        # 「不要从我之前视频取啊，要从网上公开视频做，比如 wta 官方视频」——
        # 换成直接从 WTA 官方在 wtatennis.com/videos 发布的原始视频下载并剪，
        # 不再经过我们自己的二次剪辑。选的是专门讲这个话题的那条
        # 《Eala channels a raucous Toronto crowd to beat Parks》（WTA 官方
        # Brightcove，account 6041795521001 / mediaId 6402916743112），
        # 不是随便一条集锦——账号所有者同时要求「现场观众的呐喊声也可以作为
        # 一个因素放进来」，这条视频本身就是围绕人群反应剪的。
        # credits 见 assets/explainer/eala-mcnally/credits.json 的
        # `intro_toronto_crowd.mp4` 条目。
        "intro": "assets/explainer/eala-mcnally/intro_toronto_crowd.mp4",
        # ⚠️ 账号所有者 2026-08-07：「画面还不是 3:4 的啊」——铺满只是把
        # intro 的内容裁进 9:16 画布，画布本身没变。这是本条线第一次真的
        # 换画布：卡片本来就是 1080×1440 渲的，画布也变成 1080×1440 之后
        # 就没有黑边可留了。见 assemble_explainer_video 的 canvas_h 参数。
        "canvas": "3:4",
        # ⚠️ 账号所有者 2026-08-07：「居中啊，和后面视频一样啊」——默认的
        # 几何居中把伊埃拉推到了画面最左侧一小条（源片 1280 宽里她的身体
        # 中心在 x≈460，明显偏左）。0.42 是拿开场庆祝（t=0.4s）、观众举牌
        # （t=6s）、近景鼓掌（t=8s）、恐龙服观众（t=14s）四个取样点比出来的
        # 折中值：0.36 在近景那处会切到脸，0.5（缺省）在开场那处偏得最远，
        # 0.42 是四处里没有哪一处明显更差的那个。见 assemble_explainer_video
        # 的 intro_cx 参数。
        "intro_cx": 0.42,
    },
    "shang-nishikori": {
        "column": "开球之前",
        "topic": "商竣程 VS 锦织圭：华盛顿站首轮前瞻",
        "question": "锦织圭的最后一年，谁来接？",
        "narration": "锦织圭已经宣布，二〇二六年打完就退役。他是公开赛年代唯一一位"
        "代表亚洲国家打进大满贯男单决赛的球员。七月二十七日华盛顿首轮，"
        "站在他对面的是二十一岁的商竣程——两年前在成都赢过他的那个人。"
        "锦织圭的最后一年，谁来接？",
        "fixture": {
            "date": "7.27",
            "level": "ATP500",
            "site": "华盛顿",
            "round": "首轮",
            "players": ("商竣程", "锦织圭"),
        },
        "image": "assets/explainer/shang-nishikori/cover_shang.jpg",
        "credit": "CGTN · 2026 年 1 月香港站，商竣程",
    },
    "venus-potapova": {
        "column": "开球之前",
        "topic": "维纳斯 VS 波塔波娃：华盛顿站首轮前瞻",
        "question": "46 岁了，维纳斯为什么还在打？",
        "narration": "去年的这一站，四十五岁的维纳斯赢下一场单打，创下二〇〇四年之后的最年长纪录。"
        "一年之后她回来了，四十六岁，世界第四百六十九，手里又是一张外卡。"
        "四十六岁了，维纳斯为什么还在打？",
        # The whole deck is about her coming back to this one tournament, so
        # every Venus frame in it comes from the same shoot — 2025-07-20, the
        # week she made the record. The source calls them practice and press,
        # never match play, and no screen says otherwise.
        "fixture": {
            "date": "7.27",
            "level": "WTA500",
            "site": "华盛顿",
            "round": "首轮",
            # 表里她是「大威廉姆斯」，这条片子通篇叫她维纳斯（见测试里的
            # _ON_PURPOSE）。封面没有上下文消歧，所以写全名。
            "players": ("维纳斯·威廉姆斯", "波塔波娃"),
        },
        "image": "assets/explainer/venus-potapova/venus_serve.jpg",
        "credit": "Hameltion · CC BY-SA 4.0 · Wikimedia Commons · 2025 年 7 月华盛顿站赛前训练",
    },
    "wong-lehecka": {
        "column": "开球之前",
        # 台头不写「前瞻」：上面一行印着栏目名「开球之前」，已经说了这是赛前。
        # 加上它正好把台头顶到 21 字，超小红书那条 20 字的线。
        "topic": "黄泽林 VS 莱赫奇卡：洛斯卡沃斯站 16 强",
        # 「他」在这条片子里没有安全的指代——两个人都是男球员，封面上站着其中
        # 一个。所以封面这一问点名，正文里的第三人称一律靠上一句消歧。
        "question": "黄泽林要怎样挑战世界第 12？",
        # 第一句在句号处收住（25 字 ≈ 4.7 秒），把对阵挪到第二句：前 5 秒
        # 决定 62% 的人走不走，一句话铺完时间地点对阵就是 57 字、9 秒多。
        # 已发的两条「开球之前」都栽在这儿（见 _HOOK_TOO_LONG），这条不进名单。
        "narration": "北京时间七月三十日上午九点，洛斯卡沃斯的中心球场。"
        "第一场，一号种子、世界第十二的莱赫奇卡，对世界第一百零八的黄泽林，"
        "两个人此前从没交过手。黄泽林要怎样挑战世界第十二？",
        # 封面复用「珠海」那一屏的图，所以出处由那一屏的 credit 带过来。
        # 选它当封面的理由：它是他最近一场可及的击球帧（2025 年 11 月），
        # 球在拍面上，胸口的紫荆花徽章让画面自己说清这是谁。
        "image": "assets/explainer/wong-lehecka/wong_national_games.jpg",
        "credit": "Eugene Lee · SCMP · 2025 年 11 月全运会男单半决赛，黄泽林对吴易昺",
        # 时刻取自赛会官方 Order of Play（07/29 02:24 发布）：Estadio Alejandro
        # Burillo「Starts At 18:00」第一场，当地 UTC-7，换算成北京时间 7/30 09:00。
        # 是 Starts At 不是 Not Before，所以这个点就是开赛时刻，不是下界。
        "fixture": {
            "date": "7.30",
            "time": "09:00",
            "level": "ATP250",
            "site": "洛斯卡沃斯",
            "round": "16 强",
            "players": ("黄泽林", "莱赫奇卡"),
        },
    },
    "thiem-football": {
        "topic": "蒂姆退役之后：从大满贯到第八级联赛",
        # 封面用他踢球那张，一眼就说清这条片子讲什么。**卡上不写日期**：
        # 来源（GEPA 经 laola1）只给了 `Foto: © gepa`，没有图注、没有拍摄
        # 时间地点，写年份就是靠看图推断。画面本身立得住的只有「他在踢球」，
        # 那就只说这一句。
        "question": "美网冠军退役两年后，在哪儿比赛？",
        # 第一句必须在 5 秒内说完（上限 27 字）——0-2 落后翻盘那段挪去第二句。
        "narration": "二〇二〇年美网，他拿了生涯唯一一座大满贯。"
        "决赛先丢两盘，然后连扳三盘，第五盘抢七八比六，那年他世界第三。"
        "四年之后，手腕伤让他在三十一岁退役。"
        "美网冠军退役两年后，在哪儿比赛？",
        # 封面本来想用他踢球那张（一眼说清这条片子讲什么），换成捧杯是被
        # `test_封面图不许被放大` 逼回来的：那张 GEPA 图高只有 964px，
        # 而卡片是 1080x1440，`fill = min(w/1080, h/1440)` 怎么裁都是 0.67
        # ——封面一上来就放大 1.5 倍，和「别拿视频抽帧当封面」是同一个毛病。
        # 加进 _UNDERSIZED 能让测试过，但那是把判据改成迁就素材。
        # 踢球那张挪到第 ① 屏，正好落在讲「他现在在哪儿踢」的那一屏上；
        # 封面用捧杯 + 「退役两年后在哪儿比赛」，悬念反而更足。
        "image": "assets/explainer/thiem-football/trophy_2020.jpg",
        "credit": "AP/Getty 经 CNN 转载 · 2020 年 9 月 13 日纽约，蒂姆举起美网男单奖杯",
    },
    "wildcard": {
        "topic": "外卡：一张不设上限的入场券",
        # 封面的画面就是澳网签表，所以这里说 WC 是对的；温网写 (W)，
        # 这个差别放在第 ① 屏的旁白里讲，别在封面上笼统一句「签表上都写 WC」。
        "question": "签表里名字旁的 WC，是谁给的？",
        "narration": "签表里，有的名字后面跟着两个字母：WC。它是谁给的，凭什么给？",
        "image": "assets/explainer/wildcard/ao_draw_wc.jpg",
    },
    "cramp-timeout": {
        "topic": "抽筋换不来暂停：勒纳·钱的三个赛点",
        "question": "抽筋，为什么叫不来暂停？",
        "narration": "抽筋，为什么叫不来暂停？"
        "三个赛点，勒纳·钱替这条规则做了一次现场示范。",
        "gloss": "MTO = Medical Time-Out",
        # 这场球真实、精准的实拍（Getty）只有 612×408 的免费预览，铺满
        # 1080×1440 的封面要放大 2.65 倍以上，撞上 `test_封面图不许被放大`
        # 的 1.00x 底线——理由和取舍写在 assets/explainer/cramp-timeout/
        # credits.json 的 `_cover_why` 里。封面改用示意图，正好是它自己
        # 提的那个问题的答案（beat②「医疗暂停认哪几种情况」）；三张实拍
        # 全部放进正文屏，那儿没有铺满整卡的分辨率门槛。
        "diagram": _CRAMP_RULE_DIAGRAM,
        "credit": "示意图 · 网球时差绘制",
    },
    "qualifier-ceiling": {
        "topic": "资格赛最远打到哪儿",
        # ⚠️ 封面这一问指向**天花板在哪儿**（女子冠军、男子半决赛），末屏那一问指向
        # **谁会先越过男子那条线**——两件事。回声那道判据按字集重合度算。
        "question": "资格赛最远能打到哪儿？",
        "narration": "资格赛最远能打到哪儿？"
        "女子那边有人拿过冠军，男子那边五十八年只到过半决赛。",
        # ⚠️ **封面故意不用球员实拍。** 这条片子的答案是两个数摆在一起，
        # 而任何一张球员照片都会把它缩回到某一个人身上——读者读到的会变成
        # 「这个人最远走到哪儿」，那是另一个问题。和 `equal-pay` 同一个理由。
        "diagram": _QUALIFIER_COVER_DIAGRAM,
        "credit": "示意图 · 网球时差绘制",
        # ⚠️ 标签必须专属：默认那五个和别的冷知识片一字不差，
        # `test_文案的开场和标签属于它自己的选题` 会当场红。
        "tags": ("网球", "网球时差", "郑钦文", "资格赛", "网球冷知识"),
    },
    "weeks-at-no1": {
        "topic": "世界第一最短当过多久",
        # ⚠️ 封面这一问指向**最短是多久**（答案是两周），末屏那一问指向
        # **那样一次算不算数**——两件事。回声那道判据按字集重合度算。
        "question": "世界第一最短当过多久？",
        "narration": "世界第一最短当过多久？"
        "答案是两周，而那两周她三十一年之后才知道。",
        "credit": "WTA 官方图库 · 2026 加拿大站多伦多，莱巴金娜",
        # ⚠️ 标签必须专属：默认那五个和别的冷知识片一字不差，
        # `test_文案的开场和标签属于它自己的选题` 会当场红。
        "tags": ("网球", "网球时差", "莱巴金娜", "世界第一", "网球冷知识"),
    },
    "gamesmanship": {
        "topic": "规则书里真有「盘外招」这个词",
        # ⚠️ 封面这一问指向**这个词在不在规则书里**（在，三次），末屏那一问指向
        # **认定意图该归谁**——两件事。回声那道判据按字集重合度算。
        "question": "「盘外招」算犯规吗？",
        "narration": "「盘外招」算犯规吗？"
        "规则书里真有这个词，一共出现三次，三次都要先认定意图。",
        # ⚠️ **封面故意不用球员照片。** 标题问的是「盘外招算犯规吗」，把某一个
        # 人的脸压在这句话下面，等于替读者认定了他就是那个使盘外招的人——而
        # 账号所有者要的正是「按最稳妥的方式去表达」。霍达尔那张 ATP 官方实拍
        # 留在第 ① 屏，那一屏的文字只有比分、轮次和双方的原话，不带判断。
        # （顺带：那张图 1920×1080，铺满 1080×1440 的封面要放大 133%，本来也过
        # 不了 `test_封面图不许被放大` 的 1.00x 地板。**但换掉它的理由是前一条，
        # 分辨率只是碰巧站在同一边**——这两件事别混，混了下次找到一张大图就会
        # 把人脸又放回去。）
        "diagram": word_in_the_book(),
        "credit": "示意图 · 网球时差绘制",
        # ⚠️ 标签必须专属：默认那五个和别的冷知识片一字不差，
        # `test_文案的开场和标签属于它自己的选题` 会当场红。
        "tags": ("网球", "网球时差", "霍达尔", "网球规则", "网球冷知识"),
    },
    "heat-rule": {
        "topic": "28 度也能叫极端高温",
        # ⚠️ 封面这一问指向**凭什么判定「太热」**（答案：不看气温，看 WBGT），
        # 末屏那一问指向**这十分钟该由谁触发**——两件事。回声那道判据按字集
        # 重合度算，问同一件事照样会被拦。
        "question": "凭什么说今天太热了？",
        "narration": "凭什么说今天太热了？今年起 ATP 不看气温了——"
        "新规则看的那个数里，气温只占一成。",
        # ⚠️ **封面 2026-08-17 从示意图换成了实拍。** 账号所有者：「最好再减少
        # 示意图」。原来封面画的是 `wbgt_recipe()`——**和第 ③ 屏一模一样的那张
        # 图**，也就是三十秒内把同一张图给了两遍。砍掉它不损失任何内容，
        # 而封面又恰好是最多人看见的那一屏。
        #
        # ⚠️ 这条片子**没有指控**（标题讲的是天气和规则，不含对任何人的负面
        # 判断），所以放他的脸不触发「封面标题带着指控时，放谁的脸就是在指认谁」
        # 那一条——那条拦的是指控 + 脸的合成语义，不是「不许出现当事人」。
        #
        # ⚠️ 代价是它**过不了 1.00x 那道地板**：2000×1333 铺满 1080×1440 的
        # 覆盖率 0.926（要放大 8%）。已登记进 `tests/test_cover_resolution.py`
        # 的 `_UNDERSIZED`，比表里已有的 `rufus`(0.83)、`wimbledon-whites`(0.87)
        # 都轻。**而且这不是「懒得找更大的」**：8/15 那天赛事官网媒体库 59 个
        # 文件全扫过，**德约只有这一张**；那一批没有 `-scaled` 变体（8/14 那批
        # 才有，去掉后缀能到四五千像素），也就是 2000×1333 就是原图。
        "image": "assets/explainer/heat-rule/djokovic.jpg",
        "credit": "Cincinnati Open 官方图 · 2026 辛辛那提第二轮，德约科维奇",
        # 账号所有者 2026-08-17：「**我需要更多是图片或视频，而不是文字卡片**」。
        # 这条线本来就有 `intro` 这个真视频冷开场的口子（`eala-mcnally` 开的），
        # 只是冷知识片从来没用过。
        #
        # 用的是 **Tennis TV 官方短集锦里 free 那一档**（`library/short-highlights`，
        # `data-entitlement="free"`，1920×1080/25fps，157.3 秒），
        # 截的是 42.6~47.1 秒那 4.5 秒：一个回合打完，镜头切到他低着头往回走。
        # ⚠️ **烧在画面上的记分条正好在这一段里**（`DJOKOVIC 6 0 / TIRANTE 2 0`），
        # 也就是第二盘——和第 ① 屏的旁白对得上，是这段画面自己的四要素自证。
        #
        # ⚠️ **找这条视频费了点事，办法记在 credits.json 里**：站内列表只给最近
        # 20 条，`?page=` / `?offset=` / `?limit=` **全部被静默忽略**（三种参数
        # 返回的字节数一模一样）。是靠「视频 id 和开赛时间强相关」把范围缩到
        # 一百多个 id、再逐个读 `<title>` 找出来的。
        "intro": "assets/explainer/heat-rule/intro_djokovic_heat.mp4",
        # ⚠️ 0.36 不是几何居中，是量出来的：渲了 0.36 / 0.40 / 0.44 三档比过，
        # 只有 0.36 **把烧死的记分条一起留在画面里**——而那是这段素材唯一的
        # 自证。三档都能把人留在框内，所以取的是多带一份证据的那一档。
        "intro_cx": 0.36,
        # ⚠️ **必须显式认领 3:4，否则冷开场会被裁成一条。** 默认画布是 9:16，
        # intro 走 `force_original_aspect_ratio=increase` 铺满，1920×1080 铺到
        # 1080×1920 只剩源片 **31.6%** 的宽度；换成 3:4 是 **42.2%**，正是上面
        # 那个 `intro_cx` 试出来的取景。顺带整条片子不再有上下品牌色带——
        # 卡片本来就是 1080×1440 渲的，3:4 画布对卡片是个空操作。
        "canvas": "3:4",
        # ⚠️ 标签必须专属。和 `gamesmanship` 只差一个人名是不够的——那条已经
        # 占了「网球规则」，所以这条用「高温规则」。
        "tags": ("网球", "网球时差", "德约科维奇", "高温规则", "网球冷知识"),
    },
    "golden-masters": {
        "topic": "女子为什么没有金大师",
        # ⚠️ 封面这一问指向**为什么没有**，末屏那一问指向**以后按几站算**，
        # 两件事。回声那道判据按字集重合度算，问同一件事照样会被拦。
        "question": "女子为什么没有金大师？",
        "narration": "女子为什么没有金大师？"
        "男子集齐九站叫金大师，女子那张表二零二四年才定型。",
        "credit": "WTA 官方图库 · 2026 加拿大站多伦多，斯瓦泰克捧杯",
        # ⚠️ 标签必须专属：默认那五个和别的冷知识片一字不差，
        # `test_文案的开场和标签属于它自己的选题` 会当场红。
        "tags": ("网球", "网球时差", "斯瓦泰克", "金大师", "网球冷知识"),
    },
    "tour-balls": {
        "topic": "四个星期，四种球",
        # ⚠️ 封面这一问指向**为什么不统一**，末屏那一问指向**该由谁定**，
        # 两件事。回声那条判据（`test_末屏那一问不能是封面那一问的回声`）
        # 按字集重合度算，措辞不同但问同一件事照样会被拦。
        "question": "为什么每一站的球都不一样？",
        "narration": "为什么每一站的球都不一样？"
        "二零二三年那一年，女子巡回赛用过十九种。",
        # 这一站没有单场比赛做锚，所以不写 fixture。封面用 beat② 那张图——
        # 它就是封面那一问的答案，而且「19」这个数是全片最硬的事实，
        # 按「最硬的那个事实放第①屏」它本来就该在最前面。
        "diagram": _BALL_COUNT_DIAGRAM,
        "credit": "示意图 · 网球时差绘制",
    },
}


# This episode keeps its reviewed script, diagrams and evidence in package data.
# The existing renderer and preflight still consume the same registries.
_EPISODES = {
    episode["slug"]: episode
    for path in sorted((Path(__file__).parent / "episodes").glob("*.json"))
    for episode in [json.loads(path.read_text(encoding="utf-8"))]
}
_DEFAULT_SLUG = "medvedev-beijing-default-2026"
_DEFAULT_EPISODE = _EPISODES[_DEFAULT_SLUG]
for _episode_slug, _episode in _EPISODES.items():
    _SCRIPTS[_episode_slug] = tuple(
        (beat["kind"], beat["label"], beat["title"], beat["narration"],
         beat.get("image", ""), beat.get("credit", ""), tuple(beat["points"]),
         beat.get("diagram", ""), beat.get("question", ""))
        for beat in _episode["beats"]
    )
    _OPENINGS[_episode_slug] = _episode["opening"]
    _CAPTIONS[_episode_slug] = _episode["caption"]
    _CLAIMS[_episode_slug] = _episode["claims"]


def _fixture_lines(spec: dict) -> tuple[str, ...]:
    """封面上那两行小字：比赛坐标 + 对阵。

    账号所有者定的版式：

        7.30  09:00  ATP250 洛斯卡沃斯  16 强
        黄泽林  VS  莱赫奇卡

    从结构化字段拼，不让人手写整行——日期和轮次在旁白、要点、文案里都各出现
    一次，手写第四遍必然会有一处对不上。时间可以缺（三条已发的前瞻当时没有
    记下官方开赛时刻），缺了就不占位置，别印一个空的冒号。

    级别和站点分开存（`level` + `site`，印出来仍是「ATP250 洛斯卡沃斯」），
    是为了让「只做 250 及以上」这条选题门槛能对着 `TOUR_LEVELS` 查——
    合成一个字符串就只能靠正则去猜级别了。
    """
    fixture = spec.get("fixture") or {}
    if not fixture:
        return ()
    event = f"{fixture['level']} {fixture['site']}"
    head = "  ".join(
        str(value)
        for value in (fixture.get("date"), fixture.get("time"), event,
                      fixture.get("round"))
        if value
    )
    home, away = fixture["players"]
    return (head, f"{home}  VS  {away}")


def _opening_segment(story, beats: list[ExplainerSegment]) -> ExplainerSegment:
    """The cover card: the question, said out loud, before any explaining."""
    spec = _OPENINGS.get(story.slug) or {}
    question = spec.get("question") or f"{story.title}？"
    # spec 显式给了 diagram，就是封面故意不用照片——即便 beat①自己有真实照片
    # （比如那张照片够精准但分辨率撑不满整张封面卡，正文屏用它、封面另画一张）。
    # `cramp-timeout` 就是这样：beat①有 Getty 实拍，但只有 612×408 的免费预览，
    # 铺满 1080×1440 的封面会放大 2.65 倍以上，撞上 `test_封面图不许被放大`
    # 的底线；封面改画示意图，正文屏继续用那张实拍。
    forced_diagram = spec.get("diagram")
    image = "" if forced_diagram else (
        spec.get("image") or (beats[0].image if beats else "")
    )
    # ⚠️ **有的选题一张诚实的封面照片都没有。** 这里原来把 `diagram` 写死成
    # 空串，也就是默认「每条片子至少有一张照片」——而 `equal-pay` 讲的是一张
    # 奖金表，任何一张球员实拍都会把「第一轮出局的那些人」缩回到某一张脸上。
    # 这类片子的封面只能是自己画的图，否则那道「缺图就停下来」的闸会把它整个
    # 挡在门外（它拦得对：缺图确实该停，只是这里不缺图，缺的是照片）。
    #
    # **只有在没有照片时才走这条路**：有照片还叠一张示意图，等于一屏两个主体。
    diagram = "" if image else (
        forced_diagram or (beats[0].diagram if beats else "")
    )
    # Usually the cover reuses a beat's photo and can borrow its credit line.
    # When it has one of its own, the opening has to carry the provenance
    # itself — an uncredited frame is one nobody can check later.
    credit = spec.get("credit", "")
    for beat in beats:
        if image and beat.image == image:
            credit = beat.credit
            break
    return ExplainerSegment(
        kind="cover",
        label="",
        title=question,
        narration=spec.get("narration") or question,
        image=image,
        credit=credit,
        points=(),
        diagram=diagram,
        question="",
        fixture=_fixture_lines(spec),
        gloss=spec.get("gloss", ""),
        copy_at=spec.get("copy_at", ""),
    )


def _ask_it_out_loud(closer: ExplainerSegment) -> ExplainerSegment:
    """收尾那个问题，画面上写了，嘴上也要问出来。

    十三条片子里有十条只把问题印在末屏，旁白讲完就停——**听着的人根本不知道
    被问了什么**。而这个问题是这类短片换评论区的唯一抓手，只给眼睛不给耳朵，
    等于白留。所以在这里统一补上，而不是指望每写一条都记得手动加一遍。

    已经在旁白里问过的（去掉问号后能在旁白里找到）就不重复。
    """
    q = (closer.question or "").strip()
    if not q:
        return closer
    tail = closer.narration[-40:]
    # 只看结尾这一段有没有问号。用「问题原句是否出现在旁白里」当判据不够：
    # 好几条片子的旁白早就问过意思一样、措辞不同的话（「你觉得法网什么时候也会
    # 换成电子司线？评论区聊聊。」），逐字比对匹配不上，补一遍就变成连问两遍。
    if "？" in tail or "?" in tail:
        return closer
    # 有几条旁白是特意停在破折号上等着这一问的（「所以问题来了——」），
    # 那里再补一个句号会多出一个孤零零的点。
    joiner = "" if closer.narration.rstrip().endswith(("——", "—", "：")) else "。"
    body = closer.narration.rstrip()
    if joiner == "。" and body.endswith(("。", "！", "…")):
        joiner = ""
    return dataclasses.replace(closer, narration=f"{body}{joiner}{q}")


def explainer_script(story) -> list[ExplainerSegment]:
    """Return the three-beat script for a story, each beat with a hero visual.

    Hand-authored, fact-grounded scripts (with curated photos) are used when
    available; otherwise beats are derived from the story's own moments/facts
    and use the story's verified cover asset as the hero image so no beat is
    ever text-only.
    """
    scripted = _SCRIPTS.get(story.slug)
    if scripted:
        beats = [ExplainerSegment(*row) for row in scripted]
        if story.slug in _EPISODES:
            beats = [dataclasses.replace(segment, visual=spec.get("visual"))
                     for segment, spec in zip(beats, _EPISODES[story.slug]["beats"])]
        beats[-1] = _ask_it_out_loud(beats[-1])
        return [_opening_segment(story, beats), *beats]

    moments = list(getattr(story, "moments", ()) or ())
    facts = list(getattr(story, "facts", ()) or ())
    cover = str(getattr(story, "image", "") or "")
    credit = f"图：{getattr(story, 'image_credit', '') or '官方媒体供图'}"
    cause = (
        f"{moments[0].headline}。{moments[0].detail}" if moments else story.hero_fact
    )
    return [
        ExplainerSegment("cause", "前因后果", "故事的起点", cause, cover, credit),
        ExplainerSegment(
            "mechanism", "技术原理", "它到底怎么回事",
            facts[0] if facts else story.hero_fact, cover, credit,
        ),
        ExplainerSegment(
            "today", "当今现状", "走到了今天",
            facts[-1] if facts else story.hero_fact, cover, credit,
        ),
    ]


# 封面大标题在这套显示字体里的字宽，**量出来的**（Chromium 里按 96px 渲一串，
# 读 getBoundingClientRect().width，再除以字号）：
#
#     一个汉字（含全角标点）  0.80 em（12 个字量出来正好 9.60）
#     一个空格               0.190 em
#     一个数字/字母          0.286～0.42 em —— **这套字体的数字不等宽**：
#                            单量「1」是 0.286，而「 12」整串是 0.892，
#                            扣掉空格摊到每个数字是 0.35。所以这里取 0.45
#                            往宽了算，宁可字号小一点也不要算窄了溢出。
#
# 别按「一个字一个 em」估：那样算「黄泽林要怎样挑战世界第 12？」是 15 em，
# 实际只有 10.49 em，差三分之一，估出来的字号会小一大截。
_COVER_EM_CJK = 0.80
_COVER_EM_ASCII = 0.45
_COVER_EM_SPACE = 0.190
# 再留 1.5% 余量：hawkeye 那句按模型算出来正好卡在 940px 上，差一个像素就
# 翻成两行，而翻没翻只有渲出来才知道。
_COVER_WIDTH_MARGIN = 0.985
# 一行装不下就退到两行的下限。定 84 的依据：再往下就是「一行小字」而不是
# 「一行大字」了，那时两行反而好读（`.cover .title` 那段注释里的老结论）。
_COVER_MIN_ONE_LINE_PX = 84


def cover_title_lines(title: str) -> list[str]:
    """封面大标题的行。带 `\n` 就是**显式声明两行**，不带就是老样子一行。

    2026-09-15 账号所有者要求把「三巨头一起跌出了前十」也放进大标题：
    它原来只在左上角那行小台头里，而**台头在信息流的缩略图里读不出来**
    （#726 量过：solo 封面的中文名 52px 缩到约 170px 宽的瀑布流只剩 8.2px），
    于是刷到那一屏的人看得见钩子、看不见这条片子在讲谁。

    ⚠️ **为什么是显式换行，不是靠 `text-wrap:balance` 自己断**：底下那段注释
    自己写着「中文没有词边界，浏览器可以在任意两个汉字之间断……两行版必然会
    在某处把一个词劈开」。balance 只保证两行长度接近，**不保证断在哪儿**——
    而这一条要的正好是断在某个确定的地方。声明出来，断点就不再是猜的。
    """
    return [line for line in title.split("\n") if line.strip()] or [title]


def explainer_wechat_title(story_title: str, cover_title: str) -> str:
    """微信标题：「选题｜封面大标题」，**同一句话不印两遍**。

    封面大标题现在可以是两行，而第一行往往就是选题本身（big-three 那条就是）。
    不去重的话标题会变成「三巨头一起跌出了前十｜三巨头一起跌出了前十｜……」。
    `dict.fromkeys` 保序去重：没有重复时它一个字都不改，老片子走的正是那一支。
    """
    return "｜".join(dict.fromkeys([story_title, *cover_title_lines(cover_title)]))


def _cover_title_em(title: str) -> float:
    """封面标题按上面那三个实测字宽折算成多少个 em。

    ⚠️ 多行标题按**最长那一行**算，不是把所有字加起来——加起来会把字号算成
    实际需要的一半，两行小字而不是两行大字。
    """
    lines = cover_title_lines(title)
    if len(lines) > 1:
        return max(_cover_title_em(line) for line in lines)
    total = 0.0
    for ch in title:
        if ch == " ":
            total += _COVER_EM_SPACE
        elif ch.isascii():
            total += _COVER_EM_ASCII
        else:
            total += _COVER_EM_CJK
    return total


def _data_uri(path: Path) -> str:
    mime = mimetypes.guess_type(path.name)[0] or "image/jpeg"
    return f"data:{mime};base64," + base64.b64encode(path.read_bytes()).decode()


def _embed_diagram_assets(diagram: str) -> str:
    """Resolve local SVG photos only when rendering their card; missing files stay fatal."""
    def embed(match: re.Match) -> str:
        if match[1] == "venue-tile":
            from .masters_grid import _tile_data_uri  # noqa: PLC0415

            uri = _tile_data_uri(match[2])
        else:
            uri = _data_uri(_REPO / match[2])
        return f'href="{uri}"'

    return re.sub(r'href="(asset|venue-tile)://([^"<>]+)"', embed, diagram)


def _assert_photo_integrity(path: Path) -> None:
    """Reject truncated photos and large flat placeholder bands before render.

    ``Image.complete`` in Chromium only proves that the JPEG decoder reached the
    end of *the file*.  It cannot catch a bad preprocessing export whose top is
    a real photo and whose lower half has already been replaced by a grey canvas.
    That exact failure reached the Andreeva trophy card once: every browser and
    test considered the JPEG valid, but to a viewer it plainly looked half
    loaded.

    A real photograph can contain sky, court or a studio wall; JPEG texture and
    lighting still leave measurable variation.  A generated placeholder band
    is different: the outer 40% is virtually one RGB value.  Sampling a small
    thumbnail makes this gate cheap enough to run before every explainer render.
    """
    from PIL import Image as _Image
    from PIL import ImageStat as _ImageStat

    try:
        with _Image.open(path) as probe:
            probe.verify()
        with _Image.open(path) as source:
            source.load()
            sample = source.convert("RGB")
            sample.thumbnail((160, 160))
    except Exception as exc:  # noqa: BLE001
        raise ExplainerVideoError(f"图片无法完整解码：{path}") from exc

    width, height = sample.size
    if width < 32 or height < 32:
        raise ExplainerVideoError(f"图片尺寸异常小：{path}（{width}×{height}）")

    band_h = max(8, int(height * 0.40))
    bands = {
        "顶部": sample.crop((0, 0, width, band_h)),
        "底部": sample.crop((0, height - band_h, width, height)),
    }
    for edge, band in bands.items():
        variation = max(_ImageStat.Stat(band).stddev)
        if variation < 1.5:
            raise ExplainerVideoError(
                f"图片{edge} 40% 几乎是整块纯色，像加载/裁切未完成：{path}。"
                "请换回完整原图；不要用纯灰、纯黑或纯白画布补齐照片。"
            )


#: 每屏编号药丸的序号：①–⑳（U+2460–U+2473）。原来只写到 ⑨，第 10 屏起变成裸的
#: 「10」——同一条片子里前九屏带圈、第十屏不带（`ranking-math` 就是这样发出去的）。
#: ⚠️ 子集字体 TL Sans SC 里**一个带圈数字都没有**，①–⑨ 本来就是回退到
#: 「Noto Sans CJK SC」（CI 装 fonts-noto-cjk）画的，⑩–⑳ 在同一个字体里都有，
#: 所以走的是同一条回退、同一副字形。判据 `tests/test_explainer_visual.py`。
CHIP_NUMERALS = tuple(chr(0x2460 + i) for i in range(20))


def _slide_html(
    index: int, segment: ExplainerSegment, *, theme: str = "dark", topic: str = "",
    column: str = DEFAULT_COLUMN, height: int = H,
) -> str:
    """Image-first 3:4 brand card: real photo (or schematic) hero + short caption."""
    from ..render.webcards import _font_css
    from . import explainer_card_palette as P

    if segment.visual and segment.visual.get("layout") == "transition":
        from .transition_cards import build as build_transition
        visual = segment.visual
        scene = (visual.get("content") or {}).get("scene")
        preview_seconds = max(b["start"]+b["duration"] for b in scene["blocks"]) if scene else 6.0
        return build_transition(visual.get("headline", segment.title),
                                content=visual.get("content"), kicker=visual.get("kicker", ""),
                                size=(W, height), seconds=preview_seconds,
                                header=({"brand": f"网球时差 · {column}", "topic": topic} if topic else None))
    if segment.visual:
        from .source_story_cards import source_slide_html

        return source_slide_html(segment, index=index, height=height, topic=topic,
                                 column=column, root=_REPO, font_css=_font_css(),
                                 asset_uri=_data_uri)

    cover = segment.kind == "cover"
    # The cover is not a beat, so it carries no number and the beats after it
    # still count from one.
    beat_no = index if cover else index - 1
    number = CHIP_NUMERALS[beat_no] if 0 <= beat_no < len(CHIP_NUMERALS) else f"{beat_no + 1}"
    css = _font_css()

    icon_path = _REPO / "assets" / "logo" / "brand" / "icon.png"
    brand_icon = (
        f'<img class="brand-icon" src="{_data_uri(icon_path)}" alt="">'
        if icon_path.is_file()
        else ""
    )

    image_path = _REPO / segment.image if segment.image else None
    has_photo = bool(image_path and image_path.is_file())
    if has_photo:
        # Two reasons to letterbox rather than fill the card.
        #
        # A wide frame cropped to this 3:4 card loses its edges — and on a
        # photo of two people either side of a ball mark, the edges are the
        # subject. Letterbox those instead of cropping them away.
        #
        # A small frame is the other case: filling the card means scaling it
        # up, and the vintage white balls are only 947px wide, so covering
        # would blow them up 1.8x (3.6x at the 2x device scale) into mush.
        # A sharp letterboxed photo beats a soft full-bleed one.
        try:
            from PIL import Image as _Image

            with _Image.open(image_path) as probe:
                pw, ph = probe.width, max(probe.height, 1)
            wide = pw / ph >= 1.2 or max(W / pw, H / ph) > 1.6
        except Exception:  # noqa: BLE001
            wide = False
        # Letterboxing protects a beat's evidence from being cropped. The cover
        # card carries no evidence — the picture is atmosphere behind the
        # question — and bands there just make the opening look empty, so the
        # cover always fills.
        letterbox = wide and not cover
        uri = _data_uri(image_path)
        if letterbox:
            # 信箱式缩放的那几屏，上下留白原来铺的是 `.hero.diagram` 那层
            # 绿色径向渐变——**不透明**，于是卡片顶栏成了一条实心色带，
            # 而铺满的那几屏顶栏是压在照片上的（半透明观感）。同一条片子里
            # 两种顶栏，账号所有者一眼看出来：「顶部一定要半透明，和前面
            # 几张卡片一样」。
            #
            # 修法不是挪照片——挪上去她的头又会钻到顶栏底下，正是上一版
            # 被指出的问题。改成在底下垫一层**同一张照片**的模糊放大版：
            # 顶栏因此压在照片色上，和铺满的那几屏一致；上面那层 contain
            # 一个像素都不动，构图完全保持原样。
            #
            # scale(1.2) 是给 blur 留出溢出量，否则边缘会透出底色。
            hero = (
                f'<div class="hero blurbg" style="background-image:url(\'{uri}\');">'
                "</div>"
                f'<div class="hero" style="background-image:url(\'{uri}\');'
                "background-size:contain;background-repeat:no-repeat;"
                'background-position:center 34%;"></div>'
                '<div class="scrim"></div>'
            )
        else:
            hero = (
                f'<div class="hero" style="background-image:url(\'{uri}\');'
                'background-size:cover;background-position:center;"></div>'
                '<div class="scrim"></div>'
            )
    else:
        if not segment.diagram:
            # 这里原来是 `segment.diagram or _HAWKEYE_DIAGRAM`。一屏既没配图也没
            # 画示意图时，它会**悄悄**把鹰眼那张「摄像机三角测量落点」摆上去——
            # 起草外卡那条时就这么中过：封面渲出来是一张网球场测线图，和外卡毫无
            # 关系，而且不报错。已发的十四条每一屏都自带图或示意图，所以这个兜底
            # 从来没在产物里露过面，正因如此也没人发现它指着别的选题。
            #
            # 和「补位的静音盖住真音轨」「-filter_complex 不打标签就静默失效」
            # 是同一种毛病：**兜底出事的时候不吭声**。缺图就停下来说缺图。
            raise ValueError(
                f"这一屏既没有 image 也没有 diagram：[{segment.label}] {segment.title}\n"
                "补一张图或画一张示意图；别让它悄悄套用别的选题的图。"
            )
        # ⚠️ 示意图那一屏用**另一条 scrim**（`scrim--diagram`）。
        #
        # 账号所有者 2026-08-16：「卡片上面的文字做成图片之后看起来很不清晰」
        # 「把文字的亮度调高」。查下去根子不在颜色，在这一层：`.scrim` 排在
        # `.diagram-wrap` 后面、两个都是 `position:absolute` 又都没有 z-index，
        # 所以**它盖在示意图上面**，而它顶部那一档是 55% 的压暗。
        #
        # 示意图从 `top:210px` 起、920px 宽的 3:2 画布高 613px，也就是占卡片
        # 高度的 14.6%~57.2%——按 `.scrim` 的四个色标插值，这一段被压暗
        # **36%（顶）到 19%（底）**。渲出来量过：框内正文的对比度只有 3.8:1，
        # 而同一张卡下半的要点是 **17:1**。差了四倍多，看上去就是「暗和模糊」。
        #
        # scrim 存在的理由是**让贴底的 `.copy` 压在照片上还读得出来**；而这一屏
        # 底下根本没有照片，背景是我们自己画的 `.hero.diagram` 渐变。也就是说
        # 这层压暗一点用没有，纯粹在削自己的字。
        #
        # 所以示意图这一屏的 scrim **上半整段透明**，只保留底部那一段。
        hero = (
            '<div class="hero diagram"></div>'
            f'<div class="diagram-wrap">{_embed_diagram_assets(segment.diagram)}</div>'
            '<div class="scrim scrim--diagram"></div>'
        )
    # One line, always: CJK glyphs run about one em wide, so size the headline
    # off its own length rather than letting it wrap.
    usable_px = W - 140
    if cover:
        # The question is the whole point of this card, so let it be big and
        # let it wrap; two lines of 9 characters beats one line of tiny text.
        #
        # 但**能一行就一行**。中文没有词边界，浏览器可以在任意两个汉字之间断，
        # 于是两行版必然会在某处把一个词劈开：「黄泽林要怎样挑 / 战世界第 12？」
        # 就是 `text-wrap:balance` 断出来的，「挑战」被切成两半。缩 7% 字号让
        # 整句落在一行上，比断在词中间好得多。装不下才退回两行（那时 balance
        # 至少保证两行长度接近，不会甩出一个三字符的孤行）。
        fits = int(usable_px * _COVER_WIDTH_MARGIN / _cover_title_em(segment.title))
        if len(cover_title_lines(segment.title)) > 1:
            # 已经显式声明了在哪儿断，就不必再为「装不下才退两行」留余地——
            # 按最长那一行给满字号即可。
            title_px = min(96, fits)
        else:
            title_px = min(96, fits) if fits >= _COVER_MIN_ONE_LINE_PX else min(
                96, int(usable_px * 2 / max(len(segment.title), 1))
            )
    else:
        title_px = min(62, int(usable_px / max(len(segment.title), 1)))
    # 多行标题用 <br> 硬断，**逐行转义**（整串转义再塞 <br> 会把标签自己转掉）。
    title_html = "<br>".join(
        html.escape(line) for line in cover_title_lines(segment.title)
    )
    question_html = (
        f'<div class="ask">{html.escape(segment.question)}</div>'
        if segment.question
        else ""
    )
    # 封面那两行小字（只有「开球之前」有）：第一行是比赛坐标，第二行是对阵。
    # 排在大问题下面，字号压到问题的三分之一上下——它是给「这到底是哪一场」
    # 兜底的，不是来抢封面的。
    gloss_html = (
        f'<div class="gloss">{html.escape(segment.gloss)}</div>'
        if segment.gloss
        else ""
    )
    fixture_html = (
        '<div class="fixture">'
        + "".join(
            f'<div class="{cls}">{html.escape(line)}</div>'
            for cls, line in zip(("when", "who"), segment.fixture)
        )
        + "</div>"
        if segment.fixture
        else ""
    )
    cover_cls = " cover" if cover else ""
    if cover and segment.copy_at == "middle":
        cover_cls += " cover--mid"
    # 台头和封面小字讲的是同一件事（「黄泽林 VS 莱赫奇卡：洛斯卡沃斯站 16 强」
    # 对「7.30 09:00 ATP250 洛斯卡沃斯 16 强／黄泽林 VS 莱赫奇卡」），同一屏印两遍
    # 是噪点，而小字那份还多一个开赛时刻。所以封面有小字时台头让位，正文各屏照常。
    show_topic = topic and not (cover and segment.fixture)
    topic_html = f'<span class="topic">{html.escape(topic)}</span>' if show_topic else ""
    # 正文各屏的编号药丸：**描边、中性色**（账号所有者 2026-09-27 Q5 ＋ Q1「一屏只留
    # 一个强调色」）。原来是薄荷实底，和下面要点那条黄绿边线同屏两支绿；现在带颜色的
    # 只剩黄绿那一支。描边 2px 从内边距里扣（12/28 → 10/26），药丸外框一个像素都不变，
    # 标题不挪。⚠️ 这段说明不许写进下面的 CSS 注释：CSS 是原样进页面的，注释里的
    # 日期会让 `test_知识卡右上角不写日期` 当成卡上印了日期（第一版就这么红过）。
    #
    # 封面**不再挂栏目药丸**（账号所有者 2026-09-27 Q5）：台头第一行已经写着
    # 「网球时差 · 网球有故事」，底下再垫一颗同名的黄绿药丸，同一屏把栏目名印两遍
    # ——赛场之上 08-14 删过一模一样的那颗。正文各屏的编号药丸照留。
    chip_html = (
        "" if cover
        else f'<span class="chip">{number} {html.escape(segment.label)}</span>'
    )
    tail_html = ""
    points_html = (
        '<div class="points">'
        + "".join(
            f'<div class="point"><i>▪</i><span>{html.escape(p)}</span></div>'
            for p in segment.points
        )
        + "</div>"
        if segment.points
        else ""
    )
    def ink(alpha: float) -> str:
        return P.rgba(P.SLIDE_INK, alpha)

    return f"""<!DOCTYPE html><html><head><meta charset="utf-8"><style>{css}
*{{margin:0;padding:0;box-sizing:border-box;}}
html,body{{width:{W}px;height:{height}px;}}
body{{font-family:'TL Sans SC','Noto Sans CJK SC','Noto Sans SC',sans-serif;}}
.slide{{position:relative;width:{W}px;height:{height}px;overflow:hidden;color:{P.FOREGROUND};
 background:{P.BACKGROUND};}}
.hero{{position:absolute;inset:0;}}
.hero.diagram{{background:{P.BACKGROUND};}}
/* 信箱式缩放那几屏的底衬：同一张照片的模糊放大版，让卡片顶栏压在照片色上，
   和铺满的那几屏观感一致。压暗到 .42 是为了让上层 contain 的那张仍然是
   视觉主体；scale(1.2) 给 blur 留溢出量，否则边缘透底。 */
.hero.blurbg{{background-size:cover;background-position:center;
 filter:blur(44px) brightness(.42) saturate(.85);transform:scale(1.2);}}
/* 760px on a 1080 card left the drawing at 70% width, and a 20px label inside
   a 900-unit viewBox came out around 17 real pixels — legible on a monitor,
   not on a phone held at arm's length. Fill the card instead, and start
   higher so the extra height still clears the caption block. */
.diagram-wrap{{position:absolute;left:0;right:0;top:{210 + (height - H) * 2 // 3}px;display:flex;justify-content:center;}}
.diagram-wrap svg{{width:920px;height:auto;}}
.scrim{{position:absolute;inset:0;background:linear-gradient(180deg,
 {ink(.55)} 0%,{ink(.10)} 34%,{ink(.20)} 60%,{ink(.94)} 100%);}}
/* 示意图那一屏：上半**一点都不压**。示意图是我们自己画在深绿渐变上的，
   下面没有照片要压住，scrim 在这儿只会把自己的字削暗（实测顶部 −36%、
   底部 −19%，正文对比度掉到 3.8:1，而同一张卡下半的要点是 17:1）。
   58% 这个拐点是示意图画布的下沿（top 210px + 613px ÷ 1440px ≈ 57.2%）
   再留一点余量——底下那一段照旧压住，`.copy` 的可读性一个字都没让。 */
.scrim--diagram{{background:linear-gradient(180deg,
 {ink(0)} 0%,{ink(0)} 58%,{ink(.30)} 74%,
 {ink(.94)} 100%);}}
.bar{{position:absolute;top:0;left:0;right:0;height:12px;z-index:5;
 background:{P.BRAND_BAR};}}
.head{{position:absolute;top:44px;left:70px;right:70px;z-index:5;display:flex;
 align-items:center;
 text-shadow:0 2px 12px rgba(0,0,0,.6);}}
.brandwrap{{display:flex;align-items:center;gap:14px;}}
.brandlines{{display:flex;flex-direction:column;gap:2px;}}
/* Muted grey worked while every cover sat under a heavy wash. With the
   photo showing through it disappeared into a bright sky or a stand full
   of green seats, so lift it and give it its own shadow — still quieter
   than the brand line above, but legible on any frame. */
.topic{{font-family:'TL Sans SC',sans-serif;font-size:27px;font-weight:700;
 color:{P.TOPIC};letter-spacing:1px;
 text-shadow:{P.SHADOW_CHROME};}}
.brand-icon{{width:52px;height:52px;object-fit:contain;
 filter:drop-shadow(0 2px 8px rgba(0,0,0,.55));}}
.brand{{font-family:'TL Display SC','TL Sans SC',sans-serif;
 font-size:38px;font-weight:400;letter-spacing:1px;}}
.copy{{position:absolute;left:70px;right:70px;bottom:{CARD_COPY_BOTTOM}px;z-index:5;
 display:flex;flex-direction:column;gap:28px;}}
.chip{{align-self:flex-start;background:{P.CHIP_FILL};color:{P.CHIP_TEXT};
 border:2px solid {P.CHIP_OUTLINE};font-size:32px;
 font-weight:700;letter-spacing:3px;padding:10px 26px;border-radius:999px;
 text-shadow:{P.SHADOW_CHROME};}}
.title{{font-family:'TL Display SC','TL Sans SC',sans-serif;
 font-size:{title_px}px;line-height:1.2;font-weight:400;
 white-space:nowrap;text-shadow:0 4px 24px rgba(0,0,0,.75);}}
/* `text-wrap:balance` 而不是自己插换行：封面问题换行时，浏览器默认把最后
   一个装不下的片段甩到第二行，「黄泽林要怎样挑战世界第 / 12？」就是这么断的
   ——第二行只剩三个字符，像个错误。balance 让两行长度接近，而且**不动标题
   字符串本身**（`test_每条片子都以问题开场` 断言原字符串要出现在页面里，
   手插 `<br>` 或换行符会把那条判据弄假）。 */
.cover .title{{white-space:normal;text-wrap:balance;line-height:1.24;font-weight:400;
 text-shadow:{P.SHADOW_HOOK};}}
/* ⚠️ 这段注释**会被渲进 HTML**，所以里面一个日期都不许出现。
   `test_知识卡右上角不写日期` 扫的是渲出来的整页（知识片是常青的，右上角
   不打日期），年份串一写进注释就当场打红。我连着栽了两次：第一次写了日期，
   第二次在解释「不许写日期」的时候把那个串原样引了一遍。**注释不是自由区**。

   账号所有者的要求：「这个文案移到底部，类似之前『赛场之上』的双人封面」。
   原来是 `top:50%` 垂直居中——那让问句和 fixture 横在画面正中，**正好压在
   人脸/人像那一带**；VS 封面尤其明显，两个人的名字行被问句盖掉一半。
   「赛场之上」的海报早就定死了这条：**一句钩子压在下三分之一，上面整片留给人脸**
   （见 tools/versus_poster.py 的模块 docstring）。封面卡现在跟它对齐，
   回到 `.copy` 那个基准的贴底锚点，不再单独覆盖。 */
.cover .copy{{gap:34px;}}
/* 逐条认领的封面文案居中。⚠️ 只有挂了 `cover--mid` 的才走这一支——全局那条
   贴底的锚点是上一次翻面的结果（理由写在上面那段：居中会压在人脸上），
   这一支是给**上下拼图**那种封面开的：正中间是两张图的接缝，唯一没有人的
   一条带。判据在 `ExplainerSegment.copy_at` 的注释里，两次翻面都记着。 */
.cover--mid .copy{{bottom:auto;top:50%;transform:translateY(-50%);}}
/* The cover used to sit under a flat 62-78% wash, which made every deck
   open on the same dark green rectangle with a photo faintly behind it —
   the one frame that has to stop a thumb was the least visible. Darken
   only where words actually are: a band at the top for the brand line and
   a foot for the copy. Everything between stays near the photo's exposure.

   ⚠️ 这条原来还叠着第二层 `radial-gradient(128% 40% at 50% 50%)`，注释写的
   理由是「给**居中的那一问**垫一层软椭圆」。而 `.copy` 早就改成贴底了
   （见上面那段：账号所有者要求「文案移到底部」，和 VS 海报对齐），
   **居中的那一问从此不存在**——椭圆留在原地，压的是照片正中间，
   也就是人脸那一块。⚠️ 它一个字都不报：封面照样渲得出来，四道闸门全过，
   只有账号所有者一句「感觉封面还有蒙了一层阴影」点破。
   量出来画面正中被压掉 61%（只剩 39% 的亮度透出来）。
   ⚠️ 这段话本身不许写日期——上面那条注释已经为这个栽过两次，这是第三次
   （写的时候顺手把日期写进来了，靠那条判据当场红才发现）。

   **删掉椭圆不是把封面整体调亮**：椭圆原来在文案那一带也顺手压着一层，
   删了要补回来，否则标题就压在大太阳底下的草地上了（`wimbledon-whites`
   就是这个形状）。所以起坡从 66% 提到 **54%**、底下几档同时压重
   （.34@70% / .62@88% / 收尾 .70）。纯白底片量出来的压暗曲线：

        高度      改前（带椭圆）   改后
         35%        0.351         0.071
         50%        0.412         0.071   ← 画面正中，椭圆压掉四成
         70%        0.323         0.318
         85%        0.249         0.532   ← 文案那一带反而更暗了

   也就是**主体那一段放开、文案那一段压得比原来还重**，不是整体调亮。

   ⚠️ **别拿「标题带对比度」这类聚合数去调这条曲线。** 试过三种取样口径，
   给出三个互相矛盾的答案：固定带子会把标题上方的空档算进「底」（标题只有
   一行的封面因此被读成最差）；按行找字又分不开「白字」和「大太阳底下的
   白草地」，两者亮度一样。**真正托住可读性的是 `.cover .title` 那三层
   text-shadow，而任何按中位数算的对比度都看不见逐字的描边光晕。**
   所以这条曲线是**渲出来一张张看定的**，判据只钉压暗曲线本身
   （`test_封面不许再压一层居中的阴影`），不钉某张封面的对比度读数——
   那会随换图漂移，变成一条常年红或者一盏假绿灯。 */
.cover .scrim{{background:
 linear-gradient(180deg,{ink(.62)} 0%,{ink(.16)} 17%,
  {ink(.08)} 32%,{ink(.08)} 54%,{ink(.34)} 70%,
  {ink(.62)} 88%,{ink(.70)} 100%);}}
.tail{{align-self:flex-start;font-size:34px;font-weight:700;color:{P.TAIL};
 text-shadow:0 3px 14px rgba(0,0,0,.75);}}
.points{{align-self:stretch;display:flex;flex-direction:column;gap:16px;
 background:{ink(.66)};border-left:7px solid {P.PRIMARY};
 padding:24px 28px;border-radius:12px;}}
.point{{display:flex;gap:16px;align-items:flex-start;font-size:34px;
 font-weight:700;line-height:1.38;color:{P.FOREGROUND};
 text-shadow:0 2px 8px rgba(0,0,0,.55);}}
.point i{{color:{P.PRIMARY};font-style:normal;flex:none;line-height:1.38;}}
.ask{{align-self:stretch;margin-top:2px;font-family:'TL Display SC','TL Sans SC',sans-serif;
 font-size:38px;font-weight:400;line-height:1.3;color:{P.PRIMARY};
 text-shadow:0 3px 14px rgba(0,0,0,.7);}}
/* 封面标题底下那行注。它是**注**不是副标题：字号压到标题的三分之一上下，
   颜色比标题淡一档，别把观众的眼睛从大问题上拽走。 */
.gloss{{align-self:flex-start;margin-top:-2px;font-size:34px;font-weight:700;
 letter-spacing:1px;color:{P.MUTED_FOREGROUND};text-shadow:0 2px 12px rgba(0,0,0,.85);}}
/* 赛前片的封面小字。两行之间用一道细线分开，而不是靠间距——封面底下就是
   照片，间距在深浅不一的画面上读不出「这两行是一组」。 */
.fixture{{align-self:flex-start;display:flex;flex-direction:column;gap:12px;
 margin-top:-10px;padding-left:4px;border-left:5px solid {P.PRIMARY};
 padding-top:2px;padding-bottom:2px;}}
.fixture .when{{padding-left:16px;font-size:33px;font-weight:700;letter-spacing:1px;
 color:{P.TAIL};text-shadow:0 2px 10px rgba(0,0,0,.8);}}
.fixture .who{{padding-left:16px;font-size:44px;font-weight:700;letter-spacing:2px;
 color:{P.FOREGROUND};text-shadow:0 3px 14px rgba(0,0,0,.85);}}
</style></head><body>
<div class="slide{cover_cls}">{hero}<div class="bar"></div>
<div class="head"><div class="brandwrap">{brand_icon}<div class="brandlines"><span class="brand">网球时差 · {html.escape(column)}</span>{topic_html}</div></div></div>
<div class="copy">{chip_html}
<div class="title">{title_html}</div>{gloss_html}{fixture_html}{points_html}{question_html}{tail_html}</div>
</div></body></html>"""


#: 示意图**画出来的东西**的底边和文案块（编号药丸就是它的第一行）之间至少留多少像素
#: （卡片 CSS 像素）。
DIAGRAM_COPY_GAP = 16
#: 为了让出这 16px，示意图最多缩到原高度的多少。再小就不是「让一让」了，是这一屏
#: 字写多了——停下来改稿，别把图缩成邮票：900 单位 viewBox 里 26 号的正文（video-craft
#: 「画出来的那一屏」定的下限）缩到 0.78 是 20px，再往下手机上就读不动了。
#: 2026-09-27 量过 52 条存量共 112 屏示意图：38 屏要让，最狠的一屏
#: （`ten-champions` 第 4 屏，压进药丸 125px）要缩到 0.80，都在这道线以内。
DIAGRAM_MIN_SCALE = 0.78

#: 渲染时在页面里跑的那一段：量示意图**实际画出来的东西**的底边（不是 SVG 盒子——
#: viewBox 底下常留一截空白，那一截压在药丸后面看不见，拿盒子算会冤枉 38 屏之外的
#: 另外 38 屏），压到了就把 SVG 的高度收到刚好让出 `gap`。宽度仍是 920px，viewBox
#: 默认的 `xMidYMid meet` 让画面**等比**缩小、水平居中——不裁、不变形（112 屏的根
#: `<svg>` 都只写 viewBox，没有一屏改 preserveAspectRatio）。没压到的一个像素都不动
#: ——存量逐像素零差就靠这一条。
FIT_DIAGRAM_JS = """(gap) => {
  const svg = document.querySelector('.diagram-wrap svg');
  const copy = document.querySelector('.copy');
  if (!svg || !copy) return null;
  const drawnBottom = () => {
    let bottom = -Infinity;
    for (const el of svg.querySelectorAll(
        'text,rect,line,path,circle,ellipse,polygon,polyline,image,use,foreignObject')) {
      if (el.closest('defs,clipPath,mask,pattern,marker,symbol')) continue;
      const cs = getComputedStyle(el);
      if (cs.visibility === 'hidden' || cs.display === 'none' || cs.opacity === '0') continue;
      if (cs.fill === 'none' && cs.stroke === 'none'
          && el.tagName !== 'image' && el.tagName !== 'text') continue;
      const r = el.getBoundingClientRect();
      if (r.width === 0 && r.height === 0) continue;
      bottom = Math.max(bottom, r.bottom);
    }
    return bottom === -Infinity ? svg.getBoundingClientRect().bottom : bottom;
  };
  const top = svg.getBoundingClientRect().top;
  const natural = svg.getBoundingClientRect().height;
  const limit = copy.getBoundingClientRect().top - gap;
  const drawn = drawnBottom();
  let fitted = false;
  if (drawn > limit && drawn > top) {
    // 等比缩：高度缩到 h 时，画面底边落在 top + (drawn - top) * h / natural
    svg.style.height = (natural * (limit - top) / (drawn - top)) + 'px';
    fitted = true;
  }
  return {top: top, bottom: drawnBottom(), height: svg.getBoundingClientRect().height,
          natural: natural, copyTop: copy.getBoundingClientRect().top, fitted: fitted};
}"""


def diagram_fit_problem(fit: dict | None, *, gap: float = DIAGRAM_COPY_GAP,
                        min_scale: float = DIAGRAM_MIN_SCALE) -> str:
    """`FIT_DIAGRAM_JS` 量回来的那一份 → 有问题就返回一句话，没问题返回空串。

    来路：2026-09-27 UI/VI 评审量到**编号药丸压在示意图上**（`bu-lucky-loser`
    第 ② 屏：「② 大满贯怎么补」盖住了「2026 美网第一天：14 个人签到」那一行）。
    示意图从 `top:210px` 起、按 920px 宽等比铺，**没有下界**；文案块贴底、往上长，
    一屏的字多一点，两块就撞上。之前的对策是手工把 viewBox 高度钉在 640
    （video-craft「viewBox 的高度也有上限」）——**只管得住记得这条的人**。

    现在渲染时量：压到了就等比缩，缩不到 `min_scale` 以内就停下来改稿。
    渲染入口（`render_explainer_slides`）每屏都过这一道，所以这是渲染时断言，
    不是某次抽查。
    """
    if not fit:
        return ""
    clearance = fit["copyTop"] - fit["bottom"]
    if clearance < gap - 0.5:
        return (f"示意图底边离文案块只有 {clearance:.0f}px（至少 {gap}px）——"
                "图压到了编号药丸或标题上")
    natural = fit.get("natural") or 0
    if natural and fit["height"] / natural < min_scale:
        return (f"示意图要缩到原高度的 {fit['height'] / natural:.0%} 才放得下"
                f"（下限 {min_scale:.0%}）——这一屏的字写多了，删一条要点，"
                "或者把图的 viewBox 收矮")
    return ""


def render_explainer_slides(
    segments: Sequence[ExplainerSegment],
    outdir: Path,
    *,
    theme: str = "dark",
    topic: str = "",
    column: str = DEFAULT_COLUMN,
    height: int = H,
) -> list[Path]:
    """Render one image-first 3:4 card per beat via a headless Chromium page."""
    from playwright.sync_api import sync_playwright

    outdir.mkdir(parents=True, exist_ok=True)
    checked: set[Path] = set()
    for segment in segments:
        if not segment.image:
            continue
        if segment.visual and segment.visual.get("layout") == "rule":
            # Authentic document crops are verified as images by source_slide_html;
            # the photographic band check does not apply to a white PDF page.
            continue
        image_path = _REPO / segment.image
        if image_path not in checked:
            _assert_photo_integrity(image_path)
            checked.add(image_path)

    paths: list[Path] = []
    from tennislive.chromium import launch_chromium  # noqa: PLC0415

    with sync_playwright() as p:
        browser = launch_chromium(p)
        try:
            for index, seg in enumerate(segments):
                page = browser.new_page(
                    viewport={"width": W, "height": height}, device_scale_factor=2
                )
                try:
                    page.set_content(
                        _slide_html(index, seg, theme=theme, topic=topic,
                                    column=column, height=height)
                    )
                    page.wait_for_function(
                        "document.fonts.status === 'loaded'", timeout=15000
                    )
                    page.wait_for_function(
                        "Array.from(document.images).every(i => i.complete)",
                        timeout=15000,
                    )
                    if seg.visual and seg.visual.get("layout") == "transition":
                        from .transition_cards import plan as transition_plan, check_page
                        page.wait_for_function("window.transitionMotion || window.transitionMotionError")
                        page.evaluate("document.fonts.ready")
                        if issue := page.evaluate("window.transitionMotionError || null"):
                            raise ValueError(issue)
                        page.evaluate("window.setTransitionTime(window.transitionMotion.previewTime ?? window.transitionMotion.horizon)")
                        check_page(page, transition_plan(seg.visual.get("headline", seg.title),
                            seg.visual.get("content"), size=(W, height), kicker=seg.visual.get("kicker", "")))
                    # 示意图不许压到编号药丸——字体落定之后量，放不下就等比缩，
                    # 缩过头就停下来（见 `diagram_fit_problem`）。
                    problem = diagram_fit_problem(
                        page.evaluate(FIT_DIAGRAM_JS, DIAGRAM_COPY_GAP))
                    if problem:
                        raise ExplainerVideoError(
                            f"第 {index} 屏 [{seg.label or '封面'}] {seg.title}：{problem}")
                    # JPEG，不是 PNG。卡片是**照片**铺满的 3:4 图，PNG 对它
                    # 是最坏的格式：七屏 2160×2880 存成 PNG 合计 **31 MB**，
                    # 换成 q86 的 JPEG 是 **3.9 MB**（12%），同一块文字区域
                    # 放大逐像素比过，肉眼看不出差别——2× 截图是为了字锐利，
                    # 那是**分辨率**的事，和无损编码无关。
                    #
                    # 这 31 MB 是要经 jsDelivr 发到微信里去的，国内那条链路
                    # 本来就慢；顺带也少往仓库里塞 27 MB/条（推分支吃 HTTP 413
                    # 那次就是被 mp4/jpg 的 pack 体积撑爆的）。
                    #
                    # 不能再压的两条：不缩尺寸（字会糊），q 不低于 82
                    # （深绿底上的浅色小字开始出现块状噪点）。
                    out = outdir / f"slide_{index:02d}.jpg"
                    page.screenshot(
                        path=str(out), type="jpeg", quality=_SLIDE_JPEG_QUALITY,
                        clip={"x": 0, "y": 0, "width": W, "height": height},
                    )
                    from .transition_cards import SIDECAR_SUFFIX
                    sidecar = out.with_suffix(SIDECAR_SUFFIX)
                    if seg.visual and seg.visual.get("layout") == "transition":
                        visual = seg.visual
                        sidecar.write_text(json.dumps({"text": visual.get("headline", seg.title),
                            "kicker": visual.get("kicker", ""), "content": visual.get("content"),
                            "size": [W, height],
                            "header": ({"brand": f"网球时差 · {column}", "topic": topic} if topic else None)}, ensure_ascii=False))
                    else:
                        sidecar.unlink(missing_ok=True)
                    paths.append(out)
                finally:
                    page.close()
        finally:
            browser.close()
    return paths


def _render_intro_badge(topic: str, column: str, outdir: Path) -> Path | None:
    """给冷开场实拍片段叠一条和幻灯片一样的顶部台头。

    账号所有者 2026-08-07 看完伊埃拉 VS 麦克纳莉那条片子：「前面的视频有点
    突兀」。根子是每一屏都顶着「网球时差 · 开球之前」这条头部条，唯独片头
    实拍那段什么都没有——看着像临时接了一段不相干的视频，不是这条片子自己
    的开头。

    只渲 `.bar`（顶部渐变条）和 `.head`（台头文字），透明背景，位置和
    `_slide_html` 里的 `.head` **像素级一致**（top:44px, left/right:70px）
    ——直接照抄那份 CSS，不是另起一套；改了台头样式，两处都要跟着改，见
    `test_冷开场台头要和幻灯片台头同一份样式`。

    `device_scale_factor` 用 1，不用幻灯片那份的 2：这里渲出来的像素要直接
    叠到 1080 宽的视频画布上，多一次缩放只会让文字边缘发虚。

    渲不出来（缺 Chromium）就返回 None，让片头退回没有台头的样子——这是
    锦上添花，不该拖垮整条片子（和 `_build_outro_clip` 同一个态度）。
    """
    from playwright.sync_api import sync_playwright  # noqa: PLC0415

    from ..render.webcards import _font_css  # noqa: PLC0415
    from . import explainer_card_palette as P  # noqa: PLC0415

    icon_path = _REPO / "assets" / "logo" / "brand" / "icon.png"
    brand_icon = (
        f'<img class="brand-icon" src="{_data_uri(icon_path)}" alt="">'
        if icon_path.is_file() else ""
    )
    badge_h = 200
    doc = f"""<!DOCTYPE html><html><head><meta charset="utf-8"><style>{_font_css()}
*{{margin:0;padding:0;box-sizing:border-box;}}
html,body{{width:{VIDEO_W}px;height:{badge_h}px;background:transparent;}}
body{{font-family:'TL Sans SC','Noto Sans CJK SC','Noto Sans SC',sans-serif;color:{P.FOREGROUND};}}
.bar{{position:absolute;top:0;left:0;right:0;height:12px;
 background:{P.BRAND_BAR};}}
.head{{position:absolute;top:44px;left:70px;right:70px;display:flex;align-items:center;
 text-shadow:0 2px 12px rgba(0,0,0,.6);}}
.brandwrap{{display:flex;align-items:center;gap:14px;}}
.brandlines{{display:flex;flex-direction:column;gap:2px;}}
.topic{{font-family:'TL Sans SC',sans-serif;font-size:27px;font-weight:700;
 color:{P.TOPIC};letter-spacing:1px;
 text-shadow:{P.SHADOW_CHROME};}}
.brand-icon{{width:52px;height:52px;object-fit:contain;
 filter:drop-shadow(0 2px 8px rgba(0,0,0,.55));}}
.brand{{font-family:'TL Display SC','TL Sans SC',sans-serif;
 font-size:38px;font-weight:400;letter-spacing:1px;}}
</style></head><body>
<div class="bar"></div>
<div class="head"><div class="brandwrap">{brand_icon}<div class="brandlines">
<span class="brand">网球时差 · {html.escape(column)}</span>
<span class="topic">{html.escape(topic)}</span></div></div></div>
</body></html>"""

    outdir.mkdir(parents=True, exist_ok=True)
    out = outdir / "_intro_badge.png"
    from tennislive.chromium import launch_chromium  # noqa: PLC0415

    with sync_playwright() as p:
        try:
            browser = launch_chromium(p)
        except Exception:  # noqa: BLE001 — 没浏览器就没有台头徽标，调用方认 None
            return None
        try:
            page = browser.new_page(
                viewport={"width": VIDEO_W, "height": badge_h}, device_scale_factor=1
            )
            try:
                page.set_content(doc)
                page.wait_for_function(
                    "document.fonts.status === 'loaded'", timeout=15000
                )
                page.screenshot(path=str(out), type="png", omit_background=True)
            finally:
                page.close()
        finally:
            browser.close()
    return out


def speakable(text: str) -> str:
    """Rewrite a narration so the TTS voice says scores the way people do.

    Written as "5-1", edge-tts reads the hyphen out loud — "五杠一" — which
    is wrong for every tennis score we have ever narrated. Scores are spoken
    "5比1", so convert them before synthesis rather than spelling them out
    by hand in each deck: the slides keep the compact "6-2 5-7 6-3" that
    reads well on screen, and only the audio changes.

    Year ranges must survive ("2016-2026 共十届" is not a score), so both
    sides are capped at three digits and the match must not sit inside a
    longer run of digits. A genuine "1-2 天" range would be mis-read, but no
    deck has one; scores are what this text is full of.

    The other fixes are heteronyms, swapped for a same-sound character that
    has only the wanted reading (the table is `pronounce.HOMOPHONES`).

    There used to be one synonym swap as well: 挑 in 挑球 went to 选, because
    the voice was heard reading the 挑战 tone. It was dropped on 2026-09-27.
    Measured that day, 挑球 already reads tiāo without it (calib 挑球a/b/c
    correct), so it gave no pronunciation gain. Where 挑 means a lob
    (一记挑球过顶, 把球挑过对手头顶, 挑到底线), 选 is a different word and
    the listener hears the wrong thing. 挑 now goes to the voice as written.

    ### 硬地：地 是 dì，不是轻声的 de

    账号所有者 2026-08-02：「『硬地』这里的『地』是读 dì（四声）。配音要记住。」

    「硬」是形容词，于是合成器把后面的「地」当成了状语助词读成轻声 de
    （「硬地打」）。可这儿它是名词——硬地、红土、草地，是三种场地。
    这个词在这条线上到处都是（每条前瞻都要说「换到硬地」「第一个硬地决赛」），
    所以不能靠每条片子改一次文案。

    没法给 edge-tts 递音标，所以**给合成器换一个同音字**，
    屏幕上仍然是「硬地」。选「帝」而不是「第」，是因为「第」强烈期待后面跟
    数字（第一、第二），「硬第决赛」这种串会让它顿一下；「帝」是个独立名词。
    **两边字数一样**，所以按字位算出来的字幕时间轴对两份都成立——这是
    这套办法能用的前提，换成三个字的词（「硬场地」）就不成立了。

    ⚠️ **这一处只能用耳朵验**：沙箱合不了语音，`words.json` 也不带声调。
    下一次 render 出来要听一遍那一句。

    ### 年份里的 〇 换成 零——`〇` 会挡住合成器的「这是个年份」识别

    账号所有者 2026-08-27：「tts 里 2002 年读音错误」。

    旁白按仓库惯例写「二〇〇二年」（`〇` 是 U+3007 IDEOGRAPHIC NUMBER ZERO）。
    量出来问题不在写法对不对，在**合成器认不认得它是个年份**——同一把嗓子、
    同一语速，只换这一个字，切词完全变了（edge-tts 的 WordBoundary，实测）：

        二〇〇二年   二｜〇｜〇｜二年      ← **「二年」被黏成一个词**   二零零二年   整体
        二〇〇五年   二｜〇｜〇｜五｜年                              二零零五年   整体
        二〇一七年   二｜〇｜一七｜年                               二零一七｜年
        二〇二六年   二｜〇｜二六｜年                               二零二六年   整体
        二〇二四     二｜〇｜二｜四       ← 四个孤立字                二零二四     整体
        一九九九年   一九九九年（本来就整体）——**它没有 〇**

    末行是反证：唯一不带 `〇` 的那个年份，本来就被整体识别。也就是说
    **`〇` 一律把年份打散成孤立字**，而孤立的字只能逐个猜读音。

    ⚠️ **2002 是唯一一个把「二年」黏成一个词的**——那正是「两年」那个量词短语的
    形状（其余年份的末位数字和「年」是分开的）。账号所有者点的正是这一年。

    换 `零` 不动屏幕、**字数 1:1**（上面那条「两边字数一样」的前提照旧成立），
    时长只短 0~0.03 秒（往宽里差，不会把哪一段挤成超长）。非年份的用法也验过
    没有回归：`六比〇`→`六比零` 字节数一模一样。

    ⚠️ **生产走的是 Azure，而这台沙箱只够得着 edge-tts**（CLAUDE.md 记着这两者
    会分叉）。上面每一行都是 edge-tts 量的；Azure 那头**没有复现过**，所以这条
    修法的依据是「让年份可被识别」这件事本身，不是「我听见 Azure 读错了什么」。
    真正的闭环是下一次 render 出来听那一句。

    ### 柏林：柏 是 bó，不是 bǎi

    账号所有者 2026-09-25 听完 `ruud-cerundolo-laver-cup-2026`：「**柏林读 bo**」。
    「柏」是多音字（bǎi 柏树 / bó 柏林 / bò 黄柏），合成器在「两年前柏林揭幕战」里
    读成了 bǎi。地名「柏林」只有 bó lín 一个读法，而这条线讲拉沃尔杯、戴维斯杯、
    WTA500 柏林站都会提它，所以和「硬地」一样**全局**换，不靠每条片子改文案。
    照 硬地→硬帝 那套：喂给合成器的是「**伯林**」（伯只读 bó），
    屏幕上仍然是「柏林」；**两边字数一样**，字幕时间轴照旧成立。
    ⚠️ 只换「柏林」两个字，不碰单独的「柏」——松柏、柏树那儿它就该读 bǎi。

    ### 2026-09-27 起：换字全部收进一张表（`video/pronounce.py`）

    账号所有者：「**配音 tts 里的多音字最好在生成语音时候替换成同音的字**」。
    上面四条原样搬进 `pronounce.HOMOPHONES`（顺序不变），又加了全库普查、逐条
    声学比对量出来「原句读错、换字读对」的十一条（鲁塞 布塞 往回数 空出 空着
    空在 四中三 拆开重做 数十九 长回合 次长时间）。每条带证据、带不许动的上下文，
    字数 1:1 由 `pronounce.apply` 每次替换时查。**这儿仍是唯一入口**。
    """
    return _apply_homophones(readable(text))


def token_spans(text: str, tokens: Sequence[str]) -> list[tuple[int, int, str]]:
    """每个 token 在原文里的 `[起, 止)`。

    ⚠️ **位置要 `find`，不能靠累加长度。** 边界事件里不含标点（122 个字的旁白
    只有 109 条事件），累加会越往后偏得越多——字幕那条线为这个坑单独写过一条判据。
    """
    out: list[tuple[int, int, str]] = []
    cursor = 0
    for tok in tokens:
        at = text.find(tok, cursor)
        if at < 0:                      # 合成器报了原文里没有的串，跳过不猜
            continue
        out.append((at, at + len(tok), tok))
        cursor = at + len(tok)
    return out


def all_single_char_segments(
    segments: Sequence[tuple[int, str, Sequence[str]]],
) -> list[str]:
    """整段每个 token 都是一个字——切词器完全没拿到上下文，读音风险最高。

    ## 为什么只剩这一条

    `word_split_report` 只保护**人名**（出处是 spec 的 `cover.matchup`）。
    2026-08-04 王欣瑜那条片子手工扫了一遍 `｜`，抓出 6 处切错的，**一个人名
    都没有**，全是术语和动词（`二 ｜ 发`、`接发 ｜ 球`、`连 ｜ 丢四局`、
    `三个 ｜ 破发 ｜ 点`、`没救 ｜ 下来`、`抢 ｜ 七 ｜ 输 ｜ 掉 ｜ 了`）——
    闸一声没吭。

    第一版补了两条判据，其中「**同词两切**」（这一段是一个词、那一段被切开，
    合成器自己的两次输出打架）看起来很漂亮，**而且不用维护词表**。
    ⚠️ **拿存量 15 条片子验了一遍，它不成立**：

        wong-gea       10 段报 7 处   两 ｜ 个 · 第一 ｜ 次 · 一 ｜ 比 ｜ 四 …
        zheng-lanlana  20 段报 7 处   资格 ｜ 赛 · 两 ｜ 年 · 加拿大 ｜ 站 …
        eala-svitolina 12 段报 5 处   追 ｜ 平 · 轮 ｜ 到 · 第一 ｜ 盘 …

    **报出来的几乎全是读音一个字都没变的**——`六比三` 切成 `六 ｜ 比 ｜ 三`
    照样念 liù bǐ sān。全套里真正有歧义的只有 `二 ｜ 发`（fā / fà）一处。
    **一条天天误报的检查等于没有检查**，所以撤掉，只留下面这条。

    真正要判「读音对不对」得拿**音素**，而词边界只给字符串——那条路在
    `tools/probe_azure_phoneme.py` 里探。在它有结论之前，剩下的靠人扫一眼
    那行 `｜`：**这是故意的**，做成硬闸的下场是有人为了让它变绿去改一句本来
    很好的台词（见 `_print_word_splits` 的 docstring）。

    Args:
        segments: `[(段序号, speakable 之后的原文, token 列表), …]`。

    Returns:
        给人看的中文句子，一段一条。
    """
    # 四个以下不算——一句「六比一。」本来就没有上下文可用，报出来是噪音。
    # 实测：存量 15 条片子、上百段，只有王欣瑜第 10 段「抢七输掉了」中招。
    return [
        f"第 {index + 1} 段整段都是单字：{' ｜ '.join(tokens)}"
        for index, _, tokens in segments
        if len(tokens) >= 4 and all(len(t) == 1 for t in tokens)
    ]


def word_split_report(
    text: str, marks: Sequence[dict], protect: Sequence[str],
) -> tuple[str, list[str], list[str]]:
    """把合成器自己报的切词摊开，并指出**跨过专名边界**的那几处。

    账号所有者 2026-08-03 提过一次「连在一起的词不要分开，本来分开的两个词
    不要连读在一起」，CLAUDE.md 记了做法——把 `voice_NN.words.json` 的 `text`
    用 `｜` 串起来打印，切错的地方一眼就看见。**但那是手工的**：要先渲一趟
    完整成片（六分钟、还多一个几十 MB 的 blob），再自己去翻 json。

    而 `mode=narration` 那道闸**本来就把每一段合成了一遍**，边界事件就在手上。
    所以这份报告是白捡的：一分半，不下源片，不写产物。

    三件事分开报，因为它们的可修性完全不同：

    | | 例子 | 怎么办 |
    |---|---|---|
    | **跨专名边界** | `佩古 ｜ 拉六 ｜ 比 ｜ 四` —— `拉六` 一半是名字一半是数字 | **改**：名字前后加逗号，或者动词后面加「了」把它撑开 |
    | 专名内部切开 | `布勃利 ｜ 克` | **不用改**：每个字的读音不变，只是重音偏，标点也插不进名字中间 |
    | 其余 | —— | 人自己扫一眼那行 `｜` |

    ⚠️ **判据是「有没有一个 token 骑在专名的边界上」，不是「专名是不是一个
    token」。** 后者会把上表第二行也报出来，而那一类改不了——**一条天天误报的
    检查等于没有检查**。

    ⚠️ **token 的位置要在原文里 `find`，不能靠累加长度。** 边界事件里不含标点
    （122 个字的旁白只有 109 条事件），累加会越往后偏得越多——字幕那条线为这个
    坑单独写过一条判据。

    Args:
        text: 真正喂给合成器的那份（`speakable()` 之后），不是屏幕上那份。
        marks: WordBoundary 事件，每条至少有 `text`。
        protect: 不许被切开的词，通常是这条片子里出现的中文人名。

    Returns:
        `(用 ｜ 串起来的 token 流, 跨边界的问题, 名字内部被切开的)`
    """
    tokens = [str(m.get("text", "")).strip() for m in marks]
    tokens = [t for t in tokens if t]
    line = " ｜ ".join(tokens)
    spans = token_spans(text, tokens)

    crossing: list[str] = []
    inside: list[str] = []
    for name in dict.fromkeys(n for n in protect if n and n in text):
        start = text.find(name)
        while start >= 0:
            end = start + len(name)
            covering = [s for s in spans if s[0] < end and s[1] > start]
            for a, b, tok in covering:
                if a < start or b > end:
                    extra = tok.replace(text[max(a, start):min(b, end)], "", 1)
                    crossing.append(
                        f"「{name}」被 `{tok}` 骑在边界上（多带了「{extra}」）")
            if len(covering) > 1 and all(
                    a >= start and b <= end for a, b, _ in covering):
                inside.append(
                    f"「{name}」被切成 {' ｜ '.join(t for _, _, t in covering)}"
                    "（读音不变，通常不用改）")
            start = text.find(name, end)
    return line, crossing, inside


def readable(text: str) -> str:
    """旁白照着念出来的样子——给字幕用，不给 TTS 用。

    字幕要和耳朵里听到的对上，所以比分同样写成「6比4」。但 `speakable` 里那些
    换字（硬地→硬帝、柏林→伯林……整张表在 `video/pronounce.py`）是**给合成器纠音**的，
    屏幕上必须还是「硬地」「柏林」。每一条换字都 1:1，两份字数一样，所以按字位
    算出来的时间轴对两边都成立（`_boundary_marks` 先在合成那份里找 token）。

    ⚠️ 「比」两边**不加空格**。原来写成「6 比 4」，烧上屏就是
    `7{\\fs68} 比 {\\fs78}5` 这种松松垮垮的一串——没有人把比分写成「7 比 5」，
    一眼就是机器味（medvedev-damm 那条已发成片就是这么印的）。TTS 读
    「7比5」和「7 比 5」一个样，空格只影响画面。
    """
    return re.sub(r"(?<!\d)(\d{1,3})\s*[-–—−]\s*(\d{1,3})(?!\d)", r"\1比\2", text)


# 一行字幕最多多宽。这个数是从**左右要空出多少**倒推的，不是拍出来的：
# 小红书/抖音在右边压着点赞收藏评论那一列（约屏宽 15%），字幕横过去就被盖住。
# 所以两边各留 150px，可用 780px；一个汉字实际 46.6px（见 _ASS_CJK_RATIO），
# 16 个字 746px，加描边 752px，正好待得住。**改字号或改边距，这个数要跟着算**，见
# test_一行字幕待在左右两条边栏之间。
_SUB_MAX = 16
_SUB_SOFT = 10
_SUB_HARD_BREAK = "。！？；…"
_SUB_SOFT_BREAK = "，、：,"
# 屏幕上的字幕**不写标点**，规矩和实现全站统一放在 video/subtitle_text.py
# （账号所有者：「以后字幕里的尽量不要用标点符号，可以切换下一页表达」，
# 后来又补「字幕要应用到全局里」）。这儿只留本产线自己的几个数。
# 比这还短的一行会一闪而过（时间轴给的最短是 0.4 秒），并到邻行去。
_SUB_MIN = 5
# 句内合并的门槛比它再宽一格：一边不超过 6 个字就并（「2018年，她登顶…」）。
# _SUB_MIN 管「短到读不到」，这个管「短到读起来是半截话」；跨句合并不吃这一档。
_SUB_MERGE_SHORT = 6
#: 一行窄到这个格数以下就算「孤屏」——读起来是半截话，不是一句短话。
#: 6.5 是量出来的：全库 5991 行里 ≤6.5 格的同句片段 688 行，而它们的长相很齐
#: （「6比2」「世界第39」「兑现两个」这种两三个字到六个字的尾巴）；再往上放到
#: 8 格就会把「他叫了医疗暂停」这类**说得完整的短句**也判成罪。
#: ⚠️ 只用来给分行**排序**（`subtitle_lines` 的代价函数）和 dry-run 报数，
#: 不做硬闸——一句话的落点本来就常常是短的。
_SUB_LONELY = 6.5


_DIGIT = {"〇": "0", "零": "0", "一": "1", "二": "2", "三": "3", "四": "4",
          "五": "5", "六": "6", "七": "7", "八": "8", "九": "9"}
_NUM_CHARS = set(_DIGIT) | {"十", "百", "千", "两"}
# 数字后面跟着这些字，说明它是在数东西，屏幕上写成阿拉伯数字更好读。
#
# **「天」是后加的**：字幕里同一句会同时出现「8月2日」和「三天前」，
# 一半阿拉伯一半汉字，账号所有者一眼看出来（「文案里的数字都用阿拉伯数字」）。
# 「一天」不受影响——`一` 有单独的放行规则（「唯一一次」「一场首轮」那条），
# 「有一天」「一天到晚」照旧不转。
# **「号」和「点」少一个，日期就会写成半中半洋。** 2026-08-02 那条片子的
# 收尾字幕印的是「北京时间8月三号零点」——「八月」换成了数字，「三号」没换，
# 开场那句同样是「8月二号凌晨三点50分」。都出现在这条片子最要紧的两句上
# （开球时刻和决赛时刻），而它**不报错**：转换成功了，只是转了一半。
# 「点」不会误伤：「破发点」「赛点」里的「点」前面不是数字；「一点」「两点」
# 落在裸「一/两」那条豁免上。「号」顺带把「三号种子」也变成「3号种子」，那是对的。
# **「次」也是量词，漏了它就同一行里两种写法。** 2026-08-04 抽帧看见
# 「前5局又破了三次 4比1」——三个数都是在数数，「局」和「比」转了，「次」没转。
# 和上面「北京时间8月三号零点」是同一个毛病：转换成功了，只是转了一半。
# 拿存量 314 条语料验过，11 处全是真的数数（4次拿到破发 / 5次平分 / 3次都是
# 亚军 / 6次都没保住 / 交手3次），「一次」「两次」落在裸「一/两」那条豁免上，
# 「唯一一次」落在「多字裸串不读成一个数」那条上，「依次」「其次」「层次」
# 前面不是数字。
# ⚠️ **只补「次」，别顺手补「分」「发」「强」「成」**——同一轮扫出来的那几个
# 必须不转：「三分之一」会变成「3分之一」，而「一发」「二发」「四强」是术语
# 不是数数。「十七分」本来就转，走的是「含十百千」那条，不靠这张表。
# ⚠️ **「条」是 2026-09-16 补的**：账号所有者「给用户看的文案里的数字不要用
# 汉字」那一轮，字幕里还剩「三条标准」没换。量过，全库只动 4 段，全是
# 「3 条标准／3 条里程碑／3 条判例／3 条线」这类真数量词；**「第一条」是序数**，
# 由上面 `before == "第"` 那条挡着，照旧留中文。「一条」「两条」走裸
# 「一/两」的豁免，也不受影响。
_NUM_UNITS = "年月日天岁个位局盘场记座枚块届轮周号点次条"
_STRUCTURED = set("十百千")


def _num_value(run: str) -> str | None:
    """把「三十六」「四百六十九」这类读成数字。读不出来返回 None。"""
    total = part = 0
    seen = False
    for ch in run:
        if ch in _DIGIT:
            part = int(_DIGIT[ch]); seen = True
        elif ch == "两":
            part = 2; seen = True
        elif ch in ("十", "百", "千"):
            scale = {"十": 10, "百": 100, "千": 1000}[ch]
            total += (part or 1) * scale
            part = 0; seen = True
        else:
            return None
    return str(total + part) if seen else None


# 「点」后面跟着的东西：这几个字一出现，前面那个「N点M」就是**钟点或成语**，
# 不是小数。逐条都是从语料里挖出来的，不是想出来的：
#   分 —— 「晚上九点零六分」（special-exempt）「下午两点零五分」（longest-match）
#   刻 —— 「下午两点一刻开打」（heat-rule）
#   点 —— 「然后一点一点」（三条采访的中文行）——不挡的话它变成「1.1点」
#   半/钟 —— 「八点半」「三点钟方向」，这两个今天在语料里够不着，防的是以后
# ⚠️ 代价认领过：`weeks-at-no1` 的「零点八分」是**真小数**（0.8 个积分），
# 被「分」这一刀一起挡掉了，屏幕上仍是中文。分辨它和「九点零六分」要靠上下文
# （前面有没有「晚上／凌晨」），而那是个会误判的判据——**把钟点渲成小数是
# 屏幕上的错字，把小数留成中文只是维持现状**，两边不对等，所以取窄的那一刀。
# 那条片子已发不重渲，这一刀对它没有回归。
_DECIMAL_STOP = "分半刻钟点"

# 「数字是修辞、不是计数」的固定词：里面的十/百/千是成语的骨头，换成阿拉伯
# 数字就成了错字——「千真万确」被 `one()` 里 `_STRUCTURED` 那一刀换成
# 「1000真万确」，2026-10-24 戈芬那条（goffin-retirement-2026）渲完抽帧才
# 看见（第 19 段末句，配音读的是对的，只有字幕错，听审过≠字幕过）。
#
# ⚠️ **判据是「一张词表＋位置覆盖」，不是放宽正则。** 分辨「千真万确」的千
# 和「一千六百人」的千，靠上下文是个会误判的判据（和 `_DECIMAL_STOP` 上面
# 那段「钟点 vs 小数」同一个教训）；而「凡千/百后面不跟量词就不转」会把
# 「三千米」「五百强」这类真数放掉。所以取最窄的那一刀：词表里的词逐个
# 都是成语、固定说法或专名，里面的数**永远**不是计数；新撞上一个再往表里
# 加一个，和 `_TYPO_SAFE`、这文件里「一号种」「百分点」那几个卡死形状的
# 挡法同一路数。判据 `test_成语里的千百十是修辞不是数` 两头都钉。
_FIGURATIVE_NUMERAL_WORDS = (
    "千真万确", "千辛万苦", "千军万马", "千钧一发", "千变万化", "千言万语",
    "千山万水", "千家万户", "千方百计", "千载难逢", "千锤百炼", "千头万绪",
    "千丝万缕", "千篇一律", "千奇百怪", "千疮百孔", "千难万险", "千千万万",
    "百发百中", "百战百胜", "百依百顺", "百思不得其解", "百孔千疮",
    "十全十美", "十拿九稳", "十万火急", "万无一失", "万水千山", "万紫千红",
    # 不是成语，是术语，同一个道理：「抢十」的十是赛制名，「抢七」本来就不转
    # （裸「七」不在 `_STRUCTURED` 里），「抢十」却被换成「抢10」；后面紧跟比分时
    # 更糟，「抢十五比零」渲成了「抢105比0」（2026-10-27 venus-why-not-retire-2026
    # 渲完抽帧才看见）。判据 `test_抢十是赛制名不是数`。
    "抢十",
    # Thousand Oaks is Liu's hometown: 千 is part of a proper place name,
    # not a standalone count. Keep the same narrow position-based protection.
    "千橡市",
)


def _figurative_word_covers(text: str, pos: int) -> bool:
    """`pos` 这个字落没落进上表某个固定词的范围里。

    要查「覆盖」而不是「从 pos 开始」：「万水千山」里要挡的是第三个字那个
    「千」，它不是词的开头；「千方百计」里第二个要挡的是「百」。所以对每
    个词都看一遍它所有能盖住 pos 的起点。
    """
    for word in _FIGURATIVE_NUMERAL_WORDS:
        for start in range(max(0, pos - len(word) + 1), pos + 1):
            if text.startswith(word, start):
                return True
    return False


def _decimal_value(run: str) -> str | None:
    """「二十一点六」→ 21.6。读不出来返回 None。

    小数部分在中文里是**逐字读**的（二十一点六 / 五十八点五 / 零点一），所以它
    只能由单个数字字符组成。**一旦出现十/百/千，那就不是小数**——「两点十五」
    「九点五十」「零点三十五分」全是钟点，语料里 42 处这个形状一个小数都没有。

    ⚠️ 下面那句 `tail` 只认 `_DIGIT` 的判断，**在通用那条路上是冗余的**——
    那边的正则已经把小数部分限死成 `[_DIGIT]+`，拆掉它测试照样绿（验过）。
    它真正管着的是**百分比那条路**：那儿的字符类是 `[_NUM_CHARS点]+`，
    「百分之两点十五」这种能走到这儿。今天语料里没有这种输入，所以这一条
    **反向验证不出来**——按 CLAUDE.md 那条，验不出来的守卫不许写成「验过了」。
    """
    if run.count("点") != 1:
        return None
    head, tail = run.split("点")
    whole = _num_value(head)
    if whole is None or not tail:
        return None
    if any(ch not in _DIGIT for ch in tail):
        return None
    return f"{whole}.{''.join(_DIGIT[c] for c in tail)}"


def arabic_numerals(text: str) -> str:
    """屏幕上的数字用阿拉伯数字——但只在它真的是个数字的时候。

    旁白里写「二〇二六」「六比四」是**给合成器定读法**的，那份不能动；
    这一步只改**显示出来的那一份**，所以放在切完行、算完时间轴之后。

    分寸都是怕改错才留的：

    - 「唯一一次」里连着两个「一」，按数字读就成了「唯 11 次」。所以裸的
      「一」「两」一律不碰，多字的串也必须含十/百/千或是四位年份才认
    - 「第二盘」「第三轮」「第一次」这类序数保持中文——「第 2 盘」读着别扭；
      但「世界第四」要写成「世界第 4」，那是个排名

      ⚠️ **而「排名」这一档目前只认「世界第N」这一个说法。** 2026-09-16
      `wuhan-alternate` 撞上：封面大标题手写的是「替补第 7」，而它正下方由这里
      转出来的字幕是「替补第七」——**同一屏、同一个数、两种写法**。
      「替补第七」和「世界第四」是同一类（名次），可它不以「世界」打头，
      于是落进了上面那条序数的口子里。
      ⚠️ 这个缺口**只有渲完抽帧看画面才看得见**：`check_explainer_landed`
      查的是文案文件，那几份手写的已经是阿拉伯数字，闸一路绿。
      没有顺手改，是因为这里是两条产线共用的函数，放宽它会动到存量字幕
      （CLAUDE.md「判据宁可窄，不可宽」＋「顺手发现的无关问题别在时效任务里展开修」）。
      真要补，判据是**能分开「第七座城市」（序数，留）和「替补第七」（名次，转）**，
      而那要一张「名次前缀」的表，不是放宽正则。
    - 「七十万英镑」在「万」处收住，不然会变成 700000
    """
    def percent(m: re.Match) -> str:
        run = m.group(1)
        if run == "百":
            value = "100"
        else:
            # ⚠️ 先试小数：「百分之五十八点五」的 run 是「五十八点五」。不试的话
            # `_num_value` 在「点」上返回 None，而**上面那条正则的字符类里没有
            # 「点」时它压根匹配不到小数部分**——屏幕上出来的是「58%点五」，
            # 一个没人读得出来的东西（这条片子第一版就是这么渲的）。
            value = _decimal_value(run) or _num_value(run)
        return f"{value}%" if value is not None else m.group(0)

    # 百分比：百分之六十四 → 64%，百分之百 → 100%。
    #
    # **这一步必须排在最前面**，否则「百分之」里那个「百」会被后面两轮当成数字：
    # 通用那一轮把「百分之百」换成「100分之100」，屏幕上是一句不通的话
    # （`swiatek-arango` 第 10 条字幕就是这么出去的，渲完抽帧才看见）。
    # 「百分之六十四比百分之五十」这种还会被比分那一轮从中间劈开，更乱。
    #
    # ⚠️ **只认「百分之」**，不认「千分之」「万分之」——这条线上不会出现，
    # 而判据宁可窄不可宽。
    #
    # ⚠️ 「百分点」没有「之」，进不了这一条，走的是下面 `one()` 那一轮——
    # 而「百」命中那里的 `_STRUCTURED`，换出来是「100分点」。
    #
    # ⚠️⚠️ 这里原来写着「量过：全仓库三处全在注解和小红书正文里，一处都没进
    # `narration`」，据此判定它是个**没被触发过的坑**。**那个量过期了**：
    # `tiafoe-nakashima-cincinnati-2026-sf` 的第 10 段旁白就写着「比对手高出
    # 十五个百分点」，那条片子的字幕**已经带着「15个100分点」发出去了**
    # （已发不重渲）；`chwalinska-townsend-us-open-2026-r1` 渲完抽帧又撞了一次，
    # 第 50 秒印着「22个100分点」。带数字的注释会过期，而它过期的时候不吭声。
    #
    # 现在「百分点」在 `one()` 里单独挡掉了，判据
    # `test_百分点是一个词不是数` 钉着它。
    #
    # ⚠️ 这不是可选的美化：CLAUDE.md 2026-08-16 起要求旁白一律写「百分之 N」
    # 不写「几成几」，所以从那天起**每一条带百分比的 spec 都会走到这儿**。
    text = re.sub(rf"百分之([{''.join(_NUM_CHARS)}点]+)", percent, text)

    # 轮次：四分之一决赛 → 1/4决赛、八分之一决赛 → 1/8决赛。
    #
    # 旁白给合成器写「四分之一决赛」，屏幕上要的是轮次的正式写法「1/4决赛」
    # （CLAUDE.md「轮次写 1/8决赛 / 1/4决赛」＋「给人看的字一律阿拉伯数字」）。
    # 不单独接的话，下面几轮对裸的「四」「一」都不动，屏幕上原样印出「四分之一决赛」
    # ——2026-09-26 `bu-majchrzak-hangzhou-2026-r2` 渲完抽帧（第 120 秒）才看见。
    # ⚠️ 只认后面紧跟「决赛」的这几个分母，别的「X分之一」一律不碰，判据宁可窄。
    text = re.sub(
        r"(二|四|八|十六|三十二|六十四)分之一决赛",
        lambda m: f"1/{ {'二': 2, '四': 4, '八': 8, '十六': 16, '三十二': 32, '六十四': 64}[m.group(1)] }决赛",
        text,
    )

    def year_of(run: str) -> str:
        return "".join(_DIGIT[c] for c in run)

    # 四位年份：一九八九、二〇二四。它们不含十/百/千，要另外认。
    #
    # ⚠️⚠️ **两条判据，缺第二条就会半中半洋。** 原来只有第一条（后面跟着
    # 年／赛季／届），于是「二〇二五**到**二〇二七年」里只有后一个换得掉，
    # 屏幕上是 `二〇二五到2027年`；「二〇二四**和**二〇二五两届」两个都换不掉。
    # 2026-09-16 `finals-venues` 渲完抽帧才看见前一种。
    #
    # 第二条按 **`〇`** 认：中文里 `〇` 只在逐位写数（年份、编号）时出现，
    # 「一〇一」这种三位的进不来（要满四位），所以这一条窄得很。
    # 不含 `〇` 又没跟着年的（「一九八九」裸写）照旧不碰——判据宁可窄不可宽。
    text = re.sub(
        rf"([{''.join(_DIGIT)}]{{4}})(?=年|赛季|届)|(?=[^〇]*〇)([{''.join(_DIGIT)}]{{4}})",
        lambda m: year_of(m.group(1) or m.group(2)),
        text,
    )

    def compound(m: re.Match) -> str:
        """`万`/`亿` 带零头的复合数：一万六千 → 16000、两万五千 → 25000。

        ⚠️⚠️ `万` 不在 `_NUM_CHARS` 里（下面那一轮**故意**在「万」处收住，
        否则「七十万英镑」会变成 700000），所以通用那一轮只匹配得到后半截
        「六千」，换出来是 **「一万6000人」**——半个中文半个阿拉伯。
        2026-09-16 `finals-venues` 渲完抽帧才看见；同一轮扫出仓库里另有四处
        会撞上它，**不是这一条片子的特例**。

        ⚠️ **只认「万/亿 后面还有零头」这一种**：`七十万英镑`、`一千六百万美元`
        的零头是空的，匹配不上，照旧由下面那一轮换成 `70万` / `1600万`
        ——那两个已经是阿拉伯数字了，不用动。
        """
        head, unit, tail = m.group(1), m.group(2), m.group(3)
        base = _num_value(head)
        rest = _num_value(tail)
        if base is None or rest is None:
            return m.group(0)
        scale = 10_000 if unit == "万" else 100_000_000
        return str(int(base) * scale + int(rest))

    text = re.sub(
        rf"([{''.join(_NUM_CHARS)}]+)([万亿])([{''.join(_NUM_CHARS)}]+)", compound, text
    )

    # 小数：二十一点六秒 → 21.6秒、每小时一点三公里 → 1.3公里、三十点一以上 → 30.1以上。
    #
    # **排在这儿**：要在比分和 `one()` 之前——`one()` 把「点」当量词
    # （「凌晨三点」→「3点」是对的），轮到它的时候「二十一点六秒」已经塌成
    # 「21点六秒」了，再也拼不回来。
    #
    # ⚠️ 后顾断言里 `_NUM_CHARS` 那一半**不是冗余，是防回溯的**。第一版只写了
    # `(?![_DECIMAL_STOP])`，而 `[DIGIT]+` 会**退一格再试**：「九点零六分」先拿
    # 「零六」撞上「分」被拒，退成「零」，后面是「六」不在禁表里——于是当场匹配，
    # 渲出来是「9.0六分」。「凌晨两点五十五」同样塌成「2.515」、「十一点四十」
    # 塌成「11.410」。**四个钟点全在语料里，而它们一个字都不报错。**
    # 把数字字符也列进禁表，退一格那条路就堵死了：小数后面只能跟非数字。
    #
    # ⚠️ 两道闸各挡一类，缺一类就漏一类（两个方向都反向验证过，数是量出来的）：
    #   拆掉 `_DECIMAL_STOP` → 「一点一点」变成「1.1点」、「两点一刻」变成
    #     「2.1刻」、「九点零六分」变成「9.06分」
    #   拆掉上面那半个防回溯的 → 「凌晨两点五十五」变成「2.515」、
    #     「十一点四十」变成「11.410」、「九点零六分」变成「9.0六分」
    text = re.sub(
        rf"([{''.join(_NUM_CHARS)}]+点[{''.join(_DIGIT)}]+)"
        rf"(?![{_DECIMAL_STOP}{''.join(_NUM_CHARS)}])",
        lambda m: _decimal_value(m.group(1)) or m.group(0),
        text,
    )
    # 比分照数字写：六比四 → 6比4。
    # **`(?<!抢)` 不能省。** 「抢七」是个术语不是数字，而它后面常常紧跟比分：
    # 「抢七七比九」里贪婪的 `[NUM]+` 会把两个「七」一起吃掉，输出「抢7比9」——
    # 「抢七」塌成「抢」，屏幕上成了一个错字。加上这个后顾断言之后，第一个
    # 「七」不参与匹配，得到「抢七7比9」。
    # 单独的「抢七」本来就不受影响（`one()` 那一轮看见后面不是量词就不动它），
    # 所以这个 bug 只在**紧跟比分**时出现——踩到之前它一直是隐形的。
    text = re.sub(
        rf"(?<!抢)([{''.join(_NUM_CHARS)}]+)比([{''.join(_NUM_CHARS)}]+)",
        lambda m: f"{_num_value(m.group(1)) or m.group(1)}比"
                  f"{_num_value(m.group(2)) or m.group(2)}",
        text,
    )

    def one(m: re.Match) -> str:
        run, nxt = m.group(1), m.group(2) or ""
        before = text[m.start() - 1] if m.start() else ""
        value = _num_value(run)
        if value is None:
            return m.group(0)
        if _figurative_word_covers(text, m.start()):
            # 固定词或专名里的十百千不作计数（「千真万确」「千橡市」），换成
            # 阿拉伯数字就是屏幕上的错字。词表与判据见 `_FIGURATIVE_NUMERAL_WORDS`。
            return m.group(0)
        if nxt == "几":
            # 「十几岁」「二十几场」是**约数**，不是数。按数字写出来是「10几岁」
            # ——屏幕上看着像个没写完的数，账号所有者反馈「有些字幕没有补全」，
            # 这是其中一处（jodar-fritz 第 16 条）。
            return m.group(0)
        if before == "第" and len(run) == 1:
            return m.group(0)          # 第一次 / 第二盘 / 第三轮，序数留中文
        if run == "百" and nxt == "分" and text[m.end():m.end() + 1] == "点":
            # 「百分点」是一个词，不是数。不挡的话「百」命中下面那条
            # `_STRUCTURED`（含十/百/千）被换成 100，屏幕上是「22个100分点」。
            # 卡死在「百分点」三个字上，和上面「一号种」那条同一个形状——
            # 裸的「百」在别处照旧换（「一百三十九公里」不受影响）。
            return m.group(0)
        if set(run) & _STRUCTURED:
            return value + nxt         # 十九、三十六、四百六十九
        if other_half_is_arabic(text, m.start(), m.end(), run, nxt):
            return value + nxt         # 两小时四十分钟 → 2小时40分钟（见 numeral_halves）
        if len(run) > 1:
            # **裸数字连成一串，不读成一个数。** 中文里除了年份没人这么写，
            # 而年份那一轮在上面已经单独处理过了。
            #
            # 这一条是 docstring 第一段（「多字的串也必须含十/百/千」）一直
            # 缺的那半个实现，代价是**一个字被吃掉**：「生涯唯一一个巡回赛
            # 决赛」里的「一一」被 `_num_value` 读成 1，配上后面的「个」就成了
            # 「生涯唯1个」——正好是那条规矩举的「唯一一次」的例子，只是量词
            # 换了一个字就漏了过去。已经发出去的 eala-pegula 第 12 条字幕就是
            # 这个样子。
            return m.group(0)
        if run == "一" and nxt == "号" and text[m.end():m.end() + 1] == "种":
            # 「一号种子」要和同一条片子里的「7号种子」「3号种子」写成一路。
            # 半中半洋是这个仓库记过的老毛病（「北京时间8月三号零点」）。
            # 卡死在「一号种」三个字上，是为了不误伤「统一号召」这类词——
            # 裸的「一」在别处一律不碰，见下一条。
            return value + nxt
        if run in ("一", "两"):
            return m.group(0)          # 一场首轮、两盘，都不是在数数
        if nxt and nxt in _NUM_UNITS:
            return value + nxt         # 二月、五个、九记、七座
        return m.group(0)

    text = re.sub(rf"([{''.join(_NUM_CHARS)}]+)(.?)", one, text)
    # 排名是数字：世界第四 → 世界第 4。
    return re.sub(
        rf"(世界第)([{''.join(_NUM_CHARS)}]+)",
        lambda m: m.group(1) + (_num_value(m.group(2)) or m.group(2)), text,
    )


def _sub_width(text: str) -> float:
    """一行有多宽，单位是「一个汉字」。

    西文和数字窄一些，但**没有窄一半**：同字号下步进量出来是 0.59 个汉字，
    而数字还被单独放大到 78/68，所以实际是 0.68。原来按 0.5 算，「2026年4月30日」
    这种一行就会比估计的宽出小半个字。
    """
    latin = _ASS_LATIN_ADVANCE * _ASS_NUM_SIZE / _ASS_SIZE
    return sum(latin if ord(ch) < 0x2E80 else 1.0 for ch in text)


# 在这些字**之后**断开，读起来是顺的；在这些字**之前**断开也是顺的。
# 这两串是拿来兜底的：一句话里一个标点都没有、又长到必须切的时候，
# 靠它们找一个像词语边界的地方，别把「打进」「单打」「大满贯」从中间劈开。
# 和、与不在里面：一行以连词收尾，等于把话吊在半空。
_SUB_AFTER = "的了着过们是在有到后前上下里外位家员者岁军"
_SUB_BEFORE = "但而又也都就还所因然现那这其第把被让给从对向为以并却更最"
# 量词只在跟着数目字时才算边界（「两盘｜击败…」「首轮｜…」「第三局｜…」）。
# ⚠️ **不能直接进 _SUB_AFTER**：无条件加分会把「三个盘点」从「盘」后劈开
# （「…三个盘｜点之后…」），比它要修的毛病更糟。数目字这一个前提就把
# 「盘点」「局点」「轮到」全挡在外面——那几个词的「盘/局/轮」前面从来不是数。
_SUB_AFTER_MEASURE = "盘局轮"
_SUB_MEASURE_NUMERAL = "0123456789〇零一二三四五六七八九十两首次第"
# 有边界可断时，允许把行切得短一些（6 格）；纯属数字数切的，还是要够满。
_SUB_MIN_AT_BOUNDARY = 6


def _break_bonus(text: str, i: int) -> int:
    """在 i 处断开像不像一个词语边界。-1＝绝对不能断。"""
    before, after = text[i - 1], text[i]
    if before.isspace() or after.isspace():
        return 2  # 空格两边总是安全的：「赢得 ATP／单打冠军」
    if before.isalnum() and ord(before) < 0x2E80 \
            and after.isalnum() and ord(after) < 0x2E80:
        return -1  # 西文／数字串中间不能断，「ATP」不该变成「AT／P」
    bonus = int(before in _SUB_AFTER) + int(after in _SUB_BEFORE)
    if (before in _SUB_AFTER_MEASURE and i >= 2
            and text[i - 2] in _SUB_MEASURE_NUMERAL):
        bonus += 1
    return bonus


def _sub_display(chunk: str) -> str:
    """原文的一段 → 屏幕上真正画出来的那一行。

    先换阿拉伯数字（宽度会变），再去标点——顺序不能反。去标点那一步全站
    共用，见 `video/subtitle_text.py`。

    算宽度和最后取字**必须用同一份**，否则宽度判断和实际画出来的对不上，
    正是「一百→100 顶出一行」那次的翻版。
    """
    return drop_punctuation(arabic_numerals(chunk))


def _sub_len(chunk: str) -> int:
    """这一段在屏幕上有几个字（去标点之后）。"""
    return len(_sub_display(chunk))


def _best_break(text: str) -> int:
    """一句没有标点的长句该在哪儿断。返回断点字位。

    先看有没有像词语边界的地方（哪怕切出来的上一行短一点），没有才退回
    「装满为止」。反过来做过一版——先装满、边界只加一点分——切出来的是
    「代表亚洲国家的男子球员唯一一次打进大／满贯单打决赛」。

    ⚠️ **断完剩不到 _SUB_MIN 个字的候选要罚一档**：那半截会独占一屏一闪而过。
    zheng-burel 那条就是这么切出「正赛首轮两盘击败当届温网冠军｜莱巴金娜」的
    ——「军」在 _SUB_AFTER 里，边界分压过了一切，四个字的人名孤成一行只停
    1 秒。罚 95 分＝**降不满一个边界档**：别的词语边界（这条里是「两盘｜」）
    能赢过它，而它仍然赢过硬切——只剩它一个边界时，孤行好过把词劈开
    （「…温网冠｜军莱巴金娜」比孤行的人名更糟）。

    ⚠️⚠️ **`+ i` 别换成「越均分越好」——2026-08-31 试过，当场把词劈开。**
    看着很有道理：`+ i` 是贪心塞满，同档里永远挑最靠右的断点，于是尾巴被挤成
    两三个字（「本西奇熬了3小时24分钟才拿下 ｜ 汤森德」）。换成一个 [0,90] 的
    均分项之后，全库孤屏从 69 再降到 59（多消掉 10 处），代价是**四条把词劈开**（全库量的，
    不是挑的）：

        贝莱克一路稳扎稳打建 ｜ 立起5比1的领先    「建立」
        本西奇熬了3小时20 ｜ 四分钟才拿下汤森德   「二十四分钟」劈成 20 和四
        首盘她一度让汤森德打 ｜ 出5比2的领先      「打出」
        一记救球让整个蒙特利 ｜ 尔一起站了起来    「蒙特利尔」

    根子是**这几个分数是一个调好的平衡，均分项的量级把它打破了**：孤行罚分
    −95 会把 `bonus=1` 的候选从 100 拉到 5，此时它和 `bonus=0` 的候选只差
    5 分——而 `+ i` 最多 20（宽度上限 16 格，中文一字一格）、恰好跨不过一个
    边界档；90 分的均分项跨得过去。

    **孤行好过把词劈开**（docstring 开头那条，是反过来做过一版才定下来的），
    所以那笔账是亏的：10 处孤屏换 4 处劈词。⚠️ 那次改动**只拿四个例子对比过
    就合并了**，四条劈词一条都不在那四个里——真正抓到它的是事后全库跑一遍
    before/after。所以要动这个分数，先跑这两条：
    `test_断点不许让非词边界赢过词边界`（钉这条平衡本身）和
    `test_断行的硬切不许悄悄挪位置`（把那次手工全库 diff 变成机器做的）。
    """
    best, best_score = 0, -1e9
    for i in range(1, len(text)):
        width = _sub_width(text[:i])
        if width > _SUB_MAX:
            break
        bonus = _break_bonus(text, i)
        if bonus <= 0 and width < _SUB_SOFT:
            continue
        if width < _SUB_MIN_AT_BOUNDARY:
            continue
        score = bonus * 100 + i
        if _sub_len(text[i:]) < _SUB_MIN:
            score -= 95
        if score > best_score:
            best, best_score = i, score
    return best or min(len(text) - 1, _SUB_MAX)


def _clause_spans(text: str) -> list[tuple[int, int]]:
    """按标点切子句，标点跟在自己那一句后面。

    破折号占两个字，整体留在上一行——「他自己形／容是勉强撑着」就是从这儿
    来的：把「——」当成普通字符跳过，这一句里就一个可断的地方都没有了。
    """
    clauses: list[tuple[int, int]] = []
    start = i = 0
    while i < len(text):
        if text[i:i + 2] == "——":
            i += 2
            clauses.append((start, i))
            start = i
            continue
        if text[i] in _SUB_HARD_BREAK or text[i] in _SUB_SOFT_BREAK:
            clauses.append((start, i + 1))
            start = i + 1
        i += 1
    if start < len(text):
        clauses.append((start, len(text)))
    return clauses


def crosses_hard_break(text: str, prev_end: int, nxt_start: int) -> bool:
    """上一行的末尾到下一行的开头之间，隔着句号那一档的硬断吗。

    `subtitle_lines` 拿它决定「能不能跨句合并」，dry-run 的孤屏报告拿它分
    「同一句被切成半截话」（要报）和「一句短话独占一屏」（不报，那是落点）。
    **写两处必分叉**，而分叉的样子是「报出来的和实际切出来的不是同一批」。
    """
    return any(ch in _SUB_HARD_BREAK
               for ch in text[max(prev_end - 1, 0):nxt_start])


def overwide_clauses(text: str) -> list[str]:
    """两个标点之间宽过一行字幕（_SUB_MAX 格）的子句——写稿时的软提醒。

    这类子句装不进一行，只能靠 `_best_break` 从词语边界硬切；边界找得再好也
    比在标点处断开差一截。dry-run 拿它提醒写旁白的人（和给模型写旁白的
    prompt 同一个口径：两个标点之间 ≤16 字），**只报不拦**——硬切是兜底，
    不是错误，做成硬闸会把一批已发的好 spec 挡在门外。
    """
    return [
        text[a:b]
        for a, b in _clause_spans(text)
        if _sub_width(_sub_display(text[a:b])) > _SUB_MAX
    ]


def subtitle_lines(text: str) -> list[tuple[int, int, str]]:
    """把一段旁白切成一行行字幕，并记下每行在原文里的起止字位。

    先按标点切成子句，再把子句拼成不超宽的行——**断点优先落在标点上**。
    早先的版本是数满 18 个字就一刀切下去，切出来的是「代表亚洲国家打／进大满贯」
    「赢得 ATP 单／打冠军」：字数是对的，词被劈成了两半，读起来磕一下。

    字位要留着：时间轴是按「念到第几个字」算出来的，切完就丢掉位置的话，
    只能按行数平均分时间，长句短句都占一样久，字幕就会和声音脱开。
    """
    # 1) 按标点切子句（见 _clause_spans——它还有第二个消费者 overwide_clauses，
    #    写两处必分叉）。
    clauses = _clause_spans(text)

    # 2) 超宽的子句自己再断，断在像词语边界的地方。
    #    宽度要按**真正画出来的那份**算，也就是换成阿拉伯数字、去掉标点之后的。
    #    汉字数字大多换完更窄，但「一百」两格换成「100」是 2.03 格——正好把
    #    一行顶出边。
    def shown_width(a: int, b: int) -> float:
        return _sub_width(_sub_display(text[a:b]))

    pieces: list[tuple[int, int]] = []
    for a, b in clauses:
        while shown_width(a, b) > _SUB_MAX:
            cut = a + _best_break(text[a:b])
            if cut <= a:
                break
            pieces.append((a, cut))
            a = cut
        if a < b:
            pieces.append((a, b))

    # 3) 一个子句就是一行——**不再把两个子句拼进同一行**。
    #    原来是「能装下就接着装」，于是「先看一眼签表。这是澳网女单签表的」
    #    这种句号夹在中间的行到处都是。停顿改由换页表达，句号就没地方待了。
    #
    #    唯一还合并的情形：短到会一闪而过的那种（「WC」「签表里」两三个字，
    #    时间轴最短只给 0.4 秒）。往后并一行，中间用空格——空格不是标点。
    #
    # ⚠️ **但绝不跨句号合并。** 上面那句「句号夹在中间的行到处都是」正是要防的
    #    东西，而这里原来只看「够不够短、装不装得下」，**根本不看隔开它们的是
    #    句号还是逗号**——于是「流程是这样的。本周三、周四」并成一行，
    #    「确认接受。没打这个电话」并成一行：**两句不同的话挤在同一屏**。
    #    账号所有者 2026-08-03：「字幕也要保持断句的完整性，不要多也不要少。」
    #
    #    句内（逗号、顿号）合并是好的——空格把停顿显出来，读起来仍是一句话；
    #    跨句合并是坏的，因为读者会把两件事读成一件。
    def _crosses_sentence(prev_end: int, nxt_start: int) -> bool:
        return crosses_hard_break(text, prev_end, nxt_start)

    # 唯一的例外：那一片短到**独自成行也读不到**（少于 3 个字，正是
    # `test_字幕里不写标点` 那条守卫的地板，时间轴最短只给 0.4 秒）。
    # 两条规矩真打架时让地板赢——「WC」「不打」「球员」这种两字句独占一屏会闪，
    # 比和邻句共一行更糟。而「而那时候」这种 4 个字的**句首片段**不在例外里，
    # 它正是账号所有者指出的那种「多了」：读者会看到半句话。
    _MERGE_ACROSS_SENTENCE_MAX = 2

    # 3a) 顿号连的是**并列项**（「6比1、7比5」「周三、周四」），拆成两行等于把
    #     一组东西砍成两半——zheng-burel 那条就是「郑钦文6比1｜7比5击败布雷尔」
    #     各闪一屏。装得下就先拼回去，**先于**下面按长短的合并跑：让并列项
    #     自己成组，别被一个恰好更短的邻句抢走。（被 _best_break 再切过的片段
    #     末尾不是顿号，自然不进这一支。）
    merged: list[tuple[int, int]] = []
    for a, b in pieces:
        if (merged and text[merged[-1][1] - 1] == "、"
                and shown_width(merged[-1][0], b) <= _SUB_MAX):
            merged[-1] = (merged[-1][0], b)
        else:
            merged.append((a, b))
    pieces = merged

    # 3b) 句内的短句并进邻行。门槛 _SUB_MERGE_SHORT=6：原来只并「短到会一闪
    #     而过」的（< _SUB_MIN=5），于是「2018年，」这种 5 个字的半句仍然独占
    #     0.9 秒一屏——它不是读不到，是**读起来是半截话**。6 以下都值得并；
    #     跨句合并照旧只认 ≤2 的地板（账号所有者：「字幕也要保持断句的完整性，
    #     不要多也不要少」）。
    #
    # ⭐ 2026-08-31：合并从**从左往右的贪心**换成**整句一起挑最优**。
    #    贪心的毛病是它把短片段用在前面，让后面的尾巴没了伴：
    #
    #        对面的巴尔通科娃20岁 捷克人 ｜ 世界第39      14.0 + 4.4（贪心）
    #        对面的巴尔通科娃20岁 ｜ 捷克人 世界第39      10.0 + 8.4（最优）
    #
    #    两种分法用的是同一批合并规则，只是贪心第一步就把 `捷克人` 花掉了。
    #    全库量过：这么换消掉 49 处「前一行贴满、尾巴剩三个字」的孤屏。
    #
    # ⚠️ **搜索空间和贪心完全一样，只是不再先到先得**——「一个子句就是一行、
    #    合并是例外」那条没有松：一组里要么只有一个子句，要么组里有个短到该被
    #    并走的（同句 ≤6 字 / 跨句 ≤2 字）。DP 不许把两个正常长度的子句拼一行。
    def _group_ok(lo: int, hi: int) -> bool:
        """pieces[lo:hi] 能不能并成一行（宽度 + 上面那条合并规矩）。"""
        a, b = pieces[lo][0], pieces[hi - 1][1]
        if shown_width(a, b) > _SUB_MAX:
            return False
        if hi - lo == 1:
            return True
        # 逐个相邻对都要满足「其中一个短到该并走」，门槛按跨不跨句取
        for k in range(lo, hi - 1):
            left = _sub_len(text[pieces[k][0]:pieces[k][1]])
            right = _sub_len(text[pieces[k + 1][0]:pieces[k + 1][1]])
            limit = (_MERGE_ACROSS_SENTENCE_MAX
                     if _crosses_sentence(pieces[k][1], pieces[k + 1][0])
                     else _SUB_MERGE_SHORT)
            if min(left, right) > limit:
                return False
        return True

    # 代价：孤屏（≤ _SUB_LONELY 格）最贵，其次是不均衡。末行短不算孤屏——
    # 一句话的落点本来就常常是短的（「她能走多远？」「输在了这里」）。
    #
    # ⚠️ **空出来的那截要平方，线性的不行**。第一版写的是 `(_SUB_MAX - w)`，
    # 而它对任何分法的**总和都一样**（把一个片段从这行挪到那行，两行各自的
    # 空余一增一减，抵消掉了）——于是均衡项根本没参与决策，选中哪个分法全看
    # 遍历顺序先撞上谁：
    #
    #     [对面的巴尔通科娃20岁][捷克人 世界第39]   5.65 + 7.97 = 13.62
    #     [对面的巴尔通科娃20岁 捷克人][世界第39]   1.97 + 11.65 = 13.62  ← 一样
    #
    # 是反向验证抓到的：把孤屏代价调成 0 本该让判据红，结果它没红——因为那个
    # 4.35 格的尾巴恰好是末行、不算孤屏，两项代价里**没有一项**在区分这两种
    # 分法。平方之后同一对是 33.5 / 49.1，选的是真的更均衡的那个。
    # 归一化到 [0, 90]，比孤屏那 100 分低——**孤屏 > 均衡**的优先级不许被
    # 一行特别空的分法翻过来。
    def _cost(lo: int, hi: int, last: bool) -> float:
        w = shown_width(pieces[lo][0], pieces[hi - 1][1])
        lonely = 0.0 if (last or w > _SUB_LONELY) else 100.0
        slack = max(0.0, _SUB_MAX - w) / _SUB_MAX
        return lonely + 90.0 * slack * slack

    n_pieces = len(pieces)
    INF = float("inf")
    # best[i] = 从第 i 个片段起分行的最小代价；choice[i] = 那一步取到哪儿
    best_cost = [INF] * (n_pieces + 1)
    choice = [0] * (n_pieces + 1)
    best_cost[n_pieces] = 0.0
    for i in range(n_pieces - 1, -1, -1):
        for j in range(i + 1, n_pieces + 1):
            if not _group_ok(i, j):
                # 宽度超了就不用再往后试（越取越宽）；规矩不满足的还要往后看，
                # 因为下一个片段可能是短的、把这一组重新变合法。
                if shown_width(pieces[i][0], pieces[j - 1][1]) > _SUB_MAX:
                    break
                continue
            if best_cost[j] == INF:
                continue
            c = _cost(i, j, last=(j == n_pieces)) + best_cost[j]
            if c < best_cost[i]:
                best_cost[i], choice[i] = c, j
    lines: list[tuple[int, int]] = []
    i = 0
    while i < n_pieces:
        j = choice[i] if best_cost[i] < INF else i + 1
        lines.append((pieces[i][0], pieces[j - 1][1]))
        i = j

    out = []
    for a, b in lines:
        # 去标点和换阿拉伯数字都只作用在**显示的那一份**：位置 (a, b) 仍然指向
        # 原文，时间轴是拿原文的字位去对 WordBoundary 的，改完再算就对不上了。
        shown = _sub_display(text[a:b])
        if shown:
            out.append((a, b, shown))
    return out


def _boundary_marks(boundaries: Sequence[dict], text: str) -> list[tuple[int, float]]:
    """WordBoundary 事件 → [(这一刻念到原文第几个字, 秒数)]。

    edge-tts 的 offset 以 100 纳秒为单位，且已经把 rate 算进去了，直接可用。

    位置要**在原文里找**，不能靠累加事件文本的长度。事件文本里**没有标点**：
    某一段旁白 122 个非空白字，边界流只有 109 个，差的 13 个全是逗号句号。
    按累加长度算，「他自己说」在原文排第 108 位、在边界空间只排第 97 位，
    查出来的时刻晚了 1.7 秒——而且越往后漂得越多，最后一句被压成不到一秒。

    ⚠️ **token 是合成器念的那份（`speakable()` 之后）切出来的**，带着换过的字
    （「伯林」「控出」）。在显示的这份里找不到它们，原来只能沿用上一处——实测
    「两年前，柏林揭幕战」里「伯林」被钉在逗号上，早了一个字。换字表保证两份
    字数 1:1，所以**先在合成那份里找**，找到的字位原样对回显示这份。
    """
    marks: list[tuple[int, float]] = []
    pos = 0
    twin = speakable(text)
    hay = twin if len(twin) == len(text) else text
    for b in boundaries:
        spoken = str(b.get("text") or "").strip()
        seconds = float(b.get("offset", 0)) / 1e7
        if not spoken:
            continue
        found = hay.find(spoken, pos)
        if found < 0 and hay is not text:
            found = text.find(spoken, pos)
        if found < 0:
            # 两份都找不到（旧的 words.json、合成那份被调用方另改过）时会落到这里。
            # 保持单调，宁可沿用上一处，也别让时间轴倒退。
            found = pos
        marks.append((found, seconds))
        pos = found + len(spoken)
    return marks


def subtitle_cues(
    text: str,
    duration: float,
    *,
    boundaries: Sequence[dict] = (),
    offset: float = 0.0,
) -> list[tuple[float, float, str]]:
    """一段旁白的字幕时间轴：[(起, 止, 这一行)]。

    有 WordBoundary 就按它对齐——那是合成器自己报的时刻，最准。拿不到（有些
    声音不发这个事件）就按字数等比分配：不完美，但比没有字幕好得多，而且绝不会
    因为拿不到时间轴就整条片子没字幕。

    `offset` 是片头那段静音——画面从 0 开始，语音要到 0.6 秒才响，字幕跟着推。
    """
    lines = subtitle_lines(text)
    if not lines:
        return []
    marks = _boundary_marks(boundaries, text)
    stripped = [len(re.sub(r"\s", "", text[:i])) for i in range(len(text) + 1)]
    total = stripped[-1] or 1

    def at(char_index: int) -> float:
        if not marks:
            return duration * stripped[char_index] / total
        # 落在两个标记之间时**按字数插值**，不是沿用前一个标记的时刻。
        #
        # 原来是「取最后一个 idx ≤ char_index 的标记」。字幕改成一句一行之后
        # 行变密了，同一对标记之间经常落进两三行——它们会拿到**同一个起始时刻**，
        # 于是两条字幕在时间轴上重叠，libass 会同时画出来。
        # 边界事件本来就稀（一段 122 字的旁白只有 109 个），指望每行都正好压在
        # 一个事件上是不现实的；两端有锚点，中间按字数摊开就够准了。
        prev_idx, prev_sec = 0, marks[0][1]
        for idx, sec in marks:
            if idx > char_index:
                span = idx - prev_idx
                if span <= 0:
                    return min(prev_sec, duration)
                frac = (char_index - prev_idx) / span
                return min(prev_sec + (sec - prev_sec) * frac, duration)
            prev_idx, prev_sec = idx, sec
        # 最后一个标记之后：按剩下的字数一路摊到音频结束。
        span = len(text) - prev_idx
        if span <= 0:
            return min(prev_sec, duration)
        frac = (char_index - prev_idx) / span
        return min(prev_sec + (duration - prev_sec) * frac, duration)

    cues = []
    prev_end = 0.0
    for n, (a, b, shown) in enumerate(lines):
        # 起点不许倒退，也不许压在上一条的显示时间里——插值之后仍然可能出现
        # 两行落在同一处（同一个标记上多次命中），兜住它。
        start = max(at(a), prev_end)
        end = at(lines[n + 1][0]) if n + 1 < len(lines) else duration
        end = max(end, start + 0.4)
        cues.append((offset + start, offset + end, shown))
        prev_end = end
    return cues


def drop_printed_cues(
    cues: Sequence[tuple[float, float, str]], printed: str, *, max_run: int = 3,
) -> list[tuple[float, float, str]]:
    """把「念的就是这一屏大字印着的那句」的字幕条丢掉，其余原样。

    来路：2026-09-27 UI/VI 评审——网球有故事字卡的**封面把大问题印两遍**：
    96px 的大字「世界第 11 / 为什么要打资格赛？」底下，字幕又写了一遍
    「世界第11 为什么要打资格赛？」（`fils-tokyo-qualifying`）。按
    `same_line_as_printed` 扫 52 条存量封面，**41 条**都是这样。赛场之上的封面
    早就不另排（`build_match_reel` 里那句「旁白就是海报上那句钩子，不另排字幕」），
    这条线没跟上——判据现在两条线共用一份（`subtitle_text.same_line_as_printed`）。

    - 只丢**和大字是同一句**的那几条，封面其余的话照旧出字幕（静音刷是默认状态）
    - 大问题常常被切成两条字幕（「总决赛去过15座城市」＋「为什么没有一座留得住？」），
      所以相邻 `max_run` 条拼起来是同一句的，一起丢
    - 口播里多说了字的（「5天后赢了**12号**种子」对「5天后赢种子」）**不算同一句**，
      字幕留着——那几个字画面上没有
    """
    if not printed.strip():
        return list(cues)
    from .subtitle_text import same_line_as_printed  # noqa: PLC0415

    keep = list(cues)
    i = 0
    while i < len(keep):
        # ⚠️ 上界写在 range 里，不许在循环体里 `break`：`for…else` 的 else 只在
        # 循环**没被 break** 时走，越界那一下 break 掉，`i` 就再也不加——最后一两条
        # 字幕上原地死循环（第一版就这么卡死过测试）。
        for run in range(1, min(max_run, len(keep) - i) + 1):
            spoken = "".join(c[2] for c in keep[i:i + run])
            if same_line_as_printed(spoken, printed):
                del keep[i:i + run]
                break
        else:
            i += 1
    return keep


def _ass_stamp(seconds: float) -> str:
    cs = max(0, int(round(seconds * 100)))
    h, cs = divmod(cs, 360_000)
    m, cs = divmod(cs, 6_000)
    s, cs = divmod(cs, 100)
    return f"{h:d}:{m:02d}:{s:02d}.{cs:02d}"


# 字幕落在下边条里，一个像素都不压画面：3:4 的卡居中在 9:16 画布上，上下各空
# 240px。MarginV=62、字号 52，两行也只占到 190px 左右，正好待在黑边里。
# 描边留着——万一将来换成不留边的版式，字压在照片上也还读得出来。
#
# 写成 ASS 而不是 SRT，是因为**字号得有个参照系**。ffmpeg 把 SRT 转成 ASS 时
# 用的是 libass 默认的 384×288 画布，再拉到 1080×1920，字号 52 落到画面上就成了
# 三百多像素——第一帧烧出来，四个字盖住了整张卡。ASS 自己写 PlayRes，字号就是
# 真实像素，不用猜滤镜按什么缩放。
#
# WrapStyle 用 0（自动折行）而不是 2（不折行）。切行那一步已经把每行卡在 18 格
# 以内，正常不会超宽；但万一漏过一条，不折行就是**左右直接切掉**，折行只是往下
# 长一行——而字幕是上锚的，多长一行仍然离底边 240px。坏的方式要选能兜住的那种。
_ASS_FONT = "Noto Sans CJK SC"
# 字号不等于一个汉字占的宽度。libass 按字体的 ascent+descent 把字缩到「行高＝
# FontSize」，思源黑体这两项加起来是 1.46 em，所以一个汉字实际只占 FontSize/1.46。
# 量出来的：FontSize 46 时 16 个字横跨 505px（31.6px/字），字高 30px——在手机上
# 偏小，而我一直按「52px 一个字」在算行宽。**这个换算不能省**，见
# test_一行字幕待在左右两条边栏之间。
_ASS_CJK_RATIO = 1.46
_ASS_SIZE = 68                      # → 一个汉字约 46.6px，占屏宽 4.3%
# 数字和西文**单独放大**。同一个字号下，思源黑体的西文比汉字矮一截：量出来
# 数字的墨高只有汉字的 0.83（52 : 63），并排放着就像换了一种字体——其实是同一个
# 字体文件（拿成片里的「6」和 NotoSansCJK-Bold 逐像素比对过，一模一样，
# 和 DejaVu 的完全不同）。差的不是字体，是西文本来就画得小。
# 78/68 让数字墨高到汉字的 0.95，看着才是一家的。
_ASS_NUM_SIZE = 78
# 双语原声字幕里，英文是原文参照，中文才是主读行。不能继续套上面给单行字幕
# 数字/西文用的 78px：一句正常长度的英文会自动折成两三行，把显式写在下一行的
# 中文顶出画布。
#
# ⭐ 2026-09-26 账号所有者：「**我们的英文字幕字体感觉不够美观精致**」「要把所有
# 英文字幕样式都改掉，保证以后统一」。原来英文行用的是思源黑体**自带的拉丁字母**
# （为汉字配套画的，宽、重），又套着和中文一样 4px 的深色描边——46px 的小字被
# 描边糊成一团，「What a way」几个字母粘在一起。他看过五款并排渲的对比图，选了
# **Inter SemiBold**；描边减到 2.5px、字距拉开 0.6。三条线（赛场之上 / 网球有故事 /
# 赛后开麦）英文一律走这一套，名字和文件只在这儿定一次。
#
# ⚠️ 字体文件在仓库里（`assets/fonts/Inter-SemiBold.ttf`，从 Google Fonts 的
# `Inter[opsz,wght]` 按 wght=600 / opsz=24 实例化、只留拉丁子集），不是 apt 装的；
# 所以每一个 `subtitles=` 滤镜都要带 `fontsdir=assets/fonts`，否则 libass
# **不报错、静静回退**到别的字体。名字要写字体自己声明的 family（fc-scan 读的）。
_ASS_EN_FONT = "Inter 24pt SemiBold"
_ASS_EN_FONT_FILE = Path(__file__).resolve().parents[3] / "assets" / "fonts" / "Inter-SemiBold.ttf"
_ASS_BILINGUAL_EN_SIZE = 44
_ASS_EN_OUTLINE = 2.5
_ASS_EN_SPACING = 0.6
# 两行双语比单行字幕高，只抬双语事件本身；单行中文旁白仍保持账号既有上锚。
# 不能借用 spec 的 subtitle_top：那个字段专门描述源片自带记分条的位置特例。
_ASS_BILINGUAL_MARGIN_V = 1240
# 一个数字实际占多少个汉字宽（同字号下量的步进：40.1 / 68.0）。
_ASS_LATIN_ADVANCE = 0.59
_ASS_RUN = re.compile(r"[0-9A-Za-z]+")


def _ass_text(shown: str) -> str:
    """给数字和西文套上放大标记。汉字那份不动。"""
    return _ASS_RUN.sub(
        lambda m: f"{{\\fs{_ASS_NUM_SIZE}}}{m.group(0)}{{\\fs{_ASS_SIZE}}}", shown
    )
# 左右各留这么多：右边那一列是 app 的点赞/评论/分享按钮，字幕横过去就被盖住。
_ASS_MARGIN_H = 150
# 字幕待在**卡片里面**，不在画布的下边条里。
# 走过两版弯路：先是贴画布最底（MarginV=30），量出来字幕像素落在 y 1849–1882，
# 离底边只有 38px，被 app 底部文案区和 home 指示条盖住；然后把整张卡抬到
# CARD_TOP=88、字幕塞进变宽的下边条——底下是躲开了，卡片顶上那行台头又钻进了
# app 顶部的控件里。两头都有 UI，所以答案不是挪卡片，是**把卡上的文字往上收**，
# 在卡片内部腾一条出来。
#
# 上锚（Alignment=8，MarginV 从顶边算）：一行两行都从同一条线往下长，不会跳。
_ASS_ALIGN = 8
# 减 156 而不是更小：这样**两行的兜底情况**（1524+78×2=1680）也正好还在卡内。
_ASS_MARGIN_V = CARD_TOP + CARD_H - 156
# ASS 的颜色是 &HAABBGGRR：#e7f3ec → ecf3e7，深底 #141e18 → 181e14。
def _ass_header(height: int = VIDEO_H, margin_v: int = _ASS_MARGIN_V, *,
                outline: float = 3, shadow: float = 0) -> str:
    """ASS 头。**画布高度和上锚位置要能换。**

    赛场之上的竖版片是 3:4（1080×1440），不是解说片的 9:16。`PlayResY` 写错，
    libass 会按它和真实画面的比例把整套坐标缩一遍，字幕整体跑位——而且不报错。
    默认值保持解说片原样，那组数是量真成片量出来的，别动。

    `outline` / `shadow`：描边和投影的像素数。解说片的字幕压在实色卡上，3/0 够；
    竖版短片 2026-09-17 起撤掉字幕底下那层渐变垫（账号所有者：「字幕下面的背景
    可以不要了」），靠 4px 描边＋1px 影在忙背景上站住，由调用方传进来。
    """
    return f"""[Script Info]
ScriptType: v4.00+
PlayResX: {VIDEO_W}
PlayResY: {height}
WrapStyle: 0
ScaledBorderAndShadow: yes

[V4+ Styles]
Format: Name, Fontname, Fontsize, PrimaryColour, SecondaryColour, OutlineColour, \
BackColour, Bold, Italic, Underline, StrikeOut, ScaleX, ScaleY, Spacing, Angle, \
BorderStyle, Outline, Shadow, Alignment, MarginL, MarginR, MarginV, Encoding
Style: TL,{_ASS_FONT},{_ASS_SIZE},&H00ECF3E7,&H000000FF,&H00181E14,&H00000000,\
1,0,0,0,100,100,0,0,1,{outline:g},{shadow:g},{_ASS_ALIGN},{_ASS_MARGIN_H},{_ASS_MARGIN_H},{margin_v},1

[Events]
Format: Layer, Start, End, Style, Name, MarginL, MarginR, MarginV, Effect, Text
"""


def is_bilingual_cue(shown: str) -> bool:
    """这一条字幕是不是「上英下中」的双语原声：第一行英文原文，底下是中文。

    ⚠️ **从 `write_subtitles` 的函数体里提到模块顶层，是为了让写字幕的这一头
    和 `--dry-run` 那道闸用同一个判定。** 闸要量一行有多宽，就得先知道它按
    `_ASS_BILINGUAL_EN_SIZE` 渲还是按 `_ASS_SIZE` 渲——两处各写一份必分叉，
    而分叉那天闸会放过一条真会出事的字幕，还不报错。
    """
    rows = shown.split("\n")
    return (len(rows) >= 2
            and bool(re.search(r"[A-Za-z]", rows[0]))
            and any(re.search(r"[\u3400-\u9fff]", row)
                    for row in rows[1:]))


def ass_row_size(shown: str, index: int) -> int:
    """这一条字幕的第 `index` 行渲出来是多大字号——`ass_rows` 套的就是它。

    双语的第一行是英文参照行（`_ASS_BILINGUAL_EN_SIZE`，整行同一个字号）；
    其余都是主读行（`_ASS_SIZE`，行内的数字和西文被 `_ass_text` 放大到
    `_ASS_NUM_SIZE`）。
    """
    rows = shown.split("\n")
    source_row = (is_bilingual_cue(shown) and 0 <= index < len(rows)
                  and not re.search(r"[\u3400-\u9fff]", rows[index]))
    return (_ASS_BILINGUAL_EN_SIZE if source_row
            else _ASS_SIZE)


def bilingual_bottom_margin(height: int, margin_v: int) -> int:
    """双语字幕**下锚**（`\\an2`）时离底边留多少。

    ⚠️ **为什么双语这一档要下锚，而单行旁白照旧上锚。** 上锚是「从这条线往下
    长」，多一行就往下多长一行——而双语 cue 的行数**不是写 spec 的人定的**：
    英文参照行由 libass 按 `WrapStyle: 0` 自己在空格处折，中文行里只要混进一个
    空格（`_quote_display` 把中文标点换成空格，见那儿的注释）也会折。
    2026-09-20 账号所有者看片子看出来的那条就是这么来的：「两行英文字母、
    两行中文字幕的最下面的中文字幕没有显示全」——四行从 1240 往下长到
    1488，而画布只有 1440，**最后那行中文被画布底边切掉了一多半**（烧帧量的：
    墨迹 1421–1439，本该到 1466）。

    下锚之后行数只往**上**长，底下那行中文钉死在原地——它是主读行，这反而比
    上锚更稳：今天英文折不折行，中文那行的位置会跟着跳 46px。

    留多少是量出来的，不是推的：`height - top - 英文行 - 中文行`，也就是
    「按最常见的两行算，底下那行中文落在上锚时的同一个位置」。1080×1440 的
    竖版片实测 `1440 − 1240 − 46 − 68 = 86`，渲出来墨迹 1300–1344，和上锚
    那一版**逐像素一样**。
    """
    top = min(margin_v, _ASS_BILINGUAL_MARGIN_V)
    return max(0, height - top - _ASS_BILINGUAL_EN_SIZE - _ASS_SIZE)


def ass_en_row(text: str, *, outline: float) -> str:
    """双语字幕里那一行英文：换成 `_ASS_EN_FONT`、细描边、拉开字距，行尾把字体、
    字重、字号、描边、字距全部还给中文那一行（样式泄到下一行就是中文也变细）。"""
    return (f"{{\\fn{_ASS_EN_FONT}\\b0\\fs{_ASS_BILINGUAL_EN_SIZE}"
            f"\\bord{_ASS_EN_OUTLINE:g}\\fsp{_ASS_EN_SPACING:g}}}{text}"
            f"{{\\fn{_ASS_FONT}\\b1\\fs{_ASS_SIZE}\\bord{outline:g}\\fsp0}}")


def write_subtitles(cues: Sequence[tuple[float, float, str]], path: Path,
                    *, height: int = VIDEO_H,
                    margin_v: int = _ASS_MARGIN_V,
                    outline: float = 3, shadow: float = 0,
                    bottom_margin: int | None = None,
                    bottom_margin_windows: Sequence[tuple[float, float, int]] = ()) -> Path:
    """`bottom_margin` 给了，就**每一条**都下锚（`\\an2`）、底边离画布底这么多——
    全出血回贴了比分板的「赛场之上」用它把字幕钉在板的正上方
    （`build_match_reel.subtitle_bottom_for_boards`）。没给照旧：单行上锚、双语下锚。"""
    def en_row(text: str) -> str:
        return ass_en_row(text, outline=outline)

    # **换行是「这一条要排两行」，不是一个空格。** 原来这儿写的是
    # `shown.replace(chr(10), ' ')`，于是中英双语那种「上英下中」的字幕被压成
    # 一行，只能靠 `WrapStyle=0` 自动折——折点落在最后一个装得下的空格上，
    # 长的碰巧断在中英之间，短的干脆不断，同一条片子里两种样子。
    #
    # ⚠️ **不能直接把 `\\N` 写进文本里**：`_ass_text` 会把 `N` 当成一个拉丁词，
    # 包上 `{\\fs78}`，`\\N` 就成了 `\\{\\fs78}N{\\fs68}`，画面上多出一个字母 N。
    # 所以要**按行分别过 `_ass_text`，再用 `\\N` 拼**。
    #
    # 单行的 cue 一个字节都不变（`split("\\n")` 只有一段），所以解说片那条线
    # 不受影响——存量里 `subtitle_cues` 产出的每一条本来就是一行。
    def ass_rows(shown: str) -> list[str]:
        rows = shown.split("\n")
        if is_bilingual_cue(shown):
            # 英文行不用 `_ass_text`：它会把每个拉丁词重新放大到 78px，外面套
            # 一个小字号也会被里面的标签逐词覆盖。中文行仍走原逻辑，数字照常
            # 放大；末尾还原 68px，避免样式泄到下一行。
            return [(_ass_text(row) if re.search(r"[\u3400-\u9fff]", row)
                     else en_row(row)) for row in rows]
        return [_ass_text(row) for row in rows]

    # 双语那一档下锚（`\\an2` ＋ 底边距），别的照旧走样式里的上锚（MarginV=0
    # 就是「用样式那个数」）。理由和那个边距怎么来的，见 `bilingual_bottom_margin`。
    # Explicit windows affect only contained cues; a crossing cue must be fixed,
    # never silently split or moved into a neighbouring segment.
    previous_end = 0.0
    for lo, hi, margin in bottom_margin_windows:
        if (not all(isinstance(v, (int, float)) and not isinstance(v, bool)
                    and math.isfinite(v) for v in (lo, hi))
                or not previous_end <= lo < hi
                or type(margin) is not int or not 96 <= margin <= height - 96):
            raise ValueError("invalid segment subtitle-bottom window")
        previous_end = hi
    lines = []
    for start, end, shown in cues:
        cue_bottom = bottom_margin
        for lo, hi, margin in bottom_margin_windows:
            if start < hi - 1e-6 and end > lo + 1e-6:
                if start < lo - 1e-6 or end > hi + 1e-6:
                    raise ValueError("subtitle cue crosses its segment-position window")
                cue_bottom = margin
        bilingual = is_bilingual_cue(shown)
        if cue_bottom is not None:
            margin, anchor = cue_bottom, r"{\an2}"
        else:
            margin = bilingual_bottom_margin(height, margin_v) if bilingual else 0
            anchor = r"{\an2}" if bilingual else ""
        lines.append(
            f"Dialogue: 0,{_ass_stamp(start)},{_ass_stamp(end)},TL,,0,0,"
            f"{margin},," + anchor + r"\N".join(ass_rows(shown)))
    path.write_text(_ass_header(height, margin_v, outline=outline, shadow=shadow)
                    + "\n".join(lines) + "\n",
                    encoding="utf-8")
    return path


def _filter_path(path: Path) -> str:
    """filter_complex 里的文件名要转义，冒号和反斜杠会被当成参数分隔符。"""
    return str(path).replace("\\", "\\\\").replace(":", r"\:").replace("'", r"\'")


def _platform_logo_filter(bbox) -> str:
    """Remove only the declared platform mark, in original source coordinates."""
    if (not isinstance(bbox, (list, tuple)) or len(bbox) != 4
            or any(type(v) is not int for v in bbox)
            or bbox[0] < 0 or bbox[1] < 0 or bbox[2] <= 0 or bbox[3] <= 0):
        raise ExplainerVideoError("平台标识区域须为原片像素[x,y,w,h]")
    x, y, width, height = bbox
    return f"delogo=x={x}:y={y}:w={width}:h={height}"


def _intro_filter(opening: dict, canvas_h: int) -> str:
    """Prepare the declared portrait excerpt and its reviewed source subtitles."""
    filters = []
    if opening.get("intro_remove_logo_bbox"):
        filters.append(_platform_logo_filter(opening["intro_remove_logo_bbox"]))
    if opening.get("full_bleed"):
        filters += [
            f"scale={VIDEO_W}:{canvas_h}:force_original_aspect_ratio=increase",
            f"crop={VIDEO_W}:{canvas_h}:(iw-ow)/2:(ih-oh)/2",
        ]
    subtitles = opening.get("intro_subtitles")
    if subtitles:
        path = _REPO / subtitles
        if not path.is_file():
            raise ExplainerVideoError(f"片头审核字幕找不到：{path}")
        filters.append(
            f"subtitles='{_filter_path(path)}':"
            f"fontsdir='{_filter_path(_REPO / 'assets/fonts')}'")
    return ",".join(filters)


# Delivery, not just words. The old read was correct and flat — too slow to
# hold a thumb, and even-toned in a way that made every beat sound like the
# last. Yunjian is the one Chinese voice Microsoft tags "Passion" (their
# sports-commentary read); +22% is the pace it was chosen at, by ear, from
# five clips of the same paragraph — see tools/voice_sample.py, which exists
# because nobody can hear a parameter. Both stay parameters so a deck can be
# re-voiced without touching a script.
DEFAULT_VOICE = "zh-CN-YunjianNeural"
# +14% 起步 → +22% 用了一批 → +28% → 2026-08-03 降到 +10% → **定在 +22%**。
#
# 往上那几档的理由是「三个平台的平均播放时长 13–21 秒，快一点等于同样的注意力
# 里多装一句话」。**账号所有者 2026-08-03 听完 special-exempt 那条：「语速太快了」**
# ——往下调和往上调一样是编辑决定，不是调参。
#
# 实测（同一条片子、同一份 1129 字旁白，拿成片反推）：
#
#     +28%   170.0s   6.72 字/秒   ← 落在既往 +28% 三条实测的上沿（6.11/6.38/6.80）
#     +10%   212.3s   5.37 字/秒
#     +22%   —— 这一档早有 n=6 的实测，5.69–6.13，中位 5.98   ← 现在这一档
#
# ⚠️ **按比例推会推歪**：从 6.72 按 1.10/1.28 折算是 5.78，实测 5.37，差 8%。
# `tests/test_explainer_budget.py` 开头那句「换语速之后必须重量」又应验一次。
# 回到 +22% 不用重新猜——那一档是本仓库量得最扎实的一档（六条成片）。
#
# 改这个数会连带改片长：那个测试里的字数预算是拿成片反推出来的「字/秒」，
# 换了语速就得重新量，两处要一起改（一个数写两处必分叉）。
DEFAULT_RATE = "+22%"
DEFAULT_PITCH = "+0Hz"


def synthesize_narration(
    segments: Sequence[ExplainerSegment],
    outdir: Path,
    *,
    voice: str = DEFAULT_VOICE,
    rate: str = DEFAULT_RATE,
    pitch: str = DEFAULT_PITCH,
) -> list[Path]:
    """每个 beat 合一条旁白。**合成只有一份出处 `tennislive.video.tts`**
    （review 路线 ⑥ 第二刀）——这条线因此拿到了 reel 那套的重试、内容缓存和
    「配了 Azure 就走 Azure」；在这之前它只有 edge-tts、一次重试都没有。

    走 stream() 而不是 save()，为的是顺手接住 WordBoundary——合成器自己报的
    「第几个字念到第几毫秒」。字幕的时间轴就是从这儿来的；save() 把它扔了
    （那一段实现在 tts.py 里，注释也一起搬过去了）。
    """
    from .tts import tts_one  # noqa: PLC0415

    outdir.mkdir(parents=True, exist_ok=True)
    paths: list[Path] = []
    for index, seg in enumerate(segments):
        path = outdir / f"voice_{index:02d}.mp3"
        try:
            marks = tts_one(speakable(seg.narration), path, voice, rate, pitch,
                            error=ExplainerVideoError)
        except ExplainerVideoError:
            raise
        except Exception as exc:  # noqa: BLE001
            raise ExplainerVideoError(f"TTS 合成失败（第 {index + 1} 段）: {exc}") from exc
        if not path.is_file() or path.stat().st_size == 0:
            raise ExplainerVideoError(f"TTS 未生成音频（第 {index + 1} 段）")
        # 空列表也照写：字幕那边靠它区分「这个声音不报边界」和「还没合成过」。
        # ⚠️ 缓存命中那条路只拷 mp3、不落 words.json，所以这一行不能省。
        path.with_suffix(".words.json").write_text(
            json.dumps(marks, ensure_ascii=False), encoding="utf-8"
        )
        paths.append(path)
    return paths


def _audio_seconds(path: Path, ffprobe_bin: str, runner: Callable[..., object]) -> float:
    result = runner(
        [
            ffprobe_bin, "-v", "error", "-show_entries", "format=duration",
            "-of", "default=noprint_wrappers=1:nokey=1", str(path),
        ],
        check=True, capture_output=True, text=True,
    )
    try:
        return max(0.8, float(result.stdout.strip()))
    except (AttributeError, ValueError) as exc:
        raise ExplainerVideoError(f"无法读取音频时长: {path}") from exc


# The film used to open on the first syllable and cut on the last. Both ends
# read as a mistake — the cover has no time to be seen before someone starts
# talking, and the closing question is gone before it can be read. So hold a
# beat at each end. The tail is longer than the head on purpose: the last card
# ends on a question the viewer is meant to answer in the comments, and reading
# it takes longer than settling into a picture does.
LEAD_SILENCE = 0.6
TAIL_SILENCE = 1.5


#: 字卡解说每个接缝的溶解时长（秒）。和赛场之上的 `SEG_FADE` 同一个数，出处是
#: `design_tokens.MOTION["video_dissolve_s"]`。
SLIDE_DISSOLVE = float(_MOTION["video_dissolve_s"])


def dissolve_chain(labels: Sequence[str], lengths: Sequence[float],
                   fade: float) -> list[str]:
    """把几路画面按出场顺序**溶解**着接成 `[outv]` 的滤镜（`xfade=fade`）。

    `lengths[k]` 是第 k 路的原长（不含为溶解垫的底料）；最后一路不用给长度。
    第 k 个接缝的 offset ＝ 前 k 路原长之和，也就是第 k 路在成片里的起点——
    和硬切时一模一样（每一路末尾垫的那一截底料正好被 `xfade` 吃掉）。
    只有一路时原样透传。

    ⚠️ `transition=fade` 是**溶解**（前一路直接化进后一路），不是 `fadeblack`
    （各自碰黑）：「转场是溶解，中间一帧黑都不许有」是账号所有者的规矩，
    赛场之上为「接缝有轻微的闪烁」栽过一次（video-craft「淡入淡出 ≠ 淡到黑」）。
    """
    if len(labels) == 1:
        return [f"{labels[0]}null[outv]"]
    if len(lengths) < len(labels) - 1:
        raise ExplainerVideoError(
            f"溶解要前 {len(labels) - 1} 路的长度，只拿到 {len(lengths)} 个")
    out, prev, at = [], labels[0], 0.0
    for k in range(1, len(labels)):
        at += lengths[k - 1]
        dst = "[outv]" if k == len(labels) - 1 else f"[vx{k}]"
        out.append(f"{prev}{labels[k]}xfade=transition=fade:duration={fade:g}:"
                   f"offset={at:.3f}{dst}")
        prev = dst
    return out


def assemble_explainer_video(
    slides: Sequence[Path],
    audios: Sequence[Path],
    output: Path,
    *,
    captions: Sequence[str] | None = None,
    printed: Sequence[str] | None = None,
    ffmpeg_bin: str = "ffmpeg",
    ffprobe_bin: str = "ffprobe",
    lead_silence: float = LEAD_SILENCE,
    tail_silence: float = TAIL_SILENCE,
    intro: Path | None = None,
    intro_badge: Path | None = None,
    intro_cx: float = 0.5,
    outro: Path | None = None,
    canvas_h: int = VIDEO_H,
    full_bleed: bool = False,
    inserts: dict[int, Path] | None = None,
    subtitle_profile: str | None = None,
    runner: Callable[..., object] = subprocess.run,
) -> Path:
    """Mux each 3:4 slide over its narration, centre on a 9:16 canvas, concat.

    `outro` 是片尾品牌页那一段（`outro_page.render_clip` 出的 1080×1440 带
    音轨的 mp4）。它和幻灯片走**同一条 scale+pad 链**——因为片尾卡就是 3:4，
    和这条线每一屏的卡一个尺寸（判据 `test_片尾卡的画幅要和几条线的卡对得上`）。

    ⚠️ **片尾不排字幕**：那一页上印着「网球时差」和那句解释，口播说的每个字
    画面上都有（唯一的例外是「关注」二字，它是动作号召不是信息）。判据在
    `test_片尾口播说的话画面上要印得全`。

    `intro` 对称于 `outro`，只是接在最前面：一段**真视频**（自带画面和现场
    声，不是 `-loop 1` 的静图）。「开球之前」这条线用它接 previous-round 的
    实拍片段（比如上一轮的制胜分和庆祝）——冷开场先给观众看得见的东西，再
    进正题。和幻灯片一样，它自己多长就播多长，不额外裁剪或补静音。

    ⚠️ 2026-08-07 改了两处，都是账号所有者反馈「前面的视频有点突兀」之后的
    修法，两条都在 `test_冷开场实拍片段要铺满不留黑边` /
    `test_冷开场台头要和幻灯片台头同一份样式` 里钉住：

    - **不再 pad 成信箱**（原来 `scale...decrease,pad...` 会在 16:9 的源片
      上下各留出约 656px 的纯色带）。改成 `scale...increase,crop`——铺满整个
      9:16 画布，代价是裁掉源片左右两侧一部分画面，换来的是「这条视频占满
      屏幕」而不是「两条黑边夹着一小条视频」。九条抽样帧看过，转播剪辑的
      构图本来就大致居中，center crop 不会把人物切出画面
    - **叠一条和幻灯片一样的台头**（`intro_badge`，`_render_intro_badge`
      渲的）。原来片头空空荡荡，从第一帧起看不出这是哪条片子；叠上同一条
      「网球时差 · {栏目}」台头之后，片头和后面的幻灯片才读得出是**同一条
      片子的开头**，不是临时接进来的一段不相干视频。`intro_badge` 为 `None`
      时退回没有台头的样子——不强求，锦上添花

    ⚠️ 2026-08-07 又加了一处：账号所有者看完铺满版还是说「画面还不是 3:4 的
    啊」——铺满只是把内容裁进 9:16 画布，画布本身没有变。`canvas_h` 就是
    干这个的：传 `CARD_H`（1440）画布就变成 1080×1440（3:4），传 `VIDEO_H`
    （1920）是老的 9:16。

    ⚠️ **2026-09-16：调用方那一侧的默认已经翻成 3:4 了**（见
    `generate_explainer_video` 里那段注释——46/49 条从没写过那个开关，说明
    默认值本身是错的）。这个函数自己的形参默认仍是 `VIDEO_H`，因为它是
    通用装配器、几条线都在调；**画幅的口径在调用方，不在这儿**。

    卡片本来就是 1080×1440 渲的（`W, H`），画布一旦也是 1080×1440，
    pad 那段的 `scale...decrease,pad...` 会变成没有效果的空操作——卡片
    本来就填满画布，一个像素的黑边都不会有。字幕的 `margin_v` 跟着
    `canvas_h` 重算（`_ass_header` 的 docstring 早写着这个参数「要能换」，
    是为赛场之上的 3:4 字幕留的，这次直接复用）。

    ⭐ **2026-09-27：每个接缝都是 0.18 秒溶解，包括冷开场→封面和末屏→片尾**
    （账号所有者 Q4：「字卡解说所有接缝 0.18s 溶解（含进片尾）……中间一帧黑都不许
    有」）。原来是 `concat` 一帧硬切，末屏进片尾那一刀亮度一下跳 70/255。
    画面走 `xfade=fade` 链，声音仍然 `concat`（v=0）——**旁白一个采样都不动**，
    不拿 `acrossfade` 去削下一屏第一个字的起音。长度账和赛场之上
    `dissolve_filtergraph` 同一个形状：除最后一路外，每一路画面末尾 `tpad` 克隆
    出一截底料让 `xfade` 吃掉，第 k 个接缝的 offset 就是前面各路的原长之和，
    所以**每一屏的起点、总长都和硬切时一样**，字幕 cue 一处不用改。
    ⚠️ 这本账成立的前提是**每一路声音的长度正好等于它那一路画面的原长**——
    原来 `concat` 每一段自己对齐（短的那条补静音），溶解之后声音单独 concat，
    **差多少就往后累积多少**。所以每一路声音都按那一路画面的原长
    `apad=whole_dur`＋`atrim` 锁死，冷开场、每一屏一样。不能指望「ffprobe 报的
    时长就是解码出来的长度」：edge-tts / Azure 出的 CBR mp3 确实逐毫秒相同（量过
    缓存里 8 个文件），可 **libmp3lame 编的 mp3 带 LAME 头，1.000 秒的声音
    ffprobe 报 1.056**——2026-09-27 拿这种 mp3 拼的三屏样片，锁之前成片声音比画面
    短 183ms（三屏各差 55~63ms，一屏一屏累加）；冷开场是 mp4，声画也常差几十毫秒。
    ⚠️ 这把锁的另一头：`atrim` 截在 **ffprobe 报的长度**上。老的 `concat` 会把一段
    拉到两路里较长的那一路，现在不会了——ffprobe 报得**比解码出来的短**时，尾巴上
    那几个采样会被截掉。今天两路 TTS 出的都是 CBR mp3，报的和解码的逐毫秒相同，
    一个采样都不截；**以后接一个出 VBR mp3 的 TTS**（没有 Xing/Info 头时 ffprobe 按
    首帧码率估时长，可能估短），先量一遍「ffprobe 时长 vs 解码长度」再接进来。

    `printed`：每一屏**画面上印着的那句大字**（封面的大问题）。字幕里念的正好是
    那一句的，丢掉不排（`drop_printed_cues`）——大字已经印着了。
    """
    from tennislive.video.crop_policy import require_fixed_center
    if intro is not None:
        require_fixed_center({"intro_cx": intro_cx}, where="explainer.intro")

    if not slides or len(slides) != len(audios):
        raise ExplainerVideoError("幻灯片与音频数量不匹配")
    if shutil.which(ffmpeg_bin) is None:
        raise ExplainerVideoError(f"ffmpeg executable not found: {ffmpeg_bin}")

    output = Path(output).resolve()
    output.parent.mkdir(parents=True, exist_ok=True)

    n = len(slides)
    inserts = inserts or {}
    if any(not isinstance(i, int) or not 0 <= i < n for i in inserts):
        raise ExplainerVideoError("原声插段必须放在现有屏之前")
    # Padding lands on the two outer beats only. A one-beat film is both, so
    # it takes the head and the tail on the same audio stream.
    head = [lead_silence if i == 0 else 0.0 for i in range(n)]
    tail = [tail_silence if i == n - 1 else 0.0 for i in range(n)]

    command = [ffmpeg_bin, "-hide_banner", "-loglevel", "error", "-y"]
    # `intro` 抢在最前面占掉输入 0（`intro_badge` 有的话再占一个），后面每个
    # slide/audio 的下标要整体后移——这是唯一比 outro（只在末尾追加、不影响
    # 前面下标）多出来的复杂度。
    offset = 0
    badge_idx = None
    # 每一路画面的原长（秒），按出场顺序。溶解的 offset 全从这儿累加。
    lengths: list[float] = []
    fade = SLIDE_DISSOLVE
    if intro is not None:
        command.extend(["-i", str(Path(intro).resolve())])
        lengths.append(_audio_seconds(Path(intro), ffprobe_bin, runner))
        offset = 1
        if intro_badge is not None and Path(intro_badge).is_file():
            # 静态图当叠加层：给个够长的 `-t`（片头从没超过一分钟），让它
            # 在整个片头期间都盖得住。
            command.extend(
                ["-loop", "1", "-t", "60", "-i", str(Path(intro_badge).resolve())]
            )
            badge_idx = offset
            offset += 1
    slide_secs: list[float] = []
    audio_secs: list[float] = []
    slide_inputs: list[tuple[int, int]] = []
    insert_inputs: dict[int, tuple[int, float]] = {}
    next_input = offset
    for i, (slide, audio) in enumerate(zip(slides, audios)):
        if i in inserts:
            clip = Path(inserts[i])
            seconds = _audio_seconds(clip, ffprobe_bin, runner)
            insert_inputs[i] = (next_input, seconds)
            command.extend(["-i", str(clip.resolve())])
            lengths.append(seconds)
            next_input += 1
        audio_secs.append(_audio_seconds(Path(audio), ffprobe_bin, runner))
        seconds = audio_secs[-1] + head[i] + tail[i]
        lengths.append(float(f"{seconds:.3f}"))
        slide_secs.append(float(f"{seconds:.3f}"))
        from .transition_cards import SIDECAR_SUFFIX, render_clip as render_transition
        transition_sidecar = Path(slide).with_suffix(SIDECAR_SUFFIX)
        if transition_sidecar.is_file():
            transition = json.loads(transition_sidecar.read_text())
            clip = Path(slide).with_suffix(".transition.mp4")
            render_transition(transition.pop("text"), clip, seconds=seconds, fps=30, **transition)
            command.extend(["-t", f"{seconds:.3f}", "-i", str(clip.resolve())])
        else:
            command.extend(
                ["-loop", "1", "-t", f"{seconds:.3f}", "-i", str(Path(slide).resolve())]
            )
        command.extend(["-i", str(Path(audio).resolve())])
        slide_inputs.append((next_input, next_input + 1))
        next_input += 2
    if outro is not None:
        # 片尾是**真视频**（自带动效和口播），不是 `-loop 1` 的静图，
        # 所以这儿不给 `-t`：它自己多长就播多长。
        command.extend(["-i", str(Path(outro).resolve())])

    filters = []
    if intro is not None:
        # **铺满，不留信箱黑边**：`force_original_aspect_ratio=increase` 先把
        # 源片放大到两边都盖过目标画布，`crop` 再切一块出来。代价是裁掉源片
        # 左右一部分画面；换来的是这段实拍片段占满整个屏幕，不是两条黑边
        # 夹着一小条视频——这正是账号所有者说的「有点突兀」的一部分根源。
        #
        # ⚠️ **`crop` 不给 x 就是缺省居中，缺省居中居的是源片画幅的几何中心，
        # 不是画面里那个人。** 这条注释原来写着「转播剪辑的构图本来就大致
        # 居中」——那句话是错的：eala-mcnally 的开场那个庆祝镜头，实测她的
        # 身体中心在源片 1280 宽里落在 x≈460，明显偏左，缺省居中会把她推到
        # 输出画面的最左侧一小条。账号所有者一句「居中啊，和后面视频一样啊」
        # 就是在说这个。
        #
        # `intro_cx` 是显式给的水平中心（源片宽度的比例，0.5＝几何居中，
        # 和 build_match_reel.py 里逐段的 `cx` 一个形状）——单条实拍片头
        # 里往往不止一个镜头（庆祝 / 观众特写 / 采访特写各占几秒），没法
        # 每一帧都精确跟踪，所以取的是「让最重要的那个镜头（通常是开场）
        # 落在画面里」的一个折中值，不是数学最优解。默认 0.5 保持缺省居中，
        # 行为对没有专门测过的新片头不变。
        intro_chain = (
            f"[0:v]scale={VIDEO_W}:{canvas_h}:force_original_aspect_ratio=increase,"
            f"crop={VIDEO_W}:{canvas_h}:"
            f"x='clip(iw*{intro_cx}-ow/2\\,0\\,iw-ow)':y=0,setsar=1,fps=30"
        )
        # 冷开场后面一定还有幻灯片，所以它一定要给下一个接缝留底料。
        # 多垫一秒不是浪费：`xfade` 过了溶解窗口就把 A 路剩下的帧扔掉，
        # 而 mp4 的画面有时比 ffprobe 报的整体时长短几十毫秒。
        intro_tail = f",tpad=stop_mode=clone:stop_duration={fade + 1.0:.3f}"
        if badge_idx is not None:
            filters.append(f"{intro_chain}[introbg]")
            filters.append(f"[{badge_idx}:v]format=rgba[introbadge]")
            # ⚠️ **`shortest=1` 不能省。** 台头那路是 `-loop 1 -t 60` 的静态图，
            # 比 intro 本身（十几秒）长得多；`overlay` 默认不会在主输入结束时
            # 收口，而是把主输入的最后一帧冻住、跟着叠加层一路播到 60 秒——
            # 第一版就是这么栽的：intro 本该 16.0s，实测成片却多出 43.97s
            # （≈ 60 − 16），冻结画面 + 台头，观众会盯着一张静止的看台照片
            # 看四十多秒。用两个纯色 clip 量过：不给 `shortest=1` 输出跟着
            # 60 秒的那路走，给了就跟着 4 秒的主输入收口——`test_冷开场台头
            # 不许把片头拖到台头图那么长` 钉住这一条，反向验证过。
            filters.append(
                "[introbg][introbadge]overlay=0:0:shortest=1:format=auto,"
                f"format=yuv420p{intro_tail}[vintro]"
            )
        else:
            filters.append(f"{intro_chain},format=yuv420p{intro_tail}[vintro]")
        # 声音按画面原长补齐/截齐：见 docstring 里那条前提。
        filters.append(
            f"[0:a]aresample=async=1,apad=whole_dur={lengths[0]:.3f},"
            f"atrim=end={lengths[0]:.3f}[aintro]")
    # 卡片本来就是 1080×1440（`CARD_H`）渲的。`canvas_h` 等于 `CARD_H` 时，
    # 下面的 scale+pad 对卡片是个空操作（卡片已经等于目标画布），字幕的
    # `margin_v` 也要跟着新的画布高度重算——`card_top` 会变成 0，字幕锚点
    # 直接贴着画布底部，而不是 9:16 画布里那圈 240px 的留白之上。
    card_height = canvas_h if full_bleed else CARD_H
    card_top = (canvas_h - card_height) // 2
    margin_v = card_top + card_height - 156
    for i in range(n):
        if i in insert_inputs:
            vi, duration = insert_inputs[i]
            filters.append(
                f"[{vi}:v]scale={VIDEO_W}:{canvas_h},setsar=1,fps=30,"
                f"format=yuv420p,tpad=stop_mode=clone:stop_duration={fade + 0.1:.3f}[vi{i}]")
            filters.append(
                f"[{vi}:a]aresample=async=1,apad=whole_dur={duration:.3f},"
                f"atrim=end={duration:.3f}[ai{i}]")
        image_input, audio_input = slide_inputs[i]
        chain = (
            f"[{image_input}:v]scale={VIDEO_W}:{canvas_h}:"
            f"force_original_aspect_ratio=decrease:flags={_SCALE_FLAGS},"
            f"pad={VIDEO_W}:{canvas_h}:(ow-iw)/2:(oh-ih)/2:color={_BAND_COLOR},"
            f"setsar=1,fps=30"
        )
        # 字幕。静音刷是默认状态——旁白里的引语、数字、来龙去脉，静音的人一个字
        # 都拿不到，而卡上只放得下两三条短句。字幕烧进下边条，补的是耳朵那一份，
        # 不跟画面抢地方。
        if captions and i < len(captions) and captions[i].strip():
            words = Path(audios[i]).with_suffix(".words.json")
            try:
                marks = json.loads(words.read_text(encoding="utf-8"))
            except (OSError, ValueError):
                marks = []
            cues = subtitle_cues(
                readable(captions[i]),
                audio_secs[i],
                boundaries=marks,
                offset=head[i],
            )
            if printed and i < len(printed):
                cues = drop_printed_cues(cues, printed[i])
            if cues:
                ass = write_subtitles(
                    cues, output.parent / f"sub_{i:02d}.ass",
                    height=canvas_h, margin_v=margin_v,
                )
                if subtitle_profile == "focused-story":
                    from .source_story_cards import focus_narration_subtitles
                    focus_narration_subtitles(ass)
                chain += (f",subtitles='{_filter_path(ass)}'"
                          f":fontsdir='{_filter_path(_ASS_EN_FONT_FILE.parent)}'")
        # 后面还有一路（下一屏或片尾）就垫一截底料给溶解吃，见 docstring。
        last = i == n - 1 and outro is None
        pad_tail = "" if last else (
            f",tpad=stop_mode=clone:stop_duration={fade + 0.1:.3f}")
        filters.append(f"{chain},format=yuv420p{pad_tail}[v{i}]")
        # Silence the audio rather than the picture: adelay pushes the speech
        # later, apad hangs quiet on the end. The still stays on screen for the
        # whole padded length because its -t above already includes it.
        # 末尾那段安静不再单写 `apad=pad_dur`：`whole_dur` 按这一屏画面的原长补齐
        # （片尾静音已经算在原长里），`atrim` 再截齐——每一路声音锁成它那一路画面
        # 的长度，溶解之后声音才不会一屏一屏往前漂（见 docstring 那条前提）。
        steps = []
        if head[i]:
            steps.append(f"adelay={round(head[i] * 1000)}:all=1")
        steps.append(f"apad=whole_dur={slide_secs[i]:.3f}")
        steps.append(f"atrim=end={slide_secs[i]:.3f}")
        filters.append(f"[{audio_input}:a]{','.join(steps)}[a{i}]")
    beats = n
    if outro is not None:
        # 片尾走**和幻灯片一模一样**的 scale+pad+fps 链——片尾卡是 3:4，
        # 和每一屏的卡同一个尺寸，所以 pad 出来的黑边宽度也一样。链子写成
        # 两份必分叉，所以这儿是照抄上面那一段的形状，改动只有「不加字幕」。
        vi = next_input
        outro_frame = (
            f"scale={VIDEO_W}:{canvas_h}:force_original_aspect_ratio=increase:flags={_SCALE_FLAGS},"
            f"crop={VIDEO_W}:{canvas_h}:(iw-ow)/2:(ih-oh)/2,"
            if full_bleed else
            f"scale={VIDEO_W}:{canvas_h}:force_original_aspect_ratio=decrease:flags={_SCALE_FLAGS},"
            f"pad={VIDEO_W}:{canvas_h}:(ow-iw)/2:(oh-ih)/2:color={_BAND_COLOR},"
        )
        filters.append(
            f"[{vi}:v]{outro_frame}"
            f"setsar=1,fps=30,format=yuv420p[v{n}]"
        )
        # 音轨要**重采样到和旁白同一个规格**：concat 要求各路参数一致，
        # 对不上时 ffmpeg 不报错，只会拼出一段爆音或者干脆没声。
        filters.append(f"[{vi}:a]aresample=async=1[a{n}]")
        beats = n + 1
    vlabels = ["[vintro]"] if intro is not None else []
    alabels = ["[aintro]"] if intro is not None else []
    for i in range(beats):
        if i in insert_inputs:
            vlabels.append(f"[vi{i}]")
            alabels.append(f"[ai{i}]")
        vlabels.append(f"[v{i}]")
        alabels.append(f"[a{i}]")
    filters.extend(dissolve_chain(vlabels, lengths, fade))
    filters.append(f"{''.join(alabels)}concat=n={len(alabels)}:v=0:a=1[outa]")

    command.extend(
        [
            "-filter_complex", ";".join(filters),
            "-map", "[outv]", "-map", "[outa]",
            # 这条片子是**静止画面的幻灯**：每屏 `-loop 1` 铺一张卡，全片唯一
            # 在动的像素是烧进去的字幕。所以给 x264 的参数按静图调，不按视频调。
            #
            # 量过的一份（wildcard，2 分 56 秒，1080×1920，原来 7.85 MB）：
            #   视频 5.75 MB / 264 kb/s     音频 2.22 MB / 102 kb/s
            #
            # · `-b:a 160k` 是给 **24 kHz 单声道**的 edge-tts 语音开的，超配两倍
            #   有余（实测编码器根本填不满，只跑到 102 kb/s）。64k 单声道对语音
            #   已经透明，省下约 750 KB
            # · `-tune stillimage` 就是给这种内容用的：放宽 deblock、加大心理
            #   视觉权重，静止区域不再逐帧掏比特
            # · crf 22 → 26：抽帧逐像素比过（示意图那屏字最密），肉眼无差别
            # · `-preset slow` 换来更小的体积；这一步在整条流水线里只占几十秒，
            #   而下载是在国内那条慢链路上发生的
            #
            # ⚠️ 别把 crf 再往上推：卡片是深绿底上的浅色小字，26 以上开始出块。
            # 改之前抽一帧放大比对，别按比例推。
            "-c:v", "libx264", "-preset", "slow", "-tune", "stillimage",
            "-crf", "26", "-pix_fmt", "yuv420p",
            "-c:a", "aac", "-b:a", "64k", "-ac", "1",
            "-movflags", "+faststart", str(output),
        ]
    )
    try:
        runner(command, check=True)
    except (OSError, subprocess.CalledProcessError) as exc:
        raise ExplainerVideoError(f"ffmpeg failed: {exc}") from exc
    if not output.is_file():
        raise ExplainerVideoError("ffmpeg completed without creating the explainer video")
    return output


def canvas_height(slug: str) -> int:
    """这条片子的**视频画布**多高——画幅的口径只有这一处。

    ⚠️ **抽成函数是被判据逼出来的。** 翻面那天我先把测试写成「自己再算一遍
    `canvas == "9:16"` 然后比 `CARD_H`」，反向验证时把生产代码的默认值退回
    9:16，**测试照样绿**——它测的是自己那份拷贝，不是真正跑的那一行。
    CLAUDE.md 记过这个形状（「判据喂的是假产物」「一条恒真的绿灯」）。
    现在只有这一个出处，测试和 `generate_explainer_video` 问的是同一句话。
    """
    canvas = (_OPENINGS.get(slug) or {}).get("canvas")
    if canvas not in (None, "3:4", "9:16"):
        raise ExplainerVideoError(f"认不出来的 canvas「{canvas}」，只认 3:4 / 9:16")
    return VIDEO_H if canvas == "9:16" else CARD_H


def generate_explainer_video(
    story,
    outdir: str | Path,
    *,
    theme: str = "dark",
    voice: str = DEFAULT_VOICE,
    rate: str = DEFAULT_RATE,
    pitch: str = DEFAULT_PITCH,
) -> Path:
    """End-to-end: three-beat script -> image-first slides -> narration -> MP4."""
    outdir = Path(outdir)
    outdir.mkdir(parents=True, exist_ok=True)
    segments = explainer_script(story)
    # 冷开场实拍片段是可选的：`_OPENINGS[slug]["intro"]` 给一个仓库相对路径，
    # 就在片头前接一段真视频（比如上一轮的制胜分+庆祝）。绝大多数「开球之前」
    # 仍是纯幻灯片，这里不写就是 None，行为和以前完全一样。
    opening = _OPENINGS.get(story.slug) or {}
    intro_rel = opening.get("intro")
    intro_url = opening.get("intro_url")
    if intro_rel and intro_url:
        raise ExplainerVideoError("片头只能写 intro 或 intro_url，不能两处同时认领")
    intro_tmp: tempfile.TemporaryDirectory[str] | None = None
    intro = (_REPO / intro_rel) if intro_rel else None
    if intro is not None and not intro.is_file():
        raise ExplainerVideoError(f"开场实拍片段找不到：{intro}")
    # 配置错误在截图、TTS 和远端下载前报告，避免失败后整趟重做。
    canvas_h = canvas_height(story.slug)
    intro_filter = _intro_filter(opening, canvas_h)
    if intro_rel or intro_url:
        from .crop_policy import require_fixed_center  # noqa: PLC0415

        require_fixed_center(opening, where="explainer.intro")
    start, duration = 0.0, None
    if intro_url:
        try:
            start = float(opening.get("intro_start", 0.0))
            end = opening.get("intro_end")
            duration = float(end) - start if end is not None else None
        except (TypeError, ValueError) as exc:
            raise ExplainerVideoError("片头区间必须是有效秒数") from exc
        if (not math.isfinite(start) or start < 0 or
                (duration is not None and (not math.isfinite(duration) or duration <= 0))):
            raise ExplainerVideoError(f"片头区间不合法：start={start}, end={end}")
    slides = render_explainer_slides(
        segments, outdir, theme=theme,
        topic=(_OPENINGS.get(story.slug) or {}).get("topic", ""),
        column=explainer_column(story.slug),
        height=canvas_h if opening.get("full_bleed") else H,
    )
    audios = synthesize_narration(segments, outdir, voice=voice, rate=rate, pitch=pitch)
    if intro_url:
        # 正式采访成片已经在 Release；澄清片只需要其中 19 秒。把同一段 mp4
        # 再塞进 git 会同时违反“成片走 Release”和“别复制死重量”两条，所以
        # 渲染时下载、精确切段，assemble 完马上清理临时目录。
        import requests  # noqa: PLC0415

        intro_tmp = tempfile.TemporaryDirectory(prefix=f"tennislive-{story.slug}-")
        temp_root = Path(intro_tmp.name)
        full_source = temp_root / "source.mp4"
        intro = temp_root / "intro.mp4"
        try:
            with requests.get(str(intro_url), stream=True, timeout=(15, 180)) as response:
                response.raise_for_status()
                with full_source.open("wb") as fh:
                    for chunk in response.iter_content(chunk_size=1024 * 1024):
                        if chunk:
                            fh.write(chunk)
            if full_source.stat().st_size < 1024:
                raise ExplainerVideoError(f"片头远端文件异常小：{intro_url}")
            cmd = ["ffmpeg", "-y", "-hide_banner", "-loglevel", "error"]
            if start:
                cmd += ["-ss", f"{start:.3f}"]
            cmd += ["-i", str(full_source)]
            if duration is not None:
                cmd += ["-t", f"{duration:.3f}"]
            if intro_filter:
                cmd += ["-vf", intro_filter]
            cmd += [
                "-c:v", "libx264", "-crf", "18", "-preset", "medium",
                "-c:a", "aac", "-b:a", "160k", "-movflags", "+faststart",
                str(intro),
            ]
            subprocess.run(cmd, check=True, capture_output=True)
        except (OSError, requests.RequestException, subprocess.CalledProcessError,
                ExplainerVideoError) as exc:
            intro_tmp.cleanup()
            raise ExplainerVideoError(f"远端片头下载或切段失败：{exc}") from exc
    try:
        # 冷开场叠一条和幻灯片一样的台头——见 `_render_intro_badge` 的 docstring。
        # 渲不出来（缺 Chromium）不拖垮整条片子，退回没有台头的样子。
        intro_badge = None
        if intro is not None:
            try:
                intro_badge = _render_intro_badge(
                    (_OPENINGS.get(story.slug) or {}).get("topic", ""),
                    explainer_column(story.slug),
                    outdir,
                )
            except Exception as exc:  # noqa: BLE001 - 台头是锦上添花
                print(f"[冷开场台头] 渲不出来，这段片头没有台头：{exc}")
                intro_badge = None
        # Which voice actually spoke is otherwise unrecoverable from the output:
        # the per-beat mp3s are deleted to keep the repo small, and nobody can
        # read a voice name off an mp4. That gap already cost three decks — the
        # workflow passed a stale --voice on every dispatch, so changing the
        # default in code changed nothing, and the only way anyone found out was
        # by reading a run log days later. Write it down beside the film instead,
        # so checking is a matter of opening the artifact, not trusting a chain
        # of inference about what the arguments must have been.
        (outdir / "narration.json").write_text(
            json.dumps(
                {"voice": voice, "rate": rate, "pitch": pitch, "segments": len(audios),
                 "subtitles": True},
                ensure_ascii=False, indent=2,
            ) + "\n",
            encoding="utf-8",
        )
        outro = _build_outro_clip(outdir, voice=voice, rate=rate, pitch=pitch,
                                  column=explainer_column(story.slug))
        # ⚠️⚠️ **2026-09-16 默认值翻面：3:4 是默认，9:16 变成要显式认领的例外。**
        #
        # 来路：账号所有者「我要求**所有**视频都是 3:4 的比例画面啊」。而这句话
        # 2026-08-07 他就说过一次（「画面还不是 3:4 的啊」，原话记在 `eala-mcnally`
        # 那条 `canvas` 旁边）——当时的修法是加了这个「写了才换」的开关，默认留在
        # 9:16，理由写的是「改默认会把纯卡片片子一起改掉」。
        #
        # **那个修法没解决问题。** 量出来：49 条里只有 3 条写了这一行
        # （`gauff-right-coco` / `eala-mcnally` / `heat-rule`），其余 46 条全部落回
        # 9:16——`second-serve-clock`、`big-three`、`promotional-fees`、
        # `finals-venues`、`wuhan-alternate` 逐条拉 Release 的成片 ffprobe 过，
        # 都是 1080×1920。CLAUDE.md 早写过这个形状：**一个几乎没人会去写的开关，
        # 本身就说明那个默认值是错的**（`scrim: "clear"` 那次 74/100 手动关掉，
        # 这次是 46/49 根本没写，更彻底）。
        #
        # 所以现在反过来：不写 = 3:4，要 9:16 必须**显式写出来**。
        # ⚠️ 那 3 条写着 `"3:4"` 的**不要删**——它们现在和不写一个意思，但删掉
        # 之后翻面之前的历史就读不出来了（同 `scrim: "clear"` 那 74 行的处置）。
        # `intro_cx` 同理显式认领：默认 0.5（几何居中，老行为不变），写了才换。
        # 见 `assemble_explainer_video` 里那条注释——单条实拍片头常常不止一个
        # 镜头，这个数是折中值，不是每一帧都精确跟踪的结果。
        intro_cx = (_OPENINGS.get(story.slug) or {}).get("intro_cx", 0.5)
        insert_specs = opening.get("inserts") or []
        if insert_specs:
            from .source_story_cards import prepare_source_inserts

        from contextlib import nullcontext
        insert_context = (tempfile.TemporaryDirectory(prefix="tennislive-inserts-")
                          if insert_specs else nullcontext(None))
        with insert_context as insert_root:
            inserts = (prepare_source_inserts(insert_specs, Path(insert_root), canvas_h)
                       if insert_specs else {})
            return assemble_explainer_video(
                slides, audios, outdir / "explainer.mp4",
                captions=[seg.narration for seg in segments],
                # 封面的大问题印在画面上，念到那一句时不再另排字幕（见 `drop_printed_cues`）。
                printed=[seg.title if seg.kind == "cover" else "" for seg in segments],
                intro=intro,
                intro_badge=intro_badge,
                intro_cx=intro_cx,
                outro=outro,
                canvas_h=canvas_h,
                full_bleed=bool(opening.get("full_bleed")),
                inserts=inserts,
                subtitle_profile=opening.get("subtitle_profile"),
            )
    finally:
        if intro_tmp is not None:
            intro_tmp.cleanup()


def _build_outro_clip(
    outdir: Path, *, voice: str, rate: str, pitch: str,
    column: str = "网球有故事",
) -> Path | None:
    """片尾品牌页那一段。**渲不出来就返回 None，不要把整条片子带崩。**

    账号所有者 2026-08-05：「每个视频最后都加一页并配上关注的口播」——
    这条线上覆盖的是「每日网球知识」「网球有故事」「开球之前」三个栏目。

    ⚠️ **失败要出声。** 缺 Chromium、缺 ffmpeg、TTS 连不上，都只是让这条片子
    少一页片尾，不该让整条知识帖出不来（它每天 08:37 定时在产）。但**默默少
    一页和正常出片长得一模一样**，所以两条路都打日志——这个仓库里「兜底出事
    的时候不吭声」已经栽过太多次。
    """
    from ..render.webcards import _chromium_executable  # noqa: PLC0415
    from . import outro_page  # noqa: PLC0415  （避免和本模块成环）

    try:
        # 合口播 + 渲页 + 出片段这一整套在 `outro_page.build_with_voice` 里，
        # **三条线共用**。这儿只负责给这条线自己的编码参数——
        # **照抄成片那一步**，concat 只认第一个文件的流参数，差一项就拼出坏流。
        clip = outro_page.build_with_voice(
            outdir, chromium=_chromium_executable(), dest=outdir / "_outro.mp4",
            fps=30.0, audio_rate="24000", preset="slow", crf="26",
            audio_bitrate="64k", audio_channels=1,
            voice=voice, rate=rate, pitch=pitch,
            column=column if column == "网球有故事" else None,
        )
    except Exception as exc:  # noqa: BLE001 - 片尾不该拖垮整条片子
        print(f"[片尾] 渲不出来，这条片子没有片尾：{exc}")
        return None
    print(f"[片尾] {clip.name}（{_audio_seconds(clip, 'ffprobe', subprocess.run):.2f}s）")
    return clip

def explainer_push_html(
    segments: Sequence[ExplainerSegment],
    outdir: Path,
    *,
    date,
    xhs_text: str,
    video_name: str = "explainer.mp4",
    copy_url: str | None | _Unset = _UNSET,
) -> str:
    """Build the WeChat push using the knowledge post's own template.

    The explainer had a bespoke body that dropped everything the knowledge
    push had learned to carry: the 小红书 badge, the per-image "didn't load?
    open the original" fallback, the copy-title/body/comment page, the
    long-press hint. Reuse that template so both formats arrive looking like
    the same publication, and append the link to the finished video, which is
    the one thing a knowledge post does not have.
    """
    from ..render.knowledge import knowledge_push_html_from_parts

    # `date` 原来只给药丸上「知识解说视频 · 9.26」那个日期用；药丸现在写栏目名
    # （2026-09-27 UI 评审 WP2），参数留着，调用方不用跟着改。
    del date
    slides = [f"slide_{i:02d}.jpg" for i in range(len(segments))]
    rel = outdir.as_posix()
    if "output/" in rel:
        rel = rel[rel.index("output/") :]
    # 成片链接**优先读 outdir/render.json 的 `video_url`**（2026-08-13 起）。
    # 账号所有者当天定的：「当前代码库太大了」「后面新的视频全部走新的架构
    # 不要放在代码里面」「包括后续所有的视频，制作的视频。都走统一的 Release
    # 路线」——量出来 .git 已 6.0 GB，其中 mp4 blob 4.93 GB。工作流现在把成片
    # 传到 Release（tag `explainer-<slug>`）、Range 探活 206/200 之后才把链接
    # 写进 render.json 并重渲一遍 push.html，所以这里读到的 video_url 是
    # 已经探活过一次的。
    #
    # ⚠️ **Release 比 jsDelivr 慢，这是认领过的取舍，不是漏配。** 当年选
    # jsDelivr 的账没过期（留在下面 else 分支的注释里）：Release 链接 302 到
    # release-assets.githubusercontent.com，和 raw 同一个量级，国内没有边缘。
    # 账号所有者为了仓库不再膨胀选了统一 Release——看到「视频比图片慢」别
    # 回来「优化」成 jsDelivr，那等于把 mp4 重新塞回 git。
    #
    # `pin_asset_revision` 不会误改它：`_JSDELIVR_MAIN_RE` 只认
    # `*.jsdelivr.net/gh/…@main/`，github.com 的 Release 链接匹配不上
    # （判据在 test_推送里的成片链接优先读render_json的video_url）。
    video_url = ""
    render_meta = {}
    meta_f = outdir / "render.json"
    if meta_f.is_file():
        try:
            render_meta = json.loads(meta_f.read_text(encoding="utf-8")) or {}
            video_url = str(render_meta.get("video_url") or "").strip()
        except (OSError, ValueError) as exc:
            # 坏 JSON 和「没写过」是两回事。静默退回老路的样子和正常一模一样，
            # 而新片子的 mp4 不在 git 里，老路的链接对它就是 404——要出声。
            print(f"[成片链接] {meta_f} 读不出来（{exc}），退回 jsDelivr 老路")
    if video_url:
        print(f"[成片链接] Release（render.json 的 video_url）：{video_url}")
    else:
        # 没有 video_url 的走老路：存量已发的包（成片还在 git 里）不重推，
        # 但它们**重推时**靠这条老路拿到当年那条链接——别删。
        #
        # 老路当年为什么选 jsDelivr（这段账不过期）：原来这里写的是
        # github.com/<repo>/raw/main/…，它 302 跳到 raw.githubusercontent.com——
        # 那台机器国内既没有节点也没有 CDN，点开要等很久；而同一封推送里的
        # 图片一直是好的，因为图片走的是 jsDelivr（Cloudflare 边缘）。
        # 成片 7 MB 上下，在 jsDelivr 单文件 20 MB 的限制内，Content-Type 也
        # 确实是 video/mp4（试过）。写成 @main 是为了让 pin_asset_revision
        # 顺手把它和图片一起钉到本次 commit 上：钉住之后 jsDelivr 给的是
        # max-age=31536000, immutable，边缘缓存一直命中；@main 只有短 TTL，
        # 而且成片被覆盖之后，老推送里的链接会指向新片子。
        video_url = f"{jsdelivr_base(_REPOSITORY)}/{rel}/{video_name}"
    # 复制页的按钮只在链接确认可达时才放进推送。**GitHub Pages 只服务 main**，
    # 特性分支上生成的包它永远取不到，按钮点开就是 404——微信那条消息发出去
    # 就收不回来。赛程那条线早就这么做了（cmd_schedule 调 live_copy_page_url），
    # 解说片这条却把 URL 硬写在这儿：cli.py 里 `live_copy_page_url` 甚至已经
    # import 了却没人用，是道装了一半的闸。
    #
    # 默认值用哨兵而不是 None：不传＝保持老行为（自己拼 URL），传 None＝
    # 调用方探过了、探不到，别放按钮。两者必须分得开，否则「没探」会被当成
    # 「探过了没有」，按钮就无声消失了——正文里那段文案的唯一出口。
    if isinstance(copy_url, _Unset):
        copy_url = f"{_PAGES_URL}/{rel}/copy.html"
    # The raw MP4 opens on its cold-open match frame. A selected cover must
    # also be the player's poster, using the identical rendered slide asset.
    if (_OPENINGS.get(outdir.name) or {}).get("playback_cover"):
        from ..render.video_page import video_page

        # Pages publishes HTML only. The cover image belongs on the image
        # CDN; reviewed packages may pin it to an immutable cover revision.
        poster_url = str(render_meta.get("cover_url") or
                         f"{jsdelivr_base(_REPOSITORY)}/{rel}/slide_00.jpg")
        (outdir / "watch.html").write_text(
            video_page(title=segments[0].title.replace("\n", " · "),
                       video_url=video_url, poster_url=poster_url),
            encoding="utf-8",
        )
        video_url = f"{_PAGES_URL}/{rel}/watch.html"
    # 药丸写栏目名、按钮写「▶ 打开竖版成片」——都由 knowledge_push_html_from_parts
    # 自己出（2026-09-27 UI 评审 WP2：同一栏目的剪辑片推送和这条原来长得不一样，
    # 正是因为这两段文字是从这儿传进去的）。
    #
    # ⚠️ 栏目名**按这一条自己的登记传**，不吃那边的默认值：撤掉的「开球之前」名下
    # 还有 9 条已发的（`_ARCHIVED_DECKS`），重渲时药丸要印当年那个栏目，而不是
    # 「网球有故事」（WP2 复核；原来药丸写的是中性的「知识解说视频」，不会错栏目）。
    # 产物目录名就是 slug（`output/<日期>/explainer/<slug>/`）。
    return knowledge_push_html_from_parts(
        image_urls=[
            f"{jsdelivr_base(_REPOSITORY)}/{rel}/{name}"
            for name in slides
        ],
        xhs_text=xhs_text,
        copy_url=copy_url,
        video_url=video_url,
        column=explainer_column(outdir.name),
    )


def explainer_xiaohongshu(
    story, segments: Sequence[ExplainerSegment], date_label: str
) -> str:
    """Write the Xiaohongshu caption for a finished explainer.

    Follows the daily post's shape — emoji headline, hook, the beats as
    sections, then the question and the sign-off — so a viewer who follows the
    account reads the same voice whichever format they land on. Every line
    comes from the beats themselves; nothing is invented for the caption.
    """
    from ..render.copy_title import compact_copy_title, publication_hook  # noqa: PLC0415

    closer = segments[-1]
    column = explainer_column(story.slug)
    question = closer.question or "你怎么看？"

    # Circled numerals rather than plain digits: the slides are numbered the
    # same way, so the caption reads as the same object.
    circled = ("1️⃣", "2️⃣", "3️⃣", "4️⃣", "5️⃣", "6️⃣", "7️⃣", "8️⃣", "9️⃣")
    # The cover is the question, not a section — the caption already opens
    # with it, so numbering starts at the first real beat.
    beats = [seg for seg in segments if seg.kind != "cover"]
    sections = []
    for index, segment in enumerate(beats):
        marker = circled[index] if index < len(circled) else f"{index + 1}."
        bullets = "\n".join(f"· {point}" for point in segment.points)
        sections.append(f"{marker} {segment.label}：{segment.title}\n{bullets}")

    caption = _CAPTIONS.get(story.slug) or {}
    hook = caption.get("hook") or ""
    tags = " ".join(f"#{tag}" for tag in caption.get("tags") or _DEFAULT_TAGS)
    # Keep invalid draft metadata inspectable by preflight. Actual copy pages
    # validate this complete prefix+hook before they can become publication.
    title = f"{date_label}{column}|" + compact_copy_title(publication_hook(story.slug, story.title))
    return with_campaign_tags(
        f"{title}\n\n"
        + (f"{hook}\n\n" if hook else "")
        + "\n\n".join(sections)
        + "\n\n💬 留个答案\n"
        f"{question}\n\n"
        f"这里是 @网球时差｜{column}。\n\n"
        f"{tags}"
    )

