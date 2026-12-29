"""Recompute the public casebook or calculate suggestions from a private offline input."""

import argparse
import json
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
sys.path[:0] = [str(ROOT), str(ROOT / "src")]
from research.paired_review.study import RESULTS, WEB, load, plan, verify_run, web


def main():
    p = argparse.ArgumentParser(description=__doc__)
    options = p.add_mutually_exclusive_group()
    options.add_argument("--check", action="store_true")
    options.add_argument("--build", action="store_true")
    options.add_argument("--compare", type=Path)
    options.add_argument(
        "--input", type=Path, help="Offline JSON snapshot. No live reads or writes."
    )
    p.add_argument("--case", help="Print one plan as JSON")
    args = p.parse_args()
    record = load(RESULTS)
    data = verify_run(record)
    if args.input:
        result = plan(load(args.input), record["calibration"])
        if not args.case:
            print(json.dumps(result, ensure_ascii=False, indent=2))
            return
        data = result
    if args.compare:
        # Timing and the immediate listing are observations, never acceptance criteria.
        fresh = verify_run(load(args.compare))
        for item in (fresh, data):
            item["stats"].pop("elapsed_ms")
            for r in item["cases"]:
                for step in r["steps"]:
                    step.pop("immediate", None)
        if fresh != data:
            raise SystemExit("Different cold reads or plans")
    if args.build:
        WEB.write_text(web(data), encoding="utf-8")
    if args.check and WEB.read_text(encoding="utf-8") != web(data):
        raise SystemExit("Stale web evidence")
    if args.case:
        (row,) = [r for r in data["cases"] if r["id"] == args.case]
        print(json.dumps(row, ensure_ascii=False, indent=2))
        return
    for r in data["cases"]:
        print(r["id"], r["status"], " → ".join(s["change"] for s in r["steps"]) or r["reason"])
    print("Checked paired checkpoints:", data["stats"]["checked"], "+ 4 ERP-first controls")


if __name__ == "__main__":
    main()
