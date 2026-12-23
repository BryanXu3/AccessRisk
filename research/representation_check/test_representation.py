"""Synthetic intervention checks and aggregate replay without the public ARFF."""

import json

import numpy as np
import pytest
from threadpoolctl import threadpool_limits

from research.representation_check import run, verify
from research.review_transfer import study


def test_key_map_and_nonmutating_mask():
    left = [f"field-{i}" for i in range(9)]
    right = ["other-resource", "other-manager", *left[2:]]
    affected = [i for i, key in enumerate(study.KEYS) if key(left) != key(right)]
    assert affected == list(run.ENTITY_KEYS)
    assert len(run.ENTITY) == 12 and len(run.CONTEXT) == 20
    x = np.arange(1, 65).reshape(2, 32)
    hidden = run.mask_entities(x)
    np.testing.assert_array_equal(x[:, run.CONTEXT], hidden[:, run.CONTEXT])
    assert run.empty_count(x) == 0
    assert run.empty_count(hidden) == 2


def test_scaling_uses_training_rows_and_masks_before_centering(monkeypatch):
    x = np.array([[1.0, 4.0], [3.0, 4.0]])
    query = np.array([[0.0, 4.0], [101.0, -3.0]])

    def inspect(train, y, test):
        np.testing.assert_array_equal(train, [[-1.0, 0.0], [1.0, 0.0]])
        np.testing.assert_array_equal(test, [[-2.0, 0.0], [99.0, -7.0]])
        return y

    monkeypatch.setattr(run, "logistic", inspect)
    assert run.standardized(x, [0, 1], query) == [0, 1]


def test_new_identities_are_equivalent_to_masking_direct_statistics():
    managers, resources = np.repeat(np.arange(5), 50), np.tile(np.repeat(np.arange(5), 10), 5)
    train = [
        (str(r), str(m), "a", "b", str(i % 3), "c", "d", "e", str(i % 2))
        for i, (m, r) in enumerate(zip(managers, resources, strict=True))
    ]
    y = ((managers == 0) | (resources == 3) | (np.arange(250) % 7 == 0)).astype(np.int8)
    queries = [train[0], ("absent-r", "absent-m", *train[0][2:])]
    with threadpool_limits(limits=1):
        scores, empty = run.rank(train, y, queries, (managers, resources), 1213, 0, "matched")
    assert empty["test_empty"] == 1
    for key, masked in (("stats_lr", "masked_lr"), ("encoded", "masked_boost")):
        assert scores[masked][0] == scores[key][1] == scores[masked][1]
    for method in ("context_joint", "context_lr", "context_boost"):
        assert scores[method][0] == scores[method][1]


def test_exact_boundary_accounting():
    scores = np.array([0.9, 0.7, 0.7, 0.7, 0.2])
    labels = np.array([1, 1, 1, 0, 0])
    assert run.count_hits(scores, labels, [2, 3]) == [[5, 3, 1, 2], [7, 3, 2, 3]]


def test_published_contrasts_and_corrupt_cell_rejection():
    cells = [json.loads(s) for s in (verify.HERE / "cells.jsonl").read_bytes().splitlines()]
    summary = verify.summarize(cells)
    assert summary == json.loads((verify.HERE / "results.json").read_bytes())
    for panel in summary["contrasts"].values():
        for key in verify.SCENARIOS:
            left, right = panel["representation"][key], panel["learner"][key]
            np.testing.assert_allclose(np.add(left, right), panel["original"][key], atol=1.1e-6)
    cells[0]["splits"]["both"]["test_empty"] -= 1
    with pytest.raises(ValueError, match="Blocked key"):
        verify.summarize(cells)
    cells[0]["splits"]["both"]["test_empty"] += 1
    cells[0]["splits"]["matched"]["hits"]["encoded"][1][0] += 1
    with pytest.raises(ValueError, match="Old cell differs"):
        verify.summarize(cells)
