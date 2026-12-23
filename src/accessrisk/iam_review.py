"""Persist local review decisions alongside immutable IAM audit receipts."""

import hashlib
import json

REVIEW_SCHEMA = """
CREATE TABLE IF NOT EXISTS iam_cases (
    uid TEXT PRIMARY KEY NOT NULL REFERENCES audit_receipts(uid),
    state TEXT NOT NULL DEFAULT 'open' CHECK (state IN ('open', 'follow_up', 'reviewed')),
    version INTEGER NOT NULL DEFAULT 0 CHECK (version >= 0)
);
CREATE INDEX IF NOT EXISTS iam_cases_state ON iam_cases (state);
CREATE TABLE IF NOT EXISTS iam_case_reviews (
    uid TEXT NOT NULL REFERENCES iam_cases(uid),
    version INTEGER NOT NULL CHECK (version > 0),
    state TEXT NOT NULL CHECK (state IN ('follow_up', 'reviewed')),
    note TEXT NOT NULL CHECK (length(note) BETWEEN 1 AND 400),
    created_at TEXT NOT NULL,
    evidence TEXT NOT NULL,
    evidence_sha256 TEXT NOT NULL,
    PRIMARY KEY (uid, version)
);
"""

_ELIGIBLE_RECEIPTS = """
INSERT INTO iam_cases (uid)
SELECT uid FROM audit_receipts WHERE operation = 'grant' AND state IN ('REVIEW', 'UNMAPPED')
"""
_CASE_SELECT = """
SELECT a.uid, a.native_id, a.subject, a.actor, a.object, a.role_name, a.time_ms,
       a.state AS finding, a.policy_version, a.policy_sha256, c.state, c.version
FROM iam_cases AS c JOIN audit_receipts AS a ON a.uid = c.uid
"""


class CaseConflict(RuntimeError):
    """A decision was already saved against this version."""


class CaseEvidenceIncomplete(RuntimeError):
    """Available history cannot support marking this case reviewed."""


class CaseNotFound(LookupError):
    """This receipt has no case in the review queue."""


def enqueue(connection, uid: str) -> None:
    connection.execute(_ELIGIBLE_RECEIPTS + " AND uid = ? ON CONFLICT(uid) DO NOTHING", (uid,))


def backfill(connection) -> None:
    connection.execute(_ELIGIBLE_RECEIPTS + " ON CONFLICT(uid) DO NOTHING")


def _records(cursor) -> list[dict]:
    names = [column[0] for column in cursor.description]
    return [dict(zip(names, row, strict=True)) for row in cursor]


def list_cases(connection) -> dict:
    counts = dict.fromkeys(("open", "follow_up", "reviewed"), 0)
    counts.update(connection.execute("SELECT state, count(*) FROM iam_cases GROUP BY state"))
    cases = _records(
        connection.execute(
            _CASE_SELECT + " ORDER BY c.state = 'reviewed', a.time_ms DESC, a.uid LIMIT 40"
        )
    )
    return {"counts": counts, "cases": cases}


def detail(connection, uid: str) -> dict | None:
    cases = _records(connection.execute(_CASE_SELECT + " WHERE c.uid = ?", (uid,)))
    if not cases:
        return None
    history = _records(
        connection.execute(
            """SELECT version, state, note, created_at, evidence, evidence_sha256
            FROM iam_case_reviews WHERE uid = ? ORDER BY version DESC LIMIT 20""",
            (uid,),
        )
    )
    for review in history:
        review["evidence"] = json.loads(review["evidence"])
    return {**cases[0], "history": history}


def save(connection, uid: str, version: int, state: str, note: str, evidence: dict) -> dict:
    if not isinstance(uid, str) or not uid.strip():
        raise ValueError("Expected a case UID")
    if type(version) is not int or version < 0:
        raise ValueError("Expected a nonnegative case version")
    if state not in ("follow_up", "reviewed"):
        raise ValueError("Expected follow_up or reviewed")
    if not isinstance(note, str) or len(note) > 400 or not note.strip() or "\x00" in note:
        raise ValueError("Expected a nonempty note of at most 400 characters")
    try:
        note.encode("utf-8")
    except UnicodeError as exc:
        raise ValueError("Expected a valid UTF-8 note") from exc
    current = connection.execute("SELECT version FROM iam_cases WHERE uid = ?", (uid,)).fetchone()
    if current is None:
        raise CaseNotFound(uid)
    if version != current[0]:
        raise CaseConflict("Case version has changed")
    if not isinstance(evidence, dict):
        raise ValueError("Expected an evidence object")  # noqa: TRY004
    if state == "reviewed" and (
        evidence.get("status") not in ("observed", "not_observed")
        or evidence.get("history_complete") is not True
    ):
        raise CaseEvidenceIncomplete("Complete audit history is required to mark a case reviewed")
    try:
        encoded = json.dumps(
            evidence, ensure_ascii=False, sort_keys=True, separators=(",", ":"), allow_nan=False
        )
        digest = hashlib.sha256(encoded.encode("utf-8")).hexdigest()
    except (TypeError, ValueError) as exc:
        raise ValueError("Expected JSON evidence") from exc

    next_version = version + 1
    connection.execute(
        """INSERT INTO iam_case_reviews (uid, version, state, note, created_at,
                                         evidence, evidence_sha256)
        VALUES (?, ?, ?, ?, strftime('%Y-%m-%dT%H:%M:%fZ', 'now'), ?, ?)""",
        (uid, next_version, state, note.strip(), encoded, digest),
    )
    connection.execute(
        "UPDATE iam_cases SET state = ?, version = ? WHERE uid = ?", (state, next_version, uid)
    )
    return detail(connection, uid)
