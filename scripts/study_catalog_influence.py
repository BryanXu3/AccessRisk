"""Rerun the synthetic catalog study. The default prints summaries without publishing."""

import argparse
import json
import sqlite3
import sys
from pathlib import Path
from tempfile import NamedTemporaryFile

ROOT = Path(__file__).resolve().parents[1]
OUTPUT = ROOT / "web" / "influence-data.js"
if __name__ == "__main__":
    sys.dont_write_bytecode = True
    sys.path.insert(0, str(ROOT / "src"))

from accessrisk.catalog_influence import build_influence


def _publish(data: bytes) -> None:
    path = None
    try:
        with NamedTemporaryFile(dir=OUTPUT.parent, delete=False) as staged:
            path = Path(staged.name)
            staged.write(data)
        path.chmod(0o644)
        path.replace(OUTPUT)
    finally:
        if path is not None:
            path.unlink(missing_ok=True)


def main(argv=None) -> int:
    parser = argparse.ArgumentParser(description=__doc__, allow_abbrev=False)
    group = parser.add_mutually_exclusive_group()
    group.add_argument("--build", action="store_true", help="atomically replace the web data")
    group.add_argument("--check", action="store_true", help="compare the full file byte for byte")
    args = parser.parse_args(argv)
    try:
        report = build_influence()
        body = json.dumps(report, ensure_ascii=False, sort_keys=True, separators=(",", ":"))
        data = f"window.ACCESS_INFLUENCE={body};\n".encode()
        if args.check and (not OUTPUT.is_file() or OUTPUT.read_bytes() != data):
            print("Influence data missing or out of date.", file=sys.stderr)
            return 1
        if args.build:
            _publish(data)
    except (OSError, sqlite3.Error, KeyError, ValueError, TypeError, RuntimeError):
        print("Cannot reproduce or publish the synthetic study.", file=sys.stderr)
        return 1

    for mode in ("baseline", "relink", "phone_prefix", "bank_prefix"):
        rows = [row for row in report["rows"] if row["mode"] == mode]
        count = sum(row["count"] for row in rows)
        same = sum(row["same"] for row in rows)
        comparisons = sum(row["trials"] for row in rows)
        changed = [row for row in rows if row["count"] or row["same"]]
        print(
            f"{mode} pairs={len(rows)} changed_pairs={len(changed)} "
            f"changed_without_path={sum(not row['path'] for row in changed)} "
            f"comparisons={comparisons} count_changed={count} "
            f"same_size_changed={same} unchanged={comparisons - count - same}"
        )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
