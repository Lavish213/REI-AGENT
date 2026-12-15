"""Free address -> latitude/longitude lookups through the US Census Bureau geocoder.

No API key. One request per address; callers store the result on the property so
each house is geocoded once.
"""
import math

import httpx
from loguru import logger

CENSUS_URL = "https://geocoding.geo.census.gov/geocoder/locations/onelineaddress"
BENCHMARK = "Public_AR_Current"
TIMEOUT_SECONDS = 10.0

# Rough box around California; anything outside it is a bad match for this business.
_LAT_RANGE = (32.0, 42.5)
_LON_RANGE = (-125.0, -114.0)


def _one_line(address: str, city: str | None, state: str | None, zip_code: str | None) -> str:
    parts = [p.strip() for p in (address, city, state) if isinstance(p, str) and p.strip()]
    line = ", ".join(parts)
    if isinstance(zip_code, str) and zip_code.strip():
        line = f"{line} {zip_code.strip()}"
    return line


def _valid(lat, lon) -> bool:
    if isinstance(lat, bool) or isinstance(lon, bool):
        return False
    if not isinstance(lat, (int, float)) or not isinstance(lon, (int, float)):
        return False
    if not math.isfinite(lat) or not math.isfinite(lon):
        return False
    return _LAT_RANGE[0] <= lat <= _LAT_RANGE[1] and _LON_RANGE[0] <= lon <= _LON_RANGE[1]


def geocode(address: str, city: str | None = None, state: str | None = "CA", zip_code: str | None = None) -> tuple[float, float] | None:
    """Return (latitude, longitude) for a US address, or None if it can't be matched."""
    if not isinstance(address, str) or not address.strip():
        return None
    line = _one_line(address, city, state, zip_code)
    try:
        resp = httpx.get(CENSUS_URL, params={"address": line, "benchmark": BENCHMARK, "format": "json"}, timeout=TIMEOUT_SECONDS)
        resp.raise_for_status()
        matches = ((resp.json() or {}).get("result") or {}).get("addressMatches") or []
    except Exception as error:
        logger.warning("census_geocode_failed type={}", type(error).__name__)
        return None
    if not isinstance(matches, list) or not matches or not isinstance(matches[0], dict):
        logger.info("census_geocode_no_match")
        return None
    coords = matches[0].get("coordinates") or {}
    lat, lon = coords.get("y"), coords.get("x")
    if not _valid(lat, lon):
        logger.warning("census_geocode_out_of_range")
        return None
    return float(lat), float(lon)


def haversine_miles(lat1: float, lon1: float, lat2: float, lon2: float) -> float:
    r = 3958.8
    p1, p2 = math.radians(lat1), math.radians(lat2)
    dp = p2 - p1
    dl = math.radians(lon2 - lon1)
    a = math.sin(dp / 2) ** 2 + math.cos(p1) * math.cos(p2) * math.sin(dl / 2) ** 2
    return 2 * r * math.asin(math.sqrt(a))
