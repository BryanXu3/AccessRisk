"""Anonymous fixture builder. No database, network, or access to any user data."""

import json
from itertools import pairwise, product
from pathlib import Path

SHARED = Path(__file__).resolve().parent.parent


def item(person, resource, action=1):
    return f"P{person:03d}.A{action:03d}.R{resource:03d}"


def graph(scope, required, readings, edges, goals, unknown=None):
    def state(n):
        return f"S{n:03d}"

    result = {
        "schema": "transition-review/1",
        "scope": sorted(scope),
        "required": sorted(required),
        "start": state(0),
        "goals": sorted(state(goal) for goal in goals),
        "states": {},
        "edges": [
            {"id": f"E{i:03d}", "from": state(src), "to": state(dst)}
            for i, (src, dst) in enumerate(edges, 1)
        ],
    }
    for n, seen in enumerate(readings):
        unsure = (unknown or {}).get(n, {})
        result["states"][state(n)] = {
            "readable": sorted(seen),
            "unreadable": sorted(set(scope) - set(seen) - set(unsure)),
            "unknown": unsure,
        }
    return result


def recorded(one_goal=False):
    live = json.loads((SHARED / "live_results.json").read_bytes())
    model = json.loads((SHARED / "results.json").read_bytes())
    if not live["synthetic"] or not model["synthetic"]:
        raise ValueError("Synthetic fixtures only")
    keys = [f"{r}.{c}" for r, c in product(live["regions"], live["columns"])]
    scope, required = set(), set()
    observed = [set() for _ in live["samples"]]
    duties = zip(model["people_in_order"], model["required"], strict=True)
    for p, (person, needs) in enumerate(duties, 1):
        for r, field in enumerate(keys, 1):
            atom = item(p, r)
            scope.add(atom)
            if field in needs:
                required.add(atom)
        for index, sample in enumerate(live["samples"]):
            statuses = sample["readers"][person]["cells"]
            if len(statuses) != len(keys) or set(statuses) - set("VFD"):
                raise ValueError("Incomplete committed observation")
            observed[index].update(item(p, i) for i, s in enumerate(statuses, 1) if s == "V")
    # The 16 in-transaction probes are only one field per person. Never project
    # them across the other fields or represent a timeout as a denial.
    paths = [row["states"] for row in live["separate"]]
    edges = sorted({pair for path in paths for pair in pairwise(path)})
    goals = {5} if one_goal else {path[-1] for path in paths}
    return graph(scope, required, observed, edges, goals)


def detour(case="detour"):
    # Two people each require two capabilities. Start with one apiece and an
    # old out-of-scope grant. A fast change can cost B a required capability.
    a, b = item(1, 1), item(2, 2)
    c, d = item(1, 3, 2), item(2, 4, 2)
    old, extra = item(1, 5), item(2, 6)
    need = {a, b, c, d}
    readings = [{a, b, old}, {a, c, d, extra}, {a, b, c, old}, need | {old}, need]
    edges = [(0, 1), (1, 4), (0, 2), (2, 3), (3, 4), (3, 2), (2, 0), (1, 0)]
    unsure = {}
    if case in ("shorter_unknown", "unknown"):
        readings[1].remove(extra)
        unsure[1] = {b: "timeout", extra: "missing"}
    if case in ("blocked", "unknown"):
        edges.remove((0, 2))
    return graph(need | {old, extra}, need, readings, edges, [4], unsure)


def contradiction():
    # Each adjacent pair admits a harmless interpretation, but the shared
    # unknown cannot preserve the first observation and explain the later loss.
    x = item(1, 1)
    return graph(
        [x], [x], [[x], [], [], [x]], [(0, 1), (1, 2), (2, 3), (1, 0)], [3], {1: {x: "timeout"}}
    )


def branching(n=11):
    # Deliberately hostile to an exact prefix search. Each branch either
    # resolves one optional read to "no" or leaves it unknown, then rejoins.
    x = item(1, 1)
    others = [item(1, i + 2) for i in range(n)]
    readings = [{x, *others}]
    edges, unsure = [], {}
    for i, bit in enumerate(others):
        source = 3 * i
        left, right, merge = source + 1, source + 2, source + 3
        readings.extend([{x}] * 3)
        edges.extend([(source, left), (source, right), (left, merge), (right, merge)])
        for node in (left, right, merge):
            unsure[node] = {y: "missing" for y in others if node != left or y != bit}
    edges.append((len(readings) - 1, len(readings)))
    readings.append({x})
    return graph({x, *others}, {x}, readings, edges, [len(readings) - 1], unsure)


CASES = {
    "recorded": recorded,
    "one_goal": lambda: recorded(True),
    "detour": detour,
    "shorter_unknown": lambda: detour("shorter_unknown"),
    "unknown": lambda: detour("unknown"),
    "blocked": lambda: detour("blocked"),
    "contradiction": contradiction,
    "branching": branching,
}
