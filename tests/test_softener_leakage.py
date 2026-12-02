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


class TestOnlySpokenWordsReachTheCaller:
    @pytest.mark.parametrize('text,spoken', [
        ('[WARMLY] Yeah I hear you on that.', 'Yeah I hear you on that.'),
        ('[PAUSE] Okay so the roof is the big one.', 'Okay so the roof is the big one.'),
        ('**Yeah** that makes sense to me.', 'Yeah that makes sense to me.'),
        ('<break time="300ms"/> So what is the timeline?', 'So what is the timeline?'),
        ('## Next steps', 'Next steps'),
        ('- first thing', 'first thing'),
        ('`roof` needs work.', 'roof needs work.'),
    ])
    def test_markup_is_stripped_but_the_words_survive(self, text, spoken):
        assert midcall()._soften(text) == spoken

    def test_a_frame_that_is_only_markup_becomes_empty(self):
        assert midcall()._soften('---') == ''

    def test_ordinary_speech_keeps_its_words(self):
        text = 'Totally, the roof is the big one here.'
        assert midcall()._soften(text) == text

    def test_stripping_runs_after_the_safety_net_so_a_tagged_disclosure_is_still_caught(self):
        assert midcall()._soften('[WARMLY] our max is $240,000.') == _LEAKAGE_SAFE_FIGURE

    def test_a_tagged_template_leak_is_still_caught(self):
        assert midcall()._soften('[WARMLY] Hey [name] at [address].') == _LEAKAGE_SAFE_MIDCALL


class TestTheSoftenerDoesNotCreateABannedOpener:
    def softened(self, text):
        from backend.voice.processors.ai_softener import AISoftenerProcessor
        processor = AISoftenerProcessor()
        processor._turn_count = 5
        return processor._soften(text)

    @pytest.mark.parametrize('text', [
        'I understand. It is a big decision.',
        'That makes sense. When were you hoping to move?',
    ])
    def test_a_banned_opener_is_not_replaced_with_another_banned_opener(self, text):
        from backend.qa.humanness import _stock_opener
        assert _stock_opener(self.softened(text)) is None
