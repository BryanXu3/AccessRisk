import duckdb

from scripts.lanl_review_stability import analyze_daily, summarize_partition


def test_complete_prior_window_and_future_invariance():
    with duckdb.connect() as con:
        con.execute("""
            CREATE TABLE pair_days (
                event_day INTEGER, user_id INTEGER, host_id INTEGER,
                events INTEGER, first_second INTEGER
            )
        """)
        con.execute("""
            INSERT INTO pair_days VALUES
                (1, 1, 1, 1, 1), (7, 3, 1, 1, 518401),
                (8, 1, 1, 90, 604801), (8, 2, 1, 40, 604801),
                (8, 3, 1, 80, 604801), (8, 4, 1, 10, 604801),
                (9, 2, 1, 50, 691201), (9, 3, 1, 60, 691201),
                (9, 4, 1, 90, 691201), (9, 5, 1, 10, 691201),
                (16, 1, 1, 100, 1296001), (16, 4, 1, 40, 1296001)
        """)
        daily = analyze_daily(con, budget=1)
        assert [day["day"] for day in daily] == [8, 9, 16]
        first, second, expired = daily
        assert (first["fixed_eligible"], first["rolling_eligible"]) == (2, 2)
        assert first["shared_selected"] == 1
        assert (second["fixed_eligible"], second["rolling_eligible"]) == (3, 1)
        assert (second["fixed_only_selected"], second["rolling_only_selected"]) == (1, 1)
        assert (expired["fixed_eligible"], expired["rolling_eligible"]) == (1, 1)
        assert expired["shared_selected"] == 0
        con.execute("""
            INSERT INTO pair_days VALUES
                (22, 1, 1, 500, 1814401), (22, 2, 1, 10, 1814401)
        """)
        extended = analyze_daily(con, budget=1)
        assert extended[:-1] == daily
        assert extended[-1]["partition"] == "holdout"

    summary = summarize_partition(daily)
    assert summary["pooled_jaccard"] == 1 / 5
    assert summary["daily_jaccard"] == {"min": 0, "median": 0, "max": 1}


def test_daily_ranking_and_unfilled_budget():
    with duckdb.connect() as con:
        con.execute("""
            CREATE TABLE pair_days AS SELECT * FROM (VALUES
                (1, 9, 1, 1, 1), (7, 8, 1, 1, 518401),
                (9, 9, 1, 20, 691201), (9, 1, 1, 10, 691204),
                (9, 2, 1, 10, 691203), (9, 3, 1, 10, 691203),
                (10, 8, 1, 1, 777601)
            ) AS t(event_day, user_id, host_id, events, first_second)
        """)
        daily = analyze_daily(con, budget=2)
        first, empty = daily
        assert (first["fixed_eligible"], first["rolling_eligible"]) == (3, 4)
        assert (first["fixed_selected"], first["rolling_selected"]) == (2, 2)
        assert first["shared_selected"] == 1
        assert empty["fixed_selected"] == empty["rolling_selected"] == 0
        assert empty["jaccard"] is None
