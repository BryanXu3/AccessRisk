"""Fast checks of design coverage, decision costs and a directly replayable example."""

import hashlib
import json
from collections import Counter
from itertools import product
from math import comb, factorial, prod

import pytest

from accessrisk.enterprise_catalog import build_catalog
from accessrisk.enterprise_fixture import DUTIES, ROLES
from accessrisk.enterprise_iam import expand_roles
from accessrisk.governance_batch import _inventory
from accessrisk.joint_withdrawal import EmployeeReview, WithdrawalCatalog
from research.withdrawal_transfer import run


def test_grid_has_every_multiset_and_each_distinct_numbering_once():
    actions = {a["id"]: a for a in build_catalog()["actions"]}
    roles = expand_roles(ROLES, actions)
    expected = Counter()
    for duty in run.LOCAL:
        task = DUTIES[duty]
        count = sum(
            role["complete"] and bool(set(task["needs"]) & set(role["effective"]))
            for role in roles.values()
        )
        ends = 1 if task["days"] == 1 else 2
        # Per role, choose no path, one expiry or an unordered pair of expiries.
        frequencies = (1, ends, comb(ends + 1, 2))
        for mult in product(range(3), repeat=count):
            if 2 <= sum(mult) <= 4:
                expected[duty, sum(mult)] += prod(frequencies[i] for i in mult)
    grid = list(run.structures())
    assert len(grid) == len(set(grid)) == 2374
    assert len(run.LOCAL) == 9
    assert Counter((d, len(p)) for d, p in grid) == expected
    for duty, paths in grid:
        assert max(Counter(k for k, _ in paths).values()) <= 2
        row = run.specimen("test", duty, paths)
        orders = [
            tuple((g["role"], g["end"]) for g in item["grants"]) for item, _ in run.numberings(row)
        ]
        size = factorial(len(paths)) // prod(factorial(k) for k in Counter(paths).values())
        assert len(orders) == size and orders == sorted(set(orders))


def test_cost_count_matches_distinct_lookups_in_the_frozen_methods(monkeypatch):
    catalog = WithdrawalCatalog()
    exact_calls = set()
    simulate = EmployeeReview.simulate

    def logged(self, employee, selection):
        exact_calls.add(tuple(selection))
        return simulate(self, employee, selection)

    monkeypatch.setattr(EmployeeReview, "simulate", logged)
    greedy_calls = set()

    class LoggedTable(dict):
        def __getitem__(self, key):
            greedy_calls.add(key)
            return super().__getitem__(key)

    for duty, paths in [
        ("track", [("orders", 30), ("orders", 30)]),
        ("settle", [("checker", 30), ("checker", 30), ("maker", 30)]),
        ("identity", [("orders", 30), ("orders", 15), ("contacts", 30), ("contacts", 15)]),
        ("summary", [("board", 60), ("service", 60), ("order_admin", 30), ("order_admin", 60)]),
    ]:
        record = run.specimen("test", duty, paths)
        row = _inventory([record], run.SEED)["people"][0]
        review = catalog.prepare(row)
        _, trials, plans, gross = run.verify_calendar(record, row, catalog)
        counts = run.check_choices(trials, plans, gross)
        exact_calls.clear()
        review.recommend(record["id"])
        greedy_calls.clear()
        cache = LoggedTable(trials)
        singles = [i for i in review.sources if not cache[i,]["impact"]]
        run.original._greedy(cache, singles, gross)
        assert counts == {"exact": len(exact_calls), "exposure_tie": len(greedy_calls)}


def test_largest_gap_is_unchanged_on_renumbering_and_bad_decisions_are_rejected():
    example = json.loads(run.OUTPUT.read_text())["grid"]["largest_gap"]
    record = run.specimen(
        example["id"], "summary", [("order_admin", 30), ("order_admin", 60), ("service", 60)]
    )
    row = _inventory([record], run.SEED)["people"][0]
    catalog = WithdrawalCatalog()
    _, trials, plans, gross = run.verify_calendar(record, row, catalog)
    assert run._illustration(row, plans) == example
    assert [trials[i,][run.OUTSIDE] for i in (1, 2, 3)] == [0, 180, 240]
    for numbered, mapping in run.numberings(row):
        ordered, choices, weights = run.relabel(catalog, numbered, mapping, trials, gross)
        assert choices["exact"][run.OUTSIDE] == 360
        assert choices["exposure_tie"][run.OUTSIDE] == 240
        for method, other in (("exact", "exposure_tie"), ("exposure_tie", "exact")):
            with pytest.raises(ValueError, match="Incorrect"):
                run.check_choices(ordered, choices | {method: choices[other]}, weights)


def test_ledger_partitions_and_frozen_design():
    data = json.loads(run.OUTPUT.read_text())
    assert data["plan_sha256"] == hashlib.sha256((run.HERE / "PLAN.md").read_bytes()).hexdigest()
    assert tuple(d["seed"] for d in data["controls"]) == (20261214, 20261215, 20261216)
    for item in data["controls"]:
        assert item["cases"] + sum(item["excluded"].values()) == item["people"] == 5000
    grid = data["grid"]
    filters = grid["filters"]
    assert filters["structures"] == (
        grid["all"]["structures"] + filters["baseline_gap"] + filters["insufficient_candidates"]
    )
    for key in ("cases", "structures", "verified_subsets", "excess_gap_item_days"):
        assert grid["all"][key] == grid["full_length"][key] + grid["early_expiry"][key]
        assert grid["unseen"][key] <= grid["all"][key]
    for key in ("all", "unseen", "full_length", "early_expiry"):
        table = grid[key]
        assert sum(table["first_difference"].values()) == table["cases"]
        assert table["excess_gap_item_days"] == (
            table["exact"][run.OUTSIDE] - table["exposure_tie"][run.OUTSIDE]
        )
