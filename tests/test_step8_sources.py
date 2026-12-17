import pytest

from backend.scout import assessor_signals, scorer, sources, trustee_notices
from backend.scout.scoring_config import SCORE_VERSION

NOTICE_PAGE = """
<p>NOTICE OF TRUSTEE'S SALE T.S. No. CA-26-118842 APN: 117-230-14 YOU ARE IN DEFAULT UNDER A
DEED OF TRUST. Date of Sale: 01/22/2027 at 10:00 AM. Place of Sale: Main entrance, 222 E Weber
Ave, Stockton. Amount of unpaid balance and other charges: $246,318.77. The street address and
other common designation of the real property: 1342 W Poplar St, Stockton, CA 95203</p>
<p>NOTICE OF TRUSTEE SALE TS# 2026-0091 A.P.N. No. 145-061-07 Date and Time of Sale: February 3, 2027
at 9:00 AM. Estimated unpaid balance: $118,900. Property Address: 88 Oak Ave, Lodi, CA</p>
<p>NOTICE OF TRUSTEE'S SALE with no parcel number at all</p>
"""


def test_parse_notices_reads_apn_date_amount_address():
    first, second = trustee_notices.parse_notices(NOTICE_PAGE)
    assert first == {'apn': '11723014', 'ts_number': 'CA-26-118842', 'sale_date': '2027-01-22',
                     'unpaid_cents': 24631877, 'address': '1342 W Poplar St', 'city': 'Stockton', 'zip': '95203'}
    assert second['apn'] == '14506107' and second['sale_date'] == '2027-02-03'
    assert second['unpaid_cents'] == 11890000 and second['city'] == 'Lodi' and 'zip' not in second


def test_parse_notices_handles_junk():
    assert trustee_notices.parse_notices('') == []
    assert trustee_notices.parse_notices(None) == []
    assert trustee_notices.parse_notices('no notices here 117-230-14') == []


def test_notice_becomes_nts_property_and_parcel_data_wins():
    notice = trustee_notices.parse_notices(NOTICE_PAGE)[0]
    prop = trustee_notices.to_property(notice, {'apn': '11723014', 'address': '1342 W Poplar St', 'city': 'Stockton', 'owner_name': 'Doe'}, '2026-12-17')
    assert prop['distress_type'] == 'nts_filed' and prop['auction_date'] == '2027-01-22'
    assert prop['nts_date'] == '2026-12-17' and prop['lien_amount'] == 24631877 and prop['owner_name'] == 'Doe'
    bare = trustee_notices.to_property(notice, None, '2026-12-17')
    assert bare['address'] == '1342 W Poplar St' and bare['zip'] == '95203'


def test_run_trustee_notices_saves_but_waits_for_approval(monkeypatch):
    from backend.lib import db
    from backend.scout import cron
    saved, leads = [], []
    monkeypatch.setattr(cron, 'get_property_by_apn', lambda apn: None)
    monkeypatch.setattr(cron, 'record_property_source', lambda *a: None)
    monkeypatch.setattr(scorer, '_compute_arv', lambda prop: None)
    monkeypatch.setattr(db, 'upsert_property', lambda prop: saved.append(prop) or f"p{len(saved)}")
    monkeypatch.setattr(db, 'get_lead_by_property', lambda pid: None)
    monkeypatch.setattr(db, 'insert_lead', lambda pid: leads.append(pid) or 'l1')
    report = trustee_notices.run_trustee_notices(['https://x'], fetch=lambda u: NOTICE_PAGE, lookup=lambda apn: None)
    assert report['notices'] == 2 and report['saved'] == 2 and leads == []
    assert all(p['_source_label'] == 'nots_newspaper' for p in saved)
    assert trustee_notices.run_trustee_notices([])['pages'] == 0


def test_configured_urls_https_only(monkeypatch):
    monkeypatch.setenv('TRUSTEE_NOTICE_URLS', 'https://a.example/n, http://b.example, ,https://c.example')
    assert trustee_notices.configured_urls() == ['https://a.example/n', 'https://c.example']


@pytest.mark.parametrize('land,improvement,ratio', [(70000, 30000, 0.7), (10, 90, 0.1), (0, 0, None), (None, 5, None), (True, 5, None)])
def test_land_ratio(land, improvement, ratio):
    assert assessor_signals.land_ratio({'LAND_VALUE': land, 'IMPROVEMENT_VALUE': improvement}) == ratio


def test_apply_signals_flags_high_land_ratio():
    prop = assessor_signals.apply_signals({}, {'LAND_VALUE': 80000, 'IMPROVEMENT_VALUE': 20000}, 4)
    assert prop == {'land_ratio': 0.8, 'high_land_ratio': True, 'owner_parcel_count': 4}


def test_owner_parcel_count_queries_and_escapes():
    seen = {}

    class Resp:
        def raise_for_status(self): pass
        def json(self): return {'count': 3}

    class Client:
        def get(self, url, params=None, timeout=None):
            seen.update(params)
            return Resp()

    assert assessor_signals.owner_parcel_count("o'brien  family trust", Client(), 'u') == 3
    assert seen['where'] == "OWNENAME='O''BRIEN FAMILY TRUST'" and seen['returnCountOnly'] == 'true'
    assert assessor_signals.owner_parcel_count('COUNTY OF SAN JOAQUIN', Client(), 'u') is None
    assert assessor_signals.owner_parcel_count(None, Client(), 'u') is None


def test_new_signals_score_and_bump_version():
    base = {'distress_type': 'absentee_owner'}
    assert scorer._motivation_score({**base, 'owner_parcel_count': 3, 'high_land_ratio': True}) == scorer._motivation_score(base) + 30
    assert scorer._motivation_score({**base, 'owner_parcel_count': 1}) == scorer._motivation_score(base)
    assert SCORE_VERSION.endswith('.v2')


def test_nots_source_needs_attorney():
    assert sources.status('nots_newspaper') == sources.PENDING_ATTORNEY


def test_eviction_candidate_keeps_parties_out_of_address(monkeypatch):
    from backend.scout import eviction_scraper
    html = '<table><tr><th>h</th></tr><tr><td>STK-CV-UD-2026-1</td><td>Unlawful Detainer</td><td>12/01/2026</td><td>Smith v. Jones</td></tr></table>'

    class Resp:
        text = html
        def raise_for_status(self): pass

    class Client:
        def __init__(self, *a, **k): pass
        def __enter__(self): return self
        def __exit__(self, *a): return False
        def get(self, url): return Resp()

    monkeypatch.setattr(eviction_scraper.httpx, 'Client', Client)
    lead = eviction_scraper.scrape_eviction_filings()[0]
    assert 'address' not in lead and lead['parties'] == 'Smith v. Jones'
    assert lead['source_ref'] == 'STK-CV-UD-2026-1'
