from accessrisk.anchor_investigation import investigate_anchor


class CaseStore:
    day = "2011-04-12"
    account = "SYNTHETIC-1"

    def __init__(self):
        self.queries = []

    def anchor(self, source, event_id):
        self.queries.append((source, event_id))
        return {
            "id": event_id,
            "time": self.day + "T20:49:19",
            "host": "SIM-DESK",
            "action": "Logon",
        }

    def followup(self, source, anchor, host, *, unavailable):
        self.queries.append((source, host, unavailable))
        assert host == anchor["host"]
        return {
            "source": source,
            "coverage": "complete",
            "total": 1,
            "events": [
                {
                    "id": "file:copy",
                    "time": self.day + "T20:53:32",
                    "host": host,
                    "action": "FileCopy",
                }
            ],
        }


class Model:
    model = "fixture"

    def __init__(self, host):
        self.host = host

    def chat(self, messages, *, tools):
        assert "SIM-DESK" in messages[-1]["content"]
        return {
            "tool_calls": [
                {
                    "function": {
                        "name": "query_from_anchor",
                        "arguments": {
                            "source": "file",
                            "host": self.host,
                        },
                    }
                }
            ]
        }


CASE = {
    "task": "logon_then_copy",
    "day": CaseStore.day,
    "account": CaseStore.account,
    "anchor_id": "logon:anchor",
    "hidden_source": None,
    "id": "logon-copy",
}


def test_anchored_lookup_produces_two_verifiable_references():
    store = CaseStore()
    result = investigate_anchor(CASE, store, "agent", Model("SIM-DESK"))
    assert result["query_count"] == 2
    assert result["decision"] == {
        "status": "observed",
        "evidence_refs": ["logon:anchor", "file:copy"],
    }
    assert store.queries == [("logon", "logon:anchor"), ("file", "SIM-DESK", False)]


def test_model_cannot_change_the_host_returned_by_anchor():
    store = CaseStore()
    result = investigate_anchor(CASE, store, "agent", Model("PC-OTHER"))
    assert result["stop_reason"] == "selection_error"
    assert result["decision"] == {"status": "insufficient", "evidence_refs": []}
    assert result["query_count"] == 1
    assert store.queries == [("logon", "logon:anchor")]
