"""Metrics for evaluating daily user-day review queues."""

from datetime import date, datetime
from numbers import Integral

import numpy as np
import pandas as pd


def _calendar_day(value: object) -> date:
    if isinstance(value, datetime) and not pd.isna(value):
        return value.date()
    if isinstance(value, date) and not pd.isna(value):
        return value
    if isinstance(value, str):
        try:
            parsed = date.fromisoformat(value)
            if parsed.isoformat() == value:
                return parsed
        except ValueError:
            pass
    raise ValueError("day must contain dates or YYYY-MM-DD strings")


def queue_order(frame: pd.DataFrame, score_col: str) -> pd.DataFrame:
    """Sort by observation day, descending score, and a label-independent tie breaker."""
    return frame.sort_values(["day", score_col, "account"], ascending=[True, False, True])


def budget_curve(
    frame: pd.DataFrame,
    score_col: str,
    budgets: tuple[int, ...],
) -> list[dict]:
    """Measure pooled user-day precision and recall at daily review budgets.

    On each day with candidates, sort by descending score and then ascending
    account identifier (case-sensitive lexical order). Review at most the
    budgeted number of actual candidates. The order never uses labels or row
    position. Report counts pooled across days in the supplied frame, without
    padding queues. When a denominator is zero, report that rate as None.
    """
    required = {"day", "account", "label", score_col}
    missing = required.difference(frame.columns)
    if missing:
        raise ValueError(f"missing columns: {', '.join(sorted(missing))}")
    if score_col in {"day", "account", "label"}:
        raise ValueError("score_col must be distinct from day, account, and label")
    if any(isinstance(k, bool) or not isinstance(k, Integral) or k < 0 for k in budgets):
        raise ValueError("budgets must be non-negative integers")

    days = frame["day"].map(_calendar_day)
    if not frame["account"].map(lambda account: isinstance(account, str)).all():
        raise ValueError("account must contain strings")
    if not frame["label"].isin([0, 1]).all():
        raise ValueError("label must contain only booleans or 0/1")

    try:
        scores = pd.to_numeric(frame[score_col], errors="raise")
    except (TypeError, ValueError) as exc:
        raise ValueError("scores must be finite real numbers") from exc
    if (
        np.iscomplexobj(scores)
        or not np.isfinite(scores.to_numpy(dtype=float, na_value=np.nan)).all()
    ):
        raise ValueError("scores must be finite real numbers")

    candidates = pd.DataFrame(
        {
            "day": days,
            "account": frame["account"],
            "label": frame["label"].astype(int),
            "score": scores,
        }
    )
    if candidates.duplicated(["day", "account"]).any():
        raise ValueError("each day/account pair must be unique")

    ranked = queue_order(candidates, "score")
    daily_position = ranked.groupby("day", sort=False).cumcount()
    candidate_days = int(candidates["day"].nunique())
    positives = int(candidates["label"].sum())
    curve = []
    for budget in budgets:
        reviewed = ranked.loc[daily_position < budget]
        alerts = len(reviewed)
        hits = int(reviewed["label"].sum())
        curve.append(
            {
                "budget": int(budget),
                "alerts": alerts,
                "positives": positives,
                "hits": hits,
                "recall": hits / positives if positives else None,
                "precision": hits / alerts if alerts else None,
                "alerted_days": int(reviewed["day"].nunique()),
                "candidate_days": candidate_days,
            }
        )
    return curve


def incident_curve(
    partition: pd.DataFrame,
    incidence: pd.DataFrame,
    score_col: str,
    budgets: tuple[int, ...],
) -> list[dict]:
    """Count distinct supported incidents getting any selected account-day in this partition."""
    keys = ["day", "account"]
    annotated = incidence.assign(day=pd.to_datetime(incidence["day"]))
    ranked = queue_order(partition, score_col).loc[:, [*keys, "label"]].copy()
    ranked["queue_position"] = ranked.groupby("day", sort=False).cumcount()
    hits = ranked.merge(annotated, on=keys, how="left", validate="one_to_many")
    matched = hits["incident_id"].notna()
    if not (hits["label"].astype(bool) == matched).all():
        raise ValueError("Incidence and binary labels disagree for a scored account-day.")
    total = int(hits["incident_id"].nunique())
    curve = []
    for budget in budgets:
        selected = hits.loc[matched & (hits["queue_position"] < budget)]
        curve.append(
            {
                "budget": budget,
                "incidents_supported": total,
                "incidents_hit": int(selected["incident_id"].nunique()),
            }
        )
    return curve
