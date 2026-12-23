import unittest
from datetime import date

import pandas as pd

from accessrisk.evaluation import budget_curve, incident_curve


def candidates(*rows):
    return pd.DataFrame(rows, columns=["day", "account", "label", "risk"])


class BudgetCurveTest(unittest.TestCase):
    def test_budget_is_daily_and_does_not_pad_short_queues(self):
        frame = candidates(
            (date(2026, 1, 2), "alice", True, 0.9),
            (date(2026, 1, 2), "bob", False, 0.8),
            (date(2026, 1, 2), "carol", True, 0.7),
            ("2026-01-05", "alice", 1, 0.1),
        )

        first, second, all_rows = budget_curve(frame, "risk", (1, 2, 10))

        self.assertEqual(
            first,
            {
                "budget": 1,
                "alerts": 2,
                "positives": 3,
                "hits": 2,
                "recall": 2 / 3,
                "precision": 1.0,
                "alerted_days": 2,
                "candidate_days": 2,
            },
        )
        self.assertEqual([first["hits"], second["hits"], all_rows["hits"]], [2, 2, 3])
        self.assertEqual(second["alerts"], 3)
        self.assertEqual(all_rows["alerts"], 4)
        self.assertEqual(all_rows["recall"], 1.0)
        self.assertEqual(all_rows["precision"], 0.75)

    def test_ties_are_independent_of_label_and_input_order(self):
        frame = candidates(
            ("2026-01-02", "bob", 1, 0.5),
            ("2026-01-02", "alice", 0, 0.5),
        )

        baseline = budget_curve(frame, "risk", (1,))
        self.assertEqual(baseline[0]["hits"], 0)
        self.assertEqual(budget_curve(frame.iloc[::-1], "risk", (1,)), baseline)
        frame["label"] = [0, 1]
        self.assertEqual(budget_curve(frame, "risk", (1,))[0]["hits"], 1)

    def test_duplicate_account_day_is_rejected_after_normalization(self):
        frame = candidates(
            ("2026-01-02", "alice", 1, 0.5),
            (date(2026, 1, 2), "alice", 0, 0.5),
        )
        with self.assertRaisesRegex(ValueError, "pair must be unique"):
            budget_curve(frame, "risk", (1,))

    def test_no_positives_zero_budget_and_empty_frame(self):
        zero, reviewed = budget_curve(candidates(("2026-01-02", "alice", 0, 0.5)), "risk", (0, 3))
        self.assertEqual(zero["alerts"], 0)
        self.assertEqual(zero["alerted_days"], 0)
        self.assertEqual(zero["candidate_days"], 1)
        self.assertIsNone(zero["precision"])
        self.assertIsNone(reviewed["recall"])
        self.assertEqual(reviewed["precision"], 0.0)

        empty = budget_curve(candidates(), "risk", (1,))[0]
        self.assertEqual(empty["candidate_days"], 0)
        self.assertEqual(empty["positives"], 0)
        self.assertIsNone(empty["precision"])
        self.assertIsNone(empty["recall"])

    def test_invalid_inputs_are_rejected(self):
        for row, error in (
            (("2026-01-02", "alice", 1, float("nan")), "finite"),
            (("2026-01-02", "alice", 1, float("inf")), "finite"),
            (("2026-01-02", "alice", 1, 1 + 2j), "finite"),
            (("2026-01-02", "alice", 2, 0.5), "label"),
            (("2026-01-02", None, 1, 0.5), "account"),
            (("2026-01-02 12:00", "alice", 1, 0.5), "day"),
        ):
            with self.subTest(row=row), self.assertRaisesRegex(ValueError, error):
                budget_curve(candidates(row), "risk", (1,))

        frame = candidates(("2026-01-02", "alice", 1, 0.5))
        with self.assertRaisesRegex(ValueError, "budgets"):
            budget_curve(frame, "risk", (-1,))
        with self.assertRaisesRegex(ValueError, "missing columns"):
            budget_curve(frame.drop(columns=["label"]), "risk", (1,))


def test_incidents_count_once_when_multiple_days_rank():
    frame = candidates(
        (pd.Timestamp("2026-01-01"), "a", True, 0.9),
        (pd.Timestamp("2026-01-02"), "a", True, 0.8),
        (pd.Timestamp("2026-01-02"), "b", True, 0.7),
    )
    incidence = pd.DataFrame(
        [
            ("2026-01-01", "a", "incident-a"),
            ("2026-01-02", "a", "incident-a"),
            ("2026-01-02", "b", "incident-b"),
        ],
        columns=["day", "account", "incident_id"],
    )
    assert incident_curve(frame, incidence, "risk", (1, 2)) == [
        {"budget": 1, "incidents_supported": 2, "incidents_hit": 1},
        {"budget": 2, "incidents_supported": 2, "incidents_hit": 2},
    ]
