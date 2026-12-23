"""Recompute the four shared-role scenarios or check the complete offline snapshot."""

import argparse
import json
import sys
from pathlib import Path
from tempfile import NamedTemporaryFile

ROOT = Path(__file__).resolve().parents[1]
OUTPUT = ROOT / "web" / "shared-review-data.js"
if __name__ == "__main__":
    sys.dont_write_bytecode = True
    sys.path.insert(0, str(ROOT / "src"))

from accessrisk.shared_review import build_study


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
        data = f"window.SHARED_REVIEW={body};\n".encode()
        if args.check and (not OUTPUT.is_file() or OUTPUT.read_bytes() != data):
            print("Missing or stale shared review snapshot.", file=sys.stderr)
            return 1
        if args.build:
            _publish(data)
        for case in report["cases"]:
            plans = case["plans"]
            viable = sum(t["cheap"] is not None for t in case["templates"])
            print(
                f"{case['key']}: {len(case['people'])} holders, {viable}/15 viable, "
                f"cheap {plans['cheap']['edits']} edits + {plans['cheap']['optional']} optional, "
                f"least {plans['least']['edits']} edits + {plans['least']['optional']} optional, "
                f"reuse first gap {plans['reused']['first']}"
            )
    except (KeyError, OSError, RuntimeError, ValueError, TypeError) as error:
        print(f"Shared review unavailable: {error}", file=sys.stderr)
        return 1
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
