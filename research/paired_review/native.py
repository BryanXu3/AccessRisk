"""Disposable Odoo and Grafana instances. No connection string, custom data or remote option."""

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
from research.paired_review.study import FIXTURE, baseline, checkpoints, load, plan, verify_run


def observe(odoo, registry, lab, data):
    from werkzeug.test import Client

    start = time.perf_counter()
    rows = [r for r in data["cases"] if r["before"]]
    cards = []
    for r in rows:
        s, f, c, _ = r["before"]["state"]
        cards.append((r["erp"], s + "/" + f, c, []))
    co, users, peer = sales.seed(odoo, registry, cards)
    clients = {}
    for name, (uid, pwd, _) in users.items():
        app = Client(odoo.http.root, use_cookies=False)
        require(
            sales.rpc(app, "common", "authenticate", sales.DB, name, pwd, {}) == uid, "ERP identity"
        )
        clients[name] = app
    metrics = {"erp_seed_ms": sales.timer(start)}
    counts = {"search": 0, "read": 0}
    previous = {}
    instant = []

    def measure(r, i, state):
        t0 = time.perf_counter()
        s, f, c, mask = state
        erp, user = r["erp"], r["board"]
        old = previous.get(user)
        if old and old[:3] != state[:3]:
            with registry.cursor() as cr:
                env = odoo.api.Environment(cr, odoo.SUPERUSER_ID, {"tracking_disable": True})
                env["res.users"].browse(users[erp][0]).write(
                    sales.settings(env, s + "/" + f, [co[k] for k in c])
                )
                cr.commit()
        if not old or old[-1] != mask:
            lab.configure(user, sources(mask))
            if old:
                # Keep the immediate listing distinct from the controlled cold read.
                instant.append({"case": r["id"], "step": i, "state": state, **lab.immediate(user)})
                lab.restart()
        previous[user] = state
        setup = sales.timer(t0)
        t1 = time.perf_counter()
        reader = sales.checked_reader(
            odoo, registry, co, users, peer, clients, counts, erp, s + "/" + f, c
        )
        listed, status = reader.search(reader.companies)
        confirmed = [k for k in sales.KEYS if reader.read_one(k)]
        require(
            lab.call("GET", "/api/user", user=user)["id"] == lab.ids[user], "Unexpected identity"
        )
        grant = lab.sources(user)
        require(grant == set(sources(mask)), "Unexpected team or direct grant")
        rights = lab.read(user)
        return {
            "case": r["id"],
            "step": i,
            "state": state,
            "accounts": [erp, user],
            "list": listed,
            "status": status,
            "read": confirmed,
            "sources": sources(mask),
            "boards": rights,
            "apply_ms": setup,
            "ms": sales.timer(t1),
        }

    observed = [measure(row, i, p["state"]) for row, i, p in checkpoints(data)]
    # Reset E02 to its original configuration, replay the same changes in the other order.
    row = data["cases"][1]
    main_samples = len(instant)
    control = [measure(row, i, state) for i, state in enumerate(baseline(row))]
    metrics.update(counts)
    return {
        "timings": metrics,
        "observed": observed,
        "erp_first": control,
        "immediate_search": instant[:main_samples],
    }


def run(source, grafana):
    start = time.perf_counter()
    fixture = load(FIXTURE)
    workers = [p["board"] for p in fixture["people"] if p["board"]]
    calibration = [f"Cal{i:02d}" for i in range(32)]
    with sandbox(grafana.resolve()) as lab:
        startup = sales.timer(start)
        t0 = time.perf_counter()
        lab.seed(workers + calibration)
        seed = sales.timer(t0)
        t0 = time.perf_counter()
        probes = []
        for mask, user in enumerate(calibration):
            wanted = sources(mask)
            lab.configure(user, wanted)
            probes.append({"sources": wanted, "rights": lab.read(user)})
        calibrate = sales.timer(t0)
        t0 = time.perf_counter()
        data = plan(fixture, probes)
        planning = sales.timer(t0)
        result = sales.launch(source.resolve(), lambda o, r: observe(o, r, lab, data))
        result["calibration"] = probes
        result["source"]["grafana"] = VERSION
        result["timings"].update(
            grafana_start_ms=startup,
            grafana_seed_ms=seed,
            calibration_ms=calibrate,
            planning_ms=planning,
            grafana_calls=lab.calls,
        )
    result["timings"]["total_ms"] = sales.timer(start)
    verify_run(result)
    return result


if __name__ == "__main__":
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("--source", type=Path, required=True)
    p.add_argument("--grafana", type=Path, required=True)
    args = p.parse_args()
    print(json.dumps(run(args.source, args.grafana), ensure_ascii=False, indent=2))
