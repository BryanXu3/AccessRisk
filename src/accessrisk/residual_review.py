"""Prepare limited, separately approvable changes for an infeasible grant request.

Only the reconciled ticket inputs feed this analysis. No review label, user
activity, override or assumed source of approval is available to the planner.
The resulting proposals remain open and cannot authorize a live change.
"""

from heapq import heappop, heappush
from itertools import pairwise, product

from .cross_review import (
    CATALOG,
    COMPANY,
    SALES,
    action,
    adjacent,
    conflicts,
    describe,
    ordered,
    sources,
)
from .receipt_review import review_batch
from .term_review import check, names

MODES = ("boards", "sales")
RANK = {"none": 0, "own": 1, "all": 2}


def certificate(model, required, allowed):
    """Relax reachability and existing company access to give the planner every advantage.

    Absence of a solution in this superset is conclusive. Existence would not
    demonstrate that an approved sequence of safe changes exists.
    """
    check(required and required <= allowed <= CATALOG.keys(), "Invalid requirement")
    universe = list(product(SALES, ("none",), COMPANY, range(32)))
    check(all(key in model for key in universe), "Missing role calibration")
    covers = [set(model[s]) for s in universe if required <= model[s]]
    check(all(r <= CATALOG.keys() for r in covers), "Invalid calibration")
    return {
        "catalog_size": len(universe),
        "covering": len(covers),
        "feasible": sum(rights <= allowed and not conflicts(rights) for rights in covers),
        "minimum_excess": min((len(r - allowed) for r in covers), default=None),
        "forced": ordered(set.intersection(*covers) - allowed) if covers else [],
    }


def follow(model, here, mode, preserve):
    before = model[here]
    for nxt in adjacent(here, False):
        if nxt[1:3] != here[1:3]:
            continue
        if nxt[0] != here[0] and (mode != "sales" or RANK[nxt[0]] >= RANK[here[0]]):
            continue
        addition = nxt[3] & ~here[3]
        # A temporary viewer membership may replace an editor to keep an approved view.
        if addition and not (
            (addition == 1 and "A.view" in preserve and here[3] & 4)
            or (addition == 2 and "B.view" in preserve and here[3] & 8)
        ):
            continue
        if preserve <= model[nxt] <= before:
            yield nxt


def route(model, start, mode, allowed):
    """Minimize outstanding duty conflicts and surplus, then avoid unnecessary changes."""
    check(mode in MODES, "Unknown scope")
    preserve = model[start] & allowed
    costs = {start: (0, 0, 0, 0)}
    prev = {start: None}
    queue = [(costs[start], start)]
    best = None
    while queue:
        cost, here = heappop(queue)
        if costs[here] != cost:
            continue
        rights = model[here]
        score = (len(conflicts(rights)), len(rights - allowed), cost, here)
        if best is None or score < best:
            best = score
        for nxt in follow(model, here, mode, preserve):
            proposed = (
                cost[0] + 1,
                cost[1] + int(here[0] != nxt[0]),
                cost[2] + int(nxt[3] > here[3]),
                cost[3] + len(conflicts(model[nxt])),
            )
            if nxt not in costs or proposed < costs[nxt]:
                costs[nxt] = proposed
                prev[nxt] = here
                heappush(queue, (proposed, nxt))
    last = best[-1]
    path = []
    while last is not None:
        path.append(last)
        last = prev[last]
    return list(reversed(path)), len(costs)


def variant(model, start, mode, allowed, hold):
    path, examined = ([start], 0) if hold else route(model, start, mode, allowed)
    steps = []
    for here, nxt in pairwise(path):
        system, change = action(here, nxt)
        check(model[nxt] <= model[here], "Effective access grew")
        steps.append(
            {
                **describe(nxt, model[nxt]),
                "system": system,
                "change": change,
                "removed": ordered(model[here] - model[nxt]),
                "sources": sources(nxt[-1]),
            }
        )
    before = model[start]
    after = model[path[-1]]
    check(before & allowed <= after <= before, "Partial change would touch permitted access")
    check(not steps or after < before, "No net benefit")
    return {
        "status": "review" if steps else "hold",
        "reason": hold or ("limited_reduction" if steps else "no_safe_reduction"),
        "reachable": examined,
        "removed": ordered(before - after),
        "remaining": ordered(after - allowed),
        "requires": sorted({s["system"] for s in steps}),
        "steps": steps,
    }


def triage(cards, model):
    """Return proposals only for blocked, active and non-conflicting requests.

    Hold a subject with unmet work. Never infer that the old job can be removed
    while the replacement job is unavailable. This is an offline second look.
    """
    result = []
    for decision in cards:
        plan = decision["receipts"]
        if plan["status"] != "blocked":
            continue
        must = names(plan["required"], CATALOG)
        allowed = names(plan["allowed"], CATALOG)
        if conflicts(must):
            continue
        start = tuple(decision["before"]["state"])
        check(
            must <= allowed
            and plan["active"]
            and start[1] == "none"
            and model[start] == names(decision["before"]["rights"], CATALOG, allow_empty=True),
            "Invalid basis for a reduction",
        )
        proof = certificate(model, must, allowed)
        missing = must - model[start]
        hold = ""
        if missing:
            hold = "work_gap"
        elif proof["feasible"]:
            hold = "review_path"
        variants = {m: variant(model, start, m, allowed, hold) for m in MODES}
        result.append(
            {
                "id": decision["id"],
                "status": "open",
                "basis": plan["active"],
                "required": ordered(must),
                "allowed": ordered(allowed),
                "gap": ordered(missing),
                "excess": ordered(model[start] - allowed),
                "certificate": proof,
                **variants,
            }
        )
    return result


def review_residuals(rows, expected, model, *, as_of):
    """Derive proposals from a reconciled batch, never from untrusted precomputed plans."""
    return triage(review_batch(rows, expected, model, as_of=as_of), model)
