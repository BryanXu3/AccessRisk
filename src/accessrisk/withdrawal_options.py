"""Exact scheduled choices and marginal evidence for one employee's retained sources."""

from __future__ import annotations

from collections.abc import Iterable
from itertools import combinations
from typing import TYPE_CHECKING

from .enterprise_fixture import day
from .joint_withdrawal import MAX_CANDIDATES, preference

if TYPE_CHECKING:
    from .withdrawal_calendar import CalendarReview


def _blocked(trial, preserve_optional):
    if trial["lost_item_days"]:
        return "required"
    if preserve_optional and trial["optional_lost_item_days"]:
        return "protected_optional"
    return None


def _witness(trial, policy):
    # Required loss takes precedence. Report the first exact group of equal intervals.
    for kind, field in (("required", "impact"), ("optional", "optional_lost")):
        if trial[field]:
            part = trial[field][0]
            return {
                "kind": kind,
                **part,
                "from": day(part["start"]),
                "until_exclusive": day(part["end"]),
                "atoms": [list(policy[i]) for i in part["items"]],
            }
    return None


def _alternative(best, forced):
    if forced is None:
        return None
    key, trial = forced
    # Source IDs resolve display order only. Do not count them as a business advantage.
    difference = next(
        (
            name
            for name, a, b in zip(
                ("conflicts", "outside", "optional", "count"), best[:-1], key[:-1], strict=True
            )
            if a != b
        ),
        "tie",
    )
    return {
        "remove": trial["remove"].copy(),
        "outside_removed_item_days": trial["outside_removed_item_days"],
        "optional_lost_item_days": trial["optional_lost_item_days"],
        "remaining_conflict_region_days": trial["remaining_conflict_region_days"],
        "difference": difference,
    }


def explain_options(
    review: CalendarReview,
    employee: str,
    candidates: Iterable[int] | None = None,
    *,
    preserve_optional=False,
    conflicts_first=False,
) -> dict:
    """Search one candidate pool, keeping its winner and the best choice per source."""
    if type(preserve_optional) is not bool or type(conflicts_first) is not bool:
        raise ValueError("Policy switches must be booleans")
    pool = sorted(review._selection(employee, review.sources if candidates is None else candidates))
    # With additive grants, superset removals cannot restore single-source losses.
    singles = {i: review._trial((i,)) for i in pool}
    eligible = [i for i in pool if not _blocked(singles[i], preserve_optional)]
    if len(eligible) > MAX_CANDIDATES:
        raise ValueError(f"Exact search supports up to {MAX_CANDIDATES} eligible sources")

    winner = review._trial(())
    best = preference(winner, conflicts_first=conflicts_first)
    forced = {}
    optimal = feasible = 1  # Keeping all is always feasible, even with a prior gap.
    for size in range(1, len(eligible) + 1):
        for ids in combinations(eligible, size):
            trial = singles[ids[0]] if size == 1 else review._trial(ids)
            if _blocked(trial, preserve_optional):
                continue
            feasible += 1
            key = preference(trial, conflicts_first=conflicts_first)
            if key[:-1] < best[:-1]:
                optimal = 1
            elif key[:-1] == best[:-1]:
                optimal += 1
            if key < best:
                best, winner = key, trial
            for source in ids:
                if source not in forced or key < forced[source][0]:
                    forced[source] = key, trial

    retained = []
    for source in pool:
        if source in winner["remove"]:
            continue
        solo = singles[source]
        reason = _blocked(solo, preserve_optional)
        if reason:
            audit = solo
        else:
            # A feasible single may be the last backup after the other planned removals.
            audit = review._trial((*winner["remove"], source), previous=winner["remove"])
        retained.append(
            {
                "source": source,
                "reason": reason or "ranking",
                "against": audit["remove"],
                "evidence": _witness(audit, review._policy),
                "alternative": _alternative(best, forced.get(source)),
            }
        )

    baseline = review.baseline()
    return {
        "id": review.employee,
        "candidates": pool,
        "fixed": [i for i in review.sources if i not in pool],
        "preserve_optional": preserve_optional,
        "conflicts_first": conflicts_first,
        "prior": baseline["prior"],
        "prior_item_days": baseline["prior_item_days"],
        "recommended": winner,
        "feasible_count": feasible,
        "optimal_count": optimal,
        "retained": retained,
    }
