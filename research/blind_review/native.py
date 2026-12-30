"""Probe two matched accounts per case, in a fresh local Odoo and Grafana sandbox."""

import argparse
import json
import sys
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
sys.path[:0] = [str(ROOT), str(ROOT / "src")]

from research.blind_review.design import load_design
from research.blind_review.measure import schedule, verify
from research.odoo_sales import native as sales
from research.paired_review.grafana import VERSION, sandbox
from research.term_review.native import run_workers


def run(erp, boards, reverse):
    _, cards = load_design()
    report = schedule(cards, reverse)
    rows = report["cases"]
    start = time.monotonic()
    with sandbox(boards.resolve()) as lab:
        lab.seed([r["board"] for r in rows])
        setup = round((time.monotonic() - start) * 1000, 2)
        data = sales.launch(erp.resolve(), lambda o, reg: run_workers(o, reg, lab, report, rows))
        data["source"]["grafana"] = VERSION
        data["timings"].update(grafana_setup_ms=setup, grafana_calls=lab.calls)
    data["timings"]["total_ms"] = round((time.monotonic() - start) * 1000, 2)
    data = {"schema": "accessrisk.shift-observations.v1", "reverse": reverse, **data}
    verify(data, cards)
    return data


if __name__ == "__main__":
    cli = argparse.ArgumentParser(description=__doc__)
    cli.add_argument("--source", required=True, type=Path, help="Extracted Odoo source directory")
    cli.add_argument("--grafana", required=True, type=Path, help="Extracted Grafana directory")
    cli.add_argument(
        "--reverse", action="store_true", help="Reverse setup and probe order for a second run"
    )
    args = cli.parse_args()
    print(
        json.dumps(
            run(args.source, args.grafana, args.reverse), ensure_ascii=False, separators=(",", ":")
        )
    )
