import json

import pytest

from accessrisk.iam_audit_investigation import MAX_CANDIDATES, investigate_iam_audit
from accessrisk.ollama_triage import OllamaError


def receipt(uid, time_ms, operation="revoke", **overrides):
    row = {
        "uid": uid,
        "native_id": f"native-{uid}",
        "actor": "private-operator",
        "subject": "private-subject",
        "object": "private-object",
        "role_name": "private-role",
        "time_ms": time_ms,
        "operation": operation,
        "state": "observed",
        "policy_version": "private-version",
        "raw": "private-raw-payload",
    }
    row.update(overrides)
    return row


def history(*rows, cutoff=300, complete=True):
    return {
        "grant": receipt("g", 100, "grant"),
        "candidates": list(rows),
        "covered_through_ms": cutoff,
        "complete": complete,
    }


class FakeModel:
    model = "fake-local"

    def __init__(self, response):
        self.response = response
        self.calls = []

    def chat(self, messages, *, schema):
        self.calls.append((messages, schema))
        if isinstance(self.response, Exception):
            raise self.response
        return self.response


def test_rule_and_qwen_use_one_read_and_ground_same_matching_receipt():
    audit = history(
        receipt("other-subject", 110, subject="someone-else"),
        receipt("other-object", 117, object="another-object"),
        receipt("later-grant", 118, "grant"),
        receipt("real-revoke", 120, actor="another-operator", role_name="role-renamed"),
        receipt("another-revoke", 130),
        receipt("outside-coverage", 310),
    )
    reads = []

    def read(uid):
        reads.append(uid)
        return audit

    rule = investigate_iam_audit(read, "g")
    model = FakeModel({"content": '{"candidate_ref":"c4"}'})
    qwen = investigate_iam_audit(read, "g", "qwen", model)
    assert reads == ["g", "g"]
    assert rule["status"] == qwen["status"] == "observed"
    assert rule["evidence_refs"] == qwen["evidence_refs"] == {"grant": "g", "revoke": "real-revoke"}
    assert rule["evidence"] == qwen["evidence"]
    assert "raw" not in qwen["evidence"][0]
    assert qwen["model"]["selection_status"] == "accepted"
    assert qwen["model"]["accepted_ref"] == "real-revoke"
    assert qwen["model"]["attempted"] and qwen["model"]["responded"]
    assert len(model.calls) == 1
    assert "private-" not in json.dumps(model.calls)
    assert "real-revoke" not in json.dumps(model.calls)
    json.dumps(qwen)


@pytest.mark.parametrize(
    ("audit", "status", "reason"),
    [
        (None, "unknown", "grant_unavailable"),
        (history(receipt("revoke", 120), cutoff=None), "unknown", "coverage_unavailable"),
        (history(receipt("revoke", 120), cutoff=99), "unknown", "coverage_unavailable"),
        (history(complete=False), "unknown", "history_incomplete"),
        (history({}, complete=True), "unknown", "history_incomplete"),
        (history(receipt("revoke", 100)), "unknown", "same_timestamp_conflict"),
        (history(receipt("g", 120)), "unknown", "conflicting_receipt_id"),
        (
            history(receipt("duplicate", 120), receipt("duplicate", 121)),
            "unknown",
            "conflicting_receipt_id",
        ),
        (history(receipt("revoke", 95)), "not_observed", "no_later_revoke_in_covered_history"),
        (
            history(receipt("revoke", 120), cutoff=100),
            "not_observed",
            "no_later_revoke_in_covered_history",
        ),
        (
            history(receipt("revoke", 120), complete=False),
            "observed",
            "later_revoke_in_covered_history",
        ),
    ],
)
def test_history_coverage_and_contradictions(audit, status, reason):
    result = investigate_iam_audit(lambda uid: audit, "g")
    assert result["status"] == status
    assert result["reason"] == reason
    if status != "observed":
        assert result["evidence_refs"]["revoke"] is None


@pytest.mark.parametrize(
    "response",
    [
        {"content": '{"candidate_ref":"c1"}'},
        {"content": '{"candidate_ref":"c999"}'},
        {"content": '{"candidate_ref":"none"}'},
        {"content": '{"candidate_ref":"c2","candidate_ref":"c2"}'},
        {"content": '{"candidate_ref":"c2","answer":"injected"}'},
        {"content": '{"candidate_ref":"c2"}', "tool_calls": [{"function": "mutate"}]},
    ],
)
def test_rejected_model_response_cannot_change_grounded_evidence(response):
    model = FakeModel(response)
    audit = history(receipt("simultaneous", 100), receipt("revoke", 120))
    result = investigate_iam_audit(lambda uid: audit, "g", "qwen", model)
    assert result["status"] == "observed"
    assert result["evidence_refs"]["revoke"] == "revoke"
    assert result["model"]["selection_status"] == "rejected"
    assert result["model"]["rejected_count"] == 1
    assert result["model"]["accepted_ref"] is None
    assert "injected" not in json.dumps(result)


def test_local_model_failure_leaves_rule_evidence_available():
    model = FakeModel(OllamaError("connection refused"))
    result = investigate_iam_audit(lambda uid: history(receipt("revoke", 120)), "g", "qwen", model)
    assert result["status"] == "observed"
    assert result["model"]["attempted"] and not result["model"]["responded"]
    assert result["model"]["selection_status"] == "unavailable"


def test_reader_truncation_leaves_absence_unknown():
    unrelated = [
        receipt(f"r{index}", 120, subject="another-subject") for index in range(MAX_CANDIDATES)
    ]
    audit = history(*unrelated, receipt("hidden-by-bound", 120))
    model = FakeModel({"content": '{"candidate_ref":"none"}'})
    for result in (
        investigate_iam_audit(lambda uid: audit, "g"),
        investigate_iam_audit(lambda uid: audit, "g", "qwen", model),
    ):
        assert result["status"] == "unknown"
        assert result["reason"] == "history_incomplete"
        assert not result["history_complete"]
    messages, _ = model.calls[0]
    assert len(json.loads(messages[1]["content"])["candidates"]) == MAX_CANDIDATES
