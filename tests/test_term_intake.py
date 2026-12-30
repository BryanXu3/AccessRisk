"""Small, intentionally malformed snapshots and independent checks of saved observations."""

import json
import shutil
import stat
import subprocess
import sys
from pathlib import Path

import pytest

from accessrisk.term_intake import HEADERS, read_roster, strict_json
from accessrisk.term_review import MAX_BYTES, RosterError, forecast
from research.paired_review.study import load
from research.term_review.observations import EVIDENCE, HERE, ROSTER, check_probe, model, verify
from research.term_review.run import HANDOFFS, write_report
from research.term_review.settling import RESULTS, evaluate

EXPORTS = HERE / "exports"
MODEL = model()


def test_independent_table_order_and_utf8_bom(tmp_path):
    folder = shutil.copytree(EXPORTS, tmp_path / "intake")
    for path in folder.glob("*.csv"):
        header, *rows = path.read_text().splitlines()
        path.write_text("\r\n".join([header, *rows[::-1]]) + "\r\n", encoding="utf-8-sig")
    assert forecast(read_roster(folder), MODEL) == forecast(load(ROSTER), MODEL)


@pytest.mark.parametrize("name", HEADERS)
@pytest.mark.parametrize(
    "problem", ["short", "repeat", "wrong-day", "extra", "blank", "header", "other-snapshot"]
)
def test_refuse_partial_unexpected_and_mixed_exports(tmp_path, name, problem):
    folder = shutil.copytree(EXPORTS, tmp_path / "intake")
    path = folder / (name + ".csv")
    lines = path.read_text().splitlines()
    if problem == "short":
        lines.pop()
    elif problem == "repeat":
        lines.append(lines[1])
    elif problem == "wrong-day":
        lines[1] = lines[1].replace("2026-12-30", "2026-12-29", 1)
    elif problem == "extra":
        lines[2] += ",another"
    elif problem == "blank":
        lines.append("")
    elif problem == "header":
        lines[0] = "source," + lines[0]
    elif problem == "other-snapshot":
        lines[1] = lines[1].replace("E01", "E02", 1)
    path.write_text("\n".join(lines) + "\n")
    with pytest.raises(RosterError):
        forecast(read_roster(folder), MODEL)


@pytest.mark.parametrize(
    ("name", "old", "new"),
    [
        ("people", "S21,G21", "S21,G22"),
        ("people", "S21,G21,1", "S21,G21,01"),
        ("people", "S21,G21,1", "S21,G21,3.2"),
        ("people", "S21,G21", "S21, G21"),
        ("grafana", "G21,1", "G21,True"),
        ("grafana", "G21,1", "G21,"),
        ("odoo", "S21", "S77"),
        ("tickets", "W11,T01", "W11,T02"),
        ("tickets", "W11,T01", "W11,T99"),
        ("tickets", "W11,T01", "W11,T01\n"),
        ("tickets", "01-29,1", "01-29,0"),
    ],
)
def test_equal_row_counts_cannot_bypass_controls(tmp_path, name, old, new):
    folder = shutil.copytree(EXPORTS, tmp_path / "intake")
    path = folder / (name + ".csv")
    txt = path.read_text()
    assert old in txt
    path.write_text(txt.replace(old, new, 1))
    with pytest.raises(RosterError):
        forecast(read_roster(folder), MODEL)


@pytest.mark.parametrize(
    "bad", [b'{"a":1,"a":2}', b'{"nested":{"a":0,"a":true}}', b"NaN", b"Infinity", b"\xff", b"["]
)
def test_strict_json(tmp_path, bad):
    p = tmp_path / "report.json"
    p.write_bytes(bad)
    with pytest.raises(RosterError):
        strict_json(p)


def test_size_limit(tmp_path):
    p = tmp_path / "report.json"
    p.write_bytes(b" " * MAX_BYTES + b"1")
    with pytest.raises(RosterError):
        strict_json(p)


def test_local_cli_and_non_overwriting_destination(tmp_path):
    p = tmp_path / "report.json"
    cmd = [
        sys.executable,
        "-ISB",
        str(HERE / "run.py"),
        "--input",
        str(EXPORTS),
        "--output",
        str(p),
    ]

    def invoke(*extra):
        return subprocess.run(
            [*cmd, *map(str, extra)], check=False, cwd=tmp_path, capture_output=True, timeout=20
        )

    first = invoke()
    assert first.returncode == 0 and not first.stdout and not first.stderr
    report = strict_json(p)
    assert report == forecast(load(ROSTER), MODEL)
    if sys.platform != "win32":
        assert stat.S_IMODE(p.stat().st_mode) & 0o077 == 0
    second = invoke()
    assert second.returncode == 2 and not second.stdout and strict_json(p) == report
    assert str(p).encode() not in second.stderr
    cmd[-1] = str(tmp_path / "handoff.json")
    result = invoke("--approved", HANDOFFS / "approved.json", "--handoff", HANDOFFS / "T05.json")
    assert result.returncode == 0 and strict_json(Path(cmd[-1]))["status"] == "partial"
    with pytest.raises(RosterError):
        write_report(report, HERE.parents[1] / "web/forbidden.json")
    with pytest.raises(RosterError):
        write_report(report, tmp_path / "data.js")


def test_symlinks_not_followed(tmp_path):
    output = tmp_path / "target.json"
    sym = tmp_path / "report.json"
    sym.symlink_to(output)
    with pytest.raises(RosterError):
        write_report({}, sym)
    assert not output.exists()
    output.write_text("{}")
    with pytest.raises(RosterError):
        strict_json(sym)


@pytest.mark.parametrize(
    ("field", "wrong"),
    [
        ("step", False),
        ("accounts", ["S21", "G20"]),
        ("list", []),
        ("read", []),
        ("sources", []),
        ("read_ms", True),
        ("dashboards", []),
        ("date", "2026-11-30"),
    ],
)
def test_reject_inconsistent_native_archives(field, wrong):
    data = load(EVIDENCE)
    data["observed"][0][field] = wrong
    with pytest.raises(ValueError):
        verify(data)


def test_indeterminate_get_does_not_confirm_a_revocation():
    probe = {
        "outcome": "confirmed",
        "expected": False,
        "zone": "B",
        "samples": [
            {"ms": 5, "listed": False, "get": 404},
            {"ms": 1009, "listed": False, "get": 403},
        ],
    }
    with pytest.raises(ValueError):
        check_probe(probe, ("B", False))
    probe["samples"].append({"ms": 5001, "listed": False, "get": 403})
    check_probe(probe, ("B", False))
    probe["samples"].append({"ms": 10001, "listed": False, "get": 403})
    with pytest.raises(ValueError):
        check_probe(probe, ("B", False))


def test_live_samples_and_unchanged_controls():
    warm = load(RESULTS)
    counts = evaluate(warm)
    assert all(r["subjects"] == r["last_two_agree"] == 6 for r in counts.values())
    assert sum(r["search_differs"] for r in counts.values()) == 24
    assert sum(r["search_vs_get"] for r in counts.values()) == 18
    assert sum(r["get_unknown"] for r in counts.values()) == 6
    warm["rounds"][0][0]["series"][0]["get"] = True
    with pytest.raises(ValueError):
        evaluate(warm)


@pytest.mark.parametrize(
    ("key", "value"), [("board_setup_ms", -1), ("total_ms", 2), ("wait_ms", True)]
)
def test_native_phase_totals(key, value):
    data = load(EVIDENCE)
    data["timings"][key] = value
    with pytest.raises(ValueError):
        verify(data)


@pytest.mark.parametrize("delays", [(80000, 80000.1), (999, 1000)])
def test_stale_and_back_to_back_samples_never_confirm(delays):
    probe = {
        "outcome": "confirmed",
        "expected": False,
        "zone": "B",
        "samples": [{"ms": v, "listed": False, "get": 403} for v in delays],
    }
    with pytest.raises(ValueError):
        check_probe(probe, ("B", False))


@pytest.mark.parametrize("field", ["id", "erp", "board", "tickets"])
def test_control_identifiers_cannot_be_reused(tmp_path, field):
    folder = shutil.copytree(EXPORTS, tmp_path / "intake")
    path = folder / "controls.json"
    data = load(path)
    data["expected"][1][field] = data["expected"][0][field]
    path.write_text(json.dumps(data))
    with pytest.raises(RosterError):
        read_roster(folder)
