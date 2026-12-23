from collections import deque
from random import Random

import pytest

from accessrisk.clock_scope import clock_candidates

SUBJECT = "user:a"
ASSET = "asset:data"
EVENT = 100
KNOWN = 200
BAND = 5


def edge(id_, source, src, dst, *, event=100, seen=200, operation="add", tenant="t"):
    return {
        "id": id_,
        "source": source,
        "src": src,
        "dst": dst,
        "event_ms": event,
        "seen_ms": seen,
        "operation": operation,
        "tenant": tenant,
    }


def candidates(edges, *, known=KNOWN, band=BAND):
    return clock_candidates(
        edges,
        tenant="t",
        subject=SUBJECT,
        asset=ASSET,
        event_ms=EVENT,
        known_ms=known,
        uncertainty_ms=band,
    )


def test_nested_groups_conflicting_updates_and_directional_cycles():
    rows = [
        edge("revoke", "membership", "group:outer", "group:inner", operation="remove"),
        edge("add", "membership", "group:outer", "group:inner"),
        edge("entry", "membership", SUBJECT, "group:outer", event=80),
        edge("role", "assigned", "group:inner", "role:r", event=80),
        edge("permit", "permits", "role:r", ASSET),
        edge("detour", "membership", "group:inner", "group:loop"),
        edge("return", "membership", "group:loop", "group:inner"),
        edge("dead_end", "membership", "group:inner", "group:isolated"),
        edge("unreachable_src", "membership", "group:stranger", "group:inner"),
        edge("other_user", "assigned", "user:b", "role:r"),
        edge("other_role", "assigned", "group:inner", "role:other"),
        edge("other_asset", "permits", "role:other", "asset:other"),
    ]
    expected = (
        frozenset(
            {
                "revoke",
                "add",
                "detour",
                "return",
                "dead_end",
                "unreachable_src",
                "other_user",
                "other_role",
            }
        ),
        frozenset({"revoke", "add", "detour", "return"}),
    )
    assert candidates(rows) == expected
    assert candidates(list(reversed(rows))) == expected


def test_clock_band_includes_endpoints_and_cutoff_but_excludes_foreign_tenant():
    rows = [
        edge("lower", "assigned", SUBJECT, "role:r", event=95),
        edge("upper", "assigned", SUBJECT, "role:r", event=105),
        edge("too_early", "assigned", SUBJECT, "role:r", event=94),
        edge("too_late", "assigned", SUBJECT, "role:r", event=106),
        edge("not_visible", "assigned", SUBJECT, "role:r", seen=201),
        edge("foreign", "assigned", SUBJECT, "role:r", tenant="other"),
        edge("permit", "permits", "role:r", ASSET, event=105, seen=200, operation="remove"),
    ]
    expected = frozenset({"lower", "upper"})
    assert candidates(rows) == (expected, expected)
    assert candidates(rows, known=199) == (frozenset(), frozenset())
    assert candidates(rows, band=0) == (frozenset(), frozenset())

    exact = edge("exact", "assigned", SUBJECT, "role:r")
    zero_band_permit = edge("at_query", "permits", "role:r", ASSET)
    assert candidates([exact, zero_band_permit], band=0) == (frozenset({"exact"}),) * 2


@pytest.mark.parametrize(
    "permit_change",
    [{"tenant": "other"}, {"seen": 201}, {"event": 106}],
)
def test_only_eligible_edges_can_make_a_nearby_mutation_relevant(permit_change):
    rows = [
        edge("role", "assigned", SUBJECT, "role:r"),
        edge("permit", "permits", "role:r", ASSET, **permit_change),
    ]
    assert candidates(rows) == (frozenset({"role"}), frozenset())


def test_no_edges_returns_empty_frozen_sets():
    result = candidates([])
    assert type(result) is tuple
    assert all(type(ids) is frozenset for ids in result)
    assert result == (frozenset(), frozenset())


def walk_uses_edge(graph, required):
    """Explore walks with a flag for whether the required event was traversed."""
    pending = deque([(SUBJECT, False)])
    visited = set(pending)
    while pending:
        node, used = pending.popleft()
        if node == ASSET and used:
            return True
        for row in graph:
            if row["src"] != node:
                continue
            state = (row["dst"], used or row["id"] == required)
            if state not in visited:
                visited.add(state)
                pending.append(state)
    return False


def compare_with_walk_oracle(rows, *, known, band):
    graph = [
        row
        for row in rows
        if row["tenant"] == "t" and row["seen_ms"] <= known and row["event_ms"] <= EVENT + band
    ]
    nearby = frozenset(
        row["id"] for row in graph if row["source"] != "permits" and row["event_ms"] >= EVENT - band
    )
    relevant = frozenset(event_id for event_id in nearby if walk_uses_edge(graph, event_id))
    assert candidates(rows, known=known, band=band) == (nearby, relevant)


def test_seeded_small_graphs_match_walk_oracle():
    rng = Random(20261213)
    users = (SUBJECT, "user:b")
    groups = ("group:1", "group:2", "group:3")
    roles = ("role:1", "role:2")
    assets = (ASSET, "asset:other")
    edge_types = (
        ("membership", users + groups, groups),
        ("assigned", users + groups, roles),
        ("permits", roles, assets),
    )

    for _ in range(120):
        rows = []
        for index in range(rng.randrange(1, 36)):
            source, starts, ends = rng.choice(edge_types)
            rows.append(
                edge(
                    str(index),
                    source,
                    rng.choice(starts),
                    rng.choice(ends),
                    event=rng.choice((70, 94, 95, 99, 100, 101, 105, 106)),
                    seen=rng.choice((198, 199, 200, 201)),
                    operation=rng.choice(("add", "remove")),
                    tenant=rng.choice(("t", "t", "t", "other")),
                )
            )
        rng.shuffle(rows)
        compare_with_walk_oracle(
            rows, known=rng.choice((199, 200, 201)), band=rng.choice((0, 1, 5))
        )
