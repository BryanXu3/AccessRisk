import pytest

from accessrisk.chain_contract import TASKS, evaluate_chain, validate_chain


def event(source, suffix, time, action, host="PC-1"):
    return {
        "id": f"{source}:{suffix}",
        "time": f"2010-01-04T{time}",
        "host": host,
        "action": action,
    }


def result(source, *events, coverage="complete"):
    total = {"complete": len(events), "truncated": 26, "unavailable": None}[coverage]
    return {"source": source, "coverage": coverage, "events": list(events), "total": total}


@pytest.mark.parametrize(
    ("task", "sources"),
    [
        ("connect_then_copy", ("device", "Connect", "file", "FileCopy")),
        ("logon_then_copy", ("logon", "Logon", "file", "FileCopy")),
        ("logon_then_connect", ("logon", "Logon", "device", "Connect")),
    ],
)
def test_task_predicates(task, sources):
    assert TASKS[task] == sources
    first, first_action, second, second_action = sources
    evidence = {
        first: result(first, event(first, "1", "08:00:00", first_action)),
        second: result(second, event(second, "2", "08:30:00", second_action)),
    }
    assert evaluate_chain(task, evidence) == {
        "status": "observed",
        "evidence_refs": [f"{first}:1", f"{second}:2"],
    }


@pytest.mark.parametrize(
    ("time", "host", "expected"),
    [
        ("08:00:00", "PC-1", "observed"),
        ("08:00:00", "PC-2", "not_observed"),
        ("07:59:59", "PC-1", "not_observed"),
        ("08:30:01", "PC-1", "not_observed"),
    ],
)
def test_chain_constraints(time, host, expected):
    evidence = {
        "device": result("device", event("device", "1", "08:00:00", "Connect")),
        "file": result("file", event("file", "2", time, "FileCopy", host)),
    }
    assert evaluate_chain("connect_then_copy", evidence)["status"] == expected


def test_complete_source_without_pertinent_events_proves_absence():
    for file_evidence in ({}, {"file": result("file", coverage="unavailable")}):
        for device in (
            result("device"),
            result("device", event("device", "1", "08:00:00", "Disconnect")),
        ):
            assert evaluate_chain("connect_then_copy", {**file_evidence, "device": device}) == {
                "status": "not_observed",
                "evidence_refs": [],
            }


def test_truncated_evidence_needs_a_witness():
    device = event("device", "1", "08:00:00", "Connect")
    evidence = {
        "device": result("device", device, coverage="truncated"),
        "file": result("file", event("file", "1", "09:00:00", "FileCopy")),
    }
    assert evaluate_chain("connect_then_copy", evidence) == {
        "status": "insufficient",
        "evidence_refs": [],
    }
    assert evaluate_chain("connect_then_copy", evidence, window_minutes=60) == {
        "status": "observed",
        "evidence_refs": ["device:1", "file:1"],
    }


def test_chain_report_accepts_valid_alternate_and_rejects_forged_pairs():
    evidence = {
        "device": result("device", event("device", "1", "08:00:00", "Connect")),
        "file": result(
            "file",
            event("file", "2", "08:15:00", "FileCopy"),
            event("file", "1", "08:05:00", "FileCopy"),
            event("file", "3", "08:20:00", "FileCopy", "PC-2"),
        ),
    }
    assert evaluate_chain("connect_then_copy", evidence)["evidence_refs"] == ["device:1", "file:1"]
    alternate = {"status": "observed", "evidence_refs": ["device:1", "file:2"]}
    assert validate_chain("connect_then_copy", evidence, alternate) == alternate

    for refs in (["file:2", "device:1"], ["device:1", "file:3"], ["device:1", "file:99"], []):
        with pytest.raises(ValueError):
            validate_chain(
                "connect_then_copy", evidence, {"status": "observed", "evidence_refs": refs}
            )
    with pytest.raises(ValueError):
        validate_chain(
            "connect_then_copy", evidence, {"status": "not_observed", "evidence_refs": []}
        )
    with pytest.raises(ValueError):
        validate_chain("connect_then_copy", evidence, {**alternate, "extra": True})


@pytest.mark.parametrize("window", [False, 0, -1, 2.5])
def test_invalid_windows(window):
    with pytest.raises(ValueError):
        evaluate_chain("connect_then_copy", {}, window)
