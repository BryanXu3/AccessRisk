"""Explain a synthetic calendar selection or replay all short withdrawal comparisons."""

import argparse
import json
import sys
from collections import Counter
from pathlib import Path

ROOT = Path(__file__).resolve().parents[3]
sys.path[:0] = [str(ROOT / "src"), str(ROOT)]

from accessrisk.enterprise_fixture import AS_OF
from accessrisk.withdrawal_calendar import WithdrawalCalendar
from research.withdrawal_calendar.options import fixtures, reference

OUTPUT = Path(__file__).with_name("results.json")


def study():
    calendar = WithdrawalCalendar()
    checks = {"examples": Counter(), "controls": Counter()}
    saved = []
    for case in fixtures.examples():
        reference.check_record(calendar, case, checks["examples"])
        if case["id"] in ("C05", "C06"):
            review = calendar.prepare(case)
            decision = review.explain(case["id"], case["focus"])
            saved.append({**case, "decision": decision})
    for case in fixtures.controls():
        reference.check_record(calendar, case, checks["controls"])
    checks["legacy"] = reference.check_legacy(calendar)
    return {
        "schema": "withdrawal-options/1",
        "synthetic": True,
        "as_of": AS_OF.isoformat(),
        "checks": checks,
        "examples": saved,
    }


def main():
    cases = {case["id"]: case for case in fixtures.examples()}
    parser = argparse.ArgumentParser(description=__doc__, allow_abbrev=False)
    mode = parser.add_mutually_exclusive_group(required=True)
    mode.add_argument("--example", choices=cases)
    mode.add_argument("--check", action="store_true")
    mode.add_argument("--write", action="store_true")
    selection = parser.add_mutually_exclusive_group()
    selection.add_argument(
        "--candidates", type=int, nargs="*", help="Default to the example's focus"
    )
    selection.add_argument(
        "--remove", type=int, nargs="*", help="Simulate these IDs without ranking"
    )
    parser.add_argument("--preserve-optional", action="store_true")
    parser.add_argument("--conflicts-first", action="store_true")
    args = parser.parse_args()
    if args.example:
        case = cases[args.example]
        review = WithdrawalCalendar().prepare(case)
        try:
            if args.remove is not None:
                if args.preserve_optional or args.conflicts_first:
                    parser.error("Policy switches cannot be used with --remove")
                decision = review.simulate(args.example, args.remove)
            else:
                decision = review.explain(
                    args.example,
                    case["focus"] if args.candidates is None else args.candidates,
                    preserve_optional=args.preserve_optional,
                    conflicts_first=args.conflicts_first,
                )
        except ValueError as error:
            parser.error(str(error))
        print(json.dumps(decision, indent=2))
        return
    if (
        args.remove is not None
        or args.candidates is not None
        or args.preserve_optional
        or args.conflicts_first
    ):
        parser.error("Selections and policy switches require --example")
    result = study()
    encoded = (
        json.dumps(result, sort_keys=True, allow_nan=False, separators=(",", ":")) + "\n"
    ).encode()
    if args.write:
        OUTPUT.write_bytes(encoded)
    if OUTPUT.read_bytes() != encoded:
        raise SystemExit("Withdrawal options differ from the saved results")
    print(json.dumps(result["checks"], sort_keys=True))


if __name__ == "__main__":
    main()
