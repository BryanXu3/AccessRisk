"""Build or independently check the public governance demo from local synthetic inputs."""

import argparse
import json
from pathlib import Path

from accessrisk.governance import digest
from accessrisk.governance_flow import workbench_snapshot

TARGET = Path(__file__).resolve().parents[1] / "web/governance-data.js"


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    modes = parser.add_mutually_exclusive_group(required=True)
    modes.add_argument("--build", action="store_true")
    modes.add_argument("--check", action="store_true")
    modes.add_argument("--case")
    args = parser.parse_args()
    record = workbench_snapshot()
    if args.case:
        if args.case not in record["cases"]:
            parser.error("Choose a case from " + ", ".join(record["cases"]))
        print(json.dumps(record["cases"][args.case], ensure_ascii=False, indent=2))
        return
    output = (
        "window.GOVERNANCE = "
        + json.dumps(record, ensure_ascii=False, separators=(",", ":"))
        + ";\n"
    )
    if args.build:
        TARGET.write_text(output, encoding="utf-8")
    elif TARGET.read_text(encoding="utf-8") != output:
        raise SystemExit("Governance snapshot mismatch")
    print(len(record["cases"]), "cases", len(record["fields"]), "fields", digest(record))


if __name__ == "__main__":
    main()
