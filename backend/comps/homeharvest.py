import time

from loguru import logger

from backend.lib.log_safety import error_type, pii_ref

try:
    from homeharvest import scrape_property
    _HH_AVAILABLE = True
except ImportError:
    _HH_AVAILABLE = False
    logger.warning("homeharvest not installed — comps fallback to assessed value")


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


def get_comps(
    address: str,
    city: str,
    state: str,
    beds: int | None,
    baths: int | None,
    sqft: int | None = None,
) -> dict:
    if not _HH_AVAILABLE:
        return _fallback(sqft)

    df = _scrape_with_retry(f"{address}, {city}, {state}")
    if df is _SCRAPE_FAILED:

        return _fallback(sqft)

    if df is None or df.empty:
        logger.warning("homeharvest returned no results market={}", pii_ref(city, "city"))
        return _fallback(sqft)

    df = df.copy()

    if beds is not None:
        df = df[
            df["beds"].notna() &
            (df["beds"] >= beds - 1) &
            (df["beds"] <= beds + 1)
        ]

    if "style" in df.columns:
        sfr_styles = {"SINGLE_FAMILY", "SFR", "HOUSE", "RANCH", "COLONIAL", "TUDOR"}
        df = df[df["style"].str.upper().isin(sfr_styles) | df["style"].isna()]

    if df.empty:
        logger.warning("homeharvest: all comps filtered out property={}", pii_ref(address, "address"))
        return _fallback(sqft)

    if "sold_price" not in df.columns:
        return _fallback(sqft)
    price_col = "sold_price"
    df = df[df[price_col].notna() & (df[price_col] > 0)]
    df = df[df["sqft"].notna() & (df["sqft"] > 0)]

    if df.empty:
        return _fallback(sqft)

    df["ppsf"] = df[price_col] / df["sqft"]

    avg_ppsf = df["ppsf"].mean()
    min_price = int(df[price_col].min())
    max_price = int(df[price_col].max())
    comp_count = len(df)

    arv_estimate = 0
    if sqft and sqft > 0:
        arv_estimate = int(avg_ppsf * sqft * 100)
    elif comp_count > 0:
        arv_estimate = int(df[price_col].median() * 100)

    close_df = df
    if "distance" in df.columns:
        close_df = df[df["distance"].notna() & (df["distance"] <= 0.25)]

    if len(close_df) >= 3:
        confidence = "HIGH"
    elif comp_count >= 3:
        confidence = "MEDIUM"
    elif comp_count >= 1:
        confidence = "LOW"
    else:
        return _fallback(sqft)

    logger.info(
        "homeharvest comps property={} count={} ppsf={:.2f} arv={} confidence={}",
        pii_ref(address, "address"),
        comp_count,
        avg_ppsf,
        arv_estimate,
        confidence,
    )

    return {
        "arv_estimate": arv_estimate,
        "comp_count": comp_count,
        "price_per_sqft": int(avg_ppsf * 100),
        "confidence": confidence,
        "comp_range_low": int(min_price * 100),
        "comp_range_high": int(max_price * 100),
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
        result = get_comps(address, prop["city"], prop["state"], prop.get("beds"), prop.get("baths"), sqft)
        if not result or str(result.get("confidence")).lower() not in {"medium", "high"} or not result.get("arv_estimate"):
            return
        arv = int(result["arv_estimate"])
        update_property_arv(property_id, arv, max(0, (arv * 70 // 100) - 2500000), result["confidence"])
    except Exception as error:
        logger.warning("trigger_arv_computation failed property_id={} error={}", property_id, str(error))
