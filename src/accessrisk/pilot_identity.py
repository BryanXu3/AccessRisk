"""Keycloak authorization-code login and tenant grants for the V2 pilot."""

import base64
import hashlib
import hmac
import json
import re
import secrets
import time
from dataclasses import dataclass
from http.client import HTTPConnection, HTTPException, HTTPSConnection
from threading import BoundedSemaphore, Lock
from urllib.parse import urlencode, urlsplit

TENANT = re.compile(r"[A-Za-z0-9_.:-]{1,96}")
SUBJECT = re.compile(r"[A-Za-z0-9_.:-]{1,192}")
SESSION_KEY = re.compile(r"[A-Za-z0-9_-]{43}")
_FLOW_TTL = 300
_SESSION_LIMIT = 512
_IDENTITY_RESPONSE_LIMIT = 256 * 1024


class LoginRejected(Exception):
    """The flow, token, or local tenant grants could not establish a session."""


class IdentityUnavailable(Exception):
    """The configured identity service could not be queried safely."""


@dataclass(frozen=True)
class Operator:
    subject: str
    name: str
    tenants: dict[str, str]

    def public(self) -> dict:
        return {
            "authenticated": True,
            "user": self.name,
            "tenants": [
                {"tenant": key, "role": role} for key, role in sorted(self.tenants.items())
            ],
        }


@dataclass(frozen=True)
class Session:
    operator: Operator
    token: str
    expires: float


def endpoint(value: str, *, origin: bool = False) -> str:
    if not isinstance(value, str) or any(char.isspace() for char in value):
        raise ValueError("Use a fixed HTTPS identity endpoint or loopback HTTP.")
    try:
        parsed = urlsplit(value)
        port = parsed.port
    except ValueError:
        raise ValueError("Invalid identity or workbench endpoint.") from None
    if (
        not parsed.hostname
        or parsed.username is not None
        or parsed.password is not None
        or parsed.query
        or parsed.fragment
        or (origin and parsed.path)
        or (not origin and (not parsed.path or value.endswith("/")))
        or port == 0
        or (
            parsed.scheme != "https"
            and not (parsed.scheme == "http" and parsed.hostname in {"127.0.0.1", "localhost"})
        )
    ):
        raise ValueError("Use a fixed HTTPS endpoint or loopback HTTP.")
    return value


def load_operators(grants: object) -> dict[str, Operator]:
    if not isinstance(grants, dict) or not grants or len(grants) > _SESSION_LIMIT:
        raise ValueError("Configure at least one operator subject.")
    operators = {}
    for subject, entry in grants.items():
        if not isinstance(subject, str) or not SUBJECT.fullmatch(subject):
            raise ValueError("Invalid operator subject.")
        if not isinstance(entry, dict) or entry.keys() != {"name", "tenants"}:
            raise ValueError("Configure an operator name and tenant grants.")
        name = entry["name"]
        tenants = entry["tenants"]
        if (
            not isinstance(name, str)
            or not name.strip()
            or len(name) > 80
            or not name.isprintable()
            or not isinstance(tenants, dict)
            or not tenants
            or len(tenants) > 32
        ):
            raise ValueError("Invalid operator name or tenant grants.")
        for tenant, role in tenants.items():
            if not isinstance(tenant, str) or not TENANT.fullmatch(tenant):
                raise ValueError("Invalid tenant grant.")
            if role not in ("viewer", "reviewer"):
                raise ValueError("Pilot roles are viewer and reviewer.")
        operators[subject] = Operator(subject, name, dict(tenants))
    return operators


class PilotIdentity:
    def __init__(self, config: dict, secret: str) -> None:
        fields = {"issuer", "origin", "client_id", "audience", "operators"}
        if not isinstance(config, dict) or config.keys() != fields:
            raise ValueError("Specify issuer, origin, client_id, audience and operators.")
        self.issuer = endpoint(config["issuer"])
        self.origin = endpoint(config["origin"], origin=True)
        self.client_id = config["client_id"]
        self.audience = config["audience"]
        if any(
            not isinstance(value, str) or not SUBJECT.fullmatch(value)
            for value in (self.client_id, self.audience)
        ):
            raise ValueError("Invalid Keycloak client or audience.")
        if not secret or len(secret) > 4096:
            raise ValueError("Supply the confidential client secret in ACCESSRISK_V2_OIDC_SECRET.")
        self._secret = secret
        self.callback = self.origin + "/auth/callback"
        self.operators = load_operators(config["operators"])
        self._pending: dict[str, tuple[float, str, str]] = {}
        self._sessions: dict[str, Session] = {}
        self._lock = Lock()
        self._upstream = BoundedSemaphore(8)

    def _request(self, suffix: str, fields: dict) -> dict:
        parsed = urlsplit(self.issuer)
        if not self._upstream.acquire(timeout=1):
            raise IdentityUnavailable("Identity service is busy.")
        client = None
        try:
            connection = HTTPSConnection if parsed.scheme == "https" else HTTPConnection
            client = connection(parsed.hostname, port=parsed.port, timeout=4)
            # Fixed issuer host and endpoints. http.client does not follow redirects.
            client.request(
                "POST",
                parsed.path + "/protocol/openid-connect/" + suffix,
                urlencode(fields | {"client_id": self.client_id, "client_secret": self._secret}),
                {"Content-Type": "application/x-www-form-urlencoded", "Accept": "application/json"},
            )
            with client.getresponse() as response:
                if response.status in (400, 401) and suffix == "token":
                    raise LoginRejected("Login could not be completed.")
                if response.status != 200:
                    raise IdentityUnavailable("Identity service did not return usable data.")
                raw = response.read(_IDENTITY_RESPONSE_LIMIT + 1)
                if len(raw) > _IDENTITY_RESPONSE_LIMIT:
                    raise IdentityUnavailable("Identity response exceeds its limit.")
                result = json.loads(raw)
                if not isinstance(result, dict):
                    raise IdentityUnavailable("Invalid identity service response.")
                return result
        except (OSError, HTTPException, ValueError, RecursionError):
            raise IdentityUnavailable("Identity service did not return usable data.") from None
        finally:
            if client:
                client.close()
            self._upstream.release()

    def _reap(self, now: float) -> None:
        self._pending = {key: flow for key, flow in self._pending.items() if flow[0] > now}
        self._sessions = {key: item for key, item in self._sessions.items() if item.expires > now}

    def begin(self, previous_flow: str | None) -> tuple[str, str]:
        flow = secrets.token_urlsafe(32)
        state = secrets.token_urlsafe(32)
        verifier = secrets.token_urlsafe(64)
        challenge = base64.urlsafe_b64encode(hashlib.sha256(verifier.encode()).digest())
        now = time.time()
        with self._lock:
            self._reap(now)
            self._pending.pop(previous_flow, None)
            if len(self._pending) >= _SESSION_LIMIT:
                raise IdentityUnavailable("Too many login requests.")
            self._pending[flow] = (now + _FLOW_TTL, state, verifier)
        return flow, self.issuer + "/protocol/openid-connect/auth?" + urlencode(
            {
                "response_type": "code",
                "client_id": self.client_id,
                "redirect_uri": self.callback,
                "scope": "openid",
                "state": state,
                "code_challenge": challenge.rstrip(b"=").decode(),
                "code_challenge_method": "S256",
                "prompt": "login",
            }
        )

    def cancel(self, flow: str | None) -> None:
        with self._lock:
            self._pending.pop(flow, None)

    def finish(
        self, flow: str | None, state: str, code: str, issuer: str | None, previous: str | None
    ) -> tuple[str, int]:
        now = time.time()
        with self._lock:
            self._reap(now)
            pending = self._pending.pop(flow, None)
        if (
            pending is None
            or not SESSION_KEY.fullmatch(state)
            or not hmac.compare_digest(state, pending[1])
            or not 1 <= len(code) <= 2048
            or (issuer is not None and issuer != self.issuer)
        ):
            raise LoginRejected("Login could not be completed.")
        result = self._request(
            "token",
            {
                "grant_type": "authorization_code",
                "redirect_uri": self.callback,
                "code": code,
                "code_verifier": pending[2],
            },
        )
        token = result.get("access_token")
        if (
            not isinstance(token, str)
            or not 1 <= len(token) <= 32_768
            or str(result.get("token_type", "")).lower() != "bearer"
        ):
            raise LoginRejected("Login did not return a usable access token.")
        operator, expires = self._validate_token(token)
        key = secrets.token_urlsafe(32)
        with self._lock:
            self._reap(time.time())
            self._sessions.pop(previous, None)
            if len(self._sessions) >= _SESSION_LIMIT:
                raise IdentityUnavailable("Too many active workbench sessions.")
            self._sessions[key] = Session(operator, token, expires)
        return key, max(1, int(expires - time.time()))

    def _validate_token(self, token: str) -> tuple[Operator, float]:
        data = self._request(
            "token/introspect", {"token": token, "token_type_hint": "access_token"}
        )
        audience = data.get("aud")
        subject = data.get("sub")
        expires = data.get("exp")
        now = time.time()
        valid_audience = audience == self.audience or (
            isinstance(audience, list) and self.audience in audience
        )
        if (
            data.get("active") is not True
            or not valid_audience
            or data.get("iss") != self.issuer
            or data.get("azp") != self.client_id
            or not isinstance(subject, str)
            or subject not in self.operators
            or type(expires) is not int
            or expires <= now
        ):
            raise LoginRejected("The session has no valid workbench identity.")
        return self.operators[subject], min(expires, now + 900)

    def resolve(self, key: str | None) -> Operator | None:
        if not key:
            return None
        with self._lock:
            self._reap(time.time())
            session = self._sessions.get(key)
        if not session:
            return None
        try:
            operator, _ = self._validate_token(session.token)
            if operator.subject != session.operator.subject:
                raise LoginRejected("Session identity changed.")
        except LoginRejected:
            self.logout(key)
            return None
        # Prevent an in-flight introspection from reviving a locally closed session.
        with self._lock:
            if self._sessions.get(key) is not session or session.expires <= time.time():
                return None
        return operator

    def logout(self, key: str | None) -> None:
        with self._lock:
            self._sessions.pop(key, None)
