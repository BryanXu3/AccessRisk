"""Compare free source selection with a fixed first database lookup on identical cases."""

import argparse
import hashlib
import http.client
import json
from dataclasses import asdict
from pathlib import Path

from .ollama_triage import DEFAULT_MODEL, OllamaChat
from .routing_cases import supplemental_corpus
from .v3_alignment import snapshot_view
from .v3_investigation import (
    BUDGET,
    InvalidToolCall,
    Observation,
    Scenario,
    constructed_corpus,
    investigate,
    score_attempt,
)

PROTOCOL = "database-first-v1"
POLICIES = ("keyword", "agent", "keyword_first", "agent_first")
ALIGNMENT = "results/pilot-v3/alignment.json"
QUESTION = (
    "Did the SQL read allowed by the engine agree with the IAM authorization decision "
    "for this operation at the time it happened?"
)


def native_pair(root: Path) -> tuple[Scenario, ...]:
    """Reuse two V3 evidence cutoffs without sending any native identifiers to a model."""
    raw = (root / ALIGNMENT).read_bytes()
    seals = json.loads((root / "RELEASE.json").read_bytes())["artifact_sha256"]
    if hashlib.sha256(raw).hexdigest() != seals[ALIGNMENT]:
        raise ValueError("Unrecognized V3 alignment source")
    report = json.loads(raw)
    case = snapshot_view(report, report["tenant"], "finance-drift")
    result = []
    for revision, expected_iam in zip(case["revisions"], ("unknown", "no_path"), strict=True):
        if (
            revision["db_outcome"] != "read"
            or revision["iam_authorization"] != expected_iam
            or not any(r["kind"] == "request_receipt" for r in revision["refs"])
        ):
            raise ValueError("Unexpected evidence in finance-drift")
        missing = expected_iam == "unknown"
        records = {"database": Observation("native:db", "allowed")}
        if not missing:
            records["authorization"] = Observation("native:iam", "deny")
        result.append(
            Scenario(
                "finance-drift-r" + str(revision["revision"]),
                QUESTION,
                ("database", "authorization"),
                records,
                "unknown" if missing else "drift",
                "mandatory_evidence_missing" if missing else "authorization_mismatch",
                () if missing else ("native:db", "native:iam"),
                "authorization" if missing else None,
            )
        )
    return tuple(result)


def corpora(root: Path) -> dict:
    return {
        "native": native_pair(root),
        "original": constructed_corpus(),
        "supplemental": supplemental_corpus(),
    }


def corpus_digest(groups: dict) -> str:
    data = {key: [asdict(case) for case in cases] for key, cases in groups.items()}
    return hashlib.sha256(json.dumps(data, sort_keys=True).encode()).hexdigest()


def run_case(case: Scenario, policy: str, model=None) -> dict:
    if policy not in POLICIES or policy.startswith("agent") != (model is not None):
        raise ValueError("Invalid model and policy combination")
    attempt = score_attempt(
        case,
        investigate(
            case.question,
            case.required,
            case.records.get,
            model=model,
            database_first=policy.endswith("_first"),
        ),
    )
    trace = []
    for step in attempt["trace"]:
        if "error" in step:
            if step["error"] == "ollama_request_failed":
                raise RuntimeError("Local model unavailable, experiment interrupted")
            trace.append({"source": None, "status": "error", "fact": None, "error": step["error"]})
        else:
            trace.append({"source": step["source"], **step["result"]})
    return {
        "trace": trace,
        "decision": attempt["decision"]["status"],
        **{k: attempt[k] for k in ("grounded", "exact", "model_calls", "source_calls")},
    }


def describe(case: Scenario) -> dict:
    return {
        "id": case.case_id,
        "question": case.question,
        "required": list(case.required),
        "missing": case.missing,
        "expected": case.expected_status,
    }


def summarize(rows: list[dict]) -> dict:
    totals = {}
    for policy in POLICIES:
        attempts = [row["results"][policy] for row in rows]
        totals[policy] = {
            k: sum(attempt[k] for attempt in attempts)
            for k in ("exact", "grounded", "model_calls", "source_calls")
        }
        totals[policy]["wrong_attributions"] = sum(
            not item["exact"] and item["decision"] != "unknown" for item in attempts
        )
    return totals


def compare(groups: dict, model, *, reverse_order: bool = False) -> dict:
    sets = {}
    for name, cases in groups.items():
        rows = []
        for i, case in enumerate(cases):
            # Alternate which model variant runs first. No conversation is shared across cases.
            order = POLICIES if (i % 2 == 0) != reverse_order else POLICIES[::-1]
            results = {
                policy: run_case(case, policy, model if policy.startswith("agent") else None)
                for policy in order
            }
            rows.append(describe(case) | {"results": results})
        sets[name] = rows
    return {
        "protocol": PROTOCOL,
        "budget": BUDGET,
        "model": model.model,
        "corpus_sha256": corpus_digest(groups),
        "sets": sets,
        "metrics": {name: summarize(rows) for name, rows in sets.items()},
    }


class RecordedChoices:
    """Re-run the real evidence checks with only the recorded tool names as input."""

    def __init__(self, steps):
        self.steps = iter(steps)

    def chat(self, messages, *, tools):
        step = next(self.steps, None)
        if not step:
            raise ValueError("Missing model choice")
        if step["status"] == "error":
            if step["error"] not in {
                "invalid_tool_call_count",
                "invalid_tool_call_shape",
                "invalid_tool_name_or_arguments",
            }:
                raise ValueError("Unrecognized selection failure")
            raise InvalidToolCall(step["error"])
        return {"tool_calls": [{"function": {"name": "read_" + step["source"], "arguments": {}}}]}


def verify(report: dict, groups: dict) -> dict:
    if (
        report["protocol"] != PROTOCOL
        or report["model"] != DEFAULT_MODEL
        or report["budget"] != BUDGET
        or report["corpus_sha256"] != corpus_digest(groups)
        or set(report["sets"]) != set(groups)
    ):
        raise ValueError("Routing experiment protocol or corpus mismatch")
    for name, cases in groups.items():
        rows = report["sets"][name]
        for case, row in zip(cases, rows, strict=True):
            if row.keys() != {*describe(case), "results"} or set(row["results"]) != set(POLICIES):
                raise ValueError("Unexpected routing fields")
            if any(row[k] != value for k, value in describe(case).items()):
                raise ValueError("Experiment case mismatch")
            for policy, result in row["results"].items():
                model = None
                if policy.startswith("agent"):
                    offset = int(policy.endswith("_first"))
                    model = RecordedChoices(result["trace"][offset:])
                if run_case(case, policy, model) != result:
                    raise ValueError(f"Evidence mismatch for {case.case_id} / {policy}")
        if summarize(rows) != report["metrics"][name]:
            raise ValueError("Routing aggregate mismatch")
    return {"model": report["model"], "sets": report["sets"]}


def local_model() -> dict:
    conn = http.client.HTTPConnection("127.0.0.1", 11434, timeout=5)
    try:
        conn.request("GET", "/api/tags")
        models = json.load(conn.getresponse())["models"]
        conn.request("GET", "/api/version")
        version = json.load(conn.getresponse())["version"]
    finally:
        conn.close()
    match = next((m for m in models if m["name"] == DEFAULT_MODEL), None)
    if not match or match.get("remote_host") or match.get("remote_model"):
        raise RuntimeError("Local model is not installed")
    return {"ollama": version, "model_digest": match["digest"]}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--output", type=Path, required=True)
    parser.add_argument(
        "--reverse-order", action="store_true", help="Invert policy order within every case"
    )
    args = parser.parse_args()
    if args.output.exists():
        parser.error("Choose an unused output path to retain previous trials")
    groups = corpora(Path.cwd())
    runtime = local_model()
    print(runtime, corpus_digest(groups), flush=True)
    report = compare(
        groups, OllamaChat(DEFAULT_MODEL, timeout=120), reverse_order=args.reverse_order
    )
    if args.reverse_order:
        report["reverse_order"] = True
    if runtime != local_model():
        raise RuntimeError("Local model changed during trial")
    verify(report, groups)
    args.output.parent.mkdir(exist_ok=True, parents=True)
    with args.output.open("x") as stream:
        json.dump(report | {"runtime": runtime}, stream, indent=2, ensure_ascii=False)
        stream.write("\n")
    print(json.dumps(report["metrics"], indent=2))


if __name__ == "__main__":
    main()
