"""Verify the schedule table by default. --postgres starts only the isolated test fixture."""

import argparse
import json
import signal
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
sys.path[:0] = [str(ROOT), str(ROOT / "src")]
from research.review_commit.model import OBSERVATIONS, compact, verify


def stop(signum, _):
    raise SystemExit(128 + signum)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--postgres", action="store_true", help="Repeat both-session trials")
    parser.add_argument("--write", action="store_true", help="Save validated new observations")
    args = parser.parse_args()
    if args.write and not args.postgres:
        parser.error("--write requires --postgres")
    if args.postgres:
        from research.review_commit.postgres import run

        signal.signal(signal.SIGTERM, stop)
        data = run()
    else:
        data = json.loads(OBSERVATIONS.read_bytes())
    summary = verify(data)
    encoded = (compact(data) + "\n").encode("utf-8")
    if args.write:
        OBSERVATIONS.write_bytes(encoded)
    elif OBSERVATIONS.read_bytes() != encoded:
        raise ValueError("Recorded and recomputed observations differ")
    print("Native PostgreSQL replay" if args.postgres else "Offline verification of saved trials")
    for method, totals in summary.items():
        print(method, compact(totals))


if __name__ == "__main__":
    main()
