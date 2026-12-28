"""Boundary cases for explicitly dated employee-local withdrawal plans."""

import json
from copy import deepcopy

import pytest

from accessrisk.joint_withdrawal import Ineligible, WithdrawalCatalog
from accessrisk.withdrawal_calendar import WithdrawalCalendar
from research.withdrawal_calendar import fixtures, oracle, run
from research.withdrawal_calendar.fixtures import grant, post


@pytest.fixture(scope="module")
def calendar():
    return WithdrawalCalendar()


def person(posts, grants):
    return {"id": "C05", "status": "active", "posts": posts, "grants": grants}


def intervals(windows):
    return [(w["start"], w["end"], len(w["items"])) for w in windows]


def test_joint_withdrawal_interrupts_three_fields_twice(calendar):
    row = next(fixtures.examples())
    copy = deepcopy(row)
    review = calendar.prepare(row)
    assert review.sources == (1, 2, 3)
    assert not review.baseline()["prior"]
    for remove in ([], [1], [2]):
        assert not review.simulate("C01", remove)["impact"]
    trial = review.simulate("C01", [2, 1])
    assert trial["remove"] == [1, 2]
    assert trial["lost_item_days"] == 12
    evidence = calendar.dated(trial["impact"])
    assert intervals(evidence) == [(3, 5, 3), (8, 10, 3)]
    assert [(w["from"], w["until_exclusive"]) for w in evidence] == [
        ("2026-12-16", "2026-12-18"),
        ("2026-12-21", "2026-12-23"),
    ]
    assert (
        evidence[0]["atoms"]
        == evidence[1]["atoms"]
        == [
            ("order_summary", "order_summary_board." + column, "east")
            for column in ("gross_minor", "order_count", "region")
        ]
    )
    assert row == copy
    trial["impact"].clear()
    row["grants"].clear()
    assert intervals(review.simulate("C01", [1, 2])["impact"]) == [(3, 5, 3), (8, 10, 3)]


def test_same_day_handoffs_overlap_and_duplicate_windows_preserve_union(calendar):
    row = list(fixtures.examples())[1]
    renewal = row["grants"][2]
    row["grants"] += [renewal, renewal | {"start": 1, "end": 7}]
    row["grants"].reverse()
    review = calendar.prepare(row)
    assert not review.simulate("C02", [1, 2])["impact"]
    assert review.baseline()["outside_item_days"] == 10 * 12
    # Withdrawing the renewed membership cancels its future windows as well.
    result = review.simulate("C02", [1, 2, 3])
    assert intervals(result["impact"]) == [(0, 12, 3)]
    assert intervals(result["outside_removed"]) == [(0, 12, 10)]


def test_future_relief_keeps_original_gaps_out_of_new_loss(calendar):
    row = list(fixtures.examples())[2]
    with pytest.raises(ValueError, match="Future starts"):
        WithdrawalCatalog().prepare(row)
    review = calendar.prepare(row)
    original = review.baseline()
    assert intervals(original["prior"]) == [(8, 10, 3)]
    trial = review.simulate("C03", [1])
    assert intervals(trial["impact"]) == [(6, 8, 3)]
    assert trial["impact"][0]["items"] == original["prior"][0]["items"]
    assert trial["lost_item_days"] == original["prior_item_days"] == 6
    assert intervals(trial["outside_removed"]) == [(0, 6, 3)]


def test_scope_switch_counts_no_lost_requirement_during_away_assignment(calendar):
    example = run.illustrate(calendar, list(fixtures.examples())[3])
    trial = next(t for t in example["trials"] if t["remove"] == [1])
    assert not trial["impact"] and trial["last_end_lost_item_days"] == 12
    assert intervals(trial["outside_removed"]) == [(4, 8, 3)]
    assert intervals(example["prior"]) == [(8, 12, 3)]


def test_future_only_source_and_no_assumed_renewal(calendar):
    p = person([post("summary", "east", 4, 10)], [grant(8, "board", "east", 7, 9)])
    review = calendar.prepare(p)
    assert review.sources == (8,)
    assert intervals(review.baseline()["prior"]) == [(4, 7, 3), (9, 10, 3)]
    assert intervals(review.simulate("C05", [8])["impact"]) == [(7, 9, 3)]


def test_same_field_alternates_between_required_optional_and_outside(calendar):
    row = person(
        [
            post("track", "east", 0, 4),
            post("summary", "east", 0, 2, "relief"),
            post("summary", "east", 6, 8),
            post("track", "east", 8, 10),
        ],
        [grant(1, "board", "east", -3, 30), grant(2, "orders", "east", 0, 10)],
    )
    review = calendar.prepare(row)
    result = review.simulate("C05", [1])
    assert intervals(result["impact"]) == [(0, 2, 3), (6, 8, 3)]
    assert intervals(result["optional_lost"]) == [(2, 4, 3), (8, 10, 3)]
    assert intervals(result["outside_removed"]) == [(4, 6, 3)]
    assert (
        result["lost_item_days"]
        + result["optional_lost_item_days"]
        + result["outside_removed_item_days"]
        == 30
    )


def test_national_task_with_a_partial_local_backup(calendar):
    row = person(
        [post("nation", "south", 0, 5)],
        [
            grant(7, "audit", "all", 0, 5),
            grant(9, "audit", "east", 1, 3),
        ],
    )
    review = calendar.prepare(row)
    trial = review.simulate("C05", [7])
    assert intervals(trial["impact"]) == [(0, 1, 4), (0, 5, 12), (3, 5, 4)]
    assert trial["lost_item_days"] == 4 * (5 * 4 - 2)
    oracle.check_trial(oracle.daily(row), calendar.policy_atoms, [7], trial)


def test_conflicts_are_region_days_and_respect_future_membership(calendar):
    row = person(
        [post("verify", "east", 0, 7)],
        [
            grant(1, "checker", "east", 0, 7),
            grant(2, "maker", "west", 0, 7),
            grant(3, "maker", "east", 2, 4, "group"),
            grant(3, "maker", "east", 6, 7, "group"),
        ],
    )
    review = calendar.prepare(row)
    assert review.baseline()["conflict_region_days"] == 3
    assert review.simulate("C05", [2])["remaining_conflict_region_days"] == 3
    result = review.simulate("C05", [3])
    assert result["remaining_conflict_region_days"] == 0
    assert result["optional_lost_item_days"] == 9
    assert not result["impact"]


def test_unchanged_employee_boundaries_and_log_independence(calendar):
    row = next(fixtures.examples())
    other = row | {"id": "C06"}
    expected = calendar.prepare(other).simulate("C06", [1, 2])
    review = calendar.prepare(row | {"status": "moved", "events": [], "action_idle": "idle"})
    assert review.simulate("C01", [1, 2]) == expected
    with pytest.raises(ValueError, match="Employee mismatch"):
        review.simulate("C06", [1])
    assert calendar.prepare(other).simulate("C06", [1, 2]) == expected


@pytest.mark.parametrize("selection", [[True], [1.0], ["1"], [0], [4], [5], [2, 2]])
def test_unknown_expired_or_out_of_term_sources_are_never_dropped(calendar, selection):
    row = next(fixtures.examples())
    row["grants"] += [grant(4, "board", "east", -2, 0), grant(5, "board", "east", 12, 15)]
    review = calendar.prepare(row)
    assert review.sources == (1, 2, 3)
    with pytest.raises(ValueError):
        review.simulate("C01", selection)


@pytest.mark.parametrize("selection", [None, "", {}, b""])
def test_invalid_empty_requests_are_rejected(calendar, selection):
    review = calendar.prepare(next(fixtures.examples()))
    with pytest.raises(TypeError):
        review.simulate("C01", selection)


@pytest.mark.parametrize("replacement", [{"role": "board"}, {"scope": "west"}, {"via": "direct"}])
def test_source_identity_cannot_change_during_renewal(calendar, replacement):
    row = next(fixtures.examples())
    row["grants"][-1].update(replacement)
    with pytest.raises(ValueError, match="Conflicting"):
        calendar.prepare(row)


@pytest.mark.parametrize(
    ("changes", "reason"),
    [
        ({"status": "left"}, "left"),
        ({"evaluated": False}, "unknown"),
        ({"posts": [post("summary", "east", -10, 0)]}, "no_task"),
        ({"grants": [grant(1, "board", "east", 12, 13)]}, "no_grant"),
    ],
)
def test_ineligible_records(calendar, changes, reason):
    with pytest.raises(Ineligible, match=reason):
        calendar.prepare(next(fixtures.examples()) | changes)


@pytest.mark.parametrize(
    ("key", "changes"),
    [
        ("grants", {"start": True}),
        ("grants", {"source": True}),
        ("grants", {"source": 0}),
        ("grants", {"via": "delete_group"}),
        ("grants", {"role": "legacy"}),
        ("grants", {"role": "absent"}),
        ("grants", {"scope": "home"}),
        ("posts", {"region": "absent"}),
        ("posts", {"start": 0.1}),
        ("posts", {"end": 10**30}),
        ("posts", {"duty": "absent"}),
        ("posts", {"end": 6}),
    ],
)
def test_malformed_or_unknown_future_inputs_stop_the_whole_review(calendar, key, changes):
    row = list(fixtures.examples())[2]
    row["grants"].append(grant(3, "board", "north", 6, 10))
    row[key][-1].update(changes)
    with pytest.raises(ValueError):
        calendar.prepare(row)


@pytest.mark.parametrize("ids", [[-1], [True], [1, 1], [], [160]])
def test_bad_indexes_do_not_resolve_to_unrelated_fields(calendar, ids):
    with pytest.raises(ValueError, match="Invalid evidence"):
        calendar.dated([{"start": 1, "end": 2, "items": ids}])


def test_reference_checks_actual_dates_even_if_aggregate_stays_unchanged(calendar):
    row = next(fixtures.examples())
    result = calendar.prepare(row).simulate("C01", [1, 2])
    result["impact"][0].update(start=2, end=4)
    assert (
        sum((w["end"] - w["start"]) * len(w["items"]) for w in result["impact"])
        == result["lost_item_days"]
    )
    with pytest.raises(ValueError, match="daily replay"):
        oracle.check_trial(oracle.daily(row), calendar.policy_atoms, [1, 2], result)


def test_examples_replay_every_subselection_and_resolve_to_the_saved_study(calendar):
    saved = json.loads(run.OUTPUT.read_bytes())["examples"]
    assert [run.illustrate(calendar, row) for row in fixtures.examples()] == saved
    for example in saved:
        sources = {g["source"] for g in example["grants"]}
        assert len(example["trials"]) == 2 ** len(sources)
    assert run.inspect_example("C01", [])["impact"] == []
    assert run.inspect_example("C03", None)["impact"][0]["from"] == "2026-12-19"


def test_grid_counts_are_independently_checkable_without_the_calendar():
    control = json.loads(run.OUTPUT.read_bytes())["control"]
    groups = [control[key] for key in ("prefix_only", "delayed", "split")]
    assert [group["schedules"] for group in groups] == [150, 1050, 14672]
    assert groups[0]["last_end"]["wrong_windows"] == 0
    assert groups[0]["today"]["missed"] == 30

    # A mask's highest one-bit determines its last end, without any duty/role expansion.
    def fill(mask):
        return (1 << mask.bit_length()) - 1

    losses = [
        (task & selected & ~backup, fill(task) & fill(selected) & ~fill(backup))
        for task in range(1, 32)
        for selected in range(1, 32, 2)
        for backup in range(32)
    ]
    summary = control["all"]
    assert summary["schedules"] == len(losses)
    assert summary["with_new_gaps"] == sum(bool(actual) for actual, _ in losses)
    assert summary["last_end"]["wrong_windows"] == sum(a != b for a, b in losses)
    for name, pairs in [("today", [(a, a & 1) for a, _ in losses]), ("last_end", losses)]:
        missed = [a for a, b in pairs if a and not b]
        assert summary[name]["missed"] == len(missed)
        assert summary[name]["false_alarms"] == sum(bool(b) and not a for a, b in pairs)
        assert summary[name]["missed_case_item_days"] == sum(3 * a.bit_count() for a in missed)


@pytest.mark.parametrize(
    ("masks", "shape", "prior", "lost"),
    [
        (("11111", "11111", "10101"), "split", 0, 6),
        (("00111", "11000", "00000"), "delayed", 9, 0),
        (("11111", "11111", "11000"), "prefix_only", 0, 9),
        (("11111", "11111", "11111"), "prefix_only", 0, 0),
    ],
)
def test_schedule_command_reads_day_zero_on_the_left(masks, shape, prior, lost):
    report = run.inspect_schedule(masks)
    assert report["group"] == shape
    assert report["prior_item_days"] == prior
    assert report["lost_item_days"] == lost
    assert report["remove"] == [1]
    if shape == "split":
        assert [(w["start"], w["end"]) for w in report["impact"]] == [(1, 2), (3, 4)]


@pytest.mark.parametrize(
    "masks",
    [
        ("11111", "10000"),
        ("00000", "11111", "00000"),
        ("11111", "01111", "00000"),
        ("11111", "11111", "7"),
        ("11111", "11111", "0000X"),
    ],
)
def test_schedule_command_rejects_malformed_or_out_of_design_inputs(masks):
    with pytest.raises(ValueError):
        run.inspect_schedule(masks)
