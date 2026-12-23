import json
from hashlib import sha256

from scripts.learn_drift import ARCHIVE, ROOT, replay_lab


def test_drift_lab_replays_backend_verdicts_and_evidence():
    scenarios = {row["id"]: row for row in replay_lab()["scenarios"]}
    assert [row["revisions"][1]["classification"] for row in scenarios.values()] == [
        "permission_drift",
        "aligned_access",
        "alignment_unknown",
        "alignment_unknown",
        "aligned_access",
        "alignment_unknown",
    ]
    native = scenarios["native"]
    assert native["origin"] == "原生归档"
    assert native["revisions"][0]["classification"] == "alignment_unknown"
    assert native["timeline"]["withdrawal_ms"] < 0
    assert scenarios["before-revoke"]["timeline"]["withdrawal_ms"] > 0
    assert scenarios["coverage-gap"]["revisions"][1]["membership_through_ms"] < 0
    no_receipt = scenarios["no-receipt"]["revisions"][1]
    assert no_receipt["db_outcome"] == "unknown"
    assert no_receipt["iam_authorization"] == "no_path"
    assert no_receipt["evidence"]["privilege_probe"] == 1
    alternate = scenarios["alternate-path"]["revisions"][1]
    assert alternate["evidence"]["authorization_path"] == 2
    assert alternate["evidence"]["withdrawal"] == 1
    clock = scenarios["clock-uncertain"]["revisions"][1]
    assert clock["iam_authorization"] == "unknown" and "时钟" in clock["reason"]


def test_drift_lab_snapshot_matches_stable_redacted_projection():
    inputs = [
        ARCHIVE / name
        for name in ("postgres-native.json", "iam-native.json", "controlled-labels.json")
    ]
    before = [sha256(path.read_bytes()).digest() for path in inputs]
    report = replay_lab()
    assert report == replay_lab()
    assert before == [sha256(path.read_bytes()).digest() for path in inputs]
    web = (ROOT / "web/drift-lab-data.js").read_text(encoding="utf-8")
    assert json.loads(web.split("window.DRIFT_LAB = ", 1)[1].rstrip("\n;")) == report
    for key in ("user:", "group:", "role:", "public.customer_records"):
        assert key not in web


def test_clock_receipt_sensitivity_crosses_both_inclusive_boundaries():
    from itertools import product

    from scripts.learn_drift import BANDS, OFFSETS

    rows = replay_lab()["sensitivity"]
    keys = {(row["offset_ms"], row["band_ms"], row["receipt"]) for row in rows}
    assert len(rows) == len(keys) == 84
    assert keys == set(product(OFFSETS, BANDS, (True, False)))
    for row in rows:
        assert row["first"] == "alignment_unknown"
        offset = row["offset_ms"]
        if not row["receipt"] or abs(offset) <= row["band_ms"]:
            assert row["final"] == "alignment_unknown"
        else:
            assert row["final"] == ("permission_drift" if offset < 0 else "aligned_access")
        assert row["outcome"] == ("read" if row["receipt"] else "unknown")
        assert (row["iam"] == "unknown") == (abs(offset) <= row["band_ms"])


def test_clock_scope_study_counts_only_changes_that_can_touch_the_target():
    conditions = {row["id"]: row for row in replay_lab()["scope_study"]}
    expected = {
        "other-user": ("permission_drift", 0),
        "other-asset": ("permission_drift", 0),
        "direct": ("alignment_unknown", 1),
        "nested": ("alignment_unknown", 1),
        "late": ("permission_drift", 0),
        "missing-receipt": ("alignment_unknown", 0),
        "alternate": ("aligned_access", 0),
        "dormant": ("alignment_unknown", 1),
        "band-gap": ("alignment_unknown", 0),
    }
    assert set(expected) == set(conditions)
    for key, (result, relevant) in expected.items():
        row = conditions[key]
        assert row["early"]["tenant"] == row["early"]["path"] == "alignment_unknown"
        assert row["early"]["nearby"] == (0 if key in {"late", "direct"} else 1)
        assert not row["early"]["covered"]
        assert row["late"] == {
            "covered": key != "band-gap",
            "tenant": "alignment_unknown",
            "path": result,
            "nearby": 1,
            "relevant": relevant,
        }
