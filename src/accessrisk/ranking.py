"""Rank observed account-days without using case labels or account identifiers as features."""

from dataclasses import dataclass

import numpy as np
import pandas as pd
from sklearn.ensemble import IsolationForest

COUNTS = ("logon_count", "logon_hosts", "file_count", "file_hosts")
FEATURE_WINDOW = "30D"
MIN_HISTORY_DAYS = 5
LOG_IQR_FLOOR = 0.25


@dataclass(frozen=True)
class TemporalSplit:
    fit: pd.Series
    dev: pd.Series
    test: pd.Series
    fit_end: pd.Timestamp
    dev_end: pd.Timestamp


def calendar_split(day: pd.Series) -> TemporalSplit:
    """Cut by observed dates, with cutoffs chosen independently of the labels."""
    dates = pd.DatetimeIndex(day.unique()).sort_values()
    if len(dates) < 15:
        raise ValueError(
            "At least 15 distinct observation days are required for a temporal replay."
        )
    fit_end = dates[int(len(dates) * 0.60) - 1]
    dev_end = dates[int(len(dates) * 0.80) - 1]
    return TemporalSplit(
        day <= fit_end, (day > fit_end) & (day <= dev_end), day > dev_end, fit_end, dev_end
    )


def historical_context(frame: pd.DataFrame) -> tuple[pd.DataFrame, pd.DataFrame]:
    """Compute a causal per-account median and IQR of log1p counts on prior observed days."""
    values = frame.loc[:, COUNTS].astype(float)
    medians = np.full(values.shape, np.nan)
    iqrs = np.full(values.shape, np.nan)
    log_counts = np.log1p(values)
    for indices in frame.groupby("account", sort=False).indices.values():
        history = log_counts.iloc[indices].set_index(pd.DatetimeIndex(frame["day"].iloc[indices]))
        rolling = history.rolling(FEATURE_WINDOW, closed="left", min_periods=MIN_HISTORY_DAYS)
        medians[indices] = rolling.median()
        iqrs[indices] = rolling.quantile(0.75) - rolling.quantile(0.25)

    log_median = pd.DataFrame(medians, index=frame.index, columns=COUNTS)
    scale = pd.DataFrame(iqrs, index=frame.index, columns=COUNTS).clip(lower=LOG_IQR_FLOOR)
    deviation = (log_counts - log_median) / scale
    return deviation, np.expm1(log_median)


def rank(frame: pd.DataFrame, split: TemporalSplit, seed: int) -> pd.DataFrame:
    """Run two transparent scores and two matched IsolationForest arms."""
    raw = np.log1p(frame.loc[:, COUNTS].astype(float))
    deviation, medians = historical_context(frame)
    context_ready = deviation.notna().all(axis=1)
    population_tail = []
    for column in COUNTS:
        reference = np.sort(raw.loc[split.fit, column].to_numpy())
        population_tail.append(
            np.searchsorted(reference, raw[column], side="left") / len(reference)
        )
    population_score = np.max(population_tail, axis=0)
    # Missing personal history falls back to the population ordering. Scores >= 1
    # denote an upward personal deviation of at least one historical scale unit.
    personal_score = deviation.max(axis=1).fillna(0).clip(lower=0)
    personal_score = np.where(personal_score >= 1, personal_score, population_score)
    augmented = pd.concat([raw, deviation.fillna(0).add_prefix("relative_")], axis=1)
    arms = {"iforest_raw": raw, "iforest_context": augmented}

    result = frame.loc[:, ["day", "account", *COUNTS, "label"]].copy()
    result["population_tail"] = population_score
    result["personal_tail"] = personal_score
    result["history_ready"] = context_ready
    for name, matrix in arms.items():
        model = IsolationForest(
            n_estimators=128,
            max_samples=min(512, int(split.fit.sum())),
            random_state=seed,
            n_jobs=2,
        )
        model.fit(matrix.loc[split.fit])
        result[name] = -model.score_samples(matrix)
    for column in COUNTS:
        result[f"history_{column}_median"] = medians[column].round(4)
    return result
