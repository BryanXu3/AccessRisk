import json
import sqlite3
from collections import Counter
from contextlib import closing
from pathlib import Path

import pytest

from accessrisk import catalog_influence as study
from accessrisk.enterprise_catalog import build_catalog, demo_database
from scripts import study_catalog_influence as cli


@pytest.fixture(scope="module")
def report():
    return study.build_influence()


def test_multisets_preserve_full_rows_duplicates_and_nulls():
    rows = [(1, None), (2, "x"), (1, None)]
    before = Counter(rows)
    assert study._difference(before, Counter(reversed(rows))) == "unchanged"
    assert study._difference(before, Counter([(1, None), (2, "x"), (2, "x")])) == "same"
    assert study._difference(before, Counter([(1, "x"), (2, None), (1, None)])) == "same"
    assert study._difference(before, Counter(rows + [(1, None)])) == "count"


def test_minimal_sorted_output_and_separate_totals(report):
    assert report.keys() == {"schema", "synthetic", "rows"}
    assert report["schema"] == 1 and report["synthetic"] is True
    rows = report["rows"]
    keys = [(row["mode"], row["source"], row["action"]) for row in rows]
    assert keys == sorted(set(keys))
    assert len(keys) == 275
    for row in rows:
        assert row.keys() == {"mode", "source", "action", "path", "trials", "count", "same"}
        assert type(row["path"]) is bool
        assert all(type(row[key]) is int and row[key] >= 0 for key in ("count", "same", "trials"))
        assert row["count"] + row["same"] <= row["trials"]
    for mode, expected in {
        "baseline": (242, 2420, 144, 436),
        "relink": (11, 132, 0, 36),
        "phone_prefix": (11, 99, 0, 36),
        "bank_prefix": (11, 132, 0, 24),
    }.items():
        group = [row for row in rows if row["mode"] == mode]
        assert (
            len(group),
            *(sum(r[k] for r in group) for k in ("trials", "count", "same")),
        ) == expected


def test_paths_and_observations_are_independent(report):
    rows = report["rows"]
    baseline = [row for row in rows if row["mode"] == "baseline"]
    matrix = Counter((r["path"], bool(r["same"] or r["count"])) for r in baseline)
    assert matrix == {(True, True): 40, (False, True): 12, (True, False): 1, (False, False): 189}
    values = {
        (r["mode"], r["source"], r["action"]): (r["path"], r["count"], r["same"]) for r in rows
    }
    assert values["baseline", "customer.phone", "phone_plain"] == (True, 0, 12)
    assert values["baseline", "orders.order_id", "order_summary"] == (True, 0, 0)
    assert values["baseline", "orders.customer_id", "order_lookup"] == (False, 12, 0)
    assert values["relink", "orders.customer_id", "order_lookup"] == (False, 0, 12)
    assert values["relink", "orders.customer_id", "order_summary"] == (False, 0, 0)
    assert values["phone_prefix", "customer.phone", "legacy_export"] == (True, 0, 9)
    assert values["phone_prefix", "customer.phone", "order_lookup"] == (True, 0, 0)
    assert values["phone_prefix", "customer.phone", "contact_masked"] == (True, 0, 0)
    assert values["bank_prefix", "payment.bank_account", "cash_reconcile"] == (True, 0, 0)
    assert values["bank_prefix", "payment.bank_account", "pay_approve"] == (True, 0, 12)


def test_real_trials_and_rollback(report):
    catalog = build_catalog()
    with demo_database() as con:
        sources, queries = study._prepare(con, catalog)
        before = study._snapshot(con, sources)
        plan = study._plan(sources, before)
        for mode, source in (
            ("phone_prefix", "customer.phone"),
            ("bank_prefix", "payment.bank_account"),
        ):
            assert all(old[0] == "0" and new == "9" + old[1:] for _, old, new in plan[mode, source])
        counts = Counter()

        def observe(sql):
            counts["select" if sql in queries.values() else sql.split()[0]] += 1

        con.set_trace_callback(observe)
        assert study._measure(con, catalog) == report
        con.set_trace_callback(None)
        assert counts["select"] == (253 + 1) * 11
        for operation in ("SAVEPOINT", "UPDATE", "ROLLBACK", "RELEASE"):
            assert counts[operation] == 253
        assert study._snapshot(con, sources) == before


def test_exception_during_projection_restores_primary_keys(monkeypatch):
    catalog = build_catalog()
    with demo_database() as con:
        sources, _ = study._prepare(con, catalog)
        before = study._snapshot(con, sources)

        def interrupt(*args):
            if (
                study._snapshot(con, sources)["customer.customer_id"]
                != before["customer.customer_id"]
            ):
                raise RuntimeError("projection interrupted")
            return "unchanged"

        monkeypatch.setattr(study, "_difference", interrupt)
        with pytest.raises(RuntimeError, match="projection interrupted"):
            study._measure(con, catalog)
        assert con.in_transaction
        assert study._snapshot(con, sources) == before
        with pytest.raises(sqlite3.OperationalError, match="no such savepoint"):
            con.execute("ROLLBACK TO influence")


def test_refuses_nonfixture_and_invalid_graph_or_projection(tmp_path):
    catalog = build_catalog()
    with (
        closing(sqlite3.connect(tmp_path / "empty.db")) as con,
        pytest.raises(ValueError, match="in-memory"),
    ):
        study._measure(con, catalog)
    with demo_database() as con:
        initial = con.total_changes
        edge = catalog["lineage"].pop()
        with pytest.raises(ValueError, match="graph"):
            study._measure(con, catalog)
        catalog["lineage"].append(edge)
        catalog["actions"][0]["fields"] = ["customer.phone"]
        with pytest.raises(ValueError, match="projection"):
            study._measure(con, catalog)
        assert con.total_changes == initial


@pytest.mark.parametrize(
    "change",
    [
        "DELETE FROM audit_event",
        "UPDATE customer SET phone=NULL",
        "UPDATE orders SET customer_id=99",
        "UPDATE payment SET order_id=order_id+1",
        "UPDATE service_ticket SET order_id=order_id+1000",
        "UPDATE payment SET bank_account='invalid'",
        "UPDATE customer SET region='东' WHERE region='南' AND customer_id=1",
    ],
)
def test_rejects_wrong_counts_or_invalid_controls_before_trials(change):
    with demo_database() as con:
        con.execute(change)
        initial = con.total_changes
        with pytest.raises(ValueError):
            study._measure(con, build_catalog())
        assert con.total_changes == initial


def test_cli_checks_exact_bytes_without_repairing(tmp_path, monkeypatch, report):
    output = tmp_path / "influence-data.js"
    monkeypatch.setattr(cli, "OUTPUT", output)
    monkeypatch.chdir(tmp_path)
    assert cli.main([]) == 0
    assert cli.main(["--check"]) == 1
    assert not output.exists()
    assert cli.main(["--build"]) == 0
    body = json.dumps(report, ensure_ascii=False, sort_keys=True, separators=(",", ":"))
    data = f"window.ACCESS_INFLUENCE={body};\n".encode()
    assert output.read_bytes() == data
    assert cli.main(["--check"]) == 0
    for invalid in (data[:-1], data.replace(b'"count":0', b'"count":1', 1), data + b" "):
        output.write_bytes(invalid)
        assert cli.main(["--check"]) == 1
        assert output.read_bytes() == invalid


def test_failed_publication_keeps_prior_file(tmp_path, monkeypatch):
    output = tmp_path / "influence-data.js"
    output.write_bytes(b"prior")
    monkeypatch.setattr(cli, "OUTPUT", output)

    def reject_replace(path, target):
        assert path.parent == output.parent and target == output
        raise OSError("replace failed")

    monkeypatch.setattr(Path, "replace", reject_replace)
    assert cli.main(["--build"]) == 1
    assert output.read_bytes() == b"prior"
    assert list(tmp_path.iterdir()) == [output]
