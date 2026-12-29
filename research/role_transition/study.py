"""Fixed contrasts and small, fully crossed timing experiments for the retail example."""

from __future__ import annotations

from collections import Counter
from itertools import product

from accessrisk.transfer_catalog import digest
from accessrisk.transfer_plan import default_catalog, solve
from research.role_transition.build_web import summarize
from research.role_transition.fixtures import cases, post, request, source
from research.role_transition.oracle import verify


def contrasts():
    return {
        # A myopic choice removes the optional board. It is the sole supplier tomorrow.
        "future": request(
            "P501",
            5,
            [post("D1", "track", "east", 0, 2), post("D2", "summary", "east", 2, 5)],
            [
                source("G1", "orders", "east", "group", "fixed", -30, 2),
                source("G2", "board", "east", "direct", "held", -30, 5),
            ],
            [],
        ),
        # Each day can be solved alone. The held assignment cannot be restored on day three.
        "reopen": request(
            "P502",
            3,
            [
                post("D1", "summary", "east", 0, 1),
                post("D2", "settle", "east", 1, 2),
                post("D3", "summary", "east", 2, 3),
            ],
            [
                source("G1", "board", "east", "direct", "held", -30, 3),
                source("G2", "settle", "east", "group", "fixed", 1, 2),
            ],
            [],
        ),
        # The requested export is available only with an unrelated customer lookup.
        "bundle": request(
            "P503",
            2,
            [post("D1", "outbound", "south", 0, 2)],
            [source("G1", "customer_ops", "south", "group", "candidate", 0, 2)],
            ["G1"],
        ),
        "mapping": request(
            "P504",
            4,
            [post("D1", "summary", "north", 0, 4)],
            [
                source("G1", "legacy", "north", "group", "fixed", -30, 1),
                source("G2", "board", "north", "direct", "candidate", 0, 4),
            ],
            ["G2"],
        ),
    }


def requests():
    return {row["id"]: row["request"] for row in cases()} | contrasts()


def service_grid():
    """Three daily jobs, three board controls, two expiries, and optional replacement."""
    duties = list(product(("track", "summary", "identity"), repeat=3))
    for jobs, mode, end, replace in product(
        duties, ("fixed", "held", "candidate"), (1, 3), (False, True)
    ):
        posts = [post(f"D{i + 1}", job, "east", i, i + 1) for i, job in enumerate(jobs)]
        grants = [
            source("G1", "orders", "east", "group", "held", -10, end),
            source("G2", "board", "east", "direct", mode, 0, 3),
            source("G3", "contacts", "east", "direct", "candidate", 0, 3),
            source("G4", "service", "east", "group", "candidate", 0, 3),
        ]
        if replace:
            grants.append(source("G5", "orders", "east", "direct", "candidate", 1, 3))
        yield request("P601", 3, posts, grants, ["G4"])


def funds_grid():
    """Move the handover, approval region, maker control, expiry, and checker start."""
    for switch, region, mode, end, start in product(
        (1, 2), ("east", "south"), ("fixed", "held"), (1, 2, 3), (0, 1, 2)
    ):
        yield request(
            "P602",
            3,
            [post("D1", "submit", "east", 0, switch), post("D2", "verify", region, switch, 3)],
            [
                source("G1", "maker", "east", "group", mode, -10, end),
                source("G2", "checker", region, "direct", "candidate", start, 3),
            ],
            ["G2"],
        )


def _compact(req, catalog):
    outcome = solve(req, catalog=catalog)
    return {
        "status": outcome["status"],
        "reason": outcome["reason"],
        "methods": {key: method["totals"] for key, method in outcome["methods"].items()},
        "oracle": verify(req, outcome),
        "report_sha256": digest(outcome),
    }


def _grid(records, catalog):
    reasons = Counter()
    counts = Counter()
    checkpoints = []
    for req in records:
        result = _compact(req, catalog)
        reasons[result["reason"]] += 1
        counts.update(result["oracle"])
        methods = result["methods"]
        if "plan" in methods:
            if "greedy" not in methods:
                counts["greedy_dead_end"] += 1
            else:
                a, b = methods["plan"], methods["greedy"]
                if a["optional"] < b["optional"]:
                    counts["less_exposure"] += 1
                elif a["changes"] < b["changes"]:
                    counts["fewer_edits_at_equal_exposure"] += 1
        checkpoints.append(result["report_sha256"])
    return {
        "settings": len(checkpoints),
        "reasons": dict(reasons),
        "comparisons": dict(counts),
        "reports_sha256": digest({"reports": checkpoints}),
    }


def study():
    catalog = default_catalog()
    return {
        "schema": "transition-study/1",
        "catalog_sha256": digest(catalog),
        "summary": summarize([solve(row["request"], catalog=catalog) for row in cases()]),
        "illustrations": {key: _compact(req, catalog) for key, req in requests().items()},
        "service_grid": _grid(service_grid(), catalog),
        "funds_grid": _grid(funds_grid(), catalog),
    }
