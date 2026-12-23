"""Audit both queue summaries and print reversal counts without model dependencies."""

import json
from fractions import Fraction
from hashlib import sha256
from math import isfinite
from pathlib import Path

HERE = Path(__file__).resolve().parent
N, D = 32_769, 1_897
SPLITS = ("matched", "manager", "resource", "both")
METHODS = ("random", "joint", "encoded", "aligned")
PERCENTAGES = ("5", "10", "20")
SEEDS = list(range(1213, 1218)) + list(range(43101, 43106))


def check(value, message):
    if not value:
        raise ValueError(message)


def decimal(x):
    return float(round(x, 6))


def lottery(counts, percent):
    """Use rational shares and analytic all-tied expectations as an independent control."""
    q = N * percent // 100
    shares = [Fraction(n * percent, 100) for n, _ in counts]
    seats = list(map(int, shares))
    for c in sorted(range(25), key=lambda i: seats[i] - shares[i])[: q - sum(seats)]:
        seats[c] += 1
    pairs = list(zip(seats, counts, strict=True))
    rate = Fraction(q, N)
    return {
        "cell": {
            "hits": decimal(sum(Fraction(k * d, n) for k, (n, d) in pairs)),
            "low": sum(max(0, k + d - n) for k, (n, d) in pairs),
            "high": sum(min(k, d) for k, (_, d) in pairs),
        },
        "pooled": {
            "hits": decimal(rate * D),
            "low": max(0, q + D - N),
            "high": min(q, D),
            "min_cell_rate": decimal(rate),
            "max_cell_rate": decimal(rate),
            "slot_shift": decimal(sum(abs(k - n * rate) for k, (n, _) in pairs) / 2),
        },
    }


def verify(data):
    baseline = (HERE.parent / "results.json").read_bytes()
    check(sha256(baseline).hexdigest() == data["primary_sha256"], "Changed primary report")
    check(
        sha256((HERE / "PLAN.md").read_bytes()).hexdigest() == data["plan_sha256"], "Plan differs"
    )
    primary = json.loads(baseline)
    ledger = (HERE.parent / "cells.jsonl").read_bytes()
    check(sha256(ledger).hexdigest() == primary["cells_sha256"], "Changed cell ledger")
    cells = [json.loads(line) for line in ledger.splitlines()]
    check(data["schema"] == "review-pooling/v1", "Wrong schema")
    check((data["rows"], data["denied"]) == (N, D), "Wrong denominators")
    check(
        data["original_seeds"] == SEEDS[:5] and data["additional_seeds"] == SEEDS[5:],
        "Seeds differ",
    )
    check(set(data["splits"]) == set(SPLITS), "Missing training conditions")
    for i, (seed, counts) in enumerate(zip(SEEDS, data["cell_counts"], strict=True)):
        check(len(counts) == 25 and all(0 <= d <= n and n for n, d in counts), "Wrong cells")
        check([sum(col) for col in zip(*counts, strict=True)] == [N, D], "Wrong cell totals")
        original = [c for c in cells if c["seed"] == seed]
        if i < 5:
            check(counts == [[c["rows"], c["denied"]] for c in original], "Changed test groups")
        for b, p in enumerate(PERCENTAGES):
            random = lottery(counts, int(p))
            slots = N * int(p) // 100
            for scenario, split in data["splits"].items():
                check(set(split["budgets"]) == set(PERCENTAGES), "Missing budgets")
                table = split["budgets"][p]
                old = primary["splits"][scenario]["budgets"][p]["methods"]
                check(table["slots"] == slots, "Budget mismatch")
                methods = table["methods"]
                check(set(methods) == set(METHODS), "Missing methods")
                if scenario == "matched":
                    check(methods["encoded"] == methods["aligned"], "Control models differ")
                for name, policies in methods.items():
                    check(set(policies) == set(random), "Missing policy")
                    for policy, series in policies.items():
                        check(set(series) == set(random[policy]), "Wrong metric fields")
                        check(
                            all(len(v) == len(SEEDS) and isfinite(v[i]) for v in series.values()),
                            "Incomplete or non-finite series",
                        )
                        low, hits, high = (series[k][i] for k in ("low", "hits", "high"))
                        check(type(low) is int and type(high) is int, "Non-integral tie bounds")
                        check(0 <= low <= hits <= high <= min(slots, D), "Invalid hit bounds")
                        if name == "random":
                            check(
                                {k: v[i] for k, v in series.items()} == random[policy],
                                "Wrong lottery",
                            )
                    cell, pooled = policies["cell"], policies["pooled"]
                    if i < 5:
                        check(cell["hits"][i] == old[name]["series"][i], f"Seed {seed} differs")
                        entries = [c["splits"][scenario]["hits"][name][b] for c in original]
                        check(
                            cell["low"][i] == sum(x[2] for x in entries), "Wrong original tie floor"
                        )
                        check(
                            cell["high"][i] == sum(x[3] for x in entries),
                            "Wrong original tie ceiling",
                        )
                    lo, hi = pooled["min_cell_rate"][i], pooled["max_cell_rate"][i]
                    check(0 <= lo <= round(slots / N, 6) <= hi <= 1, "Bad cell rates")
                    change = abs(cell["hits"][i] - pooled["hits"][i])
                    drift = pooled["slot_shift"][i]
                    # Within any cell both policies are prefixes of the same ranking.
                    check(0 <= drift <= slots and change <= drift + 2e-6, "Unexplained hit change")


def differences(data, percent, policy, i):
    gaps = []
    robust = True
    for scenario, better, worse in (("matched", "encoded", "joint"), ("both", "joint", "encoded")):
        methods = data["splits"][scenario]["budgets"][percent]["methods"]
        gaps.append(
            round(methods["encoded"][policy]["hits"][i] - methods["joint"][policy]["hits"][i], 6)
        )
        robust &= methods[better][policy]["low"][i] > methods[worse][policy]["high"][i]
    return gaps, gaps[0] > 0 > gaps[1], robust


def main():
    report = json.loads((HERE / "results.json").read_bytes())
    verify(report)
    print(
        "Verified 960 queue estimates, random controls, allocation bounds and original hit series."
    )
    print("Strict reversals / robust to every tie order (out of five per panel)")
    for p in PERCENTAGES:
        for policy in ("cell", "pooled"):
            for label, panel in (("original", range(5)), ("additional", range(5, 10))):
                outcomes = [differences(report, p, policy, i) for i in panel]
                strict, robust = sum(v[1] for v in outcomes), sum(v[2] for v in outcomes)
                print(f"{p:>2}% {policy:6} {label:10} {strict} / {robust}")


if __name__ == "__main__":
    main()
