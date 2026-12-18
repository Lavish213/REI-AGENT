import asyncio

import pytest

from pipecat.frames.frames import (
    BotStartedSpeakingFrame,
    BotStoppedSpeakingFrame,
    InterimTranscriptionFrame,
    LLMFullResponseEndFrame,
    TTSTextFrame,
)
from pipecat.processors.frame_processor import FrameDirection

from backend.voice.processors import backchannel as backchannel_module
from backend.voice.processors.backchannel import BackchannelProcessor


class Ctx:
    def __init__(self, emotional_state="NEUTRAL", resistance_level="NONE"):
        self.emotional_state = emotional_state
        self.resistance_level = resistance_level


def driven(processor):
    spoken = []

    async def capture(frame, direction):
        if isinstance(frame, TTSTextFrame):
            spoken.append(frame.text.strip())

    processor.push_frame = capture
    return spoken


def interim(text):
    return InterimTranscriptionFrame(text=text, user_id="seller", timestamp="now")


def feed(processor, frames):
    async def run():
        for frame in frames:
            await processor.process_frame(frame, FrameDirection.DOWNSTREAM)

    asyncio.run(run())


def always_backchannel(monkeypatch):
    monkeypatch.setattr(backchannel_module.random, "random", lambda: 0.0)
    monkeypatch.setattr(backchannel_module.random, "choice", lambda options: options[0])


LONG = "so the house has been sitting empty for quite a while now honestly"


class TestTheFlagDefaultsOff:
    def flag(self):
        from backend.voice.agent import _flag_enabled
        return _flag_enabled

    def test_absent_is_off(self, monkeypatch):
        monkeypatch.delenv("VOICE_BACKCHANNEL_ENABLED", raising=False)
        assert self.flag()("VOICE_BACKCHANNEL_ENABLED") is False

    @pytest.mark.parametrize("value", ["1", "true", "TRUE", "yes", "on", " on "])
    def test_recognised_truthy_values(self, monkeypatch, value):
        monkeypatch.setenv("VOICE_BACKCHANNEL_ENABLED", value)
        assert self.flag()("VOICE_BACKCHANNEL_ENABLED") is True

    @pytest.mark.parametrize("value", ["", "0", "false", "no", "off", "maybe", "!!", "2"])
    def test_anything_else_is_off_and_never_raises(self, monkeypatch, value):
        monkeypatch.setenv("VOICE_BACKCHANNEL_ENABLED", value)
        assert self.flag()("VOICE_BACKCHANNEL_ENABLED") is False


class TestItSpeaksWhileTheSellerSpeaks:
    def test_a_long_seller_turn_draws_a_backchannel(self, monkeypatch):
        always_backchannel(monkeypatch)
        processor = BackchannelProcessor(call_ctx=Ctx())
        spoken = driven(processor)
        feed(processor, [interim(LONG)])
        assert spoken

    def test_a_short_turn_draws_nothing(self, monkeypatch):
        always_backchannel(monkeypatch)
        processor = BackchannelProcessor(call_ctx=Ctx())
        spoken = driven(processor)
        feed(processor, [interim("yeah maybe")])
        assert spoken == []

    def test_a_question_draws_nothing(self, monkeypatch):
        always_backchannel(monkeypatch)
        processor = BackchannelProcessor(call_ctx=Ctx())
        spoken = driven(processor)
        feed(processor, [interim(LONG + " so what do you actually do here?")])
        assert spoken == []


class TestItNeverTalksOverSophia:
    def test_nothing_is_emitted_while_the_bot_is_speaking(self, monkeypatch):
        always_backchannel(monkeypatch)
        processor = BackchannelProcessor(call_ctx=Ctx())
        spoken = driven(processor)
        feed(processor, [BotStartedSpeakingFrame(), interim(LONG), interim(LONG)])
        assert spoken == []

    def test_it_resumes_once_the_bot_stops(self, monkeypatch):
        always_backchannel(monkeypatch)
        processor = BackchannelProcessor(call_ctx=Ctx())
        spoken = driven(processor)
        feed(processor, [BotStartedSpeakingFrame(), interim(LONG), BotStoppedSpeakingFrame(), interim(LONG)])
        assert spoken


class TestItStaysQuietWhenItShould:
    @pytest.mark.parametrize("state", ["HOSTILE", "GRIEVING"])
    def test_suppressed_for_emotional_states(self, monkeypatch, state):
        always_backchannel(monkeypatch)
        processor = BackchannelProcessor(call_ctx=Ctx(emotional_state=state))
        spoken = driven(processor)
        feed(processor, [interim(LONG)])
        assert spoken == []

    def test_suppressed_while_the_seller_is_blocking(self, monkeypatch):
        always_backchannel(monkeypatch)
        processor = BackchannelProcessor(call_ctx=Ctx(resistance_level="BLOCKING"))
        spoken = driven(processor)
        feed(processor, [interim(LONG)])
        assert spoken == []

    @pytest.mark.parametrize("phrase", ["hold on", "wait", "are you a robot", "i don't understand"])
    def test_suppressed_on_blocking_phrases(self, monkeypatch, phrase):
        always_backchannel(monkeypatch)
        processor = BackchannelProcessor(call_ctx=Ctx())
        spoken = driven(processor)
        feed(processor, [interim(LONG + " " + phrase)])
        assert spoken == []


class TestItDoesNotOverrun:
    def test_at_most_two_per_turn(self, monkeypatch):
        always_backchannel(monkeypatch)
        processor = BackchannelProcessor(call_ctx=Ctx())
        spoken = driven(processor)
        feed(processor, [interim(LONG) for _ in range(8)])
        assert len(spoken) <= 2

    def test_the_turn_budget_resets_after_a_response(self, monkeypatch):
        always_backchannel(monkeypatch)
        processor = BackchannelProcessor(call_ctx=Ctx())
        spoken = driven(processor)
        feed(processor, [interim(LONG) for _ in range(8)])
        first = len(spoken)
        feed(processor, [LLMFullResponseEndFrame()] + [interim(LONG) for _ in range(8)])
        assert len(spoken) > first

    def test_it_does_not_repeat_the_same_phrase_back_to_back(self, monkeypatch):
        monkeypatch.setattr(backchannel_module.random, "random", lambda: 0.0)
        monkeypatch.setattr(backchannel_module.random, "choice", lambda options: options[0])
        processor = BackchannelProcessor(call_ctx=Ctx())
        spoken = driven(processor)
        for _ in range(4):
            feed(processor, [LLMFullResponseEndFrame()] + [interim(LONG) for _ in range(3)])
        for earlier, later in zip(spoken, spoken[1:]):
            assert earlier != later
