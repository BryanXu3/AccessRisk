"""Run a frozen-scope day-close replay and save machine-readable comparisons."""

import argparse
import hashlib
import json
import platform
from importlib.metadata import version
from pathlib import Path

import duckdb
import numpy as np
import pandas as pd
from sklearn.metrics import average_precision_score

from .evaluation import budget_curve, incident_curve
from .ranking import COUNTS, calendar_split, rank

ARMS = ("population_tail", "personal_tail", "iforest_raw", "iforest_context")
BUDGETS = (5, 10, 20, 50)


def load(path: Path) -> pd.DataFrame:
    with duckdb.connect() as db:
        frame = db.read_parquet(str(path)).df()
    required = {"day", "account", "label", *COUNTS}
    if missing := required.difference(frame.columns):
        raise ValueError(f"Missing input columns: {sorted(missing)}")
    frame["day"] = pd.to_datetime(frame["day"], errors="raise").dt.normalize()
    if frame[["day", "account", "label"]].isna().any().any():
        raise ValueError("day, account and label are required for every row")
    if not frame["account"].map(lambda value: isinstance(value, str) and bool(value)).all():
        raise ValueError("account must be a nonempty pseudonym")
    if not frame["label"].isin([0, 1]).all():
        raise ValueError("Expected binary labels")
    counts = frame.loc[:, COUNTS].to_numpy(dtype=float)
    if not np.isfinite(counts).all() or (counts < 0).any() or (counts % 1 != 0).any():
        raise ValueError("Expected finite nonnegative integer event counts")
    if frame.duplicated(["day", "account"]).any():
        raise ValueError("Expected one row per account-day")
    return frame.sort_values(["day", "account"], ignore_index=True)


def partition_report(partition: pd.DataFrame) -> dict:
    return {
        "rows": len(partition),
        "days": int(partition["day"].nunique()),
        "accounts": int(partition["account"].nunique()),
        "labelled_account_days": int(partition["label"].sum()),
        "labelled_accounts": int(
            partition.loc[partition["label"].astype(bool), "account"].nunique()
        ),
        "first": partition["day"].min().date().isoformat(),
        "last": partition["day"].max().date().isoformat(),
        "history_ready": int(partition["history_ready"].sum()),
    }


def evaluate(partition: pd.DataFrame) -> dict:
    positives = int(partition["label"].sum())
    return {
        arm: {
            "daily_budget": budget_curve(partition, arm, BUDGETS),
            "average_precision": float(average_precision_score(partition["label"], partition[arm]))
            if 0 < positives < len(partition)
            else None,
        }
        for arm in ARMS
    }


def replay(input_path: Path, output: Path, seed: int, evaluation_path: Path) -> dict:
    frame = load(input_path)
    split = calendar_split(frame["day"])
    scores = rank(frame, split, seed)
    test = scores.loc[split.test].copy()
    with input_path.open("rb") as handle:
        input_hash = hashlib.file_digest(handle, "sha256").hexdigest()

    with evaluation_path.open("rb") as handle:
        evaluation_hash = hashlib.file_digest(handle, "sha256").hexdigest()
    with duckdb.connect() as db:
        incidence = db.read_parquet(str(evaluation_path)).df()
    test_metrics = evaluate(test)
    for arm in ARMS:
        test_metrics[arm]["incident_budget"] = incident_curve(test, incidence, arm, BUDGETS)

    report = {
        "protocol": "day-close-v1",
        "input": input_path.name,
        "input_sha256": input_hash,
        "evaluation_sha256": evaluation_hash,
        "seed": seed,
        "software": {
            "python": platform.python_version(),
            **{name: version(name) for name in ("duckdb", "numpy", "pandas", "scikit-learn")},
        },
        "partitions": {
            "fit": partition_report(scores.loc[split.fit]),
            "development": partition_report(scores.loc[split.dev]),
            "test": partition_report(test),
        },
        "test": test_metrics,
        "development": evaluate(scores.loc[split.dev]),
    }
    output.mkdir(parents=True, exist_ok=True)
    with duckdb.connect() as db:
        db.from_df(test).write_parquet(str(output / "test_scores.parquet"))
    (output / "metrics.json").write_text(json.dumps(report, indent=2) + "\n", encoding="utf-8")
    return report


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--input", type=Path, default=Path("data/staged/user_day.parquet"))
    parser.add_argument("--evaluation", type=Path, default=Path("data/staged/evaluation.parquet"))
    parser.add_argument("--out", type=Path, default=Path("runs/day-close-v1"))
    parser.add_argument("--seed", type=int, default=20261120)
    args = parser.parse_args()
    report = replay(args.input, args.out, args.seed, args.evaluation)
    print(json.dumps(report["partitions"], indent=2))
    print(f"Saved {args.out / 'metrics.json'}")


if __name__ == "__main__":
    main()
