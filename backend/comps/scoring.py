import math
from collections import defaultdict
from statistics import median

ATTRIBUTION = "Factor weights, bands and floors adapted from arv-mcp, MIT License, Copyright (c) 2026 Mario Verdugo. See docs/THIRD_PARTY_NOTICES.md."

WEIGHTS = {
    "Sqft": 17,
    "Year built": 14,
    "Bed/Bath": 8,
    "Lot size": 8,
    "Condition": 8,
    "Date sold": 8,
    "Distance": 5,
    "Garage": 3,
    "Stories": 2,
}

SQFT_BAND = (0.10, 0.30)
LOT_BAND = (0.20, 0.50)
YEAR_BAND = (6, 15)
BEDBATH_BAND = (1, 3)
GARAGE_BAND = (0, 2)

FLOORS_FAR = {"Sqft": 1.00, "Year built": 0.40, "Lot size": 0.25}
FLOORS_FIXED = {"Date sold": 0.15}
FLOOR_REF_MILES = 0.5

DISTANCE_HALF_LIFE_MILES = 0.25
RECENCY_HALF_LIFE_DAYS = 60
DEFAULT_WINDOW_DAYS = 180

CONDITION_PENALTY = 0.3
CONDITION_PRICE_GAP = 0.15
PPSF_OUTLIER_MULTIPLE = 5
PPSF_OUTLIER_MIN_POOL = 5

DISTRESS_KEYWORDS = (
    "fixer", "fixer-upper", "as-is", "as is", "tlc", "needs work", "needs updating",
    "needs renovation", "needs repair", "gut", "foundation issue", "foundation problem",
    "fire damage", "flood damage", "water damage", "mold", "roof damage", "major repair",
    "investor special", "handyman special", "tear down", "teardown", "uninhabitable",
    "condemned", "cash only", "lot value", "sold for lot", "structure only", "land value",
    "reo", "bank owned", "bank-owned", "short sale", "foreclosure", "probate sale", "trust sale",
)


def recency_half_life(window_days: int) -> float:
    return RECENCY_HALF_LIFE_DAYS * window_days / DEFAULT_WINDOW_DAYS


def decay(value: float, half_life: float) -> float:
    if value <= 0:
        return 1.0
    return math.exp(-math.log(2) * value / half_life)


def tolerance(diff: float, full: float, zero: float) -> float:
    diff = abs(diff)
    if diff <= full:
        return 1.0
    if diff >= zero:
        return 0.0
    return 1.0 - (diff - full) / (zero - full)


def floor_for(factor: str, distance_mi: float | None) -> float:
    if factor in FLOORS_FIXED:
        return FLOORS_FIXED[factor]
    far = FLOORS_FAR.get(factor)
    if far is None:
        return 0.0
    if distance_mi is None:
        return far
    return far * min(1.0, max(0.0, distance_mi) / FLOOR_REF_MILES)


def has_distress_words(text) -> bool:
    if not isinstance(text, str) or not text:
        return False
    lowered = text.lower()
    return any(_word_in(lowered, kw) for kw in DISTRESS_KEYWORDS)


def _word_in(text: str, phrase: str) -> bool:
    start = text.find(phrase)
    while start != -1:
        end = start + len(phrase)
        before = text[start - 1] if start > 0 else " "
        after = text[end] if end < len(text) else " "
        if not before.isalnum() and not after.isalnum():
            return True
        start = text.find(phrase, start + 1)
    return False


def _positive(value) -> bool:
    return isinstance(value, (int, float)) and not isinstance(value, bool) and math.isfinite(value) and value > 0


def _known(value) -> bool:
    return isinstance(value, (int, float)) and not isinstance(value, bool) and math.isfinite(value)


def _row(factor: str, raw: float, known: bool, detail: str) -> dict:
    return {"factor": factor, "weight": WEIGHTS[factor], "raw": raw, "known": known, "detail": detail}


def score_comp(subject: dict, comp: dict, median_ppsf: float,
               half_life_days: float = RECENCY_HALF_LIFE_DAYS) -> tuple[float, list[dict], bool]:
    distance = comp.get("distance_mi")
    distance = distance if _known(distance) else None
    rows = []

    if distance is not None:
        rows.append(_row("Distance", decay(distance, DISTANCE_HALF_LIFE_MILES), True, f"{distance:.2f} mi"))
    else:
        rows.append(_row("Distance", 0.5, False, "distance unknown"))

    s_sqft, c_sqft = subject.get("sqft"), comp.get("sqft")
    if _positive(s_sqft) and _positive(c_sqft):
        pct = (c_sqft - s_sqft) / s_sqft
        rows.append(_row("Sqft", tolerance(pct, *SQFT_BAND), True, f"{int(c_sqft)} vs {int(s_sqft)} sqft ({pct:+.0%})"))
    else:
        rows.append(_row("Sqft", 0.5, False, "sqft unknown"))

    s_year, c_year = subject.get("year_built"), comp.get("year_built")
    if _positive(s_year) and _positive(c_year):
        rows.append(_row("Year built", tolerance(c_year - s_year, *YEAR_BAND), True, f"built {int(c_year)} vs {int(s_year)}"))
    else:
        rows.append(_row("Year built", 0.5, False, "year built unknown"))

    s_lot, c_lot = subject.get("lot_sqft"), comp.get("lot_sqft")
    if _positive(s_lot) and _positive(c_lot):
        pct = (c_lot - s_lot) / s_lot
        rows.append(_row("Lot size", tolerance(pct, *LOT_BAND), True, f"lot {int(c_lot):,} vs {int(s_lot):,} sqft ({pct:+.0%})"))
    else:
        rows.append(_row("Lot size", 0.5, False, "lot size unknown"))

    s_beds, c_beds = subject.get("beds"), comp.get("beds")
    if _positive(s_beds) and _positive(c_beds):
        delta = abs(c_beds - s_beds)
        s_baths, c_baths = subject.get("baths"), comp.get("baths")
        if _positive(s_baths) and _positive(c_baths):
            delta += abs(c_baths - s_baths)
        rows.append(_row("Bed/Bath", tolerance(delta, *BEDBATH_BAND), True, f"{c_beds:g}bd vs {s_beds:g}bd"))
    else:
        rows.append(_row("Bed/Bath", 0.5, False, "beds unknown"))

    days = comp.get("days_ago")
    if _known(days):
        rows.append(_row("Date sold", decay(days, half_life_days), True, f"sold {int(days)} days before"))
    else:
        rows.append(_row("Date sold", 0.5, False, "sale date unknown"))

    ppsf = comp.get("ppsf")
    words = has_distress_words(comp.get("text"))
    cheap = _positive(median_ppsf) and _positive(ppsf) and ppsf < median_ppsf * (1 - CONDITION_PRICE_GAP)
    detail = "distress words in listing" if words else (f"${ppsf:.0f}/sqft well under the pool" if cheap else "no distress signal")
    rows.append(_row("Condition", CONDITION_PENALTY if (words or cheap) else 1.0, True, detail))

    s_garage, c_garage = subject.get("garage"), comp.get("garage")
    if _known(s_garage) and _known(c_garage):
        rows.append(_row("Garage", tolerance(c_garage - s_garage, *GARAGE_BAND), True, f"{c_garage:g} vs {s_garage:g} spaces"))
    else:
        rows.append(_row("Garage", 0.5, False, "garage unknown"))

    s_st, c_st = subject.get("stories"), comp.get("stories")
    if _positive(s_st) and _positive(c_st):
        rows.append(_row("Stories", 1.0 if s_st == c_st else 0.0, True, f"{c_st:g} vs {s_st:g} stories"))
    else:
        rows.append(_row("Stories", 0.5, False, "stories unknown"))

    for row in rows:
        row["floor"] = floor_for(row["factor"], distance)
    eligible = not any(r["known"] and r["raw"] < r["floor"] for r in rows)
    known_weight = sum(r["weight"] for r in rows if r["known"])
    known_points = sum(r["raw"] * r["weight"] for r in rows if r["known"])
    total = known_points / known_weight * 100 if known_weight else 0.0
    return total, rows, eligible


def failed_floors(rows: list[dict]) -> str:
    return "; ".join(f"{r['factor']}: {r['detail']}" for r in rows if r["known"] and r["raw"] < r["floor"])


RENOVATED_LOW_Q, RENOVATED_HIGH_Q = 0.75, 0.90
RENOVATED_MIN_COMPS = 5


def weighted_percentile(pairs, q: float) -> float | None:
    items = sorted((v, w) for v, w in pairs if w > 0)
    total = sum(w for _, w in items)
    if total <= 0:
        return None
    running = 0.0
    for value, weight in items:
        running += weight
        if running >= q * total:
            return value
    return items[-1][0]


def weighted_median(pairs) -> float | None:
    return weighted_percentile(pairs, 0.5)


def renovated_range(pairs) -> tuple[float, float] | None:
    pairs = [(v, w) for v, w in pairs if w > 0]
    if len(pairs) < RENOVATED_MIN_COMPS:
        return None
    low = weighted_percentile(pairs, RENOVATED_LOW_Q)
    high = weighted_percentile(pairs, RENOVATED_HIGH_Q)
    if low is None or high is None:
        return None
    return low, high


def bulk_sale_keys(sales: list[tuple[str, float]]) -> set[tuple[str, float]]:
    groups = defaultdict(int)
    for key in sales:
        if key[0] and key[1]:
            groups[key] += 1
    return {key for key, count in groups.items() if count >= 2}


def ppsf_extremes(values: list[float]) -> list[bool]:
    clean = [v for v in values if _positive(v)]
    if len(clean) < PPSF_OUTLIER_MIN_POOL:
        return [False] * len(values)
    mid = median(clean)
    low, high = mid / PPSF_OUTLIER_MULTIPLE, mid * PPSF_OUTLIER_MULTIPLE
    return [not (_positive(v) and low <= v <= high) for v in values]


MARKET_BAND = 0.20
NEAREST_ANCHOR_N = 8
CONFIDENCE_TIERS = ((5, 0.25, 5), (5, 0.5, 4), (3, 1.0, 3), (1, float("inf"), 2))
TIER_LABELS = {5: "HIGH", 4: "HIGH", 3: "MEDIUM", 2: "LOW", 1: "LOW"}


def market_anchor(pairs) -> float | None:
    known = sorted((d, p) for d, p in pairs if _known(d) and _positive(p))
    if not known:
        return None
    return median(p for _, p in known[:NEAREST_ANCHOR_N])


def in_market(ppsf, anchor) -> bool:
    if not _positive(anchor) or not _positive(ppsf):
        return True
    return abs(ppsf / anchor - 1) <= MARKET_BAND


def confidence_tier(distances) -> int:
    known = [d for d in distances if _known(d)]
    for min_count, radius, tier in CONFIDENCE_TIERS:
        if sum(1 for d in known if d <= radius) >= min_count:
            return tier
    return 1
