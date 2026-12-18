import os

import pytest

from backend.scout import sources


def test_every_source_has_a_known_status_and_fields():
    for key, source in sources.SOURCES.items():
        assert source['status'] in sources.STATUSES, key
        assert {'name', 'url', 'data', 'uses', 'notes'} <= set(source), key


def test_registry_doc_lists_every_source_with_its_status():
    with open(os.path.join(os.path.dirname(__file__), '..', 'docs', 'SOURCE_REGISTRY.md')) as f:
        doc = f.read()
    for key, source in sources.SOURCES.items():
        row = next(line for line in doc.splitlines() if line.startswith(f'| `{key}` |'))
        assert f"`{source['status']}`" in row


@pytest.mark.parametrize('key,allowed', [('csv_propwire', True), ('court_probate', False), ('court_divorce', False), ('nope', False)])
def test_may_create_leads(key, allowed):
    assert sources.may_create_leads(key) is allowed


def test_may_contact_checks_channel_and_status():
    assert sources.may_contact('csv_propwire', 'text')
    assert not sources.may_contact('sjgov_tax_auction', 'call')
    assert not sources.may_contact('court_probate', 'mail')


def test_court_leads_wait_for_approval(monkeypatch):
    from backend.scout import court_scraper
    from backend.lib import db
    created = []
    monkeypatch.setattr(court_scraper, 'upsert_property', lambda data: 'p1')
    monkeypatch.setattr(court_scraper, 'get_lead_by_property', lambda pid: None)
    monkeypatch.setattr(court_scraper, 'insert_lead', lambda pid: created.append(pid) or 'l1')

    class Q:
        def select(self, *a): return self
        def eq(self, *a): return self
        def limit(self, *a): return self
        def execute(self): return type('R', (), {'data': [{'id': 'p1'}]})()

    monkeypatch.setattr(db, '_get_client', lambda: type('C', (), {'table': lambda self, n: Q()})())
    case = {'case_type': 'PR', 'resolved_property': {'apn': '12345678', 'address': '1 A St'}}
    assert court_scraper.upsert_court_lead(case) is None and created == []
    monkeypatch.setitem(sources.SOURCES['court_probate'], 'status', sources.APPROVED)
    assert court_scraper.upsert_court_lead(case) == 'l1'
