"""Negative controls for the independent calendar and same-person coverage check."""

import pytest

from accessrisk.enterprise_fixture import PEOPLE, REGIONS, defaults, grant
from accessrisk.enterprise_iam import directory
from accessrisk.governance import dataset, review
from scripts import verify_peer_scopes as probe


@pytest.fixture(scope="module")
def company():
    return dataset()[1]


def test_single_role_conditions_and_normalized_scopes_have_separate_denominators():
    assert probe.verify() == {
        "as_of": "2026-12-13",
        "synthetic": True,
        "wide_export": {"subject": "E101", "days": 180, "peers": 9, "home": 6, "all_regions": 0},
        "requests": 4104,
        "mixed": 1539,
        "realign": 835,
        "distinct_requests": 3420,
        "distinct_mixed": 1306,
        "distinct_realign": 713,
        "removals": 22,
        "mismatches": 0,
    }


def test_complete_scope_requires_one_person_even_if_all_region_totals_are_equal():
    def employee(*grants):
        return PEOPLE["E102"] | {"grants": list(grants)}

    roster = {
        "A": employee(grant("orders", scope="south"), grant("service", scope="west")),
        "B": employee(*(grant("orders", scope=r, start=0) for r in REGIONS)),
        "C": employee(grant("orders"), grant("orders", "组"), grant("orders", scope="west")),
        "D": employee(grant("orders", scope="south"), grant("orders", scope="north")),
        "E": employee(grant("orders", scope="all", end=0)),
        "F": employee(grant("orders", scope="all")) | {"status": "left", "duty": "ended"},
    }
    company = directory(dataset()[0], roster=roster)
    reference = probe.Reference(roster)
    params = defaults()["wide"]["input"] | {"subject": "A", "roles": ["orders"]}
    report = review(company, params)
    reference.check(params, report)
    assert report["peers"]["size"] == 4 and report["peers"]["small"]
    assert report["peers"]["actions"] == [{"action": "order_lookup", "holders": 2}]
    row = report["peers"]["coverage"][0]
    assert row["by_region"] == dict.fromkeys(REGIONS, 2)
    assert row["holders"] == 1
    row["holders"] = 2
    with pytest.raises(ValueError, match="peers.coverage"):
        reference.check(params, report)

    removal = defaults()["duplicate"]["input"] | {"subject": "A", "remove": ["A-G1", "A-G2"]}
    report = review(company, removal)
    reference.check(removal, report)
    with pytest.raises(ValueError, match="scope"):
        reference.check(removal, report | {"scope": ["east"]})
    targets = {row["action"]: row["regions"] for row in report["peers"]["coverage"]}
    assert targets == {
        "order_lookup": ["south", "west"],
        "contact_masked": ["west"],
        "order_summary": ["west"],
    }


@pytest.mark.parametrize("field", ["size", "small", "actions", "by_region", "regions"])
def test_reject_wrong_denominator_duplicate_action_and_corrupted_regions(company, field):
    params = defaults()["wide"]["input"]
    report = review(company, params)
    peers = report["peers"]
    assert peers["size"] == 9
    export = next(row for row in peers["coverage"] if row["action"] == "order_export")
    assert export["by_region"]["east"] == 6 and export["holders"] == 0
    if field == "actions":
        peers["actions"].append(peers["actions"][0])
    elif field == "by_region":
        export["by_region"]["south"] = 1
    elif field == "regions":
        export["regions"].pop()
    else:
        peers[field] = 10 if field == "size" else True
    with pytest.raises(ValueError, match="peers[.]"):
        probe.Reference(PEOPLE).check(params, report)


@pytest.mark.parametrize(
    "case,roles,field",
    [
        ("renew", ["contacts"], "expiring"),
        ("wide", ["contacts"], "missing_now"),
        ("duplicate", [], "residual"),
        ("transfer", [], "lost"),
        ("departed", [], "before"),
    ],
)
def test_reject_missing_scope_rows_even_when_peer_counts_match(company, case, roles, field):
    params = defaults()[case]["input"] | {"roles": roles}
    report = review(company, params)
    report["sets"][field].pop()
    with pytest.raises(ValueError, match=f"sets[.]{field}"):
        probe.Reference(PEOPLE).check(params, report)


@pytest.mark.parametrize(
    "case,role,expected",
    [("renew", "contacts", "realign"), ("wide", "legacy", "unknown"), ("split", "board", "no_fit")],
)
def test_detect_both_suppressed_and_spurious_realign(company, case, role, expected):
    params = defaults()[case]["input"] | {"roles": [role]}
    report = review(company, params)
    reference = probe.Reference(PEOPLE)
    assert report["decision"]["code"] == expected
    assert reference.check(params, report) == (True, expected == "realign")
    report["decision"]["code"] = "narrow" if expected == "realign" else "realign"
    with pytest.raises(ValueError, match="decision[.]realign"):
        reference.check(params, report)
