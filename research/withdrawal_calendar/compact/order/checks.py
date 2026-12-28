"""Independent small enumeration, closed-form costs and daily checks for both orders."""

from collections import Counter
from itertools import combinations, permutations

from accessrisk.frontier_withdrawal import solve
from research.withdrawal_calendar import oracle as daily
from research.withdrawal_calendar.compact import fixtures as designs
from research.withdrawal_calendar.compact import frontier, oracle
from research.withdrawal_calendar.options import fixtures as options
from research.withdrawal_calendar.oracle import require


def sparse(calendar):
    """Exhaust every assignment of sparse IDs and every pool on four small schedules."""
    cases = [r for r in options.examples() if r["id"] in ("C05", "C06")]
    cases += [list(designs.examples(scale=1))[1], designs.staggered(2)]
    totals = Counter()
    for case in cases:
        sources = sorted({g["source"] for g in case["grants"]})
        ids = (2, 19, 101, 901)[: len(sources)]
        for numbering in permutations(ids):
            index = dict(zip(sources, numbering, strict=True))
            rows = [g | {"source": index[g["source"]]} for g in reversed(case["grants"])]
            review = calendar.prepare(case | {"grants": rows})
            totals.update(numberings=1)
            for size in range(len(ids) + 1):
                for pool in combinations(ids, size):
                    totals.update(pools=1)
                    for flags in oracle.policies():
                        old = review.explain(review.employee, pool, **flags)
                        plan = solve(
                            review, review.employee, reversed(pool), order="min_open", **flags
                        )
                        oracle.compare(old, plan)
                        totals.update(decisions=1, tied_decisions=int(old["optimal_count"] > 1))
    return totals


def _rotation(plan):
    strict, first = plan["preserve_optional"], plan["conflicts_first"]
    if strict:
        # Both desks need lookup and dashboard. In the north only admin supplies both.
        count = 5**10 * 2**4
        remove = [17 + day if day % 7 < 5 else 31 + day for day in range(14)]
        excess, optional, conflict = 60, 0, 13
    else:
        # On day 13 only the maker supplies required reconciliation.
        count = 2**13 * 6**10 * 3**4
        remove = list(range(17, 31))
        if first:
            remove += list(range(3, 16))
        excess, optional, conflict = 84, 51 if first else 12, 0 if first else 13
    trial = plan["recommended"]
    require(
        plan["feasible_count"] == count
        and plan["optimal_count"] == 1
        and plan["prior_item_days"] == 4
        and trial["remove"] == sorted(remove)
        and trial["lost_item_days"] == 0
        and trial["outside_removed_item_days"] == excess
        and trial["optional_lost_item_days"] == optional
        and trial["remaining_conflict_region_days"] == conflict,
        "Rotation formula differs from the selected plan",
    )


def verify(calendar, record, plan):
    if record["id"] in ("D01", "D02", "D03", "D04", "D05"):
        oracle.check_formula(record, calendar, plan)
        return
    if record["id"] == "D06":
        frontier.check_cycle(plan, 32)
    elif record["id"] == "D08":
        _rotation(plan)
    else:
        raise ValueError("Unexpected exact decision for the stress case")
    days = daily.daily(record)
    baseline = calendar.prepare(record).baseline()
    daily.check_baseline(record, days, calendar.policy_atoms, baseline)
    require(plan["prior"] == baseline["prior"], "Prior coverage changed")
    trial = plan["recommended"]
    daily.check_trial(days, calendar.policy_atoms, trial["remove"], trial)
