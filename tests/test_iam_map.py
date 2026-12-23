import csv
import json
from datetime import date, timedelta

import pytest

from accessrisk.iam_map import COLUMNS, DB, LIMIT, RAW, IamMap, IamMapUnavailable, build


def write_fixture(root, events):
    source = root / RAW
    source.parent.mkdir(parents=True, exist_ok=True)
    with source.open("w", newline="") as stream:
        writer = csv.DictWriter(stream, COLUMNS)
        writer.writeheader()
        for event_id, day, actor, action, target, data in events:
            writer.writerow(
                {
                    "event_id": event_id,
                    "timestamp": f"{date(2024, 4, 1) + timedelta(days=day - 1)}T00:00:00",
                    "event_source": "admin_console",
                    "actor": actor,
                    "action": action,
                    "action_target": target,
                    "action_data": data,
                    "session": "<session:12>",
                    "geo_ip": "<ip:42>",
                    "browser_version": "15.6,2" if event_id == 8 else "",
                }
            )


def test_bounded_map_preserves_temporal_evidence_and_privacy(tmp_path):
    write_fixture(
        tmp_path,
        [
            (1, 1, "<user:1>", "assign_role", "<user:2>", "<role:7>"),
            (2, 2, "<user:1>", "unassign_role", "<user:2>", "<role:7>"),
            (3, 2, "<user:1>", "assign_role", "<user:2>", "<role:7>"),
            (4, 2, "<user:1>", "assign_role", "<user:2>", "<role:7>"),
            (5, 1, "<user:2>", "unassign_group", "<user:2>", "<group:3>"),
            (6, 1, "system", "remove_ip_from_blacklist", "", "<ip:42>"),
            (7, 1, "<user:1>", "delete_app", "unknown", ""),
            (8, 2, "<user:1>", "update_app", "", "<app:3>"),
            *((n, 3, "<user:2>", "log_in", "", "") for n in range(9, LIMIT + 19)),
        ],
    )
    summary = build(tmp_path, verify_release=False)
    iam = IamMap(tmp_path)
    assert iam.overview() == summary
    assert summary["entity_counts"] == {"user": 2, "role": 1, "group": 1, "app": 1}
    assert summary["edge_event_count"] == 5
    assert summary["monthly_counts"] == [{"month": "2024-04", "count": LIMIT + 18}]
    assert iam.entities("user", ":2")["items"][0]["token"] == "<user:2>"
    assert iam.entities("user", "' OR TRUE --")["items"] == []
    assert iam.detail("app", "<app:999>") is None
    assert iam.detail("app", "<group:3>") is None
    assert iam.detail("app", "<app:3>")["edges"] == []
    assert iam.detail("group", "<group:3>")["edges"][0]["prior_state"] == "unknown"
    detail = iam.detail("user", "<user:2>")
    assert len(detail["events"]) == LIMIT
    assert [event["event_id"] for event in detail["events"]] == list(
        reversed(range(19, LIMIT + 19))
    )
    assert [event["event_id"] for event in detail["edge_receipts"]] == [2, 3, 5]
    role = iam.detail("role", "<role:7>")
    assert role["edges"] == [
        {
            "user": "<user:2>",
            "kind": "role",
            "object": "<role:7>",
            "state": "ambiguous",
            "prior_state": "grant",
            "latest_timestamp": "2024-04-02T00:00:00",
            "grant_event_id": 3,
            "revoke_event_id": 2,
            "event_count": 4,
        }
    ]
    earlier = iam.edge_history("<user:2>", "<role:7>", "2024-04-01T00:00:00")
    assert (earlier["state"], earlier["prior_state"], earlier["visible"], earlier["total"]) == (
        "grant",
        "unknown",
        1,
        1,
    )
    assert [receipt["event_id"] for receipt in earlier["receipts"]] == [1]
    unknown = iam.edge_history("<user:2>", "<role:7>", "2024-03-01T00:00:00")
    assert (unknown["state"], unknown["history"], unknown["receipts"]) == ("unknown", [], [])
    conflict = iam.edge_history("<user:2>", "<role:7>", "2024-04-02T00:00:00")
    assert (conflict["state"], conflict["prior_state"]) == ("ambiguous", "grant")
    assert [entry["event_count"] for entry in conflict["history"]] == [3, 1]
    assert [receipt["event_id"] for receipt in conflict["receipts"]] == [1, 2, 3]
    for invalid in ("2024-04-01", "2024-04-01T00:00:00Z", "2024-02-30T00:00:00"):
        with pytest.raises(ValueError):
            iam.edge_history("<user:2>", "<role:7>", invalid)
    output = json.dumps([summary, detail, role, conflict, iam.detail("user", "<user:1>")])
    assert "<session:" not in output
    assert "<ip:" not in output


def test_edge_history_reports_total_with_bounded_timestamp_groups(tmp_path):
    write_fixture(
        tmp_path,
        [
            (
                day,
                day,
                "<user:1>",
                "assign_app" if day % 2 else "unassign_app",
                "<user:2>",
                "<app:1>",
            )
            for day in range(1, 32)
        ],
    )
    build(tmp_path, verify_release=False)
    history = IamMap(tmp_path).edge_history("<user:2>", "<app:1>")
    assert (history["visible"], history["total"]) == (LIMIT, 31)
    assert (history["state"], history["prior_state"]) == ("grant", "revoke")
    assert len(history["receipts"]) == LIMIT
    assert history["history"][-1]["timestamp"] == "2024-04-02T00:00:00"


def test_failed_rebuild_preserves_previous_map(tmp_path):
    fixture = [(1, 1, "<user:1>", "log_in", "", "")]
    write_fixture(tmp_path, fixture)
    before = build(tmp_path, verify_release=False)
    write_fixture(tmp_path, fixture * 2)
    with pytest.raises(ValueError, match="integrity validation"):
        build(tmp_path, verify_release=False)
    assert IamMap(tmp_path).overview() == before
    assert not list((tmp_path / DB).parent.glob(".build-*"))


def test_missing_and_corrupt_map_errors(tmp_path):
    iam = IamMap(tmp_path)
    with pytest.raises(IamMapUnavailable, match="missing"):
        iam.overview()
    database = tmp_path / DB
    database.parent.mkdir(parents=True)
    database.write_bytes(b"not a database")
    with pytest.raises(IamMapUnavailable, match="could not be read"):
        iam.entities("user")


def test_publisher_release_reconciles_against_independent_csv_parser():
    import hashlib
    from collections import Counter, defaultdict
    from pathlib import Path

    import duckdb

    root = Path(__file__).resolve().parents[1]
    if not (root / RAW).is_file() or not (root / DB).is_file():
        pytest.skip("The full publisher CSV and locally built map are required")

    iam = IamMap(root)
    summary = iam.overview()
    assert summary["publisher_release_verified"] is True
    with (root / RAW).open("rb") as source:
        assert hashlib.file_digest(source, "sha256").hexdigest() == summary["sha256"]
    unique_ids = set()
    min_time, max_time = "9999", ""
    sources, actions, months = Counter(), Counter(), Counter()
    entities = defaultdict(set)
    edge_history = defaultdict(lambda: defaultdict(lambda: [None, None, 0]))
    with (root / RAW).open(newline="", encoding="utf-8") as source:
        for row in csv.DictReader(source):
            event_id = int(row["event_id"])
            unique_ids.add(event_id)
            timestamp = row["timestamp"]
            min_time, max_time = min(min_time, timestamp), max(max_time, timestamp)
            verb = row["action"]
            sources[row["event_source"]] += 1
            actions[verb] += 1
            months[timestamp[:7]] += 1
            actor, target, obj = row["actor"], row["action_target"], row["action_data"]
            for token in (actor, target, obj):
                kind = token[1:].partition(":")[0]
                if kind in ("user", "role", "group", "app"):
                    entities[kind].add(token)
            operation, _, kind = verb.partition("_")
            if operation in ("assign", "unassign"):
                transition = edge_history[target, kind, obj][timestamp]
                direction = int(operation == "unassign")
                if transition[direction] is None or event_id < transition[direction]:
                    transition[direction] = event_id
                transition[2] += 1

    assert len(unique_ids) == 2_184_272 == summary["event_count"] == summary["unique_event_ids"]
    assert (min_time, max_time) == (summary["first_timestamp"], summary["last_timestamp"])
    assert dict(sources) == {row["source"]: row["count"] for row in summary["source_counts"]}
    assert dict(actions) == {row["action"]: row["count"] for row in summary["action_counts"]}
    assert dict(months) == {row["month"]: row["count"] for row in summary["monthly_counts"]}
    assert {kind: len(tokens) for kind, tokens in entities.items()} == summary["entity_counts"]

    group = iam.entities("group")["items"][0]["token"]
    edge = iam.detail("group", group)["edges"][0]
    latest = iam.edge_history(edge["user"], group, edge["latest_timestamp"])
    assert latest["state"] == edge["state"]
    assert latest["prior_state"] == edge["prior_state"]
    assert latest["history"][0]["timestamp"] == edge["latest_timestamp"]
    for key in ("grant_event_id", "revoke_event_id"):
        assert latest["history"][0][key] == edge[key]

    def classify(transition):
        grant, revoke, _ = transition
        if grant is not None and revoke is not None:
            return "ambiguous"
        return "grant" if grant is not None else "revoke"

    with duckdb.connect(str(root / DB), read_only=True, config={"threads": 4}) as connection:
        rows = connection.execute(
            """
            SELECT "user", kind, object, state, prior_state,
                   strftime(latest_timestamp, '%Y-%m-%dT%H:%M:%S'),
                   grant_event_id, revoke_event_id, event_count
            FROM edges
            """
        )
        while batch := rows.fetchmany(10_000):
            for user, kind, obj, state, prior, timestamp, grant, revoke, count in batch:
                timeline = edge_history.pop((user, kind, obj))
                latest, *earlier = sorted(timeline, reverse=True)
                assert timestamp == latest
                assert state == classify(timeline[latest])
                assert prior == (classify(timeline[earlier[0]]) if earlier else "unknown")
                assert (grant, revoke) == tuple(timeline[latest][:2])
                assert count == sum(transition[2] for transition in timeline.values())
        assert not edge_history
