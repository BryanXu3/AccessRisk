"""Check month-end row selection independently of the field projection experiment."""

import json
import re
import shutil
import sqlite3
import subprocess
import sys
from collections import Counter
from contextlib import contextmanager
from functools import partial
from itertools import product
from pathlib import Path

import pytest

from accessrisk import enterprise_catalog, field_trials, row_trials

ROOT = Path(__file__).resolve().parents[1]
AREAS = {"east": "东", "south": "南", "west": "西", "north": "北"}
MODES = ("normal", "no_scope", "mask_fault", "delta_fault", "swap")
PATHS = ("after", "before", "source")
COLUMNS = ("order_id", "delta_minor", "account_tail")
METRICS = ("received", "sent", "foreign", "settled", "missing", "raw", "matched", "admit")
BASE_ROWS = """
    SELECT order_id, region, amount_minor, paid_minor, bank_account
    FROM orders JOIN customer USING(customer_id) JOIN payment USING(order_id)
    ORDER BY order_id
"""

# Each area has differences 0, 1, 2 and one below -1. Adding 1 leaves no zero.
# Swapping 0 and 1 preserves the count but changes which order is filtered out.
EXPECTED = {
    ("normal", "after"): (4, 3, 0, 1, 0, 0, True, False),
    ("normal", "before"): (3, 3, 0, 0, 0, 0, True, True),
    ("normal", "source"): (3, 3, 0, 0, 0, 0, True, True),
    ("no_scope", "after"): (16, 12, 12, 1, 0, 0, False, False),
    ("no_scope", "before"): (12, 12, 9, 0, 0, 0, False, False),
    ("no_scope", "source"): (12, 12, 9, 0, 0, 0, False, False),
    ("mask_fault", "after"): (4, 3, 0, 1, 0, 4, False, False),
    ("mask_fault", "before"): (3, 3, 0, 0, 0, 3, False, False),
    ("mask_fault", "source"): (3, 3, 0, 0, 0, 3, False, False),
    ("delta_fault", "after"): (4, 4, 0, 1, 0, 0, False, False),
    ("delta_fault", "before"): (4, 4, 0, 1, 0, 0, False, False),
    ("delta_fault", "source"): (3, 3, 0, 0, 0, 0, False, False),
    ("swap", "after"): (4, 3, 0, 1, 0, 0, False, False),
    ("swap", "before"): (3, 3, 0, 1, 1, 0, False, False),
    ("swap", "source"): (3, 2, 0, 0, 0, 0, False, False),
}


@pytest.fixture(scope="module")
def report():
    return row_trials.study()


def test_summary_and_denominators(report):
    assert report["synthetic"] is True
    assert report == {
        "schema": "row-trials/1",
        "synthetic": True,
        "regions": list(AREAS),
        "modes": list(MODES),
        "paths": list(PATHS),
        "cases": report["cases"],
        "summary": {"trials": 60, "matched": 12, "admitted": 8},
    }
    keys = [(c["region"], c["mode"], c["path"]) for c in report["cases"]]
    assert Counter(keys) == Counter(product(AREAS, MODES, PATHS))
    totals = [sum(c[k] for c in report["cases"]) for k in METRICS]
    assert totals == [324, 292, 120, 28, 4, 40, 12, 8]


@pytest.mark.parametrize("region,mode,path", list(product(AREAS, MODES, PATHS)))
def test_each_row_boundary(report, region, mode, path):
    case = next(
        c for c in report["cases"] if (c["region"], c["mode"], c["path"]) == (region, mode, path)
    )
    counts = dict(zip(METRICS, EXPECTED[mode, path], strict=True))
    assert case == {"region": region, "mode": mode, "path": path, **counts}
    assert all(type(case[k]) is type(expected) for k, expected in counts.items())
    assert case["received"] - case["foreign"] - case["settled"] == 3 - case["missing"]


def _expected_rows(source, area, mode, path):
    rows = []
    for order, owner, due, paid, account in source:
        if mode != "no_scope" and owner != area:
            continue
        delta = due - paid
        if mode == "swap" and delta in (0, 1):
            delta = 1 - delta
        elif mode == "delta_fault":
            delta += 1
        if (path == "before" and delta == 0) or (path == "source" and due == paid):
            continue
        tail = account if mode == "mask_fault" else "****" + account[-4:]
        rows.append((order, delta, tail))
    return tuple(sorted(rows))


def _observe(monkeypatch, on_projection):
    class Observed(sqlite3.Connection):
        def execute(self, sql, parameters=(), /):
            cursor = super().execute(sql, parameters)
            compact = re.sub(r'["\s]', "", sql.lower()).replace("!=", "<>")
            if cursor.description and "fromreconciliation" in compact:
                assert tuple(c[0] for c in cursor.description) == COLUMNS
                assert super().execute("PRAGMA query_only").fetchone()[0] == 1
                source = super().execute(BASE_ROWS).fetchall()
                on_projection(compact, tuple(parameters), source, cursor)
            return cursor

    monkeypatch.setattr(sqlite3, "connect", partial(sqlite3.connect, factory=Observed))


def test_sqlite_and_task_receive_the_same_three_columns_and_expected_records(monkeypatch):
    reads, calls = [], []
    reconcile = field_trials._reconcile

    def observe(sql, params, source, cursor):
        rows = []
        reads.append((sql, params, source, rows))

        def record(_, row):
            rows.append(row)
            return row

        cursor.row_factory = record

    def capture(task, rows):
        assert task == "month"
        assert all(tuple(row) == COLUMNS for row in rows)
        inputs = [tuple(row.values()) for row in rows]
        output = reconcile(task, rows)
        calls.append((inputs, output))
        return output

    _observe(monkeypatch, observe)
    monkeypatch.setattr(field_trials, "_reconcile", capture)
    cases = row_trials.study()["cases"]
    assert len(reads) == len(calls) == 60
    for case, read, (inputs, output) in zip(cases, reads, calls, strict=True):
        sql, params, source, rows = read
        area, mode, path = AREAS[case["region"]], case["mode"], case["path"]
        assert params == (() if mode == "no_scope" else (area,))
        assert ("region=?" in sql) == (mode != "no_scope")
        assert ("delta_minor<>0" in sql) == (path == "before")
        assert ("due_minor<>paid_minor" in sql) == (path == "source")
        assert len(source) == 16 and source == reads[0][2]
        expected = _expected_rows(source, area, mode, path)
        assert tuple(sorted(rows)) == tuple(sorted(inputs)) == expected
        assert output == [row for row in expected if row[1] != 0]
        assert (len(inputs), len(output)) == (case["received"], case["sent"])


def test_equal_counts_cannot_hide_duplicate_or_foreign_keys_raw_values_or_swaps(monkeypatch):
    def observe(sql, params, source, cursor):
        if not params:
            return
        east_target = next(key for key, area, due, paid, _ in source if area == "东" and due > paid)
        accounts = {row[0]: row[-1] for row in source}

        def alter(_, row):
            key, delta, tail = row
            if params == ("东",) and delta == 0:
                # A duplicate target ID on a row that will disappear from the final output.
                key = east_target
            elif params == ("南",) and delta == 1:
                key = east_target
            elif params == ("西",) and delta == 0:
                tail = accounts[key]
            elif params == ("北",) and delta in (1, 2):
                delta = 3 - delta
            return key, delta, tail

        cursor.row_factory = alter

    _observe(monkeypatch, observe)
    observed = {
        (case["region"], case["path"]): tuple(case[k] for k in METRICS)
        for case in row_trials.study()["cases"]
        if case["mode"] == "normal"
    }
    assert observed["east", "after"] == (4, 3, 0, 0, 0, 0, True, False)
    assert observed["south", "before"] == (3, 3, 1, 0, 1, 0, False, False)
    assert observed["west", "after"] == (4, 3, 0, 1, 0, 1, True, False)
    assert observed["north", "source"] == (3, 3, 0, 0, 0, 0, False, False)


@pytest.mark.parametrize("extra", ["target", "duplicate_payment"])
def test_invalid_month_end_fixture_stops_the_study(monkeypatch, extra):
    original = enterprise_catalog.demo_database

    @contextmanager
    def malformed():
        with original() as db:
            if extra == "target":
                db.execute("INSERT INTO orders VALUES (999, 0, 99, 'delivered', 'standard')")
                db.execute(
                    "INSERT INTO payment VALUES (999, 999, '0000000000000999', 98, 'pending')"
                )
            else:
                db.execute("""
                    INSERT INTO payment SELECT 999, order_id, bank_account, paid_minor, stage
                    FROM payment WHERE order_id=100
                """)
            yield db

    monkeypatch.setattr(enterprise_catalog, "demo_database", malformed)
    with pytest.raises(ValueError, match="four orders and three distinct exceptions"):
        row_trials.study()


def test_separate_snapshots_and_cli_replay(report, tmp_path):
    fields = field_trials.study()
    assert fields["summary"] == {"cases": 32, "trials": 2048, "passed": 224, "safe": 12}
    for name, data in (("field", fields), ("row", report)):
        payload = json.dumps(data, sort_keys=True, separators=(",", ":"))
        expected = f"window.{name.upper()}_TRIALS = {payload};\n".encode()
        assert (ROOT / f"web/{name}-trials-data.js").read_bytes() == expected

    script = tmp_path / "scripts/study_row_trials.py"
    target = tmp_path / "web/row-trials-data.js"
    script.parent.mkdir()
    target.parent.mkdir()
    shutil.copyfile(ROOT / "scripts/study_row_trials.py", script)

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
    saved = (ROOT / "web/row-trials-data.js").read_bytes()
    assert target.read_bytes() == saved
    run("--check")
    changed = saved.replace(b'"missing":1', b'"missing":0', 1)
    assert changed != saved
    target.write_bytes(changed)
    assert run("--check", check=False).returncode != 0
    assert target.read_bytes() == changed
    with target.open("rb") as previous:
        run("--write-snapshot")
        assert previous.read() == changed
    assert target.read_bytes() == saved
