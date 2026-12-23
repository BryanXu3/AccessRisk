"""Reproduce the sealed V3 decisions before exporting a redacted two-cutoff review."""

import hashlib
import json
from pathlib import Path

from .artifacts import require_file
from .v3_alignment import build_report, canonical

ARCHIVE = "results/pilot-v3"
RELATIONS = ("membership", "assigned", "permits")
DB_KINDS = ("privilege_probe", "audit", "request_receipt")


def verified_inputs(root: Path) -> tuple[dict, dict, dict, dict]:
    seals = json.loads((root / "RELEASE.json").read_bytes())["artifact_sha256"]

    def read(name):
        path = f"{ARCHIVE}/{name}.json"
        raw = require_file(root, path).read_bytes()
        if hashlib.sha256(raw).hexdigest() != seals[path]:
            raise ValueError(f"V3 release digest mismatch for {path}")
        return json.loads(raw)

    postgres, iam, labels = read("postgres-native"), read("iam-native"), read("controlled-labels")
    report = read("alignment")
    replay = build_report(postgres, iam, labels)
    if canonical(replay["cases"]) != canonical(report["cases"]):
        raise ValueError("V3 revisions do not match the native replay")
    return postgres, iam, labels, report


def _project_revision(version, case, iam, observation):
    cutoff = version["known_ms"]
    occurred = case["occurred_ms"]
    refs = version["refs"]
    sources = {row["id"]: row for row in [*iam["coverage"], *iam["edges"]]}
    events = []
    for ref in refs:
        db_record = ref["kind"] in DB_KINDS
        source = observation if db_record else sources[ref["id"]]
        seen = source["seen_ms"]
        if not ref["event_ms"] <= seen <= cutoff:
            raise ValueError("Evidence clock exceeds the observation or revision cutoff")
        relation = None if db_record else source["source"]
        events.append([ref["event_ms"], ref["kind"], ref["source"], seen, relation])
    windows = [r for r in refs if r["kind"] == "coverage"]
    through = {r["detail"]: r["event_ms"] for r in windows}
    if len(windows) != len(RELATIONS) or through.keys() != set(RELATIONS):
        raise ValueError("Expected one V3 coverage window for each relation")
    revision = {
        key: version[key]
        for key in (
            "classification",
            "db_outcome",
            "db_permission",
            "iam_authorization",
            "known_ms",
            "reason",
            "sha256",
        )
    }
    revision["events"] = sorted(events)
    revision["coverage"] = through
    revision["missing"] = [kind for kind in DB_KINDS if not any(r["kind"] == kind for r in refs)]
    revision["later_membership"] = sorted(
        [edge["event_ms"], edge["operation"]]
        for edge in iam["edges"]
        if edge["source"] == "membership"
        and edge["src"] == case["subject"]
        and occurred < edge["event_ms"] <= cutoff
        and edge["seen_ms"] <= cutoff
    )
    return revision


def _changes(case, iam):
    first, last = case["revisions"]

    # Compare full references, including binding and detail, before suppressing identifiers.
    def database_refs(version):
        return [r for r in version["refs"] if r["kind"] in DB_KINDS]

    if database_refs(first) != database_refs(last):
        raise ValueError("Database evidence changed across V3 revisions")
    old = {r["id"] for r in first["refs"]}
    added = {r["id"] for r in last["refs"]} - old
    membership = [
        {"event_ms": e["event_ms"], "seen_ms": e["seen_ms"], "operation": e["operation"]}
        for e in iam["edges"]
        if e["id"] in added and e["source"] == "membership" and e["src"] == case["subject"]
    ]
    return {
        "membership": membership,
        "unchanged": [r["kind"] for r in database_refs(first)],
        "changed": [
            key
            for key in ("classification", "iam_authorization", "db_outcome", "db_permission")
            if first[key] != last[key]
        ],
    }


def review_cases(root: Path) -> list[dict]:
    postgres, iam, _, report = verified_inputs(root)
    positions = {row["id"]: index for index, row in enumerate(postgres["cases"])}
    cases = []
    for index, case in enumerate(report["cases"]):
        pg_index = positions[case["id"]]
        observation = postgres["cases"][pg_index]
        cases.append(
            {
                "id": case["id"],
                "occurred": case["occurred_ms"],
                "report_index": index,
                "postgres_index": pg_index,
                "versions": [
                    _project_revision(v, case, iam, observation) for v in case["revisions"]
                ],
                "audit_sha256": hashlib.sha256(observation["audit_ref"].encode()).hexdigest(),
                "changes": _changes(case, iam),
            }
        )
    return cases
