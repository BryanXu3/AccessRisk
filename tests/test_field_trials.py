"""Independent expectations for synthetic reconciliation projections."""

import json
import re
import shutil
import sqlite3
import subprocess
import sys
from collections import Counter
from functools import partial
from itertools import product
from pathlib import Path

import pytest

from accessrisk import field_trials
from accessrisk.enterprise_catalog import demo_database
from accessrisk.enterprise_fixture import PERMITTED_FIELDS, ROLES

ROOT = Path(__file__).resolve().parents[1]
FIELDS = ("order_id", "region", "due_minor", "paid_minor", "delta_minor", "account_tail")
REGIONS = ("east", "south", "west", "north")
TASKS = ("daily", "month")
MODES = ("normal", "no_scope", "mask_fault", "delta_fault")
COLUMNS = [tuple(name for i, name in enumerate(FIELDS) if n & (1 << i)) for n in range(64)]

# Odd masks in these two intervals carry an ID and the supplied difference.
# Month-end also needs the tail. Only four other masks can reconstruct a difference.
DIRECT = {"daily": {*range(17, 32, 2), *range(49, 64, 2)}, "month": set(range(49, 64, 2))}
RECOMPUTED = {"daily": {13, 15, 45, 47}, "month": {45, 47}}
ANSWERS = {
    # Successful count, inclusion-minimal projections, projections within all bounds.
    ("daily", "normal"): (20, [13, 17], [17]),
    ("month", "normal"): (10, [45, 49], [49]),
    ("daily", "no_scope"): (0, [], []),
    ("month", "no_scope"): (0, [], []),
    ("daily", "mask_fault"): (20, [13, 17], [17]),
    ("month", "mask_fault"): (0, [], []),
    ("daily", "delta_fault"): (4, [13], []),
    ("month", "delta_fault"): (2, [45], []),
}


@pytest.fixture(scope="module")
def report():
    return field_trials.study()


def _status(task, mode, mask):
    if mode == "no_scope":
        return "scope"
    if mask not in DIRECT[task] | RECOMPUTED[task]:
        return "missing"
    if mode == "mask_fault" and task == "month":
        return "mask"
    if mode == "delta_fault" and mask in DIRECT[task]:
        return "difference"
    return "match"


def test_exhaustive_protocol_and_denominators(report):
    assert (field_trials.FIELDS, field_trials.REGIONS, field_trials.TASKS, field_trials.MODES) == (
        FIELDS,
        REGIONS,
        TASKS,
        MODES,
    )
    assert report["synthetic"] is True
    assert report == {
        "schema": "field-trials/1",
        "synthetic": True,
        "fields": list(FIELDS),
        "regions": list(REGIONS),
        "tasks": list(TASKS),
        "modes": list(MODES),
        "cases": report["cases"],
        "summary": {"cases": 32, "trials": 2048, "passed": 224, "safe": 12},
    }
    keys = [(c["region"], c["task"], c["mode"]) for c in report["cases"]]
    assert Counter(keys) == Counter(product(REGIONS, TASKS, MODES))
    statuses = Counter(t["status"] for c in report["cases"] for t in c["trials"])
    assert statuses == {"match": 224, "scope": 512, "missing": 1176, "difference": 96, "mask": 40}
    assert ROLES["settle"]["actions"] == ["cash_reconcile"]
    assert not ROLES["settle"]["includes"]
    assert PERMITTED_FIELDS["cash_reconcile"] == "reconciliation:" + " ".join(FIELDS)


def _case(report, region, task, mode):
    return next(
        c for c in report["cases"] if (c["region"], c["task"], c["mode"]) == (region, task, mode)
    )


@pytest.mark.parametrize("region,task,mode", list(product(REGIONS, TASKS, MODES)))
def test_each_projection_and_its_exposures(report, region, task, mode):
    case = _case(report, region, task, mode)
    passed, minima, admissible = ANSWERS[task, mode]
    ceiling = 17 if task == "daily" else 49
    assert case == {
        "region": region,
        "task": task,
        "mode": mode,
        "ceiling": ceiling,
        "expected": 4 if task == "daily" else 3,
        "available": 16 if mode == "no_scope" else 4,
        "passed": passed,
        "safe": len(admissible),
        "minima": minima,
        "admissible": admissible,
        "trials": case["trials"],
    }
    assert len(case["trials"]) == 64
    for mask, trial in enumerate(case["trials"]):
        status = _status(task, mode, mask)
        assert trial["ok"] is (status == "match")
        assert trial["admit"] is (mask in admissible)
        assert trial == {
            "mask": mask,
            "status": status,
            "leaked": 12 if mode == "no_scope" else 0,
            "raw": 4 if mode == "mask_fault" and mask >= 32 else 0,
            "extra": len(set(COLUMNS[mask]) - set(COLUMNS[ceiling])),
            "ok": status == "match",
            "admit": mask in admissible,
        }, mask


def _observe_queries(monkeypatch, observe):
    class Observed(sqlite3.Connection):
        def execute(self, sql, parameters=(), /):
            cursor = super().execute(sql, parameters)
            statement = " ".join(sql.lower().replace('"', "").split())
            if statement.startswith("select ") and " from reconciliation " in statement + " ":
                names = tuple(column[0] for column in cursor.description)
                observe(statement, tuple(parameters), names, cursor)
            return cursor

    monkeypatch.setattr(sqlite3, "connect", partial(sqlite3.connect, factory=Observed))


def test_every_trial_executes_only_its_projection_with_bound_scope(monkeypatch):
    reads = Counter()
    unscoped = Counter()
    with demo_database() as db:
        source = db.execute("""
            SELECT order_id, region, amount_minor, paid_minor, bank_account
            FROM orders JOIN customer USING(customer_id) JOIN payment USING(order_id)
        """)
        originals = {
            (key, area, due, paid, due - paid, "****" + account[-4:])
            for key, area, due, paid, account in source
        }

    def record(_, row):
        unscoped[row] += 1
        return row

    def observe(statement, params, names, cursor):
        assert "*" not in statement.split(" from ", 1)[0]
        if params:
            assert re.search(r"\bwhere\s+region\s*=\s*\?", statement)
        else:
            assert " where " not in statement
            if names == FIELDS:
                cursor.row_factory = record
        reads[names, params] += 1

    _observe_queries(monkeypatch, observe)
    field_trials.study()
    expected = Counter()
    for names in COLUMNS:
        projected = names or ("1",)
        expected[projected, ()] = 8
        for area in "东南西北":
            expected[projected, (area,)] = 6
    assert reads == expected
    assert len(originals) == 12
    assert originals <= unscoped.keys()
    assert len(unscoped) == 16 and set(unscoped.values()) == {8}
    for area in "东南西北":
        differences = [r[4] for r in unscoped if r[1] == area]
        assert sorted((d > 0) - (d < 0) for d in differences) == [-1, 0, 1, 1]


def test_equal_size_wrong_region_is_detected_even_without_projected_fields(monkeypatch):
    class Misdirected(sqlite3.Connection):
        def execute(self, sql, parameters=(), /):
            if "from reconciliation" in sql.lower() and parameters == ("东",):
                parameters = ("北",)
            return super().execute(sql, parameters)

    monkeypatch.setattr(sqlite3, "connect", partial(sqlite3.connect, factory=Misdirected))
    result = field_trials.study()
    for task in TASKS:
        case = _case(result, "east", task, "normal")
        assert case["available"] == 4 and case["passed"] == 0
        assert {(t["status"], t["leaked"]) for t in case["trials"]} == {("scope", 4)}


def test_results_follow_individual_returned_values_not_mode_or_column_names(monkeypatch):
    def swap_differences(_, row):
        # Keep the same totals and multiset of differences, assigned to the wrong orders.
        key, area, due, paid, *tail = row
        delta = due - paid
        if delta in (1, 2):
            due = paid + (3 - delta)
        return key, area, due, paid, *tail

    def change_tail(_, row):
        key, delta, tail = row
        if not tail.startswith("****"):
            # Repair all visible month-end exceptions, leaving one raw input on the settled row.
            if delta:
                tail = "****" + tail[-4:]
        elif delta < 0:
            # Keep the mask format but corrupt a single nonzero order.
            tail = tail[:-1] + str((int(tail[-1]) + 1) % 10)
        return key, delta, tail

    def observe(statement, params, names, cursor):
        if names in (COLUMNS[15], COLUMNS[47]):
            cursor.row_factory = swap_differences
        elif names == COLUMNS[17]:
            cursor.row_factory = lambda _, row: (row[0], abs(row[1]))
        elif names == COLUMNS[49]:
            cursor.row_factory = change_tail

    _observe_queries(monkeypatch, observe)
    result = field_trials.study()
    for region in REGIONS:
        daily = _case(result, region, "daily", "normal")
        assert daily["trials"][15]["status"] == "difference"
        assert daily["trials"][17]["status"] == "difference"
        assert daily["trials"][13]["ok"] and daily["trials"][49]["ok"]
        assert daily["minima"] == [13, 19, 21, 25, 49]
        month = _case(result, region, "month", "normal")["trials"]
        assert month[47]["status"] == "difference"
        assert month[49]["status"] == "mask" and month[49]["raw"] == 0
        repaired = _case(result, region, "month", "mask_fault")["trials"][49]
        assert repaired["ok"] and repaired["extra"] == repaired["leaked"] == 0
        assert repaired["raw"] == 1 and not repaired["admit"]


def test_snapshot_and_cli_reject_drift_without_rewriting_it(report, tmp_path):
    payload = json.dumps(report, sort_keys=True, separators=(",", ":"))
    expected = f"window.FIELD_TRIALS = {payload};\n".encode()
    assert (ROOT / "web/field-trials-data.js").read_bytes() == expected

    script = tmp_path / "scripts/study_field_trials.py"
    target = tmp_path / "web/field-trials-data.js"
    script.parent.mkdir()
    target.parent.mkdir()
    shutil.copyfile(ROOT / "scripts/study_field_trials.py", script)

    def run(*args, check=True):
        return subprocess.run(
            [sys.executable, "-B", str(script), *args],
            cwd=tmp_path,
            capture_output=True,
            check=check,
        )

    assert json.loads(run().stdout) == report["summary"]
    assert json.loads(run("--json").stdout) == report
    assert run("--check", check=False).returncode != 0
    assert not target.exists()
    run("--write-snapshot")
    assert target.read_bytes() == expected
    run("--check")
    changed = expected.replace(b'"leaked":12', b'"leaked":11', 1)
    assert changed != expected
    target.write_bytes(changed)
    assert run("--check", check=False).returncode != 0
    assert target.read_bytes() == changed
    with target.open("rb") as previous:
        run("--write-snapshot")
        assert previous.read() == changed
    assert target.read_bytes() == expected
