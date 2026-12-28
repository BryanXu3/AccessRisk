"""Check the saved cell evidence, or repeat it in a disposable local PostgreSQL 17 cluster."""

from __future__ import annotations

import argparse
import json
import re
import sys
from collections import Counter
from pathlib import Path

HERE = Path(__file__).resolve().parent
ROOT = HERE.parents[2]
sys.path[:0] = [str(ROOT / "src"), str(ROOT)]

from accessrisk.grant_reconciliation import reconcile
from accessrisk.pg_grant_acceptance import decode
from research.grant_reconciliation import enumerate_cells as grid

RESULTS = HERE / "results.json"
COLUMNS = tuple(name for name in grid.COLUMNS if name != "region")
WIDTH = len(grid.AREAS) * len(grid.COLUMNS)
SIZE = 2 ** (len(COLUMNS) + len(grid.AREAS))


def require(ok, error):
    if not ok:
        raise ValueError(error)


def settings(code):
    require(type(code) is int and 0 <= code < SIZE, "Unknown policy setting")
    rows = [name for i, name in enumerate(grid.AREAS) if (code >> i) & 1]
    fields = ["region", *(name for i, name in enumerate(COLUMNS, 4) if (code >> i) & 1)]
    return rows, fields


def marker(probe):
    symbols = {"denied": "D", "filtered": "F", "visible": "V"}
    return "".join(symbols[state] for row in probe["cells"] for state in row)


def expected(code):
    rows, fields = settings(code)
    return grid.observation(rows, fields)["probe"]


def replay(code, cells):
    """Recover the observed statuses in canonical row order. No identifier leaves the fixture."""
    require(type(cells) is str and len(cells) == WIDTH, "Missing observation")
    require(marker(expected(code)) == cells, f"Unexpected reader result for configuration {code}")
    labels = {"D": "denied", "F": "filtered", "V": "visible"}
    split = len(grid.COLUMNS)
    matrix = [[labels[s] for s in cells[n : n + split]] for n in range(0, WIDTH, split)]
    # The writer only accepts a visible phone cell after checking its suffix.
    # A missing permission is independently observed as SQLSTATE 42501.
    return {
        "subject": "P614",
        "point": f"grid_{code}",
        "paths": {"direct": None, "group": 91},
        "action": "order_lookup",
        "asset": "order_masked",
        "columns": list(grid.COLUMNS),
        "regions": list(grid.AREAS),
        "probe": {
            "direct_path": False,
            "group_path": True,
            "table_select": False,
            "column_select": [v != "denied" for v in matrix[0]],
            "mask": [
                "verified" if row[grid.COLUMNS.index("phone")] == "visible" else "unobserved"
                for row in matrix
            ],
            "cells": matrix,
        },
    }


def measured(version, raw):
    """Compare both the ACL header and each probe (including the exact phone suffix)."""
    require(len(raw) == SIZE, "Incomplete sweep")
    cells = []
    for i, source in enumerate(raw):
        probe = decode(source)
        require(probe == expected(i), f"Database and fixture differ for configuration {i}")
        cells.append(marker(probe))
    return {
        "schema": "accessrisk/pg-grid-1",
        "postgres": version,
        "synthetic": True,
        "regions": list(grid.AREAS),
        "columns": list(grid.COLUMNS),
        "selection_bits": [*grid.AREAS, *COLUMNS],
        "statements": ["direct", "prepared"],
        "cells": cells,
        "totals": analyze(cells),
    }


def question(point, regions):
    person = grid.assignment(regions)
    person["point"] = point["point"]
    return reconcile(person, point)


def analyze(cells):
    """Count jobs separately from measurements. The same observation answers fifteen questions."""
    require(type(cells) is list and len(cells) == SIZE, "Incomplete grid")
    groups = [
        tuple(a for a in grid.AREAS if a in area) for area in grid._subsets(grid.AREAS) if area
    ]
    tally = Counter()
    assessed = equal = exact = 0
    gap_sizes = Counter()
    for number, sample in enumerate(cells):
        evidence = replay(number, sample)
        tally.update(sample)
        for group in groups:
            result = question(evidence, group)
            require(result["status"] != "unverified", "Observation could not be bound")
            counts = result["counts"]
            require(sample.count("V") == counts["visible"], "Inconsistent visible cell count")
            assessed += 1
            exact += result["status"] == "match"
            if counts["visible"] == counts["required"]:
                equal += 1
                gap_sizes[counts["missing"]] += 1
                require(counts["missing"] == counts["extra"], "Inconsistent differences")
    result = {
        "probes": SIZE,
        "comparisons": assessed,
        "same_count": equal,
        "match": exact,
        "same_count_mismatch": equal - exact,
    }
    grid.check(result)
    return {
        **result,
        "duty_sets": len(groups),
        "probes_per_setting": WIDTH,
        "statements_per_reader": SIZE * WIDTH,
        "metadata_checks_per_reader": SIZE,
        "per_reader": {"visible": tally["V"], "denied": tally["D"], "filtered": tally["F"]},
        "same_count_by_missing": {str(k): gap_sizes[k] for k in sorted(gap_sizes)},
    }


def verify(snapshot):
    require(
        type(snapshot) is dict
        and isinstance(snapshot.get("postgres"), str)
        and re.fullmatch(r"17\.[0-9]+", snapshot["postgres"]),
        "Expected PostgreSQL 17",
    )
    require("cells" in snapshot, "No observations")
    expected = {
        "schema": "accessrisk/pg-grid-1",
        "postgres": snapshot["postgres"],
        "synthetic": True,
        "regions": list(grid.AREAS),
        "columns": list(grid.COLUMNS),
        "selection_bits": [*grid.AREAS, *COLUMNS],
        "statements": ["direct", "prepared"],
        "cells": snapshot["cells"],
        "totals": analyze(snapshot["cells"]),
    }
    require(encode(snapshot) == encode(expected), "Metadata or counts differ")


def encode(snapshot):
    return (
        json.dumps(snapshot, ensure_ascii=True, sort_keys=True, separators=(",", ":")) + "\n"
    ).encode()


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "--postgres-bin", type=Path, help="trusted PostgreSQL 17 binaries for a new local cluster"
    )
    mode = parser.add_mutually_exclusive_group(required=True)
    mode.add_argument("--check", action="store_true", help="compare the complete snapshot")
    mode.add_argument(
        "--print", dest="output", action="store_true", help="write the complete result to stdout"
    )
    mode.add_argument(
        "--case",
        nargs=2,
        metavar=("SETTING", "REGIONS"),
        help="0–1023 and comma-separated work regions",
    )
    args = parser.parse_args()
    if args.postgres_bin:
        from research.grant_reconciliation.database.live import baseline, run_grid

        prior = baseline(args.postgres_bin)
        version, observed = run_grid(args.postgres_bin)
        require(version == prior, "PostgreSQL version changed")
        report = measured(version, observed)
        label = "Live"
    else:
        report = json.loads(RESULTS.read_bytes())
        verify(report)
        label = "Saved"
    if args.output:
        sys.stdout.buffer.write(encode(report))
    elif args.case:
        code, areas = args.case
        regions = areas.split(",")
        if (
            not re.fullmatch("[0-9]{1,4}", code)
            or int(code) >= SIZE
            or not set(regions) <= set(grid.AREAS)
            or len(regions) != len(set(regions))
        ):
            parser.error("Use one configuration number and distinct region names")
        point = replay(int(code), report["cells"][int(code)])
        print(json.dumps(question(point, regions), sort_keys=True))
    else:
        require(
            encode(report) == RESULTS.read_bytes(),
            "Snapshot differs. Compare patch versions before updating.",
        )
        print(label, "PostgreSQL", report["postgres"], json.dumps(report["totals"], sort_keys=True))


if __name__ == "__main__":
    main()
