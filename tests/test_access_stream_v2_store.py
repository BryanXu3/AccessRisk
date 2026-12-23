import json
import sqlite3
import stat
from contextlib import closing

import pytest
from test_access_stream_store import batch, read, watermarks

from accessrisk.access_stream_store import (
    AccessStreamStore,
    StreamConflict,
    StreamNotFound,
    _digest,
    _json,
)
from accessrisk.stream_backup import BackupError, backup, restore, verify


def test_status_filter_actor_and_export(tmp_path):
    store = AccessStreamStore(tmp_path / "stream.db")
    missing = {"status": "missing", "through_ms": None, "seen_ms": None}
    assert store.status("alpha") == {
        "tenant": "alpha",
        "available": False,
        "known_ms": None,
        "batches": 0,
        "records": 0,
        "coverage": dict.fromkeys(("membership", "assigned", "permits"), missing),
    }
    assert "total" not in store.list_cases("alpha")
    assert store.list_cases("alpha", state="open")["total"] == 0
    store.append(batch("start", 100, accesses=[read("read-alpha")]))
    legacy = store.save_review("alpha", "read-alpha", 1, 0, "follow_up", "V1")
    assert "actor" not in legacy["reviews"][0]
    detailed = store.save_review(
        "alpha", "read-alpha", 1, 1, "follow_up", "V2", actor="subject/opaque+oidc="
    )
    assert detailed["reviews"][0] == legacy["reviews"][0]
    assert detailed["reviews"][1]["actor"] == "subject/opaque+oidc="
    with pytest.raises(StreamConflict):
        store.save_review("alpha", "read-alpha", 1, 1, "follow_up", "Stale", actor="actor")
    assert store.list_cases("alpha", state="open")["total"] == 0
    filtered = store.list_cases("alpha", state="follow_up", classification="coverage_gap", offset=1)
    assert filtered["cases"] == []
    assert filtered["total"] == filtered["counts"]["follow_up"] == 1

    report = store.export_case("alpha", "read-alpha", "exporter/oidc")
    assert report == {
        "format": "accessrisk-case/v2",
        "case": detailed,
        "case_sha256": _digest(_json(detailed)),
        "exported_at": report["exported_at"],
    }
    with pytest.raises(StreamNotFound):
        store.export_case("beta", "read-alpha", "exporter/oidc")

    marks = watermarks(200, 150)
    marks.append(marks[0] | {"id": "tied", "through_ms": 149})
    store.append(batch("coverage", 200, coverage=marks))
    store.append(batch("beta", 9, tenant="beta"))
    assert store.status("alpha") == {
        "tenant": "alpha",
        "available": True,
        "known_ms": 200,
        "batches": 2,
        "records": 5,
        "coverage": {
            "membership": {"status": "conflict", "through_ms": None, "seen_ms": 200},
            "assigned": {"status": "covered", "through_ms": 150, "seen_ms": 200},
            "permits": {"status": "covered", "through_ms": 150, "seen_ms": 200},
        },
    }
    assert store.status("beta")["records"] == 0
    with closing(sqlite3.connect(store.path)) as connection:
        saved = connection.execute(
            "SELECT actor, exported_at, evidence, sha256 FROM access_stream_exports"
        ).fetchall()
    assert saved == [
        ("exporter/oidc", report["exported_at"], _json(detailed), report["case_sha256"])
    ]


def test_append_hook_is_atomic_on_new_and_replay(tmp_path):
    store = AccessStreamStore(tmp_path / "stream.db")
    item = batch("one", 100, accesses=[read("read-alpha")])

    def fail(connection):
        assert connection.execute("SELECT COUNT(*) FROM access_stream_batches").fetchone()[0] == 1
        connection.execute("CREATE TABLE test_hook (id INTEGER)")
        raise StreamConflict("checkpoint changed")

    with pytest.raises(StreamConflict):
        store.append(item, transaction_hook=fail)
    assert not store.status("alpha")["available"]
    assert not store.append(item)["replay"]
    with pytest.raises(StreamConflict):
        store.append(item, transaction_hook=fail)
    assert store.append(item)["replay"]
    with closing(sqlite3.connect(store.path)) as connection:
        assert (
            connection.execute("SELECT name FROM sqlite_schema WHERE name = 'test_hook'").fetchone()
            is None
        )


def test_backup_live_wal_and_restore_frozen_state(tmp_path):
    store = AccessStreamStore(tmp_path / "live.db")
    store.append(batch("one", 100, accesses=[read("read-alpha")]))
    snapshot, target = tmp_path / "archive.db", tmp_path / "restored.db"
    with closing(sqlite3.connect(store.path)) as connected:
        assert connected.execute("PRAGMA journal_mode=WAL").fetchone() == ("wal",)
        connected.execute("BEGIN")
        connected.execute("SELECT COUNT(*) FROM access_stream_reviews").fetchone()
        actor = "fixture/actor"
        store.save_review("alpha", "read-alpha", 1, 0, "follow_up", "Check", actor=actor)
        report = store.export_case("alpha", "read-alpha", actor)
        assert list(tmp_path.glob("live.db-wal"))
        receipt = backup(store.path, snapshot)
        store.append(batch("later", 200, coverage=watermarks(200, 200)))

    original = receipt["sha256"]
    assert snapshot.stat().st_mode & 0o777 == stat.S_IRUSR | stat.S_IWUSR
    assert verify(snapshot, expected_sha256=original)["verified_revisions"] == 1
    assert verify(snapshot)["verified_exports"] == 1
    assert restore(snapshot, target, expected_sha256=original)["sha256"] == original
    assert target.stat().st_mode & 0o777 == stat.S_IRUSR | stat.S_IWUSR
    recovered = AccessStreamStore(target)
    assert recovered.detail("alpha", "read-alpha") == report["case"]
    assert recovered.status("alpha")["known_ms"] == 100
    assert store.status("alpha")["known_ms"] == 200
    with pytest.raises(BackupError, match="already exists"):
        restore(snapshot, target)
    with pytest.raises(BackupError, match="already exists"):
        backup(store.path, snapshot)
    with pytest.raises(BackupError, match="supplied receipt"):
        restore(snapshot, tmp_path / "bad-sha.db", expected_sha256="a" * 64)
    assert not (tmp_path / "bad-sha.db").exists()
    assert not list(tmp_path.glob(".accessrisk-state-*"))


def test_backup_rejects_modified_frozen_evidence_and_future_schema(tmp_path):
    store = AccessStreamStore(tmp_path / "live.db")
    store.append(batch("one", 100, accesses=[read("read-alpha")]))
    store.export_case("alpha", "read-alpha", "actor")
    snapshot = tmp_path / "archive.db"
    backup(store.path, snapshot)
    with closing(sqlite3.connect(snapshot)) as connection, connection:
        connection.execute("PRAGMA user_version=99")
    with pytest.raises(BackupError, match="schema version"):
        verify(snapshot)
    with closing(sqlite3.connect(snapshot)) as connection, connection:
        connection.execute("PRAGMA user_version=0")
        connection.execute("UPDATE access_stream_exports SET evidence=?", (json.dumps({}),))
    with pytest.raises(BackupError, match="frozen case export"):
        verify(snapshot)
    with closing(sqlite3.connect(snapshot)) as connection, connection:
        connection.execute("UPDATE access_stream_revisions SET evidence=?", (json.dumps({}),))
    with pytest.raises(BackupError, match="frozen case revision"):
        restore(snapshot, tmp_path / "must-not-publish.db")
    assert not (tmp_path / "must-not-publish.db").exists()
