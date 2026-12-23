"""Independent case labels, provenance, scope controls and snapshot replay."""

import json
import shutil
import sqlite3
import subprocess
import sys
from contextlib import closing
from itertools import product
from pathlib import Path

import pytest

from accessrisk import case_pairing as cp
from accessrisk import enterprise_catalog, governance

ROOT = Path(__file__).resolve().parents[1]
EXPECTED = {
    "unique": ("same", 1, "correct"),
    "collision": ("same", 2, "missed"),
    "empty": ("same", 0, "missed"),
    "invalid": ("same", 0, "missed"),
    "stale": ("split", 1, "wrong"),
    "stale_equal": ("split", 1, "wrong_equal"),
    "unmatched": ("split", 0, "missed"),
    "other_region": ("same", 1, "correct"),
    "synced": ("same", 1, "correct"),
    "expired": ("same", None, "held"),
    "reassigned": ("same", None, "held"),
    "unlinked": ("same", None, "held"),
    "conflict": ("same", None, "held"),
    "cross_region": ("same", None, "held"),
}
TARGETS = {
    "东": (101, 11, "ready", "A"),
    "南": (201, 21, "shipped", "B"),
    "西": (301, 31, "delivered", "A"),
    "北": (401, 41, "pending", "B"),
}


@pytest.fixture(scope="module")
def report():
    return cp.study()


def test_only_grouped_fixed_labels_and_counts_are_published(report):
    cases = [
        {
            "id": case,
            "n": 4,
            "eligible": a != "held",
            "timing": timing,
            "candidates": n,
            "a": a,
            "b": "held" if a == "held" else "correct",
        }
        for case, (timing, n, a) in EXPECTED.items()
    ]
    expected = {
        "schema": "case-pairing/v1",
        "synthetic": True,
        "regions": 4,
        "columns": {"order": 6, "customer": 4, "delivery": 2},
        "cases": cases,
        "summary": {
            "total": 56,
            "eligible": 36,
            "blocked": 20,
            "a": {
                "returned": 20,
                "correct": 12,
                "wrong": 8,
                "wrong_equal": 4,
                "missed": 16,
                "held": 20,
                "unsafe": 0,
            },
            "b": {
                "returned": 36,
                "correct": 36,
                "wrong": 0,
                "wrong_equal": 0,
                "missed": 0,
                "held": 20,
                "unsafe": 0,
            },
        },
    }
    assert json.dumps(report, sort_keys=True) == json.dumps(expected, sort_keys=True)


@pytest.mark.parametrize("area,case", list(product(TARGETS, EXPECTED)))
def test_each_request_and_two_column_response(monkeypatch, area, case):
    deliver = cp._deliver
    outputs = []

    def record(db, source, params):
        data = deliver(db, source, params)
        outputs.append(data)
        return data

    monkeypatch.setattr(cp, "_deliver", record)
    with closing(sqlite3.connect(":memory:")) as db:
        params = cp._prepare(db, area, case)
        assert not any(path for _, _, path in db.execute("PRAGMA database_list"))
        assert db.execute("PRAGMA query_only").fetchone() == (1,)
        assert db.execute("SELECT count(*) FROM orders").fetchone() == (2,)
        assert len(db.execute("SELECT * FROM order_read").description) == 6
        assert len(db.execute("SELECT * FROM customer_masked").description) == 4
        statements = []
        db.set_trace_callback(statements.append)
        count, a, b = cp._pair(db, params)
    _, candidates, outcome = EXPECTED[case]
    assert count == candidates
    if outcome == "held":
        assert a is b is None and not outputs
        assert not any("customer_masked" in sql or "order_read" in sql for sql in statements)
        return

    target = TARGETS[area]
    assert b == target
    assert outputs[-1] == target[2:]
    if outcome == "missed":
        assert a is None and len(outputs) == 1
    else:
        assert len(outputs) == 2 and outputs[0] == a[2:]
        if outcome == "correct":
            assert a == target
        else:
            order, customer, state, tier = target
            assert a[:3] == (order, customer + 1, state)
            assert (a.tier == tier) is (outcome == "wrong_equal")


def test_masks_distinguish_invalid_inputs_and_local_from_nonlocal_collisions():
    for case in ("empty", "invalid", "collision", "other_region"):
        with closing(sqlite3.connect(":memory:")) as db:
            cp._prepare(db, "东", case)
            first, second = db.execute("""
                SELECT c.phone, v.phone, v.region
                FROM customer c JOIN customer_masked v USING (customer_id)
                WHERE c.customer_id IN (11, 12) ORDER BY c.customer_id
            """).fetchall()
            saved = db.execute("SELECT phone FROM order_read").fetchone()[0]
        assert saved == first[1]
        if case == "empty":
            assert first[0] is saved is None
        elif case == "invalid":
            assert not first[0].isdigit() and saved is None
        else:
            assert first[0] != second[0]
            assert first[1] == second[1] == "****" + first[0][-4:]
            assert (first[2] == second[2]) is (case == "collision")


def test_real_catalog_views_and_controlled_time_difference():
    def read(db):
        return dict(
            db.execute(
                """SELECT name,sql FROM sqlite_schema
                WHERE name IN ('order_masked','customer_masked','order_detail')"""
            )
        )

    with enterprise_catalog.demo_database() as db:
        views = read(db)
    snapshots = {}
    for case in ("stale", "stale_equal", "synced", "unmatched"):
        with closing(sqlite3.connect(":memory:")) as db:
            cp._prepare(db, "东", case)
            assert read(db) == views
            saved = db.execute("SELECT * FROM order_read").fetchone()
            live = db.execute("SELECT * FROM order_masked WHERE order_id = 101").fetchone()
            clients = db.execute("SELECT * FROM customer_masked ORDER BY customer_id").fetchall()
            snapshots[case] = saved, live, clients

    saved, live, clients = snapshots["stale"]
    assert saved != live and saved[:2] + saved[3:] == live[:2] + live[3:]
    assert saved[2] == clients[1][2] and live[2] == clients[0][2]
    assert snapshots["synced"] == (live, live, clients)
    same_tier = clients.copy()
    same_tier[1] = (*same_tier[1][:3], clients[0][3])
    assert clients != same_tier
    assert snapshots["stale_equal"] == (saved, live, same_tier)
    assert snapshots["unmatched"][:2] == (saved, live)
    assert not any(c[2] == saved[2] for c in snapshots["unmatched"][2])


@pytest.mark.parametrize(
    "change",
    [
        "DELETE FROM assignment WHERE ticket=1",
        "INSERT INTO assignment VALUES (1,101,2,'东',0,30)",
        "UPDATE assignment SET region='南' WHERE ticket=1",
        "UPDATE service_ticket SET case_status='closed' WHERE order_id=101",
        "DELETE FROM orders WHERE order_id=101",
        "DELETE FROM customer WHERE customer_id=11",
        "UPDATE customer SET region='南' WHERE customer_id=11",
        "UPDATE orders SET state=NULL WHERE order_id=101",
        "UPDATE customer SET tier=NULL WHERE customer_id=11",
        "INSERT INTO attested VALUES (101,12)",
        "INSERT INTO attested VALUES (101,11)",
        "UPDATE orders SET customer_id=12 WHERE order_id=101",
    ],
)
def test_repeat_gate_after_snapshot_on_missing_or_inconsistent_evidence(change):
    with closing(sqlite3.connect(":memory:")) as db:
        params = cp._prepare(db, "东", "unique")
        assert db.execute("SELECT COUNT(*) FROM order_read").fetchone() == (1,)
        db.execute("PRAGMA query_only=OFF")
        db.execute(change)
        db.execute("PRAGMA query_only=ON")
        assert cp._pair(db, params) == (None, None, None)


def test_boundaries_worker_area_and_ticket_are_all_required():
    with closing(sqlite3.connect(":memory:")) as db:
        query = cp._prepare(db, "南", "unique")
        for change in ({"ticket": 99}, {"worker": 2}, {"region": "北"}, {"day": -1}, {"day": 30}):
            assert cp._pair(db, query | change) == (None, None, None)
        for day in (0, 29):
            assert cp._pair(db, query | {"day": day}) == (1, TARGETS["南"], TARGETS["南"])


def test_wrong_equal_is_not_hidden_by_correct_values_in_b(monkeypatch):
    monkeypatch.setattr(
        cp,
        "_CURRENT",
        """
        FROM orders o JOIN customer c ON c.customer_id = o.customer_id + 1
        WHERE o.order_id = :order AND c.region = :region
    """,
    )
    assert cp._case("stale_equal")["b"] == "wrong_equal"
    assert cp._case("unique")["b"] == "wrong"


def test_broken_gate_cannot_relabel_controls_as_eligible(monkeypatch):
    monkeypatch.setattr(cp, "_GATE", cp._GATE.replace("AND :day < ends", "AND :day <= ends"))
    case = cp._case("expired")
    assert case["eligible"] is False
    assert case["a"] == case["b"] == "unsafe"
    for method in ("a", "b"):
        counts = cp._summary([case], method)
        assert counts["unsafe"] == counts["returned"] == 4
        assert counts["held"] == counts["wrong"] == counts["correct"] == 0


def test_duplicate_delivery_stops_the_study(monkeypatch):
    monkeypatch.setattr(
        cp,
        "_CURRENT",
        """
        FROM orders o JOIN customer c USING (customer_id) WHERE c.region = :region
    """,
    )
    with pytest.raises(ValueError, match="Ambiguous case result"):
        cp._case("unique")


def test_correct_output_without_observed_keys_stops_the_study(monkeypatch):
    monkeypatch.setattr(cp, "_deliver", lambda *_: TARGETS["东"][2:])
    with pytest.raises(ValueError, match="provenance"):
        cp._case("unique")


def test_one_regions_unexpected_result_cannot_be_silently_aggregated(monkeypatch):
    pair = cp._pair

    def drop_one(db, request):
        n, a, b = pair(db, request)
        return n, a, None if request["region"] == "西" else b

    monkeypatch.setattr(cp, "_pair", drop_one)
    with pytest.raises(ValueError, match="Regional differences"):
        cp._case("unique")


def test_wrong_ticket_or_corrupt_values_stop_the_study():
    expected = cp._Record(*TARGETS["东"])
    for change in ({"order": 103}, {"state": "wrong"}, {"tier": "wrong"}):
        with pytest.raises(ValueError, match="Unexpected"):
            cp._score(expected, expected._replace(**change))


@pytest.mark.parametrize("drift", ("role", "asset"))
def test_changed_bundle_or_catalog_requires_review(monkeypatch, drift):
    catalog, company = governance.dataset()
    if drift == "role":
        company["people"]["E102"]["region"] = "west"
    else:
        action = next(a for a in catalog["actions"] if a["id"] == "order_lookup")
        action["fields"][-1] = "order_masked.customer_id"
    monkeypatch.setattr(governance, "dataset", lambda: (catalog, company))
    with pytest.raises(ValueError, match="changed bundle"):
        cp.study()


def test_cli_optimized_replay_and_atomic_snapshot(report, tmp_path):
    saved = (ROOT / "web/case-pairing-data.js").read_bytes()
    payload = json.dumps(report, sort_keys=True, separators=(",", ":"))
    assert saved == f"window.CASE_PAIRING = {payload};\n".encode()
    script = tmp_path / "scripts/study_case_pairing.py"
    target = tmp_path / "web/case-pairing-data.js"
    script.parent.mkdir()
    target.parent.mkdir()
    shutil.copyfile(ROOT / "scripts/study_case_pairing.py", script)

    def run(*args, check=True):
        return subprocess.run(
            [sys.executable, "-B", "-O", str(script), *args],
            cwd=tmp_path,
            check=check,
            capture_output=True,
        )

    assert json.loads(run().stdout) == report["summary"]
    assert json.loads(run("--json").stdout) == report
    assert run("--check", check=False).returncode != 0
    assert run("--check", "--write-snapshot", check=False).returncode != 0
    assert not target.exists()
    run("--write-snapshot")
    run("--check")
    assert target.read_bytes() == saved
    altered = saved.replace(b'"wrong_equal":4', b'"wrong_equal":0')
    assert saved != altered
    target.write_bytes(altered)
    assert run("--check", check=False).returncode != 0
    with target.open("rb") as previous:
        run("--write-snapshot")
        assert previous.read() == altered
    assert target.read_bytes() == saved
