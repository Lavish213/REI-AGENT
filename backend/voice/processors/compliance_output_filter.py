from __future__ import annotations
import asyncio
from loguru import logger
from pipecat.frames.frames import Frame, LLMTextFrame, TextFrame, TTSSpeakFrame, TTSTextFrame
from pipecat.processors.frame_processor import FrameDirection, FrameProcessor

from backend.voice.text_guard import (
    PHRASE_RULES as _PHRASE_RULES,
    SAFE_DEFLECT as _SAFE_DEFLECT,
    SEVERITY_EXACT as _SEVERITY_EXACT,
    SEVERITY_REVIEW as _SEVERITY_REVIEW,
    SEVERITY_WARN as _SEVERITY_WARN,
    KILL_SWITCH_REPLACEMENT as _KILL_SWITCH_REPLACEMENT,
    WARN_INSTRUCTION as _WARN_INSTRUCTION,
)


class ComplianceOutputFilter(FrameProcessor):
    def __init__(self, call_ctx=None):
        super().__init__()
        self._ctx = call_ctx

    async def process_frame(self, frame: Frame, direction: FrameDirection):
        await super().process_frame(frame, direction)

        if isinstance(frame, (LLMTextFrame, TextFrame, TTSTextFrame, TTSSpeakFrame)):
            text = getattr(frame, "text", "") or ""
            if not text:
                await self.push_frame(frame, direction)
                return

            if self._ctx and getattr(self._ctx, "kill_switch_active", False):
                replacement = _KILL_SWITCH_REPLACEMENT
                await self.push_frame(TextFrame(text=replacement), direction)
                logger.warning("compliance_output_filter kill_switch_blocked text_preview={!r}", text[:60])
                return

            intel_packet = getattr(self._ctx, "intel_packet", None) or {}
            strategy = intel_packet.get("strategy_context") or {}
            dnp_list = strategy.get("do_not_pitch") or []
            dnp_lower = [s.lower() for s in dnp_list]

            for text_lower in [text.lower()]:
                for dnp_term in dnp_lower:
                    if dnp_term in text_lower:
                        logger.warning("compliance_output_filter dnp_blocked term={} preview={!r}", dnp_term, text[:60])
                        await asyncio.to_thread(self._write_gate_log, "dnp_blocked", dnp_term)
                        await self.push_frame(TextFrame(text=_SAFE_DEFLECT), direction)
                        return

            for pattern, severity, replacement in _PHRASE_RULES:
                if pattern.search(text):
                    logger.warning("compliance_output_filter rule={} severity={} preview={!r}", pattern.pattern[:30], severity, text[:60])
                    await asyncio.to_thread(self._write_gate_log, f"rule_{severity}", pattern.pattern[:30])
                    if severity == _SEVERITY_EXACT:
                        await self.push_frame(TextFrame(text=replacement or _SAFE_DEFLECT), direction)
                        return
                    elif severity == _SEVERITY_WARN:
                        if self._ctx:
                            self._ctx.runtime_instruction = _WARN_INSTRUCTION
                    elif severity == _SEVERITY_REVIEW:
                        pass

        await self.push_frame(frame, direction)

    def _write_gate_log(self, gate_result: str, gate_reason: str) -> None:
        try:
            from backend.lib.db import write_tool_gate_log
            lead_id = getattr(self._ctx, "lead_id", None) if self._ctx else None
            call_sid = getattr(self._ctx, "_call_sid", None) if self._ctx else None
            write_tool_gate_log(
                lead_id=lead_id,
                call_sid=call_sid,
                tool_name="output_filter",
                permission_level="output",
                gate_result=gate_result,
                gate_reason=gate_reason,
            )
        except Exception:
            pass
