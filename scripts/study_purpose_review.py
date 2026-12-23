"""Recompute which evidence distinguishes the next task or check the complete offline snapshot."""

import argparse
import json
import sys
from pathlib import Path
from tempfile import NamedTemporaryFile

ROOT = Path(__file__).resolve().parents[1]
OUTPUT = ROOT / "web" / "purpose-review-data.js"
if __name__ == "__main__":
    sys.dont_write_bytecode = True
    sys.path.insert(0, str(ROOT / "src"))

from accessrisk.purpose_review import build_study


def _publish(data: bytes) -> None:
    with NamedTemporaryFile(dir=OUTPUT.parent, delete=False) as staged:
        path = Path(staged.name)
    try:
        path.write_bytes(data)
        path.chmod(0o644)
        path.replace(OUTPUT)
    finally:
        path.unlink(missing_ok=True)


def main(argv=None) -> int:
    parser = argparse.ArgumentParser(description=__doc__, allow_abbrev=False)
    mode = parser.add_mutually_exclusive_group()
    mode.add_argument("--check", action="store_true", help="verify the exact bundled snapshot")
    mode.add_argument("--build", action="store_true", help="publish the local synthetic snapshot")
    args = parser.parse_args(argv)
    try:
        report = build_study()
        body = json.dumps(report, ensure_ascii=False, sort_keys=True, separators=(",", ":"))
        data = f"window.PURPOSE_REVIEW={body};\n".encode()
        if args.check and (not OUTPUT.is_file() or OUTPUT.read_bytes() != data):
            print("Missing or stale purpose review snapshot.", file=sys.stderr)
            return 1
        if args.build:
            _publish(data)
        mask, depth, first, fixed = report["states"]["------"]
        print(
            f"{mask.bit_count()} possible tasks, {len(report['states'])} evidence states, "
            f"{len(report['modes']['current']['groups'])} distinct groups per catalog. "
            f"Worst case: adaptive {depth} (start at {first}), fixed {fixed}."
        )
    except (KeyError, OSError, RuntimeError, ValueError, TypeError) as error:
        print(f"Purpose review unavailable: {error}", file=sys.stderr)
        return 1
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
