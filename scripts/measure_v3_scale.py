"""Measure V3 ingest and case materialization separately on a reproducible load fixture."""

import argparse
import csv
import json
import math
import sqlite3
import subprocess
import sys
import tempfile
from contextlib import closing
from pathlib import Path
from time import perf_counter

from accessrisk.postgres_audit import ASSET, DATABASE, ROLE, ingest
from accessrisk.v3_alignment import build_report, load_json, write_report


def elapsed(start):
    return (perf_counter() - start) * 1000


def p95(values):
    return round(sorted(values)[math.ceil(len(values) * 0.95) - 1], 3)


def generate(directory, target, chunk_size):
    paths = []
    for beginning in range(0, target, chunk_size):
        path = directory / f"audit-{beginning:09d}.csv"
        paths.append(path)
        with path.open("w", newline="", encoding="utf-8") as handle:
            output = csv.writer(handle)
            for index in range(beginning, min(beginning + chunk_size, target)):
                row = [""] * 26
                row[:4] = ["2026-01-01 00:00:00.000 UTC", ROLE, DATABASE, "999"]
                row[5:7] = ["654abc.3e7", str(index + 1)]
                row[11:14] = ["LOG", "00000", f"AUDIT: SESSION,1,1,READ,SELECT,TABLE,{ASSET}"]
                row[22:24] = [f"accessrisk:{index:032x}", "client backend"]
                output.writerow(row)
    return paths


def measure_ingest(directory, count, chunk_size):
    paths = generate(directory, count, chunk_size)
    cut = len(paths) // 2
    first, later = paths[:cut], paths[cut:]
    database = directory / "stress.sqlite3"
    window_ms = []
    for path in first:
        start = perf_counter()
        ingest(database, [path])
        window_ms.append(elapsed(start))
    with closing(sqlite3.connect(database)) as connection:
        initial = connection.execute("SELECT COUNT(*) FROM postgres_event").fetchone()[0]
    startup = perf_counter()
    command = [
        sys.executable,
        "-m",
        "accessrisk.postgres_audit",
        "--database",
        str(database),
        *(str(path) for path in paths),
    ]
    with subprocess.Popen(command, stdout=subprocess.PIPE, stderr=subprocess.PIPE) as worker:
        output, error = worker.communicate(timeout=120)
        if worker.returncode:
            raise RuntimeError(error.decode(errors="replace"))
    recovery_ms = elapsed(startup)
    receipt = json.loads(output)
    duplicate = ingest(database, later)
    if initial != cut * chunk_size or receipt["total"] != count or duplicate["added"] != 0:
        raise RuntimeError("Restarted importer did not reconcile the input count.")
    return {
        "records": count,
        "window_records": chunk_size,
        "first_half_windows": len(first),
        "first_half_ingest_rows_per_second": round(initial * 1000 / sum(window_ms), 1),
        "first_half_window_ms_p95": p95(window_ms),
        "retained_before_restart": initial,
        "recovered_after_restart": receipt["added"],
        "restart_catchup_ms_including_process_start": round(recovery_ms, 3),
        "replay_new_records": duplicate["added"],
        "generated_source": "Synthetic pgAudit READ-shaped CSV records, unique line and request IDs",
    }


def measure_case(native, repetitions):
    source = load_json(native / "postgres-native.json")
    iam = load_json(native / "iam-native.json")
    labels = load_json(native / "controlled-labels.json")
    multiplier = 48
    observations, repeated_labels = [], {}
    for run in range(multiplier):
        for case in source["cases"]:
            suffix = f".load-{run:03d}"
            record = dict(case)
            for key in ("id", "request_id", "audit_ref", "receipt_ref", "privilege_ref"):
                if record[key]:
                    record[key] += suffix
            observations.append(record)
            if case["id"] in labels:
                repeated_labels[record["id"]] = labels[case["id"]]
    latencies = []
    for _ in range(repetitions):
        started = perf_counter()
        report = build_report({"cases": observations}, iam, repeated_labels)
        latencies.append(elapsed(started))
        if report["summary"]["drift"] != multiplier or report["summary"]["unknown"] != multiplier:
            raise RuntimeError("The case batch failed its deterministic controls.")
    return {
        "case_candidates_per_batch": len(observations),
        "repetitions": repetitions,
        "evaluation_ms_p95": p95(latencies),
        "evaluation_cases_per_second_median": round(
            len(observations) * 1000 / sorted(latencies)[len(latencies) // 2], 1
        ),
        "source": "Repeated bounded V3 fixture for code path timing; no independent accuracy samples",
        "excludes": ["native source delivery", "HTTP", "operator", "Agent"],
    }


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--native-dir", type=Path, required=True)
    parser.add_argument("--output", type=Path, required=True)
    parser.add_argument("--events", type=int, default=100_000)
    parser.add_argument("--window", type=int, default=5_000)
    parser.add_argument("--repetitions", type=int, default=20)
    args = parser.parse_args()
    if not 100 <= args.window <= 10_000 or not 2 * args.window <= args.events <= 1_000_000:
        parser.error("Choose two or more sized windows within the benchmark bounds.")
    if not 1 <= args.repetitions <= 200 or args.events % args.window:
        parser.error("Choose complete windows and 1 to 200 repetitions.")
    with tempfile.TemporaryDirectory(prefix="accessrisk-v3-scale-") as scratch:
        result = {
            "intake": measure_ingest(Path(scratch), args.events, args.window),
            "alignment": measure_case(args.native_dir, args.repetitions),
            "scope": "Single-machine controlled measurements; ingest load and case materialization measured separately.",
        }
        write_report(args.output, result)
        print(json.dumps(result))


if __name__ == "__main__":
    main()
