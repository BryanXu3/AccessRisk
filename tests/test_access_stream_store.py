import hashlib
import json
from concurrent.futures import ThreadPoolExecutor

import pytest

from accessrisk import access_stream_store as stream
from accessrisk.access_stream_store import (
    AccessStreamStore,
    StreamConflict,
    StreamIncomplete,
    StreamNotFound,
    StreamUnavailable,
)


def batch(batch_id, known_ms, *, tenant="alpha", edges=(), accesses=(), coverage=()):
    return {
        "batch_id": batch_id,
        "tenant": tenant,
        "known_ms": known_ms,
        "edges": list(edges),
        "accesses": list(accesses),
        "coverage": list(coverage),
    }


def read(access_id, event_ms=100, seen_ms=100, *, tenant="alpha", asset="asset:report"):
    return {
        "id": access_id,
        "tenant": tenant,
        "subject": "user:alice",
        "asset": asset,
        "event_ms": event_ms,
        "seen_ms": seen_ms,
        "outcome": "read",
        "sensitive": True,
    }


def watermarks(seen_ms, through_ms, *, tenant="alpha"):
    return [
        {
            "id": f"{tenant}:{source}:{seen_ms}",
            "tenant": tenant,
            "source": source,
            "seen_ms": seen_ms,
            "through_ms": through_ms,
        }
        for source in ("membership", "assigned", "permits")
    ]


def path(seen_ms):
    return [
        {
            "id": f"{source}:{seen_ms}",
            "tenant": "alpha",
            "source": source,
            "operation": "add",
            "src": src,
            "dst": dst,
            "event_ms": 70,
            "seen_ms": seen_ms,
        }
        for source, src, dst in (
            ("assigned", "user:alice", "role:auditor"),
            ("permits", "role:auditor", "asset:report"),
        )
    ]


def test_review_reopens_with_frozen_history(tmp_path):
    location = tmp_path / "access stream ?#.db"
    store = AccessStreamStore(location)
    assert not store.list_cases("alpha")["available"]
    with pytest.raises(StreamNotFound):
        store.detail("alpha", "read")
    assert not location.exists()

    first = batch("first", 100, accesses=[read("read")])
    assert store.append(first) == {
        "replay": False,
        "new_records": 1,
        "recomputed": 1,
        "new_revisions": 1,
    }
    assert store.list_cases("alpha")["counts"] == {"open": 1, "follow_up": 0, "reviewed": 0}
    assert store.detail("alpha", "read")["classification"] == "coverage_gap"
    with pytest.raises(StreamIncomplete):
        store.save_review("alpha", "read", 1, 0, "reviewed", "")
    follow_up = store.save_review("alpha", "read", 1, 0, "follow_up", "Confirm coverage")
    assert follow_up["state"] == "follow_up"

    store = AccessStreamStore(location)
    assert store.append(batch("coverage", 110, coverage=watermarks(110, 120)))["new_revisions"] == 1
    with pytest.raises(StreamConflict):
        store.save_review("alpha", "read", 1, 1, "reviewed", "")
    detail = store.detail("alpha", "read")
    assert (detail["classification"], detail["revision"], detail["state"]) == (
        "unexplained_access",
        2,
        "open",
    )
    assert detail["revisions"][0] == follow_up["revisions"][0]
    assert detail["reviews"] == follow_up["reviews"]
    body = json.dumps(detail["revisions"][1]["evidence"], sort_keys=True, separators=(",", ":"))
    assert hashlib.sha256(body.encode()).hexdigest() == detail["revisions"][1]["sha256"]

    reviewed = store.save_review("alpha", "read", 2, 1, "reviewed", "Confirmed")
    assert reviewed["review_version"] == 2
    noop = store.append(batch("watermark", 120, coverage=watermarks(120, 130)))
    assert noop["recomputed"] == noop["new_revisions"] == 0
    assert store.detail("alpha", "read") == reviewed
    assert store.append(batch("path", 130, edges=path(130)))["new_revisions"] == 1
    detail = store.detail("alpha", "read")
    assert (detail["classification"], detail["revision"], detail["state"]) == (
        "insufficient_history",
        3,
        "open",
    )
    assert detail["reviews"] == reviewed["reviews"]
    assert store.append(first)["replay"]


def test_late_group_role_change_recomputes_only_descendant_users(tmp_path):
    store = AccessStreamStore(tmp_path / "scope.sqlite")
    origin = {
        "id": "alice-membership",
        "tenant": "alpha",
        "source": "membership",
        "operation": "add",
        "src": "user:alice",
        "dst": "group:finance",
        "event_ms": 10,
        "seen_ms": 95,
    }
    assigned, permits = path(95)
    assigned = {**assigned, "src": "group:finance"}
    anonymous = [{**read(f"other-{i}"), "subject": f"user:other-{i}"} for i in range(25)]
    first = batch(
        "begin",
        100,
        accesses=[read("alice"), *anonymous],
        edges=[origin, assigned, permits],
        coverage=watermarks(100, 100),
    )
    store.append(first)
    late = {
        **assigned,
        "id": "late-role-revoke",
        "operation": "remove",
        "event_ms": 99,
        "seen_ms": 120,
    }
    result = store.append(batch("late", 120, edges=[late]))
    assert result["recomputed"] == result["new_revisions"] == 1
    assert store.detail("alpha", "alice")["classification"] == "unexplained_access"
    assert store.detail("alpha", "other-0")["revision"] == 1


def test_case_paging_keeps_total_counts(tmp_path):
    store = AccessStreamStore(tmp_path / "pages.sqlite")
    store.append(batch("reading", 100, accesses=[read(f"read-{i:02}") for i in range(45)]))
    first = store.list_cases("alpha")
    second = store.list_cases("alpha", offset=40)
    assert len(first["cases"]) == 40 and len(second["cases"]) == 5
    assert first["counts"]["open"] == second["counts"]["open"] == 45
    assert first["cases"][-1]["id"] != second["cases"][0]["id"]


def test_idempotence_checkpoints_and_atomic_rejection(tmp_path):
    store = AccessStreamStore(tmp_path / "access.db")
    first = read("first")
    assert store.append(batch("first", 100, accesses=[first, first]))["new_records"] == 1
    assert store.append(batch("record-replay", 110, accesses=[first]))["new_records"] == 0
    new = read("new", event_ms=98, seen_ms=120)
    with pytest.raises(StreamConflict, match="ID"):
        store.append(batch("first", 120, accesses=[new]))
    with pytest.raises(StreamConflict, match="ID"):
        store.append(batch("mixed", 120, accesses=[new, first | {"sensitive": False}]))
    assert [case["id"] for case in store.list_cases("alpha")["cases"]] == ["first"]
    with pytest.raises(StreamConflict, match="prior checkpoint"):
        store.append(batch("old-seen", 120, accesses=[new | {"seen_ms": 110}]))
    with pytest.raises(StreamConflict, match="backward"):
        store.append(batch("old-batch", 109))
    with pytest.raises(ValueError, match="newer"):
        store.append(batch("future", 119, accesses=[new]))
    assert store.append(batch("mixed", 120, accesses=[new]))["new_records"] == 1


def test_affected_read_window_and_tenant_fences(tmp_path):
    store = AccessStreamStore(tmp_path / "access.db")
    seven_days = 7 * 86_400_000
    original = [
        read("read", seven_days + 90),
        read("too-late", seven_days + 91),
        read("same-time", 90),
        read("other-subject", 110) | {"subject": "user:bob"},
        read("denied", 110) | {"outcome": "denied"},
        read("outside", 110) | {"sensitive": False},
    ]
    store.append(batch("first", 100, accesses=original))
    store.append(batch("first", 100, tenant="beta", accesses=[read("beta", tenant="beta")]))
    beta = store.detail("beta", "beta")
    late = read("late", 90, seen_ms=110)
    result = store.append(batch("late-read", 110, accesses=[late]))
    assert result["recomputed"] == 4
    assert result["new_revisions"] == 2
    assert store.detail("alpha", "read")["revisions"][-1]["evidence"]["baseline_refs"] == [
        "outside",
        "same-time",
        "late",
    ]
    assert store.detail("alpha", "too-late")["revision"] == 1
    assert store.detail("beta", "beta") == beta
    with pytest.raises(StreamNotFound):
        store.detail("beta", "read")
    with pytest.raises(ValueError, match="tenant"):
        store.append(batch("wrong-scope", 120, tenant="beta", accesses=[late]))
    with pytest.raises(StreamConflict, match="ID"):
        store.append(batch("wrong-id", 120, tenant="beta", accesses=[late | {"tenant": "beta"}]))


def test_budget_rejects_without_advancing_checkpoint(tmp_path, monkeypatch):
    store = AccessStreamStore(tmp_path / "access.db")
    store.append(batch("first", 100, accesses=[read("first"), read("second")]))
    monkeypatch.setattr(stream, "MAX_AFFECTED_ACCESSES", 1)
    candidate = batch("coverage", 110, coverage=watermarks(110, 120))
    with pytest.raises(StreamUnavailable, match="affected access budget"):
        store.append(candidate)
    assert {row["classification"] for row in store.list_cases("alpha")["cases"]} == {"coverage_gap"}
    monkeypatch.setattr(stream, "MAX_AFFECTED_ACCESSES", 2)
    assert store.append(candidate)["new_revisions"] == 2


def test_concurrent_review_has_one_winner(tmp_path):
    store = AccessStreamStore(tmp_path / "access.db")
    store.append(batch("first", 100, accesses=[read("first")]))

    def submit(note):
        try:
            return store.save_review("alpha", "first", 1, 0, "follow_up", note)
        except StreamConflict:
            return None

    with ThreadPoolExecutor(max_workers=2) as executor:
        results = list(executor.map(submit, ["first", "second"]))
    assert sum(result is not None for result in results) == 1
    assert len(store.detail("alpha", "first")["reviews"]) == 1


def test_failed_first_batch_leaves_no_initialized_store(tmp_path):
    store = AccessStreamStore(tmp_path / "access.db")
    with pytest.raises(StreamConflict):
        store.append(batch("first", 100, accesses=[read("first"), read("first", 99)]))
    assert not store.list_cases("alpha")["available"]
    with pytest.raises(StreamNotFound):
        store.detail("alpha", "first")
    assert store.append(batch("first", 100, accesses=[read("first")]))["new_revisions"] == 1


def test_projection_ignores_unrelated_edge_history(tmp_path, monkeypatch):
    store = AccessStreamStore(tmp_path / "access.db")
    relevant = path(100)
    unrelated = [
        relevant[0] | {"id": f"unrelated:{index}", "src": f"user:other{index}"}
        for index in range(20)
    ]
    store.append(batch("edges", 100, edges=relevant + unrelated, coverage=watermarks(100, 120)))
    monkeypatch.setattr(stream, "MAX_EVALUATION_RECORDS", 6)
    result = store.append(batch("allowed", 110, accesses=[read("allowed", seen_ms=110)]))
    assert result["recomputed"] == 1
    assert result["new_revisions"] == 0
    result = store.append(batch("gap", 120, coverage=watermarks(120, 90)))
    assert result["new_revisions"] == 1
    evidence = store.detail("alpha", "allowed")["revisions"][0]["evidence"]
    assert evidence["path"] == relevant
