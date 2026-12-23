"""Checkpoint native IAM observations and baseline receipts in one local transaction."""

import hashlib
import json
import sqlite3
from collections import Counter
from collections.abc import Iterator
from contextlib import contextmanager
from pathlib import Path

from . import iam_review
from .iam_audit_investigation import investigate_iam_audit
from .keycloak_audit import project_admin_event
from .pilot_store import baseline_snapshot, evaluate_baseline

DEFAULT_STATE = Path("runs/iam-audit/audit.sqlite3")
OVERLAP_MS = 30_000
WINDOW_MS = 300_000
RECEIPT_COLUMNS = (
    "uid, native_id, actor, subject, object, role_name, time_ms, operation, "
    "state, policy_version, policy_sha256"
)
_SCHEMA = """
CREATE TABLE IF NOT EXISTS audit_progress (
    singleton INTEGER PRIMARY KEY CHECK (singleton = 1),
    realm TEXT NOT NULL, source TEXT NOT NULL, realm_id TEXT NOT NULL,
    audit_start_ms INTEGER NOT NULL, checkpoint_ms INTEGER NOT NULL,
    pending_from_ms INTEGER, pending_until_ms INTEGER,
    last_attempt_ms INTEGER, last_status TEXT NOT NULL, serial INTEGER NOT NULL
);
CREATE TABLE IF NOT EXISTS native_events (
    id TEXT PRIMARY KEY, time_ms INTEGER NOT NULL, disposition TEXT NOT NULL,
    fingerprint TEXT NOT NULL, replays INTEGER NOT NULL DEFAULT 0
);
CREATE INDEX IF NOT EXISTS native_time ON native_events (time_ms);
CREATE TABLE IF NOT EXISTS audit_policies (sha TEXT PRIMARY KEY, document TEXT NOT NULL);
CREATE TABLE IF NOT EXISTS audit_receipts (
    uid TEXT PRIMARY KEY, native_id TEXT NOT NULL REFERENCES native_events(id),
    actor TEXT NOT NULL, subject TEXT NOT NULL, object TEXT NOT NULL, role_name TEXT NOT NULL,
    time_ms INTEGER NOT NULL, operation TEXT NOT NULL, state TEXT NOT NULL,
    policy_version TEXT NOT NULL, policy_sha256 TEXT NOT NULL REFERENCES audit_policies(sha)
);
CREATE INDEX IF NOT EXISTS audit_subject ON audit_receipts (subject, time_ms, uid);
CREATE INDEX IF NOT EXISTS audit_role ON audit_receipts (object, time_ms, uid);
CREATE TABLE IF NOT EXISTS audit_reconciliation (singleton INTEGER PRIMARY KEY, summary TEXT);
"""


class AuditStoreError(RuntimeError):
    """Storage or source consistency failed; leave the interval pending."""


class IamAuditStore:
    def __init__(self, path: Path):
        self.path = path

    @contextmanager
    def _connect(
        self, *, write: bool = False, initialize: bool = False
    ) -> Iterator[sqlite3.Connection]:
        try:
            if write:
                self.path.parent.mkdir(parents=True, exist_ok=True)
                connection = sqlite3.connect(self.path, timeout=5)
            else:
                connection = sqlite3.connect(
                    self.path.resolve().as_uri() + "?mode=ro", uri=True, timeout=5
                )
            try:
                connection.row_factory = sqlite3.Row
                connection.execute("PRAGMA foreign_keys = ON")
                if initialize:
                    connection.executescript(_SCHEMA + iam_review.REVIEW_SCHEMA)
                with connection:
                    connection.execute("BEGIN IMMEDIATE" if write else "BEGIN")
                    yield connection
            finally:
                connection.close()
        except (sqlite3.Error, OSError) as exc:
            raise AuditStoreError("Local audit database unavailable") from exc

    def initialize(self, realm: str, realm_id: str, source: str, start_ms: int) -> None:
        with self._connect(write=True, initialize=True) as connection:
            connection.execute(
                "INSERT OR IGNORE INTO audit_progress VALUES (1, ?, ?, ?, ?, ?, NULL, NULL, NULL, 'new', 0)",
                (realm, source, realm_id, start_ms, start_ms - 1),
            )
            current = connection.execute(
                "SELECT realm, source, realm_id, audit_start_ms FROM audit_progress"
            ).fetchone()
            if tuple(current) != (realm, source, realm_id, start_ms):
                raise AuditStoreError("Existing audit database is bound to another source or start")
            self._migrate_cases(connection)

    @staticmethod
    def _migrate_cases(connection: sqlite3.Connection) -> None:
        if connection.execute("PRAGMA user_version").fetchone()[0] == 0:
            iam_review.backfill(connection)
            connection.execute("PRAGMA user_version = 1")

    def prepare_cases(self) -> None:
        if self.path.is_file():
            with self._connect(write=True, initialize=True) as connection:
                self._migrate_cases(connection)

    def begin(self, cutoff_ms: int, attempt_ms: int) -> tuple[int, int, int] | None:
        with self._connect(write=True) as connection:
            state = connection.execute("SELECT * FROM audit_progress").fetchone()
            checkpoint = state["checkpoint_ms"]
            end = min(cutoff_ms, checkpoint + WINDOW_MS)
            if end <= checkpoint:
                return None
            serial = state["serial"] + 1
            connection.execute(
                """UPDATE audit_progress SET pending_from_ms = ?, pending_until_ms = ?,
                last_attempt_ms = ?, last_status = 'running', serial = ?""",
                (checkpoint + 1, end, attempt_ms, serial),
            )
            return serial, max(state["audit_start_ms"], checkpoint + 1 - OVERLAP_MS), end

    def fail(self, serial: int) -> None:
        with self._connect(write=True) as connection:
            connection.execute(
                "UPDATE audit_progress SET last_status = 'pending' WHERE serial = ?", (serial,)
            )

    def apply(self, window: tuple[int, int, int], raw: list[dict], baseline: dict) -> None:
        serial, start, end = window
        policy, encoded, digest = baseline_snapshot(baseline["tenant"], baseline)
        with self._connect(write=True) as connection:
            state = connection.execute("SELECT * FROM audit_progress").fetchone()
            if state["serial"] != serial or state["last_status"] != "running":
                raise AuditStoreError("Audit attempt was superseded")
            realm_id = state["realm_id"]
            present = set()
            new_events = 0
            for row in raw:
                source_id, when = row.get("id"), row.get("time")
                if (
                    not isinstance(source_id, str)
                    or not source_id
                    or type(when) is not int
                    or not start <= when <= end
                    or source_id in present
                    or row.get("realmId") != realm_id
                ):
                    raise AuditStoreError("Source violated the closed audit window")
                present.add(source_id)
                status, events = project_admin_event(row, realm_id)
                new_events += self._attach(
                    connection,
                    source_id,
                    when,
                    status,
                    events,
                    policy,
                    encoded,
                    digest,
                )
            old = {
                row["id"]
                for row in connection.execute(
                    "SELECT id FROM native_events WHERE time_ms BETWEEN ? AND ?", (start, end)
                )
            }
            if old - present:
                raise AuditStoreError("Previously observed source events disappeared")
            if new_events:
                connection.execute("DELETE FROM audit_reconciliation")
            connection.execute(
                """UPDATE audit_progress SET checkpoint_ms = ?, pending_from_ms = NULL,
                pending_until_ms = NULL, last_status = 'ok'""",
                (end,),
            )

    @staticmethod
    def _attach(connection, source_id, when, status, events, policy, encoded, digest) -> bool:
        safe_projection = json.dumps(
            [status, when, sorted(events, key=lambda row: row["uid"])],
            ensure_ascii=False,
            sort_keys=True,
        )
        fingerprint = hashlib.sha256(safe_projection.encode()).hexdigest()
        previous = connection.execute(
            "SELECT fingerprint FROM native_events WHERE id = ?", (source_id,)
        ).fetchone()
        if previous is not None:
            if previous["fingerprint"] != fingerprint:
                raise AuditStoreError("An existing native event changed its projection")
            connection.execute(
                "UPDATE native_events SET replays = replays + 1 WHERE id = ?", (source_id,)
            )
            return False
        connection.execute(
            "INSERT INTO native_events (id, time_ms, disposition, fingerprint) VALUES (?, ?, ?, ?)",
            (source_id, when, status, fingerprint),
        )
        if events:
            connection.execute(
                "INSERT OR IGNORE INTO audit_policies VALUES (?, ?)", (digest, encoded)
            )
        for row in events:
            result, _ = evaluate_baseline(
                row["operation"], row["subject"], policy["objects"].get(row["object"])
            )
            connection.execute(
                """INSERT INTO audit_receipts VALUES (
                :uid, :native_id, :actor, :subject, :object, :role_name, :time_ms, :operation,
                :state, :policy_version, :policy_sha256)""",
                {
                    **row,
                    "state": result,
                    "policy_version": policy["version"],
                    "policy_sha256": digest,
                },
            )
            if result in ("REVIEW", "UNMAPPED") and row["operation"] == "grant":
                iam_review.enqueue(connection, row["uid"])

        return True

    def reconcile(self, manifest: list[dict], native: list[dict]) -> dict:
        """Compare completed lab operations with an independent source read and stored receipts."""

        def key(row):
            return row["actor"], row["subject"], row["object"], row["operation"]

        expected = Counter(key(row) for row in manifest)
        with self._connect(write=True) as connection:
            realm_id = connection.execute("SELECT realm_id FROM audit_progress").fetchone()[
                "realm_id"
            ]
            mapped = [item for raw in native for item in project_admin_event(raw, realm_id)[1]]
            observed = Counter(key(row) for row in mapped)
            receipt_ids = {
                (row["native_id"], row["uid"]): key(row)
                for row in connection.execute(
                    "SELECT native_id, uid, actor, subject, object, operation FROM audit_receipts"
                )
            }
            expected_receipts = {(row["native_id"], row["uid"]): key(row) for row in mapped}
            matched = sum(receipt_ids.get(ref) == value for ref, value in expected_receipts.items())
            summary = {
                "expected": expected.total(),
                "native": observed.total(),
                "receipts": matched,
                "missing_expected": (expected - observed).total(),
                "missing_receipts": len(expected_receipts) - matched,
                "extra_native": (observed - expected).total(),
            }
            connection.execute(
                "INSERT OR REPLACE INTO audit_reconciliation VALUES (1, ?)", (json.dumps(summary),)
            )
            return summary

    def snapshot(self) -> dict:
        if not self.path.is_file():
            return {"available": False}
        with self._connect() as connection:
            state = dict(connection.execute("SELECT * FROM audit_progress").fetchone())
            state.pop("serial")
            state.pop("singleton")
            state.pop("realm_id")
            totals = dict(
                connection.execute(
                    """SELECT COUNT(*) AS native,
                COUNT(CASE WHEN disposition = 'mapped' THEN 1 END) AS mapped,
                COUNT(CASE WHEN disposition = 'failed' THEN 1 END) AS failed,
                COUNT(CASE WHEN disposition = 'unmapped' THEN 1 END) AS unmapped,
                COALESCE(SUM(replays), 0) AS replays FROM native_events"""
                ).fetchone()
            )
            totals["receipts"] = connection.execute(
                "SELECT COUNT(*) FROM audit_receipts"
            ).fetchone()[0]
            recent = connection.execute(
                f"SELECT {RECEIPT_COLUMNS} FROM audit_receipts ORDER BY time_ms DESC, uid LIMIT 24"
            )
            reconciliation = connection.execute(
                "SELECT summary FROM audit_reconciliation"
            ).fetchone()
            return {
                "available": True,
                **state,
                "totals": totals,
                "recent": [dict(row) for row in recent],
                "reconciliation": json.loads(reconciliation[0]) if reconciliation else None,
            }

    def read_history(self, grant_uid: str) -> dict | None:
        if not self.path.is_file():
            return None
        with self._connect() as connection:
            return self._read_history(connection, grant_uid)

    @staticmethod
    def _read_history(connection: sqlite3.Connection, grant_uid: str) -> dict | None:
        grant = connection.execute(
            f"SELECT {RECEIPT_COLUMNS} FROM audit_receipts WHERE uid = ? AND operation = 'grant'",
            (grant_uid,),
        ).fetchone()
        if grant is None:
            return None
        progress = connection.execute("SELECT * FROM audit_progress").fetchone()
        cutoff = progress["checkpoint_ms"]
        params = {
            "start": grant["time_ms"],
            "end": cutoff,
            "subject": grant["subject"],
            "object": grant["object"],
            "uid": grant_uid,
        }
        candidates = connection.execute(
            f"""SELECT {RECEIPT_COLUMNS} FROM audit_receipts
                WHERE time_ms BETWEEN :start AND :end AND uid != :uid
                AND (subject = :subject OR object = :object)
                ORDER BY time_ms, uid LIMIT 65""",
            params,
        )
        unparsed = connection.execute(
            """SELECT 1 FROM native_events WHERE disposition = 'unmapped'
                AND time_ms BETWEEN ? AND ? LIMIT 1""",
            (grant["time_ms"], cutoff),
        ).fetchone()
        return {
            "grant": dict(grant),
            "covered_through_ms": cutoff,
            "complete": progress["last_status"] == "ok" and unparsed is None,
            "candidates": [dict(row) for row in candidates],
        }

    def cases(self) -> dict:
        if not self.path.is_file():
            return {"available": False}
        with self._connect() as connection:
            return {"available": True, **iam_review.list_cases(connection)}

    def _review_evidence(self, connection, uid):
        evidence = investigate_iam_audit(lambda key: self._read_history(connection, key), uid)
        progress = connection.execute(
            "SELECT pending_from_ms, pending_until_ms FROM audit_progress"
        ).fetchone()
        evidence.update(dict(progress))
        encoded = json.dumps(
            evidence, ensure_ascii=False, sort_keys=True, separators=(",", ":"), allow_nan=False
        )
        return evidence, hashlib.sha256(encoded.encode()).hexdigest()

    def case(self, uid: str) -> dict:
        if not self.path.is_file():
            raise iam_review.CaseNotFound("Audit case not found")
        with self._connect() as connection:
            record = iam_review.detail(connection, uid)
            if record is None:
                raise iam_review.CaseNotFound("Audit case not found")
            current, stamp = self._review_evidence(connection, uid)
            return {"case": record, "current": current, "evidence_sha256": stamp}

    def save_case(
        self, uid: str, version: int, state: str, note: str, evidence_sha256: str
    ) -> dict:
        if not self.path.is_file():
            raise iam_review.CaseNotFound("Audit case not found")
        with self._connect(write=True) as connection:
            if iam_review.detail(connection, uid) is None:
                raise iam_review.CaseNotFound("Audit case not found")
            current, stamp = self._review_evidence(connection, uid)
            if evidence_sha256 != stamp:
                raise iam_review.CaseConflict("The source evidence changed. Refresh before saving.")
            record = iam_review.save(connection, uid, version, state, note, current)
            return {"case": record, "current": current, "evidence_sha256": stamp}
