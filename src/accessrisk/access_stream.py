"""Consume durable, normalized audit batches from a dedicated local inbox."""

import argparse
import fcntl
import json
import os
import re
import stat
import time
from pathlib import Path

from .access_stream_store import AccessStreamStore, StreamConflict, StreamUnavailable

DEFAULT_STATE = Path("runs/access-stream/stream.sqlite3")
DEFAULT_TENANT = "temporal-lab"
MAX_FILE_BYTES = 1024 * 1024
NAME = re.compile(r"[0-9]{16}\.batch\.json")


def _unique(pairs):
    result = {}
    for name, value in pairs:
        if name in result:
            raise ValueError("Duplicate batch field")
        result[name] = value
    return result


def _regular_bytes(path: Path) -> bytes:
    with os.fdopen(os.open(path, os.O_RDONLY | os.O_NOFOLLOW | os.O_NONBLOCK), "rb") as source:
        if not stat.S_ISREG(os.fstat(source.fileno()).st_mode):
            raise ValueError("Only regular batch files may be read")
        data = source.read(MAX_FILE_BYTES + 1)
    if len(data) > MAX_FILE_BYTES:
        raise ValueError("Audit batch exceeds 1 MiB")
    return data


def _archive(path: Path, admitted: Path, payload: bytes) -> None:
    # Keep the same bytes across commit/ack interruption. A replay is safe if
    # the ledger committed before the worker could archive the spool file.
    if _regular_bytes(path) != payload:
        raise StreamConflict("A published batch changed after processing")
    destination = admitted / path.name
    try:
        os.link(path, destination, follow_symlinks=False)
    except FileExistsError:
        if _regular_bytes(destination) != payload:
            raise StreamConflict("An accepted file name has different batch bytes") from None
    path.unlink()


def drain_once(store: AccessStreamStore, inbox: Path, tenant: str) -> list[dict]:
    lock = inbox / ".consumer.lock"
    with os.fdopen(os.open(lock, os.O_CREAT | os.O_RDWR | os.O_NOFOLLOW, 0o600), "rb") as handle:
        try:
            fcntl.flock(handle, fcntl.LOCK_EX | fcntl.LOCK_NB)
        except BlockingIOError as error:
            raise StreamConflict("Another worker is draining this audit inbox") from error
        return _drain_locked(store, inbox, tenant)


def _drain_locked(store: AccessStreamStore, inbox: Path, tenant: str) -> list[dict]:
    accepted = inbox / "accepted"
    if accepted.is_symlink():
        raise ValueError("The accepted batch directory must be a real directory")
    accepted.mkdir(exist_ok=True)
    batches = sorted(p for p in inbox.iterdir() if NAME.fullmatch(p.name))
    results = []
    for path in batches[:128]:
        raw = _regular_bytes(path)
        batch = json.loads(raw, object_pairs_hook=_unique)
        if not isinstance(batch, dict) or batch.get("tenant") != tenant:
            raise ValueError("The batch scope does not match this worker")
        destination = accepted / path.name
        if (destination.exists() or destination.is_symlink()) and _regular_bytes(
            destination
        ) != raw:
            raise StreamConflict("An accepted file name has different batch bytes")
        result = store.append(batch)
        _archive(path, accepted, raw)
        results.append({"file": path.name, **result})
    return results


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--inbox", type=Path, required=True)
    parser.add_argument("--tenant", default=DEFAULT_TENANT)
    parser.add_argument("--state", type=Path, default=DEFAULT_STATE)
    parser.add_argument("--watch", type=float, metavar="SECONDS")
    args = parser.parse_args()
    if args.watch is not None and not 0.25 <= args.watch <= 60:
        parser.error("--watch must be between 0.25 and 60 seconds")
    if not args.inbox.is_dir():
        parser.error("--inbox must be a dedicated existing directory")
    store = AccessStreamStore(args.state)
    try:
        while True:
            results = drain_once(store, args.inbox, args.tenant)
            if results or args.watch is None:
                print(json.dumps(results, ensure_ascii=False), flush=True)
            if args.watch is None:
                return
            time.sleep(args.watch)
    except KeyboardInterrupt:
        return
    except (
        OSError,
        TypeError,
        ValueError,
        RecursionError,
        StreamConflict,
        StreamUnavailable,
    ) as error:
        parser.exit(2, f"Audit inbox stopped: {error}\n")


if __name__ == "__main__":
    main()
