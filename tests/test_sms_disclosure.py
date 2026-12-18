from datetime import datetime, timedelta, timezone
from unittest.mock import patch

import pytest

from backend.alerts import drip


def lead(sequence='seller', day=None, started_days_ago=0):
    started = datetime.now(timezone.utc) - timedelta(days=started_days_ago)
    return {
        'id': '00000000-0000-0000-0000-000000000041',
        'owner_phone': '+12095550188',
        'drip_sequence': sequence,
        'drip_started_at': started.isoformat(),
        'drip_day': day,
        'properties': {'address': '123 Test St', 'city': 'Stockton'},
    }


def sent_body(subject):
    with patch.object(drip, 'send_drip_sms', return_value=True) as send, patch.object(drip, 'update_lead_drip_progress'):
        drip._process_lead(subject)
    assert send.call_count == 1, 'expected exactly one message'
    return send.call_args.kwargs['body']


class TestTheFirstTextDisclosesAutomation:
    @pytest.mark.parametrize('sequence', [
        'seller', 'absentee_owner', 'divorce_probate', 'vacancy', 'buyer', 'investor', 'call_followup',
    ])
    def test_every_english_sequence_discloses_on_first_contact(self, sequence):
        body = sent_body(lead(sequence=sequence))
        assert 'automated assistant' in body.lower()

    def test_the_spanish_sequence_discloses_in_spanish(self):
        body = sent_body(lead(sequence='seller_es'))
        assert 'automatizada' in body.lower()
        assert 'automated assistant' not in body.lower()

    def test_the_first_text_still_carries_the_stop_notice(self):
        body = sent_body(lead())
        assert 'reply stop' in body.lower()

    def test_disclosure_comes_before_the_stop_notice(self):
        body = sent_body(lead()).lower()
        assert body.index('automated assistant') < body.index('reply stop')


class TestItIsNotRepeated:
    def test_a_later_message_does_not_disclose_again(self):
        body = sent_body(lead(day=0, started_days_ago=4))
        assert 'automated assistant' not in body.lower()

    def test_a_later_message_does_not_repeat_the_stop_notice(self):
        body = sent_body(lead(day=0, started_days_ago=4))
        assert 'reply stop' not in body.lower()

    def test_a_template_that_already_says_automated_is_not_doubled(self, monkeypatch):
        monkeypatch.setitem(
            drip.SEQUENCES, 'seller',
            [(0, 'Hey {first_name}, Sophia here, an automated assistant with SJ House Buyers.')],
        )
        body = sent_body(lead())
        assert body.lower().count('automated assistant') == 1


class TestNothingIsSentWithoutTheBasics:
    def test_no_phone_sends_nothing(self):
        subject = lead()
        subject['owner_phone'] = None
        with patch.object(drip, 'send_drip_sms') as send:
            drip._process_lead(subject)
        send.assert_not_called()

    def test_no_start_date_sends_nothing(self):
        subject = lead()
        subject['drip_started_at'] = None
        with patch.object(drip, 'send_drip_sms') as send:
            drip._process_lead(subject)
        send.assert_not_called()


class TestLanguageIsChosenPrecisely:
    @pytest.mark.parametrize('sequence', ['investor', 'seller', 'buyer', 'vacancy', 'absentee_owner', 'divorce_probate'])
    def test_a_sequence_name_merely_containing_es_is_not_spanish(self, sequence):
        body = sent_body(lead(sequence=sequence))
        assert 'automatizada' not in body.lower()

    def test_only_the_es_suffix_selects_spanish(self):
        assert sent_body(lead(sequence='seller_es')).lower().count('automatizada') == 1

    @pytest.mark.parametrize('sequence,spanish', [
        ('investor', False), ('seller_es', True), ('seller', False), ('buyer', False),
    ])
    def test_the_reply_path_picks_the_same_language(self, sequence, spanish):
        captured = {}
        subject = {'id': 'l1', 'drip_day': -1, 'drip_sequence': sequence, 'properties': {'address': '123 Test St', 'distress_score': 50}}
        with patch.object(drip, 'get_lead_by_owner_phone', return_value=subject), \
             patch.object(drip, 'insert_sms'), patch.object(drip, 'pause_lead_drip'), \
             patch.object(drip, 'append_drip_reply'), patch.object(drip, 'send_alert_to_owner'), \
             patch.object(drip, 'send_drip_sms', side_effect=lambda **kw: captured.update(kw) or True), \
             patch('backend.lib.db.pause_lead_email'):
            drip.handle_inbound_reply('+12095550188', 'yes I want to sell', 'sid-1')
        body = captured.get('body', '')
        assert ('Sophia' in body) is True
        assert ('Compramos as-is' in body) is spanish


class TestMoneyIsRenderedInDollarsNotCents:
    def captured_prompt(self, monkeypatch, lead, prop=None):
        import sys, types
        captured = {}

        class Msgs:
            @staticmethod
            def create(**kw):
                captured.update(kw)
                raise RuntimeError('prompt captured')

        monkeypatch.setenv('ANTHROPIC_API_KEY', 'test-only')
        monkeypatch.setitem(sys.modules, 'anthropic', types.SimpleNamespace(Anthropic=lambda **kw: types.SimpleNamespace(messages=Msgs)))
        drip._personalize_sms('Hey {first_name}', lead, prop or {'address': '123 Test St', 'city': 'Stockton'})
        return captured['messages'][0]['content']

    def test_a_cents_price_floor_is_shown_as_dollars(self, monkeypatch):
        prompt = self.captured_prompt(monkeypatch, {'id': 'l1', 'price_floor': 31000000})
        assert 'Price mentioned: $310,000' in prompt
        assert '$31,000,000' not in prompt

    @pytest.mark.parametrize('cents,dollars', [
        (31000000, '$310,000'), (9500000, '$95,000'), (100, '$1'), (12345678, '$123,456'),
    ])
    def test_the_conversion_holds_across_values(self, monkeypatch, cents, dollars):
        prompt = self.captured_prompt(monkeypatch, {'id': 'l1', 'price_floor': cents})
        assert 'Price mentioned: ' + dollars in prompt

    def test_the_owner_loop_also_converts(self, monkeypatch):
        import sys, types
        from backend.alerts import sophia_loop
        captured = {}

        class Msgs:
            @staticmethod
            def create(**kw):
                captured.update(kw)
                raise RuntimeError('prompt captured')

        monkeypatch.setenv('ANTHROPIC_API_KEY', 'test-only')
        monkeypatch.setitem(sys.modules, 'anthropic', types.SimpleNamespace(Anthropic=lambda **kw: types.SimpleNamespace(messages=Msgs)))
        source = open('backend/alerts/sophia_loop.py').read()
        assert 'int(price_floor) // 100' in source
        assert 'f"Price they mentioned: ${int(price_floor):,}"' not in source
