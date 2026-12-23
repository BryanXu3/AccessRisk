"""Rebuild the tables from aggregate cells and check published controls, without ML packages."""

import json
from fractions import Fraction
from hashlib import sha256
from pathlib import Path

HERE = Path(__file__).resolve().parent
OLD = HERE.parent / "review_transfer"
LEDGER_SHA = "d0585836d30af25441be267b95ed0f9a2e6355ec175973040b4a1a54215e0048"
POOLED_SHA = "58567b64474f66136eb20d95757f8f47a0f931bd72d6a0b20fa2fe10cc42620c"
SEEDS = list(range(1213, 1218)) + list(range(43101, 43106))
N, D = 32769, 1897
PERCENT = (5, 10, 20)
SCENARIOS = ("matched", "both")
ORIGINAL = ("random", "joint", "encoded")
METHODS = (
    *ORIGINAL,
    "stats_lr",
    "context_joint",
    "context_lr",
    "context_boost",
    "masked_lr",
    "masked_boost",
)
PAIRS = {
    "original": ("encoded", "joint"),
    "representation": ("stats_lr", "joint"),
    "learner": ("encoded", "stats_lr"),
    "context_representation": ("context_lr", "context_joint"),
    "context_learner": ("context_boost", "context_lr"),
}


def check(ok, message):
    if not ok:
        raise ValueError(message)


def decimal(value):
    return float(round(value, 6))


def reference():
    ledger = (OLD / "cells.jsonl").read_bytes()
    pooled = (OLD / "pooling/results.json").read_bytes()
    check(sha256(ledger).hexdigest() == LEDGER_SHA, "Prior ledger changed")
    check(sha256(pooled).hexdigest() == POOLED_SHA, "Ten-seed reference changed")
    return [json.loads(c) for c in ledger.splitlines()], json.loads(pooled)


def quotas(run, p):
    expected = [Fraction(c["rows"] * p, 100) for c in run]
    base = list(map(int, expected))
    extra = N * p // 100 - sum(base)
    for i in sorted(range(25), key=lambda k: base[k] - expected[k])[:extra]:
        base[i] += 1
    return base


def check_split(cell, scenario, frozen):
    n, d = cell["rows"], cell["denied"]
    split = cell["splits"][scenario]
    check(set(split) == {"train_empty", "test_empty", "hits"}, "Unexpected split fields")
    for name, limit in (("train_empty", cell["train"]), ("test_empty", n)):
        check(type(split[name]) is int and 0 <= split[name] <= limit, "Bad empty count")
    methods = split["hits"]
    check(set(methods) == set(METHODS), "Incomplete method grid")
    if frozen:
        for name in ORIGINAL:
            check(methods[name] == frozen["splits"][scenario]["hits"][name], "Old cell differs")
    if scenario == "both":
        check(split["test_empty"] == n, "Blocked key has history")
        check(methods["masked_lr"] == methods["stats_lr"], "Mask changed double-exclusion LR")
        check(methods["masked_boost"] == methods["encoded"], "Mask changed double-exclusion trees")
    for method, values in methods.items():
        last, previous = Fraction(0), 0
        for q, (num, den, low, high) in zip(cell["slots"], values, strict=True):
            check(all(type(x) is int for x in (num, den, low, high)) and den > 0, "Bad hit record")
            value = Fraction(num, den)
            floor, ceiling = max(0, q + d - n), min(q, d)
            check(value.denominator == den, "Noncanonical fraction")
            check(floor <= low <= value <= high <= ceiling, "Impossible tie bounds")
            check(0 <= value - last <= q - previous, "Queues are not nested")
            if method == "random":
                check(value * n == q * d and (low, high) == (floor, ceiling), "Bad lottery")
            last, previous = value, q


def check_run(run, i, ledger, prior):
    check([[c["rows"], c["denied"]] for c in run] == prior["cell_counts"][i], "Changed test grid")
    check(sum(c["rows"] for c in run) == N and sum(c["denied"] for c in run) == D, "Bad totals")
    check(sum(c["train"] for c in run) == 16 * N, "Wrong training occurrences")
    seats = [quotas(run, p) for p in PERCENT]
    for k, cell in enumerate(run):
        check(
            set(cell) == {"seed", "cell", "rows", "denied", "train", "slots", "splits"},
            "Unexpected aggregate fields",
        )
        check((cell["seed"], cell["cell"]) == (SEEDS[i], k), "Wrong seed or cell")
        check(set(cell["splits"]) == set(SCENARIOS), "Wrong scenarios")
        expected = sum(c["rows"] for j, c in enumerate(run) if k // 5 != j // 5 and k % 5 != j % 5)
        check(cell["train"] == expected, "Wrong training size")
        check(cell["slots"] == [p[k] for p in seats], "Wrong quota")
        frozen = ledger[i * 25 + k] if i < 5 else None
        if frozen:
            check(all(cell[f] == frozen[f] for f in cell if f != "splits"), "Old split differs")
        for scenario in SCENARIOS:
            check_split(cell, scenario, frozen)


def summarize(cells):
    ledger, prior = reference()
    check(len(cells) == 250, "Need all 250 test cells")
    runs = [cells[k : k + 25] for k in range(0, len(cells), 25)]
    for i, run in enumerate(runs):
        check_run(run, i, ledger, prior)
    splits, exact = {}, {}
    for s in SCENARIOS:
        budgets = {}
        for b, p in enumerate(PERCENT):
            methods = {}
            for name in METHODS:
                series = [[c["splits"][s]["hits"][name][b] for c in run] for run in runs]
                hits = [sum(Fraction(*x[:2]) for x in values) for values in series]
                exact[s, p, name] = hits
                result = {
                    "hits": list(map(decimal, hits)),
                    "low": [sum(x[2] for x in values) for values in series],
                    "high": [sum(x[3] for x in values) for values in series],
                }
                if name in ORIGINAL:
                    old = prior["splits"][s]["budgets"][str(p)]["methods"][name]["cell"]
                    check(result == old, "Original ten-seed hit series or bounds differ")
                methods[name] = result
            budgets[str(p)] = {"slots": N * p // 100, "methods": methods}
        splits[s] = {
            "train_empty": [sum(c["splits"][s]["train_empty"] for c in run) for run in runs],
            "test_empty": [sum(c["splits"][s]["test_empty"] for c in run) for run in runs],
            "budgets": budgets,
        }
    contrasts = {}
    for p in PERCENT:
        comparisons = {}
        for name, (a, b) in PAIRS.items():
            deltas = {
                s: [x - y for x, y in zip(exact[s, p, a], exact[s, p, b], strict=True)]
                for s in SCENARIOS
            }
            comparisons[name] = {
                "difference": [a, b],
                "matched": list(map(decimal, deltas["matched"])),
                "both": list(map(decimal, deltas["both"])),
                "reversal": [
                    x > 0 > y for x, y in zip(deltas["matched"], deltas["both"], strict=True)
                ],
            }
        contrasts[str(p)] = comparisons
    source = "".join(json.dumps(c, separators=(",", ":")) + "\n" for c in cells)
    return {
        "schema": "representation-check/v1",
        "plan_sha256": sha256((HERE / "PLAN.md").read_bytes()).hexdigest(),
        "cells_sha256": sha256(source.encode("ascii")).hexdigest(),
        "reference_ledger_sha256": LEDGER_SHA,
        "reference_series_sha256": POOLED_SHA,
        "rows": N,
        "denied": D,
        "original_seeds": SEEDS[:5],
        "additional_seeds": SEEDS[5:],
        "train_occurrences": 16 * N,
        "splits": splits,
        "contrasts": contrasts,
    }


def verify():
    source = (HERE / "cells.jsonl").read_bytes()
    saved = json.loads((HERE / "results.json").read_bytes())
    check(sha256(source).hexdigest() == saved["cells_sha256"], "Ledger digest differs")
    check(summarize([json.loads(c) for c in source.splitlines()]) == saved, "Report differs")
    print("Verified 13,500 cell estimates, 2,250 frozen controls and 180 reference totals.")
    for p, panel in saved["contrasts"].items():
        for name, comparison in panel.items():
            flags = comparison["reversal"]
            print(f"{p:>2}% {name:24} reversals by panel {sum(flags[:5])}/5 and {sum(flags[5:])}/5")


if __name__ == "__main__":
    verify()
