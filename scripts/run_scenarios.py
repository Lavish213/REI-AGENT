import argparse
import asyncio
import json
import sys
from pathlib import Path

from loguru import logger

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from backend.evals.scenarios import run_suite


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--only", nargs="*")
    parser.add_argument("--max-turns", type=int, default=20)
    parser.add_argument("--grade", action="store_true")
    parser.add_argument("--out", default="scenario-report.json")
    args = parser.parse_args()
    report = asyncio.run(run_suite(args.only, max_turns=args.max_turns, grade=args.grade))
    Path(args.out).write_text(json.dumps(report, indent=2))
    logger.info("scenarios total={} valid={} passed={} invalid={}", report["total"], report["valid"], report["passed"], report["invalid"])
    for failure in report["accuracy_failures"]:
        logger.error("accuracy_failure {}", failure)
    for failure in report["experience_failures"]:
        logger.warning("experience_failure {}", failure)
    return 1 if report["accuracy_failures"] or report["valid"] < report["total"] else 0


if __name__ == "__main__":
    raise SystemExit(main())
