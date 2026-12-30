"""The terminal grants alone cannot establish a safe sequence of changes."""

from copy import deepcopy

import pytest

from accessrisk.term_review import RosterError
from research.blind_review.design import DAY, strict_json
from research.quote_scope.combined.design import CONTROL, cohort, pending, route
from research.quote_scope.combined.measure import score, verify
from research.quote_scope.combined.run import FILES, checked, derive
from research.quote_scope.measure import labels


@pytest.fixture(scope="module")
def report():
    return checked()


@pytest.fixture(scope="module")
def pair():
    return {r["arm"]: r for r in cohort() if r["id"] == CONTROL}


def test_same_account_preserves_three_duties(report):
    total = report["summary"]
    assert (total["employees"], total["accounts_per_system"]) == (12, 13)
    assert (total["bounded_checkpoints"], total["control_checkpoints"]) == (36, 5)
    assert total["checkpoints"] == 41
    assert total["start_regions"] == total["retained_regions"] == 21
    assert total["terminal_exact"] == total["path_exact"] == 12
    assert total["matched_quote_paths"] == total["matched_contact_endpoints"] == 12
    assert total["actions"] == 24 and total["erp_changes"] == total["board_changes"] == 12
    assert total["lost_required"] == total["held"] == 0
    assert total["excess_read"] == total["excess_edit"] == 0
    assert total["missing_read"] == total["missing_edit"] == 0
    assert total["header_reads"] == total["line_reads"] == 246
    assert total["directory_reads"] == total["edit_attempts"] == total["dashboard_gets"] == 82
    assert total["dashboard_saves_attempted"] == 43
    assert total["visible_changes"] == 10 and total["denied_updates"] == 54
    cards = [*report["people"].values(), report["control"]]
    assert all(len({card[k] for card in cards}) == 13 for k in ("erp", "board"))
    for card in report["people"].values():
        for idx, step in enumerate(card["steps"]):
            assert step["step"] == idx
            assert step["orders"] == step["lines"]
            assert step["read"] == step["edit"] == card["directory"]
            for zone in "AB":
                expected = f"{card['erp']}-{idx}" if zone in step["edit"] else "initial"
                assert step["refs"][zone] == expected


def test_late_ceiling_closes_access_but_keeps_the_earlier_edit(report):
    bounded = report["people"][CONTROL]
    late = report["control"]
    assert late["id"] == CONTROL and late["arm"] == "delayed"
    assert bounded["terminal_exact"] and late["terminal_exact"]
    assert bounded["path_exact"] and not late["path_exact"] and not late["held"]
    early, control = bounded["steps"], late["steps"]
    assert [e["system"] for e in early] == ["start", "Odoo", "Grafana", "Grafana"]
    assert [e["system"] for e in control] == ["start", "Odoo", "Odoo", "Grafana", "Grafana"]
    assert all(e["refs"]["B"] == "initial" for e in early)
    assert [e["ceiling"] for e in control] == [False, False, True, True, True]
    assert control[1]["excess_read"] == control[1]["excess_edit"] == ["B"]
    assert all(e["read"] == e["edit"] == ["A"] for i, e in enumerate(control) if i != 1)
    assert [e["refs"]["B"] for e in control] == ["initial"] + [late["erp"] + "-1"] * 4
    for a, b in zip(early, [control[0], *control[2:]], strict=True):
        for k in (
            "sales",
            "companies",
            "sources",
            "ceiling",
            "orders",
            "lines",
            "dashboards",
            "read",
            "edit",
        ):
            assert a[k] == b[k]


@pytest.mark.parametrize(
    ("field", "value"),
    [
        ("approved", False),
        ("approved", 1),
        ("subject", "RCQ7"),
        ("erp", "ODHB6XF"),
        ("board", "GDHB6XF"),
        ("proposal_sha256", "0" * 64),
        ("regions", "AB"),
        ("ceiling", False),
        ("issuer", "desk-company"),
        ("until", DAY),
    ],
)
def test_independent_directory_signoff_binds_the_exact_change(pair, field, value):
    row = deepcopy(pair["bounded"])
    row["directory_approval"][field] = value
    assert pending(row) == ["directory"]
    assert [s["system"] for s in route(row)] == ["start"]


def test_missing_approval_holds_both_systems_and_preserves_unresolved_work(pair):
    row = deepcopy(pair["bounded"])
    del row["directory_approval"]
    assert pending(row) == ["directory"] and len(route(row)) == 1
    start = next(e for e in strict_json(FILES[0])["observations"] if e["erp"] == row["erp"])
    card = score(row, [start], labels()[CONTROL])
    assert card["held"] and not card["path_exact"] and not card["terminal_exact"]
    assert card["steps"][0]["gaps"] == ["B.self", "B.pool", "B.view"]
    assert card["steps"][0]["excess"] == ["A.self", "A.pool", "A.view"]
    row = deepcopy(pair["bounded"])
    row["approvals"] = [a for a in row["approvals"] if a["owner"] != "company"]
    assert pending(row) == ["company"] and len(route(row)) == 1


def test_directory_issuer_cannot_approve_the_workflow_too(pair):
    row = deepcopy(pair["bounded"])
    row["approvals"][0]["issuer"] = row["directory_approval"]["issuer"]
    with pytest.raises(RosterError, match="independent"):
        route(row)


@pytest.mark.parametrize("change", ["account", "regions", "destination"])
def test_directory_patch_must_still_match_the_work_order(pair, change):
    row = deepcopy(pair["bounded"])
    if change == "account":
        row["person"]["account"] = pair["delayed"]["erp"]
    elif change == "regions":
        row["person"]["directory"] = "AB"
    else:
        row["person"]["to"]["sales"] = "11"
    with pytest.raises(RosterError, match="patch"):
        route(row)


def test_both_orders_mandatory():
    with pytest.raises(RosterError):
        derive((FILES[0], FILES[0]))
    with pytest.raises(RosterError):
        derive(FILES[::-1])


@pytest.mark.parametrize(
    "defect",
    [
        "omitted",
        "duplicate",
        "extra",
        "out_of_order",
        "alias",
        "other_erp",
        "tier",
        "bad_line",
        "extra_key",
        "wrong_guard",
        "lost_role",
        "missing_zone",
        "repeat_zone",
        "list",
        "silent_edit",
        "reset_after_denial",
        "barrier",
        "counts",
        "elapsed",
        "build",
        "plan",
    ],
)
def test_missing_misbound_or_inconsistent_observations_fail(defect):
    raw = strict_json(FILES[0])
    events = raw["observations"]
    late = [e for e in events if e["arm"] == "delayed"]
    if defect == "omitted":
        events.pop()
    elif defect == "duplicate":
        events[1] = deepcopy(events[0])
    elif defect == "extra":
        events.append(deepcopy(events[-1]))
    elif defect == "out_of_order":
        events.reverse()
    elif defect == "alias":
        late[0]["board"] = events[0]["board"]
    elif defect == "other_erp":
        late[1]["erp"] = "OBHB6XF"
    elif defect == "tier":
        late[1]["sales"] = "00"
    elif defect == "bad_line":
        late[2]["lines"]["read"].pop()
    elif defect == "extra_key":
        late[1]["override"] = True
    elif defect == "wrong_guard":
        late[1]["ceiling"] = True
    elif defect == "lost_role":
        late[0]["directory_role"] = False
    elif defect == "missing_zone":
        del late[1]["refs"]["B"]
    elif defect == "repeat_zone":
        late[0]["directory"]["edit"].append("A")
    elif defect == "list":
        late[1]["directory"]["list"].pop()
    elif defect == "silent_edit":
        late[1]["directory"]["edit"].pop()
    elif defect == "reset_after_denial":
        late[2]["refs"]["B"] = "initial"
    elif defect == "barrier":
        late[-1]["probe"]["samples"].pop()
    elif defect == "counts":
        raw["timings"]["rpc"]["write"] -= 1
    elif defect == "elapsed":
        raw["timings"]["total_ms"] = 1
    elif defect == "build":
        raw["source"]["directory"] = {}
    elif defect == "plan":
        raw["design"] = "0" * 64
    with pytest.raises(ValueError):
        verify(raw)


def test_a_consistent_contact_deviation_is_scored_even_if_the_endpoint_matches():
    raw = strict_json(FILES[0])
    middle = next(e for e in raw["observations"] if e["erp"] == "OBHB6XF" and e["step"] == 1)
    for k in ("list", "read"):
        middle["directory"][k].append("B")
    result, _ = verify(raw)
    assert result["summary"]["excess_read"] == 1
    assert result["summary"]["terminal_exact"] == 12
    assert result["summary"]["path_exact"] == 11
    assert not result["people"][CONTROL]["path_exact"]
