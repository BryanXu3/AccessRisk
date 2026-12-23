"""Replay a synthetic four-backend connection pool in a private, disposable V3 fixture."""

import argparse
import json
import os
import re
import select
import signal
import subprocess
import tempfile
import time
from contextlib import ExitStack, contextmanager
from dataclasses import asdict
from pathlib import Path
from unittest.mock import patch
from uuid import uuid4

from accessrisk.pg_pool_study import (
    IDLE,
    ROUNDS,
    Dispatch,
    Execution,
    Reference,
    marker_for,
    publication,
    verify_format,
)
from accessrisk.postgres_audit import ASSET, DATABASE, ROLE, SESSION

if __package__:
    from . import verify_v3_postgres as v3
else:
    import verify_v3_postgres as v3

ROOT = Path(__file__).resolve().parents[1]
WEB = ROOT / "web/pooled-data.js"
WORKERS = 4
EMPLOYEES = 5


@contextmanager
def isolated_fixture(work):
    """Keep the existing Fixture initialization and retain Docker's ownership receipt."""
    v3.check(os.environ.get("DOCKER_CONTEXT") == "colima", "Use DOCKER_CONTEXT=colima.")
    image = v3.docker("image", "inspect", v3.IMAGE, "--format", "{{.Id}}")
    fixture = v3.Fixture("accessrisk-pooled-" + uuid4().hex)
    receipt = work / "owned.cid"
    invoke = v3.docker

    def capture(action, *args, **kwargs):
        if action == "run":
            v3.check(args[args.index("--network") + 1] == "none", "Unexpected fixture network.")
            args = ("--cidfile", str(receipt), "--pull=never", *args)
        return invoke(action, *args, **kwargs)

    try:
        with patch.object(v3, "docker", capture):
            fixture.launch()
        info = v3.docker(
            "container",
            "inspect",
            fixture.container,
            "--format",
            "{{.Id}} {{.Image}} {{.HostConfig.NetworkMode}}",
        )
        v3.check(info.split() == [receipt.read_text().strip(), image, "none"], "Fixture mismatch.")
        yield fixture
    finally:
        if receipt.exists():
            owned = receipt.read_text().strip()
            v3.check(bool(re.fullmatch("[a-f0-9]{64}", owned)), "Invalid fixture receipt.")
            subprocess.run(
                ["docker", "rm", "--force", owned], timeout=30, capture_output=True, check=False
            )
            v3.check(
                not v3.docker("ps", "-a", "-q", "--filter", "id=" + owned),
                "The temporary fixture did not exit.",
            )


class Backend:
    """One long-lived psql process. Commands are sent separately from reading their replies."""

    def __init__(self, fixture, role):
        self.process = subprocess.Popen(
            [
                "docker",
                "exec",
                "-i",
                "-e",
                f"PGAPPNAME={IDLE}",
                fixture.container,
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
            ],
            stdin=subprocess.PIPE,
            stdout=subprocess.PIPE,
            stderr=subprocess.DEVNULL,
        )
        self.buffer = b""
        self.sentinel = uuid4().hex.encode()

    def close(self):
        try:
            self.process.stdin.close()
            self.process.wait(timeout=5)
        except (BrokenPipeError, subprocess.TimeoutExpired):
            self.process.kill()
            self.process.wait(timeout=5)
        finally:
            self.process.stdout.close()

    def send(self, commands):
        self.process.stdin.write(commands.encode() + b"\n\\echo " + self.sentinel + b"\n")
        self.process.stdin.flush()

    def receive(self):
        deadline, lines = time.monotonic() + 15, []
        while True:
            if b"\n" not in self.buffer:
                remaining = max(0, deadline - time.monotonic())
                ready, _, _ = select.select([self.process.stdout], [], [], remaining)
                v3.check(bool(ready), "Timeout waiting for the fixture backend.")
                block = os.read(self.process.stdout.fileno(), 65536)
                v3.check(bool(block), "The fixture backend exited unexpectedly.")
                self.buffer += block
                continue
            line, self.buffer = self.buffer.split(b"\n", 1)
            if line == self.sentinel:
                return lines
            if line:
                lines.append(line.decode("ascii"))

    def query(self, sql):
        self.send(sql)
        (result,) = self.receive()
        return result.split("|")

    def identity(self):
        session, pid, app = self.query("""
            SELECT to_hex(trunc(extract(epoch FROM backend_start))::bigint) || '.' ||
                to_hex(pg_backend_pid()), pg_backend_pid(), current_setting('application_name')
            FROM pg_stat_activity WHERE pid = pg_backend_pid();
        """)
        v3.check(SESSION.fullmatch(session) and app == IDLE, "Unexpected initial session.")
        return session, int(pid)


def transaction(marker):
    v3.check(
        marker is None or re.fullmatch("accessrisk:[a-f0-9]{32}", marker),
        "Invalid generated request marker.",
    )
    tag = "" if marker is None else f"SET LOCAL application_name TO '{marker}';"
    return rf"""
        BEGIN;
        {tag}
        \set ON_ERROR_STOP off
        \o /dev/null
        SELECT marker FROM {ASSET};
        \set code :SQLSTATE
        \set count :ROW_COUNT
        \set failed :ERROR
        \o
        \set ON_ERROR_STOP on
        \if :failed
          ROLLBACK;
        \else
          COMMIT;
        \endif
        SELECT pg_backend_pid(), :'code', :'count',
            ceil(extract(epoch FROM clock_timestamp()) * 1000)::bigint,
            current_setting('application_name');
    """


def execute_round(workers, admin, orders, conditions, expected):
    # Hold only the private fixture table. Observe all four SELECTs waiting before release.
    admin.send(f"BEGIN; LOCK TABLE {ASSET} IN ACCESS EXCLUSIVE MODE;")
    admin.receive()
    pids = {order.pid for order in orders}
    try:
        for lane, worker in enumerate(workers):
            worker.send(transaction(marker_for(orders, lane, conditions[lane])))
        deadline = time.monotonic() + 8
        while True:
            (waiting,) = admin.query(f"""
                SELECT coalesce(string_agg(pid::text, ','), '-')
                FROM pg_locks WHERE relation = '{ASSET}'::regclass
                  AND mode = 'AccessShareLock' AND NOT granted;
            """)
            if waiting != "-" and {int(pid) for pid in waiting.split(",")} == pids:
                break
            v3.check(time.monotonic() < deadline, "Concurrent SELECT barrier was not observed.")
            time.sleep(0.02)
    finally:
        admin.send("COMMIT;")
        admin.receive()

    results = []
    for worker, order in zip(workers, orders, strict=True):
        (line,) = worker.receive()
        pid, code, rows, finished, app = line.split("|")
        result = Execution(order.session, int(pid), code, int(finished), int(rows), app == IDLE)
        v3.check(result.pid == order.pid and result.reset, "Session or local marker did not reset.")
        v3.check(
            (result.sqlstate, result.rows)
            == (("00000", 1) if expected == "read" else ("42501", 0)),
            "Unexpected physical client response.",
        )
        results.append(result)
    return results


def run_pool(fixture, journal):
    staff = [f"user:{uuid4()}" for _ in range(EMPLOYEES)]
    # The actor is scheduled before generating any request keys or reading a server log.
    schedule = {
        (ordinal, lane): staff[(lane + ordinal - 1) % EMPLOYEES]
        for ordinal in range(1, len(ROUNDS) + 1)
        for lane in range(WORKERS)
    }
    exports, expected_markers, reference = {}, {}, {}
    overlap_rounds, resets = 0, 0
    with ExitStack() as stack:

        def connect(role):
            backend = Backend(fixture, role)
            stack.callback(backend.close)
            return backend

        workers = [connect(ROLE) for _ in range(WORKERS)]
        admin = connect("postgres")
        connections = [worker.identity() for worker in workers]
        v3.check(
            len({pid for _, pid in connections}) == WORKERS, "Worker sessions were not distinct."
        )
        with journal.open("x", encoding="utf-8") as ledger:
            for ordinal, (expected, conditions) in enumerate(ROUNDS, 1):
                allowed = expected == "read"
                admin.send(
                    f"GRANT SELECT ON {ASSET} TO {ROLE};"
                    if allowed
                    else f"REVOKE SELECT ON {ASSET} FROM {ROLE};"
                )
                admin.receive()
                (started,) = admin.query(
                    "SELECT floor(extract(epoch FROM clock_timestamp())*1000)::bigint;"
                )
                orders = []
                for lane, (session, pid) in enumerate(connections):
                    subject = schedule[ordinal, lane]
                    order = Dispatch(
                        lane, ordinal, session, pid, subject, uuid4().hex, int(started)
                    )
                    orders.append(order)
                    ledger.write(json.dumps(asdict(order)) + "\n")
                ledger.flush()
                os.fsync(ledger.fileno())
                probe, status = admin.query(f"""
                    SELECT floor(extract(epoch FROM clock_timestamp())*1000)::bigint,
                           has_table_privilege('{ROLE}', '{ASSET}', 'SELECT');
                """)
                v3.check((status == "t") == allowed, "Role probe disagrees with the round.")
                results = execute_round(workers, admin, orders, conditions, expected)
                overlap_rounds += 1
                resets += sum(result.reset for result in results)
                for lane, condition in enumerate(conditions):
                    reference[ordinal, lane] = Reference(
                        schedule[ordinal, lane],
                        "read" if results[lane].sqlstate == "00000" else "denied",
                    )
                    expected_markers[ordinal, lane] = marker_for(orders, lane, condition) or IDLE
                    exports[ordinal, lane] = publication(
                        orders, results, lane, condition, int(probe), allowed
                    )
        v3.check(connections == [worker.identity() for worker in workers], "Backend changed.")
    dispatches = [Dispatch(**json.loads(line)) for line in journal.read_text().splitlines()]
    v3.check(
        {(d.ordinal, d.lane): d.subject for d in dispatches} == schedule,
        "Dispatch schedule mismatch.",
    )
    v3.check(len({d.request for d in dispatches}) == len(exports), "Request key collision.")
    return dispatches, exports, expected_markers, reference, overlap_rounds, resets


def run():
    with tempfile.TemporaryDirectory(prefix="pg-pool-") as folder:
        work = Path(folder)
        with isolated_fixture(work) as fixture:
            postgres = fixture.sql("SELECT current_setting('server_version_num');")
            audit = fixture.sql("SELECT extversion FROM pg_extension WHERE extname='pgaudit';")
            v3.check(
                int(postgres) // 10000 == 17 and audit.startswith("17."), "Expected PG/pgAudit 17."
            )
            dispatches, exports, markers, reference, overlap_rounds, resets = run_pool(
                fixture, work / "dispatch.jsonl"
            )
            fixture.rotate()
            files = fixture.copy_logs(work / "logs")
        csv, js = [
            verify_format(
                work / f"{ext}.sqlite",
                v3.select_format(files, "." + ext),
                dispatches,
                exports,
                reference,
            )
            for ext in ("csv", "json")
        ]
        v3.check(csv == js, "Physical events or attribution differ between CSV and JSON.")
        result, (raw, _, _) = csv
        v3.check(
            {key: event.marker for key, event in raw.items()} == markers,
            "Stored marker differs from execution.",
        )
        v3.check(result["ingested"] == len(exports) - 1, "Unexpected normalized coverage.")
        v3.check(
            [(r["wrong_attribution"], r["wrong_outcome"]) for r in result["rows"]]
            == [(4, 0), (2, 0), (0, 0)],
            "Unexpected policy comparison.",
        )
        return {
            "format": "accessrisk-pooled-postgres/v1",
            "postgres": f"{int(postgres) // 10000}.{int(postgres) % 10000}",
            "pgaudit": audit,
            "sessions": len({d.session for d in dispatches}),
            "subjects": len({d.subject for d in dispatches}),
            "rounds": len(ROUNDS),
            "overlap_rounds": overlap_rounds,
            "marker_resets": resets,
            "markers_applied": sum(marker != IDLE for marker in markers.values()),
            "observations": len(exports),
            "formats": ["csv", "json"],
            **result,
        }


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    group = parser.add_mutually_exclusive_group()
    group.add_argument("--write-web", action="store_true")
    group.add_argument("--check", action="store_true")
    args = parser.parse_args()

    def stop(signum, _):
        raise SystemExit(128 + signum)

    signal.signal(signal.SIGTERM, stop)
    result = run()
    payload = json.dumps(result, ensure_ascii=False, sort_keys=True, indent=2)
    script = f"// 由 scripts/verify_pooled_postgres.py --write-web 生成。\nwindow.POOLED_STUDY = {payload};\n"
    if args.write_web:
        WEB.write_text(script, encoding="utf-8")
    elif args.check:
        v3.check(WEB.read_text(encoding="utf-8") == script, "Saved pool summary mismatch.")
    print(payload)


if __name__ == "__main__":
    main()
