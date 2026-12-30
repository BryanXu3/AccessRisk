"""Check the full paired study before building the offline account view."""

import argparse
import json
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
sys.path[:0] = [str(ROOT), str(ROOT / "src")]

from accessrisk.term_review import check
from research.quote_scope.combined.run import checked

TARGET = ROOT / "web/scope-combined.js"


def render():
    # Use decisions derived from both raw captures. Do not combine separate users' reads.
    data = checked()
    body = {
        k: data[k] for k in ("schema", "synthetic_owner_decisions", "people", "control", "summary")
    }
    compact = json.dumps(body, sort_keys=True, separators=(",", ":"), allow_nan=False)
    return ("window.QUOTE_COMBINED=" + compact.replace("<", "\\u003c") + ";\n").encode()


def main():
    parser = argparse.ArgumentParser(description=__doc__, allow_abbrev=False)
    command = parser.add_mutually_exclusive_group(required=True)
    command.add_argument("--build", action="store_true")
    command.add_argument("--check", action="store_true")
    args = parser.parse_args()
    expected = render()
    if args.build:
        TARGET.write_bytes(expected)
    check(expected == TARGET.read_bytes(), "Combined account view differs from the study")
    print("Combined account study and offline view match")


if __name__ == "__main__":
    main()
