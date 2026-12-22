"""Multi-source visual discovery for knowledge cards.

授权信息（许可名 / 作者 / 来源 URL）全程记录进 manifest 与 credits，但绝不作为
检索闸门：候选只按精准匹配（人物 / 年份 / 赛事地点）与画质评选。发布前的
权利判断由人工检验环节负责。
"""

from __future__ import annotations

import base64
import hashlib
import html
import json
import os
import re
from concurrent.futures import ThreadPoolExecutor
from dataclasses import asdict, dataclass, replace
from datetime import datetime, timedelta, timezone
from html.parser import HTMLParser
from pathlib import Path
from urllib.parse import (
    parse_qsl,
    quote_plus,
    unquote,
    urlencode,
    urljoin,
    urlparse,
    urlunparse,
)
from xml.etree import ElementTree
from zoneinfo import ZoneInfo

import requests
from PIL import Image

from ..models import Match
from ..render.rating import has_editorial_heat, is_headline_match, is_headline_player
from ..render.tournament_story import TournamentStory
from ..video.official import (
    ATP_YOUTUBE_CHANNEL_ID,
    ATP_YOUTUBE_FEED,
    parse_official_youtube_feed_entries,
)
from ..video.pipeline import VideoPipelineError
from .visual_quality import assess_cover_image, classify_cover_scene


_UA = "tennislive/1.0 visual-research (github.com/robertyang87/tennislive)"
# 许可字段缺失/无法核验时记录用的占位值：授权只记录，不参与筛选。
_LICENSE_UNVERIFIED = "unverified"
_PAGES = ("story", "explainer", "today")
_NEGATIVE_PERSON_TERMS = {
    "scoreboard", "results", "bracket", "stadium", "arena",
    "ball", "logo", "poster", "ticket", "building", "map",
}
_WATERMARK_LIBRARY_TERMS = {
    "gettyimages", "getty images", "alamy", "shutterstock", "dreamstime",
    "depositphotos", "istockphoto", "123rf",
}
_WATERMARK_LIBRARY_HOSTS = (
    "gettyimages.com", "alamy.com", "shutterstock.com", "dreamstime.com",
    "depositphotos.com", "istockphoto.com", "123rf.com",
)
_VISUAL_IMPACT_TERMS = {
    "cover": (
        "action", "playing", "match", "serve", "forehand", "backhand",
        "celebrat", "reaction", "emotion", "champion", "trophy", "medal",
        "final", "ceremony", "scoreboard",
    ),
    "story": (
        "action", "playing", "match", "court", "serve", "forehand",
        "backhand", "celebrat", "reaction", "final", "ceremony",
        "scoreboard", "trophy", "medal",
    ),
    "explainer": (
        "scoreboard", "camera", "system", "technology", "equipment",
        "ball", "court", "surface", "clay", "grass", "hard court",
        "match", "action", "diagram", "track", "sensor",
        # Trivia stories about a player/era (golden-slam, china-tennis,
        # big-three) use the explainer slot for a champion moment, not
        # just equipment/technology -- accept that framing too.
        "trophy", "ceremony", "champion", "celebrat", "final",
    ),
    "today": (
        "plaque", "memorial", "court", "stadium", "venue", "trophy",
        "medal", "anniversary", "legacy", "ceremony", "champion",
        "match", "action", "celebrat",
    ),
}
_VISUAL_REQUIRED_TOKENS: dict[tuple[str, str], tuple[str, ...]] = {
    # When a page headline is built around a visible score or object, merely
    # matching the event is insufficient. The candidate metadata must state
    # the same visual evidence.
    ("longest-match", "explainer"): ("70", "68", "scoreboard"),
    ("longest-match", "today"): ("plaque",),
}
_OFFICIAL_TENNIS_MEDIA_DOMAINS = (
    "atptour.com",
    "wtatennis.com",
    "wimbledon.com",
    "rolandgarros.com",
    "ausopen.com",
    "usopen.org",
    "itftennis.com",
    "olympics.com",
    "daviscup.com",
    "billiejeankingcup.com",
)
_BEIJING = ZoneInfo("Asia/Shanghai")
_ATP_MATCH_VIDEO_TERMS = (
    "highlights",
    "hot shot",
    "shot of the day",
    "point of the day",
    "point of the match",
    "rally of the day",
    "rally of the match",
    "best point",
    "match point",
)
_ATP_NON_MATCH_VIDEO_TERMS = (
    "interview",
    "press conference",
    "practice",
    "training",
    "top 10",
    "best of",
    "podcast",
    "preview",
)
_CURATED_VISUALS: dict[tuple[str, str], tuple[dict, ...]] = {
    # 郑钦文：Commons/Openverse/必应等在线检索能找到她本人的真实照片，但都
    # 缺少能通过"精确事件"校验的元数据（无法在图片说明里核实到具体赛事/年
    # 份），逐一人工核实来源后手动收录——WTA 官方文章配图（Getty/AFP 供图）
    # 用于 2024 澳网这条线，奥运这条线用 Wikimedia CC 照片 + 澳网官网转载的
    # 夺金瞬间照。
    ("zheng-qinwen", "story"): (
        {
            "provider": "official-media",
            "source_url": (
                "https://www.wtatennis.com/news/3867402/"
                "zheng-qinwen-bests-yastremska-makes-first-slam-final-at-australian-open"
            ),
            "image_url": (
                "https://photoresources.wtatennis.com/wta/photo/2024/01/25/"
                "d736e04f-1a05-4b19-a78d-ab63210eee27/Zheng-SF-Cameron-Spencer.jpg"
            ),
            "credit": "Cameron Spencer/Getty Images via WTA",
            "license": "官方媒体供图 · 非商业资讯引用",
            "width": 3981,
            "height": 2654,
            "relevance": 100,
            "search_text": (
                "zheng qinwen 2024 australian open semifinal melbourne serve action"
            ),
            "image_text": (
                "zheng qinwen serves in action during her 2024 australian open "
                "semifinal victory in melbourne, on the way to her first grand "
                "slam final"
            ),
        },
    ),
    ("zheng-qinwen", "explainer"): (
        {
            "provider": "official-media",
            "source_url": (
                "https://www.wtatennis.com/news/4074958/"
                "zheng-holds-off-vekic-in-olympic-gold-medal-final"
            ),
            "image_url": (
                "https://photoresources.wtatennis.com/wta/photo/2024/08/03/"
                "13c7b92f-6767-4ed3-9a14-a78cd46642b9/GettyImages-2165120786.jpg"
            ),
            "credit": "Getty Images via WTA",
            "license": "官方媒体供图 · 非商业资讯引用",
            "width": 3227,
            "height": 2151,
            "relevance": 100,
            "search_text": (
                "zheng qinwen paris 2024 olympics gold medal ceremony podium clay court"
            ),
            "image_text": (
                "zheng qinwen on the medal ceremony podium with her gold medal "
                "next to the silver and bronze medalists on the clay court at "
                "the paris 2024 olympics"
            ),
        },
    ),
    ("zheng-qinwen", "today"): (
        {
            "provider": "official-media",
            "source_url": "https://sports.yahoo.com/no-1-iga-swiatek-loses-120600551.html",
            "image_url": (
                "https://s.yimg.com/ny/api/res/1.2/Gef3DdfgjCxkbdARWhTF0g--/"
                "YXBwaWQ9aGlnaGxhbmRlcjt3PTEyMDA7aD04MDA7Y2Y9d2VicA--/"
                "https://media.zenfs.com/en/ap.org/af74ba83d3fbb019753043d716cc1282"
            ),
            "credit": "AP Photo via Yahoo Sports",
            "license": "官方媒体供图 · 非商业资讯引用",
            "width": 1200,
            "height": 800,
            "relevance": 100,
            "search_text": (
                "zheng qinwen paris 2024 olympics semifinal swiatek celebration clay court"
            ),
            "image_text": (
                "zheng qinwen lying on the clay court screaming in celebration "
                "after upsetting iga swiatek in the paris 2024 olympics semifinal, "
                "with the olympic rings and paris signage visible behind her"
            ),
        },
    ),
    ("longest-match", "story"): (
        {
            "provider": "verified-event-archive",
            "source_url": "https://commons.wikimedia.org/wiki/File:Isner-Mahut_match_WIM2010.jpg",
            "image_url": (
                "https://commons.wikimedia.org/wiki/Special:Redirect/file/"
                "Isner-Mahut_match_WIM2010.jpg?width=1600"
            ),
            "credit": "Voo de Mar / Wikimedia Commons",
            "license": "CC BY-SA 2.0",
            "width": 943,
            "height": 707,
            "relevance": 100,
            "search_text": (
                "john isner nicolas mahut 2010 wimbledon court 18 match"
            ),
            "image_text": (
                "john isner nicolas mahut playing during 2010 wimbledon match"
            ),
        },
    ),
    ("longest-match", "explainer"): (
        {
            "provider": "verified-editorial",
            "source_url": "https://www.sportsboom.com/tennis/longest-tennis-match/",
            "image_url": (
                "https://assets.sportsboom.com/"
                "John_Isner_of_the_US_L_France_s_Nicolas_Mahut_2nd_L_and_"
                "chair_umpire_Mohamed_Lahyani_2nd_R_273d481e89.jpg"
            ),
            "credit": "SportsBoom / Getty Images",
            "license": "Public editorial archive",
            "width": 2736,
            "height": 1696,
            "relevance": 100,
            "focus": "50% 16%",
            "search_text": (
                "john isner nicolas mahut 2010 wimbledon court 18 final "
                "70-68 scoreboard match ceremony"
            ),
            "image_text": (
                "john isner and nicolas mahut beside the court 18 scoreboard "
                "showing the final set score 70-68 after the 2010 match"
            ),
        },
    ),
    ("longest-match", "today"): (
        {
            "provider": "verified-event-archive",
            "source_url": (
                "https://commons.wikimedia.org/wiki/File:Plaque_on_Wimbledon_"
                "Court_No._18_to_commemorate_the_longest_match_in_tennis_"
                "history_between_John_Isner_and_Nicolas_Mahut_on_22-24_June_2010.jpg"
            ),
            "image_url": (
                "https://commons.wikimedia.org/wiki/Special:Redirect/file/"
                "Plaque_on_Wimbledon_Court_No._18_to_commemorate_the_longest_"
                "match_in_tennis_history_between_John_Isner_and_Nicolas_Mahut_"
                "on_22-24_June_2010.jpg?width=1800"
            ),
            "credit": "Edwardx / Wikimedia Commons",
            "license": "CC BY-SA 4.0",
            "width": 1800,
            "height": 1350,
            "relevance": 100,
            "search_text": (
                "court 18 plaque john isner nicolas mahut 2010 wimbledon "
                "longest match"
            ),
            "image_text": (
                "court 18 commemorative plaque for john isner nicolas mahut "
                "2010 wimbledon longest match"
            ),
        },
    ),
    ("golden-slam", "cover"): (
        {
            "provider": "official-editorial",
            "source_url": "https://www.olympics.com/en/news/tennis-golden-slam-steffi-graf-1988-olympics-gold",
            "image_url": "https://img.olympics.com/images/image/private/t_s_w960/f_auto/primary/vhe08w1mvtsdgzaumrl9",
            "credit": "Olympics.com",
            "license": "公开网页图片 · 非商业资讯引用",
            "width": 960,
            "height": 1440,
            "relevance": 99,
            "search_text": "steffi graf 1988 seoul olympic gold medal tennis champion",
            "image_text": "steffi graf 1988 seoul olympic gold medal tennis champion",
        },
    ),
    ("golden-slam", "story"): (
        {
            "provider": "verified-editorial",
            "source_url": (
                "https://www.lavanguardia.com/deportes/tenis/20190908/"
                "47220597858/historias-del-us-open-rod-laver-us-open-grand-slam.html"
            ),
            "image_url": (
                "https://www.lavanguardia.com/files/original/uploads/2019/09/07/"
                "5fa53698b51d8.jpeg"
            ),
            "credit": "La Vanguardia archive",
            "license": "公开网页图片 · 非商业资讯引用",
            "width": 3000,
            "height": 1726,
            "relevance": 100,
            "search_text": "rod laver 1969 us open forest hills grand slam champion",
            "image_text": "rod laver lifts 1969 us open trophy at forest hills",
        },
    ),
    ("golden-slam", "explainer"): (
        {
            "provider": "verified-editorial",
            "source_url": "https://time.com/4026998/grand-slam-winners/",
            "image_url": (
                "https://gcp-na-images.contentstack.com/v3/assets/"
                "bltea6093859af6183b/bltdf817390a4baa91e/"
                "698862c23c1639329f459a2e/150909-grand-slam-winners-09.jpg"
                "?branch=production"
            ),
            "credit": "TIME archive",
            "license": "公开网页图片 · 非商业资讯引用",
            "width": 2560,
            "height": 1710,
            "relevance": 100,
            "search_text": "steffi graf 1988 us open final grand slam sabatini",
            "image_text": "steffi graf 1988 us open final against gabriela sabatini",
        },
    ),
    ("golden-slam", "today"): (
        {
            "provider": "editorial-archive",
            "source_url": "https://www.tennismagazin.de/news/steffi-graf-golden-slam-seoul-olympia-1988/",
            "image_url": "https://www.tennismagazin.de/content/uploads/2018/09/graff-1024x683.jpg",
            "credit": "tennis MAGAZIN",
            "license": "公开网页图片 · 非商业资讯引用",
            "width": 1024,
            "height": 683,
            "relevance": 99,
            "search_text": "steffi graf 1988 seoul olympic final medal tennis",
            "image_text": "steffi graf 1988 seoul olympic final medal tennis",
        },
    ),
    # 三巨头很少同框出现在同一张真实照片里——多轮检索到的"三人合影"候选
    # 大多是错配的旧照（如 2013 法网默哀仪式被张冠李戴成 2022 Laver Cup、
    # 2022 Laver Cup 费纳同框照没有德约）。2025 年法网纳达尔退役致敬仪式
    # 上穆雷、费德勒、纳达尔、德约科维奇并肩同框的 AP 通讯社原图解决了
    # 这个问题。封面裁剪要求人物主图使用固定的头部安全焦点（不能自定义
    # 横向偏移），所以直接把这张 AP 原图（4064x2709）预裁剪成
    # assets/trivia/trivia-big-three.jpg（费纳德三人满框、穆雷基本裁
    # 出），作为常规的本地专属图使用，不再需要 cover 的联网检索条目。
    # story/explainer/today 三页分别对应三场经典对决，均使用双方在颁奖
    # 礼上的合影（正面、两人同框），而非单人击球/庆祝的动作照。
    ("big-three", "story"): (
        {
            "provider": "verified-editorial",
            "source_url": (
                "https://www.tennis365.com/tennis-news/t365-recalls-roger-"
                "federer-rafael-nadal-wimbledon-trilogy-2008"
            ),
            "image_url": (
                "https://d2me2qg8dfiw8u.cloudfront.net/content/uploads/2022/"
                "04/06115036/Roger-Federer-and-Rafael-Nadal-at-Wimbledon-"
                "2008.jpg"
            ),
            "credit": "Tennis365",
            "license": "公开网页图片 · 非商业资讯引用",
            "width": 1024,
            "height": 600,
            "relevance": 100,
            "search_text": (
                "roger federer rafael nadal 2008 wimbledon final trophy "
                "ceremony together"
            ),
            "image_text": (
                "roger federer and rafael nadal standing together on centre "
                "court holding their trophies at the 2008 wimbledon final "
                "presentation ceremony"
            ),
        },
    ),
    ("big-three", "explainer"): (
        {
            "provider": "verified-editorial",
            "source_url": (
                "https://www.si.com/tennis/2012/01/29/"
                "29-0australian-open-2012"
            ),
            "image_url": (
                "https://www.si.com/.image/c_fill,w_1440,ar_1440:810,"
                "f_auto,q_auto,g_auto/MTY4MjYyNDk4OTcyODA0MjYx/"
                "novak-djokovic.jpg"
            ),
            "credit": "Sports Illustrated",
            "license": "公开网页图片 · 非商业资讯引用",
            "width": 1440,
            "height": 810,
            "relevance": 100,
            "search_text": (
                "novak djokovic rafael nadal 2012 australian open trophy "
                "presentation ceremony together"
            ),
            "image_text": (
                "novak djokovic holds the norman brookes challenge cup "
                "and speaks at the microphone during the 2012 australian "
                "open trophy presentation ceremony, with runner-up rafael "
                "nadal standing behind him"
            ),
        },
    ),
    ("big-three", "today"): (
        {
            "provider": "verified-editorial",
            "source_url": (
                "https://sports.yahoo.com/the-world-sports-reacts-to-epic-"
                "djokovic-federer-wimbledon-final-185101781.html"
            ),
            "image_url": (
                "https://s.yimg.com/ny/api/res/1.2/"
                "2Zrq0kWiND9DcYp_0DBtXg--/"
                "YXBwaWQ9aGlnaGxhbmRlcjt3PTEyMDA7aD04MDA7Y2Y9d2VicA--/"
                "https://s.yimg.com/os/creatr-uploaded-images/2019-07/"
                "18f46b90-a665-11e9-acb6-cf3e566b4877"
            ),
            "credit": "AP Photo via Yahoo Sports",
            "license": "公开网页图片 · 非商业资讯引用",
            "width": 1200,
            "height": 800,
            "relevance": 100,
            "search_text": (
                "novak djokovic roger federer 2019 wimbledon final trophy "
                "ceremony together"
            ),
            "image_text": (
                "novak djokovic and roger federer standing face to face at "
                "the net on centre court, djokovic holding the wimbledon "
                "trophy and federer holding the runner-up plate, after the "
                "2019 wimbledon final presentation ceremony"
            ),
        },
    ),
}
_VISUAL_BRIEFS: dict[str, dict[str, tuple[str, tuple[str, ...], tuple[str, ...], bool]]] = {
    # page: (person/subject, exact years, event/location anchors, person required)
    "hawkeye": {
        "cover": ("Hawk Eye", (), ("wimbledon",), False),
        "story": ("Hawk Eye", ("2004",), (), False),
        "explainer": ("Hawk Eye", (), (), False),
        "today": ("electronic line calling", ("2025",), ("wimbledon",), False),
    },
    "golden-slam": {
        "cover": ("Steffi Graf", ("1988",), ("seoul", "olympic"), True),
        "story": ("Rod Laver", ("1969",), ("grand slam", "us open"), True),
        "explainer": ("Steffi Graf", ("1988",), ("grand slam",), True),
        "today": ("Steffi Graf", ("1988",), ("seoul", "olympic"), True),
    },
    "longest-match": {
        "cover": (
            "John Isner Nicolas Mahut",
            ("2010",),
            ("wimbledon", "court 18"),
            True,
        ),
        "story": (
            "John Isner Nicolas Mahut",
            ("2010",),
            ("wimbledon", "court 18"),
            True,
        ),
        "explainer": (
            "scoreboard",
            ("2010",),
            ("wimbledon", "court 18"),
            False,
        ),
        "today": (
            "Court 18 plaque",
            ("2010",),
            ("wimbledon", "court 18"),
            False,
        ),
    },
    "surfaces": {
        "cover": ("center court", (), ("clay",), False),
        "story": ("Australian Open", ("1988",), ("melbourne", "australian open"), False),
        "explainer": ("Rafael Nadal", ("2005",), ("roland garros", "french open"), True),
        "today": ("Rafael Nadal", (), ("roland garros", "french open"), True),
    },
    "big-three": {
        "cover": ("Federer Nadal Djokovic", (), ("tennis",), True),
        "story": ("Federer Nadal", ("2008",), ("wimbledon",), True),
        "explainer": ("Djokovic Nadal", ("2012",), ("australian open",), True),
        "today": ("Djokovic Federer", ("2019",), ("wimbledon",), True),
    },
    "china-tennis": {
        "cover": ("Li Na", ("2011",), ("roland garros", "french open"), True),
        "story": ("Li Na", ("2011",), ("roland garros", "french open"), True),
        "explainer": ("Wu Yibing", ("2023",), ("dallas",), True),
        "today": ("Zheng Qinwen", ("2024",), ("paris", "olympic"), True),
    },
}
_EVENT_ALIASES = (
    (("us_open", "us-open", "usopen"), ("us open", "flushing meadows")),
    (("french_open", "french-open", "roland_garros", "roland-garros"), ("french open", "roland garros")),
    (("wimbledon",), ("wimbledon",)),
    (("australian_open", "australian-open"), ("australian open", "melbourne")),
    (("olympic", "paris_2024", "paris-2024"), ("olympic", "paris 2024")),
)


@dataclass(frozen=True)
class ResolvedVisual:
    page: str
    path: Path
    provider: str
    source_url: str
    image_url: str
    credit: str
    license: str
    query: str
    relevance: int
    sha256: str
    focus: str = "50% 42%"
    subject_match: bool = False
    year_match: bool = False
    event_match: bool = False
    person_required: bool = False


def _subject(story: TournamentStory) -> str:
    for alias in story.aliases:
        if re.search(r"[a-z]", alias, re.I):
            return alias
    latin = re.sub(r"[^a-z0-9 -]", " ", story.slug, flags=re.I).strip()
    return latin or story.title


def _event_anchors(source_url: str) -> tuple[str, ...]:
    path = unquote(urlparse(source_url).path).lower()
    for needles, anchors in _EVENT_ALIASES:
        if any(needle in path for needle in needles):
            return anchors
    return ()


def _page_anchors(story: TournamentStory) -> dict[str, tuple[str, ...]]:
    if story.kind != "player" or not story.moments:
        return {}
    return {
        "story": _event_anchors(story.moments[0].source_url),
        "today": _event_anchors(story.moments[-1].source_url),
    }


def _briefs(story: TournamentStory) -> dict[str, tuple[str, tuple[str, ...], tuple[str, ...], bool]]:
    if story.slug in _VISUAL_BRIEFS:
        return _VISUAL_BRIEFS[story.slug]
    subject = _subject(story)
    years = tuple(moment.date[:4] for moment in story.moments)
    person_required = story.kind == "player"
    result: dict[str, tuple[str, tuple[str, ...], tuple[str, ...], bool]] = {
        "cover": (subject, years[:1], (), person_required),
    }
    for index, page in enumerate(_PAGES):
        moment = story.moments[min(index, len(story.moments) - 1)] if story.moments else None
        page_years = (moment.date[:4],) if moment else ()
        event_terms = _event_anchors(moment.source_url) if moment else ()
        result[page] = (subject, page_years, event_terms, person_required)
    return result


def _queries(story: TournamentStory) -> dict[str, str]:
    briefs = _briefs(story)
    queries: dict[str, str] = {}
    for page in ("cover", *_PAGES):
        subject, years, event_terms, _person_required = briefs[page]
        context = (
            story.surface,
            story.location.split("·", 1)[0].strip(),
        ) if page == "explainer" and not event_terms else ()
        queries[page] = " ".join(
            filter(None, (subject, *years, event_terms[0] if event_terms else "", *context, "tennis"))
        )
    return queries


def _tokens(query: str) -> set[str]:
    return {
        token
        for token in re.findall(r"[a-z0-9]{3,}", query.lower())
        if token not in {"tennis", "open", "tour", "atp", "wta"}
    }


def _relevance(query: str, text: str) -> int:
    haystack = text.lower()
    tokens = _tokens(query)
    score = sum(3 for token in tokens if token in haystack)
    years = re.findall(r"\b(?:19|20)\d{2}\b", query)
    score += sum(2 for year in years if year in haystack)
    return score


def _candidate_matches(
    candidate: dict,
    brief: tuple[str, tuple[str, ...], tuple[str, ...], bool],
) -> tuple[bool, bool, bool, bool]:
    subject, years, event_terms, person_required = brief
    text = str(candidate.get("search_text", "")).lower()
    image_text = str(candidate.get("image_text", "") or text).lower()
    subject_tokens = _tokens(subject)
    subject_match = bool(subject_tokens) and all(token in image_text for token in subject_tokens)
    year_match = not years or any(year in text for year in years)
    event_match = not event_terms or any(term in text for term in event_terms)
    negative_visual = any(term in image_text for term in _NEGATIVE_PERSON_TERMS)
    human_scene = any(
        term in image_text
        for term in (
            "playing", "player", "champion", "celebrat", "ceremony",
            "reaction", "portrait", "interview", "serve", "forehand",
            "backhand", "medal", "trophy",
        )
    )
    # A scoreboard or court in the caption does not make an iconic player
    # photograph generic when the named athletes and a human scene are explicit.
    person_match = not person_required or (
        subject_match and (not negative_visual or human_scene)
    )
    return subject_match, year_match, event_match, person_match


def _visual_impact_match(candidate: dict, page: str) -> bool:
    """Require metadata that describes a publishable scene, not just a subject."""
    text = " ".join(
        (
            str(candidate.get("search_text", "")),
            str(candidate.get("image_text", "")),
            str(candidate.get("source_url", "")),
            str(candidate.get("image_url", "")),
        )
    ).lower()
    return any(term in text for term in _VISUAL_IMPACT_TERMS[page])


def _visual_claim_match(story: TournamentStory, page: str, candidate: dict) -> bool:
    required = _VISUAL_REQUIRED_TOKENS.get((story.slug, page), ())
    if not required:
        return True
    text = " ".join(
        (
            str(candidate.get("search_text", "")),
            str(candidate.get("image_text", "")),
            str(candidate.get("source_url", "")),
            str(candidate.get("image_url", "")),
        )
    ).lower()
    return all(token.lower() in text for token in required)


def _official_references(story: TournamentStory, session: requests.Session) -> list[dict]:
    urls = list(dict.fromkeys(
        [story.source_url, *story.evidence_urls, *(m.source_url for m in story.moments)]
    ))
    found: list[dict] = []
    for url in urls[:8]:
        try:
            response = session.get(url, timeout=7)
            response.raise_for_status()
            match = re.search(
                r'<meta[^>]+property=["\']og:image["\'][^>]+content=["\']([^"\']+)',
                response.text,
                re.I,
            ) or re.search(
                r'<meta[^>]+content=["\']([^"\']+)["\'][^>]+property=["\']og:image["\']',
                response.text,
                re.I,
            )
            title_match = re.search(r'<title[^>]*>(.*?)</title>', response.text, re.I | re.S)
            description_match = re.search(
                r'<meta[^>]+(?:property|name)=["\'](?:og:description|description)["\'][^>]+content=["\']([^"\']+)',
                response.text,
                re.I,
            )
            alt_match = re.search(
                r'<meta[^>]+property=["\']og:image:alt["\'][^>]+content=["\']([^"\']+)',
                response.text,
                re.I,
            )
            image_url = (
                _high_resolution_official_image_url(
                    urljoin(url, html.unescape(match.group(1)))
                )
                if match
                else ""
            )
            title = re.sub(r"<[^>]+>", " ", title_match.group(1) if title_match else "")
            description = re.sub(
                r"<[^>]+>", " ", description_match.group(1) if description_match else ""
            )
            alt = re.sub(r"<[^>]+>", " ", alt_match.group(1) if alt_match else "")
            domain = urlparse(url).netloc.removeprefix("www.")
            found.append(
                {
                    "provider": "official-media",
                    "page_url": url,
                    "source_url": url,
                    "image_url": image_url,
                    "credit": domain,
                    "license": "官方媒体 · 非商业资讯引用",
                    # reference-only 仅表示页面没有暴露 og:image（拿不到图），
                    # 绝不是授权降级：抓到图的官方页面一律作为正常候选参与评分。
                    "status": "candidate" if image_url else "reference-only",
                    "reason": (
                        "官方页面图片作为正常候选参与评分；机构署名照记"
                        if image_url
                        else "官方页面未暴露 og:image，仅用于事实与事件核验"
                    ),
                    "search_text": " ".join((title, description, url)).lower(),
                    "image_text": " ".join((alt, image_url)).lower(),
                    "width": 0,
                    "height": 0,
                }
            )
        except requests.RequestException as exc:
            found.append(
                {"provider": "official-page", "page_url": url, "status": "error", "reason": str(exc)[:180]}
            )
    return found


def _commons_candidates(query: str, session: requests.Session) -> list[dict]:
    params = {
        "action": "query",
        "generator": "search",
        # Namespace 6 already limits results to files.  ``filetype:bitmap`` is
        # not a supported Commons search operator and used to make many valid
        # athlete searches return an empty result set.
        "gsrsearch": query,
        "gsrnamespace": 6,
        "gsrlimit": 12,
        "prop": "imageinfo",
        "iiprop": "url|size|extmetadata",
        "iiurlwidth": 1800,
        "format": "json",
        "formatversion": 2,
    }
    try:
        response = session.get("https://commons.wikimedia.org/w/api.php", params=params, timeout=12)
        response.raise_for_status()
    except requests.RequestException:
        return []
    candidates: list[dict] = []
    for page in response.json().get("query", {}).get("pages", []):
        info = (page.get("imageinfo") or [{}])[0]
        meta = info.get("extmetadata") or {}
        # 授权只记录不过滤：许可字段照 Commons 元数据原样入档，缺失记
        # unverified。候选去留只由精准匹配与画质决定。
        license_code = (
            (meta.get("LicenseShortName") or {}).get("value", "").lower()
            or _LICENSE_UNVERIFIED
        )
        text = " ".join(
            (
                page.get("title", ""),
                (meta.get("ImageDescription") or {}).get("value", ""),
                (meta.get("Categories") or {}).get("value", ""),
            )
        )
        candidates.append(
            {
                "provider": "wikimedia-commons",
                "source_url": info.get("descriptionurl", ""),
                "image_url": info.get("thumburl") or info.get("url", ""),
                "credit": (meta.get("Artist") or {}).get("value", "Wikimedia Commons"),
                "license": license_code,
                "width": info.get("thumbwidth") or info.get("width") or 0,
                "height": info.get("thumbheight") or info.get("height") or 0,
                "relevance": _relevance(query, text),
                "search_text": re.sub(r"<[^>]+>", " ", text).lower(),
                # Person validation must use what the image itself is called,
                # not a description that may merely mention the athlete.
                "image_text": " ".join((page.get("title", ""), info.get("url", ""))).lower(),
            }
        )
    return candidates


def _bing_candidates(query: str, session: requests.Session) -> list[dict]:
    """Return public web-image results as a last-resort editorial source.

    Official pages, Commons and Openverse remain preferred.  Bing is useful for
    historical event photographs whose page metadata is too sparse for the
    media-library APIs.  Every result retains its source page and is subjected
    to the same person/year/event relevance checks as the other providers.
    """
    # ``site:`` 这类检索运算符被整句引号包住会退化成短语文本，实测恒 0 结果。
    # 带运算符的检索串必须裸传，不加引号也不追加 "tennis" 后缀。
    phrase = query if "site:" in query else f'"{query}" tennis'
    try:
        response = session.get(
            "https://www.bing.com/images/search",
            params={
                "q": phrase,
                "form": "HDRSC2",
                "first": 1,
                "safeSearch": "Strict",
                "adlt": "strict",
                "qft": "+filterui:photo-photo",
            },
            timeout=15,
        )
        response.raise_for_status()
    except requests.RequestException:
        return []
    candidates: list[dict] = []
    for tag in re.findall(r"<a\b[^>]*\biusc\b[^>]*>", response.text, re.I):
        match = re.search(r'\bm=["\']([^"\']+)["\']', tag, re.I)
        if not match:
            continue
        try:
            item = json.loads(html.unescape(match.group(1)))
        except (TypeError, ValueError):
            continue
        image_url = str(item.get("murl") or "").strip()
        source_url = str(item.get("purl") or "").strip()
        title = str(item.get("t") or item.get("desc") or "").strip()
        if not image_url.startswith("http") or not source_url.startswith("https://"):
            continue
        domain = urlparse(source_url).netloc.removeprefix("www.")
        text = " ".join((title, source_url, image_url)).lower()
        if _unsafe_web_image_source(domain, text):
            continue
        relevance = _relevance(query, text)
        # A usable player photograph should match at least two meaningful
        # query tokens (normally the player's given name and surname).
        if relevance < 6:
            continue
        candidates.append(
            {
                "provider": "bing-web-image",
                "source_url": source_url,
                "image_url": image_url,
                "credit": domain or "Public web source",
                "license": "公开网页图片 · 非商业资讯引用",
                "width": int(item.get("ow") or 0),
                "height": int(item.get("oh") or 0),
                "relevance": relevance,
                "search_text": text,
                "image_text": text,
            }
        )
    return candidates


def _duckduckgo_candidates(query: str, session: requests.Session) -> list[dict]:
    """Query DuckDuckGo Images without credentials.

    The endpoint is intentionally a backup: a missing token, rate limit, or
    response-shape change returns an empty list and is recorded by the caller.
    Exact subject/year/event gates still decide whether a result is usable.
    """
    try:
        token_response = session.get(
            "https://duckduckgo.com/",
            params={"q": query},
            timeout=12,
        )
        token_response.raise_for_status()
        token_match = re.search(
            r"(?:vqd=|vqd['\"]?\s*[:=]\s*['\"])([\d-]+)",
            token_response.text,
        )
        if not token_match:
            return []
        response = session.get(
            "https://duckduckgo.com/i.js",
            params={
                "l": "wt-wt",
                "o": "json",
                "q": query,
                "vqd": token_match.group(1),
                "f": "type:photo",
                "p": "1",
            },
            headers={
                "User-Agent": _UA,
                "Referer": token_response.url,
            },
            timeout=15,
        )
        response.raise_for_status()
        results = response.json().get("results", [])
    except (requests.RequestException, ValueError):
        return []
    candidates: list[dict] = []
    for item in results[:16]:
        image_url = str(item.get("image") or "").strip()
        source_url = str(item.get("url") or "").strip()
        title = str(item.get("title") or "").strip()
        if not image_url.startswith("http") or not source_url.startswith("https://"):
            continue
        domain = urlparse(source_url).netloc.removeprefix("www.")
        text = " ".join((title, source_url, image_url)).lower()
        if _unsafe_web_image_source(domain, text):
            continue
        relevance = _relevance(query, text)
        if relevance < 6:
            continue
        candidates.append(
            {
                "provider": "duckduckgo-web-image",
                "source_url": source_url,
                "image_url": image_url,
                "credit": domain or "Public web source",
                "license": "public web image · editorial reference",
                "width": int(item.get("width") or 0),
                "height": int(item.get("height") or 0),
                "relevance": relevance,
                "search_text": text,
                "image_text": text,
            }
        )
    return candidates


def _official_archive_candidates(query: str, session: requests.Session) -> list[dict]:
    """Discover images only from official tennis and major-event domains."""
    site_query = " OR ".join(f"site:{domain}" for domain in _OFFICIAL_TENNIS_MEDIA_DOMAINS)
    pool = [
        *_bing_candidates(f"{query} ({site_query})", session),
        *_duckduckgo_candidates(f"{query} ({site_query})", session),
    ]
    official: list[dict] = []
    for candidate in pool:
        domain = urlparse(str(candidate.get("source_url", ""))).netloc.removeprefix("www.")
        if not any(
            domain == allowed or domain.endswith(f".{allowed}")
            for allowed in _OFFICIAL_TENNIS_MEDIA_DOMAINS
        ):
            continue
        item = dict(candidate)
        item["provider"] = "official-tennis-archive"
        item["credit"] = domain
        item["license"] = "official tennis media · editorial reference"
        official.append(item)
    return official


_UNSAFE_WEB_IMAGE_DOMAIN_PARTS = (
    "porn",
    "sex.",
    "xxx",
    "xhamster",
    "redtube",
    "eporner",
    "fap",
    "onlyfans",
)

_UNSAFE_WEB_IMAGE_TERMS = (
    " nude ",
    " naked ",
    " sex ",
    " porn ",
    " pussy ",
    " fuck",
    " blowjob",
    " doggystyle",
)


def _unsafe_web_image_source(domain: str, text: str) -> bool:
    normalized_domain = domain.casefold()
    normalized_text = f" {text.casefold()} "
    return any(part in normalized_domain for part in _UNSAFE_WEB_IMAGE_DOMAIN_PARTS) or any(
        term in normalized_text for term in _UNSAFE_WEB_IMAGE_TERMS
    )


_FLICKR_TAG_STOPWORDS = frozenset(
    {
        "tennis", "match", "photo", "player", "open", "tour", "atp", "wta",
        "action", "serving", "forehand", "backhand", "in",
    }
)


def _flickr_candidates(query: str, session: requests.Session) -> list[dict]:
    """Read Flickr's public feed without requiring an API key.

    This is only a supplementary discovery channel; exact player/event/year
    and pixel checks still happen in ``resolve_match_cover_visual``.

    公共 feed 对 tags 做全 AND 匹配：把前 8 个 token（含年份和 "photo" 这类
    通用词）全塞进去，实测连续 3 期 0 候选。只保留查询开头的 1-2 个球员姓名
    token，并用 ``tagmode=any``，把召回交给后面的精确校验去收紧。
    """
    tokens = [
        token
        for token in re.findall(r"[a-z0-9]+", query.casefold())
        if token not in _FLICKR_TAG_STOPWORDS and not token.isdigit()
    ]
    tags = ",".join(tokens[:2])
    if not tags:
        return []
    try:
        response = session.get(
            "https://www.flickr.com/services/feeds/photos_public.gne",
            params={
                "tags": tags,
                "tagmode": "any",
                "format": "json",
                "nojsoncallback": "1",
            },
            timeout=12,
        )
        response.raise_for_status()
        items = response.json().get("items", [])
    except (requests.RequestException, ValueError):
        return []
    candidates: list[dict] = []
    for item in items[:12]:
        media = item.get("media") or {}
        image_url = str(media.get("m") or "").strip()
        source_url = str(item.get("link") or "").strip()
        if not image_url.startswith("http") or not source_url.startswith("https://"):
            continue
        description = re.sub(r"<[^>]+>", " ", str(item.get("description", "")))
        title = str(item.get("title", ""))
        text = " ".join((title, description, source_url, image_url)).lower()
        candidates.append(
            {
                "provider": "flickr-public",
                "source_url": source_url,
                "image_url": image_url,
                "credit": str(item.get("author", "Flickr public feed")),
                "license": "public Flickr feed · editorial reference",
                "width": 0,
                "height": 0,
                "relevance": _relevance(query, text),
                "search_text": text,
                "image_text": " ".join((title, description)).lower(),
            }
        )
    return candidates


def _query_variants(
    brief: tuple[str, tuple[str, ...], tuple[str, ...], bool],
    exact_query: str,
) -> tuple[str, ...]:
    """Search the precise scene first, then broaden only to the exact subject."""
    subject, years, event_terms, _person_required = brief
    variants = [exact_query]
    if years:
        variants.append(" ".join(filter(None, (subject, years[0], "tennis"))))
    if event_terms:
        variants.append(" ".join(filter(None, (subject, event_terms[0], "tennis"))))
    variants.append(" ".join(filter(None, (subject, "tennis"))))
    return tuple(dict.fromkeys(variants))


def _openverse_candidates(query: str, session: requests.Session) -> list[dict]:
    try:
        response = session.get(
            "https://api.openverse.org/v1/images/",
            params={"q": query, "page_size": 12, "mature": "false"},
            timeout=12,
        )
        response.raise_for_status()
    except requests.RequestException:
        return []
    candidates: list[dict] = []
    for item in response.json().get("results", []):
        # 授权只记录不过滤：license 字段照 Openverse 返回原样入档，空值记
        # unverified；不再用许可允许清单淘汰候选。
        license_code = str(item.get("license", "")).lower() or _LICENSE_UNVERIFIED
        tags = item.get("tags") or []
        tag_text = " ".join(
            str(tag.get("name", "")) if isinstance(tag, dict) else str(tag)
            for tag in tags
        )
        text = " ".join((str(item.get("title", "")), tag_text))
        candidates.append(
            {
                "provider": "openverse",
                "source_url": item.get("foreign_landing_url") or item.get("detail_url") or "",
                "image_url": item.get("thumbnail") or item.get("url") or "",
                "credit": item.get("creator") or item.get("source") or "Openverse",
                "license": license_code,
                "width": item.get("width") or 0,
                "height": item.get("height") or 0,
                "relevance": _relevance(query, text),
                "search_text": text.lower(),
                "image_text": " ".join(
                    (str(item.get("title", "")), str(item.get("url", "")))
                ).lower(),
            }
        )
    return candidates


def _download(candidate: dict, page: str, query: str, folder: Path, session: requests.Session) -> ResolvedVisual | None:
    url = candidate.get("image_url", "")
    source_url = str(candidate.get("source_url", "")).strip()
    # 缺作者/许可不拒绝：记录为 unknown / unverified，权利判断交给发布前的
    # 人工检验环节。HTTPS 来源页仍是硬要求——它是精准校验与去重的锚点。
    credit = re.sub(r"<[^>]+>", "", str(candidate.get("credit", ""))).strip() or "unknown"
    license_name = str(candidate.get("license", "")).strip() or _LICENSE_UNVERIFIED
    if not url or not source_url.startswith("https://"):
        return None
    try:
        response = session.get(url, timeout=18)
        response.raise_for_status()
    except requests.RequestException:
        return None
    suffix = Path(urlparse(url).path).suffix.lower()
    if suffix not in {".jpg", ".jpeg", ".png", ".webp"}:
        suffix = ".jpg"
    digest = hashlib.sha256(response.content).hexdigest()
    path = folder / f"{page}-{digest[:12]}{suffix}"
    path.write_bytes(response.content)
    try:
        with Image.open(path) as image:
            if image.width < 900 or image.height < 540:
                path.unlink(missing_ok=True)
                return None
    except OSError:
        path.unlink(missing_ok=True)
        return None
    return ResolvedVisual(
        page=page,
        path=path,
        provider=candidate["provider"],
        source_url=source_url,
        image_url=url,
        credit=credit,
        license=license_name,
        query=query,
        relevance=int(candidate["relevance"]),
        sha256=digest,
    )


def _cover_audit(story: TournamentStory) -> dict:
    brief = _briefs(story).get("cover", ("", (), (), False))
    title = story.image.name
    credits_file = story.image.parent / "credits.json"
    try:
        credits = __import__("json").loads(credits_file.read_text(encoding="utf-8"))
        title = str((credits.get(story.image.name) or {}).get("title") or title)
    except (OSError, ValueError):
        pass
    candidate = {
        "search_text": " ".join(
            (title, story.image_credit, story.image_source_url)
        ).lower(),
        "image_text": title.lower(),
    }
    subject_match, year_match, event_match, person_match = _candidate_matches(candidate, brief)
    impact_match = _visual_impact_match(candidate, "cover")
    subject, years, event_terms, person_required = brief
    passed = bool(story.image.is_file() and story.image_source_url.startswith("https://"))
    if story.slug in _VISUAL_BRIEFS:
        passed = passed and subject_match and year_match and event_match and impact_match
    if person_required:
        passed = passed and person_match and year_match and event_match
    return {
        "page": "cover",
        "status": "selected" if passed else "rejected",
        "cached_file": story.image.name,
        "title": title,
        "subject": subject,
        "required_years": list(years),
        "required_event_terms": list(event_terms),
        "person_required": person_required,
        "subject_match": subject_match,
        "year_match": year_match,
        "event_match": event_match,
        "person_match": person_match,
        "visual_impact_match": impact_match,
        "reason": "" if passed else "封面未同时满足人物、年份、事件/地点与可溯源（HTTPS 来源页）要求",
    }


def _curated_image_request_url(image_url: str, declared_width: int) -> str:
    """Cap a curated Commons ``Special:Redirect`` width at the source's width.

    MediaWiki 拒绝放大：原图只有 943px 时请求 ``width=1600`` 返回的是错误页
    而不是图片，下载环节必败且每次重试逐字节相同。请求宽度取
    ``min(1600, 条目声明宽度)``，重定向才总能成立。
    """
    parsed = urlparse(image_url)
    if "Special:Redirect/file/" not in parsed.path:
        return image_url
    query = dict(parse_qsl(parsed.query, keep_blank_values=True))
    if "width" not in query:
        return image_url
    width = min(1600, declared_width) if declared_width > 0 else 1600
    query["width"] = str(width)
    return urlunparse(parsed._replace(query=urlencode(query)))


def curated_source_urls(slug: str) -> set[str]:
    """Source URLs of hand-picked curated visuals for a story slug.

    A retry that fails for an unrelated reason must not exclude these --
    there is no alternative candidate to "diversify" toward, so excluding
    a curated pick just strands that page with zero options on the next
    attempt.
    """
    return {
        str(candidate.get("source_url", ""))
        for (candidate_slug, _page), candidates in _CURATED_VISUALS.items()
        if candidate_slug == slug
        for candidate in candidates
    }


def resolve_story_visuals(
    story: TournamentStory,
    folder: Path,
    *,
    excluded_source_urls: set[str] | None = None,
) -> tuple[dict[str, ResolvedVisual], dict]:
    """Try multiple sources, keep exact-event images, and audit every fallback.

    授权状态只记录（credit/license 写进 manifest，缺失记 unknown/unverified），
    不作为取舍条件；精准（人物/年份/赛事地点）、分辨率与唯一性仍是硬闸门。
    """
    excluded_source_urls = set(excluded_source_urls or ())
    enabled = os.environ.get("TENNISLIVE_VISUAL_FETCH", "off").lower() in {"1", "on", "true"}
    strict = os.environ.get("TENNISLIVE_VISUAL_STRICT", "off").lower() in {"1", "on", "true"}
    folder.mkdir(parents=True, exist_ok=True)
    cover_audit = _cover_audit(story)
    # Every page needs a distinct real visual. Topic-specific diagrams remain
    # explanatory layers, but never substitute for missing event imagery.
    required_pages = set(_PAGES)
    if cover_audit["status"] != "selected":
        required_pages.add("cover")
    fact_domains = sorted(
        {
            urlparse(url).netloc.removeprefix("www.")
            for url in (story.source_url, *story.evidence_urls, *(m.source_url for m in story.moments))
            if str(url).startswith("https://")
        }
    )
    primary_domains = [
        domain
        for domain in fact_domains
        if not any(name in domain for name in ("wikipedia.org", "wikimedia.org", "openverse.org"))
    ]
    preflight_errors: list[str] = []
    if len(fact_domains) < 2:
        preflight_errors.append("事实输入源少于 2 个独立域名")
    if not primary_domains:
        preflight_errors.append("事实输入缺少赛事、巡回赛、协会或档案馆的一手来源")
    if strict and preflight_errors:
        return {}, {
            "schema_version": 1,
            "status": "fail",
            "story_slug": story.slug,
            "fetch_enabled": enabled,
            "strict": strict,
            "policy": "封面先检；通过后才联网检索内页，候选不足自动换题",
            "selected_count": 0,
            "required_pages": sorted(required_pages),
            "missing_pages": sorted(required_pages),
            "degraded_pages": [],
            "failed_curated_source_urls": [],
            "input_domains": fact_domains,
            "primary_domains": primary_domains,
            "providers_queried": [],
            "selected_providers": [],
            "excluded_source_urls": sorted(excluded_source_urls),
            "errors": preflight_errors,
            "attempts": [cover_audit],
        }
    session = requests.Session()
    session.headers.update({"User-Agent": _UA})
    official_references = _official_references(story, session) if enabled else []
    attempts = [dict(reference) for reference in official_references]
    attempts.append(cover_audit)
    provider_runs: list[dict] = []
    selected: dict[str, ResolvedVisual] = {}
    anchors_by_page = _page_anchors(story)
    used_sources = {story.image_source_url, *excluded_source_urls}
    used_hashes: set[str] = set()
    if story.image.is_file():
        used_hashes.add(hashlib.sha256(story.image.read_bytes()).hexdigest())
    briefs = _briefs(story)
    # curated 候选下载失败/被拒后要计入排除集：这些条目是静态数据，同样的
    # 校验下一轮还会以同样的方式失败，重试只有拿到真正新的候选才有意义。
    failed_curated_urls: set[str] = set()
    for page, query in _queries(story).items():
        required_anchors = anchors_by_page.get(page, ())
        if page == "cover" and cover_audit["status"] == "selected":
            continue
        if story.diagram_type and page != "cover" and page not in required_pages:
            attempts.append(
                {
                    "page": page,
                    "status": "topic-specific-diagram",
                    "reason": "规则主题使用逐页专用示意图，不用弱相关照片填充",
                    "query": query,
                }
            )
            continue
        if not enabled:
            attempts.append(
                {"page": page, "status": "generated-visual", "reason": "规则示意图或联网检索未启用", "query": query}
            )
            continue
        official_candidates = []
        for reference in official_references:
            if reference.get("status") != "candidate":
                continue
            candidate = dict(reference)
            candidate["relevance"] = _relevance(query, candidate.get("search_text", ""))
            official_candidates.append(candidate)
        variants = _query_variants(briefs[page], query)
        curated = [dict(item) for item in _CURATED_VISUALS.get((story.slug, page), ())]
        for item in curated:
            item["image_url"] = _curated_image_request_url(
                str(item.get("image_url", "")), int(item.get("width") or 0)
            )
        curated_urls = {
            str(item.get("source_url", "")) for item in curated if item.get("source_url")
        }
        provider_runs.append(
            {
                "page": page,
                "provider": "curated-editorial",
                "query": query,
                "status": "ok" if curated else "empty",
                "candidate_count": len(curated),
            }
        )
        provider_runs.append(
            {
                "page": page,
                "provider": "official-story-pages",
                "query": query,
                "status": "ok" if official_candidates else "empty",
                "candidate_count": len(official_candidates),
            }
        )

        def _fetch_network_candidates() -> dict[str, list[dict]]:
            expanded_sources = os.environ.get(
                "TENNISLIVE_VISUAL_EXPANDED_SOURCES", "on"
            ).lower() in {"1", "on", "true"}
            provider_loaders = [
                ("wikimedia-commons", _commons_candidates),
                ("openverse", _openverse_candidates),
                ("bing-web-image", _bing_candidates),
            ]
            if expanded_sources:
                provider_loaders.extend(
                    [
                        ("official-tennis-archive", _official_archive_candidates),
                        ("flickr-public", _flickr_candidates),
                        ("duckduckgo-web-image", _duckduckgo_candidates),
                    ]
                )
            found = {name: [] for name, _loader in provider_loaders}
            fetches = []
            def _run_story_loader(loader_fn, query_text):
                worker_session = requests.Session()
                worker_session.headers.update({"User-Agent": _UA})
                try:
                    return loader_fn(query_text, worker_session)
                finally:
                    if hasattr(worker_session, "close"):
                        worker_session.close()

            with ThreadPoolExecutor(
                max_workers=min(12, len(variants) * len(provider_loaders))
            ) as pool:
                for variant in variants:
                    for provider, loader in provider_loaders:
                        fetches.append(
                            (
                                provider,
                                variant,
                                pool.submit(_run_story_loader, loader, variant),
                            )
                        )
            for provider, variant, future in fetches:
                try:
                    items = future.result()
                    found[provider].extend(items)
                    provider_runs.append(
                        {
                            "page": page,
                            "provider": provider,
                            "query": variant,
                            "status": "ok" if items else "empty",
                            "candidate_count": len(items),
                        }
                    )
                except Exception as exc:  # noqa: BLE001 - one media index must not stop the fallback chain
                    provider_runs.append(
                        {
                            "page": page,
                            "provider": provider,
                            "query": variant,
                            "status": "error",
                            "candidate_count": 0,
                            "error": f"{type(exc).__name__}: {str(exc)[:180]}",
                        }
                    )
                    continue
            return found

        # Curated assets are the fastest first choice. Once QA rejects one,
        # query the full provider pool so the retry has genuinely new inputs
        # instead of selecting the same image again.
        network_searched = not curated or bool(excluded_source_urls)
        fetched: dict[str, list[dict]] = (
            _fetch_network_candidates() if network_searched else {}
        )
        chosen = None
        chosen_candidate: dict = {}
        seen_candidates: set[tuple[str, str]] = set()
        rejection_counts: dict[str, int] = {}
        page_failed_curated: set[str] = set()
        candidate_total = 0
        exact_total = 0
        archive_total = 0

        def reject(reason: str, candidate: dict | None = None) -> None:
            rejection_counts[reason] = rejection_counts.get(reason, 0) + 1
            if candidate is not None:
                source_url = str(candidate.get("source_url", ""))
                if source_url in curated_urls:
                    page_failed_curated.add(source_url)

        def _evaluate(candidates: list[dict]) -> None:
            nonlocal chosen, chosen_candidate
            nonlocal candidate_total, exact_total, archive_total

            def _layout_score(item: dict) -> int:
                width = int(item.get("width") or 0)
                height = int(item.get("height") or 0)
                if not width or not height:
                    return 0
                return int(height >= width) if page == "cover" else int(width >= height)

            candidates.sort(
                key=lambda item: (_layout_score(item), item["relevance"], item.get("width", 0)),
                reverse=True,
            )
            candidate_total += len(candidates)
            exact_candidates: list[tuple[dict, tuple[bool, bool, bool, bool], str]] = []
            archive_candidates: list[tuple[dict, tuple[bool, bool, bool, bool], str]] = []
            for candidate in candidates:
                key = (str(candidate.get("source_url", "")), str(candidate.get("image_url", "")))
                if key in seen_candidates:
                    reject("duplicate-candidate")
                    continue
                seen_candidates.add(key)
                if candidate["source_url"] in used_sources:
                    reject("source-already-used")
                    continue
                if candidate["relevance"] < 3:
                    reject("metadata-relevance-below-3", candidate)
                    continue
                # Only reject a direct hotlink to a stock-photo library's own
                # domain (its preview thumbnails carry a visible watermark).
                # A wire-service filename (e.g. "GettyImages-123.jpg") retained
                # by a legitimate outlet's own CDN is not the same thing -- the
                # outlet licensed and republished a clean copy.
                candidate_hosts = (
                    urlparse(str(candidate.get("source_url", ""))).hostname or "",
                    urlparse(str(candidate.get("image_url", ""))).hostname or "",
                )
                if any(
                    lib in host
                    for host in candidate_hosts
                    for lib in _WATERMARK_LIBRARY_HOSTS
                ):
                    reject("watermarked-stock-library", candidate)
                    continue
                matches = _candidate_matches(candidate, briefs[page])
                subject_match, year_match, event_match, person_match = matches
                if not (subject_match and person_match):
                    reject("subject-or-person-mismatch", candidate)
                    continue
                if strict and not _visual_impact_match(candidate, page):
                    reject("low-visual-impact-metadata", candidate)
                    continue
                if strict and not _visual_claim_match(story, page, candidate):
                    reject("visible-claim-mismatch", candidate)
                    continue
                anchor_match = not required_anchors or any(
                    anchor in candidate.get("search_text", "") for anchor in required_anchors
                )
                row = (candidate, matches, "exact-event" if year_match and event_match and anchor_match else "subject-archive")
                (exact_candidates if row[2] == "exact-event" else archive_candidates).append(row)
            exact_total += len(exact_candidates)
            archive_total += len(archive_candidates)
            eligible_candidates = (
                exact_candidates
                if strict
                else [*exact_candidates, *archive_candidates]
            )
            if strict and archive_candidates:
                rejection_counts["subject-archive-rejected-in-strict-mode"] = (
                    rejection_counts.get("subject-archive-rejected-in-strict-mode", 0)
                    + len(archive_candidates)
                )
                for candidate, _matches, _level in archive_candidates:
                    if str(candidate.get("source_url", "")) in curated_urls:
                        page_failed_curated.add(str(candidate["source_url"]))
            for candidate, matches, match_level in eligible_candidates:
                subject_match, year_match, event_match, person_match = matches
                downloaded = _download(candidate, page, query, folder, session)
                if downloaded and downloaded.sha256 in used_hashes:
                    downloaded.path.unlink(missing_ok=True)
                    reject("duplicate-downloaded-image", candidate)
                    continue
                if downloaded:
                    focus = str(candidate.get("focus") or (
                        "50% 22%"
                        if page == "cover" and briefs[page][3]
                        else "50% 24%" if briefs[page][3] else "50% 38%"
                    ))
                    chosen = replace(
                        downloaded,
                        focus=focus,
                        subject_match=subject_match,
                        year_match=year_match,
                        event_match=event_match,
                        person_required=briefs[page][3],
                    )
                    candidate["match_level"] = match_level
                    chosen_candidate = candidate
                    return
                reject("download-or-resolution-failed", candidate)

        providers = (
            ("curated-editorial", curated),
            ("official-media", official_candidates),
            *tuple(fetched.items()),
        )
        _evaluate([candidate for _provider, items in providers for candidate in items])
        if chosen is None and curated and not network_searched:
            # curated 候选全部下载失败/被拒：这些静态条目下一轮还会同样失败，
            # 其 source_url 计入本轮排除集，并立即放开网络检索，避免"同题重试
            # 逐字节重复同一张失败图"的死循环。
            failed_curated_urls.update(page_failed_curated)
            network_searched = True
            fetched = _fetch_network_candidates()
            providers = (
                ("curated-editorial", curated),
                ("official-media", official_candidates),
                *tuple(fetched.items()),
            )
            _evaluate(
                [candidate for _provider, items in fetched.items() for candidate in items]
            )
        if page_failed_curated:
            failed_curated_urls.update(page_failed_curated)
        if chosen:
            selected[page] = chosen
            used_sources.add(chosen.source_url)
            used_hashes.add(chosen.sha256)
            selected_record = asdict(chosen)
            selected_record.pop("path", None)
            selected_record["cached_file"] = chosen.path.name
            attempts.append(
                {
                    "page": page,
                    "status": "selected",
                    "required_event_terms": list(required_anchors),
                    "match_level": chosen_candidate.get("match_level", "exact-event"),
                    "rejection_counts": rejection_counts,
                    "source_runs": [
                        run for run in provider_runs if run.get("page") == page
                    ],
                    **selected_record,
                }
            )
        else:
            attempts.append(
                {
                    "page": page,
                    "status": "generated-visual",
                    "reason": "多源检索后无相关性和分辨率同时达标的照片",
                    "query": query,
                    "required_event_terms": list(required_anchors),
                    "providers": [name for name, _items in providers],
                    "candidate_count": candidate_total,
                    "exact_candidate_count": exact_total,
                    "archive_candidate_count": archive_total,
                    "rejection_counts": rejection_counts,
                    "failed_curated_source_urls": sorted(page_failed_curated),
                    "source_runs": [
                        run for run in provider_runs if run.get("page") == page
                    ],
                }
            )
    missing_pages = sorted(required_pages - set(selected))
    status = "pass"
    errors: list[str] = []
    degraded_pages: list[str] = []
    if strict and missing_pages:
        if "cover" in missing_pages:
            errors.append("封面缺少通过人物与场景核验的照片")
        # 内页缺图不再整题作废：该页降级为示意图/时间线（现有渲染路径本来就
        # 会在没有配图时渲染 rule-diagram / narrative-timeline），只有封面
        # 失败才弃题。
        degraded_pages = [page for page in missing_pages if page != "cover"]
    input_urls = [
        story.source_url,
        *story.evidence_urls,
        *(moment.source_url for moment in story.moments),
        *(visual.source_url for visual in selected.values()),
    ]
    input_domains = sorted(
        {
            urlparse(url).netloc.removeprefix("www.")
            for url in input_urls
            if str(url).startswith("https://")
        }
    )
    if strict and len(input_domains) < 2:
        errors.append("事实与图片输入源少于 2 个独立域名")
    if errors:
        status = "fail"
    return selected, {
        "schema_version": 1,
        "status": status,
        "story_slug": story.slug,
        "fetch_enabled": enabled,
        "strict": strict,
        "policy": "官方页面核对事件；Commons/Openverse 多源检索；逐页同时校验人物、年份、赛事/地点、分辨率与唯一性；授权信息仅记录（缺失记 unknown/unverified）不做过滤；封面缺图弃题，内页缺图降级为示意图",
        "selected_count": len(selected),
        "required_pages": sorted(required_pages),
        "missing_pages": missing_pages,
        "degraded_pages": degraded_pages,
        "failed_curated_source_urls": sorted(failed_curated_urls),
        "input_domains": input_domains,
        "providers_queried": sorted(
            {run["provider"] for run in provider_runs}
        ),
        "provider_runs": provider_runs,
        "selected_providers": sorted({visual.provider for visual in selected.values()}),
        "excluded_source_urls": sorted(excluded_source_urls),
        "errors": errors,
        "attempts": attempts,
    }


def _legacy_resolve_match_cover_visual(
    match: Match,
    folder: Path,
) -> tuple[ResolvedVisual | None, dict]:
    """Resolve an exact-player tennis photo for the daily poster cover.

    This is deliberately deterministic and uses public media indexes available
    to GitHub Actions. It never generates an image and never accepts a generic
    court, logo, scoreboard, or another player as an athlete cover.
    """
    enabled = os.environ.get("TENNISLIVE_COVER_VISUAL_FETCH", "off").lower() in {
        "1", "on", "true",
    }
    folder.mkdir(parents=True, exist_ok=True)
    players = list(match.winner_players() or [])
    for player in match.home + match.away:
        if player not in players:
            players.append(player)
    players = sorted(
        players,
        key=lambda player: (
            player.country == "CHN",
            player.seed is not None,
            -(player.rank or 9999),
        ),
        reverse=True,
    )[:3]
    attempts: list[dict] = []
    report = {
        "schema_version": 1,
        "status": "unavailable",
        "match_id": match.match_id,
        "policy": "仅接受与头条球员姓名精确匹配的赛场人物照片；Commons 与 Openverse 交叉补充；不生成 AI 图片",
        "fetch_enabled": enabled,
        "providers_queried": [],
        "attempts": attempts,
    }
    if not enabled:
        report["status"] = "disabled"
        return None, report

    session = requests.Session()
    session.headers.update({"User-Agent": _UA})
    action_terms = (
        "serve", "serving", "forehand", "backhand", "playing", "match",
        "court", "tennis player", "tournament",
    )
    for player in players:
        query = f"{player.name} tennis player"
        brief = (player.name, (), (), True)
        provider_loaders = (
            ("wikimedia-commons", _commons_candidates),
            ("openverse", _openverse_candidates),
        )
        for provider, loader in provider_loaders:
            candidates = loader(query, session)
            if provider not in report["providers_queried"]:
                report["providers_queried"].append(provider)
            candidates.sort(
                key=lambda item: (
                    any(term in str(item.get("search_text", "")).lower() for term in action_terms),
                    item.get("relevance", 0),
                    min(int(item.get("width", 0)), int(item.get("height", 0))),
                ),
                reverse=True,
            )
            for candidate in candidates[:8]:
                subject_match, _year_match, _event_match, person_match = _candidate_matches(
                    candidate, brief
                )
                record = {
                    "player": player.name,
                    "provider": provider,
                    "source_url": candidate.get("source_url", ""),
                    "subject_match": subject_match,
                    "person_match": person_match,
                    "relevance": candidate.get("relevance", 0),
                }
                if not (subject_match and person_match):
                    record["status"] = "rejected"
                    record["reason"] = "图片标题或说明未精确命中头条球员"
                    attempts.append(record)
                    continue
                downloaded = _download(candidate, "daily-cover", query, folder, session)
                if downloaded is None:
                    record["status"] = "rejected"
                    record["reason"] = "图片下载失败或分辨率不足 900x540"
                    attempts.append(record)
                    continue
                visual = replace(
                    downloaded,
                    focus="50% 24%",
                    subject_match=True,
                    person_required=True,
                )
                record.update(
                    {
                        "status": "selected",
                        "credit": visual.credit,
                        "license": visual.license,
                        "cached_file": visual.path.name,
                    }
                )
                attempts.append(record)
                report.update(
                    {
                        "status": "selected",
                        "player": player.name,
                        "provider": provider,
                        "source_url": visual.source_url,
                        "credit": visual.credit,
                        "license": visual.license,
                    }
                )
                return visual, report
    return None, report


def _daily_cover_players(match: Match) -> list:
    """Rank only participants from the lead match, keeping the China angle."""
    winners = list(match.winner_players() or [])
    players = list(match.home + match.away)
    players.sort(
        key=lambda player: (
            player.country == "CHN",
            player in winners,
            player.seed is not None,
            -(player.rank or 9999),
        ),
        reverse=True,
    )
    return players[:3]


def _daily_cover_queries(match: Match, player_name: str) -> tuple[str, ...]:
    event = match.tournament.name
    year = str(match.start_utc.year) if match.start_utc is not None else ""
    opponents = " ".join(
        player.name for player in match.home + match.away if player.name != player_name
    )
    return tuple(
        dict.fromkeys(
            (
                " ".join(
                    filter(
                        None,
                        (player_name, opponents, event, year, "tennis match photo"),
                    )
                ),
                " ".join(
                    filter(
                        None,
                        (
                            player_name,
                            opponents,
                            event,
                            "tennis forehand backhand serving in action",
                        ),
                    )
                ),
            )
        )
    )


def _daily_cover_text(candidate: dict) -> str:
    return " ".join(
        str(candidate.get(key, ""))
        for key in (
            "search_text",
            "image_text",
            "title",
            "alt",
            "caption",
            "source_title",
            "source_description",
            "source_url",
            "image_url",
        )
    ).lower()


def _daily_cover_visual_descriptor(candidate: dict) -> str:
    """Text that describes pixels, excluding URLs and broad article context."""
    return " ".join(
        str(candidate.get(key, ""))
        for key in ("image_text", "alt", "caption", "title", "source_title")
    ).lower()


def _identity_words(value: str) -> tuple[str, ...]:
    return tuple(re.findall(r"[a-z0-9]+", value.casefold()))


def _contains_identity_phrase(text: str, words: tuple[str, ...]) -> bool:
    if not words:
        return False
    normalized = " ".join(_identity_words(text))
    phrase = " ".join(words)
    return bool(re.search(rf"(?<![a-z0-9]){re.escape(phrase)}(?![a-z0-9])", normalized))


def _player_name_matches(
    name: str,
    text: str,
    *,
    surname_aliases: tuple[str, ...] | None = None,
) -> bool:
    """Match a full name or an explicit surname at token boundaries.

    A shared given name is never sufficient evidence.  Callers that know the
    full match field can pass only aliases unique to that participant.
    """
    words = _identity_words(name)
    if not words:
        return False
    if _contains_identity_phrase(text, words):
        return True
    aliases = surname_aliases if surname_aliases is not None else (words[-1],)
    return any(
        len(alias) >= 3 and _contains_identity_phrase(text, (alias,))
        for alias in aliases
    )


def _player_identity_aliases(player, participants: list) -> tuple[str, ...]:
    """Return surname/display-surname aliases unique within this match."""
    words = _identity_words(player.name)
    if not words:
        return ()
    aliases = [words[-1]]
    # Official Asian-tour copy commonly uses family-name-first display while
    # normalized feeds may store the same player as given-name first.
    if str(player.country or "").upper() in {"CHN", "HKG", "TPE", "JPN", "KOR"}:
        aliases.append(words[0])
    other_words = {
        token
        for other in participants
        if other is not player
        for token in _identity_words(other.name)
    }
    return tuple(dict.fromkeys(alias for alias in aliases if alias not in other_words))


def _player_identity_matches(player, text: str, participants: list) -> bool:
    return _player_name_matches(
        player.name,
        text,
        surname_aliases=_player_identity_aliases(player, participants),
    )


def _daily_event_terms(name: str, city: str = "") -> tuple[str, ...]:
    normalized = " ".join(re.sub(r"[^a-z0-9]+", " ", name.casefold()).split())
    aliases: list[str] = []
    compact = normalized.replace(" ", "")
    if "usopen" in compact:
        aliases.extend(("us open", "flushing meadows"))
    if "frenchopen" in compact or "rolandgarros" in compact:
        aliases.extend(("french open", "roland garros"))
    if "australianopen" in compact:
        aliases.extend(("australian open", "melbourne"))
    if "wimbledon" in compact:
        aliases.append("wimbledon")
    if "olympic" in compact:
        aliases.extend(("olympic", "olympics"))
    aliases.extend(sorted(_tokens(city), key=len, reverse=True))
    aliases.extend(sorted(_tokens(name), key=len, reverse=True))
    return tuple(dict.fromkeys(term for term in aliases if term))


def _exact_match_context(match: Match, candidate: dict) -> dict:
    text = _daily_cover_text(candidate)
    participants = [*match.home, *match.away]
    side_names = []
    for side in (match.home, match.away):
        side_names.append(
            any(_player_identity_matches(player, text, participants) for player in side)
        )
    event_terms = _daily_event_terms(
        match.tournament.name,
        match.tournament.city or "",
    )
    event_match = bool(event_terms) and any(term in text for term in event_terms)
    year = str(match.start_utc.year) if match.start_utc is not None else ""
    year_match = bool(year and year in text)
    both_sides_match = all(side_names)
    # A repeated rivalry or annual tournament is not enough to identify one
    # match.  Daily covers must prove both participants, the event and the
    # current edition; otherwise an attractive archive photo can silently
    # replace the match named by the headline.
    exact_match = both_sides_match and event_match and year_match
    return {
        "exact_match": exact_match,
        "both_sides_match": both_sides_match,
        "event_match": event_match,
        "year_match": year_match,
    }


def _daily_cover_metadata_score(
    match: Match,
    candidate: dict,
    scene: dict,
) -> tuple[int, bool, bool]:
    context = _exact_match_context(match, candidate)
    event_match = context["event_match"]
    year_match = context["year_match"]
    scene_points = {
        "on_court_reaction": 34,
        "solo_trophy": 32,
        "match_action": 24,
    }.get(scene["scene"], 0)
    provider_points = {
        "official-atp-youtube": 6,
        "official-match-media": 5,
        "wikimedia-commons": 4,
        "bing-web-image": 3,
        "openverse": 2,
        "flickr-public": 1,
    }.get(str(candidate.get("provider", "")), 1)
    score = 25 + scene_points + provider_points
    if context["exact_match"]:
        score += 15
    if event_match:
        score += 10
    if year_match:
        score += 5
    score += min(5, max(0, int(candidate.get("relevance", 0))))
    return score, event_match, year_match


def _cover_face_priority_bonus(prominent_faces: int) -> int:
    """Prefer an expressive match-time face over a merely detectable body."""
    return 18 if prominent_faces >= 1 else 0


def _parse_official_feed_time(value: str) -> datetime | None:
    raw = value.strip()
    if not raw:
        return None
    try:
        if raw.endswith("Z"):
            raw = raw[:-1] + "+00:00"
        parsed = datetime.fromisoformat(raw)
    except ValueError:
        return None
    if parsed.tzinfo is None:
        parsed = parsed.replace(tzinfo=timezone.utc)
    return parsed


def _atp_feed_date_matches(match: Match, published_at: str) -> bool:
    """Accept official uploads from the Beijing match day or following day."""
    if match.start_utc is None:
        return False
    published = _parse_official_feed_time(published_at)
    if published is None:
        return False
    started = match.start_utc
    if started.tzinfo is None:
        started = started.replace(tzinfo=timezone.utc)
    match_date = started.astimezone(_BEIJING).date()
    published_date = published.astimezone(_BEIJING).date()
    return published_date in {match_date, match_date + timedelta(days=1)}


def _atp_event_matches(match: Match, text: str) -> bool:
    """Require a meaningful tournament or host-city anchor in official text."""
    normalized = " ".join(re.sub(r"[^a-z0-9]+", " ", text.casefold()).split())
    anchors = _daily_event_terms(
        match.tournament.name,
        match.tournament.city or "",
    )
    return bool(anchors and any(anchor in normalized for anchor in anchors))


def _atp_official_cover_candidates(
    match: Match,
    session: requests.Session,
) -> list[dict]:
    """Discover fresh exact-match images from ATP's verified YouTube feed.

    The RSS publication timestamp proves the current edition; title and
    description must independently name both sides and the event. The image is
    still evaluated later by the common scene, pixel-quality and 3:4 crop gate.
    """
    if getattr(match.tour, "value", str(match.tour)).upper() != "ATP":
        return []
    try:
        response = session.get(ATP_YOUTUBE_FEED, timeout=12)
        response.raise_for_status()
        entries = parse_official_youtube_feed_entries(
            str(response.text),
            channel_id=ATP_YOUTUBE_CHANNEL_ID,
            tour="ATP",
        )
    except (requests.RequestException, VideoPipelineError, TypeError, ValueError):
        return []

    selected: list[dict] = []
    participants = [*match.home, *match.away]
    player_query = " ".join(player.name for player in match.home + match.away)
    for entry in entries:
        source_text = " ".join(
            (
                entry.candidate.title,
                entry.description,
                entry.published_at,
                entry.candidate.url,
            )
        ).lower()
        if not any(term in source_text for term in _ATP_MATCH_VIDEO_TERMS):
            continue
        if any(term in source_text for term in _ATP_NON_MATCH_VIDEO_TERMS):
            continue
        if not all(
            any(_player_identity_matches(player, source_text, participants) for player in side)
            for side in (match.home, match.away)
        ):
            continue
        if not _atp_event_matches(match, source_text):
            continue
        if not _atp_feed_date_matches(match, entry.published_at):
            continue
        candidate = {
            "provider": "official-atp-youtube",
            "source_url": entry.candidate.url,
            "image_url": entry.thumbnail_url,
            "credit": "ATP Tour",
            "license": "official public match media",
            "width": 1280,
            "height": 720,
            "relevance": _relevance(
                f"{player_query} {match.tournament.name}", source_text
            ),
            "search_text": source_text,
            # Preserve only supplied metadata. Pixel QA below must prove that
            # the thumbnail actually contains a prominent athlete.
            "image_text": entry.candidate.title.lower(),
            "source_title": entry.candidate.title,
            "source_description": entry.description,
            "published_at": entry.published_at,
            "official_channel_id": ATP_YOUTUBE_CHANNEL_ID,
        }
        # Keep the same exact-match contract used by every other provider.
        if _exact_match_context(match, candidate)["exact_match"]:
            selected.append(candidate)
    return selected


_OFFICIAL_RESOLUTION_PROFILE_DOMAINS = (
    # WTA 官方图库与两巡回赛/四大满贯官网的文章头图常以 1280x720 发布：
    # 真实、当届、可署名的现场照，不该被面向图库横图的 900x1200 底线枪毙。
    "photoresources.wtatennis.com",
    "wtatennis.com",
    "atptour.com",
    "wimbledon.com",
    "rolandgarros.com",
    "ausopen.com",
    "usopen.org",
)


def _official_resolution_profile(candidate: dict) -> str:
    """Name the fixed official resolution profile a candidate qualifies for."""
    if (
        candidate.get("provider") == "official-atp-youtube"
        and candidate.get("official_channel_id") == ATP_YOUTUBE_CHANNEL_ID
        and re.fullmatch(
            r"https://i\.ytimg\.com/vi/[A-Za-z0-9_-]+/maxresdefault\.jpg",
            str(candidate.get("image_url", "")),
        )
    ):
        return "official-youtube-maxres-1280x720"
    hosts = tuple(
        (urlparse(str(candidate.get(key, ""))).hostname or "").casefold()
        for key in ("image_url", "source_url")
    )
    if any(
        host == domain or host.endswith(f".{domain}")
        for host in hosts
        for domain in _OFFICIAL_RESOLUTION_PROFILE_DOMAINS
    ):
        return "official-tour-media-1280x720"
    return ""


def _apply_official_maxres_resolution_profile(candidate: dict, audit: dict) -> dict:
    """Recognize fixed official 1280x720 assets without skipping QA.

    YouTube's highest thumbnail endpoint is capped at 1280x720, and WTA
    photoresources / tour and Grand Slam newsroom OG images publish at the
    same profile. Exact official candidates may use that documented profile,
    while sharpness, contrast, information, face count and 3:4 crop safety
    remain hard requirements.
    """
    profile = _official_resolution_profile(candidate)
    if not profile:
        return audit
    width = int(audit.get("width", 0))
    height = int(audit.get("height", 0))
    short_side, long_side = sorted((width, height))
    if short_side < 720 or long_side < 1280:
        return audit
    failures = list(audit.get("hard_failures", []))
    if "resolution-below-900x1200" not in failures:
        return audit
    failures.remove("resolution-below-900x1200")
    updated = dict(audit)
    updated["hard_failures"] = failures
    updated["status"] = "pass" if not failures else "fail"
    updated["resolution_profile"] = profile
    return updated


_OFFICIAL_TOUR_MEDIA_DOMAINS = (
    "wtatennis.com",
    "atptour.com",
)


class _SocialMetadataParser(HTMLParser):
    """Collect social-card metadata without an extra HTML dependency."""

    def __init__(self) -> None:
        super().__init__()
        self.meta: dict[str, str] = {}
        self.image_src = ""
        self.title_parts: list[str] = []
        self._in_title = False

    def handle_starttag(self, tag: str, attrs) -> None:
        values = {str(key).lower(): str(value or "") for key, value in attrs}
        tag = tag.lower()
        if tag == "title":
            self._in_title = True
        elif tag == "meta":
            key = (values.get("property") or values.get("name") or "").lower()
            content = values.get("content", "").strip()
            if key and content and key not in self.meta:
                self.meta[key] = content
        elif tag == "link":
            rel = {part.lower() for part in values.get("rel", "").split()}
            if "image_src" in rel and not self.image_src:
                self.image_src = values.get("href", "").strip()

    def handle_endtag(self, tag: str) -> None:
        if tag.lower() == "title":
            self._in_title = False

    def handle_data(self, data: str) -> None:
        if self._in_title and data.strip():
            self.title_parts.append(data.strip())

    @property
    def title(self) -> str:
        return " ".join(self.title_parts).strip()


class _WtaVideoHubParser(HTMLParser):
    """Collect WTA video article links and their visible labels."""

    def __init__(self) -> None:
        super().__init__()
        self.links: list[tuple[str, str]] = []
        self._href = ""
        self._text: list[str] = []

    def handle_starttag(self, tag: str, attrs) -> None:
        if tag.lower() != "a":
            return
        values = {str(key).lower(): str(value or "") for key, value in attrs}
        href = values.get("href", "").strip()
        if re.search(r"(?:^|/)videos/\d+/", href, re.I):
            self._href = href
            self._text = []

    def handle_endtag(self, tag: str) -> None:
        if tag.lower() == "a" and self._href:
            self.links.append((self._href, " ".join(self._text).strip()))
            self._href = ""
            self._text = []

    def handle_data(self, data: str) -> None:
        if self._href and data.strip():
            self._text.append(data.strip())


def _is_official_tour_media_url(url: str) -> bool:
    hostname = (urlparse(url).hostname or "").casefold()
    return any(
        hostname == domain or hostname.endswith(f".{domain}")
        for domain in _OFFICIAL_TOUR_MEDIA_DOMAINS
    )


def _high_resolution_official_image_url(url: str) -> str:
    """Upgrade social-card thumbnails while restoring their original ratio."""
    parsed = urlparse(html.unescape(url))
    hostname = (parsed.hostname or "").casefold()
    query = dict(parse_qsl(parsed.query, keep_blank_values=True))
    if hostname == "photoresources.wtatennis.com":
        try:
            current_width = int(query.get("width", "0") or 0)
        except ValueError:
            current_width = 0
        query["width"] = str(max(2000, current_width))
        # WTA OG metadata normally requests a forced 1200x630 social crop.
        # Width-only requests expose the full source aspect ratio instead.
        query.pop("height", None)
    elif hostname.endswith("atptour.com") and "width" in query:
        try:
            current_width = int(query.get("width", "0") or 0)
        except ValueError:
            current_width = 0
        query["width"] = str(max(2000, current_width))
        query.pop("height", None)
    return urlunparse(parsed._replace(query=urlencode(query)))


def _wta_video_hub_candidates(
    match: Match,
    session: requests.Session,
) -> list[dict]:
    """Discover exact-match WTA video pages before opening article metadata.

    The public hub is the primary source. WTA's official video sitemap is a
    freshness fallback because newly published highlights can reach the
    sitemap several hours before a cached hub page. Both sources only discover
    article URLs; the article's own metadata remains the acceptance proof.
    """
    discovered: list[tuple[str, str]] = []
    for hub_url in (
        "https://www.wtatennis.com/videos",
        "https://www.wtatennis.com/videos/highlights",
    ):
        try:
            response = session.get(hub_url, timeout=15)
            response.raise_for_status()
        except requests.RequestException:
            continue
        parser = _WtaVideoHubParser()
        try:
            parser.feed(response.text)
        except (TypeError, ValueError):
            continue
        discovered.extend(
            (urljoin(str(response.url or hub_url), href), label)
            for href, label in parser.links
        )

    sitemap_url = "https://www.wtatennis.com/sitemap/videos.xml"
    try:
        response = session.get(sitemap_url, timeout=20)
        response.raise_for_status()
        for value in re.findall(r"<loc>\s*([^<]+?/videos/\d+/[^<]+)\s*</loc>", response.text, re.I):
            discovered.append((html.unescape(value.strip()), ""))
    except requests.RequestException:
        pass

    candidates: list[dict] = []
    participants = [*match.home, *match.away]
    seen: set[str] = set()
    for source_url, label in discovered:
        source_url = source_url.strip()
        if source_url in seen or not _is_official_tour_media_url(source_url):
            continue
        seen.add(source_url)
        discovery_text = " ".join((label, unquote(urlparse(source_url).path))).lower()
        side_matches = [
            any(
                _player_identity_matches(player, discovery_text, participants)
                for player in side
            )
            for side in (match.home, match.away)
        ]
        if not all(side_matches):
            continue
        candidates.append(
            {
                "provider": "wta-video-hub",
                "source_url": source_url,
                "image_url": "",
                "credit": "wtatennis.com",
                "license": "WTA 官方公开页面图片 · 资讯引用",
                "width": 0,
                "height": 0,
                "relevance": _relevance(
                    " ".join(player.name for player in match.home + match.away),
                    discovery_text,
                ),
                "search_text": discovery_text,
                "image_text": discovery_text,
                "discovered_via": "wta-video-hub",
            }
        )
    return candidates


def _expand_official_source_candidate(
    match: Match,
    candidate: dict,
    session: requests.Session,
) -> dict | None:
    """Expand an exact WTA/ATP result into its high-resolution OG image.

    Only the source page's own head metadata may establish the match. Generic
    tournament and scores pages therefore cannot borrow the players from the
    search query and masquerade as an exact-match photograph.
    """
    source_url = str(candidate.get("source_url", "")).strip()
    if not source_url.startswith("https://") or not _is_official_tour_media_url(source_url):
        return None
    try:
        response = session.get(source_url, timeout=12)
        response.raise_for_status()
    except requests.RequestException:
        return None
    final_url = str(response.url or source_url)
    if not _is_official_tour_media_url(final_url):
        return None

    parser = _SocialMetadataParser()
    try:
        parser.feed(response.text)
    except (TypeError, ValueError):
        return None
    meta = parser.meta
    image_url = next(
        (
            meta.get(key, "").strip()
            for key in (
                "og:image:secure_url",
                "og:image",
                "twitter:image",
                "twitter:image:src",
            )
            if meta.get(key, "").strip()
        ),
        parser.image_src,
    )
    if not image_url:
        return None
    title = meta.get("og:title") or meta.get("twitter:title") or parser.title
    description = (
        meta.get("og:description")
        or meta.get("twitter:description")
        or meta.get("description")
        or ""
    )
    image_alt = meta.get("og:image:alt") or meta.get("twitter:image:alt") or ""
    # Deliberately omit candidate.search_text: it may include the search query,
    # while only the official page itself can prove this is the same match.
    # The dated official media path is useful edition evidence. WTA highlight
    # titles often name both players and the event but omit the calendar year.
    source_text = " ".join(
        (title, description, image_alt, final_url, html.unescape(image_url))
    ).lower()
    def meta_int(key: str) -> int:
        match_value = re.search(r"\d+", meta.get(key, ""))
        return int(match_value.group()) if match_value else 0

    expanded = {
        **candidate,
        "provider": "official-match-media",
        "source_url": final_url,
        "image_url": _high_resolution_official_image_url(
            urljoin(final_url, html.unescape(image_url))
        ),
        "credit": (urlparse(final_url).hostname or "Official tour media").removeprefix("www."),
        "license": "官方公开页面图片 · 资讯引用",
        "width": meta_int("og:image:width"),
        "height": meta_int("og:image:height"),
        "relevance": _relevance(
            f"{' '.join(player.name for player in match.home + match.away)} "
            f"{match.tournament.name}",
            source_text,
        ),
        "search_text": source_text,
        "image_text": " ".join((image_alt, title, image_url)).lower(),
        "source_title": title,
        "source_description": description,
        "expanded_from_provider": candidate.get("provider", ""),
    }
    if not _exact_match_context(match, expanded)["exact_match"]:
        return None
    return expanded


_RECAP_NEWS_RSS = (
    "https://news.google.com/rss/search?q={query}&hl=en-US&gl=US&ceid=US:en"
)


def _decode_google_news_article_url(link: str) -> str:
    """Extract the publisher URL from a Google News RSS article link.

    ``news.google.com/rss/articles/<id>`` 已不再 302 跳转到出版方，而是返回
    一个 JS 中转页；``<id>`` 是 base64url 的 protobuf，旧式 ID 直接内嵌目标
    URL。这里不完整解析 protobuf——URL 是其中唯一以 ``https://`` 开头的可打印
    子串，正则即可取出。新式 ID 的载荷是 ``AU_yqL`` 前缀的内部 token，剥掉
    前缀再按 base64 解一层；仍解不出说明本地无法还原（需要调 Google 内部
    接口），返回空串交给调用方回退到官方新闻列表页。
    """
    parsed = urlparse(link)
    hostname = (parsed.hostname or "").casefold()
    if hostname != "news.google.com" and not hostname.endswith(".news.google.com"):
        return ""
    id_match = re.search(r"/articles/([A-Za-z0-9_-]+)", parsed.path)
    if not id_match:
        return ""

    def first_https_url(raw: bytes) -> str:
        for found in re.findall(rb"https?://[!-~]+", raw):
            url = found.decode("ascii", "ignore")
            if url.startswith("https://"):
                return url
        return ""

    def b64(data: bytes | str) -> bytes:
        if isinstance(data, str):
            data = data.encode("ascii")
        return base64.urlsafe_b64decode(data + b"=" * (-len(data) % 4))

    try:
        decoded = b64(id_match.group(1))
    except ValueError:
        return ""
    url = first_https_url(decoded)
    if url:
        return url
    for token in re.findall(rb"AU_yqL([A-Za-z0-9_-]+)", decoded):
        try:
            url = first_https_url(b64(token))
        except ValueError:
            continue
        if url:
            return url
    return ""


def _wta_news_listing_urls(match: Match, session: requests.Session) -> list[str]:
    """Fallback discovery: read the WTA newsroom listing and match surnames.

    Google News 的 RSS 链接解不出出版方地址（或索引本身不可用）时，唯一还在
    供图的官方赛后报道仍能从 wtatennis.com/news 列表页拿到——按参赛双方姓氏
    过滤文章链接，文章自身元数据仍是后续接受与否的唯一凭据。
    """
    if match.tour is None or match.tour.value != "WTA":
        return []
    try:
        response = session.get("https://www.wtatennis.com/news", timeout=15)
        response.raise_for_status()
    except requests.RequestException:
        return []
    surnames = [
        re.findall(r"[^\W\d_]{2,}", player.name)[-1].casefold()
        for player in (*match.home, *match.away)
        if re.findall(r"[^\W\d_]{2,}", player.name)
    ]
    urls: list[str] = []
    for href in re.findall(
        r'href=["\']([^"\']*/news/\d+/[^"\']+)["\']', response.text, re.I
    ):
        url = urljoin("https://www.wtatennis.com/", html.unescape(href.strip()))
        if not _is_official_tour_media_url(url):
            continue
        path_text = unquote(urlparse(url).path).casefold()
        if any(surname in path_text for surname in surnames):
            urls.append(url)
    return list(dict.fromkeys(urls))


def _recap_search_query(match: Match) -> str:
    """Scope a news query to the tour's official newsroom plus both surnames."""
    site = (
        "site:wtatennis.com/news"
        if match.tour is not None and match.tour.value == "WTA"
        else "site:atptour.com/en/news"
    )
    surnames = [
        re.findall(r"[^\W\d_]{2,}", player.name)[-1]
        for player in (match.home[:1] + match.away[:1])
        if re.findall(r"[^\W\d_]{2,}", player.name)
    ]
    return " ".join([site, *(f'"{name}"' for name in surnames)])


def _official_recap_candidates(
    match: Match,
    session: requests.Session,
) -> list[dict]:
    """Find the tour's own recap of this match and take its match photograph.

    Low-profile fixtures have no stock-library coverage at all: on
    2026-07-25 every image provider returned zero candidates for an ATP 250
    quarterfinal, so the cover fell back to a branded court graphic. The one
    place a genuine photograph of that match reliably exists is the tour's
    own write-up of it.

    _daily_editorial_candidates only reads links already attached to the
    match, and a fixture nobody flagged carries none -- hence this lookup.
    Discovery goes through the same Google News official-domain index the
    trend radar already uses, and only the single article it points at is
    fetched; the project deliberately does not crawl the tour sites in bulk.
    Every hit still passes _expand_official_source_candidate, which accepts a
    page only when its own metadata names both players, so an unrelated
    article cannot supply the photo.
    """
    query = _recap_search_query(match)
    root = None
    try:
        response = session.get(
            _RECAP_NEWS_RSS.format(query=quote_plus(query)), timeout=12
        )
        response.raise_for_status()
        root = ElementTree.fromstring(response.content)
    except (requests.RequestException, ElementTree.ParseError):
        root = None

    urls: list[str] = []
    if root is not None:
        for item in root.findall(".//item")[:8]:
            link = (item.findtext("link") or "").strip()
            if not link.startswith("https://"):
                continue
            url = link
            # 括号修复：hostname 可能是 None，先落到空串再做包含判断。
            if "news.google." in (urlparse(link).hostname or ""):
                # RSS 链接现在指向 JS 中转页而非 302，跟随跳转拿不到出版方
                # 地址；从链接自身解码目标 URL，解不出的条目直接跳过。
                url = _decode_google_news_article_url(link)
                if not url:
                    continue
            if not url.startswith("https://") or not _is_official_tour_media_url(url):
                continue
            urls.append(url)
    if not urls:
        # Google News 索引不可用或全部解码失败：直抓官方新闻列表页按姓氏匹配。
        urls = _wta_news_listing_urls(match, session)

    candidates: list[dict] = []
    seen: set[str] = set()
    for url in urls[:8]:
        if url in seen:
            continue
        seen.add(url)
        expanded = _expand_official_source_candidate(
            match, {"source_url": url, "provider": "official-recap-search"}, session
        )
        if expanded is not None:
            expanded["provider"] = "official-recap-search"
            candidates.append(expanded)
    return candidates


def _daily_editorial_candidates(
    match: Match,
    player_name: str,
    session: requests.Session,
) -> list[dict]:
    """Extract exact-player social images from match-linked editorial pages."""
    urls = [match.editorial_url, *match.schedule_source_urls]
    urls.extend(
        str(signal.get("url", "")).strip()
        for signal in match.trend_signals
        if isinstance(signal, dict)
        and str(signal.get("kind", "")) == "official-news"
    )
    candidates: list[dict] = []
    for url in dict.fromkeys(str(item or "").strip() for item in urls):
        if not url.startswith("https://") or "news.google." in url:
            continue
        try:
            response = session.get(url, timeout=10)
            response.raise_for_status()
        except requests.RequestException:
            continue
        image_match = re.search(
            r'<meta[^>]+property=["\']og:image["\'][^>]+content=["\']([^"\']+)',
            response.text,
            re.I,
        ) or re.search(
            r'<meta[^>]+content=["\']([^"\']+)["\'][^>]+property=["\']og:image["\']',
            response.text,
            re.I,
        )
        if not image_match:
            continue
        title_match = re.search(r"<title[^>]*>(.*?)</title>", response.text, re.I | re.S)
        description_match = re.search(
            r'<meta[^>]+(?:property|name)=["\'](?:og:description|description)["\'][^>]+content=["\']([^"\']+)',
            response.text,
            re.I,
        )
        alt_match = re.search(
            r'<meta[^>]+property=["\']og:image:alt["\'][^>]+content=["\']([^"\']+)',
            response.text,
            re.I,
        )
        title = re.sub(r"<[^>]+>", " ", title_match.group(1) if title_match else "")
        description = re.sub(
            r"<[^>]+>", " ", description_match.group(1) if description_match else ""
        )
        alt = re.sub(r"<[^>]+>", " ", alt_match.group(1) if alt_match else "")
        text = " ".join((title, description, alt, url)).lower()
        if not all(token in text for token in _tokens(player_name)):
            continue
        domain = urlparse(url).netloc.removeprefix("www.")
        candidates.append(
            {
                "provider": "official-match-media",
                "source_url": url,
                "image_url": _high_resolution_official_image_url(
                    urljoin(url, html.unescape(image_match.group(1)))
                ),
                "credit": domain,
                "license": "公开网页图片 · 资讯引用",
                "width": 0,
                "height": 0,
                "relevance": _relevance(f"{player_name} {match.tournament.name}", text),
                "search_text": text,
                "image_text": " ".join((player_name, alt, title)).lower(),
            }
        )
    return candidates


def resolve_match_cover_visual(
    match: Match,
    folder: Path,
) -> tuple[ResolvedVisual | None, dict]:
    """Select the strongest action-led image from the headline match."""
    enabled = os.environ.get("TENNISLIVE_COVER_VISUAL_FETCH", "off").lower() in {
        "1",
        "on",
        "true",
    }
    strict = os.environ.get("TENNISLIVE_COVER_VISUAL_STRICT", "on").lower() in {
        "1",
        "on",
        "true",
    }
    # 名义门槛 72 与现实脱节：历史上实际入选封面的分数集中在 65~71，72 只会
    # 把本可用的当场真图挡在门外、退回品牌底图。默认对齐现实取 65。
    minimum_score = int(os.environ.get("TENNISLIVE_COVER_VISUAL_MIN_SCORE", "65"))
    max_downloads = int(os.environ.get("TENNISLIVE_COVER_VISUAL_DOWNLOADS", "10"))
    folder.mkdir(parents=True, exist_ok=True)
    players = _daily_cover_players(match)
    attempts: list[dict] = []
    report = {
        "schema_version": 2,
        "status": "unavailable",
        "match_id": match.match_id,
        "match_players": [player.name for player in match.home + match.away],
        "candidate_players": [player.name for player in players],
        "headline_hot": has_editorial_heat(match),
        "headline_eligible": has_editorial_heat(match) or is_headline_match(match),
        "headline_players": [
            player.name
            for player in match.home + match.away
            if has_editorial_heat(match) or is_headline_player(player)
        ],
        "china_priority": True,
        "policy": (
            "只接受能同时证明双方球员与当届赛事的头条比赛现场图；中国球员优先；"
            "当场比赛中的清晰正脸、庆祝或情绪瞬间优先，至少须有像素验证的突出人物；"
            "训练、热身、赛前合照、摆拍、发布会和多人颁奖照直接淘汰；"
            "多源候选全部评分后择优"
        ),
        "fetch_enabled": enabled,
        "strict": strict,
        "minimum_score": minimum_score,
        "providers_queried": [],
        "attempts": attempts,
    }
    if not enabled:
        report["status"] = "disabled"
        return None, report

    session = requests.Session()
    session.headers.update({"User-Agent": _UA})
    provider_loaders = (
        ("wikimedia-commons", _commons_candidates),
        ("openverse", _openverse_candidates),
        ("bing-web-image", _bing_candidates),
    )
    flickr_enabled = os.environ.get("TENNISLIVE_COVER_FLICKR", "off").lower() in {
        "1", "on", "true"
    }
    report["flickr_enabled"] = flickr_enabled
    if flickr_enabled:
        provider_loaders = (*provider_loaders, ("flickr-public", _flickr_candidates))
    pool: list[tuple[object, str, dict]] = []
    # ATP 官方 YouTube 视频缩略图（maxresdefault.jpg）经常是宣传拼接图（真实
    # 比赛照片只占一部分，其余是赛事VI条纹/文字），而封面裁切只保证检测到的
    # 人脸不被切掉，不校验裁切框其余区域是否仍是同一张真实照片——2026-07-24
    # 生产环境实际出现过封面裁切框跨进拼接图案区域的情况。封面场景不再使用
    # 这个来源；_atp_official_cover_candidates 本身保留，供其它场景复用。
    wta_official_enabled = os.environ.get(
        "TENNISLIVE_COVER_WTA_OFFICIAL", "off"
    ).lower() in {"1", "on", "true"}
    wta_hub_candidates = (
        _wta_video_hub_candidates(match, session)
        if wta_official_enabled
        else []
    )
    report["wta_official_enabled"] = wta_official_enabled
    if wta_official_enabled:
        report["providers_queried"].append("wta-video-hub")
    if wta_hub_candidates:
        hub_query = " ".join(player.name for player in match.home + match.away)
        pool.extend((players[0], hub_query, item) for item in wta_hub_candidates)
    report["wta_video_hub_candidates"] = len(wta_hub_candidates)
    search_jobs: list[tuple[object, str, str, object]] = []
    # 官方媒体图只能从比赛已关联的链接里抠 og:image，没有链接就一张都取不到。
    # 报告里记下可用链接数，否则"这场没有官方报道"会被误读成"官方源挂了"。
    editorial_urls = len(
        {
            str(url or "").strip()
            for url in [match.editorial_url, *match.schedule_source_urls]
            + [
                str(signal.get("url", ""))
                for signal in match.trend_signals
                if isinstance(signal, dict)
                and str(signal.get("kind", "")) == "official-news"
            ]
            if str(url or "").strip().startswith("https://")
        }
    )
    report["editorial_source_urls"] = editorial_urls

    from .cover_registry import registry_summary, should_widen_search

    stock_channels = tuple(provider for provider, _loader in provider_loaders)
    widen = should_widen_search(stock_channels)
    report["source_registry"] = registry_summary()
    report["widened_by_registry"] = widen

    for player in players:
        queries = _daily_cover_queries(match, player.name)
        direct = _daily_editorial_candidates(match, player.name, session)
        if direct and "official-match-media" not in report["providers_queried"]:
            report["providers_queried"].append("official-match-media")
        pool.extend((player, queries[0], item) for item in direct)
        for query in queries:
            for provider, loader in provider_loaders:
                if provider not in report["providers_queried"]:
                    report["providers_queried"].append(provider)
                search_jobs.append((player, query, provider, loader))

    def fetch_job(job):
        player, query, provider, loader = job
        # 图片检索器各自吞掉网络异常并返回空列表，于是"这个源本来就没有这位
        # 球员的照片"和"这个源今天调不通"在报告里长得一样。2026-07-25 四个头条
        # 候选全部 attempts=0、只能退回品牌底图，却无从判断该修哪个源。
        worker_session = requests.Session()
        worker_session.headers.update({"User-Agent": _UA})
        try:
            return player, query, provider, loader(query, worker_session), None
        except Exception as exc:  # noqa: BLE001 - 单个源失败不该中断整轮检索
            return player, query, provider, [], f"{type(exc).__name__}: {exc}"
        finally:
            if hasattr(worker_session, "close"):
                worker_session.close()

    # 每个源各自记账：返回了多少候选、报了什么错，直接写进 cover_visual.json。
    provider_results: dict[str, dict] = {
        provider: {"candidates": 0, "queries": 0, "errors": []}
        for provider, _loader in provider_loaders
    }
    with ThreadPoolExecutor(max_workers=min(8, len(search_jobs) or 1)) as executor:
        for player, query, provider, items, error in executor.map(fetch_job, search_jobs):
            stat = provider_results.setdefault(
                provider, {"candidates": 0, "queries": 0, "errors": []}
            )
            stat["queries"] += 1
            if error and error not in stat["errors"]:
                stat["errors"].append(error)
            for item in items:
                stat["candidates"] += 1
                item = dict(item)
                item["provider"] = provider
                pool.append((player, query, item))
    report["provider_results"] = provider_results

    # 图库对低关注度场次几乎没有覆盖，但巡回赛官方一定会写这场的赛后报道，
    # 那篇文章的头图就是当场比赛的真实照片。
    #
    # 原本只在"没有已关联官方链接"或台账判定图库 barren 时才检索。可台账要
    # 连续空 3 期才放开，明知本轮候选池已经是空的仍跳过 recap、落到品牌底
    # 图。现在候选池为空就立即启用 recap 检索；台账记录本身保留。
    if players and (not editorial_urls or widen or not pool):
        recap = _official_recap_candidates(match, session)
        report["official_recap_candidates"] = len(recap)
        if recap:
            report["providers_queried"].append("official-recap-search")
            recap_query = _recap_search_query(match)
            pool.extend((players[0], recap_query, item) for item in recap)

    expanded_urls: set[str] = set()
    expanded_count = 0
    for player, query, candidate in list(pool):
        source_url = str(candidate.get("source_url", "")).strip()
        if source_url in expanded_urls or not _is_official_tour_media_url(source_url):
            continue
        expanded_urls.add(source_url)
        expanded = _expand_official_source_candidate(match, candidate, session)
        if expanded is None:
            continue
        pool.append((player, query, expanded))
        expanded_count += 1
    if expanded_count:
        report["providers_queried"].append("official-match-media")
    report["official_pages_checked"] = len(expanded_urls)
    report["official_pages_expanded"] = expanded_count

    # 封面永远不使用 ATP 官方 YouTube 视频缩略图（maxresdefault.jpg）：这类
    # 缩略图几乎都是宣传拼接图——真实比赛照片只占一部分，其余是赛事VI条纹、
    # 徽标和"HIGHLIGHTS"之类的大字。像素级质检只判断人脸有没有被裁掉，不校验
    # 裁切框其余区域是否仍属于同一张真实照片，于是拼接的图案文字会跟着进最终
    # 封面（2026-07-24 与 07-25 两次生产事故都是这么来的）。
    #
    # 曾经短暂把它当"其它来源全空时的最后兜底"，但那是错的：真正的空池兜底是
    # cards.py 的 branded_fallback（本地已核验人物照 / 品牌封面），画面干净且
    # 不会误导，优先级必须高于带文字的拼接缩略图。_atp_official_cover_candidates
    # 保留给非封面场景使用。

    candidates: list[tuple[object, str, dict, dict, int, bool, bool]] = []
    participants = [*match.home, *match.away]
    seen: set[str] = set()
    for player, query, candidate in pool:
        identity = str(candidate.get("image_url") or candidate.get("source_url") or "")
        if not identity or identity in seen:
            continue
        seen.add(identity)
        candidate_text = _daily_cover_text(candidate)
        subject_match = _player_identity_matches(player, candidate_text, participants)
        negative_visual = any(
            term in _daily_cover_visual_descriptor(candidate)
            for term in _NEGATIVE_PERSON_TERMS
        )
        person_match = subject_match and not negative_visual
        context = _exact_match_context(match, candidate)
        scene = classify_cover_scene(_daily_cover_visual_descriptor(candidate))
        metadata_score, event_match, year_match = _daily_cover_metadata_score(
            match, candidate, scene
        )
        china_bonus = 6 if player.country == "CHN" else 0
        metadata_score += china_bonus
        record = {
            "player": player.name,
            "provider": candidate.get("provider", ""),
            "source_url": candidate.get("source_url", ""),
            "subject_match": subject_match,
            "person_match": person_match,
            "both_sides_match": context["both_sides_match"],
            "exact_match": context["exact_match"],
            "event_match": event_match,
            "year_match": year_match,
            "scene": scene["scene"],
            "china_priority_bonus": china_bonus,
            "scene_evidence": {
                "motion": scene["motion_terms"],
                "reaction": scene["reaction_terms"],
                "trophy": scene["trophy_terms"],
                "rejected": scene["rejected_terms"],
            },
            "metadata_score": metadata_score,
        }
        hard_failures: list[str] = []
        if not (subject_match and person_match):
            hard_failures.append("headline-match-player-mismatch")
        if not context["exact_match"]:
            hard_failures.append("not-the-exact-headline-match")
        if scene["scene"] == "static_or_group":
            hard_failures.append("static-or-group-photo")
        if any(term in _daily_cover_text(candidate) for term in _WATERMARK_LIBRARY_TERMS):
            hard_failures.append("watermarked-stock-library")
        if hard_failures:
            fallback_eligible = (
                hard_failures == ["not-the-exact-headline-match"]
                and subject_match
                and person_match
                and event_match
                and year_match
                and scene["scene"] != "static_or_group"
            )
            if not fallback_eligible:
                record.update(status="rejected", hard_failures=hard_failures)
                attempts.append(record)
                continue
            record["fallback_eligible"] = True
        candidates.append(
            (player, query, candidate, record, metadata_score, event_match, year_match)
        )

    candidates.sort(
        key=lambda item: (
            item[4],
            min(int(item[2].get("width", 0)), int(item[2].get("height", 0))),
            int(item[2].get("width", 0)) * int(item[2].get("height", 0)),
        ),
        reverse=True,
    )
    qualified: list[tuple[float, ResolvedVisual, dict]] = []
    degraded: list[tuple[float, ResolvedVisual, dict]] = []
    for player, query, candidate, record, metadata_score, event_match, year_match in candidates[:max_downloads]:
        downloaded = _download(candidate, "daily-cover", query, folder, session)
        if downloaded is None:
            record.update(
                status="rejected",
                hard_failures=["download-failed-or-resolution-below-900x540"],
            )
            attempts.append(record)
            continue
        audit = _apply_official_maxres_resolution_profile(
            candidate,
            assess_cover_image(downloaded.path),
        )
        failures = list(audit.get("hard_failures", []))
        prominent_faces = int(audit.get("prominent_faces", 0) or 0)
        prominent_bodies = int(audit.get("prominent_bodies", 0) or 0)
        face_priority_bonus = _cover_face_priority_bonus(prominent_faces)
        total_score = round(
            metadata_score + float(audit.get("score", 0)) + face_priority_bonus,
            1,
        )
        if prominent_faces < 1 and "no-prominent-face" not in failures:
            failures.append("no-prominent-face")
        official_body_override = (
            candidate.get("provider") == "official-match-media"
            and record["exact_match"]
            and record["both_sides_match"]
            and event_match
            and year_match
            and record["scene"] in {"match_action", "on_court_reaction", "solo_trophy"}
            and prominent_bodies >= 1
        )
        if official_body_override and "no-prominent-face" in failures:
            failures.remove("no-prominent-face")
            audit = {
                **audit,
                "status": "pass" if not failures else "fail",
                "hard_failures": list(failures),
                "waived_failures": ["no-prominent-face"],
                "person_override": "official-exact-match-body",
            }
            record["person_evidence"] = {
                "mode": "official-exact-match-body",
                "prominent_bodies": prominent_bodies,
                "detectors": [
                    str(value) for value in audit.get("body_detectors", [])
                ],
            }
        if record["scene"] == "unknown" and prominent_faces:
            # Pixel evidence proves a person is prominent; it does not claim
            # an action that the source metadata never described.
            record["scene"] = "prominent_person"
            record["scene_evidence"]["pixel"] = [
                f"{prominent_faces} prominent face(s)",
                *[str(value) for value in audit.get("face_detectors", [])],
            ]
        if total_score < minimum_score:
            failures.append(f"quality-score-below-{minimum_score}")
        record.update(
            {
                "status": "qualified" if not failures else "rejected",
                "quality": audit,
                "quality_score": total_score,
                "face_priority_bonus": face_priority_bonus,
                "hard_failures": failures,
                "cached_file": downloaded.path.name,
            }
        )
        attempts.append(record)
        if record.get("fallback_eligible") and (
            not failures or failures == [f"quality-score-below-{minimum_score}"]
        ):
            degraded.append((total_score, downloaded, record))
            continue
        if failures:
            if failures == [f"quality-score-below-{minimum_score}"]:
                degraded.append((total_score, downloaded, record))
            else:
                downloaded.path.unlink(missing_ok=True)
            continue
        visual = replace(
            downloaded,
            focus=str(audit.get("focus", "50% 28%")),
            subject_match=True,
            year_match=year_match,
            event_match=event_match,
            person_required=True,
        )
        qualified.append((total_score, visual, record))

    if not qualified and degraded:
        degraded.sort(key=lambda item: item[0], reverse=True)
        selected_score, selected, selected_record = degraded[0]
        selected_record["status"] = "selected"
        report.update(
            {
                "status": "fallback",
                "fallback_reason": f"quality-score-below-{minimum_score}",
                "fallback_person": True,
                "selected_player": selected_record["player"],
                "exact_match": selected_record["exact_match"],
                "both_sides_match": selected_record["both_sides_match"],
                "scene": selected_record["scene"],
                "person_evidence": selected_record.get("person_evidence", {}),
                "quality_score": selected_score,
                "quality": selected_record["quality"],
                "event_match": selected.event_match,
                "year_match": selected.year_match,
                "provider": selected.provider,
                "source_url": selected.source_url,
                "credit": selected.credit,
                "license": selected.license,
                "focus": selected.focus,
            }
        )
        return selected, report
    if not qualified:
        report["errors"] = [
            "没有找到同时满足当场比赛、运动场景、画质和竖版安全裁切的照片"
        ]
        return None, report

    qualified.sort(key=lambda item: item[0], reverse=True)
    selected_score, selected, selected_record = qualified[0]
    selected_record["status"] = "selected"
    for _score, visual, record in qualified[1:]:
        record["status"] = "rejected"
        record["reason"] = "quality-score-lower-than-selected"
        visual.path.unlink(missing_ok=True)
    report.update(
        {
            "status": "selected",
            "selected_player": selected_record["player"],
            "exact_match": selected_record["exact_match"],
            "both_sides_match": selected_record["both_sides_match"],
            "scene": selected_record["scene"],
            "person_evidence": selected_record.get("person_evidence", {}),
            "quality_score": selected_score,
            "quality": selected_record["quality"],
            "event_match": selected.event_match,
            "year_match": selected.year_match,
            "provider": selected.provider,
            "source_url": selected.source_url,
            "credit": selected.credit,
            "license": selected.license,
            "focus": selected.focus,
        }
    )
    return selected, report
