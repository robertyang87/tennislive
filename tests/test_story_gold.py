from xml.etree import ElementTree

import pytest

from tennislive.video import story_gold as gold


def test_backplate_stays_fixed():
    svg = gold.court_svg()
    assert svg == gold.court_svg()
    root = ElementTree.fromstring(svg)
    assert root.get("viewBox") == "0 0 1080 1440"
    assert not any(x.tag.endswith(("animate", "animateTransform", "text")) for x in root.iter())
    assert gold.PALETTE["court"] in svg and gold.PALETTE["net"] in svg
    assert gold.PALETTE["key"] != gold.PALETTE["label"]


def test_player_dictionary_and_vs():
    assert gold.versus("Daniil Medvedev", "Lorenzo Musetti") == "梅德韦德夫 VS 穆塞蒂"
    with pytest.raises(KeyError):
        gold.versus("No translation", "Casper Ruud")


def test_master_and_match_are_distinct():
    video = dict(codec_type="video", width=1080, height=1440, avg_frame_rate="25/1")
    audio = dict(codec_type="audio")
    assert not gold.media_issues({"streams": [video, audio]}, master=True)
    assert gold.media_issues({"streams": [video]}, master=True)
    assert gold.media_issues({"streams": [video]}, master=False)
    for rate in ("0/0", "30/1", "N/A"):
        assert gold.media_issues({"streams": [dict(video, avg_frame_rate=rate), audio]}, master=True)
    assert gold.media_issues({"streams": [dict(video, width=1280, height=720)]}, master=False)
    assert not gold.media_issues({"streams": [dict(video, width=1920, height=1080)]}, master=False)


@pytest.mark.parametrize("kind", ["portrait", "interview", "stroke", "celebration", "reaction"])
def test_reaction_returns_to_full_bleed(kind):
    assert gold.shot_layout("rally", needs_full_court=True) == "court_inset"
    assert gold.shot_layout(kind, needs_full_court=True) == "full_bleed"
    assert gold.shot_layout("rally") == "full_bleed"


def test_data_cards_and_fixed_portrait_crop():
    for kind in ("ranking", "stats", "event_info"):
        assert gold.shot_layout(kind) == "data_card"
    assert gold.portrait_crop(1920, 1080) == (555, 0, 810, 1080)
    assert gold.portrait_crop(1080, 1920) == (0, 240, 1080, 1440)
    assert gold.portrait_crop(1920, 1080, center_x=1) == (1110, 0, 810, 1080)
    with pytest.raises(ValueError):
        gold.portrait_crop(0, 1080)
