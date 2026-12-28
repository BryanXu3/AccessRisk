"""Replay joint withdrawal trials, or inspect one employee of the fixed synthetic roster."""

from __future__ import annotations

import argparse
import hashlib
import json
import sys
from collections import Counter
from itertools import combinations
from pathlib import Path
from tempfile import TemporaryDirectory

ROOT = Path(__file__).resolve().parents[2]
sys.path[:0] = [str(ROOT / "src"), str(ROOT)]

from accessrisk.enterprise_fixture import AS_OF, day
from accessrisk.governance_batch import _inventory
from accessrisk.governance_intake import SEED, SIZE, export_sample, load_sample
from accessrisk.joint_withdrawal import Ineligible, WithdrawalCatalog, preference
from research.joint_withdrawal import oracle

OUTPUT = Path(__file__).with_name("results.json")
EXAMPLES = {
    "S00022": "duplicate",
    "S02375": "delayed",
    "S02000": "greedy",
    "S00014": "prior",
    "S00411": "optional",
}


def _roster():
    with TemporaryDirectory() as root:
        path = Path(root) / "synthetic"
        export_sample(path)
        digest = hashlib.sha256()
        for table in sorted(path.glob("*.csv")):
            digest.update(table.name.encode("ascii") + b"\0" + table.read_bytes())
        return load_sample(path), digest.hexdigest()


def _ordered(trials, candidates):
    chosen = ()
    for source in candidates:
        proposal = (*chosen, source)
        if not trials[proposal]["impact"]:
            chosen = proposal
    return trials[chosen]


def _greedy(trials, candidates, tie_weights=None):
    """Recompute gains after every step, stopping if the best addition is worse."""
    chosen = ()
    while True:
        options = []
        for source in candidates:
            if source in chosen:
                continue
            trial = trials[tuple(sorted((*chosen, source)))]
            if not trial["impact"]:
                rank = preference(trial)
                tie = -tie_weights[source] if tie_weights is not None else 0
                options.append((rank[:-1], tie, rank[-1]))
        if not options:
            return trials[chosen]
        proposal = min(options)[-1]
        if preference(trials[proposal]) >= preference(trials[chosen]):
            return trials[chosen]
        chosen = proposal


def compare(row, review):
    employee = row["id"]
    trials = {
        selection: review.simulate(employee, selection)
        for size in range(len(review.sources) + 1)
        for selection in combinations(review.sources, size)
    }
    # The batch single-source study remains an explicit compatibility check.
    for g in row["grants"]:
        if trials[g["source"],]["impact"] != g["impact"]:
            raise ValueError(f"{employee} single-source disagreement")
    candidates = tuple(i for i in review.sources if not trials[i,]["impact"])
    gross = {g["source"]: g["outside"] for g in row["grants"]}
    methods = {
        "merge": trials[candidates],
        "greedy": _ordered(trials, candidates),
        "value_greedy": _greedy(trials, candidates),
        "exposure_tie": _greedy(trials, candidates, gross),
        "exact": review.recommend(employee),
        "preserve_optional": review.recommend(employee, preserve_optional=True),
        "conflicts_first": review.recommend(employee, conflicts_first=True),
    }
    return trials, methods


def counterexample(catalog):
    """Hand-built after observing the exposure tie break. Never add this row to the cohort."""
    record = {
        "id": "stress",
        "status": "active",
        "posts": [
            {
                "dept": "finance",
                "job": "reconcile",
                "duty": "settle",
                "kind": "primary",
                "start": -50,
                "end": 30,
                "region": "east",
            }
        ],
        "grants": [
            {
                "source": i,
                "via": "group" if i == 3 else "direct",
                "scope": "east",
                "role": "maker" if i == 1 else "checker",
                "start": -50,
                "end": 30,
            }
            for i in (1, 2, 3)
        ],
        "logins": [],
        "events": [],
        "coverage": [{"system": "finance", "days": 50, "login_days": 50}],
    }
    row = _inventory([record], SEED)["people"][0]
    review = catalog.prepare(row)
    trials, plans = compare(row, review)
    oracle.verify(record, catalog.policy_atoms, review.baseline(), trials, plans)
    return {
        "synthetic": True,
        "included_in_cohort": False,
        "grants": record["grants"],
        "posts": record["posts"],
        "exposure_tie": plans["exposure_tie"],
        "exact": plans["exact"],
    }


def _metrics(baseline, trial):
    impact = trial["impact"]
    return {
        "people_with_removals": int(bool(trial["remove"])),
        "removed_sources": len(trial["remove"]),
        "people_with_new_gaps": int(bool(impact)),
        "immediate": int(bool(impact) and impact[0]["start"] == 0),
        "delayed_only": int(bool(impact) and impact[0]["start"] > 0),
        "prior_and_new": int(bool(impact) and bool(baseline["prior"])),
        "lost_item_days": trial["lost_item_days"],
        "outside_removed_item_days": trial["outside_removed_item_days"],
        "optional_lost_item_days": trial["optional_lost_item_days"],
        "people_with_optional_loss": int(trial["optional_lost_item_days"] > 0),
        "remaining_conflict_region_days": trial["remaining_conflict_region_days"],
        "people_with_residual_conflicts": int(trial["remaining_conflict_region_days"] > 0),
    }


def study():
    records, digest = _roster()
    batch = _inventory(records, SEED)
    rows = {row["id"]: row for row in batch["people"]}
    catalog = WithdrawalCatalog()
    if catalog.policy_atoms != tuple(map(tuple, batch["policy_atoms"])):
        raise ValueError("The inventory and trial atom dictionaries differ")
    cohort, excluded, baseline, checked = Counter(), Counter(), Counter(), Counter()
    methods, differences, examples = {}, {}, {}
    for record in records:
        employee = record["id"]
        row = rows[employee]
        reason = oracle.exclusion(record)
        if row["evaluated"] != (reason is None):
            raise ValueError(f"{employee} cohort mismatch")
        try:
            review = catalog.prepare(row)
        except Ineligible as error:
            if str(error) != reason:
                raise ValueError(f"{employee} exclusion mismatch") from error
            excluded[reason] += 1
            continue
        if reason is not None:
            raise ValueError(f"{employee} unexpected inclusion")
        before = review.baseline()
        trials, plans = compare(row, review)
        best = plans["exact"]
        checked.update(oracle.verify(record, catalog.policy_atoms, before, trials, plans))
        candidates = plans["merge"]["remove"]
        cohort.update(
            eligible=1,
            active_sources=len(review.sources),
            individually_clear_sources=len(candidates),
            people_with_candidates=int(bool(candidates)),
            people_with_multiple_candidates=int(len(candidates) >= 2),
        )
        cohort["max_active_sources"] = max(cohort["max_active_sources"], len(review.sources))
        baseline.update(
            prior_item_days=before["prior_item_days"],
            people_with_prior_gaps=int(bool(before["prior"])),
            outside_item_days=before["outside_item_days"],
            optional_item_days=before["optional_item_days"],
            conflict_region_days=before["conflict_region_days"],
            people_with_conflicts=int(bool(before["conflict_region_days"])),
        )
        for name, trial in plans.items():
            methods.setdefault(name, Counter()).update(_metrics(before, trial))
            if name in ("greedy", "value_greedy", "exposure_tie", "preserve_optional"):
                delta = best["outside_removed_item_days"] - trial["outside_removed_item_days"]
                differences.setdefault(name, Counter()).update(
                    different_selection=int(trial["remove"] != best["remove"]),
                    less_outside_removed_people=int(delta > 0),
                    less_outside_removed_item_days=delta,
                )
        if employee in EXAMPLES:
            examples[employee] = {
                **before,
                "kind": EXAMPLES[employee],
                "candidates": candidates,
                "greedy": plans["greedy"]["remove"],
                "value_greedy": plans["value_greedy"]["remove"],
                "exposure_tie": plans["exposure_tie"]["remove"],
                "recommended": best["remove"],
                "preserve_optional": plans["preserve_optional"]["remove"],
                "conflicts_first": plans["conflicts_first"]["remove"],
                "trials": list(trials.values()),
            }
    return {
        "schema": "joint-withdrawal/1",
        "synthetic": True,
        "as_of": AS_OF.isoformat(),
        "seed": SEED,
        "input_sha256": digest,
        "cohort": {"people": SIZE, "excluded": excluded, **cohort},
        "baseline": baseline,
        "methods": methods,
        "differences_from_exact": differences,
        "oracle": checked,
        "examples": [examples[key] for key in EXAMPLES],
        "hand_built_counterexample": counterexample(catalog),
    }


def inspect_employee(employee, remove, preserve_optional, conflicts_first=False):
    records, digest = _roster()
    record = next((p for p in records if p["id"] == employee), None)
    if record is None:
        raise ValueError("Employee outside the fixed synthetic roster")
    catalog = WithdrawalCatalog()
    review = catalog.prepare(record)
    selection = review.sources if remove is None else remove

    def dated(windows):
        return [
            {
                **window,
                "from": day(window["start"]),
                "until_exclusive": day(window["end"]),
                "atoms": [catalog.policy_atoms[i] for i in window["items"]],
            }
            for window in windows
        ]

    def describe(trial):
        return {**trial, "impact": dated(trial["impact"])}

    before = review.baseline()
    return {
        "synthetic": True,
        "read_only": True,
        "as_of": AS_OF.isoformat(),
        "input_sha256": digest,
        "preserve_optional": preserve_optional,
        "conflicts_first": conflicts_first,
        **before,
        "prior": dated(before["prior"]),
        "posts": record["posts"],
        "active_sources": [g for g in record["grants"] if g["source"] in review.sources],
        "requested": describe(review.simulate(employee, selection)),
        "recommended": describe(
            review.recommend(
                employee,
                selection,
                preserve_optional=preserve_optional,
                conflicts_first=conflicts_first,
            )
        ),
    }


def encode(data):
    return (json.dumps(data, ensure_ascii=False, sort_keys=True, indent=2) + "\n").encode()


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__, allow_abbrev=False)
    mode = parser.add_mutually_exclusive_group()
    mode.add_argument("--check", action="store_true", help="Replay and compare results.json")
    mode.add_argument("--write", action="store_true", help="Regenerate results.json")
    mode.add_argument("--employee", help="Review a synthetic employee, e.g. S02000")
    parser.add_argument("--remove", nargs="+", type=int, help="Local IDs, defaults to all active")
    parser.add_argument("--preserve-optional", action="store_true", help="Keep optional coverage")
    parser.add_argument(
        "--conflicts-first", action="store_true", help="Prioritize conflict reduction"
    )
    args = parser.parse_args(argv)
    if args.employee is not None:
        try:
            result = inspect_employee(
                args.employee, args.remove, args.preserve_optional, args.conflicts_first
            )
        except Ineligible as error:
            parser.error("No in-service recommendation for this record (" + str(error) + ")")
        except ValueError as error:
            parser.error(str(error))
        print(encode(result).decode(), end="")
        return
    if args.remove is not None or args.preserve_optional or args.conflicts_first:
        parser.error("Trial selection and policy options require --employee")
    result = study()
    snapshot = encode(result)
    if args.check and OUTPUT.read_bytes() != snapshot:
        raise SystemExit("Joint withdrawal results differ from the replay")
    if args.write:
        OUTPUT.write_bytes(snapshot)
    summary = {
        k: v for k, v in result.items() if k not in ("examples", "hand_built_counterexample")
    }
    print(encode(summary).decode(), end="")


if __name__ == "__main__":
    main()
