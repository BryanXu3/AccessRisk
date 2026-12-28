"""Replay interval settlement, comparing identical inputs with full-coverage search."""

import sys
from collections import Counter
from pathlib import Path

ROOT = Path(__file__).resolve().parents[3]
sys.path[:0] = [str(ROOT / "src"), str(ROOT)]

from accessrisk import compact_withdrawal as compact
from accessrisk.enterprise_fixture import AS_OF
from accessrisk.frontier_withdrawal import CompactLimit, solve
from accessrisk.withdrawal_calendar import WithdrawalCalendar
from research.withdrawal_calendar.compact import fixtures, oracle, run
from research.withdrawal_calendar.oracle import require

OUTPUT = Path(__file__).with_name("frontier.json")


def examples():
    yield from fixtures.examples()
    yield fixtures.staggered()


def check_cycle(plan, n, *, interleaved=False):
    # Adjacent withdrawals on the 2n-cycle would lose coverage. Independent
    # sets on a cycle have Lucas counts. The two alternating sets are largest.
    a, b = 2, 1
    for _ in range(2 * n):
        a, b = b, a + b
    remove = list(range(1, 2 * n, 2) if interleaved else range(1, n + 1))
    require(
        plan["feasible_count"] == a
        and plan["optimal_count"] == 2
        and plan["recommended"]["remove"] == remove
        and not plan["recommended"]["lost_item_days"],
        "Staggered cycle disagrees with independent counts",
    )


def _cycles(calendar):
    decisions = 0
    for n in range(1, 7):
        review = calendar.prepare(fixtures.staggered(n))
        for flags in oracle.policies():
            plan = solve(review, review.employee, **flags)
            oracle.compare(review.explain(review.employee, **flags), plan)
            check_cycle(plan, n)
            decisions += 1
    # A separate ID assignment probes order sensitivity without retrying an overrun.
    paired = calendar.prepare(fixtures.staggered(interleaved=True))
    probe = solve(paired, paired.employee)
    check_cycle(probe, 32, interleaved=True)
    return {"scaled_decisions": decisions, "interleaved_stats": probe["stats"]}


def _illustrate(calendar, case, totals):
    review = calendar.prepare(case)
    totals.update(records=1)
    plans = []
    for flags in oracle.policies():
        totals.update(decisions=1)
        try:
            original = compact.solve(review, review.employee, **flags)
        except CompactLimit as error:
            if error.reason != "states" or case["id"] not in {"D04", "D06"}:
                raise
            original = None
            totals.update(compact_limited=1)

        try:
            result = solve(review, review.employee, **flags)
        except CompactLimit as error:
            if case["id"] != "D06" or error.reason != "states":
                raise
            plans.append(flags | run._limit(error))
            totals.update(limited=1)
            continue
        if original is not None:
            require(original == result | {"stats": original["stats"]}, "Shared fields differ")
        oracle.check_formula(case, calendar, result)
        plans.append(flags | run._summarize(result))
        totals.update(exact=1, beyond_compact=int(original is None))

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
    checks = {
        "small": oracle.check_small(calendar, solver=solve),
        "large": Counter(),
        "cycle": _cycles(calendar),
    }
    return {
        "schema": "withdrawal-frontier/1",
        "synthetic": True,
        "as_of": AS_OF.isoformat(),
        "limits": {
            "sources": compact.MAX_SOURCES,
            "spans": compact.MAX_SPANS,
            "states": compact.MAX_STATES,
        },
        "checks": checks,
        "examples": [_illustrate(calendar, case, checks["large"]) for case in examples()],
    }


if __name__ == "__main__":
    run.command(__doc__, examples, solve, study, OUTPUT)
