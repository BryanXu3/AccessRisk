"""Recreate each held-out score once, then compare two allocation rules on it."""

import argparse
import json
from concurrent.futures import ProcessPoolExecutor
from fractions import Fraction
from hashlib import sha256
from pathlib import Path

import numpy as np
from threadpoolctl import threadpool_limits

from research.review_transfer import study
from research.review_transfer.pooling.queue_policy import compare

HERE = Path(__file__).resolve().parent
PLAN = "412429e15fe1692fc112edd977e28fc16d42b71d95e8269440c3648eb432447d"
PRIMARY = "171b2b744e43864a13ab68df78d194bb3a6cfc18833f06118c63c7384e5d5c08"
LEDGER = "d0585836d30af25441be267b95ed0f9a2e6355ec175973040b4a1a54215e0048"
FLOOR = "e882f6bce6b465695bd50aebe13314f6f896eb4c260be2e515f75e8fc77ce1dd"
ORIGINAL = (1213, 1214, 1215, 1216, 1217)
ADDITIONAL = (43101, 43102, 43103, 43104, 43105)
METHODS = ("random", "joint", "encoded", "aligned")
BUDGETS = ("5", "10", "20")


def check_files():
    for path, digest in (
        (HERE / "PLAN.md", PLAN),
        (HERE.parent / "results.json", PRIMARY),
        (HERE.parent / "cells.jsonl", LEDGER),
        (HERE.parent / "support_floor.json", FLOOR),
    ):
        if sha256(path.read_bytes()).hexdigest() != digest:
            raise ValueError(f"Changed {path.name}")


def check_predictions(pairs, budgets, audit):
    """Check sorted queues independently via the original NumPy partition method."""
    scores = np.concatenate([values for values, _ in pairs])
    labels = np.concatenate([y for _, y in pairs])
    sizes = [len(y) for _, y in pairs]
    groups = np.repeat(np.arange(len(sizes)), sizes)
    for p in BUDGETS:
        quotas = study.base.allocate(sizes, int(p))
        for c, (values, y) in enumerate(pairs):
            if study.hits(values, y, quotas[c]) != audit[c, int(p)]:
                raise ValueError("Partition and sorting disagree on a cell")
        slots = sum(quotas)
        hits = study.base.count_hits(scores, labels, slots)
        cutoff = np.partition(scores, -slots)[-slots]
        above, tied = scores > cutoff, scores == cutoff
        chance = Fraction(slots - int(above.sum()), int(tied.sum()))
        certain = np.bincount(groups[above], minlength=len(sizes)).tolist()
        draw = np.bincount(groups[tied], minlength=len(sizes)).tolist()
        seats = [n + chance * t for n, t in zip(certain, draw, strict=True)]
        rates = [s / n for s, n in zip(seats, sizes, strict=True)]
        moved = sum(abs(s - q) for s, q in zip(seats, quotas, strict=True)) / 2
        expected = {
            "hits": float(round(hits.expected, 6)),
            "low": hits.low,
            "high": hits.high,
            "min_cell_rate": float(round(min(rates), 6)),
            "max_cell_rate": float(round(max(rates), 6)),
            "slot_shift": float(round(moved, 6)),
        }
        if expected != budgets[p]["pooled"] or budgets[p]["slots"] != slots:
            raise ValueError("Partition and sorting disagree on a pooled queue")


def evaluate(path, seed):
    rows, labels = study.load(path)
    buckets, inner = study.grid(rows, seed), study.grid(rows, seed + 10_000)
    queues = {s: {m: [] for m in METHODS} for s in study.SCENARIOS}
    sizes, targets = [], []
    for c in range(25):
        test, samples = study.samples(buckets, c, [seed, c], study.SCENARIOS)
        y = labels[test]
        sizes.append([len(test), int(y.sum())])
        targets.extend(test.tolist())
        for scenario, train in samples.items():
            scores, _ = study.rank(
                [rows[i] for i in train],
                labels[train],
                [rows[i] for i in test],
                tuple(axis[train] for axis in inner),
                seed,
                c,
                scenario,
            )
            for m, values in scores.items():
                queues[scenario][m].append((values, y))
    if sorted(targets) != list(range(len(rows))):
        raise ValueError("Test cells do not partition the data")

    frozen = [json.loads(c) for c in (HERE.parent / "cells.jsonl").read_bytes().splitlines()]
    original = [c for c in frozen if c["seed"] == seed]
    if seed in ORIGINAL and sizes != [[c["rows"], c["denied"]] for c in original]:
        raise ValueError("Original cell counts differ")
    result = {}
    for scenario, methods in queues.items():
        result[scenario] = {}
        for m, pairs in methods.items():
            records = (
                (c, score, int(label))
                for c, (scores, y) in enumerate(pairs)
                for score, label in zip(scores, y, strict=True)
            )
            audit = {}
            result[scenario][m] = compare(records, audit=audit)["budgets"]
            check_predictions(pairs, result[scenario][m], audit)
            for c, expected in enumerate(original):
                actual = [audit[c, int(p)] for p in BUDGETS]
                if actual != expected["splits"][scenario]["hits"][m]:
                    raise ValueError(f"Original ranking differs for {seed}, {c}, {scenario}, {m}")
    return sizes, result


def run(path, seed):
    with threadpool_limits(limits=1):
        sizes, result = evaluate(path, seed)
    gaps = [
        round(
            result[s]["encoded"]["10"]["pooled"]["hits"]
            - result[s]["joint"]["10"]["pooled"]["hits"],
            3,
        )
        for s in ("matched", "both")
    ]
    print(f"Seed {seed}, pooled 10% boosted minus LR (matched, both): {gaps}", flush=True)
    return sizes, result


def summarize(runs):
    splits = {}
    for scenario in study.SCENARIOS:
        splits[scenario] = {"budgets": {}}
        for p in BUDGETS:
            methods = {}
            for method in METHODS:
                parts = [run[scenario][method][p] for _, run in runs]
                methods[method] = {
                    policy: {key: [v[policy][key] for v in parts] for key in parts[0][policy]}
                    for policy in ("cell", "pooled")
                }
            splits[scenario]["budgets"][p] = {
                "slots": study.base.ROWS * int(p) // 100,
                "methods": methods,
            }
    return {
        "schema": "review-pooling/v1",
        "plan_sha256": PLAN,
        "primary_sha256": PRIMARY,
        "rows": study.base.ROWS,
        "denied": study.base.DENIED,
        "original_seeds": list(ORIGINAL),
        "additional_seeds": list(ADDITIONAL),
        "cell_counts": [sizes for sizes, _ in runs],
        "splits": splits,
    }


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--input", type=Path, required=True)
    parser.add_argument("--workers", type=int, default=1, choices=range(1, 5))
    mode = parser.add_mutually_exclusive_group(required=True)
    mode.add_argument("--check", action="store_true")
    mode.add_argument("--write", action="store_true")
    args = parser.parse_args()
    check_files()
    study.load(args.input)
    seeds = ORIGINAL + ADDITIONAL
    with ProcessPoolExecutor(args.workers) as pool:
        runs = list(pool.map(run, [args.input] * len(seeds), seeds))
    report = json.dumps(summarize(runs), separators=(",", ":"), allow_nan=False) + "\n"
    out = HERE / "results.json"
    if args.write:
        out.write_text(report, encoding="ascii")
    elif out.read_bytes() != report.encode("ascii"):
        parser.error("Pooling report differs from recomputation")
    print("Compared identical held-out predictions and checked all 6,000 frozen cell results.")


if __name__ == "__main__":
    main()
