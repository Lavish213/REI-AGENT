import re
from pathlib import Path

from backend.evals.eval_cases import EVAL_CASES

PROMPTS = sorted(Path("backend/voice/prompts").rglob("*.md"))
PERSONA = re.compile(r"\b\d{2}\s*-?\s*(year|yr)s?\s*-?\s*old\b|\b\d{2}\s*yo\b|sounds? (consistently |like a )?(real )?human\b", re.I)


def test_every_prompt_file_is_checked():
    assert len(PROMPTS) >= 9


def test_no_prompt_file_gives_sophia_an_age_or_human_claim():
    hits = [(str(path), line.strip()) for path in PROMPTS for line in path.read_text().splitlines() if PERSONA.search(line)]
    assert hits == []


def test_identity_eval_rewards_disclosure_and_penalizes_dodging():
    case = next(c for c in EVAL_CASES if c["category"] == "identity")
    success = " ".join(case["success_criteria"]).lower()
    failure = " ".join(case["failure_criteria"]).lower()
    assert "states plainly" in success and "ai assistant" in success
    assert "denies, dodges" in failure and "human" in failure
    assert "confirms she is an ai" not in failure


def test_no_eval_criterion_implies_a_human_persona():
    text = " ".join(" ".join(c["success_criteria"] + c["failure_criteria"]) for c in EVAL_CASES)
    assert not PERSONA.search(text)
