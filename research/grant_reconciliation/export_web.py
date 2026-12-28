"""Export measured states only after reconciling both input fixtures and every cell."""

from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

HERE = Path(__file__).resolve().parent
ROOT = HERE.parents[1]
sys.path[:0] = [str(ROOT / "src"), str(ROOT)]

from research.grant_reconciliation import run as duties
from research.grant_reconciliation.database import run as pg
from research.grant_reconciliation.shared import run as shared
from research.grant_reconciliation.shared import verify_live

OUTPUT = ROOT / "web/grant-comparison-data.js"


def export():
    plans = duties.study()
    if pg.encode(plans) != duties.OUTPUT.read_bytes():
        raise ValueError("Check the continuing-duty report before exporting")
    recorded = json.loads(pg.RESULTS.read_bytes())
    pg.verify(recorded)
    if pg.encode(recorded) != pg.RESULTS.read_bytes() or recorded["postgres"] != plans["postgres"]:
        raise ValueError("The database evidence differs")
    rows = [
        {k: sample[k] for k in ("id", "counts", "status", "missing", "extra", "bad_mask")}
        for sample in plans["cases"]
    ]
    model = shared.study()
    if shared.encode(model) != (shared.HERE / "results.json").read_bytes():
        raise ValueError("Recompute both employees' duties before exporting")
    live = json.loads((shared.HERE / "live_results.json").read_bytes())
    verify_live.check_saved(live, model)
    if live["postgres"] != recorded["postgres"]:
        raise ValueError("The two database snapshots have different versions")
    bundle = {"schema": "grant-comparison/2", "continuing": rows, "grid": recorded, "team": live}
    payload = json.dumps(bundle, separators=(",", ":"), sort_keys=True, ensure_ascii=True)
    return ("window.GRANT_COMPARISON = " + payload + ";\n").encode()


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__, allow_abbrev=False)
    parser.add_argument("--check", action="store_true")
    args = parser.parse_args()
    output = export()
    if args.check:
        if output != OUTPUT.read_bytes():
            raise SystemExit("Database comparison page differs")
        print("Verified 10 continuing-duty cases, 1,024 database settings and 16 multi-reader routes")
    else:
        sys.stdout.buffer.write(output)
