"""Repeated paired observations in a disposable, continuously running Grafana instance."""

import argparse
import json
import sys
import time
from collections import Counter
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
sys.path[:0] = [str(ROOT), str(ROOT / "src")]

import itertools

from accessrisk.cross_review import sources
from research.paired_review.grafana import VERSION, require, sandbox
from research.paired_review.study import expected, load

# A.view stays unchanged. Every experiment changes at most one source in B.
ARMS = {
    "add_team": (1, 3),
    "remove_team": (3, 1),
    "add_direct": (1, 17),
    "remove_direct": (17, 1),
    "keep_team": (19, 3),
    "unchanged": (1, 1),
}
OFFSETS = (0, 1, 5, 12, 20, 25, 28, 30, 32, 35, 40)
ROUNDS = 3
COPIES = 2
RESULTS = Path(__file__).with_name("settling.json")


def observe(lab, user, started, zone="B"):
    data = lab.immediate(user)
    require(
        set(data["listed"]) <= {"A.view", "B.view"}
        and len(data["listed"]) == len(set(data["listed"])),
        "Unrecognized dashboard",
    )
    require(data["get"]["A"] == 200 and "A.view" in data["listed"], "East control changed")
    return {
        "ms": round((time.monotonic() - started) * 1000, 2),
        "listed": zone + ".view" in data["listed"],
        "get": data["get"][zone],
    }


def agrees(row, wanted):
    return row["listed"] is wanted and row["get"] == (200 if wanted else 403)


def valid_sample(row):
    return (
        isinstance(row, dict)
        and set(row) == {"ms", "listed", "get"}
        and type(row["ms"]) in (float, int)
        and 0 <= row["ms"] < 1_800_000
        and type(row["listed"]) is bool
        and type(row["get"]) is int
        and row["get"] in (200, 403, 404)
    )


def check_samples(samples):
    require(isinstance(samples, list) and all(valid_sample(s) for s in samples), "Malformed sample")
    require(all(b["ms"] > a["ms"] for a, b in itertools.pairwise(samples)), "Unordered samples")


def run_round(home, number):
    with sandbox(home.resolve()) as lab:
        users = {f"Warm{i:02d}": k for i, k in enumerate(list(ARMS) * COPIES, 1)}
        lab.seed(users)
        rows = []
        for user, arm in users.items():
            before, _after = ARMS[arm]
            lab.configure(user, sources(before))
            require(lab.call("GET", "/api/user", user=user)["id"] == lab.ids[user], "Wrong subject")
            initial = observe(lab, user, time.monotonic())
            require(agrees(initial, "B.view" in expected(before)), "Bad fixture")
            rows.append({"subject": user, "arm": arm, "initial": initial, "series": []})
        # Rotate order across fresh instances. Baseline and terminal observations bracket each series.
        order = list(range(len(rows)))
        cut = (number * 2) % len(order)
        order = order[cut:] + order[:cut]
        started = {}
        for i in order:
            row = rows[i]
            lab.configure(row["subject"], sources(ARMS[row["arm"]][1]))
            started[i] = time.monotonic()
        for delay in OFFSETS:
            for i in order:
                until = started[i] + delay
                time.sleep(max(until - time.monotonic(), 0))
                row = rows[i]
                row["series"].append(observe(lab, row["subject"], started[i]))
        for row in rows:
            name = row["subject"]
            require(lab.sources(name) == set(sources(ARMS[row["arm"]][1])), "Configuration drift")
            require(
                lab.call("GET", "/api/user", user=name)["id"] == lab.ids[name], "Identity drift"
            )
            row["terminal"] = observe(lab, name, started[rows.index(row)])
        return rows


def evaluate(data):
    require(data["version"] == VERSION and data["offsets"] == list(OFFSETS), "Wrong study")
    require(len(data["rounds"]) == ROUNDS, "Missing run")
    counts = {k: Counter() for k in ARMS}
    for run in data["rounds"]:
        require(len(run) == len(ARMS) * COPIES, "Incomplete subjects")
        for i, row in enumerate(run, 1):
            arm = (list(ARMS) * COPIES)[i - 1]
            require(row["subject"] == f"Warm{i:02d}" and row["arm"] == arm, "Subject mismatch")
            a, b = ARMS[arm]
            before = "B.view" in expected(a)
            wanted = "B.view" in expected(b)
            require(valid_sample(row["initial"]) and agrees(row["initial"], before), "Baseline")
            series = row["series"]
            require(len(series) == len(OFFSETS), "Missing observation")
            check_samples([*series, row["terminal"]])
            for offset, sample in zip(OFFSETS, series, strict=True):
                require(
                    offset * 1000 - 0.1 <= sample["ms"] < (offset + 3) * 1000,
                    "Sampling schedule drift",
                )
            c = counts[arm]
            c["subjects"] += 1
            first = series[0]
            c["search_differs"] += first["listed"] != wanted
            c["get_unknown"] += first["get"] == 404
            c["get_opposite"] += first["get"] == (403 if wanted else 200)
            c["search_vs_get"] += first["get"] != 404 and first["listed"] != (first["get"] == 200)
            c["last_two_agree"] += agrees(series[-1], wanted) and agrees(row["terminal"], wanted)
    return {k: dict(c) for k, c in counts.items()}


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    mode = parser.add_mutually_exclusive_group(required=True)
    mode.add_argument("--grafana", type=Path)
    mode.add_argument("--check", action="store_true")
    args = parser.parse_args()
    if args.check:
        out = evaluate(load(RESULTS))
    else:
        out = {"version": VERSION, "offsets": list(OFFSETS), "rounds": []}
        for number in range(ROUNDS):
            out["rounds"].append(run_round(args.grafana, number))
            print("Completed round", number + 1, file=sys.stderr, flush=True)
        evaluate(out)
    print(json.dumps(out, indent=2))
