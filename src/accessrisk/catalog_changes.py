"""Paired, in-memory catalog scans with a fixed workforce and frozen audit evidence."""

from __future__ import annotations

import json
import sqlite3
from collections import defaultdict
from contextlib import closing

from .enterprise_catalog import METADATA, build_catalog, demo_database, inspect_catalog, trace_field
from .enterprise_iam import approved, directory
from .governance import digest, review
from .governance_flow import ReceiptBook

ACTION = "order_lookup"
PHONE = "order_masked.phone"
EXTRA = "order_masked.phone_raw"
UNRELATED = "service_ticket.escalation_hours"
COLUMNS = ("order_id", "region", "phone", "state", "case_status", "service")
CASES = {
    "mask_plain": (
        PHONE,
        "尾号变成原文",
        "列名和授权未变，查询改为直接返回手机号，目录同步登记原值映射。",
    ),
    "mask_failed": (
        PHONE,
        "掩码核验失败",
        "视图的输出不再符合末四位规则。失去保护证据时，先核查实际输出。",
    ),
    "wildcard": (
        EXTRA,
        "通配查询带出新列",
        "同一订单视图新增原文列，查询全部字段的功能自动包含该列。",
    ),
    "explicit": (EXTRA, "显式查询隔离新列", "增加相同的原文列，功能继续只读原先列出的六个字段。"),
    "unrelated": (
        UNRELATED,
        "不参与查询的列",
        "工单表新增内部时限列，现有订单视图与已登记功能均不读取它。",
    ),
    "repair": (
        EXTRA,
        "收窄查询字段",
        "视图保留新增列，把通配查询改回显式六列，复核任务缺口和原文路径。",
    ),
}


def _one(rows, key):
    matches = [r for r in rows if r["id"] == key]
    if len(matches) != 1:
        raise ValueError("Missing or ambiguous catalog definition")
    return matches[0]


def _change_view(con, metadata, change):
    if change not in {"mask_plain", "mask_failed", "wildcard"}:
        raise ValueError("Unsupported synthetic view")
    if any(path for _, _, path in con.execute("PRAGMA database_list")):
        raise ValueError("This experiment only changes in-memory fixtures")
    fields = _one(metadata["assets"], "order_masked")["fields"]
    if change == "mask_plain":
        expression = "d.phone"
        fields["phone"].update(transform="copy", title="收件手机号（原文）")
    else:
        mask = (
            "'****' || substr(d.phone,-4)"
            if change == "wildcard"
            else "'***' || substr(d.phone,-3)"
        )
        expression = f"""CASE WHEN length(d.phone) BETWEEN 8 AND 19
                        AND d.phone NOT GLOB '*[^0-9]*' THEN {mask} END"""
    suffix = ""
    if change == "wildcard":
        suffix = ", d.phone AS phone_raw"
        fields["phone_raw"] = {
            "title": "收件手机号（原文）",
            "type": "TEXT",
            "sources": ["order_detail.phone"],
            "transform": "copy",
        }
    con.execute("DROP VIEW order_masked")
    con.execute(f"""CREATE VIEW order_masked AS
        SELECT d.order_id,d.region,{expression} AS phone,d.state,t.case_status,d.service{suffix}
        FROM order_detail d JOIN service_ticket t USING(order_id)""")


def _probe(con, focus, present):
    # Compare to the original CRM join rather than the intermediate view declaration.
    # Only aggregate counts leave SQLite.
    result = {"valid_rows": 0, "mask_match": None, "plain_match": None}
    if focus == UNRELATED or not present:
        return result
    column = {PHONE: "v.phone", EXTRA: "v.phone_raw"}[focus]
    n, mask, plain = con.execute(f"""
        SELECT count(*),
               count(CASE WHEN {column}='****'||substr(c.phone,-4) THEN 1 END),
               count(CASE WHEN {column}=c.phone THEN 1 END)
        FROM order_masked v JOIN orders o USING(order_id)
        JOIN customer c ON o.customer_id=c.customer_id
        WHERE c.phone NOT GLOB '*[^0-9]*' AND length(c.phone) BETWEEN 8 AND 19
        """).fetchone()
    return {"valid_rows": n, "mask_match": mask, "plain_match": plain}


def _scan(con, meta, focus):
    catalog = inspect_catalog(con, meta)
    company = directory(catalog)
    company["catalog_sha256"] = digest(catalog)
    columns = _one(meta["actions"], ACTION)["columns"]
    if columns == "*":
        projection = "wildcard"
        query = "SELECT * FROM order_masked LIMIT 0"
    elif columns == list(COLUMNS):
        projection = "explicit"
        query = "SELECT order_id,region,phone,state,case_status,service FROM order_masked LIMIT 0"
    else:
        raise ValueError("Only the controlled projection pair is supported")
    names = [f"order_masked.{c[0]}" for c in con.execute(query).description]
    action = company["actions"][ACTION]
    if names != action["fields"] or projection != action["projection"]:
        raise ValueError("SQLite projection and registered action disagree")

    fields = {f["id"]: f for f in catalog["fields"]}
    field = fields.get(focus, {})
    view_width = len(_one(catalog["assets"], "order_masked")["fields"])
    asset = _one(catalog["assets"], focus.partition(".")[0])
    state = {
        "asset": asset["id"],
        "owner": asset["owner"],
        "definition_sha256": asset["definition_sha256"],
        "field_present": bool(field),
        "projected": focus in names,
        "projection": projection,
        "protection": field.get("protection", "absent"),
        "level": field.get("level", 0),
        "complete": field.get("complete", False),
        "transform": field.get("transform"),
        "issues": field.get("issues", []),
        "view_columns": view_width,
        "action_columns": len(names),
        "revision": company["catalog_sha256"],
        **_probe(con, focus, bool(field)),
    }
    # This probe has a fixed six-column contract, separate from the current action definition.
    phone = fields[PHONE]
    if not phone["complete"] or phone["protection"] == "unknown":
        contract = "uncertain"
    elif phone["protection"] != "masked":
        contract = "raw"
    elif names != [f"order_masked.{c}" for c in COLUMNS]:
        contract = "extra"
    else:
        contract = "met"

    direct = defaultdict(set)
    plain = defaultdict(set)
    phone_fields = {"customer.phone", *trace_field(catalog, "customer.phone")["downstream"]}
    for key, person in company["people"].items():
        for row in person["effective"]:
            region = row["region"]
            for name in row["fields"]:
                direct[key, region, row["action"], name].update(p["grant"] for p in row["sources"])
                info = fields[name]
                if name in phone_fields and info["complete"] and info["protection"] == "plain":
                    plain[key, region].add(row["action"])
    return {
        "state": state,
        "company": company,
        "fields": fields,
        "direct": direct,
        "plain": plain,
        "contract": contract,
    }


def _paired(case):
    if type(case) is not str or case not in CASES:
        raise ValueError("Choose a registered catalog change")
    focus = CASES[case][0]
    metadata = json.loads(METADATA.read_text(encoding="utf-8"))
    with demo_database() as con:
        action = _one(metadata["actions"], ACTION)
        if case == "explicit":
            action["columns"] = list(COLUMNS)
        elif case == "repair":
            _change_view(con, metadata, "wildcard")
        before = _scan(con, metadata, focus)
        if case == "repair":
            action["columns"] = list(COLUMNS)
        elif case == "unrelated":
            con.execute(
                "ALTER TABLE service_ticket ADD COLUMN escalation_hours INTEGER NOT NULL DEFAULT 0"
            )
            _one(metadata["assets"], "service_ticket")["fields"]["escalation_hours"] = {
                "type": "INTEGER",
                "level": 2,
                "title": "内部升级时限",
            }
        else:
            _change_view(con, metadata, "wildcard" if case == "explicit" else case)
        after = _scan(con, metadata, focus)
    return before, after


def _changes(before, after):
    # New downstream consumers don't change a source column's own protection or projection.
    def shape(item):
        return {k: v for k, v in item.items() if k != "downstream"}

    a, b = before["fields"], after["fields"]
    fields = sorted(k for k in a.keys() | b.keys() if shape(a.get(k, {})) != shape(b.get(k, {})))
    actions = []
    for k, old in before["company"]["actions"].items():
        new = after["company"]["actions"][k]
        if old != new or set(fields).intersection(new["fields"]):
            actions.append(k)
    return fields, sorted(actions)


def _impact(before, after):
    old, new = before["direct"], after["direct"]
    changed = {key: "added" for key in new.keys() - old.keys()}
    changed.update({key: "removed" for key in old.keys() - new.keys()})
    for key in old.keys() & new.keys():
        f = key[-1]
        a, b = before["fields"][f], after["fields"][f]
        if a["complete"] and not b["complete"]:
            changed[key] = "unverified"
        elif a["protection"] == "masked" and b["protection"] == "plain":
            changed[key] = "weakened"
    rows = []
    for key, change in sorted(changed.items()):
        subject, region, action, field = key
        area = subject, region
        person = after["company"]["people"][subject]
        required, allowed = approved(person)
        atom = action, field, region
        old_plain = before["plain"].get(area, set())
        new_plain = after["plain"].get(area, set())
        rows.append(
            {
                "subject": subject,
                "status": person["status"],
                "region": region,
                "action": action,
                "field": field,
                "change": change,
                "required": atom in required,
                "allowed": atom in allowed,
                "grants": sorted(old.get(key, set()) | new.get(key, set())),
                "had_plain": bool(old_plain),
                "has_plain": bool(new_plain),
                "previous_plain_actions": sorted(old_plain),
                "current_plain_actions": sorted(new_plain),
            }
        )

    staff = [r for r in rows if r["status"] != "left"]
    left = [r for r in rows if r["status"] == "left"]
    additions = after["plain"].keys() - before["plain"].keys()
    previously = {s for s, _ in before["plain"]}
    areas = {(r["subject"], r["region"]) for r in staff}
    impact = {
        "people": len({r["subject"] for r in staff}),
        "areas": len(areas),
        "sources": len({g for r in staff for g in r["grants"]}),
        "left_people": len({r["subject"] for r in left}),
        "left_sources": len({g for r in left for g in r["grants"]}),
        **{
            kind: sum(r["change"] == kind for r in staff)
            for kind in ("added", "removed", "weakened", "unverified")
        },
        "new_plain_areas": len(
            {
                (r["subject"], r["region"])
                for r in staff
                if ACTION in r["current_plain_actions"]
                and ACTION not in r["previous_plain_actions"]
            }
        ),
        "required_lost": sum(r["change"] == "removed" and r["required"] for r in staff),
        "outside_added": sum(r["change"] == "added" and not r["allowed"] for r in staff),
        "first_plain_areas": len(areas & additions),
        "first_plain_people": len({s for s, _ in areas & additions} - previously),
        "closed_plain_areas": len(areas & (before["plain"].keys() - after["plain"].keys())),
    }
    return rows, impact


def _history(before, after, focus):
    def audit(snapshot):
        return {e["id"]: e for p in snapshot["company"]["people"].values() for e in p["audit"]}

    a, b = audit(before), audit(after)
    changed = sum(a.get(k) != b.get(k) for k in a.keys() | b.keys())
    if changed:
        raise ValueError("A catalog revision rewrote audit evidence")
    return {
        "events": len(a),
        "lookup_success": sum(
            e["action"] == ACTION and e["result"] == "success" for e in a.values()
        ),
        "field_success": sum(focus in e["fields"] and e["result"] == "success" for e in a.values()),
        "changed": changed,
        "post_change": None,
    }


def _request(before, after):
    params = {
        "subject": "E101",
        "mode": "request",
        "roles": ["orders"],
        "scope": "home",
        "days": 30,
        "remove": [],
    }
    a = review(before["company"], params)
    b = review(after["company"], params)

    def summary(report):
        return {
            "code": report["decision"]["code"],
            "title": report["decision"]["title"],
            "outside": report["counts"]["outside_after"],
            "missing": report["counts"]["missing"],
            "protection_breaches": report["facts"]["protection_breaches"],
        }

    # Exercise the live review gate using only the first two steps and an ephemeral receipt book.
    with closing(sqlite3.connect(":memory:")) as con:
        book = ReceiptBook(con, a)
        state = book.advance(0, book.steps[0]["actor"], before["company"])
        if state == "recorded":
            state = book.advance(1, book.steps[1]["actor"], after["company"])
        if con.execute("SELECT count(*) FROM simulation").fetchone()[0]:
            raise ValueError("Unexpected simulation receipt")
    return {
        "subject": params["subject"],
        "roles": params["roles"],
        "days": params["days"],
        "before": summary(a),
        "after": summary(b),
        "evidence_changed": a["evidence"] != b["evidence"],
        "old_review": state,
        "contract_before": before["contract"],
        "contract": after["contract"],
    }


def _roster(company):
    return {
        "people": {
            key: {k: v for k, v in person.items() if k not in ("audit", "effective")}
            for key, person in company["people"].items()
        },
        "roles": {
            key: (role["actions"], role["includes"], role["paths"])
            for key, role in company["roles"].items()
        },
        "policy_revision": company["policy_revision"],
    }


def compare_change(case):
    """Evaluate one named intervention with no user-supplied SQL, catalog or connection."""
    before, after = _paired(case)
    if _roster(before["company"]) != _roster(after["company"]):
        raise ValueError("The employee roster or authority sources changed")
    field, title, detail = CASES[case]
    changed_fields, changed_actions = _changes(before, after)
    holders, impact = _impact(before, after)
    return {
        "id": case,
        "title": title,
        "detail": detail,
        "field": field,
        "action": ACTION,
        "before": before["state"],
        "after": after["state"],
        "changed_fields": changed_fields,
        "changed_actions": changed_actions,
        "impact": impact,
        "holders": holders,
        "history": _history(before, after, field),
        "request": _request(before, after),
    }


def study():
    cases = [compare_change(case) for case in CASES]
    baseline = directory(build_catalog())
    people = baseline["people"]
    return {
        "schema": "catalog-changes/1",
        "synthetic": True,
        "summary": {
            "people": len(people),
            "employed": sum(p["status"] != "left" for p in people.values()),
            "roles": len(baseline["roles"]),
            "active_grants": sum(g["active"] for p in people.values() for g in p["grants"]),
            "audit_events": sum(len(p["audit"]) for p in people.values()),
        },
        "cases": cases,
    }
