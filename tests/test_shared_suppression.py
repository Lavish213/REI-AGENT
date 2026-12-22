import pytest

from backend.lib import db

SECRET = 'p' * 48
HEADER = 'x-shared-suppression-secret'


class FakeDnc:
    def __init__(self, phones=(), fail=False, drop=False):
        self.phones = set(phones)
        self.fail = fail
        self.drop = drop
        self.events = []
        self.upserts = []

    def table(self, name):
        return FakeQuery(self, name)


class FakeQuery:
    def __init__(self, store, name):
        self.store = store
        self.name = name
        self.filter = None
        self.write = None

    def select(self, *_):
        return self

    def in_(self, column, values):
        self.filter = set(values)
        return self

    def eq(self, column, value):
        self.filter = {value}
        return self

    def limit(self, _):
        return self

    def upsert(self, rows, on_conflict=None):
        self.write = ('upsert', rows)
        return self

    def insert(self, row):
        self.write = ('insert', row)
        return self

    def execute(self):
        if self.store.fail:
            raise ConnectionError('database offline')

        if self.write and self.write[0] == 'upsert':
            self.store.upserts.append(self.write[1])
            if not self.store.drop:
                self.store.phones.update(row['phone'] for row in self.write[1])
            return Response([])
        if self.write and self.write[0] == 'insert':
            self.store.events.append(self.write[1])
            return Response([{'id': 'event-1'}])
        return Response([{'id': 'x', 'phone': phone} for phone in self.store.phones & (self.filter or set())])


class Response:
    def __init__(self, data):
        self.data = data


@pytest.fixture
def store(monkeypatch):
    fake = FakeDnc({'+12095550101'})
    monkeypatch.setattr(db, '_get_client', lambda: fake)
    monkeypatch.delenv('CONTACT_SUPPRESSION_PATH', raising=False)
    monkeypatch.setenv('TENANT_ID', '00000000-0000-0000-0000-000000000001')
    return fake


@pytest.fixture
def client(monkeypatch, store):
    from fastapi.testclient import TestClient

    from backend.api.main import app
    monkeypatch.setenv('SHARED_SUPPRESSION_SECRET', SECRET)
    monkeypatch.setenv('SOURCE_COMMAND_SECRET', 's' * 48)
    return TestClient(app)


class TestPartnerAuthentication:
    @pytest.mark.parametrize('path', ['/api/suppression/check', '/api/suppression/record'])
    def test_no_credential_is_refused(self, client, path):
        assert client.post(path, json={}).status_code == 401

    def test_a_wrong_secret_is_refused(self, client):
        response = client.post('/api/suppression/check', json={'phones': ['+12095550101']}, headers={HEADER: 'q' * 48})
        assert response.status_code == 401

    def test_the_dashboard_secret_does_not_open_the_suppression_link(self, client):
        response = client.post('/api/suppression/check', json={'phones': ['+12095550101']}, headers={HEADER: 's' * 48, 'x-source-command-secret': 's' * 48})
        assert response.status_code == 401

    def test_a_short_secret_is_refused_even_when_it_matches(self, client, monkeypatch):
        monkeypatch.setenv('SHARED_SUPPRESSION_SECRET', 'short')
        response = client.post('/api/suppression/check', json={'phones': ['+12095550101']}, headers={HEADER: 'short'})
        assert response.status_code == 401

    def test_an_unset_secret_fails_closed(self, client, monkeypatch):
        monkeypatch.delenv('SHARED_SUPPRESSION_SECRET')
        response = client.post('/api/suppression/check', json={'phones': ['+12095550101']}, headers={HEADER: ''})
        assert response.status_code == 401


class TestCheck:
    def test_a_listed_number_is_suppressed(self, client):
        response = client.post('/api/suppression/check', json={'phones': ['(209) 555-0101']}, headers={HEADER: SECRET})
        assert response.status_code == 200
        assert response.json() == {'suppressed': True}

    def test_any_listed_number_in_the_set_suppresses(self, client):
        response = client.post('/api/suppression/check', json={'phones': ['+12095550199', '+12095550101']}, headers={HEADER: SECRET})
        assert response.json() == {'suppressed': True}

    def test_an_unlisted_number_is_not_suppressed(self, client):
        response = client.post('/api/suppression/check', json={'phones': ['+12095550199']}, headers={HEADER: SECRET})
        assert response.json() == {'suppressed': False}

    def test_a_database_outage_is_503_never_a_clear_answer(self, client, store):
        store.fail = True
        response = client.post('/api/suppression/check', json={'phones': ['+12095550199']}, headers={HEADER: SECRET})
        assert response.status_code == 503

    @pytest.mark.parametrize('phones', [[], ['not a phone'], ['+1209555010x'], ['+12095550101'] * 6])
    def test_invalid_input_is_rejected(self, client, phones):
        response = client.post('/api/suppression/check', json={'phones': phones}, headers={HEADER: SECRET})
        assert response.status_code == 422


class TestRecord:
    def test_a_new_number_is_added_with_an_event(self, client, store):
        response = client.post('/api/suppression/record', json={'phones': ['209-555-0102'], 'reason': 'verbal_stop_request', 'source': 'sophia-agent'}, headers={HEADER: SECRET})
        assert response.status_code == 200
        assert response.json() == {'recorded': 1, 'added': 1}
        assert '+12095550102' in store.phones
        assert store.upserts[0][0]['tenant_id'] == '00000000-0000-0000-0000-000000000001'
        assert store.events[0]['contact_point'] == '+12095550102'
        assert store.events[0]['source'] == 'sophia-agent'
        assert store.events[0]['action'] == 'suppressed'

    def test_replaying_a_known_number_writes_no_new_event(self, client, store):
        response = client.post('/api/suppression/record', json={'phones': ['+12095550101'], 'reason': 'sync', 'source': 'sophia-agent'}, headers={HEADER: SECRET})
        assert response.json() == {'recorded': 1, 'added': 0}
        assert store.events == []
        assert store.upserts == []

    def test_a_write_that_does_not_persist_is_503(self, client, store):
        store.drop = True
        response = client.post('/api/suppression/record', json={'phones': ['+12095550103'], 'reason': 'sync', 'source': 'sophia-agent'}, headers={HEADER: SECRET})
        assert response.status_code == 503

    def test_a_database_outage_is_503(self, client, store):
        store.fail = True
        response = client.post('/api/suppression/record', json={'phones': ['+12095550103'], 'reason': 'sync', 'source': 'sophia-agent'}, headers={HEADER: SECRET})
        assert response.status_code == 503

    def test_the_new_number_is_then_reported_as_suppressed(self, client):
        client.post('/api/suppression/record', json={'phones': ['+12095550104'], 'reason': 'sync', 'source': 'sophia-agent'}, headers={HEADER: SECRET})
        response = client.post('/api/suppression/check', json={'phones': ['+12095550104']}, headers={HEADER: SECRET})
        assert response.json() == {'suppressed': True}

    def test_batches_over_one_hundred_are_rejected(self, client):
        phones = [f'+1209555{index:04d}' for index in range(101)]
        response = client.post('/api/suppression/record', json={'phones': phones, 'reason': 'sync', 'source': 'sophia-agent'}, headers={HEADER: SECRET})
        assert response.status_code == 422

    def test_a_journal_is_staged_when_configured(self, client, monkeypatch, tmp_path):
        monkeypatch.setenv('CONTACT_SUPPRESSION_PATH', str(tmp_path / 'journal.sqlite3'))
        client.post('/api/suppression/record', json={'phones': ['+12095550105'], 'reason': 'sync', 'source': 'sophia-agent'}, headers={HEADER: SECRET})
        assert db.local_phone_suppressed('+12095550105') is True
