import asyncio

import pytest

pytest.importorskip("pipecat", reason="pipecat is not installed in this interpreter")

from pipecat.frames.frames import (
    BotStartedSpeakingFrame,
    TTSTextFrame,
    UserStartedSpeakingFrame,
    UserStoppedSpeakingFrame,
)
from pipecat.processors.frame_processor import FrameDirection

from backend.voice.filler_policy import MAX_FILLERS_PER_CALL
from backend.voice.processors.filler import FillerGapProcessor

THRESHOLD = 0.02
SETTLE = 0.12


class Ctx:
    def __init__(self, **kwargs):
        self.kill_switch_active = kwargs.get("kill_switch_active", False)
        self.stop_requested = kwargs.get("stop_requested", False)
        self.emotional_state = kwargs.get("emotional_state", "NEUTRAL")
        self.resistance_level = kwargs.get("resistance_level", "NONE")


def _run(frames, ctx=None, pause_before=None):
    processor = FillerGapProcessor(call_ctx=ctx, threshold_seconds=THRESHOLD)
    spoken = []
    passed = []

    async def capture(frame, direction):
        passed.append(frame)
        if isinstance(frame, TTSTextFrame):
            spoken.append(frame.text.strip())

    processor.push_frame = capture

    async def run():
        for frame in frames:
            if pause_before is not None and isinstance(frame, pause_before):
                await asyncio.sleep(SETTLE)
            await processor.process_frame(frame, FrameDirection.DOWNSTREAM)
        await asyncio.sleep(SETTLE)

    asyncio.run(run())
    return processor, spoken, passed


def test_a_real_gap_produces_one_filler():
    _, spoken, _ = _run([UserStoppedSpeakingFrame()])
    assert len(spoken) == 1
    assert spoken[0]


def test_the_bot_speaking_in_time_cancels_the_filler():
    _, spoken, _ = _run([UserStoppedSpeakingFrame(), BotStartedSpeakingFrame()])
    assert spoken == []


def test_the_user_resuming_cancels_the_filler():
    _, spoken, _ = _run([UserStoppedSpeakingFrame(), UserStartedSpeakingFrame()])
    assert spoken == []


def test_a_late_bot_does_not_retract_an_already_spoken_filler():
    _, spoken, _ = _run(
        [UserStoppedSpeakingFrame(), BotStartedSpeakingFrame()],
        pause_before=BotStartedSpeakingFrame,
    )
    assert len(spoken) == 1


@pytest.mark.parametrize(
    "kwargs",
    [
        {"kill_switch_active": True},
        {"stop_requested": True},
        {"emotional_state": "GRIEVING"},
        {"emotional_state": "HOSTILE"},
        {"resistance_level": "BLOCKING"},
    ],
)
def test_a_suppressed_call_never_arms_the_filler(kwargs):
    _, spoken, _ = _run([UserStoppedSpeakingFrame()], ctx=Ctx(**kwargs))
    assert spoken == []


def test_consecutive_turns_do_not_both_fill():
    _, spoken, _ = _run([UserStoppedSpeakingFrame(), UserStoppedSpeakingFrame()])
    assert len(spoken) == 1


def test_the_call_budget_caps_the_total():
    frames = []
    for _ in range(MAX_FILLERS_PER_CALL * 4):
        frames.append(UserStoppedSpeakingFrame())
        frames.append(UserStoppedSpeakingFrame())
    _, spoken, _ = _run(frames)
    assert len(spoken) <= MAX_FILLERS_PER_CALL


def test_every_frame_still_passes_through():
    frames = [UserStoppedSpeakingFrame(), BotStartedSpeakingFrame(), UserStartedSpeakingFrame()]
    _, _, passed = _run(frames)
    for frame in frames:
        assert frame in passed


def test_the_filler_goes_downstream_rather_than_to_a_transport():
    processor, spoken, _ = _run([UserStoppedSpeakingFrame()])
    assert not hasattr(processor, "_transport_output")
    assert len(spoken) == 1


def test_the_emitted_frame_is_text_so_the_output_filters_see_it():
    _, _, passed = _run([UserStoppedSpeakingFrame()])
    emitted = [frame for frame in passed if isinstance(frame, TTSTextFrame)]
    assert len(emitted) == 1
    assert emitted[0].text.strip()


def test_a_failing_energy_getter_does_not_break_the_call():
    processor = FillerGapProcessor(threshold_seconds=THRESHOLD, energy_getter=lambda: 1 / 0)
    spoken = []

    async def capture(frame, direction):
        if isinstance(frame, TTSTextFrame):
            spoken.append(frame.text.strip())

    processor.push_frame = capture

    async def run():
        await processor.process_frame(UserStoppedSpeakingFrame(), FrameDirection.DOWNSTREAM)
        await asyncio.sleep(SETTLE)

    asyncio.run(run())
    assert len(spoken) == 1


def test_the_prefetch_that_was_never_called_is_gone():
    import backend.voice.processors.filler as module

    assert not hasattr(module, "pregenerate_filler_clips")
