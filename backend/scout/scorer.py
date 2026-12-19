from datetime import datetime, timezone

from loguru import logger

from backend.scout.scoring_config import LABELS, MOTIVATION_WEIGHTS, SCORE_VERSION, SPREAD_REASON_MIN_PCT, TOP_REASONS


SCORE_HIGH_PRIORITY = 85
SCORE_CREATE_LEAD = 50
SCORE_DRIP_ONLY = 35

REPAIR_ALLOWANCE_CENTS = 2500000
TRUSTED_CONFIDENCE = {"MEDIUM", "HIGH"}

VACANT_TAX_DELINQUENT_BONUS = MOTIVATION_WEIGHTS["vacant_tax_delinquent"]

SCORER_READ_FIELDS = (
    "vacant", "absentee_owner", "free_and_clear", "pre_foreclosure", "nts_date",
    "nod_date", "tax_year", "tax_delinquent_amount", "lien_amount", "equity_pct",
    "auction_date", "price_reduced", "price_drop_count", "days_on_market",
    "years_owned", "ownership_months", "owner_mailing_state", "year_built",
    "lot_sqft", "last_list_price", "source_count", "high_land_ratio",
    "owner_parcel_count", "arv_confidence",
)

SCORER_FIELDS_WITHOUT_A_WRITER = ("tax_year", "ownership_months")

_DISQUALIFY_TYPES = {
    "land", "lot", "vacant land", "acreage", "agricultural",
    "farm", "ranch", "commercial", "industrial", "mobile",
    "manufactured", "timeshare",
}
_DISQUALIFY_ADDRESS_TOKENS = {" lot ", " lots ", " acreage ", " land ", " parcel "}


def _percent(value) -> float:
    if isinstance(value, bool):
        return 0.0
    if type(value) in (int, float):
        return float(value)
    try:
        return float(str(value).strip().rstrip("%"))
    except (TypeError, ValueError):
        return 0.0


def _years_owned(prop: dict) -> float | None:
    y = prop.get("years_owned")
    if y is not None:
        return float(y)
    m = prop.get("ownership_months")
    if m is not None:
        return float(m) / 12.0
    return None


def _check_disqualifiers(prop: dict) -> str | None:
    pt = (prop.get("property_type") or prop.get("land_use") or "").lower()
    if any(bad in pt for bad in _DISQUALIFY_TYPES):
        return f"property_type:{pt}"

    addr = (" " + (prop.get("address") or "").lower() + " ")
    if any(tok in addr for tok in _DISQUALIFY_ADDRESS_TOKENS):
        return f"address_token:{addr.strip()}"

    beds = prop.get("beds")
    if not beds or beds == 0:
        return "no_beds"

    sqft = prop.get("sqft")
    if not sqft or sqft < 400:
        return "sqft_too_small"

    years = _years_owned(prop)
    if years is not None and years < 0.5:
        return "owned_under_6_months"

    return None


def _tax_delinquent_years(prop: dict) -> int:
    tax_year = prop.get("tax_year")
    if tax_year is None:
        return 0
    try:
        return max(0, datetime.now(timezone.utc).year - int(tax_year))
    except (ValueError, TypeError):
        return 0


def _auction_upcoming(prop: dict) -> bool:
    value = prop.get("auction_date")
    if not value:
        return False
    try:
        day = datetime.fromisoformat(str(value)[:10]).date()
    except ValueError:
        return False
    return day >= datetime.now(timezone.utc).date()


def _motivation_score(prop: dict) -> int:
    return min(sum(c["points"] for c in motivation_components(prop)), 100)


def motivation_components(prop: dict) -> list[dict]:
    keys = []
    distress = prop.get("distress_type", "unknown")
    vacant = bool(prop.get("vacant"))
    absentee = bool(prop.get("absentee_owner")) or distress == "absentee_owner"
    free_clear = bool(prop.get("free_and_clear")) or distress == "free_and_clear"
    pre_fc = bool(prop.get("pre_foreclosure")) or distress in ("pre_foreclosure", "notice_of_default")
    nts = bool(prop.get("nts_date")) or distress == "nts_filed"
    nod = bool(prop.get("nod_date"))
    tax_del_years = _tax_delinquent_years(prop)
    tax_del = tax_del_years > 0 or distress == "tax_delinquent" or (prop.get("tax_delinquent_amount") or 0) > 0
    lien = (prop.get("lien_amount") or 0) / 100
    code_viol = distress == "code_violation"
    mail_state = (prop.get("owner_mailing_state") or "").upper()
    equity_pct = _percent(prop.get("equity_pct"))

    if nts:
        keys.append("nts_filed")
    if pre_fc:
        keys.append("pre_foreclosure")
    if nod and not pre_fc:
        keys.append("notice_of_default")
    if tax_del_years >= 3:
        keys.append("tax_delinquent_3y")
    elif tax_del_years in (1, 2):
        keys.append("tax_delinquent_1y")
    elif tax_del:
        keys.append("tax_delinquent_unknown_years")
    if _auction_upcoming(prop) and not nts:
        keys.append("tax_auction_scheduled")
    if lien > 5000:
        keys.append("liens_over_5k")
    if code_viol:
        keys.append("code_violation")
    if vacant:
        keys.append("vacant")
    if mail_state and mail_state != "CA":
        keys.append("out_of_state_owner")
    if absentee:
        keys.append("absentee_owner")
    if free_clear:
        keys.append("free_and_clear")

    years = _years_owned(prop)
    if years is not None:
        for limit, key in ((20, "owned_20y"), (15, "owned_15y"), (10, "owned_10y"), (7, "owned_7y"), (5, "owned_5y"), (2, "owned_2y")):
            if years >= limit:
                keys.append(key)
                break

    if vacant and absentee:
        keys.append("vacant_absentee")
    if vacant and pre_fc:
        keys.append("vacant_pre_foreclosure")
    if vacant and free_clear:
        keys.append("vacant_free_and_clear")
    if absentee and tax_del:
        keys.append("absentee_tax_delinquent")
    if vacant and tax_del:
        keys.append("vacant_tax_delinquent")
    if pre_fc and equity_pct >= 50:
        keys.append("pre_foreclosure_high_equity")
    if tax_del and free_clear:
        keys.append("tax_delinquent_free_and_clear")
    if prop.get("price_reduced"):
        keys.append("price_reduced")

    signals = sum([
        nts or pre_fc or nod,
        tax_del,
        bool(prop.get("auction_date")),
        lien > 0,
        vacant,
        absentee,
    ])
    if signals >= 4:
        keys.append("four_plus_signals")
    elif signals == 3:
        keys.append("three_signals")

    parcels = prop.get("owner_parcel_count")
    if type(parcels) is int and parcels >= 2:
        keys.append("portfolio_owner")
    if prop.get("high_land_ratio") is True:
        keys.append("high_land_ratio")

    stacking = _stacking_points(prop)
    if stacking:
        keys.append("on_3_lists" if stacking == MOTIVATION_WEIGHTS["on_3_lists"] else "on_2_lists")

    return [{"key": k, "label": LABELS[k], "points": MOTIVATION_WEIGHTS[k]} for k in keys]


def score_reasons(components: list[dict], spread_pct: float | None = None) -> list[str]:
    ranked = sorted(components, key=lambda c: -c["points"])
    reasons = []
    if isinstance(spread_pct, (int, float)) and spread_pct >= SPREAD_REASON_MIN_PCT:
        reasons.append(f"Asking {spread_pct:g}% under ARV after repairs")
    for c in ranked:
        if len(reasons) >= TOP_REASONS:
            break
        reasons.append(c["label"])
    return reasons[:TOP_REASONS]


def _stacking_points(prop: dict) -> int:
    count = prop.get("source_count")
    if isinstance(count, bool) or not isinstance(count, int):
        return 0
    if count >= 3:
        return MOTIVATION_WEIGHTS["on_3_lists"]
    if count == 2:
        return MOTIVATION_WEIGHTS["on_2_lists"]
    return 0


def _move_score(prop: dict) -> int:
    score = 0
    distress = prop.get("distress_type", "unknown")
    years = _years_owned(prop)

    if distress in ("probate", "inherited", "estate"):
        score += 8
    if distress in ("divorce", "separation"):
        score += 6
    if distress in ("pre_foreclosure", "notice_of_default", "nts_filed"):
        score += 6
    if years is not None and years >= 7:
        score += 4

    dom = prop.get("days_on_market") or 0
    price_drops = prop.get("price_drop_count") or 0
    if dom >= 30 and price_drops >= 2:
        score += 15
    elif dom >= 30:
        score += 5
    elif price_drops >= 2:
        score += 5

    return min(score, 30)


def _coordinates(prop: dict) -> tuple[float | None, float | None]:
    lat, lon = prop.get("latitude"), prop.get("longitude")
    if isinstance(lat, (int, float)) and isinstance(lon, (int, float)) and not isinstance(lat, bool) and not isinstance(lon, bool):
        return float(lat), float(lon)
    try:
        from backend.lib.geocoder import geocode
        found = geocode(prop.get("address") or "", prop.get("city"), prop.get("state") or "CA", prop.get("zip"))
    except Exception as e:
        logger.warning("geocode failed apn={} error_type={}", prop.get("apn"), type(e).__name__)
        found = None
    if not found:
        return None, None
    prop["latitude"], prop["longitude"] = found
    return found


def _compute_arv(prop: dict) -> int | None:
    try:
        from backend.comps.homeharvest import get_comps as hh_get_comps
        lat, lon = _coordinates(prop)
        result = hh_get_comps(
            address=prop.get("address", ""),
            city=prop.get("city", ""),
            state=prop.get("state", "CA"),
            beds=prop.get("beds"),
            baths=prop.get("baths"),
            sqft=prop.get("sqft"),
            latitude=lat,
            longitude=lon,
            year_built=prop.get("year_built"),
            lot_sqft=prop.get("lot_sqft"),
        )
        if result.get("arv_estimate") and result["arv_estimate"] > 0 and str(result.get("confidence")).upper() not in TRUSTED_CONFIDENCE:
            prop["arv_confidence"] = "low_confidence"
            return None
        if result.get("arv_estimate") and result["arv_estimate"] > 0:
            prop["arv_confidence"] = result["confidence"]
            prop["comp_count"] = result["comp_count"]
            prop["price_per_sqft"] = result["price_per_sqft"]
            prop["arv_basis"] = result.get("arv_basis")
            prop["typical_value"] = result.get("typical_value") or None
            prop["renovated_high"] = result.get("renovated_high")
            return result["arv_estimate"]
    except Exception as e:
        logger.warning("homeharvest arv lookup failed apn={} error={}", prop.get("apn"), str(e))

    prop["arv_confidence"] = "needs_comps"
    return None


def _asking_price(prop: dict) -> int | None:
    price = prop.get("last_list_price")
    if isinstance(price, bool) or not isinstance(price, int) or price <= 0:
        return None
    return price


def _price_spread_pct(prop: dict, arv: int | None) -> float | None:
    asking = _asking_price(prop)
    if isinstance(arv, bool) or not isinstance(arv, int) or arv <= 0 or asking is None:
        return None
    return round((arv - asking - REPAIR_ALLOWANCE_CENTS) * 100 / arv, 1)


def _spread_points(spread_pct: float | None) -> int:
    if spread_pct is None:
        return 0
    if spread_pct >= 30:
        return 30
    if spread_pct >= 20:
        return 22
    if spread_pct >= 10:
        return 12
    if spread_pct >= 0:
        return 4
    return -15


def _deal_score(prop: dict, arv: int | None) -> int:
    score = _spread_points(_price_spread_pct(prop, arv))
    equity_pct = _percent(prop.get("equity_pct"))
    free_clear = bool(prop.get("free_and_clear")) or prop.get("distress_type") == "free_and_clear"

    if free_clear:
        score += 40
    elif equity_pct >= 70:
        score += 32
    elif equity_pct >= 50:
        score += 22
    elif equity_pct >= 30:
        score += 14
    elif equity_pct >= 10:
        score += 5

    if arv and arv > 0:
        arv_dollars = arv / 100
        if 300000 <= arv_dollars <= 450000:
            score += 25
        elif 250000 <= arv_dollars < 300000:
            score += 18
        elif 450000 < arv_dollars <= 525000:
            score += 18
        elif 200000 <= arv_dollars < 250000:
            score += 10
        elif 150000 <= arv_dollars < 200000:
            score += 5

    pt = (prop.get("property_type") or prop.get("land_use") or "").lower()
    if "single" in pt or "sfr" in pt or "residence" in pt:
        score += 12
    elif "duplex" in pt or "triplex" in pt:
        score += 10
    elif "fourplex" in pt or "4-plex" in pt or "4plex" in pt or "quadplex" in pt:
        score += 8
    elif "condo" in pt or "townhouse" in pt:
        score += 4

    year_built = prop.get("year_built")
    if year_built:
        if year_built < 1960:
            score += 10
        elif year_built < 1980:
            score += 7
        elif year_built < 2000:
            score += 4
        else:
            score += 1

    return max(0, min(score, 100))


def calculate_distress_score(prop: dict, lookup_comps: bool = True) -> int:
    reason = _check_disqualifiers(prop)
    if reason:
        prop["deal_viable"] = False
        prop["disqualified_reason"] = reason
        prop["motivation_score"] = 0
        prop["deal_score"] = 0
        prop["estimated_arv"] = None
        prop["mao"] = None
        prop["arv_confidence"] = None
        logger.debug("disqualified apn={} reason={}", prop.get("apn"), reason)
        return 0

    prop["deal_viable"] = True
    prop["disqualified_reason"] = None

    components = motivation_components(prop)
    motivation = min(sum(c["points"] for c in components), 100)
    if lookup_comps:
        arv = _compute_arv(prop)
    else:
        stored = prop.get("estimated_arv")
        if isinstance(stored, int) and not isinstance(stored, bool) and stored > 0 and prop.get("arv_confidence") not in (None, "needs_comps"):
            arv = stored
        else:
            arv = None
            prop["arv_confidence"] = "needs_comps"
    deal = _deal_score(prop, arv)
    mao = max(0, int(arv * 0.70) - 2500000) if arv else None
    move_bonus = _move_score(prop)

    prop["motivation_score"] = motivation
    prop["deal_score"] = deal
    prop["estimated_arv"] = arv
    prop["mao"] = mao
    prop["move_score"] = move_bonus
    spread = _price_spread_pct(prop, arv)
    if spread is not None:
        prop["price_spread_pct"] = spread
    prop["score_components"] = components
    prop["score_reasons"] = score_reasons(components, spread)
    prop["score_version"] = SCORE_VERSION

    final = min(int(motivation * 0.65 + deal * 0.35 + move_bonus * 0.1), 100)
    logger.debug(
        "calculate_distress_score apn={} type={} motivation={} deal={} score={}",
        prop.get("apn"),
        prop.get("distress_type"),
        motivation,
        deal,
        final,
    )
    return final


def rescore_with_arv(row: dict, arv: int) -> dict:
    motivation = row.get("motivation_score")
    if not isinstance(motivation, int) or isinstance(motivation, bool):
        motivation = _motivation_score(row)
    move_bonus = row.get("move_score")
    if not isinstance(move_bonus, int) or isinstance(move_bonus, bool):
        move_bonus = 0
    deal = _deal_score(row, arv)
    result = {"deal_score": deal, "distress_score": min(int(motivation * 0.65 + deal * 0.35 + move_bonus * 0.1), 100)}
    spread = _price_spread_pct(row, arv)
    if spread is not None:
        result["price_spread_pct"] = spread
    return result


def score_properties(properties: list[dict], lookup_comps: bool = True) -> list[dict]:
    for prop in properties:
        prop["distress_score"] = calculate_distress_score(prop, lookup_comps)
    scored = sorted(properties, key=lambda p: p["distress_score"], reverse=True)
    logger.info(
        "score_properties total={} top_score={}",
        len(scored),
        scored[0]["distress_score"] if scored else 0,
    )
    return scored


def score_breakdown(prop: dict) -> dict:
    reason = _check_disqualifiers(prop)
    if reason:
        return {
            "disqualified": True,
            "disqualified_reason": reason,
            "motivation": 0,
            "deal": 0,
            "move": 0,
            "distress_score": 0,
        }
    motivation = _motivation_score(prop)
    arv = prop.get("estimated_arv") if type(prop.get("estimated_arv")) is int else None
    deal = _deal_score(prop, arv)
    move = _move_score(prop)
    return {
        "disqualified": False,
        "disqualified_reason": None,
        "motivation": motivation,
        "deal": deal,
        "move": move,
        "distress_score": min(int(motivation * 0.65 + deal * 0.35 + move * 0.1), 100),
    }
