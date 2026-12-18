import io
import re
import time
from typing import Any

import httpx
import pdfplumber
from bs4 import BeautifulSoup
from loguru import logger

from backend.scout.assessor_signals import apply_signals, owner_parcel_count


SJGOV_AUCTION_URL = "https://www.sjgov.org/department/ttc/tax/redemption/public-auction"
SJGOV_ANNOUNCEMENTS_URL = "https://www.sanjoaquin.gov/department/ttc/tax/general-tax/announcements"
SJMAP_QUERY_URL = "https://sjmap.org/server/rest/services/Apps/DistrictViewerSvc/MapServer/10/query"

_APN_PATTERN = re.compile(r"\b(\d{3})-(\d{3})-(\d{3})-(\d{3})\b")
_ENTRY_PATTERN = re.compile(r"\b(\d{3}-\d{3}-\d{3}-\d{3})\b([^$]*?)\$\s*((?:\d[\d ,]*)?\d\.\d{2})")
_SALE_DATE_PATTERN = re.compile(r"Tax Sale List\s*-\s*([A-Za-z]+)\s+(\d{1,2})(?:\s*-\s*\d{1,2})?,\s*(\d{4})")
_REQUEST_DELAY = 0.5
_MONTHS = {name: index for index, name in enumerate(("january", "february", "march", "april", "may", "june", "july", "august", "september", "october", "november", "december"), start=1)}

_HEADERS = {
    "User-Agent": "Mozilla/5.0 (Macintosh; Intel Mac OS X 10_15_7) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/120.0.0.0 Safari/537.36",
    "Accept": "text/html,application/xhtml+xml,application/xml;q=0.9,*/*;q=0.8",
}


def _absolute(href: str, base: str) -> str | None:
    if href.startswith("http"):
        return href
    if href.startswith("/"):
        return base + href
    return None


def _fetch_pdf_links(html: str, base: str = "https://www.sjgov.org", needles: tuple[str, ...] = ("auction-list",)) -> list[str]:
    soup = BeautifulSoup(html, "html.parser")
    links: list[str] = []
    for a in soup.find_all("a", href=True):
        href: str = a["href"]
        lowered = href.lower()
        if ".pdf" not in lowered or not any(needle in lowered for needle in needles):
            continue
        url = _absolute(href, base)
        if url and url not in links:
            links.append(url)
    return links


def map_apn(dashed: str) -> str | None:
    match = _APN_PATTERN.fullmatch(dashed or "")
    if not match:
        return None
    book, page, parcel, suffix = match.groups()
    if suffix != "000" or parcel[2] != "0":
        return None
    return book + page + parcel[:2]


def _cents(amount: str) -> int | None:
    digits = re.sub(r"[^\d.]", "", amount or "")
    if not re.fullmatch(r"\d+\.\d{2}", digits):
        return None
    cents = int(digits.replace(".", ""))
    return cents if cents > 0 else None


def parse_sale_date(text: str) -> str | None:
    match = _SALE_DATE_PATTERN.search(text or "")
    if not match:
        return None
    month = _MONTHS.get(match.group(1).lower())
    if not month:
        return None
    return f"{int(match.group(3)):04d}-{month:02d}-{int(match.group(2)):02d}"


def parse_tax_list(text: str, kind: str) -> list[dict[str, Any]]:
    sale_date = parse_sale_date(text) if kind == "auction" else None
    entries: list[dict[str, Any]] = []
    seen: set[str] = set()
    for line in (text or "").splitlines():
        for match in _ENTRY_PATTERN.finditer(line):
            dashed = match.group(1)
            if dashed in seen:
                continue
            tail = line[match.end():]
            following = _APN_PATTERN.search(tail)
            own_tail = tail[:following.start()] if following else tail
            if kind == "auction" and "redeemed" in own_tail.lower():
                seen.add(dashed)
                continue
            seen.add(dashed)
            entries.append({"apn": dashed, "kind": kind, "amount_cents": _cents(match.group(3)), "sale_date": sale_date})
    return entries


def _extract_text(pdf_bytes: bytes) -> str:
    try:
        with pdfplumber.open(io.BytesIO(pdf_bytes)) as pdf:
            return "\n".join(page.extract_text() or "" for page in pdf.pages)
    except Exception as e:
        logger.warning("pdf parse error={}", type(e).__name__)
        return ""


def _extract_apns_from_pdf(pdf_bytes: bytes) -> list[str]:
    return [entry["apn"] for entry in parse_tax_list(_extract_text(pdf_bytes), "default")]


def _fetch_parcel(apn_clean: str, client: httpx.Client) -> dict[str, Any] | None:
    if not isinstance(apn_clean, str) or not re.fullmatch(r'[0-9]{8}', apn_clean) or apn_clean == '00000000':
        return None
    params = {
        "where": f"APN='{apn_clean}'",
        "outFields": "*",
        "returnGeometry": "false",
        "f": "json",
        "resultRecordCount": 2,
    }
    try:
        resp = client.get(SJMAP_QUERY_URL, params=params, timeout=15)
        resp.raise_for_status()
        data = resp.json()
        features = data.get("features") or []
        if not isinstance(features, list) or len(features) != 1:
            logger.debug("sjmap no result apn={}", apn_clean)
            return None
        attrs = features[0].get("attributes")
        if not isinstance(attrs, dict) or attrs.get('APN') != apn_clean:
            return None
        return attrs
    except Exception as e:
        logger.warning("sjmap fetch failed apn={} error={}", apn_clean, str(e))
        return None


def _street_only(situs: str, city: str) -> str:
    text = re.sub(r"\s+", " ", situs or "").strip()
    if city and text.upper().endswith(" " + city.upper()):
        text = text[: -len(city) - 1].strip()
    return text


def _is_absentee(street: str, mailing: str) -> bool | None:
    if not street or not mailing:
        return None
    normal = lambda value: re.sub(r"[^A-Z0-9]", "", value.upper())
    return not normal(mailing).startswith(normal(street))


def _to_property(attrs: dict[str, Any], apn_clean: str, entry: dict[str, Any] | None = None) -> dict[str, Any]:
    land = attrs.get("LAND_VALUE")
    improvement = attrs.get("IMPROVEMENT_VALUE")
    known = all(type(value) is int and 0 <= value <= 10**12 for value in (land, improvement))
    assessed_cents = (land + improvement) * 100 if known else None

    apn_dash = (attrs.get("APN_DASH") or "").strip()
    apn_stored = apn_dash.replace("-", "").upper() if apn_dash else apn_clean.upper()
    if entry and entry.get("apn"):
        apn_stored = entry["apn"]

    city_raw = (attrs.get("SITUSCITYNAME") or "").strip().title() or None
    street = _street_only(attrs.get("SITUSADDRESS") or "", city_raw or "")
    address_raw = street.title() or None
    zip_raw = str(attrs.get("SITUSZIP") or "").strip()[:5] or None

    beds_raw = attrs.get("BEDROOMS")
    beds = int(beds_raw) if beds_raw else None

    whole = attrs.get("BATHROOM_WHOLE")
    half = attrs.get("BATHROOM_HALF")
    baths = (whole or 0) + 0.5 * (half or 0) if isinstance(whole, int) and whole > 0 else None

    sqft_raw = attrs.get("TOTALLIV_AREA")
    sqft = int(sqft_raw) if sqft_raw else None

    year_raw = attrs.get("YEAR_BUILT")
    year_built = int(year_raw) if year_raw and str(year_raw).strip().isdigit() and int(year_raw) > 1800 else None

    owner = (attrs.get("OWNENAME") or "").strip().title() or None
    mailing = (attrs.get("MAILADDRESS") or "").strip()
    mail_addr = mailing.title() or None

    prop = {
        "apn": apn_stored,
        "address": address_raw,
        "city": city_raw,
        "state": "CA",
        "zip": zip_raw,
        "county": "San Joaquin",
        "owner_name": owner,
        "owner_mailing_address": mail_addr,
        "assessed_total_value": assessed_cents,
        "year_built": year_built,
        "beds": beds,
        "baths": baths,
        "sqft": sqft,
        "distress_type": "tax_delinquent",
        "status": "new",
    }
    absentee = _is_absentee(street, mailing)
    if absentee is not None:
        prop["absentee_owner"] = absentee
    if entry:
        amount = entry.get("amount_cents")
        if entry.get("kind") == "auction":
            if entry.get("sale_date"):
                prop["auction_date"] = entry["sale_date"]
            if amount:
                prop["auction_opening_bid"] = amount
        elif amount:
            prop["tax_delinquent_amount"] = amount
    return prop


def collect_tax_entries(client: httpx.Client) -> list[dict[str, Any]]:
    sources = (
        (SJGOV_AUCTION_URL, "https://www.sjgov.org", ("auction-list",), "auction"),
        (SJGOV_ANNOUNCEMENTS_URL, "https://www.sanjoaquin.gov", ("property-tax-default",), "default"),
    )
    merged: dict[str, dict[str, Any]] = {}
    for page_url, base, needles, kind in sources:
        try:
            resp = client.get(page_url)
            resp.raise_for_status()
        except Exception as e:
            logger.error("tax list page fetch failed kind={} error={}", kind, type(e).__name__)
            continue
        links = _fetch_pdf_links(resp.text, base, needles)
        logger.info("tax list page kind={} pdf_links={}", kind, len(links))
        for pdf_url in links:
            try:
                pdf_resp = client.get(pdf_url, timeout=60)
                pdf_resp.raise_for_status()
            except Exception as e:
                logger.warning("tax list pdf fetch failed kind={} error={}", kind, type(e).__name__)
                continue
            entries = parse_tax_list(_extract_text(pdf_resp.content), kind)
            logger.info("tax list pdf kind={} entries={}", kind, len(entries))
            for entry in entries:
                if entry["apn"] not in merged or kind == "auction":
                    merged[entry["apn"]] = {**merged.get(entry["apn"], {}), **entry}
            time.sleep(_REQUEST_DELAY)
    return list(merged.values())


def scrape_tax_delinquent(limit: int | None = None) -> list[dict[str, Any]]:
    properties: list[dict[str, Any]] = []
    with httpx.Client(headers=_HEADERS, timeout=30, follow_redirects=True) as client:
        entries = collect_tax_entries(client)
        entries.sort(key=lambda entry: entry["kind"] != "auction")
        if limit is not None:
            entries = entries[:limit]
        logger.info("tax entries total={}", len(entries))
        unmapped = 0
        for i, entry in enumerate(entries):
            apn_clean = map_apn(entry["apn"])
            if not apn_clean:
                unmapped += 1
                continue
            attrs = _fetch_parcel(apn_clean, client)
            if attrs:
                prop = _to_property(attrs, apn_clean, entry)
                apply_signals(prop, attrs, owner_parcel_count(attrs.get("OWNENAME"), client, SJMAP_QUERY_URL))
                if prop.get("address"):
                    properties.append(prop)
            if i > 0 and i % 50 == 0:
                logger.info("sjmap progress {}/{}", i, len(entries))
            time.sleep(_REQUEST_DELAY)
    logger.info("scrape_tax_delinquent complete total={} unmapped={}", len(properties), unmapped)
    return properties

