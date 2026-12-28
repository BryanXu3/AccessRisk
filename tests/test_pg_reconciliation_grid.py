"""Offline grid audit. Read saved V/D/F markers without a driver or database."""

import json
import re
import subprocess
import sys
from collections import Counter
from itertools import combinations, product
from pathlib import Path

import pytest

from research.grant_reconciliation.database import run

# Independent transcription of the reader's probe order and the duty contract.
AREAS = ("east", "south", "west", "north")
COLUMNS = ("order_id", "region", "phone", "state", "case_status", "service", "control_only")
CELLS = tuple(product(AREAS, COLUMNS))
COLUMN_BITS = (16, 0, 32, 64, 128, 256, 512)  # region is always readable
DUTIES = {
    regions: set(product(regions, COLUMNS[:6]))
    for size in range(1, 5)
    for regions in combinations(AREAS, size)
}


@pytest.fixture(scope="module")
def saved():
    return json.loads(run.RESULTS.read_bytes())


def _check_setting(code, text):
    """Each selector proves row visibility separately from the optional columns."""
    assert re.fullmatch("[VDF]{28}", text)
    for index, marker in enumerate(text):
        row, column = divmod(index, 7)
        bit = COLUMN_BITS[column]
        if bit and not (code & bit):
            assert marker == "D"
        else:
            assert marker == ("V" if code & (1 << row) else "F")


def _answer(text, required):
    # The expected result uses only the observation and a hand-built job set.
    states = dict(zip(CELLS, text, strict=True))
    visible = {cell for cell, state in states.items() if state == "V"}
    missing = required - visible
    extra = visible - required
    return {
        "status": "match" if visible == required else "mismatch",
        "missing": [list(cell) for cell in CELLS if cell in missing],
        "extra": [list(cell) for cell in CELLS if cell in extra],
        "bad_mask": [],
        "counts": {
            "required": len(required),
            "visible": len(visible),
            "missing": len(missing),
            "extra": len(extra),
            "denied": text.count("D"),
            "filtered": text.count("F"),
            "bad_mask": 0,
            "missing_denied": sum(states[cell] == "D" for cell in missing),
            "missing_filtered": sum(states[cell] == "F" for cell in missing),
        },
    }


def test_all_recorded_cells_and_all_duties(saved):
    records = saved["cells"]
    assert len(records) == len(set(records)) == 1024
    states = Counter()
    histogram = Counter()
    assessed = matches = 0
    for code, text in enumerate(records):
        _check_setting(code, text)
        states.update(text)
        point = run.replay(code, text)
        for regions, required in DUTIES.items():
            expected = _answer(text, required)
            assert run.question(point, regions) == expected, (code, regions)
            assessed += 1
            matches += expected["status"] == "match"
            if len(required) == text.count("V"):
                histogram[str(len(expected["missing"]))] += 1

    equal = sum(histogram.values())
    assert (assessed, equal, matches, equal - matches) == (15360, 1440, 15, 1425)
    assert states == {"D": 12288, "F": 8192, "V": 8192}
    assert saved["totals"] == {
        "probes": len(records),
        "duty_sets": len(DUTIES),
        "comparisons": assessed,
        "same_count": equal,
        "match": matches,
        "same_count_mismatch": equal - matches,
        "same_count_by_missing": dict(histogram),
        "probes_per_setting": len(CELLS),
        "metadata_checks_per_reader": len(records),
        "statements_per_reader": sum(states.values()),
        "per_reader": {"visible": states["V"], "denied": states["D"], "filtered": states["F"]},
    }


def test_only_fixed_metadata_and_redacted_markers_are_saved(saved):
    assert re.fullmatch(r"17\.[0-9]{1,4}", saved["postgres"])
    assert saved["synthetic"] is True
    assert saved == {
        "schema": "accessrisk/pg-grid-1",
        "postgres": saved["postgres"],
        "synthetic": True,
        "regions": list(AREAS),
        "columns": list(COLUMNS),
        "selection_bits": [*AREAS, *[c for c in COLUMNS if c != "region"]],
        "statements": ["direct", "prepared"],
        "cells": saved["cells"],
        "totals": saved["totals"],
    }
    text = json.dumps(saved)
    for private in ("****", "ga_reader", "ga_relief", "fixture_owner", "SELECT ", "/tmp/", "pid"):
        assert private not in text


def _synthetic_reply(text):
    """Generate a new test transcript. The compact snapshot does not store raw replies."""
    grants = ["f" if state == "D" else "t" for state in text[:7]]
    lines = ["reader|t|f|f|t|" + "|".join(grants)]
    for i, state in enumerate(text):
        row, col = divmod(i, 7)
        if state == "V":
            lines.append("verified" if col == 2 else "seen")
        meta = {"V": "00000 1", "D": "42501 0", "F": "00000 0"}[state]
        lines.append(f"cell {row} {col} {meta}")
    return "\n".join([*lines, "finished"])


@pytest.fixture(scope="module")
def replies(saved):
    return [_synthetic_reply(text) for text in saved["cells"]]


def test_writer_round_trip_and_incomplete_sweep(saved, replies):
    assert run.measured(saved["postgres"], replies) == saved
    with pytest.raises(ValueError):
        run.measured(saved["postgres"], replies[:-1])


@pytest.mark.parametrize(
    "old,new",
    [
        ("verified", "mismatch"),  # same cell visibility, wrong phone suffix
        ("verified", "PRIVATE_SAMPLE"),
        ("reader|t|f|f|t|", "reader|t|f|t|f|"),  # same cells, wrong active path
        ("reader|t|", "reader|f|"),
        ("cell 0 2", "cell 1 2"),
        ("42501 0", "42P01 0"),
        ("00000 1", "00000 2"),
        ("00000 0", "42501 0"),
        ("finished", ""),
    ],
)
def test_writer_checks_more_than_visibility_before_compressing(saved, replies, old, new):
    raw = replies.copy()
    # Setting 33 makes east phone visible. Other rows have readable but filtered phones.
    assert old in raw[33]
    raw[33] = raw[33].replace(old, new, 1)
    with pytest.raises(ValueError) as exc:
        run.measured(saved["postgres"], raw)
    assert "PRIVATE_SAMPLE" not in str(exc.value)


def test_missing_reordered_and_invalid_cells_are_rejected(saved):
    cells = saved["cells"]
    for invalid in (
        cells[1:],
        [cells[1], cells[0], *cells[2:]],
        [cells[0], *cells[:-1]],
        [cells[0][:-1], *cells[1:]],
        ["X" + cells[0][1:], *cells[1:]],
    ):
        with pytest.raises(ValueError):
            run.verify(saved | {"cells": invalid})
    for code in (True, -1, 1024):
        with pytest.raises(ValueError):
            run.replay(code, cells[0])


def test_wrong_order_or_metadata_cannot_relabel_valid_observations(saved):
    for change in (
        {"regions": list(reversed(AREAS))},
        {"totals": saved["totals"] | {"same_count": 1441}},
        {"postgres": "16.12"},
    ):
        with pytest.raises(ValueError):
            run.verify(saved | change)


def _cli(*args):
    result = subprocess.run(
        [sys.executable, "-ISB", run.__file__, *args],
        capture_output=True,
        check=True,
        text=True,
        timeout=30,
    )
    assert not result.stderr
    return result.stdout


def test_offline_cli_replays_two_equal_counts_with_different_work_evidence(saved):
    line = _cli("--check")
    prefix = f"Saved PostgreSQL {saved['postgres']} "
    assert line.startswith(prefix)
    assert json.loads(line[len(prefix) :]) == saved["totals"]
    history = json.loads((Path(run.__file__).parents[1] / "results.json").read_bytes())
    prior = {case["id"]: case for case in history["cases"]}
    for code, name in ((547, "residual"), (497, "matched")):
        result = json.loads(_cli("--case", str(code), "east"))
        assert result == _answer(saved["cells"][code], DUTIES[("east",)])
        assert result["counts"]["visible"] == result["counts"]["required"] == 6
        assert result["counts"]["missing"] == (4 if code == 547 else 0)
        # Cell-level agreement only. The two experiments bind different subjects and roles.
        assert result == {key: prior[name][key] for key in result}
