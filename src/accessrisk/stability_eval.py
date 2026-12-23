"""Measure ranking sensitivity to holding out event accounts in a forward replay."""

import argparse
import hashlib
import json
import platform
from importlib.metadata import version
from pathlib import Path

import numpy as np
import pandas as pd
from sklearn.ensemble import IsolationForest

from .device import DEVICE_COUNTS
from .device_ablation import DEV_END, FIT_END, SEED, read_inputs
from .evaluation import budget_curve, incident_curve
from .experiment import BUDGETS
from .ranking import COUNTS

FOLDS = 3
ARMS = {
    "common_candidates_no_device": COUNTS,
    "common_candidates_with_device": (*COUNTS, *DEVICE_COUNTS),
}


def account_fold(account: str) -> int:
    return int.from_bytes(hashlib.sha256(account.encode("utf-8")).digest(), "big") % FOLDS


def score_fold(
    matrix: pd.DataFrame, fit: pd.Series, calibration: pd.Series, test: pd.Series
) -> np.ndarray:
    model = IsolationForest(
        n_estimators=128, max_samples=min(512, int(fit.sum())), random_state=SEED, n_jobs=2
    )
    model.fit(matrix.loc[fit])
    reference = np.sort(-model.score_samples(matrix.loc[calibration]))
    scores = -model.score_samples(matrix.loc[test])
    return np.searchsorted(reference, scores, side="left") / len(reference)


def describe_partition(
    candidates: pd.DataFrame, incidence: pd.DataFrame, *, with_metrics: bool = False
) -> dict:
    summary = {
        "first_date": candidates["day"].min().date().isoformat(),
        "last_date": candidates["day"].max().date().isoformat(),
        "observation_days": int(candidates["day"].nunique()),
        "accounts": int(candidates["account"].nunique()),
        "account_days": len(candidates),
    }
    if with_metrics:
        supported = incidence.merge(candidates[["day", "account"]], on=["day", "account"])
        summary.update(
            positive_account_days=int(candidates["label"].sum()),
            supported_incidents=int(supported["incident_id"].nunique()),
        )
    return summary


def replay(staged: Path, output: Path) -> dict:
    frame, incidence = read_inputs(staged)
    account_groups = {account: account_fold(account) for account in frame["account"].unique()}
    groups = frame["account"].map(account_groups)
    train_dates = frame["day"] <= FIT_END
    calibration_dates = (frame["day"] > FIT_END) & (frame["day"] <= DEV_END)
    test_dates = frame["day"] > DEV_END
    results = frame.loc[test_dates, ["day", "account", "label"]].copy()
    observed_test_dates = pd.DatetimeIndex(results["day"].unique()).sort_values()
    if len(observed_test_dates) < 2:
        raise ValueError("At least two distinct test dates are required")
    first_half_end = observed_test_dates[len(observed_test_dates) // 2 - 1]
    log_counts = np.log1p(frame.loc[:, ARMS["common_candidates_with_device"]].astype(float))
    folds = []
    for fold in range(FOLDS):
        held = groups == fold
        fit = ~held & train_dates
        calibration = ~held & calibration_dates
        test = held & test_dates
        if not (fit.any() and calibration.any() and test.any()):
            raise ValueError(f"Missing fit, calibration or test candidates in fold {fold}")
        folds.append(
            {
                "fold": fold,
                "fit": describe_partition(frame.loc[fit], incidence),
                "calibration": describe_partition(frame.loc[calibration], incidence),
                "test": describe_partition(frame.loc[test], incidence, with_metrics=True),
            }
        )
        for arm, columns in ARMS.items():
            results.loc[frame.index[test], arm] = score_fold(
                log_counts.loc[:, columns], fit, calibration, test
            )

    partitions = {
        "full_test": results,
        "first_half_by_date": results.loc[results["day"] <= first_half_end],
        "second_half_by_date": results.loc[results["day"] > first_half_end],
    }
    by_period = {}
    for period, candidates in partitions.items():
        by_period[period] = {
            **describe_partition(candidates, incidence, with_metrics=True),
            "arms": {
                arm: {
                    "daily_budget": budget_curve(candidates, arm, BUDGETS),
                    "incident_budget": incident_curve(candidates, incidence, arm, BUDGETS),
                }
                for arm in ARMS
            },
        }
    hashes = {}
    for filename in ("user_day.parquet", "evaluation.parquet", "dataset.json"):
        with (staged / filename).open("rb") as source:
            hashes[filename] = hashlib.file_digest(source, "sha256").hexdigest()
    report = {
        "protocol": "ranking-stability-v1",
        "scope": "Group-exclusion sensitivity on the previously inspected CERT r4.2 test tail",
        "fit_end_inclusive": FIT_END.date().isoformat(),
        "calibration_end_inclusive": DEV_END.date().isoformat(),
        "first_test_half_end_inclusive": first_half_end.date().isoformat(),
        "fold_assignment": "SHA256 of exact event account UTF-8 bytes as big-endian integer modulo 3",
        "holdout_unit": "event account",
        "seed": SEED,
        "score": "Fold-specific strict-less empirical percentile of IsolationForest anomaly score "
        "on earlier other-fold calibration rows. Sort pooled scores per day; break ties by account.",
        "budgets": BUDGETS,
        "features": ARMS,
        "input_sha256": hashes,
        "software": {
            "python": platform.python_version(),
            **{name: version(name) for name in ("duckdb", "numpy", "pandas", "scikit-learn")},
        },
        "folds": folds,
        "test": by_period,
    }
    output.mkdir(parents=True, exist_ok=True)
    (output / "metrics.json").write_text(json.dumps(report, indent=2) + "\n", encoding="utf-8")
    return report


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--staged-dir", type=Path, default=Path("data/staged_device"))
    parser.add_argument("--out", type=Path, default=Path("runs/ranking-stability-v1"))
    args = parser.parse_args()
    replay(args.staged_dir, args.out)
    print(f"Saved {args.out / 'metrics.json'}")


if __name__ == "__main__":
    main()
