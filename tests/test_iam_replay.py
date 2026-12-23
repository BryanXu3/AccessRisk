import json
import re
from collections import Counter

import pytest

from accessrisk import iam_replay
from accessrisk.iam_replay import GAPS, STATES, Branch, Outcome, evaluate, reference, score
from scripts.study_iam_replay import COLUMNS, OUTPUT, read_iam, study


@pytest.mark.parametrize("at", [9, 10, 11])
def test_closed_window_covers_revocation_before_at_and_after_read(at):
    revoked = Branch("role", ((0, True), (10, False)))
    result = evaluate((revoked,), at, 1)
    assert result.bounds == result.exact == result.shared == result.independent == "unknown"
    assert result.point == ("allowed" if at == 9 else "no_path")
    alternate = Branch("group", ((0, True),))
    gaps = Counter()
    paired = evaluate((revoked, alternate), at, 1, gaps)
    assert paired.guard == "unknown"
    assert paired.bounds == paired.exact == paired.shared == "allowed"
    assert gaps == dict.fromkeys(GAPS, 1)


def test_different_cuts_can_only_disconnect_when_clocks_are_independent():
    first = Branch("group", ((1, True), (11, False)))
    second = Branch("role", ((1, False), (9, True)))
    result = evaluate((first, second), 10, 1)
    assert result.shared == result.exact == "allowed"
    assert result.independent == result.bounds == "unknown"
    adjacent = Branch("role", ((1, False), (11, True)))
    # Revoking first, then reading, then granting is allowed within a tied second.
    tied = evaluate((first, adjacent), 10, 1)
    assert tied.exact == tied.shared == "unknown"
    assert evaluate((adjacent, first), 10, 1) == tied


def test_opposed_same_second_writes_before_and_inside_window_are_not_ordered_by_row():
    changes = ((1, True), (7, True), (7, False), (11, False))
    for order in (changes, tuple(reversed(changes))):
        branch = Branch("group", order)
        assert evaluate((branch,), 7, 0).point == "unknown"
        assert evaluate((branch,), 7, 0).shared == "unknown"
        assert evaluate((branch,), 9, 1).exact == "unknown"
        assert evaluate((branch,), 12, 0).shared == "no_path"
    with pytest.raises(ValueError, match="pre-window"):
        reference((Branch("role", ((5, False),)),), 5, 5)


def test_reference_detects_a_deliberately_wrong_algorithm(monkeypatch):
    def corrupted(*args, **kwargs):
        return {"covered": True, "authorization": "no_path", "exact_iam": "no_path"}

    monkeypatch.setattr(iam_replay, "authorization_bounds", corrupted)
    outcome = evaluate((Branch("role", ((1, True),)),), 2, 0)
    ambiguous = Outcome("unknown", "unknown", "allowed", "unknown", "unknown", "unknown")
    results = score(Counter({outcome: 1, ambiguous: 2}))
    assert results["independent_mismatches"] == 1
    assert results["exact"]["unsafe"] == results["exact"]["opposite"] == 1
    assert results["point"]["unsafe"] == 2 and not results["point"]["opposite"]


def test_grouping_exclusions_repeated_writes_and_empty_strata():
    users = {
        "private": {
            "<role:3>": [(2, False), (0, True)],
            "<group:4>": [(0, True)],
            "<app:1>": [(0, True), (1, False)],
        },
        "second": {"<role:1>": [(2, True), (2, False)]},
    }
    report = study(users, last=2)
    assert "private" not in json.dumps(report)
    pop = report["population"]
    assert (pop["anchors"], pop["first_left"], pop["app_actions"]) == (1, 3, 2)
    assert (pop["same_second_conflicts"], pop["simultaneous_subjects"]) == (1, 1)
    assert report["first_control"]["right"] == 1
    zero, one, thirty = report["totals"][:3]
    assert (zero["eligible"], zero["left"], zero["right"]) == (2, 0, 1)
    assert (one["eligible"], one["left"], one["right"]) == (0, 1, 2)
    assert (thirty["eligible"], thirty["left"], thirty["right"]) == (0, 3, 0)
    assert all(row["eligible"] == 0 for row in report["common_support"])
    assert report["examples"][0]["reads"] == []


def test_singleton_and_redundant_assignment_control_is_lossless():
    users = {
        "a": {"<role:1>": [(0, True)]},
        "b": {"<role:1>": [(2, True)]},
        "c": {"<role:1>": [(3, True), (4, True)]},
        "d": {"<group:1>": [(5, False)]},
    }
    report = study(users, 10)
    control = report["first_control"]
    assert control["classes"] == 3
    assert control["shared"] == {"allowed": 3, "no_path": 1, "unknown": 0}
    assert control["guard"]["abstained"] == 1
    assert not any(row["eligible"] for row in report["totals"] if row["paths"] == 2)


def test_corrupt_deposit_fails_before_scoring(tmp_path):
    path = tmp_path / "input.csv"
    path.write_text("invalid header\n")
    with pytest.raises(ValueError, match="schema"):
        read_iam(path)
    path.write_text(",".join(COLUMNS) + "\n")
    with pytest.raises(ValueError, match="SHA-256"):
        read_iam(path)


def test_published_aggregate_has_complete_cells_and_no_direct_tokens():
    payload = OUTPUT.read_text()
    assert payload.startswith("window.IAM_REPLAY = ") and payload.endswith(";\n")
    assert not re.search(
        r"<(user|group|role|app):|\d{4}-\d\d-\d\dT|event_id|action_target", payload
    )
    data = json.loads(payload.removeprefix("window.IAM_REPLAY = ").removesuffix(";\n"))
    assert len(data["cells"]) == 24
    assert len(data["totals"]) == len(data["common_support"]) == 8
    assert data["population"]["anchors"] == 63
    assert sum(c["candidates"] for c in data["cells"]) == 2940
    assert sum(c["eligible"] for c in data["cells"]) == data["gaps"]["eligible"] == 1741
    assert data["resolved"] == {"subjects": 1, "pairs": 1, "anchors": 4, "queries": 24}
    assert all(data["gaps"][name] == 1741 for name in GAPS)
    for row in [*data["cells"], *data["totals"], *data["common_support"], data["first_control"]]:
        assert row["candidates"] == row["left"] + row["right"] + row["eligible"]
        assert not row["independent_mismatches"]
        assert not (row["exact"]["unsafe"] or row["exact"]["abstained"])
        for name in Outcome._fields:
            assert sum(row[name][key] for key in STATES) == row["eligible"]
    for width in (1, 2):
        fixed = [c for c in data["common_support"] if c["paths"] == width]
        assert len({c["eligible"] for c in fixed}) == 1
        assert fixed[-1] == next(
            r for r in data["totals"] if r["paths"] == width and r["delta_s"] == 300
        ) | {"candidates": fixed[-1]["eligible"], "left": 0}
