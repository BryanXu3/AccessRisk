"""Cross-check an isolated inventory against a day-by-day reference and flat role matrix."""

from __future__ import annotations

import argparse
import hashlib
import json
from collections import Counter
from pathlib import Path
from tempfile import TemporaryDirectory
from time import perf_counter

from accessrisk.enterprise_fixture import DUTIES, PERMITTED_FIELDS, REGIONS
from accessrisk.governance_batch import _inventory
from accessrisk.governance_intake import SEED, SIZE, export_sample, load_sample

ROOT = Path(__file__).resolve().parents[1]
OUTPUT = ROOT / "web/governance-batch-data.js"
# Independent, flat transcription of the 12 synthetic grants. Do not read expanded IAM paths.
MATRIX = {
    "orders": "order_lookup",
    "contacts": "contact_masked",
    "board": "order_summary",
    "service": "order_lookup contact_masked order_summary",
    "order_admin": "order_lookup order_summary phone_plain order_export",
    "callback": "contact_masked phone_plain",
    "customer_ops": "contact_masked contact_export",
    "settle": "cash_reconcile",
    "maker": "cash_reconcile pay_submit",
    "checker": "cash_reconcile pay_approve",
    "audit": "audit_view",
    "legacy": "legacy_export",
}


def _reference(employee, projection):
    def cells(code, areas, approved=False):
        fields = projection[code]["fields"]
        if approved:
            asset, names = PERMITTED_FIELDS[code].split(":")
            fields = [f"{asset}.{n}" for n in names.split()]
        return {(code, f, a) for f in fields for a in areas}

    tasks = []
    for p in employee["posts"]:
        rule = DUTIES[p["duty"]]
        areas = list(REGIONS) if rule["nationwide"] else [p["region"]]
        task = set()
        for code in rule["needs"]:
            task |= cells(code, areas, True)
        ceiling = task.copy()
        for code in rule["optional"]:
            ceiling |= cells(code, areas, True)
        tasks.append((p, task, ceiling))
    paths = []
    for g in employee["grants"]:
        areas = list(REGIONS) if g["scope"] == "all" else [g["scope"]]
        path = set()
        for code in MATRIX[g["role"]].split():
            path |= cells(code, areas)
        paths.append((g, path))

    def daily(day):
        need, allow, held = set(), set(), set()
        for p, task, ceiling in tasks:
            if p["start"] <= day < p["end"]:
                need.update(task)
                allow.update(ceiling)
        for g, path in paths:
            if g["start"] <= day < g["end"]:
                held.update(path)
        return need, allow, held

    need, allow, held = daily(0)
    missing = need - held
    outside = held - allow
    active = [(g, path) for g, path in paths if g["start"] <= 0 < g["end"]]
    calendar = {g["source"]: [] for g, _ in active}
    expiring, overhang = set(), set()
    for day in range(max(p["end"] for p, _, _ in tasks)):
        required, limit, effective = daily(day)
        expiring.update(required - effective - missing)
        overhang.update(effective - limit - outside)
        for source, days in calendar.items():
            after = set()
            for g, path in paths:
                if g["source"] != source and g["start"] <= day < g["end"]:
                    after.update(path)
            # A gap that already existed on this day is never a loss caused by removal.
            days.append((required & effective) - after)

    def incompatible(rights):
        return {r for a, _, r in rights if a == "pay_submit"} & {
            r for a, _, r in rights if a == "pay_approve"
        }

    conflict = incompatible(held)
    unknown = any(g["role"] == "legacy" for g, _ in active)
    outcomes = {}
    for source, selected in active:
        after = set()
        for g, path in active:
            if g["source"] != source["source"]:
                after.update(path)
        outcomes[source["source"]] = (
            len(selected & after),
            len(need - after - missing),
            len(selected - allow),
        )
    return {
        "unknown": unknown,
        "outside": len(outside),
        "missing": len(missing),
        "sod": conflict,
        "goal_sod": set() if unknown else incompatible(held | need) - conflict,
        "task_sod": set() if unknown else incompatible(need),
        "overhang": len(overhang),
        "expiring": len(expiring),
        "outcomes": outcomes,
        "calendar": calendar,
        "primary_only": bool(held - tasks[0][2] or conflict),
    }


def _matches_calendar(windows, policy, days):
    """Expand the product result for an exact day/atom comparison to the independent replay."""
    if not isinstance(windows, list):
        return False
    actual = [set() for _ in days]
    seen = set()
    for window in windows:
        a, b = window["start"], window["end"]
        if not window["items"] or not 0 <= a < b <= len(days):
            return False
        for i in window["items"]:
            if type(i) is not int or not 0 <= i < len(policy) or i in seen:
                return False
            seen.add(i)
            for day in range(a, b):
                actual[day].add(policy[i])
    return actual == days


def _compare(data, records):
    projection = json.loads((ROOT / "src/accessrisk/operation_projections_v1.json").read_text())
    rows = {r["id"]: r for r in data["people"]}
    methods = {
        k: {"tp": 0, "fp": 0, "fn": 0, "tn": 0}
        for k in ("login", "system_login", "action_idle", "peer", "boundary")
    }
    removal = {"n": 0, "remaining": 0, "lost": 0, "both": 0, "unknown": 0, "mismatches": 0}
    policy = [tuple(cell) for cell in data["policy_atoms"]]
    term = {"with_task": 0, "lost": 0, "delayed_only": 0, "mixed": 0, "mismatches": 0}
    preflight = {"goal_sod": 0, "task_sod": 0}
    reasons = Counter()
    daily_errors = 0
    unresolved = {name: {"n": 0, "positive": 0} for name in ("system_login", "action_idle")}
    primary_only = {"multi": 0, "false_positives": 0}
    positives = 0
    movement = Counter()
    for employee in records:
        r = rows[employee["id"]]
        expected = _reference(employee, projection)
        daily_errors += int(
            any(expected[k] != r[k] for k in ("outside", "missing", "expiring", "overhang"))
            or any(expected[k] != set(r.get(k, [])) for k in ("sod", *preflight))
            or expected["unknown"] != ("unknown" in r["flags"])
        )
        refs = expected["outcomes"]
        outputs = {g["source"]: g for g in r["grants"]}
        if outputs.keys() != refs.keys():
            raise ValueError("Active source mismatch")
        if expected["unknown"]:
            removal["unknown"] += len(refs)
            if any(g["impact"] is not None for g in outputs.values()):
                raise ValueError("Incomplete catalog cannot support removal schedules")
        else:
            for key, outcome in refs.items():
                residual, loss, _ = outcome
                removal["n"] += 1
                removal["remaining"] += int(bool(residual))
                removal["lost"] += int(bool(loss))
                removal["both"] += int(bool(residual and loss))
                removal["mismatches"] += int(
                    outcome != tuple(outputs[key][k] for k in ("remaining", "lost", "outside"))
                )
                days = expected["calendar"][key]
                immediate = days[0] if days else set()
                term["with_task"] += bool(days)
                term["lost"] += any(days)
                term["delayed_only"] += not immediate and any(days)
                term["mixed"] += bool(immediate) and any(cells - immediate for cells in days)
                term["mismatches"] += not _matches_calendar(outputs[key]["impact"], policy, days)

        reason = (
            "left"
            if employee["status"] == "left"
            else "no_grant"
            if not refs
            else "unknown"
            if expected["unknown"]
            else None
        )
        if bool(reason) == r["evaluated"]:
            raise ValueError("Cohort mismatch")
        if reason:
            reasons[reason] += 1
            continue
        positive = bool(expected["outside"] or expected["sod"])
        for name in preflight:
            preflight[name] += bool(expected[name])
        positives += positive
        movement["outside"] += int(bool(expected["outside"]))
        movement["sod"] += int(bool(expected["sod"]))
        movement["both"] += int(bool(expected["outside"] and expected["sod"]))
        for name, stats in unresolved.items():
            if r[name] == "unknown":
                stats["n"] += 1
                stats["positive"] += positive
        if any(p["kind"] == "relief" for p in employee["posts"]):
            primary_only["multi"] += 1
            primary_only["false_positives"] += int(expected["primary_only"] and not positive)
        guesses = {
            "system_login": r["system_login"] == "stale",
            "action_idle": r["action_idle"] == "idle",
            "login": r["login_days"] is None or r["login_days"] >= 90,
            "peer": any(g["role"] != r["peer_role"] for g in r["grants"]),
            "boundary": bool(r["outside"] or r.get("sod")),
        }
        for key, predicted in guesses.items():
            methods[key][("t" if positive == predicted else "f") + ("p" if predicted else "n")] += 1

    n = len(records) - sum(reasons.values())
    data["evaluation"] = {
        "n": n,
        "positive": positives,
        "negative": n - positives,
        "excluded": sum(reasons.values()),
        "reasons": dict(reasons),
        "conditions": dict(movement),
        "methods": methods,
        "unresolved": unresolved,
        "primary_only": primary_only,
        "preflight": preflight,
        "daily_mismatches": daily_errors,
    }
    data["removal"] = removal | {"term": term}


def _run(directory, size, seed):
    records = load_sample(directory, size=size, seed=seed)
    data = _inventory(records, seed)
    _compare(data, records)
    digest = hashlib.sha256()
    for path in sorted(directory.glob("*.csv")):
        digest.update(path.name.encode("ascii") + b"\0" + path.read_bytes())
    data["input_sha256"] = digest.hexdigest()
    return data


def study(*, size=SIZE, seed=SEED, directory=None):
    if directory is not None:
        return _run(Path(directory), size, seed)
    with TemporaryDirectory() as tmp:
        path = Path(tmp) / "synthetic"
        export_sample(path, size=size, seed=seed)
        return _run(path, size, seed)


def encode(data):
    body = json.dumps(data, ensure_ascii=False, separators=(",", ":"), sort_keys=True)
    return ("window.GOVERNANCE_BATCH = " + body + ";\n").encode()


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--size", type=int, default=SIZE)
    parser.add_argument("--seed", type=int, default=SEED)
    sources = parser.add_mutually_exclusive_group()
    sources.add_argument("--export", type=Path)
    sources.add_argument("--input", type=Path)
    artifacts = parser.add_mutually_exclusive_group()
    artifacts.add_argument("--write", action="store_true")
    artifacts.add_argument("--check", action="store_true")
    args = parser.parse_args()
    if (args.write or args.check) and (args.size, args.seed) != (SIZE, SEED):
        parser.error("The published snapshot uses the default size and seed")
    start = perf_counter()
    if args.export:
        export_sample(args.export, size=args.size, seed=args.seed)
    data = study(size=args.size, seed=args.seed, directory=args.input or args.export)
    snapshot = encode(data)
    print(
        json.dumps(
            {k: v for k, v in data.items() if k not in ("people", "labels", "policy_atoms")},
            ensure_ascii=False,
            indent=2,
        )
    )
    print(
        f"{len(snapshot)} bytes, SHA-256 {hashlib.sha256(snapshot).hexdigest()}, {perf_counter() - start:.3f} s"
    )
    if (
        data["evaluation"]["daily_mismatches"]
        or data["removal"]["mismatches"]
        or data["removal"]["term"]["mismatches"]
    ):
        raise SystemExit("Reference disagreement")
    if args.write:
        OUTPUT.write_bytes(snapshot)
    if args.check and OUTPUT.read_bytes() != snapshot:
        raise SystemExit("Snapshot differs")


if __name__ == "__main__":
    main()
