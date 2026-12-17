import pytest

from backend.comps import scoring


SUBJECT = {'sqft': 1500, 'beds': 3, 'baths': 2, 'year_built': 1975, 'lot_sqft': 6000}


def comp(**overrides):
    base = {'sqft': 1500, 'beds': 3, 'baths': 2, 'year_built': 1975, 'lot_sqft': 6000,
            'distance_mi': 0.6, 'days_ago': 30, 'ppsf': 200.0, 'text': ''}
    base.update(overrides)
    return base


def test_identical_house_scores_near_full_and_is_eligible():
    total, rows, ok = scoring.score_comp(SUBJECT, comp(distance_mi=0.0, days_ago=0), 200.0)
    assert ok and total == pytest.approx(100.0)


@pytest.mark.parametrize('overrides,factor', [
    ({'sqft': 1800}, 'Sqft'),
    ({'year_built': 2000}, 'Year built'),
    ({'lot_sqft': 10000}, 'Lot size'),
    ({'days_ago': 200}, 'Date sold'),
])
def test_far_comp_fails_floor(overrides, factor):
    _, rows, ok = scoring.score_comp(SUBJECT, comp(**overrides), 200.0)
    assert not ok and factor in scoring.failed_floors(rows)


def test_next_door_comp_gets_slack_on_size():
    _, _, near_ok = scoring.score_comp(SUBJECT, comp(sqft=1800, distance_mi=0.05), 200.0)
    _, _, far_ok = scoring.score_comp(SUBJECT, comp(sqft=1800, distance_mi=0.6), 200.0)
    assert near_ok and not far_ok


def test_unknown_distance_uses_full_floor():
    _, _, ok = scoring.score_comp(SUBJECT, comp(sqft=1700, distance_mi=None), 200.0)
    assert not ok


def test_unknown_factors_neither_score_nor_gate():
    _, rows, ok = scoring.score_comp({'sqft': 1500}, comp(year_built=None, lot_sqft=None), 200.0)
    assert ok
    assert {r['factor'] for r in rows if not r['known']} >= {'Year built', 'Lot size', 'Bed/Bath'}


def test_condition_penalty_from_words_or_cheap_price():
    _, words, _ = scoring.score_comp(SUBJECT, comp(text='Handyman special, needs work'), 200.0)
    _, cheap, _ = scoring.score_comp(SUBJECT, comp(ppsf=150.0), 200.0)
    _, fine, _ = scoring.score_comp(SUBJECT, comp(text='Gutters replaced'), 200.0)
    cond = lambda rows: next(r['raw'] for r in rows if r['factor'] == 'Condition')
    assert cond(words) == cond(cheap) == scoring.CONDITION_PENALTY and cond(fine) == 1.0


def test_distress_words_match_whole_words_only():
    assert scoring.has_distress_words('Sold AS-IS')
    assert not scoring.has_distress_words('New gutters and august listing')
    assert not scoring.has_distress_words(None)


def test_floor_ramps_with_distance():
    assert scoring.floor_for('Sqft', 0.0) == 0.0
    assert scoring.floor_for('Sqft', 0.25) == pytest.approx(0.5)
    assert scoring.floor_for('Sqft', 2.0) == 1.0
    assert scoring.floor_for('Date sold', 0.0) == 0.15
    assert scoring.floor_for('Garage', 1.0) == 0.0


def test_weighted_median():
    assert scoring.weighted_median([(100, 1), (200, 1), (300, 5)]) == 300
    assert scoring.weighted_median([(100, 3), (200, 1), (300, 1)]) == 100
    assert scoring.weighted_median([(100, 0)]) is None


def test_bulk_and_extreme_helpers():
    assert scoring.bulk_sale_keys([('a', 1.0), ('a', 1.0), ('b', 1.0), ('', 2.0), ('', 2.0)]) == {('a', 1.0)}
    assert scoring.ppsf_extremes([200, 210, 190, 205, 2000]) == [False, False, False, False, True]
    assert scoring.ppsf_extremes([200, 5000]) == [False, False]


def test_recency_half_life_scales_with_window():
    assert scoring.recency_half_life(360) == 120


def test_renovated_range_needs_five_and_takes_upper_quartile():
    pairs = [(v, 1) for v in (180, 190, 200, 210, 220, 230, 240, 250)]
    assert scoring.renovated_range(pairs) == (230, 250)
    assert scoring.renovated_range(pairs[:4]) is None
    assert scoring.renovated_range([(v, 0) for v, _ in pairs]) is None


def test_confidence_tier_rings():
    assert scoring.confidence_tier([0.1] * 5) == 5
    assert scoring.confidence_tier([0.4] * 5) == 4
    assert scoring.confidence_tier([0.9] * 3) == 3
    assert scoring.confidence_tier([1.4]) == 2
    assert scoring.confidence_tier([None, float('nan')]) == 1


def test_market_anchor_uses_eight_nearest():
    pairs = [(0.1 * i, 200.0) for i in range(8)] + [(2.0, 900.0)] * 5
    assert scoring.market_anchor(pairs) == 200.0
    assert scoring.market_anchor([(None, 200.0)]) is None
    assert scoring.in_market(235, 200) and not scoring.in_market(250, 200)
    assert scoring.in_market(500, None)
