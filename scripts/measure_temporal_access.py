"""Measure a fixed, synthetic multi-tenant authorization replay on the local host."""

import argparse
import json
import platform
import resource
import sys
from pathlib import Path
from statistics import median
from time import perf_counter_ns

from accessrisk.temporal_access import TemporalAccess

DAY = 86_400_000
READ_TIME = 8 * DAY
SOURCES = ("membership", "assigned", "permits")


def evidence():
    edges, accesses, coverage, probes = [], [], [], []
    for index in range(64):
        tenant = f"company-{index}"
        group, role, asset = "group:finance", "role:reader", "asset:ledger"

        def edge(source, src, dst, native_id, event=0, operation="add", *, tenant=tenant):
            return {
                "id": native_id,
                "tenant": tenant,
                "source": source,
                "src": src,
                "dst": dst,
                "operation": operation,
                "event_ms": event,
                "seen_ms": event,
            }

        edges.extend(
            (
                edge("assigned", group, role, f"{tenant}-role"),
                edge("permits", role, asset, f"{tenant}-asset"),
            )
        )
        for source in SOURCES:
            coverage.append(
                {
                    "id": f"{tenant}-{source}",
                    "tenant": tenant,
                    "source": source,
                    "through_ms": READ_TIME,
                    "seen_ms": READ_TIME,
                }
            )
        for user in range(512):
            subject = f"user:{user}"
            key = f"{tenant}-user{user}"
            edges.append(edge("membership", subject, group, key + "-member"))
            first = {
                "tenant": tenant,
                "subject": subject,
                "asset": asset,
                "outcome": "read",
                "sensitive": True,
            }
            for slot in range(8):
                stamp = 2 * DAY + slot * 3600_000
                accesses.append(
                    {**first, "id": f"{key}-history{slot}", "event_ms": stamp, "seen_ms": stamp}
                )
            if user % 32 == 0:
                edges.append(
                    edge("membership", subject, group, key + "-removed", READ_TIME - 1000, "remove")
                )
            if user % 32 in (0, 1):
                uid = key + "-probe"
                accesses.append({**first, "id": uid, "event_ms": READ_TIME, "seen_ms": READ_TIME})
                probes.append((uid, "no_path" if user % 32 == 0 else "allowed"))
    return edges, accesses, coverage, probes


def measure():
    edges, accesses, coverage, probes = evidence()
    start = perf_counter_ns()
    index = TemporalAccess(edges, accesses, coverage)
    build_ms = (perf_counter_ns() - start) / 1_000_000
    latency = []
    for _ in range(3):
        for uid, expected in probes:
            start = perf_counter_ns()
            result = index.evaluate(uid, READ_TIME)
            latency.append((perf_counter_ns() - start) / 1_000_000)
            if result["authorization"] != expected or result["behavior"] != "familiar":
                raise RuntimeError(f"Incorrect result for {uid}")
    latency.sort()
    rss = resource.getrusage(resource.RUSAGE_SELF).ru_maxrss
    rss_mb = rss / (1048576 if sys.platform == "darwin" else 1024)
    return {
        "mode": "Synthetic shared identifiers across isolated tenants; local in-memory replay",
        "platform": platform.system(),
        "machine": platform.machine(),
        "python": platform.python_version(),
        "tenants": 64,
        "edges": len(edges),
        "accesses": len(accesses),
        "coverage_records": len(coverage),
        "distinct_probes": len(probes),
        "evaluations": len(latency),
        "mismatches": 0,
        "index_build_ms": round(build_ms, 2),
        "query_p50_ms": round(median(latency), 4),
        "query_p95_ms": round(latency[(len(latency) * 95 + 99) // 100 - 1], 4),
        "process_peak_rss_mib": round(rss_mb, 1),
    }


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--output", type=Path, required=True)
    args = parser.parse_args()
    report = json.dumps(measure(), indent=2) + "\n"
    args.output.write_text(report, encoding="utf-8")
    print(report, end="")


if __name__ == "__main__":
    main()
