"""Safety, scope, isolation and serialization checks for the local review queue."""

import json
import re
import shutil
import stat
import subprocess
import sys

import pytest

from accessrisk.term_intake import strict_json
from accessrisk.term_queue import build_queue
from accessrisk.term_review import RosterError
from research.term_review.desk.controls import exercise, inputs
from research.term_review.desk.run import (
    HERE,
    TERM,
    WEB,
    handoffs,
    project,
    reference,
    render,
    write,
)
from research.term_review.handoff_lab.run import SAVED, export
from research.term_review.observations import model

MODEL = model()


def row(result, i):
    return next(r for r in result["rows"] if r["id"] == f"E_{i:03d}")


def review(fresh, prior, files):
    return build_queue(fresh, MODEL, approved=prior, proofs=files)


def test_capacity_and_independent_reference():
    result = exercise()
    assert row(result, 2)["acknowledged"] == ["公司范围改为华东", "退出华南查看团队"]
    assert row(result, 2)["steps"] == []
    assert row(result, 3)["status"] == "hold"
    assert row(result, 7)["allowed"] != row(result, 7)["required"]
    assert row(result, 7)["extra"] == []
    assert row(result, 8)["next"] is None
    assert row(result, 8)["steps"][0]["system"] == "Grafana"
    current, prior, files = inputs(11)
    with pytest.raises(RosterError):
        review(current, prior, files)


def test_public_and_local_queue_only_differ_in_mode_and_example_titles():
    r = reference()
    assert WEB.read_bytes() == render(r).encode()
    assert r.pop("demo") is True
    directory = TERM / "handoffs"
    private = project(TERM / "exports", directory / "approved.json", directory)
    for item in r["rows"]:
        assert item.pop("cue")
    assert private.pop("demo") is False and r == private
    assert len(r["rows"][2]["extra"]) == 0 and r["rows"][2]["status"] == "submit"
    assert r["rows"][0]["next_date"] == "2026-12-31"
    assert "W63" in r["rows"][5]["reason"] and "查看看板" in r["rows"][5]["reason"]
    assert "华南个人直授" in r["rows"][6]["reason"]
    assert r["rows"][6]["next"] is None


def test_previous_inventory_required_for_resumption():
    result = project(TERM / "exports")
    assert not result["demo"]
    assert all(r["next"] is None and r["proof"] == "none" for r in result["rows"])
    assert result["summary"]["by_status"]["submit"] == 4
    assert result["summary"]["pending_extra"] == 0 and result["summary"]["extra"] == 7


def test_completed_route_and_unfinished_route_are_not_interchangeable():
    fresh, prior, files = inputs(1)
    a, b = "E_001", "E_002"
    files[a], files[b] = files[b], files[a]
    result = review(fresh, prior, files)
    for i in (1, 2):
        r = row(result, i)
        assert r["status"] == "hold" and r["done"] == 0
        assert not r["acknowledged"] and not r["steps"]
    assert row(result, 0)["status"] == "resume"


@pytest.mark.parametrize("key", ["erp", "board"])
def test_reassigned_alias_holds(key):
    fresh, prior, files = inputs(1)
    fresh["people"][1][key] = "NEW"
    result = review(fresh, prior, files)
    assert row(result, 1)["status"] == "hold"
    assert row(result, 1)["next"] is None


def test_duplicate_identity_outside_pending_set_invalidates_batch():
    fresh, prior, files = inputs(1)
    fresh["people"][9]["erp"] = fresh["people"][8]["erp"]
    with pytest.raises(RosterError):
        review(fresh, prior, files)


@pytest.mark.parametrize(
    "case", ["unknown_document", "absent", "not_a_plan", "no_files", "no_prior", "duplicate_id"]
)
def test_pending_scope_cannot_silently_shrink(case):
    fresh, prior, files = inputs(1)
    if case == "unknown_document":
        files["unknown"] = files["E_000"]
    elif case == "absent":
        fresh["people"].pop(3)
    elif case == "not_a_plan":
        prior["people"].append(fresh["people"][7])
    elif case == "duplicate_id":
        prior["people"].append(prior["people"][0])
    elif case == "no_files":
        files = None
    else:
        prior = None
    with pytest.raises(RosterError):
        review(fresh, prior, files)


@pytest.mark.parametrize(
    "kind",
    ["bad_current", "wrong_route", "no_approval", "no_history", "old_revision", "unconfirmed"],
)
def test_incomplete_receipt_does_not_inherit_stale_or_ready(kind):
    fresh, prior, files = inputs(1)
    pending = files["E_004"]
    if kind == "bad_current":
        pending["current"]["rights"].pop()
    elif kind == "wrong_route":
        pending["approval"]["route"][0][-1] = True
    elif kind == "no_approval":
        del pending["approval"]
    elif kind == "no_history":
        del pending["history"]
    elif kind == "old_revision":
        pending["current"]["revision"] = 1
    else:
        pending["current"]["complete"] = False
    result = review(fresh, prior, files)
    r = row(result, 4)
    assert r["status"] == "hold" and not r["steps"] and r["next"] is None
    assert all(
        r[k] is None for k in ("current", "required", "allowed", "extra", "missing", "active")
    )
    assert result["summary"]["known"] == 7
    assert result["summary"]["pending_extra"] == 3


def test_incomplete_roster_does_not_become_a_clean_zero():
    fresh, prior, files = inputs(1)
    for p in fresh["people"]:
        p["complete"] = False
    result = review(fresh, prior, files)
    assert result["summary"]["known"] == 0
    assert all(r["status"] == "hold" and r["extra"] is None for r in result["rows"])


def test_the_same_approval_cannot_be_carried_over_to_next_day():
    fresh, prior, files = inputs(1)
    fresh["as_of"] = "2026-12-31"
    for p in fresh["people"]:
        p["confirmed_on"] = fresh["as_of"]
    for proof in files.values():
        proof["current"]["on"] = fresh["as_of"]
    result = review(fresh, prior, files)
    assert result["summary"]["by_status"]["resume"] == 0
    assert row(result, 0)["status"] == "renew"
    assert "审批日" in row(result, 0)["reason"]
    assert all(r["next"] is None for r in result["rows"])


def test_end_to_end_lab_export_can_be_used_as_a_queue(tmp_path):
    directory = tmp_path / "transfer"
    export(directory, strict_json(SAVED))
    result = project(directory / "revisit", directory / "approved", directory)
    assert result["summary"]["people"] == 3
    assert result["summary"]["extra"] == 6
    assert result["summary"]["pending_extra"] == 5
    assert [r["status"] for r in result["rows"]] == ["resume", "renew", "renew"]


def test_data_slot_cannot_terminate_the_script_or_edit_the_template(tmp_path):
    fresh, _, _ = inputs(1)
    label = '</script><i>&"__QUEUE_JSON__'
    old = fresh["people"][0]["department"]
    for p in fresh["people"] + fresh["jobs"]:
        if p["department"] == old:
            p["department"] = label
    data = build_queue(fresh, MODEL)
    target = tmp_path / "queue.html"
    write(data, target)
    html = target.read_text(encoding="utf-8")
    assert label not in html
    slot = re.search(r'<script type="application/json" id="source">(.*?)</script>', html, re.DOTALL)
    assert json.loads(slot.group(1)) == data
    assert html.count("</script>") == 2
    assert "unsafe-inline" not in html
    assert stat.S_IMODE(target.stat().st_mode) & 0o077 == 0


@pytest.mark.parametrize("change", ["symlink", "extra", "duplicate", "illegal", "directory"])
def test_no_unsafe_or_mixed_input_paths(tmp_path, change):
    folder = shutil.copytree(TERM / "handoffs", tmp_path / "proofs")
    if change == "symlink":
        (folder / "LINK.json").symlink_to(folder / "T06.json")
    elif change == "duplicate":
        (folder / "T05.json").write_text('{"id":1,"id":2}', encoding="utf-8")
    elif change == "extra":
        (folder / "T06.txt").write_text("ignored?", encoding="utf-8")
    elif change == "directory":
        link = tmp_path / "pointer"
        link.symlink_to(folder, target_is_directory=True)
        folder = link
    else:
        (folder / "invalid id.json").write_text("{}", encoding="utf-8")
    with pytest.raises(RosterError):
        handoffs(folder, folder / "approved.json")


def test_cli_refuses_to_overwrite_and_keeps_identifiers_out_of_output(tmp_path):
    target = tmp_path / "private.json"

    def cli(*args):
        return subprocess.run(
            [sys.executable, "-ISB", HERE / "run.py", *args],
            check=False,
            text=True,
            capture_output=True,
            timeout=30,
        )

    args = ["--input", TERM / "exports", "--output", target]
    made = cli(*args)
    made.check_returncode()
    assert "T06" not in made.stdout + made.stderr
    raw = target.read_bytes()
    result = strict_json(target)
    assert result["demo"] is False
    assert cli(*args).returncode == 2 and target.read_bytes() == raw
    assert cli("--build", "--input", TERM / "exports").returncode == 2
    assert (
        cli(
            "--input",
            TERM / "exports",
            "--approved",
            TERM / "handoffs/approved.json",
            "--output",
            tmp_path / "bad.json",
        ).returncode
        == 2
    )
    assert not (tmp_path / "bad.json").exists()
    assert stat.S_IMODE(target.stat().st_mode) & 0o077 == 0
    link = tmp_path / "link.html"
    link.symlink_to(tmp_path / "not-created")
    for p in [link, tmp_path / "note.html.txt", WEB]:
        with pytest.raises(RosterError):
            write(result, p)
    with pytest.raises(RosterError):
        write(reference(), tmp_path / "example.html")
