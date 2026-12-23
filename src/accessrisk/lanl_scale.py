"""Benchmark a verified LANL authentication shard in a temporary DuckDB database."""

import argparse
import bz2
import hashlib
import json
import math
import os
import platform
import re
import tempfile
from datetime import UTC, datetime
from pathlib import Path
from time import perf_counter

import duckdb

DATASET = "https://csr.lanl.gov/data/auth/"
MIRROR = "https://lanl.ma.ic.ac.uk/data/auth/"
SHARD = "lanl-auth-dataset-1-00.bz2"
SHA256 = "c8e5efe0b33e80eb2d17f5414255fc4b78be600f8df5040084018dbb5abe25e8"
MAX_EXPANDED_BYTES = 8 * 1024**3
SECONDS_PER_DAY = 86_400

LOAD_EVENTS = """
CREATE TABLE auth AS
SELECT event_second, ((event_second - 1) // 86400 + 1)::INTEGER AS event_day,
       CASE WHEN regexp_full_match(user_token, 'U[0-9]+')
            THEN substring(user_token, 2)::UINTEGER ELSE error('Invalid user token') END
           AS user_id,
       CASE WHEN regexp_full_match(host_token, 'C[0-9]+')
            THEN substring(host_token, 2)::UINTEGER ELSE error('Invalid computer token') END
           AS host_id
FROM read_csv(?, auto_detect=false, delim=',', header=false, compression='none',
              quote='', escape='', strict_mode=true, max_line_size=128,
              buffer_size=1048576, force_not_null=['user_token', 'host_token'],
              columns={'event_second':'UINTEGER','user_token':'VARCHAR','host_token':'VARCHAR'})
"""

DAILY_AGGREGATES = """
CREATE TABLE daily AS
SELECT event_day, count(*) AS events, count(DISTINCT user_id) AS users,
       count(DISTINCT host_id) AS hosts
FROM auth GROUP BY event_day
"""

PAIR_AGGREGATES = """
CREATE TABLE pairs AS
SELECT user_id, host_id, min(event_second) AS first_second, max(event_second) AS last_second,
       count(*) AS events
FROM auth GROUP BY user_id, host_id
"""

NOVELTY = """
WITH baseline AS (
    SELECT user_id, host_id FROM pairs WHERE first_second <= ?
), seen_users AS (
    SELECT DISTINCT user_id FROM baseline
), seen_hosts AS (
    SELECT DISTINCT host_id FROM baseline
)
SELECT a.event_day, count(*) AS events,
       count(*) FILTER (WHERE b.user_id IS NULL) AS unseen_pair_events,
       count(DISTINCT (a.user_id, a.host_id))
           FILTER (WHERE b.user_id IS NULL) AS unseen_pairs,
       count(*) FILTER (
           WHERE b.user_id IS NULL AND u.user_id IS NOT NULL AND h.host_id IS NOT NULL
       ) AS unseen_pair_events_with_seen_endpoints
FROM auth a
LEFT JOIN baseline b USING (user_id, host_id)
LEFT JOIN seen_users u USING (user_id)
LEFT JOIN seen_hosts h USING (host_id)
WHERE a.event_second > ?
GROUP BY a.event_day ORDER BY a.event_day
"""

BASELINE_WINDOW_DAYS = 7
BASELINE_COMPARISON = """
WITH pair_days AS (
    SELECT event_day, user_id, host_id, count(*) AS events
    FROM auth GROUP BY event_day, user_id, host_id
), history AS (
    SELECT event_day, events,
           min(event_day) OVER pair > $window_days AS fixed_flag,
           coalesce(
               lag(event_day) OVER pair < event_day - $window_days, true
           ) AS rolling_flag
    FROM pair_days
    WINDOW pair AS (PARTITION BY user_id, host_id ORDER BY event_day)
)
SELECT event_day, sum(events)::BIGINT AS evaluated_events, count(*) AS evaluated_pair_days,
       coalesce(sum(events) FILTER (WHERE fixed_flag), 0)::BIGINT AS fixed_novel_events,
       count(*) FILTER (WHERE fixed_flag) AS fixed_novel_pair_days,
       coalesce(sum(events) FILTER (WHERE rolling_flag), 0)::BIGINT AS rolling_novel_events,
       count(*) FILTER (WHERE rolling_flag) AS rolling_novel_pair_days,
       count(*) FILTER (WHERE fixed_flag AND rolling_flag) AS both_novel_pair_days,
       count(*) FILTER (WHERE fixed_flag AND NOT rolling_flag) AS fixed_only_pair_days,
       count(*) FILTER (WHERE rolling_flag AND NOT fixed_flag) AS rolling_only_pair_days
FROM history WHERE event_day > $window_days GROUP BY event_day ORDER BY event_day
"""

POINT_QUERY = """
SELECT first_second, last_second, events FROM pairs WHERE user_id = ? AND host_id = ?
"""

AGGREGATE_QUERY = """
SELECT count(*), count(DISTINCT user_id), count(DISTINCT host_id)
FROM auth WHERE event_day = ?
"""


def expand(shard: Path, target: Path) -> int:
    expanded_bytes = 0
    with bz2.open(shard, "rb") as source, target.open("xb") as output:
        while block := source.read(4 * 1024 * 1024):
            expanded_bytes += len(block)
            if expanded_bytes > MAX_EXPANDED_BYTES:
                raise ValueError("Expanded shard exceeds the 8 GiB limit")
            output.write(block)
    return expanded_bytes


def records(result: duckdb.DuckDBPyConnection) -> list[dict]:
    names = [column[0] for column in result.description]
    return [dict(zip(names, row, strict=True)) for row in result.fetchall()]


def benchmark(
    con: duckdb.DuckDBPyConnection,
    query: str,
    samples: list[tuple],
    expected: list[tuple],
) -> dict:
    con.execute(query, samples[0]).fetchone()
    timings = []
    for params, expected_row in zip(samples, expected, strict=True):
        start = perf_counter()
        observed = con.execute(query, params).fetchone()
        timings.append((perf_counter() - start) * 1000)
        if observed != expected_row:
            raise ValueError(f"Benchmark result did not reconcile: {observed} vs {expected_row}")
    ordered = sorted(timings)
    return {
        "samples": len(timings),
        "p50_ms": ordered[math.ceil(len(ordered) * 0.50) - 1],
        "p95_ms": ordered[math.ceil(len(ordered) * 0.95) - 1],
        "sample_ms": timings,
    }


def analyze(con: duckdb.DuckDBPyConnection, raw: Path, training_days: int, timings: dict) -> dict:
    start = perf_counter()
    con.execute(LOAD_EVENTS, [str(raw)])
    con.execute("CHECKPOINT")
    timings["typed_import_and_checkpoint"] = perf_counter() - start

    start = perf_counter()
    counts = records(
        con.execute(
            """SELECT count(*) AS valid_events, count(DISTINCT event_second) AS distinct_seconds,
                      min(event_second) AS first_second, max(event_second) AS last_second,
                      count(DISTINCT user_id) AS users, count(DISTINCT host_id) AS hosts,
                      count(*) FILTER (
                          WHERE event_second IS NULL OR event_second = 0
                      ) AS invalid_seconds
               FROM auth"""
        )
    )[0]
    if counts["invalid_seconds"] or not counts["valid_events"]:
        raise ValueError("Input must contain nonempty records at positive relative seconds")
    if counts["last_second"] <= training_days * SECONDS_PER_DAY:
        raise ValueError("Input must contain events after the training days")
    con.execute(DAILY_AGGREGATES)
    con.execute(PAIR_AGGREGATES)
    days = records(con.execute("SELECT * FROM daily ORDER BY event_day"))
    pairs = records(
        con.execute(
            """SELECT count(*) AS unique_pairs, sum(events)::BIGINT AS pair_events,
                      min(events) AS min_pair_events, median(events) AS median_pair_events,
                      quantile_disc(events, 0.95) AS p95_pair_events, max(events) AS max_pair_events
               FROM pairs"""
        )
    )[0]
    if sum(day["events"] for day in days) != counts["valid_events"]:
        raise ValueError("Daily event counts do not reconcile with input")
    if pairs["pair_events"] != counts["valid_events"]:
        raise ValueError("Pair event counts do not reconcile with input")
    timings["counts_and_aggregate_build"] = perf_counter() - start

    cutoff = training_days * SECONDS_PER_DAY
    start = perf_counter()
    baseline = records(
        con.execute(
            """SELECT count(*) AS pairs, count(DISTINCT user_id) AS users,
                      count(DISTINCT host_id) AS hosts
               FROM pairs WHERE first_second <= ?""",
            [cutoff],
        )
    )[0]
    novelty_by_day = records(con.execute(NOVELTY, [cutoff, cutoff]))
    novelty_totals = records(
        con.execute(
            """SELECT coalesce(sum(events), 0)::BIGINT AS unseen_pair_events,
                      count(*) AS unseen_pairs
               FROM pairs WHERE first_second > ?""",
            [cutoff],
        )
    )[0]
    if (
        sum(day["unseen_pair_events"] for day in novelty_by_day)
        != novelty_totals["unseen_pair_events"]
    ):
        raise ValueError("Novelty event counts do not reconcile with first-seen pair timestamps")
    timings["frozen_baseline_and_novelty"] = perf_counter() - start

    points = con.execute(
        """SELECT user_id, host_id, first_second, last_second, events FROM pairs
           ORDER BY hash(user_id, host_id), user_id, host_id LIMIT 64"""
    ).fetchall()
    point = benchmark(con, POINT_QUERY, [row[:2] for row in points], [row[2:] for row in points])
    aggregate = benchmark(
        con,
        AGGREGATE_QUERY,
        [(day["event_day"],) for day in days],
        [(day["events"], day["users"], day["hosts"]) for day in days],
    )
    return {
        "counts": counts,
        "day_aggregates": days,
        "pair_aggregate": pairs,
        "novelty": {
            "training_days": training_days,
            "cutoff_second_inclusive": cutoff,
            "baseline": baseline,
            "holdout_events": sum(day["events"] for day in novelty_by_day),
            "holdout_unseen_pair_events_with_seen_endpoints": sum(
                day["unseen_pair_events_with_seen_endpoints"] for day in novelty_by_day
            ),
            **novelty_totals,
            "by_day": novelty_by_day,
        },
        "query_latency": {"pair_summary_lookup": point, "raw_day_aggregate": aggregate},
    }


def compare_baselines(con: duckdb.DuckDBPyConnection, novelty: dict) -> dict:
    start = perf_counter()
    days = records(con.execute(BASELINE_COMPARISON, {"window_days": BASELINE_WINDOW_DAYS}))
    reference = novelty["by_day"]
    for day, frozen in zip(days, reference, strict=True):
        if (
            day["event_day"],
            day["evaluated_events"],
            day["fixed_novel_events"],
            day["fixed_novel_pair_days"],
        ) != (
            frozen["event_day"],
            frozen["events"],
            frozen["unseen_pair_events"],
            frozen["unseen_pairs"],
        ):
            raise ValueError("Fixed-baseline comparison did not reconcile with source events")
    totals = {
        metric: sum(day[metric] for day in days) for metric in days[0] if metric != "event_day"
    }
    return {
        "fixed_training_first_day": 1,
        "fixed_training_last_day": BASELINE_WINDOW_DAYS,
        "rolling_complete_prior_days": BASELINE_WINDOW_DAYS,
        "evaluation_first_day": days[0]["event_day"],
        "evaluation_last_day": days[-1]["event_day"],
        "incident_labels_available": False,
        "totals": totals,
        "by_day": days,
        "pair_day_aggregation_and_comparison_seconds": perf_counter() - start,
    }


def run(
    shard: Path,
    output: Path,
    expected_hash: str,
    threads: int,
    memory: str,
    training_days: int,
    *,
    baseline_comparison: bool = False,
) -> dict:
    if threads not in range(1, 9) or not re.fullmatch(r"[1-9][0-9]?GB", memory):
        raise ValueError("Use 1–8 query threads and a whole-GB memory limit")
    if training_days < 1:
        raise ValueError("Training days must be positive")
    if baseline_comparison and training_days != BASELINE_WINDOW_DAYS:
        raise ValueError("Baseline comparison uses a fixed seven-day window")
    timings = {}
    started_at = datetime.now(UTC).isoformat()
    total_start = start = perf_counter()
    with shard.open("rb") as source:
        digest = hashlib.file_digest(source, "sha256").hexdigest()
    if digest != expected_hash:
        raise ValueError(f"SHA-256 mismatch for {shard.name}: {digest}")
    timings["sha256"] = perf_counter() - start
    output.mkdir(parents=True, exist_ok=True)
    with tempfile.TemporaryDirectory(prefix="lanl-auth-", dir=output) as workspace:
        work = Path(workspace)
        raw = work / "auth.csv"
        db = work / "auth.duckdb"
        start = perf_counter()
        expanded_bytes = expand(shard, raw)
        timings["bzip2_expansion"] = perf_counter() - start
        config = {
            "threads": threads,
            "memory_limit": memory,
            "temp_directory": str(work / "spill"),
            "max_temp_directory_size": "8GB",
            "preserve_insertion_order": False,
        }
        with duckdb.connect(str(db), config=config) as con:
            analysis = analyze(con, raw, training_days, timings)
            if baseline_comparison:
                comparison = compare_baselines(con, analysis["novelty"])
                return {
                    "dataset": DATASET,
                    "shard": shard.name,
                    "sha256": digest,
                    **comparison,
                }
            con.execute("CHECKPOINT")
        db_bytes = db.stat().st_size
    timings["verified_local_input_through_cleanup"] = perf_counter() - total_start
    return {
        "started_at_utc": started_at,
        "dataset": DATASET,
        "mirror": MIRROR,
        "shard": shard.name,
        "sha256": digest,
        "checksum_source": f"{MIRROR}checksums.txt",
        "compressed_bytes": shard.stat().st_size,
        "expanded_bytes": expanded_bytes,
        "database_bytes": db_bytes,
        "environment": {
            "platform": platform.platform(),
            "logical_cpu_count": os.cpu_count(),
            "python": platform.python_version(),
            "duckdb": duckdb.__version__,
            "threads": threads,
            "memory_limit": memory,
            "spill_limit": config["max_temp_directory_size"],
        },
        "elapsed_wall_seconds": timings,
        **analysis,
    }


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--shard", type=Path, default=Path("data/lanl-auth") / SHARD)
    parser.add_argument("--output", type=Path, default=Path("runs/lanl-auth-v1"))
    parser.add_argument("--threads", type=int, default=6)
    parser.add_argument("--memory", default="8GB")
    parser.add_argument("--training-days", type=int, default=7)
    parser.add_argument(
        "--compare-baselines", action="store_true", help="Write the seven-day policy comparison"
    )
    args = parser.parse_args()
    summary = run(
        args.shard,
        args.output,
        SHA256,
        args.threads,
        args.memory,
        args.training_days,
        baseline_comparison=args.compare_baselines,
    )
    filename = "baseline-comparison.json" if args.compare_baselines else "summary.json"
    with tempfile.NamedTemporaryFile(mode="w", dir=args.output, delete=False) as receipt:
        receipt.write(json.dumps(summary, indent=2) + "\n")
    destination = args.output / filename
    Path(receipt.name).replace(destination)
    print(f"Wrote {destination}")


if __name__ == "__main__":
    main()
