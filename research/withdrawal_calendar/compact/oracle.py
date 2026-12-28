"""Closed-form counts for five designs and direct comparisons with the old enumerator."""

from collections import Counter
from itertools import chain, combinations, product

from accessrisk.compact_withdrawal import solve
from research.withdrawal_calendar import oracle as daily
from research.withdrawal_calendar.compact import fixtures
from research.withdrawal_calendar.options import fixtures as small
from research.withdrawal_calendar.oracle import require


def policies():
    for strict, first in product((False, True), repeat=2):
        yield {"preserve_optional": strict, "conflicts_first": first}


def check_formula(record, calendar, plan):
    """Count kept sets by hand. Validate the actual winning windows with a daily replay."""
    key = record["id"]
    size = len({g["source"] for g in record["grants"]})
    strict, first = plan["preserve_optional"], plan["conflicts_first"]
    conflicts = excess = optional = prior = 0
    if key == "D01":
        feasible = 2**size - 1
        ties, keep = size, [size]
    elif key == "D02":
        n = size // 4
        any_subset, nonempty = 2**n, 2**n - 1
        # One north source is essential. East needs a split source or both short shifts.
        feasible = nonempty * (nonempty * any_subset**2 + nonempty**2)
        ties, keep = n**2, [n, size]
        prior, excess = 6, 12
    elif key == "D03":
        n = size // 2
        feasible = (2**n - 1) * (2**n - int(strict))
        if first and not strict:
            ties, keep, optional = n, [n], 12
        else:
            ties, keep, conflicts = n**2, [n, size], 4
    elif key == "D04":
        feasible = 1 if strict else 2 ** (size - 1)
        ties, keep = 1, list(range(1, size + 1))
    elif key == "D05":
        n = size // 2
        # Condition on the latest ending prefix. At least one suffix must start by k.
        feasible = sum(2 ** (k - 1) * (2**n - 2 ** (n - k)) for k in range(1, n + 1))
        ties, keep = n * (n + 1) // 2, [n, size]
    else:
        raise ValueError("No formula for this case")

    removed = sorted(set(range(1, size + 1)) - set(keep))
    trial = plan["recommended"]
    require(
        plan["feasible_count"] == feasible
        and plan["optimal_count"] == ties
        and plan["remove_count"] == len(removed)
        and trial["remove"] == removed,
        "Closed-form count or chosen IDs differ",
    )
    require(
        plan["prior_item_days"] == prior
        and trial["lost_item_days"] == 0
        and trial["outside_removed_item_days"] == excess
        and trial["optional_lost_item_days"] == optional
        and trial["remaining_conflict_region_days"] == conflicts,
        "Closed-form costs differ",
    )
    days = daily.daily(record)
    baseline = calendar.prepare(record).baseline()
    require(plan["prior"] == baseline["prior"], "Prior evidence differs")
    daily.check_baseline(record, days, calendar.policy_atoms, baseline)
    daily.check_trial(days, calendar.policy_atoms, removed, trial)


def compare(old, plan):
    require(
        all(plan[k] == value for k, value in old.items() if k != "retained")
        and plan["remove_count"] == len(old["recommended"]["remove"]),
        "Compact result differs from exhaustive search",
    )


def check_small(calendar, solver=solve):
    totals = Counter()
    for record in chain(small.examples(), small.controls()):
        review = calendar.prepare(record)
        totals.update(records=1)
        for count in range(len(review.sources) + 1):
            for pool in combinations(review.sources, count):
                totals.update(pools=1)
                for flags in policies():
                    old = review.explain(review.employee, pool, **flags)
                    result = solver(review, review.employee, pool, **flags)
                    compare(old, result)
                    totals.update(decisions=1, tied_decisions=int(old["optimal_count"] > 1))

    for scale in (1, 2, 3):
        for record in fixtures.examples(scale=scale):
            review = calendar.prepare(record)
            totals.update(formula_records=1)
            for flags in policies():
                old = review.explain(review.employee, **flags)
                result = solver(review, review.employee, **flags)
                compare(old, result)
                check_formula(record, calendar, result)
                totals.update(formula_decisions=1)
    return totals
