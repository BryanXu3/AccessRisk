"""Local, bounded views of the public IAM-UEBA event stream."""

from __future__ import annotations

import argparse
import hashlib
import json
import os
import platform
import re
import sys
import time
from contextlib import contextmanager
from datetime import datetime
from functools import partial
from pathlib import Path
from tempfile import TemporaryDirectory

import duckdb

try:
    import resource
except ImportError:
    resource = None

RAW = Path("data/iam-ueba-v1/events.csv")
DB = Path("runs/iam-map-v1/map.duckdb")
REPORT = Path("results/iam-map-v1")
MD5 = "c06ba9fedb7442c2d7bf755c0f0b501a"
ROW_COUNT = 2_184_272
VERSION = 1
THREADS = 4
MEMORY_LIMIT = "512MB"
KINDS = ("user", "role", "group", "app")
SOURCES = ("login_portal", "provisioning_api", "service_api", "admin_console", "system_jobs")
ACTIONS = [
    "log_in",
    "log_out",
    "close_session",
    "flag_session_mismatch",
    "exceed_session_limit",
    "exceed_failed_password_limit",
    "notify_password_expiring",
    "complete_password_reset",
    "request_password_reset",
    "assign_role",
    "unassign_role",
    "assign_group",
    "unassign_group",
    "assign_app",
    "unassign_app",
    "create_user",
    "delete_user",
    "update_user",
    "enable_user",
    "lock_user",
    "update_settings",
    "update_app",
    "delete_app",
    "disable_app",
    "update_site",
    "update_policy",
    "create_role",
    "delete_role",
    "create_access_key",
    "configure_otp",
    "force_otp_reconfigure",
    "request_country_access",
    "resolve_country_access",
    "remove_ip_from_blacklist",
]
COLUMNS = [
    "event_id",
    "timestamp",
    "event_source",
    "actor",
    "session",
    "action",
    "action_target",
    "action_data",
    "os_family",
    "os_variant",
    "os_version",
    "browser_family",
    "browser_version",
    "is_mobile",
    "geo_ip",
    "geo_country",
    "geo_city",
]
LIMIT = 30
TOKEN_PATTERN = r"<(?:user|role|group|app):[0-9]+>"


def _token_matches(kind, token):
    return (
        isinstance(token, str)
        and len(token) <= 64
        and token.startswith(f"<{kind}:")
        and re.fullmatch(TOKEN_PATTERN, token) is not None
    )


class IamMapUnavailable(RuntimeError):
    """The local IAM map must be built or repaired before it can be queried."""


def _rows(connection, sql, params=None):
    cursor = connection.execute(sql, params or [])
    columns = [item[0] for item in cursor.description]
    rows = []
    for row in cursor.fetchall():
        rows.append(
            {
                column: value.isoformat() if hasattr(value, "isoformat") else value
                for column, value in zip(columns, row, strict=True)
            }
        )
    return rows


def _receipts(connection, transitions):
    event_ids = sorted(
        {
            transition[field]
            for transition in transitions
            for field in ("grant_event_id", "revoke_event_id")
            if transition[field] is not None
        }
    )
    if not event_ids:
        return []
    return _rows(
        connection,
        """
        SELECT event_id, timestamp, source, action, actor, target, object
        FROM unnest(?::BIGINT[]) AS receipt(event_id)
        JOIN events USING (event_id) ORDER BY event_id
        """,
        [event_ids],
    )


def _digest(path):
    md5 = hashlib.md5(usedforsecurity=False)
    sha256 = hashlib.sha256()
    with path.open("rb") as stream:
        while block := stream.read(1 << 20):
            md5.update(block)
            sha256.update(block)
    return md5.hexdigest(), sha256.hexdigest()


def _validate(connection, verify_release):
    result = _rows(
        connection,
        """
        SELECT count(*) AS event_count,
               count(DISTINCT event_id) AS unique_event_ids,
               min(event_id) AS first_event_id, max(event_id) AS last_event_id,
               min(timestamp) AS first_timestamp, max(timestamp) AS last_timestamp,
               count(*) FILTER (
                   WHERE event_id IS NULL OR event_id < 0 OR timestamp IS NULL
                      OR source IS NULL OR action IS NULL OR actor IS NULL
                      OR (actor <> 'system' AND NOT regexp_full_match(actor, '<user:[0-9]+>'))
                      OR (target <> 'unknown' AND NOT regexp_full_match(target, '<user:[0-9]+>'))
                      OR (object IS NOT NULL AND NOT regexp_full_match(
                          object, '<(role|group|app|ip):[0-9]+>'
                      ))
               ) AS invalid_event_rows,
               count(*) FILTER (
                   WHERE regexp_full_match(action::VARCHAR, '(un)?assign_(role|group|app)')
                     AND (target IS NULL OR target = 'unknown'
                         OR object IS NULL OR NOT starts_with(
                             object, '<' || split_part(action::VARCHAR, '_', 2) || ':'
                         ))
               ) AS invalid_relationship_rows,
               count(DISTINCT actor) FILTER (WHERE actor <> 'system') AS distinct_actor_users,
               count(DISTINCT target) FILTER (WHERE target <> 'unknown') AS distinct_target_users,
               count(*) FILTER (WHERE target IS NULL) AS blank_targets,
               count(*) FILTER (WHERE target = 'unknown') AS unknown_targets
        FROM staging
        """,
    )[0]
    if (
        not result["event_count"]
        or result["unique_event_ids"] != result["event_count"]
        or result["invalid_event_rows"]
        or result["invalid_relationship_rows"]
    ):
        raise ValueError(f"IAM event integrity validation failed: {result}")
    if verify_release and (
        result["event_count"] != ROW_COUNT
        or not result["first_timestamp"].startswith("2021-09-08")
        or not result["last_timestamp"].startswith("2024-10-25")
    ):
        raise ValueError(f"IAM release count or period mismatch: {result}")
    return result


def _ingest(connection, source, verify_release):
    connection.execute(f"CREATE TYPE event_source AS ENUM {SOURCES!r}")
    action_values = ", ".join(f"'{action}'" for action in ACTIONS)
    connection.execute(f"CREATE TYPE event_action AS ENUM ({action_values})")
    reader = """read_csv(
        ?, header=true, delim=',', quote='"', escape='"', all_varchar=true, strict_mode=true
    )"""
    header = [
        field[0]
        for field in connection.execute(
            f"SELECT * FROM {reader} LIMIT 0", [str(source)]
        ).description
    ]
    if header != COLUMNS:
        raise ValueError("IAM CSV header differs from the publisher's 17-column schema")
    connection.execute(
        f"""
        CREATE TEMP TABLE staging AS
        SELECT event_id::BIGINT AS event_id,
               strptime(timestamp, '%Y-%m-%dT%H:%M:%S') AS timestamp,
               event_source::event_source AS source, action::event_action AS action,
               actor, action_target AS target, action_data AS object
        FROM {reader}
        """,
        [str(source)],
    )
    integrity = _validate(connection, verify_release)
    connection.execute(
        """
        CREATE TABLE events AS
        SELECT event_id, timestamp, source, action, actor, target,
               CASE WHEN regexp_full_match(object, '<(role|group|app):[0-9]+>')
                    THEN object END AS object
        FROM staging
        ORDER BY event_id;
        DROP TABLE staging;
        """
    )
    return integrity


def _materialize(connection):
    connection.execute(
        """
        CREATE TABLE entity_events AS
        SELECT DISTINCT split_part(ltrim(token, '<'), ':', 1) AS kind, token, event_id, timestamp
        FROM events, LATERAL (VALUES (actor), (target), (object)) AS association(token)
        WHERE regexp_full_match(token, '<(user|role|group|app):[0-9]+>')
        ORDER BY token, timestamp DESC, event_id DESC;

        CREATE TABLE entities AS
        SELECT kind, token, count(*) AS event_count, min(timestamp) AS first_timestamp,
               max(timestamp) AS last_timestamp
        FROM entity_events
        GROUP BY kind, token
        ORDER BY kind, token;

        CREATE TABLE edges AS
        WITH transition_times AS (
            SELECT target AS "user", split_part(action::VARCHAR, '_', 2) AS kind, object,
                   timestamp AS latest_timestamp, count(*) AS event_count,
                   min(event_id) FILTER (WHERE starts_with(action::VARCHAR, 'assign_'))
                       AS grant_event_id,
                   min(event_id) FILTER (WHERE starts_with(action::VARCHAR, 'unassign_'))
                       AS revoke_event_id
            FROM events
            WHERE regexp_full_match(action::VARCHAR, '(un)?assign_(role|group|app)')
            GROUP BY target, kind, object, timestamp
        ), states AS (
            SELECT *,
                   CASE WHEN grant_event_id IS NOT NULL AND revoke_event_id IS NOT NULL
                            THEN 'ambiguous'
                        WHEN grant_event_id IS NOT NULL THEN 'grant' ELSE 'revoke'
                   END AS state
            FROM transition_times
        ), history AS (
            SELECT "user", kind, object, state,
                   coalesce(lead(state) OVER timeline, 'unknown') AS prior_state,
                   latest_timestamp, grant_event_id, revoke_event_id,
                   sum(event_count) OVER (PARTITION BY "user", kind, object)::BIGINT AS event_count,
                   row_number() OVER timeline AS recency
            FROM states
            WINDOW timeline AS (
                PARTITION BY "user", kind, object ORDER BY latest_timestamp DESC
            )
        )
        SELECT * EXCLUDE (recency) FROM history WHERE recency = 1
        ORDER BY "user", kind, object;
        """
    )


def _summary(connection, integrity, md5, sha256, size, verify_release):
    source_counts = _rows(
        connection, "SELECT source, count(*) AS count FROM events GROUP BY source ORDER BY source"
    )
    action_counts = _rows(
        connection, "SELECT action, count(*) AS count FROM events GROUP BY action ORDER BY action"
    )
    if verify_release and (
        len(source_counts) != len(SOURCES) or len(action_counts) != len(ACTIONS)
    ):
        raise ValueError("IAM release lacks a documented source or action value")
    counts = dict(
        connection.execute("SELECT kind, count(*) FROM entities GROUP BY kind").fetchall()
    )
    edge_event_count = connection.execute(
        "SELECT coalesce(sum(event_count), 0) FROM edges"
    ).fetchone()[0]
    if edge_event_count != sum(
        row["count"]
        for row in action_counts
        if re.fullmatch(r"(un)?assign_(role|group|app)", row["action"])
    ):
        raise ValueError("IAM relationship actions did not reconcile with materialized edges")
    return {
        "schema_version": VERSION,
        **integrity,
        "user_count": counts.get("user", 0),
        "entity_counts": {kind: counts.get(kind, 0) for kind in KINDS},
        "edge_counts": _rows(
            connection,
            "SELECT kind, state, count(*) AS count FROM edges GROUP BY kind, state ORDER BY 1, 2",
        ),
        "edge_event_count": edge_event_count,
        "source_counts": source_counts,
        "action_counts": action_counts,
        "monthly_counts": _rows(
            connection,
            """
            SELECT strftime(timestamp, '%Y-%m') AS month, count(*) AS count
            FROM events GROUP BY month ORDER BY month
            """,
        ),
        "input_bytes": size,
        "md5": md5,
        "sha256": sha256,
        "publisher_release_verified": verify_release,
        "relationship_scope": (
            "Direct user-to-role, user-to-group, and user-to-app actions in the observed period. "
            "The prior state comes from the previous distinct event timestamp, or is unknown. "
            "Opposing actions at the same timestamp produce an ambiguous state. "
            "State is an event observation and does not establish effective or current access."
        ),
    }


def _write_json(path, data):
    path.parent.mkdir(parents=True, exist_ok=True)
    with TemporaryDirectory(dir=path.parent) as temp:
        pending = Path(temp) / path.name
        pending.write_text(json.dumps(data, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
        os.replace(pending, path)


def build(root, *, verify_release=True):
    root = Path(root)
    source = root / RAW
    target = root / DB
    timings = {}
    started = time.perf_counter()
    original = source.stat()
    md5, sha256 = _digest(source)
    if verify_release and md5 != MD5:
        raise ValueError("IAM CSV MD5 differs from the publisher's deposit")
    timings["hash_seconds"] = time.perf_counter() - started
    target.parent.mkdir(parents=True, exist_ok=True)
    with TemporaryDirectory(prefix=".build-", dir=target.parent) as temp:
        pending = Path(temp) / target.name
        with duckdb.connect(
            str(pending), config={"threads": THREADS, "memory_limit": MEMORY_LIMIT}
        ) as connection:
            connection.execute("SET temp_directory = ?", [str(Path(temp) / "spill")])
            phase = time.perf_counter()
            integrity = _ingest(connection, source, verify_release)
            timings["ingest_and_validate_seconds"] = time.perf_counter() - phase
            phase = time.perf_counter()
            _materialize(connection)
            summary = _summary(connection, integrity, md5, sha256, original.st_size, verify_release)
            connection.execute("CREATE TABLE metadata (summary JSON NOT NULL)")
            connection.execute("INSERT INTO metadata VALUES (?)", [json.dumps(summary)])
            connection.execute("CHECKPOINT")
            timings["materialize_and_checkpoint_seconds"] = time.perf_counter() - phase
        current = source.stat()
        if any(
            getattr(current, field) != getattr(original, field)
            for field in ("st_dev", "st_ino", "st_size", "st_mtime_ns")
        ):
            raise ValueError("IAM CSV changed during the build")
        os.replace(pending, target)
    timings["build_seconds"] = time.perf_counter() - started
    _write_json(root / REPORT / "summary.json", summary)
    _write_json(root / REPORT / "runtime.json", _measure(root, timings))
    return summary


class IamMap:
    def __init__(self, root):
        self.path = Path(root) / DB

    @contextmanager
    def _connect(self):
        if not self.path.is_file():
            raise IamMapUnavailable("Local IAM map is missing. Run python -m accessrisk.iam_map.")
        try:
            with duckdb.connect(
                str(self.path), read_only=True, config={"threads": THREADS}
            ) as connection:
                yield connection
        except duckdb.Error as exc:
            raise IamMapUnavailable("Local IAM map could not be read. Rebuild the map.") from exc

    def overview(self):
        with self._connect() as connection:
            row = connection.execute("SELECT summary FROM metadata").fetchone()
        if row is None:
            raise IamMapUnavailable("Local IAM map metadata is missing. Rebuild the map.")
        try:
            summary = json.loads(row[0])
        except (TypeError, ValueError) as exc:
            raise IamMapUnavailable("Local IAM map metadata is invalid. Rebuild the map.") from exc
        if not isinstance(summary, dict) or summary.get("schema_version") != VERSION:
            raise IamMapUnavailable("Local IAM map schema is unsupported. Rebuild the map.")
        return summary

    def entities(self, kind, query=""):
        if kind not in KINDS or not isinstance(query, str) or len(query) > 64:
            raise ValueError("Invalid IAM entity kind or query")
        with self._connect() as connection:
            items = _rows(
                connection,
                """
                SELECT token, event_count, first_timestamp, last_timestamp
                FROM entities WHERE kind = ? AND contains(token, ?)
                ORDER BY event_count DESC, token LIMIT ?
                """,
                [kind, query, LIMIT],
            )
        return {"kind": kind, "query": query, "items": items, "limit": LIMIT}

    def detail(self, kind, token):
        if kind not in KINDS or not isinstance(token, str):
            raise ValueError("Invalid IAM entity kind or token")
        if not _token_matches(kind, token):
            return None
        with self._connect() as connection:
            matches = _rows(
                connection, "SELECT * FROM entities WHERE kind = ? AND token = ?", [kind, token]
            )
            if not matches:
                return None
            edges = _rows(
                connection,
                """
                SELECT * FROM edges
                WHERE (? = 'user' AND "user" = ?) OR (kind = ? AND object = ?)
                ORDER BY latest_timestamp DESC, "user", kind, object LIMIT ?
                """,
                [kind, token, kind, token, LIMIT],
            )
            edge_receipts = _receipts(connection, edges)
            events = _rows(
                connection,
                """
                WITH recent AS (
                    SELECT event_id FROM entity_events WHERE token = ?
                    ORDER BY timestamp DESC, event_id DESC LIMIT ?
                )
                SELECT event_id, timestamp, source, action, actor, target, object
                FROM recent JOIN events USING (event_id)
                ORDER BY timestamp DESC, event_id DESC
                """,
                [token, LIMIT],
            )
        return {
            **matches[0],
            "edges": edges,
            "edge_receipts": edge_receipts,
            "events": events,
            "edge_limit": LIMIT,
            "event_limit": LIMIT,
        }

    def edge_history(self, user, object_token, as_of=""):
        if not _token_matches("user", user):
            raise ValueError("Invalid IAM user token")
        kind = next((kind for kind in KINDS[1:] if _token_matches(kind, object_token)), None)
        if kind is None:
            raise ValueError("Invalid IAM relationship object token")
        cutoff = None
        if as_of != "":
            if not isinstance(as_of, str) or not re.fullmatch(
                r"[0-9]{4}-[0-9]{2}-[0-9]{2}T[0-9]{2}:[0-9]{2}:[0-9]{2}", as_of
            ):
                raise ValueError("Invalid IAM cutoff. Use YYYY-MM-DDTHH:MM:SS.")
            cutoff = datetime.fromisoformat(as_of)
        with self._connect() as connection:
            history = _rows(
                connection,
                """
                WITH transition_times AS (
                    SELECT timestamp, count(*) AS event_count,
                           min(event_id) FILTER (WHERE action = ?) AS grant_event_id,
                           min(event_id) FILTER (WHERE action = ?) AS revoke_event_id
                    FROM events
                    WHERE target = ? AND object = ? AND action IN (?, ?)
                      AND (?::TIMESTAMP IS NULL OR timestamp <= ?::TIMESTAMP)
                    GROUP BY timestamp
                ), states AS (
                    SELECT *,
                           CASE WHEN grant_event_id IS NOT NULL AND revoke_event_id IS NOT NULL
                                    THEN 'ambiguous'
                                WHEN grant_event_id IS NOT NULL THEN 'grant' ELSE 'revoke'
                           END AS state
                    FROM transition_times
                )
                SELECT *, count(*) OVER () AS total,
                       lead(state) OVER (ORDER BY timestamp DESC) AS prior_state
                FROM states
                ORDER BY timestamp DESC LIMIT ?
                """,
                [
                    f"assign_{kind}",
                    f"unassign_{kind}",
                    user,
                    object_token,
                    f"assign_{kind}",
                    f"unassign_{kind}",
                    cutoff,
                    cutoff,
                    LIMIT,
                ],
            )
            state = history[0]["state"] if history else "unknown"
            prior_state = (history[0]["prior_state"] or "unknown") if history else "unknown"
            total = history[0]["total"] if history else 0
            for transition in history:
                del transition["total"], transition["prior_state"]
            receipts = _receipts(connection, history)
        return {
            "user": user,
            "object": object_token,
            "kind": kind,
            "as_of": as_of,
            "state": state,
            "prior_state": prior_state,
            "history": history,
            "receipts": receipts,
            "visible": len(history),
            "total": total,
            "limit": LIMIT,
        }


def _measure(root, timings):
    iam = IamMap(root)
    operations = {"overview": iam.overview, "user_list": lambda: iam.entities("user")}
    users = iam.entities("user")["items"]
    if users:
        operations["top_user_detail"] = lambda: iam.detail("user", users[0]["token"])
    for kind in KINDS[1:]:
        objects = iam.entities(kind)["items"]
        if objects and (edges := iam.detail(kind, objects[0]["token"])["edges"]):
            edge = edges[0]
            operations["edge_history"] = partial(
                iam.edge_history, edge["user"], edge["object"], edge["latest_timestamp"]
            )
            break
    queries = {}
    for name, query in operations.items():
        samples = []
        for _ in range(5):
            start = time.perf_counter()
            query()
            samples.append(time.perf_counter() - start)
        queries[name] = {"seconds": samples, "median_seconds": sorted(samples)[len(samples) // 2]}
    process_peak_rss = None
    if resource is not None:
        process_peak_rss = resource.getrusage(resource.RUSAGE_SELF).ru_maxrss
        if sys.platform != "darwin":
            process_peak_rss *= 1024
    return {
        "duckdb_version": duckdb.__version__,
        "python_version": sys.version.split()[0],
        "threads": THREADS,
        "host_os": platform.system(),
        "host_architecture": platform.machine(),
        "host_logical_cpus": os.cpu_count(),
        "build_memory_limit": MEMORY_LIMIT,
        "process_peak_rss_bytes": process_peak_rss,
        "database_bytes": (root / DB).stat().st_size,
        "query_measurement": "Five local read-only calls including a new connection per call and ambient OS cache",
        **timings,
        "queries": queries,
    }


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--root", type=Path, default=Path.cwd())
    args = parser.parse_args()
    summary = build(args.root)
    print(f"Built IAM map from {summary['event_count']:,} events.")


if __name__ == "__main__":
    main()
