import hashlib
import json
import re
import sqlite3
from concurrent.futures import ThreadPoolExecutor
from threading import Barrier

import pytest

from accessrisk.review_ledger import LedgerError, RecordNotFound, ReviewConflict, ReviewLedger

CASE = {
    "day": "2026-11-20",
    "rank": 2,
    "account": "demo-account",
    "option_id": "test-option",
    "question": "是否需要复核？",
    "anchor_id": "test-anchor",
}
RESULT = {"policy": "broad", "model": None, "decision": {"status": "insufficient"}}
SNAPSHOT_SHA256 = "a" * 64


def _save(ledger, **case_overrides):
    return ledger.save(case=CASE | case_overrides, result=RESULT, snapshot_sha256=SNAPSHOT_SHA256)


def test_ledger_persists_record_and_events_across_instances(tmp_path):
    path = tmp_path / "reviews" / "ledger.db"
    ledger = ReviewLedger(path)
    assert not path.exists()
    summary = _save(ledger)
    assert re.fullmatch(r"[0-9a-f]{32}", summary["id"])
    assert summary["created_at"].endswith("+00:00")
    assert (summary["state"], summary["version"]) == ("pending", 0)

    original = ledger.get(summary["id"])
    assert original["record"]["case"] == CASE
    assert original["record"]["result"] == RESULT
    assert original["record"]["snapshot_sha256"] == SNAPSHOT_SHA256
    assert original["events"] == []
    canonical = json.dumps(
        original["record"], sort_keys=True, ensure_ascii=False, separators=(",", ":")
    )
    assert summary["sha256"] == hashlib.sha256(canonical.encode()).hexdigest()

    ledger = ReviewLedger(path)
    assert ledger.list() == [summary]
    updated = ledger.add_review(summary["id"], state="follow_up", note="  核对来源  ", version=0)
    assert updated["record"] == original["record"]
    assert updated["sha256"] == original["sha256"]
    assert updated["integrity_ok"]
    assert updated["events"] == [
        {
            "version": 1,
            "state": "follow_up",
            "note": "核对来源",
            "created_at": updated["events"][0]["created_at"],
        }
    ]
    assert ReviewLedger(path).get(summary["id"]) == updated
    assert ledger.list() == [summary | {"state": "follow_up", "version": 1}]


def test_missing_and_invalid_reviews_are_controlled(tmp_path):
    ledger = ReviewLedger(tmp_path / "ledger.db")
    with pytest.raises(RecordNotFound):
        ledger.get("missing")
    with pytest.raises(RecordNotFound):
        ledger.add_review("missing", state="reviewed", note="review", version=0)

    record_id = _save(ledger)["id"]
    for changes in (
        {"state": "invalid"},
        {"note": "  "},
        {"note": "a" * 501},
        {"version": -1},
        {"version": True},
    ):
        review = {"state": "reviewed", "note": "review", "version": 0} | changes
        with pytest.raises(LedgerError):
            ledger.add_review(record_id, **review)
    assert ledger.get(record_id)["events"] == []


def test_concurrent_reviews_allow_single_winner_and_reject_stale_version(tmp_path):
    path = tmp_path / "ledger.db"
    ledger = ReviewLedger(path)
    record_id = _save(ledger)["id"]
    start = Barrier(2, timeout=5)

    def append(state):
        start.wait()
        try:
            return ReviewLedger(path).add_review(record_id, state=state, note=state, version=0)
        except ReviewConflict:
            return None

    with ThreadPoolExecutor(max_workers=2) as pool:
        outcomes = list(pool.map(append, ("follow_up", "reviewed")))

    winners = [outcome for outcome in outcomes if outcome is not None]
    assert len(winners) == 1
    assert ledger.get(record_id) == winners[0]
    with pytest.raises(ReviewConflict):
        ledger.add_review(record_id, state="pending", note="stale", version=0)
    latest = ledger.add_review(record_id, state="pending", note="updated", version=1)
    assert latest["version"] == 2
    assert latest["events"][:1] == winners[0]["events"]


def test_corrupt_digest_blocks_reviews(tmp_path):
    path = tmp_path / "ledger.db"
    ledger = ReviewLedger(path)
    record_id = _save(ledger)["id"]
    with sqlite3.connect(path) as connection:
        connection.execute(
            "UPDATE investigation_records SET sha256 = ? WHERE id = ?", ("0" * 64, record_id)
        )
    assert ledger.get(record_id)["integrity_ok"] is False
    with pytest.raises(LedgerError, match="integrity"):
        ledger.add_review(record_id, state="reviewed", note="review", version=0)
    assert ledger.get(record_id)["version"] == 0

    with sqlite3.connect(path) as connection:
        connection.execute(
            "UPDATE investigation_records SET payload = ? WHERE id = ?", (b"{broken", record_id)
        )
    with pytest.raises(LedgerError, match="invalid JSON"):
        ledger.get(record_id)


def test_list_filters_before_limiting_to_30_newest(tmp_path):
    ledger = ReviewLedger(tmp_path / "ledger.db")
    first = _save(ledger)
    other_day = _save(ledger, day="2026-11-19")
    second = _save(ledger)
    fillers = [_save(ledger, rank=3) for _ in range(31)]
    assert ledger.list() == list(reversed(fillers[-30:]))
    assert ledger.list(day=CASE["day"], rank=CASE["rank"]) == [second, first]
    assert ledger.list(rank=CASE["rank"]) == [second, other_day, first]
    assert ledger.list(day="2026-11-19") == [other_day]
    assert ledger.list(day="2026-11-18") == []
