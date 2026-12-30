"""Review expiring duties against overlapping approvals in two bounded access catalogs.

The caller supplies an already reconciled, pseudonymous roster. This module neither contacts
a service nor assumes that an employee whose last ticket expired has left the company.
"""

import re
import unicodedata
from datetime import date
from itertools import pairwise

from .cross_review import (
    CATALOG,
    SOURCES,
    action,
    conflicts,
    describe,
    ordered,
    search,
)

SCHEMA = "accessrisk.roster.v1"
REPORT = "accessrisk.term.v1"
MAX_BYTES = 3 * 1024 * 1024
ALIAS = re.compile(r"[A-Za-z0-9_-]{1,32}")
DAY = re.compile(r"[0-9]{4}-[0-9]{2}-[0-9]{2}")


class RosterError(ValueError):
    """One incomplete join invalidates a batch. Never silently drop a person or ticket."""


def check(value, why):
    if not value:
        raise RosterError(why)


def keys(obj, fields):
    check(
        type(obj) is dict and set(obj) == set(fields.split()), "Missing or unexpected input fields"
    )


def identifier(value):
    check(type(value) is str and ALIAS.fullmatch(value), "Expected a pseudonymous ID")
    return value


def title(value):
    check(
        type(value) is str
        and 1 <= len(value) <= 80
        and value == value.strip()
        and all(ch.isprintable() for ch in value)
        and unicodedata.normalize("NFC", value) == value,
        "Expected a short display label",
    )
    return value


def day(value):
    check(type(value) is str and DAY.fullmatch(value), "Use YYYY-MM-DD dates")
    try:
        return date.fromisoformat(value)
    except ValueError as err:
        raise RosterError("Invalid calendar date") from err


def names(values, valid, *, allow_empty=False):
    check(
        type(values) is list
        and (allow_empty or values)
        and all(type(k) is str and k in valid for k in values)
        and len(set(values)) == len(values),
        "Unknown, missing or duplicate catalog entry",
    )
    return set(values)


def sequence(values, limit, minimum=1):
    check(
        type(values) is list and minimum <= len(values) <= limit, "Unexpected number of input rows"
    )
    return values


def unique(value, registry):
    k = identifier(value).casefold()
    check(k not in registry, "Ambiguous worker, account or ticket ID")
    registry.add(k)


def catalogs(doc):
    definitions = {}
    codes = set()
    for task in sequence(doc["tasks"], 128):
        keys(task, "code label rights optional")
        unique(task["code"], codes)
        required = names(task["rights"], CATALOG)
        extra = names(task["optional"], CATALOG, allow_empty=True)
        check(required.isdisjoint(extra), "Required and optional permissions overlap")
        definitions[task["code"]] = (title(task["label"]), required, extra)
    policies = {}
    for job in sequence(doc["jobs"], 128):
        keys(job, "department job eligible ceiling")
        pair = (title(job["department"]), title(job["job"]))
        check(pair not in policies, "Multiple definitions for a department and job")
        ceiling = names(job["ceiling"], CATALOG)
        eligible = names(job["eligible"], definitions)
        for code in eligible:
            _, required, optional = definitions[code]
            check(required | optional <= ceiling, "Task definition exceeds the job ceiling")
        policies[pair] = eligible
    return definitions, policies


def config(person, model):
    sales = sequence(person["odoo"], 3, 3)
    check(all(type(k) is str for k in sales), "Unknown Odoo configuration")
    granted = names(person["grafana"], SOURCES, allow_empty=True)
    state = (*sales, sum(1 << i for i, k in enumerate(SOURCES) if k in granted))
    check(state in model, "Configuration is outside the calibrated model")
    return state


def validate(doc, model):
    keys(doc, "schema as_of through people jobs tasks")
    check(doc["schema"] == SCHEMA, "Unexpected roster schema")
    start, finish = day(doc["as_of"]), day(doc["through"])
    check(0 <= (finish - start).days <= 366, "Invalid forecast horizon")
    definitions, policies = catalogs(doc)
    identities = {k: set() for k in ("id", "erp", "board")}
    ticket_ids = set()
    for p in sequence(doc["people"], 100):
        keys(
            p,
            "id title department job erp board revision confirmed_on complete odoo grafana tickets",
        )
        for k, registry in identities.items():
            unique(p[k], registry)
        title(p["title"])
        check(
            type(p["complete"]) is bool
            and type(p["revision"]) is int
            and 1 <= p["revision"] <= 2**53 - 1,
            "Expected an explicit ledger revision and completeness flag",
        )
        day(p["confirmed_on"])
        position = (title(p["department"]), title(p["job"]))
        check(position in policies, "No exact department and job match")
        config(p, model)
        for ticket in sequence(p["tickets"], 16, 0):
            keys(ticket, "id owner task start end approved")
            unique(ticket["id"], ticket_ids)
            check(
                ticket["owner"] == p["id"] and ticket["approved"] is True,
                "Ticket owner or approval mismatch",
            )
            check(identifier(ticket["task"]) in policies[position], "Task outside this position")
            check(day(ticket["start"]) < day(ticket["end"]), "Empty or inverted ticket window")
    return definitions


def expand(tickets, definitions):
    result = []
    for t in tickets:
        label, rights, optional = definitions[t["task"]]
        result.append(
            {
                "id": t["id"],
                "label": label,
                "start": t["start"],
                "end": t["end"],
                "rights": ordered(rights),
                "optional": ordered(optional),
            }
        )
    return sorted(result, key=lambda r: (r["start"], r["end"], r["id"]))


def boundary(tickets, on):
    active = [t for t in tickets if t["start"] <= on < t["end"]]
    required = {key for t in active for key in t["rights"]}
    allowed = required | {key for t in active for key in t["optional"]}
    return {
        "date": on,
        "active": [t["id"] for t in active],
        "starting": [t["id"] for t in tickets if t["start"] == on],
        "expired": [t["id"] for t in tickets if t["end"] == on],
        "required": ordered(required),
        "allowed": ordered(allowed),
    }


def explain(point, now, end, required, allowed, tickets):
    if now == end and point["steps"]:
        return "仍有其他授权路径覆盖任务。移除冗余来源，实际可见范围保持不变。"
    if now == end:
        retired = {k for t in tickets if t["id"] in point["expired"] for k in t["rights"]}
        if retired and retired <= required and point["starting"]:
            return "新单当日接续，仍有明确用途。保留现有访问，不先撤再开。"
        if retired and retired <= required:
            return "到期工单涉及的权限仍有其他有效用途，保留所需权限。"
        if retired - allowed:
            return "已到期的额外权限不在当前配置中。现有访问满足仍有效的任务，无须再撤。"
        if end - required:
            return "现有角色还包含审批明确允许的附带权限，在当前目录中无法再缩小。"
        return "当前权限覆盖有效工单，未发现需要调整的授权来源。"
    if (
        {"B.view", "B.self", "B.pool"} == now - end
        and end <= now
        and {"A.view", "A.self", "A.pool"} <= end
    ):
        return "华南报价和看板均无在期工单支持。移除华南公司范围和看板来源，保留华东当班权限。"
    if "B.view" in required and {"B.self", "B.pool"} == now - end and end <= now:
        return "华南接单已结束，核数仍需看板。收回华南报价，保留独立查看权限。"
    if {"B.view"} == now - end and "B.view" not in allowed and end <= now:
        return "华南看板已无有效用途，移除相应来源。保留其他当班任务。"
    if (
        "A.edit" in now - end
        and "A.peer" in end - now
        and "A.view" in end
        and len(point["steps"]) == 3
    ):
        return "先保留查看，再移除编辑，最后开放复核，避免职责重叠。"
    if end - now and not now - end:
        return "本期有效任务尚有缺口。只补齐获批范围，按员工身份核验。"
    return "按仍在生效的任务调整授权。每一步都要复核保留项及已移除的路径。"


def decide(model, state, tickets, on, hold=""):
    point = boundary(tickets, on)
    before = None if hold else describe(state, model[state])
    point.update(before=before, steps=[], status="hold", guard=None, probe=None)
    if hold or not point["active"]:
        point["reason"] = hold or "没有在期工单。先确认是否存在未登记职责，不据此推断离岗。"
        return point, state
    required = set(point["required"])
    allowed = set(point["allowed"])
    # Other Odoo applications may depend on the employee's company membership.
    # No quote task can justify widening or shrinking it if all work is on a dashboard.
    quotes_needed = any(k.endswith((".self", ".peer", ".pool")) for k in required)
    route = search(model, state, required, allowed, keep_company=not quotes_needed)
    if route is None:
        reason = "现有配置无法在保留工作所需权限的同时满足上限，需要人工重审。"
        if conflicts(required):
            reason = "在期任务触发同区职责冲突。请拆分复核与看板编辑。"
        elif any(f"{z}.self" in required and f"{z}.pool" not in allowed for z in "AB"):
            reason = "个人销售还可读取待分配报价。没有只允许本人报价的合规角色。"
        point.update(status="blocked", reason=reason)
        return point, state
    for prev, nxt in pairwise(route):
        system, change = action(prev, nxt)
        point["steps"].append(dict(describe(nxt, model[nxt]), system=system, change=change))
    end = route[-1]
    point.update(
        status="plan" if point["steps"] else "match",
        reason=explain(point, model[state], model[end], required, allowed, tickets),
    )
    return point, end


def forecast(doc, model):
    """A date is a review trigger, never permission to execute a previous proposal."""
    definitions = validate(doc, model)
    cases = []
    for p in doc["people"]:
        tickets = expand(p["tickets"], definitions)
        times = {doc["as_of"]} | {
            d for t in tickets for d in (t["start"], t["end"]) if doc["as_of"] < d <= doc["through"]
        }
        state = config(p, model)
        hold = ""
        if not p["complete"] or p["confirmed_on"] != doc["as_of"]:
            hold = "工单清单不完整或快照未在当天确认。补齐证据后再审核，暂不变更。"
        elif state[1] != "none":
            hold = "同时具有财务职责。报价和看板的证据无法覆盖开票或财务查询，转交联合复核。"
        points = []
        for on in sorted(times):
            point, state = decide(model, state, tickets, on, hold)
            points.append(point)
        display = {k: p[k] for k in ("id", "title", "department", "job", "erp", "board")}
        cases.append(dict(display, tickets=tickets, points=points))
    return {"schema": REPORT, "catalog": dict(CATALOG), "cases": cases}
