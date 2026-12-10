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
