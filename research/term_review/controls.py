"""Compact, reproducible projection for the two controls in the browser."""

import argparse
import json
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
sys.path[:0] = [str(ROOT), str(ROOT / "src")]

from research.paired_review.study import expected, load
from research.term_review.calendar_grid import OUTPUT, SOUTH
from research.term_review.settling import ARMS, RESULTS, evaluate

JS = ROOT / "web" / "settle-data.js"


def pack(sample):
    return [sample["ms"], sample["listed"], sample["get"]]


def build():
    raw = load(RESULTS)
    results = evaluate(raw)
    arms = {}
    for key, (old, new) in ARMS.items():
        rows = []
        for n, run in enumerate(raw["rounds"], 1):
            for item in run:
                if item["arm"] != key:
                    continue
                rows.append(
                    {
                        "round": n,
                        "subject": item["subject"],
                        "before": pack(item["initial"]),
                        "series": [pack(p) for p in [*item["series"], item["terminal"]]],
                    }
                )
        arms[key] = {
            "wanted": "B.view" in expected(new),
            "before": "B.view" in expected(old),
            "summary": results[key],
            "rows": rows,
        }
    south = {k: sorted(s) for k, s in SOUTH.items()}
    return {
        "arms": arms,
        "offsets": raw["offsets"],
        "version": raw["version"],
        "calendar": load(OUTPUT),
        "duties": south,
    }


def render(data):
    return (
        "window.TERM_CONTROLS = "
        + json.dumps(data, ensure_ascii=False, separators=(",", ":"), allow_nan=False)
        + ";\n"
    )


if __name__ == "__main__":
    cli = argparse.ArgumentParser(description=__doc__)
    mode = cli.add_mutually_exclusive_group(required=True)
    mode.add_argument("--build", action="store_true")
    mode.add_argument("--check", action="store_true")
    args = cli.parse_args()
    script = render(build())
    if args.build:
        JS.write_text(script, encoding="utf-8")
    elif JS.read_text(encoding="utf-8") != script:
        raise SystemExit("Stale controls")
    print("Browser controls verified")
