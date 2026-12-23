"""Offline fixture transcripts. These tests do not start PostgreSQL or Docker."""

import json
import sys
from copy import deepcopy

import pytest

from accessrisk.enterprise_fixture import PERMITTED_FIELDS
from scripts import verify_shared_pg as pg


@pytest.fixture(scope="module")
def study():
    from accessrisk.shared_review import build_study

    return build_study()


def test_projections_use_separate_approved_action_fields():
    actions = ("order_lookup", "order_summary", "order_export", "phone_plain", "order_lookup")
    expected = []
    for bit, action in zip((1, 2, 4, 8, 16), actions, strict=True):
        asset, fields = PERMITTED_FIELDS[action].split(":")
        region = "south" if bit == 16 else "east"
        expected.extend((bit, f"{region}_{asset}", f) for f in fields.split())
    assert expected == pg.CELLS
    assert len(set(expected)) == 21


def _login(login, mask, keep=False, temporary=False):
    acl = "".join("1" if mask & bit else "0" for bit, _, _ in pg.CELLS)
    yield f"{login}|t|{'t' if keep else 'f'}|{'t' if temporary else 'f'}|{acl}"
    for bit, table, column in pg.CELLS:
        if mask & bit:
            yield "t"
            yield f"cell {table}.{column} 00000 1"
        else:
            yield f"cell {table}.{column} 42501 0"


def _transcript(case, name):
    prefix = f"sr_{case}_{name}"
    # Independent expected masks for the six service staff and the dispatcher.
    separate = case in ("duty", "expiry")
    service, dispatcher = {
        "original": (15, 15),
        "local": (1, 5),
        "cheap": (1 if separate else 3, 7),
        "least": (1, 5),
        "reused": (1, 1),
        "off": (0, 0),
    }[name]
    lines = ["rollback|t"] if prefix == "sr_base_original" else []
    for day in (1, 3, 4, 30):
        lines.append(f"day {day}")
        for number in (103, 105, 106, 107, 108, 109, 110, 111):
            keep = name not in ("off", "local") and not (separate and name in ("cheap", "least"))
            mask = service
            if number in (108, 109):
                keep = name == "original"
                mask = 15 if keep else 0
            if number == 108:
                mask |= 16
            lines.extend(_login(f"{prefix}_e{number}", mask, keep))
        if case != "base":
            keep = name not in ("off", "local")
            temporary = case == "expiry" and day <= 3
            mask = dispatcher | (4 if temporary else 0)
            lines.extend(_login(f"{prefix}_e901", mask, keep, temporary))
    lines.extend(_login(f"{prefix}_q_only", 1))
    lines.extend(_login(f"{prefix}_b_only", 2))
    return "\n".join([*lines, "finished"])


def test_entire_transcript_and_distinct_denominators(study):
    pg.validate(study)
    observations = iter(
        [
            "170012|t",
            *(
                _transcript(case, name)
                for case in ("base", "duty", "split", "expiry")
                for name in ("original", "local", "cheap", "least", "reused", "off")
                if not (name == "local" and case in ("duty", "expiry"))
            ),
        ]
    )

    class Fixture:
        def sql(self, _):
            return next(observations)

    report = pg.verify(Fixture(), study)
    assert next(observations, None) is None
    assert report["postgres"] == "17.12"
    assert report["totals"] == {
        "cases": 4,
        "plans": 22,
        "infeasible_local": 2,
        "person_days": 768,
        "east_cells": 11520,
        "east_visible": 4664,
        "east_denied": 6856,
        "south_cells": 4608,
        "south_visible": 528,
        "south_denied": 4080,
        "control_logins": 44,
        "control_cells": 924,
        "control_visible": 198,
        "control_denied": 726,
        "cells": 17052,
    }
    expiry = report["cases"][-1]["plans"]
    assert expiry["local"] is None
    assert [d["dispatcher_export"] for d in expiry["reused"]["days"]] == [4, 4, 0, 0]
    assert [d["dispatcher_export"] for d in expiry["original"]["days"]] == [4, 4, 4, 4]
    assert expiry["reused"]["projected"]["missing"] == 108
    assert expiry["reused"]["projected"]["first"] == 4
    assert "sr_base_" not in json.dumps(report)


def test_sql_preserves_other_roles_and_uses_fresh_logins(study):
    plan = study["cases"][-1]["plans"]["reused"]
    sql = pg.batch("expiry", "reused", plan).replace("sr_expiry_reused_", "")
    assert "GRANT orders TO order_admin WITH INHERIT TRUE, SET FALSE;" in sql
    assert "GRANT order_admin TO legacy" in sql
    assert "GRANT legacy TO e106" in sql and "GRANT legacy TO e110" in sql
    assert "REVOKE moved FROM e108;" in sql and "REVOKE order_admin FROM moved;" not in sql
    assert "REVOKE board FROM order_admin;" in sql and "FROM board;" not in sql
    assert "REVOKE SELECT (customer_id, phone) ON public.east_customer FROM order_admin;" in sql
    assert sql.index("day 3") < sql.index("REVOKE temporary FROM e901;") < sql.index("day 4")
    assert sql.count(r"\connect - e901") == 4 and "SET ROLE" not in sql
    assert sql.count(":SQLSTATE :ROW_COUNT") == sql.count("has_column_privilege(") == 38 * 21
    assert "SELECT *" not in sql and "session_user=current_user" in sql


@pytest.mark.parametrize(
    "before,after",
    [
        ("rollback|t", "rollback|f"),
        ("day 4", "day 30"),
        ("e103|t|t|f", "e105|t|t|f"),
        ("e103|t|t|f", "e103|f|t|f"),
        ("e103|t|t|f", "e103|t|f|f"),
        ("e103|t|t|f|111", "e103|t|t|f|101"),
        ("t\ncell east_order_masked.order_id", "f\ncell east_order_masked.order_id"),
        ("cell east_order_masked.order_id", "cell east_order_masked.region"),
        ("00000 1", "00000 0"),
        ("00000 1", "00000 2"),
        ("42501 0", "00000 0"),
        ("42501 0", "42P01 0"),
        ("finished", "finished\nunexpected"),
    ],
)
def test_rejects_unreliable_selects(study, before, after):
    raw = _transcript("base", "original")
    assert before in raw
    with pytest.raises(ValueError):
        pg.assess(study["cases"][0], "original", raw.replace(before, after, 1))


def test_same_width_wrong_region_and_tampered_rollup_fail(study):
    with pytest.raises(ValueError, match="field set"):
        pg.read_login(_login("test", 1), "test", False, False, 16)
    case = deepcopy(study["cases"][-1])
    case["plans"]["reused"]["rows"][-1]["first"] = 1
    with pytest.raises(ValueError, match="item-days"):
        pg.assess(case, "reused", _transcript("expiry", "reused"))
    raw = _transcript("expiry", "original").replace("_e901|t|t|t", "_e901|t|t|f", 1)
    with pytest.raises(ValueError, match="membership"):
        pg.assess(case, "original", raw)


def test_validate_rejects_drift_before_running_sql(study):
    for key, value in (("id", "other"), ("add", 4), ("keep", 1), ("start", 16)):
        changed = deepcopy(study)
        changed["cases"][0]["plans"]["cheap"]["rows"][0][key] = value
        with pytest.raises(ValueError):
            pg.validate(changed)


def test_existing_output_is_untouched(monkeypatch, tmp_path):
    target = tmp_path / "prior.json"
    target.write_text("prior")
    monkeypatch.setattr(sys, "argv", ["verify_shared_pg.py", "--output", str(target)])
    monkeypatch.setattr(pg, "run", lambda: pytest.fail("Unexpected database call"))
    with pytest.raises(SystemExit):
        pg.main()
    assert target.read_text() == "prior"
