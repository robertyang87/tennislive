"""网页渲染共用基建：字体内嵌、资源 data URI、Chromium 定位与多页截图。

2026-12-01 自 `render/webcards.py` 与 `render/cards.py` 迁出（P4-H）：
晨报 deck 层经所有者裁决整层删除（SUN-2026-114～117 改记「已删除」），
这批底座被 explainer / 片尾页 / 采访片等在役线共用，按 06 §84
「共用底座」口径独立成模块、全部引用改指此处，原模块不留垫片。

- `_font_css`：子集字体 base64 内嵌（封面与成片比分数字同源的出处）
- `_b64` / `_asset_image_uri` / `_flag_uri` / `_icon_uri` / `_icon_html`：资源内嵌
- `_find_font`：Pillow 侧系统 CJK 字体定位（原 `cards.py`）
- `_chromium_executable`：转调 `tennislive.chromium.find_chromium`
- `_screenshot_pages` + `_SHED_STAT_ROWS_JS`：一次会话多页截图与渲染后收行
"""

# design-tokens: enforced
from __future__ import annotations

import base64
import html
import logging
import os
from functools import lru_cache
from pathlib import Path

from ..zh.countries import country_iso2

logger = logging.getLogger(__name__)

W, H = 1080, 1440
ASSETS = Path(__file__).resolve().parents[3] / "assets"

# ---------- 资源内嵌（自包含 HTML，避免 file:// 子资源限制） ----------

@lru_cache(maxsize=32)
def _b64(path: Path) -> str | None:
    try:
        return base64.b64encode(path.read_bytes()).decode()
    except OSError:
        return None

def _asset_image_uri(path: Path) -> str | None:
    data = _b64(path)
    if not data:
        return None
    suffix = path.suffix.lower()
    mime = "image/jpeg" if suffix in (".jpg", ".jpeg") else "image/png"
    return f"data:{mime};base64,{data}"

@lru_cache(maxsize=1)
def _font_css() -> str:
    css = []
    faces = [
        ("Barlow Condensed", 500, "BarlowCondensed-Medium.ttf"),
        ("Barlow Condensed", 600, "BarlowCondensed-SemiBold.ttf"),
        ("Barlow Condensed", 700, "BarlowCondensed-Bold.ttf"),
        # 子集化的思源字体（tools/build_fonts.py 产出），本地与 CI 渲染一致
        ("TL Serif SC", 900, "NotoSerifSC-Black-sub.ttf"),
        ("TL Sans SC", 700, "NotoSansSC-Bold-sub.ttf"),
        ("TL Sans SC", 400, "NotoSansSC-Regular-sub.ttf"),
    ]
    for family, weight, fname in faces:
        b = _b64(ASSETS / "fonts" / fname)
        if b:
            css.append(
                f"@font-face{{font-family:'{family}';font-weight:{weight};"
                f"src:url(data:font/ttf;base64,{b}) format('truetype');}}"
            )
    # 赛果速递 / 焦点复盘的比分数字（见 CSS 里"柔和内容色"那一段）。
    # woff2、拉丁子集，两个字重加起来 37KB。
    for weight in (500, 600):
        b = _b64(ASSETS / "fonts" / f"Montserrat-latin-{weight}.woff2")
        if b:
            css.append(
                f"@font-face{{font-family:'TL Numeral';font-weight:{weight};"
                f"src:url(data:font/woff2;base64,{b}) format('woff2');}}"
            )
    # ⭐ 比分数字专用的三档字重（`tools/build_fonts.py` 的 SCORE_BUILDS 产出）。
    # **只装 ASCII ＋ 全角括号，三个文件加起来约 200 KB**——上面那几档 CJK 全集
    # 是 3 MB 一档，而 `_font_css` 会把每一档 base64 内联进**每一张卡**。
    # ⚠️ 它和 libass 读的是**同一批文件**（`fontsdir=assets/fonts`），所以封面
    # 和成片里的比分数字从此一定是同一副样子，也不再依赖机器上装了哪个 apt 包。
    for weight, fname in ((300, "TLScore-Light.ttf"), (400, "TLScore-Regular.ttf"),
                          (700, "TLScore-Bold.ttf")):
        b = _b64(ASSETS / "fonts" / fname)
        if b:
            css.append(
                f"@font-face{{font-family:'TL Score';font-weight:{weight};"
                f"src:url(data:font/ttf;base64,{b}) format('truetype');}}"
            )
    display_font = _b64(ASSETS / "fonts" / "SmileySans-Oblique.woff2")
    if display_font:
        css.append(
            "@font-face{font-family:'TL Display SC';font-weight:400;"
            f"src:url(data:font/woff2;base64,{display_font}) format('woff2');}}"
        )
    return "\n".join(css)

def _flag_uri(country: str | None) -> str | None:
    iso2 = country_iso2(country)
    if not iso2:
        return None
    b = _b64(ASSETS / "flags" / f"{iso2.lower()}.png")
    return f"data:image/png;base64,{b}" if b else None

def _icon_uri(name: str) -> str | None:
    b = _b64(ASSETS / "icons" / f"{name}.svg")
    return f"data:image/svg+xml;base64,{b}" if b else None

def _icon_html(name: str, *, alt: str = "") -> str:
    uri = _icon_uri(name)
    if not uri:
        return ""
    return f'<img class="ui-icon" src="{uri}" alt="{html.escape(alt)}"/>'


# ---------- Pillow 侧字体定位（原 cards.py） ----------

_FONT_CANDIDATES = [
    ("/usr/share/fonts/opentype/noto/NotoSansCJK-Regular.ttc", 2),
    ("/usr/share/fonts/truetype/noto/NotoSansCJK-Regular.ttc", 2),
    ("/usr/share/fonts/opentype/noto/NotoSansCJKsc-Regular.otf", 0),
    ("/usr/share/fonts/noto-cjk/NotoSansCJK-Regular.ttc", 2),
    ("/usr/share/fonts/truetype/wqy/wqy-zenhei.ttc", 0),
    ("/System/Library/Fonts/PingFang.ttc", 0),
    ("C:/Windows/Fonts/msyh.ttc", 0),
]

_BOLD_CANDIDATES = [
    ("/usr/share/fonts/opentype/noto/NotoSansCJK-Bold.ttc", 2),
    ("/usr/share/fonts/truetype/noto/NotoSansCJK-Bold.ttc", 2),
    ("/usr/share/fonts/opentype/noto/NotoSansCJKsc-Bold.otf", 0),
    ("/usr/share/fonts/noto-cjk/NotoSansCJK-Bold.ttc", 2),
]

class FontNotFoundError(RuntimeError):
    pass

def _find_font(bold: bool = False) -> tuple[str, int]:
    env = os.environ.get("TENNISLIVE_FONT_BOLD" if bold else "TENNISLIVE_FONT")
    if env and Path(env).exists():
        return env, 0
    # 无环境变量时按"系统完整 CJK 字体 → 仓库自带 NotoSansSC 子集"排序。
    # assets/fonts/ 里还有 Latin-only 的 BarlowCondensed（字母序排在 Noto
    # 之前），早前的 "*" 泛匹配会把它当成默认正文字体，中文全部渲染成
    # 豆腐块（2026-07-25 实测）——Latin-only 字体绝不能排在 CJK 字体前面。
    candidates = list(_BOLD_CANDIDATES if bold else _FONT_CANDIDATES)
    project_fonts = Path(__file__).resolve().parents[3] / "assets" / "fonts"
    if project_fonts.is_dir():
        pattern = "NotoSansSC-Bold*" if bold else "NotoSansSC-Regular*"
        for f in sorted(project_fonts.glob(pattern)):
            if f.suffix.lower() in (".ttf", ".otf", ".ttc"):
                candidates.append((str(f), 0))
    for path, idx in candidates:
        if Path(path).exists():
            return path, idx
    if bold:
        return _find_font(bold=False)
    raise FontNotFoundError(
        "找不到中文字体。请安装 fonts-noto-cjk（Ubuntu: sudo apt install fonts-noto-cjk）"
        "或设置 TENNISLIVE_FONT 环境变量指向一个 .ttf/.otf/.ttc 字体文件。"
    )


# ---------- 截图 ----------

def _chromium_executable() -> str | None:
    """找 Chromium 只有一份出处：`tennislive.chromium.find_chromium`。"""
    from tennislive.chromium import find_chromium  # noqa: PLC0415
    return find_chromium(ask_playwright=False)


# 技术对比放得下几行，取决于它上方的头条句折了几行——那是文本，长度不固定，
# 在 Python 侧算不准。2026-07-25 的成品就是这样：行数已经砍到上限 4，第四行
# 仍在中间被裁断，而 .frame 的 overflow:hidden 把这件事悄悄吃掉了。
#
# 所以改成渲染后按实测收行：量出正文底边与页脚的距离，不够就丢一行，直到放得下。
# 丢的是 data-rank 最大的那行（最次要的补充项），不是碰巧排在最后的那行。
# 收到只剩一行时整块撤掉——一行对比说明不了胜负，不如把版面还给"编辑锐评"。

_SHED_STAT_ROWS_JS = """() => {
  const poster = document.querySelector('.poster:not(.cover)');
  if (!poster) return {dropped: 0, overflow: 0};
  const footer = poster.querySelector(':scope > .footer');
  const limit = (footer ? footer.getBoundingClientRect().top : poster.getBoundingClientRect().bottom) - 12;
  const contentBottom = () => {
    const flow = Array.from(poster.children).filter((node) => {
      if (node === footer) return false;
      const style = getComputedStyle(node);
      return style.position !== 'absolute' && style.display !== 'none';
    });
    return Math.max(
      poster.getBoundingClientRect().top,
      ...flow.map((node) => node.getBoundingClientRect().bottom),
    );
  };
  let dropped = 0;
  const grid = poster.querySelector('.compare-grid');
  if (grid) {
    const leastImportant = () => {
      const rows = Array.from(grid.querySelectorAll('.compare-row'));
      if (!rows.length) return null;
      return rows.reduce((worst, row) =>
        Number(row.dataset.rank || 99) >= Number(worst.dataset.rank || 99) ? row : worst
      );
    };
    while (contentBottom() > limit) {
      const rows = grid.querySelectorAll('.compare-row');
      if (rows.length <= 2) break;
      const row = leastImportant();
      if (!row) break;
      row.remove();
      dropped += 1;
    }
    if (contentBottom() > limit) {
      const head = grid.previousElementSibling;
      if (head && head.classList.contains('compare-head')) head.remove();
      dropped += grid.querySelectorAll('.compare-row').length;
      grid.remove();
    }
  }
  return {dropped: dropped, overflow: Math.max(0, Math.round(contentBottom() - limit))};
}"""



def _assets_shell(body: str, theme: str) -> str:
    """碎片 body 的最小外壳：字体 CSS + 1080x1440 画布 + 主题类切换。

    原 `webcards._shell` 还注入晨报 deck 的整套 `_CSS` 与球场线稿，那些已随
    deck 层删除（SUN-2026-114）。`_screenshot_pages` 的存活调用方都传完整
    HTML 文档（完整文档直接放行、不走外壳），碎片只剩这层兜底。
    """
    light = "true" if theme == "light" else "false"
    daily = "true" if theme == "daily" else "false"
    return (
        f'<!DOCTYPE html><html><head><meta charset="utf-8"><style>{_font_css()}\n'
        f"html,body{{margin:0;width:{W}px;height:{H}px;}}</style></head>"
        f"<body>{body}"
        f"<script>document.documentElement.classList.toggle('light', {light});"
        f"document.documentElement.classList.toggle('daily', {daily});</script>"
        "</body></html>"
    )


def _screenshot_pages(pages: list[tuple[str, str]], theme: str):
    """一次浏览器会话渲染多页，返回 [(kind, PIL.Image)]（2x 超采样）."""
    import io

    from PIL import Image
    from playwright.sync_api import sync_playwright

    out = []
    with sync_playwright() as p:
        from tennislive.chromium import launch_chromium  # noqa: PLC0415
        browser = launch_chromium(p)
        try:
            for kind, body in pages:
                # A fresh page per card prevents Chromium from carrying scroll
                # restoration state from a taller preceding document.
                page = browser.new_page(
                    viewport={"width": W, "height": H}, device_scale_factor=2
                )
                try:
                    # 知识帖改用解说片那套图片优先的卡之后，body 已经是一份完整
                    # 的 HTML 文档（`explainer._slide_html` 自带 <style>），
                    # 再套一层 `_shell` 会把它塞进另一套 CSS 里。样式只有一份，
                    # 所以这里放行完整文档，别复制第二套卡片 CSS 出来维护。
                    doc = body if body.lstrip().startswith("<!DOCTYPE") else _assets_shell(body, theme)
                    page.set_content(doc)
                    page.wait_for_function(
                        "document.fonts.status === 'loaded'", timeout=15000
                    )
                    page.wait_for_function(
                        "Array.from(document.images).every(img => img.complete)",
                        timeout=15000,
                    )
                    page.evaluate("window.scrollTo(0, 0)")
                    shed = page.evaluate(_SHED_STAT_ROWS_JS) or {}
                    if shed.get("dropped"):
                        logger.info(
                            "%s 页版面不足，收掉 %d 行技术对比", kind, shed["dropped"]
                        )
                    # 收完行仍然溢出说明是别处撑高了版面。.frame 的
                    # overflow:hidden 会把它悄悄裁掉，所以这里必须留下痕迹。
                    if shed.get("overflow"):
                        logger.warning(
                            "%s 页正文仍超出页脚 %dpx，成品会被裁切",
                            kind,
                            shed["overflow"],
                        )
                    layout = page.evaluate(
                        """() => {
                          const poster = document.querySelector('.poster.knowledge-page:not(.cover)');
                          if (!poster) return null;
                          const footer = poster.querySelector(':scope > .footer');
                          const footerTop = footer ? footer.getBoundingClientRect().top : 1440;
                          const flow = Array.from(poster.children).filter((node) => {
                            if (node === footer) return false;
                            const style = getComputedStyle(node);
                            return style.position !== 'absolute' && style.display !== 'none';
                          });
                          const maxBottom = Math.max(
                            poster.getBoundingClientRect().top,
                            ...flow.map((node) => node.getBoundingClientRect().bottom),
                          );
                          const photo = poster.querySelector('[data-photo-layout="inner-hero"]');
                          const overflow = Array.from(poster.querySelectorAll(
                            '.official-step,.knowledge-moment,.knowledge-fact-card,' +
                            '.event-note,.knowledge-question'
                          )).filter((node) => node.scrollHeight > node.clientHeight + 2)
                            .map((node) => node.className);
                          return {
                            photoHeight: photo ? photo.getBoundingClientRect().height : 0,
                            footerTop,
                            maxBottom,
                            posterScrollHeight: poster.scrollHeight,
                            documentScrollHeight: document.documentElement.scrollHeight,
                            overflow,
                          };
                        }"""
                    )
                    if layout:
                        if layout["photoHeight"] and layout["photoHeight"] < 475:
                            raise RuntimeError(
                                f"{kind} 页内图实际高度仅 {layout['photoHeight']:.0f}px"
                            )
                        if layout["maxBottom"] > layout["footerTop"] - 12:
                            raise RuntimeError(
                                f"{kind} 页正文与页脚重叠："
                                f"content={layout['maxBottom']:.0f}, footer={layout['footerTop']:.0f}"
                            )
                        if layout["posterScrollHeight"] > H + 2 or layout["documentScrollHeight"] > H + 2:
                            raise RuntimeError(f"{kind} 页内容超出 {H}px 画布")
                        if layout["overflow"]:
                            raise RuntimeError(
                                f"{kind} 页文本块溢出：{', '.join(layout['overflow'])}"
                            )
                    # Full-page capture always starts at document coordinates 0,0.
                    # Fixed clips have shown intermittent viewport offsets on CI.
                    shot = page.screenshot(type="png", full_page=True)
                    img = Image.open(io.BytesIO(shot)).convert("RGB")
                    if img.height > img.width * H / W:
                        img = img.crop((0, 0, img.width, round(img.width * H / W)))
                    if img.size != (W, H):
                        img = img.resize((W, H), Image.LANCZOS)
                    out.append((kind, img))
                finally:
                    page.close()
        finally:
            browser.close()
    return out
