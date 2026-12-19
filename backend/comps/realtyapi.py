import math
import os
import re
from datetime import datetime, timezone

import httpx
from loguru import logger

from backend.comps.calculator import calculate_arv
from backend.lib import db

BASE_URL = "https://redfin.realtyapi.io"
HARD_CAP = 250
MAX_BATCH = 100
DEFAULT_DAILY_LIMIT = 40
RESULT_COUNT = 350
WINDOWS = (("Last_6_Months", 183), ("Last_1_Year", 366))
MIN_COMPS = 4
MAX_COMPS = 8
SQFT_TOLERANCE = 0.20
MIN_ARV_CENTS = 5000000
MAX_ARV_CENTS = 300000000
_ERROR_MESSAGE = re.compile(r"^\s*(\d{3})\s*:")


class RealtyapiDisabled(Exception):
    pass


class BudgetExhausted(Exception):
    pass


class RealtyapiRejected(Exception):
    pass


def monthly_cap() -> int:
    try:
        configured = int(os.environ.get("REALTYAPI_MONTHLY_CAP", str(HARD_CAP)))
    except ValueError:
        return 0
    return max(0, min(configured, HARD_CAP))


def daily_limit() -> int:
    try:
        configured = int(os.environ.get("REALTYAPI_DAILY_LIMIT", str(DEFAULT_DAILY_LIMIT)))
    except ValueError:
        return 0
    return max(0, min(configured, MAX_BATCH))


def enabled() -> bool:
    return os.environ.get("REALTYAPI_ENABLED", "false").strip().lower() == "true" and bool(os.environ.get("REALTYAPI_API_KEY", "").strip())


def _number(value) -> float | None:
    if isinstance(value, bool):
        return None
    if isinstance(value, (int, float)):
        return float(value) if math.isfinite(value) and value > 0 else None
    if isinstance(value, str):
        digits = re.sub(r"[^\d.]", "", value)
        if not digits or digits.count(".") > 1:
            return None
        parsed = float(digits)
        return parsed if parsed > 0 else None
    if isinstance(value, dict):
        for key in ("amount", "value"):
            if key in value:
                return _number(value[key])
    return None


def _sold_date(value) -> str | None:
    if isinstance(value, dict):
        for key in ("lastSoldDate", "value", "date"):
            if key in value:
                return _sold_date(value[key])
        return None
    if isinstance(value, bool) or value is None:
        return None
    if isinstance(value, (int, float)) or (isinstance(value, str) and value.strip().isdigit()):
        stamp = float(value)
        if stamp > 1e11:
            stamp /= 1000
        try:
            return datetime.fromtimestamp(stamp, timezone.utc).date().isoformat()
        except (OverflowError, OSError, ValueError):
            return None
    if isinstance(value, str):
        text = value.strip()
        for parser in (lambda t: datetime.fromisoformat(t.replace("Z", "+00:00")), lambda t: datetime.strptime(t, "%m/%d/%Y"), lambda t: datetime.strptime(t, "%b %d, %Y")):
            try:
                return parser(text).date().isoformat()
            except ValueError:
                continue
    return None


def _results(body) -> list:
    if isinstance(body, list):
        return body
    if not isinstance(body, dict):
        return []
    for key in ("searchResults", "results", "homes"):
        if isinstance(body.get(key), list):
            return body[key]
    data = body.get("data")
    if isinstance(data, (dict, list)) and data is not body:
        return _results(data)
    return []


def parse_sale(item) -> dict | None:
    if not isinstance(item, dict):
        return None
    home = item.get("homeData") if isinstance(item.get("homeData"), dict) else item
    address = home.get("addressInfo") if isinstance(home.get("addressInfo"), dict) else {}
    price = _number(home.get("priceInfo")) or _number(home.get("price")) or _number(home.get("soldPrice"))
    sqft = _number(home.get("sqftInfo")) or _number(home.get("sqft"))
    sold = _sold_date(home.get("lastSaleData")) or _sold_date(home.get("soldDate"))
    if not price or not sqft or not sold:
        return None
    street = address.get("formattedStreetLine") or home.get("streetLine") or ""
    city = address.get("city") or ""
    state = address.get("state") or ""
    postal = str(address.get("zip") or "")
    beds = _number(home.get("beds"))
    baths = _number(home.get("baths"))
    year = home.get("yearBuilt")
    if isinstance(year, dict):
        year = year.get("yearBuilt")
    reference = home.get("listingId") or home.get("propertyId") or street
    return {
        "sale_id": f"{reference}:{sold}" if reference else None,
        "address": ", ".join(part for part in (street, city, f"{state} {postal}".strip()) if part) or None,
        "street": street.strip().lower(),
        "sold_price": int(round(price)),
        "sold_date": sold,
        "sqft": int(round(sqft)),
        "beds": int(beds) if beds else None,
        "baths": baths,
        "year_built": year if isinstance(year, int) and not isinstance(year, bool) else None,
    }


def _normal_street(value: str) -> str:
    return re.sub(r"[^a-z0-9]", "", (value or "").lower())


def select_comps(subject: dict, sales: list[dict], window_days: int) -> list[dict]:
    sqft = subject.get("sqft")
    beds = subject.get("beds")
    own_street = _normal_street(subject.get("address") or "")
    today = datetime.now(timezone.utc).date()
    chosen = []
    seen = set()
    for sale in sales:
        if not sale or sale.get("sale_id") in seen:
            continue
        if own_street and _normal_street(sale.get("street")) == own_street:
            continue
        age = (today - datetime.fromisoformat(sale["sold_date"]).date()).days
        if age < 0 or age > window_days:
            continue
        if isinstance(sqft, int) and sqft > 0 and abs(sale["sqft"] - sqft) > sqft * SQFT_TOLERANCE:
            continue
        if isinstance(beds, int) and beds > 0 and sale.get("beds") and abs(sale["beds"] - beds) > 1:
            continue
        seen.add(sale.get("sale_id"))
        chosen.append((abs(sale["sqft"] - sqft) if isinstance(sqft, int) else 0, age, sale))
    chosen.sort(key=lambda entry: (entry[0], entry[1]))
    return [entry[2] for entry in chosen[:MAX_COMPS]]


def sold_search(search_zip: str, window: str, property_id: str | None, transport: httpx.BaseTransport | None = None) -> list[dict] | None:
    if not enabled():
        raise RealtyapiDisabled("RealtyAPI is disabled")
    call_id = db.reserve_realtyapi_call(property_id, search_zip, monthly_cap())
    if call_id is None:
        raise BudgetExhausted("RealtyAPI monthly cap reached")
    params = {"locationName": search_zip, "searchType": "Sold", "soldWithin": window, "resultCount": RESULT_COUNT, "sortOrder": "Most_Recently_Sold"}
    try:
        with httpx.Client(transport=transport, timeout=30, follow_redirects=False) as client:
            response = client.get(BASE_URL + "/search/bylocation", params=params, headers={"x-realtyapi-key": os.environ["REALTYAPI_API_KEY"].strip(), "Accept": "application/json"})
    except httpx.HTTPError:
        db.finish_realtyapi_call(call_id, None, "error")
        raise
    status = response.status_code
    if status in (401, 402, 403, 429):
        db.finish_realtyapi_call(call_id, status, "error")
        raise RealtyapiRejected(f"RealtyAPI refused the request status={status}")
    if status == 404:
        db.finish_realtyapi_call(call_id, status, "no_data")
        return None
    if status != 200:
        db.finish_realtyapi_call(call_id, status, "error")
        raise RuntimeError(f"RealtyAPI request failed status={status}")
    try:
        body = response.json()
    except ValueError:
        db.finish_realtyapi_call(call_id, status, "error")
        raise RuntimeError("RealtyAPI returned an invalid body")
    message = body.get("message") if isinstance(body, dict) else None
    embedded = _ERROR_MESSAGE.match(message) if isinstance(message, str) else None
    if embedded or (isinstance(body, dict) and str(body.get("status", "")).lower() == "error"):
        code = int(embedded.group(1)) if embedded else None
        if code == 404:
            db.finish_realtyapi_call(call_id, status, "no_data")
            return None
        db.finish_realtyapi_call(call_id, status, "error")
        if code in (401, 402, 403, 429):
            raise RealtyapiRejected(f"RealtyAPI refused the request status={code}")
        raise RuntimeError(f"RealtyAPI reported an error status={code}")
    sales = [sale for sale in (parse_sale(item) for item in _results(body)) if sale]
    db.finish_realtyapi_call(call_id, status, "ok" if sales else "no_data")
    return sales


def value_property(subject: dict, comps: list[dict]) -> dict | None:
    valuation = calculate_arv(comps, subject.get("sqft"))
    arv = valuation.get("arv")
    if not isinstance(arv, int) or not MIN_ARV_CENTS <= arv <= MAX_ARV_CENTS:
        return None
    if valuation.get("confidence") not in ("medium", "high"):
        return None
    return valuation


def price_batch(limit: int, transport: httpx.BaseTransport | None = None) -> dict:
    if not enabled():
        raise RealtyapiDisabled("RealtyAPI is disabled")
    size = max(1, min(int(limit), MAX_BATCH))
    result = {"requested": size, "priced": 0, "thin_comps": 0, "no_data": 0, "errors": 0, "api_calls": 0, "comps_saved": 0, "stopped": None}
    searches: dict[tuple[str, str], list[dict] | None] = {}
    for prop in db.realtyapi_candidates(size):
        search_zip = str(prop["zip"]).strip()[:5]
        comps: list[dict] = []
        window_used = None
        failed = False
        try:
            for window, days in WINDOWS:
                key = (search_zip, window)
                if key not in searches:
                    result["api_calls"] += 1
                    searches[key] = sold_search(search_zip, window, prop["id"], transport)
                sales = searches[key]
                if sales is None:
                    continue
                comps = select_comps(prop, sales, days)
                window_used = window
                if len(comps) >= MIN_COMPS:
                    break
        except BudgetExhausted:
            result["stopped"] = "budget_exhausted"
            break
        except RealtyapiRejected as error:
            result["errors"] += 1
            result["stopped"] = str(error)
            break
        except Exception as error:
            result["errors"] += 1
            failed = True
            logger.warning("realtyapi_search_failed property_id={} type={}", prop.get("id"), type(error).__name__)
        if failed:
            continue
        if window_used is None:
            db.mark_realtyapi_result(prop["id"], "realtyapi_no_data")
            result["no_data"] += 1
            continue
        valuation = value_property(prop, comps) if len(comps) >= 3 else None
        if valuation is None:
            db.mark_realtyapi_result(prop["id"], "realtyapi_thin_comps")
            result["thin_comps"] += 1
            continue
        try:
            result["comps_saved"] += db.save_realtyapi_valuation(prop["id"], {**valuation, "sold_window": window_used}, comps)
            result["priced"] += 1
        except Exception as error:
            result["errors"] += 1
            logger.warning("realtyapi_save_failed property_id={} type={}", prop.get("id"), type(error).__name__)
    result["usage"] = db.realtyapi_usage()
    logger.info("realtyapi_price_batch result={}", {key: value for key, value in result.items() if key != "usage"})
    return result


def run_scheduled() -> dict | None:
    if not enabled():
        return None
    limit = daily_limit()
    if limit <= 0:
        return None
    return price_batch(limit)
