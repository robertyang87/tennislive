"""Single-film registration for the owner-ordered 1:1 crop without a board inset.

Sibling of `stat_card_omission_gate` / `winners_ue_gate`: one exact film,
registered verbatim in the spec, identity-bound field for field. Every other
film keeps the ordinary scoreboard gate unchanged.

The facts for this film: v3 presented the complete 16:9 TC highlights frame
(`fit=full_source` + top-level `source_scorebox`), so the GMA broadcast
board at [104, 863, 570, 964] stayed fully visible and no inset was pasted.
On 2026-12-11 the owner ordered the presentation changed to a 1:1 crop
(「用 1:1 视频裁切」). The centred square window of a 1920x1080 source is
x=420..1500, so the board's name / total-games columns are cropped away and
only its right-hand set-score / point columns remain as a strip at the left
edge. Pasting the board back is not available for this broadcast: the
TC/GMA exhibition board is not in the calibrated broadcast list
(ATP / WTA / Billie Jean King Cup / Laver Cup), which is exactly why v3
retained the original board instead of insetting. The score is carried by
the topbar, the narration and the closing graphic.

This registration therefore records, for this one film only, that
`fit=square` segments with `score_inset: false` and a per-segment
`_score_inset_why` satisfy the scoreboard gate without a top-level
`scorebox` / `source_scorebox`. It does not claim the board is visible —
it is cropped, and the spec must say so segment by segment.
"""
from __future__ import annotations


# 2026-12-11 the owner ordered the 1:1 crop presentation for this film
# (「用 1:1 视频裁切」) after reviewing the v3 full_source cut. The board
# geometry below is the measured GMA board from the v3 registration
# (top-level `source_scorebox`, retained in full in v3); under the centred
# square window x=420..1500 its left part (names, total games) is cropped.
EALA_TJEN_SQUARE_SCOREBOARD_OMISSION = {
    "slug": "eala-tjen-philippine-arena-2026-exhibition",
    "source_id": "alex-eala-live-game-set-celebrate-2026",
    "match_date": "2026-12-08",
    "winner_result": "6-3 7-6(8) 3-6",
    "decision": "square_crop_without_scoreboard_inset_for_this_film_only",
    "authorization": "owner-ordered-1x1-crop-2026-12-11",
    "source_scorebox": [104, 863, 570, 964],
}

APPROVED_SQUARE_SCOREBOARD_OMISSIONS = {
    EALA_TJEN_SQUARE_SCOREBOARD_OMISSION["slug"]:
        EALA_TJEN_SQUARE_SCOREBOARD_OMISSION,
}

_APPROVED_MATCH_IDENTITIES = {
    EALA_TJEN_SQUARE_SCOREBOARD_OMISSION["slug"]: {
        "source": "organizer_and_broadcast",
        "source_id": "alex-eala-live-game-set-celebrate-2026",
        "winner": "伊埃拉",
        "loser": "曾丽美",
        "participants": ["伊埃拉", "曾丽美"],
        "sets": [[6, 3], [7, 6], [3, 6]],
        "result": "6-3 7-6(8) 3-6",
        "matchup": [["伊埃拉", "Alex Eala"], ["曾丽美", "Janice Tjen"]],
    },
}


def approved_omission(spec: dict) -> dict | None:
    """Return the registry record when `spec` is exactly the approved film.

    Every binding must match: the registry record repeated verbatim in
    `_square_scoreboard_omission`, the `_match` / `cover` identity, no
    top-level `scorebox` / `source_scorebox` (either would contradict the
    cropped-board registration), and every video segment actually presented
    as the registered 1:1 crop (`fit=square`, `score_inset: false` with a
    stated reason, fixed centre unless a measured `frame: person` segment).
    Any mismatch returns None — the film then faces the ordinary gate.
    """
    if not isinstance(spec, dict):
        return None
    slug = spec.get("slug")
    approved = APPROVED_SQUARE_SCOREBOARD_OMISSIONS.get(slug)
    identity = _APPROVED_MATCH_IDENTITIES.get(slug)
    if approved is None or identity is None:
        return None
    if spec.get("_square_scoreboard_omission") != approved:
        return None
    if spec.get("scorebox") is not None or spec.get("source_scorebox") is not None:
        return None
    match = spec.get("_match") or {}
    cover = spec.get("cover") or {}
    if not isinstance(match, dict) or not isinstance(cover, dict):
        return None
    people = cover.get("matchup")
    if not isinstance(people, list) or not all(isinstance(p, dict) for p in people):
        return None
    if (match.get("status") != "result_verified"
            or match.get("source") != identity["source"]
            or match.get("source_id") != identity["source_id"]
            or match.get("date") != approved["match_date"]
            or match.get("winner_result") != identity["result"]
            or match.get("winner") != identity["winner"]
            or match.get("loser") != identity["loser"]
            or match.get("participants") != identity["participants"]
            or match.get("set_scores_home_away") != identity["sets"]
            or cover.get("eyebrow") != "赛场之上"
            or cover.get("winner") != identity["winner"]
            or cover.get("result") != identity["result"]
            or [[p.get("name"), p.get("name_en")] for p in people] != identity["matchup"]):
        return None
    segments = spec.get("segments")
    if not isinstance(segments, list) or not segments:
        return None
    for seg in segments:
        if not isinstance(seg, dict):
            return None
        if seg.get("image") or seg.get("title_card") or seg.get("stat_card"):
            continue
        if seg.get("fit") != "square":
            return None
        if seg.get("score_inset") is not False:
            return None
        if not str(seg.get("_score_inset_why") or "").strip():
            return None
        if seg.get("track") or seg.get("square_pan"):
            return None
        if seg.get("cx") not in (None, 0.5) and seg.get("frame") != "person":
            return None
    return approved


def omitted(spec: dict) -> bool:
    """True only for the one approved film, exactly as registered."""
    return approved_omission(spec) is not None


def problem(spec: dict) -> str | None:
    """Hard failure when a spec *claims* this omission without matching it.

    No claim is not this gate's business (the ordinary scoreboard gate
    decides); a claim that does not match the registry verbatim — wrong
    film, wrong identity, a segment that is not the registered square crop,
    or a top-level board box smuggled back in — is a hard failure here, so
    a claim can never silently widen the exemption.
    """
    if not isinstance(spec, dict):
        return None
    if "_square_scoreboard_omission" not in spec:
        return None
    if approved_omission(spec) is not None:
        return None
    return ("1:1 裁切不回贴比分板仅限已登记的精确比赛（见 "
            "tools/square_scoreboard_omission_gate.py 的登记），本 spec 的认领与"
            "登记、比赛身份不一致，或段落不是登记的 fit=square 居中裁切、"
            "或顶层夹带了 scorebox/source_scorebox——认领不许扩散到其他片子，"
            "也不许一边认领裁掉比分板、一边假装原板还在")
