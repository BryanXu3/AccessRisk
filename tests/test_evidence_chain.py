from accessrisk.evidence_chain import investigate


class CaseStore:
    day = "2011-02-12"
    account = "SYNTHETIC-1"

    def __init__(self):
        self.queries = []

    def query(self, source):
        self.queries.append(source)
        return {
            "source": source,
            "coverage": "complete",
            "total": 1,
            "events": [
                {
                    "id": f"{source}:event",
                    "time": f"{self.day}T07:11:50",
                    "host": "PC-1",
                    "action": "Logon",
                }
            ],
        }


class InvalidSecondQuery:
    model = "fixture"

    def chat(self, messages, *, tools):
        source = "logon" if len(messages) == 2 else "file_archive"
        return {
            "role": "assistant",
            "tool_calls": [
                {
                    "function": {
                        "name": "query_case_events",
                        "arguments": {"source": source},
                    }
                }
            ],
        }


def test_rejects_unknown_second_source_and_records_unresolved_status():
    store = CaseStore()
    out = investigate("logon_then_copy", store, "agent", InvalidSecondQuery())
    assert store.queries == ["logon"]
    assert out["query_count"] == 1
    assert out["trace"][-1] == {"error": "Unknown source", "origin": "selection"}
    assert out["stop_reason"] == "selection_error"
    assert out["decision"] == {"status": "insufficient", "evidence_refs": []}


def test_masked_source_is_not_read_by_fixed_rule():
    store = CaseStore()
    out = investigate("logon_then_copy", store, "rule", hidden_source="file")
    assert store.queries == ["logon"]
    assert out["query_count"] == 2
    assert out["trace"][-1]["coverage"] == "unavailable"
    assert out["decision"] == {"status": "insufficient", "evidence_refs": []}
