import json
from datetime import date, datetime, timedelta, timezone
from pathlib import Path
from types import SimpleNamespace

from PIL import Image, ImageDraw, ImageFont

from tennislive import cli, timeutil
from tennislive.models import DailyData, MatchStatus, Tour
from tennislive.render.web_assets import _find_font

from conftest import make_match






def test_flash_radar_queues_only_offcourt_nonsensitive_news(tmp_path, monkeypatch):
    """The radar keeps off-court, non-sensitive news; match/sensitive drop out."""
    import json as _json

    from tennislive.research.trends import TrendSignal

    # 时间戳跟着真实时钟走。原来写死在 2026-07-24，而 offcourt_flash_candidates
    # 的新鲜度闸门（48 小时）用的是 datetime.now()——测试只 monkeypatch 了
    # beijing_today，管不到它。所以现实时间一过 07-26 09:00Z，三条信号全部过期，
    # 候选恒为空，这条测试从此永远红。写成"相对现在"就跟日期无关了。
    fresh = datetime.now(timezone.utc) - timedelta(hours=2)

    def stamp(offset_minutes: int) -> str:
        return (fresh + timedelta(minutes=offset_minutes)).isoformat()

    signals = [
        TrendSignal(
            kind="official-news",
            source="ATP",
            title="Sinner beats Alcaraz 7-5 6-4 in Cincinnati final",
            url="u1",
            published_at=stamp(0),
        ),
        TrendSignal(
            kind="official-news",
            source="ATP",
            title="ATP announces electronic line calling across all events",
            url="u2",
            published_at=stamp(60),
        ),
        TrendSignal(
            kind="official-news",
            source="ITIA",
            title="Player suspended after positive doping test",
            url="u3",
            published_at=stamp(90),
        ),
    ]
    monkeypatch.setattr(
        "tennislive.research.trends.fetch_trend_signals",
        lambda *a, **k: (signals, {"radar": "ok"}),
    )
    monkeypatch.setattr(timeutil, "beijing_today", lambda: date(2026, 7, 24))

    result = cli.main(
        ["flash-radar", "--outdir", str(tmp_path)]  # --no-cards 已随快讯卡删除退场（2026-12-01，SUN-2026-117）：flash-radar 现在只出队列
    )
    assert result == 0

    radar_dir = tmp_path / "2026-07-24" / "flash_radar"
    queue = _json.loads((radar_dir / "flash_radar_queue.json").read_text("utf-8"))
    assert [c["url"] for c in queue["candidates"]] == ["u2"]
    push = (radar_dir / "flash_radar_push.html").read_text("utf-8")
    assert "electronic line calling" in push
    assert "Sinner beats" not in push  # match news never enters the flash queue






def test_default_fonts_render_cjk_without_env(monkeypatch):
    """无环境变量时默认字体必须能画中文（2026-07-25 实测 bug）。

    assets/fonts/ 里 Latin-only 的 BarlowCondensed 按字母序排在 Noto 之前，
    早前的 "*" 泛匹配会把它选成正文默认字体，"网球时差"全渲染成豆腐块。
    Latin-only 字体绝不能排在 CJK 字体前面。
    """
    monkeypatch.delenv("TENNISLIVE_FONT", raising=False)
    monkeypatch.delenv("TENNISLIVE_FONT_BOLD", raising=False)

    for bold in (False, True):
        path, idx = _find_font(bold=bold)
        name = Path(path).name
        assert "barlow" not in name.lower(), name
        # 这里原来还有一条 `any(tag in name for tag in ("Noto", "CJK", "SC"))`。
        # 它是拿**文件名**近似「这是不是中文字体」，而判据其实就在下面几行：
        # 画出来看笔画。沙箱里装的中文字体是文泉驿正黑（`wqy-zenhei.ttc`），
        # 中文渲染完全正常，却因为名字里没有那三个词被判红——一条**假阴性**，
        # 26 条失败里唯一不是缺依赖的那条。CI 上装的是 Noto，两边都该绿。
        # 排除 barlow 这条留着：它挡的是具体那个文件，不是在猜字体语言。

        font = ImageFont.truetype(path, size=48, index=idx)

        def render(text: str) -> bytes:
            img = Image.new("L", (240, 64), 0)
            ImageDraw.Draw(img).text((0, 0), text, font=font, fill=255)
            return img.tobytes()

        # 有笔画，且不同汉字形状不同——豆腐块会每个字都一模一样
        assert render("网球时差") != render("")
        assert render("网") != render("时")













def test_publish_pushplus_uses_xiaohongshu_title(tmp_path, monkeypatch, capsys):
    package = tmp_path / "2026-07-21"
    package.mkdir()
    (package / "wechat_title.txt").write_text("网球晨报｜旧标题", encoding="utf-8")
    (package / "xiaohongshu.txt").write_text(
        "🏆7.21｜谢里夫这冠有点意外\n\n正文", encoding="utf-8"
    )
    (package / "push.html").write_text("<div>待发稿</div>", encoding="utf-8")
    sent = []
    monkeypatch.setattr(
        "tennislive.publish.pushplus.push",
        lambda title, content, **kwargs: sent.append((title, content)),
    )

    assert cli.cmd_publish_pushplus(SimpleNamespace(dir=str(package))) == 0
    assert sent == [("🏆7.21｜谢里夫这冠有点意外", "<div>待发稿</div>")]
    output = capsys.readouterr().out
    assert "PushPlus 已接收微信通道请求" in output
    assert "不等于手机送达" in output




def test_跑测试不许改到仓库里那份选题账本():
    """`data/story_state.json` 是**跟踪进仓库的数据**，不是产物。

    ⚠️ 2026-08-29 量出来的：`pytest tests/test_cli.py -k knowledge` 跑完
    （5 passed），那个文件就少掉一条 `__visual_backoff__` 记录——`cmd_knowledge`
    走的是真的 `mark_story_used()`，而这个文件一处都没打过桩。

    **它不吭声**：测试全绿，只有 `git status` 才看得见；而这个仓库的提交习惯是
    `git add -A`，stop hook 还会催「有未提交的改动，请提交并推送」——一次全量的
    副作用就这么被当成一次改动推上去，把另一条线的账本悄悄改掉。那几条
    `__visual_backoff__` 是「这个选题的素材预检刚失败过，三天内别再排它」，
    抹掉等于让那条线明天再撞同一堵墙。

    判据不是「有没有打桩」（换个写法就绕过去了），是**真调一次写入，
    然后看仓库里那份文件动没动**——`conftest` 的 `_isolate_story_state`
    把它指到 tmp 去了，所以这里写进去的是副本。反向验证：把那条 autouse
    去掉，这一条当场红。
    """
    from tennislive.render import tournament_story

    repo_ledger = Path(__file__).resolve().parents[1] / "data" / "story_state.json"
    before = repo_ledger.read_bytes()

    # ⚠️ 用一个绝不会和真 slug 撞的名字：万一哪天这条隔离没生效，
    # 留下的也是一条一眼认得出是测试写的记录，而不是把某个真选题标成已发。
    tournament_story.mark_story_used("__pytest_should_never_land__", date(2026, 1, 1))

    assert repo_ledger.read_bytes() == before, (
        f"跑测试把仓库里的 {repo_ledger.relative_to(repo_ledger.parents[1])} 改了——"
        "它是跟踪进仓库的数据不是产物，写它要走 conftest 的 _isolate_story_state "
        "指到 tmp 的那份副本")

    # 判据自己的判据：隔离要真的**指到别处**，而不是让写入整个不发生
    # （那样这条断言会变成一盏恒真的绿灯）。
    assert tournament_story.STATE_PATH != repo_ledger
    written = json.loads(tournament_story.STATE_PATH.read_text(encoding="utf-8"))
    assert written.get("__pytest_should_never_land__") == "2026-01-01"
