"""Local ledger for immutable investigation records and append-only reviews."""

import hashlib
import json
import sqlite3
from collections.abc import Iterator
from contextlib import contextmanager
from datetime import UTC, datetime
from pathlib import Path
from uuid import uuid4

REVIEW_STATES = frozenset({"pending", "follow_up", "reviewed"})


class LedgerError(Exception):
    """An investigation or review could not be stored or read."""


class RecordNotFound(LedgerError):
    """The requested investigation does not exist."""


class ReviewConflict(LedgerError):
    """Another review has already changed the expected version."""


def _timestamp() -> str:
    return datetime.now(UTC).isoformat(timespec="microseconds")


def _canonical_json(value: dict) -> bytes:
    return json.dumps(
        value, ensure_ascii=False, sort_keys=True, separators=(",", ":"), allow_nan=False
    ).encode("utf-8")


class ReviewLedger:
    def __init__(self, path: Path):
        self.path = path

    @contextmanager
    def _connect(self, *, write: bool = False) -> Iterator[sqlite3.Connection]:
        try:
            self.path.parent.mkdir(parents=True, exist_ok=True)
            connection = sqlite3.connect(self.path, timeout=10)
            try:
                connection.row_factory = sqlite3.Row
                connection.execute("PRAGMA foreign_keys = ON")
                connection.executescript("""
                    CREATE TABLE IF NOT EXISTS investigation_records (
                        id TEXT PRIMARY KEY,
                        created_at TEXT NOT NULL,
                        day TEXT NOT NULL,
                        rank INTEGER NOT NULL,
                        payload BLOB NOT NULL,
                        sha256 TEXT NOT NULL
                    );
                    CREATE INDEX IF NOT EXISTS investigation_records_case
                    ON investigation_records (day, rank, created_at DESC);
                    CREATE TABLE IF NOT EXISTS review_events (
                        record_id TEXT NOT NULL REFERENCES investigation_records (id),
                        version INTEGER NOT NULL CHECK (version > 0),
                        state TEXT NOT NULL CHECK (state IN ('pending', 'follow_up', 'reviewed')),
                        note TEXT NOT NULL,
                        created_at TEXT NOT NULL,
                        PRIMARY KEY (record_id, version)
                    );
                """)
                with connection:
                    connection.execute("BEGIN IMMEDIATE" if write else "BEGIN")
                    yield connection
            finally:
                connection.close()
        except (OSError, UnicodeError, sqlite3.Error) as exc:
            raise LedgerError("Could not access the investigation ledger") from exc

    @staticmethod
    def _decode(payload: bytes) -> dict:
        try:
            record = json.loads(payload)
            if not isinstance(record, dict):
                raise TypeError("Investigation record must be a JSON object")
            _canonical_json(record)
            return record
        except (ValueError, TypeError, RecursionError) as exc:
            raise LedgerError("Investigation record contains invalid JSON") from exc

    @staticmethod
    def _summary(record: dict, sha256: str, state: str, version: int) -> dict:
        try:
            case = record["case"]
            result = record["result"]
            return {
                "id": record["id"],
                "created_at": record["created_at"],
                "day": case["day"],
                "rank": case["rank"],
                "account": case["account"],
                "option_id": case["option_id"],
                "question": case["question"],
                "policy": result["policy"],
                "model": result["model"],
                "decision": result["decision"],
                "state": state,
                "version": version,
                "sha256": sha256,
            }
        except (KeyError, TypeError) as exc:
            raise LedgerError("Investigation record is missing required fields") from exc

    def save(self, *, case: dict, result: dict, snapshot_sha256: str) -> dict:
        record = {
            "id": uuid4().hex,
            "created_at": _timestamp(),
            "case": case,
            "result": result,
            "snapshot_sha256": snapshot_sha256,
        }
        try:
            payload = _canonical_json(record)
        except (ValueError, TypeError, RecursionError) as exc:
            raise LedgerError("Investigation record could not be serialized") from exc
        record = self._decode(payload)
        sha256 = hashlib.sha256(payload).hexdigest()
        summary = self._summary(record, sha256, "pending", 0)
        with self._connect(write=True) as connection:
            connection.execute(
                """
                INSERT INTO investigation_records (id, created_at, day, rank, payload, sha256)
                VALUES (?, ?, ?, ?, ?, ?)
                """,
                (
                    summary["id"],
                    summary["created_at"],
                    summary["day"],
                    summary["rank"],
                    payload,
                    sha256,
                ),
            )
        return summary

    def list(self, *, day: str | None = None, rank: int | None = None) -> list[dict]:
        with self._connect() as connection:
            rows = connection.execute(
                """
                SELECT records.payload, records.sha256,
                       COALESCE(events.state, 'pending') AS state,
                       COALESCE(events.version, 0) AS version
                FROM investigation_records AS records
                LEFT JOIN review_events AS events ON events.record_id = records.id
                    AND events.version = (
                        SELECT MAX(latest.version)
                        FROM review_events AS latest WHERE latest.record_id = records.id
                    )
                WHERE (? IS NULL OR records.day = ?) AND (? IS NULL OR records.rank = ?)
                ORDER BY records.created_at DESC, records.rowid DESC LIMIT 30
                """,
                (day, day, rank, rank),
            ).fetchall()
        return [
            self._summary(self._decode(row["payload"]), row["sha256"], row["state"], row["version"])
            for row in rows
        ]

    def _detail(self, connection: sqlite3.Connection, id: str) -> dict:
        row = connection.execute(
            "SELECT payload, sha256 FROM investigation_records WHERE id = ?", (id,)
        ).fetchone()
        if row is None:
            raise RecordNotFound("Investigation record not found")
        payload = row["payload"]
        if isinstance(payload, str):
            payload = payload.encode("utf-8")
        if not isinstance(payload, bytes):
            raise LedgerError("Investigation payload is invalid")
        record = self._decode(payload)
        events = [
            dict(event)
            for event in connection.execute(
                """
                SELECT version, state, note, created_at FROM review_events
                WHERE record_id = ? ORDER BY version
                """,
                (id,),
            )
        ]
        current = events[-1] if events else {"state": "pending", "version": 0}
        return {
            "record": record,
            "sha256": row["sha256"],
            "integrity_ok": hashlib.sha256(payload).hexdigest() == row["sha256"],
            "state": current["state"],
            "version": current["version"],
            "events": events,
        }

    def get(self, id: str) -> dict:
        with self._connect() as connection:
            return self._detail(connection, id)

    def add_review(self, id: str, *, state: str, note: str, version: int) -> dict:
        if not isinstance(state, str) or state not in REVIEW_STATES:
            raise LedgerError("Invalid review state")
        if not isinstance(note, str) or not 1 <= len(note.strip()) <= 500:
            raise LedgerError("Review note must contain 1–500 characters after trimming")
        if type(version) is not int or version < 0:
            raise LedgerError("Review version must be a nonnegative integer")
        with self._connect(write=True) as connection:
            detail = self._detail(connection, id)
            if not detail["integrity_ok"]:
                raise LedgerError("Investigation record failed its integrity check")
            if detail["version"] != version:
                raise ReviewConflict("Investigation review version has changed")
            connection.execute(
                """
                INSERT INTO review_events (record_id, version, state, note, created_at)
                VALUES (?, ?, ?, ?, ?)
                """,
                (id, version + 1, state, note.strip(), _timestamp()),
            )
            return self._detail(connection, id)
