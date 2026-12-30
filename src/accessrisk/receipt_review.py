"""Match a same-day ticket export to subsequent business receipts before planning.

The control total and receipt digest are assertions provided by a second intake.
They detect disagreements. They do not authenticate the sender or prove that a
shared upstream data source is complete. This module issues no application writes.
"""

import hashlib
import json

from .cross_review import SOURCES, describe, ordered
from .term_review import (
    SCHEMA,
    check,
    config,
    day,
    forecast,
    identifier,
    keys,
    sequence,
    title,
    unique,
)

# These are business duties in the two-region demonstration, not implicit role grants.
TASKS = {
    "personal": ("本人跟单", ("self",), ()),
    "intake": ("接单轮值", ("self", "pool"), ()),
    "backup": ("后备销售", ("self",), ("pool",)),
    "inspect": ("报价抽检", ("self", "pool", "peer"), ()),
    "report": ("核数", ("view",), ()),
    "publish": ("报表维护", ("view", "edit"), ()),
    "acting": ("值班代理", ("self", "pool", "view"), ()),
    "standby": ("值班交接", ("view",), ("edit",)),
}
JOBS = {
    ("华东渠道部", "客户代表"): ("personal", "backup", "report"),
    ("销售运营部", "区域调度"): ("intake", "acting", "report", "backup"),
    ("质量管理部", "报价复核员"): ("inspect", "report", "publish"),
    ("数据运营部", "经营分析师"): ("report", "publish", "standby"),
    ("客户成功部", "驻场顾问"): ("personal", "intake", "backup", "report", "acting"),
    ("财务共享部", "对账员"): ("report", "inspect"),
}
RECEIPT_FIELDS = {
    "add": " entry",
    "renew": " ticket end",
    "cancel": " ticket",
    "identity": "",
    "conflict": "",
}
STOP = {
    "identity": "员工与系统账号映射有争议，等待账号负责人复核。",
    "conflict": "存在相互矛盾的签核，等待业务方确认有效版本。",
    "inventory": "回执清单与独立交接记录不一致，先核对缺件、归属或内容变化。",
}


def _catalog():
    tasks = []
    for region in "AB":
        for task, (label, required, allowed) in TASKS.items():
            tasks.append(
                {
                    "code": region + "_" + task,
                    "label": ("华东" if region == "A" else "华南") + label,
                    "rights": [region + "." + key for key in required],
                    "optional": [region + "." + key for key in allowed],
                }
            )
    jobs = []
    for (department, job), group in JOBS.items():
        eligible = [zone + "_" + task for zone in "AB" for task in group]
        scopes = [
            val
            for task in tasks
            if task["code"] in eligible
            for val in task["rights"] + task["optional"]
        ]
        jobs.append(
            {
                "department": department,
                "job": job,
                "eligible": eligible,
                "ceiling": ordered(set(scopes)),
            }
        )
    return {"jobs": jobs, "tasks": tasks}


def _note(value):
    check(
        type(value) is str
        and 1 <= len(value) <= 600
        and value.strip() == value
        and value.isprintable(),
        "Expected a single-line business note",
    )


def _ticket(item, eligible, seen):
    keys(item, "id task area start end state")
    unique(item["id"], seen)
    check(
        item["area"] in ("A", "B") and item["task"] in eligible, "Unknown area or task outside job"
    )
    check(day(item["start"]) < day(item["end"]), "Invalid validity window")
    check(item["state"] in ("approved", "pending", "declined"), "Missing approval state")


def validate_cases(rows, as_of):
    """Check ownership and references before dropping unapproved tickets."""
    day(as_of)
    people, tickets, receipts = set(), set(), set()
    for row in sequence(rows, 100):
        keys(
            row,
            "id department job memo as_of confirmed_on complete odoo grafana last tickets receipts",
        )
        unique(row["id"], people)
        job = (title(row["department"]), title(row["job"]))
        check(job in JOBS, "No such department and job")
        _note(row["memo"])
        check(
            row["as_of"] == as_of
            and day(row["confirmed_on"]) <= day(as_of)
            and type(row["complete"]) is bool,
            "Review date, confirmation or completeness mismatch",
        )
        keys(row["last"], "odoo grafana")
        for age in row["last"].values():
            check(
                age is None or (type(age) is int and 0 <= age <= 36500),
                "Expected nonnegative days or null",
            )
        sales, finance, companies = sequence(row["odoo"], 3, 3)
        check(
            sales in ("none", "own", "all")
            and finance in ("none", "readonly", "invoice")
            and companies in ("A", "AB"),
            "Uncalibrated Odoo role",
        )
        grants = sequence(row["grafana"], len(SOURCES), 0)
        check(
            all(s in SOURCES for s in grants) and len(set(grants)) == len(grants), "Bad board grant"
        )
        for entry in sequence(row["tickets"], 16, 0):
            _ticket(entry, JOBS[job], tickets)
        prior = {entry["id"]: entry for entry in row["tickets"]}
        signed = set()
        for change in sequence(row["receipts"], 16, 0):
            check(
                type(change) is dict
                and type(change.get("kind")) is str
                and change["kind"] in RECEIPT_FIELDS,
                "Unknown receipt kind",
            )
            kind = change["kind"]
            keys(change, "id kind signed note" + RECEIPT_FIELDS[kind])
            unique(change["id"], receipts)
            _note(change["note"])
            check(type(change["signed"]) is bool, "Require explicit receipt state")
            if kind == "add":
                _ticket(change["entry"], JOBS[job], tickets)
                check(change["entry"]["state"] == "approved", "Wrong state for additional ticket")
            elif kind in ("renew", "cancel"):
                tid = identifier(change["ticket"])
                check(
                    tid in prior and prior[tid]["state"] == "approved",
                    "Not an approved ticket of this subject",
                )
                if kind == "renew":
                    check(
                        day(change["end"]) > day(prior[tid]["end"]),
                        "Renewal must extend the ticket",
                    )
                if change["signed"]:
                    check(tid not in signed, "Ambiguous changes to one ticket")
                    signed.add(tid)
        check(
            len(prior) + sum(r["kind"] == "add" for r in row["receipts"]) <= 16, "Too many tickets"
        )
    return rows


def receipt_index(rows, as_of):
    """Construct an export-side manifest. Compare with independently delivered rows at intake."""
    validate_cases(rows, as_of)
    result = {}
    for row in rows:
        raw = json.dumps(
            [row["id"], as_of, row["receipts"]],
            sort_keys=True,
            ensure_ascii=False,
            separators=(",", ":"),
        ).encode("utf-8")
        result[row["id"]] = {
            "count": len(row["receipts"]),
            "sha256": hashlib.sha256(raw).hexdigest(),
        }
    return {"schema": "accessrisk.receipts.v1", "as_of": as_of, "subjects": result}


def _mismatches(actual, expected):
    keys(expected, "schema as_of subjects")
    check(
        expected["as_of"] == actual["as_of"] and expected["schema"] == actual["schema"],
        "Mismatched control day or schema",
    )
    subjects = expected["subjects"]
    check(
        type(subjects) is dict and subjects.keys() == actual["subjects"].keys(),
        "Reconcile the complete employee inventory",
    )
    for control in subjects.values():
        keys(control, "count sha256")
        token = control["sha256"]
        check(
            type(control["count"]) is int
            and 0 <= control["count"] <= 16
            and type(token) is str
            and len(token) == 64
            and all(c in "0123456789abcdef" for c in token),
            "Malformed receipt inventory",
        )
    return {uid for uid, value in subjects.items() if value != actual["subjects"][uid]}


def _effective(row):
    active = {t["id"]: t for t in row["tickets"] if t["state"] == "approved"}
    for event in row["receipts"]:
        kind = event["kind"]
        if kind in ("identity", "conflict"):
            return [], kind
        if not event["signed"]:
            continue
        if kind == "cancel":
            del active[event["ticket"]]
        elif kind == "add":
            other = event["entry"]
            active[other["id"]] = other
        elif kind == "renew":
            tid = event["ticket"]
            active[tid] = {**active[tid], "end": event["end"]}
    return list(active.values()), None


def _person(row, tickets):
    uid = row["id"]
    return {
        **{k: row[k] for k in ("department", "job", "complete", "confirmed_on", "odoo", "grafana")},
        "id": uid,
        "title": row["job"],
        "revision": 1,
        "erp": uid,
        "board": uid,
        "tickets": [
            {
                "id": t["id"],
                "owner": uid,
                "approved": True,
                "task": t["area"] + "_" + t["task"],
                "start": t["start"],
                "end": t["end"],
            }
            for t in tickets
            if t["state"] == "approved"
        ],
    }


def _run(row, tickets, model, stop=None):
    doc = {
        "schema": SCHEMA,
        "as_of": row["as_of"],
        "through": row["as_of"],
        **_catalog(),
        "people": [_person(row, tickets)],
    }
    if stop:
        return {
            "status": "hold",
            "reason": STOP[stop],
            "active": [],
            "required": [],
            "allowed": [],
            "steps": [],
        }
    point = forecast(doc, model)["cases"][0]["points"][0]
    return {k: point[k] for k in ("status", "reason", "active", "required", "allowed", "steps")}


def review_batch(rows, expected, model, *, as_of):
    """Return paired dry runs from the same starting inventory. Never provision access.

    The caller supplies an independent manifest. A mismatching receipt halts only
    the affected subject. Unknown identities in the batch are a batch-level error.
    """
    actual = receipt_index(rows, as_of)
    mismatched = _mismatches(actual, expected)
    result = []
    for row in rows:
        state = config(row, model)
        before = describe(state, model[state])
        legacy = _run(row, row["tickets"], model)
        if row["id"] in mismatched:
            updated = _run(row, [], model, "inventory")
        else:
            tickets, reason = _effective(row)
            updated = _run(row, tickets, model, reason)
        result.append({"id": row["id"], "before": before, "export": legacy, "receipts": updated})
    return result
