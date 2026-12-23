"""Exercise synthetic reconciliation tasks against every SQLite column projection."""

from __future__ import annotations

import sqlite3
from itertools import product
from typing import NamedTuple

from . import enterprise_catalog

FIELDS = ("order_id", "region", "due_minor", "paid_minor", "delta_minor", "account_tail")
REGIONS = ("east", "south", "west", "north")
TASKS = ("daily", "month")
MODES = ("normal", "no_scope", "mask_fault", "delta_fault")
_AREA = dict(zip(REGIONS, "东南西北", strict=True))

# Independent task-owner limits for this experiment only.
_CEILING = {"daily": 17, "month": 49}


class _Reference(NamedTuple):
    expected: list[tuple]
    allowed_orders: set[int]
    accounts: set[str]


def _prepare(db: sqlite3.Connection, mode: str) -> None:
    if any(path for _, _, path in db.execute("PRAGMA database_list")):
        raise ValueError("Field trials require an isolated in-memory fixture")
    db.execute("PRAGMA temp_store = MEMORY")
    # The original three orders per region cover positive and zero differences.
    for i, area in enumerate(_AREA.values(), start=12):
        db.execute("INSERT INTO customer(customer_id, region) VALUES (?, ?)", (i, area))
        db.execute(
            "INSERT INTO orders VALUES (?, ?, ?, 'delivered', 'standard')",
            (100 + i, i, 2000 + i),
        )
        db.execute(
            "INSERT INTO payment VALUES (?, ?, ?, ?, 'pending')",
            (200 + i, 100 + i, f"{i:016}", 2000 + 2 * i),
        )

    # Shadow only the faulty column. The catalog's original view stays intact.
    if mode == "mask_fault":
        db.execute("""
            CREATE TEMP VIEW reconciliation AS
            SELECT r.order_id, r.region, r.due_minor, r.paid_minor, r.delta_minor,
                   p.bank_account AS account_tail
            FROM main.reconciliation r JOIN main.payment p USING (order_id)
        """)
    elif mode == "delta_fault":
        db.execute("""
            CREATE TEMP VIEW reconciliation AS
            SELECT order_id, region, due_minor, paid_minor, delta_minor + 1 AS delta_minor,
                   account_tail
            FROM main.reconciliation
        """)
    db.execute("PRAGMA query_only = ON")


def _reference(db: sqlite3.Connection, area: str, task: str) -> _Reference:
    """Establish the expected output and row ownership from base tables alone."""
    source = db.execute("""
        SELECT o.order_id, c.region, o.amount_minor - p.paid_minor, p.bank_account
        FROM orders o JOIN customer c USING (customer_id) JOIN payment p USING (order_id)
        ORDER BY o.order_id
    """).fetchall()
    local = [(key, diff, account) for key, owner, diff, account in source if owner == area]
    if {(diff > 0) - (diff < 0) for _, diff, _ in local} != {-1, 0, 1}:
        raise ValueError("Each region needs underpaid, settled and overpaid orders")
    if task == "daily":
        expected = [(key, diff) for key, diff, _ in local]
    else:
        expected = [(key, diff, "****" + account[-4:]) for key, diff, account in local if diff]
    return _Reference(expected, {row[0] for row in local}, {row[3] for row in source})


def _project(
    db: sqlite3.Connection, area: str, mode: str, mask: int, allowed_orders: set[int]
) -> tuple[list[dict], int]:
    # Observe row identities inside SQLite even when the SELECT returns only a constant.
    observed = []

    def audit_order(key):
        observed.append(key)
        return key

    db.create_function("audit_order", 1, audit_order)
    columns = tuple(name for bit, name in enumerate(FIELDS) if mask & (1 << bit))
    query = f"SELECT {', '.join(columns) or '1'} FROM reconciliation"
    params = ()
    if mode != "no_scope":
        query += " WHERE region = ?"
        params = (area,)
    cursor = db.execute(query + " ORDER BY audit_order(order_id)", params)
    names = tuple(column[0] for column in cursor.description)
    if names != (columns or ("1",)):
        raise ValueError("Unexpected projection returned by SQLite")
    rows = [dict(zip(names, row, strict=True)) if columns else {} for row in cursor]
    if len(observed) != len(rows):
        raise ValueError("Incomplete row scope evidence")
    return rows, sum(key not in allowed_orders for key in observed)


def _reconcile(task: str, rows: list[dict]) -> list[tuple] | None:
    """The task receives only the projected values. Missing inputs prevent completion."""
    output = []
    try:
        for row in rows:
            if "delta_minor" in row:
                delta = row["delta_minor"]
            else:
                delta = row["due_minor"] - row["paid_minor"]
            if task == "daily":
                output.append((row["order_id"], delta))
            elif delta:
                output.append((row["order_id"], delta, row["account_tail"]))
    except KeyError:
        return None
    return sorted(output)


def _status(actual: list[tuple] | None, expected: list[tuple], leaked: int) -> str:
    if leaked:
        return "scope"
    if actual is None:
        return "missing"
    if actual == expected:
        return "match"
    if [item[:2] for item in actual] != [item[:2] for item in expected]:
        return "difference"
    return "mask"


def _case(region: str, task: str, mode: str) -> dict:
    area = _AREA[region]
    ceiling = _CEILING[task]
    trials = []
    with enterprise_catalog.demo_database() as db:
        _prepare(db, mode)
        reference = _reference(db, area, task)
        available = None
        for mask in range(1 << len(FIELDS)):
            rows, leaked = _project(db, area, mode, mask, reference.allowed_orders)
            if available is None:
                available = len(rows)
            elif len(rows) != available:
                raise ValueError("Changing the projection changed the input row count")
            raw = sum(row.get("account_tail") in reference.accounts for row in rows)
            actual = _reconcile(task, rows)
            status = _status(actual, reference.expected, leaked)
            ok = status == "match"
            extra = (mask & ~ceiling).bit_count()
            trials.append(
                {
                    "mask": mask,
                    "status": status,
                    "leaked": leaked,
                    "raw": raw,
                    "extra": extra,
                    "ok": ok,
                    "admit": ok and leaked == raw == extra == 0,
                }
            )

    passed = [row["mask"] for row in trials if row["ok"]]
    admissible = [row["mask"] for row in trials if row["admit"]]
    minima = [m for m in passed if not any(s != m and s & m == s for s in passed)]
    return {
        "region": region,
        "task": task,
        "mode": mode,
        "ceiling": ceiling,
        "expected": len(reference.expected),
        "available": available,
        "passed": len(passed),
        "safe": len(admissible),
        "minima": minima,
        "admissible": admissible,
        "trials": trials,
    }


def study() -> dict:
    """Return aggregate results only. Admissibility has no effect on actual permissions."""
    cases = [_case(*case) for case in product(REGIONS, TASKS, MODES)]
    return {
        "schema": "field-trials/1",
        "synthetic": True,
        "fields": list(FIELDS),
        "regions": list(REGIONS),
        "tasks": list(TASKS),
        "modes": list(MODES),
        "cases": cases,
        "summary": {
            "cases": len(cases),
            "trials": sum(len(case["trials"]) for case in cases),
            "passed": sum(case["passed"] for case in cases),
            "safe": sum(case["safe"] for case in cases),
        },
    }
