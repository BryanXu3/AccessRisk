"""Check every capacity window against independent enumeration of whole work orders."""

import json
from copy import deepcopy
from itertools import combinations, product

import pytest

from research.quote_scope.combined.design import cohort
from research.quote_scope.combined.run import REPORT
from research.quote_scope.waves import run


@pytest.fixture(scope="module")
def source():
    return json.loads(REPORT.read_bytes())


@pytest.fixture(scope="module")
def rows():
    return cohort()


@pytest.fixture(scope="module")
def analysis():
    return run.checked()


def subsets(people, arm):
    """Recount effects from raw rights and cost from each post-start checkpoint."""
    work = {}
    for code, card in sorted(people.items()):
        if arm == "fixed" and code == "HB6XF":
            continue
        first, *actions = card["steps"]
        rights = set(first["orders"] + first["dashboards"])
        work[code] = (
            sum(a["system"] == "Odoo" for a in actions),
            sum(a["system"] == "Grafana" for a in actions),
            sum({z + ".peer", z + ".edit"} <= rights for z in "AB"),
            len(set(card["required"]) - rights),
            len(rights - set(card["allowed"])),
        )
    for size in range(len(work) + 1):
        for codes in combinations(work, size):
            e, b, c, g, x = (sum(work[k][i] for k in codes) for i in range(5))
            yield codes, e, b, (c, size, g, x), (c, g, x, size)


def test_all_676_windows_including_every_tie(source, analysis):
    report, grid = analysis
    assert len(grid) == report["summary"]["cases"] == 676
    for arm in ("fixed", "expanded"):
        choices = list(subsets(source["people"], arm))
        for erp, boards in product(range(13), repeat=2):
            feasible = [x for x in choices if x[1] <= erp and x[2] <= boards]
            for priority, i in (("coverage", 3), ("duties", 4)):
                score = max(x[i] for x in feasible)
                winners = [x for x in feasible if x[i] == score]
                members = [set(x[0]) for x in winners]
                example, used_erp, used_boards, (conflicts, people, gaps, excess), _ = min(winners)
                assert grid[arm, priority, erp, boards] == {
                    "arm": arm,
                    "priority": priority,
                    "erp": erp,
                    "boards": boards,
                    "used_erp": used_erp,
                    "used_boards": used_boards,
                    "conflicts": conflicts,
                    "people": people,
                    "gaps": gaps,
                    "excess": excess,
                    "count": len(winners),
                    "example": list(example),
                    "required": sorted(set.intersection(*members)),
                    "possible": sorted(set.union(*members)),
                }


def test_hold_is_independent_of_capacity_and_empty_set_counts_once(analysis):
    report, grid = analysis
    assert report["summary"]["fixed"]["held"] == ["HB6XF"]
    assert report["summary"]["expanded"]["held"] == []
    empty = grid["expanded", "duties", 0, 12]
    assert empty["count"] == 1 and empty["possible"] == []
    assert grid["expanded", "coverage", 12, 0]["people"] == 3
    fixed = grid["fixed", "duties", 12, 12]
    assert (fixed["people"], fixed["used_boards"], fixed["gaps"]) == (11, 10, 0)
    assert "HB6XF" not in fixed["possible"]
    full = grid["expanded", "duties", 12, 12]
    assert (full["people"], full["conflicts"], full["gaps"], full["excess"]) == (12, 1, 3, 35)


def test_default_window_has_a_real_tradeoff(analysis):
    report, grid = analysis
    assert report["summary"]["expanded"]["priority_differences"] == 22
    assert report["summary"]["fixed"]["priority_differences"] == 0
    duties = grid["expanded", "duties", 6, 3]
    coverage = grid["expanded", "coverage", 6, 3]
    assert duties == report["example"]
    assert (duties["people"], duties["gaps"], duties["excess"]) == (5, 3, 12)
    assert (coverage["people"], coverage["gaps"], coverage["excess"]) == (6, 0, 17)
    assert duties["conflicts"] == coverage["conflicts"] == 1
    assert "HB6XF" in duties["required"] and "HB6XF" not in coverage["possible"]


def test_cost_is_never_a_hidden_tiebreaker(analysis):
    _, grid = analysis
    tied = grid["fixed", "coverage", 3, 4]
    assert tied["count"] == 5 and tied["required"] == ["RCQ7"]
    assert tied["possible"] == ["LY38P", "PN9J4D", "PVF4FV", "RCQ7", "UENN24"]
    jobs = [run.Job("Z", 1, 0, 0, 0, 1), run.Job("A", 1, 2, 0, 0, 1)]
    best = run.solve(jobs, "coverage")[1, 2]
    assert best.count == 2 and best.example == ("A",)
    assert best.required == set() and best.possible == {"A", "Z"}


def test_unchanged_visibility_still_costs_a_change_and_optionals_are_allowed(source, analysis):
    jobs = {j["id"]: j for j in analysis[0]["jobs"]}
    steps = source["people"]["PVF4FV"]["steps"]
    assert steps[1]["dashboards"] == steps[2]["dashboards"]
    assert jobs["PVF4FV"]["boards"] == 2
    assert jobs["E2UNZ"]["excess"] == 3
    assert jobs["HB6XF"]["erp"] == 1


@pytest.mark.parametrize(
    "defect",
    ["control", "missing", "held", "optional", "step", "conflict", "approval", "duplicate"],
)
def test_incomplete_or_inconsistent_inputs_fail(source, rows, defect):
    doc, plans = deepcopy(source), deepcopy(rows)
    people = doc["people"]
    if defect == "control":
        people["HB6XF"] = doc["control"]
    elif defect == "missing":
        del people["HB6XF"]
    elif defect == "held":
        people["RCQ7"]["held"] = True
    elif defect == "optional":
        people["E2UNZ"]["steps"][0]["excess"].append("B.pool")
    elif defect == "step":
        people["PVF4FV"]["steps"][2]["system"] = "start"
    elif defect == "conflict":
        people["RCQ7"]["steps"][0]["conflicts"] = True
    elif defect == "approval":
        plans[0]["directory_approval"]["approved"] = False
    elif defect == "duplicate":
        plans.append(plans[0])
    with pytest.raises(ValueError):
        run.inputs(doc, plans)


@pytest.mark.parametrize(
    "options",
    [
        "--erp -1",
        "--boards 13",
        "--erp 1.5",
        "--arm keep",
        "--priority cost",
        "--all --check",
        "--all --erp 0",
        "--build --arm fixed",
    ],
)
def test_invalid_arguments_are_rejected_before_replay(options):
    with pytest.raises(SystemExit) as exc:
        run.arguments(options.split())
    assert exc.value.code == 2


def test_missing_switches_get_defaults_and_explicit_zero_is_preserved():
    assert run.arguments([])[1] == ("expanded", "duties", 6, 3)
    assert run.arguments(["--erp", "0"])[1] == ("expanded", "duties", 0, 3)
