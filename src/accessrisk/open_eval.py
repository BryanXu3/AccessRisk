"""Run the frozen natural-language routing comparison on local log evidence."""

import argparse
import hashlib
import json
from pathlib import Path

from .anchor_evidence import AnchorStore
from .ollama_triage import DEFAULT_MODEL, OllamaChat
from .open_investigation import BUDGET, GOALS, POLICIES, PROTOCOL, investigate_open
from .path_eval import score, summarize

FIXTURES = Path("results/open-goal-v1/cases.json")
RESULTS = Path("results/open-goal-v1/comparison.json")


def score_open(case: dict, result: dict) -> dict:
    result = score(case, result)
    required = {source for source, _ in GOALS[case["goal"]]}
    routed = required.issubset(result["evidence"])
    hidden = case["hidden_source"]
    saw_missing = (
        hidden is None or result["evidence"].get(hidden, {}).get("coverage") == "unavailable"
    )
    return {
        **result,
        "routed": routed,
        "passed": result["passed"] and routed and saw_missing,
    }


def summarize_open(cases: list[dict], results: list[dict]) -> dict:
    return {**summarize(cases, results), "routed": sum(row["routed"] for row in results)}


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--fixtures", type=Path, default=FIXTURES)
    parser.add_argument("--raw", type=Path, default=Path("data/raw"))
    parser.add_argument("--policies", nargs="+", choices=POLICIES, default=POLICIES)
    parser.add_argument("--out", type=Path, required=True)
    args = parser.parse_args()
    if args.out.exists() or len(set(args.policies)) != len(args.policies):
        parser.error("Choose unique policies and a new output path")
    source = args.fixtures.read_bytes()
    cases = json.loads(source)
    if not cases or len({case["id"] for case in cases}) != len(cases):
        parser.error("Expected nonempty cases with unique identifiers")
    runs = []
    for policy in args.policies:
        model = OllamaChat(DEFAULT_MODEL) if policy == "agent" else None
        results = []
        for case in cases:
            store = AnchorStore(args.raw, case["day"], case["account"])
            row = score_open(case, investigate_open(case, store, policy, model))
            results.append(row)
            print(case["id"], policy, row["decision"]["status"], row["passed"], flush=True)
        metrics = summarize_open(cases, results)
        runs.append(
            {
                "key": policy,
                "label": model.model if model else "关键词规则",
                "metrics": metrics,
                "results": results,
            }
        )
        print(policy, json.dumps(metrics, ensure_ascii=False), flush=True)
    artifact = {
        "protocol": PROTOCOL,
        "fixture_sha256": hashlib.sha256(source).hexdigest(),
        "query_budget": BUDGET,
        "runs": runs,
    }
    args.out.parent.mkdir(parents=True, exist_ok=True)
    with args.out.open("x", encoding="utf-8") as output:
        json.dump(artifact, output, ensure_ascii=False, indent=2)
        output.write("\n")


if __name__ == "__main__":
    main()
