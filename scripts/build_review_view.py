"""Export aggregate LANL queues and minimal, verified V3 replay fields for offline use."""

import json
from pathlib import Path

from accessrisk.artifacts import read_checksums, verify_digest
from accessrisk.review_evidence import review_cases
from accessrisk.review_queues import checked_budgets
from accessrisk.routing_comparison import corpora
from accessrisk.routing_comparison import verify as verify_routing

ROOT = Path(__file__).resolve().parents[1]
QUEUES = "results/lanl-review-stability-v1/summary.json"


def build():
    cases = review_cases(ROOT)
    queues = json.loads((ROOT / QUEUES).read_bytes())
    if [r["day"] for r in queues["daily"]] != list(range(8, 29)):
        raise ValueError("Missing daily queues")
    for key, part in queues["partitions"].items():
        rows = [r for r in queues["daily"] if r["partition"] == key]
        for field in ("shared_selected", "fixed_selected", "rolling_selected", "events"):
            if sum(r[field] for r in rows) != part[field]:
                raise ValueError(f"Unexpected totals for {key} / {field}")
    sweep = json.loads((ROOT / "results/lanl-review-budgets-v1/summary.json").read_bytes())
    budgets = checked_budgets(sweep, queues)
    session = json.loads((ROOT / "results/shared-session-v1/summary.json").read_bytes())
    if (
        len(session["observations"]) != session["actual_successful_reads"]
        or session["sessions"] != 1
    ):
        raise ValueError("Invalid shared session evidence")
    routing_dir = "results/routing-comparison-v1"
    manifest = f"{routing_dir}/SHA256SUMS"
    checksums = read_checksums(ROOT, manifest)
    groups = corpora(ROOT)
    trials = []
    for index, filename in enumerate(("run.json", "reverse.json")):
        verify_digest(ROOT, f"{routing_dir}/{filename}", checksums[filename], manifest)
        trial = json.loads((ROOT / routing_dir / filename).read_bytes())
        if trial.get("reverse_order", False) is not bool(index):
            raise ValueError("Routing trial order mismatch")
        if index == 0:
            runtime = trial["runtime"]
        elif trial["runtime"] != runtime:
            raise ValueError("Routing runtime changed across trials")
        trials.append(verify_routing(trial, groups))
    routing, reverse = trials
    routing["changes"] = [
        {"group": name, "index": index, "results": other["results"]}
        for name, rows in routing["sets"].items()
        for index, (first, other) in enumerate(zip(rows, reverse["sets"][name], strict=True))
        if first["results"] != other["results"]
    ]
    data = json.dumps(
        {
            "cases": cases,
            "queues": queues,
            "budgets": budgets,
            "session": session,
            "routing": routing,
        },
        ensure_ascii=False,
        separators=(",", ":"),
    )
    return f"window.reviewSnapshot={data};\n"


if __name__ == "__main__":
    (ROOT / "web/review-data.js").write_text(build())
