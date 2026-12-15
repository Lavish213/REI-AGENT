import math

import httpx
import pytest

from backend.lib import geocoder

# Shape of a real Census onelineaddress response, trimmed.
MATCH = {'result': {'input': {}, 'addressMatches': [
    {'matchedAddress': '425 N EL DORADO ST, STOCKTON, CA, 95202', 'coordinates': {'x': -121.2918, 'y': 37.9561}}]}}


class Resp:
    def __init__(self, body, status=200):
        self.body, self.status_code = body, status

    def raise_for_status(self):
        if self.status_code >= 400:
            raise httpx.HTTPStatusError('bad', request=None, response=None)

    def json(self):
        return self.body


# conftest stubs geocoder.geocode during every test; keep the real one from import time.
REAL_GEOCODE = geocoder.geocode


@pytest.fixture
def real_geocode():
    return REAL_GEOCODE


def test_returns_lat_lon_and_sends_one_line_address(monkeypatch, real_geocode):
    seen = {}

    def fake_get(url, params, timeout):
        seen.update(url=url, params=params, timeout=timeout)
        return Resp(MATCH)

    monkeypatch.setattr(geocoder.httpx, 'get', fake_get)
    assert real_geocode('425 N El Dorado St', 'Stockton', 'CA', '95202') == (37.9561, -121.2918)
    assert seen['url'] == geocoder.CENSUS_URL
    assert seen['params'] == {'address': '425 N El Dorado St, Stockton, CA 95202', 'benchmark': 'Public_AR_Current', 'format': 'json'}
    assert seen['timeout'] == 10.0


@pytest.mark.parametrize('body', [
    {'result': {'addressMatches': []}},
    {'result': {}},
    {},
    None,
    {'result': {'addressMatches': ['junk']}},
    {'result': {'addressMatches': [{'coordinates': {'x': 'a', 'y': 'b'}}]}},
    {'result': {'addressMatches': [{'coordinates': {'x': -74.0, 'y': 40.7}}]}},  # New York: outside California
    {'result': {'addressMatches': [{'coordinates': {'x': True, 'y': False}}]}},
])
def test_no_or_bad_match_is_none(monkeypatch, real_geocode, body):
    monkeypatch.setattr(geocoder.httpx, 'get', lambda *a, **k: Resp(body))
    assert real_geocode('1 A St', 'Stockton') is None


def test_http_and_network_errors_are_none(monkeypatch, real_geocode):
    monkeypatch.setattr(geocoder.httpx, 'get', lambda *a, **k: Resp({}, 503))
    assert real_geocode('1 A St', 'Stockton') is None

    def boom(*a, **k):
        raise httpx.ConnectError('down')

    monkeypatch.setattr(geocoder.httpx, 'get', boom)
    assert real_geocode('1 A St', 'Stockton') is None


def test_blank_address_makes_no_request(monkeypatch, real_geocode):
    monkeypatch.setattr(geocoder.httpx, 'get', lambda *a, **k: pytest.fail('should not call'))
    assert real_geocode('  ') is None and real_geocode(None) is None


def test_haversine_one_degree_latitude_is_about_69_miles():
    assert math.isclose(geocoder.haversine_miles(37.0, -121.0, 38.0, -121.0), 69.09, abs_tol=0.05)
