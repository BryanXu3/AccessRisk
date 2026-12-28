"""Bounded exact withdrawal choices for prepared, additive grant calendars."""

from __future__ import annotations

from collections.abc import Iterable, Mapping
from dataclasses import dataclass
from itertools import islice

from .joint_withdrawal import preference
from .withdrawal_calendar import CalendarReview

MAX_SOURCES = 128
MAX_SPANS = 64
MAX_STATES = 8192


class CompactLimit(ValueError):
    """The requested search exceeded a bound. No candidate plan is returned."""

    def __init__(self, reason: str, limit: int, observed: int):
        self.reason = reason
        self.limit = limit
        self.observed = observed
        super().__init__(f"Compact search exceeded {limit} {reason} (observed {observed})")


@dataclass(slots=True)
class _Choices:
    # All subsets reaching one coverage union, then only the largest withdrawal sets.
    total: int
    largest_count: int
    remove: tuple[int, ...]


def _merge(layer, coverage, choices, limit):
    previous = layer.get(coverage)
    if previous is None:
        if len(layer) == limit:
            raise CompactLimit("states", limit, limit + 1)
        layer[coverage] = choices
        return
    previous.total += choices.total
    if len(choices.remove) > len(previous.remove):
        previous.largest_count = choices.largest_count
        previous.remove = choices.remove
    elif len(choices.remove) == len(previous.remove):
        previous.largest_count += choices.largest_count
        previous.remove = min(previous.remove, choices.remove)


def _signatures(review, pool, fixed, preserve_optional):
    """Give each (constant interval, policy atom) a separate bit."""
    masks = dict.fromkeys(review.sources, 0)
    protected = 0
    for index, span in enumerate(review._calendar):
        shift = index * len(review._policy)
        locked = span.allowed if preserve_optional else span.required
        # Only protect coverage present before withdrawal. Prior gaps stay separate.
        protected |= sum(1 << i for i in locked & span.held) << shift
        for source, rights in span.paths:
            masks[source] |= sum(1 << i for i in rights) << shift

    constant = 0
    for source in fixed:
        constant |= masks[source]
    groups = {}
    for source in pool:
        groups.setdefault(masks[source] & ~constant, []).append(source)
    return protected & ~constant, groups, constant


def _branches(signature, ids):
    size = len(ids)
    # Keep none, or keep a nonempty subset. In the latter branch the largest
    # withdrawals keep just one source. Keeping the last ID wins the ID tie.
    return (
        (0, ids, 1, 1),
        (signature, ids[:-1], (1 << size) - 1, size),
    )


def _search(protected, groups, limit):
    # A missing protected bit is fatal once all groups that could supply it have passed.
    remaining = 0
    needed = {}
    for signature in reversed(groups):
        needed[signature] = protected & ~remaining
        remaining |= signature

    layer = {0: _Choices(1, 1, ())}
    peak, transitions = 1, 0
    for signature, ids in groups.items():
        branches = _branches(signature, ids)
        following = {}
        for coverage, prior in layer.items():
            for added, remove, total, ties in branches:
                transitions += 1
                combined = coverage | added
                if needed[signature] & ~combined:
                    continue
                ways = _Choices(
                    prior.total * total,
                    prior.largest_count * ties,
                    tuple(sorted((*prior.remove, *remove))),
                )
                _merge(following, combined, ways, limit)
        layer = following
        peak = max(peak, len(layer))
    stats = {
        "groups": len(groups),
        "peak_states": peak,
        "final_states": len(layer),
        "transitions": transitions,
        "max_states": limit,
    }
    return layer.values(), stats


def _inputs(review, employee, candidates, preserve_optional, conflicts_first, max_states):
    if not isinstance(review, CalendarReview):
        raise TypeError("Expected a prepared CalendarReview")
    if type(preserve_optional) is not bool or type(conflicts_first) is not bool:
        raise ValueError("Policy switches must be booleans")
    if type(max_states) is not int or not 1 <= max_states <= MAX_STATES:
        raise ValueError(f"max_states must be an integer from 1 to {MAX_STATES}")
    if len(review.sources) > MAX_SOURCES:
        raise CompactLimit("sources", MAX_SOURCES, len(review.sources))
    if len(review._calendar) > MAX_SPANS:
        raise CompactLimit("spans", MAX_SPANS, len(review._calendar))
    if candidates is None:
        candidates = review.sources
    if isinstance(candidates, (str, bytes, Mapping)) or not isinstance(candidates, Iterable):
        raise TypeError("Expected a selection of source IDs")
    requested = tuple(islice(candidates, MAX_SOURCES + 1))
    if len(requested) > MAX_SOURCES:
        raise CompactLimit("candidates", MAX_SOURCES, len(requested))
    selected = review._selection(employee, requested)
    pool = sorted(selected)
    fixed = [i for i in review.sources if i not in selected]
    return pool, fixed


def _result(
    review, pool, fixed, preserve_optional, conflicts_first, winner, feasible, optimal, stats
):
    baseline = review.baseline()
    return {
        "id": review.employee,
        "candidates": pool,
        "fixed": fixed,
        "preserve_optional": preserve_optional,
        "conflicts_first": conflicts_first,
        "prior": baseline["prior"],
        "prior_item_days": baseline["prior_item_days"],
        "recommended": winner,
        "remove_count": len(winner["remove"]),
        "feasible_count": feasible,
        "optimal_count": optimal,
        "stats": {"spans": len(review._calendar), **stats},
    }


def solve(
    review: CalendarReview,
    employee: str,
    candidates: Iterable[int] | None = None,
    *,
    preserve_optional: bool = False,
    conflicts_first: bool = False,
    max_states: int = MAX_STATES,
) -> dict:
    """Return the exact best trial and subset counts, or raise CompactLimit.

    Candidates are employee-local scheduled source IDs. All other sources stay
    fixed. The state budget applies independently to each layer of the search.
    """
    pool, fixed = _inputs(
        review, employee, candidates, preserve_optional, conflicts_first, max_states
    )
    protected, groups, _ = _signatures(review, pool, fixed, preserve_optional)
    states, stats = _search(protected, groups, max_states)

    # One full simulation per final coverage union anchors all time and conflict
    # calculations to the calendar. The ID suffix only orders equal business scores.
    best = winner = None
    feasible = optimal = 0
    for ways in states:
        trial = review.simulate(employee, ways.remove)
        if trial["lost_item_days"] or (preserve_optional and trial["optional_lost_item_days"]):
            raise RuntimeError("Protected coverage differs from calendar simulation")
        feasible += ways.total
        key = preference(trial, conflicts_first=conflicts_first)
        if best is None or key[:-1] < best[:-1]:
            optimal = ways.largest_count
        elif key[:-1] == best[:-1]:
            optimal += ways.largest_count
        if best is None or key < best:
            best, winner = key, trial

    if winner is None:
        raise RuntimeError("Missing feasible keep-all decision")
    return _result(
        review, pool, fixed, preserve_optional, conflicts_first, winner, feasible, optimal, stats
    )
