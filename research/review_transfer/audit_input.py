"""Rebuild the outer splits and logistic results without importing the study code."""

import argparse
import json
import re
from collections import Counter
from hashlib import sha256
from itertools import islice
from operator import itemgetter
from pathlib import Path

import numpy as np
from threadpoolctl import threadpool_limits

from research.review_transfer.verify import DATA_SHA, HERE, SCENARIOS, require, verify
from scripts import verify_approval_oracle as oracle


def read(path):
    raw = path.read_bytes()
    require(sha256(raw).hexdigest() == DATA_SHA, "Wrong ARFF digest")
    header, _, body = raw.decode("ascii").partition("@data")
    columns = re.findall(r"^@attribute (\S+)", header, flags=re.MULTILINE)
    rows = []
    for line in body.splitlines():
        if line.strip():
            record = dict(zip(columns, map(str.strip, line.split(",")), strict=True))
            fields = tuple(record[name] for name in oracle.FEATURES)
            rows.append(oracle.Request(fields, int(record["target"] == "0")))
    require(Counter(r.denied for r in rows) == {1: 1897, 0: 30872}, "Wrong label totals")
    require(len({r.fields for r in rows}) == 32769, "Repeated feature vectors")
    return rows


def eligibility(managers, resources, i, j):
    return {
        "matched": lambda k: managers[k] != i or resources[k] != j,
        "manager": lambda k: managers[k] != i,
        "resource": lambda k: resources[k] != j,
        "both": lambda k: managers[k] != i and resources[k] != j,
    }


def audit(path):
    verify()
    rows = read(path)
    keys = {**oracle.KEYS, "profile": itemgetter(2, 3, 4, 5, 6, 7)}
    cells = [json.loads(c) for c in (HERE / "cells.jsonl").read_bytes().splitlines()]
    for index, seed in enumerate(oracle.SEEDS):
        managers = oracle.fold_ids(rows, "manager", seed)
        resources = oracle.fold_ids(rows, "resource", seed)
        for c in range(25):
            cell = cells[25 * index + c]
            i, j = divmod(c, 5)
            test = [row for k, row in enumerate(rows) if managers[k] == i and resources[k] == j]
            y = [r.denied for r in test]
            require((len(y), sum(y)) == (cell["rows"], cell["denied"]), "Wrong test cell")
            order = np.random.default_rng([seed, c]).permutation(len(rows)).tolist()
            masks = eligibility(managers, resources, i, j)
            size = sum(map(masks["both"], order))
            require(size == cell["train"], "Wrong training size")
            for scenario in SCENARIOS:
                positions = islice(filter(masks[scenario], order), size)
                train = [rows[k] for k in sorted(positions)]
                expected = cell["splits"][scenario]
                for name, total in expected["seen"].items():
                    key = keys[name]
                    history = {key(r.fields) for r in train}
                    require(sum(key(r.fields) in history for r in test) == total, "History differs")
                scores = oracle.joint(train, test)
                for slots, values in zip(cell["slots"], expected["hits"]["joint"], strict=True):
                    result = oracle.Result()
                    result.include(scores, y, slots)
                    actual = [
                        result.hits.numerator,
                        result.hits.denominator,
                        result.low,
                        result.high,
                    ]
                    require(actual == values, f"LR differs for seed {seed}, cell {c}, {scenario}")
    print("Rebuilt 500 training sets, 2,000 history counts and 1,500 logistic results.")


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--input", required=True, type=Path)
    with threadpool_limits(limits=1):
        audit(parser.parse_args().input)
