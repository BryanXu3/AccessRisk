"""Replay the committed observation table without Docker or a working database."""

import json
from copy import deepcopy

import pytest

from research.review_commit import model
from research.review_commit.model import OBSERVATIONS, Gaps, oracle, verify
from research.review_commit.postgres import fixture_sql, insert
from scripts.study_governance_batch import encode


@pytest.fixture(scope="module")
def recorded():
    return json.loads(OBSERVATIONS.read_bytes())


def test_daily_counterexamples():
    cases = oracle()
    assert cases["delayed"] == Gaps(0, 45, 45, 0)
    assert cases["duplicate"] == Gaps(0, 270, 0, 9)
    assert cases["prior"] == Gaps(120, 60, 0, 10)
    assert cases["retained"] == cases["separate"] == Gaps(0, 0, None, 0)


@pytest.mark.parametrize("change", ["date", "dictionary", "region", "membership", "duplicate"])
def test_matching_input_label_and_gap_counts_cannot_hide_changed_evidence(
    tmp_path, monkeypatch, recorded, change
):
    raw = model.SNAPSHOT.read_bytes()
    path = tmp_path / "inventory.js"
    path.write_bytes(raw)
    monkeypatch.setattr(model, "SNAPSHOT", path)
    data = json.loads(raw.decode().removeprefix("window.GOVERNANCE_BATCH = ").removesuffix(";\n"))
    row = next(p for p in data["people"] if p["id"] == "S02375")
    assert encode(data) == raw
    model.subjects()  # A valid first call must never cache the file being checked.
    if change == "date":
        data["as_of"] = "2030-01-01"
    elif change == "dictionary":
        data["policy_atoms"].reverse()
    elif change == "region":
        # Moving both sides of the coverage relation preserves all aggregate losses.
        for post in row["posts"]:
            if post["region"] == "north":
                post["region"] = "south"
        for grant in row["grants"]:
            grant["scope"] = "south"
    elif change == "membership":
        row["grants"][0]["via"] = "direct"
    else:
        data["people"].append(row)
    assert data["input_sha256"] == model.DATA_ID
    path.write_bytes(encode(data))
    with pytest.raises(ValueError, match="Inventory snapshot differs"):
        verify(recorded)
    with pytest.raises(ValueError, match="Inventory snapshot differs"):
        fixture_sql()  # Only construct the SQL. No container is started.


def test_missing_inventory_stops_replay(tmp_path, monkeypatch, recorded):
    monkeypatch.setattr(model, "SNAPSHOT", tmp_path / "missing.js")
    with pytest.raises(ValueError, match="Missing synthetic inventory"):
        verify(recorded)


def test_balanced_design(recorded):
    table = verify(recorded)
    assert sum(row["schedules"] for row in table.values()) == 72
    assert all(row["gaps"] == 8 for key, row in table.items() if key in ("rc", "rr", "preview"))
    assert table["revision_today"]["gaps"] == 2
    for method in ("revision_term", "serial"):
        assert table[method]["holds"] == 8
        assert table[method]["commits"] == 16
        assert table[method]["gaps"] == 0


@pytest.mark.parametrize(
    "field,value",
    [
        ("committed", "BA"),
        ("preview", [0, False]),
        ("preview", [1, 0]),
        ("lost", 0),
        ("first", 45),
        ("first", False),
        ("prior", 270),
        ("restart", "40001"),
        ("recheck", 5),
        ("unrelated", "extra"),
    ],
)
def test_mismatch_is_visible(recorded, field, value):
    data = deepcopy(recorded)
    data["trials"][0][field] = value
    with pytest.raises(ValueError):
        verify(data)


def test_misclassified_restart_or_missing_trial(recorded):
    data = deepcopy(recorded)
    row = next(t for t in data["trials"] if t["case"] == "delayed" and t["method"] == "serial")
    row["restart"] = None
    with pytest.raises(ValueError, match="Serialization conflict"):
        verify(data)
    data["trials"].pop()
    with pytest.raises(ValueError, match="Schedules"):
        verify(data)


@pytest.mark.parametrize("cell", ["1", True, -1, 1.0, 10000])
def test_only_fixed_small_integers_are_rendered(cell):
    with pytest.raises(ValueError, match="Invalid index"):
        insert("covers", [(1, cell, 3)])
