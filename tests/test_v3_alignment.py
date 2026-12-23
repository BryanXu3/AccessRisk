import copy

import pytest

from accessrisk.v3_alignment import build_report, snapshot_view

TENANT = "trial"
SUBJECT = "user:analyst"
ASSET = "asset:finance"


def case(key, event, outcome, permission):
    return {
        "id": key,
        "subject": SUBJECT,
        "asset": ASSET,
        "request_id": "request:" + key,
        "db_role": "reader",
        "occurred_ms": event,
        "seen_ms": 180,
        "db_outcome": outcome,
        "db_permission": permission,
        "audit_ref": "audit:" + key,
        "receipt_ref": "receipt:" + key if outcome != "unknown" else None,
        "privilege_ref": "acl:" + key,
        "details": {
            "privilege_observed_ms": event - 1,
            "receipt_finished_ms": event + 1,
        },
    }


def edge(key, source, origin, destination, event, seen, operation="add"):
    return {
        "id": key,
        "tenant": TENANT,
        "source": source,
        "src": origin,
        "dst": destination,
        "event_ms": event,
        "seen_ms": seen,
        "operation": operation,
    }


@pytest.fixture
def alignment():
    postgres = {
        "cases": [
            case("baseline1", 30, "read", "allowed"),
            case("baseline2", 40, "read", "allowed"),
            case("baseline3", 45, "read", "allowed"),
            case("drift", 80, "read", "allowed"),
            case("deny", 84, "denied", "denied"),
            case("missing", 88, "unknown", "allowed"),
            case("aligned", 150, "read", "allowed"),
        ]
    }
    iam = {
        "tenant": TENANT,
        "bindings": {SUBJECT: [ASSET]},
        "initial_known_ms": 200,
        "recovered_known_ms": 300,
        "snapshot_ms": 210,
        "clock_uncertainty_ms": 5,
        "edges": [
            edge("join", "membership", SUBJECT, "group:finance", 10, 18),
            edge("role", "assigned", "group:finance", "role:r", 10, 18),
            edge("permits", "permits", "role:r", ASSET, 12, 18),
            edge("withdrawal", "membership", SUBJECT, "group:finance", 70, 250, "remove"),
            edge("rejoin", "membership", SUBJECT, "group:finance", 100, 250),
        ],
        "coverage": [
            {
                "id": f"{source}-{seen}",
                "tenant": TENANT,
                "source": source,
                "seen_ms": seen,
                "through_ms": through,
            }
            for source in ("membership", "assigned", "permits")
            for seen, through in [(60, 55), (270, 220)]
        ],
        "native_refs": [{"edge_id": "withdrawal", "native_event_id": "source-native-remove"}],
    }
    labels = {
        entry["id"]: entry["id"] == "drift"
        for entry in postgres["cases"]
        if entry["id"] != "missing"
    }
    return postgres, iam, labels


def test_recomputes_one_native_shape_without_counting_missing_as_a_denial(alignment):
    report = build_report(*alignment)
    assert report["summary"] == {"cases": 7, "allowed": 4, "denied": 1, "drift": 1, "unknown": 1}
    case_ = snapshot_view(report, TENANT, "drift")
    before, after = case_["revisions"]
    assert before["classification"] == "alignment_unknown"
    assert after["classification"] == "permission_drift"
    assert "source-native-remove" in next(
        ref["detail"] for ref in after["refs"] if ref["kind"] == "withdrawal"
    )
    assert next(ref["event_ms"] for ref in after["refs"] if ref["kind"] == "privilege_probe") == 79
    assert next(ref["event_ms"] for ref in after["refs"] if ref["kind"] == "request_receipt") == 81
    assert [row["false_negatives"] for row in report["comparison"]["rows"]] == [1, 1, 0]
    assert not snapshot_view(report, "other")["available"]
    with pytest.raises(KeyError):
        snapshot_view(report, "other", "drift")
    after["reason"] = "tampered"
    with pytest.raises(ValueError, match="digest"):
        snapshot_view(report, TENANT, "drift")


def test_clock_guard_and_duplicate_evidence_are_fail_closed(alignment):
    postgres, iam, labels = alignment
    near = copy.deepcopy(postgres)
    near["cases"][3]["occurred_ms"] = 73
    report = build_report(near, iam, labels)
    assert snapshot_view(report, TENANT, "drift")["classification"] == "alignment_unknown"
    near["cases"][4]["audit_ref"] = near["cases"][3]["audit_ref"]
    with pytest.raises(ValueError, match="one scoped request"):
        build_report(near, iam, labels)
    postgres["cases"][3]["subject"] = "user:foreign"
    with pytest.raises(ValueError, match="bound tenant"):
        build_report(postgres, iam, labels)


def test_path_scope_is_opt_in_and_bound_to_revision_digest(alignment):
    pg, iam, labels = alignment
    default = build_report(*alignment)
    assert default == build_report(*alignment, clock_scope="tenant")
    with pytest.raises(ValueError, match="Clock scope"):
        build_report(*alignment, clock_scope="typo")
    assert "clock_scope" not in default
    iam["edges"].append(edge("other", "membership", "user:other", "group:finance", 79, 260))
    original = build_report(pg, iam, labels)
    candidate = build_report(pg, iam, labels, clock_scope="path")
    assert candidate["clock_scope"] == "path"
    assert snapshot_view(original, TENANT, "drift")["classification"] == "alignment_unknown"
    case_ = snapshot_view(candidate, TENANT, "drift")
    assert case_["classification"] == "permission_drift"
    early, late = case_["revisions"]
    assert early["clock_scope"]["nearby"] == 0
    assert late["clock_scope"] == {
        "mode": "path",
        "nearby": 1,
        "relevant": 0,
        "uncertainty_ms": 5,
        "covered_through_band": True,
    }
    assert snapshot_view(candidate, TENANT, "deny")["classification"] == "blocked_access"
    assert snapshot_view(candidate, TENANT, "missing")["classification"] == "alignment_unknown"
    late["clock_scope"]["nearby"] = 0
    with pytest.raises(ValueError, match="digest"):
        snapshot_view(candidate, TENANT, "drift")


@pytest.mark.parametrize(
    "through,classification",
    [(80, "alignment_unknown"), (84, "alignment_unknown"), (85, "permission_drift")],
)
def test_path_scope_does_not_clear_a_clock_hold_before_window_is_covered(
    alignment, through, classification
):
    pg, iam, labels = alignment
    iam["edges"].append(edge("other", "membership", "user:other", "group:finance", 79, 260))
    for row in iam["coverage"]:
        if row["source"] == "assigned" and row["seen_ms"] == 270:
            row["through_ms"] = through
    report = build_report(pg, iam, labels, clock_scope="path")
    late = snapshot_view(report, TENANT, "drift")["revisions"][-1]
    assert late["clock_scope"]["relevant"] == 0
    assert late["clock_scope"]["covered_through_band"] == (through >= 85)
    assert late["classification"] == classification
