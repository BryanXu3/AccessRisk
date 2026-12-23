"""Small counterexamples for the independent queue calculation, without the ARFF."""

import hashlib
import itertools
import warnings
from fractions import Fraction
from pathlib import Path

import pytest
from sklearn.exceptions import ConvergenceWarning

from scripts import verify_approval_oracle as oracle


def request(manager="1", resource="2", department="3", code="4", denied=0):
    return oracle.Request((manager, resource, "5", "6", department, "7", "8", code), denied)


def test_file_pin_is_enforced():
    with pytest.raises(ValueError, match="SHA-256"):
        oracle.checked_bytes(Path(__file__), "0" * 64)


def test_grouped_folds_preserve_decimal_strings_and_ignore_labels():
    rows = [request("01", "2"), request("01", "3", denied=1), request("1", "2", denied=1)]
    for scheme, keys in (
        ("row", ("0", "1", "2")),
        ("manager", ("01", "01", "1")),
        ("resource", ("2", "3", "2")),
    ):
        for seed in (1213, 1217):
            # 256 modulo 5 is 1, so the byte sum gives the full digest's residue.
            expected = [
                sum(hashlib.sha256(f"{seed}|{scheme}|{k}".encode("ascii")).digest()) % 5
                for k in keys
            ]
            inverted = [oracle.Request(r.fields, 1 - r.denied) for r in rows]
            assert oracle.fold_ids(rows, scheme, seed) == expected
            assert oracle.fold_ids(inverted, scheme, seed) == expected


def test_largest_remainders_and_fold_index_tiebreak():
    assert oracle.allocate([2, 15, 9, 9, 8], 10) == [0, 1, 1, 1, 1]
    assert oracle.allocate([15] * 5, 10) == [2, 2, 1, 1, 1]
    assert oracle.allocate([1] * 5, 5) == [0] * 5


def test_each_frequency_key_uses_only_its_fields_and_train_labels():
    train = [request(denied=1), request("9", "9", "9", "9")]
    test = [
        request(),
        request("9"),
        request(resource="9"),
        request(department="9"),
        request(code="9"),
        request("9", "9", "9", "9"),
    ]
    above, below, prior = 523810, 476190, 500000
    outcomes = {
        "peer": ([above, above, above, prior, prior, below], 4),
        "manager": ([above, below, above, above, above, below], 6),
        "resource": ([above, above, below, above, above, below], 6),
        "peer_resource": ([above, above, prior, prior, prior, below], 3),
    }
    for method, expected in outcomes.items():
        assert oracle.frequency(train, test, method) == expected
        inverted = [oracle.Request(r.fields, 1) for r in test]
        assert oracle.frequency(train, inverted, method) == expected


@pytest.mark.parametrize(("denied", "score"), [(1, 7812), (3, 23438)])
def test_exact_halfway_prior_rounds_to_even(denied, score):
    train = [request(denied=int(i < denied)) for i in range(128)]
    # The two priors are 7812.5 and 23437.5 millionths.
    assert oracle.frequency(train, [request("0")], "manager") == ([score], 0)


def test_csr_keeps_field_boundaries_and_ignores_unseen_values():
    train = [request("1", "1"), request("2", "2")]
    test = [request("0", "1"), request("3", "3")]
    x, y = oracle.design(train, test)
    assert x.shape == y.shape == (2, 10)
    assert x.getnnz(axis=1).tolist() == [8, 8]
    assert y.getnnz(axis=1).tolist() == [7, 6]
    assert (y @ x.T).toarray().tolist() == [[7, 6], [6, 6]]


def test_joint_ranks_denials_and_aborts_on_nonconvergence(monkeypatch):
    train = [request("1", denied=1), request("2")] * 8
    test = [request("1"), request("2", denied=1)]
    high, low = oracle.joint(train, test)
    assert high > 500000 > low
    assert oracle.joint(train, train[:2]) == [high, low]

    def warn(*args, **kwargs):
        warnings.warn("stopped", ConvergenceWarning, stacklevel=2)

    monkeypatch.setattr(oracle.LogisticRegression, "fit", warn)
    with pytest.raises(ConvergenceWarning):
        oracle.joint(train, test)


@pytest.mark.parametrize("scores", [[3, 1, 2, 2, 2], [4, 4, 4, 4, 4], [1, 2, 3, 4, 5]])
def test_hits_and_extrema_match_every_permissible_queue_order(scores):
    n = len(scores)
    orders = [
        order
        for order in itertools.permutations(range(n))
        if [scores[i] for i in order] == sorted(scores, reverse=True)
    ]
    for flags in itertools.product((0, 1), repeat=n):
        for slots in range(n + 1):
            hits = [sum(flags[i] for i in order[:slots]) for order in orders]
            result = oracle.Result()
            result.include(scores, list(flags), slots)
            assert result.hits == Fraction(sum(hits), len(hits))
            assert (result.low, result.high) == (min(hits), max(hits))


def test_fold_totals_keep_exact_expectations_until_the_end():
    result = oracle.Result()
    for _ in range(3):
        result.include([0, 0, 0], [1, 0, 0], 1)
    assert result == oracle.Result(Fraction(1), 0, 3)


def test_grouped_review_keeps_slots_local_to_each_fold(monkeypatch):
    # Only one of five equally sized groups contains denials. Its fold rotates by seed.
    rows = [request(str(i), denied=int(i == 0)) for i in range(5) for _ in range(10)]

    def rotated(rows, scheme, seed):
        return [(int(row.fields[0]) + seed - 1213) % 5 for row in rows]

    monkeypatch.setattr(oracle, "fold_ids", rotated)
    monkeypatch.setattr(oracle, "joint", lambda train, test: [0] * len(test))
    result = oracle.summarize(rows, "manager")
    assert result["seen"] == {"peer": 50, "manager": 0, "resource": 50, "peer_resource": 50}
    budget = result["budgets"]["5"]
    assert budget["slots"] == 2
    for record in budget["methods"].values():
        assert record == {"hits": 1, "low": 1, "high": 1, "series": [1, 1, 0, 0, 0]}


def test_invalid_group_assignment_is_rejected(monkeypatch):
    monkeypatch.setattr(oracle, "fold_ids", lambda rows, scheme, seed: list(range(5)))
    with pytest.raises(ValueError, match="Overlapping manager"):
        oracle.summarize([request()] * 5, "manager")


def test_report_rejects_changes_in_later_seeds_and_metadata():
    expected = {"slots": 1, "series": [1.0, 0.5]}
    oracle.verify(expected, 'window.APPROVAL_QUEUE = {"slots":1,"series":[1,0.5]};')
    with pytest.raises(ValueError, match=r"series\[1\]"):
        oracle.verify(expected, 'window.APPROVAL_QUEUE = {"slots":1,"series":[1,0.500001]};')
    with pytest.raises(ValueError, match="slots"):
        oracle.verify(expected, 'window.APPROVAL_QUEUE = {"slots":true,"series":[1,0.5]};')
    with pytest.raises(ValueError, match="keys"):
        oracle.verify(expected, 'window.APPROVAL_QUEUE = {"series":[1,0.5]};')
    with pytest.raises(ValueError, match="assignment"):
        oracle.verify(expected, "window.APPROVAL_QUEUE = calculate();")
