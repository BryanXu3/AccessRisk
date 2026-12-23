"""Compare proportional cell quotas with one cutoff on local, pre-scored records."""

import argparse
import csv
import json
from bisect import bisect_left, bisect_right
from collections import Counter, defaultdict
from decimal import ROUND_HALF_EVEN, Decimal, InvalidOperation
from fractions import Fraction
from operator import itemgetter
from pathlib import Path

SCORE = itemgetter(0)


def allocate(sizes, percent):
    slots = {cell: n * percent // 100 for cell, n in sizes.items()}
    missing = sum(sizes.values()) * percent // 100 - sum(slots.values())
    for cell in sorted(sizes, key=lambda c: (-(sizes[c] * percent % 100), c))[:missing]:
        slots[cell] += 1
    return slots


def top(queue, seats):
    """Return an exact hit estimate, bounds and the boundaries of the tied region."""
    if not seats:
        return (Fraction(0), 0, 0), (0, 0, Fraction(0))
    threshold = queue[seats - 1][0]
    a = bisect_left(queue, threshold, key=SCORE)
    b = bisect_right(queue, threshold, key=SCORE)
    certain = sum(row[2] for row in queue[:a])
    hits = sum(row[2] for row in queue[a:b])
    need, tied = seats - a, b - a
    chance = Fraction(need, tied)
    values = (
        certain + chance * hits,
        certain + max(0, need - tied + hits),
        certain + min(need, hits),
    )
    return values, (a, b, chance)


def rounded(value):
    return float(round(value, 6))


def summary(values):
    hits, low, high = values
    return {"hits": rounded(hits), "low": low, "high": high}


def compare(records, budgets=(5, 10, 20), *, audit=None):
    """Take (nonnegative integer cell, probability, binary label) triples and return aggregates."""
    groups = defaultdict(list)
    for cell, raw_score, label in records:
        if type(cell) is not int or cell < 0 or type(label) is not int or label not in (0, 1):
            raise ValueError("Expected a nonnegative integer cell and a binary label")
        score = Decimal(str(raw_score))
        if not score.is_finite() or not 0 <= score <= 1:
            raise ValueError("Expected finite probabilities")
        # Never sort by the target. Coarsen probabilities before either allocation.
        rank = -int((score * 1_000_000).to_integral_value(rounding=ROUND_HALF_EVEN))
        groups[cell].append((rank, cell, label))
    if not groups or not budgets or any(type(p) is not int or not 0 < p <= 100 for p in budgets):
        raise ValueError("Expected records and integer percentage budgets from 1 to 100")
    sizes = {c: len(rows) for c, rows in groups.items()}
    for rows in groups.values():
        rows.sort(key=SCORE)
    pooled = sorted((r for rows in groups.values() for r in rows), key=SCORE)
    results = {}
    for percent in budgets:
        quotas = allocate(sizes, percent)
        slots = sum(quotas.values())
        separate = []
        for cell, rows in groups.items():
            values, _ = top(rows, quotas[cell])
            separate.append(values)
            if audit is not None:
                hits, low, high = values
                audit[cell, percent] = [hits.numerator, hits.denominator, low, high]
        values, (a, b, chance) = top(pooled, slots)
        sure = Counter(row[1] for row in pooled[:a])
        ties = Counter(row[1] for row in pooled[a:b])
        seats = {c: sure[c] + chance * ties[c] for c in sizes}
        if sum(seats.values()) != slots:
            raise ValueError("Pooled capacity changed")
        rates = [seats[c] / n for c, n in sizes.items()]
        shift = sum(abs(seats[c] - quotas[c]) for c in sizes) / 2
        results[str(percent)] = {
            "slots": slots,
            "cell": summary(tuple(map(sum, zip(*separate, strict=True)))),
            "pooled": {
                **summary(values),
                "min_cell_rate": rounded(min(rates)),
                "max_cell_rate": rounded(max(rates)),
                "slot_shift": rounded(shift),
            },
        }
    return {"rows": len(pooled), "positives": sum(row[2] for row in pooled), "budgets": results}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("csv", type=Path, help="three columns in order: cell,score,label")
    parser.add_argument("--budgets", nargs="+", type=int, default=[5, 10, 20])
    args = parser.parse_args()
    try:
        with args.csv.open(encoding="utf-8", newline="") as src:
            reader = csv.reader(src, strict=True)
            if next(reader, None) != ["cell", "score", "label"]:
                parser.error("Expected header cell,score,label")
            results = compare(((int(c), s, int(y)) for c, s, y in reader), args.budgets)
    except (OSError, csv.Error, InvalidOperation, ValueError):
        parser.error("Check the CSV format, cell numbers, probabilities, binary labels and budgets")
    print(json.dumps(results, indent=2, allow_nan=False))


if __name__ == "__main__":
    main()
