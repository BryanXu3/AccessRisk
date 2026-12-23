import hashlib

import pytest

from accessrisk.anchor_evidence import AnchorStore
from accessrisk.anchor_investigation import investigate_anchor
from accessrisk.review_ledger import ReviewLedger
from accessrisk.source_recheck import recheck_saved_record

DAY = "2011-02-12"
CASE = {
    "day": DAY,
    "rank": 1,
    "account": "FIRST",
    "option_id": "logon_then_copy:first",
    "question": "Does the anchor lead to a file copy?",
    "anchor_id": "logon:anchor",
}
FIXTURE = {
    **CASE,
    "id": f"queue:{DAY}:1:logon_then_copy:first",
    "task": "logon_then_copy",
    "hidden_source": None,
}
LOGON = "id,date,user,pc,activity\nanchor,02/12/2011 10:00:00,FIRST,PC-1,Logon\n"
FILES = (
    "id,date,user,pc,filename,content\n"
    "copy,02/12/2011 10:02:00,FIRST,PC-1,a.txt,redacted\n"
    "outside,02/12/2011 11:00:00,FIRST,PC-2,b.txt,redacted\n"
)
DEVICES = "id,date,user,pc,activity\nattach,02/12/2011 10:01:00,FIRST,PC-1,Connect\n"
ALL_MATCH = dict.fromkeys(("score_snapshot", "anchor", "followup", "decision"), "matched")


class Selection:
    model = "fixture"

    def __init__(self, source=None):
        self.source = source

    def chat(self, messages, *, tools):
        if self.source is None:
            return {}
        return {
            "tool_calls": [
                {
                    "function": {
                        "name": "query_from_anchor",
                        "arguments": {"source": self.source, "host": "PC-1"},
                    }
                }
            ]
        }


@pytest.fixture
def source_files(tmp_path):
    (tmp_path / "logon.csv").write_text(LOGON)
    (tmp_path / "file.csv").write_text(FILES)
    (tmp_path / "device.csv").write_text(DEVICES)
    scores = tmp_path / "scores.parquet"
    scores.write_bytes(b"saved score bytes")
    return tmp_path, scores


def _save(raw_dir, scores, *, policy="rule", model=None):
    result = investigate_anchor(FIXTURE, AnchorStore(raw_dir, DAY, "FIRST"), policy, model)
    ledger = ReviewLedger(raw_dir / "reviews.sqlite3")
    saved = ledger.save(
        case=CASE, result=result, snapshot_sha256=hashlib.sha256(scores.read_bytes()).hexdigest()
    )
    return ledger.get(saved["id"])["record"]


@pytest.mark.parametrize(
    ("policy", "model"), [("rule", None), ("broad", None), ("agent", Selection("device"))]
)
def test_rechecks_exact_saved_scope(source_files, policy, model):
    record = _save(*source_files, policy=policy, model=model)
    assert recheck_saved_record(record, *source_files) == {"status": "matched", "checks": ALL_MATCH}


def test_reports_score_followup_and_decision_changes(source_files):
    raw_dir, scores = source_files
    record = _save(*source_files)
    scores.write_bytes(b"different score bytes")
    (raw_dir / "file.csv").write_text(FILES.replace("10:02:00", "10:32:00"))
    report = recheck_saved_record(record, *source_files)
    assert report["status"] == "changed"
    assert report["checks"] == {
        **ALL_MATCH,
        "score_snapshot": "changed",
        "followup": "changed",
        "decision": "changed",
    }
    assert report["comparison"]["followup"] == {
        "source": "file",
        "saved": {"coverage": "complete", "total": 1},
        "current": {"coverage": "complete", "total": 0},
        "events": {"left_scope": ["file:copy"], "entered_scope": [], "fields_changed": []},
    }
    assert report["comparison"]["decision"] == {
        "saved": {"status": "observed", "evidence_refs": ["logon:anchor", "file:copy"]},
        "current": {"status": "not_observed", "evidence_refs": []},
    }


def test_followup_metadata_change_can_preserve_the_decision(source_files):
    raw_dir, _ = source_files
    record = _save(*source_files)
    (raw_dir / "file.csv").write_text(FILES.replace("10:02:00", "10:03:00"))
    report = recheck_saved_record(record, *source_files)
    assert report["status"] == "changed"
    assert report["checks"] == {**ALL_MATCH, "followup": "changed"}
    assert "decision" not in report["comparison"]
    assert report["comparison"]["followup"]["events"]["fields_changed"] == [
        {
            "id": "file:copy",
            "fields": {"time": {"saved": "2011-02-12T10:02:00", "current": "2011-02-12T10:03:00"}},
        }
    ]


def test_new_witness_changes_references_without_changing_verdict(source_files):
    raw_dir, _ = source_files
    record = _save(*source_files)
    (raw_dir / "file.csv").write_text(
        FILES + "earlier,02/12/2011 10:01:00,FIRST,PC-1,c.txt,redacted\n"
    )
    report = recheck_saved_record(record, *source_files)
    assert report["comparison"]["followup"]["events"]["entered_scope"] == ["file:earlier"]
    assert report["comparison"]["decision"]["saved"]["status"] == "observed"
    assert report["comparison"]["decision"]["current"] == {
        "status": "observed",
        "evidence_refs": ["logon:anchor", "file:earlier"],
    }


@pytest.mark.parametrize(
    ("remaining_log", "expected"), [(None, "unavailable"), ("other", "changed")]
)
def test_distinguishes_deleted_source_from_deleted_anchor(source_files, remaining_log, expected):
    raw_dir, _ = source_files
    record = _save(*source_files)
    logon = raw_dir / "logon.csv"
    if remaining_log is None:
        logon.unlink()
    else:
        logon.write_text(LOGON.replace("anchor,", "other,"))
    report = recheck_saved_record(record, *source_files)
    assert report["status"] == expected
    assert report["checks"] == {
        **ALL_MATCH,
        "anchor": expected,
        "followup": "unavailable",
        "decision": "unavailable",
    }
    assert report["comparison"]["anchor"]["current"]["total"] == (
        None if remaining_log is None else 0
    )
    assert ("events" in report["comparison"]["anchor"]) == (remaining_log is not None)


def test_unreadable_sources_and_scores_are_unavailable(source_files):
    raw_dir, scores = source_files
    record = _save(*source_files)
    scores.unlink()
    (raw_dir / "file.csv").write_text("wrong,columns\na,b\n")
    report = recheck_saved_record(record, *source_files)
    assert report["status"] == "unavailable"
    assert report["checks"] == {
        **ALL_MATCH,
        "score_snapshot": "unavailable",
        "followup": "unavailable",
        "decision": "unavailable",
    }
    assert report["comparison"]["followup"]["current"] == {"coverage": "unavailable", "total": None}
    assert "events" not in report["comparison"]["followup"]


def test_selection_failure_and_legacy_record(source_files):
    record = _save(*source_files, policy="agent", model=Selection())
    assert recheck_saved_record(record, *source_files) == {
        "status": "unavailable",
        "checks": {**ALL_MATCH, "followup": "not_recorded", "decision": "unavailable"},
    }
    record.pop("snapshot_sha256")
    record["result"].pop("trace")
    assert recheck_saved_record(record, *source_files) == {
        "status": "unavailable",
        "checks": {
            "score_snapshot": "not_recorded",
            "anchor": "unavailable",
            "followup": "not_recorded",
            "decision": "unavailable",
        },
    }


def test_same_truncated_sample_and_total_are_insufficient_for_match(source_files):
    raw_dir, _ = source_files
    (raw_dir / "file.csv").write_text(
        FILES
        + "".join(f"extra-{i},02/12/2011 10:03:00,FIRST,PC-1,c.txt,redacted\n" for i in range(25))
    )
    record = _save(*source_files)
    report = recheck_saved_record(record, *source_files)
    assert report["status"] == "unavailable"
    assert report["checks"] == {**ALL_MATCH, "followup": "unavailable", "decision": "unavailable"}
    assert report["comparison"]["followup"] == {
        "source": "file",
        "saved": {"coverage": "truncated", "total": 26},
        "current": {"coverage": "truncated", "total": 26},
    }


def test_broad_rechecks_outside_anchor_window(source_files):
    raw_dir, _ = source_files
    record = _save(*source_files, policy="broad")
    (raw_dir / "file.csv").write_text(FILES.replace("11:00:00", "12:00:00"))
    report = recheck_saved_record(record, *source_files)
    assert report["status"] == "changed"
    assert report["checks"] == {**ALL_MATCH, "followup": "changed"}
    assert report["comparison"]["followup"]["events"]["fields_changed"][0]["id"] == "file:outside"


def test_rejects_malformed_trace_without_losing_other_checks(source_files):
    record = _save(*source_files)
    record["result"]["trace"][1]["source"] = ["file"]
    assert recheck_saved_record(record, *source_files) == {
        "status": "unavailable",
        "checks": {**ALL_MATCH, "followup": "unavailable", "decision": "unavailable"},
    }
