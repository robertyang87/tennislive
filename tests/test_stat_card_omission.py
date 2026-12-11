"""The single approved whole-stat-card omission; no general bypass.

Mirrors tests/test_five_film_wue_omissions.py: the registry must contain
exactly the one owner-approved film, the fixture identity is a literal
copy, and every mutation of identity / cover binding / registry record /
smuggled statistic value must be rejected.
"""
import copy
import sys
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "tools"))
import stat_card_omission_gate as gate  # noqa: E402

SLUG = "eala-tjen-philippine-arena-2026-exhibition"

FIXTURE = {
    "slug": SLUG,
    "_match": {
        "status": "result_verified", "source": "organizer_and_broadcast",
        "source_id": "alex-eala-live-game-set-celebrate-2026",
        "date": "2026-12-08", "winner_result": "6-3 7-6(8) 3-6",
        "winner": "伊埃拉", "loser": "曾丽美",
        "participants": ["伊埃拉", "曾丽美"],
        "set_scores_home_away": [[6, 3], [7, 6], [3, 6]],
    },
    "cover": {
        "eyebrow": "赛场之上", "winner": "伊埃拉", "result": "6-3 7-6(8) 3-6",
        "matchup": [
            {"name": "伊埃拉", "name_en": "Alex Eala"},
            {"name": "曾丽美", "name_en": "Janice Tjen"},
        ],
    },
    "stats": {
        "a": {"headshot": "assets/players/headshots/wta-330332.jpg"},
        "b": {"headshot": "assets/players/headshots/wta-328818.png"},
        "_stat_card_omission": {
            "slug": SLUG,
            "source_id": "alex-eala-live-game-set-celebrate-2026",
            "match_date": "2026-12-08",
            "winner_result": "6-3 7-6(8) 3-6",
            "decision": "omit_entire_stat_card_for_this_film_only",
            "authorization": "owner-approved-single-film-stat-card-omission-2026-12-08",
        },
    },
}


def fixture():
    return copy.deepcopy(FIXTURE)


class Boundaries(unittest.TestCase):
    def test_registry_is_exactly_one_film(self):
        self.assertEqual(set(gate.APPROVED_STAT_CARD_OMISSIONS), {SLUG})

    def test_exact_match_is_omitted_and_problem_free(self):
        spec = fixture()
        self.assertTrue(gate.omitted(spec))
        self.assertIsNone(gate.problem(spec))

    def test_match_identity_changes_rejected(self):
        mutations = {
            "status": "scheduled", "source": "wrong", "source_id": "wrong",
            "date": "2026-12-09", "winner_result": "0-0", "winner": "wrong",
            "loser": "wrong", "participants": ["wrong", "wrong"],
            "set_scores_home_away": [[0, 0]],
        }
        for key, value in mutations.items():
            with self.subTest(key=key):
                spec = fixture()
                spec["_match"][key] = value
                self.assertFalse(gate.omitted(spec))
                self.assertIsInstance(gate.problem(spec), str)

    def test_cover_binding_changes_rejected(self):
        for key, value in [("eyebrow", "other"), ("winner", "wrong"),
                           ("result", "0-0"), ("matchup", []), ("matchup", None)]:
            with self.subTest(key=key, value=value):
                spec = fixture()
                spec["cover"][key] = value
                self.assertFalse(gate.omitted(spec))
                self.assertIsInstance(gate.problem(spec), str)
        spec = fixture()
        spec["cover"]["matchup"].reverse()
        self.assertFalse(gate.omitted(spec))

    def test_omission_record_must_be_exact(self):
        for key, value in [("slug", "other"), ("source_id", "other"),
                           ("match_date", "2026-12-09"),
                           ("winner_result", "0-0"),
                           ("decision", "allow_missing"),
                           ("authorization", "unapproved")]:
            with self.subTest(key=key):
                spec = fixture()
                spec["stats"]["_stat_card_omission"][key] = value
                self.assertFalse(gate.omitted(spec))
                self.assertIsInstance(gate.problem(spec), str)

    def test_no_smuggled_statistic_values(self):
        for side in ("a", "b"):
            for key in ("aces", "df", "winners", "ue", "pts_won"):
                for value in (None, 0, False, 99):
                    with self.subTest(side=side, key=key, value=value):
                        spec = fixture()
                        spec["stats"][side][key] = value
                        self.assertFalse(gate.omitted(spec))
                        self.assertIsInstance(gate.problem(spec), str)
        spec = fixture()
        del spec["stats"]["a"]
        self.assertFalse(gate.omitted(spec))

    def test_outside_scope_stays_blocked(self):
        spec = fixture()
        spec["slug"] = "some-other-film"
        self.assertFalse(gate.omitted(spec))
        self.assertIsInstance(gate.problem(spec), str)
        # No claim at all: this gate stays silent and the ordinary
        # stat-card gate decides — omission never widens by absence.
        spec = fixture()
        del spec["stats"]["_stat_card_omission"]
        self.assertFalse(gate.omitted(spec))
        self.assertIsNone(gate.problem(spec))


if __name__ == "__main__":
    unittest.main()
