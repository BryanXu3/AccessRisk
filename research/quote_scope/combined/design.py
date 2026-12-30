"""Pair the existing strict work orders with a separate simulated directory decision."""

from accessrisk.quote_scope import check_package, fingerprint
from accessrisk.term_review import check
from research.blind_review.design import DAY
from research.quote_scope.contacts.design import CONTACT_GROUP
from research.quote_scope.contacts.design import cohort as directory_cohort
from research.quote_scope.design import schedule

SCHEMA = "accessrisk.combined-scope.v1"
CONTROL = "HB6XF"


def approval(row):
    """Fixed synthetic decision for this experiment's date and exact account pair."""
    plan = row["plan"]
    originally = plan["before"]["companies"]
    return {
        "owner": "directory",
        "issuer": "desk-directory",
        "reference": f"directory-{row['arm']}-{row['id']}",
        "subject": row["id"],
        "erp": row["erp"],
        "board": row["board"],
        "proposal_sha256": plan["proposal_sha256"],
        "regions": originally,
        "ceiling": originally != plan["actions"][-1]["companies"],
        "issued": DAY,
        "until": "2027-04-01",
        "approved": True,
    }


def pending(row):
    plan, person = row["plan"], row["person"]
    waiting = check_package(plan, row["approvals"], DAY)
    expected = approval(row)
    check(
        row["id"] == plan["id"] == person["id"]
        and person["account"] == row["erp"]
        and person["plan"] == plan["proposal_sha256"]
        and person["directory"] == expected["regions"]
        and person["ceiling"] is expected["ceiling"]
        and all(
            person[side] == {k: state[k] for k in ("sales", "companies")}
            for side, state in (("from", plan["before"]), ("to", plan["actions"][-1]))
        ),
        "Directory patch differs from the paired work order",
    )
    check(
        all(
            a["issuer"] != expected["issuer"] and a["reference"] != expected["reference"]
            for a in row["approvals"]
        ),
        "Directory approval must be independent",
    )
    if fingerprint(row.get("directory_approval")) != fingerprint(expected):
        waiting.append("directory")
    return waiting


def cohort(reverse=False):
    base = [r for r in schedule() if r["arm"] == "expanded"]
    people = {p["id"]: p for p in directory_cohort() if p["arm"] == "bounded"}
    check(len(base) == len(people) == 12, "Cohort changed")
    selected = [r for r in base if r["id"] == CONTROL]
    check(len(selected) == 1 and people[CONTROL]["ceiling"], "Control changed")
    rows = []
    for source in [*base, *selected]:
        uid = source["id"]
        late = len(rows) == len(base)
        prefix = "D" if late else "B"
        erp = "O" + prefix + uid
        person = {**people[uid], "account": erp}
        plan = source["plan"]
        check(
            plan["policy"] == "strict" and sum(s["system"] == "Odoo" for s in plan["actions"]) == 1,
            "Different work orders",
        )
        row = {
            "id": uid,
            "arm": "delayed" if late else "bounded",
            "erp": erp,
            "board": "G" + prefix + uid,
            "plan": plan,
            "approvals": source["approvals"],
            "person": person,
        }
        row["directory_approval"] = approval(row)
        rows.append(row)
    check(all(len({r[k] for r in rows}) == len(rows) for k in ("erp", "board")), "Shared user")
    return rows[::-1] if reverse else rows


def route(row):
    plan = row["plan"]
    steps = [{**plan["before"], "ceiling": False}]
    if pending(row):
        return steps
    for state in plan["actions"]:
        ceiling = state["companies"] != row["person"]["directory"]
        if state["system"] == "Odoo" and row["arm"] == "delayed":
            check(row["id"] == CONTROL and ceiling and len(steps) == 1, "Unexpected delay")
            steps.append({**state, "ceiling": False})
        steps.append({**state, "ceiling": ceiling})
    return steps


def points(rows):
    paths = [(row, route(row)) for row in rows]
    for i in range(max(len(path) for _, path in paths)):
        yield [
            (row, i, path[i], path[i - 1] if i else None) for row, path in paths if len(path) > i
        ]


def contract(rows):
    return fingerprint(
        {"schema": SCHEMA, "group": CONTACT_GROUP, "rows": rows, "paths": [route(r) for r in rows]}
    )
