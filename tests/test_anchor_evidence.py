import pytest

from accessrisk.anchor_evidence import AnchorStore


@pytest.fixture
def store(tmp_path):
    (tmp_path / "logon.csv").write_text(
        "id,date,user,pc,activity\n"
        "anchor,02/12/2011 23:45:00,FIRST,PC-1,Logon\n"
        "other-user,02/12/2011 23:45:00,SECOND,PC-1,Logon\n"
        "other-day,02/13/2011 00:00:00,FIRST,PC-1,Logon\n"
        "daytime,02/12/2011 10:00:00,FIRST,PC-1,Logon\n"
    )
    return AnchorStore(tmp_path, "2011-02-12", "FIRST", row_limit=2)


def test_anchor_requires_exact_stable_id_and_account_day(store):
    assert store.anchor("logon", "logon:daytime") == {
        "id": "logon:daytime",
        "time": "2011-02-12T10:00:00",
        "host": "PC-1",
        "action": "Logon",
    }
    for event_id in (
        "daytime",
        "logon:time",
        "logon:other-day",
        "logon:other-user",
        "file:daytime",
    ):
        assert store.anchor("logon", event_id) is None
    with pytest.raises(ValueError):
        store.anchor("answers", "answers:secret")


def test_followup_counts_inclusive_window_and_caps_safe_metadata(store):
    (store.raw_dir / "file.csv").write_text(
        "id,date,user,pc,filename,content\n"
        "outside-later,02/12/2011 10:30:01,FIRST,PC-1,secret,secret\n"
        "end,02/12/2011 10:30:00,FIRST,PC-1,secret,secret\n"
        "middle,02/12/2011 10:13:00,FIRST,PC-1,secret,secret\n"
        "other-user,02/12/2011 10:00:00,SECOND,PC-1,secret,secret\n"
        "other-host,02/12/2011 10:00:00,FIRST,PC-2,secret,secret\n"
        "outside-earlier,02/12/2011 09:59:59,FIRST,PC-1,secret,secret\n"
        "start,02/12/2011 10:00:00,FIRST,PC-1,secret,secret\n"
    )
    result = store.followup("file", store.anchor("logon", "logon:daytime"), "PC-1")
    assert result == {
        "source": "file",
        "coverage": "truncated",
        "total": 3,
        "events": [
            {
                "id": "file:start",
                "time": "2011-02-12T10:00:00",
                "host": "PC-1",
                "action": "FileCopy",
            },
            {
                "id": "file:middle",
                "time": "2011-02-12T10:13:00",
                "host": "PC-1",
                "action": "FileCopy",
            },
        ],
    }
    expanded = AnchorStore(store.raw_dir, store.day, store.account, row_limit=3)
    expanded_anchor = expanded.anchor("logon", "logon:daytime")
    expanded_result = expanded.followup("file", expanded_anchor, "PC-1")
    assert expanded_result["coverage"] == "complete"
    assert expanded_result["events"][-1]["id"] == "file:end"


def test_followup_cannot_cross_case_day_or_use_changed_host_or_anchor(store):
    (store.raw_dir / "device.csv").write_text(
        "id,date,user,pc,activity\n"
        "case-day,02/12/2011 23:59:59,FIRST,PC-1,Connect\n"
        "next-day,02/13/2011 00:00:00,FIRST,PC-1,Connect\n"
    )
    anchor = store.anchor("logon", "logon:anchor")
    (store.raw_dir / "logon.csv").unlink()
    result = store.followup("device", anchor, "PC-1")
    assert result["coverage"] == "complete"
    assert result["total"] == 1
    assert [event["id"] for event in result["events"]] == ["device:case-day"]
    unavailable = {"source": "device", "coverage": "unavailable", "total": None, "events": []}
    assert store.followup("device", anchor, "PC-2") == unavailable
    assert store.followup("device", anchor, "PC-1", unavailable=True) == unavailable
    changed_anchor = {**anchor, "time": "2011-02-12T10:00:00"}
    assert store.followup("device", changed_anchor, "PC-1") == unavailable


@pytest.mark.parametrize(
    "contents",
    [
        None,
        "unexpected,columns\na,b\n",
        "id,date,user,pc,activity\na,invalid,FIRST,PC-1,Connect\n",
        "id,date,user,pc,activity\na,02/12/2011 10:00:00,FIRST,PC-1,\n",
    ],
)
def test_missing_or_malformed_source_is_unavailable(store, contents):
    if contents is not None:
        (store.raw_dir / "device.csv").write_text(contents)
    assert store.anchor("device", "device:a") is None
    result = store.followup("device", store.anchor("logon", "logon:daytime"), "PC-1")
    assert result == {"source": "device", "coverage": "unavailable", "total": None, "events": []}
