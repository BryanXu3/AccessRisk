"""Render only the fixed fictional roster. No local user input is accepted."""

from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
sys.path[:0] = [str(ROOT / "src"), str(ROOT)]

from accessrisk.enterprise_fixture import AS_OF
from accessrisk.transfer_catalog import validate_catalog
from accessrisk.transfer_plan import SCHEMA, default_catalog, solve
from research.role_transition.fixtures import cases

OUTPUT = ROOT / "web/transition-data.js"


def summarize(reports):
    comparable = [r for r in reports if r["status"] == "optimal"]
    totals = {}
    for key in ("unchanged", "stack", "replace", "greedy", "plan"):
        rows = [r["methods"][key]["totals"] for r in comparable if key in r["methods"]]
        if rows:
            totals[key] = {
                "subjects": len(rows),
                **{metric: sum(row[metric] for row in rows) for metric in rows[0]},
            }
    return {
        "cases": len(reports),
        "optimal": len(comparable),
        "infeasible": sum(r["status"] == "infeasible" for r in reports),
        "unknown": sum(r["status"] == "unknown" for r in reports),
        "limit": sum(r["status"] == "limit" for r in reports),
        "subject_days": sum(r["request"]["horizon"] for r in comparable),
        "methods": totals,
    }


def build():
    catalog = default_catalog()
    reports = [row | solve(row["request"], catalog=catalog) for row in cases()]
    return {
        "schema": SCHEMA,
        "as_of": AS_OF.isoformat(),
        "catalog": catalog | {"roles": validate_catalog(catalog)},
        "cases": reports,
        "summary": summarize(reports),
    }


def encode(data):
    payload = json.dumps(data, ensure_ascii=False, allow_nan=False, separators=(",", ":"))
    return ("window.TRANSITION_DATA=" + payload.replace("<", "\\u003c") + ";\n").encode()


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--check", action="store_true", help="compare the published bytes")
    args = parser.parse_args()
    data = build()
    result = encode(data)
    if args.check:
        if result != OUTPUT.read_bytes():
            raise SystemExit("Published transition data differ")
        print(json.dumps(data["summary"], sort_keys=True))
    else:
        sys.stdout.buffer.write(result)


if __name__ == "__main__":
    main()
