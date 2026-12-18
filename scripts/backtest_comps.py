import argparse
import json
import os
import random
import subprocess
import sys
from datetime import datetime, timezone

sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))

from loguru import logger

from backend.comps.accuracy import run_backtest, subjects_from_frame, summarize, to_markdown


def _git_sha() -> str:
    try:
        return subprocess.check_output(["git", "rev-parse", "--short", "HEAD"], text=True).strip()
    except Exception:
        return "unknown"


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description="Price recent sales as of the day they sold and compare with the real price. Needs Realtor.com access.")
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
    logger.info("{} usable sales; testing {}", len(pool), len(subjects))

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
    logger.info("backtest written to {}.md\n{}", base, md)
    return 0


if __name__ == "__main__":
    sys.exit(main())
