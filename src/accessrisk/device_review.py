"""Export a label-free analyst queue with source references from the device replay."""

import argparse
import json
from pathlib import Path

import duckdb
import pandas as pd

from .cases import SAMPLE_REFS, resolve_samples
from .device import DEVICE_COUNTS
from .evaluation import queue_order
from .ranking import COUNTS

ARM = "common_candidates_with_device"
REFS = (*SAMPLE_REFS, "connect_first_id", "connect_last_id")


def review(scores: Path, staged: Path, day: str, budget: int) -> list[dict]:
    if budget < 1:
        raise ValueError("Expected a positive review budget")
    selected = pd.Timestamp(day).date()
    with duckdb.connect() as db:
        rows = db.execute(
            """
            SELECT day, account, score FROM read_parquet(?) WHERE day = ? AND arm = ?
            """,
            [str(scores), selected, ARM],
        ).df()
        if rows.empty:
            raise ValueError("No scored candidates for this day and arm")
        counters = ", ".join(COUNTS + DEVICE_COUNTS)
        refs = ", ".join(REFS)
        observations = db.execute(
            f"""
            SELECT day, account, {counters}, {refs}
            FROM read_parquet(?) AS observations JOIN read_parquet(?) AS evidence USING (day, account)
            WHERE day = ?
            """,
            [str(staged / "user_day.parquet"), str(staged / "evidence.parquet"), selected],
        ).df()
    queue = queue_order(rows, "score").head(budget)
    joined = queue.merge(observations, how="left", on=["day", "account"], validate="one_to_one")
    if joined.loc[:, (*COUNTS, *DEVICE_COUNTS)].isna().any().any():
        raise ValueError("Missing observations for selected cases")
    return [
        {
            "day": selected.isoformat(),
            "account": row["account"],
            "queue_position": position,
            "scoring_arm": ARM,
            "score": row["score"],
            "signals": {column: int(row[column]) for column in (*COUNTS, *DEVICE_COUNTS)},
            "representative_event_ids": {
                column: str(row[column]) for column in REFS if pd.notna(row[column])
            },
        }
        for position, row in enumerate(joined.to_dict("records"), 1)
    ]


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--day", required=True, help="Test date, YYYY-MM-DD")
    parser.add_argument("--budget", type=int, default=5)
    parser.add_argument(
        "--scores", type=Path, default=Path("runs/device-ablation-v2/test_scores.parquet")
    )
    parser.add_argument("--staged-dir", type=Path, default=Path("data/staged_device"))
    parser.add_argument("--resolve-from", type=Path, metavar="RAW_DIRECTORY")
    args = parser.parse_args()
    cases = review(args.scores, args.staged_dir, args.day, args.budget)
    if args.resolve_from:
        resolve_samples(cases, args.resolve_from)
    print(json.dumps(cases, indent=2))


if __name__ == "__main__":
    main()
