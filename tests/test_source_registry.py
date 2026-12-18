import os

import pytest

from backend.scout import sources


def test_every_source_has_a_known_status_and_fields():
    for key, source in sources.SOURCES.items():
        assert source['status'] in sources.STATUSES, key
        assert {'name', 'url', 'data', 'uses', 'notes'} <= set(source), key


def test_registry_doc_lists_every_source_with_its_status():
    with open(os.path.join(os.path.dirname(__file__), '..', 'docs', 'SOURCE_REGISTRY.md')) as f:
        doc = f.read()
    for key, source in sources.SOURCES.items():
        row = next(line for line in doc.splitlines() if line.startswith(f'| `{key}` |'))
        assert f"`{source['status']}`" in row


@pytest.mark.parametrize('key,allowed', [('csv_propwire', True), ('sjgov_tax_default', True), ('crmls', False), ('court_probate', False), ('nope', False)])
def test_may_create_leads(key, allowed):
    assert sources.may_create_leads(key) is allowed


def test_may_contact_checks_channel_and_status():
    assert sources.may_contact('csv_propwire', 'text')
    assert not sources.may_contact('sjgov_tax_auction', 'call')
    assert not sources.may_contact('court_probate', 'mail')
    assert not sources.may_contact('crmls', 'mail')

