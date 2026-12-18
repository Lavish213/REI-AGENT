import pytest

from backend.voice import approach
from backend.voice.preloader import _build_property_context_str


SENSITIVE = ('foreclosure', 'probate', 'divorce', 'tax delinquent', 'pre-foreclosure')


@pytest.mark.parametrize('distress,cat', [
    ('pre_foreclosure', 'financial'), ('nts_filed', 'financial'), ('tax_delinquent', 'financial'),
    ('tax_lien', 'financial'), ('probate', 'loss'), ('inherited', 'loss'), ('divorce', 'family'),
    ('eviction_filing', 'housing'), ('vacant', 'vacant'), ('absentee_owner', 'landlord'),
    ('fsbo', None), ('', None), (None, None), (5, None),
])
def test_category(distress, cat):
    assert approach.category(distress) == cat


def test_foreclosure_gets_no_numbers_rule_and_tax_does_not():
    assert approach.NO_NUMBERS in approach.approach_lines('nts_filed')
    assert approach.NO_NUMBERS in approach.approach_lines('notice_of_default')
    assert approach.NO_NUMBERS not in approach.approach_lines('tax_delinquent')


def test_sensitive_types_get_never_raise_rule():
    for distress in ('pre_foreclosure', 'probate', 'divorce', 'tax_delinquent', 'eviction_filing'):
        assert approach.NEVER_RAISE in approach.approach_lines(distress)
    assert approach.NEVER_RAISE not in approach.approach_lines('vacant')


@pytest.mark.parametrize('distress', ['pre_foreclosure', 'probate', 'divorce', 'tax_delinquent', 'nts_filed'])
def test_sophia_context_names_no_distress(distress):
    text = _build_property_context_str({'properties': {'address': '1 A St', 'distress_type': distress}})
    assert 'Situation:' not in text and 'Approach:' in text
    guidance = [line for line in text.splitlines() if line.startswith('Approach:')][0].lower()
    assert not any(word in guidance for word in SENSITIVE)


def test_sms_writers_get_approach_not_situation(monkeypatch):
    import sys
    import types
    from backend.alerts import sophia_loop
    sent = {}

    class Messages:
        def create(self, **kw):
            sent.update(kw)
            return types.SimpleNamespace(content=[types.SimpleNamespace(text='Hi there')])

    fake = types.SimpleNamespace(Anthropic=lambda **k: types.SimpleNamespace(messages=Messages()))
    monkeypatch.setitem(sys.modules, 'anthropic', fake)
    monkeypatch.setenv('ANTHROPIC_API_KEY', 'test')
    try:
        sophia_loop._generate_personalized_sms({'owner_name': 'Pat Doe'}, {'distress_type': 'pre_foreclosure', 'address': '1 A St'})
    except Exception:
        pass
    user = sent['messages'][0]['content'] if sent.get('messages') else ''
    assert 'Situation:' not in user and 'Approach:' in user
    assert 'Never mention debts' in sent.get('system', '')
