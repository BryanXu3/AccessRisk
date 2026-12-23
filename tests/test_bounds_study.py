import json
from copy import deepcopy

import pytest

from accessrisk.bounds_study import SCENARIOS, finance_study, snapshot_case
from accessrisk.review_evidence import verified_inputs
from scripts.study_bounds import ROOT, study_bounds


@pytest.fixture(scope="module")
def study():
    return study_bounds()


def test_archive_variants_match_the_sealed_view_and_ignore_target_labels(study):
    pg, iam, _, _ = verified_inputs(ROOT)
    before = deepcopy((pg, iam))
    for value in (False, True):
        assert finance_study(pg, iam, {"baseline-1": value}) == study["scenarios"]
    assert (pg, iam) == before
    rows = {row["id"]: row for row in study["scenarios"]}
    assert rows.keys() == SCENARIOS.keys()
    for name, row in rows.items():
        assert row == snapshot_case(name, root=ROOT)
        assert row["early"]["bounds"] == row["early"]["exact"] == "alignment_unknown"
        assert row["early"]["relevant"] == row["early"]["nearby"] == 0
        assert not row["early"]["covered"]
    for name in ("native", "other-user", "dormant", "catalog"):
        assert rows[name]["late"]["bounds"] == "permission_drift"
    for name in ("alternate", "redundant"):
        assert rows[name]["late"]["bounds"] == "aligned_access"
    for name in ("boundary", "nested", "tie", "receipt", "coverage"):
        assert rows[name]["late"]["exact"] == "alignment_unknown"
    for name, expected in (("handoff", "aligned_access"), ("disjoint", "permission_drift")):
        late = rows[name]["late"]
        assert late["bounds"] == "alignment_unknown" and late["exact"] == expected
    assert rows["coverage"]["late"]["path"] == "permission_drift"
    assert rows["receipt"]["late"]["iam"] == "no_path"


def test_snapshot_only_contains_derived_evidence_and_matches_replay(study):
    data = (ROOT / "web/bounds-data.js").read_text(encoding="utf-8")
    assert json.loads(data.split("window.AUTHORIZATION_BOUNDS = ", 1)[1].rstrip("\n;")) == study
    for token in (
        "user:",
        "role:",
        "asset:",
        "group:",
        "receipt_ref",
        "privilege_ref",
        "public.customer_records",
        "expected_drift",
        "native_event_id",
        "request_id",
    ):
        assert token not in data


def test_cutoff_sensitivity_keeps_the_mutation_times_fixed():
    for name, flip in (("native", 507), ("boundary", 150), ("coverage", 150)):
        for uncertainty in (0, flip - 1, flip, 1000):
            row = snapshot_case(name, root=ROOT, uncertainty_ms=uncertainty)
            assert row["band_ms"] == uncertainty
            expected = "alignment_unknown" if uncertainty >= flip else "permission_drift"
            assert row["late"]["bounds"] == expected
    for invalid in (True, 1.5, 1001, -1, "0", None):
        with pytest.raises(ValueError):
            snapshot_case("native", root=ROOT, uncertainty_ms=invalid)
    with pytest.raises(ValueError):
        snapshot_case("../native", root=ROOT)


def test_coverage_interventions_are_per_source_and_never_count_unknown_as_a_decision(study):
    sweep = study["coverage_study"]
    assert sweep["conditions"] == 30
    assert len(sweep["rows"]) == 10
    for row in sweep["rows"]:
        complete = row["level"] == 150
        early = row["id"] == "native" and row["level"] in (0, 149)
        assert row["bounds"] == row["exact"] == 3 * complete
        assert row["path"] == 3 * (early or complete)
        assert row["tenant"] == 3 * (early or (complete and row["id"] == "native"))


def test_small_graph_differential_counts_wrong_certainty_as_error(study):
    result = study["oracle"]
    assert result["queries"] == result["determinate"] + result["ambiguous"] == 3000
    assert result["worlds"] == 107428
    assert result["determinate"] == result["allowed"] + result["no_path"] == 1402
    assert [row["decided"] for row in result["rows"]] == [92, 181, 1376, 1402]
    for row in result["rows"]:
        assert row["wrong"] == 0
        assert row["unknown"] + row["decided"] == result["queries"]
        assert row["unknown"] - row["avoidable_unknown"] == result["ambiguous"]
    split = result["split_clock"]
    assert split["queries"] == result["queries"]
    assert split["wrong_bounds"] == 0
    assert split["wrong_if_shared"] == 22
    assert split["determinate"] == 1380
