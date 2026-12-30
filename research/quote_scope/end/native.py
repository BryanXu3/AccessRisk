"""Use ten isolated accounts to test one temporary assignment's possible endings."""

import argparse
import json
import sys
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parents[3]
sys.path[:0] = [str(ROOT), str(ROOT / "src")]

from accessrisk.cross_review import sources
from accessrisk.quote_expiry import next_step, still_current
from accessrisk.quote_scope import fingerprint
from accessrisk.term_review import check
from research.odoo_sales import native as sales
from research.paired_review.grafana import VERSION, sandbox
from research.quote_scope.end.design import INTERRUPTED, START, anchor, branches
from research.quote_scope.fixture import Fixture
from research.quote_scope.native import barrier
from research.term_review.native import collect


def identity(name):
    return "End" + name, "View" + name


def check_state(f, lab, name, state):
    code, user = identity(name)
    f.check(code, state)
    check(lab.sources(user) == set(sources(state["mask"])), "Stale board access")
    check(lab.call("GET", "/api/user", user=user)["id"] == lab.ids[user], "Unrecognized account")


def observe(f, lab, name, state):
    check_state(f, lab, name, state)
    code, user = identity(name)
    actual = f.query(code, state["companies"])
    seen = lab.read(user)
    # A failed read stops the run before the next write.
    exp = {"02": ["B.self", "B.pool"], "00": [], "own": ["A.self", "A.pool"]}[state["sales"]]
    check(all(table["read"] == exp for table in actual.values()), "Quotation mismatch")
    check(
        seen == {0: [], 1: ["A.view"], 2: ["B.view"], 18: ["B.view"]}[state["mask"]],
        "Board mismatch",
    )
    return {**actual, "dashboards": seen, "sources": sources(state["mask"]), "config": state}


def restore(f, code):
    """Only the isolated comparison exercises the previously superseded configuration."""
    with f.db.manage_changes(), f.db.cursor() as cr:
        env = f.env(cr)
        f.user(env, code).write(sales.settings(env, "own/none", [f.co["A"]]))


def apply(f, lab, name, change, current):
    code, user = identity(name)
    state = change["state"]
    check_state(f, lab, name, current)
    if change["system"] == "Odoo":
        if name == "restore":
            restore(f, code)
        else:
            f.swap(code, state["sales"], state["companies"], original=current)
    else:
        lab.configure(user, sources(state["mask"]))
    start = time.monotonic()
    probe = None
    visibility = {0: 0, 1: 1, 2: 2, 18: 2}
    if diff := visibility[current["mask"]] ^ visibility[state["mask"]]:
        check(diff in (1, 2), "One visibility change at a time")
        probe = {
            "zone": "A" if diff == 1 else "B",
            "expected": bool(state["mask"] & diff),
            "samples": [],
            "outcome": "hold",
        }
        collect(lab, user, probe, start)
    return (({"board": user},), start, probe)


def observe_all(odoo, reg, lab, cases):
    grant, _ = anchor()
    staff = [(identity(name)[0], "own/none", "AB", []) for name in cases]
    f = Fixture(odoo, reg, staff)
    output = {}
    current = {}
    journal = {}
    finished = {}
    for name in cases:
        code, user = identity(name)
        lab.configure(user, ["south"])
        f.swap(code, "02", "AB")
        current[name] = START
        journal[name] = None
        output[name] = {
            "track": [{"system": "start", "probe": None, **observe(f, lab, name, START)}],
            "retry": None,
        }
    for step in range(1, 5):
        queue = {}
        for name, case in cases.items():
            if name in finished:
                continue
            cmd = None
            old = current[name]
            nxt = case["changes"][step] if len(case["changes"]) > step else None
            if name == "restore":
                if nxt is None:
                    finished[name] = ("control", "restore")
                    continue
            elif name == "drift" and step == 2:
                check(nxt["system"] == "outside", "Unexpected independent source")
            else:
                sheet = case["sheets"][0]
                last = journal[name]
                t = sheet["as_of"]
                if name in INTERRUPTED and step == (3 if name == "drift" else 2):
                    # Recreate the in-process decision from the stored acknowledgment, not the
                    # uncommitted tail of the work list. Recheck effective access and all sources.
                    last = json.loads(json.dumps(last))
                    prior = next_step(grant, sheet, last["after"], today=t, previous=last)
                    actual = observe(f, lab, name, old)
                    sheet = case["sheets"][-1]
                    authorized = still_current(
                        prior, grant, sheet, actual["config"], today=t, previous=last
                    )
                    output[name]["retry"] = {"readback": actual, "authorized": authorized}
                    check(authorized is case["retry"]["authorized"], "Reconciliation changed")
                cmd = next_step(grant, sheet, old, today=t, previous=last)
                if cmd["status"] != "step":
                    check(
                        nxt is None
                        and cmd["status"] == case["decision"]
                        and cmd["why"] == case["why"],
                        "Unexpected exit",
                    )
                    finished[name] = (cmd["status"], cmd["why"])
                    continue
                check(
                    cmd["after"] == nxt["state"] and cmd["system"] == nxt["system"],
                    "Unexpected mutation",
                )
                check(
                    still_current(cmd, grant, sheet, old, today=t, previous=last),
                    "Changed before commit",
                )
            queue[name] = (nxt, apply(f, lab, name, nxt, old), cmd)
        barrier([p for _, p, _ in queue.values()], lab)
        for name, (change, (_, _, probe), cmd) in queue.items():
            now = change["state"]
            output[name]["track"].append(
                {"system": change["system"], "probe": probe, **observe(f, lab, name, now)}
            )
            if cmd is not None:
                journal[name] = cmd
            current[name] = now
    check(set(finished) == set(cases), "Missing exit")
    for name, (status, why) in finished.items():
        output[name].update(decision=status, why=why)
    return {"cases": output, "timings": {"rpc": f.counts, "grafana_calls": lab.calls}}


def run(erp, home, reverse):
    cases = branches(reverse)
    start = time.monotonic()
    with sandbox(home.resolve()) as lab:
        lab.seed([identity(name)[1] for name in cases])
        data = sales.launch(erp.resolve(), lambda o, r: observe_all(o, r, lab, cases))
    data["source"]["grafana"] = VERSION
    data["timings"]["total_ms"] = sales.timer(start)
    return {
        "schema": "accessrisk.cover-end.v1",
        "reverse": reverse,
        "design": fingerprint(cases),
        **data,
    }


if __name__ == "__main__":
    cli = argparse.ArgumentParser(description=__doc__)
    cli.add_argument("--source", type=Path, required=True)
    cli.add_argument("--grafana", type=Path, required=True)
    cli.add_argument("--reverse", action="store_true")
    args = cli.parse_args()
    print(json.dumps(run(args.source, args.grafana, args.reverse), separators=(",", ":")))
