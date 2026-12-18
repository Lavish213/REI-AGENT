import os
from contextvars import ContextVar
from datetime import datetime, timezone

import pytz
from apscheduler.schedulers.background import BackgroundScheduler
from loguru import logger

from backend.lib.log_safety import error_type, pii_ref

from backend.lib.db import (
    get_active_email_leads,
    update_lead_email_progress,
    pause_lead_email,
    complete_lead_email,
)

PACIFIC = pytz.timezone("America/Los_Angeles")

EMAIL_SEQUENCES: list[tuple[int, str, str]] = [
    (
        0,
        "Interested in {address}",
        (
            "Hi {first_name} — I'm Sophia, the AI assistant for San Joaquin House Buyers, contacting you about "
            "{address}. The team can review an as-is cash purchase if that would be useful. Open to a conversation?\n\n"
            "- Sophia\n"
            "San Joaquin House Buyers\n"
            "{phone}"
        ),
    ),
    (
        7,
        "Checking in about {address}",
        (
            "Hey {first_name} — Sophia again with San Joaquin House Buyers.\n\n"
            "If you are considering selling {address}, the team can review the property and discuss options.\n\n"
            "Still open to a quick conversation?\n\n"
            "- Sophia\n"
            "{phone}"
        ),
    ),
    (
        21,
        "Checking in about {address}",
        (
            "Hey {first_name} — Sophia, the AI assistant for San Joaquin House Buyers.\n\n"
            "If you're considering selling {address}, I can help connect you with the team "
            "to discuss your property and the process. Are you still open to a conversation?\n\n"
            "- Sophia\n"
            "{phone}"
        ),
    ),
    (
        45,
        "Last note from me",
        (
            "Hey {first_name} — Sophia, last note from me on {address}.\n\n"
            "If you would like the team to review the property, you can reply here. No pressure to continue.\n\n"
            "- Sophia\n"
            "San Joaquin House Buyers\n"
            "{phone}"
        ),
    ),
]

_scheduler: BackgroundScheduler | None = None


def _get_first_name(lead: dict, prop: dict) -> str:
    owner = lead.get("owner_name") or (prop or {}).get("owner_name") or ""
    parts = owner.strip().split()
    return parts[0] if parts else "there"


def _render(template: str, lead: dict, prop: dict) -> str:
    prop = prop or {}
    return template.format(
        first_name=_get_first_name(lead, prop),
        address=prop.get("address", "your property"),
        neighborhood=prop.get("city", "your area"),
        phone=os.environ.get("SIGNALWIRE_PHONE", ""),
    )


def _is_in_hours() -> bool:
    now_pt = datetime.now(PACIFIC)
    start = int(os.environ.get("CALLING_HOURS_START", 8))
    end = int(os.environ.get("CALLING_HOURS_END", 21))
    return start <= now_pt.hour < end


HARNESS_EMAIL_RECIPIENT: ContextVar[str] = ContextVar("harness_email_recipient", default="")


def _outbound_email_allowed(to: str) -> bool:
    if os.environ.get("OUTBOUND_ENABLED", "false").lower() == "true":
        return True
    from backend.voice.synthetic_harness import harness_enabled
    recipient = HARNESS_EMAIL_RECIPIENT.get()
    return harness_enabled() and bool(recipient) and recipient == (to or "").strip().lower()


def _unsubscribe_url(lead_id: str, to: str) -> str:
    from urllib.parse import quote
    base = os.environ.get("PUBLIC_URL", "").strip().rstrip("/")
    if not base.startswith("https://"):
        raise ValueError("PUBLIC_URL must be an https URL for unsubscribe links")
    return f"{base}/api/email/unsubscribe?token={quote(create_unsubscribe_token(lead_id, to.strip().lower()))}"


def commercial_footer(lead_id: str, to: str) -> tuple[str, dict]:
    postal = os.environ.get("BUSINESS_POSTAL_ADDRESS", "").strip()
    if not postal:
        raise ValueError("BUSINESS_POSTAL_ADDRESS is required for commercial email")
    url = _unsubscribe_url(lead_id, to)
    footer = (
        "\n\n--\n"
        f"{os.environ.get('BUSINESS_NAME', 'San Joaquin House Buyers')}\n"
        f"{postal}\n"
        f"Don't want these emails? Unsubscribe: {url}"
    )
    headers = {"List-Unsubscribe": f"<{url}>", "List-Unsubscribe-Post": "List-Unsubscribe=One-Click"}
    return footer, headers


def send_email(to: str, subject: str, body: str, lead_id: str = "", commercial: bool = True) -> bool:
    if not _outbound_email_allowed(to):
        return False
    headers = {}
    if commercial:
        try:
            footer, headers = commercial_footer(lead_id, to)
        except (KeyError, ValueError) as error:
            logger.error("email_compliance_footer_unavailable type={}", type(error).__name__)
            return False
        body = body + footer
    from backend.lib import db
    try:
        if db.email_address_is_suppressed(to) or (lead_id and db.local_lead_reply_hold(lead_id)["opted_out"]):
            return False
    except Exception as error:
        logger.error("email_suppression_unavailable error_type={}", error_type(error))
        return False
    sendgrid_key = os.environ.get("SENDGRID_API_KEY", "")
    if not sendgrid_key or sendgrid_key.startswith("placeholder"):
        logger.warning("SendGrid not configured skipping email recipient={}", pii_ref(to, "email"))
        return False

    try:
        identity, claimed, receipt = db.claim_message_intent("email", to, subject, body)
        if not claimed:
            return bool(receipt)
        reply_to = os.environ.get("BUSINESS_EMAIL", "sophia@sanjoaquinhousebuyers.com")
        domain = os.environ.get("INBOUND_EMAIL_DOMAIN", "")
        if lead_id and domain:
            import re
            if not re.fullmatch(r"[A-Za-z0-9.-]+\.[A-Za-z]{2,63}", domain):
                raise ValueError("Valid inbound provider domain required")
            reply_to = "replies+" + db.register_email_thread(lead_id, to) + "@" + domain
        db.bind_delivery_intent(identity, lead_id, "email", to)
        import httpx
        response = httpx.post(
            "https://api.sendgrid.com/v3/mail/send",
            headers={
                "Authorization": f"Bearer {sendgrid_key}",
                "Content-Type": "application/json",
            },
            json={
                "personalizations": [{"to": [{"email": to}], "custom_args": {"communication_intent": identity}}],
                "from": {
                    "email": os.environ.get("BUSINESS_EMAIL", "sophia@sanjoaquinhousebuyers.com"),
                    "name": os.environ.get("BUSINESS_NAME", "San Joaquin House Buyers"),
                },
                "subject": subject,
                "content": [{"type": "text/plain", "value": body}],
                **({"headers": headers} if headers else {}),
                "reply_to": {
                    "email": reply_to,
                },
            },
            timeout=10,
        )
        response.raise_for_status()
        if response.status_code != 202:
            return False
        db.accept_message_intent(identity, response.headers.get("x-message-id"))
        logger.info("email accepted recipient={} subject_ref={}", pii_ref(to, "email"), pii_ref(subject, "subject"))
        return True
    except Exception as e:
        logger.error("email failed recipient={} error_type={}", pii_ref(to, "email"), error_type(e))
        return False


def send_drip_email(to: str, subject: str, body: str, lead_id: str) -> bool:
    from backend.lib import db
    try:
        if db.local_lead_reply_hold(lead_id)["email_paused"]:
            return False
    except Exception as error:
        logger.error("email_reply_hold_unavailable error_type={}", error_type(error))
        return False
    sent = send_email(to, subject, body, lead_id)
    if sent:
        logger.info("drip_email sent recipient={} lead_id={} subject_ref={}", pii_ref(to, "email"), lead_id, pii_ref(subject, "subject"))
    return sent


def _process_email_lead(lead: dict) -> None:
    lead_id = lead["id"]
    email = lead.get("owner_email")
    if not email:
        return

    last_email_raw = lead.get("last_email_at")
    if last_email_raw:
        last_sent = datetime.fromisoformat(last_email_raw.replace("Z", "+00:00"))
        elapsed = (datetime.now(timezone.utc) - last_sent).total_seconds()
        if elapsed < 86400:
            return

    current_day = lead.get("email_day")
    if current_day is None:
        current_day = -1

    prop = lead.get("properties") or {}
    now_utc = datetime.now(timezone.utc)

    if lead.get("email_started_at"):
        started = datetime.fromisoformat(
            lead["email_started_at"].replace("Z", "+00:00")
        )
        days_elapsed = (now_utc - started).days
    else:
        logger.warning('email_sequence_missing_anchor lead_id={}', lead_id)
        return

    next_step: tuple[int, str, str] | None = None
    for day, subject_tmpl, body_tmpl in EMAIL_SEQUENCES:
        if day > current_day and days_elapsed >= day:
            next_step = (day, subject_tmpl, body_tmpl)
            break

    if next_step is None:
        all_sent = all(day <= current_day for day, _, _ in EMAIL_SEQUENCES)
        if all_sent:
            complete_lead_email(lead_id)
        return

    day, subject_tmpl, body_tmpl = next_step
    subject = _render(subject_tmpl, lead, prop)
    body = _render(body_tmpl, lead, prop)

    sent = send_drip_email(to=email, subject=subject, body=body, lead_id=lead_id)
    if sent:
        update_lead_email_progress(lead_id, day, now_utc.isoformat())
        logger.info("email_drip_sent lead_id={} day={}", lead_id, day)


def handle_email_reply(lead_id: str, from_email: str, body: str) -> None:
    from backend.alerts.sms import send_alert_to_owner
    from backend.lib.db import _get_client

    pause_lead_email(lead_id)

    client = _get_client()
    resp = (
        client.table("leads")
        .select("*, properties!properties_lead_id_fkey(*)")
        .eq("id", lead_id)
        .limit(1)
        .execute()
    )
    lead = resp.data[0] if resp.data else {}
    prop = (lead.get("properties") or {}) if lead else {}
    first_name = _get_first_name(lead, prop)
    address = prop.get("address", "unknown property")

    alert = (
        f"\U0001f4e7 EMAIL REPLY from {first_name} re {address}:\n"
        f"From: {from_email}\n"
        f"'{body[:300]}'"
    )
    send_alert_to_owner(alert)
    logger.info("email_reply_handled lead_id={} sender={}", lead_id, pii_ref(from_email, "email"))


def _email_tick() -> None:
    from backend.lib.db import recover_inbound_email
    recover_inbound_email()
    if not _is_in_hours():
        return
    try:
        leads = get_active_email_leads()
    except Exception as e:
        logger.error("email_tick get_leads error={}", str(e))
        return

    for lead in leads:
        try:
            _process_email_lead(lead)
        except Exception as e:
            logger.error("email_tick process error lead_id={} error={}", lead.get("id"), str(e))


def send_walkthrough_confirmation_email(
    to: str,
    owner_name: str,
    address: str,
    appointment_str: str,
) -> bool:
    subject = f"Walkthrough Confirmed — {address}"
    body = (
        f"Hey {owner_name},\n\n"
        f"Just confirming your walkthrough appointment:\n\n"
        f"Address: {address}\n"
        f"Date/Time: {appointment_str}\n\n"
        f"Alanzo will be there to take a look. The walkthrough usually takes about 20 minutes.\n\n"
        f"If anything changes just reply to this email or text us at "
        f"{os.environ.get('AGENT_PHONE', '')}.\n\n"
        f"Talk soon,\n"
        f"Sophia\n"
        f"{os.environ.get('BUSINESS_NAME', 'San Joaquin House Buyers')}\n"
        f"{os.environ.get('AGENT_PHONE', '')}"
    )
    return send_email(to=to, subject=subject, body=body)


def send_weekly_report_email(report_text: str) -> bool:
    owner_email = os.environ.get("BUSINESS_EMAIL", "")
    if not owner_email:
        logger.warning("no owner email configured for weekly report")
        return False
    subject = f"REI Agent Weekly Report — {__import__('datetime').date.today()}"
    return send_email(to=owner_email, subject=subject, body=report_text, commercial=False)


def start_email_scheduler(existing_scheduler: BackgroundScheduler | None = None) -> None:
    global _scheduler
    if existing_scheduler is not None:
        existing_scheduler.add_job(
            _email_tick,
            "interval",
            minutes=30,
            id="email_drip_tick",
            replace_existing=True,
        )
        logger.info("email_scheduler added to existing scheduler interval=30min")
        return
    if _scheduler is not None:
        return
    _scheduler = BackgroundScheduler(timezone="America/Los_Angeles")
    _scheduler.add_job(
        _email_tick,
        "interval",
        minutes=30,
        id="email_drip_tick",
        replace_existing=True,
    )
    _scheduler.start()
    logger.info("email_scheduler started interval=30min")


def stop_email_scheduler() -> None:
    global _scheduler
    if _scheduler:
        _scheduler.shutdown(wait=False)
        _scheduler = None
        logger.info("email_scheduler stopped")


def send_offer_summary_email(to, first_name, address, offer_low, offer_high, lead_id=""):
    subject = f"Cash Offer Summary — {address}"
    body = (
        f"Hi {first_name},\n\n"
        f"Thanks for chatting today.\n\n"
        f"Property: {address}\n"
        f"Cash offer range: ${offer_low:,} – ${offer_high:,}\n"
        f"As-is, no repairs, fast close (14 days)\n"
        f"No agent fees or commissions\n\n"
        f"Reply or call/text to schedule a walkthrough.\n\n"
        f"— Sophia\nSan Joaquin House Buyers\n"
        f"{os.environ.get('SIGNALWIRE_PHONE', '')}"
    )
    return send_email(to=to, subject=subject, body=body, lead_id=lead_id)


def create_unsubscribe_token(lead_id: str, email: str) -> str:
    import base64
    import hashlib
    import hmac
    import json
    key = os.environ["EMAIL_UNSUBSCRIBE_SECRET"]
    if not key:
        raise ValueError("An unsubscribe signing secret is required")
    payload = base64.urlsafe_b64encode(json.dumps({"lead_id": lead_id, "email": email}).encode()).decode()
    signature = hmac.new(key.encode(), payload.encode(), hashlib.sha256).hexdigest()
    return payload + "." + signature


def verify_unsubscribe_token(token: str):
    import base64
    import hashlib
    import hmac
    import json
    try:
        payload, signature = token.split(".", 1)
        key = os.environ["EMAIL_UNSUBSCRIBE_SECRET"]
        if not key:
            return None
        expected = hmac.new(key.encode(), payload.encode(), hashlib.sha256).hexdigest()
        if not hmac.compare_digest(signature, expected):
            return None
        data = json.loads(base64.urlsafe_b64decode(payload))
        return (data["lead_id"], data["email"])
    except (ValueError, KeyError, TypeError):
        return None
