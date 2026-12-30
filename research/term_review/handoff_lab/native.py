"""Run three matched pairs of subjects in disposable instances. No external endpoint option."""

import argparse
import json
import sys
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parents[3]
sys.path[:0] = [str(ROOT), str(ROOT / "src")]

from accessrisk.cross_review import SOURCES
from research.odoo_sales import native as sales
from research.paired_review.grafana import VERSION, require, sandbox
from research.term_review.handoff_lab.snapshots import (
    SUBJECTS,
    TWINS,
    WORKERS,
    identities,
    load_reports,
    read_back,
    replace,
    review,
)
from research.term_review.native import collect
from research.term_review.observations import SCHEDULE, check_probe


def erp_grants(odoo, registry, co, code, users):
    """Inspect only the configured lab namespace, independent of the approval and plan."""
    with registry.cursor() as cr:
        env = odoo.api.Environment(cr, odoo.SUPERUSER_ID, {})
        user = env["res.users"].browse(users[code][0])
        require(
            user.active and user.login == code and user.company_id.id == co["A"], "ERP identity"
        )
        ids = set(user.company_ids.ids)
        require(co["A"] in ids and ids <= set(co.values()), "Unknown company")
        membership = {
            group
            for group in set().union(*sales.GROUPS.values())
            if env.ref(group) in user.groups_id
        }
        require(membership == set(sales.GROUPS["own"]), "Outside the lab sales-only contract")
        return ["own", "none", "AB" if co["B"] in ids else "A"]


def process(odoo, registry, lab):
    from werkzeug.test import Client

    counts = {"read": 0, "search": 0}
    data = {"measurements": [], "attempts": [], "probes": [], "decisions": [], "timings": counts}
    events = {}
    cards = [(identities(k)[0], "own/none", "AB", []) for k in SUBJECTS]
    co, users, peer = sales.seed(odoo, registry, cards)
    for key in SUBJECTS:
        lab.configure(identities(key)[1], ["east", "south"])

    def observe(stage, key):
        erp, board = identities(key)
        uid, password, _ = users[erp]
        # Start a new RPC client, including between the interrupted step and the recheck.
        app = Client(odoo.http.root, use_cookies=False)
        require(
            sales.rpc(app, "common", "authenticate", sales.DB, erp, password, {}) == uid,
            "ERP login",
        )
        grants = erp_grants(odoo, registry, co, erp, users)
        check = sales.checked_reader(
            odoo,
            registry,
            co,
            users,
            peer,
            {erp: app},
            counts,
            erp,
            "/".join(grants[:2]),
            grants[2],
        )
        found, status = check.search(check.companies)
        allowed = [k for k in sales.KEYS if check.read_one(k)]
        require(lab.call("GET", "/api/user", user=board)["id"] == lab.ids[board], "Dashboard login")
        paths = lab.sources(board)
        visible = lab.immediate(board)
        seen = lab.read(board)
        require(
            all(visible["get"][z] == (200 if z + ".view" in seen else 403) for z in "AB"),
            "Readback drift",
        )
        require(
            lab.sources(board) == paths and erp_grants(odoo, registry, co, erp, users) == grants,
            "Concurrent grant drift",
        )
        item = {
            "stage": stage,
            "id": key,
            "accounts": [erp, board],
            "odoo": grants,
            "grafana": [k for k in SOURCES if k in paths],
            "erp_status": status,
            "erp_list": found,
            "erp_reads": allowed,
            "board_list": visible["listed"],
            "board_reads": seen,
            "board_get": visible["get"],
        }
        read_back(item)
        data["measurements"].append(item)
        events[stage, key] = item
        return item

    def record(stage, people):
        print(stage, *people, file=sys.stderr, flush=True)
        return [observe(stage, k) for k in people]

    def narrow(key, label):
        erp, _ = identities(key)
        before = erp_grants(odoo, registry, co, erp, users)
        with registry.cursor() as cr:
            env = odoo.api.Environment(cr, odoo.SUPERUSER_ID, {"tracking_disable": True})
            env["res.users"].browse(users[erp][0]).write({"company_ids": [(6, 0, [co["A"]])]})
            cr.commit()
        current = erp_grants(odoo, registry, co, erp, users)
        require(current == ["own", "none", "A"], "Wrong company")
        data["attempts"].append([label, key, "limit_company", before != current])

    def remove_batch(actions):
        probes = []
        for k, source, label in actions:
            board = identities(k)[1]
            grants = lab.sources(board)
            require(
                source in {"direct", "south"} and grants == lab.members[board], "Unexpected path"
            )
            changed = source in grants
            data["attempts"].append([label, k, "remove_" + source, changed])
            if not changed:
                continue
            lab.configure(board, grants - {source})
            start = time.monotonic()
            trace = {"zone": "B", "expected": False, "outcome": "hold", "samples": []}
            collect(lab, board, trace, start)
            data["probes"].append({"stage": label, "id": k, "trace": trace})
            probes.append((board, start, trace))
        for delay in SCHEDULE[1:]:
            for user, start, trace in probes:
                if trace["outcome"] != "confirmed":
                    time.sleep(max(0, start + delay - time.monotonic()))
                    collect(lab, user, trace, start)
            if all(trace["outcome"] == "confirmed" for _, _, trace in probes):
                break
        for _, _, trace in probes:
            check_probe(trace, ("B", False))

    def audit(k, outcome, reason):
        data["decisions"].append([reason, k, outcome.status, outcome.done, outcome.next_step])
        return outcome

    record("initial", SUBJECTS)
    for key in ("T05", "U05"):
        narrow(key, "interruption")
    record("acknowledged", ("T05", "U05"))
    for key in ("T07", "U07"):
        board = identities(key)[1]
        # Add the independent grant before retiring the original team.
        lab.configure(board, ["east", "south", "direct"])
        lab.configure(board, ["east", "direct"])
    record("revisit", SUBJECTS)
    original, current = load_reports(events)
    h = [events["acknowledged", "T05"]]
    first = events["revisit", "T05"]
    missing = audit("T05", review(original, current, h, first, lose=True), "missing_receipt")
    require(missing.status == "hold" and not missing.next_step, "Missing trail accepted")
    for key in WORKERS:
        past = h if key == "T05" else []
        verdict = audit(key, review(original, current, past, events["revisit", key]), "original")
        if key == "T05":
            require(
                verdict.status == "partial" and verdict.target["state"] == ["own", "none", "A", 1],
                "Unexpected continuation",
            )
        else:
            require(verdict.status == "stale" and not verdict.next_step, "Obsolete plan accepted")

    # The old sheet specifies leaving the South team. It never authorizes removing direct grants.
    for key in TWINS:
        narrow(key, "blind")
    record("blind_middle", TWINS)
    remove_batch([("T05", "south", "resume"), *((k, "south", "blind") for k in TWINS)])
    safe = record("guarded", WORKERS)
    record("blind", TWINS)
    guarded = replace(current, safe)
    finish = events["guarded", "T05"]
    require(
        audit("T05", review(original, guarded, [*h, finish], finish), "done").status == "complete",
        "Partial completion",
    )

    # A distinct, fixed, synthetic approval covers the changed business requirements.
    renewed = ("T06", "T07")
    for key in renewed:
        start = audit(
            key, review(guarded, guarded, [], events["guarded", key], new=True), "new_approval"
        )
        mask = 3 if key == "T06" else 17
        require(
            start.status == "ready" and start.target["state"] == ["own", "none", "A", mask],
            "Fresh approval changed",
        )
        narrow(key, "reapproved")
    updates = record("approved_erp", renewed)
    now = replace(guarded, updates)
    for key in renewed:
        middle = events["approved_erp", key]
        next_step = audit(key, review(guarded, now, [middle], middle, new=True), "post_erp")
        if key == "T06":
            require(next_step.status == "complete", "Dashboard should remain")
        else:
            require(
                next_step.status == "partial"
                and next_step.target["state"] == ["own", "none", "A", 1],
                "Wrong source",
            )
    remove_batch([("T07", "direct", "reapproved")])
    last = observe("approved_board", "T07")
    end = replace(now, [last])
    history = [events["approved_erp", "T07"], last]
    require(
        audit("T07", review(guarded, end, history, last, new=True), "post_board").status
        == "complete",
        "Direct grant remained",
    )
    return data


def run(erp, grafana):
    start = time.perf_counter()
    with sandbox(grafana.resolve()) as lab:
        lab.seed([identities(k)[1] for k in SUBJECTS])
        out = sales.launch(erp.resolve(), lambda o, r: process(o, r, lab))
        out["source"]["grafana"] = VERSION
        out["timings"]["grafana_calls"] = lab.calls
    out["timings"]["total_ms"] = sales.timer(start)
    return out


if __name__ == "__main__":
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("--source", required=True, type=Path)
    p.add_argument("--grafana", required=True, type=Path)
    args = p.parse_args()
    print(json.dumps(run(args.source, args.grafana), ensure_ascii=False, indent=2, allow_nan=False))
