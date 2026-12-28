"""Paired state-budget comparisons on two deterministic panels of mixed schedules."""

import argparse
import json
import sys
from collections import Counter
from pathlib import Path
from random import Random

ROOT = Path(__file__).resolve().parents[4]
sys.path[:0] = [str(ROOT / "src"), str(ROOT)]

from accessrisk.compact_withdrawal import solve as keep_coverage
from accessrisk.frontier_withdrawal import solve
from accessrisk.withdrawal_calendar import WithdrawalCalendar
from research.withdrawal_calendar.compact.oracle import compare, policies
from research.withdrawal_calendar.fixtures import grant, post

OUTPUT = Path(__file__).with_name("mixed.json")
BUDGETS = (2, 4, 8, 16, 32, 64, 128, 512)
SEEDS = (99057, 11773)
SIZE = 520


def cases(seed):
    rng = Random(seed)
    zones = ("east", "north")
    duties = ("verify", "track", "summary")
    roles = ("maker", "checker", "orders", "board", "order_admin")
    for index in range(SIZE):
        days = rng.randrange(3, 12)
        posts = [post(rng.choice(duties), rng.choice(zones), 0, days)]
        for _ in range(rng.randrange(4)):
            start, end = sorted(rng.sample(range(days + 1), 2))
            posts.append(post(rng.choice(duties), rng.choice(zones), start, end, "relief"))
        grants = []
        ids = rng.sample(range(1, 401), rng.randrange(3, 10))
        for source in ids:
            job = rng.choice(roles)
            zone = rng.choice(zones)
            via = rng.choice(("group", "direct"))
            for _ in range(rng.randrange(1, 4)):
                start, end = sorted(rng.sample(range(days + 1), 2))
                grants.append(grant(source, job, zone, start, end, via))
        rng.shuffle(grants)
        row = {"id": f"T{index}", "status": "active", "posts": posts, "grants": grants}
        yield row, (ids, rng.sample(ids, rng.randrange(len(ids) + 1)))


def observe(review, pool, flags):
    """Hold the task, IDs, pool and full ordering of policy objectives fixed."""
    expected = review.explain(review.employee, pool, **flags)
    baseline = keep_coverage(review, review.employee, reversed(pool), **flags)
    numbered = solve(review, review.employee, pool, **flags)
    ordered = solve(review, review.employee, reversed(pool), order="min_open", **flags)
    for result in (baseline, numbered, ordered):
        compare(expected, result)
    return numbered["stats"], ordered["stats"], expected["optimal_count"] > 1


def panel(seed):
    calendar = WithdrawalCalendar()
    totals = Counter()
    budgets = {cap: Counter() for cap in BUDGETS}
    extremes = {}
    for case, pools in cases(seed):
        review = calendar.prepare(case)
        for pool_index, pool in enumerate(pools):
            for flags in policies():
                before, after, tied = observe(review, pool, flags)
                x, y = before["peak_states"], after["peak_states"]
                direction = "lower" if y < x else "higher" if y > x else "same"
                totals.update(decisions=1, tied=int(tied))
                totals[direction] += 1
                if x != y:
                    prior = extremes.get(direction)
                    delta = y * prior["source"] - x * prior["ordered"] if prior else 0
                    if not prior or (delta > 0 if y > x else delta < 0):
                        extremes[direction] = {
                            "id": case["id"],
                            "pool": pool_index,
                            **flags,
                            "source": x,
                            "ordered": y,
                        }
                # Both orders are independent of the budget until a layer would overflow.
                for cap, counts in budgets.items():
                    counts.update(
                        both=int(max(x, y) <= cap),
                        source_only=int(x <= cap < y),
                        ordered_only=int(y <= cap < x),
                        neither=int(min(x, y) > cap),
                    )
    return {
        "seed": seed,
        "records": SIZE,
        "totals": totals,
        "extremes": extremes,
        "budgets": [{"cap": k, **v} for k, v in budgets.items()],
    }


def main():
    parser = argparse.ArgumentParser(description=__doc__, allow_abbrev=False)
    mode = parser.add_mutually_exclusive_group(required=True)
    mode.add_argument("--check", action="store_true")
    mode.add_argument("--write", action="store_true")
    mode.add_argument("--example", choices=["higher", "lower"])
    parser.add_argument("--seed", type=int, choices=SEEDS)
    args = parser.parse_args()
    if args.example:
        seed = args.seed or SEEDS[0]
        item = next(p for p in json.loads(OUTPUT.read_bytes())["panels"] if p["seed"] == seed)
        pick = item["extremes"][args.example]
        row, pools = next(pair for pair in cases(seed) if pair[0]["id"] == pick["id"])
        review = WithdrawalCalendar().prepare(row)
        pool = pools[pick["pool"]]
        flags = {k: pick[k] for k in ("preserve_optional", "conflicts_first")}
        before, after, _ = observe(review, pool, flags)
        if before["peak_states"] != pick["source"] or after["peak_states"] != pick["ordered"]:
            raise ValueError("Example has changed")
        print(
            json.dumps(
                {
                    "seed": seed,
                    "row": row,
                    "candidates": sorted(pool),
                    **flags,
                    "source": before,
                    "min_open": after,
                },
                indent=2,
            )
        )
        return
    if args.seed is not None:
        parser.error("--seed requires --example")
    data = {"schema": "withdrawal-mixed/1", "synthetic": True, "panels": [panel(s) for s in SEEDS]}
    encoded = (json.dumps(data, sort_keys=True, separators=(",", ":")) + "\n").encode("ascii")
    if args.write:
        OUTPUT.write_bytes(encoded)
    if not OUTPUT.is_file() or OUTPUT.read_bytes() != encoded:
        raise SystemExit("Mixed order comparison differs")
    for row in data["panels"]:
        print(row["seed"], row["totals"], row["budgets"][2])


if __name__ == "__main__":
    main()
