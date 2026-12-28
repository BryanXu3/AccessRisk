"""Daily reference using raw CSV records, flat grants and frozen field projections.

No calls to the withdrawal model, its ranking key, the role expander, task
expander, single-source impact logic or batch flags build these expectations.
"""

from __future__ import annotations

import json
from itertools import product
from pathlib import Path

from accessrisk.enterprise_fixture import DUTIES, PERMITTED_FIELDS, REGIONS
from scripts.study_governance_batch import MATRIX

ROOT = Path(__file__).resolve().parents[2]
COLUMNS = json.loads((ROOT / "src/accessrisk/operation_projections_v1.json").read_text())


def exclusion(record):
    active = [g for g in record["grants"] if g["start"] <= 0 < g["end"]]
    if record["status"] == "left":
        return "left"
    if not active:
        return "no_grant"
    if any(g["role"] == "legacy" for g in active):
        return "unknown"
    return None


def _policy(codes, areas):
    cells = set()
    for code in codes:
        asset, names = PERMITTED_FIELDS[code].split(":")
        cells.update((code, asset + "." + name, area) for area in areas for name in names.split())
    return cells


def _calendar(record):
    for day in range(max(p["end"] for p in record["posts"])):
        required, permitted = set(), set()
        for post in record["posts"]:
            if post["start"] <= day < post["end"]:
                duty = DUTIES[post["duty"]]
                areas = REGIONS if duty["nationwide"] else [post["region"]]
                required.update(_policy(duty["needs"], areas))
                permitted.update(_policy(duty["optional"], areas))
        permitted.update(required)
        live = {}
        for grant in record["grants"]:
            if grant["start"] <= day < grant["end"]:
                areas = REGIONS if grant["scope"] == "all" else [grant["scope"]]
                live[grant["source"]] = {
                    (action, field, area)
                    for action in MATRIX[grant["role"]].split()
                    for field in COLUMNS[action]["fields"]
                    for area in areas
                }
        yield required, permitted, live, set().union(*live.values())


def _conflicts(held):
    submit = {r for code, _, r in held if code == "pay_submit"}
    approve = {r for code, _, r in held if code == "pay_approve"}
    return len(submit & approve)


def _decode(windows, policy, days):
    result = [set() for _ in range(days)]
    for window in windows:
        start, end, items = window["start"], window["end"], window["items"]
        if not items or not 0 <= start < end <= days:
            raise ValueError("Invalid interval")
        for i in items:
            if type(i) is not int or not 0 <= i < len(policy):
                raise ValueError("Invalid policy index")
            atom = policy[i]
            for day in range(start, end):
                if atom in result[day]:
                    raise ValueError("Duplicate atom on one day")
                result[day].add(atom)
    return result


def verify(record, policy, baseline, trials, plans):
    """Check every subset including empty, individually unsafe and combined removals."""
    employee = record["id"]
    days = list(_calendar(record))
    prior = [required - held for required, _, _, held in days]
    outside = sum(len(held - allowed) for _, allowed, _, held in days)
    optional = sum(len((held & allowed) - needed) for needed, allowed, _, held in days)
    conflicts = sum(_conflicts(held) for _, _, _, held in days)
    if (
        baseline["id"] != employee
        or baseline["horizon"] != len(days)
        or _decode(baseline["prior"], policy, len(days)) != prior
        or baseline["prior_item_days"] != sum(map(len, prior))
        or baseline["outside_item_days"] != outside
        or baseline["optional_item_days"] != optional
        or baseline["conflict_region_days"] != conflicts
    ):
        raise ValueError(f"{employee} baseline disagrees with daily replay")

    sources = sorted(days[0][2])
    if len(trials) != 2 ** len(sources):
        raise ValueError(f"{employee} incomplete subset coverage")
    feasible = []
    for bits in product((False, True), repeat=len(sources)):
        keep = {s for s, bit in zip(sources, bits, strict=True) if bit}
        removed = tuple(s for s in sources if s not in keep)
        trial = trials[removed]
        losses = []
        excess = retained_optional = remaining_conflicts = 0
        for required, allowed, live, held in days:
            after = set().union(*(path for s, path in live.items() if s in keep))
            losses.append((held & required) - after)
            excess += len(after - allowed)
            retained_optional += len((after & allowed) - required)
            remaining_conflicts += _conflicts(after)
        if (
            trial["remove"] != list(removed)
            or _decode(trial["impact"], policy, len(days)) != losses
            or trial["lost_item_days"] != sum(map(len, losses))
            or trial["outside_removed_item_days"] != outside - excess
            or trial["optional_lost_item_days"] != optional - retained_optional
            or trial["remaining_conflict_region_days"] != remaining_conflicts
        ):
            raise ValueError(f"{employee} daily replay disagrees for {removed}")
        if not any(losses):
            # Rank the remaining authorization, including number of retained edges.
            feasible.append((excess, -retained_optional, len(keep), removed, remaining_conflicts))

    expectations = {
        "exact": min(feasible)[3],
        "preserve_optional": min(row for row in feasible if row[1] == -optional)[3],
        "conflicts_first": min(feasible, key=lambda row: (row[-1], row[:-1]))[3],
    }
    if any(plans[name] != trials[selection] for name, selection in expectations.items()):
        raise ValueError(f"{employee} exact selection disagrees with independent enumeration")
    return {
        "people": 1,
        "subsets": len(trials),
        "subset_days": len(days) * len(trials),
        "candidate_sets_checked": len(expectations),
    }
