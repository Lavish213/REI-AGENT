import os
import re
import time
from datetime import datetime

import httpx
from loguru import logger

NOTICE_SPLIT = re.compile(r"NOTICE\s+OF\s+TRUSTEE[’'`]?S?\s+SALE", re.IGNORECASE)
APN_LABELLED = re.compile(r"A\.?\s?P\.?\s?N\.?\s*(?:No\.?|#|Number)?\s*[:.]?\s*(\d{3}-\d{3}-\d{2})\b", re.IGNORECASE)
APN_ANY = re.compile(r"\b(\d{3}-\d{3}-\d{2})\b")
TS_NUMBER = re.compile(r"\bT\.?\s?S\.?\s*(?:No\.?|#|Number)\s*[:.]?\s*([A-Z0-9][A-Z0-9-]{2,30})", re.IGNORECASE)
SALE_DATE = re.compile(
    r"Date\s+(?:and\s+Time\s+)?of\s+Sale\s*[:.]?\s*"
    r"(\d{1,2}/\d{1,2}/\d{4}|(?:January|February|March|April|May|June|July|August|September|October|November|December)\s+\d{1,2},?\s+\d{4})",
    re.IGNORECASE,
)
AMOUNT = re.compile(r"(?:unpaid\s+balance|Amount\s+of\s+unpaid)[^$]{0,120}\$\s?([\d,]+(?:\.\d{2})?)", re.IGNORECASE)
ADDRESS = re.compile(
    r"(?:Street\s+Address|common\s+designation|Property\s+Address)[^:]{0,80}:\s*"
    r"(\d+[^,\n]{2,60}),\s*([A-Za-z .]{3,30}),?\s*(?:CA|California)\s*(\d{5})?",
    re.IGNORECASE,
)
_TAGS = re.compile(r"<[^>]+>")


def _date(text: str) -> str | None:
    cleaned = text.replace(",", "")
    for fmt in ("%m/%d/%Y", "%B %d %Y"):
        try:
            return datetime.strptime(cleaned, fmt).date().isoformat()
        except ValueError:
            continue
    return None


def _cents(text: str) -> int | None:
    try:
        value = round(float(text.replace(",", "")) * 100)
    except ValueError:
        return None
    return value if 0 < value <= 10**12 else None


def parse_notices(text: str) -> list[dict]:
    if not isinstance(text, str) or not text:
        return []
    text = _TAGS.sub(" ", text).replace("&nbsp;", " ")
    parts = NOTICE_SPLIT.split(text)[1:]
    out = []
    for body in parts:
        apn = APN_LABELLED.search(body) or APN_ANY.search(body)
        if not apn:
            continue
        notice = {"apn": apn.group(1).replace("-", "")}
        ts = TS_NUMBER.search(body)
        if ts:
            notice["ts_number"] = ts.group(1).upper()
        sale = SALE_DATE.search(body)
        if sale and _date(sale.group(1)):
            notice["sale_date"] = _date(sale.group(1))
        amount = AMOUNT.search(body)
        if amount and _cents(amount.group(1)):
            notice["unpaid_cents"] = _cents(amount.group(1))
        address = ADDRESS.search(body)
        if address:
            notice["address"] = " ".join(address.group(1).split()).title()
            notice["city"] = " ".join(address.group(2).split()).title()
            if address.group(3):
                notice["zip"] = address.group(3)
        out.append(notice)
    return out


def to_property(notice: dict, parcel_prop: dict | None, published_on: str) -> dict:
    prop = dict(parcel_prop or {})
    prop.setdefault("apn", notice["apn"])
    for key in ("address", "city", "zip"):
        if not prop.get(key) and notice.get(key):
            prop[key] = notice[key]
    prop.setdefault("state", "CA")
    prop.setdefault("county", "San Joaquin")
    prop["distress_type"] = "nts_filed"
    prop["nts_date"] = published_on
    if notice.get("sale_date"):
        prop["auction_date"] = notice["sale_date"]
    if notice.get("unpaid_cents"):
        prop["lien_amount"] = notice["unpaid_cents"]
    prop["status"] = "new"
    return prop


def configured_urls() -> list[str]:
    raw = os.environ.get("TRUSTEE_NOTICE_URLS", "")
    return [u.strip() for u in raw.split(",") if u.strip().startswith("https://")]


def run_trustee_notices(urls: list[str] | None = None, fetch=None, lookup=None) -> dict:
    from backend.scout.cron import merge_stored_rows, save_source
    from backend.scout.scorer import score_properties
    from backend.scout.sources import may_create_leads
    from backend.lib.db import get_lead_by_property, insert_lead, upsert_property

    urls = configured_urls() if urls is None else urls
    report = {"pages": 0, "notices": 0, "saved": 0, "leads": 0, "errors": 0}
    if not urls:
        logger.info("trustee_notices unconfigured")
        return report
    fetch = fetch or _fetch
    lookup = lookup or _lookup_parcel
    today = datetime.now().date().isoformat()
    notices = []
    for url in urls:
        try:
            notices += parse_notices(fetch(url))
            report["pages"] += 1
        except Exception as error:
            report["errors"] += 1
            logger.warning("trustee_notice_fetch_failed type={}", type(error).__name__)
    unique = {n["apn"]: n for n in notices}
    report["notices"] = len(unique)
    rows = [to_property(n, lookup(n["apn"]), today) for n in unique.values()]
    for prop in score_properties(merge_stored_rows(rows, "nots_newspaper")):
        try:
            property_id = upsert_property(prop)
            save_source(prop, property_id)
            report["saved"] += 1
            if get_lead_by_property(property_id):
                continue
            if may_create_leads("nots_newspaper", would_have=f"lead for apn={prop.get('apn')}") and insert_lead(property_id):
                report["leads"] += 1
        except Exception as error:
            report["errors"] += 1
            logger.warning("trustee_notice_save_failed type={}", type(error).__name__)
    logger.info("trustee_notices result={}", report)
    return report


def _fetch(url: str) -> str:
    resp = httpx.get(url, timeout=30, follow_redirects=True, headers={"User-Agent": "Mozilla/5.0"})
    resp.raise_for_status()
    time.sleep(1.0)
    return resp.text


def _lookup_parcel(apn: str) -> dict | None:
    from backend.scout.tax_scraper import _fetch_parcel, _to_property, _HEADERS
    with httpx.Client(headers=_HEADERS, timeout=30) as client:
        attrs = _fetch_parcel(apn, client)
    if not attrs:
        return None
    prop = _to_property(attrs, apn)
    prop.pop("distress_type", None)
    prop.pop("status", None)
    return prop
