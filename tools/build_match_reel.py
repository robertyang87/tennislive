#!/usr/bin/env python3
"""把一条官方集锦剪成 3:4 的竖版短片：只留高光、中文解说、字幕、封面。

两段式，因为**选段必须靠眼睛**：

    probe   下载源片 → 出场景切点 + 一张缩略图墙（带时间码）→ 提交进仓库
            人（或我）看着这张图挑出要哪几段、每段横向裁在哪儿
    render  按 spec.json 剪 → 裁 3:4 → 合成中文解说 → 烧字幕 → 加封面 → 成片

## 哪几步必须在 GitHub Actions 上跑——**只有下载**

**沙箱的 IP 被 YouTube 挡了**：yt-dlp 拿得到清单和格式表（走 android_vr 的
player API），一取媒体就 403；用真 Chromium 打开播放页，页面直接是
「Our systems have detected unusual traffic from your computer network」，
`playabilityStatus` = `UNPLAYABLE`。这不是「视频不存在」，是**这台机器不让下**
——又一次「空结果先自证是真空」。

⚠️ **这儿原来还跟着一句「edge-tts 同理，本地取不到」，2026-08-05 证伪了。**
真跑一次报的是 `CERTIFICATE_VERIFY_FAILED: self-signed certificate`——不是被挡，
是沙箱出网走一个做 TLS 拦截的代理，而 edge-tts 认 certifi 自带的根证书。
挂上代理那张 CA 当场就通（`tennislive.localca`，`main()` 自动调，
runner 上没有那个文件、是 no-op 且不出声）。

**那句话是推出来的，不是量出来的**——「排除了 A 和 B 不等于就是 C」的又一次，
而它躺在这儿被当了很久的判据。代价：`--check-narration` 本来就一个源片字节都
不碰，却一直为了合语音上 runner 跑一趟。现在本地 29 秒。

所以现在只有三件事非 runner 不可：**下源片、抓新帧、出成片**。

- 查旁白：本地 `render --check-narration`，**29 秒**
- 封面（钩子/字号/版式/暗角/focus）：本地 `tools/render_cover_local.py`，**7 秒**
  ——素材落在 `output/<date>/reel/<slug>/cover_src/` 并进仓库，见 `COVER_SRC_DIR`

## 裁剪：横向裁到 3:4，不是加模糊边

1920×1080 裁成 3:4 就是 **810×1080**，再放大到 1080×1440。网球转播的主机位
在底线后方架高，球场是个左右对称的梯形，两个人大部分时间都在画面中间三分之一
里——所以中间裁得住。裁掉的是两侧的双打边线外沿和看台。

**每一段的横向中心单独给**（`cx`，0~1 的比例）。防的是那种一方跑到边线外
接球的镜头：整段用一个中心会把人裁掉半个身子。挑段的时候看着缩略图墙定。

## 慢在哪，要量出来

render 每一步都记时间，末尾按耗时排一张表（`report_timings()`）。这条流水线
一度在 runner 上跑七分半，我照着直觉猜是 `-preset slow` 太狠——量出来第一名
是**每段都从第 0 秒解码整条源片**（`-ss` 放在 `-i` 后面）。同一段 19.2s → 6.2s，
而且那个写法还让跟踪的 `sendcmd` 全部空放（见 `cut_segment`）。

四核沙箱上、67 秒素材、十一段（无旁白，本地取不到 TTS）：

    改前 318.2s                      改后 142.4s
      分段编码 184.1s  57.9%           烧字幕+成片 71.7s  50.3%
      烧字幕+成片 69.8s 21.9%          分段编码   59.5s  41.8%
      跟踪抽帧  53.1s  16.7%           跟踪抽帧    5.5s   3.8%

外加混音那一步（要有旁白才走到，单独量的）20.3s → 1.35s：它产出的是个 m4a，
却在默认参数下把整条画面重编了一遍。

**那一轮里成片那一步（当时是 preset slow / crf 18）一个字没动**——省时间先从
中间产物和重复解码上省，别一上来就动最后交出去的那一份。

⚠️ 后来这句话只剩一半成立，别照着它推：**`crf 18` 至今一个字没动**，而
**preset 2026-08-14 按实测从 `slow` 换成了 `medium`**（那一步是整趟 render 里
最大的一块：423.7s / 862s；量下来快 28~38%、大 1.6~6.1%、PSNR 差 0.04~0.18 dB）。
两张对照表和为什么当年只能是 `slow`，都写在 `FINAL_PRESET` 上面。

## 字幕位置沿用解说片那一套

`explainer.py` 里那组常量（上锚、`MarginV=1524`、左右各 150px、字号 68）是
量真成片量出来的：躲开小红书/抖音底部的文案区与 home 条，也躲开右侧那列
点赞收藏评论。这里直接 import 过来，不重新拍一组数字。

用法：

    # 第一步：下载 + 出缩略图墙（在 Actions 上）
    python tools/build_match_reel.py probe --url "https://www.youtube.com/watch?v=..." \\
        --outdir output/2026-07-28/reel/nishikori-shang

    # 第二步：按 spec 出成片
    python tools/build_match_reel.py render --spec specs/nishikori-shang.json \\
        --outdir output/2026-07-28/reel/nishikori-shang
"""

from __future__ import annotations

import argparse
import json
import math
import os
import re
import hashlib
import shutil
import subprocess
import sys
import time
from contextlib import contextmanager, nullcontext
from concurrent.futures import ThreadPoolExecutor
from dataclasses import dataclass, replace
from fractions import Fraction
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "src"))

from render_story_info_band import (  # noqa: E402
    STORY_LABEL_LEGACY_MAX_SECONDS, STORY_LABEL_MAX_SECONDS, STORY_LABEL_PAD,
)

import narrated_audio_mode  # noqa: E402
import reviewed_effects_mode  # noqa: E402
import reel_source_audio_policy  # noqa: E402
import resolve_assets  # noqa: E402

from tennislive import localca  # noqa: E402
from tennislive import topbar_style  # noqa: E402
from tennislive.design_tokens import BRAND_HEAD_FAMILY, UPRIGHT_LABEL_FAMILY, UPRIGHT_WIDTH  # noqa: E402
from tennislive.video import outro_page  # noqa: E402
from tennislive.video import azure_tts  # noqa: E402
from tennislive.video.watermark import (  # noqa: E402
    BRAND_ICON_PX,
    TOPIC_INK_TOP_PX,
    TOPIC_TEXT_PX,
    WATERMARK_OFF_COLUMNS,
    WATERMARK_SHADOW_PAD,
    brand_watermark,
    column_wants_watermark as _column_wants_watermark,
    watermark_xy as _watermark_xy,
)
from tennislive.video.explainer import (  # noqa: E402
    CARD_H,
    CARD_TOP,
    VIDEO_H as _EXPLAINER_H,
    VIDEO_W,
    _BAND_COLOR,
    _ASS_MARGIN_H,
    _ASS_MARGIN_V,
    _ASS_SIZE,
    _SUB_LONELY,
    _SUB_MAX,
    _best_break,
    ass_row_size,
    _sub_display,
    _sub_width,
    crosses_hard_break,
    overwide_clauses,
    subtitle_lines,
    readable,
    speakable,
    all_single_char_segments,
    word_split_report,
    subtitle_cues,
    is_bilingual_cue,
    write_subtitles,
)
from tennislive.video.subtitle_text import (  # noqa: E402
    drop_punctuation,
    same_line_as_printed,
)
from tennislive.video.topbar_icon import COURT, icon_ass  # noqa: E402

# **成片帧率跟着源片走，不要硬定 30。** 这份华盛顿的官方集锦是 25 fps，
# 而滤镜链里写死 `fps=30`：25 和 30 的比是 5:6，于是每 5 帧就复制一帧，
# 一秒卡五次。更糟的是它和横摇**不同频**——画面内容 25 Hz 前进，裁切窗口
# 30 Hz 平移，同一帧里两种节奏，看着就是"顿一下、飘一下"。
# 复制出来的帧还查不出来：裁切位置每帧都在变，两帧的**像素**并不相同
# （2099 帧里逐帧比对，完全相同的 0 帧），只有比源片和成片的帧率才看得出。
# 这是「兜底和默认值出事的时候不吭声」的又一例：`fps=` 从不报错，只是默默补帧。
FPS = 30            # 兜底值；render 开跑时按源片改写（见 resolve_fps）
FPS_EXPR = "30"     # 传给 ffmpeg 的那份，保留分数形式（29.97 是 30000/1001）
# 3:4 的裁切窗口。**按源片实际高度算，不是写死 1080**——`resolve_crop()` 在
# render 开跑时改写这两个值。原来这里写死 1080，而源片有时只下到 360p，
# `crop=810:1080` 直接被 ffmpeg 拒掉；那句「源片不是 1080 高，裁剪按等比换算」
# 的提示只打印，从来没真的换算过（注释和行为对不上，跑起来才炸）。
CROP_H = 1080
CROP_W = 810
# 裁切窗口在源片里的纵向落点。横幅源片恒为 0（窗口高度就是源片高度，没得挪）；
# **竖版源片才用得上**——那种源片宽度顶满、要在高度上取一段，见 `resolve_crop`。
CROP_Y = 0
# 版式：full=全出血（现行默认），band=带式（spec 顶层 `"layout": "band"`）。
# `resolve_crop()` 在 render 开跑时按 spec 改写；带式的账见下面那组 BAND_* 常量。
LAYOUT = "full"
# **成片是 3:4（1080×1440），不是 9:16。** 定这个画幅的理由是「尽可能多保住主体」：
#
# - 小红书的视频**静态展示就是 3:4**。9:16 的成片在信息流里会被裁掉上下两条，
#   海报的台头、比分、赛事行首当其冲——而那几行正是让人看懂这是哪一场的东西
# - 从 1920×1080 的源片里取窗口，9:16 只有 **608px 宽**，3:4 有 **810px 宽**，
#   多 33% 的球场。球飞到两边出画、窗口中心偏一点就丢半个场，这两件事同时缓解
#
# 代价是抖音/视频号播放时不铺满，上下留黑边——两边权衡下来，
# 主体完整比铺满更要紧。解说片那条线仍是 9:16 画布 + 3:4 卡（`_EXPLAINER_H`），
# 两条线的画幅是分开的，别互相牵动。
VIDEO_H = CARD_H                    # 1080 宽下 3:4 的高 = 1440
# 字幕的上锚要跟着画布重算，不能沿用解说片那个 1524：那是在 1920 画布里、
# 卡底（1680）往上 156px。这里整幅画布就是那张卡，所以同样是「卡底往上 156」，
# 换算过来是 1440-156=1284。**保的是同一个物理位置**——量出来的那组数没变。
_REEL_MARGIN_V = VIDEO_H - (CARD_TOP + CARD_H - _ASS_MARGIN_V)

# ⭐ 带式版式（spec 顶层 `"layout": "band"`）。账号所有者 2026-08-27 为美网定的：
# 「字幕和顶栏可以放到画面外，保持 3:4」——外框仍是 1080×1440（海报、推送、
# 平台显示全不变），里面拆三条带：顶带放顶栏、中间放 6:5 的宽画面、底带放字幕。
#
# 为什么是 9:8（2026-08-31 从 6:5 收窄，账号所有者「下半部分黑的地方很多」）：
# 6:5 当年的推导是「窗口 ≥1272px 才能同时含住记分条左缘 98 和球场近端右边线
# ~1370」——**那是居中纠正之前的账**。定案的带式是「窗口居中（cx=0.5）＋
# 记分条回贴」，板本来就被窗口左缘裁掉、靠回贴补，所以真正约束窗口的只有
# 球场本身 [~550, ~1370]：9:8 的居中窗口是源片 [352.5, 1567.5]，两侧各留
# ~197px（6:5 是 240px），球场整个在内。画面带 900 → 960（+60px 画面），
# 底带 408 → 348，底部死黑少一截。回贴的缩放比 `VIDEO_W / CROP_W` 是推导的，
# 比例一改它自己跟着走。全部实测和各档对比图在
# docs/us-open-scoreboard-aspect.md，别按感觉调这几个数。
#
# 不写 layout 的 spec 走原全出血路径，一个字节都不变——巡回赛片子零影响。
BAND_PIC_RATIO = 9 / 8      # 画面带的源片窗口画幅（宽:高）
BAND_TOP = 132              # 历史带式取景保持原样；紧凑顶栏仍落在带内
BAND_PIC_H = 960            # 9:8 窗口缩到 1080 宽的高（1080 ÷ 9×8）
BAND_BG = "0x0D1016"        # 带底色：近黑偏蓝，接美网深蓝但不抢画面
# ⚠️ 带式的窗口也**居中**（默认 cx=0.5，和全出血同一个值）。第一版把默认
# 窗口左移到 0.385 去「含住」左下的记分条，账号所有者当场纠正：「不要偏离
# 中心的」——球场被推到窗内 66%，左边三分之一全是看台和裁判椅。居中之后
# 记分条会被窗口左缘裁到（板 [104,616]、居中窗口左缘 312），所以带式的
# 记分条走**回贴**：`score_inset` 从同一帧把整条板抠出来（spec 的 `scorebox`
# 给坐标）**按原比例**贴回左下，纵坐标不动，逐帧天然同步。⚠️ 原比例贴必然比
# 窗口天然含住的那一条宽（这条片子多 173px，盖的是真球场）——2026-08-28 试过
# 缩小和不贴两条路，都被否掉（一条读不出字、一条名字被裁），最后按账号所有者
# 定的「按板的实际大小裁、原比例贴、纵坐标不变」回到这里。全部实测和被否掉的
# 两条记在 cut_segment 的回贴那一段。
# 近景镜头实测板也在同一位置（92.5/94.5s 两格放大核过），所以混着近景的段
# 照样能开；板真的会消失的段（回放/采访切走）别开，残条警告会替人看着。
#
# 带式下字幕锚进底带：画面带底边 132+960=1092，再留 32px 呼吸 → 1124。
# 单行 68px 到 ~1192；双语 quote 两行到 ~1285，仍贴在平台底部 UI 区（~1290 起）
# 之上——**这也是字幕没有跟着放大的原因**：76px 的两行 quote 会压进 UI 区。
BAND_MARGIN_V = BAND_TOP + BAND_PIC_H + 32
# 带式的品牌脚注：底带在字幕之下还剩一段死黑（双语 quote 最坏到 ~1274，
# 帧底 1440）。脚注（球标 + 「网球时差 · 赛场之上」，小、压暗）放在那一段里，
# 给底带一个收束、顺手补一次品牌露出。只在带式渲，全出血路径一个字节不变。
# 竖直中心 1330 是算出来的：双语 quote 两行（78+68px）从 1124 到 ~1274，
# 脚注条高 ~44px 从 1308 起——离 quote 底边还有 34px；抖音的进度条在 ~1400
# 以下，也不压着。微信（主渠道）的播放器不盖视频，整条脚注都看得见。
BAND_FOOT_Y = 1330          # 脚注条的**竖直中心**（贴的时候按条高换算左上角）
BAND_FOOT_PX = 30           # 文字字号；球标高度跟着它走（~44px）
BAND_FOOT_COLOUR = (148, 163, 156)  # 压暗的灰绿——脚注是注脚，不抢字幕

# 可选的比赛信息顶栏。它只给「赛场之上」需要持续交代比赛背景的片子启用：
# 封面仍然完整铺满，比赛画面从封面之后开始放进这个独立的信息带，片尾品牌页
# 则恢复原来的完整画面，不把「关注网球时差」和比赛信息混在一起。
#
# 2026-10-25 账号所有者确认：首行40，次行38/比分40不缩；两行紧贴、透明底。
# 统一字形描边和柔影由 topbar_style 提供，80px 内收住顶栏。
TOPBAR_H = topbar_style.HEIGHT
TOPBAR_HEAD_FONT = BRAND_HEAD_FAMILY          # 和封面 storytitle 同一支标题字体
TOPBAR_BODY_FONT = UPRIGHT_LABEL_FAMILY  # 第二行只负责清楚读信息
TOPBAR_HEAD_SIZE = topbar_style.HEAD_SIZE
TOPBAR_BODY_SIZE = topbar_style.BODY_SIZE
TOPBAR_HEAD_TOP = topbar_style.HEAD_TOP
TOPBAR_BODY_TOP = topbar_style.BODY_TOP
TOPBAR_MARGIN_H = 48

#: 比分数字的字体和字号。**两条线共用同一支**——账号所有者 2026-08-18 拿
#: "赛后开麦"的顶栏截图跟这条线对比之后要求"改成和赛后开麦一样"，所以这里和
#: `build_interview_clip.py` 的 `_ASS_NAME["num"]` / `_SCORE_PX` 必须一起改。
#:
#: ⚠️⚠️⚠️ **2026-08-29 又换了一次：`Noto Sans CJK SC` → `TL Score`。**
#: 同一天下午账号所有者要求「输掉那一盘的分数的数字需要再细一点，和加粗的
#: 区分开」。而**系统的 `fonts-noto-cjk` 只有 Regular 和 Bold 两档**，Light 在
#: `fonts-noto-cjk-extra` 里（几百 MB）——所以三档做成了仓库里的小文件：
#: `assets/fonts/TLScore-{Light,Regular,Bold}.ttf`，从 `NotoSansSC[wght]`
#: 实例化，只留 ASCII ＋ 全角括号，**三个加起来约 200 KB**。
#: 它们就在 `fontsdir=assets/fonts` 里，所以 libass 直接认得；`\b300` 实测能
#: 挑到 Light 那一档（`\b0` 墨 3143 / `\b300` 2141 / `\b1` 4773）。
#: ⚠️ **顺带把这条线对 apt 的依赖去掉了**：比分数字不再靠机器上装没装
#: `fonts-noto-cjk`，本地和 CI 读的是同一批文件。
#:
#: 下面这段是上一次换字体的账（Barlow → Noto Sans CJK SC），仍然成立——
#: `TL Score` 就是 `NotoSansSC` 的实例化，和 `Noto Sans CJK SC` 同一套设计。
#: ⚠️ **2026-08-29 从 Barlow Condensed SemiBold 换成 Noto Sans CJK SC。**
#: 账号所有者指着美网那张官方赛果图：「比分的数字字体都用这种，**包括以后
#: 所有视频里的其他地方的比分都用这种字体**，赢的一盘的加粗」。
#:
#: **换哪一支是量出来的**：把参考图那个粗「6」和细「3」的墨迹二值化、归一到
#: 200×200，跟手上每一支字体逐个算 IoU——
#:     粗 6：Noto Sans CJK SC **0.719** ｜ 我们封面在用的 NotoSansSC-sub 0.716
#:           ｜ Barlow Condensed SemiBold 0.689
#:     细 3：Noto Sans CJK SC **0.640** ｜ NotoSansSC-sub 0.641
#:           ｜ Barlow Condensed SemiBold **0.440**
#: 也就是说 **Noto Sans CJK SC 和封面那支是同一套设计**（差 0.003），
#: 顶栏和封面从此不会再是两种数字。
#:
#: ⚠️ **不用 `Noto Sans`（fonts-noto-core 那支）**，尽管它在粗 6 上更高
#: （0.790）：① 细 3 只有 0.581，两档合起来不如 CJK SC；② `match-reel.yml`
#: **只装了 `fonts-noto-cjk`，没装 `fonts-noto-core`**，写上去 libass 会静静
#: 换一支——而"换掉了"和"就是这么渲的"在成片上长得一模一样。
#:
#: 字号从 44 收到 40：Barlow 是窄身，44 是给它补的；Noto Sans CJK SC 同字号
#: 宽 14%（实测 80px 下 210px vs 240px），照抄 44 会把顶栏第二行撑出去。
TOPBAR_SCORE_FONT = "TL Score"
TOPBAR_SCORE_SIZE = topbar_style.SCORE_SIZE

# **源片自己烧了记分条时，字幕要让开它。**
#
# 以前没撞过是因为运气：16:9 的转播源片把记分条放在左下，而 3:4 的窗口只取中间
# 42% 宽，整块被裁掉了。Tennis TV 的**竖版**短片不一样——画幅本来就是竖的，
# 记分条烧在左下，量出来占 y 1281~1439，而字幕上锚正好是 1284：两层白字叠在
# 一起，四帧抽出来帧帧都中。
#
# 这个数是**源片的属性**，不是画幅的属性，所以放在 spec 里（`subtitle_top`），
# 默认沿用 `_REEL_MARGIN_V`。给了就把字幕整体抬到记分条上沿之上。
# **别改成自动检测**：记分条的位置、颜色、是否存在都随播出方变，检测不到时
# 会悄悄退回原位——又是「兜底出事的时候不吭声」。让写 spec 的人量一次、写死。
#
# **这是特例，不是新默认**（账号所有者定的）：只有自带记分条的源片才写这个
# 字段，版式本身照旧。判据在 `test_源片自己烧了记分条时字幕要让开` 里两头钉着
# ——默认值不许改，别的 spec 不许跟着写。
# 低于这个高度的源片不值得做成片：裁成 3:4 再放到 1080 宽是放大好几倍。
MIN_SOURCE_H = 700
# 封面**没有配音时**停多久——「赛场之上」走的就是这一档（它不给封面配音）。
# **2.6 秒太长**：账号所有者「好多人以为是图片不是视频」。封面同时是信息流里的
# 缩略图，点进来的人已经看过它了；画面迟迟不动，第一反应是「这是张图」，划走。
# 1.2 秒够读完两行钩子加一行比分，又能让第一个回合立刻接上。
#
# 「网球有故事」那条线不一样：它给封面配音，封面停多久跟着配音走（`cover_length`），
# 这个数用不上。**两条线别互相牵动**——判据见 `test_封面跟着配音走只给网球有故事`。
COVER_SECONDS = 1.2
# 说完之后留的那口气。贴着最后一个字切，末尾辅音会被 concat 的边界削掉。
COVER_TAIL = 0.25

# ── 片尾品牌页 ────────────────────────────────────────────────────────────
# 账号所有者 2026-08-05：「每个视频最后都加一页并配上关注的口播」
# 「**要突出「网球时差」**」「**给大家强化记忆**」「最后最好有一个动效出来这一屏」。
#
# **这句话全站只有一个出处。** 写进每条 spec 的话，二十几条里迟早有一条被改
# 成别的措辞，而那正是「强化记忆」最怕的事——记忆靠的是每条片子结尾**一模一样**
# 的那一下。同理它也不该由命令行传（`push` 那几个字段栽过这个跟头：工作流的
# 默认值挂着上一条片子的，漏传一项就拿另一场球的标题发出去）。
#
# ⚠️ **这两个值的出处在 `outro_page`，不在这儿**——解说片那条线（每日网球知识
# / 网球有故事 / 开球之前）也要用同一句同一档，各写一份必分叉，而
# 「强化记忆」最怕的就是几条线的结尾不一样。这儿只是取个短名字。
OUTRO_NARRATION = outro_page.NARRATION
OUTRO_TAIL = outro_page.TAIL
# 封面海报**要进仓库**：推送正文的第一屏就是它（布局照着知识解说那条推送来），
# 微信里要能直接看到这是谁打谁、几比几。以前它叫 `_cover.jpg`、下划线开头，
# 被"丢掉中间物"那步删掉了——于是推送里一张图都没有，只有两个按钮。
POSTER_NAME = "poster.jpg"
#: 数据统计对照图的文件名——`push_reel.py` 里有一份同名同值的常量，
#: `test_数据图文件名两处要同源` 钉住两边不会各写各的。
STAT_CARD_NAME = "stat_card.jpg"
# 段落里写 `"stat_card": true` 就是「把这张数据图剪进片子当一段整屏证据」。
# parse_segments 先把它当成 image 段、路径填这个占位符（dry-run 那一刻图还没渲），
# render 在切段之前把图渲出来再把占位符换成真路径（`_materialize_stat_card`）。
# 来路：2026-09-03 review——131 条 spec 带完整 stats，**0 条**烧进片子：数据图
# 一直是渲完成片之后才出的推送图，证据只被「说」出来、从不「亮」出来。
STAT_CARD_PLACEHOLDER = "<stat_card>"
# 章节卡 / 论点卡（review 路线 ⑤）：段落里写 `"title_card": "一句话"`（可带
# `"kicker": "01"`），render 在切段之前用 tools/render_title_card.py 现渲一张
# 深底大字卡当整屏段。占位符后面跟着那句话的 JSON——每段的字不一样，
# 一个常量占位符认不出是哪一张。
TITLE_CARD_PREFIX = "<title_card>"
# 本片把章节卡品牌下移之后，字幕必须改下锚，两行才长在品牌上方。
# 96 是 subtitle_bottom 允许的最小值：文字底边在 y=1344，品牌 bottom=28、
# 高 40px 时顶边在 y=1372，间距约 28px。上锚两行中文会落到 y≈1380，盖住品牌。
TITLE_CARD_SUBTITLE_BOTTOM = 96
#: 封面素材（抓下来的帧、抠好的人）落在这儿，**跟着产物一起进仓库**。
#
# **它买的是「封面返工不用上 runner」。** 量出来的账（shang-rublev，2026-08-05）：
# 一条片子从 probe 到成片 98 分钟，其中 01:34→02:05 那 31 分钟**全花在封面上**
# ——两趟 `mode=cover` 加一趟因为封面变了而重跑的 `render`。而那三趟里真正
# 改动的只有钩子文案、暗角开关和一次换帧，**渲出来的 HTML 变了，帧没变**。
#
# 之所以非上 runner 不可，只有一个原因：`frame_at` 要从 `source.mp4` 抓，
# 而源片下不动（沙箱 IP 被 YouTube 挡）且渲完就删。把抓下来的那一帧留住，
# 这条链就断了——`tools/render_cover_local.py` 在沙箱里渲同一张海报，
# **实测 6.9 秒**，对比一趟 `mode=cover` 的 2 分 03 秒 run 加上大约 8 分钟往返。
#
# 代价是仓库每条片子多 0.3~3 MB（一张 JPEG 帧，cutout 版式另加两张带 alpha 的
# PNG）——相对同目录下 40~95 MB 的成片是 1~5%。这是个**认领过的取舍**，
# 不是漏删的中间物：判据在 `test_封面素材要留在仓库里`。
COVER_SRC_DIR = "cover_src"
# 2026-08-04 之前发出去的「赛场之上」封面，走的是 VS 版式（cutout / diagonal）。
# 那天账号所有者把这个栏目的封面改成一律 solo，**这些不重渲**：微信那条消息
# 发出去收不回来，为版式重跑一遍六分钟的 render 换不到任何东西。
#
# ⚠️ **只许减不许加。** 加一个名字进来就等于让一条新片子绕过新规矩，而它
# 不会报错——正是这张表要防的事。判据在
# `test_赛场之上的封面一律用solo`（这张表里的每个 slug 都必须真的是老片子，
# 而且必须真的是非 solo——写错一个名字，豁免就成了一盏恒真的绿灯）。
_LEGACY_VS_COVERS = frozenset({
    "eala-fernandez", "eala-osaka", "eala-svitolina", "potapova-venus",
    "wang-pareja", "wang-samsonova", "wong-brooksby", "wong-gea",
    "wong-lehecka",
})
# ⭐ 钩子写得太长、渲出来字号低于 `HOOK_TITLE_PX` 的存量 solo 封面。
# 账号所有者 2026-08-14 定下限之前发的，**已发的片子不为版式重渲**——
# 微信那条消息发出去收不回来。
#
# ⚠️ **只许减不许加。** 加一个名字进来就等于让一条新片子绕过新规矩，而它不会
# 报错。判据 `test_solo封面的钩子每行不许超过十个字` 会自检这张表：里面的每个
# slug 都必须真的存在、真的是 solo、而且真的还超着——写错一个名字，豁免就成了
# 一盏恒真的绿灯（`_LEGACY_VS_COVERS` 那条栽过的形状）。
#
# ⚠️ **2026-08-31 少了一条**：`hook_title_px` 原来按 `len()` 数字符，而那把尺
# 对半角是错的（见 `versus_poster.hook_line_width`）。改成按字位量之后
# `shang-darderi-montreal-2026`（钩子里有 `0比3`、`4比5` 这些半角数字）
# 渲出来正好是 94px、不再超着，自检当场要求把它删掉——**这不是放宽豁免，
# 是那条本来就没超**。
# 封面口播和海报钩子的字集重合度下界，见 `cover_voice_matches_hook_problem`。
# 量出来的：10 条存量全部 1.000（口播多出来的虚词本来就在句子别处出现过），
# 而真出过的那个错法（改了钩子没改口播）是 0.154——0.7 落在两档中间，
# 离两头都远。⚠️ 别改成逐字相同：那会误伤一半存量（印出来的和念出来的
# 天然差几个虚词）。
_COVER_VOICE_SIM_MIN = 0.7

_LEGACY_LONG_HOOKS = frozenset({
    "alexandrova-sabalenka", "anisimova-bartunkova", "bencic-eala",
    "bencic-townsend", "chwalinska-gibson", "cincinnati-story",
    "eala-mcnally", "eala-pegula-final", "eala-story",
    "eala-washington-story", "fernandez-andreeva", "fonseca-ruud",
    "fritz-jodar-final", "gauff-korneeva", "gauff-sakkari",
    "jodar-fils-montreal-qf", "landaluce-draper", "medvedev-zandschulp",
    "nakashima-jodar-montreal-sf", "noskova-mcnally", "osaka-fernandez",
    "osaka-mertens", "pegula-rakhimova", "rybakina-gauff-toronto-sf",
    "rybakina-kasatkina", "rybakina-li", "rybakina-osaka",
    "rybakina-samsonova", "shang-rublev",
    "shang-vallejo", "shelton-fonseca", "shelton-mensik",
    "shelton-nakashima-montreal-final", "shelton-tien-montreal-sf",
    "shnaider-pegula", "sonmez-kasatkina", "svitolina-alexandrova",
    "svitolina-anisimova", "swiatek-golubic", "swiatek-kostyuk",
    "swiatek-rybakina-toronto-final", "swiatek-shnaider",
    "swiatek-svitolina-toronto-sf", "tirante-fritz", "zhang-ostapenko",
    "zhang-sabalenka", "zverev-griekspoor",
    # 导入成片的封面是定版原件，钩子两行都超过 10 字；成片不走原生渲染器，不重渲。
    "tennis-money-story-2026",
})
# contain 模式横向保留多少。0.62 → 1920 宽的源片留 1190px，球员落在画面
# 19%~81% 之间都还在，缩到 1080 宽后有 980 高，占屏高一半——比整幅铺进来的
# 608 高大了六成。
CONTAIN_KEEP = 0.62
# 但 0.62 是**比例**，而它原来乘的是写死的 1920。854×480 的存档素材照这个
# 算出 529px 的窗口，再放到 1080 宽是**放大 2.04 倍**——而整幅不裁直接铺
# 只放大 1.26 倍。也就是说「裁一点让主体大些」在低清源片上会**倒过来**：
# 裁完更糊，而糊掉的正是主体。
#
# 所以 keep 有下限：横向放大不许超过这个倍数，顶到了就少裁一点，
# 一路少到整幅铺满为止。1920 的源片按 0.62 算出来是 1190 ≥ 800，
# **一格都不动**；只有低清素材才会被这条抬回去。
CONTAIN_MAX_UPSCALE = 1.35
# 原声压到多少。留一点现场声（球声、观众），但不能盖过中文解说。
BED_LOUD = 0.72   # 没人说话时的现场声
# 背景音乐相对现场声的音量。账号所有者 2026-08-28 定的 4.0%——它是**相对
# `BED_LOUD` 的比例**，不是喂给 ffmpeg 的裸增益：现场声本身放在 0.72 上，
# 音乐要听着是「现场声的 4%」，真正的增益就是 0.72×4% = 0.0288（−30.8 dB）。
# 写成比例而不是写死 0.0288，是因为改 BED_LOUD 的人不会想到还要改这儿。
# ⚠️⚠️ **而这条路默认不走**：账号所有者 2026-08-29 在两条路里选了第二条——
# 成片不带音乐，上传视频号／抖音之后在**平台自己的曲库**里加（不用重渲、
# 不用自己找授权）。烧进片子（`spec.music`）是**认领过才走的例外**，
# 判据 test_背景音乐默认走平台曲库不烧进片子。实现留着不删，它是那条例外的
# 现成能力。整段账在 CLAUDE.md「背景音乐走平台曲库，不烧进片子」。
MUSIC_GAIN_PCT = 4.0
MUSIC_FADE = 3.0  # 收尾淡出：音乐比片子长就会被 -shortest 一刀切断，很难听
# mute 段的地板音量（-26 dB）。量出来的账：宣传片配乐 mean 约 -15~-20 dB，
# 乘 0.05 落在 -41~-46 dB——比旁白（约 -22 dB）低约 20 dB（听感是底噪级的
# 「空气」），又稳稳高于 check_reel_landed 的 SILENCE_FLOOR_DB（-60）。
MUTE_FLOOR = 0.05
# ⭐ 三档音床（review 路线 ⑤，3.2 C-8）：每段可写 `"bed": "low" | "high"`，
# 不写就是中档（现场声原样进闪避）。乘在这一段自己的音轨上、再进全局的
# `BED_LOUD` 和闪避——闪避阈值一个字不动。low 给「旁白要压过一切」的段
# （复盘走势、数据那几句），high 给「让现场声顶上来」的段（赛点落地、
# 全场起立、握手）——纪录片的情绪几乎全在这几秒的现场声里，而它们原来
# 只有「原样」和「压到地板（mute）」两档。倍率是听着定的：0.5 把人声之外的
# 底噪退成背景，1.35 让欢呼顶到旁白同一档但不爆（BED_LOUD 0.72 × 1.35 ≈ 0.97）。
BED_TIERS = {"low": 0.5, "high": 1.35}
#: 现场声在成片里最轻会乘到多少（mute 除外）——probe 存逐块响度时按它决定哪些块
#: 值得留数（`probe_audio.encode_levels`），重放时比它还轻的段判不了、要出声。
QUIETEST_BED_GAIN = BED_LOUD * min(BED_TIERS.values())
# **段与段之间要淡入淡出，不能硬切。** 账号所有者：「音频和视频切换或转场的时候，
# 要有淡入淡出，而不是要突然一下从这里切过来，就是感觉给人的观感不好，或者听感
# 不好。」画面和**现场声**都要——现场声硬切时球场的底噪会「啪」地换一个，
# 比画面跳更刺耳。
#
# ⚠️ **第一版把它做成了「每段各自淡到黑再淡回来」，于是每个接缝中间都有一帧
# 全黑**——账号所有者的原话：「接缝画面的时候有轻微的闪烁」。量出来一点都不含糊，
# jodar-fritz 18 个接缝挨个采样，最黑的五个平均亮度 `0.0`（62.191s 那一帧是
# 整幅纯黑），谷值平均 8.3。**淡入淡出不等于淡到黑**：两段之间要的是**溶解**
# （前一段直接化进后一段），中间一帧黑都不许有。
#
# 现在的做法：每个 part 都比它在成片里占的时间**多切 `SEG_FADE` 秒**（多出来的
# 是源片的自然延续，从来没单独播过），拼接那一步用 `xfade`/`acrossfade` 把这
# 多出来的一段吃掉。于是**每一段在成片里仍然正好是 `seg.length` 秒**，旁白和
# 字幕的偏移一个字都不用改——这一条是故意的，见 `dissolve_filtergraph` 的
# 长度账。**最后一段不留尾巴**，所以总长仍然是 Σ seg.length，`check_reel_landed`
# 那句「画面总长 − 段落总长 ＝ 封面」照旧成立。
#
# 旁白**不参与**——它是拼接之后另混上去的，每句话自己有起止，淡它等于把开头
# 几个字吞掉。
#
# ⭐ 2026-10-27 从 0.18 秒拉长到 0.5 秒。账号所有者：「现在的转场过渡动画几乎没有，
# 特别生硬」。0.18 秒在 60 fps 上只有 11 帧，看上去和硬切差不多；0.5 秒是 30 帧，
# 化开、推、圈开都看得出是一个动作。数出自 `design_tokens.MOTION["video_dissolve_s"]`，
# 三条线共用，别在这儿另写一个数。
from tennislive.design_tokens import MOTION as _MOTION  # noqa: E402
SEG_FADE = float(_MOTION["video_dissolve_s"])
# 字卡/角标的入场动效：淡入时长（秒）和上浮距离（px）。见 _overlay_chain。
INSET_IN_SECS = 0.45
INSET_RISE_PX = 36
# Story-text is read, not "popped".  Its restrained motion is deliberately
# quicker and smaller than a stat sticker so the typography feels attached to
# the footage rather than arriving as another UI card.
EDITORIAL_IN_SECS = 0.28
EDITORIAL_RISE_PX = 14
#: 顶角（tl/tr）的 inset 要让开左上角那块常驻角标：角标块的底再加这一口气。
#: 2026-09-05 comeback-five-love-down：story_text 按合同贴 tr/pad 0.085 落在
#: y=92，而角标两行字占到 y≈125——贴图的标签一行正好压在「他们怎么赢回来的」
#: 上。合同（`docs/short-video-text-overlay-system.md`）是 2026-08-24 定的，
#: 角标 2026-09-01 才有；前提变了，位置得跟着让，而且要在代码里让——写进
#: 每条 spec 的 pad 里，下一条又会照合同抄 0.085。
INSET_WATERMARK_GAP_PX = 24
#: render() 按这条片子算出来的「顶角 inset 的 y 不许高过这里」；0 = 不画角标的
#: 栏目，照合同的 pad 贴。模块全局和 `LAYOUT` 同一个形状——cut_segment 那一层
#: 拿不到 spec。
_INSET_TOP_CLEAR_Y = 0
# **每一段的音轨都要压到同一个采样率**。`concat` + `-c copy` 只认第一个文件的
# 流参数：封面那段的 anullsrc 是 48k，而各分段跟着源片走 44.1k，于是 44.1k 的
# AAC 帧被当成 48k 播——整条现场声快 8.8%，音轨在画面还剩 5.7 秒时就播完了
# （69.9s 的画面配 64.3s 的音轨，64.3/69.9 = 0.9196 ≈ 44100/48000）。
# 它不报错，ffprobe 也只写着「48000」，只有把两个时长摆在一起才看得出来。
AUDIO_RATE = "48000"


def dissolve_filtergraph(lengths: list[float], fade: float,
                         rate: int = int(AUDIO_RATE),
                         transitions: list[str] | None = None) -> str:
    """把各段**溶解**着接起来的滤镜图（画面 `xfade`，现场声 `acrossfade`）。

    ### 长度账——这是这个函数存在的全部理由

    每个 part 文件都比它在成片里占的时间多 `fade` 秒（`cut_segment` 的 `tail`），
    **最后一段除外**。`xfade` 的输出长度是 `A + B - fade`，所以：

        acc₁ = (L₀+f) + (L₁+f) − f = L₀ + L₁ + f
        acc₂ = acc₁   + (L₂+f) − f = L₀ + L₁ + L₂ + f
        …
        accₙ = acc    +  Lₙ    − f = Σ Lᵢ          ← 末段没尾巴，那个 f 正好被吃掉

    也就是**总长和硬切时一模一样**，每一段的起点也一模一样。旁白的 `adelay`、
    字幕的 cue、`render.json` 里「画面总长 − 段落总长 ＝ 封面」那条恒等式，
    因此一处都不用改。要是给末段也留尾巴，总长会多出 `fade` 秒——那就得在
    别处补一刀 `-t`，而**一个数写两处必分叉**。

    `offset` 是溶解在**当前累积流**上开始的时刻，累积流的时间轴就是成片时间轴，
    所以它正是这一段的起点 Σ_{j<k} Lⱼ。

    `acrossfade` 没有 offset——它一律咬住前一路的**末尾**，而前一路的末尾正好
    是同一个窗口（accₖ 末尾 = Σ Lⱼ + f），两边对得上。

    ### 每一路音轨先钉回名义长度（2026-09-28）

    「前一路的末尾正好是同一个窗口」只在每个 part 的音轨**解出来正好** `Lⱼ + f` 时成立，
    而它不是：`-shortest` 在 `-ss` 落在两帧之间时截掉一两帧 AAC（BtbN 上 32 刀里 4 刀，
    −6~−29 ms），沙箱的 6.1 还会补满最后一帧（+2~+19 ms；实测第一路多 19 ms 的 part
    接上之后，第二路的现场声晚了 38.7 ms）。`acrossfade` 把这些零头一路累加，第 k 段的
    现场声就和画面、旁白、字幕错开 δₖ——第 12 段量到过 −70 ms。更贵的是 dry-run 那一头：
    `probe_audio` 预判数字静音时只能按 δ 的**最坏区间**取并集（每个 part 往负那头放宽
    1/fps ＋ 1 帧 AAC，十几段之后窗口宽出一秒），09-20~27 渲后静音红的 16 趟里，这一条
    区间一项就挡掉了一半的预判（同一份回放，dry-run 按区间硬拦 3 趟、按 δ≡0 硬拦 6 趟）。

    所以每一路进 `acrossfade` 之前先 `apad`＋`atrim` 按**样本数**钉成名义长度（多的截掉、
    少的补零——补的零落在溶解尾巴的最后几十毫秒，三角曲线在那里只剩不到两成的权重）：
    现场声的时间轴从此和画面同一本账，δ 恒为零，`probe_audio` 按名义起点摆、不再取区间。
    按样本数而不按时间戳：`atrim` 的 `end_sample` 数的是流过的样本，和解码器给不给
    起始 pts、补不补最后一帧无关。沙箱 6.1 实测三路脉冲对齐到 0.1 ms 以内；CI 的 BtbN
    由 `test_probe_audio.py::test_真cut_segment刀刀截短_溶解钉回名义长度_成片不漂` 压着
    （那九刀两版同刀同数地截短，拆掉这一钉就红）。
    `rate` 是 part 的音轨采样率（render 的每个 part 都是 `AUDIO_RATE`）。

    `transitions` 是每个接缝的画面动画（`tennislive.video.transitions` 的预设名，
    长度 n−1，第 k 个接进第 k 路）；不给就全是溶解。**只换形状不换时长**——
    上面那本长度账一个数都不动，现场声也照旧三角 `acrossfade`。
    """
    from tennislive.video import transitions as _tr  # noqa: PLC0415
    n = len(lengths)
    seams = list(transitions) if transitions is not None else [_tr.DEFAULT] * (n - 1)
    if len(seams) != max(n - 1, 0):
        raise ValueError(f"{n} 路要 {n - 1} 个接缝动画，给了 {len(seams)} 个")
    if n == 1:
        return "[0:v]null[vout];[0:a]anull[aout]"
    vparts, aparts = [], []
    for i, length in enumerate(lengths):
        samples = round((length + (fade if i < n - 1 else 0.0)) * rate)
        aparts.append(f"[{i}:a]apad=whole_len={samples},atrim=end_sample={samples}[ap{i}]")
    vprev, aprev, offset = "[0:v]", "[ap0]", 0.0
    for i in range(1, n):
        offset += lengths[i - 1]
        vout = "[vout]" if i == n - 1 else f"[vx{i}]"
        aout = "[aout]" if i == n - 1 else f"[ax{i}]"
        vparts.append(f"{vprev}[{i}:v]xfade=transition={_tr.xfade_transition(seams[i - 1])}:"
                      f"duration={fade}:offset={offset:.3f}{vout}")
        # `c1`/`c2` 都用三角曲线：默认那组是等功率的，两条现场声（球场底噪）
        # 叠在一起会在中间鼓一下——底噪不相干，等功率补的那一块是白给的。
        aparts.append(f"{aprev}[ap{i}]acrossfade=d={fade}:c1=tri:c2=tri{aout}")
        vprev, aprev = vout, aout
    return ";".join(vparts + aparts)


def duck_filtergraph(filters: list[str], voice_labels: list[str],
                     music: str = "", *, mute_original: bool = False, reviewed_bed: str = "",
                     preserve_source_audio: bool = False) -> str:
    """闪避的滤镜图：没人说话时现场声开到 `BED_LOUD`，解说一进来就压下去。

    **`[vk0]apad[vk]` 那一段不能省，而且不能只当它是个细节。**
    `sidechaincompress` **两路里任一路 EOF 就整个结束**，于是 `[duck]`
    只活到最后一句旁白说完，下游 `amix` 跟着收口——**整条现场声在那儿断掉**。

    九条已发的成片里**七条**结尾 1.95~4.50 秒完全没有声音：

        eala-fernandez −4.50s   wang-pareja −2.98s   hewitt-washington −2.97s
        wang-samsonova −2.66s   potapova-venus −2.64s
        wong-brooksby  −1.98s   eala-zheng     −1.95s

    被削掉的正是握手、庆祝、观众声那几秒——CLAUDE.md 里「收尾那句要提前起，
    从上一段就开始说、跨进末屏」保的就是这几秒，也就是整条片子的情绪落点。
    **而 ffmpeg 不报错**，成片时长看着也完全正常（画面是全长的），只有把
    视频流和音频流的时长摆在一起才看得见。又一次「兜底出事的时候不吭声」。

    `apad` 把 sidechain 补静音到无限长，压缩器就跟着 `[bed]` 走完。
    只补 `[vk0]`（喂给压缩器的那一路），`[vm]`（真正听见的那一路）不动。
    闪避行为一点没变：合成信号实测有旁白时 −38.1 dB、旁白说完 −24.0 dB。

    ⚠️ **这个 bug 被独立发现过两次**（main 上是「伊埃拉那条末段画面 11.5s、
    旁白 8.8s，成片最后 2.74 秒一点声音都没有，正好是拥抱教练那一下」）。
    两次的判据完全一样：**把音轨长度和画面长度摆在一起**。抽成函数是为了让
    判据能真跑一次混音——查源码里有没有 `apad` 防不住「它从来没工作过」。

    抽成函数是为了让判据能**真跑一次混音**：查源码文本的断言只能防「有人把它
    删了」，防不住「它从来没工作过」。
    """
    if preserve_source_audio:
        if music or mute_original or reviewed_bed:
            raise ValueError("保留现场原声不允许音乐、静音或替换音床")
        # Keep the source at unity, including under TTS. The existing foreground
        # review separately forbids narration over any audible English sentence.
        # duration=longest keeps cheers after the last (shorter) voice input.
        return ("[0:a]anull[bed];" + f"{';'.join(filters)};"
                f"{''.join(voice_labels)}amix=inputs={len(filters)}:normalize=0[voice];"
                "[bed][voice]amix=inputs=2:normalize=0:duration=longest:"
                "dropout_transition=0[out]")
    if reviewed_bed:
        # Speech-separated ball transients must stay audible under Chinese TTS.
        # Fixed native bed gain; no voice-driven compressor on reviewed effects.
        if music or mute_original:
            raise ValueError("审核击球床不允许额外音乐或静音原声模式")
        return (reviewed_bed + f"{';'.join(filters)};"
                f"{''.join(voice_labels)}amix=inputs={len(filters)}:normalize=0[voice];"
                "[bed][voice]amix=inputs=2:normalize=0:dropout_transition=0,asetpts=N/SR/TB[out]")
    # 音乐**不进闪避**：它已经在现场声的 4% 上，再让 sidechaincompress 压一道
    # 等于没有；而且喂进 sidechain 会把「有没有人说话」这个判据搅浑。它直接进
    # 最后那次 amix，和闪避完的现场声、解说三路相加。
    beds = "[duck][vm]" + ("[music]" if music else "")
    return (
        (reviewed_bed or ("anullsrc=r=48000:cl=stereo[bed];" if mute_original else f"[0:a]volume={BED_LOUD}[bed];"))
        + f"{';'.join(filters)};"
        f"{''.join(voice_labels)}amix=inputs={len(filters)}:normalize=0[voice];"
        f"[voice]asplit=2[vk0][vm];"
        f"[vk0]apad[vk];"
        f"[bed][vk]sidechaincompress=threshold=0.02:ratio=12:"
        f"attack=15:release=450:makeup=1[duck];"
        + (f"{music};" if music else "")
        + f"{beds}amix=inputs={2 + bool(music)}:normalize=0:"
        f"dropout_transition=0[out]"
    )


def native_mix_filtergraph(spec: dict, filters: list[str], voice_labels: list[str],
                          music: str = "", *, reviewed_bed: str = "") -> str:
    """Normal production adds TTS without altering the source's gain."""
    reel_source_audio_policy.validate(spec)
    return duck_filtergraph(
        filters, voice_labels, music,
        mute_original=narrated_audio_mode.enabled(spec), reviewed_bed=reviewed_bed,
        preserve_source_audio=reel_source_audio_policy.normal_source_audio(spec))


def music_chain(index: int, seconds: float, pct: float = MUSIC_GAIN_PCT) -> str:
    """背景音乐这一路的滤镜链：定量增益 + 收尾淡出。

    `pct` 是**相对现场声**的百分比（账号所有者定的 4.0%），所以真正的增益
    要乘上 `BED_LOUD`——现场声自己就放在那个刻度上。写死一个裸增益的话，
    哪天有人调 `BED_LOUD`，音乐和现场声的比例就静静地漂了。

    曲子**循环播放**铺满整条片子（`-stream_loop -1` 在输入那一层做，滤镜里
    的 `aloop` 要把整首歌缓存进内存）。所以这里按**片长**锚一个淡出，
    并用 `atrim` 给这一路封一个上界——循环之后输入是无限长的。
    """
    gain = BED_LOUD * pct / 100.0
    fade_from = max(0.0, seconds - MUSIC_FADE)
    # `atrim` 这个上界不能省：曲子是拿 `-stream_loop -1` 循环喂进来的，
    # 也就是**一条无限长的输入**。只靠输出那个 `-shortest` 去收，等于让
    # 整张滤镜图依赖一个下游行为；音乐这一路自己有上界，图才是收敛的。
    return (f"[{index}:a]atrim=end={seconds:.3f},volume={gain:.6f},"
            f"afade=t=out:st={fade_from:.2f}:d={MUSIC_FADE}[music]")


# 分段和封面都是**中间产物**：拼完之后整片还要以 crf 18 重编一次。在这里编到
# crf 17/preset slow，等于把画质编进一个马上要被重编的文件里。成片那一步的参数
# 没有跟着降。
#
# **中间产物要花的是比特，不是时间。** 这一版从 medium/crf 20 换成
# ultrafast/crf 12，方向看着反直觉（preset 更快、crf 更低），但两件事各管各的：
# preset 决定编码器**花多少时间**去找省比特的编法，crf 决定**留多少画质**。
# 中间段马上要被重编，省下来的比特一点用都没有——它唯一的作用是别把画质
# 提前丢掉。所以把 preset 推到最快、crf 压到很低：又快又更保真。
#
# 量出来的（10 秒 1080×1440/60fps 素材，四核，和沙箱同规格）：
#
#     中间段 preset/crf   中间编码   最终成片 SSIM   最终 PSNR
#     medium   / 20        14.73s      0.993110      47.09   ← 改前
#     veryfast / 18         7.33s      0.992667      46.43
#     ultrafast/ 16         2.76s      0.992025      47.22
#     ultrafast/ 12         2.92s      0.993212      48.01   ← 改后，又快又更像
#     （上界：不经中间段直接 slow/crf18   0.995223      49.52）
#     ⚠️ 这张表整张是那一轮量的，末行那个 `slow/crf18` 记的是**当时**成片那一步
#     的参数；成片 preset 2026-08-14 已经换成 `medium`（见 `FINAL_PRESET`）。
#     这里不重量：这一行只是当年给中间段定档时用的上界参照，结论（ultrafast/12
#     最好）跟成片走哪个 preset 无关。
#
# **5 倍快，而且最终成片比改前更接近源片**。runner 上分段编码那一栏是
# 176.7s（run 30624808733），按同样的比例落到 47s 上下。
#
# 解码 + 滤镜的地板是 2.10s/10s，也就是说改完之后编码本身只再加 2.4s——
# 再往这个方向推没有多少可省的了，下一个大头是成片那一步，而那一步不许动。
#
# 代价是中间段变大：同样 10 秒从 6.3 MB 涨到 38.5 MB。90 秒的片子于是多占
# ~700 MB（分段 ~350 MB，`-c copy` 拼出来的 `_video.mp4` 又是同样一份），
# 加上 392 MB 的源片，峰值 1.2 GB 上下——runner 有十几 GB 空余，吃得下。
# 它们在 `render` 末尾全被删掉（`part_*.mp4` / `_video.mp4` 那一行），
# 一个都不会进仓库；工作流那道「超过 8 MB 又不是成片就报错」的兜底也照旧
# 拦得住，真有一天忘了删，它会红。
#
# ⚠️ **两个调用点必须用同一组参数**（分段和封面），否则 `concat` + `-c copy`
# 会把两种流参数拼在一起。所以这两个常量在 `cut_segment` 和 `build_cover`
# 里都用，别只改一处。
PART_PRESET = "ultrafast"
PART_CRF = "12"

# 成片那一步的参数。**crf 一个字都不许动；preset 是另一件事，2026-08-14 按实测
# 调过一次（slow → medium）。**
#
# 两件事各管各的，别混成「编码参数」一坨：**preset 决定编码器花多少时间去找
# 省比特的编法，crf 决定留多少画质**。所以动 crf 是动画质，动 preset 是拿体积
# 换时间——下面分开记。
#
# ## crf 18：不许动
#
# 账号所有者 2026-07-29 定的：「不要舍弃画质，没有硬性要求 20mb」。
#
# 20 MB 是 jsDelivr 的单文件上限，超了就退回 raw。那**不是一条要满足的指标**——
# 这条线从来没有一条片子进得去：按实测码率（3315 / 3517 / 3779 kb/s 三条几乎
# 一样）算，20 MB 只够 44 秒，而已发的 69 秒和 83 秒那两条是 28.8 和 32.9 MB。
# 要真挤进去得把 crf 推到 23 上下，那是拿画质换一条通道，方向反了。
#
# 片长可以商量（大威那条从 2 分 38 秒剪到 1 分 35 秒，59 → 42.6 MB），
# **画质不商量**。判据落在 test_成片的编码参数不许为了压体积往下调。
#
# ## preset：slow → medium（2026-08-14）
#
# 来路：一趟 render 862s，其中 render 步 747s（87%），而**「烧字幕+成片」一步
# 就是 423.7s——占整趟 49%**，这条线上最大的一块，偏偏它从来没被量过。
# `slow` 当年不是拍的，它有一个真实约束：成片要塞进 git（100 MiB 服务端硬拒），
# 比特省一点就多一分进仓库的机会。**2026-08-13 起成片一律走 Release 附件
# （单个 2 GB、公开仓库下载不计流量额度），那个约束没了**，所以这笔账重算一遍。
#
# 量出来的。四核沙箱、**真素材**，照真实流水线的形状走：源片 → 裁 3:4 → 放大到
# 1080×1440 → `ultrafast/crf 12` 出中间产物 → 烧一份真 ASS 字幕 + crf 18 出成片。
# 时间取三趟（样本 ② 两趟）最小值；SSIM/PSNR 拿**成片对它自己那份输入**量
# （也就是加了字幕的中间产物——比对源片更干净地量出这一步丢了什么）：
#
#   样本 ① 多伦多看台实拍 16s / 25fps —— 人群，高细节高运动，最难编的那一头
#     preset      编码       体积      vs slow     SSIM       PSNR
#     slow      32.18s   14.32 MiB       —      0.990284   46.580   ← 改前
#     medium    19.81s   14.55 MiB    +1.6%     0.990254   46.536   ← 改后
#     fast      16.28s   15.08 MiB    +5.3%     0.990364   46.539
#     veryfast   7.91s   13.85 MiB    −3.3%     0.989273   45.731   ← 陷阱，见下
#
#   样本 ② 品牌片尾母版 12.9s / 60fps —— 图形、低运动量，另一头
#     slow      18.90s    2.34 MiB       —      0.998063   52.461   ← 改前
#     medium    13.66s    2.49 MiB    +6.1%     0.998016   52.278   ← 改后
#     fast      10.96s    2.41 MiB    +2.7%     0.997973   51.979
#     veryfast   6.26s    1.76 MiB   −24.9%     0.997346   49.705   ← 陷阱，见下
#
# 解码 + 字幕滤镜的地板只有 1.26s/16s（样本 ①），所以上面这些时间**几乎全是
# 编码本身**——比的就是 preset，没被别的东西稀释。
#
# **结论：slow → medium 快 28~38%，大 1.6~6.1%，画质量不出差别**——PSNR 差
# 0.04~0.18 dB、SSIM 差 3e-5~5e-5，都远在看得出来的量级以下。折到那 423.7s 上是
# **省 117~163 秒**；真实成片以比赛画面为主，性格更贴样本 ①，所以偏 163 那头。
# 体积代价落到一条 80 MiB 的片子上是 +1.3~2.5 MiB。
#
# ⚠️ **不要再往快里推，`veryfast` 是个陷阱，而它伪装成「又快又省」**：同样
# crf 18，它出来的文件比 `slow` **还小**（−3.3% / −24.9%）。同一个 crf 下 preset
# 越快只会越大——**它反而变小，就说明它根本没在同一个画质上编**，PSNR 跟着掉了
# 0.85 / 2.76 dB。**光看时间和体积会把这读成两头都赚，只有量 SSIM/PSNR 才看得
# 见**。`fast` 是这条坡的起点（样本 ② 已经掉 0.48 dB，体积却只省 2.7%），
# `medium` 是最后一档「快了但量不出画质差」的。
# 判据在 test_成片preset按实测定在medium不许再往快里推。
#
# ⚠️ 这一档只管**成片**这一次编码。分段和封面那两个中间产物走 `PART_*`
# （`ultrafast`/`crf 12`），两者不是一回事，别互相搬——那边的道理写在 `PART_*`
# 上面，是「马上要被重编，所以省比特没用」，跟这里的账完全不同。
FINAL_PRESET = "medium"
FINAL_CRF = "18"


def final_video_compat_args(width: int, height: int, fps_expr: str) -> list[str]:
    """Constrain the encoder itself; changing only SPS level cannot repair a stream.

    The topbar concat filter emits a microsecond time base. Without explicit CFR
    and encoder time base x264 can advertise 1,000,000 fps / Level 6.2 even when
    displayed frames are 25 fps (Beijing/Tokyo, 2026-09-30). Keep source-derived
    rational fps, and select a level from actual macroblock/DPB requirements.
    Bounds: FFmpeg libavcodec/h264_levels.c (H.264 Annex A). These two levels
    cover this renderer's 1080x1440 canvas, including 60 fps without a false 4.1.
    """
    fps = Fraction(fps_expr)
    if width <= 0 or height <= 0 or width % 2 or height % 2 or fps <= 0:
        raise ReelError("H.264 export requires positive even dimensions and fps")
    mb_w, mb_h = (width + 15) // 16, (height + 15) // 16
    mbs = mb_w * mb_h
    # ref=3 plus the B-pyramid reference requires four decoded frame buffers.
    for level, max_fs, max_mbps, max_dpb in (
        ("4.1", 8192, 245760, 32768),
        ("4.2", 8704, 522240, 34816),
    ):
        if (mbs <= max_fs and mbs * fps <= max_mbps and mbs * 4 <= max_dpb
                and max(mb_w, mb_h) ** 2 <= 8 * max_fs):
            return [
                "-profile:v", "high", "-level:v", level,
                "-r", str(fps), "-fps_mode", "cfr",
                "-enc_time_base", f"{fps.denominator}:{fps.numerator}",
                "-x264-params", "ref=3:mvrange=511:vbv-maxrate=12000:vbv-bufsize=24000",
                "-video_track_timescale", str(math.lcm(90000, fps.numerator)),
            ]
    raise ReelError(f"No validated H.264 export level for {width}x{height}@{fps_expr}")

# **成片一律走 GitHub Release 附件，不进 git。**
#
# 账号所有者定过两层。2026-08-02：「我的基础要求是保证内容和画面质量，文件多大都
# 没关系」「不要砍片长」「我怕故事讲解不完整」——所以**片长不设上限**，git 那条
# 100 MiB 服务端硬拒（104 MiB 那条 push 被拒五分钟白跑，run 30725160625）的答案
# 是换路不是砍片长。2026-08-13：「当前代码库太大了，好多资源是不是不用放在这里
# 代码库里」——量出来 .git 已 6.0 GB，其中 4.93 GB 是 mp4 blob（130 个）。根因是
# 原来的门槛设在 95 MiB，而成片普遍 30~80 MiB **从来够不着**，于是「太大才走
# Release」在真实数据上几乎一次都没走到，每条成片都进了 git，仓库每月胖一两个
# GB。历史片子的 ▶ 链接钉在 main 的文件路径上（raw.githubusercontent.com/…/
# main/…），已发的消息收不回来，所以**存量留在 git 一个不动，只改增量**：从这天
# 起成片不分体积一律传 **GitHub Release 附件**（单个 2 GB，公开仓库下载不计流量
# 额度），链接写进 `render.json`，`push_reel` 优先读它。
# 比过的另外两条：Git LFS 免费额度只有 1 GB 存储 + **1 GB/月流量**，一条片子
# 几十上百 MB，一次推送就能把月流量打光，而且 `raw.githubusercontent.com` 对 LFS
# 文件返回的是**指针文本不是视频**；外部对象存储要另一套密钥和账单。
#
# 实测码率（3:4 画幅、crf 18、真实比赛画面，都是从成片量的）：
#   eala-svitolina    81.9 MiB / 158.0s = 4348 kb/s   源片 25 fps
#   wong-gea          80.2 MiB / 155.8s = 4318 kb/s   源片 25 fps
#   eala-osaka 3 分版 104.0 MiB / 185.2s = 4712 kb/s   源片 25 fps
#   eala-osaka 2 分半版 94.5 MiB / 158.8s = 4990 kb/s   源片 25 fps
#   gea-shapovalov   168.4 MiB / 247.9s = 5698 kb/s   源片 59.94 fps
#   cincinnati-story 113.6 MiB / 103.3s = **9221 kb/s** 源片 60 fps，
#     且末段是颁奖台+confetti+镜头快切的高动量蒙太奇（730.6–746.0s，
#     7 处 crosses_cut）——同样是 60 fps，比 gea-shapovalov 高出 62%，
#     内容的运动量差得动这么多，不是编码参数变了
#   two-handled-racket-maric-2026 137.2 MiB / 89.4s = **12551 kb/s**（2026-09-28，
#     run 36382045268，preset medium）源片 30 fps，但一半画面是 608 宽的竖版手机
#     片放大 1.78 倍、另一半是手持远机位红土＋满地树影——放大出来的噪点和晃动的
#     枝叶影子都是高频细节，同样 crf 下比特全花在这儿。不是运动量，是纹理量
#
# ⚠️ **剪短之后码率反而更高**：砍掉的是全片最静的那一段，留下的全是高动量的
# 关键分。所以「按当前码率线性外推」会低估——常量取**实测最高**的那一条。
#
# ⚠️ 而 4990 那一版是**按 25 fps 那批量的**：60 fps 的源片每秒多一倍帧要编，
# 同样的 crf 自然多花比特。gea-shapovalov 按 4990 估出来 147 MiB，实际
# 168 MiB——**低估 14%，而且当年低估的方向正是危险的那一头**：成片还进 git 的
# 时代，贴着 95 MiB 的片子会被估成「进仓库」，然后在 `git push` 那一刻才炸
# （run 30725160625 就是这么白跑五分钟的）。现在成片一律走 Release、估错不再
# 炸 push，但这个常量仍只许往上调——低估的估算比没有估算更能骗人，判据在
# `test_估体积的码率只许按实测往上调`。
#
# ⚠️ **上面这一串码率全是 `preset slow` 时代量的**，而 2026-08-14 起成片走
# `medium`（见 `FINAL_PRESET`）——同样的 crf，medium 比 slow 大 1.6~6.1%，所以
# 这个常量对新片子会**偏低 2~6%**。**故意不跟着往上调**：往上调要按「实测」，
# 而我手上只有按样本推出来的比例，不是任何一条真成片量出来的数——这个仓库为
# 「没量过的推断写进注释，之后每个人都拿它当判据」栽过。下一条 medium 成片
# 渲出来，照上面那串的口径量一次再决定动不动它。眼下不动是安全的：估低了
# 已经不会再炸 push（路只有一条：Release）。
#
# 这个估算现在只用来**提前报体积**，不再决定走哪条路（路只有一条：Release）。
# 它仍然有用：写 spec 那一刻就知道这一版大概多大，明显跳出量级的能在渲之前
# 被人看见。
MEASURED_REEL_KBPS = 12560


def reel_length_verdict(spec: dict) -> tuple[float, float]:
    """(这条 spec 的成片时长, 估出来的 MiB)。不判断，只算——调用方决定怎么办。"""
    # 用 seg_seconds——「全仓库只有这一个口径」：慢放按速度换算、
    # 整屏证据段按 seconds（第一版在这儿自己抄了一遍公式，image 段一来就炸）
    seconds = sum(seg_seconds(s) for s in spec.get("segments") or ())
    seconds += COVER_SECONDS
    return seconds, seconds * MEASURED_REEL_KBPS * 1000 / 8 / 1024 / 1024


class ReelError(RuntimeError):
    pass


# 计时 ---------------------------------------------------------------------
# 「慢在哪」和「做完了」是同一类问题：**要量，不要猜**。之前这条 render 在
# runner 上跑七分半，我以为瓶颈在 `-preset slow`；量出来第一名是别的（每段都
# 从头解码整条源片）。所以每一步都记时间，最后按耗时排序打一张表——下次谁再
# 想优化，先看这张表，别照着直觉改。
_TIMINGS: list[tuple[str, float]] = []


@contextmanager
def stage(name: str):
    started = time.perf_counter()
    try:
        yield
    finally:
        spent = time.perf_counter() - started
        _TIMINGS.append((name, spent))
        print(f"    [耗时] {name} {spent:.2f}s", flush=True)


def report_timings() -> None:
    if not _TIMINGS:
        return
    # 份额按**墙钟**算，并行累加（每段各记一行的那种）单列、不进合计——
    # 原来一起加，四个 worker 的累加把「分段编码」撑到六成，整张表过 100%。
    # 表的格式和台账共用一份（`pipeline_timing.stage_table`），两处各写必分叉。
    print("\n" + stage_table(_TIMINGS))


# 分段编码跑在线程池里：每一段各记一行（带 `PARALLEL_MARK`，是几个 worker 的
# **累加**），外面再包一个 `stage("分段编码")` 记这一步的**墙钟**。原来只有
# 每段那一行，台账把 4 个 worker 的累加当成这一步的耗时，份额 60% 以上，而
# 真实墙钟只占 18%（见 `pipeline_timing` 里 PARALLEL_MARK 那段）。
# ⚠️ 模块级的兄弟 import 要先自己挂上 `tools/`——测试按 `tools.build_match_reel`
# 这个包名导入时它不在 `sys.path` 上（`test_测试按包名导入的tools模块要能在tools不在sys_path时导入`，
# 下面 `reel_timing` 那处是同一个形状）。
sys.path.insert(0, str(Path(__file__).resolve().parent))
from pipeline_timing import PARALLEL_MARK, stage_table  # noqa: E402
# X 地址的两个判断和 `--scorebox` 的格式判据只许有一份：工作流第一步（装依赖之前）
# 用同一个标准库模块自检表单（tools/source_url_check.py）。
from source_url_check import (  # noqa: E402
    is_x_cdn_url,
    is_x_status_url,
    scorebox_problem,
    url_problem,
)

SEGMENT_STAGE = "分段编码" + PARALLEL_MARK


def run(*args: str, quiet: bool = True, timeout: int | float | None = 600) -> subprocess.CompletedProcess:
    try:
        proc = subprocess.run(list(args), capture_output=True, text=True, timeout=timeout)
    except subprocess.TimeoutExpired as exc:
        raise ReelError(f"命令超时（{timeout}s）{args[0]}：\n{' '.join(args)[:400]}") from exc
    if proc.returncode != 0:
        tail = (proc.stderr or "")[-2500:]
        raise ReelError(f"命令失败 {args[0]}：\n{' '.join(args)[:400]}\n{tail}")
    if not quiet:
        print(proc.stdout)
    return proc


def probe_duration(path: Path) -> float:
    out = run("ffprobe", "-v", "error", "-show_entries", "format=duration",
              "-of", "default=nw=1:nk=1", str(path)).stdout.strip()
    return float(out)


def _has_audio(path: Path) -> bool:
    out = run("ffprobe", "-v", "error", "-select_streams", "a",
              "-show_entries", "stream=index", "-of", "csv=p=0", str(path)).stdout
    return bool(out.strip())


# 峰值低于这个数就当成「没有现场声」。真实的比赛音轨峰值贴近 0 dBFS，
# 数字静音是 −91；−60 落在两者中间很远的地方，不会误伤录得轻的源片。
SILENT_PEAK_DB = -60.0


def audio_peak_db(path: Path) -> float | None:
    """源片音轨的峰值响度（dBFS）。**没有音频流返回 None。**

    `_has_audio` 只查**流存不存在**，查不出「有流但是数字静音」——而这两件事
    在日志上、在 ffprobe 里、在成片的码率上完全一样。wong-brooksby 就栽在这儿：
    spec 的 `_source` 白纸黑字写着「带原声」，成片里**没有旁白的段落全是数字
    静音**（按 3 秒一格采样，29 个窗里 12 个低于 −70 dB；其余八条片子
    0/23~0/39），整套 `sidechaincompress` 闪避对它是空转。

    这和 1051 行那条注释记的坑是**同一个形状**——「补位的静音盖住真音轨」，
    只是这次补位的不是我们，是源片自己。所以判据要量**信号**，不是量**流**。

    124 秒的片子实测 0.81 秒（只解音频），值这个钱。
    """
    if not _has_audio(path):
        return None
    out = run("ffmpeg", "-hide_banner", "-i", str(path), "-vn",
              "-af", "volumedetect", "-f", "null", os.devnull).stderr
    found = re.search(r"max_volume:\s*(-?[\d.]+) dB", out)
    # 量不出来**不能当成静音**（那会把一个探测失败变成一次硬报错），
    # 但也不能当成正常——返回 None 走「没有音轨」那条路，它自己会出声。
    return float(found.group(1)) if found else None


#: 成片混音的真峰值天花板（dBTP）。账号所有者 2026-10-25 拍板（选项甲，
#: 管线根治）：混音出来先量、过线才限，没过线一个字节不动。
#:
#: 来路是戈芬 v4 全片审计 M2：成片真峰值 **+0.29 dBTP**——样本峰值volumedetect
#: 看着没过 0（+0.27），真峰值（采样间峰值）更高，平台转码/播放端有削波
#: 风险；同批参照成片是 −0.96 / −4.57 dBTP。−1 是广播与各平台的通行天花板：
#: 留 1 dB 给有损编码的峰值漂移，又不像 −2/−3 那样白白吃掉响度。
FINAL_PEAK_CEILING_DBTP = -1.0


def _loudnorm_stats(path: Path) -> dict[str, float]:
    """用 loudnorm 量一遍：整体响度（LUFS）／真峰值（dBTP）／响度范围。

    量不出来**当场红**，不许退回「当成没过线」：`limit_true_peak` 的整个
    判据就建立在这三个数上，量失败了还往下走，等于没量就出片——正是这道
    闸要防的形状（和 `audio_peak_db` 那条「量不出来不能当成静音」同一课）。
    """
    out = run("ffmpeg", "-hide_banner", "-i", str(path), "-vn",
              "-af", "loudnorm=I=-21:TP=-1:LRA=11:print_format=json",
              "-f", "null", os.devnull).stderr
    found = re.search(r"\{\s*\"input_i\".*?\}", out, re.S)
    if not found:
        raise ReelError(f"loudnorm 量不出 {path.name} 的响度/真峰值，"
                        "峰值闸没有判据可用，先查这条音轨是不是坏的")
    data = json.loads(found.group(0))
    return {k: float(data[k]) for k in ("input_i", "input_tp", "input_lra")}


def limit_true_peak(path: Path) -> dict:
    """把混音的真峰值压到 `FINAL_PEAK_CEILING_DBTP` 以下，**原地写回 `path`**。

    **没过线就一个字节都不动**——这道闸只治「峰值过 0」这一种病，不借机
    重做响度：过线的片子整体响度本来就在 −21 LUFS 量级（各期成片
    −19.9~−22.8），限幅时把 loudnorm 的目标响度钉在**它自己的实测值**上，
    限幅器只削峰、不抬不压整体。限完**再量一遍**，还过线就把目标按实测
    差额再压一轮（AAC 编码会把峰值顶回几分贝——合成爆峰信号实测顶回
    0.45 dB）；三轮还不过线当场红——「以为限住了」和「量过、限住了」
    是两回事，这条线上有过太多前者（见本文件各处 ⚠️）。

    ⚠️ 为什么必须原地：第一版写到新文件 `_audio_peak.m4a` 再把 `mixed`
    改指过去，渲完的中间物清理（本文件末尾按 `mixed` 变量删）删的是
    新文件，原混音 `_audio.m4a` 成了没人认领的孤儿——443 秒的片子它有
    10.6 MB，工作流「清理之后仍有大文件进仓库」的兜底当场拦下（戈芬 v5
    render 三派 run 40163229742 实测）。限幅产物只许经临时文件再
    `os.replace` 回原路径：下游封存、终编码、清理认的自始至终是一个文件。

    返回实测账（before/after 的 tp 与 i），调用方打进日志，验片照着对。
    """
    before = _loudnorm_stats(path)
    if before["input_tp"] <= FINAL_PEAK_CEILING_DBTP:
        return {"applied": False, **before,
                "output_tp": before["input_tp"], "output_i": before["input_i"]}
    # 临时文件用 .m4a：限幅链出的是 AAC，跟着原文件后缀走（.wav 测试信号）
    # 会把 AAC 塞进 WAV 容器、量出来是静音。成片混音本来就是 _audio.m4a。
    tmp = path.with_name(f"{path.stem}_peak.m4a")
    target = FINAL_PEAK_CEILING_DBTP
    after = None
    for _attempt in range(3):
        if before["input_i"] <= -5.0:
            # 常规路径：loudnorm 动态限幅，目标响度钉在素材自己的实测值上。
            chain = (f"loudnorm=I={before['input_i']:.2f}"
                     f":TP={target:.2f}"
                     f":LRA={min(max(before['input_lra'], 1.0), 50.0):.2f}"
                     f",aresample={AUDIO_RATE}")
        else:
            # loudnorm 的目标响度只认 −5 LUFS 以下；整体热到那个量级的混音
            # （不该出现在成片里，但这道闸不能因此崩）退回静态削峰：整轨乘
            # 一个常数把真峰值压到目标，整体响度随之同量下移——账照样记着。
            chain = (f"volume={10 ** ((target - before['input_tp']) / 20):.6f}"
                     f",aresample={AUDIO_RATE}")
        run("ffmpeg", "-y", "-hide_banner", "-loglevel", "error",
            "-i", str(path), "-vn", "-af", chain,
            "-c:a", "aac", "-b:a", "192k", "-ar", AUDIO_RATE, str(tmp))
        after = _loudnorm_stats(tmp)
        if after["input_tp"] <= FINAL_PEAK_CEILING_DBTP + 0.02:
            os.replace(tmp, path)
            return {"applied": True, **before,
                    "output_tp": after["input_tp"],
                    "output_i": after["input_i"]}
        # 差多少补多少、再多留 0.3 dB 给下一轮编码漂移
        target -= (after["input_tp"] - FINAL_PEAK_CEILING_DBTP) + 0.3
    tmp.unlink(missing_ok=True)
    raise ReelError(
        f"限幅三轮后真峰值仍是 {after['input_tp']:+.2f} dBTP，"
        f"过 {FINAL_PEAK_CEILING_DBTP:+.1f} 天花板——不许带着过线的混音出片")


def _speech_tail_end(path: Path, floor_db: float = -50.0,
                      min_silence: float = 0.15) -> float | None:
    """这段语音真正说完的时刻——不是文件末尾。

    `outro_length()` 原来拿 `probe_duration(voice_path)` 当「口播说了多久」，
    可 TTS 合出来的 mp3 常常自带一截尾音渐弱到近乎无声，`probe_duration`
    把这一截也算进「口播」，`OUTRO_TAIL` 又在它后面**再**叠一层 0.45s——
    两层静音叠加，check_reel_landed 的数字静音闸就会在片尾整整一秒钟里
    读不到一点声音（run 32681014183 / 32684580629，gauff-pegula 那条
    **两次独立渲染，逐秒响度表一字不差**——TTS 走了内容哈希缓存，说明这不是
    某一次合成的运气差，是这句 `OUTRO_NARRATION` 配这把嗓子这个语速的
    固定尾音，不重渲就能复现）。

    用 `silencedetect` 找到「最后一次开始静音、而且一直静到文件结束」的
    那个时刻，当成真正的口播终点；文件末尾不是静音就返回 `None`，调用方
    退回 `probe_duration` 的老行为——不许比原来更保守。

    ⚠️ **别只看「最后一段静音有没有配对的 `silence_end`」**——这台机器的
    ffmpeg 版本连贴着文件末尾的那段静音也会打出一行 `silence_end`（真实值
    卡在文件末尾附近），不是「流截断、没来得及打印」那种没有配对的形状。
    真正的判据是**那段静音的结束点离文件末尾还有多远**，不是有没有配对。
    """
    out = run("ffmpeg", "-hide_banner", "-i", str(path), "-af",
              f"silencedetect=noise={floor_db}dB:d={min_silence}",
              "-f", "null", os.devnull).stderr
    starts = [float(m) for m in re.findall(r"silence_start:\s*(-?[\d.]+)", out)]
    ends = [float(m) for m in re.findall(r"silence_end:\s*(-?[\d.]+)", out)]
    if not starts:
        return None
    if len(starts) > len(ends):
        return starts[-1]  # 最后一段静音没打出 end，说明它一路静到了流的尽头
    total = probe_duration(path)
    if total - ends[-1] < 0.2:  # 打了 end，但那个 end 紧贴着文件末尾
        return starts[-1]
    return None  # 最后一段静音后面还有声音，文件末尾不是静音


def silent_audio_spans(path: Path, floor_db: float = -60.0,
                       min_silence: float = 0.8) -> list[list[float]] | None:
    """源片音轨里 ≥`min_silence` 秒、响度 ≤`floor_db` 的静音区间。没音轨返回 None。

    来路：zheng-burel（run 33000830101）第 8 段的窗口尾部撞上源片片尾板前的
    静音区，旁白恰好差一秒没盖住——QC 的数字静音闸在渲染 5 分钟之后才报，
    整趟 8 分半白烧；而随后的「修复」提交 segments 一字没动，只是旁白改长了
    恰好把洞盖住（那 1 秒的静音位置是从 QC 逐秒响度表反推的，**推的不是量的**
    ——这个函数落地之后，下一次 probe 就有实测区间可对）。

    和 `point_ends` 同一个道理：**趁源片还在的时候量**（渲完就删），写进
    probe.json，`--dry-run` 拿旁白离线估去对（见 `silence_findings`）。
    门槛对齐 `check_reel_landed.SILENCE_FLOOR_DB`（-60）；0.8s 是为了抓得住
    「一个整秒」而不被亚秒的剪辑缝刷屏。

    ⚠️ 2026-09-27：它量的是**源片峰值**，QC 数的是**成片逐秒 RMS**（现场声已乘
    `BED_LOUD`）——源片 −60~−57 dB 那一截它看不见，20 趟渲后 QC 红就栽在这儿。
    probe 那一趟现在走 `probe_audio.measure`：**同一趟 ffmpeg** 顺手解出逐 0.05 秒
    响度（`audio_levels`），dry-run 按成片口径重放 QC。这个函数只剩前一半。
    """
    import probe_audio  # noqa: PLC0415

    return probe_audio.measure(path, quietest_gain=QUIETEST_BED_GAIN,
                               floor_db=floor_db, min_silence=min_silence)[0]


#: 转播常见的几档画幅高度。`--scorebox` 是在其中某一档上量的，而这一趟下到的源片
#: 可能是另一档（YouTube 刚上传的片子先只有 720p，过一阵才补出 1080p）。
SCOREBOX_REF_HEIGHTS = (720, 1080, 1440, 2160)


def fit_scorebox_to_frame(scorebox: str, frame: tuple[int, int] | None,
                          ) -> tuple[str, str | None]:
    """`--scorebox` 对上**这一趟下到的**源片：返回 `(能用的框 or "", 说明 or None)`。

    来路（2026-09-27，`medvedev-wong-hangzhou-2026-qf`，run 36331431180 / 36333879418）：
    会话照着 1080p 那一版量了 `98,920,519,1029`，而同一条 YouTube 地址那一趟
    `mweb(+POT)` 只下到 1280×720（刚上传的片子先只有 720p）——框整个落在画面外，
    第一趟 cv2 `!_src.empty()` 崩在量死球那一步，第二趟换成 ReelError 照样红，
    **两趟都是源片下完、切点和缩略图墙都做完之后才红，probe 产物一个字节没提交**。
    同一个 slug 后来下到 1920×1080 的那一趟，这个框量出 97 个死球时刻——框本身是对的，
    错的只是分辨率。

    所以不再红：
    - 框在画面里 → 原样用。⚠️ **这里只认得出「出界」这一种错配**：参数里没有量框
      那一档的分辨率，所以 720p 量的框配 1080p 源、1080p 量的框配 4K 源、或者
      1080p 左上角的框（`60,40,520,140`）碰巧装得进 720p，都会原样用、量错地方、
      **不报**——量出来零跳变时 `point_end_candidates` 会把 moved 分布打出来，
      那是唯一的线索。框要按这一趟源片的像素给
    - 框出界 → 两种读法，各算一个候选：
      · **等比缩**：找一档**比源片高、装得下这个框、宽高比和源片一样**的参考高度
        （`SCOREBOX_REF_HEIGHTS`），按 源片高/参考高 缩——1080→720 就是 ×2/3，
        `98,920,519,1029` → `65,613,346,686`
      · **平移**（源片比 16:9 窄、框的高装得下、只有宽出界时）：框是在**同一高度、左右
        加了黑边的 16:9 画面**上量的——YouTube 播放器里截的 4:3 老转播就是这样——减去
        一侧黑边宽。1440×1080 源配 1920×1080 量的框，平移 240，**y 不动**
      · 只有一个候选装得进源片 → 用它（等比缩那一档照旧；平移只在「更高一档都装不下」
        时才是唯一解，比如 2880×2160 的 4:3 源配 3840×2160 量的框）
      · **两个都装得进 → 不猜，返回空串**。同一个框、同一个源片尺寸，两种读法的答案
        差出一整块（1440×1080 上 `1500,900,1650,1000` → 缩成 `1125,675,1238,750`、
        平移成 `1260,900,1410,1000`），而光凭两组宽高**分不出是哪一种**。量错位置的框
        写进 `point_ends`——那是手写 spec「段尾切在一分打完之前」硬闸的数据——比退回
        猜框（`point_ends_guess`，dry-run 标明是猜的）糟得多（2026-09-28 复审 nit：
        原来这里一律按 ×0.75 缩，连 y 一起缩，平移那种读法下必然量错）
    - 哪一种都装不下 → 返回空串，调用方退回 `suggest_scorebox` 猜框那条路
      （`point_ends_guess`），**probe 照样出完、照样提交**

    格式错（不是四个整数、x0≥x1）不在这儿：那是表单问题，工作流第一步
    （`source_url_check.py`）和 `main` 下载之前都会红。"""
    text = str(scorebox or "").strip()
    if not text:
        return "", None
    if scorebox_problem(text) or frame is None:
        return text, None                # 格式错交给 point_end_candidates 报；量不出尺寸就不动
    x0, y0, x1, y1 = (int(v) for v in text.split(","))
    w, h = frame
    if x1 <= w and y1 <= h:
        return text, None
    scaled = scaled_ref = None
    for ref_h in SCOREBOX_REF_HEIGHTS:
        if ref_h <= h:
            continue
        ref_w = round(w * ref_h / h)
        if x1 <= ref_w and y1 <= ref_h:
            k = h / ref_h
            fitted = [round(x0 * k), round(y0 * k), round(x1 * k), round(y1 * k)]
            fitted[2] = min(fitted[2], w)
            fitted[3] = min(fitted[3], h)
            scaled, scaled_ref = ",".join(str(v) for v in fitted), (ref_w, ref_h)
            break
    shifted = wide = None
    wide_w = round(h * 16 / 9)
    if y1 <= h and w < wide_w:
        bar = (wide_w - w) // 2
        if x0 >= bar and x1 - bar <= w:
            shifted, wide = f"{x0 - bar},{y0},{x1 - bar},{y1}", (wide_w, h)
    tail = "（spec 里的 `scorebox` 仍按渲染那一趟的源片像素写）"
    if scaled and shifted:
        return "", (f"--scorebox {text} 超出源片画面 {w}×{h}，而两种读法都装得进、答案不一样："
                    f"在左右加了黑边的 {wide[0]}×{wide[1]} 上量的（平移 → {shifted}），或者在 "
                    f"{scaled_ref[0]}×{scaled_ref[1]} 上量的（等比缩 → {scaled}）——光凭宽高分不出，"
                    "不猜：这个框不用，退回猜框（point_ends_guess）；照源片像素重新给一次再 probe")
    if scaled:
        return scaled, (f"--scorebox {text} 超出源片画面 {w}×{h}——按 {scaled_ref[0]}×{scaled_ref[1]} "
                        f"量的框，等比缩到这一档：{scaled}{tail}")
    if shifted:
        return shifted, (f"--scorebox {text} 超出源片画面 {w}×{h}——按左右加了黑边的 "
                         f"{wide[0]}×{wide[1]} 量的框（更高一档都装不下，只剩这一种读法），"
                         f"减去一侧黑边平移：{shifted}{tail}")
    return "", (f"--scorebox {text} 超出源片画面 {w}×{h}，按哪一档参考高度都装不下——"
                "这个框不用，退回猜框（point_ends_guess）；照源片像素重新给一次再 probe")


def measure_point_ends(source: Path, scorebox: str,
                       ) -> tuple[list[float] | None, str | None, list[float] | None]:
    """probe 那一趟量死球时刻的**全部**：返回 `(point_ends, scorebox_guess, point_ends_guess)`。

    ⚠️⚠️ **2026-09-19 账号所有者第四次重申「视频剪辑要完整一分结束再切画面」。**
    根子量出来了：全库 478 份 probe.json 里 **只有 53 份**（11%）的 `point_ends`
    是有数的——`--scorebox` 要人给，而人几乎从不给；于是 `--dry-run` 那条
    「切在一分打完之前」的检查**在 89% 的片子上根本没有数据可查**。
    `ruud-te-davis-cup-2026-wg1` 正是这样：probe 猜到了 `67,600,425,673`，
    dry-run 报了「猜过、还没人重跑」，我照旧按缩略图墙定段尾，发了出去。

    所以现在**没给 `--scorebox` 时，拿猜到的框顺手量一遍**，存进
    `point_ends_guess`（和 `point_ends` 分开存——猜的框量出来的是候选不是判据，
    读的人要知道它是猜的）。多花的只是 96 秒片子 7.5 秒那一档的采样，
    换来的是 dry-run 在每一条片子上都有数可查，不必再等一趟 probe。

    - 给了 `--scorebox`：照旧只量 `point_ends`，不猜（`scorebox_guess=None`）
    - 没给、猜到了：`point_ends=[]`，`point_ends_guess` 是按猜的框量的
    - 没给、猜不到：三个都是空的，probe 会说清是「猜不出记分条」
    - 给了 `--scorebox` 却量不了（框落在画面外）：`point_ends=None`，不是 `[]`
    - 猜的框量不了：`point_ends_guess=[]`——`None` 在这一项里已经是「这趟没猜」，dry-run
      见了会说「老 probe、还没人重跑」；而猜的框量不了就是框猜错了，`[]` 引出的那句
      「框多半猜错了」正对
    """
    scorebox_guess = None
    ends_guess = None
    if not str(scorebox).strip():
        scorebox_guess = suggest_scorebox(source)
    ends = point_end_candidates(source, scorebox)
    if scorebox_guess:
        ends_guess = point_end_candidates(source, scorebox_guess, guessed=True) or []
    return ends, scorebox_guess, ends_guess


def _video_frame_size(source: Path) -> tuple[int, int] | None:
    """源片的宽高；读不出来就返回 None（不拦，交给后面照旧跑）。"""
    try:
        import cv2  # noqa: PLC0415
    except ImportError:  # pragma: no cover
        return None
    cap = cv2.VideoCapture(str(source))
    try:
        w = int(cap.get(cv2.CAP_PROP_FRAME_WIDTH))
        h = int(cap.get(cv2.CAP_PROP_FRAME_HEIGHT))
    finally:
        cap.release()
    return (w, h) if w > 0 and h > 0 else None


def point_end_candidates(source: Path, scorebox: str, *,
                         guessed: bool = False) -> list[float] | None:
    """量一遍死球时刻，写进 `probe.json`——**趁源片还在**。

    返回值三种，别混：`[]` 没给框（跳过）或量过、一次跳变都没有；非空＝量到的时刻；
    **`None`＝给了框、却量不了**（`find_point_ends.scan` 报 ValueError：框落在画面外）。
    `None` 原来也写成 `[]`，而 `[]` 在 `point_ends_guess` 里就是「量过、零次」——
    dry-run 会据此说「框多半猜错了」，其实是根本没量成（2026-09-28 复审 nit）。

    `guessed=True` 表示这个框是 `suggest_scorebox()` 猜的（见
    `measure_point_ends`）：量法一样，只是打印出来要标明是猜的框。

    `find_point_ends.py` 一直是**零调用方**：它的 `--video` 指的是源片，而源片
    渲完就被清理那一步删掉，于是想用它得自己另下一份 400 MB。结果是段尾切错
    只能靠人在 2 秒一格的缩略图墙上看出来，而账号所有者点名过这件事
    （「很多球没有播放完成就切到下一个了……让人看的不明不白的」）。
    wong-brooksby 那三处修正每一处都先付了一趟渲染才发现。

    记分条的位置**没法自动认**（每家转播不一样），所以要人给；不给就跳过，
    **而且要说为什么**——「没量」和「量出来一个都没有」长得一模一样，
    这正是「空结果先自证是真空」。

    量出来的数**也要打印分布**：检测不到和方法不成立是两回事，只有把数摆出来
    才分得清（成片那条「找球场对称轴」的教训就是这么来的）。
    """
    tag = "[死球·猜的框]" if guessed else "[死球]"
    if not str(scorebox).strip():
        print("[死球] 没给 --scorebox（记分条位置每家转播不一样，认不出来），"
              "这一项跳过——有猜到的候选会按猜的框再量一遍（point_ends_guess）。")
        return []
    sys.path.insert(0, str(Path(__file__).resolve().parent))
    try:
        import find_point_ends as fpe  # noqa: PLC0415
    except ImportError as exc:  # pragma: no cover - 依赖缺失才会走到
        print(f"{tag} 取不到 find_point_ends（{exc}），跳过")
        return []
    try:
        box = tuple(int(v) for v in str(scorebox).split(","))
        if len(box) != 4:
            raise ValueError(box)
    except ValueError:
        raise ReelError(
            f"--scorebox 要写成 x0,y0,x1,y1（源片像素），给的是「{scorebox}」")
    # 2026-09-27 medvedev-wong（run 36331431180）：照搬 1080p 转播的框去 probe
    # 一条只有 1280×720 的源片，框整个落在画面外，cv2 在第 57 行报一句
    # `!_src.empty()` 的 traceback——看不出是「框和分辨率对不上」。
    frame_size = _video_frame_size(source)
    if frame_size and (box[2] > frame_size[0] or box[3] > frame_size[1]):
        raise ReelError(
            f"--scorebox {scorebox} 超出源片画面 {frame_size[0]}×{frame_size[1]}"
            "——框是按别的分辨率量的，照源片像素重新给")
    with stage("量死球（猜的框）" if guessed else "量死球"):
        try:
            rows = fpe.scan(source, box, 0.1)
        except ValueError as exc:
            # 量死球是 probe 的附带产物，框不对不许把整趟 probe（切点、缩略图墙）带崩；
            # 返回 None 不是 []——「量不了」和「量过零次」在 probe.json 里要分得开
            print(f"{tag} {exc}——这一项没量成（probe.json 记 null，不是 []）")
            return None
        ends = fpe.point_ends(rows, fpe.CHANGE, fpe.DARK_SHARE, fpe.MERGE)
    print(f"{tag} 采样 {len(rows)} 点，记分条跳变 {len(ends)} 次"
          + ("（框是 suggest_scorebox 猜的，存进 point_ends_guess）" if guessed else ""))
    if ends:
        print("  " + " ".join(f"{t:.1f}" for t in ends[:40])
              + (" …" if len(ends) > 40 else ""))
    else:
        # 零命中要能自证：把量到的分布打出来，别让「门槛卡错」和「真的没有」
        # 长得一样。
        moved = sorted((r["moved"] for r in rows), reverse=True)[:5]
        print(f"  一个都没有。门槛 change={fpe.CHANGE} dark={fpe.DARK_SHARE}，"
              f"实测 moved 最大的几个：{moved}"
              "——要是这些数都远低于门槛，多半是 box 框错了，不是没有死球")
    return [round(t, 2) for t in ends]


def suggest_scorebox(source: Path) -> str | None:
    """给空着的 `--scorebox` 打一个可以直接抄的建议——**猜的，不是判据**。

    `tools/detect_scorebox.py` 按「频繁暗 + 高填充率」猜记分条大概在哪
    （只在一条真实源片上验证过，见工具自己的 docstring）。这里**只印出来**，
    不会拿它去算 `point_ends`——和 `scene_cuts`／`point_ends` 本身一样，
    是候选不是判据，人确认过再手动把 `--scorebox` 填进下一轮 probe。

    猜不出来、或者这台环境缺依赖，都只打一句原因，**不让 probe 这一步失败**：
    这只是个锦上添花的提示，`point_end_candidates` 那道真正要人给值的闸
    不受它影响。

    ⚠️ **返回值要被存进 `probe.json`（`scorebox_guess`），不能只打在日志里。**
    bouzkova-jovic 那条片子就是这么漏掉的：这句话确实印出来了（run
    95976088848），可它埋在几百行 ffmpeg 进度中间，probe 那趟 run 一结束
    就没人会再去翻。`--dry-run` 是我改完 spec 每次都会跑的那 0.2 秒，
    猜到的候选要能在那儿被看见，不能只指望「记得回去翻日志」。
    """
    sys.path.insert(0, str(Path(__file__).resolve().parent))
    try:
        import detect_scorebox as dsb  # noqa: PLC0415
        cands = dsb.detect(source)
    except Exception as exc:  # noqa: BLE001 - 只是个提示，不能把 probe 带崩
        print(f"[记分条] 猜不出来（{exc}），--scorebox 还是要自己量")
        return None
    if not cands:
        print(f"[记分条] 猜了一遍，没有够格的候选（门槛 dark_freq>{dsb.DARK_FREQ} "
              f"fill>{dsb.MIN_FILL}）——这条源片可能没有常驻记分条，或者门槛卡严了")
        return None
    x0, y0, x1, y1 = cands[0]["box"]
    guess = f"{x0},{y0},{x1},{y1}"
    print(f"[记分条] 猜的候选：--scorebox {guess}"
          f"（填充率 {cands[0]['fill']:.2f}，只是猜的，"
          "拿缩略图墙对一眼再填进下一轮 probe）")
    return guess


# 检出板右缘时，往右多留这么多源片像素。⚠️ **宁可多留，不许少**：
# 少了就把最右那格小分裁掉（比分列静默消失），多了只是多盖几个像素球场
# （8 源片像素＝画面带上 6.7px）。8 是按已发那条片子对出来的——手量的三档
# 583/618/656，检出是 578/617/652，最坏差 5。
BOARD_EDGE_PAD = 8
#: 全出血回贴时字幕底边离板顶边的间距（带式的字幕在底带里，不用它）。
SCORE_INSET_GAP_PX = 24
#: 字幕最多两行、每行 FontSize 68 → 抬锚时按两行留位，别按一行——两行的段
#: 会压进板里，而那正是回贴要避免的「两层白字叠在一起」。
SUB_BLOCK_H_PX = 2 * 68


def _scoreboard_overlay_y(seg: "Segment", default: int, height: int = 0) -> int:
    """Keep the legacy board position unless a reviewed canvas position is given."""
    explicit = getattr(seg, "score_inset_y", None)
    y = default if explicit is None else explicit
    if explicit is not None and (y < 0 or y + height > VIDEO_H):
        raise ReelError("score_inset_y places the recovered scoreboard outside the canvas")
    return y


def _seg_score_inset_y(s: dict, i: int) -> int | None:
    if "score_inset_y" not in s:
        return None
    y = s["score_inset_y"]
    if (type(y) is not int or not 0 <= y <= VIDEO_H - 2
            or not s.get("score_inset") or s.get("fit") != "contain"
            or not str(s.get("_score_inset_y_why") or "").strip()):
        raise ReelError(f"第 {i + 1} 段 score_inset_y 要是画布内整数，"
                        "且在 contain 回贴段记录实际画面与字幕的几何依据")
    return y


def subtitle_margin_for_boards(segments: list["Segment"], default_margin: int) -> int:
    """全出血 + 有段回贴记分条时，字幕上锚要抬到板的自然落点之上。

    板贴在自然落点（`y0 × VIDEO_W/CROP_W`，全出血 ≈ 1307）才盖得住居中窗口
    留下的残条；而字幕上锚默认 1284——两层白字叠在一起（`subtitle_top` 那条老账
    说的就是这个）。带式没有这个问题（字幕在底带里），所以只管全出血。
    返回的是整条片子共用的一个锚：段落之间字幕跳位比抬高几十像素更难看。
    """
    if LAYOUT == "band":
        return default_margin
    tops = [_scoreboard_overlay_y(seg, int(round(seg.score_inset[1] * VIDEO_W / CROP_W)))
            for seg in segments if seg.score_inset]
    if not tops:
        return default_margin
    lifted = min(tops) - SCORE_INSET_GAP_PX - SUB_BLOCK_H_PX
    return min(default_margin, max(0, lifted))
def subtitle_bottom_for_boards(segments: list["Segment"], *, column: str) -> int | None:
    """全出血 + 回贴了比分板时，字幕**一律下锚**，底边钉在板顶上方 `SCORE_INSET_GAP_PX`。

    ⚠️ **只管「赛场之上」**（账号所有者 2026-09-27：「字幕下移的只有赛场之上，因为他
    有比分板」）。原来判的是「有没有段回贴了板」，碰巧只有赛场之上用 `score_inset`；
    网球有故事的剪辑片哪天借一段带板的画面，字幕就会跟着被挪下去——所以按栏目卡死，
    别的栏目一律 None，走老位置。

    账号所有者 2026-09-26：「**建议字幕可以往下来一点**」，看过并排对比选了这一版。
    原来是上锚在 `subtitle_margin_for_boards` 算的那条线上：为了万一折成两行也不压板，
    单行字幕和板之间常年空着一整行（约 92px）。下锚之后行数只往**上**长，底边钉死在
    板的正上方——单行下来约 68px、双语下来约 22px，折多少行都不会压到板。
    没开回贴、或者是带式，返回 None（照旧走上锚／`bilingual_bottom_margin`）。
    """
    if LAYOUT == "band" or column != "赛场之上":
        return None
    tops = [_scoreboard_overlay_y(seg, int(round(seg.score_inset[1] * VIDEO_W / CROP_W)))
            for seg in segments if seg.score_inset]
    if not tops:
        return None
    return max(0, VIDEO_H - (min(tops) - SCORE_INSET_GAP_PX))


# 一列要有多少行「不是球场色」才算板。板本身是实心图形，这个数很松。
_BOARD_ROW_HIT = 0.5
# 离球场色多远才算「不是球场」（RGB 欧氏距离）。
_BOARD_COLOUR_TOL = 48
# 连着多少源片像素都不是板，才认这儿是板的右缘（挡住 JPEG 噪点和格线缝）。
_BOARD_GAP = 10


def board_right_edge_in_band(band: "np.ndarray") -> int | None:      # noqa: F821
    """从**一条已经裁好的带**（板左缘往右一直到画面右边）里找板的右缘。

    返回的是**相对这条带左缘的偏移**（源片像素），板不在画面里就返回 None。

    ⭐ 账号所有者 2026-08-29：「比分板的宽度会变化的，所以不能固定宽度去切，
    要自适应。」在这之前板的右缘是**手量三档写进 spec** 的（一盘 583、
    二盘 618、决胜盘 656）——每条新片子都要把成片拉回本地逐帧放大读边框，
    而那正是这个仓库反复说的「修法不是提醒自己下次记得抄，是把手抄这一步
    去掉」。

    **怎么判**：板是实心图形（深蓝底 ＋ 最右那格白色小分），球场是一大片
    颜色很匀的绿/蓝。所以先拿这条带**最右四分之一**的中位色当球场色
    （板绝不可能长到那儿；用中位数是为了让偶尔走过的球员影响不了它），
    再逐列数「有多少行离球场色够远」，从左往右走到连着 `_BOARD_GAP` 列都
    不是板为止。

    ⚠️ **不能按「暗」判**——板最右那格小分是**白底**，按暗块找边缘会在它
    之前就停下，实测少 53px（这个坑 2026-08-28 手量时就踩过一次）。这条
    判据按「离球场色多远」判，白格和深蓝底一样算板。

    ⚠️ **一路走到带的右头就返回 None，不返回带宽**。那说明这一帧里板和右边
    的东西连成了一片（球员/广告板/过曝），量出来的不是板的右缘——而「量到
    一个很大的数」和「板真的很宽」在下游长得一模一样，会把整条带都抠进贴片。
    实测这一类占 85 帧里的 3 帧，全是读到画面边缘那种。宁可这一帧不算数。

    ⚠️ 球员正好贴着板走过时这一帧仍会读长几十像素——所以调用方要**跨多帧
    看**，不要信任单帧（见 `segment_board_edge`）。
    """
    import numpy as np  # noqa: PLC0415

    if band.ndim != 3 or band.shape[0] < 4 or band.shape[1] < 40:
        return None
    right = band[:, int(band.shape[1] * 0.75):]
    court = np.median(right.reshape(-1, band.shape[2]), axis=0)
    far = np.linalg.norm(band.astype(float) - court, axis=2)
    hit = (far > _BOARD_COLOUR_TOL).mean(axis=0) >= _BOARD_ROW_HIT
    last, i, n = None, 0, hit.shape[0]
    while i < n:
        if hit[i]:
            last, i = i, i + 1
        elif not hit[i:i + _BOARD_GAP].any():
            break
        else:
            i += 1
    if last is None or last >= n - 1:
        return None
    return int(last) + 1


_BOARD_PRESENT_COLS = 100   # 判「板在不在」只看板左缘往右这么宽（名字那一段）
_BOARD_PRESENT_ROW_HIT = 0.25   # 比 `_BOARD_ROW_HIT` 松：板可能只占 scorebox 的一部分高
_BOARD_SOLID_DL = 35        # 「实心图形」还要亮度也离球场够远，见 board_present_in_band


def board_present_in_band(band: "np.ndarray") -> bool:      # noqa: F821
    """这一帧的板**在不在画面里**——和「量不量得出右缘」是两件事。

    ⚠️⚠️ **这个区分是必须的**：`board_right_edge_in_band` 返回 `None` 有两种
    原因，而它们的处置完全相反——

    - **板不在**（球场、回放、全屏图形）→ 不能回贴，贴上去是一块同色的球场
    - **板在，只是量不出右缘**（球员贴着板走过、过曝、花屏）→ **照旧回贴**，
      右缘按邻段的单调性补（`_later_floor` 那一支）

    把两者混成一类，德约那条 seg4「五帧花屏 ＋ 一张孤票」就会被判成「整段
    没有板」而当场报错——那是**误伤**，板一直在。

    **怎么判**：板是「压在球场上的一块**实心暗图形**」，所以两个条件缺一不可
    ——只看板左缘往右 `_BOARD_PRESENT_COLS` 列（名字那一段），要求那儿的像素

    1. **颜色**离球场参考色够远（`_BOARD_COLOUR_TOL`），并且
    2. **亮度**也离球场够远（`_BOARD_SOLID_DL`）

    再按行收一次：一行里这样的像素过半才算「这一行是板」，够 25% 的行才算板在。

    ⚠️⚠️ **只用第 1 条会把球场自己的绿蓝分界线读成板，这是 2026-09-03 实测的**：
    `wu-duckworth` 第 12 段源片 170.9~178.4 前半截根本没有板，只有底线那道
    绿转蓝，而它的 `far` 一路涨到 **0.819**（板是 0.867~0.973）——闸放行，
    成片 100.8~104s 于是贴了一块球场在球场上，白线在贴片右缘断开错位。
    补上第 2 条之后同一批帧是 **0.000~0.107**，而有板的是 **0.833~0.988**，
    中间空着三倍余量。判据是**亮度**：navy 板 L≈60，而绿场和蓝场都在 115~155,
    它们**之间**的差只有 6.7~10.7。

    ⚠️ 两条要**同时**要，别只留亮度那条：回放、夜场、深色人群那种整幅都暗的
    画面，亮度这一条会满足而颜色那条不会（参考色本身也暗），只留亮度就是把
    另一类误判反过来。

    ⚠️ 行的门槛比量右缘时**松一档**（0.25 vs 0.5）：板不一定填满 `scorebox`
    的整个高度——`wu-walton` 那条的板只有一行，实测只占贴片高度的三分之一，
    按 0.5 判会把**明明在画面里的板**判成不在。这也是「查了一场就写成一类」
    在这条线上的又一个实例：门槛只在一条片子上标定过，换一场就不成立。
    """
    import numpy as np  # noqa: PLC0415

    if band.ndim != 3 or band.shape[0] < 4 or band.shape[1] < 40:
        return False
    right = band[:, int(band.shape[1] * 0.75):]
    court = np.median(right.reshape(-1, band.shape[2]), axis=0)
    court_l = float(np.asarray(court, dtype=float).mean())
    left = band[:, :min(_BOARD_PRESENT_COLS, band.shape[1])].astype(float)
    far = np.linalg.norm(left - court, axis=2) > _BOARD_COLOUR_TOL
    solid = far & (np.abs(left.mean(axis=2) - court_l) > _BOARD_SOLID_DL)
    rows = solid.mean(axis=1) >= _BOARD_ROW_HIT
    return bool(rows.mean() >= _BOARD_PRESENT_ROW_HIT)


BOARD_SCAN_FPS = 6          # 板的在场扫描：每 1/6 秒一格，见下面那段注释
BOARD_EDGE_EVERY = 3        # 右缘投票每隔这么多格取一个 → 仍然是每 0.5 秒一票
BOARD_GAP_BRIDGE = 0.8      # 在场片段之间断多久还算同一段（**秒**，不随 fps 变）
BOARD_FULL_TOL = 0.5        # 覆盖到只差这么多就算「整段都在」（**秒**，同上）
BOARD_SPAN_MIN = 0.8        # 短于这个的在场片段不值得贴（一闪而过）

# ⚠️ **在场判定加密到 6 fps，而右缘投票仍然按 2 fps**——两件事在同一趟解码里
# 出来，但对采样率的需求正好相反：
#
# - **在场**决定「哪几秒回贴」，边界误差就是 ±半格。2 fps 时那是 ±0.25 秒，
#   吴易昺那条第 13 段板淡出之后**多贴了 0.27 秒**（约 8 帧），成片上球员的鞋
#   在贴片右缘被切成两截。加密到 6 fps，误差降到 ±0.083 秒（2~3 帧）。
# - **右缘**是投票选出来的（`segment_board_edge` 要「两票起步」才算可信），
#   **票多了会改变可信度的分档**——同一段本来只有孤票的，三倍采样之后轻易凑
#   够两票，于是从「按后面段的下确界补」变成「按自己那一票」，而那一票可能
#   正是球员贴着板时读出来的噪声。所以这一头**一格都不许多**。
#
# 每隔 `BOARD_EDGE_EVERY` 取一个，取到的时刻和原来 2 fps 逐个相同
# （ffmpeg 的 `fps=6` 出 0、1/6、2/6…，每隔 3 个就是 0、0.5、1.0…）。
# 代价只有管子里多两倍的字节（一段十秒 60 格 × 155 KB ≈ 9 MB），解码不变。


def board_edge_timeline(source: Path, box: tuple[int, int, int, int],
                        start: float, end: float,
                        runner=subprocess.run,
                        fps: int = BOARD_SCAN_FPS,
                        ) -> list[tuple[float, int | None, bool]]:
    """**一次解码**量出这一段里板的右缘随时间怎么走。返回 [(段内秒, 右缘或 None)]。

    ⚠️ **为什么要按时间轴量，而不是像原来那样抽几帧取个众数**：板在源片里
    **会在段中途消失**（一分打完转播就把它淡出）——而 `score_inset` 是**一段
    一个布尔**，于是「这一段有板」这句话对半截窗口是假的，回贴照旧执行，
    贴上去的是**一块没有板的球场**。2026-09-03 量吴易昺那条成片：
    14 段里 4 段中招，**合计 23.8 秒 ＝ 正片的 19%**，最长的一段连着贴了 10 秒
    （第 11 段，源片 157.2~167.0）。

    它长什么样：贴片和真画面同色（都是球场），所以不是一块黑，是**一道竖直
    的接缝** ——球员的腿走到 x≈390 会断成两截。渲染不报错、`--dry-run` 查不了
    （要解源片）、`check_reel_landed` 也不查，**只有把成片拉回来逐秒切贴片区
    才看得见**。

    **一次解码，不是 N 次 seek**：原来 6 个采样点是 6 次关键帧 seek，成本和这里
    解一遍同一段差不多，而这里拿到的是**密到 0.5 秒的整条时间线**——右缘和
    在场区间一次都算出来，不用为了密度再付一遍钱。
    """
    import numpy as np  # noqa: PLC0415

    x0, y0, _x1, y1 = box
    w, _h = probe_size(source)
    bw, bh = w - x0, y1 - y0
    span = max(0.05, end - start)
    proc = runner(
        ["ffmpeg", "-v", "error", "-ss", f"{max(0.0, start):.3f}",
         "-t", f"{span:.3f}", "-i", str(source), "-an", "-sn",
         "-vf", f"format=rgb24,crop={bw}:{bh}:{x0}:{y0},fps={fps}",
         "-f", "rawvideo", "-"],
        capture_output=True, check=False)
    raw = proc.stdout or b""
    per = bw * bh * 3
    out: list[tuple[float, int | None, bool]] = []
    for k in range(len(raw) // per):
        band = np.frombuffer(raw[k * per:(k + 1) * per],
                             dtype=np.uint8).reshape(bh, bw, 3)
        edge = board_right_edge_in_band(band)
        out.append(((k + 0.5) / fps,
                    None if edge is None else x0 + edge,
                    board_present_in_band(band)))
    if not out:
        print(f"    [score] ⚠️ {start:.1f}s 段一帧都没解出来"
              f"（要 {bw}×{bh}×3={per} 字节/帧）——这不是「板不在画面里」，"
              "是解码本身失败（源片损坏/时刻越界），别照着「回放/切走」改 spec")
    return out


def board_present_spans(timeline: list[tuple[float, int | None, bool]],
                        span: float, fps: int = BOARD_SCAN_FPS,
                        ) -> list[tuple[float, float]]:
    """时间线 → **板真的在画面里**的那几段（段内秒，左闭右开）。

    区间取**确认检出的采样点**连成的段，两头各往外放**半格**——也就是说
    边界落在最后一个「在」和第一个「不在」的**中点**上，误差 ±半格。

    ⚠️⚠️ **这条 docstring 原来写的是「往窄里收，不往宽里放……宁可少贴」，
    而代码一直是往外放半格——规矩和实现打架，2026-09-03 才发现。** 现在按
    代码写，因为往哪边偏都不对：

    | 偏的方向 | 画面上是什么 |
    |---|---|
    | 多贴（现在这样，误差半格） | 板已经淡出而还在贴 → 一块球场贴在球场上，接缝处人会被切成两截 |
    | 少贴 | 板还在而不贴了 → 露出转播那半条板，两个名字被画面左缘裁掉 |

    **两个都是可见的坏，没有哪一边明显更轻**，所以取中点（无偏），
    真正的杠杆是**把格子变密**——见 `BOARD_SCAN_FPS` 那段注释，
    2026-09-03 从 2 fps 加密到 6 fps，边界误差从 ±0.25 秒降到 ±0.083 秒。

    ⚠️ 连段的容差和「整段都在」的容差都写成**秒**（`BOARD_GAP_BRIDGE` /
    `BOARD_FULL_TOL`），不写成「几格」：写成格数的话，加密采样会把它们一起
    收紧——球员走过板挡住半秒本来能连上，加密之后就断成两截，再被
    `BOARD_SPAN_MIN` 各自丢掉，**结果是加密采样反而少贴了**。

    短于 `BOARD_SPAN_MIN` 的孤立片段整个丢掉：那多半是球员正好走过板的位置
    被读成了「有板」，贴半秒又撤是闪烁，比不贴糟。
    """
    hits = [t for t, _e, present in timeline if present]
    if not hits:
        return []
    step = 1.0 / fps
    runs: list[list[float]] = []
    for t in hits:
        if runs and t - runs[-1][1] <= BOARD_GAP_BRIDGE:
            runs[-1][1] = t
        else:
            runs.append([t, t])
    out = []
    for a, b in runs:
        lo, hi = max(0.0, a - step / 2), min(span, b + step / 2)
        if hi - lo >= BOARD_SPAN_MIN:
            out.append((round(lo, 3), round(hi, 3)))
    return out


def board_right_edges(source: Path, box: tuple[int, int, int, int],
                      times: list[float],
                      runner=subprocess.run) -> list[tuple[float, int | None]]:
    """在给定的几个时刻上量板的右缘（源片坐标）。返回 [(时刻, 右缘或 None)]。

    ⚠️ **按 `-ss` 逐点抓，不整条过一遍**：成本跟段数走，不跟片长走
    （14 段 × 5 点 = 70 次关键帧 seek，每次零点几秒），而且要的答案本来就是
    「这一段里板有多宽」。整条扫一遍要把整个 1080p 解一遍，白花的时间加在
    每一趟渲染上。

    ⚠️ 抓不到帧、或者那一帧里板不在（回放/切走/镜头拉近），都返回 None 而不是
    报错——**「板不在」是这条线上的常态**，回放段本来就不该开回贴。

    ⚠️⚠️ **`format=rgb24` 必须排在 crop 前面**（2026-08-31 德约那条整趟量空
    换来的）：yuv420p 上 crop 奇数高度会被 ffmpeg **静默舍成偶数**——
    scorebox 写 y∈[887,980]（高 93）时每帧少一行、字节数差 5448，下面那道
    「不足就当没抓到」的守卫把 60/60 帧全判成 None，十个段全部退回最宽兜底。
    先转 rgb24 再 crop 就没有色度子采样的约束，奇数尺寸精确输出。
    而「抓帧短了」和「板不在画面里」在返回值上是同一个 None，所以短读要
    **单独出声**——那次它就是被读成了「板可能整段不在画面里」。
    """
    import numpy as np  # noqa: PLC0415

    x0, y0, _x1, y1 = box
    w, h = effective_size(source)
    bw, bh = w - x0, y1 - y0
    out: list[tuple[float, int | None]] = []
    short = 0
    for t in times:
        proc = runner(
            ["ffmpeg", "-v", "error", "-ss", f"{max(0.0, t):.3f}",
             "-i", str(source), "-frames:v", "1",
             "-vf", f"{conform_prefilter(source)}format=rgb24,crop={bw}:{bh}:{x0}:{y0}",
             "-f", "rawvideo", "-"],
            capture_output=True, check=False)
        raw = proc.stdout or b""
        if len(raw) < bw * bh * 3:
            short += 1
            out.append((t, None))
            continue
        band = np.frombuffer(raw[:bw * bh * 3], dtype=np.uint8).reshape(bh, bw, 3)
        edge = board_right_edge_in_band(band)
        out.append((t, None if edge is None else x0 + edge))
    if short:
        print(f"    [score] ⚠️ {short}/{len(times)} 帧抓取不完整"
              f"（要 {bw}×{bh}×3={bw * bh * 3} 字节）——这不是「板不在画面里」，"
              "是抓帧本身失败（源片损坏/时刻越界/滤镜被降尺寸），别照着"
              "「回放/切走」去改 spec")
    return out


def segment_board_edge(edges: list[tuple[float, int | None]],
                       ) -> tuple[int | None, list[tuple[int, int]]]:
    """把一段里那几个采样点收成**一个**右缘。返回 (右缘或 None, 直方图)。

    **取「至少被两帧支持过」的那几档里最宽的那个**（一帧都撑不起两票时才退回
    最宽的那一帧）。两条规矩各拦一头：

    「取最宽」是因为两边的失败不对等——

      · 裁窄了是**静默**的失败——最右那几列比分被贴片藏在自己底下，画面上
        什么都看不出来，没有任何闸会响
      · 裁宽了只是多盖几个像素球场，看得见，而且被调用方按 spec 的
        `scorebox` 右缘**封了顶**（最坏也就退回老行为）

    所以「板在这一段中途长了一列」（一盘正好在段里打完）这种情况按宽的裁：
    对前半段多盖一点，不会把后半段的比分列吞掉。

    「至少两帧」是因为**取最宽会把噪声一起取上**：拿这条片子的 104 格记分条
    缩略图墙实测，82 格量到板，其中三大簇（580/618/655，对得上手量的
    583/618/656）占 72 格，剩下 10 格是散的——而**读得比真值宽**的那几格
    （635/640/650/700）正好是取最宽会中招的那种。一段采 6 帧，真值拿 5~6 票、
    噪声拿 1 票，「两票」这条线把它们分得很干净。⚠️ 代价是：板正好在这一段
    **末尾**才长起来（宽的那一档只占 1 帧）时会按窄的裁，那一小段的最后一列
    比分会被藏住——直方图会打出两簇，人看见了就用 `{"x2": N}` 钉死或者把这
    一段拆开，那正是 `x2` 这个口子该用的时候。

    ⚠️ 另一类噪声（板和右边的东西连成一片、一路读到画面边缘）已经在
    `board_right_edge_in_band` 里被判成 None——**那一层不做掉的话，这儿
    「两票」也拦不住它**（它读到的都是同一个数：带宽）。

    直方图 [(值, 次数)] 按值排序，**要打出来给人看**：两簇就说明板在这一段
    中途长过，人才知道要不要把这一段拆开裁得更紧。
    """
    vals = [v for _t, v in edges if v is not None]
    buckets: dict[int, list[int]] = {}
    for v in vals:
        buckets.setdefault(round(v / 4) * 4, []).append(v)
    hist = sorted((k, len(g)) for k, g in buckets.items())
    backed = [k for k, g in buckets.items() if len(g) >= 2]
    if backed:
        return max(buckets[max(backed)]), hist
    return (max(vals) if vals else None), hist


# 邻段读数互相框的容差（源片像素）。现量本身对真值抖 ±5（578/617/652 对
# 583/618/656），比这大的分歧才算「和邻段打架」。
_BOARD_MONO_TOL = 8


def _claim_board_spans(seg: "Segment", i: int,
                       spans: list[tuple[float, float]], span: float) -> str | None:
    """把量出来的在场区间写回这一段——**整段都在就不写**（照旧整段回贴）。

    三条出路，按「这一段到底有多少时间是有板的」分：

    - **一格都没检出** → 报错。`score_inset: true` 说的就是「这一段有板」，
      整段都没有，那是写错了，该写 `false` ＋ `_score_inset_why`。
      ⚠️ 这一条**必须硬**：在这之前它只在日志里说一句「板可能整段不在画面里」，
      而没有人会去读一条绿 run 的日志——吴易昺那条第 11 段就是这么贴了 10 秒
      球场出去的。
    - **整段（或几乎整段）都在** → `spans = None`，一个字节都不变，
      和这条闸装上之前逐帧相同。
    - **只有一截在** → 只贴那一截。**不再要求作者去拆段**：板什么时候淡出是
      转播的行为，和「这一段在讲什么」没关系，逼人按它拆段会把叙事切碎。
    """
    if not spans:
        return f"第 {i + 1} 段（源片 {seg.start:.1f}~{seg.end:.1f}s）"
    covered = sum(b - a for a, b in spans)
    if len(spans) == 1 and covered >= span - BOARD_FULL_TOL:
        return None                 # 整段都在，照旧
    seg.score_inset_spans = tuple(spans)
    shown = "  ".join(f"{seg.start + a:.1f}~{seg.start + b:.1f}" for a, b in spans)
    print(f"    [score] 第 {i + 1} 段板只在 {covered:.1f}/{span:.1f}s 里"
          f"（源片 {shown}）——只在这几段回贴，其余照原画面走。"
          "板中途淡出是转播的行为，不用为它拆段")


def resolve_board_insets(sources: dict[str, Path], segments: list["Segment"],
                        samples: int = 6, runner=subprocess.run) -> None:
    """把开了 `score_inset: true` 的段的板右缘**现量出来**，就地写回 segment。

    ⭐ 账号所有者 2026-08-29：「比分板的宽度会变化的，所以不能固定宽度去切，
    要自适应。」在这之前右缘是**手量三档写进 spec** 的（美网的板每打完一盘
    +38px），每条新片子都要把成片拉回本地逐帧放大读边框——这个仓库反复说过
    「修法不是提醒自己下次记得抄，是把手抄这一步去掉」。

    **在 render 里量，不在 probe 里量**：这儿源片和 spec 都在手上，一条路
    走到底，不用担心 probe.json 认领不上时静静退回一个错的宽度（「一个数
    写两处必分叉」）。成本跟**段数**走不跟片长走——每段 `samples` 个关键帧
    seek，不整条解一遍。

    ⭐⭐ 账号所有者 2026-08-31：「固定长度不太合适，会截取太多空的画面遮挡了
    真实画面。」某一段自己量不出（特写做背景、球员贴板）时，原来退回 spec 的
    scorebox 最宽兜底——那正是被点掉的「固定长度」。现在先退**时间单调性**：
    同一条源片是按时间顺序剪的集锦，板每打完一盘 +38px、**从不变窄**，所以
    「后面段量到的最小值」永远是本段的安全上界（≥ 本段真宽，且比最宽兜底紧
    得多）。按可信度分三档，逐档退：

      本段两票起步的可信读数        → 直接用，永远不被邻段改写
      本段只有孤票/一帧都没检出     → 用后面段可信读数的最小值
      后面也没有任何可信读数        → 孤票封顶兜底（老行为），或最宽兜底

    ⚠️ 补齐一律往**宽**的那头补（用后段的下确界，不用前段的上确界）：前段的
    读数是本段真宽的**下界**——中间要是正好打完一盘，按它裁会把新长出来的
    比分列藏在贴片底下，而那是静默的失败。宁可偏宽几十像素，不许裁窄。

    ⚠️ 量不出来且单调性也帮不上（后面没有可信读数）**不报错**，退回 spec 的
    `scorebox`（最宽那一档）并说一声——看得见（多盖一截球场），不是静默的坏。
    """
    picked: dict[int, tuple[int | None, list[tuple[int, int]], bool]] = {}
    no_board: list[str] = []
    for i, seg in enumerate(segments):
        if not (seg.score_inset and (seg.score_inset_auto or seg.score_inset_windows)):
            continue
        src = sources.get(seg.source)
        if src is None or not Path(src).is_file():
            continue
        x0, y0, x1, y1 = seg.score_inset
        span = max(0.1, seg.end - seg.start)
        edges = board_edge_timeline(Path(src), (x0, y0, x1, y1),
                                    seg.start, seg.end, runner)
        if seg.score_inset_windows:
            edges = [(t, e if any(a <= t < b for a, b in seg.score_inset_windows) else None,
                      p and any(a <= t < b for a, b in seg.score_inset_windows))
                     for t, e, p in edges]
        spans = board_present_spans(edges, span)
        if seg.score_inset_windows:
            spans = [(max(a, c), min(b, d)) for a, b in spans
                     for c, d in seg.score_inset_windows if max(a, c) < min(b, d)]
        if (bad := _claim_board_spans(seg, i, spans, span)):
            no_board.append(bad)
        if not seg.score_inset_auto:
            continue
        # ⚠️ 取**每组的中间那一格**（`E // 2`），不是第 0 格：时间轴的时刻是
        # 格心 `(k+0.5)/fps`，所以 6 fps 里 k=1,4,7… 的时刻正好是 0.25、0.75、
        # 1.25——和原来 2 fps 的格心逐个相同。取第 0 格会整体偏早 1/6 秒。
        edge, hist = segment_board_edge(
            [(t, e) for k, (t, e, _p) in enumerate(edges)
             if _p and k % BOARD_EDGE_EVERY == BOARD_EDGE_EVERY // 2])
        # segment_board_edge 有两票起步的桶时返回的就是那一档——「可信」
        # 由此推出，不用改它的签名
        picked[i] = (edge, hist, edge is not None
                     and any(n >= 2 for _v, n in hist))

    def _later_floor(seg: "Segment") -> int | None:
        """后面段可信读数的最小值——本段真宽的安全上界（板从不变窄）。
        ⚠️ 只让**可信**读数当界、只给**不可信**的段补：可信读数永远原样用，
        所以不存在两个读数互相钳制的环。"""
        vals = [picked[j][0] for j in picked
                if segments[j].source == seg.source and picked[j][2]
                and segments[j].start > seg.start
                and picked[j][0] is not None]
        return min(vals) if vals else None

    for i, (edge, hist, trusted) in picked.items():
        seg = segments[i]
        x0, y0, x1, y1 = seg.score_inset
        shown = "  ".join(f"{v}×{n}" for v, n in hist) or "一帧都没检出"
        note = ""
        # ⭐⭐ 账号所有者 2026-09-24：「不要写死宽度啊」。量到的可信右缘**不再按
        # spec 的 scorebox 右缘封顶**——原来这里是 `min(量到的 + PAD, x1)`，于是
        # spec 那个数写窄了，量得再准也照切：`zhang-cocciaretto-bjk-cup-2026-qf`
        # 写了 520，板带着当前分那一格到 ~548 / ~587，成片里 30/40/AD 只剩半个字、
        # 第二盘当前分整列不见，渲染和 QC 一声不吭。现在 spec 的右缘只在**量不出**
        # 和**只有孤票**时当兜底（孤票可能是球员贴板读出来的噪声，仍然封顶），
        # 可信读数（本段两票起步、或后面段可信读数的下确界）原样用，只按画幅封顶。
        capped = True
        if trusted:
            final = edge
            capped = False
            if len(hist) > 1:
                note = (" ⚠️ 这一段里板不止一种宽度（多半是一盘正好在段中"
                        "打完），按最宽的裁——要裁得更紧就把这一段拆开")
        elif (floor := _later_floor(seg)) is not None:
            final = floor
            capped = False
            note = ("；本段读数撑不起两票（多半是特写做背景或球员贴板），"
                    f"按时间单调性用后面段可信读数的最小值 {floor}——"
                    "板从不变窄，它是本段的安全上界，比最宽兜底紧")
        elif edge is not None:
            final = edge
            note = "；只有孤票、后面也没有可信读数，按最宽那一票（封顶兜底）"
        else:
            print(f"    [score] 第 {i + 1} 段量不出板的右缘（{shown}），"
                  f"退回 spec 的 scorebox 右缘 {x1}——板可能整段不在画面里"
                  "（回放/切走），那种段本来就该写 score_inset: false")
            continue
        got = int(final) + BOARD_EDGE_PAD
        if capped:
            got = min(got, x1)
        elif got > x1:
            # 只在真要越过 spec 右缘时才探画幅——量到的右缘本来就在画面里，
            # 这一刀只防 PAD 把它推出画外；不越界就不必碰源片
            got = min(got, probe_size(Path(sources[seg.source]))[0])
        if not capped and got > x1:
            note += (f"；⚠️ 比 spec 的 scorebox 右缘 {x1} 宽——按量到的贴，"
                     "spec 那个数只是量不出来时的兜底，不是上限")
        seg.score_inset = (x0, y0, got, y1)
        print(f"    [score] 第 {i + 1} 段板右缘取 {int(final)}"
              f"（+{BOARD_EDGE_PAD} 余量 → 裁到 {got}，spec 的兜底是 {x1}）"
              f"；采样 {shown}{note}")

    if no_board:
        raise ReelError(
            "这几段开着 `score_inset: true`，可是**整段都没有记分条**：\n  "
            + "\n  ".join(no_board) + "\n\n"
            "回贴会把一块**没有板的球场**原样贴到画面左下角。它和真画面同色，"
            "所以不是一块黑，是**一道竖直的接缝**——球员的腿会在那儿断成两截，"
            "而渲染不报错、`--dry-run` 查不了（要解源片）、`check_reel_landed` "
            "也不查。2026-09-03 量吴易昺那条已发成片：14 段里 4 段中招，"
            "合计 23.8 秒＝正片的 19%。\n"
            '这种段该写 `"score_inset": false` ＋ 一句 `_score_inset_why`'
            "（回放／切走／全屏图形／休息时段／这一分还没开始）。\n"
            "⚠️ **先打开 probe 的 `score_*.jpg`**（2 秒一格，就是源片左下角那一块）"
            "数一眼这几秒有没有那块深蓝板，别照着「这一段在讲什么」猜。")


def require_live_sound(source: Path, spec: dict) -> float | None:
    """正常制作仅确认实际源音轨存在；显式特殊音频模式保留旧条款。"""
    if reel_source_audio_policy.normal_source_audio(spec):
        if not _has_audio(source):
            raise ReelError(f"{source.name} 没有音频流：正常制作需要带现场原声的源片")
        print(f"[原声] {source.name} 音频流存在；原样保留，不测响度")
        return None
    peak = audio_peak_db(source)
    if peak is None:
        print(f"[原声] {source.name} 没有可用音频流")
    else:
        print(f"[原声] {source.name} 音轨峰值 {peak:.1f} dBFS")
    if peak is None or peak < SILENT_PEAK_DB:
        claimed = str(spec.get("silent_source", "")).strip()
        if not claimed:
            raise ReelError(
                f"{source.name} 没有可用的现场声"
                + ("（没有音频流）" if peak is None
                   else f"（峰值 {peak:.1f} dBFS，低于 {SILENT_PEAK_DB:g}，"
                        "整条轨是数字静音）") + "。\n"
                "整片会只剩解说，球声和观众声全没有，而闪避那一套会空转。\n"
                "三条出路：① spec 里写 `source_audio` 指一份单独的音轨合上；"
                "② 换一个带声音的源片；"
                "③ 确实只能这样，就在 spec 顶层写 "
                '`"silent_source": "为什么可以"` 认领下来。')
        print(f"[原声] 认领哑源片：{claimed}")
    return peak


def contain_keep_width(source_w: int, ratio: float | None = None) -> int:
    """contain 模式横向保留多少像素。**从源片宽度算，不是写死 1920。**

    原来写的是 `int(1920 * CONTAIN_KEEP)`，隐含「源片一定是 1920 宽」。
    854 宽的存档素材照这个算出 1190px 的窗口，比源片本身还宽——ffmpeg 直接
    拒掉 `crop`。而就算按比例算出 529px，放到 1080 宽也是放大 2.04 倍，
    **比整幅不裁（1.26 倍）还糊**：低清源片上「裁一点让主体大些」是反的。

    所以这里两层：按比例算，再用 `CONTAIN_MAX_UPSCALE` 兜住下限。
    1920 的源片算出来 1190，远在下限之上，**一格都不动**。
    """
    # `ratio`：这一段 spec 里写的 `contain_keep`（没写就是全局 CONTAIN_KEEP）。
    # 双打四人回合宽景要比单打留得宽——账号所有者 2026-09-26 看拉沃尔杯双打：
    # 「你这画面裁切过多了啊」。
    keep = int(source_w * (CONTAIN_KEEP if ratio is None else ratio)) // 2 * 2
    floor = min(source_w, int(math.ceil(VIDEO_W / CONTAIN_MAX_UPSCALE))) // 2 * 2
    if keep < floor:
        print(f"    [contain] 源片只有 {source_w} 宽，按 {CONTAIN_KEEP:g} 裁到 "
              f"{keep} 再放到 {VIDEO_W} 是放大 {VIDEO_W / max(keep, 1):.2f} 倍；"
              f"少裁一点，窗口抬到 {floor}（放大 {VIDEO_W / floor:.2f} 倍）")
        keep = floor
    return keep


# 存档素材的清晰度下限。`MIN_SOURCE_H` 拦的是「yt-dlp 悄悄退到低画质那一档」
# ——那是个**下载事故**，换 client 重下就好。而 2012 年赛事官方频道上传的
# 那批片子**本来就只有 854×480**：八种 player client 全试过，两种能下下来的
# 都是这个尺寸，换 cookie 也变不出更高的。
#
# 拿前者的闸去拦后者，等于把一整段只此一份的历史挡在门外——而这条线的规矩是
# **精准优先于清晰**（锦织圭那张 682×1024 就是这么留下来的：它是唯一能自证
# 是那场决赛、又真在比赛里的画面）。
#
# 所以低清不是自动放行，是**显式认领**（`archival: {源键: "为什么只有这么高"}`），
# 和 `mixed_fps` / `silent_source` / `conform` 一个形状。
MIN_ARCHIVAL_H = 400


def archival_claims(spec: dict | None) -> dict[str, str]:
    """读 `archival` 认领表并校验形状。空表也是合法的（绝大多数片子）。"""
    declared = (spec or {}).get("archival") or {}
    if not isinstance(declared, dict) or not all(
            isinstance(v, str) and v.strip() for v in declared.values()):
        raise ReelError(
            'archival 要写成 {"源键": "为什么这条只有这么高"}——'
            "理由是给下一个人看的：他要能分清这是「素材本来就这样」"
            "还是「这一趟下载退到了低画质」。")
    return {k: v.strip() for k, v in declared.items()}


_MUCHOVA_NATIVE_720_CROP_URLS = frozenset({
    "https://players.brightcove.net/6041795521001/te01Hqw71_default/index.html?videoId=6399578560112",
    "https://players.brightcove.net/6041795521001/te01Hqw71_default/index.html?videoId=6391563293112",
    "https://x.com/WTA/status/2022719051408052453",
})

# 2026-10-22: the owner explicitly reiterated full-canvas crops for this
# Rybakina film, with measured person centers for its interviews. Keep the
# exception bound to this episode and the three actual official 720p sources;
# it does not relax the native floor or archival defaults for other films.
_NATIVE_720_CROP_URLS_BY_EPISODE = {
    # 《Walkover》（walkover-story-2026）v2 对齐重推·孙心然段：账号所有者
    # 2026-10-30 拍板换实拍。WTA 官网本场（广州 R2 孙心然 vs 蒂莫费娃）
    # 官方集锦仅 1280×720 一档；所有者要全画布裁切呈现（与主源 sin 同款
    # 按原生几何取窗），不走 contain 档案位。只登记这条存档 URL。
    "walkover-story-2026": frozenset({
        "https://github.com/robertyang87/tennislive/releases/download/source-wo26sunwta1/wo26sunwta1.mp4",
    }),
    # 《中国赛季回顾》（china-season-review-2026）孙心然广州段：同一条已存档
    # 官方集锦、同一份所有者授权（2026-10-30 拍板全画布裁切呈现；2026-11-09
    # 所有者定案本期复用该源作孙心然第二幕两窗）。只登记这条存档 URL。
    # 布克沙段：2026-11-09 源核查红旗更正取源——WTA 官网中网 R2 本场官方
    # 集锦（Brightcove 6406166508112）实存、官网仅 1280×720 一档；按所有者
    # 「有视频尽量全部用视频」立规取用本场实拍（救破发点段＋赛点原声段），
    # 按原生几何取窗呈现。只登记这条存档 URL。
    "china-season-review-2026": frozenset({
        "https://github.com/robertyang87/tennislive/releases/download/source-wo26sunwta1/wo26sunwta1.mp4",
        "https://github.com/robertyang87/tennislive/releases/download/source-6406166508112/6406166508112.mp4",
    }),
    "muchova-finals-2026": _MUCHOVA_NATIVE_720_CROP_URLS,
    "rybakina-finals-2026": frozenset({
        "https://players.brightcove.net/6041795521001/te01Hqw71_default/index.html?videoId=6406171767112",
        "https://players.brightcove.net/6041795521001/te01Hqw71_default/index.html?videoId=6393472230112",
        "https://players.brightcove.net/6041795521001/te01Hqw71_default/index.html?videoId=6393459104112",
    }),
}


def source_crop_claims(spec: dict) -> dict[str, dict]:
    """Opt in to each source's native crop geometry, without conforming its pixels.

    The native short side must remain >=1080, except the exact 720p sources the
    owner authorized for the named episode. Archival contain stays the default.
    """
    declared = spec.get("source_crop") or {}
    if not isinstance(declared, dict):
        raise ReelError("source_crop 必须按源键写 reason、fill_y、min_height")
    if not declared:
        return {}
    urls = spec_sources(spec)
    if set(declared) - set(urls):
        raise ReelError("source_crop 的源键不在 sources 里")
    if spec.get("layout", "full") not in (None, "full"):
        raise ReelError("source_crop 只支持铺满画布的 full 版式")
    if set(declared) & set(spec.get("conform") or {}):
        raise ReelError("同一源不能同时声明 source_crop 和 conform")
    primary = next(iter(urls))
    for key, claim in declared.items():
        if (not isinstance(claim, dict)
                or set(claim) - {"reason", "fill_y", "min_height", "approved_by"}
                or not isinstance(claim.get("reason"), str)
                or not claim["reason"].strip()):
            raise ReelError("source_crop 每源要有非空 reason，只认 fill_y、min_height、approved_by")
        fy = claim.get("fill_y", .5)
        floor = claim.get("min_height", 1080)
        if (type(fy) not in (int, float) or not math.isfinite(fy) or not 0 <= fy <= 1
                or type(floor) is not int or floor not in (720, 1080)):
            raise ReelError("source_crop fill_y 要在0~1，min_height 只认1080或明确授权的720")
        if floor == 720 and not (
                urls[key] in _NATIVE_720_CROP_URLS_BY_EPISODE.get(spec.get("slug"), ())
                and claim.get("approved_by") == "user"):
            raise ReelError("source_crop 720p裁切仅限用户按本集和精确URL明确授权的源")
        uses = [s for s in spec.get("segments", [])
                if not (s.get("image") or s.get("title_card") or s.get("stat_card"))
                and s.get("source", primary) == key]
        if not uses or any(s.get("fit", "crop") != "crop" or s.get("track")
                           or s.get("square_pan") or s.get("score_inset")
                           or s.get("visual_image") for s in uses):
            raise ReelError("source_crop 源必须有实际fit=crop视频段，不跟随、不回贴记分条")
    return declared


def native_source_crop_window(width: int, height: int, *, cx: float = .5,
                              fill_y: float = .5, zoom: float = 1.) -> tuple[int, int, int, int]:
    """Return an even native (w,h,x,y) crop; never read or overwrite global geometry."""
    if width * VIDEO_H >= height * VIDEO_W:
        ch = height // 2 * 2
        cw = int(ch * VIDEO_W / VIDEO_H) // 2 * 2
    else:
        cw = width // 2 * 2
        ch = int(cw * VIDEO_H / VIDEO_W) // 2 * 2
    cw, ch = max(2, int(cw / zoom) // 2 * 2), max(2, int(ch / zoom) // 2 * 2)
    x = max(0, min(width - cw, round(cx * width - cw / 2))) // 2 * 2
    y = max(0, min(height - ch, round((height - ch) * fill_y))) // 2 * 2
    return cw, ch, x, y


def check_archival_fit(spec: dict, segments: list["Segment"]) -> None:
    """认领了低清的源，它的段必须 `fit: "contain"`。

    只有经过 source_crop 按集/精确URL验证的明确授权，才独立按原生几何裁切。

    3:4 裁切从 854×480 里取的是 360×480，放到 1080×1440 是**放大 3 倍**——
    正是 `resolve_crop` 那句报错说的「糊得没法看」。contain 那条路整幅铺，
    只放大 1.26 倍（见 `contain_keep_width`）。

    **闸排在下载之前**：这是 spec 的形状问题，`--dry-run` 就该红，
    不该等几百 MB 下完、渲到第一段切片才发现。
    """
    native = source_crop_claims(spec)
    claimed = archival_claims(spec)
    if not claimed:
        return
    keys = set(spec_sources(spec))
    unknown = sorted(set(claimed) - keys)
    if unknown:
        raise ReelError(f"archival 里的 {unknown} 不在 sources 里")
    bad = [i + 1 for i, s in enumerate(segments)
           if not s.image and s.source in claimed and s.fit != "contain"
           and s.source not in native]
    if bad:
        raise ReelError(
            f"第 {bad} 段取自认领过的低清源（{sorted(claimed)}），"
            '却还在按 3:4 裁切。\n'
            "854×480 裁成 3:4 只有 360×480，放到 1080×1440 是放大 3 倍；"
            "整幅铺进来（`\"fit\": \"contain\"`）只放大 1.26 倍。\n"
            "存档素材一律 contain——纪录片就是这么放老画面的。")
    print(f"[存档] contain源 {sorted(set(claimed) - set(native))}；"
          f"用户明确授权原生裁切源 {sorted(set(claimed) & set(native))}")


def resolve_crop(source_w: int, source_h: int, crop_y: int | None = None,
                 archival: str = "", layout: str = "full") -> None:
    """在源片里取**最大的 3:4 窗口**（带式版式取 6:5 窗口），太小的源片直接拒掉。

    **下到 360p 也算「下载成功」**——yt-dlp 退到低画质那一档时不会报错，
    看起来一切正常，直到 `crop=810:1080` 撞上 640×360 的源片才炸在第一段切片上
    （run 30412173035）。所以这里既换算、也把不合格的源片挡在开跑前，
    别等渲了一半才发现。

    **两种朝向都要认。** 原来只按高度算，隐含「源片一定比 3:4 宽」——
    转播集锦确实都是 16:9。但 Tennis TV 的**竖版短片**是 1180×2114，
    照旧算出来 `CROP_W = 1584 > 1180`，`crop` 直接被 ffmpeg 拒掉。
    竖版源片要反过来：宽度顶满，在高度上取一段。

    `crop_y` 是竖版源片的纵向落点，spec 里给。**不给就居中，而居中往往是错的**
    ——手机录屏的顶上压着进度条、标题、关闭叉和台标，底下压着上滑箭头，
    居中会把台标留在画面里。黄泽林那条量出来是 345（渲了 310/345/380 三档比
    出来的：310 台标还在、记分条被切掉一行，380 白丢 35px）。
    """
    global CROP_H, CROP_W, CROP_Y, LAYOUT
    LAYOUT = layout or "full"
    floor = MIN_ARCHIVAL_H if archival else MIN_SOURCE_H
    if source_h < floor:
        raise ReelError(
            f"源片只有 {source_w}×{source_h}，太小了（要求高 ≥ {floor}）。"
            "裁成 3:4 再放到 1080 宽是放大好几倍，成片糊得没法看。"
            "多半是 yt-dlp 退到了低画质那一档——换 player client 重下，"
            "或者换一个能拿到 720p 以上的源。"
            + ("" if archival else
               "\n真的只有这么高（比如 2012 年的赛事官方上传），"
               '就在 spec 顶层写 `"archival": {"源键": "为什么只有这么高"}` '
               "认领下来，那些段一律 `\"fit\": \"contain\"`。")
        )
    if archival:
        print(f"[存档] 主源 {source_w}×{source_h} 低于常规下限 {MIN_SOURCE_H}，"
              f"按认领放行：{archival}")
    if LAYOUT == "band":
        # 带式：高度顶满、窗口 9:8。竖版/太窄的源片装不下这个窗口——带式是给
        # 16:9 转播源设计的（画面带里要装下整个球场，记分条靠回贴），窄源片
        # 直接拒，别静默退回全出血（退回去的样子和「忘了写 layout」一模一样）。
        CROP_H = source_h // 2 * 2
        CROP_W = int(round(CROP_H * BAND_PIC_RATIO)) // 2 * 2
        CROP_Y = 0
        if CROP_W > source_w:
            raise ReelError(
                f"带式版式要在源片里取 9:8 窗口（{CROP_W}×{CROP_H}），"
                f"而源片只有 {source_w}×{source_h} 宽。"
                "带式是给 16:9 横幅转播源设计的——竖版或窄源片用不了，"
                "把 spec 顶层的 `\"layout\": \"band\"` 拿掉走全出血。")
        print(f"[裁切] 源片 {source_w}×{source_h} → 带式 9:8 窗口 "
              f"{CROP_W}×{CROP_H}（画面带 {VIDEO_W}×{BAND_PIC_H}，"
              f"顶带 {BAND_TOP}px / 底带 {VIDEO_H - BAND_TOP - BAND_PIC_H}px）")
        return
    if source_w * 4 >= source_h * 3:          # 比 3:4 宽：高度顶满
        CROP_H = source_h // 2 * 2
        CROP_W = int(round(CROP_H * 3 / 4)) // 2 * 2
        CROP_Y = 0
        shape = "横幅"
    else:                                      # 比 3:4 竖：宽度顶满
        CROP_W = source_w // 2 * 2
        CROP_H = int(round(CROP_W * 4 / 3)) // 2 * 2
        default_y = (source_h - CROP_H) // 2 // 2 * 2
        CROP_Y = default_y if crop_y is None else int(crop_y) // 2 * 2
        if CROP_Y < 0 or CROP_Y + CROP_H > source_h:
            raise ReelError(
                f"crop_y={crop_y} 超出源片：窗口 {CROP_W}×{CROP_H} 放在 y={CROP_Y}，"
                f"下沿 {CROP_Y + CROP_H} 超过源片高度 {source_h}。")
        shape = f"竖版，纵向落点 y={CROP_Y}" + (
            "（居中，spec 没给 crop_y）" if crop_y is None else "")
    print(f"[裁切] 源片 {source_w}×{source_h} → 3:4 窗口 {CROP_W}×{CROP_H}（{shape}）")


def native_frame_rate(path: Path) -> tuple[str, float]:
    """Read the decoder's frame clock, before any output-rate conversion."""
    raw = run("ffprobe", "-v", "error", "-select_streams", "v:0",
              "-show_entries", "stream=r_frame_rate",
              "-of", "default=nw=1:nk=1", str(path)).stdout.strip()
    rate = Fraction(raw)
    if rate <= 0:
        raise ReelError(f"源片帧率无效：{raw!r}")
    return raw, float(rate)


def resolve_fps(path: Path) -> tuple[str, float]:
    """普通源跟随原帧率，高帧率源按整数倍降到 24~30 fps。

    分数式要原样传给 `fps=`：29.97 写成 `30000/1001` 才是准的，写 `29.97`
    会一点点漂。50→25、59.94→29.97、60→30 都是整除抽帧，不会像把
    25 硬改成 30 那样周期性补帧；像素量却能减半，这是高帧率源出片最稳的
    时间杠杆。离谱的值（<10 或 >120）不认，退回 30 并说出来。
    """
    raw = run("ffprobe", "-v", "error", "-select_streams", "v:0",
              "-show_entries", "stream=r_frame_rate",
              "-of", "default=nw=1:nk=1", str(path)).stdout.strip()
    return target_fps(raw)


def target_fps(raw: str, *, quiet: bool = False) -> tuple[str, float]:
    """`resolve_fps` 的规则本身：源片报的帧率写法 → 成片帧率。拆出来是给
    `--dry-run` 用的——它手里只有 probe.json 里记的 `fps`，没有源片（`probe_audio`
    要按成片帧率定每个 part 的音轨能被 `-shortest` 截短多少）。规则只此一份。"""
    say = (lambda *_a, **_k: None) if quiet else print
    try:
        num, den = (raw.split("/") + ["1"])[:2]
        source = Fraction(int(num), int(den))
        value = float(source)
    except (ValueError, ZeroDivisionError):
        value = 0.0
        source = Fraction(0, 1)
    if not 10.0 <= value <= 120.0:
        say(f"[fps] 源片报的帧率是 {raw!r}，不合常理，退回 30")
        return "30", 30.0
    if value > 30.5:
        divisor = max(2, round(value / 30.0))
        target = source / divisor
        target_value = float(target)
        if 23.5 <= target_value <= 30.5:
            expr = (str(target.numerator) if target.denominator == 1 else
                    f"{target.numerator}/{target.denominator}")
            say(f"[fps] 高帧率源整除降采样：{raw} / {divisor} → "
                f"{expr} = {target_value:.3f}")
            return expr, target_value
        say(f"[fps] 高帧率源 {raw} 找不到 24~30 fps 的整数除数，退回 30")
        return "30", 30.0
    say(f"[fps] 成片跟着源片走：{raw} = {value:.3f}")
    return raw, value


def fetch_captions(url: str, outdir: Path) -> Path | None:
    """把自动字幕连时间码拉下来，写成 `captions.txt`（`秒数<TAB>这一句`）。

    **为什么要它**：采访素材靠缩略图墙是选不了段的——一整条五分钟的访谈，
    每一帧都是一个人在说话，画面上分不出他这一秒在讲什么。要用他的原声，
    就得知道那句话落在第几秒。

    沙箱拿不到（timedtext 对这台机器返回 **0 字节的 200**，看起来和「这条片子
    没有字幕」一模一样——又一次「空结果先自证是真空」：播放页里明明列着
    `asr` 轨）。runner 的 IP 拿得到，所以收在 probe 里。

    拿不到就返回 None，**不影响 probe 的其余产物**：字幕是锦上添花，
    缩略图墙和切点才是这一步的主产物。
    """
    binary = shutil.which("yt-dlp") or shutil.which("yt_dlp")
    if not binary or ("youtube.com" not in url and "youtu.be" not in url):
        return None
    cookies: list[str] = []
    jar = os.environ.get("YT_COOKIES", "").strip()
    if jar and Path(jar).is_file():
        cookies = ["--cookies", jar]
    # **`-o` 要带 `%(ext)s`。** 写成一个没有扩展名的裸前缀时，yt-dlp 落盘的
    # 名字由它自己拼，我这边靠 glob 去猜——猜错就是「拿不到字幕」，
    # 和「这条片子没有字幕」长得一模一样。用惯例写法，名字就不用猜了。
    tmpl = str(outdir / "_subs.%(ext)s")
    notes: list[str] = []
    for label, extra in _ladder():
        proc = subprocess.run(
            [binary, *YTDLP_BASE, "--skip-download",
             "--write-auto-subs", "--write-subs",
             "--sub-langs", "en.*,en", "--sub-format", "json3/vtt/best",
             "-o", tmpl, url, *cookies, *extra],
            capture_output=True, text=True)
        got = sorted(outdir.glob("_subs*.json3")) + sorted(outdir.glob("_subs*.vtt"))
        if got:
            print(f"[字幕] {label} 拿到 {got[0].name}")
            break
        why = (proc.stderr or proc.stdout or "").strip()
        notes.append(f"### {label}\n{why[-1200:]}")
        print(f"[字幕] {label} 没拿到：{why[-160:]}")
    else:
        # **把失败原因落进产物里。** 「所有 client 都没拿到」有好几种成因
        # （这条片子真没字幕 / 这台机器被挡 / 我的参数写错），只印在日志里
        # 就得翻 run 才看得见，而 run 的日志翻起来很贵。写成文件跟着提交，
        # 下次一眼就知道该改参数还是该换路子。
        (outdir / "captions_debug.txt").write_text(
            "拿不到自动字幕，各 client 的原因如下：\n\n" + "\n\n".join(notes),
            encoding="utf-8")
        print("[字幕] 所有 client 都没拿到自动字幕 → captions_debug.txt")
        return None
    lines = _caption_lines(got[0])
    if not lines:
        return None
    dest = outdir / "captions.txt"
    dest.write_text("".join(f"{t:.2f}\t{s}\n" for t, s in lines), encoding="utf-8")
    for f in got:
        f.unlink(missing_ok=True)
    print(f"[字幕] {len(lines)} 句 → {dest.name}")
    return dest


def _caption_lines(path: Path) -> list[tuple[float, str]]:
    """json3 或 vtt → [(起始秒, 这一句)]。两种都认，因为 yt-dlp 给哪种看运气。"""
    text = path.read_text(encoding="utf-8", errors="replace")
    if path.suffix == ".json3":
        out = []
        for event in json.loads(text).get("events", []):
            body = "".join(s.get("utf8", "") for s in event.get("segs") or ())
            body = " ".join(body.split())
            if body:
                out.append((event.get("tStartMs", 0) / 1000, body))
        return out
    out, stamp = [], None
    for raw in text.splitlines():
        line = raw.strip()
        m = re.match(r"(\d+):(\d+):(\d+)[.,](\d+)\s*-->", line)
        if m:
            h, mi, s, ms = (int(g) for g in m.groups())
            stamp = h * 3600 + mi * 60 + s + ms / 1000
        elif line and stamp is not None and "-->" not in line:
            body = " ".join(re.sub(r"<[^>]+>", "", line).split())
            if body and (not out or out[-1][1] != body):
                out.append((stamp, body))
    return out


def probe_size(path: Path) -> tuple[int, int]:
    out = run("ffprobe", "-v", "error", "-select_streams", "v:0",
              "-show_entries", "stream=width,height",
              "-of", "csv=p=0:s=x", str(path)).stdout.strip()
    out = [ln for ln in out.splitlines() if ln.strip()][0]
    w, h = out.split("x")[:2]
    return int(w), int(h)


# --------------------------------------------------------------------------
# probe：下载 + 缩略图墙
# --------------------------------------------------------------------------

# YouTube 对机房 IP 一律「Sign in to confirm you're not a bot」——沙箱和
# GitHub 托管 runner 都中招（2026-07-28 实测两边都是这句）。不同的 player
# client 走的是不同的接口，被挡的程度不一样，所以按梯子一档档试，**每一档的
# 报错都打出来**：一句笼统的「下载失败」没法区分「这条视频不存在」「这台机器
# 被挡了」「格式选错了」。
#
# `web` / `mweb` / `tv` 这几档要 GVS PO token 才放行，装了 bgutil 的
# provider 之后 yt-dlp 会自己去取——所以有 provider 的时候把它们排在前面，
# 没有的话它们会最先失败、白等一轮，就排到后面去。
_POT_FIRST = [
    ("web(+POT)", ["--extractor-args", "youtube:player_client=web"]),
    ("mweb(+POT)", ["--extractor-args", "youtube:player_client=mweb"]),
    ("tv(+POT)", ["--extractor-args", "youtube:player_client=tv"]),
]
_PLAIN = [
    ("默认", []),
    ("android_vr", ["--extractor-args", "youtube:player_client=android_vr"]),
    ("tv_simply", ["--extractor-args", "youtube:player_client=tv_simply"]),
    ("web_embedded", ["--extractor-args", "youtube:player_client=web_embedded"]),
    ("android+ios", ["--extractor-args", "youtube:player_client=android,ios"]),
]


# **编码是偏好，不是硬条件。** 抽成常量是为了能测：判据原来靠在源码里
# 「从 `selector = ` 切到 `cookies: list[str]`」取一段字符串，而这两个记号
# 在文件里都不是唯一的——后来 `fetch_captions` 里也有一句 `cookies: list[str]`，
# 而且排在前面，那一刀切出来是**空串**，于是「不含 avc1」自动成立、
# 「含 h264」自动失败。**判据不该依赖它在文件里的位置。**
FMT_SELECTOR = "bv*[height<=1080]+ba/b[height<=1080]/bv*+ba/b"
FMT_SORT = "res:1080,fps,vcodec:h264,acodec:m4a"
# **X 的帖子地址单走一个选择器。** 上面那个按 `height<=1080` 卡，而竖版 1080×1920
# 的高是 1920——卡掉之后只剩 480×852（run 36133328467，2026-09-25 实测），于是
# tennis-media-sources 教人「spec 里别写帖子地址、写解出来的 CDN 直链」；而 CDN 直链
# **会失效**（jl-lc-eurosport / jl-tabilo-bag，run 36231247557 / 36231253272，
# `curl: (22) 403`，2026-09-28 沙箱复测仍 403）。
# X 给的 `http-*` 是音画合一的 mp4，`-S res:1080` 的 res 按**短边**算：竖版
# 1080×1920 短边正好 1080。2026-09-28 沙箱实测（yt-dlp 2026.08.19）：
#   janniksin/status/2103431955874226576  老选择器 hls-315 480×852 → 这个 http-10368 1080×1920
#   WTA/status/2101474528798867839        老选择器 hls-2334 1280×720 → http-2176 1280×720（不降）
#   pavyg/status/2100236978620928375      老选择器 hls-778 720×960  → http-2176 720×960（不降）
X_FMT_SELECTOR = "b[protocol^=http]/bv*+ba/b"

# **每一次 yt-dlp 调用都要带上这几个**，所以抽出来共用。
# `--js-runtimes node` 是解 n challenge 的那一环：没有它，YouTube 的格式表
# 只剩故事板，报出来是「Only images are available」+「Requested format is
# not available」——看起来像「这条片子取不到」，其实是**这一次调用少带了一个
# 参数**。我给 `fetch_captions` 新写 yt-dlp 调用时正是这么漏的：同一个 job 里
# `download()` 明明下得动整条 294 秒的片子，字幕那条八个 client 全红。
# 这就是「加新能力就要同时改三处」的又一个变种——新调用没继承旧调用的前提。
#
# `--socket-timeout 30`：2026-10-12 `wangxiyu-wangxinyu-wuhan-2026-r1` 那趟 probe，yt-dlp
# 在 runner 上一个连接挂了 23 分钟不报错（yt-dlp 默认不设 socket 超时）。连接僵住 30 秒
# 就断，交给下面那张 client 梯子换下一档，而不是整趟 run 干等。
YTDLP_BASE = ["--js-runtimes", "node", "--socket-timeout", "30"]

#: 梯子里**每一档**的硬上限（秒）。socket 超时管得住「连接僵住」，管不住「一直在涓流」；
#: 一条 7 分钟 1080p 集锦正常 1~2 分钟下完，8 分钟还没下完就当这一档不通，换下一档。
YTDLP_ATTEMPT_TIMEOUT = 480


def _ladder() -> list[tuple[str, list[str]]]:
    if os.environ.get("YT_POT_PROVIDER", "").strip():
        return _POT_FIRST + _PLAIN
    return _PLAIN + _POT_FIRST


# 下过的源片存哪儿。**空着就是旧行为**（每次都重下），工作流把它指到一个
# `actions/cache` 的目录上。
_SOURCE_CACHE_ENV = "TENNISLIVE_SOURCE_CACHE"


def _cached_source(url: str, suffix: str) -> Path | None:
    """这条 URL 在缓存里的位置。没配缓存目录就返回 None（走旧行为）。

    **同一条源片会被下两到三次**：probe 一次、cover 一次、render 一次——中间
    「丢掉不进仓库的中间物」那一步把它删了，而它本来就不进仓库。实测一个
    70 MB 的源片要下 **100.86 秒**（YouTube 限速，不是带宽问题），而 render
    整步才 198 秒——**一半的时间花在重下同一个文件上**。

    键取 URL 的哈希：YouTube 的同一条 URL 内容不会变，所以缓存永远是对的；
    换了 URL 自然是另一个键。缓存目录在 `~` 底下，清理那一步只碰 `outdir`，
    碰不到它。
    """
    root = os.environ.get(_SOURCE_CACHE_ENV, "").strip()
    if not root:
        return None
    # ⚠️ **`~` 要自己展开。** 工作流里写的是 `~/.cache/tennislive-sources`，
    # 而 Python **不展开波浪号**——`Path("~/…")` 是一个**名叫 `~` 的相对目录**，
    # 落在仓库工作区里。`actions/cache` 找的是真的 `$HOME/.cache/…`，于是
    # 每趟都报 `Path Validation Error: ... do(es) not exist`，**一个字节都没存过**，
    # 而两趟 run 全是绿的（run 156/158）。
    # 单元测试当时也是绿的——它喂的是绝对路径 `tmp_path`，正好绕过这一半。
    return (Path(root).expanduser()
            / f"{hashlib.sha1(url.encode()).hexdigest()[:16]}{suffix}")


def _keep_source(url: str, src: Path) -> None:
    """把刚下好的源片留一份进缓存，下一趟就不用再等一百秒。

    **存不进去不算失败**（磁盘满、目录没建起来）——它只是个加速，
    不该让一趟已经下载成功的 run 因为缓存写失败而红。但**要出声**，
    否则「缓存没生效」和「缓存生效了」在日志上一样。
    """
    cached = _cached_source(url, src.suffix or ".mp4")
    if cached is None or cached.is_file():
        return
    try:
        cached.parent.mkdir(parents=True, exist_ok=True)
        shutil.copy2(src, cached)
        print(f"[缓存] 存了一份，下一趟不用重下（{cached.name}）")
    except OSError as exc:
        print(f"[缓存] 存不进去，下一趟还要重下：{exc}")


def _resolve_media_url(url: str) -> str:
    """页面地址 → 真下得动的地址。正文在 `official.media_url`，两条线共用一份。

    这儿只把异常翻译成本文件的 `ReelError`，好让它和别的出片错误走同一条
    报错路径（`render()` 那一层是按 `ReelError` 收的）。
    """
    from tennislive.video.official import media_url  # noqa: PLC0415
    from tennislive.video.pipeline import VideoPipelineError  # noqa: PLC0415

    try:
        return media_url(url)
    except VideoPipelineError as exc:
        raise ReelError(str(exc)) from exc


def download(url: str, dest: Path, *, archival: bool = False,
             fallback: str | None = None) -> Path:
    """下一条源片；主地址下不下来、而 spec 在 `source_fallbacks` 里给了备用地址时，改下备用那条。

    备用地址是给 **X 的 CDN 直链**留的：主地址写 `x.com/<账号>/status/<id>`（下载那一刻
    由 yt-dlp 现解，链接不会过期），当时解出来的 `video.twimg.com/...mp4` 只放进
    `source_fallbacks` 兜底——帖子被删、X 那头临时解不出时还有一条路。
    两条都不通才红，报错里两边的原因都在。
    """
    try:
        return _download_one(url, dest, archival=archival)
    except ReelError as exc:
        if not fallback:
            raise
        first = str(exc).strip().splitlines()[0][:200] if str(exc).strip() else "（无报错正文）"
        print(f"[备用源] 主地址下不下来（{first}），改下 source_fallbacks 里那条：{fallback[:100]}")
        try:
            return _download_one(fallback, dest, archival=archival)
        except ReelError as exc2:
            raise ReelError(
                f"主地址和备用地址都下不下来。\n  主（{url[:90]}）：{exc}\n"
                f"  备用（{fallback[:90]}）：{exc2}") from exc2


def _download_x_status(url: str, fetch: str, dest: Path, binary: str) -> Path:
    """X 帖子地址 → yt-dlp 现解 CDN 直链、按短边取最高那档（`X_FMT_SELECTOR`）。

    不走 YouTube 那张 player client 梯子（那八档是 YouTube 的 extractor 参数），
    只重试一次——X 的 guest token 偶尔抖一下。"""
    notes: list[str] = []
    for attempt in (1, 2):
        proc = subprocess.run(
            [binary, *YTDLP_BASE, "--no-warnings", "-f", X_FMT_SELECTOR,
             "-S", FMT_SORT, "--merge-output-format", "mp4",
             "-o", str(dest), fetch],
            capture_output=True, text=True)
        if proc.returncode == 0 and dest.is_file() and dest.stat().st_size > 0:
            width, height = probe_size(dest)
            print(f"[ok] X 帖子现解 下到了 {width}×{height}，"
                  f"{dest.stat().st_size / 1e6:.1f} MB")
            _keep_source(url, dest)
            return dest
        dest.unlink(missing_ok=True)
        why = " | ".join(line.strip() for line in (proc.stderr or "").splitlines()
                         if line.startswith("ERROR"))[:300] \
            or (proc.stderr or "")[-300:]
        notes.append(f"第 {attempt} 次：{why}")
        print(f"[fail] X 帖子现解 第 {attempt} 次：{why}")
        if attempt == 1:
            time.sleep(3)
    raise ReelError(
        f"X 帖子地址解不出视频（{url}）：\n  " + "\n  ".join(notes)
        + "\n\n帖子被删／设了可见范围时解不出来；spec 里有当时解出来的 CDN 直链就写进 "
          "`source_fallbacks`（键和 `sources` 一样），下载会自动改下那条。")


def _download_one(url: str, dest: Path, *, archival: bool = False) -> Path:
    """取**最高清晰度**：先试 1080p 的 avc1（码率最高的那档），退到 bestvideo。

    `YT_COOKIES` 指向一个 cookies.txt 就带上——机房 IP 被挡的时候，
    一份登录过的 cookie 是唯一稳定的解。

    `archival=True` ＝ spec 里认领过这条源本来就低清（`archival: {源键: 理由}`）。
    它只影响两件事：缓存命中时按哪条地板复查高度、低清兜底那份**存不存缓存**。
    """
    dest.parent.mkdir(parents=True, exist_ok=True)
    if dest.is_file() and dest.stat().st_size > 0:
        print(f"[skip] 已有 {dest}")
        return dest

    cached = _cached_source(url, dest.suffix or ".mp4")
    if cached is not None and cached.is_file() and cached.stat().st_size > 0:
        # ⚠️ **命中不等于能用——缓存里可能躺着一份低清的。** 缓存键只有 URL，
        # 而同一条 URL 在不同一趟里能下到不同的高度（PO token / n challenge
        # 没打通时 yt-dlp 会退到低画质那档）。一旦一趟瞬时的降档把 480p 写进
        # 缓存，**之后每一趟都命中这份低清**，红在 resolve_crop 的
        # 「高 ≥ 700」上，报错还指向「换 client 重下」——而重下根本走不到，
        # 缓存把坏结果固化了（和「播放页存进缓存」是同一个形状）。
        # 所以命中之后先 ffprobe 复查高度，不够就当未命中、把旧缓存删掉。
        floor = MIN_ARCHIVAL_H if archival else MIN_SOURCE_H
        try:
            cw, ch = probe_size(cached)
        except (ReelError, ValueError):
            cw = ch = 0
        if ch >= floor:
            shutil.copy2(cached, dest)
            print(f"[缓存] 命中，没有重下"
                  f"（{dest.stat().st_size / 1e6:.1f} MB，{cw}×{ch}）")
            return dest
        cached.unlink(missing_ok=True)
        if ch:
            print(f"[缓存] 缓存里是 {ch}p（{cw}×{ch}，低于地板 {floor}），弃用重下")
        else:
            print("[缓存] 缓存里那份 ffprobe 读不出视频流，弃用重下")

    # **页面地址不一定就是下载地址。** Tennis TV 的 `library/short-highlights`
    # 那批标着 `data-entitlement="free"` 的单场短集锦（2 分半、1080p）要先过一次
    # 公开 entitlement 接口才拿得到 HLS；直接把页面地址喂给 yt-dlp 会报
    # `This video is only available for registered users`——**一句指向「cookie
    # 过期了」的错，而真相是这条路根本没接上**。采访线 2026-08-05 就接了，
    # 出片线一直没有，而报错正文里早写着「Tennis TV 库里标着 `free` 的条目」
    # 这条出路（`_reject_signed_source_urls`）——**出路写出来了，代码自己不走**，
    # 和本文件 1192 行记的那次是同一个形状。
    #
    # ⚠️ **`fetch` 和 `url` 必须分开，别就地把 `url` 覆盖掉。** 缓存
    # （`_cached_source` / `_keep_source`）按 URL 的哈希认领，而解出来的
    # manifest 带一个**只活 60 秒**的令牌：拿它当键的话每趟都是新键，
    # 缓存**永远不命中**（那一百秒的下载白付，见 CLAUDE.md「同一条源片会被下
    # 两到三次」），还会把缓存目录撑满。页面地址是稳定的，它才是键。
    fetch = _resolve_media_url(url)

    # **X 的帖子地址：下载那一刻由 yt-dlp 现解**，不先 curl 一个 HTML 壳（原来就是
    # 这么绕的：curl 下到 0.2 MB 网页 → 退回 yt-dlp → 被 `height<=1080` 卡成 480×852）。
    if is_x_status_url(fetch):
        binary = shutil.which("yt-dlp") or shutil.which("yt_dlp")
        if not binary:
            raise ReelError(f"X 帖子地址要 yt-dlp 现解，而这台机器找不到 yt-dlp（{url}）")
        return _download_x_status(url, fetch, dest, binary)

    # 不是 YouTube 就是一个普通直链（网盘、赛事站…），curl 一下就完了。
    # 这条路是被逼出来的：YouTube 对这台机器和 runner 都封着，人只能自己下好
    # 传到网盘，再把直链给我们。
    # ⚠️ `.m3u8` **不是一个文件，是一张播放列表**——curl 下回来的是几 KB 文本，
    # 必然过不了下面那道 ffprobe，白挨一次请求还打印一句指错方向的
    # 「直链下到 0.0 MB」。这不是在维护「哪些站要交给 yt-dlp」的域名名单
    # （那种名单会过期），判的是**这个东西本身是不是播放列表**。
    direct_failed = ""
    if ("youtube.com" not in fetch and "youtu.be" not in fetch
            and ".m3u8" not in fetch):
        proc = subprocess.run(
            ["curl", "-sSL", "--fail", "-o", str(dest), fetch],
            capture_output=True, text=True)
        if proc.returncode != 0 or not dest.is_file() or dest.stat().st_size == 0:
            dest.unlink(missing_ok=True)
            hint = ""
            if is_x_cdn_url(fetch):
                # jl-lc-eurosport / jl-tabilo-bag（run 36231247557 / 36231253272）：
                # 两条 X CDN 直链 403，报出来只有一句 curl——看不出下一步该做什么。
                hint = ("\n这是 X 的 CDN 直链（video.twimg.com），**它会失效**。"
                        "改写帖子地址 x.com/<账号>/status/<id>，下载那一刻由 yt-dlp 现解"
                        "（竖版也拿得到原画）；直链只放进 spec 的 `source_fallbacks` 兜底。")
            raise ReelError(
                f"直链下载失败（{url[:90]}）：{(proc.stderr or '')[-300:]}{hint}")
        # **「下到了」不等于「下到的是视频」**，而这条路原来只看**前 64 字节**
        # 里有没有 `<!doctype html` / `<html`。Brightcove 的播放页
        # （`players.brightcove.net/<账号>/<player>/index.html?videoId=…`）
        # 正是这么溜过去的：0.3 MB 的网页被当成源片收下，`_keep_source` 还把它
        # **存进了缓存**，ffprobe 到下一步才报 `Invalid data found`
        # （run 30838371382）。缓存把这个坏结果固化了——同一条 URL 再跑一趟会
        # 直接命中它，于是「换个参数重试」永远重现同一个错。
        #
        # 判据换成「ffprobe 读不读得出一路视频流」。**yt-dlp 那条路早就在用
        # `probe_size` 把关了**（它甚至还量高度防 360p），只有直链这条没有。
        size_mb = dest.stat().st_size / 1e6
        try:
            width, height = probe_size(dest)
        except (ReelError, ValueError):
            head = dest.read_bytes()[:400].lower()
            looks_html = b"<html" in head or b"<!doctype" in head
            dest.unlink(missing_ok=True)
            # ⚠️ **这里原来直接抛错，而错误正文写着「这类要交给 yt-dlp」**——
            # 也就是说出路已经写出来了，只是**让人去走，代码自己不走**。
            # 张帅那条就撞在这儿：`players.brightcove.net/…/index.html?videoId=…`
            # 不含 youtube，于是走 curl 拿回 0.3 MB 网页，render 第 12 秒就红
            # （run 30875896980）——而同一条 URL 交给 yt-dlp 一次就下来了。
            #
            # **按结果分路，不按域名分路。** 维护一张「哪些站是播放页」的名单
            # 会过期，而过期的名单和一条常年红的检查是同一个毛病；
            # 「curl 下到的东西 ffprobe 读不出视频流」这个判据永远新鲜。
            direct_failed = (
                f"直链下到 {size_mb:.1f} MB，但 ffprobe 读不出视频流"
                f"{'（内容是 HTML）' if looks_html else ''}")
            print(f"[直链] {direct_failed}，改交给 yt-dlp 再试一次")
        else:
            print(f"[ok] 直链下到 {size_mb:.1f} MB，{width}×{height}")
            _keep_source(url, dest)
            return dest

    binary = shutil.which("yt-dlp") or shutil.which("yt_dlp")
    if not binary:
        raise ReelError(
            f"{direct_failed}，而且找不到 yt-dlp" if direct_failed
            else "找不到 yt-dlp")
    # **编码是偏好，不是硬条件。** 原来第一档写死 `vcodec^=avc1` + `ext=m4a`：
    # YouTube 的高清一律是分离流，而 1080p 那几档常常是 VP9/AV1(webm)。某个
    # player client 列出来的格式表不全时（PO token / n challenge 那一环没打通
    # 就会这样），前两档全匹配不上，一路掉到 `best`——**YouTube 唯一预合成好的
    # 格式是 itag 18，正好 640×360**。于是「下载成功」和「只拿到 360p」成了同一
    # 件事，中间没有一步会报错，直到裁切那步才炸（run 30412173035）。
    #
    # 现在 `-f` 只管分辨率上限，编码偏好交给 `-S`：h264 排在前面（下游 ffmpeg
    # 处理最省事），但拿不到就用 VP9/AV1，而不是掉回 360p。
    selector, sort = FMT_SELECTOR, ["-S", FMT_SORT]
    cookies: list[str] = []
    jar = os.environ.get("YT_COOKIES", "").strip()
    if jar and Path(jar).is_file():
        cookies = ["--cookies", jar]
        print(f"[cookies] 用 {jar}")

    failures: list[str] = []
    # **下到了但不够高**的那些，留着别删。原来这里是直接 `unlink` 接着试下一档，
    # 八档试完抛错——对「yt-dlp 退到低画质」是对的（换个 client 就有高清），
    # 对「这条素材本来就只有这么高」是错的：2012 年赛事官方频道那批片子
    # 八种 client 全试过，能下的都是 854×480（run 31690907495 等六趟），
    # 于是一整段只此一份的历史被一句「太小了」挡在门外。
    #
    # **判断「够不够」的地方只该有一个**，而且要在**知道这是不是存档素材**的
    # 那一层——也就是 `resolve_crop`，它读得到 spec 的 `archival` 认领。
    # 这里只负责「把能拿到的最好那份拿回来」，并且**大声说清楚拿到的是什么**。
    best: tuple[int, int, Path] | None = None
    for label, extra in _ladder():
        try:
            proc = subprocess.run(
                [binary, *YTDLP_BASE, "--no-warnings", "-f", selector,
                 *sort, *cookies, *extra, "--merge-output-format", "mp4",
                 "-o", str(dest), fetch],
                capture_output=True, text=True, timeout=YTDLP_ATTEMPT_TIMEOUT,
            )
        except subprocess.TimeoutExpired:
            why = f"{YTDLP_ATTEMPT_TIMEOUT} 秒没下完，当这一档不通"
            print(f"[fail] {label}: {why}")
            failures.append(f"{label}: {why}")
            dest.unlink(missing_ok=True)
            for part in dest.parent.glob(dest.name + "*.part"):
                part.unlink(missing_ok=True)
            continue
        if proc.returncode == 0 and dest.is_file() and dest.stat().st_size > 0:
            # **下到了不等于下对了。** 某些 player client 只放得出 360p，
            # yt-dlp 照样 returncode 0、照样有文件——直到裁切那一步才炸
            # （run 30412173035：640×360 的源撞上 crop=810:1080）。
            # 所以在这儿量一次高度，不够就换下一档 client 接着试。
            width, height = probe_size(dest)
            if height < MIN_SOURCE_H:
                print(f"[低画质] {label} 只有 {width}×{height}，换下一档再试")
                failures.append(f"{label}: 只拿到 {width}×{height}")
                if best is None or height > best[1]:
                    # ⚠️ 落脚点是**同一个路径**，所以「删掉上一份最好的」就是
                    # 「删掉刚存进去的这一份」。判据当场抓到了这个。
                    keep = dest.with_name(dest.stem + "_lowres" + dest.suffix)
                    keep.unlink(missing_ok=True)
                    dest.rename(keep)
                    best = (width, height, keep)
                dest.unlink(missing_ok=True)
                continue
            print(f"[ok] {label} 下到了 {width}×{height}，"
                  f"{dest.stat().st_size / 1e6:.1f} MB")
            _keep_source(url, dest)
            return dest
        reason = " | ".join(
            line.strip() for line in (proc.stderr or "").splitlines()
            if line.startswith("ERROR") or "403" in line
        )[:300] or (proc.stderr or "")[-300:]
        print(f"[fail] {label}: {reason}")
        failures.append(f"{label}: {reason}")
        dest.unlink(missing_ok=True)

    if best is not None:
        width, height, keep = best
        keep.rename(dest)
        print(f"[低画质] 八档试完，最高只有 {width}×{height}（低于 {MIN_SOURCE_H}）。"
              "先收下——**这一步不判它够不够**：\n"
              "        「换个 client 就有高清」和「这条素材本来就这么高」"
              "在这儿长得一模一样，\n"
              "        分得清的是 spec（`archival` 认领）。渲的时候 resolve_crop "
              "会拿着认领去判，没认领照旧红。")
        # ⚠️ **低清兜底默认不写缓存。** 一次瞬时的降档（PO token 那一环偶发
        # 没打通）一旦存进去，之后每一趟都按 URL 命中这份低清——
        # 一次事故变成永久故障，而日志上只是一句正常的「命中」。
        # 认领过 `archival` 的才存：那是素材本来的样子，缓存它是对的。
        if archival:
            _keep_source(url, dest)
        else:
            print("[缓存] 低画质那份不进缓存（没认领 archival）——"
                  "免得一次降档把之后每一趟都钉死在低清上")
        return dest

    raise ReelError(
        (f"{direct_failed}；退回 yt-dlp 之后，" if direct_failed else "")
        + f"{len(failures)} 种 player client 都下不下来（{url}）。逐条原因：\n  "
        + "\n  ".join(failures)
        + "\n\n如果全是 “Sign in to confirm you’re not a bot”，那是**这台机器的 IP "
        "被 YouTube 挡了**，不是视频的问题：把一份登录过的 cookies.txt 存成仓库 "
        "Secret（YT_COOKIES_TXT），工作流会写到文件并通过 YT_COOKIES 传进来。"
    )


# `scene_cuts` 用的门槛。**不许动这个数**：存量 spec 的 `crosses_cut` 是照着
# 它挂的账，改了等于把一批已经想清楚的声明变成噪音。
CUT_THRESHOLD = 0.35
# 「疑似切点」用的门槛。0.35 认不出「宽景回合 → 同一场地的中景」这一类，
# gea-shapovalov 那次更直白：474.5 秒他还穿着白 polo 在场上，476.5 秒已经换上
# 蓝外套在捧杯——**中间必然有一刀**，而 `scene_cuts` 只报了 473.07 和 482.67。
# 同一块场地、同一个机位、同样的灯光，帧间差就是过不了 0.35。
#
# 所以另出一份低门槛的候选，**不并进 `scene_cuts`**（那是判据，这是线索）：
# 挑段的时候扫一眼，落在窗口里的那几个自己去缩略图墙上看一眼是不是真换了。
LOOSE_CUT_THRESHOLD = 0.12


def scene_changes(path: Path, threshold: float = CUT_THRESHOLD, *,
                  start: float = 0.0, stop: float | None = None) -> list[float]:
    """切点。`start`/`stop` 给了就**只在那一段里找**，返回值仍是源片的绝对秒数。

    为什么要能只看一段：WTA 的单场集锦不是每场都发，**Day N 合集才是全覆盖的**
    （王欣瑜对卡萨金娜那场就只在 61 分钟的 Day 2 合集里，章节
    `2371–2553  X. Wang Vs. D. Kasatkina`）。整片扫一遍要几分钟，
    而且缩略图墙会出七十多张、全是别人的比赛。

    ⚠️ **`-ss` 放在 `-i` 前面是输入寻址，`pts_time` 会从 0 重新起算**，
    所以要把 `start` 加回去——不加的话切点全部偏移，而它**不会报错**，
    只会让每一段都切在错的地方。
    """
    seek = []
    if start:
        seek += ["-ss", f"{start:.2f}"]
    if stop is not None:
        seek += ["-t", f"{max(0.0, stop - start):.2f}"]
    proc = subprocess.run(
        ["ffmpeg", "-hide_banner", *seek, "-i", str(path),
         "-filter:v", f"select='gt(scene,{threshold})',showinfo",
         "-f", "null", "-"],
        capture_output=True, text=True,
    )
    return [round(float(m) + start, 2)
            for m in re.findall(r"pts_time:([0-9.]+)", proc.stderr or "")]


#: 缩略图墙的版式。**「第几秒落在第几格」是从这几个数反推的**
#: （`tools/preview_segments_local.py` 靠它把某一段的窗口切出来给人看），
#: 所以它们只能有**一处出处**——写两处必分叉，而分叉的样子是
#: 「预览里画的不是你选的那一段」：不报错、看着完全正常。
SHEET_ROWS = 5
SHEET_PAD = 6                 # tile 滤镜的 padding（帧与帧之间，四周没有）
SHEET_COLUMNS = 6
SHEET_BG = "0x11221b"
#: 第一格不取第 0 秒——开头常是黑场或台标。反推时要把这半秒加回去。
SHEET_LEAD = 0.5

#: 抓帧点不能贴着源片的最后一帧。`-ss` 落在离 duration 很近的地方时，
#: ffmpeg 的 mjpeg 编码器有时直接报错退出（不是本文件别处那种「悄悄输出
#: 短一截」的沉默失败，是非零退出码）。2026-08-21 首次撞上：一条 34.5 秒的
#: YouTube Shorts 素材，`_frange` 从 0.5 起按 1 秒累加，浮点误差把最后一格
#: 累到贴住 duration 本身，ffmpeg 报
#: `[enc:mjpeg] Could not open encoder before EOF`，整趟 probe 失败。
#: 短素材本来就不常见（这条线大多数源片是几分钟的官方集锦），所以这个坑
#: 一直没被踩到，直到第一条用 Shorts 当源片的片子。
FRAME_END_MARGIN = 0.15


def sheet_stamps(duration: float, *, every: float = 2.0,
                 start: float = 0.0, stop: float | None = None) -> list[float]:
    """缩略图墙上每一格烧的那个秒数，按顺序。

    **抽出来是为了让反推和生成走同一条路。** 反推（「12.5 秒在第几张第几格」）
    如果自己另算一遍 `start + 0.5 + n * every`，那就是同一个公式的第二份拷贝，
    而它对不上的时候不吭声。
    """
    lo = start + SHEET_LEAD
    safe_end = duration - FRAME_END_MARGIN
    hi = safe_end if stop is None else min(stop, safe_end)
    return [round(t, 2) for t in _frange(lo, hi, every)]


def contact_sheet(path: Path, outdir: Path, *, every: float = 2.0,
                  columns: int = SHEET_COLUMNS, tile_w: int = 360,
                  crop: str = "", prefix: str = "contact", start: float = 0.0,
                  stop: float | None = None) -> list[Path]:
    """每 `every` 秒抓一帧，烧上时间码，拼成几张缩略图墙。

    时间码必须烧进画面里——不然看图挑完段，还得数第几格再乘回去，数错一次
    整段就切偏了。

    `crop`（ffmpeg 的 `w:h:x:y`）先裁再缩。**整幅缩到 360 宽时记分条只有几个
    像素高，比分根本读不出来**——而定段落必须知道每一段是第几局第几分，
    否则「转折点在不在片子里」就只能靠猜。裁出记分条那一块单独拼一版，
    同样的机制，放大到能读。
    """
    outdir.mkdir(parents=True, exist_ok=True)
    frames = outdir / "frames"
    frames.mkdir(exist_ok=True)
    for old in frames.glob("*.jpg"):
        old.unlink()
    # ⚠️ **上一趟写下的墙也要清掉，不能只清 frames/。**
    #
    # 这一步是**按序号覆盖**（`{prefix}_00.jpg`、`_01.jpg`…），所以上一趟出得多、
    # 这一趟出得少时，多出来那几张会原样留在目录里——于是同一个目录里混着两趟的
    # 产物，**而它们看起来一模一样**（都是网球缩略图、都烧着时间码）。
    #
    # 已经这么坏掉两个目录：`deminaur-hewitt` 和 `hewitt-interview` 的
    # `contact_00` 是两行、`01~08` 是五行，两趟不同 `--every` 的产物摞在一起。
    # 后果不只是机器读错——**人翻缩略图墙挑段时，翻到的也是上一趟的画面**。
    #
    # 只清自己这个 prefix：`contact` 和 `score` 是两次独立调用，互相清掉就是
    # 把对方刚写好的删了。
    for old in outdir.glob(f"{prefix}_*.jpg"):
        old.unlink()
    duration = probe_duration(path)
    # 只看一段时，缩略图仍然烧**源片的绝对秒数**——挑段的人照着它写 spec，
    # 换算一次就是一次切偏的机会。
    stamps = sheet_stamps(duration, every=every, start=start, stop=stop)
    # ⚠️ 帧的顺序从这个列表来，**不从 `sorted(glob)` 来**。
    # 原来写的是 `f{index:03d}.jpg` + `sorted(frames.glob("*.jpg"))`——
    # 超过 1000 帧之后文件名变成四位，而按字典序 `f1000.jpg` 排在 `f100.jpg`
    # 后面、`f101.jpg` 前面，于是整墙的顺序被打散。**它一个字都不报**：
    # 墙照样出得来、每一格照样烧着自己的时间码，只是第 N 张墙上装的不是
    # 第 N 段时间——而 `sheet_stamps()` 反推「这一秒在第几张第几格」时假定
    # 的是顺序排列，于是预览和挑段全部指到别的画面上。
    # 2.4 小时的源片（2893 格）就会踩到；短片子永远踩不到，所以它躺了很久。
    picked: list[Path] = []
    for index, t in enumerate(stamps):
        frame = frames / f"f{index:05d}.jpg"
        run("ffmpeg", "-y", "-hide_banner", "-loglevel", "error",
            "-ss", f"{t:.2f}", "-i", str(path), "-frames:v", "1",
            "-vf", ((f"crop={crop}," if crop else "")
                    + f"scale={tile_w}:-2,format=yuvj420p,"
                    f"drawtext=text='{t:.1f}s':x=8:y=8:fontsize=26:"
                    f"fontcolor=white:box=1:boxcolor=black@0.65:boxborderw=6"),
            "-q:v", "3", str(frame))
        picked.append(frame)
    sheets: list[Path] = []
    per_sheet = columns * SHEET_ROWS
    for n in range(0, len(picked), per_sheet):
        chunk = picked[n:n + per_sheet]
        listing = outdir / f"_sheet{n // per_sheet}.txt"
        listing.write_text("".join(f"file '{p.resolve()}'\n" for p in chunk),
                           encoding="utf-8")
        sheet = outdir / f"{prefix}_{n // per_sheet:02d}.jpg"
        rows = math.ceil(len(chunk) / columns)
        run("ffmpeg", "-y", "-hide_banner", "-loglevel", "error",
            "-f", "concat", "-safe", "0", "-i", str(listing),
            "-filter_complex",
            f"tile={columns}x{rows}:padding={SHEET_PAD}:color={SHEET_BG}",
            "-frames:v", "1", "-q:v", "3", str(sheet))
        listing.unlink()
        sheets.append(sheet)
    return sheets


def _frange(start: float, stop: float, step: float):
    value = start
    while value < stop:
        yield value
        value += step


# --------------------------------------------------------------------------
# render
# --------------------------------------------------------------------------

@dataclass
class Segment:
    start: float
    end: float
    cx: float | None          # None = 固定源片几何中心；新渲染不跟随运动质心
    narration: str
    fit: str = "crop"
    track: bool = False
    # 这一段取自哪条源片（`spec["sources"]` 的键）。空＝主源。
    # 一条片子跨两场比赛时用得上：休伊特那条要「首胜吉隆」和「负于德米纳尔」
    # 两条官方集锦，故事才完整。
    source: str = ""
    # **这一段让当事人自己说**：现场采访的原声不配旁白，只上中文字幕。
    #
    # 为什么要单开一个字段而不是塞进 narration：narration 会合成一条中文语音
    # 压在原声上（而且 sidechaincompress 会把原声压下去），等于把他的话盖掉。
    # 而字幕那条线**只认 narration**——没有 narration 就没有字幕，于是
    # 「静音刷是默认状态」那条规矩下，这一段对多数人是彻底空白：
    # 听不懂英文的看不懂，静音的什么也没有。两头都丢。
    #
    # 所以 quote 是「不出声、只出字」的那一档：原声开到 BED_LOUD 不闪避
    # （这一段本来就没人配音），字幕按字数等比分配到整段时长上——拿不到
    # 词边界时本来就是这么退的，不完美，但绝不能因此整段没字幕。
    quote: str = ""
    # **`quote` 写成列表时，每一条就是一条字幕**，断句权交回写 spec 的人；
    # 元素里的换行渲成两行（上英下中）。
    #
    # 为什么要这一档：原声段拿不到词边界，退路是「按字数等比铺满整段」，
    # 断句靠标点自动切。中英双语过不了这一关——自动切会把英文句子劈开，
    # 也不知道哪一行该和哪一行配成一对。
    # 账号所有者 2026-08-03：「前面夺冠庆祝的部分全用英文原声配中英文字幕」。
    quote_cues: tuple[str, ...] = ()
    # **这一段的语速 / 音高**，空＝跟全片的默认值走。
    #
    # 为什么只有这两个旋钮：2026-08-04 在 runner 上实测过一遍这条免费端点
    # （`tools/probe_tts_ssml.py`，run 30884267406）——`<break/>` 和
    # `<mstts:express-as style=...>`（sad / sports-commentary-excited /
    # narration-relaxed / cheerful 四个都试了）**服务端一律拒绝**，
    # 情绪风格那条路要付费的 Azure Speech 才有。**认的只剩 prosody**：
    # 同一句话 −20%/−8Hz 是 8.59 秒、+6% 是 6.50 秒、+25%/+12Hz 是 5.52 秒。
    #
    # 所以「多渲染情绪」在这条线上唯一能拧的就是它，而原来**全片只有一个值**。
    voice_rate: str = ""
    voice_pitch: str = ""
    # 下面三样**只有 Azure 那条路认**（`AZURE_SPEECH_KEY` 配了才走）。
    # 2026-08-04 在 runner 上实测：Edge 免费端点对 `mstts:express-as` 和
    # `<break/>` 一律拒绝，Azure F0 十个风格全过、break 也生效
    # （run 30884267406 / 30892017944）。
    # ⚠️ **写了这几样却没配 key 要报错，不许悄悄退回** ——那等于发一条和
    # spec 说的不一样的片子，而且不吭声。
    voice_style: str = ""
    voice_styledegree: str = ""
    voice_lead_pause: float = 0.0
    # **角标**：一张 PNG 压在这一段的角上，画面不中断。
    #
    # 比整屏切一张静图好在**两件事同时在画面上**。休伊特那条讲的是儿子做了
    # 父亲的动作，而父亲那一下只有图没有影像（三条官方存档集锦都没拍到）。
    # 切成整屏静图要停三秒、把片子剪断；压在角上，儿子做那一下的同一帧里就
    # 有父亲做同一个动作——那句话本身就是这个画面，不用讲。
    # 账号所有者 2026-07-31：「把这个照片贴在他儿子做动作视频页面的角落里，
    # 这样就不用切画面了」。
    # 格式：`inset: {"image": 路径, "corner": "tl|tr|bl|br", "width": 0.34}`
    inset: dict | None = None
    # **慢放**：0.5 就是半速。`start`/`end` 仍然是**源片窗口**（挑段、切点、
    # 死球那套判据一个字不变），这一段在成片里占 `(end-start)/speed` 秒——
    # 旁白预算、字幕偏移、溶解长度账全按成片时长走（`length` 属性自动换算）。
    # 现场声跟着 atempo 放慢（保音高），赛点慢放里球声和欢呼是拖长的，不是变调。
    # ⚠️ 慢放段里 `quote` 的 `at` 是**成片段内秒数**：从 captions.txt 的源片
    # 时间戳换算时要除以 speed。只认 0.4 ≤ speed < 1，快放的账没算（见
    # `_seg_speed`）。来路：账号所有者点名「画面剪辑和速度快慢放等等」，
    # 头部账号的赛点/冲击瞬间几乎都上慢放。
    speed: float = 1.0
    # **这一段把源片的声音压到地板**（`"mute": true`）。给**配乐宣传片**这类
    # 源准备：它的音轨是制作方铺的音乐，不是现场声——切成 2~3 秒的段再拼，
    # 音乐会在每个接缝上跳一下；「不加背景音乐」那条编辑规矩管的也是它。
    # ⚠️ **压到地板，不是换成纯静音**：第一版走 anullsrc，成片里旁白说完到
    # 段尾的空隙成了 -99 dB 的数字死寂，被 check_reel_landed 当场拦下
    # （run 31622119788，SILENCE_FLOOR_DB=-60）——和「两张静音卡 -91 dB」
    # 是同一个病。现在乘 MUTE_FLOOR（-26 dB）：还是源片自己的声音，听感是
    # 「安静的空气」，配乐的切缝在这个电平下不可闻，而死寂检测过得去。
    # ⚠️ 别拿它去压真实比赛的现场声——那是这条线的内容本身。
    mute: bool = False
    # **整屏证据段**（`"image": 路径, "seconds": 秒数`）：整屏切走看一件
    # 证据素材（历史照片/报纸引语/对比卡），看完切回。来路：账号所有者
    # 2026-08-12 对「把图片贴在比赛上」的否——参照的『2发网球』原版就是
    # 整屏切走看证据，贴图（inset）只是当时管线没有这个能力的替代。
    # 深色底+卡片居中，画面由 cut_still_segment 合成；start/end 由
    # seconds 合成（0..seconds），窗口类检查（切点/越界/死球）一律跳过——
    # 它没有源片窗口可查。
    image: str = ""
    # 三档音床：""（中档，原样）/ "low" / "high"，见 `BED_TIERS`。和 mute 互斥。
    # ⚠️ 排在 image 之后：`_one` 到 image 为止都是按位置传的，插在前面会把
    # mute 顶进这个槽（第一版就是这么在 `bed=` 上撞出 multiple values 的）。
    bed: str = ""
    # **这一段自己的增益（dB，可正可负）**：乘在这一段的音轨上（在全局
    # `BED_LOUD`／闪避之前），和 bed 是两个旋钮——bed 是三档情绪（压下去／
    # 顶上来），gain_db 是**电平对齐**：原声段（采访、解说原声）的源片录音
    # 电平和 TTS 旁白差出 3~10 dB 是常态（2026-10-24 戈芬 v4 全片审计 M3：
    # 2012 采访段 RMS −36.7，旁白段 −23~−28，手机外放听不清），三档音床最高
    # 才 +2.6 dB，够不着。写它的人按**成片口径实测**定值：目标是原声段 RMS
    # 和旁白段差 ≤3 dB。缺省 0＝不写就和从前一模一样（存量 spec 零影响）。
    gain_db: float = 0.0
    # **记分条回贴**：解析好的抠图坐标 (x0, y0, x1, y1)，
    # None＝这一段不贴。带式的窗口居中（「不要偏离中心的」），美网那条浮在
    # 左下的板会被窗口左缘裁掉——开了这个的段从同一帧把整条板抠出来、按画面
    # 带的缩放比贴回左下，正好盖住残条，比分逐帧天然同步。spec 里写
    # `"score_inset": true`（段级 `scorebox` 覆盖顶层默认坐标）或 `{"x2": N}`
    # （单独放宽这一段的板右缘）。
    # ⚠️ **顶层 scorebox 按板的最宽状态写**（「尽量把五盘大战的比分能包括
    # 进来」）：美网每完成一盘板右缘 +38px，BO5 一律写 ~736。
    # scorebox 是源片搜索提示，不是固定尺寸的实心贴片；WTA 渲染逐帧测主板
    # 与原生提示条的真实边界，收紧四边，提示条旁的球场必须透明。
    # 两部分取同源同帧、同比缩放，保留相对位置，不为提示条重新缩小主板。
    # ⭐ **右缘是渲染时逐段现量的**（`resolve_board_insets`，账号所有者
    # 2026-08-29：「不能固定宽度去切，要自适应」）——多抠的那截是球场，
    # 会被贴到画面上另一个位置，绿盖绿看不出来但它是错的。
    # ⚠️ 人名裁不掉：贴片左缘只能锚在板自己的左边缘（切在名字中间会露撕边、
    # 而且盖不住残条——接缝必须落在板右侧的球场上），账号所有者说的
    # 「人名可以不用包进来」落在这儿是「名字跟着原版板一起进来，不另花代价」。
    # ⚠️ 板真的会消失的段（回放/采访切走）别开：那时贴回来的是一块球场。
    score_inset: tuple[int, int, int, int] | None = None
    # 这一段的板右缘是**渲染时现量的**（`score_inset: true`），还是 spec 里
    # 用 `{"x2": N}` 手钉的。⭐ 账号所有者 2026-08-29：「不能固定宽度去切，
    # 要自适应」——所以 true 是主路，`x2` 退成「量不准时人来钉」的口子。
    square_pan: tuple[tuple[float, float], ...] = ()
    # `frame: person` 段的人物中心证据（`{"frame", "cx_face"}`），渲染时
    # `require_fixed_center` 凭它放行 cx≠0.5；其余段为 None，照旧钉死画面中心。
    person_frame: dict | None = None
    score_inset_auto: bool = False
    # 这一段里板**真的在画面里**的那几段（段内秒）。`None` ＝ 整段都在，
    # 照旧整段回贴；非空 ＝ 只在这几段回贴（`overlay` 的 `enable`）。
    # ⚠️ 它是**渲染时现量的**，spec 里写不了——板什么时候淡出是转播的行为。
    score_inset_spans: tuple[tuple[float, float], ...] | None = None
    score_inset_mask: str = ""
    # 经源画面复核的允许时段（段内秒），只收窄自动检测，不能强行认领板在场。
    score_inset_windows: tuple[tuple[float, float], ...] = ()
    # **这一段的 image 是一张按画面区尺寸设计的整幅页**（章节卡），铺满不缩。
    # 由 `_materialize_title_cards` 认领，写 spec 的人碰不到它。为什么不按尺寸
    # 猜：`render_title_card` 出的是 2×（device_scale_factor=2，2160×2880），
    # 「等于画面区尺寸」那个判据在生产里一次都没成立过——2026-09-05 那版
    # 成片的彩条照旧落在 y≈87，而按 1× 手搓卡验的判据全绿。按长宽比猜也不行：
    # 一张恰好 3:4 的照片会被误当成设计页顶到边。所以显式认领。
    full_bleed: bool = False
    full_canvas: bool = False
    # 竖屏源（w<h）铺满画布时纵向的落点，0 顶 / 1 底，None＝居中。见 cut 里
    # contain 那一支——竖屏一律铺满，这个数只管裁掉上面多少、下面多少。
    fill_y: float | None = None
    # contain 段横向留源片宽的多少（spec `contain_keep`）；None＝全局 CONTAIN_KEEP。
    contain_keep: float | None = None
    # 段落级放大（spec `crop_zoom`，1.0~2.0）：3:4 窗口按比例缩小再铺满画布，
    # 横向中心不变，纵向落点按 `fill_y`（0 顶、1 底，None＝居中）。
    # 来路：prozorova-concussion-withdrawal-2026 要把 Guardian 成片顶上的
    # 水印条裁出画外——这个键原来在允许字段表里、**渲染一处都没读**，
    # 写了不报错也不生效（run 36214015142 渲出来水印原样还在）。
    crop_zoom: float = 1.0
    # 接进这一段的那个接缝用哪个转场动画（spec `transition`，`tennislive.video.
    # transitions.PRESETS` 的名字）；不写是溶解。只换形状，时长仍是 SEG_FADE。
    transition: str = "dissolve"
    # 源片在段尾之后不够 SEG_FADE 秒溶解底料时，尾料定格最后一帧补足的秒数（成片侧）。
    # render 按源片时长算出来填，写 spec 的人碰不到它；0 = 底料够，原样取源片延续。
    tail_hold: float = 0.0
    # Optional per-segment subtitle anchor; absent keeps the existing layout.
    subtitle_bottom: int | None = None
    # Relative output-segment seconds; only explicitly contained cues move.
    subtitle_bottom_windows: tuple[tuple[float, float, int], ...] = ()
    # Measured original board retained in an uncropped source frame; never an inset.
    source_scorebox: tuple[int, int, int, int] | None = None
    # Full-canvas graphic with an explicit original-source audio window.
    # Unlike image segments this still has a reviewed source/start/end.
    visual_image: str = ""
    # Keep the dissolve's video continuation, but zero-fill only its audio tail.
    # Explicit opt-in: the reviewed source audio ends at the nominal segment end.
    audio_tail: str = ""
    # Explicit top-level source_crop claim, copied at parse time. Native geometry,
    # not an upscale/conform declaration and not a per-segment spec field.
    native_crop: dict | None = None
    # Explicit source-pixel header trim for landscape picture-area footage.
    trim_top: int = 0
    # Stop the visual before a source end card while original speech finishes.
    visual_end: float | None = None
    # Explicit canvas-pixel placement for a recovered, same-frame scoreboard.
    score_inset_y: int | None = None

    @property
    def length(self) -> float:
        return seg_seconds({"start": self.start, "end": self.end,
                            "speed": self.speed})


def _seg_subtitle_bottom(s: dict, i: int) -> int | None:
    if "subtitle_bottom" not in s:
        return None
    value = s["subtitle_bottom"]
    if type(value) is not int or not 96 <= value <= VIDEO_H - 96:
        raise ReelError(f"第 {i + 1} 段 subtitle_bottom 必须为 96~{VIDEO_H - 96} 的整数像素")
    if not (str(s.get("narration") or "").strip() or s.get("quote")):
        raise ReelError(f"第 {i + 1} 段 subtitle_bottom 需要实际字幕")
    return value


def segment_subtitle_bottom_windows(segments: list[Segment], cover_secs: float):
    windows = []
    cursor = cover_secs
    for seg in segments:
        end = cursor + seg.length
        previous = 0.0
        for lo, hi, bottom in seg.subtitle_bottom_windows:
            if seg.subtitle_bottom is not None and previous < lo:
                windows.append((cursor + previous, cursor + lo, seg.subtitle_bottom))
            windows.append((cursor + lo, cursor + hi, bottom))
            previous = hi
        if seg.subtitle_bottom is not None and previous < seg.length:
            windows.append((cursor + previous, end, seg.subtitle_bottom))
        cursor = end
    return windows


def _seg_subtitle_bottom_windows(s: dict, i: int, seconds: float):
    key = "subtitle_bottom_windows"
    if key not in s:
        return ()
    if not (str(s.get("narration") or "").strip() or s.get("quote")):
        raise ReelError(f"第 {i + 1} 段 {key} 需要实际字幕")
    values = s[key]
    if not isinstance(values, list):
        raise ReelError(f"第 {i + 1} 段 {key} 必须为 [[相对起点,相对终点,底边距], ...]")
    result, previous = [], 0.0
    for value in values:
        if not isinstance(value, (list, tuple)) or len(value) != 3:
            raise ReelError(f"第 {i + 1} 段 {key} 每项须有三个值")
        lo, hi, bottom = value
        if (any(type(v) not in (int, float) or not math.isfinite(v) for v in (lo, hi))
                or not previous <= lo < hi <= seconds
                or type(bottom) is not int or not 96 <= bottom <= VIDEO_H - 96):
            raise ReelError(f"第 {i + 1} 段 {key} 须有限、有序、不重叠且在段内；底边距须96~{VIDEO_H - 96}整数")
        result.append((float(lo), float(hi), bottom))
        previous = hi
    return tuple(result)


def _seg_fill_y(s: dict, i: int) -> float | None:
    """竖屏源铺满画布时的纵向落点（0 顶、1 底）；不写就是居中。"""
    v = s.get("fill_y")
    if v is None:
        return None
    try:
        f = float(v)
    except (TypeError, ValueError):
        f = -1.0
    if not 0.0 <= f <= 1.0:
        raise ReelError(f"第 {i + 1} 段的 `fill_y` 要写 0~1 之间的数"
                        f"（0 顶、1 底），拿到的是 {v!r}")
    return f


CROP_ZOOM_MAX = 2.0


def _seg_crop_zoom(s: dict, i: int) -> float:
    """段落级放大倍数；不写是 1.0。只认 1.0~CROP_ZOOM_MAX，写错当场报。"""
    v = s.get("crop_zoom")
    if v is None:
        return 1.0
    try:
        z = float(v)
    except (TypeError, ValueError):
        z = -1.0
    if not 1.0 <= z <= CROP_ZOOM_MAX:
        raise ReelError(f"第 {i + 1} 段的 `crop_zoom` 要写 1.0~{CROP_ZOOM_MAX:g} 之间的数，"
                        f"拿到的是 {v!r}")
    if z > 1.0 and (s.get("track") or s.get("score_inset") or s.get("square_pan")
                    or str(s.get("fit", "crop")) != "crop"):
        raise ReelError(f"第 {i + 1} 段写了 `crop_zoom`，但它只支持普通裁切段"
                        "（fit=crop、不跟拍、不回贴记分条）")
    return z


def zoomed_window(x: int, zoom: float, fill_y: float | None) -> tuple[int, int, int, int]:
    """把 3:4 窗口（CROP_W×CROP_H，左上 x/CROP_Y）按 `zoom` 收小：返回 (w, h, x, y)。

    横向中心不变；纵向落点 `fill_y`（0 顶、1 底，None＝居中）。宽高取偶数。
    """
    if zoom <= 1.0:
        return CROP_W, CROP_H, x, CROP_Y
    w = int(CROP_W / zoom) // 2 * 2
    h = int(CROP_H / zoom) // 2 * 2
    fy = 0.5 if fill_y is None else fill_y
    nx = x + (CROP_W - w) // 2
    ny = CROP_Y + int(round((CROP_H - h) * fy))
    return w, h, nx, ny


def seg_seconds(s: dict) -> float:
    """这一段在**成片里**占几秒——全仓库只有这一个口径。

    `start`/`end` 是源片窗口；写了 `speed`（慢放）的段按速度换算：0.5 倍速的
    4 秒窗口在成片里占 8 秒。`render.json` 的 `segments_seconds`、离线估的
    窗口预算、`check_reel_landed` 的段落总长，认的都是这笔账——
    `tools/check_reel_landed.py` 为了保持零依赖抄了一份同样的公式，
    两边对不上会被 `test_slow_motion.py` 的一致性判据抓住。
    """
    if s.get("image") or s.get("title_card") or s.get("stat_card"):
        # 整屏段：长度就是 seconds，没有源片窗口，speed 不适用。
        # ⚠️ 三个键都要认，不能只认 `image`：`title_card` / `stat_card` 段的 `image`
        # 是 `load_spec` 的 `_normalize_*_card_segments` 补上的，而这个函数的消费者
        # 有一半**不走 load_spec**（测试直接读 JSON、check_reel_landed 零依赖抄了
        # 一份同样的公式）——只认 `image` 的话同一段在两条路上算出两个答案，而上面
        # 那句「全仓库只有这一个口径」就不成立了。2026-09-06 第一条真用 title_card
        # 的 spec 撞上了：render 路径好好的，只有全量测试红在 `KeyError: end`。
        return round(float(s["seconds"]), 3)
    speed = float(s.get("speed") or 1.0)
    return round((float(s["end"]) - float(s["start"])) / speed, 3)


def _scorebox4(box) -> tuple[int, int, int, int] | None:
    """顶层或段级 `scorebox` 的形状校验：[x0, y0, x1, y1]（源片像素坐标），
    全为非负数且 x0<x1、y0<y1。合格返回整数四元组，不合格返回 None——
    报错的措辞由调用方按上下文写（spec 级和段级各说各的话）。"""
    if (isinstance(box, (list, tuple)) and len(box) == 4
            and all(isinstance(v, (int, float)) and not isinstance(v, bool)
                    and v >= 0 for v in box)
            and box[0] < box[2] and box[1] < box[3]):
        return (int(box[0]), int(box[1]), int(box[2]), int(box[3]))
    return None


def _seg_bed(s: dict, index: int) -> str:
    """`bed` 只认 `low` / `high`（`mid` 等于不写）。写错当场红，和 mute 一起写也红——
    mute 已经把这一段压到地板，再给它一档音床是两种读法都说得通的矛盾。"""
    raw = s.get("bed")
    if raw is None or raw == "mid":
        return ""
    if raw not in BED_TIERS:
        raise ReelError(f"第 {index + 1} 段的 bed 只认 {sorted(BED_TIERS)}（不写＝中档），"
                        f"拿到的是 {raw!r}")
    if s.get("mute") is True:
        raise ReelError(f"第 {index + 1} 段同时写了 mute 和 bed——mute 已经把现场声压到"
                        "地板，音床对它没有意义；二选一")
    return str(raw)


def _seg_mute(s: dict, index: int) -> bool:
    """`mute` 只认布尔的 true/false。字符串 `"true"` 要报错——Python 里它是
    真值，但和 `"auto": "true"` 那次同一个理由：两种处理都说得通的写法，
    「悄悄当真」和「悄悄当假」都会让 spec 和成片对不上，当场报出来最便宜。"""
    raw = s.get("mute")
    if raw is None:
        return False
    if isinstance(raw, bool):
        return raw
    raise ReelError(f"第 {index + 1} 段的 mute 要写布尔 true/false，"
                    f"不是 {raw!r}——字符串在这儿两种读法都说得通，所以一律报错")


def _seg_gain_db(s: dict, index: int) -> float:
    """`gain_db` 只认数字（dB），±24 之外报错。

    上下限的账：审计里最弱的原声段要 +10 dB 才够着旁白；+24 dB 是 ×16，
    再弱的源已经不是「增益能救」的范畴（那是选错了源/窗口，先回去挑段）。
    和 mute 一起写也红——mute 已经把这一段钉在地板上，再给增益是两种读法
    都说得通的矛盾，和 bed/mute 那条同一个形状。字符串数字一律报错，同
    `_seg_mute` 的理由：悄悄当真和悄悄当假都会让 spec 与成片对不上。"""
    raw = s.get("gain_db")
    if raw is None:
        return 0.0
    if isinstance(raw, bool) or not isinstance(raw, (int, float)):
        raise ReelError(f"第 {index + 1} 段的 gain_db 要写数字（dB），"
                        f"不是 {raw!r}")
    v = float(raw)
    if not -24.0 <= v <= 24.0:
        raise ReelError(f"第 {index + 1} 段 gain_db={v:g} 超出 ±24 dB——"
                        "这个量级的差不是增益能补的，先回去看源/窗口挑对没有")
    if s.get("mute") is True and v != 0:
        raise ReelError(f"第 {index + 1} 段同时写了 mute 和 gain_db——mute 已把"
                        "现场声压到地板，增益对它没有意义；二选一")
    return v


def _seg_picture_edits(s: dict, index: int) -> tuple[int, float | None]:
    top = s.get("trim_top", 0)
    if isinstance(top, bool) or not isinstance(top, int) or not 0 <= top <= 256 or top % 2:
        raise ReelError(f"第 {index + 1} 段 trim_top 须为0~256的偶数源像素")
    if top and (s.get("fit") not in {"contain", "full_source"}
                or s.get("image") or not str(s.get("_trim_top_why") or "").strip()
                or s.get("score_inset") or s.get("source_scorebox")):
        raise ReelError("trim_top 只用于无回贴的横幅图片区，须说明裁切依据")
    stop = s.get("visual_end")
    if stop is not None:
        if (isinstance(stop, bool) or not isinstance(stop, (int, float))
                or not math.isfinite(stop) or s.get("image") or s.get("visual_image")
                or not float(s.get("start", 0)) < stop < float(s.get("end", 0))
                or s.get("speed", 1) != 1 or not str(s.get("_visual_end_why") or "").strip()):
            raise ReelError("visual_end 须在原声窗内，保持原速，并说明真实画面定格的依据")
    return top, stop


def _seg_audio_tail(s: dict, index: int) -> str:
    raw = s.get("audio_tail", "")
    if raw not in ("", "silence"):
        raise ReelError(f"第 {index + 1} 段 audio_tail 只认 silence；不处理尾料就省略此字段")
    return raw


def _seg_speed(s: dict, index: int) -> float:
    """`speed` 只认慢放（0.4 ≤ speed < 1），默认 1。

    为什么不放开快放：溶解底料和 ghost 检查按「段尾之后 `SEG_FADE` 秒」的
    **源片**窗口算账，慢放时真实的源片消耗是 `SEG_FADE×speed`，比账面小，
    检查只会偏保守；**快放时真实消耗比账面大**，`--dry-run` 的 ghost 检查会
    漏报「溶解底料跨切点」。要开快放，先把那两笔账改成按速度算，别只删这道闸。
    """
    raw = s.get("speed")
    if raw is None:
        return 1.0
    try:
        v = float(raw)
    except (TypeError, ValueError):
        raise ReelError(f"第 {index + 1} 段的 speed 不是数字：{raw!r}") from None
    if v == 1.0:
        return 1.0
    if not 0.4 <= v < 1.0:
        raise ReelError(
            f"第 {index + 1} 段 speed={v:g}：只认 0.4 ≤ speed < 1（慢放）。\n"
            "  快放的账还没算（ghost 检查按 SEG_FADE 源片秒算消耗，快放会被"
            "低估、漏报跨切点）；不变速就删掉这个键。")
    return v


def _seg_audio_chain(seg: "Segment", tail: float = 0.0) -> str:
    """慢放、音床及显式尾料处理；silence 仅在名义段尾后补零，不静音正文。"""
    parts = []
    if seg.speed != 1:
        parts.append(_atempo(seg.speed))
    if seg.mute:
        parts.append(f"volume={MUTE_FLOOR}")
    if seg.bed:
        parts.append(f"volume={BED_TIERS[seg.bed]}")
    if seg.gain_db:
        parts.append(f"volume={10 ** (seg.gain_db / 20):.6f}")
    if seg.tail_hold and tail and seg.audio_tail != "silence":
        parts.append("apad")          # 源片音轨在段尾之后不够：补静音，-t 截齐
    if seg.audio_tail == "silence":
        rate = int(AUDIO_RATE)
        body_samples = round(seg.length * rate)
        total_samples = round((seg.length + tail) * rate)
        # Trim after atempo and resampling: these are output-side sample counts.
        # Padding cannot read any source speech beyond the reviewed nominal end.
        parts.extend([f"aresample={rate}", f"atrim=end_sample={body_samples}",
                      "asetpts=N/SR/TB", f"apad=whole_len={total_samples}",
                      f"atrim=end_sample={total_samples}"])
    return ",".join(parts)


def _seg_bed_gain(seg: "Segment", *, ducked: bool = True) -> float:
    """这一段的现场声在成片里乘了多少：`_seg_audio_chain` 的 mute／音床 ×
    `duck_filtergraph` 的 `BED_LOUD`。`--dry-run` 按它把源片实测响度换算成成片
    口径（`probe_audio`）——和上面那条链写在一起，改一处就看得见另一处。

    `ducked=False`：没有人声，或显式 preserve_source_audio 时，现场声不闪避、
    `BED_LOUD` 根本没乘——按 0.72 算会把成片
    估轻 2.85 dB，反过来误报（评审 2026-09-27 nit）。"""
    return ((BED_LOUD if ducked else 1.0) * (MUTE_FLOOR if seg.mute else 1.0)
            * (BED_TIERS[seg.bed] if seg.bed else 1.0)
            * (10 ** (seg.gain_db / 20) if seg.gain_db else 1.0))


def _mix_ducks(spec: dict, segments: list["Segment"]) -> bool:
    """render 混音那一步走不走闪避：preserve_source_audio 显式关闭闪避；否则
    封面配了音、任何一段（原声段
    除外）配了旁白、或者开着片尾口播，三样占一样就走 `duck_filtergraph`；
    一样都没有就是 `-vn -c:a aac` 原样转码那条分支。和 render 里拼 `filters`
    的三处同一个判法——改那边就要改这儿（`test_不闪避那条分支现场声不乘BED_LOUD`）。"""
    if spec.get("preserve_source_audio") is True:
        return False
    if str((spec.get("cover") or {}).get("narration") or "").strip():
        return True
    if spec.get("outro", True) is not False:
        return True
    return any(seg.narration.strip() and not seg.quote for seg in segments)


def validate_preserved_source_audio(spec: dict) -> None:
    """The opt-in guarantees unity source gain, rather than undoing gain later."""
    from foreground_audio_gate import validate_preserved_source_audio as validate
    try:
        validate(spec)
    except ValueError as exc:
        raise ReelError(str(exc)) from exc


def _seg_audio_needs_filter(seg: "Segment") -> bool:
    """这一段的音轨要不要走滤镜（慢放 / mute / 音床 / 尾料）——cut_segment 那两处
    `-map` 判据的单一出处。原来写成 `seg.speed != 1 or seg.mute` 两遍，加音床
    时漏改一处的样子是：滤镜链算好了、`-map 0:a:0` 把它绕过去，**不报错**。"""
    return (seg.speed != 1 or seg.mute or bool(seg.bed) or bool(seg.audio_tail)
            or seg.gain_db != 0 or seg.tail_hold > 0)


def _atempo(speed: float) -> str:
    """atempo 只认 [0.5, 100]，0.5 以下拆成两级（各 √speed）。"""
    if speed >= 0.5:
        return f"atempo={speed:g}"
    root = math.sqrt(speed)
    return f"atempo={root:.6f},atempo={root:.6f}"


def _quote_cues(raw: object) -> tuple[str, ...]:
    """`quote` 写成列表时，**每一条就是一条字幕**（元素里的换行渲成两行）。

    写成字符串时返回空元组 —— 走原来那条「按标点自动切、按字数等比铺满」的路，
    存量 spec 一个字都不用改。
    """
    if not isinstance(raw, list):
        return ()
    out = []
    for x in raw:
        if isinstance(x, dict):
            cue = {"at": float(x["at"]), "text": str(x["text"]).strip()}
            for key in ("end", "duration"):
                if key in x:
                    cue[key] = float(x[key])
            out.append(cue)
        elif str(x).strip():
            out.append(str(x).strip())
    return tuple(out)


def _quote_text(raw: object) -> str:
    """互斥判断和「这一段有没有原声字幕」都只看真假，所以列表拼成一段就够。"""
    if isinstance(raw, list):
        return " ".join(x["text"] if isinstance(x, dict) else x
                        for x in _quote_cues(raw))
    return str(raw).strip()


_QUOTE_CJK = re.compile(r"[㐀-鿿]")


def protect_quote_player_names(text: str, spec: dict) -> str:
    """Keep declared English player names together in native ASS display only.

    Preserve quote evidence, punctuation, explicit line breaks and cue timing.
    Other spaces remain available for libass wrapping; do not join whole lines.
    """
    names = {str(p.get("name_en") or "").strip()
             for p in ((spec.get("cover") or {}).get("matchup") or [])
             if isinstance(p, dict)}
    patterns = []
    for name in sorted(names, key=len, reverse=True):
        words = re.split(r"[ \u00a0]+", name)
        if len(words) > 1 and all(words) and "\n" not in name:
            patterns.append(re.compile(r"(?<!\w)" + r"[ \u00a0]+".join(
                re.escape(word) for word in words) + r"(?!\w)", re.IGNORECASE))
    rows = text.split("\n")
    for i, row in enumerate(rows):
        if _QUOTE_CJK.search(row):
            continue
        for pattern in patterns:
            row = pattern.sub(lambda m: re.sub(r"[ \u00a0]+", "\u00a0", m[0]), row)
        rows[i] = row
    return "\n".join(rows)


def _quote_display(text: str) -> str:
    """原声字幕画出来的那一份：中文行照全站规矩去标点（只留？！），英文行原样。

    「屏幕上不写标点」是全站规矩（`video/subtitle_text.py`），可 bilingual quote
    一直把 spec 里的文本原样烧上屏——中文行带着句号（「回球越来越短。」），
    和同一条片子里旁白字幕（从来不带）摆在一起是两种样子。英文行不动：
    那是他真说的话，标点是语法的一部分，撇号逗号都得在——这条线发的是
    英语学习素材（见「烧进画面的英文里不许有语气词」那节，英文按行单独管）。
    比分的 readable 转换也只用于原本含汉字的行，不能先把英文里的 40–15
    变成 40比15，再误把英文当中文去标点。
    """
    shown = [drop_punctuation(readable(line)) if _QUOTE_CJK.search(line) else line.strip()
             for line in text.split("\n")]
    return "\n".join(line for line in shown if line) or text


def explicit_quote_cues(lines: tuple, span: float,
                        offset: float) -> list[tuple[float, float, str]]:
    """按条声明的原声字幕。两种写法，可以混着用：

    - `"上英\\n下中"` —— 时长按各条的字数摊到整段上（短段够用）
    - `{"at": 段内秒数, "end": 结束秒数, "text": "上英\\n下中"}` —— **钉在真实时刻上，并可显式收尾**

    ⚠️ **一整段几十秒的原声必须用 `at`。** 按字数摊的前提是「说话密度均匀」，
    而真实解说有停顿、有留白：夺冠那一段 67 秒里十几条，摊出来能差好几秒，
    字幕比人先开口或者慢半拍——比不同步更糟的是**它看起来像同步**。
    `at` 直接从 `probe.json` 旁边那份 `captions.txt` 的时间戳减去段起点。

    末条的结束时间收在段尾；中间每条收在下一条的开头（解说是连着说的，
    留空档反而会闪）。

    ⚠️ 元素里的换行是「这一条排两行」——`explainer.write_subtitles` 按行分别
    过 `_ass_text` 再用 ASS 换行符拼。上锚保证多一行是**往下**长。
    """
    stamped = [t for t in lines if isinstance(t, dict)]
    if stamped and len(stamped) != len(lines):
        raise ReelError(
            "同一段的 quote 里不许一半写 `at` 一半不写：混着用的话，没写的那些"
            "要按字数摊，摊的范围又被写了 `at` 的那些切碎，出来的时刻没人能预料。")
    out: list[tuple[float, float, str]] = []
    if stamped:
        at_list = [float(t["at"]) for t in stamped]
        bad = [a for a in at_list if not 0 <= a < span]
        if bad:
            raise ReelError(f"quote 的 `at` 超出这一段（0–{span:.2f}s）：{bad}")
        for index, item in enumerate(stamped):
            start = offset + at_list[index]
            if "end" in item and "duration" in item:
                raise ReelError("quote 的同一条字幕不能同时写 end 和 duration")
            if "end" in item:
                end = offset + float(item["end"])
            elif "duration" in item:
                end = start + float(item["duration"])
            else:
                end = (offset + at_list[index + 1]) if index + 1 < len(stamped) \
                    else offset + span
            segment_end = offset + span
            next_start = (offset + at_list[index + 1]
                          if index + 1 < len(stamped) else segment_end)
            if not start < end <= segment_end:
                raise ReelError(
                    f"quote 字幕结束时间不在有效范围：start={start-offset:.2f}s, "
                    f"end={end-offset:.2f}s, 段长={span:.2f}s")
            if end > next_start:
                raise ReelError(
                    f"quote 字幕会和下一条重叠：end={end-offset:.2f}s, "
                    f"next={next_start-offset:.2f}s")
            out.append((start, end, _quote_display(str(item["text"]))))
        return out
    weights = [max(1, len(str(t).replace("\n", ""))) for t in lines]
    total = sum(weights)
    at = offset
    for text, weight in zip(lines, weights):
        dur = span * weight / total
        out.append((at, at + dur, _quote_display(str(text))))
        at += dur
    return out


_RATE_RE = re.compile(r"^[+-]\d{1,3}%$")
_PITCH_RE = re.compile(r"^[+-]\d{1,3}Hz$")


def _seg_voice(raw: dict, index: int) -> tuple[str, str, str, str, float]:
    """一段自己的语速 / 音高。没写就返回两个空串（跟全片默认值走）。

    写法：`"voice": {"rate": "-8%", "pitch": "-6Hz", "_why": "这一段是崩盘"}`

    **`_why` 是必填的**，和 `mixed_fps` / `silent_source` / `cover._layout_why`
    一个形状：**认领这一步把「想清楚了」和「凑合一下」分开**。语速这东西改一个
    数就能改，最容易被用来「让这段刚好装得下」——而那是剪窗口该干的事，
    不是配音该干的事。逼着写一句为什么，就能在下一个人读 spec 的时候看出来
    这是编辑决定还是凑数。

    ⚠️ **格式要卡死**：`rate` 是 `+12%` / `-8%`，`pitch` 是 `+6Hz` / `-6Hz`。
    写成 `-8`（漏了百分号）edge-tts 会抛 `Invalid rate`，而那一刻已经在
    render 里跑了几分钟——`mode=narration` 才 90 秒，让它死在这儿。
    """
    voice = raw.get("voice")
    if voice is None:
        return "", "", "", "", 0.0
    if not isinstance(voice, dict):
        raise ReelError(f"第 {index + 1} 段的 `voice` 要写成对象，"
                        '例如 {"rate": "-8%", "pitch": "-6Hz", "_why": "..."}')
    allowed = {"rate", "pitch", "style", "styledegree", "lead_pause",
               "_why", "_heard"}
    extra = sorted(set(voice) - allowed)
    if extra:
        raise ReelError(f"第 {index + 1} 段的 `voice` 只认 "
                        f"{' / '.join(sorted(allowed))}，多了 {extra}")
    rate = str(voice.get("rate", "") or "").strip()
    pitch = str(voice.get("pitch", "") or "").strip()
    style = str(voice.get("style", "") or "").strip()
    degree = str(voice.get("styledegree", "") or "").strip()
    lead = float(voice.get("lead_pause", 0) or 0)
    if not any((rate, pitch, style, lead)):
        raise ReelError(f"第 {index + 1} 段写了 `voice` 却一项都没给")
    bad_style = azure_tts.check_styles([style])
    if bad_style:
        raise ReelError(
            f"第 {index + 1} 段的 `voice.style` 是 `{style}`，不在实测通过的表里。\n"
            "⚠️ **拼错的风格名 Azure 是静默忽略的**——合成照样成功，只是没有情绪，"
            "而「拼错了」和「这个风格本来就平」在成片上一模一样。\n"
            f"认的十个：{' / '.join(azure_tts.KNOWN_STYLES)}")
    if lead and not 0 < lead <= 2.0:
        raise ReelError(f"第 {index + 1} 段的 `voice.lead_pause` 要在 0~2 秒之间，"
                        f"现在是 {lead}")
    if rate and not _RATE_RE.match(rate):
        raise ReelError(f"第 {index + 1} 段的 `voice.rate` 要写成 `+12%` / `-8%`，"
                        f"现在是 `{rate}`")
    if pitch and not _PITCH_RE.match(pitch):
        raise ReelError(f"第 {index + 1} 段的 `voice.pitch` 要写成 `+6Hz` / "
                        f"`-6Hz`，现在是 `{pitch}`")
    if not str(voice.get("_why", "") or "").strip():
        raise ReelError(
            f"第 {index + 1} 段改了语速/音高却没写 `voice._why`。\n"
            "这一步要认领：语速改一个数就能让一段「刚好装得下」，而那是剪窗口\n"
            "该干的事。写一句为什么（「这一段是崩盘，降速降调」），下一个人才\n"
            "分得出这是编辑决定还是凑数。")
    # ⚠️ **情绪风格要写「谁听过」，而不只是「为什么想用」。**
    #
    # 2026-08-04：王欣瑜那条的第 7/9/10 段上了 excited / sad / depressed，理由
    # 写得很足，还配了三维实测（基频 219.2 Hz、响度 −24.2 dB、语速 5.38 字每秒），
    # 我据此判断「不吵、不快、只是高」并建议发。账号所有者听完的原话是
    # **「配音真的是太粗细了，还是不要改成那种情绪化的」**。
    #
    # **那三个数都量对了，只是没有一个在量「糙不糙」**——音色自不自然是耳朵的
    # 事，韵律表答不了。所以这道闸要的不是更多推理（`_why` 已经管那个了），
    # 是一句**有人真的听过**。和 `mixed_fps` / `silent_source` / `rank: null`
    # 一个形状：认领这一步把「听下来行」和「量下来应该行」分开。
    if style and not str(voice.get("_heard", "") or "").strip():
        raise ReelError(
            f"第 {index + 1} 段用了 `voice.style={style}`，却没写 `voice._heard`。\n"
            "⚠️ **情绪风格只能靠耳朵验收，量不出来。** 2026-08-04 栽过一次：\n"
            "三段风格配着基频/响度/语速三维实测发了出去，账号所有者听完说\n"
            "「太粗细了……不要改成那种情绪化的」——那三个数都对，只是没有一个\n"
            "在量「糙不糙」。\n"
            "`_heard` 写谁听的、听下来怎么样（「账号所有者 8/4 听过，可以」）。\n"
            "没听过就别写 `style`：情绪要么交给**断句**（标点，见 CLAUDE.md），\n"
            "要么交给**气口**（`lead_pause`，真 `<break>`）——这两样不改音色。")
    return rate, pitch, style, degree, lead


# 「美网期间的比赛都用这个比例做视频」（2026-08-28）定在带式版式**之后**、
# 而这两条发在**之前**（资格赛，全出血 + cx 排除的老办法）。已发的片子不为
# 版式重渲（微信那条消息收不回来）。**只许减不许加**，表自带自检
# （test_美网的比赛一律带式版式：slug 要真的存在、line1 真的写着美网、
# layout 真的还不是 band——写错一个名字，豁免就成了一盏恒真的绿灯）。
_LEGACY_USO_FULLBLEED = frozenset({
    "zheng-burel-us-open-2026-q2", "zheng-you-us-open-2026-q1",
})


def _validate_segment_kinds(spec: dict) -> None:
    """An explicit quote scene means original video/audio, never a TTS card.

    Published story recipes already use this optional discriminator. Validate
    it instead of silently accepting an unused public field. Spoken captions
    remain optional: the foreground-audio gate separately verifies a documented
    window containing only court/crowd sound.
    """
    for index, row in enumerate(spec.get("segments") or [], 1):
        if not isinstance(row, dict) or "kind" not in row:
            continue
        if row["kind"] != "quote":
            raise ReelError(f"第 {index} 段 kind 只支持 quote 原声视频")
        if (not {"start", "end"}.issubset(row)
                or str(row.get("narration") or "").strip()
                or any(row.get(key) for key in ("image", "title_card", "stat_card", "mute"))):
            raise ReelError(f"第 {index} 段 kind=quote 须为保留原声的视频窗口，不能配TTS、静图或静音")


def _seg_transition(s: dict, i: int) -> str:
    """段级 `transition` → 动画库里的预设名；写错在 `--dry-run` 就红。"""
    from tennislive.video import transitions  # noqa: PLC0415
    try:
        return transitions.validate(s.get("transition"))
    except ValueError as exc:
        raise ReelError(f"第 {i + 1} 段：{exc}") from None


def parse_segments(spec: dict, sources: dict, primary: str) -> list[Segment]:
    """spec 的 `segments` → `Segment` 列表，顺带把两条互斥/引用的规矩拦在这儿。

    **抽出来是为了能测。** 原来这段在 `render()` 里内联，而 `render()` 要先下
    源片、探 fps、渲封面才走到这儿——判据只能在 runner 上、六分钟之后才生效，
    等于没有。这两条都是「不吭声」型的错：

    - 引用了不存在的源 → 会静默从主源抓（另一场比赛的画面）
    - 同一段既有 narration 又有 quote → 两个人同时开口，而且闪避把原声压掉

    **默认不摇。** 窗口只有源片的 32% 宽，一横摇，画面里本该静止的底线、球网、
    广告板、看台全跟着滑；源片是 25 fps，滑动的静止物最容易看出一格一格。
    真人看下来的结论就是「固定中心的感觉更好」，所以横摇改成**按段显式打开**
    （`"track": true`），只留给主机位的宽景回合。
    """
    _validate_segment_kinds(spec)
    native_crops = source_crop_claims(spec)

    def _seg_score_inset(s: dict, i: int) -> tuple[int, int, int, int] | None:
        raw = s.get("score_inset")
        if "scorebox" in s:
            if _scorebox4(s["scorebox"]) is None:
                raise ReelError(f"第 {i + 1} 段 scorebox 要写合格的 [x0, y0, x1, y1]"
                                f"（源片像素坐标），拿到 {s['scorebox']!r}。")
            if not raw:
                raise ReelError(f"第 {i + 1} 段写了 scorebox 却没开 score_inset——"
                                "这是不生效的死键；段级框只覆盖这一段回贴的位置。")
        if raw is None or raw is False:
            return None
        # ⭐ 2026-09-16 起全出血也能回贴（原来只认带式，全出血走「cx 排除」）。
        # 来路：戴维斯杯那条整体视觉 review——3:4 居中裁切把 ITF 转播的板裁得
        # 只剩「7|4 / 5|4」四个数字＋半截名字，全片 94.6s（37%）都这样；而全库
        # 177 条赛场之上里 160 条是全出血，这不是美网期间才有的形状。全出血的
        # 板贴在字幕带**上方**（几何见 cut_segment），带式照旧贴画面带左下。
        # 多源片子的转播板位置可能不同：段级框覆盖全局默认，仍取同一源帧。
        box_value = s.get("scorebox", spec.get("scorebox"))
        box = _scorebox4(box_value)
        if box is None:
            raise ReelError(
                f"第 {i + 1} 段开了 score_inset，却没有合格的 "
                f"`scorebox`（段级覆盖或 spec 顶层默认，拿到 {box_value!r}）。写 "
                "[x0, y0, x1, y1]（源片像素坐标）——probe 的 scorebox_guess "
                "直接抄，别按感觉量。")
        if raw is True:
            return box                    # 右缘渲染时现量，box 只当兜底
        if isinstance(raw, dict) and set(raw) == {"x2"}:
            x2 = raw["x2"]
            if not (isinstance(x2, (int, float)) and not isinstance(x2, bool)
                    and x2 > box[0]):
                raise ReelError(
                    f"第 {i + 1} 段 score_inset 的 x2 要是大于板左缘 "
                    f"{box[0]} 的数（拿到 {x2!r}）——它是**这一段**板的真实"
                    "右缘：美网的板每打完一盘右缘 +38px，所以浅盘的段要比"
                    "顶层的 scorebox 窄（贴片缩到残条宽，写宽了就是白盖"
                    "一截球场），深盘的段则单独放宽。")
            return (box[0], box[1], int(x2), box[3])
        raise ReelError(
            f"第 {i + 1} 段的 score_inset 只认 true（用段级或 spec 默认 scorebox）"
            '或 {"x2": N}（这一段打到更深的盘、板更宽时单独放宽右缘），'
            f"拿到的是 {raw!r}。")

    def _seg_contain_keep(s: dict, i: int) -> float | None:
        """contain 段横向留多宽（源片宽的比例）。只认 fit=contain，0.5~1.0。"""
        if "contain_keep" not in s:
            return None
        raw = s["contain_keep"]
        if s.get("fit") != "contain":
            raise ReelError(f"第 {i + 1} 段写了 contain_keep，却不是 fit=contain——"
                            "它只管 contain 窗口留多宽，别的取景读不到它")
        if (not isinstance(raw, (int, float)) or isinstance(raw, bool)
                or not 0.5 <= raw <= 1.0):
            raise ReelError(f"第 {i + 1} 段 contain_keep 要是 0.5~1.0 的比例（拿到 {raw!r}）")
        return float(raw)

    def _seg_score_windows(s: dict, i: int) -> tuple[tuple[float, float], ...]:
        if "score_inset_windows" not in s:
            return ()
        raw = s["score_inset_windows"]
        if not s.get("score_inset") or not str(s.get("_score_inset_why", "")).strip():
            raise ReelError(f"第 {i + 1} 段 score_inset_windows 要开回贴并注明源画面依据")
        if not isinstance(raw, list) or not raw:
            raise ReelError("score_inset_windows 要是非空源片秒数区间列表")
        result = []
        previous = float(s["start"])
        for pair in raw:
            if (not isinstance(pair, (list, tuple)) or len(pair) != 2
                    or any(isinstance(v, bool) or not isinstance(v, (int, float))
                           or not math.isfinite(v) for v in pair)):
                raise ReelError("score_inset_windows 每项要是两个有限秒数")
            a, b = pair
            if not previous <= a < b <= float(s["end"]):
                raise ReelError("score_inset_windows 必须有序、不重叠且在段内")
            result.append((a - float(s["start"]), b - float(s["start"])))
            previous = b
        return tuple(result)

    def _one(s: dict, i: int) -> Segment:
        trim_top, visual_end = _seg_picture_edits(s, i)
        if "title_card_story_label" in s and not s.get("title_card"):
            raise ReelError(f"第 {i + 1} 段 title_card_story_label 只能用于 title_card 段")
        if s.get("visual_image"):
            if s.get("image") or s.get("inset") or s.get("score_inset"):
                raise ReelError("visual_image must be the sole full-canvas visual")
            from PIL import Image
            with Image.open(s["visual_image"]) as graphic:
                if graphic.size != (VIDEO_W, VIDEO_H):
                    raise ReelError("visual_image must match the actual video canvas")
        if s.get("stat_card"):
            # 数据统计图当整屏证据段：形状和 image 段一样，只是图由 render 现渲。
            # load_spec 已经归一过一遍；直接喂 dict 的调用方（测试）走同一道闸。
            _normalize_stat_card_segments({"segments": [s], "stats": spec.get("stats")})
            s = {k: v for k, v in s.items() if k != "stat_card"}
        if s.get("title_card"):
            s = dict(s)
            _normalize_title_card_segments({"segments": [s], "layout": spec.get("layout")})
            s = {k: v for k, v in s.items()
                 if k not in ("title_card", "kicker", "title_card_story_label")}
        if s.get("image"):
            image_kind = s.get("image_kind", "evidence")
            if image_kind not in ("evidence", "photo", "canvas"):
                raise ReelError("image_kind 只认 evidence / photo / canvas")
            if image_kind == "canvas" and not str(s.get("_canvas_caption_safety") or "").strip():
                raise ReelError("整幅合成图卡必须记录字幕与品牌安全区依据")
            if image_kind in ("photo", "canvas"):
                if image_kind == "photo" and (not s.get("_photo_caption_safety") or not str(s.get("_photo_source", "")).startswith("https://")):
                    raise ReelError("全屏照片必须记录来源与字幕不遮主体的目视依据")
                from PIL import Image
                if Path(s["image"]).suffix.lower() == ".mp4":
                    # Precomposed photo/card movies use the silent image-movie
                    # path and must already match the canvas ratio.
                    if shutil.which("ffprobe"):
                        photo_w, photo_h = probe_size(Path(s["image"]))
                    else:
                        from tennislive.video.mp4_geometry import photo_movie_size
                        try:
                            photo_w, photo_h = photo_movie_size(Path(s["image"]))
                        except (OSError, ValueError) as exc:
                            raise ReelError(f"照片视频尺寸无法核验：{exc}") from exc
                else:
                    with Image.open(s["image"]) as photo:
                        photo_w, photo_h = photo.size
                if photo_w * VIDEO_H != photo_h * VIDEO_W:
                    raise ReelError("全屏照片必须先按画布比例裁切，不许拉伸")
            # 整屏证据段：只认 image/seconds/narration/voice（外加 `_` 注解）。
            # 窗口类字段一概不许——它没有源片窗口，写了就是没被读的死键。
            stray = sorted(set(s) & {"start", "end", "source", "track",
                                     "quote", "inset", "speed", "mute", "audio_tail", "cx",
                                     "gain_db",
                                     "crop_zoom", "fit", "crosses_cut", "point_end_ok",
                                     "score_inset", "score_inset_windows", "score_inset_y", "scorebox"})
            if stray:
                raise ReelError(f"第 {i + 1} 段是整屏证据段（image），"
                                f"不认这些窗口类字段：{stray}")
            secs = float(s.get("seconds") or 0)
            if secs <= 0:
                raise ReelError(f"第 {i + 1} 段（image）要写 seconds（>0 秒数）")
            if not str(s.get("narration", "")).strip():
                raise ReelError(f"第 {i + 1} 段（image）必须有 narration——"
                                "整屏静图没有现场声，没旁白就是一段死寂")
            return Segment(0.0, secs, 0.5, s["narration"].strip(),
                           "contain", False, primary, "", (),
                           *_seg_voice(s, i), None, 1.0, False,
                           str(s["image"]), full_bleed=image_kind in ("photo", "canvas"))
        return Segment(float(s["start"]), float(s["end"]),
                       None if s.get("cx") is None else float(s["cx"]),
                       s.get("narration", "").strip(),
                       str(s.get("fit", "crop")), bool(s.get("track", False)),
                       str(s.get("source", primary)),
                       _quote_text(s.get("quote", "")),
                       _quote_cues(s.get("quote", "")),
                       *_seg_voice(s, i),
                       s.get("inset") or None,
                       _seg_speed(s, i),
                       _seg_mute(s, i),
                       bed=_seg_bed(s, i),
                       gain_db=_seg_gain_db(s, i),
                       audio_tail=_seg_audio_tail(s, i),
                       score_inset=_seg_score_inset(s, i),
                       score_inset_auto=s.get("score_inset") is True,
                       score_inset_windows=_seg_score_windows(s, i),
                       score_inset_y=_seg_score_inset_y(s, i),
                       square_pan=tuple((float(t), float(cx)) for t, cx in s.get("square_pan", [])),
                       person_frame=({"frame": "person", "cx_face": s.get("cx_face")}
                                     if s.get("frame") == "person" else None),
                       fill_y=_seg_fill_y(s, i),
                       contain_keep=_seg_contain_keep(s, i),
                       crop_zoom=_seg_crop_zoom(s, i),
                       visual_image=str(s.get("visual_image") or ""),
                       trim_top=trim_top, visual_end=visual_end,
                       native_crop=native_crops.get(str(s.get("source", primary))))

    segments = [replace(_one(s, i), subtitle_bottom=_seg_subtitle_bottom(s, i),
                        transition=_seg_transition(s, i))
                for i, s in enumerate(spec["segments"])]
    segments = [replace(seg, subtitle_bottom_windows=_seg_subtitle_bottom_windows(raw, i, seg.length))
                for i, (raw, seg) in enumerate(zip(spec["segments"], segments))]
    source_scorebox = spec.get("source_scorebox")
    if source_scorebox is not None:
        original_box = _scorebox4(source_scorebox)
        if original_box is None:
            raise ReelError("source_scorebox 要写实测源画面框 [x0,y0,x1,y1]")
        for i, (raw, seg) in enumerate(zip(spec["segments"], segments)):
            if seg.image or raw.get("title_card") or raw.get("stat_card"):
                continue
            preserves = (seg.fit == "full_source" or
                         (seg.fit == "contain" and seg.contain_keep == 1.0))
            if (not preserves or raw.get("score_inset") is not False
                    or seg.score_inset or seg.cx not in (None, .5) or seg.track
                    or seg.square_pan):
                raise ReelError(f"第 {i + 1} 段 source_scorebox 保留原板要求完整源画面："
                                "fit=full_source 或 contain_keep=1.0、居中、不回贴；普通fill不能免回贴")
            seg.source_scorebox = original_box
    gone_ev = [(i + 1, s.image) for i, s in enumerate(segments)
               if s.image and s.image != STAT_CARD_PLACEHOLDER
               and not s.image.startswith(TITLE_CARD_PREFIX)
               and not Path(s.image).is_file()]
    if gone_ev:
        raise ReelError("这些整屏证据段的图片找不到：\n  "
                        + "\n  ".join(f"第 {i} 段：{f}" for i, f in gone_ev))
    gone = [(i + 1, str((s.inset or {}).get("image", "")))
            for i, s in enumerate(segments) if s.inset]
    gone = [(i, f) for i, f in gone if not f or not Path(f).is_file()]
    if gone:
        raise ReelError(
            "这些段的图片找不到文件（写错路径时 ffmpeg 只会在切片那一步才炸，"
            "而那已经是下完所有源片之后了）：\n  "
            + "\n  ".join(f"第 {i} 段：{f or '(空)'}" for i, f in gone))
    bad_corner = [i + 1 for i, s in enumerate(segments) if s.inset
                  and str(s.inset.get("corner", "tl")) not in
                  {"tl", "tr", "bl", "br"}]
    if bad_corner:
        raise ReelError(f"第 {bad_corner} 段的 `inset.corner` 只能是 tl/tr/bl/br")
    layout = spec.get("layout")
    if layout not in (None, "band"):
        raise ReelError(
            f'spec.layout 只认 "band"（带式版式：顶栏和字幕放进上下带，'
            f"画面 9:8 宽画幅 + 记分条回贴），拿到的是 {layout!r}。"
            "不写就是原来的全出血 3:4。")
    if layout == "band":
        # 整屏证据段（image / stat_card）不在这道闸里：它的 fit 是写死的
        # contain，而它根本不裁源片——那句「9:8 本来就装得下」说的是源片
        # 画面。带式下它由 cut_still_segment 缩进画面带、上下垫带底色。
        bad_contain = [i + 1 for i, s in enumerate(segments)
                       if s.fit in ("contain", "full_source") and not s.image]
        if bad_contain:
            raise ReelError(
                f"第 {bad_contain} 段写了 `fit: contain`，和带式版式不兼容——"
                "带式的画面带本来就是 9:8 宽画幅（源片的 63% 宽），"
                "「两个人分得很开」那种画面它本来就装得下；"
                "构图要挪窗口就写 seg.cx，别用 contain。")
    scorebox = spec.get("scorebox")
    if scorebox is not None:
        if layout != "band" and not any(g.get("score_inset") for g in spec["segments"]):
            raise ReelError(
                "spec.scorebox 只给 score_inset 回贴用，而这条 spec 没有一段开了 "
                "score_inset——写了就是个不吭声的死键。要回贴就在比赛画面的段上写 "
                '"score_inset": true（全出血贴在字幕带上方，带式贴画面带左下）。')
        if _scorebox4(scorebox) is None:
            raise ReelError(
                f"scorebox 要写 [x0, y0, x1, y1]（源片像素坐标，x0<x1、"
                f"y0<y1、全为非负数——probe 的 scorebox_guess 直接抄），"
                f"拿到的是 {scorebox!r}。")
        bx = _scorebox4(scorebox)
        # 账号所有者 2026-08-27：「尽量把五盘大战的比分能包括进来」——
        # 板会随比赛进程往右长（美网每完成一盘 +38px），顶层 scorebox 按
        # **这场最宽的那一档**写，量某一帧的宽度会把深盘长出来的列裁掉。
        # ⭐ 2026-08-28「建议根据实际比分板大小贴」：**逐段**再用
        # `score_inset: {"x2": N}` 收窄到这一段板的真实右缘。回贴现在缩到
        # 残条宽，而残条 =(x1−窗口左缘)×比例——x1 写宽了残条跟着算宽，
        # 等于白盖一截球场（郑钦文那条一盘的段 588 比 660 少盖 62px）；
        # 框宽了还会把板右边的球场一起抠进贴片再贴到别处（绿盖绿看不出来，
        # 但它是错的）。
        inset_on = [i + 1 for i, g in enumerate(spec["segments"])
                    if g.get("score_inset")]
        pinned = [i + 1 for i, g in enumerate(spec["segments"])
                  if isinstance(g.get("score_inset"), dict)]
        print(f"    [score] scorebox 宽 {bx[2] - bx[0]}px（右缘 {bx[2]}）——"
              "这是源图形的搜索提示；渲染按对应转播标定量实际边界，"
              "WTA 主板与提示条逐帧分别测四边、透明合成，不搬搜索框里的球场；"
              + (f"开了回贴的是第 {inset_on} 段" if inset_on else "没有段开回贴")
              + (f"，其中第 {pinned} 段用 `{{\"x2\": N}}` 把右缘钉死了"
                 "（现量就不生效了，只在量不准的时候才该这么钉）" if pinned else ""))
        # 带式窗口居中（「不要偏离中心的」），浮在左下的板会被窗口左缘裁掉；
        # 没开回贴的段要么是回放/切走（对的），要么是漏了（画面上留一截被
        # 裁掉名字的板）。只报不拦：机器分不出这两种，但漏了的样子在
        # --dry-run 里要看得见。
        no_inset = [i + 1 for i, g in enumerate(spec["segments"])
                    if not g.get("image") and not g.get("score_inset")]
        if no_inset:
            print(f"    [score] 第 {no_inset} 段不回贴——那几段的左下角就是"
                  "转播原样露出来的板（居中窗口会把名字裁掉）。回放/切走/"
                  "全屏图形的段本来就该这样；美网那道闸要求它们各自写清"
                  "`_score_inset_why`，所以这一行只是让人一眼看见有哪几段")
    # ⭐ 账号所有者 2026-08-28：「**美网期间的比赛都用这个比例做视频**」。
    # 美网比赛的 reel（topbar.line1 写着美网/US Open 的那种）一律带式——
    # 只记在对话里拦不住下一个会话，自动链也会自己产美网的片子，所以落成
    # 硬闸；自动链那头的注入在 promote_reel_draft.promote，判据同一份
    # （reel_facts.us_open_match_line）。archival（存档故事片）不在此列：
    # 老素材的图形包和分辨率都不是这套账量的。
    from reel_facts import us_open_match_line  # noqa: PLC0415
    line1 = str((spec.get("topbar") or {}).get("line1", ""))
    if (us_open_match_line(line1) and not spec.get("archival")
            and str(spec.get("slug", "")) not in _LEGACY_USO_FULLBLEED):
        if layout != "band":
            raise ReelError(
                f"这是一场美网的比赛（topbar.line1：{line1}），美网期间的比赛"
                "一律用带式版式（账号所有者 2026-08-28）。spec 顶层加：\n"
                '  "layout": "band", "scorebox": [104, 888, 736, 978]\n'
                "（scorebox 是五盘满列宽度——主赛第一条先拿 probe 的 "
                "scorebox_guess 对一眼再沿用；它只给板的左缘和上下沿，"
                "右缘渲染时逐段现量），比赛画面的段写 "
                '"score_inset": true（回放/切走的段不写）。'
                "账在 docs/us-open-scoreboard-aspect.md。")
        if scorebox is None:
            raise ReelError(
                "美网的带式 spec 还要有顶层 scorebox——它是**板在源片里的"
                "位置**这件事的记录：probe 的 --scorebox（死球时刻）读它，"
                "真要开 score_inset 回贴的段也读它：\n"
                '  "scorebox": [104, 888, 736, 978]（五盘满列宽度）\n'
                "主赛第一条先拿 probe 的 scorebox_guess 对一眼再沿用。")
        # ⭐⭐ 账号所有者 2026-08-29：「**以后美网期间的「赛场之上」比赛视频
        # 比分板都按这个方式处理**」——也就是「板的左缘上下沿取顶层 scorebox、
        # 右缘渲染时逐段现量、原比例贴回左下」这一整套。
        #
        # 在这之前 `score_inset` 漏写只**报一句**（上面那条 [score] 提示），
        # 而带式的居中窗口固定切掉板左边 208px（正是名字那一段）——漏写的样子
        # 就是账号所有者点过的那句「你这比分板没展示全啊」，而它埋在几十行
        # dry-run 输出中间。所以现在**每一段都要显式表态**：
        #
        #   true         → 主路：回贴，右缘现量
        #   false        → 板真的不在这一段（回放/切走/全屏图形），要写理由
        #   {"x2": N}    → 现量不准，人钉死，要写理由
        #
        # 理由写进同一段的 `_score_inset_why`。和 `mixed_fps` / `silent_source`
        # / `_frame_why` 一个形状：把「想清楚了」和「忘了写」分开——两者在
        # 产物上长得一模一样（都是左下角一截被裁掉名字的板）。
        undeclared, unclaimed = [], []
        for i, raw in enumerate(spec["segments"]):
            if raw.get("image") or raw.get("title_card") or raw.get("stat_card"):
                # 整屏证据段跳过，**为的是不和另一道闸打架**：那道闸把
                # `score_inset` 列进了 image 段「不认的窗口类字段」，不跳过
                # 的话这儿会去要一个那边禁止写的键。今天这一支其实走不到
                # （image 段写死 fit=contain，而带式拒绝 contain），
                # 哪天带式支持了整屏证据段，它就成了真路。
                continue
            if "score_inset" not in raw:
                undeclared.append(i + 1)
            elif (raw["score_inset"] is not True
                    and not str(raw.get("_score_inset_why", "")).strip()):
                unclaimed.append(i + 1)
        if undeclared or unclaimed:
            raise ReelError(
                "美网的「赛场之上」每一段比赛画面都要**显式表态** "
                "`score_inset`（账号所有者 2026-08-29：「以后美网期间的"
                "「赛场之上」比赛视频比分板都按这个方式处理」）——"
                "带式的居中窗口固定切掉板左边 208px（名字那一段），"
                "漏写的样子就是「比分板没展示全」，而它只在 dry-run 里"
                "报一句，埋在几十行输出中间。\n"
                + (f"  第 {undeclared} 段一个字都没写：比赛画面写 "
                   '`"score_inset": true`（右缘渲染时现量），板真的不在'
                   "画面里的（回放/切走/全屏图形）写 `false`。\n"
                   if undeclared else "")
                + (f"  第 {unclaimed} 段写了 false 或 x2 但没说为什么："
                   "同一段加一行 `\"_score_inset_why\"`——false 要说清板"
                   "为什么不在（哪一刀之后收走的），x2 要说清现量哪儿不准。\n"
                   if unclaimed else "")
                + "账在 docs/us-open-scoreboard-aspect.md。")
    # ⭐⭐ 账号所有者 2026-09-24（杭州 bu-zheng）：「后续比赛也要用同样的方式
    # 把这个能力固定下来」——全出血的「赛场之上」也把转播比分板**贴边、同比
    # 放大、贴回左下**，板不在画面上的那几秒不贴（`board_edge_timeline` 现量）。
    # 居中 3:4 窗口取源片 555~1365，巡回赛的板几乎都整块落在窗外，不贴就是
    # 「画面里看不到比分」。和上面美网那道闸同一个形状：顶层要有 `scorebox`
    # （probe 的 scorebox_guess 直接抄），每一段比赛画面**显式表态**
    # `score_inset`——true 是主路，false 要写 `_score_inset_why`。
    # 定规矩之前的全出血片子挂在 data/legacy_fullbleed_no_scoreboard.json，
    # 只许减不许加；自动产的 spec 由 promote_reel_draft 注入，这里只报不拦
    # （那一头没人写 `_score_inset_why`，做硬会把自动链卡成「今天没有候选」）。
    from reel_facts import legacy_fullbleed_no_scoreboard  # noqa: PLC0415
    column = str((spec.get("cover") or {}).get("eyebrow", "")
                 or spec.get("_column", "")).strip()
    if (layout != "band" and column == "赛场之上" and not spec.get("archival")
            and str(spec.get("slug", "")) not in legacy_fullbleed_no_scoreboard()):
        # Centered, contained footage can retain native score columns without
        # pasting a second board.  A justified disabled inset on that path
        # never reads a scorebox; requiring one contradicts the dead-key guard.
        # Ordinary full-bleed crops still require a box, and undeclared or
        # unjustified disabled insets remain blocked below.
        # ⭐ 单片登记（2026-12-11 所有者「用 1:1 视频裁切」）：伊埃拉表演赛
        # 改居中方形裁切，原板左半（名字/总局数列）被裁、只剩右列残条；
        # 该转播板不在标定名单内、回贴会贴错，故按单片登记不回贴、不要求
        # 顶层框，比分由顶栏/旁白/终场图形交代。登记与身份逐字核验在
        # square_scoreboard_omission_gate；认领对不上当场红，不扩散他片。
        import square_scoreboard_omission_gate  # noqa: PLC0415
        if (square_problem := square_scoreboard_omission_gate.problem(spec)):
            raise ReelError(square_problem)
        needs_box = any(raw.get("score_inset") is True
                        or raw.get("fit") not in ("contain", "full_source")
                        for raw in spec["segments"]
                        if not (raw.get("image") or raw.get("title_card")
                                or raw.get("stat_card")))
        missing_box = (needs_box and scorebox is None and source_scorebox is None
                       and not square_scoreboard_omission_gate.omitted(spec))
        undeclared, unclaimed = [], []
        for i, raw in enumerate(spec["segments"]):
            if raw.get("image") or raw.get("title_card") or raw.get("stat_card"):
                continue
            if "score_inset" not in raw:
                undeclared.append(i + 1)
            elif (raw["score_inset"] is not True
                    and not str(raw.get("_score_inset_why", "")).strip()):
                unclaimed.append(i + 1)
        if missing_box or undeclared or unclaimed:
            msg = (
                "「赛场之上」全出血的比赛画面要把转播比分板贴回左下（账号所有者 "
                "2026-09-24：「后续比赛也要用同样的方式把这个能力固定下来」）——"
                "居中 3:4 窗口取源片 555~1365，巡回赛的板整块在窗外，不贴观众就看不到比分。\n"
                + ("  顶层缺 `scorebox`：写 [x0, y0, x1, y1]（源片像素，probe 的 "
                   "scorebox_guess 直接抄；右缘按这场最宽的那一档写，渲染时逐段现量）。\n"
                   if missing_box else "")
                + (f"  第 {undeclared} 段没表态：比赛画面写 `\"score_inset\": true`"
                   "（板不在画面上的那几秒渲染时自动不贴），整段都没有板的写 `false`。\n"
                   if undeclared else "")
                + (f"  第 {unclaimed} 段写了 false 或 x2 但没说为什么：同一段加 "
                   "`\"_score_inset_why\"`。\n" if unclaimed else "")
                + "样板：specs/reels/bu-zheng-hangzhou-2026-r1.json。")
            if (spec.get("_production") or {}).get("status") == "ready_for_render":
                print(f"    [score] ⚠️ {msg}")
            else:
                raise ReelError(msg)
    bad_motion = [i + 1 for i, s in enumerate(segments) if s.inset
                  and str(s.inset.get("motion", "")) not in {"", "editorial"}]
    if bad_motion:
        raise ReelError(
            f"第 {bad_motion} 段的 `inset.motion` 只能留空或写 editorial")
    # A story-text lock-up has a narrower contract than a generic sticker.
    # These limits keep it out of the platform chrome, stop it becoming a
    # second subtitle block, and make the intended quiet motion non-optional.
    # 2026-10-21: 最多15秒；2026-10-24 收到8秒（渲染时截断，旧 spec 写的15照样过闸）。
    # 所属片段先结束，字卡也随之结束。
    # 历史 carry 字段可读，但 story_text 渲染不再跨片段续挂。
    bad_story_text = []
    for i, seg in enumerate(segments):
        ins = seg.inset or {}
        _story_inset_show_after(ins)
        _story_inset_top_pad(ins)
        if str(ins.get("kind", "")) != "story_text":
            continue
        width = float(ins.get("width", 0) or 0)
        show_for = float(ins.get("show_for", STORY_LABEL_MAX_SECONDS) or STORY_LABEL_MAX_SECONDS)
        pad = float(ins.get("pad", STORY_LABEL_PAD) or 0)
        carry = str(ins.get("carry", "") or "")
        if carry not in ("", "start", "mid", "end"):
            bad_story_text.append(i + 1)
            continue
        if carry in ("start", "mid"):
            # 兼容历史短 carry 声明的预检；story_text 渲染仍按本段15秒上限。
            show_for = max(show_for, 2.8)
        if (not 0.48 <= width <= 0.60
                or not (2.8 if carry != "end" else 1.0) <= show_for <= STORY_LABEL_LEGACY_MAX_SECONDS
                or pad < STORY_LABEL_PAD
                or str(ins.get("motion", "")) != "editorial"):
            bad_story_text.append(i + 1)
    if bad_story_text:
        raise ReelError(
            f"第 {bad_story_text} 段的 story_text 不符合屏幕文案设计合同："
            "width 0.48~0.60、show_for 2.8~15.0、pad>=0.043，"
            "且 motion 必须为 editorial")
    # 2026-10-12：角标是全局默认。右上角、右缘短轨、文字右对齐。
    # 已发的左轨片在 data/legacy_corner_label.json，只许减不许加。
    # 同一道闸还要 label：topic、date、place、people，外加 score 或 event。
    # 已发、还没写字段的在 data/legacy_label_fields.json，只许减不许加。
    from render_story_info_band import (  # noqa: PLC0415
        story_corner_label_problems,
        story_label_field_problems,
        story_label_result_problems,
    )
    corner_bad = story_corner_label_problems(spec) + story_label_field_problems(spec)
    # 2026-10-28：比分字卡照抄来源赛果（赢家在前），闸按 people 顺序翻转比对。
    # 已发、没写 result 的在 data/legacy_label_result.json，只许减不许加。
    score_bad = story_label_result_problems(spec)
    if score_bad:
        raise ReelError("比分字卡和来源赛果对不上：\n  " + "\n  ".join(score_bad))
    if corner_bad:
        raise ReelError(
            "屏幕贴图必须是右上角、右缘品牌绿短轨、文字右对齐，"
            "并写齐 topic、date、place、people，外加 score 或 event"
            "（render_story_info_band 的默认 corner 版式）。\n  "
            + "\n  ".join(corner_bad))
    unknown = sorted({s.source for s in segments} - set(sources))
    if unknown:
        raise ReelError(
            f"这些段引用了不存在的源：{unknown}；spec 里声明的是 {sorted(sources)}")
    both = [i + 1 for i, s in enumerate(segments) if s.narration and s.quote]
    if both:
        raise ReelError(
            f"第 {both} 段同时写了 narration 和 quote。\n"
            "两者是互斥的：quote 那一段要让当事人自己说，配上旁白就是"
            "**两个人同时开口**，而且闪避会把原声压下去——他的话就没了。\n"
            "要么把这句话改写成旁白（narration，我们替他讲），"
            "要么只留 quote（原声 + 中文字幕）。")
    return segments


# 这一级上「拿掉下划线正好是个真字段」的键名。判据不靠人维护这张表：
# `test_真字段表要盖住每条spec里出现过的字段` 拿 `specs/reels/*.json` 里实际
# 出现过的字段名去对，少一个就红。
_REAL_FIELDS: dict[str, tuple[str, ...]] = {
    "spec": ("archival", "conform", "source_crop", "cover", "crop_y", "crop_zoom", "cx", "date", "title",
             "layout", "column", "mode", "thesis", "question", "mixed_fps", "primary", "stat_card", "stat_card_full_canvas", "revision_of",
             "music", "outro", "push", "rate", "scorebox", "scoreboard_profile", "source_scorebox", "segments",
             "silent_source",
             "slug", "source_audio", "source_fallbacks", "source_url",
             "original_audio_mode", "owner_approval", "audio_effects_review", "preserve_source_audio", "track",
             "source_quality_exceptions", "sources", "stats",
             "subtitle_scrim", "subtitle_top", "title_card_handle_bottom", "topbar", "topbar_by_source", "tts_backend", "voice",
             "editorial", "narration_audio_recipe", "scene_edl_recipe", "scoreboard_profile"),
    "cover": ("approved_image", "event_badge", "eyebrow", "hook", "hook_accent", "hook_accent_color", "hook_align", "layout", "matchup", "meta",
              "narration", "portrait", "portrait_above", "result", "round",
              "score", "scoreboard", "scrim", "split", "story_kind", "sub", "subject",
              "tier", "topic", "versus", "winner"),
    "segment": ("audio_tail", "bed", "contain_keep", "crosses_cut", "crop_zoom", "cx", "cx_face", "end", "fill_y", "fit", "frame", "gain_db", "image", "image_kind",
                "inset", "mute", "narration", "point_end_ok", "quote", "score_inset",
                "score_inset_windows", "score_inset_y", "scorebox",
                "seconds", "source", "speed", "square_pan", "start", "stat_card", "title_card", "transition_card", "title_card_story_label",
                "kind", "kicker", "track", "transition", "voice", "subtitle_bottom", "subtitle_bottom_windows", "visual_image", "trim_top", "visual_end"),
}



def _validate_story_stat_card_declaration(spec: dict) -> None:
    """A story may explicitly declare it contains no statistics card.

    Root ``stat_card: false`` is an assertion, not the segment-card switch.
    Reject contradictory content and unsupported true values rather than
    silently accepting a setting that does nothing.
    """
    if "stat_card" not in spec:
        return
    column = spec.get("column") or (spec.get("cover") or {}).get("eyebrow")
    if spec["stat_card"] is not False or column != "网球有故事":
        raise ReelError("顶层 stat_card 仅接受网球有故事的 false 声明；统计卡请在 segments 中配置")
    if spec.get("stats") or any(row.get("stat_card") for row in spec.get("segments") or []):
        raise ReelError("stat_card:false 声明不含统计卡，不能同时提供 stats 或统计卡段")


def _reject_underscored_fields(spec: dict) -> None:
    """`_push` 这种键等于没写——而它整整对了一个月都没人发现。

    `push_meta` 读的是 `push`；仓库里 `_` 开头一律是写给下一个人的注解
    （`_why` / `_source` / `_match`）。写成 `_push` 之后整块**静静地不生效**，
    标题退回「对阵 + 比分」——而那一句看起来完全正常，复制页、微信标题、
    守卫测试全绿。是后来换成单人封面、退路一空，标题当场变成
    `8.2 赛场之上 | ` 才把它抖出来：**这个 bug 只有在另一件不相干的事改变了
    退路的时候才现形。**

    ⚠️ 判据要窄。`_inset` 在 `hewitt-washington` 第 3 段是**真的注解**——
    它就贴在真的 `inset` 旁边，写的是「为什么把角标压在左上角」。所以只认
    **值是一个结构（dict）**的那种：注解是写给人看的话（字符串或字符串列表），
    一个 `_` 开头、值却是个对象、拿掉下划线又正好是真字段的键，几乎一定是
    手滑。反过来验过：`_inset` 那条字符串注解不许被判红。
    """
    def check(where: str, level: str, obj: dict) -> None:
        for key, value in obj.items():
            if not key.startswith("_") or not isinstance(value, dict):
                continue
            if key.lstrip("_") in _REAL_FIELDS[level]:
                raise ReelError(
                    f"{where} 里的 `{key}` 拿掉下划线正好是真字段 "
                    f"`{key.lstrip('_')}`，而 `_` 开头的一律当注解**读都不读**"
                    f"——这一块现在是静静地不生效。\n"
                    f"要它生效就改名叫 `{key.lstrip('_')}`；"
                    f"确实只是注解，就把值写成一句话（字符串），别写成对象。")

    check("spec 顶层", "spec", spec)
    check("cover", "cover", spec.get("cover") or {})
    for index, seg in enumerate(spec.get("segments") or ()):
        if isinstance(seg, dict):
            check(f"第 {index + 1} 段", "segment", seg)


# 顶层写过 `voice` / `rate` 的三条 spec。**只许减不许加**，而这句话在
# `tests/test_reel_editorial_contract.py` 里是**判据不是注释**，三头都钉：
# 名字必须真的是一条 spec、那个死键必须真的还在、而且它必须是封口日之前的
# **存量**（拿 `git ls-files output/*/reel/<slug>/render.json` 的日期算）。
# 少最后一头的话，下一个人新写一条 spec、顶层照旧写 `voice`、再把名字加进
# 这张表，就把这道闸对它整个关掉了——而前两头全绿。
#
# ⏰ **清掉一条只要删一行 JSON，不用重渲**（这两个键一个字节都不进成片）。
# 删完把名字从这儿一起删掉，自检会提醒你。这次没顺手删是因为这三个 spec
# 文件不在这次改动的范围里。
_DEAD_TOP_VOICE_LEGACY = frozenset({
    "eala-story",                 # 写着云希，成品 narration_voice 是**云见**
    "lina-cincinnati-2012",       # 写着云希，成品是云希
    "rybakina-gauff-toronto-sf",  # 写着云见，成品是云见
})

#: 顶层这两个键**没有任何代码读**——真音色/语速来自 `--voice` / `--rate`
#: （工作流输入，默认云见 `+6%`）。
_DEAD_TOP_VOICE_KEYS = ("voice", "rate")


def _reject_dead_voice_keys(spec: dict) -> None:
    """顶层 `voice` / `rate` 是死键：写了等于没写，而且不吭声。

    ⚠️ **2026-08-14 量出来的证据，同一个键、同一天、两把嗓子：**

        specs/reels/eala-story.json            "voice": "zh-CN-YunxiNeural"
          → output/2026-08-13/…/render.json     narration_voice: **Yunjian**
        specs/reels/lina-cincinnati-2012.json  "voice": "zh-CN-YunxiNeural"
          → output/2026-08-13/…/render.json     narration_voice: **Yunxi**

    `_seg_voice` 只在**段级**读 `voice`（而且要求值是 dict）；顶层这个
    全文件零读取。真音色来自 `--voice`，谁传谁说了算。这和 `_push` vs `push`
    是同一个形状（CLAUDE.md 里那条：键写错、退路刚好给出对的答案、整整一个月
    没出声），所以处置也照那条来——**出声**。

    **为什么选「报错」而不是「让 `load_spec` 真去读它」**（两条路都说得通，
    这是选择的理由，别再重新论证一遍）：

    1. **这个键连「记录用了什么」都做不到。** 上面两条写着同一个值，成品却是
       两把嗓子。读它，等于把一条**错的记录**升级成一条**错的指令**。
    2. **已发的片子不重渲**（微信那条消息收不回来）。真去读它，`eala-story`
       的 spec 就会永久声称这条片子是云希配的，而成品是云见——**把一个不吭声
       的死键换成一句会被人当真的假话**，比现在更坏。
    3. **音色是这条线的属性，不是这条片子的属性。** 账号定的就是云见一把嗓子
       （`match-reel.yml` 那句注释：「定下来的是云见——体育解说那把嗓子」）。
       做成 per-spec 字段等于给「每条片子换个人说话」开一个入口；而真正需要的
       逐段调整已经有 `segments[].voice`（带 `_why` 认领）了。
    4. **出处只有一个**：`--voice` / `--rate`。要记「这条片子真用了什么」，
       `render.json` 的 `narration_voice` / `narration_rate` 已经在记，
       而且记的是**真跑出来的那个**——查产物，不查信号。
    """
    slug = str(spec.get("slug", "")).strip()
    dead = [key for key in _DEAD_TOP_VOICE_KEYS if key in spec]
    if not dead or slug in _DEAD_TOP_VOICE_LEGACY:
        return
    raise ReelError(
        f"spec 顶层的 {dead} 没有任何代码读——写了等于没写，而且不吭声。\n"
        "真音色/语速来自 `--voice` / `--rate`（工作流输入，默认云见 `+6%`）。\n"
        "实测：`eala-story` 和 `lina-cincinnati-2012` 顶层都写着云希，成品一条"
        "是云见、一条是云希——**同一个键，两把嗓子**。\n"
        "  · 要这条片子的某一段换语速/音高 → 写 `segments[].voice`"
        "（带 `_why` 认领）\n"
        "  · 要换整条片子的嗓子 → 传 `--voice`；这条片子真用了什么，"
        "`render.json` 的 `narration_voice` 会照实记\n"
        "  · 只是想留个注解 → 改名叫 `_voice` 并把值写成一句话"
        "（`_` 开头一律当注解，读都不读）")


def enforce_spec_wording(spec: dict, spec_path: Path) -> None:
    """会发出去的措辞判据，单一出处在 tools/spec_wording.py。

    ⚠️ 故意**不并进 validate_spec**：它要 slug（查豁免表）和小红书正文，
    而 validate_spec 的一批调用方（preview 工具、benchmark）只有裸 spec；
    改签名把它们全牵动。promote_reel_draft 那头自己调 check_spec_wording。
    """
    from reel_facts import decider_set_problem  # noqa: PLC0415
    from spec_wording import check_spec_wording  # noqa: PLC0415

    xhs = spec_path.with_suffix(".xhs.txt")
    xhs_text = xhs.read_text(encoding="utf-8") if xhs.is_file() else None
    problems = check_spec_wording(spec, spec_path.stem, xhs_text)
    if problems:
        raise ReelError("会发出去的措辞不合规矩：\n  - " + "\n  - ".join(problems))
    # ⚠️ 「决胜盘」这一条判据要**结构化的东西**（赛事、巡回赛、盘数），
    # 不是一个正则，所以它没进 spec_wording 那张表；但它和上面那批同样是
    # 「只读 spec 就能判 ＋ 要小红书正文」，所以坐同一个座位。
    decider = decider_set_problem(spec, [xhs_text] if xhs_text else [])
    if decider:
        raise ReelError(decider)
    # ⭐ 正文第一句不许把标题再说一遍（账号所有者 2026-09-25）。手写 spec 硬拦；
    # 自动转正的只报不拦（那一头没人改文案，做硬会把自动链卡成「今天没有候选」）。
    from spec_wording import title_echo_problem  # noqa: PLC0415
    echo = title_echo_problem(spec, spec_path.stem, xhs_text)
    if echo:
        if (spec.get("_production") or {}).get("status") == "ready_for_render":
            print(f"    [文案] ⚠️ {echo}")
        else:
            raise ReelError(echo)
    # 小红书正文那一面的口味闸（markdown、赛点同义反复；转述来的那条只报）：validate_spec
    # 拿不到 `.xhs.txt`，所以坐这个座位。判据在 tools/taste_gates_extra.py。
    from taste_gates_extra import xhs_taste_extra  # noqa: PLC0415
    taste_hard, taste_soft = xhs_taste_extra(spec, xhs_text)
    for note in taste_soft:
        print(f"    [口味] ⚠️ {note}")
    if taste_hard:
        raise ReelError("小红书正文不合规矩：\n  - " + "\n  - ".join(taste_hard))


def _normalize_stat_card_segments(spec: dict) -> None:
    """`{"stat_card": true}` 段就地补上 `image: <stat_card>` 占位符。

    **必须在 load_spec 里做、早于任何读 raw segments 的消费者**：
    `seg_seconds` / `reel_length_verdict` / 多源 source 校验 / 片尾兑现闸 /
    `check_reel_landed` 那份抄的公式，全按 `s.get("image")` 认「整屏证据段」。
    只在 `parse_segments._one` 里换的话，`load_spec` 第一行的片长估算就会去
    读一个不存在的 `end`（2026-09-03 拿 alcaraz-faria 真 spec 跑 --dry-run
    当场 KeyError）。`stat_card` 键留着，`stat_card_in_film` 靠它认领。
    """
    for i, s in enumerate(spec.get("segments") or []):
        if not (isinstance(s, dict) and s.get("stat_card")):
            continue
        if s.get("image") not in (None, "", STAT_CARD_PLACEHOLDER):
            raise ReelError(f"第 {i + 1} 段 stat_card 和 image 二选一——"
                            "数据图就是这一段的图，别再给一张")
        if not spec.get("stats"):
            raise ReelError(
                f"第 {i + 1} 段要把数据统计图剪进片子（stat_card），可这条 spec "
                "没有 `stats` 块。先 `python tools/match_stat_hooks.py <flashscore_id> "
                "--stats-block` 把 stats.a / stats.b 填上（a 跟 cover.matchup[0]）。")
        s["image"] = STAT_CARD_PLACEHOLDER


def _normalize_title_card_segments(spec: dict) -> None:
    """`{"title_card": "一句话", "seconds": N}` 段就地补上 `image: <title_card>{…}`。

    和 `_normalize_stat_card_segments` 同一个位置、同一个理由（raw 消费者全按
    `image` 认整屏段）。narration 缺省就是卡上那句——章节卡不能是一段死寂
    （QC 的数字静音闸 1 秒就红；账号所有者定过「卡要有配音」），要真的只留
    现场声就显式写 `"narration": ""` 并按 image 段的规矩自己担哑场。
    """
    for i, s in enumerate(spec.get("segments") or []):
        if isinstance(s, dict) and "transition_card" in s and not s.get("title_card"):
            raise ReelError(f"第 {i + 1} 段 transition_card 只能用于 title_card")
        if isinstance(s, dict) and "title_card_story_label" in s and not s.get("title_card"):
            raise ReelError(f"第 {i + 1} 段 title_card_story_label 只能用于 title_card 段")
        if not (isinstance(s, dict) and s.get("title_card")):
            continue
        text = str(s["title_card"]).strip()
        if not text:
            raise ReelError(f"第 {i + 1} 段 title_card 是空的——章节卡要有一句话")
        img = s.get("image")
        if img and not str(img).startswith(TITLE_CARD_PREFIX):
            raise ReelError(f"第 {i + 1} 段 title_card 和 image 二选一——"
                            "章节卡就是这一段的图，别再给一张")
        if "title_card_story_label" in s:
            seconds = s.get("seconds")
            if (type(seconds) not in (int, float) or not math.isfinite(seconds)
                    or not 0 < seconds <= STORY_LABEL_LEGACY_MAX_SECONDS):
                raise ReelError(f"第 {i + 1} 段 title_card_story_label 的 seconds 必须是 >0 且 ≤15 秒")
        if not float(s.get("seconds") or 0) > 0:
            raise ReelError(
                f"第 {i + 1} 段（title_card）要写 seconds（>0）：章节卡停多久由你定，"
                "念出来的话 speech_seconds(那句话)+1.2 左右；只闪一下 1.0~1.5")
        # 字数和 render 里现渲卡那一刻（`render_title_card.build`）是**同一个函数**：
        # 原来只在那儿查，runner 下完源片才红（china-open-withdrawals、asiad-2026-men-draw
        # 各白烧一趟）。load_spec 这一步 `--dry-run` 0.2 秒就走到；谁写的 spec 都硬——
        # 超了 render 一定红，「自动 spec 只报」在这儿只是把同一个红推迟三分钟。
        from render_title_card import length_problem  # noqa: PLC0415
        if problem := length_problem(text):
            raise ReelError(f"第 {i + 1} 段 title_card：{problem}")
        if "narration" not in s:
            s["narration"] = text
        card = {"text": text, "kicker": str(s.get("kicker") or "").strip()}
        if "title_card_story_label" in s:
            from render_title_card import story_label_problem  # noqa: PLC0415
            size = (VIDEO_W, BAND_PIC_H) if spec.get("layout") == "band" else (VIDEO_W, VIDEO_H)
            if problem := story_label_problem(s["title_card_story_label"], text=text, size=size):
                raise ReelError(f"第 {i + 1} 段 title_card_story_label：{problem}")
            card["story_label"] = dict(s["title_card_story_label"])
        if "transition_card" in s:
            from tennislive.video.transition_cards import plan as transition_plan
            size = (VIDEO_W, BAND_PIC_H) if spec.get("layout") == "band" else (VIDEO_W, VIDEO_H)
            try:
                prepared = transition_plan(text, s["transition_card"], size=size, kicker=card["kicker"])
            except ValueError as exc:
                raise ReelError(f"第 {i + 1} 段 transition_card：{exc}") from exc
            card["content"] = prepared["content"]
        s["image"] = TITLE_CARD_PREFIX + json.dumps(card, ensure_ascii=False)


def _resolve_manifest_assets(spec: dict) -> None:
    """spec 里写 manifest id 的素材字段，在此统一落盘成本地路径（05 §2）。

    只有建了 `manifests/reels/<slug>.json` 的集才走这条路；没有 manifest
    的集逐字走老路径，不受影响。解析顺序与失败口径都在
    `tools/resolve_assets.py`（缓存按 sha256 命名、验哈希、失败即红）；
    这里只把 AssetError 翻成 ReelError 并点名是哪一集——迁移件的仓内
    老路径已随字节离仓切断，不许静默回退。
    """
    slug = spec.get("slug")
    if not slug:
        return
    manifest_path = (Path(__file__).resolve().parents[1]
                     / "manifests" / "reels" / f"{slug}.json")
    if not manifest_path.is_file():
        return
    try:
        manifest = resolve_assets.load_manifest(manifest_path)
        replaced = resolve_assets.resolve_spec_values(spec, manifest)
    except resolve_assets.AssetError as exc:
        raise ReelError(f"spec {slug} 的温层素材解析失败：{exc}") from exc
    if replaced:
        print(f"[素材] {slug}：{replaced} 处 manifest id 已解析为本地文件")


def load_spec(path: Path) -> dict:
    spec = json.loads(path.read_text(encoding="utf-8"))
    _resolve_manifest_assets(spec)
    for key in ("segments", "cover"):
        if key not in spec:
            raise ReelError(f"spec 缺少 {key}")
    _reject_underscored_fields(spec)
    _reject_dead_voice_keys(spec)
    _validate_story_stat_card_declaration(spec)
    _normalize_stat_card_segments(spec)
    _normalize_title_card_segments(spec)
    if not spec.get("sources") and not spec.get("source_url"):
        raise ReelError("spec 既没有 `sources` 也没有 `source_url`")
    # 多源的 spec：每一段都要说清自己从哪条源片剪。**不给默认值**——猜错了
    # 剪出来是另一场比赛的画面，而且画面本身不会报错，只会静静地对不上旁白。
    names = set(spec.get("sources") or {})
    if names:
        for index, seg in enumerate(spec["segments"]):
            if seg.get("image"):
                continue                  # 整屏证据段不剪源片，没有 source 可声明
            got = seg.get("source")
            if got not in names:
                raise ReelError(
                    f"第 {index} 段的 source 是 {got!r}，不在 sources 里"
                    f"（有 {sorted(names)}）。多源 spec 的每一段都必须显式声明来源。")
    # **只报体积，不拦。** 片长是编辑决定的（账号所有者：「不要砍片长」），
    # 而成片 2026-08-13 起不分体积一律走 Release 附件、不进 git（来路见
    # MEASURED_REEL_KBPS 上面那段注释）——没有第二条路，也就没有分叉可判。
    # **但要出声**：写 spec 那一刻就知道这一版大概多大，明显跳出量级的
    # 能在渲之前被人看见。
    seconds, mib = reel_length_verdict(spec)
    print(f"[片长] {seconds:.1f}s = {int(seconds // 60)} 分 {int(seconds % 60)} 秒，"
          f"按实测 {MEASURED_REEL_KBPS} kb/s 估 {mib:.0f} MiB "
          f"—— 成片一律走 Release 附件，不进 git")
    return spec


def segments_straddling_cuts(
    spec: dict, probes: list[dict],
) -> tuple[list[dict], list[str], list[dict]]:
    """哪几段跨过了源片的场景切点、哪几条源片没查成、哪几段的溶解底料跨了切点。

    **跨切点＝这一段中途换镜头，而换过去的那个镜头里常常是另一个人。**
    郑钦文那条第一版踩了三处，一处都没报错：末屏「你定闹钟吗？」压在对手
    握拳庆祝的近景上（源片 148.2 有切点，窗口取的 144.3–150.0）；「往回爬」
    那句前两秒是对手的背影；巴黎那段「亚洲的第一枚奥运网球单打金牌」整句
    落在维基奇身上。画面和旁白对不上**不会让渲染失败**，只会静静地发出去。

    `probe.json` 里本来就记着 `scene_cuts` 和 `url`，按 url 认源片就能机检——
    挑段仍然要靠眼睛，这一条只负责拦住「窗口中途换了镜头而我没看见」。

    真要跨（两边都是同一个人时），在这一段写 `"crosses_cut": "<为什么>"`
    显式挂账，别默默跨过去。

    第二个返回值是**没查成的源片**：probe 没给全时，前一个返回值会是空的，
    而空的和「全都合格」长得一模一样（CLAUDE.md：空结果先自证是真空）。
    """
    by_url = {p.get("url"): list(p.get("scene_cuts") or []) for p in probes}
    urls = dict(spec.get("sources") or {})
    if not urls:
        urls = {"": spec.get("source_url", "")}
    straddling: list[dict] = []
    tail_cuts: list[dict] = []
    unchecked = sorted(
        name for name, url in urls.items() if url not in by_url)
    last = len(spec["segments"]) - 1
    for index, seg in enumerate(spec["segments"]):
        if seg.get("image"):
            continue                      # 整屏证据段没有源片窗口
        name = seg.get("source", "")
        url = urls.get(name)
        if url not in by_url or seg.get("crosses_cut"):
            continue
        # **溶解的底料也要查，但它和「段中途换镜头」不是一回事，别混成一档。**
        # 除末段外，每一段还要多切 `SEG_FADE` 秒当下一个接缝的底
        # （见 `dissolve_filtergraph`）。那几秒跨了切点，溶解里会**多叠进一个
        # 镜头**——而它是半透明、只有一两帧，和「整句旁白压在另一个人身上」
        # 差着量级。
        #
        # 分开报是因为**合成一档会把强的那条判据弄钝**：段体跨切点的出路是
        # 写 `crosses_cut` 认领，而尾巴跨切点在实拍素材上很常见（窗口本来就
        # 该切在源片自己的镜头边界上，于是切点就落在末尾一两帧之后）。
        # 一档的话，人会为了压掉尾巴那条噪音去写 `crosses_cut`，顺手把段体
        # 那条真检查一起关掉。
        inside = [c for c in by_url[url] if seg["start"] < c < seg["end"]]
        if inside:
            # 无旁白的冷开场段、只有 `quote` 的原声段都没有 `narration` 键——
            # 诊断报告要能报出这两类段，不能因为缺一个键就整个崩掉。
            label = seg.get("narration") \
                or _quote_text(seg.get("quote") or []) \
                or "（无旁白）"
            straddling.append({
                "index": index, "source": name,
                "start": seg["start"], "end": seg["end"],
                "cuts": inside, "narration": label,
            })
        elif index != last:
            ghost = [c for c in by_url[url]
                     if seg["end"] <= c < seg["end"] + SEG_FADE]
            if ghost:
                tail_cuts.append({
                    "index": index, "source": name, "end": seg["end"],
                    "cuts": ghost,
                    # 切点落在溶解的哪个位置：越靠后，叠进来的那一层越淡
                    "opacity": max(0.0, 1 - (min(ghost) - seg["end"]) / SEG_FADE),
                })
    return straddling, unchecked, tail_cuts


# ⚠️ 这儿原来有一个 `resolve_sources(spec, outdir)`：自己读 `spec["source_url"]`
# 然后挨个 `download()`。它是 2026-08-01 加多源支持时写的，`render()` 后来把这段
# 内联重写成了走 `spec_sources(spec)` 的版本，**却没把它删掉**——从那以后它零调用方。
#
# 2026-08-14 删掉，不是为了省那 17 行，是因为**它绕过了签名源那道闸**：
# `_reject_signed_source_urls` 收在 `spec_sources()` 里，而这个函数不走它，
# 直接把 spec 里那串 URL 交给 `download()`。也就是说哪天有人复活它（名字看着
# 正是"把源片下下来"该调的那个），那道禁令对这条路就是哑的。
#
# **死代码不吭声，而它绕过的那道闸也不吭声——两个不吭声叠在一起就是一个陷阱。**
# 判据 `test_下载源片一律走spec_sources` 从此自己推导：这个文件里凡是既碰
# spec 的源片字段、又调 `download()` 的函数，都必须经过 `spec_sources()`。


# 跟踪裁切 -----------------------------------------------------------------
TRACK_FPS = 5.0        # 抽帧频率：够跟上回合，又不至于让镜头抖
TRACK_SMOOTH = 13      # 平滑窗口（帧），越大越像摇臂
TRACK_MAX_SPEED = 150  # 每秒最多摇多少像素，防止镜头追着球甩
# **不出画就不摇。** 窗口只有 810 宽（源片的 42%），原来是 40px 死区跟着质心走，
# 等于一直在摇——而源片是 25 fps，一横摇，画面里本该静止的底线、球网、广告板、
# 看台全跟着滑，25 fps 下滑动的静止物最容易看出一格一格。窗口不动时只有人和球在动，
# 眼睛对这个宽容得多。所以改成**边缘触发**：回合中心在窗口中间这一段里随便晃都不动，
# 只有要顶出去了才补那一截，补完继续钉住。
TRACK_SLACK = 0.62     # 目标可以离窗口中心多远（占半宽），超了才动


def track_run(source: Path, start: float, end: float, source_w: int,
              *, quiet: bool = False) -> list[tuple[float, float]]:
    """按运动质心给出 [start, end) 这一整段镜头的裁切中心轨迹。

    返回的是**源片绝对秒 + 中心 x（浮点）**的粗轨迹（5 Hz），交给
    `sample_track` 去按段重采样。之所以分成两步：spec 里相邻的两段常常在源片里
    是**同一个没剪断的镜头**（66.0–74.2 接 74.2–79.28），一段一段各跟各的，
    交界处窗口会瞬间横移——实测跳了 222 / 448 / 399 像素，画面内容一模一样、
    位置突然平移一大截，看着就是"转场卡了一下"。整条镜头跟一次再切开，
    交界处才是连续的。

    网球转播的主机位是固定的：动的是球和两个人，静的是看台、场地线、广告板。
    所以**相邻帧差分的加权质心**天然落在回合上，不需要任何模型。

    三层处理缺一不可，少哪层都会晕：
      平滑   —— 质心逐帧跳，直接用就是抽搐
      死区   —— 球在画面中间小幅来回时不该动镜头
      限速   —— 镜头要像摇臂一样慢慢摇，不能追着球甩

    抽帧是**顺序解码 + 按帧号挑**，只在段首寻址一次。原来每个采样点都
    `cap.set(CAP_PROP_POS_MSEC)` 随机寻址，等于每次都回到关键帧重新解一遍：
    实测 55 帧要 9.12s，顺序解码 0.81s，**快十一倍**。跳过的帧照样要解码，
    但解码一帧比重新寻址一次便宜得多。
    """
    import cv2
    import numpy as np

    cap = cv2.VideoCapture(str(source))
    src_fps = cap.get(cv2.CAP_PROP_FPS) or 30.0
    every = max(1, int(round(src_fps / TRACK_FPS)))   # 每隔几帧取一个样
    step = every / src_fps                            # 样点之间的真实间隔
    half = CROP_W / 2
    lo, hi = half, source_w - half

    # 寻址一次到段首，之后一路 grab()/retrieve()：grab 只解码不转格式，
    # 跳过的帧走 grab，要用的帧才 retrieve。
    cap.set(cv2.CAP_PROP_POS_MSEC, start * 1000.0)
    want = int(math.ceil((end - start) / step))

    prev = None
    raw: list[tuple[float, float]] = []
    for index in range(want):
        if index:
            for _ in range(every - 1):
                if not cap.grab():
                    break
        ok, frame = cap.read()
        if not ok:
            break
        t = start + index * step          # 绝对秒：切段的时候要按它对齐
        small = cv2.cvtColor(cv2.resize(frame, (480, 270)), cv2.COLOR_BGR2GRAY)
        if prev is not None:
            diff = cv2.absdiff(small, prev)
            _, mask = cv2.threshold(diff, 12, 255, cv2.THRESH_BINARY)
            col = mask.sum(axis=0).astype(np.float64)
            if col.sum() > 0:
                cx = float((col * np.arange(col.size)).sum() / col.sum())
                raw.append((t, cx / col.size * source_w))
        prev = small
    cap.release()

    if not raw:
        # 没抽到运动就退回固定中心——但要说出来，别让「没跟踪」和「跟踪了但没动」
        # 长得一样
        print(f"    [track] {start:.1f}–{end:.1f}s 没检出运动，退回 spec 里的 cx")
        return []

    xs = np.array([x for _, x in raw])
    kernel = np.ones(min(TRACK_SMOOTH, len(xs))) / min(TRACK_SMOOTH, len(xs))
    xs = np.convolve(xs, kernel, mode="same")

    coarse: list[tuple[float, float]] = []
    cur = float(np.clip(xs[0], lo, hi))
    slack = CROP_W / 2 * TRACK_SLACK       # 目标在这个范围内晃，窗口不动
    limit = TRACK_MAX_SPEED * step
    moved = 0
    for (t_abs, _), target in zip(raw, xs):
        target = float(np.clip(target, lo, hi))
        off = target - cur
        if abs(off) > slack:
            # 只补超出的那一截，补完目标正好回到边界上——不是把它拉回正中，
            # 那样每次都要多摇 slack 那么多，等于又变成一直在跟
            want = off - math.copysign(slack, off)
            cur = float(np.clip(cur + max(-limit, min(limit, want)), lo, hi))
            moved += 1
        coarse.append((t_abs, cur))
    if not quiet:
        span = max(x for _, x in coarse) - min(x for _, x in coarse)
        print(f"    [track] {start:.1f}–{end:.1f}s：{moved}/{len(coarse)} 个采样点需要摇，"
              f"总横移 {span:.0f}px")
    return coarse


def sample_track(coarse: list[tuple[float, float]],
                 seg: "Segment") -> list[tuple[float, int]]:
    """把整条镜头的粗轨迹按这一段重采样成 [(段内秒, 裁切左边界)]。

    **重采样到每一帧**。抽帧是 5 Hz，成片是二三十 fps——直接把 5 Hz 的命令发给
    sendcmd，x 就每 200 毫秒跳一次、一跳最多 TRACK_MAX_SPEED*step 像素，
    看上去就是一格一格的台阶，摇得越快越明显。中间线性插值补齐，
    镜头才是连续地摇。多出来的命令行数无所谓（67 秒约两千行）。
    """
    import numpy as np

    if not coarse:
        return []
    half = CROP_W / 2
    ct = np.array([t for t, _ in coarse])
    cx_arr = np.array([x for _, x in coarse])
    # ⚠️ 采样窗口是**源片**的 `end - start`，不是 `seg.length`：sendcmd 排在
    # setpts 之前，命令时刻走的是源片时间。慢放段拿 `length`（成片时长）来采
    # 会采过窗口末尾、还发一堆永远不会命中的命令。speed=1 时两者相等。
    frames = np.arange(0.0, seg.end - seg.start, 1.0 / FPS)
    smooth = np.interp(seg.start + frames, ct, cx_arr)   # 按绝对秒取值
    return [(round(float(t), 3), int(round(float(x) - half)))
            for t, x in zip(frames, smooth)]


def track_shots(sources: dict[str, Path], segments: list["Segment"],
                source_w: int) -> dict[int, list[tuple[float, int]]]:
    """把在源片里连着的段合成一个镜头跟一次，再切回各段。

    「连着」的判据是**上一段的 end 就是这一段的 start**。spec 里之所以要断开，
    是为了给不同的旁白和不同的画面文字配时间，源片那边并没有剪；镜头一断，
    跟踪就重新起步，交界处窗口瞬移（实测 222 / 448 / 399 px）。

    顺带把不摇的那些段的固定中心也定了：恒定取源片正中。
    """
    runs: list[list[int]] = []
    for index, seg in enumerate(segments):
        # 带式版式一律不摇：那个窗口占源片 67% 宽、主体本来就不容易出画，
        # 而记分条钉在源片左下——窗口一跟着运动质心走，板就被摇出画面，
        # 这套版式存在的理由（板全程在画面里）当场没了。
        trackable = seg.fit != "contain" and seg.track and LAYOUT != "band"
        prev = segments[runs[-1][-1]] if runs else None
        joins = (runs and trackable
                 and abs(seg.start - prev.end) < 1e-3
                 and prev.fit != "contain"
                 and prev.track
                 # **跨源不许合并镜头。** 「连着」的判据是时间码相接，而两条
                 # 源片的时间码会**偶然**相接——那样就把两场比赛的画面当成
                 # 一个连续镜头去跟，跟出来的质心横跨两个机位，毫无意义。
                 # 而且它不吭声：合出来的窗口照样能渲。
                 and prev.source == seg.source)
        if joins:
            runs[-1].append(index)
        elif trackable:
            runs.append([index])

    tracks: dict[int, list[tuple[float, int]]] = {}
    # **裁切窗口恒定取源片正中，向左右两边等量扩到 3:4。** 账号所有者定的。
    #
    # 自动定心走过三版，全删了：
    #
    # 1. 逐段取运动质心的中位数——一段几秒就一两个回合，谁球多中心就偏谁。
    #    实测九段 0.338~0.547，1920 宽里差 400px，而机位从头到尾没动过
    # 2. 池化到全片，稳了，但仍偏离正中（0.455，86px），**而且解释不了**：
    #    转播主机位本来就对着球场架，正中才是最合理的先验，质心只是个弱代理
    # 3. 按白线剖面找球场对称轴——合成画面误差 0.001，真实素材上 108 张源片帧
    #    估出来的轴从 0.0 散到 0.85（机位一偏离中轴，球场在画面里就不再对称，
    #    "找对称轴"找的不是球场中轴）
    #
    # 3:4 之后窗口占源片 41.3% 宽（9:16 时只有 32%），对中的余量本来就宽裕。
    # **可预期比「聪明」要紧**：读者的直觉就是等比裁切，行为得对得上。
    # 个别段要另定，spec 里显式给 `cx`——那是人看着缩略图墙定的，说了算。
    # ⚠️ **摇的段也要填 `cx`。** 这里原来写着 `not s.track`——只给不摇的段填，
    # 于是 `track: true` 的段 `cx` 留着 `None`，而 `cut_segment` **无条件先算**
    # 一个兜底的 `x = seg.cx * source_w - CROP_W/2`，当场
    # `TypeError: unsupported operand type(s) for *: 'NoneType' and 'int'`
    # （run 30877075310，分段编码到第 11 段才炸，前面十段全白编）。
    #
    # **存量九条 spec 一条都没用过 `track`**，所以这条路从「自动定心改成固定
    # 中心」那天起就是坏的，一直没人踩到——又一次「写了不等于跑过」：
    # 那次改动只保证了它走的那条路，另一条路的前提被顺手拿掉了。
    #
    # 摇的段有 `path` 时用不上这个值；**拿不到 path 时它就是兜底**，见下面。
    fixed = [s for s in segments if s.fit != "contain" and s.cx is None]
    for seg in fixed:
        seg.cx = 0.5
    still = [s for s in fixed if not s.track]
    if still:
        print(f"    [fixed] {len(still)} 段不摇，窗口取源片正中 cx=0.500")
    for members in runs:
        start = segments[members[0]].start
        end = segments[members[-1]].end
        with stage("跟踪抽帧"):
            # 同一条 run 里的段来自同一条源（跨源不合并，见上面 joins 的判据）
            coarse = track_run(sources[segments[members[0]].source],
                               start, end, source_w)
        if len(members) > 1:
            print(f"    [track] 上面这条是 {len(members)} 段连着的同一个镜头")
        for index in members:
            tracks[index] = sample_track(coarse, segments[index])
    return tracks


CARRY_OUT_SECS = 0.5


def _story_inset_show_after(ins: dict) -> float:
    """Optional clip-relative delay, only for the independently timed story label."""
    if "show_after" not in ins:
        return 0.
    value = ins["show_after"]
    if (str(ins.get("kind", "")) != "story_text"
            or type(value) not in (int, float)
            or not math.isfinite(value) or value < 0):
        raise ReelError("inset.show_after 只用于story_text，须为有限且>=0的秒数")
    return float(value)


def _story_inset_top_pad(ins: dict) -> float | None:
    """Explicit story-label top margin, measured in canvas-width units like pad.

    This per-inset placement can use the free space to the right of a brand
    mark without changing the legacy full-width clearance for other labels.
    """
    if "top_pad" not in ins:
        return None
    value = ins["top_pad"]
    if (str(ins.get("kind", "")) != "story_text"
            or str(ins.get("corner", "tl")) != "tr"
            or type(value) not in (int, float)
            or not math.isfinite(value)
            or not STORY_LABEL_PAD <= value <= .15):
        raise ReelError(
            "inset.top_pad 只用于story_text右上角tr，须为有限数值0.043~0.15")
    return float(value)


def _inset_box(ins: dict) -> tuple[int, int, int]:
    """角标的 (宽, 边距, 顶边 y)，都按成片像素。`_overlay_chain` 和垫底那一步共用。"""
    top_pad = _story_inset_top_pad(ins)
    width = int(round(float(ins.get("width", 0.34)) * VIDEO_W)) // 2 * 2
    pad = int(round(float(ins.get("pad", 0.043)) * VIDEO_W))
    corner = str(ins.get("corner", "tl"))
    # 带式版式下角标要贴**画面带**的四角，不是画布的四角：画布顶角是顶栏的带、
    # 底角是字幕的带，贴上去就压在顶栏/字幕上。纵向边距各加一条带的高度。
    top_off = BAND_TOP if LAYOUT == "band" else 0
    y_top = top_off + pad
    if top_pad is not None:
        y_top = top_off + int(round(top_pad * VIDEO_W))
    elif _INSET_TOP_CLEAR_Y and corner in ("tl", "tr"):
        # 让开常驻角标（见 `_INSET_TOP_CLEAR_Y`）。只往下推，不往上拉：
        # 合同的 pad 本来就比角标低的（没有的事）照旧。
        y_top = max(y_top, _INSET_TOP_CLEAR_Y)
    return width, pad, y_top


def _overlay_chain(base: str, ins: dict) -> str:
    """把角标压上去。没有角标时只是把 `[base]` 改名成 `[vout]`。

    **位置和边距都按画幅算，不写死像素。** 角标宽度给的是占画幅宽的比例，
    1080 宽下 0.34 → 367px；边距 4.3% → 46px。改画幅时两个数一起跟着走。

    ⚠️ 角标要**避开字幕那一条**。字幕上锚在 y=1284（卡底往上 156px），
    所以底部两角实际只剩到 1284 为止——贴 `bl`/`br` 时自己算清楚，
    默认给 `tl`：这条线的成片顶部没有常驻角标，那儿是空的。
    """
    if not ins:
        return base.replace("[base]", "[vout]")
    width, pad, y_top = _inset_box(ins)
    corner = str(ins.get("corner", "tl"))
    x = f"{pad}" if corner in ("tl", "bl") else f"W-w-{pad}"
    bot_off = (VIDEO_H - BAND_TOP - BAND_PIC_H) if LAYOUT == "band" else 0
    y = f"{y_top}" if corner in ("tl", "tr") else f"H-h-{bot_off + pad}"
    # **入场动效默认开**（`"animate": false` 关）：0.45s 淡入 + 36px 上浮。
    # 来路：抖音七批诊断里六批点名「动态文字/卡片要有动感」，这是其中唯一
    # 纯机械可加的一档。克制版——不做「跳出来」，和一屏一个强调色同一个审美。
    # 静态图要先 loop 成连续流 fade 才有帧可淡；scale 放 loop 前面，
    # 缩一次再复制帧比每帧都缩便宜。
    story_label = str(ins.get("kind", "")) == "story_text"
    show_after = _story_inset_show_after(ins)
    default_hold = STORY_LABEL_MAX_SECONDS if story_label else 0
    show_for = float(ins.get("show_for", default_hold) or default_hold)
    if story_label:
        show_for = min(show_for, STORY_LABEL_MAX_SECONDS)
    # The encoder bounds every segment by seg.length; do not pad a short clip.
    # An explicit overlay limit also applies when animation is disabled.
    limit = f":enable='lt(t,{show_for:.3f})'" if story_label else ""
    if show_after:
        limit = f":enable='gte(t,{show_after:.3f})*lt(t,{show_after + show_for:.3f})'"
    if ins.get("animate", True) is False:
        return (f"{base};[1:v]scale={width}:-2[ins];"
                f"[base][ins]overlay={x}:{y}{limit}[vout]")
    # `motion: editorial` is the story-information typography system: a
    # 0.28-second, 14px lift.  Beat/stat stickers keep the more visible legacy
    # motion.  Do not silently make every old inset adopt the new personality.
    editorial = str(ins.get("motion", "")) == "editorial"
    d = EDITORIAL_IN_SECS if editorial else INSET_IN_SECS
    rise = EDITORIAL_RISE_PX if editorial else INSET_RISE_PX
    # `carry`：同一张角标跨几个硬切镜头连着挂（账号所有者 2026-10-19：「角标
    # 停留时间要更长，至少八秒左右，柔和淡入淡出」，而单个镜头只有 1.5~4 秒）。
    # start＝只淡入、挂到段尾；mid＝不淡入不淡出；end＝不淡入、show_for 处淡出。
    # 位置、宽度一致，切点上角标纹丝不动，只有第一镜淡入、最后一镜淡出。
    carry = "" if story_label else str(ins.get("carry", "") or "")
    if carry in ("mid", "end"):
        fade_out = ""
        if carry == "end" and show_for > 0.5:
            out_d = CARRY_OUT_SECS
            fade_out = f",fade=t=out:st={show_for - out_d:.3f}:d={out_d:.3f}:alpha=1"
        return (f"{base};[1:v]scale={width}:-2,loop=loop=-1:size=1,format=rgba"
                f"{fade_out or ',null'}[ins];"
                f"[base][ins]overlay={x}:{y}{limit}[vout]")
    if carry == "start":
        d = max(d, CARRY_OUT_SECS)
    fade_out = ""
    if show_for > d and carry != "start":
        out_d = min(0.35, max(0.15, show_for - d))
        fade_out = f",fade=t=out:st={show_after + show_for - out_d:.3f}:d={out_d:.3f}:alpha=1"
    y_expr = f"'if(lt(t,{d}),{y}+{rise}*pow(1-t/{d},2),{y})'"
    if show_after:
        y_expr = (f"'if(lt(t,{show_after + d:.3f}),"
                  f"{y}+{rise}*pow(1-(t-{show_after:.3f})/{d},2),{y})'")
    fade_in_start = f"{show_after:.3f}" if show_after else "0"
    return (f"{base};[1:v]scale={width}:-2,loop=loop=-1:size=1,format=rgba,"
            f"fade=t=in:st={fade_in_start}:d={d}:alpha=1{fade_out}[ins];"
            f"[base][ins]overlay={x}:{y_expr}{limit}[vout]")


from tennislive.design_tokens import DARK as _EVIDENCE_TOKENS

# Evidence pages follow the current shared dark-blue palette, like title cards.
EVIDENCE_BG = tuple(bytes.fromhex(_EVIDENCE_TOKENS["background"].lstrip("#")))


def _band_bg_rgb() -> tuple[int, int, int]:
    """`BAND_BG`（ffmpeg 的 `0xRRGGBB` 写法）→ PIL 的 RGB 三元组，一个出处。"""
    v = int(BAND_BG.replace("0x", ""), 16)
    return ((v >> 16) & 0xFF, (v >> 8) & 0xFF, v & 0xFF)


def still_canvas_for_layout(card, Image, *, full_bleed: bool = False,
                            full_canvas: bool = False):
    """整屏证据段的底板：卡缩进**这个版式的画面区**居中，返回 (canvas, 卡的落位框)。

    `full_bleed=True`（章节卡，`Segment.full_bleed`）：这张图自己就是按画面区
    设计的整幅页，缩回画面区尺寸原样铺满、不居中。卡的长宽比必须和画面区一致
    （章节卡本来就按 `(VIDEO_W, region_h)` 渲，只是 2× DPR），不一致当场红——
    一张被拉变形的设计页比一张缩过的还糟。

    全出血：画面区就是整幅 1080×1440，品牌深蓝底。
    带式：画面区只有 `BAND_TOP` 起那 1080×960 的带——顶带给顶栏、底带给字幕，
    卡不许伸进去（伸进去就压在顶栏底下 / 被字幕盖住）；底色用 `BAND_BG`，
    和 `_band_scale_pad` 给源片段垫的那两条带是同一个色，接缝处不露色差。
    ⚠️ 这一条 2026-09-03 拿 alcaraz-faria（美网、带式）跑 --dry-run 才发现：
    在那之前整屏证据段在带式下**根本过不了闸**（fit 写死 contain 被带式拒掉），
    所以 cut_still_segment 从没在带式上渲过一帧。
    """
    if full_canvas:
        bg = EVIDENCE_BG
        top, region_h = 0, VIDEO_H
        full_bleed = True
    elif LAYOUT == "band":
        bg = _band_bg_rgb()
        top, region_h = BAND_TOP, BAND_PIC_H
    else:
        bg = EVIDENCE_BG
        top, region_h = 0, VIDEO_H
    canvas = Image.new("RGBA", (VIDEO_W, VIDEO_H), (*bg, 255))
    if full_bleed or (card.width, card.height) == (VIDEO_W, region_h):
        # 按画面区尺寸渲出来的**整幅设计页**（章节卡）：铺满，不缩不居中。
        # 0.94×0.88 那个盒子是给照片和数据图留呼吸的；一张自己就是版式的页面
        # 缩 12% 再居中，底色相同看不出边框，**只把它顶上那条 12px 品牌彩条
        # 挪到 y≈87**——正好横穿左上角常驻角标的两行字，底下的 @handle 也
        # 跟着漂进字幕带。2026-09-05 comeback-five-love-down 三张章节卡，
        # 账号所有者「顶部的彩条位置不对」。
        # ⚠️ 第一版只认「尺寸等于画面区」，而 `render_title_card` 出的是 2×
        # （2160×2880）——那个等式在生产里一次都没成立，渲出来的成片彩条照旧
        # 在 y≈87；按 1× 手搓卡验的判据全绿。所以章节卡走显式的 `full_bleed`，
        # 这儿把 2× 缩回画面区尺寸再铺。判据 test_title_card（真渲 + 真切段）。
        if abs(card.width * region_h - card.height * VIDEO_W) > 0.01 * card.width * region_h:
            raise ReelError(
                f"整幅设计页的长宽比 {card.width}×{card.height} 和画面区 "
                f"{VIDEO_W}×{region_h} 不一致——铺满会拉变形；章节卡要按画面区尺寸渲")
        page = (card if (card.width, card.height) == (VIDEO_W, region_h)
                else card.resize((VIDEO_W, region_h), Image.LANCZOS))
        canvas.paste(page, (0, top), page)
        return canvas, (0, top, VIDEO_W, top + region_h)
    max_w, max_h = int(VIDEO_W * 0.94), int(region_h * 0.88)
    scale = min(max_w / card.width, max_h / card.height)
    fitted = card.resize((max(2, int(card.width * scale)),
                          max(2, int(card.height * scale))),
                         Image.LANCZOS)
    x = (VIDEO_W - fitted.width) // 2
    y = top + (region_h - fitted.height) // 2
    canvas.paste(fitted, (x, y), fitted)
    return canvas, (x, y, x + fitted.width, y + fitted.height)


def segment_encode_budget(count: int) -> tuple[int, int]:
    """Bound concurrent decoders and x264 pools; each must not claim every CPU."""
    cpus = os.cpu_count() or 1
    if hasattr(os, "sched_getaffinity"):
        try:
            cpus = min(cpus, len(os.sched_getaffinity(0)))
        except OSError:
            pass
    cpus = max(1, cpus)
    workers = max(1, min(count, cpus, 4))
    return workers, max(1, min(4, cpus // workers))


def cut_still_segment(seg: Segment, dest: Path, tail: float = 0.0,
                      *, threads: int | None = None, command_sink=None) -> Path:
    """整屏证据段：深色底 + 卡片居中 → 一段静片。

    合成用 PIL（卡是透明底贴纸，缩到画幅内居中），编码参数和其他分段一致
    （concat 前每段都要同一组参数）。音轨是 anullsrc 占位——旁白在混音那步
    按 adelay 叠上去；`parse_segments` 要求这种段必须有 narration，
    所以「占位静音变成成片死寂」那条路在形状层就被堵住了（窗口自己写，
    seconds 只比旁白长零点几秒）。
    """
    run = globals()["run"] if command_sink is None else command_sink
    if Path(seg.image).suffix.lower() == ".mp4":
        # Shared silent transition movie; narration is mixed on the existing
        # timeline. Preserve its complete window and native dissolve tail.
        thread_args = ["-threads", str(threads)] if threads is not None else []
        # Animated cards must land in the same box as the 2x static cards.
        # A data-card movie is not a full-bleed title page: stretching it to
        # the canvas moves its own heading into the persistent match topbar.
        from PIL import Image  # noqa: PLC0415

        region_h = (VIDEO_H if seg.full_canvas else
                    BAND_PIC_H if LAYOUT == "band" else VIDEO_H)
        canvas, box = still_canvas_for_layout(
            Image.new("RGBA", (VIDEO_W * 2, region_h * 2)), Image,
            full_bleed=seg.full_bleed, full_canvas=seg.full_canvas)
        x, y, right, bottom = box
        color = "0x" + "".join(f"{c:02x}" for c in canvas.getpixel((0, 0))[:3])
        fit = (f"format=rgba,scale={right-x}:{bottom-y}:flags=lanczos,"
               f"pad={VIDEO_W}:{VIDEO_H}:{x}:{y}:color={color},")
        filter_args = ["-filter_threads", str(threads)] if threads is not None else []
        run("ffmpeg", "-y", "-hide_banner", "-loglevel", "error", *filter_args, *thread_args,
            "-i", seg.image, "-f", "lavfi", "-i",
            f"anullsrc=channel_layout=stereo:sample_rate={AUDIO_RATE}",
            "-t", f"{seg.length + tail:.3f}", "-vf",
            f"{fit}fps={FPS_EXPR},setsar=1,tpad=stop_mode=clone:stop_duration={tail + 1:.3f}",
            "-c:v", "libx264", *thread_args, "-preset", PART_PRESET, "-crf", PART_CRF,
            "-pix_fmt", "yuv420p", "-c:a", "aac", "-b:a", "160k", "-ar", AUDIO_RATE,
            "-shortest", str(dest))
        return dest
    from PIL import Image  # noqa: PLC0415

    card = Image.open(seg.image).convert("RGBA")
    canvas, box = still_canvas_for_layout(
        card, Image, full_bleed=seg.full_bleed, full_canvas=seg.full_canvas)
    still = dest.with_suffix(".evidence.png")
    canvas.convert("RGB").save(still)
    thread_args = ["-threads", str(threads)] if threads is not None else []
    filter_args = ["-filter_threads", str(threads)] if threads is not None else []
    with stage(SEGMENT_STAGE):
        run("ffmpeg", "-y", "-hide_banner", "-loglevel", "error",
            *filter_args, *thread_args,
            "-loop", "1", "-i", str(still), "-f", "lavfi",
            "-i", f"anullsrc=channel_layout=stereo:sample_rate={AUDIO_RATE}",
            "-t", f"{seg.length + tail:.3f}",
            "-vf", f"fps={FPS_EXPR},setsar=1",
            "-c:v", "libx264", *thread_args, "-preset", PART_PRESET, "-crf", PART_CRF,
            "-pix_fmt", "yuv420p",
            "-c:a", "aac", "-b:a", "160k", "-ar", AUDIO_RATE,
            "-shortest", str(dest))
    still.unlink(missing_ok=True)
    return dest


def default_margin_v() -> int:
    """字幕上锚的默认值：全出血在画面内老位置（1284），带式锚进底带（1124）。

    spec 的 `subtitle_top` 照旧最大——那是「源片自己烧了记分条要让开」的口子，
    这里只管没写的时候落在哪。
    """
    return BAND_MARGIN_V if LAYOUT == "band" else _REEL_MARGIN_V


def _canvas_fit() -> str:
    """把裁好的窗口铺上画布的那半截滤镜（末尾带逗号）。

    全出血：直接缩满 1080×1440。带式：缩进画面带（1080×960）再用带底色 pad
    出上下两条带——顶带给顶栏、底带给字幕，两样都不再压在画面上。
    **写成一份**是因为 crop 和 track 两条路都要它：写两处必分叉，而分叉的样子
    是「摇的段是全出血、不摇的段是带式」，同一条片子里两种版式。
    """
    if LAYOUT == "band":
        return (f"scale={VIDEO_W}:{BAND_PIC_H}:flags=lanczos,"
                f"pad={VIDEO_W}:{VIDEO_H}:0:{BAND_TOP}:color={BAND_BG},")
    return f"scale={VIDEO_W}:{VIDEO_H}:flags=lanczos,"


_SEEK_SAFE_CACHE: dict[str, Path] = {}
_SEEK_SAFE_LOCK = __import__("threading").Lock()


def _seek_safe_source(source: Path) -> Path:
    """编码输入先流拷贝 remux 成单 program 工作副本（内容一帧不变）。

    yt-dlp 的 DASH remux 是多 program 容器：BtbN ffmpeg 对它做输入寻址
    （`-ss` 在 `-i` 前）时，个别窗口会晚落数秒——段头画面整段丢失、音轨
    却完好（2026-11-04 wta-finals-slot8-2026 实测：fin@511 丢 5.2s、
    madrid@220.5 丢 5.06s，坏 part 的视频轨 start_time≈5.2、帧数不足，
    拼接在首个坏段处把整条视频流截断）。流拷贝 remux（`-map 0:v:0
    -map 0:a:0 -c copy`）把容器结构归一后，同样的寻址逐帧精确（同窗
    对照实测）。原档不动：字节绑定/审听包认的仍是原档，这里只换编码
    输入。remux 失败就退回原档——归一化不许反而把能编的段编不了。"""
    key = str(source)
    cached = _SEEK_SAFE_CACHE.get(key)
    if cached is not None:
        return cached
    with _SEEK_SAFE_LOCK:
        cached = _SEEK_SAFE_CACHE.get(key)
        if cached is not None:
            return cached
        dest = source.with_name(source.stem + ".seekwork.mp4")
        try:
            if (not dest.is_file()
                    or dest.stat().st_mtime < source.stat().st_mtime):
                tmp = source.with_name(source.stem + ".seekwork.tmp.mp4")
                run("ffmpeg", "-y", "-hide_banner", "-loglevel", "error",
                    "-i", str(source), "-map", "0:v:0", "-map", "0:a:0",
                    "-c", "copy", str(tmp))
                tmp.replace(dest)
        except Exception:
            dest = source
        _SEEK_SAFE_CACHE[key] = dest
        return dest


def cut_segment(source: Path, seg: Segment, dest: Path, source_w: int,
                path: list[tuple[float, int]] | None = None,
                tail: float = 0.0, *, threads: int | None = None, command_sink=None) -> Path:
    """切一段、裁成 3:4、放大到 1080×1440。

    `tail` 是留给**下一个接缝**的溶解料：多切这么几秒源片的自然延续，
    拼接那一步的 `xfade` 正好把它吃掉（见 `dissolve_filtergraph`）。
    所以这一段在成片里占的仍然是 `seg.length`，不是 `seg.length + tail`。
    显式 `audio_tail="silence"` 只保留音轨正文，再按样本数给溶解尾料补零；
    视频仍取源片自然延续，其他段的音轨行为不变。

    `-ss` 放在 `-i` 前面，用默认 accurate_seek 从前一关键帧精确解码到落点。
    """
    run = globals()["run"] if command_sink is None else command_sink
    thread_args = ["-threads", str(threads)] if threads is not None else []
    filter_args = ["-filter_complex_threads", str(threads)] if threads is not None else []
    if seg.visual_image:
        # Source audio is mandatory here; never manufacture a silent placeholder.
        if not _has_audio(source):
            raise ReelError("visual_image requires real original-source audio")
        run("ffmpeg", "-y", "-hide_banner", "-loglevel", "error",
            *filter_args, *thread_args,
            "-loop", "1", "-i", seg.visual_image,
            *thread_args, "-ss", f"{seg.start:.3f}", "-i", str(source),
            "-t", (f"{seg.length + tail:.9f}" if seg.audio_tail == "silence"
                   else f"{seg.length + tail:.3f}"),
            "-filter_complex", f"[0:v]fps={FPS_EXPR},setsar=1[vout];"
            f"[1:a:0]{_seg_audio_chain(seg, tail) or 'anull'}[aout]",
            "-map", "[vout]", "-map", "[aout]",
            "-c:v", "libx264", *thread_args, "-preset", PART_PRESET, "-crf", PART_CRF,
            "-pix_fmt", "yuv420p", "-c:a", "alac" if seg.audio_tail == "silence" else "aac",
            *([] if seg.audio_tail == "silence" else ["-b:a", "160k"]),
            "-ar", AUDIO_RATE,
            *([] if seg.audio_tail == "silence" else ["-shortest"]), str(dest))
        return dest
    from tennislive.video.crop_policy import require_fixed_center
    require_fixed_center({"cx": seg.cx, "track": seg.track or bool(path),
                          "square_pan": seg.square_pan, **(seg.person_frame or {})},
                         where="cut_segment")
    if seg.cx is None:
        seg.cx = 0.5

    # 两种取景。**默认 crop，铺满全屏——回合镜头也一样。**
    #
    #   crop    真·3:4 裁切，铺满画布。窗口 42% 宽（810/1920），球飞到
    #           两边时确实会出画，但**铺满的观感赢过「不丢画面」**：竖版短片
    #           在手机上是整屏播的，上下留黑边等于把冲击力先折一半。
    #           这一条是人看过两版之后定的，不是推出来的。
    #   contain 横幅画面缩到卡宽放中间，上下使用品牌深蓝底。
    #           留着是给「一屏里必须同时看见两个人且他们分得很开」那种画面的
    #           后路（比如颁奖合影），要用就在 spec 里单独写 `"fit": "contain"`。
    # **慢放在 fps 归一之前**：`setpts=PTS/speed` 把时间轴拉长，`fps` 再按
    # 目标帧率补帧。放在 fps 之后的话补出来的帧又被拉开，节奏就不是整数倍了。
    # sendcmd/crop@c 排在它前面，所以跟踪命令的时刻仍然是**源片时间**。
    sp = "" if seg.speed == 1 else f"setpts=PTS/{seg.speed:g},"
    # labeled=True 的链自己带 `;` 和输入标签（首个滤镜隐式吃 [0:v]），
    # 拼 -filter_complex 时不能再往前面塞 `[0:v]`。
    labeled = False
    if seg.fit == "square":
        native_w, native_h = effective_size(source)
        side = min(native_w, native_h) // 2 * 2
        center = 0.5 if seg.cx is None else seg.cx
        points = seg.square_pan or ((0.0, center),)
        if any(not 0 <= cx <= 1 or t < 0 for t, cx in points):
            raise ReelError("square_pan requires nonnegative times and focus between 0 and 1")
        if any(b[0] <= a[0] for a, b in zip(points, points[1:])):
            raise ReelError("square_pan times must strictly increase")
        def xpos(cx):
            return max(0, min(native_w-side, round(cx*native_w-side/2)))
        expr = str(xpos(points[-1][1]))
        for (ta, ca), (tb, cb) in reversed(list(zip(points, points[1:]))):
            xa, xb = xpos(ca), xpos(cb)
            expr = f"if(lt(t,{tb}),{xa}+({xb-xa})*max(0,t-{ta})/{tb-ta},{expr})"
        chain = (
            "split=2[bg][fg];"
            f"[bg]scale={VIDEO_W}:{VIDEO_H}:force_original_aspect_ratio=increase,"
            f"crop={VIDEO_W}:{VIDEO_H},drawbox=color=0x{_EVIDENCE_TOKENS['background'].lstrip('#')}:t=fill[bgb];"
            f"[fg]crop={side}:{side}:x='{expr}':y={(native_h-side)//2},"
            f"scale={VIDEO_W}:{VIDEO_W}:flags=lanczos[fgs];"
            f"[bgb][fgs]overlay=0:{(VIDEO_H-VIDEO_W)//2},{sp}fps={FPS_EXPR},setsar=1"
        )
        labeled = True
    elif seg.native_crop:
        if (seg.fit != "crop" or path or seg.track or seg.square_pan or seg.score_inset
                or LAYOUT != "full" or conform_target(source)):
            raise ReelError("source_crop 要用原生full裁切，不能与conform/跟随/记分回贴混用")
        native_w, native_h = probe_size(source)
        floor = seg.native_crop.get("min_height", 1080)
        if min(native_w, native_h) < floor:
            raise ReelError(f"source_crop 原生 {native_w}×{native_h} 短边低于授权{floor}，缩放不能补源细节")
        fy = (seg.native_crop.get("fill_y", .5) if seg.fill_y is None else seg.fill_y)
        cw, ch, x, y = native_source_crop_window(
            native_w, native_h, cx=seg.cx, fill_y=fy, zoom=seg.crop_zoom)
        chain = (f"crop={cw}:{ch}:{x}:{y},"
                 f"scale={VIDEO_W}:{VIDEO_H}:flags=lanczos,"
                 f"{sp}fps={FPS_EXPR},setsar=1")
        print(f"    [原生裁切] {seg.source} {native_w}×{native_h} → "
              f"{cw}×{ch}+{x}+{y} → {VIDEO_W}×{VIDEO_H}；展示缩放不增加源细节")
    elif seg.fit in ("contain", "full_source"):
        native_w, native_h = effective_size(source)
        # 整幅铺进来会只占屏高的三成（1080 宽的 16:9 才 608 高），上下两条死黑，
        # 「冲击力先折一半」。所以两件事一起做：
        #   1. 先横向留 KEEP 的宽度再缩——画面大一圈，而球员仍在窗口内
        #   2. 上下统一用设计 token 的深蓝底（2026-10-07 用户明确要求）
        # 不再让源片的球场、球衣颜色通过模糊垫底改变每段的背景色。
        # Cross-sport action needs both the athlete and the target in view.
        # Explicit full_source preserves the complete published frame;
        # legacy contain retains its existing 62% framing.
        # ⚠️ 几何一律按**这条源自己**的尺寸算（`native_w`/`native_h`），不用调用方
        # 传进来的基准宽和全局 `CROP_H`——那两个数是主源的。2026-09-16 戴维斯杯
        # 那条的 640×480 百代新闻片走到这儿被裁成 `crop=1190:1080`，ffmpeg 当场拒掉
        # （run 35074495144）：`check_sources_match` 放行横幅存档源的前提正是
        # 「contain 不套主源几何」，而这一行还套着。同尺寸的源两个数相等，一格不变。
        keep = (native_w if seg.fit == "full_source"
                else contain_keep_width(native_w, seg.contain_keep))
        x = (native_w - keep) // 2
        picture_h = native_h - seg.trim_top
        if picture_h <= 0 or (seg.trim_top and (native_w < native_h or seg.score_inset or seg.source_scorebox)):
            raise ReelError("trim_top 不得切空画面或改变记分条回贴坐标")
        if seg.source_scorebox:
            bx0, by0, bx1, by1 = seg.source_scorebox
            if not (x <= bx0 < bx1 <= x + keep and 0 <= by0 < by1 <= native_h):
                raise ReelError("source_scorebox 原板超出真实源画面取景，不能免回贴")
        chain = (
            f"split=2[bg][fg];"
            f"[bg]crop={keep}:{picture_h}:{x}:{seg.trim_top},"
            f"scale={VIDEO_W}:{VIDEO_H}:force_original_aspect_ratio=increase,"
            f"crop={VIDEO_W}:{VIDEO_H},drawbox=color=0x{_EVIDENCE_TOKENS['background'].lstrip('#')}:t=fill[bgb];"
            f"[fg]crop={keep}:{picture_h}:{x}:{seg.trim_top},"
            f"scale={VIDEO_W}:-2:flags=lanczos[fgs];"
            f"[bgb][fgs]overlay=(W-w)/2:(H-h)/2,{sp}fps={FPS_EXPR},setsar=1"
        )
        labeled = True
        box = seg.score_inset if native_w >= native_h else None
        if box and LAYOUT != "band":
            # **contain 段也回贴记分条**（2026-09-26 拉沃尔杯双打
            # alcaraz-mensik-doubles-laver-cup-2026）：双打四人回合宽景走
            # contain，62% 的居中窗口把左下角转播板切成半截（`…SIK 3 40`），
            # 而铺满段都有整条板贴在左下——同一条片子里一段有板一段半截，
            # 正是账号所有者骂过的「狗皮膏药 / 补丁」那种观感。
            # 做法：贴的板和铺满段**同一个大小、同一个落点**（x=0，
            # oy = y0 × VIDEO_W/CROP_W）；contain 画面里残留的原板先 delogo 掉。
            # 未显式指定 score_inset_y 时沿用旧落点；指定时须核字幕安全区。
            # 板淡出的那几秒照旧不贴（spans / 逐帧蒙版，和铺满段同一套）。
            x0, y0, x1, y1 = box
            ratio = VIDEO_W / CROP_W
            fratio = VIDEO_W / keep

            def _even(v: float) -> int:
                return max(2, -(-int(round(v)) // 2) * 2)

            fh = _even(native_h * fratio)
            oy = _scoreboard_overlay_y(seg, int(round(y0 * ratio)))
            # 画面**竖向居中**，板贴在铺满段同一个落点（oy）。原来是把画面挪到
            # 「自己的板行对齐 oy」，80% 宽的窗口下画面被压到下半屏、上面空出
            # 五百多像素的模糊垫底——居中之后画面在中间，板落在画面下沿下方一点。
            top = max(0, (VIDEO_H - fh) // 2)
            sh = _even((y1 - y0) * ratio)
            _scoreboard_overlay_y(seg, oy, sh)
            bw = _even((x1 - x0) * ratio)
            print(f"    [score] {seg.start:.1f}s 段（contain）回贴记分条 "
                  f"[{x0},{y0},{x1},{y1}] → 左下 (0,{oy}) {bw}×{sh}px；"
                  f"contain 画面竖向居中，落在 {top}")
            gate = ""
            if seg.score_inset_spans:
                gate = ":enable='" + "+".join(
                    f"between(t,{a:.3f},{b:.3f})"
                    for a, b in seg.score_inset_spans) + "'"
            patch = (f"[wb]crop={x1 - x0}:{y1 - y0}:{x0}:{y0},"
                     f"scale={bw}:{sh}:flags=lanczos[b];")
            if seg.score_inset_mask:
                patch = masked_board_patch(x0, y0, x1, y1, seg.score_inset_mask, bw, sh)
                gate = ""
            chain = (
                f"split=3[bg][fg][wb];"
                f"[bg]crop={keep}:{native_h}:{x}:0,"
                f"scale={VIDEO_W}:{VIDEO_H}:force_original_aspect_ratio=increase,"
                f"crop={VIDEO_W}:{VIDEO_H},drawbox=color=0x{_EVIDENCE_TOKENS['background'].lstrip('#')}:t=fill[bgb];"
                # ⚠️ 转播原板在 contain 窗口里还剩一截（窗口左缘 x < 板右缘），
                # 而贴片是**逐帧蒙版**的——胶囊之间、标签右边都是透明的，那一截
                # 残板会从缝里露出来（渲出来左缘一排「…NSIK」）。所以先在源片上
                # 把板那一块 delogo 掉（按四周的地板插值），再贴整条板。
                f"[fg]delogo=x={x0}:y={y0}:w={x1 - x0}:h={min(y1, native_h - 2) - y0},"
                f"crop={keep}:{native_h}:{x}:0,"
                f"scale={VIDEO_W}:{fh}:flags=lanczos[fgs];"
                f"[bgb][fgs]overlay=0:{top}[m];"
                + patch +
                f"[m][b]overlay=0:{oy}{gate},{sp}fps={FPS_EXPR},setsar=1"
            )
        if native_w < native_h:
            # **竖屏源一律铺满整个画布，不留两侧模糊垫底**——账号所有者
            # 2026-09-25 看完 sinner-beijing-withdrawal-2026（辛纳本人 X 上
            # 1080×1920 的退赛视频按 contain 缩成 810 宽、两边各垫一条模糊）：
            # 「下次用的竖屏的视频要铺满整个画布」。等比放大到盖满 1080×1440，
            # 横向居中裁，纵向按 `fill_y`（0 顶、1 底，默认 0.5 居中）取落点——
            # 9:16 的说话人头多在上三分之一，居中会切掉头顶，那种段写小一点。
            # 横幅存档（640×480 新闻片那类）不走这条，照旧整幅 contain。
            fy = 0.5 if seg.fill_y is None else seg.fill_y
            chain = (
                f"scale={VIDEO_W}:{VIDEO_H}:force_original_aspect_ratio=increase:"
                "flags=lanczos,"
                f"crop={VIDEO_W}:{VIDEO_H}:(iw-{VIDEO_W})/2:(ih-{VIDEO_H})*{fy:g},"
                f"{sp}fps={FPS_EXPR},setsar=1"
            )
            labeled = False
    else:
        x = int(round(seg.cx * source_w - CROP_W / 2))
        x = max(0, min(x, source_w - CROP_W))
        box = seg.score_inset
        if box and x <= box[0]:
            # 窗口左缘没越过板左缘 → 整条板本来就在画面里，回贴反而会
            # 叠一层重影。跳过要出声：不然「贴了」和「不用贴」在日志上一样。
            print(f"    [score] {seg.start:.1f}s 段窗口左缘 {x} ≤ 板左缘 "
                  f"{box[0]}，整条板本来就在画面里，跳过回贴")
            box = None
        if path:
            cmds = dest.with_suffix(".cmds")
            cmds.write_text("".join(f"{t:.3f} crop@c x {v};\n" for t, v in path),
                            encoding="utf-8")
            span = max(v for _, v in path) - min(v for _, v in path)
            print(f"    [track] {seg.start:.1f}s 段 {len(path)} 个点，横摇 {span}px")
            chain = (f"sendcmd=f={_escape(cmds)},"
                     f"crop@c={CROP_W}:{CROP_H}:{path[0][1]}:0,"
                     f"{_canvas_fit()}"
                     f"{sp}fps={FPS_EXPR},setsar=1")
        else:
            # **声明了要摇却没拿到路径**，是退回固定中心——但要出声。
            # 不吭声的话，「跟踪抽帧失败」和「本来就不摇」在日志上一模一样，
            # 而这一段之所以写 `track: true`，正是因为固定中心装不下主体。
            if seg.track and LAYOUT != "band":
                print(f"    [track] ⚠️ {seg.start:.1f}s 段声明了 track 但没跟出"
                      f"路径，退回固定中心 cx={seg.cx:.3f}——"
                      "主体如果在横向移动，这一段的构图要自己看一眼")
            if box:
                # **记分条回贴**（带式专用，parse_segments 把非带式拦在门外）：
                # 同一帧劈两路——[wm] 照常裁居中窗口铺进画面带；[wb] 按
                # scorebox 抠整条板、乘同一个缩放比（VIDEO_W/CROP_W）、
                # 贴回画面带左下。竖向不用换算落点以外的任何东西：CROP_Y=0
                # 且两路同比缩放，贴上去的每一行和主窗口的同一行**逐像素
                # 对齐**（y=BAND_TOP+round(y0×比)），横向残条则被整条板盖住
                # （窗口左缘 x > 板左缘 x0 时，残宽 (x1−x) < 贴宽 (x1−x0)，
                # 恒成立）。取自同一帧，比分逐帧天然同步。
                # 慢放的 setpts 放在 overlay 之后：两路都还是源片时间轴，
                # 合完再一起拉慢，和 contain 那条路同一个形状。
                x0, y0, x1, y1 = box
                ratio = VIDEO_W / CROP_W

                # 贴片尺寸**向上**取偶：向下取会在贴片右/下边留一条 1px 的残线
                # （贴片盖不满它要盖的那一片），多出来的半像素只是把板拉伸
                # 千分之几，看不见。
                def _even(v: float) -> int:
                    return max(2, -(-int(round(v)) // 2) * 2)

                sh = _even((y1 - y0) * ratio)
                bw = _even((x1 - x0) * ratio)      # 整条板，原比例
                # 两种版式都贴在板的**自然落点**（这样才盖得住居中窗口留下的
                # 残条）：带式加画面带的顶偏移，全出血直接按比例。全出血下这个
                # 落点（≈1307）和字幕上锚 1284 撞在一起——解法不是挪板，是把
                # **字幕抬到板上方**（`subtitle_margin_for_boards`，render 里算，
                # 整条片子一个锚）；字幕垫跟着锚一起抬。
                oy = (BAND_TOP if LAYOUT == "band" else 0) + int(round(y0 * ratio))
                # ⭐ 2026-09-24 账号所有者（杭州 bu-zheng）看过 x=0 / 48 / 131 /
                # 不放大四版并排后定的：**贴边 x=0，大小跟画面同比放大**（1080/810），
                # 纵坐标照旧 y0×比例。巡回赛的板多半整块在居中窗口外（x ≥ x1，
                # 没有残条），x=0 也是原来盖残条的那个位置，两种情形一个落点。
                # 同日成都 shang-mannarino 那条账号所有者也定了同一个口径（ATP 一律），
                # 并要求板逐帧按实际宽度切、黄条单独切——见 atp_scoreboard。
                ox = 0
                strip = max(0, _even((x1 - x) * ratio)) if x < x1 else 0  # 居中窗口天然含住的那一条
                # ⭐ 2026-08-28 一天里这块地方被账号所有者点了四次，最后定在
                # 「**按板的实际大小裁，原比例贴回左下角，纵坐标不变**」。
                # 中间试过、被否掉的两条，连同它们的实测记在这儿，别再走一遍：
                #
                #   ① 缩到残条宽（不多占一寸球场）→ 板只有画面宽的 27%，
                #      按手机尺寸（360px 宽）渲出来是一条读不出字的深色块，
                #      账号所有者管它叫「马赛克」
                #   ② 干脆不贴（让转播的板按窗口原样露出来）→ 比分是清楚了，
                #      但名字被画面左缘裁掉，「比分板没展示全」
                #
                # 所以回到原比例。⚠️ 它必然比残条宽 `(x - x0) × 比例`
                # （这条片子是 173px＝画面宽的 16%），那一截盖的是真球场——
                # **这是认领过的代价**，不是没量过。能少盖的只有一处，就是
                # `x1` 要按**这一段板的真实右缘**写（美网每打完一盘 +38px，
                # 逐段用 `score_inset: {"x2": N}` 收窄）：写宽了会把板右边的
                # 球场也抠进贴片，再贴到画面上另一个位置。
                print(f"    [score] {seg.start:.1f}s 段回贴记分条 "
                      f"[{x0},{y0},{x1},{y1}] → "
                      f"{'画面带' if LAYOUT == 'band' else '画面'} 左下 ({ox},{oy})，"
                      f"原比例 {bw}×{sh}px；盖住残条 {strip}px 之外"
                      f"再多占 {bw - strip}px 球场（认领过的代价）")
                # ⭐ 板中途淡出的那几秒**不贴**（`enable`）——贴上去是一块
                # 和真画面同色的球场，接缝看得见而渲染不报。区间是
                # `resolve_board_insets` 现量的，段内秒；`-ss` 在 `-i` 前面，
                # 所以滤镜里的 `t` 就是段内时间。
                # ⚠️ 单引号不能省：`between(t,a,b)` 里的逗号会被 filtergraph
                # 当成滤镜分隔符，不引起来是解析错（而且报的错指向别处）。
                gate = ""
                if seg.score_inset_spans:
                    gate = ":enable='" + "+".join(
                        f"between(t,{a:.3f},{b:.3f})"
                        for a, b in seg.score_inset_spans) + "'"
                patch = (f"[wb]crop={x1 - x0}:{y1 - y0}:{x0}:{y0},"
                         f"scale={bw}:{sh}:flags=lanczos[b];")
                if seg.score_inset_mask:
                    # Mask is measured frame-by-frame from this exact source.
                    # Pixels beyond the actual border are transparent, including
                    # all pixels when the broadcaster removes the score graphic.
                    patch = masked_board_patch(x0, y0, x1, y1, seg.score_inset_mask, bw, sh)
                    gate = ""
                chain = (
                    f"split=2[wm][wb];"
                    f"[wm]crop={CROP_W}:{CROP_H}:{x}:{CROP_Y},"
                    f"{_canvas_fit().rstrip(',')}[m];"
                    + patch +
                    f"[m][b]overlay={ox}:{oy}{gate},{sp}fps={FPS_EXPR},setsar=1"
                )
                labeled = True
            else:
                zw, zh, zx, zy = zoomed_window(x, seg.crop_zoom, seg.fill_y)
                chain = (f"crop={zw}:{zh}:{zx}:{zy},"
                         f"{_canvas_fit()}"
                         f"{sp}fps={FPS_EXPR},setsar=1")
    # 认领了 conform 的源：放大裁边前置到这条链最前面，只处理这一段用到的几秒
    # （`conform_sources` 不再落盘整条中间文件）。
    chain = conform_prefilter(source) + chain
    if seg.visual_end is not None:
        body = seg.visual_end - seg.start
        hold = seg.end - seg.visual_end + tail + .1
        source_fps_expr, source_fps = native_frame_rate(source)
        # Reset timestamps after cloning: some source frames carry zero duration,
        # so tpad alone repeats their PTS and a later fps filter drops the hold.
        chain = (f"trim=end_frame={math.ceil(body * source_fps - 1e-7)},"
                 f"tpad=stop_mode=clone:stop={math.ceil(hold * source_fps)},"
                 f"setpts=N/({source_fps_expr}*TB)," + chain)
    if seg.tail_hold and tail:
        # 源片在段尾之后不够溶解底料：定格最后一帧补足，`-t` 照旧截到 length+tail
        chain += f",tpad=stop_mode=clone:stop_duration={seg.tail_hold + 0.1:.3f}"
    # 所有 -i 必须排在滤镜/输出选项前面，否则 ffmpeg 会把 -vf 当成下一个输入的
    # 选项直接报错。源片是纯视频轨（人从网盘传来的那份就是），所以补一条静音轨
    # 进去——后面混音那步要求每段都有音频流。
    # 源片有原声就用原声；**只有它真的没有音轨时**才补静音。之前这里是无条件
    # `-map 1:a:0`，把补位的静音当成音轨——原声合进来之后照样取静音，成片里
    # 没有解说的段落量出来是 -91 dB，纯数字静音。补位的东西一旦无条件生效，
    # 就会盖住真货，而且从波形上看不出来（有音轨、有码率、就是没声音）。
    has_audio = _has_audio(source)
    # **角标那张 PNG 排在源片后面当第 1 路输入**，补位静音顺延到第 2 路。
    # 顺序写死是为了让下面 `-map` 的音轨索引可算——原来 `1:a:0` 指的是静音，
    # 插进一路图之后它就变成第 2 路了；这种索引错**不报错**，只是取错流。
    ins = seg.inset or {}
    inset_in = ["-i", str(ins["image"])] if ins else []
    null_idx = 2 if ins else 1
    extra_in = ([] if has_audio else
                ["-f", "lavfi", "-i",
                 f"anullsrc=channel_layout=stereo:sample_rate={AUDIO_RATE}"])
    # ⚠️ **这儿不许再出现 `fade=`。** 淡入淡出收在拼接那一步的 `xfade`：
    # 在这儿淡是「各自淡到黑」，接缝中间必然有一帧全黑（量过，见 SEG_FADE）。
    # 编码输入换成寻址安全的工作副本（见 `_seek_safe_source`）：多 program
    # 的 DASH remux 源做输入寻址会晚落数秒、整段丢掉段头画面。
    source = _seek_safe_source(source)
    with stage(SEGMENT_STAGE):
        run("ffmpeg", "-y", "-hide_banner", "-loglevel", "error",
            *filter_args, *thread_args,
            # `-ss` 放在 `-i` **前面**（输入寻址）。这里原来放在后面，理由写的是
            # 「放前面只能定位到关键帧，可能偏几百毫秒」——那是 ffmpeg 2.1 之前的
            # 老规矩了。现在输入寻址默认 accurate_seek：跳到前一个关键帧，再解码
            # 丢弃到精确时刻，**帧是同一帧**（两种写法出的首帧逐像素比对，平均差
            # 0.0）。差的是时间：放后面是从第 0 秒开始解码整条源片再把前面丢掉，
            # 183s 那一段光解码就白跑三分钟的画面。实测同一段 19.2s → 6.2s。
            # 十一段起点加起来一千多秒的 1080p 解码，这是本条流水线第一大头。
            #
            # **它顺带修好了跟踪**。`sendcmd` 的时刻走的是滤镜图上的时间；输出
            # 寻址时整条源片都要过滤镜图，于是 0.2~11.8s 这些命令在**被丢掉的
            # 那段画面里**就全部发完了，真正留下来的帧拿到的是最后一条命令。
            # 量过：142.5s 那一段，输出的每一帧裁切位置都卡在 x=802（末条命令
            # 是 803），从头到尾一动不动；改成输入寻址后逐帧模板匹配，实测位置
            # 和 sendcmd 对得上（稳定处误差 0~1px）。日志照样打「59 个点，
            # 横摇 977px」——**算了、打印了、没生效**，和「补位静音盖住真音轨」
            # 是同一种病：出事的时候不吭声。
            "-ss", f"{seg.start:.3f}", "-i", str(source), *inset_in, *extra_in,
            # 时长而不是 `-to`：`-ss` 变成输入选项之后输出时间轴从 0 起算，
            # 再写 `-to seg.end` 会把整段截没。
            # ⚠️ `-t` 是**输出**时长，而 `seg.length` 是成片时长——慢放段这一行
            # 一个字不用改：0.5 倍速的 4 秒窗口，`length` 是 8，源片自然只被
            # 消耗 4+tail×speed 秒。溶解底料（tail）也是输出侧的秒数。
            "-t", (f"{seg.length + tail:.9f}" if seg.audio_tail == "silence"
                   else f"{seg.length + tail:.3f}"),
            # 输出必须打标签并显式 map：`-map 0:v:0` 取的是**原始流**，
            # 会把整个滤镜图绕过去——裁切、缩放、跟踪全不生效，成片直接是 16:9。
            # 慢放段的音轨同理：裸 map 的原声还是原速，**画面慢了声音没慢**，
            # 而且不报错——只有按时间片量响度才看得出错位。所以走 atempo。
            "-filter_complex",
            _overlay_chain(
                (chain + "[base]") if labeled
                else f"[0:v]{chain}[base]", ins)
            + (f";[0:a:0]{_seg_audio_chain(seg, tail) or 'anull'}[aout]"
               if has_audio and _seg_audio_needs_filter(seg) else ""),
            # The explicit finite sample-trim already bounds this audio stream;
            # -shortest can drop the last ALAC packet in short seeked parts.
            *([] if seg.audio_tail == "silence" else ["-shortest"]),
            "-map", "[vout]",
            "-map", ("[aout]" if has_audio and _seg_audio_needs_filter(seg)
                     else "0:a:0" if has_audio else f"{null_idx}:a:0"),
            # 分段是**中间产物**：最后整片还要以 crf 18 重编一次，这里编到
            # crf 17/preset slow 是把画质编进一个马上被重编的文件里，白花时间。
            # medium/crf 20 在同一段上 6.2s → 4.0s，重编后的成片肉眼无差。
            # 成片那一步的参数没有动。
            "-c:v", "libx264", *thread_args, "-preset", PART_PRESET, "-crf", PART_CRF,
            "-pix_fmt", "yuv420p",
            # ALAC is a lossless MP4 intermediate for the explicit zero tail:
            # AAC's MDCT otherwise rings nonzero samples across that boundary.
            # Final film encoding is unchanged; all ordinary parts remain AAC.
            "-c:a", "alac" if seg.audio_tail == "silence" else "aac",
            *([] if seg.audio_tail == "silence" else ["-b:a", "160k"]),
            "-ar", AUDIO_RATE,
            str(dest))
    return dest


def build_cover(sources: dict[str, Path], primary: str, spec: dict,
                dest: Path, source_w: int, seconds: float = COVER_SECONDS,
                *, tail: float = 0.0) -> Path:
    """封面：**一律走「赛场之上」的固定海报模板**（`tools/versus_poster.py`）。

    账号所有者定的：「以后『赛场之上』封面海报都用新的模板方案。」所以这里
    **没有第二条路**——抓一帧当封面那条分支已经删掉了，不是留着当兜底。
    留着兜底的后果是可预见的：哪条片子一时找不到照片，就悄悄退回抽帧，
    栏目的封面从此有两副面孔，而且退回去的那次没人会注意到。

    抽帧本来就不该当默认：1920×1080 的一帧裁成竖版要放大一倍多，比一张官方
    原图软一大截，而封面是唯一决定人点不点的那一屏。

    缺图就报错，并把出路写在报错里——**去扩检索源**（赛事官方图库 → 协会/赛事
    新闻页 → 新闻站与图片社 → Commons/Flickr），不是退回抽帧。

    **模板有两副，按栏目选，不按素材凑手选**：

    - `赛场之上`讲一场对决 → VS 模板（两格 + 中缝 + VS 圆牌 + 两个名字）
    - `网球有故事`讲一个人 → `layout: "solo"`，封面只有主角

    账号所有者 2026-07-31 定的：休伊特那条「是讲休伊特的儿子的话题，不是
    赛场之上的内容」「所以封面只有休伊特儿子照片」。反过来那条**没有松**：
    ⚠️ **2026-08-04 又翻了回来**：账号所有者「以后都用 solo 版做「赛场之上」
    封面」，于是 solo 成了默认，**退回 VS 才要写 `_layout_why`**。下面那段
    注释记着这次翻面的完整理由。
    """
    cover = spec["cover"]
    if cover.get("approved_image"):
        approved = Path(cover["approved_image"])
        if not approved.is_file() or not cover.get("_approved_by_user"):
            raise ReelError("Prebuilt cover requires its file and explicit user approval")
        poster = dest.parent / POSTER_NAME
        shutil.copyfile(approved, poster)
        return _still_to_clip(poster, dest, seconds + tail)
    layout = str(cover.get("layout", "cutout"))
    eyebrow = str(cover.get("eyebrow", "")).strip()
    # ⚠️ **闸在 2026-08-04 整个反过来了。**
    #
    # 账号所有者：「**以后都用 solo 版做「赛场之上」封面**」「中间标题下面
    # 写上比分（带双方国旗）」。所以 solo 成了这个栏目的默认，VS 反过来成了
    # 需要认领的那一支。
    #
    # 老规矩（「赛场之上一律 VS，solo 要写 `_layout_why`」）要防的是**滑坡**：
    # 单人海报一旦能渲，下次哪条对决片子凑不齐两张照片，就会「先用 solo
    # 顶一下」。**那个滑坡现在不存在了**——solo 本来就是默认，没什么可省的。
    # 而反方向的滑坡出现了：有人手头正好有两张抠图，就顺手退回 VS，栏目的
    # 封面于是又变成两种样子。所以闸原样翻个面：**非 solo 要写 `_layout_why`**。
    #
    # 已发的十几条 VS 封面不动（`_LEGACY_VS_COVERS`，只许减不许加）——
    # 微信那条消息发出去收不回来，为版式重渲没有意义。
    # ⚠️ 这一行原来写死成 `eyebrow == "赛场之上"`。2026-09-06 给「网球有故事」
    # 放开 cutout 的那一刻，**认领这道闸对新栏目就是哑的**——表放宽了、闸没
    # 跟上，于是「手头正好有两张抠图就顺手退回 VS」那个滑坡在新栏目上没人管。
    #
    # ⚠️ 2026-09-24 起「赛场之上」这一栏的 `_layout_why` **不再放行**：账号所有者否掉的
    # shang-mannarino（42cfae85）正写着一句认领（「solo 要的本场官方实拍出片时不存在」），
    # 他的回答是「不要用这种封面……还不如从比赛画面中截取抽帧去做」。判据和存量表在
    # `taste_gates_extra.solo_layout_problem`（`validate_spec` 里就红），这里跟它用同一份，
    # 不另写一套——否则这句报错会把人指进一条注定红的路。认领口只剩「网球有故事」
    # （讲两个人的交手史可以用 H2H 双人版）。
    if layout != "solo" and eyebrow in SOLO_DEFAULT_COLUMNS \
            and str(spec.get("slug", "")) not in _LEGACY_VS_COVERS:
        if eyebrow == "赛场之上":
            from taste_gates_extra import solo_layout_problem  # noqa: PLC0415
            blocked = solo_layout_problem(spec) is not None
            escape = ("「赛场之上」**没有认领口**（`_layout_why` 2026-09-24 起不放行，"
                      "`taste_gates_extra.solo_layout_problem`）：没有本场官方实拍就用 "
                      "`cover.portrait.frame_at` 挑一帧清晰、偏正面的抽帧。")
        else:
            blocked = not str(cover.get("_layout_why", "")).strip()
            escape = ("「网球有故事」**确实要退回双人版式（讲两个人的交手史），就写一句 "
                      "`cover._layout_why` 说清楚为什么**——一句话就行，但必须写；"
                      "不写就是手滑，不是决定。")
        if blocked:
            raise ReelError(
                f"「{eyebrow}」的封面一律用 solo"
                "（赛场之上 2026-08-04 起；网球有故事默认讲一个人）。\n"
                f"这条 spec 写的是 layout={layout!r}。\n"
                "改成 `\"layout\": \"solo\"` + `cover.portrait`（本场源片抓一帧就行），"
                "赛果写在 `cover.result` + `cover.matchup`，"
                "会渲成标题底下那一行「🇨🇳 张帅（57） 6-4 6-1 🇰🇿 普汀塞娃（81）」。\n"
                + escape)
    if layout == "solo":
        if not (cover.get("portrait") or {}).get("image") and \
                (cover.get("portrait") or {}).get("frame_at") is None:
            raise ReelError(
                "solo 封面缺 `cover.portrait`：要主角的一张**本场**实拍。\n"
                "格式：cover.portrait = {image | frame_at, source, "
                "focus, focus_y, zoom, fit}\n"
                "四道闸门照旧；四类源都拿不到本场的，就从本场源片抓一帧。")
        return build_versus_poster(sources, primary, cover, dest, seconds,
                                   tail=tail, spec=spec)
    if not cover.get("versus"):
        raise ReelError(
            "封面缺 `cover.versus`：赛场之上的封面一律走固定海报模板，"
            "要两个人各一张**本场**的真实照片。\n"
            "先扩检索源（赛事官方图库 → 协会/赛事新闻页 → 新闻站/图片社 → "
            "Commons/Flickr）；**四类源都拿不到本场的实拍，就从本场源片抓一帧**"
            "（`frame_at`，账号所有者 2026-07-31 定：「或者从比赛中抠大图，"
            "要情绪饱满的」）。抓帧要挑情绪最满的那一格，别挑随便一个回合。\n"
            "格式：cover.versus = {split, names: [上, 下], "
            "top: {image, focus, focus_y, zoom, fit}, bottom: {…}}\n"
            "讲一个人的栏目（网球有故事）用 `layout: \"solo\"` + cover.portrait。")
    # ⚠️ **`tail` 两条出路都要带上。** `build_cover` 有两个 return，上面那个是
    # solo、这个是 VS——而「赛场之上」「开球之前」走的都是这一个。第一版只改了
    # 上面那个，于是封面片段没有多切 0.18s，`xfade` 的 offset 正好落在它的末尾，
    # 整条溶解链塌掉：成片 12.44s，段落加起来 114.46s（run 30752134514）。
    # 同一对函数（build_cover → build_versus_poster）栽的第三次。
    return build_versus_poster(sources, primary, cover, dest, seconds,
                               tail=tail, spec=spec)


def build_versus_poster(sources: dict[str, Path], primary: str,
                        cover: dict, dest: Path, seconds: float = COVER_SECONDS,
                        *, tail: float = 0.0, spec: dict | None = None) -> Path:
    """「赛场之上」的固定海报，版式在 `tools/versus_poster.py` 里定死。

    **这是栏目的固定封面，不是这一条片子的一次性设计。** 以前是在这儿现拼一张
    上下两格的底图再盖字，每条片子的比例、压暗、名字位置都得重调；现在只换素材
    和文字。改版式要改那个模块，改完三条片子一起重渲比一眼。

    照片版每一格给 `image`（本地静态图）或 `frame_at`（从源片抓一帧）。
    cutout 版式则更严格：人物用官方抠图，背景必须给
    `frame_at + shot: "wide_court"`，从**本场比赛视频**截取底线全场机位；
    场馆资料图、别场比赛和通用球场图都不能代替。
    """
    payload, layout = resolve_cover_payload(cover, dest.parent,
                                            sources=sources, primary=primary,
                                            spec=spec)
    poster = dest.parent / POSTER_NAME
    with stage("封面海报"):
        render_poster(payload, poster, layout)
    column = str(cover.get("eyebrow", "")).strip() or "赛场之上"
    print(f"    [封面] {column}海报 {layout} → {poster.name}")
    return _still_to_clip(poster, dest, seconds + tail)


def render_poster(payload: dict, poster: Path, layout: str) -> Path:
    """渲一张海报。**出片那条路和本地预览共用这一个出口。**

    写两处必分叉——而封面这一屏分叉的样子是「本地看着对了，成片里是另一版」，
    没有任何东西会报错。
    """
    sys.path.insert(0, str(Path(__file__).resolve().parent))
    from versus_poster import build_poster  # noqa: PLC0415

    build_poster(payload, poster, layout=layout)
    poster.with_suffix(".html").unlink(missing_ok=True)   # 内嵌 data URI，十几 MB
    return poster


def _cover_asset_key(spot: dict, primary: str, kind: str) -> dict:
    """这一格的素材由哪几个值决定——**这几个变了就要重抓，没变就复用**。

    ⚠️ **键按内容算，不按「有没有缓存」算。** 同一个坑源片缓存那次栽过：
    按 slug 或按「文件在不在」判，改了 `frame_at` 还会命中旧文件，
    而这种错**不报错**——海报上是上一版那一帧，看起来一切正常。
    """
    box = spot.get("box")
    return {
        "kind": kind,
        "source": str(spot.get("source", primary)),
        "frame_at": round(float(spot["frame_at"]), 3),
        "box": [round(float(v), 5) for v in box] if box else None,
        # 抠图模型换了，抠出来就是另一张边——它也是这张素材的一部分
        "model": CUT_MODEL if kind == "cutout" else None,
    }


#: 这一趟的认人／睁眼结果，渲完写进 `render.json` 的 `face_checks`。
#: 账号所有者 2026-09-27 批的 O2+O3；判据和门槛都在 `tools/face_checks.py`，
#: 这条线怎么接在 `tools/reel_face_gate.py`——这里只留挂钩。
_FACE_REPORT: dict = {}


def _face_gate_key(spec: dict, frame: Path) -> str:
    """同一张帧（逐字节）＋ 同一份封面合同（人名、头像、窗口几何、认领）＝同一个结论。
    `render()` 开跑时查过的，渲封面那一步就不再查第二遍。"""
    cover = spec.get("cover") or {}
    heads = [((spec.get("stats") or {}).get(k) or {}).get("headshot") for k in ("a", "b")]
    blob = json.dumps({"cover": cover, "heads": heads}, sort_keys=True,
                      ensure_ascii=False, default=str).encode("utf-8")
    return hashlib.sha256(Path(frame).read_bytes() + b"\0" + blob).hexdigest()


def _gate_cover_face(spec: dict, frame: Path, spot: dict,
                     sources: dict[str, Path] | None, primary: str,
                     workdir: Path) -> None:
    """抽帧封面：不是 `cover.subject` 那个人、闭眼／垂眼 → 当场拦，并扫出前后能换的秒数。"""
    import reel_face_gate as gate  # noqa: PLC0415

    key = _face_gate_key(spec, frame)
    done = _FACE_REPORT.get("cover")
    if done and done.get("_key") == key and not done.get("problems"):
        done["frame"] = str(frame)
        print("    [封面认人] 开跑时已经查过这一帧（同一个字节、同一份封面合同），不重查")
        return
    rep = gate.cover_frame_report(spec, frame)
    rep["_key"] = key
    _FACE_REPORT["cover"] = rep
    for line in rep["warnings"]:
        print(f"    [封面认人] ⚠️ {line}")
    if rep["problems"]:
        skey = str(spot.get("source", primary))
        cands = (gate.nearby_passing(spec, sources[skey], float(spot["frame_at"]), workdir,
                                     conform_vf_args(sources[skey]))
                 if sources and skey in sources else None)
        raise ReelError(gate.cover_error(rep, cands))
    if rep.get("status") == "ok":
        print(f"    [封面认人] {rep['identity']['reason']}｜{rep['eyes']['reason']}")


def _solo_frame_cover(spec: dict) -> dict | None:
    """这条 spec 的封面是不是**抽帧的 solo**（认人／睁眼只管这一种）。是就返回 portrait。"""
    cover = spec.get("cover") or {}
    art = cover.get("portrait") or {}
    if (cover.get("approved_image") or str(cover.get("layout", "cutout")) != "solo"
            or art.get("image") or art.get("frame_at") is None):
        return None
    return art


def precheck_cover_face(spec: dict, sources: dict[str, Path], primary: str,
                        outdir: Path) -> None:
    """**源片一到手就查封面帧**——排在 TTS、比分板蒙版、跟踪、分段编码之前。

    评审 2026-09-27 nit 3：原来这道闸挂在 `build_cover` 里，而 `build_cover` 排在
    TTS ＋ 板蒙版 ＋ `track_shots` 之后（`render()` 里第 8542 行上下），一张抽错人的
    封面要等一两分钟才红。封面帧只要源片，不要别的——所以抓一帧（`cover_src/`
    里有这一版就直接用）当场查，红了就在「下完源片」后的第一秒红。

    渲封面那一步（`resolve_cover_payload`）照旧会过这道闸：同一帧同一份合同就
    跳过（`_face_gate_key`），换过就重查——两处不会各说各的。
    """
    art = _solo_frame_cover(spec)
    if art is None:
        return
    cache = outdir / COVER_SRC_DIR
    try:
        manifest = json.loads((cache / "manifest.json").read_text(encoding="utf-8"))
    except (OSError, ValueError):
        manifest = {}
    frame = cache / "portrait.jpg"
    temp = None
    if manifest.get("portrait") != _cover_asset_key(art, primary, "frame") or not frame.is_file():
        import reel_face_gate as gate  # noqa: PLC0415

        key = str(art.get("source", primary))
        if key not in sources:
            return          # 源键写错由 resolve_cover_payload 报，那里的话说得更清楚
        temp = outdir / "_face_precheck_portrait.jpg"
        try:
            with stage("封面认人（开跑先查）"):
                frame = gate.grab_frame(sources[key], float(art["frame_at"]), temp,
                                        conform_vf_args(sources[key]))
        except (subprocess.SubprocessError, OSError) as exc:
            # 抓不到帧不算过：渲封面那一步会再抓一次、再过同一道闸，抓不到就在那儿红
            temp.unlink(missing_ok=True)
            print(f"    [封面认人] ⚠️ 开跑先查没抓到 {art['frame_at']}s 那一帧"
                  f"（{type(exc).__name__}），留到渲封面那一步再查")
            return
    try:
        _gate_cover_face(spec, frame, art, sources, primary, outdir)
    finally:
        if temp is not None:
            temp.unlink(missing_ok=True)


def _dry_run_cover_frame(spec: dict, outdir: Path, art: dict,
                         repo_root: Path | None = None) -> Path | None:
    """`--dry-run` 能拿来查的那一帧：先看 `outdir/cover_src/`，再看仓库里这条 slug
    **任何一天**留下的 `cover_src/`（新的在前）——只认 manifest 和这一版 `frame_at`
    对得上的那份。

    runner 上的 dry-run 用的是 `--outdir /tmp/dryrun`，只看 outdir 的话这一步在
    runner 上**永远是空的**（评审 2026-09-27 nit 3）；工作流在 dry-run 之前把这条
    slug 的 `cover_src/` 拉回来，这里按 slug 去找。"""
    # 和 render() 认同一个主源：sources 的第一个键（`primary` 不是 spec 字段，
    # 按它取会拿到 "" ——主源键叫 `main` 的三条 spec 永远对不上 manifest）
    # 不调 spec_sources：dry-run 的诊断不许被一份有毛病的 spec 带崩（见它的注释）
    sources = spec.get("sources")
    want = _cover_asset_key(art, next(iter(sources), "") if isinstance(sources, dict) else "",
                            "frame")
    slug = str(spec.get("slug") or "").strip()
    root = repo_root or Path(__file__).resolve().parents[1]
    dirs = [outdir / COVER_SRC_DIR]
    if slug:
        dirs += sorted(root.glob(f"output/*/reel/{slug}/{COVER_SRC_DIR}"), reverse=True)
    for cache in dirs:
        try:
            manifest = json.loads((cache / "manifest.json").read_text(encoding="utf-8"))
        except (OSError, ValueError):
            continue
        frame = cache / "portrait.jpg"
        if manifest.get("portrait") == want and frame.is_file():
            return frame
    return None


def _dry_run_cover_face(spec: dict, outdir: Path, *, repo_root: Path | None = None) -> bool:
    """`--dry-run` 查**已经抓好的这一版**封面帧（本地 0.5 秒）。
    还没抓过就说一声、交给 runner——「没查」和「查过没问题」不许长得一样。"""
    art = _solo_frame_cover(spec)
    if art is None:
        return False
    frame = _dry_run_cover_frame(spec, outdir, art, repo_root)
    if frame is None:
        print("[dry-run] 封面帧还没抓（cover_src/ 里没有这一版），认人／睁眼留到 runner 抓帧时查")
        return False
    print(f"[dry-run] 封面认人／睁眼查的是 {frame}")
    try:
        _gate_cover_face(spec, frame, art, None, "", outdir)
    except ReelError as exc:
        print(f"[dry-run] {exc}")
        return True
    return False


def _face_checks_record(segment_future) -> dict:
    """`render.json` 的 `face_checks`：封面那道的结果 ＋ 分段那道（只报）。出声。"""
    import reel_face_gate as gate  # noqa: PLC0415

    segs = gate.finish_segment_checks(segment_future)
    for line in (segs or {}).get("warnings", []) + (segs or {}).get("findings", []):
        print(f"  [分段认人] ⚠️ {line}")
    if segs and segs.get("status") == "ok":
        print(f"  [分段认人] 查了 {len(segs['segments'])} 段 {segs['frames']} 帧，"
              f"{segs['faces']} 帧有够大的脸，{len(segs['findings'])} 处画面和旁白对不上（只报不拦）")
    cover = {k: v for k, v in (_FACE_REPORT.get("cover") or {}).items()
             if not k.startswith("_")}
    return {"cover": cover or {"status": "not_applicable", "why": "封面不是抽帧"},
            "segments": segs}


def resolve_cover_payload(cover: dict, workdir: Path, *,
                          sources: dict[str, Path] | None = None,
                          primary: str = "",
                          spec: dict | None = None) -> tuple[dict, str]:
    """把 `cover` 里的 `frame_at` / `cutout` 解成本地图片路径，返回 (payload, layout)。

    **抓下来的帧和抠好的人存进 `cover_src/` 并进仓库**（见 `COVER_SRC_DIR`
    那段的账）。同一格的 (源, frame_at, box, 抠图模型) 没变就直接复用，
    省掉一次抽帧和一次 rembg（实测抠图 8.4 秒一张）。

    `sources=None` 是**只认缓存**的模式：一个源片字节都不碰，
    `tools/render_cover_local.py` 走这条路，所以封面版式、钩子、字号、暗角
    这些改动能在沙箱里几秒钟渲出来看，不必为一行 CSS 上一趟 runner。

    ⚠️ **命中和没命中都要出声。** 只在一头出声的检查证明不了它看过——
    「复用了旧帧」和「重新抓了一帧」在日志上长得一样的话，`frame_at` 改了
    却没生效就没人能发现。判据在 `test_封面素材复用两种情况都要出声`。
    """
    layout = str(cover.get("layout", "cutout"))
    versus = dict(cover.get("versus") or {})
    cache_dir = workdir / COVER_SRC_DIR
    manifest_path = cache_dir / "manifest.json"
    manifest: dict = {}
    if manifest_path.is_file():
        try:
            manifest = json.loads(manifest_path.read_text(encoding="utf-8"))
        except (OSError, ValueError) as exc:
            # 存不进/读不出不算失败（它只是个加速），**但要出声**
            print(f"    [封面素材] manifest 读不出（{exc}），这一趟全部重抓")
            manifest = {}
    fresh: dict = {}

    def _cached(spot: dict, tag: str, kind: str, suffix: str) -> Path | None:
        """缓存里有没有**这一版**的这一格。有就返回它，并记进新 manifest。"""
        key = _cover_asset_key(spot, primary, kind)
        want = cache_dir / f"{tag}{suffix}"
        if manifest.get(tag) == key and want.is_file():
            fresh[tag] = key
            print(f"    [封面素材] {tag} 复用 {want.name}"
                  f"（{key['frame_at']}s，和上一版一致，不重抓）")
            return want
        if sources is None:
            raise ReelError(
                f"封面的 {tag} 要 {key['frame_at']}s 那一帧，而 "
                f"{cache_dir}/ 里没有这一版——本地渲海报不下源片，抓不了帧。\n"
                "先在 runner 上跑一趟 `match-reel mode=cover` 把素材抓下来"
                "（它会把 cover_src/ 一起提交），之后改版式/钩子/字号/暗角"
                "就都能本地渲了。")
        fresh[tag] = key
        return None

    def _remember() -> None:
        """**写 manifest 排在素材真的落盘之后。** 反过来的话，抓帧失败会留下一个
        「已经有了」的假标记，下一趟直接复用一个不存在或者半截的文件。
        同一个顺序问题在「记已推送要排在发微信之后」那条上栽过。"""
        if not fresh:
            return
        cache_dir.mkdir(parents=True, exist_ok=True)
        manifest_path.write_text(
            json.dumps(fresh, ensure_ascii=False, indent=2), encoding="utf-8")

    def _grab(spot: dict, tag: str) -> str:
        """`image` 直接用，`frame_at` 从源片抓一帧（抓完存进 `cover_src/`）。

        多源之后 `frame_at` 要说清楚**抓哪条源**（`"source": "键"`，默认主源）。
        不说清楚就会从主源的同一时刻抓——那是另一场比赛的画面，而且**不报错**。
        """
        if spot.get("image"):
            if not Path(spot["image"]).is_file():
                raise ReelError(f"VS 拼接的 {tag} 找不到图：{spot['image']}")
            return str(spot["image"])
        hit = _cached(spot, tag, "frame", ".jpg")
        if hit is not None:
            return str(hit)
        key = str(spot.get("source", primary))
        if key not in (sources or {}):
            raise ReelError(
                f"VS 的 {tag} 要从源 {key!r} 抓帧，"
                f"但 spec 里声明的是 {sorted(sources or {})}")
        cache_dir.mkdir(parents=True, exist_ok=True)
        grab = cache_dir / f"{tag}.jpg"
        with stage(f"VS 抓帧 {tag}（源 {key or '主'}）"):
            run("ffmpeg", "-y", "-hide_banner", "-loglevel", "error",
                "-ss", f"{float(spot['frame_at']):.2f}", "-i", str(sources[key]),
                *conform_vf_args(sources[key]),
                "-frames:v", "1", "-q:v", "2", str(grab))
        print(f"    [封面素材] {tag} 新抓 {grab.name}"
              f"（{float(spot['frame_at']):.2f}s）")
        return str(grab)

    if layout == "solo":
        art = dict(cover["portrait"])
        art["image"] = _grab(art, "portrait")
        if not cover["portrait"].get("image"):
            # 抽帧封面（新抓的和 cover_src/ 里复用的都过）：认人＋睁眼，见 `_gate_cover_face`
            _gate_cover_face(spec or {"cover": cover}, Path(art["image"]), art,
                             sources, primary, cache_dir)
        cover = {**cover, "portrait": art}
    elif layout == "cutout":
        # 人物是官方抠图（本地 PNG），只有背景那张要抓帧。
        bg = dict(versus.get("background") or {})
        if bg.get("frame_at") is None:
            raise ReelError(
                "cutout 版式的背景必须用本场比赛视频："
                "versus.background.frame_at = <底线全场机位秒数>；"
                "不能用场馆资料图、别场比赛或通用球场图。")
        if bg.get("shot") != "wide_court":
            raise ReelError(
                'cutout 版式的背景景别必须写 shot: "wide_court"：'
                "选能看清整片球场的底线全场机位，不用人物近景。")
        bg["image"] = _grab(bg, "bg")
        versus["background"] = bg
        for key in ("top", "bottom"):
            panel = dict(versus[key] or {})
            if panel.get("frame_at") is not None:
                # **抓哪条源要按 panel 自己写的算**，和 `_grab` 同一套。原来这儿
                # 写的是 `source`，而这个函数的作用域里根本没有这个名字——
                # 「首选本场抽帧」这条路一次都没跑起来过，第一次用必 NameError。
                # `ruff --select F821` 一秒就能指出来，判据落在
                # test_没有名字是凭空来的。
                skey = str(panel.get("source", primary))
                hit = _cached(panel, key, "cutout", ".png")
                if hit is not None:
                    panel["cutout"] = str(hit)
                else:
                    if skey not in (sources or {}):
                        raise ReelError(
                            f"VS 的 {key} 要从源 {skey!r} 抽帧抠图，"
                            f"但 spec 里声明的是 {sorted(sources or {})}")
                    panel["cutout"] = _cut_person(sources[skey], panel, key,
                                                  cache_dir)
                panel.pop("crop", None)   # box 已经在抠之前裁过了，别再裁一次
                versus[key] = panel
                continue
            cut = panel.get("cutout")
            if not cut or not Path(cut).is_file():
                raise ReelError(
                    f"cutout 版式的 {key} 格既没给 frame_at 也找不到抠图：{cut}\n"
                    "首选 `frame_at`：从**本场源片**抓一帧抠出来，衣服、光、球场"
                    "都是这场的；官方棚拍图退居兜底。\n"
                    "WTA：photoresources 的 <Name>-Torso_<wta_id>.png?width=3000；"
                    "ATP：赛事域名的 /-/media/alias/player-gladiator-image/<atp_id>。\n"
                    "**这个球员根本没有官方抠图、源片里也挑不出近景，就退回 "
                    "`layout: diagonal` 的照片版**（账号所有者定的兜底）——"
                    "别拿头像凑，见 versus_poster.py 里同一处的说明。")
    else:
        for key in ("top", "bottom"):
            side = dict(versus[key])
            side["image"] = _grab(side, key)
            versus[key] = side
    _remember()
    payload = dict(cover) if layout == "solo" else {**cover, "versus": versus}
    return payload, layout


#: 抠图模型。三个都试过并把 alpha 摊在棋盘格上看边：u2net 和 u2net_human_seg
#: 把锦织圭的发梢切平了一条，isnet 保住了。
CUT_MODEL = "isnet-general-use"
#: 抠出来的东西至少要占裁切框这么大，否则当成「没抠到人」。
#: 6% 是从已知好素材倒推的：官方半身抠图占 65%，本场人物近景同一量级，
#: 而抠到一条球拍残影只有百分之几——两者隔着一个数量级，门槛落在中间。
CUT_MIN_SHARE = 0.06


#: 发丝/背景对比度预警门槛（RGB 欧氏距离，0~441）。**未经真实事故帧验证过的
#: 起始值**，不是从黄泽林那次实测反推的——那张帧没有留存。低于这个数打一句
#: 警告，高多少算「安全」还需要下次真撞上这类帧时用真数据校一遍。
HAIR_BG_CONTRAST_WARN = 40.0


def _hair_background_contrast(im, cut, sample_width_frac: float = 0.3) -> float | None:
    """沿头顶 alpha 边界采样，比较发丝区域和紧邻背景的 RGB 距离。

    对应黄泽林那次真实事故：白色发带压在白色背景大字上，`post_process_mask`
    把头顶一起切掉，人变成了光头——`pick_cover_frames.py` 的四条闸门里没有
    一条查"头和背景撞不撞色"，是渲出来才发现的。

    **这只是预警，不是硬闸**：`share < CUT_MIN_SHARE` 那道闸已经卡住"抠空了"，
    这条卡的是"抠是抠到了，但头顶那圈可能被吃掉"——仍然要求渲出来人眼终审，
    只是把这条线索从"渲染完才发现"提前到抠图这一步就打出来。

    `im` 是抠图**之前**的原始裁切帧（RGB，还留着真实背景色）；`cut` 是抠图
    **之后**的结果（RGBA，alpha 标出哪里是人）。两者尺寸必须一致。
    """
    import numpy as np  # noqa: PLC0415

    alpha = np.array(cut.getchannel("A"))
    rgb = np.array(im.convert("RGB"))
    h, w = alpha.shape
    opaque = alpha > 16
    cols_any = np.where(opaque.any(axis=0))[0]
    if cols_any.size == 0:
        return None
    # 头顶附近取不透明区域横向中段那一截，别用最左/最右——容易碰到手或球拍，
    # 那不是"头顶"，采出来的对比度和这次要查的事情无关。
    lo, hi = int(cols_any.min()), int(cols_any.max())
    span = hi - lo
    c0 = lo + int(span * (0.5 - sample_width_frac / 2))
    c1 = lo + int(span * (0.5 + sample_width_frac / 2))
    if c1 <= c0:
        c0, c1 = lo, hi + 1
    band_cols = slice(max(c0, 0), min(c1, w))

    rows_any = np.where(opaque[:, band_cols].any(axis=1))[0]
    if rows_any.size == 0:
        return None
    top = int(rows_any.min())

    bg_rows = slice(max(0, top - 12), max(0, top - 2))
    hair_rows = slice(top + 2, min(h, top + 12))
    bg_px = rgb[bg_rows, band_cols].reshape(-1, 3)
    hair_px = rgb[hair_rows, band_cols].reshape(-1, 3)
    if bg_px.size == 0 or hair_px.size == 0:
        return None
    return float(np.linalg.norm(bg_px.mean(axis=0) - hair_px.mean(axis=0)))


def _cut_person(source: Path, panel: dict, tag: str, workdir: Path,
                scratch: Path | None = None) -> str:
    """从本场源片抓一帧、裁出人、抠掉背景 —— 封面人物的首选来源。

    **为什么不用官方棚拍图**：棚拍的衣服、光、背景都跟这场球没关系，压在本场
    画面上像两张贴纸。账号所有者的原话：「因为更贴近比赛的服装，感觉会更好，
    用之前资料就有点脱节」。

    顺带还赢在分辨率，这个能量（模板槽位 634px）：

        ATP 官方棚拍 裁到胯   265×410   → 1.55× **放大**
        本场抽帧              660×1040  → 0.61× 缩小

    看着"正规"的棚拍图其实是全套素材里最软的一档。

    挑哪一帧交给 `tools/pick_cover_frames.py`（判据：正脸或稍微侧脸、上半身
    直立、表情读得出），**挑完要打开看**——谁是谁、表情对不对题机器判不了。

    `box` 是 0~1 的裁切框，作用在**源帧**上，抠之前裁。它有两件事要做：
    少给模型无关像素（alpha 干净得多），以及把转播叠加物排除掉——记分条在
    左下、台标在右上，它们不是人，但离人近的时候会被一起圈进来。
    """
    from PIL import Image  # noqa: PLC0415

    # **抠好的那张进仓库（`workdir` = `cover_src/`），抠之前那张原帧不进。**
    # 原帧是纯中间物：几 MB、只在报错时有用，而抠好的那张是本地渲海报的输入。
    # 它落在 outdir 根上，让「丢掉不进仓库的中间物」那条 `_versus_*` 照旧接住它。
    workdir.mkdir(parents=True, exist_ok=True)
    raw = (scratch or workdir.parent) / f"_versus_raw_{tag}.png"
    out = workdir / f"{tag}.png"
    with stage(f"VS 抠帧 {tag}"):
        run("ffmpeg", "-y", "-hide_banner", "-loglevel", "error",
            "-ss", f"{float(panel['frame_at']):.2f}", "-i", str(source),
            *conform_vf_args(source),
            "-frames:v", "1", str(raw))
        im = Image.open(raw).convert("RGB")
        box = panel.get("box")
        if box:
            if len(box) != 4:
                raise ReelError(f"VS {tag} 的 box 要四个数 [x0,y0,x1,y1]（0~1）：{box}")
            w, h = im.size
            im = im.crop((round(box[0] * w), round(box[1] * h),
                          round(box[2] * w), round(box[3] * h)))
        from rembg import new_session, remove  # noqa: PLC0415

        # **`post_process_mask=True` 不能省。** 不加的时候深色球衣压在深色背景墙上
        # （锦织圭那格）会留**一整块方底**，渲到海报上是一个看得见的矩形边。
        # 加上之后三个模型的 alpha 全干净——那不是模型不行，是后处理没开。
        cut = remove(im, session=new_session(CUT_MODEL), post_process_mask=True)
        bbox = cut.getbbox()
        if not bbox:
            raise ReelError(
                f"VS {tag} 抠出来是空的：{panel['frame_at']}s 那一帧里没找到人。"
                "换一帧，或者用 tools/pick_cover_frames.py 重挑。")
        # **「抠出来是空的」有两种，`getbbox()` 只拦得住一种。** 完全透明它拦得住；
        # 抠到一条球拍残影、一道边线，bbox 非空，于是**一路绿到底**——render
        # success、`check_reel_landed` 0 项不合格、海报上人没了。2026-08-01 黄泽林
        # 那张就是这么出去的（138.14s 那一帧，左格只剩背景和一道白线）。
        # 又一次「兜底出事的时候不吭声」。
        #
        # 判据用**不透明像素占裁切框的比例**：人物近景是一大块，残影是一条线。
        # 门槛 6% 是从已知好素材倒推的——官方半身抠图 65%，本场近景同一量级，
        # 中间隔着一个数量级。比例照常打进日志，这样下次调门槛有数可依
        # （「检查工具要把不合格的也列出来」）。
        alpha = cut.getchannel("A")
        opaque = sum(n for v, n in zip(range(256), alpha.histogram()) if v > 16)
        share = opaque / float(im.size[0] * im.size[1])
        if share < CUT_MIN_SHARE:
            raise ReelError(
                f"VS {tag} 抠出来只有裁切框的 {share:.1%}（要 ≥{CUT_MIN_SHARE:.0%}）"
                f"——{panel['frame_at']}s 那一帧多半抠到了球拍或边线，不是人。\n"
                "换一帧（挑**头部和背后背景对比强**的那种），或者退回官方抠图："
                'top/bottom 写 {"cutout": "assets/players/<...>.png"}。')
        contrast = _hair_background_contrast(im, cut)
        cut = cut.crop(bbox)
        cut.save(out)
    print(f"    [封面素材] {tag} 新抠 {out.name}（抽帧抠图 {panel['frame_at']}s"
          f" → {cut.size[0]}×{cut.size[1]}，占裁切框 {share:.1%}）")
    if contrast is not None and contrast < HAIR_BG_CONTRAST_WARN:
        print(f"    [封面素材] ⚠️ {tag} 头顶和背景颜色接近（RGB 距离 {contrast:.0f}，"
              f"门槛 {HAIR_BG_CONTRAST_WARN:.0f}）——像黄泽林那次白发带压白背景，"
              "发丝可能被抠掉了一圈，渲出来务必看一眼头顶轮廓")
    raw.unlink(missing_ok=True)
    return str(out)


def _still_to_clip(still: Path, dest: Path, seconds: float = COVER_SECONDS) -> Path:
    """封面静图 → 一小段带静音轨的视频，接进片头。

    静音轨是**占位**：封面那句旁白和其他段一样，在最后混音那一步按 `adelay=0`
    叠上去。这儿要是也塞一路音频，就成了「补位的静音盖住真音轨」那个老毛病。

    ⚠️ **`-pix_fmt yuv420p` 不保证 `color_range=tv`。** 采访片那条线
    2026-08-22 出过一次：封面是 JPEG 静图，`-pix_fmt yuv420p` 只管 4:2:0
    色度采样、不管量程，ffmpeg 的 mjpeg 解码器会把 JPEG 天生的满量程
    （full-range）带出来，libx264 照样能把 `full_range=1` 写进 SPS 的
    VUI——视频号在满量程标记的流上抓不出封面帧，画面本身却播放正常。
    这条线当时实测拉下来的成片没有中招（封面段量出来是干净的 `tv`），
    但命令形状和出事那条一模一样，不等它真的漂了才补——显式钉死，
    别指望 ffmpeg 自己推断对。
    """
    with stage("封面编码"):
        run("ffmpeg", "-y", "-hide_banner", "-loglevel", "error",
            "-loop", "1", "-i", str(still), "-f", "lavfi",
            "-i", f"anullsrc=channel_layout=stereo:sample_rate={AUDIO_RATE}",
            "-t", f"{seconds:.3f}",
            "-vf", f"fps={FPS_EXPR},setsar=1",
            "-c:v", "libx264", "-preset", PART_PRESET, "-crf", PART_CRF,
            "-pix_fmt", "yuv420p", "-color_range", "tv",
            "-c:a", "aac", "-b:a", "160k", "-ar", AUDIO_RATE,
            "-shortest", str(dest))
    return dest


def _chromium() -> str:
    """找 Chromium 只有一份出处：`tennislive.chromium`（review 路线 ⑥ 第一刀）。
    这里只把找不到翻译成 ReelError。"""
    from tennislive.chromium import require_chromium  # noqa: PLC0415
    try:
        return require_chromium()
    except FileNotFoundError as e:
        raise ReelError(str(e)) from e


# ⭐ 2026-09-03（review 路线 ⑥ 第二刀）：TTS 只有一份出处 `tennislive.video.tts`
# ——edge-tts 重试的那整套账（2026-08-13）和它的注释原样搬过去了，这儿只留
# 名字：判据（tests/test_reel_narration.py）按 `reel._EDGE_BACKOFF` /
# `reel.tts_one` / `reel._tts_one_uncached` 认，别处也这么调。
from tennislive.video import tts as _tts  # noqa: E402

_EDGE_BACKOFF = _tts.EDGE_BACKOFF
_EDGE_FATAL = _tts._EDGE_FATAL
_EDGE_RETRY = _tts._EDGE_RETRY
_exc_chain = _tts._exc_chain
edge_tts_verdict = _tts.edge_tts_verdict
_tts_content_key = _tts.tts_content_key


def _tts_one_uncached(text: str, path: Path, voice: str, rate: str,
                      pitch: str = "+0Hz", style: str = "", styledegree: str = "",
                      lead_pause: float = 0.0, *, error=None) -> list[dict]:
    """真正跑合成的那半截（`tts_one` 的缓存外逻辑）——失败抛 ReelError。"""
    return _tts._tts_one_uncached(text, path, voice, rate, pitch, style,
                                  styledegree, lead_pause, error=ReelError)


def tts_one(text: str, path: Path, voice: str, rate: str,
            pitch: str = "+0Hz", style: str = "", styledegree: str = "",
            lead_pause: float = 0.0) -> list[dict]:
    """合一条语音，落盘并返回词边界（带内容缓存：同文同参数不重合成）。

    抽出来是因为**封面也要配音**了：封面那句得在渲封面之前就合出来——封面停多久
    由它的长度决定（见 `cover_length`），不能等到 `synthesize()` 那一步。
    ⚠️ `synth=_tts_one_uncached` 按**名字**在调用那一刻取——判据打桩的就是这个名字。
    """
    marks = _tts.tts_one(text, path, voice, rate, pitch, style, styledegree,
                         lead_pause, synth=_tts_one_uncached, error=ReelError)
    # Strict frozen input materializes the audio and returns its actual marks;
    # it bypasses the synthesizer that normally writes this native sidecar.
    # Use the bundle's canonical JSON form so its marks hash remains inspectable.
    path.with_suffix(".words.json").write_text(
        json.dumps(marks, ensure_ascii=False, sort_keys=True,
                   separators=(",", ":"), allow_nan=False), encoding="utf-8")
    return marks


def synth_cover(spec: dict, outdir: Path, voice: str, rate: str,
                pitch: str = "+0Hz",
                ) -> tuple[Path | None, list[dict]]:
    """封面那句旁白。没写就返回 `(None, [])`——封面退回定长静止。

    **封面配音是「网球有故事」那条线的做法**（账号所有者定的）：那个栏目讲一个人，
    封面念的就是海报上那句钩子，封面停多久跟着它走。

    「赛场之上」不走这条：它是一场对决的赛报，封面是定长 1.2 秒的短亮相，
    立刻切进第一个回合——**停久了会被当成图片**。所以在这儿拦住，别让两条线
    互相牵动：赛场之上写了 `cover.narration` 直接报错，而不是默默把封面拉长。
    """
    text = str((spec.get("cover") or {}).get("narration") or "").strip()
    if not text:
        return None, []
    column = str(spec.get("column") or (spec.get("cover") or {}).get("eyebrow") or "")
    if "赛场之上" in column:
        raise ReelError(
            "「赛场之上」的封面不配音：它是定长 1.2 秒的短亮相，立刻切进第一个"
            "回合——停久了会被当成图片而不是视频。封面跟着配音走是「网球有故事」"
            "那条线的做法（那个栏目讲一个人，念的就是海报上那句钩子）。\n"
            "把 cover.narration 删掉；那句话要留，就放进第一段的 narration。")
    if not _PITCH_RE.match(pitch):
        raise ReelError(f"封面音高要写成 `+10Hz` / `-6Hz`，现在是 `{pitch}`")
    path = outdir / "voice_cover.mp3"
    with stage("封面配音"):
        # ⚠️ 喂 `speakable()` 之后那份，不是原文——合成器念的是它（〇→零、
        # 挑→选、硬地→硬帝、5-1→5比1）。屏幕上那份不动，字数 1:1。
        # pitch 默认 +0Hz。正文各段的 voice.pitch 盖不到封面，要一起抬就传进来。
        marks = tts_one(speakable(text), path, voice, rate, pitch)
    return path, marks


def cover_length(voice_path: Path | None) -> float:
    """封面停多久。

    **有配音就跟着配音走，没有才用定长。** 账号所有者定的：「这个栏目不要求
    〔固定几秒〕，随着配音切换吧」——封面那句话说完就切，不多停，也不半路截断。

    `COVER_TAIL` 是说完之后留的那口气：切得贴着最后一个字，末尾的辅音会被
    concat 的边界削掉，听着像卡了一下。0.25s 是「说完了」和「停顿」之间那一档。

    没有配音的片子（存量的赛场之上都是）退回 `COVER_SECONDS`，并且**要出声说
    走的是哪条路**——两条路的产物长得不一样，日志里不写就只能靠猜。
    """
    if voice_path is None:
        print(f"[封面] 没有配音，定长停 {COVER_SECONDS}s")
        return COVER_SECONDS
    spoken = probe_duration(voice_path)
    length = round(spoken + COVER_TAIL, 3)
    print(f"[封面] 跟着配音走：旁白 {spoken:.2f}s + 尾 {COVER_TAIL}s = {length:.2f}s")
    return length


def synth_outro(outdir: Path, voice: str, rate: str,
                pitch: str = "+0Hz") -> tuple[Path, list[dict]]:
    """片尾那句口播。**文本是常量，不从 spec 读**——见 `OUTRO_NARRATION`。

    和封面那句一样要**排在渲页面之前**：片尾停多久由它的长度决定
    （`outro_length`），不能等到 `synthesize()` 那一步。
    """
    if not _PITCH_RE.match(pitch):
        raise ReelError(f"片尾音高要写成 `+10Hz` / `-6Hz`，现在是 `{pitch}`")
    path = outdir / "voice_outro.mp3"
    with stage("片尾配音"):
        marks = tts_one(speakable(OUTRO_NARRATION), path, voice, rate, pitch)
    return path, marks


def outro_length(voice_path: Path, *, measure_tail: bool = False) -> float:
    """片尾停多久：口播说完 + `OUTRO_TAIL`，但**不短于动效自己要的那个下限**。

    两个数都可能是较大的那个，所以取 max 而不是选一个：
    - 口播 ~3.4s + 0.45s 尾 = 3.85s
    - 动效（最后一层 1.50s 起、淡 0.55s、再停 0.9s）= 2.95s

    换一把嗓子或改语速，口播那头会变；改动效节奏，另一头会变。**取 max 才
    两头都不会被截断**——写死一个数的话，其中一头一变就会悄悄切掉尾巴，
    而 ffmpeg 对这种越界从来不吭声。

    正常制作按完整 TTS 文件长度安排，不再用响度扫描裁定尾音终点。
    measure_tail=True 仅保留给显式特殊音频模式的旧消费者。
    """
    # Owner removed loudness/tail scans from normal production. Preserve the
    # entire actual TTS file; explicit legacy audio modes may request the old scan.
    spoken = ((_speech_tail_end(voice_path) or probe_duration(voice_path))
              if measure_tail else probe_duration(voice_path))
    spoken_need = round(spoken + OUTRO_TAIL, 3)
    motion_need = outro_page.min_length("赛场之上")
    length = round(max(spoken_need, motion_need), 3)
    who = "口播" if spoken_need >= motion_need else "动效"
    print(f"[片尾] 口播 {spoken:.2f}s + 尾 {OUTRO_TAIL}s = {spoken_need:.2f}s，"
          f"动效要 {motion_need:.2f}s → 取 {who} 的 {length:.2f}s")
    return length


def build_outro(outdir: Path, seconds: float, tail: float = 0.0,
                *, column: str = "赛场之上") -> Path:
    """渲片尾品牌页并合成动效，出一个 part_*.mp4。

    静音轨是**占位**，和 `_still_to_clip` 同一个道理：口播在最后混音那一步按
    `adelay` 叠上去。这儿要是塞进真音频，就是「补位的静音盖住真音轨」那个
    老毛病的镜像版。

    ⚠️ **编码参数必须和分段、封面完全一致**（`PART_PRESET`/`PART_CRF`/
    `AUDIO_RATE`/`FPS_EXPR`）——`concat` 那一步只认第一个文件的流参数，
    差一项就会拼出坏流，而它不报错。
    """
    master = outro_page.master_for(column)
    if master.is_file():
        dest = outdir / "part_outro.mp4"
        with stage("片尾母版转码"):
            run("ffmpeg", "-y", "-hide_banner", "-loglevel", "error",
                "-i", str(master), "-f", "lavfi", "-i",
                f"anullsrc=r={AUDIO_RATE}:cl=stereo",
                "-map", "0:v:0", "-map", "1:a:0",
                "-vf", f"fps={FPS_EXPR},setsar=1,tpad=stop_mode=clone:stop_duration={seconds + tail}",
                "-t", str(seconds + tail), "-c:v", "libx264",
                "-preset", PART_PRESET, "-crf", PART_CRF,
                "-pix_fmt", "yuv420p", "-c:a", "aac", "-b:a", "160k",
                "-ar", AUDIO_RATE, str(dest))
        return dest
    with stage("片尾渲染"):
        # **动效合成和解说片共用 `outro_page.render_clip`。** 两条线的编码参数
        # 不一样（这儿是中间产物的 `ultrafast`/`crf 12`，解说片按静图调），
        # 所以参数由调用方传——片尾必须和它要拼进去的那条流完全一致。
        #
        # 这条线**不把口播混进片段**：它在 `duck_filtergraph` 那一步和其他
        # 旁白一起 `adelay` 叠上去，闪避才管得到。
        dest = outro_page.render_clip(
            outdir, seconds,
            fps_expr=FPS_EXPR, fps=FPS, chromium=_chromium(),
            dest=outdir / "part_outro.mp4",
            audio_rate=AUDIO_RATE, preset=PART_PRESET, crf=PART_CRF,
            tail=tail, column=column,
            runner=lambda args, **kw: run(*args),
        )
    print(f"[片尾] {dest.name} {probe_duration(dest):.2f}s"
          f"（含 {tail}s 溶解底料）")
    return dest


# 一段画面里最多允许多少秒没人在说话。
#
# 账号所有者 2026-08-02：「不是补全的问题，我是说有些没有字幕了，给漏掉了」
# 「利用完整区域，整个里面去读一下」。按时间轴通读，jodar-fritz **68.7s /
# 185.4s（37%）屏幕上没有字**——不是字幕丢了，是那几秒没人在说话，集中在每段
# 后半截（短句配了长窗口）。
#
# **门槛卡「最长的一段空白」，不卡总占比。** 1~3 秒的空是句子之间正常的换气，
# 填满反而赶；难受的是一段连着 5~6 秒什么都没有。量出来的分布很干净：
#
#     补之前 jodar   最长一段 6.44s，>4s 的有 5 段
#     补之后 jodar   最长一段 2.89s，>3s 的 0 段
#     eala-pegula    最长一段 2.99s，>3s 的 0 段
#
# 4.0s 落在 2.99 和 5.03 之间，两头都不贴边。
MAX_SILENT_GAP = 4.0


def _protected_names(spec: dict) -> list[str]:
    """这条片子里不许被切开的专名：封面上印的那两个中文名 + 主角。

    出处只有 spec 一处（`cover.matchup` / `cover.subject`），**不另维护名单**——
    一个要靠人记着更新的名单，和一条常年红的检查是同一个毛病。
    """
    cover = spec.get("cover") or {}
    names = [str(p.get("name", "")).strip()
             for p in (cover.get("matchup") or []) if isinstance(p, dict)]
    names.append(str(cover.get("subject", "")).strip())
    for side in ("top", "bottom"):
        who = (cover.get("versus") or {}).get(side) or {}
        if isinstance(who, dict):
            names.append(str(who.get("name", "")).strip())
    # 两个字的名字太容易撞上普通词（「王」「张」），跟译名表那条一个道理
    return [n for n in dict.fromkeys(names) if len(n) >= 3]


def _word_splits(spec, segments, voices) -> list[tuple[int, str, list, list, str, list]]:
    """每段问一次合成器「你把这句话切成了哪些词」。

    ⚠️ **喂进去的必须是 `speakable()` 之后那份**——合成器念的是它，不是 spec 里
    写的那份。拿原文去 find token，「硬地」那种替换过的字一个都对不上。

    ⚠️ **要保护的名字也得换成念出来的样子**（2026-09-27 换字表扩到十几条之后）：
    名字里有字被换（「鲁塞」→「鲁赛」），拿原名去换过字的那份里找，一处都找不到，
    `word_split_report` 就当这段没有这个名字——**保护静默失效**。按字位从合成那份
    里切（`pronounce.spoken_forms`），两份字数 1:1。
    """
    from tennislive.video.pronounce import spoken_forms  # noqa: PLC0415

    out = []
    names = _protected_names(spec)
    for index, seg in enumerate(segments):
        text = (seg.narration or "").strip()
        if not text or index >= len(voices):
            continue
        marks = voices[index][1]
        if not marks:
            continue
        spoken = speakable(text)
        line, crossing, inside = word_split_report(
            spoken, marks, spoken_forms(readable(text), names))
        tokens = [t for t in (str(m.get("text", "")).strip() for m in marks) if t]
        out.append((index, line, crossing, inside, spoken, tokens))
    return out


def _print_word_splits(splits) -> None:
    """把切词摊开印进日志。**不拦，只报。**

    为什么不做成闸：跨边界这一类确实该改，但改法是重写句子（加逗号、换句式），
    是个编辑判断；而「专名内部切开」压根改不了。做成硬闸的下场是有人为了让它
    变绿去改一句本来很好的台词——和「判据宁可窄，不可宽」是同一条。
    """
    if not splits:
        print("\n[查切词] 这条 spec 没有拿到词边界（合成器没报，或者没有旁白）。"
              "\n  ⚠️ 空不等于没问题——拿一段已知有旁白的 spec 对一次再下结论。")
        return
    crossing = [(i, c) for i, _, c, _, _, _ in splits if c]
    inside = [(i, x) for i, _, _, x, _, _ in splits if x]
    singles = all_single_char_segments(
        [(i, text, toks) for i, _, _, _, text, toks in splits])
    print(f"\n[查切词] 合成器自己报的切词，{len(splits)} 段：")
    for index, line, _, _, _, _ in splits:
        print(f"  第 {index + 1:>2d} 段  {line}")
    if singles:
        print("\n⚠️ 整段每个 token 都是一个字，说明切词器没拿到上下文，"
              "这几段读音风险最高：")
        for item in singles:
            print(f"  {item}")
    from tennislive.zh.tts_fake_words import fake_token_hits  # noqa: PLC0415
    fake = [(i, hits) for i, _, _, _, _, toks in splits
            if (hits := fake_token_hits(toks))]
    if fake:
        print("\n⚠️⚠️ 切词里有**读音变了的假词**——这是合成器自己报的，不是猜的：")
        for index, hits in fake:
            for tok, why in hits:
                print(f"  第 {index + 1:>2d} 段  「{tok}」：{why}")
        print("  改法：换句式让那两个字不再相邻（`tennislive.zh.tts_fake_words`）。")
    if crossing:
        print("\n⚠️ 有 token 骑在人名的边界上——念出来会把名字和邻字连读成一个"
              "不存在的词：")
        for index, items in crossing:
            for item in items:
                print(f"  第 {index + 1:>2d} 段  {item}")
        print("  改法：名字前后加逗号，或者动词后面加「了」把它撑开"
              "（「赢斯特鲁夫」→「赢了斯特鲁夫」）。")
    if inside:
        print("\n（下面这些是人名内部被切开，每个字的读音不变，一般不用管）")
        for index, items in inside:
            for item in items:
                print(f"  第 {index + 1:>2d} 段  {item}")
    if not crossing:
        print("\n[查切词] 没有 token 骑在人名边界上。"
              "其余的切法要自己扫一眼上面那几行 `｜`。")


#: 真 TTS 比画面长多少算「装不下」——render、`--check-narration`、`--dry-run` 认账同一个数。
NARRATION_OVER_TOL = 0.12


def narration_overruns(segments, voices) -> tuple[dict, list[str]]:
    """量每段旁白的真实时长，把**超出自己那一段**的全列出来。

    抽出来是为了让它能**脱离 render 单独跑**（`--check-narration`）：这道闸
    比的是「TTS 时长 vs spec 里的段长」，**两样都不需要源片**。而想知道一条
    spec 的哪几段写长了，原来只能跑一趟 render——那会在通过的情况下**顺手渲
    出一条新成片并提交**，对已经发过的片子就是白白多一个 blob。

    量的是 mp3 的真实时长，不是 `words.json` 的末事件——后者**低估**，
    量出来是稳稳的 **0.83s**（见 `speech_seconds` 的推导）。
    """
    spoken_of: dict[int, float] = {}
    over: list[str] = []
    for index, (seg, (path, _marks)) in enumerate(zip(segments, voices)):
        if not seg.narration.strip():
            continue
        spoken_of[index] = probe_duration(path)
        if spoken_of[index] > seg.length + NARRATION_OVER_TOL:
            over.append(f"  第 {index + 1} 段：画面 {seg.length:.1f}s，"
                        f"旁白 {spoken_of[index]:.2f}s，超出 "
                        f"{spoken_of[index] - seg.length:.2f}s"
                        f"　「{seg.narration[:24]}…」")
    return spoken_of, over


# 情绪风格听着「过不过头」，不必只靠耳朵 -----------------------------------
# 2026-08-04 账号所有者问「成片音轨听着行不行——这个怎么评判？」，随后又
# 「我现在不方便听啊，你能帮分析选择么」。**「听着行不行」拆得开**：音高、
# 响度、语速三样都能量，只有音色和自然度量不了。这个函数报前三样。
#
# ⚠️ **一定要量原始语音，不能量成片。** 第一版拿混音后的 mp4 量，基线那条
# （fritz-jodar，edge-tts）**七段全部「散」**——现场声把自相关污染了，可信
# 0/7。而这里拿的是 `synthesize()` 刚落下的 mp3，一个现场声像素都没有。
#
# ⚠️ **自相关基频最容易犯倍频错误**（把 200 Hz 读成 100 或 400），而且它
# **不吭声**。所以每一行都带四分位距：分布**紧**才是真的，散成两坨的那个数
# 不作数，报告里明写出来，别让读的人拿一个坏数去下结论。
_F0_SR = 16000
_F0_LO_HZ, _F0_HI_HZ = 70, 350
# 四分位距超过中位数这个比例就判为「散」。0.45 是拿存量量出来的：带风格那两段
# 是 0.18~0.24，而被现场声污染的那些一律 0.6 以上，两档分得很开。
_F0_SPREAD_BAD = 0.45


def voice_prosody(path: Path) -> dict | str:
    """量一条语音的基频和响度。量不了就返回**一句说明为什么**，不返回裸的 None。

    ⚠️ 第一版返回 `None`，报告里印一句「量不了（有声帧太少或缺 numpy／ffmpeg）」
    ——十一段全是这一句，而那三个原因**出路完全不同**（装包 / 修命令 / 换素材）。
    一个笼统的解释盖住一个具体的 bug，这个仓库栽过很多次。现在每一条都自己说。
    """
    try:
        import numpy as np  # noqa: PLC0415
    except ImportError as exc:
        return f"没装 numpy（{exc}）"
    if not path.is_file():
        return f"文件不在：{path}"
    proc = subprocess.run(
        ["ffmpeg", "-v", "error", "-i", str(path), "-ac", "1",
         "-ar", str(_F0_SR), "-f", "s16le", "-"],
        capture_output=True, check=False)
    raw = proc.stdout
    if not raw:
        err = (proc.stderr or b"").decode("utf-8", "replace").strip()[:160]
        return f"ffmpeg 解不出音频（码 {proc.returncode}）{(' ' + err) if err else ''}"
    x = np.frombuffer(raw, "<i2").astype(np.float32) / 32768.0
    n, hop = int(0.040 * _F0_SR), int(0.010 * _F0_SR)
    frames = [x[i:i + n] for i in range(0, max(0, len(x) - n), hop)]
    if not frames:
        return f"音频太短：{len(x) / _F0_SR:.2f}s"
    rms = np.array([float(np.sqrt((f ** 2).mean())) for f in frames])
    # 只取有声帧：静音段的自相关是噪声，混进来会把中位数拖歪
    thr = max(float(np.median(rms)) * 0.5, 1e-4)
    lo, hi = int(_F0_SR / _F0_HI_HZ), int(_F0_SR / _F0_LO_HZ)
    pitches = []
    for frame, level in zip(frames, rms):
        if level < thr:
            continue
        frame = frame - frame.mean()
        auto = np.correlate(frame, frame, "full")[len(frame) - 1:]
        if auto[0] <= 0:
            continue
        auto = auto / auto[0]
        seg = auto[lo:hi]
        if not len(seg):
            continue
        # **取第一个够高的峰，不取全局最大**——全局最大常落在倍频下方，
        # 于是一把男声会被读成半个八度以下，而那个数看起来完全正常。
        peak = next((i + lo for i in range(1, len(seg) - 1)
                     if seg[i] > seg[i - 1] and seg[i] >= seg[i + 1]
                     and seg[i] > 0.35), None)
        if peak is None:
            best = int(np.argmax(seg))
            if seg[best] <= 0.30:
                continue
            peak = best + lo
        pitches.append(_F0_SR / peak)
    if len(pitches) < 12:
        return (f"有声帧太少：{len(frames)} 帧里只有 {len(pitches)} 帧定得出基频"
                f"（门槛 12）")
    arr = np.array(pitches)
    voiced = rms[rms >= thr]
    q1, q3 = (float(np.percentile(arr, 25)), float(np.percentile(arr, 75)))
    median = float(np.median(arr))
    return {"f0": median, "q1": q1, "q3": q3,
            "trusted": (q3 - q1) < median * _F0_SPREAD_BAD,
            "db": float(20 * math.log10(max(float(np.sqrt((voiced ** 2).mean())),
                                            1e-6)))}


def prosody_report(segments, voices, spoken_of: dict[int, float]) -> list[str]:
    """逐段报音高／响度／语速，并把**带风格的和不带的**摆在一起比。

    这是「情绪弧做出来没有」和「有没有做过头」唯一不用耳朵的答案。
    ⚠️ 它答不了**音色自不自然**——那一项没有仪器，只能听。报告末尾明写这句，
    免得一张全绿的表被读成「已经验过了」。
    """
    lines = ["", "[查韵律] 逐段音高／响度／语速（量的是**原始语音**，没有现场声）",
             f"{'段':>4}  {'风格':<26} {'字/秒':>6} {'基频Hz':>7} "
             f"{'四分位':>13} {'响度dB':>7}"]
    rows: list[tuple[int, str, float, dict | None]] = []
    for index, seg in enumerate(segments):
        if index not in spoken_of:
            continue
        # ⚠️ `Segment` 上是**平铺的四个字段**，不是一个 `voice` 字典。
        # 第一版写成 `seg.voice`＋`hasattr` 兜底——每段都取到空串，
        # 「带风格」那一组永远是空的，**而且不报错**。
        style = seg.voice_style
        rate = seg.voice_rate
        tag = f"{style}{' ' + rate if rate else ''}"
        chars = len([c for c in seg.narration if c.strip()])
        cps = chars / spoken_of[index] if spoken_of[index] else 0.0
        info = voice_prosody(voices[index][0])
        rows.append((index, style, cps, info if isinstance(info, dict) else None))
        if not isinstance(info, dict):
            lines.append(f"{index + 1:>4}  {tag:<26} {cps:>6.2f} "
                         f"{'量不了':>7}　{info}")
            continue
        flag = "" if info["trusted"] else "  ⚠️散，这个数不作数"
        lines.append(f"{index + 1:>4}  {tag:<26} {cps:>6.2f} {info['f0']:>7.1f} "
                     f"{info['q1']:>6.1f}–{info['q3']:<6.1f} {info['db']:>7.1f}{flag}")

    styled = [r for r in rows if r[1]]
    plain = [r for r in rows if not r[1]]
    if styled and plain:
        def band(items, key):
            vals = [key(r) for r in items if key(r) is not None]
            return (min(vals), max(vals)) if vals else None
        f0 = lambda r: r[3]["f0"] if r[3] and r[3]["trusted"] else None   # noqa: E731
        db = lambda r: r[3]["db"] if r[3] else None                        # noqa: E731
        cps = lambda r: r[2]                                              # noqa: E731
        lines.append("")
        for name, items in (("带风格", styled), ("不带风格", plain)):
            f, d, c = band(items, f0), band(items, db), band(items, cps)
            lines.append(
                f"  {name:<5} {len(items):>2} 段 ｜ 基频 "
                + (f"{f[0]:.0f}–{f[1]:.0f} Hz" if f else "全部不可信")
                + (f" ｜ 响度 {d[0]:.1f}–{d[1]:.1f} dB" if d else "")
                + f" ｜ 语速 {c[0]:.2f}–{c[1]:.2f} 字/秒")
        lines.append("  ⚠️ **响度**是判「吵不吵」的那一维：风格拉高音高不等于"
                     "拉高音量，两个要分开看。")
    lines.append("  ⚠️ 这张表答不了**音色自不自然**——那一项没有仪器，只能听。")
    return lines


def silent_stretches(segments, spoken_of: dict[int, float]) -> list[str]:
    """反过来的那一半：哪几段**空得太久**。

    和 `narration_overruns` 量的是**同一个数**，只是看另一头——余量为负是旁白
    写长了，余量太大是这一段大半时间没人在说话。这个数一直印在
    `mode=narration` 的输出里（「余量 +6.44s」），只是被当成「还很宽裕」读了，
    **没有人把它读成「这里有六秒半的哑场」**。

    所以这一条不要新数据、不要新一趟渲染：`mode=narration` 1 分 45 秒跑完就能
    回答，而它以前只回答一半。

    没有旁白的段不算——那是**故意**留给现场声的（见「有原声的片子：说话时压，
    不说话时放开」），不是忘了写。
    """
    idle: list[str] = []
    for index, seg in enumerate(segments):
        if index not in spoken_of:
            continue                      # 整段没有旁白：留给现场声，故意的
        gap = seg.length - spoken_of[index]
        if gap > MAX_SILENT_GAP:
            idle.append(f"  第 {index + 1} 段：画面 {seg.length:.1f}s，"
                        f"旁白只说了 {spoken_of[index]:.2f}s，"
                        f"**{gap:.2f}s 没人在说话**"
                        f"　「{seg.narration[:24]}…」")
    return idle


# 离线估旁白长度 -----------------------------------------------------------
# CLAUDE.md 里那个「`字数 × 0.23 + 句读 × 0.25 + 0.3`，再留 0.3 秒余量」是拍
# 出来的，而且**错得有方向**：它把长段估得太长（gea-shapovalov 第 5 段 91 字
# 估 21.4s，实测 16.7s），把短段估得太短。照它排段，长段会白白留出五秒空白，
# 短段则要等六分钟的 render 才知道装不下。
#
# 现在的系数是**从已发的成片里拟合出来的**，判据留在 `test_match_reel.py`：
#
#   样本：`specs/reels/*.json` 每一段旁白 × 它自己那份 `voice_NN.words.json`，
#         **按内容认领**（事件文本拼起来必须等于这段旁白去掉标点的样子）——
#         只比个数会被跨次重渲留下的旧文件骗过去，CLAUDE.md 记过这个坑，
#         这一轮真剔掉了 9 段对不上的。剩下 168 段、15 条 spec。
#   口径：闸量的是 **mp3 时长**，而 `words.json` 只到最后一个词末。两者的差
#         从 10 条有 `render.json` 的片子里反解出来（字幕末 − 词末，120 段）：
#         **min +0.800 / 中位 +0.829 / max +0.851**——常数得不像话，就是
#         edge-tts 结尾那段固定静音。它并进了下面的 `SPEECH_TAIL`。
#   拟合：0.1594·字 + 0.4248·句读 + 0.751，取整成下面三个数残差几乎不变。
#
# ⚠️ **这仍然是估，不是闸。** 残差范围 −1.28 ~ **+1.44** 秒，所以它只能回答
# 「估得再乐观也装不下」这一种问题；「差不多刚好」一律要 `--check-narration`
# 拿真 TTS 判。系数是按 `zh-CN-YunxiNeural +6%` 量的，换音色或语速要重量。
#
# ⭐⭐ 2026-08-15：**系数按 Azure 重拟合了一次，而漂的不是模型，是后端。**
# 下面那串「⚠️ 又低估了 1.5/1.63/1.75/2.07 秒」的加注一路把 `SPEECH_EST_ERR`
# 从 1.44 顶到 2.07，每一条都写着「中位数仍贴近 0，不是模型系统性偏差」——
# 这天中位数**走到了 −0.40**，正好撞上判据那条 `abs(mid) <= 0.4`。
#
# 按 `render.json` 的 `narration_backend` 把 718 段实测拆开，答案一眼可见：
#
#     backend=azure    n=580   中位 **−0.48**   均值 −0.52   最坏 1.93
#     没记 backend     n=138   中位 **+0.04**   均值 +0.05   最坏 1.42
#
# 也就是说**老系数对 edge-tts 一直是准的**（中位 +0.04），它只是从来没对
# Azure 校过；而 Azure 现在占了 81%，所以池化的中位数被拖过了线。
#
# ⚠️ **不是音色的锅，是后端的。** 同一把 `YunjianNeural`、同样 `+6%`：
#
#     edge-tts  YunjianNeural  n= 37  中位 **+0.13**
#     azure     YunjianNeural  n=542  中位 **−0.49**
#     azure     YunxiNeural    n= 38  中位 −0.43
#
# 同一个音色跨后端差 0.6 秒，而跨音色只差 0.06 秒——**控制变量做完了才敢动
# 系数**。这条正是上面 2026-08-11 那段猜到的（「Azure 天然比 edge-tts 快，
# 落差会随句子变长而放大」），只是那时只有一条样本，现在有 580 条。
#
# **拟合口径**：只取 `narration_backend == "azure"` 的 580 段最小二乘，
# 解出 `0.1655·字 + 0.3213·句读 + 0.4543`，取整成下面三个数之后
# **中位 −0.004、最坏 1.64**（老系数是 −0.48 / 1.93）。
#
# ⚠️ **为什么不是「按两个后端各留一套系数」**：`speech_seconds` 只有一个用途
# ——`--dry-run` 预判**这一段到了 runner 上装不装得下**，而 runner 走的就是
# Azure（`match-reel.yml` 注了 AZURE_SPEECH_*，`tts_one` 第一句就是
# `if azure_tts.available()`）。本地 `--check-narration` 跑的是**真** edge-tts，
# 不读这个估算。也就是说 **edge-tts 那套系数没有消费者**，留着只是好看。
# ⚠️ 而这次白烧过一趟 render 的正是这个方向：本地估「余量 3.74s、门槛 4.0s、
# 过」，Azure 上是 4.20s 当场撞哑场闸（`wangxiyu-timofeeva`，2026-08-15）。
# 系数偏长 → 以为说得满 → **少报哑场**，那是错的那一头。
#
# ⚠️ **换后端就要重拟合，别只挪 `SPEECH_EST_ERR`。** 哪个后端算数写在
# `SPEECH_FITTED_BACKEND` 上，判据按它挑产物——拿另一个后端渲的成片来校今天
# 的模型，得到的偏差是后端差，不是模型差。
#: 下面这组系数是拿**哪个 TTS 后端**渲出来的成片拟合的。`render.json` 的
#: `narration_backend` 和它对不上的产物，不能拿来校这个模型（差的是后端不是
#: 模型）。换后端要连这个名字一起改，判据会跟着换一批样本。
SPEECH_FITTED_BACKEND = "azure"
# ⚠️ **`tools/` 要自己挂上 `sys.path`，不能指望调用方顺手插过。**
# 直接 `python tools/build_match_reel.py` 跑时 Python 把脚本所在目录放进
# `sys.path[0]`，这条 import 从不出错；而测试里这个模块是按
# `tools.build_match_reel` 这个包名导入的，`tools/` 本身不在 `sys.path` 上
# ——**除非另一个测试文件恰好先插过它**（`test_preview_segments.py` 就插）。
# 于是它在 `-n auto --dist loadfile` 下红不红，取决于同一个 worker 里先跑到谁。
# 2026-09-12 量过：把 `tools/` 从 `sys.path` 拿掉，测试会按包名导入的 20 个
# tools 模块里**只有这一个 import 不动**，而同一天采访线那条
# （`interview_zh_tail`）已经真红在 CI 上了——同一类的两处，一处已经发作。
# ⚠️ 这几个是**模块级常量的再导出**，`speech_seconds` 一类在全模块到处用，
# 挪不进某一个函数，所以 insert 只能留在模块级（和 `draft_interview_spec.py`
# 那几行同一个形状）。⚠️ 写法跟这个文件别处一致（它没有模块级的 `ROOT`，
# 一律 `Path(__file__).resolve().parent`，那就是 `tools/`）。
sys.path.insert(0, str(Path(__file__).resolve().parent))
from reel_timing import (  # noqa: E402
    SPEECH_PER_CHAR,
    SPEECH_PER_LATIN,
    SPEECH_PER_PUNCT,
    SPEECH_TAIL,
    SPEECH_PUNCT as _SPEECH_PUNCT,
    SPEECH_QUIET as _SPEECH_QUIET,
    latin_word_letters,
    speech_seconds,
)
# 实测最坏的一段被低估 1.44s，取整留一点：小于这个数的差额不算数。
# ⚠️ 2026-08-08：`fonseca-ruud` 第 11 段「五比三，丰塞卡发球——拿下这一局，
# 比赛就结束。」（18 字 5 处标点，含一处破折号）真语音只说 4.22s，比离线估的
# 5.73s 短 1.51s——短句里标点占比最大，这条又比「momentum」那次更短更密。
# 这条片子已经自动推送过微信，不能为了措辞重渲；中位数仍贴近 0（模型没有系统性
# 偏差，只是这一条方差大），所以按 `SPEECH_EST_ERR <= worst + 0.5` 那条闸的
# 本意小幅调宽，不是把闸松掉。
# ⚠️ 2026-08-09：`swiatek-kostyuk` 第 3 段（39 字 5 处标点）真语音只说 7.46s，
# 比离线估的 9.09s 短 1.63s——同一个「短句/标点密集就被高估」的方向，只是这次
# 幅度更大。这条片子也已经自动推送过微信，不能为了措辞重渲。394 段实测的中位数
# 仍在 −0.28（远在 ±0.4 内，不是模型系统性偏差），所以同样按闸的本意小幅调宽。
# ⚠️ 2026-08-11：`cincinnati-story` 第 3 段（44 字 7 处标点，「这一盘，他一分
# 一分，把落后的比分又追了回来……」）真语音只说 8.98s，比离线估的 10.73s 短
# 1.75s——同一个方向，幅度又比 swiatek-kostyuk 那次大一点。这条片子当天就要
# 重渲（加证据卡），本可以顺手改短这句话让估算落回带子里，但**这句话本身没有
# 问题**——真渲已经验过装得下（YunjianNeural 实测 8.98s < 11.4s 窗口），为了
# 迁就一个离线估算去改一句没毛病的旁白，方向反了。479 段实测中位数仍贴近 0，
# 所以同样按闸的本意小幅调宽。
# ⭐ 2026-08-15：**这个数第一次往下走**（2.07 → 1.64）。上面那一串每次调宽都
# 是在给一个没对 Azure 校过的模型让路；系数按 Azure 重拟合之后（见它上面那段），
# 580 段实测最坏就是 **1.64**，带子按它收回来。**这不是把闸调松的反向操作，
# 是模型准了之后带子自然收窄**——「悬」那一档窄了，说明可信的区间大了。
# ⚠️ 2026-08-11（同一天，同一条片子，改写之后）：`cincinnati-story` 重做成
# 「125年历史全景」时第 3 段整句改写（补充了新的赞助方留驻25年那半句），
# 生产渲染真撞过一次哑场闸——本地`--check-narration`走的是 edge-tts（沙箱没
# Azure 密钥），而生产渲染实际走 Azure（`[TTS] Azure（风格 无）`），同一音色
# 同一语速，Azure 真实合成比 edge-tts 快 3%~7%（这个仓库第一次系统性记录到
# 这个后端差异，不是「音色名写错」那类旧坑）。补长这句话重渲之后（60字8处
# 标点），真语音 11.64s，比离线估的 13.71s 短 2.07s——比上一条记录又宽了
# 0.32s。这不是同一段话变糟了，是**系数本来就是按 edge-tts 校的**，Azure
# 天然比它快，落差会随着句子变长而放大。493 段实测中位数仍贴近 0（不是模型
# 系统性偏差），按闸的本意调到刚好盖住这条。
# ⭐⭐ 2026-08-31：**这次调宽的原因和以上每一次都不同——不是后端差，是模型缺
# 一维。** `chwalinska-townsend-us-open-2026-r1` 第 10 段（66 字 8 处标点）真语音
# **16.15s**，离线估 13.97s，差 **+2.18s**。而同一批 1979 段实测的中位误差是
# **+0.006s**——模型整体准得不能再准，超出带子的**只有这一段**（第二坏 1.64，
# 正是上一次定带子用的那条）。
#
# 差在哪：这一句里堆了九个数（三十六次／二十六分／十一次／六分／二十九比十／
# 三比四），实测 **0.245 秒每字**，而模型用的是 0.166。**`speech_seconds` 只看
# 字数和句读数，看不见「这一段有多少个数字」**——数字念出来比同样字数的白话慢
# 得多，而这一维不在模型里，**重新拟合系数抓不住它**（拟合只会把所有句子一起
# 往慢里挪，把 1978 段准的拖偏去迁就 1 段）。
#
# ⚠️ 没有改那句旁白，虽然那样也能让它落回带子：这几个数正是这条片子的落点
# （封面钩子讲的就是上网那一组）。上面 2026-08-11 那条写过同一件事——
# 「为了迁就一个离线估算去改一句没毛病的旁白，方向反了」。
#
# ⚠️ 代价照实说：带子宽了 34%，dry-run 判「估得再乐观也装不下」的门槛跟着松，
# 更多段会落进「悬」那一档。**而「悬」正是这次该出现的提示**——这一段当时报的
# 是余量 2.03s（在 1.64 的带子外，不提示），于是我没去跑 `--check-narration`，
# 白烧了一趟 render 才知道它超。带子盖住真实误差，那趟本来可以省下。
SPEECH_EST_ERR = 2.20


#: 死球之后留给结果和反应的尾巴（`find_point_ends.py --tail` 的默认值）。
#: 段尾落在死球**之前**，观众就不知道这一分归谁——而那是回合镜头唯一的作用。
POINT_TAIL = 1.2

#: 段尾之后这么近的翻牌不算「切在一分中间」：段尾正落在点与点的边界上时，
#: 记分条往往在紧接着的下一个镜头的第一帧才换成新比分（官方集锦点与点之间
#: 是溶解，见 tennis-video-craft「一分的边界根本不在 scene_cuts 里」）。
#: 0.3 秒 ≈ 溶解的一半再多一点——比它远的翻牌就是这一分真的还没打完。
POINT_END_EDGE_TOL = 0.3

#: 2026-09-19 把「段尾切在一分打完之前」做成硬闸那天，**已经发出去**的片子里
#: 仍会红的那些（消息收不回来，按「已发的不重渲」豁免）。
#:
#: ⚠️ **只许减不许加**，表自带自检（`test_段尾切在一分打完之前_新片子是硬闸`）：
#: 每个 slug 的 spec 必须还在；probe 在盘上的话还必须真的仍然会红——修好了
#: 就该从表里删掉，不然它会悄悄替新的违规兜底。
#:
#: ⚠️ 这张表的长度本身就是这条闸的价值证明：它只报不拦的那一个月里，
#: 这么多条片子带着「对局放一半戛然而止」发了出去，读者当众吐槽过两次。
_MID_POINT_LEGACY = frozenset({
    # 装闸那天全库扫出来的：53 份有 point_ends 的 probe 里 42 条 spec、270 段。
    # ⚠️ `shelton-tiafoe-us-open-2026-sf`（9/12 被读者吐槽后按「一分的完整弧」
    # 重剪的那条）**不在表里**——它一段都不命中，正说明这条判据量的是对的东西。
    "anisimova-eala",
    "berrettini-wawrinka-us-open-2026-r1",
    "bu-jodar-us-open-2026-r1",
    "bu-zhengmichael-us-open-2026-r2",
    "chwalinska-townsend-us-open-2026-r1",
    "cirstea-bartunkova",
    "cirstea-pegula",
    "eala-anisimova",
    "eala-pegula-final",
    "eala-stoiana-us-open-2026-r1",
    "fonseca-ruud",
    "fritz-jodar-final",
    "fritz-oconnell",
    "gauff-bejlek-cincinnati-2026-sf",
    "gea-van-de-zandschulp-us-open-2026-r4",
    "keys-bondar-us-open-2026-r2",
    "khachanov-blockx-us-open-2026-qf",
    "kostyuk-andreeva",
    "osaka-mertens-us-open-2026-r3",
    "rakhimova-krejcikova-us-open-2026-r1",
    "rublev-merida-us-open-2026-r2",
    "rybakina-gauff-us-open-2026-sf",
    "rybakina-osaka-us-open-2026-r4",
    "sabalenka-pegula-us-open-2026-sf",
    "swiatek-bouzkova-us-open-2026-r3",
    "swiatek-parry",
    "tien-monfils-us-open-2026-r2",
    "tsitsipas-fils-us-open-2026-r1",
    "wang-arango-us-open-2026-r1",
    "wangxiyu-keys",
    "wangxiyu-swiatek-us-open-2026-r1",
    "wangxiyu-timofeeva",
    "williams-kenin-us-open-2026-r1",
    "wong-paul-us-open-2026-r1",
    "wu-alcaraz-us-open-2026-r3",
    "wu-duckworth-us-open-2026-r2",
    "wu-walton-us-open-2026-r1",
    "zhang-fernandez-us-open-2026-r1",
    "zhang-sabalenka",
    "zheng-keys-us-open-2026-r3",
    "zheng-liutova-us-open-2026-r1",
    "zheng-pridankina-us-open-2026-q3",
})


def mid_point_findings(spec: dict, segments, probes: dict,
                       urls: dict) -> tuple[list[str], list[str]]:
    """段尾切在一分打完之前的判定，返回 `(硬, 软)`。probe_dry_run 的第 ③ 条。

    ⚠️⚠️ **账号所有者 2026-09-19 第四次说这件事：「记住视频剪辑要完整一分结束
    再切画面」**（前三次：2026-08 初「很多球没有播放完成就切到下一个了」、
    2026-08-19「剪辑的时候要等死球了再去切下一段视频，切记」、2026-09-12 读者
    当众吐槽「对局放一半戛然而止都不知道谁得分」）。前三次都落成了「只报不拦」，
    而第四次的来路正是那条只报不拦被我按「只报」放过去：`ruud-te` 那条
    dry-run 报了「猜过、还没人重跑」，我照旧发了。**一条报了三次都被放过去的
    软提示，和没有提示是同一回事。**

    判据：段尾之后 `(POINT_END_EDGE_TOL, POINT_TAIL × 2.5]` 秒内记分条翻了牌
    ——翻牌那一刻才是这一分被判死的时刻，段尾落在它前面就是观众看不出这分归谁。
    近于 `POINT_END_EDGE_TOL` 的翻牌不算：那是段尾正好切在点与点的溶解上、
    新比分出现在下一个镜头第一帧，本来就是对的。

    严格程度：

    | 谁写的 | 怎么办 |
    |---|---|
    | 手写的新 spec | **硬**——要么把 `end` 挪到翻牌之后再留 `POINT_TAIL`，要么在那一段写 `"point_end_ok": "<为什么>"`（看过缩略图墙，说清这一分为什么在段尾前就已经判死）认领 |
    | `_MID_POINT_LEGACY` 里已发的老片子 | 只报（已发的不重渲） |
    | 自动产的 spec（`_production.status == ready_for_render`） | 只报——那一头没有人写 `point_end_ok`，做成硬的会让自动链卡成「今天没有候选」 |

    数据来源：`point_ends`（人给的 `--scorebox`）优先，空着就用
    `point_ends_guess`（probe 按猜的框量的），报出来时标明是猜的。
    ⚠️ 为什么不像 `crosses_cut` 那次一样留在软的：那条的判据「跨没跨切点」
    对一半的合格段落都成立，做硬必然变成墙；这条的判据是「段尾之后不到三秒
    记分条翻了牌」，合格的段落（等到翻牌再切）**结构上不会命中**。
    """
    hard: list[str] = []
    soft: list[str] = []
    slug = str(spec.get("slug") or "")
    auto = (spec.get("_production") or {}).get("status") == "ready_for_render"
    strict = not auto and slug not in _MID_POINT_LEGACY
    raw_segments = spec.get("segments") or []
    for index, seg in enumerate(segments):
        if seg.image:
            continue
        probe = probes.get(urls.get(seg.source, "")) or {}
        ends = [float(t) for t in probe.get("point_ends") or []]
        guessed = False
        if not ends:
            ends = [float(t) for t in probe.get("point_ends_guess") or []]
            guessed = bool(ends)
        cut_mid = [t for t in ends
                   if seg.end + POINT_END_EDGE_TOL < t <= seg.end + POINT_TAIL * 2.5]
        if not cut_mid:
            continue
        nearest = min(cut_mid)
        raw = raw_segments[index] if index < len(raw_segments) else {}
        why = str((raw or {}).get("point_end_ok") or "").strip()
        where = "（按猜的记分条框量的）" if guessed else ""
        line = (f"  第 {index + 1} 段 end={seg.end:.2f}s 切在一分打完之前"
                f"——记分条在 {nearest:.2f}s 才翻牌{where}，观众看不出这分归谁；"
                f"end 至少要挪到 {nearest + POINT_TAIL:.1f}s（翻牌后再留 {POINT_TAIL}s 反应）")
        if why:
            soft.append(f"{line}\n    已认领 point_end_ok：{why}")
        elif strict:
            hard.append(f"{line}\n    这是硬闸（账号所有者四次重申「完整一分结束再切」）："
                        "改 end，或看过缩略图墙后写 `\"point_end_ok\": \"<为什么>\"` 认领")
        else:
            soft.append(line)
    return hard, soft


def claim_probes(spec: dict) -> tuple[dict[str, tuple[Path, dict]], list[str]]:
    """按**源片 URL** 认领已落库的 probe.json。返回 (url→(目录, probe), 没查成的源键)。

    ⚠️ **按 URL 认，不按 slug 或日期认。** 同一条 spec 会跨多个日期目录重跑，
    而 `probe.json` 自己记着它探的是哪条 URL——那才是内容身份。
    按 slug 认会在换了源片地址之后静静命中一份**别的片子**的切点，
    而那种错不报错（同一个坑源片缓存和 voice 文件都栽过）。

    **目录也要返回**：缩略图墙（`contact_*.jpg`）就躺在 `probe.json` 旁边，
    而 `preview_segments_local.py` 要去那儿取图。让它自己再 glob 一遍等于把
    这段认领逻辑抄第二份——两份必分叉，分叉的样子是「预览用的是 A 的切点、
    B 的画面」。
    """
    urls = dict(spec.get("sources") or {})
    if not urls:
        urls = {"": str(spec.get("source_url", ""))}
    found: dict[str, tuple[Path, dict]] = {}
    by_id: dict[str, tuple[Path, dict]] = {}
    from probe_sources import spec_url_for  # noqa: PLC0415
    for path in sorted(Path("output").glob("*/reel/*/probe.json")):
        try:
            data = json.loads(path.read_text(encoding="utf-8"))
        except (OSError, ValueError):
            continue                      # 坏的就当没有，别把 dry-run 带崩
        url = spec_url_for(data.get("url"), urls.values())
        if not url:
            continue
        if url == data.get("url"):
            found[url] = (path.parent, data)      # 后来的（日期靠后）覆盖先来的
        else:
            # Release 存档直链和 YouTube 地址是同一条源（`probe_sources.spec_url_for`）；
            # 按 spec 写的那个地址记，下游不用再换算。**只在没有精确认领时才用**：
            # 原地址探的那份可能带着人给的 --scorebox 量出来的死球时刻，后来按存档
            # 重探的一份没有——拿它盖掉会让段尾硬闸静静失明（eala-stoiana 那条就是）。
            by_id[url] = (path.parent, {**data, "url": url, "_probed_url": data.get("url")})
    for url, hit in by_id.items():
        found.setdefault(url, hit)
    missing = sorted(name for name, url in urls.items() if url not in found)
    return found, missing


def probes_for_spec(spec: dict) -> tuple[dict[str, dict], list[str]]:
    """`claim_probes` 的老口径：只要 probe 本身，不要目录。"""
    found, missing = claim_probes(spec)
    return {url: data for url, (_dir, data) in found.items()}, missing


#: 切点离段落边界多近就算「窗口对齐了源片自己的镜头边界」，不算中途换镜头。
#:
#: **量出来的**：20 条已发 spec、72 处未声明的跨切点，按「离最近那条边界多远」
#: 排开是 0.01 / 0.02×4 / 0.03 / 0.04×3 / 0.05 / 0.07 / 0.08 / 0.10 / 0.12，
#: 然后跳到 0.16。前面那一簇是 0~3 帧（25 fps 一帧 0.04s）——那正是
#: CLAUDE.md 说该做的事（「窗口本来就该切在源片自己的镜头边界上」）。
#: 0.15 落在 0.12 和 0.16 中间那道缝里。
CUT_EDGE_TOL = 0.15
# 回贴的开关在镜头中间翻转，判「那一刻算不算一个镜头切换」的容差。和
# `CUT_EDGE_TOL` 同一个量级、故意分开写：那个管「段体跨没跨切点」，这个管
# 「贴／不贴翻转得干不干净」，两件事以后可能各自要调。
BOARD_FLIP_TOL = 0.15


def silence_risk(seg_start: float, seg_end: float, speech_est: float | None,
                 spans) -> list[tuple[float, float, float, float]]:
    """一段窗口撞上源片静音区的账：`[(源lo, 源hi, 必红秒数, 大概率红秒数)]`。

    - `speech_est`＝这一段旁白的离线估（含 lead_pause）；None＝没有旁白
      （quote 段和纯画面段的音频就是现场声本身，静音区整个漏出来）
    - **必红**＝静音区里连「旁白按最长估」都盖不住的部分——最长估是 mp3 时长的上包络
      （`probe_audio.speech_ceiling` ＝ 离线估×1.10 ＋ SPEECH_EST_ERR，2026-09-28 按 main 上
      3921 段真 mp3 定的），超出它就没有任何合成结果救得回。⚠️ 这里拿**整个 mp3**（连尾巴
      那截静音）当「盖得住」，只会少报、不会多报
    - **大概率红**＝按点估盖不住的部分。点估的中位误差贴近 0
      （`test_离线估旁白长度要对得上真产物` 钉着），所以这一档是掷硬币偏输
    - 完全盖得住的不出现在返回值里——别拿它刷屏（哑场那道闸的老教训）
    """
    out: list[tuple[float, float, float, float]] = []
    covered_pt = float(speech_est) if speech_est else 0.0
    # 「最长估」走和数字静音重放同一个上包络（`probe_audio.speech_ceiling`，2026-09-28）：
    # 平移的 `est + SPEECH_EST_ERR` 盖不住 edge-tts 的长段（1595 段里 16 段超出，
    # 最坏 +4.85s），而「必红」对手写 spec 也是硬的——上包络只会让它更保守。
    import probe_audio  # noqa: PLC0415

    covered_max = (probe_audio.speech_ceiling(covered_pt, SPEECH_EST_ERR)
                   if speech_est else 0.0)
    for span in spans or []:
        lo, hi = max(float(span[0]), seg_start), min(float(span[1]), seg_end)
        if hi - lo < 0.5:
            continue
        off_lo, off_hi = lo - seg_start, hi - seg_start
        certain = max(0.0, off_hi - max(off_lo, covered_max))
        probable = max(0.0, off_hi - max(off_lo, covered_pt))
        if probable <= 0:
            continue
        out.append((lo, hi, certain, probable))
    return out


def silence_findings(spec: dict, segments, probes: dict,
                     urls: dict) -> tuple[list[str], list[str]]:
    """段窗口撞源片静音区的判定，返回 `(硬, 软)`。probe_dry_run 的第 ⑥ 条。

    严格程度按谁在另一头分：**自动产的 spec**（`_production.status ==
    "ready_for_render"`）连「大概率红」也算硬——那一头是模型，这儿改一句旁白
    或收一下窗口比烧一趟 8 分半的渲染便宜得多；**手写的 spec 只报不拦**，
    守住「哑场离线估只提醒、不拍板」的老规矩（f7b2501 那次软化）。
    「必红」（旁白按最长估也盖不住 ≥2 秒——足够压满一个 QC 计数的整秒）
    对谁都是硬的：那是确定性的渲后失败，让它跑完渲染只是多付 8 分钟学费。
    ⚠️ 「硬」只在 mode=render 那一趟算数：`probe_dry_run` 拿返回的硬伤过一遍
    `probe_audio.demote(…, mode_demoted())`，cover／narration／reattest 几趟照印不红
    （和 `digital_silence_check` 同一个口径）。这个函数本身不读环境变量。
    """
    import probe_audio  # noqa: PLC0415

    if reviewed_effects_mode.enabled(spec):
        return [], ["  本条获准保留击球效果声：效果轨审核、精确raw窗口与最终PCM由渲后硬闸核验"]
    if narrated_audio_mode.enabled(spec):
        return [], ["  获准中文旁白模式：源原声将被真实移除；最终TTS与零底轨由成片PCM核验"]
    hard: list[str] = []
    soft: list[str] = []
    strict = (spec.get("_production") or {}).get("status") == "ready_for_render"
    ests = {i: est for i, est, _room in narration_estimates(segments)}
    unmeasured: set[str] = set()
    for index, seg in enumerate(segments):
        if seg.image:
            continue
        probe = probes.get(urls.get(seg.source, ""))
        if probe is None:
            continue
        if "silent_audio" not in probe:
            # 老 probe 没量过——「没量」和「量过为空」不能长一样（每源报一次）
            if seg.source not in unmeasured:
                unmeasured.add(seg.source)
                soft.append(f"  源 {seg.source or '(主源)'}：音频静音区间还没量过"
                            "（老 probe）——重跑一轮 probe 就有")
            continue
        spans = probe.get("silent_audio")
        if spans is None:
            continue    # 源片没有音轨——silent_source 认领那道闸管，别重复报
        if not seg.narration.strip() and probe_audio.judges(
                seg, probe, _seg_bed_gain(seg, ducked=_mix_ducks(spec, segments))):
            continue    # 无旁白段按成片口径逐块重放（probe_audio），同一截别报两遍
        spoken = ests.get(index)
        for lo, hi, certain, probable in silence_risk(
                seg.start, seg.end, spoken, spans):
            where = (f"第 {index + 1} 段 {seg.start:.1f}–{seg.end:.1f}s："
                     f"源片 {lo:.1f}–{hi:.1f}s 是静音（≤-60dB）")
            if certain >= 2.0:
                hard.append(
                    f"  {where}，旁白按最长估也盖不住 {certain:.1f}s——渲后"
                    "数字静音闸**必红**。收窗口避开静音区，或把这段旁白写长")
            else:
                head = (f"  {where}，离线估旁白只说到段内 {spoken:.1f}s"
                        if spoken else f"  {where}，这一段没有旁白")
                msg = (f"{head}，大概率漏出 {probable:.1f}s 数字静音——渲后"
                       "静音闸大概率红（zheng-burel 那次就是这一类，先白烧了"
                       "一趟 8 分半的渲染才知道）。收窗口或把旁白写长")
                if strict:
                    hard.append(msg + "。自动产的 spec 按硬闸算：在这儿改一句"
                                      "比烧一趟渲染便宜")
                else:
                    soft.append(msg)
    return hard, soft


# **用户按精确 URL 逐条授权的低清源**，值是授权到的最低高度。不在这张表里的
# URL 写了 `source_quality_exceptions` 也过不了——不能用声明替别的素材降格。
#
# 第一条是 2026-08 郑钦文重剪那次；后三条是 2026-09-16 账号所有者为戴维斯杯
# 那条「网球有故事」授权的（原话：「给这条片子开 720p/档案授权」）——
# 戴维斯杯的官方影像档案（ITF 频道）highlights 一律只有 720p、没有全场重播，
# 1930 年代的英国百代新闻片只有 640×480，**这两档「等」也等不出 1080p**。
APPROVED_LOW_RES_SOURCES: dict[str, int] = {
    # 《规则里没有对不起》（netcord-apology-2026）1989 法网段：账号所有者
    # 2026-10-23 亲批 720p 短插（单片破例、仅本片仅此段），并批准路线 A 建
    # 集合源存档——Roland-Garros 官方全场 ZTPAUi0nFIs 最高 1280×720、全场
    # 文件 2.66GB 超 Release 单附件 2GiB 上限，runner 按锚点截原回放
    # [12330,12860] 拼成集合源（集合内时间轴 = 原秒 − 12330）。白名单只加
    # 这条存档 URL，不及于 YouTube 原址。
    'https://github.com/robertyang87/tennislive/releases/download/source-ZTPAUi0nFIs/ZTPAUi0nFIs.mp4': 720,
    # 《规则里没有对不起》（netcord-apology-2026）v2 2007 索德林段：账号所有者
    # 2026-10-23 v2 修复令六点名要 2007 温网纳达尔–索德林原场，并明示只有
    # 720/SD 时按 1989 同款落位；14:20 裁决再次确认。该场次无任何官方全场/
    # 集锦存档，现存最佳为 NBC/Olympics 专题片 yvJlyvAXEAc 中的 2007 温网
    # 原场闪回（640x360 SD），仅 seg38/39 两段 contain 短插。白名单只加这条
    # 存档 URL，不及于 YouTube 原址。
    'https://github.com/robertyang87/tennislive/releases/download/source-yvJlyvAXEAc/yvJlyvAXEAc.mp4': 360,
    'https://github.com/robertyang87/tennislive/releases/download/source-gxJAnyNbb64/gxJAnyNbb64.mp4': 720,
    # 《戈芬退役》（goffin-retirement-2026）段 1（2012 法网）：账号所有者
    # 2026-10-24 锁稿代决 2 批准该段用民间存档短插。2012 年该场无官方存档，
    # 比赛录像为粉丝转播存档（1280×720），赛后场内采访现存最佳 640×360。
    # 白名单只加这两条存档 URL，不及于 YouTube 原址。
    'https://github.com/robertyang87/tennislive/releases/download/source-fTJRqnouO-Q/fTJRqnouO-Q.mp4': 720,
    'https://github.com/robertyang87/tennislive/releases/download/source-xPViRXzqr9s/xPViRXzqr9s.mp4': 360,
    # 《戈芬退役》（goffin-retirement-2026）段 2（2014 基茨比厄尔）：2014 年
    # ATP 官方上传封顶 1280×720（决赛集锦与梅斯集锦均实测），无 1080p 版本；
    # 按同片代决 2 的白名单机制落位，仅段 2 短插。
    'https://github.com/robertyang87/tennislive/releases/download/source-ou674aWvv38/ou674aWvv38.mp4': 720,
    # 2026-10-18: owner approved this Wuhan final official long source: 可以用 720如果可以完整展示内容的话.
    'https://github.com/robertyang87/tennislive/releases/download/source-6407050487112/6407050487112.mp4': 720,
    # 2026-10-17: owner approved this exact Shanghai semifinal long source after
    # seeing the actual 3:4 720p preview: 允许本条用720p长版，保留完整关键过程.
    'https://github.com/robertyang87/tennislive/releases/download/source-shanghai-jodar-medvedev-2026-sf/6407012514112-1c5459904fb36909.mp4': 720,
    # 梅德韦杰夫 11 个名场面（medvedev-not-villain-2026）：账号所有者 2026-10-15 上传的
    # 制作交接文档逐条点名了这三条美网官方源（2019 颁奖、2021 决赛集锦、2023 颁奖），
    # 美网官方频道这三条最高一档都是 1280×720 @29.97，等不出 1080p。
    "https://www.youtube.com/watch?v=9CQYJlU5_Ew": 720,
    "https://www.youtube.com/watch?v=MEFpXBwnyQA": 720,
    "https://www.youtube.com/watch?v=6q9HMdjYpVg": 720,
    # 同一条片子 2026-10-16：账号所有者「针对这一条内容可以放开用非官方视频」——2017 温网扔硬币
    # 只有个人账号转载的 BBC 转播（手机翻拍，最高 1280×720）。
    "https://www.youtube.com/watch?v=UKZnd1EliAY": 720,
    # 霍达尔上海毛巾风波（jodar-towel-shanghai-2026）：账号所有者 2026-10-14「去找原视频，
    # 否则画面不对」——冲球童喊话与主裁警告官方集锦都没有，唯一完整的是 X @gerebit0 转发的
    # Tennis TV 转播录屏，最高 1206×652。spec 的 source_quality_exceptions 认领了它，这里补上白名单
    # （片子已经发了；缺这一行 main 上 test_每条spec的旁白都还估得下 一直红）。
    "https://github.com/robertyang87/tennislive/releases/download/reel-src-jodar-towel-shanghai-2026/xg.mp4": 652,
    # Sun–Lys Beijing2026: official highest rendition720p; conditional owner approval.
    "https://www.wtatennis.com/videos/4585115/junior-no-1-sun-xinran-advances-on-wta-debut-in-beijing-as-lys-retires": 720,
    "https://www.youtube.com/watch?v=-6Gv0033I2I": 720,   # 郑钦文重剪源
    "https://www.youtube.com/watch?v=qBtBKmKmQZc": 720,   # ITF：鲁德 v 埃切维里，挪威 v 阿根廷 2025
    "https://www.youtube.com/watch?v=E-MWVXF9ET0": 720,   # ITF：布德科夫·克耶尔 v 费恩利，挪威 v 英国 2026
    "https://www.youtube.com/watch?v=ogv43WCXQSo": 480,   # British Pathé：1933 戴维斯杯挑战轮新闻片
    # 德约回北京（djokovic-beijing-return）：账号所有者 2026-09-17「低清的视频可以用」
    "https://www.youtube.com/watch?v=TCB-Yj85A5E": 720,   # ATP 官方：2015 北京决赛集锦（片头奖杯底座刻名）
    "https://www.youtube.com/watch?v=V9mgmdBtbNc": 470,   # 2009 北京决赛集锦，854×470
    # 他自己的官宣视频（中网官方制作、他转发到 Instagram Story；X 用户 @pavyg 的转录，
    # 账号所有者 2026-09-17 亲自给的链接），720×960 竖版
    "https://x.com/pavyg/status/2100236978620928375": 960,
    # 鲁德 v 特日格乐（ruud-te-davis-cup-2026-wg1）：账号所有者 2026-09-19 直接给了
    # 这条 URL 说「做这个赛场之上」——ITF 官方频道 World Tennis 的戴维斯杯 highlights
    # 照旧只有 1280×720（yt-dlp -F 逐档查过，最高 398/609 两档都是 720p），等不出 1080p
    "https://www.youtube.com/watch?v=rhxnJFSz4Go": 720,
    # 海德 v 瓦林卡（heide-wawrinka-davis-cup-2026-wg1）：同一天、同一个频道、同一个
    # 形状——账号所有者 2026-09-19 直接给了这条 URL 说「看看这场瓦林卡的，很遗憾输了，
    # 做赛场之上」。`yt-dlp --dump-json` 逐档查过：232 / 609 / 247 / 398 四档并列最高，
    # 全是 1280×720，没有 1080p。
    "https://www.youtube.com/watch?v=MXHsmdEMbcc": 720,
    # 鲁内 v 迪米特洛夫（rune-dimitrov-davis-cup-2026-wg1）：同一批的第三条——
    # 账号所有者 2026-09-19 直接给了这条 URL 说「做这个赛场之上视频」。同一个
    # ITF 官方频道 World Tennis，同一个天花板：`yt-dlp -F` 逐档查过，视频档最高
    # 是 232 / 136 / 398 三条并列的 1280×720 @25fps，没有 1080p。
    # ⚠️ 这条源片和前两条还有一点不同：它**不是全场集锦**，是第三盘最后一局 ＋
    # 整个决胜抢七的近实时长片（722.5 秒），0.5 秒的记分条就读 `DEN 3 6 5 / BUL 6 3 6`。
    "https://www.youtube.com/watch?v=kwm7wpVFQzE": 720,
    # 约维奇卫冕瓜达拉哈拉（jovic-stearns-guadalajara-2026-final）的**颁奖礼**：
    # 账号所有者 2026-09-20 直接把这条链接发过来说「把这个也加上」。WTA 官方 X
    # 账号自己发的 26.5 秒颁奖片段（`Celebration time in Guadalajara! 🎉 #GDLOpen`，
    # oEmbed 级的 `uploader_id=WTA`），**1280×720 @25fps 就是 X 的天花板**
    # （`yt-dlp -J` 逐档查过：http-288 480×270 / http-832 640×360 /
    # http-2176 1280×720，没有更高的一档），而**颁奖画面在别处根本不存在**：
    # 这条线用的 WTA 官方 YouTube 单场集锦 308.29 秒，比赛画面到 ~257s、
    # 之后到 298s 是庆祝和转播图形，**整个颁奖礼一帧都没有**。
    # 也就是「等」也等不出 1080p 的那一档——和上面戴维斯杯那几条同一个形状。
    "https://x.com/WTA/status/2101474528798867839": 720,
    # 网球为什么要安静（crowd-noise-hindrance）：账号所有者 2026-09-25「分辨率不够没关系的，
    # 那一段是重要的证据，可以豁免」。美网官方频道 2017 纳达尔 vs 拉约维奇加长集锦
    # （关顶、纳达尔赛后说「太吵了听不见球」的那一场），probe 实测 1280×720 @29.97。
    "https://www.youtube.com/watch?v=T7cd71seygs": 720,
    # 普罗佐罗娃被强制退赛（prozorova-concussion-withdrawal-2026）：账号所有者 2026-09-26
    # 「要交代清楚来龙去脉，视频分辨率可以放宽」。双打里被高压球击中那一刻只有这条
    # X 上的转播片段（@kostekcanu status 2103471501211271209，X CDN 直链），
    # `yt-dlp -J` 逐档查过：480×270 / 640×360 / 1282×720，没有更高的一档；
    # WTA 官方 YouTube 和图库都没有这一分。
    "https://video.twimg.com/amplify_video/2103471133798612993/vid/avc1/1282x720/WpKIDtbreb2v0CHM.mp4?tag=14": 720,
    # 同一条片子的历史案例：汤森 2025 迈阿密（账号所有者 2026-09-26「汤森那个也加上吧」）。
    # 她那一周双打摔倒脑震荡的比赛没有集锦，这是同一站、同一周她单打的 WTA 官方
    # 集锦（《Zheng Qinwen vs. Taylor Townsend | 2025 Third Round Miami》），
    # probe 实测 1280×720，WTA 频道 2025 年这条就这一档。
    "https://www.youtube.com/watch?v=c9y75dSg4oU": 720,
    # 年龄限制（wta-age-eligibility-rule）：账号所有者 2026-10-09 要求用官方集锦
    # 替换字卡，点名 2019 温网高芙对大威廉姆斯。Wimbledon 官方频道这条 highlights
    # 的 avc1 最高一档就是 720p（144/360/720，没有 1080），等不出更高的。
    "https://www.youtube.com/watch?v=wdr7s10gUeE": 720,
    # 同一天后半句：「马德里、林茨、负哈勒普等没有 1080 的允许用官方 720p」。
    # 林茨决赛 V-3v8zgbc8Y：WTA 官方，Invidious 格式表 avc1 只有 144/360/720，没有 1080。
    "https://www.youtube.com/watch?v=V-3v8zgbc8Y": 720,
    # 2019 温网第四轮哈勒普淘汰高芙 DpmZnERUUSM：Wimbledon 官方，avc1
    # 144/240/360/480/720，没有 1080。片尾图形写着 6-3 6-3、HALEP。
    "https://www.youtube.com/watch?v=DpmZnERUUSM": 720,
    # 2023 马德里安德烈耶娃对林内特 qG9obm887Pc：WTA 官方集锦，已下到的文件是
    # 1280×720。2026-10-09 重列格式时 Invidious 返回 500、yt-dlp 被登录墙挡住，
    # 没有重新读到 1080 档。账号所有者已明确允许这条用官方 720p。若以后列出 1080，
    # 这条授权不再适用。
    "https://www.youtube.com/watch?v=qG9obm887Pc": 720,
    # 2026 中网孙心然对布克沙：WTA 页面没有 YouTube，播放器是 Brightcove
    # account 6041795521001 / videoId 6406166508112。yt-dlp -F 最高 1280×720
    # （http-2125k-720p），没有 1080。页面
    # https://www.wtatennis.com/videos/4586047/sun-xinran-16-stuns-bucsa-in-beijing-for-first-top-50-win-to-face-gauff-next
    "https://players.brightcove.net/6041795521001/te01Hqw71_default/index.html?videoId=6406166508112": 720,
    # 谢淑薇×詹皓晴美网不握手（hsieh-chan-handshake-feud-2026）：账号所有者 2026-09-26
    # 选「放宽到 720p」。美网女双第三轮那一场官方没发集锦（@usopen 频道最近 500 条逐条
    # 扫过，只有这对组合的 1/4决赛和詹皓晴首轮），网前没握手那一幕只有 X 上
    # @hsieh_n_wong 的转播片段（status 2097070765837541743，X CDN 直链），
    # `yt-dlp -J` 最高一档就是 http-2176 1298×720。
    "https://video.twimg.com/amplify_video/2097070560262119424/vid/avc1/1298x720/n05xE1nleDY12yvP.mp4?tag=14": 720,
    # 德约连续 21 个赛季（djokovic-21-seasons-2026）：账号所有者 2026-10-09
    # 先允许「没有 1080p 时可以用官方 720p」，同日又说大文件不要硬下，
    # 官方短集锦里找不到小体积 1080 时再用官方 720p。下面三条都是官方频道，
    # 本片实际核过的文件是 1280×720。
    # 澳网官方 2012 决赛集锦（对纳达尔，记分牌五盘）。已下到的成片是 720p。
    "https://www.youtube.com/watch?v=-kaaXz4IgrA": 720,
    # ATP 官方 2017 多哈决赛（奖杯、冠军介绍）。已下到的成片是 720p。
    "https://www.youtube.com/watch?v=_qFsD0_Cans": 720,
    # 温网官方 2022 决赛集锦（对克耶高斯）。这一条没有 1080，最高就是 720p。
    "https://www.youtube.com/watch?v=RO52Y8SOIUU": 720,
    # 同一条片子补上的官方 720p 短片。账号所有者 2026-10-09：没有小体积 1080
    # 时用官方 720p。下面六条本片核过的文件都是 1280×720。
    # 2010 北京决赛，Tennis TV 官方短片（对费雷尔）。
    "https://www.youtube.com/watch?v=i1LtteR8jd0": 720,
    # 2011 澳网决赛，澳网官方（对穆雷）。
    "https://www.youtube.com/watch?v=Ke_m8cYKb04": 720,
    # 2013 澳网决赛，澳网官方（对穆雷）。
    "https://www.youtube.com/watch?v=dOuCulN1aqg": 720,
    # 2014 印第安维尔斯决赛，BNP Paribas Open 官方（对费德勒）。
    "https://www.youtube.com/watch?v=59MAVH6OeKw": 720,
    # 2019 温网决赛，温网官方（对费德勒）。
    "https://www.youtube.com/watch?v=mnLdAeSXZv0": 720,
    # 2020 澳网决赛，澳网官方（对蒂姆）。
    "https://www.youtube.com/watch?v=0FsIdkTFLms": 720,
    # 2018 温网决赛，温网官方（对安德森）。这条下到的是 720p 画面，音轨被登录墙拦住。
    "https://www.youtube.com/watch?v=6Rnp8AtYIow": 720,
    # 《瓦林卡巴塞尔告别》（wawrinka-basel-farewell）费德勒视频致辞段：账号所有者
    # 2026-10-27 15:18 亲批登记 720p 例外。致辞由 SRF 录制、经 nau.ch 独家发布，
    # 公开载体只有 1280×720 网络版，两轮检索（SRF/SRF Sport/Blick/赛事官方）确认
    # 无更高清版本；该段是本片原声位 1、内容不可替代。白名单只加这条存档 URL，
    # 不及于 nau.ch 原址。
    'https://github.com/robertyang87/tennislive/releases/download/source-wawrinkafed/wawrinkafed.mp4': 720,
    # 《Walkover》（walkover-story-2026）费德勒 2014 总决赛场内宣布段：账号
    # 所有者 2026-10-30 亲批登记 720p 例外（原话：先查其他源，没有的话 720
    # 可以）。复查结论：Tennis TV 无场内宣布独立条目、ATP 官网无可检索的
    # 视频档案入口；本条为转播翻录存档（1278×720），是该历史画面现存最佳
    # 版本，本片原声位、内容不可替代。白名单只加这条存档 URL，不及于
    # YouTube 原址。
    'https://github.com/robertyang87/tennislive/releases/download/source-YFLvy8rLfiA/YFLvy8rLfiA.mp4': 720,
    # 《Walkover》（walkover-story-2026）v2 对齐重推·孙心然段换实拍：账号所有者
    # 2026-10-30 13:25 拍板本期全量对齐重推、孙段换实拍（原话widget选项「这期
    # 全量对齐重推，孙段换实拍」）。WTA 官网本场（2026 广州 R2 孙心然 vs
    # 蒂莫费娃）官方集锦 Brightcove 直链仅 1280×720 一档、无 1080p（中午复检
    # 实证，见制作目录 sources-wta-sun.md）；本段为本片核心实拍、内容不可替
    # 代。白名单只加这条存档 URL，不及于 WTA 原址。
    'https://github.com/robertyang87/tennislive/releases/download/source-wo26sunwta1/wo26sunwta1.mp4': 720,
    # 《中国赛季回顾》（china-season-review-2026）孙心然-布克沙段：2026-11-09
    # 源核查红旗更正取源——WTA 官网中网 R2 本场官方集锦（Brightcove
    # 6406166508112）实存，先前 spec 误记「无官方集锦」；官网仅 1280×720
    # 一档、无 1080p。按所有者「有视频尽量全部用视频」立规（2026-10-20 定）
    # 与本期红旗处理指令取用本场实拍（救破发点整分＋赛点整分原声），内容
    # 不可替代。白名单只加这条存档 URL，不及于 WTA 原址。
    'https://github.com/robertyang87/tennislive/releases/download/source-6406166508112/6406166508112.mp4': 720,
}


# 2026-10-04，锦织圭告别影片：用户明确说「低清的视频没有更好的源的话，
# 也可以保留，因为为了保持这个内容的充实性，可以保留」。只登记本片实际
# 核验过的原始 URL / 原生档位；不会把展示缩放写成原生高清，也不授予别的片子。
NISHIKORI_FAREWELL_LOW_RES_SOURCES: dict[str, int] = {
    "https://www.nicovideo.jp/watch/sm20856608": 720,
    "https://www.nicovideo.jp/watch/sm24415341": 480,
    "https://www.nicovideo.jp/watch/sm26897731": 360,
    "https://www.nicovideo.jp/watch/sm29448713": 360,
    "https://usopenvideo-a.akamaihd.net/2019/1586879401548367_0003_O_1280x720_3500kbps.mp4": 720,
    "https://usopenvideo-a.akamaihd.net/2016/20160907/USTP0000000000703150_0001_1280x720_3500kbps.mp4": 720,
    "https://www.tennistv.com/videos/2377777/the-road-to-the-2019-season-kei-nishikori": 720,
}

# Existing owner-approved Jodar episode records this exact 1206x652 source in
# its spec and docs/reviews/jodar-towel-shanghai-2026/final-review.md.
# Keep that approval episode-bound; other videos retain their native floor.
JODAR_TOWEL_LOW_RES_SOURCES: dict[str, int] = {
    "https://github.com/robertyang87/tennislive/releases/download/reel-src-jodar-towel-shanghai-2026/xg.mp4": 652,
}

# Existing owner media-source policy permits WTA's official 720p only after
# waiting a production cycle and checking the official YouTube channel again.
# For this episode the final was published 06:58 UTC; the 09:02 UTC channel
# inventory and 09:03 UTC actual HLS recheck still found no higher version.
# Evidence: data/evidence/siniakova-osaka-title-run-2026/source-quality-policy.json.
# The owner subsequently explicitly confirmed this episode: "720 的可以"
# (2026-10-25). The evidence retains the earlier wait and recheck; no approval
# was inferred from an unanswered question. Only these three sources qualify.
SINIAKOVA_OSAKA_2026_LOW_RES_SOURCES: dict[str, int] = {
    f"https://github.com/robertyang87/tennislive/releases/download/source-{video}/{video}.mp4": 720
    for video in ("6407221766112", "6407335181112", "6407369981112")
}

# 2026-10-29: owner explicitly answered “这场允许用官网720p继续”.
# Only this Guangzhou second-round film and its exact official source qualify.
# Native bytes/height remain checked before any display scaling.
SHI_GUANGZHOU_2026_LOW_RES_SOURCES: dict[str, int] = {
    "https://players.brightcove.net/6041795521001/te01Hqw71_default/index.html?videoId=6407534173112": 720,
}

# 2026-10-30: owner approved this match's official WTA source: “可以用 720”.
# The archive preserves the same Brightcove 6407657170112 bytes.
SUN_LIU_GUANGZHOU_2026_LOW_RES_SOURCES: dict[str, int] = {
    "https://players.brightcove.net/6041795521001/te01Hqw71_default/index.html?videoId=6407657170112": 720,
    "https://github.com/robertyang87/tennislive/releases/download/source-6407657170112/6407657170112.mp4": 720,
}

# The owner's current-session “可以用 720” preference also applies to the next
# requested WTA reel. Register this episode and these exact official bytes;
# do not turn the session preference into a global source-quality exemption.
SHI_TAGGER_GUANGZHOU_2026_LOW_RES_SOURCES: dict[str, int] = {
    "https://players.brightcove.net/6041795521001/te01Hqw71_default/index.html?videoId=6407661187112": 720,
    "https://github.com/robertyang87/tennislive/releases/download/source-6407661187112/6407661187112.mp4": 720,
}


# 2026-11-08: owner explicitly answered “允许本期使用官方720p（推荐）”.
# Only this biography and these four exact official archives qualify. The Hong
# Kong quarterfinal and 2018 interview remain native 1080p; no global waiver.
LIU_HONG_KONG_STORY_2026_LOW_RES_SOURCES: dict[str, int] = {
    f"https://github.com/robertyang87/tennislive/releases/download/source-{video}/{video}.mp4": 720
    for video in ("6408098837112", "6408057005112", "ruNe_9HKsFI", "c-H2LyM77z0")
}


# 2026-11-12: owner explicitly said “那你先用 720 的做吧” for this
# Svitolina–Muchova Finals reel after the original YouTube source was blocked.
# Preserve the native720p bytes; this is not a global source-quality waiver.
SVITOLINA_MUCHOVA_FINALS_2026_LOW_RES_SOURCES: dict[str, int] = {
    "https://players.brightcove.net/6041795521001/te01Hqw71_default/index.html?videoId=6408255435112": 720,
    "https://github.com/robertyang87/tennislive/releases/download/source-6408255435112/6408255435112.mp4": 720,
}


def source_quality_exceptions(spec: dict) -> dict[str, dict]:
    """按精确 URL 记录用户授权；保留原生分辨率，默认门槛仍是 1080p。"""
    declared = spec.get("source_quality_exceptions", {})
    if not isinstance(declared, dict):
        raise ReelError("source_quality_exceptions 必须是按精确源 URL 索引的对象")
    urls = set(spec_sources(spec).values()) if declared else set()
    for url, claim in declared.items():
        floor = APPROVED_LOW_RES_SOURCES.get(url)
        if url == "https://github.com/robertyang87/tennislive/releases/download/source-Jua1-8bq_KU/Jua1-8bq_KU.mp4":
            # 2026-11-30 owner: 画质可以接受, after the exact QF source
            # and its native 1280x720 resolution were disclosed.
            if spec.get("slug") != "italy-davis-cup-title-run-2026":
                raise ReelError("source_quality_exceptions 此720p授权仅限意大利2026戴杯夺冠之路")
            floor = 720
        if url in SVITOLINA_MUCHOVA_FINALS_2026_LOW_RES_SOURCES:
            if spec.get("slug") != "svitolina-muchova-finals-2026-group2":
                raise ReelError("source_quality_exceptions 此720p授权仅限斯维托丽娜–穆霍娃2026年终小组赛")
            floor = SVITOLINA_MUCHOVA_FINALS_2026_LOW_RES_SOURCES[url]
        if url in LIU_HONG_KONG_STORY_2026_LOW_RES_SOURCES:
            if spec.get("slug") != "liu-hong-kong-first-title-story-2026":
                raise ReelError("source_quality_exceptions 此720p授权仅限刘婧文2026香港首冠人物片")
            floor = LIU_HONG_KONG_STORY_2026_LOW_RES_SOURCES[url]
        if url == "https://github.com/robertyang87/tennislive/releases/download/source-6408062676112/6408062676112.mp4":
            if spec.get("slug") != "eala-sakkari-hong-kong-2026-sf":
                raise ReelError("source_quality_exceptions 此720p源授权仅限伊埃拉2026香港半决赛")
            floor = 720
        if url in SHI_TAGGER_GUANGZHOU_2026_LOW_RES_SOURCES:
            if spec.get("slug") != "shi-tagger-guangzhou-2026-qf":
                raise ReelError("source_quality_exceptions 此源授权仅限施晗2026广州1/4决赛")
            floor = SHI_TAGGER_GUANGZHOU_2026_LOW_RES_SOURCES[url]
        if url in SUN_LIU_GUANGZHOU_2026_LOW_RES_SOURCES:
            if spec.get("slug") != "sun-liu-guangzhou-2026-qf":
                raise ReelError("source_quality_exceptions 此源授权仅限孙心然2026广州1/4决赛")
            floor = SUN_LIU_GUANGZHOU_2026_LOW_RES_SOURCES[url]
        if url in NISHIKORI_FAREWELL_LOW_RES_SOURCES:
            if spec.get("slug") != "nishikori-career-farewell":
                raise ReelError("source_quality_exceptions 此档案低清授权仅限锦织圭生涯告别影片")
            floor = NISHIKORI_FAREWELL_LOW_RES_SOURCES[url]
        if url in JODAR_TOWEL_LOW_RES_SOURCES:
            if spec.get("slug") != "jodar-towel-shanghai-2026":
                raise ReelError("source_quality_exceptions 此源授权仅限霍达尔毛巾风波影片")
            floor = JODAR_TOWEL_LOW_RES_SOURCES[url]
        if url in SINIAKOVA_OSAKA_2026_LOW_RES_SOURCES:
            if spec.get("slug") != "siniakova-osaka-title-run-2026":
                raise ReelError("source_quality_exceptions 此源条件政策仅限西尼亚科娃2026大阪夺冠之路")
            floor = SINIAKOVA_OSAKA_2026_LOW_RES_SOURCES[url]
        if url in SHI_GUANGZHOU_2026_LOW_RES_SOURCES:
            if spec.get("slug") != "shi-yastremska-guangzhou-2026-r2":
                raise ReelError("source_quality_exceptions 此源授权仅限施晗2026广州第二轮")
            floor = SHI_GUANGZHOU_2026_LOW_RES_SOURCES[url]
        if floor is None or url not in urls:
            raise ReelError(f"source_quality_exceptions 未授权或未引用的源：{url}")
        if (not isinstance(claim, dict)
                or type(claim.get("min_height")) is not int
                or claim["min_height"] != floor
                or claim.get("approved_by") != "user"
                or not isinstance(claim.get("reason"), str)
                or not claim["reason"].strip()):
            raise ReelError(f"source_quality_exceptions 要写 min_height: {floor}、"
                            "approved_by: user 和非空 reason；仅限账号所有者按 URL "
                            "明确授权过的那几条（见 APPROVED_LOW_RES_SOURCES）")
    return declared


def check_native_quality_exceptions(spec: dict, paths: dict[str, Path]) -> None:
    """下载后、conform 前复核授权源；旧 probe 和展示放大不能掩盖低清下载。"""
    claimed = source_quality_exceptions(spec)
    urls = spec_sources(spec)
    for key, path in paths.items():
        claim = claimed.get(urls[key])
        if claim is None:
            continue
        w, h = probe_size(path)
        if h < claim["min_height"]:
            raise ReelError(f"源 {key or '(主源)'} 原生 {w}x{h}，"
                            f"低于明确授权的 {claim['min_height']}p")
        print(f"[源画质授权] {urls[key]} 原生 {w}x{h}；"
              f"用户明确授权最低 {claim['min_height']}p：{claim['reason']}；"
              "展示缩放不会增加源细节")


def probe_dry_run(spec: dict, segments: list["Segment"], *, legacy_loudness_checks: bool = False) -> bool:
    """拿已落库的 probe.json 查选段。返回 True 表示**有硬错**。

    | 查什么 | 出处 | 硬不硬 |
    |---|---|---|
    | 段落／`frame_at` 写过源片末尾 | `duration` | **硬** |
    | 段体跨镜头切点又没写 `crosses_cut` | `scene_cuts` | 只报，**按离边界多远排序** |
    | 溶解底料跨切点 | 同上 | 只报 |
    | 段尾切在一分打完之前 | `point_ends`／`point_ends_guess` | **新的手写 spec 硬**（2026-09-19，账号所有者第四次重申），老片子与自动 spec 只报——见 `mid_point_findings` |
    | 这条源片的死球时刻整个没量过 | `point_ends`／`scorebox_guess` | 只报，**见下** |
    | 源片分辨率不到 1080p | `height` | **硬**，2026-08-23 补的，见下 |
    | 段窗口撞源片静音区、旁白盖不住 | `silent_audio` | 必红的对谁都硬；大概率红的**自动 spec 硬、手写只报**（`silence_findings`）。⚠️ 和下一行同一个口径：硬的**只在 mode=render 那一趟硬**（`probe_audio.demote(…, mode_demoted())`），cover／narration／reattest 照印不红 |
    | 回贴开关和板对不上（开着却一帧板都没有／关着而板连着在） | `board` | 见 `probe_board.board_findings`（2026-09-27） |
    | 按成片口径重放 QC 的数字静音闸 | `audio_levels` | **无旁白段硬**；旁白尾巴按上包络也盖不住的**手写 spec 硬**、自动 spec 只报（2026-09-28），点估那一截只报并指到 `--check-narration`（那边按真语音，手写同样硬）；老 probe 没这一格只报并印重 probe 的原命令（`probe_audio`）。⚠️ 硬的几档**只在 mode=render 那一趟硬**（`probe_audio.mode_demoted`，和源片覆盖那道同一个口径），cover／narration／reattest 照印不红；render 自己在 TTS 之后按真语音再判一遍（`_render_silence_gate`） |
    | 源片没 probe | 按 URL 认领不到 | **新的手写 spec 硬**，存量／自动 spec 只报（`probe_sources`，2026-09-27） |
    | 多源尺寸／帧率对不上 | `width`／`height`／`fps` | **硬**——render 里 `check_sources_match` 的预演（`probe_sources`） |

    ⚠️ **1080p 那条 2026-08-18 就定了，实现晚了五天。** 「视频一定要选
    1080p 及以上的清晰度，如果没有的话就等」是账号所有者说得最重的一条，
    `probe.json` 早就记着 `height`，可这条闸一直没写——`--dry-run` 对
    720p 的源片完全不吭声。补的时候只查 `segments` 真正引用到的源，
    不碰封面（那边有自己独立的「官方高清实拍」闸，两件事分开）。

    ⚠️ **最后这一条是 2026-08-19 补的**（账号所有者：「剪辑的时候要等死球了
    再去切下一段视频，切记」）。`bouzkova-jovic` 那条 probe 时 `--scorebox`
    从没给过，`suggest_scorebox()` 猜到的候选只印在 probe 那趟 run 的日志里，
    没人再回头翻——`--dry-run` 对这一层原来完全不吭声。**现在猜到的候选存进
    `probe.json`（`scorebox_guess`），dry-run 把它翻出来当提醒**：有候选就说
    「猜过、还没人重跑一轮 probe 确认」，没有候选就说「猜不出记分条，段尾只能
    靠缩略图墙定」。⚠️ **仍然只报不拦**——道理和下面「死球那条同理」一样，
    `--scorebox` 给了也可能因为记分条滞后／镜头切走而检出为空，做成硬闸会
    重复 `crosses_cut` 那次的错。

    ⚠️ **只有第一条是硬的，而这是量出来之后改的。**
    我本来把「跨切点」也做成了硬闸——拿 20 条已发 spec 一扫，**10 条会红，
    72 处跨切点**（去掉边界对齐那 18 处还剩 54 处，从 0.16s 一直连到 8.28s）。
    那不是闸，是墙：这些片子都是审过发出去的，而 CLAUDE.md 明写着跨切点有时
    就是对的（两边都是同一个人，只是机位换了）。**做成硬闸的下场是可预见的**
    ——下一个人给所有段写上 `crosses_cut` 把它按掉，而那**正好毁掉它唯一想拦
    的那种情况**（整句旁白压在另一个人身上）。
    「一条常年红的检查和没有检查是同一个毛病」，而这条比那还糟一档。

    ⚠️ **死球那条同理不能做成硬闸。** `point_ends` 是**下限不是上限**——不给
    `--scorebox` 就是空的，检出也会漏（记分条会滞后、镜头切走时整块消失）。

    ⚠️ **一份都没查成要出声**，别让「没有 probe」和「全都合格」长得一样。
    """
    import probe_sources  # noqa: PLC0415

    quality_claims = source_quality_exceptions(spec)
    probes, missing = probes_for_spec(spec)
    # ⓪ 每条源都要先 probe（新的手写 spec 硬）——排在「一份都没认领上」之前，
    #    否则最该拦的那一类（一条都没 probe）会从下面那个早退里溜走。见 `probe_sources`。
    hard, soft = probe_sources.coverage_findings(spec, probes)
    # ⓪b 多源的宽高帧率：拿 probe 的数跑 render 里同一道 `check_sources_match`，
    #    别等源片全下完（中位 230 秒）才红——7 趟几何红都是这么烧掉的。
    #    ⚠️ 排在「一份都没认领上」的早退**之前**：每条源都没 probe、全靠
    #    `_no_probe_why` 带宽高帧率认领时，几何预演只有认领的数可比，早退会把它整个跳过
    #    （2026-09-28 修正轮）。
    hard.extend(probe_sources.geometry_findings(
        spec, probes, check_sources_match, ReelError)[0])
    if not probes:
        print("\n[查选段] **一份 probe.json 都没认领上**——这一段没查。\n"
              "  probe 把切点、死球、片长都算好并提交进仓库了，按源片 URL 认领；"
              "认不上多半是还没跑过 probe，或者 spec 里的 `source_url` 换过了。")
        if hard:
            print("\n[查选段] 下面这些**过不去**：\n" + "\n".join(hard))
        return bool(hard)
    print(f"\n[查选段] 认领到 {len(probes)} 份 probe.json"
          + (f"，**没查成的源：{missing}**" if missing else ""))

    urls = dict(spec.get("sources") or {}) or {"": str(spec.get("source_url", ""))}

    # ① 写过源片末尾。ffmpeg 的 `-ss`/`-t` 越界**不报错**，只安安静静出一段
    #    短的，而后面每一句旁白和字幕都跟着整体错位。
    #    ⚠️ **复用 render 那道闸的同一个函数**（`segments_over_source_end`）——
    #    这一条以前在这儿另写了一遍，少算了 `SEG_FADE` 那 0.18 秒的溶解底料，
    #    于是 dry-run 报「没有硬伤」而 render 在 runner 上红（run 680）。
    hard.extend(segments_over_source_end(
        segments,
        {seg.source: (float(probe["duration"])
                      if (probe := probes.get(urls.get(seg.source, "")))
                      and probe.get("duration") else None)
         for seg in segments}))
    for tag, spot in _cover_frame_spots(spec):
        probe = probes.get(urls.get(str(spot.get("source", "")), ""))
        if probe and probe.get("duration") \
                and float(spot["frame_at"]) > float(probe["duration"]):
            hard.append(f"  封面 {tag} 的 frame_at={spot['frame_at']}s "
                        f"超出源片末尾（{probe['duration']}s）")

    # ② 跨镜头切点。复用 render 那条路用的同一个函数——写两处必分叉。
    #    **按「离最近那条边界多远」排序**：越靠段落中间越可疑，靠边的那些
    #    是窗口对齐了源片自己的镜头边界（`CUT_EDGE_TOL`），根本不该提。
    straddling, unchecked, tail_cuts = segments_straddling_cuts(
        spec, list(probes.values()))
    mid: list[tuple[float, str]] = []
    for hit in straddling:
        for cut in hit["cuts"]:
            edge = min(cut - hit["start"], hit["end"] - cut)
            if edge < CUT_EDGE_TOL:
                continue                 # 窗口对齐镜头边界，这是对的做法
            mid.append((edge, f"  第 {hit['index'] + 1:>2} 段 "
                              f"{hit['start']:.2f}–{hit['end']:.2f}s 里第 "
                              f"{cut:.2f}s 换了镜头（离最近的边界 {edge:.2f}s）"
                              f"：「{str(hit['narration'])[:22]}…」"))
    for hit in tail_cuts:
        soft.append(f"  第 {hit['index'] + 1} 段的溶解底料跨了切点"
                    f"（段尾 {hit['end']:.2f}s 之后 {SEG_FADE}s 内）")

    # ③ 段尾切在一分打完之前——2026-09-19 起**新的手写 spec 是硬闸**，
    #    理由和边界见 `mid_point_findings`。
    m_hard, m_soft = mid_point_findings(spec, segments, probes, urls)
    hard.extend(m_hard)
    soft.extend(m_soft)

    # ④ 这条源片的死球时刻整个没量过——**只报不拦**，但要分清「没量」和
    #    「量出来是空的」（`probe.json` 里 `point_ends: []` 两种情况长得一样）。
    #    2026-09-19 起 probe 会按猜到的框顺手量一份 `point_ends_guess`，所以
    #    「猜到了候选、没人拿去重跑」这一档只剩老 probe 才会碰到；新 probe
    #    要么有数（猜的框），要么是「猜不出记分条」。
    #    bouzkova-jovic 那条是老的那种——猜到的候选埋在 probe 那趟的 run 日志
    #    里，没人再翻，`--dry-run` 当时对这一层完全没吭声。
    checked_sources: set[str] = set()
    for seg in segments:
        if seg.image or seg.source in checked_sources:
            continue
        checked_sources.add(seg.source)
        probe = probes.get(urls.get(seg.source, ""))
        if probe is None or probe.get("point_ends") or probe.get("point_ends_guess"):
            continue
        guess = probe.get("scorebox_guess")
        label = seg.source or "(主源)"
        if guess and probe.get("point_ends_guess") is None:
            soft.append(
                f"  源 {label}：死球时刻还没量过——probe 猜过 "
                f"--scorebox {guess}，还没有人拿它重跑一轮 probe 确认"
                "（老 probe；新 probe 会按猜的框自己量一遍）")
        elif guess:
            soft.append(
                f"  源 {label}：按猜的框 --scorebox {guess} 量过，一次跳变都没有"
                "——框多半猜错了，拿 score_*.jpg 对一眼再给一次 --scorebox")
        else:
            soft.append(
                f"  源 {label}：死球时刻还没量过，而且猜不出记分条在哪"
                "（可能没有常驻记分条，或者门槛卡严了）——段尾只能靠"
                "缩略图墙用眼睛定")

    # ⑤ **源片分辨率不到 1080p——硬闸。** 账号所有者 2026-08-18：「视频一定要
    #    选 1080p 及以上的清晰度，如果没有的话就等」。`probe.json` 早就记着
    #    `height` 字段，可这句话落地之后一直只停在「挑源时人自己看一眼
    #    `%(height)s`」——**判据算出来了，就是没有一处真的去比它**。
    #    和这个仓库反复栽过的「规矩写对了，实现是空的」是同一个形状
    #    （`is_registered`／`Match.tour`／`_cut_person` 那几处），只是这次
    #    是复盘时发现的，还没来得及先出一条错的。
    #
    #    ⚠️ **只查真正会被剪进片子的源**（`segments` 引用到的，`seg.image`
    #    那种静图段落跳过），不查 `_cover_frame_spots`——封面走的是完全独立
    #    的「官方高清实拍」硬闸（`cover_photo_problem`），和源片分辨率是
    #    两件事，混在一起会把没写 `frame_at` 的正常封面段落误判成缺分辨率。
    #    仅 `APPROVED_LOW_RES_SOURCES` 里按 URL 授权过的源可降到各自的那一档（720 或 480）。
    for source_key in sorted(checked_sources):
        probe = probes.get(urls.get(source_key, ""))
        if probe is None:
            continue
        height = probe.get("height")
        if height is None:
            continue
        claim = quality_claims.get(urls.get(source_key, ""))
        minimum = claim["min_height"] if claim else 1080
        if claim:
            print(f"[源画质授权] {urls[source_key]} 原生 {probe.get('width')}x{height}；"
                  f"用户明确授权最低 {minimum}p：{claim['reason']}")
        if int(height) < minimum:
            label = source_key or "(主源)"
            hard.append(
                f"  源 {label}：{probe.get('width')}x{height}，低于 {minimum}p——"
                + (f"用户只授权到原生 {minimum}p，更低清晰度仍然不合格。" if claim else
                   "「视频一定要选 1080p 及以上的清晰度，如果没有的话就等」，"
                   "不是拿这一版将就的退路。换一条更高清的源，或者等官方"
                   "发布更清晰的版本再回来。"))

    s_soft, d_soft = [], []
    if legacy_loudness_checks or not reel_source_audio_policy.normal_source_audio(spec):
        # 数字静音这一族（⑥ 和 ⑥b）硬的几档**只在 mode=render 那一趟硬**（cover／narration／
        # reattest 照印不红，时效第一、封面排最前）——和源片覆盖那道同一个口径
        # （`probe_sources.dry_run_mode`）。⑥ 那道老的「必红」原来漏在这个口径外面：
        # cover 那一趟照样被它挡住（集成第三轮 D1），现在两道走同一个 `probe_audio.demote`。
        import probe_audio  # noqa: PLC0415

        demoted = probe_audio.mode_demoted()
        # ⑥ 段窗口撞源片静音区——省掉「渲 8 分半才被 QC 静音闸判死」那一类返工。
        s_hard, s_soft = silence_findings(spec, segments, probes, urls)
        s_hard, s_soft = probe_audio.demote(s_hard, s_soft, demoted)
        hard.extend(s_hard)
        soft.extend(s_soft)
        # ⑥b 按成片口径重放数字静音闸：源片逐块响度 × 这一段的现场声增益，交给 QC
        #    自己的 `dead_seconds`（`probe_audio`）。无旁白段实测够得着就硬；旁白尾巴按
        #    上包络也盖不住的，手写 spec 硬（2026-09-28），点估那一截指到 --check-narration。
        d_hard, d_soft = digital_silence_check(spec, segments, probes, urls,
                                               demoted=demoted)
        hard.extend(d_hard)
        soft.extend(d_soft)

    # ⑦ 回贴的开关在镜头中间翻转——2026-09-13 补的，理由见
    #    `board_paste_flips_mid_shot` 的 docstring。**只报不拦。**
    flips_drawn, flips_broadcast = board_paste_flips_mid_shot(segments, probes, urls)

    # ⑧ 回贴：probe 逐帧量过的板对 spec 的每一段——render 会在哪一段红，0.2 秒就知道。
    from probe_board import board_findings  # noqa: PLC0415
    b_hard, b_soft = board_findings(spec, segments, probes, urls,
                                    profile=scoreboard_profile(spec, segments), tail=SEG_FADE)
    hard.extend(b_hard)
    soft.extend(b_soft)

    if mid:
        mid.sort(reverse=True)          # 越靠中间越可疑，排前面
        print(f"\n[查选段] {len(mid)} 处窗口中途换了镜头（**只报不拦**，"
              f"离边界不到 {CUT_EDGE_TOL}s 的已经滤掉——那是窗口对齐了源片自己的"
              "镜头边界，本来就该那样）。越靠段落中间越可疑，按这个排的：")
        print("\n".join(line for _e, line in mid[:8]))
        if len(mid) > 8:
            print(f"  …另有 {len(mid) - 8} 处更靠边的")
        print("  拿缩略图墙对一眼：两边还是同一个人就没事，写一句 "
              "`\"crosses_cut\": \"<为什么>\"` 挂账；"
              "**换了人就是整句旁白压在别人身上**，那要改窗口。")
    if flips_drawn:
        print(f"\n[查选段] {len(flips_drawn)} 处**人画的回贴窗口**在镜头中间翻转"
              "（**只报不拦**）——观众会看见板忽然多出／少掉名字那一截。"
              "板自己在那一刻淡出的话翻转看不见，去 `score_*.jpg` 对一眼：")
        print("\n".join(flips_drawn))
    if flips_broadcast:
        print(f"  另有 {len(flips_broadcast)} 处整段 true／false 的翻转也不在切点上"
              "——多半是转播自己撤了板、作者跟着分的段，翻转看不见。"
              "真要核就翻 `score_*.jpg`：" + "、".join(
                  line.strip().split("（", 1)[0] for line in flips_broadcast))
    if soft:
        print("\n[查选段] 另外这几条也只报不拦：")
        print("\n".join(soft))
    if unchecked:
        print(f"  ⚠️ 这几条源片的切点没查成：{unchecked}")
    if hard:
        print("\n[查选段] 下面这些**过不去**：")
        print("\n".join(hard))
        return True
    # 数字静音那一层没量（老 probe 没有 `audio_levels`）就别说它「没有硬伤」——
    # 「没查」和「查过没事」不许长一样（上面 soft 里那句会说清怎么补）。
    # 这一趟不是 mode=render、数字静音按实测会红的那几秒只报了：也别说成「没有硬伤」。
    unmeasured = any("逐 0.05 秒响度还没量过" in line for line in d_soft)
    deferred = any("数字静音只在 mode=render 硬" in line for line in (*s_soft, *d_soft))
    print("  选段这一层没有硬伤（片长、分辨率、几何"
          + ("；数字静音有几秒到 mode=render 那一趟会红，见上" if deferred else
             "；数字静音那一层没查，见上" if unmeasured else "；响度校验按用户要求移除" if reel_source_audio_policy.normal_source_audio(spec) else "、数字静音")
          + "）。**挑段仍然要看缩略图墙**——「近端是谁」「情绪对不对题」机器判不了。")
    return False



def measured_speech_ends(voices, spoken) -> dict[int, float]:
    """`{段序号: 真语音说到段内第几秒}`（`probe_audio.voice_speech_end`，QC 同一个量法）。

    `voices` 按**段序号**排——`synthesize` 给每一段都占一格，没旁白的段也占（所以
    `voices[i]` 就是第 i 段，不是第 i 条有旁白的段）；`spoken` 是 `narration_overruns`
    给的有旁白的段序号。解不出来的段不放进去：重放对它退回上包络，**不许**当成没说话。
    `--check-narration` 和 render 共用这一处——两边的段序号口径写一次。"""
    import probe_audio  # noqa: PLC0415

    out: dict[int, float] = {}
    for index in sorted(spoken):
        end = probe_audio.voice_speech_end(voices[index][0])
        if end is not None:
            out[index] = end
    return out


def _silence_probes(spec: dict) -> dict[str, dict] | None:
    """按真语音重放数字静音要的 probe.json（`probes_for_spec`）；一份都认领不上返回 None，
    并且要出声——「没查」和「查过没事」不许长一样。"""
    probes, _missing = probes_for_spec(spec)
    if not probes:
        print("\n[查静音] 一份 probe.json 都没认领上——按真语音重放数字静音这一层没查。"
              "精简 worktree 先 `python3 tools/probe_sources.py materialize <spec>`")
        return None
    return probes


def _replay_silence_with_voices(spec: dict, segments, measured: dict[int, float],
                                cover_secs: float | None, *,
                                probes: dict[str, dict] | None = None,
                                ) -> tuple[list[str], list[str]] | None:
    """按**真语音**长度重放数字静音闸，印出表头和只报的那几条，返回 `(硬, 软)`。

    probe.json 一份都认领不上（本地精简 worktree 没落盘、或者还没 probe）返回 None
    （`_silence_probes` 出声）。调用方已经认领过的，`probes` 直接递进来，别认领两遍。"""
    if probes is None:
        probes = _silence_probes(spec)
    if probes is None:
        return None
    urls = dict(spec.get("sources") or {}) or {"": str(spec.get("source_url", ""))}
    hard, soft = digital_silence_check(spec, segments, probes, urls, measured=measured,
                                       cover_exact=cover_secs)
    said = "、".join(f"{i + 1}:{v:.2f}s" for i, v in sorted(measured.items()))
    print(f"\n[查静音] 按真语音重放 QC 的数字静音闸（旁白说到段内：{said or '无'}"
          + (f"；封面 {cover_secs:.2f}s" if cover_secs is not None else "") + "）")
    if soft:
        print("  只报不拦：\n" + "\n".join(soft))
    return hard, soft


def _say_silence_clean(soft: list[str]) -> None:
    if any("逐 0.05 秒响度还没量过" in line for line in soft):
        print("  有源片没量过逐块响度，这一层对它没查（见上）——「没查」不是「没事」")
    else:
        print("  按真语音重放，封面之后没有必红的数字静音")


def _check_narration_silence(spec: dict, segments, measured: dict[int, float],
                             cover_secs: float | None) -> bool:
    """`--check-narration` 那一头：按真语音重放数字静音闸，印出来，返回有没有硬伤。"""
    got = _replay_silence_with_voices(spec, segments, measured, cover_secs)
    if got is None:
        return False
    hard, soft = got
    if hard:
        print("  **过不去**（渲后数字静音闸必红）：\n" + "\n".join(hard))
        return True
    _say_silence_clean(soft)
    return False


def _render_silence_gate(spec: dict, segments, voices, spoken, cover_secs: float) -> None:
    """render 自己那一遍（2026-09-28）：TTS 合完、「旁白比画面长」那道闸之后、分段编码
    之前，按真语音说完的时刻＋封面配音真长度重放 QC 的数字静音闸——和 `--check-narration`
    同一套（`measured` 那一档），**不多合一句语音、不多下一个字节**（语音和封面长度都是
    这一趟本来就合好的，probe.json 是仓库里的）。

    手写 spec 的硬伤当场 `ReelError`，报的就是 dry-run／`--check-narration` 那几行原句；
    自动产的 spec 只报（渲后 QC 照样量）。runner 上没拨 mode=narration 也接得住：09-20~27
    渲后静音红的 16 趟都是先付了一整趟编码才知道。

    ⚠️ **先认领 probe.json，再解语音**（`measured_speech_ends` 要逐段解一遍 mp3）：一份都
    认领不上时这一层本来就不查，解码白付（集成第三轮 nit）。"""
    import probe_sources  # noqa: PLC0415

    probes = _silence_probes(spec)
    if probes is None:
        return
    got = _replay_silence_with_voices(spec, segments, measured_speech_ends(voices, spoken),
                                      cover_secs, probes=probes)
    if got is None:
        return
    hard, soft = got
    if hard and probe_sources.is_auto(spec):
        print("  自动产的 spec 只报不拦（渲后 QC 照样量）：\n" + "\n".join(hard))
        return
    if hard:
        raise ReelError(
            "按真语音重放 QC 的数字静音闸，渲后必红——在分段编码之前拦下（没付编码）：\n"
            + "\n".join(hard)
            + "\n\n改完先在本地 `render --check-narration` 过一遍（约 1 分钟），再拨 render。")
    _say_silence_clean(soft)


def _spec_box_urls(spec: dict, urls: dict) -> set[str]:
    """顶层默认或段级 `scorebox` 实际归属的源；一段都没开（带式）就归主源。"""
    from probe_board import scoreboxes_by_url  # noqa: PLC0415

    return set(scoreboxes_by_url(spec, urls))


def _reprobe_commands(spec: dict, probes: dict, urls: dict) -> dict[str, str]:
    """`{源片 URL: 重 probe 的原命令}`——给「probe 早于 audio_levels」那句话用。

    slug 取那份老 probe 所在的目录名（多源片子的源常 probe 在别的 slug 下，同一个
    slug 同一天只能落一份 probe.json）；区间、记分条框照抄老 probe——老 probe 没记框
    （bfc462b9a 之前的全没记）就退到这条源的段级或顶层默认 `scorebox`（只给它归属的源，
    `_spec_box_urls`），都没有就在命令后面明说；分支取当前检出的那一条（runner 上是
    `GITHUB_REF_NAME`），拿不到就写 `<分支>`。"""
    import probe_audio  # noqa: PLC0415

    found, _missing = claim_probes(spec)
    ref = os.environ.get("GITHUB_REF_NAME", "").strip()
    if not ref:
        got = subprocess.run(["git", "rev-parse", "--abbrev-ref", "HEAD"],
                             capture_output=True, text=True)
        ref = got.stdout.strip() if got.returncode == 0 else ""
    ref = ref if ref and ref != "HEAD" else "<分支（要含 d8fb15b74）>"
    from probe_board import scoreboxes_by_url  # noqa: PLC0415

    boxes = scoreboxes_by_url(spec, urls)
    out = {}
    for url in set(urls.values()):
        folder, _data = found.get(url, (None, None))
        slug = folder.name if folder is not None else str(spec.get("slug") or "<slug>")
        owned = boxes.get(url) or []
        out[url] = probe_audio.reprobe_command(
            url, slug, probes.get(url), ref,
            spec_box=owned[0] if len(owned) == 1 else None)
        if len(owned) == 1 and owned[0] != spec.get("scorebox"):
            out[url] = out[url].replace("框取自 spec 顶层的 scorebox", "框取自该源的段级 scorebox")
    return out


def digital_silence_check(spec: dict, segments, probes: dict, urls: dict, *,
                          measured: dict[int, float] | None = None,
                          cover_exact: float | None = None,
                          demoted: str = "",
                          ) -> tuple[list[str], list[str]]:
    """按成片口径重放 QC 的数字静音闸（`probe_audio.digital_silence_findings`），`(硬, 软)`。

    `--dry-run`、`--check-narration` 和 render（`_render_silence_gate`）共用这一处：前者只有
    离线估（点估／上包络两档），后两者合过真语音，`measured`＝`{段序号: 真语音说到段内第几秒}`、
    `cover_exact`＝封面配音的真长度（`cover_length` 同一个算法）。旁白尾巴那两档**手写 spec
    硬、自动 spec 只报**（`_production.status == ready_for_render` 的是自动产的）。
    `demoted`：非空时硬伤照印、降成只报（dry-run 在 mode≠render 那几趟传 `mode_demoted()`）。"""
    import probe_audio  # noqa: PLC0415

    if reviewed_effects_mode.enabled(spec):
        return [], ["  本条击球效果声模式：效果床与本人TTS由渲后身份绑定及PCM核验"]
    if narrated_audio_mode.enabled(spec):
        return [], ["  获准中文旁白模式：仅计划内的静音留白；本人TTS由渲后实测硬闸校验"]
    cover_text = str((spec.get("cover") or {}).get("narration") or "").strip()
    if cover_exact is None and not cover_text:
        cover_exact = COVER_SECONDS
    strict = (spec.get("_production") or {}).get("status") != "ready_for_render"
    hard, soft = probe_audio.digital_silence_findings(
        spec, segments, probes, urls, fade=SEG_FADE,
        gain=lambda seg, _ducked=_mix_ducks(spec, segments): _seg_bed_gain(
            seg, ducked=_ducked),
        cover_exact=cover_exact,
        cover_estimate=speech_seconds(speakable(cover_text)) + COVER_TAIL,
        estimates={i: est for i, est, _room in narration_estimates(segments)},
        est_err=SPEECH_EST_ERR, strict=strict,
        measured=measured,
        reprobe=(_reprobe_commands(spec, probes, urls)
                 if any(p.get("audio_levels") is None and p.get("silent_audio") is not None
                        for p in probes.values()) else None))
    return probe_audio.demote(hard, soft, demoted)


def board_paste_on_at(seg, when: float) -> bool:
    """这一刻回贴开着没有。`when` 是**源片绝对秒数**。

    ⚠️ `seg.score_inset_windows` 存的是**段内秒**（`_seg_score_windows` 减过
    `seg.start`），而切点和段落边界都是源片绝对秒数——换算收在这儿一处，
    别让调用方各换各的。
    """
    if not seg.score_inset:
        return False
    if not seg.score_inset_windows:
        return True
    rel = when - seg.start
    return any(a <= rel < b for a, b in seg.score_inset_windows)


def board_paste_flips_mid_shot(segments, probes: dict,
                               urls: dict) -> tuple[list[str], list[str]]:
    """回贴的开关在**镜头中间**翻转的那几处。只报不拦。

    来路：2026-09-13 `rybakina-sabalenka-us-open-2026-final`。第 4 段窗口
    `[[1.8, 17.5]]` 贴着、第 5 段写成不回贴，而两段**同源、首尾相接**
    （17.5 接 17.5），画面上是同一个底线宽景——把成片从 Release 拉回来逐帧
    看：38.90s 板是满的（`SET POINT #2` 那条黄头 ＋ 两个名字都在），39.30s
    只剩「4 / 5 AD」，**而镜头切点在 39.95s 才到**。也就是在镜头中间板忽然
    少掉一截，正是 `resolve_masks` 那句报错里写的「边界要落在真实的
    scene_cut 上，落在镜头中间会看见板忽然换样子」。

    ⚠️⚠️ **它当时一道闸都没响**：`--dry-run`、全量测试、`check_reel_landed`、
    `scoreboard_qc` 全绿——板贴得对、几何也对（右缘全程单值 583），错的只有
    **什么时候开始贴**。而这件事**只读 spec ＋ probe 就能判**，本来就该在
    dry-run 那 0.2 秒里报出来，不该等渲完 8 分钟再把成片拉回来逐帧看。
    账号所有者 2026-09-13：「质量还是优先的。但质检要提前发现」。

    判据是**贴／不贴翻转的那一刻，画面上有没有一个镜头切换**，两处会翻转：

    | 翻转点 | 什么时候算干净 |
    |---|---|
    | 段内窗口的两头（`a` 开、`b` 关） | 落在 `scene_cuts`／`scene_cuts_loose` 上 |
    | 段界（第 k 段尾 ↔ 第 k+1 段头） | 同上；**两段不同源或时间不连续就不算**——那本来就是硬切，翻转看不出来 |

    ⚠️ **只报不拦**，和 `crosses_cut`、死球那几条一个待遇：`scene_cuts` 是
    **下限不是上限**（官方集锦点与点之间常用溶解，任何帧间差阈值都够不着，
    CLAUDE.md「`scene_cuts` 是下限，不是上限」记过），做成硬闸会在那类源片上
    误报，而**一条天天误报的闸会把人训练成不看它**，顺手把它真想拦的那一类
    一起关掉。

    ⚠️ 还有一种翻转是**看不见**的：板自己淡出的那一刻停止回贴。机器分不出
    「板没了」和「我把窗口切在这儿」——所以这一条只负责把翻转点摆出来，
    要不要改，去翻 `score_*.jpg` 看一眼那几秒板还在不在。

    **于是返回两层，别把信号淹掉**（存量 55 条带 `score_inset` 的 spec 量过：
    不分层是 19 条 / 34 处，读的人会开始不看它）：

    | 层 | 是什么 | 为什么分开 |
    |---|---|---|
    | `drawn` | 翻转的两边**至少一边写了 `score_inset_windows`** | 窗口是**人画的线**——2026-09-13 那个 bug 正是这种，而现有的闸不强制为每个边界表态 |
    | `broadcast` | 两边都是整段 `true`／`false` | 多半是**转播自己撤了板**，作者跟着分的段，翻转看不见；而整段 `false` 本来就被美网那道闸逼着写过 `_score_inset_why` |

    量出来 34 处里 `drawn` 只占 11 处（5 条 spec），`broadcast` 23 处。
    ⚠️ **`broadcast` 那层不是噪音、不许删掉**——它只是判不了，所以收成一行
    计数让人自己去翻图，而不是逐条刷屏。

    ⚠️ **没有 probe 的源一律跳过**，别让「查不成」和「不在切点上」长得一样。
    """
    drawn: list[str] = []
    broadcast: list[str] = []

    def cuts_of(source: str) -> list[float] | None:
        probe = probes.get(urls.get(source, ""))
        if probe is None:
            return None
        return ([float(c) for c in probe.get("scene_cuts") or []]
                + [float(c) for c in probe.get("scene_cuts_loose") or []])

    def nearest_cut(source: str, when: float) -> tuple[bool, float | None]:
        """(这一刻算不算落在切点上, 最近那个切点)。没有 probe 一律当成落上了。"""
        cuts = cuts_of(source)
        if cuts is None:
            return True, None
        if not cuts:
            return False, None
        near = min(cuts, key=lambda c: abs(c - when))
        return abs(near - when) < BOARD_FLIP_TOL, near

    def say(where: str, when: float, source: str, turning: str,
            why: str, fix: str, *, by_hand: bool) -> None:
        _, near = nearest_cut(source, when)
        tail = ('；最近的切点在 {near:.2f}s（差 {gap:.2f}s）'.format(near=near, gap=abs(near - when))
                if near is not None else "；这条源片一个切点都没检出")
        (drawn if by_hand else broadcast).append(
            '  {where}（源片 {source} {when:.2f}s）回贴{turning}，而那一刻**不在任何切点上**{tail}。\n    {why}\n    {fix}'.format(where=where, source=source, when=when,
                             turning=turning, tail=tail, why=why, fix=fix))

    # ① 段内：窗口的两头。落在段界上的交给 ② —— 只有那儿才判得了下一段贴不贴。
    for index, seg in enumerate(segments, 1):
        if seg.image or not seg.score_inset or not seg.score_inset_windows:
            continue
        for a, b in seg.score_inset_windows:
            for rel, turning in ((a, "从「不贴」翻到「贴」"),
                                 (b, "从「贴」翻到「不贴」")):
                when = seg.start + rel
                if abs(when - seg.start) < 1e-6 or abs(when - seg.end) < 1e-6:
                    continue
                if nearest_cut(seg.source, when)[0]:
                    continue
                say("第 %d 段窗口内" % index, when, seg.source, turning,
                    "窗口的边界落在镜头中间，观众会看见板忽然多出／少掉名字那一截。",
                    "把边界挪到最近的切点上；或者去 `score_*.jpg` 确认板本来就在"
                    "那一刻消失了——那样翻转看不见，可以不改。", by_hand=True)

    # ② 段界。**只有同源且首尾相接才算同一个镜头**——跳到别的时间、换了源片，
    #    本来就是硬切，回贴状态跟着变一点都看不出来。
    for index in range(len(segments) - 1):
        before_seg, after_seg = segments[index], segments[index + 1]
        if before_seg.image or after_seg.image:
            continue
        if before_seg.source != after_seg.source:
            continue
        if abs(before_seg.end - after_seg.start) > BOARD_FLIP_TOL:
            continue
        before = board_paste_on_at(before_seg, before_seg.end - 1e-3)
        after = board_paste_on_at(after_seg, after_seg.start)
        if before == after:
            continue
        if nearest_cut(before_seg.source, before_seg.end)[0]:
            continue
        say("第 %d/%d 段之间" % (index + 1, index + 2), before_seg.end,
            before_seg.source,
            "从「贴」翻到「不贴」" if before else "从「不贴」翻到「贴」",
            "两段**同源且首尾相接**，画面上是同一个镜头。",
            "让两段的回贴状态一致；或者把段界挪到最近的切点上。",
            by_hand=bool(before_seg.score_inset_windows
                         or after_seg.score_inset_windows))
    return drawn, broadcast


def _cover_frame_spots(spec: dict) -> list[tuple[str, dict]]:
    """封面里所有要从源片抓帧的格子：`(标签, 那一格)`。"""
    cover = spec.get("cover") or {}
    out: list[tuple[str, dict]] = []
    if (cover.get("portrait") or {}).get("frame_at") is not None:
        out.append(("portrait", cover["portrait"]))
    versus = cover.get("versus") or {}
    for key in ("background", "top", "bottom"):
        spot = versus.get(key) or {}
        if spot.get("frame_at") is not None:
            out.append((key, spot))
    return out


def narration_estimates(segments) -> list[tuple[int, float, float]]:
    """`[(段序号, 估出来的旁白秒数, 余量)]`，只给有旁白的段。

    ⚠️ **`lead_pause` 要算进去。** 它是段首那个真 `<break>`，占的是**同一个窗口**
    的时间，而 `speech_seconds()` 只看文本——不加的话这条离线估会**正好乐观
    `lead_pause` 秒**，然后在六分钟之后的真 render 里才炸。又是「兜底出事的时候
    不吭声」，只不过这次不吭声的是估算本身。

    加在这一层而不是 `speech_seconds()` 里：那个函数的系数是拿**已发成片**拟合
    并钉住的（`test_离线估旁白长度要对得上真产物`），它必须保持「纯文本进、秒数
    出」，掺进段级参数就没法再和那批产物对账了。
    """
    out: list[tuple[int, float, float]] = []
    for index, seg in enumerate(segments):
        if seg.narration.strip():
            secs = speech_seconds(seg.narration) + seg.voice_lead_pause
            out.append((index, secs, seg.length - secs))
    return out


# ── 「落在估算误差里」要拿真 TTS 认账（2026-09-28 返工审计） ─────────────────
#
# zverev-deminaur-laver-cup-2026 第 9 段：画面 11.9s，dry-run 离线估只报「悬，跑一次
# mode=narration」，没人跑；runner 上真 TTS 实测 12.10s，render 当场红（run 36257658569，
# 白烧 2.9 分钟）。⚠️ 那一趟**没有 Azure**：render 步 env 里 `AZURE_SPEECH_KEY`／`REGION`
# 两项都空、日志印「[配音] 没有 Azure」——12.10s 是 **edge-tts** 量的（修正轮 2 更正）。CLAUDE.md 早写着「只要它报了『第 [N] 段落在估算的误差里』，就跑一次
# `--check-narration` 再发 render，别赌」——**只写在文档里，没有闸**。
#
# 现在 `--check-narration`（本地，或 runner 的 mode=narration）把每段量到的真时长按
# **这一段旁白的指纹**记进 `data/narration_checks/<slug>.json`；`--dry-run` 对落在误差带里
# 的段去认这份账：指纹对得上、真时长装得下就放行；量过、真时长装不下，手写的红。
#
# ⭐ **没账（没量过、改过字、账头对不上）只报、带补账命令，任何一趟都不红**（2026-09-28
# 会话决定，时效第一：**别往正常路径上加一趟 runner**）。第一版让手写 spec 没账就红，量出来
# 这一刀落在几乎每一条新片子上：specs/reels 下 316 条能解析的 spec 里 **305 条**至少有一段
# 落在 ±2.2s 的误差带里（data/narration_checks/ 那时 0 份账，靠 300 条的冻结表撑着）——
# 每条新的手写 spec 都要先多拨一趟 `mode=narration`（约 1.5 分钟 runner ＋ 一次提交回分支）
# 才过得了 dry-run。而 render 在**编码之前**本来就有一道真 TTS 的硬闸（`render()` 里
# `narration_overruns` 那一处，「TTS 和旁白超长那道闸，挪到编码之前」）：同一个错在那儿红，
# 还没开始编码（源片下载和合成配音照付，zverev-deminaur 那一趟白烧 2.9 分钟）——**只在真超了的那几条上付**，而不是
# 每条都先付一趟。所以这一层只负责「让人早点看见、给现成命令」，不拍板。
# 冻结表 `data/legacy_narration_unchecked.json` 跟着删了（它冻的那道闸不存在了）。
# 判据 `tests/test_small_gates.py`。
NARRATION_CHECKS_DIR = Path(__file__).resolve().parents[1] / "data" / "narration_checks"


def narration_fingerprint(seg) -> str:
    """一段旁白在 spec 里的全部输入（原文＋这一段的语速／音高／风格／段首停顿）的指纹。
    改一个字、换一个风格，真时长就可能变——指纹跟着变，老账不认。

    **整条片子共用的那几样不在这儿，在账本的文件头上比**（`narration_record_mismatch`）：
    工作流的音色／语速、TTS 后端、栏目基调——它们一变，这条片子的每一段都要重量。
    ⚠️ `speakable()`（换字表、比分里的「-」）**故意不进指纹**：它换的是同音字和「-」→「比」，
    念出来的音节数不变；而换字表改得勤（09-27 一天扩到十几条），进了指纹，改一次表就把
    全库已发片子的账一起作废（2026-09-28 修正轮）。
    ⚠️ 指纹吃的是 `parse_segments`／`_seg_voice` **解析之后**的值——改它们的默认值（没写 `voice`
    时的四个空串、`lead_pause` 的 0.0）会一次作废 `data/narration_checks/` 里已落的全部账
    （实测把没写 `voice` 时的 rate 默认改成 `+0%`，当时冻结表 300 条认得上的变成 0 条）。"""
    raw = json.dumps([seg.narration.strip(), seg.voice_rate, seg.voice_pitch, seg.voice_style,
                      seg.voice_styledegree, round(float(seg.voice_lead_pause or 0.0), 3)],
                     ensure_ascii=False)
    return hashlib.sha1(raw.encode("utf-8")).hexdigest()[:16]


def spec_narration_fingerprint(segments) -> str:
    """整条片子的旁白指纹（任何一段改了字就变）。"""
    parts = [narration_fingerprint(s) for s in segments if s.narration.strip()]
    return hashlib.sha1("|".join(parts).encode("utf-8")).hexdigest()[:16]


def narration_record_path(slug: str) -> Path:
    return NARRATION_CHECKS_DIR / f"{slug}.json"


def _narration_record_file(slug: str) -> dict:
    try:
        data = json.loads(narration_record_path(slug).read_text(encoding="utf-8"))
    except (FileNotFoundError, ValueError):
        return {}
    return data if isinstance(data, dict) else {}


def load_narration_record(slug: str) -> dict[str, dict]:
    """`{指纹: {"segment": 段号, "spoken": 秒, "picture": 秒}}`；没量过返回空。"""
    segs = _narration_record_file(slug).get("segments")
    return segs if isinstance(segs, dict) else {}


def render_tts_setup(spec: dict) -> tuple[str, list[str]]:
    """**这台机器上**出片那一趟会用的 `(TTS 后端, [栏目基调, styledegree])`。

    和 `apply_tts_backend`＋`column_base_style` 同一个判法（不打日志）：spec 认领了
    `tts_backend: edge`、或者这台机器 `azure_tts.available()` 答否 → `edge-tts`、没有基调；
    否则 `azure`、基调按栏目。判据 `test_出片那台机器的TTS和apply_tts_backend是同一个判法`。

    ⚠️ **修正轮 2（2026-09-28）：上一版按 spec 推**（没写 `tts_backend` 就当 `azure`），而 runner
    上根本没有 Azure：run 36257658569（job 108447396699）render 步的 env 里 `AZURE_SPEECH_KEY`／
    `AZURE_SPEECH_REGION` 两项都空、日志印「[配音] 没有 Azure」；origin/main 上 09-25~09-28 落的
    44 份 render.json，`narration_backend` 全是 `edge-tts`。`mode=narration` 挂的是同一对 secrets，
    量出来的账头必然是 `edge-tts`，按 spec 推的 `azure` 一律不认——没写 `tts_backend` 的手写 spec
    （rebase 到 c127cdcd0 之后 317 条里 294 条）在 dry-run 上无路可走：报错叫你去量，量完还是不认。
    所以期望值取**出片那台机器真会用的**：runner 的 dry-run 步挂和 render 步同一对钥匙、
    同一套依赖（SDK 在「装依赖」里、dry-run 之前就装了，`test_runner的dry_run和render挂同一对Azure钥匙`），
    两步的 `available()` 答的是同一件事；钥匙修好那天，edge-tts 量的老账自动不认，
    再跑一趟 `mode=narration` 就换成 Azure 的账。"""
    if spec.get("tts_backend") == "edge" or not azure_tts.available():
        return "edge-tts", ["", ""]
    column = str(spec.get("column") or (spec.get("cover") or {}).get("eyebrow") or "").strip()
    return "azure", list(azure_tts.base_style_for(column))


def narration_record_mismatch(data: dict, *, tts: tuple[str, list[str]] | None = None,
                              voice: str | None = None, rate: str | None = None) -> str | None:
    """账本的文件头（后端、栏目基调、音色、语速）和出片那一趟对不上 → 一句为什么不认；对得上 None。

    修正轮（2026-09-28）：第一版把这几样记进了账却从来不比，而这条闸要防的正是
    「量的不是出片那个 TTS」——哪个 TTS 量的，时长就是哪个 TTS 的（本地 `--check-narration`
    和 runner 的 render 不是同一个 TTS 时差得出 6%，见 `tennis-video-craft`）。
    每一样**给了才比**：`tts` 是 `render_tts_setup(spec)`（`--dry-run` 在出片那台机器上算），
    `voice`／`rate` 是 `--dry-run` 自己的参数（默认值和工作流的默认值是一对，`test_match_reel`
    钉着）。全库扫描一样都不给——后端是**哪台机器**的事，CI 上没有 Azure，拿它去比 runner
    量的账，钥匙修好那天全库一起红（修正轮 2）。"""
    if not data:
        return None
    got = []
    if tts is not None:
        backend, base = tts
        got += [("TTS 后端", str(data.get("backend") or ""), backend),
                ("栏目基调", list(data.get("base_style") or ["", ""]), list(base))]
    if voice is not None:
        got.append(("音色", str(data.get("voice") or ""), voice))
    if rate is not None:
        got.append(("语速", str(data.get("rate") or ""), rate))
    off = [f"{name}账上是 {have!r}、出片是 {want!r}" for name, have, want in got if have != want]
    return "；".join(off) or None


def write_narration_record(slug: str, segments, spoken: dict[int, float], *,
                           voice: str, rate: str, backend: str,
                           base_style: tuple[str, str] | list[str] = ("", "")) -> Path:
    """`--check-narration` 量完落账（**只记这一趟量到的**，改过字的老指纹自然掉出去）。"""
    from datetime import datetime, timezone  # noqa: PLC0415
    path = narration_record_path(slug)
    path.parent.mkdir(parents=True, exist_ok=True)
    data = {
        "slug": slug,
        "checked_at": datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ"),
        "voice": voice, "rate": rate, "backend": backend, "base_style": list(base_style),
        "_why": ("--check-narration 量到的真 TTS 时长，--dry-run 对「落在估算误差里」的段"
                 "按旁白指纹认这份账（build_match_reel.narration_check_findings）"),
        "segments": {narration_fingerprint(segments[i]): {
            "segment": i + 1, "spoken": round(float(secs), 3),
            "picture": round(float(segments[i].length), 3)}
            for i, secs in sorted(spoken.items())},
    }
    path.write_text(json.dumps(data, ensure_ascii=False, indent=1) + "\n", encoding="utf-8")
    return path


def check_narration_commands(spec: dict, spec_path: str | Path | None = None) -> str:
    """补账的两行现成命令（runner 一行、本地一行）。

    runner 排前面：账头记着量它的 TTS 后端，`--dry-run` 只认和**出片那台机器**同一个后端量的账
    （`render_tts_setup`）。runner 的 mode=narration 和 render 挂同一对钥匙，量的一定是出片那个；
    本地量的只有后端碰巧一样才认（修正轮 2：原来写「本地（能连 edge-tts／有 Azure 钥匙）」，
    而上一版对没写 `tts_backend` 的 spec 只认 azure，本地 edge-tts 量的账恒不认）。"""
    slug = str(spec.get("slug") or (Path(spec_path).stem if spec_path else "<slug>"))
    path = str(spec_path or f"specs/reels/{slug}.json")
    return ("    runner（约 1.5 分钟，和 render 同一对钥匙、同一个 TTS；量完自己把账提交回分支，"
            "**别在 main 上跑**）：\n"
            f"      gh workflow run match-reel.yml --ref <分支> -f mode=narration -f slug={slug}\n"
            "    本地（约 1 分钟，要连得上 TTS；账头的后端要和出片那台一样才认——"
            "runner 现在走哪个，看最近一份 render.json 的 narration_backend）：\n"
            f"      PYTHONPATH=src python3 tools/build_match_reel.py render --check-narration "
            f"--spec {path} --outdir /tmp/check-narration-{slug}\n"
            f"    量完把 data/narration_checks/{slug}.json 和 spec 一起提交")


def narration_check_findings(spec: dict, segments, tight: list[int], *,
                             spec_path: str | Path | None = None,
                             record: dict | None = None,
                             env: dict | None = None,
                             tts: tuple[str, list[str]] | None = None,
                             voice: str | None = None,
                             rate: str | None = None) -> tuple[list[str], list[str], list[str]]:
    """「落在估算误差里」的段认真 TTS 的账 → `(红, 只报, 认过账的)`。

    | 情形 | 手写 spec（mode=render） | 自动 spec／runner 的 cover·narration 趟 |
    |---|---|---|
    | 误差带里的段，账上没有这段旁白（没量过、改过字、账头对不上） | **只报**，带补账命令 | 只报 |
    | 账上量过、真时长比画面长 `NARRATION_OVER_TOL` 以上（误差带里外都算） | **红** | 只报 |

    没账那一行 2026-09-28 从「红」改成「只报」（见上面那段注释：几乎每条新片子都落在误差带里，
    红就是正常路径上多一趟 runner；render 编码之前那道真 TTS 硬闸照样兜底）。
    量过、装不下的那一行留着红：那是一个真数，render 的旁白闸必红，dry-run 先拦下不花一分钱。

    账本的文件头和出片那一趟对不上（`narration_record_mismatch`：后端、栏目基调、音色、
    语速）→ 整份账不认，误差带里的段按「没量过」算。`record` 显式给了就不查文件头（测试用）。
    `tts` 给 `render_tts_setup(spec)`——`--dry-run` 在出片那台机器上给；全库扫描不给（见
    `narration_record_mismatch`）。
    """
    slug = str(spec.get("slug") or (Path(spec_path).stem if spec_path else ""))
    mismatch = None
    if record is None:
        data = _narration_record_file(slug)
        mismatch = narration_record_mismatch(data, tts=tts, voice=voice, rate=rate)
        segs = data.get("segments")
        record = {} if mismatch or not isinstance(segs, dict) else segs
    env = os.environ if env is None else env
    mode = str(env.get("REEL_DRY_RUN_FOR") or "render").strip() or "render"
    auto = (spec.get("_production") or {}).get("status") == "ready_for_render"
    soft_reason = ("自动产的 spec 只报" if auto
                   else f"这一趟是 mode={mode}，只报（narration 那趟正是来补账的）"
                   if mode != "render" else "")
    hard: list[str] = []
    soft: list[str] = []
    ok: list[str] = []
    unchecked: list[int] = []
    for index, seg in enumerate(segments):
        if not seg.narration.strip():
            continue
        entry = record.get(narration_fingerprint(seg))
        if entry is None:
            if index in tight:
                unchecked.append(index)
            continue
        spoken = float(entry.get("spoken") or 0.0)
        room = seg.length - spoken
        if room < -NARRATION_OVER_TOL:
            line = (f"  第 {index + 1} 段：真 TTS 量过 {spoken:.2f}s，画面 {seg.length:.2f}s，"
                    f"超出 {-room:.2f}s——render 的旁白闸必红。删短旁白，或者把画面拉长")
            (soft if soft_reason else hard).append(line + (f"（{soft_reason}）" if soft_reason else ""))
        elif index in tight:
            ok.append(f"  第 {index + 1} 段：真 TTS 量过 {spoken:.2f}s，余量 {room:+.2f}s")
    if unchecked:
        # 没账**只报，任何一趟都不红**（2026-09-28 会话决定，见上面那段注释）
        soft.append(
            f"  第 {[i + 1 for i in unchecked]} 段落在估算的误差里，而 "
            f"data/narration_checks/{slug or '<slug>'}.json 里没有这几段**现在这版旁白**的"
            "真 TTS 时长（没量过，或者量完又改过字）。离线估判不了——zverev-deminaur 第 9 段"
            "就是这么在 runner 上红的（估的余量看着宽，runner 上 edge-tts 实测超了 0.2s）。"
            + (f"（账本在，但量的不是出片那一套：{mismatch}——整份不认）" if mismatch else "")
            + "不拦：render 编码之前那道真 TTS 的旁白闸照样兜底（红在编码之前；源片下载和合成配音照付）。"
            "想在发 render 之前就知道，先量：\n" + check_narration_commands(spec, spec_path)
            + (f"\n    （{soft_reason}）" if soft_reason else ""))
    return hard, soft, ok


#: 判一句旁白是不是"数据播报"：比分（"六比四"/"6:4"）、破发点/盘点/赛点/局点、
#: 百分比、排名/种子。**只认这些具体模式，不认"有没有数字"**——中文数字
#: （一二三…）在"一直""一样""一起"这类日常词里到处都是，按"有没有数字字符"
#: 判会让几乎每句话都命中，这条软提示就成了噪音。见 `narration_density_hint`。
_STAT_PATTERN = re.compile(
    r"[一二三四五六七八九十百千0-9]+\s*[比:：]\s*[一二三四五六七八九十百千0-9]+"
    r"|破发点|盘点|赛点|局点"
    r"|[0-9]+\s*%|百分之[一二三四五六七八九十百千0-9]+"
    r"|排名|世界第|种子")

#: 中段"全在报数据"的比例超过这个数才提示。**不设阈值硬闸**——这条是判断题
#: （「不要平白叙事」管的是文风，机械挡不住），阈值定得宽一点，宁可漏报也别
#: 变成每条 spec 都要应付的噪音。
STAT_HEAVY_RATIO = 0.75


def narration_density_hint(segments) -> str | None:
    """全片中段旁白有没有可能通篇都在报数据、一次情绪停顿都没有。

    **这只是一条粗代理，不是判定。** `_STAT_PATTERN` 只认比分/破发点/盘点/
    赛点/百分比/排名这几种具体写法，判不出"这句话有没有情绪"——它回答的是
    更窄的一个问题：这条片子除了开头钩子和收尾一问，中段是不是每一句都在
    报数。真要判"讲没讲清楚走向、有没有情绪停顿"，仍然要把稿子通读一遍——
    「不要平白叙事」那条本来就是判断题，机械挡不住。

    首尾各留一段不算进中段：开场钩子按设计就该有落点/坐标这类信息句，
    收尾一问也常常带着数据收尾，两头都不是这条要拦的对象。
    """
    with_narration = [s.narration for s in segments if s.narration.strip()]
    if len(with_narration) < 4:
        return None      # 段落太少，"中段"这个概念本身就不成立
    middle = with_narration[1:-1]
    stat_heavy = [bool(_STAT_PATTERN.search(t)) for t in middle]
    ratio = sum(stat_heavy) / len(stat_heavy)
    if ratio < STAT_HEAVY_RATIO:
        return None
    return (f"[节奏] 中段 {len(middle)} 段旁白里 {sum(stat_heavy)} 段在报数据"
            f"（比分/破发点/百分比这类，占 {ratio:.0%}）——这条只是粗代理，"
            "不是判定，但比例这么高时通读一遍稿子自查：除了末屏那一问，"
            "中段有没有至少一次停顿、转折或纯情绪的句子？"
            "「不要平白叙事」「每一拍留一个问题」管的正是这件事。")


def column_base_style(spec: dict) -> tuple[str, str]:
    """这条片子的**基调**风格，按栏目来；顺带把判断依据打进日志。

    账号所有者 2026-08-04 问「以后所有配音都能自适应情绪么？」——**按文本自动
    判情绪不做**（判错了不吭声，还会把「机器猜的」伪装成「你想清楚了」），
    **按栏目定基调可以做，因为栏目是已知的、情绪不是**。

    ⚠️ **没有 Azure 就没有基调**，而且必须说出来。硬套的话，`tts_one` 会对
    **每一段**抛「这一段要 voice.style，而它只有 Azure 那条路有」——一个本来
    只是「音色朴素一点」的降级会变成整条片子渲不出来。
    """
    column = str(spec.get("column")
                 or (spec.get("cover") or {}).get("eyebrow") or "").strip()
    if not azure_tts.available():
        print(f"[配音] 没有 Azure，栏目「{column or '—'}」不套基调"
              f"（{azure_tts.why_unavailable()}）")
        return "", ""
    style, degree = azure_tts.base_style_for(column)
    if not style:
        # ⚠️ **两种空的处置一样，说法必须不一样**：一种是想清楚了，
        # 一种是还没想过。混成一句就等于把「实测之后决定不设」抹成了「漏了」。
        why = ("实测之后决定不设（见 azure_tts.COLUMN_BASE_STYLE 上面那张表）"
               if azure_tts.is_registered(column)
               else f"没登记（已登记：{'、'.join(azure_tts.COLUMN_BASE_STYLE)}）")
        print(f"[配音] 栏目「{column or '—'}」{why}，逐段按 spec 走")
    return style, degree


def synthesize(segments: list[Segment], outdir: Path, voice: str, rate: str,
               base_style: str = "", base_degree: str = ""
               ) -> list[tuple[Path, list[dict]]]:
    # 一段解说都没有就别碰 edge-tts——沙箱里根本装不上，而"没有解说的片子"
    # 是个合法的形态（先看画面剪得对不对，再配音）
    if not any(seg.narration.strip() for seg in segments):
        return [(outdir / f"voice_{i:02d}.mp3", []) for i in range(len(segments))]

    if base_style:
        # **两个数一起报**：只说基调是什么，看不出它到底盖住了几段；
        # 只说覆盖了几段，又不知道其余那些是什么调。
        overridden = sum(1 for s in segments if s.narration.strip() and s.voice_style)
        plain = sum(1 for s in segments if s.narration.strip()) - overridden
        print(f"[配音] 基调 {base_style}（styledegree {base_degree or '1.0'}）："
              f"{plain} 段用它，{overridden} 段在 spec 里各自覆盖")

    out: list[tuple[Path, list[dict]]] = []
    for index, seg in enumerate(segments):
        path = outdir / f"voice_{index:02d}.mp3"
        if not seg.narration.strip():
            out.append((path, []))
            continue
        # **段级永远赢。** 基调只填空位——「王欣瑜那条的第 7 段要 excited」
        # 是编辑判断，不能被一个按栏目算出来的默认值盖掉。
        # ⚠️ **喂 `speakable()` 之后那份。** 2026-09-06 之前这儿喂的是原文，于是
        # 〇→零／挑→选／硬地→硬帝 那套替换在 reel 线上一次都没到过合成器
        # （只有 `_word_splits` 的报告拿它算过）；解说片线一直是对的。
        out.append((path, tts_one(speakable(seg.narration), path, voice,
                                  seg.voice_rate or rate,
                                  seg.voice_pitch or "+0Hz",
                                  seg.voice_style or base_style,
                                  # ⚠️ **degree 要跟着 style 一起走。** 段级风格
                                  # 配基调的 degree 是张冠李戴——「excited 但只用
                                  # 五成力」不是任何人想清楚过的东西。
                                  seg.voice_styledegree if seg.voice_style
                                  else base_degree,
                                  seg.voice_lead_pause)))
    return out


def reel_tts_requests(spec: dict, voice: str, rate: str,
                      pitch: str = "+0Hz") -> list[dict]:
    """Enumerate the actual native calls, including the real brand voice preset.

    Only voice inputs bind a snapshot; changing a crop or subtitle position does
    not require another synthesis. The shared bundle compares complete requests.
    """
    urls = spec_sources(spec)
    if not urls:
        raise ReelError("配音快照需要有效的源声明")
    segments = parse_segments(spec, urls, next(iter(urls)))
    base_style, base_degree = column_base_style(spec)
    requests = [
        _tts.tts_request(speakable(seg.narration), voice, seg.voice_rate or rate,
                         seg.voice_pitch or "+0Hz", seg.voice_style or base_style,
                         seg.voice_styledegree if seg.voice_style else base_degree,
                         seg.voice_lead_pause)
        for seg in segments if seg.narration.strip()
    ]
    cover_text = str((spec.get("cover") or {}).get("narration") or "").strip()
    if cover_text:
        requests.append(_tts.tts_request(speakable(cover_text), voice, rate, pitch))
    if spec.get("outro", True) is not False:
        requests.append(_tts.tts_request(speakable(OUTRO_NARRATION), voice, rate, pitch))
    return requests


#: 「这条 URL 是换来的，不是公开的」——每条都带一句它是什么，报错时原样印出来，
#: 免得下一个人只看见「被拦了」却不知道拦的是哪一个特征。
#: 一律 `re.IGNORECASE` 匹配（查询参数的大小写各家不一样），所以模式里不再
#: 单写标志位——写了又不读的字段就是个不吭声的死键。
_SIGNED_URL_MARKERS: tuple[tuple[str, str], ...] = (
    ("Akamai 令牌鉴权（hdnts）", r"hdnts="),
    ("AWS SigV4 签名", r"x-amz-signature"),
    # 参数边界要认 `~`：Akamai 那串 `st=…~exp=…~hmac=…` 用波浪号分隔，
    # 只认 `?&` 会漏掉它。⚠️ 不写成裸的 `signature=`——那会从
    # `…foosignature=` 中间匹配上，判据宁可窄，不可宽。
    ("CloudFront / 通用签名参数", r"(?:^|[?&;~])signature="),
    # **长 token 才算**。短的 `token=abc` 多半是普通查询参数（分页游标、
    # 语言标记），拿它当签名拦下来就是误伤。32 位是签名/JWT 的下限。
    ("长签名令牌（token）", r"(?:^|[?&;~])token=[^&;~#\s]{32,}"),
    # 只看**路径**那一段（`^[^?#]*` 卡在问号之前）：`/secure/` 出现在查询
    # 参数的**值**里是噪音，`?next=/secure/x` 这种不该拦。
    ("受控资产路径（/secure/）", r"^[^?#]*/secure/"),
)


def _reject_signed_source_urls(urls: dict[str, str]) -> None:
    """**换取签名 URL 去拉付费/受地区限制的流，这条路禁掉。**

    2026-08-14 账号所有者定的。来路是 `shang-darderi-montreal-2026`——
    它的 `_source` 自己写着「通过 Sky 页面公开 API **换取短时签名 HLS** 后
    探测成功」，而仓库里其余 89 条源全是「公开 URL 当公开 URL 取」。

    **差的不是画质也不是稳定性，是法律类别**：前者是取一个任何人点开都能取到
    的地址，后者是**程序化换取访问令牌绕开发布方的访问控制**（规避技术保护
    措施，DMCA §1201 那一类），而对家是 Sky Italia。这条线上「源片从哪儿来」
    的规矩一直写在 CLAUDE.md 里（WTA 官方频道 / Tennis TV / ATP 官方 YouTube，
    以及 Tennis TV 那条**公开 entitlement 接口标着 `free` 的条目**），
    换签名令牌从来不在那张表上——它是一次没人认领过的越界。

    ⚠️ **这道闸没有「显式认领」的出路**，和 `mixed_fps` / `silent_source` /
    `conform` 那一族不是一回事：那几条是**取舍**（两个选择都说得通，认领一下
    把「想清楚了」和「凑合一下」分开），这一条是**禁令**——没有哪份 spec 值得
    为它开一个口子。要用这个素材，就去拿一个未签名的公开地址，或者换源。

    ⚠️ **闸排在下载之前**（`spec_sources` 由 `validate_spec` 调，而
    `validate_spec` 是 `render()` 的第一行）：这是 spec 的**形状**问题，
    `--dry-run` 0.2 秒就该红，不该等几百 MB 下完才说。这条线上「闸装在哪一步」
    的老账已经记过好几笔（复制页那道闸装在渲的那一步、认领低清那道）。

    ⚠️ **判据宁可窄，不可宽**：`token=` 要长过 32 位才算（短的多半是分页游标），
    `signature=` 要贴着参数边界（不然 `foosignature=` 也中），`/secure/` 只看
    路径不看查询串。拿仓库里全部 90 条源扫过——除了那一条，一条都不中。
    """
    bad: list[str] = []
    for key, url in urls.items():
        text = str(url)
        hit = [name for name, pattern in _SIGNED_URL_MARKERS
               if re.search(pattern, text, re.IGNORECASE)]
        if hit:
            where = f"`{key}`" if key else "`source_url`"
            bad.append(f"  {where}：{'、'.join(hit)}\n    {text[:160]}")
    if not bad:
        return
    raise ReelError(
        "源片地址看着是**换取签名令牌**拿到的受控流，这条路禁掉了：\n"
        + "\n".join(bad)
        + "\n\n公开 URL 当公开 URL 取是一回事；程序化换一个短时令牌去拉"
          "付费或受地区限制的流是另一回事——后者规避的是发布方的访问控制，"
          "而且那个令牌几分钟就死，spec 里留着它既不能复现也不能核对。\n"
          "出路两条：①换成**未签名**的公开资产地址（点开就能取的那种）；"
          "②换源——WTA 官方 YouTube、Tennis TV 官方频道、ATP 官方 YouTube，"
          "或 Tennis TV 库里标着 `free` 的条目（走公开 entitlement 接口，"
          "见 `official.fetch_tennistv_video_metadata`）。"
    )


def spec_sources(spec: dict) -> dict[str, str]:
    """spec 声明的源片：`{键: url}`。

    单源写 `source_url`（历史写法，全部存量都是它），键是 `""`。
    跨场次的片子写 `sources`，段里用 `"source": "<键>"` 指定取自哪条。

    休伊特那条就是跨两场：17 岁的克鲁兹从资格赛打进正赛、首轮赢下生涯第一场
    ATP 正赛（一条集锦），下一轮遇上他父亲带出来的德米纳尔（另一条集锦）。
    只用后一场，故事少了前半截；只用前一场，没有那个拥抱。
    """
    # **按键在不在判断，不按真假**：`"sources": []` 或 `{}` 是假值，用 `if multi:`
    # 会静静绕过校验、掉进 `spec["source_url"]` 的 KeyError——报错完全不说人话。
    # 自己的冒烟测试抓到的。
    if "sources" in spec:
        multi = spec["sources"]
        if "source_url" in spec:
            raise ReelError("`sources` 和 `source_url` 只能有一个，别两处各写一遍")
        if not isinstance(multi, dict) or not multi:
            raise ReelError(
                f'`sources` 要写成非空的 {{"键": "url"}}，段里用 "source": "键" 引用；'
                f"现在是 {multi!r}")
        if any(not isinstance(v, str) for v in multi.values()):
            raise ReelError("sources 的值必须是 URL 字符串；成片清单不能当成源片 URL 重渲")
        resolved = {str(k): v for k, v in multi.items()}
        _reject_signed_source_urls(resolved)
        return resolved
    if "source_url" not in spec:
        raise ReelError('spec 里要有 `source_url`（单源）或 `sources`（多源）')
    # **收在这儿，不是收在 `validate_spec` 里另调一次**：这个函数是「spec →
    # 源片地址」**唯一一处会把地址交出去下载**的出处（`validate_spec` /
    # `render` / `check_archival_fit` / 工作流那条缓存键全走它），装在这儿每个
    # 消费者自动都护住，不用挨个记得加。
    #
    # ⚠️ **别把这句话读成「全仓库只有这一处解析 sources/source_url」**——2026-08-14
    # 数过，`load_spec`、`check_segment_cuts`、`probes_for_spec`、`--dry-run` 那段
    # 和 `tools/check_reel_cuts.py` 各自还抄着一份同样的 `sources or {源:url}`
    # 回退。**它们只用来按 URL 认领 probe.json，一个字节都不下载**，所以绕过这道
    # 闸没有后果；而它们要的恰恰是「spec 有毛病也别把诊断带崩」，改成调这个函数
    # 反倒会让 `--dry-run` 在本该报出问题的时候先抛出来。真正危险的是**又下载又
    # 自己解析**的那种——`resolve_sources` 就是，已经删了，判据见
    # `test_下载源片一律走spec_sources`。
    single = {"": str(spec["source_url"])}
    _reject_signed_source_urls(single)
    return single


def spec_source_fallbacks(spec: dict) -> dict[str, str]:
    """spec 的 `source_fallbacks`：`{源键: 备用地址}`——主地址下不下来时 `download` 改下这条。

    给 X 的 CDN 直链留的（见 `x_cdn_source_problem`）：主地址写帖子地址，下载那一刻
    现解；当时解出来的 `video.twimg.com/...mp4` 放这儿兜底。单源 spec 的键写
    `source_url`（`spec_sources` 里它的键是空串，JSON 里写空串键太难认）。

    和 `spec_sources` 一样**过签名源那道闸**——备用地址也是要交出去下载的，不许从
    这个口子绕开禁令。键必须对得上 `sources`，值必须是 http(s) 地址。"""
    raw = spec.get("source_fallbacks")
    if raw is None:
        return {}
    if not isinstance(raw, dict):
        raise ReelError(f'`source_fallbacks` 要写成 {{"源键": "备用地址"}}，现在是 {raw!r}')
    keys = spec_sources(spec)
    out: dict[str, str] = {}
    for key, value in raw.items():
        name = "" if (str(key) == "source_url" and "" in keys) else str(key)
        if name not in keys:
            raise ReelError(
                f"`source_fallbacks` 的键「{key}」不在 `sources` 里（有的是 "
                f"{sorted(k or 'source_url' for k in keys)}）——备用地址要挂在它替补的那条源上")
        problem = url_problem(str(value))
        if problem:
            raise ReelError(f"`source_fallbacks.{key}`：{problem.replace('`url`', '备用地址')}")
        out[name] = str(value)
    _reject_signed_source_urls(out)
    return out


#: 「主地址写成 X 的 CDN 直链」这道闸（2026-09-28）之前已经发出去的 spec，**只许减不许加**。
#: 它们渲过、推过，已发的不重渲（改 `sources` 会改渲染输入）；以后再渲时直链真失效了，
#: 按报错里说的换成帖子地址。判据 `test_X直链当主地址的存量只许减不许加`（表自带自检：
#: 每一条都真的还挂着 CDN 直链当主地址）。
LEGACY_X_CDN_PRIMARY = frozenset({
    "hsieh-chan-handshake-feud-2026",
    "prozorova-concussion-withdrawal-2026",
    "sinner-beijing-withdrawal-2026",
    "zheng-from-low-to-us-open-comeback",
})


def x_cdn_source_problem(spec: dict) -> str | None:
    """`sources`／`source_url` 的**主地址**写成了 X 的 CDN 直链（`video.twimg.com`）。

    来路（2026-09-28 返工审计）：jl-lc-eurosport / jl-tabilo-bag 两趟 probe 红在
    `curl: (22) … 403`（run 36231247557 / 36231253272）——X 的 CDN 直链**会失效**，
    2026-09-28 沙箱复测那两条仍是 403，而同一批别的直链是 206。而 tennis-media-sources
    原来教的正是「spec 里写直链」：因为按 `height<=1080` 卡的选择器对竖版只挑得到
    480×852。现在 X 帖子地址单走 `X_FMT_SELECTOR`（按短边取最高档，竖版拿得到
    1080×1920），直链就只该当备用：

    - 主地址写 `x.com/<账号>/status/<id>`，下载那一刻由 yt-dlp 现解
    - 当时解出来的直链放进 `source_fallbacks`（键和 `sources` 一样），帖子没了还有一条路
    - 帖子本身已经删了、只剩直链：spec 顶层写 `_x_cdn_why` 认领

    返回 None ＝ 没问题。**自动产的 spec 只报**（调用处），手写的是硬闸。"""
    slug = str(spec.get("slug") or "")
    if slug in LEGACY_X_CDN_PRIMARY or str(spec.get("_x_cdn_why") or "").strip():
        return None
    try:
        urls = spec_sources(spec)
    except ReelError:
        return None                     # 形状错由 spec_sources 自己报
    bad = [k for k, u in urls.items() if is_x_cdn_url(u)]
    if not bad:
        return None
    where = "、".join(f"`{k}`" if k else "`source_url`" for k in bad)
    return (f"源片 {where} 的主地址是 X 的 CDN 直链（video.twimg.com）——**它会失效**"
            "（jl-lc-eurosport / jl-tabilo-bag 两趟 probe 红在 403）。\n"
            "主地址改写帖子地址 x.com/<账号>/status/<id>（下载那一刻由 yt-dlp 现解，竖版也拿得到"
            "原画）；这条直链挪进 `source_fallbacks`（键和 `sources` 一样）当备用。"
            "帖子已经删了、只剩直链的，在 spec 顶层写 `_x_cdn_why` 认领。")


# conform 认领的源 → 基准尺寸。**只登记，不落盘**：放大裁边那一截前置到每一条读
# 这条源的 ffmpeg 链最前面（`conform_prefilter`），几何一律按 `effective_size` 算。
_CONFORM_TARGETS: dict[Path, tuple[int, int]] = {}


def conform_target(source: Path) -> tuple[int, int] | None:
    """这条源认领过 conform 就给基准尺寸，没有就 None。"""
    return _CONFORM_TARGETS.get(Path(source))


def conform_prefilter(source: Path) -> str:
    """读这条源的滤镜链要前置的那一截（带尾逗号）；没认领 conform 就是空串。

    和原来落盘那一版**同一条滤镜**（等比放大铺满再中央裁，lanczos），只是
    从「整条源片编一遍」变成「切到哪几秒就做哪几秒」。
    """
    target = conform_target(source)
    if not target:
        return ""
    tw, th = target
    return (f"scale={tw}:{th}:force_original_aspect_ratio=increase:flags=lanczos,"
            f"crop={tw}:{th},")


def conform_vf_args(source: Path) -> tuple[str, ...]:
    """单独抓一帧那种 ffmpeg 调用用的 `-vf` 参数对；没认领就是空元组。"""
    pre = conform_prefilter(source)
    return ("-vf", pre.rstrip(",")) if pre else ()


def effective_size(source: Path) -> tuple[int, int]:
    """这条源在滤镜链里的尺寸：认领了 conform 的按基准算，其余按原生量。

    conform 之后凡是拿尺寸算几何的地方（尺寸闸、裁切窗口、记分条抠框、
    contain 几何）都要走这儿，别直接 `probe_size`——那量到的是原生的 720p。
    """
    return conform_target(source) or probe_size(source)


def conform_sources(paths: dict[str, Path], spec: dict | None) -> None:
    """把声明过的源**等比放大铺满再中央裁**到基准尺寸——尺寸闸的唯一出路。

    来路：cincinnati-story 的场馆官方宣传片是 1920×1012（电影画幅），和两条
    1080 高的决赛集锦混用被 `check_sources_match` 拦下（run 31619358302）。
    那道闸说「尺寸没有出路」，对**随手混**成立；但 1012→1080 是 1.067× 的
    等比放大加两侧各 3% 的裁边，对 b-roll 素材完全可用——所以给它一条
    **显式认领**的出路（`conform: {源键: 为什么可以}`），和 `mixed_fps`
    同一个形状：认领这一步让取舍留下判据，而不是让它悄悄发生。

    - 基准 = 第一个**没被声明**的源的尺寸；全声明了要报错（总得有基准）
    - 已经同尺寸的跳过并出声（幂等：缓存恢复后每趟都会走到这儿）

    ⚠️⚠️ 2026-09-16 起**不再落盘**。原来这儿把整条源片重编一遍
    （`source_<键>_conform.mp4`，crf 16）：戴维斯杯那条两条 720p 的 ITF 集锦
    片子里各用了 6 秒，conform 却把整条编了——`统一尺寸 ruud` 165s ＋
    `统一尺寸 kjaer` 351s，占那趟 render 1095s 的 **47%**，中间文件 0.9 GB
    （render 红了还跟着进 artifact，那个 3.2 GB 的一半就是它）。现在只在
    `_CONFORM_TARGETS` 里登记「这条源按基准尺寸算」，放大裁边那一截由
    `conform_prefilter` 前置到每一条读它的 ffmpeg 链里——切段、抓帧、
    记分条抠框各自只处理自己用到的那几秒。判据
    `test_conform声明的源要真的被统一到基准尺寸`：切出来的帧和落盘那条老路
    逐像素对得上，而目录里一个 `*_conform.mp4` 都没有。
    """
    source_crop_claims(spec or {})
    for path in paths.values():
        _CONFORM_TARGETS.pop(Path(path), None)
    declared = (spec or {}).get("conform") or {}
    if not declared:
        return
    if not isinstance(declared, dict) or not all(
            isinstance(v, str) and v.strip() for v in declared.values()):
        raise ReelError('conform 要写成 {"源键": "为什么可以放大裁边"}——'
                        "认领要留下判据，光列名字不算")
    missing = sorted(set(declared) - set(paths))
    if missing:
        raise ReelError(f"conform 里的 {missing} 不在 sources 里")
    ref = next((k for k in paths if k not in declared), None)
    if ref is None:
        raise ReelError("conform 不能把所有源都声明进去——总得留一个当尺寸基准")
    tw, th = probe_size(paths[ref])
    for key, why in declared.items():
        w, h = probe_size(paths[key])
        if (w, h) == (tw, th):
            print(f"[conform] {key} 已经是 {tw}×{th}，跳过")
            continue
        _CONFORM_TARGETS[Path(paths[key])] = (tw, th)
        print(f"[conform] {key} {w}×{h} → {tw}×{th}"
              f"（等比放大铺满再中央裁，切到哪几秒做哪几秒，不落盘）——{why}")


def check_sources_match(paths: dict[str, Path], spec: dict | None = None,
                        dims: dict[str, tuple[int, int, str, float]] | None = None,
                        ) -> None:
    """多源要对得上，不一致就在这儿报，别渲到一半。**两样的严重程度不同：**

    - **尺寸**：默认共享主源裁切窗口，尺寸对不上就是裁错。source_crop 显式认领
      的源才按自身原生几何独立裁切，且仍检查真实短边下限，不走 conform。
    - **帧率**：成片跟**主源**走（`FPS`），别的源会被 `fps=` 重采样。这有代价，
      但代价随内容差得很远：50 → 25 是整齐地隔帧丢，看不出来；30 → 25 是
      六帧丢一帧，**静态说话头几乎无感，回合镜头一眼能看出一顿一顿**

    所以帧率不一致**要在 spec 里显式认领**（`mixed_fps: {源键: 为什么可以}`），
    不认领就红。原来是一律红——那会把「让当事人自己说」这类素材整个挡在门外
    （采访多是 30，赛事集锦多是 25/50）；一律放行又回到「兜底出事的时候不吭声」。
    认领这一步的作用就是**让这个取舍留下判据**，而不是让它悄悄发生。

    ⚠️ **判"不一样"要按数值比，不能按 ffprobe 的原始字符串比**。`resolve_fps`
    对 25.0 有时报 `"25/1"`、有时报 `"25"`（不同容器/remux 路径写法不同），两个
    字符串不相等，但代进 `fps=` 滤镜的效果完全相同——0 重采样。按字符串比会把
    这种情况误判成"帧率不一样"，逼人写一句撒谎的 `mixed_fps`（明明没有重采样，
    却要编一句"重采样看不出来"）。`tiafoe-story` 的 qf2026（"25"）对 sf2026
    （"25/1"）就撞过这个假阳性。
    """
    native_crops = source_crop_claims(spec or {})
    if len(paths) < 2 and not native_crops:
        return
    # 尺寸按 `effective_size`：认领了 conform 的源在滤镜链里就是基准尺寸。
    # `dims` 是 `--dry-run` 那条入口：宽高帧率从 probe.json 读（probe_sources），
    # **规则还是这一份**——7 趟几何红全在源片下完之后才红（run 36260393395 等）。
    seen = dims if dims is not None else {
        k: (*effective_size(p), *resolve_fps(p)) for k, p in paths.items()}
    for key, claim in native_crops.items():
        if key in seen and min(seen[key][:2]) < claim.get("min_height", 1080):
            raise ReelError(f"source_crop 源{key}原生短边低于声明下限，不能用缩放冒充源画质")
    ref_key = next(iter(seen))
    rw, rh, rf, rfv = seen[ref_key]
    rows = "\n  ".join(f"{k or '(主源)'}: {w}×{h} @ {f}"
                       for k, (w, h, f, _) in seen.items())
    # 只有明确认领、**全部整幅展示**（每一段都 `fit: contain`）的存档源使用独立
    # 几何；比赛源继续严格同尺寸。
    # ⚠️ 2026-09-16 之前这儿还多一条「而且必须是竖屏（w < h）」——那是给手机录屏
    # 那类存档写的，可 contain 那条路对横竖一视同仁：整幅缩进 1080×1440，不裁
    # 不取窗口，几何和基准源无关。戴维斯杯那条的英国百代 1933 新闻片是 640×480
    # 横幅、三段全 contain、`archival` 认领过、账号所有者按 URL 授权过，却在这儿
    # 被判成「尺寸对不上，裁切会静默裁错」（run 35072955589）——而它根本不裁。
    # 用 conform 走不通：640×480 等比放大铺满再中央裁到 16:9 会切掉四分之一的
    # 画面高度，正是存档素材最不该丢的东西。判据
    # `test_横幅的存档源整幅铺时不受尺寸闸管`。
    archival = archival_claims(spec)
    native_archives = set()
    for key in archival:
        uses = [s for s in (spec or {}).get("segments", []) if s.get("source") == key]
        if key in seen and uses and all(
                s.get("fit") == "contain" for s in uses):
            native_archives.add(key)
    bad_size = [k for k, (w, h, _, _) in seen.items()
                if (w, h) != (rw, rh) and k not in native_archives and k not in native_crops]
    if bad_size:
        raise ReelError(
            f"这些源片和主源 {ref_key or '(主源)'} 的尺寸对不上，裁切会静默裁错："
            f"{bad_size}\n  " + rows +
            "\n尺寸没有出路——换一条同尺寸的源片。")
    declared = (spec or {}).get("mixed_fps") or {}
    bad_fps = [k for k, (_, _, _, fv) in seen.items()
               if not math.isclose(fv, rfv, rel_tol=1e-6, abs_tol=1e-6)
               and k not in declared]
    if bad_fps:
        raise ReelError(
            f"这些源片的帧率和主源 {ref_key or '(主源)'}（{rf}）不一样：{bad_fps}\n  "
            + rows +
            f"\n成片跟主源走，它们会被重采样到 {rf}——**静态画面（采访、定镜）"
            "几乎无感，回合镜头会一顿一顿**。\n"
            "确实可以接受就在 spec 里认领，并写清为什么：\n"
            '  "mixed_fps": {"' + bad_fps[0] + '": "30 fps；这条只用来放采访的'
            '说话头，重采样看不出来"}')
    for key, why in declared.items():
        if key in seen and not math.isclose(seen[key][3], rfv, rel_tol=1e-6, abs_tol=1e-6):
            print(f"[fps] {key} 是 {seen[key][2]}，重采样到主源的 {rf}——{why}")


def _preflight_cutout(spec: dict) -> None:
    """封面要抽帧抠图就先验一次 rembg —— **在下源片之前**。

    「加新能力要同时改三处」那条已经踩过三次（playwright、Chromium、cv2），
    每次都是下完 64MB 源片、合完原声之后才死在 import 上，白跑一分半。
    这里是第四次，提前收在第 5 秒。
    """
    versus = (spec.get("cover") or {}).get("versus") or {}
    if not any((versus.get(k) or {}).get("frame_at") is not None
               for k in ("top", "bottom")):
        return
    try:
        import rembg  # noqa: F401,PLC0415
    except ImportError as exc:  # pragma: no cover - 环境问题
        raise ReelError(
            "封面要从源片抽帧抠图（versus.top/bottom 里写了 frame_at），"
            "但这台机器没有 rembg。\n"
            '装：pip install "rembg[cpu]"；'
            "或者把那一格换回官方棚拍抠图（`cutout`: 本地透明 PNG）。"
        ) from exc


def hook_lines(spec: dict) -> list[str]:
    """封面钩子按行拆开——**和 `versus_poster._solo_body` 同一个切法**。

    两处各切一遍必分叉，而分叉的样子是「闸量的行数和渲出来的不是一回事」。
    """
    cover = spec.get("cover") or {}
    return [ln.strip() for ln in str(cover.get("hook", "")).split("\n")
            if ln.strip()]


def cover_voice_matches_hook_problem(spec: dict) -> str | None:
    """封面口播和印在海报上的钩子必须是同一句话。

    2026-09-01 `osaka-four-slams-2026` 差 15 分钟就把这个错渲出去：账号所有者
    说「标题钩子写得不明不白」，我改了 `cover.hook`（**印在海报上那两行**），
    **`cover.narration` 原样留着上一版**。渲出来的封面会是——

        海报上印着   这一身缝满纸片 / 全是她自己的旧报道
        声音在念     嫁衣拆了做和服，旧报纸缝成长袍
        而且去标点后两者不同 → **再叠一条字幕**，说的是第三件事

    ⚠️ **两处各自都合格，所以没有任何一道闸比得着它们**：`hook` 那头有
    `_hook_lines_fit_the_title`（行长、行数），`narration` 那头有哑场和超长
    那两道闸。`--dry-run`、全量测试、`check_reel_landed` 一律绿，只有渲出来
    听一遍才发现声画在说两件事。这是「一个数写两处必分叉」的又一个实例，
    只不过这次分叉的不是数，是**同一句话**。

    ⚠️ **判据是字集重合度，不是逐字相同**——逐字会误伤一半的存量。口播是
    说出来的，海报是印出来的，两者天然差几个虚词（`cincinnati-story` 的
    「全美第三大网球赛事」念成「全美第三大**的**网球赛事」、`tiafoe-story`
    的「两年前，输给辛纳」念成「两年前，**他**输给**了**辛纳」）。10 条存量
    量下来重合度**全部是 1.000**（多出来的虚词本来就在句子别处出现过），
    而上面那个真错法是 **0.154**——两档之间空得能开车，`_COVER_VOICE_SIM_MIN`
    取 0.7 落在中间，离两头都远。

    ⚠️ **留了认领的出口**：本文件写着「封面那句要是**另说了一件事**，它照样
    要有字幕」，所以真要让口播和钩子讲两件事，写一句 `cover._narration_why`
    说清为什么。和 `mixed_fps` / `silent_source` 一个形状——认领这一步把
    「想清楚了」和「改了一半」分开。
    """
    cover = spec.get("cover") or {}
    narration = str(cover.get("narration") or "").strip()
    lines = hook_lines(spec)
    if not narration or not lines:
        return None
    if str(cover.get("_narration_why") or "").strip():
        return None
    flat = re.compile(r"[，。！？、,.!?\s]")
    hook_chars = set(flat.sub("", "".join(lines)))
    voice_chars = set(flat.sub("", narration))
    if not hook_chars or not voice_chars:
        return None
    overlap = len(hook_chars & voice_chars) / len(hook_chars | voice_chars)
    if overlap >= _COVER_VOICE_SIM_MIN:
        return None
    return (
        f"封面口播和海报上印的钩子不是同一句话（字集重合度 {overlap:.2f}，"
        f"低于 {_COVER_VOICE_SIM_MIN}）：\n"
        f"  海报印着  {' / '.join(lines)}\n"
        f"  声音在念  {narration}\n"
        "**改钩子就要连 `cover.narration` 一起改**——两处是同一句话，"
        "海报印一句、声音念另一句，而且去标点后两者不同时封面还会再叠一条字幕。\n"
        "真要让口播另说一件事（那时它本来就该有字幕），"
        "写一句 `cover._narration_why` 说清为什么。"
    )


def _hook_lines_fit_the_title(spec: dict) -> None:
    """钩子每行不许长到把标题字号压到 `HOOK_TITLE_PX` 以下。

    账号所有者 2026-08-14（看了 `townsend-osorio` 那张海报）：「**以后封面
    下面标题的字号就保持这种，不要再小了，所以以后要控制每行文字的数量**」。

    ⚠️ **闸装在 spec 形状这一层，不装在渲染那一层**：字号是从行长算出来的，
    行长写在 spec 里，所以 `--dry-run` 0.2 秒就能报——而渲染那一层要等到
    下完源片、跑完 TTS 之后才走到封面。这跟「返工比慢更贵」是同一条。

    ⚠️ **字号的公式不在这儿**，调 `versus_poster.hook_title_px()`。抄一份
    过来就是「一个数写两处必分叉」，而分叉那天闸会放过一条渲出来更小的钩子，
    还不报错。
    """
    lines = hook_lines(spec)
    cover = spec.get("cover") or {}
    if not lines or str(cover.get("layout", "")).strip() != "solo":
        return
    from versus_poster import (  # noqa: PLC0415
        HOOK_MAX_CHARS, HOOK_TITLE_PX, SOLO_HOOK_MAX_LINES, hook_line_width,
        hook_title_px)
    # ⚠️ **行数这一条不吃 `_LEGACY_LONG_HOOKS` 的豁免**：那张表放行的是「行太长
    # 所以字号偏小」（已发的片子不重渲），而行数超了是**版式溢出**——`STORYCOPY_TOP`
    # 2026-08-31 从 750 挪到 790 之后，第三行会把比分板的输家那一行推出画布。
    # 存量 161 条 solo 封面全是 2 行（量过），所以这条闸装上是零豁免的。
    if len(lines) > SOLO_HOOK_MAX_LINES:
        raise ReelError(
            f"封面钩子有 {len(lines)} 行，solo 版式最多 {SOLO_HOOK_MAX_LINES} 行。\n"
            "第三行会把比分板往下推出画布——`STORYCOPY_TOP` 是按两行的高度"
            "顶到安全上限的（见 versus_poster.py 那段实测）。\n"
            "钩子只有两行的位置：一行铺垫、一行落点。",
        )
    if str(spec.get("slug", "")) in _LEGACY_LONG_HOOKS:
        return
    px = hook_title_px(lines)
    if px >= HOOK_TITLE_PX:
        return
    over = [ln for ln in lines if hook_line_width(ln) > HOOK_MAX_CHARS]
    raise ReelError(
        f"封面钩子渲出来只有 {px}px，低于 {HOOK_TITLE_PX}px。\n"
        f"标题字号是按**最长那一行**算的（{versus_width()} ÷ 字数），"
        f"所以每行最多 {HOOK_MAX_CHARS} 个字位（全角 1、半角 0.5）：\n"
        + "".join(f"  · {len(ln):2d} 字 「{ln}」\n" for ln in over)
        + "**这条约束的是文案不是版式**——把长的那行拆开或者砍短，"
        "别去调字号。\n"
        "钩子只有两行的位置，讲的是「这场球发生了什么」的那一下；"
        "排名、轮次、比分海报上已经印着了，不用在这儿重说一遍。")


def _is_chinese_row(row: str) -> bool:
    """这一行是中文字幕行吗——汉字占到非空格字数的一半以上就算。

    分中英是因为**「有空格」在两种行里根本不是一回事**：英文行的空格是词与
    词之间的分界，libass 在那儿断开读起来是对的；中文行的空格多半是
    `_quote_display` 把中文标点换来的（见那儿的注释：换成空格而不是删掉，
    否则两句会糊成一坨），在那儿断开是**把一句中文从中间劈开**，谁都没要求过。
    """
    solid = [ch for ch in row if not ch.isspace()]
    if not solid:
        return False
    return sum(1 for ch in solid if "㐀" <= ch <= "鿿") * 2 >= len(solid)


def quote_overflow_rows(spec: dict) -> list[tuple[int, str, float, int, bool]]:
    """`quote` 里一行装不下的那些行：`(第几段, 那一行, 宽度, 字号, 是不是中文行)`。

    **不看豁免表**——豁免表自己的自检要建在它上面，看了就成了一盏恒真的绿灯。
    """
    out: list[tuple[int, str, float, int, bool]] = []
    for i, seg in enumerate(spec.get("segments") or []):
        if not isinstance(seg, dict):
            continue
        raw = seg.get("quote")
        if not isinstance(raw, list):
            continue
        for item in raw:
            text = item["text"] if isinstance(item, dict) else str(item)
            # ⚠️ 量的是**渲出来那一份**，不是 spec 里的原文。
            # `_quote_display(...)` 就是 `explicit_quote_cues` 真正送进字幕的那串：
            # 原英文行保留，中文行去了标点（`·` 变成空格）、比分写成「6比4」。
            # 拿原文去量，量的不是同一串字——账号所有者报的那条正是栽在这儿：
            # 原文里那个 `·` 到了屏幕上是个空格，于是整行多了一个断点。
            shown = _quote_display(str(text))
            for index, row in enumerate(shown.split("\n")):
                row = row.strip()
                if not row:
                    continue
                size = ass_row_size(shown, index)
                chinese = _is_chinese_row(row)
                # `_sub_width` 是按主读行标定的（汉字 68、数字和西文 78）；
                # 双语的英文参照行整行 46，按字号等比折算到同一个单位上。
                width = _sub_width(row) * size / _ASS_SIZE
                if width <= _SUB_MAX:
                    continue
                if " " in row and not chinese:
                    continue
                out.append((i + 1, row, width, size, chinese))
    return out


def _quote_lines_fit_the_frame(spec: dict) -> None:
    """`quote` 里手写的每一行，都要装得下一行——中文行尤其。

    **第一回（2026-08-22，fils-cobolli）：横着溢出。** 冷开场双语字幕的中文行
    手写成 24 字（`_sub_width` 23.4，上限 16），libass 对没有空格的中文没有
    断点，整行贴着左右 150px 安全边距画出去，而且**一处报错都没有**——
    `--dry-run`、`--check-narration`、`check_reel_landed`、全量测试全绿，
    是把成片从 Release 拉回来逐帧核对才看见的，白付一整趟渲染。

    **第二回（2026-09-20，jovic-stearns）：竖着溢出，而第一回那道闸正好放它过去。**
    账号所有者看完片子说「**两行英文字母、两行中文字幕的最下面的中文字幕没有
    显示全**」。那一行中文是 `伊娃 约维奇卫冕了 12 个月前的这座冠军`
    （宽 19.4，同样超着），可它**带空格**——`_quote_display` 把 `·` 换成了
    空格——于是第一回写下的那句「带空格的行 libass 自己断得开，不拦」把它
    放行了。断是断开了，**断出来的第二行把整块字幕顶到了画布外面**：四行从
    1240 往下长到 1488，画布只有 1440（烧帧量的：末行墨迹 1421–1439，本该
    到 1466）。

    ⚠️ **「libass 断得开」这句话本身没错，错在它对中文行不成立。**
    英文行的空格是词与词之间的分界，断在那儿是对的；中文行的空格是标点换来的，
    断在那儿是把一句话从中间劈开，还多长一行。所以豁免收窄成「**不是中文行**
    的带空格行」，见 `_is_chinese_row`。

    ⚠️ **同一轮在渲染那头也补了一道**（`explainer.bilingual_bottom_margin`）：
    双语字幕改成下锚，行数只往上长，底下那行中文钉死在原地——**再多几行也切
    不掉它**。两道一起才算解决：闸管「别写成这样」，下锚管「万一还是这样了，
    也不许把字切掉」。存量 spec 和自动产的 spec 走不到闸，靠的就是下锚那一道。

    ⚠️ **已发的不重渲**（消息发出去收不回来），挂进 `_LEGACY_QUOTE_OVERFLOW`，
    只许减不许加。
    """
    slug = str(spec.get("slug", ""))
    if slug in _LEGACY_QUOTE_OVERFLOW:
        return
    for seg, row, width, size, chinese in quote_overflow_rows(spec):
        why = ("中文行里的空格是 `_quote_display` 把标点换来的，libass 会在"
               "那儿折行——折出来的那一行往下长，把整块字幕顶出画布底边，"
               "最下面那行中文就被切掉了"
               if " " in row else
               "libass 对没有空格的行没法自动换行——超宽的行会贴着左右 "
               f"{_ASS_MARGIN_H}px 安全边距整行画出去")
        raise ReelError(
            f"第 {seg} 段 quote 里手写的这一行装不下一行：\n"
            f"  「{row}」（{len(row)} 字，按 {size}px 折算宽度 {width:.1f}，"
            f"上限 {_SUB_MAX}）\n"
            f"{why}，而且**渲染不报错**，要把成片拉回来逐帧看才发现。\n"
            "两条改法：把这一条拆成两条 `{\"at\": ..., \"text\": ...}`"
            "（各自钉在真实时刻上，本来就更同步），或者把这一行写短。")


#: 已经发布、不会重渲的 8 条——**只许减不许加**，自检在
#: `test_quote超宽豁免表只许减不许加`：表里每个 slug 必须真的存在、
#: 而且真的还超着，写错一个名字豁免就成了一盏恒真的绿灯。
#: ⚠️ 后 4 条是 2026-09-20 闸收窄到「中文行的空格不算断点」之后扫出来的
#: （见 `_quote_lines_fit_the_frame` 那段「第二回」）——它们一直这么发着，
#: 只是之前那道闸看不见。成片里中文被折成两行，靠同一轮改的下锚兜住不被切掉。
_LEGACY_QUOTE_OVERFLOW = frozenset({
    "alexandrova-sabalenka", "gauff-kostyuk-cincinnati-2026-qf",
    "osaka-mertens", "swiatek-kostyuk",
    "jovic-stearns-guadalajara-2026-final",
    "swiatek-rybakina-cincinnati-2026-qf",
    "tiafoe-nakashima-cincinnati-2026-sf",
    "zheng-from-low-to-us-open-comeback",
    # 导入成片的原声中文行已经烧进母带，超宽行不重渲。
    "tennis-money-story-2026",
})


def versus_width() -> int:
    """标题可用宽度，报错信息里要用。放在这儿是为了不在模块顶层 import
    `versus_poster`——它会拖进 web_assets / explainer 那一串，而 dry-run 用不上。
    """
    from versus_poster import TITLE_WIDTH_PX  # noqa: PLC0415
    return TITLE_WIDTH_PX


def _solo_scoreboard_shape(spec: dict) -> None:
    """「赛场之上」solo 封面的比分板形状——**和渲染那道闸共用一个函数**。

    ⚠️ **这一条是一次白跑的 cover run 换来的（run 687，2026-08-15）**：
    `maria-yastremska` 漏了 `cover.scoreboard`，而这条规矩当时只写在
    `versus_poster` 的渲染路径上——那儿排在下载源片之后。于是 `--dry-run`
    报「spec 形状没问题」，到 runner 上第 84 秒才红，白付一趟 checkout ＋
    装依赖 ＋ 装 Chromium。判据 `test_赛场之上的比分板形状要在dry_run就拦下来`。

    ⚠️ `versus_poster` 只在这儿 import（和 `versus_width` 同一个理由）。
    """
    cover = spec.get("cover")
    if not isinstance(cover, dict):
        return
    from versus_poster import solo_scoreboard_shape_error  # noqa: PLC0415
    problem = solo_scoreboard_shape_error(cover)
    if problem:
        raise ReelError(problem)


#: 封面大图不许放大——照片要铺满的是**成片里的那张卡**（1080×1440），不是
#: 截图时那张 2 倍图。拿 2 倍图当基准会得出「几乎每张都在放大」的假警报
#: （`tools/check_cover_resolution.py` 第一次量就这么错过）。
COVER_FILL_W, COVER_FILL_H = 1080, 1440

#: 账号所有者**逐条授权**用源片抽帧当封面的片子。
#:
#: ⚠️ **这张表和 `LEGACY_SOFT_COVERS` 语义不同，别合并。** 那张是「规矩立起来
#: **之前**发出去的存量」，所以「只许减不许加」；这张是「规矩立起来**之后**，
#: 账号所有者看过取舍、明确说这一条可以」——它**会增长**，但每加一条都必须是
#: 他亲口说的，不是谁觉得找不到图就往里塞。混进一张表的话，下一个人分不出
#: 哪些是真存量、哪些是授权例外，而 `LEGACY_SOFT_COVERS` 的「只许减不许加」
#: 那个不变量也就废了。
#:
#: 自检和 `LEGACY_SOFT_COVERS` 共用（`test_封面大图一律用官方高清图不许抽帧`）：
#: 表里每个 slug 必须真的存在、而且真的还过不了这道闸。
#:
#: - `wu-duckworth-us-open-2026-r2`：2026-09-03 美网男单第二轮。官方高清实拍
#:   在推片窗口内**结构性地拿不到**（美东 9/2 夜场，主批要等次日 01:00~03:00Z；
#:   两个球员的 tag ＋ 按 title 扫最近 600 条，四条渠道一致为空，详见 spec 的
#:   `cover.portrait._frame_why`）。我把「等图」「你给图」「松这一次口径」三条
#:   摆出来，账号所有者选了第三条。⚠️ 这一条上抽帧**反而比官方图清楚**：
#:   源片 1920×1080 铺 1080×1440 是放大 1.33 倍，而美网官方图封顶 1280×720、
#:   要放大 2.00 倍。
#: - `zhiyenbayeva-bouzas-bjk-cup-2026`：2026-09-23 比利·简·金杯总决赛 1/4决赛
#:   第一场单打。推片窗口内官方图**还没发**：金杯官网直播页头图换成了第二场的
#:   普京采娃，WTA photo-resources 和 AP 都查空，西语媒体转载的一张是马德里站
#:   资料图、另一张只有 1200×800（详见 spec 的 `cover.portrait._frame_why`）。
#:   我把「授权抽帧现在推」「等官网赛后稿的图」两条摆出来，账号所有者选了前者。
#:   源片 1920×1080，铺 1080×1440 是放大 1.33 倍。
#: - `wang-prozorova-singapore-2026-qf`：2026-09-25 新加坡 1/4决赛。推片后账号
#:   所有者要换封面，而她这一场的官方实拍还没发（WTA 图库、AP 都只有赢家
#:   普罗佐罗娃那张），本站前两轮那两张官方图都已用过（「这张用过了」「这张
#:   太丑了」）。我把赢家本场官方图、她美网官方图、本场抽帧、等图四条渲成
#:   预览摆出来，账号所有者选了抽帧（23.0s 近景，render run 36128217087）。
#:   源片 1920×1080，放大 1.33 倍。
#: - `bublik-jodar-laver-cup-2026`：2026-09-25 拉沃尔杯首日第 3 场。⚠️ **这一条
#:   不是他当面点的头**：账号所有者睡前说「继续盯着拉沃尔杯后面两场比赛，然后做
#:   赛场之上视频」，授权无人值守做完；推片窗口内官网 WordPress 媒体库本场没有
#:   霍达尔的赛中实拍（终场后 80 分钟只多了播客和采访缩略图，find_cover_photo
#:   三档查过），X／AP／ATP 沙箱和 runner 都挡。同样的情形他前三次都选了抽帧
#:   （上面三条），所以按那个口径先推；**早上他要换图，删掉这一行、换 image、
#:   重渲重推**。源片 1920×1080，放大 1.33 倍。
#: - `medvedev-royer-hangzhou-2026-r2`：2026-09-26 杭州 ATP250 第二轮（北京 21:20
#:   打完）。按下面那条常设授权走：终场后约 20 分钟，find_cover_photo 查 AP、WTA
#:   photo-resources 都是 0，赛后稿没有图、主办方战报未发。用 161.4s 赛点后正脸
#:   直视镜头的近景，源片 1920×1080，放大 1.33 倍。
#: - `wong-vallejo-hangzhou-2026-r2`：2026-09-26 杭州 ATP250 第二轮（北京深夜打完）。
#:   按下面那条常设授权走：find_cover_photo 查 AP、ATP 赛事图库都是 0，赛后稿没有图。
#:   用源片（Tennis TV 第四比赛日合集最后一段）689.8s 赢球后正脸的近景。
#: - `medvedev-wong-hangzhou-2026-qf`：2026-09-27 杭州 ATP250 1/4决赛（北京 22:47
#:   打完）。按下面那条常设授权走：终场后近两小时 find_cover_photo 查 AP、WTA
#:   photo-resources 都是 0。账号所有者 2026-09-28 选了封面放梅德韦杰夫（黄泽林在源片里
#:   没有清楚的正脸）。用赛后梅德韦杰夫正脸近景（Tennis TV 1/4 决赛合集 384.4s），
#:   源片 1920×1080，放大 1.33 倍。
#: - `zverev-tien-laver-cup-2026`：2026-09-27 拉沃尔杯第三天第 10 场（夺冠一场，北京 23:14
#:   打完）。按下面那条常设授权走：终场后约 45 分钟，拉沃尔杯官网 WordPress 媒体库本场只有
#:   两张视频缩略图（Getty 第二天的图是次日 14:14Z 才批量上的），AP、WTA photo-resources 0。
#:   用 126.0s 拉沃尔杯点之后张臂正脸的近景，源片 1920×1080，放大 1.33 倍。
#: - `two-handled-racket-maric-2026`：2026-09-28 网球有故事·两个握柄的球拍。主角马里奇是
#:   法国业余选手，没有任何官方图库；Natural Tennis 官网那张只有约 520px 宽。按下面那条
#:   常设授权走，用 Tennis Legend 竖版源片 5.0s 正手引拍、脸偏正面睁眼那一帧，源片 608×1080，
#:   放大 1.78 倍（spec 的 `_frame_why` / `_low_res_why` 写全了）。
#: - `davidovich-fokina-basilashvili-chengdu-2026-sf`：2026-09-28 成都半决赛（北京 19:08
#:   打完）。按下面那条常设授权走：终场后约一小时，WTA photo-resources、WTA 赛后稿、
#:   四川在线体育频道都没有本场图，搜狗微信撞反爬、AP 这一档没跑通。用 47.1s 第二盘破发到
#:   2-0 之后走回底线、正脸睁眼的近景，源片 1920×1080，放大 1.33 倍。
#: - `rublev-jacquet-hangzhou-2026-sf`：2026-09-28 杭州 ATP250 半决赛（北京 19:10 前后
#:   打完）。按下面那条常设授权走：终场后约三小时 find_cover_photo 查 WTA photo-resources、
#:   赛后稿头图 0，AP 页面没取到，搜狗微信列出的图都是前一天 1/4 决赛的。用 Tennis TV
#:   半决赛合集 33.5s 首盘发球后正脸睁眼的近景，源片 1920×1080，放大 1.33 倍。
#: - **2026-09-26 起**账号所有者给了常设授权：「没有高清大图可备选的话，抽帧也
#:   可以，但是要尽量清晰偏正面的图片」（CLAUDE.md 同名一节）。之后的条目不用再
#:   逐条问，但照旧要在这里登记一行、在 spec 的 `_frame_why` 写清四类源各查了什么。
#: - **2026-09-27 起**抽帧推出去之后官方图一到，`reel-cover-upgrade.yml` 自动换图
#:   重推（O4）；换过的 slug 由 `auto_upgraded_frame_covers()` 从这张表里减掉，
#:   不用回来删行。
OWNER_APPROVED_FRAME_COVERS = frozenset({
    "noskova-alexandrova",  # 2026-09-26常设授权；2026-10-06四类源与本场正脸证据见spec/_frame_why。
    "yastremska-chwalinska",  # 2026-09-26常设授权；本场官方图检索与36.8秒正面帧证据见spec。
    "safiullin-bu-hangzhou-2026-qf",  # Standing authorization; source-frame evidence in spec.
    "wu-duckworth-us-open-2026-r2",
    "zhiyenbayeva-bouzas-bjk-cup-2026",
    "wang-prozorova-singapore-2026-qf",
    "bublik-jodar-laver-cup-2026",
    "medvedev-royer-hangzhou-2026-r2",
    "wong-vallejo-hangzhou-2026-r2",
    "medvedev-almaty-title-run-2026",  # 2026-10-25常设授权；ATP Media决赛日只有两张无EXIF截图，四类源与捧杯正脸帧证据见spec/_frame_why。
    "medvedev-wong-hangzhou-2026-qf",
    "zverev-tien-laver-cup-2026",
    "two-handled-racket-maric-2026",
    "davidovich-fokina-basilashvili-chengdu-2026-sf",
    "rublev-jacquet-hangzhou-2026-sf",
    "medvedev-safiullin-hangzhou-2026-sf",  # 2026-09-26 常设授权；官方图四类源查过无可用高清，见 spec _frame_why。
    "wangxiyu-wangxinyu-wuhan-2026-r1",  # 2026-09-26 常设授权；终场约一个半小时官方图未上线，267.2秒正脸握拳帧，见 spec _frame_why。
    "one-handed-backhand-story-2026",  # 2026-09-26常设授权；ATP Media接口有巴塞尔官方图但本会话网络拒图片站与Actions附件、取不进来，2015法网官方集锦169.1秒夺冠后正脸帧，见spec/_frame_why。
})

#: 「封面大图一律用官方高清实拍」这条规矩（账号所有者 2026-08-16 重申）立起来
#: **之前**发出去的片子。已发的不为封面重渲——微信那条消息发出去收不回来。
#:
#: ⚠️ **这张表在工具里，不在测试里**，因为 `--dry-run` 也要能跑存量：闸装在
#: `validate_spec` 上，不放过它们的话，任何一条老 spec 都 dry-run 不动了
#: （`test_dry_run秒级返回且一个字节都不下载` 这类测试正是拿老 spec 跑的）。
#: `_LEGACY_LONG_HOOKS` 是同一个形状，也在这个文件里。
#:
#: **只许减不许加**，自检在 `test_封面大图一律用官方高清图不许抽帧`：表里每个 slug
#: 必须真的存在、而且真的还过不了这道闸——写错一个名字，豁免就成了一盏恒真的绿灯。
LEGACY_SOFT_COVERS = frozenset({
    # 封面是从源片抽的帧
    "alexandrova-sabalenka", "anisimova-bartunkova", "arango-venus",
    "baez-dimitrov", "bartunkova-charaeva", "bejlek-pliskova", "bencic-eala",
    "bencic-townsend", "boisson-krueger", "boulter-volynets",
    "chwalinska-gibson", "cincinnati-story", "djokovic-tirante",
    "eala-mcnally", "eala-parks", "eala-pegula-final", "fernandez-andreeva",
    "fonseca-ruud", "fritz-jodar-final", "gauff-korneeva", "gauff-sakkari",
    "gea-shapovalov", "hewitt-washington", "hijikata-monfils", "kenin-lys",
    "kovacevic-khachanov", "landaluce-draper", "maria-yastremska",
    "medvedev-zandschulp", "nakashima-jodar-montreal-sf", "noskova-mcnally",
    "osaka-fernandez", "osaka-mertens", "ostapenko-frech", "pegula-rakhimova",
    "rybakina-kasatkina", "rybakina-li", "rybakina-samsonova", "shang-rublev",
    "shang-vallejo", "shelton-fonseca", "shelton-mensik",
    "shelton-tien-montreal-sf", "shnaider-pegula", "sonmez-anisimova",
    "svitolina-alexandrova", "svitolina-anisimova", "swiatek-golubic",
    "swiatek-kostyuk", "swiatek-shnaider", "swiatek-svitolina-toronto-sf",
    "tirante-fritz", "tsitsipas-royer", "wang-kasatkina", "wang-vandewinkel",
    "wangxiyu-timofeeva", "zhang-ostapenko", "zhang-putintseva",
    "zhang-sabalenka", "zverev-griekspoor",
    # 封面给的是照片，但它撑不满 1080×1440，也就是在放大
    "jodar-fils-montreal-qf", "shang-darderi-montreal-2026",
    "shelton-nakashima-montreal-final", "swiatek-rybakina-toronto-final",
    "zheng-lanlana",
    # ⚠️ **2026-08-17 追加的这一批**：抽帧那条路原来靠一句 `_frame_why` 就能
    # 放行，这天把那个口子封了（见 `cover_photo_problem`），于是这些**已经发出去
    # 的**片子要显式挂进来。已发的不重渲——微信那条消息收不回来。
    "altmaier-musetti", "fonseca-van-de-zandschulp", "fritz-michelsen",
    "gauff-samsonova", "halys-deminaur", "jodar-shapovalov", "sabalenka-gibson",
    "svitolina-valentova", "trungelliti-medvedev", "tsitsipas-auger-aliassime",
    "wangxiyu-fernandez", "zhang-day", "zhang-li", "zverev-norrie",
})


def auto_upgraded_frame_covers(path: Path | None = None) -> frozenset:
    """`tools/cover_upgrade.py` 已经自动换成官方实拍的 slug（`data/cover_upgrades.json`
    里 `status: upgraded` 的那些）。

    账号所有者 2026-09-27 O4「自动换图重推」：抽帧封面推出去之后官方图一到，定时
    班次自己换图、重渲、重推。`OWNER_APPROVED_FRAME_COVERS` 的自检要求「补上真图
    之后也该删」——**机器不去改这个 Python 文件，改的是那份账**，这里减掉。
    方向只会收紧（豁免变少），账读不到就当没换过（豁免照旧，闸不会因此变松）。
    """
    path = path or Path(__file__).resolve().parents[1] / "data" / "cover_upgrades.json"
    try:
        rows = json.loads(path.read_text(encoding="utf-8")).get("upgrades") or {}
    except (OSError, ValueError, AttributeError):
        return frozenset()
    return frozenset(slug for slug, row in rows.items()
                     if isinstance(row, dict) and row.get("status") == "upgraded")


# 表里的字面量留着（那是账号所有者逐条授权的来路），自动换过图的在这儿减掉。
OWNER_APPROVED_FRAME_COVERS = OWNER_APPROVED_FRAME_COVERS - auto_upgraded_frame_covers()


def cover_photo_problem(spec: dict) -> str | None:
    """封面大图：要么是**官方高清实拍**，要么显式认领「我抽帧了，为什么」。

    ## 来路

    账号所有者 2026-08-16，一条消息里说了三遍：「封面一定要选高清大图，不然
    没人愿意点进去看」「抽帧的图都不太清晰啊」「**都说了**不要用截图抽帧的
    这种方式去做封面大图，非常的不清晰啊！去找官方的。高清图片呀」。

    ⚠️ **「都说了」是给我的。** 这条规矩 CLAUDE.md 里一直写着（「封面用真实
    照片，不要从视频里抽帧」），连账都算过：1920×1080 的一帧铺 3:4 要放大
    1.33~1.78 倍，而**源片是压缩转播流，换帧、锐化都救不回来**。规矩没变，
    是实现漂了——`solo` 版式给了 `frame_at` 这条近路，于是每条片子都走它。
    本文件另一处早写过同一个形状：「规矩写对了，实现是空的」。

    ## 两道闸，各拦一头

    - **抽帧要认领**：写了 `portrait.frame_at` 就必须写 `portrait._frame_why`
      ——说清四类源各自查了什么、结果如何。和 `mixed_fps` / `silent_source` /
      `cover._layout_why` 一个形状：**认领这一步把「想清楚了」和「凑合一下」
      分开**。这不是给抽帧留后门，是让它变成一次看得见的决定
    - **给了照片就不许放大**：照片短边撑不满 1080×1440 的话，它比抽帧还糊
      ——那正是这条规矩要防的东西，换个来源不算过关

    ## 官方高清图上哪儿拿（2026-08-16 实测，别每次现搓）

        赛后稿   tools/fetch_wta_cover_photo.py --tournament <id> --year <年>
                 --match <MatchID> --surnames <姓> <姓>
        没赛后稿 www.wtatennis.com/videos/highlights 的 HTML 里挂着每条集锦的
                 头图（`photo-resources/<年>/<月>/<日>/<uuid>/<姓>-R2-<摄影师>.jpg`）
        取原图   photoresources.wtatennis.com/<那条路径>**?width=4000**
                 ⚠️ 不带 `width` 参数是 **400**，`/wta/photo/` 那个前缀换了
                 uuid、直接拿会 **403**——两种失败都不长得像「这张图不存在」

    ⚠️ **只管 `cover.portrait`（封面大图），不管 `cover.versus.top/bottom`。**
    那两格是**抠图**，账反过来：本场抽帧裁出来的人 660×1040 落进 634px 的槽位
    是 0.61× 缩小（更锐），官方棚拍图裁到胯只有 265×410、要放大 1.55×（最软）
    ——CLAUDE.md「上面这条只管『整帧铺满』，不管『抠出来的人』」记的就是这个。
    判据宁可窄，不可宽。
    """
    if str(spec.get("slug") or "") in (LEGACY_SOFT_COVERS
                                      | OWNER_APPROVED_FRAME_COVERS):
        return None
    cover = spec.get("cover")
    if not isinstance(cover, dict):
        return None
    art = cover.get("portrait")
    if not isinstance(art, dict):
        return None
    image = art.get("image")
    if not image:
        if art.get("frame_at") is None:
            return None
        # ⚠️⚠️ **2026-08-17：`_frame_why` 不再放行。**
        # 账号所有者：「我觉得还是要**找到对应比赛的高清大图**是最重要的
        # **前置条件**，不然封面不清晰没有吸引力」。
        #
        # 原来这儿写一句话就能过去，于是 100 条 solo 里 **74 条**走了抽帧——
        # 「认领」这个形状在别处管用（`mixed_fps` / `silent_source`），
        # 在这儿不管用：**它把一件该在开工之前做完的事，变成了收工之后补一句话**。
        # 前置条件的意思是没有它就不开工，不是有了它更好。
        return (
            "封面大图是从源片抽的帧（portrait.frame_at），而**封面一律先找官方"
            "高清实拍**（账号所有者 2026-08-16：「不要用截图抽帧的这种方式去做"
            "封面大图，非常的不清晰啊！去找官方的」）。\n"
            "四类源按顺序过一遍：\n"
            "  ① 赛事/协会官方图库——WTA 这条最省事，两步：\n"
            "     python3 tools/fetch_wta_cover_photo.py --tournament <id> "
            "--year <年> --match <MatchID> --surnames <姓> <姓>\n"
            "     没赛后稿就翻 www.wtatennis.com/videos/highlights 的 HTML，"
            "每条集锦都挂着自己的头图；取原图要带 ?width=4000\n"
            "  ② 赛事/协会新闻页（/en/media/news 这类，别只试 /photos）\n"
            "  ③ 新闻站、图片社转载、官方社媒\n"
            "  ④ Commons / Openverse / Flickr\n"
            "\n一条命令把三档一起跑（⚠️ **`--site` 和 `--date` 都要给**，"
            "不给的话赛事官网那一档整个不跑，而它最常有图；`--date` 要填这场球的"
            "**当地**日期，夜场在北京是次日）：\n"
            "  python3 tools/find_cover_photo.py --player <姓> --event <赛事名> "
            "--site <赛事域名> --date <当地日期>\n"
            "\n⚠️ **写一句 `_frame_why` 不再能放行了。** 账号所有者 2026-08-17："
            "「还是要**找到对应比赛的高清大图**是最重要的**前置条件**，"
            "不然封面不清晰没有吸引力」——前置条件的意思是**没有它就不开工**。\n"
            "⚠️ **拦住不是目的，目的是给读者一张好图**（账号所有者 2026-08-17："
            "「不开工不是目的，目的是要有好的图片给人好的体验，"
            "**所以想办法解决而不是不做**」）。查空之后按这个顺序办，"
            "**别直接跳过这场**：\n"
            "  ① **确认是「还没发」还是「真没有」**——夜场的图要等约 24 小时"
            "（打完已过午夜 → 归次日那一辑 → 次日晚上才发）。还没发就**等**："
            "片子可以先渲，封面最后定，图一落地换上去再推\n"
            "  ② **换个查法再来一遍**——同一个赛事有好几位摄影师、好几套文件名"
            "（`CincinnatiOpen_<YYYYMMDD>_` / `<MMDDYY>_DAY-N_` / "
            "`CincyOpen<M.D.YY>`），只认一套会漏掉三分之二；姓能撞的时候"
            "`--player` 要给文件名里的全名写法\n"
            "  ③ **再扩渠道**——Getty（`GettyImages-<id>.jpg` 走 WTA CDN "
            "`?width=4000`，说明页自带四要素）、WTA 单条集锦视频页的头图、"
            "当地报纸的每日图集（原图 4800px 级）、球员和赛事的官方社媒；"
            "**亚洲赛季加 `--zh <中文名> --zh <对手> --city <城市>`**（搜狗微信公众号＋"
            "当地网站：hu-kopriva / zhang-wong / bu-majchrzak 换上的实拍都出自这一档）\n"
            "  ④ 真到了「翻到底就是没有」，那是一个**要说出来的结论**，"
            "不是一次静悄悄的跳过——把①②③各查了什么、结果如何写清楚")
    path = Path(str(image))
    if not path.exists():
        return f"封面大图找不到：{path}"
    try:
        from image_probe_cache import probe_image  # noqa: PLC0415

        # Complete decoding is shared with the asset gate; EXIF dimensions do
        # not require copying/transposing millions of pixels. Unreadable image
        # or EXIF still declines this geometry check, as before; the separate
        # asset gate continues to reject failed complete decodes.
        probe = probe_image(path)
        if probe.problem or probe.oriented_size is None:
            return None
        width, height = probe.oriented_size
    except Exception:                     # noqa: BLE001 — 读不出尺寸就不判
        return None
    crop = art.get("crop")
    if isinstance(crop, (list, tuple)) and len(crop) == 4:
        width = round(width * (float(crop[2]) - float(crop[0])))
        height = round(height * (float(crop[3]) - float(crop[1])))
    if width <= 0 or height <= 0:
        return f"封面大图裁完是空的：{path}（crop={crop}）"
    zoom = float(art.get("zoom") or 1.0)
    fill = min(width / COVER_FILL_W, height / COVER_FILL_H) / max(zoom, 1e-6)
    if fill >= 1.0 or str(art.get("_low_res_why") or "").strip():
        return None
    return (
        f"封面大图撑不满卡片：{path.name} 裁完 {width}×{height}"
        f"，铺 {COVER_FILL_W}×{COVER_FILL_H}"
        f"{f'（zoom {zoom:g}）' if abs(zoom - 1.0) > 1e-9 else ''}"
        f"只有 {fill:.2f}×，也就是要放大 {1 / fill:.2f} 倍。\n"
        "**放大过的照片和抽帧一样糊**，换个来源不算过关——账号所有者要的是"
        "「高清大图」。回去拿原图（WTA 那条路带 ?width=4000 能到 4000px 宽），"
        "或者把 zoom 收回去。\n"
        "确实只有这一张（历史照片、独家时刻），就写一句 "
        "`cover.portrait._low_res_why` 认领这个取舍——CLAUDE.md「精准优先于"
        "清晰，但要在 credits 里写明放大了多少」说的就是这种情况。")


# 这些 spec 在 2026-08-22 的硬闸落地前就已经存在：它们从源片后段抽冷开场，
# 正文却停在结局之前。名单只给**全仓存量审计**用，不是渲染豁免——`render`、
# `--dry-run`、`--check-narration` 都走默认的严格校验，同 slug 再跑也会当场失败。
# **合并后只许减不许加**；修好一条就销一条，不能拿名单给新问题开绿灯。
LEGACY_MISSING_ENDING_PAYOFF = frozenset({
    "baez-dimitrov",
    "bejlek-keys-cincinnati-2026-qf",
    "bucsa-chwalinska",
    "cirstea-bartunkova",
    "cobolli-jodar",
    "fonseca-ruud",
    "fritz-nakashima-cincinnati-2026-qf",
    "gauff-kostyuk-cincinnati-2026-qf",
    "jodar-fils-montreal-qf",
    "landaluce-draper",
    "nakashima-borges",
    "noskova-tauson",
    "shang-darderi-montreal-2026",
    "shelton-tien-montreal-sf",
    "wangxiyu-keys",
    "zverev-paul",
})

# 同一天扫描出的另一笔存量：这些倒序冷开场早于显式声明字段，机器不能替人猜
# 它究竟是「最后一球预告」还是普通后段高光。这里把**尚待人工分类**的 slug
# 钉死，避免为了让全仓盘点继续跑就把“没声明的一律放过”写成永久漏洞。
# 生产校验完全不读这个豁免；同 slug 重渲照样必须先补 true/false。合并后也只许减。
LEGACY_UNDECLARED_ENDING_PAYOFF = frozenset({
    "alexandrova-sabalenka",
    "altmaier-musetti",
    "anisimova-bartunkova",
    "anisimova-eala",
    "anisimova-noskova",
    "arango-venus",
    "auger-aliassime-cerundolo",
    "baez-dimitrov",
    "bartunkova-charaeva",
    "bejlek-pliskova",
    "bejlek-sabalenka",
    "bencic-eala",
    "bencic-townsend",
    "boisson-krueger",
    "borges-rublev",
    "boulter-volynets",
    "bouzkova-jovic",
    "bucsa-chwalinska",
    "cirstea-bartunkova",
    "cirstea-kalinskaya",
    "cirstea-pegula",
    "cobolli-blockx",
    "cobolli-jodar",
    "djokovic-tirante",
    "eala-anisimova",
    "eala-mcnally",
    "eala-parks",
    "eala-ruse",
    "faria-shelton",
    "fernandez-andreeva",
    "fery-deminaur",
    "fils-deminaur",
    "fils-tirante",
    "fonseca-ruud",
    "fonseca-van-de-zandschulp",
    "fritz-merida",
    "fritz-michelsen",
    "fritz-oconnell",
    "gauff-bouzkova",
    "gauff-korneeva",
    "gauff-li",
    "gauff-sakkari",
    "gauff-samsonova",
    "halys-deminaur",
    "hijikata-monfils",
    "jodar-fils-montreal-qf",
    "jodar-shapovalov",
    "jodar-tabilo",
    "kenin-lys",
    "kostyuk-andreeva",
    "kovacevic-khachanov",
    "krejcikova-bejlek",
    "landaluce-draper",
    "lehecka-fils",
    "maria-yastremska",
    "musetti-faria",
    "nakashima-borges",
    "nakashima-medvedev",
    "navarro-kalinina",
    "noskova-boulter",
    "noskova-tauson",
    "osaka-fernandez",
    "osaka-mertens",
    "ostapenko-frech",
    "parry-mertens",
    "paul-cobolli",
    "pegula-anisimova",
    "pegula-navarro",
    "pegula-rakhimova",
    "pegula-waltert",
    "rybakina-frech",
    "rybakina-gauff-toronto-sf",
    "rybakina-li",
    "rybakina-osaka",
    "rybakina-samsonova",
    "rybakina-shnaider",
    "sabalenka-gibson",
    "sabalenka-wang",
    "shang-darderi-montreal-2026",
    "shelton-fonseca",
    "shelton-nakashima-montreal-final",
    "shelton-tien-montreal-sf",
    "shnaider-chwalinska",
    "shnaider-pegula",
    "snigur-keys",
    "sonmez-anisimova",
    "sonmez-kasatkina",
    "stearns-tauson",
    "svitolina-alexandrova",
    "svitolina-anisimova",
    "svitolina-valentova",
    "swiatek-arango",
    "swiatek-golubic",
    "swiatek-kostyuk",
    "swiatek-parry",
    "swiatek-rybakina-cincinnati-2026-qf",
    "swiatek-rybakina-toronto-final",
    "swiatek-sakkari",
    "swiatek-shnaider",
    "swiatek-svitolina-toronto-sf",
    "tiafoe-auger-aliassime",
    "tirante-landaluce",
    "tirante-mensik",
    "townsend-osorio",
    "townsend-rybakina",
    "trungelliti-medvedev",
    "tsitsipas-auger-aliassime",
    "tsitsipas-royer",
    "wang-vandewinkel",
    "wang-vekic",
    "wang-xinyu-story",
    "wangxiyu-fernandez",
    "wangxiyu-keys",
    "wangxiyu-timofeeva",
    "williams-sisters-cincinnati",
    "zhang-day",
    "zhang-li",
    "zverev-atmane",
    "zverev-norrie",
    "zverev-paul",
})

# 0.25 秒给转场切点留约 6 帧容差；除此之外不设任意的 20 秒门槛。真实 spec 里
# `wang-vandewinkel` / `bejlek-sabalenka` / `svitolina-valentova` 的第 1、2 段只倒了
# 9.4~12.4 秒，但第 3 段以后才真正回到比赛前段——只看第 2 段会把它们漏掉。
ENDING_PAYOFF_TOL = 0.25


def ending_payoff_problem(
    spec: dict, *, primary: str | None = None,
    allow_published_legacy: bool = False,
) -> str | None:
    """拦住「冷开场剧透了结局，正文却在兑现前结束」。

    判据只在**同一条源片的时间轴**里工作：第 1 段比后续任一同源片段晚，就说明
    正文发生过倒叙；最后一个同源片段必须重新走到冷开场末尾。第 2 段可能仍是
    赛后落点，所以不能把它当正文起点；多源 spec 的省略 `source` 也必须像
    `parse_segments` 一样归到真实主源，不能拿两条源的时间码互相比较。

    每一条这种冷开场都要显式写 `_ending_payoff_required: true|false`——有没有
    `quote`、有没有中文旁白都不能替机器回答画面语义。写 true 时，正文的同源
    窗口并集必须真正覆盖整段冷开场；这样只在后面补一段握手、靠更大的 `end`
    蒙混过关也会失败。false 是人工确认「这只是后段高光，不是结局预告」，仍然
    要守正文最终走到其后的基础闸。

    这道闸不靠旁白关键词，也不要求现场声之外必须有人说话；它只核故事时间线
    有没有把已经承诺的结局兑现，所以不会把有完整观众声的静默庆祝误判成哑场。

    `allow_published_legacy` 只给全仓离线盘点读取旧 spec；所有生产调用都用默认
    false。名单因此不会让同 slug 的修改或重新渲染逃过这道闸。
    """
    if (spec.get("editorial") or {}).get("mode") != "match_review":
        return None
    slug = str(spec.get("slug") or "")
    if allow_published_legacy and slug in (
            LEGACY_MISSING_ENDING_PAYOFF | LEGACY_UNDECLARED_ENDING_PAYOFF):
        return None
    raw = spec.get("segments") or []
    if len(raw) < 2 or raw[0].get("image"):
        return None
    first = raw[0]
    try:
        first_start = float(first["start"])
        first_end = float(first["end"])
    except (KeyError, TypeError, ValueError):
        return None                    # 字段形状由 parse_segments 报更准确的错
    if first_end <= first_start:
        return None

    if primary is None:
        declared = spec.get("sources")
        primary = (str(next(iter(declared)))
                   if isinstance(declared, dict) and declared else "")

    def _source(seg: dict) -> str:
        # 和 parse_segments 的 `s.get("source", primary)` 保持同一语义；
        # 不能写 `or primary`，显式空键和没写 source 不是一回事。
        return str(seg.get("source", primary))

    source = _source(first)
    body: list[tuple[int, float, float]] = []
    for index, seg in enumerate(raw[1:], 1):
        if seg.get("image") or _source(seg) != source:
            continue
        try:
            start, end = float(seg["start"]), float(seg["end"])
        except (KeyError, TypeError, ValueError):
            continue                  # parse_segments 随后给字段形状的准确报错
        if end > start:
            body.append((index, start, end))
    if not body or min(start for _, start, _ in body) + ENDING_PAYOFF_TOL >= first_start:
        return None                    # 同源正文没有倒叙，不是这道闸管的结构

    if "_ending_payoff_required" not in first:
        return (
            "第 1 段是从后段抽来的冷开场，却没声明 "
            "`_ending_payoff_required`。\n"
            "它如果包含最后一球、结果确认或庆祝就写 true，正文必须完整重放；"
            "只是后段高光、不承担结局就写 false。不能让机器靠字幕关键词猜。")
    exact = first.get("_ending_payoff_required", False)
    if not isinstance(exact, bool):
        return "第 1 段的 `_ending_payoff_required` 只能写 true 或 false。"

    body_end = body[-1][2]
    if body_end + ENDING_PAYOFF_TOL < first_end:
        return (
            f"正文收在源片 {body_end:.2f}s，但冷开场已经预告到 {first_end:.2f}s："
            "结局只在开头出现，正文没有重新兑现。\n"
            "把完整制胜分、结果确认和第一波庆祝作为最后一段再放一次；"
            "**冷开场是预告，不是结尾的替身**。片尾前必须让观众按时间顺序看见"
            "这场比赛真的结束。")

    if not exact:
        return None

    # 按源片时间排序合并窗口，确认 [first_start, first_end] 没有被跳过。
    # 单看最后一个 end 会把「直接补一段更晚的握手」误当成完整制胜分。
    covered = first_start
    for _, start, end in sorted(body, key=lambda item: (item[1], item[2])):
        if end + ENDING_PAYOFF_TOL < covered:
            continue
        if start > covered + ENDING_PAYOFF_TOL:
            break
        covered = max(covered, end)
        if covered + ENDING_PAYOFF_TOL >= first_end:
            return None
    return (
        f"冷开场要求正文完整重放源片 {first_start:.2f}–{first_end:.2f}s，"
        f"但正文只连续覆盖到 {covered:.2f}s。\n"
        "不能只补更晚的握手／反应来让时间码变大；完整制胜分、结果确认和"
        "第一波庆祝必须真的出现在正文里。")



#: 「赛场之上」冷开场硬闸落地（2026-09-25）之前就已经发出去、第 1 段不是赢球后
#: 冷开场的片子。按「已发的不重渲」豁免（消息收不回来）。
#:
#: ⚠️ **只许减不许加**，表自带自检（`test_冷开场豁免表只许减`）：每个 slug 必须
#: 真的存在、而且真的还在违规——修好一条就删一条，不然它会替新的违规兜底。
LEGACY_NO_COLD_OPEN = frozenset({
    "bu-zheng-hangzhou-2026-r1",
    "cerundolo-zhou-chengdu-2026-r1",
    "chwalinska-gibson",
    "eala-fernandez",
    "eala-osaka",
    "eala-parks",
    "eala-svitolina",
    "eala-zheng",
    "fritz-jodar-final",
    "gea-shapovalov",
    "hu-kopriva-chengdu-2026-r1",
    "medvedev-damm",
    "nishikori-shang",
    "oliynykova-chwalinska-singapore-2026-r2",
    "potapova-venus",
    "prozorova-eala-singapore-2026-r2",
    "shang-darderi-montreal-2026",
    "shang-mannarino-chengdu-2026-r1",
    "shang-vallejo",
    "wang-garland-singapore-2026-r2",
    "wang-kasatkina",
    "wang-pareja",
    "wang-samsonova",
    "wong-brooksby",
    "wong-gea",
    "wong-lehecka",
    "zhang-putintseva",
    "zhang-wong-hangzhou-2026-r1",
})


#: 「没配音的段要有中英原声字幕」那道闸（2026-09-26）落地之前已经发出去的片子，
#: 表在 `data/legacy_unvoiced_quote.json`，只许减不许加。
_UNVOICED_QUOTE_LEGACY = Path(__file__).resolve().parents[1] / "data" / "legacy_unvoiced_quote.json"
_CJK = re.compile(r"[\u4e00-\u9fff]")


def legacy_unvoiced_quote() -> frozenset:
    try:
        data = json.loads(_UNVOICED_QUOTE_LEGACY.read_text(encoding="utf-8"))
    except FileNotFoundError:
        return frozenset()
    return frozenset(data.get("reels") or ())


def _bilingual(text: str) -> bool:
    """「原文一行＋中文一行」：有带汉字的一行，也有不带汉字的一行（原文可以是纯数字，
    和 `test_原声解说的字幕一律中英双语` 同一个判法）。"""
    lines = [x for x in str(text).split("\n") if x.strip()]
    return (len(lines) >= 2 and any(_CJK.search(x) for x in lines)
            and any(not _CJK.search(x) for x in lines))


def unvoiced_quote_problem(spec: dict, *, legacy: frozenset | None = None) -> str | None:
    """没有我们配音的视频段，解说要留成 `quote`，配中英双语字幕。

    账号所有者 2026-09-26，两句话：
    「**以后务必要保证冷开场的解说有中英文字幕**」（看完 `wong-vallejo-hangzhou-2026-r2`，
    冷开场里解说在喊、画面上一个字没有），紧接着放宽到全片：
    「**没有我们配音的地方，如果有关键解说也务必要有中英文字幕**」。
    当天量的：223 条片子里 319 段没配旁白、也没有原声字幕。

    判据：每一段**视频段**（不是静图）只要没配 `narration`，就要么有 `quote`、且每一条
    都是「原文＋中文」两行；要么在这一段写 `_quote_skip_why` 说清为什么不留——
    这几秒解说没开口、只有现场声、说的只是报比分。**「关键不关键」是判断题，
    机械挡不住**，所以闸只要求认领，不替人决定（和 `_no_quote_why` 同一个形状）。
    """
    slug = str(spec.get("slug") or "")
    if slug in (legacy_unvoiced_quote() if legacy is None else legacy):
        return None
    if narrated_audio_mode.enabled(spec):
        return None
    bad = []
    for i, seg in enumerate(spec.get("segments") or [], 1):
        if seg.get("image") or str(seg.get("narration") or "").strip():
            continue
        if str(seg.get("_quote_skip_why") or "").strip():
            continue
        where = "冷开场（第 1 段）" if i == 1 else f"第 {i} 段"
        q = seg.get("quote")
        items = [q] if isinstance(q, str) else list(q or [])
        if not items:
            bad.append(f"{where}没配旁白，也没有原声字幕")
            continue
        for it in items:
            text = it if isinstance(it, str) else str((it or {}).get("text") or "")
            if not _bilingual(text):
                bad.append(f"{where}的原声字幕不是中英双语：{text[:40]!r}")
                break
    if not bad:
        return None
    return ("没有我们配音的地方，解说要配中英双语字幕：\n  - " + "\n  - ".join(bad) + "\n"
            "把解说说的话写成这一段的 `quote`，每条「原文\n中文」两行、`at` 钉在开口那一秒"
            "（probe 的 captions.txt 有时间码）；这几秒解说没开口／只有现场声／只是报比分，"
            "在这一段写 `_quote_skip_why`。账号所有者 2026-09-26：「没有我们配音的地方，"
            "如果有关键解说也务必要有中英文字幕」。")


def _is_on_court_reel(spec: dict) -> bool:
    """「赛场之上」：认 `cover.eyebrow`，没有封面时退回 `_column`。"""
    eyebrow = (spec.get("cover") or {}).get("eyebrow")
    if eyebrow:
        return eyebrow == "赛场之上"
    return spec.get("_column") == "赛场之上"


def cold_open_problem(spec: dict, *, primary: str | None = None) -> str | None:
    """「赛场之上」第 1 段必须是**赢球之后**的冷开场。

    账号所有者 2026-08-05 定的开场顺序「画面爆点 → 落点 → 坐标」，
    2026-09-25 重申：「**之前要求过视频从赢球后的冷开场，以后要记住了，是全局的
    要求**」。那一轮量出来：244 条里 209 条做到了，而最近几天手写的 9 条
    （新加坡／成都／杭州）第 1 段直接上旁白、从坐标开讲——**原有的判据
    `test_冷开场不许随手取源片开头` 只查「已经是冷开场的，取没取源片开头」，
    第 1 段根本不是冷开场的它一条都不扫**，于是规矩只活在 promote 的自动链里。

    判据两条，都是机械的：

    1. 第 1 段**不配中文旁白**（英文原声 `quote` 可以有，那是氛围）；
    2. 第 1 段是**倒叙**：它在同一条源片里比正文某一段更晚——赢球那一刻在
       集锦末尾，从后面抽出来放到最前面，这就是冷开场的定义。集锦开头恰好是
       最后一球预告的例外，写 `_head_open_why` 认领（和老判据同一个口）。

    真没有赢球后画面的源片（整条只到某一分为止）在 spec 顶层写
    `_no_cold_open_why` 说清楚。结局要在正文里重新兑现，由
    `ending_payoff_problem` 接着管。
    """
    if not _is_on_court_reel(spec):
        return None
    slug = str(spec.get("slug") or "")
    if slug in LEGACY_NO_COLD_OPEN:
        return None
    if str(spec.get("_no_cold_open_why") or "").strip():
        return None
    raw = spec.get("segments") or []
    if not raw:
        return None
    first = raw[0]
    hint = ("第 1 段要换成赢球那一刻（赛点落地／握拳／网前握手）："
            "从源片后段抽出来放到最前面，不配旁白，只留现场声或英文原声＋中英字幕，"
            "写 `_ending_payoff_required`；原来的坐标句挪到第 2 段、先说一句落点。"
            "真没有赢球后画面的源片，在 spec 顶层写 `_no_cold_open_why`。")
    if first.get("image"):
        return "「赛场之上」第 1 段是静图，不是赢球后的冷开场。\n" + hint
    if str(first.get("narration") or "").strip() and not (narrated_audio_mode.enabled(spec) or reviewed_effects_mode.enabled(spec)):
        return ("「赛场之上」第 1 段配了中文旁白——那不是冷开场。"
                "账号所有者 2026-09-25：「视频从赢球后的冷开场……是全局的要求」。\n"
                + hint)
    if str(first.get("_head_open_why") or "").strip():
        return None
    if primary is None:
        declared = spec.get("sources")
        primary = (str(next(iter(declared)))
                   if isinstance(declared, dict) and declared else "")
    source = str(first.get("source", primary))
    try:
        first_start = float(first["start"])
    except (KeyError, TypeError, ValueError):
        return None                    # 字段形状由 parse_segments 报更准确的错
    for seg in raw[1:]:
        if seg.get("image") or str(seg.get("source", primary)) != source:
            continue
        try:
            if float(seg["start"]) + ENDING_PAYOFF_TOL < first_start:
                return None            # 倒叙成立：第 1 段取自正文之后
        except (KeyError, TypeError, ValueError):
            continue
    return (f"「赛场之上」第 1 段（源片 {first_start:.2f}s 起）不比正文任何一段晚，"
            "不是从赢球那一刻抽出来的冷开场。\n" + hint)

#: 装闸之前**已经发出去**的两条，按「已发的不重渲」豁免（消息收不回来）。
#:
#: ⚠️ **只许减不许加**，表自带自检（`test_证据卡不许压在字幕上`）：每个 slug
#: 必须**真的还在违规**——修好了就该从表里删掉，不然它会悄悄替新的违规兜底，
#: 那正是「写豁免去压噪音，把闸唯一想拦的那类一起关掉」的老路。
#:
#: ⚠️ 这两条本身就是这道闸的价值证明：#634 装闸那天扫 `specs/` 是**零命中**，
#: 三周后有两条——**它们发出去之前本来能被拦住**。
_EVIDENCE_CARD_LEGACY = frozenset({
    "osaka-four-slams-2026",   # 第 13 段 2481×3097
    "zheng-usopen-icons",      # 第 1 段 1080×1440
})


def evidence_card_overlaps_subtitle(spec: dict) -> str:
    """整屏证据段的卡片底边不许压到字幕上。返回一句话或空串。

    `cut_still_segment` 把卡**居中**铺进 1080×1440（最多占 94%×88%），而字幕是
    **上锚**在 `_REEL_MARGIN_V`。两个数各管各的，于是够高的卡会直接盖住字幕。

    ⚠️ **它是一整类，不是一次手滑**：卡一旦是被**高度**卡住的（细长的竖图），
    铺出来必然是 1267 高、顶边 86、底边 **1353**——而字幕在 1284。也就是说
    **任何竖图证据卡都会压字幕**，跟具体是哪张图无关。

    来路：`wawrinka-farewell-story` 第一版把那篇告别帖的整屏截图
    （1132×1788）当证据卡，渲出来「最后一句是——永远感激，永远纽约」这行字幕
    **正好压在时间戳行上**——旁白引的那句证据，被引它的那行字盖住了。
    四道本地闸一道都没响：`--dry-run` 只看 spec 的形状、`--check-narration`
    只量长度、预览工具**跳过整屏证据段**（它没有源片窗口）、`check_reel_landed`
    量的是画布和响度。**只有把成片拉回来抽帧才看得见。**

    出路是**把图裁矮**（顺带它会被放得更大、更读得清），不是挪字幕——
    `subtitle_top` 是整条片子的，为一屏改它会把其余二十七段的字幕一起抬走。

    装闸这天拿 `specs/` 扫过：11 张证据卡**零命中**，所以不需要豁免表。

    ⚠️ 2026-09-15 从 #634 移植过来的——那条 PR 基于历史重写之前的 main，
    **不能 merge**（合并会把整份旧历史重新挂回 main），所以只把这道闸重新落一次。
    #634 里别的东西没跟着来，各有各的理由：**配乐那半被账号所有者 2026-08-29
    的「第二种方案」推翻了**（现在是走平台曲库、不烧进片子，判据
    `test_背景音乐默认走平台曲库不烧进片子` 钉着）；快放那半放开的是一个
    它自己也没用上的能力。**只有这道闸拦的是几何上必然发生的一整类**。
    """
    if str(spec.get("slug") or "") in _EVIDENCE_CARD_LEGACY:
        return ""          # 已发的不重渲，见 `_EVIDENCE_CARD_LEGACY`
    margin = int(spec.get("subtitle_top", _REEL_MARGIN_V))
    for index, seg in enumerate(spec.get("segments") or (), 1):
        if not isinstance(seg, dict) or not seg.get("image"):
            continue
        # Full-canvas photos and composed pages reserve their own caption area.
        # parse_segments requires explicit safety evidence and canvas geometry;
        # plain evidence cards keep every text row above the subtitle anchor.
        if seg.get("image_kind") in ("photo", "canvas"):
            continue
        # Native generated cards have no filesystem path until materialization.
        # Their payload may exceed a filesystem component's length; do not stat
        # the JSON as a filename. Their own renderer owns title/label geometry.
        if (seg["image"] == STAT_CARD_PLACEHOLDER
                or str(seg["image"]).startswith(TITLE_CARD_PREFIX)):
            continue
        path = Path(str(seg["image"]))
        if not path.is_file():
            continue          # 图不在归 parse_segments 报，别在这儿抢
        try:
            from PIL import Image  # noqa: PLC0415
            width, height = Image.open(path).size
        except Exception:  # noqa: BLE001 — 读不出尺寸不该把 dry-run 带崩
            continue
        scale = min(VIDEO_W * 0.94 / width, VIDEO_H * 0.88 / height)
        fitted = int(height * scale)
        bottom = (VIDEO_H - fitted) // 2 + fitted
        if bottom <= margin:
            continue
        # 裁到多高才不压：底边 = (H-h)/2 + h ≤ margin → h ≤ 2*margin - H
        room = 2 * margin - VIDEO_H
        want = int(width * room / (VIDEO_W * 0.94))
        return (
            f"第 {index} 段那张证据卡 {width}×{height} 铺进画布之后底边落在 "
            f"{bottom}px，而字幕上锚在 {margin}px——**字幕会压在卡上**。\n"
            f"  卡是居中铺的、字幕是上锚的，两个数各管各的；竖图尤其躲不开"
            f"（被高度卡住时底边恒为 {(VIDEO_H - int(VIDEO_H * 0.88)) // 2 + int(VIDEO_H * 0.88)}px）。\n"
            f"  出路是**把图裁矮**：这个宽度下高度要 ≤ 约 {want}px"
            f"（裁矮之后它还会被放得更大、更读得清）。\n"
            f"  别去改 `subtitle_top` —— 那是整条片子的，为一屏改它会把其余"
            f"每一段的字幕一起抬走。")
    return ""


def music_problem(spec: dict, base: Path = Path(".")) -> str | None:
    """背景音乐这一路的形状闸——**只读 spec 和磁盘，不碰源片**，所以
    `--dry-run` 0.2 秒就能报，不用等到第 5 分钟的混音那一步才炸。

    `_license` 是**认领**，和 `mixed_fps` / `silent_source` / `_frame_why`
    一个形状：把「想清楚了这首曲子能用」和「顺手拖了个文件进来」分开。
    背景音乐是会被平台的音频指纹扫到的东西，而这个账号正在整改期——
    授权来路必须留在 spec 里，事后才查得到当时是按什么用的。

    ⚠️ **默认根本不该走到这儿**：账号所有者 2026-08-29 选的是「平台曲库」
    那条路——成片不带音乐，上传视频号／抖音之后在它们自己的曲库里加。
    所以缺 `_license` 的报错要**先把那条路说出来**，别只教人怎么补字段：
    十有八九补字段是错的答案，不加才是。
    """
    music = spec.get("music")
    if music is None:
        return None
    if not isinstance(music, dict):
        return "spec.music 要写成对象：{\"file\": …, \"_license\": …}。"
    path = str(music.get("file") or "").strip()
    if not path:
        return "spec.music 缺 `file`（音频文件路径，相对仓库根）。"
    if not (base / path).is_file():
        return (f"spec.music.file 指的文件不在：{path}\n"
                "音乐文件要进仓库（和封面图一样），否则渲染那台机器上没有。")
    if not str(music.get("_license") or "").strip():
        return ("spec.music 要写 `_license` 认领这首曲子的授权来路"
                "（哪儿来的、什么授权、能不能用在这个号上）。\n"
                "⚠️ 先想一下要不要走到这一步：这条线的默认是**成片不带音乐**，"
                "上传视频号／抖音之后在**平台自己的曲库**里加 BGM"
                "（账号所有者 2026-08-29 选的那条路——不用重渲、不用自己找授权）。\n"
                "真要烧进片子，背景音乐会被平台的音频指纹扫到，"
                "来路必须留在 spec 里。")
    pct = music.get("gain_pct", MUSIC_GAIN_PCT)
    if not isinstance(pct, (int, float)) or isinstance(pct, bool) or not 0 < pct <= 100:
        return "spec.music.gain_pct 要是 0~100 之间的数（相对现场声的百分比）。"
    return None


# 同一个栏目里不许发第二条讲同一场球的片子——豁免表只许减不许加。
# ⚠️ `anisimova-eala` / `eala-anisimova` 是 2026-08-18 改名/返工留下的一对，
# 两条都没开自动推送（本文件为它单独记过一节），不是先例。
_LEGACY_SAME_MATCH_TWICE = frozenset({
    "anisimova-eala",
    "eala-anisimova",
})


def duplicate_match_problem(
    spec: dict, root: Path | None = None, *,
    published_matches: dict[str, str] | None = None,
) -> str | None:
    """这一场球在同一个栏目里已经有一条正式 spec 了吗？

    ⚠️ **这道闸的实现 2026-09-01 就写好了，只是坐在 `promote_reel_draft`
    （自动链转正）那条路上，手写 spec 走的 `validate_spec` 一直没接上。**
    2026-09-03 就撞了一次：`faria-alcaraz-us-open-2026-r2` 做到第三趟 render
    才发现别的会话 04:51 已经把同一场（`CpKK9Ia4`、同一条源片）推送出去了。
    开工时查过、那次查是对的——**它是在这之后才落库的，纯并发**。

    ⚠️ **只扫「赛场之上」**，和 `promote_reel_draft._published_reel_matches`
    同一个口径。存量 199 条量过：同栏目共用源片 7 处，**其中 5 处是「网球有故事」
    同一个人的多条故事片共用素材**（`osaka-four-slams` / `osaka-walkout` /
    `osaka-grand-slam-outfits` / `osaka-iverson-tribute` 讲的是四件不同的事）
    ——那是这个栏目的正常形态，扫宽了会把它们整个误伤。
    """
    cover = spec.get("cover")
    if not isinstance(cover, dict) or cover.get("eyebrow") != "赛场之上":
        return None
    slug = str(spec.get("slug") or "").strip()
    if slug in _LEGACY_SAME_MATCH_TWICE:
        return None
    try:
        sys.path.insert(0, str(Path(__file__).resolve().parent))
        from promote_reel_draft import _compilation_only, _match_keys, _published_reel_matches
    except Exception:
        return None          # 拿不到就不判——闸缺席好过误报
    keys = _match_keys(spec)
    if not keys:
        return None
    # One read-only batch may reuse its explicitly supplied inventory. Rendering
    # and publication omit it and always reread disk to see concurrent work.
    published = _published_reel_matches(root) if published_matches is None else published_matches
    for key in sorted(keys):
        other = published.get(key)
        if other and _compilation_only(spec, key, other, root):
            continue             # 合集源片里的另一场球（场次 id 不同）——不是同一场
        if other and other != slug and other not in _LEGACY_SAME_MATCH_TWICE:
            # A requested replacement retains both versions for review. It is not
            # an unsolicited second story: require an explicit one-hop relationship,
            # its request provenance, and matching source/match identity on disk.
            formal = root or Path(__file__).resolve().parents[1] / "specs" / "reels"
            if Path(other).name == other:
                try:
                    prior = json.loads((formal / f"{other}.json").read_text(encoding="utf-8"))
                except (OSError, ValueError):
                    prior = {}
                linked = (
                    spec.get("revision_of") == other and bool(spec.get("_revision_request"))
                    or prior.get("revision_of") == slug and bool(prior.get("_revision_request"))
                )
                if linked and keys & _match_keys(prior):
                    continue
            return (
                f"这一场球「赛场之上」已经有一条了：`{other}`（对上的钥匙 `{key}`）。\n"
                "同一个栏目里发第二条讲同一场球，就是同一场球发第二条微信，"
                "而那条消息发出去收不回来。\n"
                "⚠️ 两个视角的 slug 常常正好是反的（`faria-alcaraz` vs "
                "`alcaraz-faria`），源片也有 `youtu.be/<id>` 和 `watch?v=<id>` "
                "两种写法——所以这道闸按 `_match.flashscore_id` ＋ 归一化后的源片比，"
                "不按 slug 比。\n"
                "真要做另一个视角，换个栏目（「同一件事，不同栏目各讲一次不算重复」）。"
            )
    return None


def _narration_craft(spec: dict) -> None:
    """⭐⭐ 文案手艺的三道闸：技战术、复读、句式模子。

    来路：账号所有者 2026-09-19 转达读者——「**文案不专业，剪辑也不专业，
    技战术也交代不清楚**」。三条判据和量出来的账都在 `reel_craft` 的模块
    docstring 里，这儿只管接线。

    | 谁写的 | 怎么办 |
    |---|---|
    | 手写的新 spec | **硬**——三条各有各的认领口 / 改法 |
    | 三张 `*_LEGACY` 里已发的老片子 | 放行（已发的不重渲） |
    | 自动产的 spec（`_production.status == ready_for_render`） | **只报**——那一头没有人写 `_tactics_why`，做成硬的会让自动链卡成「今天没有候选」（`mid_point_findings` 同样的理由） |

    ⚠️ 坐在 `validate_spec` 里而不是 `enforce_spec_wording`：这三条只读
    `segments[].narration`，`--dry-run` 0.2 秒就能报，不用等 render。
    """
    from reel_craft import (COMMENTATOR_SAID_LEGACY, ECHO_LEGACY,  # noqa: PLC0415
                            MOLD_LEGACY, SHOT_CRAFT_LEGACY,
                            commentator_said_problem, echo_narration_problem,
                            sentence_mold_problem, shot_craft_problem)

    auto = (spec.get("_production") or {}).get("status") == "ready_for_render"
    found = [
        shot_craft_problem(spec, legacy=SHOT_CRAFT_LEGACY),
        echo_narration_problem(spec, legacy=ECHO_LEGACY),
        sentence_mold_problem(spec, legacy=MOLD_LEGACY),
        commentator_said_problem(spec, legacy=COMMENTATOR_SAID_LEGACY),
    ]
    hits = [f for f in found if f]
    if not hits:
        return
    body = "\n".join(f"  - {f}" for f in hits)
    if auto:
        print(f"[craft] 自动 spec，只报不拦：\n{body}")
        return
    raise ReelError("旁白手艺不合格（读者 2026-09-19：文案不专业、技战术交代不清楚）：\n" + body)


def _owner_taste(spec: dict) -> None:
    """⭐⭐ 账号所有者的口味闸：钩子、文案一致、旁白走向、收尾、交手史信息条。

    账号所有者 2026-09-27：「**总结我的口味和品味这种个性化的要求，形成一个
    通用的规则在做视频前就拦掉，而不是说做了一半又返工**」。判据、来路和量出来
    的账都在 `tools/taste_gates.py` 的模块 docstring 里，这儿只管接线。

    | 谁写的 | 怎么办 |
    |---|---|
    | 手写的新 spec | **硬**——各有各的改法／认领口 |
    | `data/legacy_taste_gates.json` 里已发的（钩子冻原文） | 放行 |
    | 自动产的 spec（`_production.status == ready_for_render`） | **只报**——判据文本印进日志 |

    「只报」那几条（第一行比分没说是哪一盘、推送标题里的术语、某一盘旁白
    一句没提）对谁都只报——它们在已接受的存量上有误报，做硬会成一条常年红。

    日志行首 `[口味·<块>]` 只告诉人去哪一块改。⚠️ 不为任何模型的回喂挑行首写法
    （账号所有者 2026-09-27 定了闸不接外部模型，2026-10-12 已摘除）。
    """
    from taste_gates import is_auto, reel_taste_scoped  # noqa: PLC0415

    scoped = reel_taste_scoped(spec)
    for label, _hard, note in (x for x in scoped if not x[1]):
        print(f"[口味·{label}] 只报：{note}")
    hard = [(label, note) for label, is_hard, note in scoped if is_hard]
    if not hard:
        return
    if is_auto(spec):
        for label, note in hard:
            print(f"[口味·{label}] 自动 spec 只报不拦：{note}")
        return
    body = "\n".join(f"  - {note}" for _label, note in hard)
    raise ReelError("不合账号所有者的口味（2026-09-27：做视频前就拦掉，"
                    "而不是做了一半又返工）：\n" + body)


def scoreboard_profile(spec: dict, segments: list | None = None) -> str | None:
    """这条片子的比分板回贴走哪套逐帧判据；没开回贴返回 None。

    ⭐⭐ 账号所有者 2026-09-24：「消失后背景还在……像狗皮膏药」「右边突然多一块
    补丁」，追问「那问题彻底解决了么」「那去彻底解决啊」。

    两个毛病都出在老的 `resolve_board_insets`：它按「离球场色够远＋够暗」认板
    （夜场看台、花墙比真板还暗，整块被贴出去），一段只切一个矩形（板窄的那几帧
    多抠一截球场）。而在这之前，**没标定过的转播会静悄悄地走它**——两个毛病
    原样回来，渲染、质检一声不吭。

    所以全出血的片子现在**只认标定过的转播**（ATP / WTA / 比利·简·金杯 / 拉沃尔杯 / 美网带式），
    认不出就在 `--dry-run` 报错，而不是退回老路。老路只剩美网以外的带式版式
    （全库 0 条）。判据 `tests/test_scoreboard_profiles.py`。
    """
    segs = spec.get("segments") if segments is None else segments
    def _on(seg) -> bool:
        return bool(seg.get("score_inset") if isinstance(seg, dict)
                    else getattr(seg, "score_inset", None))
    inset_on = any(_on(seg) for seg in segs or [])
    declared = spec.get("scoreboard_profile")
    has_declared = "scoreboard_profile" in spec
    if not inset_on and not has_declared:
        return None
    from reel_facts import (
        SCOREBOARD_PROFILES,
        broadcast_profile,
        spec_tour,
        us_open_match_line,
    )
    line1 = str((spec.get("topbar") or {}).get("line1", ""))
    if spec.get("layout") == "band":
        profile = "us-open" if us_open_match_line(line1) else "band-legacy"
        event = str((spec.get("_production") or {}).get("event") or "")
        if broadcast_profile(line1, event, spec_tour(spec)) == "itf-davis-finals":
            # The established 1080×960 picture area keeps all four doubles
            # players visible. It still needs the native dynamic contour.
            profile = "itf-davis-finals"
    else:
        event = str((spec.get("_production") or {}).get("event") or "")
        profile = broadcast_profile(line1, event, spec_tour(spec))
    if has_declared:
        calibrated = {p for _, p in SCOREBOARD_PROFILES} | {"us-open", "band-legacy"}
        normalized = "wta" if declared == "wta_left" else declared
        if not isinstance(normalized, str) or normalized not in calibrated:
            raise ReelError(f"scoreboard_profile 未标定的声明：{declared!r}")
        if normalized != profile:
            raise ReelError(
                f"scoreboard_profile 声明 {declared!r} 与实际转播标定 {profile!r} 冲突")
    if not inset_on:
        return None
    if profile:
        return profile
    raise ReelError(
        f"全出血的片子开了 score_inset，可顶栏「{line1}」认不出是哪一家转播——"
        "比分板回贴只认标定过的转播（ATP / WTA / 比利·简·金杯 / 拉沃尔杯），"
        "**不再退回老的整段矩形回贴**（账号所有者 2026-09-24：「消失后背景还在……"
        "像狗皮膏药」「右边突然多一块补丁」）。\n"
        "新的一家转播：先用 frame-grab 抽几十帧量出它的板长什么样，照 "
        "tools/itf_scoreboard.py 补一套判据、加进 reel_facts.SCOREBOARD_PROFILES；"
        '真没有板的段写 "score_inset": false ＋ "_score_inset_why"。')


def validate_spec(
    spec: dict, *, allow_published_legacy: bool = False,
    published_matches: dict[str, str] | None = None,
) -> list[Segment]:
    """**只看 spec，不碰源片**——所以它能在开跑的第一秒跑完。

    这里拦下来的每一类错，原来都要先付一次 392 MB 的下载才报出来：
    `parse_segments` 排在第 1543 行，而下载在第 1516 行，可它只用 `sources`
    的**键**去校验段落引用（`{s.source} - set(sources)`），一个下载下来的
    文件都不碰。段落字段写错、`inset.corner` 写错、缺字段、贴图路径不存在
    ——四类错误就这么各自值一趟下载。

    今天 eala-fernandez 渲了 3 轮、wang-samsonova 2 轮；最近 30 趟 match-reel
    合计 211 分钟。**把「渲到一半才发现」变成「第 5 秒报错」是这条线上最便宜
    的一笔改动。**

    ⚠️ 只做**形状**校验，两类东西**故意不在这儿**：

    - **环境检查**（`_preflight_cutout` 查这台机器有没有 rembg）——那是「这台
      机器行不行」，不是「这份 spec 对不对」。混进来的话，本地想 dry-run 一下
      spec 就得先装 176 MB 的抠图模型。它留在 `render()` 里，照旧排在下载之前。
    - **要量源片才知道的**（裁切窗口越界、`frame_at` 超出片长）——这里做不了，
      别塞进来假装也提前了。

    `allow_published_legacy=True` 只给全仓离线盘点：放过已发存量的豁免，而且
    **不读发布账本**——「这一趟重渲之前回头查过没有」只有渲染入口问得出意义，
    全库扫描读账本会让推送落账那一下把 main 打红。生产调用一律用默认 false。
    """
    _validate_story_stat_card_declaration(spec)
    validate_preserved_source_audio(spec)
    # ⚠️ `spec_sources` 挪到最前面了：整改合同现在按**素材构成**判要不要填
    # （见 `_editorial_contract_required`），得先知道这条 spec 用了谁的画面。
    # 它只读 spec 的两个键、不碰任何文件，放最前面不花钱。
    urls = spec_sources(spec)
    if not urls:
        raise ReelError("spec 里一个源都没有")
    source_quality_exceptions(spec)
    narrated_audio_mode.validate_root_tracking(spec)
    # 顶栏是画布版式的一部分，先在 dry-run / check-narration 阶段校形状，
    # 不要等到六分钟渲染完才发现两行文字没读到。
    topbar = _topbar_lines(spec)
    _source_topbar_lines(spec)  # optional multi-match map; fail before source fetch
    _validate_editorial_contract(
        spec, required=_editorial_contract_required(spec, urls, topbar))
    _absolute_claims_need_a_source(spec)
    # 写了「正式名单要等抽签日」就要回头查（davis-china 895dad7b），常青栏目不钉「今天」
    # （qualifier-ceiling 2756cec3）。判据和量法在 `reel_facts.time_sensitive_problems`。
    # ⚠️ 生产调用（渲染入口、--dry-run）是**渲染入口**的口径：外加「回头查的时刻要晚于
    # 上一次推送」那一半（读 data/reel_publish_ledger）。`allow_published_legacy=True`
    # 是全仓离线盘点（`test_每条spec的旁白都还估得下` 拿它扫全部 specs/reels）——那一半
    # 放进全库，一条做对了的片子（渲前回头查、渲后推送）推送一落账就把 main 打红：
    # auto-push 的账本提交在 main 上跑 CI（2026-09-27 对抗 review 拿 cobolli-tien 复现）。
    from reel_facts import time_sensitive_gate  # noqa: PLC0415
    blocking, report_only = time_sensitive_gate(
        spec, at_render=not allow_published_legacy)
    for problem in report_only:
        print(f"[时效] 自动 spec，只报不拦：{problem}")
    if blocking:
        raise ReelError(blocking[0])
    _players_are_worth_a_reel(spec)
    _hook_lines_fit_the_title(spec)
    voice = cover_voice_matches_hook_problem(spec)
    if voice:
        raise ReelError(voice)
    _quote_lines_fit_the_frame(spec)
    _solo_scoreboard_shape(spec)
    ending = ending_payoff_problem(
        spec, primary=next(iter(urls)),
        allow_published_legacy=allow_published_legacy)
    if ending:
        raise ReelError(ending)
    cold = cold_open_problem(spec, primary=next(iter(urls)))
    if cold:
        raise ReelError(cold)
    unvoiced = unvoiced_quote_problem(spec)
    if unvoiced:
        if (spec.get("_production") or {}).get("status") == "ready_for_render":
            print(f"[原声字幕] 自动 spec，只报不拦：{unvoiced}")
        else:
            raise ReelError(unvoiced)
    photo = cover_photo_problem(spec)
    if photo:
        raise ReelError(photo)
    # 当事人声明类「网球有故事」：X / Instagram 查过没有（sinner 97ebe27a）。
    from reel_facts import social_search_problem  # noqa: PLC0415
    social = social_search_problem(spec)
    if social:
        if (spec.get("_production") or {}).get("status") == "ready_for_render":
            print(f"[当事人声明] 自动 spec，只报不拦：{social.splitlines()[0]}")
        else:
            raise ReelError(social)
    # 源片主地址写成 X 的 CDN 直链：会失效（jl-lc-eurosport / jl-tabilo-bag 403）
    spec_source_fallbacks(spec)          # 备用地址的形状错、签名源，0.2 秒就报
    x_cdn = x_cdn_source_problem(spec)
    if x_cdn:
        if (spec.get("_production") or {}).get("status") == "ready_for_render":
            print(f"[X 直链] 自动 spec，只报不拦：{x_cdn.splitlines()[0]}")
        else:
            raise ReelError(x_cdn)
    duplicate = duplicate_match_problem(spec, published_matches=published_matches)
    if duplicate:
        raise ReelError(duplicate)
    music = music_problem(spec)
    if music:
        raise ReelError(music)
    _narration_craft(spec)
    _owner_taste(spec)
    # ⚠️ 排在 `parse_segments` **之前**：0.2 秒就报，别等渲完拉回成片抽帧才看见。
    # 这道闸拦的是几何上必然发生的一整类（居中铺的卡 vs 上锚的字幕），
    # 而四道本地闸一道都拦不住它——详见 `evidence_card_overlaps_subtitle`。
    card = evidence_card_overlaps_subtitle(spec)
    if card:
        raise ReelError(card)
    # 人物类「网球有故事」副标题「名字：内容」（账号所有者 2026-10-18，全局强制）。
    # 定规矩之前的挂在 data/legacy_story_topic_name.json 的 reels，只许减不许加。
    from reel_facts import legacy_story_topic_name, story_topic_name_problem  # noqa: PLC0415
    _cover = spec.get("cover") if isinstance(spec.get("cover"), dict) else {}
    if (str(_cover.get("eyebrow", "")).strip() == "网球有故事"
            and str(spec.get("slug", "")).strip() not in legacy_story_topic_name("reels")):
        _problem = story_topic_name_problem(
            _cover.get("topic"), _cover.get("story_kind"), _cover.get("subject"))
        if _problem:
            if (spec.get("_production") or {}).get("status") == "ready_for_render":
                print(f"[人物片副标题] 自动 spec，只报不拦：{_problem}")
            else:
                raise ReelError(_problem)
    # 采访／发言段按人物中心裁（账号所有者 2026-10-18）：新片必须声明 frame，
    # person 段的 cx 必须由 cx_face 证据算出来。已发的挂 data/legacy_person_frame.json。
    from tennislive.video.crop_policy import person_frame_problems  # noqa: PLC0415
    _legacy_frame = json.loads((Path(__file__).resolve().parents[1] / "data" / "legacy_person_frame.json").read_text(encoding="utf-8"))["reels"]
    if str(spec.get("slug", "")).strip() not in _legacy_frame and (_problems := person_frame_problems(spec)):
        if (spec.get("_production") or {}).get("status") == "ready_for_render":
            print("[人物中心裁切] 自动 spec，只报不拦：" + "；".join(_problems))
        else:
            raise ReelError("人物中心裁切：\n" + "\n".join(_problems))
    segments = parse_segments(spec, urls, next(iter(urls)))
    # quote 的 `at` 落在段外：`explicit_quote_cues` 原来要等十几段全编完、拼接
    # 之后写字幕时才报——zverev-deminaur-laver-cup-2026 第二趟 render 就这么白跑了
    # 两分钟（`at` 8.98 而段长 8.90）。段长只看 spec，dry-run 就能算。
    for index, seg in enumerate(segments, 1):
        ats = [float(q["at"]) for q in seg.quote_cues if isinstance(q, dict)]
        bad = [a for a in ats if not 0 <= a < seg.length]
        if bad:
            raise ReelError(
                f"第 {index} 段 quote 的 `at` 超出这一段（0–{seg.length:.2f}s）：{bad}\n"
                "把段尾往后挪到那句话开口之后，或者删掉这一条。")
    scoreboard_profile(spec)      # 没标定过的转播在 0.2 秒的 dry-run 就红
    raw_percent = [
        (index, seg.narration)
        for index, seg in enumerate(segments, 1)
        if re.search(r"[%％]", seg.narration)
    ]
    if raw_percent:
        detail = "\n".join(
            f"- 第 {index} 段：{text}" for index, text in raw_percent
        )
        raise ReelError(
            "旁白里不能直接写 `%` / `％`：中文配音会把符号读坏。"
            "请写成「百分之四十九」；字幕渲染仍会显示成 `49%`。\n"
            f"{detail}"
        )
    check_archival_fit(spec, segments)
    # 素材与格式那几道（封面用时、数据统计图、图片解码、封面复用、字幕数字），
    # 原来要等 render 甚至合并之后才红——逻辑和来路在 tools/reel_asset_gates.py，
    # 这儿只接一刀。排在最后：别的闸先报，已有的判据报错顺序不变。
    # ⚠️ 全仓盘点口径不问「发没发过」（封面复用读发布账本，同上面时效那一刀的理由）。
    from reel_asset_gates import spec_asset_problems  # noqa: PLC0415
    hard, soft = spec_asset_problems(spec, at_render=not allow_published_legacy)
    for note in soft:
        print(f"[素材] 自动 spec，只报不拦：{note}")
    if hard:
        raise ReelError("\n\n".join(hard))
    # 账号所有者口味规则里量过全库、留下来的那几道（总分差、赛点同义反复、信箱式
    # 封面、VS 封面、收尾一问……；转述来的规则只报，永不做成闸）。判据、存量表和
    # 误伤/真阳的账都在 tools/taste_gates_extra.py；自动 spec 只报不拦。前瞻事实回头查
    # 不在那儿——上面 `time_sensitive_gate` 那一刀管（`_rechecked_at`），别再写第二份。
    from taste_gates_extra import spec_taste_extra  # noqa: PLC0415
    taste_hard, taste_soft = spec_taste_extra(spec)
    for note in taste_soft:
        print(f"[口味] 只报：{note}")
    if taste_hard:
        raise ReelError("\n\n".join(taste_hard))
    return segments


#: 「排名够高」这一档的线。**它不是从名次分布里找出来的缝**——真实分布
#: （已发片子里两人中的最高名次）是 3 5 7 8 10 19 20 22 23 28 30 35 36 39 42
#: 53 54 66 92 95 96，一路连着，没有任何一道干净的台阶。拿它去找缝就是
#: CLAUDE.md「一条漂出来的分布不会自带分界线」说的那件事。
#:
#: **真正的判据是「刷到的人认不认得这个名字」，那不在名次里。** 20 是一个
#: 说得出口的代理：它把已发片子里靠名次立住的那几条（佩古拉 3、德约 5、
#: 德米纳尔 7、诺斯科娃 8、阿尼西莫娃 10、科斯蒂亚 19、伊埃拉 20）留在里面，
#: 而把账号所有者点名的那一档（陶森 42／斯特恩斯 53）挡在外面。
#: **认不认得的那一半，靠下面第 ③ 条显式认领，不靠这个数。**
HEAT_TOP_RANK = 20

#: 已经做过的，**只许减不许加**。自检在
#: `test_热度豁免表只许减不许加`：表里每个 slug 必须真的存在、而且真的还
#: 过不了这道闸——写错一个名字，豁免就成了一盏恒真的绿灯。
#:
#: ⚠️ **这张表里有两种东西，别混着读**：
#:
#: 一种是**本来就够热、只是那时候还没有 `_heat_why` 这个字段可写**——大威、
#: 孟菲尔斯、迪米特洛夫、德雷珀、西西帕斯、奥斯塔彭科、伊埃拉、卡萨金娜、
#: 普利斯科娃、哈恰诺夫、莱巴金娜、斯维托丽娜这些，今天补一句认领就能过闸。
#: 另一种才是账号所有者 2026-08-16 说的**「热度太低」**：陶森／斯特恩斯、
#: 纳瓦罗／卡利尼娜、博尔特／沃利内茨、肯宁／利斯那一档。
#:
#: 没有把第一种就地补认领，是因为**认领要写清楚「为什么刷到的人认得他」，
#: 那是二十几次判断**；写进来的都是我这一轮真的想清楚的，剩下的留在表里，
#: 哪条要重渲就哪条补。
_LEGACY_LOW_HEAT = frozenset({
    # ——— 本来够热，只是没地方认领 ———
    "arango-venus", "hijikata-monfils", "baez-dimitrov", "landaluce-draper",
    "tsitsipas-royer", "ostapenko-frech", "eala-parks", "eala-mcnally",
    "sonmez-kasatkina", "bejlek-pliskova", "kovacevic-khachanov",
    "rybakina-samsonova", "svitolina-anisimova",
    "nakashima-jodar-montreal-sf",
    # ——— 这一档正是「热度太低」说的那种 ———
    "stearns-tauson", "navarro-kalinina", "boulter-volynets", "kenin-lys",
    "maria-yastremska", "parry-mertens", "bartunkova-charaeva",
    "townsend-osorio",
    "boisson-krueger",
})


def _players_are_worth_a_reel(spec: dict) -> None:
    """账号所有者 2026-08-16：「**球员热度太低的就不要做了**」。

    CLAUDE.md 原来那道闸写的是「有话题 **或** 排名够高（顶级球员／种子）」，
    而 **WTA1000 有 32 个种子**——「是种子」几乎筛不掉任何人。陶森（世界第 42、
    27 号种子）对斯特恩斯（第 53）就是这么过闸的。

    现在三条占一条：

    ① **中国球员**（`country == "CHN"`）——不看名次。中国观众本来就是冲这个
       来的，CLAUDE.md ①档说的就是「不用等一个额外的理由」。
    ② **世界前 20**（`HEAT_TOP_RANK`）——注意是**名次**不是种子号。
    ③ **显式认领 `cover._heat_why`**——写清楚「刷到的人凭什么认得这个人」。

    ⚠️ **③ 才是这条闸真正的出口，不是漏洞。** 大威廉姆斯世界第 615、孟菲尔斯
    第 305、迪米特洛夫第 138——这三条是这条线上最该做的片子，而它们一条都过不了
    名次那一关。**热度不在名次里**，所以必须留一个写字的地方；代价是那句话要
    自己站得住。

    ⚠️ **不许拿这几样当 `_heat_why`**（CLAUDE.md 已经点过名）：
    「他是种子」（32 个种子不叫热度）、「数据反常」（`boulter-volynets` 那条
    趣闻正是被点名否掉的）、「这场球很精彩」（那是比赛的形状，不是人的热度）。

    ⚠️ 闸装在**形状**这一层，`--dry-run` 0.2 秒就报——选题不够格是**开工之前**
    该知道的事，不是渲完四分钟才发现。
    """
    if str(spec.get("slug", "")) in _LEGACY_LOW_HEAT:
        return
    cover = spec.get("cover") or {}
    matchup = cover.get("matchup") or []
    if not matchup:
        return                      # 没有名条的老版式，交给别的闸
    if str(cover.get("_heat_why", "")).strip():
        return
    if any(str(m.get("country", "")).upper() == "CHN" for m in matchup):
        return
    ranks = [m.get("rank") for m in matchup if isinstance(m.get("rank"), int)]
    if any(r <= HEAT_TOP_RANK for r in ranks):
        return
    who = "、".join(
        f"{m.get('name', '?')}（{m.get('rank') if m.get('rank') is not None else '排名未填'}）"
        for m in matchup)
    raise ReelError(
        f"**热度不够，这条别做。** 场上是 {who}——没有中国球员，"
        f"也没有人排进世界前 {HEAT_TOP_RANK}。\n"
        "账号所有者 2026-08-16：「球员热度太低的就不要做了」。\n\n"
        "真觉得够热，就在 `cover._heat_why` 里写清楚**刷到的人凭什么认得他**"
        "（大满贯冠军、奥运冠军、复出、最后一个赛季、正在发酵的破圈故事…），"
        "写了就放行。\n"
        "⚠️ 但这几样不算：「他是种子」——WTA1000 有 32 个种子；"
        "「这场数据很反常」——`boulter-volynets` 那条趣闻正是被点名否掉的；"
        "「这场球很精彩」——那是比赛的形状，不是人的热度。")


#: 「写过源片末尾」这句话的开头，`--dry-run` 和 render 那道闸共用一份。
OVER_SOURCE_END_HEAD = (
    "有段写过了源片的末尾。**ffmpeg 越界不报错，只会悄悄出一段短的**，"
    "于是它后面每一句旁白和字幕都会整体错位：\n")


def segments_over_source_end(segments: list[Segment],
                             durations: dict[str, float | None]) -> list[str]:
    """哪几段写过了源片末尾——**`--dry-run` 和 render 那道闸共用这一个函数**。

    ⚠️ **它存在的理由是一次白跑的 render（run 680，2026-08-15）。** 在那之前
    这条规矩写在两处：`--dry-run` 判的是 `seg.end > dur`，render 里的
    `_check_segments_fit` 判的是 `seg.end + SEG_FADE > dur`。两处差着那 0.18 秒的
    溶解底料，于是 `bejlek-pliskova` 的末段（171.6–176.0s，源片 176.08s）
    **dry-run 报「选段这一层没有硬伤（片长）」，render 到了 runner 上才红**。

    dry-run 存在的全部意义就是「0.2 秒、在本地、把形状错拦下来」；一条它拦不住
    而 render 拦得住的规矩，等于把这个承诺打了个洞——而洞的样子是「本地全绿，
    远端红」，跟这个仓库里「一个数写两处必分叉」记过的那几次一模一样。
    同一份判据只许有一个出处，判据在 `test_写过源片末尾这条规矩只有一处实现`。

    `durations` 的值可以是 None（那条源片没探过）——**探不到就不判**，
    宁可漏报也别拿一个不存在的时长去拦。

    **容差是 0，不是「加 0.05s」**（2026-09-28 返工审计）：hu-kopriva-chengdu-2026-r1
    末段 143.4 ＋ 0.18 底料 ＝ 143.58，probe 报源片 143.56——**超出 0.02s**，老容差 +0.05
    放行，render 在 runner 上报「有分段比要求的短」（run 35949569743，白烧 4.1 分钟）。
    ⚠️ 第一版改成了「减一帧」，比证据要的严：已推送的 4 条 5 段 `end＋SEG_FADE` 落在
    源片最后一帧里（离容器时长 0.014~0.038s），照样渲得出来——chengdu-ng-kouame
    （cf73af107）、eala-ruse（5f589d63f）的 spec 和 render.json 是同一个提交落的。
    所以判据就是 `need ≤ 源片时长`，不需要帧率、也不需要豁免表；它对谁写的 spec 都硬
    （超了 render 必红）。判据 `tests/test_small_gates.py`。

    ⭐ 2026-10-27 溶解从 0.18 秒拉长到 0.5 秒之后，**这道闸只管段体**：段尾之后那截
    溶解底料不够时不再红，由 `tail_hold_seconds` 定格最后一帧补足（它在溶解里是
    正在淡出的那一路，定格看不出来）。不改的话，全库 30 条已发的 spec 末段贴着源片
    末尾，重渲一律红。段体本身写过源片末尾照旧硬红、容差 0。
    """
    over: list[str] = []
    for index, seg in enumerate(segments):
        if seg.image:
            continue                      # 整屏证据段不消耗源片
        limit = durations.get(seg.source)
        if limit is None or seg.end <= limit + 1e-6:   # 浮点：正好贴住末尾算放行
            continue
        over.append(f"  第 {index + 1} 段：{seg.start:.1f}–{seg.end:.1f}s"
                    f"，而源片{('（' + seg.source + '）') if seg.source else ''}"
                    f"只有 {limit:.2f}s，超出 {seg.end - limit:.2f}s")
    return over


def tail_hold_seconds(seg: Segment, limit: float | None) -> float:
    """段尾之后源片不够 `SEG_FADE` 秒溶解底料时，要定格补多少秒（成片侧，0 = 够）。

    底料是这一段之后的自然延续，按源片秒消耗 `SEG_FADE`（和 `segments_over_source_end`
    原来的口径一样，不按慢放折算——慢放段按源片秒算偏保守）。不够的部分在
    `cut_segment` 里用 `tpad=stop_mode=clone` 定格、音轨 `apad` 补静音；`-t` 照旧
    按 `seg.length + tail` 截，所以底料够的段一个字节都不变。
    """
    if seg.image or limit is None:
        return 0.0
    short = seg.end + SEG_FADE - limit
    return round(short / seg.speed, 3) if short > 1e-6 else 0.0


def stat_card_in_film(spec: dict) -> bool:
    """有没有哪一段把数据图剪进了片子（`"stat_card": true`）。"""
    return any(isinstance(s, dict) and s.get("stat_card")
               for s in (spec.get("segments") or []))


def _materialize_stat_card(spec: dict, segments: list[Segment], outdir: Path,
                           *, renderer=None) -> list[Segment]:
    """把 `stat_card` 段的占位符换成真渲出来的 `stat_card.jpg`。

    排在切段之前、`_check_segments_fit` 之前：图不存在的话 `cut_still_segment`
    会死在 PIL 打不开文件上，而那时已经付了下源片和封面的钱。渲不出来就让
    整趟红——写了 stat_card 就是在说「这条片子要这一屏」。
    """
    from dataclasses import replace  # noqa: PLC0415

    if not any(s.image == STAT_CARD_PLACEHOLDER for s in segments):
        return segments
    sys.path.insert(0, str(Path(__file__).resolve().parent))
    import stat_card_omission_gate  # noqa: PLC0415

    if stat_card_omission_gate.omitted(spec):
        # 已登记整卡省略的片子又在段落里声明要把统计卡剪进片子，是 spec
        # 自相矛盾：省略的含义是「这张图不存在」，没有图可剪。当场红，
        # 别渲到一半才死在字段缺失上。
        raise ReelError("本片已登记整张统计卡省略（见 "
                        "tools/stat_card_omission_gate.py），段落里不能再声明 "
                        "stat_card 段——省略与剪入二选一，先改 spec")
    full_canvas = bool(spec.get("stat_card_full_canvas"))
    variant = "film_band" if LAYOUT == "band" and not full_canvas else "film"
    # 默认（出片）走动态版：账号所有者 2026-10-27「好的接全局」，和章节卡
    # `_materialize_title_cards` 同一个形状——不传 renderer 就是动画。
    # 整画布版（`stat_card_full_canvas`）靠 `full_canvas_filtergraph` 盖住叠层，
    # 那条路只吃静态图，照旧走静态。
    animated = renderer is None and not full_canvas
    with stage("数据统计对照图（剪进片子）"):
        if renderer is None:
            sys.path.insert(0, str(Path(__file__).resolve().parent))
            import render_stat_card  # noqa: PLC0415
            renderer = render_stat_card.render
        out = outdir / STAT_CARD_NAME
        # 片里那一版是 1080×1440（render_stat_card.VARIANTS["film"]）——就是成片的
        # 画幅，缩进去铺满宽度；推送页那张仍是 1080×1920，两张各渲各的。
        # 动态版也照样先渲这张静态图：推送页拿它当数据图。
        renderer(spec, out, variant=variant)
        if not out.is_file():
            raise ReelError(f"数据统计图没渲出来：{out}")
        clips: dict[int, Path] = {}
        if animated:
            for i, s in enumerate(segments):
                if s.image != STAT_CARD_PLACEHOLDER:
                    continue
                clip = outdir / f"stat_card_{i + 1:02d}.mp4"
                render_stat_card.render_clip(spec, clip, variant=variant,
                                             seconds=s.length, fps=FPS_EXPR)
                if not clip.is_file():
                    raise ReelError(f"第 {i + 1} 段的数据卡动画没渲出来：{clip}")
                print(f"[数据统计图] 第 {i + 1} 段 → {clip.name}（入场动画，{s.length:.1f}s）")
                clips[i] = clip
    return [replace(s, image=str(clips.get(i, outdir / STAT_CARD_NAME)),
                    full_bleed=LAYOUT == "band", full_canvas=full_canvas)
            if s.image == STAT_CARD_PLACEHOLDER else s for i, s in enumerate(segments)]


def _materialize_title_cards(spec: dict, segments: list[Segment], outdir: Path,
                             *, renderer=None) -> list[Segment]:
    """把 `title_card` 段的占位符换成真渲出来的 `title_card_NN.jpg`。

    和 `_materialize_stat_card` 同一个位置（切段之前）、同一个理由。带式版式
    按画面带的尺寸渲（1080×960），全出血按成片画幅——`still_canvas_for_layout`
    缩进去时才铺得满，不然一张 3:4 的卡缩进 9:8 的带里两边留出大片底色。
    """
    from dataclasses import replace  # noqa: PLC0415

    if not any(s.image.startswith(TITLE_CARD_PREFIX) for s in segments if s.image):
        return segments
    with stage("章节卡（剪进片子）"):
        animated = renderer is None
        if animated:
            from tennislive.video.transition_cards import render_clip
            renderer = render_clip
        size = (VIDEO_W, BAND_PIC_H) if LAYOUT == "band" else (VIDEO_W, VIDEO_H)
        # 品牌默认距底 HANDLE_BOTTOM_PX（28）。字幕保留自己的锚，不拿默认
        # 上锚把品牌抬到标题中间。spec 写了 `title_card_handle_bottom` 时沿用
        # 那个底边，并把字卡字幕改成下锚：上锚两行中文仍会盖住已经下移的品牌。
        handle_bottom = spec.get("title_card_handle_bottom")
        if handle_bottom is not None and (
                type(handle_bottom) is not int
                or not 20 <= handle_bottom <= 48):
            raise ReelError(
                "title_card_handle_bottom 必须是 20~48 的整数像素"
                f"（品牌下移到字幕区下方），拿到的是 {handle_bottom!r}")
        out_segments = []
        for i, s in enumerate(segments):
            if not (s.image and s.image.startswith(TITLE_CARD_PREFIX)):
                out_segments.append(s)
                continue
            card = json.loads(s.image[len(TITLE_CARD_PREFIX):])
            out = outdir / f"title_card_{i + 1:02d}{'.mp4' if animated else '.jpg'}"
            render_kwargs = {}
            if animated:
                render_kwargs.update(seconds=s.length, fps=FPS_EXPR, content=card.get("content"))
            if "story_label" in card:
                from render_title_card import story_label_problem  # noqa: PLC0415
                if problem := story_label_problem(card["story_label"], text=card["text"], size=size):
                    raise ReelError(f"第 {i + 1} 段 title_card_story_label：{problem}")
                if not 0 < s.length <= STORY_LABEL_LEGACY_MAX_SECONDS:
                    raise ReelError(f"第 {i + 1} 段 title_card_story_label 只能停留 >0 且 ≤15 秒")
                render_kwargs["story_label"] = card["story_label"]
            if handle_bottom is not None:
                render_kwargs["handle_bottom"] = handle_bottom
            renderer(card["text"], out, kicker=card.get("kicker", ""), size=size,
                     **render_kwargs)
            if not out.is_file():
                raise ReelError(f"第 {i + 1} 段的章节卡没渲出来：{out}")
            print(f"[章节卡] 第 {i + 1} 段「{card['text']}」→ {out.name}（{size[0]}×{size[1]}）")
            # full_bleed：这张是按画面区设计的整幅页，`still_canvas_for_layout`
            # 铺满不缩（渲出来是 2×，按尺寸认不出来，所以在这儿认领）
            landed = replace(s, image=str(out), full_bleed=True)
            if handle_bottom is not None and (
                    str(s.narration or "").strip() or s.quote) and s.subtitle_bottom is None:
                landed = replace(landed, subtitle_bottom=TITLE_CARD_SUBTITLE_BOTTOM)
            out_segments.append(landed)
    return out_segments


def _check_segments_fit(segments: list[Segment], sources: dict[str, Path]) -> dict:
    """段落不许写过源片的末尾。

    **ffmpeg 越界时退出码是 0。** `-ss`/`-t` 指到片尾之后，它安安静静出一个
    比要求短的片段——没有报错、没有警告。而每段旁白是按 `seg.length`（spec 里
    写的长度）算偏移的，所以一旦某段被悄悄截短，**它后面每一句解说和字幕都
    整体错位**，症状是「后半段配音对不上」，人还未必定位得到是哪一段。

    源片时长 `probe_duration` 本来就在 render 里算了五次，却从来没跟段落比过。
    比一次是毫秒级的事，而漏掉一次就是一整轮六分钟的重渲加上人反复回看。

    容差是 **0**（2026-09-28，原来是 +0.05s，理由见 `segments_over_source_end`）。

    ⚠️ **每一段都要多留 `SEG_FADE` 秒**：溶解的底料是这一段之后的自然延续
    （见 `dissolve_filtergraph`）。取不到那几秒时 ffmpeg 照样退出码 0，
    只是给一段短的，然后 `xfade` 的 offset 落到流的末尾之外——**画面在这个
    接缝上会停住**，而这一整族毛病的共同点就是不吭声。

    ⚠️ **这里原来写着「末段不留尾巴，所以它可以贴着源片末尾结束」，
    2026-08-05 片尾页接上之后那句话就不成立了**——末段是片尾页，最后一个
    *分段* 后面跟着的是它，同样要溶解，同样要底料。少算这 0.18 秒的后果不是
    报错，是最后一个接缝上画面停住。**同一个假设写在两处（这道闸和切分段的
    循环），改一处就会分叉**，判据钉在
    `test_片尾接上之后每个分段都要留溶解底料`。
    """
    durations = {key: probe_duration(path) for key, path in sources.items()}
    over = segments_over_source_end(segments, durations)
    if over:
        raise ReelError(OVER_SOURCE_END_HEAD + "\n".join(over)
                        + "\n\n把 `end` 收回片长以内，或者换一条更长的源片。")
    return durations


# `same_line_as_printed`（封面念的那句和海报上印的钩子是不是同一句）2026-09-27 搬进
# 两条线共用的 `video/subtitle_text.py`：网球有故事字卡的封面同样要判这一件事
# （UI/VI 评审量到 52 条字卡封面 41 条把大问题印了两遍）。一份判据写两处必分叉，
# 所以这儿只留 import（见文件头），函数本体和来路都在那边的 docstring 里。


def render(spec: dict, outdir: Path, *, voice: str, rate: str,
           pitch: str = "+0Hz",
           source_override: Path | None = None,
           cover_only: bool = False, preview_callback=None,
           tts_bundle_in: Path | None = None, tts_bundle_out: Path | None = None,
           _tts_bundle_session=None) -> Path:
    if (tts_bundle_in is not None or tts_bundle_out is not None) and _tts_bundle_session is None:
        if cover_only:
            raise ReelError("配音快照仅用于完整渲染，不能与封面预览组合")
        # Validate every byte and every voice request before source downloads,
        # TTS or video encodes. A changed backend/voice/text never synthesizes.
        try:
            with _tts.tts_bundle_session(
                    input_path=tts_bundle_in,
                    output_path=tts_bundle_out,
                    expected_requests=reel_tts_requests(spec, voice, rate, pitch),
                    metadata={"slug": spec.get("slug"), "kind": "reel_native_tts"}) as bundle:
                return render(spec, outdir, voice=voice, rate=rate, pitch=pitch,
                              source_override=source_override, cover_only=cover_only,
                              preview_callback=preview_callback, tts_bundle_out=tts_bundle_out,
                              _tts_bundle_session=bundle)
        except _tts.TTSBundleError as exc:
            raise ReelError(f"配音快照导入失败：{exc}") from exc
    if cover_only and preview_callback is not None:
        raise ReelError("Caption preview and cover-only render are separate modes")
    # Actual new video renders enforce the current owner policy. Historical
    # read-only schema validation and cover-photo framing remain unchanged.
    from tennislive.video.crop_policy import require_reel_center
    if not cover_only:
        from winners_ue_gate import require as require_winners_ue  # noqa: PLC0415
        require_winners_ue(spec)
        from production_style import match_footage_problem  # noqa: PLC0415
        from foreground_audio_gate import require as require_audio_review  # noqa: PLC0415
        if issue := match_footage_problem(spec):
            raise ReelError(issue)
        require_audio_review(spec)
        require_reel_center(spec)
    outdir.mkdir(parents=True, exist_ok=True)
    _FACE_REPORT.clear()          # 这一趟的认人结果只许是这一趟的
    # **先只看 spec，再看这台机器。** 两样都在下载之前，形状错和缺依赖都
    # 死在第 5 秒，不用等 392 MB 下完。
    validate_spec(spec)
    if not cover_only:
        try:
            reel_source_audio_policy.validate(spec)
        except ValueError as exc:
            raise ReelError(str(exc)) from exc
    _preflight_cutout(spec)
    urls = spec_sources(spec)
    # 认领过 `archival` 的源，下载那层要知道：缓存复查按 400 的地板、
    # 低清兜底那份才许进缓存。别在 download 里重读 spec——它没有 spec。
    claimed_archival = archival_claims(spec)
    fallbacks = spec_source_fallbacks(spec)
    sources: dict[str, Path] = {}
    for key, url in urls.items():
        path = outdir / (f"source_{key}.mp4" if key else "source.mp4")
        if key == "" and source_override:
            path = source_override
        if not path.is_file():
            with stage(f"下载源片 {key or '(主源)'}"):
                path = download(url, path, archival=key in claimed_archival,
                                fallback=fallbacks.get(key))
        sources[key] = path
    if not cover_only:
        from foreground_audio_gate import bind_sources  # noqa: PLC0415
        bind_sources(spec, sources, outdir)
    check_native_quality_exceptions(spec, sources)
    conform_sources(sources, spec)
    check_sources_match(sources, spec)
    primary = next(iter(sources))
    source = sources[primary]
    # **抽帧封面的认人＋睁眼，源片一到手就查**（硬闸）——排在 TTS、板蒙版、跟踪、
    # 分段编码之前，也排在只出封面那条路之前：抽错人／闭眼的帧死在这一秒，
    # 不用等一两分钟的准备活干完（评审 2026-09-27 nit 3）。
    precheck_cover_face(spec, sources, primary, outdir)
    # 新渲染的 source_audio 已由原声审听闸拒绝：须先合成确定的源文件并重审。
    # 封面预览不读音轨，也不应为历史 spec 合音或复用无身份绑定的 source_av.mp4。

    # 多源：几何必须一致，否则一套裁切窗口套在两种画幅上，剪出来一段满一段不满。
    # 这里**宁可报错也不自动缩放**——自动缩放会把「素材选错了」变成一个看不见的
    # 画质问题，而报错能让人当场发现。
    sizes = {name: effective_size(path) for name, path in sources.items()}
    # check_sources_match 已校验；整幅竖屏存档由 cut_segment 使用其原生尺寸。
    source_w, source_h = sizes[next(iter(sources))]

    # **只出封面就到此为止。** 封面是全流程返工最多的那一屏（CLAUDE.md 里
    # 68 行、10 个专门段落，每段都是一轮返工换来的），而它在完整 render 里
    # **第 63 秒就完成了**，却要等满 6 分钟才看得见（run 30624808733 的时间线：
    # 10:52:54 开跑 → 10:53:57 封面编码完 → 11:00:15 成片）。
    #
    # `build_cover` 不依赖 segments / tracks / TTS / voice——查过，一个都不用。
    # 所以「下载 → 出海报 → 退出」是干净的一条路，约 20 秒的活。
    if cover_only:
        cover = build_cover(sources, primary, spec,
                            outdir / "part_cover.mp4", source_w)
        poster = outdir / POSTER_NAME
        if not poster.is_file():
            raise ReelError(f"封面渲完了却没有 {POSTER_NAME}")
        print(f"[封面预览] {poster}（{poster.stat().st_size / 1024:.0f} KB）\n"
              f"  这一步不出成片。看着对了再跑完整 render。")
        cover.unlink(missing_ok=True)
        return poster

    # **量信号，不量流。** `_has_audio` 只查音频流存不存在，而 wong-brooksby
    # 的源片**有流、有码率、就是没声音**：成片里没有旁白的段落全是数字静音
    # （3 秒一格采样，29 个窗里 12 个低于 −70 dB；其余八条片子 0/23~0/39），
    # 而 spec 的 `_source` 写着「带原声」。整套闪避对它是空转，而两条分支都
    # 不打印，于是「源片是哑的」和「源片正常」在日志上一模一样。
    #
    # ⚠️ **这道闸排在只出封面那条路的后面。** 封面一个音频样本都不碰，
    # 拿「源片是哑的」去拦一次快速预览，等于把这条路的用处废掉——和
    # `_preflight_cutout` 那次是同一个错：别把无关的检查塞进它前面。
    require_live_sound(source, spec)
    if reel_source_audio_policy.normal_source_audio(spec):
        for key, path in sources.items():
            if key != primary:
                require_live_sound(path, spec)

    # 成片帧率跟着源片走。硬定 30 而源片是 25，就是每 5 帧补一帧，一秒卡五次。
    # 多源时只能有一个输出帧率，取主源的；**别的源和它不一样就要打出来**——
    # 那意味着那几段在重采样，不打出来没人知道画面为什么发涩。
    global FPS, FPS_EXPR
    FPS_EXPR, FPS = resolve_fps(source)
    print(f"源片 {source_w}×{source_h}，{probe_duration(source):.1f}s")
    resolve_crop(source_w, source_h, spec.get("crop_y"),
                 archival_claims(spec).get(primary, ""),
                 layout=spec.get("layout") or "full")
    portrait = source_w * 4 < source_h * 3

    segments = parse_segments(spec, sources, primary)
    segments = _materialize_stat_card(spec, segments, outdir)
    segments = _materialize_title_cards(spec, segments, outdir)
    source_durations = _check_segments_fit(segments, sources) or {}
    # 段尾之后底料不够 SEG_FADE 的，溶解那截定格最后一帧（见 `tail_hold_seconds`）
    segments = [replace(seg, tail_hold=tail_hold_seconds(seg, source_durations.get(seg.source)))
                for seg in segments]
    for i, seg in enumerate(segments):
        if seg.tail_hold:
            print(f"[溶解] 第 {i + 1} 段段尾之后源片只剩 {SEG_FADE - seg.tail_hold * seg.speed:.2f}s，"
                  f"溶解那截定格最后一帧补 {seg.tail_hold:.2f}s")
    global _INSET_TOP_CLEAR_Y
    _INSET_TOP_CLEAR_Y = inset_top_clear_y(spec)
    if _INSET_TOP_CLEAR_Y and any(s.inset for s in segments):
        print(f"[贴图] 这个栏目画常驻角标，顶角的 inset 一律让到 y ≥ {_INSET_TOP_CLEAR_Y}")
    # 封面那句先合出来——**封面停多久由它决定**，所以排在渲封面之前。
    narrated_audio_mode.preload_tts(spec, voice=voice, rate=rate)
    cover_voice, cover_marks = synth_cover(spec, outdir, voice, rate, pitch)
    cover_secs = cover_length(cover_voice)
    # 默认保留品牌片尾；但当比赛本身已经以双方握手形成完整收束时，spec 可用
    # `"outro": false` 明确要求握手后立即结束。这个开关必须同时控制画面、口播、
    # 长度账和最后一段的溶解底料，不能只跳过其中一层。
    outro_enabled = spec.get("outro", True) is not False
    if outro_enabled:
        outro_voice, outro_marks = synth_outro(outdir, voice, rate, pitch)
        outro_secs = (outro_length(outro_voice) if reel_source_audio_policy.normal_source_audio(spec)
                      else outro_length(outro_voice, measure_tail=True))
    else:
        outro_voice, outro_marks = None, []
        outro_secs = 0.0
        print("[片尾] spec 明确关闭品牌页；最后一个比赛段落即为成片终点")
    total = sum(s.length for s in segments) + cover_secs + outro_secs
    tail_desc = (f"、片尾 {outro_secs:.2f}s" if outro_enabled
                 else "、无品牌片尾")
    print(f"{len(segments)} 段，画面共 {total:.1f}s"
          f"（含封面 {cover_secs:.2f}s{tail_desc}）")
    if total > 120:
        print(f"[注意] 超过两分钟（{total:.1f}s），按要求应当再砍")

    # 竖版源片的窗口就是整幅宽度，横向一个像素都挪不动——`track` 和 `cx` 在
    # 这里没有意义。**不吭声地忽略掉是最坏的做法**（spec 里写着 track，成片
    # 却纹丝不动，看起来像跟踪失效），所以直接报错，让人去删掉那两个字段。
    # 例外只有 `frame: person` 段：它的 cx 不是横摇，是 cx_face 证据算出的
    # 人物中心（validate_spec 的 person_center_problem 已逐项验过，裁切时走
    # person_frame 那条路、不吃这个 cx）——发言段在竖版源上必然带它，照样
    # 拦的话这类片子永远渲不出来（eala-tjen 表演赛演讲段实测撞上）。
    if portrait:
        bad = [i for i, seg in enumerate(segments)
               if seg.track or (seg.cx is not None and not seg.person_frame)]
        if bad:
            raise ReelError(
                f"源片是竖版（{source_w}×{source_h}），裁切窗口就是整幅宽度，"
                f"横摇和 cx 都无处可摇。请删掉第 {[i + 1 for i in bad]} 段的 "
                "`track` / `cx`；要挪画面只能用 spec 顶层的 `crop_y`（纵向）。")

    # 缺 cv2 要**在这儿**报，不要等到第一段切片。跟踪合进来的那次 render 就是
    # 下完 64MB 源片、合完原声、渲完封面之后才死在 `import cv2` 上——和当初
    # playwright 那次一模一样的浪费。用到跟踪就先验一下。
    if any(seg.track for seg in segments):
        try:
            import cv2  # noqa: F401,PLC0415
        except ImportError as exc:  # pragma: no cover - 环境问题
            raise ReelError(
                "spec 里有段要跟踪裁切，但这台机器没有 cv2。"
                '装：pip install -e ".[visualqa]"；'
                "或者把这些段的 track 置为 false（画面退回固定中心）。"
            ) from exc

    # **TTS 和「旁白比画面长」那道闸排在编码之前。**
    #
    # 它们原来排在分段编码之后（第 115 行 TTS，闸在 141），而 TTS 只要 6 秒、
    # 一个源片像素都不碰。撞一次这道闸，白编的是：封面海报 2.6s + 抠图 8.4s
    # + **分段编码 47s** + 拼接 ≈ 50–60 秒——而这一整趟本来就要 6 分钟，
    # 于是「旁白写长了」这种改一行文案的事，代价是一整轮。
    #
    # 挪到前面之后，同样这条错在**开跑后一分半**就报出来，而且一次把所有
    # 超出的段都列出来（原来就是这么设计的，见下面的注释）。
    with stage("TTS 合成"):
        voices = synthesize(segments, outdir, voice, rate,
                            *column_base_style(spec))
    if tts_bundle_out is not None:
        # Capture only the real body/cover/brand calls already made above. The
        # snapshot is portable input material, independent of final-film QC.
        _tts_bundle_session.write()

    # **旁白比画面长，就不是「注意」，是错的。**
    #
    # 每段的语音都按自己那一段的开头 `adelay`，所以上一段一旦超出边界，
    # 下一段的语音**从边界那一刻照常开始**——两个人同时在说话。字幕同理：
    # 两条 Dialogue 在时间轴上重叠，libass 会把它们**一起画出来**，屏幕上
    # 叠着两行。
    #
    # 这儿原来只 `print` 一句「[注意] …字幕会压到下一段」，而且容差是 0.35s。
    # 伊埃拉那条第 10 段只超了 **0.29s**——够不着容差，一声不吭，成片里却是
    # 实实在在的两行字幕加两个声音（88.7 秒那一帧上看得清清楚楚）。
    # **只要超出一点点就会重叠**，因为下一段是卡着边界起的，所以容差要小；
    # 而且要**一次把所有超出的段都列出来**，别改一段跑一次六分钟。
    spoken_of, over = narration_overruns(segments, voices)
    if over:
        raise ReelError(
            "有旁白比它那一段的画面长，会和下一段的语音、字幕叠在一起：\n"
            + "\n".join(over)
            + "\n\n两条出路，选一条：把这几段的旁白删短，或者把画面拉长"
              "（`end` 往后挪，但别越过下一段的 `start`）。")

    # **数字静音也在编码之前判一遍**（2026-09-28）：语音和封面长度这时都是真的，
    # 和 `--check-narration` 同一套重放（真语音说到哪儿 × probe 量的源片响度），
    # 不多合一句、不多下一个字节。09-20~27 渲后静音红了 16 趟、117 runner 分钟，
    # 每一趟都先付了整趟编码——手写 spec 的硬伤在这儿就红，自动 spec 只报。
    if not reel_source_audio_policy.normal_source_audio(spec):
        _render_silence_gate(spec, segments, voices, spoken_of, cover_secs)

    # **同一个数的另一头：哪几段大半时间没人在说话。** 排在这儿是因为它和上面
    # 那道闸用的是同一批 TTS 时长，一个源片都不用碰——而下面就要开始编码了，
    # 在这之前红掉省的是整趟渲染。
    idle_total = sum(max(0.0, segments[i].length - v) for i, v in spoken_of.items())
    total_secs = sum(seg.length for seg in segments)
    print(f"[查哑场] 没人说话合计 {idle_total:.1f}s / {total_secs:.1f}s"
          f"（{idle_total / total_secs:.0%}），提示线：单段 {MAX_SILENT_GAP}s")
    idle = silent_stretches(segments, spoken_of)
    if idle:
        print("[注意] 以下片段超过旁白留白提示线；现场声仍在，所以不阻断渲染：\n"
              + "\n".join(idle)
              + "\n若画面观感确实空，再补旁白或缩短窗口；现场原声不做响度处理或校验。")

    # **板的右缘现量**（`score_inset: true` 的段）——账号所有者 2026-08-29：
    # 「比分板的宽度会变化的，所以不能固定宽度去切，要自适应」。排在切片之前，
    # 和 track_shots 同一个位置：都是「先把整条量完，再逐段切」。
    profile = scoreboard_profile(spec, segments)
    # **这一段要计时**（2026-09-27）：逐段解码扫板，board-inset 的片子中位 20 秒、
    # 最长 40 秒，原来没有 stage 包着——报表上看不见，`last_stage` 也指不到它
    # （「第 N 段一帧都认不出板」死在这儿时，台账记的是上一步 TTS）。
    with stage("比分板蒙版") if profile else nullcontext():
        if profile in {"us-open", "rna-slam", "atp", "wta", "itf-bjk", "lavercup", "itf-davis-finals"}:
            from scoreboard_mask_cache import resolve_masks_cached
            # Cache the complete native per-frame alpha sequence, never a still
            # scoreboard or a QC verdict. Width, presence and point headers
            # retain their original frame timing; score pixels come from source.
            resolve_masks_cached(
                profile, sources, segments, outdir, FPS_EXPR, SEG_FADE,
                spec_path=Path(__file__).resolve().parents[1] / "specs" / "reels" / f"{spec['slug']}.json",
                decode_transforms={key: {"vf": conform_prefilter(path).rstrip(","),
                                         "size": effective_size(path)}
                                   for key, path in sources.items() if conform_target(path)
                                   and any(seg.source == key and seg.score_inset for seg in segments)})
        elif profile == "band-legacy":
            resolve_board_insets(sources, segments)

    # 板蒙版会修正 score_inset 的真实上缘；必须等几何落定再写最终 ASS。
    # 同一原生字幕块排在跟踪、人脸抽样和第一段视频编码之前。
    # 同一份字幕直接供成片使用；跨位置边界等确定性错误不再白编整条片。
    with stage("字幕预检"):
        # 每段解说落在它那一段的**开头**，字幕跟着同一个偏移
        cues: list[tuple[float, float, str]] = []
        mix_inputs: list[str] = []
        filters: list[str] = []
        # 标签跟着 filters 一起攒，**别在下面另拿一个条件重算一遍**：加封面配音那次
        # 就是这么差点漏的——`names` 原来是从 segments 里重新筛一遍，封面那一路
        # 定义了却没人接。这类「两处各写一遍同一个条件」迟早会分叉。
        voice_labels: list[str] = []
        # 封面这一句从第 0 秒起。**它也要出字幕**——「静音刷是默认状态」，
        # 只给耳朵不给眼睛，等于开场那句话对一半人不存在。
        if cover_voice is not None:
            mix_inputs.extend(["-i", str(cover_voice)])
            filters.append(f"[{len(mix_inputs)//2}:a]adelay=0|0[vcover]")
            voice_labels.append("[vcover]")
            cover_text = str(spec["cover"]["narration"]).strip()
            # **念的就是海报上印的那句，就别再排一行字幕。** 钩子在海报上是几十号的
            # 大字，字幕把同样的话在同一帧里再写一遍，只是把画面弄脏。
            # 判据是「一不一样」，不是「封面一律不出字幕」：封面那句要是**另说了
            # 一件事**（存量里没有，但迟早会有），它照样要有字幕——静音刷是默认状态。
            if same_line_as_printed(cover_text, str(spec["cover"].get("hook", ""))):
                print("[封面] 旁白就是海报上那句钩子，不另排字幕")
            else:
                cues.extend(subtitle_cues(readable(cover_text),
                                          probe_duration(cover_voice),
                                          boundaries=cover_marks, offset=0.0))
        offset = cover_secs
        audio_cue_offsets = []
        for index, (seg, (path, marks)) in enumerate(zip(segments, voices)):
            audio_cue_offsets.append(offset)
            if seg.quote:
                # 原声段：没有语音可对齐，按字数等比铺满整段。**行数不能太多**，
                # 否则每行只剩一瞬——一段 12 秒的采访塞 60 字就是这样。
                if seg.quote_cues:
                    cues.extend(explicit_quote_cues(seg.quote_cues, seg.length,
                                                    offset))
                else:
                    cues.extend(subtitle_cues(readable(seg.quote), seg.length,
                                              offset=offset))
            elif seg.narration.strip():
                spoken = spoken_of[index]
                mix_inputs.extend(["-i", str(path)])
                filters.append(
                    f"[{len(mix_inputs)//2}:a]adelay={int(offset*1000)}|"
                    f"{int(offset*1000)}[v{index}]")
                voice_labels.append(f"[v{index}]")
                # 上面已经拦掉了超长的段，这儿再把字幕**收进本段的窗口**——
                # 边界事件的时刻是按语音插值出来的，末尾那一条可以比语音本身还长
                # 几分之一秒（伊埃拉那条超出 0.29s 的段，字幕尾巴甩出去 1.02s）。
                # 兜底和它拦的那件事分开写，坏的方式要选能兜住的那种。
                limit = offset + seg.length
                cues.extend(
                    (a, min(b, limit), text)
                    for a, b, text in subtitle_cues(
                        readable(seg.narration), spoken,
                        boundaries=marks, offset=offset)
                    if a < limit)
            offset += seg.length

        from foreground_audio_gate import record_timeline  # noqa: PLC0415
        record_timeline(spec, outdir, cover_secs, audio_cue_offsets, [seg.length for seg in segments])

        # **片尾那句口播接在所有分段之后。** `offset` 走到这儿正好是
        # cover_secs + Σ seg.length，也就是片尾页的起点——和 `lengths` 用的是同一份
        # 累加，不另算一遍。
        #
        # ⚠️ **片尾不排字幕，这是有判据的，不是漏了。** 封面那条规矩说的是
        # 「念的就是画面上印的那句，就别再排一行字幕；判据是**一不一样**」。
        # 片尾页上印着「网球时差」四个大字 + 「时差归我，好球归你」，
        # 而口播是「关注网球时差，时差归我，好球归你。」——多出来的
        # 「关注」二字之外，**每个字都已经在屏幕上了，而且比字幕大得多**。
        # 再排一行字幕只会压在那句小字上，把这一页弄脏。
        # 「静音刷是默认状态」这条在这儿是满足的：静音的人照样读得到全部信息。
        if outro_enabled:
            mix_inputs.extend(["-i", str(outro_voice)])
            filters.append(f"[{len(mix_inputs)//2}:a]adelay={int(offset*1000)}|"
                           f"{int(offset*1000)}[voutro]")
            voice_labels.append("[voutro]")
            print(f"[片尾] 口播落在 {offset:.2f}s，画面上已印着同样的话，不另排字幕")

        # 带式版式的字幕默认锚进底带（画面带之下），全出血维持老位置。
        # `subtitle_top` 的人工覆盖照旧最大——那是「源片自己烧了记分条要让开」的口子。
        default_margin = default_margin_v()
        margin_v = int(spec.get("subtitle_top", default_margin))
        # 全出血回贴了记分条的片子，字幕整条抬到板上方（人工 `subtitle_top` 照旧最大）。
        board_margin = subtitle_margin_for_boards(segments, default_margin)
        if "subtitle_top" not in spec:
            margin_v = board_margin
        # 回贴了板的全出血片子：每条字幕都下锚、底边钉在板顶上方（人工 `subtitle_top` 照旧最大）。
        column = str((spec.get("cover") or {}).get("eyebrow", "")
                     or spec.get("_column", "")).strip()
        bottom = (None if "subtitle_top" in spec
                  else subtitle_bottom_for_boards(segments, column=column))
        cues = [(start, end, protect_quote_player_names(text, spec))
                for start, end, text in cues]
        ass = write_subtitles(cues, outdir / "subtitles.ass",
                              height=VIDEO_H, margin_v=margin_v,
                              outline=SUB_OUTLINE_PX, shadow=SUB_SHADOW_PX,
                              bottom_margin=bottom,
                              bottom_margin_windows=segment_subtitle_bottom_windows(segments, cover_secs))
        moved = "" if margin_v == default_margin else (
            f"，比默认抬高 {default_margin - margin_v}px "
            + ("让开回贴在左下的记分条" if margin_v == board_margin != default_margin
               else "让开源片自己的记分条"))
        print(f"字幕 {len(cues)} 行 → {ass.name}（画布 {VIDEO_W}×{VIDEO_H}，"
              f"上锚 MarginV={margin_v}{moved}，"
              f"左右 {_ASS_MARGIN_H}）")

    # Explicitly invoked only by the frame-preview tool. It receives the same
    # resolved masks, actual speech timings and final ASS, then exits before
    # tracking, cover/part encoding, mixing and production success metadata.
    if preview_callback is not None:
        return preview_callback(spec=spec, segments=segments, sources=sources,
                                source_w=source_w, ass=ass, cues=cues,
                                cover_secs=cover_secs, outdir=outdir)

    # 跟踪要**先整条镜头跟完再切**，所以排在切片之前统一算（见 track_shots）
    tracks = track_shots(sources, segments, source_w)
    # 分段 3:4 画面的认人（只报不拦）和下面的分段编码**同时跑**，不占关键路径
    import reel_face_gate  # noqa: PLC0415
    face_segments = reel_face_gate.start_segment_checks(
        spec, segments, sources, tracks, source_w=source_w, crop_w=CROP_W,
        window=lambda x, seg: zoomed_window(x, seg.crop_zoom, seg.fill_y),
        vf_for=lambda key: conform_vf_args(sources[key]), workdir=outdir)

    # **每一段都多切 SEG_FADE 秒留给下一个接缝，最后一段不留**——长度账见
    # `dissolve_filtergraph`。多出来的那几秒从来不单独播，它只在溶解里当底。
    #
    # 品牌页开启时，它是末段，所有比赛段都要留溶解底料；关闭时，最后一个
    # 比赛段本身就是末段，不能再向握手之后多切 SEG_FADE 秒。
    lengths = [cover_secs] + [seg.length for seg in segments]
    if outro_enabled:
        lengths.append(outro_secs)
    from reel_join_fusion import plan as plan_join_fusion  # noqa: PLC0415
    # 每个接缝的转场动画：封面→第 1 段用第 1 段的 `transition`，依次类推；
    # 接进片尾那一刀照旧溶解。
    seams = [seg.transition for seg in segments] + (["dissolve"] if outro_enabled else [])
    native_join_graph = dissolve_filtergraph(lengths, SEG_FADE, transitions=seams)
    join_fusion, legacy_reason = plan_join_fusion(native_join_graph, len(lengths))
    if join_fusion is None:
        print(f"[拼接] 保留完整中间视频：{legacy_reason}")
    else:
        print("[拼接] 2×2 中间视频保留原生音频和帧时钟；全尺寸溶解接入最终编码")
    parts: list[Path] = [build_cover(sources, primary, spec,
                                 outdir / "part_cover.mp4", source_w,
                                 cover_secs, tail=SEG_FADE)]
    workers, segment_threads = segment_encode_budget(len(segments))
    def _encode_one(item):
        index, seg = item
        dest = outdir / f"part_{index:02d}.mp4"
        tail = SEG_FADE if (outro_enabled or index < len(segments) - 1) else 0.0
        if seg.image:
            return index, cut_still_segment(seg, dest, tail=tail, threads=segment_threads)
        return index, cut_segment(sources[seg.source], seg, dest,
                                  source_w, tracks.get(index), tail=tail,
                                  threads=segment_threads)

    # **分段编码并行**：各段独立、各写各的文件、`-ss` 输入寻址后互不干扰。
    # 线程池够用——ffmpeg 是独立进程，`subprocess.run` 会放掉 GIL，瓶颈在
    # 每个 ffmpeg 进程自己的 CPU，不在这条 Python 线程上。worker 数跟着核走，
    # 但**至少 1**：单核机器或只有一段时退回串行，别为并行而并行。
    print(f"[分段编码] {workers} 个并行任务，每个解码/滤镜/编码池 {segment_threads} 线程")
    # 这一层记**墙钟**；每段那一行（SEGMENT_STAGE）是几个 worker 的累加
    with stage("分段编码"):
        if workers > 1 and len(segments) > 1:
            with ThreadPoolExecutor(max_workers=workers) as ex:
                encoded = list(ex.map(_encode_one, enumerate(segments)))
        else:
            encoded = [_encode_one(e) for e in enumerate(segments)]
    parts += [p for _, p in sorted(encoded, key=lambda t: t[0])]
    if outro_enabled:
        parts.append(build_outro(outdir, outro_secs, tail=0.0,
                                 column=outro_page.column_from_spec(spec)))

    silent = outdir / "_video.mp4"
    with stage("拼接"):
        # 溶解仍是真滤镜和编码，不能用 -c copy 代替。已识别的原生图把每路
        # 画面缩成 2×2 再走同一条 xfade，保留全部帧 PTS、音频样本和旧混音的
        # -shortest 时钟；全尺寸 xfade 接在最终 medium/crf18 编码前，少一代
        # ultrafast/crf12 有损压缩。不识别的图提前选择原来的完整中间视频。
        #
        # **每一段都要先量一遍再拼。** `cut_segment` 的 `-t` 越界时 ffmpeg
        # 退出码是 0，只给一段短的；而短了之后 `xfade` 的 offset 就落到流的
        # 末尾之外，**整条片子会在那个接缝上截断**——2026-08-02 那两趟就是
        # 这么出来的：段落加起来 114.46s，成片 12.44s，而日志里一个字都没说。
        # 量一遍是毫秒级的事，漏掉一次就是一整轮六分钟。
        measured = [probe_duration(p) for p in parts]
        short = [f"    {p.name} 要 {want:.2f}s，实际只有 {got:.2f}s"
                 for p, want, got, tail in zip(
                     parts, lengths, measured,
                     [SEG_FADE] * (len(parts) - 1) + [0.0])
                 if got + 0.08 < want + tail]
        if short:
            raise ReelError(
                "有分段比要求的短——多半是它后面那 "
                f"{SEG_FADE}s 溶解底料取不到（源片到头了）。"
                "ffmpeg 越界不报错，只给一段短的：\n" + "\n".join(short)
                + "\n\n把这几段的 `end` 往前收几帧，或者换一条更长的源片。")
        proc = run("ffmpeg", "-y", "-hide_banner", "-loglevel", "warning",
                   *[arg for p in parts for arg in ("-i", str(p))],
                   "-filter_complex", (join_fusion.clock_graph() if join_fusion
                                      else native_join_graph),
                   "-map", "[vout]", "-map", "[aout]",
                   "-c:v", "libx264", "-preset", PART_PRESET, "-crf", PART_CRF,
                   "-pix_fmt", "yuv420p",
                   "-c:a", "aac", "-b:a", "160k", "-ar", AUDIO_RATE, str(silent))
        # **ffmpeg 成功时说的话也要转出来。** `run()` 把 stderr 吃掉了，
        # 于是滤镜图的抱怨（`xfade` 的 offset 越界这类）一个字都看不见。
        if proc.stderr.strip():
            print("  [拼接] ffmpeg 说：" + proc.stderr.strip()[:1200])
        joined = probe_duration(silent)
        want_total = sum(lengths)
        print(f"  [拼接] {len(parts)} 段溶解成 {joined:.2f}s"
              f"（段落合计 {want_total:.2f}s）")
        if abs(joined - want_total) > 0.35:
            raise ReelError(
                f"拼出来的画面 {joined:.2f}s，而各段加起来是 {want_total:.2f}s。"
                "**溶解把时间轴弄错了**，而旁白和字幕的偏移全按段长累加，"
                "照这样出片后半段会整体错位。\n"
                f"  各段实测：{[round(x, 2) for x in measured]}\n"
                f"  spec 段长：{[round(x, 2) for x in lengths]}")

    mixed = outdir / "_audio.m4a"
    # 背景音乐：独立一路，**不进闪避**（见 duck_filtergraph）。淡出锚在画面的
    # 真实长度上——自己再算一遍片长就是「一个数写两处必分叉」，而分叉的样子是
    # 「音乐在离结尾还有几秒的地方就淡没了」，渲染不报错。
    music_graph = ""
    music_spec = spec.get("music") or {}
    if music_spec:
        film_seconds = probe_duration(silent)
        pct = float(music_spec.get("gain_pct", MUSIC_GAIN_PCT))
        # ⚠️ 索引要**数 `-i` 的个数**，不能用 `len(mix_inputs)//2`：
        # `-stream_loop -1` 让这一项占了四个元素，除以二就错位了——而错位的
        # 样子是「音乐那一路接到旁白上」，ffmpeg 不报错。
        mix_inputs.extend(["-stream_loop", "-1",
                           "-i", str(Path(music_spec["file"]))])
        music_graph = music_chain(mix_inputs.count("-i"), film_seconds, pct)
        print(f"[音乐] {music_spec['file']}：循环播放铺满 {film_seconds:.1f}s，"
              f"{pct}% 现场声（增益 {BED_LOUD * pct / 100:.4f}），"
              f"{max(0.0, film_seconds - MUSIC_FADE):.1f}s 起淡出")
    reviewed_bed = ""
    effects_windows = []
    if reviewed_effects_mode.enabled(spec):
        effects_inputs, reviewed_bed, effects_windows = reviewed_effects_mode.bed_graph(
            spec, sources, audio_cue_offsets, 1 + mix_inputs.count("-i"))
        mix_inputs.extend(effects_inputs)
    if reel_source_audio_policy.normal_source_audio(spec):
        print("[原声] 源片增益 1.0，不随旁白闪避；保留既有转场淡入淡出")
    with stage("混音"):
        if filters:
            # 正常只叠加旁白，不改变现场响度；显式特殊音频模式执行各自合同。
            run("ffmpeg", "-y", "-hide_banner", "-loglevel", "error",
                "-i", str(silent), *mix_inputs,
                "-filter_complex",
                native_mix_filtergraph(spec, filters, voice_labels, music_graph,
                                       reviewed_bed=reviewed_bed),
                # 这一步只是把解说混进现场声，产物是个 m4a——中间视频（原生
                # 图为 2×2 时钟）给 `-shortest` 定长度，**必须 copy**。原来没写 `-c:v`，
                # 默认动作是把整条 1080×1920 重新 x264 编一遍，编完写进 m4a、
                # 下一步再整个丢掉。（改前/改后的实测见提交说明。）
                "-map", "0:v:0", "-map", "[out]", "-c:v", "copy",
                "-c:a", "aac", "-b:a", "192k", "-ar", AUDIO_RATE,
                "-shortest", str(mixed))
        else:
            run("ffmpeg", "-y", "-hide_banner", "-loglevel", "error",
                "-i", str(silent), "-vn", "-c:a", "aac", "-b:a", "192k",
                "-ar", AUDIO_RATE, str(mixed))

    # 真峰值天花板（2026-10-25 账号所有者拍板进管线，见 `limit_true_peak`）：
    # 混音一落地就量、过线才限，限完的结果才是后面 seal 和终编码用的那份。
    # 放在 seal 之前是故意的——封存/ attest 的对象必须是观众真正听到的音频。
    # 原地写回：`mixed` 变量和文件名都不许变（中间物清理按它删，见函数 docstring）。
    peak = limit_true_peak(mixed)
    if peak["applied"]:
        print(f"[峰值] 混音真峰值 {peak['input_tp']:+.2f} dBTP 过 "
              f"{FINAL_PEAK_CEILING_DBTP:+.0f} dBTP 天花板，已限幅到 "
              f"{peak['output_tp']:+.2f} dBTP（整体响度 {peak['input_i']:.2f}"
              f" → {peak['output_i']:.2f} LUFS，钉住原响度只削峰）")
    else:
        print(f"[峰值] 混音真峰值 {peak['input_tp']:+.2f} dBTP，未过 "
              f"{FINAL_PEAK_CEILING_DBTP:+.0f} dBTP 天花板，混音原样")

    narrated_audio_mode.seal_mix(spec, outdir, mixed, voices, audio_cue_offsets,
                                spoken_of, cover_voice, cover_secs, outro_voice, offset,
                                probe_duration)
    reviewed_effects_mode.seal_mix(spec, outdir, mixed, voices, audio_cue_offsets,
                                  spoken_of, cover_voice, cover_secs, outro_voice, offset,
                                  probe_duration, effects_windows)
    final = outdir / f"{spec.get('slug', 'reel')}.mp4"
    topbar = _topbar_lines(spec)
    topbar_ass = None
    if topbar:
        match_end = cover_secs + sum(s.length for s in segments)
        # `pulse_at` 是可选的、不校验形状的旁路字段（不像 line1/line2 那样
        # 进 `_topbar_lines` 的合同）——给错了/给的时刻落在窗口外，
        # `_topbar_pulse_tags` 会自己出声，不会拖垮整条渲染。
        raw_pulse = (spec.get("topbar") or {}).get("pulse_at") or []
        pulse_at = [float(t) for t in raw_pulse] if isinstance(raw_pulse, list) else []
        topbar_ass = write_segment_topbar_ass(
            spec, segments, cover_secs, outdir / "topbar.ass",
            default_lines=topbar, pulse_at=pulse_at)
        print(f"顶栏 {topbar_ass.name}：封面后 {cover_secs:.2f}s 起，"
              f"比赛画面结束 {match_end:.2f}s 止；片尾不挂顶栏"
              + (f"，{len(pulse_at)} 处关键分脉冲" if pulse_at else ""))
    # 成片这一步的**画质不降**：`crf 18` 原样保留。
    # ⚠️ preset 不是画质那一档——2026-08-14 量过之后从 `slow` 换成 `medium`
    # （快 28~38%、大 1.6~6.1%、PSNR 差 0.04~0.18 dB），表在 `FINAL_PRESET`
    # 上面。这一步是整趟 render 里最大的一块（423.7s / 862s），值得量。
    # 带式品牌脚注：只在带式渲（全出血一个字节不变），挂在 topbar 滤镜图的
    # [match_canvas] 上。带式但没有顶栏时脚注走不到——要**出声**，不然
    # 「没渲脚注」和「本来就不该有」在日志上长得一模一样。
    foot_png = None
    if LAYOUT == "band":
        if topbar_ass:
            foot_png = band_foot_strip(outdir / "_band_foot.png")
            print(f"[脚注] 带式品牌脚注 {foot_png.name}：贴在底带 "
                  f"y={BAND_FOOT_Y}（竖直中心），只盖比赛画面区间")
        else:
            print("[脚注] ⚠️ 带式但没有顶栏，脚注挂在顶栏滤镜图上、走不到——"
                  "这条片子不渲品牌脚注")
    # 常驻角标：账号所有者 2026-09-01「视频播放时候左上角保留网球时差的 logo」
    # ＋「用封面上的 logo 和位置」——所以它就是**封面台头那一块**（球标 ＋
    # 「网球时差 · 栏目」），落在封面那个位置上。两条路都要贴，都只盖比赛画面。
    # ⚠️ 栏目名和封面读的是**同一处**（`cover.eyebrow`，缺省「赛场之上」，和
    # `build_cover` 那行一模一样）——各读各的会让封面和播放画面写着两个栏目。
    # ⚠️ **副标题也要带上**（账号所有者 2026-09-01「副标题不要消失啊」）——
    # 封面台头是两行，只搬第一行的话第二行在正片里整个没了。
    wm_column = str((spec.get("cover") or {}).get("eyebrow", "")).strip() \
        or "赛场之上"
    wm_topic = str((spec.get("cover") or {}).get("topic", "")).strip()
    wm_png = (brand_watermark(outdir / "_watermark.png", wm_column, wm_topic)
              if wants_watermark(wm_column) else None)
    match_end = cover_secs + sum(s.length for s in segments)
    # 字幕底下那层渐变垫**默认不垫**（见 SUB_SCRIM_ALPHA 上面的来路）：spec 写
    # `subtitle_scrim: true` 认领才垫，而且只有全出血才有（带式的字幕在实色底带里）。
    scrim_png: Path | None = None
    scrim_y = 0
    if LAYOUT == "band":
        print("[字幕垫] 带式版式：字幕在实色底带里，不垫渐变")
    elif wants_subtitle_scrim(spec):
        lead = SUB_SCRIM_LEAD_PX if margin_v >= default_margin else SUB_SCRIM_LIFTED_LEAD_PX
        scrim_png, scrim_y = subtitle_scrim(outdir / "_subs_scrim.png", margin_v, lead)
        print(f"[字幕垫] spec 认领了 subtitle_scrim：字幕带底下垫一层渐变"
              f"（y {scrim_y}→{VIDEO_H}，alpha 0→{SUB_SCRIM_ALPHA:.2f}），"
              f"只盖 {cover_secs:.2f}~{match_end:.2f}s")
    else:
        print(f"[字幕垫] 默认不垫（2026-09-17 起）：字幕靠 {SUB_OUTLINE_PX}px 描边＋"
              f"{SUB_SHADOW_PX}px 影站住；忙背景真压不住再在 spec 写 subtitle_scrim: true")
    with stage("烧字幕+成片"):
        # 输入按 `-i` 的顺序编号：0 画面、1 混音，之后依次是脚注、角标、字幕垫
        # ——**谁在就占下一个号**，别再写 `3 if foot else 2` 那种手算。每一路
        # 各自一个列表，不画的那路是空列表（判据钉着 `*wm_inputs` 跟着门禁走：
        # 无条件塞一个没人消费的 `-i` 会把后面所有输入的序号错开，ffmpeg 不报）。
        foot_inputs = ["-i", str(foot_png)] if foot_png else []
        wm_inputs = ["-i", str(wm_png)] if wm_png else []
        scrim_inputs = ["-i", str(scrim_png)] if scrim_png else []
        next_input = 2
        foot_input: int | None = None
        wm_input: int | None = None
        scrim_input: int | None = None
        if foot_inputs:
            foot_input, next_input = next_input, next_input + 1
        if wm_inputs:
            wm_input, next_input = next_input, next_input + 1
        if scrim_inputs:
            scrim_input, next_input = next_input, next_input + 1
        video_args = (["-filter_complex", topbar_filtergraph(
            cover_secs, sum(s.length for s in segments), topbar_ass, ass,
            foot_input=foot_input, wm_input=wm_input,
            scrim_input=scrim_input, scrim_y=scrim_y),
                       "-map", "[out]"] if topbar_ass else
                      ["-filter_complex",
                       plain_filtergraph(ass, cover_secs, match_end, wm_input,
                                         scrim_input=scrim_input, scrim_y=scrim_y),
                       "-map", "[out]"])
        video_args[1] = full_canvas_filtergraph(video_args[1], segments, cover_secs,
                                              subtitles_ass=ass)
        # The native audio mixer still copies the intermediate video's exact
        # clock for -shortest. Only the full-size video is joined at final encode.
        # Decoration indices were built for the original 0=video/1=mix inputs;
        # the helper shifts them after the parts and mixed audio in one place.
        if join_fusion is not None:
            video_args[1] = join_fusion.final_graph(video_args[1])
            final_inputs = [arg for part in parts for arg in ("-i", str(part))]
            final_audio_input = len(parts)
        else:
            final_inputs = ["-i", str(silent)]
            final_audio_input = 1
        # **两支都要出声。** 「这个栏目不画」和「渲角标那一步没走到」在成片上
        # 长得一模一样，而后者是个真 bug——只在画的时候打印，等于把不画那一支
        # 变成静默的。
        if wm_png:
            print(f"[角标] 常驻角标「网球时差 · {wm_column}」：封面那个位置，只盖 "
                  f"{cover_secs:.2f}~{match_end:.2f}s（封面和片尾不带）")
        else:
            print(f"[角标] 「{wm_column}」这个栏目不画左上角角标"
                  "（账号所有者 2026-09-02：下面的品牌脚注已经写着同一句）"
                  + ("" if foot_png else
                     "。⚠️ 而这条片子**也没有底带脚注**（不是带式，或者带式但没有"
                     "顶栏），所以正片区间一个品牌标识都不带——只剩封面和片尾"))
        run("ffmpeg", "-y", "-hide_banner", "-loglevel", "error",
            *final_inputs, "-i", str(mixed), *foot_inputs,
            *wm_inputs, *scrim_inputs, *video_args,
            "-map", f"{final_audio_input}:a:0",
            "-c:v", "libx264", "-preset", FINAL_PRESET, "-crf", FINAL_CRF,
            *final_video_compat_args(VIDEO_W, VIDEO_H, FPS_EXPR),
            "-pix_fmt", "yuv420p",
            "-c:a", "copy", "-movflags", "+faststart", str(final))

    if join_fusion is not None:
        from reel_join_fusion import require_matching_frame_clock  # noqa: PLC0415
        with stage("溶解帧时钟复核"):
            # Packet presentation order, not decode order: medium's B frames
            # have different DTS from the ultrafast intermediate. No extra
            # full-size decode and no cached final-QC approval.
            require_matching_frame_clock(silent, final)

    # 片尾那几张分层 PNG 和它们的 HTML 也是中间物：每条片子渲出来都一模一样
    # （版式是常量），留在 outdir 里只会给每条片子多塞半兆进仓库。
    for junk in (list(outdir.glob("part_*.mp4"))
                 + list(outdir.glob("_outro_*.png"))
                 + list(outdir.glob("_outro_*.html"))
                 + [silent, mixed, outdir / "_concat.txt",
                    outdir / "_cover_frame.jpg", outdir / "_band_foot.png",
                    outdir / "_watermark.png"]):
        junk.unlink(missing_ok=True)
    # **封面停多久要记下来。** 它现在跟着配音走，光看 spec 算不出来——
    # `check_reel_landed.py` 拿它对片长，没有这份就只能拿常量猜，而猜错的样子
    # 是「片长对不上」，和真出问题长得一模一样。
    # **每段旁白的真实秒数也记下来。** 离线估（`speech_seconds`）的系数就是从
    # 这些数拟合的，而在此之前唯一的出处是 `voice_NN.words.json` 的末事件——
    # 那是**词末**不是 mp3 时长，差着一个 0.83s 的固定尾巴，而且序号在跨次重渲
    # 的目录里会对不上。记在这儿的是闸自己量到的那个数，口径和序号都不用再猜。
    (outdir / "render.json").write_text(json.dumps({
        "scoreboard_qc_sha256": (hashlib.sha256((outdir / "scoreboard_qc.json").read_bytes()).hexdigest()
                                 if (outdir / "scoreboard_qc.json").is_file() else None),
        "source_audio_policy": reel_source_audio_policy.record(spec),
        **({"tts_bundle": _tts_bundle_session.identity} if _tts_bundle_session is not None else {}),
        "cover_seconds": round(cover_secs, 3),
        "cover_narrated": cover_voice is not None,
        # **片尾也跟着口播走，光看 spec 同样算不出来**（那句话是常量，但它有多长
        # 取决于音色和语速）。`check_reel_landed.py` 拿「画面总长 − 段落总长
        # − 片尾 ＝ 封面」对片长，少了这一项那条恒等式会**恒假**，而一条常年红的
        # 检查和没有检查是同一个毛病。
        "outro_seconds": round(outro_secs, 3),
        # 版式要落进产物：查成片的人从这儿知道字幕/顶栏该在带里还是画面上，
        # 不用回头翻 spec（改 spec 不重渲是常事，产物记的才是渲的那一版）。
        "layout": spec.get("layout") or "full",
        "segments_seconds": round(sum(s.length for s in segments), 3),
        **({"topbar_by_source": spec["topbar_by_source"]}
           if "topbar_by_source" in spec else {}),
        "topbar": ({"line1": topbar[0], "line2": topbar[1],
                    "start": round(cover_secs, 3),
                    "end": round(cover_secs + sum(s.length for s in segments), 3)}
                   if topbar else None),
        "film_seconds": round(probe_duration(final), 3),
        "narration_voice": voice,
        "narration_rate": rate,
        # **哪条路配的音要记进产物**，不能靠「工作流当时配没配 key」去推。
        # `tts_one` 是「Azure 可用就整条片子都走 Azure」，所以同一份 spec、
        # 同一个 voice 名字，在配了 key 之前和之后合出来的**不是同一条音轨**——
        # 而 `narration_voice` 两边一模一样，光看它分不出来。解说片那条线早有
        # `check_explainer_voice.py` 读产物里的 `narration.json` 而不是从工作流
        # 参数推（CLAUDE.md：查产物，不查信号），这条线一直漏着。
        "narration_backend": "azure" if azure_tts.available() else "edge-tts",
        "narration_seconds": {str(i): round(v, 3)
                              for i, v in sorted(spoken_of.items())},
        # 认人／睁眼（封面抽帧硬拦、分段画面只报；模型不可用记 unavailable）
        "face_checks": _face_checks_record(face_segments),
    }, ensure_ascii=False, indent=2), encoding="utf-8")
    print(f"成片 {final}（{probe_duration(final):.1f}s，"
          f"{final.stat().st_size / 1e6:.1f} MB）")
    # **有 `stats` 就必须渲出数据统计对照图，渲不出来要出声，不能悄悄跳过。**
    # `stats` 是显式认领（和 `mixed_fps`/`silent_source` 同一个形状）——
    # 写了这个字段就是在说「这条片子要配一张数据图」，渲失败了应该让整趟
    # render 红，而不是把它当成一个可有可无的附加品悄悄吞掉。没写 `stats`
    # 的旧 spec（发布规矩定下来之前的那些）完全不受影响，一行代码都不跑。
    # 剪进片子的那条路已经在切段之前渲过同一张图（`_materialize_stat_card`），
    # 这里不再渲第二遍——两次渲的是同一份 spec，逐字节相同，白花一次 Chromium。
    if spec.get("stats") and not stat_card_in_film(spec):
        with stage("数据统计对照图"):
            sys.path.insert(0, str(Path(__file__).resolve().parent))
            import render_stat_card  # noqa: PLC0415
            import stat_card_omission_gate  # noqa: PLC0415

            if stat_card_omission_gate.omitted(spec):
                # 整张统计卡的单片省略（所有者逐片批准，登记在
                # stat_card_omission_gate）：本片没有可核实的全场统计
                # 来源，整卡不生成，成片照常交付；不许拿零值补假图。
                print("[数据统计图] 本片已登记整张统计卡省略，跳过生成")
            else:
                render_stat_card.render(spec, outdir / STAT_CARD_NAME)
    report_timings()
    return final


def masked_board_patch(x0: int, y0: int, x1: int, y1: int, mask: str,
                       bw: int, sh: int) -> str:
    """逐帧蒙版回贴比分板的那一截滤镜图：`[wb]` 进，`[b]` 出（`bw`×`sh`）。

    ⚠️ **蒙版先缩成裁框的宽高再 `alphamerge`。** `alphamerge` 要求两路尺寸逐像素相同，
    而蒙版是各家 `*_scoreboard.py` 另外编码的一条视频，宽高不一定和 `crop` 出来的
    那块一样（偶数对齐、标定框和 spec 框差一行）：safiullin-bu-hangzhou-2026-qf
    424×108 对 424×109，ffmpeg 当场拒掉（run 36323549463，白烧 2.7 分钟）。
    蒙版是 0/255 的硬边，缩一行用 `neighbor` 不产生半透明的毛边。
    判据 `tests/test_small_gates.py::test_蒙版和裁框差一行也能alphamerge`（真跑 ffmpeg）。
    """
    w, h = x1 - x0, y1 - y0
    # Tight measured bounds can be odd. Cropping a YUV420 frame first silently
    # rounds its origin/size to the chroma grid, losing a graphic edge and making
    # the alpha plane a different size. RGB first preserves the native pixels.
    return (f"[wb]format=rgb24,crop={w}:{h}:{x0}:{y0}:exact=1[bc];"
            f"movie='{_escape(Path(mask))}':dec_threads=1,format=gray,"
            f"scale={w}:{h}:flags=neighbor[mask];"
            f"[bc][mask]alphamerge,scale={bw}:{sh}:flags=lanczos[b];")


def _escape(path: Path) -> str:
    return str(path).replace("\\", "/").replace(":", r"\:").replace("'", r"\'")


def _ass_timestamp(seconds: float) -> str:
    """ASS 的 H:MM:SS.cc 时间格式。"""
    seconds = max(0.0, float(seconds))
    hours = int(seconds // 3600)
    minutes = int(seconds % 3600 // 60)
    return f"{hours}:{minutes:02d}:{seconds % 60:05.2f}"


# 「全称断言」：一个反例就能推翻的那种话。**它不能从「我查到的那几场」推**，
# 只能从一份**能穷举的表**里读，而且要按断言本身的粒度逐行核。
#
# ⚠️ 这条闸是 2026-08-07 一次真实事故换来的：`chwalinska-gibson` 说她
# 「硬地巡回赛正赛零胜」，读者在小红书评论区当场指出来，账号所有者公开更正并道歉。
# 真实记录是**至少三胜**（2026-02 克鲁日那波卡正赛连胜博格丹和 7 号种子达尼洛维奇、
# 2024-10 梅里达正赛胜马里诺），其中两场还落在片子自己划的「2025-01 至今」窗口里。
# 错法很具体：拿「场地＋级别」的**合计数**（6 胜 4 负）去支撑一个**轮次**层面的断言
# （「那 6 场全部是资格赛」）——合计数天生分不出 Q1/Q2 和 R32/R16，
# **而轮次那一列就在同一张逐场表里**。不是查不到，是没往下看一层。
#
# ⚠️ **判据宁可窄，不可宽**：只认「零/没有/唯一/史上第一」这一族，
# 不认「他这一场打得最好」这类主观话——那种机械挡不住（CLAUDE.md 记过几次）。
#
# ⚠️ 2026-09-27 词表和认领口径挪进了 `tools/absolute_claims.py`（三条线共用一处；
# 解说片那条线原来一道闸都没有），同时收进了「生涯动词 ＋ 同一个数说两遍」的
# 计数式——`wawrinka-wildcard`「一共只进过三次大满贯决赛，三次全部拿下」那一类。
# 量法和为什么没按词放宽，见那个模块的 docstring。
from absolute_claims import (  # noqa: E402
    REEL_COUNT_LEGACY,
    is_count_phrase as _is_count_phrase,
    problem_text as _absolute_claim_problem_text,
    unsourced as _unsourced_claims,
)

# 出事之前就发出去的那些。**只许减不许加**，底下的判据会自检：名字要真的存在、
# 而且真的还带着那种断言——写错一个名字，豁免就成了一盏恒真的绿灯。
# ⚠️ **豁免的是「不用补出处」，不是「那句话是对的」。**
_LEGACY_UNSOURCED_CLAIMS = frozenset({
    "chwalinska-gibson",   # ⚠️ 就是出事的那条；成片改不掉，xhs 已更正
    "eala-pegula", "eala-pegula-final", "wang-samsonova",
    "zhang-putintseva",
})


def spec_outward_text(spec: dict) -> list[str]:
    """会发到读者眼前的那些字段。注解（`_` 开头）不算——它们是写给下一个人的。"""
    cover = spec.get("cover") or {}
    push = spec.get("push") or {}
    out = [str(cover.get("hook", "")), str(cover.get("narration", "")),
           str(push.get("summary", "")), str(push.get("lead", ""))]
    for seg in spec.get("segments", []) or []:
        out += [str(seg.get("narration", "")), str(seg.get("quote", ""))]
    return [t for t in out if t]


def _absolute_claims_need_a_source(spec: dict) -> None:
    """写了全称断言，就必须在 `_claims` 里认领**两个独立源**的穷举出处。

    认领这一步把「查过整张表」和「看了几场就下结论」分开——和 `mixed_fps` /
    `silent_source` / `rank: null` 是同一个形状。

    ⚠️ **要两个源，不是一个。** 账号所有者 2026-08-07：「你的信息要准确无误，
    最好经过多个信息源交叉验证过」。赫瓦林斯卡那次单看 tennisabstract 的
    「场地＋级别」汇总就下了结论；而**维基那一页直接引着 WTA 官方标题
    「Polish qualifier Chwalinska beats Marino for first hard-court win」**——
    第二个源一句话就能推翻「零胜」，只是当时没去看。
    """
    slug = str(spec.get("slug", "")).strip()
    if slug in _LEGACY_UNSOURCED_CLAIMS:
        return
    missing = _unsourced_claims(spec_outward_text(spec), spec.get("_claims"),
                                count_form=slug not in REEL_COUNT_LEGACY)
    # ⚠️ 自动产的 spec：**计数式那一档只报不拦**，词表那一档照旧硬。
    # 模型写不了 `_claims`（它没有两个源可引），计数式做成硬的，promote 就会把一条
    # 写着「三次交手，三次都赢」的草稿静静跳过——自动链卡成「今天没有候选」，
    # 和 `_narration_craft` / 时效那两道闸同一个理由。词表那一档（零胜／史上第一）
    # 是出过事、而且存量里扫得干净的那一族，不跟着松。
    if (spec.get("_production") or {}).get("status") == "ready_for_render":
        counted = [(p, n) for p, n in missing if _is_count_phrase(p)]
        for phrase, hosts in counted:
            print(f"[全称断言] 自动 spec，计数式只报不拦：{phrase}（现在只有 {hosts} 个源）")
        missing = [(p, n) for p, n in missing if not _is_count_phrase(p)]
    if missing:
        raise ReelError(_absolute_claim_problem_text(missing, "spec 的 `_claims`"))


def _third_party_sources(urls: dict[str, str]) -> dict[str, str]:
    """这条 spec 里**要从别人的服务器下回来**的那几条源片。

    判据是 `http(s)://`——也就是「这段画面是别人拍的、别人在托管」。今天
    90 条源无一例外（74 条 youtube.com、9 条 youtu.be、4 条 Brightcove、
    2 条谷歌网盘、1 条 sky.it），所以这个函数**今天对每一条 spec 都非空**，
    那正是它存在的意义：整改合同没有一条 spec 绕得过去。

    ⚠️ 留着这层过滤不是为了给谁留后门。**要绕开这份合同只有一条路——
    真的不用别人的素材**（自拍、自制画面、有授权的本地资产），那时它自然
    落不进这个字典。写成「反正恒真」的常量就少了这条出路，而那条出路正是
    合同想鼓励的方向。

    ⚠️ **只吃 `urls`，不收 `spec`。** 第一版多带了一个从头到尾没被读过的
    `spec` 形参——而这次改动的另一半正是在拦「写了却没人读」的死键
    （`_reject_dead_voice_keys`）。同一个提交里自己留一个死参数，
    下一个人只会以为它有用途。
    """
    return {key: value for key, value in urls.items()
            if str(value).strip().lower().startswith(("http://", "https://"))}


# 「整改合同改绑素材构成」之前就已经出片的那些。**只许减不许加**，而且这句话
# 在 `tests/test_reel_editorial_contract.py` 里是**判据不是注释**：除了「名字
# 真的是一条 spec」「真的还没有 `editorial`」，还要求这条片子**在封口日之前
# 就渲过了**（产物路径里的日期，`git ls-files` 读得到，稀疏检出和浅克隆都不
# 影响它）。前两条一个新写的 spec 全都满足——只有第三条堵得住「不补合同、
# 改挂豁免」这条捷径。写错一个名字，豁免就成了一盏恒真的绿灯。
#
# 为什么要分两半（仓库惯例，见 `tests/test_reel_editorial.py` 顶上那段）：
# 这不是排版，是记账。
#
# 已经推过微信，收不回来了——**补一份合同也拦不住那次已经发生的发布**，
# 事后补写只是给一条已发的片子贴一张漂亮的表格。所以这半是永久的。
# 归到这半的凭据（2026-08-14 逐条查的，三选一）：
#   ① 仓库里有 `output/*/reel/<slug>/pushed.json`（自动推送那条路留下的标记）
#   ② main 上有 `reel: push <slug>` / `reel: <slug> 已自动推送` 那一笔
#   ③ 已经躺在 `_LEGACY_NO_TOPBAR` 里（那张表的注释白纸黑字写着「已经发出去的」），
#      或者 CLAUDE.md 点名列进过「已发的成片」（hewitt-washington 在那张音画
#      时长表里）
_EDITORIAL_LEGACY_已推送 = frozenset({
    # ③ 顶栏成为硬要求之前发出去的「赛场之上」，和 `_LEGACY_NO_TOPBAR` 同一批
    "chwalinska-gibson", "eala-fernandez", "eala-osaka", "eala-pegula-final",
    "eala-svitolina", "eala-zheng", "fritz-jodar-final", "gea-shapovalov",
    "medvedev-zandschulp", "nishikori-shang", "noskova-mcnally",
    "potapova-venus", "rybakina-kasatkina", "shang-rublev", "shang-vallejo",
    "tirante-fritz", "wang-kasatkina", "wang-pareja", "wang-samsonova",
    "wong-brooksby", "wong-gea", "wong-lehecka", "zhang-ostapenko",
    "zhang-putintseva", "zhang-sabalenka", "zverev-griekspoor",
    # ③ CLAUDE.md「量九条已发的成片」那张表里点名的「网球有故事」
    "hewitt-washington",
    # ①② 「网球有故事」和「开球之前」——正是这次改绑要盖住的那几条
    "cincinnati-story",       # ① pushed.json ＋ ② 已自动推送
    "eala-pegula",            # ① pushed.json ＋ ② 已自动推送
    "eala-story",             # ② reel: push eala-story
    "lina-cincinnati-2012",   # ① pushed.json ＋ ② 已自动推送
    "zheng-lanlana",          # ① pushed.json ＋ ② 已自动推送
})

# ⏰ **仓库里找不到推送凭据的那几条。** `editorial` 一个像素都不进画面
# （全文件只有这道闸读它），所以补一份合同**连重渲都不用**，改完把名字从这儿
# 删掉就行——自检会在你补完之后提醒你删。
#
# ⚠️ **「找不到凭据」不等于「一定没推过」**：`pushed.json` 是 2026-08-02
# 自动推送上线之后才有的，更早的手动推送只在日志里留过流水号。真查出来推过了，
# 就把名字挪到上面那半，**别去重渲一条已发的片子**。
_EDITORIAL_LEGACY_还没推送 = frozenset({
    "eala-washington-story",  # 08-11 渲的「网球有故事」，push.auto 开着但没有标记
    "jodar-fritz",            # 08-02 渲的「开球之前」，四趟 render 都没有 push 那一笔
})

_EDITORIAL_LEGACY = _EDITORIAL_LEGACY_已推送 | _EDITORIAL_LEGACY_还没推送


def _editorial_contract_required(
    spec: dict, urls: dict[str, str], topbar: tuple[str, str] | None,
) -> bool:
    """这条 spec 要不要填 `editorial` 合同。

    ⚠️ **2026-08-14：判据从「栏目名」改绑到「素材构成」。**

    在这之前是 `required=topbar is not None`，而 `topbar` 只在
    `cover.eyebrow == "赛场之上"` 时强制——于是**把台头改成「网球有故事」，
    整份合同（question / thesis / beats / human_context）就整条豁免掉了**。
    而豁免掉的恰恰是素材构成最像二次创作的那几条（2026-08-14 扫的）：

        lina-cincinnati-2012    7 条第三方源片   0 条自有画面   ❌ 没合同
        eala-story              5 条                          ❌
        eala-washington-story   5 条                          ❌
        cincinnati-story        3 条                          ❌
        08-08 之后的「赛场之上」 1 条                          ✅ 33/59

    **来路**：这个号 2026-08-06 被视频号判过「二次创作信息增量不足」，这份
    合同就是为那次整改建的。**那个风险跟着素材构成走，不跟着台头上印的那
    四个字走**——平台看的是「你用了谁的画面、加了多少自己的东西」，它不读
    `cover.eyebrow`。栏目是对读者的承诺，不是对平台的申报。

    所以现在：**`sources` 里有第三方源片就要有合同，与栏目无关。**
    这条绕不过去——要绕只能真的不用别人的素材（见 `_third_party_sources`）。

    ⚠️ **`topbar` 那一项没有撤，是 `or` 上去的**：它管的是另一件事（顶栏印
    赛事轮次比分），而且这么写只会**加宽**、绝不会放过原来拦得住的任何一条。
    """
    if topbar is not None:
        return True
    if not _third_party_sources(urls):
        return False
    return str(spec.get("slug", "")).strip() not in _EDITORIAL_LEGACY


def _validate_editorial_contract(spec: dict, *, required: bool = False) -> None:
    """校验这条片子是否认领了「原创复盘」的内容合同。

    这不是用字段证明一条片子一定原创，也不承诺平台流量；它只把最容易被
    忘掉的编辑前置工作变成渲染前就会失败的结构：一个复盘问题、一条中心
    论点，以及至少三个按比赛走势排列的证据节点。

    **谁必须填，见 `_editorial_contract_required`**——判据是「用没用别人的
    素材」，不是「台头印的是哪个栏目」。
    """
    raw = spec.get("editorial")
    if raw is None:
        if required:
            raise ReelError(
                "这条片子的画面全部来自别人的源片，必须填 editorial 合同："
                "mode、question、thesis、beats、human_context。\n"
                "⚠️ **这条不看栏目**：把台头从「赛场之上」改成「网球有故事」"
                "绕不过去——2026-08-06 那次「二次创作信息增量不足」的风险跟着"
                "**素材构成**走，平台不读 `cover.eyebrow`。\n"
                "真正的出路只有一条：**用自己的画面**（那时 `sources` 里就没有"
                "第三方源片了）。\n"
                "字段说明见 docs/columns.md「『赛场之上』的整改内容合同」那节。")
        return
    if not isinstance(raw, dict):
        raise ReelError("spec.editorial 必须是对象")
    mode = str(raw.get("mode", "")).strip()
    question = str(raw.get("question", "")).strip()
    thesis = str(raw.get("thesis", "")).strip()
    beats = raw.get("beats")
    if mode != "match_review":
        raise ReelError("spec.editorial.mode 必须是 match_review")
    if not question or ("?" not in question and "？" not in question):
        raise ReelError("spec.editorial.question 必须是一个明确的问题")
    if not thesis:
        raise ReelError("spec.editorial.thesis 不能为空")
    if not isinstance(beats, list) or len(beats) < 3:
        raise ReelError("spec.editorial.beats 至少要有三个走势/转折节点")
    if any(not isinstance(item, str) or not item.strip() for item in beats):
        raise ReelError("spec.editorial.beats 必须是非空文字列表")
    chapters = raw.get("chapters")
    if chapters is not None:
        # 章节卡标题（review 路线 ⑤）：可选；写了就得是短标题列表——它会烧成
        # 整屏大字，render_title_card 两行装不下就在切段那一刻红，这儿提前拦。
        from render_title_card import MAX_CHARS as _TITLE_MAX  # noqa: PLC0415
        if not isinstance(chapters, list) or not chapters:
            raise ReelError("spec.editorial.chapters 写了就要是非空列表（章节标题）")
        if any(not isinstance(item, str) or not item.strip() for item in chapters):
            raise ReelError("spec.editorial.chapters 必须是非空文字列表")
        long = [c for c in chapters if len(c.strip()) > _TITLE_MAX]
        if long:
            raise ReelError(f"spec.editorial.chapters 每条最多 {_TITLE_MAX} 字（整屏大字），"
                            f"超了：{long}")
    context = raw.get("human_context")
    if required and context is None:
        raise ReelError(
            "用了别人素材的片子还要填 editorial.human_context："
            "本场切口、事实和来源——这一栏才是「我们自己加了什么」")
    if context is None:
        return
    if not isinstance(context, dict):
        raise ReelError("spec.editorial.human_context 必须是对象")
    angle = str(context.get("angle", "")).strip()
    facts = context.get("facts")
    sources = context.get("sources")
    if not angle:
        raise ReelError("spec.editorial.human_context.angle 不能为空")
    if not isinstance(facts, list) or not facts:
        raise ReelError(
            "spec.editorial.human_context.facts 至少要有一条本场事实")
    if any(not isinstance(item, str) or not item.strip() for item in facts):
        raise ReelError(
            "spec.editorial.human_context.facts 必须是非空文字列表")
    if not isinstance(sources, list) or not sources:
        raise ReelError(
            "spec.editorial.human_context.sources 至少要有一个来源")
    if any(not isinstance(item, str) or not item.strip()
           for item in sources):
        raise ReelError(
            "spec.editorial.human_context.sources 必须是非空文字列表")
    if any(not item.strip().startswith(("http://", "https://"))
           for item in sources):
        raise ReelError(
            "spec.editorial.human_context.sources 必须是 HTTP(S) 链接")


def _expected_topbar_score_line(spec: dict) -> str | None:
    """从封面结构推导顶栏比分行，防止手写第二份赛果后漂移。"""
    cover = spec.get("cover")
    if not isinstance(cover, dict):
        return None
    winner = str(cover.get("winner", "")).strip()
    result = str(cover.get("result", "")).strip()
    matchup = cover.get("matchup")
    if not winner or not result or not isinstance(matchup, list):
        return None
    names = [
        str(item.get("name", "")).strip()
        for item in matchup
        if isinstance(item, dict) and str(item.get("name", "")).strip()
    ]
    if len(names) != 2:
        return None
    if winner not in names:
        raise ReelError("cover.winner 不在 cover.matchup 的两位球员中")
    losers = [name for name in names if name != winner]
    if len(losers) != 1:
        raise ReelError("cover.matchup 必须包含两位不同球员，才能生成顶栏比分行")
    loser = losers[0]
    return f"{winner} {result} {loser}"


# 「赛场之上」里**发在顶栏成为硬要求之前**的那些片子。只许减不许加，
# 底下 `test_赛场之上的比赛画面必须带比赛信息顶栏` 会自检：名字必须真的存在、
# 而且真的还没有 topbar——写错一个名字，豁免就成了一盏恒真的绿灯。
# ⚠️ **已发的片子不为版式重渲**（微信那条消息收不回来），所以它们留在这儿。
_LEGACY_NO_TOPBAR = frozenset({
    "chwalinska-gibson", "eala-fernandez", "eala-osaka", "eala-pegula-final",
    "eala-svitolina", "eala-zheng", "fritz-jodar-final", "gea-shapovalov",
    "medvedev-zandschulp", "nishikori-shang", "noskova-mcnally",
    "potapova-venus", "rybakina-kasatkina", "shang-rublev", "shang-vallejo",
    "tirante-fritz", "wang-kasatkina", "wang-pareja", "wang-samsonova",
    "wong-brooksby", "wong-gea", "wong-lehecka", "zhang-ostapenko",
    "zhang-putintseva", "zhang-sabalenka", "zverev-griekspoor",
})


def _topbar_lines(spec: dict) -> tuple[str, str] | None:
    """取顶栏的两行，并把空行/隐式折行在渲染前拦住。

    ⚠️ **「赛场之上」必须有顶栏。** 账号所有者 2026-08-07：「比赛视频里顶部
    要加上比赛信息啊」。在这之前 `topbar` 是**可选**的——忘了写就静静地渲出
    一条没有顶栏的片子，没有任何东西出声（32 条 spec 里只有 2 条带顶栏，
    而机器早就建好了）。又一次「兜底出事的时候不吭声」，所以改成缺了就报错。

    豁免只给 `_LEGACY_NO_TOPBAR` 里那些**已经发出去的**片子：已发的不为版式
    重渲，而那张表有自检，写错名字会红。
    """
    from reel_facts import (bare_tiebreak_problem, decider_tiebreak_problem,
                            result_direction_problem, verified_result_problem)
    from versus_poster import cover_style_problems  # noqa: PLC0415

    # 封面两道「新 spec 才拦」的闸（场地名统一英文 / 重点词不许整行，2026-09-27
    # 评审 Q13 / R6）——放在这儿是因为这是 `validate_spec` 第一道、每条 spec 都
    # 走（有没有顶栏都走），`--dry-run` 就报。判据和豁免表在 `versus_poster`。
    auto_spec = (spec.get("_production") or {}).get("status") == "ready_for_render"
    for problem in cover_style_problems(spec):
        if auto_spec:
            print(f"[封面] ⚠️ {problem}")
        else:
            raise ReelError(problem)

    verified_problem = verified_result_problem(spec)
    if verified_problem:
        raise ReelError(verified_problem)
    # ⚠️ 上面那道闸只在 _match.status == result_verified 时才咬——手写/半手写
    # spec 的 _match 全空就整套跳过，medvedev-damm 的反向比分正是这么发出去的。
    # 这一道不依赖 _match，只读 cover 自己（判据和零误伤扫描见函数 docstring）。
    direction_problem = result_direction_problem(spec)
    if direction_problem:
        raise ReelError(direction_problem)
    # 抢七盘必须带小分（账号所有者 2026-08-31，判据见函数 docstring）。
    # 已发的 9 条裸 7-6 挂在 reel_facts.LEGACY_BARE_TIEBREAK（闸自己豁免——
    # 全库 validate 类测试会走到这儿，豁免只放 tests 会让已发 spec 常年红）；
    # 从表里删掉哪条，重渲它就必须把小分补对。
    tb_problem = bare_tiebreak_problem(spec)
    if tb_problem:
        raise ReelError(tb_problem)
    # 大满贯的决胜盘是抢 10 分（账号所有者 2026-09-01，男女一样）。⚠️ 这道闸
    # 不能并进上面 verified_result_problem 里那个「合法抢七」的判据——那一条
    # 只在 _match.status == result_verified 时才咬，而这个错在任何 _match 里
    # 都记得下；而且它渲出来逐字节相同（注脚是输家的分），只有这儿看得见。
    decider_tb = decider_tiebreak_problem(spec)
    if decider_tb:
        raise ReelError(decider_tb)
    raw = spec.get("topbar")
    if raw is None:
        column = str((spec.get("cover") or {}).get("eyebrow", "")).strip()
        slug = str(spec.get("slug", "")).strip()
        if column == "赛场之上" and slug not in _LEGACY_NO_TOPBAR:
            raise ReelError(
                "「赛场之上」的比赛画面必须带比赛信息顶栏，spec.topbar 不能省：\n"
                '  "topbar": {"line1": "<年份> <巡回赛><级别> <城市>站 <轮次>", "line2": "<赢家> <比分> <对手>"}\n'
                # line1 的顺序（年份在最前）2026-08-18 跟"赛后开麦"对齐过：
                # 账号所有者拿两条线的顶栏截图对比，要求"顶部的标题改成和
                # 赛后开麦一样的文案"——那边印的是「2026 辛辛那提 WTA1000
                # 第三轮」，年份领头。2026-09-24 起格式由
                # reel_facts.tour_topline_problem 校验（「2026 ATP250 成都站 首轮」）。
                f'  例：{{"line1": "2026 WTA1000 加拿大站 第三轮", '
                f'"line2": "{_expected_topbar_score_line(spec) or "萨巴伦卡 6-3 6-4 张帅"}"}}\n'
                "line2 必须和 cover 的 winner/result/matchup 一致（不许在顶栏另写一份），"
                "而且带顶栏的新 spec 还要填 editorial 合同。")
        return None
    if not isinstance(raw, dict):
        raise ReelError("spec.topbar 必须是对象，包含 line1 和 line2")
    lines = tuple(str(raw.get(key, "")).strip() for key in ("line1", "line2"))
    if not all(lines):
        raise ReelError("spec.topbar 的 line1 / line2 都不能为空")
    if any("\n" in line or "\r" in line for line in lines):
        raise ReelError("spec.topbar 每个字段只能是一行；换行由 line1 / line2 表达")
    expected = _expected_topbar_score_line(spec)
    if expected and lines[1] != expected:
        raise ReelError(
            f"spec.topbar.line2 必须与 cover 的 winner/result/matchup 一致：{expected}")
    # 顶栏赛事行的格式：「2026 ATP250 成都站 首轮」（账号所有者 2026-09-24）。
    # 定格式之前发出去的挂在 data/legacy_topline_format.json；自动产的 spec
    # 只报不拦（那一头没人写 `_topbar_format_why`，做硬会把自动链卡住）。
    from reel_facts import legacy_topline, tour_topline_problem  # noqa: PLC0415
    column = str((spec.get("cover") or {}).get("eyebrow", "")).strip()
    slug = str(spec.get("slug", "")).strip()
    if column == "赛场之上" and slug not in legacy_topline("reels"):
        problem = tour_topline_problem(lines[0], spec.get("_topbar_format_why", ""))
        if problem:
            if (spec.get("_production") or {}).get("status") == "ready_for_render":
                print(f"[顶栏] ⚠️ {problem}")
            else:
                raise ReelError(problem)
        # 封面副标题：「ATP250 杭州站 第二轮 · A VS B」（账号所有者 2026-09-26），
        # 由顶栏这一行去掉年份再接两个名字——两处是同一句话。同样的豁免口径。
        from reel_facts import cover_topic_problem, legacy_cover_topic  # noqa: PLC0415
        if slug not in legacy_cover_topic():
            problem = cover_topic_problem(spec)
            if problem:
                if (spec.get("_production") or {}).get("status") == "ready_for_render":
                    print(f"[副标题] ⚠️ {problem}")
                else:
                    raise ReelError(problem)
    return lines  # type: ignore[return-value]


# ⭐ 2026-09-27 UI/VI 评审 WP5：顶栏的颜色一律从 `tennislive.design_tokens`
# 换算（`ass()` 管字节序——CSS 的 #RRGGBB 在 ASS 里是 &HAABBGGRR，写反过一次，
# 见下面 `TOPBAR_HEAD_HEX`）。接法是「值不变、只换出处」：三条真 spec 的
# `topbar.ass` 换前换后逐字节相同。
from tennislive.design_tokens import DARK, SCORE  # noqa: E402
from tennislive.design_tokens import ass as _ass_colour  # noqa: E402
from tennislive.design_tokens import ass_inline as _ass_inline  # noqa: E402

#: HEAD 样式（第一行赛事行）的 PrimaryColour：近白正文 `foreground`。
#:
#: ⚠️ **2026-09-27 修的一个字节序错**：样式行里原来写死 `&H00F4FBF7`——那是把
#: CSS 的 `#f4fbf7` 原样抄进了 ASS。ASS 是 `&HAABBGGRR`，于是渲出来是
#: **#f7fbf4**（R、B 各差 3/255，偏暖一丝）。和赛后开麦中文字幕那支
#: `#c3dc74`（本意 #74dcc3）是同一类错，只是这一处差得小到看不出来。现在经
#: `ass()` 换算，字节序只有那一处出处。判据 `test_顶栏颜色都从token换算`。
TOPBAR_HEAD_HEX = DARK["foreground"]
TOPBAR_HEAD_COLOUR = _ass_colour(TOPBAR_HEAD_HEX)   # "&H00F7FBF4"

#: 顶栏两行字的描边（px）。⚠️ **2026-09-27 起标题行也是 1.5**：原来 HEAD 是 0、
#: 透明顶栏靠共享的字形描边与柔影，亮色球衣和白底也要能辨认。
TOPBAR_OUTLINE_PX = topbar_style.OUTLINE

#: BODY 样式的 PrimaryColour。**一个出处**：样式行和"复位"标签都从它来——
#: 写两处必分叉，而分叉的样子是「复位之后颜色和这一行本来的颜色差一点点」，
#: 肉眼几乎看不出来。
#: ⚠️ 这支近白（#d5e2db）**不在 token 里**：评审把它列进 `muted-foreground`
#: （#cfe6d8）的待并名单，那是值变化，没并。
TOPBAR_BODY_HEX = "#d5e2db"
TOPBAR_BODY_COLOUR = _ass_colour(TOPBAR_BODY_HEX)   # "&H00DBE2D5"

#: ASS 内联颜色标签（`&HBBGGRR&`，字节序和 CSS 的 `#RRGGBB` 相反）。
#:
#: ⚠️ **2026-08-18 换了出处：不再跟比分板走，改成跟"赛后开麦"的顶栏走。**
#: 账号所有者拿两条线的顶栏截图对比之后要求"赢的人的颜色、赢一盘的颜色都
#: 改成和赛后开麦一样"。原来这个值是从 `versus_poster.py` 的 `.setwin`
#: 现抠现折算的（品牌绿 `#c6f65a`），和 `build_interview_clip.py` 的
#: `_MARK_COLOUR`（`#4adc8c`，青绿）从一开始就是两支没有共同出处的颜色——
#: 两条线各自把顶栏配色接到了自己那条线的东西上（一条接封面比分板，一条
#: 自己另起一支强调色），互相并不知道对方在用什么。这次是显式指定"以
#: 赛后开麦为准"，所以直接抄 `_MARK_COLOUR` 的值，不再从比分板折算。
#: ⚠️ **这意味着"赛场之上"的顶栏赢家色和它自己封面上的比分板赢家色
#: 从此不再是同一支绿**（封面比分板仍然是品牌绿 `#c6f65a`，没有跟着改——
#: 这次改的范围明确只是"顶栏的第二行"，封面海报不在这次的要求里）。
#: 这条分叉是**认领过的**，不是又一次"一个数写两处必分叉"：判据
#: `test_顶栏赢家色跟着赛后开麦走` 直接从 `build_interview_clip._MARK_COLOUR`
#: 里现抠，两边再分开就会当场红。
#:
#: **输盘不压暗，靠色相区分**（这条没变）：输的那个数字用这一行正文本来的
#: 颜色（`TOPBAR_BODY_COLOUR`），赢的给上面这支新绿，两者靠色相分开、
#: 不靠明暗——顶栏是直接烧进 H.264 的，比静态海报更吃"压暗读不出来"这个问题。
TOPBAR_SETWIN_ASS = _ass_inline(SCORE["win_video"])   # r"{\c&H8CDC4A&}"
TOPBAR_SETLOSE_ASS = "{\\c" + TOPBAR_BODY_COLOUR + "&}"
#: 连字符仍然压暗一档——比分板那次**只改了比分本身**，`.setdash` 没动
#: （「连字符是分隔符不是内容」）。
TOPBAR_SETDASH_ASS = "{\\c" + _ass_colour(SCORE["dash"]) + "&}"   # r"{\c&H009CA793&}"

#: ⚠️ **复位不能用 `{\r}`，尽管 CLAUDE.md 那条规矩是这么写的。**
#:
#: 那条规矩（「同一行里换字体／颜色，每一段都要先 `\r`」）的前提是这一行
#: **没有动画**。`\r` 复位的是整个样式，**连同还在跑的 `\t()` 一起清掉**——
#: 而 `pulse_at` 正是往同一行上挂 `\t()`。
#:
#: 真渲出来量过（1080×1440 黑底，`萨巴伦卡 6-3 4-6 6-4 张帅`，脉冲 115%）：
#:
#:     不上色（没有任何复位标签）   292px → 336px   +15.1%  ← 满量程，对
#:     上色 + 用 `{\r}` 复位        292px → 311px   +6.5%   ← 只有名字在动
#:
#: 也就是说 `\r` 之后的整段比分**一动不动**，还在脉冲的恰好是前面那个名字——
#: 而脉冲存在的全部理由就是让**比分**那一下被多看一眼，方向正好反了。
#: 而且它**不报错**：ASS 文本里 `\fscx115` 明明白白写着，只有量渲染出来的
#: 宽度才看得见。又一次「断言全绿不等于页面对」。
#:
#: 所以这一行只复位**它自己改过的那一项**（颜色）。CLAUDE.md 那条规矩担心的
#: 是「逐项写回去，以后加一项忘一项」——这里的护栏是
#: `test_顶栏复位不许用r否则脉冲被清掉`：它真渲两版量宽度，谁把复位换回 `\r`、
#: 或者往这一行加了第二种属性覆盖而没跟着复位，都会当场红。
TOPBAR_RESET_ASS = "{\\c" + TOPBAR_BODY_COLOUR + "&}"

#: 赢家名字的高亮。账号所有者 2026-08-15：「顶部比分栏，赢球的球员名字要高亮
#: 出来」。
#:
#: **和赢盘同一个绿，不另起一个颜色**：这一行里绿只有一个意思——「这个赢了」，
#: 名字赢的是整场，数字赢的是那一盘。多加一支色等于让读者再学一条规则。
#:
#: ⚠️ **不加粗，这是量出来的不是图省事。** 同一句挂 `{\b1}` 真渲出来，第二行
#: 墨迹宽度 294px → **293px**——差 1px，而且方向还是反的，也就是**什么都没发生**：
#: `fontsdir`（`assets/fonts`）里只有 `NotoSansSC-Bold-sub.ttf` 这个**子集**，
#: libass 既解不到完整的 Bold face 也不给合成。写上去会得到一个「看起来做了、
#: 其实没做」的高亮——而这个仓库最不缺的就是这种。真解到那个子集反而更糟：
#: 生僻字会变豆腐块。
#: ⚠️ **也不靠提亮。** `TOPBAR_SETLOSE_ASS` 上面那段已经把账算过了：顶栏是直接
#: 烧进 H.264 的，明暗差压完就读不出来，所以这一行一律**靠色相分**。
TOPBAR_WINNER_ASS = TOPBAR_SETWIN_ASS


#: 比分数字切到 `TOPBAR_SCORE_FONT` 的内联标签，和切回正文字体/字号的标签。
#: **只切字体和字号，不带颜色**——颜色仍然由 `TOPBAR_SETWIN_ASS` 等各自的
#: `\c` 标签管，两件事分开写，缺一个都能单独排查（字体不对但颜色对，
#: 或者反过来）。
#: 输掉那一盘的字重。⚠️ **和封面比分板必须是同一个数**
#: （`versus_poster.SCORE_LOSE_WEIGHT`），分叉的样子是「封面和成片里的比分
#: 粗细不一样」——两张图摆一起才看得出来。这里不 import 那个模块（`tools/`
#: 不在 `sys.path` 上，模块级 import 会挑食），改用判据钉住两边相等，
#: 和 `TOPBAR_SCORE_FONT` 跟赛后开麦那条线的做法一样。
TOPBAR_SCORE_LOSE_WEIGHT = 300
TOPBAR_SCORE_FONT_ASS = rf"{{\fn{TOPBAR_SCORE_FONT}\fs{TOPBAR_SCORE_SIZE}\fscx100}}"
#: ⚠️ 复位要**连粗体一起复位**（`\b0` 排在最前）：赢下那一盘的数字挂了 `\b1`，
#: 不关掉的话它后面的输家名字会跟着变粗，而那看起来像"输家也被高亮了"。
TOPBAR_SCORE_FONT_RESET_ASS = (
    rf"{{\b0\fn{TOPBAR_BODY_FONT}\fs{TOPBAR_BODY_SIZE}\fscx{UPRIGHT_WIDTH}}}")
#: 赢下那一盘的数字加粗——账号所有者 2026-08-29「赢的一盘的加粗」。
#:
#: ⚠️ **这是真渲量过的，不是照着 `TOPBAR_WINNER_ASS` 那段注释推的。** 那段写着
#: 「libass 既解不到完整的 Bold face 也不给合成」——**那句话对中文名成立，对数字
#: 不成立**。同一条命令（带 `fontsdir=assets/fonts`，和 `topbar_filtergraph`
#: 一样）分别量：
#:     中文名「萨巴伦卡」 常规 216px → 加粗 216px  差 0    ← 老注释说的就是这个
#:     数字「6 3 6」      常规 111px → 加粗 118px  差 +7   ← 生效
#: 所以名字那一行照旧**只靠色相**分输赢，数字这一行可以加粗。
TOPBAR_SCORE_BOLD_ASS = r"{\b1}"
#: 输掉那一盘的数字：**Light(300)**，不是常规。账号所有者 2026-08-29
#: 「输掉那一盘的分数的数字需要再细一点，和加粗的区分开」。
#: ⚠️ `\b300` 是 ASS 的「按字重挑脸」写法，libass 会拿它去 `fontsdir` 里找
#: `TL Score` 的 Light 那一档——**挑不到不报错，只是退回常规**，所以判据要
#: 真渲一帧量墨迹，别只查字符串。
TOPBAR_SCORE_LIGHT_ASS = rf"{{\b{TOPBAR_SCORE_LOSE_WEIGHT}}}"
#: 「既不粗也不细」的常规档——**连字符和抢七小分用它**。它们是分隔符和附注，
#: 不是比分本身，跟着粗或者跟着细都会被读成「这一盘是赢的/输的」。
TOPBAR_SCORE_PLAIN_ASS = r"{\b0}"
#: 抢七小分：**裸数字、印在大分的右上角**（账号所有者 2026-08-31 连着三句：
#: 「不要带()」→「小分不带括号」→「小分在大分的右上角」）。ASS 没有行内上标
#: 标签——`\fs` 小字坐在基线上是右**下**角——所以「小而高」做进了字形本身：
#: `TL Score` 里的上标码位（U+2070/00B9/00B2/00B3/2074–2079）是
#: `tools/build_fonts.py` 自己合成的（0.65 缩放、顶对齐抬升 261 单位），
#: 顶栏只要写 `⁵` 这个字符，字体自己把它摆到右上角。
#: ⚠️ **只能写合成过的那十个码位**：libass 碰到缺字会走 fontconfig 回退到
#: 随便哪支有这个码位的字体（DejaVu 就有 ⁵），不报错、只是样子悄悄换掉——
#: 判据 `test_TLScore的上标数字真的又小又高` 量的就是仓库里那三份 TTF。
#: 采访线 `build_interview_clip._SUP_DIGITS` 是同一张表（Unicode 标准映射，
#: 1/2/3 在 Latin-1 区不在 207x 区，别想当然连排）。
SUP_DIGITS = str.maketrans("0123456789", "⁰¹²³⁴⁵⁶⁷⁸⁹")


def colorize_topbar_score(line: str) -> str:
    """顶栏第二行上色：**赢家名字高亮**，每一盘比分按"赢盘绿输盘灰"上色，
    比分数字切到 `TOPBAR_SCORE_FONT`（仓库自带的 `TL Score`），赢下那一盘
    的加粗（`\\b1`）、输掉那一盘的转细（`\\b300`）。

    ⚠️ **判据和 `versus_poster._sets_html` 一样：那一盘里谁的局数大，不是
    谁赢了整场。** `line` 是 `_expected_topbar_score_line` 拼出来的
    `"{赢家} {result} {输家}"`——`result` 每一盘左边那个数永远是"赢家在
    那一盘拿到的局数"，可能小于右边（赢家那一盘输了）。按"左边是不是更大"
    上色，不是按"左边是谁"。

    只有匹配得上 `_SET_RE` 的 token（"6-3"、"7-6(5)"）才当比分上色——
    两个正则用的是同一个 `_SET_RE`，不会把人名误判成比分。**输家的名字一个
    标签都不沾地穿过去**，赢家的名字挂 `TOPBAR_WINNER_ASS`。

    ⚠️ **赢家是「开头那一串非比分 token」，不是 `split(" ")[0]`。**
    `line` 由 `_expected_topbar_score_line` 拼成 `"{赢家} {result} {输家}"`，
    而译名里真出现空格时（复姓、带点的西名）只取第一个 token 会把名字劈成
    两半——高亮半个名字比不高亮更难看，而且**不报错**。
    """
    from versus_poster import _SET_RE  # noqa: PLC0415

    tokens = line.split(" ")
    lead = 0
    while lead < len(tokens) and not _SET_RE.match(tokens[lead]):
        lead += 1
    # ⚠️ **一盘比分都没有就一个字都不高亮。** 那说明这行不是「名 比分 名」的
    # 形状（`topbar` 是可选的，spec 里也可能手写别的），而此时 `lead` 正好等于
    # token 总数——照着涂就是**把整行刷成绿的**，一句「这行不对」都不会有。
    if lead >= len(tokens):
        lead = 0

    parts = []
    if lead:
        # 整块包一次，不逐 token 包——多 token 的名字各包各的会在名字中间插进
        # 一对多余的标签，渲出来一样，但读 ASS 的人会以为那是两个人。
        parts.append(f"{TOPBAR_WINNER_ASS}{' '.join(tokens[:lead])}"
                     f"{TOPBAR_RESET_ASS}")
    for token in tokens[lead:]:
        m = _SET_RE.match(token)
        if not m:
            parts.append(token)
            continue
        left, right, tb = m.group(1), m.group(2), m.group(3)
        lwin, rwin = int(left) > int(right), int(right) > int(left)
        lcolor = TOPBAR_SETWIN_ASS if lwin else TOPBAR_SETLOSE_ASS
        rcolor = TOPBAR_SETWIN_ASS if rwin else TOPBAR_SETLOSE_ASS
        lbold = TOPBAR_SCORE_BOLD_ASS if lwin else TOPBAR_SCORE_LIGHT_ASS
        rbold = TOPBAR_SCORE_BOLD_ASS if rwin else TOPBAR_SCORE_LIGHT_ASS
        # 连字符压暗一档，和比分板的 `.setdash` 同一个理由：它是分隔符不是内容。
        # 字体切换包住整个数字块（含连字符），和赛后开麦一样把"6-4"当一个
        # 整体切字体，不是逐个数字切——连字符跟着数字走，不会露出半个 Noto。
        # ⚠️ **连字符走常规档**——它是分隔符不是内容（和 `.setdash` 压暗同一个
        # 理由）。⚠️ 2026-08-29 加了 Light 之后**两边都要显式复位**：以前左边
        # 没加粗时可以省掉这一下，现在「没加粗」变成了 `\b300`，省掉的话连字符
        # 会跟着变细。ASS 的标签是粘连的，省一次就露一次。
        piece = (f"{TOPBAR_SCORE_FONT_ASS}{lbold}{lcolor}{left}"
                 f"{TOPBAR_SCORE_PLAIN_ASS}{TOPBAR_SETDASH_ASS}-"
                 f"{rbold}{rcolor}{right}{TOPBAR_RESET_ASS}")
        if tb:
            # ⚠️ 抢七小分**走常规档**，不管这一盘是左边还是右边赢的。它是这一盘
            # 的附注，不是比分本身；标签粘连，不显式复位的话同一个数字会
            # 时粗时细——**同一个元素按谁赢了渲成两个样子**，比一直粗或一直细
            # 都糟。⚠️ 加了 Light 之后这一下也不能省。
            # ⚠️ **裸数字、右上角**（2026-08-31，见 `SUP_DIGITS` 的注释）：
            # 写的是字体里合成好的上标码位，小和高都在字形里，这儿不用再
            # 动字号或颜色——颜色跟着前面 `TOPBAR_RESET_ASS` 的正文色走，
            # 和封面比分板 `<sup>` 继承数字颜色是同一个口径。
            piece += f"{TOPBAR_SCORE_PLAIN_ASS}{tb.translate(SUP_DIGITS)}"
        piece += TOPBAR_SCORE_FONT_RESET_ASS
        parts.append(piece)
    return " ".join(parts)


#: 关键分脉冲：放大到多少、维持多久（毫秒）。**只放大不变色**——颜色已经被
#: `colorize_topbar_score` 用掉了，脉冲这一层只负责"这一刻多看一眼"。
TOPBAR_PULSE_SCALE = 115
TOPBAR_PULSE_MS = 200


def _topbar_pulse_tags(pulse_at: list[float], start: float, end: float) -> str:
    """把一串"关键分发生在第几秒"（视频绝对时间）换成贴在 BODY 行开头的
    `\\t()` 缩放动画标签。

    ASS 的 `\\t(t1,t2,tags)` 里 t1/t2 是**相对这条 Dialogue 事件自己开始时刻**
    的毫秒数，不是视频绝对时间——所以每个 `pulse_at` 先减去 `start` 再转毫秒。
    落在 `[start, end]` 之外的时刻会被跳过并不报错（转折点时间是人工标注的，
    掐得不准没必要让整条顶栏渲不出来），但**一个都没落进窗口时要出声**，
    不然「时间标错了」和「这条片子没有转折点」长得一模一样。
    """
    tags = []
    dropped = 0
    for t in pulse_at:
        rel_ms = round((t - start) * 1000)
        if rel_ms < TOPBAR_PULSE_MS or rel_ms > round((end - start) * 1000) - TOPBAR_PULSE_MS:
            dropped += 1
            continue
        up = f"\\t({rel_ms - TOPBAR_PULSE_MS},{rel_ms},\\fscx{TOPBAR_PULSE_SCALE * UPRIGHT_WIDTH / 100:g}\\fscy{TOPBAR_PULSE_SCALE})"
        down = f"\\t({rel_ms},{rel_ms + TOPBAR_PULSE_MS},\\fscx{UPRIGHT_WIDTH}\\fscy100)"
        tags.append(up + down)
    if pulse_at and dropped == len(pulse_at):
        print(f"[顶栏] ⚠️ topbar.pulse_at 给了 {len(pulse_at)} 个时刻，"
              f"全部落在比赛画面窗口 [{start:.1f}s, {end:.1f}s] 之外——"
              "多半是标错了时刻，不是这条片子没有转折点")
    return "{" + "".join(tags) + "}" if tags else ""


#: 顶栏第一行最前面那块透视球场的高度（`video/topbar_icon.py`）。账号所有者
#: 2026-09-25 定的：赛后开麦那一头是麦克风，这一头是转播机位看过去的球场，
#: 和顶栏正下方的比赛画面同一个角度。38：球场是横着的梯形（宽 1.25 倍高），
#: 比麦克风（42）矮一截，两块墨在各自那一行里看起来一样重。
TOPBAR_ICON_H = topbar_style.ICON_H


def topbar_head_with_icon(line1: str) -> str:
    """顶栏第一行：透视球场 ＋ 赛事行。颜色用赢家那支绿（一屏只留一个强调色）。

    图标和文字是**同一行里的两段**，libass 把它们当一个整体居中；图标那段
    自己以 `{\\r\\p0}` 收尾，把颜色和矢量模式复位回 HEAD 样式，不然赛事行
    跟着变绿。
    """
    colour = TOPBAR_SETWIN_ASS.strip("{}")
    return icon_ass(COURT, TOPBAR_ICON_H, colour, font_px=TOPBAR_HEAD_SIZE) + line1



def _source_topbar_lines(spec: dict) -> dict[str, tuple[str, str]] | None:
    """Validate an explicit per-source match header without changing legacy specs.

    A title run contains several opponents. The global final header remains the
    cover/result contract, while each actual match source supplies its own header.
    Every footage source must be covered exactly once; silent fallbacks would put
    the final opponent over an earlier round again. This is metadata validation,
    not a claim that a supplied evidence URL has been fact-checked by code.
    """
    if "topbar_by_source" not in spec:
        return None
    from urllib.parse import urlparse  # noqa: PLC0415
    from reel_facts import result_direction_problem, tour_topline_problem  # noqa: PLC0415
    from versus_poster import _SET_RE  # noqa: PLC0415

    mapping = spec["topbar_by_source"]
    if not isinstance(mapping, dict) or not mapping:
        raise ReelError("topbar_by_source must be a nonempty source-keyed object")
    sources = spec_sources(spec)
    primary = next(iter(sources))
    used = {str(seg.get("source", primary)) for seg in spec.get("segments", [])
            if not any(seg.get(k) for k in ("image", "title_card", "stat_card", "visual_image"))}
    unknown = set(mapping) - set(sources)
    missing, unused = used - set(mapping), set(mapping) - used
    if unknown or missing or unused:
        raise ReelError("topbar_by_source source coverage mismatch: "
                        f"unknown={sorted(unknown)}, missing={sorted(missing)}, unused={sorted(unused)}")
    fields = {"line1", "winner", "loser", "result", "source"}
    output = {}
    for key, node in mapping.items():
        if not isinstance(node, dict) or fields - set(node):
            raise ReelError(f"topbar_by_source.{key} requires line1/winner/loser/result/source")
        if any(k not in fields and not k.startswith("_") for k in node):
            raise ReelError(f"topbar_by_source.{key} has unknown fields; line2 is derived, not editable")
        text = {}
        for name in fields:
            value = node[name]
            if (not isinstance(value, str) or not value.strip()
                    or any(c in value for c in ("\n", "\r", "{", "}", "\\"))):
                raise ReelError(f"topbar_by_source.{key}.{name} must be one plain nonempty line")
            text[name] = value.strip()
        if any(re.search(r"unknown|tbd|待定|未知|\?", text[k], re.I) for k in ("winner", "loser")):
            raise ReelError(f"topbar_by_source.{key} requires two known player names")
        if text["winner"] == text["loser"]:
            raise ReelError(f"topbar_by_source.{key} winner and loser must differ")
        if issue := tour_topline_problem(text["line1"]):
            raise ReelError(f"topbar_by_source.{key}: {issue}")
        url = urlparse(text["source"])
        if url.scheme not in {"http", "https"} or not url.hostname:
            raise ReelError(f"topbar_by_source.{key}.source requires an HTTP(S) evidence URL")
        tokens = text["result"].split()
        retired = tokens[-1].casefold() in {"ret.", "ret", "ret'd", "退赛"}
        if retired:
            tokens = tokens[:-1]
        scores = [_SET_RE.fullmatch(token) for token in tokens]
        if not scores or not all(scores):
            raise ReelError(f"topbar_by_source.{key}.result requires winner-first set scores")
        pairs = [(int(match.group(1)), int(match.group(2))) for match in scores]
        completed = [max(a, b) >= 6 and (abs(a-b) >= 2 or {a, b} == {6, 7})
                     for a, b in pairs]
        if (not all(completed[:-1] if retired else completed)
                or (not retired and sum(a > b for a, b in pairs) <= sum(b > a for a, b in pairs))):
            raise ReelError(f"topbar_by_source.{key}.result is not a completed winner-first match")
        if issue := result_direction_problem({"cover": text}):
            raise ReelError(f"topbar_by_source.{key}: {issue}")
        output[key] = (text["line1"], f'{text["winner"]} {text["result"]} {text["loser"]}')
    return output


def write_segment_topbar_ass(spec: dict, segments: list[Segment], start: float,
                             path: Path, *, default_lines: tuple[str, str],
                             pulse_at: list[float] | None = None) -> Path:
    """Reuse the native ASS styling, limited to each source's real film interval.

    顶栏只挂在比赛画面上：章节卡、数据卡这类整屏卡（`image` / `full_canvas` /
    `visual_image` 段）一律不画——账号所有者 2026-10-28 看过 A/B/C/D 四版
    （现状 / 卡上不显示 / 整块下移 / 只留比分行）后问「是否在这种画面就不显示」，
    卡自己有小标题和比分，顶栏压在卡顶彩条上又挤又重复。和卡相邻的那一头淡入淡出
    `TOPBAR_CARD_FADE_MS`，不硬切。没有卡的片子仍然逐字节等于原来的单条顶栏。
    """
    mapping = _source_topbar_lines(spec)
    end = start + sum(seg.length for seg in segments)

    def is_card(seg: Segment) -> bool:
        return bool(seg.image or seg.full_canvas or seg.visual_image)

    if mapping is None and not any(is_card(s) for s in segments):
        return write_topbar_ass(default_lines, start, end, path, pulse_at=pulse_at)
    # 连续、同一组台头的比赛段并成一段（没有 map 时整片同一组），卡把它切开。
    runs: list[list] = []   # [lines, 起, 止, 前面是卡, 后面是卡]
    cursor, prev_card = start, False
    for seg in segments:
        until = cursor + seg.length
        if is_card(seg):
            if runs and runs[-1][2] == cursor:
                runs[-1][4] = True
            prev_card = True
        else:
            lines = default_lines if mapping is None else mapping[seg.source]
            if runs and runs[-1][2] == cursor and runs[-1][0] == lines and not prev_card:
                runs[-1][2] = until
            else:
                runs.append([lines, cursor, until, prev_card, False])
            prev_card = False
        cursor = until
    if not runs:
        raise ReelError("topbar has no actual footage windows")
    prefix, events = None, []
    for lines, a, b, card_before, card_after in runs:
        points = [t for t in pulse_at or [] if a <= t <= b]
        write_topbar_ass(lines, a, b, path, pulse_at=points)
        text = path.read_text(encoding="utf-8")
        prefix = prefix or text.split("Dialogue:", 1)[0]
        fade = (rf"{{\fad({TOPBAR_CARD_FADE_MS if card_before else 0},"
                rf"{TOPBAR_CARD_FADE_MS if card_after else 0})}}")
        for line in text.splitlines():
            if line.startswith("Dialogue:"):
                head, body = line.split(",,0,0,0,,", 1)
                events.append(head + ",,0,0,0,," + (fade if card_before or card_after else "") + body)
    path.write_text(prefix + "\n".join(events) + "\n", encoding="utf-8")
    return path


#: 顶栏在比赛画面和整屏卡交界处的淡入淡出（毫秒）。接缝溶解是
#: `MOTION["video_dissolve_s"]`（0.5s），顶栏在它的前半程里淡掉，不和卡叠在一起。
TOPBAR_CARD_FADE_MS = 250


def write_topbar_ass(lines: tuple[str, str], start: float, end: float,
                     path: Path, pulse_at: list[float] | None = None) -> Path:
    """写比赛画面专用顶栏：第一行标题体，第二行正常中文体（比分逐盘上色）。

    `pulse_at`：关键分时刻（视频绝对秒数），比分行会在这几个时刻短暂放大再
    弹回——账号所有者要"持续引爆的爆点"，topbar 是全片曝光最长却最哑的元素，
    这是成本最低的一种"让它动起来"。**可选**，不给就是原来的样子。
    """
    if end <= start:
        raise ReelError(f"顶栏结束时间 {end:.2f}s 不晚于开始时间 {start:.2f}s")
    pulse_tags = _topbar_pulse_tags(pulse_at, start, end) if pulse_at else ""
    body_text = pulse_tags + colorize_topbar_score(lines[1])
    head_text = topbar_head_with_icon(lines[0])
    # Explicit anchors prevent libass collision avoidance from pushing the
    # second line down when the halo expands the first line's layout box.
    head_text = rf"{{\an8\pos({VIDEO_W // 2},{TOPBAR_HEAD_TOP})}}" + head_text
    body_text = rf"{{\an8\pos({VIDEO_W // 2},{TOPBAR_BODY_TOP})}}" + body_text
    events = (topbar_style.ass_events(_ass_timestamp(start), _ass_timestamp(end), "HEAD", head_text)
              + topbar_style.ass_events(_ass_timestamp(start), _ass_timestamp(end), "BODY", body_text))
    body = f"""[Script Info]
ScriptType: v4.00+
PlayResX: {VIDEO_W}
PlayResY: {VIDEO_H}
WrapStyle: 2
ScaledBorderAndShadow: yes

[V4+ Styles]
Format: Name, Fontname, Fontsize, PrimaryColour, OutlineColour, BackColour, Bold, Italic, Underline, StrikeOut, ScaleX, ScaleY, Spacing, Angle, BorderStyle, Outline, Shadow, Alignment, MarginL, MarginR, MarginV, Encoding
Style: HEAD,{TOPBAR_HEAD_FONT},{TOPBAR_HEAD_SIZE},{TOPBAR_HEAD_COLOUR},&H00000000,&H00000000,0,0,0,0,100,100,1,0,1,{TOPBAR_OUTLINE_PX},{topbar_style.SHADOW},8,{TOPBAR_MARGIN_H},{TOPBAR_MARGIN_H},{TOPBAR_HEAD_TOP},1
Style: BODY,{TOPBAR_BODY_FONT},{TOPBAR_BODY_SIZE},{TOPBAR_BODY_COLOUR},&H00000000,&H00000000,0,0,0,0,{UPRIGHT_WIDTH},100,0,0,1,{TOPBAR_OUTLINE_PX},{topbar_style.SHADOW},8,{TOPBAR_MARGIN_H},{TOPBAR_MARGIN_H},{TOPBAR_BODY_TOP},1

[Events]
Format: Layer, Start, End, Style, Name, MarginL, MarginR, MarginV, Effect, Text
{chr(10).join(events)}
"""
    path.write_text(body, encoding="utf-8")
    return path


BAND_FOOT_LABEL = "网球时差 · 赛场之上"

#: `cover.eyebrow` 空着时按哪个栏目算——和 `build_cover`、render 那两处
#: `or "赛场之上"` 是同一个缺省。
# 默认走 solo 封面的栏目——**非 solo 要写 `cover._layout_why` 认领**（只剩「网球有故事」；
# 「赛场之上」2026-09-24 起认领不放行，见 `taste_gates_extra.solo_layout_problem`）。
# 「赛场之上」2026-08-04 翻成 solo 默认；「网球有故事」2026-09-06 放开 cutout
# 之后同样落在这一档（账号所有者：郑钦文与斯瓦泰克那条「封面可以用两人 h2h
# 方式」——那个栏目讲的不一定是一个人，交手史的主体本来就是两个）。
# ⚠️ 「开球之前」不在这儿：它的版式表里根本没有 solo（讲的就是一场对决），
# 拿它去要认领是误伤。
# ⚠️ 这份名单和 tests/test_match_reel.py 的 `_COLUMNS` 是**同一件事的两处**
# （那儿扫存量 spec，这儿拦新写的），判据
# test_默认走solo的栏目名单两处要对得上 钉着它们不许分叉。
SOLO_DEFAULT_COLUMNS = ("赛场之上", "网球有故事")

DEFAULT_COLUMN = "赛场之上"

# 哪几个栏目不画左上角那块常驻角标，**名单在 `video/watermark.py`**
# （`WATERMARK_OFF_COLUMNS`）——同一条规矩管着这条线和赛后开麦那条，写两处
# 必分叉，而分叉的样子是**其中一条线又把角标画回来了**，不报错。来路、拿掉
# 整块的理由、以及「正片区间还剩不剩品牌标识」那个代价，全写在那个常量上面。


def wants_watermark(column: str) -> bool:
    """这个栏目画不画左上角的常驻角标。见 `WATERMARK_OFF_COLUMNS`。

    ⚠️ 空栏目名按**「赛场之上」**算，和 `build_cover` / render 那两处
    `cover.eyebrow` 的缺省是同一个——不这样的话，直接拿 `""` 调它会得到
    「要画」，而管线里那个空值其实是赛场之上。缺省由这一层给、名单在共享
    模块，是因为**两条线的缺省栏目不是同一个**。
    """
    return _column_wants_watermark(column, default=DEFAULT_COLUMN)


#: 常驻角标的尺寸、阴影和几何**只有一处出处**（`video/watermark.py`）——
#: 赛后开麦那条线也从那儿拿。在这儿再抄一份的样子是「同一个账号出去的片子
#: logo 一大一小」，而且不报错。这儿只负责**这条线的版式**：顶部被占掉多高。
def watermark_xy(*, has_topbar: bool) -> tuple[int, int]:
    """常驻角标那张 PNG 的左上角坐标。

    **纵向要让开顶部那条带**，不然角标压在顶栏的字上：
    - 带式：顶带是实色，画面从 `BAND_TOP` 才开始
    - 全出血 ＋ 顶栏：顶栏占 `TOPBAR_H`，透明底，字形描边与柔影不压暗球场
    - 全出血、没顶栏（网球有故事这类）：顶上是空的，直接贴
    """
    if LAYOUT == "band":
        top = BAND_TOP
    else:
        top = TOPBAR_H if has_topbar else 0
    return _watermark_xy(top)


def inset_top_clear_y(spec: dict) -> int:
    """顶角 inset（story_text 这类贴图）的 y 下限：常驻角标块的底 ＋ 一口气。

    栏目不画角标（`wants_watermark` 为假）→ 0，照合同的 pad 贴。画角标时按
    这条片子真实的角标几何算：`watermark_xy` 给角标落点（带式/顶栏会往下让），
    块高按有没有副标题——两行是球标居中在两行的中线上、副标题墨底在
    `TOPIC_INK_TOP_PX + TOPIC_TEXT_PX`；只有一行时块高就是球标那 52px。
    """
    cover = spec.get("cover") or {}
    column = str(cover.get("eyebrow", "")).strip() or DEFAULT_COLUMN
    if not wants_watermark(column):
        return 0
    topic = str(cover.get("topic", "")).strip()
    _wx, wy = watermark_xy(has_topbar=bool(spec.get("topbar")))
    # ⚠️ `watermark_xy` 给的是 PNG 的左上角，**阴影那一圈（SHADOW_PAD）已经减掉**
    # ——墨的顶边要把它加回来，不然算出来比真值高 `WATERMARK_SHADOW_PAD`（现在
    # 11px ＝ 阴影 3×3 ＋ 描边 2；Q11 收紧阴影之前是 18px，第一版就这么错的）。
    # 判据 test_inset_animation 那条钉的是绝对值 151（44+56+27+24），和 pad 无关。
    ink_top = wy + WATERMARK_SHADOW_PAD
    block_h = (TOPIC_INK_TOP_PX + TOPIC_TEXT_PX) if topic else BRAND_ICON_PX
    return ink_top + block_h + INSET_WATERMARK_GAP_PX


def band_foot_strip(dest: Path) -> Path:
    """PIL 渲带式品牌脚注条（透明底）：球标 + 「网球时差 · 赛场之上」。

    只在带式渲、只贴在比赛画面区间（挂在 topbar 滤镜图上，封面和片尾不带）。
    字体用仓库里的 NotoSansSC 子集——脚注这几个字都在子集里（量过 cmap），
    不依赖机器上装没装 fonts-noto-cjk。
    """
    from PIL import Image, ImageDraw, ImageFont  # noqa: PLC0415
    root = Path(__file__).resolve().parents[1]
    fnt = ImageFont.truetype(
        str(root / "assets" / "fonts" / "NotoSansSC-Regular-sub.ttf"),
        BAND_FOOT_PX)
    icon = Image.open(root / "assets" / "logo" / "brand" / "icon.png")
    icon = icon.convert("RGBA")
    ih = int(round(BAND_FOOT_PX * 44 / 30))
    icon = icon.resize(
        (max(2, int(round(icon.width * ih / icon.height))), ih), Image.LANCZOS)
    probe = ImageDraw.Draw(Image.new("RGBA", (4, 4)))
    bbox = probe.textbbox((0, 0), BAND_FOOT_LABEL, font=fnt)
    tw, th = bbox[2] - bbox[0], bbox[3] - bbox[1]
    gap = 14
    strip = Image.new("RGBA", (icon.width + gap + tw + 2, ih), (0, 0, 0, 0))
    strip.paste(icon, (0, 0), icon)
    d = ImageDraw.Draw(strip)
    # 文字按**墨迹**竖直居中（bbox 的 y0 不是 0），别按字号估——估出来偏上。
    d.text((icon.width + gap - bbox[0], (ih - th) / 2 - bbox[1]),
           BAND_FOOT_LABEL, font=fnt, fill=BAND_FOOT_COLOUR + (255,))
    strip.save(dest)
    return dest


def full_canvas_filtergraph(graph: str, segments: list[Segment], cover_secs: float,
                          subtitles_ass: Path | None = None) -> str:
    """Use the undecorated full-frame card during its exact half-open interval.

    The original canvas already contains the complete card design. Restore it after
    subtitles/topbar/footer so no normal match overlay obscures the data page.
    An explicit segment subtitle_bottom restores the same ASS subtitles on the
    clean card, while continuing to exclude topbar/footer/watermark decorations.
    Audio is mixed independently and remains intact. Defaults keep clean cards.
    """
    cursor = cover_secs
    windows = []
    captioned_windows = []
    for seg in segments:
        end = cursor + seg.length
        if seg.full_canvas:
            window = f"gte(t,{cursor:.6f})*lt(t,{end:.6f})"
            if (seg.subtitle_bottom is not None or seg.subtitle_bottom_windows) and subtitles_ass is not None:
                captioned_windows.append(window)
            else:
                windows.append(window)
        cursor = end
    if not windows and not captioned_windows:
        return graph
    if not graph.endswith("[out]"):
        raise ReelError("Full-canvas composition requires the final [out] label")
    if not captioned_windows:
        return (graph[:-5] + "[decorated];[0:v]null[clean_canvas];"
                "[decorated][clean_canvas]overlay=0:0:enable='"
                + "+".join(windows) + "'[out]")
    fontsdir = _escape(str(Path(__file__).resolve().parents[1] / "assets" / "fonts"))
    clean = ("[0:v]split=2[clean_canvas][caption_canvas];" if windows
             else "[0:v]null[caption_canvas];")
    restored = ("[decorated][clean_canvas]overlay=0:0:enable='"
                + "+".join(windows) + "'[clean_restored];" if windows else "")
    base = "[clean_restored]" if windows else "[decorated]"
    return (graph[:-5] + "[decorated];" + clean
            + f"[caption_canvas]subtitles={_escape(subtitles_ass)}:fontsdir={fontsdir}[captioned_canvas];"
            + restored + base + "[captioned_canvas]overlay=0:0:enable='"
            + "+".join(captioned_windows) + "'[out]")


#: 竖版短片字幕的描边和投影（像素）。解说片那头是 3/0（`explainer._ass_header`
#: 的默认值），这儿厚一档：2026-09-17 账号所有者看完德约回北京那条说「字幕下面的
#: 背景可以不要了」——底下那层渐变垫从 y=1064 起就把 3:4 画面的下四分之一整个压暗，
#: 奖杯和 BEIJING 那两格看着像加了一条暗带。垫撤成可选之后，字幕在忙背景上要靠
#: 描边自己站住：4px 描边＋1px 影，在 shelton-zverev-h2h（9/12，没垫）两格忙背景上并排比过 3/0 与 4/1。
SUB_OUTLINE_PX = 4
SUB_SHADOW_PX = 1

#: 全出血字幕带底下那层柔性渐变垫：从字幕上锚往上 SUB_SCRIM_LEAD_PX 处 alpha 0
#: 起，smoothstep 爬到上锚下 SUB_SCRIM_FULL_PX 处的 SUB_SCRIM_ALPHA，再一路铺到底。
#:
#: ⚠️ **2026-09-17 起默认不垫**，spec 写 `subtitle_scrim: true` 才垫（账号所有者：
#: 「以后字幕下面的背景可以不要了」，选的是「默认关＋描边加厚＋忙背景单独认领」）。
#: 垫本身的形状没动，下面这段来路留着，是给认领的时候看的。
#:
#: 来路：2026-09-16 戴维斯杯那条整体视觉 review。68px 黑体＋3px 描边、没有任何
#: 垫底，压在忙背景上就糊——146.9~155s「中国男网以前从没上过这一层」直接压在
#: 「广州市南沙区文化广电旅游体育局」的白绿横幅上，第 0 段压在地面的 ITA 大字上。
#: 带式版式的字幕本来就在实色底带里，不需要它（`topbar_filtergraph` 按 LAYOUT 跳过）。
#: 0.60 是把 0.45/0.60/0.75 三档合到那两帧上并排比出来的：0.45 横幅还在抢，
#: 0.75 像一条黑带。**是渐变不是黑条**——和封面比分板那条 500px 的坡同一个思路，
#: 硬边会在画面上多出一道横线。封面和片尾不带（各自版式自己管），角标在左上角，
#: 两样都碰不到它。
SUB_SCRIM_ALPHA = 0.60
SUB_SCRIM_LEAD_PX = 220
#: 字幕锚被抬高过（回贴了记分条 / 人工 `subtitle_top`）时起坡短一档：锚已经在
#: 画面里往上走了一百多像素，再往上起 220px 的坡会把下半幅整个压暗。两档并排
#: 合到赛点那一帧上比过，取短的那档。
SUB_SCRIM_LIFTED_LEAD_PX = 120
SUB_SCRIM_FULL_PX = 60


def wants_subtitle_scrim(spec: dict) -> bool:
    """这条 spec 要不要垫：**默认不垫**，`subtitle_scrim: true`（严格布尔）才垫，
    带式永远不垫（字幕在实色底带里）。render 那头就按它分支，别在那儿另写一遍。"""
    return LAYOUT != "band" and spec.get("subtitle_scrim") is True


def subtitle_scrim(dest: Path, margin_v: int,
                   lead: int = SUB_SCRIM_LEAD_PX) -> tuple[Path, int]:
    """PIL 渲字幕带的渐变垫（透明底 PNG），返回 (路径, 贴在画布上的 y)。

    宽度铺满画布，高度从渐变起点一直到画布底；`margin_v` 是这条片子字幕的上锚
    （`subtitle_top` 人工抬高了它就跟着抬），`lead` 是从上锚往上起坡的距离。
    alpha 逐行 smoothstep，没有硬边。
    """
    from PIL import Image  # noqa: PLC0415

    top = max(0, int(margin_v) - int(lead))
    full = min(VIDEO_H, int(margin_v) + SUB_SCRIM_FULL_PX)
    height = VIDEO_H - top
    rows: list[int] = []
    for yy in range(height):
        t = min(1.0, (yy) / max(1, full - top))
        s = t * t * (3 - 2 * t)
        rows.append(int(round(255 * SUB_SCRIM_ALPHA * s)))
    alpha = Image.new("L", (VIDEO_W, height))
    alpha.putdata([v for v in rows for _ in range(VIDEO_W)])
    im = Image.new("RGBA", (VIDEO_W, height), (0, 0, 0, 0))
    im.putalpha(alpha)
    dest.parent.mkdir(parents=True, exist_ok=True)
    im.save(dest)
    return dest, top


def plain_filtergraph(subtitles_ass: Path, cover_secs: float,
                      match_end: float, wm_input: int | None,
                      scrim_input: int | None = None, scrim_y: int = 0) -> str:
    """没有顶栏那条路：烧字幕 ＋ 压常驻角标（`wm_input=None` 就只烧字幕）。

    ⚠️ 原来这条路是 `-vf subtitles=…` 一句话。改成 `-filter_complex` 是因为
    角标要另一路输入，而 `-vf` 只能吃 0 号流。**输出必须打标签并显式 `-map`**
    ——不打的话 `-map 0:v:0` 取的是原始流，整个滤镜图被绕过去，而且**它不报错**
    （这个仓库为这一条栽过一次，注释在 `build_interview_clip` 里）。

    角标用 `enable=` 卡在比赛画面区间，和有顶栏那条路把它挂在 `[match_canvas]`
    上是同一个范围：封面和片尾不带。
    """
    fontsdir = _escape(str(Path(__file__).resolve().parents[1] / "assets" / "fonts"))
    # 字幕的渐变垫要压在**字幕底下**、只盖比赛区间——所以它是烧字幕之前的一条链，
    # 自己带 `enable=`（和角标同一个范围：封面和片尾不带）。一条链一个 overlay。
    src = "[0:v]"
    scrim = ""
    if scrim_input is not None:
        scrim = (f"[0:v][{scrim_input}:v]overlay=0:{scrim_y}:"
                 f"enable='between(t,{cover_secs:.3f},{match_end:.3f})'[scrimmed];")
        src = "[scrimmed]"
    subbed = f"{scrim}{src}subtitles={_escape(subtitles_ass)}:fontsdir={fontsdir}"
    # `wm_input is None` ＝ 这个栏目不画角标（`WATERMARK_OFF_COLUMNS`）。
    # ⚠️ **输出照旧要打 `[out]` 标签**：不打的话 `-map 0:v:0` 取的是原始流，
    # 连字幕都被绕过去，而且它不报错。
    if wm_input is None:
        return f"{subbed}[out]"
    x, y = watermark_xy(has_topbar=False)
    return (
        f"{subbed}[subbed];"
        f"[subbed][{wm_input}:v]overlay={x}:{y}:"
        f"enable='between(t,{cover_secs:.3f},{match_end:.3f})'[out]"
    )


# 2026-10-25：顶栏透明，靠字形描边和柔影保可读性，不再压暗整片球场。
def match_canvas_filtergraph(*, foot_input: int | None = None,
                             wm_input: int | None = None,
                             scrim_input: int | None = None, scrim_y: int = 0) -> str:
    """Native match decorations, without a cover/outro concat or clock reset."""
    steps: list[str] = []
    label = "match_flat"
    # 字幕的渐变垫（全出血才有：带式的字幕本来就在实色底带里）。排在脚注和角标
    # 之前——它是垫在最底下的那一层；字幕在 concat 之后才烧，自然压在它上面。
    if scrim_input is not None and LAYOUT != "band":
        steps.append(f"[{label}][{scrim_input}:v]overlay=0:{scrim_y}[match_scrim]")
        label = "match_scrim"
    if foot_input is not None:
        steps.append(f"[{label}][{foot_input}:v]"
                     f"overlay=(W-w)/2:{BAND_FOOT_Y}-h/2[match_foot]")
        label = "match_foot"
    # 常驻角标也挂在这儿——和脚注同一个范围（封面和片尾不带），所以不用
    # `enable=`，上面 split 出来的那三段自己就把范围切好了。
    if wm_input is not None:
        wx, wy = watermark_xy(has_topbar=True)
        steps.append(f"[{label}][{wm_input}:v]overlay={wx}:{wy}[match_wm]")
        label = "match_wm"
    steps.append(f"[{label}]setsar=1[match_canvas]")
    canvas = ";".join(steps)
    return (
        f"scale={VIDEO_W}:{VIDEO_H}:force_original_aspect_ratio=increase,"
        f"crop={VIDEO_W}:{VIDEO_H},"
        + "setsar=1[match_flat];"
        + f"{canvas};")


def topbar_filtergraph(cover_secs: float, segments_secs: float,
                       topbar_ass: Path, subtitles_ass: Path,
                       foot_input: int | None = None,
                       wm_input: int | None = None,
                       scrim_input: int | None = None, scrim_y: int = 0) -> str:
    """给比赛画面加画外顶栏，保留封面和品牌片尾的原始版式。

    `silent` 的时间轴是：封面 → 比赛段落 → 片尾。只变换中间这一段：
    比赛画面先裁切成满屏 1080×1440，顶栏作为半透明覆盖层压在最上方；
    不能把比赛画面缩进 1290px 内容区，否则四周会露出空边。片尾单独原样拼回去，
    所以「关注网球时差」不会有顶栏。

    `foot_input`：带式品牌脚注 PNG 的输入序号（带式才给）。overlay 的 still
    输入默认 `eof_action=repeat`，一帧铺满整段比赛画面；封面/片尾不带。
    """
    match_end = cover_secs + segments_secs
    fontsdir = _escape(Path(__file__).resolve().parents[1] / "assets" / "fonts")
    topbar_path = _escape(topbar_ass)
    subtitles_path = _escape(subtitles_ass)
    # 脚注贴在 concat 之前的 [match_canvas] 上——位置用 overlay 自己的表达式
    # 换算竖直中心（`h` 是脚注条的高），Python 这头不用知道条有多高。
    # 脚注和角标各是一次 overlay，**必须拆成两条链、拿中间标签接起来**。
    # ⚠️ 写成 `[match_flat][2:v]overlay=…,[3:v]overlay=…,setsar=1[…]` 是错的：
    # ffmpeg 把一个滤镜前面的标签**按顺序绑到它自己的输入上**，所以 `[3:v]`
    # 绑的是第二个 overlay 的**第 0 路（主画面）**，主画面就变成了那张
    # 296×88 的角标。好在它响得很大声——concat 当场报
    # `Input link in0:v0 parameters (size 296x88) do not match`；
    # 但那句话指的是 concat，读起来完全不像「overlay 的输入接反了」。
    # 第一个 overlay 之所以能那么写，是因为它两路输入的标签都是显式的。
    canvas = match_canvas_filtergraph(foot_input=foot_input, wm_input=wm_input,
                                      scrim_input=scrim_input, scrim_y=scrim_y)
    return (
        f"[0:v]split=3[cover_src][match_src][outro_src];"
        f"[cover_src]trim=start=0:end={cover_secs:.3f},"
        "setpts=PTS-STARTPTS[cover];"
        f"[match_src]trim=start={cover_secs:.3f}:end={match_end:.3f},"
        "setpts=PTS-STARTPTS,"
        + canvas
        + f"[outro_src]trim=start={match_end:.3f},setpts=PTS-STARTPTS[outro];"
        "[cover][match_canvas][outro]concat=n=3:v=1:a=0,setpts=PTS-STARTPTS[base];"
        f"[base]subtitles={topbar_path}:fontsdir={fontsdir},"
        f"subtitles={subtitles_path}:fontsdir={fontsdir}[out]"
    )


#: spec 顶层 `tts_backend` 只认这一个值——它是「Azure 坏了先退回 edge-tts」的
#: 认领，不是一张可以随便挑的后端表。
TTS_BACKENDS = ("edge",)


def apply_tts_backend(spec: dict) -> str:
    """把 spec 的 `tts_backend` 落成 `azure_tts` 认的那个环境变量，返回生效的后端名。

    2026-09-03 仓库的 `AZURE_SPEECH_KEY` 被 Azure 401 拒掉（run 33795108848 /
    33795635981，同一把钥匙 15:31Z 还渲成过 `bu-lucky-loser-story`），账号所有者定
    「换 edge tts」。`match-reel.yml` 的 dispatch 表单已经 25 项满了，开关加不进
    工作流，所以走 spec：

        "tts_backend": "edge",
        "_tts_backend_why": "为什么这一条不走 Azure"

    ⚠️ **必须认领理由**：Azure 是这条线的默认（情绪风格、真 `<break>`、离线估
    的系数都按它拟合），退回 edge-tts 的片子要说得出为什么——「忘了配钥匙」和
    「想清楚了退回去」在产物上长得一模一样（`render.json` 都记 `edge-tts`）。
    ⚠️ 不写这个键就什么都不动，Azure 照旧按有没有钥匙自己判。
    """
    backend = spec.get("tts_backend")
    if backend is None:
        return "azure" if azure_tts.available() else "edge-tts"
    if backend not in TTS_BACKENDS:
        raise ReelError(
            f"spec.tts_backend 只认 {list(TTS_BACKENDS)}，现在是 {backend!r}——"
            "要用 Azure 就把这个键删掉（有钥匙自动走 Azure）")
    why = spec.get("_tts_backend_why")
    if not isinstance(why, str) or not why.strip():
        raise ReelError(
            "spec 写了 tts_backend 就必须写一句 `_tts_backend_why`：为什么这一条"
            "不走 Azure（钥匙 401？spec 没用情绪风格所以 edge 够用？）——"
            "「忘了配钥匙」和「想清楚了退回去」在 render.json 里长得一模一样")
    os.environ[azure_tts._ENV_BACKEND] = backend
    print(f"[TTS] spec 认领 tts_backend={backend}，这一趟不走 Azure：{why.strip()}")
    return "edge-tts"


def main() -> int:
    # **排在所有 `import edge_tts` 之前。** edge-tts 在模块导入那一刻就把
    # SSL context 建好了，之后再挂 CA 一点用都没有。在 runner 上这一句是
    # no-op 且不出声——那儿没有代理，也不需要。见 `tennislive.localca`。
    localca.trust_local_proxy_ca()
    parser = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    sub = parser.add_subparsers(dest="mode", required=True)

    p = sub.add_parser("probe", help="下载源片并出缩略图墙")
    p.add_argument("--url", required=True)
    p.add_argument("--outdir", required=True)
    p.add_argument("--every", type=float, default=2.0)
    p.add_argument("--legacy-audio-analysis", action="store_true",
                   help="仅供明确需要旧响度数据的其他消费者；正常制作不传")
    # **只看源片的一段。** WTA 的单场集锦不是每场都发，Day N 合集才是全覆盖的
    # ——整片扫一遍不但慢，缩略图墙还会出七十多张、绝大多数是别人的比赛。
    # 缩略图上烧的仍是**源片绝对秒数**，spec 里的窗口直接照抄，不用换算。
    p.add_argument("--from", dest="clip_from", default="",
                   help="只看源片的这一段（秒）。合集里取一场时用")
    p.add_argument("--to", dest="clip_to", default="",
                   help="同上，区间的终点（秒）")
    p.add_argument("--scorebox", default="",
                   help="记分条位置 x0,y0,x1,y1（源片像素）。给了就顺手量一遍"
                        "死球时刻写进 probe.json——趁源片还在，渲完就删了")
    from probe_board import CALIBRATED  # noqa: PLC0415
    p.add_argument("--broadcast-profile", choices=tuple(CALIBRATED), default=None,
                   help="已根据本源画面确认的转播样式；与 --scorebox 一起用于首遍量板。"
                        "不知道就不传，保留全样式扫描；不根据赛事名称猜测")

    r = sub.add_parser("render", help="按 spec 出成片")
    r.add_argument("--spec", required=True)
    r.add_argument("--outdir", help="输出目录；纯配音快照检查不需要")
    r.add_argument("--source", help="已经下好的源片（跳过下载）")
    # ⚠️ 默认值 2026-08-14 从云希改成**云见**——这是这条线上最后一处还写着云希
    # 的地方。`match-reel.yml` 的 `voice` 输入早就改过了（那句注释：「定下来的
    # 是云见——体育解说那把嗓子。默认值一直写着云希，靠每次手动传参盖过去，
    # 漏一次就换了个人在说话」），而**同一件事在两处各配一遍，只改了一处**：
    # 工作流那半改了，代码这半留着。
    # 改它是安全的，查过：全仓库只有 `match-reel.yml` 调这个子命令，
    # 而它两处调用都显式传 `--voice`，没人在吃这个默认值——真正吃它的是本地
    # 跑 `--check-narration` 的人（CLAUDE.md 那条快路），而那正是最该拿到
    # 云见的场景。判据在 `test_默认音色是云见`（现在两处一起钉）。
    r.add_argument("--voice", default="zh-CN-YunjianNeural")
    r.add_argument("--rate", default="+6%")
    # 封面和片尾不读 segments[].voice.pitch。默认 +0Hz，其他期不传就和原来一样。
    # 某一期要跟正文一起抬（德约 21 赛季 v2 试听 B 是 +10Hz），渲染时显式传 --pitch。
    r.add_argument("--pitch", default="+0Hz",
                   help="封面和片尾的音高，形如 +10Hz。默认 +0Hz。"
                        "正文各段仍用 segments[].voice.pitch")
    r.add_argument("--dry-run", action="store_true",
                   help="只校验 spec 的形状，不下载不渲染，秒级返回")
    r.add_argument("--check-narration", action="store_true",
                   help="只合语音、只报哪几段旁白写长了。**不下源片、不渲染、"
                        "不写产物**——已经发过的片子拿它查，不会多出一个成片")
    r.add_argument("--tts-bundle-out", type=Path,
                   help="查旁白或渲染时导出本次实际MP3和词边界快照，不重新合成")
    r.add_argument("--tts-bundle-in", type=Path,
                   help="严格复用已导出的配音快照；声音参数变化或损坏立即失败")
    r.add_argument("--check-tts-bundle", action="store_true",
                   help="仅核配音包完整性和当前声音请求，不下载源片或重复解码")
    r.add_argument("--cover-only", action="store_true",
                   help="只出封面海报就停（约 20 秒），用来调 cx/scale/focus/box")

    args = parser.parse_args()
    outdir = Path(args.outdir) if args.outdir else None
    tts_bundle_input = getattr(args, "tts_bundle_in", None)
    tts_bundle_output = getattr(args, "tts_bundle_out", None)
    if args.mode == "render":
        if not args.check_tts_bundle and outdir is None:
            parser.error("render 需要 --outdir")
        if (tts_bundle_input or tts_bundle_output) and (args.dry_run or args.cover_only):
            parser.error("配音快照不能与 --dry-run 或 --cover-only 一起使用")
        if args.check_tts_bundle and (not tts_bundle_input or tts_bundle_output or args.check_narration):
            parser.error("--check-tts-bundle 需要 --tts-bundle-in，不能合成或导出")

    if args.mode == "probe":
        # **表单错在下源片之前红**：空地址、框格式错（run 36304133786 空地址第 1.4 分钟
        # 才红在 curl: (3)）。地址的完整形状（搜索词、非 http）由工作流第一步
        # `source_url_check.py` 查——这里只拦空的，本地拿 `file://` 探一条也照样走得通。
        for problem in ("" if str(args.url or "").strip() else url_problem(args.url),
                        scorebox_problem(args.scorebox)):
            if problem:
                raise ReelError(problem)
        outdir.mkdir(parents=True, exist_ok=True)
        source = download(args.url, outdir / "source.mp4")
        w, h = probe_size(source)
        # 框是按别的分辨率量的：按高度等比缩，缩不进就退回猜框——**不许在源片下完之后红**
        # （medvedev-wong 两趟，见 fit_scorebox_to_frame）。
        scorebox, scorebox_note = fit_scorebox_to_frame(args.scorebox, (w, h))
        if scorebox_note:
            print(f"::warning::{scorebox_note}")
        duration = probe_duration(source)
        # **帧率要记进 probe.json。** 多源那条线上，`check_sources_match` 拿
        # 尺寸和帧率一起判，对不上就红——而 probe 之前只报尺寸，于是「这条源
        # 能不能和已有的那条一起剪」要等到 render 跑六分钟之后才知道。
        # 探测的作用就是把这种问题提前，别让它藏到最后一步。
        fps_expr, fps = resolve_fps(source)
        # **只看一段。** WTA 的单场集锦不是每场都发，**Day N 合集才是全覆盖的**
        # ——王欣瑜对卡萨金娜那场就只在 61 分钟的 Day 2 合集里（章节
        # `2371–2553  X. Wang Vs. D. Kasatkina`）。整片扫一遍不但慢，缩略图墙
        # 还会出七十多张、绝大多数是别人的比赛，挑段等于大海捞针。
        clip_from = float(args.clip_from or 0.0)
        clip_to = float(args.clip_to) if args.clip_to else None
        if clip_from or clip_to is not None:
            print(f"[区间] 只看 {clip_from:.1f}–"
                  f"{(clip_to if clip_to is not None else duration):.1f}s"
                  "（缩略图上烧的仍是源片绝对秒数）")
        # **板在不在、右缘在哪，也趁源片还在的时候逐帧量**——render 用的同一套判据，
        # 后台线程和下面的切点、缩略图墙一起跑，写 probe.json 前收（tools/probe_board.py）。
        from probe_board import BoardScan  # noqa: PLC0415
        board_scan = BoardScan(source, (w, h), clip_from, clip_to,
                               given=scorebox or "", profile=args.broadcast_profile)
        cuts = scene_changes(source, start=clip_from, stop=clip_to)
        # **低门槛那一份也趁源片还在的时候量。** 和死球时刻同一个道理：源片
        # 渲完就删，事后想查得自己再下一份几百 MB。
        loose = [t for t in scene_changes(source, LOOSE_CUT_THRESHOLD,
                                          start=clip_from, stop=clip_to)
                 if all(abs(t - c) > 0.05 for c in cuts)]
        print(f"源片 {w}×{h} @ {fps_expr}，{duration:.1f}s，检出 {len(cuts)} 个切点"
              f"，另有 {len(loose)} 个疑似切点（门槛 {LOOSE_CUT_THRESHOLD}）")
        if loose:
            print("  疑似切点（**线索不是判据**：落在你要取的窗口里就去缩略图墙"
                  "上看一眼，别直接拿它当切点）：\n    "
                  + " ".join(f"{t:.2f}" for t in loose))
        sheets = contact_sheet(source, outdir, every=args.every,
                               start=clip_from, stop=clip_to)
        # 记分条单独拼一版，否则整幅缩完读不出比分。位置按源片分辨率推：
        # 转播把记分条烧在左下，取左边 42%、底部往上 20% 那一块。
        w, h = probe_size(source)
        box = f"{w * 42 // 100}:{h * 20 // 100}:0:{h * 78 // 100}"
        sheets += contact_sheet(source, outdir, every=args.every,
                                crop=box, prefix="score", columns=4,
                                tile_w=520, start=clip_from, stop=clip_to)
        print(f"记分条缩略图墙：crop={box}（源片 {w}x{h}）")
        captions = fetch_captions(args.url, outdir)
        # **死球时刻要在源片还在的时候量。** `find_point_ends.py` 一直没有任何
        # 调用方，而它的 `--video` 指的是源片——源片渲完就删（清理那一步），
        # 于是想用它得自己另下一份。结果是段尾切错只能靠人在 2 秒一格的缩略图
        # 墙上看，wong-brooksby 那三处修正（`128.0→132.7`、`143.0→147.7`、
        # `173.0` 正好切在赛点那一分中间）每一处都先付了一趟渲染才发现。
        #
        # 记分条的位置**没法自动认**（每家转播不一样），所以要人给 `--scorebox`；
        # 不给就跳过，**而且要说为什么**——「没量」和「量出来是空的」长得一样。
        #
        # **没给的时候顺手猜一个候选打出来，并存进 probe.json**——省得每次都要
        # 开缩略图墙自己数像素，也让 `--dry-run` 有得翻（见 `probe_dry_run`）。
        # 不参与这一趟 `point_ends` 的计算：猜错了不影响本轮结果，
        # 猜对了下一轮 probe 抄一下就行。
        #
        # ⚠️ 2026-09-19 起**猜到的框也顺手量一遍**（`point_ends_guess`）——
        # 「猜对了下一轮 probe 抄一下」那一轮从来没有人跑过（478 份 probe 里
        # 只有 53 份有数），见 `measure_point_ends`。
        ends, scorebox_guess, ends_guess = measure_point_ends(source, scorebox)
        # **音频静音区间也趁源片还在的时候量**（见 silent_audio_spans 的来路）。
        # 三种结果都要出声：「没音轨」「量过为空」「有区间」在 probe.json 里
        # 分别是 None / [] / [[a,b]...]，读的人不用猜。
        # ⚠️ 2026-09-27：**同一趟 ffmpeg** 顺手量逐 0.05 秒响度（`audio_levels`）——
        # `silent_audio` 量的是源片峰值，而 QC 数的是成片逐秒 RMS（×BED_LOUD），
        # 20 趟渲后数字静音红它一趟都没预判到（`probe_audio` 的来路）。
        audio_stream_present = _has_audio(source)
        silent_audio, audio_levels = None, None
        if args.legacy_audio_analysis:
            import probe_audio  # noqa: PLC0415
            silent_audio, audio_levels = probe_audio.measure(
                source, quietest_gain=QUIETEST_BED_GAIN)
        else:
            print("[原声] 仅记录音轨存在；按用户要求移除响度扫描")
        board = board_scan.finish(scorebox or scorebox_guess or "")
        (outdir / "probe.json").write_text(json.dumps({
            "url": args.url, "width": w, "height": h, "duration": duration,
            "fps": fps_expr, "fps_value": round(fps, 3),
            # point_ends：[]＝没给 --scorebox 或量过零次；None＝给了框却量不了
            # （框落在画面外，见 point_end_candidates / measure_point_ends）
            "scene_cuts": cuts, "scene_cuts_loose": loose, "point_ends": ends,
            # 没给 --scorebox 时猜出来的候选，供 `--dry-run` 提醒「有一个猜测
            # 在，还没有人拿它重跑」。给了 --scorebox 的这一趟，或者猜不出来
            # 的那一趟，这里都是 None——和 `point_ends` 一样别把「没猜」和
            # 「猜了没有」混成一回事。
            "scorebox_guess": scorebox_guess,
            # 这一趟**给了**的 `--scorebox`（None＝没给）。原来只活在命令行里，老 probe
            # 要重跑时（比如早于 `audio_levels`）没人记得上次给的框——dry-run 印重 probe
            # 的原命令时照抄它（`probe_audio.reprobe_command`）。
            "scorebox": args.scorebox or None,
            # 给了 --scorebox 但和这一趟源片的分辨率对不上时，实际用的框和为什么
            # （None＝原样用了／没给）。按高度缩过的框只对这一趟下到的这一档成立。
            "scorebox_fitted": ({"given": args.scorebox, "used": scorebox or None,
                                 "why": scorebox_note} if scorebox_note else None),
            # 按猜的框量出来的死球时刻（None=这趟没猜／给了 --scorebox；
            # []=按猜的框量过、没有跳变）。dry-run 在 `point_ends` 空着时拿它
            # 查「段尾切在一分打完之前」，报出来时会标明是猜的框。
            "point_ends_guess": ends_guess,
            # 源片音频的静音区间（None=没音轨；[]=量过没有）。dry-run 拿它
            # 预判「段窗口撞静音、旁白盖不住」那一类渲后必红（silence_findings）。
            "silent_audio": silent_audio,
            # 逐 0.05 秒 RMS（QC 同口径，只给可能落进死秒的块留数；None=没音轨）。
            # dry-run 按成片增益和时间轴重放 QC 的数字静音闸（`probe_audio`）。
            "audio_levels": audio_levels,
            "audio_stream_present": audio_stream_present,
            "audio_analysis": "legacy_requested" if args.legacy_audio_analysis else "removed_by_owner",
            # 只看了一段就记下来——**下一个人拿 probe.json 排窗口时，
            # 「切点少」和「只扫了一段」长得一模一样**。
            "clip_from": clip_from or None,
            "clip_to": clip_to,
            "sheets": [s.name for s in sheets],
            # **抓帧的间隔要记下来。** 「第几秒落在第几格」全靠它反推，而它原来
            # 只活在命令行里（`--every`，默认 2）——存量全是默认值，所以读不到
            # 时退 2.0 是对的，但那是**碰巧对**：哪天有人 probe 时给了 `--every 1`，
            # 预览就会稳稳地画错一段，而且不吭声。
            "every": args.every,
            "captions": captions.name if captions else None,
            # 逐帧量的板（在不在、右缘在哪），dry-run 拿它预判回贴（probe_board.board_findings）
            "board": board,
        }, ensure_ascii=False, indent=2), encoding="utf-8")
        print("缩略图墙:", ", ".join(s.name for s in sheets))
        return 0

    spec = load_spec(Path(args.spec))
    # Imported finished masters already contain approved subtitles and voice.
    # They remain subject to dry-run validation, but must not be burned twice.
    if ((spec.get("_import") or {}).get("kind") == "finished_master_inspection"
            and not args.dry_run):
        raise ReelError(
            "这是已经完成配音和字幕的导入成片，不能重复渲染。"
            "请通过对应的成片导入流水线校验并发布原始成片；"
            "--dry-run 仍会执行完整配置检查。")
    # 会发出去的措辞判据（tools/spec_wording.py，单一出处）。原来只活在
    # pytest 里，而自动出片链用 GITHUB_TOKEN 直推 main、不触发 CI——模型/
    # 自动产的 spec 从生成到发进微信一次都没被扫过，已经漏出去过一条
    # （tiafoe-musetti-cincinnati-2026-qf 带着「7点05分」推送）。放在
    # load_spec 之后、模式分发之前：dry-run / check-narration / render
    # 三条路一个 seat 全过，0.2 秒就红。豁免表按 slug 查，老 spec 照旧绿。
    enforce_spec_wording(spec, Path(args.spec))
    tts_backend = apply_tts_backend(spec)
    if args.check_tts_bundle:
        from tennislive.video.tts_bundle import validate_bundle  # noqa: PLC0415
        report = validate_bundle(
            tts_bundle_input, reel_tts_requests(spec, args.voice, args.rate, args.pitch),
            decode_audio=False)
        print(json.dumps(report, ensure_ascii=False, indent=2))
        return 0
    if args.dry_run:
        # **多音字：换字表管不到的，出片前列出来。** 账号所有者 2026-09-27「配音 tts
        # 里的多音字最好在生成语音时候替换成同音的字」——换字表（video/pronounce.py）
        # 只收量过读错的；新写的旁白里冒出来的新词，在这儿（0.x 秒、不联网）先报一声，
        # 要真合成比对就照它印的那行跑 `check_polyphones.py --measure`。**只报不拦**：
        # 静态这一半是 pypinyin 的代理，不是合成器本身，做成硬闸就是一条常年红。
        # 排在措辞闸之后、validate_spec 和之后所有会红的闸（查选段、估旁白……）前面：
        # 哪一道先红，这几行都照样印；判据 `test_dry_run真的印出多音字预检` 也因此不跟
        # 那条 spec 以后会不会被别的闸拦住绑在一起。不排到措辞闸前面：从成片导入那道
        # 守卫到 `enforce_spec_wording` 之间不许插任何东西（`test_finished_master_guard`
        # 拿最小的命名空间跑真 `main()`），而措辞闸对存量按 slug 豁免，本来就不会红。
        # ⚠️ runner 上不装 pypinyin，Actions 上这儿恒印「这趟没查」——在会话里跑才查得到。
        sys.path.insert(0, str(Path(__file__).resolve().parent))
        import check_polyphones  # noqa: PLC0415

        print("\n".join(check_polyphones.preflight_lines(
            lambda: check_polyphones.reel_texts(spec), slug=Path(args.spec).stem,
            spec_path=args.spec)) + "\n")
    if args.check_narration:
        # **一个源片字节都不碰。** 这道闸比的是「TTS 时长 vs spec 里的段长」，
        # 两样都不需要源片；而跑一趟 render 去问同一个问题，在通过的情况下会
        # 顺手渲出一条新成片并提交——对已经发过的片子就是白多一个 blob。
        # 语音落**临时目录**，`output/` 一个字节都不动。
        import tempfile  # noqa: PLC0415

        segments = validate_spec(spec)
        # 基调取一次、合成和落账用同一份：`--dry-run` 认账时比的就是它（`narration_record_mismatch`）
        base_style = column_base_style(spec)
        with tempfile.TemporaryDirectory() as tmp:
            with (_tts.tts_bundle_session(
                    input_path=tts_bundle_input, output_path=tts_bundle_output,
                    expected_requests=reel_tts_requests(spec, args.voice, args.rate, args.pitch),
                    metadata={"slug": spec.get("slug"), "kind": "reel_native_tts"})
                  if tts_bundle_input or tts_bundle_output else nullcontext(None)) as bundle:
                voices = synthesize(segments, Path(tmp), args.voice, args.rate, *base_style)
                spoken, over = narration_overruns(segments, voices)
                # **量到的真时长当场落账**：`--dry-run` 对「落在估算误差里」的段按旁白指纹认它
                # （`narration_check_findings`）。账落在 data/，不碰 output/。⚠️ 必须排在这个分支
                # **任何一个 `return 1` 之前**（装不下也要落账：真时长没错，改画面长度不用重量），
                # 判据 `test_check_narration落账排在任何return之前`。
                record_path = write_narration_record(
                    str(spec.get("slug") or Path(args.spec).stem), segments, spoken,
                    voice=args.voice, rate=args.rate,
                    backend=tts_backend if isinstance(tts_backend, str) else str(tts_backend),
                    base_style=base_style)
                splits = _word_splits(spec, segments, voices)
                # ⚠️ **必须在这个 `with` 里量。** 语音只在临时目录里活着，出了这个
                # 块就被删——第一版印在外面，十一段全报「文件不在」（run 30901516117）。
                # 和 `_word_splits` 一样：里面算，外面印。
                prosody = (prosody_report(segments, voices, spoken)
                           if not reel_source_audio_policy.normal_source_audio(spec) else [])
                # **片尾那句这条路一直没被碰过。** `outro_length()` 靠 `_speech_tail_end`
                # 分辨「说完了」和「文件到头了」——2026-08-24 gauff-pegula 那次真出过
                # bug（两层静音叠加，片尾整整一秒数字静音），而它只在 render 里才会被
                # 撞见：`--check-narration` 只 `synthesize()` 了编号的那些段，从没碰过
                # `synth_outro`/`outro_length`。同一类风险（TTS 尾音渐弱被算错）以后
                # 再出现，本该在这 1 分半的本地路里就看见，不该再等一趟 7 分钟的 render。
                if spec.get("outro", True) is not False:
                    outro_voice, _outro_marks = synth_outro(
                        Path(tmp), args.voice, args.rate, args.pitch)
                    outro_secs = (outro_length(outro_voice) if reel_source_audio_policy.normal_source_audio(spec)
                                  else outro_length(outro_voice, measure_tail=True))
                else:
                    outro_secs = 0.0
                # **真语音也喂给数字静音重放**（2026-09-28）：`--dry-run` 只有离线估，旁白
                # 尾巴落在点估和上包络之间的那一截判不了（渲后静音红 16 趟里 43 个死秒在旁白
                # 尾巴上）——这儿语音在手，每段说到哪儿、封面停多久都是确定的，同一套重放
                # 按真长度再跑一遍，手写 spec 在这儿是硬的。runner 的 mode=narration 跑的
                # 就是这条命令（那一步先按 URL 把 probe.json 落盘）。render 在 TTS 之后
                # 跑的是同一套（`_render_silence_gate`），段序号口径写在一处。
                measured = (measured_speech_ends(voices, spoken)
                            if not reel_source_audio_policy.normal_source_audio(spec) else {})
                cover_path, _cover_marks = synth_cover(
                    spec, Path(tmp), args.voice, args.rate, args.pitch)
                cover_secs = cover_length(cover_path) if cover_path is not None else None
                if bundle is not None:
                    if tts_bundle_output:
                        bundle.write()
                    record = json.loads(record_path.read_text(encoding="utf-8"))
                    record["tts_bundle"] = bundle.identity
                    record_path.write_text(json.dumps(record, ensure_ascii=False, indent=2) + "\n",
                                           encoding="utf-8")
                    print(f"[配音快照] {bundle.identity}")
        total = sum(s.length for s in segments)
        print(f"[查旁白] {len(spoken)} 段有旁白，画面共 {total:.1f}s"
              f"（音色 {args.voice} {args.rate}，封面片尾音高 {args.pitch}），"
              f"片尾 {outro_secs:.2f}s")
        print(f"[查旁白] 真 TTS 时长（{tts_backend}）记进 {record_path}——和 spec 一起提交，"
              "`--dry-run` 认这份账（改了哪段旁白，哪段就要重量）")
        for index, secs in sorted(spoken.items()):
            room = segments[index].length - secs
            flag = ("超出" if room < -0.12 else "很紧" if room < 0.3
                    else "**哑场**" if room > MAX_SILENT_GAP else "")
            print(f"  第 {index + 1:>2d} 段 画面 {segments[index].length:5.1f}s "
                  f"旁白 {secs:5.2f}s 余量 {room:+5.2f}s {flag}")
        # **同一个数的另一头也要报。** 余量为负是旁白写长了，余量太大是这一段
        # 大半时间没人在说话——这个数一直印在上面那一行里，只是从来没人把它
        # 读成「哑场」。整片的占比也印出来：只在超标时出声的检查证明不了它看过。
        idle_total = sum(max(0.0, segments[i].length - v) for i, v in spoken.items())
        idle = silent_stretches(segments, spoken)
        print(f"\n[查哑场] 没人说话合计 {idle_total:.1f}s / {total:.1f}s"
              f"（{idle_total / total:.0%}），单段最长 "
              f"{max((segments[i].length - v for i, v in spoken.items()), default=0):.2f}s"
              f"（门槛 {MAX_SILENT_GAP}s）")
        if idle:
            print("\n以下几段大半时间屏幕上没有字——不是字幕丢了，是没人在说话：")
            print("\n".join(idle))
            print("\n两条出路：把这几段的旁白补长（事实从 spec 的事实出处里取），"
                  "或者把窗口收短（`end` 往前挪）。"
                  "\n⚠️ 1~3 秒的空是句子之间正常的换气，别填。")
        if over:
            print("\n以下几段会和下一段的语音、字幕叠在一起：")
            print("\n".join(over))
            print("\n两条出路：把这几段的旁白删短，或者把画面拉长"
                  "（`end` 往后挪，但别越过下一段的 `start`）。")
        _print_word_splits(splits)
        # **风格做出来没有、有没有做过头**，报在这儿——语音还在临时目录里，
        # 这一刻是唯一能干净量到它的时候（成片混了现场声，量出来不可信）。
        print("\n".join(prosody))
        silence_hard = (_check_narration_silence(spec, segments, measured, cover_secs)
                        if not reel_source_audio_policy.normal_source_audio(spec) else False)
        if over or silence_hard:
            return 1
        print("\n[查旁白] 每段旁白都装得下；超 4 秒留白仅提示，不阻断渲染。")
        return 0

    if args.dry_run:
        segments = validate_spec(spec)
        total = sum(s.length for s in segments)
        print(f"[dry-run] spec 形状没问题：{len(segments)} 段，画面共 {total:.1f}s")
        # **选段的机械判据全在 probe.json 里躺着，而这儿原来不看它。**
        #
        # 这句注释原来写的是「裁切越界、frame_at 超出片长这类要等源片，这里
        # 查不了」——**过期了**：probe 把 `duration` / `scene_cuts` /
        # `point_ends` 都算好并**提交进仓库**了，源片早就不必在场。
        #
        # 代价是量过的：wong-brooksby 那三处段尾修正（`128.0→132.7`、
        # `143.0→147.7`、`173.0` 正好切在赛点那一分中间）**每一处都先付了一趟
        # 渲染才发现**；郑钦文那条三处跨镜头**渲染一次都没报错**，直接发了出去。
        # 又一次「工具写出来了、判据算出来了、就是没人在该用的时候用它」。
        hard = probe_dry_run(spec, segments)
        hard = _dry_run_cover_face(spec, Path(args.outdir)) or hard
        # **文案也在这儿校一遍。** 它的两道闸（正文 ≤1000 字、tag ≤5 个）原来
        # 只活在 `push_reel.py --stage page` 里，而那一步排在 **render 之后**
        # ——2026-08-05 `chwalinska-gibson` 那趟 6 个 tag，**渲完两分半才报**
        # （run 30974892914：render success 2:36，第 23 步 0 秒红）。
        # 文案是一个纯文本文件，判它一个源片像素都不用碰，没有理由让它等在
        # 编码后面。这就是「返工比慢更贵」那条：让失败发生在第 0.2 秒。
        # ⚠️ **闸本身不在这儿重写**，直接调 push_reel 的那两个——写两遍必分叉。
        copy_path = Path(args.spec).with_suffix(".xhs.txt")
        if copy_path.is_file():
            sys.path.insert(0, str(Path(__file__).resolve().parent))
            import push_reel  # noqa: PLC0415

            text = push_reel.cut_at_tags(copy_path.read_text(encoding="utf-8"))
            tags = push_reel.hashtag_count(text)
            # **真推送时正文前面会先粘一句自动算出来的标题**（`push_reel.main`
            # 里 `copy_text = f"{title}\n\n{copy_text}"`，标题在推送里另算，不算
            # 进 1000 字上限），文件自己的第一段这时候不再是「标题」，是正文的
            # 第一段——`split_copy` 会把它整段算进正文。这儿原来直接
            # `split_copy(text)`，等于拿文件自己的第一段当标题免费甩掉，量出来
            # 的字数比真推送少了一整段。bencic-townsend 就是这么骗过 dry-run 的：
            # 这儿报「959 字」，真推送报「1086 字，超过 1000 字上限」
            # （run 31249674110）。两处必须算同一件事，缺一步就分叉。
            # ⚠️ 标题和正文走**推送自己那个函数**（`push_reel.prepare_copy`，runner 上
            # `production_preflight` 调的也是它），日期取北京今天。原来这儿自己拼标题、
            # 拿 `--outdir /tmp/dryrun` 调 `headline()`——那个目录里没有日期，于是
            # **每一趟**都撞上「取不到日期」、退回占位标题，标题那两道字数闸在本地一次
            # 都没跑过（2026-09-27 取证）。现在算不出标题就是红：runner 上一样过不去。
            # 正文也换成推送真发的那一份（补过活动 tag、去掉和标题重复的首行），
            # 1000 字量的和真推送是同一段字（eala-story run 31658290756 那笔老账）。
            from reel_asset_gates import push_copy_check  # noqa: PLC0415
            title, pushed_body, problem = push_copy_check(copy_path)
            if problem:
                print(f"[dry-run] 推送文案前置检查不过（和 runner 上 production_preflight "
                      f"同一个函数）：\n  {problem}")
                return 1
            text_with_title = f"{title}\n\n{pushed_body}"
            _title, body = push_reel.split_copy(text_with_title)
            print(f"[dry-run] 文案 {copy_path.name}："
                  f"正文 {len(body)} 字（上限 1000）、tag {tags} 个"
                  f"（上限 {push_reel.MAX_HASHTAGS}）")
            if tags > push_reel.MAX_HASHTAGS:
                print(f"  ← **tag 超了**，删到 {push_reel.MAX_HASHTAGS} 个以内"
                      "再渲：留最能被搜到的那几个（人名、赛事、账号）")
                return 1
        else:
            print(f"[dry-run] ⚠️ 没有 {copy_path.name}——render 走到写复制页"
                  "那一步会直接报「找不到」。**现在补，别等渲完。**")
        # 官方频道 36 小时内没用上的上传 ＋ 封面比源片旧——**只报不拦、离线读快照**
        # （`list_official_uploads`：eala-jovic 5053eafb 漏了官方出场视频、
        # osaka 3a82caee 六月的图当九月的封面）。报告自己出错也不许挡住 dry-run。
        try:
            sys.path.insert(0, str(Path(__file__).resolve().parent))
            import list_official_uploads  # noqa: PLC0415

            for line in list_official_uploads.dry_run_lines(spec, args.spec):
                print(line)
        except Exception as exc:                          # noqa: BLE001 — 只报不拦
            print(f"[官方上传] ⚠️ 报告出错（不影响 dry-run）：{type(exc).__name__}: {exc}")
        # **旁白写长了不用等 render，也不用等 TTS。** 这一条离线估，误差
        # ±1.5s（见 `speech_seconds` 的推导），所以只判「估得再乐观也装不下」；
        # 剩下的交给 `--check-narration` 拿真语音量。
        est = narration_estimates(segments)
        if est:
            print(f"\n[估旁白] {len(est)} 段有旁白（离线估，误差 ±"
                  f"{SPEECH_EST_ERR}s）")
            for index, secs, room in est:
                flag = ("← 估得再乐观也装不下" if room < -SPEECH_EST_ERR
                        else ("← 悬，跑一次 mode=narration"
                              if room < SPEECH_EST_ERR
                              else ("← **哑场**，这一段大半时间没人说话"
                                    if room > MAX_SILENT_GAP else
                                    ("← 偏空，悬" if room > MAX_SILENT_GAP
                                     - SPEECH_EST_ERR else ""))))
                print(f"  第 {index + 1:>2d} 段 画面 "
                      f"{segments[index].length:5.1f}s 估旁白 {secs:5.2f}s "
                      f"余量 {room:+5.2f}s {flag}")
            sure = [i for i, _s, room in est if room < -SPEECH_EST_ERR]
            tight = [i for i, _s, room in est
                     if -SPEECH_EST_ERR <= room < SPEECH_EST_ERR]
            # **余量是同一个数的两头，这条离线估原来只看了一头。**
            # `eala-pegula-final` 第 6 段 dry-run 报「余量 +4.71s」——那一行
            # 我读成了「装得下，很好」，六分钟之后 render 里那道哑场闸才红：
            # 「画面 13.1s，旁白只说了 8.83s，4.27s 没人在说话」。
            # **它一直印在那儿，只是没被读成「太空」。**
            # ⚠️ **这儿拿点估值直接跟门槛比，不减误差带子。** 第一版我写的是
            # `room - SPEECH_EST_ERR > MAX_SILENT_GAP`（「估得再保守也超」），
            # 那要 room > 5.5s 才报——而真闸红在 4.27s，照样漏。
            # 离线估的**中位误差贴近 0**（`test_离线估旁白长度要对得上真产物`
            # 钉着这一条），所以点估值就是最好的猜测，和真闸同一个口径；
            # 落在 `门槛 ± 误差` 里的标「偏空，悬」，让人去跑 mode=narration。
            #
            # ⚠️ **只警告，不 `return 1`。** 第一版让它红，当场把已发的
            # `gea-shapovalov`（18 段）也判红了——那条片子当年是过了真闸的。
            # 真闸用**真语音**，离线估在这一头偏保守（本例估 4.71s、实测
            # 4.27s），拿它当硬闸会把一批好 spec 挡在门外，而**一条常年红的
            # 检查和没有检查是同一个毛病**。它的职责是让人早点看见，不是拍板。
            idle = [i for i, _s, room in est if room > MAX_SILENT_GAP]
            if idle:
                print(f"\n第 {[i + 1 for i in idle]} 段**估出来就是哑场**"
                      f"（单段门槛 {MAX_SILENT_GAP}s，估的误差 ±{SPEECH_EST_ERR}s）："
                      "render 会用真语音再提示一次，但不会因此失败；"
                      "离线估在这一头偏保守。需要时先跑 mode=narration 看明细。\n"
                      "两条出路：把旁白补长（事实从 spec 已有的事实出处里取），"
                      "或者把窗口收短（`end` 往前挪）。")
            if sure:
                print(f"\n第 {[i + 1 for i in sure]} 段一定装不下：这几段删短，"
                      "或者把画面拉长（`end` 往后挪，别越过下一段的 `start`）。")
                return 1
            # **误差带里的段认真 TTS 的账**（`narration_check_findings`）：原来这儿只印
            # 一句「开跑之前用真语音量一次」，zverev-deminaur 第 9 段就是读了这句没去量。
            # 没账只报（带现成命令，2026-09-28 会话决定：别往正常路径上加一趟 runner，render
            # 编码之前那道真 TTS 闸兜底）；量过、装不下才红。
            # 比账头用**出片那台机器**的 TTS（`render_tts_setup`）：runner 的 dry-run 步挂着和
            # render 步同一对 Azure 钥匙，两步答的是同一件事（修正轮 2）。
            n_hard, n_soft, n_ok = narration_check_findings(
                spec, segments, tight, spec_path=args.spec, tts=render_tts_setup(spec),
                voice=args.voice, rate=args.rate)
            if n_ok:
                print("\n[估旁白] 误差带里这几段已经拿真 TTS 量过（"
                      f"data/narration_checks/{spec.get('slug') or Path(args.spec).stem}.json）：\n"
                      + "\n".join(n_ok))
            if n_soft:
                print("\n[估旁白] 只报（不拦）：\n" + "\n".join(n_soft))
            if n_hard:
                print("\n[估旁白] **过不去**：\n" + "\n".join(n_hard))
                return 1
            if not tight:
                print("\n[估旁白] 每段都留着一个误差以上的余量，估得再保守也装得下。")
        density_hint = narration_density_hint(segments)
        if density_hint:
            print(f"\n{density_hint}")
        # **子句超过一行字幕的宽度，只报不拦。** 这类子句装不进 16 格的一行，
        # 只能靠 `_best_break` 从词语边界硬切——切得再好也比在标点处断开差一截，
        # 而「哪儿停、停多久」百分之百由标点决定（标点是配音的节拍谱）。
        # 不做硬闸：硬切是兜底不是错误，存量里合格的长句会被一条常年红挡住。
        # ⚠️ 报告要把**切出来长什么样**印出来，不能只说「宽 N 格」。
        # 原来那句写的是「会从词语边界硬切」，而全库 135 处硬切里有 20 处
        # **一个词边界都没找到**（`_SUB_AFTER` 那张字表里没有「赛」「于」
        # 这类），真在词中间切开的样子是「温网1/4决赛负于德约 ｜ 科维奇之后」
        # ——人名被劈了。报告说得比现实好，读的人就不会去加那个逗号。
        #
        # ⚠️ **印切出来的样子，别在旁边再判一句「切在词中间」**。用
        # `_break_bonus` 当那个判词试过，全库 135 处硬切里它对 20 处喊「劈词」，
        # 而**逐条读下来真劈的只有五处上下**——`_SUB_AFTER` 那张词尾表很粗，
        # 「送出17个 ｜ 非受迫失误」这种断得挺好的也被它喊。一条四次里错三次的
        # 提示，只会把人训练成不看这个报告（本文件「判据宁可窄，不可宽」）。
        # 切出来的样子本身就是判据：读一眼就知道要不要加逗号。
        wide_report = []
        for i, seg in enumerate(segments):
            if not seg.narration.strip() or seg.quote:
                continue
            for clause in overwide_clauses(readable(seg.narration)):
                cut = _best_break(clause)
                wide_report.append(
                    f"  第 {i + 1} 段（{_sub_width(_sub_display(clause)):.0f} 格）"
                    f"「{_sub_display(clause[:cut])} ｜ {_sub_display(clause[cut:])}」")
        if wide_report:
            print(f"\n[断句] {len(wide_report)} 个子句宽过一行字幕"
                  f"（{_SUB_MAX} 格），只能硬切——加个逗号断在该断的地方："
                  f"\n  （下面印的是**它现在会被切成什么样**）")
            print("\n".join(wide_report))
        # ⭐ 2026-08-31：另外两条**机器改不掉、只能改文案**的，一起报出来。
        # 分行本身已经换成整句挑最优（`subtitle_lines`），消掉了 54 处「贪心
        # 把前一行塞满、尾巴剩三个字」（全库 123 → 69）；剩下的是**这一句的形状**决定的
        # ——子句序列就是「长 + 很短」，怎么分行都留一个半截话：
        #
        #     第四盘 纳沃内从1比2连赢5局 ｜ 6比2      13.7 + 2.4
        #     这一盘恰拉耶娃拿到7个破发点 ｜ 兑现两个   13.7 + 4.0
        #
        # 改法在文案：把那个短尾巴并进前一句（「…连赢五局拿下六比二」），
        # 或者给前一句减字。**只报不拦**——一句话的落点本来就常常是短的，
        # 做成硬闸会把一批已发的好 spec 挡在门外。
        lonely_report = []
        for i, seg in enumerate(segments):
            if not seg.narration.strip() or seg.quote:
                continue
            rows = subtitle_lines(readable(seg.narration))
            for k in range(1, len(rows)):
                w = _sub_width(rows[k][2])
                pw = _sub_width(rows[k - 1][2])
                if w > _SUB_LONELY or pw < 13.5:
                    continue
                if crosses_hard_break(readable(seg.narration),
                                      rows[k - 1][1], rows[k][0]):
                    continue          # 隔着句号：那是一句短话，不是半截话
                lonely_report.append(
                    f"  第 {i + 1} 段「{rows[k - 1][2]}」（{pw:.0f} 格）"
                    f"／「{rows[k][2]}」（{w:.0f} 格）")
        if lonely_report:
            print(f"\n[断句] {len(lonely_report)} 处同一句被切成「一行贴满 + "
                  f"一行三两个字」，后半读起来是半截话——把短尾巴并进前一句，"
                  f"或者给前一句减字：")
            print("\n".join(lonely_report))
        # 配音这一头：一句里串了四个以上逗号。**逗号只给短停，连着四个等于
        # 没停**（CLAUDE.md「停顿全部来自标点」那节量过的四类错之一）——念出来
        # 是一长串短促的顿，没有一个真正的换气点。断成两句就行。
        comma_report = [
            f"  第 {i + 1} 段「{s.strip()[:34]}…」（{s.count('，')} 个逗号）"
            for i, seg in enumerate(segments)
            if seg.narration.strip() and not seg.quote
            for s in re.split(r"(?<=[。！？])", seg.narration)
            if s.count("，") >= 4
        ]
        if comma_report:
            print(f"\n[断句] {len(comma_report)} 句串了四个以上逗号——逗号只给"
                  f"短停，连着四个等于没停（TTS 的停顿全部来自标点）。"
                  f"断成两句，或者把其中一处换成句号：")
            print("\n".join(comma_report))
        # **这条命令查的是数，查不了画面。** 「这一段配的话和画面搭不搭」
        # 「近端是谁」——只有眼睛判得了，而判它要的东西（缩略图墙）**也已经
        # 提交进仓库了**。不在这儿指一句的话，下一个人仍然会去渲一趟四分钟的
        # 成片再看：这个仓库里「工具写出来了、就是没人在该用的时候用它」
        # 已经栽过三次（find_point_ends 零调用方、check_reel_landed 零调用方、
        # probe.json 的 scene_cuts 零消费者）。
        print(f"\n[看画面] 这一条只查数。要看**每一段窗口里到底是什么画面**："
              f"\n  PYTHONPATH=src python3 tools/preview_segments_local.py "
              f"--slug {Path(args.spec).stem}"
              "\n  （本地，几秒钟；改了哪几段就 `--seg 3,7` 只看那几段）")
        # **一句话不许拆进两段分开合成**（2026-10-19 全局配音要求；判据和 render 之后
        # 那道配音自动听审是同一个函数）。每段单独合成，上一段不知道下一段还要接着说，
        # 句中的逗号就被念成了句末——观众那句「重音不对，停顿也不对」。在这儿红比
        # 渲完十分钟再在自动听审红便宜。改法：把整句并进同一段，或者在段尾收成一句。
        import voice_auto_review  # noqa: PLC0415
        splits = voice_auto_review.split_sentences(spec)
        if splits:
            print("[dry-run] 有整句被拆进两段分开合成（配音自动听审会红）：")
            for s in splits:
                print(f"  第 {s['segment']} 段「…{s['end']}」接第 {s['next']} 段「{s['continues']}…」")
            hard = True
        # **选段那几条硬伤也要让退出码认账。** 只打印不返回非零的话，
        # 「查出来了」和「没问题」在调用方眼里一模一样——而这条命令的用处
        # 就是在写 spec 那一刻把返工挡住。
        return 1 if hard else 0

    # **每一趟都要在台账上留一行，成功失败都留。** 原来只有成功那一趟留得下
    # 痕迹：`report_timings()` 是 `render()` 的最后一行，中途抛异常就走不到；
    # `production_sla` 写在 `render.json` 里，而 `render.json` 是渲成了才写的。
    # 于是统计口径天生只有成功那一半——2026-08-24 当天 `output/2026-08-24/reel/`
    # 下 4 份 render.json **全是 `met: true`**，而 match-reel 同一天真实跑了
    # 二十多趟、好几趟白烧（详见 `tools/pipeline_timing.py` 的模块 docstring）。
    sys.path.insert(0, str(Path(__file__).resolve().parent))
    import pipeline_timing  # noqa: PLC0415

    started = time.perf_counter()
    outcome, error = "success", None
    try:
        film = render(spec, outdir,
                      voice=args.voice, rate=args.rate, pitch=args.pitch,
                      source_override=Path(args.source) if args.source else None,
                      cover_only=args.cover_only,
                      **({"tts_bundle_in": tts_bundle_input} if tts_bundle_input else {}),
                      **({"tts_bundle_out": tts_bundle_output} if tts_bundle_output else {}))
        if not args.cover_only:
            # **渲染输入清单**（账号所有者 2026-09-27 选的「重核对，不重渲」，O1）：
            # 这一版成片吃了 spec 里的哪些东西、引用素材的字节、落下的产物，
            # 全记进 render_inputs.json。之后 spec 只改注解/推送字段时，
            # `mode=reattest` 拿它逐字节比，一处没动就重出一张凭证、不重渲
            # （来路 85b94e74 / d338e77d / e15e73e5 / 80bbdd1a：成片一个像素都没变
            # 的重渲；d5bbc48c 改在真字段 `editorial` 里，重核对省不掉，照旧重渲）。
            # ⚠️ 读的是 spec **文件的字节**，不是 load_spec 归一化之后的 dict——
            # 质检凭证钉的也是文件字节，两边必须是同一个东西。
            # ⚠️ 写不成只警告、不打红这一趟（`record_best_effort` 的 docstring）。
            # Capture actual frozen speech before sealing render inputs. This
            # records bytes/requests only; it grants no pronunciation/prosody
            # approval. The separate publication gate requires real review.
            if tts_bundle_input or tts_bundle_output:
                from voice_quality_gate import capture_inventory  # noqa: PLC0415
                capture_inventory(outdir, spec=Path(args.spec),
                                  bundle=tts_bundle_input or tts_bundle_output)
            import render_inputs  # noqa: PLC0415
            render_inputs.record_best_effort(Path(args.spec), outdir, film,
                                             Path(__file__).resolve().parents[1])
    except BaseException as exc:
        outcome, error = type(exc).__name__, str(exc)[:500]
        raise
    finally:
        # 成功那一趟 `render()` 末尾已经打过这张表，别打第二遍；失败那一趟它
        # 走不到，在这儿补——**「跑到哪一步、花在哪儿」正是失败时最想知道的**。
        if outcome != "success":
            report_timings()
        pipeline_timing.write(outdir, pipeline_timing.build_record(
            pipeline="match-reel", slug=Path(args.spec).stem,
            mode="cover" if args.cover_only else "render",
            outcome=outcome, error=error, stages=list(_TIMINGS),
            elapsed_seconds=time.perf_counter() - started))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())


