"""Recompute the historical application review experiment from pinned local data."""

import argparse
import json
import os
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
SNAPSHOT = ROOT / "web/approval-queue-data.js"


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    mode = parser.add_mutually_exclusive_group()
    mode.add_argument("--json", action="store_true", help="print the aggregate report (default)")
    mode.add_argument("--check", action="store_true", help="recompute and verify the snapshot")
    mode.add_argument("--write-snapshot", action="store_true", help="rebuild the web snapshot")
    args = parser.parse_args()
    for key in (
        "OMP_NUM_THREADS",
        "OPENBLAS_NUM_THREADS",
        "MKL_NUM_THREADS",
        "VECLIB_MAXIMUM_THREADS",
        "BLIS_NUM_THREADS",
    ):
        os.environ[key] = "1"
    from accessrisk.approval_queue import study

    report = json.dumps(study(ROOT), sort_keys=True, separators=(",", ":"), allow_nan=False)
    snapshot = f"window.APPROVAL_QUEUE = {report};\n".encode("ascii")
    if args.check:
        if not SNAPSHOT.is_file() or SNAPSHOT.read_bytes() != snapshot:
            parser.error("Approval queue snapshot is missing or differs from recomputation")
        print("Approval queue snapshot matches all 75 held-out folds.")
    elif args.write_snapshot:
        SNAPSHOT.write_bytes(snapshot)
    else:
        print(report)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
