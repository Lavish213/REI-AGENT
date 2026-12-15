import pytest

from backend.voice.filler_policy import (
    FILLER_PHRASES,
    MAX_FILLERS_PER_CALL,
    MIN_TURNS_BETWEEN_FILLERS,
    FillerState,
    may_emit,
    pick_phrase,
    refusal_reason,
    suppression_reason,
)


class Ctx:
    def __init__(self, **kwargs):
        self.kill_switch_active = kwargs.get("kill_switch_active", False)
        self.stop_requested = kwargs.get("stop_requested", False)
        self.emotional_state = kwargs.get("emotional_state", "NEUTRAL")
        self.resistance_level = kwargs.get("resistance_level", "NONE")


def test_a_fresh_call_may_emit():
    assert may_emit(FillerState(), Ctx()) is True
    assert refusal_reason(FillerState(), Ctx()) is None


def test_no_context_is_not_treated_as_suppressed():
    assert suppression_reason(None) is None
    assert may_emit(FillerState(), None) is True


@pytest.mark.parametrize(
    "kwargs,reason",
    [
        ({"kill_switch_active": True}, "kill_switch"),
        ({"stop_requested": True}, "stop_requested"),
        ({"emotional_state": "HOSTILE"}, "emotional_state"),
        ({"emotional_state": "GRIEVING"}, "emotional_state"),
        ({"emotional_state": "DISTRESSED"}, "emotional_state"),
        ({"resistance_level": "BLOCKING"}, "resistance_level"),
    ],
)
def test_every_suppression_condition_is_named(kwargs, reason):
    ctx = Ctx(**kwargs)
    assert suppression_reason(ctx) == reason
    assert may_emit(FillerState(), ctx) is False


def test_the_kill_switch_outranks_a_healthy_state():
    ctx = Ctx(kill_switch_active=True, emotional_state="NEUTRAL", resistance_level="NONE")
    assert may_emit(FillerState(), ctx) is False


def test_a_stop_request_silences_the_filler():
    state = FillerState()
    assert may_emit(state, Ctx()) is True
    assert may_emit(state, Ctx(stop_requested=True)) is False


def test_the_call_budget_is_enforced():
    state = FillerState(turn=50)
    for _ in range(MAX_FILLERS_PER_CALL):
        assert may_emit(state, Ctx()) is True
        state.record(pick_phrase(state))
        state.turn += MIN_TURNS_BETWEEN_FILLERS
    assert refusal_reason(state, Ctx()) == "call_budget"


def test_two_fillers_cannot_land_on_consecutive_turns():
    state = FillerState(turn=1)
    state.record("Yeah...")
    state.turn += 1
    assert refusal_reason(state, Ctx()) == "too_soon"
    state.turn += 1
    assert refusal_reason(state, Ctx()) is None


def test_the_first_turn_is_not_blocked_by_an_absent_history():
    assert FillerState().last_emitted_turn is None
    assert refusal_reason(FillerState(), Ctx()) is None


@pytest.mark.parametrize("energy", list(["calm", "emotional", "skeptical", "rushed", "talkative", "hesitant", "motivated", None, "unknown"]))
def test_a_phrase_is_always_available_for_any_energy(energy):
    phrase = pick_phrase(FillerState(), energy)
    assert phrase in FILLER_PHRASES


def test_recent_phrases_are_avoided():
    state = FillerState()
    state.record("Mhm...")
    state.record("Okay so...")
    chosen = {pick_phrase(state, "calm", chooser=lambda options: options[0]) for _ in range(5)}
    assert "Mhm..." not in chosen
    assert "Okay so..." not in chosen


def test_exhausting_the_preferred_set_falls_back_rather_than_returning_nothing():
    state = FillerState()
    for phrase in FILLER_PHRASES:
        state.record(phrase)
    assert pick_phrase(state, "calm") in FILLER_PHRASES


def test_phrase_memory_is_bounded():
    state = FillerState()
    for phrase in FILLER_PHRASES * 4:
        state.record(phrase)
    assert len(state.recent) <= 3


def test_every_phrase_is_a_neutral_backchannel():
    for phrase in FILLER_PHRASES:
        assert "$" not in phrase
        assert not any(ch.isdigit() for ch in phrase)
        assert "buy" not in phrase.lower()
        assert "offer" not in phrase.lower()
        assert len(phrase) <= 20
