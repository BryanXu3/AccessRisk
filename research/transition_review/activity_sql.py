"""Independent grouped SQL replay of the pinned deposit. No event or token is exported."""

import argparse
import hashlib
import sys
from pathlib import Path

import duckdb

sys.path.insert(0, str(Path(__file__).resolve().parent))
from activity import PIN, saved

SQL = """
CREATE TEMP TABLE windows AS
SELECT i AS period, (SELECT max(d) FROM events) - CAST((13-i)*30 AS INTEGER) AS cut
FROM range(1,13) a(i);

-- Each subject is keyed by target on admin operations, actor on successful logins.
CREATE TEMP TABLE membership AS
SELECT action_target AS uid, min(d) FILTER(action='create_user') AS born,
    list(d ORDER BY d) FILTER(action='create_user') AS creations,
    min(d) FILTER(action='delete_user') AS dropped,
    min(d) FILTER(action='assign_role') AS assigned
FROM events WHERE action IN ('create_user','delete_user','assign_role') GROUP BY 1;

CREATE TEMP TABLE logins AS
SELECT actor AS uid, period,
    min(d) AS first_login,
    max(d) FILTER(d < cut) AS latest,
    count(*) FILTER(d >= cut AND d < cut + 30) > 0 AS returned
FROM events CROSS JOIN windows
WHERE action='log_in' AND event_source='login_portal' GROUP BY 1,2;

CREATE TEMP TABLE qualified AS
SELECT m.uid, w.period, w.cut, l.latest, coalesce(l.returned, false) AS returned
FROM membership m CROSS JOIN windows w
LEFT JOIN logins l ON m.uid=l.uid AND w.period=l.period
WHERE m.born <= w.cut - 180 AND m.assigned BETWEEN m.born AND w.cut - 180
  AND (m.creations[2] IS NULL OR m.creations[2] >= w.cut)
  AND (m.dropped IS NULL OR m.dropped >= w.cut)
  AND (l.first_login IS NULL OR l.first_login >= m.born);
"""
AGGREGATE = """
WITH cohorts AS (
    SELECT uid, period, returned, threshold,
           CASE WHEN latest IS NULL THEN 'no_history'
                WHEN latest < cut-threshold THEN 'idle'
                ELSE 'seen_recently' END AS label
    FROM qualified CROSS JOIN (VALUES (30),(60),(90),(180)) t(threshold)
)
SELECT threshold,label,period,count(*),count(*) FILTER(returned),
       count(DISTINCT uid), count(DISTINCT uid) FILTER(returned)
FROM cohorts GROUP BY GROUPING SETS ((threshold,label,period),(threshold,label))
"""


def check(path):
    report = saved()
    with path.open("rb") as f:
        if hashlib.file_digest(f, "sha256").hexdigest() != PIN:
            raise ValueError("Unexpected IAM-UEBA input")
    with duckdb.connect(config={"threads": 3, "memory_limit": "650MB"}) as con:
        con.execute(
            """
            CREATE TEMP TABLE events AS SELECT actor,action,action_target,event_source,
                    CAST(timestamp AS DATE) d
            FROM read_csv(?,all_varchar=true,quote='"',escape='"',header=true)
            """,
            [str(path)],
        )
        if con.execute("SELECT count(*) FROM events").fetchone()[0] != 2_184_272:
            raise ValueError("Unexpected event count")
        con.execute(SQL)
        traffic = con.execute("""
        SELECT count(*),count(DISTINCT d) FROM windows w JOIN events e
          ON e.d>=w.cut AND e.d<w.cut+30
        WHERE e.event_source='login_portal' AND e.action='log_in'
        GROUP BY w.period ORDER BY w.period
        """).fetchall()
        if [list(row) for row in traffic] != report["traffic"]:
            raise ValueError("Portal traffic disagreement")
        actual = con.execute(AGGREGATE).fetchall()
    seen = set()
    for days, bucket, period, n, returns, accounts, returning in actual:
        seen.add((days, bucket, period))
        if period is None:
            expected = report["pooled"][str(days)][bucket]
            valid = expected == {
                "observations": n,
                "returns": returns,
                "accounts": accounts,
                "returning_accounts": returning,
            }
        else:
            valid = report["series"][str(days)][period - 1][bucket] == [n, returns]
        if not valid:
            raise ValueError("Cohort disagreement")
    if len(seen) != 156:
        raise ValueError("Missing result")
    print(
        "Independent SQL replay matched 144 window counts, 12 pooled cohorts and 12 traffic totals."
    )


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--source", type=Path, required=True)
    check(parser.parse_args().source)
