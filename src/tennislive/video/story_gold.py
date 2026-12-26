"""网球有故事 · 深蓝金字版。规范 01 §7A，对照 09 §7B。"""
from __future__ import annotations

from ..design_tokens import STORY_GOLD as PALETTE
from ..zh.players import PLAYER_ZH

SIZE = (1080, 1440)
FPS = 25
VOICE = "zh-CN-YunjianNeural"
REFERENCE = "draper-next-round-2026-gold"


def versus(first: str, second: str) -> str:
    """Unknown names require an editorial translation before export."""
    return f"{PLAYER_ZH[first]} VS {PLAYER_ZH[second]}"


def court_svg() -> str:
    """Fixed, text-free backplate. Composite timed foreground elements separately."""
    p = PALETTE
    return f"""<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 1080 1440"
 width="1080" height="1440">
<defs><radialGradient id="courtLight" cx="85%" cy="46%" r="86%">
<stop stop-color="{p['light']}"/><stop offset="1" stop-color="{p['background']}"/>
</radialGradient></defs>
<rect width="1080" height="1440" fill="url(#courtLight)"/>
<g stroke="{p['court']}" stroke-width="7" fill="none" opacity=".84">
<path d="M0 1019L1080 469 M0 1114L1080 546
 M463 1440L1080 1049 M622 1440L1080 1139
 M0 1195L280 1440 M351 929L738 1268 M544 1099L1080 789
 M207 1378L233 1363"/>
</g>
<path d="M674 577L1120 990V1058L674 640Z" fill="{p['shadow']}" opacity=".58"/>
<path d="M674 640V577L1120 990M942 825V886" stroke="{p['net']}"
 stroke-width="6" fill="none"/></svg>"""


def media_issues(probe: dict, *, master: bool) -> list[str]:
    """Use ffprobe JSON on the master or an original landscape match clip."""
    from fractions import Fraction

    streams = probe.get("streams", [])
    video = next((s for s in streams if s.get("codec_type") == "video"), {})
    size = video.get("width", 0), video.get("height", 0)
    if not master:
        return [] if size[0] >= 1920 and size[1] >= 1080 else ["需要横版高清比赛原片"]
    issues = [] if size == SIZE else ["成片画幅不符"]
    try:
        rate = Fraction(video.get("avg_frame_rate") or video.get("r_frame_rate", "0"))
    except (ValueError, ZeroDivisionError):
        rate = 0
    if rate != FPS:
        issues.append("成片帧率不符")
    if not any(s.get("codec_type") == "audio" for s in streams):
        issues.append("成片缺少音轨")
    return issues


def shot_layout(kind: str, *, needs_full_court: bool = False) -> str:
    """Decide per shot, including every cut away from a rally. See 01 §7A."""
    if kind in {"ranking", "stats", "event_info"}:
        return "data_card"
    if kind == "rally" and needs_full_court:
        return "court_inset"
    return "full_bleed"


def portrait_crop(width: int, height: int, *, center_x: float = 0.5,
                  center_y: float = 0.5) -> tuple[int, int, int, int]:
    """Fixed source rectangle (x, y, w, h). Resize once to SIZE, then draw labels."""
    unit = min(width // 3, height // 4)
    if unit < 1 or not (0 <= center_x <= 1 and 0 <= center_y <= 1):
        raise ValueError("Invalid source size or focal point")
    w, h = 3 * unit, 4 * unit
    x = min(width - w, max(0, round(width * center_x - w / 2)))
    y = min(height - h, max(0, round(height * center_y - h / 2)))
    return x, y, w, h
