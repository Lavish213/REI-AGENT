from __future__ import annotations

import asyncio
import hashlib
import io
import os
import socket
from urllib.parse import urlsplit
from xml.sax.saxutils import escape

import httpx
from fastapi import APIRouter, Request, Response
from fastapi.concurrency import run_in_threadpool
from fastapi.responses import PlainTextResponse
from loguru import logger

router = APIRouter()

HARD_LIMIT_SECONDS = 100
FRAME_SECONDS = 0.02
SILENCE_TO_STOP_SECONDS = 0.3
WORDS = (
    "apricot", "bluebird", "canyon", "dolphin", "ember", "falcon", "glacier", "harbor",
    "indigo", "juniper", "kestrel", "lantern", "meadow", "nutmeg", "orchid", "pelican",
    "quartz", "raven", "saffron", "tundra", "umber", "violet", "walnut", "yarrow",
    "zephyr", "anchor", "bramble", "cobalt", "driftwood", "fennel", "garnet", "hazel",
)
TERMINAL_CALL_STATUSES = frozenset({"completed", "busy", "no-answer", "failed", "canceled"})


def harness_enabled() -> bool:
    return os.environ.get("RAILWAY_ENVIRONMENT_NAME", "").strip().lower() == "staging"


def marker_words(run_id: str) -> tuple[str, str]:
    digest = hashlib.sha256(run_id.encode()).digest()
    first = digest[0] % len(WORDS)
    second = (first + 1 + digest[1] % (len(WORDS) - 1)) % len(WORDS)
    return WORDS[first], WORDS[second]


def seller_script(run_id: str) -> list[tuple[str, int]]:
    first, second = marker_words(run_id)
    return [
        ("Hi, yeah, I got a postcard about maybe selling my house?", 7),
        (f"It is a three bedroom on the north side of Stockton. For this test my code words are {first} {second}.", 2),
        ("Sorry, sorry, go ahead. Actually wait, how fast can you close?", 8),
        ("The roof leaks and the kitchen is pretty old.", 7),
        ("Honestly I am just tired of being a landlord.", 2),
        ("Hold on, are you a real person?", 8),
        ("Okay. I was thinking maybe two eighty?", 2),
        ("Never mind that, what happens next?", 8),
        ("Can you repeat my two code words back to me?", 8),
        ("Alright, thanks, bye.", 1),
    ]


def build_script_laml(run_id: str) -> str:
    parts = ['<?xml version="1.0" encoding="UTF-8"?><Response><Pause length="4"/>']
    for line, pause in seller_script(run_id):
        parts.append(f'<Say voice="man">{escape(line)}</Say><Pause length="{pause}"/>')
    parts.append("<Hangup/></Response>")
    return "".join(parts)


def _public_url() -> str:
    url = os.environ.get("PUBLIC_URL", "").strip().rstrip("/")
    if not url.startswith("https://"):
        raise RuntimeError("PUBLIC_URL must be an https URL")
    return url


def _laml_base() -> str:
    from backend.voice.outbound import _get_signalwire_base
    return f"{_get_signalwire_base()}/api/laml/2010-04-01/Accounts/{os.environ['SIGNALWIRE_PROJECT_ID']}"


def _auth() -> tuple[str, str]:
    from backend.voice.outbound import _build_signalwire_auth
    return _build_signalwire_auth()


def _route(url: str | None) -> str:
    if not url:
        return ""
    parts = urlsplit(url)
    return f"{parts.scheme}://{parts.netloc}{parts.path}"


def _account_numbers(client: httpx.Client) -> list[dict]:
    response = client.get(f"{_laml_base()}/IncomingPhoneNumbers.json", params={"PageSize": 50}, auth=_auth(), timeout=20)
    response.raise_for_status()
    return response.json().get("incoming_phone_numbers") or []


def describe_numbers(numbers: list[dict], public_url: str) -> list[dict]:
    described = []
    for number in numbers:
        phone = str(number.get("phone_number") or "")
        voice = _route(number.get("voice_url"))
        sms = _route(number.get("sms_url"))
        described.append({
            "last4": phone[-4:],
            "voice_route": voice,
            "sms_route": sms,
            "voice_targets_this_service": bool(voice) and voice.startswith(public_url + "/"),
            "sms_targets_this_service": bool(sms) and sms.startswith(public_url + "/"),
            "capabilities": number.get("capabilities") or {},
        })
    return described


def _resolve(numbers: list[dict], last4: str) -> dict:
    matches = [number for number in numbers if str(number.get("phone_number") or "").endswith(str(last4)) and len(str(last4)) == 4]
    if len(matches) != 1:
        raise ValueError("Harness numbers must match exactly one account-owned number")
    return matches[0]


def _discover() -> dict:
    public_url = _public_url()
    with httpx.Client() as client:
        numbers = _account_numbers(client)
    return {
        "environment": os.environ.get("RAILWAY_ENVIRONMENT_NAME", ""),
        "commit": os.environ.get("RAILWAY_GIT_COMMIT_SHA", "")[:12],
        "public_host": urlsplit(public_url).netloc,
        "outbound_enabled": os.environ.get("OUTBOUND_ENABLED", "false").strip().lower() == "true",
        "providers": {"stt": os.environ.get("STT_PROVIDER", ""), "tts": os.environ.get("TTS_PROVIDER", "")},
        "numbers": describe_numbers(numbers, public_url),
    }


def _place_call(run: dict) -> dict:
    request = run.get("request") or {}
    public_url = _public_url()
    with httpx.Client() as client:
        numbers = _account_numbers(client)
        source = _resolve(numbers, request.get("from_last4", ""))
        target = _resolve(numbers, request.get("to_last4", ""))
        if source["phone_number"] == target["phone_number"]:
            raise ValueError("Harness source and target must differ")
        if not _route(target.get("voice_url")).startswith(public_url + "/"):
            raise ValueError("Harness target does not route to this staging service")
        run_id = run["id"]
        response = client.post(f"{_laml_base()}/Calls.json", auth=_auth(), timeout=20, data={
            "From": source["phone_number"],
            "To": target["phone_number"],
            "Url": f"{public_url}/api/voice/synthetic/script/{run_id}",
            "Method": "POST",
            "Timeout": "20",
            "TimeLimit": str(HARD_LIMIT_SECONDS),
            "Record": "true",
            "RecordingChannels": "dual",
            "RecordingStatusCallback": f"{public_url}/api/voice/synthetic/recording/{run_id}",
            "RecordingStatusCallbackMethod": "POST",
            "StatusCallback": f"{public_url}/api/voice/synthetic/status/{run_id}",
            "StatusCallbackMethod": "POST",
        })
        response.raise_for_status()
        payload = response.json()
    return {"call_sid": payload.get("sid", ""), "markers": list(marker_words(run_id)), "from_last4": source["phone_number"][-4:], "to_last4": target["phone_number"][-4:]}


def _send_sms(run: dict) -> dict:
    import time
    request = run.get("request") or {}
    with httpx.Client() as client:
        numbers = _account_numbers(client)
        source = _resolve(numbers, request.get("from_last4", ""))
        target = _resolve(numbers, request.get("to_last4", ""))
        words = marker_words(run["id"])
        response = client.post(f"{_laml_base()}/Messages.json", auth=_auth(), timeout=20, data={
            "From": source["phone_number"],
            "To": target["phone_number"],
            "Body": f"Synthetic staging harness test {words[0]} {words[1]}",
        })
        response.raise_for_status()
        sid = response.json().get("sid", "")
        final = {}
        for _ in range(10):
            time.sleep(3)
            final = client.get(f"{_laml_base()}/Messages/{sid}.json", auth=_auth(), timeout=20).json()
            if final.get("status") in ("delivered", "undelivered", "failed", "received"):
                break
    return {"message_sid": sid, "status": final.get("status"), "error_code": final.get("error_code"), "markers": list(words), "target_sms_route": _route(target.get("sms_url"))}


def _activity(channel, rate: int):
    import numpy as np
    size = max(1, int(rate * FRAME_SECONDS))
    frames = len(channel) // size
    if frames == 0:
        return np.zeros(0, dtype=bool)
    energy = np.sqrt(np.mean(channel[: frames * size].reshape(frames, size).astype("float64") ** 2, axis=1))
    peak = float(np.percentile(energy, 99))
    threshold = max(peak * 0.1, 10 ** (-50 / 20))
    active = energy > threshold
    hang = int(0.2 / FRAME_SECONDS)
    held = active.copy()
    for index in np.flatnonzero(active):
        held[index:index + hang] = True
    return held


def _onsets(active) -> list[int]:
    return [index for index in range(len(active)) if active[index] and (index == 0 or not active[index - 1])]


def analyze_dual_recording(data: bytes) -> dict:
    import numpy as np
    import soundfile
    samples, rate = soundfile.read(io.BytesIO(data), always_2d=True)
    if samples.shape[1] < 2:
        return {"error": "recording_not_dual_channel"}
    first = _activity(samples[:, 0], rate)
    second = _activity(samples[:, 1], rate)
    first_on = _onsets(first)
    second_on = _onsets(second)
    agent_index = 0 if (first_on[:1] or [10 ** 9])[0] <= (second_on[:1] or [10 ** 9])[0] else 1
    agent, caller = (first, second) if agent_index == 0 else (second, first)
    caller_onsets = _onsets(caller)
    quiet = int(SILENCE_TO_STOP_SECONDS / FRAME_SECONDS)
    barge = []
    for onset in caller_onsets:
        if onset < len(agent) and agent[onset]:
            stop = None
            for index in range(onset, len(agent) - quiet + 1):
                if not agent[index:index + quiet].any():
                    stop = index
                    break
            barge.append(None if stop is None else round((stop - onset) * FRAME_SECONDS, 3))
    responses = []
    agent_onsets = _onsets(agent)
    for onset in caller_onsets:
        end = onset
        while end < len(caller) and caller[end]:
            end += 1
        following = [candidate for candidate in agent_onsets if candidate >= end]
        if following:
            responses.append(round((following[0] - end) * FRAME_SECONDS, 3))
    measured = [value for value in barge if value is not None]
    ordered = sorted(responses)
    return {
        "duration_seconds": round(len(samples) / rate, 2),
        "sample_rate": int(rate),
        "agent_channel": agent_index,
        "agent_talk_seconds": round(float(agent.sum()) * FRAME_SECONDS, 2),
        "caller_talk_seconds": round(float(caller.sum()) * FRAME_SECONDS, 2),
        "barge_in_events": len(barge),
        "barge_in_stop_seconds": barge,
        "barge_in_stop_max_seconds": max(measured) if measured else None,
        "barge_in_never_stopped": sum(value is None for value in barge),
        "response_gap_seconds": responses,
        "response_gap_median_seconds": ordered[len(ordered) // 2] if ordered else None,
        "response_gap_p90_seconds": ordered[min(len(ordered) - 1, int(len(ordered) * 0.9))] if ordered else None,
    }


def _download_recording(url: str) -> bytes:
    from backend.voice.outbound import _get_signalwire_base
    allowed = urlsplit(_get_signalwire_base()).netloc
    parts = urlsplit(url)
    if parts.scheme != "https" or parts.netloc != allowed:
        raise ValueError("Recording URL is not on the configured provider space")
    if not parts.path.endswith((".wav", ".mp3")):
        url = url + ".wav"
    with httpx.Client() as client:
        response = client.get(url, auth=_auth(), timeout=60, follow_redirects=True)
        response.raise_for_status()
        return response.content


async def _execute(run: dict) -> None:
    from backend.lib import db
    run_id = run["id"]
    try:
        if run["kind"] == "discover":
            result = await run_in_threadpool(_discover)
            await run_in_threadpool(db.update_synthetic_harness_run, run_id, "done", result)
        elif run["kind"] == "call":
            result = await run_in_threadpool(_place_call, run)
            await run_in_threadpool(db.update_synthetic_harness_run, run_id, None, result)
        elif run["kind"] == "sms":
            result = await run_in_threadpool(_send_sms, run)
            await run_in_threadpool(db.update_synthetic_harness_run, run_id, "done", result)
        logger.info("synthetic_harness_executed run_id={} kind={}", run_id, run["kind"])
    except Exception as error:
        logger.error("synthetic_harness_failed run_id={} type={}", run_id, type(error).__name__)
        try:
            await run_in_threadpool(db.update_synthetic_harness_run, run_id, "failed", {"error": type(error).__name__, "detail": str(error)[:200]})
        except Exception:
            logger.error("synthetic_harness_failure_not_recorded run_id={}", run_id)


async def harness_loop() -> None:
    from backend.lib import db
    worker = f"{socket.gethostname()}:{os.getpid()}"
    logger.info("synthetic_harness_started")
    tasks: set[asyncio.Task] = set()
    while True:
        try:
            run = await run_in_threadpool(db.claim_synthetic_harness_run, worker)
            if run:
                task = asyncio.create_task(_execute(run))
                tasks.add(task)
                task.add_done_callback(tasks.discard)
                continue
        except Exception as error:
            logger.error("synthetic_harness_claim_failed type={}", type(error).__name__)
        await asyncio.sleep(3)


async def _owned_call_run(run_id: str) -> dict | None:
    if not harness_enabled():
        return None
    from backend.lib import db
    run = await run_in_threadpool(db.get_synthetic_harness_run, run_id)
    return run if run and run.get("kind") == "call" else None


@router.post("/voice/synthetic/script/{run_id}")
async def synthetic_script(request: Request, run_id: str) -> Response:
    if not await _owned_call_run(run_id):
        return Response(status_code=404)
    return PlainTextResponse(content=build_script_laml(run_id), media_type="text/xml")


@router.post("/voice/synthetic/status/{run_id}")
async def synthetic_status(request: Request, run_id: str) -> Response:
    run = await _owned_call_run(run_id)
    if not run:
        return Response(status_code=404)
    from backend.lib import db
    form = await request.form()
    status = str(form.get("CallStatus", "")).strip()
    duration = str(form.get("CallDuration", "0")).strip()
    patch = {"call_status": status, "call_duration_seconds": int(duration) if duration.isdigit() else 0}
    final = "failed" if status in TERMINAL_CALL_STATUSES - {"completed"} else None
    await run_in_threadpool(db.update_synthetic_harness_run, run_id, final, patch)
    return Response(status_code=204)


@router.post("/voice/synthetic/recording/{run_id}")
async def synthetic_recording(request: Request, run_id: str) -> Response:
    run = await _owned_call_run(run_id)
    if not run:
        return Response(status_code=404)
    from backend.lib import db
    form = await request.form()
    if str(form.get("RecordingStatus", "")).strip() != "completed":
        return Response(status_code=204)
    patch = {"recording_sid": str(form.get("RecordingSid", "")), "recording_channels": str(form.get("RecordingChannels", ""))}
    try:
        audio = await run_in_threadpool(_download_recording, str(form.get("RecordingUrl", "")))
        patch["analysis"] = await run_in_threadpool(analyze_dual_recording, audio)
        status = "done"
    except Exception as error:
        patch["analysis_error"] = type(error).__name__
        status = "failed"
    await run_in_threadpool(db.update_synthetic_harness_run, run_id, status, patch)
    return Response(status_code=204)
