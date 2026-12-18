import pytest

from backend.comps import homeharvest
from backend.comps.calculator import MIN_COMPS_TO_PUBLISH, arv_is_publishable, calculate_arv


def _comps(n):
    return [{"sold_price": 400000 + i * 1000, "sqft": 1500, "sold_date": "2026-11-01", "address": f"{i} A St"} for i in range(n)]


class _Sleeper:
    def __init__(self):
        self.delays = []

    def __call__(self, seconds):
        self.delays.append(seconds)


def _patch_scrape(monkeypatch, outcomes):
    calls = {"n": 0}

    def fake(**_kwargs):
        index = calls["n"]
        calls["n"] += 1
        outcome = outcomes[index]
        if isinstance(outcome, Exception):
            raise outcome
        return outcome

    monkeypatch.setattr(homeharvest, "scrape_property", fake, raising=False)
    return calls


def test_a_first_try_success_does_not_sleep(monkeypatch):
    _patch_scrape(monkeypatch, ["frame"])
    sleeper = _Sleeper()
    assert homeharvest._scrape_with_retry("x", sleep=sleeper) == "frame"
    assert sleeper.delays == []


def test_a_transient_failure_is_retried_and_can_succeed(monkeypatch):
    calls = _patch_scrape(monkeypatch, [OSError("reset"), "frame"])
    sleeper = _Sleeper()
    assert homeharvest._scrape_with_retry("x", sleep=sleeper) == "frame"
    assert calls["n"] == 2
    assert sleeper.delays == [homeharvest.SCRAPE_BACKOFF_SECONDS]


def test_it_recovers_on_the_final_attempt(monkeypatch):
    calls = _patch_scrape(monkeypatch, [OSError("a"), OSError("b"), "frame"])
    sleeper = _Sleeper()
    assert homeharvest._scrape_with_retry("x", sleep=sleeper) == "frame"
    assert calls["n"] == 3


def test_exhausting_every_attempt_reports_failure_not_an_empty_result(monkeypatch):
    calls = _patch_scrape(monkeypatch, [OSError("a"), OSError("b"), OSError("c")])
    sleeper = _Sleeper()
    result = homeharvest._scrape_with_retry("x", sleep=sleeper)
    assert result is homeharvest._SCRAPE_FAILED
    assert calls["n"] == homeharvest.SCRAPE_ATTEMPTS
    assert len(sleeper.delays) == homeharvest.SCRAPE_ATTEMPTS - 1


def test_backoff_lengthens_between_attempts(monkeypatch):
    _patch_scrape(monkeypatch, [OSError("a"), OSError("b"), OSError("c")])
    sleeper = _Sleeper()
    homeharvest._scrape_with_retry("x", sleep=sleeper)
    assert sleeper.delays == sorted(sleeper.delays)
    assert sleeper.delays[0] < sleeper.delays[-1]


def test_a_failed_scrape_still_degrades_to_the_fallback(monkeypatch):
    _patch_scrape(monkeypatch, [OSError("a"), OSError("b"), OSError("c")])
    monkeypatch.setattr(homeharvest, "_HH_AVAILABLE", True, raising=False)
    monkeypatch.setattr(homeharvest.time, "sleep", lambda _s: None)
    result = homeharvest.get_comps("1 A St", "Stockton", "CA", 3, 2, 1500)
    assert result["confidence"] == "NONE"
    assert result["source"] == "fallback"
    assert result["arv_estimate"] == 0


@pytest.mark.parametrize(
    "result,expected",
    [
        ({"arv": 40000000, "confidence": "high", "comp_count": 5}, True),
        ({"arv": 40000000, "confidence": "medium", "comp_count": 3}, True),
        ({"arv": 40000000, "confidence": "HIGH", "comp_count": 3}, True),
        ({"arv": 40000000, "confidence": "low", "comp_count": 5}, False),
        ({"arv": 40000000, "confidence": "high", "comp_count": 2}, False),
        ({"arv": 40000000, "confidence": "none", "comp_count": 5}, False),
        ({"arv": None, "confidence": "high", "comp_count": 5}, False),
        ({"arv": 0, "confidence": "high", "comp_count": 5}, False),
        ({"arv": -1, "confidence": "high", "comp_count": 5}, False),
        ({"arv": "40000000", "confidence": "high", "comp_count": 5}, False),
        ({"arv": 40000000, "confidence": "high", "comp_count": None}, False),
        ({"arv": 40000000, "comp_count": 5}, False),
        ({}, False),
        (None, False),
        ("nope", False),
    ],
)
def test_publishable_truth_table(result, expected):
    assert arv_is_publishable(result) is expected


def test_the_gate_rejects_what_the_old_condition_accepted():
    thin = calculate_arv(_comps(1), 1500)
    assert bool(thin["arv"]) is True
    assert arv_is_publishable(thin) is False
    assert thin["confidence"] == "low"


def test_the_gate_accepts_a_well_supported_estimate():
    solid = calculate_arv(_comps(5), 1500)
    assert solid["confidence"] in ("medium", "high")
    assert solid["comp_count"] >= MIN_COMPS_TO_PUBLISH
    assert arv_is_publishable(solid) is True


@pytest.mark.parametrize("count", [0, 1, 2])
def test_no_thin_comp_set_is_publishable(count):
    assert arv_is_publishable(calculate_arv(_comps(count), 1500)) is False


def test_the_route_asks_the_comps_layer_rather_than_deciding_itself():
    source = open("backend/api/routes/properties.py").read()
    assert "arv_is_publishable(result)" in source
    assert "if result[\"arv\"]:" not in source
