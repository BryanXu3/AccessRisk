"""Read successful user realm-role changes from Keycloak admin audit events."""

import hashlib
import http.client
import json
import re
from urllib.parse import quote, urlencode, urlsplit

_RESOURCE_TYPE = "REALM_ROLE_MAPPING"
_MAX_PAGE_SIZE = 100
_MAX_PAGES = 100
_MAX_PAGE_BYTES = 2 * 1024 * 1024
_MAX_TIMESTAMP = (1 << 63) - 1
_MAX_TIMEOUT = 30
_USER_ROLE_PATH = re.compile(
    r"users/([0-9a-fA-F]{8}-[0-9a-fA-F]{4}-[0-9a-fA-F]{4}-"
    r"[0-9a-fA-F]{4}-[0-9a-fA-F]{12})/role-mappings/realm"
)


class KeycloakAuditError(ValueError):
    """The requested Keycloak audit window could not be read safely."""


def _is_identifier(value: object) -> bool:
    return isinstance(value, str) and bool(value) and value == value.strip() and value.isprintable()


def _is_timestamp(value: object) -> bool:
    return type(value) is int and 0 <= value <= _MAX_TIMESTAMP


def _endpoint(base_url: str, realm: str) -> tuple[str, str, int | None, str]:
    if not isinstance(base_url, str) or any(c.isspace() or not c.isprintable() for c in base_url):
        raise KeycloakAuditError("Invalid Keycloak URL")
    try:
        url = urlsplit(base_url)
        port = url.port
    except ValueError:
        raise KeycloakAuditError("Invalid Keycloak URL") from None
    if (
        url.scheme not in {"http", "https"}
        or url.hostname not in {"127.0.0.1", "::1", "localhost"}
        or url.username is not None
        or url.password is not None
        or port == 0
        or "?" in base_url
        or "#" in base_url
        or not re.fullmatch(r"(?:/[A-Za-z0-9_-]+)*/?", url.path)
    ):
        raise KeycloakAuditError("Keycloak URL must use a fixed loopback HTTP(S) endpoint")
    if not isinstance(realm, str) or not re.fullmatch(r"[A-Za-z0-9_.-]+", realm):
        raise KeycloakAuditError("Invalid Keycloak realm name")
    if realm in {".", ".."}:
        raise KeycloakAuditError("Invalid Keycloak realm name")
    return (
        url.scheme,
        url.hostname,
        port,
        f"{url.path.rstrip('/')}/admin/realms/{quote(realm, safe='')}/admin-events",
    )


def _fetch_page(
    connection: http.client.HTTPConnection,
    path: str,
    token: str,
    params: dict,
) -> list[dict]:
    try:
        connection.request(
            "GET",
            f"{path}?{urlencode(params, doseq=True)}",
            headers={"Authorization": f"Bearer {token}", "Accept": "application/json"},
        )
        with connection.getresponse() as response:
            if response.status != 200:
                raise KeycloakAuditError(f"Keycloak audit request returned HTTP {response.status}")
            payload = response.read(_MAX_PAGE_BYTES + 1)
    except (OSError, http.client.HTTPException):
        raise KeycloakAuditError("Keycloak audit request failed") from None

    if len(payload) > _MAX_PAGE_BYTES:
        raise KeycloakAuditError("Keycloak audit response exceeds the byte limit")
    try:
        page = json.loads(payload)
    except (ValueError, RecursionError):
        raise KeycloakAuditError("Keycloak audit response is not valid JSON") from None
    if (
        not isinstance(page, list)
        or len(page) > params["max"]
        or any(not isinstance(row, dict) for row in page)
    ):
        raise KeycloakAuditError("Invalid Keycloak audit page")
    return page


def fetch_admin_events(
    base_url: str,
    realm: str,
    token: str,
    start_ms: int,
    end_ms: int,
    *,
    page_size: int = 100,
    timeout: float = 5,
    resource_types: tuple[str, ...] = (_RESOURCE_TYPE,),
    strict_time_boundary: bool = False,
) -> list[dict]:
    """Fetch a closed audit window, checking each offset against its previous boundary."""
    scheme, host, port, path = _endpoint(base_url, realm)
    if not isinstance(token, str) or not re.fullmatch(r"[A-Za-z0-9._~+/-]+=*", token):
        raise KeycloakAuditError("Invalid Keycloak bearer token")
    if not (_is_timestamp(start_ms) and _is_timestamp(end_ms) and start_ms <= end_ms):
        raise KeycloakAuditError("Invalid Keycloak audit time window")
    if type(page_size) is not int or not 1 <= page_size <= _MAX_PAGE_SIZE:
        raise KeycloakAuditError("Invalid Keycloak audit page size")
    if type(timeout) not in (float, int) or not 0 < timeout <= _MAX_TIMEOUT:
        raise KeycloakAuditError("Invalid Keycloak audit timeout")

    if (
        type(resource_types) is not tuple
        or not resource_types
        or any(kind not in (_RESOURCE_TYPE, "GROUP_MEMBERSHIP") for kind in resource_types)
        or len(set(resource_types)) != len(resource_types)
    ):
        raise KeycloakAuditError("Invalid Keycloak audit resource scope")

    params = {
        "dateFrom": start_ms,
        "dateTo": end_ms,
        "resourceTypes": resource_types,
        "direction": "asc",
        "first": 0,
        "max": page_size,
    }
    connection_type = (
        http.client.HTTPSConnection if scheme == "https" else http.client.HTTPConnection
    )
    connection = connection_type(host, port, timeout=timeout)
    rows: list[dict] = []
    native_ids: set[str] = set()
    last_time = start_ms
    try:
        for _ in range(_MAX_PAGES):
            page = _fetch_page(connection, path, token, params)
            complete = len(page) < params["max"]
            if rows:
                if not page or page[0] != rows[-1]:
                    raise KeycloakAuditError("Keycloak audit page boundary changed")
                page = page[1:]
                if strict_time_boundary and page and page[0].get("time") == last_time:
                    raise KeycloakAuditError("Keycloak audit timestamp tie crosses a page boundary")
            for row in page:
                native_id = row.get("id")
                event_time = row.get("time")
                if not _is_identifier(native_id):
                    raise KeycloakAuditError("Keycloak audit row lacks a native ID")
                if native_id in native_ids:
                    raise KeycloakAuditError("Duplicate Keycloak audit native ID")
                if not _is_timestamp(event_time) or not last_time <= event_time <= end_ms:
                    raise KeycloakAuditError("Keycloak audit row is out of order or outside window")
                if row.get("resourceType") not in resource_types:
                    raise KeycloakAuditError("Keycloak audit row is outside resource scope")
                native_ids.add(native_id)
                rows.append(row)
                last_time = event_time
            if complete:
                return rows
            params.update(first=len(rows) - 1, max=page_size + 1)
    finally:
        connection.close()
    raise KeycloakAuditError("Keycloak audit window exceeds the page limit")


def project_admin_event(raw: dict, expected_realm_id: str) -> tuple[str, list[dict]]:
    """Project a single native record into zero or more user role changes."""
    if not isinstance(raw, dict) or not _is_identifier(expected_realm_id):
        return "unmapped", []
    if raw.get("realmId") != expected_realm_id or raw.get("resourceType") != _RESOURCE_TYPE:
        return "unmapped", []
    if raw.get("error") is not None:
        return "failed", []
    native_id, event_time = raw.get("id"), raw.get("time")
    path, auth = raw.get("resourcePath"), raw.get("authDetails")
    operation = raw.get("operationType")
    if (
        not _is_identifier(native_id)
        or not _is_timestamp(event_time)
        or not isinstance(path, str)
        or not isinstance(auth, dict)
        or not _is_identifier(auth.get("userId"))
        or operation not in ("CREATE", "DELETE")
    ):
        return "unmapped", []
    subject_match = _USER_ROLE_PATH.fullmatch(path)
    representation = raw.get("representation")
    if subject_match is None or not isinstance(representation, str):
        return "unmapped", []
    try:
        roles = json.loads(representation)
    except (ValueError, RecursionError):
        return "unmapped", []
    if not isinstance(roles, list) or not roles:
        return "unmapped", []

    role_ids: set[str] = set()
    events = []
    for role in roles:
        if not isinstance(role, dict):
            return "unmapped", []
        role_id, role_name = role.get("id"), role.get("name")
        if not _is_identifier(role_id) or not _is_identifier(role_name) or role_id in role_ids:
            return "unmapped", []
        if role.get("clientRole", False) is not False:
            return "unmapped", []
        role_ids.add(role_id)
        identity = json.dumps([native_id, role_id], separators=(",", ":")).encode("ascii")
        events.append(
            {
                "uid": f"kc:{hashlib.sha256(identity).hexdigest()}",
                "native_id": native_id,
                "actor": auth["userId"],
                "subject": subject_match[1],
                "object": role_id,
                "role_name": role_name,
                "time_ms": event_time,
                "operation": "grant" if operation == "CREATE" else "revoke",
            }
        )
    return "mapped", events
