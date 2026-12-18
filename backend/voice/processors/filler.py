from __future__ import annotations

import asyncio
from typing import Any

from loguru import logger

from pipecat.frames.frames import AggregationType
from pipecat.frames.frames import BotStartedSpeakingFrame
from pipecat.frames.frames import Frame
from pipecat.frames.frames import TTSTextFrame
from pipecat.frames.frames import UserStartedSpeakingFrame
from pipecat.frames.frames import UserStoppedSpeakingFrame
from pipecat.processors.frame_processor import FrameDirection
from pipecat.processors.frame_processor import FrameProcessor

from backend.voice.filler_policy import FILLER_LATENCY_THRESHOLD_SECONDS
from backend.voice.filler_policy import FillerState
from backend.voice.filler_policy import may_emit
from backend.voice.filler_policy import pick_phrase
from backend.voice.filler_policy import refusal_reason


class FillerGapProcessor(FrameProcessor):
    def __init__(
        self,
        call_ctx: Any | None = None,
        threshold_seconds: float = FILLER_LATENCY_THRESHOLD_SECONDS,
        energy_getter=None,
    ):
        super().__init__()
        self._call_ctx = call_ctx
        self._threshold = float(threshold_seconds)
        self._energy_getter = energy_getter
        self._state = FillerState()
        self._pending: asyncio.Task | None = None

    @property
    def state(self) -> FillerState:
        return self._state

    def _cancel_pending(self, reason: str) -> None:
        pending = self._pending
        self._pending = None
        if pending is not None and not pending.done():
            pending.cancel()
            logger.debug("filler_cancelled reason={}", reason)

    async def process_frame(self, frame: Frame, direction: FrameDirection):
        await super().process_frame(frame, direction)

        if isinstance(frame, UserStoppedSpeakingFrame):
            self._state.turn += 1
            self._cancel_pending("new_turn")
            refusal = refusal_reason(self._state, self._call_ctx)
            if refusal is None:
                self._pending = asyncio.create_task(self._emit_after_gap(direction))
            else:
                logger.debug("filler_not_armed reason={} turn={}", refusal, self._state.turn)
        elif isinstance(frame, BotStartedSpeakingFrame):
            self._cancel_pending("bot_started_speaking")
        elif isinstance(frame, UserStartedSpeakingFrame):
            self._cancel_pending("user_resumed")

        await self.push_frame(frame, direction)

    async def _emit_after_gap(self, direction: FrameDirection) -> None:
        try:
            await asyncio.sleep(self._threshold)
        except asyncio.CancelledError:
            return
        if not may_emit(self._state, self._call_ctx):
            logger.debug("filler_withdrawn reason={}", refusal_reason(self._state, self._call_ctx))
            return
        energy = None
        if self._energy_getter is not None:
            try:
                energy = self._energy_getter()
            except Exception as error:
                logger.warning("filler_energy_lookup_failed error={}", str(error))
        phrase = pick_phrase(self._state, energy)
        if not phrase:
            return
        self._state.record(phrase)
        logger.info(
            "filler_emitted phrase={} turn={} emitted={} gap={}s",
            phrase,
            self._state.turn,
            self._state.emitted,
            self._threshold,
        )
        await self.push_frame(
            TTSTextFrame(text=phrase + " ", aggregated_by=AggregationType.SENTENCE),
            direction,
        )
