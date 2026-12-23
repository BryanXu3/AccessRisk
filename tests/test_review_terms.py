"""Synthetic boundary cases for choosing an alternative, keeping access and checking expiry."""

import pytest

from accessrisk.enterprise_catalog import build_catalog
from accessrisk.enterprise_fixture import PEOPLE, defaults, grant
from accessrisk.enterprise_iam import directory
from accessrisk.governance import review
from accessrisk.governance_flow import simulate
from accessrisk.review_intake import build_report
from scripts import verify_review_terms as probe


@pytest.fixture(scope="module")
def catalog():
    return build_catalog()


def _trial(catalog, person, *, roles=(), remove=(), scope="home", days=7):
    company = directory(catalog, roster={"P001": person})
    params = {
        "subject": "P001",
        "mode": "inventory" if remove else "request",
        "roles": list(roles),
        "scope": scope,
        "days": 0 if remove else days,
        "remove": [f"P001-G{i}" for i in remove],
    }
    report = review(company, params)
    probe.check("trial", person, params, report)
    return report


def test_daily_reference_checks_the_bundled_examples_and_generated_dates():
    assert probe.verify() == {
        "synthetic": True,
        "samples": {"csv": 11, "handover": 10, "boundary": 8},
        "defaults": 22,
        "crossings": {"request": 128, "inventory": 192},
        "payment_pairs": 16,
        "mismatches": 0,
    }


def test_maker_requires_replacement_not_an_additional_role(catalog):
    person = PEOPLE["E201"] | {"grants": [], "uses": ()}
    company = directory(catalog, roster={"P001": person})
    for selected, expected, receipts in (
        (["maker"], "substitute", 0),
        (["maker", "checker"], "sod", 0),
        (["checker"], "sensitive", 1),
    ):
        result = _trial(catalog, person, roles=selected)
        assert result["decision"]["code"] == expected
        facts = result["facts"]
        if expected == "substitute":
            assert facts["fill_conflict"] == [["pay_submit", "pay_approve", "east"]]
            assert not facts["goal_conflict"] and not facts["conflicts"]
            assert facts["solution"]["plans"][0]["roles"] == ["checker"]
        else:
            assert not facts["fill_conflict"]
        run = simulate(company, result["input"], result["evidence"], "normal")
        assert run["receipts"] == receipts


@pytest.mark.parametrize(
    "existing,scope,days,code,new_conflict",
    [
        ([], "west", 7, "realign", False),
        ([], "all", 7, "realign", True),
        ([], "home", 8, "realign", True),
        ([grant("maker")], "home", 7, "sod", False),
        ([grant("checker")], "home", 7, "sod", False),
        ([grant("board")], "home", 7, "existing", True),
        ([grant("legacy")], "home", 7, "unknown", True),
    ],
)
def test_only_new_same_area_conflicts_are_labeled(
    catalog, existing, scope, days, code, new_conflict
):
    person = PEOPLE["E201"] | {"grants": existing, "uses": ()}
    result = _trial(catalog, person, roles=["maker"], scope=scope, days=days)
    assert result["decision"]["code"] == code
    assert bool(result["facts"]["fill_conflict"]) is new_conflict


def test_old_gap_and_shortened_period_can_affect_the_same_six_fields(catalog):
    person = PEOPLE["E104"] | {
        "grants": [grant("orders", end=3), grant("orders", end=7)],
        "uses": (),
        "coverage": {},
    }
    earlier = _trial(catalog, person, remove=[2])
    unchanged = _trial(catalog, person, remove=[1])
    assert unchanged["decision"]["code"] == "prior_gap"
    assert earlier["decision"]["code"] == "mixed_gap"
    assert earlier["facts"]["incomplete"]
    removal = earlier["facts"]["removal"]
    assert removal["prior_missing"] == removal["shortened"] == earlier["counts"]["missing"] == 6
    assert earlier["counts"]["lost"] == 0
    (interval,) = removal["intervals"]
    assert (interval["before"], interval["after"]) == (7, 3)


@pytest.mark.parametrize(
    "key,role,end,code",
    [
        ("E202", "settle", 45, "mixed_gap"),
        ("E103", "order_admin", 7, "replace"),
        ("E105", "order_admin", 7, "investigate"),
        ("E403", "customer_ops", 1, "no_fit"),
        ("E201", "maker", 1, "handover"),
    ],
)
def test_original_excess_and_handover_keep_their_priority(catalog, key, role, end, code):
    source = PEOPLE[key]["grants"][0] | {"role": role, "end": end}
    person = PEOPLE[key] | {"grants": [source]}
    if key == "E202":
        person["uses"] = (("cash_reconcile", 173),)
    result = _trial(catalog, person, remove=[1])
    removal = result["facts"]["removal"]
    assert removal["shortened"] > 0 and removal["prior_missing"] > 0
    assert result["decision"]["code"] == code


def test_one_day_callback_excludes_the_requested_term_and_retains_original_source_codes():
    cases = {c["id"]: c for c in build_report(probe.SAMPLES / "boundary")["cases"]}
    exposed = {
        "items": 6,
        "item_days": 2184,
        "extra_days": 364,
        "paths": [{"grant": "G002", "items": 6, "extra_days": 364}],
    }
    none = {"items": 0, "item_days": 0, "extra_days": 0, "paths": []}
    for key in ("R005", "R006", "R007", "R008"):
        facts = cases[key]["facts"]
        assert facts["term"] == {"before": exposed, "retained": none if key == "R006" else exposed}
        assert facts["too_long"] is (key == "R008")


def test_partial_role_overlap_is_deduplicated_per_field_area_and_date(catalog):
    person = PEOPLE["E102"] | {
        "grants": [
            grant("service", scope="all", end=32),
            grant("orders", scope="home", end=36),
            grant("contacts", scope="west", end=39),
            grant("orders", scope="west", end=30),
        ]
    }
    result = _trial(catalog, person, remove=[2, 3])
    # The four-area service overlaps only the selected eastern orders and western contacts.
    term = result["facts"]["term"]
    assert term["before"] == {
        "items": 10,
        "item_days": 6 * 6 + 4 * 9,
        "extra_days": 9,
        "paths": [
            {"grant": "P001-G1", "items": 10, "extra_days": 2},
            {"grant": "P001-G2", "items": 6, "extra_days": 6},
            {"grant": "P001-G3", "items": 4, "extra_days": 9},
        ],
    }
    assert term["retained"] == {
        "items": 10,
        "item_days": 20,
        "extra_days": 2,
        "paths": [{"grant": "P001-G1", "items": 10, "extra_days": 2}],
    }


def test_source_ids_sort_by_published_alias_even_after_ten_grants(tmp_path):
    tables = {
        "people": [
            "subject,department,job,region,duty,status,tenure",
            "P001,D01,J01,east,track,active,180",
        ],
        "grants": [
            "subject,grant,via,role,scope,start,end",
            *(f"P001,G{i:03},group,orders,home,-90,{i + 30}" for i in range(11, 0, -1)),
        ],
        "activity": ["subject,kind,system,action,region,days", "P001,coverage,oms,,,90"],
        "requests": [
            "case,mode,subject,roles,scope,days,remove",
            "R001,inventory,P001,,home,0,G002|G011",
        ],
    }
    for table, lines in tables.items():
        (tmp_path / f"{table}.csv").write_text("\n".join(lines) + "\n", encoding="ascii")
    result = build_report(tmp_path)["cases"][0]
    assert result["decision"]["code"] == "check_term"
    for key, days, removed in (("before", 11, ()), ("retained", 10, (2, 11))):
        term = result["facts"]["term"][key]
        assert term["item_days"] == 6 * days
        assert term["paths"] == [
            {"grant": f"G{i:03}", "items": 6, "extra_days": i}
            for i in range(1, 12)
            if i not in removed
        ]


@pytest.mark.parametrize("field", ["paths", "items", "item_days", "extra_days"])
def test_daily_reference_rejects_incorrect_counts_or_missing_paths(catalog, field):
    params = defaults()["duplicate"]["input"]
    output = review(directory(catalog), params)
    output["facts"]["term"]["retained"][field] = [] if field == "paths" else 0
    with pytest.raises(ValueError, match="term"):
        probe.check("duplicate", PEOPLE["E104"], params, output)
