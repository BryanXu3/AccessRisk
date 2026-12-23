"""Measure bounded investigation replay against a frozen independent answer set."""

import argparse
import hashlib
import json
from pathlib import Path
from statistics import mean, median

from .anchor_evidence import AnchorStore
from .ollama_triage import OllamaChat
from .path_investigation import (
    BUDGET,
    MODEL_POLICIES,
    POLICIES,
    PROTOCOL,
    RULE_POLICIES,
    investigate_path,
)

FIXTURES = Path("results/triage-v6/cases.json")


def score(case: dict, result: dict) -> dict:
    decision = result["decision"]
    correct = decision["status"] == case["expected"]
    witness = decision["evidence_refs"] == case["witness_refs"]
    tool_error = result["stop_reason"] in {"selection_error", "anchor_unavailable"}
    return {
        **result,
        "verdict_correct": correct,
        "witness_correct": witness,
        "contract_error": tool_error,
        "passed": correct and witness and not tool_error,
    }


def summarize(cases: list[dict], results: list[dict]) -> dict:
    cases_by_id = {case["id"]: case for case in cases}
    counts = {"observed": 0, "insufficient": 0}
    correct = dict.fromkeys(counts, 0)
    for row in results:
        expected = cases_by_id[row["id"]]["expected"]
        if expected in counts:
            counts[expected] += 1
            correct[expected] += row["passed"]
    return {
        "cases": len(results),
        "passed": sum(row["passed"] for row in results),
        "verdict_correct": sum(row["verdict_correct"] for row in results),
        "witness_correct": correct["observed"],
        "positive_cases": counts["observed"],
        "unknown_correct": correct["insufficient"],
        "unknown_cases": counts["insufficient"],
        "contract_errors": sum(row["contract_error"] for row in results),
        "mean_queries": round(mean(row["query_count"] for row in results), 3),
        "median_seconds": round(median(row["elapsed_seconds"] for row in results), 3),
    }


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--fixtures", type=Path, default=FIXTURES)
    parser.add_argument("--raw", type=Path, default=Path("data/raw"))
    parser.add_argument("--case", help="Run one fixture for local diagnosis")
    parser.add_argument("--model", help="Local Ollama model for the agent arm")
    parser.add_argument("--policies", nargs="+", choices=POLICIES, default=RULE_POLICIES)
    parser.add_argument("--out", type=Path, required=True)
    args = parser.parse_args()
    if (args.model is not None) != any(policy in MODEL_POLICIES for policy in args.policies):
        parser.error("Specify --model exactly when running a model policy")
    if args.out.exists() or len(set(args.policies)) != len(args.policies):
        parser.error("Choose unique policies and a new output path")
    source = args.fixtures.read_bytes()
    cases = [case for case in json.loads(source) if args.case in (None, case["id"])]
    if not cases or len({case["id"] for case in cases}) != len(cases):
        parser.error("No matching cases or duplicate fixture IDs")

    runs = []
    model = OllamaChat(args.model) if args.model else None
    for policy in args.policies:
        results = []
        for case in cases:
            raw = AnchorStore(args.raw, case["day"], case["account"])
            result = investigate_path(
                case, raw, policy, model if policy in MODEL_POLICIES else None
            )
            row = score(case, result)
            results.append(row)
            print(
                case["id"],
                policy,
                row["decision"]["status"],
                row["query_count"],
                "pass" if row["passed"] else row["stop_reason"],
                flush=True,
            )
        key = args.model if policy == "agent" else policy
        if policy == "agent-named-tools":
            key = f"{args.model}/named-tools"
        label = {
            "device-first": "设备优先",
            "file-first": "文件优先",
            "adaptive": "低活动量优先",
            "agent-named-tools": f"{args.model} · 接口复测",
        }.get(policy, key)
        metrics = summarize(cases, results)
        runs.append({"key": key, "label": label, "metrics": metrics, "results": results})
        if policy == "agent-named-tools":
            runs[-1]["stage"] = "diagnostic"
        print(key, json.dumps(metrics, ensure_ascii=False), flush=True)
    artifact = {
        "protocol": PROTOCOL,
        "fixture_sha256": hashlib.sha256(source).hexdigest(),
        "query_budget": BUDGET,
        "runs": runs,
    }
    args.out.parent.mkdir(parents=True, exist_ok=True)
    with args.out.open("x", encoding="utf-8") as destination:
        json.dump(artifact, destination, ensure_ascii=False, indent=2)
        destination.write("\n")


if __name__ == "__main__":
    main()
