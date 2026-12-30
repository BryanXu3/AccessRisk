"""Conformance of the measured panel, the owner scope and its offline proposals."""

import stat
import subprocess
import sys
from copy import deepcopy

import pytest

from accessrisk.role_split import BOTH, NARROW, SALES, propose, select_roles
from accessrisk.term_intake import strict_json
from accessrisk.term_review import RosterError
from research.role_split.audit import HERE, OBSERVED, ROOT, WEB, model, roster, study, verify
from research.role_split.run import results


def cli(*args):
    return subprocess.run(
        [sys.executable, "-ISB", str(HERE / "run.py"), *args],
        cwd=ROOT,
        check=False,
        capture_output=True,
        text=True,
        timeout=30,
    )


@pytest.fixture
def panel():
    return roster(), strict_json(HERE / "panel.json"), model(), verify(strict_json(OBSERVED))[1]


def test_asset_reconstruction_and_joint_oracle():
    script, report = results(strict_json(OBSERVED))
    assert WEB.read_text(encoding="utf-8") == script
    assert strict_json(HERE / "results.json") == report
    assert (
        report["checkpoints"],
        report["searches"],
        report["individual_reads"],
        report["returned"],
        report["model_acl_checks"],
    ) == (11, 33, 594, 110, 132)
    assert report["joint_controls"] == {
        "panels": 216,
        "assignments": 13824,
        "feasible": 125,
        "hold": 91,
        "review": 98,
        "unchanged": 27,
        "bulk_feasible": 8,
        "replace_all_in_scope_feasible": 64,
    }


def test_membership_swap_and_checkpoint_costs(panel):
    visible, report = study(strict_json(OBSERVED))
    assert report == propose(*panel)
    first, bystander, optional = report["proposals"]
    assert first["to"] == ["narrow"] and first["kept"] == ["A.self"]
    assert first["model_acl_lost"] == ["write", "create"]
    assert first["removed"] == ["A.pool"] and not first["optional_removed"]
    assert all(r["method"] == "keep" for r in (bystander, optional))
    checkpoints = visible["stages"]
    assert checkpoints["bulk"][1]["missing"] == ["A.pool"]
    assert checkpoints["bulk"][2]["optional_dropped"] == ["A.pool"]
    assert not checkpoints["bulk"][2]["missing"]
    assert [p["outside_scope_change"] for p in checkpoints["bulk"]] == [False, True, True]
    assert checkpoints["add"][0]["extra"] == ["A.pool"]
    assert checkpoints["drop"][0]["missing"] == ["A.self"]
    assert checkpoints["drop"][0]["search_status"] == "model_denied"
    assert checkpoints["base"] == checkpoints["rolled_back"] == checkpoints["restored"]
    assert checkpoints["finish_drop"] == checkpoints["replace"] == checkpoints["finish_add"]
    for row in checkpoints["replace"]:
        assert not (row["missing"] or row["extra"] or row["outside_scope_change"])


@pytest.mark.parametrize(
    ("field", "value"),
    [
        ("id", "T13"),
        ("groups", ["narrow"]),
        ("search_status", "model_denied"),
        ("search_ids", [True, 2, 8, 14]),
        ("read_ids", [1, 2, 8, 14.0]),
        ("search_ids", [1, 2, 8, 8]),
        ("search_ids", [1, 2, 8, 15]),
        ("read_ids", [1, 8, 14]),
        ("read", ["A.self"]),
        ("search", ["A.self", "A.peer"]),
        ("operations", ["read"]),
        ("admin", "yes"),
    ],
)
def test_same_count_is_not_enough(field, value):
    data = strict_json(OBSERVED)
    data["states"][0]["people"][0][field] = value
    with pytest.raises(RosterError):
        verify(data)


@pytest.mark.parametrize(
    "change",
    [
        "source",
        "ledger",
        "row-type",
        "short",
        "extra",
        "step",
        "order",
        "missing",
        "rollback",
        "status",
    ],
)
def test_no_relabeling_states_or_empty_denials(change):
    data = strict_json(OBSERVED)
    stages = data["states"]
    if change == "source":
        data["source"]["odoo"] = "latest"
    elif change == "ledger":
        data["inventory"][1]["owner"] = "peer"
    elif change == "row-type":
        data["inventory"][0]["row"] = True
    elif change == "short":
        data["inventory"].pop()
    elif change == "extra":
        stages.append(stages[-1])
    elif change == "step":
        stages[3]["stage"] = "replace"
    elif change == "order":
        stages[2]["people"].reverse()
    elif change == "missing":
        stages[-1]["people"].pop()
    elif change == "rollback":
        stages[-2]["people"] = deepcopy(stages[-1]["people"])
    else:
        stages[6]["people"][0]["search_status"] = "ok"
    with pytest.raises(RosterError):
        verify(data)


@pytest.mark.parametrize(
    ("field", "value"),
    [
        ("id", "t12"),
        ("erp", "S34"),
        ("revision", True),
        ("revision", 2),
        ("in_scope", 1),
        ("read_only_confirmed", "false"),
        ("tickets", []),
        ("job", "报价复核员"),
        ("department", "内控部"),
        ("allowed", ["A.self", "A.pool"]),
        ("required", ["A.pool"]),
        ("extra", False),
    ],
)
def test_owner_scope_must_match_active_snapshot(panel, field, value):
    panel[1]["members"][0][field] = value
    with pytest.raises(RosterError):
        propose(*panel)


@pytest.mark.parametrize(
    "change",
    [
        "roster",
        "scope",
        "old",
        "missing",
        "scope_dupe",
        "future",
        "account",
        "finance",
        "expired",
        "renewal",
        "catalog",
    ],
)
def test_unrelated_identity_and_duty_changes_stop_the_entire_batch(panel, change):
    current, owners, _, catalog = panel
    person = current["people"][-1]
    if change == "roster":
        current["people"].pop()
    elif change == "scope":
        owners["members"].pop()
    elif change == "old":
        person["confirmed_on"] = "2026-12-29"
    elif change == "missing":
        person["complete"] = False
    elif change == "scope_dupe":
        owners["members"].append(owners["members"][-1])
    elif change == "future":
        owners["as_of"] = "2026-12-31"
    elif change == "account":
        person["erp"] = "s32"
    elif change == "finance":
        person["odoo"][1] = "invoice"
    elif change == "expired":
        person["tickets"][0]["end"] = current["as_of"]
    elif change == "renewal":
        person["tickets"][0]["id"] = "NEW"
    elif change == "catalog":
        catalog[BOTH] = catalog[NARROW]
    with pytest.raises(RosterError):
        propose(*panel)


@pytest.mark.parametrize(
    ("condition", "reason"),
    [("read_only_confirmed", "confirm_other_duties"), ("in_scope", "outside_scope")],
)
def test_no_partial_review_if_one_subject_is_blocked(panel, condition, reason):
    panel[1]["members"][0][condition] = False
    report = propose(*panel)
    assert report["status"] == "hold" and report["issues"] == [{"id": "T12", "reason": reason}]
    assert not report["proposals"]


def test_optional_removal_requires_a_distinct_owner_decision(panel):
    panel[1]["members"][2]["in_scope"] = True
    assert propose(*panel)["proposals"][2]["to"] == ["sales"]
    panel[1]["members"][2]["read_only_confirmed"] = True
    changed = propose(*panel)["proposals"][2]
    assert changed["to"] == ["narrow"] and changed["optional_removed"] == ["A.pool"]
    panel[1]["members"][1].update(in_scope=True, read_only_confirmed=True)
    assert propose(*panel)["proposals"][1]["to"] == ["sales"]
    expected = propose(*panel)
    panel[0]["people"].reverse()
    panel[1]["members"].reverse()
    for p in panel[0]["people"]:
        p["tickets"].reverse()
    assert propose(*panel) == expected


def test_outside_stocked_rows_require_redesign(panel):
    person = {
        "id": "test",
        "erp": "actor",
        "required": ["A.self", "A.peer"],
        "allowed": ["A.self", "A.peer"],
        "in_scope": True,
        "read_only_confirmed": True,
    }
    answer = select_roles([person], panel[-1])
    assert (answer["status"], answer["issues"][0]["reason"]) == ("hold", "no_matching_read_role")
    panel[-1].pop(SALES)
    with pytest.raises(RosterError):
        select_roles([person], panel[-1])


def test_hundred_bound_accounts(panel):
    workload, scope = panel[:2]
    template, member = workload["people"][0], scope["members"][0]
    workload["people"], scope["members"] = [], []
    for i in range(100):
        new = deepcopy(template)
        new.update(id=f"P{i}", erp=f"ERP{i}", board=f"B{i}")
        new["tickets"][0].update(id=f"W{i}", owner=new["id"])
        workload["people"].append(new)
        scope["members"].insert(0, dict(member, id=new["id"], erp=new["erp"], tickets=[f"W{i}"]))
    output = propose(*panel)
    assert len(output["proposals"]) == 100 and all(
        row["to"] == ["narrow"] for row in output["proposals"]
    )
    scope["members"][1]["read_only_confirmed"] = False
    assert propose(*panel)["proposals"] == []


def test_private_paths_and_failure_isolation(tmp_path):
    source, output = tmp_path / "new", tmp_path / "scope-result.json"
    assert cli("--example", source).returncode == 0
    assert cli("--example", source).returncode == 2
    roster_path, scope = source / "roster.json", source / "scope.json"
    args = ("--input", roster_path, "--scope", scope, "--output")
    for forbidden in [ROOT / "web/should-not-write.json", tmp_path / "archive.html"]:
        assert cli(*args, forbidden).returncode == 2
        assert not forbidden.exists()
    assert cli("--input", roster_path, "--scope", scope).returncode == 2
    assert cli("--build", "--output", output).returncode == 2
    result = cli(*args, output)
    assert result.returncode == 0 and "T12" not in result.stdout
    assert stat.S_IMODE(output.stat().st_mode) == 0o600
    assert strict_json(output) == strict_json(HERE / "results.json")["panel_plan"]
    previous = output.read_bytes()
    assert cli(*args, output).returncode == 2 and output.read_bytes() == previous
    link = tmp_path / "alias.json"
    link.symlink_to(output)
    assert cli(*args, link).returncode == 2 and output.read_bytes() == previous
    fail = tmp_path / "new.json"
    scope.write_text('{"id":"PSEUDO893","id":"again"}', encoding="utf-8")
    result = cli(*args, fail)
    assert result.returncode == 2 and "PSEUDO893" not in result.stderr and not fail.exists()
    assert cli("--check").returncode == 0
    assert cli("--compare", OBSERVED).returncode == 0
