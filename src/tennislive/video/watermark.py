"""常驻角标：视频播放时压在左上角的品牌 logo。

账号所有者 2026-09-01：「**视频播放时候左上角保留网球时差的 logo**」，
随后一句「**用封面上的 logo 和位置**」。

⚠️ **所以这一条不是自己设计一个角标，是把封面台头那一块原样搬到播放画面上。**
第一版用的是横版 lockup（球标 ＋ 网球时差 ＋ TENNIS JETLAG）贴在 (22, 22)——
那是**另一个 logo、另一个位置**，被这句话推翻了。现在是封面上那一块：

    球标 52px ── gap 14 ── 「网球时差 · <栏目>」38px 得意黑
    落位 left 70 / top 44

**这几个数只有一处出处，就是封面自己的 CSS**（`versus_poster` 的 `.head` /
`.brandwrap` / `.brand-icon` / `.brand`，赛后开麦封面那份逐项相同）。抄一份到
这儿的样子是「封面上的 logo 和播放时的 logo 慢慢漂开」，而那不报错。判据拿
封面 CSS 里的数直接比。

**这份是唯一的出处**，两条出片线（`tools/build_match_reel.py` 的竖版短片、
`tools/build_interview_clip.py` 的赛后开麦）都从这儿拿。⚠️ 别在任一条线上
再抄一份尺寸或阴影参数——「一个数写两处必分叉」，而分叉的样子是**同一个账号
出去的片子 logo 一大一小**，没有任何东西会报错。

⚠️ **知识解说片（`video/explainer.py`）不接这一条**，不是漏了：那条线每一屏
都是卡片，而卡片顶上本来就印着「网球时差 · 栏目」——再压一个角标是把同一个
标识在同一屏上说两遍。
"""
from __future__ import annotations

# design-tokens: enforced
from pathlib import Path

from tennislive.design_tokens import DARK, UPRIGHT_DIR, UPRIGHT_WIDTH, rgb

#: ⚠️ **封面台头用的是球标（`icon.png`），不是横版 lockup。** 两个都在
#: `assets/logo/brand/` 里，长得都像「网球时差的 logo」——拿错的样子是角标比
#: 封面那一块宽出一倍还多带一行英文，而它照样渲得出来。
BRAND_ICON = "icon.png"

#: 下面这一组**逐项对应封面的 CSS**，改任何一个都要连封面一起改：
#:
#:     .brand-icon{width:52px;height:52px}          → BRAND_ICON_PX
#:     .brandwrap{gap:14px}                         → BRAND_GAP_PX
#:     .brand{font-size:38px}                       → BRAND_TEXT_PX
#:     .brand{letter-spacing:1px}                   → BRAND_TRACKING_PX
#:     .brand{color:#f4fbf7}                        → BRAND_COLOUR
#:     .head{left:70px;top:44px}                    → WATERMARK_LEFT/TOP
BRAND_ICON_PX = 52
BRAND_GAP_PX = 14
BRAND_TEXT_PX = 38
BRAND_TRACKING_PX = 1
BRAND_COLOUR = rgb(DARK["foreground"])   # (244, 251, 247)
#: 角标文字的描边色：token 的深底（墨绿 #04120d）。见 `WATERMARK_TEXT_STROKE_PX`。
STROKE_COLOUR = rgb(DARK["background"])

#: 得意黑。封面写的是 `font-family:'TL Display SC'`，而 `TL Display SC` 这个族名
#: 在 `render/web_assets._font_css()` 里绑的就是这个文件——**量宽度和渲画面都要用
#: 仓库里这一份**，拿系统字体渲出来的和封面对不上。
BRAND_FONT = "SmileySans-Oblique.ttf"

#: 落位，就是封面 `.head` 的 `left` / `top`。⚠️ 纵向要**在这个基础上再让开顶部
#: 那条带**（见 `watermark_xy`）——封面顶上是空的，播放时可能压着顶栏。
WATERMARK_LEFT = 70
WATERMARK_TOP = 44

#: 副标题那一行，就是封面 `.topic`：
#:
#:     .brandlines{gap:2px}
#:     .topic{font-family:'TL Oppo Label'; font-size:27px;
#:            letter-spacing:1px; color:muted-foreground}
#:
#: ⚠️ **账号所有者 2026-09-01：「副标题不要消失啊」。** 第一版角标只搬了台头的
#: 第一行，封面第二行那句（这条片子是「她把过去穿在身上」）在正片里整个没了
#: ——而「用封面上的 logo 和位置」要的是**那一块**，不是那一行。
TOPIC_FONT = str(UPRIGHT_DIR / "TLOppoLabel.ttf")
TOPIC_TEXT_PX = 27
#: 封面副标题色：2026-12-01 灰绿家族定版，原 #dcefe4 并入 token `muted-foreground`
#: （值变化，副标题暗一档；对比图量过：差异仅 topic 行、对比 14.63:1）。
#: **封面 `.topic` 和角标副标题共用这一个出处**（`versus_poster.TOPIC_FG`
#: 从这儿 import），写两份必分叉。
TOPIC_HEX = DARK["muted-foreground"]
TOPIC_COLOUR = rgb(TOPIC_HEX)   # (207, 230, 216)

#: ⚠️ **三块墨离 `.head` 顶边多远，全是从真封面量的**——CSS 那头是行高和字体的
#: ascent 算出来的，PIL 这边只能量。真封面（`.head{top:44px}`）：球标墨 y64~111、
#: 主行墨 y47~83、副标题墨 y100~124。**判据拿真封面比，不是比这三个数。**
#:
#: ⚠️ 球标之所以比主行低这么多，是因为封面的 `.brandwrap` 是 `align-items:center`
#: 而 `.brandlines` 有**两行**——球标压的是两行的中线。所以这三个数是一套，
#: 少画一行就要跟着重量（没有副标题时走 `_single_line_icon_top`）。
BRAND_ICON_INK_TOP_PX = 18
BRAND_INK_TOP_PX = 3
TOPIC_INK_TOP_PX = 56

#: ⚠️⚠️ **阴影不是装饰，是这条能压在任何画面上的前提**——量出来的：
#: 「网球时差」这几个字是近白的（`#f4fbf7`），压在**纯白**上（白球衣、亮天空、
#: 浅色看台）**整个消失**，只剩球标。四种最坏的底各渲一版并排比过。
#:
#: ⚠️ **封面那份 `text-shadow:0 2px 12px rgba(0,0,0,.6)` 不能照抄**，因为它
#: **依赖一个播放时不存在的前提**：封面顶上那条带被 `.scrim` 压暗着（CLAUDE.md
#: 「上下两头必须留着：台头压在顶上、比分板压在底下」），字是压在暗底上的；
#: 而播放画面上那一块可能是纯白。这正是本仓库记过的「抄了规则，没抄它依赖的
#: 前提」——所以这儿的阴影比封面的重，数是在纯白上量出来的，不是抄的。
#: **别为了「和封面一模一样」把它调回 .6，也别为了「干净」去掉。**
#:
#: ⚠️ **2026-09-27 收紧了：6/180 → 3/140**（评审 Q11，见下面的描边）。可读性
#: 从此主要靠那 2px 墨绿描边，阴影只负责把字从忙背景里再托出来一点——6px 那团
#: 软雾在白底上把整块染成一片灰（「脏」），3px 贴着笔画走。四档并排比过
#: （现状 / 描边＋6/180 / 描边＋4/150 / 描边＋3/140，白、米、天空、两帧实拍），
#: 取最紧的那档：`scratchpad/ui/after/ui-reel-cover-watermark/q11_badge_variants.jpg`。
WATERMARK_SHADOW_BLUR = 3
WATERMARK_SHADOW_ALPHA = 140

#: ⭐ **2026-09-27 账号所有者选的（评审 Q11 方案 A）：文字加 2px 墨绿描边、
#: 阴影收紧。** 来路：剪辑片的常驻角标压在白色/米色画面上文字几乎看不见
#: （评审 `sim_watermark_bright.jpg`）——上面那层阴影是一团 6px 的软雾，
#: 亮底上只把字周围染灰，字的边缘本身还是近白贴近白。描边给每一笔一条
#: 实边（和字幕同一个办法），阴影就不必再靠「糊得大」来撑可读性。
#:
#: - 描边色是 token 的深底 `background`（#04120d，墨绿），不是纯黑——和封面、
#:   字幕的墨同一支
#: - **只描字，不描球标**：球标是品牌绿实心圆，天然和白底有对比
#: - 描边**先画、字后画**（两遍）：逐字排的时候每个字各带描边一起画，后一个字
#:   的描边会压到前一个字的笔画上
WATERMARK_TEXT_STROKE_PX = 2

#: 阴影往四周溢出，所以 PNG 比 logo 本身大一圈。`overlay` 给的是 **PNG 的**
#: 左上角，所以贴的时候要把这一圈减掉，logo 才真的落在封面那个位置上。
#: 描边往外又多出 `WATERMARK_TEXT_STROKE_PX`，阴影是从描边外沿起模糊的——
#: 两样都得装进这一圈，不然最外那一丝阴影被 PNG 的边切掉。
WATERMARK_SHADOW_PAD = WATERMARK_SHADOW_BLUR * 3 + WATERMARK_TEXT_STROKE_PX


def brand_label(column: str) -> str:
    """台头那一行字，和封面 `<span class=brand>网球时差 · {column}</span>` 一样。"""
    return f"网球时差 · {column}".strip(" ·")


def brand_watermark(dest: Path, column: str, topic: str = "") -> Path:
    """PIL 渲常驻角标（透明底）：封面台头那一块 ＋ 一层软阴影。

    `topic` 是封面台头的**第二行**（`cover.topic`）。⚠️ 账号所有者
    2026-09-01：「**副标题不要消失啊**」——不给它，正片里就只剩第一行，而封面上
    是两行。⚠️ 空字符串是**显式的「这条片子没有副标题」**（封面那边同样是
    `if topic` 才渲），这时球标改成和唯一那一行居中。

    只贴在**正片区间**——封面自己就印着这一块，品牌片尾整屏是这个 logo，
    两处再压一遍是把同一个标识说三遍。范围怎么卡由调用方决定（竖版短片靠
    split 出来的那三段，赛后开麦靠这条链只管 body）。
    """
    from PIL import Image, ImageDraw, ImageFilter, ImageFont  # noqa: PLC0415

    root = Path(__file__).resolve().parents[3]
    icon = Image.open(root / "assets" / "logo" / "brand" / BRAND_ICON)
    icon = icon.convert("RGBA").resize(
        (BRAND_ICON_PX, BRAND_ICON_PX), Image.LANCZOS)
    probe = ImageDraw.Draw(Image.new("RGBA", (4, 4)))

    def lay(text: str, fname: str, size: int):
        """一行字：逐字排（封面有 `letter-spacing:1px`，PIL 整串画是不带的），
        回 (每个字的步进, 墨的 bbox, 这一行的墨宽)。"""
        f = ImageFont.truetype(str(root / "assets" / "fonts" / fname), size)
        adv = [probe.textlength(ch, font=f) + BRAND_TRACKING_PX for ch in text]
        return f, adv, probe.textbbox((0, 0), text, font=f), int(round(sum(adv)))

    head = brand_label(column)
    hf, hadv, hbox, hw = lay(head, BRAND_FONT, BRAND_TEXT_PX)
    sub = str(topic or "").strip()
    sf = sadv = sbox = None
    sw = 0
    if sub:
        sf, sadv, sbox, sw = lay(sub, TOPIC_FONT, TOPIC_TEXT_PX)
        sw = round(sw * UPRIGHT_WIDTH / 100)

    # **纵向按封面量到的那三个数摆**，坐标都相对 `.head` 的顶边（也就是这张
    # PNG 的内容框顶边）。没有副标题时封面只有一行，球标改成和它居中。
    icon_inset = icon.split()[3].getbbox()[1]      # 球标 PNG 自带的透明留白
    icon_ink_top = (BRAND_ICON_INK_TOP_PX if sub
                    else BRAND_INK_TOP_PX + (hbox[3] - hbox[1]) // 2
                    - (BRAND_ICON_PX - icon_inset * 2) // 2)
    icon_top = icon_ink_top - icon_inset
    bottoms = [icon_top + icon.height, BRAND_INK_TOP_PX + (hbox[3] - hbox[1])]
    if sub:
        bottoms.append(TOPIC_INK_TOP_PX + (sbox[3] - sbox[1]))
    block_h, block_w = max(bottoms), icon.width + BRAND_GAP_PX + max(hw, sw)

    pad = WATERMARK_SHADOW_PAD
    big = Image.new("RGBA", (block_w + pad * 2, block_h + pad * 2), (0, 0, 0, 0))
    big.paste(icon, (pad, pad + icon_top), icon)
    left = pad + icon.width + BRAND_GAP_PX
    # 只缩放副标题的透明文字层。图标、主标题、阴影与布局坐标保持原比例。
    topic_layer = Image.new("RGBA", (round((big.width - left) * 100 / UPRIGHT_WIDTH), big.height))
    lines = [(text, font, advances, pad + ink_top - box[1], colour)
             for text, font, advances, box, ink_top, colour in (
                 (head, hf, hadv, hbox, BRAND_INK_TOP_PX, BRAND_COLOUR),
                 (sub, sf, sadv, sbox, TOPIC_INK_TOP_PX, TOPIC_COLOUR))
             if text]
    # 两遍：先整块描边，再整块填字（见 `WATERMARK_TEXT_STROKE_PX`）
    stroke = STROKE_COLOUR + (255,)
    for pass_ in ("stroke", "fill"):
        for text, font, advances, y, colour in lines:
            draw = ImageDraw.Draw(topic_layer if font is sf else big)
            x = 0 if font is sf else left
            for ch, adv in zip(text, advances):
                if pass_ == "stroke":
                    draw.text((x, y), ch, font=font, fill=stroke,
                              stroke_width=WATERMARK_TEXT_STROKE_PX,
                              stroke_fill=stroke)
                else:
                    draw.text((x, y), ch, font=font, fill=colour + (255,))
                x += adv

    if sub:
        big.alpha_composite(topic_layer.resize((big.width - left, big.height),
                                               Image.Resampling.LANCZOS), (left, 0))

    # 阴影 ＝ 整块自己的 alpha 模糊之后压成黑。乘 1.7 再截顶，是为了让笔画
    # **内部**的影子够实——纯高斯出来的中心太淡，白底上仍然吃掉那几个字。
    blurred = big.split()[3].filter(
        ImageFilter.GaussianBlur(WATERMARK_SHADOW_BLUR))
    shadow = Image.new("RGBA", big.size, (0, 0, 0, 0))
    shadow.putalpha(blurred.point(
        lambda v: min(WATERMARK_SHADOW_ALPHA,
                      round(v * WATERMARK_SHADOW_ALPHA / 255 * 1.7))))
    Image.alpha_composite(shadow, big).save(dest)
    return dest


def watermark_xy(top_offset: int) -> tuple[int, int]:
    """那张 PNG 的左上角坐标（阴影那一圈已经减掉）。

    横向就是封面的 `left:70px`；纵向是封面的 `top:44px` **再让开顶部被占掉的
    那一段**——`top_offset` 由调用方按自己的版式给：顶栏的带、实色顶带、或者
    0（顶上是空的，这时落位和封面逐像素相同）。不让开的话角标压在顶栏的字上，
    而那**不报错**，只是两样东西叠在一起。
    """
    return (WATERMARK_LEFT - WATERMARK_SHADOW_PAD,
            top_offset + WATERMARK_TOP - WATERMARK_SHADOW_PAD)


#: 这几个栏目**不画左上角那块常驻角标**。
#:
#: 账号所有者 2026-09-02 先撤掉了「赛场之上」：「**赛场之上视频就不要加左上角
#: 的栏目信息了。因为下面已经有了**」——来路是同一帧上「网球时差 · 赛场之上」
#: 印了两遍（角标一遍，底带的品牌脚注又一遍）。随后又一句「**以后赛后开麦也
#: 不要左上角的栏目标题和副标题**」，把采访线一起包了进来。
#:
#: ⚠️ **拿掉的是整块**（球标 ＋ 「网球时差 · 栏目」 ＋ 副标题），不是只拿掉
#: 中间那一行：账号所有者指的是那个角。只删中间会剩下「一个球标 ＋ 一句没有
#: 主语的副标题」——那是个谁都没要求过的新版式。所以 2026-09-01 那条「副标题
#: 不要消失啊」在这两个栏目上跟着这一块一起撤掉，别的栏目一个字没动。
#:
#: ⚠️ **名单在这儿，不在任一条出片线里**：这是同一条规矩管两条线，写两处必
#: 分叉，而分叉的样子是**其中一条线又把角标画回来了**，没有任何东西会报错。
#: 上面那条「出处只许有一处」的判据（从这个模块实际定义的大写名字自己推）
#: 因此自动开始保护它——谁在工具里再赋一次同名的值，当场红。
#:
#: ⚠️ **只按栏目分，不按 layout 分**：按 layout 分的样子是「同一个栏目的片子
#: 一半有角标一半没有」，而读者认的是栏目不是版式。
#:
#: ⚠️⚠️ **这条规矩自带一个代价，两条线上的分量还不一样，别让它变成静默的：**
#:
#: - **赛场之上**：底带脚注（`BAND_FOOT_LABEL`）只在带式 ＋ 有顶栏时才渲，
#:   而带式是美网期间的规矩——一旦回到全出血版式，正片区间就一个品牌标识都
#:   没有了（封面和品牌片尾照旧有）。
#: - **赛后开麦**：这条线**根本没有底带脚注**（`BAND_FOOT_LABEL` 在
#:   `build_interview_clip.py` 里零命中）。逐帧量过 `monfils-vallejo-…`：
#:   顶栏那 150px 只有赛事和赛果、底下那条带只有双语字幕，两处都不带品牌。
#:   所以拿掉角标之后，**正片区间（这条片子里是全片的 94%）一个品牌标识都
#:   不剩**，只有封面那 1.8 秒和品牌片尾还有。
#:
#: 这是账号所有者要的取舍，不是漏了——两条线的 render 都会**把这句话打进
#: 日志**（「这个栏目不画」和「渲角标那一步没走到」在成片上长得一模一样，
#: 而后者是个真 bug）。
WATERMARK_OFF_COLUMNS = frozenset({"赛场之上", "赛后开麦"})


def column_wants_watermark(column: str, *, default: str) -> bool:
    """这个栏目画不画左上角的常驻角标。见 `WATERMARK_OFF_COLUMNS`。

    ⚠️ **空栏目名按 `default` 算，而两条线的缺省不是同一个**（竖版短片是
    「赛场之上」，赛后开麦是「赛后开麦」）——所以缺省由调用方给，名单在这儿。
    不这样的话，直接拿 `""` 调它会得到「要画」，而管线里那个空值其实是各自的
    缺省栏目，两条线都恰好在名单里。
    """
    return (str(column or "").strip() or default) not in WATERMARK_OFF_COLUMNS
