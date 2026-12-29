"""Offline reproduction, sensitivity of the independent reference, and input boundaries."""

from __future__ import annotations

import json
import subprocess
import sys
from copy import deepcopy
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest import TestCase

from accessrisk.transfer_plan import default_catalog, solve
from research.role_transition import build_web, run
from research.role_transition.oracle import verify
from research.role_transition.study import requests, study

ROOT = Path(__file__).resolve().parents[1]


def _cli(*args):
    return subprocess.run(
        [sys.executable, "-ISB", ROOT / "research/role_transition/run.py", *args],
        cwd=ROOT,
        capture_output=True,
        timeout=10,
        check=False,
    )


class TestTransitionStudy(TestCase):
    def test_study_matches_fixed_results_and_reference_grid(self):
        result = study()
        self.assertEqual(run.encode(result), run.OUTPUT.read_bytes())
        a, b = result["service_grid"], result["funds_grid"]
        self.assertEqual((a["settings"], b["settings"]), (324, 72))
        self.assertEqual((a["reasons"]["covered"], b["reasons"]["covered"]), (258, 34))
        self.assertEqual(a["comparisons"]["greedy_dead_end"], 38)
        self.assertEqual(a["comparisons"]["fewer_edits_at_equal_exposure"], 5)
        self.assertEqual(sum(x["comparisons"]["subsets"] for x in (a, b)), 14436)
        self.assertEqual(sum(x["comparisons"]["feasible_calendars"] for x in (a, b)), 15774)

    def test_web_data_equal_recomputation_including_infeasible_and_unknown_cases(self):
        data = build_web.build()
        self.assertEqual(build_web.OUTPUT.read_bytes(), build_web.encode(data))
        self.assertLess(len(build_web.encode(data)), 100 * 1024)
        self.assertEqual(
            [r["id"] for r in data["cases"]],
            ["handover", "support", "rotation", "blocked", "backup", "choice", "gap"],
        )
        summary = data["summary"]
        self.assertEqual((summary["optimal"], summary["infeasible"], summary["unknown"]), (5, 1, 1))
        self.assertEqual(summary["subject_days"], 51)
        self.assertEqual(summary["methods"]["stack"]["outside"], 256)
        self.assertEqual(summary["methods"]["replace"]["missing"], 161)
        self.assertEqual(summary["methods"]["plan"]["changes"], 15)
        for method in summary["methods"].values():
            self.assertEqual(method["subjects"], 5)
        for report in data["cases"]:
            verify(report["request"], report)

    def test_reference_detects_substituted_fields_totals_and_calendar(self):
        req = requests()["handover"]
        original = solve(req)
        for key in ("atom", "evidence", "calendar", "total"):
            report = deepcopy(original)
            plan = report["methods"]["plan"]
            if key == "atom":
                report["atoms"][0][2] = "north"
            if key == "evidence":
                plan["periods"][0]["duplicates"] = []
            if key == "calendar":
                plan["periods"][1]["selected"] = ["G1"]
            if key == "total":
                plan["totals"]["changes"] -= 1
            with self.subTest(key=key), self.assertRaisesRegex(ValueError, "Independent calendar"):
                verify(req, report)

    def test_check_and_example_work_under_isolated_python(self):
        checked = _cli("--check")
        self.assertEqual(checked.returncode, 0, checked.stderr)
        self.assertEqual(json.loads(checked.stdout)["service_grid"]["settings"], 324)
        sample = _cli("--case", "reopen")
        self.assertEqual(sample.returncode, 0, sample.stderr)
        self.assertEqual(json.loads(sample.stdout)["reason"], "held_would_reopen")

    def test_read_only_cli_round_trip_with_and_without_a_custom_catalog(self):
        with TemporaryDirectory() as tmp:
            req, cat = Path(tmp) / "request.json", Path(tmp) / "catalog.json"
            req.write_bytes(_cli("--request", "rotation").stdout)
            c = json.loads(_cli("--default-catalog").stdout)
            self.assertEqual(c, default_catalog())
            c["revision"] = "demo-2"
            cat.write_text(json.dumps(c))
            before = {p.name: p.read_bytes() for p in Path(tmp).iterdir()}
            default = _cli("--input", req)
            custom = _cli("--input", req, "--catalog", cat)
            self.assertEqual(default.stdout, _cli("--case", "rotation").stdout)
            self.assertEqual(custom.returncode, 0, custom.stderr)
            self.assertEqual(json.loads(custom.stdout)["catalog_revision"], "demo-2")
            self.assertEqual(
                json.loads(custom.stdout)["methods"], json.loads(default.stdout)["methods"]
            )
            self.assertEqual(before, {p.name: p.read_bytes() for p in Path(tmp).iterdir()})

    def test_json_input_rejects_malformed_duplicate_nonfinite_and_large_data(self):
        invalid = (
            b"",
            b"\xff",
            b'{"a":{"value":0,"value":1}}',
            b'{"x": NaN}',
            b"3.14",
            b"[1] trailing",
            b"[" * 2000 + b"]" * 2000,
            b" " * run.MAX_BYTES + b"0",
        )
        with TemporaryDirectory() as tmp:
            path = Path(tmp) / "record.json"
            for n, data in enumerate(invalid):
                path.write_bytes(data)
                with self.subTest(index=n), self.assertRaises(ValueError):
                    run.read_json(path)
            path.write_bytes(b"{}")
            link = Path(tmp) / "alias.json"
            link.symlink_to(path)
            for wrong in (link, Path(tmp), Path(tmp) / "missing.json"):
                with self.assertRaises(ValueError):
                    run.read_json(wrong)

    def test_null_catalog_cannot_fall_back_to_retail(self):
        with TemporaryDirectory() as tmp:
            req, cat = Path(tmp) / "test.json", Path(tmp) / "empty.json"
            req.write_text(json.dumps(requests()["support"]))
            cat.write_text("null")
            result = _cli("--input", req, "--catalog", cat)
            self.assertEqual(result.returncode, 2)
            self.assertFalse(result.stdout)
            self.assertNotIn(str(tmp).encode(), result.stderr)

    def test_cli_errors_do_not_repeat_input_cells_or_paths(self):
        with TemporaryDirectory() as tmp:
            req = Path(tmp) / "PRIVATE.json"
            req.write_text(json.dumps(requests()["support"] | {"subject": "PRIVATE VALUE"}))
            for cmd in (("--input", req), ("--case", "PRIVATE"), ("--catalog", req)):
                result = _cli(*cmd)
                self.assertEqual(result.returncode, 2)
                self.assertFalse(result.stdout)
                self.assertNotIn(b"PRIVATE", result.stderr)
                self.assertNotIn(str(tmp).encode(), result.stderr)
