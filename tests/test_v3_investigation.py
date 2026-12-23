import json

import pytest

from accessrisk.ollama_triage import OllamaError
from accessrisk.v3_investigation import (
    BUDGET,
    Observation,
    SourceLookupError,
    constructed_corpus,
    evaluate,
    investigate,
)

QUESTION = "Compare database enforcement to authorization approval."
REQUIRED = ("database", "authorization")
RECORDS = {
    "database": Observation("private:db", "allowed"),
    "authorization": Observation("private:auth", "deny"),
}


class ScriptedModel:
    model = "test-fixture"

    def __init__(self, *calls):
        self.calls = iter(calls)
        self.prompts = []
        self.tools = []

    def chat(self, messages, *, tools):
        self.prompts.append(json.loads(messages[-1]["content"]))
        self.tools.append({item["function"]["name"] for item in tools})
        choice = next(self.calls)
        if isinstance(choice, Exception):
            raise choice
        name, args = choice
        return {
            "content": "Claimed verdict and fabricated reference",
            "tool_calls": [{"function": {"name": name, "arguments": args}}],
        }


def test_only_backend_can_set_verdict_or_citations():
    router = ScriptedModel(("read_authorization", {}), ("read_database", {}))
    output = investigate(QUESTION, REQUIRED, RECORDS.get, model=router)
    assert output["decision"] == {
        "status": "drift",
        "reason": "authorization_mismatch",
        "refs": ["private:db", "private:auth"],
    }
    assert output["source_calls"] == output["model_calls"] == BUDGET
    assert router.prompts == [
        {"question": QUESTION, "source_results": {}},
        {
            "question": QUESTION,
            "source_results": {"authorization": {"status": "observed", "fact": "deny"}},
        },
    ]
    assert "read_authorization" not in router.tools[-1]


@pytest.mark.parametrize(
    ("second_call", "error"),
    [
        (("read_database", {}), "invalid_tool_name_or_arguments"),
        (("read_authorization", {"query": "extra argument"}), "invalid_tool_name_or_arguments"),
        (OllamaError("private transport details"), "ollama_request_failed"),
    ],
)
def test_invalid_selection_consumes_attempt_without_lookups(second_call, error):
    router = ScriptedModel(("read_database", {}), second_call)
    output = investigate(QUESTION, REQUIRED, RECORDS.get, model=router)
    assert output["decision"]["status"] == "unknown"
    assert output["decision"]["refs"] == []
    assert output["trace"][-1]["error"] == error
    assert output["source_calls"] == 1
    assert output["model_calls"] == BUDGET
    assert "private transport details" not in json.dumps(output)


@pytest.mark.parametrize(
    "bad_record",
    [
        Observation("bad\nref", "deny"),
        Observation("private:db", "deny"),
        Observation("another", "allowed"),
        None,
    ],
)
def test_missing_or_invalid_evidence_requires_abstention(bad_record):
    output = investigate(QUESTION, REQUIRED, {**RECORDS, "authorization": bad_record}.get)
    assert output["decision"] == {
        "status": "unknown",
        "reason": "mandatory_evidence_missing",
        "refs": [],
    }
    assert output["trace"][-1]["result"]["status"] == (
        "unavailable" if bad_record is None else "invalid"
    )


def test_lookup_failure_is_retained_with_sanitized_status():
    def lookup(source):
        if source == "database":
            raise SourceLookupError("private source failure")
        return RECORDS.get(source)

    output = investigate(QUESTION, REQUIRED, lookup)
    assert output["decision"]["status"] == "unknown"
    assert "source_request_failed" in json.dumps(output)
    assert "private source failure" not in json.dumps(output)


def test_paired_corpus_outcomes_and_evidence_are_independently_checked():
    for complete, incomplete in zip(*[iter(constructed_corpus())] * 2, strict=True):
        assert complete.question == incomplete.question
        assert complete.records.keys() - incomplete.records.keys() == {incomplete.missing}
        for scenario in (complete, incomplete):
            router = ScriptedModel(*[(f"read_{source}", {}) for source in scenario.required])
            result = investigate(
                scenario.question, scenario.required, scenario.records.get, model=router
            )
            assert result["decision"] == {
                "status": scenario.expected_status,
                "reason": scenario.expected_reason,
                "refs": list(scenario.expected_refs),
            }


def test_report_counts_grounded_and_incidental_abstention_separately():
    report = evaluate()["policies"]["keyword"]
    assert report["metrics"]["cases"] == len(constructed_corpus())
    assert report["metrics"]["source_calls"] == BUDGET * report["metrics"]["cases"]
    assert report["metrics"]["grounded_decisions"] < report["metrics"]["exact_decisions"]
    assert any(attempt["exact"] and not attempt["grounded"] for attempt in report["attempts"])
