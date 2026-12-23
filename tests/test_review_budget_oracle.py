import duckdb
import pytest

from scripts.lanl_review_stability import analyze_daily

# Deliberately insert out of rank and date order. Each row represents one pair-day.
PAIR_DAYS = [
    (9, 2, 1, 10, 691201),
    (9, 1, 2, 10, 691201),
    (7, 8, 1, 1, 518401),
    (10, 1, 1, 30, 777601),
    (9, 9, 1, 20, 691201),
    (1, 9, 1, 1, 1),
    (9, 1, 1, 10, 691201),
    (8, 9, 1, 50, 604801),
    (8, 9, 2, 1, 604801),
    (8, 1, 2, 1, 604801),
    (10, 8, 1, 100, 777601),
    (10, 4, 1, 10, 777601),
    (10, 6, 1, 90, 777601),
    (9, 9, 2, 20, 691201),
    (1, 7, 1, 1, 1),
    (9, 7, 1, 40, 691201),
    (9, 0, 1, 10, 691202),
    (11, 8, 1, 1, 864001),
]


def reference_daily(rows, budget):
    expected = {}
    for day in sorted({row[0] for row in rows if row[0] > 7}):
        prior_baseline = {row[1:3] for row in rows if row[0] <= 7}
        prior_week = {row[1:3] for row in rows if day - 7 <= row[0] < day}
        ranked = sorted(
            (row for row in rows if row[0] == day),
            key=lambda row: (-row[3], row[4], row[1], row[2]),
        )
        fixed = [row[1:3] for row in ranked if row[1:3] not in prior_baseline]
        rolling = [row[1:3] for row in ranked if row[1:3] not in prior_week]
        fixed_selected, rolling_selected = set(fixed[:budget]), set(rolling[:budget])
        fixed_only = fixed_selected - rolling_selected
        rolling_only = rolling_selected - fixed_selected
        expected[day] = {
            "fixed_eligible": len(fixed),
            "rolling_eligible": len(rolling),
            "fixed_selected": len(fixed_selected),
            "rolling_selected": len(rolling_selected),
            "shared_selected": len(fixed_selected & rolling_selected),
            "fixed_only_selected": len(fixed_only),
            "rolling_only_selected": len(rolling_only),
            "fixed_only_ineligible": len(fixed_only - set(rolling)),
            "fixed_only_below_cut": len(fixed_only.intersection(rolling)),
            "rolling_only_ineligible": len(rolling_only - set(fixed)),
            "rolling_only_below_cut": len(rolling_only.intersection(fixed)),
        }
    return expected


@pytest.mark.parametrize("budget", [1, 2, 3, 4, 5, 20])
def test_daily_review_budget_matches_independent_oracle(budget):
    with duckdb.connect() as con:
        con.execute("""
            CREATE TABLE pair_days (
                event_day INTEGER, user_id INTEGER, host_id INTEGER,
                events INTEGER, first_second INTEGER
            )
        """)
        con.executemany("INSERT INTO pair_days VALUES (?, ?, ?, ?, ?)", PAIR_DAYS)
        actual = analyze_daily(con, budget)

    expected = reference_daily(PAIR_DAYS, budget)
    assert [row["day"] for row in actual] == list(expected)
    for row in actual:
        day = row["day"]
        assert {field: row[field] for field in expected[day]} == expected[day], f"day {day}"
