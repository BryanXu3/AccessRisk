import base64
import hashlib
import json
import time
from contextlib import closing
from http.client import HTTPConnection
from pathlib import Path
from socket import socket
from threading import Thread
from urllib.parse import parse_qs, urlsplit

import pytest

from accessrisk.access_stream_store import AccessStreamStore
from accessrisk.pilot_identity import IdentityUnavailable, LoginRejected, PilotIdentity
from accessrisk.pilot_v2 import FLOW, SESSION, PilotV2Server

ROOT = Path(__file__).resolve().parents[1]
TENANT = "temporal-lab"
CASE = f"/api/tenants/{TENANT}/cases/sqlite-late-revoke"


def fixture_identity(port=18862):
    issuer = "http://localhost:18081/realms/pilot"
    return PilotIdentity(
        {
            "origin": f"http://127.0.0.1:{port}",
            "issuer": issuer,
            "client_id": "workbench",
            "audience": "accessrisk",
            "operators": {
                "analyst-view": {"name": "Viewer", "tenants": {TENANT: "viewer"}},
                "analyst-edit": {"name": "Reviewer", "tenants": {TENANT: "reviewer"}},
            },
        },
        "confidential-fixture",
    )


class TokenFixture:
    def __init__(self, identity):
        self.identity = identity
        self.active = True
        self.outage = False
        self.override = {}
        self.exchange = None

    def request(self, endpoint, fields):
        if self.outage:
            raise IdentityUnavailable
        if endpoint == "token":
            self.exchange = fields
            return {"token_type": "Bearer", "access_token": fields["code"]}
        assert endpoint == "token/introspect"
        return {
            "iss": self.identity.issuer,
            "azp": self.identity.client_id,
            "aud": ["account", "accessrisk"],
            "exp": int(time.time()) + 100,
            "sub": fields["token"],
            "active": self.active,
        } | self.override


def authenticate(identity, role="edit"):
    flow, url = identity.begin(None)
    options = parse_qs(urlsplit(url).query)
    return identity.finish(flow, options["state"][0], f"analyst-{role}", identity.issuer, None)[0]


def test_pkce_and_one_time_state(monkeypatch):
    identity = fixture_identity()
    token = TokenFixture(identity)
    monkeypatch.setattr(identity, "_request", token.request)
    flow, url = identity.begin(None)
    options = parse_qs(urlsplit(url).query)
    state = options["state"][0]
    assert options["code_challenge_method"] == ["S256"]
    key, duration = identity.finish(flow, state, "analyst-edit", identity.issuer, None)
    verifier = token.exchange["code_verifier"].encode()
    assert options["code_challenge"] == [
        base64.urlsafe_b64encode(hashlib.sha256(verifier).digest()).decode().rstrip("=")
    ]
    assert 1 <= duration <= 100
    assert identity.resolve(key).subject == "analyst-edit"
    with pytest.raises(LoginRejected):
        identity.finish(flow, state, "analyst-edit", identity.issuer, None)
    flow, url = identity.begin(None)
    with pytest.raises(LoginRejected):
        identity.finish(flow, state, "analyst-edit", identity.issuer, None)
    with pytest.raises(LoginRejected):
        identity.finish(
            flow, parse_qs(urlsplit(url).query)["state"][0], "analyst-edit", identity.issuer, None
        )


@pytest.mark.parametrize(
    "claims",
    [
        {"aud": "other-client"},
        {"iss": "https://different.example/realms/pilot"},
        {"azp": "other-client"},
        {"exp": 1},
        {"sub": "unassigned-user"},
        {"active": False},
    ],
)
def test_denies_invalid_identity_claims(monkeypatch, claims):
    identity = fixture_identity()
    token = TokenFixture(identity)
    token.override = claims
    monkeypatch.setattr(identity, "_request", token.request)
    with pytest.raises(LoginRejected):
        authenticate(identity)


def req(server, path, *, cookie=None, payload=None, origin=None, extra=()):
    headers = dict(extra)
    if cookie:
        headers["Cookie"] = cookie
    if origin:
        headers["Origin"] = origin
    if payload is not None:
        headers["Content-Type"] = "application/json"
    with closing(HTTPConnection("127.0.0.1", server.server_port, timeout=3)) as client:
        client.request("GET" if payload is None else "POST", path, payload, headers)
        with client.getresponse() as result:
            body = result.read()
            if result.getheader("Content-Type").startswith("application/json"):
                body = json.loads(body)
            return result.status, body, dict(result.getheaders())


def test_http_enforces_origin_tenant_roles_and_writes_actor(tmp_path, monkeypatch):
    with socket() as reserved:
        reserved.bind(("127.0.0.1", 0))
        identity = fixture_identity(reserved.getsockname()[1])
    token = TokenFixture(identity)
    monkeypatch.setattr(identity, "_request", token.request)
    store = AccessStreamStore(tmp_path / "state.sqlite3")
    proof = json.loads((ROOT / "results/access-stream-v1/native.json").read_text())
    for batch in proof["batches"]:
        store.append(batch)

    with PilotV2Server(identity, store, ROOT / "web") as server:
        thread = Thread(target=server.serve_forever, kwargs={"poll_interval": 0.01})
        thread.start()
        try:
            viewer = f"{SESSION}={authenticate(identity, 'view')}"
            reviewer = f"{SESSION}={authenticate(identity)}"
            origin = identity.origin
            data = json.dumps(
                {"revision": 2, "review_version": 0, "state": "reviewed", "note": "Verified."}
            )
            assert req(server, CASE)[0] == 401
            assert req(server, CASE, cookie=viewer)[0] == 200
            assert req(server, "/api/tenants/unassigned/status", cookie=reviewer)[0] == 404
            assert req(server, CASE + "/export", cookie=viewer)[0] == 403
            assert (
                req(server, CASE + "/review", cookie=viewer, payload=data, origin=origin)[0] == 403
            )
            assert req(server, CASE + "/review", cookie=reviewer, payload=data)[0] == 403
            assert (
                req(
                    server,
                    CASE + "/review",
                    cookie=reviewer,
                    payload=data,
                    origin="https://other.example",
                )[0]
                == 403
            )
            assert (
                req(
                    server,
                    CASE + "/export",
                    cookie=reviewer,
                    extra=[("Sec-Fetch-Site", "cross-site")],
                )[0]
                == 403
            )
            status, reviewed, _ = req(
                server, CASE + "/review", cookie=reviewer, payload=data, origin=origin
            )
            assert status == 200
            assert reviewed["reviews"][0]["actor"] == "analyst-edit"
            assert (
                req(server, CASE + "/review", cookie=reviewer, payload=data, origin=origin)[0]
                == 409
            )
            status, exported, headers = req(server, CASE + "/export", cookie=reviewer)
            assert status == 200
            assert exported["case"] == reviewed
            assert exported["format"] == "accessrisk-case/v2"
            assert headers["Content-Disposition"].startswith("attachment;")
            token.outage = True
            assert req(server, CASE, cookie=reviewer)[0] == 503
            token.outage = False
            token.active = False
            assert req(server, CASE, cookie=reviewer)[0] == 401
            token.active = True
            assert req(server, CASE, cookie=reviewer)[0] == 401
            assert req(server, "/auth/logout", cookie=viewer, payload="{}", origin=origin)[0] == 200
            assert req(server, CASE, cookie=viewer)[0] == 401
            assert req(server, "/api/iam-audit", cookie=reviewer)[0] == 404
            status, _, headers = req(server, "/auth/login")
            assert status == 303 and f"{FLOW}=" in headers["Set-Cookie"]
            assert "HttpOnly" in headers["Set-Cookie"]
            assert "SameSite=Lax" in headers["Set-Cookie"]
            assert (
                req(server, "/auth/callback?code=crafted&state=bad")[2]["Location"]
                == "/?login=failed"
            )
        finally:
            server.shutdown()
            thread.join(timeout=3)
