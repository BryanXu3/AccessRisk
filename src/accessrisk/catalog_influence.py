"""Compare declared value paths with changes in synthetic SQLite projections."""

from __future__ import annotations

import re
import sqlite3
from collections import Counter, defaultdict
from contextlib import contextmanager

from .enterprise_catalog import build_catalog, demo_database, trace_field

_ROW_COUNTS = {"customer": 12, "orders": 12, "service_ticket": 12, "payment": 12, "audit_event": 1}
_TRIALS = {"baseline": 220, "relink": 12, "phone_prefix": 9, "bank_prefix": 12}
_NEXT_REGION = {"东": "南", "南": "西", "西": "北", "北": "东"}
_IDENTIFIER = re.compile(r"[a-z][a-z0-9_]*")


def _prepare(con: sqlite3.Connection, catalog: dict) -> tuple[dict, dict]:
    """Resolve identifiers against the fixture before constructing any queries."""
    if con.execute("PRAGMA database_list").fetchall() != [(0, "main", "")]:
        raise ValueError("Only the isolated in-memory fixture is supported")
    if catalog.get("schema") != 1 or catalog.get("synthetic") is not True:
        raise ValueError("Expected a synthetic enterprise catalog")
    objects = dict(con.execute("SELECT name,type FROM main.sqlite_schema"))
    assets = {asset["id"]: asset for asset in catalog["assets"]}
    fields = {field["id"]: field for field in catalog["fields"]}
    if (
        len(catalog["assets"]) != 14
        or len(assets) != 14
        or assets.keys() != objects.keys()
        or len(catalog["fields"]) != 63
        or len(fields) != 63
        or {name for name, kind in objects.items() if kind == "table"} != _ROW_COUNTS.keys()
    ):
        raise ValueError("Unexpected fixture inventory")

    sources = {}
    for table, asset in assets.items():
        is_table = asset["kind"] == "table"
        if not _IDENTIFIER.fullmatch(table) or objects[table] != ("table" if is_table else "view"):
            raise ValueError("Catalog asset type mismatch")
        columns = dict(con.execute("SELECT name,type FROM pragma_table_xinfo(?)", (table,)))
        ids = {f"{table}.{column}" for column in columns}
        if (
            ids != set(asset["fields"])
            or len(ids) != len(asset["fields"])
            or not ids <= fields.keys()
            or not all(_IDENTIFIER.fullmatch(name) for name in columns)
        ):
            raise ValueError("Catalog field mismatch")
        for column, kind in columns.items():
            source = f"{table}.{column}"
            if is_table:
                if kind not in ("TEXT", "INTEGER") or fields[source]["type"] != kind:
                    raise ValueError("Unexpected source type")
                sources[source] = kind

    edges = {(edge["src"], edge["dst"]) for edge in catalog["lineage"]}
    downstream = {(key, dst) for key, field in fields.items() for dst in field["downstream"]}
    if (
        len(sources) != 22
        or len(edges) != 41
        or len(catalog["lineage"]) != len(edges)
        or edges != downstream
        or any(dst not in fields for _, dst in edges)
    ):
        raise ValueError("Incomplete catalog graph")
    queries = {}
    for action in catalog["actions"]:
        key, table, selected = action["id"], action["asset"], action["fields"]
        if (
            not _IDENTIFIER.fullmatch(key)
            or key in queries
            or table not in assets
            or not selected
            or len(set(selected)) != len(selected)
            or not set(selected) <= set(assets[table]["fields"])
            or (
                action["projection"] == "wildcard" and len(selected) != len(assets[table]["fields"])
            )
            or "projection_gap" in action["issues"]
        ):
            raise ValueError("Invalid action projection")
        columns = ",".join(f'r."{field.split(".")[1]}"' for field in selected)
        queries[key] = f'SELECT {columns} FROM main."{table}" AS r'
    if len(queries) != 11:
        raise ValueError("Expected all eleven projections")
    return sources, queries


def _snapshot(con, sources):
    cells = {}
    for source in sources:
        table, column = source.split(".")
        sql = f'SELECT rowid,"{column}" FROM main."{table}" ORDER BY rowid'
        cells[source] = con.execute(sql).fetchall()
    return cells


def _baseline(source, kind, old):
    if source == "customer.phone" and (old is None or type(old) is str):
        return "00000009999"
    if kind == "INTEGER" and type(old) is int:
        return old + 10000
    if kind != "TEXT" or type(old) is not str:
        raise ValueError("Unexpected value type in fixture")
    if source == "customer.region":
        if old not in _NEXT_REGION:
            raise ValueError("Unknown fixture region")
        return _NEXT_REGION[old]
    if source == "payment.bank_account":
        return "0000000000009999"
    return old + "_changed"


def _plan(sources, cells):
    regions = dict(cells["customer.region"])
    customers = {key: regions[rid] for rid, key in cells["customer.customer_id"]}
    if customers.keys() != set(range(12)) or set(customers.values()) != _NEXT_REGION.keys():
        raise ValueError("Unexpected customers or regions")
    # Start with intact joins. Only baseline substitutions may deliberately break them.
    for parent, child in (
        ("customer.customer_id", "orders.customer_id"),
        ("orders.order_id", "payment.order_id"),
        ("orders.order_id", "service_ticket.order_id"),
    ):
        if Counter(value for _, value in cells[parent]) != Counter(
            value for _, value in cells[child]
        ):
            raise ValueError("Broken initial fixture relationship")
    plan = defaultdict(list)
    for source, kind in sources.items():
        if len(cells[source]) != _ROW_COUNTS[source.split(".")[0]]:
            raise ValueError("Incorrect source row count")
        for rid, old in cells[source]:
            new = _baseline(source, kind, old)
            if old == new:
                raise ValueError("Ineffective baseline substitution")
            plan["baseline", source].append((rid, old, new))
            if source == "orders.customer_id":
                linked = (old + 4) % 12
                if old not in customers or customers[linked] != customers[old]:
                    raise ValueError("Expected a distinct customer in the same region")
                plan["relink", source].append((rid, old, linked))
            elif source == "customer.phone" and re.fullmatch("[0-9]{11}", old or ""):
                if not old.startswith("0"):
                    raise ValueError("Unexpected phone prefix")
                plan["phone_prefix", source].append((rid, old, "9" + old[1:]))
            elif source == "payment.bank_account":
                if not re.fullmatch("0[0-9]{15}", old):
                    raise ValueError("Unexpected account format")
                plan["bank_prefix", source].append((rid, old, "9" + old[1:]))
    trials = Counter()
    for (mode, _), changes in plan.items():
        trials[mode] += len(changes)
    if len(plan) != 25 or trials != _TRIALS:
        raise ValueError("Unexpected trial coverage")
    return plan


@contextmanager
def _change(con, cells, source, rid, old, new):
    """The snapshot includes rowids because updating an INTEGER PRIMARY KEY changes its rowid."""
    table, column = source.split(".")
    sql = f'UPDATE main."{table}" SET "{column}"=? WHERE rowid=? AND "{column}" IS ?'
    con.execute("SAVEPOINT influence")
    try:
        before = con.total_changes
        cursor = con.execute(sql, (new, rid, old))
        if cursor.rowcount != 1 or con.total_changes != before + 1:
            raise RuntimeError("Expected a single changed row")
        yield
    finally:
        con.execute("ROLLBACK TO influence")
        con.execute("RELEASE influence")
        if _snapshot(con, cells) != cells:
            raise RuntimeError("Fixture restoration failed")


def _difference(before: Counter, after: Counter) -> str:
    if before.total() != after.total():
        return "count"
    return "same" if before != after else "unchanged"


def _measure(con: sqlite3.Connection, catalog: dict) -> dict:
    sources, queries = _prepare(con, catalog)
    cells = _snapshot(con, sources)
    plan = _plan(sources, cells)
    # trace_field includes direct projections and every declared edge, even if unverified.
    paths = {source: set(trace_field(catalog, source)["actions"]) for source in sources}
    reference = {key: Counter(con.execute(sql)) for key, sql in queries.items()}
    rows = []
    for (mode, source), changes in sorted(plan.items()):
        tally = {key: Counter() for key in queries}
        for rid, old, new in changes:
            with _change(con, cells, source, rid, old, new):
                for key, sql in queries.items():
                    outcome = _difference(reference[key], Counter(con.execute(sql)))
                    tally[key][outcome] += 1
        for key, outcomes in sorted(tally.items()):
            if outcomes.total() != len(changes):
                raise RuntimeError("Missing projection comparison")
            rows.append(
                {
                    "mode": mode,
                    "source": source,
                    "action": key,
                    "path": key in paths[source],
                    "trials": len(changes),
                    "count": outcomes["count"],
                    "same": outcomes["same"],
                }
            )
    return {"schema": 1, "synthetic": True, "rows": rows}


def build_influence() -> dict:
    """Return aggregate observations only. No business action is invoked."""
    catalog = build_catalog()
    with demo_database() as con:
        return _measure(con, catalog)
