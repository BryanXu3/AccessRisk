import json
from dataclasses import replace
from unittest.mock import Mock

import pytest

from accessrisk import keycloak_audit
from accessrisk import temporal_iam_sync as native
from accessrisk.access_stream_store import AccessStreamStore, StreamConflict, StreamUnavailable
from accessrisk.keycloak_audit import KeycloakAuditError

REALM = "ac08d904-fc75-4c1a-8fbb-040dacebf8f4"
USER = "d2c10848-c0cb-4c8a-bc41-0b05eb0a722e"
GROUP = "8edd0d13-c5c5-4fd8-86c7-010584194094"
ROLE = "65a3d7cb-9c5e-457b-9d40-f78020010dce"
ROLE2 = "aca1530d-f5b5-4e3f-8a29-8bc455849bd8"
START = 1_800_000_000_000
CLOCK = START + 10_000


def config(**options):
    return replace(
        native.KeycloakConfig(
            "http://127.0.0.1:9080",
            "realm",
            REALM,
            "tenant",
            "worker",
            START,
            20_000,
            window_ms=100,
        ),
        **options,
    )


def member(**fields):
    return {
        "id": "native-membership",
        "realmId": REALM,
        "time": START,
        "resourceType": "GROUP_MEMBERSHIP",
        "resourcePath": f"users/{USER}/groups/{GROUP}",
        "operationType": "CREATE",
        **fields,
    }


def assigned(**fields):
    return {
        **member(),
        "id": "native-assigned",
        "resourceType": "REALM_ROLE_MAPPING",
        "resourcePath": f"groups/{GROUP}/role-mappings/realm",
        "representation": json.dumps([{"id": ROLE}, {"id": ROLE2, "clientRole": False}]),
        **fields,
    }


def test_native_edges_keep_endpoints_and_ids_across_retry():
    membership = member(operationType="DELETE")
    roles = assigned()
    failed = member(id="failed", resourcePath=None, error="forbidden")
    cfg = config()
    projected = native.project_edges(cfg, [membership, roles, failed], CLOCK)
    assert len(projected) == 3
    assert {
        (edge["source"], edge["src"], edge["dst"], edge["operation"]) for edge in projected
    } == {
        ("membership", f"user:{USER}", f"group:{GROUP}", "remove"),
        ("assigned", f"group:{GROUP}", f"role:{ROLE}", "add"),
        ("assigned", f"group:{GROUP}", f"role:{ROLE2}", "add"),
    }
    permuted = assigned(representation=json.dumps([{"id": ROLE2}, {"id": ROLE}]))
    assert native.project_edges(cfg, [permuted, membership], CLOCK) == projected
    assert {
        edge["id"] for edge in native.project_edges(config(tenant="other"), [membership], CLOCK)
    }.isdisjoint(edge["id"] for edge in projected)


@pytest.mark.parametrize(
    "row",
    [
        member(realmId="wrong"),
        member(operationType="UPDATE"),
        member(resourcePath="groups/unsupported/member"),
        assigned(resourcePath=f"users/{USER}/role-mappings/realm"),
        assigned(representation=None),
        assigned(representation="[]"),
        assigned(representation=json.dumps([{"id": ROLE}, {"id": ROLE}])),
        assigned(representation=json.dumps([{"id": ROLE, "clientRole": True}])),
    ],
)
def test_unsupported_native_record_cannot_emit_coverage(row, tmp_path, monkeypatch):
    monkeypatch.setattr(native, "now_ms", lambda: CLOCK)
    client = Mock()
    client.read.return_value = [row]
    store = AccessStreamStore(tmp_path / "stream.sqlite3")
    sync = native.TemporalIamSync(store, config(), client)

    with pytest.raises(KeycloakAuditError):
        sync.poll(cutoff_ms=START + 20)
    state = sync.snapshot()
    assert state["through_ms"] == START - 1
    assert state["failed_from_ms"] == START
    assert state["failed_until_ms"] == START + 20
    assert state["failure_count"] == 1
    with store._connection() as connection:
        assert not store._initialized(connection)


def test_native_source_restarts_at_uncommitted_window(tmp_path, monkeypatch):
    clock = Mock(return_value=CLOCK)
    monkeypatch.setattr(native, "now_ms", clock)
    client = Mock()
    client.read.side_effect = [
        KeycloakAuditError("Keycloak source transport failed"),
        [member()],
        [],
    ]
    path = tmp_path / "stream.sqlite3"
    store = AccessStreamStore(path)
    sync = native.TemporalIamSync(store, config(), client)

    with pytest.raises(KeycloakAuditError, match="transport"):
        sync.poll()
    assert sync.snapshot()["through_ms"] == START - 1
    assert sync.snapshot()["failure_count"] == 1

    sync = native.TemporalIamSync(AccessStreamStore(path), config(), client)
    receipt = sync.poll()
    assert receipt["from_ms"] == START
    assert receipt["through_ms"] == START + 99
    assert receipt["new_records"] == 3
    assert sync.snapshot()["failure"] is None
    assert sync.snapshot()["failure_count"] == 1
    assert sync.poll(cutoff_ms=START + 99) is None
    clock.return_value += 1
    assert sync.poll(cutoff_ms=START + 100)["new_records"] == 2
    assert [call.args for call in client.read.call_args_list] == [
        (START, START + 99),
        (START, START + 99),
        (START + 100, START + 100),
    ]
    with pytest.raises(StreamConflict, match="binding"):
        native.TemporalIamSync(store, config(start_ms=START + 1), client)


def test_failure_after_source_checkpoint_update_rolls_back_both_ledgers(tmp_path, monkeypatch):
    monkeypatch.setattr(native, "now_ms", lambda: CLOCK)
    client = Mock()
    client.read.return_value = [member()]
    store = AccessStreamStore(tmp_path / "stream.sqlite3")
    sync = native.TemporalIamSync(store, config(), client)
    append = store.append

    def simulate_commit_failure(batch, *, transaction_hook):
        def interrupted(connection):
            transaction_hook(connection)
            raise StreamUnavailable("Test write interruption")

        return append(batch, transaction_hook=interrupted)

    monkeypatch.setattr(store, "append", simulate_commit_failure)
    with pytest.raises(StreamUnavailable):
        sync.poll(cutoff_ms=START + 20)
    assert sync.snapshot()["through_ms"] == START - 1
    assert sync.snapshot()["failure"] == "Canonical stream admission failed"
    with store._connection() as connection:
        assert not store._initialized(connection)

    monkeypatch.setattr(store, "append", append)
    assert sync.poll(cutoff_ms=START + 20)["new_records"] == 3
    assert sync.snapshot()["through_ms"] == START + 20


def test_retention_prevents_claiming_a_truncated_window(tmp_path, monkeypatch):
    monkeypatch.setattr(native, "now_ms", lambda: CLOCK)
    client = Mock()
    sync = native.TemporalIamSync(
        AccessStreamStore(tmp_path / "stream.sqlite3"), config(retention_ms=10_000), client
    )
    with pytest.raises(KeycloakAuditError, match="retention"):
        sync.poll()
    assert sync.snapshot()["through_ms"] == START - 1
    client.read.assert_not_called()


def test_token_expires_and_a_401_retries_once_without_logging_secrets(monkeypatch):
    cfg = config()
    client = native.AuditClient(cfg, "test-secret")
    token_response = [
        {"access_token": "token-one", "expires_in": 60},
        {"access_token": "token-two", "expires_in": 60},
        {"access_token": "token-three", "expires_in": 60},
    ]
    audit_config = {"adminEventsEnabled": True, "adminEventsDetailsEnabled": True}

    def response(path, **_):
        return token_response.pop(0) if path.endswith("/token") else audit_config

    monkeypatch.setattr(client, "_request", response)
    clock = Mock(return_value=1.0)
    monkeypatch.setattr(native.time, "monotonic", clock)
    audit_fetch = Mock(
        side_effect=[KeycloakAuditError("Keycloak audit request returned HTTP 401"), []]
    )
    monkeypatch.setattr(native, "fetch_admin_events", audit_fetch)
    assert client.token() == client.token() == "token-one"
    assert client.read(START, START + 1) == []
    assert [call.args[2] for call in audit_fetch.call_args_list] == ["token-one", "token-two"]
    assert audit_fetch.call_args.kwargs["strict_time_boundary"]
    assert audit_fetch.call_args.kwargs["resource_types"] == native.RESOURCE_TYPES
    clock.return_value += 46
    assert client.token() == "token-three"


def test_native_pagination_refuses_ambiguity_at_a_timestamp_tie(monkeypatch):
    first = member()
    second = assigned()
    query = Mock(side_effect=[[first], [first, second]])
    monkeypatch.setattr(keycloak_audit, "_fetch_page", query)
    with pytest.raises(KeycloakAuditError, match="tie crosses"):
        keycloak_audit.fetch_admin_events(
            config().base_url,
            config().realm,
            "test-token",
            START,
            START + 1,
            page_size=1,
            resource_types=native.RESOURCE_TYPES,
            strict_time_boundary=True,
        )
    assert query.call_count == 2
