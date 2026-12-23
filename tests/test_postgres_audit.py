import csv
import io
import json
import sqlite3

import pytest

from accessrisk.postgres_audit import ASSET, DENIED_MESSAGE, ROLE, ingest, reconcile

START = 1760000000000
REQUEST = "0" * 32
SUBJECT = "user:d065d8f7-6aa4-4787-8099-0dd488d354f4"
SECRET = "synthetic-secret-shaped-data"


def log_record(
    *,
    kind="audit",
    line=1,
    session="68e77800.72",
    relation=ASSET,
    request=REQUEST,
):
    fields = [""] * 26
    fields[0] = "2025-10-09 08:53:20.100 UTC"
    fields[1:4] = [ROLE, "postgres", "114"]
    fields[4:7] = ["clienthost", session, str(line)]
    fields[11:14] = (
        ["ERROR", "42501", DENIED_MESSAGE]
        if kind == "denied"
        else [
            "LOG",
            "00000",
            f'AUDIT: SESSION,1,1,READ,SELECT,TABLE,{relation},"{SECRET}",<not logged>',
        ]
    )
    fields[15] = f"{SECRET}\ncontinued"
    fields[22:24] = [f"accessrisk:{request}", "client backend"]
    output = io.StringIO()
    csv.writer(output).writerow(fields)
    return output.getvalue().encode()


def json_log_record():
    return (
        json.dumps(
            {
                "timestamp": "2025-10-09 08:53:20.100 UTC",
                "user": ROLE,
                "dbname": "postgres",
                "pid": 114,
                "session_id": "68e77800.72",
                "line_num": 1,
                "backend_type": "client backend",
                "application_name": f"accessrisk:{REQUEST}",
                "error_severity": "LOG",
                "state_code": "00000",
                "message": f"AUDIT: SESSION,1,1,READ,SELECT,TABLE,{ASSET},<not logged>,<not logged>",
                "statement": SECRET,
                "context": SECRET,
                "remote_host": "clienthost",
            }
        )
        + "\n"
    ).encode()


def case(code="00000"):
    identity = {"request_id": REQUEST, "asset": ASSET, "db_role": ROLE}
    return {
        "id": "test",
        "subject": SUBJECT,
        "request_id": REQUEST,
        "started_ms": START,
        "receipt": {
            **identity,
            "subject": SUBJECT,
            "session": "68e77800.72",
            "pid": 114,
            "sqlstate": code,
            "finished_ms": START + 101,
        },
        "privilege": {**identity, "observed_ms": START + 50, "allowed": code == "00000"},
    }


def test_partial_csv_replay_and_redaction(tmp_path):
    log = tmp_path / "first.csv"
    database = tmp_path / "intake.sqlite"
    data = log_record()
    split = data.index(b"continued")
    log.write_bytes(data[:split])
    assert ingest(database, [log]) == {"added": 0, "total": 0, "checkpoints": {"first.csv": 0}}
    log.write_bytes(data)
    assert ingest(database, [log])["added"] == 1
    assert ingest(database, [log])["added"] == 0
    rotated_copy = tmp_path / "copy.csv"
    rotated_copy.write_bytes(data)
    assert ingest(database, [rotated_copy])["added"] == 0
    assert SECRET.encode() not in database.read_bytes()
    assert "clienthost" not in str(reconcile(database, case()))
    assert reconcile(database, case())["db_outcome"] == "read"


def test_scoped_db_denial_requires_correlated_receipt(tmp_path):
    log = tmp_path / "first.csv"
    database = tmp_path / "intake.sqlite"
    log.write_bytes(log_record(relation="elsewhere") + log_record(kind="denied", line=2))
    assert ingest(database, [log])["added"] == 1
    evidence = case("42501")
    actual = reconcile(database, evidence)
    assert actual["db_outcome"] == "denied"
    assert actual["db_permission"] == "denied"
    evidence["receipt"]["pid"] = 115
    assert reconcile(database, evidence)["db_outcome"] == "unknown"
    evidence["receipt"] = None
    assert reconcile(database, evidence)["receipt_ref"] is None
    assert reconcile(database, evidence)["db_permission"] == "denied"


def test_ambiguous_native_matches_do_not_infer_outcome(tmp_path):
    log = tmp_path / "first.csv"
    database = tmp_path / "intake.sqlite"
    log.write_bytes(log_record() + log_record(line=2))
    assert ingest(database, [log])["added"] == 2
    assert reconcile(database, case())["db_outcome"] == "unknown"
    with sqlite3.connect(database) as connection:
        assert connection.execute("select count(*) from postgres_event").fetchone() == (2,)


def test_probe_for_wrong_request_is_unusable(tmp_path):
    database = tmp_path / "intake.sqlite"
    ingest(database, [])
    evidence = case()
    evidence["privilege"]["request_id"] = "1" * 32
    actual = reconcile(database, evidence)
    assert actual["db_outcome"] == actual["db_permission"] == "unknown"
    assert actual["audit_ref"] is None
    assert actual["privilege_ref"] is None


def test_json_partial_record_then_cross_format_replay(tmp_path):
    native_json = tmp_path / "native.json"
    native_csv = tmp_path / "native.csv"
    database = tmp_path / "intake.sqlite"
    data = json_log_record()
    native_json.write_bytes(data[:-1])
    assert ingest(database, [native_json])["checkpoints"] == {"native.json": 0}
    native_json.write_bytes(data)
    assert ingest(database, [native_json])["added"] == 1
    native_csv.write_bytes(log_record())
    assert ingest(database, [native_csv])["added"] == 0
    assert reconcile(database, case())["db_outcome"] == "read"
    assert SECRET.encode() not in database.read_bytes()


def test_conflicting_native_identity_rolls_back_events_and_checkpoint(tmp_path):
    first = tmp_path / "first.csv"
    conflict = tmp_path / "second.csv"
    database = tmp_path / "intake.sqlite"
    first.write_bytes(log_record())
    assert ingest(database, [first])["added"] == 1
    conflict.write_bytes(log_record(line=2) + log_record(kind="denied"))
    with pytest.raises(ValueError, match="conflicting PostgreSQL event identity"):
        ingest(database, [conflict])
    with sqlite3.connect(database) as connection:
        assert connection.execute("select count(*) from postgres_event").fetchone() == (1,)
        assert connection.execute("select filename from postgres_cursor").fetchall() == [
            ("first.csv",)
        ]
