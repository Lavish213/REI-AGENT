from loguru import logger

from pipecat.frames.frames import Frame, LLMTextFrame, TextFrame, TTSSpeakFrame
from pipecat.processors.frame_processor import FrameDirection, FrameProcessor


from backend.voice.text_guard import NEUTRAL_REPLACEMENT as _NEUTRAL_REPLACEMENT
from backend.voice.text_guard import is_fair_housing_violation as _is_fair_housing_violation


class FairHousingFilter(FrameProcessor):
    async def process_frame(self, frame: Frame, direction: FrameDirection):
        await super().process_frame(frame, direction)

        if isinstance(frame, (LLMTextFrame, TextFrame, TTSSpeakFrame)):
            text = frame.text if hasattr(frame, "text") else ""
            if _is_fair_housing_violation(text):
                logger.warning(
                    "fair_housing violation detected original_text={!r}", text
                )
                replacement_frame = TTSSpeakFrame(_NEUTRAL_REPLACEMENT) if isinstance(frame, TTSSpeakFrame) else TextFrame(text=_NEUTRAL_REPLACEMENT)
                await self.push_frame(replacement_frame, direction)
                return

        await self.push_frame(frame, direction)
