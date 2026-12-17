import io

import pytest

from backend.lib import db
from backend.scout import cron
from backend.scout.parser import parse_csv

TAX_LIST = 'APN,Address,City,Lead Type,Tax Delinquent Amount,Equity %,NOD Date\n12345678,1 A St,Stockton,Tax Delinquent,"$8,400",65,2026-10-01\n'
VACANT_LIST = 'APN,Address,City,Lead Type\n12345678,1 A St,Stockton,Vacant\n'


class Query:
    def __init__(self, store, writes):
        self.store, self.writes, self.op, self.payload = store, writes, 'select', None

    def select(self, *_):
        return self

    def eq(self, _col, value):
        self.apn = value
        return self

    def limit(self, _):
        return self

    def upsert(self, payload, on_conflict=None):
        self.op, self.payload = 'upsert', payload
        return self

    def execute(self):
        if self.op == 'upsert':
            row = {**self.store.get(self.payload['apn'], {'id': 'p1'}), **self.payload}
            self.store[self.payload['apn']] = row
            self.writes.append(self.payload)
            return type('R', (), {'data': [row]})()
        row = self.store.get(getattr(self, 'apn', None))
        return type('R', (), {'data': [dict(row)] if row else []})()


class Client:
    def __init__(self):
        self.store, self.writes = {}, []

    def table(self, _name):
        return Query(self.store, self.writes)


@pytest.fixture
def client(monkeypatch):
    c = Client()
    monkeypatch.setattr(db, '_get_client', lambda: c)
    return c


def import_list(text):
    rows = cron.merge_stored_rows(parse_csv(io.StringIO(text)))
    for row in rows:
        db.upsert_property(row)
    return rows


def test_second_list_keeps_first_lists_data(client, monkeypatch):
    monkeypatch.setattr(cron, 'get_property_by_apn', db.get_property_by_apn)
    import_list(TAX_LIST)
    merged = import_list(VACANT_LIST)[0]
    stored = client.store['12345678']
    assert stored['tax_delinquent_amount'] == 840000
    assert stored['equity_pct'] == 65 and stored['nod_date'] == '2026-10-01'
    assert stored['distress_type'] == 'tax_lien'  # stronger than vacant
    assert merged['tax_delinquent_amount'] == 840000  # scoring sees both lists


def test_blank_values_never_written(client):
    db.upsert_property({'apn': '1', 'address': '1 A St', 'owner_name': '', 'beds': None, 'zip': '  '})
    assert client.writes[0] == {'apn': '1', 'address': '1 A St'}


def test_disqualified_reason_can_still_be_cleared(client):
    db.upsert_property({'apn': '1', 'disqualified_reason': None, 'deal_viable': True})
    assert client.writes[0]['disqualified_reason'] is None


def test_zero_and_false_are_kept(client):
    db.upsert_property({'apn': '1', 'vacant': False, 'lien_amount': 0})
    assert client.writes[0]['vacant'] is False and client.writes[0]['lien_amount'] == 0


def test_upsert_keeps_stronger_stored_distress(client):
    client.store['1'] = {'id': 'p1', 'apn': '1', 'distress_type': 'nts_filed'}
    db.upsert_property({'apn': '1', 'distress_type': 'absentee_owner'})
    assert client.writes[0]['distress_type'] == 'nts_filed'
    db.upsert_property({'apn': '1', 'distress_type': 'unknown'})
    assert client.writes[1]['distress_type'] == 'nts_filed'


def test_upsert_upgrades_to_stronger_incoming_distress(client):
    client.store['1'] = {'id': 'p1', 'apn': '1', 'distress_type': 'vacant'}
    db.upsert_property({'apn': '1', 'distress_type': 'pre_foreclosure'})
    assert client.writes[0]['distress_type'] == 'pre_foreclosure'


@pytest.mark.parametrize('current,incoming,expected', [
    (None, 'unknown', 'unknown'),
    ('unknown', 'vacant', 'vacant'),
    ('probate', 'divorce', 'probate'),
    ('vacant', 'some_new_tag', 'vacant'),
    ('unknown', 'some_new_tag', 'some_new_tag'),
])
def test_stronger_distress_type(current, incoming, expected):
    assert db.stronger_distress_type(current, incoming) == expected


def test_lookup_failure_falls_back_to_incoming(monkeypatch):
    monkeypatch.setattr(cron, 'get_property_by_apn', lambda apn: (_ for _ in ()).throw(RuntimeError('db down')))
    rows = cron.merge_stored_rows([{'apn': '1', 'address': '1 A St'}])
    assert rows == [{'apn': '1', 'address': '1 A St'}]


def test_merge_drops_timestamps_and_keeps_private_keys():
    merged = db.merge_with_stored({'apn': '1', '_owner_phone': None, 'beds': 3}, {'id': 'p1', 'apn': '1', 'beds': 2, 'updated_at': 'x', 'created_at': 'y'})
    assert merged == {'id': 'p1', 'apn': '1', 'beds': 3, '_owner_phone': None}
