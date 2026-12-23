"""Persist normalized access evidence and append-only case decisions in SQLite."""

import hashlib
import heapq
import json
import re
import sqlite3
from collections import defaultdict, deque
from collections.abc import Callable, Iterator
from contextlib import closing, contextmanager
from pathlib import Path
from typing import Any

from accessrisk.temporal_access import (
    _SOURCES,
    _WINDOW_MS,
    Record,
    TemporalAccess,
    _identifier,
    _validate,
)

_BATCH_FIELDS = {"batch_id", "tenant", "known_ms", "edges", "accesses", "coverage"}
_COLLECTIONS = {"edges": "edge", "accesses": "access", "coverage": "coverage"}
_CASE_CLASSES = {"coverage_gap", "unexplained_access", "novel_authorized"}
_CLASSIFICATIONS = _CASE_CLASSES | {"blocked", "out_of_scope", "insufficient_history", "expected"}
_REVIEW_STATES = ("open", "follow_up", "reviewed")
_MAX_SQL_INT = 2**63 - 1
MAX_BATCH_RECORDS = 1024
MAX_AFFECTED_ACCESSES = 4096
MAX_EVALUATION_RECORDS = 16384
CASE_PAGE_SIZE = 40
ACCESS_ID = re.compile(r"[A-Za-z0-9_.:-]{1,128}")

_SCHEMA = (
    """CREATE TABLE IF NOT EXISTS access_stream_checkpoints (
        tenant TEXT PRIMARY KEY, known_ms INTEGER NOT NULL
    )""",
    """CREATE TABLE IF NOT EXISTS access_stream_batches (
        tenant TEXT NOT NULL, id TEXT NOT NULL, digest TEXT NOT NULL,
        PRIMARY KEY (tenant, id)
    )""",
    """CREATE TABLE IF NOT EXISTS access_stream_records (
        id TEXT PRIMARY KEY, tenant TEXT NOT NULL, kind TEXT NOT NULL, body TEXT NOT NULL,
        event_ms INTEGER, subject TEXT, outcome TEXT, source TEXT, seen_ms INTEGER NOT NULL
    )""",
    """CREATE INDEX IF NOT EXISTS access_stream_record_time
       ON access_stream_records(tenant, kind, event_ms)""",
    """CREATE INDEX IF NOT EXISTS access_stream_origin_time
       ON access_stream_records(tenant, kind, json_extract(body, '$.src'), event_ms)""",
    """CREATE INDEX IF NOT EXISTS access_stream_destination_time
       ON access_stream_records(tenant, kind, json_extract(body, '$.dst'), event_ms)""",
    """CREATE INDEX IF NOT EXISTS access_stream_subject_time
       ON access_stream_records(tenant, kind, subject, event_ms)""",
    """CREATE INDEX IF NOT EXISTS access_stream_coverage_time
       ON access_stream_records(tenant, kind, source, seen_ms)""",
    """CREATE TABLE IF NOT EXISTS access_stream_cases (
        tenant TEXT NOT NULL, id TEXT NOT NULL, subject TEXT NOT NULL, asset TEXT NOT NULL,
        event_ms INTEGER NOT NULL, classification TEXT NOT NULL, priority INTEGER NOT NULL,
        revision INTEGER NOT NULL, review_version INTEGER NOT NULL, state TEXT NOT NULL,
        semantic_hash TEXT NOT NULL, PRIMARY KEY (tenant, id)
    )""",
    """CREATE TABLE IF NOT EXISTS access_stream_revisions (
        tenant TEXT NOT NULL, id TEXT NOT NULL, revision INTEGER NOT NULL,
        evidence TEXT NOT NULL, sha256 TEXT NOT NULL, PRIMARY KEY (tenant, id, revision)
    )""",
    """CREATE TABLE IF NOT EXISTS access_stream_reviews (
        tenant TEXT NOT NULL, id TEXT NOT NULL, review_version INTEGER NOT NULL,
        revision INTEGER NOT NULL, state TEXT NOT NULL, note TEXT NOT NULL,
        created_at TEXT NOT NULL,
        PRIMARY KEY (tenant, id, review_version)
    )""",
)

_REVIEW_ACTOR_SCHEMA = """CREATE TABLE IF NOT EXISTS access_stream_review_actors (
    tenant TEXT NOT NULL, id TEXT NOT NULL, review_version INTEGER NOT NULL, actor TEXT NOT NULL,
    PRIMARY KEY (tenant, id, review_version),
    FOREIGN KEY (tenant, id, review_version)
        REFERENCES access_stream_reviews(tenant, id, review_version)
)"""


_EXPORT_SCHEMA = """CREATE TABLE IF NOT EXISTS access_stream_exports (
    export_id INTEGER PRIMARY KEY, tenant TEXT NOT NULL, id TEXT NOT NULL,
    actor TEXT NOT NULL, exported_at TEXT NOT NULL, evidence TEXT NOT NULL, sha256 TEXT NOT NULL,
    FOREIGN KEY (tenant, id) REFERENCES access_stream_cases(tenant, id)
)"""


class StreamConflict(Exception):
    """A checkpoint, identity, or review version conflicts with durable state."""


class StreamNotFound(Exception):
    """The tenant has no case with the requested identity."""


class StreamIncomplete(Exception):
    """A case cannot be marked reviewed while authorization is unknown."""


class StreamUnavailable(Exception):
    """Storage or the configured evaluation budget prevented the operation."""


def _json(record: Any) -> str:
    return json.dumps(record, sort_keys=True, separators=(",", ":"), ensure_ascii=True)


def _digest(body: str) -> str:
    return hashlib.sha256(body.encode("utf-8")).hexdigest()


def _validate_identity(value: Any) -> None:
    if not _identifier(value):
        raise ValueError("invalid stream identifier")
    try:
        value.encode("utf-8")
    except UnicodeError as error:
        raise ValueError("invalid stream identifier") from error


def _validate_actor(actor: str) -> None:
    if not isinstance(actor, str) or not actor or "\0" in actor:
        raise ValueError("invalid access evidence actor")
    try:
        actor.encode("utf-8")
    except UnicodeError as error:
        raise ValueError("invalid access evidence actor") from error


def _validate_int(value: Any, minimum: int = 0) -> None:
    if type(value) is not int or not minimum <= value <= _MAX_SQL_INT:
        raise ValueError("invalid stream timestamp or version")


def _semantic_hash(evidence: Record) -> str:
    semantic = {
        key: value
        for key, value in evidence.items()
        if key not in {"known_ms", "coverage_refs", "conflict_refs"}
    }
    coverage = evidence["coverage_refs"]
    coverage_ids = {record["id"] for records in coverage.values() for record in records}
    semantic["coverage_conflicts"] = [
        source
        for source, records in coverage.items()
        if len({record["through_ms"] for record in records}) > 1
    ]
    semantic["conflict_refs"] = [
        record_id for record_id in evidence["conflict_refs"] if record_id not in coverage_ids
    ]
    return _digest(_json(semantic))


class AccessStreamStore:
    """Store per-tenant ingestion checkpoints and frozen case histories."""

    def __init__(self, path: str | Path) -> None:
        self.path = Path(path)

    @contextmanager
    def _connection(
        self, *, write: bool = False, create: bool = False
    ) -> Iterator[sqlite3.Connection]:
        try:
            if create:
                self.path.parent.mkdir(parents=True, exist_ok=True)
            uri = self.path.resolve().as_uri()
            mode = "rwc" if create else "rw" if write else "ro"
            with closing(sqlite3.connect(f"{uri}?mode={mode}", uri=True)) as connection, connection:
                connection.row_factory = sqlite3.Row
                connection.execute("BEGIN IMMEDIATE" if write else "BEGIN")
                yield connection
        except (OSError, sqlite3.Error) as error:
            raise StreamUnavailable("access evidence store is unavailable") from error

    @staticmethod
    def _initialized(connection: sqlite3.Connection) -> bool:
        return (
            connection.execute(
                "SELECT 1 FROM sqlite_schema WHERE type = 'table' AND name = 'access_stream_cases'"
            ).fetchone()
            is not None
        )

    def append(
        self,
        batch: Record,
        *,
        transaction_hook: Callable[[sqlite3.Connection], None] | None = None,
    ) -> Record:
        """Apply a whole normalized batch and advance its tenant checkpoint atomically."""
        if not isinstance(batch, dict) or batch.keys() != _BATCH_FIELDS:
            raise ValueError("invalid stream batch fields")
        tenant, batch_id, known_ms = batch["tenant"], batch["batch_id"], batch["known_ms"]
        _validate_identity(tenant)
        _validate_identity(batch_id)
        _validate_int(known_ms)
        if any(not isinstance(batch[key], list) for key in _COLLECTIONS):
            raise ValueError("stream evidence collections must be lists")
        if sum(len(batch[key]) for key in _COLLECTIONS) > MAX_BATCH_RECORDS:
            raise ValueError(f"stream batch exceeds {MAX_BATCH_RECORDS} records")
        incoming = []
        for key, kind in _COLLECTIONS.items():
            for record in batch[key]:
                _validate(kind, record)
                _validate_identity(record["id"])
                if kind == "access" and not ACCESS_ID.fullmatch(record["id"]):
                    raise ValueError("invalid access event ID")
                if record["tenant"] != tenant:
                    raise ValueError("stream evidence tenant differs from batch tenant")
                for field in ("subject", "asset", "src", "dst"):
                    if field in record:
                        _validate_identity(record[field])
                stamp = record.get("event_ms", record.get("through_ms"))
                _validate_int(stamp)
                _validate_int(record["seen_ms"])
                if record["seen_ms"] > known_ms:
                    raise ValueError("stream evidence is newer than the batch checkpoint")
                incoming.append((kind, record))
        digest = _digest(_json(batch))
        with self._connection(write=True, create=True) as connection:
            for statement in _SCHEMA:
                connection.execute(statement)
            prior_batch = connection.execute(
                "SELECT digest FROM access_stream_batches WHERE tenant = ? AND id = ?",
                (tenant, batch_id),
            ).fetchone()
            if prior_batch:
                if prior_batch["digest"] != digest:
                    raise StreamConflict("stream batch ID already has a different body")
                if transaction_hook is not None:
                    transaction_hook(connection)
                return {"replay": True, "new_records": 0, "recomputed": 0, "new_revisions": 0}
            checkpoint = connection.execute(
                "SELECT known_ms FROM access_stream_checkpoints WHERE tenant = ?", (tenant,)
            ).fetchone()
            prior_known = checkpoint["known_ms"] if checkpoint else -1
            if known_ms < prior_known:
                raise StreamConflict("stream checkpoint moved backward")
            new_records = self._insert_records(connection, incoming, prior_known)
            affected = self._affected(connection, tenant, prior_known, new_records)
            revisions = self._recompute(connection, tenant, known_ms, affected)
            connection.execute(
                "INSERT INTO access_stream_batches VALUES (?, ?, ?)", (tenant, batch_id, digest)
            )
            connection.execute(
                """INSERT INTO access_stream_checkpoints VALUES (?, ?)
                   ON CONFLICT (tenant) DO UPDATE SET known_ms = excluded.known_ms""",
                (tenant, known_ms),
            )
            if transaction_hook is not None:
                transaction_hook(connection)
        return {
            "replay": False,
            "new_records": len(new_records),
            "recomputed": len(affected),
            "new_revisions": revisions,
        }

    @staticmethod
    def _insert_records(
        connection: sqlite3.Connection, incoming: list[tuple[str, Record]], prior_known: int
    ) -> list[tuple[str, Record]]:
        new_records = []
        for kind, record in incoming:
            body = _json(record)
            existing = connection.execute(
                "SELECT kind, body FROM access_stream_records WHERE id = ?", (record["id"],)
            ).fetchone()
            if existing:
                if (kind, body) != tuple(existing):
                    raise StreamConflict("stream evidence ID already has a different body")
                continue
            if record["seen_ms"] <= prior_known:
                raise StreamConflict("new evidence was seen at or before the prior checkpoint")
            connection.execute(
                "INSERT INTO access_stream_records VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)",
                (
                    record["id"],
                    record["tenant"],
                    kind,
                    body,
                    record.get("event_ms"),
                    record.get("subject"),
                    record.get("outcome"),
                    record.get("source"),
                    record["seen_ms"],
                ),
            )
            new_records.append((kind, record))
        return new_records

    @staticmethod
    def _affected(
        connection: sqlite3.Connection,
        tenant: str,
        prior_known: int,
        new_records: list[tuple[str, Record]],
    ) -> dict[str, Record]:
        affected = {record["id"]: record for kind, record in new_records if kind == "access"}
        base = "SELECT body FROM access_stream_records WHERE tenant = ? AND kind = 'access' "
        limit = MAX_AFFECTED_ACCESSES + 1

        def add(query: str, parameters: tuple) -> None:
            for row in connection.execute(base + query + " LIMIT ?", (tenant, *parameters, limit)):
                record = json.loads(row["body"])
                affected[record["id"]] = record
                if len(affected) > MAX_AFFECTED_ACCESSES:
                    raise StreamUnavailable("stream batch exceeds the affected access budget")

        edges = [record for kind, record in new_records if kind == "edge"]
        for subject, event_ms in AccessStreamStore._affected_subjects(connection, tenant, edges):
            add("AND subject = ? AND event_ms >= ?", (subject, event_ms))
        coverage_sources = {record["source"] for kind, record in new_records if kind == "coverage"}
        for source in sorted(coverage_sources):
            cutoff = AccessStreamStore._coverage_state(connection, tenant, source, prior_known)
            current = AccessStreamStore._coverage_state(connection, tenant, source, _MAX_SQL_INT)
            if cutoff[1] != current[1]:
                add("", ())
                return affected
            if cutoff[0] != current[0]:
                old, new = sorted((cutoff[0], current[0]))
                add("AND event_ms > ? AND event_ms <= ?", (old, new))
        for kind, record in new_records:
            if kind == "access" and record["outcome"] == "read":
                event_ms = record["event_ms"]
                add(
                    "AND subject = ? AND event_ms > ? AND event_ms <= ?",
                    (record["subject"], event_ms, min(event_ms + _WINDOW_MS, _MAX_SQL_INT)),
                )
        return affected

    @staticmethod
    def _affected_subjects(
        connection: sqlite3.Connection, tenant: str, edges: list[Record]
    ) -> Iterator[tuple[str, int]]:
        # Follow historic incoming grants as a conservative superset. A past
        # access might use an edge that has since been revoked.
        frontier = [(edge["event_ms"], edge["src"]) for edge in edges]
        heapq.heapify(frontier)
        visited: set[str] = set()
        inspected = 0
        while frontier:
            event_ms, node = heapq.heappop(frontier)
            if node in visited:
                continue
            visited.add(node)
            if node.startswith("user:"):
                yield node, event_ms
                continue
            rows = connection.execute(
                """SELECT json_extract(body, '$.src') AS origin
                   FROM access_stream_records
                   WHERE tenant = ? AND kind = 'edge' AND json_extract(body, '$.dst') = ?
                   AND json_extract(body, '$.operation') = 'add'
                   LIMIT ?""",
                (tenant, node, MAX_EVALUATION_RECORDS - inspected + 1),
            )
            for row in rows:
                inspected += 1
                if inspected > MAX_EVALUATION_RECORDS:
                    raise StreamUnavailable("stream batch exceeds the graph influence budget")
                if row["origin"] not in visited:
                    heapq.heappush(frontier, (event_ms, row["origin"]))

    @staticmethod
    def _coverage_state(
        connection: sqlite3.Connection, tenant: str, source: str, known_ms: int
    ) -> tuple[int, bool]:
        through_ms, conflict, _ = AccessStreamStore._latest_coverage(
            connection, tenant, source, known_ms
        )
        return through_ms, conflict

    @staticmethod
    def _latest_coverage(
        connection: sqlite3.Connection, tenant: str, source: str, known_ms: int
    ) -> tuple[int, bool, int | None]:
        latest = connection.execute(
            """SELECT seen_ms FROM access_stream_records
               WHERE tenant = ? AND kind = 'coverage' AND source = ? AND seen_ms <= ?
               ORDER BY seen_ms DESC LIMIT 1""",
            (tenant, source, known_ms),
        ).fetchone()
        if latest is None:
            return -1, False, None
        rows = connection.execute(
            """SELECT body FROM access_stream_records
               WHERE tenant = ? AND kind = 'coverage' AND source = ? AND seen_ms = ?
               LIMIT ?""",
            (tenant, source, latest["seen_ms"], MAX_EVALUATION_RECORDS + 1),
        )
        through = set()
        for index, row in enumerate(rows):
            if index >= MAX_EVALUATION_RECORDS:
                raise StreamUnavailable("stream batch exceeds the evaluation evidence budget")
            through.add(json.loads(row["body"])["through_ms"])
            if len(through) > 1:
                return -1, True, latest["seen_ms"]
        return through.pop(), False, latest["seen_ms"]

    def _recompute(
        self,
        connection: sqlite3.Connection,
        tenant: str,
        known_ms: int,
        affected: dict[str, Record],
    ) -> int:
        if not affected:
            return 0
        remaining = MAX_EVALUATION_RECORDS - len(affected)

        def context(query: str, parameters: tuple) -> list[Record]:
            nonlocal remaining
            records = [
                json.loads(row["body"])
                for row in connection.execute(query + " LIMIT ?", (*parameters, remaining + 1))
            ]
            remaining -= len(records)
            if remaining < 0:
                raise StreamUnavailable("stream batch exceeds the evaluation evidence budget")
            return records

        latest_event = max(record["event_ms"] for record in affected.values())
        origins = {record["subject"] for record in affected.values()}
        frontier = deque(sorted(origins))
        edges = []
        while frontier:
            adjacent = context(
                """SELECT body FROM access_stream_records
                   WHERE tenant = ? AND kind = 'edge' AND json_extract(body, '$.src') = ?
                     AND event_ms <= ?""",
                (tenant, frontier.popleft(), latest_event),
            )
            edges.extend(adjacent)
            for edge in adjacent:
                destination = edge["dst"]
                if (
                    edge["operation"] == "add"
                    and not destination.startswith("asset:")
                    and destination not in origins
                ):
                    # Historical adds can be active at different affected event times.
                    origins.add(destination)
                    frontier.append(destination)
        coverage = []
        for source in sorted(_SOURCES):
            coverage.extend(
                context(
                    """SELECT body FROM access_stream_records
                       WHERE tenant = ? AND kind = 'coverage' AND source = ? AND seen_ms = (
                           SELECT MAX(seen_ms) FROM access_stream_records
                           WHERE tenant = ? AND kind = 'coverage' AND source = ?
                       )""",
                    (tenant, source, tenant, source),
                )
            )
        times = defaultdict(list)
        for record in affected.values():
            times[record["subject"]].append(record["event_ms"])
        accesses = affected.copy()
        for subject, event_times in times.items():
            prior = context(
                """SELECT body FROM access_stream_records WHERE tenant = ? AND kind = 'access'
                   AND subject = ? AND outcome = 'read' AND event_ms >= ? AND event_ms < ?""",
                (tenant, subject, min(event_times) - _WINDOW_MS, max(event_times)),
            )
            accesses.update((record["id"], record) for record in prior)

        evaluator = TemporalAccess(edges, accesses.values(), coverage)
        return sum(
            self._revise(connection, evaluator.evaluate(access_id, known_ms))
            for access_id in sorted(affected)
        )

    @staticmethod
    def _revise(connection: sqlite3.Connection, evidence: Record) -> bool:
        tenant, case_id = evidence["tenant"], evidence["id"]
        case = connection.execute(
            "SELECT revision, semantic_hash FROM access_stream_cases WHERE tenant = ? AND id = ?",
            (tenant, case_id),
        ).fetchone()
        classification = evidence["classification"]
        if not case and classification not in _CASE_CLASSES:
            return False
        semantic_hash = _semantic_hash(evidence)
        if case and case["semantic_hash"] == semantic_hash:
            return False
        revision = case["revision"] + 1 if case else 1
        body = _json(evidence)
        connection.execute(
            "INSERT INTO access_stream_revisions VALUES (?, ?, ?, ?, ?)",
            (tenant, case_id, revision, body, _digest(body)),
        )
        connection.execute(
            """INSERT INTO access_stream_cases VALUES (?, ?, ?, ?, ?, ?, ?, ?, 0, 'open', ?)
               ON CONFLICT (tenant, id) DO UPDATE SET classification = excluded.classification,
                   priority = excluded.priority, revision = excluded.revision, state = 'open',
                   semantic_hash = excluded.semantic_hash""",
            (
                tenant,
                case_id,
                evidence["subject"],
                evidence["asset"],
                evidence["event_ms"],
                classification,
                evidence["priority"],
                revision,
                semantic_hash,
            ),
        )
        return True

    def status(self, tenant: str) -> Record:
        _validate_identity(tenant)
        coverage = {
            source: {"through_ms": None, "seen_ms": None, "status": "missing"}
            for source in sorted(_SOURCES)
        }
        status = {
            "tenant": tenant,
            "available": False,
            "known_ms": None,
            "batches": 0,
            "records": 0,
            "coverage": coverage,
        }
        if not self.path.exists():
            return status
        with self._connection() as connection:
            if connection.execute(
                "SELECT 1 FROM sqlite_schema WHERE type = 'table' AND name = 'temporal_iam_watermarks'"
            ).fetchone():
                native = connection.execute(
                    """SELECT through_ms, failed_from_ms, failed_until_ms, failed_at_ms,
                              failure_count
                       FROM temporal_iam_watermarks WHERE tenant = ?""",
                    (tenant,),
                ).fetchone()
                if native is not None:
                    status["native_iam"] = dict(native)
            if not self._initialized(connection):
                return status
            status["available"] = True
            checkpoint = connection.execute(
                "SELECT known_ms FROM access_stream_checkpoints WHERE tenant = ?", (tenant,)
            ).fetchone()
            if checkpoint is None:
                return status
            known_ms = checkpoint["known_ms"]
            status["known_ms"] = known_ms
            status["batches"] = connection.execute(
                "SELECT COUNT(*) FROM access_stream_batches WHERE tenant = ?", (tenant,)
            ).fetchone()[0]
            status["records"] = connection.execute(
                "SELECT COUNT(*) FROM access_stream_records WHERE tenant = ?", (tenant,)
            ).fetchone()[0]
            for source in coverage:
                through_ms, conflict, seen_ms = self._latest_coverage(
                    connection, tenant, source, known_ms
                )
                if seen_ms is not None:
                    coverage[source] = {
                        "through_ms": None if conflict else through_ms,
                        "seen_ms": seen_ms,
                        "status": "conflict" if conflict else "covered",
                    }
        return status

    def list_cases(
        self,
        tenant: str,
        *,
        offset: int = 0,
        state: str | None = None,
        classification: str | None = None,
    ) -> Record:
        _validate_identity(tenant)
        if type(offset) is not int or not 0 <= offset <= 100_000:
            raise ValueError("invalid case queue offset")
        if state is not None and state not in _REVIEW_STATES:
            raise ValueError("invalid case queue state")
        if classification is not None and (
            not isinstance(classification, str) or classification not in _CLASSIFICATIONS
        ):
            raise ValueError("invalid case queue classification")
        where = "WHERE tenant = ?"
        parameters = [tenant]
        if state is not None:
            where += " AND state = ?"
            parameters.append(state)
        if classification is not None:
            where += " AND classification = ?"
            parameters.append(classification)
        cases = []
        total = 0
        counts = dict.fromkeys(_REVIEW_STATES, 0)
        available = self.path.exists()
        if available:
            with self._connection() as connection:
                available = self._initialized(connection)
                if available:
                    counts.update(
                        connection.execute(
                            "SELECT state, COUNT(*) FROM access_stream_cases WHERE tenant = ? GROUP BY state",
                            (tenant,),
                        )
                    )
                    if len(parameters) > 1:
                        total = connection.execute(
                            f"SELECT COUNT(*) FROM access_stream_cases {where}", parameters
                        ).fetchone()[0]
                    cases = [
                        dict(row)
                        for row in connection.execute(
                            f"""SELECT id, tenant, subject, asset, event_ms, classification, priority,
                                      revision, review_version, state
                               FROM access_stream_cases {where}
                               ORDER BY state = 'reviewed', priority DESC, event_ms DESC, id
                               LIMIT ? OFFSET ?""",
                            (*parameters, CASE_PAGE_SIZE, offset),
                        )
                    ]
        return {
            "available": available,
            "tenant": tenant,
            "counts": counts,
            "cases": cases,
            "offset": offset,
            "page_size": CASE_PAGE_SIZE,
            **({"total": total} if len(parameters) > 1 else {}),
        }

    @staticmethod
    def _detail(connection: sqlite3.Connection, tenant: str, case_id: str) -> Record:
        if not AccessStreamStore._initialized(connection):
            raise StreamNotFound("access evidence case not found")
        case = connection.execute(
            """SELECT id, tenant, subject, asset, event_ms, classification, priority,
                      revision, review_version, state
               FROM access_stream_cases WHERE tenant = ? AND id = ?""",
            (tenant, case_id),
        ).fetchone()
        if case is None:
            raise StreamNotFound("access evidence case not found")
        revisions = [
            {
                "revision": row["revision"],
                "evidence": json.loads(row["evidence"]),
                "sha256": row["sha256"],
            }
            for row in connection.execute(
                """SELECT revision, evidence, sha256 FROM access_stream_revisions
                   WHERE tenant = ? AND id = ? ORDER BY revision""",
                (tenant, case_id),
            )
        ]
        reviews = [
            dict(row)
            for row in connection.execute(
                """SELECT review_version, revision, state, note, created_at FROM access_stream_reviews
                   WHERE tenant = ? AND id = ? ORDER BY review_version""",
                (tenant, case_id),
            )
        ]
        if connection.execute(
            """SELECT 1 FROM sqlite_schema
               WHERE type = 'table' AND name = 'access_stream_review_actors'"""
        ).fetchone():
            actors = dict(
                connection.execute(
                    """SELECT review_version, actor FROM access_stream_review_actors
                       WHERE tenant = ? AND id = ?""",
                    (tenant, case_id),
                )
            )
            for review in reviews:
                if review["review_version"] in actors:
                    review["actor"] = actors[review["review_version"]]
        detail = dict(case) | {"revisions": revisions, "reviews": reviews}
        if connection.execute(
            "SELECT 1 FROM sqlite_schema WHERE type = 'table' AND name = 'temporal_iam_native_refs'"
        ).fetchone():
            edge_ids = {
                edge["id"]
                for revision in revisions
                for field in ("path", "withdrawn_edges")
                for edge in revision["evidence"][field]
            }
            detail["native_refs"] = [
                dict(row)
                for row in connection.execute(
                    """SELECT edge_id, native_event_id, resource_type, operation, event_ms
                       FROM json_each(?)
                       JOIN temporal_iam_native_refs ON tenant = ? AND edge_id = json_each.value
                       ORDER BY event_ms, edge_id""",
                    (_json(sorted(edge_ids)), tenant),
                )
            ]
        return detail

    def detail(self, tenant: str, case_id: str) -> Record:
        _validate_identity(tenant)
        _validate_identity(case_id)
        if not self.path.exists():
            raise StreamNotFound("access evidence case not found")
        with self._connection() as connection:
            return self._detail(connection, tenant, case_id)

    def export_case(self, tenant: str, case_id: str, actor: str) -> Record:
        _validate_identity(tenant)
        _validate_identity(case_id)
        _validate_actor(actor)
        if not self.path.exists():
            raise StreamNotFound("access evidence case not found")
        with self._connection(write=True) as connection:
            detail = self._detail(connection, tenant, case_id)
            evidence = _json(detail)
            sha256 = _digest(evidence)
            connection.execute(_EXPORT_SCHEMA)
            exported_at = connection.execute(
                """INSERT INTO access_stream_exports (tenant, id, actor, exported_at, evidence, sha256)
                   VALUES (?, ?, ?, strftime('%Y-%m-%dT%H:%M:%fZ', 'now'), ?, ?)
                   RETURNING exported_at""",
                (tenant, case_id, actor, evidence, sha256),
            ).fetchone()[0]
            return {
                "format": "accessrisk-case/v2",
                "case": detail,
                "case_sha256": sha256,
                "exported_at": exported_at,
            }

    def save_review(
        self,
        tenant: str,
        case_id: str,
        revision: int,
        review_version: int,
        state: str,
        note: str,
        *,
        actor: str | None = None,
    ) -> Record:
        _validate_identity(tenant)
        _validate_identity(case_id)
        _validate_int(revision, minimum=1)
        _validate_int(review_version)
        if state not in ("follow_up", "reviewed") or not isinstance(note, str):
            raise ValueError("invalid access evidence review")
        try:
            note.encode("utf-8")
        except UnicodeError as error:
            raise ValueError("invalid access evidence review note") from error
        if actor is not None:
            _validate_actor(actor)
        if not self.path.exists():
            raise StreamNotFound("access evidence case not found")
        with self._connection(write=True) as connection:
            detail = self._detail(connection, tenant, case_id)
            if (revision, review_version) != (detail["revision"], detail["review_version"]):
                raise StreamConflict("access evidence revision or review version has changed")
            evidence = detail["revisions"][-1]["evidence"]
            if state == "reviewed" and (
                evidence["authorization"] == "unknown" or detail["classification"] == "coverage_gap"
            ):
                raise StreamIncomplete("access evidence requires follow-up before review")
            if not note.strip() or len(note) > 400 or "\0" in note:
                raise ValueError("Provide a nonempty note of at most 400 characters")
            next_version = review_version + 1
            connection.execute(
                """INSERT INTO access_stream_reviews VALUES (?, ?, ?, ?, ?, ?,
                   strftime('%Y-%m-%dT%H:%M:%fZ', 'now'))""",
                (tenant, case_id, next_version, revision, state, note.strip()),
            )
            if actor is not None:
                connection.execute(_REVIEW_ACTOR_SCHEMA)
                connection.execute(
                    "INSERT INTO access_stream_review_actors VALUES (?, ?, ?, ?)",
                    (tenant, case_id, next_version, actor),
                )
            connection.execute(
                """UPDATE access_stream_cases SET review_version = ?, state = ?
                   WHERE tenant = ? AND id = ?""",
                (next_version, state, tenant, case_id),
            )
            return self._detail(connection, tenant, case_id)
