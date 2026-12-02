import pytest

from backend.voice.processors.ai_softener import (
    _LEAKAGE_SAFE,
    _LEAKAGE_SAFE_FIGURE,
    _LEAKAGE_SAFE_MIDCALL,
    AISoftenerProcessor,
)

RECOVERIES = (_LEAKAGE_SAFE, _LEAKAGE_SAFE_MIDCALL, _LEAKAGE_SAFE_FIGURE)


def midcall():
    processor = AISoftenerProcessor()
    processor._turn_count = 5
    return processor


class TestLegitimateConversationSurvives:
    @pytest.mark.parametrize('text', [
        'Yeah so the ARV is basically what it would be worth after repairs.',
        'The after-repair value is just what it sells for once it is fixed up.',
        'I get that. What is the max offer you would want to see?',
        'What is the maximum offer you were hoping for?',
        'Our max is really up to what the team reviews.',
        'Totally, the roof is the big one here.',
    ])
    def test_a_concept_without_a_figure_is_not_blocked(self, text):
        assert midcall()._soften(text) not in RECOVERIES

    def test_the_prompts_own_jargon_translation_survives(self):
        text = 'ARV is just what it would be worth after repairs.'
        assert midcall()._soften(text) not in RECOVERIES


class TestRealFigureDisclosureIsStillBlocked:
    @pytest.mark.parametrize('text', [
        'Our max is $240,000 on this one.',
        'The ARV is 415000 so we can go to about 265000.',
        'Our maximum offer we can pay is 240 thousand.',
        'The after-repair value is $415,000.',
        'Our max we can pay is two hundred forty thousand.',
    ])
    def test_a_figure_beside_an_internal_term_is_blocked(self, text):
        assert midcall()._soften(text) == _LEAKAGE_SAFE_FIGURE


class TestTemplateAndVendorLeaksAreAlwaysBlocked:
    @pytest.mark.parametrize('text', [
        'Hey [name], I was looking at [address].',
        'Your distress score is 84.',
        'The lead score came back high.',
        'The composite score is strong.',
        'I am running on Claude so let me think.',
        'This is an OUTBOUND call.',
        'Was that inbound or outbound?',
    ])
    def test_blocked_regardless_of_figures(self, text):
        assert midcall()._soften(text) == _LEAKAGE_SAFE_MIDCALL


class TestRecoveryNeverResetsMidCall:
    @pytest.mark.parametrize('text', [
        'Hey [name], I was looking at [address].',
        'Our max is $240,000 on this one.',
        'Your distress score is 84.',
    ])
    def test_the_opening_greeting_is_never_used_after_the_first_turn(self, text):
        assert midcall()._soften(text) != _LEAKAGE_SAFE

    def test_a_template_leak_in_the_opening_line_still_recovers_as_a_greeting(self):
        processor = AISoftenerProcessor()
        assert processor._turn_count == 0
        assert processor._soften('Hey [name], I was looking at [address].') == _LEAKAGE_SAFE

    def test_every_recovery_line_is_non_empty(self):
        for recovery in RECOVERIES:
            assert recovery.strip()
