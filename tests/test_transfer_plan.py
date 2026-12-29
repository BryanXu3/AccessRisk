"""Business-level assertions on independent duties, validity windows, and cutovers."""

from __future__ import annotations

from copy import deepcopy
from unittest import TestCase

from accessrisk.enterprise_fixture import DUTIES
from accessrisk.transfer_plan import default_catalog, solve
from research.role_transition.fixtures import post, request, source
from research.role_transition.study import requests


def _items(report, indexes):
    return {tuple(report["atoms"][i]) for i in indexes}


class TestTransferPlan(TestCase):
    @classmethod
    def setUpClass(cls):
        cls.catalog = default_catalog()

    def case(self, key):
        return solve(requests()[key], catalog=self.catalog)

    def test_handover_changes_only_the_relevant_sources(self):
        report = self.case("handover")
        self.assertEqual(report["status"], "optimal")
        self.assertTrue(report["read_only"])
        self.assertEqual(
            [(p["start"], p["end"]) for p in report["periods"]], [(0, 2), (2, 4), (4, 8), (8, 14)]
        )
        plan = report["methods"]["plan"]
        first, second, third, fourth = plan["periods"]
        self.assertEqual(first["remove"], ["G1"])
        self.assertEqual(first["add"], ["G5", "G6"])
        self.assertEqual(first["selected"], ["G2", "G3", "G5", "G6"])
        self.assertEqual(first["duplicates"], report["source_atoms"]["G2"])
        self.assertEqual(second["expired"], ["G3"])
        self.assertEqual(second["duplicates"], [])
        self.assertEqual(second["effective"], first["effective"])
        self.assertEqual(third["remove"], ["G2"])
        self.assertEqual(fourth["expired"], [])
        self.assertEqual(plan["review_after"], [])
        self.assertEqual(
            plan["totals"],
            {
                "missing": 0,
                "outside": 0,
                "optional": 0,
                "conflicts": 0,
                "duplicates": 12,
                "source_days": 34,
                "changes": 4,
            },
        )

    def test_local_replacement_loses_east_coverage_when_the_group_expires(self):
        report = self.case("handover")
        replace = report["methods"]["replace"]
        self.assertEqual(replace["periods"][0]["missing"], [])
        self.assertEqual(replace["periods"][1]["missing"], report["source_atoms"]["G2"])
        self.assertEqual(replace["totals"]["missing"], 12)
        self.assertEqual(report["methods"]["stack"]["totals"]["outside"], 174)
        self.assertEqual(replace["totals"]["optional"], 42)
        leaked = _items(report, report["methods"]["stack"]["periods"][0]["outside"])
        self.assertIn(("phone_plain", "customer.phone", "east"), leaked)
        self.assertNotIn(("phone_plain", "customer.phone", "south"), leaked)

    def test_one_day_support_exposes_plain_phone_only_during_support(self):
        report = self.case("support")
        plan = report["methods"]["plan"]
        self.assertEqual([p["end"] for p in report["periods"]], [2, 3, 10])
        self.assertEqual(plan["review_after"], ["G1"])
        self.assertEqual(plan["periods"][1]["add"], ["G2"])
        self.assertEqual(plan["periods"][2]["remove"], ["G2"])
        self.assertEqual(
            [
                ("phone_plain", "customer.phone", "west") in _items(report, p["effective"])
                for p in plan["periods"]
            ],
            [False, True, False],
        )
        self.assertEqual(report["methods"]["stack"]["totals"]["outside"], 54)

    def test_handover_order_can_break_two_controls_at_once(self):
        report = self.case("rotation")
        plan = report["methods"]["plan"]
        boundary = plan["periods"][1]
        self.assertEqual(boundary["remove"], ["G1"])
        self.assertEqual(boundary["add"], ["G2"])
        self.assertEqual(boundary["overlap_conflicts"], [["pay_submit", "pay_approve", "east"]])
        gap = _items(report, boundary["remove_first_missing"])
        self.assertEqual(len(gap), 6)
        self.assertEqual({op for op, _, _ in gap}, {"cash_reconcile"})
        self.assertEqual(plan["totals"]["conflicts"], 0)
        self.assertEqual(report["methods"]["stack"]["totals"]["conflicts"], 10)

    def test_existing_conflict_is_not_a_new_introduction(self):
        req = request(
            "P01",
            1,
            [post("D1", "verify", "east", 0, 1)],
            [
                source("G1", "maker", "east", "group", "held", -1, 1),
                source("G2", "checker", "east", "direct", "held", -2, 1),
            ],
            [],
        )
        methods = solve(req, catalog=self.catalog)["methods"]
        self.assertEqual(methods["unchanged"]["totals"]["conflicts"], 1)
        self.assertEqual(methods["plan"]["periods"][0]["remove"], ["G1"])
        self.assertEqual(methods["plan"]["periods"][0]["overlap_conflicts"], [])

    def test_blocked_status_distinguishes_local_from_reachable_coverage(self):
        report = self.case("blocked")
        self.assertEqual(report["status"], "infeasible")
        self.assertNotIn("plan", report["methods"])
        (issue,) = report["issues"]
        self.assertEqual(issue["reason"], "mandatory_conflict")
        self.assertEqual(issue["sources"], ["G1"])
        self.assertEqual(issue["conflicts"], [["pay_submit", "pay_approve", "east"]])
        period = report["periods"][issue["index"]]
        self.assertEqual((period["start"], period["end"]), (3, 5))
        self.assertEqual([p["feasible"] for p in report["periods"]], [1, 0, 1])
        self.assertEqual([p["reachable"] for p in report["periods"]], [1, 0, 0])

    def test_duties_in_different_regions_can_run_concurrently(self):
        req = request(
            "P01",
            2,
            [post("D1", "submit", "east", 0, 2), post("D2", "verify", "south", 0, 2)],
            [
                source("G1", "maker", "east", "group", "fixed", -10, 2),
                source("G2", "checker", "south", "direct", "candidate", 0, 2),
            ],
            ["G2"],
        )
        self.assertEqual(solve(req, catalog=self.catalog)["status"], "optimal")
        req["posts"][1]["region"] = req["sources"][1]["scope"] = "east"
        self.assertEqual(solve(req, catalog=self.catalog)["reason"], "mandatory_conflict")

    def test_backup_covers_early_expiry_and_uses_separate_candidate_twice(self):
        report = self.case("backup")
        plan = report["methods"]["plan"]
        self.assertEqual(
            [p["selected"] for p in plan["periods"]],
            [["G1", "G2"], ["G1", "G3"], ["G1"], ["G1", "G3"]],
        )
        self.assertEqual(plan["periods"][1]["expired"], ["G2"])
        self.assertEqual(plan["periods"][1]["remove"], [])
        self.assertEqual(plan["totals"]["changes"], 3)
        self.assertEqual(plan["totals"]["duplicates"], 36)
        self.assertEqual(report["methods"]["unchanged"]["totals"]["missing"], 16)

    def test_greedy_has_a_strictly_cheaper_first_move_but_costs_more_overall(self):
        methods = self.case("choice")["methods"]
        a, b = methods["greedy"], methods["plan"]
        self.assertEqual(a["periods"][0]["add"], ["G1"])
        self.assertEqual(b["periods"][0]["add"], ["G2", "G3", "G4", "G5"])
        self.assertEqual(a["periods"][1]["expired"], ["G1"])
        self.assertEqual((a["totals"]["changes"], b["totals"]["changes"]), (5, 4))
        self.assertEqual((a["totals"]["source_days"], b["totals"]["source_days"]), (22, 28))
        self.assertEqual(a["periods"][0]["effective"], b["periods"][0]["effective"])

    def test_omitting_the_only_future_supplier_is_irreversible(self):
        report = self.case("future")
        self.assertEqual(report["status"], "optimal")
        self.assertNotIn("greedy", report["methods"])
        plan = report["methods"]["plan"]
        self.assertEqual(plan["totals"]["optional"], 6)
        self.assertEqual(plan["totals"]["changes"], 0)
        self.assertEqual(plan["periods"][0]["selected"], ["G1", "G2"])

    def test_known_post_beyond_cutoff_prevents_an_irreversible_release(self):
        for key, last_day in (("future", 5), ("reopen", 3)):
            with self.subTest(case=key):
                req = requests()[key] | {"horizon": 2}
                report = solve(req, catalog=self.catalog)
                self.assertEqual(
                    (report["status"], report["reason"]), ("unknown", "truncated_duties")
                )
                self.assertEqual(report["methods"], {})
                (issue,) = report["issues"]
                self.assertEqual(issue["required_horizon"], last_day)
                self.assertEqual(issue["index"], len(report["periods"]) - 1)
                self.assertEqual(issue["posts"], [req["posts"][-1]["id"]])
                self.assertTrue(all(p["reachable"] is None for p in report["periods"]))

    def test_crossing_and_future_posts_are_reported_together(self):
        req = requests()["handover"] | {"horizon": 3}
        req["posts"].append(post("D3", "summary", "east", 10, 18))
        result = solve(req, catalog=self.catalog)
        self.assertEqual(result["reason"], "truncated_duties")
        self.assertEqual(result["issues"][0]["posts"], ["D1", "D2", "D3"])
        self.assertEqual(result["issues"][0]["required_horizon"], 18)
        self.assertEqual(result["methods"], {})
        only_later = solve(req | {"posts": req["posts"][-1:]}, catalog=self.catalog)
        self.assertEqual(only_later["reason"], "truncated_duties")
        self.assertIn("task_gap", [x["reason"] for x in only_later["issues"]])

    def test_truncation_does_not_hide_stale_evidence_or_overlong_approval(self):
        req = requests()["support"] | {"horizon": 3}
        req["posts"][1]["end"] = 4
        for verified, first in ((False, "unverified_evidence"), (True, "approval_window")):
            with self.subTest(verified=verified):
                result = solve(req | {"verified": verified}, catalog=self.catalog)
                self.assertEqual(result["reason"], first)
                self.assertEqual(result["issues"][-1]["reason"], "truncated_duties")
                self.assertFalse(result["methods"])

    def test_held_sources_cannot_be_restored_implicitly(self):
        report = self.case("reopen")
        self.assertEqual([p["feasible"] for p in report["periods"]], [1, 1, 1])
        self.assertEqual([p["reachable"] for p in report["periods"]], [1, 1, 0])
        self.assertEqual(report["reason"], "held_would_reopen")
        self.assertEqual(report["issues"][0]["sources"], ["G1"])
        self.assertNotIn("plan", report["methods"])
        req = requests()["reopen"]
        req["sources"].append(source("G3", "board", "east", "direct", "candidate", 2, 3))
        plan = solve(req, catalog=self.catalog)["methods"]["plan"]
        self.assertEqual(plan["periods"][1]["activated"], ["G2"])
        self.assertEqual(plan["periods"][2]["add"], ["G3"])

    def test_unsafe_bundle_and_missing_catalog_coverage_have_different_witnesses(self):
        report = self.case("bundle")
        self.assertEqual(report["reason"], "unsafe_bundle")
        issue = report["issues"][0]
        self.assertEqual(issue["sources"], ["G1"])
        self.assertEqual({a for a, _, _ in _items(report, issue["outside"])}, {"contact_masked"})
        req = requests()["bundle"] | {"sources": [], "template": []}
        report = solve(req, catalog=self.catalog)
        self.assertEqual(report["reason"], "missing_coverage")
        self.assertEqual(report["issues"][0]["atoms"], report["periods"][0]["required"])

    def test_incomplete_evidence_short_circuits_any_empty_grant_suggestion(self):
        examples = requests()
        for req, reason in (
            (examples["gap"], "task_gap"),
            (examples["mapping"], "unknown_mapping"),
            (examples["support"] | {"verified": False}, "unverified_evidence"),
            (examples["support"] | {"posts": []}, "task_gap"),
            (examples["support"] | {"posts": [post("X", "track", "east", -2, 0)]}, "task_gap"),
        ):
            with self.subTest(reason=reason):
                report = solve(req, catalog=self.catalog)
                self.assertEqual((report["status"], report["reason"]), ("unknown", reason))
                self.assertEqual(report["methods"], {})

    def test_day_zero_expiry_and_future_unmapped_roles_do_not_supply_rights(self):
        req = requests()["mapping"]
        req["sources"][0]["end"] = 0
        req["sources"].append(source("G3", "legacy", "all", "group", "fixed", 4, 90))
        report = solve(req, catalog=self.catalog)
        self.assertEqual(report["status"], "optimal")
        row = report["methods"]["plan"]["periods"][0]
        self.assertEqual(row["expired"], ["G1"])
        self.assertEqual(row["remove"], [])
        self.assertEqual(row["selected"], ["G2"])
        self.assertEqual(report["methods"]["plan"]["review_after"], [])

    def test_single_approval_limit_covers_the_whole_post_even_with_a_short_horizon(self):
        for duty, definition in self.catalog["duties"].items():
            with self.subTest(duty=duty):
                term = DUTIES[duty]["days"]
                self.assertEqual(definition["max_days"], term)
                req = request("P01", 1, [post("D", duty, "east", -term, 1)], [], [])
                report = solve(req, catalog=self.catalog)
                self.assertEqual(report["reason"], "approval_window")
                self.assertEqual(report["issues"][0]["posts"], ["D"])
                self.assertEqual(report["methods"], {})
                req["posts"][0]["start"] += 1
                self.assertEqual(solve(req, catalog=self.catalog)["reason"], "missing_coverage")
        self.assertEqual(DUTIES["close"]["cycle"], 365)
        self.assertEqual(self.catalog["duties"]["close"]["max_days"], 45)

    def test_candidates_with_later_start_cannot_fill_the_prior_gap(self):
        req = requests()["support"]
        req["sources"][1]["start"] = 3
        report = solve(req, catalog=self.catalog)
        self.assertEqual(report["status"], "infeasible")
        self.assertEqual(report["issues"][0]["index"], 1)
        self.assertEqual(report["reason"], "missing_coverage")

    def test_inputs_are_unchanged_and_source_order_does_not_choose_the_winner(self):
        req = requests()["handover"]
        original = deepcopy(req)
        before = solve(req, catalog=self.catalog)
        self.assertEqual(req, original)
        req["posts"].reverse()
        req["sources"].reverse()
        after = solve(req, catalog=self.catalog)
        self.assertEqual(before["request"], original)
        self.assertEqual(before | {"request": req}, after)
