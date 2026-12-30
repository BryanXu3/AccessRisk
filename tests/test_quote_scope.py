"""Admission and readback invariants for the twelve residual reviews."""

from copy import deepcopy
from itertools import pairwise

import pytest

from accessrisk.cross_review import conflicts
from accessrisk.quote_scope import (
    TIERS,
    check_package,
    coverage,
    proposals,
)
from accessrisk.term_review import RosterError
from research.blind_review.design import BOOK, DAY, MANIFEST, model, strict_json
from research.quote_scope.design import route, schedule
from research.quote_scope.measure import evaluate
from research.quote_scope.run import CAPTURES, checked


@pytest.fixture(scope="module")
def records():
    return {(x["id"], x["arm"]): x for x in schedule()}


def test_real_application_comparisons():
    summary = checked()["summary"]
    assert summary["checkpoints"] == 105
    assert summary["header_reads"] == summary["line_reads"] == 630
    assert summary["denied_updates"] == 132
    for arm, a in summary["arms"].items():
        assert (a["held_required"], a["excess_before"], a["gap_before"]) == (24, 35, 3)
        assert (a["gap"], a["excess"], a["resolved"]) == (
            (3, 3, 11) if arm == "fixed" else (0, 0, 12)
        )
        assert a["optional"] == (3 if arm == "keep" else 0)
        assert a["conflicts_before"] == 1 and a["conflicts"] == a["interruptions"] == 0


def test_same_input_for_every_arm(records):
    assert len(records) == 36
    for (uid, arm), row in records.items():
        p = row["plan"]
        other = records[uid, "fixed"]["plan"]
        for key in ("tickets", "input_sha256", "before", "allowed", "required"):
            assert p[key] == other[key]
        assert check_package(p, [], DAY) == p["owners"]
        path = route(row)
        required, allowed = set(p["required"]), set(p["allowed"])
        for start, end in pairwise(path):
            old = set(start["rights"])
            new = set(end["rights"])
            assert old & required <= new
            assert new - allowed <= old - allowed
            assert set(conflicts(new)) <= set(conflicts(old))
        if arm == "fixed" and uid == "HB6XF":
            assert len(path) == 1 and row["pending"] == ["company"]
        else:
            preserve = allowed & set(p["before"]["rights"]) if arm == "keep" else set()
            assert set(path[-1]["rights"]) == required | preserve


@pytest.mark.parametrize("arm,tier", [("expanded", "11"), ("keep", "12")])
def test_backup_eligibility(records, arm, tier):
    row = records["HXY3F", arm]
    assert row["plan"]["required"] == ["A.self", "B.self"]
    assert route(row)[-1]["sales"] == tier


def test_separation_first(records):
    path = route(records["RCQ7", "fixed"])
    assert [s["system"] for s in path] == ["start", "Grafana", "Odoo"]
    assert path[1]["sources"] == ["direct"]
    assert set(path[1]["rights"]) == set(path[0]["rights"]) - {"B.edit"}


def test_approval_cannot_be_reused(records):
    row = records["HB6XF", "expanded"]
    p = row["plan"]
    for owner in p["owners"]:
        for k, x in [
            ("subject", "LY38P"),
            ("until", DAY),
            ("issued", "2027-04-02"),
            ("proposal_sha256", "0" * 64),
            ("approved", False),
        ]:
            decisions = deepcopy(row["approvals"])
            r = next(r for r in decisions if r["owner"] == owner)
            if k == "until":
                r["issued"] = "2027-03-29"
            if k == "issued":
                r["until"] = "2027-04-06"
            r[k] = x
            assert check_package(p, decisions, DAY) == [owner]
    assert check_package(p, row["approvals"], "2027-04-01") == ["recompute"]
    altered = deepcopy(p)
    altered["actions"][-1]["companies"] = "A"
    with pytest.raises(RosterError):
        check_package(altered, row["approvals"], DAY)
    r = records["E2UNZ", "fixed"]
    assert check_package(records["E2UNZ", "keep"]["plan"], r["approvals"], DAY) == [
        "workflow",
        "dashboards",
    ]


@pytest.mark.parametrize(
    "key,value",
    [
        ("approved", 1),
        ("issuer", "HB6XF"),
        ("issuer", "desk-workflow"),
        ("reference", "expanded-HB6XF-workflow"),
        ("owner", "workflow"),
        ("unknown", False),
    ],
)
def test_approval_roles_are_distinct(records, key, value):
    r = deepcopy(records["HB6XF", "expanded"])
    r["approvals"][-1][key] = value
    with pytest.raises(RosterError):
        route(r)


def test_incomplete_manifest_is_not_a_new_role():
    book = strict_json(BOOK)
    next(r for r in book if r["id"] == "HB6XF")["receipts"].pop()
    out = proposals(book, strict_json(MANIFEST), model(), as_of=DAY)
    assert {"id": "HB6XF", "prior": "hold"} in out["outside"]
    assert len(out["proposals"]) == 11


def test_sixteen_read_scopes():
    assert len({coverage(t, "AB") for t in TIERS}) == 16
    for tier, firms in [("01", "A"), ("10", "B"), ("4", "AB"), (12, "A")]:
        with pytest.raises(RosterError):
            coverage(tier, firms)


@pytest.mark.parametrize(
    "issue",
    [
        "duplicates",
        "alias",
        "role",
        "list",
        "line",
        "directions",
        "denied",
        "rollback",
        "grid",
        "pending",
        "measurement",
        "time",
        "source",
        "body",
    ],
)
def test_archive_rejects_mixed_evidence(issue):
    data = strict_json(CAPTURES[0])
    events = data["observations"]
    end = events[-1]
    if issue == "duplicates":
        events.insert(2, deepcopy(events[1]))
    if issue == "alias":
        end["board"] = events[0]["board"]
    if issue == "role":
        end["sales"] = "all"
    if issue == "list":
        events[0]["orders"]["list"].pop()
    if issue == "line":
        end["lines"]["read"].clear()
    if issue == "directions":
        data["reverse"] = True
    if issue == "denied":
        end["denied_updates"].clear()
    if issue == "rollback":
        data["controls"]["rolled_back"]["orders"]["read"].pop()
    if issue == "grid":
        del data["controls"]["grid"]["01"]["B"]
    if issue == "pending":
        next(e["probe"] for e in events if e["probe"])["outcome"] = "hold"
    if issue == "measurement":
        data["timings"]["review_rpc"]["write"] -= 1
    if issue == "time":
        data["timings"]["total_ms"] = 1
    if issue == "source":
        data["source"]["grafana"] = "unverified"
    if issue == "body":
        data["schedule_sha256"] = "0" * 64
    with pytest.raises(ValueError):
        evaluate(data)


def test_invalid_interval_is_rejected(records):
    r = deepcopy(records["HB6XF", "expanded"])
    r["approvals"][0]["until"] = DAY
    with pytest.raises(RosterError, match="Invalid approval interval"):
        route(r)
