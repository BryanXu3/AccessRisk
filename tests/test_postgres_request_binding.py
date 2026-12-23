from copy import deepcopy

import pytest
from test_postgres_audit import REQUEST, START, SUBJECT, case, log_record

from accessrisk.postgres_audit import NORMALIZED_ASSET, ingest, reconcile
from accessrisk.v3_alignment import build_report, snapshot_view

SECOND_REQUEST = "1" * 32
SECOND_SUBJECT = "user:6f3ac3d8-f60c-43a7-aef0-d172dce6c564"
SESSION = "68e77800.72"
SOURCE = "v3_fixture"


def native_line(line, *, request=REQUEST, session=SESSION, at=100):
    return log_record(line=line, request=request, session=session).replace(
        b"20.100 UTC", f"20.{at:03d} UTC".encode(), 1
    )


@pytest.fixture
def shared_connection(tmp_path, monkeypatch):
    monkeypatch.setattr("accessrisk.postgres_audit.now_ms", lambda: START + 500)
    database, log = tmp_path / "db.sqlite", tmp_path / "shared.csv"
    log.write_bytes(native_line(1) + native_line(2, request=SECOND_REQUEST))
    assert ingest(database, [log])["added"] == 2
    first = case()
    second = case()
    second.update(id="second", request_id=SECOND_REQUEST, subject=SECOND_SUBJECT)
    second["receipt"].update(request_id=SECOND_REQUEST, subject=SECOND_SUBJECT)
    second["privilege"].update(request_id=SECOND_REQUEST)
    for line, item in enumerate((first, second), start=1):
        item["audit_binding"] = {"source": SOURCE, "pid": 114, "session": SESSION, "line": line}
    return database, first, second


def test_same_session_and_millisecond_are_distinguished_by_request_and_locator(shared_connection):
    database, first, second = shared_connection
    results = [reconcile(database, item, require_audit_binding=True) for item in (first, second)]
    assert [item["db_outcome"] for item in results] == ["read", "read"]
    assert [item["audit_ref"] for item in results] == [
        f"postgres:{SOURCE}:{SESSION}:1",
        f"postgres:{SOURCE}:{SESSION}:2",
    ]
    assert [item["subject"] for item in results] == [SUBJECT, SECOND_SUBJECT]
    assert {item["details"]["request_binding_status"] for item in results} == {"verified_locator"}


@pytest.mark.parametrize(
    ("field", "value", "status"),
    [
        ("audit_binding", None, "binding_mismatch"),
        ("audit_binding.line", 2, "binding_mismatch"),
        ("audit_binding.source", "other", "binding_mismatch"),
        ("receipt.session", "68e77800.73", "connection_mismatch"),
        ("receipt.pid", 115, "connection_mismatch"),
        ("receipt.pid", True, "receipt_mismatch"),
        ("receipt.subject", SECOND_SUBJECT, "receipt_mismatch"),
        ("receipt.finished_ms", START + 99, "audit_outside_request"),
        ("started_ms", START + 101, "audit_outside_request"),
        ("receipt.sqlstate", "42501", "outcome_mismatch"),
        ("receipt", None, "missing_receipt"),
    ],
)
def test_one_changed_binding_signal_abstains_without_affecting_neighbor(
    shared_connection, field, value, status
):
    database, first, second = shared_connection
    assert reconcile(database, first, require_audit_binding=True)["db_outcome"] == "read"
    section, _, key = field.partition(".")
    if key:
        first[section][key] = value
    else:
        first[section] = value
    result = reconcile(database, first, require_audit_binding=True)
    assert result["db_outcome"] == "unknown"
    assert result["details"]["request_binding_status"] == status
    if status not in ("outcome_mismatch", "missing_receipt"):
        assert result["audit_ref"] is None
    assert reconcile(database, second, require_audit_binding=True)["db_outcome"] == "read"


def test_required_binding_is_opt_in_and_cannot_be_missing_in_strict_mode(shared_connection):
    database, first, _ = shared_connection
    first.pop("audit_binding")
    legacy = reconcile(database, first)
    assert legacy["db_outcome"] == "read"
    assert legacy["details"]["request_binding_status"] == "verified_marker"
    strict = reconcile(database, first, require_audit_binding=True)
    assert strict["db_outcome"] == "unknown"
    assert strict["audit_ref"] is None
    assert strict["details"]["request_binding_status"] == "missing_binding"


@pytest.mark.parametrize(
    ("session", "at"), [(SESSION, 10), (SESSION, 200), ("68e77800.73", 100), (SESSION, 100)]
)
def test_marker_reuse_is_not_disambiguated_by_receipt_or_locator(
    tmp_path, shared_connection, session, at
):
    database, first, second = shared_connection
    rotated = tmp_path / "rotated.csv"
    rotated.write_bytes(native_line(1))
    assert ingest(database, [rotated])["added"] == 0
    assert reconcile(database, first, require_audit_binding=True)["db_outcome"] == "read"
    competing = tmp_path / "competing.csv"
    competing.write_bytes(native_line(3, session=session, at=at))
    assert ingest(database, [competing], source="other")["added"] == 1
    assert reconcile(database, first, require_audit_binding=True)["db_outcome"] == "read"
    assert ingest(database, [competing])["added"] == 1
    result = reconcile(database, first, require_audit_binding=True)
    assert result["db_outcome"] == "unknown"
    assert result["audit_ref"] is None
    assert result["details"]["request_binding_status"] == "duplicate_audit"
    assert reconcile(database, second, require_audit_binding=True)["db_outcome"] == "read"


def test_missing_native_audit_cannot_be_replaced_with_receipt_and_probe(shared_connection):
    database, first, _ = shared_connection
    assert reconcile(database, first, require_audit_binding=True)["db_outcome"] == "read"
    missing = reconcile(database, first, source="other", require_audit_binding=True)
    assert missing["db_outcome"] == "unknown"
    assert missing["details"]["request_binding_status"] == "missing_audit"
    assert missing["audit_ref"] is None
    assert missing["receipt_ref"] and missing["privilege_ref"]


def test_alignment_abstains_when_a_normalized_outcome_conflicts_with_its_binding(shared_connection):
    database, first, second = shared_connection
    tenant = "trial"
    iam = {
        "tenant": tenant,
        "bindings": {SUBJECT: [NORMALIZED_ASSET], SECOND_SUBJECT: [NORMALIZED_ASSET]},
        "initial_known_ms": START + 500,
        "recovered_known_ms": START + 600,
        "snapshot_ms": START + 110,
        "edges": [],
        "coverage": [
            {
                "id": f"coverage-{source}",
                "tenant": tenant,
                "source": source,
                "seen_ms": START + 120,
                "through_ms": START + 110,
            }
            for source in ("membership", "assigned", "permits")
        ],
    }
    cases = [reconcile(database, item, require_audit_binding=True) for item in (first, second)]
    labels = {entry["id"]: True for entry in cases}
    baseline = build_report({"cases": cases}, iam, labels)
    assert baseline["summary"]["drift"] == 2

    first["audit_binding"]["line"] = 2
    wrong_line = reconcile(database, first, require_audit_binding=True)
    report = build_report({"cases": [wrong_line, cases[1]]}, iam, labels)
    assert report["summary"]["drift"] == report["summary"]["unknown"] == 1
    revision = snapshot_view(report, tenant, first["id"])["revisions"][-1]
    assert revision["request_binding_status"] == "binding_mismatch"
    assert all(ref["kind"] != "audit" for ref in revision["refs"])

    # Contradictory normalized fields must not be accepted as a business read.
    compromised = deepcopy(cases)
    compromised[0]["details"]["request_binding_status"] = "connection_mismatch"
    report = build_report({"cases": compromised}, iam, labels)
    assert report["summary"]["drift"] == report["summary"]["unknown"] == 1
    revision = snapshot_view(report, tenant, first["id"])["revisions"][-1]
    assert revision["db_outcome"] == "unknown"
    assert revision["request_binding_status"] == "connection_mismatch"
    comparison = {row["id"]: row for row in report["comparison"]["per_case"]}
    assert comparison[first["id"]]["behavior"] == "unknown"
    assert comparison[first["id"]]["event_time"] == "unknown"
    assert comparison[second["id"]]["event_time"] == "alert"
