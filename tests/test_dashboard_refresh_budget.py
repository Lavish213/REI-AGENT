import asyncio
from unittest.mock import AsyncMock

import pytest

from backend.karpathys import outbox


class Stop(Exception):
    pass


def run_loop(monkeypatch, seconds, ids, publish=None):
    clock = {"now": 0.0}
    calls = []

    def refresh_ids(offset, changed_since):
        calls.append((clock["now"], offset, changed_since))
        if isinstance(ids, Exception):
            raise ids
        return ids(offset, changed_since)

    async def fake_sleep(delay):
        clock["now"] += delay
        if clock["now"] > seconds:
            raise Stop()

    monkeypatch.setattr(outbox.db, "dashboard_lead_refresh_ids", refresh_ids)
    monkeypatch.setattr(outbox.db, "dashboard_event_journal_health", lambda: {"dead": 0, "oldest_pending_seconds": 0, "pending": 0})
    monkeypatch.setattr(outbox, "recover_events", AsyncMock(return_value={}))
    published = publish or AsyncMock(return_value=True)
    monkeypatch.setattr("backend.karpathys.business.publish_business", published)
    monkeypatch.setattr(outbox.asyncio, "sleep", fake_sleep)
    with pytest.raises(Stop):
        asyncio.run(outbox.recovery_loop(clock=lambda: clock["now"]))
    return calls, published


def pages(total):
    return lambda offset, changed_since: [f"lead-{i}" for i in range(offset, min(offset + 100, total))] if changed_since is None else []


def test_unchanged_leads_are_published_once_per_full_window(monkeypatch):
    calls, published = run_loop(monkeypatch, 24 * 3600 - 5, pages(253))
    full_sweeps = [c for c in calls if c[2] is None and c[1] == 0]
    assert len(full_sweeps) == 4
    assert published.await_count == 253 * 4
    incremental = [c for c in calls if c[2] is not None]
    assert all(c[1] == 0 for c in incremental)
    assert len(incremental) <= 24 * 60


def test_old_loop_rate_would_have_been_far_higher():
    old_requests_per_day = 24 * 60 * 100 * 6
    new_full_requests_per_day = 4 * 253 * 6
    assert new_full_requests_per_day * 50 < old_requests_per_day


def test_changed_leads_are_published_within_a_minute(monkeypatch):
    def ids(offset, changed_since):
        if changed_since is None:
            return ["lead-a"]
        return ["lead-b"]
    calls, published = run_loop(monkeypatch, 300, ids)
    keys = [c.args[1] for c in published.await_args_list]
    assert keys[0] == "lead-a" and keys.count("lead-b") >= 4


def test_failed_full_sweep_does_not_turn_into_per_minute_full_sweeps(monkeypatch):
    calls, published = run_loop(monkeypatch, 3 * 3600, RuntimeError("402 Payment Required"))
    assert len(calls) == 1
    assert published.await_count == 0


def test_full_sweep_pages_are_bounded(monkeypatch):
    calls, _ = run_loop(monkeypatch, 10, pages(10_000))
    assert len([c for c in calls if c[2] is None]) == outbox.REFRESH_PAGE_LIMIT


def test_publish_failures_do_not_stop_the_sweep(monkeypatch):
    publish = AsyncMock(side_effect=[RuntimeError("x")] + [True] * 10_000)
    calls, published = run_loop(monkeypatch, 10, pages(3), publish)
    assert published.await_count == 3
