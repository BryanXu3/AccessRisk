"""Compare expected IAM permission with an observed PostgreSQL read at event time."""

import argparse
import hashlib
import json
import os
import re
import tempfile
from pathlib import Path

from .clock_scope import clock_candidates
from .postgres_audit import VERIFIED_BINDINGS
from .temporal_access import TemporalAccess

IDENTIFIER = re.compile(r"[A-Za-z0-9_.:-]{1,192}")
MAX_REPORT_BYTES = 8 * 1024 * 1024
CASE_CLASSES = {
    "permission_drift": "drift",
    "aligned_access": "allowed",
    "blocked_access": "denied",
    "alignment_unknown": "unknown",
}
_WINDOWS = ("membership", "assigned", "permits")
_OUTCOME_METADATA = {
    "read": ("relation_select", "00000"),
    "denied": ("insufficient_privilege", "42501"),
}


def load_json(path: Path) -> dict:
    with path.open("rb") as source:
        data = source.read(MAX_REPORT_BYTES + 1)
    if len(data) > MAX_REPORT_BYTES:
        raise ValueError("The evidence package exceeds its size limit.")
    result = json.loads(data)
    if not isinstance(result, dict):
        raise TypeError("An evidence package must be an object.")
    return result


def canonical(value) -> bytes:
    return json.dumps(
        value, sort_keys=True, ensure_ascii=True, separators=(",", ":"), allow_nan=False
    ).encode()


def digest(value) -> str:
    return hashlib.sha256(canonical(value)).hexdigest()


def write_report(path: Path, report: dict) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    descriptor, filename = tempfile.mkstemp(prefix=".alignment-", dir=path.parent)
    try:
        with os.fdopen(descriptor, "wb") as handle:
            handle.write(canonical(report) + b"\n")
            handle.flush()
            os.fsync(handle.fileno())
        os.replace(filename, path)
    finally:
        Path(filename).unlink(missing_ok=True)


def stamp(value) -> int:
    if type(value) is not int or not 0 <= value <= 9_007_199_254_740_991:
        raise ValueError("Invalid event or visibility clock.")
    return value


def evidence_id(value) -> str:
    if not isinstance(value, str) or not IDENTIFIER.fullmatch(value):
        raise ValueError("Invalid evidence identifier.")
    return value


def _validate_observation(case: dict) -> None:
    for field in ("id", "request_id", "subject", "asset", "db_role"):
        evidence_id(case[field])
    for field in ("audit_ref", "receipt_ref", "privilege_ref"):
        if case[field] is not None:
            evidence_id(case[field])
    if not case["subject"].startswith("user:") or not case["asset"].startswith("asset:"):
        raise ValueError("Normalize business subjects and assets before alignment.")
    if stamp(case["seen_ms"]) < stamp(case["occurred_ms"]):
        raise ValueError("Database evidence is visible before it occurred.")
    if case["db_outcome"] not in ("read", "denied", "unknown") or case["db_permission"] not in (
        "allowed",
        "denied",
        "unknown",
    ):
        raise ValueError("Unsupported database outcome or privilege state.")


def _bound_outcome(case):
    outcome = case["db_outcome"]
    if outcome == "unknown" or not (case["audit_ref"] and case["receipt_ref"]):
        return "unknown"
    details = case.get("details", {})
    if (
        "request_binding_status" in details
        and details["request_binding_status"] not in VERIFIED_BINDINGS
    ):
        return "unknown"
    audit_kind, sqlstate = _OUTCOME_METADATA[outcome]
    if any(
        key in details and details[key] != expected
        for key, expected in (
            ("audit_kind", audit_kind),
            ("receipt_sqlstate", sqlstate),
        )
    ):
        return "unknown"
    if "receipt_finished_ms" in details:
        finished = details["receipt_finished_ms"]
        if finished is None or stamp(finished) < case["occurred_ms"]:
            return "unknown"
    return outcome


def _temporal_row(case, tenant, *, suffix="", event_ms=None):
    return {
        "id": case["id"] + suffix,
        "tenant": tenant,
        "subject": case["subject"],
        "asset": case["asset"],
        "event_ms": case["occurred_ms"] if event_ms is None else event_ms,
        "seen_ms": case["seen_ms"],
        # Unknown database outcomes still need an IAM path, without entering read history.
        "outcome": "read" if case["db_outcome"] == "read" else "denied",
        "sensitive": True,
    }


def _reference(id_, source, kind, timestamp, detail):
    return {"id": id_, "source": source, "kind": kind, "event_ms": timestamp, "detail": detail}


def _iam_references(evidence, native_refs):
    refs = []
    for kind, edges in (
        ("authorization_path", evidence["path"]),
        ("withdrawal", evidence["withdrawn_edges"]),
    ):
        for edge in edges:
            native = native_refs.get(edge["id"])
            source = "catalog" if edge["source"] == "permits" else "iam"
            detail = f"{edge['src']} → {edge['dst']} · {edge['operation']}"
            if native:
                detail += " · Keycloak " + native["native_event_id"]
            refs.append(_reference(edge["id"], source, kind, edge["event_ms"], detail))
    for windows in evidence["coverage_refs"].values():
        for entry in windows:
            source = "catalog" if entry["source"] == "permits" else "iam"
            refs.append(
                _reference(entry["id"], source, "coverage", entry["through_ms"], entry["source"])
            )
    return refs


def _decision(case, evidence, clock_ambiguous):
    # A statement record, request outcome, and independent DB ACL probe answer different questions.
    verified = all(case[name] for name in ("audit_ref", "receipt_ref", "privilege_ref"))
    outcome, permission = case["db_outcome"], case["db_permission"]
    iam = "unknown" if clock_ambiguous else evidence["authorization"]
    if verified and outcome == "denied" and permission == "denied":
        return "blocked_access", iam, "PostgreSQL 拒绝了该请求，应用回执和权限探针相符。"
    if not verified or outcome != "read" or permission != "allowed":
        return "alignment_unknown", iam, "数据库审计、应用回执与权限探针需要齐备且一致。"
    if iam == "unknown":
        reason = (
            "授权变更与查询距离过近，现有时钟证据无法确定先后。"
            if clock_ambiguous
            else "IAM 或目录覆盖未到访问时点。"
        )
        return "alignment_unknown", iam, reason
    if iam == "no_path":
        return (
            "permission_drift",
            iam,
            "访问发生时 IAM 未发现有效授权路径，数据库角色仍有 SELECT 权限并实际读到结果。",
        )
    return "aligned_access", iam, "在已覆盖的关系范围内，IAM 授权、数据库权限和读取结果相符。"


def _revision(case, evidence, native_refs, clock_ambiguous, number, *, scope_detail=None):
    classification, iam, reason = _decision(case, evidence, clock_ambiguous)
    refs = _iam_references(evidence, native_refs)
    details = case.get("details", {})
    outcome = case["db_outcome"]
    for field, source, kind, detail, timestamp_key in (
        ("audit_ref", "postgres", "audit", case["asset"] + " · " + case["db_role"], None),
        (
            "receipt_ref",
            "request",
            "request_receipt",
            case["request_id"] + " · " + outcome,
            "receipt_finished_ms",
        ),
        (
            "privilege_ref",
            "postgres",
            "privilege_probe",
            case["db_role"] + " · " + case["db_permission"],
            "privilege_observed_ms",
        ),
    ):
        if case[field]:
            observed_ms = details.get(timestamp_key)
            timestamp = case["occurred_ms"] if observed_ms is None else stamp(observed_ms)
            refs.append(_reference(case[field], source, kind, timestamp, detail))
    revision = {
        "revision": number,
        "known_ms": evidence["known_ms"],
        "classification": classification,
        "iam_authorization": iam,
        "db_outcome": outcome,
        "db_permission": case["db_permission"],
        "reason": reason,
        "refs": sorted(refs, key=lambda ref: (ref["event_ms"], ref["source"], ref["id"])),
    }
    if "request_binding_status" in details:
        revision["request_binding_status"] = details["request_binding_status"]
    if scope_detail is not None:
        revision["clock_scope"] = scope_detail
    return revision | {"sha256": digest(revision)}


def _counts(predictions, truth):
    pairs = [(predictions[id_], expected) for id_, expected in truth.items()]
    return {
        "alerts": sum(predicted == "alert" for predicted, _ in pairs),
        "true_positives": sum(predicted == "alert" and expected for predicted, expected in pairs),
        "false_positives": sum(
            predicted == "alert" and not expected for predicted, expected in pairs
        ),
        "false_negatives": sum(predicted != "alert" and expected for predicted, expected in pairs),
        "unknown": sum(predicted == "unknown" for predicted, _ in pairs),
    }


def _investigation_summary(report):
    if report["protocol"] != "v3-constructed-investigation-v1":
        raise ValueError("Unsupported V3 investigation protocol.")
    fields = (
        "cases",
        "grounded_decisions",
        "evidence_refs_found",
        "evidence_refs_available",
        "wrong_attributions",
        "abstentions_complete_evidence",
        "source_calls",
        "model_calls",
        "elapsed_ms",
    )
    return {
        "scope": "8 个构造情景及其缺证据对照，共 16 题。两种策略每题最多查询两次，由同一后端判定。",
        "rows": [
            {"method": title, **{key: report["policies"][name]["metrics"][key] for key in fields}}
            for name, title in (("keyword", "关键词路由"), ("agent", "Agent 路由"))
        ],
    }


def build_report(postgres, iam, labels, *, investigation=None, clock_scope="tenant"):
    """Build a bounded tenant snapshot; independent scenario labels are used only for scoring."""
    if clock_scope not in ("tenant", "path"):
        raise ValueError("Clock scope must be tenant or path.")
    tenant = evidence_id(iam["tenant"])
    scope = {
        evidence_id(subject): {evidence_id(asset) for asset in allowed}
        for subject, allowed in iam["bindings"].items()
    }
    cases = postgres["cases"]
    if not cases or len(cases) > 512:
        raise ValueError("Choose 1 to 512 database observations.")
    for case in cases:
        _validate_observation(case)
        if case["asset"] not in scope.get(case["subject"], set()):
            raise ValueError("Database observation falls outside the bound tenant and asset scope.")
    for field in ("id", "request_id"):
        if len({case[field] for case in cases}) != len(cases):
            raise ValueError("Duplicate database observation identity.")
    for field in ("audit_ref", "receipt_ref", "privilege_ref"):
        refs = [case[field] for case in cases if case[field]]
        if len(set(refs)) != len(refs):
            raise ValueError("An evidence reference may only bind one scoped request.")
    cases = [case | {"db_outcome": _bound_outcome(case)} for case in cases]
    edges, coverage = iam["edges"], iam["coverage"]
    if len(edges) + len(coverage) > 4096 or any(
        row["tenant"] != tenant for row in [*edges, *coverage]
    ):
        raise ValueError("IAM evidence is outside the selected tenant or exceeds its bound.")
    native = {row["edge_id"]: row for row in iam.get("native_refs", [])}
    initial, final, snapshot = map(
        stamp, (iam["initial_known_ms"], iam["recovered_known_ms"], iam["snapshot_ms"])
    )
    uncertainty = stamp(iam.get("clock_uncertainty_ms", 0))
    if (
        uncertainty > 5_000
        or not initial < final
        or snapshot > final
        or any(case["seen_ms"] > initial or case["occurred_ms"] > snapshot for case in cases)
    ):
        raise ValueError("Invalid investigation cutoffs.")
    temporal = TemporalAccess(edges, [_temporal_row(case, tenant) for case in cases], coverage)
    latest = TemporalAccess(
        edges,
        [
            _temporal_row(case, tenant, suffix="-latest-snapshot", event_ms=snapshot)
            for case in cases
        ],
        coverage,
    )
    details, behavior_results, latest_results, current_results = [], {}, {}, {}
    for case in sorted(cases, key=lambda row: (row["occurred_ms"], row["id"])):
        old = temporal.evaluate(case["id"], initial)
        current = temporal.evaluate(case["id"], final)
        revisions = []
        for number, evidence in enumerate((old, current), start=1):
            known = evidence["known_ms"]
            scope_detail = None
            if clock_scope == "path":
                nearby, relevant = clock_candidates(
                    edges,
                    tenant=tenant,
                    subject=case["subject"],
                    asset=case["asset"],
                    event_ms=case["occurred_ms"],
                    known_ms=known,
                    uncertainty_ms=uncertainty,
                )
                # A later event inside the band might still connect a seemingly unrelated edge.
                # Narrow an existing tenant-level hold only with coverage through the upper bound.
                window_end = case["occurred_ms"] + uncertainty
                complete = not evidence["missing_sources"] and all(
                    row["through_ms"] >= window_end
                    for rows in evidence["coverage_refs"].values()
                    for row in rows
                )
                ambiguous = bool(relevant) or (bool(nearby) and not complete)
                scope_detail = {
                    "mode": "path",
                    "uncertainty_ms": uncertainty,
                    "covered_through_band": complete,
                    "nearby": len(nearby),
                    "relevant": len(relevant),
                }
            else:
                ambiguous = any(
                    row["seen_ms"] <= known
                    and row["source"] != "permits"
                    and abs(row["event_ms"] - case["occurred_ms"]) <= uncertainty
                    for row in edges
                )
            revisions.append(
                _revision(case, evidence, native, ambiguous, number, scope_detail=scope_detail)
            )
        detail = {
            name: case[name] for name in ("id", "subject", "asset", "db_role", "occurred_ms")
        } | {"classification": revisions[-1]["classification"], "revisions": revisions}
        details.append(detail)
        outcome = case["db_outcome"]
        if outcome == "read":
            behavior_results[case["id"]] = (
                "alert"
                if current["behavior"] == "novel"
                else ("no_alert" if current["behavior"] == "familiar" else "unknown")
            )
        else:
            behavior_results[case["id"]] = "no_alert" if outcome == "denied" else "unknown"
        latest_evidence = latest.evaluate(case["id"] + "-latest-snapshot", final)
        baseline_class, _, _ = _decision(case, latest_evidence, False)
        for result, value in (
            (latest_results, baseline_class),
            (current_results, detail["classification"]),
        ):
            result[case["id"]] = {"permission_drift": "alert", "alignment_unknown": "unknown"}.get(
                value, "no_alert"
            )
    ids = {case["id"] for case in cases}
    if (
        not labels
        or not labels.keys() <= ids
        or any(type(value) is not bool for value in labels.values())
    ):
        raise ValueError(
            "The comparison labels must select independently verified controlled cases."
        )
    comparison = {
        "scope": f"同一原生联调中的 {len(labels)} 个具备独立场景标签的访问；未知计入未告警的正例。",
        "rows": [
            {"method": name, **_counts(predictions, labels)}
            for name, predictions in (
                ("七天行为基线", behavior_results),
                ("最新 IAM 权限", latest_results),
                ("访问时点归因", current_results),
            )
        ],
        "per_case": [
            {
                "id": id_,
                "expected_drift": labels[id_],
                "behavior": behavior_results[id_],
                "latest": latest_results[id_],
                "event_time": current_results[id_],
            }
            for id_ in sorted(labels)
        ],
    }
    summary = dict.fromkeys(CASE_CLASSES.values(), 0)
    for detail in details:
        summary[CASE_CLASSES[detail["classification"]]] += 1
    final_windows = [
        max(
            (
                row["through_ms"]
                for row in coverage
                if row["source"] == key and row["seen_ms"] <= final
            ),
            default=0,
        )
        for key in _WINDOWS
    ]
    report = {
        "format": "accessrisk-alignment/v3",
        "tenant": tenant,
        "available": True,
        "summary": {"cases": len(details), **summary},
        "coverage": {
            "iam": "已核对至访问窗" if min(final_windows[:2]) >= snapshot else "IAM 有待补窗口",
            "postgres": f"{sum(case['audit_ref'] is not None for case in cases)}/{len(cases)} 条有数据库审计",
            "request": f"{sum(case['receipt_ref'] is not None for case in cases)}/{len(cases)} 条有请求回执",
        },
        "cases": details,
        "comparison": comparison,
    }
    if clock_scope == "path":
        report["clock_scope"] = "path"
    if investigation is not None:
        report["investigation"] = _investigation_summary(investigation)
    return report


def snapshot_view(report, tenant, case_id=None):
    if report.get("format") != "accessrisk-alignment/v3":
        raise ValueError("Invalid V3 case snapshot.")
    if report["tenant"] != tenant:
        if case_id is not None:
            raise KeyError(case_id)
        return {"tenant": tenant, "available": False, "summary": {}, "coverage": {}, "cases": []}
    if case_id is not None:
        case = next((row for row in report["cases"] if row["id"] == case_id), None)
        if case is None:
            raise KeyError(case_id)
        if any(
            digest({key: value for key, value in row.items() if key != "sha256"}) != row["sha256"]
            for row in case["revisions"]
        ):
            raise ValueError("V3 evidence revision digest does not match.")
        return case
    header = {key: value for key, value in report.items() if key not in ("format", "cases")}
    return header | {
        "cases": [
            {key: value for key, value in row.items() if key != "revisions"}
            for row in report["cases"]
        ]
    }


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    for name in ("postgres", "iam", "labels", "output"):
        parser.add_argument("--" + name, type=Path, required=True)
    parser.add_argument("--investigation", type=Path)
    args = parser.parse_args()
    try:
        report = build_report(
            load_json(args.postgres),
            load_json(args.iam),
            load_json(args.labels),
            investigation=load_json(args.investigation) if args.investigation else None,
        )
        write_report(args.output, report)
        print(json.dumps(report["summary"], ensure_ascii=False))
    except (OSError, ValueError, KeyError, TypeError) as error:
        parser.exit(2, f"V3 alignment could not finish: {error}\n")


if __name__ == "__main__":
    main()
