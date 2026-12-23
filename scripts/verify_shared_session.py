"""Run serial read requests for two fixture subjects through one native PostgreSQL session."""

import argparse
import signal
import sqlite3
import subprocess
import tempfile
from pathlib import Path
from uuid import uuid4

from verify_v3_postgres import IMAGE, Fixture, check, docker, select_format, write_json

from accessrisk.postgres_audit import ASSET, ROLE, ingest, reconcile

SOURCE = "serial_fixture"
# Slot four inherits slot three's marker. A separate log record must still exist for each read.
MARKER_SLOTS = (0, 1, 2, 2, 4, 5)
EXPECTED = (
    "verified_locator",
    "verified_locator",
    "duplicate_audit",
    "missing_audit",
    "verified_locator",
    "verified_locator",
)


def execute_batch(fixture):
    subjects = [f"user:{uuid4()}" for _ in range(2)]
    keys = [uuid4().hex for _ in MARKER_SLOTS]
    fixture.sql(f"GRANT SELECT ON {ASSET} TO {ROLE};")
    started = fixture.clock_ms()
    probe = int(
        fixture.sql(f"""
        SELECT floor(extract(epoch FROM clock_timestamp()) * 1000)::bigint
        WHERE has_table_privilege('{ROLE}', '{ASSET}', 'SELECT');
    """)
    )
    # One psql process and one backend. Suppress all table contents.
    commands = [
        r"""
        SELECT to_hex(trunc(extract(epoch FROM backend_start))::bigint) || '.' ||
            to_hex(pg_backend_pid()) AS sid, pg_backend_pid() AS backend
            FROM pg_stat_activity WHERE pid = pg_backend_pid() \gset
    """
    ]
    for slot in MARKER_SLOTS:
        commands.append(rf"""
            SET application_name TO 'accessrisk:{keys[slot]}';
            \o /dev/null
            SELECT marker FROM {ASSET};
            \set result_code :SQLSTATE
            \o
            SELECT :'sid', :'backend', :'result_code',
                ceil(extract(epoch FROM clock_timestamp()) * 1000)::bigint;
        """)
    outputs = fixture.sql("\n".join(commands), role=ROLE).splitlines()
    cases = []
    for i, (key, output) in enumerate(zip(keys, outputs, strict=True)):
        session, pid, code, finished = output.split("|")
        check(code == "00000", "controlled SELECT did not complete")
        identity = {"db_role": ROLE, "asset": ASSET, "request_id": key}
        subject = subjects[i % 2]
        cases.append(
            {
                **identity,
                "subject": subject,
                "started_ms": started,
                "id": f"slot_{i + 1}",
                "receipt": {
                    **identity,
                    "subject": subject,
                    "session": session,
                    "pid": int(pid),
                    "sqlstate": code,
                    "finished_ms": int(finished),
                },
                "privilege": {**identity, "observed_ms": probe, "allowed": True},
            }
        )
    return cases


def verify_log(database, paths, cases):
    initial = ingest(database, paths, source=SOURCE)
    check(initial["added"] == len(cases), "incomplete or extra audit lines")
    check(ingest(database, paths, source=SOURCE)["added"] == 0, "replay inserted rows")
    # Only valid in this closed serial fixture. Derive line order without looking up request IDs.
    with sqlite3.connect(database) as db:
        locations = db.execute(
            "SELECT session, pid, line FROM postgres_event WHERE source=? ORDER BY line", (SOURCE,)
        ).fetchall()
    check(len({row[:2] for row in locations}) == 1, "multiple native sessions")
    bound = []
    for (session, pid, line), case in zip(locations, cases, strict=True):
        check(
            (session, pid) == (case["receipt"]["session"], case["receipt"]["pid"]),
            "receipt session mismatch",
        )
        locator = {"source": SOURCE, "session": session, "pid": pid, "line": line}
        bound.append({**case, "audit_binding": locator})

    def assess(item):
        result = reconcile(database, item, source=SOURCE, require_audit_binding=True)
        return result["details"]["request_binding_status"], result["db_outcome"]

    pairs = [assess(item) for item in bound]
    expected = [(k, "read" if k == "verified_locator" else "unknown") for k in EXPECTED]
    check(pairs == expected, "unexpected request attribution")
    swapped = assess({**bound[0], "audit_binding": bound[1]["audit_binding"]})
    check(swapped == ("binding_mismatch", "unknown"), "neighboring line accepted")
    missing = assess({**bound[-1], "receipt": None})
    check(missing == ("missing_receipt", "unknown"), "missing receipt accepted")
    return {
        "ingested": initial["added"],
        "replay_added": 0,
        "observations": [
            {"slot": i + 1, "subject": "AB"[i % 2], "status": s, "outcome": o}
            for i, (s, o) in enumerate(pairs)
        ],
        "rechecked_controls": {"neighbor_locator": swapped[0], "no_receipt": missing[0]},
    }


def run():
    image = docker("image", "inspect", IMAGE, "--format", "{{.Id}}")
    fixture = Fixture("accessrisk-serial-" + uuid4().hex[:12])
    with tempfile.TemporaryDirectory(prefix="shared-session-") as folder:
        work = Path(folder)
        try:
            fixture.launch()
            postgres = fixture.sql("SHOW server_version;")
            audit = fixture.sql("SELECT extversion FROM pg_extension WHERE extname='pgaudit';")
            cases = execute_batch(fixture)
            fixture.rotate()
            paths = fixture.copy_logs(work / "logs")
            results = [
                verify_log(work / f"{ext}.sqlite", select_format(paths, "." + ext), cases)
                for ext in ("json", "csv")
            ]
            check(results[0] == results[1], "native formats disagree")
            return {
                "postgres": postgres,
                "pgaudit": audit,
                "image": image,
                "sessions": 1,
                "subjects": 2,
                "actual_successful_reads": len(cases),
                "formats": ["json", "csv"],
                **results[0],
            }
        finally:
            subprocess.run(
                ["docker", "rm", "-f", fixture.container],
                capture_output=True,
                check=False,
                timeout=30,
            )


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--output", type=Path, required=True)
    args = parser.parse_args()

    def stop(signum, _):
        raise SystemExit(128 + signum)

    signal.signal(signal.SIGTERM, stop)
    write_json(args.output, run())
    print("Verified one native session, two fixture subjects and six reads.")
