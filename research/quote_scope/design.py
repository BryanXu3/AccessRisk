"""Translate a reconciled casebook into three matched sandbox runs, without labels."""

from accessrisk.quote_scope import ERP, check_package, fingerprint, proposals
from accessrisk.term_review import check
from research.blind_review.design import DAY, MANIFEST, load_design, model, strict_json

ARMS = {"fixed": "F", "expanded": "E", "keep": "K"}
SCHEMA = "accessrisk.quote-observation.v1"


def simulation(plan, arm):
    """Separate, hypothetical owner decisions. No real approver is being represented."""
    return [
        {
            "owner": owner,
            "issuer": "desk-" + owner,
            "reference": "-".join([arm, plan["id"], owner]),
            "subject": plan["id"],
            "proposal_sha256": plan["proposal_sha256"],
            "issued": DAY,
            "until": "2027-04-01",
            "approved": True,
        }
        for owner in plan["owners"]
        if owner != "company" or arm != "fixed"
    ]


def schedule(reverse=False):
    rows, _ = load_design()
    base = {}
    for policy in ["strict", "keep"]:
        plans = proposals(rows, strict_json(MANIFEST), model(), as_of=DAY, optionals=policy)
        check(len(plans["outside"]) == 36, "Changed case population")
        base[policy] = {p["id"]: p for p in plans["proposals"]}
    check(
        len(base["strict"]) == 12 and base["strict"].keys() == base["keep"].keys(), "Subset changed"
    )
    result = []
    for uid in base["strict"]:
        for arm, prefix in ARMS.items():
            p = base["keep" if arm == "keep" else "strict"][uid]
            records = simulation(p, arm)
            pending = check_package(p, records, DAY)
            check(check_package(p, [], DAY) == p["owners"] and p["owners"], "Unsigned release")
            result.append(
                {
                    "id": uid,
                    "arm": arm,
                    "erp": "Q" + prefix + uid,
                    "board": "V" + prefix + uid,
                    "plan": p,
                    "approvals": records,
                    "pending": pending,
                }
            )
    return result[::-1] if reverse else result


def route(row):
    plan = row["plan"]
    pending = check_package(plan, row["approvals"], DAY)
    check(pending == row["pending"], "Approval status changed")
    return [plan["before"], *([] if pending else plan["actions"])]


def points(rows):
    paths = [(r, route(r)) for r in rows]
    for i in range(max(len(p) for _, p in paths)):
        yield [
            (row, i, path[i], path[i - 1] if i else None) for row, path in paths if len(path) > i
        ]


def identity(row, step, state):
    return {
        **{k: row[k] for k in ("id", "arm", "erp", "board")},
        "step": step,
        **{k: state[k] for k in ("sales", "companies", "system", "sources")},
    }


def quotes(state):
    return [k for k in state["rights"] if k in ERP]


def contract():
    return {"schema": SCHEMA, "schedule_sha256": fingerprint(schedule())}
