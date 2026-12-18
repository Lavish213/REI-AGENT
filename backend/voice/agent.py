from __future__ import annotations

import asyncio
import json
import os
import re
from datetime import UTC, datetime
from typing import Any

from backend.voice.outcomes import CALL_OUTCOMES, derive_call_outcome

from loguru import logger

from pipecat.adapters.schemas.function_schema import FunctionSchema
from pipecat.adapters.schemas.tools_schema import ToolsSchema
from pipecat.audio.vad.silero import SileroVADAnalyzer
from pipecat.audio.vad.vad_analyzer import VADParams

from pipecat.frames.frames import (
    AudioRawFrame,
    EndFrame,
    BotStoppedSpeakingFrame,
    InterruptionFrame,
    TTSSpeakFrame,
    UserStartedSpeakingFrame,
    TranscriptionFrame,
    TTSTextFrame,
)
from pipecat.pipeline.pipeline import Pipeline
from pipecat.workers.runner import WorkerRunner
from pipecat.pipeline.worker import PipelineParams, PipelineWorker, ProcessorUnusablePolicy
from pipecat.processors.aggregators.llm_context import LLMContext
from pipecat.processors.aggregators.llm_response_universal import (
    LLMContextAggregatorPair,
    LLMUserAggregatorParams,
)
from pipecat.processors.frame_processor import FrameDirection, FrameProcessor
from pipecat.serializers.twilio import TwilioFrameSerializer
from pipecat.services.anthropic.llm import AnthropicLLMService
from pipecat.services.deepgram.tts import DeepgramTTSService
from pipecat.services.deepgram.stt import DeepgramSTTService
from pipecat.services.llm_service import FunctionCallParams
from pipecat.transports.websocket.fastapi import FastAPIWebsocketParams, FastAPIWebsocketTransport

from backend.lib.db import insert_call, update_lead_for_disposition
from backend.qa.grader import grade_call
from backend.voice.deal_heat_scorer import DealHeatScorer
from backend.voice.emotional_state_engine import EmotionalStateEngine
from backend.voice.fatigue_detector import FatigueDetector
from backend.voice.microstate_engine import MicrostateEngine
from backend.voice.momentum_tracker import MomentumTracker
from backend.voice.objective_engine import ObjectiveEngine
from backend.voice.processors.analysis_callbacks import AnalysisCallbackProcessor
from backend.voice.processors.backchannel import BackchannelProcessor
from backend.voice.call_brief_loader import load_brief_into_ctx
from backend.voice.processors.bob_fact_journal import BobFactJournalProcessor
from backend.voice.processors.context_tracker import CallContext, ContextTrackerProcessor, ContextStateProcessor
from backend.voice.resistance_tracker import ResistanceTracker
from backend.voice.runtime_orchestrator import RuntimeOrchestrator
from backend.voice.seller_profile_engine import SellerProfileEngine
from backend.voice.silence_handler import SilenceHandler
from backend.voice.tools import SOPHIA_TOOLS, execute_tool
from backend.voice.processors.fair_housing import FairHousingFilter
from backend.voice.processors.compliance_output_filter import ComplianceOutputFilter
from backend.voice.processors.ai_identity import AIIdentityProcessor
from backend.voice.processors.input_guard import InputGuardProcessor
from backend.voice.processors.ai_softener import AISoftenerProcessor
from backend.voice.processors.sentence_streamer import SentenceStreamProcessor
from backend.voice.processors.speech_output import SpeechOutputProcessor
from backend.voice.processors.latency_tracker import LatencyTracker, LatencyTrackerProcessor
from backend.voice.turn_controller import TurnController

from backend.voice.trust_tracker import TrustTracker
from backend.voice.processors.speech_understanding import SpeechUnderstandingProcessor
from backend.voice.conversation_policy import ConversationTurnReset, ConversationPolicyProcessor, remember_assistant_turn

_MD_STRIP_PATTERN = re.compile(r"^#{1,3}\s+|[*`]|^---+$", re.MULTILINE)

_DEFAULT_LLM_MODEL = "claude-haiku-4-5-20251001"
_DEFAULT_DEEPGRAM_MODEL = "nova-3"

_MAX_QA_TIMEOUT = 30.0
_MAX_TRANSCRIPT_INTEL_TIMEOUT = 60.0
_MAX_WORKFLOW_TIMEOUT = 15.0
_STREAM_SID_TIMEOUT = 2.0
_STREAM_SID_MAX_READS = 5

def _require_env(name: str) -> str:
    value = os.environ.get(name, "").strip()
    if not value:
        raise RuntimeError(f"{name} missing")
    return value


def _strip_markdown(text: str) -> str:
    text = _MD_STRIP_PATTERN.sub("", text)
    text = re.sub(r"\n{3,}", "\n\n", text)
    return text.strip()


def _build_opener(call_context: dict[str, Any]) -> str:
    if call_context.get("spanish_detected"):
        return "Hola, soy Sophia, asistente automatizada de San Joaquin House Buyers."
    if not call_context.get("is_outbound"):
        return "Hey, this is Sophia, the automated assistant with San Joaquin House Buyers."
    name = (call_context.get("owner_first_name") or "").strip()
    question = f"Am I speaking with {name}?" if name and name.lower() != "there" else "Am I speaking with the property owner?"
    return "Hey, this is Sophia, the automated assistant with San Joaquin House Buyers. " + question


def _flag_enabled(name: str) -> bool:
    return os.environ.get(name, "").strip().lower() in ("1", "true", "yes", "on")


def _assert_pipeline_safety(processors: list) -> None:
    types = {type(p).__name__ for p in processors}
    required = {"AISoftenerProcessor", "ComplianceOutputFilter", "FairHousingFilter", "SentenceStreamProcessor"}
    missing = required - types
    if missing:
        raise RuntimeError(f"PIPELINE_SAFETY_VIOLATION: {missing} missing — refusing to start")



def _load_prompt_file(prompts_dir: str, filename: str) -> str:
    path = os.path.join(prompts_dir, filename)
    if not os.path.exists(path):
        logger.warning("prompt file missing path={}", path)
        return ""
    with open(path, encoding="utf-8") as file:
        return file.read().strip()


def _load_system_prompt(call_context: dict[str, Any], spanish: bool = False) -> str:
    from backend.voice.prompt_budget import apply_budget
    prompts_dir = os.path.join(os.path.dirname(__file__), "prompts")

    prompt_parts = [_load_prompt_file(prompts_dir, "sophia_runtime.md")]

    if spanish:
        prompt_parts.append(_load_prompt_file(prompts_dir, "sophia_extended.md"))
        prompt_parts.append(
            "LANGUAGE MODE: SPANISH DETECTED\n\n"
            "The caller is speaking Spanish. "
            "Switch fully to Spanish now. "
            "Use Sophia's natural Central Valley California Spanish. "
            "Do not sound like textbook Spanish. "
            "Code-switch only when natural. "
            "Keep responses short and conversational."
        )



    base_prompt = "\n\n".join(part for part in prompt_parts if part)
    property_context_str = call_context.get("property_context_str", "Caller: unknown. Address: unknown. Call type: inbound.")

    from backend.contracts.intel_packet import build_prompt_intel_slice
    intel_slice = ""
    if call_context.get("lead") and call_context["lead"].get("id"):
        try:
            from backend.lib.db import load_intel_packet
            from backend.contracts.intel_packet import migrate_packet
            raw_packet = load_intel_packet(call_context["lead"]["id"])
            if raw_packet:
                intel_slice = build_prompt_intel_slice(migrate_packet(raw_packet))
        except Exception:
            pass

    full_prompt = "\n\n".join(part for part in (base_prompt.rstrip(), "VERIFIED CALL CONTEXT\n" + property_context_str, intel_slice) if part)
    full_prompt += "\n\nCONVERSATION RULES\nYou are an automated assistant. Answer identity questions truthfully. Never invent a personal biography or claim to be human. React to the caller's actual words first. Use one or two short sentences and at most one simple question. Wait for the caller to finish; do not fill every pause. A yes, no, correction, or stop request is meaningful. A vague or nonsensical answer is not discovery: say you did not understand and ask a simpler version of the same question. A calm low-motivation answer is still a valid answer; never dig for distress. Use known seller facts selectively so the response feels specific, but never recite the state summary or repeat painful details verbatim. Avoid canned turn openers such as Great, Perfect, Absolutely, I hear you, and That makes sense. Do not pitch or propose a walkthrough until motivation, preferred timeline, and property condition are known. Never read internal test labels, database notes, or instructions aloud. Never claim a booking, callback, transfer, or message succeeded unless its tool confirms success. Ask for an explicit date and time when scheduling is ambiguous. Repeat the date, local time, timezone, and address for confirmation before booking. Use only approved verified pricing; never invent an offer. If a tool fails, say so plainly and offer a human follow-up."

    full_prompt = apply_budget(full_prompt)
    full_prompt = _strip_markdown(full_prompt)
    return full_prompt


def _load_boss_prompt(briefing: str) -> str:
    return f"""You are Sophia Reyes, acquisitions coordinator for San Joaquin House Buyers.

You are talking to Angelo, your boss.
This is a private owner check-in call.

Be casual, direct, and natural.
No seller persona.
No scripts.

You know the pipeline.
You give real numbers and real talk.

You can answer questions about:
- specific leads
- scores
- ARVs
- MAOs
- call history
- follow-up status

Keep answers tight.
Angelo is busy.

PIPELINE BRIEFING

{briefing}""".strip()


def _build_tools_schema() -> ToolsSchema:
    schemas: list[FunctionSchema] = []
    for tool in SOPHIA_TOOLS:
        input_schema = tool.get("input_schema", {})
        schemas.append(
            FunctionSchema(
                name=tool["name"],
                description=tool["description"],
                properties=input_schema.get("properties", {}),
                required=input_schema.get("required", []),
            )
        )
    return ToolsSchema(standard_tools=schemas)


def _make_tool_handler(tool_name: str, call_ctx: CallContext | None = None, lf_trace=None):
    async def handler(params: FunctionCallParams) -> None:
        try:
            result = await asyncio.to_thread(
                execute_tool,
                tool_name,
                dict(params.arguments),
                call_ctx,
                lf_trace,
            )
        except Exception as error:
            logger.exception("tool execution failed tool={} error={}", tool_name, str(error))
            result = {"success": False, "error": str(error)}
        await params.result_callback(result)
        if call_ctx is not None and getattr(call_ctx, "lead_id", None) and getattr(call_ctx, "_call_sid", None):
            from backend.karpathys.business import refresh_business
            pending = getattr(call_ctx, '_business_refresh_task', None)
            if pending is None or pending.done():
                call_ctx._business_refresh_task = asyncio.create_task(refresh_business(call_ctx._call_sid, call_ctx.lead_id))
        if call_ctx is not None and getattr(call_ctx, "call_should_end", False):
            logger.info("tool_handler call_should_end=True — cancelling task tool={}", tool_name)
            if call_ctx._task_ref is not None:
                frames = [InterruptionFrame(), EndFrame()] if tool_name == "transfer_call" else [InterruptionFrame(), TTSSpeakFrame("Thanks for your time. Take care."), EndFrame()]
                await call_ctx._task_ref.queue_frames(frames)
    return handler


async def _build_tts(call_ctx_ref: CallContext):
    default_provider = "cartesia" if os.environ.get("CARTESIA_API_KEY") and os.environ.get("CARTESIA_VOICE_ID") else "deepgram"
    provider = os.environ.get("VOICE_TTS_PROVIDER", default_provider).lower()
    if provider == "cartesia":
        from pipecat.services.cartesia.tts import CartesiaTTSService
        from pipecat.transcriptions.language import Language
        return CartesiaTTSService(
            api_key=_require_env("CARTESIA_API_KEY"),
            sample_rate=8000,
            settings=CartesiaTTSService.Settings(
                voice=_require_env("CARTESIA_VOICE_ID"),
                model=os.environ.get("CARTESIA_MODEL", "sonic-3"),
                language=Language.EN,
            ),
        )
    if provider != "deepgram":
        raise ValueError("VOICE_TTS_PROVIDER must be cartesia or deepgram")
    api_key = _require_env("DEEPGRAM_API_KEY")
    model = os.environ.get("DEEPGRAM_TTS_MODEL", "aura-2-thalia-en")
    logger.info("tts active provider=deepgram model={}", model)
    return DeepgramTTSService(
        api_key=api_key,
        sample_rate=8000,
        encoding="linear16",
        settings=DeepgramTTSService.Settings(
            model=model,
        ),
    )


async def _create_stt_service(api_key: str, spanish: bool) -> DeepgramSTTService:
    language = "es" if spanish else "en-US"
    model = os.environ.get("DEEPGRAM_MODEL", _DEFAULT_DEEPGRAM_MODEL)

    logger.info("deepgram stt initializing model={} language={}", model, language)

    return DeepgramSTTService(
        api_key=api_key,
        sample_rate=16000,
        ttfs_p99_latency=0.8,
        settings=DeepgramSTTService.Settings(
            model=model,
            language=language,
            interim_results=True,
            endpointing=200,
            numerals=True,
        ),
    )


class TTSFrameProbe(FrameProcessor):
    _LIFECYCLE_TYPES = frozenset(["TTSStartedFrame", "TTSStoppedFrame", "ErrorFrame"])
    _AUDIO_TYPES = frozenset(["TTSAudioRawFrame", "OutputAudioRawFrame"])

    def __init__(self):
        super().__init__()
        self._audio_logged = 0

    async def process_frame(self, frame, direction: FrameDirection):
        frame_type = type(frame).__name__

        if frame_type in self._LIFECYCLE_TYPES:
            logger.debug("tts_probe frame={} direction={}", frame_type, direction)
        elif frame_type in self._AUDIO_TYPES and self._audio_logged < 3:
            self._audio_logged += 1
            logger.debug(
                "tts_probe audio frame={} size={} sample_rate={} count={}",
                frame_type,
                len(frame.audio) if hasattr(frame, "audio") else 0,
                getattr(frame, "sample_rate", "unknown"),
                self._audio_logged,
            )

        await super().process_frame(frame, direction)
        await self.push_frame(frame, direction)


class TranscriptJournal(FrameProcessor):
    def __init__(self, call_ctx, speaker):
        super().__init__(enable_direct_mode=True)
        self._ctx = call_ctx
        self._speaker = speaker
        self._spoken_text = ""

    async def process_frame(self, frame, direction):
        await super().process_frame(frame, direction)
        if isinstance(frame, UserStartedSpeakingFrame):
            self._spoken_text = ""
        expected = TranscriptionFrame if self._speaker == "user" else (TTSTextFrame, TTSSpeakFrame)
        if direction == FrameDirection.DOWNSTREAM and isinstance(frame, expected) and frame.text.strip():
            self._ctx.transcript_events.append({"role": self._speaker, "content": frame.text.strip()})
            sid = getattr(self._ctx, "_call_sid", "")
            if sid:
                from backend.karpathys import emitter, client
                queued = await emitter.emit_turn_completed(sid, self._speaker, frame.text.strip(), turn_index=len(self._ctx.transcript_events) - 1)
                if client.delivery_target() is not None and not queued:
                    raise RuntimeError("Conversation journal unavailable")
            if self._speaker == "assistant":
                separator = "" if getattr(frame, "includes_inter_frame_spaces", False) or not self._spoken_text else " "
                self._spoken_text = (self._spoken_text + separator + frame.text)[-4096:]
                if "?" in self._spoken_text:
                    remember_assistant_turn(self._ctx, self._spoken_text)
                    self._spoken_text = self._spoken_text.rsplit("?", 1)[-1]
        await self.push_frame(frame, direction)


class BotSpeakingMonitor(FrameProcessor):
    def __init__(self, silence_handler: SilenceHandler):
        super().__init__()
        self._sh = silence_handler

    async def process_frame(self, frame, direction: FrameDirection):
        await super().process_frame(frame, direction)
        if isinstance(frame, BotStoppedSpeakingFrame):
            self._sh.start_timer()
            logger.debug("bot_speaking_monitor bot_stopped_speaking")
        elif isinstance(frame, UserStartedSpeakingFrame):
            self._sh.cancel_timer()
            self._sh.reset_consecutive()
            logger.debug("bot_speaking_monitor user_started_speaking")
        await self.push_frame(frame, direction)


class _LoggingWebSocket:
    def __init__(self, ws):
        self._ws = ws
        self._send_count = 0

    async def send_text(self, data: str) -> None:
        self._send_count += 1
        try:
            parsed = json.loads(data)
            event = parsed.get("event", "unknown")
            if event == "media":
                payload_len = len(parsed.get("media", {}).get("payload", ""))
                if self._send_count <= 3:
                    logger.debug(
                        "ws_send_text count={} event=media payload_len={}",
                        self._send_count,
                        payload_len,
                    )
            else:
                logger.debug("ws_send_text count={} event={}", self._send_count, event)
        except Exception:
            logger.debug("ws_send_text non_json len={}", len(data))
        await self._ws.send_text(data)

    def __getattr__(self, name):
        return getattr(self._ws, name)


class _LoggingTwilioSerializer(TwilioFrameSerializer):
    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        self._packet_count = 0

    async def serialize(self, frame):
        if isinstance(frame, AudioRawFrame):
            self._packet_count += 1
            if self._packet_count <= 3:
                logger.debug(
                    "serializer_enter count={} bytes={} sample_rate={}",
                    self._packet_count,
                    len(frame.audio),
                    getattr(frame, "sample_rate", "unknown"),
                )

        result = await super().serialize(frame)

        if isinstance(frame, AudioRawFrame) and result is None:
            logger.error(
                "serializer_none count={} sample_rate={}",
                self._packet_count,
                getattr(frame, "sample_rate", "unknown"),
            )

        return result


def _build_answering_detector(call_context: dict[str, Any], call_ctx, call_sid: str, boss_mode: bool):
    from backend.voice.answering import AnsweringDetector, anthropic_classifier, answering_detection_enabled
    if boss_mode or not call_context.get("is_outbound") or not answering_detection_enabled():
        return None
    from backend.voice.outbound import build_screening_text, build_voicemail_text
    lead = call_context.get("lead") or {}
    prop = lead.get("properties") or {"address": call_context.get("address") or "your property"}
    lead_id = call_context.get("lead_id") or ""

    async def record(outcome: str) -> None:
        call_ctx.answer_outcome = outcome
        provider_outcome = {"voicemail": "voicemail", "unreachable": "failed"}.get(outcome)
        if provider_outcome and lead_id and call_sid:
            from backend.lib.db import update_lead_call_outcome
            await asyncio.to_thread(update_lead_call_outcome, lead_id, provider_outcome, call_sid)

    return AnsweringDetector(
        classifier=anthropic_classifier(),
        voicemail_text=build_voicemail_text(lead, prop),
        screening_text=build_screening_text(lead, prop),
        opener_text=_build_opener(call_context),
        on_outcome=record,
    )


async def _monitor_call_capacity(task, lead_id: str, call_sid: str, interval: float = 30.0) -> None:
    from backend.voice.outbound import _renew_call_slot
    failures = 0
    while True:
        await asyncio.sleep(interval)
        if await asyncio.to_thread(_renew_call_slot, lead_id, call_sid):
            failures = 0
        else:
            failures += 1
            if failures >= 3:
                logger.error("call_capacity_lease_lost lead_id={} call_sid={}", lead_id, call_sid)
                await task.cancel()
                return


def _maximum_call_seconds() -> int:
    value = int(os.environ.get("VOICE_MAX_CALL_SECONDS", "1200"))
    if not 60 <= value <= 3000:
        raise ValueError("VOICE_MAX_CALL_SECONDS must be between 60 and 3000")
    return value


async def run_sophia_agent(
    websocket,
    call_sid: str,
    call_context: dict[str, Any],
    startup_clips: dict | None = None,
    metrics_store: dict | None = None,
) -> None:
    del startup_clips

    logger.info("sophia agent starting call_sid={}", call_sid)

    from backend.observability import trace_call_start
    lf_trace = trace_call_start(call_sid, call_context)

    stream_sid = call_context.get("stream_sid")
    if not stream_sid:
        raise ValueError("A validated media stream ID is required")

    spanish_detected = bool(call_context.get("spanish_detected"))
    lead = call_context.get("lead")
    seller_memory = None

    if lead and lead.get("id"):
        seller_memory = call_context.get("seller_memory")
        if seller_memory is None:
            from backend.voice.memory import SellerMemory
            seller_memory = await asyncio.to_thread(SellerMemory.load, lead["id"])

    if call_context.get("boss_mode"):
        system_prompt = _load_boss_prompt(call_context.get("briefing", "No briefing available."))
    else:
        system_prompt = _load_system_prompt(call_context, spanish=spanish_detected)

    logging_ws = _LoggingWebSocket(websocket)

    transport = FastAPIWebsocketTransport(
        websocket=logging_ws,
        params=FastAPIWebsocketParams(
            audio_in_enabled=True,
            audio_out_enabled=True,
            audio_out_sample_rate=8000,
            add_wav_header=False,
            serializer=_LoggingTwilioSerializer(
                stream_sid=stream_sid,
                params=TwilioFrameSerializer.InputParams(auto_hang_up=False),
            ),
        ),
    )

    stt = await _create_stt_service(_require_env("DEEPGRAM_API_KEY"), spanish_detected)

    voice_model = os.environ.get("VOICE_LLM_MODEL", _DEFAULT_LLM_MODEL)

    llm = AnthropicLLMService(
        api_key=_require_env("ANTHROPIC_API_KEY"),
        settings=AnthropicLLMService.Settings(
            model=voice_model,
            enable_prompt_caching=True,
            max_tokens=300,
            temperature=0.6,
        ),
    )

    logger.info("voice llm model={}", voice_model)

    call_ctx = CallContext()
    call_ctx._call_sid = call_sid
    if call_context.get("address"):
        call_ctx.address_known = True
        call_ctx.property_address = call_context["address"]
    call_ctx.is_outbound = bool(call_context.get("is_outbound", False))
    if call_context.get("situation_label"):
        call_ctx.situation_label = call_context["situation_label"]
    if call_context.get("initial_trust_score"):
        call_ctx.trust_score = float(call_context["initial_trust_score"])

    if call_context.get("normalized_phone"):
        call_ctx.seller_phone = call_context["normalized_phone"]
    call_ctx.memory_context_str = call_context.get("memory_context_str", "")
    if seller_memory:
        call_ctx.memory_context_str = seller_memory.to_prompt_context()
    lead = call_context.get("lead")
    if lead and lead.get("id"):
        call_ctx.lead_id = lead["id"]
    load_brief_into_ctx(call_ctx, call_context.get("call_brief"))

    if lead and lead.get("id"):
        try:
            from backend.lib.intel_assembler import assemble_intel_packet
            preloaded = call_context.get("preloaded_intel_packet")
            if preloaded:
                packet = preloaded
                logger.info("intel_packet using preloaded lead_id={}", lead["id"])
            else:
                packet = await asyncio.wait_for(
                    asyncio.to_thread(assemble_intel_packet, lead["id"]),
                    timeout=5.0,
                )
            call_ctx.intel_packet = packet
            call_ctx.packet_version = packet.get("packet_version", 1)
            call_ctx.fallback_mode = not packet.get("safe_for_live_call", False)
            call_ctx.packet_state = packet.get("packet_state", "system_assembled")
            call_ctx.action_permissions = packet.get("action_permissions", {})
            call_ctx.conflict_active = packet.get("packet_state") == "conflicted"
            call_ctx.extracted_entities = {}
            brief = call_context.get("call_brief") or packet.get("call_brief")
            load_brief_into_ctx(call_ctx, brief)
            if call_ctx.conflict_active:
                call_ctx.runtime_instruction = "[Intel conflict detected. Ask operator before discussing offers or strategy.]"
            logger.info("intel_packet loaded lead_id={} state={}", lead["id"], call_ctx.packet_state)
        except (asyncio.TimeoutError, Exception) as intel_err:
            logger.warning("intel_packet_load_failed entering fallback mode error={}", str(intel_err))
            call_ctx.fallback_mode = True
            call_ctx.packet_state = "fallback"
            from backend.contracts.intel_packet import DEFAULT_FALLBACK_PERMISSIONS
            call_ctx.action_permissions = DEFAULT_FALLBACK_PERMISSIONS
            call_ctx.intel_packet = {"packet_state": "fallback", "action_permissions": DEFAULT_FALLBACK_PERMISSIONS}

    if metrics_store is not None:
        metrics_store[call_sid] = call_ctx

    boss_mode = bool(call_context.get("boss_mode", False))

    if not boss_mode:
        for tool in SOPHIA_TOOLS:
            llm.register_function(
                tool["name"],
                _make_tool_handler(tool["name"], call_ctx, lf_trace),
            )

    tts = await _build_tts(call_ctx)

    messages = [
        {
            "role": "system",
            "content": [
                {
                    "type": "text",
                    "text": system_prompt,
                    "cache_control": {"type": "ephemeral"},
                }
            ],
        }
    ]

    context = LLMContext(
        messages=messages,
        tools=_build_tools_schema() if not boss_mode else None,
    )

    emotional_engine = EmotionalStateEngine(call_ctx)
    trust_tracker = TrustTracker(call_ctx)
    resistance_tracker = ResistanceTracker(call_ctx)
    momentum_tracker = MomentumTracker(call_ctx)
    fatigue_detector = FatigueDetector(call_ctx)
    deal_heat_scorer = DealHeatScorer(call_ctx)
    seller_profile_engine = SellerProfileEngine(call_ctx)
    microstate_engine = MicrostateEngine(call_ctx)
    objective_engine = ObjectiveEngine()
    runtime_orchestrator = RuntimeOrchestrator()
    context_tracker = ContextTrackerProcessor(call_ctx=call_ctx, llm_context=context)
    context_tracker.set_objective_engine(objective_engine)
    analysis_callbacks = AnalysisCallbackProcessor(
        call_ctx=call_ctx,
        emotional_engine=emotional_engine,
        trust_tracker=trust_tracker,
        resistance_tracker=resistance_tracker,
        momentum_tracker=momentum_tracker,
        fatigue_detector=fatigue_detector,
        deal_heat_scorer=deal_heat_scorer,
        seller_profile_engine=seller_profile_engine,
        microstate_engine=microstate_engine,
        runtime_orchestrator=runtime_orchestrator,
    )
    sentence_streamer = SentenceStreamProcessor()
    ai_softener = AISoftenerProcessor(call_ctx=call_ctx)
    latency_tracker = LatencyTracker()
    ai_identity = AIIdentityProcessor(call_ctx=call_ctx)
    input_guard = InputGuardProcessor(call_ctx=call_ctx)

    silence_handler = SilenceHandler(call_ctx, task=None)
    bot_speaking_monitor = BotSpeakingMonitor(silence_handler)

    context_aggregator = LLMContextAggregatorPair(
        context,
        user_params=LLMUserAggregatorParams(
            vad_analyzer=SileroVADAnalyzer(
                sample_rate=16000,
                params=VADParams(
                    confidence=0.7,
                    start_secs=0.3,
                    stop_secs=0.8,
                    min_volume=0.3,
                ),
            ),
            user_turn_stop_timeout=1.0,
        ),
    )

    answering = _build_answering_detector(call_context, call_ctx, call_sid, boss_mode)

    backchannel = BackchannelProcessor(call_ctx=call_ctx) if _flag_enabled("VOICE_BACKCHANNEL_ENABLED") else None
    if backchannel is not None:
        logger.info("backchannel_enabled call_sid={}", call_context.get("call_sid"))

    pipeline = Pipeline(
        [
            processor
            for processor in [
            transport.input(),
            LatencyTrackerProcessor(latency_tracker),
            stt,
            *([answering] if answering else []),
            ConversationTurnReset(call_ctx),
            SpeechUnderstandingProcessor(call_ctx),
            input_guard,
            TranscriptJournal(call_ctx, "user"),
            ai_identity,
            emotional_engine,
            trust_tracker,
            resistance_tracker,
            momentum_tracker,
            fatigue_detector,
            deal_heat_scorer,
            seller_profile_engine,
            microstate_engine,
            backchannel,
            context_tracker,
            BobFactJournalProcessor(call_ctx),
            analysis_callbacks,
            TurnController(call_ctx),
            ConversationPolicyProcessor(call_ctx),
            context_aggregator.user(),
            ContextStateProcessor(context_tracker),
            llm,
            sentence_streamer,
            ai_softener,
            SpeechOutputProcessor(),
            FairHousingFilter(),
            ComplianceOutputFilter(call_ctx=call_ctx),
            TranscriptJournal(call_ctx, "assistant"),
            tts,
            *([answering.gate()] if answering else []),
            LatencyTrackerProcessor(latency_tracker),
            TTSFrameProbe(),
            transport.output(),
            bot_speaking_monitor,
            context_aggregator.assistant(),
            ]
            if processor is not None
        ]
    )

    _assert_pipeline_safety(pipeline._processors)

    is_outbound_call = bool(call_context.get("is_outbound"))
    if is_outbound_call:
        call_ctx._opener_text = _build_opener(call_context)
        call_ctx._opener_fired = False
        call_ctx._task_ref = None

    task = PipelineWorker(
        pipeline,
        processor_unusable_policy=ProcessorUnusablePolicy.CANCEL,
        params=PipelineParams(
            enable_metrics=True,
            enable_usage_metrics=True,
            audio_in_sample_rate=16000,
            audio_out_sample_rate=8000,
        ),
    )

    silence_handler._task = task
    call_ctx._task_ref = task
    background_tasks: set[asyncio.Task] = set()

    def spawn(coroutine):
        child = asyncio.create_task(coroutine)
        background_tasks.add(child)
        child.add_done_callback(background_tasks.discard)
        return child

    @transport.event_handler("on_client_connected")
    async def on_connected(transport, client):
        del transport, client
        if call_ctx._opener_fired:
            return
        logger.info("client connected call_sid={}", call_sid)
        from backend.karpathys import emitter
        queued = await emitter.emit_call_created(call_sid, call_context)
        from backend.karpathys.business import refresh_business
        spawn(refresh_business(call_sid, call_ctx.lead_id))
        from backend.karpathys.client import delivery_target
        if delivery_target() is not None and not queued:
            await task.queue_frames([TTSSpeakFrame("I'm Sophia, an AI assistant. Our system is unavailable right now. Please try again later."), EndFrame()])
            return
        if call_context.get("is_outbound") and call_ctx.lead_id:
            spawn(_monitor_call_capacity(task, call_ctx.lead_id, call_sid))
        call_ctx._opener_fired = True
        call_ctx.awaiting_owner_confirmation = bool(call_context.get("is_outbound"))
        await task.queue_frames([TTSSpeakFrame(_build_opener(call_context))])

    @transport.event_handler("on_client_disconnected")
    async def on_disconnected(transport, client):
        del transport, client
        logger.info("client disconnected call_sid={}", call_sid)
        from backend.karpathys import emitter
        await emitter.emit_call_ended(call_sid)
        await task.cancel()

    runner = WorkerRunner(handle_sigint=False)
    await runner.add_workers(task)

    try:
        await asyncio.wait_for(runner.run(), timeout=_maximum_call_seconds())
    except asyncio.TimeoutError:
        logger.warning("maximum_call_duration reached call_sid={}", call_sid)
        await task.cancel()
    except asyncio.CancelledError:
        logger.warning("sophia agent cancelled call_sid={}", call_sid)
        raise
    except Exception as error:
        logger.exception("sophia agent error call_sid={} error={}", call_sid, str(error))
    finally:
        silence_handler.cancel_timer()
        for child in tuple(background_tasks):
            child.cancel()
        if background_tasks:
            await asyncio.gather(*background_tasks, return_exceptions=True)
        await _handle_call_end(
            call_sid=call_sid,
            call_context=call_context,
            context=context,
            call_ctx=call_ctx,
            seller_memory=seller_memory,
            lf_trace=lf_trace,
        )


async def _handle_call_end(
    call_sid: str,
    call_context: dict[str, Any],
    context: LLMContext,
    call_ctx: CallContext | None = None,
    seller_memory=None,
    lf_trace=None,
) -> None:
    logger.info("handling call end call_sid={}", call_sid)

    try:
        transcript = _build_transcript(call_ctx.transcript_events if call_ctx is not None else context.messages)
        disposition = call_ctx.disposition if call_ctx else None

        from backend.karpathys import emitter
        chunks = _build_transcript_chunks_from_text(transcript)
        lead = call_context.get("lead")
        if chunks:
            await emitter.emit_transcript_completed(call_sid, None, lead.get("id") if lead else None, len(chunks), chunks)
        await emitter.emit_call_completed(call_sid, disposition, call_ctx.turn_count if call_ctx else 0, len(transcript))

        if seller_memory and transcript:
            try:
                summary_label = (
                    f"Call {call_sid[:8]}: "
                    f"disposition={disposition or 'unknown'} "
                    f"turns={getattr(call_ctx, 'turn_count', 0)}"
                )
                seller_memory.add_call_summary(summary_label)
                await asyncio.to_thread(seller_memory.save)
            except Exception as error:
                logger.exception("seller_memory save failed error={}", str(error))

        lead = call_context.get("lead")
        if lead and call_ctx and getattr(call_ctx, "bob_verified_facts", None):
            try:
                from backend.lib.db import stage_bob_call_facts, flush_bob_call_fact_outbox
                await asyncio.to_thread(stage_bob_call_facts, lead["id"], call_sid, call_ctx.bob_verified_facts)
                await asyncio.to_thread(flush_bob_call_fact_outbox, 1)
            except Exception as error:
                logger.warning("bob_call_facts_not_saved call_sid={} type={}", call_sid, type(error).__name__)
        call_id_db = None

        if lead:
            call_id_db = await _persist_call_result(
                call_sid=call_sid,
                lead=lead,
                transcript=transcript,
                disposition=disposition,
                call_context=call_context,
                outcome=derive_call_outcome(call_ctx),
            )

            await asyncio.gather(
                _run_qa_async(transcript, lead["id"], call_sid),
                _run_transcript_intel_async(
                    transcript=transcript,
                    lead_id=lead["id"],
                    call_sid=call_sid,
                    call_id_db=call_id_db,
                    disposition=disposition,
                ),
            )

        else:
            call_id_db = await _persist_unmatched_call(call_sid, transcript, disposition, derive_call_outcome(call_ctx))

        from backend.observability import trace_call_end
        trace_call_end(
            lf_trace,
            call_sid,
            disposition,
            len(transcript),
            call_ctx.turn_count if call_ctx else 0,
        )


    except Exception as error:
        logger.exception("handle_call_end error call_sid={} error={}", call_sid, str(error))


async def _handle_orchestrator_decision(
    call_ctx: CallContext,
    orchestrator: RuntimeOrchestrator,
    task: PipelineWorker,
) -> None:
    decision = orchestrator.decide(call_ctx)

    if decision.objective_override:
        call_ctx.objective = decision.objective_override

    if decision.inject_instruction:
        call_ctx.runtime_instruction = decision.inject_instruction

    if decision.response_length_cap:
        call_ctx.orchestrator_length_cap = decision.response_length_cap

    if decision.end_call:
        logger.info("orchestrator end_call reason={}", decision.end_reason)
        call_ctx.call_should_end = True
        try:
            await task.queue_frames([TTSSpeakFrame("Okay. Thanks for picking up. Talk soon.")])
        except Exception:
            pass


async def _persist_call_result(
    call_sid: str,
    lead: dict[str, Any],
    transcript: str,
    disposition: str | None,
    call_context: dict | None = None,
    outcome: str | None = None,
) -> str | None:
    direction = "outbound" if (call_context or {}).get("is_outbound") else "inbound"

    call_data = {
        "lead_id": lead["id"],
        "property_id": lead.get("property_id"),
        "signalwire_call_id": call_sid,
        "direction": direction,
        "transcript": transcript,
        "call_disposition": disposition,
        "created_at": datetime.now(UTC).isoformat(),
    }
    if outcome in CALL_OUTCOMES:
        call_data["call_outcome"] = outcome

    call_id_db = await asyncio.to_thread(insert_call, call_data)
    if not call_id_db:
        return None

    chunks = _build_transcript_chunks_from_text(transcript)

    if chunks:
        from backend.lib.db import insert_transcript_chunks
        await asyncio.to_thread(insert_transcript_chunks, call_id_db, lead["id"], chunks)

        from backend.voice.events import TRANSCRIPT_COMPLETED, emit_event
        emit_event(TRANSCRIPT_COMPLETED, call_id_db, lead["id"], {"chunk_count": len(chunks)})


    if disposition:
        await asyncio.to_thread(update_lead_for_disposition, lead["id"], disposition)

    return call_id_db


async def _persist_unmatched_call(call_sid: str, transcript: str, disposition: str | None, outcome: str | None = None) -> str | None:
    call_data = {
        "lead_id": None,
        "signalwire_call_id": call_sid,
        "direction": "inbound",
        "transcript": transcript,
        "call_disposition": disposition,
    }
    if outcome in CALL_OUTCOMES:
        call_data["call_outcome"] = outcome
    return await asyncio.to_thread(insert_call, call_data)


async def _run_qa_async(transcript: str, lead_id: str, call_sid: str) -> None:
    try:
        await asyncio.wait_for(
            grade_call(transcript, lead_id, call_sid),
            timeout=_MAX_QA_TIMEOUT,
        )
        logger.info("qa grading complete call_sid={}", call_sid)
    except asyncio.TimeoutError:
        logger.error("qa grading timeout call_sid={}", call_sid)
    except Exception as error:
        logger.exception("qa grading failed call_sid={} error={}", call_sid, str(error))


async def _run_transcript_intel_async(
    transcript: str,
    lead_id: str,
    call_sid: str,
    call_id_db: str | None = None,
    disposition: str | None = None,
) -> None:
    try:
        from backend.qa.transcript_intel import analyze_transcript

        intel = await asyncio.wait_for(
            asyncio.to_thread(analyze_transcript, transcript, lead_id, call_sid, call_id_db),
            timeout=_MAX_TRANSCRIPT_INTEL_TIMEOUT,
        )

        if intel and call_id_db and lead_id:
            from backend.workflows.engine import trigger_from_call_outcome
            await asyncio.wait_for(
                asyncio.to_thread(
                    trigger_from_call_outcome, call_id_db, lead_id, disposition, intel
                ),
                timeout=_MAX_WORKFLOW_TIMEOUT,
            )

        if intel:
            try:
                from backend.alerts.sms import send_owner_call_digest
                from backend.lib.db import get_lead_with_property
                lead_data = await asyncio.to_thread(get_lead_with_property, lead_id)
                address = (lead_data.get("properties") or {}).get("address") if lead_data else None
                await asyncio.to_thread(
                    send_owner_call_digest,
                    disposition=disposition,
                    call_summary=intel.get("call_summary"),
                    next_best_action=intel.get("next_best_action"),
                    motivation_level=intel.get("motivation_level"),
                    timeline_urgency=intel.get("timeline_urgency"),
                    address=address,
                    lead_id=lead_id,
                )
            except Exception as digest_err:
                logger.warning("owner_digest failed call_sid={} error={}", call_sid, str(digest_err))

        if intel and lead_id:
            try:
                from datetime import datetime, timezone
                from backend.lib.db import write_bob_feedback_event, load_intel_packet, save_intel_packet
                from backend.contracts.intel_packet import migrate_packet
                now = datetime.now(timezone.utc).isoformat()
                existing = await asyncio.to_thread(load_intel_packet, lead_id) or {}
                existing = migrate_packet(existing)
                sp = existing.get("seller_profile") or {}
                sp["motivation_level"] = {"value": intel.get("motivation_level"), "source": "transcript_intel", "updated_at": now}
                sp["timeline"] = {"value": intel.get("timeline_urgency"), "source": "transcript_intel", "updated_at": now}
                sp["hot_topics"] = {"value": intel.get("hot_topics"), "source": "transcript_intel", "updated_at": now}
                sp["call_summary"] = {"value": intel.get("call_summary"), "source": "transcript_intel", "updated_at": now}
                sp["objections"] = {"value": intel.get("objections"), "source": "transcript_intel", "updated_at": now}
                existing["seller_profile"] = sp
                existing["lead_id"] = lead_id
                await asyncio.to_thread(save_intel_packet, existing)
                await asyncio.to_thread(
                    write_bob_feedback_event,
                    lead_id=lead_id,
                    call_sid=call_sid,
                    event_type="call_completed",
                    payload={
                        "disposition": disposition,
                        "motivation_level": intel.get("motivation_level"),
                        "call_summary": intel.get("call_summary"),
                        "objections": intel.get("objections"),
                        "price_floor": intel.get("price_floor"),
                        "next_best_action": intel.get("next_best_action"),
                        "timeline_urgency": intel.get("timeline_urgency"),
                        "hot_topics": intel.get("hot_topics"),
                    },
                )
                logger.info("bob_feedback_written lead_id={}", lead_id)
            except Exception as fb_err:
                logger.warning("bob_feedback failed call_sid={} error={}", call_sid, str(fb_err))

        if intel and lead_id:
            try:
                from backend.voice.memory import SellerMemory
                memory = await asyncio.to_thread(SellerMemory.load, lead_id)
                memory.update_from_intel(intel)
                await asyncio.to_thread(memory.save)
                logger.info("seller_memory updated from intel lead_id={}", lead_id)
            except Exception as mem_err:
                logger.warning("seller_memory update_from_intel failed lead_id={} error={}", lead_id, str(mem_err))

        logger.info("transcript_intel complete call_sid={}", call_sid)
    except asyncio.TimeoutError:
        logger.error("transcript_intel timeout call_sid={}", call_sid)
    except Exception as error:
        logger.exception("transcript_intel failed call_sid={} error={}", call_sid, str(error))


def _build_transcript(messages: list[dict[str, Any]]) -> str:
    lines: list[str] = []
    for message in messages:
        role = message.get("role", "")
        content = message.get("content", "")
        if (
            not isinstance(content, str)
            or role not in ("user", "assistant")
            or content == "[call started]"
        ):
            continue
        speaker = "SELLER" if role == "user" else "SOPHIA"
        lines.append(f"{speaker}: {content}")
    return "\n".join(lines)


def _build_transcript_chunks(
    transcript_messages: list[dict[str, Any]],
) -> list[dict[str, Any]]:
    chunks: list[dict[str, Any]] = []
    sequence_order = 0
    for message in transcript_messages:
        role = message.get("role", "")
        content = message.get("content", "")
        if (
            not isinstance(content, str)
            or role not in ("user", "assistant")
            or content == "[call started]"
        ):
            continue
        speaker = "SELLER" if role == "user" else "SOPHIA"
        chunks.append({
            "speaker": speaker,
            "text": content,
            "chunk_type": "final",
            "sequence_order": sequence_order,
            "confidence": None,
        })
        sequence_order += 1
    return chunks


def _build_transcript_chunks_from_text(transcript: str) -> list[dict[str, Any]]:
    chunks: list[dict[str, Any]] = []
    for sequence_order, line in enumerate(transcript.splitlines()):
        if not line.strip():
            continue
        if line.startswith("SELLER:"):
            speaker = "SELLER"
            text = line.removeprefix("SELLER:").strip()
        elif line.startswith("SOPHIA:"):
            speaker = "SOPHIA"
            text = line.removeprefix("SOPHIA:").strip()
        else:
            continue
        chunks.append({
            "speaker": speaker,
            "text": text,
            "chunk_type": "final",
            "sequence_order": sequence_order,
            "confidence": None,
        })
    return chunks
