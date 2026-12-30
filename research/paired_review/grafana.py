"""Grafana OSS test driver. Starts its own isolated instance and edits synthetic canaries only."""

import base64
import json
import os
import secrets
import socket
import subprocess
import tempfile
import time
from contextlib import contextmanager
from http.client import HTTPConnection
from pathlib import Path

SOURCES = ("east", "south", "east_edit", "south_edit", "direct")
VERSION = "12.4.8"


def require(ok, what):
    if not ok:
        raise ValueError(what)


@contextmanager
def sandbox(home):
    exe = Path(home) / "bin/grafana"
    with tempfile.TemporaryDirectory(prefix="boards-") as tmp:
        config = {
            "SERVER_HTTP_ADDR": "127.0.0.1",
            "PATHS_DATA": tmp + "/data",
            "PATHS_LOGS": tmp + "/logs",
            "PATHS_PLUGINS": tmp + "/plugins",
            "PATHS_PROVISIONING": tmp + "/provisioning",
            "ANALYTICS_REPORTING_ENABLED": "false",
            "ANALYTICS_CHECK_FOR_UPDATES": "false",
            "ANALYTICS_CHECK_FOR_PLUGIN_UPDATES": "false",
            "NEWS_NEWS_FEED_ENABLED": "false",
            "PLUGINS_PREINSTALL_DISABLED": "true",
            "PLUGINS_PLUGIN_ADMIN_ENABLED": "false",
            "SECURITY_DISABLE_GRAVATAR": "true",
            "AUTH_ANONYMOUS_ENABLED": "false",
            "USERS_ALLOW_SIGN_UP": "false",
            "UNIFIED_ALERTING_ENABLED": "false",
            "SECURITY_ADMIN_USER": "fixture",
            "SECURITY_ADMIN_PASSWORD": secrets.token_hex(20),
            "SECURITY_SECRET_KEY": secrets.token_hex(24),
        }
        with socket.socket() as s:
            s.bind(("127.0.0.1", 0))
            port = s.getsockname()[1]
        config["SERVER_HTTP_PORT"] = str(port)
        env = {
            "HOME": tmp,
            "PATH": os.defpath,
            "TMPDIR": tmp,
            **{"GF_" + k: v for k, v in config.items()},
        }
        with (Path(tmp) / "server.log").open("wb") as log:
            lab = Boards(port, config["SECURITY_ADMIN_PASSWORD"])

            def start():
                lab.stop()
                lab.proc = subprocess.Popen(
                    [exe, "server", "--homepath", home], cwd=tmp, env=env, stdout=log, stderr=log
                )
                for _ in range(450):
                    require(lab.proc.poll() is None, "Grafana failed to start")
                    try:
                        meta = lab.call("GET", "/api/health")
                        require(
                            meta.get("version") == VERSION and meta.get("database") == "ok",
                            "Unexpected Grafana version or database",
                        )
                        return
                    except (ConnectionRefusedError, ConnectionResetError):
                        time.sleep(0.1)
                raise TimeoutError("Grafana startup")

            try:
                start()
                lab.restart = start
                yield lab
            finally:
                lab.stop()


class Boards:
    def __init__(self, port, admin):
        self.proc = None
        self.port = port
        self.users = {"fixture": admin}
        self.ids = {}
        self.teams = {}
        self.direct = set()
        self.members = {}
        self.calls = 0

    def stop(self):
        if self.proc is not None and self.proc.poll() is None:
            self.proc.terminate()
            try:
                self.proc.wait(timeout=15)
            except subprocess.TimeoutExpired:
                self.proc.kill()
                self.proc.wait()

    def call(self, method, path, body=None, *, user="fixture", negative=False, status_only=False):
        require(self.proc.poll() is None, "Fixture stopped")
        auth = base64.b64encode(f"{user}:{self.users[user]}".encode()).decode()
        conn = HTTPConnection("127.0.0.1", self.port, timeout=12)
        try:
            conn.request(
                method,
                path,
                None if body is None else json.dumps(body),
                {"Authorization": "Basic " + auth, "Content-Type": "application/json"},
            )
            self.calls += 1
            response = conn.getresponse()
            data = response.read()
            if status_only:
                require(response.status in {200, 403, 404}, "Unexpected immediate response")
                if response.status == 200:
                    require(
                        json.loads(data)["dashboard"]["uid"] == path.rsplit("/", 1)[-1],
                        "Unexpected dashboard in immediate read",
                    )
                return response.status
            if negative and response.status == 403:
                return None
            require(
                response.status in (200, 201), f"Grafana {method} {path} returned {response.status}"
            )
            return json.loads(data)
        finally:
            conn.close()

    def seed(self, names):
        for name in names:
            pwd = secrets.token_hex(18)
            item = self.call(
                "POST",
                "/api/admin/users",
                {"name": name, "login": name, "email": name + "@example.invalid", "password": pwd},
            )
            self.ids[name] = item["id"]
            self.users[name] = pwd
            self.members[name] = set()
            require(self.call("GET", "/api/user", user=name)["id"] == item["id"], "User binding")
        for key in SOURCES[:-1]:
            self.teams[key] = self.call("POST", "/api/teams", {"name": "Test-" + key})["teamId"]
        for zone, key in zip("AB", SOURCES[:2], strict=True):
            folder = "region" + zone
            self.call("POST", "/api/folders", {"uid": folder, "title": "Sales " + zone})
            self.call(
                "POST",
                f"/api/folders/{folder}/permissions",
                {"items": [{"teamId": self.teams[key], "permission": 1}]},
            )
            self.call(
                "POST",
                "/api/dashboards/db",
                {
                    "dashboard": {
                        "id": None,
                        "uid": "board" + zone,
                        "title": "Sales review " + zone,
                        "panels": [],
                        "schemaVersion": 39,
                    },
                    "folderUid": folder,
                },
            )
            self._permissions(zone)
        for name in names:
            require(
                self.call("GET", "/api/user/orgs", user=name)[0]["role"] == "Viewer",
                "Unexpected org privileges",
            )

    def _permissions(self, zone):
        key = "east_edit" if zone == "A" else "south_edit"
        items = [{"teamId": self.teams[key], "permission": 2}]
        if zone == "B":
            items += [{"userId": self.ids[k], "permission": 1} for k in sorted(self.direct)]
        self.call("POST", f"/api/dashboards/uid/board{zone}/permissions", {"items": items})

    def configure(self, user, desired):
        wanted = set(desired)
        require(wanted <= set(SOURCES), "Unknown source")
        for key in SOURCES:
            if (key in wanted) == (key in self.members[user]):
                continue
            if key == "direct":
                if key in wanted:
                    self.direct.add(user)
                else:
                    self.direct.remove(user)
                self._permissions("B")
            elif key in wanted:
                self.call(
                    "POST", f"/api/teams/{self.teams[key]}/members", {"userId": self.ids[user]}
                )
            else:
                self.call("DELETE", f"/api/teams/{self.teams[key]}/members/{self.ids[user]}")
        self.members[user] = wanted
        require(self.sources(user) == wanted, "Membership readback differs")

    def sources(self, user):
        teams = {t["id"] for t in self.call("GET", f"/api/users/{self.ids[user]}/teams")}
        owners = {k for k, v in self.teams.items() if v in teams}
        require(len(teams) == len(owners), "Unknown team")
        grants = self.call("GET", "/api/dashboards/uid/boardB/permissions")
        if any(g.get("userId") == self.ids[user] and g["permission"] == 1 for g in grants):
            owners.add("direct")
        return owners

    def immediate(self, user):
        seen = self.call("GET", "/api/search?type=dash-db", user=user)
        return {
            "listed": sorted(v["uid"][5:] + ".view" for v in seen),
            "get": {
                z: self.call("GET", "/api/dashboards/uid/board" + z, user=user, status_only=True)
                for z in "AB"
            },
        }

    def read(self, user):
        result = []
        for zone in "AB":
            path = "/api/dashboards/uid/board" + zone
            fixture = self.call("GET", path)
            doc = fixture["dashboard"]
            require(
                doc["uid"] == "board" + zone and fixture["meta"]["folderUid"] == "region" + zone,
                "Control moved",
            )
            observed = self.call("GET", path, user=user, negative=True)
            if observed is not None:
                require(
                    observed["dashboard"]["uid"] == doc["uid"]
                    and observed["dashboard"]["version"] == doc["version"],
                    "Wrong dashboard",
                )
                result.append(zone + ".view")
            else:
                continue
            doc = observed["dashboard"]
            # Save a versioned tag on this disposable dashboard. The user never gets an admin token.
            doc["tags"] = ["test-" + str(doc["version"])]
            saved = self.call(
                "POST",
                "/api/dashboards/db",
                {"dashboard": doc, "folderUid": "region" + zone},
                user=user,
                negative=True,
            )
            after = self.call("GET", path)["dashboard"]
            if saved is not None:
                require(
                    saved.get("status") == "success"
                    and after["tags"] == doc["tags"]
                    and after["version"] == doc["version"] + 1,
                    "Save unconfirmed",
                )
                result.append(zone + ".edit")
            else:
                require(after["version"] == doc["version"], "Unexpected write")
        return result
