import time
from datetime import date, datetime, timedelta, timezone

from loguru import logger
import numpy as np
import pandas as pd

from backend.comps import scoring

from backend.lib.log_safety import error_type, pii_ref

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
MIN_COMPS = 3
_SFR_STYLES = {"SINGLE_FAMILY", "SFR", "HOUSE", "RANCH", "COLONIAL", "TUDOR"}


def _street_key(value) -> str:
    if not isinstance(value, str):
        return ""
    return " ".join(value.lower().replace(",", " ").replace(".", " ").split())


def _coords_ok(lat, lon) -> bool:
    return all(isinstance(v, (int, float)) and not isinstance(v, bool) and np.isfinite(v) for v in (lat, lon))


def _miles_from(df, lat: float, lon: float):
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


SCRAPE_ATTEMPTS = 3
SCRAPE_BACKOFF_SECONDS = 1.0

_SCRAPE_FAILED = object()


def _scrape_with_retry(location: str, sleep=time.sleep):
    last_error = None
    for attempt in range(1, SCRAPE_ATTEMPTS + 1):
        try:
            return scrape_property(
                location=location,
                listing_type="sold",
                past_days=90,
                radius=0.5,
            )
        except Exception as error:
            last_error = error
            logger.warning(
                "homeharvest scrape attempt={}/{} failed location={} error={}",
                attempt,
                SCRAPE_ATTEMPTS,
                pii_ref(location, "address"),
                error_type(error),
            )
            if attempt < SCRAPE_ATTEMPTS:
                sleep(SCRAPE_BACKOFF_SECONDS * attempt)
    logger.error(
        "homeharvest scrape_property failed after {} attempts location={} error={}",
        SCRAPE_ATTEMPTS,
        pii_ref(location, "address"),
        error_type(last_error) if last_error is not None else "none",
    )
    return _SCRAPE_FAILED


SCRAPE_ATTEMPTS = 3
SCRAPE_BACKOFF_SECONDS = 1.0

_SCRAPE_FAILED = object()


def _scrape_with_retry(location: str, past_days: int = SEARCH_PAST_DAYS, sleep=time.sleep):
    last_error = None
    for attempt in range(1, SCRAPE_ATTEMPTS + 1):
        try:
            return scrape_property(
                location=location,
                listing_type="sold",
                past_days=past_days,
                radius=SEARCH_RADIUS_MILES,
            )
        except Exception as error:
            last_error = error
            logger.warning(
                "homeharvest scrape attempt={}/{} failed location={} error={}",
                attempt,
                SCRAPE_ATTEMPTS,
                pii_ref(location, "address"),
                error_type(error),
            )
            if attempt < SCRAPE_ATTEMPTS:
                sleep(SCRAPE_BACKOFF_SECONDS * attempt)
    logger.error(
        "homeharvest scrape_property failed after {} attempts location={} error={}",
        SCRAPE_ATTEMPTS,
        pii_ref(location, "address"),
        error_type(last_error) if last_error is not None else "none",
    )
    return _SCRAPE_FAILED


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
    year_built: int | None = None,
    lot_sqft: int | None = None,
) -> dict:
    df = fetch_sold(address, city, state, as_of=as_of)
    if df is None:
        return _fallback(sqft)
    return estimate_from_sales(df, address=address, beds=beds, sqft=sqft, baths=baths,
                               latitude=latitude, longitude=longitude, as_of=as_of,
                               year_built=year_built, lot_sqft=lot_sqft)

def fetch_sold(address: str, city: str, state: str, as_of: date | None = None):
    if not _HH_AVAILABLE:
        return None
    past_days = SEARCH_PAST_DAYS
    if as_of is not None:
        past_days += max(0, (datetime.now(timezone.utc).date() - as_of).days)
    df = _scrape_with_retry(f"{address}, {city}, {state}", past_days)
    if df is _SCRAPE_FAILED:
        return None
    if df is None or df.empty or "sold_price" not in df.columns or "sqft" not in df.columns:
        logger.warning("homeharvest returned no results market={}", pii_ref(city, "city"))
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
    baths: float | None = None,
    year_built: int | None = None,
    lot_sqft: int | None = None,
) -> dict:
    if df is None or df.empty or "sold_price" not in df.columns or "sqft" not in df.columns:
        return _fallback(sqft)
    ref = _reference_time(as_of)
    df = df.copy()
    if "last_sold_date" in df.columns:
        df["_sold"] = pd.to_datetime(df["last_sold_date"], errors="coerce", utc=True)
    else:
        df["_sold"] = pd.Series(pd.NaT, index=df.index, dtype="datetime64[ns, UTC]")
    if as_of is not None:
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
        unknown = beds_col.isna() | (beds_col <= 0)
        df = df[unknown | ((beds_col >= beds - 1) & (beds_col <= beds + 1))]

    if "style" in df.columns:
        df = df[df["style"].isna() | df["style"].astype(str).str.upper().isin(_SFR_STYLES)]

    df, bulk_removed = _drop_bulk_sales(df)
    df["ppsf"] = df["sold_price"] / df["sqft"]
    extremes = scoring.ppsf_extremes(df["ppsf"].tolist())
    extreme_removed = sum(extremes)
    df = df[[not flag for flag in extremes]]

    if df.empty:
        logger.warning("homeharvest: all comps filtered out property={}", pii_ref(address, "address"))
        return _fallback(sqft)

    searched = len(df)

    has_coords = _coords_ok(latitude, longitude) and {"latitude", "longitude"} <= set(df.columns)
    if has_coords:
        df["_miles"] = _miles_from(df, latitude, longitude)
        has_coords = bool(df["_miles"].notna().any())
    if not has_coords:
        df["_miles"] = np.nan

    df["_days"] = (ref - df["_sold"]).dt.days
    subject = {"sqft": sqft, "beds": beds, "baths": baths, "year_built": year_built, "lot_sqft": lot_sqft}
    window = SEARCH_PAST_DAYS
    scored = _score_frame(df, subject, scoring.recency_half_life(window))
    df["_similarity"] = [total for total, _, _ in scored]
    anchor = scoring.market_anchor(zip(df["_miles"].tolist(), df["ppsf"].tolist())) if has_coords else None
    df["_in_market"] = [scoring.in_market(v, anchor) for v in df["ppsf"].tolist()]
    df["_eligible"] = [ok for _, _, ok in scored]
    excluded = [
        {"address": _display(row), "reason": scoring.failed_floors(rows)}
        for (_, rows, ok), (_, row) in zip(scored, df.iterrows()) if not ok
    ]
    excluded += [
        {"address": _display(row), "reason": f"${row['ppsf']:.0f}/sqft is outside {scoring.MARKET_BAND:.0%} of the local ${anchor:.0f}/sqft"}
        for (_, rows, ok), (_, row) in zip(scored, df.iterrows()) if ok and not row["_in_market"]
    ]
    df["_eligible"] = df["_eligible"] & df["_in_market"]

    floors_relaxed = int(df["_eligible"].sum()) < MIN_COMPS
    if not floors_relaxed:
        df = df[df["_eligible"]]
    if has_coords:
        df = _keep_if_enough(df, df["_miles"] <= NEAR_MILES)

    median_ppsf = df["ppsf"].median()
    before_outliers = len(df)
    if anchor is None and before_outliers >= MIN_COMPS:
        df = df[(df["ppsf"] - median_ppsf).abs() <= median_ppsf * OUTLIER_BAND]
    outliers_removed = before_outliers - len(df)
    if df.empty:
        return _fallback(sqft)

    comp_count = len(df)
    weights = df["_similarity"].clip(lower=1.0).tolist()
    cutoff = ref - timedelta(days=RECENT_DAYS)
    recent_only = bool((df["_sold"].notna() & (df["_sold"] >= cutoff)).all())
    near_only = has_coords and bool((df["_miles"] <= NEAR_MILES).all())

    if sqft and sqft > 0:
        value_ppsf = scoring.weighted_median(zip(df["ppsf"].tolist(), weights))
        typical_value = int(round(value_ppsf * sqft * 100))
    else:
        value_ppsf = df["ppsf"].median()
        typical_value = int(round(scoring.weighted_median(zip(df["sold_price"].tolist(), weights)) * 100))

    distressed = df["text"].map(scoring.has_distress_words).tolist() if "text" in df.columns else [False] * comp_count
    finished = [(p, w) for p, w, bad in zip(df["ppsf"].tolist(), weights, distressed) if not bad]
    renovated = scoring.renovated_range(finished) if sqft and sqft > 0 and not floors_relaxed else None
    if renovated:
        renovated_low = int(round(renovated[0] * sqft * 100))
        renovated_high = int(round(renovated[1] * sqft * 100))
        arv_estimate = max(renovated_low, typical_value)
        arv_basis = "renovated"
    else:
        renovated_low = renovated_high = None
        arv_estimate = typical_value
        arv_basis = "median"

    tier = 1 if floors_relaxed else scoring.confidence_tier(df["_miles"].tolist())
    confidence = scoring.TIER_LABELS[tier]

    distress_comps = int(sum(distressed))

    logger.info(
        "homeharvest comps address={} searched={} used={} excluded={} relaxed={} outliers={} ppsf={:.2f} typical={} arv={} basis={} confidence={}",
        pii_ref(address, "address"), searched, comp_count, len(excluded), floors_relaxed, outliers_removed, value_ppsf, typical_value, arv_estimate, arv_basis, confidence,
    )

    return {
        "arv_estimate": arv_estimate,
        "arv_basis": arv_basis,
        "typical_value": typical_value,
        "renovated_low": renovated_low,
        "renovated_high": renovated_high,
        "comp_count": comp_count,
        "price_per_sqft": int(round(value_ppsf * 100)),
        "confidence": confidence,
        "confidence_tier": tier,
        "market_anchor_ppsf": int(round(anchor * 100)) if anchor else None,
        "comp_range_low": int(df["sold_price"].min() * 100),
        "comp_range_high": int(df["sold_price"].max() * 100),
        "outliers_removed": outliers_removed,
        "bulk_sales_removed": bulk_removed,
        "extreme_ppsf_removed": extreme_removed,
        "excluded_by_floors": len(excluded),
        "excluded_examples": excluded[:5],
        "floors_relaxed": floors_relaxed,
        "average_similarity": round(float(df["_similarity"].mean()), 1),
        "distress_comps": distress_comps,
        "recent_only": recent_only,
        "near_only": near_only,
        "median_distance_miles": _round_miles(df["_miles"].median()) if has_coords else None,
        "max_distance_miles": _round_miles(df["_miles"].max()) if has_coords else None,
        "source": "homeharvest",
    }


def _num(value):
    try:
        number = float(value)
    except (TypeError, ValueError):
        return None
    return number if np.isfinite(number) else None


def _comp_baths(row):
    full, half = _num(row.get("full_baths")), _num(row.get("half_baths"))
    if full is None and half is None:
        return _num(row.get("baths"))
    return (full or 0) + (half or 0) * 0.5


def _score_frame(df, subject: dict, half_life: float) -> list[tuple]:
    pool_median = df["ppsf"].median()
    out = []
    for _, row in df.iterrows():
        comp = {
            "sqft": _num(row.get("sqft")),
            "beds": _num(row.get("beds")),
            "baths": _comp_baths(row),
            "year_built": _num(row.get("year_built")),
            "lot_sqft": _num(row.get("lot_sqft")),
            "garage": _num(row.get("parking_garage")),
            "stories": _num(row.get("stories")),
            "distance_mi": _num(row.get("_miles")),
            "days_ago": _num(row.get("_days")),
            "ppsf": _num(row.get("ppsf")),
            "text": row.get("text"),
        }
        out.append(scoring.score_comp(subject, comp, pool_median, half_life))
    return out


def _display(row) -> str:
    for col in ("full_street_line", "street"):
        value = row.get(col)
        if isinstance(value, str) and value:
            return value
    return ""


def _drop_bulk_sales(df):
    col = "street" if "street" in df.columns else ("full_street_line" if "full_street_line" in df.columns else None)
    if col is None:
        return df, 0
    keys = list(zip(df[col].map(_street_key), df["sold_price"]))
    bulk = scoring.bulk_sale_keys(keys)
    if not bulk:
        return df, 0
    keep = [key not in bulk for key in keys]
    return df[keep], len(keep) - sum(keep)


def _fallback(sqft: int | None) -> dict:
    return {
        "arv_estimate": 0,
        "comp_count": 0,
        "price_per_sqft": 0,
        "confidence": "NONE",
        "confidence_tier": 0,
        "comp_range_low": 0,
        "comp_range_high": 0,
        "arv_basis": None,
        "typical_value": 0,
        "renovated_low": None,
        "renovated_high": None,
        "source": "fallback",
    }


def trigger_arv_computation(property_id: str, address: str, sqft: int | None = None) -> None:
    try:
        from backend.lib.db import get_property_by_id, update_property_arv
        prop = get_property_by_id(property_id)
        if not prop or not prop.get("city") or not prop.get("state"):
            return
        result = get_comps(address, prop["city"], prop["state"], prop.get("beds"), prop.get("baths"), sqft,
                           latitude=prop.get("latitude"), longitude=prop.get("longitude"),
                           year_built=prop.get("year_built"), lot_sqft=prop.get("lot_sqft"))
        if not result or str(result.get("confidence")).lower() not in {"medium", "high"} or not result.get("arv_estimate"):
            return
        arv = int(result["arv_estimate"])
        update_property_arv(property_id, arv, max(0, (arv * 70 // 100) - 2500000), result["confidence"], basis=result)
    except Exception as error:
        logger.warning("trigger_arv_computation failed property_id={} error={}", property_id, str(error))
