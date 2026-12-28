"""Replay recorded branches and synthetic comparisons. No database connections."""

import argparse
import json
import sys
from collections import Counter
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))

import fixtures
import oracle
import planner


def brief(graph, result):
    summary = {key: result[key] for key in ("status", "reason", "minimum_proved", "work")}
    for name in ("plan", "endpoint_only", "harmful_tie", "needs_evidence"):
        route = result[name]
        if route is None:
            continue
        row = {
            "states": [graph["start"], *(step["state"] for step in route["steps"])],
            "complete": route["complete"],
        }
        if route["complete"]:
            for kind in ("new_extra", "lost_required"):
                row[kind] = sum(len(step[kind]) for step in route["steps"])
        if route["first_conflict"]:
            row["first_conflict"] = route["first_conflict"]
        summary[name] = row
    return summary


def study():
    outcomes = {}
    for name, builder in fixtures.CASES.items():
        graph = builder()
        result = planner.review(graph)
        if name == "branching":
            if result["status"] != "budget":
                raise ValueError("Expected a budget stop")
            retry = planner.review(graph, budget=planner.MAX_WORK)
            if retry["status"] != "unknown":
                raise ValueError("Branching graph still lacks evidence")
            outcomes["branching_retried"] = brief(graph, retry)
        else:
            oracle.compare(graph, result, Counter())
        outcomes[name] = brief(graph, result)

    graph = fixtures.recorded()
    live = json.loads((fixtures.SHARED / "live_results.json").read_bytes())
    projected = sorted(nodes for _, nodes in oracle.paths(graph))
    recorded = sorted([f"S{i:03d}" for i in row["states"]] for row in live["separate"])
    if projected != recorded or len(recorded) != 12:
        raise ValueError("Projected branches differ from the recorded orderings")
    return {
        "schema": "transition-review-study/1",
        "synthetic": True,
        "database_queries": 0,
        "source": {
            "postgres": live["postgres"],
            "states": len(graph["states"]),
            "edges": len(graph["edges"]),
            "goals": graph["goals"],
            "recorded_paths": len(recorded),
            "cells_per_state": len(graph["scope"]),
        },
        "cases": outcomes,
        "oracle": oracle.suite(planner.review),
    }


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    mode = parser.add_mutually_exclusive_group()
    mode.add_argument("--check", action="store_true")
    mode.add_argument("--graph", choices=fixtures.CASES)
    mode.add_argument("--case", choices=fixtures.CASES)
    args = parser.parse_args()
    if args.graph or args.case:
        graph = fixtures.CASES[args.graph or args.case]()
        data = graph if args.graph else planner.review(graph)
        print(json.dumps(data, sort_keys=True, indent=2))
        return
    data = study()
    encoded = (json.dumps(data, sort_keys=True, separators=(",", ":")) + "\n").encode()
    if args.check:
        if encoded != (HERE / "results.json").read_bytes():
            raise SystemExit("Study snapshot changed")
        print(data["source"])
        for name, result in data["cases"].items():
            print(name, result["status"], result["reason"])
        print("Independent comparisons:", sum(r["graphs"] for r in data["oracle"].values()))
    else:
        sys.stdout.buffer.write(encoded)


if __name__ == "__main__":
    main()
