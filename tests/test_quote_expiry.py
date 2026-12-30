"""Temporary cover, other duties and interruption behavior in the local planner."""

from copy import deepcopy

import pytest

from accessrisk.quote_expiry import account, next_step, still_current
from accessrisk.term_review import RosterError
from research.blind_review.design import strict_json
from research.quote_scope.end.design import START, anchor, sheets
from research.quote_scope.end.run import FILES, checked, verify


@pytest.fixture(scope="module")
def lease():
    return anchor()


def test_measured_cases():
    data = checked()
    info = data["summary"]
    assert (info["done"], info["hold"], info["control"]) == (7, 2, 1)
    assert info["points"] == 23 and info["readback_visits"] == 26
    assert info["header_reads"] == info["line_reads"] == 156
    paths = data["paths"]
    assert paths["restore"]["track"][-1]["orders"]["read"] == ["A.self", "A.pool"]
    assert paths["restore"]["track"][-1]["dashboards"] == ["A.view"]
    assert paths["closed"]["track"][-1]["config"] == account("00", "A", 0)
    assert paths["resume"]["retry"]["authorized"] is True
    assert paths["refresh"]["retry"]["authorized"] is False
    assert paths["drift"]["retry"]["authorized"] is False


@pytest.mark.parametrize("name", ["closed", "report", "other", "before", "renewed"])
def test_repeating_a_finished_decision_never_offers_more_changes(lease, name):
    grant, _ = lease
    first, _ = sheets(*lease, name)

    def plan(state, previous=None):
        return next_step(grant, first, state, today=first["as_of"], previous=previous)

    initial = plan(START)
    state = START
    current = initial
    while current["status"] == "step":
        state = current["after"]
        current = plan(state, current)
    assert current["status"] == "done"
    assert plan(state) == current
    assert not still_current(initial, grant, first, state, today=first["as_of"])


def test_new_approval_between_systems_cancels_the_remaining_step(lease):
    grant, _ = lease
    first, latest = sheets(*lease, "refresh")
    today = first["as_of"]
    action = next_step(grant, first, START, today=today)
    mid = action["after"]
    pending = next_step(grant, first, mid, today=today, previous=action)
    assert pending["system"] == "Grafana"
    assert still_current(pending, grant, first, mid, today=today, previous=action)
    assert not still_current(pending, grant, latest, mid, today=today, previous=action)
    decided = next_step(grant, latest, mid, today=today, previous=action)
    assert decided["status"] == "done" and mid["mask"] == 2
    assert next_step(grant, first, mid, today=today)["why"] == "journal"
    assert not still_current(
        {**pending, "revision": True}, grant, first, mid, today=today, previous=action
    )
    # A different employee's valid, earlier journal cannot be the prefix for a new review.
    foreign = {**action, "grant": "d" * 64}
    assert next_step(grant, latest, mid, today=today, previous=foreign)["why"] == "journal"
    latest["revision"] = 1
    assert next_step(grant, latest, mid, today=today, previous=action)["why"] == "revision"


@pytest.mark.parametrize("why", ["approval", "binding", "outside", "lease", "drift"])
def test_hold_when_a_precondition_changes(lease, why):
    grant, _ = lease
    first, _ = sheets(*lease, "closed")
    state = START
    if why == "approval":
        first["confirmed"]["company"] = False
    if why == "binding":
        first["subject"] = "OTHER"
    if why == "outside":
        first["tickets"][-1].update(area="A", state="approved")
    if why == "lease":
        first["tickets"].pop(1)
    if why == "drift":
        state = account("02", "AB", 18)
    outcome = next_step(grant, first, state, today=first["as_of"])
    assert (outcome["status"], outcome["why"], outcome["after"]) == ("hold", why, None)


@pytest.mark.parametrize(
    "kind", ["date", "revision", "boolean", "grant", "duplicate", "mask", "malformed"]
)
def test_broken_evidence(lease, kind):
    grant, tickets = deepcopy(lease)
    sheet, _ = sheets(grant, tickets, "closed")
    state = dict(START)
    if kind == "date":
        sheet["as_of"] = "2027-02-31"
    if kind == "revision":
        sheet["revision"] = True
    if kind == "boolean":
        sheet["confirmed"]["workflow"] = 1
    if kind == "grant":
        grant["plan_sha256"] = "missing"
    if kind == "duplicate":
        sheet["tickets"].append(deepcopy(tickets[1]))
    if kind == "mask":
        state["mask"] = False
    if kind == "malformed":
        sheet["tickets"][-1]["task"] = []
    with pytest.raises(RosterError):
        next_step(grant, sheet, state, today=sheet["as_of"])


@pytest.mark.parametrize(
    "kind", ["track", "case", "rpc", "time", "retry", "line", "probe", "direction"]
)
def test_archive_contract(kind):
    data = strict_json(FILES[0])
    if kind == "track":
        data["cases"]["closed"]["track"].pop()
    if kind == "case":
        data["cases"].pop("renewed")
    if kind == "rpc":
        data["timings"]["rpc"]["read"] = 312.0
    if kind == "time":
        data["timings"]["total_ms"] = 1
    if kind == "retry":
        data["cases"]["refresh"]["retry"]["authorized"] = True
    if kind == "line":
        data["cases"]["report"]["track"][0]["lines"]["read"].clear()
    if kind == "probe":
        data["cases"]["closed"]["track"][-1]["probe"]["extra"] = True
    if kind == "direction":
        data["reverse"] = True
    with pytest.raises(ValueError):
        verify(data)
