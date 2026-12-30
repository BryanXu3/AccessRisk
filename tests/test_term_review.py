"""Expiry semantics, minimum-change safety and rechecking a partly applied plan."""

from copy import deepcopy
from itertools import pairwise, permutations

import pytest

from accessrisk.cross_review import adjacent, conflicts, sources
from accessrisk.term_guard import recheck
from accessrisk.term_intake import read_roster
from accessrisk.term_review import RosterError, forecast
from research.paired_review.study import load
from research.term_review.observations import HERE, ROSTER, model
from research.term_review.run import HANDOFFS

MODEL = model()


def calendar(doc):
    return {r["id"]: r["points"] for r in forecast(doc, MODEL)["cases"]}


def test_early_expiry_does_not_end_a_separate_duty():
    plan = calendar(load(ROSTER))
    first, split, end = plan["T01"]
    assert first["status"] == "match"
    assert split["active"] == ["W11", "W13"]
    assert split["expired"] == ["W12"]
    assert [r["system"] for r in split["steps"]] == ["Odoo"]
    assert "B.view" in split["steps"][0]["rights"]
    assert "B.self" not in split["steps"][0]["rights"]
    assert [r["system"] for r in end["steps"]] == ["Grafana"]
    assert "B.view" not in end["steps"][0]["rights"]
    assert plan["T02"][1]["starting"] and not plan["T02"][1]["steps"]
    assert plan["T03"][0]["steps"][0]["rights"] == plan["T03"][0]["before"]["rights"]
    assert [p["status"] for p in plan["T04"]] == ["match", "plan", "plan"]
    assert plan["T08"][1]["status"] == plan["T12"][0]["status"] == "blocked"
    assert plan["T09"][-1]["status"] == plan["T10"][0]["status"] == "hold"
    assert not plan["T10"][0]["before"]
    assert len(plan["T11"][1]["steps"]) == 3
    assert not plan["T13"][0]["steps"] and plan["T13"][1]["steps"]
    optional = plan["T14"][0]
    assert optional["status"] == "match"
    assert set(optional["allowed"]) - set(optional["required"]) == {"A.pool"}


def test_all_routes_preserve_covered_duties_and_never_expand_excess():
    for points in calendar(load(ROSTER)).values():
        last = None
        for p in points:
            assert p["guard"] is p["probe"] is None
            assert (p["status"] == "plan") == bool(p["steps"])
            if not p["before"]:
                assert p["status"] == "hold"
                continue
            states = [p["before"], *p["steps"]]
            if last:
                assert last["state"] == p["before"]["state"]
            last = states[-1]
            need = set(p["required"])
            cap = set(p["allowed"])
            for state in states:
                assert state["verified"] is False
                assert MODEL[tuple(state["state"])] == set(state["rights"])
            for left, right in pairwise(states):
                assert tuple(right["state"]) in adjacent(tuple(left["state"]), False)
                a, b = set(left["rights"]), set(right["rights"])
                assert a & need <= b and b - cap <= a - cap
                assert set(conflicts(b)) <= set(conflicts(a))
            if p["status"] in ("plan", "match"):
                assert need <= set(last["rights"]) <= cap and not last["conflicts"]


@pytest.mark.parametrize("perm", list(permutations(range(3))))
def test_import_order_independent(perm):
    doc = read_roster(HERE / "exports")
    expected = forecast(doc, MODEL)
    p = doc["people"][0]
    p["tickets"] = [p["tickets"][i] for i in perm]
    p["grafana"].reverse()
    assert forecast(doc, MODEL) == expected


@pytest.mark.parametrize(
    ("where", "key", "value"),
    [
        ("roster", "schema", "roster"),
        ("roster", "as_of", "2026-02-29"),
        ("roster", "through", "2028-01-01"),
        ("roster", "through", "2026-12-29"),
        ("roster", "unknown", False),
        ("person", "id", "t02"),
        ("person", "id", "T\u200b01"),
        ("person", "revision", True),
        ("person", "complete", 1),
        ("person", "department", "销售"),
        ("person", "job", "跨区接单员 "),
        ("person", "odoo", ["other", "none", "AB"]),
        ("person", "grafana", ["east", "east"]),
        ("person", "board", "g22"),
        ("person", "erp", "S22"),
        ("person", "title", "staff\n"),
        ("ticket", "task", "review"),
        ("ticket", "owner", "T02"),
        ("ticket", "end", "2026-12-16"),
        ("ticket", "start", "2026-12-16T00:00"),
        ("ticket", "approved", 1),
        ("ticket", "id", "W12"),
        ("job", "ceiling", ["A.view"]),
        ("job", "eligible", ["unknown"]),
        ("task", "rights", ["A.another"]),
        ("task", "rights", ["A.pool", "A.pool"]),
        ("task", "optional", ["A.self"]),
    ],
)
def test_invalid_batch_never_yields_a_partial_plan(where, key, value):
    r = load(ROSTER)
    p = r["people"][0]
    {
        "roster": r,
        "person": p,
        "ticket": p["tickets"][0],
        "job": r["jobs"][0],
        "task": r["tasks"][0],
    }[where][key] = value
    with pytest.raises(RosterError):
        forecast(r, MODEL)


@pytest.mark.parametrize(
    "change",
    [
        {"complete": False},
        {"confirmed_on": "2026-12-29"},
        {"odoo": ["own", "invoice", "AB"]},
        {"tickets": []},
    ],
)
def test_missing_evidence_and_finance_are_holds(change):
    r = load(ROSTER)
    r["people"][0].update(change)
    assert all(p["status"] == "hold" and not p["steps"] for p in calendar(r)["T01"])


def handoff(uid="T05"):
    return load(HANDOFFS / "approved.json"), load(ROSTER), load(HANDOFFS / (uid + ".json"))


def test_resume_only_the_unfinished_suffix():
    prior, now, proof = handoff()
    step = recheck(prior, now, proof, MODEL)
    assert step.status == "partial" and step.done == 1
    assert step.next_step == "退出华南查看团队"
    assert step.subject["id"] == "T05" and step.subject["board"] == "G25"
    assert step.target["system"] == "Grafana"
    assert step.target["state"] == proof["approval"]["route"][2]
    for work in (now["tasks"], now["jobs"], now["jobs"][0]["eligible"], now["tasks"][0]["rights"]):
        work.reverse()
    assert recheck(prior, now, proof, MODEL) == step
    plan = proof["approval"]["route"]
    current = proof["current"]
    latest = next(p for p in now["people"] if p["id"] == "T05")
    current.update(step=2, grafana=sources(plan[2][-1]), rights=list(MODEL[tuple(plan[2])]))
    latest["grafana"] = current["grafana"]
    proof["history"].append(deepcopy(current))
    finished = recheck(prior, now, proof, MODEL)
    assert finished.status == "complete" and finished.done == 2 and not finished.next_step
    current.update(
        step=0, odoo=plan[0][:3], grafana=sources(plan[0][-1]), rights=list(MODEL[tuple(plan[0])])
    )
    proof["history"] = []
    ready = recheck(prior, prior, proof, MODEL)
    assert ready.status == "ready" and ready.next_step == "公司范围改为华东"


@pytest.mark.parametrize("uid", ["T06", "T07"])
def test_new_duty_and_equivalent_grants_invalidate_the_old_route(uid):
    outcome = recheck(*handoff(uid), MODEL)
    assert outcome.status == "stale" and outcome.next_step is None
    if uid == "T07":
        assert "授权来源" in outcome.reason


@pytest.mark.parametrize(
    "problem",
    [
        "missing",
        "skipped",
        "old",
        "partial",
        "authority",
        "complete",
        "account",
        "effective",
        "job",
        "day",
        "worker",
        "route",
        "file",
    ],
)
def test_unsafe_resume_never_offers_an_action(problem):
    prior, now, proof = handoff()
    member = next(p for p in now["people"] if p["id"] == "T05")
    if problem == "missing":
        proof["history"] = []
    elif problem == "skipped":
        proof["history"][0]["step"] = 2
    elif problem == "old":
        proof["current"]["revision"] = True
    elif problem == "partial":
        proof["history"][0]["complete"] = 0
    elif problem == "authority":
        proof["approval"]["confirmed"] = 1
    elif problem == "complete":
        member["complete"] = False
    elif problem == "account":
        member["erp"] = "S98"
    elif problem == "effective":
        proof["current"]["rights"].append("A.peer")
    elif problem == "job":
        now["tasks"][0]["label"] = "另一个任务"
    elif problem == "day":
        now["as_of"] = "2026-12-31"
    elif problem == "worker":
        proof["history"][0]["id"] = "T07"
    elif problem == "route":
        proof["approval"]["route"][2][-1] = True
    elif problem == "file":
        del proof["approval"]
    outcome = recheck(prior, now, proof, MODEL)
    assert outcome.status in ("hold", "stale") and outcome.next_step is None


def test_dashboard_work_does_not_justify_an_erp_company_change():
    r = load(ROSTER)
    p = next(row for row in r["people"] if row["id"] == "T11")
    p["odoo"][2] = "AB"
    first, next_shift = calendar(r)["T11"]
    assert first["status"] == "match"
    assert first["before"]["state"][2] == "AB"
    assert next_shift["steps"][-1]["state"][2] == "A"
    p["odoo"][0] = "own"
    first = calendar(r)["T11"][0]
    assert first["status"] == "plan"
    assert all(s["state"][2] == "AB" for s in first["steps"])


@pytest.mark.parametrize("field", ["tickets", "erp", "board", "department", "job"])
def test_approval_is_bound_to_the_employee_and_duties(field):
    prior, now, proof = handoff()
    if field == "tickets":
        proof["approval"][field][0]["end"] = "2027-01-19"
    else:
        proof["approval"][field] = "another"
    out = recheck(prior, now, proof, MODEL)
    assert out.status == "hold" and out.target is None and out.subject is None
