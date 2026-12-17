from datetime import datetime, timedelta, timezone

import pytest

from backend.lib import db
from backend.scout import cron, scorer, tax_scraper

AUCTION_TEXT = """San Joaquin County Updated 12/4/26
Tax Sale List - March 17-18, 2027
Item Number Number Default Number Assessee Situs Minimum Bid Comments
1 005-250-260-000 DEF-210-000-038 CARROLL, MARY R 24356 N KENNEFICK RD $ 4 9,500.00
2 005-360-100-000 DEF-210-000-044 SINGH SHELLEY SHALENDRA 24498 N LEADSTONE DR $ 1 3,000.00 Redeemed 9/30/26
5 027-150-130-000 DEF-210-003-772 GONZALES ERNEST N & KAREN SWINGLE 2023 CORBIN LN $ 4 ,500.00
6 027-150-200-000 DEF-210-000-150 BERENDT, DOROTHY M EST 2001 W TOKAY ST $ 7,500.00
"""

DEFAULT_TEXT = """PROPERTY TAX DEFAULT (DELINQUENT) LIST
The real properties listed below were declared to be in tax-default at 12:01 a.m. on July 1, 2025, by 192-260-070-000 BHARDWAJ ABHISHEK & SHARMA SUMAN $7,175.02 109-090-070-000 CRUZ BILIALDO & GOMEZ $462.13
operation of law pursuant to Revenue and Taxation Code section 3436. 196-080-260-000 BHINDER BHAJAN SINGH ETAL $3,349.72 DENISSE ALEJANDRA CRUZ
248-020-140-000 CYPRESS EQUITIES GROUP V LP $29,085.92
"""

PARCEL = {
    'APN': '02715020', 'APN_DASH': '027-150-20', 'SITUSADDRESS': '2001 W TOKAY ST LODI', 'SITUSCITYNAME': 'LODI', 'SITUSZIP': '95242',
    'OWNENAME': 'BERENDT, DOROTHY M EST', 'MAILADDRESS': '2001 W TOKAY ST LODI CA 95242-3640', 'BEDROOMS': 4, 'BATHROOM_WHOLE': 2,
    'BATHROOM_HALF': 1, 'TOTALLIV_AREA': 1620, 'YEAR_BUILT': '1964', 'LAND_VALUE': 17748, 'IMPROVEMENT_VALUE': 61493,
}


def test_auction_list_parses_four_part_parcels_bids_and_skips_redeemed():
    entries = tax_scraper.parse_tax_list(AUCTION_TEXT, 'auction')
    assert [entry['apn'] for entry in entries] == ['005-250-260-000', '027-150-130-000', '027-150-200-000']
    assert [entry['amount_cents'] for entry in entries] == [4950000, 450000, 750000]
    assert {entry['sale_date'] for entry in entries} == {'2027-03-17'}


def test_default_list_parses_two_column_rows_with_redemption_amounts():
    entries = tax_scraper.parse_tax_list(DEFAULT_TEXT, 'default')
    assert [(entry['apn'], entry['amount_cents']) for entry in entries] == [
        ('192-260-070-000', 717502), ('109-090-070-000', 46213), ('196-080-260-000', 334972), ('248-020-140-000', 2908592),
    ]
    assert all(entry['sale_date'] is None for entry in entries)


@pytest.mark.parametrize('dashed,expected', [
    ('027-150-200-000', '02715020'), ('005-250-260-000', '00525026'),
    ('027-150-201-000', None), ('027-150-200-001', None), ('027-150-20', None), ("027-150-200-000' OR 1=1", None),
])
def test_county_list_parcel_maps_to_map_service_parcel(dashed, expected):
    assert tax_scraper.map_apn(dashed) == expected


def test_pdf_links_only_take_the_named_lists():
    html = '<a href="/docs/auction/auction-list-(12-4-2026).pdf?x=1">list</a><a href="https://www.sjgov.org/docs/excess-proceeds/tax-sale-results-march-2026.pdf">results</a>'
    assert tax_scraper._fetch_pdf_links(html) == ['https://www.sjgov.org/docs/auction/auction-list-(12-4-2026).pdf?x=1']
    announcements = '<a href="/docs/notice-of-property-tax-default-(delinquent)-listb7.pdf">d</a><a href="/docs/notice-of-unclaimed-money-2026.pdf">u</a>'
    assert tax_scraper._fetch_pdf_links(announcements, 'https://www.sanjoaquin.gov', ('property-tax-default',)) == ['https://www.sanjoaquin.gov/docs/notice-of-property-tax-default-(delinquent)-listb7.pdf']


def test_parcel_becomes_property_keyed_like_propwire_with_street_only_address():
    entry = {'apn': '027-150-200-000', 'kind': 'auction', 'amount_cents': 750000, 'sale_date': '2027-03-17'}
    prop = tax_scraper._to_property(PARCEL, '02715020', entry)
    assert prop['apn'] == '027-150-200-000'
    assert prop['address'] == '2001 W Tokay St' and prop['city'] == 'Lodi' and prop['zip'] == '95242'
    assert prop['beds'] == 4 and prop['baths'] == 2.5 and prop['sqft'] == 1620 and prop['year_built'] == 1964
    assert prop['absentee_owner'] is False
    assert prop['auction_date'] == '2027-03-17' and prop['auction_opening_bid'] == 750000
    assert prop['assessed_total_value'] == (17748 + 61493) * 100
    assert 'tax_delinquent_amount' not in prop


def test_default_entry_records_amount_and_absentee_owner():
    parcel = {**PARCEL, 'MAILADDRESS': '901 S CHEROKEE LN LODI CA 95240'}
    prop = tax_scraper._to_property(parcel, '02715020', {'apn': '027-150-200-000', 'kind': 'default', 'amount_cents': 717502, 'sale_date': None})
    assert prop['absentee_owner'] is True and prop['tax_delinquent_amount'] == 717502
    assert 'auction_date' not in prop


def house(**extra):
    base = {'apn': '1', 'address': '2001 W Tokay St', 'city': 'Lodi', 'state': 'CA', 'beds': 3, 'baths': 2, 'sqft': 1400,
            'year_built': 1965, 'distress_type': 'tax_delinquent', 'absentee_owner': False}
    base.update(extra)
    return base


def test_tax_default_alone_now_counts_toward_motivation():
    assert scorer._motivation_score(house()) >= 30
    assert scorer._motivation_score(house(distress_type='absentee_owner', absentee_owner=False)) < scorer._motivation_score(house())


def test_upcoming_tax_auction_scores_like_a_scheduled_sale_but_past_one_does_not():
    soon = (datetime.now(timezone.utc) + timedelta(days=90)).date().isoformat()
    past = (datetime.now(timezone.utc) - timedelta(days=30)).date().isoformat()
    assert scorer._motivation_score(house(auction_date=soon)) >= scorer._motivation_score(house()) + 55
    assert scorer._motivation_score(house(auction_date=past)) < scorer._motivation_score(house(auction_date=soon))
    assert scorer._motivation_score(house(auction_date='not a date')) == scorer._motivation_score(house())


def test_scoring_without_comps_never_calls_the_comp_lookup(monkeypatch):
    monkeypatch.setattr(scorer, '_compute_arv', lambda prop: pytest.fail('comp lookup used'))
    prop = house()
    scorer.calculate_distress_score(prop, lookup_comps=False)
    assert prop['estimated_arv'] is None and prop['arv_confidence'] == 'needs_comps'


def test_scoring_without_comps_keeps_a_stored_valuation(monkeypatch):
    monkeypatch.setattr(scorer, '_compute_arv', lambda prop: pytest.fail('comp lookup used'))
    prop = house(estimated_arv=40000000, arv_confidence='realtyapi_medium')
    scorer.calculate_distress_score(prop, lookup_comps=False)
    assert prop['estimated_arv'] == 40000000 and prop['mao'] == 40000000 * 70 // 100 - 2500000


@pytest.fixture
def tax_run(monkeypatch):
    soon = (datetime.now(timezone.utc) + timedelta(days=90)).date().isoformat()
    scraped = [
        house(apn='027-150-200-000', auction_date=soon),
        house(apn='999-000-010-000', beds=None),
        house(apn='111-222-330-000', distress_type='tax_delinquent', tax_delinquent_amount=46213),
    ]
    saved, leads = [], []
    monkeypatch.setattr(tax_scraper, 'scrape_tax_delinquent', lambda: [dict(row) for row in scraped])
    monkeypatch.setattr(db, 'get_properties_by_apns', lambda apns: {'111-222-330-000': {'apn': '111-222-330-000', 'free_and_clear': True, 'vacant': True, 'absentee_owner': True}})
    def save(prop):
        prop['id'] = 'id-' + prop['apn']
        saved.append(prop)
        return prop['id']
    monkeypatch.setattr(cron, 'upsert_property', save)
    monkeypatch.setattr(cron, 'get_lead_by_property', lambda property_id: None)
    monkeypatch.setattr(cron, 'insert_lead', lambda property_id: leads.append(property_id) or 'lead-' + property_id)
    monkeypatch.setattr(scorer, '_compute_arv', lambda prop: pytest.fail('comp lookup used'))
    monkeypatch.delenv('REALESTATEAPI_KEY', raising=False)
    return saved, leads


def test_tax_run_saves_every_parcel_and_leads_only_viable_motivated_ones(tax_run):
    saved, leads = tax_run
    result = cron.run_tax_scraper()
    assert result['scraped'] == 3 and result['upserted'] == 3 and result['viable'] == 2
    assert set(leads) == {'id-027-150-200-000', 'id-111-222-330-000'}
    merged = next(prop for prop in saved if prop['apn'] == '111-222-330-000')
    assert merged['free_and_clear'] is True and merged['vacant'] is True and merged['distress_type'] == 'tax_delinquent'
    assert result['status'] == 'ok'


def test_tax_run_does_not_send_alerts_or_start_speed_to_lead(tax_run, monkeypatch):
    monkeypatch.setattr(cron, 'send_sms', lambda **kwargs: pytest.fail('alert sent'))
    from backend.alerts import speed_to_lead
    monkeypatch.setattr(speed_to_lead, 'run_speed_to_lead', lambda lead_id: pytest.fail('speed to lead started'))
    assert cron.run_tax_scraper()['leads_confirmed'] == 2


def test_tax_run_survives_a_failed_known_lookup_and_a_bad_record(tax_run, monkeypatch):
    saved, leads = tax_run
    monkeypatch.setattr(db, 'get_properties_by_apns', lambda apns: (_ for _ in ()).throw(RuntimeError('down')))
    original = cron.upsert_property
    def flaky(prop):
        if prop['apn'] == '027-150-200-000':
            raise RuntimeError('write rejected')
        return original(prop)
    monkeypatch.setattr(cron, 'upsert_property', flaky)
    result = cron.run_tax_scraper()
    assert result['record_errors'] == 1 and result['status'] == 'partial' and result['upserted'] == 2


def test_empty_scrape_reports_empty(monkeypatch):
    monkeypatch.setattr(tax_scraper, 'scrape_tax_delinquent', lambda: [])
    assert cron.run_tax_scraper()['status'] == 'empty'


def test_known_properties_are_fetched_by_apn_in_chunks(monkeypatch):
    calls = []

    class Query:
        def __init__(self):
            self.chunk = []

        def select(self, columns):
            return self

        def in_(self, column, values):
            calls.append(list(values))
            self.chunk = values
            return self

        def execute(self):
            self.data = [{'apn': value, 'vacant': True} for value in self.chunk[:1]]
            return self

    class Stub:
        def table(self, name):
            return Query()

    monkeypatch.setattr(db, '_get_client', lambda: Stub())
    found = db.get_properties_by_apns([f'{i:03d}-000-000-000' for i in range(450)] + [None, ''])
    assert [len(chunk) for chunk in calls] == [200, 200, 50]
    assert len(found) == 3
