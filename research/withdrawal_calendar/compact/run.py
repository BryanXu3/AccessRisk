"""Replay compact withdrawal comparisons or inspect one synthetic schedule."""

import argparse
import json
import sys
from collections import Counter
from pathlib import Path

ROOT = Path(__file__).resolve().parents[3]
sys.path[:0] = [str(ROOT / "src"), str(ROOT)]

from accessrisk.compact_withdrawal import MAX_SOURCES, MAX_SPANS, MAX_STATES, CompactLimit, solve
from accessrisk.enterprise_fixture import AS_OF
from accessrisk.joint_withdrawal import MAX_CANDIDATES
from accessrisk.withdrawal_calendar import WithdrawalCalendar
from research.withdrawal_calendar.compact import fixtures, oracle

OUTPUT = Path(__file__).with_name("results.json")


def _counts(plan):
    return {name: str(plan[name]) for name in ("feasible_count", "optimal_count")}


def _limit(error):
    return {
        "status": "limit",
        "reason": error.reason,
        "limit": error.limit,
        "observed": error.observed,
    }


def _summarize(plan):
    trial = plan["recommended"]
    return {
        "status": "exact",
        "keep": sorted(set(plan["candidates"]) - set(trial["remove"])),
        "remove_count": plan["remove_count"],
        **_counts(plan),
        "outside_removed_item_days": trial["outside_removed_item_days"],
        "optional_lost_item_days": trial["optional_lost_item_days"],
        "remaining_conflict_region_days": trial["remaining_conflict_region_days"],
        "stats": plan["stats"],
    }


def _illustrate(calendar, case, totals):
    review = calendar.prepare(case)
    totals.update(records=1)
    plans = []
    for flags in oracle.policies():
        totals.update(decisions=1)
        try:
            old = review.explain(review.employee, **flags)
        except ValueError as error:
            if str(error) != f"Exact search supports up to {MAX_CANDIDATES} eligible sources":
                raise
            old = None
            totals.update(legacy_limited=1)
        try:
            result = solve(review, review.employee, **flags)
        except CompactLimit as error:
            if case["id"] != "D04" or flags["preserve_optional"] or error.reason != "states":
                raise
            plans.append(flags | _limit(error))
            totals.update(limited=1)
            continue
        oracle.check_formula(case, calendar, result)
        if old is not None:
            oracle.compare(old, result)
        plans.append(flags | _summarize(result))
        totals.update(exact=1, beyond_legacy=int(old is None))

    return {
        "id": review.employee,
        "kind": case["kind"],
        "sources": len(review.sources),
        "subsets": str(2 ** len(review.sources)),
        "horizon": review.horizon,
        "prior_item_days": review.baseline()["prior_item_days"],
        "plans": plans,
    }


def study():
    calendar = WithdrawalCalendar()
    checks = {"small": oracle.check_small(calendar), "large": Counter()}
    return {
        "schema": "withdrawal-compact/1",
        "synthetic": True,
        "as_of": AS_OF.isoformat(),
        "limits": {"sources": MAX_SOURCES, "spans": MAX_SPANS, "states": MAX_STATES},
        "checks": checks,
        "examples": [_illustrate(calendar, case, checks["large"]) for case in fixtures.examples()],
    }


def command(description, examples, solver, replay, output):
    cases = {row["id"]: row for row in examples()}
    parser = argparse.ArgumentParser(description=description, allow_abbrev=False)
    mode = parser.add_mutually_exclusive_group(required=True)
    mode.add_argument("--example", choices=cases)
    mode.add_argument("--check", action="store_true")
    mode.add_argument("--write", action="store_true")
    parser.add_argument("--candidates", type=int, nargs="*", help="Default to all scheduled IDs")
    parser.add_argument("--preserve-optional", action="store_true")
    parser.add_argument("--conflicts-first", action="store_true")
    parser.add_argument("--max-states", type=int, help="Reduce the per-layer state budget")
    args = parser.parse_args()
    if args.example:
        review = WithdrawalCalendar().prepare(cases[args.example])
        try:
            plan = solver(
                review,
                review.employee,
                args.candidates,
                preserve_optional=args.preserve_optional,
                conflicts_first=args.conflicts_first,
                max_states=MAX_STATES if args.max_states is None else args.max_states,
            )
        except CompactLimit as error:
            print(json.dumps(_limit(error), sort_keys=True))
            raise SystemExit(2) from None
        except ValueError as error:
            parser.error(str(error))
        print(json.dumps(plan | _counts(plan), indent=2))
        return
    if (
        args.candidates is not None
        or args.preserve_optional
        or args.conflicts_first
        or args.max_states is not None
    ):
        parser.error("Candidates, switches and custom limits require --example")
    result = replay()
    data = (
        json.dumps(result, sort_keys=True, separators=(",", ":"), allow_nan=False) + "\n"
    ).encode()
    if args.write:
        output.write_bytes(data)
    if output.read_bytes() != data:
        raise SystemExit("Replayed compact study differs from saved results")
    print(json.dumps(result["checks"], sort_keys=True))


def main():
    command(__doc__, fixtures.examples, solve, study, OUTPUT)


if __name__ == "__main__":
    main()
