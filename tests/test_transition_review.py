"""Check dated HR/IAM joins, an evidence sheet, local output and inactivity arithmetic."""

import csv
import io
import json
import subprocess
import sys
from pathlib import Path

import pytest

from research.transition_review import activity, demo, office, receipt, run

DAY = "2026-12-14"
PERSON = "P101"
ROOT = Path(__file__).resolve().parents[1]


@pytest.fixture()
def inputs(tmp_path):
    directory = tmp_path / "inputs"
    office.write_new(directory, office.sample())
    return directory


def change(directory, name, old, new):
    path = directory / name
    text = path.read_text()
    assert old in text
    path.write_text(text.replace(old, new, 1))


def reissue(inputs):
    (inputs / "review.json").unlink()
    office.issue(
        inputs, "2026-12-13", {name: len(rows) for name, rows in office.read_tables(inputs).items()}
    )


def command(*args, status=0):
    process = subprocess.run(
        [sys.executable, "-ISB", ROOT / "research/transition_review/run.py", *args],
        capture_output=True,
        check=False,
        text=True,
        timeout=20,
    )
    assert process.returncode == status, (process.stdout, process.stderr)
    return process.stdout


def test_worklist_has_a_stop_and_a_handover(inputs):
    bundle = office.review(inputs)
    work = list(office.worklist(bundle))
    assert [row[-1] for row in work if row[3] == "hold"] == ["mandatory_conflict", "task_gap"]
    assert [row[3] for row in work if row[0] == "P201" and row[-1] == "coordinate"] == [
        "remove",
        "add",
    ]
    assert [row[3] for row in work if row[0] == "P203" and row[-1] == "coordinate"] == [
        "add",
        "expired",
    ]
    assert [row[0] for row in work if row[3] == "recheck"] == ["P102", "P203"]
    assert not any(row[0] in ("P202", "P401") and row[3] != "hold" for row in work)


def test_input_order_is_not_a_policy_change(inputs):
    before = office.review(inputs)
    for name in ("staff", "tasks", "sources", "activity"):
        path = inputs / f"{name}.csv"
        lines = path.read_text().splitlines()
        path.write_text("\ufeff" + "\r\n".join([lines[0], *lines[:0:-1]]) + "\r\n")
    assert office.review(inputs) == before


@pytest.mark.parametrize("stamp", ["2026-12-12", "2026-12-14", ""])
def test_each_unverified_snapshot_pauses_that_subject_only(inputs, stamp):
    fields = ["2026-12-13"] * 4
    for i, key in enumerate(office.KEYS):
        source = (inputs / "staff.csv").read_text()
        edit = fields.copy()
        edit[i] = stamp
        change(inputs, "staff.csv", ",".join(fields), ",".join(edit))
        reissue(inputs)
        first, next_row, *_ = office.review(inputs)["cases"]
        assert first["reason"] == "unverified_evidence"
        assert first["stale"] == [key] and first["snapshots"][key] == stamp
        assert not first["methods"] and next_row["status"] == "optimal"
        (inputs / "staff.csv").write_text(source)


def test_activity_is_observational_only(inputs):
    old = office.review(inputs)
    change(inputs, "activity.csv", "2026-12-08", "2026-06-19")
    inactive = office.review(inputs)
    (inputs / "activity.csv").unlink()
    unseen = office.review(inputs)
    assert len({b["review_id"] for b in (old, inactive, unseen)}) == 3
    assert old["cases"][0]["usage"]["days_since_login"] == 5
    assert inactive["cases"][0]["usage"]["days_since_login"] > 150
    assert unseen["cases"][0]["usage"] is None
    for other in (inactive, unseen):

        def decisions(bundle):
            return [row[:-2] + row[-1:] for row in office.worklist(bundle)]

        assert decisions(old) == decisions(other)
        assert other["summary"] == old["summary"]


@pytest.mark.parametrize(
    "file,old,new",
    [
        ("review.json", '"schema":', '"schema":"foo", "schema":'),
        ("review.json", "2026-12-13", "2026-12-32"),
        ("catalog.json", "retail-assessed-v1", "retail-assessed-v2"),
        ("tasks.csv", "P101,D1", "P111,D1"),
        ("sources.csv", "P101,G1", "P101,G2"),
        ("sources.csv", "order_admin", "undeclared"),
        ("sources.csv", "group,held", "group,other"),
        ("sources.csv", "P101,G1", "=SUM(2),G1"),
        ("staff.csv", "P101,", "P102,"),
        ("staff.csv", "P101,", " P101,"),
        ("staff.csv", "P101,", '"P101\n",'),
        ("staff.csv", "14,2026-", "999,2026-"),
        ("tasks.csv", "D1,track", "D1,unknown"),
        ("activity.csv", "2026-12-08", "2026-12-13"),
        ("activity.csv", "2026-12-08", "2026-01-01"),
        ("staff.csv", "department,", "other,"),
    ],
)
def test_reject_ambiguous_or_unmapped_input(inputs, file, old, new):
    change(inputs, file, old, new)
    with pytest.raises(ValueError):
        if file in ("staff.csv", "tasks.csv", "sources.csv"):
            reissue(inputs)
        office.review(inputs)


def test_missing_role_evidence_cannot_turn_into_approval(inputs):
    (inputs / "tasks.csv").write_text(office.DUTIES.replace(" ", ",") + "\n")
    reissue(inputs)
    assert {r["status"] for r in office.review(inputs)["cases"]} == {"unknown"}


def test_private_labels_remain_inert(inputs):
    label = "</script><script>throw 5</script>"
    change(inputs, "staff.csv", "客户服务部", label)
    reissue(inputs)
    bundle = office.review(inputs)
    html = run.render(bundle)["review.html"]
    assert label not in html
    assert r"\u003c/script>" in html
    assert "default-src 'none'" in html
    assert label not in run.render(bundle)["worklist.csv"]
    with pytest.raises(ValueError):
        office.as_csv("x", [["+1"]])


def test_reject_indirect_or_too_large_inputs(inputs, tmp_path, monkeypatch):
    file = inputs / "staff.csv"
    moved = tmp_path / "saved.csv"
    file.rename(moved)
    file.symlink_to(moved)
    with pytest.raises(ValueError):
        office.review(inputs)
    monkeypatch.setattr(office, "MAX_TABLE", 12)
    with pytest.raises(ValueError):
        office.load(moved)


def test_scope_and_end_exclusion(inputs):
    bundle = office.review(inputs)
    for when in ("2026-12-12", "2026-12-27"):
        with pytest.raises(ValueError):
            receipt.blank(bundle, PERSON, when)
    for employee in ("P202", "P401", "P999"):
        with pytest.raises(ValueError):
            receipt.blank(bundle, employee, DAY)
    east = ("cell", "", "", "", "", "order_lookup", "order_masked.phone", "east")
    assert receipt.targets(bundle, PERSON, "2026-12-16")[east] == "visible"
    assert receipt.targets(bundle, PERSON, "2026-12-17")[east] == "denied"


def test_close_the_loop_from_a_blind_sheet(tmp_path):
    directory = tmp_path / "in"
    command("example", "--out", directory)
    out = tmp_path / "roster"
    assert json.loads(command("review", directory, "--out", out))["optimal"] == 5
    command("review", directory, "--out", out, status=2)
    readback = tmp_path / "evidence"
    ids = ["--subject", PERSON, "--on", DAY]
    command("sheet", directory, *ids, "--out", readback)
    form = readback / "observations.csv"
    rows = list(csv.DictReader(io.StringIO(form.read_text())))
    assert len(rows) == 167 and not any(row["result"] for row in rows)
    check = ["check", directory, *ids, "--evidence", form]
    assert json.loads(command(*check, status=3))["unresolved_count"] == 167
    for name, code in (("aligned", 0), ("mask", 1), ("extra", 1), ("empty", 3), ("lost", 1)):
        with form.open("w") as stream:
            writer = csv.DictWriter(stream, fieldnames=receipt.COLUMNS.split())
            writer.writeheader()
            writer.writerows({**r, "result": demo.observation(r, name)} for r in rows)
        output = tmp_path / name
        report = json.loads(command(*check, "--out", output, status=code))
        assert report == json.loads((output / "result.json").read_text()) == demo.build()[name]
        html = (output / "review.html").read_text()
        assert "P102" not in html and report["review_id"] in html
    change(directory, "staff.csv", "华东订单客服", "岗位已变")
    reissue(directory)
    command(*check, status=2)


def test_only_observed_events_before_the_cut_are_features():
    h = activity.History(created=[100, 335], grants=[120], logins=[210, 300, 330], deleted=[320])
    assert activity.observation(h, 300) == (90, True)
    assert activity.bucket(90, 90) == "seen_recently"
    assert activity.bucket(91, 90) == "idle"
    assert activity.bucket(None, 90) == "no_history"
    assert activity.observation(h, 299) is None
    h.logins.remove(300)
    assert activity.observation(h, 300) == (90, False)
    assert activity.observation(h, 321) is None
    h.logins = [301]
    assert activity.observation(h, 300) == (None, True)


def test_bad_activity_counts_are_rejected():
    report = activity.saved()
    assert report["pooled"]["90"]["idle"]["returning_accounts"] == 730
    report["series"]["90"][0]["idle"][1] += 1
    with pytest.raises(ValueError):
        activity.validate(report)


def test_review_interval_does_not_truncate_the_proposed_grant(inputs):
    data = office.review(inputs)
    rows = [dict(zip(office.ACTIONS.split(), row, strict=True)) for row in office.worklist(data)]
    assert all(row["review_id"] == data["review_id"] for row in rows)
    assert [
        (r["subject"], r["source"], r["period_until"], r["access_until"])
        for r in rows
        if r["decision"] == "add" and r["subject"] in ("P101", "P203")
    ] == [
        ("P101", "G5", "2026-12-15", "2026-12-27"),
        ("P101", "G6", "2026-12-15", "2026-12-27"),
        ("P203", "G3", "2026-12-16", "2026-12-16"),
        ("P203", "G3", "2026-12-23", "2026-12-23"),
    ]
    assert all(
        not r["access_until"]
        for r in rows
        if r["decision"] in ("hold", "remove", "expired", "retain", "recheck")
    )


@pytest.mark.parametrize(
    "name,prefix", [("sources", "P101,G1,"), ("tasks", "P102,D2,"), ("staff", "P301,")]
)
def test_same_day_truncation_does_not_change_policy_silently(inputs, name, prefix):
    file = inputs / (name + ".csv")
    file.write_text(
        "".join(
            line
            for line in file.read_text().splitlines(keepends=True)
            if not line.startswith(prefix)
        )
    )
    with pytest.raises(ValueError, match="original export"):
        office.review(inputs)


def test_export_manifest_requires_independent_row_counts_and_new_file(inputs):
    path = inputs / "review.json"
    original = path.read_bytes()
    path.unlink()
    cmd = [
        "manifest",
        inputs,
        "--as-of",
        "2026-12-13",
        "--staff",
        "7",
        "--tasks",
        "14",
        "--sources",
    ]
    command(*cmd, "21", status=2)
    assert not path.exists()
    command(*cmd, "22")
    assert path.read_bytes() == original
    command(*cmd, "22", status=2)


@pytest.mark.parametrize("result", ["wrong_scope", "wrong_mask"])
def test_visible_but_wrong_result_is_a_confirmed_difference(inputs, tmp_path, result):
    bundle = office.review(inputs)
    form = list(csv.DictReader(io.StringIO(receipt.blank(bundle, PERSON, DAY))))
    rows = []
    for row in form:
        observed = demo.observation(row, "aligned")
        if row["region"] == "east" and row["field"] == "order_masked.phone":
            observed = result
        rows.append([*list(row.values())[:-1], observed])
    path = tmp_path / "actual.csv"
    path.write_text(office.as_csv(receipt.COLUMNS, rows))
    answer = receipt.reconcile(bundle, PERSON, DAY, path)
    assert answer["verdict"] == "drift" and answer["drift_count"] == 1
    assert answer["drift"][0]["observed"] == result and answer["drift"][0]["goal"] == "visible"
