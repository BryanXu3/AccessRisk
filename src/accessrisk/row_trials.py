"""Compare month-end inputs at the application boundary on isolated SQLite fixtures."""

import sqlite3
from itertools import product

from . import enterprise_catalog, field_trials

REGIONS = field_trials.REGIONS
MODES = (*field_trials.MODES, "swap")
PATHS = ("after", "before", "source")
_COLUMNS = ("order_id", "delta_minor", "account_tail")
_FILTERS = {"after": "", "before": "delta_minor <> 0", "source": "due_minor <> paid_minor"}

# The outer query must see the transformed difference for both delivery and filtering.
_SWAPPED = """(
    SELECT order_id, region, due_minor, paid_minor,
           CASE delta_minor WHEN 0 THEN 1 WHEN 1 THEN 0 ELSE delta_minor END AS delta_minor,
           account_tail
    FROM reconciliation
) AS swapped"""


def _project(db: sqlite3.Connection, area: str, mode: str, path: str) -> list[dict]:
    source = _SWAPPED if mode == "swap" else "reconciliation"
    query = f"SELECT order_id, delta_minor, account_tail FROM {source}"
    conditions = []
    params = ()
    if mode != "no_scope":
        conditions.append("region = ?")
        params = (area,)
    if _FILTERS[path]:
        conditions.append(_FILTERS[path])
    if conditions:
        query += " WHERE " + " AND ".join(conditions)
    cursor = db.execute(query + " ORDER BY order_id", params)
    names = tuple(column[0] for column in cursor.description)
    if names != _COLUMNS:
        raise ValueError("Unexpected month-end projection")
    return [dict(zip(names, row, strict=True)) for row in cursor]


def _case(region: str, mode: str, path: str) -> dict:
    area = field_trials._AREA[region]
    with enterprise_catalog.demo_database() as db:
        field_trials._prepare(db, "normal" if mode == "swap" else mode)
        # The daily output preserves duplicate settled rows that a set of order IDs would hide.
        local = field_trials._reference(db, area, "daily").expected
        reference = field_trials._reference(db, area, "month")
        targets = {key for key, _, _ in reference.expected}
        if (
            len(local) != 4
            or len(reference.allowed_orders) != len(local)
            or len(targets) != 3
            or len(reference.expected) != len(targets)
        ):
            raise ValueError("Each region requires four orders and three distinct exceptions")
        rows = _project(db, area, mode, path)

    keys = [row["order_id"] for row in rows]
    present = set(keys)
    foreign = sum(key not in reference.allowed_orders for key in keys)
    settled = sum(key in reference.allowed_orders and key not in targets for key in keys)
    missing = len(targets - present)
    raw = sum(row["account_tail"] in reference.accounts for row in rows)

    output = field_trials._reconcile("month", rows)
    if output is None:
        raise ValueError("Missing month-end task inputs")
    matched = output == reference.expected
    unique = len(keys) == len(present)
    return {
        "region": region,
        "mode": mode,
        "path": path,
        "received": len(keys),
        "sent": len(output),
        "foreign": foreign,
        "settled": settled,
        "missing": missing,
        "raw": raw,
        "matched": matched,
        "admit": matched and unique and foreign == settled == missing == raw == 0,
    }


def study() -> dict:
    """Measure rows handed to the task, independently of the database's internal reads."""
    cases = [_case(*case) for case in product(REGIONS, MODES, PATHS)]
    return {
        "schema": "row-trials/1",
        "synthetic": True,
        "regions": list(REGIONS),
        "modes": list(MODES),
        "paths": list(PATHS),
        "cases": cases,
        "summary": {
            "trials": len(cases),
            "matched": sum(case["matched"] for case in cases),
            "admitted": sum(case["admit"] for case in cases),
        },
    }
