"""敏感话题闸（render/sensitivity）的判据。

本文件原名 test_flashcard.py，快讯卡的卡面测试随 flashcard.py 删除
（2026-12-01，SUN-2026-117）；敏感闸本身活着（news_flash 在用），
它的三条判据留下并随文件改名 test_sensitivity.py。
"""

from tennislive.render.sensitivity import is_sensitive_topic, sensitive_category


def test_light_sporting_news_is_not_flagged_sensitive():
    # Upsets, records, milestones, comebacks, injury retirements — the bread
    # and butter of a tennis flash card — must stay auto-eligible.
    assert not is_sensitive_topic("18岁小将爆冷淘汰头号种子，全场沸腾")
    assert not is_sensitive_topic("Alcaraz saves 3 match points to reach the final")
    assert not is_sensitive_topic("郑钦文生涯首进大师赛决赛，创中国球员纪录")
    assert not is_sensitive_topic("赛会一号种子因伤退赛")


def test_sensitive_topics_are_flagged_with_category():
    assert sensitive_category("WTA gender testing rules spark debate") == "gender"
    assert sensitive_category("媒体误用诺斯科娃照片配跨性别检测新闻") == "gender"
    assert sensitive_category("球员药检呈阳性被临时禁赛") == "doping"
    assert sensitive_category("Star player arrested over assault allegation") == (
        "legal_scandal"
    )
    assert sensitive_category("传奇名宿去世，享年 80 岁") == "tragedy_health"


def test_sensitivity_gate_matches_across_combined_parts():
    # The classifier scans headline + snippet together.
    assert is_sensitive_topic("赛场乌龙", "背后是跨性别参赛资格争议")
