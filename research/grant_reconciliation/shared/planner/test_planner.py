"""Boundary and regression checks. Run with Python 3.12 -ISB."""

import copy
import json
import subprocess
import sys
import unittest
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))

from fixtures import branching, contradiction, detour, graph, item, recorded
from planner import Invalid, review

X, Y = item(1, 1), item(2, 2)


class Planning(unittest.TestCase):
    def test_recorded_order(self):
        result = review(recorded())
        self.assertEqual(result["plan"], result["endpoint_only"])
        self.assertEqual(len(result["harmful_tie"]["steps"][0]["new_extra"]), 6)
        selected = review(recorded(True))
        safe, fast = selected["plan"], selected["endpoint_only"]
        self.assertEqual(safe["length"], fast["length"])
        self.assertEqual(safe["steps"][0]["state"], "S006")
        self.assertEqual(fast["steps"][0]["state"], "S004")
        self.assertEqual(len(fast["steps"][0]["new_extra"]), 6)

    def test_cycle_and_detour(self):
        result = review(detour())
        self.assertEqual(result["initial"]["missing"], [item(1, 3, 2), item(2, 4, 2)])
        self.assertEqual(result["initial"]["extra"], [item(1, 5)])
        self.assertEqual(result["plan"]["length"], 3)
        self.assertTrue(result["minimum_proved"])
        quick = result["endpoint_only"]
        self.assertEqual(quick["length"], 2)
        self.assertEqual(quick["steps"][0]["lost_required"], [Y])
        self.assertEqual(quick["steps"][0]["new_extra"], [item(2, 6)])
        self.assertEqual(quick["steps"][1]["restored_required"], [Y])

    def test_restored_then_lost(self):
        data = graph([X], [X], [[], [X], [], [X]], [(0, 1), (1, 2), (2, 3)], [3])
        result = review(data)
        self.assertEqual(result["status"], "infeasible")
        self.assertEqual(result["endpoint_only"]["steps"][1]["lost_required"], [X])

    def test_shorter_uncertain_path(self):
        result = review(detour("shorter_unknown"))
        self.assertFalse(result["minimum_proved"])
        self.assertTrue(result["plan"]["complete"])
        self.assertEqual(result["plan"]["length"], 3)
        self.assertEqual(result["needs_evidence"]["length"], 2)
        missing = result["needs_evidence"]["steps"][0]
        self.assertEqual(missing["unknown"][Y], "timeout")
        self.assertEqual(missing["lost_required"], [])
        self.assertEqual(missing["missing"], [])
        self.assertEqual(review(detour("unknown"))["status"], "unknown")

    def test_incompatible_completions(self):
        data = contradiction()
        result = review(data)
        self.assertEqual(result["status"], "infeasible")
        self.assertEqual(
            result["endpoint_only"]["first_conflict"], {"from": "S000", "to": "S002", "item": X}
        )
        data["states"]["S003"] = data["states"]["S001"]
        result = review(data)
        self.assertEqual(result["status"], "infeasible")
        self.assertIsNone(result["endpoint_only"])
        self.assertEqual(result["blocked_path"]["first_conflict"]["item"], X)

    def test_unknown_endpoints(self):
        for at in (0, 1):
            data = graph([X], [], [[], []], [(0, 1)], [1], {at: {X: "conflict"}})
            result = review(data)
            self.assertEqual(result["status"], "unknown")
            self.assertIsNone(result["plan"])
            self.assertFalse(result["needs_evidence"]["complete"])

    def test_no_implicit_actions_and_zero_step(self):
        data = graph([X], [X], [[X], [X]], [(1, 0)], [1])
        self.assertEqual(review(data)["reason"], "no_reachable_goal")
        data["goals"] = ["S000"]
        self.assertEqual(review(data)["plan"]["length"], 0)
        data["required"] = []
        self.assertEqual(review(data)["reason"], "goals_mismatch")

    def test_distinct_contexts_and_order(self):
        data = graph([X], [X], [[], [], [], [X]], [(0, 0), (0, 1), (0, 2), (0, 2), (2, 3)], [3])
        result = review(data)
        self.assertEqual([s["edge"] for s in result["plan"]["steps"]], ["E003", "E005"])
        data["edges"].reverse()
        data["states"] = dict(reversed(data["states"].items()))
        self.assertEqual(review(data), result)

    def test_exact_budget_and_no_partial_plan(self):
        data = detour()
        work = review(data)["work"]
        n = work["labels"] + work["edge_scans"]
        self.assertEqual(review(data, budget=n)["status"], "verified")
        for limited in [review(data, budget=n - 1), review(branching())]:
            self.assertEqual(limited["status"], "budget")
            for key in ("plan", "needs_evidence", "endpoint_only", "harmful_tie"):
                self.assertIsNone(limited[key])
        self.assertEqual(review(branching(), budget=50000)["status"], "unknown")
        for bad in (0, True, 1.0, 50001):
            with self.assertRaises(Invalid):
                review(data, budget=bad)


class Contract(unittest.TestCase):
    def test_bad_records(self):
        original = detour()
        for change in (
            lambda d: d.update(comment="not-an-id"),
            lambda d: d.update(start="S999"),
            lambda d: d.update(goals=[]),
            lambda d: d.update(scope=[X] * 129),
            lambda d: d["required"].append(X),
            lambda d: d["states"]["S000"]["unreadable"].pop(),
            lambda d: d["states"]["S000"]["unreadable"].append(X),
            lambda d: d["states"]["S000"]["unknown"].update({X: "timeout"}),
            lambda d: d["states"]["S000"]["unknown"].update({X: "comment"}),
            lambda d: d["edges"].append(d["edges"][0]),
            lambda d: d["edges"][0].update(id="bad"),
            lambda d: d["edges"][0].update(to="S999"),
            lambda d: d["edges"][0].update(to=False),
        ):
            data = copy.deepcopy(original)
            change(data)
            with self.assertRaises(Invalid):
                review(data)

    def test_hard_limits(self):
        scope = [item(1, i) for i in range(128)]
        edges = [(0, 1)] * 256
        full = graph(scope, [], [[]] * 96, edges, [1])
        self.assertEqual(review(full)["status"], "verified")
        for bad in (
            graph(scope + [item(1, 128)], [], [[]], [], [0]),
            graph([X], [], [[]] * 97, [], [0]),
            graph([X], [], [[], []], edges + [(1, 0)], [1]),
        ):
            with self.assertRaises(Invalid):
                review(bad)

    def test_stdin(self):
        def invoke(raw):
            answer = subprocess.run(
                [sys.executable, "-ISB", HERE / "planner.py"],
                input=raw,
                capture_output=True,
                timeout=5,
                check=False,
            )
            self.assertEqual(answer.stderr, b"")
            return answer.returncode, json.loads(answer.stdout)

        for name, code in (("detour", 0), ("unknown", 1), ("blocked", 1)):
            data = detour(name)
            self.assertEqual(invoke(json.dumps(data).encode()), (code, review(data)))
        valid = json.dumps(detour()).encode()
        for raw in [
            b'{"start":"S000",' + valid[1:],
            b"{bad-id",
            b"\xff",
            b" " * 524289,
            b"[" * 2000,
        ]:
            self.assertEqual(invoke(raw), (2, {"status": "invalid", "reason": "invalid_review"}))


if __name__ == "__main__":
    unittest.main()
