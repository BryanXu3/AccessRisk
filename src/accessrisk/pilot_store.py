"""Tenant-scoped receipts and read-only entitlement evidence for the shadow pilot."""

import hashlib
import json
import re
import sqlite3
from collections.abc import Iterator
from contextlib import contextmanager
from datetime import UTC, datetime
from pathlib import Path

_TIMESTAMP = re.compile(
    r"(?P<instant>[0-9]{4}-[0-9]{2}-[0-9]{2}T[0-9]{2}:[0-9]{2}:[0-9]{2})"
    r"(?:\.(?P<fraction>[0-9]{1,9}))?(?P<zone>Z|[+-](?:[01][0-9]|2[0-3]):[0-5][0-9])"
)

_SCHEMA = """
CREATE TABLE IF NOT EXISTS pilot_policies (
    tenant TEXT NOT NULL,
    sha256 TEXT NOT NULL,
    document TEXT NOT NULL,
    PRIMARY KEY (tenant, sha256)
);
CREATE TABLE IF NOT EXISTS pilot_receipts (
    receipt_id INTEGER PRIMARY KEY,
    tenant TEXT NOT NULL,
    source TEXT NOT NULL,
    uid TEXT NOT NULL,
    occurred_at TEXT NOT NULL,
    subject TEXT NOT NULL,
    object TEXT NOT NULL,
    operation TEXT NOT NULL CHECK (operation IN ('grant', 'revoke')),
    state TEXT NOT NULL CHECK (state IN ('AUTHORIZED', 'REVIEW', 'UNMAPPED', 'REVOKED')),
    reason TEXT NOT NULL,
    anchor_owner TEXT,
    anchor_classification TEXT,
    policy_version TEXT NOT NULL,
    policy_sha256 TEXT NOT NULL,
    duplicates INTEGER NOT NULL DEFAULT 0 CHECK (duplicates >= 0),
    UNIQUE (tenant, source, uid)
);
CREATE INDEX IF NOT EXISTS pilot_receipts_tenant ON pilot_receipts (tenant, receipt_id);
CREATE INDEX IF NOT EXISTS pilot_receipts_edge
ON pilot_receipts (tenant, subject, object, occurred_at);
"""


class PilotError(ValueError):
    """The pilot request or store could not be processed."""


class PilotConflict(PilotError):
    """A producer reused a scoped event ID with a different normalized body."""


class PilotUnavailable(RuntimeError):
    """Retryable storage failure, independent of the input event contract."""


def _label(value: object, field: str) -> str:
    if (
        not isinstance(value, str)
        or not value
        or value.strip() != value
        or any(ord(char) < 32 or ord(char) == 127 for char in value)
    ):
        raise PilotError(f"{field} must be a nonempty string without surrounding whitespace")
    try:
        value.encode("utf-8")
    except UnicodeError as exc:
        raise PilotError(f"{field} must be valid UTF-8") from exc
    return value


def _fields(value: object, expected: set[str], name: str) -> dict:
    if not isinstance(value, dict) or value.keys() != expected:
        raise PilotError(f"{name} must contain exactly {', '.join(sorted(expected))}")
    return value


def validate_baseline(tenant: str, value: object) -> dict:
    baseline = _fields(value, {"tenant", "version", "objects"}, "baseline")
    if _label(baseline["tenant"], "baseline tenant") != tenant:
        raise PilotError("Baseline tenant must match the request tenant")
    version = _label(baseline["version"], "baseline version")
    if not isinstance(baseline["objects"], dict):
        raise PilotError("Baseline objects must be an object map")
    objects = {}
    for key, raw_anchor in baseline["objects"].items():
        object_id = _label(key, "baseline object ID")
        anchor = _fields(raw_anchor, {"owner", "classification", "allowed_subjects"}, "anchor")
        if not isinstance(anchor["allowed_subjects"], list):
            raise PilotError("Anchor allowed_subjects must be a list")
        subjects = [_label(subject, "allowed subject") for subject in anchor["allowed_subjects"]]
        if len(set(subjects)) != len(subjects):
            raise PilotError("Anchor allowed_subjects must contain unique subjects")
        objects[object_id] = {
            "owner": _label(anchor["owner"], "anchor owner"),
            "classification": _label(anchor["classification"], "anchor classification"),
            "allowed_subjects": sorted(subjects),
        }
    return {"tenant": tenant, "version": version, "objects": objects}


def _event(value: object) -> dict:
    event = _fields(value, {"uid", "occurred_at", "subject", "object", "operation"}, "event")
    uid, subject, object_id, operation = (
        _label(event[field], field) for field in ("uid", "subject", "object", "operation")
    )
    if operation not in {"grant", "revoke"}:
        raise PilotError("Event operation must be grant or revoke")
    match = _TIMESTAMP.fullmatch(_label(event["occurred_at"], "occurred_at"))
    if match is None:
        raise PilotError("Event occurred_at must be an ISO timestamp with a timezone")
    try:
        seconds = datetime.fromisoformat(match["instant"] + match["zone"]).astimezone(UTC)
    except (ValueError, OverflowError) as exc:
        raise PilotError("Event occurred_at is invalid") from exc
    fraction = (match["fraction"] or "").ljust(9, "0")
    timestamp = f"{seconds.replace(tzinfo=None).isoformat()}.{fraction}Z"
    return {
        "uid": uid,
        "occurred_at": timestamp,
        "subject": subject,
        "object": object_id,
        "operation": operation,
    }


def baseline_snapshot(tenant: str, value: object) -> tuple[dict, str, str]:
    policy = validate_baseline(tenant, value)
    document = json.dumps(policy, ensure_ascii=False, sort_keys=True, separators=(",", ":"))
    return policy, document, hashlib.sha256(document.encode()).hexdigest()


def evaluate_baseline(operation: str, subject: str, anchor: dict | None) -> tuple[str, str]:
    if operation == "revoke":
        return "REVOKED", "Revocation observed in the producer event."
    if anchor is None:
        return "UNMAPPED", "The object has no anchor in this tenant's baseline."
    if subject in anchor["allowed_subjects"]:
        return "AUTHORIZED", "The subject is listed in the object's baseline."
    return "REVIEW", "The grant is outside the object's baseline allowlist."


class PilotStore:
    def __init__(self, path: Path):
        self.path = path

    def initialize(self) -> None:
        with self._connect(write=True):
            pass

    @contextmanager
    def _connect(self, *, write: bool = False) -> Iterator[sqlite3.Connection]:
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
                if write:
                    connection.executescript(_SCHEMA)
                with connection:
                    connection.execute("BEGIN IMMEDIATE" if write else "BEGIN")
                    yield connection
            finally:
                connection.close()
        except (OSError, sqlite3.Error) as exc:
            raise PilotUnavailable("Could not access the pilot store") from exc

    def ingest(self, *, tenant: str, source: str, events: list[dict], baseline: dict) -> dict:
        tenant = _label(tenant, "tenant")
        source = _label(source, "source")
        policy, policy_json, policy_sha256 = baseline_snapshot(tenant, baseline)
        if not isinstance(events, list) or not events:
            raise PilotError("Events must be a nonempty list")
        normalized = [_event(event) for event in events]

        accepted = replayed = 0
        with self._connect(write=True) as connection:
            for event in normalized:
                previous = connection.execute(
                    """SELECT occurred_at, subject, object, operation
                    FROM pilot_receipts WHERE tenant = ? AND source = ? AND uid = ?""",
                    (tenant, source, event["uid"]),
                ).fetchone()
                if previous is not None:
                    if any(previous[field] != event[field] for field in dict(previous)):
                        raise PilotConflict("The scoped event ID already has a different body")
                    connection.execute(
                        """UPDATE pilot_receipts SET duplicates = duplicates + 1
                        WHERE tenant = ? AND source = ? AND uid = ?""",
                        (tenant, source, event["uid"]),
                    )
                    replayed += 1
                    continue

                anchor = policy["objects"].get(event["object"])
                state, reason = evaluate_baseline(event["operation"], event["subject"], anchor)
                if accepted == 0:
                    connection.execute(
                        "INSERT OR IGNORE INTO pilot_policies VALUES (?, ?, ?)",
                        (tenant, policy_sha256, policy_json),
                    )
                connection.execute(
                    """INSERT INTO pilot_receipts (
                        tenant, source, uid, occurred_at, subject, object, operation, state,
                        reason, anchor_owner, anchor_classification, policy_version, policy_sha256
                    ) VALUES (
                        :tenant, :source, :uid, :occurred_at, :subject, :object, :operation, :state,
                        :reason, :anchor_owner, :anchor_classification, :policy_version, :policy_sha256
                    )""",
                    {
                        **event,
                        "tenant": tenant,
                        "source": source,
                        "state": state,
                        "reason": reason,
                        "anchor_owner": anchor["owner"] if anchor else None,
                        "anchor_classification": anchor["classification"] if anchor else None,
                        "policy_version": policy["version"],
                        "policy_sha256": policy_sha256,
                    },
                )
                accepted += 1
        return {"accepted": accepted, "replayed": replayed}

    def snapshot(self, tenant: str) -> dict:
        tenant = _label(tenant, "tenant")
        if not self.path.is_file():
            return {
                "events": 0,
                "duplicates": 0,
                "findings": 0,
                "edges": 0,
                "edge_conflicts": 0,
                "recent": [],
            }
        with self._connect() as connection:
            return self._snapshot(connection, tenant)

    def policy_document(self, tenant: str, digest: str) -> dict | None:
        with self._connect() as connection:
            row = connection.execute(
                "SELECT document FROM pilot_policies WHERE tenant = ? AND sha256 = ?",
                (_label(tenant, "tenant"), digest),
            ).fetchone()
        return json.loads(row["document"]) if row else None

    @staticmethod
    def _snapshot(connection: sqlite3.Connection, tenant: str) -> dict:
        totals = connection.execute(
            """SELECT COUNT(*) AS events, COALESCE(SUM(duplicates), 0) AS duplicates,
            COUNT(CASE WHEN state IN ('REVIEW', 'UNMAPPED') THEN 1 END) AS findings
            FROM pilot_receipts WHERE tenant = ?""",
            (tenant,),
        ).fetchone()
        edge_totals = connection.execute(
            """WITH latest AS (
                SELECT subject, object, MAX(occurred_at) AS occurred_at
                FROM pilot_receipts WHERE tenant = :tenant GROUP BY subject, object
            ),
            edge_states AS (
                SELECT MIN(r.operation) AS first_operation, MAX(r.operation) AS last_operation
                FROM latest JOIN pilot_receipts r USING (subject, object, occurred_at)
                WHERE r.tenant = :tenant GROUP BY latest.subject, latest.object
            )
            SELECT COUNT(CASE WHEN last_operation = 'grant' THEN 1 END) AS edges,
            COUNT(CASE WHEN first_operation <> last_operation THEN 1 END) AS edge_conflicts
            FROM edge_states""",
            {"tenant": tenant},
        ).fetchone()
        rows = connection.execute(
            """SELECT uid, tenant, source, occurred_at, subject, object, operation, state,
            reason, anchor_owner, anchor_classification, policy_version, policy_sha256
            FROM pilot_receipts WHERE tenant = ? ORDER BY receipt_id DESC LIMIT 20""",
            (tenant,),
        )
        recent = []
        for row in rows:
            receipt = dict(row)
            owner = receipt.pop("anchor_owner")
            classification = receipt.pop("anchor_classification")
            receipt["anchor"] = (
                None
                if owner is None
                else {
                    "owner": owner,
                    "classification": classification,
                }
            )
            recent.append(receipt)
        return {**dict(totals), **dict(edge_totals), "recent": recent}
