"""Join the three fixed HR records to independently collected lab-account observations."""

import csv
import json
from pathlib import Path
from tempfile import TemporaryDirectory

from accessrisk.cross_review import SOURCES
from accessrisk.term_guard import person, recheck
from accessrisk.term_intake import CONTROL, HEADERS, read_roster
from accessrisk.term_review import check, config, forecast
from research.paired_review.study import load
from research.term_review.observations import HERE as TERM
from research.term_review.observations import ROSTER, model

HERE = Path(__file__).resolve().parent
PREVIOUS = TERM / "handoffs"
WORKERS = ("T05", "T06", "T07")
TWINS = ("U05", "U06", "U07")
SUBJECTS = (*WORKERS, *TWINS)
CATALOG = model()
SAVED = HERE / "observed.json"


def identities(worker):
    check(worker in SUBJECTS, "Unknown subject")
    n = (20 if worker in WORKERS else 40) + int(worker[-1])
    return f"S{n}", f"G{n}"


def read_back(rec):
    """Keep the ERP and board observations separate until the employee identity is checked."""
    erp, board = identities(rec["id"])
    check([erp, board] == rec["accounts"], "Account aliases changed")
    check(
        rec["erp_status"] == "ok" and rec["erp_list"] == rec["erp_reads"], "Quotation disagreement"
    )
    check(
        rec["board_list"] == [k for k in rec["board_reads"] if k.endswith(".view")],
        "Dashboard disagreement",
    )
    rights = rec["erp_reads"] + rec["board_reads"]
    state = config(rec, CATALOG)
    check(
        len(rights) == len(set(rights)) and set(rights) == CATALOG[state],
        "Conflicting capabilities",
    )
    return rights  # Keep the intake convention (quotations, then boards).


def selected(old):
    roster = load(PREVIOUS / "approved.json" if old else ROSTER)
    roster["people"] = [person(roster, worker) for worker in WORKERS]
    return roster


def write_snapshot(folder, records, old=False):
    """A toy normalization step. No external connection or production credentials."""
    roster = selected(old)
    index = {p["id"]: p for p in records}
    check(
        len(index) == len(records) == len(WORKERS) and set(index) == set(WORKERS),
        "Expected three records",
    )
    batch = "AtApproval" if old else "AtHandoff"
    meta = {k: roster[k] for k in ("as_of", "through", "jobs", "tasks")}
    meta.update(schema=CONTROL, batch=batch, expected=[])
    tables = {name: [] for name in HEADERS}
    for p in roster["people"]:
        rec = index[p["id"]]
        read_back(rec)
        erp, board = rec["accounts"]
        meta["expected"].append(
            {
                "id": p["id"],
                "erp": p["erp"],
                "board": p["board"],
                "tickets": [t["id"] for t in p["tickets"]],
            }
        )
        tables["people"].append({**p, "complete": int(p["complete"])})
        tables["tickets"].extend({**t, "approved": int(t["approved"])} for t in p["tickets"])
        # Neither permission file is populated from a planned state.
        tables["odoo"].append(dict(zip(HEADERS["odoo"].split(), (erp, *rec["odoo"]), strict=True)))
        tables["grafana"].append({"board": board, **{k: int(k in rec["grafana"]) for k in SOURCES}})
    folder.mkdir(mode=0o700)
    (folder / "controls.json").write_text(
        json.dumps(meta, ensure_ascii=False, indent=2) + "\n", encoding="utf-8"
    )
    for name, rows in tables.items():
        cols = HEADERS[name].split()
        with (folder / (name + ".csv")).open("x", encoding="utf-8", newline="") as f:
            write = csv.writer(f, lineterminator="\n")
            write.writerow(["batch", "as_of", *cols])
            for row in rows:
                write.writerow([batch, roster["as_of"], *[row[k] for k in cols]])


def extracted(records, old=False):
    with TemporaryDirectory() as tmp:
        out = Path(tmp) / "exports"
        write_snapshot(out, records, old)
        result = read_roster(out)
    forecast(result, CATALOG)
    return result


def observation(r, roster, n):
    worker = person(roster, r["id"])
    erp, board = r["accounts"]
    return {
        "id": r["id"],
        "erp": erp,
        "board": board,
        "revision": worker["revision"],
        "on": roster["as_of"],
        "step": n,
        "complete": True,
        "odoo": r["odoo"],
        "grafana": r["grafana"],
        "rights": read_back(r),
    }


def approval_fixture(worker, new):
    # Approval fixtures are defined separately and never inferred from the replanner.
    if new:
        return load(HERE / "reapproved.json")[worker]
    return load(PREVIOUS / (worker + ".json"))["approval"]


def handoff(current, history, now, new=False):
    worker = current["id"]
    return {
        "schema": "accessrisk.handoff.v1",
        "approval": approval_fixture(worker, new),
        "history": [observation(p, now, i) for i, p in enumerate(history, 1)],
        "current": observation(current, now, len(history)),
    }


def review(prior, now, history, current, *, new=False, lose=False):
    doc = handoff(current, history, now, new)
    if lose:
        doc["history"] = []
    return recheck(prior, now, doc, CATALOG)


def load_reports(events):
    initial = extracted([events["initial", worker] for worker in WORKERS], True)
    now = extracted([events["revisit", worker] for worker in WORKERS])
    return initial, now


def replace(roster, records):
    index = {row["id"]: row for row in records}
    people = []
    for p in roster["people"]:
        row = index.get(p["id"])
        if row:
            read_back(row)
            p = {**p, "odoo": row["odoo"], "grafana": row["grafana"]}
        people.append(p)
    return {**roster, "people": people}
