"""Offline attribution checks for the controlled multi-session PostgreSQL replay."""

import csv
import json
import sqlite3
from collections import defaultdict
from dataclasses import dataclass
from pathlib import Path

from .postgres_audit import ASSET, DATABASE, DENIED_MESSAGE, ROLE, ingest, reconcile

SOURCE = "pooled_fixture"
IDLE = "pool_idle"
METHODS = {"marker": "请求标记与回执", "locator": "加独立审计位置", "ledger": "再核对派单账本"}
CONDITIONS = {
    "clean": "证据齐备",
    "no_receipt": "移除应用回执",
    "no_marker": "未写请求标记",
    "cross_marker": "两个后端交换标记",
    "reuse": "同一标记出现两次",
    "wrong_subject": "请求和回执同时写错员工",
    "wrong_bundle": "两个后端交换请求与回执",
}
# SQL permission is fixed for the entire round, including any negative controls.
ROUNDS = (
    ("read", ("clean",) * 4),
    ("denied", ("clean",) * 4),
    ("read", ("no_receipt", "no_marker", "cross_marker", "cross_marker")),
    ("read", ("reuse", "reuse", "wrong_subject", "wrong_subject")),
    ("denied", ("wrong_bundle", "wrong_bundle", "no_receipt", "clean")),
    ("read", ("clean",) * 4),
)


@dataclass(frozen=True)
class Dispatch:
    """Captured by the checkout owner before executing a query, outside PostgreSQL."""

    lane: int
    ordinal: int
    session: str
    pid: int
    subject: str
    request: str
    started_ms: int


@dataclass(frozen=True)
class Execution:
    """Client side result from the psql pipe, without a business identity or marker."""

    session: str
    pid: int
    sqlstate: str
    finished_ms: int
    rows: int
    reset: bool


@dataclass(frozen=True)
class Native:
    session: str
    pid: int
    line: int
    marker: str
    kind: str
    timestamp: str


@dataclass(frozen=True)
class Reference:
    """Scheduled actor and physical client result, deliberately without a request marker."""

    subject: str
    outcome: str


def _require(condition, message):
    if not condition:
        raise ValueError(message)


def marker_for(orders, lane, condition):
    if condition == "no_marker":
        return None
    if condition == "cross_marker":
        lane ^= 1
    elif condition == "reuse":
        lane = 0
    return "accessrisk:" + orders[lane].request


def publication(orders, results, lane, condition, probe_ms, allowed):
    """Application export can be incomplete or inconsistent with the sealed dispatch."""
    actual = orders[lane]
    index = lane ^ 1 if condition == "wrong_bundle" else lane
    claimed = orders[lane ^ 1] if condition == "wrong_subject" else actual
    observed = results[index]
    identity = {"db_role": ROLE, "asset": ASSET, "request_id": orders[index].request}
    return {
        **identity,
        "id": f"query_{actual.ordinal}_{actual.lane}",
        "subject": claimed.subject,
        "started_ms": actual.started_ms,
        "receipt": None
        if condition == "no_receipt"
        else {
            **identity,
            "subject": claimed.subject,
            "session": observed.session,
            "pid": observed.pid,
            "sqlstate": observed.sqlstate,
            "finished_ms": observed.finished_ms,
        },
        "privilege": {**identity, "observed_ms": probe_ms, "allowed": allowed},
    }


def _records(path):
    with path.open(encoding="utf-8", newline="") as handle:
        if path.suffix == ".csv":
            for row in csv.reader(handle, strict=True):
                _require(len(row) == 26, "Unexpected PostgreSQL CSV column count.")
                yield [row[i] for i in (0, 1, 2, 3, 5, 6, 11, 12, 13, 22, 23)]
        elif path.suffix == ".json":
            keys = (
                "timestamp",
                "user",
                "dbname",
                "pid",
                "session_id",
                "line_num",
                "error_severity",
                "state_code",
                "message",
                "application_name",
                "backend_type",
            )
            for line in handle:
                row = json.loads(line)
                yield [row.get(key) for key in keys]
        else:
            raise ValueError("Only native CSV and JSON logs are supported.")


def physical_order(paths: list[Path], dispatches: list[Dispatch]) -> dict[tuple[int, int], Native]:
    """Include unmarked statements and locate by physical stream order, never by marker."""
    streams = defaultdict(list)
    for path in paths:
        for (
            time,
            who,
            database,
            pid,
            session,
            num,
            severity,
            state,
            message,
            marker,
            kind,
        ) in _records(path):
            if (who, database, kind) != (ROLE, DATABASE, "client backend"):
                continue
            if (severity, state, message) == ("ERROR", "42501", DENIED_MESSAGE):
                category = "insufficient_privilege"
            elif severity == "LOG" and message.startswith("AUDIT: "):
                fields = next(csv.reader([message[7:]], strict=True))
                if fields[:1] != ["SESSION"] or fields[3:7] != ["READ", "SELECT", "TABLE", ASSET]:
                    continue
                category = "relation_select"
            else:
                continue
            streams[session, int(pid)].append(
                Native(session, int(pid), int(num), marker, category, time)
            )
    expected = defaultdict(list)
    locations = {}
    for order in dispatches:
        expected[order.session, order.pid].append(order)
    _require(streams.keys() == expected.keys(), "Missing or unexpected backend stream.")
    for connection, orders in expected.items():
        events = sorted(streams[connection], key=lambda event: event.line)
        _require(
            len({event.line for event in events}) == len(events) == len(orders),
            "Missing, duplicate or extra target statement.",
        )
        orders.sort(key=lambda order: order.ordinal)
        for ordinal, (order, event) in enumerate(zip(orders, events, strict=True), 1):
            slot = order.ordinal, order.lane
            _require(order.ordinal == ordinal and slot not in locations, "Invalid checkout order.")
            locations[slot] = event
    return locations


def evaluate(database, order, evidence, native):
    """Only the last policy sees the checkout's business identity and original request."""
    locator = {"source": SOURCE, "session": native.session, "pid": native.pid, "line": native.line}
    marker = reconcile(database, evidence, source=SOURCE)
    strict = reconcile(
        database, evidence | {"audit_binding": locator}, source=SOURCE, require_audit_binding=True
    )
    confirmed = (
        strict["subject"] == order.subject
        and strict["request_id"] == order.request
        and (native.session, native.pid) == (order.session, order.pid)
        and (strict["db_outcome"], strict["db_permission"])
        in (("read", "allowed"), ("denied", "denied"))
    )
    ledger = strict if confirmed else strict | {"db_outcome": "unknown"}
    return {"marker": marker, "locator": strict, "ledger": ledger}


def _counts():
    return {"read": 0, "denied": 0, "unknown": 0, "wrong_attribution": 0, "wrong_outcome": 0}


def summarize(observations):
    totals = {key: _counts() for key in METHODS}
    conditions = {
        key: {
            "id": key,
            "title": title,
            "count": 0,
            "actual_read": 0,
            "actual_denied": 0,
            **{method: _counts() for method in METHODS},
        }
        for key, title in CONDITIONS.items()
    }
    for condition, reference, native, predictions in observations:
        row = conditions[condition]
        row["count"] += 1
        row["actual_" + reference.outcome] += 1
        for method, result in predictions.items():
            outcome = result["db_outcome"]
            attributed = outcome != "unknown"
            correct = (
                result["subject"] == reference.subject
                and result["audit_ref"] == f"postgres:{SOURCE}:{native.session}:{native.line}"
            )
            for counts in (row[method], totals[method]):
                counts[outcome] += 1
                counts["wrong_attribution"] += int(attributed and not correct)
                counts["wrong_outcome"] += int(attributed and outcome != reference.outcome)
    return {
        "actual_read": sum(c["actual_read"] for c in conditions.values()),
        "actual_denied": sum(c["actual_denied"] for c in conditions.values()),
        "rows": [{"id": key, "title": METHODS[key], **total} for key, total in totals.items()],
        "conditions": list(conditions.values()),
    }


def verify_format(database, paths, dispatches, exports, reference):
    positions = physical_order(paths, dispatches)
    _require(positions.keys() == exports.keys() == reference.keys(), "Incomplete source stream.")
    initial = ingest(database, paths, source=SOURCE)
    replay = ingest(database, paths, source=SOURCE)
    _require(replay["added"] == 0, "A source replay inserted duplicate rows.")
    with sqlite3.connect(database) as db:
        normalized = db.execute(
            """SELECT session, pid, line, request_id, occurred_ms, kind FROM postgres_event
               WHERE source=? ORDER BY session, line""",
            (SOURCE,),
        ).fetchall()
    observations = []
    for order in dispatches:
        slot = order.ordinal, order.lane
        native = positions[slot]
        predictions = evaluate(database, order, exports[slot], native)
        expected, conditions = ROUNDS[order.ordinal - 1]
        target = reference[slot]
        _require(target.outcome == expected, "Client result differs from the planned role.")
        _require(
            (native.kind, target.outcome)
            in (("relation_select", "read"), ("insufficient_privilege", "denied")),
            "Audit kind conflicts with the independent SQL result.",
        )
        condition = conditions[order.lane]
        _require(
            predictions["ledger"]["db_outcome"]
            == (expected if condition == "clean" else "unknown"),
            "Unexpected attribution after dispatch verification.",
        )
        observations.append((condition, target, native, predictions))
    # Suppress collector arrival time and fallback wall-clock values when comparing both intakes.
    decisions = [
        [
            (
                r["audit_ref"],
                r["db_outcome"],
                r["db_permission"],
                r["details"]["request_binding_status"],
            )
            for r in predictions.values()
        ]
        for _, _, _, predictions in observations
    ]
    summary = {
        **summarize(observations),
        "ingested": initial["added"],
        "replay_added": replay["added"],
        "native_statements": len(positions),
    }
    return summary, (positions, normalized, decisions)
