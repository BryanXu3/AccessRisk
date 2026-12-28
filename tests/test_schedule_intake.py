"""Offline schedule checks operate only on the bundled sample and temporary fixtures."""

import csv
import json
import os
import shutil
import subprocess
import sys
from datetime import date, timedelta
from pathlib import Path

import pytest

from accessrisk import schedule_intake as intake
from accessrisk.enterprise_fixture import day
from accessrisk.frontier_withdrawal import solve
from accessrisk.withdrawal_calendar import WithdrawalCalendar
from research.withdrawal_calendar.compact.order.fixtures import rotating_desks

ROOT = Path(__file__).resolve().parents[1]
SAMPLE = ROOT / "examples/schedule-review"
CLI = ROOT / "scripts/review_schedule.py"
ANCHOR = "2026-12-13"
DUTY = "P001,active,summary,east,2026-12-13,2026-12-18"
GRANT = "P001,1,group,board,east,2026-12-13,2026-12-18,candidate"


def files(root, duties=(DUTY,), grants=(GRANT,)):
    folder = root / "PrivateFolder"
    folder.mkdir(exist_ok=True)
    for name, rows in (("duties", duties), ("grants", grants)):
        header = intake.TABLES[name][0].replace(" ", ",")
        (folder / (name + ".csv")).write_text("\n".join((header, *rows)) + "\n")
    return folder


def cli(*args):
    return subprocess.run(
        [sys.executable, "-ISB", str(CLI), *args],
        capture_output=True,
        text=True,
        check=False,
        timeout=15,
    )


def report(folder, **flags):
    return intake.build_report(folder, as_of=ANCHOR, **flags)


def test_default_replay_does_not_rewrite_inputs_or_send_rows():
    inputs = SAMPLE / "csv"
    before = {p.name: p.read_bytes() for p in inputs.iterdir()}
    saved = (SAMPLE / "report.json").read_bytes()
    result = report(inputs)
    assert intake.encode(result) == saved
    assert result["read_only"] and result["schema"] == "schedule-review/1"
    assert result["totals"] == {"employees": 3, "exact": 3, "unavailable": 0, "limit": 0}
    first, future, rotation = result["employees"]
    assert [first["id"], future["id"], rotation["id"]] == ["P001", "P003", "P008"]
    assert first["fixed"] == [3] and first["recommended"]["remove"] == [1]
    assert first["optimal_count"] == "2" and first["clipped"] == {"duties": 0, "grants": 2}
    assert future["candidates"] == [1] and future["excluded"] == [3, 4]
    assert future["fixed"] == future["held_for_future"] == [2]
    assert future["prior_item_days"] == 6 and future["recommended"]["remove"] == []
    assert rotation["optimal_count"] == "1" and rotation["feasible_count"] == "156250000"
    assert b"order_admin" not in saved and b"direct" not in saved
    assert cli("--check").returncode == 0
    preview = cli(str(inputs), "--as-of", ANCHOR)
    assert preview.returncode == 0 and preview.stdout.encode() == saved and not preview.stderr
    assert {p.name: p.read_bytes() for p in inputs.iterdir()} == before


def test_rotation_tables_match_the_original_fifty_four_sources_and_every_window():
    original = rotating_desks()

    def rows(name, fields):
        with (SAMPLE / "csv" / (name + ".csv")).open() as stream:
            return sorted(
                tuple(row[k] for k in fields) + (row["start"], row["until_exclusive"])
                for row in csv.DictReader(stream)
                if row["subject"] == "P008"
            )

    for name, key, fields in (
        ("duties", "posts", ("duty", "region")),
        ("grants", "grants", ("source", "via", "role", "scope")),
    ):
        assert rows(name, fields) == sorted(
            tuple(str(row[k]) for k in fields) + (day(row["start"]), day(row["end"]))
            for row in original[key]
        )


@pytest.mark.parametrize("preserve_optional", [False, True])
@pytest.mark.parametrize("conflicts_first", [False, True])
def test_real_rotation_costs_and_conflict_dates(preserve_optional, conflicts_first):
    flags = {"preserve_optional": preserve_optional, "conflicts_first": conflicts_first}
    review = WithdrawalCalendar().prepare(rotating_desks())
    expected = solve(review, "D08", order="min_open", max_states=1024, **flags)
    row = report(SAMPLE / "csv", **flags)["employees"][2]
    assert row["stats"] == expected["stats"]
    assert row["feasible_count"] == str(expected["feasible_count"])
    assert row["prior_item_days"] == 4
    assert row["prior"][0]["from"] == "2026-12-26"
    assert row["prior"][0]["until_exclusive"] == "2026-12-27"
    assert {a[2] for a in row["prior"][0]["atoms"]} == {"north"}
    trial = row["recommended"]
    assert 16 in trial["keep"] and trial["lost_item_days"] == 0
    assert trial["remove"] == expected["recommended"]["remove"]
    assert trial["outside_removed_item_days"] == (60 if preserve_optional else 84)
    cleared = conflicts_first and not preserve_optional
    assert trial["optional_lost_item_days"] == (0 if preserve_optional else 51 if cleared else 12)
    assert trial["remaining_conflicts"] == ([] if cleared else row["conflicts"])
    assert row["conflict_region_days"] == 13
    for field in ("outside_removed", "optional_lost"):
        assert (
            sum(
                (date.fromisoformat(w["until_exclusive"]) - date.fromisoformat(w["from"])).days
                * len(w["atoms"])
                for w in trial[field]
            )
            == trial[field + "_item_days"]
        )


def test_leap_day_gap_overlap_and_same_id_on_two_people(tmp_path):
    path = files(
        tmp_path,
        [
            "P001,moved,summary,east,2027-10-01,2028-03-03",
            "P002,active,summary,east,2028-02-28,2028-03-03",
        ],
        [
            "P002,42,group,orders,east,2028-02-28,2028-03-03,candidate",
            "P001,42,direct,board,east,2027-10-01,2028-02-29,candidate",
            "P001,42,direct,board,east,2028-03-01,2028-03-03,candidate",
            "P001,42,direct,board,east,2028-03-01,2028-03-03,candidate",
            "P001,42,direct,board,east,2028-03-02,2028-03-03,candidate",
        ],
    )
    actual = intake.build_report(path, as_of="2028-02-28")
    one, two = actual["employees"]
    assert one["clipped"] == {"duties": 1, "grants": 1}
    assert one["prior_item_days"] == 3 and one["recommended"]["remove"] == []
    assert (one["prior"][0]["from"], one["prior"][0]["until_exclusive"]) == (
        "2028-02-29",
        "2028-03-01",
    )
    assert two["prior_item_days"] == 12 and two["recommended"]["remove"] == [42]
    assert two["recommended"]["outside_removed_item_days"] == 24


def test_expired_and_later_only_sources_are_excluded_and_ongoing_sources_stay_fixed(tmp_path):
    path = files(
        tmp_path,
        grants=[
            GRANT.replace("12-18", "12-20"),
            GRANT.replace(",1,", ",2,").replace("12-13,2026-12-18", "12-01,2026-12-13"),
            GRANT.replace(",1,", ",3,").replace("12-13,2026-12-18", "12-18,2026-12-19"),
            GRANT.replace(",1,", ",4,"),
        ],
    )
    row = report(path)["employees"][0]
    assert row["fixed"] == row["held_for_future"] == [1]
    assert row["excluded"] == [2, 3] and row["candidates"] == [4]
    assert row["recommended"]["keep"] == [1] and row["recommended"]["remove"] == [4]


def test_unknown_left_no_task_and_no_grant_never_return_recommendations(tmp_path):
    folder = files(
        tmp_path,
        [
            DUTY,
            DUTY.replace("P001", "P002"),
            "P003,left,ended,east,2026-01-01,2026-12-13",
            "P004,moved,summary,east,2026-01-01,2026-12-13",
            DUTY.replace("P001", "P005"),
        ],
        [
            GRANT,
            GRANT.replace("P001", "P002"),
            GRANT.replace("P001,1", "P002,2")
            .replace("board", "legacy")
            .replace("candidate", "fixed"),
            GRANT.replace("P001", "P003"),
            GRANT.replace("P001", "P004"),
        ],
    )
    outcome = cli(str(folder), "--as-of", ANCHOR)
    assert outcome.returncode == 3 and not outcome.stderr
    result = json.loads(outcome.stdout)
    assert result["totals"] == {"employees": 5, "exact": 1, "limit": 0, "unavailable": 4}
    first, *unknown = result["employees"]
    assert first["recommended"]["keep"] == [1]
    assert [r["reason"] for r in unknown] == ["unknown", "left", "no_task", "no_grant"]
    for row in unknown:
        assert row["status"] == "unavailable"
        assert set(row).isdisjoint({"recommended", "prior", "feasible_count", "stats"})


def test_solver_limit_is_local_and_fixed_reference_metrics_remain():
    args = (str(SAMPLE / "csv"), "--as-of", ANCHOR, "--allow-optional-loss")
    limited = cli(*args, "--order", "source", "--max-states", "1024")
    assert limited.returncode == 3 and not limited.stderr
    result = json.loads(limited.stdout)
    first, future, blocked = result["employees"]
    assert first["status"] == future["status"] == "exact"
    assert blocked["status"] == "limit" and blocked["reason"] == "states"
    assert (blocked["limit"], blocked["observed"]) == (1024, 1025)
    assert blocked["prior_item_days"] == 4 and "recommended" not in blocked
    exact = cli(*args, "--conflicts-first")
    assert exact.returncode == 0
    trial = json.loads(exact.stdout)["employees"][-1]["recommended"]
    assert trial["remaining_conflict_region_days"] == 0 and trial["optional_lost_item_days"] == 51


def test_input_limits_each_source_count_and_span_count(tmp_path):
    start = date.fromisoformat(ANCHOR)
    end = (start + timedelta(days=65)).isoformat()
    grants = [GRANT.replace(",1,", f",{i},") for i in range(1, 130)]
    for i in range(0, 65, 2):
        a = (start + timedelta(days=i)).isoformat()
        b = (start + timedelta(days=i + 1)).isoformat()
        grants.append(f"P002,1,direct,board,east,{a},{b},candidate")
    folder = files(
        tmp_path, [DUTY, DUTY.replace("P001", "P002").replace("2026-12-18", end)], grants
    )
    result = report(folder)
    assert [(r["reason"], r["observed"]) for r in result["employees"]] == [
        ("sources", 129),
        ("spans", 65),
    ]
    assert all("recommended" not in row for row in result["employees"])


def test_batch_bound_is_checked_before_solving_even_one_employee(tmp_path, monkeypatch):
    grants = [
        GRANT.replace("P001,1,", f"P00{person},{source},")
        for person in (1, 2)
        for source in range(1, 129)
    ]
    folder = files(tmp_path, [DUTY, DUTY.replace("P001", "P002")], grants)
    assert report(folder)["employees"][0]["feasible_count"] == str(2**128 - 1)

    def unexpected(*args, **kwargs):
        raise RuntimeError("Unexpected engine failure")

    monkeypatch.setattr(intake, "solve", unexpected)
    with pytest.raises(intake.ScheduleError, match="batch_budget"):
        report(folder, max_states=8192)
    with pytest.raises(RuntimeError, match="Unexpected engine failure"):
        report(folder)


def test_row_order_and_utf8_bom_change_input_digest_only(tmp_path):
    folder = shutil.copytree(SAMPLE / "csv", tmp_path / "copy")
    original = report(folder)
    for table in folder.iterdir():
        header, *rows = table.read_text().splitlines()
        text = "\r\n".join([header, *reversed(rows)]) + "\r\n"
        table.write_bytes(text.encode("utf-8-sig"))
    replay = report(folder)
    assert replay["input_sha256"] != original["input_sha256"]
    assert replay | {"input_sha256": original["input_sha256"]} == original


@pytest.mark.parametrize(
    "field,value,code",
    [
        ("P001", "P000", "unknown_subject"),
        ("P001", "private@example.invalid", "unknown_subject"),
        (",1,", ",01,", "source_id"),
        (",1,", ",+1,", "source_id"),
        (",1,", ",0,", "source_id"),
        (",1,", ",1.0,", "source_id"),
        (",1,", ",100000,", "source_id"),
        ("group", "membership", "grant_code"),
        ("board", "=private", "grant_code"),
        ("board", "NewRole", "grant_code"),
        ("east", "home", "grant_code"),
        ("candidate", " candidate", "grant_code"),
        ("candidate", "remove", "grant_code"),
        ("12-13", "12-18", "window"),
        ("12-13", "12-23", "window"),
        ("2026-12-18", "2027-12-15", "window"),
        ("2026-12-13", "2026-02-29", "iso_date"),
        ("2026-12-13", "20261213", "iso_date"),
        ("2026-12-13", "2026-12-13T00:00:00", "iso_date"),
    ],
)
def test_invalid_grant_fails_the_whole_input_without_field_content(tmp_path, field, value, code):
    path = files(tmp_path, grants=[GRANT, GRANT.replace(field, value)])
    with pytest.raises(intake.ScheduleError) as error:
        report(path)
    assert str(error.value) == f"{code} grants 3"


@pytest.mark.parametrize(
    "field,value",
    [("board", "audit"), ("group", "direct"), ("east", "north"), ("candidate", "fixed")],
)
def test_conflicting_source_definition_is_rejected_even_outside_horizon(tmp_path, field, value):
    expired = GRANT.replace("12-13,2026-12-18", "12-01,2026-12-13")
    path = files(tmp_path, grants=[GRANT, expired.replace(field, value)])
    with pytest.raises(intake.ScheduleError, match="mixed_source grants 3"):
        report(path)


@pytest.mark.parametrize(
    "field,value,code",
    [
        ("P001", "P000", "subject"),
        ("P001", "record", "subject"),
        ("summary", "ended", "duty_code"),
        ("summary", "other", "duty_code"),
        ("active", "left", "duty_code"),
        ("active", "moved", "mixed_status"),
        ("east", "all", "duty_code"),
    ],
)
def test_duty_codes_and_status_consistency(tmp_path, field, value, code):
    with pytest.raises(intake.ScheduleError, match=code):
        report(files(tmp_path, duties=[DUTY, DUTY.replace(field, value)]))


@pytest.mark.parametrize(
    "kwargs",
    [
        {"order": "automatic"},
        {"max_states": True},
        {"max_states": 8193},
        {"max_states": 0},
        {"preserve_optional": 1},
        {"conflicts_first": "yes"},
    ],
)
def test_policy_types_are_strict(kwargs):
    with pytest.raises(intake.ScheduleError, match="policy"):
        report(SAMPLE / "csv", **kwargs)


@pytest.mark.parametrize(
    "malformed,code",
    [
        (b"", "table_size"),
        (b"x" * (intake.MAX_BYTES + 1), "table_size"),
        (b"x" * 161, "single_ascii_line"),
        (b"private\x00", "single_ascii_line"),
        (b"private\xff", "encoding"),
        (b"subject,subject,source", "header"),
        (b'"unterminated', "csv_syntax"),
    ],
)
def test_bad_bytes_and_header(tmp_path, malformed, code):
    path = files(tmp_path)
    (path / "grants.csv").write_bytes(malformed)
    with pytest.raises(intake.ScheduleError) as error:
        report(path)
    assert error.value.code == code and "private" not in str(error.value)


def test_file_counts_rows_people_and_output_limits(tmp_path):
    with pytest.raises(intake.ScheduleError, match="no_employees"):
        report(files(tmp_path, duties=[]))
    with pytest.raises(intake.ScheduleError, match="employee_count"):
        report(files(tmp_path, duties=[DUTY.replace("P001", f"P{i:03d}") for i in range(1, 18)]))
    for kwargs in ({"duties": [DUTY] * 129}, {"grants": [GRANT] * 257}):
        with pytest.raises(intake.ScheduleError, match="row_count"):
            report(files(tmp_path, **kwargs))
    for item in (GRANT + ",extraneous", GRANT.rsplit(",", 1)[0]):
        with pytest.raises(intake.ScheduleError, match="column_count"):
            report(files(tmp_path, grants=[item]))
    with pytest.raises(intake.ScheduleError, match="report_size"):
        intake.encode({"large": "x" * intake.MAX_REPORT})


def test_directory_symlinks_extra_files_and_nonregular_entries(tmp_path):
    path = files(tmp_path)
    alias = tmp_path / "alias"
    alias.symlink_to(path, target_is_directory=True)
    with pytest.raises(intake.ScheduleError, match="directory_required"):
        report(alias)
    extra = path / "private-employee-data.csv"
    extra.touch()
    with pytest.raises(intake.ScheduleError, match="expected_two_tables"):
        report(path)
    extra.unlink()
    grants = path / "grants.csv"
    grants.unlink()
    grants.symlink_to(path / "duties.csv")
    with pytest.raises(intake.ScheduleError, match="regular_file_required"):
        report(path)
    grants.unlink()
    os.mkfifo(grants)
    with pytest.raises(intake.ScheduleError, match="regular_file_required"):
        report(path)


def test_cli_invalid_cells_options_and_paths_are_never_echoed(tmp_path):
    secret = "private.3184@example.invalid"
    path = files(tmp_path, grants=[GRANT.replace("board", secret)])
    for args in (
        (str(path), "--as-of", ANCHOR),
        (str(path / secret), "--as-of", ANCHOR),
        (str(path), "--as-of", secret),
        (str(path), "--as-of", ANCHOR, "--order", secret),
        (str(path), "--as-of", ANCHOR, "--as-of", secret),
        ("--check", "--max-states", secret),
        ("--" + secret,),
    ):
        attempt = cli(*args)
        assert attempt.returncode == 2 and not attempt.stdout
        assert "PrivateFolder" not in attempt.stderr and secret not in attempt.stderr
        assert "Traceback" not in attempt.stderr and str(tmp_path) not in attempt.stderr
