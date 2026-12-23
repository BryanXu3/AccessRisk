import json
from copy import deepcopy

import pytest

from accessrisk.least_privilege import MAX_ATOMS, MAX_ID_LENGTH, MAX_PLANS, solve
from scripts.study_least_privilege import OUTPUT, compare, counterexample, stress_cases

FIRST = ("order", "a", "east")
SECOND = ("order", "b", "east")
EXTRA = ("board", "amount", "east")
MAKE = ("make", "bank", "east")
CHECK = ("check", "amount", "east")
WEST = ("check", "amount", "west")


def example(**changes):
    return {
        "required": {FIRST, SECOND},
        "allowed": {FIRST, SECOND, EXTRA},
        "held": set(),
        "candidates": {"a": {FIRST}, "b": {SECOND}, "bundle": {FIRST, SECOND, EXTRA}},
        "conflicts": {("make", "check")},
    } | changes


def test_lexicographic_extra_first_field_level_and_input_purity():
    case = example()
    original = deepcopy(case)
    result = solve(**case)
    assert case == original
    assert result["plans"] == [
        {"roles": ["a", "b"], "extra": 0, "role_count": 2, "total": 2, "added": 2},
        {"roles": ["bundle"], "extra": 1, "role_count": 1, "total": 3, "added": 3},
    ]
    assert solve(**case, limit=1)["plans"] == result["plans"][:1]
    assert solve(**example(candidates={"only": {FIRST}}))["uncovered_count"] == 1
    assert json.loads(json.dumps(result)) == result


def test_empty_or_already_covered_never_adds_a_role():
    empty = solve(required=set(), allowed=set(), held=set(), candidates={}, conflicts=set())
    assert empty["plans"] == [{"roles": [], "extra": 0, "role_count": 0, "total": 0, "added": 0}]
    covered = solve(**example(held={FIRST, SECOND, EXTRA}))
    assert covered["status"] == "optimal" and covered["reason"] == "already_held"
    assert covered["plans"] == [{"roles": [], "extra": 1, "role_count": 0, "total": 3, "added": 0}]


def test_existing_extra_already_in_union_is_counted_once_and_can_break_a_tie():
    result = solve(**example(held={EXTRA}))
    assert [item["roles"] for item in result["plans"]] == [["bundle"], ["a", "b"]]
    assert all(p["extra"] == 1 and p["added"] == 2 for p in result["plans"])


def test_irredundant_even_if_two_later_grants_jointly_replace_the_first():
    third, fourth = ("order", "c", "east"), ("order", "d", "east")
    needed = {FIRST, SECOND, third, fourth}
    result = solve(
        **example(
            required=needed,
            allowed=needed,
            candidates={"a": {FIRST, SECOND}, "b": {FIRST, third}, "c": {SECOND, fourth}},
        )
    )
    assert [p["roles"] for p in result["plans"]] == [["b", "c"]]


def test_equal_grants_are_distinct_alternatives_and_order_is_stable():
    roles = {k: {FIRST, SECOND} for k in ("z", "c", "b", "a")}
    result = solve(**example(candidates=roles))
    assert [p["roles"] for p in result["plans"]] == [["a"], ["b"], ["c"]]
    assert result == solve(**example(candidates=dict(reversed(roles.items()))))


def test_existing_violation_takes_precedence_and_keeps_both_causes():
    result = solve(
        **example(
            held={CHECK, MAKE}, allowed={CHECK}, conflicts={("make", "check"), ("check", "make")}
        )
    )
    assert result["status"] == "existing_violation" and not result["plans"]
    assert result["existing"]["outside"] == [list(MAKE)]
    assert result["existing"]["conflicts"] == [["check", "make", "east"]]
    assert solve(**example(allowed={FIRST}))["reason"] == "required_outside"


def test_conflicts_follow_region_across_held_and_candidates_even_for_different_fields():
    params = {"held": {MAKE}, "allowed": {MAKE, CHECK, WEST}}
    blocked = solve(**example(**params, required={CHECK}, candidates={"review": {CHECK}}))
    assert blocked["reason"] == "mandatory_conflict"
    ok = solve(**example(**params, required={WEST}, candidates={"review": {WEST}}))
    assert ok["plans"][0]["roles"] == ["review"]


def test_individually_valid_but_mutually_incompatible_candidates():
    result = solve(
        **example(
            allowed={FIRST, SECOND, MAKE, CHECK},
            candidates={
                "a": {FIRST, MAKE},
                "b": {SECOND, CHECK},
                "bad": {FIRST, CHECK, MAKE},
                "outside": {FIRST, EXTRA},
                "irrelevant": {CHECK},
            },
        )
    )
    assert result["eligible_count"] == 2 and result["pair_conflicts"] == 1
    assert result["uncovered_count"] == 0
    assert result["reason"] == "incompatible_candidates"
    assert result["rejected"] == {"outside": 1, "conflict": 1, "no_gain": 1}
    assert not result["plans"]


@pytest.mark.parametrize(
    "over",
    [
        {"limit": MAX_PLANS + 1},
        {"candidates": {str(i): {FIRST} for i in range(19)}},
        {"allowed": {("read", str(i), "e") for i in range(MAX_ATOMS + 1)}},
        {"allowed": {("read", str(i), "e") for i in range(MAX_ATOMS)}},
        {"conflicts": {("a", str(i)) for i in range(129)}},
        {"candidates": {"a" * (MAX_ID_LENGTH + 1): {FIRST}}},
    ],
)
def test_explicit_bounds_do_not_claim_optimality(over):
    result = solve(**example(**over))
    assert result["status"] == "limit" and result["visited"] == 0 and result["plans"] == []


@pytest.mark.parametrize(
    "change",
    [
        {"required": {"order/a/east"}},
        {"allowed": {("read", "f")}},
        {"conflicts": {("make", "make")}},
        {"conflicts": {"make|check"}},
        {"candidates": {"": {FIRST}}},
        {"candidates": {"a": [FIRST]}},
        {"held": {("x", " ", "east")}},
        {"held": {("x", "f", 1)}},
        {"limit": False},
        {"limit": 0},
        {"limit": -1},
        {"limit": 2.3},
    ],
)
def test_invalid_input_is_not_a_no_or_empty_plan(change):
    with pytest.raises(ValueError):
        solve(**example(**change))


def test_highest_supported_bounds_and_exhaustive_fixed_seed_sample():
    cases = {name: solve(**case) for name, case in stress_cases()}
    assert cases["alternatives_18"]["evaluated"] == 3**6
    assert cases["full_universe"]["plans"][0]["role_count"] == 18
    assert cases["incompatible_18"]["status"] == "infeasible"
    assert cases["over_limit"]["status"] == "limit"
    summary = compare(trials=300, seed=12345)
    assert summary["mismatches"] == 0 and summary["subsets"] > 10_000
    assert all(row["trials"] == 60 for row in summary["groups"].values())


def test_stored_experiment_keeps_counterexample_separate_from_random_groups():
    body = OUTPUT.read_text().removeprefix("window.LEAST_PRIVILEGE = ").removesuffix(";\n")
    results = json.loads(body)
    stats = results["oracle"]
    assert stats["trials"] == sum(stats["status_counts"].values()) == 5000
    assert stats["mismatches"] == 0
    for name in ("trials", "subsets", "mismatches", "nonempty", "role_first_worse", "optimal"):
        assert stats[name] == sum(group[name] for group in stats["groups"].values())
    demo = results["counterexample"]
    assert demo == counterexample()
    assert demo["best"]["extra"] == 0 and demo["role_first"]["extra"] == 3
