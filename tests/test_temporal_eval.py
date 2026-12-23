from accessrisk.temporal_eval import run_temporal_benchmark


def test_temporal_benchmark_fixed_matrix_and_comparable_scoring():
    report = run_temporal_benchmark()
    assert report["matrix"]["candidate_reads"] == 352
    assert report["matrix"]["eligible_reads"] == 288
    pending = report["cutoffs"]["pending"]
    recovered = report["cutoffs"]["recovered"]
    assert [(row["tenant"], row["access_id"]) for row in pending["rows"]] == [
        (row["tenant"], row["access_id"]) for row in recovered["rows"]
    ]
    assert len({row["access_id"] for row in recovered["rows"]}) == 352
    assert len({row["tenant"] for row in recovered["rows"]}) == 4
    for cut in (pending, recovered):
        for metrics in cut["metrics"].values():
            assert metrics["eligible"] == 288
            assert metrics["tp"] + metrics["fn"] == metrics["actionable"] == 160
            assert metrics["alert_work_count"] == metrics["tp"] + metrics["fp"]
    assert pending["metrics"]["dual_time"]["coverage_abstentions"] == 216
    assert pending["metrics"]["dual_time"]["actionable_abstentions"] == 120
    assert pending["metrics"]["latest_relationship"]["coverage_abstentions"] == 216
    assert recovered["metrics"]["dual_time"]["coverage_abstentions"] == 0
    assert recovered["metrics"]["dual_time"]["tp"] == 160
    assert recovered["metrics"]["dual_time"]["fp"] == 0
    assert recovered["metrics"]["rolling_behavior"]["insufficient_history"] == 32


def test_temporal_benchmark_exposes_tradeoffs_by_scenario():
    report = run_temporal_benchmark()
    scenario = report["cutoffs"]["recovered"]["by_scenario"]
    assert scenario["novel_authorized"]["rolling_behavior"]["fp"] == 32
    assert scenario["novel_authorized"]["dual_time"]["fp"] == 0
    assert scenario["familiar_no_path"]["rolling_behavior"]["fn"] == 32
    assert scenario["later_grant"]["latest_relationship"]["fn"] == 32
    assert scenario["later_revoke"]["latest_relationship"]["fp"] == 32
    assert scenario["alternate_inherited_path"]["dual_time"]["tn"] == 32

    for row in report["cutoffs"]["recovered"]["rows"]:
        if row["scenario"] == "novel_authorized":
            assert row["classification"] == "novel_authorized"
        if row["scenario"] == "cold_no_path":
            assert row["behavior"] == "insufficient_history"
            assert row["dual_time"] == "alert"
