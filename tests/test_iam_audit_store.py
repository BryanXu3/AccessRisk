import json

import pytest

from accessrisk.iam_audit_store import AuditStoreError, IamAuditStore
from accessrisk.iam_audit_sync import sync_window
from accessrisk.keycloak_audit import KeycloakAuditError

SUBJECT = "00a395ca-e7da-499b-859e-af370854a161"
CONFIG = {
    "base_url": "http://127.0.0.1:12763",
    "realm": "fixture",
    "realm_id": "realm-fixture",
    "source": "keycloak",
    "start_ms": 1000,
    "baseline": {
        "tenant": "fixture",
        "version": "v1",
        "objects": {
            "role-1": {"owner": "finance", "classification": "restricted", "allowed_subjects": []}
        },
    },
}


def native(uid, when, operation="CREATE", **overrides):
    return {
        "id": uid,
        "time": when,
        "realmId": "realm-fixture",
        "resourceType": "REALM_ROLE_MAPPING",
        "operationType": operation,
        "resourcePath": f"users/{SUBJECT}/role-mappings/realm",
        "authDetails": {"userId": "operator", "ipAddress": "discarded-source-only-value"},
        "representation": json.dumps([{"id": "role-1", "name": "finance-reader"}]),
        **overrides,
    }


def initialize(store):
    store.initialize("fixture", "realm-fixture", "keycloak", 1000)


def test_failed_poll_and_resume_with_overlap(tmp_path, monkeypatch):
    store = IamAuditStore(tmp_path / "audit evidence.sqlite")
    assert store.snapshot() == {"available": False}
    assert not store.path.exists()
    source = [native("native-1", 1010)]

    def pages(*args, **_):
        if args[2] == "expired":
            raise KeycloakAuditError("HTTP 401")
        return source

    monkeypatch.setattr("accessrisk.iam_audit_sync.fetch_admin_events", pages)
    assert sync_window(store, CONFIG, "valid", cutoff_ms=1020)
    first = store.snapshot()
    grant = first["recent"][0]
    assert grant["actor"] == "operator" and grant["subject"] == SUBJECT
    assert grant["state"] == "REVIEW"
    assert store.read_history(grant["uid"])["complete"]
    with pytest.raises(KeycloakAuditError, match="401"):
        sync_window(store, CONFIG, "expired", cutoff_ms=1030)
    pending = store.snapshot()
    assert pending["checkpoint_ms"] == 1020
    assert (pending["pending_from_ms"], pending["pending_until_ms"]) == (1021, 1030)
    assert not store.read_history(grant["uid"])["complete"]

    store = IamAuditStore(store.path)
    source.append(native("native-2", 1025, "DELETE"))
    assert sync_window(store, CONFIG, "valid", cutoff_ms=1030)
    assert not sync_window(store, CONFIG, "valid", cutoff_ms=1030)
    end = store.snapshot()
    assert end["checkpoint_ms"] == 1030 and end["pending_from_ms"] is None
    assert end["totals"] == {
        "native": 2,
        "mapped": 2,
        "failed": 0,
        "unmapped": 0,
        "receipts": 2,
        "replays": 1,
    }
    history = store.read_history(grant["uid"])
    assert history["complete"] and history["candidates"][0]["operation"] == "revoke"
    assert b"discarded-source-only-value" not in store.path.read_bytes()


def test_disappearing_overlap_rolls_back_new_projection_and_preserves_checkpoint(tmp_path):
    store = IamAuditStore(tmp_path / "audit.sqlite")
    initialize(store)
    store.apply(store.begin(1020, 1021), [native("old", 1010)], CONFIG["baseline"])
    original = store.snapshot()
    window = store.begin(1040, 1041)
    with pytest.raises(AuditStoreError, match="disappeared"):
        store.apply(window, [native("new", 1030)], CONFIG["baseline"])
    after = store.snapshot()
    assert after["checkpoint_ms"] == original["checkpoint_ms"]
    assert after["recent"] == original["recent"] and after["totals"] == original["totals"]


def test_superseded_attempt_cannot_commit_or_clear_newer_progress(tmp_path):
    store = IamAuditStore(tmp_path / "audit.sqlite")
    initialize(store)
    previous = store.begin(1020, 1021)
    current = store.begin(1030, 1033)
    with pytest.raises(AuditStoreError, match="superseded"):
        store.apply(previous, [native("old", 1010)], CONFIG["baseline"])
    store.fail(previous[0])
    assert store.snapshot()["last_status"] == "running"
    store.apply(current, [native("new", 1025)], CONFIG["baseline"])
    assert store.snapshot()["checkpoint_ms"] == 1030


def test_unmapped_event_withholds_negative_completeness_and_reconciliation_reports_gap(tmp_path):
    store = IamAuditStore(tmp_path / "audit.sqlite")
    initialize(store)
    grant = native("grant", 1010)
    unmapped = native("unmapped", 1015, representation=None)
    store.apply(store.begin(1020, 1021), [grant, unmapped], CONFIG["baseline"])
    before = store.snapshot()
    assert before["totals"]["unmapped"] == 1
    assert not store.read_history(before["recent"][0]["uid"])["complete"]
    expected = [
        {"actor": "operator", "subject": SUBJECT, "object": "role-1", "operation": operation}
        for operation in ("grant", "revoke")
    ]
    assert store.reconcile(expected, [grant])["missing_expected"] == 1
