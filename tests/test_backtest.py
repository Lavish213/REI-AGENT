from datetime import date, datetime, timedelta, timezone

import pandas as pd
import pytest

from backend.comps import accuracy, homeharvest
from scripts import backtest_comps


def test_ratio_study_known_values():
    # ratios 0.9, 1.0, 1.1, 1.2 -> median 1.05, mean |dev| 0.1 -> COD 9.5
    st = accuracy.ratio_study([(90, 100), (100, 100), (110, 100), (120, 100)])
    assert st['n'] == 4 and st['median_ratio'] == 1.05 and st['cod'] == 9.5
    assert st['prd'] == 1.0  # equal prices: mean ratio == weighted mean
    assert st['within_10_pct'] == 0.75 and st['within_20_pct'] == 1.0
    assert st['meets'] == {'median_ratio': True, 'cod': True, 'prd': True}


def test_prd_flags_cheap_houses_overvalued():
    st = accuracy.ratio_study([(150, 100), (900, 1000)])  # cheap +50%, dear -10%
    assert st['prd'] > 1.03 and st['meets']['prd'] is False


def test_ratio_study_ignores_bad_pairs():
    assert accuracy.ratio_study([(0, 100), (100, 0), (None, 1), (True, 1), (float('nan'), 1)])['n'] == 0
    assert accuracy.ratio_study([])['median_ratio'] is None


def test_summarize_coverage_and_tiers():
    results = [{'estimate': 100, 'sale_price': 100, 'confidence': 'HIGH'},
               {'estimate': 120, 'sale_price': 100, 'confidence': 'MEDIUM'},
               {'estimate': 0, 'sale_price': 100, 'confidence': 'NONE'}]
    s = accuracy.summarize(results)
    assert s['sales_tested'] == 3 and s['coverage'] == 0.667
    assert set(s['by_confidence']) == {'HIGH', 'MEDIUM'}
    md = accuracy.to_markdown(s, 'T')
    assert '| All | 2 |' in md and 'Sales tested: 3' in md


def _sale(street, price, days_before_ref, ref):
    sold = datetime(ref.year, ref.month, ref.day, tzinfo=timezone.utc) - timedelta(days=days_before_ref)
    return {'full_street_line': street, 'sold_price': price, 'sqft': 1500, 'beds': 3,
            'style': 'SINGLE_FAMILY', 'last_sold_date': sold.isoformat()}


def test_as_of_uses_only_earlier_sales():
    ref = date(2026, 6, 1)
    rows = [_sale(f'{i} Old St', 300000, 30, ref) for i in range(3)]
    rows += [_sale(f'{i} Later St', 600000, -10, ref) for i in range(3)]  # sold after ref: must not count
    rows += [_sale('9 Ancient St', 100000, 400, ref)]  # before the 180-day window
    r = homeharvest.estimate_from_sales(pd.DataFrame(rows), address='1 Subject St', beds=3, sqft=1500, as_of=ref)
    assert r['comp_count'] == 3 and r['arv_estimate'] == 30000000


def test_as_of_drops_undated_sales():
    ref = date(2026, 6, 1)
    rows = [_sale(f'{i} A St', 300000, 30, ref) for i in range(3)] + [{'full_street_line': 'X', 'sold_price': 900000, 'sqft': 1500, 'beds': 3}]
    r = homeharvest.estimate_from_sales(pd.DataFrame(rows), address='1 S St', beds=3, sqft=1500, as_of=ref)
    assert r['comp_count'] == 3


def test_fetch_window_reaches_back_for_as_of(monkeypatch):
    seen = {}
    monkeypatch.setattr(homeharvest, '_HH_AVAILABLE', True)
    monkeypatch.setattr(homeharvest, 'scrape_property', lambda **k: seen.update(k) or pd.DataFrame(), raising=False)
    homeharvest.fetch_sold('1 A St', 'Stockton', 'CA', as_of=datetime.now(timezone.utc).date() - timedelta(days=100))
    assert seen['past_days'] == 280


def test_subjects_from_frame_keeps_usable_sfr_sales():
    df = pd.DataFrame([
        {'full_street_line': '1 A St', 'city': 'Stockton', 'state': 'CA', 'sold_price': 300000, 'sqft': 1500, 'beds': 3, 'style': 'SINGLE_FAMILY', 'last_sold_date': '2026-10-01', 'latitude': 37.9, 'longitude': -121.3},
        {'full_street_line': '2 A St', 'city': 'Stockton', 'sold_price': 300000, 'sqft': 900, 'style': 'CONDOS', 'last_sold_date': '2026-10-01'},
        {'full_street_line': '3 A St', 'city': 'Stockton', 'sold_price': None, 'sqft': 1500, 'last_sold_date': '2026-10-01'},
        {'full_street_line': '4 A St', 'city': 'Stockton', 'sold_price': 300000, 'sqft': 1500, 'last_sold_date': None},
    ])
    subs = backtest_comps.subjects_from_frame(df)
    assert [s['address'] for s in subs] == ['1 A St']
    assert subs[0]['sold_on'] == date(2026, 10, 1) and subs[0]['beds'] == 3


def test_run_backtest_prices_as_of_sale_day_and_survives_errors():
    subjects = [{'address': '1 A St', 'city': 'Stockton', 'state': 'CA', 'beds': 3, 'sqft': 1500, 'sale_price': 300000.0,
                 'sold_on': date(2026, 10, 1), 'latitude': None, 'longitude': None},
                {'address': '2 B St', 'city': 'Stockton', 'state': 'CA', 'beds': 3, 'sqft': 1500, 'sale_price': 300000.0,
                 'sold_on': date(2026, 10, 2), 'latitude': None, 'longitude': None}]
    seen = []

    def fetch(address, city, state, as_of):
        seen.append(as_of)
        if address == '2 B St':
            raise RuntimeError('blocked')
        return 'frame'

    def estimate(frame, **k):
        return {'arv_estimate': 33000000, 'confidence': 'MEDIUM', 'comp_count': 4}

    out = backtest_comps.run_backtest(subjects, fetch, estimate)
    assert seen == [date(2026, 10, 1), date(2026, 10, 2)]
    assert out[0]['estimate'] == 330000 and out[0]['ratio'] == 1.1
    assert out[1]['confidence'] == 'ERROR' and out[1]['estimate'] == 0
