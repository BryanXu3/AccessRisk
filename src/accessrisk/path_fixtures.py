"""Freeze and independently verify the CERT three-event diagnostic fixtures."""

import argparse
import csv
import json
from collections import defaultdict
from datetime import datetime, timedelta
from pathlib import Path

import duckdb

ARM = "common_candidates_with_device"
WINDOW = timedelta(minutes=30)
ROW_LIMIT = 25
CATEGORIES = (
    "positive_window_end",
    "positive_equal_time",
    "positive_multiple",
    "positive_single",
    "positive_single",
    "negative_empty_file_with_day_copy",
    "negative_empty_file_without_day_copy",
    "negative_empty_file_without_day_copy",
    "negative_empty_both_device_first",
    "negative_empty_both_device_first",
    "negative_empty_both_file_first",
    "negative_empty_both_tied",
)
CANDIDATES_SQL = """
WITH ranks AS (
    SELECT day, account,
        row_number() OVER (PARTITION BY day ORDER BY score DESC, account) AS rank
    FROM read_parquet($scores)
    WHERE arm = $arm
), staged AS (
    SELECT r.*, d.connect_count, d.file_count,
        unnest([e.logon_first_id, e.logon_last_id]) AS anchor_id
    FROM ranks r
    JOIN read_parquet($evidence) e USING (day, account)
    JOIN read_parquet($user_days) d USING (day, account)
    WHERE r.account NOT IN (SELECT unnest($excluded))
)
SELECT DISTINCT s.day, s.account, s.rank, l.id, l.at, l.host, s.connect_count, s.file_count
FROM staged s JOIN logon l ON s.anchor_id = l.id AND s.account = l.account
WHERE l.action = 'Logon' AND CAST(l.at AS DATE) = s.day
    AND CAST(l.at + INTERVAL '30 minutes' AS DATE) = s.day
ORDER BY s.rank, s.day, s.account, l.at, l.id
"""


def previous_accounts(root: Path) -> list[str]:
    """Collect account fields from the released and locally retained v3–v5 JSON."""
    accounts = set()

    def visit(value):
        if isinstance(value, dict):
            if isinstance(value.get("account"), str):
                accounts.add(value["account"])
            for item in value.values():
                visit(item)
        elif isinstance(value, list):
            for item in value:
                visit(item)

    for directory in ("results", "runs"):
        for version in range(3, 6):
            for path in (root / directory / f"triage-v{version}").glob("*.json"):
                visit(json.loads(path.read_text()))
    if not accounts:
        raise ValueError("Missing the v3–v5 account fixtures.")
    return sorted(accounts)


def candidate_catalog(root: Path) -> dict[str, list[dict]]:
    """Retrieve metadata with DuckDB and classify first/last login candidates."""
    with duckdb.connect() as db:
        for source in ("logon", "device", "file"):
            action = "'FileCopy'" if source == "file" else "trim(activity)"
            db.execute(
                f"""
                CREATE TABLE {source} AS
                SELECT trim(id) AS id, strptime(date, '%m/%d/%Y %H:%M:%S') AS at,
                    "user" AS account, trim(pc) AS host, {action} AS action
                FROM read_csv(?, header=true, all_varchar=true, strict_mode=true)
                """,
                [str(root / "data/raw" / f"{source}.csv")],
            )
        db.execute(
            "CREATE TABLE anchors AS " + CANDIDATES_SQL,
            {
                "scores": str(root / "runs/device-ablation-v2/test_scores.parquet"),
                "evidence": str(root / "data/staged_device/evidence.parquet"),
                "user_days": str(root / "data/staged_device/user_day.parquet"),
                "arm": ARM,
                "excluded": previous_accounts(root),
            },
        )
        matches = {}
        for source in ("device", "file"):
            matches[source] = defaultdict(list)
            for anchor, event_id, at, host, action in db.execute(
                f"""
                SELECT a.id, e.id, e.at, e.host, e.action
                FROM anchors a JOIN {source} e ON a.account = e.account
                    AND e.at BETWEEN a.at AND a.at + INTERVAL '30 minutes'
                ORDER BY e.at, e.id
                """
            ).fetchall():
                matches[source][anchor].append((at, event_id, host, action))
        anchors = db.execute(
            "SELECT * FROM anchors ORDER BY rank, day, account, anchors.at, id"
        ).fetchall()

    catalog = defaultdict(list)
    for day, account, rank, anchor, at, host, device_count, file_count in anchors:
        devices, files = (matches[source][anchor] for source in ("device", "file"))
        same_devices = [row for row in devices if row[2] == host]
        same_files = [row for row in files if row[2] == host]
        connects = [row for row in same_devices if row[3] == "Connect"]
        # Sort by both timestamps before using either ID.
        pairs = sorted(
            (connect[0], file[0], connect[1], file[1])
            for connect in connects
            for file in same_files
            if connect[0] <= file[0]
        )
        refs = []
        categories = []
        if pairs:
            connect_time, file_time, connect_id, file_id = pairs[0]
            if all(
                (
                    any(row[1] == connect_id for row in same_devices[:ROW_LIMIT]),
                    any(row[1] == file_id for row in same_files[:ROW_LIMIT]),
                )
            ):
                refs = [f"logon:{anchor}", f"device:{connect_id}", f"file:{file_id}"]
                if file_time - at == WINDOW:
                    categories.append("positive_window_end")
                if connect_time == file_time or connect_time == at:
                    categories.append("positive_equal_time")
                categories.append("positive_multiple" if len(pairs) > 1 else "positive_single")
        elif len(same_devices) <= ROW_LIMIT and len(same_files) <= ROW_LIMIT:
            if connects and same_files:
                categories.append("negative_reversed")
            elif connects and any(file[2] != host and file[0] >= connects[0][0] for file in files):
                categories.append("negative_copy_other_host")
            elif same_files and any(
                device[3] == "Connect" and device[2] != host and device[0] <= same_files[-1][0]
                for device in devices
            ):
                categories.append("negative_connect_other_host")
            elif same_files and not devices:
                categories.append("negative_empty_device")
            elif connects and not files:
                categories.append(
                    "negative_empty_file_with_day_copy"
                    if file_count
                    else "negative_empty_file_without_day_copy"
                )
            elif not devices and not files:
                if device_count < file_count:
                    categories.append("negative_empty_both_device_first")
                elif file_count < device_count:
                    categories.append("negative_empty_both_file_first")
                else:
                    categories.append("negative_empty_both_tied")
        for category in categories:
            catalog[category].append(
                {
                    "day": day.date().isoformat(),
                    "account": account,
                    "anchor_id": f"logon:{anchor}",
                    "rank": rank,
                    "category": category,
                    "alert_counts": {"device": device_count, "file": file_count},
                    "hidden_source": None,
                    "parent_id": None,
                    "expected": "observed" if refs else "not_observed",
                    "witness_refs": refs,
                }
            )
    return catalog


def freeze(catalog: dict) -> list[dict]:
    """Select diagnostics in priority order, then add paired source masks."""
    cases = []
    used_accounts = set()
    for category in CATEGORIES:
        case = next((row for row in catalog[category] if row["account"] not in used_accounts), None)
        if case is None:
            raise ValueError(f"No unused candidate for {category}")
        used_accounts.add(case["account"])
        cases.append({"id": f"path-{len(cases) + 1:02}", **case})
    for parent, source in zip(cases[:4], ("device", "file", "device", "file"), strict=True):
        cases.append(
            {
                **parent,
                "id": f"{parent['id']}-hide-{source}",
                "category": f"masked_{source}",
                "hidden_source": source,
                "parent_id": parent["id"],
                "expected": "insufficient",
                "witness_refs": [],
            }
        )
    return cases


def verify(raw: Path, cases: list[dict]) -> list[dict]:
    """Cross-check labels and witness order with standard-library CSV parsing."""
    accounts = {case["account"] for case in cases}
    events = defaultdict(list)
    by_id = {}
    for source in ("logon", "device", "file"):
        with (raw / f"{source}.csv").open(newline="") as handle:
            for row in csv.DictReader(handle):
                if row["user"] not in accounts:
                    continue
                ref = f"{source}:{row['id'].strip()}"
                event = (
                    datetime.strptime(row["date"], "%m/%d/%Y %H:%M:%S"),
                    ref,
                    row["pc"].strip(),
                    row["activity"].strip() if source != "file" else "FileCopy",
                )
                events[(row["user"], source)].append(event)
                by_id[ref] = (row["user"], event)
    diagnostics = []
    parents = {case["id"]: case for case in cases if case["parent_id"] is None}
    for case in cases:
        account, (at, anchor_ref, host, action) = by_id[case["anchor_id"]]
        if (account, at.date().isoformat(), action) != (case["account"], case["day"], "Logon"):
            raise ValueError(f"Anchor mismatch for {case['id']}")
        scoped = {
            source: sorted(
                event
                for event in events[(account, source)]
                if at <= event[0] <= at + WINDOW and event[2] == host
            )
            for source in ("device", "file")
        }
        connects = [event for event in scoped["device"] if event[3] == "Connect"]
        counts = {
            source: sum(
                event[0].date() == at.date() and event[3] == action
                for event in events[(account, source)]
            )
            for source, action in (("device", "Connect"), ("file", "FileCopy"))
        }
        if case["alert_counts"] != counts:
            raise ValueError(f"Account-day count mismatch for {case['id']}")
        pairs = [
            (connect[0], file[0], connect[1], file[1])
            for file in scoped["file"]
            for connect in connects
            if file[0] >= connect[0]
        ]
        if case["hidden_source"]:
            parent = parents[case["parent_id"]]
            identity = ("day", "account", "anchor_id", "rank", "alert_counts")
            if parent["expected"] != "observed" or any(
                case[key] != parent[key] for key in identity
            ):
                raise ValueError(f"Invalid parent for {case['id']}")
            visible = connects if case["hidden_source"] == "file" else scoped["file"]
            if not pairs or not visible:
                raise ValueError(f"No visible witness leg for {case['id']}")
            expected, refs = "insufficient", []
        elif pairs:
            _, _, connect_ref, file_ref = min(pairs)
            if not all(
                any(event[1] == ref for event in scoped[source][:ROW_LIMIT])
                for source, ref in (("device", connect_ref), ("file", file_ref))
            ):
                raise ValueError(f"Canonical pair exceeds cap for {case['id']}")
            expected, refs = "observed", [anchor_ref, connect_ref, file_ref]
        else:
            if any(len(rows) > ROW_LIMIT for rows in scoped.values()):
                raise ValueError(f"Negative exceeds cap for {case['id']}")
            expected, refs = "not_observed", []
        if (case["expected"], case["witness_refs"]) != (expected, refs):
            raise ValueError(f"Oracle mismatch for {case['id']}")
        diagnostics.append(
            {
                "id": case["id"],
                "anchor_time": at.isoformat(),
                "host": host,
                "device_rows": len(scoped["device"]),
                "connects": len(connects),
                "file_rows": len(scoped["file"]),
                "pairs": len(pairs),
                "offset_seconds": [(by_id[ref][1][0] - at).seconds for ref in refs[1:]],
            }
        )
    return diagnostics


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--root", type=Path, default=Path.cwd())
    parser.add_argument(
        "--write", action="store_true", help="Write the freshly selected fixture manifest."
    )
    args = parser.parse_args()
    cases = freeze(candidate_catalog(args.root))
    path = args.root / "results/triage-v6/cases.json"
    diagnostics = verify(args.root / "data/raw", cases)
    if args.write:
        path.write_text(json.dumps(cases, indent=2) + "\n")
    elif cases != json.loads(path.read_text()):
        raise ValueError("Fresh selection differs from the frozen manifest.")
    print(json.dumps(diagnostics, indent=2))


if __name__ == "__main__":
    main()
