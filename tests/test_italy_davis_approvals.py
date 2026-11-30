"""Owner exceptions stay bound to the disclosed film, source and match."""
import copy
import json
import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / 'tools'))
import winners_ue_gate as wue
from build_match_reel import ReelError, source_quality_exceptions


def film():
    return json.loads((ROOT / 'specs/reels/italy-davis-cup-title-run-2026.json').read_text())


def test_exact_authorized_match_omits_unknown_values_without_fabricating_zeros():
    spec = film()
    assert wue.problem(spec) is None
    for side in ('a', 'b'):
        for key in ('winners', 'ue'):
            assert key not in spec['stats'][side]
    spec['stats']['a']['winners'] = 0
    assert wue.problem(spec) is not None


@pytest.mark.parametrize('field,value', [('source_id', 'other'), ('date', '2026-11-28'),
                                        ('winner_result', '6-2 6-3'), ('winner', 'Spain')])
def test_omission_rejects_a_different_match(field, value):
    spec = film()
    spec['_match'][field] = value
    assert wue.problem(spec) is not None


def test_low_resolution_approval_cannot_migrate_to_another_film_or_source():
    spec = film()
    url = spec['sources']['qf_d']
    assert source_quality_exceptions(spec)[url]['min_height'] == 720
    wrong_film = copy.deepcopy(spec)
    wrong_film['slug'] = 'another-davis-film'
    with pytest.raises(ReelError):
        source_quality_exceptions(wrong_film)
    wrong_source = copy.deepcopy(spec)
    wrong_source['source_quality_exceptions'][url + '?different=1'] = wrong_source['source_quality_exceptions'].pop(url)
    with pytest.raises(ReelError):
        source_quality_exceptions(wrong_source)
    spec['source_quality_exceptions'][url]['min_height'] = 480
    with pytest.raises(ReelError):
        source_quality_exceptions(spec)
