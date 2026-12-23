from scripts.synthetic_replay import run


def test_generated_data_exercises_ranking_and_missing_evidence():
    report = run()
    assert report["source"] == "generated"
    assert report["account_days"] == {"fit": 1536, "development": 512, "test": 512}
    ranking = report["test_top_5_per_day"]
    assert set(ranking) == {"population_tail", "personal_tail", "iforest_raw", "iforest_context"}
    for scores in ranking.values():
        assert (scores["alerts"], scores["positives"]) == (40, 4)
        assert scores["candidate_days"] == 8
    assert ranking["population_tail"]["hits"] == 3
    query = report["logon_then_copy"]
    assert all(entry["reads"] == 2 for entry in query.values())
    assert query["first_login"]["status"] == "observed"
    assert query["first_login"]["evidence_refs"] == ["logon:l-35-3-0", "file:f-35-3-0"]
    assert query["later_login"]["status"] == "not_observed"
    assert query["source_missing"]["status"] == "insufficient"
    assert query["source_missing"]["evidence_refs"] == query["later_login"]["evidence_refs"] == []
