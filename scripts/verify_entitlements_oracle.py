"""Stream UCI 216 through a second CSV parser and a bounded dense voting reference.

Only aggregate counts leave this process. Historical assignments are not policy labels.
"""

from __future__ import annotations

import argparse
import csv
import hashlib
import json
import tarfile
import zipfile
from collections import Counter, defaultdict
from itertools import groupby
from operator import itemgetter
from pathlib import Path
from random import Random

import numpy as np

from accessrisk.public_entitlements import ARCHIVE, Assignment, compare, decode_row, load_public

PIN = "d493e3378508b7f3141253c421c2267923fd8ca60ea4088afe72b21b8228d224"
ATTRIBUTES = (
    "PERSON_DEPTNAME",
    "PERSON_JOB_CODE",
    "PERSON_LOCATION",
    "PERSON_MGR_ID",
    "PERSON_BUSINESS_TITLE",
    "PERSON_JOB_FAMILY",
)
GROUPS = ((0,), (1,), (0, 5), (4,), (0, 4), (3, 4))
RULES = ("majority", "any", "all")
MINIMUMS = (1, 5, 10, 20)
METRICS = (
    "eligible",
    "held",
    "matched",
    "added",
    "omitted",
    "extra_people",
    "miss_people",
    "exact",
    "nonempty",
    "exact_nonempty",
)


def _snapshot(lines, records, facts):
    header = next(csv.reader([next(lines).decode("ascii")], strict=True))
    columns = [header.index(name) for name in ATTRIBUTES]
    families = [
        next(
            kind
            for kind in ("HOST", "PERMGROUP", "SYSTEM_SUPPORT", "PERSON")
            if name.startswith(kind + "_")
        )
        for name in header
    ]
    widths = Counter(families)
    attributes = widths.pop("PERSON")
    left = families.index("PERSON")
    right = len(header) - left - attributes
    sections = []
    start = 0
    offset = 0
    for family, group in groupby(families):
        stop = start + sum(1 for _ in group)
        if family != "PERSON":
            sections.append((start, stop, family, offset))
        else:
            offset += stop - start
        start = stop
    # Each CSV cell is parsed independently, without the optimized byte stride decoder.
    seen = bytearray(len(header))
    totals = Counter()
    missing = Counter()
    empty = empty_groups = n = 0
    for raw, record in zip(lines, records, strict=True):
        values = next(csv.reader([raw.decode("ascii")], strict=True))
        if len(values) != len(header):
            raise ValueError("Unexpected row width")
        n += 1
        profile = tuple(values[i] for i in columns)
        if profile != record.attributes:
            raise ValueError("Attribute mismatch")
        missing.update(k for k, v in zip(ATTRIBUTES, profile, strict=True) if not v.strip())
        assigned = set()
        held = set()
        for begin, end, family, offset in sections:
            block = values[begin:end]
            ones = block.count("1")
            if ones + block.count("0") != len(block):
                raise ValueError("Nonbinary field")
            totals[family] += ones
            pos = begin
            for _ in range(ones):
                col = values.index("1", pos, end)
                seen[col] = 1
                assigned.add(col - offset)
                if family == "PERMGROUP":
                    held.add(col - offset)
                pos = col + 1
        if assigned != decode_row(raw, left, right, attributes)[1]:
            raise ValueError("Indicator position mismatch")
        if held != record.held:
            raise ValueError("Permission subset mismatch")
        empty += int(not assigned)
        empty_groups += int(not held)

    expected = {
        "rows": n,
        "columns": len(header),
        "attributes": attributes,
        "families": dict(widths),
        "assigned": dict(+totals),
        "used_columns": sum(seen),
        "positive_indicators": sum(totals.values()),
        "empty_groups": empty_groups,
        "blank_attributes": dict(missing),
    }
    if any(facts[k] != v for k, v in expected.items()):
        raise ValueError("Aggregate mismatch")
    return {
        "rows": n,
        "binary_cells": n * sum(widths.values()),
        "assigned": sum(totals.values()),
        "group_assignments": totals["PERMGROUP"],
        "empty_all_families": empty,
        "empty_groups": empty_groups,
    }


def _scan(records, facts):
    with (
        zipfile.ZipFile(ARCHIVE) as archive,
        archive.open(archive.infolist()[0]) as member,
        tarfile.open(fileobj=member, mode="r|gz", bufsize=8192) as tar,
        tar.extractfile(next(iter(tar))) as table,
    ):
        return _snapshot(table, records, facts)


def _vote_batches(group):
    """Rebuild per-person peer votes in bounded blocks without frequency cutoffs."""
    # A column missing from the entire group cannot receive a vote from any peer.
    slots = {v: i for i, v in enumerate({v for rights in group for v in rights})}
    indexes = [[slots[v] for v in rights] for rights in group]
    votes = np.zeros(len(slots), dtype=np.int32)
    for ids in indexes:
        votes[ids] += 1
    step = max(1, (1 << 19) // max(1, len(slots)))
    for start in range(0, len(group), step):
        rows = indexes[start : start + step]
        held = np.zeros((len(rows), len(votes)), dtype=bool)
        for i, ids in enumerate(rows):
            held[i, ids] = True
        peers = votes[None, :] - held
        for rule in RULES:
            if rule == "any":
                guessed = peers > 0
            elif rule == "all":
                guessed = peers == len(group) - 1
            else:
                guessed = peers * 2 > len(group) - 1
            added = guessed & ~held
            omitted = held & ~guessed
            exact = ~np.any(guessed != held, axis=1)
            nonempty = np.any(held, axis=1)
            yield (
                rule,
                (
                    len(rows),
                    np.count_nonzero(held),
                    np.count_nonzero(held & guessed),
                    np.count_nonzero(added),
                    np.count_nonzero(omitted),
                    np.count_nonzero(np.any(added, axis=1)),
                    np.count_nonzero(np.any(omitted, axis=1)),
                    np.count_nonzero(exact),
                    np.count_nonzero(nonempty),
                    np.count_nonzero(exact & nonempty),
                ),
            )


def dense_grid(records, group):
    buckets = defaultdict(list)
    select = itemgetter(*group)
    for assignment in records:
        labels = assignment.attributes
        if all(labels[i].strip() for i in group):
            buckets[select(labels)].append(assignment.held)
    totals = {(size, rule): Counter({k: 0 for k in METRICS}) for size in MINIMUMS for rule in RULES}
    for cohort in buckets.values():
        peers = len(cohort) - 1
        if peers < 1:
            continue
        for rule, result in _vote_batches(cohort):
            counts = dict(zip(METRICS, map(int, result), strict=True))
            for size in MINIMUMS:
                if peers >= size:
                    totals[size, rule].update(counts)
    return totals


def _page(records, facts, totals):
    path = Path(__file__).resolve().parents[1] / "web/public-groups-data.js"
    text = path.read_text(encoding="utf-8")
    data = json.loads(text.removeprefix("window.PUBLIC_GROUPS = ").removesuffix(";\n"))
    names = ("department", "job", "family", "title", "both", "manager")
    selectors = dict(zip(names, GROUPS, strict=True))
    if data["archive"] != PIN or data["facts"] != facts or len(data["grid"]) != len(totals):
        raise ValueError("Published metadata mismatch")
    pending = totals.copy()
    for row in data["grid"]:
        key = (selectors[row["group"]], row["minimum"], row["rule"])
        if any(row[k] != v for k, v in pending.pop(key).items()):
            raise ValueError("Published grid mismatch")
    if [r["seed"] for r in data["controls"]] != list(range(1213, 1223)):
        raise ValueError("Published control design changed")
    # Rebuild the shuffle as row permutations. No membership values enter the output.
    cohorts = defaultdict(list)
    for i, record in enumerate(records):
        cohorts[record.attributes[0]].append(i)
    for trial in data["controls"]:
        rng = Random(trial["seed"])
        sample = list(records)
        for recipients in cohorts.values():
            sources = recipients.copy()
            rng.shuffle(sources)
            for dst, src in zip(recipients, reversed(sources), strict=True):
                sample[dst] = Assignment(records[dst].attributes, records[src].held)
        expected = dense_grid(sample, (0, 4))[5, "majority"]
        if any(expected[k] != trial[k] for k in METRICS):
            raise ValueError("Published control mismatch")
    return {"published_grid": len(totals), "published_controls": len(data["controls"])}


def verify(*, page=False):
    with ARCHIVE.open("rb") as file:
        if hashlib.file_digest(file, "sha256").hexdigest() != PIN:
            raise ValueError("Unrecognized archive")
    records, facts = load_public()
    result = _scan(records, facts)
    totals = {}
    for group in GROUPS:
        for (minimum, rule), expected in dense_grid(records, group).items():
            actual = compare(records, group, minimum, rule)
            if any(actual[key] != v for key, v in expected.items()):
                raise ValueError("Template aggregate mismatch")
            if group == (0, 4) and minimum == 5 and rule == "majority":
                result["primary"] = dict(expected)
            totals[group, minimum, rule] = dict(expected)
    if page:
        result.update(_page(records, facts, totals))
    return {**result, "comparisons": len(totals), "metrics": len(METRICS), "mismatches": 0}


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "--page",
        action="store_true",
        help="Also check the published aggregate grid and permutation controls",
    )
    args = parser.parse_args()
    try:
        print(json.dumps(verify(page=args.page), sort_keys=True))
    except (
        OSError,
        ValueError,
        KeyError,
        TypeError,
        csv.Error,
        tarfile.TarError,
        zipfile.BadZipFile,
        StopIteration,
        RuntimeError,
    ) as error:
        # Avoid tracebacks containing values from a source row or column.
        raise SystemExit(f"Aggregate verification failed ({type(error).__name__})") from None
