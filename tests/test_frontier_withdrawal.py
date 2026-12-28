"""Early interval settlement must preserve feasibility, losses and original source counts."""

import json
import subprocess
import sys

import pytest

from accessrisk import compact_withdrawal as compact
from accessrisk.frontier_withdrawal import CompactLimit, solve
from accessrisk.withdrawal_calendar import WithdrawalCalendar
from research.withdrawal_calendar.compact import fixtures, frontier, oracle
from research.withdrawal_calendar.fixtures import grant, post


@pytest.fixture(scope="module")
def calendar():
    return WithdrawalCalendar()


def prepare(calendar, posts, grants):
    return calendar.prepare({"id": "X", "status": "active", "posts": posts, "grants": grants})


def test_independent_days_differ_in_feasibility_even_when_winner_is_unchanged(calendar):
    review = calendar.prepare(next(row for row in fixtures.examples() if row["id"] == "D04"))
    with pytest.raises(CompactLimit):
        compact.solve(review, "D04")
    default = solve(review, "D04", max_states=1)
    strict = solve(review, "D04", max_states=1, preserve_optional=True)
    assert default["recommended"] == strict["recommended"] == review.simulate("D04", [])
    assert default["feasible_count"] == 2**63 and strict["feasible_count"] == 1
    assert default["optimal_count"] == strict["optimal_count"] == 1
    assert default["stats"]["transitions"] == 128
    assert default["stats"]["interval_evaluations"] == 126
    assert strict["stats"]["interval_evaluations"] == 63


def test_tied_prefixes_multiply_and_keep_the_first_full_withdrawal_list(calendar):
    posts = [
        post("summary", "east", 1, 3),
        post("summary", "east", 5, 7),
        post("summary", "north", 7, 8),
    ]
    # Both options for each shift cover the task and expose one different extra day.
    grants = [
        grant(source, "board", "east", start, end)
        for ids, start, end in (
            ((1, 8), 0, 3),
            ((2, 4, 9), 1, 4),
            ((3, 7), 4, 7),
            ((5, 6), 5, 8),
        )
        for source in ids
    ]
    review = prepare(calendar, posts, grants + [grant(99, "board", "north", 7, 8)])
    plan = solve(review, "X", range(9, 0, -1), max_states=2)
    oracle.compare(review.explain("X", range(1, 10)), plan)
    assert plan["feasible_count"] == (2**5 - 1) * (2**4 - 1)
    assert plan["optimal_count"] == 5 * 4
    assert plan["recommended"]["remove"] == [1, 2, 3, 4, 5, 6, 8]
    assert plan["recommended"]["outside_removed_item_days"] == 6


def test_excess_and_optional_costs_outrank_count_across_closed_intervals(calendar):
    review = prepare(
        calendar,
        [post("track", "east", 0, 7)],
        [
            grant(1, "order_admin", "east", 0, 2),
            grant(2, "board", "east", 2, 7),
            grant(3, "board", "west", 2, 7),
            grant(4, "board", "east", 2, 7),
            grant(5, "orders", "east", 0, 7),
        ],
    )
    pool = [1, 2, 3, 4]
    plan = solve(review, "X", pool)
    oracle.compare(review.explain("X", pool), plan)
    assert plan["feasible_count"] == 16 and plan["optimal_count"] == 2
    assert plan["recommended"]["remove"] == [1, 2, 3]
    assert plan["recommended"]["optional_lost_item_days"] == 6
    assert plan["recommended"]["outside_removed_item_days"] == 27
    strict = solve(review, "X", pool, preserve_optional=True)
    assert strict["recommended"]["remove"] == [2, 3]
    assert strict["feasible_count"] == 6 and strict["optimal_count"] == 2


def test_fixed_permissions_can_conflict_with_a_candidate_or_each_other(calendar):
    review = prepare(
        calendar,
        [post("verify", "north", 0, 7)],
        [
            grant(1, "maker", "north", 1, 3),
            grant(2, "checker", "north", 0, 7),
            grant(3, "maker", "west", 5, 7),
            grant(4, "checker", "west", 5, 7),
        ],
    )
    for flags in oracle.policies():
        result = solve(review, "X", [1], **flags)
        oracle.compare(review.explain("X", [1], **flags), result)
    first = solve(review, "X", [1], conflicts_first=True)
    assert first["recommended"]["remove"] == [1]
    assert first["recommended"]["remaining_conflict_region_days"] == 2
    fixed = solve(review, "X", [], conflicts_first=True)
    assert fixed["recommended"]["remaining_conflict_region_days"] == 4
    assert fixed["stats"]["interval_evaluations"] == fixed["stats"]["spans"]
    assert fixed["stats"]["transitions"] == 0


def test_protected_bits_are_checked_once_even_when_other_windows_close_later(calendar):
    grants = [grant(i + 1, "board", "east", i // 2, i // 2 + 1) for i in range(128)]
    review = prepare(calendar, [post("summary", "east", 0, 64)], grants)
    result = solve(review, "X", max_states=1)
    assert result["feasible_count"] == 3**64 and result["optimal_count"] == 2**64
    assert result["recommended"]["remove"] == list(range(1, 129, 2))


def test_staggered_backups_keep_every_day_open_under_the_original_numbering(calendar):
    review = calendar.prepare(fixtures.staggered())
    with pytest.raises(CompactLimit) as exc:
        solve(review, "D06")
    assert vars(exc.value) == {"reason": "states", "limit": 8192, "observed": 8193}
    paired = calendar.prepare(fixtures.staggered(interleaved=True))
    plan = solve(paired, "D06", max_states=4)
    assert plan["feasible_count"] == 23725150497407
    assert plan["optimal_count"] == 2
    assert plan["recommended"]["remove"] == list(range(1, 65, 2))
    with pytest.raises(CompactLimit):
        solve(paired, "D06", max_states=3)


def test_replay_cli_and_failure_contract():
    study = frontier.study()
    assert study == json.loads(frontier.OUTPUT.read_bytes())
    assert study["checks"]["large"]["exact"] == 20
    assert study["checks"]["large"]["limited"] == 4

    def cli(*args):
        return subprocess.run(
            [sys.executable, "-ISB", frontier.__file__, "--example", *args],
            text=True,
            cwd=frontier.ROOT,
            capture_output=True,
            check=False,
        )

    success = cli("D04")
    assert success.returncode == 0
    assert json.loads(success.stdout)["feasible_count"] == str(2**63)
    failed = cli("D06")
    assert failed.returncode == 2
    assert json.loads(failed.stdout) == {
        "status": "limit",
        "reason": "states",
        "limit": 8192,
        "observed": 8193,
    }
