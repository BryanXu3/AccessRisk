"""Post-panel experiment. Can a blocked case lose surplus without changing its business scope?"""

import argparse
import json
import sys
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
sys.path[:0] = [str(ROOT), str(ROOT / "src")]

from accessrisk.residual_review import MODES, triage
from accessrisk.term_review import check, keys
from research.blind_review.design import (
    ARMS,
    HERE,
    digest,
    encoded,
    load_design,
    model,
)
from research.blind_review.measure import schedule, verify

CAPTURES = (HERE / "relief-forward.json", HERE / "relief-reverse.json")


def scenarios(cards):
    catalog = model()
    pending = triage(cards, catalog)
    by_id = {card["id"]: card["before"] for card in cards}
    # Reuse the two-slot matched harness. Slot E now tests dashboard-only changes,
    # slot R adds the option of a sales downgrade. These are separate sandbox runs.
    return [
        {
            "id": row["id"],
            "before": by_id[row["id"]],
            **{slot: row[mode] for slot, mode in zip(ARMS, MODES, strict=True)},
        }
        for row in pending
    ], pending


def unpack(record, cases):
    keys(record, "schema schedule_sha256 roles capture")
    check(
        record["schema"] == "accessrisk.limited-reduction.v1"
        and record["schedule_sha256"] == digest(encoded(cases))
        and record["roles"] == {"E": "boards", "R": "sales"},
        "Different reduction experiment",
    )
    return record["capture"]


def run(erp, boards, reverse):
    from research.odoo_sales import native as sales
    from research.paired_review.grafana import VERSION, sandbox
    from research.term_review.native import run_workers

    _, cards = load_design()
    cases, _ = scenarios(cards)
    report = schedule(cases, reverse)
    rows = report["cases"]
    start = time.monotonic()
    with sandbox(boards.resolve()) as lab:
        lab.seed([r["board"] for r in rows])
        setup = round((time.monotonic() - start) * 1000, 2)
        data = sales.launch(erp.resolve(), lambda o, reg: run_workers(o, reg, lab, report, rows))
        data["source"]["grafana"] = VERSION
        data["timings"].update(grafana_setup_ms=setup, grafana_calls=lab.calls)
    data["timings"]["total_ms"] = round((time.monotonic() - start) * 1000, 2)
    capture = {"schema": "accessrisk.shift-observations.v1", "reverse": reverse, **data}
    verify(capture, cases)
    return {
        "schema": "accessrisk.limited-reduction.v1",
        "schedule_sha256": digest(encoded(cases)),
        "roles": {"E": "boards", "R": "sales"},
        "capture": capture,
    }


if __name__ == "__main__":
    cli = argparse.ArgumentParser(description=__doc__)
    cli.add_argument("--source", required=True, type=Path)
    cli.add_argument("--grafana", required=True, type=Path)
    cli.add_argument("--reverse", action="store_true")
    args = cli.parse_args()
    print(
        json.dumps(
            run(args.source, args.grafana, args.reverse), ensure_ascii=False, separators=(",", ":")
        )
    )
