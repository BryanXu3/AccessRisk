"""One-use local cluster. Adapted from RowProbeKit's PostgreSQL fixture (MIT)."""

from __future__ import annotations

import os
import signal
import subprocess
import time
from contextlib import contextmanager
from pathlib import Path
from tempfile import TemporaryDirectory


@contextmanager
def private_cluster(bindir: Path):
    """Use only the trusted installation selected by the operator, never a default cluster."""
    if os.name != "posix" or os.geteuid() == 0:
        raise RuntimeError("Run as an unprivileged local account on Linux or macOS")
    root = bindir.resolve(strict=True)
    env = {k: v for k, v in os.environ.items() if not k.startswith("PG")}
    env.update(LC_ALL="C", LANG="C", TZ="UTC")
    for command in ("postgres", "initdb", "pg_isready"):
        version = subprocess.check_output(
            [root / command, "--version"], env=env, text=True, timeout=10
        )
        if "(PostgreSQL) 17." not in version:
            raise ValueError("Use a matched PostgreSQL 17 installation")
    with TemporaryDirectory(prefix="ar-grid-", dir="/tmp") as folder:
        private = Path(folder)
        if private.stat().st_mode & 0o077:
            raise RuntimeError("Expected a private directory")
        data = private / "cluster"
        subprocess.run(
            [
                root / "initdb",
                "-D",
                data,
                "--auth-local=trust",
                "--auth-host=reject",
                "--username=fixture_owner",
                "--no-locale",
                "--encoding=UTF8",
            ],
            env=env,
            check=True,
            stdout=subprocess.DEVNULL,
            timeout=60,
        )
        with (private / "startup.log").open("wb") as output:
            server = subprocess.Popen(
                [
                    root / "postgres",
                    "-D",
                    data,
                    "-k",
                    private,
                    "-p",
                    "5432",
                    "-c",
                    "unix_socket_permissions=0700",
                    "-c",
                    "listen_addresses=",
                    "-c",
                    "shared_buffers=16MB",
                    "-c",
                    "log_statement=none",
                ],
                env=env,
                stdin=subprocess.DEVNULL,
                stdout=output,
                stderr=subprocess.STDOUT,
            )
            try:
                deadline = time.monotonic() + 30
                while server.poll() is None and time.monotonic() < deadline:
                    ready = subprocess.run(
                        [
                            root / "pg_isready",
                            "-q",
                            "-h",
                            folder,
                            "-p",
                            "5432",
                            "-U",
                            "fixture_owner",
                            "-d",
                            "postgres",
                        ],
                        env=env,
                        timeout=5,
                        check=False,
                    )
                    if not ready.returncode:
                        break
                    time.sleep(0.05)
                else:
                    raise RuntimeError("Private PostgreSQL cluster did not become ready")
                yield folder
            finally:
                if server.poll() is None:
                    server.send_signal(signal.SIGINT)
                    try:
                        server.wait(timeout=15)
                    except subprocess.TimeoutExpired:
                        server.send_signal(signal.SIGQUIT)
                        server.wait(timeout=15)
