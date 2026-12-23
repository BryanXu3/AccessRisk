"""Replay fixed model and feature changes on the same historical request cells."""

import argparse
import json
import warnings
from concurrent.futures import ProcessPoolExecutor
from hashlib import sha256
from operator import itemgetter
from pathlib import Path

import numpy as np
from sklearn.exceptions import ConvergenceWarning
from sklearn.linear_model import LogisticRegression
from sklearn.preprocessing import OneHotEncoder, StandardScaler
from threadpoolctl import threadpool_limits

from research.review_transfer import study
from research.review_transfer.pooling import queue_policy

HERE = Path(__file__).resolve().parent
PLAN = "f1983529522a15cf8b94349e120247ef360806b9d7019aa103cb9d653fac7f65"
OLD_STUDY = "70a52c4650fdf9217ba7b2e215351e74fd37585c05b732f00637e6ef94904e6e"
SEEDS = (1213, 1214, 1215, 1216, 1217, 43101, 43102, 43103, 43104, 43105)
SCENARIOS = ("matched", "both")
# Each key contributes a count and a smoothed departure. See the pinned study.KEYS.
ENTITY_KEYS = (0, 1, 11, 12, 13, 14)
ENTITY = [2 * k + offset for k in ENTITY_KEYS for offset in (0, 1)]
CONTEXT = [i for i in range(32) if i not in ENTITY]


def logistic(x, y, query):
    model = LogisticRegression(
        solver="liblinear",
        C=1.0,
        fit_intercept=True,
        class_weight=None,
        max_iter=1000,
        tol=1e-8,
        random_state=1213,
    )
    with warnings.catch_warnings():
        warnings.simplefilter("error", ConvergenceWarning)
        model.fit(x, y)
    if np.any(model.n_iter_ >= model.max_iter):
        raise RuntimeError("Logistic fit hit the iteration limit")
    return model.predict_proba(query)[:, 1]


def standardized(x, y, query):
    scaler = StandardScaler().fit(x)
    return logistic(scaler.transform(x), y, scaler.transform(query))


def role_categories(train, y, test):
    fields = itemgetter(*study.CONTEXT)
    encoder = OneHotEncoder(handle_unknown="ignore")
    x = encoder.fit_transform(list(map(fields, train)))
    return logistic(x, y, encoder.transform(list(map(fields, test))))


def mask_entities(query):
    masked = query.copy()
    masked[:, ENTITY] = 0
    return masked


def empty_count(x):
    return int(np.count_nonzero(~x[:, ENTITY].any(axis=1)))


def rank(train, y, test, inner, seed, cell, scenario):
    keys = list(study.symbols(train, test))
    # Keep the original encoded training matrix even in the double exclusion.
    x = study.cross_fit(keys, y, inner, seed, cell, "matched")["matched"]
    query = study.features(
        keys, y, np.arange(len(train)), np.arange(len(train), len(train) + len(test)), scenario
    )
    empty = {"train_empty": empty_count(x), "test_empty": empty_count(query)}
    if scenario == "both" and empty["test_empty"] != len(test):
        raise ValueError("Unexpected entity statistics in the double exclusion")
    # Score the ordinary and masked test matrices with exactly the same fitted models.
    combined = np.vstack((query, mask_entities(query)))
    x_role, query_role = x[:, CONTEXT], query[:, CONTEXT]
    stats_lr, masked_lr = np.split(standardized(x, y, combined), 2)
    encoded, masked_boost = np.split(study.boost(x, y, combined), 2)
    scores = {
        "random": np.zeros(len(test)),
        "joint": study.base._joint(train, y, test),
        "stats_lr": stats_lr,
        "encoded": encoded,
        "context_joint": role_categories(train, y, test),
        "context_lr": standardized(x_role, y, query_role),
        "context_boost": study.boost(x_role, y, query_role),
        "masked_lr": masked_lr,
        "masked_boost": masked_boost,
    }
    for key, values in scores.items():
        if values.shape != (len(test),) or not np.all((values >= 0) & (values <= 1)):
            raise ValueError("Invalid scores")
        scores[key] = np.round(values, 6)
    if scenario == "both":
        for original, masked in (("stats_lr", "masked_lr"), ("encoded", "masked_boost")):
            if not np.array_equal(scores[original], scores[masked]):
                raise ValueError("Mask changed a double-exclusion score")
    return scores, empty


def count_hits(values, y, quotas):
    """Check the partition implementation against sorted queues on every test cell."""
    order = [(-float(score), 0, int(label)) for score, label in zip(values, y, strict=True)]
    order.sort(key=queue_policy.SCORE)
    counts = []
    for q in quotas:
        record = study.hits(values, y, q)
        (expected, lo, hi), _ = queue_policy.top(order, q)
        if record != [expected.numerator, expected.denominator, lo, hi]:
            raise ValueError("Sorting and partitioning disagree")
        counts.append(record)
    return counts


def evaluate(path, seed):
    rows, labels = study.load(path)
    outer, inner = study.grid(rows, seed), study.grid(rows, seed + 10_000)
    sizes = np.bincount(5 * outer[0] + outer[1], minlength=25).tolist()
    capacity = [study.base.allocate(sizes, p) for p in study.base.BUDGETS]
    covered = np.zeros(len(rows), dtype=int)
    cells = []
    for c in range(25):
        target, samples = study.samples(outer, c, [seed, c], SCENARIOS)
        covered[target] += 1
        test = [rows[i] for i in target]
        quotas = [q[c] for q in capacity]
        splits = {}
        for scenario, train in samples.items():
            scores, empty = rank(
                [rows[i] for i in train],
                labels[train],
                test,
                tuple(axis[train] for axis in inner),
                seed,
                c,
                scenario,
            )
            splits[scenario] = {
                **empty,
                "hits": {
                    m: count_hits(values, labels[target], quotas) for m, values in scores.items()
                },
            }
        cells.append(
            {
                "seed": seed,
                "cell": c,
                "rows": len(test),
                "denied": int(labels[target].sum()),
                "train": len(samples["both"]),
                "slots": quotas,
                "splits": splits,
            }
        )
    if not np.all(covered == 1):
        raise ValueError("Each request must be scored exactly once")
    return cells


def run(path, seed):
    if sha256((HERE / "PLAN.md").read_bytes()).hexdigest() != PLAN:
        raise ValueError("Diagnostic plan changed")
    if sha256((study.HERE / "study.py").read_bytes()).hexdigest() != OLD_STUDY:
        raise ValueError("Original study implementation changed")
    with threadpool_limits(limits=1):
        result = evaluate(path, seed)
    print(f"Evaluated seed {seed}", flush=True)
    return result


def main():
    from research.representation_check.verify import summarize

    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--input", type=Path, required=True, help="local OpenML 4135 v1 ARFF")
    parser.add_argument("--workers", type=int, default=1, choices=range(1, 5))
    mode = parser.add_mutually_exclusive_group(required=True)
    mode.add_argument("--write", action="store_true")
    mode.add_argument("--check", action="store_true")
    args = parser.parse_args()
    study.load(args.input)
    with ProcessPoolExecutor(args.workers) as pool:
        runs = pool.map(run, [args.input] * len(SEEDS), SEEDS)
        cells = [cell for group in runs for cell in group]
    summary = summarize(cells)
    files = {
        "cells.jsonl": "".join(json.dumps(c, separators=(",", ":")) + "\n" for c in cells),
        "results.json": json.dumps(summary, indent=2, allow_nan=False) + "\n",
    }
    for name, contents in files.items():
        if args.write:
            (HERE / name).write_text(contents, encoding="ascii")
        elif (HERE / name).read_bytes() != contents.encode("ascii"):
            parser.error(f"{name} differs from recomputation")
    print("Compared all variants and verified the frozen reference queues.")


if __name__ == "__main__":
    main()
