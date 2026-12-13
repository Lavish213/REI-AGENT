from backend.comps import homeharvest
from backend.scout import scorer

ARV = 40000000  # $400,000 in cents


def house(**extra):
    base = {'apn': '1', 'address': '10 Main St', 'city': 'Stockton', 'state': 'CA', 'beds': 3, 'baths': 2, 'sqft': 1400,
            'year_built': 1965, 'property_type': 'Single Family Residence', 'equity_pct': 0, 'distress_type': 'absentee_owner'}
    base.update(extra)
    return base


def comps(monkeypatch, arv=ARV):
    monkeypatch.setattr(homeharvest, 'get_comps', lambda **kwargs: {'arv_estimate': arv, 'confidence': 'high', 'comp_count': 6, 'price_per_sqft': 28500})


def test_spread_formula_subtracts_asking_and_repairs():
    # (400k - 250k - 25k) / 400k = 31.25%
    assert scorer._price_spread_pct(house(last_list_price=25000000), ARV) == 31.2


def test_no_spread_without_asking_price_or_arv():
    assert scorer._price_spread_pct(house(), ARV) is None
    assert scorer._price_spread_pct(house(last_list_price=25000000), None) is None
    assert scorer._price_spread_pct(house(last_list_price=0), ARV) is None
    assert scorer._price_spread_pct(house(last_list_price=True), ARV) is None
    assert scorer._price_spread_pct(house(last_list_price='250000'), ARV) is None


def test_points_by_spread_band():
    assert [scorer._spread_points(v) for v in (None, 35, 30, 25, 20, 15, 10, 5, 0, -1)] == [0, 30, 30, 22, 22, 12, 12, 4, 4, -15]


def test_wide_spread_outranks_overpriced_listing():
    deal = scorer._deal_score(house(last_list_price=25000000), ARV)
    neutral = scorer._deal_score(house(), ARV)
    overpriced = scorer._deal_score(house(last_list_price=42000000), ARV)
    assert deal == neutral + 30
    assert overpriced == neutral - 15
    assert deal > neutral > overpriced


def test_deal_score_never_negative():
    # $100k ARV earns no band points, so the -15 overpriced penalty would go below zero.
    bare = {'property_type': '', 'last_list_price': 9000000}
    assert scorer._deal_score(bare, 10000000) == 0


def test_scoring_stores_spread_only_when_known(monkeypatch):
    comps(monkeypatch)
    listed = house(last_list_price=28000000)
    scorer.calculate_distress_score(listed)
    assert listed['price_spread_pct'] == 23.8
    unlisted = house()
    scorer.calculate_distress_score(unlisted)
    assert 'price_spread_pct' not in unlisted


def test_scored_list_puts_cheaper_listing_first(monkeypatch):
    comps(monkeypatch)
    ranked = scorer.score_properties([house(apn='a', last_list_price=39000000), house(apn='b', last_list_price=24000000)])
    assert [p['apn'] for p in ranked] == ['b', 'a']


def test_rescore_with_arv_includes_spread():
    result = scorer.rescore_with_arv({'motivation_score': 40, 'move_score': 0, 'property_type': 'Single Family', 'last_list_price': 25000000}, ARV)
    assert result['price_spread_pct'] == 31.2
    without = scorer.rescore_with_arv({'motivation_score': 40, 'move_score': 0, 'property_type': 'Single Family'}, ARV)
    assert 'price_spread_pct' not in without
    assert result['deal_score'] == without['deal_score'] + 30
