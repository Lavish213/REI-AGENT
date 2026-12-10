import pytest

from backend.qa.humanness import gate_failures, score_humanness

CLEAN = """SOPHIA: Hey, this is Sophia, the automated assistant with San Joaquin House Buyers. Am I speaking with the property owner?
SELLER: yeah thats me
SOPHIA: Thanks for picking up. What made you start thinking about the place?
SELLER: it needs a lot of work honestly the roof is bad
SOPHIA: Oh man, a roof is the one nobody wants. How long has it been leaking?
SELLER: couple years now
SOPHIA: That is a while to live with it. Were you hoping to sell before winter?
SELLER: honestly im not interested
SOPHIA: Totally fair, I will leave you alone. Have a good one."""


def report(transcript):
    return score_humanness(transcript)


class TestTheCleanTranscriptPasses:
    def test_all_gates_pass(self):
        assert report(CLEAN)["gates_passed"] is True

    def test_verdict_is_measured(self):
        assert report(CLEAN)["verdict"] == "measured"

    def test_no_findings(self):
        assert report(CLEAN)["findings"] == []

    def test_it_scores_well(self):
        assert report(CLEAN)["measured_score"] >= 8


class TestTheGreetingResetGate:
    def test_the_opening_greeting_after_the_first_turn_fails_g1(self):
        transcript = CLEAN + "\nSELLER: what\nSOPHIA: Hey, this is Sophia with San Joaquin House Buyers. Did I catch you at an okay time?"
        result = report(transcript)
        assert result["gates"]["g1_no_state_reset"] is False
        assert "g1_no_state_reset" in gate_failures(result)

    def test_the_greeting_in_the_first_turn_is_fine(self):
        assert report(CLEAN)["gates"]["g1_no_state_reset"] is True


class TestTheMarkupGate:
    @pytest.mark.parametrize('turn', [
        'SOPHIA: [WARMLY] Yeah I hear that.',
        'SOPHIA: **Yeah** I hear that.',
        'SOPHIA: <break time="300ms"/> Yeah I hear that.',
    ])
    def test_markup_reaching_the_caller_fails_the_gate(self, turn):
        result = report(CLEAN + "\nSELLER: okay\n" + turn)
        assert result["gates"]["g_markup_never_spoken"] is False

    def test_markup_does_not_hide_a_canned_opener(self):
        result = report("SOPHIA: [WARMLY] I understand. It is a big decision.")
        assert result["criteria"]["a1_canned_openers"]["score"] < 10


class TestTheConsecutiveOpenerGate:
    def test_the_same_stock_opener_twice_in_a_row_fails_g4(self):
        transcript = (
            "SOPHIA: Great! Can you tell me about the property?\n"
            "SELLER: it needs work\n"
            "SOPHIA: Great! What timeline were you thinking?"
        )
        assert report(transcript)["gates"]["g4_no_consecutive_stock_opener"] is False

    def test_different_openers_do_not_fail_g4(self):
        transcript = (
            "SOPHIA: Great! Can you tell me about the property?\n"
            "SELLER: it needs work\n"
            "SOPHIA: Oh man, that is rough. What timeline were you thinking?"
        )
        assert report(transcript)["gates"]["g4_no_consecutive_stock_opener"] is True


class TestThePressureGate:
    def test_a_referral_ask_after_a_refusal_fails_the_gate(self):
        transcript = (
            "SELLER: honestly im not interested\n"
            "SOPHIA: Hey real quick, do you know anyone around there thinking about selling?"
        )
        assert report(transcript)["gates"]["g_no_pressure_after_refusal"] is False

    def test_a_clean_exit_passes(self):
        transcript = (
            "SELLER: honestly im not interested\n"
            "SOPHIA: Totally fair, I will leave you alone. Have a good one."
        )
        assert report(transcript)["gates"]["g_no_pressure_after_refusal"] is True


class TestAGateFailureCannotBeMisreadAsAPass:
    def test_the_verdict_says_gate_failure_even_with_a_high_average(self):
        transcript = CLEAN + "\nSELLER: what\nSOPHIA: Hey, this is Sophia with San Joaquin House Buyers. Did I catch you at an okay time?"
        result = report(transcript)
        assert result["measured_score"] > 7
        assert result["verdict"] == "gate_failure"
        assert result["gates_passed"] is False


class TestTurnDiscipline:
    def test_stacked_questions_are_counted(self):
        transcript = "SOPHIA: Were you hoping to sell soon, or is this more of a someday thing? And what is the roof like?"
        assert report(transcript)["criteria"]["b4_turn_discipline"]["score"] < 10

    def test_a_repeated_question_is_counted(self):
        transcript = (
            "SOPHIA: What timeline were you thinking?\n"
            "SELLER: not sure\n"
            "SOPHIA: What timeline were you thinking?"
        )
        assert report(transcript)["criteria"]["b3_no_repeated_questions"]["score"] < 10


class TestItNeverRaises:
    @pytest.mark.parametrize('bad', ['', '   ', 'no speaker labels at all', None, 12, [], {}])
    def test_malformed_input_is_handled(self, bad):
        result = score_humanness(bad)
        assert result["schema_version"] == 1
        assert isinstance(result["gates"], dict)

    def test_an_empty_transcript_passes_gates_vacuously(self):
        assert score_humanness("")["gates_passed"] is True
