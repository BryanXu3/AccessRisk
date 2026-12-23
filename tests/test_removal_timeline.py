"""Separate gaps that already exist from those introduced by removing a grant."""

from itertools import combinations, product

import pytest

from accessrisk.enterprise_catalog import build_catalog
from accessrisk.enterprise_fixture import PEOPLE, PERMITTED_FIELDS, grant
from accessrisk.enterprise_iam import directory
from accessrisk.governance import review


@pytest.fixture(scope="module")
def catalog():
    return build_catalog()


def simulate(catalog, employee, *indexes):
    company = directory(catalog, roster={"P001": employee})
    params = {
        "subject": "P001",
        "mode": "inventory",
        "roles": [],
        "scope": "home",
        "days": 0,
        "remove": [f"P001-G{i}" for i in indexes],
    }
    return review(company, params)


def test_dropping_a_dashboard_does_not_cause_the_preexisting_order_gap(catalog):
    report = simulate(catalog, PEOPLE["E101"], 1)
    assert report["counts"]["lost"] == 3
    assert report["counts"]["missing_now"] == 6
    assert report["decision"]["code"] == "prior_gap"
    assert report["facts"]["removal"] == {
        "prior_missing": 6,
        "shortened": 0,
        "intervals": [],
        "all_idle": False,
    }


def test_moving_an_existing_gap_earlier_is_not_a_harmless_duplicate(catalog):
    person = PEOPLE["E104"] | {"grants": [grant("orders", end=3), grant("orders", "组", end=7)]}
    earlier = simulate(catalog, person, 2)
    unchanged = simulate(catalog, person, 1)
    for report in (earlier, unchanged):
        assert report["counts"]["lost"] == 0
        assert report["counts"]["missing"] == 6
        assert report["facts"]["removal"]["prior_missing"] == 6
    assert unchanged["decision"]["code"] == "prior_gap"
    assert unchanged["facts"]["removal"]["intervals"] == []
    assert earlier["decision"]["code"] == "mixed_gap"
    assert earlier["facts"]["removal"]["shortened"] == 6
    (interval,) = earlier["facts"]["removal"]["intervals"]
    assert (interval["before"], interval["after"], len(interval["fields"])) == (7, 3, 6)


@pytest.mark.parametrize(
    ("uses", "coverage", "decision"),
    [
        ((("order_lookup", 2),), {"oms": 90, "bi": 90}, "keep"),
        ((), {"oms": 90, "bi": 90}, "dormant"),
        ((), {"oms": 89, "bi": 90}, "logs"),
        ((), {"oms": 0, "bi": 90}, "logs"),
    ],
)
def test_idle_optional_function_does_not_override_the_impacted_capability(
    catalog, uses, coverage, decision
):
    person = PEOPLE["E104"] | {
        "grants": [grant("orders"), grant("board", "组")],
        "uses": uses,
        "coverage": coverage,
    }
    report = simulate(catalog, person, 1, 2)
    assert report["facts"]["dormant"]
    assert report["decision"]["code"] == decision
    assert report["facts"]["removal"]["all_idle"] == (decision == "dormant")


def test_every_subset_against_an_independent_day_by_day_calendar(catalog):
    actions = ("order_lookup", "contact_masked")
    fields = {}
    for code in actions:
        asset, names = PERMITTED_FIELDS[code].split(":")
        fields[code] = {f"{asset}.{name}" for name in names.split()}
    scope = PEOPLE["E102"]["region"]
    for a, b, c in product((1, 17, 30, 31), (1, 20, 45), (4, 30, 60)):
        grants = [
            grant("orders", end=a),
            grant("contacts", end=b),
            grant("service", "客服组", end=c),
            grant("orders", "异地组", scope="west", end=365),
            grant("orders", "过期组", end=0),
        ]
        # The first three sources have same-region rights. The last two never contribute.
        paths = ((0, 2), (1, 2))
        emp = PEOPLE["E102"] | {"grants": grants}
        company = directory(catalog, roster={"P001": emp})
        for n in range(1, 5):
            for indices in combinations(range(4), n):
                report = review(
                    company,
                    {
                        "subject": "P001",
                        "mode": "inventory",
                        "roles": [],
                        "scope": "home",
                        "days": 0,
                        "remove": [f"P001-G{i + 1}" for i in indices],
                    },
                )
                actual = report["facts"]["removal"]
                prior = 0
                expected = {}
                for code, choices in zip(actions, paths, strict=True):
                    before = after = 0
                    for day in range(30):
                        live = {i for i in choices if grants[i]["start"] <= day < grants[i]["end"]}
                        before += bool(live)
                        after += bool(live.difference(indices))
                    if before < 30:
                        prior += len(fields[code])
                    if before > after:
                        expected[code, scope, before, after] = fields[code]
                assert prior == actual["prior_missing"]
                assert sum(map(len, expected.values())) == actual["shortened"]
                assert {
                    (row["action"], row["region"], row["before"], row["after"]): set(row["fields"])
                    for row in actual["intervals"]
                } == expected
