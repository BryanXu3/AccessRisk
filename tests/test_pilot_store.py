import sqlite3
from concurrent.futures import ThreadPoolExecutor

import pytest

from accessrisk.pilot_store import PilotConflict, PilotError, PilotStore


def baseline(tenant="north", version="v1", allowed=("alice",)):
    return {
        "tenant": tenant,
        "version": version,
        "objects": {
            "records": {
                "owner": f"{tenant}-steward",
                "classification": "restricted",
                "allowed_subjects": list(allowed),
            }
        },
    }


def event(
    uid="one",
    *,
    at="2026-11-21T06:00:00Z",
    subject="alice",
    object_id="records",
    operation="grant",
):
    return {
        "uid": uid,
        "occurred_at": at,
        "subject": subject,
        "object": object_id,
        "operation": operation,
    }


def submit(store, *events, tenant="north", source="producer-a", policy=None):
    counts = store.ingest(
        tenant=tenant,
        source=source,
        events=list(events),
        baseline=baseline(tenant) if policy is None else policy,
    )
    return {**store.snapshot(tenant), **counts}


def test_restart_and_backup_preserve_receipts_and_policy(tmp_path):
    path = tmp_path / "pilot.sqlite"
    first = submit(PilotStore(path), event(subject="bob"), event("no-anchor", object_id="missing"))
    assert first["accepted"] == first["events"] == first["findings"] == 2
    assert [row["state"] for row in first["recent"]] == ["UNMAPPED", "REVIEW"]
    assert first["recent"][0]["anchor"] is None
    assert first["recent"][1]["anchor"]["owner"] == "north-steward"

    second = submit(
        PilotStore(path),
        event(subject="bob", at="2026-11-21T14:00:00+08:00"),
        event("new", subject="bob"),
        policy=baseline(version="v2", allowed=("alice", "bob")),
    )
    assert second["events"] == 3
    assert second["duplicates"] == second["accepted"] == second["replayed"] == 1
    assert second["findings"] == 2
    assert second["recent"][0]["state"] == "AUTHORIZED"
    assert second["recent"][0]["policy_version"] == "v2"
    assert second["recent"][2] == first["recent"][1]
    assert second["recent"][0]["policy_sha256"] != second["recent"][2]["policy_sha256"]
    old_digest = second["recent"][2]["policy_sha256"]
    new_digest = second["recent"][0]["policy_sha256"]
    assert PilotStore(path).policy_document("north", old_digest) == baseline()
    assert PilotStore(path).policy_document("north", new_digest) == baseline(
        version="v2", allowed=("alice", "bob")
    )
    assert PilotStore(path).policy_document("south", old_digest) is None

    backup = tmp_path / "backup.sqlite"
    with sqlite3.connect(path) as original, sqlite3.connect(backup) as copy:
        original.backup(copy)
    assert PilotStore(path).snapshot("north") == PilotStore(backup).snapshot("north")


def test_conflicting_batch_rolls_back_new_receipts_and_duplicate_tally(tmp_path):
    store = PilotStore(tmp_path / "pilot.sqlite")
    submit(store, event())
    before = store.snapshot("north")
    with pytest.raises(PilotConflict):
        submit(store, event(), event("new"), event(operation="revoke"))
    assert store.snapshot("north") == before

    with pytest.raises(PilotConflict):
        submit(store, event("new"), event("new", subject="bob"))
    assert store.snapshot("north") == before


def test_newest_event_time_controls_edges_and_simultaneous_conflict(tmp_path):
    store = PilotStore(tmp_path / "pilot.sqlite")
    assert submit(store, event())["edges"] == 1
    assert submit(store, event("two", operation="revoke"))["edge_conflicts"] == 1
    assert store.snapshot("north")["edges"] == 0

    earlier = submit(store, event("three", at="2026-11-21T05:00:00Z"))
    assert earlier["edge_conflicts"] == 1
    assert earlier["edges"] == 0

    later = submit(store, event("four", at="2026-11-21T06:00:00.000000001Z"))
    assert later["edge_conflicts"] == 0
    assert later["edges"] == 1

    stale = submit(store, event("five", at="2026-11-21T06:00:00.000000000Z", operation="revoke"))
    assert stale["edge_conflicts"] == 0
    assert stale["edges"] == 1
    assert stale["recent"][0]["state"] == "REVOKED"


def test_tenant_source_and_policy_scope(tmp_path):
    store = PilotStore(tmp_path / "pilot.sqlite")
    submit(store, event())
    submit(store, event(), source="producer-b")
    south = submit(store, event(operation="revoke"), tenant="south")
    assert south["events"] == 1
    assert south["edges"] == 0
    assert south["recent"][0]["anchor"]["owner"] == "south-steward"
    north = store.snapshot("north")
    assert north["events"] == 2
    assert north["edges"] == 1
    assert north["edge_conflicts"] == 0
    assert all(row["tenant"] == "north" for row in north["recent"])

    with pytest.raises(PilotError, match="tenant"):
        submit(store, event("mismatch"), tenant="south", policy=baseline())
    assert store.snapshot("south")["events"] == 1
    assert store.snapshot("absent")["recent"] == []


@pytest.mark.parametrize(
    "change",
    [
        {"tenant": "north\n"},
        {"version": 1},
        {"objects": []},
        {"objects": {"records": {"owner": "missing fields"}}},
        {
            "objects": {
                "records": {"owner": "x", "classification": "x", "allowed_subjects": ["a", "a"]}
            }
        },
    ],
)
def test_baseline_validation(tmp_path, change):
    store = PilotStore(tmp_path / "pilot.sqlite")
    with pytest.raises(PilotError):
        submit(store, event(), policy={**baseline(), **change})
    assert store.snapshot("north")["events"] == 0


@pytest.mark.parametrize(
    "invalid",
    [
        {"uid": " "},
        {"occurred_at": "2026-11-21T06:00:00"},
        {"occurred_at": "2026-03-99T06:00:00Z"},
        {"occurred_at": "2026-11-21T06:00:00.1234567890Z"},
        {"operation": "delete"},
        {"raw": "source payload"},
    ],
)
def test_event_validation_rejects_entire_batch(tmp_path, invalid):
    store = PilotStore(tmp_path / "pilot.sqlite")
    with pytest.raises(PilotError):
        submit(store, event(), {**event("invalid"), **invalid})
    assert store.snapshot("north")["events"] == 0


def test_concurrent_replay_creates_one_receipt(tmp_path):
    path = tmp_path / "pilot.sqlite"
    with ThreadPoolExecutor(max_workers=4) as executor:
        results = list(executor.map(lambda _: submit(PilotStore(path), event()), range(8)))
    assert sum(result["accepted"] for result in results) == 1
    assert sum(result["replayed"] for result in results) == 7
    snapshot = PilotStore(path).snapshot("north")
    assert snapshot["events"] == snapshot["edges"] == 1
    assert snapshot["duplicates"] == 7
