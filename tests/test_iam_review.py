import hashlib
import sqlite3

import pytest

from accessrisk import iam_review
from accessrisk.iam_audit_store import _SCHEMA


@pytest.fixture
def db(tmp_path):
    connection = sqlite3.connect(tmp_path / "audit.sqlite3")
    connection.row_factory = sqlite3.Row
    connection.execute("PRAGMA foreign_keys = ON")
    connection.executescript(_SCHEMA + iam_review.REVIEW_SCHEMA)
    connection.execute("INSERT INTO audit_policies VALUES ('policy', '{}')")
    yield connection
    connection.close()


def receipt(db, uid, time_ms=1, operation="grant", finding="REVIEW"):
    db.execute(
        "INSERT INTO native_events (id, time_ms, disposition, fingerprint) VALUES (?, ?, '', '')",
        (uid, time_ms),
    )
    db.execute(
        """INSERT INTO audit_receipts VALUES
        (?, ?, 'actor', 'subject', 'object', 'role', ?, ?, ?, 'v1', 'policy')""",
        (uid, uid, time_ms, operation, finding),
    )


def test_queue_selects_only_eligible_grants_and_keeps_decisions(db):
    receipt(db, "review")
    receipt(db, "unmapped", finding="UNMAPPED")
    receipt(db, "revoke", operation="revoke")
    receipt(db, "allow", finding="ALLOW")
    for uid in ("review", "review", "revoke", "allow", "missing"):
        iam_review.enqueue(db, uid)
    assert iam_review.list_cases(db)["counts"] == {"open": 1, "follow_up": 0, "reviewed": 0}
    iam_review.save(db, "review", 0, "follow_up", "Need more evidence", {"status": "unknown"})

    iam_review.backfill(db)
    iam_review.backfill(db)
    queue = iam_review.list_cases(db)
    assert queue["counts"] == {"open": 1, "follow_up": 1, "reviewed": 0}
    assert [(row["uid"], row["finding"], row["version"]) for row in queue["cases"]] == [
        ("review", "REVIEW", 1),
        ("unmapped", "UNMAPPED", 0),
    ]


def test_review_captures_evidence_and_checks_coverage_and_version(db):
    receipt(db, "grant")
    iam_review.enqueue(db, "grant")
    evidence = {"status": "unknown", "history_complete": False, "cutoff": None}
    with pytest.raises(iam_review.CaseEvidenceIncomplete):
        iam_review.save(db, "grant", 0, "reviewed", "Incomplete coverage", evidence)
    pending = iam_review.save(db, "grant", 0, "follow_up", "  Wait for sync  ", evidence)
    assert pending["state"] == "follow_up"
    assert pending["version"] == 1
    assert pending["history"][0]["note"] == "Wait for sync"
    assert pending["history"][0]["evidence"] == evidence
    assert pending["history"][0]["created_at"].endswith("Z")
    with pytest.raises(iam_review.CaseConflict):
        iam_review.save(db, "grant", 0, "follow_up", "Old decision", evidence)

    evidence = {"status": "not_observed", "history_complete": True}
    finished = iam_review.save(db, "grant", 1, "reviewed", "Checked coverage", evidence)
    assert (finished["state"], finished["version"]) == ("reviewed", 2)
    assert finished["history"][1] == pending["history"][0]
    canonical = b'{"history_complete":true,"status":"not_observed"}'
    assert finished["history"][0]["evidence_sha256"] == hashlib.sha256(canonical).hexdigest()
    with pytest.raises(iam_review.CaseNotFound):
        iam_review.save(db, "missing", 0, "follow_up", "Missing", evidence)
    assert iam_review.detail(db, "missing") is None


@pytest.mark.parametrize(
    ("version", "state", "note"),
    [
        (True, "follow_up", "Check"),
        (0, "open", "Check"),
        (0, "follow_up", " "),
        (0, "follow_up", "x" * 401),
    ],
)
def test_invalid_decision_does_not_mutate_case(db, version, state, note):
    receipt(db, "grant")
    iam_review.enqueue(db, "grant")
    with pytest.raises(ValueError):
        iam_review.save(db, "grant", version, state, note, {})
    assert iam_review.detail(db, "grant")["history"] == []


def test_queue_and_history_limits(db):
    for i in range(41):
        receipt(db, str(i), time_ms=i)
    iam_review.backfill(db)
    evidence = {"status": "observed", "history_complete": True}
    for version in range(21):
        iam_review.save(db, "40", version, "reviewed", str(version), evidence)
    queue = iam_review.list_cases(db)
    assert queue["counts"] == {"open": 40, "follow_up": 0, "reviewed": 1}
    assert [row["uid"] for row in queue["cases"]] == list(map(str, range(39, -1, -1)))
    history = iam_review.detail(db, "40")["history"]
    assert [review["version"] for review in history] == list(range(21, 1, -1))
