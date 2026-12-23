"""Acceptance and mutation checks for the frozen shared-role study."""

import pytest

from scripts import verify_shared_oracle as oracle


def test_complete_snapshot_matches_independent_counts():
    study = oracle.read_snapshot()
    # Six services have six, four, or two feasible bindings depending on the template.
    # Moved and departed staff each have one. Only split offers export independently.
    base = 2 * 6**6 + 4**6 + 12 * 2**6
    duty = 2**6 * (2 + 4 + 2 + 4)
    split = 2 * 6**7 + 4**7 + 2**6 * (6 + 10 + 6 + 10 + 8 * 2)
    assert oracle.verify(study) == {
        "cases": 4,
        "templates": 60,
        "binding_candidates": 15 * (8 * 8 + 9 * 8 + 9 * 16 + 9 * 8),
        "feasible_assignments": base + 2 * duty + split,
        "feasible_templates": 15 + 4 + 15 + 4,
        "plans": 158,
        "nulls": 46,
        "rows": 1371,
    }
    for case in study["cases"]:
        masks = [t["mask"] for t in case["templates"] if t["cheap"]]
        if case["key"] in {"duty", "expiry"}:
            assert masks == [4, 5, 6, 7]
        else:
            assert masks == list(range(1, 16))
    expiry = study["cases"][3]["plans"]
    assert expiry["reused"]["missing"] == (30 - 3) * 4
    assert expiry["reused"]["first"] == 4
    assert expiry["off"]["missing"] == 7 * 6 * 30 + (30 - 3) * 4
    assert expiry["off"]["first"] == 1


@pytest.mark.parametrize(
    ("case", "path", "replacement"),
    [
        (0, ("fingerprint",), "A" * 64),
        (1, ("fingerprint",), "0" * 63),
        (2, ("fingerprint",), "0" * 64 + "\n"),
        (0, ("people", 0, "required"), True),
        (0, ("people", 4, "kind"), "left"),
        (1, ("people", -1, "id"), "E902"),
        (3, ("people", -1, "backup"), 4),
        (0, ("templates", 0, "mask"), True),
        (0, ("templates", 14, "raw", "outside"), 1980.0),
        (0, ("templates", 6, "raw", "rows", 4, "start"), 1),
        (0, ("templates", 4, "cheap", "rows", 0, "keep"), 0),
        (0, ("plans", "least", "rows", 0, "add"), False),
        (1, ("plans", "original", "optional"), 540),
        (2, ("plans", "local", "edits"), 16),
        (2, ("plans", "cheap", "rows", -1, "add"), 8),
        (3, ("plans", "off", "rows", -1, "end"), 4),
        (3, ("plans", "off", "first"), True),
        (3, ("plans", "reused", "first"), 3),
        (3, ("plans", "reused", "rows", -1, "missing"), 120),
        (3, ("templates", 0, "raw", "rows", -1, "start"), 1),
        (3, ("templates", 4, "least", "optional"), 12),
    ],
)
def test_rejects_single_value_tampering(case, path, replacement):
    study = oracle.read_snapshot()
    target = study["cases"][case]
    for item in path[:-1]:
        target = target[item]
    target[path[-1]] = replacement
    with pytest.raises(ValueError, match=str(path[-1])):
        oracle.verify(study)


@pytest.mark.parametrize("objective", ["cheap", "least"])
def test_rejects_other_feasible_optimum_at_either_level(objective):
    other = "least" if objective == "cheap" else "cheap"
    for location in ("plans", "template"):
        study = oracle.read_snapshot()
        base = study["cases"][0]
        target = base["plans"] if location == "plans" else base["templates"][2]
        target[objective] = target[other]
        with pytest.raises(ValueError, match=objective):
            oracle.verify(study)


def test_rejects_unauthorized_grant_and_false_infeasibility():
    study = oracle.read_snapshot()
    _, duty, split, expiry = study["cases"]
    duty["plans"]["local"] = split["plans"]["local"]
    with pytest.raises(ValueError, match="local"):
        oracle.verify(study)
    duty["plans"]["local"] = None
    expiry["templates"][0]["cheap"] = split["templates"][0]["cheap"]
    with pytest.raises(ValueError, match="cheap"):
        oracle.verify(study)
    expiry["templates"][0]["cheap"] = None
    duty["templates"][3]["least"] = None
    with pytest.raises(ValueError, match="least"):
        oracle.verify(study)


def test_rejects_wrong_recipient_despite_unchanged_totals():
    study = oracle.read_snapshot()
    plan = study["cases"][0]["plans"]["cheap"]
    rows = plan["rows"]
    rows[0]["id"], rows[1]["id"] = rows[1]["id"], rows[0]["id"]
    with pytest.raises(ValueError, match=r"rows\[0\]\.id"):
        oracle.verify(study)


def test_histogram_counts_equivalent_choices_and_prefers_canonical_signature():
    feasible = {"outside": 0, "missing": 0, "optional": 0}
    choices = {(1, 0): feasible, (0, 2): feasible, (0, 1): feasible}
    states = oracle._extend({(0, 0): (1, ())}, choices)
    assert states == {(1, 0): (3, ((0, 1),))}
    assert oracle._extend(states, choices) == {(2, 0): (9, ((0, 1), (0, 1)))}
    for name in ("cheap", "least"):
        tied = [{name: {"edits": 1, "optional": 0, "mask": mask}} for mask in (7, 2)]
        assert oracle._winner(tied, name)["mask"] == 2


@pytest.mark.parametrize(
    ("pid", "index", "key", "value"),
    [
        ("E103", 0, "path", "直接授权"),
        ("E105", 0, "end", 29),
        ("E108", 1, "scope", "east"),
        ("E108", 1, "end", 2),
        ("E109", 0, "end", 1),
    ],
)
def test_detects_drift_in_enterprise_grants(monkeypatch, pid, index, key, value):
    monkeypatch.setitem(oracle.source.PEOPLE[pid]["grants"][index], key, value)
    with pytest.raises(ValueError):
        oracle.verify(oracle.read_snapshot())


def test_detects_same_width_column_substitution(monkeypatch):
    approved = oracle.source.PERMITTED_FIELDS
    monkeypatch.setitem(
        approved, "order_lookup", approved["order_lookup"].replace("phone", "email")
    )
    with pytest.raises(ValueError, match="order_lookup"):
        oracle.verify(oracle.read_snapshot())


@pytest.mark.parametrize(
    "payload",
    [
        b'window.SHARED_REVIEW={"x":1,"x":1};\n',
        b"window.SHARED_REVIEW={};\r\n",
        b"window.SHARED_REVIEW={};window.extra={};\n",
        b"window.SHARED_REVIEW=NaN;\n",
        b"window.SHARED_REVIEW= {};\n",
    ],
)
def test_rejects_noncanonical_wrapper_without_executing_javascript(tmp_path, payload):
    path = tmp_path / "snapshot.js"
    path.write_bytes(payload)
    with pytest.raises(ValueError):
        oracle.read_snapshot(path)
