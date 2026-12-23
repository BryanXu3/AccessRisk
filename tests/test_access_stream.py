import json
from pathlib import Path

import pytest

from accessrisk import access_stream
from accessrisk.access_stream_store import AccessStreamStore, StreamConflict


def event_batch(tenant="lab"):
    return {
        "batch_id": "read-1",
        "tenant": tenant,
        "known_ms": 20,
        "edges": [],
        "coverage": [],
        "accesses": [
            {
                "id": "raw-1",
                "tenant": tenant,
                "subject": "user:demo",
                "asset": "asset:ledger",
                "event_ms": 20,
                "seen_ms": 20,
                "outcome": "read",
                "sensitive": True,
            }
        ],
    }


def publish(destination: Path, batch: dict) -> Path:
    destination.write_text(json.dumps(batch), encoding="utf-8")
    return destination


def test_inbox_ignores_partial_publish_and_recovers_commit_before_archive(tmp_path, monkeypatch):
    store = AccessStreamStore(tmp_path / "ledger.sqlite3")
    (tmp_path / "collector.tmp").write_text("partial")
    source = publish(tmp_path / "0000000000000001.batch.json", event_batch())
    archive = tmp_path / "accepted" / source.name

    def fail_archive(*args, **kwargs):
        raise OSError("simulated consumer interruption")

    with monkeypatch.context() as patch:
        patch.setattr(access_stream.os, "link", fail_archive)
        with pytest.raises(OSError, match="interruption"):
            access_stream.drain_once(store, tmp_path, "lab")
    assert source.is_file() and not archive.exists()
    assert store.detail("lab", "raw-1")["revision"] == 1
    recovered = access_stream.drain_once(AccessStreamStore(store.path), tmp_path, "lab")
    assert recovered == [
        {"file": source.name, "replay": True, "new_records": 0, "recomputed": 0, "new_revisions": 0}
    ]
    assert archive.is_file() and not source.exists()
    assert (tmp_path / "collector.tmp").read_text() == "partial"


def test_wrong_scope_and_reused_archive_name_are_refused(tmp_path):
    store = AccessStreamStore(tmp_path / "ledger.sqlite3")
    target = tmp_path / "0000000000000001.batch.json"
    publish(target, event_batch("foreign"))
    with pytest.raises(ValueError, match="scope"):
        access_stream.drain_once(store, tmp_path, "lab")
    assert not store.path.exists()
    publish(target, event_batch())
    assert access_stream.drain_once(store, tmp_path, "lab")[0]["new_records"] == 1
    publish(target, {**event_batch(), "batch_id": "different"})
    with pytest.raises(StreamConflict, match="file name"):
        access_stream.drain_once(store, tmp_path, "lab")
    assert store.detail("lab", "raw-1")["revision"] == 1
