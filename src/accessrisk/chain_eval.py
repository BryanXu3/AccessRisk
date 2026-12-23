"""Replay frozen two-source investigations at the same query budget."""

import argparse
import hashlib
import json
from pathlib import Path

from .chain_contract import TASKS, validate_chain
from .device_review import review
from .evidence_chain import POLICIES, investigate
from .ollama_triage import OllamaChat
from .triage import DEFAULT_MODEL
from .triage_evidence import EvidenceStore

FIXTURES = Path("results/triage-v4/cases.json")


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--model", default=DEFAULT_MODEL)
    parser.add_argument("--case", help="Replay just one fixture ID")
    parser.add_argument("--policies", nargs="+", choices=POLICIES, default=POLICIES)
    parser.add_argument("--budget", type=int, choices=(1, 2), default=2)
    parser.add_argument("--out", type=Path, required=True)
    args = parser.parse_args()
    if args.out.exists():
        parser.error("--out must be a new file")
    payload = FIXTURES.read_bytes()
    fixtures = [row for row in json.loads(payload) if args.case is None or row["id"] == args.case]
    if not fixtures or len({row["id"] for row in fixtures}) != len(fixtures):
        parser.error("Expected at least one fixture with unique IDs")
    if len(set(args.policies)) != len(args.policies):
        parser.error("Expected unique policies")
    model = OllamaChat(args.model) if "agent" in args.policies else None
    results = []
    scores = Path("runs/device-ablation-v2/test_scores.parquet")
    for row in fixtures:
        day, rank, task = row["day"], row["rank"], row["task"]
        candidates = review(scores, Path("data/staged_device"), day, rank)
        if len(candidates) != rank or candidates[-1]["account"] != row["account"]:
            raise ValueError(f"Ranked case no longer matches {row['id']}")
        store = EvidenceStore(Path("data/raw"), day, row["account"])
        src_a, _, src_b, _ = TASKS[task]
        complete = {source: store.query(source) for source in (src_a, src_b)}
        if row["hidden_source"]:
            del complete[row["hidden_source"]]
        # Check the independently frozen SQL expectation against the live evidence contract.
        validate_chain(
            task, complete, {"status": row["expected"], "evidence_refs": row["witness_refs"]}
        )
        for policy in args.policies:
            # Use a fresh store per arm so a preceding arm does not warm its case-local cache.
            result = investigate(
                task,
                EvidenceStore(Path("data/raw"), day, row["account"]),
                policy,
                model if policy == "agent" else None,
                budget=args.budget,
                hidden_source=row["hidden_source"],
            )
            matched = result["decision"]["status"] == row["expected"]
            results.append(
                {
                    "fixture_id": row["id"],
                    "task": task,
                    "expected": row["expected"],
                    "matched": matched,
                    "hidden_source": row["hidden_source"],
                    **result,
                }
            )
            print(
                row["id"],
                policy,
                result["decision"]["status"],
                result["query_count"],
                result["stop_reason"],
                flush=True,
            )
    metrics = {}
    for policy in args.policies:
        rows = [row for row in results if row["policy"] == policy]
        observed = [row for row in rows if row["expected"] == "observed"]
        missing = [row for row in rows if row["expected"] == "insufficient"]
        metrics[policy] = {
            "cases": len(rows),
            "matched": sum(row["matched"] for row in rows),
            "matches_without_error": sum(
                row["matched"] and row["stop_reason"] != "selection_error" for row in rows
            ),
            "witnesses_found": sum(row["matched"] for row in observed),
            "positive_cases": len(observed),
            "missing_handled": sum(
                row["matched"]
                and row["stop_reason"] != "selection_error"
                and row["evidence"].get(row["hidden_source"], {}).get("coverage") == "unavailable"
                for row in missing
            ),
            "missing_cases": len(missing),
            "source_queries": sum(row["query_count"] for row in rows),
            "selection_errors": sum(row["stop_reason"] == "selection_error" for row in rows),
        }
    artifact = {
        "protocol": "two-source-triage-v1",
        "fixtures_sha256": hashlib.sha256(payload).hexdigest(),
        "model": args.model if model is not None else None,
        "query_budget": args.budget,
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
