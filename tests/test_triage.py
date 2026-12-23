import json

import pytest

from accessrisk.triage import run_triage, validate_decision


class FixtureStore:
    day = "2011-02-06"
    account = "A"

    def __init__(self):
        self.reads = []

    def query(self, source):
        self.reads.append(source)
        action = "FileCopy" if source == "file" else "Connect"
        return {
            "source": source,
            "coverage": "complete",
            "total": 1,
            "events": [{"id": f"{source}:1", "action": action}],
        }


class FixtureModel:
    model = "fixture"

    def __init__(self, report):
        self.report = report

    def chat(self, messages, *, tools=None, schema=None):
        if tools:
            return {
                "role": "assistant",
                "tool_calls": [
                    {"function": {"name": "query_case_events", "arguments": {"source": "file"}}},
                ],
            }
        assert schema is not None
        assert "observed_file_copy_ids" in messages[-1]["content"]
        return {"content": json.dumps(self.report)}


def test_observed_decision_needs_a_file_copy_reference():
    store = FixtureStore()
    evidence = {"device": store.query("device"), "file": store.query("file")}
    with pytest.raises(ValueError, match="matching FileCopy"):
        validate_decision('{"status":"observed","evidence_refs":["device:1"]}', evidence)


def test_agent_cannot_claim_empty_when_source_is_missing():
    store = FixtureStore()
    model = FixtureModel({"status": "not_observed", "evidence_refs": []})
    result = run_triage(
        {"day": "2011-02-06", "account": "A", "queue_position": 1},
        store,
        "agent",
        model,
        budget=2,
        hide_source="file",
    )
    assert store.reads == ["device"]
    assert result["trace"][1]["coverage"] == "unavailable"
    assert result["report"]["status"] == "insufficient"
    assert result["outcome"] == "model_fallback"


def test_agent_accepts_only_evidence_from_the_selected_case():
    store = FixtureStore()
    model = FixtureModel({"status": "observed", "evidence_refs": ["file:1"]})
    result = run_triage(
        {"day": "2011-02-06", "account": "A", "queue_position": 1}, store, "agent", model, budget=2
    )
    assert store.reads == ["device", "file"]
    assert result["outcome"] == "model_verified"
    assert result["report"]["evidence_refs"] == ["file:1"]
