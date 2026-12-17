from typing import Any

from loguru import logger

HIGH_LAND_RATIO = 0.70
PORTFOLIO_MIN_PARCELS = 2
_PUBLIC_OWNERS = ("COUNTY OF", "CITY OF", "STATE OF", "UNITED STATES", "SCHOOL DISTRICT", "HOUSING AUTHORITY")


def land_ratio(attrs: dict[str, Any]) -> float | None:
    land, improvement = attrs.get("LAND_VALUE"), attrs.get("IMPROVEMENT_VALUE")
    if not all(type(v) is int and 0 <= v <= 10**12 for v in (land, improvement)):
        return None
    total = land + improvement
    if total <= 0:
        return None
    return round(land / total, 3)


def _owner_key(owner) -> str | None:
    if not isinstance(owner, str):
        return None
    key = " ".join(owner.upper().split())
    if not key or any(key.startswith(p) or p in key for p in _PUBLIC_OWNERS):
        return None
    return key


def owner_parcel_count(owner, client, query_url: str) -> int | None:
    key = _owner_key(owner)
    if not key:
        return None
    params = {"where": "OWNENAME='" + key.replace("'", "''") + "'", "returnCountOnly": "true", "f": "json"}
    try:
        resp = client.get(query_url, params=params, timeout=15)
        resp.raise_for_status()
        count = resp.json().get("count")
    except Exception as error:
        logger.warning("owner_parcel_count failed type={}", type(error).__name__)
        return None
    return count if type(count) is int and count >= 0 else None


def apply_signals(prop: dict, attrs: dict[str, Any], parcel_count: int | None = None) -> dict:
    ratio = land_ratio(attrs)
    if ratio is not None:
        prop["land_ratio"] = ratio
        prop["high_land_ratio"] = ratio >= HIGH_LAND_RATIO
    if parcel_count is not None:
        prop["owner_parcel_count"] = parcel_count
    return prop
