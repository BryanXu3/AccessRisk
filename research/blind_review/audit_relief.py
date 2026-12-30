"""Independent finite-state checks and business accounting for the exploratory follow-up."""

from collections import deque
from itertools import product

from accessrisk.business_panel import compare_reviewers, read_answers
from accessrisk.cross_review import conflicts, ordered
from accessrisk.term_review import check
from research.blind_review.assessment import observed_cards, structure, technical
from research.blind_review.design import (
    HERE,
    digest,
    encoded,
    model,
    strict_json,
)
from research.blind_review.measure import paired
from research.blind_review.panel import original
from research.blind_review.relief import CAPTURES, scenarios, unpack

REPORT = HERE / "post_panel.json"
OPTIONS = ("boards", "sales")


def verify_certificate(record, catalog, reference):
    """Check the unreachability claim against business duties, independently of the plan."""
    lower, upper = set(reference["must"]), set(reference["must"]) | set(reference["may"])
    check(
        set(record["required"]) == lower and set(record["allowed"]) == upper,
        "Reviewers disagree with the post-panel input",
    )
    all_states = {s for s in catalog if s[1] == "none"}
    check(
        all_states == set(product(("none", "own", "all"), ("none",), ("A", "AB"), range(32))),
        "Uncalibrated sales state",
    )
    qualifying = [catalog[s] for s in all_states if lower <= catalog[s]]
    check(
        qualifying and not any(s <= upper and not conflicts(s) for s in qualifying),
        "Expected no conforming role",
    )
    intersection = set(qualifying[0])
    for rights in qualifying:
        intersection.intersection_update(rights)
    expected = {
        "catalog_size": len(all_states),
        "covering": len(qualifying),
        "feasible": 0,
        "minimum_excess": min(len(rights - upper) for rights in qualifying),
        "forced": ordered(intersection - upper),
    }
    check(record["certificate"] == expected, "Incorrect lower bound")


def reachable_states(start, catalog, mode, required, approved):
    """Breadth first, using an explicit transition relation separate from the planner."""
    initial = catalog[start]
    preserve = initial & approved
    if not required <= initial:
        return {start: 0}
    region = {s for s in catalog if s[1:3] == start[1:3] and preserve <= catalog[s] <= initial}

    def move(a, b):
        if not catalog[b] <= catalog[a]:
            return False
        if a[0] != b[0]:
            return (
                mode == "sales"
                and a[3] == b[3]
                and ((a[0], b[0]) in {("all", "own"), ("all", "none"), ("own", "none")})
            )
        diff = a[3] ^ b[3]
        if diff not in (1, 2, 4, 8, 16):
            return False
        if b[3] < a[3]:
            return True
        return (diff == 1 and bool(a[3] & 4) and "A.view" in preserve) or (
            diff == 2 and bool(a[3] & 8) and "B.view" in preserve
        )

    queue = deque([start])
    visited = {start: 0}
    while queue:
        orig = queue.popleft()
        for dest in region:
            if dest not in visited and move(orig, dest):
                visited[dest] = visited[orig] + 1
                queue.append(dest)
    return visited


def audit_path(start, route, catalog, mode, label):
    must = set(label["must"])
    allowed = must | set(label["may"])
    reachable = reachable_states(start, catalog, mode, must, allowed)
    if must <= catalog[start]:
        check(route["reachable"] == len(reachable), "Reduction missed reachable states")
    else:
        check(not route["steps"] and route["reason"] == "work_gap", "Gap not escalated")
    prev = start
    seen = set(catalog[start])
    for step in route["steps"]:
        state = tuple(step["state"])
        now = set(step["rights"])
        check(
            state in reachable and now == catalog[state] and (seen & allowed) <= now <= seen,
            "Unauthorized withdrawal or gain during containment",
        )
        check(
            (state[0] != prev[0]) + (state[3] ^ prev[3]).bit_count() == 1,
            "Expected one membership change",
        )
        check(step["removed"] == ordered(seen - now), "Incorrect per-step difference")
        if state[0] != prev[0]:
            check(mode == "sales" and step["system"] == "Odoo", "Broader change than approved")
        else:
            check(step["system"] == "Grafana", "Incorrect board change")
            if state[3] > prev[3]:
                check(
                    (state[3] - prev[3] == 1 and prev[3] & 4 and "A.view" in allowed)
                    or (state[3] - prev[3] == 2 and prev[3] & 8 and "B.view" in allowed),
                    "Unjustified addition",
                )
        prev, seen = state, now
    score = (len(conflicts(seen)), len(seen - allowed), len(route["steps"]))
    optimum = min(
        (len(conflicts(catalog[s])), len(catalog[s] - allowed), n) for s, n in reachable.items()
    )
    check(score == optimum, "Better restricted endpoint or shorter route exists")
    check(
        route["removed"] == ordered(catalog[start] - seen)
        and route["remaining"] == ordered(seen - allowed)
        and bool(seen - allowed or must - seen),
        "Unexpected closure or incorrect residual",
    )
    return {
        "benefits": int(seen < catalog[start]),
        "changes": len(route["steps"]),
        "removed": len(catalog[start] - seen),
        "remaining": len(seen - allowed),
        "unmet": len(must - seen),
        "lost_required_or_optional": len((catalog[start] & allowed) - seen),
        "cleared_conflicts": len(set(conflicts(catalog[start])) - set(conflicts(seen))),
    }


def verify_relief(rows, cards):
    cases, pending = scenarios(cards)
    captures = [unpack(strict_json(file), cases) for file in CAPTURES]
    for capture in captures:
        structure(capture)
    traces = paired(captures, cases)
    observed_cards(cases, traces)
    catalog = model()
    ids = [r["id"] for r in rows]
    agreed, _ = compare_reviewers(*(read_answers(x, ids) for x in original(rows)))
    expected = {
        c["id"]
        for c in cards
        if agreed.get(c["id"], {}).get("verdict") == "assess"
        and c["receipts"]["status"] == "blocked"
    }
    check({r["id"] for r in pending} == expected, "Exploratory subset changed")
    totals = {mode: {} for mode in OPTIONS}
    for r, case in zip(pending, cases, strict=True):
        uid = r["id"]
        check(case["id"] == uid and r["status"] == "open", "Mismatched residual")
        start = tuple(case["before"]["state"])
        verify_certificate(r, catalog, agreed[uid])
        for mode in OPTIONS:
            stats = audit_path(start, r[mode], catalog, mode, agreed[uid])
            for k, v in stats.items():
                totals[mode][k] = totals[mode].get(k, 0) + v
    return {
        "schema": "accessrisk.post-panel.v1",
        "exploratory": True,
        "cases": len(pending),
        "before": sum(len(r["excess"]) for r in pending),
        "open_after": len(pending),
        "plans_sha256": digest(encoded(pending)),
        "observations": {f.name: digest(f.read_bytes()) for f in CAPTURES},
        "measurements": [technical(c, traces) for c in captures],
        "options": totals,
        "pending": pending,
    }
