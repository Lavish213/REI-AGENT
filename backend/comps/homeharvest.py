from datetime import date, datetime, timedelta, timezone

from loguru import logger
import numpy as np
import pandas as pd

try:
    from homeharvest import scrape_property
    _HH_AVAILABLE = True
except ImportError:
    _HH_AVAILABLE = False
    logger.warning("homeharvest not installed — no comps, ARV stays empty")


SEARCH_RADIUS_MILES = 1.0
SEARCH_PAST_DAYS = 180
RECENT_DAYS = 90
NEAR_MILES = 0.5
OUTLIER_BAND = 0.25
SQFT_BAND = 0.30
MIN_COMPS = 3
_SFR_STYLES = {"SINGLE_FAMILY", "SFR", "HOUSE", "RANCH", "COLONIAL", "TUDOR"}


def _street_key(value) -> str:
    if not isinstance(value, str):
        return ""
    return " ".join(value.lower().replace(",", " ").replace(".", " ").split())


def _coords_ok(lat, lon) -> bool:
    return all(isinstance(v, (int, float)) and not isinstance(v, bool) and np.isfinite(v) for v in (lat, lon))


def _miles_from(df, lat: float, lon: float):
    """Great-circle miles from the subject to each sale; NaN where a sale has no coordinates."""
    lat2 = np.radians(pd.to_numeric(df["latitude"], errors="coerce"))
    lon2 = np.radians(pd.to_numeric(df["longitude"], errors="coerce"))
    lat1, lon1 = np.radians(lat), np.radians(lon)
    a = np.sin((lat2 - lat1) / 2) ** 2 + np.cos(lat1) * np.cos(lat2) * np.sin((lon2 - lon1) / 2) ** 2
    return 2 * 3958.8 * np.arcsin(np.sqrt(a))


def _round_miles(value) -> float | None:
    return round(float(value), 2) if pd.notna(value) else None


def _keep_if_enough(df, mask):
    narrowed = df[mask]
    return narrowed if len(narrowed) >= MIN_COMPS else df


def get_comps(
    address: str,
    city: str,
    state: str,
    beds: int | None,
    baths: int | None,
    sqft: int | None = None,
    latitude: float | None = None,
    longitude: float | None = None,
    as_of: date | None = None,
) -> dict:
    """Sold comps within 1 mile over 180 days, priced on median $/sqft with outliers removed.

    With the subject's coordinates, sales within half a mile are preferred; then
    similar-size and recent (90-day) sales, each whenever at least three remain.
    `as_of` prices the house as of a past day using only sales before it (backtests).
    """
    df = fetch_sold(address, city, state, as_of=as_of)
    if df is None:
        return _fallback(sqft)
    return estimate_from_sales(df, address=address, beds=beds, sqft=sqft,
                               latitude=latitude, longitude=longitude, as_of=as_of)


def fetch_sold(address: str, city: str, state: str, as_of: date | None = None):
    """Sold sales around an address from Realtor.com, or None. With `as_of`, the window
    reaches back far enough to cover SEARCH_PAST_DAYS before that day."""
    if not _HH_AVAILABLE:
        return None
    past_days = SEARCH_PAST_DAYS
    if as_of is not None:
        past_days += max(0, (datetime.now(timezone.utc).date() - as_of).days)
    try:
        df = scrape_property(
            location=f"{address}, {city}, {state}",
            listing_type="sold",
            past_days=past_days,
            radius=SEARCH_RADIUS_MILES,
        )
    except Exception as e:
        logger.error("homeharvest scrape_property failed city={} error={}", city, str(e))
        return None
    if df is None or df.empty or "sold_price" not in df.columns or "sqft" not in df.columns:
        logger.warning("homeharvest returned no results city={}", city)
        return None
    return df


def _reference_time(as_of: date | None) -> pd.Timestamp:
    if as_of is None:
        return pd.Timestamp(datetime.now(timezone.utc))
    return pd.Timestamp(datetime(as_of.year, as_of.month, as_of.day, tzinfo=timezone.utc))


def estimate_from_sales(
    df,
    *,
    address: str,
    beds: int | None,
    sqft: int | None,
    latitude: float | None = None,
    longitude: float | None = None,
    as_of: date | None = None,
) -> dict:
    """Price a house from a frame of sold sales. No network; `get_comps` and the
    backtest both call this."""
    if df is None or df.empty or "sold_price" not in df.columns or "sqft" not in df.columns:
        return _fallback(sqft)
    ref = _reference_time(as_of)
    df = df.copy()
    if "last_sold_date" in df.columns:
        df["_sold"] = pd.to_datetime(df["last_sold_date"], errors="coerce", utc=True)
    else:
        df["_sold"] = pd.Series(pd.NaT, index=df.index, dtype="datetime64[ns, UTC]")
    if as_of is not None:
        # Only sales a buyer could have known about that day; undated sales could leak.
        window_start = ref - timedelta(days=SEARCH_PAST_DAYS)
        df = df[df["_sold"].notna() & (df["_sold"] < ref) & (df["_sold"] >= window_start)]
    df["sold_price"] = pd.to_numeric(df["sold_price"], errors="coerce")
    df["sqft"] = pd.to_numeric(df["sqft"], errors="coerce")
    df = df[df["sold_price"].notna() & (df["sold_price"] > 0) & df["sqft"].notna() & (df["sqft"] > 0)]

    subject = _street_key(address)
    if subject:
        for col in ("full_street_line", "street"):
            if col in df.columns:
                df = df[df[col].map(_street_key) != subject]

    if beds is not None and "beds" in df.columns:
        beds_col = pd.to_numeric(df["beds"], errors="coerce")
        df = df[beds_col.notna() & (beds_col >= beds - 1) & (beds_col <= beds + 1)]

    if "style" in df.columns:
        df = df[df["style"].isna() | df["style"].astype(str).str.upper().isin(_SFR_STYLES)]

    if df.empty:
        logger.warning("homeharvest: all comps filtered out address={}", address)
        return _fallback(sqft)

    searched = len(df)

    has_coords = _coords_ok(latitude, longitude) and {"latitude", "longitude"} <= set(df.columns)
    if has_coords:
        df["_miles"] = _miles_from(df, latitude, longitude)
        has_coords = bool(df["_miles"].notna().any())
    if has_coords:
        # Sales without coordinates stay in the pool; they just never count as near.
        df = _keep_if_enough(df, df["_miles"] <= NEAR_MILES)

    if sqft and sqft > 0:
        df = _keep_if_enough(df, (df["sqft"] >= sqft * (1 - SQFT_BAND)) & (df["sqft"] <= sqft * (1 + SQFT_BAND)))

    cutoff = ref - timedelta(days=RECENT_DAYS)
    df = _keep_if_enough(df, df["_sold"].notna() & (df["_sold"] >= cutoff))

    df["ppsf"] = df["sold_price"] / df["sqft"]
    median_ppsf = df["ppsf"].median()
    before_outliers = len(df)
    if before_outliers >= MIN_COMPS:
        df = df[(df["ppsf"] - median_ppsf).abs() <= median_ppsf * OUTLIER_BAND]
    outliers_removed = before_outliers - len(df)
    if df.empty:
        return _fallback(sqft)

    comp_count = len(df)
    median_ppsf = df["ppsf"].median()
    recent_only = bool((df["_sold"].notna() & (df["_sold"] >= cutoff)).all())
    near_only = has_coords and bool((df["_miles"] <= NEAR_MILES).all())

    if sqft and sqft > 0:
        arv_estimate = int(round(median_ppsf * sqft * 100))
    else:
        arv_estimate = int(round(df["sold_price"].median() * 100))

    if comp_count >= 5 and recent_only and near_only:
        confidence = "HIGH"
    elif comp_count >= MIN_COMPS:
        confidence = "MEDIUM"
    else:
        confidence = "LOW"

    logger.info(
        "homeharvest comps address={} searched={} used={} outliers={} recent_only={} ppsf={:.2f} arv={} confidence={}",
        address, searched, comp_count, outliers_removed, recent_only, median_ppsf, arv_estimate, confidence,
    )

    return {
        "arv_estimate": arv_estimate,
        "comp_count": comp_count,
        "price_per_sqft": int(round(median_ppsf * 100)),
        "confidence": confidence,
        "comp_range_low": int(df["sold_price"].min() * 100),
        "comp_range_high": int(df["sold_price"].max() * 100),
        "outliers_removed": outliers_removed,
        "recent_only": recent_only,
        "near_only": near_only,
        "median_distance_miles": _round_miles(df["_miles"].median()) if has_coords else None,
        "max_distance_miles": _round_miles(df["_miles"].max()) if has_coords else None,
        "source": "homeharvest",
    }


def _fallback(sqft: int | None) -> dict:
    return {
        "arv_estimate": 0,
        "comp_count": 0,
        "price_per_sqft": 0,
        "confidence": "NONE",
        "comp_range_low": 0,
        "comp_range_high": 0,
        "source": "fallback",
    }


def trigger_arv_computation(property_id: str, address: str, sqft: int | None = None) -> None:
    try:
        from backend.lib.db import get_property_by_id, update_property_arv
        prop = get_property_by_id(property_id)
        if not prop or not prop.get("city") or not prop.get("state"):
            return
        result = get_comps(address, prop["city"], prop["state"], prop.get("beds"), prop.get("baths"), sqft,
                           latitude=prop.get("latitude"), longitude=prop.get("longitude"))
        if not result or str(result.get("confidence")).lower() not in {"medium", "high"} or not result.get("arv_estimate"):
            return
        arv = int(result["arv_estimate"])
        update_property_arv(property_id, arv, max(0, (arv * 70 // 100) - 2500000), result["confidence"])
    except Exception as error:
        logger.warning("trigger_arv_computation failed property_id={} error={}", property_id, str(error))
