"""Single-film omission gate for the ENTIRE match-statistics card.

Sibling of `winners_ue_gate` (which omits only the Winners/UE rows) and of
`versus_poster.APPROVED_DURATION_OMISSIONS` (which omits only the cover
scoreboard duration). This gate covers the whole card: the 2026-12-08
Philippine Arena exhibition has no verifiable full-match statistics source
at all — no aces, double faults, first/second serve, break-point or total
points figures exist anywhere (only per-set Winners/UE boards, themselves
incomplete; statistics providers carry no entry for the exhibition, and
per-set boards cannot sum to a full-match figure because the total-games
format adds a separate decider game). Filling the card with zeros or
estimates would fabricate data, so the owner approved omitting the entire
card for this one film.

An approved omission is bound to one exact film and match identity, the
same shape as the Winners/UE registry: the spec must repeat the registry
record verbatim in `stats._stat_card_omission`, its `_match` / `cover`
identity must match the registered identity field for field, and
`stats.a` / `stats.b` may carry `headshot` only — any statistic value
present on either side voids the omission (omission never shelters
numbers). Every other film keeps the full stat-card gate unchanged.
"""
from __future__ import annotations


# 2026-12-08 the owner approved, in three separate rulings, for this film
# only: processing of the fresh clone (21:20), the Winners/UE omission plus
# cover-duration omission (22:05, registered in `winners_ue_gate` and
# `versus_poster`), and finally the omission of the ENTIRE stat card
# (22:23, 「批准本片整张统计卡省略，按单片豁免实现」) after disclosure
# that `render_stat_card` requires seven further full-match field groups
# (aces / df / first serve / second serve / break points / total points)
# for which this exhibition has no verifiable source either. This registry
# entry is that third ruling; it does not extend to any other film.
EALA_TJEN_STAT_CARD_OMISSION = {
    "slug": "eala-tjen-philippine-arena-2026-exhibition",
    "source_id": "alex-eala-live-game-set-celebrate-2026",
    "match_date": "2026-12-08",
    "winner_result": "6-3 7-6(8) 3-6",
    "decision": "omit_entire_stat_card_for_this_film_only",
    "authorization": "owner-approved-single-film-stat-card-omission-2026-12-08",
}

APPROVED_STAT_CARD_OMISSIONS = {
    EALA_TJEN_STAT_CARD_OMISSION["slug"]: EALA_TJEN_STAT_CARD_OMISSION,
}

_APPROVED_MATCH_IDENTITIES = {
    EALA_TJEN_STAT_CARD_OMISSION["slug"]: {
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

#: The only key a side of an omitted film's `stats` may carry. The card is
#: skipped entirely; the headshots stay because `stats_card_problem` and
#: the spec's own documentation keep referring to them, and because a later
#: sourced card would need them. Anything else is a statistic value and
#: voids the omission.
_SIDE_KEYS_ALLOWED = frozenset({"headshot"})


def approved_omission(spec: dict) -> dict | None:
    """Return the registry record when `spec` is exactly the approved film.

    Every binding must match: the registry record repeated verbatim in
    `stats._stat_card_omission`, the `_match` identity, the `cover`
    identity, and statistic-free `stats.a` / `stats.b`. Any mismatch
    returns None — the film then faces the ordinary full-card gate.
    """
    if not isinstance(spec, dict):
        return None
    slug = spec.get("slug")
    approved = APPROVED_STAT_CARD_OMISSIONS.get(slug)
    identity = _APPROVED_MATCH_IDENTITIES.get(slug)
    stats = spec.get("stats")
    if approved is None or identity is None or not isinstance(stats, dict):
        return None
    if stats.get("_stat_card_omission") != approved:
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
    for side in ("a", "b"):
        raw = stats.get(side)
        if not isinstance(raw, dict):
            return None
        if set(raw) - _SIDE_KEYS_ALLOWED:
            return None
    return approved


def omitted(spec: dict) -> bool:
    """True only for the one approved film, exactly as registered."""
    return approved_omission(spec) is not None


def problem(spec: dict) -> str | None:
    """Hard failure when a spec *claims* this omission without matching it.

    No claim and no approval is not this gate's business (the ordinary
    stat-card gate decides); a claim that does not match the registry
    verbatim — wrong film, wrong identity, or statistic values smuggled
    into `stats.a` / `stats.b` — is a hard failure here, so a claim can
    never silently widen the exemption.
    """
    if not isinstance(spec, dict):
        return None
    stats = spec.get("stats")
    if not isinstance(stats, dict) or "_stat_card_omission" not in stats:
        return None
    if approved_omission(spec) is not None:
        return None
    return ("整张统计卡省略仅限已批准的精确比赛（见 "
            "tools/stat_card_omission_gate.py 的登记），本 spec 的认领与"
            "登记、比赛身份不一致，或 stats.a/b 夹带了统计数值——省略不许"
            "夹带数值，更不许扩散到其他片子")
