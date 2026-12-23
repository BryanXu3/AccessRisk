"""Narrow PostgreSQL 17 CSV and JSON log intake for the disposable V3 single-table fixture."""

from __future__ import annotations

import argparse
import csv
import hashlib
import json
import re
import sqlite3
import time
from datetime import UTC, datetime, timedelta
from pathlib import Path

DATABASE = "postgres"
ROLE = "accessrisk_reader"
ASSET = "public.customer_records"
NORMALIZED_ASSET = "asset:finance_totals"
DENIED_MESSAGE = f"permission denied for table {ASSET.split('.', 1)[1]}"
EPOCH = datetime(1970, 1, 1, tzinfo=UTC)
MILLISECOND = timedelta(milliseconds=1)
IDENTIFIER = re.compile(r"[a-z0-9][a-z0-9_-]{0,63}\Z")
REQUEST = re.compile(r"[0-9a-f]{32}\Z")
SESSION = re.compile(r"[0-9a-f]+\.[0-9a-f]+\Z")
SUBJECT = re.compile(r"user:[0-9a-f]{8}(?:-[0-9a-f]{4}){3}-[0-9a-f]{12}\Z")
SQLSTATE = re.compile(r"[0-9A-Z]{5}\Z")
VERIFIED_BINDINGS = ("verified_locator", "verified_marker")
OUTCOMES = {
    ("relation_select", "00000"): "read",
    ("insufficient_privilege", "42501"): "denied",
}


def now_ms() -> int:
    return time.time_ns() // 1_000_000


def _timestamp_ms(raw: str) -> int:
    return (datetime.fromisoformat(raw.removesuffix(" UTC") + "+00:00") - EPOCH) // MILLISECOND


CSV_COLUMNS = {
    "timestamp": 0,
    "user": 1,
    "dbname": 2,
    "pid": 3,
    "session_id": 5,
    "line_num": 6,
    "error_severity": 11,
    "state_code": 12,
    "message": 13,
    "application_name": 22,
    "backend_type": 23,
}


def _csv_fields(row: list[str]) -> dict:
    return {name: row[index] for name, index in CSV_COLUMNS.items()} if len(row) == 26 else {}


def _native_event(row: dict) -> tuple | None:
    if (
        row.get("user") != ROLE
        or row.get("dbname") != DATABASE
        or row.get("backend_type") != "client backend"
    ):
        return None
    app = row.get("application_name", "")
    if not app.startswith("accessrisk:") or not REQUEST.fullmatch(app[11:]):
        return None
    session, pid, line = row.get("session_id", ""), str(row.get("pid")), str(row.get("line_num"))
    if not SESSION.fullmatch(session) or not pid.isascii() or not pid.isdecimal():
        return None
    if not line.isascii() or not line.isdecimal():
        return None
    severity, state, message = (
        row.get(key, "") for key in ("error_severity", "state_code", "message")
    )
    if (severity, state, message) == ("ERROR", "42501", DENIED_MESSAGE):
        kind = "insufficient_privilege"
    elif severity == "LOG" and message.startswith("AUDIT: "):
        audit = next(csv.reader([message[7:]], strict=True), ())
        if (
            len(audit) < 7
            or audit[0] != "SESSION"
            or audit[3:7]
            != [
                "READ",
                "SELECT",
                "TABLE",
                ASSET,
            ]
        ):
            return None
        kind = "relation_select"
    else:
        return None
    return session, int(line), int(pid), app[11:], _timestamp_ms(row["timestamp"]), kind


class _LogLines:
    def __init__(self, handle):
        self.handle = handle
        self.partial = False

    def __iter__(self):
        return self

    def __next__(self):
        line = self.handle.readline()
        if not line:
            raise StopIteration
        if not line.endswith(b"\n"):
            self.partial = True
            raise StopIteration
        return line.decode("utf-8")


def _checkpoint_hash(handle, offset: int) -> str:
    start = max(0, offset - 256)
    handle.seek(start)
    return hashlib.sha256(handle.read(offset - start)).hexdigest()


def ingest(database: Path, paths: list[Path], *, source: str = "v3_fixture") -> dict:
    """Import completed CSV or JSON records and update each checkpoint in the same transaction."""
    if not IDENTIFIER.fullmatch(source):
        raise ValueError("invalid source identifier")
    if any(path.suffix not in (".csv", ".json") for path in paths):
        raise ValueError("logs must use the native .csv or .json suffix")
    names = [path.name for path in paths]
    if len(names) != len(set(names)):
        raise ValueError("log filenames must be unique within one source")

    database.parent.mkdir(parents=True, exist_ok=True)
    with sqlite3.connect(database) as connection:
        connection.executescript("""
            CREATE TABLE IF NOT EXISTS postgres_cursor (
                source TEXT, filename TEXT, offset INTEGER, tail_hash TEXT,
                PRIMARY KEY (source, filename)
            );
            CREATE TABLE IF NOT EXISTS postgres_event (
                source TEXT, session TEXT, line INTEGER, pid INTEGER, request_id TEXT,
                occurred_ms INTEGER, kind TEXT, seen_ms INTEGER,
                PRIMARY KEY (source, session, line)
            );
            CREATE INDEX IF NOT EXISTS postgres_event_request
                ON postgres_event (source, request_id);
        """)
        connection.execute("BEGIN IMMEDIATE")
        added = 0
        checkpoints = {}
        for path in sorted(paths):
            saved = connection.execute(
                "SELECT offset, tail_hash FROM postgres_cursor WHERE source=? AND filename=?",
                (source, path.name),
            ).fetchone()
            with path.open("rb") as handle:
                offset = 0
                if saved and _checkpoint_hash(handle, saved[0]) == saved[1]:
                    offset = saved[0]
                handle.seek(offset)
                lines = _LogLines(handle)
                rows = (
                    map(json.loads, lines)
                    if path.suffix == ".json"
                    else map(_csv_fields, csv.reader(lines, strict=True))
                )
                while True:
                    try:
                        row = next(rows)
                    except StopIteration:
                        break
                    except csv.Error as error:
                        if lines.partial or str(error) == "unexpected end of data":
                            break
                        raise ValueError("invalid PostgreSQL CSV record") from None
                    except json.JSONDecodeError:
                        raise ValueError("invalid PostgreSQL JSON record") from None
                    if lines.partial:
                        break
                    offset = handle.tell()
                    if not isinstance(row, dict):
                        raise TypeError("PostgreSQL log entry must be an object")
                    event = _native_event(row)
                    if event:
                        inserted = connection.execute(
                            """INSERT INTO postgres_event VALUES (?,?,?,?,?,?,?,?)
                               ON CONFLICT(source, session, line) DO NOTHING""",
                            (source, *event, now_ms()),
                        ).rowcount
                        if not inserted:
                            retained = connection.execute(
                                """SELECT session, line, pid, request_id, occurred_ms, kind
                                   FROM postgres_event WHERE source=? AND session=? AND line=?""",
                                (source, *event[:2]),
                            ).fetchone()
                            if retained != event:
                                raise ValueError("conflicting PostgreSQL event identity")
                        added += inserted
                connection.execute(
                    """INSERT INTO postgres_cursor VALUES (?,?,?,?)
                       ON CONFLICT(source, filename) DO UPDATE
                       SET offset=excluded.offset, tail_hash=excluded.tail_hash""",
                    (source, path.name, offset, _checkpoint_hash(handle, offset)),
                )
                checkpoints[path.name] = offset
        total = connection.execute(
            "SELECT COUNT(*) FROM postgres_event WHERE source=?",
            (source,),
        ).fetchone()[0]
    return {"added": added, "total": total, "checkpoints": checkpoints}


def _clock(value) -> bool:
    return type(value) is int and 0 < value <= 9_007_199_254_740_991


def _positive_integer(value) -> bool:
    return type(value) is int and value > 0


def _scoped_evidence(row, request) -> bool:
    return (
        isinstance(row, dict)
        and row.get("request_id") == request
        and row.get("db_role") == ROLE
        and row.get("asset") == ASSET
    )


def _matches_binding(binding, source, audit) -> bool:
    session, line, pid = audit[:3]
    return (
        isinstance(binding, dict)
        and binding.get("source") == source
        and binding.get("session") == session
        and _positive_integer(binding.get("pid"))
        and binding["pid"] == pid
        and _positive_integer(binding.get("line"))
        and binding["line"] == line
    )


def reconcile(
    database: Path,
    evidence: dict,
    *,
    source: str = "v3_fixture",
    require_audit_binding: bool = False,
) -> dict:
    """Join trusted requests with receipts, scoped audit events and independent probes."""
    case_id, subject, request = (evidence[key] for key in ("id", "subject", "request_id"))
    if not all(
        isinstance(value, str) and pattern.fullmatch(value)
        for value, pattern in (
            (case_id, IDENTIFIER),
            (subject, SUBJECT),
            (request, REQUEST),
            (source, IDENTIFIER),
        )
    ):
        raise ValueError("invalid fixture evidence identity")
    started = evidence["started_ms"]
    if not _clock(started):
        raise ValueError("invalid request timestamp")
    if evidence.get("asset", ASSET) != ASSET or evidence.get("db_role", ROLE) != ROLE:
        raise ValueError("request falls outside the fixture scope")
    receipt = evidence.get("receipt")
    probe = evidence.get("privilege")
    with sqlite3.connect(database) as connection:
        # A request marker is single-use in its source. A receipt cannot resolve marker reuse.
        rows = connection.execute(
            """SELECT session, line, pid, occurred_ms, kind, seen_ms FROM postgres_event
               WHERE source=? AND request_id=? LIMIT 2""",
            (source, request),
        ).fetchall()
    receipt_verified = (
        _scoped_evidence(receipt, request)
        and receipt.get("subject") == subject
        and isinstance(receipt.get("session"), str)
        and SESSION.fullmatch(receipt["session"]) is not None
        and _positive_integer(receipt.get("pid"))
        and _clock(receipt.get("finished_ms"))
        and receipt["finished_ms"] >= started
        and isinstance(receipt.get("sqlstate"), str)
        and SQLSTATE.fullmatch(receipt["sqlstate"]) is not None
    )
    outcome = "unknown"
    audit = rows[0] if len(rows) == 1 else None
    if len(rows) > 1:
        status = "duplicate_audit"
    elif audit is None:
        status = "missing_audit"
    elif audit[3] < started or (receipt_verified and audit[3] > receipt["finished_ms"]):
        audit, status = None, "audit_outside_request"
    elif require_audit_binding and "audit_binding" not in evidence:
        audit, status = None, "missing_binding"
    elif "audit_binding" in evidence and not _matches_binding(
        evidence["audit_binding"], source, audit
    ):
        audit, status = None, "binding_mismatch"
    elif receipt is None:
        status = "missing_receipt"
    elif not receipt_verified:
        audit, status = None, "receipt_mismatch"
    elif audit[0] != receipt["session"] or audit[2] != receipt["pid"]:
        audit, status = None, "connection_mismatch"
    else:
        outcome = OUTCOMES.get((audit[4], receipt["sqlstate"]), "unknown")
        status = "verified_locator" if "audit_binding" in evidence else "verified_marker"
        if outcome == "unknown":
            status = "outcome_mismatch"

    observed = audit[3] if audit else now_ms()
    privilege = "unknown"
    if (
        _scoped_evidence(probe, request)
        and _clock(probe.get("observed_ms"))
        and started <= probe["observed_ms"] <= observed
        and (not receipt_verified or probe["observed_ms"] <= receipt["finished_ms"])
        and type(probe.get("allowed")) is bool
    ):
        privilege = "allowed" if probe["allowed"] else "denied"
    return {
        "id": case_id,
        "subject": subject,
        "asset": NORMALIZED_ASSET,
        "request_id": request,
        "db_role": ROLE,
        "occurred_ms": audit[3] if audit else started,
        "seen_ms": audit[5] if audit else max(started, observed),
        "db_outcome": outcome,
        "db_permission": privilege,
        "audit_ref": f"postgres:{source}:{audit[0]}:{audit[1]}" if audit else None,
        "receipt_ref": f"app-receipt:{request}" if receipt_verified else None,
        "privilege_ref": f"postgres-table-privilege:{request}" if privilege != "unknown" else None,
        "details": {
            "audit_kind": audit[4] if audit else None,
            "relation": ASSET,
            "receipt_sqlstate": receipt["sqlstate"]
            if receipt_verified and receipt["sqlstate"] in ("00000", "42501")
            else None,
            "receipt_finished_ms": receipt["finished_ms"] if receipt_verified else None,
            "privilege_observed_ms": probe["observed_ms"] if privilege != "unknown" else None,
            "request_binding_status": status,
        },
    }


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--database", required=True, type=Path)
    parser.add_argument("--source", default="v3_fixture")
    parser.add_argument("--evidence", type=Path, help="Trusted fixture JSON with a cases array")
    parser.add_argument(
        "--require-audit-binding",
        action="store_true",
        help="Require a trusted native audit locator for a request to be linked",
    )
    parser.add_argument("logs", type=Path, nargs="+")
    args = parser.parse_args()
    result = ingest(args.database, args.logs, source=args.source)
    if args.evidence:
        evidence = json.loads(args.evidence.read_text())
        result["cases"] = [
            reconcile(
                args.database,
                case,
                source=args.source,
                require_audit_binding=args.require_audit_binding,
            )
            for case in evidence["cases"]
        ]
    print(json.dumps(result, indent=2))


if __name__ == "__main__":
    main()
