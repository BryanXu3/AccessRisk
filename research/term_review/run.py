"""Rebuild the bundled study, project a local roster or recheck one approved handoff."""

import argparse
import json
import os
import sys
from collections import Counter
from dataclasses import asdict
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
sys.path[:0] = [str(ROOT), str(ROOT / "src")]
from accessrisk.term_guard import recheck
from accessrisk.term_intake import read_roster, strict_json
from accessrisk.term_review import MAX_BYTES, RosterError, check, forecast
from research.paired_review.study import load
from research.term_review.observations import EVIDENCE, HERE, ROSTER, model, verify
from research.term_review.settling import RESULTS, evaluate

WEB = ROOT / "web/term-evidence.js"
HANDOFFS = HERE / "handoffs"


def project(prior, now, receipts, model):
    item = recheck(prior, now, receipts, model)
    return {"schema": "accessrisk.recheck.v1", **asdict(item)}


def demo_guards(data):
    prior = load(HANDOFFS / "approved.json")
    latest = load(ROSTER)
    m = model()
    previous = forecast(prior, m)
    for uid, expected in (("T05", "partial"), ("T06", "stale"), ("T07", "stale")):
        ack = load(HANDOFFS / (uid + ".json"))
        check(ack["approval"]["id"] == uid, "Wrong subject")
        result = project(prior, latest, ack, m)
        check(result["status"] == expected, "Handoff drift")
        point = next(r for r in data["cases"] if r["id"] == uid)["points"][0]
        original = next(r for r in previous["cases"] if r["id"] == uid)["points"][0]
        check(
            (result["next_step"] == point["steps"][0]["change"])
            if uid == "T05"
            else result["next_step"] is None,
            "Suggested action drift",
        )
        point["guard"] = {
            "status": expected,
            "reason": result["reason"],
            "old_steps": [s["change"] for s in original["steps"]],
        }
    return data


def render(data):
    return (
        "window.TERM_REVIEW = "
        + json.dumps(data, ensure_ascii=False, indent=2, allow_nan=False)
        + ";\n"
    )


def write_report(data, path):
    # Never write a private report into assets or overwrite a prior export.
    if path is None:
        print(json.dumps(data, ensure_ascii=False, indent=2, allow_nan=False))
        return
    check(not path.is_symlink(), "Output must be a new, non-symlink file")
    dest = path.resolve()
    check(dest.suffix.lower() == ".json", "Use a JSON output path")
    check(
        not dest.is_relative_to(ROOT) or dest.is_relative_to(ROOT / "private"),
        "Inside this checkout use private/ for reports",
    )
    raw = (
        json.dumps(data, ensure_ascii=False, separators=(",", ":"), allow_nan=False) + "\n"
    ).encode()
    check(
        len(raw) <= MAX_BYTES, "Report exceeds 3 MiB. Reduce the horizon using a complete roster."
    )
    with os.fdopen(os.open(dest, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600), "wb") as f:
        f.write(raw)


def main():
    cli = argparse.ArgumentParser(description=__doc__)
    mode = cli.add_mutually_exclusive_group()
    mode.add_argument("--check", action="store_true")
    mode.add_argument("--build", action="store_true", help="Only render bundled and verified data")
    mode.add_argument(
        "--compare", type=Path, help="Check a fresh native run against the same contracts"
    )
    mode.add_argument(
        "--input", type=Path, help="Local roster JSON file or controlled CSV directory"
    )
    cli.add_argument("--output", type=Path, help="New private JSON file, defaults to stdout")
    cli.add_argument("--approved", type=Path, help="Previously approved roster")
    cli.add_argument("--handoff", type=Path, help="Observed handoff trail")
    cli.add_argument("--case", help="Print one example, e.g. T01")
    args = cli.parse_args()
    if bool(args.approved) != bool(args.handoff) or (
        (args.output or args.approved) and not args.input
    ):
        cli.error("--approved and --handoff go together, and private files require --input")
    if args.case and (args.input or args.build or args.compare or args.check):
        cli.error("--case prints a bundled case only")
    if args.input:
        fresh = read_roster(args.input)
        if args.handoff:
            result = project(read_roster(args.approved), fresh, strict_json(args.handoff), model())
        else:
            result = forecast(fresh, model())
        write_report(result, args.output)
        return
    data = demo_guards(verify(load(EVIDENCE)))
    if args.compare:
        fresh = demo_guards(verify(strict_json(args.compare)))
        for doc in [data, fresh]:
            for case in doc["cases"]:
                for p in case["points"]:
                    if p["probe"]:
                        del p["probe"]["samples"]
        check(fresh == data, "Confirmed outcomes differ")
        print(
            "All calendar checkpoints and terminal readbacks agree. Sampling times are independent."
        )
        return
    if args.case:
        row = next((r for r in data["cases"] if r["id"] == args.case), None)
        if row is None:
            cli.error("Unknown reference case")
        print(json.dumps(row, ensure_ascii=False, indent=2))
        return
    check(
        read_roster(HERE / "exports") == load(ROSTER),
        "CSV roster drift",
    )
    warm = evaluate(load(RESULTS))
    if args.build:
        WEB.write_text(render(data), encoding="utf-8")
    if args.check:
        check(WEB.read_text(encoding="utf-8") == render(data), "Stale term evidence")
    pts = [p for row in data["cases"] for p in row["points"]]
    print("Boundary decisions", dict(Counter(p["status"] for p in pts)))
    print("Paired readbacks", sum(bool(p["before"]) + len(p["steps"]) for p in pts))
    print("Continuous-process controls", sum(row["subjects"] for row in warm.values()))


if __name__ == "__main__":
    try:
        main()
    except (ValueError, KeyError, TypeError, OverflowError, RecursionError, OSError) as error:
        if isinstance(error, RosterError):
            print(str(error), file=sys.stderr)
        elif isinstance(error, FileExistsError):
            print("Output already exists", file=sys.stderr)
        else:
            print(
                "Cannot verify input files or evidence. Check the schema and paths.",
                file=sys.stderr,
            )
        sys.exit(2)
