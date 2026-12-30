"""Regression tests for the independent paired handoff capture and replay."""

import json
import subprocess
import sys

import pytest

from accessrisk.term_guard import recheck
from accessrisk.term_intake import read_roster, strict_json
from accessrisk.term_review import RosterError
from research.term_review.handoff_lab.audit import evaluate, records
from research.term_review.handoff_lab.run import WEB, export, render
from research.term_review.handoff_lab.snapshots import (
    CATALOG,
    HERE,
    SAVED,
    WORKERS,
    handoff,
    load_reports,
    selected,
)


def test_twin_outcomes_and_unresolved_cost():
    captured = strict_json(SAVED)
    result = evaluate(captured)
    assert WEB.read_bytes() == render(result).encode()
    x, y, z = (result[k] for k in WORKERS)
    assert (x["decision"], x["lost"], x["done"]) == ("partial", "hold", 1)
    assert x["blind"]["rights"] == x["guarded"]["rights"]
    assert [y["decision"], z["decision"]] == ["stale", "stale"]
    assert y["blind"]["missing"] == ["B.view"]
    assert y["guarded"]["excess"] == ["B.self", "B.pool"]
    assert z["initial"]["rights"] == z["revisit"]["rights"]
    assert z["initial"]["grafana"] != z["revisit"]["grafana"]
    assert z["blind"]["excess"] == ["B.view"]
    assert z["guarded"]["excess"] == ["B.self", "B.pool", "B.view"]
    assert all(t["final"]["rights"] == t["final"]["required"] for t in result.values())
    assert sum(t["resumed"] for t in result.values()) == 1
    assert sum(t["renewed"] for t in result.values()) == 3
    assert sum(t["blind_attempts"] for t in result.values()) == 6
    assert sum(label == "blind" and not change for label, _, _, change in captured["attempts"]) == 2


@pytest.mark.parametrize(
    "path,bad",
    [
        (("measurements", 0, "id"), "U05"),
        (("measurements", 1, "stage"), "revisit"),
        (("measurements", 2, "accounts", 0), "S25"),
        (("measurements", 3, "accounts", 1), "G25"),
        (("measurements", 3, "erp_status"), "unknown"),
        (("measurements", 3, "erp_list", 0), "A.peer"),
        (("measurements", 4, "erp_reads", 2), "A.self"),
        (("measurements", 5, "odoo", 2), "A"),
        (("measurements", 6, "board_list"), ["A.view"]),
        (("measurements", 6, "board_get", "B"), 200.0),
        (("measurements", 7, "board_reads"), ["A.view", "A.view", "B.view"]),
        (("measurements", 10, "grafana"), ["east", "south"]),
        (("measurements", -1, "board_get", "B"), 404),
        (("measurements", -1, "grafana"), ["east", "other"]),
        (("measurements", -1, "extra"), "unknown field"),
        (("attempts", 0, 3), 1),
        (("attempts", 2, -1), True),
        (("attempts", -1, 2), "remove_south"),
        (("decisions", 0, 3), False),
        (("decisions", 1, 2), "complete"),
        (("decisions", -1, 4), "incorrect"),
        (("probes", 0, "trace", "samples", -1, "ms"), 999999),
        (("probes", 0, "trace", "samples", -1, "listed"), True),
        (("probes", 0, "trace", "samples", -2, "get"), 200),
        (("probes", 0, "trace", "outcome"), "hold"),
        (("probes", 1, "id"), "T05"),
        (("probes", 1, "trace", "extra"), None),
        (("timings", "total_ms"), 100),
        (("timings", "read"), 155),
        (("timings", "search"), 26.0),
        (("timings", "grafana_calls"), 0),
        (("source", "grafana"), "different"),
    ],
)
def test_tampered_capture(path, bad):
    capture = strict_json(SAVED)
    obj = capture
    for key in path[:-1]:
        obj = obj[key]
    assert path[-1] == "extra" or type(obj[path[-1]]) is not type(bad) or obj[path[-1]] != bad
    obj[path[-1]] = bad
    with pytest.raises(ValueError):
        evaluate(capture)


@pytest.mark.parametrize("field", ["measurements", "attempts", "decisions", "probes"])
@pytest.mark.parametrize("append", [True, False])
def test_missing_or_duplicate_entry(field, append):
    capture = strict_json(SAVED)
    items = capture[field]
    if append:
        items.append(items[-1])
    else:
        items.pop()
    with pytest.raises(ValueError):
        evaluate(capture)


def test_counters_are_not_outcomes():
    captured = strict_json(SAVED)
    expected = evaluate(captured)
    captured["timings"]["total_ms"] += 11
    captured["timings"]["grafana_calls"] += 4
    assert evaluate(captured) == expected


@pytest.mark.parametrize("k", ["T06", "T07"])
def test_fresh_approval_binds_duties_and_path(k):
    index = records(strict_json(SAVED))
    _, now = load_reports(index)
    proof = handoff(index["guarded", k], [], now, new=True)
    assert recheck(now, now, proof, CATALOG).status == "ready"
    if k == "T06":
        proof["approval"]["tickets"].pop()
    else:
        proof["approval"]["route"][0][-1] = 3
    result = recheck(now, now, proof, CATALOG)
    assert result.status == "hold" and result.next_step is result.target is None


def command(script, *args):
    return subprocess.run(
        [sys.executable, "-ISB", script, *args],
        check=False,
        text=True,
        capture_output=True,
        timeout=30,
    )


def test_export_and_recheck_without_services(tmp_path):
    target = tmp_path / "lab"
    script = HERE / "run.py"
    command(script, "--export", target).check_returncode()
    assert read_roster(target / "approved") == selected(True)
    assert read_roster(target / "revisit") == selected(False)
    for k, status in zip(WORKERS, ("partial", "stale", "stale"), strict=True):
        result = command(
            HERE.parent / "run.py",
            "--input",
            target / "revisit",
            "--approved",
            target / "approved",
            "--handoff",
            target / f"{k}.json",
        )
        result.check_returncode()
        proposal = json.loads(result.stdout)
        assert proposal["status"] == status
        assert bool(proposal["next_step"]) == (k == "T05")
    with pytest.raises(FileExistsError):
        export(target, strict_json(SAVED))
    link = tmp_path / "named"
    link.symlink_to(tmp_path / "not-created")
    with pytest.raises(RosterError):
        export(link, strict_json(SAVED))
    assert not link.exists()
    command(script, "--compare", SAVED).check_returncode()
    bad = tmp_path / "bad.json"
    bad.write_text('{"probes":[],"probes":[]}', encoding="utf-8")
    outcome = command(script, "--compare", bad)
    assert outcome.returncode == 2 and "Traceback" not in outcome.stderr


def test_invalid_capture_cannot_leave_an_export(tmp_path):
    captured = strict_json(SAVED)
    captured["measurements"][-1]["board_list"] = ["A.view", "B.view"]
    target = tmp_path / "not-created"
    with pytest.raises(ValueError):
        export(target, captured)
    assert not target.exists()
