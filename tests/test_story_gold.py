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
