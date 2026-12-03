from types import SimpleNamespace
from unittest.mock import AsyncMock, patch

import pytest

from backend.lib import db
from backend.qa import grader


def response(scores):
    return SimpleNamespace(content=[SimpleNamespace(type="tool_use", name="submit_grades", input=scores)])


def scores(**overrides):
    base = {"qualification": 8, "offer_quality": None, "objection_handling": 8, "appointment_booking": 8, "tone": 9, "goal_completion": 8,
            "disclosure_compliance": 10, "listening": 9, "conversation_flow": 9, "empathy": 9, "concision": 9, "accuracy_safety": 10,
            "call_summary": "summary", "failures": []}
    base.update(overrides)
    return base


async def grade(values):
    client = SimpleNamespace(messages=SimpleNamespace(create=AsyncMock(return_value=response(values))))
    with patch.object(grader, "_get_client", return_value=client), patch.object(db, "save_call_grade"), patch.object(grader, "send_alert_to_owner") as alert:
        result = await grader.grade_call("Seller: " + "A recorded conversation. " * 4, "lead", "CA")
    return result, alert


@pytest.mark.asyncio
async def test_accuracy_and_experience_are_scored_separately():
    result, alert = await grade(scores(tone=4, empathy=4, concision=4))
    assert result["accuracy_score"] > result["experience_score"]
    assert result["compliance_floor_breached"] == []
    alert.assert_not_called()


@pytest.mark.asyncio
async def test_disclosure_failure_alerts_even_when_the_average_looks_fine():
    result, alert = await grade(scores(disclosure_compliance=3))
    assert result["overall_score"] >= 6.0
    assert result["compliance_floor_breached"] == ["disclosure_compliance"]
    message = alert.call_args.args[0]
    assert "Compliance floor: disclosure_compliance" in message


@pytest.mark.asyncio
async def test_missing_extended_scores_do_not_break_families():
    values = scores()
    for name in ("disclosure_compliance", "accuracy_safety", "listening", "conversation_flow", "empathy", "concision"):
        values.pop(name)
    result, _ = await grade(values)
    assert result["accuracy_score"] == 8 and result["experience_score"] == 8.5
    assert result["compliance_floor_breached"] == []
