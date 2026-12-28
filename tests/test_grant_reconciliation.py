"""Offline duty checks with an independent rectangular visibility oracle."""

import json
import subprocess
import sys
from itertools import product

import pytest

from accessrisk.grant_reconciliation import reconcile
from research.grant_reconciliation import run
from research.grant_reconciliation.enumerate_cells import (
    AREAS,
    COLUMNS,
    FIELDS,
    assignment,
    check,
    measure,
    observation,
)


def test_new_probes_against_all_regional_duties_and_column_subsets_with_selector():
    result = measure()
    check(result)
    assert result["synthetic"] and result["database_queries"] == 0
    assert result["comparisons"] == 15 * 16 * 64 == 15360
    assert result["same_count"] == 1440
    assert result["match"] == 15 and result["same_count_mismatch"] == 1425


def test_mask_failure_keeps_the_cell_visible_and_is_local_to_its_region():
    jobs = assignment(["west", "north"])
    probe = observation(["west", "north"], bad={"north"})
    result = reconcile(jobs, probe)
    assert result["status"] == "mismatch" and result["counts"]["visible"] == 12
    assert result["bad_mask"] == [["north", "phone"]]
    assert result["extra"] == result["missing"] == []


def test_matching_cells_with_unattributed_access_cannot_certify_a_role():
    jobs = assignment(["west"])
    probe = observation()
    jobs["paths"]["group"] = probe["paths"]["group"] = None
    probe["probe"]["group_path"] = False
    assert reconcile(jobs, probe) == {"status": "unverified", "reason": "paths"}


def test_synthetic_probes_cannot_hide_invalid_area_column_or_mask_settings():
    for kwargs in ({"visible": ["other"]}, {"columns": ["unknown"]}, {"bad": ["north"]}):
        with pytest.raises(ValueError, match="Invalid synthetic projection"):
            observation(**kwargs)


@pytest.mark.parametrize(
    "change,reason",
    [
        ({"subject": "P613"}, "binding"),
        ({"point": "run_15.phase_7"}, "binding"),
        ({"point": None}, "binding"),
        ({"paths": {"group": 91}}, "binding"),
        ({"paths": {"direct": None, "group": 92}}, "binding"),
        ({"asset": "order_detail"}, "projection"),
        ({"action": "order_export"}, "projection"),
        ({"regions": list(reversed(AREAS))}, "projection"),
        ({"columns": list(COLUMNS[:-1])}, "projection"),
        ({"extra": "DO_NOT_ECHO"}, "binding"),
        ({"probe": None}, "probe"),
    ],
)
def test_refuse_wrong_or_missing_observation_binding(change, reason):
    result = reconcile(assignment(["west"]), observation() | change)
    assert result == {"status": "unverified", "reason": reason}


@pytest.mark.parametrize(
    "change,reason",
    [
        ({"paths": {"direct": None, "group": True}}, "binding"),
        ({"paths": {"direct": 91, "group": 91}}, "binding"),
        ({"paths": {"direct": None, "group": None}}, "paths"),
        ({"point": ""}, "binding"),
        ({"subject": "P000"}, "binding"),
        ({"subject": "DO_NOT_ECHO"}, "binding"),
    ],
)
def test_even_matching_identifiers_must_be_valid_and_consistent(change, reason):
    result = reconcile(assignment(["west"]) | change, observation() | change)
    assert result == {"status": "unverified", "reason": reason}


@pytest.mark.parametrize(
    "change,reason",
    [
        ({"table_select": 0}, "probe"),
        ({"table_select": True}, "probe"),
        ({"direct_path": 0}, "paths"),
        ({"group_path": False}, "paths"),
        ({"column_select": [True] * 7}, "probe"),
        ({"column_select": [1] * 7}, "probe"),
        ({"cells": []}, "probe"),
        ({"cells": [["visible"] * 6] * 4}, "probe"),
        ({"cells": [["visible"] * 5 + ["filtered", "denied"]] * 4}, "probe"),
        ({"mask": ["unobserved"] * 4}, "probe"),
        ({"mask": ["verified"] * 4}, "probe"),
        ({"record": "DO_NOT_ECHO"}, "probe"),
    ],
)
def test_refuse_inconsistent_observation(change, reason):
    measured = observation()
    measured["probe"].update(change)
    assert reconcile(assignment(["west"]), measured) == {
        "status": "unverified",
        "reason": reason,
    }


@pytest.mark.parametrize(
    "jobs",
    [
        [],
        [{"duty": "ended", "region": "west"}],
        [{"duty": "summary", "region": "west"}],
        [{"duty": "identity", "region": "west"}],
        [{"duty": "unknown", "region": "west"}],
        [{"duty": "track", "region": "all"}],
        [{"duty": "track", "region": "west"}] * 2,
    ],
)
def test_no_silent_partial_or_empty_duty_match(jobs):
    assert reconcile(assignment([]) | {"duties": jobs}, observation()) == {
        "status": "unverified",
        "reason": "duty",
    }


def test_saved_experiment_each_cell_against_the_continuing_duty():
    raw = run.SNAPSHOT.read_bytes()
    original = run.recorded(raw)
    with pytest.raises(ValueError, match="Unrecognized"):
        run.recorded(raw.replace(b"verified", b"mismatch", 1))
    study = run.study()
    assert study == json.loads(run.OUTPUT.read_bytes())
    assert study["totals"] == {
        "cases": 10,
        "match": 2,
        "cells": 280,
        "required": 60,
        "visible": 74,
        "missing": 17,
        "extra": 31,
        "bad_mask": 1,
        "denied": 72,
        "filtered": 134,
        "missing_denied": 11,
        "missing_filtered": 6,
    }
    for before, after in zip(original["cases"], study["cases"], strict=True):
        assert before["id"] == after["id"]
        assert before["passed"] == after["original_passed"]
        assert before["expected"] == after["original_expected"]
        assert (after["status"] == "match") == (before["id"] in ("matched", "repaired"))
        for (i, r), (j, c) in product(enumerate(AREAS), enumerate(COLUMNS)):
            needed = r == "east" and c in FIELDS
            seen = before["cells"][i][j] == "visible"
            assert ([r, c] in after["missing"]) == (needed and not seen)
            assert ([r, c] in after["extra"]) == (seen and not needed)
            assert ([r, c] in after["bad_mask"]) == (
                c == "phone" and before["mask"][i] == "mismatch"
            )


def test_effect_of_overlapping_paths_and_lossy_schedule_mapping():
    study = run.study()
    cases = {row["id"]: row for row in study["cases"]}
    assert cases["residual"]["counts"]["visible"] == 6
    assert cases["residual"]["counts"]["missing"] == cases["residual"]["counts"]["extra"] == 4
    assert cases["revoked"]["original_passed"] and cases["revoked"]["status"] == "mismatch"
    interaction = study["interaction"]
    assert (interaction["union"], interaction["both"]) == (10, 14)
    columns = ["order_id", "state", "case_status", "service"]
    assert interaction["only_together"] == [["south", c] for c in columns]
    assert interaction["inherited_to_residual"] == {
        "visibility_lost": 8,
        "new_missing": [["east", c] for c in columns],
        "extra_removed": [["south", c] for c in columns],
    }
    models = study["model"]["cases"]
    assert [m["reason"] for m in models] == ["fixed", "held_for_future"]
    assert all(m["remove"] == [1] and m["keep"] == [2] and not m["lost_item_days"] for m in models)


def test_cli_standalone_replay_and_named_point():
    command = [sys.executable, "-ISB", run.__file__]
    subprocess.run([*command, "--check"], capture_output=True, check=True)
    selected = subprocess.run([*command, "--case", "bad_mask"], capture_output=True, check=True)
    assert json.loads(selected.stdout)["bad_mask"] == [["east", "phone"]]
