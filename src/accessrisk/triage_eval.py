"""Replay a small, fixed set of pipeline checks for local evidence triage."""

import argparse
import json
from pathlib import Path

from .device_review import review
from .ollama_triage import OllamaChat
from .triage import DEFAULT_MODEL, MODES, run_triage
from .triage_evidence import EvidenceStore

# The expected value describes only file-log observability, not a CERT incident label.
CASES = (
    ("copy-observed", "2011-02-06", 1, None, "observed"),
    ("complete-empty", "2011-02-12", 4, None, "not_observed"),
    ("missing-file-log", "2011-02-06", 1, "file", "insufficient"),
)
QUERY_BUDGET = 2


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--model", default=DEFAULT_MODEL)
    parser.add_argument("--modes", nargs="+", choices=MODES, default=MODES)
    parser.add_argument("--out", type=Path, required=True)
    args = parser.parse_args()
    if args.out.exists():
        parser.error("--out must be a new file")
    staged = Path("data/staged_device")
    scores = Path("runs/device-ablation-v2/test_scores.parquet")
    rows = []
    local_model = OllamaChat(args.model)
    for scenario, day, rank, hidden_source, expected in CASES:
        candidates = review(scores, staged, day, rank)
        if len(candidates) != rank:
            raise ValueError(f"Missing ranked case {scenario}")
        case = candidates[-1]
        for mode in args.modes:
            result = run_triage(
                case,
                EvidenceStore(Path("data/raw"), day, case["account"]),
                mode,
                None if mode == "template" else local_model,
                QUERY_BUDGET,
                hidden_source,
            )
            matched = result["report"]["status"] == expected
            rows.append({"scenario": scenario, "expected": expected, "matched": matched, **result})
            print(
                scenario,
                mode,
                result["report"]["status"],
                result["outcome"],
                result["elapsed_seconds"],
                flush=True,
            )
    output = {
        "protocol": "file-copy-triage-smoke-v1",
        "model": args.model,
        "query_budget_including_initial": QUERY_BUDGET,
        "results": rows,
    }
    args.out.parent.mkdir(parents=True, exist_ok=True)
    with args.out.open("x", encoding="utf-8") as destination:
        json.dump(output, destination, ensure_ascii=False, indent=2)
        destination.write("\n")


if __name__ == "__main__":
    main()
