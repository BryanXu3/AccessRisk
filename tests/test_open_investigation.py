import json

from accessrisk.anchor_evidence import AnchorStore
from accessrisk.open_eval import score_open
from accessrisk.open_investigation import investigate_open

CASE = {
    "id": "fixture",
    "day": "2011-02-12",
    "account": "demo",
    "anchor_id": "logon:anchor",
    "question": "Did the user disconnect the device and log off?",
    "goal": "disconnect_then_logoff",
    "expected": "observed",
    "witness_refs": ["logon:anchor", "device:disconnect", "logon:end"],
    "hidden_source": None,
}


def _store(tmp_path):
    (tmp_path / "logon.csv").write_text(
        "id,date,user,pc,activity\n"
        "anchor,02/12/2011 10:00:00,demo,PC1,Logon\n"
        "early,02/12/2011 10:01:00,demo,PC1,Logoff\n"
        "end,02/12/2011 10:30:00,demo,PC1,Logoff\n"
        "other,02/12/2011 10:05:00,demo,PC2,Logoff\n"
    )
    (tmp_path / "device.csv").write_text(
        "id,date,user,pc,activity\ndisconnect,02/12/2011 10:04:00,demo,PC1,Disconnect\n"
    )
    (tmp_path / "file.csv").write_text("id,date,user,pc\n")
    return AnchorStore(tmp_path, CASE["day"], CASE["account"])


def test_fixed_budget_requires_right_order_and_host(tmp_path):
    result = investigate_open(CASE, _store(tmp_path), "rule")
    assert result["decision"]["evidence_refs"] == CASE["witness_refs"]
    assert result["query_count"] == 3
    assert score_open(CASE, result)["passed"]


def test_missing_source_is_not_a_complete_negative(tmp_path):
    case = {**CASE, "hidden_source": "logon", "expected": "insufficient", "witness_refs": []}
    result = investigate_open(case, _store(tmp_path), "rule")
    assert result["decision"]["status"] == "insufficient"
    assert score_open(case, result)["passed"]


def test_missed_source_cannot_pass_a_missing_sample_by_accident(tmp_path):
    case = {
        **CASE,
        "question": "A file and a device were involved. Look for the final action.",
        "hidden_source": "logon",
        "expected": "insufficient",
        "witness_refs": [],
    }
    verdict = score_open(case, investigate_open(case, _store(tmp_path), "rule"))
    assert verdict["verdict_correct"]
    assert verdict["routed"] is verdict["passed"] is False


def test_model_never_receives_ground_truth_and_tool_reuse_is_rejected(tmp_path):
    class Duplicate:
        model = "qwen3.8:27b"

        def chat(self, messages, *, tools):
            prompt = json.loads(messages[-1]["content"])
            assert set(prompt) == {"question", "login_anchor", "results_so_far"}
            assert "logon" not in prompt["results_so_far"]
            return {"tool_calls": [{"function": {"name": "read_device", "arguments": {}}}]}

    output = investigate_open(CASE, _store(tmp_path), "agent", Duplicate())
    assert output["stop_reason"] == "selection_error"
    assert output["query_count"] == 2
    assert "logon" not in output["evidence"]
