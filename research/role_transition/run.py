"""Inspect a role transition, or replay the isolated demonstration and its reference."""

from __future__ import annotations

import argparse
import json
import os
import stat
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
sys.path[:0] = [str(ROOT / "src"), str(ROOT)]

from accessrisk.transfer_plan import default_catalog, solve
from research.role_transition.study import requests, study

OUTPUT = Path(__file__).with_name("results.json")
MAX_BYTES = 512 * 1024


def _object(pairs):
    row = dict(pairs)
    if len(row) != len(pairs):
        raise ValueError("duplicate_key")
    return row


def _invalid_number(_):
    raise ValueError("integer_required")


def read_json(path):
    """Read one bounded regular file. Reject duplicate keys and ambiguous numbers."""
    try:
        info = path.lstat()
        if not stat.S_ISREG(info.st_mode) or not 0 < info.st_size <= MAX_BYTES:
            raise ValueError("file_type_or_size")
        flags = os.O_RDONLY | getattr(os, "O_NOFOLLOW", 0) | getattr(os, "O_NONBLOCK", 0)
        with os.fdopen(os.open(path, flags), "rb") as stream:
            opened = os.fstat(stream.fileno())
            if not stat.S_ISREG(opened.st_mode) or not os.path.samestat(info, opened):
                raise ValueError("file_changed")
            data = stream.read(MAX_BYTES + 1)
            after = os.fstat(stream.fileno())
        if len(data) != info.st_size or info.st_mtime_ns != after.st_mtime_ns:
            raise ValueError("file_changed")
        value = json.loads(
            data.decode("utf-8"),
            object_pairs_hook=_object,
            parse_constant=_invalid_number,
            parse_float=_invalid_number,
        )
        if type(value) is not dict:
            raise ValueError("object_required")
        return value
    except (OSError, UnicodeError, ValueError, RecursionError):
        raise ValueError("invalid_or_unreadable_json") from None


def encode(data):
    text = json.dumps(data, ensure_ascii=False, sort_keys=True, indent=2, allow_nan=False)
    return (text + "\n").encode()


class _Parser(argparse.ArgumentParser):
    def error(self, message):
        self.exit(2, "Invalid transition arguments. See --help.\n")


def main():
    parser = _Parser(description=__doc__, allow_abbrev=False)
    modes = parser.add_mutually_exclusive_group()
    samples = requests()
    modes.add_argument("--check", action="store_true", help="compare the saved study byte for byte")
    modes.add_argument("--case", choices=samples, help="show the complete synthetic decision")
    modes.add_argument("--request", choices=samples, help="print the corresponding input JSON")
    modes.add_argument("--default-catalog", action="store_true", help="print the retail catalog")
    modes.add_argument("--input", type=Path, help="read one local request JSON file")
    parser.add_argument("--catalog", type=Path, help="use a local catalog with --input")
    args = parser.parse_args()
    if args.catalog and not args.input:
        parser.error("catalog without input")
    if args.input:
        try:
            req = read_json(args.input)
            catalog = read_json(args.catalog) if args.catalog else None
            result = solve(req, catalog=catalog)
        except ValueError as error:
            parser.exit(2, f"Invalid transition input ({error}).\n")
    elif args.default_catalog:
        result = default_catalog()
    elif args.case:
        result = solve(samples[args.case])
    elif args.request:
        result = samples[args.request]
    else:
        result = study()
        if args.check:
            if encode(result) != OUTPUT.read_bytes():
                parser.exit(1, "Saved transition results differ.\n")
            result = {k: v for k, v in result.items() if k != "illustrations"}
    sys.stdout.buffer.write(encode(result))


if __name__ == "__main__":
    main()
