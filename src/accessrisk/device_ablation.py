"""Compare device features using the same answer labels and daily review budgets."""

import argparse
import hashlib
import json
import platform
from importlib.metadata import version
from pathlib import Path

import duckdb
import numpy as np
import pandas as pd
from sklearn.ensemble import IsolationForest

from .device import DEVICE_COUNTS
from .evaluation import budget_curve, incident_curve
from .experiment import BUDGETS, load
from .ranking import COUNTS

FIT_END = pd.Timestamp("2010-10-28")
DEV_END = pd.Timestamp("2011-02-05")
SEED = 20261120


def read_inputs(staged: Path) -> tuple[pd.DataFrame, pd.DataFrame]:
    frame = load(staged / "user_day.parquet")
    required = {*DEVICE_COUNTS, "has_baseline_events"}
    if missing := required.difference(frame.columns):
        raise ValueError(f"Missing device replay fields: {sorted(missing)}")
    values = frame.loc[:, DEVICE_COUNTS].to_numpy(dtype=float)
    if not np.isfinite(values).all() or (values < 0).any() or (values % 1 != 0).any():
        raise ValueError("Expected finite nonnegative device event counts")
    if not frame["has_baseline_events"].isin([False, True]).all():
        raise ValueError("Expected boolean two-source eligibility")
    baseline = frame["has_baseline_events"].astype(bool)
    if frame.loc[~baseline, COUNTS].ne(0).any().any():
        raise ValueError("A device-only candidate has two-source activity counts")
    with duckdb.connect() as db:
        incidence = db.read_parquet(str(staged / "evaluation.parquet")).df()
    incidence["day"] = pd.to_datetime(incidence["day"], errors="raise").dt.normalize()
    labels = pd.MultiIndex.from_frame(frame.loc[frame["label"].astype(bool), ["day", "account"]])
    annotations = pd.MultiIndex.from_frame(incidence[["day", "account"]].drop_duplicates())
    if not labels.sort_values().equals(annotations.sort_values()):
        raise ValueError("Three-source incidence and account-day labels disagree")
    return frame, incidence


def fit_and_score(frame: pd.DataFrame, columns: tuple[str, ...]) -> pd.DataFrame:
    features = np.log1p(frame.loc[:, columns].astype(float))
    fit = frame["day"] <= FIT_END
    test = frame["day"] > DEV_END
    if not fit.any() or not test.any():
        raise ValueError("No candidates inside the frozen fit or test interval")
    model = IsolationForest(
        n_estimators=128, max_samples=min(512, int(fit.sum())), random_state=SEED, n_jobs=2
    )
    model.fit(features.loc[fit])
    scores = frame.loc[test, ["day", "account", "label"]].copy()
    scores["score"] = -model.score_samples(features.loc[test])
    return scores


def replay(staged: Path, output: Path) -> dict:
    frame, incidence = read_inputs(staged)
    test_incidence = incidence.loc[incidence["day"] > DEV_END]
    all_incidents = int(test_incidence["incident_id"].nunique())
    all_positives = int(frame.loc[frame["day"] > DEV_END, "label"].sum())
    arms = {
        "two_source_eligible": (frame.loc[frame["has_baseline_events"].astype(bool)], COUNTS),
        "common_candidates_no_device": (frame, COUNTS),
        "common_candidates_with_device": (frame, (*COUNTS, *DEVICE_COUNTS)),
    }
    metrics = {}
    score_tables = []
    for arm, (candidates, columns) in arms.items():
        scores = fit_and_score(candidates, columns)
        day_budget = budget_curve(scores, "score", BUDGETS)
        incident_budget = incident_curve(scores, test_incidence, "score", BUDGETS)
        for day, incident in zip(day_budget, incident_budget, strict=True):
            day["all_source_positives"] = all_positives
            day["recall_all_source"] = day["hits"] / all_positives if all_positives else None
            incident["all_source_incidents"] = all_incidents
            incident["recall_all_source"] = (
                incident["incidents_hit"] / all_incidents if all_incidents else None
            )
        metrics[arm] = {
            "features": columns,
            "fit_candidates": int((candidates["day"] <= FIT_END).sum()),
            "test_candidates": len(scores),
            "test_observation_days": int(scores["day"].nunique()),
            "visible_positives": int(scores["label"].sum()),
            "visible_incidents": incident_budget[0]["incidents_supported"],
            "daily_budget": day_budget,
            "incident_budget": incident_budget,
        }
        score_tables.append(scores.assign(arm=arm))
    input_sha256 = {}
    for filename in ("user_day.parquet", "evaluation.parquet", "dataset.json"):
        with (staged / filename).open("rb") as source:
            input_sha256[filename] = hashlib.file_digest(source, "sha256").hexdigest()
    report = {
        "protocol": "device-ablation-v2",
        "scope": "Exploratory on the previously inspected CERT r4.2 test tail",
        "fit_end": FIT_END.date().isoformat(),
        "development_end": DEV_END.date().isoformat(),
        "seed": SEED,
        "input_sha256": input_sha256,
        "software": {
            "python": platform.python_version(),
            **{name: version(name) for name in ("duckdb", "numpy", "pandas", "scikit-learn")},
        },
        "test": metrics,
    }
    output.mkdir(parents=True, exist_ok=True)
    result = pd.concat(score_tables, ignore_index=True)
    with duckdb.connect() as db:
        db.from_df(result).write_parquet(str(output / "test_scores.parquet"))
    (output / "metrics.json").write_text(json.dumps(report, indent=2) + "\n", encoding="utf-8")
    return report


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--staged-dir", type=Path, default=Path("data/staged_device"))
    parser.add_argument("--out", type=Path, default=Path("runs/device-ablation-v2"))
    args = parser.parse_args()
    replay(args.staged_dir, args.out)
    print(f"Saved {args.out / 'metrics.json'}")


if __name__ == "__main__":
    main()
