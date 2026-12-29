"""The audit asks what could still be true, without observing any hidden cells."""

import json
import subprocess
import sys

import pytest

from research.grant_reconciliation.audit import run


@pytest.fixture(scope="module")
def model():
    data, _ = run.read_grid()
    return run.Audit(data["cells"])


def observe(row, order):
    return [(run.CELLS[i], row[i]) for i in order]


def test_rebuild_report_and_lower_bounds():
    report = run.study(*run.read_grid())
    assert run.encode(report) == run.OUTPUT.read_bytes()
    assert report["database_queries"] == 0
    ref = report["independent_checks"]
    assert ref["best_remaining"] == [1023, 255, 63, 15, 3, 1, 0]
    assert ref["binary_lower_bound"] == 9
    assert ref["first_divergence_counts"] == [768, 192, 48, 12, 2, 1]
    assert ref["stress"]["missed_after_paired"] == 22
    assert report["separate_mask_control"]["east"] == "mismatch"
    plans = report["strategies"]
    assert plans["row"]["first_unique"] == 22
    assert plans["paired_binary"]["remaining"][-1] == 26
    assert plans["approved_only"]["remaining"][-1] == 15
    assert plans["sparse"]["visible_on_target"] == ["east.order_id"]


@pytest.mark.parametrize("name", ["paired", "sparse", "row"])
def test_every_setting_and_every_prefix_has_sound_candidates(model, name):
    order = model.order(name)
    assert sorted(order) == list(range(28))
    goal = model.goal
    for length in range(29):
        indices = order[:length]
        result = model.assess(observe(goal, indices))
        matching = {
            i for i, row in enumerate(model.rows) if all(row[c] == goal[c] for c in indices)
        }
        assert result["compatible_settings"] == len(matching)
        assert result["unchecked_or_unknown"] == 28 - length
        assert result["phone_value"] == "not_assessed"
        if matching == {497}:
            assert result["model_status"] == "target_only"
            assert result["counterexample"] is None and result["next"] is None
        else:
            assert result["model_status"] == "ambiguous"
            other = result["counterexample"]
            assert other["setting"] in matching - {497}
            q = run.CELLS.index(result["next"]["cell"])
            assert model.rows[other["setting"]][q] == other["answer"] != goal[q]
            assert q not in indices
            assert result["next"]["alternatives_if_expected"] == sum(
                model.rows[i][q] == goal[q] for i in matching - {497}
            )

    first = 22 if name == "row" else 6
    for i, row in enumerate(model.rows):
        result = model.assess(observe(row, order[:first]))
        assert result["model_status"] == ("target_only" if i == 497 else "target_excluded")
        assert result["compatible_settings"] >= 1


def test_ambiguous_prefix_and_indirect_then_direct_error(model):
    result = model.assess(observe(model.goal, model.schedule()[:3]))
    assert result["counterexample"] == {
        "setting": 369,
        "answer": "D",
        "visibility_errors": ["east.case_status"],
    }
    assert result["next"] == {
        "cell": "north.case_status",
        "expected": "F",
        "alternatives_if_expected": 3,
        "retry_unknown": False,
    }
    fourth = observe(model.rows[369], model.schedule()[:4])
    excluded = model.assess(fourth)
    assert excluded["model_status"] == "target_excluded"
    assert excluded["direct_visibility_errors"] == []
    direct = model.assess(fourth + [("east.case_status", "D")])
    assert direct["direct_visibility_errors"] == ["east.case_status"]


def test_timeout_cannot_complete_a_certificate(model):
    pairs = observe(model.goal, model.schedule()[:5])
    base = model.assess(pairs)
    for region in run.pg.grid.AREAS:
        pairs.append((f"{region}.control_only", "U"))
    unknown = model.assess(pairs)
    assert base["compatible_settings"] == unknown["compatible_settings"] == 2
    assert base["unchecked_or_unknown"] == unknown["unchecked_or_unknown"] == 23
    assert unknown["next"]["retry_unknown"] is True
    assert unknown["model_status"] == "ambiguous"
    assert unknown["counterexample"]["setting"] == 1009


def test_single_unmodeled_leak_and_no_silent_use_of_hidden_cells(model):
    changed = model.goal[:9] + "V" + model.goal[10:]
    prefix = model.assess(observe(changed, model.schedule()))
    assert prefix == model.assess(observe(model.goal, model.schedule()))
    assert prefix["model_status"] == "target_only"
    result = model.assess(observe(changed, model.schedule() + (9,)))
    assert result["model_status"] == "outside_grid" and result["compatible_settings"] == 0
    assert result["direct_visibility_errors"] == ["south.phone"]
    assert result["next"] is None


@pytest.mark.parametrize(
    "pairs",
    [
        [("east.phone", "V"), ("east.phone", "F")],
        [("east.phone", "V"), ("east.phone", "V")],
        [("unrecognized", "F")],
        [("east.phone", "")],
        [("east.phone", "VF")],
        [("east.phone", None)],
    ],
)
def test_bad_inputs_are_not_denials(model, pairs):
    with pytest.raises(ValueError):
        model.assess(pairs)


def test_reject_unknown_in_source_grid(model):
    with pytest.raises(ValueError):
        run.Audit(["U" * 28, *model.rows[1:]])


def test_cli_in_isolated_mode_from_another_directory(tmp_path):
    cmd = [sys.executable, "-ISB", run.__file__]
    result = subprocess.run(
        [*cmd, "--observe", "east.phone=V", "south.order_id=F", "west.state=F"],
        check=True,
        cwd=tmp_path,
        capture_output=True,
    )
    assert json.loads(result.stdout)["counterexample"]["setting"] == 369
    invalid = subprocess.run([*cmd, "--case", "-1"], cwd=tmp_path, capture_output=True, check=False)
    assert invalid.returncode == 2 and not invalid.stdout
