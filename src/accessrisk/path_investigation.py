"""Replay a login → device connection → file copy investigation with bounded log reads."""

import json
from datetime import datetime, timedelta
from time import perf_counter

from .anchor_evidence import AnchorStore
from .anchor_investigation import WINDOW_MINUTES
from .ollama_triage import OllamaChat, OllamaError

PROTOCOL = "ordered-removable-media-v1"
BUDGET = 3
FOLLOWUPS = ("device", "file")
RULE_POLICIES = ("device-first", "file-first", "adaptive")
MODEL_POLICIES = ("agent", "agent-named-tools")
POLICIES = (*RULE_POLICIES, *MODEL_POLICIES)
QUESTION = (
    "Does the observed login lead to a device connection followed by a file copy on the same "
    "account and host within 30 minutes? The login, connection and copy must be time-ordered."
)
SYSTEM = (
    "Choose the next read-only evidence source. device coverage includes Connect; file coverage "
    "includes FileCopy. The server fixes the account, host and 30-minute window. "
    "Day totals are activity counts for the whole account day, not findings in this window. "
    "When unsure, prefer querying the source most likely to rule out the chain if it has no "
    "matching events. Already queried sources cannot be revisited. Return exactly one tool call."
)


def decide_path(anchor: dict, evidence: dict) -> dict:
    """Return a witness, a complete exclusion, or insufficient evidence."""
    device, file = (evidence.get(source, {}) for source in FOLLOWUPS)
    connected = [event for event in device.get("events", []) if event["action"] == "Connect"]
    copied = [event for event in file.get("events", []) if event["action"] == "FileCopy"]
    start = datetime.fromisoformat(anchor["time"])
    end = start + timedelta(minutes=WINDOW_MINUTES)
    pairs = []
    for left in connected:
        connect_time = datetime.fromisoformat(left["time"])
        for right in copied:
            copy_time = datetime.fromisoformat(right["time"])
            if left["host"] == right["host"] == anchor["host"] and (
                start <= connect_time <= copy_time <= end
            ):
                pairs.append((connect_time, copy_time, left["id"], right["id"]))
    if pairs:
        _, _, connect_id, copy_id = min(pairs)
        return {"status": "observed", "evidence_refs": [anchor["id"], connect_id, copy_id]}
    if (
        (device.get("coverage") == "complete" and not connected)
        or (file.get("coverage") == "complete" and not copied)
        or device.get("coverage") == file.get("coverage") == "complete"
    ):
        return {"status": "not_observed", "evidence_refs": []}
    return {"status": "insufficient", "evidence_refs": []}


def choose_source(
    model: OllamaChat,
    anchor: dict,
    counts: dict,
    seen: dict,
    available: tuple[str, ...],
    *,
    named_tools: bool = False,
) -> str:
    tool = {
        "type": "function",
        "function": {
            "name": "query_evidence",
            "description": "Read one remaining source inside the fixed investigation scope.",
            "parameters": {
                "type": "object",
                "properties": {"source": {"type": "string", "enum": list(available)}},
                "required": ["source"],
                "additionalProperties": False,
            },
        },
    }
    prompt = {
        "question": QUESTION,
        "anchor": anchor,
        "day_activity_counts": counts,
        "results_so_far": seen,
    }
    names = {f"read_{source}": source for source in available}
    tools = (
        [
            {
                "type": "function",
                "function": {
                    "name": name,
                    "description": f"Read only the remaining {source} event source.",
                    "parameters": {
                        "type": "object",
                        "properties": {},
                        "additionalProperties": False,
                    },
                },
            }
            for name, source in names.items()
        ]
        if named_tools
        else [tool]
    )
    response = model.chat(
        [{"role": "system", "content": SYSTEM}, {"role": "user", "content": json.dumps(prompt)}],
        tools=tools,
    )
    calls = response.get("tool_calls")
    if not isinstance(calls, list) or len(calls) != 1 or not isinstance(calls[0], dict):
        raise ValueError("Expected one evidence selection")
    function = calls[0].get("function")
    if not isinstance(function, dict) or not isinstance(function.get("name"), str):
        raise TypeError("Expected an evidence tool name")
    name = function["name"]
    arguments = function.get("arguments")
    if named_tools:
        if name not in names or arguments != {}:
            raise ValueError("Expected a remaining source tool with zero arguments")
        return names[name]
    if name != "query_evidence":
        raise ValueError("Unexpected evidence tool")
    if not isinstance(arguments, dict) or set(arguments) != {"source"}:
        raise ValueError("Expected a source as the only argument")
    source = arguments["source"]
    if source not in available:
        raise ValueError("Source is outside the remaining query options")
    return source


def investigate_path(
    case: dict, raw: AnchorStore, policy: str, model: OllamaChat | None = None
) -> dict:
    """Give each policy the same anchor, observations, source cap and deterministic verdict."""
    if policy not in POLICIES or (policy in MODEL_POLICIES) != (model is not None):
        raise ValueError("Invalid investigation policy or model")
    if (raw.day, raw.account) != (case["day"], case["account"]):
        raise ValueError("Evidence store scope differs from the case")
    hidden = case["hidden_source"]
    counts = case["alert_counts"]
    if (
        hidden not in (None, *FOLLOWUPS)
        or set(counts) != set(FOLLOWUPS)
        or any(type(count) is not int or count < 0 for count in counts.values())
    ):
        raise ValueError("Invalid case source conditions")

    started = perf_counter()
    logon = raw.anchor_observation("logon", case["anchor_id"])
    evidence = {"logon": logon}
    anchor = logon["events"][0] if logon["coverage"] == "complete" and logon["total"] == 1 else None
    trace = [
        {
            "step": "anchor",
            "source": "logon",
            "coverage": logon["coverage"],
            "total": logon["total"],
            "event": anchor,
        }
    ]
    decision = {"status": "insufficient", "evidence_refs": []}
    stop = "anchor_unavailable"
    query_count = 1
    if anchor and anchor["action"] == "Logon":
        stop = "query_budget"
        while query_count < BUDGET:
            available = tuple(source for source in FOLLOWUPS if source not in evidence)
            if model is not None:
                try:
                    selected = choose_source(
                        model,
                        anchor,
                        counts,
                        {k: evidence[k] for k in FOLLOWUPS if k in evidence},
                        available,
                        named_tools=policy == "agent-named-tools",
                    )
                except (OllamaError, ValueError, TypeError) as exc:
                    trace.append({"step": "selection", "error": str(exc)})
                    stop = "selection_error"
                    break
            elif policy == "adaptive":
                selected = min(available, key=counts.__getitem__)
            elif policy == "file-first":
                selected = available[-1]
            else:
                selected = available[0]

            sample = raw.followup(selected, anchor, anchor["host"], unavailable=selected == hidden)
            evidence[selected] = sample
            trace.append(
                {
                    "step": "followup",
                    "source": selected,
                    "coverage": sample["coverage"],
                    "total": sample["total"],
                }
            )
            query_count += 1
            decision = decide_path(anchor, evidence)
            if decision["status"] != "insufficient":
                stop = "determinate"
                break

    return {
        "id": case["id"],
        "decision": decision,
        "trace": trace,
        "evidence": evidence,
        "query_count": query_count,
        "stop_reason": stop,
        "elapsed_seconds": round(perf_counter() - started, 3),
    }
