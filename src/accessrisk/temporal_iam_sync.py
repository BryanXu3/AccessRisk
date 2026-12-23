"""Collect explicit Keycloak group changes for a known-empty realm bootstrap.

The trusted normalized publisher owns role-to-asset coverage and database access
records. Serve one tenant per realm, and publish only access observations at or
after start_ms. An operator must keep admin event retention and details enabled,
preserve the event log, and prohibit implicit membership or permission changes.
The collector does not attest role composites, nested groups, direct role
assignments, user or group deletion, or log continuity before observation.
"""

import argparse
import hashlib
import http.client
import json
import os
import re
import time
from dataclasses import dataclass
from pathlib import Path
from urllib.parse import urlencode

from .access_stream_store import (
    MAX_BATCH_RECORDS,
    AccessStreamStore,
    StreamConflict,
    StreamUnavailable,
)
from .iam_audit_sync import now_ms
from .keycloak_audit import (
    KeycloakAuditError,
    _endpoint,
    _is_identifier,
    _is_timestamp,
    fetch_admin_events,
)

SECRET_ENV = "ACCESSRISK_KEYCLOAK_CLIENT_SECRET"
SOURCES = ("membership", "assigned")
RESOURCE_TYPES = ("GROUP_MEMBERSHIP", "REALM_ROLE_MAPPING")
MAX_JSON = 64 * 1024
UUID = r"[0-9a-f]{8}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{12}"
MEMBERSHIP_PATH = re.compile(rf"users/({UUID})/groups/({UUID})")
GROUP_ROLE_PATH = re.compile(rf"groups/({UUID})/role-mappings/realm")
IDENTIFIER = re.compile(r"[A-Za-z0-9_.:-]{1,128}")
TOKEN = re.compile(r"[A-Za-z0-9._~+/-]+=*")
_SCHEMA = """CREATE TABLE IF NOT EXISTS temporal_iam_watermarks (
    tenant TEXT PRIMARY KEY, binding TEXT NOT NULL, through_ms INTEGER NOT NULL,
    failed_from_ms INTEGER, failed_until_ms INTEGER, failed_at_ms INTEGER,
    failure TEXT, failure_count INTEGER NOT NULL DEFAULT 0
)"""
_REFERENCES = """CREATE TABLE IF NOT EXISTS temporal_iam_native_refs (
    tenant TEXT NOT NULL, edge_id TEXT NOT NULL, native_event_id TEXT NOT NULL,
    resource_type TEXT NOT NULL, operation TEXT NOT NULL, event_ms INTEGER NOT NULL,
    PRIMARY KEY (tenant, edge_id)
)"""


def _id(prefix: str, *parts: str | int) -> str:
    payload = json.dumps(parts, separators=(",", ":")).encode("ascii")
    return f"kc-{prefix}:{hashlib.sha256(payload).hexdigest()}"


@dataclass(frozen=True)
class KeycloakConfig:
    base_url: str
    realm: str
    realm_id: str
    tenant: str
    client_id: str
    start_ms: int
    retention_ms: int
    window_ms: int = 60_000
    settle_ms: int = 2_000
    page_size: int = 100

    def __post_init__(self) -> None:
        _endpoint(self.base_url, self.realm)
        if not isinstance(self.realm_id, str) or not re.fullmatch(UUID, self.realm_id):
            raise ValueError("Expected the Keycloak realm UUID")
        for value in (self.tenant, self.client_id):
            if not isinstance(value, str) or not IDENTIFIER.fullmatch(value):
                raise ValueError("Invalid tenant or Keycloak client ID")
        for value, minimum, maximum in (
            (self.start_ms, 1, (1 << 63) - 1),
            (self.retention_ms, 2_001, 366 * 86_400_000),
            (self.window_ms, 1, 900_000),
            (self.settle_ms, 2_000, 300_000),
            (self.page_size, 1, 100),
        ):
            if type(value) is not int or not minimum <= value <= maximum:
                raise ValueError("Invalid source window, retention, or page size")
        if self.retention_ms <= self.settle_ms:
            raise ValueError("Audit retention must exceed the settling interval")

    @property
    def binding(self) -> str:
        return _id("source", self.base_url.rstrip("/"), self.realm, self.realm_id, self.start_ms)


class AuditClient:
    def __init__(self, config: KeycloakConfig, secret: str):
        if not isinstance(secret, str) or not secret or len(secret) > 4096:
            raise ValueError(f"Supply the service-account secret in {SECRET_ENV}")
        self.config = config
        self._secret = secret
        self._token = None
        self._expires_at = 0.0

    def _request(self, path: str, *, form=None, token=None) -> dict:
        scheme, host, port, _ = _endpoint(self.config.base_url, self.config.realm)
        connection_type = (
            http.client.HTTPSConnection if scheme == "https" else http.client.HTTPConnection
        )
        connection = connection_type(host, port, timeout=5)
        headers = {"Accept": "application/json"}
        if form is not None:
            headers["Content-Type"] = "application/x-www-form-urlencoded"
        if token is not None:
            headers["Authorization"] = f"Bearer {token}"
        try:
            connection.request(
                "POST" if form is not None else "GET",
                path,
                body=urlencode(form) if form is not None else None,
                headers=headers,
            )
            with connection.getresponse() as response:
                if response.status != 200:
                    raise KeycloakAuditError(f"Keycloak source returned HTTP {response.status}")
                payload = response.read(MAX_JSON + 1)
        except (OSError, http.client.HTTPException):
            raise KeycloakAuditError("Keycloak source transport failed") from None
        finally:
            connection.close()
        if len(payload) > MAX_JSON:
            raise KeycloakAuditError("Keycloak source response exceeds the byte limit")
        try:
            body = json.loads(payload)
        except (ValueError, RecursionError):
            raise KeycloakAuditError("Invalid Keycloak source JSON") from None
        if not isinstance(body, dict):
            raise KeycloakAuditError("Invalid Keycloak source JSON")
        return body

    def token(self) -> str:
        stamp = time.monotonic()
        if self._token is None or stamp >= self._expires_at:
            _, _, _, audit_path = _endpoint(self.config.base_url, self.config.realm)
            base = audit_path.removesuffix(f"/admin/realms/{self.config.realm}/admin-events")
            body = self._request(
                f"{base}/realms/{self.config.realm}/protocol/openid-connect/token",
                form={
                    "grant_type": "client_credentials",
                    "client_id": self.config.client_id,
                    "client_secret": self._secret,
                },
            )
            token, expires = body.get("access_token"), body.get("expires_in")
            if (
                not isinstance(token, str)
                or not TOKEN.fullmatch(token)
                or type(expires) is not int
                or expires <= 1
            ):
                raise KeycloakAuditError("Invalid Keycloak token response")
            self._token = token
            self._expires_at = stamp + expires - min(15, expires / 2)
        return self._token

    def read(self, start_ms: int, end_ms: int) -> list[dict]:
        _, _, _, path = _endpoint(self.config.base_url, self.config.realm)
        for attempt in range(2):
            token = self.token()
            try:
                settings = self._request(
                    f"{path.removesuffix('/admin-events')}/events/config", token=token
                )
                if any(
                    settings.get(flag) is not True
                    for flag in ("adminEventsEnabled", "adminEventsDetailsEnabled")
                ):
                    raise KeycloakAuditError("Keycloak admin audit details are disabled")
                return fetch_admin_events(
                    self.config.base_url,
                    self.config.realm,
                    token,
                    start_ms,
                    end_ms,
                    page_size=self.config.page_size,
                    resource_types=RESOURCE_TYPES,
                    strict_time_boundary=True,
                )
            except KeycloakAuditError as error:
                if attempt or not str(error).endswith("HTTP 401"):
                    raise
                self._token = None
        raise AssertionError("Unreachable token retry")


def project_edges(
    config: KeycloakConfig,
    rows: list[dict],
    seen_ms: int,
    *,
    native_refs: list[tuple] | None = None,
) -> list[dict]:
    """Project only successful user/group and group/realm-role changes."""
    edges = []
    for row in rows:
        native_id, stamp = row.get("id"), row.get("time")
        if (
            row.get("realmId") != config.realm_id
            or not _is_identifier(native_id)
            or not _is_timestamp(stamp)
        ):
            raise KeycloakAuditError("Keycloak audit row has an unknown realm or identity")
        if row.get("error") is not None:
            continue
        path, operation = row.get("resourcePath"), row.get("operationType")
        if not isinstance(path, str):
            raise KeycloakAuditError("Keycloak audit row lacks a resource path")
        path = path.removeprefix("/")
        resource = row.get("resourceType")
        if operation not in ("CREATE", "DELETE"):
            raise KeycloakAuditError("Unsupported Keycloak group audit operation")
        if resource == "GROUP_MEMBERSHIP" and (member := MEMBERSHIP_PATH.fullmatch(path)):
            pairs = [("membership", f"user:{member[1]}", f"group:{member[2]}")]
        elif resource == "REALM_ROLE_MAPPING" and (group := GROUP_ROLE_PATH.fullmatch(path)):
            pairs = _group_role_pairs(group[1], row.get("representation"))
        else:
            raise KeycloakAuditError("Unsupported Keycloak group audit path")
        for source, src, dst in pairs:
            edge_id = _id("edge", config.binding, config.tenant, native_id, source, src, dst)
            if native_refs is not None:
                native_refs.append((config.tenant, edge_id, native_id, resource, operation, stamp))
            edges.append(
                {
                    "id": edge_id,
                    "tenant": config.tenant,
                    "source": source,
                    "src": src,
                    "dst": dst,
                    "operation": "add" if operation == "CREATE" else "remove",
                    "event_ms": stamp,
                    "seen_ms": seen_ms,
                }
            )
    return sorted(edges, key=lambda edge: (edge["event_ms"], edge["id"]))


def _group_role_pairs(group_id: str, raw: object) -> list[tuple[str, str, str]]:
    if not isinstance(raw, str):
        raise KeycloakAuditError("Missing Keycloak group realm-role representation")
    try:
        roles = json.loads(raw)
    except (ValueError, RecursionError):
        raise KeycloakAuditError("Invalid Keycloak group realm-role representation") from None
    if not isinstance(roles, list) or not roles:
        raise KeycloakAuditError("Invalid Keycloak group realm-role representation")
    seen = set()
    for role in roles:
        role_id = role.get("id") if isinstance(role, dict) else None
        if (
            not isinstance(role_id, str)
            or not re.fullmatch(UUID, role_id)
            or role.get("clientRole", False) is not False
            or role_id in seen
        ):
            raise KeycloakAuditError("Invalid or repeated Keycloak realm role")
        seen.add(role_id)
    return [("assigned", f"group:{group_id}", f"role:{role_id}") for role_id in sorted(seen)]


class TemporalIamSync:
    def __init__(self, store: AccessStreamStore, config: KeycloakConfig, client: AuditClient):
        self.store = store
        self.config = config
        self.client = client
        self._binding = config.binding
        with store._connection(write=True, create=True) as connection:
            connection.execute(_SCHEMA)
            connection.execute(_REFERENCES)
            connection.execute(
                """INSERT OR IGNORE INTO temporal_iam_watermarks (tenant, binding, through_ms)
                   VALUES (?, ?, ?)""",
                (config.tenant, self._binding, config.start_ms - 1),
            )
            self._snapshot(connection)

    def _snapshot(self, connection) -> dict:
        state = dict(
            connection.execute(
                "SELECT * FROM temporal_iam_watermarks WHERE tenant = ?", (self.config.tenant,)
            ).fetchone()
        )
        if state.pop("binding") != self._binding:
            raise StreamConflict("Native audit source binding differs from durable state")
        return state

    def snapshot(self) -> dict:
        with self.store._connection() as connection:
            return self._snapshot(connection)

    def _record_failure(self, start_ms: int, end_ms: int, reason: str) -> None:
        with self.store._connection(write=True) as connection:
            connection.execute(
                """UPDATE temporal_iam_watermarks
                   SET failed_from_ms = ?, failed_until_ms = ?, failed_at_ms = ?,
                       failure = ?, failure_count = failure_count + 1
                   WHERE tenant = ? AND binding = ? AND through_ms = ?""",
                (
                    start_ms,
                    end_ms,
                    now_ms(),
                    reason,
                    self.config.tenant,
                    self._binding,
                    start_ms - 1,
                ),
            )

    def poll(self, *, cutoff_ms: int | None = None) -> dict | None:
        """Close one bounded authoritative window and return its canonical receipt."""
        clock = now_ms()
        settled = clock - self.config.settle_ms
        if cutoff_ms is not None and (not _is_timestamp(cutoff_ms) or cutoff_ms > settled):
            raise ValueError("The native cutoff must be in the settled past")
        start_ms = self.snapshot()["through_ms"] + 1
        end_ms = min(
            start_ms + self.config.window_ms - 1, settled if cutoff_ms is None else cutoff_ms
        )
        if end_ms < start_ms:
            return None
        try:
            if clock - start_ms >= self.config.retention_ms:
                raise KeycloakAuditError("Uncollected audit history exceeds configured retention")
            rows = self.client.read(start_ms, end_ms)
            seen_ms = now_ms()
            if seen_ms - start_ms >= self.config.retention_ms:
                raise KeycloakAuditError("Audit retention boundary moved during the read")
            native_refs = []
            edges = project_edges(self.config, rows, seen_ms, native_refs=native_refs)
            if len(edges) + len(SOURCES) > MAX_BATCH_RECORDS:
                raise KeycloakAuditError("Native window exceeds the stream batch limit")
        except KeycloakAuditError as error:
            self._record_failure(start_ms, end_ms, str(error))
            raise
        batch_id = _id("window", self._binding, self.config.tenant, start_ms, end_ms)
        batch = {
            "batch_id": batch_id,
            "tenant": self.config.tenant,
            "known_ms": seen_ms,
            "edges": edges,
            "accesses": [],
            "coverage": [
                {
                    "id": f"{batch_id}:{source}",
                    "source": source,
                    "tenant": self.config.tenant,
                    "through_ms": end_ms,
                    "seen_ms": seen_ms,
                }
                for source in SOURCES
            ],
        }

        def checkpoint(connection):
            changed = connection.execute(
                """UPDATE temporal_iam_watermarks
                   SET through_ms = ?, failed_from_ms = NULL, failed_until_ms = NULL,
                       failed_at_ms = NULL, failure = NULL
                   WHERE tenant = ? AND binding = ? AND through_ms = ?""",
                (end_ms, self.config.tenant, self._binding, start_ms - 1),
            )
            if changed.rowcount != 1:
                raise StreamConflict("Native audit window has already been advanced")
            connection.executemany(
                "INSERT INTO temporal_iam_native_refs VALUES (?, ?, ?, ?, ?, ?)", native_refs
            )

        try:
            receipt = self.store.append(batch, transaction_hook=checkpoint)
        except (StreamConflict, StreamUnavailable, ValueError):
            self._record_failure(start_ms, end_ms, "Canonical stream admission failed")
            raise
        return {
            "batch_id": batch_id,
            "from_ms": start_ms,
            "through_ms": end_ms,
            "native_rows": len(rows),
            "native_edges": len(edges),
            **receipt,
        }


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "--config", type=Path, required=True, help="Non-secret Keycloak source JSON"
    )
    parser.add_argument("--state", type=Path, required=True, help="Canonical access stream SQLite")
    mode = parser.add_mutually_exclusive_group(required=True)
    mode.add_argument("--once", action="store_true", help="Attempt at most one bounded window")
    mode.add_argument("--watch", type=float, metavar="SECONDS", help="Retry and poll continuously")
    args = parser.parse_args()
    if args.watch is not None and not 0.25 <= args.watch <= 60:
        parser.error("--watch must be between 0.25 and 60 seconds")
    try:
        config = KeycloakConfig(**json.loads(args.config.read_bytes()))
        sync = TemporalIamSync(
            AccessStreamStore(args.state), config, AuditClient(config, os.environ.get(SECRET_ENV))
        )
    except (ValueError, TypeError, OSError, StreamConflict, StreamUnavailable):
        parser.exit(2, f"Invalid audit configuration or state. Set the secret in {SECRET_ENV}.\n")
    last_error = None
    try:
        while True:
            try:
                receipt = sync.poll()
                if receipt is not None or args.once:
                    print(json.dumps({"receipt": receipt, "source": sync.snapshot()}), flush=True)
                last_error = None
            except (KeycloakAuditError, StreamConflict, StreamUnavailable, ValueError) as error:
                if str(error) != last_error or args.once:
                    last_error = str(error)
                    try:
                        source = sync.snapshot()
                    except StreamUnavailable:
                        source = None
                    print(json.dumps({"error": last_error, "source": source}), flush=True)
                if args.once:
                    parser.exit(2)
            if args.once:
                return
            time.sleep(args.watch)
    except KeyboardInterrupt:
        return


if __name__ == "__main__":
    main()
