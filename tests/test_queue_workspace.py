import hashlib

import duckdb
import pytest
from test_replay_server import PAYLOAD, request
from test_replay_server import server as replay_http_server  # noqa: F401 - pytest fixture

from accessrisk import replay_server


@pytest.fixture
def queue_server(replay_http_server):  # noqa: F811 - pytest fixture
    workspace = replay_http_server.queue_workspace
    workspace.scores.parent.mkdir(parents=True)
    workspace.staged.mkdir(parents=True)
    with duckdb.connect() as db:
        db.execute(
            """
            COPY (
                SELECT TIMESTAMP '2011-02-12' AS day, concat('acct', lpad(i::VARCHAR, 2, '0'))
                       AS account, 1.0 AS score, false AS label,
                       'common_candidates_with_device' AS arm
                FROM range(1, 22) candidates(i)
                UNION ALL SELECT '2011-02-10', 'old', 0.1, true, 'common_candidates_with_device'
                UNION ALL SELECT '2011-02-11', 'excluded', 9.0, true, 'other'
            ) TO ? (FORMAT PARQUET)
            """,
            [str(workspace.scores)],
        )
        db.from_parquet(str(workspace.scores)).create_view("candidates")
        db.execute(
            """
            COPY (
                SELECT DISTINCT day, account, 1 AS logon_count, 1 AS logon_hosts,
                       1 AS file_count, 1 AS file_hosts, 1 AS connect_count, 1 AS connect_hosts
                FROM candidates
            ) TO ? (FORMAT PARQUET)
            """,
            [str(workspace.staged / "user_day.parquet")],
        )
        db.execute(
            """
            COPY (
                SELECT DISTINCT day, account, 'a' AS logon_first_id, 'b' AS logon_last_id,
                       'c' AS file_first_id, 'd' AS file_last_id,
                       'e' AS connect_first_id, 'e' AS connect_last_id
                FROM candidates
            ) TO ? (FORMAT PARQUET)
            """,
            [str(workspace.staged / "evidence.parquet")],
        )
    return replay_http_server


def test_queue_reads_observed_arm_in_order_and_builds_options(queue_server):
    assert request(queue_server, "/api/queue/days") == (
        200,
        {
            "limit": 20,
            "days": [{"day": "2011-02-10", "total": 1}, {"day": "2011-02-12", "total": 21}],
        },
    )
    status, page = request(queue_server, "/api/queue?day=2011-02-12")
    assert status == 200
    cases = page.pop("cases")
    assert page == {"day": "2011-02-12", "total": 21, "limit": 20}
    assert [case["account"] for case in cases] == [f"acct{i:02}" for i in range(1, 21)]
    first = cases[0]
    assert set(first) == {"day", "account", "queue_position", "score", "signals", "options"}
    assert first["queue_position"] == 1
    assert len(first["signals"]) == 6
    assert [option["id"] for option in first["options"]] == [
        "connect_then_copy:first",
        "logon_then_copy:first",
        "logon_then_copy:last",
        "logon_then_connect:first",
        "logon_then_connect:last",
    ]
    assert first["options"][0]["anchor_id"] == "device:e"
    assert "首次" in first["options"][0]["question"]
    assert "末次" in first["options"][2]["question"]


def test_queue_requires_exact_server_options_and_shares_lock(queue_server, monkeypatch):
    def investigate(fixture, store, policy, model):
        assert fixture == {
            "id": "queue:2011-02-12:1:connect_then_copy:first",
            "day": "2011-02-12",
            "account": "acct01",
            "task": "connect_then_copy",
            "anchor_id": "device:e",
            "hidden_source": None,
            "question": "该账号当日首次连接设备后 30 分钟内，同一主机是否出现复制文件事件？",
        }
        assert (store.day, store.account) == ("2011-02-12", "acct01")
        assert policy == "rule"
        assert model is None
        return result

    result = {
        "query_count": 2,
        "policy": "rule",
        "model": None,
        "decision": {"status": "observed", "evidence_refs": ["device:e"]},
    }
    monkeypatch.setattr(replay_server, "investigate_anchor", investigate)
    payload = {
        "day": "2011-02-12",
        "rank": 1,
        "option_id": "connect_then_copy:first",
        "policy": PAYLOAD["policy"],
        "model": PAYLOAD["model"],
    }
    code, body = request(queue_server, "/api/investigate", payload)
    assert code == 200
    assert body["result"] == result
    record_id = body["run_id"]
    endpoint = f"/api/investigation?id={record_id}"
    code, detail = request(queue_server, endpoint)
    assert code == 200
    assert detail["integrity_ok"] is True
    assert detail["state"] == "pending"
    assert detail["version"] == 0
    assert detail["record"]["result"] == result
    assert detail["record"]["case"]["anchor_id"] == "device:e"
    assert (
        detail["record"]["snapshot_sha256"]
        == hashlib.sha256(queue_server.queue_workspace.scores.read_bytes()).hexdigest()
    )
    review = {"id": record_id, "state": "follow_up", "note": " 核对同主机 ", "version": 0}
    assert request(queue_server, "/api/review", review | {"version": True})[0] == 400
    assert request(queue_server, "/api/review", review | {"note": " "})[0] == 400
    assert request(queue_server, "/api/review", review | {"state": {}})[0] == 400
    code, updated = request(queue_server, "/api/review", review)
    assert code == 200
    assert updated["sha256"] == detail["sha256"]
    assert updated["version"] == 1
    assert updated["events"][0]["note"] == "核对同主机"
    assert request(queue_server, "/api/review", review)[0] == 409
    assert request(queue_server, endpoint) == (200, updated)
    assert request(queue_server, "/api/investigation?id=invalid")[0] == 400
    assert request(queue_server, f"/api/investigation?id={'0' * 32}")[0] == 404
    code, listing = request(queue_server, "/api/investigations?day=2011-02-12&rank=1")
    assert code == 200
    assert [(run["id"], run["state"]) for run in listing["runs"]] == [(record_id, "follow_up")]
    assert request(queue_server, "/api/investigations?day=2011-02-12&rank=2") == (200, {"runs": []})
    for changes in (
        {"rank": True},
        {"rank": 21},
        {"day": "20110212"},
        {"anchor_id": "device:c"},
        {"option_id": ["connect_then_copy:first"]},
    ):
        assert request(queue_server, "/api/investigate", {**payload, **changes})[0] == 400
    for changes in (
        {"option_id": "connect_then_copy:last"},
        {"day": "2011-02-11"},
        {"day": "2011-02-10", "rank": 2},
    ):
        assert request(queue_server, "/api/investigate", {**payload, **changes})[0] == 404
    with queue_server.replay_lock:
        assert request(queue_server, "/api/investigate", payload)[0] == 409
    assert (
        request(
            queue_server, "/api/investigate", payload, headers={"Origin": "https://external.test"}
        )[0]
        == 403
    )

    assert request(queue_server, "/api/investigations") == (200, listing)


def test_queue_unavailable_and_invalid_queries_leave_archive_accessible(queue_server):
    for query in ("", "?day=", "?day=20110212", "?day=2011-02-12&day=2011-02-10", "?foo=1"):
        assert request(queue_server, f"/api/queue{query}")[0] == 400
    assert request(queue_server, "/api/queue?day=2011-02-11")[0] == 404
    queue_server.queue_workspace.scores.unlink()
    assert request(queue_server, "/api/queue/days")[0] == 503
    assert request(queue_server, "/api/queue?day=2011-02-12")[0] == 503
    assert request(queue_server, "/")[0] == 200


def test_saved_investigation_rechecks_current_source_without_editing_history(queue_server):
    queue_server.raw_dir.mkdir(parents=True)
    (queue_server.raw_dir / "device.csv").write_text(
        "id,date,user,pc,activity\ne,02/12/2011 09:00:00,acct01,PC-1,Connect\n"
    )
    file_source = queue_server.raw_dir / "file.csv"
    file_source.write_text("id,date,user,pc\nc,02/12/2011 09:04:00,acct01,PC-1\n")
    code, saved = request(
        queue_server,
        "/api/investigate",
        {
            "day": "2011-02-12",
            "rank": 1,
            "option_id": "connect_then_copy:first",
            "policy": "rule",
            "model": PAYLOAD["model"],
        },
    )
    assert code == 200
    assert saved["result"]["decision"]["status"] == "observed"
    payload = {"id": saved["run_id"]}
    endpoint = "/api/investigation/recheck"
    detail = request(queue_server, f"/api/investigation?id={saved['run_id']}")
    assert request(queue_server, endpoint, payload) == (
        200,
        {
            "status": "matched",
            "checks": {
                "score_snapshot": "matched",
                "anchor": "matched",
                "followup": "matched",
                "decision": "matched",
            },
        },
    )

    file_source.write_text("id,date,user,pc\nc,02/12/2011 09:04:00,acct01,PC-2\n")
    status, changed = request(queue_server, endpoint, payload)
    assert status == 200
    assert changed["status"] == "changed"
    assert changed["checks"]["followup"] == "changed"
    assert changed["checks"]["decision"] == "changed"
    assert changed["comparison"]["followup"]["events"]["left_scope"] == ["file:c"]
    assert changed["comparison"]["decision"]["current"]["status"] == "not_observed"

    file_source.unlink()
    status, unavailable = request(queue_server, endpoint, payload)
    assert status == 200
    assert unavailable["status"] == "unavailable"
    assert unavailable["checks"]["followup"] == "unavailable"
    assert unavailable["comparison"]["followup"]["current"]["total"] is None
    assert "events" not in unavailable["comparison"]["followup"]
    assert request(queue_server, f"/api/investigation?id={saved['run_id']}") == detail

    assert request(queue_server, endpoint, payload | {"account": "acct02"})[0] == 400
    assert request(queue_server, endpoint, {"id": "0" * 32})[0] == 404
    assert (
        request(queue_server, endpoint, payload, headers={"Origin": "https://external.test"})[0]
        == 403
    )
    with queue_server.replay_lock:
        assert request(queue_server, endpoint, payload)[0] == 409
