"""Determine whether fixed account-day evidence supports a two-source event chain."""

from datetime import datetime

TASKS: dict[str, tuple[str, str, str, str]] = {
    "connect_then_copy": ("device", "Connect", "file", "FileCopy"),
    "logon_then_copy": ("logon", "Logon", "file", "FileCopy"),
    "logon_then_connect": ("logon", "Logon", "device", "Connect"),
}


def _matching_events(source: dict, action: str) -> list[tuple[datetime, str, str]]:
    if source.get("coverage") not in {"complete", "truncated"}:
        return []
    return [
        (datetime.fromisoformat(event["time"]), event["id"], event["host"])
        for event in source["events"]
        if event["action"] == action
    ]


def _chain_outcome(
    task: str, evidence: dict, window_minutes: int
) -> tuple[str, list[tuple[str, str]]]:
    if task not in TASKS:
        raise ValueError(f"Unknown chain task: {task}")
    if type(window_minutes) is not int or window_minutes <= 0:
        raise ValueError("Expected a positive integer window in minutes.")

    first_source, first_action, second_source, second_action = TASKS[task]
    first = evidence.get(first_source, {})
    second = evidence.get(second_source, {})
    first_events = _matching_events(first, first_action)
    second_events = _matching_events(second, second_action)
    # Rank witnesses by the first timestamp, the second timestamp, then the IDs.
    witnesses = sorted(
        (first_time, second_time, first_id, second_id)
        for first_time, first_id, first_host in first_events
        for second_time, second_id, second_host in second_events
        if first_host == second_host
        and 0 <= (second_time - first_time).total_seconds() <= window_minutes * 60
    )
    if witnesses:
        return "observed", [(first_id, second_id) for _, _, first_id, second_id in witnesses]

    first_complete = first.get("coverage") == "complete"
    second_complete = second.get("coverage") == "complete"
    if (first_complete and not first_events) or (second_complete and not second_events):
        return "not_observed", []
    if first_complete and second_complete:
        return "not_observed", []
    return "insufficient", []


def evaluate_chain(task: str, evidence: dict, window_minutes: int = 30) -> dict:
    """Return the verdict and the earliest ordered witness, when available."""
    status, pairs = _chain_outcome(task, evidence, window_minutes)
    return {"status": status, "evidence_refs": list(pairs[0]) if pairs else []}


def validate_chain(task: str, evidence: dict, report: dict, window_minutes: int = 30) -> dict:
    """Accept any cited witness that supports the evidence-derived verdict."""
    if not isinstance(report, dict) or set(report) != {"status", "evidence_refs"}:
        raise ValueError("Unexpected chain report structure.")
    refs = report["evidence_refs"]
    if not isinstance(refs, list) or any(not isinstance(ref, str) for ref in refs):
        raise ValueError("Chain evidence references must be a list of strings.")

    status, pairs = _chain_outcome(task, evidence, window_minutes)
    if report["status"] != status:
        raise ValueError("Reported chain status contradicts the evidence.")
    if status == "observed":
        if tuple(refs) not in pairs:
            raise ValueError("Observed chain requires a valid ordered pair of event references.")
    elif refs:
        raise ValueError("Chain verdicts without a witness require empty evidence references.")
    return {"status": status, "evidence_refs": list(refs)}
