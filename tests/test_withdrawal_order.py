"""Ordering changes search width while preserving IDs, policy and exact choice counts."""

import json
import subprocess
import sys

import pytest

from accessrisk.frontier_withdrawal import CompactLimit, solve
from accessrisk.withdrawal_calendar import WithdrawalCalendar
from research.withdrawal_calendar.compact import fixtures as designs
from research.withdrawal_calendar.compact import frontier, oracle
from research.withdrawal_calendar.compact.order import checks, fixtures, run
from research.withdrawal_calendar.fixtures import grant, post


@pytest.fixture(scope="module")
def calendar():
    return WithdrawalCalendar()


def test_default_and_explicit_source_use_the_original_limit_without_retry(calendar):
    review = calendar.prepare(designs.staggered())
    for options in ({}, {"order": "source"}):
        with pytest.raises(CompactLimit) as exc:
            solve(review, "D06", **options)
        assert vars(exc.value) == {"reason": "states", "limit": 8192, "observed": 8193}
    result = solve(review, "D06", order="min_open", max_states=4)
    frontier.check_cycle(result, 32)
    assert result["recommended"]["remove"] == list(range(1, 33))
    assert result["stats"]["group_order"][:4] == [1, 64, 33, 2]
    assert result["stats"]["peak_open"] == 2 and result["stats"]["peak_states"] == 4
    assert result["stats"]["order_checks"] == 64 * 65 // 2
    with pytest.raises(CompactLimit):
        solve(review, "D06", order="min_open", max_states=3)


def test_group_order_follows_coverage_and_original_ids_break_business_ties(calendar):
    row = designs.staggered()
    baseline = solve(calendar.prepare(row), "D06", order="min_open")
    labels = {i: 10_000 - 137 * i for i in range(1, 65)}
    renamed = [g | {"source": labels[g["source"]]} for g in reversed(row["grants"])]
    review = calendar.prepare(row | {"grants": renamed})
    result = solve(review, "D06", iter(labels.values()), order="min_open")
    assert result["feasible_count"] == baseline["feasible_count"]
    assert result["optimal_count"] == 2
    assert result["recommended"]["remove"] == sorted(labels[i] for i in range(33, 65))
    expected_order = [labels[i] for i in baseline["stats"]["group_order"]]
    assert result["stats"] == baseline["stats"] | {"group_order": expected_order}


def test_group_duplicates_fixed_grants_and_empty_pool(calendar):
    row = next(designs.examples())
    review = calendar.prepare(row)
    result = solve(review, "D01", range(31, 0, -1), order="min_open")
    assert result["fixed"] == [32] and result["stats"]["group_order"] == [1]
    assert result["remove_count"] == 31 and result["feasible_count"] == 2**31
    none = solve(review, "D01", [], order="min_open")
    assert none["stats"]["order_checks"] == 0 and none["stats"]["group_order"] == []
    assert none["feasible_count"] == 1 and none["recommended"]["remove"] == []


def test_rotating_desks_preserve_last_day_reconciliation_and_report_prior_loss(calendar):
    row = fixtures.rotating_desks()
    review = calendar.prepare(row)
    for flags in oracle.policies():
        plan = solve(review, "D08", order="min_open", **flags)
        checks.verify(calendar, row, plan)
        assert plan["stats"]["peak_states"] == (4 if flags["preserve_optional"] else 8)
        assert 16 not in plan["recommended"]["remove"]
        assert plan["prior_item_days"] == 4 and plan["prior"][0]["start"] == 13
        assert plan["stats"]["order_checks"] == 54 * 55 // 2
    assert review.simulate("D08", [16])["lost_item_days"] == 6
    strict = solve(review, "D08", preserve_optional=True)
    assert strict["stats"]["peak_states"] == 1024 and "order" not in strict["stats"]


def test_one_shared_interval_can_still_exhaust_the_budget(calendar):
    review = calendar.prepare(fixtures.single_span())
    for order in run.ORDERS:
        with pytest.raises(CompactLimit) as exc:
            solve(review, "D07", order=order)
        assert exc.value.reason == "states" and exc.value.observed == 8193
    smaller = solve(review, "D07", range(2, 16), order="min_open")
    assert smaller["stats"]["peak_states"] == 8192 and smaller["feasible_count"] == 2**14


def test_fewer_open_intervals_is_only_a_proxy_for_state_count(calendar):
    # These groups tie on open intervals. Processing board before admin delays
    # the point where a missing lookup must cause rejection.
    row = {
        "id": "X",
        "status": "active",
        "posts": [post("track", "east", 0, 6)],
        "grants": [
            grant(1, "orders", "east", 0, 6),
            grant(2, "order_admin", "east", 0, 6, "group"),
            grant(3, "board", "east", 0, 6),
        ],
    }
    review = calendar.prepare(row)
    original = solve(review, "X", max_states=2)
    ordered = solve(review, "X", order="min_open")
    assert original["stats"]["peak_states"] == 2 and ordered["stats"]["peak_states"] == 4
    assert ordered["stats"]["group_order"] == [1, 3, 2]
    assert original == ordered | {"stats": original["stats"]}
    with pytest.raises(CompactLimit):
        solve(review, "X", order="min_open", max_states=2)


def test_sparse_relabelings_match_exhaustion_for_every_candidate_pool(calendar):
    totals = checks.sparse(calendar)
    assert totals == {"numberings": 56, "pools": 824, "decisions": 3296, "tied_decisions": 900}
    review = calendar.prepare(designs.staggered(3))
    for order in ("", "auto", "min_open ", False, None, []):
        with pytest.raises(ValueError, match="order"):
            solve(review, "D06", order=order)
    for ids in ([1, 1], [1.0], [True], [0], [7]):
        with pytest.raises(ValueError):
            solve(review, "D06", ids, order="min_open")
    for flags in oracle.policies():
        expected = review.explain("D06", [1, 4, 6], **flags)
        result = solve(review, "D06", iter([6, 4, 1]), order="min_open", **flags)
        oracle.compare(expected, result)


def test_cli_and_snapshot_use_decimal_counts_and_explicit_limits():
    def cli(*args):
        return subprocess.run(
            [sys.executable, "-ISB", run.__file__, "--example", *args],
            text=True,
            cwd=run.ROOT,
            capture_output=True,
            check=False,
        )

    success = cli("D06")
    assert success.returncode == 0
    assert json.loads(success.stdout)["optimal_count"] == "2"
    assert json.loads(cli("D04").stdout)["feasible_count"] == str(2**63)
    failed = cli("D06", "--order", "source")
    assert failed.returncode == 2 and json.loads(failed.stdout) == {
        "status": "limit",
        "reason": "states",
        "limit": 8192,
        "observed": 8193,
    }
    snapshot = json.loads(run.OUTPUT.read_bytes())
    d07 = next(row for row in snapshot["examples"] if row["id"] == "D07")
    assert all(p["choice"] is None for p in d07["plans"])
