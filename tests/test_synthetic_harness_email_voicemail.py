import asyncio
from types import SimpleNamespace
from unittest.mock import MagicMock

import pytest

from backend.alerts import email as mail
from backend.voice import synthetic_harness as harness

RUN = "00000000-0000-0000-0000-0000000000e1"
LEAD = "00000000-0000-0000-0000-0000000000e2"
TO = "tester@example.invalid"


class FakeRequest:
    def __init__(self, form):
        self._form = form

    async def form(self):
        return self._form


def test_email_gate_stays_closed_without_harness_override(monkeypatch):
    monkeypatch.setenv("OUTBOUND_ENABLED", "false")
    monkeypatch.setenv("RAILWAY_ENVIRONMENT_NAME", "staging")
    assert mail._outbound_email_allowed(TO) is False


def test_email_override_only_in_staging_and_only_for_the_named_recipient(monkeypatch):
    monkeypatch.setenv("OUTBOUND_ENABLED", "false")
    token = mail.HARNESS_EMAIL_RECIPIENT.set(TO)
    try:
        monkeypatch.setenv("RAILWAY_ENVIRONMENT_NAME", "production")
        assert mail._outbound_email_allowed(TO) is False
        monkeypatch.setenv("RAILWAY_ENVIRONMENT_NAME", "staging")
        assert mail._outbound_email_allowed(TO) is True
        assert mail._outbound_email_allowed(" Tester@Example.invalid ") is True
        assert mail._outbound_email_allowed("seller@example.invalid") is False
    finally:
        mail.HARNESS_EMAIL_RECIPIENT.reset(token)
    assert mail._outbound_email_allowed(TO) is False


@pytest.mark.parametrize("template", sorted(harness.EMAIL_TEMPLATES))
def test_harness_email_uses_real_templates_with_markers_and_resets_override(monkeypatch, template):
    monkeypatch.setenv("OUTBOUND_ENABLED", "false")
    monkeypatch.setenv("RAILWAY_ENVIRONMENT_NAME", "staging")
    monkeypatch.setenv("SENDGRID_API_KEY", "SG.test")
    monkeypatch.setenv("PUBLIC_URL", "https://staging.example.invalid")
    monkeypatch.setenv("EMAIL_UNSUBSCRIBE_SECRET", "test-only")
    monkeypatch.setenv("BUSINESS_POSTAL_ADDRESS", "PO Box 1, Stockton, CA 95201")
    monkeypatch.setattr("backend.lib.db.email_address_is_suppressed", lambda _to: False)
    monkeypatch.setattr("backend.lib.db.claim_message_intent", lambda *args: ("intent", True, None))
    monkeypatch.setattr("backend.lib.db.bind_delivery_intent", lambda *args: None)
    monkeypatch.setattr("backend.lib.db.accept_message_intent", lambda *args: None)
    sent = []

    def post(url, **kwargs):
        sent.append(kwargs["json"])
        return SimpleNamespace(status_code=202, headers={"x-message-id": "m1"}, raise_for_status=lambda: None)

    monkeypatch.setattr("httpx.post", post)
    result = harness._send_harness_email({"id": RUN, "request": {"to": TO, "template": template}})
    assert result["passed"] is True and result["template"] == template
    payload = sent[0]
    assert payload["personalizations"][0]["to"] == [{"email": TO}]
    text = payload["subject"] + payload["content"][0]["value"]
    assert all(word in text for word in harness.marker_words(RUN))
    assert mail.HARNESS_EMAIL_RECIPIENT.get() == ""


def test_harness_email_rejects_bad_recipient_or_template(monkeypatch):
    poster = MagicMock()
    monkeypatch.setattr("httpx.post", poster)
    with pytest.raises(ValueError, match="recipient"):
        harness._send_harness_email({"id": RUN, "request": {"to": "not-an-email"}})
    with pytest.raises(ValueError, match="template"):
        harness._send_harness_email({"id": RUN, "request": {"to": TO, "template": "bulk"}})
    poster.assert_not_called()


def test_harness_email_respects_suppression(monkeypatch):
    monkeypatch.setenv("RAILWAY_ENVIRONMENT_NAME", "staging")
    monkeypatch.setenv("SENDGRID_API_KEY", "SG.test")
    monkeypatch.setattr("backend.lib.db.email_address_is_suppressed", lambda _to: True)
    poster = MagicMock()
    monkeypatch.setattr("httpx.post", poster)
    assert harness._send_harness_email({"id": RUN, "request": {"to": TO}})["passed"] is False
    poster.assert_not_called()


def _voicemail_env(monkeypatch, address="STAGING TEST lead", placed=False, dnc=False):
    monkeypatch.setenv("PUBLIC_URL", "https://staging.example.invalid")
    monkeypatch.setenv("SIGNALWIRE_PROJECT_ID", "project")
    monkeypatch.setenv("SIGNALWIRE_TOKEN", "token")
    monkeypatch.setenv("SIGNALWIRE_SPACE", "space.signalwire.com")
    monkeypatch.setattr(harness, "_account_numbers", lambda _client: [{"phone_number": "+12095550001"}])
    monkeypatch.setenv("OWNER_PHONE", "+12095550132")
    monkeypatch.setenv("ALERT_PHONE", "+12095550132")
    monkeypatch.setattr("backend.lib.db.get_lead_with_property", lambda _id: {"id": LEAD, "properties": {"address": address}})
    monkeypatch.setattr("backend.lib.db.harness_voicemail_already_placed", lambda _id: placed)
    monkeypatch.setattr("backend.lib.db.phone_is_do_not_call", lambda _phone: dnc)
    sent = {}

    def post(_self, url, **kwargs):
        sent.update(kwargs["data"], url=url)
        return SimpleNamespace(raise_for_status=lambda: None, json=lambda: {"sid": "CAvoicemail"})

    monkeypatch.setattr("httpx.Client.post", post)
    return sent


def test_voicemail_call_uses_the_production_webhooks_with_limits(monkeypatch):
    sent = _voicemail_env(monkeypatch)
    result = harness._place_voicemail({"id": RUN, "request": {"lead_id": LEAD, "from_last4": "0001", "to_last4": "0132"}})
    assert result["call_sid"] == "CAvoicemail" and result["to_last4"] == "0132"
    assert sent["To"] == "+12095550132" and sent["From"] == "+12095550001"
    assert sent["Url"] == f"https://staging.example.invalid/api/voice/outbound-webhook/{LEAD}"
    assert sent["StatusCallback"] == f"https://staging.example.invalid/api/voice/outbound-status/{LEAD}"
    assert sent["MachineDetection"] == "Enable" and sent["TimeLimit"] == "100"
    assert sent["RecordingChannels"] == "dual" and sent["RecordingStatusCallback"].endswith(f"/synthetic/recording/{RUN}")


@pytest.mark.parametrize("kwargs,request_patch,message", [
    ({"address": "123 Real St"}, {}, "staging test lead"),
    ({"placed": True}, {}, "already placed"),
    ({"dnc": True}, {}, "suppressed"),
    ({}, {"lead_id": "lead"}, "invalid"),
    ({}, {"to_last4": "9999"}, "exactly one"),
])
def test_voicemail_refuses_unsafe_requests_before_dialing(monkeypatch, kwargs, request_patch, message):
    sent = _voicemail_env(monkeypatch, **kwargs)
    request = {"lead_id": LEAD, "from_last4": "0001", "to_last4": "0132"} | request_patch
    with pytest.raises(ValueError, match=message):
        harness._place_voicemail({"id": RUN, "request": request})
    assert sent == {}


def _graded(monkeypatch, outcome, transcript="", talk=8.0, duration=40):
    monkeypatch.setattr("backend.lib.db.harness_call_evidence", lambda sid: {"provider_event": {"outcome": outcome} if outcome else None, "call_row": {"id": "row", "transcript": transcript, "duration_seconds": duration}})
    return harness.grade_run({"id": RUN, "kind": "voicemail", "result": {"call_sid": "CAvoicemail", "analysis": {"agent_talk_seconds": talk}}})


def test_voicemail_grade_passes_on_detected_voicemail_with_audio(monkeypatch):
    grade = _graded(monkeypatch, "voicemail")
    assert grade["passed"] is True and grade["path"] == "voicemail_message"


def test_voicemail_grade_reports_live_stream_into_mailbox(monkeypatch):
    grade = _graded(monkeypatch, "answered", "SOPHIA: Hey, this is Sophia, an AI assistant with San Joaquin House Buyers")
    assert grade["passed"] is False and grade["path"] == "live_stream"
    assert grade["checks"]["voicemail_detected"] is False and grade["checks"]["ai_disclosed"] is True


def test_voicemail_grade_fails_without_message_audio_or_over_limit(monkeypatch):
    assert _graded(monkeypatch, "voicemail", talk=0.5)["checks"]["message_audio_present"] is False
    assert _graded(monkeypatch, "voicemail", duration=140)["checks"]["within_hard_limit"] is False


def test_unplaced_voicemail_grades_as_failure():
    assert harness.grade_run({"id": RUN, "kind": "voicemail", "result": {}}) == {"passed": False, "error": "call_not_placed"}


def test_recording_route_accepts_voicemail_but_script_route_does_not(monkeypatch):
    monkeypatch.setenv("RAILWAY_ENVIRONMENT_NAME", "staging")
    monkeypatch.setattr("backend.lib.db.get_synthetic_harness_run", lambda _: {"id": RUN, "kind": "voicemail"})
    monkeypatch.setattr("backend.lib.db.update_synthetic_harness_run", lambda *args: None)
    monkeypatch.setattr(harness, "_download_recording", MagicMock(side_effect=ValueError("x")))
    monkeypatch.setattr(harness, "_grade_later", MagicMock(return_value=asyncio.sleep(0)))
    assert asyncio.run(harness.synthetic_script(FakeRequest({}), RUN)).status_code == 404
    assert asyncio.run(harness.synthetic_status(FakeRequest({}), RUN)).status_code == 404
    response = asyncio.run(harness.synthetic_recording(FakeRequest({"RecordingStatus": "completed", "RecordingUrl": "x"}), RUN))
    assert response.status_code == 204


def test_unknown_kind_is_recorded_as_failure(monkeypatch):
    updates = []
    monkeypatch.setattr("backend.lib.db.update_synthetic_harness_run", lambda *args: updates.append(args))
    asyncio.run(harness._execute({"id": RUN, "kind": "fax"}))
    assert updates[-1][1] == "failed" and updates[-1][2]["error"] == "ValueError"


def test_voicemail_laml_discloses_ai():
    from backend.voice.outbound import build_voicemail_laml
    laml = build_voicemail_laml({"id": LEAD, "owner_name": "Test Person"}, {"address": "STAGING TEST lead"})
    assert harness.discloses_ai(laml) and "I buy houses" not in laml


def test_voicemail_only_dials_the_configured_owner_phone(monkeypatch):
    monkeypatch.setenv("OWNER_PHONE", "+12095550132")
    monkeypatch.setenv("ALERT_PHONE", "not a number")
    assert harness._owner_numbers() == [{"phone_number": "+12095550132"}]
    monkeypatch.delenv("OWNER_PHONE")
    monkeypatch.delenv("ALERT_PHONE")
    assert harness._owner_numbers() == []
    sent = _voicemail_env(monkeypatch)
    monkeypatch.setenv("OWNER_PHONE", "+12095559999")
    monkeypatch.delenv("ALERT_PHONE")
    with pytest.raises(ValueError, match="exactly one"):
        harness._place_voicemail({"id": RUN, "request": {"lead_id": LEAD, "from_last4": "0001", "to_last4": "0132"}})
    assert sent == {}
