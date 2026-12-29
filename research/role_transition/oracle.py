"""Independent retail reference for small, fixed cases.

Build one record per calendar day using a flat role matrix and historical
projection names. Try entire itineraries without bitsets, dynamic programming,
or any of the planner's expansion, validation, or scoring functions.
"""

from __future__ import annotations

import json
from collections import Counter
from dataclasses import dataclass
from functools import cache
from itertools import groupby, product
from pathlib import Path

from accessrisk.enterprise_fixture import DUTIES, PERMITTED_FIELDS, REGIONS
from scripts.study_governance_batch import MATRIX

ROOT = Path(__file__).resolve().parents[2]
PROJECTIONS = json.loads((ROOT / "src/accessrisk/operation_projections_v1.json").read_bytes())


def _check(condition, key):
    if not condition:
        raise ValueError("Independent calendar mismatch in " + key)


@cache
def _grants(role, scope):
    return frozenset(
        (action, field, region)
        for action in MATRIX[role].split()
        for field in PROJECTIONS[action]["fields"]
        for region in (REGIONS if scope == "all" else [scope])
    )


@cache
def _task(duty, region, category):
    result = set()
    for action in DUTIES[duty][category]:
        table, columns = PERMITTED_FIELDS[action].split(":")
        for field in columns.split():
            for area in REGIONS if DUTIES[duty]["nationwide"] else [region]:
                result.add((action, table + "." + field, area))
    return frozenset(result)


def _conflicts(rights):
    makers = {region for action, _, region in rights if action == "pay_submit"}
    checkers = {region for action, _, region in rights if action == "pay_approve"}
    return [["pay_submit", "pay_approve", r] for r in sorted(makers & checkers)]


@dataclass(frozen=True)
class Day:
    posts: frozenset
    need: frozenset
    allowed: frozenset
    live: frozenset
    fixed: frozenset


def _daily(req):
    for offset in range(req["horizon"]):
        jobs = [p for p in req["posts"] if p["start"] <= offset < p["end"]]
        need, allowed = set(), set()
        for p in jobs:
            need.update(_task(p["duty"], p["region"], "needs"))
            allowed.update(_task(p["duty"], p["region"], "optional"))
        live = [r for r in req["sources"] if r["start"] <= offset < r["end"]]
        yield Day(
            frozenset(p["id"] for p in jobs),
            frozenset(need),
            frozenset(allowed | need),
            frozenset(r["id"] for r in live),
            frozenset(r["id"] for r in live if r["mode"] == "fixed"),
        )


def _subsets(day, rights):
    free = sorted(day.live - day.fixed)
    for flags in product([True, False], repeat=len(free)):
        picked = day.fixed | {key for key, flag in zip(free, flags, strict=True) if flag}
        effective = set().union(*(rights[k] for k in picked))
        if day.need <= effective <= day.allowed and not _conflicts(effective):
            yield picked, len(effective - day.need)


def _itineraries(periods, report, rights, initial, held):
    # Keep every prefix, even when two prefixes reach the same source set.
    prefixes = [(0, 0, 0, ())]
    greedy = ()
    tested = 0
    for index, (day, count) in enumerate(periods):
        choices = list(_subsets(day, rights))
        tested += 2 ** len(day.live - day.fixed)
        _check(report["periods"][index]["feasible"] == len(choices), "legal source sets")
        extensions = []
        step = []
        for exposure, edits, duration, path in prefixes:
            prior = frozenset(path[-1]) if path else initial
            for picked, optional in choices:
                if (picked - prior) & held:
                    continue
                # One request per newly selected candidate. Cancelling an existing
                # assignment costs one edit only while the assignment is still live.
                change = len(picked - prior - day.fixed) + len((prior - picked) & day.live)
                names = tuple(sorted(picked))
                extensions.append(
                    (
                        exposure + optional * count,
                        edits + change,
                        duration + len(picked) * count,
                        path + (names,),
                    )
                )
                if path == greedy:
                    step.append((optional, change, len(picked), names))
        _check(len(extensions) < 100_000, "reference size")
        prefixes = extensions
        reachable = {x[-1][-1] for x in prefixes}
        _check(report["periods"][index]["reachable"] == len(reachable), "reachable source sets")
        greedy = greedy + (min(step)[-1],) if step else None
    best = min(prefixes)[-1] if prefixes else None
    return tested, len(prefixes), best, greedy


def _verify_method(method, path, periods, atoms, rights, initial, overdue):
    def cells(items):
        return sorted(atoms[x] for x in items)

    def effective(keys):
        return set().union(*(rights[k] for k in keys))

    prior, previous_need = initial, periods[0][0].need
    metrics = ("missing", "optional", "outside", "duplicates", "conflicts")
    totals = dict.fromkeys((*metrics, "changes", "source_days"), 0)
    for names, (day, count), row in zip(path, periods, method["periods"], strict=True):
        picked = set(names)
        frequency = Counter(item for k in picked for item in rights[k])
        after = set(frequency)
        conflict = _conflicts(after)
        before = effective(prior & day.live)
        during = _conflicts(before | after)
        uninterrupted = day.need & previous_need & effective(prior) & after
        holding = effective((prior & day.live & picked) | day.fixed)
        expected = {
            "selected": sorted(picked),
            "add": sorted(picked - prior - day.fixed),
            "remove": sorted((prior - picked) & day.live),
            "expired": sorted(prior - day.live),
            "activated": sorted(day.fixed - prior),
            "effective": cells(after),
            "missing": cells(day.need - after),
            "outside": cells(after - day.allowed),
            "optional": cells((after - day.need) & day.allowed),
            "duplicates": cells(k for k, n in frequency.items() if n > 1),
            "conflicts": conflict,
            "overlap_conflicts": [
                p for p in during if p not in conflict and p not in _conflicts(before)
            ],
            "remove_first_missing": cells(uninterrupted - holding),
        }
        _check(row == expected, "period replay")
        for _ in range(count):
            for key in metrics:
                totals[key] += len(expected[key])
            totals["source_days"] += len(picked)
        totals["changes"] += len(expected["add"]) + len(expected["remove"])
        prior, previous_need = picked, day.need
    _check(method["totals"] == totals, "method totals")
    _check(method["review_after"] == sorted(prior & overdue), "later reviews")


def verify(req, report):
    """Cross-check all published measures. Only for the default synthetic directory."""
    rows = {r["id"]: r for r in req["sources"]}
    rights = {k: _grants(r["role"], r["scope"]) for k, r in rows.items()}
    days = list(_daily(req))
    periods = [(day, len(list(group))) for day, group in groupby(days)]
    universe = set().union(*rights.values())
    for p in req["posts"]:
        for part in ("needs", "optional"):
            universe.update(_task(p["duty"], p["region"], part))
    atoms = {item: i for i, item in enumerate(sorted(universe))}
    _check(report["request"] == req and report["subject"] == req["subject"], "input")
    _check(report["atoms"] == [list(x) for x in atoms], "field inventory")
    _check(
        report["source_atoms"] == {k: sorted(atoms[item] for item in rights[k]) for k in rights},
        "source bindings",
    )
    offset = 0
    for (day, count), listed in zip(periods, report["periods"], strict=True):
        for key, value in {
            "start": offset,
            "end": offset + count,
            "posts": sorted(day.posts),
            "available": sorted(day.live),
            "fixed": sorted(day.fixed),
            "required": sorted(atoms[x] for x in day.need),
            "allowed": sorted(atoms[x] for x in day.allowed),
        }.items():
            _check(listed[key] == value, key)
        offset += count
    unknown = (
        not req["verified"]
        or any(p["end"] > len(days) for p in req["posts"])
        or any(not day.posts or any(rows[k]["role"] == "legacy" for k in day.live) for day in days)
        or any(
            p["start"] < req["horizon"]
            and p["end"] > 0
            and p["end"] - p["start"] > DUTIES[p["duty"]]["days"]
            for p in req["posts"]
        )
    )
    counts = {"days": len(days), "subsets": 0, "feasible_calendars": 0, "method_days": 0}
    if unknown:
        _check(report["status"] == "unknown" and not report["methods"], "unknown")
        return counts
    held = {k for k, r in rows.items() if r["mode"] == "held"}
    initial = {
        k
        for k, r in rows.items()
        if r["end"] >= 0 and (k in held or (r["mode"] == "fixed" and r["start"] < 0))
    }
    overdue = {k for k, r in rows.items() if r["end"] > req["horizon"]}
    tested, valid, best, greedy = _itineraries(periods, report, rights, initial, held)
    _check(report["status"] == ("optimal" if best else "infeasible"), "decision")
    template = set(req["template"])
    methods = {
        name: [day.fixed | (day.live & pool) for day, _ in periods]
        for name, pool in (("unchanged", held), ("stack", held | template), ("replace", template))
    }
    if best:
        methods["plan"] = best
    if greedy:
        methods["greedy"] = greedy
    _check(report["methods"].keys() == methods.keys(), "methods")
    for name, path in methods.items():
        _verify_method(report["methods"][name], path, periods, atoms, rights, initial, overdue)
    return counts | {
        "subsets": tested,
        "feasible_calendars": valid,
        "method_days": len(methods) * len(days),
    }
