import pytest

from accessrisk.temporal_access import TemporalAccess

DAY = 86_400_000


def edge(record_id, source, src, dst, event=1, seen=1, operation="add", tenant="t"):
    return {
        "id": record_id,
        "tenant": tenant,
        "source": source,
        "src": src,
        "dst": dst,
        "operation": operation,
        "event_ms": event,
        "seen_ms": seen,
    }


def access(record_id="target", event=100, seen=None, **changes):
    return {
        "id": record_id,
        "tenant": "t",
        "subject": "user:a",
        "asset": "asset:data",
        "event_ms": event,
        "seen_ms": event if seen is None else seen,
        "outcome": "read",
        "sensitive": True,
        **changes,
    }


def coverage(through=100, seen=100):
    return [
        {"id": source, "tenant": "t", "source": source, "through_ms": through, "seen_ms": seen}
        for source in ("membership", "assigned", "permits")
    ]


def grant():
    return [
        edge("member", "membership", "user:a", "group:team"),
        edge("assigned-team", "assigned", "group:team", "role:r"),
        edge("permit", "permits", "role:r", "asset:data"),
    ]


def test_late_revoke_changes_replay_without_applied_future_grant():
    revoked = {**grant()[-1], "id": "revoke", "operation": "remove", "event_ms": 99, "seen_ms": 120}
    future = {**grant()[-1], "id": "future", "event_ms": 101, "seen_ms": 101}
    timeline = TemporalAccess([*grant(), revoked, future], [access()], coverage())
    before = timeline.evaluate("target", 110)
    assert before["authorization"] == "allowed"
    assert before["path"] == grant()
    assert before["withdrawn_edges"] == []
    assert (before["classification"], before["priority"]) == ("insufficient_history", 20)
    after = timeline.evaluate("target", 120)
    assert after["authorization"] == "no_path"
    assert after["path"] == []
    assert after["withdrawn_edges"] == [revoked]
    assert (after["classification"], after["priority"]) == ("unexplained_access", 100)


def test_complete_coverage_is_required_even_with_visible_path():
    timeline = TemporalAccess(grant(), [access()], coverage()[:-1])
    result = timeline.evaluate("target", 100)
    assert result["authorization"] == "unknown"
    assert result["missing_sources"] == ["permits"]
    assert result["coverage_refs"]["permits"] == []
    assert (result["classification"], result["priority"]) == ("coverage_gap", 60)


def test_latest_visible_coverage_and_equal_seen_conflict():
    original = coverage()
    stale = {**original[0], "id": "stale", "through_ms": 99, "seen_ms": 110}
    conflict = {**original[0], "id": "contrary", "seen_ms": 110}
    timeline = TemporalAccess(grant(), [access()], [*original, stale, conflict])
    before = timeline.evaluate("target", 109)
    assert before["authorization"] == "allowed"
    assert before["coverage_refs"]["membership"] == [original[0]]
    result = timeline.evaluate("target", 110)
    assert result["authorization"] == "unknown"
    assert result["missing_sources"] == ["membership"]
    assert result["conflict_refs"] == ["contrary", "stale"]
    assert result["coverage_refs"]["membership"] == [conflict, stale]


def test_equal_event_conflict_and_separate_proven_path():
    revoke = {**grant()[-1], "id": "revoke", "operation": "remove", "seen_ms": 100}
    edges = [*grant(), revoke]
    result = TemporalAccess(edges, [access()], coverage()).evaluate("target", 100)
    assert result["authorization"] == "unknown"
    assert result["conflict_refs"] == ["permit", "revoke"]
    alternate = [
        edge("alternate-role", "assigned", "user:a", "role:alternate"),
        edge("alternate-permit", "permits", "role:alternate", "asset:data"),
    ]
    result = TemporalAccess([*reversed(edges), *alternate], [access()], coverage()).evaluate(
        "target", 100
    )
    assert result["authorization"] == "allowed"
    assert result["path"] == alternate


def test_tenant_and_role_isolation_and_cycle_guard():
    edges = [
        *grant()[:-1],
        edge("cycle-a", "membership", "group:team", "group:cycle"),
        edge("cycle-b", "membership", "group:cycle", "group:team"),
        edge("other-role", "permits", "role:unassigned", "asset:data"),
        edge("other-tenant", "permits", "role:r", "asset:data", tenant="other"),
    ]
    result = TemporalAccess(edges, [access()], coverage()).evaluate("target", 100)
    assert result["authorization"] == "no_path"


def test_baseline_counts_visible_successful_prior_reads_in_window():
    now = 8 * DAY
    records = [
        access(event=now),
        access("boundary", event=DAY, asset="asset:other"),
        access("prior-2", event=now - 3, asset="asset:other"),
        access("prior-3", event=now - 2, asset="asset:other"),
        access("late-pair", event=now - 1, seen=now + 1),
        access("at-event", event=now),
        access("future", event=now + 1, seen=now),
        access("denied", event=now - 1, outcome="denied"),
        access("outside", event=DAY - 1),
        access("different-tenant", event=now - 1, tenant="other"),
    ]
    timeline = TemporalAccess(grant(), records, coverage(through=now, seen=now))
    first = timeline.evaluate("target", now)
    assert first["baseline"] == {"subject_reads": 3, "pair_reads": 0, "window_days": 7}
    assert first["baseline_refs"] == ["prior-3", "prior-2", "boundary"]
    assert (first["behavior"], first["classification"], first["priority"]) == (
        "novel",
        "novel_authorized",
        40,
    )
    second = timeline.evaluate("target", now + 1)
    assert second["baseline"] == {"subject_reads": 4, "pair_reads": 1, "window_days": 7}
    assert second["baseline_refs"] == ["late-pair", "prior-3", "prior-2", "boundary"]
    assert (second["behavior"], second["classification"], second["priority"]) == (
        "familiar",
        "expected",
        0,
    )


def test_denied_and_out_of_scope_classifications_take_precedence():
    records = [access("denied", outcome="denied"), access("ordinary", sensitive=False)]
    timeline = TemporalAccess([], records, [])
    assert timeline.evaluate("denied", 100)["classification"] == "blocked"
    assert timeline.evaluate("ordinary", 100)["classification"] == "out_of_scope"
    with pytest.raises(KeyError):
        timeline.evaluate("denied", 99)


def test_exact_replays_deduplicate_and_evidence_is_not_mutable_through_result():
    events = grant()
    prior = access("prior", event=99)
    timeline = TemporalAccess(events * 2, [access(), prior, prior], coverage() * 2)
    result = timeline.evaluate("target", 100)
    assert result["baseline"]["subject_reads"] == 1
    result["path"][0]["src"] = "user:other"
    events[0]["src"] = "user:other"
    assert timeline.evaluate("target", 100)["path"][0]["src"] == "user:a"


@pytest.mark.parametrize(
    "record",
    [
        access(event=True),
        access(subject="group:a"),
        access(outcome="assumed"),
        access(extra="unexpected"),
        access(sensitive=1),
    ],
)
def test_invalid_access_wire_shapes_fail(record):
    with pytest.raises(ValueError, match="invalid access"):
        TemporalAccess([], [record], [])


def test_ambiguous_identity_and_invalid_edge_endpoints_fail():
    with pytest.raises(ValueError, match="conflicting duplicate"):
        TemporalAccess([], [access(), access(outcome="denied")], [])
    with pytest.raises(ValueError, match="invalid edge endpoints"):
        TemporalAccess([edge("invalid", "permits", "user:a", "asset:data")], [], [])
