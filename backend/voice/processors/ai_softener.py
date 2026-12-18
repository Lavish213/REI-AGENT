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


_NO_QUESTION_GOALS = {
    "answer",
    "decline",
    "empathy",
    "goodbye",
    "human",
    "identity",
    "repair",
    "stop",
    "wait",
}

_QUESTION_TOPICS = [
    ("address", re.compile(r"\b(?:what(?:'s| is) the address|property address|where is the property)\b", re.I)),
    ("timeline", re.compile(r"\b(?:how soon|timeline|when .*sell|timing)\b", re.I)),
    ("condition", re.compile(r"\b(?:condition|repairs|shape)\b", re.I)),
    ("motivation", re.compile(r"\b(?:why .*sell|what.*prompting|considering selling)\b", re.I)),
    ("price", re.compile(r"\b(?:asking price|price|number in mind|looking to get)\b", re.I)),
]


class AISoftenerProcessor(FrameProcessor):
    """
    Post-processes LLM text output to sound more human and less robotic.
    Tracks recent openers to prevent repetition across turns.
    """

    def __init__(self, call_ctx=None, **kwargs):
        super().__init__(**kwargs)
        self._call_ctx = call_ctx
        self._recent_starters: deque[str] = deque(maxlen=_MAX_REPEAT_WINDOW)
        self._question_turns: dict[str, int] = {}
        self._turn_count = 0

    def _normalize_spoken_text(self, text: str) -> str:
        text = re.sub(r"(?:\s*[—–-]\s*){2,}", " — ", text)
        text = re.sub(r"([!?.,])\1+", r"\1", text)
        text = re.sub(r"\s+([!?.,])", r"\1", text)
        text = re.sub(r"[ \t]{2,}", " ", text)
        return text.strip()

    def _question_topic(self, text: str) -> str | None:
        for topic, pattern in _QUESTION_TOPICS:
            if pattern.search(text):
                return topic
        return None

    def _enforce_turn_contract(self, text: str) -> str:
        if self._call_ctx is None or "?" not in text:
            return text
        goal = getattr(self._call_ctx, "response_goal", "")
        if goal in _NO_QUESTION_GOALS:
            return re.sub(r"(?:^|(?<=[.!]))\s*[^.!?]*\?", "", text).strip()
        topic = self._question_topic(text)
        if topic is None:
            return text
        turn = int(getattr(self._call_ctx, "turn_count", 0))
        previous = self._question_turns.get(topic)
        if previous is not None and turn - previous <= 2:
            return re.sub(r"(?:^|(?<=[.!]))\s*[^.!?]*\?", "", text).strip()
        self._question_turns[topic] = turn
        return text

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
        text = self._normalize_spoken_text(text)
        text = self._enforce_turn_contract(text)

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
