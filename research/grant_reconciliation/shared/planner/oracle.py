"""Independent tiny-graph oracle: simple path enumeration and literal binary completion."""

from collections import Counter
from itertools import pairwise, product

from fixtures import graph, item


def paths(data):
    def walk(nodes, actions):
        if nodes[-1] in data["goals"]:
            yield actions, nodes
        for edge in data["edges"]:
            if edge["from"] == nodes[-1] and edge["to"] not in nodes:
                yield from walk(nodes + [edge["to"]], actions + [edge["id"]])

    return sorted(walk([data["start"]], []), key=lambda p: (len(p[0]), p[0]))


def oracle(data, counts):
    required = set(data["required"])
    endpoint = verified = possible = harmful = None
    for actions, nodes in paths(data):
        counts["paths"] += 1
        rows = [data["states"][name] for name in nodes]
        actual = [set(r["readable"]) for r in rows]
        unknown = [(i, key) for i, row in enumerate(rows) for key in row["unknown"]]
        if not rows[-1]["unknown"] and actual[-1] == required:
            if endpoint is None:
                endpoint = actions
            for old, new in pairwise(rows):
                loss = required.intersection(old["readable"], new["unreadable"])
                expansion = set(old["unreadable"]).intersection(new["readable"]) - required
                if (loss or expansion) and harmful is None and len(actions) == len(endpoint):
                    harmful = actions
        for completion in product((False, True), repeat=len(unknown)):
            counts["path_completions"] += 1
            visible = [row.copy() for row in actual]
            for (i, key), present in zip(unknown, completion, strict=True):
                if present:
                    visible[i].add(key)
            if visible[-1] != required:
                continue
            if any(
                (old & required) - new or new - old - required for old, new in pairwise(visible)
            ):
                continue
            if possible is None:
                possible = actions
            if not unknown and verified is None:
                verified = actions
    if harmful == endpoint:
        harmful = None
    if verified is not None and len(verified) == len(possible):
        possible = None
    return verified, endpoint, harmful, possible


def compare(data, result, counts):
    wanted = oracle(data, counts)
    plan, _, _, unsure = wanted
    status = "verified" if plan is not None else "unknown" if unsure is not None else "infeasible"
    if result["status"] != status or result["minimum_proved"] != (
        plan is not None and unsure is None
    ):
        raise ValueError("Oracle disagrees on status or minimum")
    for label, answer in zip(
        ("plan", "endpoint_only", "harmful_tie", "needs_evidence"), wanted, strict=True
    ):
        path = result[label]
        actual = None if path is None else [s["edge"] for s in path["steps"]]
        if actual != answer:
            raise ValueError("Oracle disagrees on " + label)
    counts["graphs"] += 1
    counts[status] += 1
    counts["shorter_may_exist"] += int(plan is not None and unsure is not None)


def assignments(n, scope, edges, required):
    for raw in product(("read", "none", "unknown"), repeat=len(scope) * n):
        visible, unknown = [set() for _ in range(n)], {i: {} for i in range(n)}
        for i in range(n):
            for j, key in enumerate(scope):
                status = raw[i * len(scope) + j]
                if status == "read":
                    visible[i].add(key)
                if status == "unknown":
                    unknown[i][key] = "missing"
        yield graph(scope, required, visible, edges, [n - 1], unknown)


def suite(review):
    x, y = item(1, 1), item(2, 1)
    fixed = [(0, 1), (1, 2), (0, 2), (2, 1), (1, 3), (2, 3), (3, 0)]
    cases = Counter()
    for data in assignments(4, [x, y], fixed, [x]):
        compare(data, review(data), cases)
    topologies = Counter()
    arcs = [(a, b) for a, b in product(range(3), repeat=2) if a != b]
    for bits in product((False, True), repeat=len(arcs)):
        edges = [edge for bit, edge in zip(bits, arcs, strict=True) if bit]
        for required in ([], [x]):
            for data in assignments(3, [x], edges, required):
                compare(data, review(data), topologies)
    detours = Counter()
    fork = [(0, 1), (1, 4), (0, 2), (2, 3), (3, 4), (3, 2), (2, 0), (1, 0)]
    for required in ([], [x]):
        for data in assignments(5, [x], fork, required):
            compare(data, review(data), detours)
    return {
        "four_states": dict(cases),
        "three_states": dict(topologies),
        "detours": dict(detours),
    }
