import json
from http.server import BaseHTTPRequestHandler, HTTPServer
from threading import Thread
from urllib.parse import parse_qs, urlsplit

import pytest

from accessrisk import keycloak_audit
from accessrisk.keycloak_audit import (
    KeycloakAuditError,
    fetch_admin_events,
    project_admin_event,
)

TARGET = "28d5db85-3d10-462f-8058-47ce6336b6ed"
TOKEN = "test-bearer"
WINDOW_START = 1_800_000_000_000
WINDOW_END = WINDOW_START + 2


def _event(**fields):
    return {
        "id": "event-1",
        "realmId": "realm-id",
        "time": WINDOW_START,
        "resourceType": "REALM_ROLE_MAPPING",
        "resourcePath": f"users/{TARGET}/role-mappings/realm",
        "authDetails": {"realmId": "auth-realm-id", "userId": "operator-id"},
        "operationType": "CREATE",
        "representation": '[{"id":"role-1","name":"Operator"},{"id":"role-2","name":"Admin"}]',
        **fields,
    }


@pytest.fixture
def api():
    requests = []
    responses = []

    class Handler(BaseHTTPRequestHandler):
        def log_message(self, _format, *_args):
            pass

        def do_GET(self):
            request = urlsplit(self.path)
            requests.append((request.path, parse_qs(request.query), self.headers["Authorization"]))
            if len(requests) > len(responses):
                self.send_error(500)
                return
            status, body, headers = responses[len(requests) - 1]
            self.send_response(status)
            for name, value in headers.items():
                self.send_header(name, value)
            self.end_headers()
            self.wfile.write(json.dumps(body).encode("ascii"))

    with HTTPServer(("127.0.0.1", 0), Handler) as server:
        thread = Thread(target=server.serve_forever, kwargs={"poll_interval": 0.01})
        thread.start()
        try:
            yield f"http://127.0.0.1:{server.server_port}", requests, responses
        finally:
            server.shutdown()
            thread.join()


def _fetch(url, **kwargs):
    return fetch_admin_events(url, "lab-realm", TOKEN, WINDOW_START, WINDOW_END, **kwargs)


def test_fetch_reads_closed_range_and_uses_overlapping_boundary(api):
    url, requests, responses = api
    first = _event()
    second = _event(id="event-2", time=WINDOW_END, error="forbidden")
    responses.extend([(200, [first], {}), (200, [first, second], {}), (200, [second], {})])

    assert _fetch(f"{url}/auth/", page_size=1, timeout=1) == [first, second]
    assert requests == [
        (
            "/auth/admin/realms/lab-realm/admin-events",
            {
                "dateFrom": [str(WINDOW_START)],
                "dateTo": [str(WINDOW_END)],
                "resourceTypes": ["REALM_ROLE_MAPPING"],
                "direction": ["asc"],
                "first": [str(offset)],
                "max": [str(limit)],
            },
            f"Bearer {TOKEN}",
        )
        for offset, limit in [(0, 1), (0, 2), (1, 2)]
    ]


def test_fetch_does_not_follow_redirects(api):
    url, requests, responses = api
    responses.append((302, {"secret": TOKEN}, {"Location": f"{url}/capture"}))
    with pytest.raises(KeycloakAuditError, match="HTTP 302") as error:
        _fetch(url)
    assert TOKEN not in str(error.value)
    assert len(requests) == 1


@pytest.mark.parametrize(
    ("pages", "message"),
    [
        ([[_event(), _event()]], "Duplicate"),
        ([[_event(id=None)]], "native ID"),
        ([[_event(time=WINDOW_END + 1)]], "outside window"),
        ([[_event(resourceType="CLIENT_ROLE_MAPPING")]], "outside resource scope"),
        ([[_event(time=WINDOW_END), _event(id="event-2")]], "out of order"),
        ([[_event(), _event(id="event-2")], [_event(id="event-3")]], "boundary changed"),
        ([[_event(), _event(id="event-2")], []], "boundary changed"),
        ([["invalid"]], "Invalid Keycloak audit page"),
        ([[_event(), _event(id="event-2"), _event(id="event-3")]], "Invalid Keycloak audit page"),
    ],
)
def test_fetch_fails_closed_on_invalid_rows_and_drift(api, pages, message):
    url, _requests, responses = api
    responses.extend((200, page, {}) for page in pages)
    with pytest.raises(KeycloakAuditError, match=message):
        _fetch(url, page_size=2)


def test_fetch_fails_closed_at_page_limit(api, monkeypatch):
    url, _requests, responses = api
    monkeypatch.setattr(keycloak_audit, "_MAX_PAGES", 2)
    first, second = _event(), _event(id="event-2")
    responses.extend([(200, [first], {}), (200, [first, second], {})])
    with pytest.raises(KeycloakAuditError, match="page limit"):
        _fetch(url, page_size=1)


@pytest.mark.parametrize(
    "url",
    [
        "ftp://127.0.0.1",
        "http://127.0.0.1.evil.test",
        "https://127.0.0.1@evil.test",
        "http://user@127.0.0.1",
        "http://127.0.0.1?query",
        "http://127.0.0.1/../outside",
    ],
)
def test_fetch_validates_loopback_endpoint(url):
    with pytest.raises(KeycloakAuditError, match="loopback"):
        _fetch(url)


def test_projection_keeps_actor_target_and_role_ids_distinct():
    status, events = project_admin_event(_event(), "realm-id")

    assert status == "mapped"
    assert len(events) == 2
    assert events[0] == {
        "uid": events[0]["uid"],
        "native_id": "event-1",
        "actor": "operator-id",
        "subject": TARGET,
        "object": "role-1",
        "role_name": "Operator",
        "time_ms": WINDOW_START,
        "operation": "grant",
    }
    assert events[1]["object"] == "role-2"
    assert len({row["uid"] for row in events}) == 2
    assert all(uid.isascii() and len(uid) <= 96 for uid in (row["uid"] for row in events))
    representation = json.dumps(
        [
            {"id": "role-2", "name": "Admin"},
            {"id": "role-1", "name": "New operator"},
        ]
    )
    status, changes = project_admin_event(
        _event(operationType="DELETE", representation=representation), "realm-id"
    )
    assert status == "mapped"
    assert [row["uid"] for row in changes] == [events[1]["uid"], events[0]["uid"]]
    assert {row["operation"] for row in changes} == {"revoke"}
    _, other = project_admin_event(_event(id="other-event"), "realm-id")
    assert other[0]["uid"] != events[0]["uid"]


def test_failed_event_does_not_emit_changes():
    assert project_admin_event(_event(error="denied"), "realm-id") == ("failed", [])


@pytest.mark.parametrize(
    "fields",
    [
        {"realmId": "other"},
        {"resourceType": "CLIENT_ROLE_MAPPING"},
        {"resourcePath": f"groups/{TARGET}/role-mappings/realm"},
        {"resourcePath": "users/not-a-uuid/role-mappings/realm"},
        {"operationType": "UPDATE"},
        {"id": None},
        {"authDetails": {"clientId": "service-account"}},
        {"representation": None},
        {"representation": "["},
        {"representation": []},
        {"representation": "[]"},
        {"representation": '[{"id":"A","name":"A"},{"id":"A","name":"A"}]'},
        {"representation": '[{"id":"A","name":"A"},{"id":"B"}]'},
        {"representation": '[{"id":"A","name":"A","clientRole":true}]'},
    ],
)
def test_projection_rejects_unsupported_or_partial_records(fields):
    assert project_admin_event(_event(**fields), "realm-id") == ("unmapped", [])
