"""Explore a minimum share for requests without department and role history."""

import argparse
import json
from collections import Counter
from fractions import Fraction
from hashlib import sha256
from math import comb
from pathlib import Path

import numpy as np
from threadpoolctl import threadpool_limits

from research.review_transfer import study, verify

HERE = Path(__file__).resolve().parent
PRIMARY_SHA = "171b2b744e43864a13ab68df78d194bb3a6cfc18833f06118c63c7384e5d5c08"
PLAN_SHA = "8c59033c99e7321d679b969cb96adfea079e789c5aae0dd1ab6a146e4cc69f77"
METRICS = ("unseen_slots", "unseen_hits", "total_hits")


def floor_size(n, unseen, slots):
    return (unseen * slots + n - 1) // n


def hit_curve(scores, labels):
    """Expected hits for any group quota, by sorted prefixes and tied score blocks."""
    order = np.argsort(-scores)
    points = -scores[order]
    prefix = np.concatenate(([0], np.cumsum(labels[order]))).tolist()

    def at(k):
        if not 0 <= k <= len(points):
            raise ValueError("Impossible group quota")
        if k == 0:
            return Fraction(0)
        value = points[k - 1]
        a, b = int(points.searchsorted(value)), int(points.searchsorted(value, side="right"))
        return prefix[a] + Fraction((k - a) * (prefix[b] - prefix[a]), b - a)

    return at


def evaluate(scores, labels, unseen, slots):
    """Average unconstrained and constrained group counts over all boundary tie orders."""
    n = len(scores)
    if not 0 < slots <= n or len(labels) != n or len(unseen) != n:
        raise ValueError("Invalid quota or group dimensions")
    limit = floor_size(n, int(unseen.sum()), slots)
    cutoff = np.partition(scores, -slots)[-slots]
    above, tied = scores > cutoff, scores == cutoff
    fixed, remaining = int((above & unseen).sum()), slots - int(above.sum())
    a, b = int((tied & unseen).sum()), int((tied & ~unseen).sum())
    ways = comb(a + b, remaining)
    no_history = hit_curve(scores[unseen], labels[unseen])
    history = hit_curve(scores[~unseen], labels[~unseen])
    counts = {"before": Counter(), "after": Counter()}
    for j in range(max(0, remaining - b), min(a, remaining) + 1):
        weight = Fraction(comb(a, j) * comb(b, remaining - j), ways)
        k = fixed + j
        for policy, seats in (("before", k), ("after", max(k, limit))):
            found = no_history(seats)
            counts[policy]["unseen_slots"] += weight * seats
            counts[policy]["unseen_hits"] += weight * found
            counts[policy]["total_hits"] += weight * (found + history(slots - seats))
    return counts


def summarize(path):
    verify.verify()
    for name, checksum in (("results.json", PRIMARY_SHA), ("FLOOR_PLAN.md", PLAN_SHA)):
        verify.require(
            sha256((HERE / name).read_bytes()).hexdigest() == checksum, f"Changed {name}"
        )
    cells = [json.loads(c) for c in (HERE / "cells.jsonl").read_bytes().splitlines()]
    rows, labels = study.load(path)
    quotas = {
        str(p): {
            "slots": len(rows) * p // 100,
            "minimum": [],
            "methods": {
                m: {s: {k: [] for k in METRICS} for s in ("before", "after")}
                for m in verify.METHODS
            },
        }
        for p in verify.BUDGETS
    }
    groups = {"rows": [], "denied": []}
    for index, seed in enumerate(verify.SEEDS):
        buckets, inner = study.grid(rows, seed), study.grid(rows, seed + 10_000)
        totals = Counter()
        for c in range(25):
            cell = cells[index * 25 + c]
            original = cell["splits"]["both"]
            test, training = study.samples(buckets, c, [seed, c], ("both",))
            train = training["both"]
            scores, masks = study.rank(
                [rows[i] for i in train],
                labels[train],
                [rows[i] for i in test],
                tuple(axis[train] for axis in inner),
                seed,
                c,
                "both",
            )
            y, unseen = labels[test], ~masks["peer"]
            size = int(unseen.sum())
            verify.require(size == cell["rows"] - original["seen"]["peer"], "Peer mismatch")
            totals["rows"] += size
            totals["denied"] += int(y[unseen].sum())
            for b, (percent, q) in enumerate(zip(quotas, cell["slots"], strict=True)):
                totals[percent] += floor_size(len(test), size, q)
                for method, values in scores.items():
                    result = evaluate(values, y, unseen, q)
                    expected = verify.fraction(original["hits"][method][b][:2])
                    verify.require(
                        result["before"]["total_hits"] == expected, "Original hits differ"
                    )
                    if index == 0 and percent == "10":
                        previous = original["support"]["unseen"]["methods"][method]
                        for key, value in zip(METRICS[:2], previous, strict=True):
                            verify.require(
                                result["before"][key] == verify.fraction(value),
                                "Original peer breakdown differs",
                            )
                    for policy, counts in result.items():
                        for key, value in counts.items():
                            totals[percent, method, policy, key] += value
        for key, series in groups.items():
            series.append(totals[key])
        for percent, item in quotas.items():
            item["minimum"].append(totals[percent])
            for method, policies in item["methods"].items():
                for policy, metrics in policies.items():
                    for key, series in metrics.items():
                        series.append(verify.decimal(totals[percent, method, policy, key]))
    return {
        "schema": "support-floor/v1",
        "primary_sha256": PRIMARY_SHA,
        "plan_sha256": PLAN_SHA,
        "seeds": verify.SEEDS,
        "unseen": groups,
        "budgets": quotas,
    }


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--input", type=Path, required=True, help="local ARFF file")
    mode = parser.add_mutually_exclusive_group(required=True)
    mode.add_argument("--check", action="store_true")
    mode.add_argument("--write", action="store_true")
    args = parser.parse_args()
    with threadpool_limits(limits=1):
        contents = json.dumps(summarize(args.input), indent=2, allow_nan=False) + "\n"
    path = HERE / "support_floor.json"
    if args.write:
        path.write_text(contents, encoding="ascii")
    elif path.read_bytes() != contents.encode("ascii"):
        parser.error("Support floor differs from recomputation")
    print("Evaluated the support floor against 1,500 original cell estimates.")


if __name__ == "__main__":
    main()
