"""Compare three defensive access detection approaches on controlled synthetic cases."""

import argparse
import json
import random
from collections import Counter, defaultdict
from dataclasses import dataclass
from pathlib import Path

from .temporal_access import TemporalAccess

HOUR = 3_600_000
DAY = 24 * HOUR
FIRST_EVENT = 1_790_000_000_000
SOURCES = ("membership", "assigned", "permits")
SCENARIOS = {
    "familiar_authorized": False,
    "novel_authorized": False,
    "familiar_no_path": True,
    "novel_no_path": True,
    "later_grant": True,
    "alternate_inherited_path": False,
    "earlier_revoke": True,
    "later_revoke": False,
    "cold_no_path": True,
    "denied_read": False,
    "nonsensitive_read": False,
}
APPROACHES = {
    "rolling_behavior": "Alert on an unseen asset after at least three prior reads.",
    "latest_relationship": "Alert when the latest visible relationship graph has no grant path.",
    "dual_time": "Alert on no grant path at the read timestamp using evidence known at cutoff.",
}


@dataclass(frozen=True)
class Case:
    access: dict
    scenario: str
    delayed_source: str | None
    cutoffs: dict[str, int]
    actionable: bool


def _access(
    access_id: str,
    tenant: str,
    subject: str,
    asset: str,
    timestamp: int,
    *,
    outcome: str = "read",
    sensitive: bool = True,
) -> dict:
    return {
        "id": access_id,
        "tenant": tenant,
        "subject": subject,
        "asset": asset,
        "event_ms": timestamp,
        "seen_ms": timestamp,
        "outcome": outcome,
        "sensitive": sensitive,
    }


def _matrix() -> tuple[list[dict], list[dict], list[dict], list[Case]]:
    rng = random.Random(314159)
    edges, accesses, coverage, cases = [], [], [], []
    sequences = iter(rng.sample(range(100_000, 999_999), 6_000))

    def token(prefix: str) -> str:
        return f"{prefix}:{next(sequences)}"

    for _ in range(4):
        tenant = token("tenant")
        for variant, delayed in enumerate((None, *SOURCES) * 2):
            when = FIRST_EVENT + variant * 10 * DAY
            pending, recovered = when + HOUR, when + 4 * HOUR
            for source in SOURCES:
                coverage.append(
                    {
                        "id": token("coverage"),
                        "tenant": tenant,
                        "source": source,
                        "through_ms": when - 3 * HOUR if source == delayed else when,
                        "seen_ms": pending,
                    }
                )
                if source == delayed:
                    coverage.append(
                        {
                            "id": token("coverage"),
                            "tenant": tenant,
                            "source": source,
                            "through_ms": when,
                            "seen_ms": recovered,
                        }
                    )

            def edge(
                source: str,
                src: str,
                dst: str,
                at: int,
                operation: str = "add",
                *,
                tenant: str = tenant,
                delayed: str | None = delayed,
                recovered: int = recovered,
                when: int = when,
            ) -> None:
                seen = recovered if source == delayed and at > when - 3 * HOUR else at
                edges.append(
                    {
                        "id": token("edge"),
                        "tenant": tenant,
                        "source": source,
                        "src": src,
                        "dst": dst,
                        "operation": operation,
                        "event_ms": at,
                        "seen_ms": seen,
                    }
                )

            for scenario, actionable in SCENARIOS.items():
                subject, group, backup, role, asset = [
                    token(prefix) for prefix in ("user", "group", "group", "role", "asset")
                ]

                if scenario not in {
                    "familiar_no_path",
                    "novel_no_path",
                    "cold_no_path",
                    "denied_read",
                    "nonsensitive_read",
                }:
                    edge("membership", subject, group, when - DAY)
                    assigned_at = when - 2 * HOUR if scenario == "novel_authorized" else when - DAY
                    edge("assigned", group, role, assigned_at)
                    if scenario == "alternate_inherited_path":
                        edge("membership", subject, backup, when - DAY)
                        edge("assigned", backup, role, when - DAY)
                        edge("membership", subject, group, when - 2 * HOUR, "remove")
                    grant_time = when + HOUR // 2 if scenario == "later_grant" else when - DAY
                    edge("permits", role, asset, grant_time)
                    if scenario == "earlier_revoke":
                        edge("permits", role, asset, when - 2 * HOUR, "remove")
                    if scenario == "later_revoke":
                        edge("permits", role, asset, when + HOUR // 2, "remove")

                history_count = 1 if scenario == "cold_no_path" else 3
                for days_ago in range(1, history_count + 1):
                    previous_asset = (
                        token("asset")
                        if scenario in {"novel_authorized", "novel_no_path"}
                        else asset
                    )
                    accesses.append(
                        _access(
                            token("read"),
                            tenant,
                            subject,
                            previous_asset,
                            when - days_ago * DAY,
                        )
                    )

                current = _access(
                    token("read"),
                    tenant,
                    subject,
                    asset,
                    when,
                    outcome="denied" if scenario == "denied_read" else "read",
                    sensitive=scenario != "nonsensitive_read",
                )
                accesses.append(current)
                cases.append(
                    Case(
                        current,
                        scenario,
                        delayed,
                        {
                            "pending": pending,
                            "recovered": recovered,
                        },
                        actionable,
                    )
                )
    return edges, accesses, coverage, cases


def _behavior_only(accesses: list[dict], read: dict, known_ms: int) -> str:
    prior = [
        row
        for row in accesses
        if row["tenant"] == read["tenant"]
        and row["subject"] == read["subject"]
        and row["outcome"] == "read"
        and row["seen_ms"] <= known_ms
        and read["event_ms"] - 7 * DAY <= row["event_ms"] < read["event_ms"]
    ]
    if len(prior) < 3:
        return "insufficient_history"
    return "clear" if any(row["asset"] == read["asset"] for row in prior) else "alert"


def _latest_relationship(edges: list[dict], coverage: list[dict], read: dict, known_ms: int) -> str:
    supported = {
        row["source"]
        for row in coverage
        if row["tenant"] == read["tenant"]
        and row["seen_ms"] <= known_ms
        and row["through_ms"] >= read["event_ms"]
    }
    if not set(SOURCES) <= supported:
        return "coverage_abstention"

    active: dict[tuple[str, str, str], dict] = {}
    for row in sorted(edges, key=lambda item: (item["event_ms"], item["seen_ms"], item["id"])):
        if row["tenant"] == read["tenant"] and row["seen_ms"] <= known_ms:
            active[row["source"], row["src"], row["dst"]] = row

    adjacency = defaultdict(set)
    for (_, src, dst), row in active.items():
        if row["operation"] == "add":
            adjacency[src].add(dst)
    pending = [read["subject"]]
    visited = set(pending)
    while pending:
        candidates = adjacency[pending.pop()] - visited
        if read["asset"] in candidates:
            return "clear"
        visited.update(candidates)
        pending.extend(candidates)
    return "alert"


def _metrics(rows: list[dict], approach: str) -> dict:
    eligible = [row for row in rows if row["eligible"]]
    positives = [row for row in eligible if row["actionable"]]
    negatives = [row for row in eligible if not row["actionable"]]
    tp = sum(row[approach] == "alert" for row in positives)
    fp = sum(row[approach] == "alert" for row in negatives)
    abstained = [
        row for row in eligible if row[approach] in {"coverage_abstention", "insufficient_history"}
    ]
    return {
        "eligible": len(eligible),
        "actionable": len(positives),
        "tp": tp,
        "fp": fp,
        "fn": len(positives) - tp,
        "tn": sum(row[approach] == "clear" for row in negatives),
        "alert_work_count": tp + fp,
        "coverage_abstentions": sum(row[approach] == "coverage_abstention" for row in abstained),
        "insufficient_history": sum(row[approach] == "insufficient_history" for row in abstained),
        "actionable_abstentions": sum(row["actionable"] for row in abstained),
    }


def run_temporal_benchmark() -> dict:
    edges, accesses, coverage, cases = _matrix()
    engine = TemporalAccess(edges, accesses, coverage)
    cutoffs = {}
    for cutoff in ("pending", "recovered"):
        rows = []
        for case in cases:
            read = case.access
            known_ms = case.cutoffs[cutoff]
            eligible = read["outcome"] == "read" and read["sensitive"]
            result = engine.evaluate(read["id"], known_ms)
            decision = {
                "unexplained_access": "alert",
                "coverage_gap": "coverage_abstention",
            }.get(result["classification"], "clear")
            row = {
                "access_id": read["id"],
                "tenant": read["tenant"],
                "scenario": case.scenario,
                "delayed_source": case.delayed_source,
                "event_ms": read["event_ms"],
                "known_ms": known_ms,
                "eligible": eligible,
                "actionable": case.actionable,
                "authorization": result["authorization"],
                "behavior": result["behavior"],
                "classification": result["classification"],
                "missing_sources": result["missing_sources"],
                "rolling_behavior": _behavior_only(accesses, read, known_ms)
                if eligible
                else "excluded",
                "latest_relationship": (
                    _latest_relationship(edges, coverage, read, known_ms)
                    if eligible
                    else "excluded"
                ),
                "dual_time": decision if eligible else "excluded",
            }
            rows.append(row)
        cutoffs[cutoff] = {
            "metrics": {approach: _metrics(rows, approach) for approach in APPROACHES},
            "classifications": dict(Counter(row["classification"] for row in rows)),
            "by_scenario": {
                scenario: {
                    approach: _metrics(
                        [row for row in rows if row["scenario"] == scenario], approach
                    )
                    for approach in APPROACHES
                }
                for scenario in SCENARIOS
            },
            "rows": rows,
        }

    return {
        "protocol": "synthetic-temporal-access-v1",
        "limitations": [
            "Synthetic mechanism benchmark with correlated scenario repetitions.",
            "Actionable truth comes from scenario construction, not human incident labels.",
            "Metrics do not estimate field performance, incident prevalence, or analyst effort.",
        ],
        "truth_definition": "A successful sensitive read with no grant path at its event time.",
        "scenario_truth": SCENARIOS,
        "matrix": {
            "candidate_reads": len(cases),
            "history_reads": len(accesses) - len(cases),
            "tenants": 4,
            "timing_repetitions": 2,
            "delay_variants": ["none", *SOURCES],
            "eligible_reads": sum(
                case.access["sensitive"] and case.access["outcome"] == "read" for case in cases
            ),
        },
        "approaches": APPROACHES,
        "scoring": {
            "history": "Seven event-time days, strictly earlier, successful visible reads, minimum 3.",
            "scope": "Successful sensitive reads only.",
            "cutoffs": "Pending is one hour after each read; recovered is four hours after it.",
            "coverage": (
                "The relationship approaches use the same source watermarks to require coverage through the access timestamp. "
                "Behavior-only does not consume relationship telemetry."
            ),
            "false_negatives": "Actionable cases without an alert, including abstentions.",
            "true_negatives": "Eligible non-actionable cases with a clear decision.",
            "alert_work_count": "All emitted alerts, regardless of synthetic truth.",
            "novel_authorized": "Recorded as behavioral context by dual time and excluded from its alerts.",
        },
        "cutoffs": cutoffs,
    }


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--output", required=True, type=Path)
    args = parser.parse_args()
    artifact = run_temporal_benchmark()
    args.output.parent.mkdir(parents=True, exist_ok=True)
    args.output.write_text(json.dumps(artifact, indent=2, sort_keys=True) + "\n", encoding="utf-8")


if __name__ == "__main__":
    main()
