"""Read the pinned IAM-UEBA v1 deposit locally and rebuild aggregate replay evidence."""

import argparse
import csv
import hashlib
import json
import sys
from collections import Counter, defaultdict
from datetime import datetime, timedelta
from itertools import product
from pathlib import Path
from typing import NamedTuple

from accessrisk.iam_map import COLUMNS, MD5, RAW, ROW_COUNT
from accessrisk.iam_replay import GAPS, Branch, Outcome, evaluate, score

ROOT = Path(__file__).resolve().parents[1]
OUTPUT = ROOT / "web/iam-replay-data.js"
SHA256 = "946d31b5398f9e48d217614c012e97205c3924def62cf93d82a69796c2162576"
DELTAS = (0, 1, 30, 300)
OFFSETS = (-1, 0, 1)
ACTIONS = {f"{op}_{kind}" for kind in ("role", "group", "app") for op in ("assign", "unassign")}


class Probe(NamedTuple):
    user: str
    target: str
    other: str
    anchor: int
    at: int
    result: str | Outcome


def _second(text: str) -> int:
    # Source timestamps have no zone. Use differences on the naive source clock.
    return (datetime.fromisoformat(text) - datetime(1970, 1, 1)) // timedelta(seconds=1)


def read_iam(path: Path):
    sha = hashlib.sha256()
    md5 = hashlib.md5(usedforsecurity=False)

    def lines(stream):
        for line in stream:
            sha.update(line)
            md5.update(line)
            yield line.decode("utf-8")

    users = defaultdict(dict)
    last = ""
    rows = 0
    with path.open("rb") as stream:
        reader = csv.reader(lines(stream), strict=True)
        if next(reader, None) != COLUMNS:
            raise ValueError("Unexpected IAM-UEBA CSV schema")
        for rows, row in enumerate(reader, 1):
            if len(row) != len(COLUMNS):
                raise ValueError("Unexpected IAM-UEBA row width")
            last = max(last, row[1])
            if row[5] in ACTIONS:
                subject, obj = row[6], sys.intern(row[7])
                users[subject].setdefault(obj, []).append(
                    (_second(row[1]), row[5].startswith("assign_"))
                )
        size = stream.tell()
    if sha.hexdigest() != SHA256 or md5.hexdigest() != MD5 or rows != ROW_COUNT:
        raise ValueError("IAM-UEBA v1 SHA-256, MD5 or record count mismatch")
    source = {
        "dataset": "IAM-UEBA v1",
        "url": "https://zenodo.org/records/22871318",
        "authors": "V. J. Mayor Gallego, R. M. Estepa Alonso, A. J. Estepa Alonso & J. E. Diaz-Verdejo (2026)",
        "license": "CC BY 4.0",
        "license_url": "https://creativecommons.org/licenses/by/4.0/",
        "sha256": sha.hexdigest(),
        "md5": md5.hexdigest(),
        "rows": rows,
        "bytes": size,
    }
    return source, users, _second(last)


def _resolved(probes: list[Probe]) -> dict:
    cases = [
        p
        for p in probes
        if isinstance(p.result, Outcome)
        and p.result.bounds == "unknown"
        and p.result.exact == p.result.shared != "unknown"
    ]
    return {
        "queries": len(cases),
        "subjects": len({p.user for p in cases}),
        "pairs": len({(p.user, tuple(sorted((p.target, p.other)))) for p in cases}),
        "anchors": len({(p.user, p.target, p.anchor) for p in cases}),
    }


def _cell(paths: int, delta: int, probes: list[Probe]) -> dict:
    counts = Counter(p.result for p in probes)
    left, right = counts.pop("left", 0), counts.pop("right", 0)
    valid = [p for p in probes if isinstance(p.result, Outcome)]
    subjects = Counter(p.user for p in valid)
    unique = {(p.user, tuple(sorted((p.target, p.other))), p.at) for p in valid}
    return {
        "paths": paths,
        "delta_s": delta,
        "candidates": len(probes),
        "left": left,
        "right": right,
        "subjects": len(subjects),
        "max_per_subject": max(subjects.values(), default=0),
        "relations": len({(p.user, p.target) for p in valid}),
        "anchors": len({(p.user, p.target, p.anchor) for p in valid}),
        "unique_queries": len(unique),
        "resolved": _resolved(valid),
        **score(counts),
    }


def _matches_example(branches: tuple[Branch, ...], anchor: int) -> bool:
    for i, branch in enumerate(branches):
        before = [(t, v) for t, v in branch.changes if t < anchor - 2]
        if not before or {v for t, v in before if t == before[-1][0]} != {True}:
            return False
        near = [(t, v) for t, v in branch.changes if abs(t - anchor) <= 2]
        if near != ([(anchor, False)] if i == 0 else []):
            return False
    return True


def _examples(matches) -> list[dict]:
    examples = []
    for paths in (1, 2):
        probes = matches[paths]
        rows = []
        for offset in OFFSETS:
            results = {p.result for p in probes if p.at - p.anchor == offset}
            if results:
                if len(results) != 1:
                    raise ValueError("Inconsistent results for the same abstract pattern")
                rows.append({"offset_s": offset, **results.pop()._asdict()})
        examples.append(
            {
                "paths": paths,
                "delta_s": 1,
                "action": "revoke",
                "anchor_s": 0,
                "initial": ["granted"] * paths,
                "matches": len(probes) // len(OFFSETS),
                "subjects": len({p.user for p in probes}),
                "reads": rows,
            }
        )
    return examples


def _probe(
    branches: tuple[Branch, ...], at: int, delta: int, last: int, gaps: Counter
) -> str | Outcome:
    if any(branch.changes[0][0] >= at - delta for branch in branches):
        return "left"
    if at + delta > last:
        return "right"
    return evaluate(branches, at, delta, gaps)


def study(users: dict, last: int) -> dict:
    population = Counter(
        dict.fromkeys(
            (
                "actions",
                "relations",
                "subjects",
                "app_actions",
                "app_relations",
                "in_scope",
                "singletons",
                "repeated",
                "repeat_subjects",
                "anchors",
                "same_second_conflicts",
                "same_second_extra_rows",
                "simultaneous_subjects",
                "first_left",
                "single_grants",
            ),
            0,
        )
    )
    first, gaps = Counter(), Counter(dict.fromkeys(GAPS, 0))
    grid, matches = defaultdict(list), defaultdict(list)
    population["subjects"] = len(users)
    for user, histories in users.items():
        paths = {}
        times = Counter()
        for obj, changes in histories.items():
            kind = obj[1 : obj.index(":")]
            population["relations"] += 1
            population["actions"] += len(changes)
            if kind == "app":
                population["app_relations"] += 1
                population["app_actions"] += len(changes)
                continue
            branch = Branch(kind, tuple(sorted(changes)))
            paths[obj] = branch
            stamps = {t for t, _ in changes}
            times.update(stamps)
            population["in_scope"] += 1
            population["first_left"] += 1
            population["same_second_extra_rows"] += len(changes) - len(stamps)
            if len(stamps) < len(changes):
                population["same_second_conflicts"] += sum(
                    len({v for t, v in changes if t == s}) > 1 for s in stamps
                )
            population["singletons" if len(changes) == 1 else "repeated"] += 1
            population["single_grants"] += len(changes) == 1 and changes[0][1]
            start = branch.changes[0][0]
            if start + 1 <= last:
                # Exact equivalence classes for the +1 s control, including any tie at +1.
                key = Branch(
                    kind, tuple((t - start, v) for t, v in branch.changes if t <= start + 1)
                )
                first[key] += 1
        population["simultaneous_subjects"] += any(n > 1 for n in times.values())
        population["repeat_subjects"] += any(len(b.changes) > 1 for b in paths.values())
        for target, branch in paths.items():
            for anchor in sorted({t for t, _ in branch.changes})[1:]:
                population["anchors"] += 1
                for other in ("", *(key for key in paths if key != target)):
                    branches = (branch, paths[other]) if other else (branch,)
                    example = anchor + 2 <= last and _matches_example(branches, anchor)
                    for delta, offset in product(DELTAS, OFFSETS):
                        at = anchor + offset
                        result = _probe(branches, at, delta, last, gaps)
                        p = Probe(user, target, other, anchor, at, result)
                        grid[len(branches), delta, offset].append(p)
                        if example and delta == 1:
                            matches[len(branches)].append(p)

    control = Counter()
    for branch, n in first.items():
        control[evaluate((branch,), 1, 0)] += n
    cells, totals, common, all_probes = [], [], [], []
    for width in (1, 2):
        # A query eligible at the widest radius also qualifies at every smaller radius.
        fixed = {
            p[:-1]
            for offset in OFFSETS
            for p in grid[width, max(DELTAS), offset]
            if isinstance(p.result, Outcome)
        }
        for delta in DELTAS:
            combined = []
            for offset in OFFSETS:
                probes = grid[width, delta, offset]
                cells.append({"offset_s": offset, **_cell(width, delta, probes)})
                combined.extend(probes)
            totals.append(_cell(width, delta, combined))
            common.append(_cell(width, delta, [p for p in combined if p[:-1] in fixed]))
            all_probes.extend(combined)
    return {
        "population": dict(population),
        "first_control": {
            "offset_s": 1,
            "delta_s": 0,
            "candidates": population["in_scope"],
            "left": 0,
            "right": population["in_scope"] - first.total(),
            "classes": len(first),
            **score(control),
        },
        "cells": cells,
        "totals": totals,
        "common_support": common,
        "resolved": _resolved(all_probes),
        "gaps": {"eligible": sum(row["eligible"] for row in totals), **gaps},
        "examples": _examples(matches),
    }


def build(path: Path) -> bytes:
    source, users, last = read_iam(path)
    data = {"schema": 1, "source": source, **study(users, last)}
    body = json.dumps(data, sort_keys=True, ensure_ascii=False, separators=(",", ":"))
    return f"window.IAM_REPLAY = {body};\n".encode()


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--source", type=Path, default=ROOT / RAW)
    parser.add_argument("--output", type=Path, default=OUTPUT)
    parser.add_argument(
        "--check", action="store_true", help="Verify the existing file without writing"
    )
    args = parser.parse_args()
    if args.output.resolve() == args.source.resolve():
        parser.error("Choose an output distinct from the input")
    expected = build(args.source)
    if args.check:
        if args.output.read_bytes() != expected:
            raise SystemExit("IAM replay artifact differs from the verified reconstruction")
    else:
        if args.output.exists() and args.output.samefile(args.source):
            parser.error("Output aliases the input")
        args.output.write_bytes(expected)
    print(f"{hashlib.sha256(expected).hexdigest()}  {args.output}")


if __name__ == "__main__":
    main()
