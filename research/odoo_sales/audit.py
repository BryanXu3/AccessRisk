"""Recompute the case comparison, every measured transition and the public snapshot."""

import argparse
import json
import math
import statistics
import sys
from collections import Counter
from pathlib import Path

HERE = Path(__file__).resolve().parent
ROOT = HERE.parents[1]
sys.path[:0] = [str(ROOT), str(ROOT / "src")]

from accessrisk.odoo_sales import EvidenceError, reconcile
from research.odoo_sales.cases import CARDS, KEYS, A, card, transitions

EVIDENCE = HERE / "results.json"
WEB = ROOT / "web/odoo-evidence.js"


def require(ok, reason):
    if not ok:
        raise EvidenceError(reason)


def ordered(values):
    require(
        isinstance(values, list) and [k for k in KEYS if k in values] == values,
        "Invalid record set",
    )
    return set(values)


def expected(state):
    """Predeclared interpretation of the bundled Sales ACL and record rules."""
    sales, finance, companies = state
    return {
        k
        for k in KEYS
        if k[0] in companies
        and (
            sales == "all"
            or (sales == "own" and not k.endswith(".peer"))
            or (sales == "none" and finance != "none")
        )
    }


def score(rows, method):
    alerts = Counter()
    cells = Counter()
    missed = []
    spurious = []
    for row in rows:
        ref = set(row["required"]) ^ set(row["confirmed"])
        predicted = set(row["required"]) ^ set(row[method])
        alerts["tp" if ref and predicted else "fn" if ref else "fp" if predicted else "tn"] += 1
        cells.update(
            tp=len(ref & predicted),
            fn=len(ref - predicted),
            fp=len(predicted - ref),
            tn=len(KEYS) - len(ref | predicted),
        )
        if ref and not predicted:
            missed.append(row["id"])
        if predicted and not ref:
            spurious.append(row["id"])
    return {
        "cases": {k: alerts[k] for k in ("tp", "fn", "fp", "tn")},
        "cells": dict(cells),
        "missed": missed,
        "spurious": spurious,
    }


def sweep(edges):
    # Independent equality against all one-step changes, including unchanged outcomes.
    expected_pairs = list(transitions())
    require(len(edges) == len(expected_pairs) == 33, "Incomplete transition sample")
    counts = Counter()
    for edge, pair in zip(edges, expected_pairs, strict=True):
        before, after = edge["before"], edge["after"]
        for row, state in zip((before, after), pair, strict=True):
            require(row["state"] == list(state), "Wrong transition or ordering")
            require(
                ordered(row["read"]) == ordered(row["listed"]) == expected(state), "Endpoint drift"
            )
            require(
                row["status"] == ("model_denied" if state[:2] == ("none", "none") else "ok"),
                "Unexpected search status",
            )
        old, new = set(before["read"]), set(after["read"])
        require(old <= new or new <= old, "Incomparable change")
        counts["expanded" if old < new else "reduced" if old > new else "unchanged"] += 1
    return {"total": len(edges), **counts}


def report(data):
    cases = data["cases"]
    for row, case in zip(cases, CARDS, strict=True):
        for k, v in card(*case).items():
            require(row[k] == v, "Contract changed")
        state = (row["role"], "none", "".join(row["companies"]))
        status = "model_denied" if row["role"] == "none" else "ok"
        require(row["primary_status"] == row["search_status"] == status, "Unexpected role")
        require(ordered(row["primary"]) == expected((*state[:2], "A")), "Primary scope drift")
        require(
            ordered(row["observed"]) == ordered(row["confirmed"]) == expected(state), "Role drift"
        )
    paths = {
        "C05": [("own", "AB"), ("own", "A")],
        "C04": [("all", "AB"), ("own", "AB"), ("own", "A")],
        "C01": [("own", "A"), ("none", "A")],
        "C09": [("both", "A"), ("invoice", "A"), ("own", "A")],
    }
    require([x["id"] for x in data["changes"]] == list(paths), "Missing timeline")
    for series in data["changes"]:
        require(series["required"] == (A[:1] if series["id"] == "C01" else A), "Task changed")
        for r, (role, comp) in zip(series["steps"], paths[series["id"]], strict=True):
            require((r["role"], r["companies"]) == (role, list(comp)), "Wrong change")
            require(
                r["search_status"] == ("model_denied" if role == "none" else "ok"),
                "Wrong change status",
            )
            state = (
                {"both": "own", "invoice": "none"}.get(role, role),
                "invoice" if role in ("both", "invoice") else "none",
                comp,
            )
            require(
                ordered(r["observed"]) == ordered(r["confirmed"]) == expected(state),
                "Unconfirmed change",
            )
    t = data["timings"]
    for k in ["postgres_ms", "install_ms", "login_ms", "seed_ms", "edges_ms"]:
        require(type(t[k]) in (float, int) and math.isfinite(t[k]) and t[k] > 0, "Invalid duration")
    cost = {"install_ms": t["install_ms"], "batches": 20}
    for prefix, name, calls in [("", "search", 8), ("verify_", "read", 48)]:
        series = t[name + "_ms"]
        require(
            len(series) == 20
            and all(type(x) in (float, int) and math.isfinite(x) and x > 0 for x in series),
            "Invalid timing sample",
        )
        require(t[name + "_calls"] == calls, "Wrong call count")
        cost[prefix + "calls"] = calls
        cost[prefix + "median_ms"] = round(statistics.median(series), 2)
        cost[prefix + "p95_ms"] = sorted(series)[math.ceil(0.95 * len(series)) - 1]
    return {
        "cases": cases,
        "changes": data["changes"],
        "sweep": sweep(data["transitions"]),
        "scores": {k: score(cases, k) for k in ("nominal", "primary", "observed")},
        "cost": cost,
    }


def verdict(row):
    visible = set(row["confirmed"])
    needs = row["required"]
    return reconcile(needs, needs, KEYS, row["observed"], {k: k in visible for k in KEYS})


def main():
    cli = argparse.ArgumentParser(description=__doc__)
    group = cli.add_mutually_exclusive_group()
    group.add_argument("--case", choices=[c[0] for c in CARDS] + ["C09"])
    group.add_argument(
        "--compare",
        type=Path,
        help="Validate an independent native run, excluding timings and platform",
    )
    group.add_argument("--build", action="store_true")
    group.add_argument("--check", action="store_true")
    args = cli.parse_args()
    data = json.loads(EVIDENCE.read_text())
    summary = report(data)
    js = "window.ODOO_AUDIT = " + json.dumps(summary, ensure_ascii=False, indent=2) + ";\n"
    if args.build:
        WEB.write_text(js)
    if args.check or args.compare:
        require(WEB.read_text() == js, "Web snapshot out of date")
    if args.compare:
        fresh = json.loads(args.compare.read_text())
        report(fresh)
        for k in ["cases", "changes", "transitions"]:
            require(data[k] == fresh[k], f"Different observations in {k}")
        print("Native outcomes match. Fresh versions and timings follow.")
        print(json.dumps({k: fresh[k] for k in ("source", "timings")}, indent=2))
    elif args.case:
        for row in summary["cases"]:
            if row["id"] == args.case:
                print(json.dumps({**row, "audit": verdict(row)}, indent=2))
        for c in summary["changes"]:
            if c["id"] == args.case:
                for step in c["steps"]:
                    print(step["label"], verdict({**step, "required": c["required"]}))
    else:
        print(json.dumps({k: summary[k] for k in ("sweep", "scores", "cost")}, indent=2))


if __name__ == "__main__":
    main()
