"""Follow the approved sample calendar on isolated Odoo Sales and Grafana processes."""

import argparse
import json
import sys
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
sys.path[:0] = [str(ROOT), str(ROOT / "src")]
from accessrisk.cross_review import sources
from research.odoo_sales import native as sales
from research.paired_review.grafana import VERSION, require, sandbox
from research.term_review.observations import (
    SCHEDULE,
    events,
    match,
    original,
    settled,
    task,
    verify,
)


def collect(lab, user, probe, start):
    raw = lab.immediate(user)
    zone = probe["zone"]
    require(
        set(raw["listed"]) <= {"A.view", "B.view"}
        and len(set(raw["listed"])) == len(raw["listed"]),
        "Unknown dashboard",
    )
    probe["samples"].append(
        {
            "ms": round(1000 * (time.monotonic() - start), 2),
            "listed": zone + ".view" in raw["listed"],
            "get": raw["get"][zone],
        }
    )
    if settled(probe["samples"], probe["expected"]):
        probe["outcome"] = "confirmed"


def run_workers(odoo, registry, lab, report, rows):
    from werkzeug.test import Client

    t0 = time.perf_counter()
    cards = []
    current = {}
    for row in rows:
        state = row["points"][0]["before"]["state"]
        s, f, c, mask = state
        cards.append((row["erp"], s + "/" + f, c, []))
        lab.configure(row["board"], sources(mask))
        current[row["id"]] = state
    metrics = {"board_setup_ms": sales.timer(t0)}
    t0 = time.perf_counter()
    co, users, peer = sales.seed(odoo, registry, cards)
    clients = {}
    for name, (uid, pwd, _) in users.items():
        app = Client(odoo.http.root, use_cookies=False)
        require(
            sales.rpc(app, "common", "authenticate", sales.DB, name, pwd, {}) == uid, "ERP identity"
        )
        clients[name] = app
    metrics["erp_seed_ms"] = sales.timer(t0)
    counts = {"search": 0, "read": 0}
    observed = []
    wait_ms = 0
    for (when, i), batch in events(report):
        pending = []
        print("Calendar", when, "checkpoint", i, file=sys.stderr, flush=True)
        for _, row, point, stage, prev in batch:
            state = stage["state"]
            s, f, c, mask = state
            user, erp = row["board"], row["erp"]
            require(current[row["id"]] == (prev or stage)["state"], "Earlier step incomplete")
            t0 = time.perf_counter()
            if prev:
                if stage["system"] == "Odoo":
                    with registry.cursor() as cr:
                        env = odoo.api.Environment(
                            cr, odoo.SUPERUSER_ID, {"tracking_disable": True}
                        )
                        env["res.users"].browse(users[erp][0]).write(
                            sales.settings(env, s + "/" + f, [co[k] for k in c])
                        )
                        cr.commit()
                else:
                    lab.configure(user, sources(mask))
            applied = sales.timer(t0)
            begin = time.monotonic()
            probe = None
            needed = task(stage, prev)
            if needed:
                zone, goal = needed
                probe = {"zone": zone, "expected": goal, "outcome": "hold", "samples": []}
                collect(lab, user, probe, begin)
            pending.append((row, stage, prev, probe, begin, applied))
        # Never restart the process. Wait for both observations to agree twice.
        t0 = time.perf_counter()
        for offset in SCHEDULE[1:]:
            open_checks = [p for p in pending if p[3] and p[3]["outcome"] != "confirmed"]
            if not open_checks:
                break
            for row, _, _, probe, begin, _ in open_checks:
                time.sleep(max(begin + offset - time.monotonic(), 0))
                collect(lab, row["board"], probe, begin)
        wait_ms += sales.timer(t0)
        for row, stage, prev, probe, _, applied in pending:
            require(
                probe is None or probe["outcome"] == "confirmed",
                "Visibility unsettled, stop before proceeding",
            )
            t0 = time.perf_counter()
            user, erp = row["board"], row["erp"]
            state = stage["state"]
            s, f, c, mask = state
            reader = sales.checked_reader(
                odoo, registry, co, users, peer, clients, counts, erp, s + "/" + f, c
            )
            listed, status = reader.search(reader.companies)
            confirmed = [k for k in sales.KEYS if reader.read_one(k)]
            require(
                lab.call("GET", "/api/user", user=user)["id"] == lab.ids[user], "Identity drift"
            )
            require(lab.sources(user) == set(sources(mask)), "Grant drift")
            rights = lab.read(user)
            entry = {
                "case": row["id"],
                "date": when,
                "step": i,
                "accounts": [erp, user],
                "state": state,
                "sources": sources(mask),
                "status": status,
                "list": listed,
                "read": confirmed,
                "dashboards": rights,
                "apply_ms": applied,
                "read_ms": sales.timer(t0),
                "probe": probe,
            }
            match(entry, when, i, row, stage, prev)
            current[row["id"]] = state
            observed.append(entry)
    metrics.update(counts, wait_ms=round(wait_ms, 2))
    return {"timings": metrics, "observed": observed}


def run(erp, boards):
    report = original()
    rows = [row for row in report["cases"] if row["points"][0]["before"]]
    begin = time.perf_counter()
    with sandbox(boards.resolve()) as lab:
        lab.seed([row["board"] for row in rows])
        setup = sales.timer(begin)
        data = sales.launch(erp.resolve(), lambda o, reg: run_workers(o, reg, lab, report, rows))
        data["source"]["grafana"] = VERSION
        data["timings"].update(grafana_setup_ms=setup, grafana_calls=lab.calls)
    data["timings"]["total_ms"] = sales.timer(begin)
    verify(data)
    return data


if __name__ == "__main__":
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("--source", required=True, type=Path)
    p.add_argument("--grafana", required=True, type=Path)
    args = p.parse_args()
    print(json.dumps(run(args.source, args.grafana), ensure_ascii=False, indent=2))
