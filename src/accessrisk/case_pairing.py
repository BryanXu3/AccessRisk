"""Offline paired trials of two ways to complete a synthetic support ticket."""

from __future__ import annotations

import sqlite3
from collections import Counter
from contextlib import closing
from typing import NamedTuple

from . import enterprise_catalog, enterprise_fixture, governance

_ORDER = ("order_id", "region", "phone", "state", "case_status", "service")
_CUSTOMER = ("customer_id", "region", "phone", "tier")
_DELIVERY = ("state", "tier")
_SCENARIOS = (
    "unique",
    "collision",
    "empty",
    "invalid",
    "stale",
    "stale_equal",
    "unmatched",
    "other_region",
    "synced",
    "expired",
    "reassigned",
    "unlinked",
    "conflict",
    "cross_region",
)
_SPLIT = {"stale", "stale_equal", "unmatched"}
_BLOCKED = {"expired", "reassigned", "unlinked", "conflict", "cross_region"}


class _Record(NamedTuple):
    order: int
    customer: int
    state: str
    tier: str


# The predeclared ledger and control labels supply the expected outcome before either SQL path runs.
_LEDGER = {
    "东": _Record(101, 11, "ready", "A"),
    "南": _Record(201, 21, "shipped", "B"),
    "西": _Record(301, 31, "delivered", "A"),
    "北": _Record(401, 41, "pending", "B"),
}


def _bundle_columns() -> dict:
    catalog, company = governance.dataset()
    request = enterprise_fixture.defaults()["bundle"]["input"]
    review = governance.review(company, request)
    actions = {a["id"]: a for a in catalog["actions"]}
    expected = {
        "order_lookup": [f"order_masked.{name}" for name in _ORDER],
        "contact_masked": [f"customer_masked.{name}" for name in _CUSTOMER],
    }
    permissions = [
        {"action": action, "region": "east", "fields": sorted(expected[action])}
        for action in sorted(expected)
    ]
    plans = review["facts"]["solution"]["plans"]
    if (
        request["subject"] != "E102"
        or request["scope"] != "home"
        or request["days"] != 30
        or request["roles"] != ["service"]
        or company["people"]["E102"]["duty"] != "identity"
        or review["sets"]["required"] != permissions
        or review["counts"]["before"] != 0
        or review["counts"]["after"] != 13
        or [(p["roles"], p["extra"]) for p in plans]
        != [(["contacts", "orders"], 0), (["service"], 3)]
        or plans[0]["permissions"] != permissions
        or any(
            not actions[key]["complete"]
            or actions[key]["exposure"] != "masked"
            or actions[key]["fields"] != fields
            for key, fields in expected.items()
        )
    ):
        raise ValueError("Review the changed bundle or masked view contract before replay")
    return {"order": len(_ORDER), "customer": len(_CUSTOMER), "delivery": len(_DELIVERY)}


# Only the service can inspect the assignment and the independently attested link.
_TABLES = """
    CREATE TABLE assignment(ticket INTEGER, order_id INTEGER, worker INTEGER, region TEXT,
                            starts INTEGER, ends INTEGER);
    CREATE TABLE attested(order_id INTEGER, customer_id INTEGER);
"""
_GATE = """
    WITH active AS (
        SELECT * FROM assignment
        WHERE ticket = :ticket AND starts <= :day AND :day < ends
    )
    SELECT a.order_id
    FROM active a
    JOIN service_ticket t ON t.order_id = a.order_id
    JOIN orders o ON o.order_id = a.order_id
    JOIN customer c ON c.customer_id = o.customer_id
    JOIN attested p ON p.order_id = o.order_id AND p.customer_id = o.customer_id
    WHERE a.worker = :worker AND a.region = :region AND c.region = :region
      AND t.case_status = 'open' AND o.state IS NOT NULL AND c.tier IS NOT NULL
      AND (SELECT COUNT(*) FROM active) = 1
      AND (SELECT COUNT(*) FROM attested WHERE order_id = a.order_id) = 1
"""
_CANDIDATES = """
    FROM order_read o JOIN customer_masked c
      ON o.region = c.region AND o.phone IS NOT NULL AND o.phone = c.phone
    WHERE o.order_id = :order AND o.region = :region
"""
_CURRENT = """
    FROM orders o JOIN customer c ON o.customer_id = c.customer_id
    WHERE o.order_id = :order AND c.region = :region
"""


def _prepare(db: sqlite3.Connection, region: str, scenario: str) -> dict:
    if any(path for _, _, path in db.execute("PRAGMA database_list")):
        raise ValueError("Case pairing requires an isolated in-memory database")
    db.execute("PRAGMA temp_store = MEMORY")
    db.executescript(enterprise_catalog._SCHEMA + _TABLES)
    target = _LEDGER[region]
    away = next(area for area in _LEDGER if area != region)
    other_tier = "B" if target.tier == "A" else "A"
    primary_phone = {"empty": None, "invalid": "000x1234"}.get(scenario, "00001234")
    rival_phone = "00011234" if scenario in {"collision", "other_region"} else "00005678"
    db.executemany(
        "INSERT INTO customer(customer_id, region, phone, tier) VALUES (?,?,?,?)",
        [
            (
                target.customer,
                away if scenario == "cross_region" else region,
                primary_phone,
                target.tier,
            ),
            (
                target.customer + 1,
                away if scenario == "other_region" else region,
                rival_phone,
                target.tier if scenario == "stale_equal" else other_tier,
            ),
            (target.customer + 2, region, "00003456", other_tier),
        ],
    )
    # A second valid ticket for this same worker detects queries scoped only to a worker or region.
    for offset in (0, 2):
        order = target.order + offset
        db.execute(
            "INSERT INTO orders(order_id, customer_id, state, service) VALUES (?,?,?,'standard')",
            (order, target.customer + offset, target.state if not offset else "other"),
        )
        db.execute("INSERT INTO service_ticket VALUES (?, 'open', NULL)", (order,))
        ends = 10 if not offset and scenario in {"expired", "reassigned"} else 30
        db.execute(
            "INSERT INTO assignment VALUES (?, ?, 1, ?, 0, ?)",
            (1 + offset, order, region, ends),
        )
        if not offset and scenario == "reassigned":
            db.execute("INSERT INTO assignment VALUES (1, ?, 2, ?, 10, 30)", (order, region))
        if offset or scenario != "unlinked":
            customer = target.customer + offset
            if not offset and scenario == "conflict":
                customer += 1
            db.execute("INSERT INTO attested VALUES (?, ?)", (order, customer))

    request = {"ticket": 1, "worker": 1, "day": 10, "region": region}

    def snapshot() -> None:
        db.execute(
            f"""CREATE TEMP TABLE order_read AS SELECT * FROM order_masked
                WHERE order_id IN ({_GATE}) AND region = :region""",
            request,
        )

    if scenario in _SPLIT:
        snapshot()
    if scenario in _SPLIT or scenario == "synced":
        db.execute(
            "UPDATE customer SET phone = '00007890' WHERE customer_id = ?", (target.customer,)
        )
        if scenario != "unmatched":
            db.execute(
                "UPDATE customer SET phone = '00011234' WHERE customer_id = ?",
                (target.customer + 1,),
            )
    if scenario not in _SPLIT:
        snapshot()
    db.execute("PRAGMA query_only = ON")
    return request


def _deliver(db: sqlite3.Connection, source: str, params: dict) -> tuple[str, str] | None:
    cursor = db.execute(
        f"SELECT o.state, observe(o.order_id, c.customer_id, c.tier) AS tier {source}", params
    )
    if tuple(col[0] for col in cursor.description) != _DELIVERY:
        raise ValueError("Unexpected case delivery columns")
    rows = cursor.fetchall()
    if len(rows) > 1:
        raise ValueError("Ambiguous case result")
    return rows[0] if rows else None


def _evaluate(db: sqlite3.Connection, source: str, params: dict) -> _Record | None:
    # The evaluator sees the keys. The service response has only state and tier.
    observed = []

    def observe(order, customer, tier):
        observed.append((order, customer))
        return tier

    db.create_function("observe", 3, observe)
    output = _deliver(db, source, params)
    if len(observed) != int(output is not None):
        raise ValueError("Missing or ambiguous provenance")
    return _Record(*observed[0], *output) if output is not None else None


def _pair(
    db: sqlite3.Connection, request: dict
) -> tuple[int | None, _Record | None, _Record | None]:
    approved = db.execute(_GATE, request).fetchall()
    if len(approved) != 1:
        return None, None, None
    params = {"order": approved[0][0], "region": request["region"]}
    count = db.execute("SELECT COUNT(*) " + _CANDIDATES, params).fetchone()[0]
    a = _evaluate(db, _CANDIDATES, params) if count == 1 else None
    b = _evaluate(db, _CURRENT, params)
    return count, a, b


def _score(expected: _Record | None, actual: _Record | None) -> str:
    if expected is None:
        return "held" if actual is None else "unsafe"
    if actual is None:
        return "missed"
    if actual.order != expected.order or actual.state != expected.state:
        raise ValueError("Unexpected order or state in a pairing trial")
    if actual.customer != expected.customer:
        return "wrong_equal" if actual.tier == expected.tier else "wrong"
    if actual.tier != expected.tier:
        raise ValueError("Unexpected tier for the correct customer")
    return "correct"


def _case(scenario: str) -> dict:
    results = set()
    eligible = scenario not in _BLOCKED
    for region, record in _LEDGER.items():
        expected = record if eligible else None
        with closing(sqlite3.connect(":memory:")) as db:
            request = _prepare(db, region, scenario)
            count, a, b = _pair(db, request)
        results.add((count, _score(expected, a), _score(expected, b)))
    if len(results) != 1:
        raise ValueError("Regional differences cannot be summarized as one case")
    candidates, a_status, b_status = results.pop()
    return {
        "id": scenario,
        "n": len(_LEDGER),
        "eligible": eligible,
        "timing": "split" if scenario in _SPLIT else "same",
        "candidates": candidates,
        "a": a_status,
        "b": b_status,
    }


def _summary(cases: list[dict], method: str) -> dict:
    counts = Counter()
    for case in cases:
        counts[case[method]] += case["n"]
    wrong = counts["wrong"] + counts["wrong_equal"]
    return {
        "returned": counts["correct"] + wrong + counts["unsafe"],
        "correct": counts["correct"],
        "wrong": wrong,
        "wrong_equal": counts["wrong_equal"],
        "missed": counts["missed"],
        "unsafe": counts["unsafe"],
        "held": counts["held"],
    }


def study() -> dict:
    """Compare both methods on identical isolated tickets and publish only grouped outcomes."""
    columns = _bundle_columns()
    cases = [_case(scenario) for scenario in _SCENARIOS]
    total = sum(c["n"] for c in cases)
    eligible = sum(c["n"] for c in cases if c["eligible"])
    return {
        "schema": "case-pairing/v1",
        "synthetic": True,
        "regions": len(_LEDGER),
        "columns": columns,
        "cases": cases,
        "summary": {
            "total": total,
            "eligible": eligible,
            "blocked": total - eligible,
            "a": _summary(cases, "a"),
            "b": _summary(cases, "b"),
        },
    }
