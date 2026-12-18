from __future__ import annotations

import random
from dataclasses import dataclass, field

FILLER_PHRASES = ["Yeah...", "Mhm...", "Okay so...", "Right...", "Let me think...", "Hmm..."]

ENERGY_PHRASE_PREFERENCE: dict[str, list[str]] = {
    "calm": ["Mhm...", "Okay so...", "Right..."],
    "emotional": ["Mhm...", "Okay so..."],
    "skeptical": ["Yeah...", "Right...", "Okay so..."],
    "rushed": ["Right...", "Yeah...", "Mhm..."],
    "talkative": ["Mhm...", "Right...", "Yeah..."],
    "hesitant": ["Okay so...", "Let me think...", "Hmm..."],
    "motivated": ["Right...", "Yeah...", "Mhm..."],
}

FILLER_LATENCY_THRESHOLD_SECONDS = 0.9
MAX_FILLERS_PER_CALL = 3
MIN_TURNS_BETWEEN_FILLERS = 2
RECENT_PHRASE_MEMORY = 3

SUPPRESS_EMOTIONAL_STATES = frozenset({"HOSTILE", "GRIEVING", "DISTRESSED"})
SUPPRESS_RESISTANCE_LEVELS = frozenset({"BLOCKING"})


@dataclass(slots=True)
class FillerState:
    turn: int = 0
    emitted: int = 0
    last_emitted_turn: int | None = None
    recent: list[str] = field(default_factory=list)

    def record(self, phrase: str) -> None:
        self.emitted += 1
        self.last_emitted_turn = self.turn
        self.recent.append(phrase)
        if len(self.recent) > RECENT_PHRASE_MEMORY:
            self.recent = self.recent[-RECENT_PHRASE_MEMORY:]


def suppression_reason(call_ctx) -> str | None:
    if call_ctx is None:
        return None
    if getattr(call_ctx, "kill_switch_active", False):
        return "kill_switch"
    if getattr(call_ctx, "stop_requested", False):
        return "stop_requested"
    if getattr(call_ctx, "emotional_state", "NEUTRAL") in SUPPRESS_EMOTIONAL_STATES:
        return "emotional_state"
    if getattr(call_ctx, "resistance_level", "NONE") in SUPPRESS_RESISTANCE_LEVELS:
        return "resistance_level"
    return None


def refusal_reason(state: FillerState, call_ctx) -> str | None:
    suppressed = suppression_reason(call_ctx)
    if suppressed is not None:
        return suppressed
    if state.emitted >= MAX_FILLERS_PER_CALL:
        return "call_budget"
    if state.last_emitted_turn is not None and state.turn - state.last_emitted_turn < MIN_TURNS_BETWEEN_FILLERS:
        return "too_soon"
    return None


def may_emit(state: FillerState, call_ctx) -> bool:
    return refusal_reason(state, call_ctx) is None


def pick_phrase(state: FillerState, energy: str | None = None, chooser=random.choice) -> str | None:
    preferred = ENERGY_PHRASE_PREFERENCE.get(energy or "calm", [])
    recent = set(state.recent[-RECENT_PHRASE_MEMORY:])
    candidates = [phrase for phrase in preferred if phrase not in recent]
    if not candidates:
        candidates = [phrase for phrase in FILLER_PHRASES if phrase not in recent]
    if not candidates:
        candidates = list(FILLER_PHRASES)
    if not candidates:
        return None
    return chooser(candidates)
