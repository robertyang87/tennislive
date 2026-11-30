"""今日赛程卡：预计时间的推算、取材优先级、分页、以及"不带看点"。

这些规则都是踩过之后定下来的，落成测试而不是只写在注释里：
- 2026-07-28 那天 32 场里有 16 场 ESPN 只给轮次不给时间，卡上一律「待官方排期」
- 同一天混进来一个 WTA 125，13 场比三个巡回赛级别赛事加起来还多
- 7 场按 6 切会把第二页留成一张孤卡，整页九成是空的
"""

from datetime import datetime, timezone

from tennislive.models import MatchStatus, Player, Tour
from tennislive.render.schedule_time import (
    ESTIMABLE_PLACEHOLDERS,
    has_estimated_times,
    match_key,
    round_rank,
    schedule_time_display,
)

from conftest import make_match

UTC = timezone.utc


def sched(
    *,
    match_id,
    round_name="Round 1",
    start=None,
    status_text=None,
    tournament="Mubadala DC Open",
    tour=Tour.ATP,
    discipline="Men's Singles",
    home="Alpha Player",
    away="Beta Player",
    home_country="USA",
    away_country="FRA",
    doubles=False,
):
    m = make_match(
        match_id=match_id,
        tournament=tournament,
        tour=tour,
        round_name=round_name,
        discipline=discipline,
        status=MatchStatus.SCHEDULED,
        winner=None,
        sets=(),
        tiebreaks=(),
        start_utc=start,
        home_name=home,
        away_name=away,
        home_country=home_country,
        away_country=away_country,
    )
    if doubles:
        # Match.is_doubles 看的是每边的人数，不是 discipline 字段——只改
        # discipline 造出来的仍是单打，测试会静默地什么也没验到。
        m.home.append(Player(name="Alpha Partner", country=home_country))
        m.away.append(Player(name="Beta Partner", country=away_country))
    m.schedule_time_status = status_text
    return m


# ---------- 预计时间 ----------


def test_later_round_without_a_time_is_anchored_after_the_earlier_round():
    """后一轮必然排在同赛事同项目前一轮的最后一场之后——这是赛制决定的下界。"""
    r1_early = sched(match_id="a", start=datetime(2026, 7, 28, 15, 0, tzinfo=UTC),
                     status_text="single-source")
    r1_late = sched(match_id="b", start=datetime(2026, 7, 28, 17, 0, tzinfo=UTC),
                    status_text="single-source")
    r2 = sched(match_id="c", round_name="Round 2", status_text="unpublished")

    display = schedule_time_display([r1_early, r1_late, r2])
    # 17:00 UTC = 北京 01:00（次日）；取的是前一轮最晚的一场，不是最早的
    assert display[match_key(r2)] == "01:00 后*"


def test_same_round_borrows_its_own_disciplines_start_time():
    """同轮次通常同一时段开赛；先按同项目找，找不到才放开。"""
    singles = sched(match_id="s", start=datetime(2026, 7, 28, 15, 0, tzinfo=UTC),
                    status_text="single-source")
    doubles_known = sched(
        match_id="d1", discipline="Men's Doubles", doubles=True, status_text="single-source",
        start=datetime(2026, 7, 28, 16, 30, tzinfo=UTC),
    )
    doubles_blank = sched(
        match_id="d2", discipline="Men's Doubles", doubles=True, status_text="unpublished"
    )

    display = schedule_time_display([singles, doubles_known, doubles_blank])
    # 借的是同为双打的 16:30（北京 00:30），不是单打那场的 15:00
    assert display[match_key(doubles_blank)] == "预计 00:30*"


def test_an_event_with_no_known_time_at_all_stays_unscheduled():
    """一个已知时间都没有时，宁可承认不知道，也不拿平均值糊上去。"""
    lonely = sched(match_id="x", round_name="Round 2", status_text="unpublished")
    display = schedule_time_display([lonely])
    assert display[match_key(lonely)] in ESTIMABLE_PLACEHOLDERS


def test_estimates_never_cross_events():
    """别的赛事的开赛时间不是这场的证据。"""
    dc = sched(match_id="dc", start=datetime(2026, 7, 28, 15, 0, tzinfo=UTC),
               status_text="single-source")
    memphis = sched(match_id="mem", round_name="Round 2", status_text="unpublished",
                    tournament="The Memphis Classic", tour=Tour.WTA,
                    discipline="Women's Singles")
    display = schedule_time_display([dc, memphis])
    assert display[match_key(memphis)] in ESTIMABLE_PLACEHOLDERS


def test_conflicting_sources_are_not_papered_over_with_an_estimate():
    """「时间待核」是多源冲突，用推算覆盖它等于把冲突藏起来。"""
    known = sched(match_id="k", start=datetime(2026, 7, 28, 15, 0, tzinfo=UTC),
                  status_text="single-source")
    conflicted = sched(match_id="c", round_name="Round 2", status_text="conflict")
    display = schedule_time_display([known, conflicted])
    assert display[match_key(conflicted)] == "时间待核"


def test_an_official_exact_time_is_never_overwritten():
    exact = sched(match_id="e", start=datetime(2026, 7, 28, 15, 0, tzinfo=UTC),
                  status_text="official-exact")
    display = schedule_time_display([exact])
    assert display[match_key(exact)] == "23:00"
    assert "*" not in display[match_key(exact)]


def test_estimate_marker_drives_the_footnote():
    assert has_estimated_times(["23:00", "预计 22:00*"])
    assert not has_estimated_times(["23:00", "待官方排期"])


def test_round_rank_puts_earlier_rounds_higher():
    """推算依赖这个方向：第一轮的权重必须大于第二轮、决赛最小。"""
    r1 = sched(match_id="1", round_name="Round 1")
    r2 = sched(match_id="2", round_name="Round 2")
    final = sched(match_id="f", round_name="Final")
    assert round_rank(r1) > round_rank(r2) > round_rank(final)


# ---------- 取材优先级 ----------












# ---------- 分页 ----------






# ---------- 分组与级别 ----------








# ---------- 页面本身 ----------


















# ---------- 推送文案 ----------


def _cn_lead():
    m = sched(
        match_id="z", tour=Tour.WTA, discipline="Women's Singles",
        start=datetime(2026, 7, 28, 17, 0, tzinfo=UTC), status_text="single-source",
        home="Alexandra Eala", home_country="PHI",
        away="Zheng Qinwen", away_country="CHN",
    )
    m.home[0].rank, m.home[0].seed = 28, None
    m.away[0].rank, m.away[0].seed = 123, None
    m.court = "Stadium"
    return m


def test_title_fits_the_xiaohongshu_budget():
    """标题超过 20 字左右会被小红书截断，读者看到的是半句话。"""
    from datetime import date

    from tennislive.render.schedule_post import TITLE_MAX, _width, post_title

    title = post_title(date(2026, 7, 28), _cn_lead())
    assert _width(title) <= TITLE_MAX, title
    assert len(title) <= TITLE_MAX
    assert not any(c.isspace() for c in title)
    assert title.startswith("7.28今日赛程|")


def test_title_never_drops_the_two_names():
    """砍长度时球场、排名、轮次都能丢，两个人名不能——那是读者点进来的理由。"""
    from datetime import date

    from tennislive.render.schedule_post import post_title

    title = post_title(date(2026, 7, 28), _cn_lead())
    assert "郑钦文" in title and "伊埃拉" in title


def test_lead_prefers_the_chinese_match_with_the_stronger_opponent():
    """同为中国单打时看对手排名——对手越强，这一问越有分量。"""
    from tennislive.render.schedule_post import pick_lead

    strong = _cn_lead()
    weak = sched(
        match_id="w", tour=Tour.WTA, discipline="Women's Singles",
        home="Wang Xinyu", home_country="CHN", away="Julieta Pareja",
    )
    weak.home[0].rank, weak.home[0].seed = 42, None
    weak.away[0].rank, weak.away[0].seed = None, None
    assert pick_lead([weak, strong]) is strong


def test_body_only_lists_matches_that_are_on_the_cards():
    """正文和图对不上，读者第一眼就发现。"""
    from tennislive.render.schedule_post import post_body

    a = sched(match_id="a", home="Alpha One", away="Beta One")
    b = sched(match_id="b", home="Gamma Two", away="Delta Two")
    display = schedule_time_display([a, b])
    body = post_body([a], display)
    assert "Alpha One" in body
    assert "Gamma Two" not in body, "列进了没上卡的那场"
    # 一个赛事标题 + 一行比赛
    assert len([ln for ln in body.splitlines() if ln.strip()]) == 2


def test_copy_button_only_appears_when_the_link_is_known_reachable():
    """宁可不放按钮，也不放一个 404 的死链——微信消息发出去收不回来。

    踩过：GitHub Pages 只服务 main，而赛程包是在特性分支上生成的，Pages 永远
    取不到，按钮点开就是 404。图片没事是因为它们走 jsDelivr 并钉在 commit SHA
    上；pushplus.wait_for_images 也帮不上，它故意把 Pages 链接排除在外。
    """
    from datetime import date

    from tennislive.render.pushmsg import to_schedule_push_html

    day = date(2026, 7, 28)
    text = "7.28 今日赛程 | 标题\n\n🎾 正文\n"
    without = to_schedule_push_html(day, ["a.jpg"], xhs_text=text, copy_url=None)
    assert "copy.html" not in without
    assert "分别复制标题" not in without

    with_link = to_schedule_push_html(
        day, ["a.jpg"], xhs_text=text,
        copy_url="https://example.invalid/copy.html",
    )
    assert "分别复制标题" in with_link


def test_the_push_always_carries_a_copyable_title_and_body():
    """复制页不可达时，消息本身必须还能长按复制——否则文案就传不出去。"""
    from datetime import date

    from tennislive.render.pushmsg import to_schedule_push_html

    html_out = to_schedule_push_html(
        date(2026, 7, 28), ["a.jpg"],
        xhs_text="7.28 今日赛程 | 郑钦文凌晨1点战伊埃拉\n\n🎾 正文一行\n",
        copy_url=None,
    )
    assert "郑钦文凌晨1点战伊埃拉" in html_out
    assert "长按可复制标题" in html_out
    assert "正文一行" in html_out


# ---------- 全局收口 ----------








# ---------- 跨天标识 ----------


def test_next_day_matches_are_marked():
    """跨日窗口让「今日赛程」里有一半场次落在北京次日凌晨。

    只印「预计 01:00」看不出是哪天的 01:00——读者会当成今天白天已经过去的
    那个点。郑钦文那场正是 17:00Z = 北京次日 01:00。
    """
    from datetime import date

    today = date(2026, 7, 28)
    same_day = sched(match_id="a", start=datetime(2026, 7, 28, 15, 0, tzinfo=UTC),
                     status_text="single-source")
    next_day = sched(match_id="b", start=datetime(2026, 7, 28, 17, 0, tzinfo=UTC),
                     status_text="single-source")
    display = schedule_time_display([same_day, next_day], today=today)
    assert display[match_key(same_day)] == "预计 23:00*"
    assert display[match_key(next_day)] == "预计 +1 01:00*"


def test_the_estimate_anchor_carries_the_day_marker_too():
    """「…后」那种下界，锚点本身跨天时也要标出来。"""
    from datetime import date

    r1 = sched(match_id="a", start=datetime(2026, 7, 28, 17, 0, tzinfo=UTC),
               status_text="single-source")
    r2 = sched(match_id="b", round_name="Round 2", status_text="unpublished")
    display = schedule_time_display([r1, r2], today=date(2026, 7, 28))
    assert display[match_key(r2)] == "+1 01:00 后*"


def test_no_day_marker_without_a_reference_date():
    """不传 today 就不标——没有基准日就没法判断跨没跨天，不能瞎标。"""
    m = sched(match_id="a", start=datetime(2026, 7, 28, 17, 0, tzinfo=UTC),
              status_text="single-source")
    assert "+1" not in schedule_time_display([m])[match_key(m)]




# ---------- 正文的字数预算 ----------


def test_caption_fits_the_thousand_character_budget():
    """小红书正文上限一千字，超了后半截读者看不到。"""
    from datetime import date

    from tennislive.render.schedule_post import (
        CAPTION_MAX_CHARS,
        pick_lead,
        schedule_post,
    )

    many = [sched(match_id=f"m{i}") for i in range(60)]
    display = schedule_time_display(many, today=date(2026, 7, 28))
    post = schedule_post(date(2026, 7, 28), many, display, pick_lead(many))
    assert len(post) <= CAPTION_MAX_CHARS, len(post)


def test_caption_fills_the_budget_rather_than_stopping_early():
    """预算内要尽量装满——留着半页空白等于少列了重要场次。"""
    from datetime import date

    from tennislive.render.schedule_post import (
        CAPTION_MAX_CHARS,
        pick_lead,
        schedule_post,
    )

    many = [sched(match_id=f"m{i}") for i in range(60)]
    display = schedule_time_display(many, today=date(2026, 7, 28))
    post = schedule_post(date(2026, 7, 28), many, display, pick_lead(many))
    # 再多放一场就会超，说明确实装满了（一行约 40 字）
    assert len(post) > CAPTION_MAX_CHARS - 80, len(post)


def test_caption_drops_round_robin_so_no_event_vanishes():
    """装不下时按赛事轮流丢弃末尾，不能把靠后的赛事整段砍掉。"""
    from tennislive.render.schedule_post import post_body

    big = [sched(match_id=f"b{i}") for i in range(20)]
    small = [
        sched(match_id=f"s{i}", tournament="The Memphis Classic", tour=Tour.WTA,
              discipline="Women's Singles")
        for i in range(20)
    ]
    display = schedule_time_display(big + small)
    body = post_body(big + small, display, limit=400)
    assert "华盛顿" in body and "孟菲斯" in body, body






# ---------- 开赛时间的多方校验 ----------


def test_official_exact_times_carry_no_estimate_marker():
    """官方排期确认过的时间不带 *——那个星号是"我们自己推的"的标记。"""
    m = sched(match_id="a", start=datetime(2026, 7, 28, 17, 0, tzinfo=UTC),
              status_text="official-exact")
    assert schedule_time_display([m])[match_key(m)] == "01:00"


def test_official_order_estimate_still_carries_the_marker():
    """只给了场序、没给钟点的，仍是预计。"""
    m = sched(match_id="a", start=datetime(2026, 7, 28, 17, 0, tzinfo=UTC),
              status_text="official-order-estimate")
    assert schedule_time_display([m])[match_key(m)] == "预计 01:00*"


def test_not_before_is_not_shown_as_a_start_time():
    """`Not Before` 是下界，不是开赛时刻，卡上要说出来。

    ATP app 上这两种是分开印的：场地这一节的首场写 `Starts At 11:00 PM`，
    其余写 `Not Before 1:00 AM`。郑钦文那场是后者——跟在 23:00 那场后面，
    前一场打成三盘就往后拖。印成裸的「01:00」等于告诉熬夜的人到点开电视。
    """
    firm = sched(match_id="a", start=datetime(2026, 7, 28, 15, 0, tzinfo=UTC),
                 status_text="official-exact")
    floor = sched(match_id="b", start=datetime(2026, 7, 28, 17, 0, tzinfo=UTC),
                  status_text="official-not-before")
    display = schedule_time_display([firm, floor])

    assert display[match_key(firm)] == "23:00"
    assert display[match_key(floor)] == "不早于 01:00"
    # 两种都是官方给的时刻，都不带 *（* 只属于我们自己推的那一类）
    assert "*" not in display[match_key(floor)]


def test_not_before_keeps_the_next_day_marker():
    """跨天标识要落在钟点上，不能被「不早于」这三个字挤掉。

    赛程窗口开到北京次日 12:00，「不早于 01:00」不写 +1 就会被当成今天白天
    那个已经过去的点——两个口径叠在一起时最容易漏掉其中一个。
    """
    from datetime import date

    m = sched(match_id="a", start=datetime(2026, 7, 28, 17, 0, tzinfo=UTC),
              status_text="official-not-before")
    assert (schedule_time_display([m], today=date(2026, 7, 28))[match_key(m)]
            == "不早于 +1 01:00")




def test_caption_keeps_not_before_instead_of_shortening_it_away():
    """正文里「不早于」不能像「预计」那样省掉。

    「预计 01:00*」省成「01:00*」不丢信息——星号本身就是标记，脚注也说了。
    「不早于」没有对应的符号，省掉就变成一个看着确切的时刻，而它是下界。
    这是这一整条规矩最容易在"精简正文"时被顺手砍掉的地方。
    """
    from datetime import date

    from tennislive.render.schedule_post import schedule_post

    m = sched(match_id="a", start=datetime(2026, 7, 28, 17, 0, tzinfo=UTC),
              status_text="official-not-before")
    display = schedule_time_display([m], today=date(2026, 7, 28))
    post = schedule_post(date(2026, 7, 28), [m], display, m)

    assert "不早于 +1 01:00" in post
    assert "不早于＝官方排期，需等前一场打完才开始" in post


def test_the_registry_covers_every_event_we_publish():
    """赛程卡收录的赛事都该有官方 OOP 来源登记。

    别名要**按赛事名**写：真实数据里 city/country 恒为 None，按城市写的永远
    命不中——洛斯卡沃斯就因为表里只登记了 `los cabos` 而整站被判成非巡回赛
    级别过一次。
    """
    import json
    from pathlib import Path

    from tennislive.sources.official_schedule import _event_for_match, _load_registry

    registry = Path("data/official_schedule_sources.json")
    assert registry.exists()
    events = _load_registry(registry)
    assert json.loads(registry.read_text(encoding="utf-8"))

    for name, tour, discipline in [
        ("Mubadala DC Open", Tour.ATP, "Men's Singles"),
        ("Mubadala DC Open", Tour.WTA, "Women's Singles"),
        ("The Memphis Classic", Tour.WTA, "Women's Singles"),
        ("Mifel Tennis Open by Telcel Oppo", Tour.ATP, "Men's Singles"),
    ]:
        m = sched(match_id="x", tournament=name, tour=tour, discipline=discipline)
        assert _event_for_match(m, events) is not None, f"{tour.value} {name} 没有官方来源"


def test_cross_source_agreement_is_counted():
    """两源一致/不一致要数出来，行为落在 tests/test_official_schedule.py。

    这里只保证计数键存在，并把它接到卡面的显示上——赛程卡的时间口径全靠它。
    2026-07-28 实测 15 场官方给了时刻，其中 14 场与聚合源一致、1 场不一致
    （洛斯卡沃斯的沙波瓦洛夫那场，ESPN 比官方早 1.5 小时），按官方为准。
    """
    from datetime import date

    from tennislive.sources.official_schedule import (
        Fragment,
        OfficialDocument,
        OfficialEvent,
        _apply_document,
    )

    event = OfficialEvent(
        tour="ATP", aliases=("Mubadala DC Open",), source="ATP 官方 OOP",
        url="https://example.test/{year}/op.pdf", timezone="America/New_York",
    )
    doc = OfficialDocument(
        event=event, url="https://example.test/2026/op.pdf",
        play_date=date(2026, 7, 28),
        text="ORDER OF PLAY - TUESDAY, JULY 28, 2026",
        fragments=(
            Fragment("Not before 1:00 PM", 100, 700),
            Fragment("ALPHA", 90, 650),
            Fragment("BETA", 115, 620),
        ),
    )
    m = sched(match_id="a", home="Alpha Player", away="Beta Player",
              start=datetime(2026, 7, 28, 17, 0, tzinfo=UTC))
    counts = _apply_document([m], doc)

    assert set(counts) >= {"exact", "not_before", "conflict", "agree"}
    # 17:00Z 与官方的 1:00 PM EDT 是同一时刻，应记为一致
    assert counts["agree"] == 1 and counts["conflict"] == 0
    # 这份 OOP 写的是 Not before，所以是下界不是开赛时刻
    assert m.schedule_time_status == "official-not-before"
    # 官方给过时刻的都不带 *（* 是我们自己推的标记），但「不早于」要说出来
    assert schedule_time_display([m])[match_key(m)] == "不早于 01:00"
