"""Regression cases for the base-only computation and the published byte contract."""

import json
import sqlite3
import subprocess
import sys
from collections import Counter
from contextlib import contextmanager

import pytest

from scripts import verify_influence_oracle as oracle


@pytest.fixture(scope="module")
def report():
    return oracle.compute()


def test_recomputation_needs_only_five_read_only_tables(monkeypatch, report):
    fixture = oracle.demo_database
    allowed = {"customer", "orders", "service_ticket", "payment", "audit_event"}
    seen = set()

    def guard(operation, table, _column, _database, view):
        if operation == sqlite3.SQLITE_SELECT:
            return sqlite3.SQLITE_OK
        if operation == sqlite3.SQLITE_READ and table in allowed and view is None:
            seen.add(table)
            return sqlite3.SQLITE_OK
        return sqlite3.SQLITE_DENY

    @contextmanager
    def restricted():
        with fixture() as db:
            db.set_authorizer(guard)
            yield db

    monkeypatch.setattr(oracle, "demo_database", restricted)
    assert oracle.compute() == report
    assert seen == allowed


def test_projection_origins_include_all_parents_and_filter_explicit_columns():
    assets = {
        "payment": {"fields": {"paid": {}, "stage": {}}},
        "orders": {"fields": {"amount": {}}},
        "fact": {"fields": {"due": {"sources": ["orders.amount"]}}},
        "report": {"fields": {"delta": {"sources": ["fact.due", "payment.paid"]}}},
    }
    actions = {
        "cash": {"asset": "report", "columns": "*"},
        "approval": {"asset": "payment", "columns": ["stage"]},
    }
    assert oracle.declared_inputs(assets, actions) == {
        "cash": {"payment.paid", "orders.amount"},
        "approval": {"payment.stage"},
    }
    assets["fact"]["fields"]["due"]["sources"] = ["report.delta"]
    with pytest.raises(ValueError):
        oracle.declared_inputs(assets, actions)


def test_bags_preserve_duplicate_nulls_and_ignore_row_order():
    before = Counter([(None,), (None,), ("",)])
    assert oracle.outcome(before, Counter([("",), (None,), (None,)])) == "unchanged"
    assert oracle.outcome(before, Counter([("",), (None,), ("",)])) == "same"
    assert oracle.outcome(before, Counter([("",), (None,)])) == "count"


def test_model_projects_masked_invalids_and_reconciles_totals():
    metadata = json.loads(oracle.METADATA.read_bytes())
    tables = oracle.read_tables({a["id"]: a for a in metadata["assets"]})
    outputs = oracle.project(tables)
    for key in ("order_lookup", "contact_masked"):
        assert sum(row[2] is None for row in outputs[key].elements()) == 3
    assert sum(row[1] is None for row in outputs["legacy_export"].elements()) == 1
    summary = list(outputs["order_summary"].elements())
    assert len(summary) == 4
    assert all(count == 3 for _, count, _ in summary)
    assert sum(gross for _, _, gross in summary) == sum(r.amount_minor for r in tables["orders"])
    deltas = Counter(row[4] for row in outputs["cash_reconcile"].elements())
    assert deltas == {0: 4, 1: 4, 2: 4}


def test_baseline_distinguishes_observed_change_from_declared_paths(report):
    rows = [r for r in report["rows"] if r["mode"] == "baseline"]
    assert len(rows) == 242
    assert [sum(r[k] for r in rows) for k in ("trials", "count", "same")] == [2420, 144, 436]
    assert Counter((r["path"], bool(r["count"] or r["same"])) for r in rows) == {
        (False, False): 189,
        (False, True): 12,
        (True, False): 1,
        (True, True): 40,
    }
    indexed = {(r["source"], r["action"]): (r["path"], r["count"], r["same"]) for r in rows}
    assert indexed["orders.customer_id", "order_lookup"] == (False, 12, 0)
    assert indexed["orders.customer_id", "order_summary"] == (False, 0, 12)
    assert indexed["orders.order_id", "order_summary"] == (True, 0, 0)
    assert indexed["customer.phone", "legacy_export"] == (True, 0, 12)
    assert indexed["customer.phone", "contact_masked"] == (True, 0, 12)


@pytest.mark.parametrize(
    ("mode", "trials", "changed"),
    [
        ("relink", 12, {"legacy_export", "order_lookup", "order_export"}),
        ("phone_prefix", 9, {"legacy_export", "order_export", "contact_export", "phone_plain"}),
        ("bank_prefix", 12, {"pay_submit", "pay_approve"}),
    ],
)
def test_controls_are_counted_separately(report, mode, trials, changed):
    rows = [r for r in report["rows"] if r["mode"] == mode]
    assert len(rows) == 11
    assert all(r["trials"] == trials and r["count"] == 0 for r in rows)
    assert {r["action"]: r["same"] for r in rows if r["same"]} == {a: trials for a in changed}


def test_published_matrix_matches_reference(report):
    oracle.verify(report, oracle.REPORT.read_bytes())


@pytest.fixture(scope="module")
def encoded(report):
    payload = json.dumps(report, sort_keys=True, ensure_ascii=False, separators=(",", ":"))
    return f"window.ACCESS_INFLUENCE={payload};\n".encode()


@pytest.mark.parametrize(
    ("original", "replacement"),
    [
        (b'"schema":1', b'"schema":true'),
        (b'"synthetic":true', b'"synthetic":1'),
        (b'"path":false', b'"path":0'),
        (b'"trials":12', b'"trials":12.0'),
        (b'"same":0', b'"same":false'),
        (b'"count":0', b'"count":NaN'),
        (b'"same":12', b'"same":11'),
        (b'"path":true', b'"path":false'),
        (b'"schema":1', b'"schema":1,"schema":1'),
        (b'"count":0', b'"count":0,"count":0'),
        (b'"same":0', b'"same":0,"extra":0'),
        (b"window.ACCESS_INFLUENCE=", b"window.OTHER="),
        (b";\n", b";\nwindow.other=true;\n"),
        (b";\n", b"\xff"),
        (b"};\n", b""),
    ],
)
def test_wire_format_rejects_corruption(report, encoded, original, replacement):
    bad = encoded.replace(original, replacement, 1)
    assert bad != encoded
    with pytest.raises(ValueError, match="differs"):
        oracle.verify(report, bad)


def test_wire_format_and_optimized_execution(report, encoded):
    oracle.verify(report, encoded)
    result = subprocess.run(
        [
            sys.executable,
            "-B",
            "-O",
            "-c",
            (
                "import sys\nfrom scripts import verify_influence_oracle as o\n"
                "o.verify(o.compute(), sys.stdin.buffer.read())"
            ),
        ],
        cwd=oracle.ROOT,
        input=encoded.replace(b'"synthetic":true', b'"synthetic":1'),
        capture_output=True,
        check=False,
    )
    assert result.returncode != 0
    assert b"Influence report differs" in result.stderr
