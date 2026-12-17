import pytest

from backend.alerts.formatter import format_change_alert
from backend.lib import db
from backend.scout import cron, scorer


STORED = {'id': 'p1', 'apn': '1', 'address': '1 A St', 'distress_type': 'tax_delinquent', 'last_list_price': 25000000}


@pytest.mark.parametrize('stored,incoming,labels,label,expected', [
    (None, {'apn': '1'}, set(), 'csv:tax', 'new'),
    (STORED, {'apn': '1'}, {'csv:tax'}, 'csv:vacant', 'stacked'),
    (STORED, {'apn': '1', 'distress_type': 'nts_filed'}, {'csv:tax'}, 'csv:tax', 'status_changed'),
    (STORED, {'apn': '1', 'last_list_price': 23000000}, {'csv:tax'}, 'csv:tax', 'status_changed'),
    (STORED, {'apn': '1', 'distress_type': 'tax_delinquent'}, {'csv:tax'}, 'csv:tax', 'updated'),
    (STORED, {'apn': '1'}, set(), None, 'updated'),
])
def test_list_delta(stored, incoming, labels, label, expected):
    assert db.list_delta(stored, incoming, labels, label) == expected


def test_merge_counts_lists_and_marks_stacked(monkeypatch):
    monkeypatch.setattr(cron, 'get_property_by_apn', lambda apn: dict(STORED))
    monkeypatch.setattr(cron, 'get_property_source_labels', lambda pid: {'csv:tax_2026-11', 'csv:absentee'})
    row = cron.merge_stored_rows([{'apn': '1', 'distress_type': 'vacant'}], 'csv:vacant_2026-12')[0]
    assert row['source_count'] == 3 and row['last_delta'] == 'stacked'
    assert row['_source_label'] == 'csv:vacant_2026-12'


def test_source_lookup_failure_still_merges(monkeypatch):
    monkeypatch.setattr(cron, 'get_property_by_apn', lambda apn: dict(STORED))
    monkeypatch.setattr(cron, 'get_property_source_labels', lambda pid: (_ for _ in ()).throw(RuntimeError('down')))
    row = cron.merge_stored_rows([{'apn': '1'}], 'csv:tax')[0]
    assert row['source_count'] == 1 and row['last_delta'] == 'stacked'


def test_source_label_from_file_name():
    assert cron.source_label_for('/data/Tax_Delinquent_2026-12.csv') == 'csv:tax_delinquent_2026-12'
    assert cron.source_label_for(None) is None


@pytest.mark.parametrize('count,points', [(None, 0), (1, 0), (2, 10), (3, 20), (7, 20), (True, 0)])
def test_stacking_points(count, points):
    assert scorer._stacking_points({'source_count': count}) == points


def test_stacking_raises_motivation():
    base = {'distress_type': 'absentee_owner'}
    assert scorer._motivation_score({**base, 'source_count': 3}) == scorer._motivation_score(base) + 20


def test_change_alert_only_for_stacked_or_changed(monkeypatch):
    sent = []
    monkeypatch.setattr(cron, 'ALERT_PHONE', '+12095550200')
    monkeypatch.setattr(cron, 'send_sms', lambda **kw: sent.append(kw) or True)
    assert cron.send_change_alert({'last_delta': 'updated'}) is None
    assert cron.send_change_alert({'last_delta': 'stacked', 'address': '1 A St', 'source_count': 3, 'distress_score': 70}) is True
    assert 'STACKED 70/100' in sent[0]['body'] and 'on 3 lists' in sent[0]['body']


def test_change_alert_text():
    body = format_change_alert({'last_delta': 'status_changed', 'address': '1 A St', 'city': 'Stockton', 'distress_type': 'nts_filed', 'source_count': 1})
    assert body.startswith('CHANGED 0/100') and 'Nts Filed | on 1 list\n' in body


def test_record_property_source_upserts_by_pair(monkeypatch):
    calls = []

    class Q:
        def upsert(self, payload, on_conflict=None):
            calls.append((payload, on_conflict))
            return self

        def execute(self):
            return None

    monkeypatch.setattr(db, '_get_client', lambda: type('C', (), {'table': lambda self, name: Q()})())
    db.record_property_source('p1', 'csv:tax', 'tax_delinquent')
    db.record_property_source('', 'csv:tax', None)
    assert len(calls) == 1 and calls[0][1] == 'property_id,source_label'
    assert calls[0][0]['source_label'] == 'csv:tax'
