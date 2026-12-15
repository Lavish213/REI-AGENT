import argparse
import asyncio
import json
import sys
from pathlib import Path

from loguru import logger

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from backend.evals.replay import replay, seller_turn_indexes, split_turns


def main() -> int:
    parser = argparse.ArgumentParser()
    source = parser.add_mutually_exclusive_group(required=True)
    source.add_argument("--call-id")
    source.add_argument("--transcript-file")
    parser.add_argument("--turn", type=int, required=True)
    parser.add_argument("--line", required=True)
    parser.add_argument("--variants", type=int, default=3)
    parser.add_argument("--out", default="replay-report.json")
    args = parser.parse_args()
    if args.call_id:
        from backend.lib.db import call_transcript
        transcript = call_transcript(args.call_id)
    else:
        transcript = Path(args.transcript_file).read_text()
    logger.info("replay seller_turns={}", len(seller_turn_indexes(split_turns(transcript))))
    report = asyncio.run(replay(transcript, args.turn, args.line, variants=args.variants))
    Path(args.out).write_text(json.dumps(report, indent=2))
    for item in report["replies"]:
        logger.info("variant words={} discloses_ai={} backstory={} banned={}", item["words"], item["discloses_ai"], item["backstory"], item["banned"])
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
