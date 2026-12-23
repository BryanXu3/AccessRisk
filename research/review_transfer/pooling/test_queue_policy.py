"""Compare the common-cutoff implementation with explicit priority permutations."""

import json
from collections import Counter
from fractions import Fraction
from itertools import permutations

import pytest

from research.review_transfer.pooling import queue_policy, verify


def test_example_and_invariance_to_input_order():
    records = [(0, 0.9, 0), (0, 0.8, 0), (1, 0.99, 1), (1, 0.95, 1)]
    report = queue_policy.compare(records, [50])
    assert report == queue_policy.compare(reversed(records), [50])
    item = report["budgets"]["50"]
    assert item["cell"]["hits"] == 1
    assert item["pooled"]["hits"] == 2
    assert item["pooled"]["slot_shift"] == 1
    assert (item["pooled"]["min_cell_rate"], item["pooled"]["max_cell_rate"]) == (0, 1)


@pytest.mark.parametrize(
    "scores",
    [(5, 5, 5, 5, 5, 5), (2, 2, 2, 3, 1, 3), (9, 8, 7, 3, 2, 1)],
)
def test_equal_quotas_against_every_priority_order(scores):
    cells = [0, 0, 0, 1, 1, 1]
    labels = [1, 0, 0, 1, 1, 0]
    rows = [(cells[i], score / 10, labels[i]) for i, score in enumerate(scores)]
    actual = queue_policy.compare(rows, [5, 34, 50, 67, 100])
    orders = [sorted(p, key=scores.__getitem__, reverse=True) for p in permutations(range(6))]
    for p, result in actual["budgets"].items():
        q = 6 * int(p) // 100
        quotas = [(q + 1) // 2, q // 2]
        found = {"cell": [], "pooled": []}
        pooled_seats = Counter()
        for order in orders:
            chosen = [i for c in (0, 1) for i in [j for j in order if cells[j] == c][: quotas[c]]]
            found["cell"].append(sum(labels[i] for i in chosen))
            found["pooled"].append(sum(labels[i] for i in order[:q]))
            pooled_seats.update(cells[i] for i in order[:q])
        for policy, values in found.items():
            assert result[policy]["hits"] == round(sum(values) / len(orders), 6)
            assert (result[policy]["low"], result[policy]["high"]) == (min(values), max(values))
        counts = [Fraction(pooled_seats[c], len(orders)) for c in (0, 1)]
        assert result["pooled"]["slot_shift"] == float(round(abs(counts[0] - quotas[0]), 6))
        assert result["pooled"]["min_cell_rate"] == float(round(min(counts) / 3, 6))
        assert result["pooled"]["max_cell_rate"] == float(round(max(counts) / 3, 6))


def test_rounding_and_no_dependence_on_labels_for_seat_counts():
    rows = [(0, "0.5000005", 0), (9, "0.5000000", 1)]
    result = queue_policy.compare(rows, [50])["budgets"]["50"]
    assert result["cell"]["hits"] == 0
    assert result["pooled"]["hits"] == 0.5
    assert result["pooled"]["slot_shift"] == 0.5
    flipped = queue_policy.compare([(c, s, 1 - y) for c, s, y in rows], [50])
    assert flipped["budgets"]["50"]["pooled"]["slot_shift"] == result["pooled"]["slot_shift"]


@pytest.mark.parametrize("records", [[], [(1, 1.1, 0)], [(1, "NaN", 0)], [(2, 0.4, 2)]])
def test_bad_rows(records):
    with pytest.raises(ValueError):
        queue_policy.compare(records)


def test_saved_comparison_and_corrupted_control():
    report = json.loads((verify.HERE / "results.json").read_bytes())
    verify.verify(report)
    report["splits"]["manager"]["budgets"]["10"]["methods"]["random"]["pooled"]["hits"][0] += 1
    with pytest.raises(ValueError, match="Wrong lottery"):
        verify.verify(report)
