"""Offline projections and live read-only routes use the same minimized data."""

import json

from scripts.build_review_view import ROOT, build


def test_rebuild_is_minimal_and_time_scoped():
    data = build()
    assert data == (ROOT / "web/review-data.js").read_text()
    assert all(key not in data for key in ("user:", "postgres:v3_fixture", "app-receipt:"))
    snapshot = json.loads(data.removeprefix("window.reviewSnapshot=").removesuffix(";\n"))
    case = next(c for c in snapshot["cases"] if c["id"] == "finance-drift")
    first, last = case["versions"]
    assert first["classification"] == "alignment_unknown"
    assert first["later_membership"] == []
    assert last["classification"] == "permission_drift"
    assert last["later_membership"] == [[case["occurred"] + 720, "add"]]
    assert last["sha256"] != first["sha256"]
    assert snapshot["queues"]["partitions"]["holdout"]["shared_selected"] == 57


def test_review_budget_breakdown_and_unfilled_slots():
    result = json.loads(build().removeprefix("window.reviewSnapshot=").removesuffix(";\n"))
    budgets = result["budgets"]
    assert [
        budgets[str(k)]["partitions"]["holdout"]["shared_selected"] for k in (25, 50, 100, 200, 500)
    ] == [5, 21, 57, 123, 367]
    part = budgets["100"]["partitions"]["holdout"]
    assert (part["rolling_only_ineligible"], part["rolling_only_below_cut"]) == (247, 396)
    day = next(d for d in budgets["500"]["daily"] if d["day"] == 13)
    assert day["fixed_selected"] == 500 and day["rolling_selected"] == 400
    assert day["jaccard"] == 67 / 833


def test_review_export_rejects_misaligned_sweep():
    import pytest

    from accessrisk.review_queues import checked_budgets

    old = json.loads((ROOT / "results/lanl-review-stability-v1/summary.json").read_bytes())
    sweep = json.loads((ROOT / "results/lanl-review-budgets-v1/summary.json").read_bytes())
    row = sweep["budgets"]["25"]["daily"][-1]
    for field, value, error in (
        ("rolling_only_below_cut", 9900, "reasons"),
        ("events", 100, "candidate pools"),
        ("jaccard", 2, "Jaccard"),
        ("fixed_only_ineligible", -1, "non-negative"),
    ):
        original = row[field]
        row[field] = value
        with pytest.raises(ValueError, match=error):
            checked_budgets(sweep, old)
        row[field] = original
    row["user_id"] = 42
    with pytest.raises(ValueError, match="queue fields"):
        checked_budgets(sweep, old)


def test_query_provenance_and_evidence_clocks():
    import hashlib

    from accessrisk.review_evidence import review_cases

    source = ROOT / "results/pilot-v3"
    postgres = json.loads((source / "postgres-native.json").read_bytes())
    report = json.loads((source / "alignment.json").read_bytes())
    cases = review_cases(ROOT)
    assert len({case["audit_sha256"] for case in cases}) == 8
    for case in cases:
        query = postgres["cases"][case["postgres_index"]]
        result = report["cases"][case["report_index"]]
        assert query["id"] == result["id"] == case["id"]
        assert case["audit_sha256"] == hashlib.sha256(query["audit_ref"].encode()).hexdigest()
        for version, archived in zip(case["versions"], result["revisions"], strict=True):
            assert version["sha256"] == archived["sha256"]
            assert all(t <= seen <= version["known_ms"] for t, _, _, seen, _ in version["events"])
            assert all(t <= version["known_ms"] for t, _ in version["later_membership"])
    drift = next(case for case in cases if case["id"] == "finance-drift")
    t = drift["occurred"]
    first, last = drift["versions"]
    assert first["known_ms"] == t + 2792 and last["known_ms"] == t + 4866
    assert set(first["coverage"].values()) == {t - 2602}
    assert set(last["coverage"].values()) == {t + 2792}
    assert all(row[1] != "withdrawal" for row in first["events"])
    assert [t - 507, "withdrawal", "iam", t + 4860, "membership"] in last["events"]
    assert drift["changes"] == {
        "membership": [{"event_ms": t - 507, "seen_ms": t + 4860, "operation": "remove"}],
        "unchanged": ["privilege_probe", "audit", "request_receipt"],
        "changed": ["classification", "iam_authorization"],
    }
    unbound = next(case for case in cases if case["id"] == "finance-unbound")
    assert unbound["changes"]["changed"] == ["iam_authorization"]
    assert unbound["changes"]["unchanged"] == ["privilege_probe", "audit"]
    assert all(v["missing"] == ["request_receipt"] for v in unbound["versions"])


def test_native_projection_rejects_corruption_and_inconsistent_resealed_report(tmp_path):
    import hashlib
    import shutil

    import pytest

    from accessrisk.review_evidence import ARCHIVE, verified_inputs

    seals = json.loads((ROOT / "RELEASE.json").read_bytes())
    release = tmp_path / "RELEASE.json"
    release.write_text(json.dumps(seals))
    (tmp_path / ARCHIVE).mkdir(parents=True)
    for name in ("postgres-native", "iam-native", "controlled-labels", "alignment"):
        path = f"{ARCHIVE}/{name}.json"
        shutil.copyfile(ROOT / path, tmp_path / path)
    verified_inputs(tmp_path)
    for name in ("postgres-native", "iam-native", "controlled-labels", "alignment"):
        path = f"{ARCHIVE}/{name}.json"
        data = (tmp_path / path).read_bytes()
        (tmp_path / path).write_bytes(data + b" ")
        with pytest.raises(ValueError, match=f"digest mismatch for {path}"):
            verified_inputs(tmp_path)
        (tmp_path / path).write_bytes(data)

    path = f"{ARCHIVE}/alignment.json"
    report = json.loads((tmp_path / path).read_bytes())
    report["cases"][0]["revisions"][0]["refs"][0]["event_ms"] += 1
    raw = json.dumps(report).encode()
    (tmp_path / path).write_bytes(raw)
    seals["artifact_sha256"][path] = hashlib.sha256(raw).hexdigest()
    release.write_text(json.dumps(seals))
    with pytest.raises(ValueError, match="native replay"):
        verified_inputs(tmp_path)


def test_public_entrypoint_and_replay_artifacts():
    from accessrisk.artifacts import verify_digest

    page = (ROOT / "web/index.html").read_text()
    assert 'url=governance.html#request/wide' in page
    assert (ROOT / "web/governance.html").is_file()
    hashes = json.loads((ROOT / "RELEASE.json").read_bytes())["artifact_sha256"]
    assert set(hashes) >= {
        f"results/pilot-v3/{name}.json"
        for name in ("alignment", "controlled-labels", "iam-native", "postgres-native")
    }
    for path, expected in hashes.items():
        verify_digest(ROOT, path, expected, "RELEASE.json")
