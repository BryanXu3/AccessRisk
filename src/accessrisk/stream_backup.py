"""Create, verify, and restore standalone snapshots of access stream SQLite state."""

import argparse
import hashlib
import json
import os
import re
import shutil
import sqlite3
import stat
import tempfile
from collections.abc import Iterator
from contextlib import closing, contextmanager
from pathlib import Path
from typing import Any

from accessrisk.access_stream_store import _digest

_REQUIRED_TABLES = {
    "access_stream_checkpoints",
    "access_stream_batches",
    "access_stream_records",
    "access_stream_cases",
    "access_stream_revisions",
    "access_stream_reviews",
}
_SHA256 = re.compile(r"[a-fA-F0-9]{64}")
_FORMAT = "accessrisk-stream-backup/v2"


class BackupError(Exception):
    """The supplied SQLite state cannot be backed up, verified, or restored."""


def _connect(path: Path, query: str) -> sqlite3.Connection:
    return sqlite3.connect(f"{path.resolve().as_uri()}?{query}", uri=True)


def _check_digest(path: Path, expected: str | None) -> str:
    with path.open("rb") as stream:
        digest = hashlib.file_digest(stream, "sha256").hexdigest()
    if expected is not None and (not _SHA256.fullmatch(expected) or digest != expected.lower()):
        raise BackupError("snapshot SHA-256 does not match the supplied receipt")
    return digest


def _verify_snapshot(path: Path, expected: str | None = None) -> dict[str, Any]:
    if not stat.S_ISREG(path.stat().st_mode):
        raise BackupError("snapshot must be a regular file")
    with path.open("rb") as stream:
        header = stream.read(20)
    if header[:16] != b"SQLite format 3\0" or header[18:20] != b"\1\1":
        raise BackupError("snapshot must be a standalone SQLite database")
    digest = _check_digest(path, expected)
    with closing(_connect(path, "mode=ro&immutable=1")) as connection:
        connection.execute("PRAGMA trusted_schema=OFF")
        version = connection.execute("PRAGMA user_version").fetchone()[0]
        if version != 0:
            raise BackupError(f"unsupported access stream SQLite schema version: {version}")
        integrity = connection.execute("PRAGMA integrity_check").fetchall()
        if integrity != [("ok",)] or connection.execute("PRAGMA foreign_key_check").fetchone():
            raise BackupError("SQLite snapshot failed integrity checks")
        tables = {
            name
            for (name,) in connection.execute("SELECT name FROM sqlite_schema WHERE type = 'table'")
        }
        if missing := _REQUIRED_TABLES - tables:
            raise BackupError(
                f"snapshot is missing access stream tables: {', '.join(sorted(missing))}"
            )
        revisions = 0
        for evidence, frozen_sha in connection.execute(
            "SELECT evidence, sha256 FROM access_stream_revisions"
        ):
            if not isinstance(evidence, str) or _digest(evidence) != frozen_sha:
                raise BackupError("snapshot contains an invalid frozen case revision SHA-256")
            revisions += 1
        exports = 0
        if "access_stream_exports" in tables:
            for evidence, frozen_sha in connection.execute(
                "SELECT evidence, sha256 FROM access_stream_exports"
            ):
                if not isinstance(evidence, str) or _digest(evidence) != frozen_sha:
                    raise BackupError("snapshot contains an invalid frozen case export SHA-256")
                exports += 1
    return {
        "format": _FORMAT,
        "sha256": digest,
        "schema_version": version,
        "verified_revisions": revisions,
        "verified_exports": exports,
    }


@contextmanager
def _stage(destination: Path) -> Iterator[Path]:
    if os.path.lexists(destination):
        raise BackupError("destination already exists")
    descriptor, name = tempfile.mkstemp(prefix=".accessrisk-state-", dir=destination.parent)
    staged = Path(name)
    try:
        os.fchmod(descriptor, 0o600)
        yield staged
    finally:
        os.close(descriptor)
        staged.unlink(missing_ok=True)
        for suffix in ("-journal", "-wal", "-shm"):
            staged.with_name(staged.name + suffix).unlink(missing_ok=True)


def _publish(staged: Path, destination: Path) -> None:
    # The hard link publishes a verified file atomically without replacing an existing name.
    if any(
        os.path.lexists(destination.with_name(destination.name + suffix))
        for suffix in ("-journal", "-wal", "-shm")
    ):
        raise BackupError("destination has SQLite sidecar files")
    with staged.open("rb") as stream:
        os.fsync(stream.fileno())
    parent_fd = os.open(destination.parent, os.O_RDONLY)
    try:
        try:
            os.link(staged, destination)
        except FileExistsError as error:
            raise BackupError("destination already exists") from error
        try:
            os.fsync(parent_fd)
        except OSError:
            destination.unlink()
            raise
    finally:
        os.close(parent_fd)


def backup(source: str | Path, destination: str | Path) -> dict[str, Any]:
    """Back up a live initialized stream database using SQLite's online backup API."""
    source, destination = Path(source), Path(destination)
    if not source.is_file():
        raise BackupError("source must be an existing SQLite file")
    with _stage(destination) as staged:
        with (
            closing(_connect(source, "mode=ro")) as live,
            closing(sqlite3.connect(staged)) as snapshot,
        ):
            live.backup(snapshot, pages=128)
            snapshot.execute("PRAGMA journal_mode=DELETE")
        receipt = _verify_snapshot(staged)
        _publish(staged, destination)
    return receipt | {"operation": "backup", "path": str(destination.absolute())}


def verify(snapshot: str | Path, *, expected_sha256: str | None = None) -> dict[str, Any]:
    """Check SQLite integrity and all frozen case revision and export digests."""
    snapshot = Path(snapshot)
    receipt = _verify_snapshot(snapshot, expected_sha256)
    return receipt | {"operation": "verify", "path": str(snapshot.absolute())}


def restore(
    snapshot: str | Path, destination: str | Path, *, expected_sha256: str | None = None
) -> dict[str, Any]:
    """Verify a copy of the snapshot and publish it to a fresh database path."""
    snapshot, destination = Path(snapshot), Path(destination)
    if not snapshot.is_file():
        raise BackupError("snapshot must be an existing SQLite file")
    with _stage(destination) as staged:
        shutil.copyfile(snapshot, staged)
        receipt = _verify_snapshot(staged, expected_sha256)
        _publish(staged, destination)
    return receipt | {"operation": "restore", "path": str(destination.absolute())}


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    commands = parser.add_subparsers(dest="operation", required=True)
    create = commands.add_parser("backup")
    create.add_argument("source")
    create.add_argument("destination")
    check = commands.add_parser("verify")
    check.add_argument("snapshot")
    check.add_argument("--sha256", help="SHA-256 recorded independently from the snapshot")
    recover = commands.add_parser("restore")
    recover.add_argument("snapshot")
    recover.add_argument("destination")
    recover.add_argument("--sha256", help="SHA-256 recorded independently from the snapshot")
    args = parser.parse_args(argv)
    try:
        if args.operation == "backup":
            receipt = backup(args.source, args.destination)
        elif args.operation == "verify":
            receipt = verify(args.snapshot, expected_sha256=args.sha256)
        else:
            receipt = restore(args.snapshot, args.destination, expected_sha256=args.sha256)
    except (BackupError, OSError, sqlite3.Error) as error:
        parser.exit(1, f"stream_backup: {error}\n")
    print(json.dumps(receipt, sort_keys=True))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
