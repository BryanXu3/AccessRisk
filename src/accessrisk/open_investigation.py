"""Select two bounded follow-up sources for a stated defensive evidence question."""

import json
import re
from itertools import pairwise, product
from time import perf_counter

from .anchor_evidence import AnchorStore
from .ollama_triage import OllamaChat, OllamaError

PROTOCOL = "open-goal-v1"
BUDGET = 3  # The fixed anchor plus two choices among three different sources.
POLICIES = ("rule", "agent")
SOURCES = ("file", "device", "logon")
GOALS = {
    "copy": (("file", "FileCopy"),),
    "device_connected": (("device", "Connect"),),
    "session_ended": (("logon", "Logoff"),),
    "connect_then_copy": (("device", "Connect"), ("file", "FileCopy")),
    "copy_then_logoff": (("file", "FileCopy"), ("logon", "Logoff")),
    "disconnect_then_logoff": (("device", "Disconnect"), ("logon", "Logoff")),
}
SOURCE_HINTS = {
    "file": re.compile(
        r"\b(copy|copied|copies|file|transfer|document|export)\b|拷贝|复制|文件|导出", re.IGNORECASE
    ),
    "device": re.compile(
        r"\b(device|connect\w*|disconnect\w*|attach\w*|detach\w*|usb|unplug\w*)\b|设备|接入|拔出|断开",
        re.IGNORECASE,
    ),
    "logon": re.compile(
        r"\b(logoff|logout|log[ -]?(?:out|off)|sign[ -]?(?:out|off)|session|authentication|signout)\b|注销|退出|会话|登出",
        re.IGNORECASE,
    ),
}
TOOL_TEXT = {
    "file": "Read FileCopy records. Each row records a simulated removable-media copy.",
    "device": "Read Connect and Disconnect records for removable devices.",
    "logon": "Read Logon and Logoff records for account sessions.",
}
SYSTEM = (
    "Choose one read-only source to answer the analyst question. The backend fixes the account, "
    "host, and 30-minute window from the login anchor. Look for the requested action or both "
    "actions of a sequence, especially evidence not read yet. A source is available once. "
    "Return exactly one named tool call with an empty argument object. Do not write an answer."
)


def decide_goal(goal: str, anchor: dict, evidence: dict) -> dict:
    """Derive the verdict from the selected evidence, including coverage and ordering."""
    parts = GOALS[goal]
    candidates = []
    for source, action in parts:
        receipt = evidence.get(source, {})
        events = [
            event
            for event in receipt.get("events", [])
            if event["id"] != anchor["id"] and event["action"] == action
        ]
        if not events and receipt.get("coverage") == "complete":
            return {"status": "not_observed", "evidence_refs": []}
        candidates.append(events)
    witnesses = [
        chain
        for chain in product(*candidates)
        if all(first["time"] <= second["time"] for first, second in pairwise(chain))
    ]
    if witnesses:
        ordered = min(
            witnesses,
            key=lambda chain: (
                tuple(item["time"] for item in chain),
                tuple(item["id"] for item in chain),
            ),
        )
        return {
            "status": "observed",
            "evidence_refs": [anchor["id"], *(event["id"] for event in ordered)],
        }
    complete = all(evidence.get(source, {}).get("coverage") == "complete" for source, _ in parts)
    return {"status": "not_observed" if complete else "insufficient", "evidence_refs": []}


def _rule_choice(question: str, available: tuple[str, ...]) -> str:
    """Prefer verb/object matches to a fixed source order, without ground-truth intent."""
    return max(available, key=lambda source: len(SOURCE_HINTS[source].findall(question)))


def _agent_choice(
    model: OllamaChat, question: str, anchor: dict, seen: dict, available: tuple[str, ...]
) -> str:
    names = {f"read_{source}": source for source in available}
    tools = [
        {
            "type": "function",
            "function": {
                "name": name,
                "description": TOOL_TEXT[source],
                "parameters": {"type": "object", "properties": {}, "additionalProperties": False},
            },
        }
        for name, source in names.items()
    ]
    prompt = {"question": question, "login_anchor": anchor, "results_so_far": seen}
    response = model.chat(
        [{"role": "system", "content": SYSTEM}, {"role": "user", "content": json.dumps(prompt)}],
        tools=tools,
    )
    calls = response.get("tool_calls")
    if not isinstance(calls, list) or len(calls) != 1 or not isinstance(calls[0], dict):
        raise ValueError("Select exactly one read-only source.")
    function = calls[0].get("function")
    if not isinstance(function, dict) or not isinstance(function.get("name"), str):
        raise TypeError("Expected a source tool name.")
    if function["name"] not in names or function.get("arguments") != {}:
        raise ValueError("Choose a remaining source tool with zero arguments.")
    return names[function["name"]]


def investigate_open(
    case: dict, store: AnchorStore, policy: str, model: OllamaChat | None = None
) -> dict:
    """Reveal the goal contract only to the deterministic judge after routing."""
    if policy not in POLICIES or (policy == "agent") != (model is not None):
        raise ValueError("Invalid open investigation policy or backend.")
    if (case["day"], case["account"]) != (store.day, store.account):
        raise ValueError("Open investigation scope differs from its anchor store.")
    question, goal, hidden = case["question"], case["goal"], case["hidden_source"]
    if goal not in GOALS or hidden not in (None, *SOURCES) or not question.strip():
        raise ValueError("Invalid open investigation fixture.")
    start = perf_counter()
    receipt = store.anchor_observation("logon", case["anchor_id"])
    anchor = (
        receipt["events"][0]
        if receipt["coverage"] == "complete" and receipt["total"] == 1
        else None
    )
    trace = [
        {
            "step": "anchor",
            "source": "logon",
            "coverage": receipt["coverage"],
            "total": receipt["total"],
            "event": anchor,
        }
    ]
    evidence = {}
    decision = {"status": "insufficient", "evidence_refs": []}
    stop = "anchor_unavailable"
    if anchor and anchor["action"] == "Logon":
        stop = "query_budget"
        for _ in range(BUDGET - 1):
            available = tuple(source for source in SOURCES if source not in evidence)
            try:
                source = (
                    _agent_choice(model, question, anchor, evidence, available)
                    if model
                    else _rule_choice(question, available)
                )
            except (OllamaError, ValueError, TypeError) as exc:
                trace.append({"step": "selection", "error": str(exc)})
                stop = "selection_error"
                break
            found = store.followup(source, anchor, anchor["host"], unavailable=source == hidden)
            evidence[source] = found
            trace.append(
                {
                    "step": "followup",
                    "source": source,
                    "coverage": found["coverage"],
                    "total": found["total"],
                }
            )
        decision = decide_goal(goal, anchor, evidence)

    return {
        "id": case["id"],
        "policy": policy,
        "model": model.model if model else None,
        "decision": decision,
        "trace": trace,
        "evidence": {"anchor": receipt, **evidence},
        "query_count": 1 + len(evidence),
        "stop_reason": stop,
        "elapsed_seconds": round(perf_counter() - start, 3),
    }
