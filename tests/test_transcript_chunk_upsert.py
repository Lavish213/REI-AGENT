from unittest.mock import MagicMock

from backend.lib import db


def test_retried_save_upserts_on_call_and_sequence(monkeypatch):
    raw = MagicMock()
    monkeypatch.setattr(db, "_get_client", lambda: db.TenantClient(raw))
    chunks = [{"speaker": "seller", "text": "hi", "sequence_order": 0}, {"speaker": "sophia", "text": "hey", "sequence_order": 1}]
    db.insert_transcript_chunks("call", "lead", chunks)
    db.insert_transcript_chunks("call", "lead", chunks)
    calls = raw.table.return_value.upsert.call_args_list
    assert len(calls) == 2 and not raw.table.return_value.insert.called
    rows, = calls[0].args
    assert calls[0].kwargs == {"on_conflict": "call_id,sequence_order"}
    assert [r["sequence_order"] for r in rows] == [0, 1] and all(r["tenant_id"] == db.configured_tenant_id() for r in rows)
