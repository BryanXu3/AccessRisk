"""Audit aggregate cells and rebuild the published tables with the standard library."""

import json
from fractions import Fraction
from hashlib import sha256
from math import ceil
from pathlib import Path

HERE = Path(__file__).resolve().parent
SEEDS = [1213, 1214, 1215, 1216, 1217]
BUDGETS = [5, 10, 20]
SCENARIOS = ["matched", "manager", "resource", "both"]
METHODS = ["random", "joint", "encoded", "aligned"]
FIELDS = ["manager", "resource", "peer", "profile"]
ROWS, DENIED = 32_769, 1_897
DATA_SHA = "4f33c09f3612b5de1294ca664eec7fd1bb56a94b05d0352219794a37e4acc8cc"


def require(valid, message):
    if not valid:
        raise ValueError(message)


def count(n, limit):
    require(type(n) is int and 0 <= n <= limit, "Invalid aggregate count")


def fraction(pair):
    num, den = pair
    value = Fraction(num, den)
    require(den > 0 and value.denominator == den, "Noncanonical fraction")
    return value


def decimal(value):
    return float(round(value, 6))


def capacities(run, percent):
    shares = [Fraction(c["rows"] * percent, 100) for c in run]
    result = list(map(int, shares))
    missing = int(sum(shares)) - sum(result)
    order = sorted(range(25), key=lambda k: (result[k] - shares[k], k))
    for k in order[:missing]:
        result[k] += 1
    return result


def check_hits(record, n, d, quotas):
    require(set(record) == set(METHODS), "Wrong methods")
    for method, results in record.items():
        last, previous = Fraction(0), 0
        for q, (num, den, low, high) in zip(quotas, results, strict=True):
            value = fraction([num, den])
            floor, ceiling = max(0, d + q - n), min(d, q)
            count(low, ceiling)
            count(high, ceiling)
            require(floor <= low <= value <= high, "Infeasible tie bounds")
            require(0 <= value - last <= q - previous, "Non-nested queues")
            if method == "random":
                require(value == Fraction(q * d, n), "Wrong random expectation")
                require((low, high) == (floor, ceiling), "Wrong random bounds")
            last, previous = value, q


def check_support(both, n, d, q):
    groups = both["support"]
    require(set(groups) == {"seen", "unseen"}, "Wrong support groups")
    require(groups["seen"]["rows"] == both["seen"]["peer"], "Wrong peer support")
    require(sum(g["rows"] for g in groups.values()) == n, "Peer denominators do not add up")
    require(sum(g["denied"] for g in groups.values()) == d, "Peer labels do not add up")
    for method in METHODS:
        seats = hits = Fraction(0)
        for group in groups.values():
            require(set(group) == {"rows", "denied", "methods"}, "Wrong support fields")
            require(set(group["methods"]) == set(METHODS), "Wrong support methods")
            size, denied = group["rows"], group["denied"]
            count(size, n)
            count(denied, size)
            slots, found = map(fraction, group["methods"][method])
            require(0 <= found <= denied and 0 <= slots - found <= size - denied, "Bad subgroup")
            if method == "random":
                require(slots * n == q * size and found * n == q * denied, "Bad random subgroup")
            seats += slots
            hits += found
        require(seats == q, "Subgroup quotas differ")
        require(hits == fraction(both["hits"][method][1][:2]), "Subgroup hits differ")


def check_run(run, seed):
    require(len(run) == 25 and sum(c["rows"] for c in run) == ROWS, "Wrong grid")
    require(sum(c["denied"] for c in run) == DENIED, "Wrong label counts")
    quotas = list(zip(*(capacities(run, p) for p in BUDGETS), strict=True))
    for k, cell in enumerate(run):
        require(
            set(cell) == {"seed", "cell", "rows", "denied", "train", "slots", "splits"},
            "Unexpected cell fields",
        )
        require((cell["seed"], cell["cell"]) == (seed, k), "Wrong seed or cell order")
        n, d, splits = cell["rows"], cell["denied"], cell["splits"]
        count(n, ROWS)
        count(d, n)
        require(n > 0 and cell["slots"] == list(quotas[k]), "Incorrect cell capacity")
        eligible = sum(
            other["rows"] for j, other in enumerate(run) if k // 5 != j // 5 and k % 5 != j % 5
        )
        require(0 < eligible == cell["train"], "Wrong matched training size")
        require(set(splits) == set(SCENARIOS), "Wrong scenarios")
        for scenario, split in splits.items():
            fields = {"seen", "hits"}
            if seed == SEEDS[0] and scenario == "both":
                fields.add("support")
                check_support(split, n, d, cell["slots"][1])
            require(set(split) == fields, "Unexpected split fields")
            seen = split["seen"]
            require(set(seen) == set(FIELDS), "Wrong history keys")
            for value in seen.values():
                count(value, n)
            require(seen["profile"] <= seen["peer"], "Inconsistent history coverage")
            for axis in ("manager", "resource"):
                if scenario in (axis, "both"):
                    require(seen[axis] == 0, "Blocked history present")
            check_hits(split["hits"], n, d, cell["slots"])
        control = splits["matched"]["hits"]
        require(control["encoded"] == control["aligned"], "Control models should coincide")


def support_summary(primary, name):
    groups = [c["splits"]["both"]["support"][name] for c in primary]
    methods = {}
    for method in METHODS:
        methods[method] = {
            field: decimal(sum(fraction(g["methods"][method][k]) for g in groups))
            for k, field in enumerate(("slots", "hits"))
        }
    return {
        "rows": sum(g["rows"] for g in groups),
        "denied": sum(g["denied"] for g in groups),
        "methods": methods,
    }


def split_summary(runs, scenario):
    seen = {field: sum(c["splits"][scenario]["seen"][field] for c in runs[0]) for field in FIELDS}
    budgets = {}
    for b, p in enumerate(BUDGETS):
        methods = {}
        for method in METHODS:
            results = [[c["splits"][scenario]["hits"][method][b] for c in run] for run in runs]
            series = [decimal(sum(fraction(x[:2]) for x in r)) for r in results]
            methods[method] = {
                "hits": series[0],
                "low": sum(x[2] for x in results[0]),
                "high": sum(x[3] for x in results[0]),
                "series": series,
            }
        budgets[str(p)] = {"slots": ROWS * p // 100, "methods": methods}
    return {"seen": seen, "budgets": budgets}


def summarize(cells):
    require(len(cells) == 125, "Need all 125 test cells")
    runs = [cells[i : i + 25] for i in range(0, len(cells), 25)]
    for seed, run in zip(SEEDS, runs, strict=True):
        check_run(run, seed)
    sizes = [c["train"] for c in runs[0]]
    ledger = "".join(json.dumps(c, separators=(",", ":")) + "\n" for c in cells)
    return {
        "schema": "review-transfer/v1",
        "arff_sha256": DATA_SHA,
        "protocol_sha256": sha256((HERE / "PROTOCOL.md").read_bytes()).hexdigest(),
        "cells_sha256": sha256(ledger.encode("ascii")).hexdigest(),
        "rows": ROWS,
        "denied": DENIED,
        "approved": ROWS - DENIED,
        "seeds": SEEDS,
        "cells_per_seed": 25,
        "training_range": [min(sizes), max(sizes)],
        "splits": {s: split_summary(runs, s) for s in SCENARIOS},
        "peer_support": {g: support_summary(runs[0], g) for g in ("seen", "unseen")},
    }


def verify():
    ledger = (HERE / "cells.jsonl").read_bytes()
    report = json.loads((HERE / "results.json").read_bytes())
    require(sha256(ledger).hexdigest() == report["cells_sha256"], "Ledger SHA-256 differs")
    cells = [json.loads(c) for c in ledger.splitlines()]
    require(summarize(cells) == report, "Summary differs")
    print("Verified 125 cells, 6,000 hit estimates, quotas, support groups and summary.")
    return cells, report


def check_floor(cells, report, followup):
    """Check minimum allocations and feasibility. Exact policy replay requires the ARFF."""
    digest = sha256((HERE / "results.json").read_bytes()).hexdigest()
    plan = sha256((HERE / "FLOOR_PLAN.md").read_bytes()).hexdigest()
    require(
        followup["primary_sha256"] == digest and followup["plan_sha256"] == plan,
        "Study or floor plan differs",
    )
    require(
        followup["seeds"] == SEEDS and followup["schema"] == "support-floor/v1",
        "Wrong sensitivity grid",
    )
    require(set(followup["budgets"]) == set(map(str, BUDGETS)), "Wrong floor budgets")
    group = followup["unseen"]
    require(group["denied"][0] == report["peer_support"]["unseen"]["denied"], "Wrong label total")
    for index in range(len(SEEDS)):
        run = cells[25 * index : 25 * (index + 1)]
        sizes = [c["rows"] - c["splits"]["both"]["seen"]["peer"] for c in run]
        n, d = group["rows"][index], group["denied"][index]
        require(n == sum(sizes), "Wrong group size")
        count(d, min(DENIED, n))
        for b, percent in enumerate(BUDGETS):
            original = report["splits"]["both"]["budgets"][str(percent)]
            budget = followup["budgets"][str(percent)]
            minimum = sum(
                ceil(Fraction(c["slots"][b] * u, c["rows"]))
                for c, u in zip(run, sizes, strict=True)
            )
            require(
                budget["minimum"][index] == minimum and budget["slots"] == original["slots"],
                "Wrong floor",
            )
            require(set(budget["methods"]) == set(METHODS), "Incomplete floor study")
            for method, values in budget["methods"].items():
                before, after = values["before"], values["after"]
                require(
                    before["total_hits"] == original["methods"][method]["series"],
                    "Unconstrained scores differ",
                )
                if index == 0 and percent == 10:
                    expected = report["peer_support"]["unseen"]["methods"][method]
                    for key, total in expected.items():
                        require(before[f"unseen_{key}"][0] == total, "Original peer group differs")
                for policy in (before, after):
                    seats, hits = policy["unseen_slots"][index], policy["unseen_hits"][index]
                    supported = policy["total_hits"][index] - hits
                    require(0 <= hits <= d and 0 <= seats - hits <= n - d, "Impossible group hits")
                    require(
                        0 <= supported <= min(DENIED - d, budget["slots"] - seats),
                        "Impossible supported hits",
                    )
                require(after["unseen_slots"][index] >= minimum, "Floor violated")
                added = after["unseen_slots"][index] - before["unseen_slots"][index]
                gain = after["unseen_hits"][index] - before["unseen_hits"][index]
                lost = gain - after["total_hits"][index] + before["total_hits"][index]
                # The six-decimal summary rounds each component separately.
                require(
                    added >= 0 and 0 <= gain <= added + 2e-6 and -2e-6 <= lost <= added + 3e-6,
                    "Group changes incompatible with reassignment",
                )
    print("Verified minimum allocations and group trade-offs across 60 queue comparisons.")


if __name__ == "__main__":
    check_floor(*verify(), json.loads((HERE / "support_floor.json").read_bytes()))
