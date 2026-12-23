import json
from dataclasses import replace
from pathlib import Path

import pytest

from accessrisk.routing_comparison import (
    DEFAULT_MODEL,
    POLICIES,
    compare,
    corpora,
    run_case,
    verify,
)
from accessrisk.v3_investigation import investigate

ROOT = Path(__file__).resolve().parents[1]


class Router:
    model = DEFAULT_MODEL

    def __init__(self):
        self.prompts = []

    def chat(self, messages, *, tools):
        facts = json.loads(messages[-1]["content"])
        names = [tool["function"]["name"] for tool in tools]
        self.prompts.append((facts, names))
        return {"tool_calls": [{"function": {"name": names[0], "arguments": {}}}]}


def test_fixed_lookup_uses_one_slot_and_keeps_the_comparator_private():
    case = corpora(ROOT)["native"][1]
    router = Router()
    result = run_case(case, "agent_first", router)
    assert result["source_calls"] == 2 and result["model_calls"] == 1
    assert result["decision"] == "drift" and result["grounded"]
    prompt, names = router.prompts[0]
    assert prompt == {
        "question": case.question,
        "source_results": {"database": {"status": "observed", "fact": "allowed"}},
    }
    assert names == ["read_authorization", "read_identity", "read_catalog"]
    assert "native:db" not in json.dumps(router.prompts)
    other = Router()
    investigate(
        case.question, ("database", "catalog"), case.records.get, model=other, database_first=True
    )
    assert other.prompts == router.prompts


def test_database_gap_does_not_skip_the_second_lookup_or_invent_a_reference():
    case = next(c for c in corpora(ROOT)["supplemental"] if c.missing == "database")
    router = Router()
    result = run_case(case, "agent_first", router)
    assert result["trace"][0] == {"source": "database", "status": "unavailable", "fact": None}
    assert result["source_calls"] == 2 and result["model_calls"] == 1
    assert result["exact"] and result["grounded"]
    assert result["decision"] == "unknown"
    # The same abstention is incidental if the model did not fetch the available companion.
    missing_other = next(
        c
        for c in corpora(ROOT)["supplemental"]
        if c.missing == "database" and c.required[1] == "identity"
    )
    opposite = run_case(missing_other, "agent_first", Router())
    assert opposite["exact"] and not opposite["grounded"]


def test_repeated_database_selection_does_not_buy_an_extra_attempt():
    class BadRouter(Router):
        def chat(self, messages, *, tools):
            return {"tool_calls": [{"function": {"name": "read_database", "arguments": {}}}]}

    row = run_case(corpora(ROOT)["native"][1], "agent_first", BadRouter())
    assert row["source_calls"] == row["model_calls"] == 1
    assert row["trace"][1]["status"] == "error"
    assert row["decision"] == "unknown" and not row["grounded"]


def test_replay_checks_each_trace_and_label_before_browser_export():
    groups = corpora(ROOT)
    report = compare(groups, Router())
    result = verify(report, groups)
    assert set(result["sets"]["native"][0]["results"]) == set(POLICIES)
    assert "native:db" not in json.dumps(result)
    report["sets"]["native"][0]["results"]["agent_first"]["trace"][0]["fact"] = "denied"
    with pytest.raises(ValueError, match="Evidence mismatch"):
        verify(report, groups)
    groups["native"] = (replace(groups["native"][0], question="Edited"), groups["native"][1])
    with pytest.raises(ValueError, match="corpus mismatch"):
        verify(report, groups)


def test_legacy_keyword_and_native_attempts_still_match_saved_evidence():
    groups = corpora(ROOT)
    old = json.loads((ROOT / "results/pilot-v3/agent-constructed.json").read_text())
    for case, record in zip(
        groups["original"], old["policies"]["keyword"]["attempts"], strict=True
    ):
        result = run_case(case, "keyword")
        assert result["grounded"] == record["grounded"]
        assert result["decision"] == record["decision"]["status"]
        assert [s["source"] for s in result["trace"]] == [s["source"] for s in record["trace"]]
    saved = json.loads((ROOT / "results/pilot-v3/agent-native.json").read_text())
    for case, record in zip(groups["native"], saved["attempts"], strict=True):
        assert run_case(case, "keyword")["decision"] == record["expected"]


def test_two_local_trials_recompute_without_model_calls():
    groups = corpora(ROOT)
    projections = []
    for filename in ("run.json", "reverse.json"):
        report = json.loads((ROOT / "results/routing-comparison-v1" / filename).read_bytes())
        projections.append(verify(report, groups))
        assert (
            sum(m["model_calls"] for counts in report["metrics"].values() for m in counts.values())
            == 126
        )
        for rows in report["sets"].values():
            for row in rows:
                for key, attempt in row["results"].items():
                    assert attempt["source_calls"] == 2
                    if key.endswith("_first"):
                        assert attempt["trace"][0]["source"] == "database"
    changed = [
        (a["id"], policy)
        for group in groups
        for a, b in zip(*(p["sets"][group] for p in projections), strict=True)
        for policy in POLICIES
        if a["results"][policy] != b["results"][policy]
    ]
    assert changed == [("obsolete-identity", "agent"), ("obsolete-identity", "agent_first")]
