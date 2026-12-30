"""Counterfactual exit sheets for a single temporary grant, including one naive control."""

from copy import deepcopy

from accessrisk.quote_expiry import account, next_step, still_current
from accessrisk.quote_scope import fingerprint
from accessrisk.term_review import check
from research.blind_review.design import BOOK, strict_json
from research.quote_scope.design import schedule

NAMES = (
    "before",
    "closed",
    "restore",
    "renewed",
    "report",
    "other",
    "incomplete",
    "resume",
    "refresh",
    "drift",
)
INTERRUPTED = {"resume", "refresh", "drift"}
START = account("02", "AB", 2)


def anchor():
    row = next(r for r in schedule() if r["arm"] == "expanded" and r["id"] == "HB6XF")
    case = next(r for r in strict_json(BOOK) if r["id"] == row["id"])
    plan = row["plan"]
    check(
        all(plan["actions"][-1][k] == v for k, v in START.items()) and not row["pending"],
        "Cover changed",
    )
    old, report = case["tickets"]
    cancel, addition = case["receipts"]
    cover = addition["entry"]
    check(
        cancel["signed"]
        and cancel["kind"] == "cancel"
        and cancel["ticket"] == old["id"]
        and addition["signed"]
        and addition["kind"] == "add"
        and report["state"] == "pending"
        and {old["id"], report["id"], cover["id"]} == {"US48", "KN9Y", "E7VM"},
        "Unexpected transfer history",
    )
    grant = {
        "subject": case["id"],
        "ticket": cover["id"],
        "start": cover["start"],
        "until": cover["end"],
        "plan_sha256": plan["proposal_sha256"],
    }
    return grant, [{**old, "state": "cancelled"}, cover, report]


def sheets(grant, tickets, name):
    work = deepcopy(tickets)
    if name == "renewed":
        work[1]["end"] = "2027-04-06"
    if name == "report":
        work[2]["state"] = "approved"
    first = {
        "as_of": "2027-04-02" if name == "before" else grant["until"],
        "subject": grant["subject"],
        "grant_sha256": fingerprint(grant),
        "revision": 1,
        "membership": {"other": "retain", "incomplete": "unknown"}.get(name, "release"),
        "confirmed": {"workflow": True, "dashboards": True, "company": name != "incomplete"},
        "tickets": work,
    }
    latest = deepcopy(first)
    if name == "refresh":
        latest["revision"] = 2
        latest["tickets"][2]["state"] = "approved"
    return first, latest


def trace(grant, tickets, name):
    first, latest = sheets(grant, tickets, name)
    date = first["as_of"]
    changes = [{"system": "start", "state": START}]
    if name == "restore":
        # Diagnostic snapshots. This route is never emitted by the exit planner.
        changes += [
            {"system": "Odoo", "state": account("own", "A", 2)},
            {"system": "Grafana", "state": account("own", "A", 0)},
            {"system": "Grafana", "state": account("own", "A", 1)},
        ]
        return {
            "sheets": [first],
            "changes": changes,
            "decision": "control",
            "why": "restore",
            "retry": None,
        }
    previous = None
    sheet = first
    retry = None
    for _ in range(4):
        state = changes[-1]["state"]
        command = next_step(grant, sheet, state, today=date, previous=previous)
        if command["status"] != "step":
            break
        check(
            still_current(command, grant, sheet, state, today=date, previous=previous),
            "Stale command",
        )
        changes.append({"system": command["system"], "state": command["after"]})
        previous = command
        if len(changes) == 2 and name in INTERRUPTED:
            current = changes[-1]["state"]
            pending = next_step(grant, sheet, current, today=date, previous=previous)
            check(pending["system"] == "Grafana", "Expected a remaining board decision")
            if name == "drift":
                changes.append({"system": "outside", "state": account("00", "A", 18)})
            sheet = latest
            resume = changes[-1]["state"]
            retry = {
                "expected": current,
                "observed": resume,
                "authorized": still_current(
                    pending, grant, sheet, resume, today=date, previous=previous
                ),
            }
    else:
        raise ValueError("No stable exit")
    check(
        not still_current(command, grant, sheet, state, today=date, previous=previous),
        "Repeated change",
    )
    return {
        "sheets": [first, latest] if latest != first else [first],
        "changes": changes,
        "decision": command["status"],
        "why": command["why"],
        "retry": retry,
    }


def branches(reverse=False):
    grant, tickets = anchor()
    names = NAMES[::-1] if reverse else NAMES
    return {name: trace(grant, tickets, name) for name in names}
