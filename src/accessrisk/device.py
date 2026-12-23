"""Stage CERT r4.2 removable-media telemetry alongside the frozen v1 channels."""

from __future__ import annotations

import argparse
import json
import tempfile
from pathlib import Path

import duckdb

from .dataset import (
    CHANNELS,
    DOI,
    MIRROR,
    MIRROR_REVISION,
    PUBLISHER,
    SOURCES,
    Source,
    acquire,
    annotations,
    build_events,
    create_daily_tables,
    daily_coverage,
)

DEVICE_CHANNELS = (*CHANNELS, "device")
DEVICE_COUNTS = ("connect_count", "connect_hosts")
DEVICE_SOURCES = {
    **SOURCES,
    "device.csv": Source(
        f"{MIRROR}/resolve/{MIRROR_REVISION}/r4.2/device.csv",
        28982749,
        "39925627f0219c77dbb39e5a416715298ef47c2fd25322aa44c66cb128d7291d",
    ),
}
FEATURES = {
    "logon_count": "Number of Logon events.",
    "logon_hosts": "Distinct hosts with a Logon event.",
    "file_count": "Number of simulated copies to removable media.",
    "file_hosts": "Distinct hosts with a simulated copy to removable media.",
    "connect_count": "Number of Connect events.",
    "connect_hosts": "Distinct hosts with a Connect event.",
}


def add_device_days(connection: duckdb.DuckDBPyConnection) -> None:
    connection.execute(
        """
        CREATE TABLE device_day AS
        SELECT CAST(event_at AS DATE) AS day, account,
               count(*) FILTER (WHERE activity = 'Connect') AS connect_count,
               count(DISTINCT host) FILTER (WHERE activity = 'Connect') AS connect_hosts,
               first(event_id ORDER BY event_at, event_id)
                   FILTER (WHERE activity = 'Connect') AS connect_first_id,
               last(event_id ORDER BY event_at, event_id)
                   FILTER (WHERE activity = 'Connect') AS connect_last_id
        FROM device GROUP BY day, account
        """
    )
    connection.execute(
        """
        CREATE TABLE expanded_user_day AS
        SELECT day, account,
               EXISTS (SELECT 1 FROM evaluation
                       WHERE evaluation.day = coalesce(baseline.day, device_day.day)
                         AND evaluation.account = coalesce(baseline.account, device_day.account))
                   AS label,
               coalesce(logon_count, 0) AS logon_count,
               coalesce(logon_hosts, 0) AS logon_hosts,
               coalesce(file_count, 0) AS file_count,
               coalesce(file_hosts, 0) AS file_hosts,
               coalesce(connect_count, 0) AS connect_count,
               coalesce(connect_hosts, 0) AS connect_hosts,
               baseline.account IS NOT NULL AS has_baseline_events
        FROM user_day AS baseline FULL JOIN device_day USING (day, account)
        """
    )
    connection.execute("DROP TABLE user_day")
    connection.execute("ALTER TABLE expanded_user_day RENAME TO user_day")


def stage(raw: Path, staged: Path, offline: bool = False) -> dict:
    existing_manifest = staged / "dataset.json"
    if staged.resolve() == Path("data/staged").resolve():
        raise ValueError("Use a separate output directory for device staging")
    if existing_manifest.is_file():
        existing = json.loads(existing_manifest.read_text(encoding="utf-8"))
        if existing.get("event_coverage", {}).keys() == set(CHANNELS):
            raise ValueError("Output directory contains a baseline-only staging manifest")
    acquire(raw, offline, DEVICE_SOURCES)
    staged.mkdir(parents=True, exist_ok=True)
    answer_rows, declared_incidents = annotations(raw / "answers.tar.bz2", DEVICE_CHANNELS)
    with tempfile.TemporaryDirectory(dir=staged) as directory, duckdb.connect() as connection:
        pending = Path(directory)
        build_events(connection, raw, DEVICE_CHANNELS)
        create_daily_tables(connection, answer_rows, DEVICE_CHANNELS)
        add_device_days(connection)
        coverage = daily_coverage(connection, answer_rows, declared_incidents, DEVICE_CHANNELS)
        cohort_sizes = connection.execute(
            """
            SELECT count(*) FILTER (WHERE has_baseline_events),
                   count(*) FILTER (WHERE NOT has_baseline_events),
                   count(*) FILTER (WHERE NOT has_baseline_events AND label)
            FROM user_day
            """
        ).fetchone()
        exports = {
            "user_day": "SELECT * FROM user_day ORDER BY day, account",
            "evaluation": "SELECT * FROM evaluation ORDER BY day, account, incident_id",
            "evidence": """
                SELECT day, account, logon_first_id, logon_last_id, file_first_id, file_last_id,
                       connect_first_id, connect_last_id
                FROM evidence FULL JOIN device_day USING (day, account)
                ORDER BY day, account
            """,
        }
        for table, query in exports.items():
            connection.execute(
                f"COPY ({query}) TO ? (FORMAT PARQUET)", [str(pending / f"{table}.parquet")]
            )

        baseline_days, device_only_days, device_only_positives = cohort_sizes
        manifest = {
            "dataset": "Insider Threat Test Dataset",
            "author": "Brian Lindauer",
            "publisher": PUBLISHER,
            "doi": DOI,
            "release": "r4.2",
            "license": {"name": "CC BY 4.0", "url": "https://creativecommons.org/licenses/by/4.0/"},
            "event_mirror_revision": MIRROR_REVISION,
            "sources": {
                filename: {
                    "url": source.url,
                    "bytes": source.size,
                    "sha256": source.sha256,
                    "md5": source.md5,
                    "checksum_provenance": "KiltHub" if source.md5 else "Hugging Face LFS",
                }
                for filename, source in DEVICE_SOURCES.items()
            },
            "features": FEATURES,
            "scope": {
                "aggregation": "Account-days observed in logon, file, or device source rows. "
                "Disconnect and Logoff rows contribute to roster membership.",
                "has_baseline_events": "True when the account-day occurs in the logon or file roster.",
                "label_join": "Every selected answer must match a source event by channel and ID "
                "with the same event account. Any matched event marks that account-day positive.",
                "evaluation": "Positive account-days with scenario and synthetic incident ID.",
                "evidence": "First and last Logon, FileCopy, and Connect event IDs ordered by "
                "source timestamp and ID.",
                "limitations": "Synthetic day-close data. Counts describe activity within a "
                "source calendar day. Labels cover official annotations in the selected channels.",
            },
            "roster": {
                "baseline_user_days": baseline_days,
                "device_only_user_days": device_only_days,
                "device_only_positive_user_days": device_only_positives,
            },
            **coverage,
        }
        (pending / "dataset.json").write_text(
            json.dumps(manifest, indent=2) + "\n", encoding="utf-8"
        )
        for filename in [*(f"{table}.parquet" for table in exports), "dataset.json"]:
            (pending / filename).replace(staged / filename)
    return manifest


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--raw-dir", type=Path, default=Path("data/raw"))
    parser.add_argument("--staged-dir", type=Path, default=Path("data/staged_device"))
    parser.add_argument("--offline", action="store_true", help="Require verified local inputs")
    args = parser.parse_args()
    result = stage(args.raw_dir, args.staged_dir, offline=args.offline)
    print(
        f"Staged {result['user_days']:,} observed user-days ({result['positive_user_days']:,} positive)"
    )


if __name__ == "__main__":
    main()
