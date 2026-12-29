"""The approval input and the permissions observed after each change are independent."""

from collections import Counter
from itertools import pairwise

import pytest

from accessrisk.cross_review import adjacent, conflicts, review, search
from research.paired_review.study import (
    FIXTURE,
    RESULTS,
    WEB,
    load,
    model_for,
    plan,
    verify_run,
    web,
)


@pytest.fixture(scope="module")
def model():
    return model_for(load(RESULTS)["calibration"])


def test_real_replay():
    record = load(RESULTS)
    result = verify_run(record)
    assert WEB.read_text() == web(result)
    assert result["stats"]["checked"] == 23
    cases = result["cases"]
    assert Counter(r["status"] for r in cases) == {"plan": 6, "match": 1, "blocked": 2, "hold": 1}
    assert cases[1]["comparison"] == {"conflict_steps": 2, "total_steps": 3}
    assert all(not p["conflicts"] for p in cases[1]["steps"])
    assert record["erp_first"][-1]["state"] == cases[1]["steps"][-1]["state"]
    assert ["B.view" in p["rights"] for p in cases[0]["steps"]] == [True, True, False, False]
    assert cases[-1]["before"]["rights"] == cases[-1]["steps"][0]["rights"]
    assert cases[-1]["steps"][0]["state"][-1] == 3
    assert cases[8]["steps"][0]["state"][:2] == ["own", "none"]


@pytest.mark.parametrize(
    "defect",
    [
        "collision",
        "stale",
        "missing",
        "wrong_department",
        "wrong_job",
        "revoked",
        "future",
        "expired",
        "owner",
        "no_task",
        "unauthorized",
        "duplicate_job",
        "ceiling",
        "role",
        "grant",
        "duplicate_source",
        "wrong_type",
    ],
)
def test_ambiguous_input_never_generates_actions(model, defect):
    fixture = load(FIXTURE)
    row = fixture["people"][0]
    ticket = row["ticket"]
    match defect:
        case "collision":
            row["board"] = "g02"
        case "stale":
            row["confirmed_on"] = "2026-12-28"
        case "missing":
            row.pop("erp")
        case "wrong_department":
            row["department"] = "内部测试"
        case "wrong_job":
            row["job"] = "未定义"
        case "revoked":
            ticket["approved"] = False
        case "future":
            ticket["from"] = "2026-12-30"
        case "expired":
            ticket["until"] = fixture["as_of"]
        case "owner":
            ticket["owner"] = "E02"
        case "no_task":
            ticket["tasks"] = []
        case "unauthorized":
            ticket["tasks"] = ["复核华东全组报价"]
        case "duplicate_job":
            fixture["jobs"].append(fixture["jobs"][0])
        case "ceiling":
            fixture["jobs"][0]["ceiling"] = ["A.view"]
        case "role":
            row["odoo"][1] = "unknown"
        case "grant":
            row["grafana"] = ["other"]
        case "duplicate_source":
            row["grafana"] = ["south", "south"]
        case "wrong_type":
            ticket["approved"] = 1
    rows = review(fixture, model)
    assert rows[0]["status"] == "hold" and rows[0]["before"] is None and not rows[0]["steps"]
    if defect == "collision":
        assert rows[1]["status"] == "hold"


@pytest.mark.parametrize(
    "defect",
    [
        "dropped",
        "swapped",
        "subject",
        "grant",
        "list",
        "direct",
        "boards",
        "control",
        "calibration",
        "instant",
        "status",
    ],
)
def test_incomplete_or_wrong_observation_rejected(defect):
    record = load(RESULTS)
    first = record["observed"][0]
    match defect:
        case "dropped":
            record["observed"].pop()
        case "swapped":
            record["observed"].reverse()
        case "subject":
            first["accounts"][0] = "S10"
        case "grant":
            first["sources"].pop()
        case "list":
            first["list"] = []
        case "direct":
            first["read"] = []
        case "boards":
            first["boards"] = []
        case "control":
            record["erp_first"].pop()
        case "calibration":
            record["calibration"].pop()
        case "instant":
            record["immediate_search"][0]["get"]["A"] = 500
        case "status":
            first["status"] = "unavailable"
    with pytest.raises(ValueError):
        verify_run(record)


def test_private_even_when_identical():
    rows = plan(load(FIXTURE), load(RESULTS)["calibration"])["cases"]
    assert not any(p["verified"] for r in rows if r["before"] for p in [r["before"], *r["steps"]])


def test_new_ticket_and_optional_rights(model):
    fixture = load(FIXTURE)
    row = fixture["people"][7]
    row["ticket"]["tasks"] = ["查看华东销售看板"]
    r = review(fixture, model)[7]
    assert r["required"] == ["A.view"]
    assert r["steps"][-1]["rights"] == ["A.view"]
    assert r["steps"][-1]["verified"] is False
    assert all(n[1] == "invoice" for n in adjacent(("own", "invoice", "A", 0), False))


def test_shortest_feasible_paths_against_all_endpoints(model):
    # Enumerate all 576 potential goals and compute a lower bound on any action sequence.
    # A path reaching that bound is optimal even without the intermediate safety predicates.
    for row in review(load(FIXTURE), model):
        if not row["before"]:
            continue
        a = tuple(row["before"]["state"])
        req, allowed = set(row["required"]), set(row["allowed"])

        def criterion(b, a=a, req=req):
            s, f, c, m = b
            count = (s != "none") + (f != "none") + (c == "AB") + m.bit_count()
            distance = (
                sum(x != y for x, y in zip(a[:3], b[:3], strict=True)) + (a[3] ^ m).bit_count()
            )
            return (len(model[b] - req), count, distance)

        goals = [
            b
            for b, rights in model.items()
            if req <= rights <= allowed
            and not conflicts(rights)
            and (b[1] == a[1] or (b[1] == "none" and row["tasks"] == ["职责交回"]))
            and not (b[-1] & 16 and not a[-1] & 16)
        ]
        if not goals:
            assert row["status"] == "blocked"
            continue
        path = [a] + [tuple(p["state"]) for p in row["steps"]]
        assert path[-1] in goals
        assert criterion(path[-1]) == min(map(criterion, goals))
        assert len(path) - 1 == criterion(path[-1])[-1]
        for old, new in pairwise(path):
            assert model[old] & req <= model[new]
            assert model[new] - allowed <= model[old] - allowed
            assert set(conflicts(model[new])) <= set(conflicts(model[old]))


def test_no_access_is_not_inferred_from_a_missing_role(model):
    assert search(model, ("own", "none", "A", 0), {"A.self"}, {"A.self"}) is None


def test_mapping_is_not_an_ordered_role_tuple(model):
    doc = load(FIXTURE)
    doc["people"][0]["odoo"] = {"own": False, "none": False, "AB": False}
    assert review(doc, model)[0]["status"] == "hold"


@pytest.mark.parametrize("field", ["step", "ms", "mask", "read", "timings", "apply_ms"])
def test_counts_must_be_numeric_and_complete(field):
    r = load(RESULTS)
    if field == "timings":
        r.pop(field)
    elif field == "read":
        r["timings"][field] -= 1
    elif field == "mask":
        r["observed"][3]["state"][-1] = False
    elif field == "apply_ms":
        r["observed"][0].pop(field)
    else:
        r["observed"][0][field] = field == "ms"
    with pytest.raises(ValueError):
        verify_run(r)


def test_extra_erp_observations_cannot_replace_the_calibration(monkeypatch):
    from research.paired_review import study

    evidence = load(study.EVIDENCE)
    evidence["transitions"][-1]["extra"] = {
        "state": ["none", "readonly", "A"],
        "read": ["A.self", "A.pool"],
    }
    monkeypatch.setattr(study, "load", lambda path: evidence)
    with pytest.raises(ValueError, match="Unexpected transition keys"):
        model_for(load(RESULTS)["calibration"])
