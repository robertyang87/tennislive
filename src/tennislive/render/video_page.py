"""A video landing page that keeps the approved publication cover visible."""

from __future__ import annotations

import html

from ..design_tokens import DARK as _DARK, SCORE as _SCORE

# 落地页的颜色出处（P4 WP5 旁支）：值来自 design_tokens，不在本文件写字面色。
_BG = _DARK["background"]
_FG = _DARK["foreground"]
_PRIMARY = _DARK["primary"]
_INK = _SCORE["ink"]


def video_page(*, title: str, video_url: str, poster_url: str) -> str:
    """Use the rendered cover itself; never reconstruct its typography here."""
    title, video_url, poster_url = map(html.escape, (title, video_url, poster_url))
    return f'''<!doctype html>
<html lang="zh-CN"><head><meta charset="utf-8">
<meta name="viewport" content="width=device-width,initial-scale=1,viewport-fit=cover">
<title>{title} · 网球时差</title>
<meta property="og:title" content="{title}">
<meta property="og:image" content="{poster_url}">
<meta name="theme-color" content="{_BG}">
<style>
*{{box-sizing:border-box}}html,body{{margin:0;background:{_BG};color:{_FG}}}
body{{font-family:-apple-system,'PingFang SC',sans-serif}}
main{{width:min(100%,680px);margin:auto}}.player{{position:relative}}[hidden]{{display:none!important}}
video{{display:block;width:100%;aspect-ratio:3/4;object-fit:contain;background:{_BG}}}
.cover{{position:absolute;inset:0;width:100%;height:100%;border:0;padding:0;background:{_BG};cursor:pointer}}
.cover img{{display:block;width:100%;height:100%;object-fit:contain}}
.play{{position:absolute;left:50%;top:50%;transform:translate(-50%,-50%);display:grid;place-items:center;width:64px;height:64px;border-radius:50%;background:{_BG}70;backdrop-filter:blur(8px);border:1px solid {_INK}70;color:white}}
.cover:focus-visible{{outline:3px solid {_PRIMARY};outline-offset:-3px}}
nav{{display:flex;justify-content:center;padding:20px 16px max(24px,env(safe-area-inset-bottom))}}
a{{color:#d3ddcf;font-size:14px;text-underline-offset:4px}}
</style></head><body><main><div class="player">
<video controls playsinline webkit-playsinline preload="none" poster="{poster_url}" aria-label="{title}">
<source src="{video_url}" type="video/mp4">
你的浏览器暂不支持播放视频，请打开下方原视频。
</video><button class="cover" aria-label="播放：{title}"><img src="{poster_url}" alt="{title}">
<span class="play" aria-hidden="true"><svg width="24" height="28" viewBox="0 0 24 28"><path d="M4 2L23 14L4 26Z" fill="currentColor"/></svg></span></button>
</div><nav><a href="{video_url}" download>下载原视频</a></nav>
</main><script>
const video=document.querySelector('video'),cover=document.querySelector('.cover');
cover.addEventListener('click',()=>{{cover.hidden=true;video.play().catch(()=>{{cover.hidden=false}})}});
video.addEventListener('ended',()=>{{cover.hidden=false}});
</script></body></html>'''
