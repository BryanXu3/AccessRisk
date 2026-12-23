"""Aggregate and reconcile the anonymous LANL review queues."""

from statistics import median

REVIEW_BUDGET = 100
BUDGETS = (25, 50, 100, 200, 500)
DAILY_TOTALS = (
    "events",
    "pair_days",
    "fixed_eligible",
    "rolling_eligible",
    "fixed_selected",
    "rolling_selected",
    "shared_selected",
    "fixed_only_selected",
    "rolling_only_selected",
)
REASONS = (
    "fixed_only_ineligible",
    "fixed_only_below_cut",
    "rolling_only_ineligible",
    "rolling_only_below_cut",
)


def jaccard(counts: dict) -> float | None:
    union = counts["fixed_selected"] + counts["rolling_selected"] - counts["shared_selected"]
    return counts["shared_selected"] / union if union else None


def summarize_partition(daily: list[dict]) -> dict:
    totals = {metric: sum(day[metric] for day in daily) for metric in DAILY_TOTALS + REASONS}
    overlaps = [day["jaccard"] for day in daily if day["jaccard"] is not None]
    return {
        "start_day": daily[0]["day"],
        "end_day": daily[-1]["day"],
        "days": len(daily),
        **totals,
        "pooled_jaccard": jaccard(totals),
        "daily_jaccard": {
            "min": min(overlaps, default=None),
            "median": median(overlaps) if overlaps else None,
            "max": max(overlaps, default=None),
        },
    }


def validate_counts(day: dict, budget: int) -> None:
    if any(type(day[k]) is not int or day[k] < 0 for k in DAILY_TOTALS + REASONS):
        raise ValueError("Expected non-negative integer queue counts")
    for policy in ("fixed", "rolling"):
        reasons = day[f"{policy}_only_ineligible"] + day[f"{policy}_only_below_cut"]
        if reasons != day[f"{policy}_only_selected"]:
            raise ValueError(f"Exclusive counts for {policy} do not reconcile with reasons")
        if day[f"{policy}_selected"] != min(budget, day[f"{policy}_eligible"]):
            raise ValueError(f"Selected count for {policy} does not reconcile with the budget")
        if day[f"{policy}_selected"] != day[f"{policy}_only_selected"] + day["shared_selected"]:
            raise ValueError(f"Selected count for {policy} does not reconcile with overlap")


def checked_budgets(sweep: dict, reference: dict) -> dict:
    """Cross-check all dates with the original run before exporting numeric data."""
    budgets = sweep["budgets"]
    if set(budgets) != set(map(str, BUDGETS)):
        raise ValueError("Missing or unexpected daily budget")
    protocol = dict(reference["protocol"])
    if protocol.pop("daily_review_budget") != REVIEW_BUDGET:
        raise ValueError("Unexpected reference budget")
    protocol["daily_review_budgets"] = list(BUDGETS)
    if sweep["protocol"] != protocol or sweep["sha256"] != reference["sha256"]:
        raise ValueError("LANL sweep protocol or shard mismatch")
    for key, result in budgets.items():
        budget = int(key)
        daily = result["daily"]
        if len(daily) != len(reference["daily"]) or set(result) != {"daily", "partitions"}:
            raise ValueError("Unexpected queue shape")
        for day, old in zip(daily, reference["daily"], strict=True):
            if set(day) != {"day", "partition", "jaccard", *DAILY_TOTALS, *REASONS}:
                raise ValueError("Unexpected queue fields")
            if any(
                day[k] != old[k]
                for k in (
                    "day",
                    "partition",
                    "events",
                    "pair_days",
                    "fixed_eligible",
                    "rolling_eligible",
                )
            ):
                raise ValueError("Daily candidate pools differ from the original experiment")
            validate_counts(day, budget)
            if day["jaccard"] != jaccard(day):
                raise ValueError("Unexpected daily Jaccard")
            if budget == REVIEW_BUDGET and any(day[k] != v for k, v in old.items()):
                raise ValueError("Daily replay differs from the original budget")
        expected = {
            name: summarize_partition([d for d in daily if d["partition"] == name])
            for name in ("reference", "holdout")
        }
        if result["partitions"] != expected:
            raise ValueError("Unexpected budget partition totals")
    return budgets
