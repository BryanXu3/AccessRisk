"""Bounded coverage unions, original source multiplicities and calendar costs."""

import json
import subprocess
import sys
from itertools import repeat

import pytest

from accessrisk.compact_withdrawal import MAX_STATES, CompactLimit, solve
from accessrisk.withdrawal_calendar import WithdrawalCalendar
from research.withdrawal_calendar.compact import fixtures, oracle, run
from research.withdrawal_calendar.fixtures import grant, post


@pytest.fixture(scope="module")
def calendar():
    return WithdrawalCalendar()


def schedule(posts, grants):
    return {"id": "X", "status": "active", "posts": posts, "grants": grants}


def example(calendar, key):
    return calendar.prepare(next(row for row in fixtures.examples() if row["id"] == key))


def test_counts_distinct_sets_even_when_both_counts_exceed_javascript_precision(calendar):
    grants = [grant(i + 1, "board", "east", i // 2, i // 2 + 1) for i in range(128)]
    review = calendar.prepare(schedule([post("summary", "east", 0, 64)], grants))
    with pytest.raises(ValueError, match="12 eligible"):
        review.explain("X")
    plan = solve(review, "X", max_states=1)
    assert plan["stats"]["groups"] == 64 and plan["stats"]["peak_states"] == 1
    assert plan["recommended"]["remove"] == list(range(1, 129, 2))
    assert plan["remove_count"] == 64
    assert plan["feasible_count"] == 3**64 and plan["optimal_count"] == 2**64
    assert run._counts(plan) == {"feasible_count": str(3**64), "optimal_count": str(2**64)}


def test_distinct_final_windows_can_tie_with_different_group_sizes(calendar):
    posts = [post("summary", "east", 1, 3), post("summary", "north", 3, 4)]
    grants = [grant(i, "board", "east", 0, 3) for i in (2, 4)]
    grants += [grant(i, "board", "east", 1, 4) for i in (1, 3, 5)]
    grants.append(grant(99, "board", "north", 3, 4))
    review = calendar.prepare(schedule(posts, grants))
    pool = [5, 2, 1, 3, 4]
    plan = solve(review, "X", iter(pool))
    oracle.compare(review.explain("X", pool), plan)
    assert plan["fixed"] == [99] and plan["stats"]["final_states"] == 3
    assert plan["feasible_count"] == 31 and plan["optimal_count"] == 5
    trial = plan["recommended"]
    assert trial["remove"] == [1, 2, 3, 4] and trial["outside_removed"][0]["start"] == 0
    other = review.simulate("X", [1, 2, 3, 5])
    assert other["outside_removed_item_days"] == trial["outside_removed_item_days"] == 3
    assert other["outside_removed"][0]["start"] == 3


def test_fixed_coverage_can_make_the_whole_pool_redundant(calendar):
    review = example(calendar, "D01")
    plan = solve(review, "D01", range(1, 32))
    assert plan["fixed"] == [32]
    assert plan["feasible_count"] == 2**31 and plan["optimal_count"] == 1
    assert plan["recommended"]["remove"] == list(range(1, 32))
    empty = solve(review, "D01", [])
    assert empty["candidates"] == [] and empty["fixed"] == list(review.sources)
    assert empty["feasible_count"] == empty["optimal_count"] == 1
    assert empty["recommended"] == review.simulate("D01", [])


def test_repeated_rows_do_not_multiply_source_choices_or_erase_prior_gaps(calendar):
    case = next(r for r in fixtures.examples() if r["id"] == "D02")
    expected = solve(calendar.prepare(case), "D02")
    case["grants"] += [case["grants"][0], case["grants"][0] | {"start": 1}]
    case["grants"].reverse()
    actual = solve(calendar.prepare(case), "D02")
    oracle.check_formula(case, calendar, actual)
    assert actual["prior_item_days"] == 6 and actual["prior"][0]["start"] == 12
    assert actual["recommended"]["outside_removed_item_days"] == 12
    assert actual["recommended"]["lost_item_days"] == 0
    # One extra boundary is legitimate even when every choice has identical costs.
    assert actual["stats"]["spans"] == expected["stats"]["spans"] + 1
    assert actual | {"stats": expected["stats"]} == expected


def test_payment_conflict_and_optional_guard(calendar):
    review = example(calendar, "D03")
    base = solve(review, "D03")
    assert base["optimal_count"] == 32**2 and base["remove_count"] == 62
    assert base["recommended"]["remaining_conflict_region_days"] == 4
    first = solve(review, "D03", conflicts_first=True)
    assert first["optimal_count"] == 32 and first["remove_count"] == 63
    assert first["recommended"]["remaining_conflict_region_days"] == 0
    assert first["recommended"]["optional_lost_item_days"] == 12
    guarded = solve(review, "D03", preserve_optional=True, conflicts_first=True)
    assert guarded["recommended"] == base["recommended"]
    assert guarded["feasible_count"] == (2**32 - 1) ** 2


def test_sixty_four_distinct_handoffs_collapse_to_one_terminal_union(calendar):
    review = example(calendar, "D05")
    result = solve(review, "D05", max_states=32)
    assert result["stats"]["groups"] == 64
    assert result["stats"]["peak_states"] == 32 and result["stats"]["final_states"] == 1
    assert result["optimal_count"] == 528
    assert sorted(set(review.sources) - set(result["recommended"]["remove"])) == [32, 64]
    with pytest.raises(CompactLimit) as exc:
        solve(review, "D05", max_states=31)
    assert exc.value.observed == 32


def test_independent_days_exceed_budget_without_returning_a_partial_plan(calendar):
    review = example(calendar, "D04")
    with pytest.raises(CompactLimit) as exc:
        solve(review, "D04")
    assert vars(exc.value) == {"reason": "states", "limit": MAX_STATES, "observed": MAX_STATES + 1}
    strict = solve(review, "D04", preserve_optional=True, max_states=1)
    assert strict["feasible_count"] == 1 and strict["remove_count"] == 0
    assert solve(review, "D04", [2, 3, 4], max_states=8)["feasible_count"] == 8
    with pytest.raises(CompactLimit):
        solve(review, "D04", [2, 3, 4], max_states=7)


def test_input_budgets_cover_fixed_sources_spans_and_unbounded_requests(calendar):
    posts = [post("summary", "east", 0, 65)]
    too_many = schedule(posts, [grant(i, "board", "east", 0, 1) for i in range(1, 130)])
    split = schedule(posts, [grant(1, "board", "east", d, d + 1) for d in range(0, 65, 2)])
    for row, reason, observed in ((too_many, "sources", 129), (split, "spans", 65)):
        with pytest.raises(CompactLimit) as exc:
            solve(calendar.prepare(row), "X", [])
        assert exc.value.reason == reason and exc.value.observed == observed
    with pytest.raises(CompactLimit) as exc:
        solve(example(calendar, "D01"), "D01", repeat(1))
    assert exc.value.reason == "candidates" and exc.value.observed == 129


def test_selector_boundaries_cannot_relax_the_cap_or_policy(calendar):
    review = example(calendar, "D01")
    for limit in (0, -1, 1.5, True, MAX_STATES + 1):
        with pytest.raises(ValueError, match="max_states"):
            solve(review, "D01", max_states=limit)
    for flags in ({"conflicts_first": 1}, {"preserve_optional": "yes"}):
        with pytest.raises(ValueError, match="booleans"):
            solve(review, "D01", **flags)
    for ids in ([1, 1], [1.0], [True], [33], [-1], {}, "", b""):
        with pytest.raises((ValueError, TypeError)):
            solve(review, "D01", ids)
    with pytest.raises(ValueError, match="Employee"):
        solve(review, "D02", [1])


def test_closed_form_oracle_rejects_changed_counts(calendar):
    case = next(fixtures.examples())
    plan = solve(calendar.prepare(case), case["id"])
    for field in ("optimal_count", "feasible_count"):
        with pytest.raises(ValueError, match="Closed-form"):
            oracle.check_formula(case, calendar, plan | {field: plan[field] + 1})


def test_replay_and_cli_preserve_exact_counts_and_fail_explicitly():
    report = run.study()
    assert report == json.loads(run.OUTPUT.read_bytes())
    assert report["checks"]["small"]["decisions"] == 16160
    assert report["checks"]["large"]["beyond_legacy"] == 16
    assert report["checks"]["large"]["limited"] == 2

    def command(*args):
        return subprocess.run(
            [sys.executable, "-ISB", run.__file__, "--example", *args],
            capture_output=True,
            text=True,
            cwd=run.ROOT,
            check=False,
        )

    ok = command("D03", "--conflicts-first")
    assert ok.returncode == 0
    result = json.loads(ok.stdout)
    assert result["feasible_count"] == str((2**32 - 1) * 2**32)
    assert result["optimal_count"] == "32"
    assert json.loads(command("D04", "--candidates").stdout)["remove_count"] == 0
    over = command("D04", "--max-states", "10")
    assert over.returncode == 2
    assert json.loads(over.stdout) == {
        "status": "limit",
        "reason": "states",
        "limit": 10,
        "observed": 11,
    }
