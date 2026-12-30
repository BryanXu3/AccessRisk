import json
import re
import shutil
import socket
from contextlib import ExitStack
from http.client import HTTPConnection
from os import utime
from pathlib import Path
from threading import Event, Thread

import pytest

from accessrisk import replay_server

PAYLOAD = {"fixture_id": "frozen-case", "policy": "rule", "model": "qwen3.8:27b"}


def _replay_root(tmp_path):
    case_dir = tmp_path / "results/triage-v5"
    case_dir.mkdir(parents=True)
    (case_dir / "cases.json").write_text(
        json.dumps([{"id": "frozen-case", "day": "2011-03-16", "account": "SIM-ACCOUNT"}])
    )
    (tmp_path / "web").mkdir()
    (tmp_path / "web/index.html").write_text("<main>Replay page</main>")
    return tmp_path


@pytest.fixture
def server(tmp_path):
    with replay_server.ReplayServer(0, root=_replay_root(tmp_path)) as httpd:
        thread = Thread(target=httpd.serve_forever, kwargs={"poll_interval": 0.01})
        thread.start()
        try:
            yield httpd
        finally:
            httpd.shutdown()
            thread.join()


def test_governance_shell_assets_can_queue_before_first_accept(tmp_path):
    replay_root = _replay_root(tmp_path)
    web = Path(__file__).resolve().parents[1] / "web"
    shell = (web / "governance.html").read_text()
    paths = re.findall(r'(?:href|src)="([^"/:]+\.(?:css|js|svg))"', shell)
    assert "governance.js" in paths and "governance.css" in paths
    assert "access-risk.svg" in paths
    for name in paths:
        shutil.copyfile(web / name, replay_root / "web" / name)
    with replay_server.ReplayServer(0, root=replay_root) as httpd, ExitStack() as stack:
        assert httpd.request_queue_size >= len(paths)
        clients = []
        # Delay accept until the whole first burst is pending, independently of CPU load.
        for name in paths:
            client = HTTPConnection("127.0.0.1", httpd.server_port, timeout=5)
            stack.callback(client.close)
            client.request("GET", "/" + name)
            clients.append(client)
        thread = Thread(target=httpd.serve_forever, kwargs={"poll_interval": 0.01})
        thread.start()
        try:
            for name, client in zip(paths, clients, strict=True):
                with client.getresponse() as response:
                    assert response.status == 200
                    if name == "access-risk.svg":
                        assert response.headers.get_content_type() == "image/svg+xml"
                    assert response.read() == (web / name).read_bytes()
        finally:
            httpd.shutdown()
            thread.join()


def request(server, path, payload=None, *, headers=None, raw_body=None):
    connection = HTTPConnection("127.0.0.1", server.server_port, timeout=5)
    try:
        if payload is None and raw_body is None:
            connection.request("GET", path, headers=headers or {})
        else:
            body = json.dumps(payload) if raw_body is None else raw_body
            connection.request(
                "POST", path, body, {"Content-Type": "application/json", **(headers or {})}
            )
        with connection.getresponse() as response:
            content = response.read()
            if response.getheader("Content-Type").startswith("application/json"):
                content = json.loads(content)
            return response.status, content
    finally:
        connection.close()


def test_bounds_endpoint_only_recomputes_predefined_local_evidence(server):
    path = "/api/bounds"
    case = {"id": "native", "uncertainty_ms": 150}
    assert request(server, path, case)[0] == 503
    root = server.project_root
    project = replay_server.PROJECT_ROOT
    shutil.copyfile(project / "RELEASE.json", root / "RELEASE.json")
    shutil.copytree(project / "results/pilot-v3", root / "results/pilot-v3")
    for invalid in (-1, 1001, True, "10", None, 12.5):
        assert request(server, path, case | {"uncertainty_ms": invalid})[0] == 400
    for bad in ({"id": "no-such-case"}, {"id": []}, {"path": "other"}):
        assert request(server, path, case | bad)[0] == 400
    assert request(server, path, case, headers={"Origin": "https://other.test"})[0] == 403
    ok, result = request(server, path, case)
    assert ok == 200 and result["band_ms"] == 150
    assert result["early"]["bounds"] == "alignment_unknown"
    assert result["late"]["bounds"] == "permission_drift"
    assert request(server, path, case | {"uncertainty_ms": 507})[1]["late"]["bounds"] == (
        "alignment_unknown"
    )
    for limit in (0, 1000):
        assert request(server, path, case | {"uncertainty_ms": limit})[0] == 200
    with server.bounds_slots, server.bounds_slots:
        assert request(server, path, case)[0] == 429
    (root / "results/pilot-v3/iam-native.json").write_text("{}")
    status, body = request(server, path, case)
    assert status == 503 and str(root) not in body["error"]


def test_local_page_status_and_request_boundaries(server):
    assert server.server_address[0] == "127.0.0.1"
    for path in ("/", "/index.html"):
        assert request(server, path) == (200, b"<main>Replay page</main>")
    status, payload = request(server, "/api/status")
    assert status == 200
    assert payload == {"mode": "live", "models": ["qwen3.8:27b"]}
    for path in ("/data/raw/device.csv", "/results/triage-v5/cases.json", "/web/index.html"):
        assert request(server, path)[0] == 404
    assert request(server, "/api/status", headers={"Host": "external.test"})[0] == 403
    assert (
        request(server, "/api/replay", PAYLOAD, headers={"Origin": "https://external.test"})[0]
        == 403
    )


def test_validated_requests_dispatch_to_existing_investigator(server, monkeypatch):
    calls = []

    def investigate(fixture, store, policy, model):
        assert fixture["id"] == "frozen-case"
        assert (store.day, store.account) == ("2011-03-16", "SIM-ACCOUNT")
        calls.append((policy, model.model if model else None))
        return {"stop_reason": "selection_error" if model else "determinate"}

    monkeypatch.setattr(replay_server, "investigate_anchor", investigate)
    for payload in (
        {"fixture_id": "frozen-case", "model": "qwen3.8:27b"},
        {**PAYLOAD, "fixture_id": "../../data/raw"},
        {**PAYLOAD, "policy": "arbitrary"},
        {**PAYLOAD, "model": "external:latest"},
        {**PAYLOAD, "policy": "agent", "model": "gpt-oss:20b"},
        {**PAYLOAD, "policy": "agent", "model": "qwen3.5:27b"},
        {**PAYLOAD, "raw_dir": "/tmp"},
    ):
        status, body = request(server, "/api/replay", payload)
        assert status == 400
        assert body["error"]
    assert request(server, "/api/replay", PAYLOAD, headers={"Content-Type": "text/plain"})[0] == 400
    for body in ('{"fixture_id":"one","fixture_id":"two"}', " " * 4097):
        assert request(server, "/api/replay", raw_body=body)[0] == 400
    assert calls == []

    authority = f"localhost:{server.server_port}"
    for policy in ("broad", "rule", "agent"):
        expected_stop = "selection_error" if policy == "agent" else "determinate"
        assert request(
            server,
            "/api/replay",
            {**PAYLOAD, "policy": policy},
            headers={"Host": authority, "Origin": f"http://{authority}"},
        ) == (200, {"result": {"stop_reason": expected_stop}})
    assert calls == [("broad", None), ("rule", None), ("agent", "qwen3.8:27b")]


def test_iam_audit_is_scoped_and_defaults_to_unavailable(server):
    assert request(server, "/api/iam-audit") == (200, {"available": False})
    assert not server.audit.path.exists()
    assert request(server, "/api/iam-audit?source=other")[0] == 404
    assert request(server, "/api/iam-audit", headers={"Host": "foreign.test"})[0] == 403
    payload = {"grant_uid": "kc:" + "a" * 64, "strategy": "rule"}
    path = "/api/iam-audit/investigate"
    assert request(server, path, payload)[0] == 404
    assert request(server, path, {**payload, "grant_uid": "other"})[0] == 400
    assert request(server, path, {**payload, "strategy": "external"})[0] == 400
    assert request(server, path, payload, headers={"Origin": "https://foreign.test"})[0] == 403


def test_temporal_evidence_route_does_not_accept_user_paths(server):
    endpoint = "/api/access-evidence"
    assert request(server, endpoint) == (200, {"available": False})
    assert request(server, endpoint + "?input=other-file")[0] == 404
    assert request(server, endpoint, headers={"Host": "outside.test"})[0] == 403
    assert request(server, endpoint, {"content": "ignored"})[0] == 404


def test_access_stream_api_binds_tenant_and_review_versions(server):
    tenant = server.access_stream_tenant
    endpoint = "/api/access-stream"
    assert request(server, endpoint)[1]["available"] is False
    assert request(server, endpoint + "?tenant=other")[0] == 400
    event = {
        "id": "access-01",
        "tenant": tenant,
        "subject": "user:analyst",
        "asset": "asset:finance",
        "event_ms": 20,
        "seen_ms": 20,
        "outcome": "read",
        "sensitive": True,
    }
    batch = {
        "batch_id": "v1",
        "tenant": tenant,
        "known_ms": 20,
        "edges": [],
        "coverage": [],
        "accesses": [event],
    }
    server.access_stream.append(batch)
    foreign = {
        **batch,
        "tenant": "foreign",
        "accesses": [{**event, "tenant": "foreign", "id": "other-01"}],
    }
    server.access_stream.append(foreign)
    status, queue = request(server, endpoint + "?offset=0")
    assert status == 200 and [case["id"] for case in queue["cases"]] == ["access-01"]
    assert request(server, endpoint + "/case?id=other-01")[0] == 404
    assert request(server, endpoint + "/case?id=access-01")[1]["revision"] == 1
    payload = {
        "id": "access-01",
        "revision": 1,
        "review_version": 0,
        "state": "reviewed",
        "note": "Check evidence.",
    }
    review = endpoint + "/review"
    assert request(server, review, payload)[0] == 422
    payload["state"] = "follow_up"
    assert request(server, review, payload, headers={"Origin": "https://foreign.test"})[0] == 403
    accepted = request(server, review, payload)
    assert accepted[0] == 200 and accepted[1]["reviews"][0]["created_at"].endswith("Z")
    assert request(server, review, payload)[0] == 409


def test_iam_review_checks_source_and_case_versions(server):
    assert request(server, "/api/iam-cases") == (200, {"available": False})
    assert request(server, "/api/iam-case?uid=x")[0] == 400
    store = server.audit
    store.initialize("realm", "fixture-id", "keycloak", 1_000)
    event = {
        "id": "grant-event",
        "time": 1_010,
        "realmId": "fixture-id",
        "resourceType": "REALM_ROLE_MAPPING",
        "operationType": "CREATE",
        "resourcePath": "users/00a395ca-e7da-499b-859e-af370854a161/role-mappings/realm",
        "authDetails": {"userId": "operator"},
        "representation": json.dumps([{"id": "role", "name": "finance-reader"}]),
    }
    baseline = {"version": "v1", "tenant": "finance", "objects": {}}
    store.apply(store.begin(1_020, 1_050), [event], baseline)
    queue = request(server, "/api/iam-cases")[1]
    assert queue["counts"] == {"open": 1, "follow_up": 0, "reviewed": 0}
    uid = queue["cases"][0]["uid"]
    url = "/api/iam-case?uid=" + uid
    review = "/api/iam-case/review"
    old = request(server, url)[1]
    pending = store.begin(1_030, 1_051)
    store.fail(pending[0])
    current = request(server, url)[1]
    payload = {
        "uid": uid,
        "version": 0,
        "state": "reviewed",
        "note": "Follow audit source.",
        "evidence_sha256": old["evidence_sha256"],
    }
    assert request(server, review, payload)[0] == 409
    payload["evidence_sha256"] = current["evidence_sha256"]
    assert request(server, review, payload)[0] == 422
    payload["state"] = "follow_up"
    assert request(server, review, payload, headers={"Origin": "https://outside.test"})[0] == 403
    accepted = request(server, review, payload)
    assert accepted[0] == 200 and accepted[1]["case"]["version"] == 1
    assert accepted[1]["case"]["history"][0]["evidence"]["status"] == "unknown"
    assert request(server, review, payload)[0] == 409


def test_pilot_exposes_only_loopback_projection(server, monkeypatch):
    assert request(server, "/api/pilot") == (200, {"available": False})
    assert not server.pilot.path.exists()
    server.pilot.ingest(
        tenant="pilot-demo",
        source="collector-pilot",
        events=[
            {
                "uid": "event-01",
                "occurred_at": "2026-11-21T00:00:00Z",
                "subject": "analyst-02",
                "object": "role",
                "operation": "grant",
            }
        ],
        baseline={"version": "local-v1", "tenant": "pilot-demo", "objects": {}},
    )
    status, data = request(server, "/api/pilot")
    assert status == 200
    assert data["available"] and data["tenant"] == "pilot-demo"
    assert data["events"] == data["findings"] == 1
    assert data["policy_version"] == "local-v1"
    assert data["recent"][0]["state"] == "UNMAPPED"
    assert request(server, "/api/pilot", headers={"Origin": "https://outside.test"})[0] == 403
    assert request(server, "/api/pilot?tenant=other")[0] == 404
    assert request(server, "/api/pilot", {})[0] == 404

    def unavailable(_tenant):
        raise replay_server.PilotUnavailable("private path")

    monkeypatch.setattr(server.pilot, "snapshot", unavailable)
    assert request(server, "/api/pilot") == (
        503,
        {"error": "The local pilot evidence is unavailable."},
    )


def test_running_replay_rejects_concurrent_request_and_unlocks_on_error(server, monkeypatch):
    started, release = Event(), Event()
    responses = []

    def investigate(*args):
        if started.is_set():
            return {"decision": {"status": "observed"}}
        started.set()
        assert release.wait(timeout=5)
        raise RuntimeError("private path /data/raw")

    monkeypatch.setattr(replay_server, "investigate_anchor", investigate)
    first = Thread(target=lambda: responses.append(request(server, "/api/replay", PAYLOAD)))
    first.start()
    try:
        assert started.wait(timeout=5)
        assert request(server, "/api/replay", PAYLOAD)[0] == 409
    finally:
        release.set()
        first.join(timeout=5)
    assert responses == [(500, {"error": "The local replay failed."})]
    assert request(server, "/api/replay", PAYLOAD) == (
        200,
        {"result": {"decision": {"status": "observed"}}},
    )


def test_open_investigation_uses_frozen_case_and_current_model(server, monkeypatch):
    case = {"id": "open", "day": "2011-03-16", "account": "FIXTURE"}
    server.open_cases = {"open": case}
    route = "/api/open-investigate"
    payload = {"id": "open", "policy": "agent"}
    calls = []

    def investigate(fixture, store, policy, model):
        calls.append((fixture, store.account, policy, model.model))
        return {"id": "open"}

    monkeypatch.setattr(replay_server, "investigate_open", investigate)
    assert request(server, route, {**payload, "question": "override"})[0] == 400
    assert request(server, route, {**payload, "id": "unknown"})[0] == 404
    assert request(server, route, payload, headers={"Origin": "https://external.test"})[0] == 403
    with server.replay_lock:
        assert request(server, route, payload)[0] == 409
    assert request(server, route, payload) == (200, {"result": {"id": "open"}})
    assert calls == [(case, "FIXTURE", "agent", "qwen3.8:27b")]


def test_map_routes_scope_queries_and_degrade_without_data(server, monkeypatch):
    assert request(server, "/api/data-map") == (200, {"iam": None, "catalog": None, "scale": None})
    assert request(server, "/api/data-map/entities?kind=user")[0] == 503
    assert request(server, "/api/data-map/entities?kind=user&kind=role")[0] == 400
    assert request(server, "/api/data-map/entity?kind=user&id=x&raw=true")[0] == 400
    assert request(server, "/api/data-map", headers={"Origin": "https://external.test"})[0] == 403
    monkeypatch.setattr(server.iam_map, "entities", lambda kind, query: {"kind": kind, "q": query})
    assert request(server, "/api/data-map/entities?kind=role&q=%3Crole%3A")[1] == {
        "kind": "role",
        "q": "<role:",
    }
    monkeypatch.setattr(server.iam_map, "detail", lambda kind, token: None)
    assert request(server, "/api/data-map/entity?kind=role&id=%3Crole%3A1%3E")[0] == 404
    with server.map_slots, server.map_slots:
        assert request(server, "/api/data-map")[0] == 429


def test_read_only_replay_assets_are_explicitly_scoped(server):
    web = server.page.parent
    server.page.write_text('<div class="intro-meta"></div>')
    for stem in ("review", "drift-lab"):
        for suffix in (".html", "-data.js", ".js", ".css"):
            name = stem + suffix
            (web / name).write_text(name)
            assert request(server, "/" + name) == (200, name.encode())
    for path in ("/", "/index.html"):
        status, page = request(server, path)
        assert status == 200
        assert page.count(b'href="/review.html#v3"') == 1
        assert page.count(b'href="/drift-lab.html#native"') == 1
    assert request(server, "/review-template.html")[0] == 404
    assert request(server, "/workbench/../drift-lab.html")[0] == 404
    (web / "drift-lab.html").unlink()
    assert b'href="/drift-lab.html#native"' not in request(server, "/")[1]
    assert request(server, "/drift-lab.html")[0] == 404
    assert request(server, "/results/pilot-v3/alignment.json")[0] == 404
    assert request(server, "/review-data.js", headers={"Host": "external.test"})[0] == 403


@pytest.mark.parametrize("path", sorted(replay_server.SNAPSHOT_ASSETS))
def test_snapshot_etag_revalidates_only_allowlisted_static_data(server, path):
    web = server.page.parent
    asset = web / path[1:]
    asset.write_bytes(b"initial")
    (web / "review.js").write_bytes(b"page script")

    def get(route, condition=None):
        connection = HTTPConnection("127.0.0.1", server.server_port, timeout=5)
        try:
            headers = {"If-None-Match": condition} if condition is not None else {}
            connection.request("GET", route, headers=headers)
            with connection.getresponse() as response:
                return response.status, response.read(), response.headers
        finally:
            connection.close()

    status, body, headers = get(path)
    assert (status, body) == (200, b"initial")
    assert headers["Cache-Control"] == "no-cache"
    etag = headers["ETag"]
    for condition in (etag, "*", f'"other,tag", W/{etag}'):
        status, body, headers = get(path, condition)
        assert (status, body) == (304, b"")
        assert headers["ETag"] == etag
        assert headers["Cache-Control"] == "no-cache"
        assert headers.get("Content-Length") is None
    for condition in ('"old"', f"invalid, {etag}"):
        assert get(path, condition)[0] == 200
    previous = asset.stat()
    replacement = web / "replacement.js"
    replacement.write_bytes(b"updated")
    utime(replacement, ns=(previous.st_atime_ns, previous.st_mtime_ns))
    replacement.replace(asset)
    status, body, headers = get(path, etag)
    assert (status, body) == (200, b"updated")
    assert headers["ETag"] != etag

    asset.unlink()
    assert get(path, "*")[0] == 404
    assert get("/replacement.js", "*")[0] == 404
    for route in ("/", "/index.html", "/review.js", "/api/status"):
        status, _, headers = get(route, "*")
        assert status == 200
        assert headers["Cache-Control"] == "no-store"
        assert headers.get("ETag") is None


def test_governance_live_matches_bundled_cases_and_flow(server):
    from accessrisk.governance_flow import workbench_snapshot

    sample = workbench_snapshot()
    path = "/api/governance"
    ok, details = request(server, path + "/status")
    assert ok == 200 and details["catalog"] == sample["company"]["catalog_sha256"]
    for item in sample["cases"].values():
        result = item["report"]
        assert request(server, path, result["input"]) == (200, result)
        for scenario, expected in sample["flows"].get(result["evidence"], {}).items():
            params = {
                "selection": result["input"],
                "evidence": result["evidence"],
                "scenario": scenario,
            }
            assert request(server, path + "/flow", params) == (200, expected)
    assert request(server, path)[0] == 404
    assert request(server, path + "?edit=1", result["input"])[0] == 404
    assert request(server, path + "/status", {})[0] == 404


def test_shared_review_recomputes_all_named_plans_without_effects(server):
    from accessrisk.shared_review import build_study

    path = "/api/governance/shared"
    seen = 0
    for case in build_study()["cases"]:
        choices = {
            f"{t['mask']}-{mode}": t[mode]
            for t in case["templates"]
            for mode in ("raw", "cheap", "least")
        }
        for key, plan in (choices | case["plans"]).items():
            params = {"case": case["key"], "selection": key, "fingerprint": case["fingerprint"]}
            status, data = request(server, path, params)
            if plan is None:
                assert status == 400
                continue
            seen += 1
            decision = ("verified", "outside", "missing", "both")[
                bool(plan["outside"]) + 2 * bool(plan["missing"])
            ]
            if key == "reused" and case["key"] != "base":
                decision = "stale"
            assert status == 200
            assert data == {
                "schema": "shared-check/1",
                "synthetic": True,
                "dry_run": True,
                **params,
                "plan": plan,
                "verdict": decision,
                "effects": [],
            }
    assert seen == 158


def test_shared_review_refuses_stale_or_modified_requests(server):
    from accessrisk.shared_review import build_study

    path = "/api/governance/shared"
    base, duty, *_ = build_study()["cases"]
    params = {"case": "base", "selection": "cheap", "fingerprint": base["fingerprint"]}
    assert request(server, path, params | {"fingerprint": duty["fingerprint"]})[0] == 409
    for change in (
        {"case": "other"},
        {"case": ["base"]},
        {"selection": False},
        {"selection": "16-cheap"},
        {"selection": "1-local"},
        {"selection": "03-raw"},
        {"selection": "1-raw\\n"},
        {"fingerprint": 42},
        {"fingerprint": "z" * 64},
        {"dry_run": False},
        {"plan": base["plans"]["cheap"]},
        {"effects": []},
    ):
        assert request(server, path, params | change)[0] == 400
    assert request(server, path, raw_body='{"case":"base",' + json.dumps(params)[1:])[0] == 400
    assert request(server, path, params, headers={"Origin": "https://elsewhere.example"})[0] == 403
    assert request(server, path + "?apply=yes", params)[0] == 404
    assert request(server, path)[0] == 404
    assert request(server, path, params)[1]["effects"] == []


def test_purpose_recomputes_both_catalogs_without_effects(server):
    from accessrisk.purpose_review import build_study

    path = "/api/governance/purpose"
    study = build_study()
    for mode in ("current", "split"):
        for code in ("------", "1----1", "1u---1", "1---1-", "000000", "10000-", "111111"):
            params = {"mode": mode, "answers": code, "fingerprint": study["fingerprint"]}
            status, report = request(server, path, params)
            state = study["states"][code]
            assert status == 200
            assert report == {
                "schema": "purpose-check/1",
                "synthetic": True,
                "dry_run": True,
                **params,
                "state": state,
                "group": study["modes"][mode]["groups"][str(state[0])],
                "effects": [],
            }


def test_purpose_stale_and_invalid_evidence_rejected(server, monkeypatch):
    from accessrisk import governance
    from accessrisk.purpose_review import build_study

    path = "/api/governance/purpose"
    params = {"mode": "current", "answers": "------", "fingerprint": build_study()["fingerprint"]}
    assert request(server, path, params | {"fingerprint": "0" * 64})[0] == 409
    for change in (
        {"mode": "unknown"},
        {"mode": ["split"]},
        {"mode": True},
        {"answers": "10000"},
        {"answers": "10000- "},
        {"answers": "10000-\n"},
        {"answers": "０01000"},
        {"answers": True},
        {"answers": "2-----"},
        {"answers": "u--?--"},
        {"answers": [0] * 6},
        {"fingerprint": None},
        {"fingerprint": "A" * 64},
        {"fingerprint": "0" * 63},
        {"least": 0},
        {"effects": []},
        {"plan": {}},
        {"person": "E101"},
        {"dry_run": False},
    ):
        assert request(server, path, params | change)[0] == 400
    assert request(server, path, {"mode": "current", "answers": "------"})[0] == 400
    assert request(server, path, raw_body='{"mode":"split",' + json.dumps(params)[1:])[0] == 400
    assert request(server, path, params, headers={"Origin": "https://elsewhere.example"})[0] == 403
    assert request(server, path + "?apply=yes", params)[0] == 404
    assert request(server, path)[0] == 404
    catalog, company = governance.dataset()
    monkeypatch.setattr(governance, "dataset", lambda: (catalog, company))
    company["people"]["E101"]["grants"][0]["active"] = False
    status, result = request(server, path, params)
    assert status == 503 and "group" not in result


def test_governance_only_accepts_synthetic_selections(server):
    from accessrisk.enterprise_fixture import defaults

    path = "/api/governance"
    params = defaults()["wide"]["input"]
    assert request(server, path, params, headers={"Origin": "https://other.test"})[0] == 403
    for change in (
        {"days": True},
        {"days": 0},
        {"days": 1.5},
        {"days": 366},
        {"days": None},
        {"roles": ["unknown"]},
        {"roles": ["orders", "orders"]},
        {"roles": "orders"},
        {"roles": [[]]},
        {"subject": "not-an-employee"},
        {"subject": []},
        {"scope": "unknown"},
        {"approve": True},
        {"employee": "custom"},
        {"mode": "inventory"},
        {"mode": "approve"},
        {"remove": ["E104-G1"]},
        {"policy": {"allow": True}},
        {"roles": []},
    ):
        assert request(server, path, params | change)[0] == 400
    inventory = defaults()["duplicate"]["input"]
    for change in ({"remove": ["E103-G1"]}, {"remove": []}, {"days": 1}, {"scope": "all"}):
        assert request(server, path, inventory | change)[0] == 400
    assert (
        request(
            server, path + "/flow", {"selection": params, "scenario": "normal", "evidence": "v0"}
        )[0]
        == 400
    )
    assert request(server, path, raw_body='{"days":1,"days":2}')[0] == 400
    assert request(server, path, raw_body=" " * 4097)[0] == 400
    # The client can finish reading a 400 response just before the handler
    # releases its slot in finally. Wait for the previous handlers to finish.
    # Once we own all three slots the next real request must still fail fast.
    with ExitStack() as slots:
        for _ in range(3):
            assert server.governance_slots.acquire(timeout=2)
            slots.callback(server.governance_slots.release)
        assert request(server, path, params)[0] == 429
    assert request(server, path, params)[0] == 200


def test_head_matches_get_headers_without_writing_a_response_body(server):
    def raw(method, path, headers=""):
        host = f"127.0.0.1:{server.server_port}"
        data = f"{method} {path} HTTP/1.1\r\nHost: {host}\r\n{headers}Connection: close\r\n\r\n"
        with socket.create_connection(("127.0.0.1", server.server_port), timeout=5) as client:
            client.sendall(data.encode())
            with client.makefile("rb") as response:
                head, body = response.read().split(b"\r\n\r\n", 1)
        status, *lines = head.decode().split("\r\n")
        fields = dict(line.split(": ", 1) for line in lines)
        fields.pop("Date")
        return int(status.split()[1]), fields, body

    page = server.page.parent
    (page / "governance.html").write_text("<h1>审核</h1>")
    (page / "influence-data.js").write_bytes(b"snapshot")
    (page / "shared-review-data.js").write_bytes(b"shared")
    (page / "purpose-review-data.js").write_bytes(b"purpose")
    for path, headers, status in [
        ("/", "", 200),
        ("/governance.html", "", 200),
        ("/influence-data.js", "", 200),
        ("/influence-data.js", "If-None-Match: *\r\n", 304),
        ("/shared-review-data.js", "", 200),
        ("/shared-review-data.js", "If-None-Match: *\r\n", 304),
        ("/purpose-review-data.js", "", 200),
        ("/purpose-review-data.js", "If-None-Match: *\r\n", 304),
        ("/api/status", "", 200),
        ("/influence-data.js", "Origin: https://outside.example\r\n", 403),
        ("/influence-data.js", "Host: outside.example\r\n", 403),
        ("/unlisted", "", 404),
    ]:
        get_status, fields, contents = raw("GET", path, headers)
        assert get_status == status
        if status == 304:
            assert "Content-Length" not in fields
        else:
            assert int(fields["Content-Length"]) == len(contents) > 0
        assert raw("HEAD", path, headers) == (status, fields, b"")


def test_business_review_serves_only_the_public_study(server):
    assets = Path(__file__).resolve().parents[1] / "web"
    for filename in ("blind.html", "blind.css", "blind.js", "blind-data.js"):
        shutil.copyfile(assets / filename, server.page.parent / filename)
        assert request(server, "/" + filename) == (200, (assets / filename).read_bytes())
    for name in ("/review-A.html", "/private/blind/review-B.html", "/comparison.json"):
        assert request(server, name)[0] == 404
