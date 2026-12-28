"""Exact calendar choices that settle each interval at its last mutable source group."""

from __future__ import annotations

from collections import defaultdict
from collections.abc import Iterable
from dataclasses import dataclass

from .compact_withdrawal import MAX_STATES, CompactLimit, _branches, _inputs, _result, _signatures
from .joint_withdrawal import preference
from .withdrawal_calendar import CalendarReview, _conflicts


@dataclass(slots=True)
class _Prefix:
    total: int
    optimal: int
    score: tuple[int, ...]
    remove: tuple[int, ...]


def _merge(layer, coverage, prefix, limit):
    best = layer.get(coverage)
    if best is None:
        if len(layer) == limit:
            raise CompactLimit("states", limit, limit + 1)
        layer[coverage] = prefix
        return
    # Every feasible prefix has the same possible suffixes for this coverage.
    # Only the best prefix score can win. Keep every prefix in the feasible count.
    best.total += prefix.total
    if prefix.score < best.score:
        best.score, best.optimal, best.remove = prefix.score, prefix.optimal, prefix.remove
    elif prefix.score == best.score:
        best.optimal += prefix.optimal
        best.remove = min(best.remove, prefix.remove)


def _deadlines(review, protected, groups):
    # Check a protected bit exactly once, before its interval can disappear.
    later, needed = 0, {}
    for signature in reversed(groups):
        needed[signature] = protected & signature & ~later
        later |= signature

    # A conflict can require two different sources. Keep the whole interval open
    # until its final mutable atom settles. None denotes entirely fixed coverage.
    closing = defaultdict(list)
    width = len(review._policy)
    for index, span in enumerate(review._calendar):
        shift = index * width
        block = ((1 << width) - 1) << shift
        last = next((sig for sig in reversed(groups) if sig & block), None)
        closing[last].append((span, shift, block))
    return needed, closing


def _overlap(masks):
    """Bits present at least once and bits present at least twice."""
    seen = shared = 0
    for mask in masks:
        shared |= seen & mask
        seen |= mask
    return seen, shared


def _min_open(review, protected, groups):
    """Order whole groups by interval overlap without relabeling any source."""
    # A unique supplier of a protected bit has only one feasible coverage branch.
    _, shared = _overlap(groups)
    mandatory = protected & ~shared
    width = len(review._policy)
    blocks = [((1 << width) - 1) << (i * width) for i in range(len(review._calendar))]
    pending = {sig: sum(1 << i for i, block in enumerate(blocks) if sig & block) for sig in groups}
    ordered = {}
    processed = peak = checks = 0
    while pending:
        future, repeated = _overlap(pending.values())
        # After taking this group an interval still has a supplier if another
        # group touches it. Shared intervals survive either choice.
        checks += len(pending)
        _, count, chosen = min(
            (
                not (sig & mandatory),
                ((processed | spans) & ((future & ~spans) | repeated)).bit_count(),
                sig,
            )
            for sig, spans in pending.items()
        )
        processed |= pending.pop(chosen)
        ordered[chosen] = groups[chosen]
        peak = max(peak, count)
    return ordered, {
        "order": "min_open",
        "order_checks": checks,
        "peak_open": peak,
        "group_order": [ids[0] for ids in ordered.values()],
    }


def _settle(coverage, closing, remove, policy, first):
    outside = optional = conflicts = 0
    for span, shift, block in closing:
        local = coverage >> shift
        after = {i for i in span.held if local & (1 << i)}
        lost = span.held - after
        days = span.end - span.start
        outside += days * len(lost - span.allowed)
        optional += days * len((lost & span.allowed) - span.required)
        if first:
            conflicts += days * _conflicts(after, policy)
        coverage &= ~block
    delta = {
        "remove": remove,
        "outside_removed_item_days": outside,
        "optional_lost_item_days": optional,
        "remaining_conflict_region_days": conflicts,
    }
    return coverage, preference(delta, conflicts_first=first)[:-1]


def solve(
    review: CalendarReview,
    employee: str,
    candidates: Iterable[int] | None = None,
    *,
    preserve_optional: bool = False,
    conflicts_first: bool = False,
    max_states: int = MAX_STATES,
    order: str = "source",
) -> dict:
    """Optimize exactly in source or min_open group order, or raise CompactLimit."""
    if type(order) is not str or order not in ("source", "min_open"):
        raise ValueError("order must be 'source' or 'min_open'")
    pool, fixed = _inputs(
        review, employee, candidates, preserve_optional, conflicts_first, max_states
    )
    protected, groups, constant = _signatures(review, pool, fixed, preserve_optional)
    ordering = {}
    if order == "min_open":
        groups, ordering = _min_open(review, protected, groups)
    needed, closing = _deadlines(review, protected, groups)
    initial, score = _settle(constant, closing[None], (), review._policy, conflicts_first)
    layer = {initial: _Prefix(1, 1, score, ())}
    peak, transitions, evaluations = 1, 0, len(closing[None])
    for signature, ids in groups.items():
        intervals = closing[signature]
        branches = _branches(signature, ids)
        following = {}
        for coverage, prior in layer.items():
            for added, remove, total, ties in branches:
                transitions += 1
                combined = coverage | added
                if needed[signature] & ~combined:
                    continue
                remaining, delta = _settle(
                    combined, intervals, remove, review._policy, conflicts_first
                )
                evaluations += len(intervals)
                prefix = _Prefix(
                    prior.total * total,
                    prior.optimal * ties,
                    tuple(a + b for a, b in zip(prior.score, delta, strict=True)),
                    tuple(sorted((*prior.remove, *remove))),
                )
                _merge(following, remaining, prefix, max_states)
        layer = following
        peak = max(peak, len(layer))

    if len(layer) != 1 or 0 not in layer:
        raise RuntimeError("Calendar did not settle completely")
    best = layer[0]
    trial = review.simulate(employee, best.remove)
    if (
        trial["lost_item_days"]
        or (preserve_optional and trial["optional_lost_item_days"])
        or preference(trial, conflicts_first=conflicts_first) != (*best.score, best.remove)
    ):
        raise RuntimeError("Settled score differs from calendar simulation")
    stats = {
        "groups": len(groups),
        "peak_states": peak,
        "final_states": len(layer),
        "transitions": transitions,
        "interval_evaluations": evaluations,
        "max_states": max_states,
        **ordering,
    }
    return _result(
        review,
        pool,
        fixed,
        preserve_optional,
        conflicts_first,
        trial,
        best.total,
        best.optimal,
        stats,
    )
