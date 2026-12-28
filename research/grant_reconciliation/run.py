"""Reconcile a continuing duty against the recorded PostgreSQL experiment, offline."""

from __future__ import annotations

import argparse
import hashlib
import json
import sys
from pathlib import Path

HERE = Path(__file__).resolve().parent
ROOT = HERE.parents[1]
sys.path.insert(0, str(ROOT / "src"))

from accessrisk import pg_grant_acceptance as pg
from accessrisk.grant_reconciliation import PROBE_FIELDS, reconcile
from accessrisk.schedule_explanation import explain

SNAPSHOT = ROOT / "web/grant-acceptance-data.js"
# The recorded run identified in project-docs/PG_GRANT_ACCEPTANCE.md.
RECORDED = "a8847dc31c10d2630ad51f46393a93d45e35cd92184a6abb6df8dcc520fc2fe9"
OUTPUT = HERE / "results.json"
DUTIES = [{"duty": "track", "region": "east"}]
PATH_IDS = {"direct": 1, "group": 2}


def recorded(raw):
    """Only adapt the documented, complete experiment. Never execute the JS wrapper."""
    if hashlib.sha256(raw).hexdigest() != RECORDED:
        raise ValueError("Unrecognized PostgreSQL experiment")
    return json.loads(raw.removeprefix(b"window.GRANT_ACCEPTANCE = ").removesuffix(b";\n"))


def inputs(data, step, row):
    # The expected membership comes from the experiment design. The measured
    # membership comes separately from the reader's role checks at each step.
    assignment = {
        "subject": "E101",
        "point": step.key,
        "duties": DUTIES,
        "paths": {
            "direct": None if step.key in ("residual", "revoked") else PATH_IDS["direct"],
            "group": PATH_IDS["group"] if step.key in ("inherited", "residual") else None,
        },
    }
    observation = {
        **{k: data[k] for k in ("subject", "action", "asset", "regions", "columns")},
        "point": row["id"],
        "paths": {k: i if row[k + "_path"] else None for k, i in PATH_IDS.items()},
        "probe": {k: row[k] for k in PROBE_FIELDS},
    }
    return assignment, observation


def _visible(row):
    return {
        (region, column)
        for region, cells in zip(pg.REGIONS, row["cells"], strict=True)
        for column, state in zip(pg.COLUMNS, cells, strict=True)
        if state == "visible"
    }


def _ordered(cells):
    return [[r, c] for r in pg.REGIONS for c in pg.COLUMNS if (r, c) in cells]


def _interaction(visible, cases):
    direct, group = visible["matched"], visible["residual"]
    both, neither = visible["inherited"], visible["revoked"]
    if neither:
        raise ValueError("Unexpected background access")

    def changes(key, old, new):
        return set(map(tuple, cases[new][key])) - set(map(tuple, cases[old][key]))

    return {
        "direct": len(direct),
        "group": len(group),
        "neither": len(neither),
        "overlap": len(direct & group),
        "union": len(direct | group),
        "both": len(both),
        "only_together": _ordered(both - (direct | group)),
        "only_separate": _ordered((direct | group) - both),
        "inherited_to_residual": {
            "visibility_lost": len(both - group),
            "new_missing": _ordered(changes("missing", "inherited", "residual")),
            "extra_removed": _ordered(changes("extra", "residual", "inherited")),
        },
    }


def _model():
    """A deliberately lossy mapping on separate subjects. No matching DB evidence."""
    anchor = "2026-12-13"
    rows = []
    for subject in ("P001", "P002"):
        answer = explain(HERE / "fixtures", subject, 2, as_of=anchor)
        if answer["status"] != "protected":
            raise ValueError("Expected a protected group")
        plan = answer["original"]["recommended"]
        rows.append(
            {
                "subject": subject,
                "reason": answer["reason"],
                **{
                    k: plan[k]
                    for k in ("remove", "keep", "lost_item_days", "outside_removed_item_days")
                },
            }
        )
    return {"as_of": anchor, "projected_role": "orders", "scope": "east", "cases": rows}


def study():
    pg.check_approval()
    with SNAPSHOT.open("rb") as stream:
        data = recorded(stream.read(16 * 1024))
    rows, visible = {}, {}
    for step, row in zip(pg.SCENARIOS, data["cases"], strict=True):
        assignment, observation = inputs(data, step, row)
        result = reconcile(assignment, observation)
        if result["status"] == "unverified":
            raise ValueError("Recorded observation could not be bound")
        rows[step.key] = {
            "id": step.key,
            "original_expected": row["expected"],
            "original_passed": row["passed"],
            "paths": assignment["paths"],
            **result,
        }
        visible[step.key] = _visible(row)
    cases = list(rows.values())
    return {
        "schema": "grant-reconciliation/1",
        "input_sha256": RECORDED,
        **{k: data[k] for k in ("synthetic", "postgres", "subject", "asset", "action")},
        "duties": DUTIES,
        "paths": PATH_IDS,
        "cases": cases,
        "totals": {
            "cases": len(cases),
            "cells": len(cases) * len(pg.REGIONS) * len(pg.COLUMNS),
            "match": sum(c["status"] == "match" for c in cases),
            **{k: sum(c["counts"][k] for c in cases) for k in cases[0]["counts"]},
        },
        "interaction": _interaction(visible, rows),
        "model": _model(),
    }


def main():
    parser = argparse.ArgumentParser(description=__doc__, allow_abbrev=False)
    mode = parser.add_mutually_exclusive_group()
    mode.add_argument("--check", action="store_true")
    mode.add_argument("--case", choices=[s.key for s in pg.SCENARIOS])
    args = parser.parse_args()
    result = study()
    if args.case:
        row = next(case for case in result["cases"] if case["id"] == args.case)
        print(json.dumps(row, sort_keys=True, indent=2))
        return
    data = (json.dumps(result, sort_keys=True, separators=(",", ":")) + "\n").encode()
    if args.check:
        if data != OUTPUT.read_bytes():
            raise SystemExit("Reconciliation snapshot differs")
        print("Duty reconciliation verified", result["totals"])
    else:
        sys.stdout.buffer.write(data)


if __name__ == "__main__":
    main()
