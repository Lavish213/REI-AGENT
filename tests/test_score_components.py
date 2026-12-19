import importlib.util
import os
import random

import pytest

from backend.scout import scorer
from backend.scout.scoring_config import LABELS, MOTIVATION_WEIGHTS, SCORE_VERSION

_spec = importlib.util.spec_from_file_location('scorer_before', os.path.join(os.path.dirname(__file__), 'fixtures', 'scorer_before_components.py'))
old = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(old)

TYPES = ['nts_filed', 'pre_foreclosure', 'notice_of_default', 'tax_delinquent', 'code_violation', 'absentee_owner',
         'free_and_clear', 'vacant', 'probate', 'unknown']


def fixtures(n=400):
    rng = random.Random(11)
    for _ in range(n):
        yield {
            'distress_type': rng.choice(TYPES),
            'vacant': rng.random() < 0.3,
            'absentee_owner': rng.random() < 0.3,
            'free_and_clear': rng.random() < 0.2,
            'pre_foreclosure': rng.random() < 0.2,
            'nts_date': '2026-11-01' if rng.random() < 0.15 else None,
            'nod_date': '2026-10-01' if rng.random() < 0.2 else None,
            'tax_delinquent_amount': rng.choice([0, 0, 120000, 840000]),
            'tax_year': rng.choice([None, 2026, 2025, 2024, 2023, 2020]),
            'lien_amount': rng.choice([0, 300000, 900000]),
            'owner_mailing_state': rng.choice(['', 'CA', 'NV', 'TX']),
            'equity_pct': rng.choice([0, 20, 55, 80]),
            'last_sale_date': rng.choice([None, '2024-01-01', '2016-05-01', '2001-03-01', '1990-01-01']),
            'auction_date': '2027-01-15' if rng.random() < 0.1 else None,
            'price_reduced': rng.random() < 0.1,
            'source_count': rng.choice([None, 1, 2, 3]),
        }


CHANGED_SINCE_BASELINE = {'tax_delinquent_unknown_years', 'vacant_tax_delinquent', 'tax_auction_scheduled'}


def test_component_totals_match_previous_scorer_except_deliberate_changes():
    for prop in fixtures():
        kept = [c for c in scorer.motivation_components(dict(prop)) if c['key'] not in CHANGED_SINCE_BASELINE]
        assert min(sum(c['points'] for c in kept), 100) == old._motivation_score(dict(prop)), prop


def test_tax_delinquent_without_years_now_scores():
    assert scorer._motivation_score({'distress_type': 'tax_delinquent'}) == 15
    assert scorer._motivation_score({'tax_delinquent_amount': 120000}) == 15
    assert scorer._motivation_score({'distress_type': 'tax_delinquent', 'tax_year': 2022}) == 45


def test_every_weight_has_a_label():
    assert set(MOTIVATION_WEIGHTS) <= set(LABELS)


def test_reasons_are_top_three_by_points():
    prop = {'distress_type': 'nts_filed', 'vacant': True, 'owner_mailing_state': 'NV', 'absentee_owner': True}
    comps = scorer.motivation_components(prop)
    assert scorer.score_reasons(comps) == ['Notice of trustee sale filed', 'Vacant', 'Out-of-state owner']


def test_big_spread_leads_the_reasons():
    comps = scorer.motivation_components({'distress_type': 'vacant', 'vacant': True})
    reasons = scorer.score_reasons(comps, 31.2)
    assert reasons[0] == 'Asking 31.2% under ARV after repairs' and 'Vacant' in reasons
    assert scorer.score_reasons(comps, 5.0) == ['Vacant']


def test_scoring_stores_components_reasons_and_version(monkeypatch):
    monkeypatch.setattr(scorer, '_compute_arv', lambda prop: None)
    prop = {'apn': '1', 'address': '1 A St', 'city': 'Stockton', 'distress_type': 'tax_delinquent', 'tax_year': 2022,
            'property_type': 'Single Family Residence', 'sqft': 1400, 'beds': 3}
    scorer.calculate_distress_score(prop)
    assert prop['score_version'] == SCORE_VERSION
    assert prop['score_reasons'][0] == 'Taxes unpaid 3+ years'
    assert sum(c['points'] for c in prop['score_components']) >= prop['motivation_score']


def test_lead_alert_lists_reasons():
    from backend.alerts.formatter import format_lead_alert
    body = format_lead_alert({'address': '1 A St', 'distress_type': 'vacant', 'score_reasons': ['Vacant', 'Absentee owner']})
    assert body.endswith('Why: Vacant · Absentee owner')
    assert 'Why' not in format_lead_alert({'address': '1 A St', 'distress_type': 'vacant'})
