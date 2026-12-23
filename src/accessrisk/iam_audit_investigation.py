"""Check a bounded audit history for a later role revoke."""

import json
from time import perf_counter

from .ollama_triage import DEFAULT_MODEL, OllamaChat, OllamaError

QUESTION = "Does the available audit history show a later revoke of this role for this subject?"
MAX_CANDIDATES = 64
RECEIPT_FIELDS = (
    "uid",
    "native_id",
    "actor",
    "subject",
    "object",
    "role_name",
    "time_ms",
    "operation",
    "state",
    "policy_version",
    "policy_sha256",
)
SYSTEM = (
    "Select one candidate for the audit question. A valid candidate has operation revoke, "
    "matches the grant's subject and role object, is strictly later than the grant, "
    "has covered=true and id_consistent=true. Among valid candidates select the smallest "
    "elapsed_ms, breaking ties by the smallest numeric ref suffix. Use none if there is "
    "no valid candidate. Return only the JSON object requested by the schema."
)


def _receipt(row):
    if not isinstance(row, dict):
        return None
    if any(
        not isinstance(row.get(key), str) or not row[key].strip()
        for key in ("uid", "subject", "object")
    ):
        return None
    if type(row.get("time_ms")) is not int or row.get("operation") not in ("grant", "revoke"):
        return None
    return {
        key: row[key]
        for key in RECEIPT_FIELDS
        if key in row and (row[key] is None or type(row[key]) in (str, int, bool))
    }


def _scope_matches(grant, candidate):
    return all(grant[key] == candidate[key] for key in ("subject", "object"))


def _choices(grant, candidates, cutoff):
    receipts_by_uid = {grant["uid"]: grant}
    conflicting_ids = set()
    choices = {}
    for candidate in candidates:
        previous = receipts_by_uid.setdefault(candidate["uid"], candidate)
        if candidate != previous:
            conflicting_ids.add(candidate["uid"])
    for index, candidate in enumerate(candidates, 1):
        features = {
            "operation": candidate["operation"],
            "same_scope": _scope_matches(grant, candidate),
            "elapsed_ms": candidate["time_ms"] - grant["time_ms"],
            "covered": cutoff is not None and candidate["time_ms"] <= cutoff,
            "id_consistent": candidate["uid"] != grant["uid"]
            and candidate["uid"] not in conflicting_ids,
        }
        choices[f"c{index}"] = (candidate, features)
    return choices


def _qualifies(features):
    return (
        features["operation"] == "revoke"
        and features["same_scope"]
        and features["elapsed_ms"] > 0
        and features["covered"]
        and features["id_consistent"]
    )


def _select_model_ref(model, choices, qualifying, expected, telemetry):
    schema = {
        "type": "object",
        "properties": {"candidate_ref": {"type": "string", "enum": ["none", *choices]}},
        "required": ["candidate_ref"],
        "additionalProperties": False,
    }
    telemetry["attempted"] = True
    started = perf_counter()
    try:
        response = model.chat(
            [
                {"role": "system", "content": SYSTEM},
                {
                    "role": "user",
                    "content": json.dumps(
                        {
                            "question": QUESTION,
                            "candidates": [
                                {"ref": ref, **features} for ref, (_, features) in choices.items()
                            ],
                        }
                    ),
                },
            ],
            schema=schema,
        )
        telemetry["responded"] = True
        if not isinstance(response, dict) or response.get("tool_calls"):
            raise ValueError("Expected a response without tool calls")
        content = response.get("content")
        if not isinstance(content, str) or len(content) > 2048:
            raise ValueError("Expected bounded JSON content")
        pairs = json.loads(content, object_pairs_hook=list)
        if not isinstance(pairs, list) or len(pairs) != 1 or not isinstance(pairs[0], tuple):
            raise ValueError("Expected exactly one candidate reference")
        key, selected = pairs[0]
        if key != "candidate_ref" or not isinstance(selected, str):
            raise ValueError("Expected a string candidate reference")
        if selected == "none" and expected is None:
            telemetry["selection_status"] = "accepted_none"
        elif selected in qualifying:
            telemetry["selection_status"] = (
                "accepted" if selected == expected else "accepted_alternate"
            )
            telemetry["accepted_ref"] = choices[selected][0]["uid"]
        else:
            telemetry["selection_status"] = "rejected"
            telemetry["rejected_count"] = 1
    except OllamaError:
        telemetry["selection_status"] = "unavailable"
    except ValueError:
        telemetry["selection_status"] = "rejected"
        telemetry["rejected_count"] = 1
    finally:
        telemetry["elapsed_ms"] = round((perf_counter() - started) * 1000, 2)


def investigate_iam_audit(read_history, grant_uid, strategy="rule", model=None):
    """Make one scoped source read and ground the result in stable audit receipts."""
    if strategy not in ("rule", "qwen") or (strategy == "rule" and model is not None):
        raise ValueError("Invalid IAM audit strategy/backend")
    telemetry = {
        "tag": None,
        "attempted": False,
        "responded": False,
        "selection_status": "not_requested" if strategy == "rule" else "no_grant",
        "accepted_ref": None,
        "rejected_count": 0,
        "elapsed_ms": None,
    }
    if strategy == "qwen":
        model = model if model is not None else OllamaChat(DEFAULT_MODEL)
        tag = getattr(model, "model", None)
        telemetry["tag"] = tag if isinstance(tag, str) else None
    result = {
        "grant_uid": grant_uid,
        "strategy": strategy,
        "question": QUESTION,
        "status": "unknown",
        "reason": "grant_unavailable",
        "covered_through_ms": None,
        "history_complete": False,
        "evidence_refs": {"grant": None, "revoke": None},
        "evidence": [],
        "reads": 1,
        "model": telemetry,
    }
    history = read_history(grant_uid)
    grant = _receipt(history.get("grant")) if isinstance(history, dict) else None
    if grant is None or grant["uid"] != grant_uid or grant["operation"] != "grant":
        return result

    raw_cutoff = history.get("covered_through_ms")
    cutoff = raw_cutoff if type(raw_cutoff) is int and raw_cutoff >= grant["time_ms"] else None
    raw_candidates = history.get("candidates")
    rows = raw_candidates[:MAX_CANDIDATES] if isinstance(raw_candidates, list) else []
    candidates = [receipt for row in rows if (receipt := _receipt(row)) is not None]
    complete = (
        cutoff is not None
        and history.get("complete") is True
        and isinstance(raw_candidates, list)
        and len(candidates) == len(raw_candidates)
    )
    choices = _choices(grant, candidates, cutoff)
    qualifying = {ref for ref, (_, features) in choices.items() if _qualifies(features)}
    earliest = min(
        qualifying,
        key=lambda ref: (choices[ref][1]["elapsed_ms"], int(ref[1:])),
        default=None,
    )
    result["covered_through_ms"] = cutoff
    result["history_complete"] = complete
    result["evidence_refs"]["grant"] = grant["uid"]
    result["evidence"].append(grant)
    if earliest is not None:
        revoke = choices[earliest][0]
        result["status"] = "observed"
        result["reason"] = "later_revoke_in_covered_history"
        result["evidence_refs"]["revoke"] = revoke["uid"]
        result["evidence"].append(revoke)
    elif cutoff is None:
        result["reason"] = "coverage_unavailable"
    elif any(
        features["operation"] == "revoke"
        and features["same_scope"]
        and features["elapsed_ms"] >= 0
        and features["covered"]
        and not features["id_consistent"]
        for _, features in choices.values()
    ):
        result["reason"] = "conflicting_receipt_id"
    elif any(
        features["operation"] == "revoke" and features["same_scope"] and features["elapsed_ms"] == 0
        for _, features in choices.values()
    ):
        result["reason"] = "same_timestamp_conflict"
    elif not complete:
        result["reason"] = "history_incomplete"
    else:
        result["status"] = "not_observed"
        result["reason"] = "no_later_revoke_in_covered_history"
    if model is not None:
        _select_model_ref(model, choices, qualifying, earliest, telemetry)
    return result
