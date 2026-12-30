"""Serve local governance, evidence review and optional replay experiments on loopback."""

import argparse
import hashlib
import json
import re
from http import HTTPStatus
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from os import fstat
from pathlib import Path
from threading import BoundedSemaphore, Lock
from urllib.parse import parse_qs

from .access_stream import DEFAULT_STATE as ACCESS_STREAM_STATE
from .access_stream import DEFAULT_TENANT as ACCESS_STREAM_TENANT
from .access_stream_store import (
    ACCESS_ID,
    AccessStreamStore,
    StreamConflict,
    StreamIncomplete,
    StreamNotFound,
    StreamUnavailable,
)
from .anchor_evidence import AnchorStore
from .anchor_investigation import POLICIES, investigate_anchor
from .data_catalog import load_catalog, load_scale
from .iam_audit_investigation import investigate_iam_audit
from .iam_audit_store import DEFAULT_STATE as AUDIT_STATE
from .iam_audit_store import AuditStoreError, IamAuditStore
from .iam_map import IamMap, IamMapUnavailable
from .iam_review import CaseConflict, CaseEvidenceIncomplete, CaseNotFound
from .ollama_triage import DEFAULT_MODEL, OllamaChat
from .open_investigation import POLICIES as OPEN_POLICIES
from .open_investigation import investigate_open
from .pilot_server import PILOT_DIR, PILOT_TENANT
from .pilot_store import PilotStore, PilotUnavailable
from .queue_workspace import (
    LIMIT,
    QueueSelectionError,
    QueueUnavailable,
    QueueWorkspace,
    validate_day,
)
from .review_ledger import REVIEW_STATES, LedgerError, RecordNotFound, ReviewConflict, ReviewLedger
from .source_recheck import recheck_saved_record
from .temporal_report import access_evidence

MODELS = (DEFAULT_MODEL,)
REVIEW_ASSETS = {
    "/access-risk.svg": "image/svg+xml",
    "/governance.html": "text/html",
    "/schedule.html": "text/html",
    "/settle.html": "text/html",
    "/settle.js": "text/javascript",
    "/settle-data.js": "text/javascript",
    "/settle.css": "text/css",
    "/term.html": "text/html",
    "/queue.html": "text/html",
    "/blind.html": "text/html",
    "/blind.js": "text/javascript",
    "/blind-data.js": "text/javascript",
    "/blind.css": "text/css",
    "/split.html": "text/html",
    "/split.js": "text/javascript",
    "/split-data.js": "text/javascript",
    "/split.css": "text/css",
    "/term.js": "text/javascript",
    "/handoff-data.js": "text/javascript",
    "/term-evidence.js": "text/javascript",
    "/term.css": "text/css",
    "/pair.html": "text/html",
    "/pair.js": "text/javascript",
    "/pair-evidence.js": "text/javascript",
    "/pair.css": "text/css",
    "/odoo.html": "text/html",
    "/odoo.js": "text/javascript",
    "/odoo-evidence.js": "text/javascript",
    "/odoo.css": "text/css",
    "/governance.css": "text/css",
    "/governance.js": "text/javascript",
    "/governance-directory.js": "text/javascript",
    "/governance-directory.css": "text/css",
    "/governance-data.js": "text/javascript",
    "/governance-batch-data.js": "text/javascript",
    "/governance-batch.js": "text/javascript",
    "/governance-batch.css": "text/css",
    "/governance-joint.css": "text/css",
    "/governance-joint.js": "text/javascript",
    "/joint-model.js": "text/javascript",
    "/joint-data.js": "text/javascript",
    "/joint-commit-data.js": "text/javascript",
    "/joint-transfer-data.js": "text/javascript",
    "/joint-calendar-data.js": "text/javascript",
    "/governance-scale.css": "text/css",
    "/governance-scale.js": "text/javascript",
    "/governance-calendar.js": "text/javascript",
    "/governance-calendar.css": "text/css",
    "/governance-intake.js": "text/javascript",
    "/governance-intake.css": "text/css",
    "/governance-intake-data.js": "text/javascript",
    "/grant-acceptance-data.js": "text/javascript",
    "/grant-comparison-data.js": "text/javascript",
    "/governance-audit.js": "text/javascript",
    "/governance-transition.js": "text/javascript",
    "/governance-transition.css": "text/css",
    "/transition-readback.js": "text/javascript",
    "/transition-data.js": "text/javascript",
    "/transition-activity.js": "text/javascript",
    "/governance-audit.css": "text/css",
    "/governance-team.js": "text/javascript",
    "/governance-team.css": "text/css",
    "/governance-acceptance.js": "text/javascript",
    "/governance-acceptance.css": "text/css",
    "/governance-fields.js": "text/javascript",
    "/governance-fields.css": "text/css",
    "/field-trials-data.js": "text/javascript",
    "/row-trials-data.js": "text/javascript",
    "/case-pairing-data.js": "text/javascript",
    "/governance-pairing.js": "text/javascript",
    "/governance-pairing.css": "text/css",
    "/approval-queue-data.js": "text/javascript",
    "/governance-queue.js": "text/javascript",
    "/governance-queue.css": "text/css",
    "/influence-data.js": "text/javascript",
    "/governance-influence.js": "text/javascript",
    "/governance-influence.css": "text/css",
    "/shared-review-data.js": "text/javascript",
    "/governance-shared.js": "text/javascript",
    "/governance-shared.css": "text/css",
    "/purpose-review-data.js": "text/javascript",
    "/governance-purpose.js": "text/javascript",
    "/governance-purpose.css": "text/css",
    "/governance-public.js": "text/javascript",
    "/governance-public.css": "text/css",
    "/public-groups-data.js": "text/javascript",
    "/governance-changes.js": "text/javascript",
    "/governance-changes.css": "text/css",
    "/catalog-changes-data.js": "text/javascript",
    "/enterprise-map.css": "text/css",
    "/enterprise-map.js": "text/javascript",
    "/least-privilege-data.js": "text/javascript",
    "/pooled-data.js": "text/javascript",
    "/bounds.html": "text/html",
    "/bounds.css": "text/css",
    "/bounds.js": "text/javascript",
    "/bounds-data.js": "text/javascript",
    "/iam-replay-data.js": "text/javascript",
    "/review.html": "text/html",
    "/review.js": "text/javascript",
    "/review-data.js": "text/javascript",
    "/review.css": "text/css",
    "/drift-lab.html": "text/html",
    "/drift-lab.css": "text/css",
    "/drift-lab.js": "text/javascript",
    "/drift-lab-data.js": "text/javascript",
}
SNAPSHOT_ASSETS = {
    "/blind-data.js",
    "/governance-data.js",
    "/governance-batch-data.js",
    "/joint-data.js",
    "/joint-commit-data.js",
    "/joint-transfer-data.js",
    "/joint-calendar-data.js",
    "/governance-intake-data.js",
    "/grant-acceptance-data.js",
    "/grant-comparison-data.js",
    "/field-trials-data.js",
    "/row-trials-data.js",
    "/case-pairing-data.js",
    "/approval-queue-data.js",
    "/influence-data.js",
    "/shared-review-data.js",
    "/purpose-review-data.js",
    "/public-groups-data.js",
    "/catalog-changes-data.js",
    "/least-privilege-data.js",
    "/pooled-data.js",
    "/review-data.js",
    "/drift-lab-data.js",
    "/bounds-data.js",
    "/iam-replay-data.js",
}
REPLAY_LINKS = (
    ("/review.html", "v3", "V3 证据回放"),
    ("/drift-lab.html", "native", "权限时点实验"),
    ("/bounds.html", "alternate", "替代授权与时间误差"),
)
MAX_BODY_BYTES = 4096
PROJECT_ROOT = Path(__file__).resolve().parents[2]
_ENTITY_TAG = r'(?:W/)?"[\x21\x23-\x7e\x80-\xff]*"'


def _matches_etag(values: list[str], etag: str) -> bool:
    condition = ",".join(values).strip(" \t")
    if condition == "*":
        return True
    if not re.fullmatch(rf"(?:{_ENTITY_TAG})?(?:[ \t]*+,[ \t]*+(?:{_ENTITY_TAG})?)*", condition):
        return False
    return any(tag.removeprefix("W/") == etag for tag in re.findall(_ENTITY_TAG, condition))


def _unique_object(pairs: list[tuple[str, object]]) -> dict:
    result = {}
    for name, value in pairs:
        if name in result:
            raise ValueError("Duplicate JSON field.")
        result[name] = value
    return result


class ReplayServer(ThreadingHTTPServer):
    # The governance shell alone requests nine assets before loading a study.
    # Pending connections are distinct from the limits on active review work.
    request_queue_size = 32

    def __init__(
        self,
        port: int,
        *,
        root: Path = PROJECT_ROOT,
        pilot_state: Path | None = None,
        audit_state: Path | None = None,
        access_stream_state: Path | None = None,
        access_stream_tenant: str = ACCESS_STREAM_TENANT,
    ):
        self.project_root = root
        self.page = root / "web/index.html"
        self.raw_dir = root / "data/raw"
        self.queue_workspace = QueueWorkspace(root)
        self.ledger = ReviewLedger(root / "runs/workspace/reviews.sqlite3")
        self.iam_map = IamMap(root)
        self.map_slots = BoundedSemaphore(2)
        self.bounds_slots = BoundedSemaphore(2)
        self.governance_slots = BoundedSemaphore(3)
        self.pilot = PilotStore(pilot_state or root / PILOT_DIR / "pilot.sqlite3")
        self.pilot_slots = BoundedSemaphore(2)
        self.audit = IamAuditStore(audit_state or root / AUDIT_STATE)
        self.audit.prepare_cases()
        self.access_stream = AccessStreamStore(access_stream_state or root / ACCESS_STREAM_STATE)
        self.access_stream_tenant = access_stream_tenant
        fixture_path = root / "results/triage-v5/cases.json"
        fixtures = json.loads(fixture_path.read_bytes()) if fixture_path.is_file() else []
        self.fixtures = {fixture["id"]: fixture for fixture in fixtures}
        if (fixture_path.is_file() and not fixtures) or len(self.fixtures) != len(fixtures):
            raise ValueError("The frozen case list is empty or contains duplicate IDs.")
        open_path = root / "results/open-goal-v1/cases.json"
        open_cases = json.loads(open_path.read_bytes()) if open_path.is_file() else []
        self.open_cases = {case["id"]: case for case in open_cases}
        if len(self.open_cases) != len(open_cases):
            raise ValueError("The open investigation case list contains duplicate IDs.")
        self.replay_lock = Lock()
        super().__init__(("127.0.0.1", port), ReplayHandler)


class ReplayHandler(BaseHTTPRequestHandler):
    server: ReplayServer

    def setup(self) -> None:
        self.request.settimeout(5)
        super().setup()

    def _respond(
        self,
        status: HTTPStatus,
        body: bytes,
        content_type: str,
        *,
        etag: str | None = None,
        head_size: int | None = None,
    ) -> None:
        self.send_response(status)
        self.send_header("Content-Type", content_type)
        if status != HTTPStatus.NOT_MODIFIED:
            self.send_header("Content-Length", str(len(body) if head_size is None else head_size))
        self.send_header("Cache-Control", "no-cache" if etag else "no-store")
        if etag:
            self.send_header("ETag", etag)
        self.send_header("X-Content-Type-Options", "nosniff")
        self.end_headers()
        if self.command != "HEAD":
            self.wfile.write(body)

    def _json(self, status: HTTPStatus, body: dict) -> None:
        self._respond(
            status, json.dumps(body, ensure_ascii=False).encode(), "application/json; charset=utf-8"
        )

    def _error(self, status: HTTPStatus, message: str) -> None:
        self._json(status, {"error": message})

    def _is_local_request(self) -> bool:
        port = self.server.server_port
        authorities = {f"127.0.0.1:{port}", f"localhost:{port}"}
        if port == 80:
            authorities.update(("127.0.0.1", "localhost"))
        hosts = self.headers.get_all("Host", [])
        if len(hosts) != 1 or hosts[0].lower() not in authorities:
            self._error(HTTPStatus.FORBIDDEN, "Use the loopback replay address.")
            return False
        origins = self.headers.get_all("Origin", [])
        authority = hosts[0].lower().removesuffix(":80") if port == 80 else hosts[0].lower()
        if origins and origins != [f"http://{authority}"]:
            self._error(HTTPStatus.FORBIDDEN, "Requests must come from the replay page origin.")
            return False
        return True

    def do_HEAD(self) -> None:
        # Use the same origin rules, route allowlist and error responses as GET.
        self.do_GET()

    def do_GET(self) -> None:
        if not self._is_local_request():
            return
        if self.path == "/api/status":
            self._json(HTTPStatus.OK, {"mode": "live", "models": MODELS})
        elif self.path == "/api/governance/status":
            self._governance()
        elif self.path == "/api/pilot":
            self._get_pilot()
        elif self.path == "/api/iam-audit":
            try:
                self._json(HTTPStatus.OK, self.server.audit.snapshot())
            except AuditStoreError:
                self._error(
                    HTTPStatus.SERVICE_UNAVAILABLE, "The local IAM audit store is unavailable."
                )
        elif self.path == "/api/iam-cases" or self.path.partition("?")[0] == "/api/iam-case":
            self._get_iam_case()
        elif self.path == "/api/access-evidence":
            try:
                self._json(HTTPStatus.OK, access_evidence(self.server.project_root))
            except (OSError, ValueError, TypeError, KeyError):
                self._error(HTTPStatus.SERVICE_UNAVAILABLE, "Temporal evidence is unavailable.")
        elif self.path.partition("?")[0] in ("/api/access-stream", "/api/access-stream/case"):
            self._get_access_stream()
        elif self.path == "/api/queue/days" or self.path.partition("?")[0] == "/api/queue":
            self._get_queue()
        elif self.path.partition("?")[0] in ("/api/investigations", "/api/investigation"):
            self._get_investigations()
        elif self.path.partition("?")[0] in (
            "/api/data-map",
            "/api/data-map/entities",
            "/api/data-map/entity",
            "/api/data-map/edge",
        ):
            self._get_data_map()
        elif self.path in REVIEW_ASSETS:
            if self.path in SNAPSHOT_ASSETS:
                self._get_snapshot_asset()
                return
            try:
                asset = (self.server.page.parent / self.path[1:]).read_bytes()
            except OSError:
                self._error(HTTPStatus.NOT_FOUND, "Review asset unavailable.")
                return
            self._respond(HTTPStatus.OK, asset, REVIEW_ASSETS[self.path] + "; charset=utf-8")
        elif self.path in ("/", "/index.html"):
            try:
                page = self.server.page.read_bytes()
            except OSError:
                self._error(HTTPStatus.INTERNAL_SERVER_ERROR, "The replay page is unavailable.")
                return
            links = "".join(
                f'<a class="jump-link" href="{path}#{section}">'
                f'{label} <span aria-hidden="true">↗</span></a>'
                for path, section, label in REPLAY_LINKS
                if (self.server.page.parent / path[1:]).is_file()
            )
            marker = b'<div class="intro-meta">'
            page = page.replace(marker, marker + links.encode(), 1)
            self._respond(HTTPStatus.OK, page, "text/html; charset=utf-8")
        else:
            self._error(HTTPStatus.NOT_FOUND, "Unknown replay route.")

    def _get_snapshot_asset(self) -> None:
        try:
            with (self.server.page.parent / self.path[1:]).open("rb") as asset:
                metadata = fstat(asset.fileno())
                # Track same-size replacements even when the modification time is preserved.
                revision = (
                    f"{metadata.st_dev}-{metadata.st_ino}-{metadata.st_size}-"
                    f"{metadata.st_mtime_ns}-{metadata.st_ctime_ns}"
                )
                etag = f'"{hashlib.sha256(revision.encode()).hexdigest()}"'
                unchanged = _matches_etag(self.headers.get_all("If-None-Match", []), etag)
                body = b"" if unchanged or self.command == "HEAD" else asset.read()
        except OSError:
            self._error(HTTPStatus.NOT_FOUND, "Review asset unavailable.")
            return
        self._respond(
            HTTPStatus.NOT_MODIFIED if unchanged else HTTPStatus.OK,
            body,
            REVIEW_ASSETS[self.path] + "; charset=utf-8",
            etag=etag,
            head_size=metadata.st_size if self.command == "HEAD" else None,
        )

    def _get_pilot(self) -> None:
        if not self.server.pilot.path.is_file():
            self._json(HTTPStatus.OK, {"available": False})
            return
        if not self.server.pilot_slots.acquire(blocking=False):
            self._error(HTTPStatus.TOO_MANY_REQUESTS, "The pilot read slots are busy.")
            return
        try:
            snapshot = self.server.pilot.snapshot(PILOT_TENANT)
        except PilotUnavailable:
            self._error(HTTPStatus.SERVICE_UNAVAILABLE, "The local pilot evidence is unavailable.")
            return
        finally:
            self.server.pilot_slots.release()
        recent = snapshot["recent"]
        self._json(
            HTTPStatus.OK,
            {
                **snapshot,
                "available": True,
                "tenant": PILOT_TENANT,
                "policy_version": recent[0]["policy_version"] if recent else None,
            },
        )

    def _get_data_map(self) -> None:
        path, _, query = self.path.partition("?")
        if len(query) > 512:
            self._error(HTTPStatus.BAD_REQUEST, "Data map query is too long.")
            return
        if not self.server.map_slots.acquire(blocking=False):
            self._error(HTTPStatus.TOO_MANY_REQUESTS, "The two map query slots are busy.")
            return
        try:
            params = parse_qs(
                query,
                keep_blank_values=True,
                strict_parsing=True,
                max_num_fields=3 if path == "/api/data-map/edge" else 2,
            )
            if any(len(values) != 1 for values in params.values()):
                raise ValueError("Supply each data map query parameter once.")
            if path == "/api/data-map":
                if params:
                    raise ValueError("The overview takes no query parameters.")
                try:
                    iam = self.server.iam_map.overview()
                except IamMapUnavailable:
                    iam = None
                root = self.server.project_root
                response = {"iam": iam, "catalog": load_catalog(root), "scale": load_scale(root)}
            elif path == "/api/data-map/entities" and params.keys() in ({"kind"}, {"kind", "q"}):
                response = self.server.iam_map.entities(params["kind"][0], params.get("q", [""])[0])
            elif path == "/api/data-map/entity" and params.keys() == {"kind", "id"}:
                response = self.server.iam_map.detail(params["kind"][0], params["id"][0])
            elif path == "/api/data-map/edge" and params.keys() in (
                {"user", "object"},
                {"user", "object", "as_of"},
            ):
                response = self.server.iam_map.edge_history(
                    params["user"][0],
                    params["object"][0],
                    params.get("as_of", [""])[0],
                )
            else:
                raise ValueError("Provide the parameters required by the selected data map view.")
        except ValueError as exc:
            self._error(HTTPStatus.BAD_REQUEST, str(exc))
        except IamMapUnavailable:
            self._error(HTTPStatus.SERVICE_UNAVAILABLE, "The local IAM snapshot is unavailable.")
        else:
            if response is None:
                self._error(HTTPStatus.NOT_FOUND, "Entity absent from the IAM snapshot.")
            else:
                self._json(HTTPStatus.OK, response)
        finally:
            self.server.map_slots.release()

    def _get_queue(self) -> None:
        workspace = self.server.queue_workspace
        try:
            if self.path == "/api/queue/days":
                response = workspace.days()
            else:
                query = parse_qs(
                    self.path.partition("?")[2],
                    keep_blank_values=True,
                    strict_parsing=True,
                    max_num_fields=1,
                )
                if query.keys() != {"day"}:
                    raise ValueError("Specify exactly one queue day.")
                response = workspace.queue(validate_day(query["day"][0]))
        except QueueSelectionError as exc:
            self._error(HTTPStatus.NOT_FOUND, str(exc))
        except ValueError:
            self._error(HTTPStatus.BAD_REQUEST, "Specify one queue day in YYYY-MM-DD format.")
        except QueueUnavailable:
            self._error(
                HTTPStatus.SERVICE_UNAVAILABLE, "The local queue artifacts are unavailable."
            )
        else:
            self._json(HTTPStatus.OK, response)

    @staticmethod
    def _record_id(value: object) -> str:
        if not isinstance(value, str) or re.fullmatch(r"[0-9a-f]{32}", value) is None:
            raise ValueError("Choose a valid investigation record ID.")
        return value

    def _get_investigations(self) -> None:
        path, _, raw = self.path.partition("?")
        try:
            params = parse_qs(raw, strict_parsing=True, keep_blank_values=True, max_num_fields=2)
            if path == "/api/investigation":
                if params.keys() != {"id"} or len(params["id"]) != 1:
                    raise ValueError("Specify exactly one investigation record ID.")
                data = self.server.ledger.get(self._record_id(params["id"][0]))
            elif not params:
                data = {"runs": self.server.ledger.list()}
            else:
                if params.keys() != {"day", "rank"} or any(len(v) != 1 for v in params.values()):
                    raise ValueError("Specify one investigation date and queue position.")
                day = validate_day(params["day"][0])
                rank_text = params["rank"][0]
                if (
                    re.fullmatch(r"[0-9]{1,2}", rank_text) is None
                    or not 1 <= int(rank_text) <= LIMIT
                ):
                    raise ValueError(f"Choose a queue position between 1 and {LIMIT}.")
                data = {"runs": self.server.ledger.list(day=day, rank=int(rank_text))}
        except RecordNotFound:
            self._error(HTTPStatus.NOT_FOUND, "Investigation record not found.")
        except ValueError as exc:
            self._error(HTTPStatus.BAD_REQUEST, str(exc))
        except LedgerError:
            self._error(
                HTTPStatus.SERVICE_UNAVAILABLE, "The local investigation ledger is unavailable."
            )
        else:
            self._json(HTTPStatus.OK, data)

    def _recheck_investigation(self) -> None:
        try:
            payload = self._read_parameters(("id",))
            detail = self.server.ledger.get(self._record_id(payload["id"]))
        except ValueError as exc:
            self._error(HTTPStatus.BAD_REQUEST, str(exc))
            return
        except RecordNotFound:
            self._error(HTTPStatus.NOT_FOUND, "Investigation record not found.")
            return
        except LedgerError:
            self._error(
                HTTPStatus.SERVICE_UNAVAILABLE, "The local investigation ledger is unavailable."
            )
            return
        if not detail["integrity_ok"]:
            self._error(HTTPStatus.CONFLICT, "The saved investigation digest does not match.")
            return
        if not self.server.replay_lock.acquire(blocking=False):
            self._error(HTTPStatus.CONFLICT, "A replay or source recheck is already running.")
            return
        try:
            report = recheck_saved_record(
                detail["record"], self.server.raw_dir, self.server.queue_workspace.scores
            )
        except Exception:  # noqa: BLE001 - Keep backend details inside the process.
            self._error(
                HTTPStatus.INTERNAL_SERVER_ERROR, "Could not recheck the local source evidence."
            )
        else:
            self._json(HTTPStatus.OK, report)
        finally:
            self.server.replay_lock.release()

    def _append_review(self) -> None:
        try:
            payload = self._read_parameters(("id", "state", "note", "version"))
            record_id = self._record_id(payload["id"])
            version = payload["version"]
            if type(version) is not int or not 0 <= version < 2**63 - 1:
                raise ValueError("A nonnegative review version is required.")
            state = payload["state"]
            if not isinstance(state, str) or state not in REVIEW_STATES:
                raise ValueError("Choose an available review state.")
            note = payload["note"]
            if not isinstance(note, str) or not 1 <= len(note.strip()) <= 500:
                raise ValueError("Enter a review note between 1 and 500 characters.")
            detail = self.server.ledger.add_review(
                record_id, state=state, note=note, version=version
            )
        except RecordNotFound:
            self._error(HTTPStatus.NOT_FOUND, "Investigation record not found.")
        except ReviewConflict:
            self._error(
                HTTPStatus.CONFLICT,
                "Another review changed this record. Reload its history before saving.",
            )
        except ValueError as exc:
            self._error(HTTPStatus.BAD_REQUEST, str(exc))
        except LedgerError:
            self._error(
                HTTPStatus.SERVICE_UNAVAILABLE,
                "The local investigation ledger could not save the review.",
            )
        else:
            self._json(HTTPStatus.OK, detail)

    def _read_parameters(self, fields: tuple[str, ...]) -> dict:
        if len(self.headers.get_all("Content-Type", [])) != 1 or (
            self.headers.get_content_type() != "application/json"
        ):
            raise ValueError("Send the replay request as application/json.")
        lengths = self.headers.get_all("Content-Length", [])
        if (
            self.headers.get_all("Transfer-Encoding")
            or len(lengths) != 1
            or not lengths[0].isascii()
            or not lengths[0].isdecimal()
            or len(lengths[0]) > len(str(MAX_BODY_BYTES))
            or not 0 < int(lengths[0]) <= MAX_BODY_BYTES
        ):
            raise ValueError("Send a JSON body of 1 to 4096 bytes.")
        try:
            body = self.rfile.read(int(lengths[0]))
            if len(body) != int(lengths[0]):
                raise ValueError
            payload = json.loads(body.decode("utf-8"), object_pairs_hook=_unique_object)
        except (ValueError, RecursionError, TimeoutError) as exc:
            raise ValueError("Send a valid UTF-8 JSON object.") from exc
        if not isinstance(payload, dict) or payload.keys() != set(fields):
            names = ", ".join(fields[:-1])
            raise ValueError(f"Specify exactly {names}, and {fields[-1]}.")
        return payload

    def _run_parameters(self, is_queue: bool) -> tuple[dict, str, str]:
        fields = ("day", "rank", "option_id") if is_queue else ("fixture_id",)
        payload = self._read_parameters((*fields, "policy", "model"))
        policy, model = payload["policy"], payload["model"]
        if not is_queue:
            fixture_id = payload["fixture_id"]
            if not isinstance(fixture_id, str) or fixture_id not in self.server.fixtures:
                raise ValueError("Choose a supported fixture ID.")
        if policy not in POLICIES:
            raise ValueError("Choose a supported replay policy.")
        if model not in MODELS:
            raise ValueError("Choose a supported local model tag.")
        if is_queue:
            validate_day(payload["day"])
            rank = payload["rank"]
            if type(rank) is not int or not 1 <= rank <= LIMIT:
                raise ValueError(f"Choose a queue position between 1 and {LIMIT}.")
            if not isinstance(payload["option_id"], str) or not payload["option_id"]:
                raise ValueError("Choose an available option ID.")
        return payload, policy, model

    @staticmethod
    def _grant_uid(value: object) -> str:
        if not isinstance(value, str) or not re.fullmatch(r"kc:[a-f0-9]{64}", value):
            raise ValueError("Choose a recorded grant.")
        return value

    @staticmethod
    def _access_id(value: object) -> str:
        if not isinstance(value, str) or not ACCESS_ID.fullmatch(value):
            raise ValueError("Choose a recorded access case.")
        return value

    def _get_access_stream(self) -> None:
        tenant = self.server.access_stream_tenant
        try:
            path, _, query = self.path.partition("?")
            if len(query) > 450:
                raise ValueError("The case query exceeds its length limit.")
            if path == "/api/access-stream":
                offset = 0
                if query:
                    fields = parse_qs(query, strict_parsing=True, max_num_fields=1)
                    if fields.keys() != {"offset"} or not re.fullmatch(
                        r"[0-9]{1,6}", fields["offset"][0]
                    ):
                        raise ValueError("Specify one numeric queue offset.")
                    offset = int(fields["offset"][0])
                data = self.server.access_stream.list_cases(tenant, offset=offset)
            else:
                fields = parse_qs(query, strict_parsing=True, max_num_fields=1)
                if fields.keys() != {"id"} or len(fields["id"]) != 1:
                    raise ValueError("Specify one access case ID.")
                case_id = self._access_id(fields["id"][0])
                data = self.server.access_stream.detail(tenant, case_id)
        except ValueError as error:
            self._error(HTTPStatus.BAD_REQUEST, str(error))
        except StreamNotFound:
            self._error(HTTPStatus.NOT_FOUND, "Access case not found.")
        except StreamUnavailable:
            self._error(HTTPStatus.SERVICE_UNAVAILABLE, "The local access stream is unavailable.")
        else:
            self._json(HTTPStatus.OK, data)

    def _save_access_stream(self) -> None:
        try:
            payload = self._read_parameters(("id", "revision", "review_version", "state", "note"))
            data = self.server.access_stream.save_review(
                self.server.access_stream_tenant,
                self._access_id(payload["id"]),
                payload["revision"],
                payload["review_version"],
                payload["state"],
                payload["note"],
            )
        except StreamConflict:
            self._error(HTTPStatus.CONFLICT, "Case or evidence changed. Refresh before saving.")
        except StreamIncomplete:
            self._error(HTTPStatus.UNPROCESSABLE_ENTITY, "Investigation coverage is incomplete.")
        except StreamNotFound:
            self._error(HTTPStatus.NOT_FOUND, "Access case not found.")
        except ValueError as error:
            self._error(HTTPStatus.BAD_REQUEST, str(error))
        except StreamUnavailable:
            self._error(HTTPStatus.SERVICE_UNAVAILABLE, "The local access stream is unavailable.")
        else:
            self._json(HTTPStatus.OK, data)

    def _get_iam_case(self) -> None:
        try:
            if self.path == "/api/iam-cases":
                data = self.server.audit.cases()
            else:
                query = self.path.partition("?")[2]
                if len(query) > 128:
                    raise ValueError("The case query exceeds its length limit.")
                fields = parse_qs(query, strict_parsing=True, max_num_fields=1)
                if fields.keys() != {"uid"} or len(fields["uid"]) != 1:
                    raise ValueError("Specify one grant UID.")
                data = self.server.audit.case(self._grant_uid(fields["uid"][0]))
        except ValueError as exc:
            self._error(HTTPStatus.BAD_REQUEST, str(exc))
        except CaseNotFound:
            self._error(HTTPStatus.NOT_FOUND, "Audit case not found.")
        except AuditStoreError:
            self._error(HTTPStatus.SERVICE_UNAVAILABLE, "The local IAM audit store is unavailable.")
        else:
            self._json(HTTPStatus.OK, data)

    def _save_iam_case(self) -> None:
        try:
            payload = self._read_parameters(("uid", "version", "state", "note", "evidence_sha256"))
            uid = self._grant_uid(payload["uid"])
            stamp = payload["evidence_sha256"]
            if not isinstance(stamp, str) or not re.fullmatch(r"[a-f0-9]{64}", stamp):
                raise ValueError("A current case evidence digest is required.")
            data = self.server.audit.save_case(
                uid, payload["version"], payload["state"], payload["note"], stamp
            )
        except CaseConflict:
            self._error(
                HTTPStatus.CONFLICT, "Case or source evidence changed. Refresh before saving."
            )
        except CaseEvidenceIncomplete:
            self._error(
                HTTPStatus.UNPROCESSABLE_ENTITY, "Coverage is insufficient to mark reviewed."
            )
        except CaseNotFound:
            self._error(HTTPStatus.NOT_FOUND, "Audit case not found.")
        except ValueError as exc:
            self._error(HTTPStatus.BAD_REQUEST, str(exc))
        except AuditStoreError:
            self._error(HTTPStatus.SERVICE_UNAVAILABLE, "The local IAM audit store is unavailable.")
        else:
            self._json(HTTPStatus.OK, data)

    def _iam_audit_investigation(self) -> None:
        try:
            payload = self._read_parameters(("grant_uid", "strategy"))
            uid, strategy = self._grant_uid(payload["grant_uid"]), payload["strategy"]
            if strategy not in ("rule", "qwen"):
                raise ValueError("Choose the rule or local Qwen strategy.")
        except ValueError as exc:
            self._error(HTTPStatus.BAD_REQUEST, str(exc))
            return
        use_model = strategy == "qwen"
        if use_model and not self.server.replay_lock.acquire(blocking=False):
            self._error(HTTPStatus.CONFLICT, "A local investigation is already running.")
            return
        try:
            if not self.server.audit.path.is_file():
                self._error(HTTPStatus.NOT_FOUND, "IAM audit evidence is unavailable.")
                return
            model = OllamaChat(DEFAULT_MODEL) if use_model else None
            result = investigate_iam_audit(self.server.audit.read_history, uid, strategy, model)
            self._json(HTTPStatus.OK, {"result": result})
        except AuditStoreError:
            self._error(HTTPStatus.SERVICE_UNAVAILABLE, "The local IAM audit store is unavailable.")
        finally:
            if use_model:
                self.server.replay_lock.release()

    def _replay_bounds(self) -> None:
        from .bounds_study import SCENARIOS, snapshot_case

        try:
            params = self._read_parameters(("id", "uncertainty_ms"))
            case_id, tolerance = params["id"], params["uncertainty_ms"]
            if not isinstance(case_id, str) or case_id not in SCENARIOS:
                raise ValueError("Select a known time scenario.")
            if type(tolerance) is not int or not 0 <= tolerance <= 1000:
                raise ValueError("Time uncertainty must be an integer between 0 and 1000 ms.")
        except ValueError as exc:
            self._error(HTTPStatus.BAD_REQUEST, str(exc))
            return
        if not self.server.bounds_slots.acquire(blocking=False):
            self._error(HTTPStatus.TOO_MANY_REQUESTS, "The local experiment is busy.")
            return
        try:
            row = snapshot_case(case_id, root=self.server.project_root, uncertainty_ms=tolerance)
        except (OSError, KeyError, TypeError, ValueError, RuntimeError):
            self._error(HTTPStatus.SERVICE_UNAVAILABLE, "Unable to verify the frozen evidence.")
        else:
            self._json(HTTPStatus.OK, row)
        finally:
            self.server.bounds_slots.release()

    def _governance(self) -> None:
        from .governance import PARAMS, SCHEMA, dataset, digest, review
        from .governance_flow import simulate
        from .purpose_review import StalePurpose, check_purpose
        from .shared_review import StaleReview, check_plan

        if not self.server.governance_slots.acquire(blocking=False):
            self._error(HTTPStatus.TOO_MANY_REQUESTS, "The governance lab is busy.")
            return
        try:
            try:
                _, company = dataset()
            except (OSError, RuntimeError, ValueError, KeyError, TypeError):
                self._error(HTTPStatus.SERVICE_UNAVAILABLE, "Cannot verify the local catalog.")
                return
            if self.path == "/api/governance/status":
                result = {
                    "schema": SCHEMA,
                    "catalog": company["catalog_sha256"],
                    "directory_revision": digest(company),
                }
            elif self.path == "/api/governance/flow":
                selection = self._read_parameters(("selection", "evidence", "scenario"))
                result = simulate(company, **selection)
            elif self.path == "/api/governance/shared":
                params = self._read_parameters(("case", "selection", "fingerprint"))
                result = check_plan(company, **params)
            elif self.path == "/api/governance/purpose":
                params = self._read_parameters(("mode", "answers", "fingerprint"))
                result = check_purpose(company, **params)
            else:
                result = review(company, self._read_parameters(PARAMS))
        except (StaleReview, StalePurpose) as exc:
            self._error(HTTPStatus.CONFLICT, str(exc))
        except ValueError as exc:
            self._error(HTTPStatus.BAD_REQUEST, str(exc))
        except (OSError, RuntimeError, KeyError, TypeError):
            self._error(HTTPStatus.SERVICE_UNAVAILABLE, "Cannot reconcile this simulation.")
        else:
            self._json(HTTPStatus.OK, result)
        finally:
            self.server.governance_slots.release()

    def do_POST(self) -> None:
        if not self._is_local_request():
            return
        if self.path in (
            "/api/governance",
            "/api/governance/flow",
            "/api/governance/shared",
            "/api/governance/purpose",
        ):
            self._governance()
            return
        if self.path == "/api/bounds":
            self._replay_bounds()
            return
        if self.path == "/api/investigation/recheck":
            self._recheck_investigation()
            return
        if self.path == "/api/review":
            self._append_review()
            return
        if self.path == "/api/open-investigate":
            self._open_investigation()
            return
        if self.path == "/api/iam-audit/investigate":
            self._iam_audit_investigation()
            return
        if self.path == "/api/iam-case/review":
            self._save_iam_case()
            return
        if self.path == "/api/access-stream/review":
            self._save_access_stream()
            return
        if self.path not in ("/api/replay", "/api/investigate"):
            self._error(HTTPStatus.NOT_FOUND, "Unknown replay route.")
            return
        is_queue = self.path == "/api/investigate"
        try:
            payload, policy, tag = self._run_parameters(is_queue)
        except ValueError as exc:
            self._error(HTTPStatus.BAD_REQUEST, str(exc))
            return
        if not self.server.replay_lock.acquire(blocking=False):
            self._error(
                HTTPStatus.CONFLICT, "A replay is already running. Try again when it finishes."
            )
            return
        try:
            if is_queue:
                with self.server.queue_workspace.scores.open("rb") as artifact:
                    snapshot = hashlib.file_digest(artifact, "sha256").hexdigest()
                fixture = self.server.queue_workspace.fixture(
                    payload["day"], payload["rank"], payload["option_id"]
                )
            else:
                fixture = self.server.fixtures[payload["fixture_id"]]
            store = AnchorStore(self.server.raw_dir, fixture["day"], fixture["account"])
            model = OllamaChat(tag) if policy == "agent" else None
            result = investigate_anchor(fixture, store, policy, model)
            response = {"result": result}
            if is_queue:
                saved = self.server.ledger.save(
                    case={
                        "day": fixture["day"],
                        "rank": payload["rank"],
                        "account": fixture["account"],
                        "option_id": payload["option_id"],
                        "question": fixture["question"],
                        "anchor_id": fixture["anchor_id"],
                    },
                    result=result,
                    snapshot_sha256=snapshot,
                )
                response["run_id"] = saved["id"]
        except QueueSelectionError as exc:
            self._error(HTTPStatus.NOT_FOUND, str(exc))
        except (QueueUnavailable, FileNotFoundError):
            self._error(
                HTTPStatus.SERVICE_UNAVAILABLE, "The local queue artifacts are unavailable."
            )
        except LedgerError:
            self._error(
                HTTPStatus.SERVICE_UNAVAILABLE, "Could not save the local investigation record."
            )
        except Exception:  # noqa: BLE001 - Keep backend details inside the process.
            self._error(HTTPStatus.INTERNAL_SERVER_ERROR, "The local replay failed.")
        else:
            self._json(HTTPStatus.OK, response)
        finally:
            self.server.replay_lock.release()

    def _open_investigation(self) -> None:
        try:
            payload = self._read_parameters(("id", "policy"))
            case_id, policy = payload["id"], payload["policy"]
            if not isinstance(case_id, str) or policy not in OPEN_POLICIES:
                raise ValueError("Choose an open investigation fixture and policy.")
        except ValueError as exc:
            self._error(HTTPStatus.BAD_REQUEST, str(exc))
            return
        case = self.server.open_cases.get(case_id)
        if case is None:
            self._error(HTTPStatus.NOT_FOUND, "Open investigation fixture not found.")
            return
        if not self.server.replay_lock.acquire(blocking=False):
            self._error(HTTPStatus.CONFLICT, "A replay is already running.")
            return
        try:
            store = AnchorStore(self.server.raw_dir, case["day"], case["account"])
            model = OllamaChat(DEFAULT_MODEL) if policy == "agent" else None
            result = investigate_open(case, store, policy, model)
        except Exception:  # noqa: BLE001 - Private runtime details stay local.
            self._error(HTTPStatus.INTERNAL_SERVER_ERROR, "The open investigation failed.")
        else:
            self._json(HTTPStatus.OK, {"result": result})
        finally:
            self.server.replay_lock.release()


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--port", type=int, default=18860)
    parser.add_argument("--pilot-state", type=Path, help="Local pilot-demo SQLite evidence path")
    parser.add_argument(
        "--audit-state", type=Path, help="Local native IAM audit SQLite evidence path"
    )
    parser.add_argument(
        "--access-stream-state", type=Path, help="Continuous access cases SQLite path"
    )
    parser.add_argument("--access-stream-tenant", default=ACCESS_STREAM_TENANT)
    args = parser.parse_args()
    if not 1 <= args.port <= 65535:
        parser.error("--port must be between 1 and 65535.")
    with ReplayServer(
        args.port,
        pilot_state=args.pilot_state,
        audit_state=args.audit_state,
        access_stream_state=args.access_stream_state,
        access_stream_tenant=args.access_stream_tenant,
    ) as server:
        print(f"Replay page: http://127.0.0.1:{server.server_port}/", flush=True)
        try:
            server.serve_forever()
        except KeyboardInterrupt:
            pass


if __name__ == "__main__":
    main()
