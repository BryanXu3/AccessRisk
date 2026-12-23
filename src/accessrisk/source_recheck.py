"""Compare a saved queue receipt with current local score and CERT evidence."""

import hashlib
import re
from datetime import datetime, timedelta
from pathlib import Path

from .anchor_evidence import AnchorStore
from .anchor_investigation import POLICIES, WINDOW_MINUTES
from .chain_contract import TASKS, evaluate_chain
from .queue_workspace import LIMIT
from .triage_evidence import EVENT_LIMIT, SOURCES, EvidenceStore


def _object(value: object) -> dict:
    return value if isinstance(value, dict) else {}


def _score_status(snapshot: object, scores: Path) -> str:
    if snapshot is None:
        return "not_recorded"
    if not isinstance(snapshot, str) or re.fullmatch(r"[0-9a-f]{64}", snapshot) is None:
        return "unavailable"
    try:
        if not scores.is_file():
            return "unavailable"
        with scores.open("rb") as artifact:
            digest = hashlib.file_digest(artifact, "sha256").hexdigest()
    except OSError:
        return "unavailable"
    return "matched" if digest == snapshot else "changed"


def _event(value: object, source: str, day: str) -> datetime | None:
    event = _object(value)
    if set(event) != {"id", "time", "host", "action"} or any(
        not isinstance(item, str) or not item or item.strip() != item for item in event.values()
    ):
        return None
    if not event["id"].startswith(source + ":") or event["id"] == source + ":":
        return None
    try:
        at = datetime.fromisoformat(event["time"])
    except ValueError:
        return None
    if at.tzinfo is not None or at.isoformat() != event["time"] or at.date().isoformat() != day:
        return None
    return at


def _followup_query(store: AnchorStore, source: str, policy: str, anchor: dict) -> dict:
    if policy == "broad":
        # EvidenceStore permits symlinks; saved-receipt rechecks only use local source files.
        if (store.raw_dir / f"{source}.csv").is_symlink():
            return {"coverage": "unavailable", "total": None, "events": []}
        return EvidenceStore(store.raw_dir, store.day, store.account).query(source)
    return store.followup(source, anchor, anchor["host"])


def _compare_queries(saved: dict, current: dict) -> dict:
    comparison = {
        "source": saved["source"],
        "saved": {key: saved[key] for key in ("coverage", "total")},
        "current": {key: current[key] for key in ("coverage", "total")},
    }
    if saved["coverage"] == current["coverage"] == "complete":
        old_events = {event["id"]: event for event in saved["events"]}
        new_events = {event["id"]: event for event in current["events"]}
        comparison["events"] = {
            "left_scope": sorted(old_events.keys() - new_events.keys()),
            "entered_scope": sorted(new_events.keys() - old_events.keys()),
            "fields_changed": [
                {
                    "id": event_id,
                    "fields": {
                        key: {
                            "saved": old_events[event_id][key],
                            "current": new_events[event_id][key],
                        }
                        for key in ("time", "host", "action")
                        if old_events[event_id][key] != new_events[event_id][key]
                    },
                }
                for event_id in sorted(old_events.keys() & new_events.keys())
                if old_events[event_id] != new_events[event_id]
            ],
        }
    return comparison


def _evidence_status(
    checks: dict, comparison: dict, case: dict, result: dict, raw_dir: Path
) -> None:
    evidence = _object(result.get("evidence"))
    anchor_receipt = _object(evidence.get("anchor"))
    followup_receipt = _object(evidence.get("followup"))
    decision_receipt = _object(result.get("decision"))
    checks["anchor"] = "unavailable" if "anchor" in evidence else "not_recorded"
    checks["followup"] = "unavailable" if "followup" in evidence else "not_recorded"
    checks["decision"] = "unavailable" if "decision" in result else "not_recorded"

    option_id, rank = case.get("option_id"), case.get("rank")
    policy, trace = result.get("policy"), result.get("trace")
    if (
        not isinstance(option_id, str)
        or type(rank) is not int
        or not 1 <= rank <= LIMIT
        or policy not in POLICIES
        or not isinstance(trace, list)
        or not trace
    ):
        return
    task, _, position = option_id.partition(":")
    if task not in TASKS or position not in ("first", "last"):
        return
    first, action, expected_followup, _ = TASKS[task]
    day, account, anchor_id = case.get("day"), case.get("account"), case.get("anchor_id")
    if (
        not isinstance(day, str)
        or not isinstance(account, str)
        or not isinstance(anchor_id, str)
        or result.get("fixture_id") != f"queue:{day}:{rank}:{option_id}"
    ):
        return
    anchor_step = _object(trace[0])
    saved_anchor = _object(anchor_step.get("event"))
    start = _event(saved_anchor, first, day)
    if (
        start is None
        or saved_anchor["id"] != anchor_id
        or saved_anchor["action"] != action
        or anchor_step
        != {
            "step": "anchor",
            "source": first,
            "coverage": "complete",
            "total": 1,
            "event": saved_anchor,
        }
        or anchor_receipt != {"source": first, "coverage": "complete", "events": [saved_anchor]}
    ):
        return
    try:
        store = AnchorStore(raw_dir, day, account)
        current_anchor = store.anchor_observation(first, anchor_id)
    except (ValueError, OSError, RuntimeError):
        return
    if current_anchor["coverage"] == "complete":
        checks["anchor"] = "matched" if current_anchor["events"] == [saved_anchor] else "changed"

    # The saved window can support a current verdict only for the same anchor.
    if checks["anchor"] != "matched":
        comparison["anchor"] = _compare_queries({**anchor_receipt, "total": 1}, current_anchor)
        return

    followup_step = _object(trace[1]) if len(trace) == 2 else {}
    source = followup_step.get("source")
    if (
        not followup_receipt
        or source not in SOURCES
        or source == first
        or (policy != "agent" and source != expected_followup)
    ):
        return
    try:
        end = start + timedelta(minutes=WINDOW_MINUTES) if policy != "broad" else start
    except OverflowError:
        return
    host = saved_anchor["host"]
    scope = (
        {"day": day}
        if policy == "broad"
        else {"host": host, "start": start.isoformat(), "end": end.isoformat()}
    )
    coverage, total, events = (
        followup_receipt.get("coverage"),
        followup_receipt.get("total"),
        followup_receipt.get("events"),
    )
    if (
        followup_step
        != {
            "step": "followup",
            "source": source,
            "scope": scope,
            "coverage": coverage,
            "total": total,
        }
        or followup_receipt.get("source") != source
        or coverage not in ("complete", "truncated")
        or type(total) is not int
        or not isinstance(events, list)
        or total < 0
        or len(events) != min(total, EVENT_LIMIT)
        or coverage != ("truncated" if total > EVENT_LIMIT else "complete")
    ):
        return
    for event in events:
        at = _event(event, source, day)
        if at is None or (policy != "broad" and not (event["host"] == host and start <= at <= end)):
            return

    try:
        current_followup = _followup_query(store, source, policy, saved_anchor)
    except (ValueError, OSError, RuntimeError):
        return
    if current_followup != followup_receipt or coverage == "truncated":
        comparison["followup"] = _compare_queries(followup_receipt, current_followup)
    if current_followup["coverage"] == "unavailable":
        return
    if current_followup != followup_receipt:
        checks["followup"] = "changed"
    elif coverage == "complete":
        checks["followup"] = "matched"

    if not decision_receipt:
        return
    decision = evaluate_chain(
        task, {first: current_anchor, source: current_followup}, WINDOW_MINUTES
    )
    if decision != decision_receipt:
        checks["decision"] = "changed"
        comparison["decision"] = {"saved": decision_receipt, "current": decision}
    elif current_followup["coverage"] == coverage == "complete":
        checks["decision"] = "matched"


def recheck_saved_record(record: dict, raw_dir: Path, scores: Path) -> dict:
    """Return evidence statuses for the bounded scope in an immutable receipt."""
    record = _object(record)
    checks = {"score_snapshot": _score_status(record.get("snapshot_sha256"), scores)}
    comparison = {}
    _evidence_status(
        checks, comparison, _object(record.get("case")), _object(record.get("result")), raw_dir
    )
    status = "matched"
    if "changed" in checks.values():
        status = "changed"
    elif any(value != "matched" for value in checks.values()):
        status = "unavailable"
    report = {"status": status, "checks": checks}
    if comparison:
        report["comparison"] = comparison
    return report
