from datetime import datetime, timedelta, timezone

import pandas as pd
import pytest

from backend.comps import homeharvest


SUBJECT = (37.9577, -121.2908)  # Stockton
MILE_LAT = 1 / 69.0  # one mile north, in degrees of latitude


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
    assert result['arv_estimate'] == 30000000  # $200/sqft x 1500
    assert result['price_per_sqft'] == 20000
    assert result['comp_count'] == 5
    assert result['confidence'] == 'MEDIUM'  # HIGH needs known distances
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


def test_recent_sales_preferred_when_three_exist(monkeypatch):
    rows = [sale(f'{i} New St', 300000, 1500, days_ago=20) for i in range(3)]
    rows += [sale(f'{i} Old St', 240000, 1500, days_ago=150) for i in range(3)]
    result, _ = run(monkeypatch, rows)
    assert result['comp_count'] == 3 and result['recent_only'] is True
    assert result['arv_estimate'] == 30000000
    assert result['confidence'] == 'MEDIUM'  # three comps, not five


def test_older_sales_used_when_too_few_recent(monkeypatch):
    rows = [sale('1 New St', 300000, 1500, days_ago=20)] + [sale(f'{i} Old St', 300000, 1500, days_ago=150) for i in range(3)]
    result, _ = run(monkeypatch, rows)
    assert result['comp_count'] == 4 and result['recent_only'] is False and result['confidence'] == 'MEDIUM'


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
        assert result['median_distance_miles'] is None and result['confidence'] == 'MEDIUM'
