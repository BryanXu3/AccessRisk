"""Recompute the fixed approval protocol from the local ARFF and check the web summary."""

from __future__ import annotations

import argparse
import hashlib
import json
import re
import warnings
from collections import Counter
from dataclasses import dataclass
from fractions import Fraction
from operator import itemgetter
from pathlib import Path
from typing import NamedTuple

import numpy as np
from scipy.sparse import csr_matrix
from sklearn.exceptions import ConvergenceWarning
from sklearn.linear_model import LogisticRegression

ROOT = Path(__file__).resolve().parents[1]
PROTOCOL = ROOT / "project-docs/APPROVAL_PROTOCOL.md"
ARFF = ROOT / "data/openml-4135/Amazon_employee_access.arff"
REPORT = ROOT / "web/approval-queue-data.js"
PROTOCOL_HASH = "32b10412eb832054cf0ad102f98dc7f62f6139bc33ec3f3cc645e60c16bf0525"
ARFF_HASH = "4f33c09f3612b5de1294ca664eec7fd1bb56a94b05d0352219794a37e4acc8cc"
SEEDS = (1213, 1214, 1215, 1216, 1217)
SCHEMES = ("row", "manager", "resource")
FOLDS = 5
PERCENTAGES = (5, 10, 20)
FEATURES = (
    "MGR_ID",
    "RESOURCE",
    "ROLE_ROLLUP_1",
    "ROLE_ROLLUP_2",
    "ROLE_DEPTNAME",
    "ROLE_FAMILY_DESC",
    "ROLE_FAMILY",
    "ROLE_CODE",
)
KEYS = {
    "peer": itemgetter(4, 7),
    "manager": itemgetter(0),
    "resource": itemgetter(1),
    "peer_resource": itemgetter(4, 7, 1),
}
METHODS = ("random", *KEYS, "joint")


class Request(NamedTuple):
    fields: tuple[str, ...]
    denied: int


def checked_bytes(path: Path, digest: str) -> bytes:
    data = path.read_bytes()
    if hashlib.sha256(data).hexdigest() != digest:
        raise ValueError(f"Unexpected SHA-256 for {path.name}")
    return data


def read_requests() -> list[Request]:
    checked_bytes(PROTOCOL, PROTOCOL_HASH)
    header, _, data = checked_bytes(ARFF, ARFF_HASH).decode("ascii").partition("@data")
    names = re.findall(r"^@attribute\s+(\S+)", header, re.MULTILINE)
    if len(names) != 10 or set(names) != {*FEATURES, "ROLE_TITLE", "target"}:
        raise ValueError("Unexpected ARFF attributes")
    rows = []
    title_codes = set()
    for line in data.splitlines():
        if not line.strip() or line.lstrip().startswith("%"):
            continue
        values = dict(zip(names, map(str.strip, line.split(",")), strict=True))
        title_codes.add((values["ROLE_TITLE"], values["ROLE_CODE"]))
        if values["target"] not in ("0", "1"):
            raise ValueError("Unexpected target")
        rows.append(Request(tuple(values[name] for name in FEATURES), int(values["target"] == "0")))
    if Counter(r.denied for r in rows) != {1: 1897, 0: 30872}:
        raise ValueError("Unexpected class counts")
    if len(title_codes) != 343 or any(len(set(group)) != 343 for group in zip(*title_codes)):
        raise ValueError("Title and role code are not interchangeable")
    if len({r.fields for r in rows}) != len(rows):
        raise ValueError("Repeated input combination")
    return rows


def fold_ids(rows: list[Request], scheme: str, seed: int) -> list[int]:
    indices = []
    for i, request in enumerate(rows):
        key = str(i) if scheme == "row" else KEYS[scheme](request.fields)
        digest = hashlib.sha256(f"{seed}|{scheme}|{key}".encode("ascii")).hexdigest()
        indices.append(int(digest, 16) % FOLDS)
    return indices


def allocate(sizes: list[int], percent: int) -> list[int]:
    shares = [Fraction(size * percent, 100) for size in sizes]
    slots = list(map(int, shares))
    extras = int(sum(shares)) - sum(slots)
    order = sorted(range(len(sizes)), key=lambda i: (slots[i] - shares[i], i))
    for i in order[:extras]:
        slots[i] += 1
    return slots


def frequency(train: list[Request], test: list[Request], method: str) -> tuple[list[int], int]:
    key = KEYS[method]
    totals = Counter(key(r.fields) for r in train)
    denials = Counter(key(r.fields) for r in train if r.denied)
    prior = Fraction(denials.total(), len(train))
    scores = {k: round(1_000_000 * (denials[k] + 20 * prior) / (n + 20)) for k, n in totals.items()}
    fallback = round(1_000_000 * prior)
    keys = [key(r.fields) for r in test]
    return [scores.get(k, fallback) for k in keys], sum(k in totals for k in keys)


def design(train: list[Request], test: list[Request]) -> tuple[csr_matrix, csr_matrix]:
    # A category in two different fields must occupy two different columns.
    vocabulary = {}
    for row in train:
        for category in enumerate(row.fields):
            vocabulary.setdefault(category, len(vocabulary))

    def matrix(rows):
        pointers = [0]
        columns = []
        for row in rows:
            for category in enumerate(row.fields):
                if category in vocabulary:
                    columns.append(vocabulary[category])
            pointers.append(len(columns))
        data = np.ones(len(columns), dtype=np.float64)
        result = csr_matrix((data, columns, pointers), shape=(len(rows), len(vocabulary)))
        result.sort_indices()
        return result

    return matrix(train), matrix(test)


def joint(train: list[Request], test: list[Request]) -> list[int]:
    x_train, x_test = design(train, test)
    model = LogisticRegression(
        solver="liblinear",
        C=1.0,
        l1_ratio=0.0,
        fit_intercept=True,
        class_weight=None,
        tol=1e-8,
        max_iter=1000,
        random_state=1213,
    )
    with warnings.catch_warnings():
        warnings.simplefilter("error", ConvergenceWarning)
        model.fit(x_train, [r.denied for r in train])
    return [round(Fraction(float(p)) * 1_000_000) for p in model.predict_proba(x_test)[:, 1]]


@dataclass
class Result:
    hits: Fraction = Fraction(0)
    low: int = 0
    high: int = 0

    def include(self, scores: list[int], labels: list[int], slots: int) -> None:
        if len(scores) != len(labels) or not 0 <= slots <= len(scores):
            raise ValueError("Invalid queue size or labels")
        if not slots:
            return
        threshold = sorted(scores, reverse=True)[slots - 1]
        remaining = slots
        certain = tied = denied = 0
        for score, label in zip(scores, labels, strict=True):
            if score > threshold:
                remaining -= 1
                certain += label
            elif score == threshold:
                tied += 1
                denied += label
        self.hits += certain + Fraction(remaining * denied, tied)
        self.low += certain + max(0, remaining - (tied - denied))
        self.high += certain + min(remaining, denied)


def summarize(rows: list[Request], scheme: str) -> dict:
    seen = Counter()
    budgets = {
        str(p): {"slots": len(rows) * p // 100, "methods": {m: {"series": []} for m in METHODS}}
        for p in PERCENTAGES
    }
    for seed in SEEDS:
        ids = fold_ids(rows, scheme, seed)
        sizes = [ids.count(i) for i in range(FOLDS)]
        capacity = {p: allocate(sizes, p) for p in PERCENTAGES}
        totals = {p: {m: Result() for m in METHODS} for p in PERCENTAGES}
        for i in range(FOLDS):
            train, test = [], []
            for request, fold in zip(rows, ids, strict=True):
                (test if fold == i else train).append(request)
            labels = [r.denied for r in test]
            scores = {"random": [0] * len(test)}
            for method in KEYS:
                scores[method], count = frequency(train, test, method)
                if method == scheme and count:
                    raise ValueError(f"Overlapping {scheme} groups in seed {seed}, fold {i}")
                if seed == SEEDS[0]:
                    seen[method] += count
            scores["joint"] = joint(train, test)
            for p in PERCENTAGES:
                for method, values in scores.items():
                    totals[p][method].include(values, labels, capacity[p][i])

        for p in PERCENTAGES:
            for method, result in totals[p].items():
                entry = budgets[str(p)]["methods"][method]
                value = float(round(result.hits, 6))
                entry["series"].append(value)
                if seed == SEEDS[0]:
                    entry.update(hits=value, low=result.low, high=result.high)
    return {"seen": dict(seen), "budgets": budgets}


def compute() -> dict:
    rows = read_requests()
    denied = sum(r.denied for r in rows)
    return {
        "schema": "approval-queue/v1",
        "rows": len(rows),
        "denied": denied,
        "approved": len(rows) - denied,
        "seeds": list(SEEDS),
        "folds": FOLDS,
        "splits": {scheme: summarize(rows, scheme) for scheme in SCHEMES},
    }


def compare(expected, actual, path="APPROVAL_QUEUE") -> None:
    if isinstance(expected, dict):
        if not isinstance(actual, dict) or expected.keys() != actual.keys():
            raise ValueError(f"Unexpected keys at {path}")
        for key, value in expected.items():
            compare(value, actual[key], f"{path}.{key}")
    elif isinstance(expected, list):
        if not isinstance(actual, list) or len(expected) != len(actual):
            raise ValueError(f"Unexpected array at {path}")
        for index, value in enumerate(expected):
            compare(value, actual[index], f"{path}[{index}]")
    elif expected != actual or type(actual) not in (
        (int, float) if isinstance(expected, float) else (type(expected),)
    ):
        raise ValueError(f"Value differs at {path}")


def verify(expected: dict, source: str) -> None:
    match = re.fullmatch(
        r"(?:\s|//[^\n]*\n)*window\.APPROVAL_QUEUE\s*=\s*(\{.*\})\s*;?\s*", source, re.DOTALL
    )
    if not match:
        raise ValueError("Expected a window.APPROVAL_QUEUE JSON assignment")
    compare(expected, json.loads(match[1]))


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "--compute-only",
        action="store_true",
        help="print aggregate JSON without reading the JS file",
    )
    args = parser.parse_args()
    expected = compute()
    if args.compute_only:
        print(json.dumps(expected, indent=2))
    else:
        verify(expected, REPORT.read_text(encoding="utf-8"))
        print("Verified approval-queue/v1 for 3 splits, 5 seeds, 3 budgets and 6 methods.")


if __name__ == "__main__":
    main()
