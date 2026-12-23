"""Score the crossed holdouts on the original, locally supplied OpenML 4135 ARFF."""

import argparse
import json
import warnings
from concurrent.futures import ProcessPoolExecutor
from fractions import Fraction
from hashlib import sha256
from operator import itemgetter
from pathlib import Path

import numpy as np
from sklearn.ensemble import HistGradientBoostingClassifier
from threadpoolctl import threadpool_limits

from accessrisk import approval_queue as base

HERE = Path(__file__).resolve().parent
PLAN_SHA = "926d56b4ad14959b546100972ed352fca7c96977633cb9db28c5bef97abd33c9"
SCENARIOS = ("matched", "manager", "resource", "both")
# Indices in the dense ARFF. The title column duplicates role code.
MANAGER, RESOURCE, FIRST, SECOND, DEPT, DESC, FAMILY, ROLE = 1, 0, 2, 3, 4, 6, 7, 8
CONTEXT = (FIRST, SECOND, DEPT, DESC, FAMILY, ROLE)
KEYS = (
    *[itemgetter(i) for i in (MANAGER, RESOURCE, *CONTEXT)],
    itemgetter(DEPT, ROLE),
    itemgetter(SECOND, ROLE),
    itemgetter(SECOND, DEPT),
    itemgetter(MANAGER, DEPT),
    itemgetter(MANAGER, ROLE),
    itemgetter(RESOURCE, DEPT),
    itemgetter(RESOURCE, ROLE),
    itemgetter(*CONTEXT),
)
SUPPORT = {"manager": 0, "resource": 1, "peer": 8, "profile": 15}


def load(path):
    original = HERE.parents[1] / "project-docs" / "APPROVAL_PROTOCOL.md"
    for source, digest in ((original, base.PROTOCOL_SHA256), (HERE / "PROTOCOL.md", PLAN_SHA)):
        if sha256(source.read_bytes()).hexdigest() != digest:
            raise ValueError(f"Changed protocol {source.name}")
    raw = path.read_bytes()
    if sha256(raw).hexdigest() != base.ARFF_SHA256:
        raise ValueError("Expected the original OpenML 4135 v1 ARFF (SHA-256 mismatch)")
    return base._parse_arff(raw)


def grid(rows, seed):
    return tuple(base.assign_folds(rows, axis, seed) for axis in ("manager", "resource"))


def samples(buckets, cell, entropy, scenarios):
    """One common target cell, one shared random order, exactly matched fit sizes."""
    managers, resources = buckets
    i, j = divmod(cell, 5)
    other_m, other_r = managers != i, resources != j
    allowed = {
        "matched": other_m | other_r,
        "manager": other_m,
        "resource": other_r,
        "both": other_m & other_r,
    }
    test = np.flatnonzero(~allowed["matched"])
    size = int(allowed["both"].sum())
    if not size or not len(test):
        raise ValueError("Empty training sample or test cell")
    order = np.random.Generator(np.random.PCG64(entropy)).permutation(len(managers))
    train = {}
    for scenario in scenarios:
        eligible = allowed[scenario]
        ids = np.sort(order[eligible[order]][:size])
        if len(ids) != size or not allowed["matched"][ids].all():
            raise ValueError("Invalid training sample")
        train[scenario] = ids
    return test, train


def symbols(train, test):
    """Encode equality only. Each vocabulary is scoped to the outer training rows."""
    for key in KEYS:
        codes = {}
        factors = np.empty(len(train) + len(test), dtype=np.intp)
        factors[: len(train)] = np.fromiter(
            (codes.setdefault(k, len(codes)) for k in map(key, train)), dtype=np.intp
        )
        factors[len(train) :] = np.fromiter(
            (codes.get(k, len(codes)) for k in map(key, test)), dtype=np.intp
        )
        yield factors, len(codes) + 1


def features(keys, labels, fit, query, scenario):
    """Only fit contributes counts, non-approvals or the smoothing prior."""
    y = labels[fit].astype(float)
    prior = y.mean()
    out = np.empty((2 * len(keys), len(query)))
    for k, (codes, size) in enumerate(keys):
        known, wanted = codes[fit], codes[query]
        n = np.bincount(known, minlength=size)[wanted]
        d = np.bincount(known, weights=y, minlength=size)[wanted]
        out[2 * k] = n
        out[2 * k + 1] = (d - n * prior) / (n + 20)
    for axis in ("manager", "resource"):
        if scenario in (axis, "both") and out[2 * SUPPORT[axis]].any():
            raise ValueError(f"Overlapping {axis} identities")
    return out.T


def cross_fit(keys, labels, buckets, seed, cell, scenario):
    """Make one training vector per row per method without using its own target."""
    modes = ("matched",) if scenario == "matched" else ("matched", scenario)
    matrices = {s: np.empty((len(labels), 2 * len(keys))) for s in modes}
    covered = np.zeros(len(labels), dtype=int)
    for number in range(25):
        query, train = samples(buckets, number, [seed + 10_000, cell, number], modes)
        covered[query] += 1
        for mode, ids in train.items():
            matrices[mode][query] = features(keys, labels, ids, query, mode)
    if not np.all(covered == 1):
        raise ValueError("Inner cells do not partition training rows")
    return matrices


def boost(x_train, labels, x_test):
    model = HistGradientBoostingClassifier(
        loss="log_loss",
        learning_rate=0.08,
        max_iter=60,
        max_leaf_nodes=15,
        min_samples_leaf=50,
        l2_regularization=1.0,
        max_bins=63,
        early_stopping=False,
        random_state=1213,
    )
    model.fit(x_train, labels)
    return model.predict_proba(x_test)[:, 1]


def rank(train, labels, test, buckets, seed, cell, scenario):
    if set(np.unique(labels)) != {0, 1}:
        raise ValueError("Expected both training classes")
    keys = list(symbols(train, test))
    fit = np.arange(len(train))
    query = np.arange(len(train), len(train) + len(test))
    x_test = features(keys, labels, fit, query, scenario)
    seen = {field: x_test[:, 2 * k] > 0 for field, k in SUPPORT.items()}
    matrices = cross_fit(keys, labels, buckets, seed, cell, scenario)
    scores = {
        "random": np.zeros(len(test)),
        "joint": base._joint(train, labels, test),
        "encoded": boost(matrices["matched"], labels, x_test),
    }
    scores["aligned"] = (
        scores["encoded"] if scenario == "matched" else boost(matrices[scenario], labels, x_test)
    )
    for method, value in scores.items():
        if value.shape != (len(test),) or not np.all((value >= 0) & (value <= 1)):
            raise ValueError("Invalid ranking scores")
        scores[method] = np.round(value, 6)
    return scores, seen


def ratio(q):
    return [q.numerator, q.denominator]


def hits(values, y, slots):
    result = base.count_hits(values, y, slots)
    return [*ratio(result.expected), result.low, result.high]


def within(values, y, slots, mask):
    """Expected seats and hits for a subgroup at the original cell cutoff."""
    cutoff = sorted(values, reverse=True)[slots - 1]
    above, tied = values > cutoff, values == cutoff
    chance = Fraction(slots - int(above.sum()), int(tied.sum()))
    seats = int((above & mask).sum()) + chance * int((tied & mask).sum())
    found = int(y[above & mask].sum()) + chance * int(y[tied & mask].sum())
    return [ratio(seats), ratio(found)]


def evaluate(rows, labels, seed):
    buckets, inner = grid(rows, seed), grid(rows, seed + 10_000)
    sizes = np.bincount(5 * buckets[0] + buckets[1], minlength=25).tolist()
    slots = [base.allocate(sizes, p) for p in base.BUDGETS]
    cells = []
    covered = np.zeros(len(rows), dtype=int)
    for c in range(25):
        target, trains = samples(buckets, c, [seed, c], SCENARIOS)
        covered[target] += 1
        test = [rows[i] for i in target]
        y = labels[target]
        quotas = [q[c] for q in slots]
        splits = {}
        for scenario, ids in trains.items():
            scores, masks = rank(
                [rows[i] for i in ids],
                labels[ids],
                test,
                tuple(axis[ids] for axis in inner),
                seed,
                c,
                scenario,
            )
            splits[scenario] = {
                "seen": {key: int(mask.sum()) for key, mask in masks.items()},
                "hits": {
                    method: [hits(value, y, q) for q in quotas] for method, value in scores.items()
                },
            }
            if scenario == "both" and seed == base.SEEDS[0]:
                splits[scenario]["support"] = {
                    name: {
                        "rows": int(mask.sum()),
                        "denied": int(y[mask].sum()),
                        "methods": {m: within(v, y, quotas[1], mask) for m, v in scores.items()},
                    }
                    for name, mask in (("seen", masks["peer"]), ("unseen", ~masks["peer"]))
                }
        cells.append(
            {
                "seed": seed,
                "cell": c,
                "rows": len(target),
                "denied": int(y.sum()),
                "train": len(trains["both"]),
                "slots": quotas,
                "splits": splits,
            }
        )
    if not np.all(covered == 1):
        raise ValueError("Outer cells do not partition the data")
    return cells


def run(path, seed):
    with threadpool_limits(limits=1), warnings.catch_warnings():
        warnings.simplefilter("error", RuntimeWarning)
        return evaluate(*load(path), seed)


def main():
    from research.review_transfer.verify import summarize

    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--input", type=Path, required=True, help="local ARFF file")
    parser.add_argument("--workers", type=int, default=1, choices=range(1, 5))
    mode = parser.add_mutually_exclusive_group(required=True)
    mode.add_argument("--check", action="store_true", help="recompute and compare both files")
    mode.add_argument("--write", action="store_true", help="replace both aggregate files")
    args = parser.parse_args()
    load(args.input)
    with ProcessPoolExecutor(args.workers) as pool:
        runs = pool.map(run, [args.input] * len(base.SEEDS), base.SEEDS)
        cells = [cell for run_cells in runs for cell in run_cells]
    report = summarize(cells)
    files = {
        "cells.jsonl": "".join(json.dumps(c, separators=(",", ":")) + "\n" for c in cells),
        "results.json": json.dumps(report, indent=2, allow_nan=False) + "\n",
    }
    for filename, contents in files.items():
        if args.write:
            (HERE / filename).write_text(contents, encoding="ascii")
        elif (HERE / filename).read_bytes() != contents.encode("ascii"):
            parser.error(f"{filename} differs from the local recomputation")
    print("Verified 5 seeds, 125 test cells and 500 size-matched training samples.")


if __name__ == "__main__":
    main()
