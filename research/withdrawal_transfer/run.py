"""Frozen exposure-tie transfer check over a finite role grid and three synthetic rosters."""

from __future__ import annotations

import argparse
import hashlib
import json
import sys
from collections import Counter
from itertools import combinations_with_replacement, permutations, product
from pathlib import Path
from tempfile import TemporaryDirectory

ROOT = Path(__file__).resolve().parents[2]
sys.path[:0] = [str(ROOT / "src"), str(ROOT)]

from accessrisk.enterprise_fixture import DUTIES
from accessrisk.governance_batch import _inventory
from accessrisk.governance_intake import POSTS, SEED, SIZE, export_sample, load_sample
from accessrisk.joint_withdrawal import WithdrawalCatalog
from research.joint_withdrawal import oracle
from research.joint_withdrawal import run as original

HERE = Path(__file__).resolve().parent
OUTPUT = HERE / "results.json"
SEEDS = (20261214, 20261215, 20261216)
LOCAL = sorted(k for k, v in DUTIES.items() if v["needs"] and not v["nationwide"])
OUTSIDE = "outside_removed_item_days"
OPTIONAL = "optional_lost_item_days"
METHODS = ("exposure_tie", "exact")


def structures():
    for duty in LOCAL:
        need = set(DUTIES[duty]["needs"])
        horizon = DUTIES[duty]["days"]
        roles = sorted(r for r, codes in oracle.MATRIX.items() if need.intersection(codes.split()))
        choices = list(product(roles, sorted({horizon, max(1, horizon // 2)})))
        for n in (2, 3, 4):
            for paths in combinations_with_replacement(choices, n):
                if max(Counter(r for r, _ in paths).values()) <= 2:
                    yield duty, paths


def specimen(employee, duty, paths):
    job = next(key for key, (_, d, _) in POSTS.items() if d == duty)
    post = {
        "dept": POSTS[job][0],
        "job": job,
        "duty": duty,
        "kind": "primary",
        "start": -90,
        "end": DUTIES[duty]["days"],
        "region": "east",
    }
    grants = []
    for i, (role, end) in enumerate(paths, 1):
        grants.append(
            {
                "source": i,
                "role": role,
                "scope": "east",
                "start": -90,
                "end": end,
                "via": "group" if any(g["role"] == role for g in grants) else "direct",
            }
        )
    return {
        "id": employee,
        "status": "active",
        "posts": [post],
        "grants": grants,
        "events": [],
        "logins": [],
        "coverage": [
            {"system": system, "days": 90, "login_days": 90}
            for system in sorted({a["system"] for a in oracle.COLUMNS.values()})
        ],
    }


def signature(person):
    posts = [p for p in person["posts"] if p["start"] <= 0 < p["end"]]
    grants = [g for g in person["grants"] if g["start"] <= 0 < g["end"]]
    if (
        len(posts) == 1
        and posts[0]["duty"] in LOCAL
        and all(g["scope"] == posts[0]["region"] for g in grants)
    ):
        return posts[0]["duty"], tuple(sorted((g["role"], g["end"]) for g in grants))
    return None


def known():
    data = json.loads(original.OUTPUT.read_text())
    people, digest = original._roster()
    if data["input_sha256"] != digest:
        raise ValueError("Original sample changed")
    seen = {signature(p) for p in people if not oracle.exclusion(p)}
    seen.add(signature(data["hand_built_counterexample"]))
    return seen - {None}


def verify_calendar(record, row, catalog):
    review = catalog.prepare(row)
    trials, plans = original.compare(row, review)
    oracle.verify(record, catalog.policy_atoms, review.baseline(), trials, plans)
    _, allowed, live, _ = next(oracle._calendar(record))
    gross = {k: len(rights - allowed) for k, rights in live.items()}
    if gross != {g["source"]: g["outside"] for g in row["grants"]}:
        raise ValueError("Day-zero exposure mismatch")
    if plans["merge"]["remove"] != [i for i in sorted(live) if not trials[i,]["impact"]]:
        raise ValueError("Candidate pool differs from the verified single-source trials")
    return review.baseline(), trials, plans, gross


def rank(t):
    return -t[OUTSIDE], t[OPTIONAL], -len(t["remove"]), t["remove"]


def check_choices(trials, plans, gross):
    """Verify both rankings against all subsets, counting distinct inspected sets."""
    feasible = {ids: t for ids, t in trials.items() if not t["impact"]}
    best = min(feasible.values(), key=rank)
    if best != plans["exact"]:
        raise ValueError("Incorrect exact choice")
    singles = {ids[0] for ids in feasible if len(ids) == 1}
    # Both methods inspect all singletons and the unchanged state. The exact
    # search then enumerates the entire power set of individually clear edges.
    observed = {ids for ids in trials if len(ids) <= 1}
    exact_count = len(gross) - len(singles) + 2 ** len(singles)
    current = ()
    while True:
        # Reconstruct extensions from the independently verified subset table.
        extensions = {
            ids
            for ids in trials
            if len(ids) == len(current) + 1
            and set(current).issubset(ids)
            and singles.issuperset(ids)
        }
        observed.update(extensions)
        eligible = extensions & feasible.keys()
        if not eligible:
            break

        def step(ids, prior=current):
            (added,) = set(ids).difference(prior)
            return rank(feasible[ids])[:3], -gross[added], ids

        proposal = min(eligible, key=step)
        if rank(feasible[current]) <= rank(feasible[proposal]):
            break
        current = proposal
    if feasible[current] != plans["exposure_tie"]:
        raise ValueError("Incorrect exposure tie decision")
    return {"exact": exact_count, "exposure_tie": len(observed)}


def _summary():
    return {
        "cases": 0,
        "verified_subsets": 0,
        "first_difference": dict.fromkeys(("excess", "optional", "sources", "id_only", "same"), 0),
        "different_optional_loss_cases": 0,
        "different_source_count_cases": 0,
        "excess_gap_item_days": 0,
        "max_gap_item_days": 0,
        **{name: Counter() for name in METHODS},
    }


def _add(summary, trials, plans, costs):
    greedy, exact = (plans[name] for name in METHODS)
    key = next(
        (
            name
            for name, g, e in zip(
                ("excess", "optional", "sources", "id_only"), rank(greedy), rank(exact), strict=True
            )
            if g != e
        ),
        "same",
    )
    gap = exact[OUTSIDE] - greedy[OUTSIDE]
    if gap < 0:
        raise ValueError("Exact plan cannot clear less excess")
    summary["first_difference"][key] += 1
    summary["different_optional_loss_cases"] += int(greedy[OPTIONAL] != exact[OPTIONAL])
    summary["different_source_count_cases"] += int(len(greedy["remove"]) != len(exact["remove"]))
    summary["cases"] += 1
    summary["verified_subsets"] += len(trials)
    summary["excess_gap_item_days"] += gap
    summary["max_gap_item_days"] = max(summary["max_gap_item_days"], gap)
    for name in METHODS:
        plan = plans[name]
        if plan["lost_item_days"] or plan["impact"]:
            raise ValueError("Unsafe suggestion")
        summary[name].update(
            required_lost_item_days=plan["lost_item_days"],
            outside_removed_item_days=plan[OUTSIDE],
            optional_lost_item_days=plan[OPTIONAL],
            removed_sources=len(plan["remove"]),
            distinct_queries=costs[name],
        )
    return gap


def _illustration(record, plans):
    return {
        "id": record["id"],
        "posts": [p for p in record["posts"] if p["end"] > 0],
        "grants": [g for g in record["grants"] if g["end"] > 0],
        **{name: {k: plans[name][k] for k in ("remove", OUTSIDE, OPTIONAL)} for name in METHODS},
    }


def roster(seed, catalog):
    with TemporaryDirectory() as base:
        path = Path(base) / "synthetic"
        export_sample(path, seed=seed)
        people = load_sample(path, seed=seed)
    rows = {row["id"]: row for row in _inventory(people, seed)["people"]}
    summary = _summary() | {"seed": seed, "people": SIZE, "excluded": Counter()}
    for person in people:
        row = rows[person["id"]]
        reason = oracle.exclusion(person)
        if row["evaluated"] != (reason is None):
            raise ValueError("Cohort disagreement")
        if reason:
            summary["excluded"][reason] += 1
            continue
        _, trials, plans, gross = verify_calendar(person, row, catalog)
        peak = summary["max_gap_item_days"]
        gap = _add(summary, trials, plans, check_choices(trials, plans, gross))
        if gap > peak:
            summary["largest_gap"] = _illustration(row, plans)
    return summary


def numberings(row):
    """Return one relabeling for each distinct ordering of (role, end) pairs."""
    paths = row["grants"]
    prior = set()
    for perm in permutations(paths):
        key = tuple((g["role"], g["end"]) for g in perm)
        if key in prior:
            continue
        prior.add(key)
        grants = [g | {"source": i} for i, g in enumerate(perm, 1)]
        yield row | {"grants": grants}, {i: g["source"] for i, g in enumerate(perm, 1)}


def relabel(catalog, row, mapping, original_trials, gross):
    """The calendar of an unordered structure is invariant to employee-local ID names."""
    trials, plans = original.compare(row, catalog.prepare(row))
    for ids, trial in trials.items():
        canonical = tuple(sorted(mapping[i] for i in ids))
        if trial != original_trials[canonical] | {"remove": list(ids)}:
            raise ValueError("Relabeling changed a trial result")
    return trials, plans, {i: gross[source] for i, source in mapping.items()}


def grid(catalog):
    seen = known()
    records = [specimen(f"T{i:05d}", *s) for i, s in enumerate(structures(), 1)]
    rows = {r["id"]: r for r in _inventory(records, SEED)["people"]}
    filters = Counter(structures=len(records), baseline_gap=0, insufficient_candidates=0)
    panels = {
        name: _summary() | {"structures": 0, "worse_some_orders_only": 0, "worse_every_order": 0}
        for name in ("all", "unseen", "full_length", "early_expiry")
    }
    largest = None
    calendar_subsets = 0
    retained_calendar_subsets = 0
    for record in records:
        row = rows[record["id"]]
        before, canonical, methods, gross = verify_calendar(record, row, catalog)
        calendar_subsets += len(canonical)
        if before["prior"]:
            filters["baseline_gap"] += 1
            continue
        if len(methods["merge"]["remove"]) < 2:
            filters["insufficient_candidates"] += 1
            continue
        retained_calendar_subsets += len(canonical)
        early = any(g["end"] < before["horizon"] for g in row["grants"])
        targets = [panels["all"], panels["early_expiry" if early else "full_length"]]
        if signature(record) not in seen:
            targets.append(panels["unseen"])
        differences = []
        for numbered, mapping in numberings(row):
            trials, plans, weights = relabel(catalog, numbered, mapping, canonical, gross)
            costs = check_choices(trials, plans, weights)
            peak = panels["all"]["max_gap_item_days"]
            gap = _add(targets[0], trials, plans, costs)
            for summary in targets[1:]:
                _add(summary, trials, plans, costs)
            differences.append(gap > 0)
            if gap > peak:
                largest = _illustration(numbered, plans)
        for summary in targets:
            summary["structures"] += 1
            summary["worse_every_order"] += int(all(differences))
            summary["worse_some_orders_only"] += int(any(differences) and not all(differences))
    return {
        "filters": filters,
        "direct_calendar_subsets": calendar_subsets,
        "retained_calendar_subsets": retained_calendar_subsets,
        "largest_gap": largest,
        **panels,
    }


def study():
    catalog = WithdrawalCatalog()
    return {
        "schema": "withdrawal-transfer/1",
        "synthetic": True,
        "plan_sha256": hashlib.sha256((HERE / "PLAN.md").read_bytes()).hexdigest(),
        "controls": [roster(seed, catalog) for seed in SEEDS],
        "grid": grid(catalog),
    }


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    mode = parser.add_mutually_exclusive_group()
    mode.add_argument("--check", action="store_true")
    mode.add_argument("--write", action="store_true")
    args = parser.parse_args()
    snapshot = original.encode(study())
    if args.check and OUTPUT.read_bytes() != snapshot:
        raise SystemExit("Transfer results differ from replay")
    if args.write:
        OUTPUT.write_bytes(snapshot)
    print(snapshot.decode(), end="")


if __name__ == "__main__":
    main()
