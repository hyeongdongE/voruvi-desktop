"""Loopback Web monitor with optional authenticated sanctioned commands.

Snapshot, Organization, Office, and SSE surfaces remain read-only.  Mutations
are disabled by default and, when explicitly enabled, pass only through named
canonical command adapters.
"""
from __future__ import annotations

from datetime import datetime, timezone
from http.cookies import SimpleCookie
import hashlib
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
import json
import os
from pathlib import Path
import socket
import threading
from urllib.parse import parse_qs, urlparse

from .operator_auth import (
    AuthenticationError, AuthorizationError, COOKIE_NAME, IdempotencyConflict,
    OperatorAuthStore,
    verified_tailscale_peer,
)
from .command_plane import CommandCoordinator, CommandEnvelopeError, validate_envelope
from .sanctioned_commands import CommandRejected, TaskCreateAdapter, TaskUnblockAdapter
from .work_request import structure_request
from .read_only import SourceReadError

STATIC_ROOT = Path(__file__).with_name("static")
STATIC_FILES = {
    "index.html": STATIC_ROOT / "index.html",
    "app.js": STATIC_ROOT / "app.js",
    "styles.css": STATIC_ROOT / "styles.css",
    "office_2d_renderer.js": STATIC_ROOT / "office_2d_renderer.js",
    **{f"office-2d/{name}.js": STATIC_ROOT / "office-2d" / f"{name}.js" for name in (
        "localization", "visual_theme", "asset_registry", "layout_config", "scene_model",
        "animation_planner", "renderer_contract", "interaction_adapter", "shape_registry",
        "flat_layout_config", "flat_renderer",
    )},
    "assets/manifest.json": STATIC_ROOT / "assets" / "manifest.json",
    "assets/office-2d/engineering-background-v1.png": STATIC_ROOT / "assets" / "office-2d" / "engineering-background-v1.png",
    "assets/office-2d/rowan-seated-idle-v1.png": STATIC_ROOT / "assets" / "office-2d" / "rowan-seated-idle-v1.png",
    "assets/office-2d/dae-seated-work-v1.png": STATIC_ROOT / "assets" / "office-2d" / "dae-seated-work-v1.png",
    "assets/office-2d/iris-seated-idle-v1.png": STATIC_ROOT / "assets" / "office-2d" / "iris-seated-idle-v1.png",
    "assets/office-2d/rowan-standing-idle-v1.png": STATIC_ROOT / "assets" / "office-2d" / "rowan-standing-idle-v1.png",
    "assets/office-2d/rowan-walk-a-v1.png": STATIC_ROOT / "assets" / "office-2d" / "rowan-walk-a-v1.png",
    "assets/office-2d/rowan-walk-b-v1.png": STATIC_ROOT / "assets" / "office-2d" / "rowan-walk-b-v1.png",
    "assets/office-2d/rowan-seated-work-v1.png": STATIC_ROOT / "assets" / "office-2d" / "rowan-seated-work-v1.png",
    "assets/office-2d/dae-seated-idle-v1.png": STATIC_ROOT / "assets" / "office-2d" / "dae-seated-idle-v1.png",
    "assets/office-2d/task-folder-v1.png": STATIC_ROOT / "assets" / "office-2d" / "task-folder-v1.png",
    "assets/office-2d/engineering-background-v1.webp": STATIC_ROOT / "assets" / "office-2d" / "engineering-background-v1.webp",
    "assets/office-2d/engineering-actors-atlas-v1.webp": STATIC_ROOT / "assets" / "office-2d" / "engineering-actors-atlas-v1.webp",
}
DEFAULT_POLL_INTERVAL = 2.0
DEFAULT_HEARTBEAT_INTERVAL = 15.0
MAX_SSE_EVENT_BYTES = 2048
MAX_AUTH_BODY_BYTES = 4096
MAX_COMMAND_BODY_BYTES = 16384


def _json_bytes(value) -> bytes:
    return json.dumps(value, ensure_ascii=False, sort_keys=True,
                      separators=(",", ":")).encode("utf-8")


def _now() -> str:
    return datetime.now(timezone.utc).isoformat(timespec="milliseconds")


def _digest(value) -> str:
    """Transport comparison summary, never a Company/global cursor."""
    return hashlib.sha256(_json_bytes(value)).hexdigest()[:16]


def _changed_sources(previous: dict, current: dict) -> list[str]:
    return sorted(name for name in set(previous) | set(current)
                  if _json_bytes(previous.get(name)) != _json_bytes(current.get(name)))


class InvalidationMonitor:
    """Coalesce source changes into small fresh-Snapshot notifications."""

    def __init__(self, builder, *, poll_interval=DEFAULT_POLL_INTERVAL):
        if poll_interval <= 0:
            raise ValueError("poll_interval must be positive")
        self.builder = builder
        self.poll_interval = float(poll_interval)
        self._condition = threading.Condition()
        self._stop = threading.Event()
        self._thread: threading.Thread | None = None
        self._generation = 0  # server-local wakeup only; never sent as Authority
        self._observation: dict | None = None
        self._last_event: dict | None = None

    def start(self) -> None:
        if self._thread is not None:
            return
        self._observation = self.builder.watermark_observation()
        self._thread = threading.Thread(target=self._run,
                                        name="web-watermark-monitor", daemon=True)
        self._thread.start()

    def stop(self) -> None:
        self._stop.set()
        with self._condition:
            self._condition.notify_all()
        if self._thread is not None:
            self._thread.join(timeout=max(1.0, self.poll_interval * 2))
            self._thread = None

    @property
    def generation(self) -> int:
        with self._condition:
            return self._generation

    def connected_event(self) -> dict:
        observation = self._observation or self.builder.watermark_observation()
        return {"type": "connected", "emitted_at": _now(),
                "watermark_digest": _digest(observation.get("watermark")),
                "resync_required": True,
                "reason": "fresh_snapshot_required_after_connect"}

    def wait_after(self, generation: int, timeout: float) -> tuple[int, dict | None]:
        with self._condition:
            self._condition.wait_for(
                lambda: self._generation > generation or self._stop.is_set(), timeout)
            if self._generation > generation:
                return self._generation, self._last_event
            return generation, None

    def observe_once(self) -> dict | None:
        """Run one deterministic poll; useful for tests and diagnostics."""
        current = self.builder.watermark_observation()
        previous = self._observation
        self._observation = current
        if previous is None:
            return None
        changed = _changed_sources(previous.get("watermark", {}),
                                   current.get("watermark", {}))
        before_health = {x["source"]: x["ok"]
                         for x in previous.get("source_health", [])}
        after_health = {x["source"]: x["ok"]
                        for x in current.get("source_health", [])}
        changed += [name for name in set(before_health) | set(after_health)
                    if before_health.get(name) != after_health.get(name)]
        changed = sorted(set(changed))
        if not changed:
            return None
        event = {
            "type": "snapshot_invalidated", "emitted_at": _now(),
            "previous_watermark_digest": _digest(previous.get("watermark")),
            "current_watermark_digest": _digest(current.get("watermark")),
            "changed_sources": changed,
            "reason": "canonical_source_changed",
        }
        if len(_json_bytes(event)) > MAX_SSE_EVENT_BYTES:
            event["changed_sources"] = changed[:16]
            event["changed_sources_truncated"] = len(changed) > 16
        with self._condition:
            self._generation += 1
            self._last_event = event
            self._condition.notify_all()
        return event

    def _run(self) -> None:
        while not self._stop.wait(self.poll_interval):
            try:
                self.observe_once()
            except Exception:
                # Never leak a raw source failure through SSE.
                continue


class MonitorServer(ThreadingHTTPServer):
    daemon_threads = True
    allow_reuse_address = True

    def __init__(self, address, *, builder, organization_builder=None,
                 office_builder=None,
                 task_detail_builder=None,
                 auth_store: OperatorAuthStore | None = None,
                 command_adapters: dict[str, object] | None = None,
                 trusted_origins=(),
                 trust_root_tailnet_login: str | None = None,
                 verification_adapter=None,
                 poll_interval=DEFAULT_POLL_INTERVAL,
                 heartbeat_interval=DEFAULT_HEARTBEAT_INTERVAL):
        if heartbeat_interval <= 0:
            raise ValueError("heartbeat_interval must be positive")
        self.builder = builder
        self.organization_builder = organization_builder
        self.office_builder = office_builder
        self.task_detail_builder = task_detail_builder
        self.auth_store = auth_store
        self.verification_adapter = verification_adapter
        self.command_adapters = command_adapters or {}
        self.trust_root_tailnet_login = trust_root_tailnet_login
        self.command_coordinator = CommandCoordinator(auth_store) if auth_store else None
        self.heartbeat_interval = float(heartbeat_interval)
        self.invalidation = InvalidationMonitor(builder, poll_interval=poll_interval)
        external_origins = {_trusted_origin(value) for value in trusted_origins}
        super().__init__(address, MonitorHandler)
        port = self.server_port
        loopback_hosts = {f"127.0.0.1:{port}", f"localhost:{port}", f"[::1]:{port}"}
        self.secure_cookie_hosts = frozenset(
            urlparse(origin).netloc for origin in external_origins)
        self.allowed_hosts = frozenset(loopback_hosts | set(self.secure_cookie_hosts))
        self.allowed_origins = frozenset(
            {f"http://{host}" for host in loopback_hosts} | external_origins)
        self.invalidation.start()

    def server_close(self):
        self.invalidation.stop()
        super().server_close()


class MonitorHandler(BaseHTTPRequestHandler):
    server: MonitorServer
    protocol_version = "HTTP/1.1"

    def log_message(self, fmt, *args):
        return

    def _headers(self):
        self.send_header("X-Content-Type-Options", "nosniff")
        self.send_header("X-Frame-Options", "DENY")
        self.send_header("Referrer-Policy", "no-referrer")
        self.send_header("Cache-Control", "no-store")
        self.send_header("Content-Security-Policy",
                         "default-src 'self'; script-src 'self'; style-src 'self'; "
                         "connect-src 'self'; img-src 'self' data:; object-src 'none'; "
                         "base-uri 'none'; form-action 'self'; frame-ancestors 'none'")
        self.send_header("Permissions-Policy",
                         "camera=(), microphone=(), geolocation=()")

    def _send(self, status, value, *, content_type="application/json; charset=utf-8",
              extra_headers=None):
        body = _json_bytes(value) if content_type.startswith("application/json") else value
        self.send_response(status)
        self._headers()
        self.send_header("Content-Type", content_type)
        self.send_header("Content-Length", str(len(body)))
        # Auth rejection and bodyless command endpoints can leave bytes unread.
        # End body-capable requests so those bytes cannot become a new request.
        if self.command in {"POST", "PUT", "PATCH", "DELETE"}:
            self.close_connection = True
            self.send_header("Connection", "close")
        for name, header_value in (extra_headers or []):
            self.send_header(name, header_value)
        self.end_headers()
        self.wfile.write(body)

    def do_GET(self):
        parsed = urlparse(self.path)
        if not self._request_host_origin_valid(require_origin=False):
            return self._send(403, {"ok": False, "error": "REQUEST_BOUNDARY_DENIED"})
        try:
            if parsed.path.startswith("/api/verification"):
                return self._verification("GET", parsed.path)
            if self.server.verification_adapter and parsed.path.startswith("/api/") and parsed.path not in {"/api/health", "/api/auth/session"}:
                return self._send(403, {"ok": False, "error": "CUSTOMER_SCOPE_REQUIRED"})
            if parsed.path == "/api/health":
                return self._send(200, {"ok": True, "mode": (
                    "authenticated-command-plane" if self.server.command_adapters or self.server.verification_adapter
                    else "read-only"),
                    "schema_version": 1,
                    "organization_schema_version": (
                        1 if self.server.organization_builder is not None else None),
                    "office_schema_version": (
                        1 if self.server.office_builder is not None else None),
                    "operator_auth": (
                        "available" if self.server.auth_store is not None else "unavailable"),
                    "command_plane": "enabled" if self.server.command_adapters or self.server.verification_adapter else "disabled",
                    "customer_workspace": self.server.verification_adapter is not None,
                    "realtime": "snapshot-invalidation"})
            if parsed.path == "/api/snapshot":
                return self._send(200, self.server.builder.build())
            if parsed.path == "/api/organization":
                if self.server.organization_builder is None:
                    return self._send(503, {"ok": False,
                                            "error": "ORGANIZATION_UNAVAILABLE"})
                return self._send(200, self.server.organization_builder.build())
            if parsed.path == "/api/office":
                if self.server.office_builder is None:
                    return self._send(503, {"ok": False,
                                            "error": "OFFICE_PROJECTION_UNAVAILABLE"})
                return self._send(200, self.server.office_builder.build())
            task_detail_id = _task_detail_path(parsed.path)
            if task_detail_id:
                return self._task_detail(task_detail_id)
            if parsed.path == "/api/events":
                return self._events(parse_qs(parsed.query))
            if parsed.path == "/api/auth/session":
                return self._auth_session()
            command_match = _command_path(parsed.path)
            adoption_match = _trust_root_path(parsed.path)
            clarification_match = _clarification_path(parsed.path)
            if clarification_match and clarification_match[0] == "answer-context":
                return self._project_clarification_context(
                    clarification_match[1], clarification_match[2])
            if adoption_match and adoption_match[0] == "adoption-context":
                return self._trust_root_context(adoption_match[1])
            if command_match and command_match[0] == "unblock-context":
                return self._task_unblock_context(command_match[1])
            if command_match and command_match[0] == "approval-context":
                return self._company_approval_context(command_match[1])
            if command_match and command_match[0] == "work-context":
                return self._work_context(command_match[1])
            receipt_id = _receipt_path(parsed.path)
            if receipt_id:
                return self._command_receipt(receipt_id)
            if parsed.path == "/" or parsed.path.startswith("/static/"):
                return self._static(parsed.path)
            return self._send(404, {"ok": False, "error": "NOT_FOUND"})
        except (BrokenPipeError, ConnectionResetError):
            return
        except Exception:
            return self._send(500, {"ok": False, "error": "INTERNAL_ERROR",
                                    "detail": "monitor unavailable"})

    def _task_detail(self, task_id: int):
        if self.server.task_detail_builder is None:
            return self._send(503, {"ok": False, "error": "TASK_DETAIL_UNAVAILABLE"})
        try:
            return self._send(200, self.server.task_detail_builder.build(task_id))
        except SourceReadError:
            return self._send(404, {"ok": False, "error": "TASK_NOT_FOUND"})

    def _request_host(self) -> str:
        host = self.headers.get("Host", "").lower()
        # Serve rewrites Unix backend Host to localhost. Its forwarded host is
        # authoritative only over the kernel-verified existing Serve transport.
        if host == "localhost" and self.headers.get("X-Forwarded-Host"):
            try:
                verified_tailscale_peer(self.connection)
            except AuthenticationError:
                return ""
            if self.headers.get("X-Forwarded-Proto", "").lower() != "https":
                return ""
            forwarded = self.headers.get("X-Forwarded-Host", "").lower()
            return forwarded if forwarded in self.server.secure_cookie_hosts else ""
        return host

    def _request_host_origin_valid(self, *, require_origin: bool) -> bool:
        host = self._request_host()
        if host not in self.server.allowed_hosts:
            return False
        if require_origin and self.headers.get("Origin", "").lower() not in self.server.allowed_origins:
            return False
        return True

    def _operator_token(self) -> str | None:
        raw = self.headers.get("Cookie", "")
        if len(raw) > 4096:
            return None
        cookie = SimpleCookie()
        try:
            cookie.load(raw)
        except Exception:
            return None
        item = cookie.get(COOKIE_NAME)
        return item.value if item is not None else None

    def _auth_session(self):
        if self.server.auth_store is None:
            return self._send(503, {"ok": False, "error": "OPERATOR_AUTH_UNAVAILABLE"})
        if not self._request_host_origin_valid(require_origin=False):
            return self._send(403, {"ok": False, "error": "REQUEST_BOUNDARY_DENIED"})
        token = self._operator_token()
        try:
            session = self.server.auth_store.authenticate(token or "")
            if session.company_session_id != self.server.builder.scope.company_session_id:
                raise AuthorizationError("Company Session binding denied")
        except (AuthenticationError, AuthorizationError):
            return self._send(401, {"ok": False, "error": "AUTHENTICATION_REQUIRED"})
        return self._send(200, {"ok": True, "operator_session": session.public()})

    def _auth_tailnet_adoption(self):
        """Code-free, explicitly configured TrustRoot-only Serve login."""
        if (self.server.auth_store is None
                or "trust_root.adopt" not in self.server.command_adapters
                or not self.server.trust_root_tailnet_login):
            return self._send(404, {"ok": False, "error": "COMMAND_NOT_AVAILABLE"})
        host = self._request_host()
        if (host not in self.server.secure_cookie_hosts
                or not self._request_host_origin_valid(require_origin=True)
                or self.headers.get("Content-Length", "0") not in {"", "0"}):
            return self._send(403, {"ok": False, "error": "REQUEST_BOUNDARY_DENIED"})
        try:
            token, session = self.server.auth_store.issue_tailscale_adoption_session(
                login=self.headers.get("Tailscale-User-Login", ""),
                expected_login=self.server.trust_root_tailnet_login,
                company_session_id=self.server.builder.scope.company_session_id,
                transport=self.connection)
        except (AuthenticationError, AuthorizationError):
            return self._send(403, {"ok": False, "error": "TAILNET_FOUNDER_DENIED"})
        max_age = max(0, int((_parse_http_time(session.expires_at) -
                              datetime.now(timezone.utc)).total_seconds()))
        cookie = (f"{COOKIE_NAME}={token}; Path=/api; Max-Age={max_age}; "
                  "HttpOnly; SameSite=Strict; Secure")
        return self._send(200, {"ok": True, "operator_session": session.public(),
                                "csrf_token": session.csrf_token},
                          extra_headers=[("Set-Cookie", cookie)])

    def _tailscale_transport(self) -> dict:
        """Headers carry identity only over a kernel-authenticated Serve peer.

        A loopback TCP request with spoofed Host/Origin/Tailscale-User-Login
        deliberately fails. Root is the existing trusted host administrator, not
        a Worker isolation promise. Tailnet reachability alone is never enough.
        """
        return verified_tailscale_peer(self.connection)

    def _authenticated_operator(self, *, require_csrf: bool):
        if self.server.auth_store is None:
            raise AuthenticationError("operator auth unavailable")
        if not self._request_host_origin_valid(require_origin=require_csrf):
            raise AuthorizationError("request boundary denied")
        session = self.server.auth_store.authenticate(self._operator_token() or "")
        if session.company_session_id != self.server.builder.scope.company_session_id:
            raise AuthorizationError("Company Session binding denied")
        if require_csrf:
            self.server.auth_store.verify_csrf(
                session.session_id, self.headers.get("X-CSRF-Token", ""))
        return session

    def _task_unblock_context(self, task_id: int):
        adapter = self.server.command_adapters.get("harness.task.unblock")
        if adapter is None:
            return self._send(404, {"ok": False, "error": "COMMAND_NOT_AVAILABLE"})
        try:
            session = self._authenticated_operator(require_csrf=False)
            self.server.auth_store.authorize(
                session, scope=adapter.required_scope,
                company_session_id=self.server.builder.scope.company_session_id,
                task_id=task_id)
            return self._send(200, adapter.context(task_id))
        except AuthenticationError:
            return self._send(401, {"ok": False, "error": "AUTHENTICATION_REQUIRED"})
        except AuthorizationError:
            return self._send(403, {"ok": False, "error": "COMMAND_SCOPE_DENIED"})
        except CommandRejected:
            return self._send(409, {"ok": False, "error": "COMMAND_NOT_APPLICABLE"})

    def _company_approval_context(self, project_id: int):
        adapter = self.server.command_adapters.get("company.project.approval")
        if adapter is None:
            return self._send(404, {"ok": False, "error": "COMMAND_NOT_AVAILABLE"})
        try:
            session = self._authenticated_operator(require_csrf=False)
            if not ({adapter.approve_scope, adapter.reject_scope} & session.scopes):
                raise AuthorizationError("approval scope denied")
            if (session.company_session_id != self.server.builder.scope.company_session_id
                    or not session.project_ids or project_id not in session.project_ids):
                raise AuthorizationError("approval target denied")
            return self._send(200, adapter.context(project_id))
        except AuthenticationError:
            return self._send(401, {"ok": False, "error": "AUTHENTICATION_REQUIRED"})
        except AuthorizationError:
            return self._send(403, {"ok": False, "error": "COMMAND_SCOPE_DENIED"})
        except CommandRejected:
            return self._send(409, {"ok": False, "error": "COMMAND_NOT_APPLICABLE"})

    def _work_context(self, goal_id: int):
        adapter = self.server.command_adapters.get("harness.task.create")
        if adapter is None or adapter.goal_id != goal_id:
            return self._send(404, {"ok": False, "error": "COMMAND_NOT_AVAILABLE"})
        try:
            session = self._authenticated_operator(require_csrf=False)
            self.server.auth_store.authorize(
                session, scope=adapter.required_scope,
                company_session_id=self.server.builder.scope.company_session_id,
                project_id=self.server.builder.scope.project_id)
            return self._send(200, adapter.context())
        except AuthenticationError:
            return self._send(401, {"ok": False, "error": "AUTHENTICATION_REQUIRED"})
        except AuthorizationError:
            return self._send(403, {"ok": False, "error": "COMMAND_SCOPE_DENIED"})
        except CommandRejected:
            return self._send(409, {"ok": False, "error": "COMMAND_NOT_APPLICABLE"})

    def _command_receipt(self, receipt_id: str):
        try:
            session = self._authenticated_operator(require_csrf=False)
        except AuthenticationError:
            return self._send(401, {"ok": False, "error": "AUTHENTICATION_REQUIRED"})
        except AuthorizationError:
            return self._send(403, {"ok": False, "error": "REQUEST_BOUNDARY_DENIED"})
        receipt = self.server.auth_store.command_receipt(receipt_id, session)
        if receipt is None:
            return self._send(404, {"ok": False, "error": "RECEIPT_NOT_FOUND"})
        return self._send(200, {"ok": True, "receipt": receipt})

    def do_POST(self):
        parsed = urlparse(self.path)
        if parsed.path.startswith('/api/local-runner/'):
            return self._local_runner(parsed.path.rsplit('/',1)[-1])
        if parsed.path.startswith("/api/verification"):
            return self._verification("POST", parsed.path)
        if self.server.verification_adapter and parsed.path not in {"/api/auth/csrf", "/api/auth/exchange"}:
            return self._send(403, {"ok":False,"error":"CUSTOMER_SCOPE_REQUIRED"})
        command_match = _command_path(parsed.path)
        adoption_match = _trust_root_path(parsed.path)
        clarification_match = _clarification_path(parsed.path)
        if clarification_match and clarification_match[0] == "answer":
            return self._project_clarification_answer(
                clarification_match[1], clarification_match[2])
        if adoption_match and adoption_match[0] == "adopt":
            return self._trust_root_adopt(adoption_match[1])
        if command_match and command_match[0] == "unblock":
            return self._task_unblock(command_match[1])
        if command_match and command_match[0] == "approval":
            return self._company_approval(command_match[1])
        if command_match and command_match[0] == "work":
            return self._work_submit(command_match[1])
        if parsed.path == "/api/auth/csrf":
            return self._auth_csrf()
        if parsed.path == "/api/auth/tailnet-adoption":
            return self._auth_tailnet_adoption()
        if parsed.path != "/api/auth/exchange":
            return self._mutation_forbidden()
        if self.server.auth_store is None:
            return self._send(503, {"ok": False, "error": "OPERATOR_AUTH_UNAVAILABLE"})
        if not self._request_host_origin_valid(require_origin=True):
            return self._send(403, {"ok": False, "error": "REQUEST_BOUNDARY_DENIED"})
        if self.headers.get_content_type() != "application/json":
            return self._send(415, {"ok": False, "error": "JSON_REQUIRED"})
        try:
            length = int(self.headers.get("Content-Length", "0"))
        except ValueError:
            length = -1
        if length < 1 or length > MAX_AUTH_BODY_BYTES:
            return self._send(413, {"ok": False, "error": "INVALID_REQUEST_SIZE"})
        try:
            body = json.loads(self.rfile.read(length))
            if not isinstance(body, dict) or set(body) != {"exchange_code"}:
                raise ValueError
            token, session = self.server.auth_store.exchange(body["exchange_code"])
            if session.company_session_id != self.server.builder.scope.company_session_id:
                self.server.auth_store.revoke_session(session.session_id)
                raise AuthorizationError("Company Session binding denied")
        except (ValueError, TypeError, AuthenticationError, AuthorizationError):
            return self._send(401, {"ok": False, "error": "INVALID_OR_EXPIRED_EXCHANGE"})
        max_age = max(0, int((_parse_http_time(session.expires_at) -
                              datetime.now(timezone.utc)).total_seconds()))
        cookie = (f"{COOKIE_NAME}={token}; Path=/api; Max-Age={max_age}; "
                  "HttpOnly; SameSite=Strict")
        if self._request_host() in self.server.secure_cookie_hosts:
            cookie += "; Secure"
        return self._send(200, {"ok": True, "operator_session": session.public(),
                                "csrf_token": session.csrf_token},
                          extra_headers=[("Set-Cookie", cookie)])

    def _auth_csrf(self):
        if not self._request_host_origin_valid(require_origin=True):
            return self._send(403, {"ok": False, "error": "REQUEST_BOUNDARY_DENIED"})
        try:
            session = self._authenticated_operator(require_csrf=False)
            token = self.server.auth_store.rotate_csrf(session)
        except AuthenticationError:
            return self._send(401, {"ok": False, "error": "AUTHENTICATION_REQUIRED"})
        except AuthorizationError:
            return self._send(403, {"ok": False, "error": "REQUEST_BOUNDARY_DENIED"})
        return self._send(200, {"ok": True, "csrf_token": token})

    def _task_unblock(self, task_id: int):
        adapter = self.server.command_adapters.get("harness.task.unblock")
        if adapter is None:
            return self._send(404, {"ok": False, "error": "COMMAND_NOT_AVAILABLE"})
        try:
            session = self._authenticated_operator(require_csrf=True)
            self.server.auth_store.authorize(
                session, scope=adapter.required_scope,
                company_session_id=self.server.builder.scope.company_session_id,
                task_id=task_id)
        except AuthenticationError:
            return self._send(401, {"ok": False, "error": "AUTHENTICATION_REQUIRED"})
        except AuthorizationError:
            return self._send(403, {"ok": False, "error": "COMMAND_SCOPE_DENIED"})
        try:
            body = self._read_json_body()
            idempotency_key, expected_revision = validate_envelope(
                body, allowed_fields={"idempotency_key", "expected_revision", "note"})
            if body["note"] is not None and not isinstance(body["note"], str):
                raise CommandEnvelopeError("note invalid")
            receipt = self.server.command_coordinator.reserve(
                session, command_name=adapter.command_name,
                target_type=adapter.target_type, target_id=task_id,
                idempotency_key=idempotency_key,
                expected_revision=expected_revision, payload=body)
        except (ValueError, TypeError, CommandEnvelopeError):
            return self._send(400, {"ok": False, "error": "INVALID_COMMAND"})
        except IdempotencyConflict:
            return self._send(409, {"ok": False, "error": "IDEMPOTENCY_CONFLICT"})
        if not receipt["created"]:
            if receipt["status"] == "PENDING":
                return self._send(409, {"ok": False,
                    "error": "COMMAND_OUTCOME_INDETERMINATE",
                    "receipt_id": receipt["receipt_id"]})
            return self._send(receipt["http_status"], receipt["result"])
        try:
            result = adapter.execute(
                task_id=task_id, expected_revision=expected_revision,
                canonical_actor=session.principal.canonical_actor, note=body["note"])
            result["receipt_id"] = receipt["receipt_id"]
            self.server.auth_store.finish_command(
                receipt["receipt_id"], status="SUCCEEDED", http_status=200,
                result=result)
            return self._send(200, result)
        except CommandRejected:
            result = {"ok": False, "error": "CANONICAL_CONFLICT",
                      "receipt_id": receipt["receipt_id"]}
            self.server.auth_store.finish_command(
                receipt["receipt_id"], status="REJECTED", http_status=409,
                result=result)
            return self._send(409, result)
        except Exception:
            result = {"ok": False, "error": "COMMAND_FAILED",
                      "receipt_id": receipt["receipt_id"]}
            self.server.auth_store.finish_command(
                receipt["receipt_id"], status="FAILED", http_status=500,
                result=result)
            return self._send(500, result)

    def _company_approval(self, project_id: int):
        adapter = self.server.command_adapters.get("company.project.approval")
        if adapter is None:
            return self._send(404, {"ok": False, "error": "COMMAND_NOT_AVAILABLE"})
        try:
            session = self._authenticated_operator(require_csrf=True)
            body = self._read_json_body()
            idempotency_key, expected_revision = validate_envelope(
                body, allowed_fields={"idempotency_key", "expected_revision",
                                      "subject", "decision", "note"})
            if not isinstance(body["subject"], str) or not isinstance(body["decision"], str):
                raise CommandEnvelopeError("approval values invalid")
            if body["note"] is not None and not isinstance(body["note"], str):
                raise CommandEnvelopeError("note invalid")
            required_scope = (adapter.approve_scope if body["decision"] == "approved"
                              else adapter.reject_scope if body["decision"] == "rejected"
                              else "")
            if not required_scope:
                raise CommandEnvelopeError("unsupported decision")
            self.server.auth_store.authorize(
                session, scope=required_scope,
                company_session_id=self.server.builder.scope.company_session_id,
                project_id=project_id)
            receipt = self.server.command_coordinator.reserve(
                session, command_name=adapter.command_name,
                target_type=adapter.target_type, target_id=project_id,
                idempotency_key=idempotency_key,
                expected_revision=expected_revision, payload=body)
        except AuthenticationError:
            return self._send(401, {"ok": False, "error": "AUTHENTICATION_REQUIRED"})
        except AuthorizationError:
            return self._send(403, {"ok": False, "error": "COMMAND_SCOPE_DENIED"})
        except (ValueError, TypeError, CommandEnvelopeError):
            return self._send(400, {"ok": False, "error": "INVALID_COMMAND"})
        except IdempotencyConflict:
            return self._send(409, {"ok": False, "error": "IDEMPOTENCY_CONFLICT"})
        if not receipt["created"]:
            if receipt["status"] == "PENDING":
                return self._send(409, {"ok": False,
                    "error": "COMMAND_OUTCOME_INDETERMINATE",
                    "receipt_id": receipt["receipt_id"]})
            return self._send(receipt["http_status"], receipt["result"])
        try:
            result = adapter.execute(
                project_id=project_id, subject=body["subject"],
                decision=body["decision"], expected_revision=expected_revision,
                canonical_actor=session.principal.canonical_actor, note=body["note"])
            result["receipt_id"] = receipt["receipt_id"]
            self.server.auth_store.finish_command(
                receipt["receipt_id"], status="SUCCEEDED", http_status=200,
                result=result)
            return self._send(200, result)
        except CommandRejected:
            result = {"ok": False, "error": "CANONICAL_CONFLICT",
                      "receipt_id": receipt["receipt_id"]}
            self.server.auth_store.finish_command(
                receipt["receipt_id"], status="REJECTED", http_status=409,
                result=result)
            return self._send(409, result)
        except Exception:
            result = {"ok": False, "error": "COMMAND_FAILED",
                      "receipt_id": receipt["receipt_id"]}
            self.server.auth_store.finish_command(
                receipt["receipt_id"], status="FAILED", http_status=500,
                result=result)
            return self._send(500, result)

    def _project_clarification_context(self, project_id: int,
                                       clarification_id: str):
        adapter = self.server.command_adapters.get("project.clarification.answer")
        if adapter is None:
            return self._send(404, {"ok": False, "error": "COMMAND_NOT_AVAILABLE"})
        try:
            session = self._authenticated_operator(require_csrf=False)
            self.server.auth_store.authorize(
                session, scope=adapter.required_scope,
                company_session_id=self.server.builder.scope.company_session_id,
                project_id=project_id)
            context = adapter.context(project_id, clarification_id)
        except AuthenticationError:
            return self._send(401, {"ok": False, "error": "AUTHENTICATION_REQUIRED"})
        except AuthorizationError:
            return self._send(403, {"ok": False, "error": "COMMAND_SCOPE_DENIED"})
        except CommandRejected:
            return self._send(409, {"ok": False, "error": "CLARIFICATION_NOT_CURRENT"})
        return self._send(200, {"ok": True, **context})

    def _project_clarification_answer(self, project_id: int,
                                      clarification_id: str):
        adapter = self.server.command_adapters.get("project.clarification.answer")
        if adapter is None:
            return self._send(404, {"ok": False, "error": "COMMAND_NOT_AVAILABLE"})
        try:
            session = self._authenticated_operator(require_csrf=True)
            self.server.auth_store.authorize(
                session, scope=adapter.required_scope,
                company_session_id=self.server.builder.scope.company_session_id,
                project_id=project_id)
            body = self._read_json_body()
            idempotency_key, expected_revision = validate_envelope(
                body, allowed_fields={"idempotency_key", "expected_revision", "answer"})
            if not isinstance(body["answer"], str) or not body["answer"].strip():
                raise CommandEnvelopeError("answer invalid")
            target_id = adapter.target_id(project_id, clarification_id)
            receipt = self.server.command_coordinator.reserve(
                session, command_name=adapter.command_name,
                target_type=adapter.target_type, target_id=target_id,
                idempotency_key=idempotency_key,
                expected_revision=expected_revision, payload=body)
        except AuthenticationError:
            return self._send(401, {"ok": False, "error": "AUTHENTICATION_REQUIRED"})
        except AuthorizationError:
            return self._send(403, {"ok": False, "error": "COMMAND_SCOPE_DENIED"})
        except (ValueError, TypeError, KeyError, CommandEnvelopeError):
            return self._send(400, {"ok": False, "error": "INVALID_COMMAND"})
        except IdempotencyConflict:
            return self._send(409, {"ok": False, "error": "IDEMPOTENCY_CONFLICT"})
        if not receipt["created"]:
            if receipt["status"] == "PENDING":
                return self._send(409, {"ok": False,
                                        "error": "COMMAND_OUTCOME_INDETERMINATE",
                                        "receipt_id": receipt["receipt_id"]})
            return self._send(receipt["http_status"], receipt["result"])
        try:
            result = adapter.execute(
                project_id=project_id, clarification_id=clarification_id,
                expected_revision=expected_revision, answer=body["answer"],
                idempotency_key=idempotency_key, session=session,
                auth_store=self.server.auth_store,
                web_receipt_id=receipt["receipt_id"])
            result["receipt_id"] = receipt["receipt_id"]
            self.server.auth_store.finish_command(
                receipt["receipt_id"], status="SUCCEEDED", http_status=200,
                result=result)
            return self._send(200, result)
        except CommandRejected:
            result = {"ok": False, "error": "CANONICAL_CONFLICT",
                      "receipt_id": receipt["receipt_id"]}
            self.server.auth_store.finish_command(
                receipt["receipt_id"], status="REJECTED", http_status=409,
                result=result)
            return self._send(409, result)
        except Exception:
            result = {"ok": False, "error": "COMMAND_FAILED",
                      "receipt_id": receipt["receipt_id"]}
            self.server.auth_store.finish_command(
                receipt["receipt_id"], status="FAILED", http_status=500,
                result=result)
            return self._send(500, result)

    def _trust_root_context(self, candidate_id: str):
        adapter = self.server.command_adapters.get("trust_root.adopt")
        if adapter is None:
            return self._send(404, {"ok": False, "error": "COMMAND_NOT_AVAILABLE"})
        try:
            session = self._authenticated_operator(require_csrf=False)
            self.server.auth_store.authorize(
                session, scope=adapter.required_scope,
                company_session_id=self.server.builder.scope.company_session_id)
            context = adapter.context(candidate_id)
        except AuthenticationError:
            return self._send(401, {"ok": False, "error": "AUTHENTICATION_REQUIRED"})
        except AuthorizationError:
            return self._send(403, {"ok": False, "error": "COMMAND_SCOPE_DENIED"})
        except CommandRejected:
            return self._send(409, {"ok": False, "error": "CANDIDATE_NOT_CURRENT_OR_REVIEWED"})
        return self._send(200, {"ok": True, **context})

    def _trust_root_adopt(self, candidate_id: str):
        adapter = self.server.command_adapters.get("trust_root.adopt")
        if adapter is None:
            return self._send(404, {"ok": False, "error": "COMMAND_NOT_AVAILABLE"})
        try:
            session = self._authenticated_operator(require_csrf=True)
            self.server.auth_store.authorize(
                session, scope=adapter.required_scope,
                company_session_id=self.server.builder.scope.company_session_id)
            body = self._read_json_body()
            idempotency_key, expected_revision = validate_envelope(
                body, allowed_fields={"idempotency_key", "expected_revision"})
            context = adapter.context(candidate_id)
            if expected_revision != context["manifest_hash"]:
                raise CommandRejected("candidate revision differs")
            target_id = int(context["manifest_hash"][:15], 16)
            receipt = self.server.command_coordinator.reserve(
                session, command_name=adapter.command_name,
                target_type=adapter.target_type, target_id=target_id,
                idempotency_key=idempotency_key,
                expected_revision=expected_revision, payload=body)
        except AuthenticationError:
            return self._send(401, {"ok": False, "error": "AUTHENTICATION_REQUIRED"})
        except AuthorizationError:
            return self._send(403, {"ok": False, "error": "COMMAND_SCOPE_DENIED"})
        except (ValueError, TypeError, CommandEnvelopeError):
            return self._send(400, {"ok": False, "error": "INVALID_COMMAND"})
        except CommandRejected:
            return self._send(409, {"ok": False, "error": "CANDIDATE_NOT_CURRENT_OR_REVIEWED"})
        except IdempotencyConflict:
            return self._send(409, {"ok": False, "error": "IDEMPOTENCY_CONFLICT"})
        if not receipt["created"]:
            if receipt["status"] == "PENDING":
                return self._send(409, {"ok": False,
                    "error": "COMMAND_OUTCOME_INDETERMINATE",
                    "receipt_id": receipt["receipt_id"]})
            return self._send(receipt["http_status"], receipt["result"])
        try:
            result = adapter.execute(
                candidate_id=candidate_id, expected_revision=expected_revision,
                principal_id=session.principal.principal_id)
            result["receipt_id"] = receipt["receipt_id"]
            self.server.auth_store.finish_command(
                receipt["receipt_id"], status="SUCCEEDED", http_status=200,
                result=result)
            return self._send(200, result)
        except CommandRejected:
            result = {"ok": False, "error": "CANONICAL_CONFLICT",
                      "receipt_id": receipt["receipt_id"]}
            self.server.auth_store.finish_command(
                receipt["receipt_id"], status="REJECTED", http_status=409,
                result=result)
            return self._send(409, result)
        except Exception:
            result = {"ok": False, "error": "COMMAND_FAILED",
                      "receipt_id": receipt["receipt_id"]}
            self.server.auth_store.finish_command(
                receipt["receipt_id"], status="FAILED", http_status=500,
                result=result)
            return self._send(500, result)

    def _work_submit(self, goal_id: int):
        adapter = self.server.command_adapters.get("harness.task.create")
        if adapter is None or adapter.goal_id != goal_id:
            return self._send(404, {"ok": False, "error": "COMMAND_NOT_AVAILABLE"})
        try:
            session = self._authenticated_operator(require_csrf=True)
            self.server.auth_store.authorize(
                session, scope=adapter.required_scope,
                company_session_id=self.server.builder.scope.company_session_id,
                project_id=self.server.builder.scope.project_id)
            body = self._read_json_body()
            allowed = {"idempotency_key", "expected_revision", "instruction",
                       "acceptance_criteria"}
            required = allowed - {"acceptance_criteria"}
            if not isinstance(body, dict) or not required <= set(body) or not set(body) <= allowed:
                raise CommandEnvelopeError("command fields do not match contract")
            idempotency_key, expected_revision = validate_envelope(
                body, allowed_fields=set(body))
            if not isinstance(body["instruction"], str):
                raise CommandEnvelopeError("instruction invalid")
            instruction = body["instruction"]
            if not instruction.strip() or len(instruction) > adapter.MAX_INSTRUCTION_CHARS:
                raise CommandEnvelopeError("instruction invalid")
            structure_request(instruction,
                              acceptance_criteria=body.get("acceptance_criteria"))
            receipt = self.server.command_coordinator.reserve(
                session, command_name=adapter.command_name,
                target_type=adapter.target_type, target_id=goal_id,
                idempotency_key=idempotency_key,
                expected_revision=expected_revision, payload=body)
        except AuthenticationError:
            return self._send(401, {"ok": False, "error": "AUTHENTICATION_REQUIRED"})
        except AuthorizationError:
            return self._send(403, {"ok": False, "error": "COMMAND_SCOPE_DENIED"})
        except (ValueError, TypeError, CommandEnvelopeError):
            return self._send(400, {"ok": False, "error": "INVALID_COMMAND"})
        except IdempotencyConflict:
            return self._send(409, {"ok": False, "error": "IDEMPOTENCY_CONFLICT"})
        if not receipt["created"]:
            if receipt["status"] == "PENDING":
                return self._send(409, {"ok": False,
                    "error": "COMMAND_OUTCOME_INDETERMINATE",
                    "receipt_id": receipt["receipt_id"]})
            return self._send(receipt["http_status"], receipt["result"])
        try:
            result = adapter.execute(
                instruction=instruction, expected_revision=expected_revision,
                canonical_actor=session.principal.canonical_actor,
                acceptance_criteria=body.get("acceptance_criteria"))
            result["receipt_id"] = receipt["receipt_id"]
            result["work_request_id"] = receipt["receipt_id"]
            self.server.auth_store.finish_command(
                receipt["receipt_id"], status="SUCCEEDED", http_status=201,
                result=result)
            return self._send(201, result)
        except CommandRejected:
            result = {"ok": False, "error": "CANONICAL_CONFLICT",
                      "receipt_id": receipt["receipt_id"]}
            self.server.auth_store.finish_command(
                receipt["receipt_id"], status="REJECTED", http_status=409,
                result=result)
            return self._send(409, result)
        except Exception:
            result = {"ok": False, "error": "COMMAND_FAILED",
                      "receipt_id": receipt["receipt_id"]}
            self.server.auth_store.finish_command(
                receipt["receipt_id"], status="FAILED", http_status=500,
                result=result)
            return self._send(500, result)

    def _local_runner(self, action):
        """Native outbound client only; never a localhost-trust/CORS shortcut."""
        adapter=self.server.verification_adapter
        if adapter is None:return self._send(404,{'error':'NOT_AVAILABLE'})
        try:
            if self.headers.get('Origin') is not None:
                raise AuthorizationError('Native client required')
            body=self._read_json_body()
            if action=='exchange':
                if set(body)!={'pairing_code','device_secret'}:raise ValueError('Exact pairing proof required')
                credential,session,binding=self.server.auth_store.runner_exchange(body['pairing_code'],body['device_secret'])
                return self._send(200,{'credential':credential,'expires_at':session.expires_at,
                    'runner_id':binding['runner_id'],'project_id':binding['project_id'],
                    'company_id':session.principal.company_id,
                    'principal_id':binding['principal_id'],'company_session_id':binding['company_session_id']})
            if action not in {'poll','start','lease','result'}:return self._send(404,{'error':'NOT_FOUND'})
            header=self.headers.get('Authorization','')
            if not header.startswith('Bearer '):raise AuthenticationError('Runner credential required')
            session,binding=self.server.auth_store.runner_session(header[7:])
            return self._send(200,adapter.runners.transport(session,binding,action,body))
        except AuthenticationError:return self._send(401,{'error':'RUNNER_REAUTH_REQUIRED'})
        except AuthorizationError:return self._send(403,{'error':'RUNNER_SCOPE_DENIED'})
        except (ValueError,TypeError):return self._send(409,{'error':'RUNNER_REQUEST_REJECTED'})
        except Exception:return self._send(503,{'error':'RUNNER_UNAVAILABLE'})

    def _verification(self, method, path):
        adapter = self.server.verification_adapter
        if adapter is None:
            return self._send(404, {"error":"NOT_AVAILABLE"})
        from harness.verification_contract import ContractError
        from harness.execution_authority import OutcomeRejected
        from company.project_source import ProjectSourceError
        from knowledge.errors import KnowledgeError
        receipt = None
        try:
            session = self._authenticated_operator(require_csrf=method=="POST")
            parts = path.strip("/").split("/")
            if method == "GET" and parts == ["api","verification"]:
                return self._send(200, adapter.projects(session))
            if len(parts)<4 or parts[:3] != ["api","verification","projects"] or not parts[3].isdigit():
                return self._send(404,{"error":"NOT_FOUND"})
            project_id = int(parts[3])
            if parts[4:]==['agents'] and method=='GET':
                return self._send(200,adapter.agent_catalog(session,project_id))
            if parts[4:]==['agent-plan'] and method=='POST':
                return self._send(200,adapter.agent_plan(session,project_id,self._read_json_body()))
            if parts[4:5]==['runners']:
                if method=='GET' and len(parts)==5:
                    return self._send(200,adapter.runners.view(session,project_id))
                actions={'pair':{'runner_request','consent'},'disconnect':{'runner_id'},
                         'request':{'task_id','runner_id','context_id','consent'}}
                if method!='POST' or len(parts)!=6 or parts[5] not in actions:
                    return self._send(404,{'error':'NOT_FOUND'})
                action=parts[5];adapter.runners._user(session,project_id)
                body=self._read_json_body()
                key,revision=validate_envelope(body,allowed_fields={'idempotency_key','expected_revision'}|actions[action])
                receipt=self.server.command_coordinator.reserve(session,command_name='local_runner.'+action,
                    target_type='runner_project',target_id=project_id,idempotency_key=key,expected_revision=revision,payload=body)
                if not receipt['created']:
                    return self._send(receipt['http_status'] or 409,receipt['result'] or {'error':'COMMAND_PENDING'})
                if action=='pair':result=adapter.runners.pair(session,project_id,body)
                elif action=='disconnect':result=adapter.runners.disconnect(session,project_id,body['runner_id'])
                else:result=adapter.runners.request(session,project_id,body['task_id'],body)
                # Display the one-use code once; never retain it as a command
                # receipt, Evidence or browser-local persistent credential.
                recorded={k:v for k,v in result.items() if k!='exchange_code'}
                self.server.auth_store.finish_command(receipt['receipt_id'],status='SUCCEEDED',http_status=200,result=recorded)
                return self._send(200,{**result,'receipt_id':receipt['receipt_id']})
            if parts[4:5] == ["knowledge"]:
                from .knowledge import KnowledgeWorkspace
                knowledge = KnowledgeWorkspace(adapter)
                if len(parts)==8 and parts[5]=='tasks' and parts[6].isdigit() and parts[7]=='context':
                    task_id=int(parts[6])
                    if method=='GET':
                        return self._send(200,knowledge.task_context(session,project_id,task_id))
                    if method=='POST':
                        knowledge.require_manage(session,project_id)
                        adapter._task(session,project_id,task_id)
                        body=self._read_json_body()
                        key,revision=validate_envelope(body,allowed_fields={'idempotency_key','expected_revision','consent','selected_raw','include_canonical'})
                        receipt=self.server.command_coordinator.reserve(session,command_name='knowledge.task_context',
                            target_type='knowledge_task',target_id=task_id,idempotency_key=key,expected_revision=revision,payload=body)
                        if not receipt['created']:
                            return self._send(receipt['http_status'] or 409,receipt['result'] or {'error':'COMMAND_PENDING'})
                        result=knowledge.prepare_task_context(session,project_id,task_id,body,receipt['receipt_id'])
                        self.server.auth_store.finish_command(receipt['receipt_id'],status='SUCCEEDED',http_status=200,result=result)
                        return self._send(200,result)
                    return self._send(404,{'error':'NOT_FOUND'})
                if method == "GET" and len(parts) == 5:
                    return self._send(200, knowledge.overview(session, project_id))
                if method == "GET" and parts[5:] == ["managed-context"]:
                    return self._send(200, knowledge.managed_context(session, project_id))
                if method == "POST" and parts[5:] == ["preview"]:
                    return self._send(200, knowledge.preview(session, project_id, self._read_json_body()))
                if method == "POST" and parts[5:] == ["context-preview"]:
                    return self._send(200, knowledge.context_preview(session, project_id, self._read_json_body()))
                managed_actions={'import':{'files'},'archive':{'note_id'},'restore':{'note_id','version'},'disconnect':set(),'reconnect':set()}
                if method == 'POST' and len(parts)==6 and parts[5] in managed_actions:
                    action=parts[5];knowledge.require_manage(session,project_id)
                    body=self._read_json_body()
                    key,revision=validate_envelope(body,allowed_fields={'idempotency_key','expected_revision','consent','storage_policy'}|managed_actions[action])
                    receipt=self.server.command_coordinator.reserve(session,command_name='knowledge.'+action,
                        target_type='knowledge_project',target_id=project_id,idempotency_key=key,
                        expected_revision=revision,payload=body)
                    if not receipt['created']:
                        return self._send(receipt['http_status'] or 409,receipt['result'] or {'error':'COMMAND_PENDING'})
                    result=knowledge.mutate(session,project_id,action,body,receipt['receipt_id'])
                    result={'ok':True,**result,'receipt_id':receipt['receipt_id']}
                    self.server.auth_store.finish_command(receipt['receipt_id'],status='SUCCEEDED',http_status=200,result=result)
                    return self._send(200,result)
                return self._send(404, {"error": "NOT_FOUND"})
            if method=="GET" and len(parts)==4:
                return self._send(200,adapter.context(session,project_id))
            if method=="GET" and len(parts)==6 and parts[4]=="tasks" and parts[5].isdigit():
                return self._send(200,adapter.detail(session,project_id,int(parts[5])))
            action = ("draft" if len(parts)==5 and parts[4]=="drafts" else
                      parts[6] if len(parts)==7 and parts[4]=="tasks" and parts[5].isdigit() else "")
            fields={"draft":{"instruction","criteria","target_commit","parent_task_id","agent_plan_hash","agent_replacements"},
                    "approve":{"max_micros","project_limit_micros"},"request":set(),"cancel":set()}
            if method!="POST" or action not in fields:
                return self._send(404,{"error":"NOT_FOUND"})
            adapter._authorize(session, project_id, "harness.task.create" if action=="draft" else "harness.task.start")
            body=self._read_json_body()
            allowed={"idempotency_key","expected_revision"}|fields[action]
            if action=='draft' and 'agent_plan_hash' not in body and 'agent_replacements' not in body:
                allowed-= {'agent_plan_hash','agent_replacements'}
            key, revision=validate_envelope(body,allowed_fields=allowed)
            command="verification."+action
            receipt=self.server.command_coordinator.reserve(session,command_name=command,
                target_type="verification_project" if action=="draft" else "verification_task",
                target_id=project_id if action=="draft" else int(parts[5]),idempotency_key=key,
                expected_revision=revision,payload=body)
            if not receipt["created"]:
                return self._send(receipt["http_status"] or 409,receipt["result"] or {"error":"COMMAND_PENDING"})
            if action=="draft":
                result=adapter.create(session,project_id,body)
            elif action=="approve":
                result=adapter.approve(session,project_id,int(parts[5]),body,receipt["receipt_id"])
            elif action=="request":
                result=adapter.request(session,project_id,int(parts[5]),body)
            else:
                result=adapter.cancel(session,project_id,int(parts[5]),body)
            result={"ok":True,**result,"receipt_id":receipt["receipt_id"]}
            code=201 if action=="draft" else 200
            self.server.auth_store.finish_command(receipt["receipt_id"],status="SUCCEEDED",http_status=code,result=result)
            return self._send(code,result)
        except AuthenticationError:
            code,result=401,{"error":"AUTHENTICATION_REQUIRED"}
        except AuthorizationError:
            code,result=403,{"error":"COMMAND_SCOPE_DENIED"}
        except IdempotencyConflict:
            code,result=409,{"error":"IDEMPOTENCY_CONFLICT"}
        except (ContractError,ProjectSourceError,SourceReadError,OutcomeRejected) as exc:
            code,result=409,{"error":"VERIFICATION_BLOCKED","detail":str(exc) if isinstance(exc,ContractError) else "Project connection unavailable"}
        except KnowledgeError:
            code,result=409,{'error':'KNOWLEDGE_CONFLICT','detail':'Knowledge changed or is unavailable. Reload before approving; no automatic overwrite.'}
        except (ValueError,TypeError,CommandEnvelopeError):
            code,result=400,{"error":"INVALID_COMMAND"}
        except Exception:
            code,result=500,{"error":"COMMAND_FAILED"}
        if receipt and receipt.get("created"):
            self.server.auth_store.finish_command(receipt["receipt_id"],status="REJECTED" if code<500 else "FAILED",http_status=code,result=result)
        return self._send(code,result)

    def _read_json_body(self):
        if self.headers.get_content_type() != "application/json":
            raise ValueError("JSON required")
        try:
            length = int(self.headers.get("Content-Length", "0"))
        except ValueError as exc:
            raise ValueError("invalid length") from exc
        if length < 1 or length > MAX_COMMAND_BODY_BYTES:
            raise ValueError("invalid request size")
        value = json.loads(self.rfile.read(length))
        if not isinstance(value, dict):
            raise ValueError("object required")
        return value

    def _events(self, query):
        # No id/Last-Event-ID: this stream cannot replay canonical truth.
        once = query.get("once", ["0"])[0] == "1"
        self.send_response(200)
        self._headers()
        self.send_header("Content-Type", "text/event-stream; charset=utf-8")
        self.send_header("Connection", "close" if once else "keep-alive")
        self.send_header("X-Accel-Buffering", "no")
        self.end_headers()
        generation = self.server.invalidation.generation
        self._write_event("connected", self.server.invalidation.connected_event())
        if once:
            return
        try:
            while True:
                generation, event = self.server.invalidation.wait_after(
                    generation, self.server.heartbeat_interval)
                if event is None:
                    self._write_event("heartbeat", {"type": "heartbeat",
                                                     "emitted_at": _now()})
                else:
                    self._write_event("snapshot_invalidated", event)
        except (BrokenPipeError, ConnectionResetError):
            return

    def _write_event(self, name, value):
        payload = _json_bytes(value)
        if len(payload) > MAX_SSE_EVENT_BYTES:
            payload = _json_bytes({"type": name, "error": "event_too_large"})
        self.wfile.write(b"event: " + name.encode("ascii") + b"\n")
        self.wfile.write(b"data: " + payload + b"\n\n")
        self.wfile.flush()

    def _static(self, path):
        name = "index.html" if path == "/" else path.removeprefix("/static/")
        file = STATIC_FILES.get(name)
        if file is None:
            return self._send(404, {"ok": False, "error": "NOT_FOUND"})
        kind = {".html": "text/html; charset=utf-8", ".js": "text/javascript; charset=utf-8",
                ".css": "text/css; charset=utf-8", ".txt": "text/plain; charset=utf-8",
                ".md": "text/markdown; charset=utf-8", ".json": "application/json; charset=utf-8",
                ".glb": "model/gltf-binary", ".jpg": "image/jpeg", ".png": "image/png",
                ".webp": "image/webp"}[file.suffix]
        return self._send(200, file.read_bytes(), content_type=kind)

    def _mutation_forbidden(self):
        self._send(405, {"ok": False, "error": "READ_ONLY_MONITOR"})

    do_PUT = do_PATCH = do_DELETE = _mutation_forbidden


def _parse_http_time(value: str) -> datetime:
    return datetime.fromisoformat(value).astimezone(timezone.utc)


def _trusted_origin(value: str) -> str:
    """Validate one exact HTTPS reverse-proxy origin; wildcards are forbidden."""
    if not isinstance(value, str) or not value or value != value.lower() or "*" in value:
        raise ValueError("trusted origin must be one exact lowercase HTTPS origin")
    parsed = urlparse(value)
    if (parsed.scheme != "https" or not parsed.hostname or parsed.username
            or parsed.password or parsed.path not in {"", "/"}
            or parsed.params or parsed.query or parsed.fragment):
        raise ValueError("trusted origin must be one exact HTTPS origin without a path")
    normalized = f"https://{parsed.netloc}"
    if value.rstrip("/") != normalized:
        raise ValueError("trusted origin is not canonical")
    return normalized


def _clarification_path(path: str):
    parts = path.strip("/").split("/")
    if (len(parts) == 8 and
            parts[:4] == ["api", "commands", "company", "projects"] and
            parts[5] == "clarifications" and
            parts[7] in {"answer", "answer-context"} and
            parts[6] and len(parts[6]) <= 80 and
            all(char.isalnum() or char in "_-" for char in parts[6])):
        try:
            project_id = int(parts[4])
        except ValueError:
            return None
        if project_id > 0:
            return parts[7], project_id, parts[6]
    return None


def _command_path(path: str):
    parts = path.strip("/").split("/")
    if len(parts) == 6 and parts[:4] == ["api", "commands", "harness", "tasks"]:
        try:
            task_id = int(parts[4])
        except ValueError:
            return None
        if task_id > 0 and parts[5] in {"unblock", "unblock-context"}:
            return parts[5], task_id
    if len(parts) == 6 and parts[:4] == ["api", "commands", "company", "projects"]:
        try:
            project_id = int(parts[4])
        except ValueError:
            return None
        if project_id > 0 and parts[5] in {"approval", "approval-context"}:
            return parts[5], project_id
    if len(parts) == 6 and parts[:4] == ["api", "commands", "harness", "goals"]:
        try:
            goal_id = int(parts[4])
        except ValueError:
            return None
        if goal_id > 0 and parts[5] in {"work", "work-context"}:
            return parts[5], goal_id
    return None


def _trust_root_path(path: str):
    parts = path.strip("/").split("/")
    if (len(parts) == 6 and parts[:4] == ["api", "commands", "trust-root", "candidates"]
            and parts[5] in {"adoption-context", "adopt"}
            and parts[4].startswith("tra_") and len(parts[4]) == 28
            and all(char in "0123456789abcdef" for char in parts[4][4:])):
        return parts[5], parts[4]
    return None


def _task_detail_path(path: str):
    parts = path.strip("/").split("/")
    if len(parts) == 3 and parts[:2] == ["api", "tasks"]:
        try:
            task_id = int(parts[2])
        except ValueError:
            return None
        return task_id if task_id > 0 else None
    return None


def _receipt_path(path: str):
    parts = path.strip("/").split("/")
    if len(parts) == 4 and parts[:3] == ["api", "commands", "receipts"]:
        value = parts[3]
        if value.startswith("wcr_") and len(value) <= 80:
            return value
    return None


class UnixMonitorServer(MonitorServer):
    """Same command plane, Unix transport so Serve's identity cannot be spoofed."""
    address_family = getattr(socket, 'AF_UNIX', None)

    def __init__(self, *args, **kwargs):
        if os.name != 'posix' or self.address_family is None:
            raise OSError('Private Unix monitor transport unavailable on this platform')
        super().__init__(*args, **kwargs)

    def server_bind(self):
        self.socket.bind(self.server_address)
        os.chmod(self.server_address, 0o600)
        self.server_name = "localhost"
        self.server_port = 8765  # Host allowlist only; no TCP listener exists.
        self._socket_inode = Path(self.server_address).stat().st_ino

    def server_close(self):
        super().server_close()
        path = Path(self.server_address)
        if path.exists() and path.stat().st_ino == getattr(self, "_socket_inode", None):
            path.unlink()


def serve(*, builder, organization_builder=None, office_builder=None,
          task_detail_builder=None,
          auth_store=None,
          command_adapters=None,
          trusted_origins=(),
          trust_root_tailnet_login=None,
          verification_adapter=None,
          unix_socket=None,
          host="127.0.0.1", port=8765,
          poll_interval=DEFAULT_POLL_INTERVAL,
          heartbeat_interval=DEFAULT_HEARTBEAT_INTERVAL):
    if host not in {"127.0.0.1", "localhost", "::1"}:
        raise ValueError("read-only monitor binds to loopback only")
    server_type = UnixMonitorServer if unix_socket else MonitorServer
    address = str(Path(unix_socket).absolute()) if unix_socket else (host, port)
    return server_type(address, builder=builder,
                         organization_builder=organization_builder,
                         office_builder=office_builder,
                         task_detail_builder=task_detail_builder,
                         auth_store=auth_store,
                         command_adapters=command_adapters,
                         trusted_origins=trusted_origins,
                         trust_root_tailnet_login=trust_root_tailnet_login,
                         verification_adapter=verification_adapter,
                         poll_interval=poll_interval,
                         heartbeat_interval=heartbeat_interval)
