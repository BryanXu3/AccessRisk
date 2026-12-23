import pytest

from accessrisk.triage_evidence import EVENT_LIMIT, SOURCES, EvidenceStore


def test_query_returns_only_metadata_for_fixed_account_day(tmp_path):
    (tmp_path / "file.csv").write_text(
        "id,date,user,pc,filename,content\n"
        "other-user,02/12/2011 10:00:00,SECOND,PC-2,other.doc,payload\n"
        "other-day,02/13/2011 00:00:00,FIRST,PC-1,other.doc,payload\n"
        "event,02/12/2011 00:00:00,FIRST,PC-1,private.doc,private content\n"
    )
    store = EvidenceStore(tmp_path, "2011-02-12", "FIRST")
    assert SOURCES == ("logon", "device", "file")
    assert store.query("file") == {
        "source": "file",
        "coverage": "complete",
        "total": 1,
        "events": [
            {
                "id": "file:event",
                "time": "2011-02-12T00:00:00",
                "host": "PC-1",
                "action": "FileCopy",
            }
        ],
    }
    with pytest.raises(ValueError):
        store.query("answers")


def test_query_counts_all_events_and_keeps_cached_sample_unmodified(tmp_path):
    path = tmp_path / "logon.csv"
    path.write_text(
        "id,date,user,pc,activity\n"
        + "".join(
            f"event-{second:02},02/12/2011 10:00:{second:02},FIRST,PC-1,Logon\n"
            for second in reversed(range(EVENT_LIMIT + 1))
        )
    )
    store = EvidenceStore(tmp_path, "2011-02-12", "FIRST")
    result = store.query("logon")
    assert result["coverage"] == "truncated"
    assert result["total"] == EVENT_LIMIT + 1
    assert [event["id"] for event in result["events"]] == [
        f"logon:event-{second:02}" for second in range(EVENT_LIMIT)
    ]
    result["events"].clear()
    path.unlink()
    assert len(store.query("logon")["events"]) == EVENT_LIMIT


@pytest.mark.parametrize(
    ("contents", "coverage", "total"),
    [
        (None, "unavailable", None),
        ("unexpected,columns\na,b\n", "unavailable", None),
        ("id,date,user,pc,activity\na,invalid,FIRST,PC-1,Connect\n", "unavailable", None),
        ("id,date,user,pc,activity\na,02/12/2011 10:00:00,SECOND,PC-2,Connect\n", "complete", 0),
    ],
)
def test_query_distinguishes_empty_coverage_from_unavailable(tmp_path, contents, coverage, total):
    if contents is not None:
        (tmp_path / "device.csv").write_text(contents)
    store = EvidenceStore(tmp_path, "2011-02-12", "FIRST")
    assert store.query("device") == {
        "source": "device",
        "coverage": coverage,
        "total": total,
        "events": [],
    }
