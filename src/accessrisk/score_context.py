"""Reproduce the frozen queue scores and measure independent feature-group sensitivity."""

import argparse
import hashlib
import json
import math
from importlib.metadata import version
from pathlib import Path
from tempfile import NamedTemporaryFile

import duckdb

from .device import DEVICE_COUNTS
from .device_review import ARM
from .ranking import COUNTS

VERSION = "score-context-v1"
TOP_K = 20
TOLERANCE = 1e-12
GROUPS = {
    "logon": COUNTS[:2],
    "file": COUNTS[2:],
    "connect": DEVICE_COUNTS,
}
FEATURES = (*COUNTS, *DEVICE_COUNTS)
CONTEXT_PATH = Path("runs/score-context-v1/context.json")


def _digest(path: Path) -> str:
    with path.open("rb") as source:
        return hashlib.file_digest(source, "sha256").hexdigest()


def _source_hashes(scores: Path, user_days: Path) -> dict:
    return {"scores": _digest(scores), "user_days": _digest(user_days)}


def _valid_pair(pair: dict, columns: tuple[str, str]) -> bool:
    if not isinstance(pair, dict) or set(pair) != set(columns):
        return False
    count, hosts = (pair[column] for column in columns)
    return type(count) is int and type(hosts) is int and 0 <= hosts <= count


def _valid_score(value: object) -> bool:
    return type(value) in (int, float) and 0 < value <= 1


def generate(scores: Path, user_days: Path) -> dict:
    import numpy as np
    from sklearn.ensemble import IsolationForest

    from .device_ablation import FIT_END, SEED
    from .evaluation import queue_order

    hashes = _source_hashes(scores, user_days)
    columns = ", ".join(FEATURES)
    with duckdb.connect() as db:
        candidates = db.execute(
            f"SELECT day, account, {columns} FROM read_parquet(?) ORDER BY day, account",
            [str(user_days)],
        ).df()
        frozen = db.execute(
            "SELECT day, account, score FROM read_parquet(?) WHERE arm = ?", [str(scores), ARM]
        ).df()

    fit = candidates.loc[candidates["day"] <= FIT_END, list(FEATURES)]
    ordered = queue_order(frozen, "score").groupby("day", sort=False).head(TOP_K)
    selected = ordered.merge(candidates, on=["day", "account"], validate="one_to_one", how="left")
    current = selected.loc[:, FEATURES]
    for frame in (fit, current):
        counts = frame.to_numpy(dtype=float)
        if frame.empty or not np.isfinite(counts).all() or (counts < 0).any() or (counts % 1).any():
            raise ValueError("Expected nonempty, finite, nonnegative integer feature counts")

    # Same ordered fitting rows, log transform, and hyperparameters as device_ablation.fit_and_score.
    model = IsolationForest(
        n_estimators=128, max_samples=min(512, len(fit)), random_state=SEED, n_jobs=2
    )
    model.fit(np.log1p(fit.astype(float)))
    base = -model.score_samples(np.log1p(current.astype(float)))
    error = np.abs(base - selected["score"].to_numpy())
    if not np.isfinite(error).all() or error.max() > TOLERANCE:
        raise ValueError(
            f"Frozen top-{TOP_K} score mismatch (maximum absolute error: {error.max()})"
        )

    references = {}
    sensitivities = {}
    for group, pair in GROUPS.items():
        # Use an observed joint mode. Tie-break by the lower count, followed by lower host count.
        frequencies = fit.value_counts(subset=list(pair), sort=False).sort_index()
        reference = dict(zip(pair, map(int, frequencies.idxmax()), strict=True))
        if not _valid_pair(reference, pair):
            raise ValueError(f"Invalid fitted reference pair for {group}")
        references[group] = reference
        replacement = current.assign(**reference)
        sensitivities[group] = -model.score_samples(np.log1p(replacement.astype(float)))

    days = {}
    for index, row in enumerate(selected.to_dict("records")):
        day = row["day"].date().isoformat()
        days.setdefault(day, []).append(
            {
                "account": row["account"],
                "score": row["score"],
                "signals": {feature: int(row[feature]) for feature in FEATURES},
                "replacement_scores": {
                    group: float(values[index]) for group, values in sensitivities.items()
                },
            }
        )
    if hashes != _source_hashes(scores, user_days):
        raise ValueError("Source artifacts changed while generating score context")
    return {
        "version": VERSION,
        "arm": ARM,
        "limit": TOP_K,
        "input_sha256": hashes,
        "scikit_learn": version("scikit-learn"),
        "fit_end": FIT_END.date().isoformat(),
        "fit_candidates": len(fit),
        "references": references,
        "verified_cases": len(selected),
        "max_abs_score_error": float(error.max()),
        "days": days,
    }


def read_day_context(
    artifact: Path, scores: Path, user_days: Path, day: str, cases: list[dict]
) -> dict[str, dict]:
    """Return context only if this snapshot and every case on the requested day match."""
    try:
        report = json.loads(artifact.read_text(encoding="utf-8"))
        if (
            report["version"] != VERSION
            or report["arm"] != ARM
            or report["limit"] != TOP_K
            or report["input_sha256"] != _source_hashes(scores, user_days)
            or type(report["fit_candidates"]) is not int
            or report["fit_candidates"] < 1
            or type(report["max_abs_score_error"]) not in (int, float)
            or not 0 <= report["max_abs_score_error"] <= TOLERANCE
        ):
            return {}
        cached = report["days"][day]
        references = report["references"]
        if (
            not isinstance(cached, list)
            or len(cached) != len(cases)
            or not all(
                _valid_pair(references[group], group_columns)
                for group, group_columns in GROUPS.items()
            )
        ):
            return {}

        context = {}
        for row, case in zip(cached, cases, strict=True):
            if (
                row["account"] != case["account"]
                or not _valid_score(row["score"])
                or row["score"] != case["score"]
                or row["signals"] != case["signals"]
            ):
                return {}
            sensitivity = []
            for group in GROUPS:
                score = row["replacement_scores"][group]
                if not _valid_score(score):
                    return {}
                same_pair = all(
                    case["signals"][feature] == value
                    for feature, value in references[group].items()
                )
                if same_pair and not math.isclose(
                    score, row["score"], rel_tol=0, abs_tol=TOLERANCE
                ):
                    return {}
                sensitivity.append({"group": group, "reference": references[group], "score": score})
            context[case["account"]] = {
                "fit_candidates": report["fit_candidates"],
                "sensitivity": sensitivity,
            }
        return context
    except (KeyError, TypeError, OSError, ValueError):
        return {}


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "--scores", type=Path, default=Path("runs/device-ablation-v2/test_scores.parquet")
    )
    parser.add_argument(
        "--user-days", type=Path, default=Path("data/staged_device/user_day.parquet")
    )
    parser.add_argument("--out", type=Path, default=CONTEXT_PATH)
    args = parser.parse_args()
    report = generate(args.scores, args.user_days)
    args.out.parent.mkdir(parents=True, exist_ok=True)
    with NamedTemporaryFile(
        dir=args.out.parent, mode="w", encoding="utf-8", delete=False
    ) as output:
        pending = Path(output.name)
        try:
            json.dump(report, output, separators=(",", ":"), allow_nan=False)
            output.write("\n")
            output.close()
            pending.replace(args.out)
        finally:
            pending.unlink(missing_ok=True)
    print(f"Saved {report['verified_cases']} verified score contexts to {args.out}")


if __name__ == "__main__":
    main()
