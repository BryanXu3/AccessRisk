"""Recompute the local two-cutoff evidence demo from frozen normalized inputs."""

import argparse
import json
from pathlib import Path

from .temporal_access import TemporalAccess

NATIVE_REPORT = Path("results/temporal-access-v1/native.json")
BENCHMARK_REPORT = Path("results/temporal-access-v1/benchmark.json")
MAX_REPORT_BYTES = 2 * 1024 * 1024


def _load(path: Path) -> dict:
    with path.open("rb") as source:
        payload = source.read(MAX_REPORT_BYTES + 1)
    if len(payload) > MAX_REPORT_BYTES:
        raise ValueError("Temporal evidence report is too large")
    result = json.loads(payload)
    if not isinstance(result, dict):
        raise TypeError("Invalid temporal evidence report")
    return result


def evaluate_cases(native: dict) -> list[dict]:
    inputs = native["inputs"]
    index = TemporalAccess(inputs["edges"], inputs["accesses"], inputs["coverage"])
    cases = []
    for item in native["cases"]:
        first = index.evaluate(item["id"], item["first"]["known_ms"])
        revised = index.evaluate(item["id"], item["revised"]["known_ms"])
        if first != item["first"] or revised != item["revised"]:
            raise ValueError("Temporal re-evaluation differs from the recorded result")
        projected = dict(item)
        probe = projected.pop("latest_state_probe", None)
        if probe:
            current_index = TemporalAccess(inputs["edges"], [probe], inputs["coverage"])
            current = current_index.evaluate(probe["id"], revised["known_ms"])
            if current["authorization"] != item["latest_state_authorization"]:
                raise ValueError("Latest-state contrast differs from the recorded result")
        cases.append({**projected, "first": first, "revised": revised})
    return cases


def access_evidence(root: Path) -> dict:
    path = root / NATIVE_REPORT
    if not path.is_file():
        return {"available": False}
    native = _load(path)
    result = {
        "available": True,
        "source_note": native["source_note"],
        "cases": evaluate_cases(native),
        "metrics": native["metrics"],
    }
    benchmark_path = root / BENCHMARK_REPORT
    if benchmark_path.is_file():
        benchmark = _load(benchmark_path)
        result["benchmark"] = {
            "candidates": benchmark["matrix"]["candidate_reads"],
            "eligible": benchmark["matrix"]["eligible_reads"],
            "positives": benchmark["cutoffs"]["recovered"]["metrics"]["dual_time"]["actionable"],
            "cutoffs": {
                key: benchmark["cutoffs"][key]["metrics"] for key in ("pending", "recovered")
            },
        }
    return result


def evaluate_batch(batch: dict) -> list[dict]:
    inputs = batch["inputs"]
    queries = batch["queries"]
    if not isinstance(queries, list) or not 1 <= len(queries) <= 1000:
        raise ValueError("Provide between 1 and 1000 evidence queries")
    index = TemporalAccess(inputs["edges"], inputs["accesses"], inputs["coverage"])
    answers = []
    for query in queries:
        if not isinstance(query, dict) or query.keys() != {"id", "known_ms"}:
            raise ValueError("A query must contain id and known_ms")
        answers.append(index.evaluate(query["id"], query["known_ms"]))
    return answers


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--input", required=True, type=Path)
    args = parser.parse_args()
    try:
        answers = evaluate_batch(_load(args.input))
    except (KeyError, OSError, TypeError, ValueError) as error:
        parser.exit(1, f"Could not evaluate the evidence batch: {error}\n")
    print(json.dumps({"results": answers}, ensure_ascii=False, indent=2))


if __name__ == "__main__":
    main()
