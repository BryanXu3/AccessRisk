"""Rebuild small static assets and compare the JavaScript model with the Python study."""

from __future__ import annotations

import argparse
import json
import re
import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
sys.path[:0] = [str(ROOT / "src"), str(ROOT)]

from accessrisk.enterprise_catalog import build_catalog
from accessrisk.enterprise_fixture import CONFLICTS, DUTIES, PERMITTED_FIELDS, ROLES
from accessrisk.enterprise_iam import expand_roles
from accessrisk.joint_withdrawal import WithdrawalCatalog
from research.joint_withdrawal import oracle, run
from scripts import study_governance_batch as batch_study

WEB = ROOT / "web"
DATA = WEB / "joint-data.js"
MODEL = WEB / "joint-model.js"
NODE = Path(__file__).with_name("verify_model.cjs")


def _json(value):
    return json.dumps(value, ensure_ascii=False, separators=(",", ":"), sort_keys=True)


def _fingerprint(text):
    """Mirror 32-bit FNV-1a over JS UTF-16 code units. Only for detecting asset mismatches."""
    value = 2166136261
    for char in text:
        if ord(char) > 0xFFFF:
            raise ValueError("Snapshot vocabulary must fit a single UTF-16 code unit")
        value = ((value ^ ord(char)) * 16777619) & 0xFFFFFFFF
    return value


def _rules():
    actions = {a["id"]: a for a in build_catalog()["actions"]}
    roles = expand_roles(ROLES, actions)
    # Action names alone suffice only if catalog columns match the indexed policy exactly.
    for code, spec in PERMITTED_FIELDS.items():
        asset, fields = spec.split(":")
        if {asset + "." + name for name in fields.split()} != set(actions[code]["fields"]):
            raise ValueError("The web model requires exact catalog/policy field parity")
    if any(
        set(role["effective"]) - PERMITTED_FIELDS.keys()
        for role in roles.values()
        if role["complete"]
    ):
        raise ValueError("Missing policy atoms for an active role")
    return {
        "roles": {k: v["effective"] for k, v in roles.items() if v["complete"]},
        "duties": {
            k: {key: v[key] for key in ("needs", "optional", "nationwide")}
            for k, v in DUTIES.items()
            if v["needs"]
        },
        "conflicts": sorted(CONFLICTS),
    }


def assets(batch, study):
    payload = _json(
        {
            "schema": "joint-model/1",
            "rules": _rules(),
            "study": {
                key: value for key, value in study.items() if key != "hand_built_counterexample"
            },
        }
    )
    data = f"globalThis.JOINT_REVIEW = {payload};\n"
    pair = [_fingerprint(_json(batch)), _fingerprint(payload)]
    model, count = re.subn(
        r"const snapshot = \[\d+, \d+\];",
        f"const snapshot = {pair};",
        MODEL.read_text(encoding="utf-8"),
    )
    if count != 1:
        raise ValueError("Missing model version markers")
    return data.encode(), model.encode()


def _prepare(write):
    batch = batch_study.study()
    if batch_study.encode(batch) != batch_study.OUTPUT.read_bytes():
        raise ValueError("Original governance batch asset differs from the synthetic replay")
    study = run.study()
    if run.encode(study) != run.OUTPUT.read_bytes():
        raise ValueError("Study results differ from the replay")
    data, model = assets(batch, study)
    if write:
        DATA.write_bytes(data)
        MODEL.write_bytes(model)
    if DATA.read_bytes() != data or MODEL.read_bytes() != model:
        raise ValueError("Stale joint model assets")
    return batch, study


def _conflict_days(spans, horizon):
    days = [set() for _ in range(horizon)]
    for span in spans:
        start, end, region = span["start"], span["end"], span["region"]
        if not 0 <= start < end <= horizon:
            raise ValueError("Invalid conflict dates")
        for day in range(start, end):
            if region in days[day]:
                raise ValueError("Repeated region-day")
            days[day].add(region)
    return days


def _conflict_regions(held):
    return {r for action, _, r in held if action == "pay_submit"} & {
        r for action, _, r in held if action == "pay_approve"
    }


def _details(trial, calendar, policy):
    """Expand every extra UI interval and compare it to independent daily rights."""
    horizon = len(calendar)
    outside = oracle._decode(trial.pop("outside_removed"), policy, horizon)
    optional = oracle._decode(trial.pop("optional_lost"), policy, horizon)
    conflicts = _conflict_days(trial.pop("remaining_conflicts"), horizon)
    for day, (needs, allowed, paths, before) in enumerate(calendar):
        after = set().union(*(p for k, p in paths.items() if k not in trial["remove"]))
        removed = before - after
        if (
            outside[day] != removed - allowed
            or optional[day] != (removed & allowed) - needs
            or conflicts[day] != _conflict_regions(after)
        ):
            raise ValueError(f"Extra interval mismatch on day {day}, sources {trial['remove']}")


def _limited(trials, ids):
    """Reference for choose() over one user-selected candidate pool and all four settings."""

    def best(strict, conflict):
        eligible = [
            t
            for selected, t in trials.items()
            if set(selected).issubset(ids)
            and not t["impact"]
            and (not strict or not t["optional_lost_item_days"])
        ]
        return min(
            eligible,
            key=lambda t: (
                t["remaining_conflict_region_days"] if conflict else 0,
                -t["outside_removed_item_days"],
                t["optional_lost_item_days"],
                -len(t["remove"]),
                t["remove"],
            ),
        )["remove"]

    return [best(False, False), best(True, False), best(False, True), best(True, True)]


def _compare(row, catalog, entry, saved):
    report = entry["report"]
    employee = row["id"]
    review = catalog.prepare(row)
    trials, plans = run.compare(row, review)
    calendar = list(oracle._calendar(row))
    actual_sources = report.pop("sources")
    expected_sources = [
        {"source": number, "items": sorted(catalog.policy_atoms.index(cell) for cell in rights)}
        for number, rights in sorted(calendar[0][2].items())
    ]
    if actual_sources != expected_sources:
        raise ValueError(f"{employee} source expansion mismatch")
    if _conflict_days(report.pop("conflicts"), len(calendar)) != [
        _conflict_regions(held) for _, _, _, held in calendar
    ]:
        raise ValueError(f"{employee} initial conflicts differ")

    for js, selection, limited in zip(report["trials"], trials, entry["restricted"], strict=True):
        _details(js, calendar, catalog.policy_atoms)
        if js != trials[selection]:
            raise ValueError(f"{employee} trial mismatch for {selection}")
        if limited != _limited(trials, selection):
            raise ValueError(f"{employee} restricted policies differ for {selection}")

    expected = {
        **review.baseline(),
        "kind": run.EXAMPLES.get(employee, "custom"),
        "candidates": plans["merge"]["remove"],
        "recommended": plans["exact"]["remove"],
        "trials": list(trials.values()),
        **{
            name: trial["remove"] for name, trial in plans.items() if name not in ("merge", "exact")
        },
    }
    if report != expected or (saved is not None and saved != report):
        raise ValueError(f"{employee} report or saved example mismatch")
    return len(trials)


def verify(batch, study):
    process = subprocess.run(
        ["node", str(NODE)], check=True, stdout=subprocess.PIPE, encoding="utf-8", timeout=90
    )
    lines = process.stdout.splitlines()
    faults = json.loads(lines.pop())["faults"]
    saved = {row["id"]: row for row in study["examples"]}
    catalog = WithdrawalCatalog()
    eligible = excluded = subsets = examples = 0
    for row, line in zip(batch["people"], lines, strict=True):
        employee, result = row["id"], json.loads(line)
        if reason := oracle.exclusion(row):
            if result != {"id": employee, "reason": reason}:
                raise ValueError(f"{employee} expected rejection for {reason}")
            excluded += 1
            continue
        subsets += _compare(row, catalog, result, saved.get(employee))
        eligible += 1
        examples += int(employee in saved)
    if (
        eligible != study["cohort"]["eligible"]
        or subsets != study["oracle"]["subsets"]
        or examples != len(saved)
        or not faults
    ):
        raise ValueError("Incomplete web model cross-check")
    return {
        "eligible": eligible,
        "excluded": excluded,
        "subsets": subsets,
        "recommendations": 3 * eligible,
        "restricted_policy_checks": 4 * subsets,
        "examples": examples,
        "expected_rejections": len(faults),
    }


def main():
    parser = argparse.ArgumentParser(description=__doc__, allow_abbrev=False)
    mode = parser.add_mutually_exclusive_group(required=True)
    mode.add_argument("--check", action="store_true", help="Read and verify both assets")
    mode.add_argument("--write", action="store_true", help="Refresh data and model version markers")
    args = parser.parse_args()
    print(json.dumps(verify(*_prepare(args.write)), sort_keys=True))


if __name__ == "__main__":
    main()
