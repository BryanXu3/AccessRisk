"""Stage minimized user-day metadata from CERT r4.2 and its official answer key."""

from __future__ import annotations

import argparse
import csv
import hashlib
import io
import json
import re
import tarfile
import tempfile
from dataclasses import dataclass
from pathlib import Path
from urllib.request import urlopen

import duckdb

PUBLISHER = "https://kilthub.cmu.edu/articles/dataset/Insider_Threat_Test_Dataset/12841247/1"
DOI = "10.1184/R1/12841247.v1"
MIRROR = "https://huggingface.co/datasets/jinmang2/cert_insider_threat"
MIRROR_REVISION = "010e4562bb025ea15ea73c7a1f9231037b237ad2"
MEMBER = re.compile(r"answers/r4\.2-([123])/r4\.2-\1-([A-Z]{3}\d{4})\.csv")
CHANNELS = ("logon", "file")
AnswerEvent = tuple[str, str, str, str, str]


@dataclass(frozen=True)
class Source:
    url: str
    size: int
    sha256: str
    md5: str | None = None


SOURCES = {
    "file.csv": Source(
        f"{MIRROR}/resolve/{MIRROR_REVISION}/r4.2/file.csv",
        193055265,
        "637281bd6d8947b2cccf90bca7096e8cfad711eab1e425c61f886b0e4edfda7f",
    ),
    "logon.csv": Source(
        f"{MIRROR}/resolve/{MIRROR_REVISION}/r4.2/logon.csv",
        58514706,
        "a770601339829d544535b3cb08b2f2020a1feaa81bd88cdbfc2d452444f12a13",
    ),
    "answers.tar.bz2": Source(
        "https://ndownloader.figshare.com/files/24857828",
        1254678,
        "ed21bf921def01e97326b314f2d1fa77651a945bd31bf513095f8ac7658c9ddd",
        "c0c96eaa06915e417504f932756f58d8",
    ),
}


def verified(path: Path, source: Source) -> bool:
    if not path.is_file() or path.stat().st_size != source.size:
        return False
    sha256 = hashlib.sha256()
    md5 = hashlib.md5(usedforsecurity=False)
    with path.open("rb") as file:
        for chunk in iter(lambda: file.read(1024 * 1024), b""):
            sha256.update(chunk)
            if source.md5:
                md5.update(chunk)
    return sha256.hexdigest() == source.sha256 and (
        source.md5 is None or md5.hexdigest() == source.md5
    )


def acquire(raw: Path, offline: bool, sources: dict[str, Source] | None = None) -> None:
    raw.mkdir(parents=True, exist_ok=True)
    for filename, source in (SOURCES if sources is None else sources).items():
        path = raw / filename
        if verified(path, source):
            continue
        if offline:
            raise ValueError(f"{filename} is missing or failed integrity verification")
        with tempfile.TemporaryDirectory(dir=raw) as directory:
            pending = Path(directory) / filename
            print(f"Downloading {filename} ({source.size:,} bytes)", flush=True)
            received = 0
            with urlopen(source.url, timeout=60) as response, pending.open("wb") as output:
                for chunk in iter(lambda: response.read(1024 * 1024), b""):
                    received += len(chunk)
                    if received > source.size:
                        raise ValueError(f"{filename} exceeds the expected download size")
                    output.write(chunk)
            if not verified(pending, source):
                raise ValueError(f"{filename} failed integrity verification")
            pending.replace(path)


def annotations(
    path: Path, channels: tuple[str, ...] = CHANNELS
) -> tuple[list[AnswerEvent], dict[str, int]]:
    declared = set()
    members = set()
    events = {}
    with tarfile.open(path, "r|bz2") as archive:
        for entry in archive:
            member = MEMBER.fullmatch(entry.name)
            if not entry.isfile() or (entry.name != "answers/insiders.csv" and not member):
                continue
            stream = archive.extractfile(entry)
            if stream is None or entry.size > 2 * 1024 * 1024:
                raise ValueError("Missing or oversized official answer member")
            with stream:
                payload = stream.read()
            with io.TextIOWrapper(
                io.BytesIO(payload), encoding="utf-8-sig", newline=""
            ) as contents:
                if member is None:
                    declared.update(
                        (row["scenario"], row["user"])
                        for row in csv.DictReader(contents)
                        if row["dataset"] == "4.2"
                    )
                    continue
                scenario, account = member.groups()
                if (scenario, account) in members:
                    raise ValueError("Duplicate incident in official answer archive")
                members.add((scenario, account))
                for row in csv.reader(contents):
                    if not row or row[0] not in channels:
                        continue
                    if len(row) < 5 or not row[3].strip() or not row[1].strip():
                        raise ValueError("Inconsistent selected answer record")
                    key = (row[0], row[1].strip())
                    previous = events.setdefault(key, (row[3], account, scenario))
                    if previous != (row[3], account, scenario):
                        raise ValueError("Conflicting annotations for a source event ID")
    if not events or declared != members or not declared:
        raise ValueError("Missing or inconsistent r4.2 answer coverage")
    rows = [
        (source, event_id, event_account, actor, scenario)
        for (source, event_id), (event_account, actor, scenario) in sorted(events.items())
    ]
    counts: dict[str, int] = {}
    for scenario, _ in sorted(declared):
        counts[scenario] = counts.get(scenario, 0) + 1
    return rows, counts


def build_events(
    connection: duckdb.DuckDBPyConnection, raw: Path, channels: tuple[str, ...] = CHANNELS
) -> None:
    for channel in channels:
        activity = "'FileCopy'" if channel == "file" else "activity"
        connection.execute(
            f"""
            CREATE TABLE {channel} AS
            SELECT trim(id) AS event_id,
                   strptime(date, '%m/%d/%Y %H:%M:%S') AS event_at,
                   "user" AS account,
                   pc AS host,
                   {activity} AS activity
            FROM read_csv(?, header=true, all_varchar=true)
            """,
            [str(raw / f"{channel}.csv")],
        )
        rows, distinct_ids, invalid = connection.execute(
            f"""SELECT count(*), count(DISTINCT event_id),
                 count(*) FILTER (WHERE event_id IS NULL OR event_id = ''
                  OR event_at IS NULL OR account IS NULL OR host IS NULL OR activity IS NULL)
                FROM {channel}"""
        ).fetchone()
        if rows == 0 or rows != distinct_ids or invalid:
            raise ValueError(f"Invalid identifiers or missing metadata in {channel}.csv")
    for channel, activities in (
        ("logon", ("Logon", "Logoff")),
        ("device", ("Connect", "Disconnect")),
    ):
        if channel in channels:
            unsupported = connection.execute(
                f"SELECT count(*) FROM {channel} WHERE activity NOT IN (?, ?)", activities
            ).fetchone()[0]
            if unsupported:
                raise ValueError(f"Unexpected {channel} activity code")


def build_daily(
    connection: duckdb.DuckDBPyConnection,
    answer_rows: list[AnswerEvent],
    declared_incidents: dict[str, int],
    channels: tuple[str, ...] = CHANNELS,
) -> dict:
    create_daily_tables(connection, answer_rows, channels)
    return daily_coverage(connection, answer_rows, declared_incidents, channels)


def create_daily_tables(
    connection: duckdb.DuckDBPyConnection,
    answer_rows: list[AnswerEvent],
    channels: tuple[str, ...],
) -> None:
    connection.execute(
        "CREATE TABLE answers (source VARCHAR, event_id VARCHAR, account VARCHAR, actor VARCHAR, scenario VARCHAR)"
    )
    connection.executemany("INSERT INTO answers VALUES (?, ?, ?, ?, ?)", answer_rows)
    match_queries = [
        f"""
        SELECT '{channel}' AS source, events.event_id, CAST(event_at AS DATE) AS day,
               events.account, answers.account AS answer_account, actor, scenario
        FROM {channel} AS events
        JOIN answers ON answers.source = '{channel}' AND events.event_id = answers.event_id
        """
        for channel in channels
    ]
    connection.execute("CREATE TABLE matches AS " + " UNION ALL ".join(match_queries))
    match_count, mismatches = connection.execute(
        "SELECT count(*), count(*) FILTER (WHERE account <> answer_account) FROM matches"
    ).fetchone()
    if mismatches or match_count != len(answer_rows):
        raise ValueError(
            f"Answer join coverage failed ({match_count}/{len(answer_rows)} IDs matched, "
            f"{mismatches} account mismatches)"
        )

    connection.execute(
        """
        CREATE TABLE evidence AS
        WITH logon_day AS (
            SELECT CAST(event_at AS DATE) AS day, account,
                   count(*) FILTER (WHERE activity = 'Logon') AS logon_count,
                   count(DISTINCT host) FILTER (WHERE activity = 'Logon') AS logon_hosts,
                   count(*) FILTER (WHERE activity = 'Logoff') AS logoff_count,
                   first(event_id ORDER BY event_at, event_id)
                        FILTER (WHERE activity = 'Logon') AS logon_first_id,
                   last(event_id ORDER BY event_at, event_id)
                        FILTER (WHERE activity = 'Logon') AS logon_last_id
            FROM logon GROUP BY day, account
        ),
        file_day AS (
            SELECT CAST(event_at AS DATE) AS day, account,
                   count(*) AS file_count, count(DISTINCT host) AS file_hosts,
                   first(event_id ORDER BY event_at, event_id) AS file_first_id,
                   last(event_id ORDER BY event_at, event_id) AS file_last_id
            FROM file GROUP BY day, account
        )
        SELECT day, account, coalesce(logon_count, 0) AS logon_count,
               coalesce(logon_hosts, 0) AS logon_hosts, coalesce(file_count, 0) AS file_count,
               coalesce(file_hosts, 0) AS file_hosts, coalesce(logoff_count, 0) AS logoff_count,
               logon_first_id, logon_last_id, file_first_id, file_last_id
        FROM logon_day FULL JOIN file_day USING (day, account)
        """
    )
    connection.execute(
        """
        CREATE TABLE evaluation AS
        SELECT DISTINCT day, account, scenario, 'r4.2-' || scenario || '-' || actor AS incident_id
        FROM matches
        """
    )
    connection.execute(
        """
        CREATE TABLE user_day AS
        SELECT day, account, logon_count, logon_hosts, file_count, file_hosts, logoff_count,
               EXISTS (SELECT 1 FROM evaluation WHERE evaluation.day = evidence.day
                       AND evaluation.account = evidence.account) AS label
        FROM evidence
        """
    )


def daily_coverage(
    connection: duckdb.DuckDBPyConnection,
    answer_rows: list[AnswerEvent],
    declared_incidents: dict[str, int],
    channels: tuple[str, ...],
) -> dict:
    total, accounts, first_day, last_day, positives = connection.execute(
        """SELECT count(*), count(DISTINCT account), min(day), max(day),
           count(*) FILTER (WHERE label) FROM user_day"""
    ).fetchone()
    coverage = {
        channel: {
            "raw_event_rows": connection.execute(f"SELECT count(*) FROM {channel}").fetchone()[0],
            "annotated_unique_ids": connection.execute(
                "SELECT count(*) FROM answers WHERE source = ?", [channel]
            ).fetchone()[0],
            "matched_unique_ids": connection.execute(
                "SELECT count(*) FROM matches WHERE source = ?", [channel]
            ).fetchone()[0],
        }
        for channel in channels
    }
    incidents = {
        scenario: (count, days)
        for scenario, count, days in connection.execute(
            "SELECT scenario, count(DISTINCT incident_id), count(*) FROM evaluation GROUP BY scenario"
        ).fetchall()
    }
    return {
        "user_days": total,
        "accounts": accounts,
        "first_day": first_day.isoformat(),
        "last_day": last_day.isoformat(),
        "positive_user_days": positives,
        "unlabelled_user_days": total - positives,
        "event_coverage": coverage,
        "positive_evaluation_coverage_by_scenario": {
            scenario: {
                "declared_incidents": declared,
                "incidents": incidents.get(scenario, (0, 0))[0],
                "incident_days": incidents.get(scenario, (0, 0))[1],
            }
            for scenario, declared in sorted(declared_incidents.items())
        },
        "matched_events_with_different_incident_actor": sum(
            event_account != actor for _, _, event_account, actor, _ in answer_rows
        ),
    }


def stage(raw: Path, staged: Path, offline: bool = False) -> dict:
    acquire(raw, offline)
    staged.mkdir(parents=True, exist_ok=True)
    answer_rows, declared_incidents = annotations(raw / "answers.tar.bz2")
    with tempfile.TemporaryDirectory(dir=staged) as directory, duckdb.connect() as connection:
        pending = Path(directory)
        build_events(connection, raw)
        counts = build_daily(connection, answer_rows, declared_incidents)
        exports = {
            "user_day": "day, account",
            "evidence": "day, account",
            "evaluation": "day, account, incident_id",
        }
        for table, ordering in exports.items():
            columns = (
                "*"
                if table != "evidence"
                else ("day, account, logon_first_id, logon_last_id, file_first_id, file_last_id")
            )
            connection.execute(
                f"COPY (SELECT {columns} FROM {table} ORDER BY {ordering}) TO ? (FORMAT PARQUET)",
                [str(pending / f"{table}.parquet")],
            )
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
                for filename, source in SOURCES.items()
            },
            "publisher_r4.2_archive": {
                "bytes": 4824287500,
                "sha256": "586446b00e83ce5cdabf9dc889b0b6e7a9f44556cee3c03d39445d790122556c",
                "used": False,
                "reason": "The 4.82 GB archive contains additional streams; this replay uses two pinned CSVs.",
            },
            "physical_meaning": {
                "logon": "Simulated computer Logon and Logoff, with unlocks counted as Logon.",
                "file": "Simulated copies to removable media, not general file reads or writes.",
            },
            "scope": {
                "aggregation": "Retrospective source-calendar account-day over observed logon or file rows.",
                "label_join": "Unique answer (source, event ID) joined to source (source, event ID); "
                "event-account equality verified; any match in that observed account-day "
                "is positive. The incident actor can differ from the event account.",
                "features": "Logon counts and distinct Logon hosts exclude Logoff; file counts and "
                "distinct file hosts use all file rows. Logoff count is reported separately.",
                "evidence": "First and last Logon or file event IDs ordered by source timestamp and ID. "
                "Evidence contains no label fields and resolves by channel and event ID.",
                "evaluation": "Only annotated positive account-days, with scenario and synthetic incident ID.",
                "excluded": "Emails, web activity, device activity, LDAP, names, paths, file contents and "
                "answers from unselected channels do not enter staged outputs.",
                "limitations": "Synthetic data; labels reflect only official annotations in selected "
                "channels. Missing source days are absent. No new scenarios were injected. "
                "A day-level snapshot uses all available events in its calendar day.",
            },
            **counts,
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
    parser.add_argument("--staged-dir", type=Path, default=Path("data/staged"))
    parser.add_argument(
        "--offline", action="store_true", help="Require already verified local inputs"
    )
    args = parser.parse_args()
    result = stage(args.raw_dir, args.staged_dir, offline=args.offline)
    print(
        f"Staged {result['user_days']:,} observed user-days ({result['positive_user_days']:,} positive)"
    )


if __name__ == "__main__":
    main()
