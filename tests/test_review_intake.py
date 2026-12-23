"""Local code-only CSV review. All input mutations are confined to temporary copies."""

from __future__ import annotations

import json
import shutil
import subprocess
import sys
from copy import deepcopy
from pathlib import Path

import pytest

from accessrisk import review_intake as intake
from accessrisk.enterprise_fixture import DUTIES, PEOPLE, ROLES
from accessrisk.governance import dataset
from scripts.rehearse_access import SAMPLE

CLI = Path(__file__).resolve().parents[1] / "scripts/rehearse_access.py"


@pytest.fixture
def tables(tmp_path):
    return shutil.copytree(SAMPLE / "csv", tmp_path / "tables")


def _edit(tables, table, old, new):
    file = tables / f"{table}.csv"
    data = file.read_text()
    assert old in data
    file.write_text(data.replace(old, new, 1))


def _add(tables, table, row):
    with (tables / f"{table}.csv").open("a", encoding="utf-8") as out:
        out.write(row + "\n")


def _cases(report):
    return {r["id"]: r for r in report["cases"]}


def _run(*args):
    return subprocess.run(
        [sys.executable, str(CLI), *args], capture_output=True, text=True, check=False
    )


def test_report_sample_has_only_code_projections_and_no_events():
    original = deepcopy((PEOPLE, DUTIES, ROLES))
    report = intake.build_report(SAMPLE / "csv")
    assert intake.encode(report) == (SAMPLE / "report.json").read_bytes()
    assert report["synthetic"] and report["read_only"] and report["schema"] == "access-review/4"
    for case in report["cases"]:
        assert set(case["selected_areas"]) == {r["region"] for r in case["sets"]["selected"]}
    moved = _cases(report)["R011"]
    assert moved["scope"] == "home" and moved["region"] == "south"
    assert moved["selected_areas"] == ["east"]
    assert report["totals"] == {
        "people": 9,
        "cases": 11,
        "grants": 9,
        "active_grants": 9,
        "coverage": 13,
        "request": 5,
        "inventory": 6,
        "success": 9,
        "denied": 1,
        "login": 2,
        "unlinked": 0,
    }
    _, company = dataset()
    assert len(company["people"]) == 20 and (PEOPLE, DUTIES, ROLES) == original
    for version in ("policy_revision", "catalog_sha256", "as_of"):
        assert report[version] == company[version]

    def keys(obj):
        if isinstance(obj, dict):
            yield from obj.keys()
            for v in obj.values():
                yield from keys(v)
        elif isinstance(obj, list):
            for v in obj:
                yield from keys(v)

    assert set(keys(report)).isdisjoint(
        {"name", "audit", "events", "uses", "date", "evidence", "actor", "receipt", "kind"}
    )
    assert sum(report["decisions"].values()) == 11
    for row in report["cases"]:
        assert set(row["sets"]) == set(row["counts"])
        for key, values in row["sets"].items():
            assert sum(len(v["fields"]) for v in values) == row["counts"][key]
        for a in row["activity"]:
            assert set(a["sources"]) <= {g["id"] for g in row["grants"] if g["active"]}


def test_example_decisions_and_evidence():
    cases = _cases(intake.build_report(SAMPLE / "csv"))
    assert [r["decision"]["code"] for r in cases.values()] == [
        "narrow",
        "ready",
        "narrow",
        "ready",
        "check_term",
        "replace",
        "logs",
        "sod",
        "departed",
        "seasonal",
        "move",
    ]
    assert cases["R001"]["counts"]["outside_added"] == 51
    assert cases["R002"]["counts"]["outside_added"] == 0
    plans = cases["R003"]["facts"]["solution"]["plans"]
    assert [(p["roles"], p["extra"]) for p in plans] == [
        (["contacts", "orders"], 0),
        (["service"], 3),
    ]
    assert cases["R004"]["roles"] == ["contacts", "orders"]
    assert cases["R005"]["counts"]["residual"] == 6
    term = cases["R005"]["facts"]["term"]
    assert term["before"]["item_days"] == 540
    assert term["retained"]["item_days"] == 360
    assert term["retained"]["paths"] == [{"grant": "G020", "items": 6, "extra_days": 60}]
    assert cases["R005"]["activity"][0]["sources"] == ["G001", "G020"]
    denied = next(a for a in cases["R006"]["activity"] if a["action"] == "order_export")
    assert denied["denied"] == denied["last_login_days"] == 1
    assert denied["last_success_days"] is None and denied["usage"] == "dormant"
    assert cases["R007"]["facts"]["incomplete"]
    assert cases["R008"]["facts"]["conflicts"] == [["pay_submit", "pay_approve", "north"]]
    assert not cases["R009"]["facts"]["solution"]["plans"]
    assert all(r["threshold"] == 365 and r["usage"] == "used" for r in cases["R010"]["activity"])


def test_changing_all_four_tables_changes_real_decisions(tables):
    old = intake.build_report(tables)
    _edit(tables, "people", "P001,D01,J01,east,track", "P001,D01,J01,east,identity")
    _edit(tables, "grants", "G020,group,orders,east,-110,90", "G020,group,orders,east,-110,0")
    _edit(tables, "activity", "P004,denied,oms", "P004,success,oms")
    _edit(tables, "requests", "R003,request,P002,service", "R003,request,P002,orders|contacts")
    report = intake.build_report(tables)
    cases = _cases(report)
    assert old["input_sha256"] != report["input_sha256"]
    assert old["catalog_sha256"] == report["catalog_sha256"]
    assert cases["R002"]["decision"]["code"] == "missing"
    assert cases["R003"]["decision"]["code"] == "ready"
    assert cases["R005"]["counts"]["lost"] == 6
    assert cases["R005"]["counts"]["residual"] == 0
    assert cases["R006"]["decision"]["code"] == "investigate"


def test_reselection_includes_scope_and_term_mismatches_in_intake_totals(tables):
    _add(tables, "requests", "R012,request,P001,contacts,home,30,")
    _add(tables, "requests", "R013,request,P002,board,home,60,")
    report = intake.build_report(tables)
    cases = _cases(report)
    assert report["decisions"]["realign"] == 2
    assert cases["R012"]["counts"]["outside_after"] == 4
    assert cases["R013"]["counts"]["outside_after"] == 0 and cases["R013"]["facts"]["too_long"]
    for key in ("R012", "R013"):
        assert cases[key]["decision"]["code"] == "realign"
        assert cases[key]["counts"]["missing"] and cases[key]["facts"]["solution"]["plans"]


@pytest.mark.parametrize("age,decision", [(89, "investigate"), (90, "replace"), (243, "replace")])
def test_year_end_window_is_limited_to_local_standby_operations(tables, age, decision):
    _edit(tables, "grants", "checker,north,-390,45", "checker,all,-390,45")
    _add(tables, "grants", "P008,G002,direct,board,home,-390,45")
    _edit(tables, "requests", "P008,,home,0,G001", "P008,,home,0,G001|G002")
    _edit(tables, "activity", "pay_approve,north,173", "pay_approve,north,364")
    _edit(tables, "activity", "cash_reconcile,north,173", "cash_reconcile,north,365")
    _add(tables, "activity", f"P008,success,finance,cash_reconcile,west,{age}")
    _add(tables, "activity", "P008,success,finance,pay_approve,west,337")
    _add(tables, "activity", "P008,coverage,bi,,,400")
    _add(tables, "activity", "P008,success,bi,order_summary,north,90")
    case = _cases(intake.build_report(tables))["R010"]
    observed = {(a["action"], a["region"]): (a["threshold"], a["usage"]) for a in case["activity"]}
    assert observed["pay_approve", "north"] == (365, "used")
    assert observed["cash_reconcile", "north"] == (365, "dormant")
    assert observed["order_summary", "north"] == (90, "dormant")
    assert observed["pay_approve", "west"] == (90, "dormant")
    assert observed["cash_reconcile", "west"] == (90, "used" if age < 90 else "dormant")
    assert case["facts"]["recent_extra"] is (age < 90)
    assert case["decision"]["code"] == decision


def test_unordered_rows_bom_and_windows_line_endings_preserve_joins(tables):
    before = intake.build_report(tables)
    for file in tables.glob("*.csv"):
        header, *rows = file.read_text().splitlines()
        file.write_bytes(("\r\n".join([header, *reversed(rows)]) + "\r\n").encode("utf-8-sig"))
    after = intake.build_report(tables)
    assert before.pop("input_sha256") != after.pop("input_sha256")
    assert before == after


def test_no_activity_or_login_only_cannot_establish_inactivity(tables):
    file = tables / "activity.csv"
    file.write_text(file.read_text().splitlines()[0] + "\n")
    for login in (False, True):
        if login:
            _add(tables, "activity", "P004,login,oms,,,0")
        row = _cases(intake.build_report(tables))["R006"]
        assert row["decision"]["code"] == "logs"
        assert all(a["coverage_days"] == 0 and a["usage"] == "incomplete" for a in row["activity"])
        assert not row["facts"]["recent_extra"]


@pytest.mark.parametrize("end,unlinked", [(-150, 0), (-151, 1)])
def test_historical_evidence_must_be_part_of_current_continuous_grant(tables, end, unlinked):
    _add(tables, "grants", f"P004,G087,direct,order_admin,east,-210,{end}")
    _add(tables, "activity", "P004,success,oms,order_export,east,160")
    report = intake.build_report(tables)
    row = _cases(report)["R006"]
    assert row["unlinked"] == report["totals"]["unlinked"] == unlinked
    observed = next(a for a in row["activity"] if a["action"] == "order_export")
    assert observed["last_success_days"] == (None if unlinked else 160)
    assert observed["sources"] == ["G001"]


@pytest.mark.parametrize(
    "table,old,new",
    [
        ("people", "subject,department", "subject,unknown"),
        ("people", "P001,D01", "P000,D01"),
        ("people", "P002,D01", "P001,D01"),
        ("people", "P001,D01", "P001,plainText"),
        ("people", "P001,D01", "P001,=demo()"),
        ("people", "east,track,active", "central,track,active"),
        ("people", "east,track,active", "east,unknown,active"),
        ("people", "east,track,active", "east,track,left"),
        ("people", "active,180", "active,3651"),
        ("grants", "G001,direct", "G020,direct"),
        ("grants", "P003,G001", "P999,G001"),
        ("grants", "direct,orders", "direct,bad"),
        ("grants", "direct,orders", "ldap,orders"),
        ("grants", "home,-150,120", "home,1,120"),
        ("grants", "home,-150,120", "home,-150,-150"),
        ("grants", "home,-150,120", "home,-271,120"),
        ("grants", "home,-150,120", "home,-150,0"),
        ("activity", "P003,coverage", "P999,coverage"),
        ("activity", "P003,success,oms", "P003,success,crm"),
        ("activity", "P003,success,oms", "P003,login,oms"),
        ("activity", "P003,success,oms", "P003,allow,oms"),
        ("activity", "order_lookup,east,2", "bad,east,2"),
        ("activity", "order_lookup,east,2", "order_lookup,north,2"),
        ("activity", "order_lookup,east,2", "order_lookup,east,180"),
        ("activity", "P003,coverage,oms,,,180", "P003,coverage,oms,,,0"),
        ("activity", "P003,coverage,oms,,,180", "P003,coverage,oms,,,271"),
        ("activity", "P008,coverage,finance,,,400", "P008,coverage,finance,,,401"),
        ("activity", "P005,login,oms,,,0", "P005,login,oms,,,-1"),
        ("activity", "P005,login,oms,,,0", "P005,login,bad,,,0"),
        ("requests", "R002,request", "R001,request"),
        ("requests", "request,P001", "grant,P001"),
        ("requests", "request,P001", "request,P999"),
        ("requests", "order_admin,all,180", "bad,all,180"),
        ("requests", "order_admin,all,180", "orders|orders,all,180"),
        ("requests", "order_admin,all,180", "orders|board|service|maker|checker,all,180"),
        ("requests", "order_admin,all,180", "order_admin,all,366"),
        ("requests", "order_admin,all,180", "order_admin,all,001"),
        ("requests", "P003,,home,0,G001", "P003,,home,0,G010"),
        ("requests", "P003,,home,0,G001", "P003,,home,0,G001|G001"),
        ("requests", "P003,,home,0,G001", "P003,,all,0,G001"),
        ("requests", "P003,,home,0,G001", "P003,orders,home,0,G001"),
    ],
)
def test_invalid_rows_are_rejected_with_a_safe_location(tables, table, old, new):
    _edit(tables, table, old, new)
    with pytest.raises(intake.IntakeError, match=r"\.csv 第 \d+ 行") as exc:
        intake.build_report(tables)
    assert new not in str(exc.value) and str(tables) not in str(exc.value)


@pytest.mark.parametrize(
    "kind",
    [
        "missing",
        "link",
        "too_large",
        "too_many",
        "no_header",
        "empty",
        "bad_utf8",
        "unclosed",
        "incomplete",
        "duplicate",
        "multiline",
        "long",
    ],
)
def test_file_errors_and_limits(tables, kind):
    path = tables / "activity.csv"
    if kind == "missing":
        path.unlink()
    elif kind == "link":
        path.rename(tables / "copy.csv")
        path.symlink_to(tables / "copy.csv")
    elif kind == "too_large":
        path.write_bytes(b"x" * (intake.MAX_TABLE + 1))
    elif kind == "too_many":
        _add(tables, "activity", "\n" * 2049)
    elif kind == "no_header":
        path.write_bytes(b"")
    elif kind == "empty":
        path = tables / "people.csv"
        path.write_text(path.read_text().splitlines()[0] + "\n")
    elif kind == "bad_utf8":
        path.write_bytes(path.read_bytes() + b"\xff")
    else:
        _add(
            tables,
            "activity",
            {
                "unclosed": '"start',
                "incomplete": "P001,login",
                "duplicate": "P004,denied,oms,order_export,east,5",
                "multiline": '"a\nb"',
                "long": "x" * 513,
            }[kind],
        )
    with pytest.raises(intake.IntakeError):
        intake.build_report(tables)


def test_cli_defaults_custom_check_and_exclusive_write(tables, tmp_path):
    assert _run("--check").returncode == 0
    before = {p: p.read_bytes() for p in tables.iterdir()}
    assert _run("--input", tables, "--check").returncode == 0
    assert before == {p: p.read_bytes() for p in tables.iterdir()}
    target = tmp_path / "result.json"
    cmd = ("--input", tables, "--output", target)
    result = _run(*cmd)
    assert result.returncode == 0 and json.loads(result.stdout)["ok"]
    assert target.read_bytes() == (SAMPLE / "report.json").read_bytes()
    target.write_text("keep")
    assert _run(*cmd).returncode == 2 and target.read_text() == "keep"
    assert _run(*cmd, "--check").returncode == 2
    assert _run("--output", tmp_path / "other.json").returncode == 2


def test_cli_does_not_echo_rejected_input_or_create_a_partial_report(tables, tmp_path):
    _edit(tables, "people", "P001,D01", "P001,private_test_marker")
    target = tmp_path / "result.json"
    result = _run("--input", tables, "--output", target)
    assert result.returncode == 2 and not target.exists()
    assert "people.csv 第 2 行" in result.stderr
    assert "private_test_marker" not in result.stdout + result.stderr
    assert "Traceback" not in result.stderr


def test_report_size_is_strictly_less_than_one_mib():
    assert len(intake.encode({"x": "a" * (intake.MAX_REPORT - 10)})) == intake.MAX_REPORT - 1
    with pytest.raises(intake.IntakeError):
        intake.encode({"x": "a" * (intake.MAX_REPORT - 9)})


def test_boundary_case_without_existing_grants_and_with_extra_pseudonyms(tables):
    for name in ("grants", "activity"):
        path = tables / f"{name}.csv"
        path.write_text(path.read_text().splitlines()[0] + "\n")
    path = tables / "requests.csv"
    path.write_text(path.read_text().splitlines()[0] + "\nR999,request,P001,orders,home,30,\n")
    report = intake.build_report(tables)
    assert report["totals"]["people"] == 9 and report["totals"]["cases"] == 1
    assert report["totals"]["active_grants"] == 0
    assert report["cases"][0]["decision"]["code"] == "ready"


def test_source_limit_and_endpoints_are_enforced_in_the_caller_namespace(tables):
    for i in range(16):
        _add(tables, "grants", f"P001,G{i + 1:03d},group,board,west,-180,0")
    row = _cases(intake.build_report(tables))["R001"]
    assert len(row["grants"]) == 16 and not any(g["active"] for g in row["grants"])
    _add(tables, "grants", "P001,G017,group,board,west,0,1")
    with pytest.raises(intake.IntakeError, match="16"):
        intake.build_report(tables)


def test_absent_coverage_and_unexpected_success_are_located_without_guessing(tables):
    _add(tables, "activity", "P001,success,oms,order_lookup,east,0")
    with pytest.raises(intake.IntakeError, match="覆盖"):
        intake.build_report(tables)
    _add(tables, "activity", "P001,coverage,oms,,,1")
    with pytest.raises(intake.IntakeError, match="当日有效"):
        intake.build_report(tables)
    _add(tables, "grants", "P001,G009,direct,orders,home,0,1")
    row = _cases(intake.build_report(tables))["R001"]
    assert row["activity"][0]["usage"] == "used"
    assert row["activity"][0]["last_success_days"] == 0


def test_unverified_catalog_and_unlinked_denial_are_not_treated_as_verified_usage(tables):
    _add(tables, "grants", "P001,G006,group,legacy,home,-90,30")
    _add(tables, "activity", "P001,coverage,finance,,,20")
    _add(tables, "activity", "P001,denied,finance,pay_submit,north,19")
    report = intake.build_report(tables)
    row = _cases(report)["R001"]
    assert row["facts"]["unknown"] == ["legacy_export"] and row["decision"]["code"] == "unknown"
    assert report["totals"]["unlinked"] == row["unlinked"] == 1
    assert row["activity"][0]["denied"] == 0


def test_cli_rejects_alias_and_output_link_without_modifying_either(tables, tmp_path):
    target = tmp_path / "original.json"
    target.write_text("keep")
    link = tmp_path / "link.json"
    link.symlink_to(target)
    assert _run("--input", tables, "--output", link).returncode == 2
    assert target.read_text() == "keep" and link.is_symlink()
    directory = tmp_path / "alias"
    directory.symlink_to(tables, target_is_directory=True)
    assert _run("--input", directory, "--check").returncode == 2
    assert _run("--input", tables, "--output", tmp_path / "report.js").returncode == 2
