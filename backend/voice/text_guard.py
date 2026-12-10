from __future__ import annotations

import re

NEUTRAL_REPLACEMENT = "That area has a solid market for what we do."

SAFE_DEFLECT = "Let me have Alanzo follow up with you on that one."

KILL_SWITCH_REPLACEMENT = (
    "I want to make sure we get you the right information. "
    "Let me have someone from our team follow up with you directly."
)

SEVERITY_EXACT = "exact_block"

SEVERITY_WARN = "soft_warn"

SEVERITY_REVIEW = "operator_review"

WARN_INSTRUCTION = "[Watch: possible creative finance term used. Deflect to Alanzo if seller asks follow-up.]"

_DEMOGRAPHIC_WORDS = re.compile(
    r"\b(race|racial|ethnicity|ethnic|religion|religious|national origin|"
    r"hispanic|latino|latina|black|white|asian|arab|jewish|muslim|christian|immigrant)\b",
    re.IGNORECASE,
)

_NEIGHBORHOOD_QUALITY = re.compile(
    r"\b(good neighborhood|bad neighborhood|nice neighborhood)\b",
    re.IGNORECASE,
)

_BANNED_PHRASES = re.compile(
    r"\b(crime rate|type of people|those people|that kind of area|changing neighborhood)\b",
    re.IGNORECASE,
)

_SCHOOL_DEMOGRAPHIC = re.compile(
    r"\b(school quality|school district|schools (are|were|used to))\b",
    re.IGNORECASE,
)

PHRASE_RULES = [
    (re.compile(r"\bsubject[- ]to\b|\btake over.*(?:mortgage|loan|payments)\b|\bassume.*(?:the )?(?:mortgage|loan)\b", re.I), SEVERITY_EXACT, "Let me have Alanzo follow up on the creative finance options."),
    (re.compile(r"\bnovation\b|\bnovat\b", re.I), SEVERITY_EXACT, "Let me have Alanzo follow up on that structure."),
    (re.compile(r"\bwrap\b.*\bmortgage\b|\bwrap mortgage\b", re.I), SEVERITY_REVIEW, None),
    (re.compile(r"\bseller financ|\bowner financ", re.I), SEVERITY_WARN, None),
    (re.compile(r"\blease option|\brent to own\b", re.I), SEVERITY_WARN, None),
]


def is_fair_housing_violation(text: str) -> bool:
    if not isinstance(text, str) or not text:
        return False
    if _BANNED_PHRASES.search(text):
        return True
    if _NEIGHBORHOOD_QUALITY.search(text) and _DEMOGRAPHIC_WORDS.search(text):
        return True
    if _SCHOOL_DEMOGRAPHIC.search(text) and _DEMOGRAPHIC_WORDS.search(text):
        return True
    return False


def compliance_decision(text, kill_switch: bool = False, do_not_pitch=()) -> dict:
    if not isinstance(text, str) or not text:
        return {"action": "allow", "text": None, "severity": None, "reason": None}

    if kill_switch:
        return {"action": "replace", "text": KILL_SWITCH_REPLACEMENT, "severity": None, "reason": "kill_switch_blocked"}

    lowered = text.lower()
    terms = do_not_pitch if isinstance(do_not_pitch, (list, tuple, set)) else ()
    for term in terms:
        if isinstance(term, str) and term and term.lower() in lowered:
            return {"action": "replace", "text": SAFE_DEFLECT, "severity": None, "reason": "dnp_blocked:" + term}

    for pattern, severity, replacement in PHRASE_RULES:
        if pattern.search(text):
            reason = "rule_" + severity + ":" + pattern.pattern[:30]
            if severity == SEVERITY_EXACT:
                return {"action": "replace", "text": replacement or SAFE_DEFLECT, "severity": severity, "reason": reason}
            if severity == SEVERITY_WARN:
                return {"action": "warn", "text": None, "severity": severity, "reason": reason}
            return {"action": "allow", "text": None, "severity": severity, "reason": reason}

    return {"action": "allow", "text": None, "severity": None, "reason": None}


def guard_outbound_text(text, kill_switch: bool = False, do_not_pitch=()) -> dict:
    if is_fair_housing_violation(text):
        return {"action": "replace", "text": NEUTRAL_REPLACEMENT, "severity": None, "reason": "fair_housing"}
    return compliance_decision(text, kill_switch=kill_switch, do_not_pitch=do_not_pitch)


OPENER_MAP = [
    (re.compile(r"^Certainly[!,.]?\s*", re.I), ""),
    (re.compile(r"^Absolutely[!,.]?\s*", re.I), ""),
    (re.compile(r"^Of course[!,.]?\s*", re.I), ""),
    (re.compile(r"^Great[!,.]?\s*", re.I), ""),
    (re.compile(r"^Sure thing[!,.]?\s*", re.I), ""),
    (re.compile(r"^I completely understand[!,.]?\s*", re.I), "I get that — "),
    (re.compile(r"^I understand[!,.]?\s*", re.I), ""),
    (re.compile(r"^That makes sense[!,.]?\s*", re.I), ""),
    (re.compile(r"^That's great[!,.]?\s*", re.I), ""),
    (re.compile(r"^That's wonderful[!,.]?\s*", re.I), ""),
    (re.compile(r"^How wonderful[!,.]?\s*", re.I), ""),
    (re.compile(r"^Wonderful[!,.]?\s*", re.I), ""),
    (re.compile(r"^Perfect[!,.]?\s*", re.I), ""),
    (re.compile(r"^Excellent[!,.]?\s*", re.I), ""),
    (re.compile(r"^Thank you for sharing that[!,.]?\s*", re.I), ""),
    (re.compile(r"^Thank you for (?:telling|letting) me know[!,.]?\s*", re.I), ""),
    (re.compile(r"^I appreciate you sharing that[!,.]?\s*", re.I), ""),
]

INLINE_MAP = [
    (re.compile(r"\bI would like to\b", re.I), "I'd like to"),
    (re.compile(r"\bI am\b", re.I), "I'm"),
    (re.compile(r"\bwe are\b", re.I), "we're"),
    (re.compile(r"\bthey are\b", re.I), "they're"),
    (re.compile(r"\byou are\b", re.I), "you're"),
    (re.compile(r"\bit is\b", re.I), "it's"),
    (re.compile(r"\bthat is\b", re.I), "that's"),
    (re.compile(r"\bwould not\b", re.I), "wouldn't"),
    (re.compile(r"\bcannot\b", re.I), "can't"),
    (re.compile(r"\bdo not\b", re.I), "don't"),
    (re.compile(r"\bdoes not\b", re.I), "doesn't"),
    (re.compile(r"\bwill not\b", re.I), "won't"),
    (re.compile(r"\bAs an AI\b", re.I), ""),
    (re.compile(r"\bas your AI assistant\b", re.I), ""),
]

REPEATABLE_STARTERS = [
    "i hear you",
    "i completely understand",
    "that makes sense",
    "no worries",
    "makes sense",
]

MAX_REPEAT_WINDOW = 6

LEAKAGE_PATTERNS = [
    re.compile(r"\[name\]", re.I),
    re.compile(r"\[address\]", re.I),
    re.compile(r"\binbound or outbound\b", re.I),
    re.compile(r"\bcall type\b", re.I),
    re.compile(r"\bright opening\b", re.I),
    re.compile(r"owner.{0,5}s name and address", re.I),
    re.compile(r"\bOUTBOUND\b"),
    re.compile(r"\bINBOUND\b"),
    re.compile(r"\bdistress\s+score\b", re.I),
    re.compile(r"\b(claude|anthropic|openai|chatgpt|gpt-\d|gemini)\b", re.I),
    re.compile(r"\blead\s+score\b", re.I),
    re.compile(r"\bcomposite\s+score\b", re.I),
]

FIGURE_GATED_PATTERNS = [
    re.compile(r"\bmax(imum)?\s+(offer|we\s+can\s+pay)\b", re.I),
    re.compile(r"\bour\s+max\s+is\b", re.I),
    re.compile(r"\bafter[- ]repair[- ]value\b", re.I),
    re.compile(r"\bARV\s+is\b", re.I),
]

SPOKEN_ONLY = [
    re.compile(r"<[a-z_/][^>]{0,60}>", re.I),
    re.compile(r"\[[A-Z][A-Z_ ]{0,40}\]"),
    re.compile(r"^#{1,6}\s+", re.M),
    re.compile(r"^\s*[-*+]\s+", re.M),
    re.compile(r"^-{3,}$", re.M),
    re.compile(r"\*{1,3}"),
    re.compile(r"`+"),
]

FIGURE = re.compile(
    r"\$\s?\d"
    r"|\b\d{3,}\b"
    r"|\b\d+(?:\.\d+)?\s*(?:k|grand|thousand|million)\b"
    r"|\b(?:hundred|thousand|million)\b",
    re.I,
)

INTERNAL_PROPERTY_LABEL = re.compile(
    r"(?:the\s+)?QA TEST ONLY\s*-\s*DO NOT CONTACT(?:\s+property)?",
    re.I,
)

LEAKAGE_SAFE = "Hey, this is Sophia with San Joaquin House Buyers. Did I catch you at an okay time?"

LEAKAGE_SAFE_MIDCALL = "Sorry — let me say that another way."

LEAKAGE_SAFE_FIGURE = "I'd rather have the team confirm an exact number with you."


def guard_outbound_message(text, kill_switch: bool = False, do_not_pitch=()) -> dict:
    if not isinstance(text, str) or not text.strip():
        return {"action": "refuse", "text": None, "reason": "empty"}

    for pattern in LEAKAGE_PATTERNS:
        if pattern.search(text):
            return {"action": "refuse", "text": None, "reason": "leakage:" + pattern.pattern[:30]}

    if FIGURE.search(text):
        for pattern in FIGURE_GATED_PATTERNS:
            if pattern.search(text):
                return {"action": "replace", "text": LEAKAGE_SAFE_FIGURE, "reason": "figure:" + pattern.pattern[:30]}

    cleaned = spoken_words_only(text)
    if not cleaned or not re.search(r"[0-9A-Za-z]", cleaned):
        return {"action": "refuse", "text": None, "reason": "markup_only"}

    cleaned = INTERNAL_PROPERTY_LABEL.sub("the property", cleaned)
    cleaned = apply_openers(cleaned)
    cleaned = apply_contractions(cleaned)
    if not cleaned:
        return {"action": "refuse", "text": None, "reason": "empty_after_softening"}

    decision = guard_outbound_text(cleaned, kill_switch=kill_switch, do_not_pitch=do_not_pitch)
    if decision["action"] == "replace":
        return {"action": "replace", "text": decision["text"], "reason": decision["reason"]}

    return {"action": "send", "text": cleaned, "reason": decision["reason"]}


def apply_openers(text: str) -> str:
    for pattern, replacement in OPENER_MAP:
        new_text = pattern.sub(replacement, text, count=1)
        if new_text != text:
            return new_text.lstrip()
    return text


def spoken_words_only(text: str) -> str:
    for pattern in SPOKEN_ONLY:
        text = pattern.sub("", text)
    return re.sub(r"\s{2,}", " ", text).strip()


def apply_contractions(text: str) -> str:
    for pattern, replacement in INLINE_MAP:
        text = pattern.sub(replacement, text)
    return text.strip()


def extract_starter(text: str) -> str | None:
    lower = text.lower().strip()
    for s in REPEATABLE_STARTERS:
        if lower.startswith(s):
            return s
    return None
