"""Verify a locally downloaded, complete-record prefix of IAM-UEBA v1."""

import argparse
import csv
import hashlib
import io
import json
import re
from collections import Counter
from datetime import datetime
from pathlib import Path

COLUMNS = (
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
)
SOURCES = frozenset(
    {
        "admin_console",
        "login_portal",
        "provisioning_api",
        "service_api",
        "system_jobs",
    }
)
ACTIONS = frozenset(
    {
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
    }
)
EVENT_ID = re.compile(r"(?:0|[1-9][0-9]*)")
TIMESTAMP = re.compile(r"[0-9]{4}-[0-9]{2}-[0-9]{2}T[0-9]{2}:[0-9]{2}:[0-9]{2}")
USER_TOKEN = re.compile(r"<user:[0-9]+>")
SESSION_TOKEN = re.compile(r"<session:[0-9]+>")
ACTION_DATA_TOKEN = re.compile(r"<(?:role|group|app|ip):[0-9]+>")


def _valid_timestamp(value: str) -> bool:
    if not TIMESTAMP.fullmatch(value):
        return False
    try:
        datetime.fromisoformat(value)
    except ValueError:
        return False
    return True


def verify_sample(path: Path, expected_sha256: str | None = None) -> dict:
    sample = path.read_bytes()
    digest = hashlib.sha256(sample).hexdigest()
    if expected_sha256 is not None and digest != expected_sha256.lower():
        raise ValueError("input SHA-256 does not match the expected digest")
    if not sample.endswith(b"\n"):
        raise ValueError("input must end at a complete CSV record boundary")

    records = csv.reader(io.StringIO(sample.decode("utf-8"), newline=""), strict=True)
    if next(records, None) != list(COLUMNS):
        raise ValueError("CSV header differs from the IAM-UEBA v1 schema")

    seen_event_ids = set()
    issues = Counter()
    action_counts = Counter()
    source_counts = Counter()
    actor_kind_counts = Counter()
    target_state_counts = Counter()
    blank_counts = Counter(dict.fromkeys(COLUMNS, 0))
    total = valid = out_of_order = 0
    first_timestamp = last_timestamp = previous_timestamp = None

    for values in records:
        total += 1
        if len(values) != len(COLUMNS):
            issues["wrong_column_count"] += 1
            continue

        event = dict(zip(COLUMNS, values))
        event_id = event["event_id"]
        timestamp = event["timestamp"]
        source = event["event_source"]
        actor = event["actor"]
        action = event["action"]
        target = event["action_target"]
        session = event["session"]
        action_data = event["action_data"]
        row_issues = []

        if not EVENT_ID.fullmatch(event_id):
            row_issues.append("invalid_event_id")
        elif event_id in seen_event_ids:
            row_issues.append("duplicate_event_id")
        else:
            seen_event_ids.add(event_id)
        if not _valid_timestamp(timestamp):
            row_issues.append("invalid_timestamp")
        if source not in SOURCES:
            row_issues.append("unknown_source")
        if action not in ACTIONS:
            row_issues.append("unknown_action")
        if actor != "system" and not USER_TOKEN.fullmatch(actor):
            row_issues.append("invalid_actor")
        if target not in ("", "unknown") and not USER_TOKEN.fullmatch(target):
            row_issues.append("invalid_target")
        if session and not SESSION_TOKEN.fullmatch(session):
            row_issues.append("invalid_session")
        if action_data and not ACTION_DATA_TOKEN.fullmatch(action_data):
            row_issues.append("invalid_action_data")

        if row_issues:
            issues.update(row_issues)
            continue

        valid += 1
        action_counts[action] += 1
        source_counts[source] += 1
        actor_kind_counts["system" if actor == "system" else "user_token"] += 1
        target_state = target if target == "unknown" else "user_token" if target else "blank"
        target_state_counts[target_state] += 1
        blank_counts.update(column for column, value in event.items() if not value)
        if previous_timestamp is not None and timestamp < previous_timestamp:
            out_of_order += 1
        previous_timestamp = timestamp
        first_timestamp = min(first_timestamp or timestamp, timestamp)
        last_timestamp = max(last_timestamp or timestamp, timestamp)

    if total == 0:
        raise ValueError("CSV prefix contains a header but no data records")

    return {
        "dataset": "IAM-UEBA v1",
        "dataset_doi": "10.5281/zenodo.22871318",
        "input_bytes": len(sample),
        "input_sha256": digest,
        "distinct_valid_format_event_ids": len(seen_event_ids),
        "total_rows": total,
        "accepted_rows": valid,
        "rejected_rows": total - valid,
        "issue_count": sum(issues.values()),
        "issues": issues,
        "observed_wall_clock_range": {"min": first_timestamp, "max": last_timestamp},
        "adjacent_timestamp_decreases": out_of_order,
        "action_counts": action_counts,
        "source_counts": source_counts,
        "actor_kind_counts": actor_kind_counts,
        "target_state_counts": target_state_counts,
        "blank_counts": blank_counts,
    }


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("prefix", type=Path, help="local CSV prefix ending at a complete record")
    parser.add_argument("--expected-sha256", help="expected SHA-256 of the complete-record prefix")
    args = parser.parse_args()
    try:
        report = verify_sample(args.prefix, args.expected_sha256)
    except (OSError, ValueError, csv.Error) as error:
        parser.exit(2, f"Sample verification failed: {error}\n")
    print(json.dumps(report, indent=2, sort_keys=True))
    return int(report["issue_count"] > 0)


if __name__ == "__main__":
    raise SystemExit(main())
