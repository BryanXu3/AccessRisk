"""Offline, field-level catalog of an isolated synthetic enterprise."""

from __future__ import annotations

import hashlib
import json
import re
import sqlite3
from collections import defaultdict
from contextlib import closing, contextmanager
from pathlib import Path

METADATA = Path(__file__).with_suffix(".json")
MASK_POLICY = {
    "customer_masked.phone": "customer.phone",
    "order_masked.phone": "order_detail.phone",
    "reconciliation.account_tail": "payment.bank_account",
}
RULES = {
    "copy": "原值映射，沿用上游分级",
    "mask_last4": "仅保留末四位，无效输入置空",
    "group": "按大区分组",
    "sum": "按大区合计金额，保留来源分级",
    "count": "按大区统计订单数",
    "subtract": "应付金额减去已付金额",
}
ISSUES = {
    "unregistered": "扫描发现未登记列",
    "missing_column": "声明列未在扫描中找到",
    "type_drift": "列类型与声明不符或无法确认",
    "asset_drift": "表或视图缺失、类型变化或不可读",
    "unclassified": "缺少有效分级",
    "missing_source": "缺少上游字段",
    "unobserved_source": "视图未直接读取声明的来源列",
    "conflict": "来源、转换或分级声明冲突",
    "cycle": "血缘存在循环",
    "incomplete_source": "上游证据不完整",
    "unverified": "样本无法验证转换",
    "mask_unapproved": "该字段映射未获准降低分级",
    "projection_gap": "功能字段投影不完整",
}

# The SQLite objects and the policy manifest are distinct inputs to the audit.
_SCHEMA = """
CREATE TABLE customer(customer_id INTEGER PRIMARY KEY, region TEXT, phone TEXT, email TEXT, tier TEXT);
CREATE TABLE orders(order_id INTEGER PRIMARY KEY, customer_id INTEGER, amount_minor INTEGER,
                    state TEXT, service TEXT);
CREATE TABLE service_ticket(order_id INTEGER PRIMARY KEY, case_status TEXT, note TEXT);
CREATE TABLE payment(payment_id INTEGER PRIMARY KEY, order_id INTEGER, bank_account TEXT,
                     paid_minor INTEGER, stage TEXT);
CREATE TABLE audit_event(actor_key TEXT, action_code TEXT, time_bucket TEXT, outcome TEXT);

CREATE VIEW customer_masked AS
  SELECT customer_id, region,
         CASE WHEN length(phone) BETWEEN 8 AND 19 AND phone NOT GLOB '*[^0-9]*'
              THEN '****' || substr(phone,-4) END AS phone, tier FROM customer;
CREATE VIEW customer_export_file AS SELECT customer_id, region, phone, email FROM customer;
CREATE VIEW order_detail AS
  SELECT o.order_id, o.customer_id, c.region, c.phone, o.amount_minor, o.state, o.service
    FROM orders o JOIN customer c USING (customer_id);
CREATE VIEW order_masked AS
  SELECT d.order_id, d.region,
         CASE WHEN length(d.phone) BETWEEN 8 AND 19 AND d.phone NOT GLOB '*[^0-9]*'
              THEN '****' || substr(d.phone,-4) END AS phone, d.state, t.case_status, d.service
    FROM order_detail d JOIN service_ticket t USING (order_id);
CREATE VIEW fact_orders AS SELECT order_id, region, amount_minor, phone FROM order_detail;
CREATE VIEW order_summary_board AS
  SELECT region, count(order_id) AS order_count, sum(amount_minor) AS gross_minor
    FROM fact_orders GROUP BY region;
CREATE VIEW order_export_file AS SELECT order_id, region, phone, amount_minor FROM fact_orders;
CREATE VIEW reconciliation AS
  SELECT f.order_id, f.region, f.amount_minor AS due_minor, p.paid_minor,
         f.amount_minor - p.paid_minor AS delta_minor,
         CASE WHEN length(p.bank_account) BETWEEN 8 AND 19 AND p.bank_account NOT GLOB '*[^0-9]*'
              THEN '****' || substr(p.bank_account,-4) END AS account_tail
    FROM fact_orders f JOIN payment p USING (order_id);
CREATE VIEW legacy_report AS
  SELECT order_id, substr(phone,1,3) || '***' || substr(phone,-4) AS phone_hint,
         'archived' AS old_memo FROM fact_orders;
"""


@contextmanager
def demo_database():
    """Use an ephemeral fixture. The scanner never returns its row data."""
    with closing(sqlite3.connect(":memory:")) as con:
        con.executescript(_SCHEMA)
        for i in range(12):
            region = ("东", "南", "西", "北")[i % 4]
            phone = (None, "123", "0000000x123")[i] if i < 3 else f"0000000{i:04}"
            amount = 2000 + i * 13
            con.execute(
                "INSERT INTO customer VALUES (?,?,?,?,?)",
                (i, region, phone, f"demo{i}@example.invalid", "A" if i % 2 else "B"),
            )
            con.execute(
                "INSERT INTO orders VALUES (?,?,?,?,?)",
                (100 + i, i, amount, "delivered", "standard"),
            )
            con.execute("INSERT INTO service_ticket VALUES (?,?,?)", (100 + i, "closed", "test"))
            con.execute(
                "INSERT INTO payment VALUES (?,?,?,?,?)",
                (200 + i, 100 + i, f"000000000000{i:04}", amount - i % 3, "pending"),
            )
        con.execute("INSERT INTO audit_event VALUES ('demo', 'order_lookup', 'am', 'read')")
        yield con


def _index(items: list[dict]) -> dict[str, dict]:
    by_id = {item["id"]: item for item in items}
    if len(by_id) != len(items) or any(not re.fullmatch("[a-z][a-z0-9_]*", k) for k in by_id):
        raise ValueError("Conflicting or invalid catalog identifiers")
    return by_id


def _scan(con, assets):
    kinds = dict(con.execute("SELECT name,type FROM sqlite_schema WHERE type IN ('table','view')"))
    columns, samples, broken, reads = {}, {}, set(), set()

    def observe(operation, table, column, database, view):
        if operation == sqlite3.SQLITE_READ and view and column:
            reads.add((view, f"{table}.{column}"))
        return sqlite3.SQLITE_OK

    for key, asset in assets.items():
        expected = "table" if asset["kind"] == "table" else "view"
        if kinds.get(key) != expected:
            broken.add(key)
        try:
            columns[key] = dict(con.execute("SELECT name,type FROM pragma_table_xinfo(?)", (key,)))
            con.set_authorizer(observe)
            try:
                cursor = con.execute(f'SELECT * FROM "{key}"')
                names = [col[0] for col in cursor.description]
                samples[key] = [dict(zip(names, row, strict=True)) for row in cursor]
            finally:
                con.set_authorizer(None)
        except sqlite3.DatabaseError:
            columns[key], samples[key] = {}, []
            broken.add(key)
    return columns, samples, broken, sorted(set(kinds) - assets.keys()), reads


def _type_matches(name, expected, declared, rows):
    types = {"TEXT": str, "INTEGER": int}
    if expected not in types or (declared and declared.upper() != expected):
        return False
    values = [row.get(name) for row in rows if row.get(name) is not None]
    return bool(declared or values) and all(type(v) is types[expected] for v in values)


def _mask(value):
    if isinstance(value, str) and re.fullmatch("[0-9]{8,19}", value):
        return "****" + value[-4:]
    return None


def _verify(samples, field, join):
    """Check all demo rows against independent Python operations on source values."""
    operation = field["transform"]
    target = samples[field["asset"]]
    groups = []
    try:
        for src in field["upstream"]:
            table, column = src.split(".")
            index = defaultdict(list)
            for row in samples[table]:
                index[row[join]].append(row[column])
            groups.append(index)
        keys = {row[join] for row in target}
        if not keys or None in keys or any(keys != group.keys() for group in groups):
            return False
        grouped = operation in ("group", "sum", "count")
        if grouped and len(keys) != len(target):
            return False
        nonempty = False
        for row in target:
            buckets = [group[row[join]] for group in groups]
            if not grouped and any(len(bucket) != 1 for bucket in buckets):
                return False
            values = buckets[0]
            if operation == "copy":
                expected = values[0]
            elif operation == "mask_last4":
                expected = _mask(values[0])
                nonempty |= expected is not None
            elif operation == "subtract":
                expected = values[0] - buckets[1][0]
            elif operation == "sum":
                expected = sum(values)
            elif operation == "count":
                expected = sum(value is not None for value in values)
            elif operation == "group":
                if len(set(values)) != 1:
                    return False
                expected = values[0]
            else:
                return False
            if row[field["column"]] != expected:
                return False
        return operation != "mask_last4" or nonempty
    except (KeyError, TypeError, ValueError):
        return False


def _fields(assets, columns, samples, broken):
    fields = {}
    for key, asset in assets.items():
        expected = asset["fields"]
        observed = columns[key]
        for name in dict.fromkeys([*expected, *observed]):
            policy = expected.get(name, {})
            derived = asset["kind"] != "table"
            operation = policy.get("transform", "copy" if derived else "source")
            level = policy.get("level", 0)
            issues = set()
            if key in broken:
                issues.add("asset_drift")
            if name not in expected:
                issues.add("unregistered")
            if name not in observed:
                issues.add("missing_column")
            elif policy and not _type_matches(
                name, policy.get("type"), observed[name], samples[key]
            ):
                issues.add("type_drift")
            if type(level) is not int or level not in range(5):
                level = 0
                issues.add("unclassified")
            if not derived and not level:
                issues.add("unclassified")
            code = f"{key}.{name}"
            fields[code] = {
                "id": code,
                "title": policy.get("title", f"未登记列 · {name}"),
                "asset": key,
                "column": name,
                "type": policy.get("type", "UNKNOWN"),
                "observed_type": observed.get(name) or None,
                "level": level,
                "complete": False,
                "protection": "unknown",
                "upstream": list(policy.get("sources", [])),
                "downstream": [],
                "actions": [],
                "transform": operation,
                "issues": issues,
            }
    return fields


def _propagate(assets, fields, samples, reads):
    done = set()

    def resolve(code, stack):
        if code in done:
            return
        if code in stack:
            for node in stack[stack.index(code) :]:
                fields[node]["issues"].add("cycle")
            return
        item = fields[code]
        issues = item["issues"]
        asset = assets[item["asset"]]
        operation = item["transform"]
        sources = item["upstream"]
        if asset["kind"] == "table":
            if sources or operation != "source":
                issues.add("conflict")
            if not issues:
                item.update(protection="plain", complete=True)
            done.add(code)
            return
        if not sources or any(src not in fields for src in sources):
            issues.add("missing_source")
        elif any((item["asset"], src) not in reads for src in sources):
            issues.add("unobserved_source")
        if operation not in RULES or len(sources) != len(set(sources)):
            issues.add("conflict")
        if sources and len(sources) != (2 if operation == "subtract" else 1):
            issues.add("conflict")
        parents = [fields[src] for src in sources if src in fields]
        for parent in parents:
            resolve(parent["id"], stack + (code,))
            if not parent["complete"]:
                issues.add("incomplete_source")
        if operation == "mask_last4" and MASK_POLICY.get(code) not in sources:
            issues.add("mask_unapproved")
        spec = asset["fields"].get(item["column"], {})
        join = spec.get("join", asset.get("join"))
        if sources and not issues - {"mask_unapproved"} and not _verify(samples, item, join):
            issues.add("unverified")
        inherited = max((p["level"] for p in parents), default=0)
        if not issues:
            if operation == "mask_last4":
                inherited = max(3, inherited - 1)
                item["protection"] = "masked"
            elif operation in ("group", "count", "sum"):
                item["protection"] = "aggregate"
            elif operation == "copy":
                item["protection"] = parents[0]["protection"]
            else:
                item["protection"] = "plain"
            item["complete"] = True
        item["level"] = max(item["level"], inherited)
        done.add(code)

    for code in fields:
        resolve(code, ())
    lineage = []
    for code, item in fields.items():
        item["issues"] = sorted(item["issues"])
        transform = item["transform"]
        for src in dict.fromkeys(item["upstream"]):
            if src in fields:
                fields[src]["downstream"].append(code)
                lineage.append(
                    {
                        "src": src,
                        "dst": code,
                        "transform": transform,
                        "rule": RULES.get(transform, "待核实"),
                        "verified": item["complete"],
                        "source_observed": (item["asset"], src) in reads,
                    }
                )
    return lineage


def _actions(actions, assets, fields):
    result = []
    for key, action in actions.items():
        asset, columns = action["asset"], action["columns"]
        if action["operation"] not in ("view", "export", "approve", "submit"):
            raise ValueError("Unknown action operation")
        candidates = (
            [f["id"] for f in fields.values() if f["asset"] == asset]
            if columns == "*"
            else [f"{asset}.{name}" for name in columns]
        )
        selected = [fields[code] for code in dict.fromkeys(candidates) if code in fields]
        issues = {issue for field in selected for issue in field["issues"]}
        if not selected or len(selected) != len(candidates) or asset not in assets:
            issues.add("projection_gap")
        for field in selected:
            field["actions"].append(key)
        level = max((field["level"] for field in selected), default=0)
        top = {f["protection"] for f in selected if f["level"] == level}
        exposure = next((p for p in ("plain", "masked", "aggregate") if p in top), "unknown")
        result.append(
            {
                **{k: v for k, v in action.items() if k != "columns"},
                "projection": "wildcard" if columns == "*" else "explicit",
                "fields": [field["id"] for field in selected],
                "level": level,
                "exposure": "unknown" if issues else exposure,
                "external": action["operation"] == "export",
                "complete": not issues,
                "issues": sorted(issues),
            }
        )
    return result


def inspect_catalog(con: sqlite3.Connection, metadata: dict) -> dict:
    """Compare a local demonstration fixture with a distinct column policy manifest."""
    systems = _index(metadata["systems"])
    assets = _index(metadata["assets"])
    actions = _index(metadata["actions"])
    if any(row["system"] not in systems for row in [*assets.values(), *actions.values()]):
        raise ValueError("Unknown catalog system")
    if any(path for _, _, path in con.execute("PRAGMA database_list")):
        raise ValueError("This demonstration only scans in-memory fixtures")
    columns, samples, broken, unregistered, reads = _scan(con, assets)
    fields = _fields(assets, columns, samples, broken)
    lineage = _propagate(assets, fields, samples, reads)
    projections = _actions(actions, assets, fields)
    definitions = {
        name: hashlib.sha256(ddl.encode("utf-8")).hexdigest()
        for name, ddl in con.execute(
            "SELECT name,sql FROM main.sqlite_schema WHERE type IN ('table','view')"
        )
        if name in assets and ddl is not None
    }
    inventory = []
    for key, asset in assets.items():
        members = [f for f in fields.values() if f["asset"] == key]
        inventory.append(
            {
                **{k: v for k, v in asset.items() if k not in ("fields", "join")},
                "definition_sha256": definitions.get(key),
                "fields": [f["id"] for f in members],
                "level": max((f["level"] for f in members), default=0),
                "complete": bool(members) and all(f["complete"] for f in members),
            }
        )
    masks = [f for f in fields.values() if f["transform"] == "mask_last4"]
    drift = {"unregistered", "missing_column", "type_drift", "asset_drift"}
    return {
        "schema": 1,
        "synthetic": True,
        "systems": list(systems.values()),
        "assets": inventory,
        "fields": list(fields.values()),
        "actions": projections,
        "lineage": lineage,
        "issue_labels": ISSUES.copy(),
        "scan": {
            "engine": "SQLite :memory:",
            "assets": len(assets) - len(broken),
            "columns": sum(len(names) for names in columns.values()),
            "complete_fields": sum(f["complete"] for f in fields.values()),
            "complete_actions": sum(a["complete"] for a in projections),
            "verified_edges": sum(e["verified"] for e in lineage),
            "observed_edges": sum(e["source_observed"] for e in lineage),
            "verified_masks": [f["id"] for f in masks if f["complete"]],
            "unverified_masks": [f["id"] for f in masks if not f["complete"]],
            "drift": [f["id"] for f in fields.values() if drift.intersection(f["issues"])],
            "unregistered_assets": unregistered,
        },
    }


def trace_field(catalog: dict, field_id: str) -> dict:
    """Trace potential data flow. A downstream action need not expose the original value."""
    fields = {field["id"]: field for field in catalog["fields"]}
    if field_id not in fields:
        raise KeyError("Unknown catalog field")

    def reach(direction):
        seen, pending = {field_id}, [field_id]
        for node in pending:
            for neighbor in fields[node][direction]:
                if neighbor in fields and neighbor not in seen:
                    pending.append(neighbor)
                    seen.add(neighbor)
        return pending[1:]

    downstream = reach("downstream")
    reachable = {field_id, *downstream}
    actions = [a for a in catalog["actions"] if reachable.intersection(a["fields"])]
    return {
        "field": field_id,
        "upstream": reach("upstream"),
        "downstream": downstream,
        "actions": [a["id"] for a in actions],
        "external": [a["id"] for a in actions if a["external"]],
        "incomplete": sorted(key for key in reachable if not fields[key]["complete"]),
    }


def _unique_keys(pairs):
    result = dict(pairs)
    if len(result) != len(pairs):
        raise ValueError("Duplicate key in catalog metadata")
    return result


def build_catalog() -> dict:
    """Build a fresh, deterministic catalog with no external dependencies or credentials."""
    with demo_database() as con:
        metadata = json.loads(METADATA.read_text(encoding="utf-8"), object_pairs_hook=_unique_keys)
        return inspect_catalog(con, metadata)
