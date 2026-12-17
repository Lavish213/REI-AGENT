from backend.comps import homeharvest
from backend.scout import scorer

ARV = 40000000


def house(**extra):
    base = {'apn': '1', 'address': '10 Main St', 'city': 'Stockton', 'state': 'CA', 'beds': 3, 'baths': 2, 'sqft': 1400,
            'year_built': 1965, 'property_type': 'Single Family Residence', 'equity_pct': 0, 'distress_type': 'absentee_owner'}
    base.update(extra)
    return base


def comps(monkeypatch, arv=ARV):
    monkeypatch.setattr(homeharvest, 'get_comps', lambda **kwargs: {'arv_estimate': arv, 'confidence': 'high', 'comp_count': 6, 'price_per_sqft': 28500})


def test_spread_formula_subtracts_asking_and_repairs():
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


def _parse(text):
    import io
    from backend.scout.parser import parse_csv
    return parse_csv(io.StringIO(text))


def test_csv_list_price_becomes_cents():
    rows = _parse('APN,Address,List Price\n111-222-33,1 A St,"$249,900"\n')
    assert rows[0]['last_list_price'] == 24990000


def test_csv_list_price_header_aliases():
    for header in ('Listing Price', 'MLS Amount', 'Asking Price', 'current_list_price'):
        rows = _parse(f'Address,{header}\n1 A St,300000\n')
        assert rows[0]['last_list_price'] == 30000000, header


def test_csv_without_list_price_leaves_key_out():
    for text in ('Address,City\n1 A St,Stockton\n', 'Address,List Price\n1 A St,\n', 'Address,List Price\n1 A St,0\n', 'Address,List Price\n1 A St,n/a\n', 'Address,List Price\n1 A St,-5\n'):
        assert 'last_list_price' not in _parse(text)[0], text


def test_csv_list_price_feeds_spread(monkeypatch):
    comps(monkeypatch)
    rows = _parse('APN,Address,City,Beds,Sqft,Year Built,Property Type,List Price\n12345678,1 A St,Stockton,3,1400,1965,Single Family,250000\n')
    scored = scorer.score_properties(rows)
    assert scored[0]['price_spread_pct'] == 31.2


def test_scorer_geocodes_once_and_passes_coordinates(monkeypatch):
    from backend.lib import geocoder
    calls, seen = [], {}
    monkeypatch.setattr(geocoder, 'geocode', lambda *a, **k: calls.append(a) or (37.95, -121.29))

    def fake_comps(**kwargs):
        seen.update(kwargs)
        return {'arv_estimate': ARV, 'confidence': 'HIGH', 'comp_count': 6, 'price_per_sqft': 28500}

    monkeypatch.setattr(homeharvest, 'get_comps', fake_comps)
    prop = house(zip='95202')
    scorer.calculate_distress_score(prop)
    assert calls == [('10 Main St', 'Stockton', 'CA', '95202')]
    assert (seen['latitude'], seen['longitude']) == (37.95, -121.29)
    assert (prop['latitude'], prop['longitude']) == (37.95, -121.29)


def test_scorer_uses_stored_coordinates_without_geocoding(monkeypatch):
    from backend.lib import geocoder
    monkeypatch.setattr(geocoder, 'geocode', lambda *a, **k: (_ for _ in ()).throw(AssertionError('no geocode')))
    seen = {}
    monkeypatch.setattr(homeharvest, 'get_comps', lambda **kw: seen.update(kw) or {'arv_estimate': 0})
    scorer.calculate_distress_score(house(latitude=37.9, longitude=-121.3))
    assert (seen['latitude'], seen['longitude']) == (37.9, -121.3)


def test_failed_geocode_still_prices_without_distance(monkeypatch):
    seen = {}
    monkeypatch.setattr(homeharvest, 'get_comps', lambda **kw: seen.update(kw) or {'arv_estimate': ARV, 'confidence': 'MEDIUM', 'comp_count': 4, 'price_per_sqft': 28500})
    prop = house()
    scorer.calculate_distress_score(prop)
    assert seen['latitude'] is None and 'latitude' not in prop
    assert prop['estimated_arv'] == ARV


def test_low_confidence_comps_never_become_the_arv(monkeypatch):
    monkeypatch.setattr(homeharvest, 'get_comps', lambda **kw: {'arv_estimate': ARV, 'confidence': 'LOW', 'comp_count': 2, 'price_per_sqft': 28500})
    prop = house()
    assert scorer._compute_arv(prop) is None
    assert prop['arv_confidence'] == 'low_confidence'
