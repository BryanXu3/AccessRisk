"""Recommendation, counterfactual and evidence boundaries for short synthetic schedules."""

import json
import subprocess
import sys
from collections import Counter

import pytest

from accessrisk.withdrawal_calendar import CalendarReview, WithdrawalCalendar
from research.withdrawal_calendar.fixtures import grant, post
from research.withdrawal_calendar.options import fixtures, reference, run


@pytest.fixture(scope="module")
def calendar():
    return WithdrawalCalendar()


def sample(calendar, key):
    case = next(row for row in fixtures.examples() if row["id"] == key)
    return calendar.prepare(case)


def record(duty, grants, horizon=6):
    return {
        "id": "X",
        "status": "active",
        "posts": [post(duty, "east", 0, horizon)],
        "grants": grants,
    }


def test_fixed_backup_and_same_value_exchange(calendar):
    review = sample(calendar, "C01")
    plan = review.explain("C01", iter([2, 1]))
    assert plan["candidates"] == [1, 2] and plan["fixed"] == [3]
    assert plan["feasible_count"] == 3 and plan["optimal_count"] == 2
    assert plan["recommended"] == review.simulate("C01", [1])
    (kept,) = plan["retained"]
    assert kept["source"] == 2 and kept["reason"] == "ranking"
    assert kept["against"] == [1, 2]
    assert kept["alternative"]["difference"] == "tie" and kept["alternative"]["remove"] == [2]
    proof = kept["evidence"]
    assert proof["kind"] == "required"
    assert (proof["from"], proof["until_exclusive"]) == ("2026-12-16", "2026-12-18")
    assert proof["atoms"] == [
        ["order_summary", "order_summary_board." + field, "east"]
        for field in ("gross_minor", "order_count", "region")
    ]
    proof["atoms"][0].clear()
    assert review.explain("C01", [1, 2])["retained"][0]["evidence"]["atoms"][0]
    assert sample(calendar, "C02").recommend("C02", [1, 2])["remove"] == [1, 2]


def test_required_evidence_excludes_prior_gap_and_respects_region_change(calendar):
    future = sample(calendar, "C03").explain("C03", [1])
    assert future["prior_item_days"] == 6 and future["prior"][0]["start"] == 8
    assert future["recommended"]["remove"] == []
    (kept,) = future["retained"]
    assert kept["reason"] == "required" and kept["alternative"] is None
    assert kept["against"] == [1]
    assert (kept["evidence"]["start"], kept["evidence"]["end"]) == (6, 8)
    assert {atom[2] for atom in kept["evidence"]["atoms"]} == {"north"}
    shifted = sample(calendar, "C04").explain("C04", [1])
    assert shifted["prior_item_days"] == 12
    assert shifted["recommended"]["remove"] == [1]
    assert shifted["recommended"]["lost_item_days"] == 0
    assert shifted["recommended"]["outside_removed_item_days"] == 12


def test_optional_guard_and_multiple_source_exchange(calendar):
    review = sample(calendar, "C05")
    plan = review.explain("C05")
    assert plan["recommended"]["remove"] == [2, 3]
    assert plan["recommended"]["outside_removed_item_days"] == 48
    assert plan["recommended"]["optional_lost_item_days"] == 24
    other = plan["retained"][0]["alternative"]
    assert other["difference"] == "outside" and other["remove"] == [1]
    strict = review.explain("C05", preserve_optional=True)
    assert strict["recommended"]["remove"] == [1] and strict["optimal_count"] == 2
    blocked, backup = strict["retained"]
    assert blocked["reason"] == "protected_optional" and blocked["against"] == [2]
    assert blocked["alternative"] is None and blocked["evidence"]["kind"] == "optional"
    assert (blocked["evidence"]["start"], blocked["evidence"]["end"]) == (0, 4)
    assert backup["reason"] == "ranking" and backup["against"] == [1, 3]
    assert backup["alternative"]["difference"] == "tie" and backup["alternative"]["remove"] == [3]
    assert (backup["evidence"]["start"], backup["evidence"]["end"]) == (4, 6)


def test_prioritising_conflicts_does_not_override_optional_guard(calendar):
    review = sample(calendar, "C06")
    plan = review.explain("C06")
    assert plan["recommended"]["remove"] == []
    assert plan["recommended"]["remaining_conflict_region_days"] == 4
    assert plan["retained"][1]["alternative"]["difference"] == "optional"
    first = review.recommend("C06", conflicts_first=True)
    assert first["remove"] == [2] and first["remaining_conflict_region_days"] == 0
    assert first["optional_lost_item_days"] == 12
    both = review.explain("C06", conflicts_first=True, preserve_optional=True)
    assert both["recommended"] == plan["recommended"]
    assert both["retained"][1]["reason"] == "protected_optional"


def test_additional_optional_loss_starts_after_already_sacrificed_days(calendar):
    grants = [
        grant(1, "order_admin", "east", 0, 2),
        grant(2, "board", "east", 2, 6),
        grant(3, "orders", "east", 0, 6),
    ]
    plan = calendar.prepare(record("track", grants)).explain("X")
    assert plan["recommended"]["remove"] == [1]
    assert plan["recommended"]["optional_lost_item_days"] == 6
    kept = plan["retained"][0]
    assert kept["against"] == [1, 2] and kept["evidence"]["kind"] == "optional"
    assert (kept["evidence"]["start"], kept["evidence"]["end"]) == (2, 6)
    assert kept["alternative"]["remove"] == [1, 2]
    assert kept["alternative"]["optional_lost_item_days"] == 18


@pytest.mark.parametrize(
    ("duty", "roles", "first", "difference"),
    [
        ("summary", ("board", "board", "board"), False, "count"),
        ("settle", ("settle", "maker", "checker"), False, "outside"),
        ("settle", ("settle", "maker", "checker"), True, "conflicts"),
    ],
)
def test_first_differing_business_priority(calendar, duty, roles, first, difference):
    grants = [
        grant(9, roles[0], "east", 0, 6),
        grant(7, roles[1], "east", 0, 4),
        grant(3, roles[2], "east", 2, 6),
    ]
    plan = calendar.prepare(record(duty, grants)).explain("X", conflicts_first=first)
    assert plan["recommended"]["remove"] == [3, 7]
    assert plan["retained"][0]["alternative"]["remove"] == [9]
    assert plan["retained"][0]["alternative"]["difference"] == difference


def test_limit_counts_source_ids_after_individual_constraints(calendar):
    grants = [grant(i, "board", "east", 0, 6) for i in range(1, 13)]
    grants += [grants[0], grant(1, "board", "east", 1, 4), grant(13, "orders", "east", 0, 6)]
    plan = calendar.prepare(record("track", grants)).explain("X")
    assert plan["feasible_count"] == 2**12 and plan["optimal_count"] == 12
    assert plan["recommended"]["remove"] == list(range(1, 12))
    assert plan["retained"][0]["alternative"]["difference"] == "tie"
    assert plan["retained"][1]["reason"] == "required"

    split = [grant(i, "board", "east", i - 1, i) for i in range(1, 14)]
    review = calendar.prepare(record("track", split, horizon=13))
    with pytest.raises(ValueError, match="12 eligible"):
        review.recommend("X")
    protected = review.explain("X", preserve_optional=True)
    assert protected["feasible_count"] == protected["optimal_count"] == 1
    assert all(row["reason"] == "protected_optional" for row in protected["retained"])


def test_required_loss_precedes_optional_loss(calendar):
    review = calendar.prepare(record("track", [grant(4, "order_admin", "east", 0, 6)]))
    (kept,) = review.explain("X", preserve_optional=True)["retained"]
    assert kept["reason"] == kept["evidence"]["kind"] == "required"
    assert kept["alternative"] is None


def test_empty_pool_and_input_boundaries(calendar):
    review = sample(calendar, "C05")
    plan = review.explain("C05", [])
    assert plan["fixed"] == [1, 2, 3] and plan["retained"] == []
    assert plan["feasible_count"] == plan["optimal_count"] == 1
    assert plan["recommended"] == review.simulate("C05", [])
    for ids in ([True], [1.0], [2, 2], [4], [0], [-1], "1", {}, b""):
        with pytest.raises((ValueError, TypeError)):
            review.explain("C05", ids)
    with pytest.raises(ValueError, match="Employee"):
        review.recommend("C06", [1])
    for flags in ({"preserve_optional": 1}, {"conflicts_first": "false"}):
        with pytest.raises(ValueError, match="booleans"):
            review.explain("C05", **flags)


@pytest.mark.parametrize("change", ["date", "alternative", "ties"])
def test_daily_reference_catches_changed_explanation(calendar, monkeypatch, change):
    explain = CalendarReview.explain

    def altered(self, *args, **kwargs):
        result = explain(self, *args, **kwargs)
        if result["candidates"] == [1, 2]:
            row = result["retained"][0]
            if change == "date":
                row["evidence"]["from"] = "2026-12-15"
            elif change == "alternative":
                row["alternative"]["remove"] = [1, 2]
            else:
                result["optimal_count"] = 1
        return result

    monkeypatch.setattr(CalendarReview, "explain", altered)
    with pytest.raises(ValueError, match="Wrong"):
        reference.check_record(calendar, next(fixtures.examples()), Counter())


def cli(*args):
    return subprocess.run(
        [sys.executable, "-ISB", run.__file__, *args],
        check=False,
        capture_output=True,
        text=True,
        cwd=run.ROOT,
    )


def test_cli_explains_or_simulates_the_exact_list(calendar):
    review = sample(calendar, "C05")
    changed = cli("--example", "C05", "--candidates", "3", "1", "--preserve-optional")
    assert json.loads(changed.stdout) == review.explain("C05", [1, 3], preserve_optional=True)
    focus = cli("--example", "C01")
    assert json.loads(focus.stdout) == sample(calendar, "C01").explain("C01", [1, 2])
    for ids in ([], [1, 2]):
        trial = cli("--example", "C05", "--remove", *map(str, ids))
        assert json.loads(trial.stdout) == review.simulate("C05", ids)
    for flags in (
        ("--remove", "--candidates"),
        ("--remove", "1", "--conflicts-first"),
        ("--candidates", "1", "1"),
        ("--remove", "99"),
    ):
        rejected = cli("--example", "C06", *flags)
        assert rejected.returncode == 2 and not rejected.stdout
