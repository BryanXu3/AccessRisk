"""Checks for user-supplied policy, separate owner evidence and bounded computation."""

from __future__ import annotations

import hashlib
import json
from copy import deepcopy
from unittest import TestCase
from unittest.mock import patch

from accessrisk import transfer_plan
from accessrisk.transfer_catalog import default_catalog, digest, validate_catalog
from accessrisk.transfer_plan import solve
from research.role_transition.fixtures import post, request, source
from research.role_transition.study import requests


def _one(role="orders", duty="track", scope="east", mode="candidate"):
    return request(
        "P1",
        1,
        [post("D", duty, "east", 0, 1)],
        [source("A", role, scope, "direct", mode, 0, 1)],
        [],
    )


def _role(actions=(), includes=()):
    return {"title": "Desk", "actions": list(actions), "includes": list(includes)}


class TestTransferContract(TestCase):
    @classmethod
    def setUpClass(cls):
        cls.retail = default_catalog()

    def setUp(self):
        self.catalog = deepcopy(self.retail)

    def test_custom_catalog_and_cross_system_conflict(self):
        actions = {
            "prepare": {
                "title": "Enter",
                "system": "erp",
                "fields": ["invoice.id"],
                "complete": True,
            },
            "sign": {
                "title": "Sign",
                "system": "bank",
                "fields": ["transfer.id"],
                "complete": True,
            },
        }
        catalog = {
            "schema": "transition-catalog/1",
            "revision": "Ops_2",
            "regions": {"east": "East", "west": "West"},
            "systems": {"erp": "Payables", "bank": "Treasury"},
            "fields": {"invoice.id": "ID", "transfer.id": "ID"},
            "actions": actions,
            "conflicts": [["prepare", "sign"]],
            "roles": {"maker": _role(["prepare"]), "signer": _role(["sign"])},
            "duties": {
                "prepare": {
                    "title": "Payables desk",
                    "purpose": "Record claims",
                    "nationwide": False,
                    "needs": [{"action": "prepare", "fields": ["invoice.id"]}],
                    "optional": [],
                },
                "review": {
                    "title": "Treasury desk",
                    "purpose": "Approve claims",
                    "nationwide": False,
                    "needs": [{"action": "sign", "fields": ["transfer.id"]}],
                    "optional": [],
                },
            },
        }
        req = request(
            "Worker1",
            2,
            [post("P1", "prepare", "east", 0, 2), post("P2", "review", "west", 0, 2)],
            [
                source("A", "maker", "east", "group", "held", 0, 2),
                source("B", "signer", "west", "direct", "candidate", 0, 2),
            ],
            ["B"],
        )
        accepted = solve(req, catalog=catalog)
        self.assertEqual(accepted["status"], "optimal")
        self.assertEqual(accepted["catalog_revision"], "Ops_2")
        req["posts"][1]["region"] = req["sources"][1]["scope"] = "east"
        denied = solve(req, catalog=catalog)
        self.assertEqual(denied["reason"], "mandatory_conflict")
        self.assertEqual(denied["issues"][0]["conflicts"], [["prepare", "sign", "east"]])
        self.assertEqual(denied["issues"][0]["sources"], [])

    def test_version_digest_covers_exact_catalog_not_expansion(self):
        catalog = self.catalog
        before = deepcopy(catalog)
        result = solve(_one(), catalog=catalog)
        reference = hashlib.sha256(
            json.dumps(before, ensure_ascii=False, sort_keys=True, separators=(",", ":")).encode()
        ).hexdigest()
        self.assertEqual(result["catalog_sha256"], reference)
        self.assertEqual(digest(dict(reversed(list(catalog.items())))), reference)
        self.assertEqual(catalog, before)
        self.assertNotIn("paths", catalog["roles"]["orders"])
        catalog["duties"]["track"]["max_days"] -= 1
        self.assertNotEqual(digest(catalog), reference)

    def test_observed_field_growth_does_not_change_the_duty(self):
        self.catalog["actions"]["order_lookup"]["fields"].append("customer.phone")
        report = solve(_one(), catalog=self.catalog)
        self.assertEqual(report["reason"], "unsafe_bundle")
        issue = report["issues"][0]
        self.assertEqual(
            [report["atoms"][i] for i in issue["outside"]],
            [["order_lookup", "customer.phone", "east"]],
        )
        self.catalog["duties"]["track"]["optional"].append(
            {"action": "order_lookup", "fields": ["customer.phone"]}
        )
        plan = solve(_one(), catalog=self.catalog)["methods"]["plan"]
        self.assertEqual(plan["totals"]["optional"], 1)

    def test_a_dropped_field_remains_an_unmet_requirement(self):
        self.catalog["actions"]["order_lookup"]["fields"].remove("order_masked.phone")
        report = solve(_one(), catalog=self.catalog)
        self.assertEqual(report["reason"], "missing_coverage")
        self.assertEqual(
            [report["atoms"][i] for i in report["issues"][0]["atoms"]],
            [["order_lookup", "order_masked.phone", "east"]],
        )

    def test_unverified_required_or_optional_projection_defers_the_decision(self):
        for code in ("order_lookup", "order_summary"):
            with self.subTest(action=code):
                c = deepcopy(self.catalog)
                c["actions"][code]["complete"] = False
                report = solve(_one(), catalog=c)
                self.assertEqual(report["status"], "unknown")
                self.assertEqual(report["issues"][0]["posts"], ["D"])
                self.assertEqual(report["methods"], {})

    def test_multiple_nested_routes_are_evidence_for_one_grant(self):
        self.catalog["roles"].update(
            {
                "desk": _role(includes=["orders"]),
                "two_routes": _role(includes=["desk", "orders"]),
            }
        )
        expanded = validate_catalog(self.catalog)
        self.assertEqual(len(expanded["two_routes"]["paths"]), 2)
        report = solve(_one(role="two_routes"), catalog=self.catalog)
        self.assertEqual(len(report["source_atoms"]["A"]), 6)
        self.assertEqual(report["methods"]["plan"]["totals"]["duplicates"], 0)

    def test_incompatible_grants_are_safe_individually_but_not_together(self):
        c = self.catalog
        c["roles"]["left"] = _role(["pay_submit"], ["orders"])
        c["roles"]["right"] = _role(["pay_approve"], ["contacts"])
        for duty, op in (("submit", "pay_submit"), ("verify", "pay_approve")):
            row = next(r for r in c["duties"][duty]["needs"] if r["action"] == op)
            c["duties"]["identity"]["optional"].append(deepcopy(row))
        req = _one("left", "identity")
        req["sources"].append(source("B", "right", "east", "direct", "candidate", 0, 1))
        result = solve(req, catalog=c)
        self.assertEqual(result["reason"], "incompatible_candidates")
        self.assertEqual(result["issues"][0]["conflicts"], [["pay_submit", "pay_approve", "east"]])
        self.assertNotIn("plan", result["methods"])
        req["sources"].append(source("C", "contacts", "east", "direct", "candidate", 0, 1))
        self.assertEqual(
            solve(req, catalog=c)["methods"]["plan"]["periods"][0]["selected"], ["A", "C"]
        )

    def test_fixed_outside_identifies_only_offending_fixed_sources(self):
        req = _one(mode="fixed")
        req["sources"].append(source("B", "orders", "south", "group", "fixed", -10, 1))
        result = solve(req, catalog=self.catalog)
        self.assertEqual(result["reason"], "fixed_outside")
        self.assertEqual(result["issues"][0]["sources"], ["B"])
        self.assertEqual(result["issues"][0]["atoms"], result["source_atoms"]["B"])

    def test_bad_request_contract(self):
        valid = _one()
        invalid = [
            {"subject": "x/y"},
            {"subject": ""},
            {"subject": "Guest 01"},
            {"horizon": True},
            {"horizon": 367},
            {"horizon": 0},
            {"verified": 1},
            {"template": ["A", "A"]},
            {"template": ["unknown"]},
            {"unknown": 1},
            {"posts": valid["posts"] * 2},
            {"sources": valid["sources"] * 2},
            {"posts": valid["posts"] * 65},
            {"sources": valid["sources"] * 65},
            {"sources": [valid["sources"][0] | {"mode": "fixed"}], "template": ["A"]},
        ]
        for update in invalid:
            with self.subTest(key=next(iter(update))), self.assertRaises(ValueError):
                solve(valid | update, catalog=self.catalog)
        with self.assertRaises(ValueError):
            solve({k: v for k, v in valid.items() if k != "verified"}, catalog=self.catalog)

    def test_bad_row_contract(self):
        req = _one()
        for table, invalid in (
            ("posts", [{"id": "1"}, {"region": "all"}, {"duty": "ended"}, {"id": []}]),
            (
                "sources",
                [
                    {"role": "missing"},
                    {"scope": "home"},
                    {"mode": "new"},
                    {"via": "implicit"},
                    {"id": []},
                    {"mode": "held", "start": 1, "end": 2},
                ],
            ),
        ):
            for update in invalid + [
                {"end": False},
                {"start": 1.0},
                {"start": -36501},
                {"end": 36501},
                {"start": 1},
                {"end": -1},
                {"note": "x"},
            ]:
                record = req[table][0] | update
                with self.subTest(table=table, update=update), self.assertRaises(ValueError):
                    solve(req | {table: [record]}, catalog=self.catalog)

    def test_bad_catalog_contract(self):
        for path, value in (
            (("revision",), "rev 1"),
            (("schema",), "other"),
            (("regions",), {"all": "All"}),
            (("roles", "orders", "includes"), ["orders"]),
            (("roles", "orders", "includes"), ["service"]),
            (("roles", "orders", "actions"), ["order_lookup", "order_lookup"]),
            (("roles", "orders", "actions"), []),
            (("actions", "order_lookup", "fields"), ["bad.field"]),
            (("actions", "order_lookup", "complete"), 1),
            (("actions", "order_lookup", "system"), "unknown"),
            (("duties", "track", "purpose"), "hidden\nrow"),
            (("duties", "track", "max_days"), True),
            (("duties", "track", "max_days"), 0),
            (("duties", "track", "needs"), []),
            (("duties", "track", "optional"), self.catalog["duties"]["track"]["needs"]),
            (("conflicts",), [["pay_approve", "pay_submit"], ["pay_submit", "pay_approve"]]),
            (("conflicts",), [["pay_approve", "pay_approve"]]),
        ):
            changed = deepcopy(self.catalog)
            node = changed
            for part in path[:-1]:
                node = node[part]
            node[path[-1]] = value
            with self.subTest(path=path), self.assertRaises(ValueError):
                validate_catalog(changed)

    def test_inheritance_paths_are_bounded_before_expansion(self):
        previous = "orders"
        for n in range(8):
            left, right, both = f"L{n}", f"R{n}", f"Both{n}"
            self.catalog["roles"][left] = _role(includes=[previous])
            self.catalog["roles"][right] = _role(includes=[previous])
            self.catalog["roles"][both] = _role(includes=[left, right])
            previous = both
        with patch("accessrisk.transfer_catalog.expand_roles") as expand:
            with self.assertRaisesRegex(ValueError, "role_paths"):
                validate_catalog(self.catalog)
            expand.assert_not_called()


class TestTransferLimits(TestCase):
    def check_limit(self, req, expected, catalog=None):
        report = solve(req, catalog=catalog)
        self.assertEqual((report["status"], report["reason"]), ("limit", expected))
        self.assertEqual(report["methods"], {})

    def test_parallel_source_limit(self):
        req = _one()
        req["sources"] = [req["sources"][0] | {"id": f"S{i}"} for i in range(17)]
        self.check_limit(req, "source_limit")

    def test_period_limit(self):
        req = _one() | {
            "horizon": 129,
            "posts": [post(f"P{i}", "track", "east", 2 * i + 1, 2 * i + 2) for i in range(64)],
        }
        self.check_limit(req, "period_limit")

    def test_subset_limit_has_no_partial_draft(self):
        with patch.object(transfer_plan, "MAX_SUBSETS", 4):
            self.check_limit(requests()["support"], "subset_limit")

    def test_transition_limit_does_not_claim_infeasibility(self):
        req = request(
            "P1",
            2,
            [post("M", "track", "east", 0, 1), post("N", "track", "east", 1, 2)],
            [source(f"S{i}", "orders", "east", "direct", "candidate", 0, 2) for i in range(10)],
            [],
        )
        self.check_limit(req, "edge_limit")

    def test_atom_and_evidence_limits(self):
        c = default_catalog()
        c["fields"]["extra.item"] = "Supplement"
        for action in c["actions"].values():
            action["fields"] = list(c["fields"])
        codes = [code for code, row in c["actions"].items() if row["complete"]]
        c["roles"]["big"] = _role(codes)
        req = _one("big", scope="all", mode="fixed")
        self.check_limit(req, "atom_limit", c)
        c["roles"]["big"] = _role(codes[:4])
        req["sources"] = [req["sources"][0] | {"id": f"G{i}"} for i in range(64)]
        self.check_limit(req, "evidence_limit", c)
