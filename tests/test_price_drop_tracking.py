import pytest

from backend.lib import db
from backend.lib.db import is_price_drop
from backend.scout.scorer import _move_score


class _Result:
    def __init__(self, data):
        self.data = data


class _Query:
    def __init__(self, table, kind, payload=None):
        self.table = table
        self.kind = kind
        self.payload = payload

    def select(self, *_args, **_kwargs):
        return self

    def eq(self, *_args, **_kwargs):
        return self

    def limit(self, *_args, **_kwargs):
        return self

    def execute(self):
        if self.kind == "select":
            return _Result(list(self.table.rows))
        self.table.updates.append(self.payload)
        return _Result([{"id": "prop-1"}])


class _Table:
    def __init__(self, rows):
        self.rows = rows
        self.updates = []

    def select(self, *_args, **_kwargs):
        return _Query(self, "select")

    def update(self, payload):
        return _Query(self, "update", payload)


class _Client:
    def __init__(self, rows):
        self.properties = _Table(rows)

    def table(self, name):
        assert name == "properties"
        return self.properties


def _run(monkeypatch, stored, incoming):
    client = _Client([stored] if stored is not None else [])
    monkeypatch.setattr(db, "_get_client", lambda: client)
    db.upsert_listing_candidate(incoming)
    return client.properties.updates


def _candidate(price, dom=45, reduced=False):
    return {
        "apn": "00123456",
        "days_on_market": dom,
        "last_list_price": price,
        "price_reduced": reduced,
    }


@pytest.mark.parametrize(
    "previous,current,expected",
    [
        (40000000, 38000000, True),
        (40000000, 39600000, True),
        (40000000, 39700000, False),
        (40000000, 40000000, False),
        (40000000, 41000000, False),
        (None, 38000000, False),
        (40000000, None, False),
        (0, 38000000, False),
        (40000000, 0, False),
        (-100, -200, False),
        ("40000000", 38000000, False),
        (40000000, "38000000", False),
        (True, False, False),
    ],
)
def test_is_price_drop_threshold_and_type_guards(previous, current, expected):
    assert is_price_drop(previous, current) is expected


def test_a_real_cut_increments_the_count(monkeypatch):
    updates = _run(
        monkeypatch,
        {"id": "prop-1", "last_list_price": 40000000, "price_drop_count": 0, "price_reduced": False},
        _candidate(38000000),
    )
    assert len(updates) == 1
    assert updates[0]["price_drop_count"] == 1
    assert updates[0]["price_reduced"] is True


def test_successive_cuts_accumulate(monkeypatch):
    updates = _run(
        monkeypatch,
        {"id": "prop-1", "last_list_price": 38000000, "price_drop_count": 1, "price_reduced": True},
        _candidate(36000000),
    )
    assert updates[0]["price_drop_count"] == 2


def test_an_unchanged_price_carries_the_count_forward(monkeypatch):
    updates = _run(
        monkeypatch,
        {"id": "prop-1", "last_list_price": 38000000, "price_drop_count": 2, "price_reduced": True},
        _candidate(38000000),
    )
    assert updates[0]["price_drop_count"] == 2


def test_a_price_increase_does_not_increment(monkeypatch):
    updates = _run(
        monkeypatch,
        {"id": "prop-1", "last_list_price": 38000000, "price_drop_count": 2, "price_reduced": True},
        _candidate(39000000),
    )
    assert updates[0]["price_drop_count"] == 2


def test_a_past_reduction_is_not_cleared_by_a_later_quiet_reingest(monkeypatch):
    updates = _run(
        monkeypatch,
        {"id": "prop-1", "last_list_price": 38000000, "price_drop_count": 1, "price_reduced": True},
        _candidate(38000000, reduced=False),
    )
    assert updates[0]["price_reduced"] is True


def test_a_corrupt_stored_count_is_treated_as_zero(monkeypatch):
    updates = _run(
        monkeypatch,
        {"id": "prop-1", "last_list_price": 40000000, "price_drop_count": None, "price_reduced": False},
        _candidate(38000000),
    )
    assert updates[0]["price_drop_count"] == 1


def test_the_first_sighting_of_a_price_is_not_a_drop(monkeypatch):
    updates = _run(
        monkeypatch,
        {"id": "prop-1", "last_list_price": None, "price_drop_count": 0, "price_reduced": False},
        _candidate(38000000),
    )
    assert updates[0]["price_drop_count"] == 0


def test_an_unseen_parcel_goes_through_the_insert_path(monkeypatch):
    client = _Client([])
    monkeypatch.setattr(db, "_get_client", lambda: client)
    seen = {}
    monkeypatch.setattr(db, "upsert_property", lambda data: seen.setdefault("data", data) and "new-id")
    db.upsert_listing_candidate(_candidate(40000000))
    assert seen["data"]["apn"] == "00123456"
    assert client.properties.updates == []


def test_the_scorer_branch_that_needed_the_count_can_now_fire():
    stale_only = _move_score({"distress_type": "unknown", "days_on_market": 45, "price_drop_count": 0})
    stale_and_cut = _move_score({"distress_type": "unknown", "days_on_market": 45, "price_drop_count": 2})
    cuts_only = _move_score({"distress_type": "unknown", "days_on_market": 5, "price_drop_count": 2})
    assert stale_only == 5
    assert cuts_only == 5
    assert stale_and_cut == 15
    assert stale_and_cut > stale_only
