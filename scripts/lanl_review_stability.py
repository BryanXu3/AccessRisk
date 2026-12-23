"""Compare fixed and rolling novelty queues under a daily LANL review budget."""

import argparse
import hashlib
import json
import tempfile
from pathlib import Path

import duckdb

from accessrisk.lanl_scale import (
    BASELINE_WINDOW_DAYS,
    DATASET,
    LOAD_EVENTS,
    SHA256,
    SHARD,
    expand,
    records,
)
from accessrisk.review_queues import (
    BUDGETS,
    REASONS,
    REVIEW_BUDGET,
    jaccard,
    summarize_partition,
    validate_counts,
)

SWEEP_OUTPUT = Path("results/lanl-review-budgets-v1/summary.json")
HOLDOUT_START_DAY = 22
LAST_DAY = 28
SHARD_EVENTS = 67_054_840
THREADS = 2
MEMORY_LIMIT = "1.5GB"
SPILL_LIMIT = "512MB"
OUTPUT = Path("results/lanl-review-stability-v1/summary.json")

LOAD_PAIR_DAYS = f"""
CREATE TEMP TABLE pair_days AS
SELECT event_day, user_id, host_id, count(*) AS events, min(event_second) AS first_second
FROM ({LOAD_EVENTS.lstrip().removeprefix("CREATE TABLE auth AS")}) AS auth
GROUP BY event_day, user_id, host_id
"""

DAILY_QUEUES = """
WITH history AS (
    SELECT *,
           first_value(event_day) OVER pair_history > $window_days AS fixed_flag,
           coalesce(
               lag(event_day) OVER pair_history < event_day - $window_days, true
           ) AS rolling_flag
    FROM pair_days
    WINDOW pair_history AS (
        PARTITION BY user_id, host_id ORDER BY event_day
        ROWS BETWEEN UNBOUNDED PRECEDING AND CURRENT ROW
    )
), ranked AS (
    SELECT *,
           row_number() OVER (
               PARTITION BY event_day
               ORDER BY fixed_flag DESC, events DESC, first_second, user_id, host_id
           ) AS fixed_rank,
           row_number() OVER (
               PARTITION BY event_day
               ORDER BY rolling_flag DESC, events DESC, first_second, user_id, host_id
           ) AS rolling_rank
    FROM history WHERE event_day > $window_days
), selected AS (
    SELECT *,
           fixed_flag AND fixed_rank <= $budget AS fixed_selected,
           rolling_flag AND rolling_rank <= $budget AS rolling_selected
    FROM ranked
)
SELECT event_day AS day, sum(events)::BIGINT AS events, count(*) AS pair_days,
       count(*) FILTER (WHERE fixed_flag) AS fixed_eligible,
       count(*) FILTER (WHERE rolling_flag) AS rolling_eligible,
       count(*) FILTER (WHERE fixed_selected) AS fixed_selected,
       count(*) FILTER (WHERE rolling_selected) AS rolling_selected,
       count(*) FILTER (WHERE fixed_selected AND rolling_selected) AS shared_selected,
       count(*) FILTER (WHERE fixed_selected AND NOT rolling_selected) AS fixed_only_selected,
       count(*) FILTER (WHERE rolling_selected AND NOT fixed_selected) AS rolling_only_selected,
       count(*) FILTER (WHERE fixed_selected AND NOT rolling_flag) AS fixed_only_ineligible,
       count(*) FILTER (WHERE fixed_selected AND rolling_flag AND NOT rolling_selected)
           AS fixed_only_below_cut,
       count(*) FILTER (WHERE rolling_selected AND NOT fixed_flag) AS rolling_only_ineligible,
       count(*) FILTER (WHERE rolling_selected AND fixed_flag AND NOT fixed_selected)
           AS rolling_only_below_cut
FROM selected GROUP BY day ORDER BY day
"""


def analyze_daily(con: duckdb.DuckDBPyConnection, budget: int = REVIEW_BUDGET) -> list[dict]:
    if budget < 1:
        raise ValueError("Review budget must be positive")
    daily = records(
        con.execute(DAILY_QUEUES, {"window_days": BASELINE_WINDOW_DAYS, "budget": budget})
    )
    for day in daily:
        day["partition"] = "holdout" if day["day"] >= HOLDOUT_START_DAY else "reference"
        day["jaccard"] = jaccard(day)
        validate_counts(day, budget)
    return daily


def analyze_budget(con: duckdb.DuckDBPyConnection, budget: int) -> dict:
    daily = analyze_daily(con, budget)
    if [day["day"] for day in daily] != list(range(BASELINE_WINDOW_DAYS + 1, LAST_DAY + 1)):
        raise ValueError("Expected one result for every evaluation day")
    partitions = {
        name: summarize_partition([day for day in daily if day["partition"] == name])
        for name in ("reference", "holdout")
    }
    return {"partitions": partitions, "daily": daily}


def run(shard: Path, *, sweep: bool = False) -> dict:
    with shard.open("rb") as source:
        digest = hashlib.file_digest(source, "sha256").hexdigest()
    if digest != SHA256:
        raise ValueError("SHA-256 mismatch for the expected LANL shard")
    with tempfile.TemporaryDirectory(prefix="lanl-review-stability-") as workspace:
        work = Path(workspace)
        raw = work / "auth.csv"
        expanded_bytes = expand(shard, raw)
        config = {
            "threads": THREADS,
            "memory_limit": MEMORY_LIMIT,
            "temp_directory": str(work / "spill"),
            "max_temp_directory_size": SPILL_LIMIT,
            "preserve_insertion_order": False,
        }
        with duckdb.connect(":memory:", config=config) as con:
            con.execute(LOAD_PAIR_DAYS, [str(raw)])
            raw.unlink()
            day_count, min_day, max_day, events = con.execute(
                """SELECT count(DISTINCT event_day), min(event_day), max(event_day), sum(events)
                   FROM pair_days"""
            ).fetchone()
            if (day_count, min_day, max_day, events) != (LAST_DAY, 1, LAST_DAY, SHARD_EVENTS):
                raise ValueError("Pair-day aggregation does not reconcile with the verified shard")
            if sweep:
                results = {"budgets": {str(k): analyze_budget(con, k) for k in BUDGETS}}
            else:
                results = analyze_budget(con, REVIEW_BUDGET)
                # Keep the original single-budget artifact byte-compatible.
                for row in [*results["daily"], *results["partitions"].values()]:
                    for field in REASONS:
                        row.pop(field)
    return {
        "dataset": DATASET,
        "shard": SHARD,
        "sha256": digest,
        "protocol": {
            "fixed_training_first_day": 1,
            "fixed_training_last_day": BASELINE_WINDOW_DAYS,
            "rolling_complete_prior_days": BASELINE_WINDOW_DAYS,
            **(
                {"daily_review_budgets": list(BUDGETS)}
                if sweep
                else {"daily_review_budget": REVIEW_BUDGET}
            ),
            "candidate_unit": "user_computer_day",
            "ranking": ["events_desc", "first_second_asc", "user_id_asc", "host_id_asc"],
            "incident_labels_available": False,
        },
        "execution": {
            "duckdb_version": duckdb.__version__,
            "threads": THREADS,
            "memory_limit": MEMORY_LIMIT,
            "spill_limit": SPILL_LIMIT,
            "expanded_input_bytes": expanded_bytes,
            "events_in_shard": events,
        },
        **results,
    }


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--shard", type=Path, default=Path("data/lanl-auth") / SHARD)
    parser.add_argument("--output", type=Path)
    parser.add_argument("--sweep", action="store_true", help="Compare five daily review budgets")
    args = parser.parse_args()
    if args.output is None:
        args.output = SWEEP_OUTPUT if args.sweep else OUTPUT
    summary = run(args.shard, sweep=args.sweep)
    args.output.parent.mkdir(parents=True, exist_ok=True)
    with tempfile.NamedTemporaryFile(mode="w", dir=args.output.parent, delete=False) as receipt:
        receipt.write(json.dumps(summary, indent=2) + "\n")
    Path(receipt.name).replace(args.output)
    print(f"Wrote {args.output}")


if __name__ == "__main__":
    main()
