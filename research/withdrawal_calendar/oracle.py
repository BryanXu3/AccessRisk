"""Independent, daily replay from the flat grant matrix and frozen operation fields."""

from __future__ import annotations

import json
from functools import cache
from pathlib import Path

from accessrisk.enterprise_fixture import DUTIES, PERMITTED_FIELDS, REGIONS
from scripts.study_governance_batch import MATRIX

ROOT = Path(__file__).resolve().parents[2]
FIELDS = json.loads((ROOT / "src/accessrisk/operation_projections_v1.json").read_bytes())


def require(condition, message):
    if not condition:
        raise ValueError(message)


@cache
def _rights(role, area):
    return frozenset(
        (action, column, region)
        for action in MATRIX[role].split()
        for column in FIELDS[action]["fields"]
        for region in (REGIONS if area == "all" else [area])
    )


@cache
def _requirements(duty, area):
    policy = DUTIES[duty]
    regions = REGIONS if policy["nationwide"] else [area]

    def expand(actions):
        cells = set()
        for code in actions:
            asset, names = PERMITTED_FIELDS[code].split(":")
            cells.update((code, asset + "." + name, r) for name in names.split() for r in regions)
        return cells

    required = expand(policy["needs"])
    return required, required | expand(policy["optional"])


def daily(record):
    days = []
    for day in range(max(p["end"] for p in record["posts"])):
        need, allowed = set(), set()
        for p in record["posts"]:
            if p["start"] <= day < p["end"]:
                required, approved = _requirements(p["duty"], p["region"])
                need.update(required)
                allowed.update(approved)
        active = [
            (g["source"], _rights(g["role"], g["scope"]))
            for g in record["grants"]
            if g["start"] <= day < g["end"]
        ]
        days.append((need, allowed, active, set().union(*(cells for _, cells in active))))
    return days


def _decode(windows, policy, days):
    slots = [set() for _ in days]
    for row in windows:
        start, end, ids = row["start"], row["end"], row["items"]
        require(type(start) is type(end) is int and 0 <= start < end <= len(days), "Invalid window")
        require(ids and ids == sorted(set(ids)), "Empty or duplicate evidence")
        for i in ids:
            require(type(i) is int and 0 <= i < len(policy), "Unknown field")
            for day in range(start, end):
                require(policy[i] not in slots[day], "Double-counted field")
                slots[day].add(policy[i])
    return slots


def _conflicts(held):
    submit = {area for action, _, area in held if action == "pay_submit"}
    check = {area for action, _, area in held if action == "pay_approve"}
    return len(submit & check)


def check_baseline(record, days, policy, baseline):
    prior = [need - before for need, _, _, before in days]
    require(
        baseline["id"] == record["id"]
        and baseline["horizon"] == len(days)
        and _decode(baseline["prior"], policy, days) == prior
        and baseline["prior_item_days"] == sum(map(len, prior))
        and baseline["optional_item_days"]
        == sum(len((before & allowed) - need) for need, allowed, _, before in days)
        and baseline["outside_item_days"]
        == sum(len(before - allowed) for _, allowed, _, before in days)
        and baseline["conflict_region_days"] == sum(_conflicts(before) for _, _, _, before in days),
        "Baseline differs from daily replay",
    )


def _after(active, remove):
    return set().union(*(rights for source, rights in active if source not in remove))


def check_trial(days, policy, remove, result):
    """Check every day and every field, including changes outside the duty schedule."""
    required, outside, optional = [], [], []
    conflicts = 0
    for need, allowed, active, before in days:
        after = _after(active, remove)
        required.append((need & before) - after)
        outside.append((before - allowed) - after)
        optional.append(((before & allowed) - need) - after)
        conflicts += _conflicts(after)
    require(
        result["remove"] == sorted(remove)
        and result["remaining_conflict_region_days"] == conflicts
        and _decode(result["impact"], policy, days) == required
        and result["lost_item_days"] == sum(map(len, required))
        and _decode(result["outside_removed"], policy, days) == outside
        and result["outside_removed_item_days"] == sum(map(len, outside))
        and _decode(result["optional_lost"], policy, days) == optional
        and result["optional_lost_item_days"] == sum(map(len, optional)),
        "Trial differs from daily replay",
    )
    return [len(items) for items in required]


def last_end(days, remove):
    """Backfill demand and both inventories to day zero, ignoring all starts and gaps."""
    need, original, retained = set(), set(), set()
    losses = []
    for required, _, active, before in reversed(days):
        need.update(required)
        original.update(before)
        retained.update(_after(active, remove))
        losses.append(len((need & original) - retained))
    return losses[::-1]
