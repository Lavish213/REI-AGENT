from types import SimpleNamespace
from unittest.mock import patch

import pytest

from backend.alerts import drip, sms_conversation
from backend.voice.text_guard import LEAKAGE_SAFE_FIGURE, NEUTRAL_REPLACEMENT

LEAD = {
    'id': '00000000-0000-0000-0000-000000000051',
    'properties': {'address': '123 Test St', 'city': 'Stockton', 'distress_score': 70},
}


def model_returning(text, stop_reason='end_turn'):
    block = SimpleNamespace(type='text', text=text)
    response = SimpleNamespace(content=[block], stop_reason=stop_reason)
    client = SimpleNamespace(messages=SimpleNamespace(create=lambda **kwargs: response))
    return SimpleNamespace(Anthropic=lambda **kwargs: client)


def composed(text, monkeypatch, history=None, stop_reason='end_turn', lead=None):
    monkeypatch.setenv('SMS_CONVERSATION_ENABLED', '1')
    monkeypatch.setenv('ANTHROPIC_API_KEY', 'test-only')
    monkeypatch.setitem(__import__('sys').modules, 'anthropic', model_returning(text, stop_reason))
    monkeypatch.setattr(sms_conversation, '_history', lambda _: history or [])
    return sms_conversation.compose_reply(lead or LEAD, 'the roof is bad honestly')


class TestTheFlagGoverns:
    def test_off_by_default(self, monkeypatch):
        monkeypatch.delenv('SMS_CONVERSATION_ENABLED', raising=False)
        assert sms_conversation.conversation_enabled() is False

    @pytest.mark.parametrize('value', ['1', 'true', 'TRUE', 'yes', 'on', ' on '])
    def test_recognised_values(self, monkeypatch, value):
        monkeypatch.setenv('SMS_CONVERSATION_ENABLED', value)
        assert sms_conversation.conversation_enabled() is True

    @pytest.mark.parametrize('value', ['', '0', 'false', 'no', 'off', 'maybe'])
    def test_anything_else_is_off(self, monkeypatch, value):
        monkeypatch.setenv('SMS_CONVERSATION_ENABLED', value)
        assert sms_conversation.conversation_enabled() is False

    def test_no_reply_when_disabled(self, monkeypatch):
        monkeypatch.setenv('SMS_CONVERSATION_ENABLED', 'off')
        assert sms_conversation.compose_reply(LEAD, 'hello') is None


class TestAGoodReplyIsSent:
    def test_an_ordinary_reply_passes(self, monkeypatch):
        reply = composed('Oh man, a roof is the one nobody wants. How long has it been leaking?', monkeypatch)
        assert reply == 'Oh man, a roof is the one nobody wants. How long has it been leaking?'

    def test_markup_is_stripped_rather_than_sent(self, monkeypatch):
        assert composed('[WARMLY] **Yeah** that is rough.', monkeypatch) == "Yeah that's rough."

    def test_a_canned_opener_is_removed(self, monkeypatch):
        assert composed('Great! What timeline were you thinking?', monkeypatch) == 'What timeline were you thinking?'


class TestItCannotLeakAFigure:
    @pytest.mark.parametrize('text', [
        'Our max is $240,000 on this one.',
        'The ARV is 415000 so we can go to about 265000.',
        'Our maximum offer we can pay is 240 thousand.',
    ])
    def test_a_disclosed_figure_is_replaced_not_sent(self, monkeypatch, text):
        assert composed(text, monkeypatch) == LEAKAGE_SAFE_FIGURE

    @pytest.mark.parametrize('text', [
        'Your distress score is 84.',
        'The lead score came back high.',
        'I am running on Claude here.',
        'Hey [name] about [address].',
    ])
    def test_internal_leakage_sends_nothing_at_all(self, monkeypatch, text):
        assert composed(text, monkeypatch) is None


class TestOtherGuardsApply:
    def test_fair_housing_is_replaced(self, monkeypatch):
        assert composed('Those people in that kind of area.', monkeypatch) == NEUTRAL_REPLACEMENT

    def test_a_creative_finance_pitch_is_deflected(self, monkeypatch):
        reply = composed('We can do subject to on this one.', monkeypatch)
        assert 'Alanzo' in reply

    def test_a_do_not_pitch_term_is_deflected(self, monkeypatch):
        lead = dict(LEAD)
        lead['intel_packet'] = {'strategy_context': {'do_not_pitch': ['lease option']}}
        reply = composed('A lease option could work here.', monkeypatch, lead=lead)
        assert 'Alanzo' in reply


class TestItFailsClosed:
    def test_a_model_error_sends_nothing(self, monkeypatch):
        monkeypatch.setenv('SMS_CONVERSATION_ENABLED', '1')
        monkeypatch.setenv('ANTHROPIC_API_KEY', 'test-only')

        def boom(**kwargs):
            raise RuntimeError('provider down')

        client = SimpleNamespace(messages=SimpleNamespace(create=boom))
        monkeypatch.setitem(__import__('sys').modules, 'anthropic', SimpleNamespace(Anthropic=lambda **kw: client))
        monkeypatch.setattr(sms_conversation, '_history', lambda _: [])
        assert sms_conversation.compose_reply(LEAD, 'hello there') is None

    def test_a_refusal_sends_nothing(self, monkeypatch):
        assert composed('anything', monkeypatch, stop_reason='refusal') is None

    def test_an_overlong_reply_is_dropped(self, monkeypatch):
        assert composed('word ' * 200, monkeypatch) is None

    def test_an_empty_reply_is_dropped(self, monkeypatch):
        assert composed('   ', monkeypatch) is None

    def test_a_lead_without_an_id_sends_nothing(self, monkeypatch):
        assert composed('fine text here', monkeypatch, lead={'properties': {}}) is None

    @pytest.mark.parametrize('inbound', ['', '   ', None, 12])
    def test_a_malformed_inbound_message_sends_nothing(self, monkeypatch, inbound):
        monkeypatch.setenv('SMS_CONVERSATION_ENABLED', '1')
        assert sms_conversation.compose_reply(LEAD, inbound) is None


class TestTheInboundPathIntegration:
    def route(self, monkeypatch, reply, body='the roof is bad'):
        sent = {}
        monkeypatch.setattr(drip, 'get_lead_by_owner_phone', lambda _: dict(LEAD, drip_day=-1, drip_sequence='seller'))
        monkeypatch.setattr(drip, 'insert_sms', lambda *a, **k: None)
        monkeypatch.setattr(drip, 'pause_lead_drip', lambda *a, **k: None)
        monkeypatch.setattr(drip, 'append_drip_reply', lambda *a, **k: None)
        monkeypatch.setattr(drip, 'send_alert_to_owner', lambda text: sent.setdefault('alert', text))
        monkeypatch.setattr(drip, 'send_drip_sms', lambda **kw: sent.update(kw) or True)
        monkeypatch.setattr(sms_conversation, 'compose_reply', lambda lead, text: reply)
        monkeypatch.setattr(sms_conversation, 'conversation_enabled', lambda: reply is not None)
        with patch('backend.lib.db.pause_lead_email'):
            outcome = drip.handle_inbound_reply('+12095550199', body, 'sid-9')
        return outcome, sent

    def test_a_conversational_reply_is_sent_and_the_owner_is_told(self, monkeypatch):
        outcome, sent = self.route(monkeypatch, 'Oh man. How long has it been leaking?')
        assert outcome == 'conversed'
        assert sent['body'] == 'Oh man. How long has it been leaking?'
        assert 'Sophia answered' in sent['alert']

    def test_without_a_reply_the_old_behaviour_stands(self, monkeypatch):
        outcome, sent = self.route(monkeypatch, None, body='yes interested')
        assert outcome == 'hot_reply'

    def test_a_stop_message_never_reaches_the_model(self, monkeypatch):
        reached = {}
        monkeypatch.setattr(sms_conversation, 'conversation_enabled', lambda: reached.setdefault('asked', True) or True)
        monkeypatch.setattr(drip, 'is_sms_opt_out', lambda body: True)
        monkeypatch.setattr(drip, 'get_lead_by_owner_phone', lambda _: None)
        monkeypatch.setattr(drip, 'mark_lead_opted_out', lambda _: None)
        with patch('backend.lib.db.stage_contact_suppression', return_value=True), \
             patch('backend.lib.db.try_write', return_value=True), \
             patch('backend.lib.db.add_to_dnc'), \
             patch('backend.lib.db.phone_is_do_not_call', return_value=True):
            outcome = drip.handle_inbound_reply('+12095550199', 'STOP', 'sid-10')
        assert outcome == 'opted_out'
        assert reached == {}
