import asyncio

import pytest

pytest.importorskip("pipecat", reason="pipecat is not installed in this interpreter")

from pipecat.frames.frames import (
    CancelFrame,
    InterruptionFrame,
    LLMFullResponseEndFrame,
    LLMFullResponseStartFrame,
    LLMTextFrame,
    TTSTextFrame,
)
from pipecat.processors.frame_processor import FrameDirection

from backend.voice.processors.sentence_streamer import SentenceStreamProcessor


def _drive(texts, trailing=None):
    processor = SentenceStreamProcessor()
    spoken = []
    before_end = {"count": 0}

    async def capture(frame, direction):
        if isinstance(frame, TTSTextFrame):
            spoken.append(frame.text.strip())

    processor.push_frame = capture

    async def run():
        for text in texts:
            await processor.process_frame(LLMTextFrame(text=text), FrameDirection.DOWNSTREAM)
        before_end["count"] = len(spoken)
        for frame in trailing or [LLMFullResponseEndFrame()]:
            await processor.process_frame(frame, FrameDirection.DOWNSTREAM)

    asyncio.run(run())
    return spoken, before_end["count"]


def test_speech_is_emitted_before_the_response_finishes():
    spoken, before_end = _drive(["Yeah ", "totally. ", "The roof ", "is the big one. "])
    assert before_end == 2, "the streamer buffered instead of emitting as text arrived"
    assert spoken[0] == "Yeah totally."


def test_each_sentence_leaves_as_soon_as_its_boundary_arrives():
    spoken, before_end = _drive(["One. ", "Two. ", "Three. "])
    assert before_end == 3
    assert spoken == ["One.", "Two.", "Three."]


def test_a_trailing_fragment_is_flushed_at_the_end():
    spoken, before_end = _drive(["Done. ", "and a tail"])
    assert before_end == 1
    assert spoken[-1] == "and a tail"


def test_a_decimal_does_not_split_a_sentence():
    spoken, _ = _drive(["It is 3.5 ", "bathrooms. "])
    assert spoken == ["It is 3.5 bathrooms."]


def test_a_run_on_without_punctuation_still_gets_flushed():
    spoken, before_end = _drive(["word " * 400])
    assert before_end >= 1, "a long unpunctuated run was held instead of being flushed"


@pytest.mark.parametrize("frame", [InterruptionFrame(), CancelFrame(), LLMFullResponseStartFrame()])
def test_a_reset_frame_discards_the_partial_buffer(frame):
    processor = SentenceStreamProcessor()
    spoken = []

    async def capture(f, direction):
        if isinstance(f, TTSTextFrame):
            spoken.append(f.text.strip())

    processor.push_frame = capture

    async def run():
        await processor.process_frame(LLMTextFrame(text="half a thought"), FrameDirection.DOWNSTREAM)
        await processor.process_frame(frame, FrameDirection.DOWNSTREAM)
        await processor.process_frame(LLMFullResponseEndFrame(), FrameDirection.DOWNSTREAM)

    asyncio.run(run())
    assert spoken == [], "an abandoned partial response was spoken anyway"


def test_the_legacy_chunker_is_still_the_buffering_one_and_stays_out():
    from backend.voice.speech_chunker import SpeechChunker

    class Ctx:
        emotional_state = "NEUTRAL"
        resistance_level = "NONE"
        kill_switch_active = False
        stop_requested = False

    processor = SpeechChunker(call_ctx=Ctx())
    spoken = []

    async def capture(frame, direction):
        if isinstance(frame, TTSTextFrame):
            spoken.append(frame.text.strip())

    processor.push_frame = capture

    async def run():
        for text in ["One. ", "Two. "]:
            await processor.process_frame(LLMTextFrame(text=text), FrameDirection.DOWNSTREAM)
        return len(spoken)

    emitted_before_end = asyncio.run(run())
    assert emitted_before_end == 0, (
        "SpeechChunker no longer buffers; if it was fixed, revisit why the pipeline excludes it"
    )
