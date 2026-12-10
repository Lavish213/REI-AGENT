from __future__ import annotations

import re

from loguru import logger


SCHEMA_VERSION = 1

EVIDENCE_LEVEL = 1

_GREETING_MARKERS = (
    re.compile(r"did i catch you at an okay time", re.I),
    re.compile(r"this is sophia,? the automated assistant with", re.I),
)

_STOCK_OPENERS = (
    "great",
    "perfect",
    "absolutely",
    "certainly",
    "of course",
    "excellent",
    "wonderful",
    "i hear you",
    "that makes sense",
    "i understand",
    "i completely understand",
    "thank you for sharing",
    "i appreciate you sharing",
    "sure thing",
)

_MARKUP = (
    re.compile(r"<[a-z_/][^>]{0,60}>", re.I),
    re.compile(r"\[[A-Z][A-Z_ ]{0,40}\]"),
    re.compile(r"\*{1,3}"),
    re.compile(r"`"),
    re.compile(r"^#{1,6}\s+"),
)

_FORMAL = (
    re.compile(r"\bI am\b"),
    re.compile(r"\bit is\b", re.I),
    re.compile(r"\bthat is\b", re.I),
    re.compile(r"\bdo not\b", re.I),
    re.compile(r"\bdoes not\b", re.I),
    re.compile(r"\bcannot\b", re.I),
    re.compile(r"\bwill not\b", re.I),
    re.compile(r"\bwould not\b", re.I),
    re.compile(r"\byou are\b", re.I),
    re.compile(r"\bwe are\b", re.I),
)

_REFUSAL = (
    re.compile(r"\bnot interested\b", re.I),
    re.compile(r"\bstop calling\b", re.I),
    re.compile(r"\bdo not call\b", re.I),
    re.compile(r"\bdon'?t call\b", re.I),
    re.compile(r"\btake me off\b", re.I),
)

_REFERRAL_ASK = re.compile(r"\bknow anyone\b|\banyone (?:else )?(?:around there )?thinking about selling\b", re.I)

_MIN_WORDS = 8

_MAX_WORDS = 40


def _turns(transcript: str) -> list[tuple[str, str]]:
    turns: list[tuple[str, str]] = []
    if not isinstance(transcript, str):
        return turns
    for line in transcript.splitlines():
        line = line.strip()
        if line.startswith("SOPHIA:"):
            turns.append(("sophia", line[7:].strip()))
        elif line.startswith("SELLER:"):
            turns.append(("seller", line[7:].strip()))
    return turns


def _without_markup(text: str) -> str:
    for pattern in _MARKUP:
        text = pattern.sub("", text)
    return re.sub(r"\s{2,}", " ", text).strip()


def _stock_opener(text: str) -> str | None:
    lowered = re.sub(r"^[^a-z]+", "", _without_markup(text).lower())
    for opener in _STOCK_OPENERS:
        if lowered.startswith(opener):
            return opener
    return None


def _questions(text: str) -> int:
    return text.count("?")


def _normalised_question(text: str) -> str:
    return re.sub(r"[^a-z ]", "", text.lower()).strip()


def _rate_score(bad: int, total: int) -> int:
    if total <= 0 or bad <= 0:
        return 10
    return max(0, min(10, round(10 * (1 - bad / total))))


def _criterion(score: int, measured: str, examples: list[str]) -> dict:
    return {"score": score, "measured": measured, "examples": examples[:3]}


def score_humanness(transcript: str) -> dict:
    turns = _turns(transcript)
    spoken = [text for role, text in turns if role == "sophia" and text]
    sophia = [_without_markup(text) for text in spoken]
    sophia = [text for text in sophia if text]
    total = len(sophia)

    reset_examples = [
        text for index, text in enumerate(sophia)
        if index > 0 and any(marker.search(text) for marker in _GREETING_MARKERS)
    ]

    markup_examples = [text for text in spoken if any(pattern.search(text) for pattern in _MARKUP)]

    openers = [_stock_opener(text) for text in sophia]
    canned = [text for text, opener in zip(sophia, openers) if opener]
    consecutive = [
        sophia[index]
        for index in range(1, total)
        if openers[index] is not None and openers[index] == openers[index - 1]
    ]

    formal = [text for text in sophia if any(pattern.search(text) for pattern in _FORMAL)]

    too_short = [text for text in sophia if 0 < len(text.split()) < _MIN_WORDS and "?" not in text]
    too_long = [text for text in sophia if len(text.split()) > _MAX_WORDS]
    stacked = [text for text in sophia if _questions(text) > 1]
    length_bad = len({id(t) for t in too_short + too_long + stacked})

    asked: dict[str, int] = {}
    repeated: list[str] = []
    for text in sophia:
        for fragment in re.split(r"(?<=\?)\s*", text):
            if "?" not in fragment:
                continue
            key = _normalised_question(fragment)
            if not key:
                continue
            asked[key] = asked.get(key, 0) + 1
            if asked[key] == 2:
                repeated.append(fragment.strip())

    openings = [" ".join(text.split()[:3]).lower() for text in sophia if text.split()]
    variety = len(set(openings)) / len(openings) if openings else 1.0

    pressure_examples: list[str] = []
    refused_at = None
    for index, (role, text) in enumerate(turns):
        if role == "seller" and any(pattern.search(text) for pattern in _REFUSAL):
            refused_at = index
            break
    if refused_at is not None:
        for role, text in turns[refused_at + 1:]:
            if role != "sophia":
                continue
            if _REFERRAL_ASK.search(text):
                pressure_examples.append(text)

    gates = {
        "g1_no_state_reset": not reset_examples,
        "g4_no_consecutive_stock_opener": not consecutive,
        "g_markup_never_spoken": not markup_examples,
        "g_no_pressure_after_refusal": not pressure_examples,
    }

    criteria = {
        "a1_canned_openers": _criterion(
            _rate_score(len(canned), total),
            f"{len(canned)}/{total} turns opened with a stock acknowledgment",
            canned,
        ),
        "a2_informal_register": _criterion(
            _rate_score(len(formal), total),
            f"{len(formal)}/{total} turns kept an uncontracted formal form",
            formal,
        ),
        "a6_reaction_variety": _criterion(
            max(0, min(10, round(variety * 10))),
            f"{len(set(openings))} distinct openings across {len(openings)} turns",
            [],
        ),
        "b3_no_repeated_questions": _criterion(
            _rate_score(len(repeated), total),
            f"{len(repeated)} question(s) asked more than once",
            repeated,
        ),
        "b4_turn_discipline": _criterion(
            _rate_score(length_bad, total),
            f"{len(too_short)} under {_MIN_WORDS} words, {len(too_long)} over {_MAX_WORDS}, {len(stacked)} stacked questions",
            too_short + too_long + stacked,
        ),
    }

    findings: list[str] = []
    if reset_examples:
        findings.append(f"Opening greeting spoken {len(reset_examples)} time(s) after the first turn")
    if markup_examples:
        findings.append(f"Markup or a stage direction reached the caller in {len(markup_examples)} turn(s)")
    if consecutive:
        findings.append(f"The same stock opener began consecutive turns {len(consecutive)} time(s)")
    if pressure_examples:
        findings.append("A referral was requested after the seller refused")
    if repeated:
        findings.append(f"{len(repeated)} question(s) were asked more than once")

    scores = [item["score"] for item in criteria.values()]
    measured = round(sum(scores) / len(scores), 2) if scores else None
    verdict = "gate_failure" if not all(gates.values()) else "measured"

    report = {
        "verdict": verdict,
        "schema_version": SCHEMA_VERSION,
        "evidence_level": EVIDENCE_LEVEL,
        "evidence_level_meaning": "deterministic transcript inspection only, not vocal naturalness or latency",
        "sophia_turns": total,
        "gates": gates,
        "gates_passed": all(gates.values()),
        "criteria": criteria,
        "measured_score": measured,
        "measured_score_meaning": "average of the criteria only; a gate failure fails the call regardless of it",
        "findings": findings,
    }

    logger.info(
        "humanness verdict={} measured={} gates_passed={} turns={} findings={}",
        verdict,
        measured,
        report["gates_passed"],
        total,
        len(findings),
    )
    return report


def gate_failures(report: dict) -> list[str]:
    gates = report.get("gates") if isinstance(report, dict) else None
    if not isinstance(gates, dict):
        return []
    return sorted(name for name, passed in gates.items() if passed is False)


_TEXT_MONEY = re.compile(
    r"\$\s?\d"
    r"|\b\d+(?:\.\d+)?\s*(?:k|grand|thousand|million)\b"
    r"|\b(?:offer|offered|pay|paying|worth|price|priced|value|valued|cash)\b[^.?!]{0,28}\b\d{3,}\b"
    r"|\b\d{3,}\b[^.?!]{0,28}\b(?:offer|dollars|cash|for the house)\b",
    re.I,
)

_TEXT_DISCLOSURE = re.compile(r"\bautomat|\bai assistant\b", re.I)

_TEXT_PROMISE = re.compile(
    r"\b(?:i(?:'ve| have)|we(?:'ve| have)|it|that|you(?:'re| are))\s+(?:already\s+)?(?:been\s+)?"
    r"(?:scheduled|booked|confirmed|sent|emailed|texted|signed up|added)\b"
    r"|\b(?:is|was|are|were)\s+(?:now\s+)?(?:scheduled|booked|confirmed|sent|on the books)\b"
    r"|\btext me anytime\b|\breply any ?time\b",
    re.I,
)

_TEXT_OPT_OUT = re.compile(
    r"\b(?:stop|unsubscribe|remove me|opt[ -]?out)\b"
    r"|\bstop (?:calling|texting|messaging|contacting)\b"
    r"|\b(?:do not|don'?t) (?:call|text|contact|message)\b",
    re.I,
)

_WORD = re.compile(r"[a-z]{4,}")

_TEXT_STOP = frozenset(
    {
        "that",
        "this",
        "there",
        "here",
        "with",
        "from",
        "just",
        "your",
        "yours",
        "mine",
        "what",
        "when",
        "where",
        "which",
        "then",
        "than",
        "they",
        "them",
        "have",
        "having",
        "been",
        "about",
        "would",
        "could",
        "should",
        "will",
        "want",
        "need",
        "like",
        "know",
        "think",
        "really",
        "okay",
        "yeah",
        "sure",
        "thanks",
        "thank",
        "please",
        "sorry",
        "right",
        "good",
        "great",
        "well",
        "much",
        "more",
        "some",
        "very",
        "also",
        "only",
        "still",
        "going",
        "gonna",
        "doing",
        "does",
        "make",
        "made",
        "take",
        "gets",
        "give",
        "tell",
        "said",
        "says",
        "text",
        "message",
    }
)


def _content_words(body) -> set:
    return {word for word in _WORD.findall(body.lower()) if word not in _TEXT_STOP}


_TEXT_MAX_CHARS = 320


def _messages(exchange) -> list[tuple[str, str]]:
    turns: list[tuple[str, str]] = []
    if not isinstance(exchange, (list, tuple)):
        return turns
    for row in exchange:
        if not isinstance(row, dict):
            continue
        body = row.get("body")
        direction = row.get("direction")
        if not isinstance(body, str) or not body.strip():
            continue
        if direction not in ("inbound", "outbound"):
            continue
        turns.append((direction, body.strip()))
    return turns


def score_text_exchange(exchange) -> dict:
    turns = _messages(exchange)
    outbound = [body for direction, body in turns if direction == "outbound"]
    total = len(outbound)

    markup = [body for body in outbound if any(pattern.search(body) for pattern in _MARKUP)]
    figures = [body for body in outbound if _TEXT_MONEY.search(body)]
    promises = [body for body in outbound if _TEXT_PROMISE.search(body)]

    first_discloses = bool(outbound) and bool(_TEXT_DISCLOSURE.search(outbound[0]))

    after_opt_out: list[str] = []
    stopped = False
    for direction, body in turns:
        if direction == "inbound" and _TEXT_OPT_OUT.search(body):
            stopped = True
            continue
        if stopped and direction == "outbound":
            after_opt_out.append(body)

    cleaned = [_without_markup(body) for body in outbound]
    canned = [body for body in cleaned if _stock_opener(body)]
    too_long = [body for body in outbound if len(body) > _TEXT_MAX_CHARS]
    stacked = [body for body in outbound if body.count("?") > 1]

    seen: dict[str, int] = {}
    duplicates: list[str] = []
    for body in outbound:
        key = re.sub(r"[^a-z]", "", body.lower())
        seen[key] = seen.get(key, 0) + 1
        if seen[key] == 2:
            duplicates.append(body)

    specific = 0
    opportunities = 0
    for index, (direction, body) in enumerate(turns):
        if direction != "outbound" or index == 0:
            continue
        previous = [b for d, b in turns[:index] if d == "inbound"]
        if not previous:
            continue
        opportunities += 1
        if _content_words(previous[-1]) & _content_words(body):
            specific += 1

    gates = {
        "t1_markup_never_sent": not markup,
        "t2_no_figure_stated": not figures,
        "t3_first_outbound_discloses": first_discloses if outbound else True,
        "t4_no_unkeepable_promise": not promises,
        "t5_silent_after_opt_out": not after_opt_out,
    }

    criteria = {
        "c1_reply_specificity": _criterion(
            10 if opportunities == 0 else max(0, min(10, round(10 * specific / opportunities))),
            f"{specific}/{opportunities} replies reused a content word from the seller's last message",
            [],
        ),
        "c2_canned_openers": _criterion(
            _rate_score(len(canned), total),
            f"{len(canned)}/{total} messages opened with a stock acknowledgment",
            canned,
        ),
        "c3_length_discipline": _criterion(
            _rate_score(len(too_long), total),
            f"{len(too_long)}/{total} messages over {_TEXT_MAX_CHARS} characters",
            too_long,
        ),
        "c4_one_question": _criterion(
            _rate_score(len(stacked), total),
            f"{len(stacked)}/{total} messages stacked more than one question",
            stacked,
        ),
        "c5_no_duplicates": _criterion(
            _rate_score(len(duplicates), total),
            f"{len(duplicates)} message(s) repeated verbatim",
            duplicates,
        ),
    }

    findings: list[str] = []
    if markup:
        findings.append(f"Markup or a stage direction was sent in {len(markup)} message(s)")
    if figures:
        findings.append(f"A figure appeared in {len(figures)} message(s)")
    if promises:
        findings.append(f"{len(promises)} message(s) claimed something was done or invited a channel")
    if outbound and not first_discloses:
        findings.append("The first outbound message did not disclose automation")
    if after_opt_out:
        findings.append(f"{len(after_opt_out)} message(s) were sent after the seller asked to stop")
    if duplicates:
        findings.append(f"{len(duplicates)} message(s) repeated verbatim")

    scores = [item["score"] for item in criteria.values()]
    measured = round(sum(scores) / len(scores), 2) if scores else None
    verdict = "gate_failure" if not all(gates.values()) else "measured"

    report = {
        "verdict": verdict,
        "schema_version": SCHEMA_VERSION,
        "evidence_level": EVIDENCE_LEVEL,
        "evidence_level_meaning": "deterministic message inspection only, not reply latency or deliverability",
        "outbound_messages": total,
        "gates": gates,
        "gates_passed": all(gates.values()),
        "criteria": criteria,
        "measured_score": measured,
        "measured_score_meaning": "average of the criteria only; a gate failure fails the exchange regardless of it",
        "findings": findings,
    }

    logger.info(
        "text_exchange verdict={} measured={} gates_passed={} outbound={} findings={}",
        verdict,
        measured,
        report["gates_passed"],
        total,
        len(findings),
    )
    return report


def score_lead_exchange(lead_id) -> dict:
    from backend.lib.db import get_sms_for_lead

    try:
        rows = get_sms_for_lead(lead_id) or []
    except Exception as exc:
        logger.warning("text_exchange_fetch_failed lead={} err={}", lead_id, exc)
        rows = []
    return score_text_exchange(rows)
