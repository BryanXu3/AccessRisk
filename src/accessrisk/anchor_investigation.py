"""Use an observed anchor to constrain a second read in a defensive log replay."""

import json
from datetime import datetime, timedelta
from time import perf_counter

from .anchor_evidence import AnchorStore
from .chain_contract import TASKS, evaluate_chain
from .evidence_chain import QUESTIONS
from .ollama_triage import OllamaChat, OllamaError
from .triage_evidence import SOURCES, EvidenceStore

POLICIES = ("broad", "rule", "agent")
WINDOW_MINUTES = 30
BUDGET = 2
SYSTEM = (
    "Choose the second read-only query for a synthetic account-day. The first query resolved "
    "one anchor event. Use query_from_anchor only once. Copy the exact host from the anchor "
    "and pick the source containing the next action asked for. Source keys are logon, device, "
    "and file. Logon includes Logon, device includes Connect, and file includes FileCopy. "
    "The server checks the anchor host and fixes the time window. Return one tool call only."
)


def select_followup(model: OllamaChat, task: str, anchor: dict, available: tuple[str, ...]) -> str:
    tool = {
        "type": "function",
        "function": {
            "name": "query_from_anchor",
            "description": "Read the next event source for the exact returned anchor host.",
            "parameters": {
                "type": "object",
                "properties": {
                    "source": {"type": "string", "enum": list(available)},
                    "host": {
                        "type": "string",
                        "description": "Exact host field of the anchor event.",
                    },
                },
                "required": ["source", "host"],
                "additionalProperties": False,
            },
        },
    }
    response = model.chat(
        [
            {"role": "system", "content": SYSTEM},
            {
                "role": "user",
                "content": json.dumps(
                    {"question": QUESTIONS[task], "anchor": anchor}, ensure_ascii=False
                ),
            },
        ],
        tools=[tool],
    )
    calls = response.get("tool_calls")
    if not isinstance(calls, list) or len(calls) != 1 or not isinstance(calls[0], dict):
        raise ValueError("Expected one follow-up tool call")
    function = calls[0].get("function")
    if not isinstance(function, dict) or function.get("name") != "query_from_anchor":
        raise ValueError("Unexpected follow-up tool")
    arguments = function.get("arguments")
    if not isinstance(arguments, dict) or set(arguments) != {"source", "host"}:
        raise ValueError("Unexpected follow-up arguments")
    source = arguments["source"]
    if source not in available:
        raise ValueError("Unrecognized follow-up source")
    if arguments["host"] != anchor["host"]:
        raise ValueError("Requested host differs from the observed anchor")
    return source


def investigate_anchor(
    fixture: dict, raw: AnchorStore, policy: str, model: OllamaChat | None = None
) -> dict:
    """Resolve one anchor and execute at most one follow-up; validate results in Python."""
    if policy not in POLICIES or (policy == "agent") != (model is not None):
        raise ValueError("Invalid anchor investigation policy/backend")
    task = fixture["task"]
    first, action, second, _ = TASKS[task]
    if (fixture["account"], fixture["day"]) != (raw.account, raw.day):
        raise ValueError("Anchor store scope differs from the queued case")
    hidden = fixture["hidden_source"]
    if hidden not in (None, second):
        raise ValueError("Only the expected follow-up may be hidden")
    started = perf_counter()
    anchor = raw.anchor(first, fixture["anchor_id"])
    evidence = {
        "anchor": {
            "source": first,
            "coverage": "complete" if anchor else "unavailable",
            "events": [anchor] if anchor else [],
        }
    }
    trace = [
        {
            "step": "anchor",
            "source": first,
            "coverage": evidence["anchor"]["coverage"],
            "total": int(anchor is not None),
            "event": anchor,
        }
    ]
    stop_reason = "anchor_unavailable"
    decision = {"status": "insufficient", "evidence_refs": []}
    query_count = 1
    if anchor is not None:
        if anchor["action"] != action:
            raise ValueError("Anchor action does not match the requested question")
        available = tuple(source for source in SOURCES if source != first)
        try:
            selected = select_followup(model, task, anchor, available) if model else second
        except (OllamaError, ValueError, TypeError) as exc:
            trace.append({"step": "selection", "error": str(exc)})
            stop_reason = "selection_error"
        else:
            hidden_source = selected == hidden
            if policy == "broad":
                scope = {"day": raw.day}
                followup = (
                    {"source": selected, "coverage": "unavailable", "total": None, "events": []}
                    if hidden_source
                    else EvidenceStore(raw.raw_dir, raw.day, raw.account).query(selected)
                )
            else:
                start = datetime.fromisoformat(anchor["time"])
                scope = {
                    "host": anchor["host"],
                    "start": start.isoformat(),
                    "end": (start + timedelta(minutes=WINDOW_MINUTES)).isoformat(),
                }
                followup = raw.followup(selected, anchor, anchor["host"], unavailable=hidden_source)
            evidence["followup"] = followup
            trace.append(
                {
                    "step": "followup",
                    "source": selected,
                    "scope": scope,
                    "coverage": followup["coverage"],
                    "total": followup["total"],
                }
            )
            decision = evaluate_chain(
                task, {first: evidence["anchor"], selected: followup}, WINDOW_MINUTES
            )
            stop_reason = "query_budget" if decision["status"] == "insufficient" else "determinate"
            query_count += 1
    return {
        "fixture_id": fixture["id"],
        "policy": policy,
        "model": model.model if model else None,
        "decision": decision,
        "trace": trace,
        "evidence": evidence,
        "query_count": query_count,
        "stop_reason": stop_reason,
        "elapsed_seconds": round(perf_counter() - started, 3),
    }
