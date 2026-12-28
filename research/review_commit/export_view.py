"""Publish only the validated two-reviewer schedules, never a database or user records."""

import argparse
import json
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
sys.path[:0] = [str(ROOT), str(ROOT / "src")]

from research.review_commit.model import OBSERVATIONS, PAIRS, compact, verify

TARGET = ROOT / "web/joint-commit-data.js"


def render():
    observed = json.loads(OBSERVATIONS.read_bytes())
    summary = verify(observed)
    data = {**observed, "pairs": PAIRS, "summary": summary}
    return f"globalThis.JOINT_COMMIT = {compact(data)};\n".encode()


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    options = parser.add_mutually_exclusive_group(required=True)
    options.add_argument("--check", action="store_true")
    options.add_argument("--write", action="store_true")
    args = parser.parse_args()
    result = render()
    if args.write:
        TARGET.write_bytes(result)
    elif TARGET.read_bytes() != result:
        raise SystemExit("Schedule data differ. Recheck observations before --write.")
    print(f"Verified {TARGET.name}: {len(result):,} bytes")


if __name__ == "__main__":
    main()
