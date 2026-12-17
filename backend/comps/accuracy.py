"""How close our values come to real sale prices.

Ratio-study statistics as defined in the IAAO Standard on Ratio Studies (public
definitions; written here from the formulas, not copied from any codebase):

  ratio        = our value / actual sale price
  median ratio = middle ratio; 1.00 means no overall bias
  COD          = 100 x mean(|ratio - median|) / median; spread of errors, lower is better
  PRD          = mean(ratio) / (sum(values) / sum(prices)); above 1 means cheap houses are
                 overvalued relative to expensive ones, below 1 the reverse
"""
from statistics import mean, median

# IAAO targets for older single-family homes.
TARGETS = {
    "median_ratio": (0.90, 1.10),
    "cod": (0.0, 15.0),
    "prd": (0.98, 1.03),
}


def ratio_study(pairs: list[tuple[float, float]]) -> dict:
    """pairs: (our_value, sale_price), both positive. Returns the statistics and
    whether each meets its target; None statistics when there's nothing to measure."""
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
    """results: one dict per backtested sale with sale_price, estimate (0 = none) and
    confidence. Returns coverage plus a ratio study overall and per confidence."""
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
