"""Build or verify paired SQLite catalog scans and access-review simulations."""

from __future__ import annotations

import argparse
import hashlib
import json
from pathlib import Path

from accessrisk.catalog_changes import study

OUTPUT = Path(__file__).resolve().parents[1] / "web/catalog-changes-data.js"


def encode(result):
    payload = json.dumps(result, ensure_ascii=False, sort_keys=True, separators=(",", ":"))
    return f"window.CATALOG_CHANGES = {payload};\n".encode()


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    mode = parser.add_mutually_exclusive_group(required=True)
    mode.add_argument("--build", action="store_true")
    mode.add_argument("--check", action="store_true")
    args = parser.parse_args()
    result = study()
    body = encode(result)
    if args.build:
        OUTPUT.write_bytes(body)
    elif OUTPUT.read_bytes() != body:
        raise SystemExit("Published catalog change results differ from the paired scans")
    print(
        json.dumps(
            {
                **result["summary"],
                "sha256": hashlib.sha256(body).hexdigest(),
                "cases": {
                    c["id"]: {
                        "people": c["impact"]["people"],
                        "request": c["request"]["after"]["code"],
                    }
                    for c in result["cases"]
                },
            },
            indent=2,
        )
    )


if __name__ == "__main__":
    main()
