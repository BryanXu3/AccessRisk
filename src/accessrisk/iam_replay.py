"""Replay one or two observed direct IAM relations to a hypothetical common asset."""

from collections import Counter
from itertools import groupby, permutations, product
from typing import NamedTuple

from .authorization_bounds import authorization_bounds

STATES = ("allowed", "no_path", "unknown")
METHODS = ("point", "guard", "bounds", "exact")
GAPS = ("no_permits_watermark", "short_by_1ms", "no_initial_state", "untrusted_catalog")


class Branch(NamedTuple):
    kind: str
    changes: tuple[tuple[int, bool], ...]  # (source second, assignment present)


class Outcome(NamedTuple):
    shared: str
    independent: str
    point: str
    guard: str
    bounds: str
    exact: str


def _verdict(values: set[bool]) -> str:
    if not values:
        raise ValueError("No admissible state")
    if len(values) == 2:
        return "unknown"
    return "allowed" if True in values else "no_path"


def reference(branches: tuple[Branch, ...], left: int, right: int) -> tuple[str, str]:
    """Enumerate concrete histories without building edges or traversing a graph.

    Each direct assignment independently suffices under the fixed catalog. At a tied
    second try all orders, including reads between writes. Carry only complete batches
    to later seconds. The verified deposit has at most two writes per selected second.
    """
    if left > right or len(branches) not in (1, 2):
        raise ValueError("Expected one or two branches and a closed interval")
    if any(not any(t < left for t, _ in branch.changes) for branch in branches):
        raise ValueError("Missing pre-window observation")
    writes = sorted(
        (t, i, present)
        for i, branch in enumerate(branches)
        for t, present in branch.changes
        if t <= right
    )
    # Every initial bit is overwritten strictly before left. Its seed is immaterial.
    worlds = {(False,) * len(branches)}
    cuts = set()
    for t, batch in groupby(writes, key=lambda write: write[0]):
        following = set()
        for order in permutations(tuple(batch)):
            for prior in worlds:
                state = list(prior)
                for _, i, present in order:
                    if t >= left:
                        cuts.add(tuple(state))
                    state[i] = present
                following.add(tuple(state))
        worlds = following
    cuts.update(worlds)
    shared = _verdict({any(state) for state in cuts})
    choices = [set(bits) for bits in zip(*cuts, strict=True)]
    independent = _verdict({any(state) for state in product(*choices)})
    return shared, independent


def _latest(branches: tuple[Branch, ...], at: int) -> str:
    choices = []
    for branch in branches:
        last = max(t for t, _ in branch.changes if t <= at)
        choices.append({present for t, present in branch.changes if t == last})
    return _verdict({any(state) for state in product(*choices)})


def _inputs(branches: tuple[Branch, ...], at: int, delta: int):
    """Translate direct records only. All identifiers and downstream edges are artificial."""
    origin = min(t for branch in branches for t, _ in branch.changes) - 1
    query_ms = (at - origin) * 1000
    end_ms = query_ms + delta * 1000
    edges = []

    def edge(source, src, dst, time=0, present=True):
        edges.append(
            {
                "id": f"e{len(edges)}",
                "tenant": "study",
                "source": source,
                "src": src,
                "dst": dst,
                "operation": "add" if present else "remove",
                "event_ms": time,
                "seen_ms": time,
            }
        )

    for i, branch in enumerate(branches):
        if branch.kind not in ("role", "group"):
            raise ValueError("Out-of-scope direct relation")
        node = f"{branch.kind}:{i}"
        role = f"role:{i}"
        source = "assigned" if branch.kind == "role" else "membership"
        for t, present in branch.changes:
            edge(source, "user:q", node, (t - origin) * 1000, present)
        if branch.kind == "group":
            edge("assigned", node, role)
        edge("permits", role, "asset:q")
    coverage = [
        {
            "id": f"c{i}",
            "tenant": "study",
            "source": source,
            "through_ms": end_ms,
            "seen_ms": end_ms,
        }
        for i, source in enumerate(("membership", "assigned", "permits"))
    ]
    query = {
        "tenant": "study",
        "subject": "user:q",
        "asset": "asset:q",
        "event_ms": query_ms,
        "known_ms": end_ms,
        "uncertainty_ms": delta * 1000,
        "shared_clock": True,
    }
    return edges, coverage, query


def evaluate(
    branches: tuple[Branch, ...], at: int, delta: int, gaps: Counter | None = None
) -> Outcome:
    left, right = at - delta, at + delta
    shared, independent = reference(branches, left, right)
    point = _latest(branches, at)
    near = any(left <= t <= right for branch in branches for t, _ in branch.changes)
    edges, coverage, query = _inputs(branches, at, delta)
    result = authorization_bounds(edges, coverage, **query)
    if not result["covered"]:
        raise ValueError("Constructed complete coverage was rejected")
    if gaps is not None:
        anchor_source = "assigned" if branches[0].kind == "role" else "membership"
        short = [
            row | {"through_ms": row["through_ms"] - 1} if row["source"] == anchor_source else row
            for row in coverage
        ]
        controls = [
            ([row for row in coverage if row["source"] != "permits"], query),
            (short, query),
            (coverage, query | {"initial_complete": False}),
            (coverage, query | {"catalog_trusted": False}),
        ]
        for name, (watermarks, options) in zip(GAPS, controls, strict=True):
            check = authorization_bounds(edges, watermarks, **options)
            gaps[name] += int(
                not check["covered"] and check["authorization"] == check["exact_iam"] == "unknown"
            )
    return Outcome(
        shared,
        independent,
        point,
        "unknown" if near else point,
        result["authorization"],
        result["exact_iam"],
    )


def score(counts: Counter[Outcome]) -> dict:
    """Count claims incompatible with at least one admissible shared-clock history."""
    summary = {"eligible": sum(counts.values()), "independent_mismatches": 0}
    for name in Outcome._fields:
        summary[name] = dict.fromkeys(STATES, 0)
        if name in METHODS:
            summary[name].update(unsafe=0, opposite=0, abstained=0)
    for outcome, n in counts.items():
        if outcome.independent != outcome.bounds:
            summary["independent_mismatches"] += n
        for name, value in outcome._asdict().items():
            row = summary[name]
            row[value] += n
            if name in METHODS and value != outcome.shared:
                if value == "unknown":
                    row["abstained"] += n
                else:
                    row["unsafe"] += n
                    if outcome.shared != "unknown":
                        row["opposite"] += n
    return summary
