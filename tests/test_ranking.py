import numpy as np
import pandas as pd

from accessrisk.ranking import COUNTS, calendar_split, historical_context, rank


def observations():
    day = pd.Series(pd.date_range("2026-01-01", periods=24))
    data = {column: (day.dt.day + offset) % 8 for offset, column in enumerate(COUNTS)}
    return pd.DataFrame({"day": day, "account": "acct-1", "label": False, **data})


def test_personal_history_excludes_present_and_future():
    original = observations()
    end = 10
    changed = original.copy()
    changed.loc[end:, COUNTS[0]] += 1000
    old_dev, old_median = historical_context(original)
    new_dev, new_median = historical_context(changed)
    pd.testing.assert_frame_equal(old_median.iloc[: end + 1], new_median.iloc[: end + 1])
    pd.testing.assert_frame_equal(old_dev.iloc[:end], new_dev.iloc[:end])
    assert new_dev.iloc[end][COUNTS[0]] > old_dev.iloc[end][COUNTS[0]]
    assert old_median.iloc[:5].isna().all().all()


def test_frozen_models_and_scores_are_label_invariant():
    no_labels = observations()
    changed_labels = no_labels.assign(label=True)
    split = calendar_split(no_labels.day)
    old_scores = rank(no_labels, split, seed=7).drop(columns=["label"])
    new_scores = rank(changed_labels, split, seed=7).drop(columns=["label"])
    pd.testing.assert_frame_equal(old_scores, new_scores)
    np.testing.assert_array_equal(split.fit | split.dev | split.test, True)
    assert not (split.fit & split.test).any()
