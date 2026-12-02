import pytest

from backend.lib import db

TENANT = '00000000-0000-0000-0000-000000000001'
LEAD = '00000000-0000-0000-0000-000000000031'
EMAIL = 'seller@example.invalid'
PHONE = '+12095550147'


@pytest.fixture
def channel(tmp_path, monkeypatch):
    monkeypatch.setenv('TENANT_ID', TENANT)
    monkeypatch.setenv('CONTACT_SUPPRESSION_PATH', str(tmp_path / 'contact.sqlite3'))
    monkeypatch.setenv('WORKFLOW_JOURNAL_PATH', str(tmp_path / 'workflow.sqlite3'))
    monkeypatch.setenv('COMMUNICATION_JOURNAL_PATH', str(tmp_path / 'messages.sqlite3'))
    state = {'lead': {'tenant_id': TENANT, 'owner_email': EMAIL, 'owner_phone': PHONE}, 'opted_out': [], 'dnc': []}
    monkeypatch.setattr(db, 'get_lead_with_property', lambda _: state['lead'])
    monkeypatch.setattr(db, 'mark_lead_opted_out', lambda lead_id: state['opted_out'].append(lead_id))
    monkeypatch.setattr(db, 'add_to_dnc', lambda tenant, phone, reason='seller_request': state['dnc'].append((phone, reason)))
    state['token'] = db.register_email_thread(LEAD, EMAIL)
    return state


class TestAnEmailStopReachesTheOtherChannels:
    def test_the_phone_is_suppressed(self, channel):
        result = db.suppress_lead_from_email_stop(channel['token'])
        assert result['phone_suppressed'] is True
        assert db.local_phone_suppressed(PHONE) is True

    def test_the_number_is_added_to_do_not_call(self, channel):
        db.suppress_lead_from_email_stop(channel['token'])
        assert channel['dnc'] == [(PHONE, 'email_stop')]

    def test_the_lead_is_marked_opted_out(self, channel):
        db.suppress_lead_from_email_stop(channel['token'])
        assert channel['opted_out'] == [LEAD]

    def test_the_suppression_records_the_channel_it_came_from(self, channel):
        db.suppress_lead_from_email_stop(channel['token'])
        connection = db._suppression_journal()
        try:
            row = connection.execute('SELECT method,lead_id FROM contact_suppression LIMIT 1').fetchone()
        finally:
            connection.close()
        assert row['method'] == 'email_stop'
        assert row['lead_id'] == LEAD

    def test_it_is_idempotent(self, channel):
        db.suppress_lead_from_email_stop(channel['token'])
        db.suppress_lead_from_email_stop(channel['token'])
        assert db.local_phone_suppressed(PHONE) is True


class TestALeadWithoutAPhoneIsHandled:
    def test_no_phone_does_not_raise(self, channel):
        channel['lead'] = {'tenant_id': TENANT, 'owner_email': EMAIL}
        result = db.suppress_lead_from_email_stop(channel['token'])
        assert result['phone_suppressed'] is False

    def test_the_lead_is_still_marked_opted_out(self, channel):
        channel['lead'] = {'tenant_id': TENANT, 'owner_email': EMAIL, 'owner_phone': '  '}
        db.suppress_lead_from_email_stop(channel['token'])
        assert channel['opted_out'] == [LEAD]


class TestItRefusesAnUnboundToken:
    def test_an_unknown_token_raises(self, channel):
        with pytest.raises(ValueError):
            db.suppress_lead_from_email_stop('0' * 48)

    @pytest.mark.parametrize('bad', ['', 'x' * 49, None, 12, []])
    def test_a_malformed_token_raises(self, channel, bad):
        with pytest.raises(ValueError):
            db.suppress_lead_from_email_stop(bad)


class TestItFailsClosed:
    def test_an_unacknowledged_suppression_raises(self, channel, monkeypatch):
        monkeypatch.setattr(db, 'stage_contact_suppression', lambda *args, **kwargs: False)
        monkeypatch.setattr(db, 'phone_is_do_not_call', lambda phone: False)
        with pytest.raises(RuntimeError):
            db.suppress_lead_from_email_stop(channel['token'])

    def test_it_accepts_an_already_suppressed_number(self, channel, monkeypatch):
        monkeypatch.setattr(db, 'stage_contact_suppression', lambda *args, **kwargs: False)
        monkeypatch.setattr(db, 'phone_is_do_not_call', lambda phone: True)
        assert db.suppress_lead_from_email_stop(channel['token'])['phone_suppressed'] is True


class TestTheInboundPathCallsIt:
    def test_a_stop_reply_suppresses_the_other_channels(self, channel, monkeypatch):
        from backend.alerts import inbound_email
        seen = {}
        monkeypatch.setattr(db, 'stage_inbound_email', lambda payload: {'receipt_id': 'r', 'duplicate': False, 'state': 'pending'})
        monkeypatch.setattr(db, 'suppress_email_address', lambda email: seen.setdefault('email', email))
        monkeypatch.setattr(db, 'recover_inbound_email', lambda *a, **k: None)
        monkeypatch.setattr(db, 'suppress_lead_from_email_stop', lambda token: seen.setdefault('token', token))
        inbound_email.accept_reply({
            'event_id': 'e1', 'thread_token': channel['token'], 'sender': EMAIL,
            'sender_verified': True, 'text': 'STOP',
        })
        assert seen['email'] == EMAIL
        assert seen['token'] == channel['token']

    def test_an_ordinary_reply_does_not_suppress(self, channel, monkeypatch):
        from backend.alerts import inbound_email
        seen = {}
        monkeypatch.setattr(db, 'stage_inbound_email', lambda payload: {'receipt_id': 'r', 'duplicate': False, 'state': 'pending'})
        monkeypatch.setattr(db, 'suppress_email_address', lambda email: seen.setdefault('email', email))
        monkeypatch.setattr(db, 'recover_inbound_email', lambda *a, **k: None)
        monkeypatch.setattr(db, 'suppress_lead_from_email_stop', lambda token: seen.setdefault('token', token))
        inbound_email.accept_reply({
            'event_id': 'e2', 'thread_token': channel['token'], 'sender': EMAIL,
            'sender_verified': True, 'text': 'what would you offer',
        })
        assert seen == {}
