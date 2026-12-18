CALL_OUTCOMES = (
    "voicemail",
    "unreachable",
    "stop_requested",
    "appointment_set",
    "callback_set",
    "wrong_person",
    "not_interested",
    "conversation",
    "no_conversation",
)


def derive_call_outcome(ctx) -> str:
    answer = getattr(ctx, "answer_outcome", "") or ""
    if answer in ("voicemail", "unreachable"):
        return answer
    if getattr(ctx, "stop_requested", False) or getattr(ctx, "_dnc_flagged", False):
        return "stop_requested"
    if getattr(ctx, "appointment_set", False):
        return "appointment_set"
    if getattr(ctx, "callback_set", False):
        return "callback_set"
    if getattr(ctx, "ownership_denied", False):
        return "wrong_person"
    if getattr(ctx, "disposition", None) == "DEAD":
        return "not_interested"
    if int(getattr(ctx, "turn_count", 0) or 0) > 0:
        return "conversation"
    return "no_conversation"
