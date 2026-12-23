import json

from accessrisk.anchor_evidence import AnchorStore
from accessrisk.path_eval import score, summarize
from accessrisk.path_investigation import investigate_path

CASE = {
    "id": "one",
    "day": "2011-02-12",
    "account": "fixture",
    "anchor_id": "logon:l",
    "alert_counts": {"device": 2, "file": 1},
    "hidden_source": None,
    "expected": "observed",
    "witness_refs": ["logon:l", "device:c", "file:f"],
}


def _store(tmp_path, copy_time="10:30:00", copy_host="PC1"):
    (tmp_path / "logon.csv").write_text(
        "id,date,user,pc,activity\nl,02/12/2011 10:00:00,fixture,PC1,Logon\n"
    )
    (tmp_path / "device.csv").write_text(
        "id,date,user,pc,activity\nc,02/12/2011 10:05:00,fixture,PC1,Connect\n"
        "d,02/12/2011 10:09:00,fixture,PC1,Disconnect\n"
    )
    (tmp_path / "file.csv").write_text(
        f"id,date,user,pc\nf,02/12/2011 {copy_time},fixture,{copy_host}\n"
    )
    return AnchorStore(tmp_path, CASE["day"], CASE["account"])


def test_oracle_and_adaptive_order(tmp_path):
    result = investigate_path(CASE, _store(tmp_path), "adaptive")
    assert [step["source"] for step in result["trace"]] == ["logon", "file", "device"]
    assert result["decision"] == {"status": "observed", "evidence_refs": CASE["witness_refs"]}
    measured = summarize([CASE], [score(CASE, result)])
    assert measured["passed"] == measured["witness_correct"] == 1
    assert measured["mean_queries"] == 3


def test_complete_exclusion_short_circuits_missing_other_source(tmp_path):
    empty_scope = _store(tmp_path, copy_host="PC-OTHER")
    case = {**CASE, "hidden_source": "device"}
    result = investigate_path(case, empty_scope, "file-first")
    assert result["decision"]["status"] == "not_observed"
    assert result["query_count"] == 2
    reversed_order = investigate_path(CASE, _store(tmp_path, copy_time="10:01:00"), "device-first")
    assert reversed_order["decision"]["status"] == "not_observed"
    assert reversed_order["query_count"] == 3


def test_missing_positive_source_preserves_unknown(tmp_path):
    case = {**CASE, "hidden_source": "file", "expected": "insufficient", "witness_refs": []}
    result = investigate_path(case, _store(tmp_path), "device-first")
    assert result["decision"] == {"status": "insufficient", "evidence_refs": []}
    assert result["evidence"]["file"]["coverage"] == "unavailable"
    assert result["query_count"] == 3
    assert summarize([case], [score(case, result)])["unknown_correct"] == 1


def test_agent_gets_observations_and_cannot_revisit_source(tmp_path):
    class RepeatedSource:
        def __init__(self):
            self.inputs = []

        def chat(self, messages, *, tools):
            self.inputs.append(json.loads(messages[1]["content"]))
            return {
                "tool_calls": [
                    {"function": {"name": "query_evidence", "arguments": {"source": "device"}}}
                ]
            }

    model = RepeatedSource()
    result = investigate_path(CASE, _store(tmp_path), "agent", model)
    assert result["stop_reason"] == "selection_error"
    assert result["query_count"] == 2
    assert "file" not in result["evidence"]
    assert model.inputs[0]["day_activity_counts"] == CASE["alert_counts"]
    assert model.inputs[0]["results_so_far"] == {}
    assert model.inputs[1]["results_so_far"]["device"]["events"][0]["id"] == "device:c"
    assert all(
        "expected" not in inputs and "hidden_source" not in inputs for inputs in model.inputs
    )


def test_named_tools_only_expose_remaining_source(tmp_path):
    class NamedToolModel:
        def __init__(self):
            self.menus = []

        def chat(self, messages, *, tools):
            names = [tool["function"]["name"] for tool in tools]
            self.menus.append(names)
            return {"tool_calls": [{"function": {"name": names[0], "arguments": {}}}]}

    model = NamedToolModel()
    result = investigate_path(CASE, _store(tmp_path), "agent-named-tools", model)
    assert model.menus == [["read_device", "read_file"], ["read_file"]]
    assert score(CASE, result)["passed"]
