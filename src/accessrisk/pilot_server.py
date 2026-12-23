"""Receive a scoped OTLP/HTTP JSON stream of OCSF user-role audit events."""

import argparse
import hmac
import json
import os
import re
from datetime import UTC, datetime, timedelta
from http import HTTPStatus
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from threading import BoundedSemaphore

from .pilot_store import PilotConflict, PilotStore, PilotUnavailable, validate_baseline

MAX_BODY = 512 * 1024
MAX_BATCH = 256
PILOT_DIR = Path("runs/enterprise-pilot")
PILOT_TENANT = "pilot-demo"
EPOCH = datetime(1970, 1, 1, tzinfo=UTC)
OPERATIONS = {16: "grant", 17: "revoke"}
TOKEN_ENV = "ACCESSRISK_PILOT_TOKEN"
ID = re.compile(r"[\w:.-]{1,96}", re.ASCII)


def _unique(pairs: list[tuple[str, object]]) -> dict:
    output = {}
    for key, value in pairs:
        if key in output:
            raise ValueError("Duplicate JSON field")
        output[key] = value
    return output


def _object(value: object) -> dict:
    if not isinstance(value, dict):
        raise TypeError("Expected an object")
    return value


def _array(value: object) -> list:
    if not isinstance(value, list):
        raise TypeError("Expected a list")
    return value


def _identifier(value: object) -> str:
    if not isinstance(value, str) or not ID.fullmatch(value):
        raise ValueError("Invalid pilot identifier")
    return value


def _audit_event(ocsf: dict) -> dict:
    """Project supported successful user role changes without raw context."""
    activity = ocsf.get("activity_id")
    if (
        type(ocsf.get("class_uid")) is not int
        or ocsf["class_uid"] != 3007
        or type(activity) is not int
        or activity not in OPERATIONS
        or type(ocsf.get("status_id")) is not int
        or ocsf["status_id"] != 1
    ):
        raise ValueError("This dedicated pipeline accepts successful OCSF user role changes.")
    time = ocsf.get("time")
    if type(time) is not int or not 0 < time < 4_102_444_800_000:
        raise ValueError("Expected OCSF epoch milliseconds inside the supported time range")
    roles = _array(ocsf.get("iam_roles"))
    if len(roles) != 1:
        raise ValueError("Use one role per audit event in the pilot source projection")
    return {
        "uid": _identifier(_object(ocsf.get("metadata")).get("uid")),
        "occurred_at": (EPOCH + timedelta(milliseconds=time)).isoformat(timespec="milliseconds"),
        "subject": _identifier(_object(ocsf.get("user")).get("uid")),
        "object": _identifier(_object(roles[0]).get("uid")),
        "operation": OPERATIONS[activity],
    }


def parse_otlp(body: bytes) -> list[dict]:
    envelope = _object(json.loads(body, object_pairs_hook=_unique))
    events = []
    for resource in _array(envelope.get("resourceLogs", [])):
        for scope in _array(_object(resource).get("scopeLogs", [])):
            for record in _array(_object(scope).get("logRecords", [])):
                if len(events) >= MAX_BATCH:
                    raise ValueError("The batch exceeds the pilot record limit")
                body_value = _object(_object(record).get("body")).get("stringValue")
                if not isinstance(body_value, str):
                    raise TypeError("Expected OCSF JSON in the log string body")
                ocsf = _object(json.loads(body_value, object_pairs_hook=_unique))
                events.append(_audit_event(ocsf))
    return events


class PilotServer(ThreadingHTTPServer):
    def __init__(self, port: int, *, state: Path, baseline: dict, token: str, source: str):
        if len(token) < 32 or not re.fullmatch(r"[A-Za-z0-9_-]+", token):
            raise ValueError(f"Set a random source token in {TOKEN_ENV}")
        self.tenant = _identifier(baseline.get("tenant"))
        self.source = _identifier(source)
        self.baseline = validate_baseline(self.tenant, baseline)
        self.authorization = ("Bearer " + token).encode("ascii")
        self.store = PilotStore(state)
        self.store.initialize()
        self.slots = BoundedSemaphore(2)
        super().__init__(("127.0.0.1", port), PilotHandler)


class PilotHandler(BaseHTTPRequestHandler):
    server: PilotServer

    def setup(self) -> None:
        self.request.settimeout(10)
        super().setup()

    def _respond(self, status: HTTPStatus, data: dict) -> None:
        body = json.dumps(data, separators=(",", ":")).encode()
        self.send_response(status)
        self.send_header("Content-Type", "application/json")
        self.send_header("Cache-Control", "no-store")
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        self.wfile.write(body)

    def _local(self) -> bool:
        port = self.server.server_port
        return self.headers.get_all("Host", []) in (
            [f"127.0.0.1:{port}"],
            [f"localhost:{port}"],
        ) and (not self.headers.get_all("Origin"))

    def do_GET(self) -> None:
        if not self._local():
            self._respond(HTTPStatus.FORBIDDEN, {"code": 7, "message": "Loopback collector only"})
        elif self.path == "/healthz":
            self._respond(HTTPStatus.OK, {"status": "ready"})
        else:
            self._respond(HTTPStatus.NOT_FOUND, {"code": 5, "message": "Unknown route"})

    def _read_body(self) -> bytes:
        lengths = self.headers.get_all("Content-Length", [])
        content_type = self.headers.get_all("Content-Type", [])
        if (
            self.headers.get_all("Transfer-Encoding")
            or self.headers.get_all("Content-Encoding")
            or len(content_type) != 1
            or self.headers.get_content_type() != "application/json"
            or len(lengths) != 1
            or not re.fullmatch(r"[0-9]{1,6}", lengths[0])
            or not 0 < int(lengths[0]) <= MAX_BODY
        ):
            raise ValueError("Expected bounded uncompressed OTLP/HTTP JSON")
        body = self.rfile.read(int(lengths[0]))
        if len(body) != int(lengths[0]):
            raise ValueError("Incomplete OTLP body")
        return body

    def do_POST(self) -> None:
        if not self._local():
            self._respond(HTTPStatus.FORBIDDEN, {"code": 7, "message": "Loopback collector only"})
            return
        if self.path != "/v1/logs":
            self._respond(HTTPStatus.NOT_FOUND, {"code": 5, "message": "Unknown logs route"})
            return
        auth = self.headers.get_all("Authorization", [])
        if len(auth) != 1 or not hmac.compare_digest(
            auth[0].encode("iso-8859-1"),
            self.server.authorization,
        ):
            self._respond(HTTPStatus.UNAUTHORIZED, {"code": 16, "message": "Invalid source token"})
            return
        if not self.server.slots.acquire(blocking=False):
            self._respond(HTTPStatus.TOO_MANY_REQUESTS, {"code": 8, "message": "Ingest busy"})
            return
        try:
            events = parse_otlp(self._read_body())
            if events:
                self.server.store.ingest(
                    tenant=self.server.tenant,
                    source=self.server.source,
                    events=events,
                    baseline=self.server.baseline,
                )
        except PilotConflict:
            self._respond(
                HTTPStatus.CONFLICT,
                {"code": 10, "message": "Event ID conflicts with stored receipt"},
            )
        except (TypeError, ValueError, RecursionError, TimeoutError):
            self._respond(
                HTTPStatus.BAD_REQUEST, {"code": 3, "message": "Unsupported pilot audit batch"}
            )
        except PilotUnavailable:
            self._respond(
                HTTPStatus.SERVICE_UNAVAILABLE, {"code": 14, "message": "Pilot store unavailable"}
            )
        else:
            # Acknowledge the OTLP request only after the store has committed.
            self._respond(HTTPStatus.OK, {})
        finally:
            self.server.slots.release()


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--port", type=int, default=18862)
    parser.add_argument("--state", type=Path, default=PILOT_DIR / "pilot.sqlite3")
    parser.add_argument("--config", type=Path, required=True)
    parser.add_argument("--source", default="collector-pilot")
    args = parser.parse_args()
    try:
        baseline = _object(json.loads(args.config.read_bytes(), object_pairs_hook=_unique))
        with PilotServer(
            args.port,
            state=args.state,
            baseline=baseline,
            token=os.environ.get(TOKEN_ENV, ""),
            source=args.source,
        ) as server:
            print(f"Pilot ingest: http://127.0.0.1:{server.server_port}/v1/logs", flush=True)
            server.serve_forever()
    except (OSError, TypeError, ValueError, PilotUnavailable) as exc:
        parser.exit(2, f"Could not start pilot: {exc}\n")
    except KeyboardInterrupt:
        return


if __name__ == "__main__":
    main()
