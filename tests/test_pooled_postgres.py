"""Synthetic replay of the pool verdicts. No daemon or database server is used."""

import csv
import json
from dataclasses import replace
from datetime import UTC, datetime
from pathlib import Path
from uuid import UUID

import pytest

from accessrisk.pg_pool_study import (
    IDLE,
    ROUNDS,
    SOURCE,
    Dispatch,
    Execution,
    Reference,
    evaluate,
    marker_for,
    physical_order,
    publication,
    summarize,
    verify_format,
)
from accessrisk.postgres_audit import ASSET, DATABASE, DENIED_MESSAGE, ROLE, ingest
from scripts.verify_pooled_postgres import transaction

SNAPSHOT = Path(__file__).resolve().parents[1] / "web/pooled-data.js"
NOW = 1_700_000_000_000


def _write_logs(folder, rows):
    json_log = folder / "test.json"
    csv_log = folder / "test.csv"
    json_log.write_text("".join(json.dumps(row) + "\n" for row in rows), encoding="utf-8")
    with csv_log.open("w", encoding="utf-8", newline="") as stream:
        writer = csv.writer(stream)
        for row in reversed(rows):
            cells = [""] * 26
            for key, column in (
                ("timestamp", 0),
                ("user", 1),
                ("dbname", 2),
                ("pid", 3),
                ("session_id", 5),
                ("line_num", 6),
                ("error_severity", 11),
                ("state_code", 12),
                ("message", 13),
                ("application_name", 22),
                ("backend_type", 23),
            ):
                cells[column] = row[key]
            writer.writerow(cells)
    return csv_log, json_log


@pytest.fixture
def streams(tmp_path):
    log, dispatches, exports, reference = [], [], {}, {}
    for ordinal, (outcome, conditions) in enumerate(ROUNDS, 1):
        orders, results = [], []
        read = outcome == "read"
        start = NOW + ordinal * 1000
        timestamp = datetime.fromtimestamp(start // 1000, UTC).strftime("%Y-%m-%d %H:%M:%S.100 UTC")
        for lane in range(4):
            actor = "user:" + str(UUID(int=(ordinal + lane) % 5))
            sid, pid = f"aaa.{lane + 10:x}", 10 + lane
            order = Dispatch(lane, ordinal, sid, pid, actor, f"{ordinal * 10 + lane:032x}", start)
            reference[ordinal, lane] = Reference(actor, outcome)
            orders.append(order)
            results.append(
                Execution(sid, pid, "00000" if read else "42501", start + 200, int(read), True)
            )
        dispatches.extend(orders)
        for lane, condition in enumerate(conditions):
            exports[ordinal, lane] = publication(orders, results, lane, condition, start + 10, read)
            log.append(
                {
                    "timestamp": timestamp,
                    "user": ROLE,
                    "dbname": DATABASE,
                    "backend_type": "client backend",
                    "session_id": orders[lane].session,
                    "pid": orders[lane].pid,
                    "line_num": ordinal * 13 + lane,
                    "application_name": marker_for(orders, lane, condition) or IDLE,
                    "error_severity": "LOG" if read else "ERROR",
                    "state_code": "00000" if read else "42501",
                    "message": f"AUDIT: SESSION,1,1,READ,SELECT,TABLE,{ASSET},,,"
                    if read
                    else DENIED_MESSAGE,
                }
            )
    paths = _write_logs(tmp_path, log)
    return dispatches, exports, reference, paths


def test_native_formats_and_all_interventions_match_projected_snapshot(tmp_path, streams):
    orders, exports, reference, paths = streams
    first, second = [
        verify_format(tmp_path / f"normalized-{i}.sqlite", [path], orders, exports, reference)
        for i, path in enumerate(paths)
    ]
    assert first == second
    result, (locations, normalized, _) = first
    assert locations[3, 1].marker == IDLE
    assert len(locations) == 24 and len(normalized) == 23
    assert result["replay_added"] == 0
    assert (result["actual_read"], result["actual_denied"]) == (16, 8)
    assert [
        (row["unknown"], row["wrong_attribution"], row["wrong_outcome"]) for row in result["rows"]
    ] == [(7, 4, 0), (9, 2, 0), (11, 0, 0)]
    for case in result["conditions"]:
        if case["id"] == "clean":
            assert case["count"] == 13
            assert case["ledger"]["read"] == 8 and case["ledger"]["denied"] == 5
        else:
            assert case["ledger"]["unknown"] == case["count"]
    raw = SNAPSHOT.read_text(encoding="utf-8")
    saved = json.loads(raw.split("window.POOLED_STUDY = ", 1)[1].rstrip(";\n"))
    assert result == {key: saved[key] for key in result}
    assert saved["markers_applied"] == 23
    assert saved["observations"] == saved["marker_resets"] == 24
    assert saved["overlap_rounds"] == saved["rounds"] == 6
    for disallowed in ('"pid"', '"session"', "user:", "accessrisk:", "request_id", ASSET, ROLE):
        assert disallowed not in raw


@pytest.mark.parametrize("change", ["loss", "duplicate", "extra", "wrong_backend"])
def test_physical_order_rejects_an_incomplete_or_ambiguous_stream(streams, change):
    orders, _, _, (_, path) = streams
    lines = [json.loads(line) for line in path.read_text().splitlines()]
    if change == "loss":
        lines.pop()
    elif change == "duplicate":
        lines.append(lines[-1])
    elif change == "extra":
        lines.append(lines[-1] | {"line_num": 1000})
    else:
        lines[-1]["pid"] += 1000
    path.write_text("".join(json.dumps(row) + "\n" for row in lines))
    with pytest.raises(ValueError, match="statement|stream"):
        physical_order([path], orders)


def test_locator_is_invariant_to_markers_including_missing_and_reused(streams):
    orders, _, _, (_, path) = streams
    before = physical_order([path], orders)
    rows = [json.loads(line) | {"application_name": IDLE} for line in path.read_text().splitlines()]
    path.write_text("".join(json.dumps(row) + "\n" for row in reversed(rows)))
    after = physical_order([path], orders[::-1])
    assert {key: replace(event, marker=IDLE) for key, event in before.items()} == after


def test_audit_cannot_validate_a_consistent_but_wrong_business_identity(tmp_path, streams):
    orders, exports, reference, (_, path) = streams
    database = tmp_path / "test.sqlite"
    ingest(database, [path], source=SOURCE)
    locations = physical_order([path], orders)
    for order in orders:
        slot = order.ordinal, order.lane
        if slot not in ((4, 2), (5, 0)):
            continue
        evidence = exports[slot]
        assert evidence["subject"] == evidence["receipt"]["subject"]
        decisions = evaluate(database, order, evidence, locations[slot])
        assert decisions["marker"]["db_outcome"] == reference[slot].outcome
        assert decisions["ledger"]["db_outcome"] == "unknown"
        if slot == (4, 2):
            assert decisions["locator"]["db_outcome"] == "read"
            # A corrupted external ledger would also pass. The reference remains separate.
            broken = replace(order, subject=evidence["subject"])
            wrong = evaluate(database, broken, evidence, locations[slot])
            scores = summarize([("wrong_subject", reference[slot], locations[slot], wrong)])
            assert scores["rows"][-1]["wrong_attribution"] == 1
            assert scores["rows"][-1]["wrong_outcome"] == 0
        else:
            assert decisions["locator"]["details"]["request_binding_status"] == "binding_mismatch"


def test_mistaken_sql_direction_and_misassigned_person_are_distinct(tmp_path, streams):
    orders, exports, reference, (_, path) = streams
    db = tmp_path / "test.sqlite"
    ingest(db, [path], source=SOURCE)
    original = orders[0]
    native = physical_order([path], orders)[1, 0]
    predictions = evaluate(db, original, exports[1, 0], native)
    predictions["ledger"] = predictions["ledger"] | {"db_outcome": "denied"}
    counts = summarize([("clean", reference[1, 0], native, predictions)])["rows"][-1]
    assert counts["wrong_attribution"] == 0 and counts["wrong_outcome"] == 1
    probe_gap = evaluate(db, original, exports[1, 0] | {"privilege": None}, native)
    assert probe_gap["ledger"]["db_outcome"] == "unknown"


def test_transaction_scopes_markers_without_a_persistent_set():
    commands = transaction("accessrisk:" + "f" * 32)
    assert "SET LOCAL application_name" in commands
    assert "ROLLBACK;" in commands and "COMMIT;" in commands
    assert commands.index("BEGIN;") < commands.index("SET LOCAL") < commands.index("SELECT marker")
    assert "SET LOCAL" not in transaction(None)
    with pytest.raises(RuntimeError, match="marker"):
        transaction("invalid")
