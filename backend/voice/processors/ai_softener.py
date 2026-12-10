"""
AISoftenerProcessor — post-LLM text transform that reduces AI-sounding patterns.

Addresses:
- Robotic ack phrases ("Certainly!", "Absolutely!", "Of course!")
- Over-perfect grammar
- Repeated filler phrases across turns
- Too-formal transitions

Wire AFTER sentence_streamer, BEFORE fair_housing_filter.
"""
from __future__ import annotations

import re
from collections import deque

from loguru import logger
from pipecat.frames.frames import Frame, TextFrame, TTSTextFrame
from pipecat.processors.frame_processor import FrameDirection, FrameProcessor

# Robotic openers → natural replacements
from backend.voice.text_guard import (
    OPENER_MAP as _OPENER_MAP,
    INLINE_MAP as _INLINE_MAP,
    REPEATABLE_STARTERS as _REPEATABLE_STARTERS,
    MAX_REPEAT_WINDOW as _MAX_REPEAT_WINDOW,
    LEAKAGE_PATTERNS as _LEAKAGE_PATTERNS,
    FIGURE_GATED_PATTERNS as _FIGURE_GATED_PATTERNS,
    SPOKEN_ONLY as _SPOKEN_ONLY,
    FIGURE as _FIGURE,
    INTERNAL_PROPERTY_LABEL as _INTERNAL_PROPERTY_LABEL,
    LEAKAGE_SAFE as _LEAKAGE_SAFE,
    LEAKAGE_SAFE_MIDCALL as _LEAKAGE_SAFE_MIDCALL,
    LEAKAGE_SAFE_FIGURE as _LEAKAGE_SAFE_FIGURE,
    apply_openers as _apply_openers,
    spoken_words_only as _spoken_words_only,
    apply_contractions as _apply_contractions,
    extract_starter as _extract_starter,
)


class AISoftenerProcessor(FrameProcessor):
    """
    Post-processes LLM text output to sound more human and less robotic.
    Tracks recent openers to prevent repetition across turns.
    """

    def __init__(self, **kwargs):
        super().__init__(**kwargs)
        self._recent_starters: deque[str] = deque(maxlen=_MAX_REPEAT_WINDOW)
        self._turn_count = 0

    def _soften(self, text: str) -> str:
        if not text or not text.strip():
            return text

        for pattern in _LEAKAGE_PATTERNS:
            if pattern.search(text):
                recovery = _LEAKAGE_SAFE if self._turn_count == 0 else _LEAKAGE_SAFE_MIDCALL
                logger.error(
                    "leakage_blocked kind=template turn={} pattern={} text_preview={}",
                    self._turn_count,
                    pattern.pattern,
                    text[:80],
                )
                return recovery

        if _FIGURE.search(text):
            for pattern in _FIGURE_GATED_PATTERNS:
                if pattern.search(text):
                    logger.error(
                        "leakage_blocked kind=figure turn={} pattern={} text_preview={}",
                        self._turn_count,
                        pattern.pattern,
                        text[:80],
                    )
                    return _LEAKAGE_SAFE_FIGURE

        original = text
        text = _spoken_words_only(text)
        if not text:
            logger.warning("markup_only_frame_dropped text_preview={}", original[:80])
            return ""
        text = _INTERNAL_PROPERTY_LABEL.sub("the property", text)
        # Strip robotic openers
        text = _apply_openers(text)
        # Apply contractions
        text = _apply_contractions(text)

        # Check for repeated starters
        starter = _extract_starter(text)
        if starter and starter in self._recent_starters:
            # Remove the repeated starter
            idx = text.lower().find(starter)
            if idx == 0:
                text = text[len(starter):].lstrip(" ,")
                text = text[:1].upper() + text[1:] if text else text

        if starter:
            self._recent_starters.append(starter)

        if original != text:
            logger.debug("ai_softener modified text original_len={} new_len={}", len(original), len(text))

        return text

    async def process_frame(self, frame: Frame, direction: FrameDirection):
        await super().process_frame(frame, direction)

        if isinstance(frame, (TextFrame, TTSTextFrame)):
            softened = self._soften(frame.text)
            if softened != frame.text:
                frame.text = softened
            self._turn_count += 1

        await self.push_frame(frame, direction)
