"""No external records required. Fixtures use invented category codes and labels."""

import json
from fractions import Fraction
from itertools import permutations
from math import ceil

import numpy as np
import pytest

from research.review_transfer import study, support_floor, verify


def test_bad_arff_rejected_before_parsing(tmp_path):
    wrong = tmp_path / "wrong.arff"
    wrong.write_bytes(b"not the pinned version")
    with pytest.raises(ValueError, match="SHA-256 mismatch"):
        study.load(wrong)


def test_test_cells_and_matched_sizes():
    m, r = np.repeat(np.arange(5), 5), np.tile(np.arange(5), 5)
    for c in range(25):
        test, samples = study.samples((m, r), c, [1213, c], study.SCENARIOS)
        assert test.tolist() == [c]
        for name, train in samples.items():
            assert len(set(train)) == len(train) == 16
            assert c not in train
            if name in ("manager", "both"):
                assert m[c] not in m[train]
            if name in ("resource", "both"):
                assert r[c] not in r[train]
        assert set(samples["both"]) == {k for k in range(25) if m[k] != m[c] and r[k] != r[c]}


def test_unseen_keys_and_smoothed_training_rates():
    keys = [(np.array([0, 0, 1, 0, 2]), 3)]
    labels = np.array([1, 0, 0])
    actual = study.features(keys, labels, np.arange(3), np.array([3, 4]), "matched")
    np.testing.assert_allclose(actual, [[2, (1 - 2 / 3) / 22], [0, 0]])


def test_flipping_a_label_does_not_change_its_own_training_features():
    m, r = np.repeat(np.arange(5), 5), np.tile(np.arange(5), 5)
    rows = [(str(b), str(a), *("x",) * 7) for a, b in zip(m, r, strict=True)]
    keys = list(study.symbols(rows, []))
    labels = np.arange(25) % 2
    before = study.cross_fit(keys, labels, (m, r), 1213, 0, "both")
    labels[0] ^= 1
    after = study.cross_fit(keys, labels, (m, r), 1213, 0, "both")
    for mode in before:
        np.testing.assert_array_equal(before[mode][0], after[mode][0])
    assert not np.any(before["both"][:, :4])
    assert np.any(before["matched"][:, :4])


@pytest.mark.parametrize(
    ("values", "mask"),
    [
        ([1, 1, 1, 1, 1], [0, 1, 0, 1, 0]),
        ([3, 2, 2, 2, 1], [0, 1, 0, 0, 1]),
        ([3, 3, 2, 1, 1], [0, 0, 1, 1, 1]),
        ([2, 1, 1, 1, 1], [0, 0, 0, 0, 0]),
        ([2, 1, 1, 1, 1], [1, 1, 1, 1, 1]),
    ],
)
def test_exact_floor_against_all_tie_orders(values, mask):
    labels = [1, 1, 0, 0, 1]
    n = len(values)
    # Give each permutation of priorities equal weight and sort stably by score.
    orders = [sorted(p, key=values.__getitem__, reverse=True) for p in permutations(range(n))]
    for q in range(1, n + 1):
        actual = support_floor.evaluate(
            np.array(values), np.array(labels), np.array(mask, dtype=bool), q
        )
        minimum = ceil(Fraction(q * sum(mask), n))
        for policy, expected in actual.items():
            tally = [0, 0, 0]
            for order in orders:
                selected = order[:q]
                if policy == "after":
                    while sum(mask[i] for i in selected) < minimum:
                        selected.remove(next(i for i in reversed(selected) if not mask[i]))
                        selected.append(next(i for i in order if mask[i] and i not in selected))
                tally[0] += sum(mask[i] for i in selected)
                tally[1] += sum(labels[i] * mask[i] for i in selected)
                tally[2] += sum(labels[i] for i in selected)
            for key, count in zip(support_floor.METRICS, tally, strict=True):
                assert expected[key] == Fraction(count, len(orders))


def test_aggregate_checks_and_rejection_of_leakage():
    cells, report = verify.verify()
    followup = json.loads((verify.HERE / "support_floor.json").read_bytes())
    verify.check_floor(cells, report, followup)
    cells[0]["splits"]["both"]["seen"]["manager"] = 1
    with pytest.raises(ValueError, match="Blocked history"):
        verify.summarize(cells)
    followup["budgets"]["10"]["minimum"][0] -= 1
    with pytest.raises(ValueError, match="Wrong floor"):
        verify.check_floor(cells, report, followup)
