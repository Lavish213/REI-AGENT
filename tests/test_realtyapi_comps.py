from datetime import datetime, timedelta, timezone

import httpx
import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient

from backend.api.routes import properties as property_routes
from backend.api.security import OperatorAuthentication
from backend.comps import realtyapi
from backend.lib import db
from tests.test_rentcast_capped import Client

SECRET = 's' * 40


class Budget:
    def __init__(self, cap=250):
        self.cap = cap
        self.calls = []
        self.finished = {}

    def reserve(self, property_id, search_zip, cap):
        if len(self.calls) >= min(cap, self.cap, 250):
            return None
        self.calls.append((property_id, search_zip))
        return len(self.calls)

    def finish(self, call_id, status, outcome):
        assert call_id not in self.finished
        self.finished[call_id] = (status, outcome)

    def usage(self):
        return {'used': len(self.calls), 'hard_cap': 250, 'window_days': 31}


@pytest.fixture
def budget(monkeypatch):
    state = Budget()
    monkeypatch.setattr(db, 'reserve_realtyapi_call', state.reserve)
    monkeypatch.setattr(db, 'finish_realtyapi_call', state.finish)
    monkeypatch.setattr(db, 'realtyapi_usage', state.usage)
    monkeypatch.setenv('REALTYAPI_ENABLED', 'true')
    monkeypatch.setenv('REALTYAPI_API_KEY', 'k' * 32)
    monkeypatch.delenv('REALTYAPI_MONTHLY_CAP', raising=False)
    monkeypatch.delenv('REALTYAPI_DAILY_LIMIT', raising=False)
    return state


@pytest.fixture
def store(monkeypatch):
    state = {'saved': [], 'marked': []}
    monkeypatch.setattr(db, 'save_realtyapi_valuation', lambda property_id, valuation, comps: state['saved'].append((property_id, valuation, comps)) or len(comps))
    monkeypatch.setattr(db, 'mark_realtyapi_result', lambda property_id, label: state['marked'].append((property_id, label)))
    return state


def subject(index=0, zip_code='95207', sqft=1400, beds=3):
    return {'id': f'p{index}', 'address': f'{index} Main St', 'city': 'Stockton', 'state': 'CA', 'zip': zip_code, 'beds': beds, 'baths': 2, 'sqft': sqft, 'deal_viable': True}


def days_ago(days):
    return (datetime.now(timezone.utc) - timedelta(days=days)).date().isoformat()


def home(index, price=420000, sqft=1400, beds=3, sold=None, street=None):
    return {'homeData': {
        'listingId': f'L{index}', 'propertyId': f'P{index}', 'beds': beds, 'baths': 2,
        'priceInfo': {'amount': str(price)}, 'sqftInfo': {'amount': sqft},
        'lastSaleData': {'lastSoldDate': sold or days_ago(20 + index)},
        'addressInfo': {'formattedStreetLine': street or f'{100 + index} Oak Ave', 'city': 'Stockton', 'state': 'CA', 'zip': '95207'},
    }}


def transport(bodies, seen=None, status=200):
    queue = list(bodies)

    def handle(request):
        if seen is not None:
            seen.append(request)
        body = queue.pop(0) if len(queue) > 1 else queue[0]
        return httpx.Response(status, json=body)
    return httpx.MockTransport(handle)


def good_body(count=6):
    return {'data': {'searchResults': [home(i, price=410000 + i * 4000, sqft=1360 + i * 15) for i in range(count)]}}


def test_disabled_by_default_sends_nothing(monkeypatch, budget):
    monkeypatch.delenv('REALTYAPI_ENABLED')
    seen = []
    with pytest.raises(realtyapi.RealtyapiDisabled):
        realtyapi.price_batch(5, transport([good_body()], seen))
    assert seen == [] and budget.calls == []
    assert realtyapi.run_scheduled() is None


def test_missing_key_disables(monkeypatch, budget):
    monkeypatch.setenv('REALTYAPI_API_KEY', ' ')
    assert realtyapi.enabled() is False


def test_parse_redfin_home_shapes():
    sale = realtyapi.parse_sale(home(1, price=455000, sqft=1500))
    assert sale['sold_price'] == 455000 and sale['sqft'] == 1500 and sale['beds'] == 3
    assert sale['address'] == '101 Oak Ave, Stockton, CA 95207'
    stamp = int(datetime(2026, 9, 1, 12, tzinfo=timezone.utc).timestamp() * 1000)
    raw = home(2)
    raw['homeData']['lastSaleData'] = {'lastSoldDate': stamp}
    raw['homeData']['priceInfo'] = {'amount': '$399,500'}
    parsed = realtyapi.parse_sale(raw)
    assert parsed['sold_date'] == '2026-09-01' and parsed['sold_price'] == 399500
    assert realtyapi.parse_sale({'homeData': {'priceInfo': {'amount': None}}}) is None
    assert realtyapi.parse_sale('junk') is None


def test_one_zip_search_prices_every_property_in_that_zip(monkeypatch, budget, store):
    seen = []
    monkeypatch.setattr(db, 'realtyapi_candidates', lambda limit: [subject(0), subject(1, sqft=1450)])
    result = realtyapi.price_batch(10, transport([good_body()], seen))
    assert len(seen) == 1 and result['api_calls'] == 1 and result['priced'] == 2
    request = seen[0]
    assert request.url.host == 'redfin.realtyapi.io' and request.url.path == '/search/bylocation'
    assert request.headers['x-realtyapi-key'] == 'k' * 32
    assert request.url.params['locationName'] == '95207' and request.url.params['searchType'] == 'Sold'
    assert request.url.params['soldWithin'] == 'Last_6_Months'
    property_id, valuation, comps = store['saved'][0]
    assert property_id == 'p0' and 4 <= len(comps) <= 8
    assert isinstance(valuation['arv'], int) and 40000000 < valuation['arv'] < 46000000
    assert valuation['confidence'] in ('medium', 'high') and valuation['sold_window'] == 'Last_6_Months'
    assert budget.finished[1] == (200, 'ok')


def test_thin_six_months_widens_to_a_year(monkeypatch, budget, store):
    seen = []
    monkeypatch.setattr(db, 'realtyapi_candidates', lambda limit: [subject()])
    recent = {'searchResults': [home(i) for i in range(2)]}
    year = {'searchResults': [home(i) for i in range(2)] + [home(10 + i, sold=days_ago(200 + i)) for i in range(4)]}
    result = realtyapi.price_batch(1, transport([recent, year], seen))
    assert [request.url.params['soldWithin'] for request in seen] == ['Last_6_Months', 'Last_1_Year']
    assert result['priced'] == 1 and store['saved'][0][1]['sold_window'] == 'Last_1_Year'


def test_too_few_comps_are_marked_thin_not_priced(monkeypatch, budget, store):
    monkeypatch.setattr(db, 'realtyapi_candidates', lambda limit: [subject()])
    body = {'searchResults': [home(0), home(1, sqft=3000), home(2, beds=6)]}
    result = realtyapi.price_batch(1, transport([body]))
    assert result['thin_comps'] == 1 and result['priced'] == 0 and store['saved'] == []
    assert store['marked'] == [('p0', 'realtyapi_thin_comps')]


def test_subject_own_sale_and_mismatched_homes_are_excluded():
    sales = [realtyapi.parse_sale(home(0, street='0 Main St'))] + [realtyapi.parse_sale(home(i)) for i in range(1, 4)]
    sales.append(realtyapi.parse_sale(home(9, sqft=2400)))
    sales.append(realtyapi.parse_sale(home(8, beds=1)))
    sales.append(realtyapi.parse_sale(home(7, sold=days_ago(400))))
    chosen = realtyapi.select_comps(subject(), sales, 183)
    assert [sale['sale_id'].split(':')[0] for sale in chosen] == ['L1', 'L2', 'L3']


def test_embedded_not_found_is_no_data(monkeypatch, budget, store):
    monkeypatch.setattr(db, 'realtyapi_candidates', lambda limit: [subject()])
    result = realtyapi.price_batch(1, transport([{'message': '404: location not found'}]))
    assert result['no_data'] == 1 and store['marked'] == [('p0', 'realtyapi_no_data')]
    assert set(budget.finished.values()) == {(200, 'no_data')}


@pytest.mark.parametrize('status', [401, 402, 403, 429])
def test_refusal_stops_the_batch(monkeypatch, budget, store, status):
    seen = []
    monkeypatch.setattr(db, 'realtyapi_candidates', lambda limit: [subject(0, '95201'), subject(1, '95202')])
    result = realtyapi.price_batch(2, transport([{}], seen, status=status))
    assert len(seen) == 1 and result['stopped'] and store['saved'] == [] and store['marked'] == []
    assert budget.finished[1] == (status, 'error')


def test_embedded_refusal_stops_the_batch(monkeypatch, budget, store):
    seen = []
    monkeypatch.setattr(db, 'realtyapi_candidates', lambda limit: [subject(0, '95201'), subject(1, '95202')])
    result = realtyapi.price_batch(2, transport([{'message': '401: invalid key'}], seen))
    assert len(seen) == 1 and result['stopped'] and result['priced'] == 0


def test_budget_exhaustion_stops_without_marking(monkeypatch, budget, store):
    budget.cap = 2
    seen = []
    monkeypatch.setattr(db, 'realtyapi_candidates', lambda limit: [subject(i, f'9520{i}') for i in range(5)])
    result = realtyapi.price_batch(5, transport([good_body()], seen))
    assert len(seen) == 2 and result['priced'] == 2 and result['stopped'] == 'budget_exhausted'
    assert store['marked'] == []


def test_monthly_cap_is_bounded(monkeypatch):
    monkeypatch.setenv('REALTYAPI_MONTHLY_CAP', '9999')
    assert realtyapi.monthly_cap() == 250
    monkeypatch.setenv('REALTYAPI_MONTHLY_CAP', 'lots')
    assert realtyapi.monthly_cap() == 0
    monkeypatch.setenv('REALTYAPI_DAILY_LIMIT', '5000')
    assert realtyapi.daily_limit() == 100


def test_implausible_arv_is_not_saved(monkeypatch, budget, store):
    monkeypatch.setattr(db, 'realtyapi_candidates', lambda limit: [subject()])
    body = {'searchResults': [home(i, price=9000 + i) for i in range(6)]}
    result = realtyapi.price_batch(1, transport([body]))
    assert result['priced'] == 0 and result['thin_comps'] == 1


def test_save_valuation_writes_cents_sold_comps_and_mao_formula(monkeypatch):
    client = Client()
    monkeypatch.setattr(db, '_get_client', lambda: client)
    comps = [realtyapi.parse_sale(home(i)) for i in range(4)] + [{'sold_price': None, 'address': 'x'}]
    saved = db.save_realtyapi_valuation('p0', {'arv': 42000000, 'mao': 1, 'confidence': 'medium', 'comp_count': 4, 'sold_window': 'Last_6_Months'}, comps)
    assert saved == 4
    table, op, payload, filters, _ = client.writes[0]
    assert (table, op, filters) == ('properties', 'update', [('id', 'p0')])
    assert payload['estimated_arv'] == 42000000 and payload['mao'] == 42000000 * 70 // 100 - 2500000
    assert payload['arv_confidence'] == 'realtyapi_medium'
    assert payload['valuation_diagnostic']['offer_authorized'] is False and payload['valuation_diagnostic']['quote_authorized'] is False
    table, op, rows, _, conflict = client.writes[1]
    assert (table, op, conflict) == ('comps', 'upsert', 'subject_property_id,source,source_ref')
    assert rows[0]['sold_price'] == 42000000 and rows[0]['comp_kind'] == 'sale' and rows[0]['source'] == 'realtyapi_redfin'
    assert rows[0]['price_per_sqft'] == 42000000 // 1400


@pytest.mark.parametrize('arv', [None, 0, -1, True, 4200.5, 5000])
def test_save_valuation_rejects_unusable_arv(monkeypatch, arv):
    client = Client()
    monkeypatch.setattr(db, '_get_client', lambda: client)
    with pytest.raises(ValueError):
        db.save_realtyapi_valuation('p0', {'arv': arv}, [])
    assert client.writes == []


def test_candidates_skip_unviable_unpriceable_and_marked(monkeypatch):
    rows = [
        {**subject(0), 'arv_confidence': 'needs_comps'},
        {**subject(1), 'deal_viable': False},
        {**subject(2), 'zip': None},
        {**subject(3), 'sqft': None},
        {**subject(4), 'arv_confidence': 'realtyapi_thin_comps'},
        {**subject(5), 'zip': '95207-1234'},
    ]

    class Query:
        def __getattr__(self, name):
            return lambda *args, **kwargs: self

        @property
        def data(self):
            return rows

    class Stub:
        def table(self, name):
            return Query()

    monkeypatch.setattr(db, '_get_client', lambda: Stub())
    assert [row['id'] for row in db.realtyapi_candidates(10)] == ['p0', 'p5']


def app():
    application = FastAPI()
    application.add_middleware(OperatorAuthentication)
    application.include_router(property_routes.router, prefix='/api')
    return TestClient(application)


def test_endpoints_require_source_secret(monkeypatch, budget):
    monkeypatch.setenv('SOURCE_COMMAND_SECRET', SECRET)
    client = app()
    assert client.get('/api/operations/realtyapi/usage').status_code == 401
    assert client.post('/api/operations/realtyapi/price', json={'limit': 1}).status_code == 401
    assert client.get('/api/operations/realtyapi/usage', headers={'x-source-command-secret': 'x' * 40}).status_code == 401


def test_usage_endpoint(monkeypatch, budget):
    monkeypatch.setenv('SOURCE_COMMAND_SECRET', SECRET)
    response = app().get('/api/operations/realtyapi/usage', headers={'x-source-command-secret': SECRET})
    assert response.status_code == 200
    assert response.json() == {'used': 0, 'hard_cap': 250, 'window_days': 31, 'enabled': True, 'configured_cap': 250, 'daily_limit': 40}


@pytest.mark.parametrize('limit', [0, 101, True, '5', None, 2.5])
def test_price_endpoint_validates_limit(monkeypatch, budget, limit):
    monkeypatch.setenv('SOURCE_COMMAND_SECRET', SECRET)
    response = app().post('/api/operations/realtyapi/price', json={'limit': limit}, headers={'x-source-command-secret': SECRET})
    assert response.status_code == 422 and budget.calls == []


def test_price_endpoint_disabled_is_409(monkeypatch, budget):
    monkeypatch.setenv('SOURCE_COMMAND_SECRET', SECRET)
    monkeypatch.delenv('REALTYAPI_ENABLED')
    response = app().post('/api/operations/realtyapi/price', json={'limit': 1}, headers={'x-source-command-secret': SECRET})
    assert response.status_code == 409
