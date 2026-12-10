import pytest

from backend.voice.text_guard import (
    KILL_SWITCH_REPLACEMENT,
    NEUTRAL_REPLACEMENT,
    SAFE_DEFLECT,
    SEVERITY_EXACT,
    SEVERITY_REVIEW,
    SEVERITY_WARN,
    compliance_decision,
    guard_outbound_text,
    is_fair_housing_violation,
)


class TestFairHousing:
    @pytest.mark.parametrize('text', [
        'What is the crime rate around there?',
        'It depends on the type of people in the area.',
        'Those people moved in recently.',
        'It is that kind of area.',
        'It is a changing neighborhood.',
    ])
    def test_banned_phrases_alone_are_violations(self, text):
        assert is_fair_housing_violation(text) is True

    @pytest.mark.parametrize('text', [
        'It is a good neighborhood with a lot of hispanic families.',
        'The school district is mostly black families.',
        'Schools are great, lots of jewish families.',
    ])
    def test_quality_plus_demographic_is_a_violation(self, text):
        assert is_fair_housing_violation(text) is True

    @pytest.mark.parametrize('text', [
        'It is a good neighborhood.',
        'The school district matters to a lot of buyers.',
        'The roof needs work and the kitchen is dated.',
        'We can close in two weeks.',
    ])
    def test_neutral_statements_are_not_violations(self, text):
        assert is_fair_housing_violation(text) is False

    @pytest.mark.parametrize('bad', ['', None, 12, [], {}])
    def test_malformed_input_is_not_a_violation_and_does_not_raise(self, bad):
        assert is_fair_housing_violation(bad) is False


class TestComplianceChain:
    def test_the_kill_switch_outranks_everything(self):
        decision = compliance_decision('subject to the existing mortgage', kill_switch=True)
        assert decision['action'] == 'replace'
        assert decision['text'] == KILL_SWITCH_REPLACEMENT
        assert decision['reason'] == 'kill_switch_blocked'

    def test_a_do_not_pitch_term_is_blocked(self):
        decision = compliance_decision('we could do a lease option here', do_not_pitch=['lease option'])
        assert decision['action'] == 'replace'
        assert decision['text'] == SAFE_DEFLECT
        assert decision['reason'].startswith('dnp_blocked:')

    def test_do_not_pitch_outranks_a_phrase_rule(self):
        decision = compliance_decision('we could do subject to', do_not_pitch=['subject to'])
        assert decision['reason'].startswith('dnp_blocked:')

    @pytest.mark.parametrize('text', [
        'we can do subject to on this one',
        'you could take over the mortgage payments',
        'we would assume the loan',
        'this would be a novation',
    ])
    def test_exact_rules_replace_the_text(self, text):
        decision = compliance_decision(text)
        assert decision['action'] == 'replace'
        assert decision['severity'] == SEVERITY_EXACT
        assert decision['text']

    @pytest.mark.parametrize('text', [
        'we could look at seller financing',
        'owner financing is possible',
        'a lease option might work',
        'rent to own is another route',
    ])
    def test_warn_rules_warn_without_replacing(self, text):
        decision = compliance_decision(text)
        assert decision['action'] == 'warn'
        assert decision['severity'] == SEVERITY_WARN
        assert decision['text'] is None

    def test_review_rules_allow_but_record_the_severity(self):
        decision = compliance_decision('a wrap around the mortgage')
        assert decision['action'] == 'allow'
        assert decision['severity'] == SEVERITY_REVIEW

    def test_ordinary_text_is_allowed(self):
        decision = compliance_decision('the roof needs work and we can close in two weeks')
        assert decision == {'action': 'allow', 'text': None, 'severity': None, 'reason': None}

    @pytest.mark.parametrize('bad', ['', None, 12, [], {}])
    def test_malformed_input_is_allowed_and_does_not_raise(self, bad):
        assert compliance_decision(bad)['action'] == 'allow'

    @pytest.mark.parametrize('terms', [None, 'subject to', 12, [None, 12, ''], ()])
    def test_a_malformed_do_not_pitch_list_does_not_raise(self, terms):
        assert compliance_decision('ordinary text here', do_not_pitch=terms)['action'] == 'allow'


class TestTheCombinedGuard:
    def test_fair_housing_is_checked_before_compliance(self):
        decision = guard_outbound_text('those people want subject to deals')
        assert decision['reason'] == 'fair_housing'
        assert decision['text'] == NEUTRAL_REPLACEMENT

    def test_compliance_still_applies_when_fair_housing_passes(self):
        decision = guard_outbound_text('we can do subject to on this one')
        assert decision['severity'] == SEVERITY_EXACT

    def test_clean_text_passes_both(self):
        assert guard_outbound_text('the roof needs work, would you consider an offer?')['action'] == 'allow'

    def test_the_kill_switch_reaches_the_combined_guard(self):
        assert guard_outbound_text('anything at all', kill_switch=True)['text'] == KILL_SWITCH_REPLACEMENT

    @pytest.mark.parametrize('bad', ['', None, 12, [], {}])
    def test_malformed_input_does_not_raise(self, bad):
        assert guard_outbound_text(bad)['action'] == 'allow'


class TestEveryReplacementIsSpeakable:
    @pytest.mark.parametrize('replacement', [NEUTRAL_REPLACEMENT, SAFE_DEFLECT, KILL_SWITCH_REPLACEMENT])
    def test_replacements_are_non_empty_prose(self, replacement):
        assert replacement.strip()
        assert not replacement.startswith('[')
