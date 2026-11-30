import json
import re
from datetime import date
from pathlib import Path

from tennislive.digest import Digest
from tennislive.models import MatchStats, MatchStatus, StatPair, Tour
from tennislive.render.common import group_by_tournament, result_line, schedule_line
from tennislive.render.focus import focus_comparison, has_detailed_stats
from tennislive.render.pushmsg import (
    ASSET_REVISION_PIN_LEN,
    pin_asset_revision,
    to_copy_page,
    to_push_html,
)
from tennislive.render.xiaohongshu import plan_post, post_title, to_post

from conftest import make_match


def test_result_line_winner_perspective():
    m = make_match(winner=1, sets=((4, 6), (3, 6)), tiebreaks=())
    line = result_line(m)
    # 胜者（德约科维奇）在前，比分从胜者视角
    assert line.startswith("🇷🇸 [5]德约科维奇 2-0")
    assert "6-4 6-3" in line


def test_result_line_with_tiebreak():
    m = make_match()
    line = result_line(m)
    assert "辛纳" in line and "7-6(3)" in line


def test_schedule_line_beijing_time():
    m = make_match(status=MatchStatus.SCHEDULED, winner=None, sets=(), tiebreaks=())
    # 12:30 UTC = 20:30 北京
    assert schedule_line(m).startswith("20:30")


def test_group_by_tournament_orders_gs_first():
    gs = make_match(tournament="Wimbledon", match_id="a")
    small = make_match(tournament="Nordea Open Bastad", match_id="b")
    groups = group_by_tournament([small, gs])
    assert groups[0].name_en == "Wimbledon"
    assert "大满贯" in groups[0].title




def test_xhs_post(sample_digest):
    from tennislive.render.xiaohongshu import xhs_title_len

    post = to_post(sample_digest)
    title = post_title(sample_digest)
    assert title and "…" not in title
    assert not any(c.isspace() for c in title)
    assert len(title) <= 20  # 日期栏目数字和标点也各算一个字符
    assert title.startswith(f"{sample_digest.today.month}.{sample_digest.today.day}今日球局|")
    assert "#网球" in post
    body = post.split("\n", 2)[2]
    assert len(body) <= 520
    assert "昨夜最值回看" in post
    assert "今晚焦点｜1场" in post
    assert "📝 " in post
    assert "💬 " in post
    assert any(
        phrase in post
        for phrase in ("第一次记住", "哪句赛前提醒", "评论区押一个名字")
    )
    assert "明早一起对答案" in post
    plan, _ = plan_post(sample_digest)
    assert plan.question in plan.pinned_comment
    assert "标准答案" in plan.pinned_comment or "明早回来对照赛果" in plan.pinned_comment
    assert result_line(sample_digest.results[0]) not in post
    assert "ATP 250" not in post and "WTA 250" not in post
    assert "一场球看细一点" not in post
    assert "7:30" not in post
    assert "…" not in post and "..." not in post


def test_quarterfinal_schedule_insight_differs_by_matchup():
    """同一赛事同轮次的多场比赛不能复用同一句"分水岭"套话.

    生产环境曾出现过：一晚 4 场基茨比厄尔公开赛男单八强赛，"今晚焦点"卡片
    里 4 场的看点文案逐字相同，因为四分之一决赛此前是固定文案、不看排名/
    种子差异。
    """
    from tennislive.render.story import schedule_insight

    close = make_match(
        home_name="Mariano Navone", away_name="Quentin Halys",
        status=MatchStatus.SCHEDULED, winner=None, sets=(), tiebreaks=(),
        round_name="Quarterfinals",
    )
    close.home[0].rank, close.home[0].seed = 47, None
    close.away[0].rank, close.away[0].seed = 83, None

    lopsided = make_match(
        home_name="Alexander Bublik", away_name="Alex Molcan",
        status=MatchStatus.SCHEDULED, winner=None, sets=(), tiebreaks=(),
        round_name="Quarterfinals", match_id="qf2",
    )
    lopsided.home[0].rank, lopsided.home[0].seed = 11, 1
    lopsided.away[0].rank, lopsided.away[0].seed = 81, None

    seeded_only = make_match(
        home_name="Yannick Hanfmann", away_name="Sebastian Baez",
        status=MatchStatus.SCHEDULED, winner=None, sets=(), tiebreaks=(),
        round_name="Quarterfinals", match_id="qf3",
    )
    seeded_only.home[0].rank = seeded_only.away[0].rank = None
    seeded_only.home[0].seed, seeded_only.away[0].seed = None, 5

    lines = {
        schedule_insight(close),
        schedule_insight(lopsided),
        schedule_insight(seeded_only),
    }
    assert len(lines) == 3  # 三场不同签况必须产出三句不同的看点
    assert all("四强席位" in line or "抢七" in line or "话语权" in line for line in lines)


def test_quarterfinal_insight_survives_render_layer_truncation_intact():
    """长文案被正文渲染层按标点截断时，剩下的分句不能读起来断在半句.

    生产环境曾实际出现：'卡利尼娜占着25位排名优势，可四强席位近在眼前时，
    压力比排名更说明问题。' 在 xiaohongshu 正文渲染时被截到 34 字上限，
    砍掉了整个收尾分句，只留下不成句的'……可四强席位近在眼前时'。
    现在的模板把第一个分句写成独立完整的句子，被截断也不会读不完。
    """
    from tennislive.render.story import schedule_insight
    from tennislive.render.xiaohongshu import _short

    match = make_match(
        home_name="Tamara Korpatsch", away_name="Anhelina Kalinina",
        home_country="GER", away_country="UKR",
        status=MatchStatus.SCHEDULED, winner=None, sets=(), tiebreaks=(),
        round_name="Quarterfinals",
    )
    match.home[0].seed = match.away[0].seed = None
    match.home[0].rank, match.away[0].rank = 81, 56  # 差 25 位，命中 12<=gap<35 分支

    insight = schedule_insight(match)
    for limit in (28, 34):  # 34 = 正文非压缩上限；28 = 压缩模式上限
        truncated = _short(insight, limit)
        assert not truncated.endswith(("可", "但", "时", "而"))  # 不留悬空连接词


def test_short_never_exceeds_its_limit():
    """`_short` 的字数上限是硬约束，没有可切的标点时也不能原样放行.

    生产环境实际印出过 40 字的看点行：基茨比厄尔决赛导语 49 字，第一个逗号
    在 37 字处、已经超过 34 字预算，旧实现走到最后一行 `return cleaned`
    把 49 字整句返回，字数上限形同虚设，只留下一条"手机端过长行"的质检警告。
    """
    from tennislive.render.xiaohongshu import _short

    long_final = (
        "基茨比厄尔公开赛只剩最后一问：布勃利克（世界第11）和阿利斯（世界第83），"
        "谁能把这一周换成奖杯？"
    )
    for limit in (28, 34, 40, 52):
        assert len(_short(long_final, limit)) <= limit


def test_short_complete_rejects_fragments_that_lose_their_point():
    """截出来的片段必须能独立读完，读不完就返回空串交给上层兜底。"""
    from tennislive.render.xiaohongshu import _short_complete

    # 账号连载回忆：以日期开头，第一个逗号前只有"7月24日"
    memory = (
        "7月24日，柏格斯还在汉堡欧洲公开赛写下“连丢两盘后连追三局翻盘晋级”。"
        "今天再遇见这条线，故事已经走到下一章。"
    )
    assert _short_complete(memory, 34) == ""  # 不能印出光秃秃的"看点｜7月24日"

    # 决赛导语：冒号许下的"谁能把这一周换成奖杯"被截掉后，只剩两个人名
    final_preview = (
        "基茨比厄尔公开赛只剩最后一问：布勃利克（世界第11）和阿利斯（世界第83），"
        "谁能把这一周换成奖杯？"
    )
    assert _short_complete(final_preview, 34) == ""

    # 状语从句开头，主句被截掉
    assert _short_complete("结束16个月冠军等待后，他接下来要证明这不是一座孤立的奖杯", 28) == ""

    # 能完整读完的就要留下
    assert _short_complete("决赛门票谁都想拿，邦达尔带着4号种子出战也得先扛住压力。", 34) == (
        "决赛门票谁都想拿，邦达尔带着4号种子出战也得先扛住压力"
    )


def test_stage_angle_keys_on_the_round_not_the_display_string():
    """兜底看点按轮次取词：match_round_display() 带着"男单/女单"，当键永远落空。"""
    from datetime import date

    from tennislive.render.xiaohongshu import _STAGE_ANGLES, _stage_angle

    final = make_match(
        status=MatchStatus.SCHEDULED, winner=None, sets=(), tiebreaks=(),
        round_name="Final", discipline="Men's Singles",
    )
    assert _stage_angle(final, date(2026, 7, 25), 0) in _STAGE_ANGLES["决赛"]

    semi = make_match(
        status=MatchStatus.SCHEDULED, winner=None, sets=(), tiebreaks=(),
        round_name="Semifinals", discipline="Women's Singles",
    )
    assert _stage_angle(semi, date(2026, 7, 25), 0) in _STAGE_ANGLES["半决赛"]


def test_tonight_angle_always_reads_as_a_finished_sentence():
    """今晚焦点的看点行只有一行预算：宁可换一句说得完的，也不印半句。"""
    from tennislive.render.xiaohongshu import _tonight_section

    match = make_match(
        home_name="Alexander Bublik", away_name="Filip Misolic",
        home_country="KAZ", away_country="AUT",
        status=MatchStatus.SCHEDULED, winner=None, sets=(), tiebreaks=(),
        tournament="Generali Open Kitzbuhel", round_name="Final",
    )
    match.home[0].seed = match.away[0].seed = None
    match.home[0].rank, match.away[0].rank = 11, 83
    digest = Digest(today=date(2026, 7, 25), schedule=[match])

    for compact in (True, False):
        section, _ = _tonight_section(digest, compact=compact)
        assert section is not None
        angle_lines = [line for line in section.lines if line.startswith("看点｜")]
        assert angle_lines
        for line in angle_lines:
            assert len(line) <= (28 if compact else 34) + len("看点｜。")
            assert line.endswith(("。", "！", "？"))
            assert not line.endswith(("：。", "和。", "的。", "后。"))
            assert re.search(r"[一-鿿]", line.removeprefix("看点｜"))


def test_player_preview_names_its_subject_in_the_first_clause():
    """按标点截断后只会剩开头，所以第一个分句必须点出说的是谁.

    生产环境印出过"看点｜法网与温网冠军都写在履历里"——同一行上有两位球员，
    读者无法判断这份履历属于谁。
    """
    from tennislive.render.narrative import _PLAYER_PREVIEWS, _PLAYER_PREVIEW_VARIANTS
    from tennislive.render.xiaohongshu import _short_complete

    subjects = {
        "yuan-yue": "袁悦",
        "gao-xinyu": "高馨钰",
        "barbora-krejcikova": "克雷吉茨科娃",
        "tsitsipas": "西西帕斯",
    }
    for slug, name in subjects.items():
        texts = [_PLAYER_PREVIEWS[slug], *_PLAYER_PREVIEW_VARIANTS.get(slug, ())]
        for text in texts:
            head = _short_complete(text, 28)
            assert head, f"{slug} 的文案在 28 字上限下截不出完整句子: {text}"
            # 同一行上有两位球员，代词也不够——必须留下名字
            assert name in head, f"{slug} 截断后主语丢失: {head}"


def test_neutral_compact_opinion_rotates_by_day():
    """无中国球员的压缩兜底文案必须按日轮换，否则会撞上7天防重复 FATAL 闸门。

    生产环境曾因这句话固定不变，连续多天对同一场无中国球员的比赛
    生成完全相同的兜底文案，被当年的文案查重闸判定为复用长句而阻断发布。
    ⚠️ 那个查重模块（`render/history_dedupe.py`）2026-09-15 随日报那条线一起删了
    ——它读的是 `output/<日期>/xiaohongshu.txt` 这种日报一天一期的形状，而活着的线
    把正文写在深一层，就算调它也只返回空。**事故是真的，闸没有了**，所以这条判据
    现在是这句话不重复的唯一看守。
    """
    from datetime import date

    from tennislive.render.xiaohongshu import _opinion

    tonight = [sample_digest_match_without_chinese_player()]
    seen = {
        _opinion(None, tonight, compact=True, today=date(2026, 7, day))
        for day in range(21, 28)
    }
    assert len(seen) > 1  # 一周之内不能全是同一句


def sample_digest_match_without_chinese_player():
    return make_match(
        home_name="Tamara Korpatsch", home_country="GER",
        away_name="Julia Stusek", away_country="AUT",
        status=MatchStatus.SCHEDULED, winner=None, sets=(), tiebreaks=(),
    )


def test_xhs_preview_replaces_long_player_name_before_shortening(sample_digest, monkeypatch):
    from tennislive.render import xiaohongshu

    match = sample_digest.schedule[0]
    match.home[0].name = "Oleksandra Oliynykova"
    monkeypatch.setattr(
        xiaohongshu,
        "editorial_tonight_focus",
        lambda _matches: [match],
    )
    monkeypatch.setattr(
        xiaohongshu,
        "preview_angle",
        lambda _match, _today: (
            "Oleksandra Oliynykova背着1号种子的签位，首轮先过必须赢这一关"
        ),
    )

    section, _ = xiaohongshu._tonight_section(sample_digest, compact=True)

    assert section is not None
    assert "看点｜他背着1号种子的签位，首轮先过必须赢这一关。" in section.lines
    assert "…。" not in section.lines[-1]


def test_professional_focus_is_published_only_with_detailed_stats(sample_digest):
    match = sample_digest.results[1]
    assert not has_detailed_stats(match)

    match.stats = MatchStats(
        source="Sportradar 授权网球数据",
        aces=StatPair(7, 3),
        double_faults=StatPair(2, 5),
        first_serve_won_pct=StatPair(76, 61),
        break_points_won=StatPair(4, 1),
        break_points_chances=StatPair(8, 4),
    )

    assert has_detailed_stats(match)
    assert "一场球看细一点" in to_post(sample_digest)


def test_push_copy_page_and_button(sample_digest):
    xhs = "7.20今日球局|测试标题<1>\n\n正文第一行\n正文第二行"
    page = to_copy_page(
        xhs,
        alt_titles=["7.20今日球局|备选钩子一", "7.20今日球局|测试标题<1>", ""],
        pinned_comment="只选一边：甲还是乙？",
    )
    push_html = to_push_html(
        sample_digest, cards=["card_00_cover.png"], xhs_text=xhs
    )

    assert "复制标题" in page and "复制正文" in page
    assert "7.20今日球局|测试标题&lt;1&gt;" in page
    assert "正文第一行" in page
    # V1 §3.1：备选标题可复制；与主标题重复或为空的候选不重复展示
    assert "备选标题 2" in page and "7.20今日球局|备选钩子一" in page
    assert "备选标题 3" not in page
    assert "复制评论" in page and "只选一边：甲还是乙？" in page
    assert "copy.html" in push_html
    assert "robertyang87.github.io/tennislive" in push_html
    assert "分别复制标题 / 正文 / 置顶评论" in push_html
    assert "7.20今日球局|测试标题&lt;1&gt;" in push_html
    assert "正文第一行" in push_html
    assert push_html.index("card_00_cover.png") < push_html.index("正文第一行")


def test_pin_asset_revision_only_rewrites_valid_jsdelivr_main_urls():
    html = (
        '<img src="https://cdn.jsdelivr.net/gh/robertyang87/tennislive@main/'
        'output/2026-07-17/cards/card_00_cover.png">'
        '<img src="https://example.com/image.png">'
    )
    revision = "a1b2c3d4e5f6789012345678901234567890abcd"

    pinned = pin_asset_revision(html, revision)

    # 钉的是 revision 的**前缀**（见 ASSET_REVISION_PIN_LEN：整整 40 位会把
    # 图多的推送顶过 PushPlus 的 2 万字上限）。这条守的是「只改合法的
    # jsDelivr @main、别的一个字不动」，位数是实现细节，跟着常量走。
    assert f"tennislive@{revision[:ASSET_REVISION_PIN_LEN]}/output/" in pinned
    assert "@main/" not in pinned
    assert "https://example.com/image.png" in pinned
    assert pin_asset_revision(html, "abc123") == html
    assert pin_asset_revision(html, "not-a-commit") == html




def test_social_card_output_uses_high_quality_compact_jpeg(tmp_path):
    from PIL import Image, ImageDraw

    from tennislive.render.image_output import save_social_image

    image = Image.effect_noise((640, 480), 32).convert("RGB")
    ImageDraw.Draw(image).text((24, 24), "TENNIS 7-6 6-4", fill="white")
    lossless = tmp_path / "source.png"
    image.save(lossless, "PNG")

    output = save_social_image(image, tmp_path / "card")

    assert output.suffix == ".jpg"
    assert output.stat().st_size < lossless.stat().st_size
    with Image.open(output) as rendered:
        assert rendered.format == "JPEG"
        assert rendered.size == image.size
        assert not rendered.info.get("progressive")





def test_umag_story_has_precise_champion_timeline(tmp_path, monkeypatch):
    from tennislive.render import tournament_story

    # 隔离冷却状态文件，避免仓库 data/ 的真实状态影响断言；
    # 球员名取中性值，避免命中球员特写（其新闻分高于赛事档案）
    monkeypatch.setattr(tournament_story, "STATE_PATH", tmp_path / "story_state.json")
    match = make_match(
        tournament="Plava Laguna Croatia Open Umag",
        home_name="Player One",
        away_name="Player Two",
    )
    story = tournament_story.pick_tournament_story(
        Digest(today=date(2026, 7, 17), results=[match])
    )

    assert story is not None
    assert [moment.date for moment in story.moments] == ["2006-07-30", "2021-07-25"]
    assert "瓦林卡" in story.moments[0].player
    assert "6-2、6-2" in story.moments[1].detail
    assert "44 场" in story.facts[1]


def test_story_cooldown_prevents_repeat(tmp_path, monkeypatch):
    from tennislive.render import tournament_story

    monkeypatch.setattr(tournament_story, "STATE_PATH", tmp_path / "story_state.json")
    match = make_match(
        tournament="Plava Laguna Croatia Open Umag",
        home_name="Player One",
        away_name="Player Two",
    )
    digest = Digest(today=date(2026, 7, 17), results=[match])

    first = tournament_story.pick_tournament_story(digest)
    assert first is not None and first.slug == "umag"
    tournament_story.mark_story_used(first.slug, digest.today)

    # 次日仍在冷却期：换讲冷知识兜底，不重复也不留白；冷却期满恢复赛事优先
    # （同日重跑不换卡，见 test_story_pick_is_idempotent_within_same_day）
    next_day = Digest(today=date(2026, 7, 18), results=[match])
    second = tournament_story.pick_tournament_story(next_day)
    assert second is not None and second.slug != "umag"
    assert second.kind == "trivia"
    later = Digest(today=date(2026, 8, 17), results=[match])
    assert tournament_story.pick_tournament_story(later).slug == "umag"


def test_story_slot_never_empty(tmp_path, monkeypatch):
    """没有可讲的赛事/球员时用冷知识兜底；全部冷却时重讲最久远的一条."""
    from tennislive.render import tournament_story

    monkeypatch.setattr(tournament_story, "STATE_PATH", tmp_path / "story_state.json")
    match = make_match(
        tournament="Some Unknown Cup",
        home_name="Player One",
        away_name="Player Two",
    )
    digest = Digest(today=date(2026, 7, 18), results=[match])

    first = tournament_story.pick_tournament_story(digest)
    assert first is not None and first.kind == "trivia"

    # 第一条最早用过，其余冷知识晚一天——全部冷却时应重讲最早那条
    tournament_story.mark_story_used(first.slug, date(2026, 7, 1))
    for story in tournament_story.STORIES:
        if story.kind == "trivia" and story.slug != first.slug:
            tournament_story.mark_story_used(story.slug, date(2026, 7, 2))

    again = tournament_story.pick_tournament_story(digest)
    assert again is not None and again.slug == first.slug


def test_relevant_news_alone_surfaces_a_candidate_topic(tmp_path, monkeypatch):
    """News untethered to any scheduled match still lifts its knowledge topic.

    '相关新闻本身也是热点': a rule/record/retirement headline in the global
    trend pool should raise its topic above the bare viral prior even on a day
    with no matching match on the schedule, and outrank a higher-prior
    evergreen that has no news behind it.
    """
    from tennislive.render import tournament_story
    from tennislive.render.tournament_story import (
        _TRIVIA_VIRAL_PRIOR,
        _trivia_topic_score,
        find_story_by_slug,
        tournament_story_candidates,
    )

    monkeypatch.setattr(
        tournament_story, "STATE_PATH", tmp_path / "story_state.json"
    )
    hawkeye = find_story_by_slug("hawkeye")
    prior = _TRIVIA_VIRAL_PRIOR["hawkeye"]

    quiet = Digest(today=date(2026, 7, 24))
    assert _trivia_topic_score(hawkeye, quiet) == prior  # no news, no matches

    news_day = Digest(
        today=date(2026, 7, 24),
        trend_signals=[
            {
                "kind": "official-news",
                "source": "ATP Tour",
                "title": (
                    "Electronic line calling replaces line judges "
                    "at every tour event"
                ),
            }
        ],
    )
    assert _trivia_topic_score(hawkeye, news_day) > prior
    # Even though longest-match (prior 10) outranks hawkeye on a quiet day,
    # the news-hot topic wins when news backs it and nothing backs the rest.
    trivia = [s for s in tournament_story_candidates(news_day) if s.kind == "trivia"]
    assert trivia and trivia[0].slug == "hawkeye"


def test_trend_radar_exposes_full_signal_pool_including_unmatched_news():
    """apply_trend_signals returns every fetched signal, matched or not."""
    from tennislive.research.trends import TrendSignal, apply_trend_signals

    unmatched = TrendSignal(
        kind="official-news",
        source="WTA",
        title="Some off-court tennis headline",
        url="https://wtatennis.com/news/x",
        published_at="2026-07-24T00:00:00+00:00",
    )

    result = apply_trend_signals([], signals=[unmatched])

    assert result.signals == 1
    assert result.matched_matches == 0
    assert [s["title"] for s in result.all_signals] == [
        "Some off-court tennis headline"
    ]






def test_adhoc_knowledge_marker_gates_daily_but_never_adhoc(tmp_path, monkeypatch):
    """Ad-hoc marks today's knowledge slot; the daily flow reads it, ad-hoc doesn't."""
    from tennislive.render import tournament_story

    monkeypatch.setattr(
        tournament_story, "STATE_PATH", tmp_path / "story_state.json"
    )
    today = date(2026, 7, 24)

    assert tournament_story.adhoc_knowledge_published_on(today) is False

    # A regular cooldown mark must not be mistaken for an ad-hoc publish.
    tournament_story.mark_story_used("big-three", today)
    assert tournament_story.adhoc_knowledge_published_on(today) is False

    tournament_story.mark_adhoc_knowledge_published(today)
    assert tournament_story.adhoc_knowledge_published_on(today) is True
    # Only today is claimed; a different day is still open.
    assert tournament_story.adhoc_knowledge_published_on(date(2026, 7, 25)) is False
    # The reserved marker coexists with the slug cooldown, not clobbering it.
    assert tournament_story._load_state().get("big-three") == today.isoformat()


def test_trivia_candidates_follow_live_topic_then_viral_prior(tmp_path, monkeypatch):
    from tennislive.render import tournament_story

    monkeypatch.setattr(tournament_story, "STATE_PATH", tmp_path / "story_state.json")
    match = make_match(
        tournament="Some Unknown Cup",
        home_name="Player One",
        away_name="Player Two",
    )

    evergreen = tournament_story.tournament_story_candidates(
        Digest(today=date(2026, 7, 23), results=[match])
    )
    assert next(story for story in evergreen if story.kind == "trivia").slug == "longest-match"

    match.media_heat = 30
    match.search_heat = 25
    match.trend_signals = [
        {
            "kind": "official-news",
            "source": "Wimbledon",
            "title": "Electronic line calling and Hawk-Eye explained",
        },
        {
            "kind": "search-trend",
            "source": "Google Trends",
            "title": "Hawk-Eye tennis",
        },
    ]
    topical = tournament_story.tournament_story_candidates(
        Digest(today=date(2026, 7, 23), results=[match])
    )
    assert next(story for story in topical if story.kind == "trivia").slug == "hawkeye"


def test_trivia_topic_score_recognises_chinese_player_without_text_signal():
    from tennislive.render import tournament_story

    match = make_match(
        tournament="Some Unknown Cup",
        home_name="Zheng Qinwen",
        away_name="Player Two",
    )
    match.home[0].country = "CHN"
    match.search_heat = 20
    digest = Digest(today=date(2026, 7, 23), results=[match])
    china = next(story for story in tournament_story.STORIES if story.slug == "china-tennis")
    longest = next(
        story for story in tournament_story.STORIES if story.slug == "longest-match"
    )

    assert tournament_story._trivia_topic_score(
        china, digest
    ) > tournament_story._trivia_topic_score(longest, digest)


def test_wishlist_records_uncovered_hot_winners(tmp_path, monkeypatch):
    """昨日热门胜者不在故事库时记入扩库清单；库内球员不重复记."""
    import json

    from tennislive.render import tournament_story

    monkeypatch.setattr(
        tournament_story, "WISHLIST_PATH", tmp_path / "story_wishlist.json"
    )
    covered = make_match(
        tournament="Wimbledon",
        home_name="Jannik Sinner",
        away_name="Player Two",
        winner=0,
        match_id="a",
    )
    uncovered = make_match(
        tournament="Wimbledon",
        home_name="Flavio Cobolli",
        away_name="Player Four",
        winner=0,
        match_id="b",
    )
    digest = Digest(today=date(2026, 7, 19), results=[covered, uncovered])

    tournament_story.record_story_wishlist(digest)
    wishlist = json.loads((tmp_path / "story_wishlist.json").read_text("utf-8"))

    assert "flavio cobolli" in wishlist
    assert wishlist["flavio cobolli"]["hits"] == 1
    assert wishlist["flavio cobolli"]["evidence"][0]["tournament"] == "Wimbledon"
    assert not any("sinner" in key for key in wishlist)  # 库内球员不进清单

    # workflow 重试不会把同一天同一场比赛重复计数
    tournament_story.record_story_wishlist(digest)
    wishlist = json.loads((tmp_path / "story_wishlist.json").read_text("utf-8"))
    assert wishlist["flavio cobolli"]["hits"] == 1
    assert len(wishlist["flavio cobolli"]["evidence"]) == 1

    # 旧版已经产生的重复记录也会在下一次运行时归一化
    entry = wishlist["flavio cobolli"]
    entry["hits"] = 3
    entry["evidence"] *= 3
    (tmp_path / "story_wishlist.json").write_text(
        json.dumps(wishlist, ensure_ascii=False), encoding="utf-8"
    )
    tournament_story.record_story_wishlist(digest)
    repaired = json.loads((tmp_path / "story_wishlist.json").read_text("utf-8"))
    assert repaired["flavio cobolli"]["hits"] == 1
    assert len(repaired["flavio cobolli"]["evidence"]) == 1


def test_dramatic_loser_is_a_headliner(tmp_path, monkeypatch):
    """带伤退赛/遭爆冷的输球方与胜者同级：热度属于比赛事件，不只属于赢家."""
    import json

    from dataclasses import replace

    from tennislive.models import MatchStatus
    from tennislive.render import tournament_story

    monkeypatch.setattr(tournament_story, "STATE_PATH", tmp_path / "story_state.json")
    monkeypatch.setattr(
        tournament_story, "WISHLIST_PATH", tmp_path / "story_wishlist.json"
    )
    fake_img = tmp_path / "img.jpg"
    fake_img.write_bytes(b"\xff\xd8fake")
    monkeypatch.setattr(
        tournament_story,
        "STORIES",
        tuple(replace(s, image=fake_img) for s in tournament_story.STORIES),
    )

    # 德约带伤退赛输球 + 乌马格赛事进行中：输球方的球员特写应压过赛事档案
    retired = make_match(
        tournament="Plava Laguna Croatia Open Umag",
        home_name="Player One",
        away_name="Novak Djokovic",
        winner=0,
        status=MatchStatus.RETIRED,
    )
    digest = Digest(today=date(2026, 7, 20), results=[retired])

    story = tournament_story.pick_tournament_story(digest)
    assert story is not None and story.slug == "djokovic"

    # 扩库清单也记录高事件性比赛的输球方（库外球员），并标注原因
    retired2 = make_match(
        tournament="Wimbledon",
        home_name="Player One",
        away_name="Stan Wawrinka",
        winner=0,
        status=MatchStatus.RETIRED,
        match_id="w1",
    )
    tournament_story.record_story_wishlist(
        Digest(today=date(2026, 7, 20), results=[retired2])
    )
    wishlist = json.loads((tmp_path / "story_wishlist.json").read_text("utf-8"))
    assert "stan wawrinka" in wishlist
    assert "伤退惜败" in wishlist["stan wawrinka"]["evidence"][0]["note"]








def test_historical_context_turns_profile_facts_into_human_background():
    from tennislive.render.context import historical_context

    match = make_match(
        home_name="Stefanos Tsitsipas",
        away_name="Alexander Shevchenko",
        home_country="GRE",
        away_country="KAZ",
        round_name="Final",
    )
    match.home[0].rank = 85

    context = historical_context(match, date(2026, 7, 20))

    assert context is not None
    assert "两进大满贯决赛" in context.summary
    assert "比分只是故事的新一页" in context.summary
    assert "世界第85" not in context.summary
    assert ("世界第3", "生涯最高") in context.facts
    assert context.source_url.startswith("https://www.atptour.com/")


def test_historical_context_uses_curated_player_origin_story():
    from tennislive.render.context import historical_context

    match = make_match(
        home_name="Qinwen Zheng",
        away_name="Player Two",
        home_country="CHN",
        status=MatchStatus.SCHEDULED,
        winner=None,
        sets=(),
        tiebreaks=(),
    )

    context = historical_context(match, date(2026, 7, 20))

    assert context is not None
    assert "李娜" in context.summary and "奥运金牌" in context.summary
    assert context.source_url


def test_editorial_memory_connects_a_players_next_appearance(tmp_path, monkeypatch):
    from tennislive.render import editorial_memory
    from tennislive.render.context import historical_context

    monkeypatch.setattr(
        editorial_memory, "STATE_PATH", tmp_path / "editorial_memory.json"
    )
    past = make_match(
        home_name="Alex Example",
        away_name="Player Two",
        match_id="past-match",
    )
    editorial_memory.record_daily_lead(
        Digest(today=date(2026, 7, 19), results=[past])
    )
    upcoming = make_match(
        home_name="Alex Example",
        away_name="Player Three",
        match_id="next-match",
        status=MatchStatus.SCHEDULED,
        winner=None,
        sets=(),
        tiebreaks=(),
    )

    context = historical_context(upcoming, date(2026, 7, 20))

    assert context is not None
    assert "7月19日" in context.summary
    assert "下一章" in context.summary
    assert context.source_label == "网球时差历史内容记录"


def test_meaning_whitelist_downgrades_without_evidence():
    """意义句白名单：证据不足降级为结果句；退赛/爆冷/逆转可机械验证."""
    from tennislive.models import MatchStatus
    from tennislive.render.titles import _whitelist_meaning, cover_result_hook

    plain = make_match(
        home_name="Player One", away_name="Player Two",
        sets=((6, 4), (6, 3)), tiebreaks=(),
    )
    assert _whitelist_meaning(plain) is None  # 干净直落两盘：无意义句可证
    main, _ = cover_result_hook(plain)
    assert "晋级" in main  # 降级为准确结果句

    retired = make_match(
        home_name="Player One", away_name="Player Two",
        status=MatchStatus.RETIRED,
    )
    line = _whitelist_meaning(retired)
    assert line is not None and "退赛" in line
    assert "伤" not in line  # 不得推断退赛原因

    comeback = make_match(
        home_name="Player One", away_name="Player Two",
        sets=((4, 6), (6, 3), (6, 4)), tiebreaks=(),
    )
    assert "逆转" in (_whitelist_meaning(comeback) or "")


def test_deciding_set_requires_level_score_before_last_set():
    from tennislive.render.rating import deciding_set_tiebreak, went_to_deciding_set
    from tennislive.render.titles import _whitelist_meaning

    straight_sets = make_match(
        sets=((6, 4), (6, 4), (7, 6)),
        tiebreaks=(None, None, (7, 5)),
    )
    assert not went_to_deciding_set(straight_sets)
    assert deciding_set_tiebreak(straight_sets) is None
    assert "决胜盘" not in (_whitelist_meaning(straight_sets) or "")

    three_setter = make_match(
        sets=((6, 4), (4, 6), (7, 6)),
        tiebreaks=(None, None, (10, 8)),
    )
    assert went_to_deciding_set(three_setter)
    assert deciding_set_tiebreak(three_setter) == "抢七"
    assert "决胜盘抢七" in (_whitelist_meaning(three_setter) or "")

    five_setter = make_match(
        sets=((6, 4), (4, 6), (6, 3), (3, 6), (1, 0)),
        tiebreaks=(None, None, None, None, None),
    )
    assert went_to_deciding_set(five_setter)
    assert deciding_set_tiebreak(five_setter) == "抢十"


def test_meaning_whitelist_bo5_straight_sets_is_not_deciding_set():
    """五盘制 3-0（末盘抢七）没有决胜盘，不得声称"决胜盘抢七"."""
    from tennislive.render.titles import _whitelist_meaning

    sweep = make_match(
        home_name="Player One", away_name="Player Two",
        sets=((7, 6), (6, 4), (7, 6)), tiebreaks=((7, 3), None, (7, 5)),
    )
    assert _whitelist_meaning(sweep) is None

    # 真正打满决胜盘（3-2）且末盘抢七时仍然生效
    distance = make_match(
        home_name="Player One", away_name="Player Two",
        sets=((6, 4), (4, 6), (6, 4), (4, 6), (7, 6)),
        tiebreaks=(None, None, None, None, (7, 5)),
    )
    line = _whitelist_meaning(distance)
    assert line is not None and "决胜盘抢七" in line


def test_meaning_whitelist_final_says_champion_not_advance():
    """决赛场景措辞：冠军是"夺冠"，不是"晋级"."""
    from tennislive.models import MatchStatus
    from tennislive.render.titles import _whitelist_meaning

    retired_final = make_match(
        home_name="Player One", away_name="Player Two",
        round_name="Final", status=MatchStatus.RETIRED,
    )
    line = _whitelist_meaning(retired_final)
    assert line is not None and "夺冠" in line and "晋级" not in line

    comeback_final = make_match(
        home_name="Player One", away_name="Player Two",
        round_name="Final", sets=((4, 6), (6, 3), (6, 4)), tiebreaks=(),
    )
    assert "逆转夺冠" in (_whitelist_meaning(comeback_final) or "")


def test_title_layer_has_no_cn_bypass():
    """V1 §2.2 也约束标题候选层：常规中国胜场不压过大满贯决赛头条."""
    from tennislive.render.titles import title_candidates

    routine_cn = make_match(
        tournament="Prague Open", round_name="Round of 32",
        home_name="Qinwen Zheng", home_country="CHN",
        away_name="Player Two", away_country="USA", match_id="cn-r32",
    )
    routine_cn.tournament.level = "WTA250"
    routine_cn.home[0].seed = routine_cn.away[0].seed = None
    slam_final = make_match(
        tournament="Wimbledon", round_name="Final", match_id="gs-final",
    )
    slam_final.tournament.level = "GS"
    digest = Digest(
        today=date(2026, 7, 17), results=[routine_cn, slam_final], schedule=[]
    )
    cands = title_candidates(digest)
    assert "郑钦文" not in cands[0]  # 头条是大满贯决赛，不是常规中国胜场
    assert any("郑钦文" in c for c in cands)  # 中国角度仍在三候选之内


def test_china_weight_is_fixed_35_no_bypass():
    """中国相关性固定 +35（与爆冷同级），无"永远第一"旁路."""
    from tennislive.render.rating import match_score

    cn = make_match(home_name="Qinwen Zheng", home_country="CHN",
                    away_name="Player Two", away_country="USA")
    non = make_match(home_name="Player One", home_country="ITA",
                     away_name="Player Two", away_country="USA")
    assert match_score(cn) - match_score(non) == 35

    # 常规轮次的中国比赛不应压过大满贯决赛（旁路已删）
    slam_final = make_match(
        tournament="Wimbledon", round_name="Final",
        home_name="Player One", away_name="Player Two", match_id="f",
    )
    slam_final.tournament.level = "GS"
    routine_cn = make_match(
        tournament="Swiss Open", round_name="Round of 32",
        home_name="Qinwen Zheng", home_country="CHN",
        away_name="Player Two", match_id="r32",
    )
    routine_cn.tournament.level = "ATP250"
    assert match_score(slam_final) > match_score(routine_cn)













def test_player_story_newsworthiness_ranking(tmp_path, monkeypatch):
    from dataclasses import replace

    from tennislive.models import MatchStatus
    from tennislive.render import tournament_story

    monkeypatch.setattr(tournament_story, "STATE_PATH", tmp_path / "story_state.json")
    # 用同一张假图激活全部故事（本地没有 assets/players 时球员特写会被跳过）
    fake_img = tmp_path / "img.jpg"
    fake_img.write_bytes(b"\xff\xd8fake")
    monkeypatch.setattr(
        tournament_story,
        "STORIES",
        tuple(replace(s, image=fake_img) for s in tournament_story.STORIES),
    )

    # 昨日赢球的球员特写（3 分）压过进行中的赛事档案（2 分）
    won = make_match(
        tournament="Plava Laguna Croatia Open Umag",
        home_name="Qinwen Zheng",
        away_name="Player Two",
        winner=0,
    )
    story = tournament_story.pick_tournament_story(
        Digest(today=date(2026, 7, 18), results=[won])
    )
    assert story is not None and story.slug == "zheng-qinwen"
    assert story.kind == "player"

    # 球员仅出场（赛程 1 分）时，赛事档案（2 分）优先
    scheduled = make_match(
        tournament="Plava Laguna Croatia Open Umag",
        home_name="Iga Swiatek",
        away_name="Player Two",
        status=MatchStatus.SCHEDULED,
        winner=None,
    )
    story = tournament_story.pick_tournament_story(
        Digest(today=date(2026, 7, 18), schedule=[scheduled])
    )
    assert story is not None and story.slug == "umag"


def test_decorated_title_date_emoji_and_budget():
    """发布标题只保留钩子，每个数字标点按一个字符计数。"""
    from tennislive.render.xiaohongshu import decorate_title, xhs_title_len

    digest = Digest(today=date(2026, 7, 20))
    champion = decorate_title(digest, "时隔16个月，西西帕斯再夺冠")
    assert champion == "7.20今日球局|西西帕斯再夺冠"
    assert xhs_title_len(champion) <= 20

    assert decorate_title(digest, "爆冷：黑马掀翻头号种子").startswith("7.20今日球局|")
    assert decorate_title(digest, "袁悦今日出战") == "7.20今日球局|袁悦今日出战"
    assert decorate_title(digest, "每日赛程赛果速览") == "7.20今日球局|每日赛程赛果速览"

    # 超预算的钩子改写成完整短句，不发布半句话或省略号。
    long_hook = "这是一个非常非常长的钩子标题肯定放不下二十个字"
    trimmed = decorate_title(digest, long_hook)
    assert "…" not in trimmed and "..." not in trimmed
    assert xhs_title_len(trimmed) <= 20


def test_over_budget_lead_stays_content_specific_not_generic():
    """A normal '球员 晋级 赛事 轮次' lead must compress to its own story,
    never fall back to a generic hook that repeats verbatim every day."""
    from tennislive.render.xiaohongshu import decorate_title, xhs_title_len

    digest = Digest(today=date(2026, 7, 24))
    generic = ("今日焦点已锁定", "焦点", "昨夜最值回看", "今晚值得一看")

    a = decorate_title(digest, "斯尼古尔晋级布拉格公开赛女单半决赛", category="今日球局")
    b = decorate_title(digest, "罗曼·安德烈斯·布鲁查加掀翻博尔热斯", category="今日球局")

    assert "斯尼古尔" in a and "半决赛" in a  # semifinal round preserved…
    assert "晋级决赛" not in a  # …and not mislabeled as reaching the final
    assert "布鲁查加" in b
    for title in (a, b):
        assert xhs_title_len(title) <= 20
        assert not any(g in title for g in generic)
    # Two different leads must yield two different titles (day-over-day variety).
    assert a != b


def test_story_pick_is_idempotent_within_same_day(tmp_path, monkeypatch):
    """同日重跑不换卡：当天已定的故事在重新生成时被直接复用."""
    from dataclasses import replace

    from tennislive.render import tournament_story

    monkeypatch.setattr(tournament_story, "STATE_PATH", tmp_path / "story_state.json")
    fake_img = tmp_path / "img.jpg"
    fake_img.write_bytes(b"\xff\xd8fake")
    monkeypatch.setattr(
        tournament_story,
        "STORIES",
        tuple(replace(s, image=fake_img) for s in tournament_story.STORIES),
    )

    won = make_match(
        tournament="Plava Laguna Croatia Open Umag",
        home_name="Qinwen Zheng",
        away_name="Player Two",
        winner=0,
    )
    digest = Digest(today=date(2026, 7, 18), results=[won])
    first = tournament_story.pick_tournament_story(digest)
    assert first is not None
    tournament_story.mark_story_used(first.slug, digest.today)
    again = tournament_story.pick_tournament_story(digest)
    assert again is not None and again.slug == first.slug
























def test_longest_match_story_uses_official_cross_checked_facts():
    from urllib.parse import urlparse

    from tennislive.render.tournament_story import STORIES

    story = next(s for s in STORIES if s.slug == "longest-match")
    evidence_domains = {urlparse(url).netloc for url in story.evidence_urls}
    all_sources = (
        story.source_url,
        *story.evidence_urls,
        *(moment.source_url for moment in story.moments),
    )
    facts = "\n".join(story.facts)

    assert story.diagram_type == "marathon"
    assert story.hero_marker == "2010"
    assert evidence_domains == {
        "www.wimbledon.com",
        "www.itftennis.com",
        "www.usopen.org",
    }
    assert all("wikipedia.org" not in url for url in all_sources)
    assert "50-50" in facts and "47-47" not in facts
    assert "183 局" in facts and "8 小时 11 分钟" in facts
    assert "113 记 ACE" in facts
    assert "直接催生" not in facts
    assert "领先两分" in facts


def test_story_selection_evidence_records_viral_and_live_signals(sample_digest):
    from tennislive.render.tournament_story import STORIES, story_selection_evidence

    story = next(s for s in STORIES if s.slug == "longest-match")
    evidence = story_selection_evidence(story, sample_digest)

    assert evidence["viral_prior"] == 10.0
    assert evidence["topic_score"] >= evidence["viral_prior"]
    assert evidence["live_relevance_score"] >= 0
    assert "selection_basis" in evidence


def test_没有媒体搜索信号时台账要说自己走的是兜底那一支(sample_digest):
    """「今天没有信号」和「这条路从不看信号」不许在台账上长成一个样子。

    `media_heat` / `search_heat` / `trend_signals` 只有 `apply_trend_signals()`
    会写，而它只挂在 `tennislive content` 上。知识帖走的是 `knowledge-adhoc`，
    从不调它——于是**兜底那一支 100% 命中**，而 basis 一直印着「信号优先」。

    2026-08-02 金满贯那次推送的 story.json 里，`trend_signal_count: 0` 和
    「live media/search signals first」并排躺着，没人能从台账上看出哪一支在
    排序。又一次「兜底出事的时候不吭声」。
    """
    from tennislive.render.tournament_story import STORIES, story_selection_evidence

    story = next(s for s in STORIES if s.slug == "longest-match")
    matches = sample_digest.results + sample_digest.live + sample_digest.schedule
    for match in matches:
        match.trend_signals = []
        match.media_heat = 0
        match.search_heat = 0

    quiet = story_selection_evidence(story, sample_digest)
    assert quiet["trend_signal_count"] == 0
    assert quiet["media_search_heat"] == 0
    assert "signals first" not in quiet["selection_basis"]
    assert "no media/search signals" in quiet["selection_basis"]

    # 判据自己的判据：证明那句话在有信号时**真的会出现**，否则上面那两条
    # 断言恒真——开关拧回去也一样绿，和没写一个样。
    assert matches, "sample_digest 里一场比赛都没有，这条测试的主语没了"
    matches[0].media_heat = 12
    loud = story_selection_evidence(story, sample_digest)
    assert loud["media_search_heat"] == 12
    assert "signals first" in loud["selection_basis"]

    # 另一半也要单独验：热度为 0 但挂着 trend_signals 时同样算「有信号」。
    matches[0].media_heat = 0
    matches[0].trend_signals = [{"source": "x", "title": "y"}]
    signalled = story_selection_evidence(story, sample_digest)
    assert signalled["media_search_heat"] == 0
    assert signalled["trend_signal_count"] == 1
    assert "signals first" in signalled["selection_basis"]


def test_knowledge_titles_are_specific_and_fit_xiaohongshu(sample_digest):
    """每条「网球有故事」的标题都要具体、且塞得进小红书那 20 个字位。

    ⚠️ 这是**名单型**判据：主语是 `STORIES` 这张表加上 `knowledge_title`，
    两者都还活着（`tournament_story.py` 写 fixture 时的注释就指着这条测试）。
    2026-09-15 图文知识帖停产删掉的是 `knowledge_copy`，所以原来跟在后面、
    逐字核鹰眼那篇正文的半截一并去掉了——那半截的主语没了。
    """
    from tennislive.render.knowledge import knowledge_title
    from tennislive.render.tournament_story import STORIES
    from tennislive.render.xiaohongshu import xhs_title_len

    titles = {story.slug: knowledge_title(story, sample_digest) for story in STORIES}

    assert all(xhs_title_len(title) <= 20 for title in titles.values())
    assert "很多人会答错" not in "\n".join(titles.values())
    assert titles["hawkeye"].endswith("网球有故事|误判催生网球鹰眼")
    assert "阿尔卡拉斯" in titles["alcaraz"]
    assert all(len(t) <= 20 and not any(c.isspace() for c in t) for t in titles.values())








def test_golden_slam_weak_scoreboard_cover_is_rejected_in_strict_mode(monkeypatch, tmp_path):
    from tennislive.render.tournament_story import STORIES
    from tennislive.research.visual_sources import resolve_story_visuals

    monkeypatch.setenv("TENNISLIVE_VISUAL_STRICT", "on")
    story = next(story for story in STORIES if story.slug == "golden-slam")

    visuals, report = resolve_story_visuals(story, tmp_path / "visuals")

    assert not visuals
    assert report["status"] == "fail"
    assert report["providers_queried"] == []  # cover-first rejection avoids wasted requests
    assert any("封面" in error for error in report["errors"])












def test_daily_cover_visual_requires_exact_player_match(monkeypatch, tmp_path):
    from PIL import Image

    from tennislive.research import visual_sources

    match = make_match(home_name="Jannik Sinner", away_name="Novak Djokovic")
    cached = tmp_path / "resolved.jpg"
    Image.new("RGB", (1400, 1000), "white").save(cached)

    monkeypatch.setenv("TENNISLIVE_COVER_VISUAL_FETCH", "on")
    monkeypatch.setattr(
        visual_sources,
        "_commons_candidates",
        lambda _query, _session: [
            {
                "provider": "wikimedia-commons",
                "source_url": "https://example.com/sinner",
                "image_url": "https://example.com/sinner.jpg",
                "credit": "Photographer",
                "license": "cc-by",
                "width": 1400,
                "height": 1000,
                "relevance": 12,
                "search_text": (
                    "jannik sinner serves during the wimbledon 2026 match "
                    "against novak djokovic"
                ),
                "image_text": "jannik sinner serves during the match",
            }
        ],
    )
    monkeypatch.setattr(visual_sources, "_openverse_candidates", lambda *_args: [])
    monkeypatch.setattr(visual_sources, "_bing_candidates", lambda *_args: [])
    monkeypatch.setattr(
        visual_sources,
        "assess_cover_image",
        lambda _path: {
            "status": "pass",
            "score": 35,
            "quality_score": 15,
            "crop_score": 20,
            "hard_failures": [],
            "focus": "62% 24%",
            "prominent_faces": 1,
        },
    )
    monkeypatch.setattr(
        visual_sources,
        "_download",
        lambda candidate, page, query, folder, session: visual_sources.ResolvedVisual(
            page=page,
            path=cached,
            provider=candidate["provider"],
            source_url=candidate["source_url"],
            image_url=candidate["image_url"],
            credit=candidate["credit"],
            license=candidate["license"],
            query=query,
            relevance=candidate["relevance"],
            sha256="abc",
        ),
    )

    visual, report = visual_sources.resolve_match_cover_visual(match, tmp_path)

    assert visual is not None and visual.subject_match
    assert report["status"] == "selected"
    assert report["selected_player"] == "Jannik Sinner"
    assert report["scene"] == "match_action"
    assert report["quality_score"] >= 72


















def test_cover_uses_sourced_wait_for_historical_comeback():
    from tennislive.render.titles import cover_result_hook

    match = make_match(
        home_name="Stefanos Tsitsipas",
        away_name="Alexander Shevchenko",
        home_country="GRE",
        away_country="KAZ",
        round_name="Final",
        tournament="Swiss Open Gstaad",
    )
    match.home[0].rank = 85
    match.editorial_note = "时隔16个月，西西帕斯再次赢得巡回赛冠军。"
    match.editorial_url = "https://example.test/sourced-recap"

    headline, secondary = cover_result_hook(match)

    assert headline == "时隔16个月，西西帕斯再夺冠"
    assert "两进大满贯决赛" in secondary
    assert "新的起点" in secondary
    assert "世界第85" not in headline + secondary




def test_coverage_report_lists_tour_level(sample_digest):
    from tennislive.render.coverage import coverage_report

    sample_digest.results[0].tournament.level = "GS"
    report = coverage_report(sample_digest)
    assert "ATP GS" in report
    assert "总场次" in report


def test_focus_comparison_prefers_detailed_official_stats():
    match = make_match()
    match.stats = MatchStats(
        source="Sportradar 授权网球数据",
        source_url="https://api.sportradar.com/tennis/trial/v3/en/sport_events/example/summary.json",
        total_points_won=StatPair(130, 129),
        first_serve_in_pct=StatPair(68, 54),
        first_serve_won_pct=StatPair(73, 73),
        second_serve_won_pct=StatPair(49, 52),
        aces=StatPair(2, 6),
        double_faults=StatPair(3, 3),
        break_points_won=StatPair(9, 7),
        break_points_chances=StatPair(10, 11),
        winners=StatPair(29, 62),
        unforced_errors=StatPair(25, 67),
        duration_minutes=222,
    )

    comparison = focus_comparison(match)

    assert comparison.rows[0] == ("总得分", "130", "129")
    assert ("一发成功率", "68%", "54%") in comparison.rows
    assert ("破发兑现", "9/10", "7/11") in comparison.rows
    assert ("制胜分 / 非受迫", "29 / 25", "62 / 67") in comparison.rows
    assert comparison.duration_label == "3小时42分"
    assert "总得分只差1分" in comparison.verdict
    assert "少犯42次" in comparison.verdict


def test_focus_comparison_keeps_score_fallback_without_stats():
    comparison = focus_comparison(make_match())
    assert comparison.rows[0][0] == "盘数"
    assert comparison.rows[1][0] == "总局数"
    assert any(row[0] == "首盘" for row in comparison.rows)
    assert comparison.source_label is None


def test_focus_comparison_omits_incomplete_winners_error_pair():
    match = make_match()
    match.stats = MatchStats(
        source="partial-test",
        total_points_won=StatPair(80, 74),
        winners=StatPair(31, 27),
        unforced_errors=None,
    )

    comparison = focus_comparison(match)

    assert ("总得分", "80", "74") in comparison.rows
    assert not any(label == "制胜分 / 非受迫" for label, _left, _right in comparison.rows)


def test_focus_comparison_supports_five_set_grand_slam_match():
    match = make_match(
        sets=((6, 4), (3, 6), (7, 6), (4, 6), (6, 3)),
        tiebreaks=(None, None, (7, 5), None, None),
    )

    comparison = focus_comparison(match)

    assert len(comparison.rows) == 8
    assert comparison.rows[-2][0] == "第四盘"
    assert comparison.rows[-1] == ("第五盘", "6", "3")


def test_title_candidates_always_exactly_three(sample_digest):
    """V1 §3.1：任何场景稳定输出 3 个候选，每个 ≤20 字."""
    from tennislive.render.titles import title_candidates

    rich = title_candidates(sample_digest)
    assert len(rich) == 3 and len(set(rich)) == 3
    assert all(len(t) <= 20 for t in rich)

    empty = title_candidates(Digest(today=date(2026, 7, 21)))
    assert len(empty) == 3 and len(set(empty)) == 3
    assert all(len(t) <= 20 for t in empty)


def test_fatal_qa_blocks_publish(sample_digest):
    """V1 §0/§4：FATAL 质检必须能触发停发（cli 依 fatal 非空返回 2 阻断发布）."""
    from tennislive.qa import run_checks

    fatal, _ = run_checks(sample_digest, "", "标题\n\n正文")
    assert any("标题为空" in f for f in fatal)  # 空标题 = FATAL

    sample_digest.results[0].home[0].name = "?"
    fatal2, _ = run_checks(sample_digest, "正常标题", "标题\n\n正文")
    assert any("空球员名" in f for f in fatal2)


def test_cover_facts_trace_back_to_match_evidence():
    """V1 §5.1：主副标题的完整数字声明必须出现在结构化证据包。"""
    from tennislive.render.titles import (
        cover_fact_bundle,
        cover_fact_errors,
        cover_result_hook,
    )

    m = make_match(
        home_name="Qinwen Zheng", home_country="CHN",
        away_name="Aryna Sabalenka", away_country="BLR",
        sets=((4, 6), (6, 3), (7, 6)), tiebreaks=(None, None, (10, 8)),
    )
    main, secondary = cover_result_hook(m)
    bundle = cover_fact_bundle(m, source="espn")
    assert bundle["source"] == "espn"
    assert not cover_fact_errors(m, main, secondary)
    assert "83" not in bundle["allowed_numbers"]
    assert "封面数字无证据: 83" in cover_fact_errors(
        m, f"{main}，世界第83", secondary
    )

    historical = make_match(
        home_name="Stefanos Tsitsipas",
        away_name="Alexander Shevchenko",
        home_country="GRE",
        away_country="KAZ",
        round_name="Final",
        tournament="Swiss Open Gstaad",
    )
    historical.home[0].rank = 85
    historical_main, historical_secondary = cover_result_hook(historical)
    historical_bundle = cover_fact_bundle(historical)
    assert not cover_fact_errors(
        historical, historical_main, historical_secondary
    )
    assert historical_bundle["historical_profile"] == {
        "peak_rank": 3,
        "legacy": "两进大满贯决赛",
        "source_url": "https://www.atptour.com/en/players/tsitsipas-stefanos/te51/bio",
    }


def test_trajectory_arc_differentiates_cruise_comeback_and_seesaw():
    """'比赛走势'必须按盘与盘之间谁赢谁输区分，而不是同一句话覆盖所有比赛."""
    from tennislive.render.story import trajectory_arc

    cruise = make_match(match_id="cruise", sets=((6, 4), (6, 3)), tiebreaks=())
    assert trajectory_arc(cruise) == "直落2盘，全程没有让对手看到机会"

    comeback = make_match(
        match_id="comeback", sets=((4, 6), (6, 3), (6, 4)), tiebreaks=()
    )
    assert trajectory_arc(comeback) == "先丢一盘，随后连扳2盘完成逆转"

    seesaw = make_match(
        match_id="seesaw", sets=((6, 4), (4, 6), (6, 4)), tiebreaks=()
    )
    assert trajectory_arc(seesaw) == "比赛几度易手，胜负直到最后关键分才见分晓"








def test_editor_takeaway_fallback_names_the_actual_players_not_boilerplate():
    """没有权威媒体锐评、也没有追踪中的球员故事时，兜底的"编辑锐评"必须是
    针对这场比赛的具体判断（点名真实球员/轮次），不能是套在哪场比赛都
    通用的空话——那本质上和凑数的技术统计表是同一种问题。"""
    from tennislive.render.narrative import editor_takeaway

    match = make_match(sets=((6, 4), (4, 6), (7, 6)), tiebreaks=(None, None, (10, 8)))
    takeaway = editor_takeaway(match, date(2026, 7, 23))

    assert "我更在意比赛留下的变化" not in takeaway
    assert "辛纳" in takeaway or "德约科维奇" in takeaway  # 点名真实球员之一
    assert takeaway.strip()






def test_final_preview_keeps_its_numbers_instead_of_falling_back_to_boilerplate():
    """决赛看点必须带本场信息，不能跌回"任何一场决赛都能印"的赛段套话。

    旧链路：preview_angle 给回 59 字的账号连载回忆、schedule_insight 给回
    44 字的决赛导语，两条都截不出完整句子（导语写的是"{赛事}只剩最后一问：…"，
    冒号前读不完整），于是 `_stage_angle` 兜底印出"最后一场定归属，谁先扛住
    谁捧杯"——一个人名、一个数字都不剩，连着几天的决赛长得一模一样。
    """
    from datetime import date

    from tennislive.render.story import schedule_insight
    from tennislive.render.xiaohongshu import (
        _STAGE_ANGLES,
        _data_angle,
        _short_complete,
    )

    final = make_match(
        status=MatchStatus.SCHEDULED, winner=None, sets=(), tiebreaks=(),
        round_name="Final", discipline="Women's Singles",
        home_name="Tamara Korpatsch", away_name="Mayar Sherif",
        home_country="GER", away_country="EGY",
    )
    today = date(2026, 7, 26)

    for limit in (28, 34):  # 34 = 正文非压缩上限；28 = 压缩模式上限
        chosen = (
            _short_complete(schedule_insight(final, today), limit)
            or _data_angle(final, limit)
        )
        assert chosen, f"limit={limit} 时连数据看点都没取到"
        assert len(chosen) <= limit
        assert chosen not in _STAGE_ANGLES["决赛"], "又跌回赛段套话了"
        # 必须挂得住本场的具体信息：人名或排名数字
        assert "科尔帕奇" in chosen or "谢里夫" in chosen or "汉堡" in chosen


def test_data_angle_always_carries_a_fact_and_fits_the_budget():
    """按预算现写的数据看点：装得下、且一定带人名或数字。"""
    from tennislive.render.xiaohongshu import _data_angle

    ranked = make_match(
        status=MatchStatus.SCHEDULED, winner=None, sets=(), tiebreaks=(),
        round_name="Semifinals", home_name="Marie Bouzkova",
        away_name="Ekaterina Alexandrova", home_country="CZE", away_country="RUS",
    )
    ranked.home[0].rank, ranked.away[0].rank = 44, 20
    ranked.home[0].seed = ranked.away[0].seed = None

    for limit in (28, 34):
        line = _data_angle(ranked, limit)
        assert line and len(line) <= limit
        assert "布兹科娃" in line or "亚历山德罗娃" in line

    # 预算给到装不下任何一句时返回空串，交给上层兜底而不是印半句
    assert _data_angle(ranked, 6) == ""


def test_pinned_comment_hook_is_built_from_the_match_not_a_constant():
    """置顶评论的"我先写"必须按当日焦点比赛生成。

    旧实现是一句写死的常量（"别急着追比分，先把自己的发球局守住。"），
    连着五天一字不变。
    """
    from tennislive.render.xiaohongshu import _pinned_comment, _pinned_followup

    final = make_match(
        status=MatchStatus.SCHEDULED, winner=None, sets=(), tiebreaks=(),
        round_name="Final", home_name="Tamara Korpatsch",
        away_name="Mayar Sherif", home_country="GER", away_country="EGY",
    )
    quarter = make_match(
        status=MatchStatus.SCHEDULED, winner=None, sets=(), tiebreaks=(),
        round_name="Quarterfinals", home_name="Qinwen Zheng",
        away_name="Iga Swiatek", home_country="CHN", away_country="POL",
    )

    assert "别急着追比分" not in _pinned_followup(final)
    assert "捧杯" in _pinned_followup(final) and "科尔帕奇" in _pinned_followup(final)
    assert "郑钦文" in _pinned_followup(quarter)
    # 不同的焦点比赛必须给出不同的钩子
    assert _pinned_followup(final) != _pinned_followup(quarter)

    pinned = _pinned_comment("你站谁？", has_upcoming=True, focus=quarter)
    assert "你站谁？" in pinned and "郑钦文" in pinned


def test_focus_match_is_not_reused_on_consecutive_days(tmp_path, monkeypatch):
    """焦点复盘要跨期去重：2026-07-24 与 07-25 曾选出同一场，技术统计逐字相同。

    收尾晚的场次次日仍留在 digest.results 里，而 select_focus_match() 只取
    分数最大值——昨天最高分的今天照样最高分。editorial_memory 原来只记头条，
    焦点由 select_focus_match 自己挑、经常和头条不是同一场，没人拦得住它。
    """
    from tennislive.render import editorial_memory
    from tennislive.render.focus import select_focus_match

    monkeypatch.setattr(
        editorial_memory, "STATE_PATH", tmp_path / "editorial_memory.json"
    )

    top = make_match(
        match_id="focus-top", home_name="Tamara Korpatsch",
        away_name="Mayar Sherif", home_country="GER", away_country="EGY",
        tour=Tour.WTA, discipline="Women's Singles",
        sets=((6, 1), (6, 2)), tiebreaks=(None, None),
    )
    runner_up = make_match(
        match_id="focus-second", home_name="Elena Rybakina",
        away_name="Jessica Pegula", home_country="KAZ", away_country="USA",
        tour=Tour.WTA, discipline="Women's Singles",
        sets=((6, 4), (6, 4)), tiebreaks=(None, None),
    )
    results = [top, runner_up]

    day_one = select_focus_match(Digest(today=date(2026, 7, 24), results=results))
    editorial_memory.record_daily_focus(day_one, date(2026, 7, 24))

    day_two = select_focus_match(Digest(today=date(2026, 7, 25), results=results))
    assert day_two is not None
    assert day_two.match_id != day_one.match_id, "连着两期选到了同一场"

    # 同一天重跑生成不能换人：当天自己刚记下的那条不算"最近用过"
    editorial_memory.record_daily_focus(day_two, date(2026, 7, 25))
    again = select_focus_match(Digest(today=date(2026, 7, 25), results=results))
    assert again.match_id == day_two.match_id


def test_focus_falls_back_rather_than_leaving_the_page_empty(tmp_path, monkeypatch):
    """候选全被上一期用光时宁可重复，也不能返回 None 让焦点页整页消失。"""
    from tennislive.render import editorial_memory
    from tennislive.render.focus import select_focus_match

    monkeypatch.setattr(
        editorial_memory, "STATE_PATH", tmp_path / "editorial_memory.json"
    )
    only = make_match(
        match_id="focus-only", tour=Tour.WTA,
        discipline="Women's Singles", sets=((6, 3), (6, 3)), tiebreaks=(None, None),
    )
    editorial_memory.record_daily_focus(only, date(2026, 7, 24))

    picked = select_focus_match(Digest(today=date(2026, 7, 25), results=[only]))
    assert picked is not None and picked.match_id == "focus-only"










def test_trajectory_arc_stays_silent_on_a_retirement():
    """退赛没有"走势"：6-1 2-0 退赛里那个 2-0 是被中断的一盘，不是拿下的一盘。

    照常统计会印成"直落2盘，全程没有让对手看到机会"——对一场只打了 45 分钟、
    对手伤退的比赛，这话完全不成立。
    """
    from tennislive.render.story import trajectory_arc

    retired = make_match(
        sets=((6, 1), (2, 0)), tiebreaks=(None, None),
        status=MatchStatus.RETIRED, winner=0,
    )
    assert trajectory_arc(retired) == ""

    walkover = make_match(
        sets=((6, 1), (6, 0)), tiebreaks=(None, None),
        status=MatchStatus.WALKOVER, winner=0,
    )
    assert trajectory_arc(walkover) == ""

    # 正常完赛仍然照旧
    normal = make_match(
        sets=((6, 1), (6, 2)), tiebreaks=(None, None),
        status=MatchStatus.FINISHED, winner=0,
    )
    assert "直落2盘" in trajectory_arc(normal)






def test_duration_is_not_written_as_zero_hours():
    """45 分钟的比赛不能印成"0小时45分"。"""
    from tennislive.render.focus import format_duration

    assert format_duration(45) == "45分"
    assert format_duration(59) == "59分"
    assert format_duration(95) == "1小时35分"
    assert format_duration(200) == "3小时20分"


def test_stats_verdict_does_not_call_a_blowout_a_close_match():
    """"全场总得分只差N分"原来无条件拼上去，不看差多少。

    2026-07-26 线上成品：37 比 17 印成"全场总得分只差20分"。20 分在一场
    比赛里是碾压，不是胶着。
    """
    from tennislive.models import MatchStats, StatPair
    from tennislive.render.focus import _stats_verdict

    def verdict(won, lost, **kw):
        match = make_match(sets=((6, 1), (6, 2)), tiebreaks=(None, None), winner=0)
        for key, value in kw.items():
            setattr(match, key, value)
        match.stats = MatchStats(source="WTA", total_points_won=StatPair(won, lost))
        return _stats_verdict(match)

    assert "只差" not in verdict(37, 17)          # 20 分差 = 碾压
    assert "多拿20分" in verdict(37, 17)
    assert "只差3分" in verdict(97, 94)           # 3 分差 = 真胶着
    assert "多拿" not in verdict(97, 94)


def test_stats_verdict_does_not_say_survived_a_grind_on_a_retirement():
    """退赛不能说"熬过"——那场根本没打完。"""
    from tennislive.models import MatchStats, StatPair
    from tennislive.render.focus import _stats_verdict

    def verdict(status, minutes):
        match = make_match(
            sets=((6, 1), (2, 0)), tiebreaks=(None, None), winner=0, status=status,
        )
        match.stats = MatchStats(
            source="WTA", total_points_won=StatPair(37, 17),
            duration_minutes=minutes,
        )
        return _stats_verdict(match)

    retired = verdict(MatchStatus.RETIRED, 45)
    assert "熬过" not in retired
    assert "0小时" not in retired
    assert "45分" in retired and "退出" in retired

    # 真打满的长盘才配叫"熬过"
    assert "最终熬过" in verdict(MatchStatus.FINISHED, 190)
    assert "全场耗时" in verdict(MatchStatus.FINISHED, 92)


def test_stats_verdict_does_not_repeat_the_winner_name():
    """一句话里同一个人名不要说两遍。"""
    from tennislive.models import MatchStats, StatPair
    from tennislive.render.focus import _stats_verdict

    match = make_match(sets=((6, 1), (6, 2)), tiebreaks=(None, None), winner=0)
    match.stats = MatchStats(
        source="WTA",
        total_points_won=StatPair(37, 17),
        unforced_errors=StatPair(9, 18),
    )
    from tennislive.zh import player_zh

    verdict = _stats_verdict(match)
    name = player_zh(match.home[0].name)
    assert verdict.count(name) == 1, verdict




def test_result_insight_does_not_call_a_retirement_a_straight_sets_win():
    """退赛不能读成"直落两盘拿下"。

    6-1 2-0 退赛里那个 2-0 是被中断的一盘，不是拿下的一盘。result_insight
    只数"比分不相等的盘"，于是数出 2 盘、落进"直落两盘拿下，关键分处理更加
    稳定"——封面头条印着"谢里夫退赛"，下面一行却夸对手直落两盘（2026-07-26
    样张）。trajectory_arc 早就为同一个比分挡过一次，这条路径当时漏了。
    """
    from tennislive.render.story import result_insight

    retired = make_match(
        sets=((6, 1), (2, 0)), tiebreaks=(None, None),
        status=MatchStatus.RETIRED, winner=0,
    )
    line = result_insight(retired)
    assert "直落" not in line, line
    assert "退赛" in line

    walkover = make_match(
        sets=(), tiebreaks=(), status=MatchStatus.WALKOVER, winner=0,
    )
    assert "不战而胜" in result_insight(walkover)

    # 正常完赛不受影响
    normal = make_match(
        sets=((6, 1), (6, 4)), tiebreaks=(None, None),
        status=MatchStatus.FINISHED, winner=0,
    )
    assert result_insight(normal) == "直落两盘拿下，关键分处理更加稳定"






def test_short_complete_rejects_a_fragment_ending_in_a_closed_parenthetical():
    """以闭合括注收尾同样是半句话。

    原来只查括号配不配平。"……斯尼古尔（世界第54）和塔格尔（世界第74）"
    括号是配平的，却在括注上停住——括注是修饰语，被它修饰的成分正要拿去
    做主语，谓语被砍掉了。7.26 的布拉格站和汉堡站两张今晚焦点卡都这么印了
    （textfit 顶头的注释早把这一形状列为反例，只是当时只查了配平）。
    """
    from tennislive.render.textfit import _short_complete

    final = "布拉格公开赛今天决出冠军。斯尼古尔（世界第54）和塔格尔（世界第74），谁把这一周换成奖杯？"
    picked = _short_complete(final, 36)

    assert not picked.endswith("）"), picked
    # 退到删掉排名括注的版本，钩子还在
    assert picked == "布拉格公开赛今天决出冠军。斯尼古尔和塔格尔，谁把这一周换成奖杯"

    # 没被截断的整句以括注收尾则不受影响
    assert _short_complete("他今天赢了（首胜）", 40) == "他今天赢了（首胜）"


def test_short_complete_never_cuts_a_chinese_sentence_down_to_a_foreign_name():
    """中文原句裁出一段纯外文，那不是话，是名字。

    按空格拼前缀这一招是给以空格分词的文本准备的；中文句子里唯一带空格的
    通常是外文人名，于是它从人名中间停下来，还因为全是拉丁字母、末字不在
    悬空表里而被判成"完整"——"Magali Kempen / Alexandra"就这么当看点印在
    了 7.26 汉堡站的女双决赛卡上。
    """
    from tennislive.render.textfit import _short_complete

    doubles = ("冠军只差这一场双打决赛。Magali Kempen / Alexandra Panova"
               "与雅库波维奇 / Nina Radisic，看谁的默契先上线。")
    picked = _short_complete(doubles, 36)

    assert picked == "冠军只差这一场双打决赛"

    # 本来就是外文的句子仍然按空格裁，不受影响
    assert _short_complete("Alpha Beta Gamma Delta Epsilon Zeta", 20) == "Alpha Beta Gamma"


def test_doubles_schedule_insight_leads_with_a_clause_that_stands_alone():
    """双打那句不能把四个人名放句首。

    36 字的看点行连名字都装不下，裁下来就是半个人名。和决赛那句是同一个
    毛病：第一个分句必须能单独读完。
    """
    from tennislive.render.story import schedule_insight
    from tennislive.render.textfit import _short_complete

    doubles = make_match(
        home_name="Magali Kempen", away_name="Dalila Jakupovic",
        discipline="Women's Doubles", round_name="Final",
        status=MatchStatus.SCHEDULED, winner=None, sets=(), tiebreaks=(),
    )
    line = schedule_insight(doubles)
    head = line.split("。")[0]

    assert len(head) <= 20, f"第一个分句太长，裁不出来：{head}"
    assert "冠军" in head
    fitted = _short_complete(line, 36)
    assert fitted and not fitted.strip().endswith("/"), fitted


def test_grounded_takeaway_says_the_winner_took_the_stake_not_deferred_it():
    """赢下一场比赛是**兑现**了这一轮的赌注，不是把它推给下一场。

    原文是"{winner}把{stakes}的悬念留到了下一场"，方向整个反了；决赛尤其
    离谱——决赛本身就是最后一场，没有"下一场"。7.26 的头条卡上印着阿利斯
    夺冠（基茨比厄尔决赛 6-4 7-6），下面一行却说他"把冠军奖杯的悬念留到了
    下一场"。
    """
    from tennislive.render.narrative import _grounded_takeaway

    final = make_match(
        sets=((6, 4), (7, 6)), tiebreaks=(None, (8, 6)),
        round_name="Final", winner=0,
    )
    line = _grounded_takeaway(final)

    assert "留到了下一场" not in line, line
    assert "拿下冠军" in line

    semi = make_match(
        sets=((6, 4), (6, 3)), tiebreaks=(None, None),
        round_name="Semifinal", winner=0,
    )
    assert "拿下决赛门票" in _grounded_takeaway(semi)














# ---- R1/R2：知识帖选题的参选与诊断（见 docs/column-operations.md）----
# 「历史上的今天」2026-09-15 停产，选题、分档与配图判据一并拿掉；留在这儿的
# 是与栏目无关的那一半：排序台账必须给出每条候选的下场。

def _story_digest(today, **kw):
    """当天既有夺冠球员、又有在库赛事的 digest——两档候选都得摆出来。"""
    return Digest(
        today=today,
        results=[
            make_match(
                tournament="Plava Laguna Croatia Open Umag",
                home_name="Qinwen Zheng",
                away_name="Player Two",
                home_country="CHN",
                winner=0,
            )
        ],
        **kw,
    )


def test_知识帖要记下排序后的完整候选和得分(tmp_path, monkeypatch):
    """只记胜者的时候，"今天没有候选"和"有但没轮到它"分不出来。"""
    from tennislive.render import tournament_story

    monkeypatch.setattr(tournament_story, "STATE_PATH", tmp_path / "story_state.json")
    ranking = tournament_story.story_ranking(_story_digest(date(2026, 7, 25)))

    # 每条故事都要在台账里留一行，落选的也不例外
    assert len(ranking) == len(tournament_story.STORIES)
    assert {r["story_slug"] for r in ranking} == {
        s.slug for s in tournament_story.STORIES
    }

    # 当天夺冠的球员特写压过赛事档案和冷知识（3 > 2 > 0）
    winner = next(r for r in ranking if r["rank"] == 1)
    assert winner["story_slug"] == "zheng-qinwen"
    assert winner["bucket"] == "fresh"
    assert winner["score"] == 3

    # 落选的必须自己说明为什么，否则和"根本没这条"分不出来
    dropped = [r for r in ranking if r["bucket"] == "excluded"]
    assert dropped, "应当有落选候选"
    assert all(r.get("reason") for r in dropped)


def test_同日重跑不会冲掉上一班的候选诊断(tmp_path, monkeypatch):
    """daily.yml 同日重跑会 rm -rf knowledge/；台账写在当日目录并逐班追加。"""
    from tennislive.render import tournament_story

    monkeypatch.setattr(tournament_story, "STATE_PATH", tmp_path / "story_state.json")
    digest = _story_digest(date(2026, 7, 25))
    ranking = tournament_story.story_ranking(digest)
    day_dir = tmp_path / "2026-07-25"
    knowledge_dir = day_dir / "knowledge"
    knowledge_dir.mkdir(parents=True)

    # 第一班：排第一的候选没成稿，错误要留在台账上
    path = tournament_story.record_story_selection(
        day_dir, digest, ranking, selected_slug="golden-slam", error="素材预检失败"
    )
    assert path.parent == day_dir, "写进 knowledge/ 会被同日重跑删掉"

    # 第二班：knowledge/ 被整个删掉，台账仍在，并且是追加不是覆盖
    import shutil

    shutil.rmtree(knowledge_dir)
    tournament_story.record_story_selection(
        day_dir, digest, ranking, selected_slug="golden-slam"
    )

    payload = json.loads(path.read_text(encoding="utf-8"))
    assert len(payload["shifts"]) == 2
    first = payload["shifts"][0]
    assert first["error"] == "素材预检失败"
    assert first["ranking"][0]["story_slug"] == "zheng-qinwen"


def test_知识帖栏目只剩网球有故事():
    """2026-09-15 起只保留三个栏目，知识帖这条线上只剩「网球有故事」。

    「历史上的今天」的选题、标题前缀和 otd- 分支一起拿掉了——留一条死分支
    在这儿，下一个人会照着它再加一条 otd 选题。
    """
    from tennislive.render.knowledge import knowledge_column, knowledge_title
    from tennislive.render.tournament_story import STORIES

    assert not [s for s in STORIES if s.slug.startswith("otd-")]

    digest = Digest(today=date(2026, 7, 25))
    for story in STORIES:
        assert knowledge_column(story) == "网球有故事", story.slug
        assert "历史上的今天" not in knowledge_title(story, digest), story.slug
