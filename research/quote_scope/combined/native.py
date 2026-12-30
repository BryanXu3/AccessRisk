"""Measure the three duties on the same synthetic account pairs in fresh local instances."""

import argparse
import hashlib
import json
import sys
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parents[3]
sys.path[:0] = [str(ROOT), str(ROOT / "src")]

from accessrisk.term_review import check
from research.odoo_sales import native as sales
from research.paired_review.grafana import VERSION, sandbox
from research.quote_scope.combined.design import SCHEMA, cohort, contract, pending, points
from research.quote_scope.contacts import native as contacts
from research.quote_scope.contacts.design import CONTACT_GROUP
from research.quote_scope.fixture import Fixture
from research.quote_scope.native import barrier, snapshot
from research.term_review.native import collect
from research.term_review.observations import task


def inventory(f, code, guard, ceiling):
    with f.db.cursor() as cr:
        env = f.env(cr)
        account = f.user(env, code)
        groups = set(account.groups_id.ids)
        check(account.login == code, "Unexpected directory user")
        check(env.ref(CONTACT_GROUP).id in groups, "Lost directory role")
        check((guard in groups) is ceiling, "Directory selector changed")
        return groups


def change(f, lab, item, guard, groups):
    row, _, state, previous = item
    code, user = row["erp"], row["board"]
    check(not pending(row), "Unapproved change")
    check(lab.sources(user) == set(previous["sources"]), "Dashboard drift")
    f.check(code, previous)
    check(inventory(f, code, guard, previous["ceiling"]) == groups, "Group drift")
    if state["system"] == "Grafana":
        lab.configure(user, state["sources"])
    elif state["companies"] == previous["companies"] and state["sales"] == previous["sales"]:
        check(row["arm"] == "delayed" and state["ceiling"], "Unplanned directory change")
        with f.db.manage_changes(), f.db.cursor() as cr:
            f.user(f.env(cr), code).write({"groups_id": [(4, guard)]})
        check(inventory(f, code, guard, True) == groups | {guard}, "Unrelated group change")
    else:
        person = {**row["person"], "ceiling": state["ceiling"]}
        contacts.patch(f, person, groups, guard)


def observe(f, lab, item, probe, pair, refs, guard):
    row, step, state, _ = item
    code = row["erp"]
    record = snapshot(f, lab, item, probe)
    groups = inventory(f, code, guard, state["ceiling"])
    op = contacts.directory(f, code, state["companies"], pair, refs, f"{code}-{step}")
    # directory() checks the receipts against a separate cursor. Retain the stored
    # values as well, including the unchanged value after each denied attempt.
    with f.db.cursor() as cr:
        env = f.env(cr)
        stored = {}
        for zone, rid in pair.items():
            partner = env["res.partner"].browse(rid)
            check(partner.name == "Directory " + code + zone, "Wrong test contact")
            stored[zone] = partner.ref
        check(stored == refs, "Reference readback changed")
    return groups, {
        **record,
        "directory_role": True,
        "ceiling": guard in groups,
        "directory": op,
        "refs": stored,
    }


def study(odoo, registry, lab, rows):
    cards = []
    for row in rows:
        before = row["plan"]["before"]
        cards.append((row["erp"], before["sales"] + "/none", before["companies"], []))
        lab.configure(row["board"], before["sources"])
    f = Fixture(odoo, registry, cards)
    guard, pairs = contacts.seed(f, [r["person"] for r in rows])
    refs = {code: dict.fromkeys("AB", "initial") for code in pairs}
    groups, events = {}, []
    for batch in points(rows):
        print("Checkpoint", batch[0][1], "pairs", len(batch), file=sys.stderr, flush=True)
        queue = []
        for item in batch:
            row, _, state, previous = item
            if previous:
                change(f, lab, item, guard, groups[row["erp"]])
            start = time.monotonic()
            probe = None
            if changed := task(state, previous):
                zone, goal = changed
                probe = {"zone": zone, "expected": goal, "samples": [], "outcome": "hold"}
                collect(lab, row["board"], probe, start)
            queue.append((item, start, probe))
        barrier(queue, lab)
        for item, _, probe in queue:
            code = item[0]["erp"]
            groups[code], record = observe(f, lab, item, probe, pairs[code], refs[code], guard)
            events.append(record)
    return {"observations": events, "timings": {"rpc": f.counts, "grafana_calls": lab.calls}}


def capture(erp, home, reverse):
    rows = cohort(reverse)
    start = time.monotonic()
    with sandbox(home.resolve()) as lab:
        lab.seed([r["board"] for r in rows])
        result = sales.launch(erp.resolve(), lambda o, db: study(o, db, lab, rows))
    result["source"]["grafana"] = VERSION
    root = erp / "odoo/addons/base/security"
    result["source"]["directory"] = {
        name: hashlib.sha256((root / name).read_bytes()).hexdigest()
        for name in ("base_security.xml", "ir.model.access.csv")
    }
    result["timings"]["total_ms"] = sales.timer(start)
    return {"schema": SCHEMA, "reverse": reverse, "design": contract(rows), **result}


if __name__ == "__main__":
    cli = argparse.ArgumentParser(description=__doc__, allow_abbrev=False)
    cli.add_argument("--source", type=Path, required=True)
    cli.add_argument("--grafana", type=Path, required=True)
    cli.add_argument("--reverse", action="store_true")
    args = cli.parse_args()
    print(json.dumps(capture(args.source, args.grafana, args.reverse), separators=(",", ":")))
