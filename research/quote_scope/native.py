"""Rehearse the scoped quotation migrations in fresh Sales and Grafana instances only."""

import argparse
import json
import sys
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
sys.path[:0] = [str(ROOT), str(ROOT / "src")]

from accessrisk.quote_scope import BOARD, TIERS, fingerprint
from accessrisk.term_review import check
from research.odoo_sales import native as sales
from research.paired_review.grafana import VERSION, sandbox
from research.quote_scope import controls
from research.quote_scope.design import SCHEMA, identity, points, quotes, schedule
from research.quote_scope.fixture import Fixture
from research.quote_scope.measure import controls as verify_controls
from research.term_review.native import collect
from research.term_review.observations import SCHEDULE, settled, task


def barrier(pending, lab):
    for offset in SCHEDULE[1:]:
        waiting = [entry for entry in pending if entry[2] and entry[2]["outcome"] != "confirmed"]
        if not waiting:
            break
        for item, start, probe in waiting:
            time.sleep(max(0, start + offset - time.monotonic()))
            collect(lab, item[0]["board"], probe, start)
    check(
        all(not p or settled(p["samples"], p["expected"]) for _, _, p in pending),
        "Dashboard list and GET did not settle. Stop before any further changes.",
    )


def snapshot(f, lab, item, probe):
    row, step, state, _ = item
    erp, board = row["erp"], row["board"]
    f.check(erp, state)
    observed = f.query(erp, state["companies"])
    for table in observed.values():
        check(table["read"] == quotes(state), "Quotation scope differs, stop the route")
    denied = []
    if state["sales"] in TIERS:
        denied = f.read_only(erp, state["companies"], observed["orders"]["read"][0])
    check(lab.call("GET", "/api/user", user=board)["id"] == lab.ids[board], "Dashboard identity")
    check(lab.sources(board) == set(state["sources"]), "Dashboard membership changed")
    rights = lab.read(board)
    check(rights == [k for k in state["rights"] if k in BOARD], "Dashboard read/save mismatch")
    return {
        **identity(row, step, state),
        **observed,
        "dashboards": rights,
        "denied_updates": denied,
        "probe": probe,
    }


def run(odoo, registry, lab, rows, reverse):
    cards = []
    for r in rows:
        initial = r["plan"]["before"]
        cards.append((r["erp"], initial["sales"] + "/none", initial["companies"], []))
        lab.configure(r["board"], initial["sources"])
    fixture = Fixture(odoo, registry, cards + controls.CARDS)
    experiments = controls.exercise(fixture, reverse)
    verify_controls(experiments)
    counters = fixture.counts.copy()
    fixture.counts.clear()
    checkpoints = []
    for batch in points(rows):
        print("Checkpoint", batch[0][1], "accounts", len(batch), file=sys.stderr, flush=True)
        pending = []
        for item in batch:
            row, _, state, previous = item
            erp, user = row["erp"], row["board"]
            if previous:
                check(lab.sources(user) == set(previous["sources"]), "Stale dashboard inventory")
                fixture.check(erp, previous)
                if state["system"] == "Odoo":
                    fixture.swap(erp, state["sales"], state["companies"], original=previous)
                else:
                    lab.configure(user, state["sources"])
            start = time.monotonic()
            probe = None
            if changed := task(state, previous):
                zone, goal = changed
                probe = {"zone": zone, "expected": goal, "samples": [], "outcome": "hold"}
                collect(lab, user, probe, start)
            pending.append((item, start, probe))
        barrier(pending, lab)
        checkpoints.extend(snapshot(fixture, lab, item, probe) for item, _, probe in pending)
    return {
        "controls": experiments,
        "observations": checkpoints,
        "timings": {
            "fixture_rpc": counters,
            "review_rpc": fixture.counts,
            "grafana_calls": lab.calls,
        },
    }


def capture(erp, home, reverse):
    rows = schedule(reverse)
    start = time.monotonic()
    with sandbox(home.resolve()) as lab:
        lab.seed([row["board"] for row in rows])
        data = sales.launch(erp.resolve(), lambda o, db: run(o, db, lab, rows, reverse))
    data["source"]["grafana"] = VERSION
    data["timings"]["total_ms"] = sales.timer(start)
    return {"schema": SCHEMA, "reverse": reverse, "schedule_sha256": fingerprint(rows), **data}


if __name__ == "__main__":
    cli = argparse.ArgumentParser(description=__doc__)
    cli.add_argument("--source", required=True, type=Path)
    cli.add_argument("--grafana", required=True, type=Path)
    cli.add_argument("--reverse", action="store_true")
    args = cli.parse_args()
    print(json.dumps(capture(args.source, args.grafana, args.reverse), separators=(",", ":")))
