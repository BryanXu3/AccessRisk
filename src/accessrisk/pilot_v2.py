"""Serve the isolated authenticated V2 access case workbench on loopback."""

import argparse
import json
import os
import re
import ssl
from http import HTTPStatus
from http.cookies import CookieError, SimpleCookie
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from urllib.parse import parse_qs, urlsplit

from .access_stream_store import (
    ACCESS_ID,
    AccessStreamStore,
    StreamConflict,
    StreamIncomplete,
    StreamNotFound,
    StreamUnavailable,
)
from .pilot_identity import (
    SESSION_KEY,
    IdentityUnavailable,
    LoginRejected,
    PilotIdentity,
)
from .replay_server import _unique_object
from .v3_alignment import load_json, snapshot_view

ROOT = Path(__file__).resolve().parents[2]
SESSION = "ar_v2_session"
FLOW = "ar_v2_flow"
LANDING = "ar_v3_landing"
FILTERS = {"offset", "state", "classification"}
STATIC = {
    "/": ("pilot-v2.html", "text/html; charset=utf-8"),
    "/assets/pilot-v2.css": ("pilot-v2.css", "text/css; charset=utf-8"),
    "/assets/pilot-v2.js": ("pilot-v2.js", "text/javascript; charset=utf-8"),
}
V3_STATIC = {
    "/v3": ("pilot-v3.html", "text/html; charset=utf-8"),
    "/assets/pilot-v3.css": ("pilot-v3.css", "text/css; charset=utf-8"),
    "/assets/pilot-v3.js": ("pilot-v3.js", "text/javascript; charset=utf-8"),
}
ROUTE = re.compile(
    r"/api/tenants/(?P<tenant>[A-Za-z0-9_.:-]{1,96})/(?P<area>status|cases)"
    r"(?:/(?P<case>[A-Za-z0-9_.:-]{1,128})(?:/(?P<action>review|export))?)?"
)
V3_ROUTE = re.compile(
    r"/api/v3/tenants/([A-Za-z0-9_.:-]{1,96})(?:/cases/([A-Za-z0-9_.:-]{1,128}))?"
)


class RequestError(Exception):
    def __init__(self, status: HTTPStatus, message: str) -> None:
        self.status = status
        super().__init__(message)


class PilotV2Server(ThreadingHTTPServer):
    def __init__(
        self,
        identity: PilotIdentity,
        store: AccessStreamStore,
        web: Path,
        *,
        certificate: Path | None = None,
        key: Path | None = None,
        v3_report: Path | None = None,
    ) -> None:
        origin = urlsplit(identity.origin)
        if origin.hostname not in {"127.0.0.1", "localhost"} or origin.port is None:
            raise ValueError("Configure an explicit loopback workbench host and port.")
        secure = origin.scheme == "https"
        if bool(certificate) != secure or bool(key) != secure:
            raise ValueError("Specify both certificate and key for a HTTPS workbench.")
        tls = None
        if secure:
            tls = ssl.SSLContext(ssl.PROTOCOL_TLS_SERVER)
            tls.minimum_version = ssl.TLSVersion.TLSv1_2
            tls.load_cert_chain(certificate, key)
        self.identity = identity
        self.secure = secure
        self.authority = origin.netloc
        self.store = store
        self.v3_report = v3_report
        files = STATIC
        if v3_report:
            report = load_json(v3_report)
            snapshot_view(report, report["tenant"])
            files = STATIC | V3_STATIC
        self.static = {
            path: ((web / file).read_bytes(), mime) for path, (file, mime) in files.items()
        }
        super().__init__(("127.0.0.1", origin.port), PilotV2Handler)
        if tls:
            self.socket = tls.wrap_socket(
                self.socket, server_side=True, do_handshake_on_connect=False
            )


class PilotV2Handler(BaseHTTPRequestHandler):
    server: PilotV2Server

    def setup(self) -> None:
        self.request.settimeout(6)
        super().setup()

    def log_request(self, code="-", size="-") -> None:
        # OAuth callbacks contain a one-time authorization code in the URL.
        self.log_message("Pilot request status %s", code)

    def _response(
        self,
        status: HTTPStatus,
        body: bytes = b"",
        mime: str = "text/plain; charset=utf-8",
        extra: tuple = (),
    ) -> None:
        self.send_response(status)
        self.send_header("Content-Type", mime)
        self.send_header("Content-Length", str(len(body)))
        self.send_header("Cache-Control", "no-store")
        self.send_header("Referrer-Policy", "no-referrer")
        self.send_header("X-Content-Type-Options", "nosniff")
        self.send_header("X-Frame-Options", "DENY")
        self.send_header(
            "Content-Security-Policy",
            "default-src 'none'; script-src 'self'; style-src 'self'; connect-src 'self'; "
            "img-src 'self' data:; font-src 'self'; base-uri 'none'; frame-ancestors 'none'; "
            "form-action 'self'",
        )
        for name, value in extra:
            self.send_header(name, value)
        self.end_headers()
        if body:
            self.wfile.write(body)

    def _json(self, data: dict, status: HTTPStatus = HTTPStatus.OK, extra: tuple = ()) -> None:
        self._response(
            status,
            json.dumps(data, ensure_ascii=False).encode(),
            "application/json; charset=utf-8",
            extra,
        )

    def _cookie(self, name: str) -> str | None:
        fields = self.headers.get_all("Cookie", [])
        if len(fields) != 1 or len(fields[0]) > 4096:
            return None
        cookies = SimpleCookie()
        try:
            cookies.load(fields[0])
        except CookieError:
            return None
        value = cookies[name].value if name in cookies else None
        if name == LANDING:
            return value if value == "v3" else None
        return value if value and SESSION_KEY.fullmatch(value) else None

    def _set_cookie(self, name: str, value: str, seconds: int) -> tuple[str, str]:
        path = "/auth" if name in (FLOW, LANDING) else "/"
        attrs = f"{name}={value}; Max-Age={seconds}; Path={path}; HttpOnly; SameSite=Lax"
        return "Set-Cookie", attrs + ("; Secure" if self.server.secure else "")

    def _guard(self) -> None:
        hosts = self.headers.get_all("Host", [])
        origins = self.headers.get_all("Origin", [])
        if hosts != [self.server.authority] or (
            origins != [self.server.identity.origin] and (origins or self.command == "POST")
        ):
            raise RequestError(HTTPStatus.FORBIDDEN, "Use the configured workbench origin.")

    def _parameters(self, expected_fields: set[str]) -> dict:
        widths = self.headers.get_all("Content-Length", [])
        if (
            self.headers.get_all("Transfer-Encoding", [])
            or self.headers.get_all("Content-Type", [])
            not in (
                ["application/json"],
                ["application/json; charset=utf-8"],
            )
            or len(widths) != 1
            or not re.fullmatch(r"[0-9]{1,4}", widths[0])
            or not 0 < int(widths[0]) <= 4096
        ):
            raise ValueError("Send one JSON body of up to 4096 bytes.")
        length = int(widths[0])
        body = self.rfile.read(length)
        if len(body) != length:
            raise ValueError("Incomplete JSON body.")
        result = json.loads(body.decode("utf-8"), object_pairs_hook=_unique_object)
        if not isinstance(result, dict) or result.keys() != expected_fields:
            raise ValueError("Unexpected JSON fields.")
        return result

    def _login(self, query: str) -> None:
        if query and (query != "next=v3" or self.server.v3_report is None):
            raise ValueError("Invalid login destination.")
        flow, redirect = self.server.identity.begin(self._cookie(FLOW))
        self._response(
            HTTPStatus.SEE_OTHER,
            extra=(
                ("Location", redirect),
                self._set_cookie(LANDING, "v3" if query else "", 300 if query else 0),
                self._set_cookie(FLOW, flow, 300),
            ),
        )

    def _callback(self, query: str) -> None:
        flow = self._cookie(FLOW)
        clear = (self._set_cookie(FLOW, "", 0), self._set_cookie(LANDING, "", 0))
        target = "/v3" if self._cookie(LANDING) and self.server.v3_report else "/"
        try:
            fields = self._query(
                query, {"state", "code", "iss", "session_state", "error", "error_description"}
            )
            if "error" in fields or not {"code", "state"}.issubset(fields):
                raise LoginRejected("Login could not be completed.")
            key, seconds = self.server.identity.finish(
                flow, fields["state"], fields["code"], fields.get("iss"), self._cookie(SESSION)
            )
        except (LoginRejected, ValueError):
            self.server.identity.cancel(flow)
            self._response(
                HTTPStatus.SEE_OTHER, extra=(("Location", target + "?login=failed"), *clear)
            )
        else:
            self._response(
                HTTPStatus.SEE_OTHER,
                extra=(("Location", target), *clear, self._set_cookie(SESSION, key, seconds)),
            )

    @staticmethod
    def _query(query: str, fields: set[str]) -> dict[str, str]:
        if not query:
            return {}
        values = parse_qs(query, strict_parsing=True, max_num_fields=len(fields))
        if (
            len(values) != len(query.split("&"))
            or not values.keys() <= fields
            or any(len(value) != 1 for value in values.values())
        ):
            raise ValueError("Invalid request parameters.")
        return {key: value[0] for key, value in values.items()}

    def _tenant(self, route: re.Match, query: str) -> None:
        operator = self.server.identity.resolve(self._cookie(SESSION))
        if not operator:
            raise RequestError(HTTPStatus.UNAUTHORIZED, "Sign in to open the workbench.")
        tenant, area, case_id, action = route.groups()
        role = operator.tenants.get(tenant)
        if not role:
            raise RequestError(HTTPStatus.NOT_FOUND, "Tenant or case is unavailable.")
        if (
            (area == "status" and case_id)
            or (action == "review" and self.command != "POST")
            or (self.command == "POST" and action != "review")
        ):
            raise RequestError(HTTPStatus.NOT_FOUND, "This endpoint is unavailable.")
        if action in ("review", "export") and role != "reviewer":
            raise RequestError(HTTPStatus.FORBIDDEN, "Reviewer permission is required.")
        if query and (area != "cases" or case_id):
            raise ValueError("Unexpected request parameters.")
        store = self.server.store
        if area == "status":
            self._json(store.status(tenant))
        elif not case_id:
            fields = self._query(query, FILTERS)
            offset = fields.get("offset", "0")
            if not re.fullmatch(r"[0-9]{1,6}", offset):
                raise ValueError("Invalid case queue offset.")
            self._json(
                store.list_cases(
                    tenant,
                    offset=int(offset),
                    state=fields.get("state"),
                    classification=fields.get("classification"),
                )
            )
        elif not ACCESS_ID.fullmatch(case_id):
            raise ValueError("Invalid case identifier.")
        elif action == "review":
            fields = self._parameters({"revision", "review_version", "state", "note"})
            self._json(
                store.save_review(
                    tenant,
                    case_id,
                    fields["revision"],
                    fields["review_version"],
                    fields["state"],
                    fields["note"],
                    actor=operator.subject,
                )
            )
        elif action == "export":
            if self.headers.get_all("Sec-Fetch-Site", []) not in ([], ["same-origin"]):
                raise RequestError(HTTPStatus.FORBIDDEN, "Export from the workbench.")
            filename = "access-case-" + case_id.replace(":", "_") + ".json"
            response = store.export_case(tenant, case_id, operator.subject)
            self._json(
                response, extra=(("Content-Disposition", f'attachment; filename="{filename}"'),)
            )
        else:
            self._json(store.detail(tenant, case_id))

    def _v3(self, route: re.Match, query: str) -> None:
        if self.server.v3_report is None:
            raise RequestError(HTTPStatus.NOT_FOUND, "V3 evidence is unavailable.")
        if self.command != "GET" or query:
            raise RequestError(HTTPStatus.BAD_REQUEST, "V3 accepts read requests only.")
        operator = self.server.identity.resolve(self._cookie(SESSION))
        if not operator:
            raise RequestError(HTTPStatus.UNAUTHORIZED, "Sign in to open the workbench.")
        tenant, case_id = route.groups()
        if tenant not in operator.tenants:
            raise RequestError(HTTPStatus.NOT_FOUND, "Tenant or case is unavailable.")
        try:
            report = load_json(self.server.v3_report)
            result = snapshot_view(report, tenant, case_id)
        except KeyError as error:
            if case_id is not None and error.args == (case_id,):
                raise RequestError(HTTPStatus.NOT_FOUND, "Tenant or case is unavailable.") from None
            raise StreamUnavailable from error
        except (OSError, ValueError, TypeError) as error:
            raise StreamUnavailable from error
        self._json(result)

    def _dispatch(self) -> None:
        try:
            self._guard()
            path, _, query = self.path.partition("?")
            if len(query) > 4096:
                raise ValueError("Request query exceeds its limit.")
            if self.command == "GET":
                if path in self.server.static and (
                    not query or (path in ("/", "/v3") and query == "login=failed")
                ):
                    body, mime = self.server.static[path]
                    self._response(HTTPStatus.OK, body, mime)
                    return
                if not query and path == "/healthz":
                    self._json({"status": "ok"})
                    return
                if path == "/auth/login":
                    self._login(query)
                    return
                if path == "/auth/callback":
                    self._callback(query)
                    return
                if not query and path == "/api/session":
                    operator = self.server.identity.resolve(self._cookie(SESSION))
                    self._json(operator.public() if operator else {"authenticated": False})
                    return
            elif not query and path == "/auth/logout":
                self._parameters(set())
                self.server.identity.logout(self._cookie(SESSION))
                self._json({"authenticated": False}, extra=(self._set_cookie(SESSION, "", 0),))
                return
            if v3_route := V3_ROUTE.fullmatch(path):
                self._v3(v3_route, query)
                return
            route = ROUTE.fullmatch(path)
            if route is None:
                raise RequestError(HTTPStatus.NOT_FOUND, "This endpoint is unavailable.")
            self._tenant(route, query)
        except RequestError as error:
            self._json({"error": str(error)}, error.status)
        except (ValueError, RecursionError):
            self._json({"error": "Invalid workbench request."}, HTTPStatus.BAD_REQUEST)
        except StreamNotFound:
            self._json({"error": "Tenant or case is unavailable."}, HTTPStatus.NOT_FOUND)
        except StreamConflict:
            self._json(
                {"error": "Case or evidence changed. Refresh before saving."}, HTTPStatus.CONFLICT
            )
        except StreamIncomplete:
            self._json(
                {"error": "Investigation coverage is incomplete."}, HTTPStatus.UNPROCESSABLE_ENTITY
            )
        except (IdentityUnavailable, StreamUnavailable):
            self._json(
                {"error": "A pilot dependency is unavailable."}, HTTPStatus.SERVICE_UNAVAILABLE
            )
        except (ConnectionError, TimeoutError):
            self.close_connection = True

    def do_GET(self) -> None:
        self._dispatch()

    def do_POST(self) -> None:
        self._dispatch()


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--config", type=Path, required=True)
    parser.add_argument("--state", type=Path, required=True)
    parser.add_argument("--certificate", type=Path)
    parser.add_argument("--key", type=Path)
    parser.add_argument("--v3-report", type=Path)
    args = parser.parse_args()
    try:
        cfg = json.loads(args.config.read_bytes(), object_pairs_hook=_unique_object)
        identity = PilotIdentity(cfg, os.environ.get("ACCESSRISK_V2_OIDC_SECRET", ""))
        with PilotV2Server(
            identity,
            AccessStreamStore(args.state),
            ROOT / "web",
            certificate=args.certificate,
            key=args.key,
            v3_report=args.v3_report,
        ) as server:
            print(f"V2 workbench: {identity.origin}/", flush=True)
            server.serve_forever()
    except KeyboardInterrupt:
        pass
    except (ValueError, OSError, TypeError, KeyError) as error:
        parser.exit(2, f"V2 workbench stopped: {error}\n")


if __name__ == "__main__":
    main()
