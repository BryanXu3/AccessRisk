"""Publish only the checked, bundled synthetic rehearsal. Local imports stay offline."""

import argparse
import json
from pathlib import Path

from accessrisk.review_intake import build_report, encode

ROOT = Path(__file__).resolve().parents[1]


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    modes = parser.add_mutually_exclusive_group(required=True)
    modes.add_argument("--build", action="store_true")
    modes.add_argument("--check", action="store_true")
    args = parser.parse_args()
    samples = ROOT / "examples/access-review"
    js = ""
    for folder, filename, key in (
        ("csv", "report.json", "ACCESS_REHEARSAL"),
        ("handover", "handover.json", "ACCESS_HANDOVERS"),
        ("boundary", "boundary.json", "ACCESS_BOUNDARIES"),
    ):
        sample = build_report(samples / folder)
        if sample.get("synthetic") is not True or sample.get("read_only") is not True:
            raise SystemExit("Expected the bundled synthetic dry run")
        payload = encode(sample)
        if args.build:
            (samples / filename).write_bytes(payload)
        elif (samples / filename).read_bytes() != payload:
            raise SystemExit(f"Rehearsal input changed in {folder}")
        js += (
            f"window.{key} = "
            + json.dumps(sample, ensure_ascii=False, separators=(",", ":"))
            + ";\n"
        )
    target = ROOT / "web/governance-intake-data.js"
    if args.build:
        target.write_text(js)
    elif target.read_text() != js:
        raise SystemExit("Rehearsal snapshot mismatch")


if __name__ == "__main__":
    main()
