import json
import sqlite3
from contextlib import closing

import pytest

from accessrisk import enterprise_catalog as catalog
from accessrisk.enterprise_catalog import build_catalog, demo_database, inspect_catalog, trace_field
from scripts.inspect_enterprise_catalog import verify


def index(rows):
    return {r["id"]: r for r in rows}


@pytest.fixture
def metadata():
    return json.loads(catalog.METADATA.read_text())


def test_full_fixture_is_deterministic_json_metadata_only():
    first = build_catalog()
    verify(first)
    data = json.dumps(first, ensure_ascii=False)
    assert json.loads(data) == build_catalog()
    assert not any(
        raw in data for raw in ("example.invalid", "00000000003", "****0003", "archived")
    )
    assert first["scan"]["observed_edges"] == len(first["lineage"]) == 41
    fields = index(first["fields"])
    assert len(fields) == 63
    assert all(f["level"] in range(5) for f in fields.values())
    for edge in first["lineage"]:
        assert edge["src"] in fields[edge["dst"]]["upstream"]
        assert edge["dst"] in fields[edge["src"]]["downstream"]
    for action in first["actions"]:
        assert action["fields"]
        assert all(action["id"] in fields[f]["actions"] for f in action["fields"])


def test_all_action_projections_and_classification():
    data = build_catalog()
    actions = index(data["actions"])
    expected = {
        "order_lookup": ("view", "masked", 3),
        "phone_plain": ("view", "plain", 4),
        "order_export": ("export", "plain", 4),
        "order_summary": ("view", "aggregate", 3),
        "cash_reconcile": ("view", "plain", 3),
        "pay_submit": ("submit", "plain", 4),
        "pay_approve": ("approve", "plain", 4),
        "contact_masked": ("view", "masked", 3),
        "contact_export": ("export", "plain", 4),
        "audit_view": ("view", "plain", 3),
        "legacy_export": ("export", "unknown", 4),
    }
    assert {k: (a["operation"], a["exposure"], a["level"]) for k, a in actions.items()} == expected
    assert "service_ticket.note" not in actions["order_lookup"]["fields"]
    assert "customer.email" not in actions["phone_plain"]["fields"]
    assert "legacy_report.old_memo" in actions["legacy_export"]["fields"]
    fields = index(data["fields"])
    assert fields["legacy_report.old_memo"]["level"] == 0
    assert fields["reconciliation.account_tail"]["protection"] == "masked"
    assert set(fields["reconciliation.delta_minor"]["upstream"]) == {
        "payment.paid_minor",
        "fact_orders.amount_minor",
    }


def test_trace_keeps_direct_use_distinct_from_possible_derivatives():
    data = build_catalog()
    assert index(data["fields"])["customer.phone"]["actions"] == ["phone_plain"]
    assert trace_field(data, "order_export_file.phone")["upstream"] == [
        "fact_orders.phone",
        "order_detail.phone",
        "customer.phone",
    ]
    trace = trace_field(data, "customer.phone")
    assert len(trace["actions"]) == 6
    assert "order_summary" not in trace["actions"]
    assert trace["incomplete"] == ["legacy_report.phone_hint"]
    with pytest.raises(KeyError):
        trace_field(data, "not_registered")


def test_mask_values_verified_without_trusting_the_declared_transform(metadata):
    with demo_database() as con:
        assert (
            con.execute("SELECT count(*) FROM customer_masked WHERE phone IS NULL").fetchone()[0]
            == 3
        )
        con.executescript("""
            DROP VIEW customer_masked;
            CREATE VIEW customer_masked AS SELECT customer_id, region, phone, tier FROM customer;
        """)
        result = inspect_catalog(con, metadata)
    field = index(result["fields"])["customer_masked.phone"]
    assert "unverified" in field["issues"] and field["level"] == 4
    assert field["protection"] == "unknown"
    assert not index(result["actions"])["contact_masked"]["complete"]
    assert index(result["actions"])["order_lookup"]["complete"]


def test_no_downgrade_on_empty_fixture_or_even_correct_but_unapproved_mask(metadata):
    with demo_database() as con:
        con.executescript("""
            DROP VIEW legacy_report;
            CREATE VIEW legacy_report AS SELECT order_id,
            CASE WHEN length(phone) BETWEEN 8 AND 19 AND phone NOT GLOB '*[^0-9]*'
            THEN '****'||substr(phone,-4) END AS phone_hint FROM fact_orders;
        """)
        field = index(inspect_catalog(con, metadata)["fields"])["legacy_report.phone_hint"]
        assert field["issues"] == ["mask_unapproved"] and field["level"] == 4
        con.execute("DELETE FROM customer")
        empty = index(inspect_catalog(con, metadata)["fields"])
        assert empty["customer_masked.phone"]["level"] == 4
        assert not empty["customer_masked.phone"]["complete"]


def test_schema_drift_new_missing_and_wrong_typed_columns(metadata):
    with demo_database() as con:
        con.executescript("""
            DROP VIEW order_export_file;
            CREATE VIEW order_export_file AS SELECT order_id,
                CAST(phone AS INTEGER) AS phone, amount_minor, region AS extra FROM fact_orders;
        """)
        data = inspect_catalog(con, metadata)
    fields = index(data["fields"])
    assert "missing_column" in fields["order_export_file.region"]["issues"]
    assert "type_drift" in fields["order_export_file.phone"]["issues"]
    assert "unregistered" in fields["order_export_file.extra"]["issues"]
    export = index(data["actions"])["order_export"]
    assert not export["complete"] and "order_export_file.extra" in export["fields"]


@pytest.mark.parametrize(
    ("sources", "issue"),
    [
        ([], "missing_source"),
        (["unknown.upstream"], "missing_source"),
        (["order_detail.phone", "order_detail.phone"], "conflict"),
        (["order_detail.phone", "order_detail.region"], "conflict"),
        (["order_export_file.phone"], "cycle"),
    ],
)
def test_incomplete_or_cyclic_paths_do_not_silently_become_plain(metadata, sources, issue):
    index(metadata["assets"])["fact_orders"]["fields"]["phone"]["sources"] = sources
    with demo_database() as con:
        data = inspect_catalog(con, metadata)
    assert issue in index(data["fields"])["fact_orders.phone"]["issues"]
    assert not index(data["actions"])["order_export"]["complete"]
    assert index(data["actions"])["order_summary"]["complete"]
    assert "fact_orders.phone" not in trace_field(data, "fact_orders.phone")["downstream"]


def test_wrong_direct_source_rejected_even_when_values_match(metadata):
    # Both source views contain identical phone data, but only one is read by this view.
    index(metadata["assets"])["order_export_file"]["fields"]["phone"]["sources"] = [
        "order_detail.phone"
    ]
    with demo_database() as con:
        data = inspect_catalog(con, metadata)
    assert "unobserved_source" in index(data["fields"])["order_export_file.phone"]["issues"]
    assert not index(data["actions"])["order_export"]["complete"]


def test_missing_projection_and_root_classification_propagate(metadata):
    index(metadata["actions"])["phone_plain"]["columns"].append("absent")
    del index(metadata["assets"])["customer"]["fields"]["phone"]["level"]
    with demo_database() as con:
        data = inspect_catalog(con, metadata)
    actions = index(data["actions"])
    assert "projection_gap" in actions["phone_plain"]["issues"]
    assert not actions["order_lookup"]["complete"]
    assert not actions["order_export"]["complete"]
    assert actions["cash_reconcile"]["complete"]


def test_reject_ambiguous_identifiers_and_persistent_databases(metadata, tmp_path):
    with (
        closing(sqlite3.connect(tmp_path / "empty.sqlite")) as con,
        pytest.raises(ValueError, match="in-memory"),
    ):
        inspect_catalog(con, metadata)
    metadata["actions"].append(metadata["actions"][0])
    with demo_database() as con, pytest.raises(ValueError, match="identifiers"):
        inspect_catalog(con, metadata)
    with pytest.raises(ValueError, match="Duplicate"):
        catalog._unique_keys([("phone", 1), ("phone", 4)])
