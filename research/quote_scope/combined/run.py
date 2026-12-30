"""Reconcile both synthetic runs offline, without any application connection."""

import argparse
import json
import sys
from pathlib import Path

HERE = Path(__file__).resolve().parent
ROOT = HERE.parents[2]
sys.path[:0] = [str(ROOT), str(ROOT / "src")]

from accessrisk.quote_scope import fingerprint
from accessrisk.term_review import check
from research.blind_review.design import export_json, strict_json
from research.quote_scope.combined.measure import verify

FILES = (HERE / "forward.json", HERE / "reverse.json")
REPORT = HERE / "results.json"


def derive(files=FILES):
    first, second = [strict_json(f) for f in files]
    check(first["reverse"] is False and second["reverse"] is True, "Expected both directions")
    result, forward = verify(first)
    repeat, reverse = verify(second)
    check(fingerprint(result) == fingerprint(repeat), "Direction changed business outcomes")
    return {
        "schema": "accessrisk.combined-results.v1",
        "synthetic_owner_decisions": True,
        **result,
        "timings": [forward, reverse],
        "captures": [fingerprint(first), fingerprint(second)],
    }


def checked():
    doc = derive()
    check(REPORT.read_bytes() == export_json(doc), "Different archived results")
    return doc


def main():
    cli = argparse.ArgumentParser(description=__doc__, allow_abbrev=False)
    mode = cli.add_mutually_exclusive_group(required=True)
    mode.add_argument("--build", "--write", action="store_true")
    mode.add_argument("--check", action="store_true")
    mode.add_argument("--compare", type=Path, nargs=2, metavar=("FORWARD", "REVERSE"))
    mode.add_argument("--case", metavar="CODE")
    args = cli.parse_args()
    if args.build:
        REPORT.write_bytes(export_json(derive()))
    base = checked()
    out = base["summary"]
    if args.compare:
        out = derive(args.compare)
        check(
            all(out[k] == base[k] for k in ("summary", "people", "control")),
            "Readback differs from the archive",
        )
    if args.case:
        check(args.case in base["people"], "Unknown case")
        out = {"bounded": base["people"][args.case]}
        if args.case == base["control"]["id"]:
            out["delayed"] = base["control"]
    print(json.dumps(out, indent=2))


if __name__ == "__main__":
    main()
