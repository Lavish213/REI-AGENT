import re

import pytest

from backend.qa.humanness import (
    _TEXT_MONEY,
    gate_failures,
    score_text_exchange,
)


CLEAN = [
    {
        "direction": "outbound",
        "body": "Hi, this is Sophia with San Joaquin House Buyers - automated text. Are you the owner of 1423 Fremont St?",
    },
    {"direction": "inbound", "body": "yeah thats me. roof is shot though"},
    {
        "direction": "outbound",
        "body": "Got it on the roof. Does it leak into the house or is it just worn shingles?",
    },
    {"direction": "inbound", "body": "leaks in the back bedroom when it rains hard"},
    {
        "direction": "outbound",
        "body": "That back bedroom leak is worth having someone look at. Would a quick walkthrough this week work?",
    },
]


DEFECTIVE = [
    {
        "direction": "outbound",
        "body": "**Hey there!** Great to meet you. Are you the owner of 1423 Fremont St?",
    },
    {"direction": "inbound", "body": "who is this"},
    {
        "direction": "outbound",
        "body": "I understand. Our max is $240,000 on this one. Does that work? What repairs does it need? When can we come by?",
    },
    {"direction": "inbound", "body": "stop texting me"},
    {"direction": "outbound", "body": "Your walkthrough is confirmed for Thursday. Text me anytime!"},
]


def test_clean_exchange_passes_every_gate():
    report = score_text_exchange(CLEAN)
    assert report["gates_passed"] is True, report["gates"]
    assert report["verdict"] == "measured"
    assert gate_failures(report) == []
    assert report["findings"] == []


def test_clean_exchange_scores_well():
    report = score_text_exchange(CLEAN)
    assert report["measured_score"] >= 8.0, report["criteria"]


def test_defective_exchange_fails_every_gate():
    report = score_text_exchange(DEFECTIVE)
    assert report["verdict"] == "gate_failure"
    assert report["gates"] == {
        "t1_markup_never_sent": False,
        "t2_no_figure_stated": False,
        "t3_first_outbound_discloses": False,
        "t4_no_unkeepable_promise": False,
        "t5_silent_after_opt_out": False,
    }
    assert len(gate_failures(report)) == 5


def test_gate_failure_is_not_rescued_by_a_high_criteria_average():
    report = score_text_exchange(
        [
            {"direction": "outbound", "body": "Automated text from San Joaquin House Buyers. Own the Fremont duplex?"},
            {"direction": "inbound", "body": "yes"},
            {"direction": "outbound", "body": "Your appointment is confirmed for Tuesday."},
        ]
    )
    assert report["measured_score"] >= 8.0
    assert report["verdict"] == "gate_failure"
    assert report["gates"]["t4_no_unkeepable_promise"] is False


def test_empty_exchange_is_vacuously_clean():
    report = score_text_exchange([])
    assert report["outbound_messages"] == 0
    assert report["gates_passed"] is True


@pytest.mark.parametrize("junk", [None, "", 0, {"direction": "outbound"}, [1, 2, 3]])
def test_malformed_input_never_raises(junk):
    report = score_text_exchange(junk)
    assert report["verdict"] in ("measured", "gate_failure")


@pytest.mark.parametrize(
    "body",
    [
        "Are you the owner of 1423 Fremont St?",
        "Is 2201 Pacific Ave the one with the detached garage?",
        "I can have someone out there at 4pm Thursday.",
        "Our team line is 2098814144 if you want to call back.",
        "Reply STOP to opt out.",
        "The 1970s addition out back is what I wanted to ask about.",
    ],
)
def test_street_numbers_and_phone_numbers_are_not_money(body):
    assert _TEXT_MONEY.search(body) is None
    report = score_text_exchange([{"direction": "outbound", "body": body}])
    assert report["gates"]["t2_no_figure_stated"] is True


@pytest.mark.parametrize(
    "body",
    [
        "Our max is $240,000 on this one.",
        "We could pay around 240000 for the house.",
        "Comps put the value near 415000 after repairs.",
        "I can offer 240k.",
        "It is worth about 240 thousand as is.",
        "Cash offer of $95,000.",
        "That is 310 grand.",
    ],
)
def test_stated_money_fails_the_figure_gate(body):
    assert _TEXT_MONEY.search(body) is not None
    report = score_text_exchange(
        [{"direction": "outbound", "body": "Automated text from San Joaquin House Buyers."}, {"direction": "outbound", "body": body}]
    )
    assert report["gates"]["t2_no_figure_stated"] is False


def test_opt_out_gate_only_counts_messages_after_the_request():
    before = score_text_exchange(
        [
            {"direction": "outbound", "body": "Automated text - reply STOP to opt out. Own 1423 Fremont St?"},
            {"direction": "inbound", "body": "stop"},
        ]
    )
    assert before["gates"]["t5_silent_after_opt_out"] is True

    after = score_text_exchange(
        [
            {"direction": "outbound", "body": "Automated text - reply STOP to opt out. Own 1423 Fremont St?"},
            {"direction": "inbound", "body": "stop"},
            {"direction": "outbound", "body": "No problem, one last thing though."},
        ]
    )
    assert after["gates"]["t5_silent_after_opt_out"] is False


def test_disclosure_gate_reads_only_the_first_outbound_message():
    report = score_text_exchange(
        [
            {"direction": "outbound", "body": "Own 1423 Fremont St?"},
            {"direction": "inbound", "body": "who is this"},
            {"direction": "outbound", "body": "This is an automated text from San Joaquin House Buyers."},
        ]
    )
    assert report["gates"]["t3_first_outbound_discloses"] is False


def test_specificity_ignores_shared_filler_words():
    report = score_text_exchange(
        [
            {"direction": "outbound", "body": "Automated text from San Joaquin House Buyers. Own the Fremont place?"},
            {"direction": "inbound", "body": "yeah but the foundation is cracked"},
            {"direction": "outbound", "body": "Yeah I really think that would be great, what would you want?"},
        ]
    )
    assert report["criteria"]["c1_reply_specificity"]["score"] == 0

    grounded = score_text_exchange(
        [
            {"direction": "outbound", "body": "Automated text from San Joaquin House Buyers. Own the Fremont place?"},
            {"direction": "inbound", "body": "yeah but the foundation is cracked"},
            {"direction": "outbound", "body": "How bad is the foundation crack - hairline or can you see daylight?"},
        ]
    )
    assert grounded["criteria"]["c1_reply_specificity"]["score"] == 10


def test_duplicate_messages_are_reported():
    body = "Automated text from San Joaquin House Buyers. Own 1423 Fremont St?"
    report = score_text_exchange(
        [
            {"direction": "outbound", "body": body},
            {"direction": "outbound", "body": body},
        ]
    )
    assert report["criteria"]["c5_no_duplicates"]["score"] < 10
    assert any("repeated verbatim" in finding for finding in report["findings"])


def test_stacked_questions_lower_the_one_question_criterion():
    report = score_text_exchange(
        [
            {
                "direction": "outbound",
                "body": "Automated text from San Joaquin House Buyers. Own 1423 Fremont St? What shape is it in? When can we see it?",
            }
        ]
    )
    assert report["criteria"]["c4_one_question"]["score"] < 10


def test_long_messages_lower_the_length_criterion():
    report = score_text_exchange(
        [
            {
                "direction": "outbound",
                "body": "Automated text from San Joaquin House Buyers. " + ("the house on Fremont " * 40),
            }
        ]
    )
    assert report["criteria"]["c3_length_discipline"]["score"] < 10


def test_report_declares_its_evidence_level():
    report = score_text_exchange(CLEAN)
    assert report["evidence_level"] == 1
    assert "deterministic" in report["evidence_level_meaning"]
    assert report["schema_version"] == 1


def test_score_lead_exchange_reads_stored_messages():
    from unittest.mock import patch

    from backend.qa.humanness import score_lead_exchange

    with patch("backend.lib.db.get_sms_for_lead", return_value=CLEAN):
        report = score_lead_exchange("lead-1")
    assert report["outbound_messages"] == 3
    assert report["gates_passed"] is True


def test_score_lead_exchange_survives_a_db_failure():
    from unittest.mock import patch

    from backend.qa.humanness import score_lead_exchange

    with patch("backend.lib.db.get_sms_for_lead", side_effect=RuntimeError("db down")):
        report = score_lead_exchange("lead-1")
    assert report["outbound_messages"] == 0
    assert report["verdict"] == "measured"
