"""Check the term planner against a separate directed graph of non-finance states.

Each distinct active requirement/allowance pair in the fixture is replayed with a
synthetic one-day snapshot at every starting configuration. The reference graph,
capabilities, safety predicates and breadth-first traversal use no planner helpers.
This is a finite model check. It neither samples a service nor approves a change.
"""

import argparse
import json
import sys
from collections import Counter, deque
from datetime import date, timedelta
from itertools import pairwise, product
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
sys.path[:0] = [str(ROOT), str(ROOT / "src")]

from accessrisk.term_review import forecast
from research.term_review.observations import ROSTER, model

OUTPUT = Path(__file__).with_suffix(".json")
SALES = {"none": (), "own": ("self", "pool"), "all": ("self", "pool", "peer")}
BOARDS = {
    "east": {"A.view"},
    "south": {"B.view"},
    "east_edit": {"A.view", "A.edit"},
    "south_edit": {"B.view", "B.edit"},
    "direct": {"B.view"},
}
STATES = list(product(SALES, ["none"], ["A", "AB"], range(32)))


def grants(state):
    return [key for bit, key in enumerate(BOARDS) if state[3] & (1 << bit)]


def permissions(state):
    sales, _, scope, _ = state
    quotes = {f"{region}.{kind}" for region in scope for kind in SALES[sales]}
    return quotes.union(*(BOARDS[name] for name in grants(state)))


RIGHTS = {s: permissions(s) for s in STATES}
CONFLICTS = {
    s: {z for z in "AB" if {z + ".peer", z + ".edit"} <= rights} for s, rights in RIGHTS.items()
}


def atomic(a, b):
    # Compare every pair of states. A direct grant can only be removed.
    if "direct" in grants(b) and "direct" not in grants(a):
        return False
    return (a[0] != b[0]) + (a[2] != b[2]) + (a[3] ^ b[3]).bit_count() == 1


NEIGHBORS = {a: [b for b in STATES if atomic(a, b)] for a in STATES}


def instruction(a, b):
    """Check the human handoff against the single changed field or source."""
    if a[0] != b[0]:
        label = {"none": "无销售组", "own": "个人销售", "all": "全部报价"}[b[0]]
        return "Odoo", "销售组改为" + label
    if a[2] != b[2]:
        return "Odoo", "公司范围改为" + {"A": "华东", "AB": "华东和华南"}[b[2]]
    (source,) = set(grants(a)) ^ set(grants(b))
    if source == "direct":
        return "Grafana", "移除华南个人直授"
    action = "加入" if source in grants(b) else "退出"
    region = "华东" if source.startswith("east") else "华南"
    team = "编辑团队" if source.endswith("_edit") else "查看团队"
    return "Grafana", action + region + team


def profiles(roster):
    """Read the raw tickets day by day and retain one example per distinct pair."""
    tasks = {task["code"]: task for task in roster["tasks"]}
    first = date.fromisoformat(roster["as_of"])
    last = date.fromisoformat(roster["through"])
    examples = {}
    for person in roster["people"]:
        if not person["complete"] or person["confirmed_on"] != roster["as_of"]:
            continue
        if person["odoo"][1] != "none":
            continue
        for offset in range((last - first).days + 1):
            day = (first + timedelta(days=offset)).isoformat()
            active = [
                tasks[t["task"]]
                for t in person["tickets"]
                if t["approved"] and t["start"] <= day < t["end"]
            ]
            if active:
                need = frozenset(k for task in active for k in task["rights"])
                extra = frozenset(k for task in active for k in task["optional"])
                examples.setdefault((need, need | extra), (person, day))
    if not examples:
        raise ValueError("No active duties to check")
    return examples


def reference(need, cap, fixed):
    """Monotonicity makes otherwise reversible source changes into directed edges."""
    edges, penalty, targets = {}, {}, {}
    for a, rights in RIGHTS.items():
        edges[a] = {
            b
            for b in NEIGHBORS[a]
            if (not fixed or a[2] == b[2])
            and (rights - RIGHTS[b]).isdisjoint(need)
            and RIGHTS[b] - rights <= cap
            and not (CONFLICTS[b] - CONFLICTS[a])
        }
        penalty[a] = (1, len(CONFLICTS[a]), len(rights - cap), len(need - rights))
        if need <= rights <= cap and not CONFLICTS[a]:
            sources = len(grants(a)) + bool(SALES[a[0]]) + len(a[2]) - 1
            targets[a] = (len(rights - need), sources)
    return edges, penalty, targets


def add(left, right):
    return tuple(x + y for x, y in zip(left, right, strict=True))


def best(start, edges, penalty, targets):
    """BFS fixes distance. Compare secondary costs across all shortest predecessors."""
    costs = {start: (0, 0, 0, 0)}
    queue = deque([start])
    while queue:
        a = queue.popleft()
        for b in edges[a]:
            cost = add(costs[a], penalty[b])
            if b not in costs:
                costs[b] = cost
                queue.append(b)
            # All nodes at depth d are processed before any node at depth d+1.
            elif cost < costs[b]:
                costs[b] = cost
    return min(((targets[t], costs[t], t) for t in targets.keys() & costs.keys()), default=None)


def trial(roster, calibrated, person, day, need, cap):
    fixed = all(k.endswith((".view", ".edit")) for k in need)
    edges, penalty, targets = reference(need, cap, fixed)
    counts = Counter(plan=0, match=0, blocked=0, steps=0, suffixes=0)
    paths = {}
    for start in STATES:
        worker = dict(person, odoo=list(start[:3]), grafana=grants(start), confirmed_on=day)
        doc = dict(roster, as_of=day, through=day, people=[worker])
        (point,) = forecast(doc, calibrated)["cases"][0]["points"]
        context = f"{person['id']} {day} {start}"
        if set(point["required"]) != need or set(point["allowed"]) != cap:
            raise ValueError(f"Wrong ticket union at {context}")
        stages = [point["before"], *point["steps"]]
        path = [tuple(stage["state"]) for stage in stages]
        paths[start] = path
        if path[0] != start or any(set(s["rights"]) != RIGHTS[tuple(s["state"])] for s in stages):
            raise ValueError(f"Wrong starting state or capabilities at {context}")
        expected = best(start, edges, penalty, targets)
        status = "blocked" if expected is None else "match" if expected[-1] == start else "plan"
        if point["status"] != status or (status == "blocked" and point["steps"]):
            raise ValueError(f"Unexpected decision at {context}")
        counts[status] += 1
        if expected is None:
            continue
        cost = (0, 0, 0, 0)
        for (a, b), step in zip(pairwise(path), point["steps"], strict=True):
            if b not in edges[a] or (fixed and b[2] != start[2]):
                raise ValueError(f"Unsafe transition at {context}: {a} -> {b}")
            if (step["system"], step["change"]) != instruction(a, b):
                raise ValueError(f"Wrong handoff instruction at {context}")
            cost = add(cost, penalty[b])
            counts["steps"] += 1
        if (targets.get(path[-1]), cost, path[-1]) != expected:
            raise ValueError(f"Suboptimal endpoint or path at {context}")
    # Each suffix starts from a fresh, independently computed one-day forecast.
    for path in paths.values():
        for i, stage in enumerate(path[1:], 1):
            if paths[stage] != path[i:]:
                raise ValueError(f"Changed remaining route for {person['id']} {day} at {stage}")
            counts["suffixes"] += 1
    return {
        "example": person["id"],
        "date": day,
        "required": sorted(need),
        "allowed": sorted(cap),
        "company_fixed": fixed,
        **counts,
    }


def run():
    roster = json.loads(ROSTER.read_text(encoding="utf-8"))
    calibrated = model()
    rows = [
        trial(roster, calibrated, person, day, need, cap)
        for (need, cap), (person, day) in profiles(roster).items()
    ]
    return {
        "states_per_profile": len(STATES),
        "profiles": len(rows),
        "evaluations": len(STATES) * len(rows),
        "company_fixed_evaluations": len(STATES) * sum(row["company_fixed"] for row in rows),
        **{
            k: sum(row[k] for row in rows)
            for k in ("plan", "match", "blocked", "steps", "suffixes")
        },
        "results": rows,
    }


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--check", action="store_true")
    args = parser.parse_args()
    result = json.dumps(run(), indent=2) + "\n"
    if args.check and OUTPUT.read_text(encoding="utf-8") != result:
        raise SystemExit("Term route results changed")
    sys.stdout.write(result)
