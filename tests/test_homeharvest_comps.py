from datetime import datetime, timedelta, timezone

import pandas as pd
import pytest

from backend.comps import homeharvest


SUBJECT = (37.9577, -121.2908)
MILE_LAT = 1 / 69.0


def sale(street, price, sqft, days_ago=30, beds=3, style='SINGLE_FAMILY', miles=None):
    sold = (datetime.now(timezone.utc) - timedelta(days=days_ago)).isoformat()
    row = {'full_street_line': street, 'sold_price': price, 'sqft': sqft, 'beds': beds, 'style': style, 'last_sold_date': sold}
    if miles is not None:
        row.update(latitude=SUBJECT[0] + miles * MILE_LAT, longitude=SUBJECT[1])
    return row


def run(monkeypatch, rows, sqft=1500, beds=3, address='1 Subject St', coords=None):
    calls = []

    def fake(**kwargs):
        calls.append(kwargs)
        return pd.DataFrame(rows)

    monkeypatch.setattr(homeharvest, '_HH_AVAILABLE', True)
    monkeypatch.setattr(homeharvest, 'scrape_property', fake, raising=False)
    lat, lon = coords or (None, None)
    result = homeharvest.get_comps(address, 'Stockton', 'CA', beds, 2, sqft, latitude=lat, longitude=lon)
    return result, calls


def test_searches_one_mile_and_180_days(monkeypatch):
    _, calls = run(monkeypatch, [sale('2 A St', 300000, 1500)])
    assert calls[0]['radius'] == 1.0 and calls[0]['past_days'] == 180 and calls[0]['listing_type'] == 'sold'


def test_median_ppsf_prices_the_house(monkeypatch):
    rows = [sale(f'{i} A St', p, 1500) for i, p in enumerate([270000, 285000, 300000, 315000, 330000])]
    result, _ = run(monkeypatch, rows)
    assert result['typical_value'] == 30000000
    assert result['price_per_sqft'] == 20000
    assert result['comp_count'] == 5
    assert result['confidence'] == 'LOW'
    assert result['near_only'] is False and result['median_distance_miles'] is None


def test_outliers_are_dropped(monkeypatch):
    rows = [sale(f'{i} A St', p, 1500) for i, p in enumerate([290000, 300000, 300000, 310000])]
    rows += [sale('9 Flip St', 600000, 1500), sale('8 Wreck St', 90000, 1500)]
    result, _ = run(monkeypatch, rows)
    assert result['outliers_removed'] == 2
    assert result['comp_count'] == 4
    assert result['arv_estimate'] == 30000000
    assert result['comp_range_high'] == 31000000 and result['comp_range_low'] == 29000000


def test_subject_property_is_not_its_own_comp(monkeypatch):
    rows = [sale('1 Subject St', 900000, 1500)] + [sale(f'{i} A St', 300000, 1500) for i in range(3)]
    result, _ = run(monkeypatch, rows, address='1 Subject St.')
    assert result['comp_count'] == 3 and result['arv_estimate'] == 30000000


def test_recent_sales_outweigh_older_ones(monkeypatch):
    rows = [sale(f'{i} New St', 300000, 1500, days_ago=20) for i in range(3)]
    rows += [sale(f'{i} Old St', 240000, 1500, days_ago=150) for i in range(3)]
    result, _ = run(monkeypatch, rows)
    assert result['comp_count'] == 6 and result['recent_only'] is False
    assert result['arv_estimate'] == 30000000
    assert result['confidence'] == 'LOW'


def test_older_sales_used_when_too_few_recent(monkeypatch):
    rows = [sale('1 New St', 300000, 1500, days_ago=20)] + [sale(f'{i} Old St', 300000, 1500, days_ago=150) for i in range(3)]
    result, _ = run(monkeypatch, rows)
    assert result['comp_count'] == 4 and result['recent_only'] is False and result['confidence'] == 'LOW'


def test_similar_size_preferred_when_three_exist(monkeypatch):
    rows = [sale(f'{i} Same St', 300000, 1500) for i in range(3)] + [sale(f'{i} Big St', 500000, 3000) for i in range(3)]
    result, _ = run(monkeypatch, rows)
    assert result['comp_count'] == 3 and result['arv_estimate'] == 30000000


def test_bed_style_and_bad_rows_filtered(monkeypatch):
    rows = [sale(f'{i} A St', 300000, 1500) for i in range(3)]
    rows += [sale('5 Big St', 300000, 1500, beds=6), sale('6 Condo St', 300000, 1500, style='CONDOS'),
             sale('7 Zero St', 0, 1500), sale('8 None St', None, 1500), sale('9 NoSqft St', 300000, None)]
    result, _ = run(monkeypatch, rows)
    assert result['comp_count'] == 3


@pytest.mark.parametrize('rows,confidence', [([], 'NONE'), ([{'sold_price': 300000}], 'NONE')])
def test_no_usable_sales_falls_back(monkeypatch, rows, confidence):
    result, _ = run(monkeypatch, rows)
    assert result['arv_estimate'] == 0 and result['confidence'] == confidence


def test_one_or_two_sales_are_low_confidence(monkeypatch):
    result, _ = run(monkeypatch, [sale('2 A St', 300000, 1500), sale('3 A St', 600000, 1500)])
    assert result['confidence'] == 'LOW' and result['outliers_removed'] == 0


def test_missing_sqft_uses_median_sale_price(monkeypatch):
    rows = [sale(f'{i} A St', p, 1500) for i, p in enumerate([280000, 300000, 320000])]
    result, _ = run(monkeypatch, rows, sqft=None)
    assert result['arv_estimate'] == 30000000


def test_scrape_error_falls_back(monkeypatch):
    monkeypatch.setattr(homeharvest, '_HH_AVAILABLE', True)
    monkeypatch.setattr(homeharvest, 'scrape_property', lambda **k: (_ for _ in ()).throw(RuntimeError('blocked')), raising=False)
    assert homeharvest.get_comps('1 A St', 'Stockton', 'CA', 3, 2, 1500)['confidence'] == 'NONE'


def test_five_recent_nearby_comps_are_high(monkeypatch):
    rows = [sale(f'{i} A St', p, 1500, miles=0.08 * (i + 1)) for i, p in enumerate([270000, 285000, 300000, 315000, 330000])]
    result, _ = run(monkeypatch, rows, coords=SUBJECT)
    assert result['confidence'] == 'HIGH' and result['near_only'] is True
    assert result['median_distance_miles'] == 0.24 and result['max_distance_miles'] == 0.4


def test_nearby_sales_preferred_when_three_exist(monkeypatch):
    rows = [sale(f'{i} Near St', 300000, 1500, miles=0.2) for i in range(3)]
    rows += [sale(f'{i} Far St', 240000, 1500, miles=0.9) for i in range(3)]
    result, _ = run(monkeypatch, rows, coords=SUBJECT)
    assert result['comp_count'] == 3 and result['arv_estimate'] == 30000000
    assert result['near_only'] is True and result['max_distance_miles'] == 0.2


def test_farther_sales_used_when_too_few_nearby(monkeypatch):
    rows = [sale('1 Near St', 300000, 1500, miles=0.2)] + [sale(f'{i} Far St', 300000, 1500, miles=0.9) for i in range(3)]
    result, _ = run(monkeypatch, rows, coords=SUBJECT)
    assert result['comp_count'] == 4 and result['near_only'] is False
    assert result['confidence'] == 'MEDIUM' and result['max_distance_miles'] == 0.9


def test_sales_without_coordinates_are_kept_but_not_near(monkeypatch):
    rows = [sale(f'{i} Near St', 300000, 1500, miles=0.2) for i in range(2)] + [sale('3 Unknown St', 300000, 1500)]
    result, _ = run(monkeypatch, rows, coords=SUBJECT)
    assert result['comp_count'] == 3 and result['near_only'] is False


def test_bad_subject_coordinates_ignored(monkeypatch):
    rows = [sale(f'{i} A St', 300000, 1500, miles=0.2) for i in range(5)]
    for coords in [(float('nan'), -121.0), (True, False), ('37.9', '-121.3')]:
        result, _ = run(monkeypatch, rows, coords=coords)
        assert result['median_distance_miles'] is None and result['confidence'] == 'LOW'


def test_comps_failing_a_floor_are_excluded(monkeypatch):
    rows = [dict(sale(f'{i} A St', 300000, 1500), year_built=1975) for i in range(3)]
    rows.append(dict(sale('9 New Build St', 420000, 1500), year_built=2022))
    result, _ = run_with(monkeypatch, rows, year_built=1975)
    assert result['comp_count'] == 3 and result['excluded_by_floors'] == 1
    assert 'Year built' in result['excluded_examples'][0]['reason']
    assert result['floors_relaxed'] is False and result['arv_estimate'] == 30000000


def test_too_few_eligible_relaxes_floors_and_stays_low(monkeypatch):
    rows = [sale('2 A St', 300000, 1500), sale('3 A St', 300000, 2500), sale('4 A St', 300000, 2600)]
    result, _ = run(monkeypatch, rows)
    assert result['floors_relaxed'] is True and result['confidence'] == 'LOW'


def test_bulk_sale_rows_are_dropped(monkeypatch):
    rows = [sale(f'{i} A St', 300000 + i * 1000, 1500) for i in range(3)]
    rows += [dict(sale('50 Tower St', 2000000, 1500), street='50 Tower St'), dict(sale('50 Tower St Unit 2', 2000000, 1500), street='50 Tower St')]
    for row in rows[:3]:
        row['street'] = row['full_street_line']
    result, _ = run(monkeypatch, rows)
    assert result['bulk_sales_removed'] == 2 and result['comp_count'] == 3


def test_wild_price_per_sqft_rows_are_dropped(monkeypatch):
    rows = [sale(f'{i} A St', 300000, 1500) for i in range(5)] + [sale('9 Typo St', 300000, 15)]
    result, _ = run(monkeypatch, rows)
    assert result['extreme_ppsf_removed'] == 1 and result['arv_estimate'] == 30000000


def test_distressed_comps_count_less(monkeypatch):
    rows = [dict(sale(f'{i} Fix St', 240000, 1500), text='Fixer upper, sold as-is') for i in range(2)]
    rows += [dict(sale(f'{i} Nice St', 300000, 1500), text='Remodeled kitchen') for i in range(2)]
    result, _ = run(monkeypatch, rows)
    assert result['distress_comps'] == 2 and result['arv_estimate'] == 30000000


def test_unknown_beds_are_scored_not_dropped(monkeypatch):
    rows = [sale(f'{i} A St', 300000, 1500) for i in range(2)] + [sale('3 A St', 300000, 1500, beds=0)]
    result, _ = run(monkeypatch, rows)
    assert result['comp_count'] == 3


def run_with(monkeypatch, rows, **subject):
    monkeypatch.setattr(homeharvest, '_HH_AVAILABLE', True)
    monkeypatch.setattr(homeharvest, 'scrape_property', lambda **k: pd.DataFrame(rows), raising=False)
    return homeharvest.get_comps('1 Subject St', 'Stockton', 'CA', 3, 2, 1500, **subject), None


def test_five_comps_use_renovated_range_as_arv(monkeypatch):
    rows = [sale(f'{i} A St', p, 1500) for i, p in enumerate([270000, 285000, 300000, 315000, 330000])]
    result, _ = run(monkeypatch, rows)
    assert result['arv_basis'] == 'renovated'
    assert result['typical_value'] == 30000000
    assert result['arv_estimate'] == result['renovated_low'] == 31500000
    assert result['renovated_high'] == 33000000


def test_fewer_than_five_comps_use_median(monkeypatch):
    rows = [sale(f'{i} A St', p, 1500) for i, p in enumerate([280000, 300000, 320000])]
    result, _ = run(monkeypatch, rows)
    assert result['arv_basis'] == 'median' and result['renovated_low'] is None
    assert result['arv_estimate'] == result['typical_value'] == 30000000


def test_distressed_sales_stay_out_of_renovated_range(monkeypatch):
    rows = [sale(f'{i} A St', p, 1500) for i, p in enumerate([285000, 290000, 300000, 305000])]
    rows.append(dict(sale('9 Flip St', 330000, 1500), text='REO, sold as-is'))
    result, _ = run(monkeypatch, rows)
    assert result['distress_comps'] == 1 and result['arv_basis'] == 'median'


def test_relaxed_floors_never_use_renovated_range(monkeypatch):
    rows = [sale(f'{i} A St', 300000, 1500 + i * 600) for i in range(6)]
    result, _ = run(monkeypatch, rows)
    assert result['floors_relaxed'] is True and result['arv_basis'] == 'median'


def test_tiers_follow_how_far_the_comps_are(monkeypatch):
    close = [sale(f'{i} A St', 300000, 1500, miles=0.04 * (i + 1)) for i in range(5)]
    mid = [sale(f'{i} B St', 300000, 1500, miles=0.3 + 0.03 * i) for i in range(5)]
    far = [sale(f'{i} C St', 300000, 1500, miles=0.7 + 0.05 * i) for i in range(3)]
    assert run(monkeypatch, close, coords=SUBJECT)[0]['confidence_tier'] == 5
    assert run(monkeypatch, mid, coords=SUBJECT)[0]['confidence_tier'] == 4
    result = run(monkeypatch, far, coords=SUBJECT)[0]
    assert result['confidence_tier'] == 3 and result['confidence'] == 'MEDIUM'
    beyond = [sale(f'{i} D St', 300000, 1500, miles=1.1 + 0.05 * i) for i in range(3)]
    result = run(monkeypatch, beyond, coords=SUBJECT)[0]
    assert result['confidence_tier'] == 2 and result['confidence'] == 'LOW'


def test_comps_from_a_pricier_pocket_are_excluded(monkeypatch):
    rows = [sale(f'{i} Home St', 300000, 1500, miles=0.1 + 0.02 * i) for i in range(6)]
    rows += [sale(f'{i} Brookside Ct', 420000, 1500, miles=0.3) for i in range(3)]
    result, _ = run(monkeypatch, rows, coords=SUBJECT)
    assert result['market_anchor_ppsf'] == 20000
    assert result['comp_count'] == 6 and result['typical_value'] == 30000000
    assert any('outside 20%' in e['reason'] for e in result['excluded_examples'])
