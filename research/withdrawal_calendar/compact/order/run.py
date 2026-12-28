"""Compare source and interval group orders without changing any assignment ID."""

import argparse
import json
import sys
from collections import Counter
from functools import partial
from pathlib import Path

ROOT = Path(__file__).resolve().parents[4]
sys.path[:0] = [str(ROOT / "src"), str(ROOT)]

from accessrisk.compact_withdrawal import MAX_SOURCES, MAX_SPANS, MAX_STATES
from accessrisk.enterprise_fixture import AS_OF
from accessrisk.frontier_withdrawal import CompactLimit, solve
from accessrisk.withdrawal_calendar import WithdrawalCalendar
from research.withdrawal_calendar.compact import oracle
from research.withdrawal_calendar.compact import run as baseline
from research.withdrawal_calendar.compact.order import checks, fixtures
from research.withdrawal_calendar.oracle import require

OUTPUT = Path(__file__).with_name("results.json")
ORDERS = ("source", "min_open")


def _measure(review, flags, order):
    execute = partial(solve, review, review.employee, order=order, **flags)
    try:
        plan = execute()
    except CompactLimit as error:
        if error.reason != "states":
            raise
        return None, baseline._limit(error)

    # The order is independent of the state budget. Verify the observed threshold.
    stats = plan["stats"]
    peak = stats["peak_states"]
    require(execute(max_states=peak) | {"stats": stats} == plan, "At-peak replay differs")
    if peak > 1:
        try:
            execute(max_states=peak - 1)
        except CompactLimit as error:
            require(error.reason == "states" and error.observed == peak, "Unexpected stop")
        else:
            raise ValueError("Below-peak replay should have stopped")
    fields = ("peak_states", "transitions", "interval_evaluations", "order_checks", "peak_open")
    return plan, {"status": "exact", **{k: stats[k] for k in fields if k in stats}}


def _choice(plan):
    trial = plan["recommended"]
    return {
        "remove": trial["remove"],
        "remove_count": plan["remove_count"],
        **baseline._counts(plan),
        "outside_removed_item_days": trial["outside_removed_item_days"],
        "optional_lost_item_days": trial["optional_lost_item_days"],
        "remaining_conflict_region_days": trial["remaining_conflict_region_days"],
    }


def _illustrate(calendar, row, totals):
    review = calendar.prepare(row)
    plans = []
    totals.update(records=1)
    for flags in oracle.policies():
        old, source = _measure(review, flags, "source")
        new, scheduled = _measure(review, flags, "min_open")
        if old and new:
            require(old == new | {"stats": old["stats"]}, "Order changed a decision")
        plan = new or old
        if plan:
            checks.verify(calendar, row, plan)
        plans.append(
            flags
            | {"source": source, "min_open": scheduled, "choice": _choice(plan) if plan else None}
        )
        totals.update(
            decisions=1,
            source_exact=int(old is not None),
            min_open_exact=int(new is not None),
            gained=int(not old and new is not None),
            lost=int(not new and old is not None),
            both_limited=int(not plan),
        )
    return {
        "id": row["id"],
        "kind": row["kind"],
        "horizon": review.horizon,
        "sources": len(review.sources),
        "subsets": str(2 ** len(review.sources)),
        "prior_item_days": review.baseline()["prior_item_days"],
        "plans": plans,
    }


def study():
    calendar = WithdrawalCalendar()
    totals = Counter()
    examples = [_illustrate(calendar, case, totals) for case in fixtures.examples()]
    plans = [plan for case in examples for plan in case["plans"]]
    budgets = []
    for cap in (1, 4, 8, 32, MAX_STATES):
        counts = {
            order: sum(
                p[order]["status"] == "exact" and p[order]["peak_states"] <= cap for p in plans
            )
            for order in ORDERS
        }
        budgets.append({"max_states": cap, **counts})
    return {
        "schema": "withdrawal-order/1",
        "synthetic": True,
        "as_of": AS_OF.isoformat(),
        "limits": {"sources": MAX_SOURCES, "spans": MAX_SPANS, "states": MAX_STATES},
        "checks": {
            "small": oracle.check_small(calendar, solver=partial(solve, order="min_open")),
            "sparse": checks.sparse(calendar),
            "large": totals,
            "budgets": budgets,
        },
        "examples": examples,
    }


def main():
    cases = {row["id"]: row for row in fixtures.examples()}
    parser = argparse.ArgumentParser(description=__doc__, allow_abbrev=False)
    mode = parser.add_mutually_exclusive_group(required=True)
    mode.add_argument("--example", choices=cases)
    mode.add_argument("--check", action="store_true")
    mode.add_argument("--write", action="store_true")
    parser.add_argument("--order", choices=ORDERS, help="This comparison defaults to min_open")
    parser.add_argument("--candidates", type=int, nargs="*", help="Default to all sources")
    parser.add_argument("--preserve-optional", action="store_true")
    parser.add_argument("--conflicts-first", action="store_true")
    parser.add_argument("--max-states", type=int)
    args = parser.parse_args()
    if args.example:
        review = WithdrawalCalendar().prepare(cases[args.example])
        try:
            result = solve(
                review,
                args.example,
                args.candidates,
                preserve_optional=args.preserve_optional,
                conflicts_first=args.conflicts_first,
                max_states=MAX_STATES if args.max_states is None else args.max_states,
                order=args.order or "min_open",
            )
        except CompactLimit as error:
            print(json.dumps(baseline._limit(error), sort_keys=True))
            raise SystemExit(2) from None
        except ValueError as error:
            parser.error(str(error))
        print(json.dumps(result | baseline._counts(result), indent=2))
        return
    if (
        args.order
        or args.candidates is not None
        or args.preserve_optional
        or args.conflicts_first
        or args.max_states is not None
    ):
        parser.error("Selection and ordering arguments require --example")
    result = study()
    data = (
        json.dumps(result, sort_keys=True, separators=(",", ":"), allow_nan=False) + "\n"
    ).encode()
    if args.write:
        OUTPUT.write_bytes(data)
    if OUTPUT.read_bytes() != data:
        raise SystemExit("Ordered withdrawal study differs from saved results")
    print(json.dumps(result["checks"], sort_keys=True))


if __name__ == "__main__":
    main()
