"""Exhaust synthetic row, column and duty sets. No database or saved measurements."""

import argparse
import json
import sys
from itertools import product
from math import comb
from pathlib import Path

if __name__ == "__main__":
    sys.path.insert(0, str(Path(__file__).resolve().parents[2] / "src"))

from accessrisk.grant_reconciliation import reconcile
from accessrisk.pg_grant_acceptance import decode

# The generator is independent of the policy and the saved reader matrix.
AREAS = ("east", "south", "west", "north")
FIELDS = ("order_id", "region", "phone", "state", "case_status", "service")
COLUMNS = (*FIELDS, "control_only")


def _probe(visible, columns, bad=()):
    flags = ["t" if name in columns else "f" for name in COLUMNS]
    lines = ["reader|t|f|f|t|" + "|".join(flags)]
    for i, area in enumerate(AREAS):
        for j, column in enumerate(COLUMNS):
            if column not in columns:
                status = "42501 0"
            elif area not in visible:
                status = "00000 0"
            else:
                token = "mismatch" if area in bad else "verified"
                lines.append(token if column == "phone" else "seen")
                status = "00000 1"
            lines.append(f"cell {i} {j} {status}")
    return decode("\n".join([*lines, "finished"]))


def assignment(areas):
    return {
        "subject": "P614",
        "point": "run_15.phase_8",
        "paths": {"direct": None, "group": 91},
        "duties": [{"duty": "track", "region": region} for region in areas],
    }


def observation(visible=("west",), columns=FIELDS, bad=()):
    visible, columns, bad = map(set, (visible, columns, bad))
    if not (bad <= visible <= set(AREAS) and {"region"} <= columns <= set(COLUMNS)) or (
        bad and "phone" not in columns
    ):
        raise ValueError("Invalid synthetic projection")
    return {
        "subject": "P614",
        "point": "run_15.phase_8",
        "paths": {"direct": None, "group": 91},
        "action": "order_lookup",
        "asset": "order_masked",
        "columns": list(COLUMNS),
        "regions": list(AREAS),
        "probe": _probe(visible, columns, bad),
    }


def _subsets(names):
    for mask in range(1 << len(names)):
        yield {name for i, name in enumerate(names) if mask & (1 << i)}


def _reference(required, visible, columns):
    """Compute expected cells directly from the two Cartesian products."""
    missing = required - visible
    denied = {item for item in missing if item[1] not in columns}

    def ordered(cells):
        return [[r, c] for r, c in product(AREAS, COLUMNS) if (r, c) in cells]

    return {
        "status": "match" if visible == required else "mismatch",
        "missing": ordered(missing),
        "extra": ordered(visible - required),
        "bad_mask": [],
        "counts": {
            "required": len(required),
            "visible": len(visible),
            "extra": len(visible - required),
            "missing": len(missing),
            "denied": 4 * (7 - len(columns)),
            "filtered": 4 * len(columns) - len(visible),
            "missing_denied": len(denied),
            "missing_filtered": len(missing - denied),
            "bad_mask": 0,
        },
    }


def measure():
    """Check every report against a reference independent of the reconciliation policy."""
    duties = [(set(product(s, FIELDS)), assignment(s)) for s in _subsets(AREAS) if s]
    selectors = [name for name in COLUMNS if name != "region"]
    probes = checked = matches = same = 0
    for subset in _subsets(selectors):
        columns = subset | {"region"}
        for rows in _subsets(AREAS):
            probe = observation(rows, columns)
            probes += 1
            visible = set(product(rows, columns))
            for required, jobs in duties:
                result = reconcile(jobs, probe)
                if result != _reference(required, visible, columns):
                    raise ValueError("Cell reconciliation disagrees with the independent grid")
                checked += 1
                matches += result["status"] == "match"
                same += len(visible) == len(required)
    return {
        "synthetic": True,
        "database_queries": 0,
        "duty": "track",
        "projection": "order_masked",
        "selector": "region",
        "mask": "verified_when_visible",
        "duty_sets": len(duties),
        "row_sets": 1 << len(AREAS),
        "column_sets": 1 << len(selectors),
        "probes": probes,
        "comparisons": checked,
        "same_count": same,
        "match": matches,
        "same_count_mismatch": same - matches,
    }


def check(data):
    # k duty regions require 6k cells. With r visible rows and c readable
    # columns, one of which is the selector, the count is rc.
    same = sum(
        comb(4, k) * comb(4, r) * comb(6, c - 1)
        for k, r, c in product(range(1, 5), range(5), range(1, 8))
        if 6 * k == r * c
    )
    expected = {
        "probes": 16 * 64,
        "comparisons": 15 * 16 * 64,
        "same_count": same,
        "match": 15,
        "same_count_mismatch": same - 15,
    }
    if any(data[k] != v for k, v in expected.items()):
        raise ValueError("Grid disagrees with independent combinatorial counts")


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__, allow_abbrev=False)
    parser.add_argument("--check", action="store_true", help="Also verify combinatorial counts")
    args = parser.parse_args()
    findings = measure()
    if args.check:
        check(findings)
    print(json.dumps(findings, sort_keys=True, indent=2))
