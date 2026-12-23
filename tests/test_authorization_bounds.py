from random import Random

import pytest

from accessrisk.authorization_bounds import alignment_bounds, authorization_bounds
from scripts.study_bounds import enumerate_orders

U, G, R, A = "user:u", "group:g", "role:r", "asset:a"
QUERY = {
    "tenant": "t",
    "subject": U,
    "asset": A,
    "event_ms": 100,
    "known_ms": 200,
    "uncertainty_ms": 5,
}
SOURCES = ("membership", "assigned", "permits")


def edge(key, src, dst, time, operation="add", seen=150):
    return {
        "id": key,
        "tenant": "t",
        "source": {"group": "membership", "role": "assigned", "asset": "permits"}[
            dst.split(":")[0]
        ],
        "src": src,
        "dst": dst,
        "event_ms": time,
        "seen_ms": seen,
        "operation": operation,
    }


def watermarks():
    return [
        {"id": source, "tenant": "t", "source": source, "seen_ms": 180, "through_ms": 105}
        for source in SOURCES
    ]


def check(rows, *, coverage=None, shared_clock=True, **changes):
    return authorization_bounds(
        rows,
        watermarks() if coverage is None else coverage,
        shared_clock=shared_clock,
        **(QUERY | changes),
    )


def direct():
    return [edge("grant", U, R, 70), edge("policy", R, A, 80)]


@pytest.mark.parametrize(
    "stamp,band,expected",
    [
        (94, 5, "no_path"),
        (95, 5, "unknown"),
        (100, 5, "unknown"),
        (100, 0, "unknown"),
        (105, 5, "unknown"),
        (106, 5, "allowed"),
    ],
)
def test_inclusive_revoke_boundaries(stamp, band, expected):
    rows = direct() + [edge("revoke", U, R, stamp, "remove")]
    result = check(rows, uncertainty_ms=band)
    assert result["authorization"] == result["exact_iam"] == expected
    assert bool(result["must_path"]) == (expected == "allowed")
    assert bool(result["may_path"]) == (expected != "no_path")
    assert result["may_edges"] == result["must_edges"] + result["uncertain_edges"]


def test_history_reduction_is_order_independent_and_removals_only_affect_their_link():
    conflict = direct() + [edge("tie", U, R, 70, "remove")]
    assert check(conflict)["authorization"] == "unknown"
    cleared = conflict + [edge("old", U, R, 91), edge("same", U, R, 100)]
    assert check(cleared)["authorization"] == "allowed"
    assert check(cleared) == check(list(reversed(cleared)) + cleared)
    rows = conflict + [
        edge("nested", U, G, 60),
        edge("child", G, "group:b", 60),
        edge("parent", "group:b", G, 61),
        edge("role", "group:b", R, 71),
        edge("irrelevant", U, R, 101, "remove"),
    ]
    result = check(rows)
    assert result["authorization"] == "allowed"
    assert len(result["must_path"]) == 5
    assert result["must_path"][0] == "员工" and result["must_path"][-1] == "资产"
    assert result["uncertain_edges"] == 1
    assert check(rows + [edge("unlink", U, G, 90, "remove")])["authorization"] == "unknown"


def test_trusted_catalog_uses_database_clock_and_preserves_final_ties():
    rows = direct() + [edge("late-policy", R, A, 101, "remove")]
    assert check(rows)["authorization"] == "allowed"
    rows.append(edge("policy-revoke", R, A, 100, "remove"))
    assert check(rows)["authorization"] == "no_path"
    rows.append(edge("policy-tie", R, A, 100))
    result = check(rows)
    assert result["exact_iam"] == result["authorization"] == "unknown"
    assert result["slices"][0]["offset_ms"] is None


@pytest.mark.parametrize("source", SOURCES)
def test_missing_stale_conflicting_and_future_watermarks(source):
    marks = watermarks()
    watermark = next(row for row in marks if row["source"] == source)
    newer = watermark | {"id": "revision", "seen_ms": 200, "through_ms": 104}
    for cases in ([row for row in marks if row != watermark], marks + [newer]):
        result = check(direct(), coverage=cases)
        assert result["authorization"] == result["exact_iam"] == "unknown"
        assert result["missing_sources"] == [source]
        assert not result["slices"] and not result["frontier"]
    tie = watermark | {"id": "conflict", "through_ms": 115}
    assert check(direct(), coverage=marks + [tie])["reason"] == "coverage_conflict"
    assert check(direct(), coverage=marks + [newer | {"seen_ms": 201}]) == check(direct())
    future = newer | {"through_ms": 201}
    assert check(direct(), coverage=marks + [future])["reason"] == "invalid_watermark"


def test_no_late_evidence_in_earlier_proof_and_no_cross_tenant_graph():
    rows = direct()
    revocation = edge("revocation", U, R, 90, "remove", seen=200)
    earlier = check(rows, known_ms=199)
    assert earlier == check(rows + [revocation], known_ms=199)
    assert check(rows + [revocation])["authorization"] == "no_path"
    assert check(rows + [revocation | {"tenant": "foreign"}]) == check(rows)
    assert check(rows + [edge("future", U, R, 106, "remove")]) == check(rows)
    assert check(rows + [edge("policy-next", R, A, 101, "remove")]) == check(rows)
    assert check(rows, initial_complete=False)["reason"] == "incomplete_history"
    assert check(rows, catalog_trusted=False)["reason"] == "untrusted_catalog"
    assert "exact_iam" not in check(rows, shared_clock=False)
    with pytest.raises(ValueError, match="ID"):
        check(rows + [revocation | {"id": "grant"}])
    with pytest.raises(ValueError, match="operation"):
        check(rows + [revocation | {"operation": "deny"}])
    with pytest.raises(ValueError, match="clock"):
        check(rows, uncertainty_ms=True)


@pytest.mark.parametrize("mode,expected", [("handoff", "allowed"), ("disjoint", "no_path")])
def test_clock_assumption_changes_the_answer(mode, expected):
    rows = [edge("policy", R, A, 80), edge("role", G, R, 80)]
    if mode == "handoff":
        rows += [edge("old", U, G, 80), edge("new", U, R, 98), edge("quit", U, G, 102, "remove")]
    else:
        rows += [edge("drop", G, R, 98, "remove"), edge("new", U, G, 102)]
    result = check(rows)
    assert result["authorization"] == "unknown"
    assert result["exact_iam"] == expected == enumerate_orders(rows, **QUERY)[0]
    assert enumerate_orders(rows, **QUERY, shared_clock=False)[0] == "unknown"
    assert [entry["offset_ms"] for entry in result["slices"]] == [-2, 2]
    simultaneous = [row | {"event_ms": min(98, row["event_ms"])} for row in rows]
    assert check(simultaneous)["exact_iam"] == "unknown"


def test_random_graphs_with_nested_cycles_match_independent_order_enumeration():
    rng = Random(1729)
    links = [(U, G), (G, "group:b"), ("group:b", G), ("group:b", R), (G, R), (U, R), (R, A)]
    for _ in range(200):
        rows = [
            edge(str(i), *rng.choice(links), rng.randrange(90, 107), rng.choice(("add", "remove")))
            for i in range(rng.randrange(1, 11))
        ]
        query = QUERY | {"uncertainty_ms": rng.randrange(6)}
        proof = check(rows, **query)
        expected, _ = enumerate_orders(rows, **query)
        split, _ = enumerate_orders(rows, **query, shared_clock=False)
        assert proof["exact_iam"] == expected
        assert proof["authorization"] in {"unknown", expected}
        assert proof["authorization"] in {"unknown", split}
        rng.shuffle(rows)
        assert check(rows, **query) == proof


def test_db_gate_overrides_iam_when_denied_unbound_or_observed_late():
    case = {
        "id": "case",
        "subject": U,
        "asset": A,
        "db_role": "reader",
        "request_id": "request",
        "audit_ref": "audit",
        "receipt_ref": "receipt",
        "privilege_ref": "probe",
        "occurred_ms": 100,
        "seen_ms": 140,
        "db_outcome": "read",
        "db_permission": "allowed",
        "details": {"receipt_finished_ms": 101, "privilege_observed_ms": 99},
    }
    iam = {
        "tenant": "t",
        "bindings": {U: [A]},
        "clock_uncertainty_ms": 5,
        "edges": direct(),
        "coverage": watermarks(),
    }
    for change in (
        {"receipt_ref": None},
        {"audit_ref": None},
        {"privilege_ref": None},
        {"db_permission": "unknown"},
        {"details": {"request_binding_status": "unverified"}},
        {"details": {"receipt_finished_ms": 141}},
        {"details": {"privilege_observed_ms": 141}},
        {"details": {"privilege_observed_ms": 102, "receipt_finished_ms": 101}},
        {"details": {"receipt_sqlstate": "42501"}},
    ):
        proof = alignment_bounds(case | change, iam, known_ms=200, shared_clock=True)
        assert proof["authorization"] == "allowed"
        assert proof["bounds"] == proof["exact"] == "alignment_unknown"
        assert proof["reason"] == "database_gap"
    blocked = case | {"db_outcome": "denied", "db_permission": "denied"}
    proof = alignment_bounds(blocked, iam | {"coverage": []}, known_ms=200, shared_clock=True)
    assert proof["bounds"] == proof["exact"] == "blocked_access"
    assert proof["authorization"] == "unknown"
    with pytest.raises(KeyError):
        alignment_bounds(case, iam, known_ms=139)
    with pytest.raises(ValueError, match="scope"):
        alignment_bounds(case | {"asset": "asset:other"}, iam, known_ms=200)
