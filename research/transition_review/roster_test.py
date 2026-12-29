"""Bounded batch exercise and silent export-loss checks. All data is fictional."""

import argparse
import json
import sys
from collections import Counter
from pathlib import Path
from tempfile import TemporaryDirectory

ROOT = Path(__file__).resolve().parents[2]
sys.path[:0] = [str(ROOT / "src"), str(ROOT)]
from research.transition_review.office import (
    MAX_SUBJECTS,
    SHEETS,
    USAGE,
    as_csv,
    issue,
    parse,
    require,
    review,
    sample,
    worklist,
    write_new,
)
from research.transition_review.run import render


def repeat(directory, n):
    base = sample()
    columns = SHEETS | {"activity": USAGE}
    seed = {k: list(parse(base[k + ".csv"], k, header)) for k, header in columns.items()}
    copies = {k: [] for k in columns}
    expected = []
    for i in range(n):
        case = seed["staff"][i % len(seed["staff"])]["subject"]
        code = f"U{i:04}"
        expected.append(case)
        for key in columns:
            for row in seed[key]:
                if row["subject"] == case:
                    copies[key].append([code, *list(row.values())[1:]])
    files = {key + ".csv": as_csv(columns[key], rows) for key, rows in copies.items()}
    files["catalog.json"] = base["catalog.json"]
    write_new(directory, files)
    issue(directory, "2026-12-13", {name: len(copies[name]) for name in SHEETS})
    return expected


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--size", type=int, default=MAX_SUBJECTS)
    args = parser.parse_args()
    if not 1 <= args.size <= MAX_SUBJECTS:
        parser.error(f"size must be 1..{MAX_SUBJECTS}")
    with TemporaryDirectory() as root:
        seed = Path(root) / "seed"
        write_new(seed, sample())
        control = review(seed)
        directory = Path(root) / "roster"
        expected = repeat(directory, args.size)
        bundle = review(directory)
        fields = ["status", "reason", "methods", "periods", "usage", "atoms", "source_atoms"]
        for i, (case, row) in enumerate(zip(expected, bundle["cases"], strict=True)):
            ref = next(c for c in control["cases"] if c["subject"] == case)
            require(
                row["subject"] == f"U{i:04}" and all(row[f] == ref[f] for f in fields),
                "Unexpected cross-subject change",
            )
        out = Path(root) / "report"
        write_new(out, render(bundle))
        rejected = 0
        for name in SHEETS:
            path = seed / (name + ".csv")
            data = path.read_text()
            lines = data.splitlines(keepends=True)
            for index in range(1, len(lines)):
                path.write_text("".join(lines[:index] + lines[index + 1 :]))
                try:
                    review(seed)
                except ValueError as err:
                    if "original export" not in str(err):
                        raise
                    rejected += 1
                else:
                    raise RuntimeError("Lost row accepted")
            path.write_text(data)
        require(rejected == 43, "Fixture size changed")
        result = {
            "roster": args.size,
            "results": Counter(c["status"] for c in bundle["cases"]),
            "worklist": Counter(r[3] for r in worklist(bundle)),
            "rejected_one_row_omissions": rejected,
            "bytes": {p.name: p.stat().st_size for p in out.iterdir()},
        }
        print(json.dumps(result, sort_keys=True))


if __name__ == "__main__":
    main()
