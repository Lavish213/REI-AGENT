import time
from statistics import mean, median

import pandas as pd

TARGETS = {
    "median_ratio": (0.90, 1.10),
    "cod": (0.0, 15.0),
    "prd": (0.98, 1.03),
}


def ratio_study(pairs: list[tuple[float, float]]) -> dict:
    clean = [(v, p) for v, p in pairs if _positive(v) and _positive(p)]
    if not clean:
        return {"n": 0, "median_ratio": None, "cod": None, "prd": None, "within_10_pct": None,
                "within_20_pct": None, "meets": {}}
    ratios = [v / p for v, p in clean]
    med = median(ratios)
    cod = 100 * mean(abs(r - med) for r in ratios) / med
    prd = mean(ratios) / (sum(v for v, _ in clean) / sum(p for _, p in clean))
    stats = {
        "n": len(clean),
        "median_ratio": round(med, 3),
        "cod": round(cod, 1),
        "prd": round(prd, 3),
        "within_10_pct": round(sum(abs(r - 1) <= 0.10 + 1e-9 for r in ratios) / len(ratios), 3),
        "within_20_pct": round(sum(abs(r - 1) <= 0.20 + 1e-9 for r in ratios) / len(ratios), 3),
    }
    stats["meets"] = {k: lo <= stats[k] <= hi for k, (lo, hi) in TARGETS.items()}
    return stats


def _positive(x) -> bool:
    return isinstance(x, (int, float)) and not isinstance(x, bool) and x == x and x > 0


def summarize(results: list[dict]) -> dict:
    total = len(results)
    priced = [r for r in results if _positive(r.get("estimate"))]
    by_tier: dict[str, list] = {}
    for r in priced:
        by_tier.setdefault(str(r.get("confidence")), []).append((r["estimate"], r["sale_price"]))
    return {
        "sales_tested": total,
        "coverage": round(len(priced) / total, 3) if total else None,
        "overall": ratio_study([(r["estimate"], r["sale_price"]) for r in priced]),
        "by_confidence": {tier: ratio_study(p) for tier, p in sorted(by_tier.items())},
    }


def to_markdown(summary: dict, title: str) -> str:
    lines = [f"# {title}", "",
             f"Sales tested: {summary['sales_tested']} · got a value: "
             f"{_pct(summary['coverage'])}", "",
             "| Group | n | Median ratio (0.90–1.10) | COD (≤15) | PRD (0.98–1.03) | Within ±10% | Within ±20% |",
             "|---|---|---|---|---|---|---|"]
    rows = [("All", summary["overall"])] + list(summary["by_confidence"].items())
    for name, st in rows:
        if not st["n"]:
            lines.append(f"| {name} | 0 | – | – | – | – | – |")
            continue
        m = st["meets"]
        lines.append(f"| {name} | {st['n']} | {st['median_ratio']}{_flag(m['median_ratio'])} | "
                     f"{st['cod']}{_flag(m['cod'])} | {st['prd']}{_flag(m['prd'])} | "
                     f"{_pct(st['within_10_pct'])} | {_pct(st['within_20_pct'])} |")
    return "\n".join(lines) + "\n"


def _pct(x) -> str:
    return "–" if x is None else f"{x * 100:.0f}%"


def _flag(ok: bool) -> str:
    return " ✓" if ok else " ✗"


SFR_STYLES = {"SINGLE_FAMILY", "SFR", "HOUSE", "RANCH", "COLONIAL", "TUDOR"}


def _num(value):
    try:
        f = float(value)
    except (TypeError, ValueError):
        return None
    return f if f == f else None


def subjects_from_frame(df) -> list[dict]:
    out = []
    for row in df.to_dict("records"):
        price, sqft = _num(row.get("sold_price")), _num(row.get("sqft"))
        sold = pd.to_datetime(row.get("last_sold_date"), errors="coerce", utc=True)
        style = str(row.get("style") or "").upper()
        street = row.get("full_street_line") or row.get("street")
        if not price or price <= 0 or not sqft or sqft <= 0 or pd.isna(sold) or not street or not row.get("city"):
            continue
        if style and style not in SFR_STYLES:
            continue
        out.append({
            "address": street, "city": row["city"], "state": row.get("state") or "CA",
            "beds": int(_num(row.get("beds"))) if _num(row.get("beds")) is not None else None,
            "sqft": int(sqft), "sale_price": price, "sold_on": sold.date(),
            "latitude": _num(row.get("latitude")), "longitude": _num(row.get("longitude")),
        })
    return out


def run_backtest(subjects: list[dict], fetch, estimate, pause: float = 0.0) -> list[dict]:
    results = []
    for i, s in enumerate(subjects):
        try:
            frame = fetch(s["address"], s["city"], s["state"], as_of=s["sold_on"])
            r = estimate(frame, address=s["address"], beds=s["beds"], sqft=s["sqft"],
                         latitude=s["latitude"], longitude=s["longitude"], as_of=s["sold_on"])
        except Exception as error:
            r = {"arv_estimate": 0, "confidence": "ERROR", "error": type(error).__name__}
        estimate_dollars = (r.get("typical_value") or r.get("arv_estimate") or 0) / 100
        arv_dollars = (r.get("arv_estimate") or 0) / 100
        results.append({
            "address": s["address"], "city": s["city"], "sold_on": s["sold_on"].isoformat(),
            "sale_price": s["sale_price"], "estimate": estimate_dollars,
            "ratio": round(estimate_dollars / s["sale_price"], 3) if estimate_dollars else None,
            "arv": arv_dollars, "arv_basis": r.get("arv_basis"),
            "confidence": r.get("confidence"), "comp_count": r.get("comp_count", 0),
            "median_distance_miles": r.get("median_distance_miles"),
        })
        if pause and i < len(subjects) - 1:
            time.sleep(pause)
    return results
