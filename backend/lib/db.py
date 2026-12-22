import os
from contextlib import contextmanager
from datetime import datetime, timedelta, timezone
import re

from loguru import logger
from backend.lib.log_safety import pii_ref
from supabase import create_client, Client, ClientOptions

TABLES = frozenset({'leads', 'properties', 'calls', 'contacts', 'comps', 'offers', 'sms_messages', 'email_sends', 'email_events', 'followups', 'campaigns', 'deal_blast_sends', 'phone_pool_health', 'dnc_list', 'cash_buyers', 'intel_packets', 'packet_events', 'decision_records', 'bob_feedback_events', 'transcript_chunks', 'call_events', 'approval_requests', 'operator_queries', 'tool_gate_log', 'workflows', 'traces', 'eval_runs', 'latency_benchmarks', 'compliance_log', 'suppression_events', 'source_candidates', 'email_suppressions', 'email_reply_events', 'provider_delivery_messages', 'provider_delivery_events'})

_OUTBOUND_QUEUE_LIMIT_DEFAULT = 500


def _outbound_queue_limit() -> int:
    raw = os.environ.get("OUTBOUND_QUEUE_LIMIT", "").strip()
    if not raw:
        return _OUTBOUND_QUEUE_LIMIT_DEFAULT
    try:
        parsed = int(raw)
    except ValueError:
        logger.warning("outbound_queue_limit_invalid using_default={}", _OUTBOUND_QUEUE_LIMIT_DEFAULT)
        return _OUTBOUND_QUEUE_LIMIT_DEFAULT
    if parsed < 1:
        logger.warning("outbound_queue_limit_out_of_range using_default={}", _OUTBOUND_QUEUE_LIMIT_DEFAULT)
        return _OUTBOUND_QUEUE_LIMIT_DEFAULT
    return parsed


_OUTBOUND_QUEUE_LIMIT = _outbound_queue_limit()


class ScopedQuery:
    def __init__(self, raw, table, tenant):
        self.raw = raw
        self.name = table
        self.tenant = tenant
        self.query = raw.table(table)
        self.hydrate = False
        self.operation = None

    def __getattr__(self, name):
        if name == 'not_':
            self.query = self.query.not_
            return self
        def chain(*args, **kwargs):
            if name == 'eq' and args and args[0] == 'tenant_id' and args[1] != self.tenant:
                raise ValueError('Tenant query mismatch')
            if name == 'select':
                self.operation = 'select'
                columns = args[0] if args else '*'
                if 'properties!properties_lead_id_fkey' in columns:
                    self.hydrate = True
                    columns = re.sub(r',?\s*properties!properties_lead_id_fkey\([^)]*\)', '', columns).strip(', ') or '*'
                    if columns != '*':
                        columns += ',property_id,tenant_id'
                    args = (columns,) + args[1:]
            if name in {'insert', 'upsert'}:
                self.operation = name
                rows = args[0] if isinstance(args[0], list) else [args[0]]
                payload = []
                for row in rows:
                    if row.get('tenant_id', self.tenant) != self.tenant:
                        raise ValueError('Tenant write mismatch')
                    payload.append({**row, 'tenant_id': self.tenant})
                args = (payload if isinstance(args[0], list) else payload[0],) + args[1:]
            if name in {'update', 'delete'}:
                self.operation = name
                if name == 'update' and isinstance(args[0], dict) and args[0].get('tenant_id', self.tenant) != self.tenant:
                    raise ValueError('Tenant update mismatch')
            self.query = getattr(self.query, name)(*args, **kwargs)
            if name in {'select', 'update', 'delete'}:
                self.query = self.query.eq('tenant_id', self.tenant)
            return self
        return chain

    def execute(self):
        response = self.query.execute()
        if self.operation in {'update', 'delete'} and not response.data:
            raise RuntimeError('Scoped mutation persistence was not confirmed')
        if self.hydrate:
            rows = response.data or []
            identities = sorted({row['property_id'] for row in rows if row.get('property_id')})
            properties = []
            for start in range(0, len(identities), 200):
                properties.extend(self.raw.table('properties').select('*').eq('tenant_id', self.tenant).in_('id', identities[start:start+200]).execute().data or [])
            by_id = {row['id']: row for row in properties}
            for row in rows:
                row['properties'] = by_id.get(row.get('property_id'), {})
        return response


DEFAULT_TENANT_ID = '00000000-0000-0000-0000-000000000001'
_UUID_PATTERN = re.compile(r'[0-9a-f]{8}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{12}')


class TenantConfigurationError(ValueError):
    pass


def configured_tenant_id() -> str:
    tenant = os.environ.get('TENANT_ID', '').strip() or DEFAULT_TENANT_ID
    if not _UUID_PATTERN.fullmatch(tenant):
        raise TenantConfigurationError('TENANT_ID must be a lowercase canonical UUID')
    return tenant


def is_uuid(value) -> bool:
    return isinstance(value, str) and _UUID_PATTERN.fullmatch(value.strip().lower()) is not None


class TenantClient:
    def __init__(self, raw):
        self.raw = raw

    def table(self, name):
        return ScopedQuery(self.raw, name, configured_tenant_id()) if name in TABLES else self.raw.table(name)

    def __getattr__(self, name):
        return getattr(self.raw, name)


_client: Client | None = None


def _get_client() -> Client:
    global _client
    if _client is None:
        url = os.environ["SUPABASE_URL"]
        key = os.environ["SUPABASE_SERVICE_KEY"]
        _client = create_client(url, key, options=ClientOptions(postgrest_client_timeout=10))
        logger.info("Supabase client initialized")
    return TenantClient(_client)


def get_supabase() -> Client:
    return _get_client()


MIN_PLAUSIBLE_PRICE_CENTS = 1_000_000


def require_price_cents(field: str, value) -> None:
    if value is None or value == 0:
        return
    if isinstance(value, bool) or not isinstance(value, int):
        raise ValueError(f"{field} must be integer cents")
    if value < 0 or value < MIN_PLAUSIBLE_PRICE_CENTS:
        raise ValueError(f"{field} looks like dollars, not cents")


DISTRESS_RANK = (
    "nts_filed", "pre_foreclosure", "notice_of_default", "tax_delinquent", "tax_lien",
    "probate", "inherited", "estate", "divorce", "separation", "code_violation",
    "eviction_filing", "vacant", "failed_listing", "price_reduction", "absentee_owner",
    "free_and_clear", "fsbo",
)
CLEARABLE_PROPERTY_FIELDS = frozenset({"disqualified_reason"})


def _distress_rank(value) -> int:
    if not isinstance(value, str) or not value or value == "unknown":
        return -1
    try:
        return len(DISTRESS_RANK) - DISTRESS_RANK.index(value)
    except ValueError:
        return 0  # a type we haven't ranked still beats unknown


def stronger_distress_type(current, incoming):
    if current is None or _distress_rank(incoming) > _distress_rank(current):
        return incoming
    return current


def _is_blank(value) -> bool:
    return value is None or (isinstance(value, str) and not value.strip())


def get_property_by_apn(apn: str) -> dict | None:
    if not apn:
        return None
    response = _get_client().table("properties").select("*").eq("apn", apn).limit(1).execute()
    return response.data[0] if response.data else None


def merge_with_stored(incoming: dict, stored: dict | None) -> dict:
    if not stored:
        return dict(incoming)
    merged = {k: v for k, v in stored.items() if k not in ("created_at", "updated_at")}
    for key, value in incoming.items():
        if key.startswith("_") or not _is_blank(value) or key in CLEARABLE_PROPERTY_FIELDS:
            merged[key] = value
    if "distress_type" in incoming:
        merged["distress_type"] = stronger_distress_type(stored.get("distress_type"), incoming.get("distress_type"))
    return merged


def get_property_source_labels(property_id: str) -> set[str]:
    if not property_id:
        return set()
    response = _get_client().table("property_sources").select("source_label").eq("property_id", property_id).execute()
    return {row["source_label"] for row in (response.data or []) if row.get("source_label")}


def record_property_source(property_id: str, source_label: str, distress_type: str | None) -> None:
    if not property_id or not source_label:
        return
    _get_client().table("property_sources").upsert({
        "property_id": property_id,
        "source_label": source_label,
        "distress_type": distress_type,
        "last_seen_at": datetime.now(timezone.utc).isoformat(),
    }, on_conflict="property_id,source_label").execute()


def list_delta(stored: dict | None, incoming: dict, known_labels: set[str], label: str | None) -> str:
    if not stored:
        return "new"
    if label and label not in known_labels:
        return "stacked"
    if incoming.get("distress_type") and incoming.get("distress_type") != stored.get("distress_type"):
        return "status_changed"
    new_price, old_price = incoming.get("last_list_price"), stored.get("last_list_price")
    if isinstance(new_price, int) and isinstance(old_price, int) and new_price > 0 and new_price != old_price:
        return "status_changed"
    return "updated"


def upsert_property(data: dict) -> str:
    payload = {
        key: value for key, value in data.items()
        if not key.startswith("_") and (not _is_blank(value) or key in CLEARABLE_PROPERTY_FIELDS)
    }
    if payload.get("apn") and "distress_type" in payload:
        stored = (_get_client().table("properties").select("distress_type").eq("apn", payload["apn"]).limit(1).execute().data or [None])[0]
        if stored:
            payload["distress_type"] = stronger_distress_type(stored.get("distress_type"), payload["distress_type"])
    for field in ("estimated_arv", "mao"):
        require_price_cents(field, payload.get(field))
    if payload.get("deal_viable") is False:
        for field in ("estimated_arv", "mao", "arv_confidence"):
            payload[field] = None
    elif not payload.get("estimated_arv"):
        for field in ("estimated_arv", "mao", "arv_confidence"):
            payload.pop(field, None)
    client = _get_client()
    response = client.table("properties").upsert(payload, on_conflict="apn").execute()
    if not response.data or not response.data[0].get("id"):
        raise RuntimeError("Property was not saved")
    data["id"] = response.data[0]["id"]
    return data["id"]


def get_properties_by_score(min_score: int) -> list[dict]:
    client = _get_client()
    response = (
        client.table("properties")
        .select("*")
        .gte("distress_score", min_score)
        .order("distress_score", desc=True)
        .execute()
    )
    logger.debug("get_properties_by_score min={} count={}", min_score, len(response.data))
    return response.data


def get_new_properties_since(hours: int) -> list[dict]:
    client = _get_client()
    cutoff = (datetime.now(timezone.utc) - timedelta(hours=hours)).isoformat()
    response = (
        client.table("properties")
        .select("*")
        .gte("created_at", cutoff)
        .order("created_at", desc=True)
        .execute()
    )
    logger.debug("get_new_properties_since hours={} count={}", hours, len(response.data))
    return response.data


PROPERTY_SIGNAL_COLUMNS = 'apn,free_and_clear,vacant,absentee_owner,equity_pct,estimated_equity,open_mortgage_balance,last_sale_date,last_sale_amount,ownership_months,years_owned,owner_mailing_state,property_type,land_use,pre_foreclosure,nod_date,nts_date,lien_amount,estimated_arv,arv_confidence'


def get_properties_by_apns(apns: list[str]) -> dict[str, dict]:
    found: dict[str, dict] = {}
    unique = sorted({apn for apn in apns if isinstance(apn, str) and apn})
    for start in range(0, len(unique), 200):
        chunk = unique[start:start + 200]
        rows = _get_client().table('properties').select(PROPERTY_SIGNAL_COLUMNS).in_('apn', chunk).execute().data or []
        for row in rows:
            if row.get('apn'):
                found[row['apn']] = row
    return found


def insert_lead(property_id: str) -> str:
    tenant = os.environ.get('TENANT_ID', '00000000-0000-0000-0000-000000000001')
    result = _get_client().rpc('create_canonical_lead', {'p_tenant_id': tenant, 'p_property_id': property_id}).execute().data
    if not isinstance(result, str) or not result:
        raise RuntimeError('Canonical lead creation was not confirmed')
    return result


def get_lead_by_property(property_id: str) -> dict | None:
    client = _get_client()
    response = (
        client.table("leads")
        .select("*")
        .eq("property_id", property_id)
        .limit(1)
        .execute()
    )
    result = response.data[0] if response.data else None
    logger.debug("get_lead_by_property property_id={} found={}", property_id, result is not None)
    return result


def update_lead_stage(lead_id: str, stage: str) -> None:
    client = _get_client()
    response = client.table("leads").update({"stage": stage, "updated_at": datetime.now(timezone.utc).isoformat()}).eq("id", lead_id).execute()
    if not response.data:
        raise ValueError("Lead stage update was not confirmed")
    logger.info("update_lead_stage lead_id={} stage={}", lead_id, stage)


def insert_call(data: dict) -> str | None:
    client = _get_client()
    call_sid = data.get("signalwire_call_id")
    if call_sid:
        call_id = record_call_lifecycle(data.get("lead_id"), call_sid, data.get("direction"), None)
        fields = {key: value for key, value in data.items() if key not in {"lead_id", "signalwire_call_id", "direction", "created_at", "tenant_id"}}
        if fields:
            client.table("calls").update(fields).eq("id", call_id).execute()
        logger.info("insert_call lead_id={} call_id={} correlated=true", data.get("lead_id"), call_id)
        return call_id
    response = client.table("calls").insert(data).execute()
    call_id = response.data[0]["id"] if response.data else None
    logger.info("insert_call lead_id={} call_id={}", data.get("lead_id"), call_id)
    return call_id


def insert_sms(data: dict) -> None:
    client = _get_client()
    client.table("sms_messages").insert(data).execute()
    logger.debug("insert_sms direction={}", data.get("direction"))


def get_leads_for_followup() -> list[dict]:
    client = _get_client()
    cutoff = (datetime.now(timezone.utc) - timedelta(hours=48)).isoformat()
    response = (
        client.table("leads")
        .select("*, properties!properties_lead_id_fkey(*)")
        .in_("stage", ["new", "contacted"])
        .or_(f"last_contact_at.lte.{cutoff},last_contact_at.is.null")
        .order("distress_score", desc=True)
        .execute()
    )
    logger.debug("get_leads_for_followup count={}", len(response.data))
    return response.data


def get_property_by_id(property_id: str) -> dict | None:
    client = _get_client()
    response = (
        client.table("properties")
        .select("*")
        .eq("id", property_id)
        .limit(1)
        .execute()
    )
    result = response.data[0] if response.data else None
    logger.debug("get_property_by_id id={} found={}", property_id, result is not None)
    return result


def get_property_by_phone(phone: str) -> dict | None:
    client = _get_client()
    response = (
        client.table("contacts")
        .select("*, properties!properties_lead_id_fkey(*)")
        .eq("phone", phone)
        .limit(1)
        .execute()
    )
    result = response.data[0] if response.data else None
    logger.debug("get_property_by_phone contact={} found={}", pii_ref(phone, "phone"), result is not None)
    return result


def insert_contact(data: dict) -> None:
    client = _get_client()
    client.table("contacts").insert(data).execute()
    logger.info("insert_contact property_id={}", data.get("property_id"))


def update_lead_contact_attempt(lead_id: str) -> None:
    client = _get_client()
    client.table("leads").update({
        "contact_attempts": client.table("leads").select("contact_attempts").eq("id", lead_id).execute().data[0]["contact_attempts"] + 1,
        "last_contact_at": datetime.now(timezone.utc).isoformat()
    }).eq("id", lead_id).execute()
    logger.debug("update_lead_contact_attempt lead_id={}", lead_id)


def insert_comp(data: dict) -> None:
    from backend.comps.provenance import license_tier_for

    payload = dict(data)
    payload.setdefault("license_tier", license_tier_for(payload.get("source")))
    client = _get_client()
    client.table("comps").insert(payload).execute()
    logger.debug(
        "insert_comp property_id={} license_tier={}",
        payload.get("subject_property_id"),
        payload.get("license_tier"),
    )


def get_comps_by_property(property_id: str) -> list[dict]:
    client = _get_client()
    response = (
        client.table("comps")
        .select("*")
        .eq("subject_property_id", property_id)
        .order("sold_date", desc=True)
        .execute()
    )
    logger.debug("get_comps_by_property id={} count={}", property_id, len(response.data))
    return response.data


def update_property_arv(property_id: str, arv: int, mao: int, confidence: str, basis: dict | None = None) -> None:
    require_price_cents("arv", arv)
    require_price_cents("mao", mao)
    if type(arv) is not int or type(mao) is not int or not 0 < arv <= 10**14 or not 0 <= mao <= 10**14:
        raise ValueError('Bounded diagnostic integer cents required')
    diagnostic = {'arv_cents': arv, 'screening_mao_cents': mao, 'confidence': str(confidence).lower(), 'method': 'unreviewed_ppsf_diagnostic', 'observed_at': datetime.now(timezone.utc).isoformat(), 'quote_authorized': False, 'offer_authorized': False}
    basis = basis or {}
    if basis.get('arv_basis') in ('renovated', 'median'):
        diagnostic['arv_basis'] = basis['arv_basis']
    for key in ('typical_value', 'renovated_high'):
        value = basis.get(key)
        if type(value) is int and 0 < value <= 10**14:
            diagnostic[f'{key}_cents'] = value
    _get_client().table('properties').update({'valuation_diagnostic': diagnostic}).eq('id', property_id).execute()


def get_active_drip_leads() -> list[dict]:
    client = _get_client()
    response = (
        client.table("leads")
        .select("*, properties!properties_lead_id_fkey(*)")
        .eq("opted_out", False)
        .eq("drip_paused", False)
        .eq("drip_completed", False)
        .execute()
    )
    rows = [r for r in response.data if r.get("drip_started_at")]
    logger.debug("get_active_drip_leads count={}", len(rows))
    return rows


def start_lead_drip(lead_id: str, sequence: str, drip_started_at: str, initial_day: int = 0) -> None:
    client = _get_client()
    client.table("leads").update({
        "drip_sequence": sequence,
        "drip_day": initial_day,
        "drip_started_at": drip_started_at,
        "drip_paused": False,
        "drip_completed": False,
        "opted_out": False,
        "last_sms_at": drip_started_at,
        "email_day": -1,
        "email_paused": False,
        "email_completed": False,
        "last_email_at": drip_started_at,
    }).eq("id", lead_id).execute()
    logger.info("start_lead_drip lead_id={} sequence={}", lead_id, sequence)


def update_lead_drip_progress(lead_id: str, drip_day: int, last_sms_at: str) -> None:
    client = _get_client()
    client.table("leads").update({
        "drip_day": drip_day,
        "last_sms_at": last_sms_at,
    }).eq("id", lead_id).execute()
    logger.debug("update_lead_drip_progress lead_id={} day={}", lead_id, drip_day)


def mark_lead_opted_out(lead_id: str) -> None:
    client = _get_client()
    client.table("leads").update({
        "opted_out": True,
        "drip_paused": True,
    }).eq("id", lead_id).execute()
    logger.info("mark_lead_opted_out lead_id={}", lead_id)


def pause_lead_drip(lead_id: str) -> None:
    client = _get_client()
    client.table("leads").update({"drip_paused": True}).eq("id", lead_id).execute()
    logger.info("pause_lead_drip lead_id={}", lead_id)


def complete_lead_drip(lead_id: str) -> None:
    client = _get_client()
    client.table("leads").update({"drip_completed": True}).eq("id", lead_id).execute()
    logger.info("complete_lead_drip lead_id={}", lead_id)


def append_drip_reply(lead_id: str, reply: dict) -> None:
    client = _get_client()
    current = client.table("leads").select("drip_replies").eq("id", lead_id).execute()
    replies = (current.data[0].get("drip_replies") or []) if current.data else []
    replies.append(reply)
    client.table("leads").update({"drip_replies": replies}).eq("id", lead_id).execute()
    logger.debug("append_drip_reply lead_id={}", lead_id)


def get_lead_by_owner_phone(phone: str) -> dict | None:
    client = _get_client()
    response = (
        client.table("leads")
        .select("*, properties!properties_lead_id_fkey(*)")
        .eq("owner_phone", phone)
        .limit(1)
        .execute()
    )
    result = response.data[0] if response.data else None
    logger.debug("get_lead_by_owner_phone contact={} found={}", pii_ref(phone, "phone"), result is not None)
    return result


def get_leads_for_drip_start(min_score: int) -> list[dict]:
    client = _get_client()
    response = (
        client.table("leads")
        .select("*, properties!properties_lead_id_fkey(*)")
        .eq("opted_out", False)
        .execute()
    )
    return [
        r for r in response.data
        if not r.get("drip_started_at")
        and r.get("owner_phone")
        and (r.get("properties") or {}).get("distress_score", 0) >= min_score
    ]


def get_leads_for_outbound(min_score: int = 50) -> list[dict]:
    client = _get_client()
    cutoff = (datetime.now(timezone.utc) - timedelta(hours=72)).isoformat()
    response = (
        client.table("leads")
        .select("*, properties!properties_lead_id_fkey(*)")
        .eq("opted_out", False)
        .eq("callable", True)
        .eq("dnc_blocked", False)
        .or_(f"last_called_at.lte.{cutoff},last_called_at.is.null")
        .order("priority_callback", desc=True)
        .order("escalated", desc=True)
        .order("composite_score", desc=True)
        .limit(_OUTBOUND_QUEUE_LIMIT)
        .execute()
    )
    results = [
        r for r in response.data
        if (r.get("properties") or {}).get("distress_score", 0) >= min_score
        and (r.get("properties") or {}).get("estimated_arv") is not None
        and (r.get("properties") or {}).get("callable_phones")
    ]
    results.sort(
        key=lambda r: (
            1 if r.get("priority_callback") else 0,
            1 if r.get("escalated") else 0,
            r.get("composite_score") or (r.get("properties") or {}).get("distress_score", 0),
        ),
        reverse=True,
    )
    logger.info(
        "outbound_queue total={} priority_callback={} escalated={}",
        len(results),
        sum(1 for r in results if r.get("priority_callback")),
        sum(1 for r in results if r.get("escalated")),
    )
    return results


def get_lead_with_property(lead_id: str) -> dict | None:
    response = _get_client().table("leads").select("*").eq("id", lead_id).limit(1).execute()
    result = response.data[0] if response.data else None
    if result:
        prop = get_property_by_id(result["property_id"]) if result.get("property_id") else None
        if prop and prop.get("tenant_id") != result.get("tenant_id"):
            raise ValueError("Canonical property tenant mismatch")
        result["properties"] = prop or {}
    logger.debug("get_lead_with_property id={} found={}", lead_id, result is not None)
    return result


def offer_subject(lead_id: str, property_id: str | None = None) -> dict:
    lead = get_lead_with_property(lead_id)
    if not lead:
        raise LookupError("Lead not found")
    tenant = os.environ.get("TENANT_ID", "00000000-0000-0000-0000-000000000001")
    prop = lead.get("properties") or {}
    canonical = lead.get("property_id")
    if lead.get("tenant_id") != tenant or prop.get("tenant_id") != tenant:
        raise ValueError("Offer subject tenant mismatch")
    if not canonical or prop.get("id") != canonical or (property_id is not None and property_id != canonical):
        raise ValueError("Canonical offer property binding required")
    return prop


def update_lead_call_outcome(lead_id: str, outcome: str, call_sid: str, duration: int = 0) -> None:
    if not call_sid:
        raise ValueError("Provider call ID is required")
    _get_client().rpc("record_provider_call_outcome", {
        "p_lead_id": lead_id,
        "p_call_sid": call_sid,
        "p_outcome": outcome,
        "p_duration": max(0, duration),
    }).execute()


def schedule_callback(lead_id: str, callback_at: str) -> None:
    client = _get_client()
    client.table("leads").update({
        "callback_scheduled_at": callback_at,
    }).eq("id", lead_id).execute()
    logger.info("schedule_callback lead_id={} at={}", lead_id, callback_at)


def update_lead_for_disposition(lead_id: str, disposition: str) -> None:
    client = _get_client()
    now = datetime.now(timezone.utc).isoformat()
    if disposition == "HOT":
        client.table("leads").update({
            "priority_callback": True,
            "updated_at": now,
        }).eq("id", lead_id).execute()
    elif disposition == "DEAD":
        client.table("leads").update({
            "opted_out": True,
            "drip_paused": True,
            "updated_at": now,
        }).eq("id", lead_id).execute()
    elif disposition == "COLD":
        current = client.table("leads").select("drip_day").eq("id", lead_id).execute()
        current_day = (current.data[0].get("drip_day") or -1) if current.data else -1
        if current_day < 30:
            client.table("leads").update({
                "drip_day": 30,
                "updated_at": now,
            }).eq("id", lead_id).execute()
    logger.info("update_lead_for_disposition lead_id={} disposition={}", lead_id, disposition)


def update_lead_appointment(lead_id: str, appointment_at: str) -> None:
    client = _get_client()
    client.table("leads").update({
        "appointment_at": appointment_at,
        "updated_at": datetime.now(timezone.utc).isoformat(),
    }).eq("id", lead_id).execute()
    logger.info("update_lead_appointment lead_id={} at={}", lead_id, appointment_at)


def get_pending_appointment_leads() -> list[dict]:
    client = _get_client()
    response = (
        client.table("leads")
        .select("*, properties!properties_lead_id_fkey(*)")
        .eq("stage", "walkthrough_booked")
        .not_.is_("appointment_at", "null")
        .execute()
    )
    appointments = client.table("voice_appointments").select("lead_id,starts_at").eq("status", "confirmed").execute().data or []
    def timestamp(value):
        try:
            parsed = datetime.fromisoformat(value.replace("Z", "+00:00"))
            return parsed.astimezone(timezone.utc) if parsed.tzinfo else None
        except (AttributeError, TypeError, ValueError):
            return None
    confirmed = {(row["lead_id"], timestamp(row["starts_at"])) for row in appointments}
    return [row for row in response.data or [] if timestamp(row.get("appointment_at")) is not None and (row["id"], timestamp(row["appointment_at"])) in confirmed and not row.get("opted_out")]


def update_appt_reminder_flags(lead_id: str, day_before: bool | None = None, morning: bool | None = None, no_show: bool | None = None) -> None:
    client = _get_client()
    data = {}
    if day_before is not None:
        data["appt_day_before_sent"] = day_before
    if morning is not None:
        data["appt_morning_sent"] = morning
    if no_show is not None:
        data["appt_no_show_sent"] = no_show
    if data:
        client.table("leads").update(data).eq("id", lead_id).execute()
        logger.debug("update_appt_reminder_flags lead_id={}", lead_id)


def update_lead_speed_to_lead(lead_id: str, attempts: int, completed: bool = False) -> None:
    client = _get_client()
    client.table("leads").update({
        "speed_to_lead_attempts": attempts,
        "speed_to_lead_completed": completed,
        "updated_at": datetime.now(timezone.utc).isoformat(),
    }).eq("id", lead_id).execute()
    logger.debug("update_lead_speed_to_lead lead_id={} attempts={} completed={}", lead_id, attempts, completed)


def get_calls_for_lead(lead_id: str) -> list[dict]:
    client = _get_client()
    response = (
        client.table("calls")
        .select("*")
        .eq("lead_id", lead_id)
        .order("created_at", desc=True)
        .execute()
    )
    logger.debug("get_calls_for_lead lead_id={} count={}", lead_id, len(response.data))
    return response.data


def get_sms_for_lead(lead_id: str) -> list[dict]:
    client = _get_client()
    response = (
        client.table("sms_messages")
        .select("*")
        .eq("lead_id", lead_id)
        .order("sent_at", desc=True)
        .execute()
    )
    logger.debug("get_sms_for_lead lead_id={} count={}", lead_id, len(response.data))
    return response.data


def update_lead_engagement_scores(
    lead_id: str,
    recency: int,
    intensity: int,
    pattern: int,
    composite: float,
) -> None:
    client = _get_client()
    client.table("leads").update({
        "recency_score": recency,
        "intensity_score": intensity,
        "pattern_score": pattern,
        "composite_score": composite,
        "updated_at": datetime.now(timezone.utc).isoformat(),
    }).eq("id", lead_id).execute()
    logger.debug("update_lead_engagement_scores lead_id={} composite={}", lead_id, composite)


def update_lead_transcript_intel(lead_id: str, intel: dict) -> None:
    client = _get_client()
    data: dict = {"updated_at": datetime.now(timezone.utc).isoformat()}
    field_map = {
        "motivation_level": "motivation_level",
        "price_floor": "price_floor",
        "timeline_urgency": "timeline_urgency",
        "hot_topics": "hot_topics",
        "rapport_openers": "rapport_openers",
        "competitor_mentions": "competitor_mentions",
        "next_best_action": "next_best_action",
        "call_summary": "call_summary",
    }
    for src, dst in field_map.items():
        val = intel.get(src)
        if val is not None:
            data[dst] = val
    client.table("leads").update(data).eq("id", lead_id).execute()
    logger.info("update_lead_transcript_intel lead_id={}", lead_id)


def get_active_email_leads() -> list[dict]:
    client = _get_client()
    response = (
        client.table("leads")
        .select("*, properties!properties_lead_id_fkey(*)")
        .eq("opted_out", False)
        .eq("email_paused", False)
        .eq("email_completed", False)
        .not_.is_("owner_email", "null")
        .execute()
    )
    rows = [r for r in response.data if r.get("owner_email")]
    logger.debug("get_active_email_leads count={}", len(rows))
    return rows


def update_lead_email_progress(lead_id: str, email_day: int, last_email_at: str) -> None:
    client = _get_client()
    client.table("leads").update({
        "email_day": email_day,
        "last_email_at": last_email_at,
    }).eq("id", lead_id).execute()
    logger.debug("update_lead_email_progress lead_id={} day={}", lead_id, email_day)


def pause_lead_email(lead_id: str) -> None:
    client = _get_client()
    client.table("leads").update({"email_paused": True}).eq("id", lead_id).execute()
    logger.info("pause_lead_email lead_id={}", lead_id)


def complete_lead_email(lead_id: str) -> None:
    client = _get_client()
    client.table("leads").update({"email_completed": True}).eq("id", lead_id).execute()
    logger.info("complete_lead_email lead_id={}", lead_id)


def update_call_voicemail_script(lead_id: str, script_num: int) -> None:
    client = _get_client()
    response = (
        client.table("calls")
        .select("id")
        .eq("lead_id", lead_id)
        .order("created_at", desc=True)
        .limit(1)
        .execute()
    )
    if response.data:
        call_id = response.data[0]["id"]
        client.table("calls").update({"voicemail_script": script_num}).eq("id", call_id).execute()
        logger.debug("update_call_voicemail_script lead_id={} script={}", lead_id, script_num)


def mark_callback_from_voicemail(call_sid: str) -> None:
    client = _get_client()
    client.table("calls").update({"callback_from_voicemail": True}).eq(
        "signalwire_call_id", call_sid
    ).execute()
    logger.info("mark_callback_from_voicemail call_sid={}", call_sid)


def start_email_drip_for_lead(lead_id: str, started_at: str) -> None:
    client = _get_client()
    client.table("leads").update({
        "email_day": -1,
        "email_paused": False,
        "email_completed": False,
        "email_started_at": started_at,
    }).eq("id", lead_id).execute()
    logger.info("start_email_drip_for_lead lead_id={}", lead_id)


def update_engagement_score(lead_id: str, event_type: str) -> None:
    client = _get_client()
    response = (
        client.table("leads")
        .select("recency_score,intensity_score,pattern_score,engagement_score,composite_score,last_contact_at,distress_score")
        .eq("id", lead_id)
        .limit(1)
        .execute()
    )
    if not response.data:
        return

    row = response.data[0]
    recency = row.get("recency_score") or 0
    intensity = min(row.get("intensity_score") or 0, 40)
    pattern = min(row.get("pattern_score") or 0, 30)
    distress = row.get("distress_score") or 0

    event_intensity = {
        "sms_reply": 30,
        "call_answered": 20,
        "appointment_booked": 40,
        "callback_received": 40,
        "sms_opened": 5,
        "call_brief": 10,
        "no_contact_30d": 0,
    }
    event_pattern = {
        "sms_reply": 25,
        "call_answered": 15,
        "appointment_booked": 30,
        "callback_received": 30,
        "sms_opened": 0,
        "call_brief": 10,
        "no_contact_30d": 0,
    }

    if event_type == "no_contact_30d":
        recency = 2
    else:
        last_contact = row.get("last_contact_at")
        if last_contact:
            try:
                last_dt = datetime.fromisoformat(last_contact.replace("Z", "+00:00"))
                days = (datetime.now(timezone.utc) - last_dt).days
                if days < 7:
                    recency = 30
                elif days < 30:
                    recency = 20
                elif days < 90:
                    recency = 10
                else:
                    recency = 2
            except Exception:
                pass

    intensity = min(intensity + event_intensity.get(event_type, 0), 40)
    pattern = min(pattern + event_pattern.get(event_type, 0), 30)
    engagement = recency + intensity + pattern
    composite = min(round(distress * 0.5 + engagement * 0.5, 2), 100)

    client.table("leads").update({
        "recency_score": recency,
        "intensity_score": intensity,
        "pattern_score": pattern,
        "engagement_score": engagement,
        "composite_score": composite,
        "updated_at": datetime.now(timezone.utc).isoformat(),
    }).eq("id", lead_id).execute()
    logger.info("update_engagement_score lead_id={} event={} composite={}", lead_id, event_type, composite)


def insert_transcript_chunks(call_id: str, lead_id: str | None, chunks: list[dict]) -> None:
    if not chunks:
        return
    client = _get_client()
    rows = [
        {
            "call_id": call_id,
            "lead_id": lead_id,
            "speaker": c["speaker"],
            "text": c["text"],
            "chunk_type": c.get("chunk_type", "final"),
            "sequence_order": c["sequence_order"],
            "confidence": c.get("confidence"),
        }
        for c in chunks
    ]
    client.table("transcript_chunks").upsert(rows, on_conflict="call_id,sequence_order").execute()
    logger.info("insert_transcript_chunks call_id={} count={}", call_id, len(rows))


def get_transcript_chunks(call_id: str) -> list[dict]:
    client = _get_client()
    response = (
        client.table("transcript_chunks")
        .select("*")
        .eq("call_id", call_id)
        .order("sequence_order")
        .execute()
    )
    logger.debug("get_transcript_chunks call_id={} count={}", call_id, len(response.data))
    return response.data


def reconstruct_transcript_from_chunks(call_id: str) -> str:
    chunks = get_transcript_chunks(call_id)
    if not chunks:
        return ""
    lines = [f"{c['speaker']}: {c['text']}" for c in chunks]
    return "\n".join(lines)


def insert_call_event(
    call_id: str,
    lead_id: str | None,
    event_type: str,
    payload: dict | None = None,
) -> None:
    client = _get_client()
    client.table("call_events").insert({
        "call_id": call_id,
        "lead_id": lead_id,
        "event_type": event_type,
        "payload": payload or {},
    }).execute()
    logger.debug("insert_call_event type={} call_id={}", event_type, call_id)


def update_call_intel(call_id: str, intel: dict) -> None:
    client = _get_client()
    call_fields = {
        "seller_name": "seller_name",
        "property_address": "property_address_mentioned",
        "asking_price": "asking_price",
        "occupancy": "occupancy",
        "property_condition": "property_condition",
        "objections": "objections",
        "next_step": "next_step",
        "followup_priority": "followup_priority",
        "extraction_confidence": "extraction_confidence",
        "motivation_confidence": "motivation_confidence",
        "timeline": "timeline",
        "lead_score": "lead_score",
        "call_summary": "call_summary",
    }
    data: dict = {}
    for src, dst in call_fields.items():
        val = intel.get(src)
        if val is not None:
            data[dst] = val
    if not data:
        return
    client.table("calls").update(data).eq("id", call_id).execute()
    logger.info("update_call_intel call_id={}", call_id)


def update_lead_intel_scores(lead_id: str, scores: dict) -> None:
    client = _get_client()
    data: dict = {"updated_at": datetime.now(timezone.utc).isoformat()}
    for key in ("followup_urgency", "is_hot_lead", "conversation_quality"):
        val = scores.get(key)
        if val is not None:
            data[key] = val
    if len(data) > 1:
        client.table("leads").update(data).eq("id", lead_id).execute()
        logger.info("update_lead_intel_scores lead_id={} hot={}", lead_id, scores.get("is_hot_lead"))


# ââââââââââââââââââââââââââââââââââââââââââââââââââââââââââââââââââ
# Batch D â Workflow + Followup runtime
# ââââââââââââââââââââââââââââââââââââââââââââââââââââââââââââââââââ

def insert_workflow_transition(
    lead_id: str,
    state: str,
    trigger_source: str = "system",
    triggered_by: str | None = None,
    metadata: dict | None = None,
) -> bool:
    """Append workflow transition to audit log, update leads.workflow_state.
    Returns True if the state actually changed."""
    client = _get_client()
    now = datetime.now(timezone.utc).isoformat()

    current = client.table("leads").select("workflow_state").eq("id", lead_id).limit(1).execute()
    previous_state = (current.data[0].get("workflow_state") or "new_lead") if current.data else "new_lead"
    state_changed = previous_state != state

    client.table("workflows").insert({
        "lead_id": lead_id,
        "state": state,
        "previous_state": previous_state,
        "trigger_source": trigger_source,
        "triggered_by": triggered_by,
        "metadata": metadata or {},
    }).execute()

    client.table("leads").update({
        "workflow_state": state,
        "workflow_updated_at": now,
        "updated_at": now,
    }).eq("id", lead_id).execute()

    logger.info(
        "workflow_transition lead_id={} {}â{} source={}",
        lead_id, previous_state, state, trigger_source,
    )
    return state_changed


def get_lead_workflow_history(lead_id: str, limit: int = 20) -> list[dict]:
    client = _get_client()
    response = (
        client.table("workflows")
        .select("*")
        .eq("lead_id", lead_id)
        .order("created_at", desc=True)
        .limit(limit)
        .execute()
    )
    return response.data


def create_followup(
    lead_id: str,
    call_id: str | None = None,
    priority: str = "medium",
    followup_type: str = "call",
    notes: str | None = None,
    scheduled_at: str | None = None,
    created_by: str = "system",
) -> str | None:
    client = _get_client()
    response = client.table("followups").insert({
        "lead_id": lead_id,
        "call_id": call_id,
        "priority": priority,
        "followup_type": followup_type,
        "state": "pending",
        "notes": notes,
        "scheduled_at": scheduled_at,
        "created_by": created_by,
    }).execute()
    followup_id = response.data[0]["id"] if response.data else None
    logger.info("create_followup lead_id={} priority={} id={}", lead_id, priority, followup_id)
    return followup_id


def get_pending_followups(limit: int = 50) -> list[dict]:
    client = _get_client()
    response = (
        client.table("followups")
        .select("*, leads(id, address, workflow_state, is_hot_lead, motivation_level)")
        .eq("state", "pending")
        .order("priority")
        .order("created_at")
        .limit(limit)
        .execute()
    )
    rows = response.data
    priority_rank = {"high": 0, "medium": 1, "low": 2}
    rows.sort(key=lambda r: (priority_rank.get(r.get("priority", "low"), 3), r.get("created_at", "")))
    logger.debug("get_pending_followups count={}", len(rows))
    return rows


def complete_followup(followup_id: str) -> None:
    client = _get_client()
    client.table("followups").update({
        "state": "completed",
        "completed_at": datetime.now(timezone.utc).isoformat(),
    }).eq("id", followup_id).execute()
    logger.info("complete_followup id={}", followup_id)


def cancel_followup(followup_id: str) -> None:
    client = _get_client()
    client.table("followups").update({"state": "cancelled"}).eq("id", followup_id).execute()
    logger.info("cancel_followup id={}", followup_id)


def get_hot_leads_queue(limit: int = 25) -> list[dict]:
    client = _get_client()
    response = (
        client.table("leads")
        .select("id, workflow_state, stage, motivation_level, timeline_urgency, followup_urgency, call_summary, is_hot_lead, properties(address, distress_score, estimated_arv, mao)")
        .eq("is_hot_lead", True)
        .neq("workflow_state", "dead_lead")
        .neq("stage", "dead")
        .order("followup_urgency", desc=True)
        .limit(limit)
        .execute()
    )
    logger.debug("get_hot_leads_queue count={}", len(response.data))
    return response.data


def get_appointment_queue(limit: int = 25) -> list[dict]:
    client = _get_client()
    response = (
        client.table("leads")
        .select("id, appointment_at, workflow_state, stage, appt_day_before_sent, appt_morning_sent, appt_no_show_sent, properties(address)")
        .in_("stage", ["walkthrough_booked"])
        .not_.is_("appointment_at", "null")
        .order("appointment_at")
        .limit(limit)
        .execute()
    )
    logger.debug("get_appointment_queue count={}", len(response.data))
    return response.data


def get_workflow_activity(limit: int = 50) -> list[dict]:
    client = _get_client()
    response = (
        client.table("call_events")
        .select("id, event_type, payload, created_at, lead_id, call_id")
        .order("created_at", desc=True)
        .limit(limit)
        .execute()
    )
    logger.debug("get_workflow_activity count={}", len(response.data))
    return response.data


def get_pipeline_by_workflow_state() -> dict:
    client = _get_client()
    states = [
        "new_lead", "active_contact", "followup_required",
        "appointment_pending", "appointment_confirmed",
        "negotiation", "under_review", "dead_lead", "closed",
    ]
    result = {}
    for state in states:
        resp = (
            client.table("leads")
            .select("id", count="exact")
            .eq("workflow_state", state)
            .execute()
        )
        result[state] = resp.count or 0
    return result


def escalate_lead(lead_id: str, notes: str | None = None) -> None:
    client = _get_client()
    data: dict = {
        "escalated": True,
        "priority_callback": True,
        "updated_at": datetime.now(timezone.utc).isoformat(),
    }
    if notes:
        data["operator_notes"] = notes
    client.table("leads").update(data).eq("id", lead_id).execute()
    logger.info("escalate_lead lead_id={}", lead_id)


def update_operator_notes(lead_id: str, notes: str) -> None:
    client = _get_client()
    client.table("leads").update({
        "operator_notes": notes,
        "updated_at": datetime.now(timezone.utc).isoformat(),
    }).eq("id", lead_id).execute()
    logger.info("update_operator_notes lead_id={}", lead_id)


# ââââââââââââââââââââââââââââââââââââââââââââââââââââââââââââââââââ
# Batch E â Offers + Walkthroughs + Analytics
# ââââââââââââââââââââââââââââââââââââââââââââââââââââââââââââââââââ

def create_offer(
    lead_id: str,
    arv_used: int | None,
    repair_estimate: int = 2500000,
    offer_amount: int | None = None,
    property_id: str | None = None,
    notes: str | None = None,
    created_by: str = "operator",
) -> str | None:
    for value in (arv_used, repair_estimate, offer_amount):
        if value is not None and (type(value) is not int or not 0 <= value <= 10**14):
            raise ValueError("Offer money must be bounded nonnegative integer cents")
    if repair_estimate is None or arv_used == 0:
        raise ValueError("Repair budget and positive valuation required")
    client = _get_client()
    now = datetime.now(timezone.utc).isoformat()
    mao_calculated = None if arv_used is None else max(0, arv_used * 70 // 100 - repair_estimate)

    response = client.table("offers").insert({
        "lead_id": lead_id,
        "property_id": property_id,
        "arv_used": arv_used,
        "repair_estimate": repair_estimate,
        "mao_calculated": mao_calculated,
        "offer_amount": offer_amount if offer_amount is not None else mao_calculated,
        "offer_status": "draft",
        "notes": notes,
        "created_by": created_by,
        "created_at": now,
        "updated_at": now,
    }).execute()
    offer_id = response.data[0]["id"] if response.data else None
    logger.info("create_offer lead_id={} mao={} id={}", lead_id, mao_calculated, offer_id)
    return offer_id


def get_offer_by_id(offer_id: str) -> dict | None:
    client = _get_client()
    response = (
        client.table("offers")
        .select("*")
        .eq("id", offer_id)
        .limit(1)
        .execute()
    )
    return response.data[0] if response.data else None


def get_offers_for_lead(lead_id: str) -> list[dict]:
    client = _get_client()
    response = (
        client.table("offers")
        .select("*")
        .eq("lead_id", lead_id)
        .order("created_at", desc=True)
        .execute()
    )
    logger.debug("get_offers_for_lead lead_id={} count={}", lead_id, len(response.data))
    return response.data


def update_offer_status(offer_id: str, status: str, notes: str | None = None) -> None:
    if status not in {"draft", "sent", "countered", "accepted", "rejected", "expired"}:
        raise ValueError("Invalid offer status")
    client = _get_client()
    data: dict = {
        "offer_status": status,
        "updated_at": datetime.now(timezone.utc).isoformat(),
    }
    if notes is not None:
        data["notes"] = notes
    response = client.table("offers").update(data).eq("id", offer_id).execute()
    if not isinstance(response.data, list) or len(response.data) != 1 or response.data[0].get("id") != offer_id or response.data[0].get("offer_status") != status:
        raise RuntimeError("Offer status persistence was not confirmed")
    logger.info("update_offer_status id={} status={}", offer_id, status)


def update_walkthrough_state(
    lead_id: str,
    state: str,
    notes: str | None = None,
    completed_at: str | None = None,
) -> None:
    client = _get_client()
    data: dict = {
        "walkthrough_state": state,
        "updated_at": datetime.now(timezone.utc).isoformat(),
    }
    if notes is not None:
        data["walkthrough_notes"] = notes
    if completed_at is not None:
        data["walkthrough_completed_at"] = completed_at
    elif state == "completed" and completed_at is None:
        data["walkthrough_completed_at"] = datetime.now(timezone.utc).isoformat()
    client.table("leads").update(data).eq("id", lead_id).execute()
    logger.info("update_walkthrough_state lead_id={} state={}", lead_id, state)


def get_workflow_analytics() -> dict:
    """Comprehensive analytics snapshot for the analytics dashboard."""
    client = _get_client()
    now = datetime.now(timezone.utc)

    # Pipeline by workflow state
    workflow_states = [
        "new_lead", "active_contact", "followup_required",
        "appointment_pending", "appointment_confirmed",
        "negotiation", "under_review", "dead_lead", "closed",
    ]
    workflow_pipeline: dict[str, int] = {}
    for state in workflow_states:
        r = client.table("leads").select("id", count="exact").eq("workflow_state", state).execute()
        workflow_pipeline[state] = r.count or 0

    # Stage pipeline (legacy)
    stages = ["new", "contacted", "offer_made", "walkthrough_booked", "under_contract", "closed", "dead"]
    stage_pipeline: dict[str, int] = {}
    for stage in stages:
        r = client.table("leads").select("id", count="exact").eq("stage", stage).execute()
        stage_pipeline[stage] = r.count or 0

    # Disposition breakdown from calls (last 30 days)
    cutoff_30d = (now - timedelta(days=30)).isoformat()
    calls_resp = (
        client.table("calls")
        .select("call_disposition")
        .gte("created_at", cutoff_30d)
        .execute()
    )
    disposition_counts: dict[str, int] = {"HOT": 0, "WARM": 0, "COLD": 0, "DEAD": 0, "unknown": 0}
    for call in (calls_resp.data or []):
        d = (call.get("call_disposition") or "unknown").upper()
        if d not in disposition_counts:
            d = "unknown"
        disposition_counts[d] += 1

    # Hot leads
    hot_resp = (
        client.table("leads")
        .select("id", count="exact")
        .eq("is_hot_lead", True)
        .neq("workflow_state", "dead_lead")
        .execute()
    )
    hot_count = hot_resp.count or 0

    # Followup queue by priority
    followup_resp = client.table("followups").select("priority").eq("state", "pending").execute()
    followup_by_priority: dict[str, int] = {"high": 0, "medium": 0, "low": 0}
    for f in (followup_resp.data or []):
        p = f.get("priority", "low")
        followup_by_priority[p] = followup_by_priority.get(p, 0) + 1

    # Calls this week
    cutoff_7d = (now - timedelta(days=7)).isoformat()
    calls_week_resp = (
        client.table("calls")
        .select("id", count="exact")
        .gte("created_at", cutoff_7d)
        .execute()
    )
    calls_this_week = calls_week_resp.count or 0

    # Offer pipeline
    offer_resp = client.table("offers").select("offer_status, offer_amount").execute()
    offer_by_status: dict[str, int] = {}
    offer_pipeline_value = 0
    for o in (offer_resp.data or []):
        s = o.get("offer_status", "draft")
        offer_by_status[s] = offer_by_status.get(s, 0) + 1
        if s in ("sent", "countered", "accepted"):
            offer_pipeline_value += o.get("offer_amount") or 0

    # Conversion: active â appointment
    active = sum(workflow_pipeline.get(s, 0) for s in ("active_contact", "followup_required"))
    appt = workflow_pipeline.get("appointment_pending", 0) + workflow_pipeline.get("appointment_confirmed", 0)
    conversion_rate = round(appt / max(1, active + appt) * 100, 1)

    total_active = sum(
        v for k, v in workflow_pipeline.items()
        if k not in ("dead_lead", "closed")
    )

    return {
        "workflow_pipeline": workflow_pipeline,
        "stage_pipeline": stage_pipeline,
        "disposition_30d": disposition_counts,
        "hot_leads": hot_count,
        "followup_queue": followup_by_priority,
        "calls_this_week": calls_this_week,
        "offer_pipeline": offer_by_status,
        "offer_pipeline_value_cents": offer_pipeline_value,
        "active_leads": total_active,
        "conversion_rate_pct": conversion_rate,
        "total_closed": workflow_pipeline.get("closed", 0),
    }

import hashlib as _hashlib


def _idem_key(*parts) -> str:
    return _hashlib.sha256("|".join(str(p) for p in parts).encode()).hexdigest()[:32]


def load_intel_packet(lead_id: str) -> dict | None:
    client = _get_client()
    try:
        resp = client.table("intel_packets").select("*").eq("lead_id", lead_id).limit(1).execute()
        return resp.data[0] if resp.data else None
    except Exception as e:
        logger.warning("load_intel_packet failed lead_id={} error={}", lead_id, str(e))
        return None


def save_intel_packet(packet: dict) -> None:
    from datetime import datetime, timezone
    client = _get_client()
    lead_id = packet.get("lead_id")
    if not lead_id:
        return
    packet["updated_at"] = datetime.now(timezone.utc).isoformat()
    existing = load_intel_packet(lead_id)
    if existing:
        packet["packet_version"] = (existing.get("packet_version") or 1) + 1
        client.table("intel_packets").update(packet).eq("lead_id", lead_id).execute()
    else:
        client.table("intel_packets").insert(packet).execute()


def write_packet_event(lead_id, call_sid, event_type, before_state=None, after_state=None, changed_fields=None, triggered_by="system"):
    client = _get_client()
    ikey = _idem_key(lead_id, call_sid or "", event_type, str(changed_fields))
    try:
        client.table("packet_events").insert({
            "lead_id": lead_id,
            "call_sid": call_sid,
            "idempotency_key": ikey,
            "event_type": event_type,
            "before_state": before_state,
            "after_state": after_state,
            "changed_fields": changed_fields or [],
            "triggered_by": triggered_by,
        }).execute()
    except Exception as e:
        if "duplicate" not in str(e).lower() and "unique" not in str(e).lower():
            logger.warning("write_packet_event failed error={}", str(e))


def write_tool_gate_log(lead_id, call_sid, tool_name, permission_level, gate_result, gate_reason="", packet_version=0):
    client = _get_client()
    ikey = _idem_key(lead_id or "", call_sid or "", tool_name, gate_result, gate_reason)
    try:
        client.table("tool_gate_log").insert({
            "lead_id": lead_id,
            "call_sid": call_sid,
            "idempotency_key": ikey,
            "tool_name": tool_name,
            "permission_level": permission_level,
            "gate_result": gate_result,
            "gate_reason": gate_reason,
            "packet_version": packet_version,
        }).execute()
    except Exception as e:
        if "duplicate" not in str(e).lower() and "unique" not in str(e).lower():
            logger.warning("write_tool_gate_log failed error={}", str(e))


def create_approval_request(lead_id, call_sid, approval_type, requested_action, risk_reason="", context_snapshot=None, expires_minutes=2, priority="high") -> str:
    from datetime import datetime, timezone, timedelta
    client = _get_client()
    if approval_type == "price_review":
        tenant = os.environ.get('TENANT_ID', '00000000-0000-0000-0000-000000000001')
        if type(expires_minutes) is not int or not 1 <= expires_minutes <= 30:
            raise ValueError('Bounded price review expiry required')
        identity = client.rpc('request_source_price_review', {'p_tenant': tenant, 'p_lead': lead_id, 'p_call': call_sid, 'p_action': requested_action, 'p_reason': risk_reason, 'p_context': context_snapshot or {}, 'p_minutes': expires_minutes}).execute().data
        if not isinstance(identity, str) or not re.fullmatch('[0-9a-fA-F-]{32,36}', identity):
            raise RuntimeError('Price review creation persistence not confirmed')
        return identity
    ikey = _idem_key(lead_id, call_sid or "", approval_type, requested_action)
    expires_at = (datetime.now(timezone.utc) + timedelta(minutes=expires_minutes)).isoformat()
    try:
        response = client.table("approval_requests").insert({
            "id": ikey,
            "lead_id": lead_id,
            "call_sid": call_sid,
            "idempotency_key": ikey,
            "approval_type": approval_type,
            "requested_action": requested_action,
            "risk_reason": risk_reason,
            "context_snapshot": context_snapshot or {},
            "expires_at": expires_at,
            "priority": priority,
            "expires_reason": "call_timeout",
        }).execute()
        if not response.data:
            raise RuntimeError("Approval request persistence was not confirmed")
    except Exception as e:
        if "duplicate" not in str(e).lower() and "unique" not in str(e).lower():
            logger.warning("create_approval_request failed error={}", str(e))
            raise
        response = client.table("approval_requests").select("id").eq("id", ikey).eq("status", "pending").gt("expires_at", datetime.now(timezone.utc).isoformat()).execute()
        if not response.data:
            raise ValueError("No current pending approval request exists") from e
    return ikey


def get_pending_approval(lead_id: str, call_sid: str) -> dict | None:
    from datetime import datetime, timezone
    client = _get_client()
    now = datetime.now(timezone.utc).isoformat()
    try:
        resp = (
            client.table("approval_requests")
            .select("*")
            .eq("lead_id", lead_id)
            .eq("call_sid", call_sid)
            .eq("status", "pending")
            .gt("expires_at", now)
            .order("created_at", desc=True)
            .limit(1)
            .execute()
        )
        return resp.data[0] if resp.data else None
    except Exception as e:
        logger.warning("get_pending_approval failed error={}", str(e))
        return None


def resolve_approval_request(approval_id, approved_by, status, answer="", pricing=None):
    from datetime import datetime, timezone
    if status not in {"approved", "rejected"}:
        raise ValueError("An explicit approved or rejected decision is required")
    now = datetime.now(timezone.utc).isoformat()
    current = _get_client().table('approval_requests').select('*').eq('id', approval_id).eq('status', 'pending').gt('expires_at', now).limit(1).execute().data or []
    if len(current) != 1:
        raise ValueError('Approval is missing, expired, or already resolved')
    context = dict(current[0].get('context_snapshot') or {})
    context['answer'] = answer
    if pricing is not None:
        if status != 'approved' or not isinstance(pricing, dict):
            raise ValueError('Explicit approved pricing required')
        low, high = pricing.get('offer_low_cents'), pricing.get('offer_high_cents')
        if type(low) is not int or type(high) is not int or not 0 < low <= high <= 10**14 or low % 100 or high % 100:
            raise ValueError('Bounded whole-dollar integer-cent price range required')
        prop = offer_subject(current[0]['lead_id'])
        context.update({'property_id': prop['id'], 'offer_low_cents': low, 'offer_high_cents': high})
    response = _get_client().table("approval_requests").update({
        "status": status,
        "approved_by": approved_by,
        "resolved_at": now,
        "context_snapshot": context,
    }).eq("id", approval_id).eq("status", "pending").gt("expires_at", now).execute()
    if not response.data:
        raise ValueError("Approval is missing, expired, or already resolved")
    return response.data[0]


def create_operator_query(lead_id, question, context):
    from uuid import uuid4
    query_id = "op_" + uuid4().hex
    response = _get_client().table("operator_queries").insert({"id": query_id, "lead_id": lead_id or None, "question": question, "context": context, "status": "pending"}).execute()
    if not response.data:
        raise RuntimeError("Operator request persistence was not confirmed")
    return query_id


def get_operator_answer(query_id):
    response = _get_client().table("operator_queries").select("status,answer").eq("id", query_id).limit(1).execute()
    row = response.data[0] if response.data else {}
    return row.get("answer") if row.get("status") == "answered" else None


def close_operator_query(query_id):
    _get_client().table("operator_queries").update({"status": "closed"}).eq("id", query_id).eq("status", "answered").execute()


def record_operator_reply(body):
    from datetime import datetime, timezone, timedelta
    import re
    match = re.fullmatch(r"(op_[0-9a-f]{32})\s+(.+)", body.strip(), re.DOTALL)
    if not match:
        return False
    cutoff = (datetime.now(timezone.utc) - timedelta(seconds=30)).isoformat()
    response = _get_client().table("operator_queries").update({"answer": match.group(2).strip(), "status": "answered"}).eq("id", match.group(1)).eq("status", "pending").gt("created_at", cutoff).execute()
    return bool(response.data)


def write_bob_feedback_event(lead_id, call_sid, event_type, payload):
    client = _get_client()
    ikey = _idem_key(lead_id, call_sid or "", event_type, str(sorted((payload or {}).items())))
    try:
        client.table("bob_feedback_events").insert({
            "lead_id": lead_id,
            "call_sid": call_sid,
            "idempotency_key": ikey,
            "event_type": event_type,
            "payload": payload or {},
        }).execute()
    except Exception as e:
        if "duplicate" not in str(e).lower() and "unique" not in str(e).lower():
            logger.warning("write_bob_feedback_event failed error={}", str(e))


def reserve_voice_appointment(lead_id: str, starts_at: str, address: str) -> str:
    response = _get_client().rpc("reserve_voice_appointment", {
        "p_lead_id": lead_id,
        "p_starts_at": starts_at,
        "p_address": address,
    }).execute()
    if not response.data:
        raise RuntimeError("Appointment reservation was not confirmed")
    return str(response.data)


def save_callback(lead_id: str, callback_at: str, notes: str) -> None:
    response = _get_client().table("leads").update({
        "callback_scheduled_at": callback_at,
        "callback_notes": notes,
    }).eq("id", lead_id).execute()
    if not response.data:
        raise RuntimeError("Callback was not saved")


def get_operator_user(access_token: str):
    response = _get_client().auth.get_user(access_token)
    user = response.user
    if user and (user.app_metadata or {}).get("role") in ("operator", "admin") and (user.app_metadata or {}).get("tenant_id") == os.environ.get("TENANT_ID", "00000000-0000-0000-0000-000000000001"):
        return user
    return None


def record_do_not_call(lead_id: str, phone: str) -> None:
    client = _get_client()
    if phone:
        client.table("dnc_list").upsert({"phone": phone}, on_conflict="phone").execute()
    if lead_id:
        mark_lead_opted_out(lead_id)


def phone_is_do_not_call(phone: str) -> bool:
    phone = _suppression_phone(phone)
    if local_phone_suppressed(phone):
        return True
    response = _get_client().table("dnc_list").select("id").eq("phone", phone).limit(1).execute()
    return bool(response.data)


def suppression_phone(phone: str) -> str:
    return _suppression_phone(phone)


def record_shared_suppressions(phones: list[str], reason: str, source: str) -> int:
    phones = list(dict.fromkeys(_suppression_phone(phone) for phone in phones))
    if not phones or len(phones) > 100:
        raise ValueError("Invalid suppression batch")
    if not isinstance(source, str) or not 0 < len(source) <= 64 or not isinstance(reason, str) or not 0 < len(reason) <= 128:
        raise ValueError("Invalid suppression attribution")
    tenant = configured_tenant_id()
    for phone in phones:
        stage_contact_suppression(tenant, phone, None, f"partner:{source}")
    client = _get_client()
    existing = client.table("dnc_list").select("phone").in_("phone", phones).limit(len(phones)).execute()
    known = {row.get("phone") for row in existing.data or []}
    added = [phone for phone in phones if phone not in known]
    if added:
        client.table("dnc_list").upsert([{"tenant_id": tenant, "phone": phone, "reason": reason} for phone in added], on_conflict="phone").execute()
        for phone in added:
            record_suppression_event(tenant, None, phone, method="partner_runtime", source=source, reason=reason, actor=source)
    stored = client.table("dnc_list").select("phone").in_("phone", phones).limit(len(phones)).execute()
    if {row.get("phone") for row in stored.data or []} != set(phones):
        raise RuntimeError("Shared suppression was not stored")
    logger.info("shared_suppression_recorded source={} count={} added={}", source, len(phones), len(added))
    return len(added)


def claim_due_callbacks(limit: int = 3) -> list[dict]:
    return _get_client().rpc("claim_due_callbacks", {"p_limit": limit}).execute().data or []


def claim_due_call_followups(limit: int = 5) -> list[dict]:
    return _get_client().rpc("claim_due_call_followups", {"p_limit": limit}).execute().data or []


def finish_callback_claim(lead_id: str, scheduled_at: str, success: bool, claim_token: str | None = None) -> None:
    if not claim_token:
        raise ValueError("Callback claim ownership is required")
    changes = {"callback_claimed_until": None, "callback_claim_token": None}
    if success:
        changes["callback_scheduled_at"] = None
    _get_client().table("leads").update(changes).eq("id", lead_id).eq("callback_scheduled_at", scheduled_at).eq("callback_claim_token", claim_token).execute()


def finish_followup_claim(followup_id: str, success: bool, claim_token: str | None = None) -> None:
    if not claim_token:
        raise ValueError("Follow-up claim ownership is required")
    _get_client().table("followups").update({
        "state": "completed" if success else "pending",
        "claimed_until": None,
        "claim_token": None,
    }).eq("id", followup_id).eq("state", "processing").eq("claim_token", claim_token).execute()


def warm_database() -> None:
    _get_client().table("leads").select("id").limit(1).execute()


CALL_STATUSES = frozenset({"queued", "initiated", "ringing", "in-progress", "answered", "completed", "busy", "no-answer", "failed", "canceled"})
_CALL_SID_PATTERN = re.compile(r"[A-Za-z0-9_-]{1,128}")


def _call_identity(lead_id: str | None, call_sid: str) -> tuple[str, str | None]:
    if not isinstance(call_sid, str) or not _CALL_SID_PATTERN.fullmatch(call_sid):
        raise ValueError("Invalid provider call ID")
    if lead_id is not None and not is_uuid(lead_id):
        raise ValueError("Lead ID must be a UUID")
    return configured_tenant_id(), lead_id.strip().lower() if lead_id else None


def record_call_lifecycle(lead_id: str | None, call_sid: str, direction: str | None, status: str | None, duration: int = 0) -> str:
    tenant, lead = _call_identity(lead_id, call_sid)
    if direction is not None and direction not in ("inbound", "outbound"):
        raise ValueError("Invalid call direction")
    if status is not None and status not in CALL_STATUSES:
        raise ValueError("Invalid provider call status")
    call_id = _get_client().rpc("record_call_lifecycle", {
        "p_tenant_id": tenant,
        "p_lead_id": lead,
        "p_call_sid": call_sid,
        "p_direction": direction,
        "p_status": status,
        "p_duration": max(0, int(duration or 0)),
    }).execute().data
    if not call_id:
        raise RuntimeError("Call lifecycle persistence was not confirmed")
    logger.info("call_lifecycle_recorded call_id={} status={}", call_id, status)
    return call_id


def save_recording_metadata(lead_id: str | None, call_sid: str, recording_url: str, recording_sid: str, duration: int) -> str:
    if not recording_url:
        raise ValueError("Recording requires a provider call ID and URL")
    tenant, lead = _call_identity(lead_id, call_sid)
    call_id = _get_client().rpc("record_call_recording", {
        "p_tenant_id": tenant,
        "p_lead_id": lead,
        "p_call_sid": call_sid,
        "p_recording_url": recording_url,
        "p_recording_sid": recording_sid,
        "p_duration": max(0, int(duration or 0)),
    }).execute().data
    if not call_id:
        raise RuntimeError("Recording persistence was not confirmed")
    return call_id


def save_call_grade(call_sid: str, values: dict) -> None:
    _get_client().table("calls").update(values).eq("signalwire_call_id", call_sid).execute()


def campaign_is_running(campaign_id: str = "default") -> bool:
    response = _get_client().table("campaigns").select("state").eq("id", campaign_id).limit(1).execute()
    return bool(response.data and response.data[0].get("state") == "running")


def list_walkthrough_availability() -> list[dict]:
    client = _get_client()
    now = datetime.now(timezone.utc).isoformat()
    slots = client.table("walkthrough_availability").select("*").gt("starts_at", now).order("starts_at").limit(100).execute().data or []
    appointments = client.table("voice_appointments").select("starts_at,ends_at").eq("status", "confirmed").gt("ends_at", now).execute().data or []
    def parsed(value):
        return datetime.fromisoformat(value.replace("Z", "+00:00"))
    return [slot for slot in slots if not any(parsed(slot["starts_at"]) < parsed(appointment["ends_at"]) and parsed(slot["ends_at"]) > parsed(appointment["starts_at"]) for appointment in appointments)]


def add_walkthrough_availability(starts_at: str, ends_at: str) -> None:
    _get_client().table("walkthrough_availability").upsert({"starts_at": starts_at, "ends_at": ends_at}, on_conflict="starts_at").execute()


def update_sms_contact_time(lead_id: str, sent_at: str) -> None:
    _get_client().table("leads").update({"last_sms_at": sent_at}).eq("id", lead_id).execute()


def record_suppression_event(
    tenant_id: str,
    lead_id: str | None,
    contact_point: str,
    method: str,
    source: str,
    contact_type: str = "phone",
    channel: str = "all",
    reason: str | None = None,
    call_sid: str | None = None,
    verbatim: str | None = None,
    actor: str = "system",
) -> str | None:
    client = _get_client()
    row = {
        "tenant_id": tenant_id,
        "lead_id": lead_id or None,
        "contact_point": contact_point,
        "contact_type": contact_type,
        "channel": channel,
        "action": "suppressed",
        "reason": reason,
        "method": method,
        "source": source,
        "call_sid": call_sid,
        "verbatim": (verbatim or "")[:2000] or None,
        "actor": actor,
    }
    result = client.table("suppression_events").insert(row).execute()
    event_id = result.data[0]["id"] if result.data else None
    logger.info(
        "suppression_recorded event_id={} lead_id={} method={} channel={}",
        event_id, lead_id, method, channel,
    )
    return event_id


def add_to_dnc(tenant_id: str, phone: str, reason: str = "seller_request") -> None:
    client = _get_client()
    client.table("dnc_list").upsert(
        {"tenant_id": tenant_id, "phone": phone, "reason": reason},
        on_conflict="phone",
    ).execute()
    logger.info("dnc_added phone_suffix={} reason={}", phone[-4:], reason)


def is_contact_suppressed(tenant_id: str, contact_point: str) -> bool:
    client = _get_client()
    result = (
        client.table("suppression_events")
        .select("action")
        .eq("tenant_id", tenant_id)
        .eq("contact_point", contact_point)
        .order("occurred_at", desc=True)
        .limit(1)
        .execute()
    )
    if not result.data:
        return False
    return result.data[0].get("action") == "suppressed"


def try_write(label: str, fn, *args, **kwargs) -> bool:
    try:
        fn(*args, **kwargs)
        return True
    except Exception as error:
        logger.exception("write_failed op={} error={}", label, str(error))
        return False


def record_bob_call_facts(lead_id, call_sid, facts):
    import os
    if not lead_id or not call_sid or not isinstance(facts, dict) or not facts:
        return False
    response = _get_client().rpc("bob_record_call_facts", {
        "p_tenant_id": os.environ.get("TENANT_ID", "00000000-0000-0000-0000-000000000001"),
        "p_lead_id": lead_id, "p_call_sid": call_sid, "p_facts": facts,
    }).execute()
    if response.data is not True:
        raise RuntimeError("Bob call facts were not persisted")
    return True


def _bob_fact_outbox():
    from pathlib import Path
    path = Path(os.environ.get("VOICE_FACT_OUTBOX_PATH", "/data/sophia/bob-facts.sqlite3"))
    return _private_journal_connection(path, ("CREATE TABLE IF NOT EXISTS facts (id TEXT PRIMARY KEY, tenant_id TEXT NOT NULL, lead_id TEXT NOT NULL, call_sid TEXT NOT NULL, payload TEXT NOT NULL, created REAL NOT NULL, due REAL NOT NULL, attempts INTEGER NOT NULL DEFAULT 0, lease TEXT, leased_until REAL, state TEXT NOT NULL DEFAULT 'pending', error TEXT)",))


def stage_bob_call_facts(lead_id, call_sid, facts):
    import json
    import time
    from uuid import UUID, uuid5, NAMESPACE_URL
    if not lead_id or not call_sid or not isinstance(facts, dict) or not facts:
        return None
    UUID(lead_id)
    tenant = os.environ.get("TENANT_ID", "00000000-0000-0000-0000-000000000001")
    UUID(tenant)
    if not isinstance(call_sid, str) or not 1 <= len(call_sid) <= 200:
        raise ValueError("Invalid call binding")
    if len(facts) > 7:
        raise ValueError("Too many checklist facts")
    now = datetime.now(timezone.utc)
    for box, fact in facts.items():
        if box not in {"right_person", "property_confirmed", "occupancy", "condition", "timeline", "motivation", "next_step"} or not isinstance(fact, dict) or type(fact.get("confirmed")) is not bool or fact.get("source") != "transcript_verified" or fact.get("call_sid") != call_sid:
            raise ValueError("Invalid fact provenance")
        observed = datetime.fromisoformat(fact["verified_at"].replace("Z", "+00:00"))
        if observed.tzinfo is None or not -60 <= (now - observed).total_seconds() <= 86400:
            raise ValueError("Invalid fact timestamp")
    payload = json.dumps(facts, sort_keys=True, separators=(",", ":"), allow_nan=False)
    if len(payload) > 8192:
        raise ValueError("Fact payload too large")
    event_id = str(uuid5(NAMESPACE_URL, tenant + ":" + lead_id + ":" + call_sid + ":" + payload))
    connection = _bob_fact_outbox()
    try:
        with connection:
            connection.execute("BEGIN IMMEDIATE")
            if connection.execute("SELECT 1 FROM facts WHERE id=?", (event_id,)).fetchone():
                return event_id
            if connection.execute("SELECT count(*) FROM facts").fetchone()[0] >= 10000:
                raise RuntimeError("Fact journal full; operator recovery required")
            connection.execute("INSERT INTO facts(id,tenant_id,lead_id,call_sid,payload,created,due) VALUES(?,?,?,?,?,?,?)", (event_id, tenant, lead_id, call_sid, payload, time.time(), time.time()))
    finally:
        connection.close()
    return event_id


def flush_bob_call_fact_outbox(limit=20):
    import json
    import time
    from uuid import uuid4
    if type(limit) is not int or not 1 <= limit <= 100:
        raise ValueError("Invalid fact flush limit")
    result = {"delivered": 0, "failed": 0, "expired": 0}
    tenant = os.environ.get("TENANT_ID", "00000000-0000-0000-0000-000000000001")
    for _ in range(limit):
        connection = _bob_fact_outbox()
        try:
            with connection:
                connection.execute("BEGIN IMMEDIATE")
                row = connection.execute("SELECT id,lead_id,call_sid,payload,attempts FROM facts WHERE tenant_id=? AND state='pending' AND due<=? AND (leased_until IS NULL OR leased_until<=?) ORDER BY created,id LIMIT 1", (tenant, time.time(), time.time())).fetchone()
                if row is None:
                    break
                event_id, lead_id, call_sid, payload, attempts = row
                lease = str(uuid4())
                connection.execute("UPDATE facts SET lease=?,leased_until=?,attempts=attempts+1 WHERE id=?", (lease, time.time()+120, event_id))
            facts = json.loads(payload)
            expired = any((datetime.now(timezone.utc)-datetime.fromisoformat(fact["verified_at"].replace("Z", "+00:00"))).total_seconds() > 86400 for fact in facts.values())
            try:
                if expired:
                    raise ValueError("fact_expired_before_delivery")
                response = _get_client().rpc("bob_accept_call_facts", {"p_tenant_id": tenant, "p_lead_id": lead_id, "p_call_sid": call_sid, "p_event_id": event_id, "p_facts": facts}).execute()
                if response.data is not True:
                    raise RuntimeError("fact_receipt_not_confirmed")
            except Exception as error:
                with connection:
                    connection.execute("UPDATE facts SET state=?,due=?,lease=NULL,leased_until=NULL,error=? WHERE id=? AND lease=?", ("dead" if expired else "pending", time.time()+min(300, 2**min(attempts+1,8)), type(error).__name__, event_id, lease))
                result["expired" if expired else "failed"] += 1
                logger.warning("bob_fact_delivery_failed event_id={} type={}", event_id, type(error).__name__)
            else:
                with connection:
                    deleted = connection.execute("DELETE FROM facts WHERE id=? AND lease=?", (event_id, lease)).rowcount
                if deleted:
                    result["delivered"] += 1
        finally:
            connection.close()
    return result


def bob_fact_journal_health():
    import time
    connection = _bob_fact_outbox()
    try:
        tenant = os.environ.get("TENANT_ID", "00000000-0000-0000-0000-000000000001")
        rows = connection.execute("SELECT state,count(*),min(created) FROM facts WHERE tenant_id=? GROUP BY state", (tenant,)).fetchall()
        result = {"pending": 0, "dead": 0, "oldest_pending_seconds": 0}
        for state, count, created in rows:
            result[state] = count
            if state == "pending":
                result["oldest_pending_seconds"] = max(0, time.time()-created)
        return result
    finally:
        connection.close()


def bob_integration_health():
    response = _get_client().rpc("bob_integration_health", {"p_tenant_id": os.environ.get("TENANT_ID", "00000000-0000-0000-0000-000000000001")}).execute()
    if not isinstance(response.data, dict) or response.data.get("contract_version") != "2.1" or response.data.get("backend") != "REI-AGENT":
        raise RuntimeError("Bob schema contract missing or incompatible")
    return response.data


_OPPORTUNITY_DEAL_LIMIT = 25
_OPPORTUNITY_REQUIRED = ("graded_leads", "blocked_leads", "economics_unknown_leads", "by_readiness", "by_grade", "by_evidence_confidence", "by_lockout_class", "deals", "authority")


def bob_opportunity_overview(limit: int = _OPPORTUNITY_DEAL_LIMIT) -> dict:
    if isinstance(limit, bool) or not isinstance(limit, int):
        raise TypeError("Opportunity deal limit must be an integer")
    if not 1 <= limit <= 100:
        raise ValueError("Opportunity deal limit must be between 1 and 100")
    tenant = os.environ.get("TENANT_ID", "00000000-0000-0000-0000-000000000001")
    response = _get_client().rpc("bob_opportunity_overview", {"p_tenant_id": tenant, "p_limit": limit}).execute()
    data = response.data
    if not isinstance(data, dict) or data.get("schema_version") != 1 or any(key not in data for key in _OPPORTUNITY_REQUIRED) or not isinstance(data["deals"], list) or not isinstance(data["authority"], dict):
        raise RuntimeError("Bob opportunity contract missing or incompatible")
    if data["authority"].get("quote_authorized") is not False or data["authority"].get("offer_authorized") is not False:
        raise RuntimeError("Bob opportunity overview must not carry quote or offer authority")
    logger.info("bob_opportunity_overview graded={} deals={}", data["graded_leads"], len(data["deals"]))
    return data


def accept_bob_brief_event(event_id, payload):
    response = _get_client().rpc("bob_accept_brief_event", {"p_tenant_id": os.environ.get("TENANT_ID", "00000000-0000-0000-0000-000000000001"), "p_event_id": event_id, "p_payload": payload}).execute()
    return response.data is True


def _dashboard_event_outbox():
    from pathlib import Path
    configured = os.environ.get("KARPATHYS_OUTBOX_PATH", "")
    if not configured:
        raise RuntimeError("Dashboard event journal requires an absolute non-symlink persistent path")
    return _private_journal_connection(Path(configured), (
        "CREATE TABLE IF NOT EXISTS dashboard_events (seq INTEGER PRIMARY KEY AUTOINCREMENT, event_id TEXT NOT NULL UNIQUE, target TEXT NOT NULL, call_sid TEXT NOT NULL, endpoint TEXT NOT NULL, fingerprint TEXT NOT NULL, payload TEXT NOT NULL, created REAL NOT NULL, due REAL NOT NULL, expires REAL NOT NULL, attempts INTEGER NOT NULL DEFAULT 0, lease TEXT, leased_until REAL, state TEXT NOT NULL DEFAULT 'pending' CHECK(state IN ('pending','delivered','dead')), error TEXT, receipt TEXT, delivered_at REAL)",
        "CREATE INDEX IF NOT EXISTS dashboard_events_due ON dashboard_events(state,due,leased_until)",
        "CREATE INDEX IF NOT EXISTS dashboard_events_call ON dashboard_events(target,call_sid,seq)",
    ))


def stage_dashboard_event(endpoint, payload, target):
    import hashlib
    import json
    import time
    from uuid import uuid5, NAMESPACE_URL
    allowed = {"call", "turn", "complete", "ended", "transcript", "failed", "business", "sophia/disposition-action"}
    if endpoint not in allowed or not isinstance(payload, dict) or not isinstance(target, str) or len(target) != 64:
        raise ValueError("Invalid dashboard event")
    sid = payload.get("call_sid")
    if not isinstance(sid, str) or not sid.strip() or len(sid) > 255:
        raise ValueError("Dashboard event requires a provider call identity")
    suffix = ""
    if endpoint == "turn":
        if payload.get("speaker") not in {"user", "seller", "sophia", "assistant", "system"} or type(payload.get("turn_index")) is not int or not 0 <= payload["turn_index"] <= 10000:
            raise ValueError("Invalid dashboard turn identity")
        suffix = f":{payload['speaker']}:{payload['turn_index']}"
    if endpoint == "business":
        revision = payload.get("revision")
        if not isinstance(revision, str) or len(revision) != 64 or any(c not in "0123456789abcdef" for c in revision):
            raise ValueError("Invalid business snapshot revision")
        suffix = ":" + revision
    stable = json.dumps({key: value for key, value in payload.items() if key != "occurred_at"}, sort_keys=True, separators=(",", ":"), allow_nan=False)
    fingerprint = hashlib.sha256(stable.encode()).hexdigest()
    serialized = json.dumps(payload, sort_keys=True, separators=(",", ":"), allow_nan=False)
    if len(serialized.encode()) > 1024 * 1024:
        raise ValueError("Dashboard event exceeds journal payload budget")
    event_id = str(uuid5(NAMESPACE_URL, target + ":" + sid + ":" + endpoint + suffix))
    now = time.time()
    connection = _dashboard_event_outbox()
    try:
        with connection:
            connection.execute("BEGIN IMMEDIATE")
            existing = connection.execute("SELECT fingerprint FROM dashboard_events WHERE event_id=?", (event_id,)).fetchone()
            if existing:
                if existing["fingerprint"] != fingerprint:
                    raise ValueError("Conflicting dashboard event replay")
                return event_id
            connection.execute("DELETE FROM dashboard_events WHERE state='delivered' AND delivered_at<?", (now - 7 * 86400,))
            count, size = connection.execute("SELECT count(*),coalesce(sum(length(CAST(payload AS BLOB))),0) FROM dashboard_events").fetchone()
            if count >= 100000 or size + len(serialized.encode()) > 64 * 1024 * 1024:
                raise RuntimeError("Dashboard event journal full; operator recovery required")
            connection.execute("INSERT INTO dashboard_events(event_id,target,call_sid,endpoint,fingerprint,payload,created,due,expires) VALUES(?,?,?,?,?,?,?,?,?)", (event_id, target, sid, endpoint, fingerprint, serialized, now, now, now + 7 * 86400))
        return event_id
    finally:
        connection.close()


def claim_dashboard_event(target):
    import json
    import time
    from uuid import uuid4
    now = time.time()
    connection = _dashboard_event_outbox()
    try:
        with connection:
            connection.execute("BEGIN IMMEDIATE")
            connection.execute("UPDATE dashboard_events SET state='dead',error='delivery_expired',lease=NULL,leased_until=NULL WHERE state='pending' AND expires<=? AND (leased_until IS NULL OR leased_until<=?)", (now, now))
            connection.execute("UPDATE dashboard_events SET state='dead',error='destination_changed',lease=NULL,leased_until=NULL WHERE state='pending' AND target<>? AND (leased_until IS NULL OR leased_until<=?)", (target, now))
            connection.execute("UPDATE dashboard_events SET state='dead',error='call_creation_failed' WHERE state='pending' AND endpoint<>'call' AND (leased_until IS NULL OR leased_until<=?) AND EXISTS (SELECT 1 FROM dashboard_events root WHERE root.target=dashboard_events.target AND root.call_sid=dashboard_events.call_sid AND root.endpoint='call' AND root.state='dead')", (now,))
            row = connection.execute("SELECT e.* FROM dashboard_events e WHERE e.target=? AND e.state='pending' AND e.due<=? AND (e.leased_until IS NULL OR e.leased_until<=?) AND NOT EXISTS (SELECT 1 FROM dashboard_events active WHERE active.target=e.target AND active.call_sid=e.call_sid AND active.leased_until>? AND active.state='pending') AND (e.endpoint IN ('call','business') OR EXISTS (SELECT 1 FROM dashboard_events root WHERE root.target=e.target AND root.call_sid=e.call_sid AND root.endpoint='call' AND root.state='delivered')) AND (e.endpoint='call' OR NOT EXISTS (SELECT 1 FROM dashboard_events prior WHERE prior.target=e.target AND prior.call_sid=e.call_sid AND prior.endpoint<>'call' AND prior.state='pending' AND prior.seq<e.seq)) ORDER BY e.seq LIMIT 1", (target, now, now, now)).fetchone()
            if row is None:
                return None
            token = str(uuid4())
            connection.execute("UPDATE dashboard_events SET lease=?,leased_until=?,attempts=attempts+1 WHERE event_id=?", (token, now + 60, row["event_id"]))
            return {**dict(row), "lease": token, "attempts": row["attempts"] + 1, "payload": json.loads(row["payload"])}
    finally:
        connection.close()


def finish_dashboard_event(event_id, lease, receipt=None, error="transport_unavailable", permanent=False):
    import json
    import time
    now = time.time()
    connection = _dashboard_event_outbox()
    try:
        with connection:
            connection.execute("BEGIN IMMEDIATE")
            row = connection.execute("SELECT * FROM dashboard_events WHERE event_id=? AND state='pending' AND lease=? AND leased_until>?", (event_id, lease, now)).fetchone()
            if row is None:
                return False
            if receipt is not None:
                if not isinstance(receipt, dict) or receipt.get("persisted") is not True or type(receipt.get("schema_version")) is not int or receipt.get("schema_version") != 1 or receipt.get("call_sid") != row["call_sid"] or not isinstance(receipt.get("receipt_id"), str) or not 1 <= len(receipt["receipt_id"]) <= 1024:
                    raise ValueError("Unconfirmed dashboard delivery receipt")
                safe_receipt = {key: receipt[key] for key in ("schema_version", "persisted", "receipt_id", "call_sid", "call_id", "session_id", "transcript_id", "turn_id") if key in receipt}
                serialized = json.dumps(safe_receipt, allow_nan=False)
                if len(serialized) > 8192:
                    raise ValueError("Invalid dashboard receipt budget")
                connection.execute("UPDATE dashboard_events SET state='delivered',receipt=?,payload='{}',error=NULL,delivered_at=?,lease=NULL,leased_until=NULL WHERE event_id=? AND lease=?", (serialized, now, event_id, lease))
            else:
                allowed_errors = {"transport_unavailable", "invalid_receipt", "authentication_rejected", "payload_rejected", "destination_changed", "worker_failed"}
                safe_error = error if error in allowed_errors else "worker_failed"
                delay = min(300, 2 ** min(row["attempts"], 8))
                connection.execute("UPDATE dashboard_events SET state=?,error=?,due=?,lease=NULL,leased_until=NULL WHERE event_id=? AND lease=?", ("dead" if permanent else "pending", safe_error, now + delay, event_id, lease))
            return True
    finally:
        connection.close()


def dashboard_event_journal_health():
    import time
    connection = _dashboard_event_outbox()
    try:
        result = {"pending": 0, "delivered": 0, "dead": 0, "leased": 0, "oldest_pending_seconds": 0, "errors": {}, "failed_events": []}
        for row in connection.execute("SELECT state,count(*) AS n,min(created) AS oldest FROM dashboard_events GROUP BY state"):
            result[row["state"]] = row["n"]
            if row["state"] == "pending":
                result["oldest_pending_seconds"] = max(0, time.time() - row["oldest"])
        result["leased"] = connection.execute("SELECT count(*) FROM dashboard_events WHERE state='pending' AND leased_until>?", (time.time(),)).fetchone()[0]
        result["errors"] = {row["error"]: row["n"] for row in connection.execute("SELECT error,count(*) AS n FROM dashboard_events WHERE state<>'delivered' AND error IS NOT NULL GROUP BY error")}
        result["failed_events"] = [dict(row) for row in connection.execute("SELECT event_id,endpoint,error,attempts FROM dashboard_events WHERE state='dead' ORDER BY seq DESC LIMIT 50")]
        return result
    finally:
        connection.close()


def retry_dashboard_event(event_id, target):
    import time
    from uuid import UUID
    UUID(event_id)
    now = time.time()
    connection = _dashboard_event_outbox()
    try:
        with connection:
            changed = connection.execute("UPDATE dashboard_events SET state='pending',error=NULL,due=?,expires=?,lease=NULL,leased_until=NULL WHERE event_id=? AND target=? AND state='dead'", (now, now + 7 * 86400, event_id, target)).rowcount
            return changed == 1
    finally:
        connection.close()



def _suppression_journal():
    from pathlib import Path
    configured = os.environ.get("CONTACT_SUPPRESSION_PATH", "")
    if not configured:
        raise RuntimeError("Contact suppression requires a persistent path")
    return _private_journal_connection(Path(configured), (
        "CREATE TABLE IF NOT EXISTS contact_suppression (phone TEXT PRIMARY KEY, event_id TEXT NOT NULL UNIQUE, tenant_id TEXT NOT NULL, lead_id TEXT, method TEXT NOT NULL, call_sid TEXT, created REAL NOT NULL, due REAL NOT NULL, attempts INTEGER NOT NULL DEFAULT 0, lease TEXT, leased_until REAL, recovered INTEGER NOT NULL DEFAULT 0)",
    ))


def _suppression_phone(phone):
    import re
    if not isinstance(phone, str) or len(phone) > 64:
        raise ValueError("Invalid suppression phone")
    if re.search(r"[^0-9+(). -]", phone):
        raise ValueError("Invalid suppression phone")
    digits = re.sub(r"\D", "", phone)
    if len(digits) == 10:
        digits = "1" + digits
    if not 8 <= len(digits) <= 15 or (len(digits) != 11 and not phone.strip().startswith("+")):
        raise ValueError("Invalid suppression phone")
    return "+" + digits


def stage_contact_suppression(tenant_id, phone, lead_id=None, method="seller_request", call_sid=None):
    import time
    from uuid import uuid4
    if not os.environ.get("CONTACT_SUPPRESSION_PATH"):
        return False
    phone = _suppression_phone(phone)
    if not isinstance(tenant_id, str) or not tenant_id.strip() or len(tenant_id) > 128:
        raise ValueError("Suppression tenant is required")
    if not isinstance(method, str) or not method or len(method) > 128:
        raise ValueError("Invalid suppression method")
    connection = _suppression_journal()
    try:
        with connection:
            connection.execute("INSERT INTO contact_suppression(phone,event_id,tenant_id,lead_id,method,call_sid,created,due) VALUES(?,?,?,?,?,?,?,?) ON CONFLICT(phone) DO NOTHING", (phone, str(uuid4()), tenant_id, lead_id or None, method, call_sid, time.time(), time.time()))
        return True
    finally:
        connection.close()


def local_phone_suppressed(phone):
    if not os.environ.get("CONTACT_SUPPRESSION_PATH"):
        return False
    phone = _suppression_phone(phone)
    connection = _suppression_journal()
    try:
        return connection.execute("SELECT 1 FROM contact_suppression WHERE phone=?", (phone,)).fetchone() is not None
    finally:
        connection.close()


def suppression_journal_health():
    connection = _suppression_journal()
    try:
        row = connection.execute("SELECT count(*) AS total,coalesce(sum(recovered=0),0) AS pending FROM contact_suppression").fetchone()
        return dict(row)
    finally:
        connection.close()


def recover_contact_suppressions(limit=20):
    import time
    from uuid import uuid4
    if type(limit) is not int or not 1 <= limit <= 100:
        raise ValueError("Invalid suppression recovery batch")
    tenant = os.environ.get("TENANT_ID") or "00000000-0000-0000-0000-000000000001"
    result = {"recovered": 0, "retrying": 0, "unowned": 0}
    for _ in range(limit):
        connection = _suppression_journal()
        try:
            now = time.time()
            connection.execute("BEGIN IMMEDIATE")
            row = connection.execute("SELECT * FROM contact_suppression WHERE tenant_id=? AND recovered=0 AND due<=? AND (leased_until IS NULL OR leased_until<=?) ORDER BY created LIMIT 1", (tenant, now, now)).fetchone()
            if row is None:
                connection.commit()
                break
            event = dict(row)
            lease = str(uuid4())
            connection.execute("UPDATE contact_suppression SET lease=?,leased_until=?,attempts=attempts+1 WHERE phone=?", (lease, now + 60, event["phone"]))
            connection.commit()
        finally:
            connection.close()
        saved = False
        try:
            client = _get_client()
            client.table("dnc_list").upsert({"tenant_id": event["tenant_id"], "phone": event["phone"], "reason": "seller_request"}, on_conflict="phone").execute()
            receipt = client.table("suppression_events").select("id,action,contact_point,tenant_id").eq("id", event["event_id"]).limit(1).execute()
            if not receipt.data:
                receipt = client.table("suppression_events").insert({"id": event["event_id"], "tenant_id": event["tenant_id"], "lead_id": event["lead_id"], "contact_point": event["phone"], "contact_type": "phone", "channel": "all", "action": "suppressed", "method": event["method"], "source": "durable_recovery", "call_sid": event["call_sid"], "actor": "system", "occurred_at": datetime.fromtimestamp(event["created"], timezone.utc).isoformat()}).execute()
            saved = any(item.get("id") == event["event_id"] and item.get("action") == "suppressed" and item.get("contact_point") == event["phone"] and item.get("tenant_id") == event["tenant_id"] for item in (receipt.data or []))
            dnc = client.table("dnc_list").select("phone").eq("phone", event["phone"]).limit(1).execute()
            saved = saved and any(item.get("phone") == event["phone"] for item in (dnc.data or []))
        except Exception as error:
            logger.warning("suppression_recovery_failed type={}", type(error).__name__)
        connection = _suppression_journal()
        try:
            with connection:
                changed = connection.execute("UPDATE contact_suppression SET recovered=?,due=?,lease=NULL,leased_until=NULL WHERE phone=? AND lease=? AND leased_until>?", (int(saved), time.time() + min(3600, 5 * 2 ** min(event["attempts"], 9)), event["phone"], lease, time.time())).rowcount
            result["unowned" if not changed else "recovered" if saved else "retrying"] += 1
        finally:
            connection.close()
    return result


def _private_journal_connection(path, statements):
    import fcntl
    import sqlite3
    import stat
    import time
    if not path.is_absolute() or any(parent.is_symlink() for parent in (path, *path.parents)):
        raise RuntimeError("Event journal requires an absolute non-symlink persistent path")
    path.parent.mkdir(parents=True, exist_ok=True, mode=0o700)
    parent = path.parent.stat()
    if parent.st_uid != os.getuid() or parent.st_mode & 0o022:
        raise RuntimeError("Event journal directory must be owned and private")
    lock = os.open(str(path) + ".init.lock", os.O_CREAT | os.O_RDWR | os.O_NOFOLLOW, 0o600)
    connection = None
    try:
        deadline = time.monotonic() + 5
        while True:
            try:
                fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
                break
            except BlockingIOError:
                if time.monotonic() >= deadline:
                    raise TimeoutError("Event journal initialization busy")
                time.sleep(0.01)
        if not path.exists():
            descriptor = os.open(str(path), os.O_CREAT | os.O_EXCL | os.O_RDWR | os.O_NOFOLLOW, 0o600)
            os.close(descriptor)
        if not stat.S_ISREG(path.lstat().st_mode) or path.is_symlink():
            raise RuntimeError("Event journal must be a regular non-symlink file")
        os.chmod(path, 0o600)
        connection = sqlite3.connect(str(path), timeout=5)
        connection.row_factory = sqlite3.Row
        if connection.execute("PRAGMA journal_mode").fetchone()[0].lower() != "wal":
            connection.execute("PRAGMA journal_mode=WAL")
        connection.execute("PRAGMA synchronous=FULL")
        for statement in statements:
            connection.execute(statement)
        connection.commit()
        return connection
    except BaseException:
        if connection is not None:
            connection.close()
        raise
    finally:
        os.close(lock)


PRICE_DROP_MIN_FRACTION = 0.01


def is_price_drop(previous, current) -> bool:
    if type(previous) is not int or type(current) is not int:
        return False
    if previous <= 0 or current <= 0 or current >= previous:
        return False
    return (previous - current) >= previous * PRICE_DROP_MIN_FRACTION


def upsert_listing_candidate(data: dict):
    client = _get_client()
    existing = (
        client.table("properties")
        .select("id,last_list_price,price_drop_count,price_reduced")
        .eq("apn", data["apn"])
        .limit(1)
        .execute()
    )
    if existing.data:
        row = existing.data[0]
        update = {key: data[key] for key in ("days_on_market", "last_list_price", "price_reduced")}
        dropped = is_price_drop(row.get("last_list_price"), data.get("last_list_price"))
        count = row.get("price_drop_count")
        count = count if type(count) is int and count >= 0 else 0
        if dropped:
            count += 1
            logger.info(
                "price_drop apn={} previous={} current={} count={}",
                data["apn"],
                row.get("last_list_price"),
                data.get("last_list_price"),
                count,
            )
        update["price_drop_count"] = count
        update["price_reduced"] = bool(update.get("price_reduced")) or dropped or bool(row.get("price_reduced"))
        client.table("properties").update(update).eq("id", row["id"]).execute()
        return row["id"]
    return upsert_property(data)


def persist_mls_candidate(candidate):
    import re
    apn = candidate.get("apn")
    if not isinstance(apn, str) or not re.fullmatch(r"[0-9]{8}", apn) or apn == "00000000" or candidate.get("county") != "San Joaquin" or candidate.get("state") != "CA" or not candidate.get("address"):
        return None
    payload = {key: candidate[key] for key in ("apn", "address", "city", "state", "county", "beds", "baths", "sqft", "year_built", "distress_type", "distress_score", "deal_viable", "last_list_price") if key in candidate}
    payload["days_on_market"] = candidate.get("days_on_market", 0)
    payload["price_reduced"] = candidate.get("distress_type") == "price_reduction"
    from uuid import UUID
    tenant = str(UUID(os.environ.get("TENANT_ID", "00000000-0000-0000-0000-000000000001")))
    payload["tenant_id"] = tenant
    property_id = upsert_listing_candidate(payload)
    existing = get_lead_by_property(property_id)
    if existing:
        return existing['id']
    return insert_lead(property_id)


def dashboard_business_source(lead_id):
    lead = get_lead_with_property(lead_id)
    if not lead:
        raise ValueError("Missing canonical lead")
    tenant = os.environ.get('TENANT_ID', '00000000-0000-0000-0000-000000000001')
    prop = lead.get('properties') or {}
    if lead.get('tenant_id') != tenant or not isinstance(prop, dict) or prop.get('tenant_id') != tenant:
        raise ValueError('Business evidence tenant binding required')
    reservations = _get_client().table('voice_appointments').select('id,lead_id,starts_at,status').eq('lead_id', lead_id).order('created_at', desc=True).limit(1).execute().data or []
    reservation = reservations[0] if reservations else None
    if reservation is not None and reservation.get('lead_id') != lead_id:
        raise ValueError('Canonical appointment binding required')
    return {"lead": lead, "appointment": reservation, "offers": get_offers_for_lead(lead_id)[:20], "followups": _get_client().table('followups').select('id,state,scheduled_at,followup_type').eq('lead_id', lead_id).order('scheduled_at').limit(20).execute().data or [], "email_replies": _get_client().table('email_reply_events').select('id,body,created_at').eq('lead_id', lead_id).order('created_at', desc=True).limit(20).execute().data or []}


def dashboard_lead_refresh_ids(offset=0, changed_since=None):
    query = _get_client().table("leads").select("id").eq("tenant_id", os.environ.get("TENANT_ID", "00000000-0000-0000-0000-000000000001"))
    if changed_since:
        query = query.gt("updated_at", changed_since)
    rows = query.order("id").range(offset, offset + 99).execute().data
    return [row['id'] for row in rows if row.get('id')]


def approved_price_range(lead_id, call_sid, action):
    if not lead_id or not call_sid:
        return None
    lead = get_lead_with_property(lead_id)
    tenant = os.environ.get('TENANT_ID', '00000000-0000-0000-0000-000000000001')
    if not lead or lead.get('tenant_id') != tenant or not lead.get('property_id'):
        return None
    rows = _get_client().table('approval_requests').select('*').eq('lead_id', lead_id).eq('call_sid', call_sid).eq('requested_action', action).eq('status', 'approved').gt('expires_at', datetime.now(timezone.utc).isoformat()).limit(2).execute().data or []
    if len(rows) != 1:
        return None
    row = rows[0]
    try:
        expiry = datetime.fromisoformat(row['expires_at'].replace('Z', '+00:00'))
        resolved = datetime.fromisoformat(row['resolved_at'].replace('Z', '+00:00'))
        if expiry.tzinfo is None or resolved.tzinfo is None or not resolved <= datetime.now(timezone.utc) < expiry:
            return None
    except (KeyError, TypeError, ValueError, AttributeError):
        return None
    values = row.get('context_snapshot') or {}
    if not isinstance(values, dict):
        return None
    low, high = values.get('offer_low_cents'), values.get('offer_high_cents')
    if row.get('tenant_id') != tenant or not row.get('approved_by') or values.get('property_id') != lead['property_id'] or type(low) is not int or type(high) is not int or not 0 < low <= high <= 10**14 or low % 100 or high % 100:
        return None
    return low // 100, high // 100


def save_source_candidate(source, candidate):
    import hashlib
    import json
    from uuid import uuid5, NAMESPACE_URL
    if not isinstance(candidate, dict) or len(json.dumps(candidate)) > 64000:
        raise ValueError('Bounded source candidate required')
    ref = candidate.get('social_post_url') or candidate.get('case_number') or candidate.get('source_ref')
    if not isinstance(ref, str) or not 0 < len(ref) <= 1000:
        raise ValueError('Attributable source reference required')
    tenant = os.environ.get('TENANT_ID', '00000000-0000-0000-0000-000000000001')
    identity = str(uuid5(NAMESPACE_URL, tenant + ':' + source + ':' + ref))
    fingerprint = hashlib.sha256(json.dumps(candidate, sort_keys=True).encode()).hexdigest()
    result = _get_client().rpc('persist_source_candidate', {'p_id': identity, 'p_tenant': tenant, 'p_source': source, 'p_ref': ref, 'p_payload': candidate, 'p_fingerprint': fingerprint}).execute().data
    if result != identity:
        raise RuntimeError('Source candidate persistence was not confirmed')
    return identity


@contextmanager
def _communication_journal():
    from pathlib import Path
    connection = _private_journal_connection(Path(os.environ.get("COMMUNICATION_JOURNAL_PATH", "/data/sophia/communications.sqlite3")), (
        "CREATE TABLE IF NOT EXISTS message_intents (id TEXT PRIMARY KEY, state TEXT NOT NULL, receipt TEXT, payload TEXT NOT NULL)",
        "CREATE TABLE IF NOT EXISTS email_blocks (tenant TEXT NOT NULL, email TEXT NOT NULL, PRIMARY KEY(tenant,email))",
        "CREATE TABLE IF NOT EXISTS message_acceptances (tenant TEXT NOT NULL,intent_id TEXT NOT NULL,receipt TEXT NOT NULL,accepted_at REAL,state TEXT NOT NULL DEFAULT 'pending',PRIMARY KEY(tenant,intent_id))",
    ))
    try:
        with connection:
            yield connection
    finally:
        connection.close()


def claim_message_intent(channel, recipient, subject, body, lead_id=""):
    import hashlib
    import json
    payload = json.dumps([os.environ.get("TENANT_ID", "00000000-0000-0000-0000-000000000001"), channel, recipient, subject, body, lead_id], separators=(",", ":"))
    identity = hashlib.sha256(payload.encode()).hexdigest()
    with _communication_journal() as connection:
        connection.execute("BEGIN IMMEDIATE")
        row = connection.execute("SELECT state,receipt FROM message_intents WHERE id=?", (identity,)).fetchone()
        if row:
            return identity, False, row["receipt"] if row["state"] == "accepted" else None
        connection.execute("INSERT INTO message_intents(id,state,payload) VALUES(?,'sending',?)", (identity, payload))
    return identity, True, None


def accept_message_intent(identity, receipt):
    import json
    import time
    if not isinstance(receipt, str) or not receipt.strip() or len(receipt) > 512:
        raise ValueError("Provider receipt required")
    tenant = os.environ.get('TENANT_ID', '00000000-0000-0000-0000-000000000001')
    with _communication_journal() as connection:
        connection.execute('BEGIN IMMEDIATE')
        row = connection.execute('SELECT payload,state,receipt FROM message_intents WHERE id=?', (identity,)).fetchone()
        if row is None or json.loads(row['payload'])[0] != tenant:
            raise RuntimeError('Message intent ownership unconfirmed')
        if row['state'] == 'accepted':
            if row['receipt'] != receipt:
                raise ValueError('Provider receipt conflict')
            return
        if row['state'] != 'sending':
            raise RuntimeError('Message receipt persistence not confirmed')
        connection.execute("UPDATE message_intents SET state='accepted',receipt=? WHERE id=?", (receipt, identity))
        connection.execute('INSERT INTO message_acceptances(tenant,intent_id,receipt,accepted_at) VALUES (?,?,?,?)', (tenant, identity, receipt, time.time()))


def suppress_email_address(email):
    if not isinstance(email, str) or "@" not in email or len(email) > 320:
        raise ValueError("Valid email required")
    tenant = os.environ.get("TENANT_ID", "00000000-0000-0000-0000-000000000001")
    with _communication_journal() as connection:
        connection.execute("INSERT OR IGNORE INTO email_blocks(tenant,email) VALUES(?,?)", (tenant, email.strip().lower()))


def email_address_is_suppressed(email):
    tenant = os.environ.get("TENANT_ID", "00000000-0000-0000-0000-000000000001")
    with _communication_journal() as connection:
        blocked = connection.execute("SELECT 1 FROM email_blocks WHERE tenant=? AND email=?", (tenant, email.strip().lower())).fetchone() is not None
    return blocked or local_reply_email_blocked(email)


@contextmanager
def _workflow_journal():
    from pathlib import Path
    connection = _private_journal_connection(Path(os.environ.get("WORKFLOW_JOURNAL_PATH", "/data/sophia/workflows.sqlite3")), (
        "CREATE TABLE IF NOT EXISTS durable_jobs (id TEXT PRIMARY KEY, tenant TEXT NOT NULL, lead_id TEXT NOT NULL, kind TEXT NOT NULL, payload TEXT NOT NULL, due REAL NOT NULL, state TEXT NOT NULL DEFAULT 'pending', lease TEXT, claimed REAL, error TEXT)",
        "CREATE INDEX IF NOT EXISTS durable_jobs_due ON durable_jobs(tenant,state,due)",
        "CREATE TABLE IF NOT EXISTS email_threads (token TEXT PRIMARY KEY, tenant TEXT NOT NULL, lead_id TEXT NOT NULL, email TEXT NOT NULL, created REAL NOT NULL)",
        "CREATE TABLE IF NOT EXISTS inbound_email (id TEXT PRIMARY KEY, tenant TEXT NOT NULL, lead_id TEXT NOT NULL, fingerprint TEXT NOT NULL, payload TEXT NOT NULL, created REAL NOT NULL, state TEXT NOT NULL DEFAULT 'pending', error TEXT)",
        "CREATE INDEX IF NOT EXISTS inbound_email_lead ON inbound_email(tenant,lead_id)",
        "CREATE INDEX IF NOT EXISTS email_threads_address ON email_threads(tenant,email)",
        "CREATE TABLE IF NOT EXISTS email_reply_cutoffs (tenant TEXT NOT NULL, lead_id TEXT NOT NULL, through_seq INTEGER NOT NULL, request_id TEXT NOT NULL, PRIMARY KEY(tenant,lead_id))",
        "CREATE TABLE IF NOT EXISTS email_resume_reviews (id TEXT PRIMARY KEY, tenant TEXT NOT NULL, lead_id TEXT NOT NULL, fingerprint TEXT NOT NULL, through_seq INTEGER NOT NULL, view_fingerprint TEXT NOT NULL, actor_id TEXT NOT NULL, reason TEXT NOT NULL, email TEXT NOT NULL, reply_ids TEXT NOT NULL, state TEXT NOT NULL DEFAULT 'pending', error TEXT, created REAL NOT NULL, attempts INTEGER NOT NULL DEFAULT 0)",

    ))
    connection.create_function("email_reply_is_stop", 1, email_reply_is_stop, deterministic=True)
    try:
        with connection:
            yield connection
    finally:
        connection.close()


def stage_speed_touches(lead_id, schedule):
    import json
    from uuid import NAMESPACE_URL, uuid5
    tenant = os.environ.get("TENANT_ID", "00000000-0000-0000-0000-000000000001")
    if not lead_id or len(schedule) != 5:
        raise ValueError("Canonical lead and five bounded touches required")
    with _workflow_journal() as connection:
        connection.execute("BEGIN IMMEDIATE")
        for number, due in enumerate(schedule, 1):
            if not isinstance(due, datetime) or due.tzinfo is None:
                raise ValueError("Dated schedule required")
            identity = str(uuid5(NAMESPACE_URL, f"{tenant}:speed:{lead_id}:{number}"))
            connection.execute("INSERT OR IGNORE INTO durable_jobs(id,tenant,lead_id,kind,payload,due) VALUES(?,?,?,'speed_touch',?,?)", (identity, tenant, lead_id, json.dumps({"touch": number}), due.timestamp()))


def claim_workflow_job(now=None):
    import time
    import json
    from uuid import uuid4
    now = time.time() if now is None else now
    tenant = os.environ.get("TENANT_ID", "00000000-0000-0000-0000-000000000001")
    with _workflow_journal() as connection:
        connection.execute("BEGIN IMMEDIATE")
        connection.execute("UPDATE durable_jobs SET state='quarantined',error='Worker outcome unknown; reconcile provider before retry' WHERE tenant=? AND state='processing' AND claimed<?", (tenant, now - 600))
        row = connection.execute("SELECT * FROM durable_jobs WHERE tenant=? AND state='pending' AND due<=? ORDER BY due,id LIMIT 1", (tenant, now)).fetchone()
        if row is None:
            return None
        lease = str(uuid4())
        connection.execute("UPDATE durable_jobs SET state='processing',lease=?,claimed=? WHERE id=? AND state='pending'", (lease, now, row["id"]))
        return {**dict(row), "payload": json.loads(row["payload"]), "lease": lease}


def finish_workflow_job(identity, lease, state, error=None, due=None):
    if state not in {"completed", "skipped", "pending", "quarantined"}:
        raise ValueError("Invalid job outcome")
    with _workflow_journal() as connection:
        result = connection.execute("UPDATE durable_jobs SET state=?,error=?,due=COALESCE(?,due),lease=NULL WHERE id=? AND lease=? AND state='processing'", (state, error, due, identity, lease))
        return result.rowcount == 1


def workflow_journal_health():
    import time
    tenant = os.environ.get("TENANT_ID", "00000000-0000-0000-0000-000000000001")
    with _workflow_journal() as connection:
        jobs = {row["state"]: row["n"] for row in connection.execute("SELECT state,count(*) AS n FROM durable_jobs WHERE tenant=? GROUP BY state", (tenant,))}
        email = {row["state"]: row["n"] for row in connection.execute("SELECT state,count(*) AS n FROM inbound_email WHERE tenant=? GROUP BY state", (tenant,))}
        resume = {row['state']: row['n'] for row in connection.execute("SELECT state,count(*) AS n FROM email_resume_reviews WHERE tenant=? GROUP BY state", (tenant,))}
        resume_review = connection.execute("SELECT count(*) FROM email_resume_reviews r WHERE r.tenant=? AND r.state='requires_review' AND r.through_seq>coalesce((SELECT through_seq FROM email_reply_cutoffs c WHERE c.tenant=r.tenant AND c.lead_id=r.lead_id),0)", (tenant,)).fetchone()[0]
        oldest = connection.execute("SELECT min(due) FROM durable_jobs WHERE tenant=? AND state='pending'", (tenant,)).fetchone()[0]
    return {"jobs": jobs, "email": email, "oldest_due_seconds": max(0, time.time() - oldest) if oldest is not None else 0, "requires_review": jobs.get("quarantined", 0) + email.get("quarantined", 0) + resume_review, "email_resumptions": resume, "review_owner_configured": bool(os.environ.get("WORKFLOW_REVIEW_OWNER_ID"))}


def register_email_thread(lead_id, email):
    import secrets
    import time
    lead = get_lead_with_property(lead_id)
    tenant = os.environ.get("TENANT_ID", "00000000-0000-0000-0000-000000000001")
    address = email.strip().lower()
    if not lead or lead.get("tenant_id") != tenant or (lead.get("owner_email") or "").strip().lower() != address:
        raise ValueError("Canonical email identity required")
    with _workflow_journal() as connection:
        row = connection.execute("SELECT token FROM email_threads WHERE tenant=? AND lead_id=? AND email=? ORDER BY created DESC LIMIT 1", (tenant, lead_id, address)).fetchone()
        if row:
            return row["token"]
        token = secrets.token_hex(24)
        connection.execute("INSERT INTO email_threads VALUES(?,?,?,?,?)", (token, tenant, lead_id, address, time.time()))
    return token


def stage_inbound_email(payload):
    import hashlib
    import json
    import time
    from uuid import NAMESPACE_URL, uuid5
    tenant = os.environ.get("TENANT_ID", "00000000-0000-0000-0000-000000000001")
    if not isinstance(payload, dict) or set(payload) != {"event_id", "thread_token", "sender", "sender_verified", "text"}:
        raise ValueError("Bound provider event required")
    if payload["sender_verified"] is not True:
        raise ValueError("Authenticated provider sender proof required")
    for field, limit in (("event_id", 200), ("thread_token", 48), ("sender", 320), ("text", 10000)):
        if not isinstance(payload[field], str) or not 0 < len(payload[field]) <= limit:
            raise ValueError("Bounded email fields required")
    encoded = json.dumps(payload, sort_keys=True, separators=(",", ":"))
    fingerprint = hashlib.sha256(encoded.encode()).hexdigest()
    identity = str(uuid5(NAMESPACE_URL, tenant + ":email:" + payload["event_id"]))
    with _workflow_journal() as connection:
        connection.execute("BEGIN IMMEDIATE")
        thread = connection.execute("SELECT lead_id,email FROM email_threads WHERE tenant=? AND token=?", (tenant, payload["thread_token"])).fetchone()
        if thread is None or thread['email'] != payload['sender'].strip().lower():
            raise ValueError("Verified thread and sender binding required")
        existing = connection.execute("SELECT fingerprint,state FROM inbound_email WHERE id=?", (identity,)).fetchone()
        if existing:
            if existing["fingerprint"] != fingerprint:
                raise ValueError("Conflicting provider event replay")
            return {"receipt_id": identity, "duplicate": True, "state": existing['state']}
        connection.execute("INSERT INTO inbound_email(id,tenant,lead_id,fingerprint,payload,created) VALUES(?,?,?,?,?,?)", (identity, tenant, thread['lead_id'], fingerprint, encoded, time.time()))
    return {"receipt_id": identity, "duplicate": False, "state": "pending"}


def email_reply_is_stop(text):
    return isinstance(text, str) and text.strip().lower() in {"stop", "unsubscribe", "remove me", "do not contact me"}


def suppress_lead_from_email_stop(thread_token):
    if not isinstance(thread_token, str) or not 0 < len(thread_token) <= 48:
        raise ValueError("Bounded thread token required")
    tenant = os.environ.get("TENANT_ID", "00000000-0000-0000-0000-000000000001")
    with _workflow_journal() as connection:
        thread = connection.execute("SELECT lead_id FROM email_threads WHERE tenant=? AND token=?", (tenant, thread_token)).fetchone()
    if thread is None:
        raise ValueError("Verified thread binding required")
    lead_id = thread["lead_id"]
    try_write("email_stop_lead", mark_lead_opted_out, lead_id)
    lead = get_lead_with_property(lead_id)
    phone = ((lead or {}).get("owner_phone") or "").strip()
    if not phone:
        logger.info("email_stop_no_phone lead_id={}", lead_id)
        return {"lead_id": lead_id, "phone_suppressed": False}
    staged = stage_contact_suppression(tenant, phone, lead_id=lead_id, method="email_stop")
    try_write("email_stop_dnc", add_to_dnc, tenant, phone, "email_stop")
    if not staged and not phone_is_do_not_call(phone):
        raise RuntimeError("Email STOP suppression was not acknowledged")
    logger.info("email_stop_suppressed lead_id={} staged={}", lead_id, staged)
    return {"lead_id": lead_id, "phone_suppressed": True}


def local_lead_reply_hold(lead_id):
    tenant = os.environ.get("TENANT_ID", "00000000-0000-0000-0000-000000000001")
    with _workflow_journal() as connection:
        row = connection.execute("SELECT coalesce(sum(rowid>coalesce((SELECT through_seq FROM email_reply_cutoffs WHERE tenant=? AND lead_id=?),0)),0) AS replies,coalesce(max(email_reply_is_stop(json_extract(payload,'$.text'))),0) AS opted_out FROM inbound_email WHERE tenant=? AND lead_id=?", (tenant, lead_id, tenant, lead_id)).fetchone()
    return {"email_paused": bool(row["replies"]), "opted_out": bool(row["opted_out"]) or local_lead_phone_suppressed(lead_id)}


def local_lead_phone_suppressed(lead_id):
    tenant = os.environ.get('TENANT_ID', '00000000-0000-0000-0000-000000000001')
    connection = _suppression_journal()
    try:
        return connection.execute('SELECT 1 FROM contact_suppression WHERE tenant_id=? AND lead_id=? LIMIT 1', (tenant, lead_id)).fetchone() is not None
    finally:
        connection.close()


def local_reply_email_blocked(email):
    tenant = os.environ.get("TENANT_ID", "00000000-0000-0000-0000-000000000001")
    with _workflow_journal() as connection:
        return connection.execute("SELECT 1 FROM email_threads t JOIN inbound_email i ON i.tenant=t.tenant AND i.lead_id=t.lead_id AND json_extract(i.payload,'$.thread_token')=t.token WHERE t.tenant=? AND t.email=? AND email_reply_is_stop(json_extract(i.payload,'$.text')) LIMIT 1", (tenant, email.strip().lower())).fetchone() is not None


def recover_inbound_email(limit=20):
    if type(limit) is not int or not 1 <= limit <= 100:
        raise ValueError("Bounded recovery batch required")
    import json
    tenant = os.environ.get("TENANT_ID", "00000000-0000-0000-0000-000000000001")
    with _workflow_journal() as connection:
        rows = [dict(row) for row in connection.execute("SELECT * FROM inbound_email WHERE tenant=? AND state='pending' ORDER BY created LIMIT ?", (tenant, limit))]
    delivered = 0
    for row in rows:
        payload = json.loads(row['payload'])
        try:
            result = _get_client().rpc('apply_inbound_email', {'p_id': row['id'], 'p_tenant': tenant, 'p_lead': row['lead_id'], 'p_sender': payload['sender'].strip().lower(), 'p_text': payload['text'], 'p_fingerprint': row['fingerprint']}).execute().data
            if result != row['id']:
                raise RuntimeError('Reply persistence not confirmed')
            with _workflow_journal() as connection:
                connection.execute("UPDATE inbound_email SET state='applied',error=NULL WHERE id=? AND state='pending'", (row['id'],))
            delivered += 1
        except Exception as error:
            with _workflow_journal() as connection:
                connection.execute("UPDATE inbound_email SET error=? WHERE id=?", (type(error).__name__, row['id']))
            logger.warning('inbound_email_recovery_pending event_id={} type={}', row['id'], type(error).__name__)
    return {"applied": delivered, "pending": len(rows) - delivered}


def apply_source_callback(payload):
    import hashlib
    import json
    from uuid import UUID
    tenant = os.environ.get('TENANT_ID', '00000000-0000-0000-0000-000000000001')
    if not isinstance(payload, dict) or set(payload) != {'id', 'tenant_id', 'lead_id', 'property_id', 'expected_updated_at', 'at'} or payload['tenant_id'] != tenant:
        raise ValueError('Bound source command required')
    for field in ('id', 'lead_id', 'property_id'):
        UUID(payload[field])
    for field in ('expected_updated_at', 'at'):
        if datetime.fromisoformat(payload[field].replace('Z', '+00:00')).tzinfo is None:
            raise ValueError('Dated source command required')
    fingerprint = hashlib.sha256(json.dumps(payload, sort_keys=True, separators=(',', ':')).encode()).hexdigest()
    result = _get_client().rpc('apply_source_callback', {'p_id': payload['id'], 'p_tenant': tenant, 'p_lead': payload['lead_id'], 'p_property': payload['property_id'], 'p_expected': payload['expected_updated_at'], 'p_at': payload['at'], 'p_fingerprint': fingerprint}).execute().data
    if result != payload['id']:
        raise RuntimeError('Source command persistence unconfirmed')
    return {'schema_version': 1, 'persisted': True, 'receipt_id': result, 'lead_id': payload['lead_id'], 'action': 'schedule_callback'}


def workflow_review_queue(limit=50):
    if type(limit) is not int or not 1 <= limit <= 50:
        raise ValueError('Bounded review queue required')
    tenant = os.environ.get('TENANT_ID', '00000000-0000-0000-0000-000000000001')
    with _workflow_journal() as connection:
        return [dict(row) for row in connection.execute("SELECT id,lead_id,kind,due,claimed,error FROM durable_jobs WHERE tenant=? AND state='quarantined' ORDER BY due LIMIT ?", (tenant, limit))]


def reconcile_workflow_job(identity, decision, actor_id, reason):
    from uuid import UUID
    UUID(identity)
    UUID(actor_id)
    if decision != 'skipped' or not isinstance(reason, str) or not 10 <= len(reason) <= 1000:
        raise ValueError('Explicit operator skip and reconciliation reason required; uncertain sends cannot be retried')
    tenant = os.environ.get('TENANT_ID', '00000000-0000-0000-0000-000000000001')
    with _workflow_journal() as connection:
        result = connection.execute("UPDATE durable_jobs SET state='skipped',error=? WHERE id=? AND tenant=? AND state='quarantined'", (actor_id + ':' + reason, identity, tenant))
        if result.rowcount != 1:
            raise ValueError('Quarantined job not found')
    return {'id': identity, 'state': 'skipped', 'actor_id': actor_id}


def list_source_candidates(page=1):
    if type(page) is not int or not 1 <= page <= 100000:
        raise ValueError('Bounded candidate page required')
    return _get_client().table('source_candidates').select('id,source,source_ref,payload,status,observed_at,fingerprint,reviewed_lead_id,review_reason').order('observed_at', desc=True).range((page - 1) * 50, page * 50 - 1).execute().data or []


def review_source_candidate(identity, actor_id, decision, reason, fingerprint, lead_id=None):
    from uuid import UUID
    UUID(identity)
    UUID(actor_id)
    if not isinstance(fingerprint, str) or len(fingerprint) != 64:
        raise ValueError('Observed source fingerprint required')
    if decision not in {'dismissed', 'linked_to_reviewed_lead'} or not isinstance(reason, str) or not 10 <= len(reason) <= 1000:
        raise ValueError('Explicit bounded candidate review required')
    if decision == 'linked_to_reviewed_lead':
        UUID(lead_id)
        lead = get_lead_with_property(lead_id)
        if not lead or not lead.get('property_id') or not (lead.get('properties') or {}).get('apn'):
            raise ValueError('Existing canonical parcel-reviewed lead required')
    elif lead_id is not None:
        raise ValueError('Dismissal cannot link a lead')
    result = _get_client().table('source_candidates').update({'status': decision, 'reviewed_lead_id': lead_id, 'reviewed_by': actor_id, 'review_reason': reason}).eq('id', identity).eq('fingerprint', fingerprint).eq('status', 'needs_property_review').execute().data
    if len(result or []) != 1:
        raise ValueError('Candidate missing or already reviewed')
    return {'id': identity, 'status': decision, 'lead_id': lead_id, 'contact_authorized': False, 'offer_authorized': False}


def _source_price_expected(row):
    prop = offer_subject(row['lead_id'])
    return {key: row.get(key) for key in ('lead_id', 'call_sid', 'requested_action', 'expires_at')} | {'context_snapshot': row.get('context_snapshot') or {}, 'property_id': prop['id']}


def _source_price_fingerprint(identity, expected):
    import hashlib
    import json
    return hashlib.sha256(json.dumps({'id': str(identity), 'expected': expected}, sort_keys=True, separators=(',', ':')).encode()).hexdigest()


def list_source_price_reviews(page=1):
    if type(page) is not int or not 1 <= page <= 100000:
        raise ValueError('Bounded page required')
    rows = _get_client().table('approval_requests').select('*').eq('approval_type', 'price_review').eq('status', 'pending').gt('expires_at', datetime.now(timezone.utc).isoformat()).order('expires_at').range((page-1)*50, page*50-1).execute().data or []
    items = []
    for row in rows:
        expected = _source_price_expected(row)
        prop = offer_subject(row['lead_id'])
        items.append({'id': str(row['id']), 'lead_id': row['lead_id'], 'property_id': expected['property_id'], 'address': prop.get('address'), 'call_sid': row.get('call_sid'), 'requested_action': row.get('requested_action'), 'expires_at': row['expires_at'], 'risk_reason': str(row.get('risk_reason') or '')[:1000], 'fingerprint': _source_price_fingerprint(row['id'], expected)})
    return {'items': items, 'page': page}


def resolve_source_price_review(identity, body):
    import hashlib
    import json
    from uuid import UUID
    required = {'actor_id', 'status', 'reason', 'fingerprint', 'offer_low_cents', 'offer_high_cents'}
    if not isinstance(body, dict) or set(body) != required or body['status'] not in {'approved', 'rejected'}:
        raise ValueError('Explicit bounded price decision required')
    actor = str(UUID(body['actor_id']))
    if not isinstance(body['reason'], str) or not 10 <= len(body['reason'].strip()) <= 1000 or not isinstance(body['fingerprint'], str) or not re.fullmatch('[0-9a-f]{64}', body['fingerprint']):
        raise ValueError('Review fingerprint and reason required')
    low, high = body['offer_low_cents'], body['offer_high_cents']
    if body['status'] == 'approved':
        if type(low) is not int or type(high) is not int or not 0 < low <= high <= 10**14 or low % 100 or high % 100:
            raise ValueError('Bounded whole-dollar integer-cent range required')
    elif low is not None or high is not None:
        raise ValueError('Rejected decision cannot grant pricing')
    rows = _get_client().table('approval_requests').select('*').eq('id', identity).limit(1).execute().data or []
    if len(rows) != 1 or rows[0].get('approval_type') != 'price_review':
        raise ValueError('Price review not found')
    row = rows[0]
    expected = _source_price_expected(row)
    if row.get('status') == 'pending' and body['fingerprint'] != _source_price_fingerprint(identity, expected):
        raise ValueError('Review changed; refresh before deciding')
    decision = hashlib.sha256(json.dumps({'id': str(identity), **body}, sort_keys=True, separators=(',', ':')).encode()).hexdigest()
    tenant = os.environ.get('TENANT_ID', '00000000-0000-0000-0000-000000000001')
    result = _get_client().rpc('resolve_source_price_review', {'p_id': str(identity), 'p_tenant': tenant, 'p_actor': actor, 'p_status': body['status'], 'p_reason': body['reason'], 'p_low': low, 'p_high': high, 'p_expected': expected, 'p_decision': decision}).execute().data
    if result != str(identity):
        raise RuntimeError('Source price decision persistence not confirmed')
    return {'schema_version': 1, 'persisted': True, 'approval_id': str(identity), 'status': body['status'], 'action': 'resolve_price_review'}


def apply_source_operation(payload):
    import hashlib
    import json
    from uuid import UUID
    tenant = os.environ.get('TENANT_ID', '00000000-0000-0000-0000-000000000001')
    keys = {'id', 'tenant_id', 'lead_id', 'property_id', 'expected_updated_at', 'action', 'data', 'actor_id', 'reason'}
    if not isinstance(payload, dict) or set(payload) != keys or payload['tenant_id'] != tenant or not isinstance(payload['reason'], str) or not 10 <= len(payload['reason'].strip()) <= 1000:
        raise ValueError('Canonical operation and review reason required')
    for field in ('id', 'tenant_id', 'lead_id', 'property_id', 'actor_id'):
        UUID(payload[field])
    expected = datetime.fromisoformat(payload['expected_updated_at'].replace('Z', '+00:00'))
    if expected.tzinfo is None:
        raise ValueError('Source version requires timezone')
    action, data = payload['action'], payload['data']
    if not isinstance(data, dict):
        raise ValueError('Explicit operation data required')
    if action == 'set_disposition':
        if set(data) != {'disposition'} or data['disposition'] not in {'HOT', 'WARM', 'COLD', 'DEAD'}:
            raise ValueError('Valid disposition required')
    elif action == 'cancel_walkthrough':
        if set(data) != {'starts_at'} or datetime.fromisoformat(data['starts_at'].replace('Z', '+00:00')).tzinfo is None:
            raise ValueError('Exact dated reservation required')
    elif action == 'draft_offer':
        if set(data) != {'amount_cents', 'repair_cents', 'arv_cents'}:
            raise ValueError('Explicit draft money required')
        for key, value in data.items():
            if key == 'arv_cents' and value is None:
                continue
            if type(value) is not int or not 0 <= value <= 10**14 or (key != 'repair_cents' and value == 0):
                raise ValueError('Bounded integer cents required')
    else:
        raise ValueError('Unsupported source operation')
    fingerprint = hashlib.sha256(json.dumps(payload, sort_keys=True, separators=(',', ':')).encode()).hexdigest()
    receipt = _get_client().rpc('apply_source_operation', {'p_id': payload['id'], 'p_tenant': tenant, 'p_lead': payload['lead_id'], 'p_property': payload['property_id'], 'p_expected': payload['expected_updated_at'], 'p_action': action, 'p_payload': data, 'p_actor': payload['actor_id'], 'p_reason': payload['reason'], 'p_fingerprint': fingerprint}).execute().data
    if receipt != payload['id']:
        raise RuntimeError('Source operation persistence not confirmed')
    return {'schema_version': 1, 'persisted': True, 'receipt_id': receipt, 'lead_id': payload['lead_id'], 'action': action}


def _email_hold_snapshot(connection, tenant, lead_id):
    import hashlib
    import json
    totals = connection.execute("SELECT count(*) AS count,max(rowid) AS through_seq,coalesce(max(email_reply_is_stop(json_extract(payload,'$.text'))),0) AS stopped,coalesce(sum(state<>'applied'),0) AS pending FROM inbound_email WHERE tenant=? AND lead_id=?", (tenant, lead_id)).fetchone()
    if not totals['count']:
        return None
    cutoff = connection.execute("SELECT through_seq FROM email_reply_cutoffs WHERE tenant=? AND lead_id=?", (tenant, lead_id)).fetchone()
    cutoff = cutoff['through_seq'] if cutoff else 0
    rows = connection.execute("SELECT i.rowid AS seq,i.id,i.payload,t.email FROM inbound_email i LEFT JOIN email_threads t ON t.tenant=i.tenant AND t.lead_id=i.lead_id AND t.token=json_extract(i.payload,'$.thread_token') WHERE i.tenant=? AND i.lead_id=? ORDER BY i.rowid DESC LIMIT 501", (tenant, lead_id)).fetchall()
    latest = rows[0]
    state = {'tenant': tenant, 'lead_id': lead_id, 'through_seq': totals['through_seq'], 'count': totals['count'], 'stopped': bool(totals['stopped']), 'pending': totals['pending'], 'email': latest['email'], 'cutoff': cutoff, 'reply_ids': sorted(row['id'] for row in rows)}
    state['fingerprint'] = hashlib.sha256(json.dumps(state, sort_keys=True, separators=(',', ':')).encode()).hexdigest()
    state['text'] = json.loads(latest['payload'])['text'][:1000]
    state['paused'] = state['through_seq'] > cutoff
    state['can_resume'] = state['paused'] and not state['stopped'] and not state['pending'] and state['count'] <= 500 and bool(state['email'])
    review = connection.execute("SELECT state,error FROM email_resume_reviews WHERE tenant=? AND lead_id=? AND through_seq=? ORDER BY created DESC LIMIT 1", (tenant, lead_id, state['through_seq'])).fetchone()
    state['review_state'] = review['state'] if review else None
    state['error'] = review['error'] if review else None
    return state


def list_email_reply_holds(page=1):
    if type(page) is not int or not 1 <= page <= 100000:
        raise ValueError('Bounded review page required')
    tenant = os.environ.get('TENANT_ID', '00000000-0000-0000-0000-000000000001')
    with _workflow_journal() as connection:
        leads = connection.execute("SELECT lead_id FROM inbound_email i WHERE tenant=? GROUP BY lead_id HAVING max(rowid)>coalesce((SELECT through_seq FROM email_reply_cutoffs c WHERE c.tenant=i.tenant AND c.lead_id=i.lead_id),0) ORDER BY min(created),lead_id LIMIT 50 OFFSET ?", (tenant, (page-1)*50)).fetchall()
        items = [_email_hold_snapshot(connection, tenant, row['lead_id']) for row in leads]
    for item in items:
        if local_lead_phone_suppressed(item['lead_id']):
            item['stopped'] = True
            item['can_resume'] = False
    return {'items': [{key: value for key, value in item.items() if key not in {'tenant', 'reply_ids', 'cutoff'}} for item in items], 'page': page}


def _apply_email_resumption(identity):
    import json
    import time
    tenant = os.environ.get('TENANT_ID', '00000000-0000-0000-0000-000000000001')
    with _workflow_journal() as connection:
        connection.execute('BEGIN IMMEDIATE')
        row = connection.execute("SELECT * FROM email_resume_reviews WHERE id=? AND tenant=?", (identity, tenant)).fetchone()
        if row is None or row['state'] != 'pending':
            return
        review = dict(row)
        snapshot = _email_hold_snapshot(connection, tenant, row['lead_id'])
        if row['attempts'] >= 30 or time.time()-row['created'] > 86400:
            connection.execute("UPDATE email_resume_reviews SET state='requires_review',error='retry_budget_exhausted' WHERE id=? AND state='pending'", (identity,))
            return
        expected_ids = json.loads(row['reply_ids'])
        if not snapshot or snapshot['stopped'] or snapshot['pending'] or snapshot['reply_ids'] != expected_ids or snapshot['through_seq'] != row['through_seq'] or snapshot['email'] != row['email']:
            connection.execute("UPDATE email_resume_reviews SET state='requires_review',error='reply_evidence_changed' WHERE id=? AND state='pending'", (identity,))
            return
        connection.execute("UPDATE email_resume_reviews SET attempts=attempts+1 WHERE id=? AND state='pending'", (identity,))
    try:
        if local_lead_phone_suppressed(review['lead_id']) or email_address_is_suppressed(review['email']):
            raise ValueError('Email address remains suppressed')
        receipt = _get_client().rpc('resume_reviewed_email', {'p_id': identity, 'p_tenant': tenant, 'p_lead': review['lead_id'], 'p_actor': review['actor_id'], 'p_reason': review['reason'], 'p_email': review['email'], 'p_replies': expected_ids, 'p_fingerprint': review['fingerprint']}).execute().data
        if receipt != identity:
            raise RuntimeError('Source resumption receipt not confirmed')
        with _workflow_journal() as connection:
            connection.execute('BEGIN IMMEDIATE')
            current = connection.execute("SELECT state FROM email_resume_reviews WHERE id=? AND tenant=?", (identity, tenant)).fetchone()
            if current is None or current['state'] != 'pending':
                return
            latest = _email_hold_snapshot(connection, tenant, review['lead_id'])
            if local_lead_phone_suppressed(review['lead_id']) or not latest or latest['stopped'] or latest['pending'] or latest['through_seq'] != review['through_seq'] or latest['reply_ids'] != expected_ids or latest['email'] != review['email']:
                connection.execute("UPDATE email_resume_reviews SET state='requires_review',error='reply_evidence_changed' WHERE id=? AND state='pending'", (identity,))
                return
            connection.execute("INSERT INTO email_reply_cutoffs(tenant,lead_id,through_seq,request_id) VALUES(?,?,?,?) ON CONFLICT(tenant,lead_id) DO UPDATE SET through_seq=max(email_reply_cutoffs.through_seq,excluded.through_seq),request_id=excluded.request_id", (tenant, review['lead_id'], review['through_seq'], identity))
            connection.execute("UPDATE email_resume_reviews SET state='applied',error=NULL WHERE id=? AND state='pending'", (identity,))
    except Exception as error:
        with _workflow_journal() as connection:
            connection.execute("UPDATE email_resume_reviews SET state=?,error=? WHERE id=? AND state='pending'", ('requires_review' if isinstance(error, ValueError) or getattr(error, 'code', None) == 'P0001' else 'pending', type(error).__name__, identity))
        logger.warning('email_resume_pending request_id={} type={}', identity, type(error).__name__)


def review_email_resumption(lead_id, body):
    import hashlib
    import json
    import time
    from uuid import UUID
    if not isinstance(body, dict) or set(body) != {'request_id', 'actor_id', 'reason', 'fingerprint'}:
        raise ValueError('Explicit operator review required')
    identity, actor = str(UUID(body['request_id'])), str(UUID(body['actor_id']))
    UUID(lead_id)
    if not isinstance(body['reason'], str) or not 10 <= len(body['reason'].strip()) <= 1000 or not isinstance(body['fingerprint'], str) or not re.fullmatch('[0-9a-f]{64}', body['fingerprint']):
        raise ValueError('Review reason and current fingerprint required')
    tenant = os.environ.get('TENANT_ID', '00000000-0000-0000-0000-000000000001')
    decision = hashlib.sha256(json.dumps({'lead_id': lead_id, **body}, sort_keys=True, separators=(',', ':')).encode()).hexdigest()
    with _workflow_journal() as connection:
        connection.execute('BEGIN IMMEDIATE')
        existing = connection.execute('SELECT * FROM email_resume_reviews WHERE id=?', (identity,)).fetchone()
        if existing:
            if existing['tenant'] != tenant or existing['lead_id'] != lead_id or existing['fingerprint'] != decision:
                raise ValueError('Conflicting reviewed resumption replay')
        else:
            snapshot = _email_hold_snapshot(connection, tenant, lead_id)
            if not snapshot or not snapshot['can_resume'] or snapshot['fingerprint'] != body['fingerprint']:
                raise ValueError('New reply review required; STOP cannot be resumed')
            connection.execute("INSERT INTO email_resume_reviews(id,tenant,lead_id,fingerprint,through_seq,view_fingerprint,actor_id,reason,email,reply_ids,created) VALUES(?,?,?,?,?,?,?,?,?,?,?)", (identity, tenant, lead_id, decision, snapshot['through_seq'], body['fingerprint'], actor, body['reason'].strip(), snapshot['email'], json.dumps(snapshot['reply_ids']), time.time()))
    _apply_email_resumption(identity)
    with _workflow_journal() as connection:
        state = connection.execute('SELECT state FROM email_resume_reviews WHERE id=? AND tenant=?', (identity, tenant)).fetchone()['state']
    return {'schema_version': 1, 'persisted': True, 'request_id': identity, 'lead_id': lead_id, 'state': state}


def recover_email_resumptions(limit=20):
    if type(limit) is not int or not 1 <= limit <= 100:
        raise ValueError('Bounded resumption recovery required')
    tenant = os.environ.get('TENANT_ID', '00000000-0000-0000-0000-000000000001')
    with _workflow_journal() as connection:
        rows = connection.execute("SELECT id FROM email_resume_reviews WHERE tenant=? AND state='pending' ORDER BY created LIMIT ?", (tenant, limit)).fetchall()
    for row in rows:
        _apply_email_resumption(row['id'])
    return {'processed': len(rows)}


@contextmanager
def _delivery_journal():
    from pathlib import Path
    connection = _private_journal_connection(Path(os.environ.get('COMMUNICATION_JOURNAL_PATH', '/data/sophia/communications.sqlite3')), (
        'CREATE TABLE IF NOT EXISTS delivery_events (tenant TEXT NOT NULL,id TEXT NOT NULL,payload TEXT NOT NULL,state TEXT NOT NULL DEFAULT \'pending\',created REAL NOT NULL,error TEXT,PRIMARY KEY(tenant,id))',
        'CREATE TABLE IF NOT EXISTS email_blocks (tenant TEXT NOT NULL,email TEXT NOT NULL,PRIMARY KEY(tenant,email))',
        'CREATE INDEX IF NOT EXISTS delivery_events_pending ON delivery_events(tenant,state,created)',
        'CREATE TABLE IF NOT EXISTS delivery_attempts (tenant TEXT NOT NULL,id TEXT NOT NULL,attempted REAL NOT NULL,PRIMARY KEY(tenant,id))',
        'CREATE TABLE IF NOT EXISTS delivery_bindings (tenant TEXT NOT NULL,intent_id TEXT NOT NULL,lead_id TEXT NOT NULL,channel TEXT NOT NULL,recipient TEXT NOT NULL,PRIMARY KEY(tenant,intent_id))',
    ))
    try:
        with connection:
            yield connection
    finally:
        connection.close()


def bind_delivery_intent(identity, lead_id, channel, recipient):
    from uuid import UUID
    tenant = str(UUID(os.environ.get('TENANT_ID', '00000000-0000-0000-0000-000000000001')))
    lead = str(UUID(lead_id)) if lead_id else ''
    if channel not in {'email', 'sms'} or not re.fullmatch('[a-f0-9]{64}', identity):
        raise ValueError('Canonical delivery binding required')
    recipient = recipient.strip().lower() if channel == 'email' else recipient
    with _delivery_journal() as connection:
        connection.execute('BEGIN IMMEDIATE')
        existing = connection.execute('SELECT lead_id,channel,recipient FROM delivery_bindings WHERE tenant=? AND intent_id=?', (tenant, identity)).fetchone()
        if existing and tuple(existing) != (lead, channel, recipient):
            raise ValueError('Delivery binding conflict')
        connection.execute('INSERT OR IGNORE INTO delivery_bindings VALUES (?,?,?,?,?)', (tenant, identity, lead, channel, recipient))


def stage_delivery_events(events):
    import json
    import time
    tenant = os.environ.get('TENANT_ID', '00000000-0000-0000-0000-000000000001')
    with _delivery_journal() as connection:
        connection.execute('BEGIN IMMEDIATE')
        for identity, payload in events:
            raw = json.dumps(payload, sort_keys=True, separators=(',', ':'))
            existing = connection.execute('SELECT payload FROM delivery_events WHERE tenant=? AND id=?', (tenant, identity)).fetchone()
            if existing and existing['payload'] != raw:
                raise ValueError('Delivery event identity conflict')
            connection.execute('INSERT OR IGNORE INTO delivery_events(tenant,id,payload,created) VALUES (?,?,?,?)', (tenant, identity, raw, time.time()))
            if payload['channel'] == 'email' and payload['status'] in {'unsubscribe', 'group_unsubscribe', 'spamreport', 'bounce', 'dropped'}:
                connection.execute('INSERT OR IGNORE INTO email_blocks(tenant,email) VALUES (?,?)', (tenant, payload['recipient']))


def recover_delivery_events(limit=100):
    import json
    import time
    tenant = os.environ.get('TENANT_ID', '00000000-0000-0000-0000-000000000001')
    with _delivery_journal() as connection:
        rows = connection.execute("SELECT e.id,e.payload FROM delivery_events e LEFT JOIN delivery_attempts a ON a.tenant=e.tenant AND a.id=e.id WHERE e.tenant=? AND e.state='pending' ORDER BY coalesce(a.attempted,0),e.created LIMIT ?", (tenant, min(max(limit, 1), 1000))).fetchall()
    synced = 0
    for row in rows:
        with _delivery_journal() as connection:
            connection.execute('INSERT INTO delivery_attempts VALUES (?,?,?) ON CONFLICT(tenant,id) DO UPDATE SET attempted=excluded.attempted', (tenant, row['id'], time.time()))
        payload = json.loads(row['payload'])
        try:
            binding = None
            with _communication_journal() as connection:
                intents = connection.execute("SELECT id,payload FROM message_intents WHERE state='accepted' AND receipt=?", (payload['message_id'],)).fetchall()
            with _delivery_journal() as connection:
                if payload.get('intent_id'):
                    binding = connection.execute('SELECT * FROM delivery_bindings WHERE tenant=? AND intent_id=?', (tenant, payload['intent_id'])).fetchone()
                if binding is None:
                    for intent in intents:
                        original = json.loads(intent['payload'])
                        if original[0] == tenant and original[1] == payload['channel'] and original[2].strip().lower() == payload['recipient'].strip().lower():
                            binding = connection.execute('SELECT * FROM delivery_bindings WHERE tenant=? AND intent_id=?', (tenant, intent['id'])).fetchone()
                            if binding is None:
                                binding = {'intent_id': intent['id'], 'channel': original[1], 'recipient': original[2], 'lead_id': original[5]}
                            break
            if not binding or binding['channel'] != payload['channel'] or binding['recipient'].strip().lower() != payload['recipient'].strip().lower():
                raise RuntimeError('Delivery binding unavailable')
            params = {'p_tenant': tenant, 'p_id': row['id'], 'p_intent': binding['intent_id'], 'p_lead': binding['lead_id'] or None, 'p_payload': payload}
            result = _get_client().rpc('apply_delivery_event', params).execute().data
            if result != row['id']:
                raise RuntimeError('Delivery event persistence unconfirmed')
            with _delivery_journal() as connection:
                connection.execute("UPDATE delivery_events SET state='synced',error=NULL WHERE tenant=? AND id=?", (tenant, row['id']))
            synced += 1
        except Exception as error:
            with _delivery_journal() as connection:
                connection.execute('UPDATE delivery_events SET error=? WHERE tenant=? AND id=?', (type(error).__name__, tenant, row['id']))
    return {'synced': synced, **delivery_event_health()}


def delivery_event_health():
    import time
    tenant = os.environ.get('TENANT_ID', '00000000-0000-0000-0000-000000000001')
    with _delivery_journal() as connection:
        row = connection.execute("SELECT count(*) AS pending,min(created) AS oldest FROM delivery_events WHERE tenant=? AND state='pending'", (tenant,)).fetchone()
        total = connection.execute('SELECT count(*) FROM delivery_events WHERE tenant=?', (tenant,)).fetchone()[0]
    return {'pending': row['pending'], 'oldest_pending_seconds': max(0, int(time.time() - row['oldest'])) if row['oldest'] else 0, 'received': total, 'scope': 'persisted_provider_events_not_delivery_without_receipts'}


RENTCAST_HARD_CAP = 50


def _tenant_id() -> str:
    return os.environ.get('TENANT_ID', '00000000-0000-0000-0000-000000000001')


def reserve_rentcast_call(property_id: str | None, cap: int) -> int | None:
    bounded = max(0, min(int(cap), RENTCAST_HARD_CAP))
    response = _get_client().rpc('reserve_rentcast_call', {'p_tenant': _tenant_id(), 'p_property': property_id, 'p_cap': bounded}).execute()
    value = response.data
    return int(value) if isinstance(value, int) and not isinstance(value, bool) else None


def finish_rentcast_call(call_id: int, http_status: int | None, outcome: str) -> None:
    _get_client().rpc('finish_rentcast_call', {'p_id': call_id, 'p_http_status': http_status, 'p_outcome': outcome}).execute()


def rentcast_usage() -> dict:
    data = _get_client().rpc('rentcast_usage', {}).execute().data
    if not isinstance(data, dict) or not isinstance(data.get('used'), int):
        raise RuntimeError('RentCast usage unavailable')
    return data


def rentcast_candidates(limit: int) -> list[dict]:
    rows = (
        _get_client().table('properties')
        .select('id,address,city,state,zip,beds,baths,sqft,property_type,land_use,distress_score,deal_viable,arv_confidence,lead_id')
        .is_('estimated_arv', 'null')
        .order('distress_score', desc=True)
        .limit(1000)
        .execute().data or []
    )
    linked = {row['property_id'] for row in _scan_rows('leads', 'property_id') if row.get('property_id')}
    eligible = [row for row in rows if (row.get('id') in linked or row.get('lead_id')) and row.get('address') and row.get('city') and row.get('deal_viable') is not False and row.get('arv_confidence') != 'rentcast_no_data']
    return eligible[:limit]


def mark_rentcast_no_data(property_id: str) -> None:
    _get_client().table('properties').update({'arv_confidence': 'rentcast_no_data'}).eq('id', property_id).execute()


def save_rentcast_valuation(property_id: str, data: dict) -> int:
    def cents(value):
        if isinstance(value, bool) or not isinstance(value, (int, float)) or value <= 0:
            return None
        return int(round(value * 100))
    arv = cents(data.get('price'))
    require_price_cents('estimated_arv', arv)
    if not arv:
        raise ValueError('RentCast returned no usable price')
    mao = max(0, arv * 70 // 100 - 2500000)
    require_price_cents('mao', mao)
    retrieved = datetime.now(timezone.utc).isoformat()
    comparables = [item for item in (data.get('comparables') or []) if isinstance(item, dict)]
    from backend.scout.scorer import rescore_with_arv
    current = (_get_client().table('properties').select('motivation_score,move_score,equity_pct,free_and_clear,distress_type,property_type,land_use,year_built,last_list_price').eq('id', property_id).limit(1).execute().data or [{}])[0]
    _get_client().table('properties').update({
        **rescore_with_arv(current, arv),
        'estimated_arv': arv,
        'mao': mao,
        'arv_confidence': 'rentcast_avm',
        'valuation_diagnostic': {
            'method': 'rentcast_avm', 'basis': 'listing_prices_not_recorded_sales', 'arv_cents': arv,
            'low_cents': cents(data.get('priceRangeLow')), 'high_cents': cents(data.get('priceRangeHigh')),
            'comp_count': len(comparables), 'observed_at': retrieved, 'quote_authorized': False, 'offer_authorized': False,
        },
    }).eq('id', property_id).execute()
    from backend.comps.provenance import license_tier_for

    rows = []
    for item in comparables:
        reference = str(item.get('id') or item.get('formattedAddress') or '')[:300]
        if not reference:
            continue
        rows.append({
            'tenant_id': _tenant_id(), 'subject_property_id': property_id, 'source': 'rentcast', 'source_ref': reference, 'retrieved_at': retrieved,
            'license_tier': license_tier_for('rentcast'),
            'comp_kind': 'listing', 'address': item.get('formattedAddress'), 'list_price_cents': cents(item.get('price')),
            'listing_status': item.get('status'), 'listing_type': item.get('listingType'),
            'listed_date': (item.get('listedDate') or '')[:10] or None, 'removed_date': (item.get('removedDate') or '')[:10] or None,
            'beds': item.get('bedrooms'), 'baths': item.get('bathrooms'), 'sqft': item.get('squareFootage'),
            'year_built': item.get('yearBuilt'), 'distance_miles': item.get('distance'), 'correlation': item.get('correlation'),
        })
    if rows:
        _get_client().table('comps').upsert(rows, on_conflict='subject_property_id,source,source_ref').execute()
    return len(rows)


REALTYAPI_HARD_CAP = 250
REALTYAPI_SKIP_LABELS = ('realtyapi_no_data', 'realtyapi_thin_comps')


def reserve_realtyapi_call(property_id: str | None, search_zip: str, cap: int) -> int | None:
    bounded = max(0, min(int(cap), REALTYAPI_HARD_CAP))
    response = _get_client().rpc('reserve_realtyapi_call', {'p_tenant': _tenant_id(), 'p_property': property_id, 'p_zip': search_zip, 'p_cap': bounded}).execute()
    value = response.data
    return int(value) if isinstance(value, int) and not isinstance(value, bool) else None


def finish_realtyapi_call(call_id: int, http_status: int | None, outcome: str) -> None:
    _get_client().rpc('finish_realtyapi_call', {'p_id': call_id, 'p_http_status': http_status, 'p_outcome': outcome}).execute()


def realtyapi_usage() -> dict:
    data = _get_client().rpc('realtyapi_usage', {}).execute().data
    if not isinstance(data, dict) or not isinstance(data.get('used'), int):
        raise RuntimeError('RealtyAPI usage unavailable')
    return data


def realtyapi_candidates(limit: int) -> list[dict]:
    rows = (
        _get_client().table('properties')
        .select('id,address,city,state,zip,beds,baths,sqft,property_type,land_use,distress_score,deal_viable,arv_confidence')
        .is_('estimated_arv', 'null')
        .order('distress_score', desc=True)
        .limit(1000)
        .execute().data or []
    )
    eligible = [
        row for row in rows
        if row.get('deal_viable') is True and row.get('address') and re.fullmatch(r'\d{5}', str(row.get('zip') or '').strip()[:5] or 'x')
        and isinstance(row.get('sqft'), int) and row['sqft'] > 0 and row.get('arv_confidence') not in REALTYAPI_SKIP_LABELS
    ]
    return eligible[:limit]


def mark_realtyapi_result(property_id: str, label: str) -> None:
    if label not in REALTYAPI_SKIP_LABELS:
        raise ValueError('Invalid RealtyAPI label')
    _get_client().table('properties').update({'arv_confidence': label}).eq('id', property_id).execute()


def save_realtyapi_valuation(property_id: str, valuation: dict, comps: list[dict]) -> int:
    from backend.comps.provenance import license_tier_for
    arv = valuation.get('arv')
    mao = valuation.get('mao')
    if isinstance(arv, bool) or not isinstance(arv, int) or arv <= 0:
        raise ValueError('RealtyAPI valuation has no usable ARV')
    require_price_cents('estimated_arv', arv)
    if isinstance(mao, bool) or not isinstance(mao, int) or mao != max(0, arv * 70 // 100 - 2500000):
        mao = max(0, arv * 70 // 100 - 2500000)
    require_price_cents('mao', mao)
    retrieved = datetime.now(timezone.utc).isoformat()
    from backend.scout.scorer import rescore_with_arv
    current = (_get_client().table('properties').select('motivation_score,move_score,equity_pct,free_and_clear,distress_type,property_type,land_use,year_built').eq('id', property_id).limit(1).execute().data or [{}])[0]
    _get_client().table('properties').update({
        **rescore_with_arv(current, arv),
        'estimated_arv': arv,
        'mao': mao,
        'arv_confidence': f"realtyapi_{valuation.get('confidence', 'low')}",
        'valuation_diagnostic': {
            'method': 'realtyapi_redfin_sold_comps', 'basis': 'recorded_sales_same_zip', 'arv_cents': arv, 'mao_cents': mao,
            'comp_count': valuation.get('comp_count'), 'price_per_sqft_cents': valuation.get('price_per_sqft'),
            'price_variance': valuation.get('price_variance'), 'comp_strength': valuation.get('comp_strength'),
            'sold_window': valuation.get('sold_window'), 'observed_at': retrieved, 'quote_authorized': False, 'offer_authorized': False,
        },
    }).eq('id', property_id).execute()
    rows = []
    for comp in comps:
        reference = str(comp.get('sale_id') or comp.get('address') or '')[:300]
        price = comp.get('sold_price')
        sqft = comp.get('sqft')
        if not reference or not isinstance(price, int) or price <= 0:
            continue
        price_cents = price * 100
        rows.append({
            'tenant_id': _tenant_id(), 'subject_property_id': property_id, 'source': 'realtyapi_redfin', 'source_ref': reference, 'retrieved_at': retrieved,
            'comp_kind': 'sale', 'address': comp.get('address'), 'sold_price': price_cents, 'sold_date': comp.get('sold_date'),
            'beds': comp.get('beds'), 'baths': comp.get('baths'), 'sqft': sqft, 'year_built': comp.get('year_built'),
            'price_per_sqft': price_cents // sqft if isinstance(sqft, int) and sqft > 0 else None, 'distance_miles': comp.get('distance_miles'),
            'license_tier': license_tier_for('realtyapi_redfin'),
        })
    if rows:
        _get_client().table('comps').upsert(rows, on_conflict='subject_property_id,source,source_ref').execute()
    return len(rows)


MAIL_LIST_LIMIT = 2000


def mail_list(priced_only: bool) -> list[dict]:
    leads = [row for row in _scan_rows('leads', 'id,property_id,owner_name,opted_out,ownership_denied') if row.get('property_id') and not row.get('opted_out') and not row.get('ownership_denied')]
    by_property = {row['property_id']: row for row in leads}
    properties = _scan_rows('properties', 'id,address,city,state,zip,owner_name,owner_mailing_address,owner_mailing_city,owner_mailing_state,owner_mailing_zip,estimated_arv,mao,arv_confidence,distress_type,distress_score,deal_viable')
    rows = []
    for prop in properties:
        lead = by_property.get(prop.get('id'))
        if not lead or prop.get('deal_viable') is False or not (prop.get('owner_mailing_address') or '').strip():
            continue
        priced = isinstance(prop.get('estimated_arv'), int) and prop['estimated_arv'] > 0 and prop.get('arv_confidence') not in (None, 'needs_comps')
        if priced_only and not priced:
            continue
        rows.append({
            'lead_id': lead['id'], 'owner_name': lead.get('owner_name') or prop.get('owner_name'),
            'mailing_address': prop.get('owner_mailing_address'), 'mailing_city': prop.get('owner_mailing_city'),
            'mailing_state': prop.get('owner_mailing_state'), 'mailing_zip': prop.get('owner_mailing_zip'),
            'property_address': prop.get('address'), 'property_city': prop.get('city'), 'property_zip': prop.get('zip'),
            'value_cents': prop['estimated_arv'] if priced else None, 'mao_cents': prop.get('mao') if priced else None,
            'value_source': prop.get('arv_confidence') if priced else None,
            'distress_type': prop.get('distress_type'), 'distress_score': prop.get('distress_score'),
        })
    rows.sort(key=lambda row: -(row['distress_score'] or 0))
    return rows[:MAIL_LIST_LIMIT]


def _scan_rows(table: str, columns: str, page: int = 1000, limit: int = 50000) -> list[dict]:
    rows = []
    for start in range(0, limit, page):
        batch = _get_client().table(table).select(columns).range(start, start + page - 1).execute().data or []
        rows.extend(batch)
        if len(batch) < page:
            break
    return rows


def _rentcast_usage_or_none() -> dict | None:
    try:
        usage = rentcast_usage()
    except Exception:
        return None
    return {'used': usage['used'], 'hard_cap': usage.get('hard_cap', RENTCAST_HARD_CAP), 'window_days': usage.get('window_days', 31)}


def data_quality_report() -> dict:
    properties = _scan_rows('properties', 'id,distress_type,estimated_arv,arv_confidence,assessed_total_value')
    leads = _scan_rows('leads', 'id,owner_phone,call_brief_generated_at')
    comps = _get_client().table('comps').select('id', count='exact').limit(1).execute()
    by_type = {}
    assessed_based = 0
    for row in properties:
        kind = row.get('distress_type') or 'unknown'
        bucket = by_type.setdefault(kind, {'properties': 0, 'with_comp_arv': 0, 'needs_comps': 0})
        bucket['properties'] += 1
        arv = row.get('estimated_arv')
        assessed = row.get('assessed_total_value')
        if arv and assessed and abs(arv - round(assessed / 0.8)) <= 1:
            assessed_based += 1
        if arv and row.get('arv_confidence') not in (None, 'needs_comps'):
            bucket['with_comp_arv'] += 1
        else:
            bucket['needs_comps'] += 1
    return {
        'schema_version': 1,
        'generated_at': datetime.now(timezone.utc).isoformat(),
        'properties': len(properties),
        'properties_with_comp_arv': sum(item['with_comp_arv'] for item in by_type.values()),
        'properties_needing_comps': sum(item['needs_comps'] for item in by_type.values()),
        'assessed_based_arv': assessed_based,
        'comps_rows': comps.count or 0,
        'leads': len(leads),
        'leads_with_phone': sum(1 for row in leads if (row.get('owner_phone') or '').strip()),
        'leads_with_bob_brief': sum(1 for row in leads if row.get('call_brief_generated_at')),
        'rentcast': _rentcast_usage_or_none(),
        'by_distress_type': dict(sorted(by_type.items(), key=lambda item: -item[1]['properties'])),
    }


def delivery_overview():
    response =_get_client().table('provider_delivery_messages').select('intent_id,lead_id,channel,delivery_status,opened,clicked,suppressed,updated_at').eq('tenant_id', os.environ.get('TENANT_ID', '00000000-0000-0000-0000-000000000001')).order('updated_at', desc=True).limit(100).execute()
    return {'schema_version': 1, 'tenant_id': os.environ.get('TENANT_ID', '00000000-0000-0000-0000-000000000001'), 'inventory': message_inventory_health(), 'journal': delivery_event_health(), 'messages': response.data or [], 'limit': 100, 'scope': 'provider_receipts_not_human_read_or_seller_acceptance'}


def provider_email_opted_out(email):
    if not isinstance(email, str) or not email.strip():
        return False
    tenant = os.environ.get('TENANT_ID', '00000000-0000-0000-0000-000000000001')
    with _delivery_journal() as connection:
        return connection.execute("SELECT 1 FROM delivery_events WHERE tenant=? AND json_extract(payload,'$.channel')='email' AND json_extract(payload,'$.recipient')=? AND json_extract(payload,'$.status') IN ('unsubscribe','group_unsubscribe','spamreport') LIMIT 1", (tenant, email.strip().lower())).fetchone() is not None


def stage_message_acceptances(limit=100):
    import hashlib
    import json
    if type(limit) is not int or not 1 <= limit <= 1000:
        raise ValueError('Bounded acceptance recovery required')
    tenant = os.environ.get('TENANT_ID', '00000000-0000-0000-0000-000000000001')
    with _communication_journal() as connection:
        connection.execute('BEGIN IMMEDIATE')
        legacy = connection.execute("SELECT id,receipt FROM message_intents WHERE state='accepted' AND json_valid(payload) AND json_extract(payload,'$[0]')=? AND id NOT IN (SELECT intent_id FROM message_acceptances WHERE tenant=?) LIMIT ?", (tenant, tenant, limit)).fetchall()
        for row in legacy:
            if isinstance(row['receipt'], str) and 0 < len(row['receipt']) <= 512:
                connection.execute('INSERT OR IGNORE INTO message_acceptances(tenant,intent_id,receipt) VALUES (?,?,?)', (tenant, row['id'], row['receipt']))
        rows = connection.execute("SELECT a.intent_id,a.receipt,a.accepted_at,i.payload FROM message_acceptances a JOIN message_intents i ON i.id=a.intent_id WHERE a.tenant=? AND a.state='pending' ORDER BY a.accepted_at,a.intent_id LIMIT ?", (tenant, limit)).fetchall()
    staged = 0
    for row in rows:
        original = json.loads(row['payload'])
        if len(original) != 6 or original[0] != tenant or original[1] not in {'sms', 'email'}:
            raise ValueError('Invalid accepted message provenance')
        identity = hashlib.sha256(('acceptance:' + tenant + ':' + row['intent_id']).encode()).hexdigest()
        payload = {'channel': original[1], 'message_id': row['receipt'], 'recipient': original[2].strip().lower() if original[1] == 'email' else original[2], 'status': 'accepted', 'intent_id': row['intent_id'], 'origin': 'provider_acceptance', 'accepted_at': row['accepted_at']}
        stage_delivery_events([(identity, payload)])
        with _communication_journal() as connection:
            connection.execute("UPDATE message_acceptances SET state='staged' WHERE tenant=? AND intent_id=?", (tenant, row['intent_id']))
        staged += 1
    return {'staged': staged, **message_inventory_health()}


def message_inventory_health():
    tenant = os.environ.get('TENANT_ID', '00000000-0000-0000-0000-000000000001')
    with _communication_journal() as connection:
        rows = connection.execute("SELECT state,count(*) AS total FROM message_intents WHERE json_valid(payload) AND json_extract(payload,'$[0]')=? GROUP BY state", (tenant,)).fetchall()
        pending = connection.execute("SELECT count(*) FROM message_acceptances WHERE tenant=? AND state='pending'", (tenant,)).fetchone()[0]
        tracked = connection.execute('SELECT count(*) FROM message_acceptances WHERE tenant=?', (tenant,)).fetchone()[0]
    counts = {row['state']: row['total'] for row in rows}
    accepted = counts.get('accepted', 0)
    return {'accepted': accepted, 'uncertain_submission': counts.get('sending', 0), 'pending_projection': pending + max(0, accepted - tracked), 'scope': 'journaled_sms_and_email_not_calls_or_unjournaled_legacy_sends'}


def store_imported_lead_contacts(lead_id, phone=None, email=None):
    from uuid import UUID
    lead_id = str(UUID(lead_id))
    values = {'updated_at': datetime.now(timezone.utc).isoformat()}
    if phone:
        from backend.alerts.sms import _e164
        values['owner_phone'] = _e164(phone)
    if email:
        if not isinstance(email, str) or len(email) > 320 or not re.fullmatch(r'[^\s@]+@[^\s@]+\.[^\s@]+', email):
            raise ValueError('Valid imported email required')
        values['owner_email'] = email.strip().lower()
    if len(values) > 1:
        _get_client().table('leads').update(values).eq('id', lead_id).execute()


def claim_synthetic_harness_run(worker: str) -> dict | None:
    rows = _get_client().rpc("claim_synthetic_harness_run", {"p_worker": worker, "p_max_active_calls": 2}).execute().data or []
    return rows[0] if rows else None


def update_synthetic_harness_run(run_id: str, status: str | None, patch: dict) -> dict:
    if not is_uuid(run_id):
        raise ValueError("Harness run ID must be a UUID")
    row = _get_client().rpc("update_synthetic_harness_run", {"p_id": run_id, "p_status": status, "p_patch": patch}).execute().data
    if not row:
        raise RuntimeError("Harness run update was not confirmed")
    return row


def get_synthetic_harness_run(run_id: str) -> dict | None:
    if not is_uuid(run_id):
        return None
    row = _get_client().rpc("get_synthetic_harness_run", {"p_id": run_id}).execute().data
    return row if isinstance(row, dict) and row.get("id") else None


def synthetic_inbound_calls_since(since_iso: str) -> list[dict]:
    return _get_client().table("calls").select("id,signalwire_call_id,transcript,provider_status,duration_seconds,created_at").eq("direction", "inbound").gte("created_at", since_iso).order("created_at").limit(50).execute().data or []


def synthetic_call_markers_since(since_iso: str) -> dict:
    rows = _get_client().table("synthetic_harness_runs").select("id,result").eq("kind", "call").gte("created_at", since_iso).limit(200).execute().data or []
    return {row["id"]: (row.get("result") or {}).get("markers") or [] for row in rows}


def suppression_recorded_since(since_iso: str, call_sid: str | None = None, contact_point: str | None = None) -> bool:
    query = _get_client().table("suppression_events").select("id").gte("occurred_at", since_iso)
    if call_sid:
        query = query.eq("call_sid", call_sid)
    if contact_point:
        query = query.eq("contact_point", contact_point)
    return bool(query.limit(1).execute().data)


def harness_voicemail_already_placed(run_id: str) -> bool:
    rows = _get_client().table("synthetic_harness_runs").select("id,result").eq("kind", "voicemail").neq("id", run_id).limit(50).execute().data or []
    return any((row.get("result") or {}).get("call_sid") for row in rows)


def harness_call_evidence(call_sid: str) -> dict:
    client = _get_client()
    event = client.table("provider_call_events").select("outcome,duration_seconds").eq("call_sid", call_sid).limit(1).execute().data or []
    row = client.table("calls").select("id,transcript,provider_status,duration_seconds").eq("signalwire_call_id", call_sid).limit(1).execute().data or []
    return {"provider_event": event[0] if event else None, "call_row": row[0] if row else None}


def call_transcript(call_id: str) -> str:
    if not is_uuid(call_id):
        raise ValueError("Call ID must be a UUID")
    rows = _get_client().table("calls").select("transcript").eq("id", call_id).limit(1).execute().data or []
    return (rows[0].get("transcript") or "") if rows else ""
