"""Run frozen anchor-directed investigations with a common two-query budget."""

import argparse
import hashlib
import json
from pathlib import Path

from .anchor_evidence import AnchorStore
from .anchor_investigation import BUDGET, POLICIES, investigate_anchor
from .chain_contract import TASKS, validate_chain
from .device_review import review
from .ollama_triage import DEFAULT_MODEL, OllamaChat

FIXTURES = Path("results/triage-v5/cases.json")


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--model", default=DEFAULT_MODEL)
    parser.add_argument("--case", help="Run one exact fixture ID")
    parser.add_argument("--policies", nargs="+", choices=POLICIES, default=POLICIES)
    parser.add_argument("--out", type=Path, required=True)
    args = parser.parse_args()
    if args.out.exists() or len(set(args.policies)) != len(args.policies):
        parser.error("Select unique policies and a new output file")
    fixture_bytes = FIXTURES.read_bytes()
    cases = [case for case in json.loads(fixture_bytes) if args.case in (None, case["id"])]
    if not cases or len({case["id"] for case in cases}) != len(cases):
        parser.error("No matching cases or a duplicate fixture ID")
    model = OllamaChat(args.model) if "agent" in args.policies else None
    results = []
    raw_dir = Path("data/raw")
    for case in cases:
        candidates = review(
            Path("runs/device-ablation-v2/test_scores.parquet"),
            Path("data/staged_device"),
            case["day"],
            case["rank"],
        )
        if len(candidates) != case["rank"] or candidates[-1]["account"] != case["account"]:
            raise ValueError(f"Ranked case no longer matches {case['id']}")
        # The scoped rule serves as a cross-check against the independently frozen raw-data answer.
        reference = investigate_anchor(
            case, AnchorStore(raw_dir, case["day"], case["account"]), "rule"
        )
        first, _, second, _ = TASKS[case["task"]]
        validate_chain(
            case["task"],
            {
                first: reference["evidence"]["anchor"],
                second: reference["evidence"].get("followup", {}),
            },
            {"status": case["expected"], "evidence_refs": case["witness_refs"]},
        )
        for policy in args.policies:
            result = (
                reference
                if policy == "rule"
                else investigate_anchor(
                    case,
                    AnchorStore(raw_dir, case["day"], case["account"]),
                    policy,
                    model if policy == "agent" else None,
                )
            )
            passed = result["decision"]["status"] == case["expected"] and result[
                "stop_reason"
            ] not in {
                "selection_error",
                "anchor_unavailable",
            }
            if case["hidden_source"]:
                followup = result["evidence"].get("followup", {})
                passed &= (
                    followup.get("source") == case["hidden_source"]
                    and followup.get("coverage") == "unavailable"
                )
            results.append({"expected": case["expected"], "passed": passed, **result})
            print(
                case["id"],
                policy,
                result["decision"]["status"],
                "pass" if passed else "miss",
                result["stop_reason"],
                flush=True,
            )
    metrics = {}
    for policy in args.policies:
        rows = [row for row in results if row["policy"] == policy]
        positives = [row for row in rows if row["expected"] == "observed"]
        missing = [row for row in rows if row["expected"] == "insufficient"]
        metrics[policy] = {
            "cases": len(rows),
            "matched": sum(row["passed"] for row in rows),
            "witnesses_found": sum(row["passed"] for row in positives),
            "positive_cases": len(positives),
            "missing_cases": len(missing),
            "missing_handled": sum(row["passed"] for row in missing),
            "selection_errors": sum(row["stop_reason"] == "selection_error" for row in rows),
            "query_count": sum(row["query_count"] for row in rows),
        }
    artifact = {
        "protocol": "anchor-followup-v1",
        "fixture_sha256": hashlib.sha256(fixture_bytes).hexdigest(),
        "model": model.model if model else None,
        "query_budget": BUDGET,
        "metrics": metrics,
        "results": results,
    }
    args.out.parent.mkdir(parents=True, exist_ok=True)
    with args.out.open("x", encoding="utf-8") as destination:
        json.dump(artifact, destination, ensure_ascii=False, indent=2)
        destination.write("\n")
    print(json.dumps(metrics, ensure_ascii=False), flush=True)


if __name__ == "__main__":
    main()
