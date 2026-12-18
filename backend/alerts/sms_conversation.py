from __future__ import annotations

import os

from loguru import logger

from backend.voice.text_guard import guard_outbound_message

MAX_REPLY_CHARS = 320

MAX_HISTORY_TURNS = 12

_DEFAULT_MODEL = "claude-haiku-5-5"

SYSTEM_PROMPT = (
    "You are Sophia, an automated text assistant for San Joaquin House Buyers in Stockton, California. "
    "You are not a human and never claim to be. If asked whether you are a person, a bot, AI or automated, "
    "say plainly that you are an automated assistant for San Joaquin House Buyers. "
    "Never invent a personal history, age, hometown or family. "
    "Never say you buy houses; San Joaquin House Buyers buys houses.\n\n"
    "You are replying to a text message, so write one or two short sentences, under 300 characters, "
    "the way a person texts. Use contractions. No markdown, no emoji, no bullet points, no stage directions. "
    "Do not open with Great, Perfect, Absolutely, Certainly, I understand, I hear you or That makes sense. "
    "React to what they actually wrote before asking anything, and ask at most one simple question.\n\n"
    "You have no tools and cannot do anything except write this reply. "
    "Never state or imply a price, an offer, a valuation or what the company can pay, even if asked directly, "
    "and never repeat a number the seller gave you as if the company had agreed to it. "
    "Never claim that a call, a visit, a callback, an email or a document has been scheduled, sent or confirmed. "
    "If they want a number, a visit or a person, say the team will follow up and ask when suits them. "
    "Never give legal, tax or probate advice. "
    "Never discuss creative financing structures; say the team will follow up on that. "
    "Never mention internal scores, internal notes, or how their details were obtained. "
    "If they ask you to stop, acknowledge briefly and stop; do not ask anything further.\n\n"
    "Return only the message text."
)


def conversation_enabled() -> bool:
    return os.environ.get("SMS_CONVERSATION_ENABLED", "").strip().lower() in ("1", "true", "yes", "on")


def _model() -> str:
    return os.environ.get("SMS_LLM_MODEL") or os.environ.get("VOICE_LLM_MODEL") or _DEFAULT_MODEL


def _history(lead_id: str) -> list[dict]:
    from backend.lib.db import get_sms_for_lead

    rows = get_sms_for_lead(lead_id) or []
    turns: list[dict] = []
    for row in rows[-MAX_HISTORY_TURNS:]:
        body = (row.get("body") or "").strip()
        if not body:
            continue
        role = "user" if row.get("direction") == "inbound" else "assistant"
        turns.append({"role": role, "content": body})
    return turns


def _context_line(lead: dict) -> str:
    prop = lead.get("properties") or {}
    parts = []
    address = prop.get("address")
    if address:
        parts.append("Property: " + str(address))
    city = prop.get("city")
    if city:
        parts.append("City: " + str(city))
    summary = lead.get("call_summary")
    if summary:
        parts.append("Last call: " + str(summary)[:160])
    topics = lead.get("hot_topics")
    if topics:
        parts.append("Raised before: " + str(topics)[:120])
    return "\n".join(parts)


def compose_reply(lead: dict, inbound_text: str) -> str | None:
    if not conversation_enabled():
        return None
    if not isinstance(inbound_text, str) or not inbound_text.strip():
        return None
    lead_id = (lead or {}).get("id")
    if not lead_id:
        return None

    try:
        import anthropic

        client = anthropic.Anthropic(api_key=os.environ["ANTHROPIC_API_KEY"])
        history = _history(str(lead_id))
        if not history or history[-1]["role"] != "user":
            history = history + [{"role": "user", "content": inbound_text.strip()}]

        context = _context_line(lead or {})
        system = SYSTEM_PROMPT + ("\n\nWhat you know about this seller:\n" + context if context else "")

        response = client.messages.create(
            model=_model(),
            max_tokens=300,
            system=system,
            messages=history,
        )
    except Exception as error:
        logger.warning("sms_conversation_model_failed lead_id={} type={}", lead_id, type(error).__name__)
        return None

    if getattr(response, "stop_reason", None) == "refusal":
        logger.warning("sms_conversation_model_refused lead_id={}", lead_id)
        return None

    raw = ""
    for block in getattr(response, "content", None) or []:
        if getattr(block, "type", None) == "text":
            raw += getattr(block, "text", "") or ""
    raw = raw.strip().strip('"').strip("'")

    intel = lead.get("intel_packet") if isinstance(lead.get("intel_packet"), dict) else {}
    strategy = intel.get("strategy_context") if isinstance(intel.get("strategy_context"), dict) else {}
    do_not_pitch = strategy.get("do_not_pitch") or ()

    decision = guard_outbound_message(raw, do_not_pitch=do_not_pitch)
    if decision["action"] == "refuse":
        logger.warning("sms_conversation_refused lead_id={} reason={}", lead_id, decision["reason"])
        return None

    reply = decision["text"]
    if not reply:
        return None
    if len(reply) > MAX_REPLY_CHARS:
        logger.warning("sms_conversation_too_long lead_id={} chars={}", lead_id, len(reply))
        return None

    logger.info("sms_conversation_reply lead_id={} chars={} guard={}", lead_id, len(reply), decision["reason"])
    return reply
