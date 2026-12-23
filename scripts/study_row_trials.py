"""Run synthetic month-end row trials without changing any role or grant."""

import argparse
import json
from pathlib import Path
from tempfile import TemporaryDirectory

from accessrisk.row_trials import study

OUTPUT = Path(__file__).resolve().parents[1] / "web/row-trials-data.js"


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__, allow_abbrev=False)
    mode = parser.add_mutually_exclusive_group()
    mode.add_argument("--json", action="store_true", help="Print all trial results as JSON")
    mode.add_argument("--check", action="store_true", help="Verify the saved browser snapshot")
    mode.add_argument("--write-snapshot", action="store_true", help="Replace the browser snapshot")
    args = parser.parse_args()
    result = study()
    payload = json.dumps(result, ensure_ascii=False, sort_keys=True, separators=(",", ":"))
    if args.json:
        print(payload)
        return

    snapshot = f"window.ROW_TRIALS = {payload};\n".encode()
    if args.write_snapshot:
        with TemporaryDirectory(dir=OUTPUT.parent, prefix=".row-trials-") as directory:
            staged = Path(directory) / OUTPUT.name
            staged.write_bytes(snapshot)
            staged.replace(OUTPUT)
    elif args.check and (not OUTPUT.is_file() or OUTPUT.read_bytes() != snapshot):
        raise SystemExit("Missing or outdated row trial snapshot")
    print(json.dumps(result["summary"], sort_keys=True))


if __name__ == "__main__":
    main()
