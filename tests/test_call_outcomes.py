import re
from pathlib import Path
from types import SimpleNamespace

import pytest

from backend.voice.outcomes import CALL_OUTCOMES, derive_call_outcome
from backend.voice.processors.context_tracker import CallContext


@pytest.mark.parametrize("fields,expected", [
    ({"answer_outcome": "voicemail", "turn_count": 3}, "voicemail"),
    ({"answer_outcome": "unreachable"}, "unreachable"),
    ({"stop_requested": True, "appointment_set": True}, "stop_requested"),
    ({"_dnc_flagged": True}, "stop_requested"),
    ({"appointment_set": True, "callback_set": True}, "appointment_set"),
    ({"callback_set": True}, "callback_set"),
    ({"ownership_denied": True, "turn_count": 2}, "wrong_person"),
    ({"disposition": "DEAD", "turn_count": 2}, "not_interested"),
    ({"turn_count": 4}, "conversation"),
    ({"answer_outcome": "human"}, "no_conversation"),
])
def test_outcome_priority(fields, expected):
    ctx = CallContext()
    for key, value in fields.items():
        setattr(ctx, key, value)
    assert derive_call_outcome(ctx) == expected


def test_outcomes_work_on_partial_contexts():
    assert derive_call_outcome(SimpleNamespace()) == "no_conversation"


def test_migration_allows_exactly_the_named_outcomes():
    sql = Path("supabase/migrations/20261205_call_outcome.sql").read_text()
    allowed = re.findall(r"'([a-z_]+)'", sql.split("call_outcome in (")[1].split(")")[0])
    assert tuple(allowed) == CALL_OUTCOMES


@pytest.mark.asyncio
async def test_persisted_call_carries_the_outcome(monkeypatch):
    from backend.voice import agent
    saved = []
    monkeypatch.setattr(agent, "insert_call", lambda data: saved.append(data) or None)
    await agent._persist_call_result("CA1", {"id": "lead"}, "", None, {"is_outbound": True}, outcome="voicemail")
    await agent._persist_call_result("CA2", {"id": "lead"}, "", None, {"is_outbound": True}, outcome="made_up")
    assert saved[0]["call_outcome"] == "voicemail" and "call_outcome" not in saved[1]


@pytest.mark.asyncio
async def test_unknown_caller_call_carries_the_outcome(monkeypatch):
    from backend.voice import agent
    saved = []
    monkeypatch.setattr(agent, "insert_call", lambda data: saved.append(data) or "row")
    assert await agent._persist_unmatched_call("CA3", "Sophia: hi", None, "conversation") == "row"
    await agent._persist_unmatched_call("CA4", "", None, "made_up")
    assert saved[0]["call_outcome"] == "conversation" and saved[0]["lead_id"] is None and saved[0]["direction"] == "inbound"
    assert "call_outcome" not in saved[1]
