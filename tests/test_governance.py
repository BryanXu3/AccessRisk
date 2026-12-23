"""Business decisions are deliberately labeled separately from role search and UI code."""

import json
import sqlite3
from contextlib import closing
from copy import deepcopy
from pathlib import Path

import pytest

from accessrisk.enterprise_fixture import defaults
from accessrisk.enterprise_iam import expand_roles
from accessrisk.governance import dataset, review
from accessrisk.governance_flow import MODES, ReceiptBook, simulate, workbench_snapshot

EXPECTED = {
    "wide": "narrow",
    "bundle": "narrow",
    "overlap": "check_term",
    "new-region": "existing",
    "renew": "renew",
    "conflict": "sod",
    "old": "unknown",
    "audit": "ready",
    "split": "no_fit",
    "sensitive": "sensitive",
    "leaver": "departed",
    "unused": "replace",
    "duplicate": "check_term",
    "active-extra": "investigate",
    "gap": "logs",
    "denied": "replace",
    "transfer": "move",
    "departed": "departed",
    "seasonal": "seasonal",
    "dormant": "dormant",
    "blind": "unknown",
    "shared": "no_fit",
}


@pytest.fixture
def company():
    return dataset()[1]


def selection(key):
    return deepcopy(defaults()[key]["input"])


@pytest.mark.parametrize("key,paths", [("overlap", 2), ("duplicate", 1)])
def test_duplicate_does_not_double_count_post_task_days(company, key, paths):
    term = review(company, selection(key))["facts"]["term"]
    assert len(term["before"]["paths"]) == 2
    assert len(term["retained"]["paths"]) == paths
    for summary in term.values():
        assert (summary["items"], summary["extra_days"], summary["item_days"]) == (6, 90, 540)


@pytest.mark.parametrize(
    "sources,expected",
    [
        (["E108-G1"], ["east"]),
        (["E108-G2"], ["south"]),
        (["E108-G2", "E108-G1"], ["east", "south"]),
    ],
)
def test_inventory_uses_selected_grant_areas_after_transfer(company, sources, expected):
    params = selection("transfer") | {"remove": sources}
    result = review(company, params)
    assert company["people"]["E108"]["region"] == "south"
    assert result["input"]["scope"] == "home"
    assert result["scope"] == expected
    assert {r["region"] for r in result["sets"]["selected"]} == set(expected)
    assert sum(len(r["fields"]) for r in result["sets"]["selected"]) == sum(
        {"east": 15, "south": 6}[k] for k in expected
    )
    assert result == review(company, params | {"remove": list(reversed(sources))})


@pytest.mark.parametrize("case,decision", EXPECTED.items())
def test_labeled_cases(company, case, decision):
    params = selection(case)
    result = review(company, params)
    assert result["decision"]["code"] == decision
    if decision not in {"ready", "sensitive"}:
        run = simulate(company, params, result["evidence"], "normal")
        assert run["receipts"] == 0 and run["events"][-1]["code"] == "blocked"


def test_east_support_trial_moves_through_four_explainable_steps(company):
    params = selection("wide")
    assert [
        (
            r["counts"]["requested"],
            r["counts"]["after"],
            r["counts"]["added"],
            r["counts"]["outside_added"],
            r["decision"]["code"],
        )
        for r in [
            review(company, params),
            review(company, params | {"scope": "home"}),
            review(company, params | {"scope": "home", "roles": ["orders"]}),
            review(company, params | {"scope": "home", "roles": ["orders"], "days": 30}),
        ]
    ] == [
        (60, 60, 57, 51, "narrow"),
        (15, 15, 12, 6, "narrow"),
        (6, 9, 6, 0, "narrow"),
        (6, 9, 6, 0, "ready"),
    ]
    result = review(company, params)
    cohort = result["peers"]
    assert cohort["size"] == 9
    assert {"action": "order_export", "holders": 6} in cohort["actions"]
    assert result["facts"]["solution"]["plans"][0]["roles"] == ["orders"]


def test_narrow_roles_dominate_one_large_role_when_both_are_allowed(company):
    r = review(company, selection("bundle"))
    assert r["facts"]["dominated"]
    assert r["counts"]["outside_after"] == 0
    assert r["counts"]["required"] == 10 and r["counts"]["after"] == 13
    assert [(plan["roles"], plan["extra"]) for plan in r["facts"]["solution"]["plans"]] == [
        (["contacts", "orders"], 0),
        (["service"], 3),
    ]


def test_signed_off_task_is_independent_of_role_and_peer_history(company):
    original = review(company, selection("wide"))
    changed = deepcopy(company)
    for p in changed["people"].values():
        if p["id"] != "E101":
            p["effective"] = []
    new = review(changed, selection("wide"))
    assert new["peers"]["actions"] == []
    for field in ("decision", "counts", "facts", "sets"):
        assert new[field] == original[field]


def test_every_published_report_matches_a_fresh_catalog_pass():
    path = Path(__file__).resolve().parents[1] / "web/governance-data.js"
    pub = json.loads(path.read_text().removeprefix("window.GOVERNANCE = ").removesuffix(";\n"))
    assert pub == workbench_snapshot()
    assert pub["cases"].keys() == EXPECTED.keys()


def test_role_inheritance_requires_finite_resolvable_paths():
    for hierarchy in (
        {"staff": {"actions": [], "includes": ["staff"]}},
        {"staff": {"actions": [], "includes": ["other"]}},
        {"staff": {"actions": ["mystery"], "includes": []}},
        {"staff": {"actions": [], "includes": []}},
    ):
        with pytest.raises(ValueError):
            expand_roles(hierarchy, {})


@pytest.mark.parametrize(
    "scenario,code",
    [
        ("normal", "duplicate"),
        ("self", "identity"),
        ("shared", "identity"),
        ("changed", "stale"),
        ("expired", "expired"),
    ],
)
def test_flow_never_calls_provisioning_and_does_not_mutate_company(company, scenario, code):
    source = deepcopy(company)
    args = selection("sensitive")
    run = simulate(company, args, review(company, args)["evidence"], scenario)
    assert run["dry_run"] is True and run["events"][-1]["code"] == code
    assert run["receipts"] == int(scenario == "normal")
    assert company == source
    assert scenario in MODES


def test_version_binds_duty_and_selection_not_just_the_employee(company):
    args = selection("sensitive")
    evidence = review(company, args)["evidence"]
    with pytest.raises(ValueError):
        simulate(company, args | {"scope": "all"}, evidence, "normal")
    changed = deepcopy(company)
    changed["people"][args["subject"]]["duty"] = "ended"
    with pytest.raises(ValueError):
        simulate(changed, args, evidence, "normal")


def test_receipt_requires_order_and_current_version(company):
    args = selection("sensitive")
    record = review(company, args)
    with closing(sqlite3.connect(":memory:")) as db:
        book = ReceiptBook(db, record)

        def advance(i, live):
            return book.advance(i, book.steps[i]["actor"], live)

        assert advance(3, company) == "sequence"
        assert advance(0, company) == "recorded"
        assert advance(0, company) == "duplicate"
        assert advance(1, company) == "recorded"
        assert advance(2, company) == "recorded"
        missing = deepcopy(company)
        del missing["roles"]["callback"]
        assert advance(3, missing) == "stale"
        assert db.execute("SELECT count(*) FROM simulation").fetchone() == (0,)
        assert advance(3, company) == "receipt"
        assert advance(3, company) == "duplicate"
        assert db.execute("SELECT count(*) FROM simulation").fetchone() == (1,)


def test_receipt_and_stage_commit_atomically(company):
    with closing(sqlite3.connect(":memory:")) as db:
        book = ReceiptBook(db, review(company, selection("audit")))
        for pos in range(3):
            assert book.advance(pos, book.steps[pos]["actor"], company) == "recorded"
        db.execute("""CREATE TRIGGER interrupt_test BEFORE INSERT ON simulation
                   BEGIN SELECT RAISE(ABORT,'interrupted'); END;""")
        with pytest.raises(sqlite3.IntegrityError):
            book.advance(3, book.steps[3]["actor"], company)
        assert db.execute("SELECT count(*) FROM review").fetchone() == (3,)
        assert db.execute("SELECT count(*) FROM simulation").fetchone() == (0,)
