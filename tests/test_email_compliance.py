import asyncio
from types import SimpleNamespace
from urllib.parse import parse_qs, unquote, urlsplit

import pytest

from backend.alerts import email as mail

TO = "seller@example.invalid"
LEAD = "00000000-0000-0000-0000-0000000000c1"


@pytest.fixture
def sent(monkeypatch):
    monkeypatch.setenv("OUTBOUND_ENABLED", "true")
    monkeypatch.setenv("SENDGRID_API_KEY", "SG.test")
    monkeypatch.setenv("PUBLIC_URL", "https://api.example.invalid")
    monkeypatch.setenv("EMAIL_UNSUBSCRIBE_SECRET", "test-only")
    monkeypatch.setenv("BUSINESS_POSTAL_ADDRESS", "PO Box 1, Stockton, CA 95201")
    monkeypatch.setattr("backend.lib.db.email_address_is_suppressed", lambda _to: False)
    monkeypatch.setattr("backend.lib.db.local_lead_reply_hold", lambda _id: {"opted_out": False})
    monkeypatch.setattr("backend.lib.db.claim_message_intent", lambda *args: ("intent", True, None))
    monkeypatch.setattr("backend.lib.db.bind_delivery_intent", lambda *args: None)
    monkeypatch.setattr("backend.lib.db.accept_message_intent", lambda *args: None)
    monkeypatch.setattr("backend.lib.db.register_email_thread", lambda *args: "thread")
    payloads = []

    def post(url, **kwargs):
        payloads.append(kwargs["json"])
        return SimpleNamespace(status_code=202, headers={"x-message-id": "m1"}, raise_for_status=lambda: None)

    monkeypatch.setattr("httpx.post", post)
    return payloads


def _link(body):
    return next(line for line in body.splitlines() if "Unsubscribe:" in line).split("Unsubscribe: ", 1)[1]


def test_commercial_email_has_postal_address_working_link_and_one_click_headers(sent):
    assert mail.send_offer_summary_email(TO, "Test", "1 Test St", 180000, 205000, lead_id=LEAD) is True
    payload = sent[0]
    body = payload["content"][0]["value"]
    assert "PO Box 1, Stockton, CA 95201" in body
    link = _link(body)
    assert link.startswith("https://api.example.invalid/api/email/unsubscribe?token=")
    token = unquote(parse_qs(urlsplit(link).query, keep_blank_values=True)["token"][0])
    assert mail.verify_unsubscribe_token(token) == (LEAD, TO)
    assert payload["headers"] == {"List-Unsubscribe": f"<{link}>", "List-Unsubscribe-Post": "List-Unsubscribe=One-Click"}


@pytest.mark.parametrize("missing", ["BUSINESS_POSTAL_ADDRESS", "EMAIL_UNSUBSCRIBE_SECRET", "PUBLIC_URL"])
def test_commercial_email_is_not_sent_without_compliance_settings(sent, monkeypatch, missing):
    monkeypatch.setenv(missing, "")
    assert mail.send_email(TO, "Subject", "Body", LEAD) is False
    assert sent == []


def test_insecure_public_url_blocks_commercial_email(sent, monkeypatch):
    monkeypatch.setenv("PUBLIC_URL", "http://api.example.invalid")
    assert mail.send_email(TO, "Subject", "Body") is False and sent == []


def test_owner_report_is_not_marketing_and_has_no_footer(sent, monkeypatch):
    monkeypatch.setenv("BUSINESS_EMAIL", "owner@example.invalid")
    monkeypatch.setenv("BUSINESS_POSTAL_ADDRESS", "")
    assert mail.send_weekly_report_email("numbers") is True
    assert sent[0]["content"][0]["value"] == "numbers" and "headers" not in sent[0]


def test_every_customer_template_carries_the_footer(sent):
    mail.send_walkthrough_confirmation_email(TO, "Test", "1 Test St", "Saturday 10 AM")
    mail.send_email(TO, "Plain", "Plain body", LEAD)
    assert all("Unsubscribe: https://" in p["content"][0]["value"] for p in sent) and len(sent) == 2


def test_one_click_post_unsubscribes_and_rejects_bad_tokens(monkeypatch):
    from backend.api.routes import email_webhook
    monkeypatch.setenv("EMAIL_UNSUBSCRIBE_SECRET", "test-only")
    handled = []
    monkeypatch.setattr(email_webhook, "_handle_unsubscribe", lambda lead, email, method: handled.append((lead, email, method)))
    token = mail.create_unsubscribe_token(LEAD, TO)
    assert asyncio.run(email_webhook.unsubscribe_one_click(token)).status_code == 200
    assert asyncio.run(email_webhook.unsubscribe_one_click(token + "x")).status_code == 400
    assert handled == [(LEAD, TO, "email_one_click")]


def test_one_click_path_skips_operator_auth():
    import inspect
    from backend.api import security
    assert '"/api/email/unsubscribe"' in inspect.getsource(security)
