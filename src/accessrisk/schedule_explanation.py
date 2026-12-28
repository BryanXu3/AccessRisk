"""Explain one scheduled source choice using the original and opposite exact decisions."""

from __future__ import annotations

import hashlib
import re
from dataclasses import replace
from pathlib import Path

from . import schedule_intake as intake
from .compact_withdrawal import MAX_STATES, CompactLimit
from .frontier_withdrawal import solve
from .joint_withdrawal import preference
from .schedule_intake import DEFAULT_STATES, ScheduleError
from .withdrawal_calendar import WithdrawalCalendar

SCHEMA = "schedule-explanation/1"
_WINDOWS = ("impact", "optional_lost", "outside_removed")
_LOSSES = ("lost_item_days", "optional_lost_item_days", "outside_removed_item_days")


def _without(review, source):
    """Fix a removal after the single-source safety check. Preserve all boundaries."""
    spans = []
    for span in review._calendar:
        paths = tuple((i, rights) for i, rights in span.paths if i != source)
        held = frozenset().union(*(rights for _, rights in paths))
        spans.append(replace(span, paths=paths, held=held))
    ids = tuple(i for i in review.sources if i != source)
    return replace(review, sources=ids, _calendar=tuple(spans))


def _blocked(trial, strict):
    if trial["lost_item_days"]:
        return "required"
    if strict and trial["optional_lost_item_days"]:
        return "protected_optional"
    return None


def _dated(review, trial, anchor):
    removed = set(trial["remove"])
    return {
        **trial,
        "keep": sorted(set(review.sources) - removed),
        **{k: intake._windows(trial[k], review._policy, anchor) for k in _WINDOWS},
        "remaining_conflicts": intake._conflicts(
            review, removed, anchor, trial["remaining_conflict_region_days"]
        ),
    }


def _delta(trial, chosen):
    return {
        "remove_count": len(trial["remove"]) - len(chosen["remove"]),
        **{k: trial[k] - chosen[k] for k in (*_LOSSES, "remaining_conflict_region_days")},
    }


def _direct(review, chosen, source, strict, anchor):
    selected = set(chosen["remove"])
    flipped = selected ^ {source}
    trial = review.simulate(review.employee, flipped)
    reason = _blocked(trial, strict)
    # Compare nested sets in the withdrawal direction to isolate just this
    # source's fields, including restorations when the source is kept again.
    change = review._trial(selected | flipped, previous=selected & flipped)
    return {
        "feasible": reason is None,
        "reason": reason,
        "trial": _dated(review, trial, anchor),
        "delta": _delta(trial, chosen),
        "marginal": {
            "direction": "restored" if source in selected else "lost",
            **{k: intake._windows(change[k], review._policy, anchor) for k in _WINDOWS},
        },
    }


def _difference(trial, chosen, first):
    a = preference(trial, conflicts_first=first)
    b = preference(chosen, conflicts_first=first)
    if a < b:
        raise RuntimeError("Constrained result outranks original decision")
    for key, left, right in zip(
        ("conflicts", "outside", "optional", "count"), a[:-1], b[:-1], strict=True
    ):
        if left != right:
            return key
    return "tie"


def _opposite(review, row, source, anchor, policy):
    chosen = row["recommended"]
    strict = policy["preserve_optional"]
    forced = [] if source in chosen["remove"] else [source]
    alone = review.simulate(review.employee, forced)
    remaining = [i for i in row["candidates"] if i != source]
    search = review
    if forced:
        reason = _blocked(alone, strict)
        if reason:
            # Even keeping every other source cannot repair this loss.
            return {
                "status": "infeasible",
                "reason": reason,
                "alone": _dated(review, alone, anchor),
            }
        search = _without(review, source)

    try:
        plan = solve(search, review.employee, remaining, **policy)
    except CompactLimit as error:
        return {
            "status": "limit",
            "stage": "alternative",
            "reason": error.reason,
            "limit": error.limit,
            "observed": error.observed,
        }

    # Re-evaluate the entire proposal against the original inventory. Forcing
    # removal adds constant losses and one shared ID to every remaining choice.
    reduced = plan["recommended"]
    remove = reduced["remove"] + forced
    trial = review.simulate(review.employee, remove)
    if (
        (source in remove) != bool(forced)
        or _blocked(trial, strict)
        or intake._windows(plan["prior"], review._policy, anchor) != row["prior"]
        or trial["remaining_conflict_region_days"] != reduced["remaining_conflict_region_days"]
        or any(trial[k] != reduced[k] + alone[k] for k in _LOSSES)
    ):
        raise RuntimeError("Opposite plan disagrees with original coverage")
    difference = _difference(trial, chosen, policy["conflicts_first"])
    return {
        "status": "tie" if difference == "tie" else "worse",
        "alternative": {
            "recommended": _dated(review, trial, anchor),
            "difference": difference,
            "delta": _delta(trial, chosen),
            "remove_count": len(remove),
            "feasible_count": str(plan["feasible_count"]),
            "optimal_count": str(plan["optimal_count"]),
            "stats": plan["stats"],
        },
    }


def _explain(review, row, source, anchor, policy):
    if row["status"] != "exact":
        return {
            "stage": "original",
            **{k: row[k] for k in ("status", "reason", "limit", "observed") if k in row},
        }
    if source in row["excluded"]:
        return {"status": "excluded", "reason": "outside_horizon"}
    if source in row["fixed"]:
        reason = "held_for_future" if source in row["held_for_future"] else "fixed"
        return {"status": "protected", "reason": reason, "decision": "keep", "opposite": "remove"}
    chosen = row["recommended"]
    removed = source in chosen["remove"]
    return {
        "decision": "remove" if removed else "keep",
        "opposite": "keep" if removed else "remove",
        "direct": _direct(review, chosen, source, policy["preserve_optional"], anchor),
        **_opposite(review, row, source, anchor, policy),
    }


def explain(
    path: Path,
    subject: str,
    source: int,
    *,
    as_of: str,
    order: str = "min_open",
    preserve_optional: bool = True,
    conflicts_first: bool = False,
    max_states: int = DEFAULT_STATES,
) -> dict:
    """Validate both CSVs once, then solve only the selected employee's two decisions."""
    if type(subject) is not str or not re.fullmatch(r"P[0-9]{3}", subject) or subject == "P000":
        raise ScheduleError("subject")
    if type(source) is not int or not 1 <= source <= 99999:
        raise ScheduleError("source_id")
    if (
        type(order) is not str
        or order not in ("source", "min_open")
        or type(preserve_optional) is not bool
        or type(conflicts_first) is not bool
        or type(max_states) is not int
        or not 1 <= max_states <= MAX_STATES
    ):
        raise ScheduleError("policy")
    policy = {
        "order": order,
        "preserve_optional": preserve_optional,
        "conflicts_first": conflicts_first,
        "max_states": max_states,
    }
    anchor = intake._day(as_of)
    data = intake._tables(path)
    people = intake._parse(data, anchor)
    person = next((p for p in people if p["id"] == subject), None)
    if not person or source not in person["sources"]:
        raise ScheduleError("unknown_selection")
    digest = hashlib.sha256()
    for table, payload in data.items():
        digest.update(table.encode() + b"\0" + len(payload).to_bytes(4, "big") + payload)
    row, review = intake._prepare(WithdrawalCalendar(), person, anchor)
    original = intake._decision(row, review, anchor, policy)
    result = {
        "schema": SCHEMA,
        "read_only": True,
        "as_of": as_of,
        "policy": policy,
        "input_sha256": digest.hexdigest(),
        "subject": subject,
        "source": source,
        "original": original,
        "decision": None,
        "opposite": None,
        "direct": None,
        "alternative": None,
        **_explain(review, original, source, anchor, policy),
    }
    intake.encode(result)
    return result
