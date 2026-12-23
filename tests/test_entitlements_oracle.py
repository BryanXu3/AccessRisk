"""Synthetic leave-one-out checks. No public archive is required by this test module."""

from __future__ import annotations

import csv
from collections import Counter
from io import BytesIO, StringIO
from random import Random

import pytest

from accessrisk.public_entitlements import (
    Assignment,
    _assignments,
    _permute,
    compare,
    decode_row,
)
from scripts.verify_entitlements_oracle import (
    ATTRIBUTES,
    GROUPS,
    METRICS,
    RULES,
    _snapshot,
    dense_grid,
)


def _naive(records, group, minimum, rule):
    """Enumerate every other person and every candidate, without precalculating cohort totals."""
    counts = {name: 0 for name in METRICS}
    universe = set().union(*(record.held for record in records))
    for i, person in enumerate(records):
        if any(not person.attributes[j].strip() for j in group):
            continue
        peers = [
            record
            for k, record in enumerate(records)
            if i != k and all(record.attributes[j] == person.attributes[j] for j in group)
        ]
        if len(peers) < minimum:
            continue
        granted = set()
        for permission in universe:
            support = [permission in peer.held for peer in peers]
            if rule == "all":
                accept = all(support)
            elif rule == "any":
                accept = any(support)
            else:
                accept = support.count(True) > support.count(False)
            if accept:
                granted.add(permission)
        counts["eligible"] += 1
        counts["held"] += len(person.held)
        counts["matched"] += len(person.held & granted)
        counts["added"] += len(granted - person.held)
        counts["omitted"] += len(person.held - granted)
        counts["extra_people"] += bool(granted - person.held)
        counts["miss_people"] += bool(person.held - granted)
        counts["exact"] += person.held == granted
        counts["nonempty"] += bool(person.held)
        counts["exact_nonempty"] += bool(person.held) and person.held == granted
    return counts


def _draw(rng, size):
    universe = rng.sample(range(100_000), rng.randrange(18))
    records = []
    for _ in range(size):
        labels = tuple(rng.choices(("a", "b", "c", " ", ""), (65, 24, 6, 3, 2), k=6))
        probability = rng.choice([0, 0.08, 0.4, 0.7, 1])
        records.append(
            Assignment(labels, frozenset(k for k in universe if rng.random() < probability))
        )
    return records


def test_random_rosters_three_implementations_and_voting_thresholds():
    rng = Random(2161213)
    for i in range(240):
        group = GROUPS[i % len(GROUPS)]
        records = _draw(rng, rng.randrange(26))
        grid = dense_grid(records, group)
        for (minimum, rule), dense in grid.items():
            reference = _naive(records, group, minimum, rule)
            assert dict(dense) == reference
            actual = compare(records, group, minimum, rule)
            assert {k: actual[k] for k in METRICS} == reference


@pytest.mark.parametrize("n", [1, 2, 3, 5, 6, 7, 11, 21])
def test_all_empty_rosters_count_exact_empty_without_nonempty_success(n):
    records = [Assignment(("a",) * 6, frozenset())] * n
    for rule in RULES:
        result = compare(records, (0, 4), 5, rule)
        assert result["eligible"] == result["exact"] == (n if n >= 6 else 0)
        assert result["matched"] == result["nonempty"] == result["exact_nonempty"] == 0


def test_no_self_vote_with_identical_records_even_peer_ties_and_missing_labels():
    a = Assignment(("x", "", "", "", "y", ""), frozenset({3}))
    empty = Assignment(a.attributes, frozenset())
    bad = Assignment(("x", "", "", "", " ", ""), frozenset({3}))
    data = [a, a, empty, bad, bad, bad]
    result = compare(data, (0, 4), 2, "majority")
    assert result["eligible"] == 3
    assert result["added"] == 1 and result["omitted"] == 2
    assert result["matched"] == result["exact"] == 0
    assert compare(data, (0, 4), 3, "any")["eligible"] == 0


def test_department_shuffle_preserves_within_department_multisets_and_person_order():
    data = _draw(Random(197), 80)
    shifted = _permute(data, 103)
    assert shifted == _permute(data, 103)
    assert [r.attributes for r in shifted] == [r.attributes for r in data]
    assert [r.held for r in shifted] != [r.held for r in data]
    assert Counter((r.attributes[0], r.held) for r in data) == Counter(
        (r.attributes[0], r.held) for r in shifted
    )
    for rule in RULES:
        assert compare(data, (0,), 1, rule) == compare(shifted, (0,), 1, rule)


def test_csv_decoder_against_random_indicator_blocks_and_quoted_profiles():
    rng = Random(216)
    for _ in range(500):
        left, right = rng.randrange(128), rng.randrange(1, 128)
        profile = rng.choices(["", "1", "0", "abc,xyz", 'a"b', "   "], k=rng.randrange(1, 16))
        bits = rng.choices([0, 1], weights=[19, 1], k=left + right)
        buffer = StringIO(newline="")
        writer = csv.writer(
            buffer, quoting=csv.QUOTE_ALL, lineterminator=rng.choice(["\n", "\r\n"])
        )
        writer.writerow([*bits[:left], *profile, *bits[left:]])
        attrs, assigned = decode_row(buffer.getvalue().encode("ascii"), left, right, len(profile))
        assert attrs == profile
        assert assigned == {i for i, v in enumerate(bits) if v}


@pytest.mark.parametrize("bad", [b'"2",', b'" ",', b'"1";', b'"1!,', b"0,", b'\x001",'])
def test_bad_indicator_fields_are_rejected_in_either_block(bad):
    for line in (bad + b'"profile","0","0"', b'"0","profile",' + bad + b'"0"'):
        with pytest.raises((ValueError, csv.Error)):
            decode_row(line, 1, 2, 1)


def test_streaming_reference_checks_every_section_and_detects_a_changed_held_set():
    header = ["HOST_1", "PERMGROUP_3", "PERSON_ID", *ATTRIBUTES, "SYSTEM_SUPPORT_2", "PERMGROUP_5"]
    stream = StringIO(newline="")
    csv.writer(stream).writerow(header)
    writer = csv.writer(stream, quoting=csv.QUOTE_ALL)
    writer.writerow([1, 0, "p1", *(["a,b"] * 6), 1, 1])
    writer.writerow([0, 1, "p2", *([""] * 6), 0, 0])
    writer.writerow([0, 0, "p3", *(["z"] * 6), 0, 0])
    raw = stream.getvalue()
    records, _, _, facts = _assignments(BytesIO(raw.encode("ascii")))
    assert [r.held for r in records] == [{3}, {1}, set()]
    result = _snapshot(BytesIO(raw.encode("ascii")), records, facts)
    assert result["binary_cells"] == 12 and result["assigned"] == 4
    assert result["empty_groups"] == 1 and result["group_assignments"] == 2
    records[0] = Assignment(records[0].attributes, frozenset({1}))
    with pytest.raises(ValueError, match="subset mismatch"):
        _snapshot(BytesIO(raw.encode("ascii")), records, facts)


def test_dense_voting_blocks_include_peers_from_other_blocks():
    size = 1024
    data = [Assignment(("a",) * 6, frozenset({i})) for i in range(size)]
    grid = dense_grid(data, (0, 4))
    for rule in RULES:
        stats = grid[5, rule]
        assert stats["matched"] == stats["exact"] == 0
        assert stats["omitted"] == stats["eligible"] == size
        assert stats["added"] == (size * (size - 1) if rule == "any" else 0)
