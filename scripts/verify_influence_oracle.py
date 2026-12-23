"""Check the published influence matrix using only base rows and declared field sources."""

from __future__ import annotations

import json
import re
from collections import Counter, defaultdict, namedtuple
from graphlib import TopologicalSorter
from pathlib import Path

from accessrisk.enterprise_catalog import demo_database

ROOT = Path(__file__).resolve().parents[1]
METADATA = ROOT / "src/accessrisk/enterprise_catalog.json"
REPORT = ROOT / "web/influence-data.js"
SIZES = {"customer": 12, "orders": 12, "service_ticket": 12, "payment": 12, "audit_event": 1}
CONTROLS = {
    ("relink", "orders.customer_id"): 12,
    ("phone_prefix", "customer.phone"): 9,
    ("bank_prefix", "payment.bank_account"): 12,
}


def _unique(pairs):
    result = dict(pairs)
    if len(result) != len(pairs):
        raise ValueError("Duplicate catalog key")
    return result


def declared_inputs(assets: dict, actions: dict) -> dict[str, set[str]]:
    """Walk from projected fields back to base fields, including unverified declarations."""
    graph = {}
    for name, asset in assets.items():
        derived = name not in SIZES
        for column, spec in asset["fields"].items():
            sources = spec.get("sources", [])
            if bool(sources) != derived or len(sources) != len(set(sources)):
                raise ValueError("Invalid field sources")
            graph[f"{name}.{column}"] = sources

    origins = {}
    for field in TopologicalSorter(graph).static_order():
        if field not in graph:
            raise ValueError("Unknown upstream field")
        parents = graph[field]
        origins[field] = set().union(*(origins[p] for p in parents)) if parents else {field}

    paths = {}
    for action, spec in actions.items():
        asset = spec["asset"]
        fields = assets[asset]["fields"]
        columns = list(fields) if spec["columns"] == "*" else spec["columns"]
        if not columns or len(set(columns)) != len(columns) or set(columns) - fields.keys():
            raise ValueError("Invalid action projection")
        paths[action] = set().union(*(origins[f"{asset}.{column}"] for column in columns))
    return paths


def read_tables(assets: dict) -> dict[str, tuple]:
    """Take a read-only snapshot of the five fixed inputs, preserving nulls and duplicates."""
    if {name for name, spec in assets.items() if spec["kind"] == "table"} != SIZES.keys():
        raise ValueError("Unexpected base tables")
    tables = {}
    with demo_database() as db:
        for name, size in SIZES.items():
            cursor = db.execute(f'SELECT * FROM "{name}"')
            columns = [d[0] for d in cursor.description]
            fields = assets[name]["fields"]
            if set(columns) != fields.keys():
                raise ValueError("Unexpected base columns")
            record = namedtuple(name, columns)
            rows = tuple(record(*row) for row in cursor)
            if len(rows) != size:
                raise ValueError("Unexpected base row count")
            for column in columns:
                kind = {"INTEGER": int, "TEXT": str}[fields[column]["type"]]
                for row in rows:
                    value = getattr(row, column)
                    if value is None and (name, column) == ("customer", "phone"):
                        continue
                    if type(value) is not kind:
                        raise ValueError("Unexpected base value type")
            tables[name] = rows
    return tables


def _tail(value: str | None) -> str | None:
    if value is not None and re.fullmatch(r"[0-9]{8,19}", value):
        return "****" + value[-4:]
    return None


def project(tables: dict) -> dict[str, Counter]:
    """Evaluate the eleven projections as bags of tuples in Python."""
    customers = {c.customer_id: c for c in tables["customer"]}
    tickets = {t.order_id: t for t in tables["service_ticket"]}
    payments = defaultdict(list)
    for p in tables["payment"]:
        payments[p.order_id].append(p)

    result = {
        "phone_plain": [(c.customer_id, c.phone) for c in tables["customer"]],
        "contact_masked": [
            (c.customer_id, c.region, _tail(c.phone), c.tier) for c in tables["customer"]
        ],
        "contact_export": [(c.customer_id, c.region, c.phone, c.email) for c in tables["customer"]],
        "pay_submit": [(p.order_id, p.bank_account, p.paid_minor) for p in tables["payment"]],
        "pay_approve": [
            (p.payment_id, p.bank_account, p.paid_minor, p.stage) for p in tables["payment"]
        ],
        "audit_view": tables["audit_event"],
        "order_lookup": [],
        "order_export": [],
        "cash_reconcile": [],
        "legacy_export": [],
    }
    by_region = defaultdict(list)
    for order in tables["orders"]:
        customer = customers.get(order.customer_id)
        if customer is None:
            continue
        key, due = order.order_id, order.amount_minor
        region, phone = customer.region, customer.phone
        by_region[region].append(due)
        result["order_export"].append((key, region, phone, due))
        # The legacy expression preserves the prefix and passes malformed strings through.
        hint = None if phone is None else phone[:3] + "***" + phone[-4:]
        result["legacy_export"].append((key, hint, "archived"))
        if key in tickets:
            result["order_lookup"].append(
                (key, region, _tail(phone), order.state, tickets[key].case_status, order.service)
            )
        for p in payments.get(key, ()):
            result["cash_reconcile"].append(
                (key, region, due, p.paid_minor, due - p.paid_minor, _tail(p.bank_account))
            )
    result["order_summary"] = [
        (region, len(amounts), sum(amounts)) for region, amounts in by_region.items()
    ]
    return {action: Counter(rows) for action, rows in result.items()}


def replacements(source: str, value):
    if source == "customer.region":
        baseline = {"东": "南", "南": "西", "西": "北", "北": "东"}[value]
    elif source == "customer.phone":
        baseline = "00000009999"
        if value is not None and re.fullmatch(r"0[0-9]{10}", value):
            yield "phone_prefix", "9" + value[1:]
    elif source == "payment.bank_account":
        baseline = "0000000000009999"
        if not re.fullmatch(r"0[0-9]{15}", value):
            raise ValueError("Unexpected bank prefix input")
        yield "bank_prefix", "9" + value[1:]
    elif type(value) is int:
        baseline = value + 10_000
        if source == "orders.customer_id":
            yield "relink", (value + 4) % 12
    else:
        baseline = value + "_changed"
    yield "baseline", baseline


def outcome(before: Counter, after: Counter) -> str:
    if before.total() != after.total():
        return "count"
    return "same" if before != after else "unchanged"


def compute() -> dict:
    metadata = json.loads(METADATA.read_bytes(), object_pairs_hook=_unique)
    assets = _unique([(a["id"], a) for a in metadata["assets"]])
    actions = _unique([(a["id"], a) for a in metadata["actions"]])
    paths = declared_inputs(assets, actions)
    tables = read_tables(assets)
    reference = project(tables)
    if reference.keys() != paths.keys() or len(reference) != 11:
        raise ValueError("Unexpected projected actions")
    regions = {c.customer_id: c.region for c in tables["customer"]}
    for order in tables["orders"]:
        key = order.customer_id
        if key not in regions or regions[key] != regions.get((key + 4) % 12):
            raise ValueError("Relink requires two customers in the same region")

    totals = defaultdict(Counter)
    for table, records in tables.items():
        for column in records[0]._fields:
            source = f"{table}.{column}"
            for index, record in enumerate(records):
                old = getattr(record, column)
                for mode, new in replacements(source, old):
                    if new == old:
                        raise ValueError("Replacement did not change its input")
                    # Each experiment shares immutable rows with the same original snapshot.
                    row = record._replace(**{column: new})
                    variant = records[:index] + (row,) + records[index + 1 :]
                    results = project(tables | {table: variant})
                    for action, before in reference.items():
                        totals[mode, source, action][outcome(before, results[action])] += 1

    planned = {
        ("baseline", f"{name}.{column}"): SIZES[name]
        for name in SIZES
        for column in assets[name]["fields"]
    }
    if len(planned) != 22 or sum(planned.values()) != 220:
        raise ValueError("Unexpected baseline dimensions")
    planned.update(CONTROLS)
    expected = {(m, s, a): n for (m, s), n in planned.items() for a in actions}
    if {key: bucket.total() for key, bucket in totals.items()} != expected:
        raise ValueError("Incomplete influence trials")

    rows = [
        {
            "mode": mode,
            "source": source,
            "action": action,
            "path": source in paths[action],
            "trials": bucket.total(),
            "count": bucket["count"],
            "same": bucket["same"],
        }
        for (mode, source, action), bucket in sorted(totals.items())
    ]
    return {"schema": 1, "synthetic": True, "rows": rows}


def verify(expected: dict, source: bytes) -> None:
    # The wire format is canonical. Exact bytes also reject duplicate keys, 1 for true,
    # non-integral JSON numbers and executable content without interpreting JavaScript.
    payload = json.dumps(expected, sort_keys=True, ensure_ascii=False, separators=(",", ":"))
    encoded = f"window.ACCESS_INFLUENCE={payload};\n".encode()
    if encoded != source:
        difference = next(
            (i for i, (a, b) in enumerate(zip(encoded, source)) if a != b),
            min(len(encoded), len(source)),
        )
        raise ValueError(f"Influence report differs from the reference at byte {difference}")


def main() -> None:
    expected = compute()
    verify(expected, REPORT.read_bytes())
    print("Verified 275 influence rows across 11 projections and 4 separate modes.")


if __name__ == "__main__":
    main()
