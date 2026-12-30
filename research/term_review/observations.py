"""Compare archived, user-scoped observations with the independent proposal."""

import math
from itertools import groupby, pairwise
from pathlib import Path

from accessrisk.cross_review import sources
from accessrisk.term_review import forecast
from research.paired_review.grafana import VERSION, require
from research.paired_review.study import RESULTS as PAIR
from research.paired_review.study import load, model_for
from research.term_review.settling import agrees, check_samples

HERE = Path(__file__).resolve().parent
ROSTER = HERE / "roster.json"
EVIDENCE = HERE / "observed.json"
SCHEDULE = (0, 1, 5, 10, 20, 25, 28, 30, 32, 35, 40, 45, 55, 65)


def model():
    return model_for(load(PAIR)["calibration"])


def original():
    return forecast(load(ROSTER), model())


def events(data):
    """On a simulated day, commit at most one action per worker before the next barrier."""
    queue = []
    for row in data["cases"]:
        for p in row["points"]:
            if not p["before"]:
                continue
            states = [p["before"], *p["steps"]]
            for i, stage in enumerate(states):
                old = states[i - 1] if i else None
                queue.append(((p["date"], i), row, p, stage, old))
    return groupby(sorted(queue, key=lambda ev: ev[0]), key=lambda ev: ev[0])


def task(stage, prev):
    if not prev:
        return None
    diff = (set(prev["rights"]) ^ set(stage["rights"])) & {"A.view", "B.view"}
    if not diff:
        return None
    require(len(diff) == 1 and stage["system"] == "Grafana", "Not an atomic visibility change")
    key = next(iter(diff))
    return key[0], key in stage["rights"]


def settled(samples, goal):
    return len(samples) >= 2 and all(agrees(s, goal) for s in samples[-2:])


def check_probe(probe, expected):
    if not expected:
        require(probe is None, "Unexpected visibility trace")
        return
    zone, goal = expected
    require(
        isinstance(probe, dict) and probe.get("zone") == zone and probe.get("expected") is goal,
        "Wrong visibility control",
    )
    samples = probe["samples"]
    check_samples(samples)
    require(2 <= len(samples) <= len(SCHEDULE), "Incomplete readback")
    for i, s in enumerate(samples):
        require(
            SCHEDULE[i] * 1000 - 0.5 <= s["ms"] <= SCHEDULE[i] * 1000 + 3000,
            "Observation outside the sampling window",
        )
        if i:
            require(
                s["ms"] - samples[i - 1]["ms"] >= 500, "Samples too close to be independent reads"
            )
        require(not settled(samples[:i], goal), "Continued past confirmation")
    require(probe.get("outcome") == "confirmed" and settled(samples, goal), "Pending observation")


def duration(value, allow_zero=False):
    require(
        type(value) in (float, int)
        and math.isfinite(value)
        and (value >= 0 if allow_zero else value > 0),
        "Invalid duration",
    )


def match(record, when, i, row, stage, prev):
    state = stage["state"]
    require(
        record["case"] == row["id"]
        and record["date"] == when
        and type(record["step"]) is int
        and record["step"] == i
        and record["accounts"] == [row["erp"], row["board"]],
        "Different subject, date or step",
    )
    require(
        record["state"] == state
        and type(record["state"][-1]) is int
        and record["sources"] == sources(state[-1]),
        "Configuration mismatch",
    )
    require(
        record["status"] == ("model_denied" if state[:2] == ["none", "none"] else "ok"),
        "Unexpected ERP status",
    )
    require(
        record["list"]
        == record["read"]
        == [k for k in stage["rights"] if k.endswith((".self", ".pool", ".peer"))],
        "ERP reads disagree",
    )
    require(
        record["dashboards"] == [k for k in stage["rights"] if k.endswith((".view", ".edit"))],
        "Dashboard read/save failed",
    )
    check_probe(record["probe"], task(stage, prev))
    duration(record["read_ms"])
    duration(record["apply_ms"], True)


def verify(data):
    old = load(PAIR)["source"]
    require(data["source"] == old and data["source"]["grafana"] == VERSION, "Uncalibrated runtime")
    report = original()
    pairs = [ev for _, batch in events(report) for ev in batch]
    touched = set()
    for event, rec in zip(pairs, data["observed"], strict=True):
        (when, i), row, p, stage, prev = event
        match(rec, when, i, row, stage, prev)
        stage["verified"] = True
        if rec["probe"]:
            require(not p["probe"], "Two visibility changes in one reference point")
            p["probe"] = rec["probe"]
        touched.add(row["id"])
    stats = data["timings"]
    for k, factor in (("search", 1), ("read", 6)):
        require(
            type(stats[k]) is int and stats[k] == len(pairs) * factor, "Incorrect ERP call count"
        )
    require(
        type(stats["grafana_calls"]) is int and stats["grafana_calls"] >= len(pairs),
        "Invalid request count",
    )
    phases = ("postgres", "install", "erp_seed", "grafana_setup", "board_setup", "wait")
    for k in (*phases, "total"):
        duration(stats[k + "_ms"])
    accounted = sum(stats[k + "_ms"] for k in phases)
    accounted += sum(r["read_ms"] + r["apply_ms"] for r in data["observed"])
    require(stats["total_ms"] + 1 >= accounted, "Reported runtime shorter than the measured phases")
    # Workers at one barrier may wait concurrently. Count only its slowest trace.
    trace_time = {}
    for r in data["observed"]:
        if r["probe"]:
            key = (r["date"], r["step"])
            trace_time[key] = max(trace_time.get(key, 0), r["probe"]["samples"][-1]["ms"])
    require(stats["total_ms"] >= sum(trace_time.values()), "Impossible sampling runtime")
    require(all(a["date"] <= b["date"] for a, b in pairwise(data["observed"])), "Calendar order")
    require(len(touched) == len(report["cases"]) - 1, "Missing workers")
    return report
