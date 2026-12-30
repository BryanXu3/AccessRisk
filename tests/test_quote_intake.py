"""Intake receipts and the separate contact-management controls."""

import json
import subprocess
import sys
from pathlib import Path

import pytest

from accessrisk.quote_intake import review
from accessrisk.term_review import RosterError
from research.blind_review.design import BOOK, DAY, MANIFEST, model, strict_json
from research.quote_scope.contacts.run import FILES, checked, verify

ROOT = Path(__file__).resolve().parents[1]
SAMPLE = ROOT / "research/quote_scope/example"
CLI = [
    sys.executable,
    "-ISB",
    str(ROOT / "scripts/review_quote_scope.py"),
    "--cases",
    str(SAMPLE / "cases.json"),
    "--manifest",
    str(SAMPLE / "manifest.json"),
    "--as-of",
    DAY,
]


def test_approval_is_opt_in_for_every_employee():
    data = review(strict_json(BOOK), strict_json(MANIFEST), model(), as_of=DAY)
    assert len(data["outside"]) == 36 and len(data["candidates"]) == 12
    assert {r["status"] for r in data["candidates"]} == {"hold"}
    assert all("workflow" in r["missing_decisions"] for r in data["candidates"])
    assert sum(r["changes_company"] for r in data["candidates"]) == 1
    assert "memo" not in json.dumps(data)


def test_cli_remains_a_rehearsal_without_any_write_path():
    held = json.loads(subprocess.check_output(CLI))
    assert held["mode"] == "read_only"
    assert held["candidates"][0]["missing_decisions"] == ["workflow", "dashboards", "company"]
    simulated = json.loads(subprocess.check_output([*CLI, "--releases", SAMPLE / "simulated.json"]))
    assert simulated["candidates"][0]["status"] == "rehearsal_only"
    assert simulated["candidates"][0]["proposed"] == held["candidates"][0]["proposed"]
    assert review(**inputs(), policy="keep")["candidates"][0]["status"] == "hold"


def inputs():
    return {
        "rows": strict_json(SAMPLE / "cases.json"),
        "manifest": strict_json(SAMPLE / "manifest.json"),
        "model": model(),
        "as_of": DAY,
        "releases": strict_json(SAMPLE / "simulated.json"),
    }


@pytest.mark.parametrize("kind", ["duplicate", "unknown", "bad_day", "mixed_source", "boolean"])
def test_reject_ambiguous_receipts(kind):
    data = inputs()
    a = data["releases"]["approvals"]
    if kind == "duplicate":
        a[-1]["reference"] = a[0]["reference"]
    if kind == "unknown":
        a[-1]["subject"] = "OTHER"
    if kind == "bad_day":
        data["releases"]["as_of"] = "2027-04-01"
    if kind == "mixed_source":
        data["rows"][0]["receipts"].pop()
    if kind == "boolean":
        a[-1]["approved"] = 1
    with pytest.raises(RosterError):
        review(**data)


def test_invalid_json_is_not_echoed(tmp_path):
    source = tmp_path / "private.json"
    source.write_text('{"test":"private","test":1}')
    out = subprocess.run([*CLI, "--releases", source], check=False, capture_output=True)
    assert out.returncode == 2 and not out.stdout and b"private" not in out.stderr


def test_directory_controls():
    doc = checked()
    a = doc["summary"]["arms"]
    assert [a[k]["both_exact"] for k in ("reset", "patch", "bounded")] == [0, 11, 12]
    assert a["reset"]["missing_edit"] == 21
    assert a["patch"]["excess_edit"] == a["patch"]["excess_read"] == 1
    assert all(x["quotes_exact"] == 12 and x["start_regions"] == 21 for x in a.values())
    ledger = doc["people"]["HB6XF"]
    assert ledger["arms"]["patch"]["edit"] == ["A", "B"]
    assert ledger["arms"]["bounded"]["edit"] == ["A"]


@pytest.mark.parametrize(
    "kind", ["edit", "role", "order", "id", "time", "rpc", "source", "deleted", "extra"]
)
def test_contact_receipt_changes(kind):
    data = strict_json(FILES[0])
    first = data["observations"][0]
    if kind == "edit":
        first["after"]["directory"]["edit"] = ["A"]
    if kind == "role":
        first["before"]["directory_role"] = 1
    if kind == "order":
        data["observations"].reverse()
    if kind == "id":
        first["account"] = "different"
    if kind == "time":
        data["timings"]["total_ms"] = 1
    if kind == "rpc":
        data["timings"]["rpc"]["write"] -= 1
    if kind == "source":
        data["source"]["directory"].clear()
    if kind == "deleted":
        data["observations"].pop()
    if kind == "extra":
        first["before"]["hidden"] = True
    with pytest.raises(ValueError):
        verify(data)
