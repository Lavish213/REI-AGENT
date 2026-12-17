"""Backtest the comps engine against real sales.

For each recent San Joaquin single-family sale, price the house as of the day before it
sold, using only sales from before that day, then compare with what it actually sold for.

    python -m scripts.backtest_comps --sample 300
    python -m scripts.backtest_comps --sample 50 --location "Stockton, CA"

Needs Realtor.com access (run on Railway or a laptop). Writes a markdown summary and the
per-sale JSON to docs/test-evidence/. Run it before and after every comps change.
"""
import argparse
import json
import os
import random
import subprocess
import sys
import time
from datetime import datetime, timezone

sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))

from backend.comps.accuracy import summarize, to_markdown  # noqa: E402

SFR_STYLES = {"SINGLE_FAMILY", "SFR", "HOUSE", "RANCH", "COLONIAL", "TUDOR"}


def _num(value):
    try:
        f = float(value)
    except (TypeError, ValueError):
        return None
    return f if f == f else None


def subjects_from_frame(df) -> list[dict]:
    """Usable sold single-family homes: price, sqft, street, city and a sale date."""
    import pandas as pd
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
    """fetch(address, city, state, as_of) -> frame or None;
    estimate(frame, address=, beds=, sqft=, latitude=, longitude=, as_of=) -> result dict."""
    results = []
    for i, s in enumerate(subjects):
        try:
            frame = fetch(s["address"], s["city"], s["state"], as_of=s["sold_on"])
            r = estimate(frame, address=s["address"], beds=s["beds"], sqft=s["sqft"],
                         latitude=s["latitude"], longitude=s["longitude"], as_of=s["sold_on"])
        except Exception as error:  # one bad house must not stop the run
            r = {"arv_estimate": 0, "confidence": "ERROR", "error": type(error).__name__}
        estimate_dollars = (r.get("arv_estimate") or 0) / 100
        results.append({
            "address": s["address"], "city": s["city"], "sold_on": s["sold_on"].isoformat(),
            "sale_price": s["sale_price"], "estimate": estimate_dollars,
            "ratio": round(estimate_dollars / s["sale_price"], 3) if estimate_dollars else None,
            "confidence": r.get("confidence"), "comp_count": r.get("comp_count", 0),
            "median_distance_miles": r.get("median_distance_miles"),
        })
        if pause and i < len(subjects) - 1:
            time.sleep(pause)
    return results


def _git_sha() -> str:
    try:
        return subprocess.check_output(["git", "rev-parse", "--short", "HEAD"], text=True).strip()
    except Exception:
        return "unknown"


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("--location", default="San Joaquin County, CA")
    ap.add_argument("--sample", type=int, default=300)
    ap.add_argument("--past-days", type=int, default=180, help="how far back to pick test sales")
    ap.add_argument("--seed", type=int, default=7, help="same seed = same houses, for before/after runs")
    ap.add_argument("--pause", type=float, default=1.0, help="seconds between Realtor.com requests")
    ap.add_argument("--out", default=os.path.join(os.path.dirname(__file__), "..", "docs", "test-evidence"))
    args = ap.parse_args(argv)

    from homeharvest import scrape_property
    from backend.comps.homeharvest import estimate_from_sales, fetch_sold

    pool = subjects_from_frame(scrape_property(location=args.location, listing_type="sold", past_days=args.past_days))
    pool.sort(key=lambda s: (s["address"], s["sold_on"]))
    subjects = random.Random(args.seed).sample(pool, min(args.sample, len(pool)))
    print(f"{len(pool)} usable sales; testing {len(subjects)}", file=sys.stderr)

    results = run_backtest(subjects, fetch_sold, estimate_from_sales, pause=args.pause)
    summary = summarize(results)
    stamp = datetime.now(timezone.utc).strftime("%Y-%m-%d")
    sha = _git_sha()
    os.makedirs(args.out, exist_ok=True)
    base = os.path.join(args.out, f"comps-backtest-{stamp}-{sha}")
    with open(base + ".json", "w") as f:
        json.dump({"location": args.location, "seed": args.seed, "commit": sha, "summary": summary, "sales": results}, f, indent=1)
    md = to_markdown(summary, f"Comps backtest {stamp} · commit {sha} · {args.location}")
    with open(base + ".md", "w") as f:
        f.write(md)
    print(md)
    return 0


if __name__ == "__main__":
    sys.exit(main())
