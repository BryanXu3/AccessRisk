"""Joint removal must preserve already-covered requirements over the entire term."""

from __future__ import annotations

import json
from copy import deepcopy
from itertools import product

import pytest

from accessrisk.governance_batch import _inventory
from accessrisk.governance_intake import SEED
from accessrisk.joint_withdrawal import MAX_CANDIDATES, Ineligible, WithdrawalCatalog
from research.joint_withdrawal import oracle, run


@pytest.fixture(scope="module")
def catalog():
    return WithdrawalCatalog()


def _grant(source, role="orders", scope="east", end=30, start=-60):
    return {
        "source": source,
        "role": role,
        "via": "direct" if source % 2 else "group",
        "scope": scope,
        "start": start,
        "end": end,
    }


def _post(duty="track", end=30, region="east", kind="primary"):
    return {
        "kind": kind,
        "dept": "service",
        "job": "agent",
        "duty": duty,
        "region": region,
        "start": -60,
        "end": end,
    }


def _person(*grants, posts=None):
    return {
        "id": "S00001",
        "status": "active",
        "posts": [_post()] if posts is None else posts,
        "grants": list(grants),
        "logins": [],
        "events": [],
        "coverage": [
            {"system": s, "days": 60, "login_days": 60} for s in ("oms", "bi", "crm", "finance")
        ],
    }


def _parts(trial):
    return [(w["start"], w["end"], len(w["items"])) for w in trial["impact"]]


def test_membership_is_employee_local_and_logs_cannot_justify_removal(catalog):
    person = _person(_grant(1), _grant(2))
    coworker = _person(_grant(2)) | {"id": "S00002"}
    original = deepcopy((person, coworker))
    first, other = catalog.prepare(person), catalog.prepare(coworker)
    assert not first.simulate("S00001", [1])["impact"]
    assert not first.simulate("S00001", [2])["impact"]
    assert first.simulate("S00001", [2, 1])["lost_item_days"] == 180
    assert first.recommend("S00001")["remove"] == [1]
    assert first.recommend("S00001", [2])["remove"] == [2]
    assert first.recommend("S00001", [])["remove"] == []
    assert other.simulate("S00002", [2])["lost_item_days"] == 180
    with pytest.raises(ValueError, match="mismatch"):
        first.simulate("S00002", [2])
    with pytest.raises(ValueError, match="mismatch"):
        first.recommend("S00002")
    assert (person, coworker) == original
    changed = person | {"logins": [{"age": 0}], "events": [{"age": 0}], "action_idle": "idle"}
    assert catalog.prepare(changed).recommend("S00001") == first.recommend("S00001")


def test_later_loss_and_preexisting_gaps_share_an_atom_but_never_a_day(catalog):
    person = _person(
        _grant(1, end=9),
        _grant(2, end=9),
        _grant(3, "service", end=3),
        _grant(4, "service", scope="west"),
        _grant(5, end=0),
        posts=[_post("identity")],
    )
    review = catalog.prepare(person)
    assert review.sources == (1, 2, 3, 4)
    before = review.baseline()
    assert before["prior_item_days"] == 4 * 27 + 6 * 21
    assert not review.simulate(review.employee, [1])["impact"]
    assert not review.simulate(review.employee, [2])["impact"]
    result = review.simulate(review.employee, [1, 2])
    assert _parts(result) == [(3, 9, 6)]
    assert result["lost_item_days"] == 36
    assert _parts(review.simulate(review.employee, [1, 2, 3])) == [(0, 3, 4), (0, 9, 6)]
    assert review.baseline() == before


def test_authority_can_move_from_required_to_optional_then_outside(catalog):
    person = _person(
        _grant(1, "board", end=60),
        posts=[_post("settle"), _post("track", 10), _post("summary", 4)],
    )
    result = catalog.prepare(person).simulate(person["id"], [1])
    assert _parts(result) == [(0, 4, 3)]
    assert result["optional_lost_item_days"] == 3 * 6
    assert result["outside_removed_item_days"] == 3 * 20


def test_exact_uses_net_exposure_not_gross_overlap_and_respects_optional_policy(catalog):
    person = _person(_grant(1), _grant(2, "order_admin"), _grant(3, "order_admin"))
    review = catalog.prepare(person)
    assert all(not review.simulate(review.employee, [s])["impact"] for s in review.sources)
    assert all(
        review.simulate(review.employee, [s])["outside_removed_item_days"] == 0
        for s in review.sources
    )
    best = review.recommend(review.employee)
    assert best["remove"] == [2, 3]
    assert best["outside_removed_item_days"] == 6 * 30
    assert best["optional_lost_item_days"] == 3 * 30
    assert review.recommend(review.employee, preserve_optional=True)["remove"] == [1, 2]
    assert review.recommend(review.employee, [2, 3], preserve_optional=True)["remove"] == [2]
    person["grants"].reverse()
    assert catalog.prepare(person).recommend(review.employee) == best


def test_conflicts_are_regional_and_can_remain_despite_no_required_loss(catalog):
    person = _person(
        _grant(1, "checker", end=7),
        _grant(2, "maker", end=4),
        posts=[_post("verify", end=7)],
    )
    review = catalog.prepare(person)
    assert review.baseline()["conflict_region_days"] == 4
    assert review.recommend(review.employee)["remaining_conflict_region_days"] == 4
    first = review.recommend(review.employee, conflicts_first=True)
    assert first["remove"] == [2] and first["remaining_conflict_region_days"] == 0
    assert first["optional_lost_item_days"] == 12
    both = review.recommend(review.employee, preserve_optional=True, conflicts_first=True)
    assert both["remove"] == []
    person["grants"][1]["scope"] = "west"
    assert catalog.prepare(person).baseline()["conflict_region_days"] == 0


@pytest.mark.parametrize("selection", [[True], [1.0], ["1"], [1, 1], [0], [2], [3]])
def test_invalid_or_expired_selection_is_never_silently_dropped(catalog, selection):
    review = catalog.prepare(_person(_grant(1), _grant(2, end=0)))
    for method in (review.simulate, review.recommend):
        with pytest.raises(ValueError):
            method(review.employee, selection)


@pytest.mark.parametrize(
    ("record", "reason"),
    [
        (_person(_grant(1)) | {"status": "left"}, "left"),
        (_person(_grant(1), _grant(2, "legacy")), "unknown"),
        (_person(_grant(1, "unmapped")), "unknown"),
        (_person(_grant(1, end=0)), "no_grant"),
        (_person(_grant(1), posts=[]), "no_task"),
    ],
)
def test_ineligible_people_receive_no_recommendation(catalog, record, reason):
    with pytest.raises(Ineligible, match=reason):
        catalog.prepare(record)


def test_invalid_terms_source_identity_and_unbounded_search_are_rejected(catalog):
    for record in (
        _person(_grant(1, start=1)),
        _person(_grant(1), posts=[_post() | {"start": 1}]),
        _person(_grant(1, start=0, end=0)),
        _person(_grant(1), _grant(1)),
        _person(_grant(True)),
        _person(_grant(1) | {"via": "delete_group"}),
    ):
        with pytest.raises(ValueError):
            catalog.prepare(record)
    review = catalog.prepare(_person(*(_grant(i) for i in range(1, MAX_CANDIDATES + 2))))
    assert review.simulate(review.employee, review.sources)["lost_item_days"] == 180
    with pytest.raises(ValueError, match="Exact search"):
        review.recommend(review.employee)
    limited = review.recommend(review.employee, review.sources[:-1])
    assert limited["remove"] == list(review.sources[:-1])


def _replay(catalog, person):
    row = _inventory([person], SEED)["people"][0]
    review = catalog.prepare(row)
    trials, plans = run.compare(row, review)
    return person, catalog.policy_atoms, review.baseline(), trials, plans


def test_overlapping_post_and_scope_stress_against_calendar(catalog):
    checked = 0
    for a, b, c, region in product((1, 7, 30, 31), (1, 8, 30), (1, 7, 45), ("east", "west")):
        person = _person(
            _grant(1, "service", "all", a),
            _grant(2, "orders", region, b),
            _grant(3, "contacts", region, c),
            _grant(4, "orders", "east", 7),
            _grant(5, "legacy", end=0),
            posts=[_post("identity"), _post("identity", 7, region, "relief")],
        )
        checked += oracle.verify(*_replay(catalog, person))["subsets"]
    assert checked == 72 * 16


@pytest.mark.parametrize("fault", ["atom", "start", "outside", "prior", "selection"])
def test_oracle_rejects_tampering_even_when_day_zero_looks_unchanged(catalog, fault):
    data = _replay(catalog, _person(_grant(1, end=7), _grant(2, end=3)))
    _, _, baseline, trials, plans = data
    trial = trials[1,]
    if fault == "atom":
        trial["impact"][0]["items"][0] = 0
    if fault == "start":
        trial["impact"][0]["start"] += 1
    if fault == "outside":
        trial["outside_removed_item_days"] = 1
    if fault == "prior":
        baseline["prior"] = []
    if fault == "selection":
        plans["exact"] = trials[()]
    with pytest.raises(ValueError):
        oracle.verify(*data)


def test_cli_reports_noninclusive_dates_and_limits_recommendation_to_requested_ids(capsys):
    run.main(["--employee", "S02375", "--remove", "2", "1"])
    result = json.loads(capsys.readouterr().out)
    assert result["read_only"] and result["synthetic"]
    (window,) = result["requested"]["impact"]
    assert (window["from"], window["until_exclusive"]) == ("2027-01-27", "2027-02-11")
    assert len(window["atoms"]) == 3
    assert result["recommended"]["remove"] == [1]
    with pytest.raises(SystemExit, match="2"):
        run.main(["--remove", "1"])


def test_fixed_replay_including_post_hoc_tie_break_and_separate_counterexample():
    report = run.study()
    assert run.encode(report) == run.OUTPUT.read_bytes()
    assert report["cohort"]["eligible"] == 4501
    assert report["cohort"]["people_with_multiple_candidates"] == 880
    assert report["oracle"]["subsets"] == 16908
    methods = report["methods"]
    assert methods["merge"]["people_with_new_gaps"] == 813
    assert methods["merge"]["delayed_only"] == 3
    assert all(plan["lost_item_days"] == 0 for key, plan in methods.items() if key != "merge")
    assert report["differences_from_exact"]["exposure_tie"]["different_selection"] == 0
    assert methods["preserve_optional"]["optional_lost_item_days"] == 0
    assert methods["exact"]["outside_removed_item_days"] == 146377
    stress = report["hand_built_counterexample"]
    assert not stress["included_in_cohort"]
    assert stress["exposure_tie"]["outside_removed_item_days"] == 90
    assert stress["exact"]["outside_removed_item_days"] == 120
