"""Prepare label-free, traceable case summaries for an analyst's review queue."""

import argparse
import json
from pathlib import Path

import duckdb
import pandas as pd

from .evaluation import queue_order
from .experiment import ARMS
from .ranking import COUNTS

SAMPLE_REFS = ("logon_first_id", "logon_last_id", "file_first_id", "file_last_id")


def review_queue(
    scores: pd.DataFrame,
    evidence: pd.DataFrame,
    day: str,
    arm: str,
    budget: int,
) -> list[dict]:
    """List scores, observed counters and representative source keys, with no evaluation labels."""
    if arm not in ARMS or budget < 1:
        raise ValueError("Expected a known scoring arm and a positive review budget.")
    selected_day = pd.Timestamp(day)
    keys = ["day", "account"]
    observed = scores.loc[pd.to_datetime(scores["day"]) == selected_day]
    ranked = queue_order(observed, arm).head(budget)
    evidence_on_day = evidence.loc[pd.to_datetime(evidence["day"]) == selected_day]
    use_columns = [*keys, *SAMPLE_REFS]
    # Normalise the join key because Parquet readers can use different timestamp units.
    ranked = ranked.assign(day=selected_day)
    refs = evidence_on_day.loc[:, use_columns].assign(day=selected_day)
    joined = ranked.merge(refs, how="left", on=keys, validate="one_to_one", indicator=True)
    if joined["_merge"].ne("both").any():
        raise ValueError("Missing event-reference rows for the selected replay cases.")
    cases = []
    for row in joined.to_dict("records"):
        signals = {}
        for feature in COUNTS:
            median = row[f"history_{feature}_median"]
            signals[feature] = {
                "observed": int(row[feature]),
                "historical_reference": float(median) if pd.notna(median) else None,
            }
        cases.append(
            {
                "day": selected_day.date().isoformat(),
                "account": row["account"],
                "scoring_arm": arm,
                "score": float(row[arm]),
                "history_ready": bool(row["history_ready"]),
                "signals": signals,
                "representative_event_ids": {
                    name: str(row[name]) for name in SAMPLE_REFS if pd.notna(row.get(name))
                },
            }
        )
    return cases


def resolve_samples(cases: list[dict], raw: Path) -> None:
    """Attach only source time, device and action to the representative event IDs."""
    with duckdb.connect() as db:
        for channel, reference_prefix in (
            ("logon", "logon_"),
            ("file", "file_"),
            ("device", "connect_"),
        ):
            ids = {
                event_id
                for case in cases
                for ref, event_id in case["representative_event_ids"].items()
                if ref.startswith(reference_prefix)
            }
            if not ids:
                continue
            activity = "'FileCopy'" if channel == "file" else "activity"
            rows = db.execute(
                f"""
                SELECT trim(id), strptime(date, '%m/%d/%Y %H:%M:%S'), "user", pc, {activity}
                FROM read_csv(?, header=true, all_varchar=true)
                WHERE trim(id) IN (SELECT unnest(?))
                """,
                [str(raw / f"{channel}.csv"), sorted(ids)],
            ).fetchall()
            if len(rows) != len(ids):
                raise ValueError(f"Unable to uniquely resolve all {channel} event references.")
            events = {item[0]: item[1:] for item in rows}
            for case in cases:
                matches = case.setdefault("source_events", {})
                for ref, event_id in case["representative_event_ids"].items():
                    if not ref.startswith(reference_prefix):
                        continue
                    at, account, host, action = events[event_id]
                    if account != case["account"] or at.date().isoformat() != case["day"]:
                        raise ValueError("Source event does not match the account-day.")
                    matches[ref] = {
                        "source": f"{channel}.csv",
                        "id": event_id,
                        "source_time": at.isoformat(),
                        "host": host,
                        "action": action,
                    }


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "--scores", type=Path, default=Path("runs/day-close-v1/test_scores.parquet")
    )
    parser.add_argument("--evidence", type=Path, default=Path("data/staged/evidence.parquet"))
    parser.add_argument("--day", required=True)
    parser.add_argument("--arm", choices=ARMS, default="iforest_context")
    parser.add_argument("--budget", type=int, default=5)
    parser.add_argument("--resolve-from", type=Path, metavar="RAW_DIRECTORY")
    args = parser.parse_args()
    with duckdb.connect() as db:
        scores = db.read_parquet(str(args.scores)).df()
        evidence = db.read_parquet(str(args.evidence)).df()
    cases = review_queue(scores, evidence, args.day, args.arm, args.budget)
    if args.resolve_from:
        resolve_samples(cases, args.resolve_from)
    print(json.dumps(cases, indent=2))


if __name__ == "__main__":
    main()
