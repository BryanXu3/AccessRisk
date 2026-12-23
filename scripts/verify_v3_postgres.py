"""Start the Docker fixture and verify PostgreSQL/pgAudit evidence using synthetic table data."""

from __future__ import annotations

import argparse
import json
import math
import os
import signal
import subprocess
import sys
import tempfile
import time
from itertools import groupby
from pathlib import Path
from uuid import uuid4

from accessrisk.postgres_audit import (
    ASSET,
    DATABASE,
    IDENTIFIER,
    ROLE,
    SUBJECT,
    ingest,
    now_ms,
    reconcile,
)

ROOT = Path(__file__).resolve().parents[1]
IMAGE = "accessrisk-v3-postgres"
DEFAULT_CASES = [
    {"id": "permitted", "mode": "read"},
    {"id": "forbidden", "mode": "denied"},
    {"id": "missing_receipt", "mode": "unknown"},
]


def docker(*args: str, input_text: str | None = None) -> str:
    process = subprocess.run(
        ["docker", *args],
        input=input_text,
        capture_output=True,
        text=True,
        timeout=120,
        check=False,
    )
    if process.returncode:
        raise RuntimeError(f"Docker {args[0]} failed with exit code {process.returncode}")
    return process.stdout.strip()


class Fixture:
    def __init__(self, container: str):
        self.container = container

    def sql(self, sql: str, *, role: str = "postgres", app: str = "v3_admin") -> str:
        return docker(
            "exec",
            "-i",
            "-e",
            f"PGAPPNAME={app}",
            self.container,
            "psql",
            "-X",
            "-A",
            "-t",
            "-q",
            "-U",
            role,
            "-d",
            DATABASE,
            "-v",
            "ON_ERROR_STOP=1",
            input_text=sql,
        )

    def launch(self) -> None:
        settings = [
            "listen_addresses=",
            "shared_preload_libraries=pgaudit",
            "logging_collector=on",
            "log_destination=csvlog,jsonlog",
            "log_directory=log",
            "log_filename=postgres-%Y%m%d-%H%M%S.log",
            "log_timezone=UTC",
            "lc_messages=C",
            "log_min_error_statement=panic",
            "log_error_verbosity=terse",
        ]
        docker(
            "run",
            "--detach",
            "--rm",
            "--name",
            self.container,
            "--network",
            "none",
            "--tmpfs",
            "/var/lib/postgresql/data",
            "-e",
            "POSTGRES_HOST_AUTH_METHOD=trust",
            IMAGE,
            "postgres",
            *(value for setting in settings for value in ("-c", setting)),
        )
        deadline = time.monotonic() + 60
        while time.monotonic() < deadline:
            try:
                # The image starts a temporary postmaster during initdb. Wait for the final one.
                if docker("exec", self.container, "cat", "/proc/1/comm") != "postgres":
                    time.sleep(0.25)
                    continue
                if self.sql("SELECT pg_current_logfile('csvlog');"):
                    break
            except RuntimeError:
                pass
            time.sleep(0.25)
        else:
            raise RuntimeError("PostgreSQL fixture did not become ready")
        self.sql(f"""
            CREATE EXTENSION IF NOT EXISTS pgaudit;
            CREATE TABLE {ASSET} (marker text NOT NULL);
            INSERT INTO {ASSET} VALUES ('v3-private-fixture-marker');
            CREATE ROLE {ROLE} LOGIN;
            ALTER ROLE {ROLE} SET pgaudit.log = 'read';
            ALTER ROLE {ROLE} SET pgaudit.log_relation = on;
            ALTER ROLE {ROLE} SET pgaudit.log_statement = off;
            ALTER ROLE {ROLE} SET pgaudit.log_parameter = off;
        """)

    def clock_ms(self) -> int:
        return int(self.sql("SELECT floor(extract(epoch FROM clock_timestamp())*1000)::bigint;"))

    def rotate(self) -> tuple[str, str]:
        previous = self.sql("SELECT pg_current_logfile('csvlog');")
        time.sleep(1.1)
        check(self.sql("SELECT pg_rotate_logfile();") == "t", "rotation request rejected")
        deadline = time.monotonic() + 10
        while time.monotonic() < deadline:
            current = self.sql("SELECT pg_current_logfile('csvlog');")
            if previous != current:
                return Path(previous).name, Path(current).name
            time.sleep(0.1)
        raise RuntimeError("PostgreSQL did not rotate its log")

    def copy_logs(self, destination: Path) -> list[Path]:
        destination.mkdir()
        directory = "/var/lib/postgresql/data/log"
        files = docker("exec", self.container, "find", directory, "-type", "f")
        paths = []
        for filename in sorted(files.splitlines()):
            path = destination / Path(filename).name
            if path.suffix not in (".csv", ".json"):
                continue
            result = subprocess.run(
                ["docker", "exec", self.container, "cat", filename],
                capture_output=True,
                check=True,
                timeout=30,
            )
            path.write_bytes(result.stdout)
            paths.append(path)
        return paths

    def execute(self, case: dict, subject: str) -> dict:
        request_id = uuid4().hex
        mode = case["mode"]
        grant = f"GRANT SELECT ON {ASSET} TO {ROLE};"
        revoke = f"REVOKE SELECT ON {ASSET} FROM {ROLE};"
        started = int(
            self.sql(
                revoke
                + f"""
            {grant if mode != "denied" else ""}
            SELECT floor(extract(epoch FROM clock_timestamp())*1000)::bigint;
        """
            )
        )
        # A separate admin connection observes the database privilege immediately before execution.
        probe_time, probe_boolean = self.sql(f"""
            SELECT floor(extract(epoch FROM clock_timestamp())*1000)::bigint,
                has_table_privilege('{ROLE}', '{ASSET}', 'SELECT');
        """).split("|")
        session, pid, status, finished = self.sql(
            rf"""
            SELECT to_hex(trunc(extract(epoch FROM backend_start))::bigint) || '.' ||
                to_hex(pg_backend_pid()) AS session_id, pg_backend_pid() AS backend_pid
                FROM pg_stat_activity WHERE pid = pg_backend_pid() \gset
            \set ON_ERROR_STOP off
            \o /dev/null
            SELECT marker FROM {ASSET};
            \set result_code :SQLSTATE
            \o
            \set ON_ERROR_STOP on
            SELECT :'session_id', :'backend_pid', :'result_code',
                ceil(extract(epoch FROM clock_timestamp())*1000)::bigint;
        """,
            role=ROLE,
            app=f"accessrisk:{request_id}",
        ).split("|")
        expected = "42501" if mode == "denied" else "00000"
        check(status == expected, f"unexpected SQLSTATE for {case['id']}")
        check(probe_boolean == ("f" if mode == "denied" else "t"), "unexpected DB privilege")
        identity = {"request_id": request_id, "db_role": ROLE, "asset": ASSET}
        return {
            **identity,
            "id": case["id"],
            "subject": subject,
            "started_ms": started,
            "privilege": {
                **identity,
                "observed_ms": int(probe_time),
                "allowed": probe_boolean == "t",
            },
            "receipt": {
                **identity,
                "subject": subject,
                "session": session,
                "pid": int(pid),
                "sqlstate": status,
                "finished_ms": int(finished),
            }
            if mode != "unknown"
            else None,
        }


def check(condition: bool, message: str) -> None:
    if not condition:
        raise RuntimeError(message)


def write_json(path: Path, payload: dict) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    with tempfile.NamedTemporaryFile(mode="w", dir=path.parent, delete=False) as temporary:
        assert temporary.name is not None
        json.dump(payload, temporary, indent=2)
        temporary.write("\n")
    os.replace(temporary.name, path)


def phase_stamp(fixture: Fixture) -> dict:
    postgres_ms = fixture.clock_ms()
    drift_ms = postgres_ms - now_ms()
    check(abs(drift_ms) < 5000, "host and fixture clocks differ by five seconds or more")
    if drift_ms > 0:
        time.sleep((drift_ms + 1) / 1000)
    return {"at_ms": now_ms(), "postgres_at_ms": postgres_ms}


def wait_for_phase(directory: Path, phase: str, timeout: int, fixture: Fixture) -> None:
    check(not (directory / f"{phase}.go").exists(), f"stale phase marker for {phase}")
    write_json(directory / f"{phase}.ready", phase_stamp(fixture))
    deadline = time.monotonic() + timeout
    while not (directory / f"{phase}.go").is_file():
        check(time.monotonic() < deadline, f"timed out waiting for {phase}.go")
        time.sleep(0.05)


def elapsed_ms(start_ns: int) -> float:
    return round((time.perf_counter_ns() - start_ns) / 1_000_000, 3)


def select_format(paths: list[Path], suffix: str) -> list[Path]:
    return [path for path in paths if path.suffix == suffix]


def recover_in_cli(cursor: Path, paths: list[Path]) -> dict:
    return json.loads(
        subprocess.run(
            [
                sys.executable,
                "-m",
                "accessrisk.postgres_audit",
                "--database",
                str(cursor),
                *(str(path) for path in paths),
            ],
            capture_output=True,
            check=True,
            text=True,
            timeout=30,
        ).stdout
    )


def verify(args: argparse.Namespace, cases: list[dict], fixture: Fixture, scratch: Path) -> dict:
    postgres_version = fixture.sql("SHOW server_version;")
    pgaudit_version = fixture.sql("SELECT extversion FROM pg_extension WHERE extname='pgaudit';")
    evidence = []
    cursor = scratch / "intake.sqlite"
    json_cursor = scratch / "intake-json.sqlite"
    rotation = None
    request_times = []
    for phase, group in groupby(cases, key=lambda case: case.get("phase")):
        if args.phase_directory:
            wait_for_phase(args.phase_directory, phase, args.phase_timeout, fixture)
        for case in group:
            if "at_ms" in case:
                time.sleep(max(0, (case["at_ms"] - now_ms()) / 1000))
            request_started = time.perf_counter_ns()
            evidence.append(fixture.execute(case, args.subject))
            request_times.append(elapsed_ms(request_started))
            if rotation is None:
                # Rotation flushes the first file even if the collector was behind the client.
                rotation = fixture.rotate()
                first_logs = fixture.copy_logs(scratch / "checkpoint")
                first_started = time.perf_counter_ns()
                first = ingest(cursor, select_format(first_logs, ".csv"))
                first_json = ingest(json_cursor, select_format(first_logs, ".json"))
                check(first["added"] == first_json["added"], "initial JSON evidence differs")
                first_ms = elapsed_ms(first_started)
                check(first["added"] >= 1, "initial checkpoint lacked the first event")
        if args.phase_directory:
            write_json(args.phase_directory / f"{phase}.done", phase_stamp(fixture))
    fixture.rotate()
    logs = fixture.copy_logs(scratch / "rotated")
    recovery_started = time.perf_counter_ns()
    recovered = recover_in_cli(cursor, select_format(logs, ".csv"))
    json_recovered = recover_in_cli(json_cursor, select_format(logs, ".json"))
    recovery_ms = elapsed_ms(recovery_started)
    json_replayed = ingest(json_cursor, select_format(logs, ".json"))
    replayed = ingest(cursor, logs)
    # A renamed copy deliberately bypasses the filename checkpoint and exercises event dedup.
    duplicate = scratch / ("copied-" + rotation[0])
    duplicate.write_bytes((scratch / "rotated" / rotation[0]).read_bytes())
    recopied = ingest(cursor, [duplicate])
    report = [reconcile(cursor, case) for case in evidence]
    json_report = [reconcile(json_cursor, case) for case in evidence]
    check(
        [{key: value for key, value in case.items() if key != "seen_ms"} for case in report]
        == [
            {key: value for key, value in case.items() if key != "seen_ms"} for case in json_report
        ],
        "native JSON and CSV events differ",
    )
    check(json_replayed["added"] == 0, "JSON replay inserted duplicate events")
    check(replayed["added"] == recopied["added"] == 0, "replay inserted duplicate events")
    check(replayed["total"] == recovered["total"] == recopied["total"], "event count changed")
    check(set(rotation).issubset(recovered["checkpoints"]), "rotated logs were not retained")
    for case, actual in zip(cases, report, strict=True):
        check(
            actual["db_outcome"] == case["mode"], f"unexpected outcome for {case['id']}: {actual}"
        )
        permission = "denied" if case["mode"] == "denied" else "allowed"
        check(actual["db_permission"] == permission, f"unexpected privilege for {case['id']}")
        check(bool(actual["audit_ref"]), f"missing native audit reference for {case['id']}")
    empty = scratch / "without-audit.sqlite"
    ingest(empty, [])
    missing_native = [reconcile(empty, case) for case in evidence]
    check(all(case["db_outcome"] == "unknown" for case in missing_native), "missing audit inferred")
    if args.evidence_output:
        write_json(args.evidence_output, {"cases": evidence})
    return {
        "postgres_version": postgres_version,
        "pgaudit_version": pgaudit_version,
        "cases": report,
        "native_log_formats": ["csvlog", "jsonlog"],
        "timings_ms": {
            "requests_measured": len(request_times),
            "request_median": sorted(request_times)[(len(request_times) - 1) // 2],
            "request_p95": sorted(request_times)[math.ceil(len(request_times) * 0.95) - 1],
            "first_ingest": first_ms,
            "both_format_recovery_cli_including_startup": recovery_ms,
        },
        "recovery": {
            "first_ingest": first,
            "after_rotation_and_reopen": recovered,
            "json_after_rotation_and_reopen": json_recovered,
            "json_matches_csv": True,
            "json_unchanged_replay_added": json_replayed["added"],
            "unchanged_replay_added": replayed["added"],
            "renamed_duplicate_added": recopied["added"],
            "native_log_missing_outcomes": {
                case["id"]: case["db_outcome"] for case in missing_native
            },
        },
    }


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--output", required=True, type=Path)
    parser.add_argument("--subject", default=f"user:{uuid4()}")
    parser.add_argument("--scenario-plan", type=Path)
    parser.add_argument("--phase-directory", type=Path)
    parser.add_argument("--phase-timeout", default=120, type=int)
    parser.add_argument("--evidence-output", type=Path)
    args = parser.parse_args()
    cases = (
        json.loads(args.scenario_plan.read_text())["cases"] if args.scenario_plan else DEFAULT_CASES
    )
    check(bool(SUBJECT.fullmatch(args.subject)), "subject must be user:<UUID>")
    check(bool(cases) and len({case["id"] for case in cases}) == len(cases), "invalid case list")
    for case in cases:
        check(bool(IDENTIFIER.fullmatch(case["id"])), "invalid case identifier")
        check(case["mode"] in ("read", "denied", "unknown"), "invalid case mode")
    if args.phase_directory:
        phases = [name for name, _ in groupby(cases, key=lambda case: case.get("phase"))]
        check(all(name and IDENTIFIER.fullmatch(name) for name in phases), "invalid phase name")
        check(len(set(phases)) == len(phases), "phase cases must be contiguous")
    if subprocess.run(
        ["docker", "image", "inspect", IMAGE], capture_output=True, check=False
    ).returncode:
        with (ROOT / "deploy/v3-postgres.Dockerfile").open() as dockerfile:
            subprocess.run(["docker", "build", "-t", IMAGE, "-"], stdin=dockerfile, check=True)
    fixture = Fixture(f"accessrisk-v3-postgres-{uuid4().hex[:12]}")

    def stop(signum, _):
        raise SystemExit(128 + signum)

    signal.signal(signal.SIGTERM, stop)
    with tempfile.TemporaryDirectory(prefix="accessrisk-v3-postgres-") as directory:
        try:
            fixture.launch()
            report = verify(args, cases, fixture, Path(directory))
        finally:
            subprocess.run(
                ["docker", "rm", "-f", fixture.container],
                capture_output=True,
                timeout=30,
                check=False,
            )
    write_json(args.output, report)
    print(f"Verified {len(cases)} PostgreSQL cases")


if __name__ == "__main__":
    main()
