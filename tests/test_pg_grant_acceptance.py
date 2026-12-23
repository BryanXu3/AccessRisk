"""Offline checks. The test suite never invokes Docker or opens a database socket."""

import json
from pathlib import Path

import pytest

from accessrisk import pg_grant_acceptance as contract
from scripts import verify_pg_grant_acceptance as runner

# Hand-transcribed consequences of each SQL step. V = visible, F = filtered, D = denied.
# The column order and region order do not depend on the implementation under test.
NORMAL = ("VVVVVVD", "FFFFFFD", "FFFFFFD", "FFFFFFD")
SPEC = {
    "matched": NORMAL,
    "missing_column": ("VVVVVDD", "FFFFFDD", "FFFFFDD", "FFFFFDD"),
    "wide_rows": ("VVVVVVD",) * 4,
    "table_grant": ("VVVVVVV", "FFFFFFF", "FFFFFFF", "FFFFFFF"),
    "inherited": ("VVVVVVV", "VVVVVVV", "FFFFFFF", "FFFFFFF"),
    "residual": ("DVVDDDV", "DVVDDDV", "DFFDDDF", "DFFDDDF"),
    "no_policy": ("FFFFFFD",) * 4,
    "bad_mask": NORMAL,
    "repaired": NORMAL,
    "revoked": ("DDDDDDD",) * 4,
}


def _reader(name):
    rows = SPEC[name]
    flags = [
        True,
        name == "table_grant",
        name not in {"residual", "revoked"},
        name in {"inherited", "residual"},
        *(c != "D" for c in rows[0]),
    ]
    lines = ["reader|" + "|".join("t" if v else "f" for v in flags)]
    for r, row in enumerate(rows):
        for c, value in enumerate(row):
            if value == "V":
                mask = "mismatch" if name == "bad_mask" else "verified"
                lines.append(mask if c == 2 else "seen")
            code = {"V": "00000 1", "F": "00000 0", "D": "42501 0"}[value]
            lines.append(f"cell {r} {c} {code}")
    return "\n".join([*lines, "finished"])


def test_live_snapshot_matches_independently_enumerated_cells_and_mask_truth():
    contract.check_approval()
    data = contract.summarize("17.12", {name: _reader(name) for name in SPEC})
    assert contract.encode(data) == runner.WEB.read_bytes()
    assert tuple(SPEC) == tuple(r["id"] for r in data["cases"]) == tuple(runner.CHANGES)
    assert data["regions"] == ["east", "south", "west", "north"]
    assert data["columns"] == [
        "order_id",
        "region",
        "phone",
        "state",
        "case_status",
        "service",
        "control_only",
    ]
    assert data["totals"] == {
        "scenarios": 10,
        "passed": 3,
        "cells": 280,
        "visible": 74,
        "denied": 72,
        "filtered": 134,
        "extra": 33,
        "missing": 7,
        "bad_mask": 1,
    }
    assert {r["id"] for r in data["cases"] if r["passed"]} == {"matched", "repaired", "revoked"}
    assert not any(s in json.dumps(data) for s in ("****", "ga_reader", "session", "pid"))
    for row in data["cases"]:
        n = row["counts"]
        assert n["visible"] + n["filtered"] + n["denied"] == 28
        assert n["visible"] - n["extra"] + n["missing"] == n["expected"]
        actual = tuple(
            "".join({"visible": "V", "filtered": "F", "denied": "D"}[s] for s in states)
            for states in row["cells"]
        )
        assert actual == SPEC[row["id"]]


def test_same_acl_can_have_different_rows_and_masks():
    results = {s.key: contract.assess(s, _reader(s.key)) for s in contract.SCENARIOS}
    keys = ["matched", "wide_rows", "no_policy", "bad_mask", "repaired"]
    assert all(not results[k]["table_select"] for k in keys)
    assert len({tuple(results[k]["column_select"]) for k in keys}) == 1
    assert [results[k]["counts"]["visible"] for k in keys] == [6, 24, 0, 6, 6]
    assert results["matched"]["cells"] == results["bad_mask"]["cells"]
    assert results["bad_mask"]["mask"] == ["mismatch", *(["unobserved"] * 3)]
    assert results["repaired"]["mask"] == ["verified", *(["unobserved"] * 3)]
    assert results["residual"]["counts"]["extra"] == 6
    assert results["inherited"]["counts"]["extra"] == 8
    assert results["missing_column"]["counts"]["missing"] == 1
    assert results["table_grant"]["counts"]["extra"] == 1


def test_equal_count_in_wrong_region_is_both_over_and_under_granted():
    wrong = _reader("matched").replace("cell 0 ", "cell X ").replace("cell 1 ", "cell 0 ")
    lines = wrong.splitlines()
    switch = lines.index("cell 0 0 00000 0")
    end = lines.index("cell 2 0 00000 0")
    raw = "\n".join([lines[0], *lines[switch:end], *lines[1:switch], *lines[end:]])
    row = contract.assess(contract.SCENARIOS[0], raw.replace("cell X ", "cell 1 "))
    assert not row["passed"]
    assert row["counts"]["visible"] == row["counts"]["extra"] == row["counts"]["missing"] == 6


def test_zero_rows_do_not_prove_clean_revocation():
    row = contract.assess(contract.SCENARIOS[-1], _reader("no_policy"))
    assert not row["passed"]
    assert row["counts"]["visible"] == row["counts"]["expected"] == 0
    assert row["direct_path"] and any(row["column_select"])


@pytest.mark.parametrize(
    "old,new",
    [
        ("reader|t", "reader|f"),
        ("reader|t|f", "reader|t|t"),
        ("reader|t|f|t|f|t|t", "reader|t|f|t|f|t|f"),
        ("cell 0 0", "cell 0 1"),
        ("cell 0 0 00000 1", "cell 0 0 00000 2"),
        ("cell 0 0 00000 1", "cell 0 0 42501 0"),
        ("seen\ncell 0 0 00000 1", "cell 0 0 42501 0"),
        ("seen\ncell 0 0 00000 1", "cell 0 0 00000 0"),
        ("42501 0", "42P01 0"),
        ("42501 0", "00000 0"),
        ("verified", "seen"),
        ("verified", "DO_NOT_ECHO"),
        ("finished", ""),
        ("finished", "finished\nDO_NOT_ECHO"),
    ],
)
def test_bad_measurements_fail_closed_without_dumping_output(old, new):
    raw = _reader("matched")
    assert old in raw
    with pytest.raises(ValueError) as err:
        contract.decode(raw.replace(old, new, 1))
    assert "DO_NOT_ECHO" not in str(err.value)


@pytest.mark.parametrize("version,omit", [("17.12", True), ("16.12", False), ("17.12x", False)])
def test_version_and_scenario_set_are_required(version, omit):
    raw = {k: _reader(k) for k in SPEC}
    if omit:
        del raw["revoked"]
    with pytest.raises(ValueError):
        contract.summarize(version, raw)


def test_queries_link_every_statement_to_a_status_without_exposing_cells():
    sql = runner.probes()
    assert sql.count("has_column_privilege(") == 7
    assert sql.count("FROM public.order_masked WHERE region=") == 28
    assert sql.count(":SQLSTATE :ROW_COUNT") == 28
    assert sql.count("THEN 'verified' ELSE 'mismatch'") == 4
    assert "SELECT *" not in sql and "SET ROLE" not in sql


def _local(monkeypatch):
    monkeypatch.delenv("DOCKER_CONTEXT", raising=False)
    monkeypatch.setenv("DOCKER_HOST", f"unix://{Path.home()}/.colima/default/docker.sock")


@pytest.mark.parametrize("bad_env", ["DOCKER_HOST", "DOCKER_CONTEXT"])
def test_never_access_another_engine(monkeypatch, tmp_path, bad_env):
    _local(monkeypatch)
    monkeypatch.setenv(bad_env, "alternate")
    monkeypatch.setattr(runner.v3, "docker", lambda *_: pytest.fail("Docker was called"))
    with pytest.raises(RuntimeError, match="Colima"), runner.isolated(tmp_path):
        pytest.fail("Unexpected fixture")


@pytest.mark.parametrize("mode", ["ports", "failure", "existing"])
def test_cleanup_uses_the_new_receipt_only_even_on_failure(monkeypatch, tmp_path, mode):
    _local(monkeypatch)
    image = "sha256:" + "f" * 64
    cid = "a" * 64
    receipt = tmp_path / "owned.cid"
    if mode == "existing":
        receipt.write_text("b" * 64)
    calls = []

    def docker(cmd, *args):
        if cmd == "image":
            return image
        if cmd == "run":
            assert not receipt.exists()
            assert args[args.index("--network") + 1] == "none"
            assert args[args.index("--cidfile") + 1] == str(receipt)
            assert "--pull=never" in args and "--rm" in args
            assert "--tmpfs" in args and "-p" not in args and "--publish" not in args
            receipt.write_text(cid)
            return cid
        if cmd == "container":
            return f"{cid} {image} none true " + ("published" if mode == "ports" else "private")
        if cmd == "exec":
            return "postgres"
        assert cmd == "ps" and args[-1] == "id=" + cid
        return ""

    monkeypatch.setattr(runner.v3, "docker", docker)
    monkeypatch.setattr(runner.v3.Fixture, "sql", lambda *_: "t")
    monkeypatch.setattr(runner.subprocess, "run", lambda args, **kwargs: calls.append(args))
    with pytest.raises(RuntimeError), runner.isolated(tmp_path):
        assert mode == "failure"
        raise RuntimeError("injected interruption")
    assert calls == ([] if mode == "existing" else [["docker", "rm", "--force", cid]])
