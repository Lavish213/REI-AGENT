from __future__ import annotations

import asyncio
import os

from fastapi import APIRouter, Request, Response, WebSocket
from fastapi.concurrency import run_in_threadpool
from fastapi.responses import PlainTextResponse
from loguru import logger
from backend.lib.log_safety import error_type, pii_ref


router = APIRouter()


def _normalize_phone(phone: str) -> str:
    digits = "".join(char for char in phone if char.isdigit())

    if len(digits) >= 10:
        return digits[-10:]

    return digits


def _is_boss(caller_phone: str) -> bool:
    return False


def _build_ws_url() -> str:
    base_url = (
        os.environ.get("PUBLIC_URL")
        or os.environ.get("RAILWAY_STATIC_URL", "")
    ).strip()

    if not base_url:
        raise RuntimeError(
            "PUBLIC_URL or RAILWAY_STATIC_URL missing"
        )

    return (
        base_url
        .replace("https://", "wss://")
        .replace("http://", "ws://")
        .rstrip("/")
    )


def _empty_twiml() -> str:
    return (
        '<?xml version="1.0" encoding="UTF-8"?>'
        "<Response/>"
    )


async def _preload_and_store(
    app,
    call_sid: str,
    caller_phone: str,
) -> None:
    try:
        from backend.voice.preloader import (
            preload_boss_context,
            preload_call_context,
        )

        boss_mode = _is_boss(caller_phone)

        if boss_mode:
            context = await run_in_threadpool(
                preload_boss_context
            )

        else:
            context = await run_in_threadpool(
                preload_call_context,
                caller_phone,
            )

        context["boss_mode"] = boss_mode
        context["_preload_ready"] = True

        if not hasattr(app.state, "call_contexts"):
            app.state.call_contexts = {}

        app.state.call_contexts[call_sid] = context

        logger.info(
            "voice_preload_complete "
            "call_sid={} "
            "contact={} "
            "boss_mode={}",
            call_sid,
            pii_ref(caller_phone, "phone"),
            boss_mode,
        )

    except Exception as e:
        logger.error(
            "voice_preload_failed "
            "call_sid={} "
            "error_type={}",
            call_sid,
            error_type(e),
        )

        if not hasattr(app.state, "call_contexts"):
            app.state.call_contexts = {}

        app.state.call_contexts[call_sid] = {
            "boss_mode": False,
            "_preload_ready": True,
            "lead": None,
            "address": "",
            "normalized_phone": _normalize_phone(caller_phone),
            "owner_first_name": "there",
            "property_context_str": (
                "No property context available. "
                "Greet naturally and determine why "
                "the caller is reaching out."
            ),
        }


@router.post("/voice/inbound")
async def handle_inbound_call(
    request: Request,
) -> Response:
    try:
        form = await request.form()

        caller_phone = str(form.get("From", "")).strip()
        call_sid = str(form.get("CallSid", "")).strip()
        call_status = str(
            form.get("CallStatus", "")
        ).strip()

        logger.info(
            "voice_inbound_received "
            "from={} "
            "call_sid={} "
            "status={}",
            caller_phone,
            call_sid,
            call_status,
        )

        ws_url = _build_ws_url()

        from backend.voice.session import issue_stream_token
        token = issue_stream_token("inbound:" + call_sid)
        laml = f"""<?xml version="1.0" encoding="UTF-8"?>
<Response>
    <Connect>
        <Stream
            url="{ws_url}/api/voice/stream/{call_sid}"
            track="inbound_track"
        >
            <Parameter name="authorization" value="{token}"/>
        </Stream>
    </Connect>
</Response>"""

        if not hasattr(request.app.state, "call_contexts"):
            request.app.state.call_contexts = {}
        request.app.state.call_contexts[call_sid] = {
            "boss_mode": False,
            "_preload_ready": False,
            "lead": None,
            "address": "",
            "normalized_phone": _normalize_phone(caller_phone),
            "owner_first_name": "there",
            "property_context_str": "No property context available.",
        }

        asyncio.create_task(
            _preload_and_store(
                request.app,
                call_sid,
                caller_phone,
            )
        )

        logger.info(
            "voice_stream_initialized "
            "call_sid={} "
            "ws_url={}",
            call_sid,
            ws_url,
        )

        return PlainTextResponse(
            content=laml,
            media_type="text/xml",
        )

    except Exception as e:
        logger.exception(
            "voice_inbound_failed error={}",
            str(e),
        )

        return PlainTextResponse(
            content=_empty_twiml(),
            media_type="text/xml",
            status_code=500,
        )









@router.websocket("/voice/stream/{call_sid}")
async def inbound_voice_stream(websocket: WebSocket, call_sid: str):
    await websocket.accept()
    resolved_sid = call_sid
    try:
        from backend.voice.session import read_media_session
        session = await read_media_session(websocket, expected_call_sid=call_sid, authorized_scope="inbound:" + call_sid)
        resolved_sid = session.call_sid
        call_context = {}
        try:
            store = getattr(websocket.app.state, "call_contexts", {})
            waited = 0.0
            while (
                (resolved_sid not in store or not store[resolved_sid].get("_preload_ready"))
                and waited < 5.0
            ):
                await asyncio.sleep(0.05)
                waited += 0.05
                store = getattr(websocket.app.state, "call_contexts", {})
            if resolved_sid in store:
                call_context = store[resolved_sid]
                logger.info("call_context loaded waited={:.2f}s lead={}", waited, bool(call_context.get("lead")))
            else:
                logger.warning("call_context timeout after 5s starting cold")
        except Exception:
            pass

        if not hasattr(websocket.app.state, "call_contexts"):
            websocket.app.state.call_contexts = {}
        websocket.app.state.call_contexts[resolved_sid] = call_context
        call_context["stream_sid"] = session.stream_sid
        logger.info("inbound_stream_started call_sid={}", resolved_sid)
        app_state = websocket.app.state
        if not hasattr(app_state, "call_metrics"):
            app_state.call_metrics = {}
        if not hasattr(app_state, "call_started_at"):
            app_state.call_started_at = {}
        from datetime import datetime, timezone
        app_state.call_started_at[resolved_sid] = datetime.now(timezone.utc).isoformat()
        from backend.voice.agent import run_sophia_agent
        await run_sophia_agent(
            websocket=websocket,
            call_sid=resolved_sid,
            call_context=call_context,
            metrics_store=app_state.call_metrics,
        )
        app_state.call_metrics.pop(resolved_sid, None)
        app_state.call_started_at.pop(resolved_sid, None)
    except Exception as e:
        logger.exception("inbound_stream_failed call_sid={} error={}", call_sid, str(e))
    finally:
        for name in ("call_metrics", "call_started_at", "call_contexts"):
            getattr(websocket.app.state, name, {}).pop(resolved_sid, None)
        try:
            await websocket.close()
        except Exception:
            pass

@router.post("/voice/status")
async def handle_call_status(
    request: Request,
) -> Response:
    try:
        form = await request.form()

        call_sid = str(form.get("CallSid", "")).strip()

        call_status = str(
            form.get("CallStatus", "")
        ).strip()

        duration = str(
            form.get("CallDuration", "0")
        ).strip()

        logger.info(
            "voice_status_update "
            "call_sid={} "
            "status={} "
            "duration={}s",
            call_sid,
            call_status,
            duration,
        )

        contexts = getattr(
            request.app.state,
            "call_contexts",
            {},
        )

        context_lead = getattr(contexts.get(call_sid), "lead_id", None)

        if call_status in {
            "completed",
            "failed",
            "busy",
            "no-answer",
            "canceled",
        }:

            removed = contexts.pop(call_sid, None)

            logger.info(
                "voice_context_cleanup "
                "call_sid={} "
                "removed={}",
                call_sid,
                bool(removed),
            )

        from backend.lib.db import CALL_STATUSES, is_uuid, record_call_lifecycle
        if call_status in CALL_STATUSES and call_sid:
            await run_in_threadpool(
                record_call_lifecycle,
                context_lead if is_uuid(context_lead) else None,
                call_sid,
                "inbound",
                call_status,
                int(duration) if duration.isdigit() else 0,
            )

        return PlainTextResponse(
            content="ok",
        )

    except Exception as e:
        logger.exception(
            "voice_status_failed error={}",
            str(e),
        )

        return PlainTextResponse(
            content="error",
            status_code=500,
        )


@router.post("/voice/inbound-sms")
async def handle_inbound_sms(
    request: Request,
) -> Response:
    try:
        form = await request.form()

        from_number = str(
            form.get("From", "")
        ).strip()

        body = str(
            form.get("Body", "")
        ).strip()

        message_sid = str(
            form.get("MessageSid", "")
        ).strip()

        logger.info(
            "voice_inbound_sms "
            "from={} "
            "message_sid={}",
            from_number,
            message_sid,
        )

        owner_phone = os.environ.get("OWNER_PHONE", "")
        if owner_phone and "".join(c for c in from_number if c.isdigit())[-10:] == "".join(c for c in owner_phone if c.isdigit())[-10:]:
            try:
                from backend.lib.db import record_operator_reply
                recorded = record_operator_reply(body)
                logger.info("operator_reply recorded={}", recorded)
                return PlainTextResponse(content=_empty_twiml(), media_type="text/xml")
            except Exception as op_err:
                logger.warning("operator_reply failed error={}", str(op_err))

        from backend.alerts.drip import (
            handle_inbound_reply,
        )

        action = await asyncio.to_thread(
            handle_inbound_reply,
            from_number,
            body,
            message_sid,
        )

        logger.info(
            "voice_inbound_sms_processed "
            "from={} "
            "action={}",
            from_number,
            action,
        )

        if action == "opted_out":
            twiml = """<?xml version="1.0" encoding="UTF-8"?>
<Response>
    <Message>
        You have been unsubscribed.
    </Message>
</Response>"""

            return PlainTextResponse(
                content=twiml,
                media_type="text/xml",
            )

        return PlainTextResponse(
            content=_empty_twiml(),
            media_type="text/xml",
        )

    except Exception as e:
        logger.exception(
            "voice_inbound_sms_failed error={}",
            str(e),
        )

        return PlainTextResponse(
            content=_empty_twiml(),
            media_type="text/xml",
            status_code=500,
        )
