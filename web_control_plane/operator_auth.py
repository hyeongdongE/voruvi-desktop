"""Local HumanPrincipal authentication for the Web Control Plane.

This store owns authentication credentials only.  It is deliberately separate
from canonical Company state and cannot create HumanPrincipal identities: those
are pre-provisioned in ``human_principals.json``.
"""
from __future__ import annotations

from dataclasses import dataclass, field
from datetime import datetime, timedelta, timezone
import hashlib
import hmac
import json
import os
from pathlib import Path
import secrets
import socket
import sqlite3
import struct
from typing import Iterable


AUTH_SCHEMA_VERSION = 1
DEFAULT_PRINCIPAL_PATH = Path(__file__).with_name("human_principals.json")
DEFAULT_EXCHANGE_TTL_SECONDS = 300
DEFAULT_SESSION_TTL_SECONDS = 1800
MAX_EXCHANGE_TTL_SECONDS = 600
MAX_SESSION_TTL_SECONDS = 3600
COOKIE_NAME = "aicp_operator"
RUNNER_SCOPE = 'local_runner.execute'


def _witnessed(scopes):
    return bool({'trust_root.adopt', RUNNER_SCOPE}.intersection(scopes))


class AuthConfigError(ValueError):
    """The pre-provisioned HumanPrincipal registry is invalid."""


class AuthStoreError(RuntimeError):
    """The operator authentication store is unavailable or invalid."""


class AuthenticationError(PermissionError):
    """A credential is invalid, expired, used, or revoked."""


class AuthorizationError(PermissionError):
    """An authenticated principal is outside the required scope."""


class IdempotencyConflict(RuntimeError):
    """An idempotency key was reused for a different request."""


def _utcnow() -> datetime:
    return datetime.now(timezone.utc)


def _iso(value: datetime) -> str:
    return value.astimezone(timezone.utc).isoformat(timespec="seconds")


def _parse_time(value: str) -> datetime:
    return datetime.fromisoformat(value).astimezone(timezone.utc)


def _hash_secret(value: str) -> str:
    return hashlib.sha256(value.encode("utf-8")).hexdigest()


def _json(value) -> str:
    return json.dumps(value, ensure_ascii=False, sort_keys=True,
                      separators=(",", ":"))


def _required_text(value, label: str) -> str:
    if not isinstance(value, str) or not value.strip():
        raise AuthConfigError(f"{label} must be a non-empty string")
    return value.strip()


def verified_tailscale_peer(connection) -> dict:
    """Derive proof from the live kernel socket, never caller-supplied metadata."""
    if not isinstance(connection, socket.socket) or connection.family != socket.AF_UNIX:
        raise AuthenticationError("Tailscale Serve Unix transport required")
    try:
        pid, uid, gid = struct.unpack("3i", connection.getsockopt(
            socket.SOL_SOCKET, socket.SO_PEERCRED, struct.calcsize("3i")))
        name = Path(f"/proc/{pid}/comm").read_text().strip()
    except (OSError, ValueError) as exc:
        raise AuthenticationError("Tailscale peer unavailable") from exc
    if uid != 0 or name != "tailscaled":
        raise AuthenticationError("request is not from the trusted Tailscale daemon")
    return {"peer_pid": pid, "peer_uid": uid, "peer_gid": gid, "peer_process": name}


@dataclass(frozen=True)
class HumanPrincipal:
    principal_id: str
    display_name: str
    allowed_scopes: frozenset[str]
    company_id: str
    tailscale_login: str | None = None

    @property
    def canonical_actor(self) -> str:
        """Stable server-derived label for sanctioned canonical commands."""
        return f"human-principal:{self.principal_id}"


@dataclass(frozen=True)
class OperatorSession:
    session_id: str
    principal: HumanPrincipal
    company_session_id: str
    scopes: frozenset[str]
    project_ids: frozenset[int]
    task_ids: frozenset[int]
    issued_at: str
    expires_at: str
    csrf_token: str | None = None
    _credential: str | None = field(default=None, repr=False, compare=False)

    def public(self) -> dict:
        return {
            "session_id": self.session_id,
            "principal": {
                "principal_id": self.principal.principal_id,
                "display_name": self.principal.display_name,
            },
            "company_id": self.principal.company_id,
            "company_session_id": self.company_session_id,
            "scopes": sorted(self.scopes),
            "project_ids": sorted(self.project_ids),
            "task_ids": sorted(self.task_ids),
            "issued_at": self.issued_at,
            "expires_at": self.expires_at,
        }


class PrincipalRegistry:
    def __init__(self, path: Path | str = DEFAULT_PRINCIPAL_PATH) -> None:
        self.path = Path(path)

    def load(self) -> dict[str, HumanPrincipal]:
        try:
            raw = json.loads(self.path.read_text(encoding="utf-8"))
        except (OSError, UnicodeError, ValueError, TypeError) as exc:
            raise AuthConfigError("HumanPrincipal registry unavailable") from exc
        if not isinstance(raw, dict) or raw.get("schema_version") != 1:
            raise AuthConfigError("unsupported HumanPrincipal registry schema")
        company_id = _required_text(raw.get("company_id"), "company_id")
        items = raw.get("principals")
        if not isinstance(items, list) or not items:
            raise AuthConfigError("principals must be a non-empty list")
        principals: dict[str, HumanPrincipal] = {}
        display_names: set[str] = set()
        for item in items:
            if not isinstance(item, dict):
                raise AuthConfigError("principal must be an object")
            principal_id = _required_text(item.get("principal_id"), "principal_id")
            display_name = _required_text(item.get("display_name"), "display_name")
            scopes = item.get("allowed_scopes")
            if item.get("enabled") is not True:
                continue
            if (not isinstance(scopes, list) or not scopes
                    or any(not isinstance(scope, str) or not scope.strip()
                           for scope in scopes)):
                raise AuthConfigError("allowed_scopes must be non-empty strings")
            normalized = frozenset(scope.strip() for scope in scopes)
            if principal_id in principals or display_name in display_names:
                raise AuthConfigError("duplicate HumanPrincipal identity")
            if any(scope == "*" or scope.endswith(".*") for scope in normalized):
                raise AuthConfigError("wildcard command scopes are forbidden")
            principals[principal_id] = HumanPrincipal(
                principal_id, display_name, normalized, company_id,
                _required_text(item["tailscale_login"], "tailscale_login")
                if item.get("tailscale_login") is not None else None)
            display_names.add(display_name)
        if not principals:
            raise AuthConfigError("no enabled HumanPrincipal")
        return principals


class OperatorAuthStore:
    """Hashed, short-lived credential store outside canonical Company truth."""

    def __init__(self, path: Path | str, *,
                 principals: PrincipalRegistry | None = None,
                 canonical_root: Path | str | None = None) -> None:
        self.path = Path(path)
        self.registry = principals or PrincipalRegistry()
        self._canonical_root = Path(canonical_root).resolve() if canonical_root is not None else None

    def _connect(self) -> sqlite3.Connection:
        conn = sqlite3.connect(self.path, timeout=10)
        conn.row_factory = sqlite3.Row
        conn.execute("PRAGMA foreign_keys=ON")
        return conn

    @property
    def company_root(self) -> Path:
        if self._canonical_root is not None:
            return self._canonical_root
        if self.path.parent.name == "_workspace" and self.path.name == "web_operator_auth.db":
            return self.path.parent.parent.resolve()
        raise AuthStoreError("TrustRoot audit requires explicit canonical Company root")

    def _record_witness(self, identity: str, payload: dict) -> None:
        """Hash-register safe audit bytes in the EXISTING canonical Evidence ledger.

        This is a cross-store integrity witness, not a new authority store. A DB
        row alone cannot establish authentication. No raw credential/CSRF is saved.
        Hostile same-UID modification of both canonical stores remains outside the
        accepted LEGACY boundary; no OS isolation is claimed here.
        """
        from company_session.store import SessionStore
        path = self.company_root / "_workspace/web-auth-evidence" / (identity + ".json")
        path.parent.mkdir(parents=True, exist_ok=True)
        with path.open("x", encoding="utf-8") as stream:
            stream.write(_json(payload))
        store = SessionStore(self.company_root)
        sid = payload["company_session_id"]
        store.register_evidence(sid, artifact_path=str(path.relative_to(self.company_root)),
            provider="web", producer="authenticated-web-command-plane", status="VERIFIED",
            validator="web-auth-provenance-v1", expected_version=store.state_version(sid))

    def _read_witness(self, identity: str) -> dict:
        if not isinstance(identity, str) or not identity or any(
                char not in "abcdefghijklmnopqrstuvwxyz0123456789_" for char in identity):
            raise AuthenticationError("invalid authentication witness identity")
        relative = "_workspace/web-auth-evidence/" + identity + ".json"
        try:
            raw = (self.company_root / relative).read_bytes()
            with sqlite3.connect(f"file:{self.company_root / '_workspace/harness.db'}?mode=ro", uri=True) as conn:
                rows = conn.execute("SELECT e.company_session_id,e.artifact_hash,e.producer,e.validator,e.status "
                    "FROM company_evidence_provenance e JOIN company_artifacts a ON a.artifact_id=e.artifact_id "
                    "WHERE a.path=?", (relative,)).fetchall()
            payload = json.loads(raw)
            if (len(rows) != 1 or rows[0] != (payload["company_session_id"],
                    hashlib.sha256(raw).hexdigest(), "authenticated-web-command-plane",
                    "web-auth-provenance-v1", "VERIFIED")):
                raise AuthenticationError("authentication witness integrity mismatch")
            return payload
        except (OSError, sqlite3.Error, ValueError, KeyError, TypeError) as exc:
            raise AuthenticationError("authentication witness unavailable") from exc

    def _has_witness(self, identity: str) -> bool:
        # Consult the canonical index too: deleting the file is not revocation
        # cancellation or permission to replay an already consumed credential.
        with sqlite3.connect(f"file:{self.company_root / '_workspace/harness.db'}?mode=ro", uri=True) as conn:
            return conn.execute("SELECT 1 FROM company_artifacts WHERE path=?",
                ("_workspace/web-auth-evidence/" + identity + ".json",)).fetchone() is not None

    @staticmethod
    def _session_binding(row) -> dict:
        return {key: row[key] for key in (
            "session_id", "credential_hash", "principal_id", "company_id", "company_session_id",
            "scopes_json", "project_ids_json", "task_ids_json", "issued_at", "expires_at")}

    def verify_session_provenance(self, session_id: str) -> dict:
        with self._connect() as conn:
            row = conn.execute("SELECT * FROM operator_sessions WHERE session_id=?", (session_id,)).fetchone()
        proof = self._read_witness(session_id)
        if row is None or proof.get("session") != self._session_binding(row):
            raise AuthenticationError("authenticated session provenance mismatch")
        if proof.get("authentication_method") not in {"LOCAL_EXCHANGE", "TAILSCALE_SERVE_UNIX_PEER"}:
            raise AuthenticationError("unproven authentication method")
        principal = self._principal(row["principal_id"])
        if (principal.company_id != row["company_id"] or
                not set(json.loads(row["scopes_json"])) <= principal.allowed_scopes):
            raise AuthorizationError("authenticated principal policy changed")
        if proof["authentication_method"] == "LOCAL_EXCHANGE":
            issued = self._read_witness(proof["grant_id"])
            if issued.get("grant") != proof.get("grant"):
                raise AuthenticationError("exchange provenance mismatch")
            consumed = self._read_witness(proof["grant_id"] + "_consumed")
            if consumed.get("session_id") != session_id:
                raise AuthenticationError("exchange consumption provenance mismatch")
        elif (proof.get("transport", {}).get("peer_uid") != 0 or
                proof.get("transport", {}).get("peer_process") != "tailscaled" or
                proof.get("login") != proof.get("expected_login") or not proof.get("login") or
                proof.get("login") != principal.tailscale_login):
            raise AuthenticationError("Tailscale authentication provenance mismatch")
        return proof

    def verified_command_receipt(self, receipt_id: str) -> dict:
        with self._connect() as conn:
            row = conn.execute("SELECT * FROM command_audit_receipts WHERE receipt_id=?", (receipt_id,)).fetchone()
        if row is None:
            raise AuthenticationError("approval receipt missing")
        proof = self._read_witness(receipt_id)
        if proof.get("receipt") != dict(row):
            raise AuthenticationError("approval receipt integrity mismatch")
        auth = self.verify_session_provenance(row["operator_session_id"])
        binding = auth["session"]
        if (binding["principal_id"] != row["principal_id"] or binding["company_id"] != row["company_id"] or
                binding["company_session_id"] != row["company_session_id"] or
                not _parse_time(binding["issued_at"]) <= _parse_time(row["created_at"]) <=
                    _parse_time(row["completed_at"]) < _parse_time(binding["expires_at"])):
            raise AuthenticationError("approval authentication/time binding mismatch")
        if self._has_witness(row["operator_session_id"] + "_revoked"):
            revoked = self._read_witness(row["operator_session_id"] + "_revoked")
            if _parse_time(revoked["revoked_at"]) <= _parse_time(row["created_at"]):
                raise AuthenticationError("approval used revoked authentication")
        return {**dict(row), "auth_provenance": auth}

    def bootstrap(self) -> None:
        """Explicit CLI-only schema creation; monitor startup never calls this."""
        self.registry.load()
        self.path.parent.mkdir(parents=True, exist_ok=True)
        if not self.path.exists():
            try:
                descriptor = os.open(
                    self.path, os.O_CREAT | os.O_EXCL | os.O_RDWR, 0o600)
            except FileExistsError:
                pass
            else:
                os.close(descriptor)
        with self._connect() as conn:
            conn.executescript("""
                CREATE TABLE IF NOT EXISTS auth_meta (
                    key TEXT PRIMARY KEY,
                    value TEXT NOT NULL
                );
                CREATE TABLE IF NOT EXISTS exchange_grants (
                    grant_id TEXT PRIMARY KEY,
                    credential_hash TEXT NOT NULL UNIQUE,
                    principal_id TEXT NOT NULL,
                    company_id TEXT NOT NULL,
                    company_session_id TEXT NOT NULL,
                    scopes_json TEXT NOT NULL,
                    project_ids_json TEXT NOT NULL,
                    task_ids_json TEXT NOT NULL,
                    issued_at TEXT NOT NULL,
                    expires_at TEXT NOT NULL,
                    used_at TEXT,
                    revoked_at TEXT
                );
                CREATE TABLE IF NOT EXISTS operator_sessions (
                    session_id TEXT PRIMARY KEY,
                    credential_hash TEXT NOT NULL UNIQUE,
                    csrf_hash TEXT NOT NULL,
                    principal_id TEXT NOT NULL,
                    company_id TEXT NOT NULL,
                    company_session_id TEXT NOT NULL,
                    scopes_json TEXT NOT NULL,
                    project_ids_json TEXT NOT NULL,
                    task_ids_json TEXT NOT NULL,
                    issued_at TEXT NOT NULL,
                    expires_at TEXT NOT NULL,
                    revoked_at TEXT
                );
                CREATE TABLE IF NOT EXISTS auth_audit_receipts (
                    receipt_id TEXT PRIMARY KEY,
                    event_type TEXT NOT NULL,
                    principal_id TEXT NOT NULL,
                    grant_id TEXT,
                    session_id TEXT,
                    occurred_at TEXT NOT NULL,
                    details_json TEXT NOT NULL
                );
                CREATE TABLE IF NOT EXISTS command_audit_receipts (
                    receipt_id TEXT PRIMARY KEY,
                    principal_id TEXT NOT NULL,
                    operator_session_id TEXT NOT NULL,
                    company_id TEXT NOT NULL,
                    company_session_id TEXT NOT NULL,
                    command_name TEXT NOT NULL,
                    target_type TEXT NOT NULL,
                    target_id INTEGER NOT NULL,
                    idempotency_hash TEXT NOT NULL,
                    request_hash TEXT NOT NULL,
                    expected_revision TEXT NOT NULL,
                    status TEXT NOT NULL,
                    http_status INTEGER,
                    result_json TEXT,
                    created_at TEXT NOT NULL,
                    completed_at TEXT,
                    UNIQUE(company_id, principal_id, idempotency_hash)
                );
            """)
            current = conn.execute(
                "SELECT value FROM auth_meta WHERE key='schema_version'").fetchone()
            if current is not None and int(current["value"]) != AUTH_SCHEMA_VERSION:
                raise AuthStoreError("unsupported operator auth schema")
            conn.execute(
                "INSERT OR IGNORE INTO auth_meta(key,value) VALUES('schema_version',?)",
                (str(AUTH_SCHEMA_VERSION),))
        os.chmod(self.path, 0o600)

    def validate_existing(self) -> None:
        self.registry.load()
        if not self.path.is_file():
            raise AuthStoreError("operator auth store is not bootstrapped")
        mode = self.path.stat().st_mode & 0o777
        if mode & 0o077:
            raise AuthStoreError("operator auth store permissions are too broad")
        try:
            with self._connect() as conn:
                row = conn.execute(
                    "SELECT value FROM auth_meta WHERE key='schema_version'").fetchone()
        except sqlite3.Error as exc:
            raise AuthStoreError("operator auth store invalid") from exc
        if row is None or int(row["value"]) != AUTH_SCHEMA_VERSION:
            raise AuthStoreError("unsupported operator auth schema")

    def _principal(self, principal_id: str) -> HumanPrincipal:
        principal = self.registry.load().get(principal_id)
        if principal is None:
            raise AuthorizationError("unknown or disabled HumanPrincipal")
        return principal

    @staticmethod
    def _bounded_ids(values: Iterable[int] | None) -> list[int]:
        result = sorted(set(int(value) for value in (values or [])))
        if any(value < 1 for value in result) or len(result) > 100:
            raise AuthorizationError("target binding is invalid")
        return result

    def issue_exchange(self, *, principal_id: str, company_session_id: str,
                       scopes: Iterable[str], project_ids: Iterable[int] | None = None,
                       task_ids: Iterable[int] | None = None,
                       ttl_seconds: int = DEFAULT_EXCHANGE_TTL_SECONDS) -> dict:
        self.validate_existing()
        principal = self._principal(principal_id)
        company_session_id = _required_text(company_session_id, "company_session_id")
        requested = frozenset(str(scope).strip() for scope in scopes)
        if not requested or "" in requested or not requested <= principal.allowed_scopes:
            raise AuthorizationError("requested command scope is not allowed")
        if not 1 <= int(ttl_seconds) <= MAX_EXCHANGE_TTL_SECONDS:
            raise AuthorizationError("exchange TTL is outside policy")
        projects = self._bounded_ids(project_ids)
        tasks = self._bounded_ids(task_ids)
        now = _utcnow(); expires = now + timedelta(seconds=int(ttl_seconds))
        grant_id = "og_" + secrets.token_hex(16)
        secret = secrets.token_urlsafe(32)
        credential = f"{grant_id}.{secret}"
        receipt_id = "oar_" + secrets.token_hex(16)
        with self._connect() as conn:
            conn.execute("""
                INSERT INTO exchange_grants VALUES(?,?,?,?,?,?,?,?,?,?,NULL,NULL)
            """, (grant_id, _hash_secret(credential), principal.principal_id,
                  principal.company_id, company_session_id, _json(sorted(requested)),
                  _json(projects), _json(tasks), _iso(now), _iso(expires)))
            conn.execute("INSERT INTO auth_audit_receipts VALUES(?,?,?,?,?,?,?)",
                         (receipt_id, "exchange_issued", principal.principal_id,
                          grant_id, None, _iso(now),
                          _json({"company_id": principal.company_id,
                                 "company_session_id": company_session_id,
                                 "scopes": sorted(requested),
                                 "project_ids": projects, "task_ids": tasks})))
            grant = dict(conn.execute("SELECT * FROM exchange_grants WHERE grant_id=?", (grant_id,)).fetchone())
        if _witnessed(requested):
            self._record_witness(grant_id, {"company_session_id": company_session_id,
                "authentication_method": "LOCAL_EXCHANGE_ISSUED",
                "grant": {k: v for k, v in grant.items() if k not in {"used_at", "revoked_at"}}})
        return {"exchange_code": credential, "grant_id": grant_id,
                "expires_at": _iso(expires), "principal_id": principal.principal_id}

    def exchange(self, credential: str, *,
                 session_ttl_seconds: int = DEFAULT_SESSION_TTL_SECONDS,
                 _runner_grant_id=None) -> tuple[str, OperatorSession]:
        self.validate_existing()
        if not isinstance(credential, str) or len(credential) > 256:
            raise AuthenticationError("invalid exchange credential")
        if not 1 <= int(session_ttl_seconds) <= MAX_SESSION_TTL_SECONDS:
            raise AuthenticationError("invalid session policy")
        now = _utcnow()
        digest = _hash_secret(credential)
        with self._connect() as conn:
            conn.execute("BEGIN IMMEDIATE")
            row = conn.execute(
                "SELECT * FROM exchange_grants WHERE credential_hash=?", (digest,)).fetchone()
            if (row is None or row["used_at"] is not None or row["revoked_at"] is not None
                    or _parse_time(row["expires_at"]) <= now):
                raise AuthenticationError("invalid or expired exchange credential")
            principal = self._principal(row["principal_id"])
            if principal.company_id != row["company_id"]:
                raise AuthenticationError("principal binding changed")
            grant = {k: v for k, v in dict(row).items() if k not in {"used_at", "revoked_at"}}
            if RUNNER_SCOPE in json.loads(row['scopes_json']) and _runner_grant_id != row['grant_id']:
                raise AuthenticationError('Device-bound Runner exchange required')
            if _witnessed(json.loads(row["scopes_json"])):
                if self._read_witness(row["grant_id"]).get("grant") != grant:
                    raise AuthenticationError("exchange grant integrity mismatch")
                if self._has_witness(row["grant_id"] + "_consumed") or self._has_witness(row["grant_id"] + "_revoked"):
                    raise AuthenticationError("exchange credential consumed or revoked")
            session_id = "ops_" + secrets.token_hex(16)
            token = f"{session_id}.{secrets.token_urlsafe(32)}"
            csrf = secrets.token_urlsafe(32)
            expires = now + timedelta(seconds=int(session_ttl_seconds))
            conn.execute("""
                INSERT INTO operator_sessions VALUES(?,?,?,?,?,?,?,?,?,?,?,NULL)
            """, (session_id, _hash_secret(token), _hash_secret(csrf),
                  principal.principal_id, principal.company_id,
                  row["company_session_id"], row["scopes_json"],
                  row["project_ids_json"], row["task_ids_json"],
                  _iso(now), _iso(expires)))
            changed = conn.execute(
                "UPDATE exchange_grants SET used_at=? WHERE grant_id=? AND used_at IS NULL",
                (_iso(now), row["grant_id"])).rowcount
            if changed != 1:
                raise AuthenticationError("exchange credential already used")
            conn.execute("INSERT INTO auth_audit_receipts VALUES(?,?,?,?,?,?,?)",
                         ("oar_" + secrets.token_hex(16), "browser_session_created",
                          principal.principal_id, row["grant_id"], session_id,
                          _iso(now), _json({"expires_at": _iso(expires)})))
            binding = self._session_binding(conn.execute("SELECT * FROM operator_sessions WHERE session_id=?", (session_id,)).fetchone())
        if _witnessed(json.loads(row["scopes_json"])):
            self._record_witness(row["grant_id"] + "_consumed", {"company_session_id": row["company_session_id"],
                "session_id": session_id, "occurred_at": _iso(now)})
            self._record_witness(session_id, {"company_session_id": row["company_session_id"],
                "authentication_method": "LOCAL_EXCHANGE", "session": binding,
                "grant_id": row["grant_id"], "grant": grant})
        session = OperatorSession(
            session_id, principal, row["company_session_id"],
            frozenset(json.loads(row["scopes_json"])),
            frozenset(json.loads(row["project_ids_json"])),
            frozenset(json.loads(row["task_ids_json"])),
            _iso(now), _iso(expires), csrf, token)
        return token, session

    def issue_tailscale_adoption_session(self, *, login: str,
                                         expected_login: str,
                                         company_session_id: str,
                                         transport=None) -> tuple[str, OperatorSession]:
        """Issue a TrustRoot-only session for the explicitly configured Serve identity.

        The HTTP adapter verifies SO_PEERCRED on the Serve Unix connection.
        Header/Host/Origin equality alone is NOT authentication.
        """
        self.validate_existing()
        transport = verified_tailscale_peer(transport)
        if (not isinstance(login, str) or not isinstance(expected_login, str)
                or not expected_login or not hmac.compare_digest(login, expected_login)):
            raise AuthenticationError("Tailscale login is not the configured Founder")
        principal = self._principal("human_founder")
        if not principal.tailscale_login or not hmac.compare_digest(expected_login, principal.tailscale_login):
            raise AuthenticationError("Tailscale login has no canonical Founder mapping")
        if "trust_root.adopt" not in principal.allowed_scopes:
            raise AuthorizationError("Founder cannot adopt TrustRoot")
        company_session_id = _required_text(company_session_id, "company_session_id")
        now = _utcnow()
        expires = now + timedelta(seconds=DEFAULT_SESSION_TTL_SECONDS)
        session_id = "ops_" + secrets.token_hex(16)
        token = f"{session_id}.{secrets.token_urlsafe(32)}"
        csrf = secrets.token_urlsafe(32)
        with self._connect() as conn:
            conn.execute("""
                INSERT INTO operator_sessions VALUES(?,?,?,?,?,?,?,?,?,?,?,NULL)
            """, (session_id, _hash_secret(token), _hash_secret(csrf),
                  principal.principal_id, principal.company_id,
                  company_session_id, _json(["trust_root.adopt"]),
                  _json([]), _json([]), _iso(now), _iso(expires)))
            conn.execute("INSERT INTO auth_audit_receipts VALUES(?,?,?,?,?,?,?)",
                         ("oar_" + secrets.token_hex(16),
                          "tailscale_serve_adoption_session_created",
                          principal.principal_id, None, session_id, _iso(now),
                          _json({"login": login, "company_session_id": company_session_id,
                                 "scope": "trust_root.adopt", "expires_at": _iso(expires),
                                 "assurance": "TAILSCALE_SERVE_UNIX_PEER", "transport": transport})))
            binding = self._session_binding(conn.execute("SELECT * FROM operator_sessions WHERE session_id=?", (session_id,)).fetchone())
        self._record_witness(session_id, {"company_session_id": company_session_id,
            "authentication_method": "TAILSCALE_SERVE_UNIX_PEER", "session": binding,
            "login": login, "expected_login": expected_login, "transport": transport})
        return token, OperatorSession(
            session_id, principal, company_session_id,
            frozenset({"trust_root.adopt"}), frozenset(), frozenset(),
            _iso(now), _iso(expires), csrf, token)

    @staticmethod
    def _credential_session_id(token: str) -> str:
        if not isinstance(token, str) or len(token) > 256 or "." not in token:
            raise AuthenticationError("invalid operator session")
        return token.split(".", 1)[0]

    def authenticate(self, token: str) -> OperatorSession:
        self.validate_existing()
        session_id = self._credential_session_id(token)
        now = _utcnow()
        with self._connect() as conn:
            row = conn.execute(
                "SELECT * FROM operator_sessions WHERE session_id=?", (session_id,)).fetchone()
        if (row is None or row["revoked_at"] is not None or _parse_time(row["expires_at"]) <= now
                or not hmac.compare_digest(row["credential_hash"], _hash_secret(token))):
            raise AuthenticationError("invalid operator session")
        principal = self._principal(row["principal_id"])
        if principal.company_id != row["company_id"]:
            raise AuthenticationError("principal binding changed")
        if _witnessed(json.loads(row["scopes_json"])):
            self.verify_session_provenance(session_id)
            if self._has_witness(session_id + "_revoked"):
                raise AuthenticationError("operator session revoked")
        return OperatorSession(
            row["session_id"], principal, row["company_session_id"],
            frozenset(json.loads(row["scopes_json"])),
            frozenset(json.loads(row["project_ids_json"])),
            frozenset(json.loads(row["task_ids_json"])),
            row["issued_at"], row["expires_at"], _credential=token)

    def verify_csrf(self, session_id: str, csrf_token: str) -> None:
        if not isinstance(csrf_token, str) or len(csrf_token) > 256:
            raise AuthenticationError("invalid CSRF token")
        with self._connect() as conn:
            row = conn.execute(
                "SELECT csrf_hash,revoked_at,expires_at FROM operator_sessions WHERE session_id=?",
                (session_id,)).fetchone()
        if (row is None or row["revoked_at"] is not None
                or _parse_time(row["expires_at"]) <= _utcnow()
                or not hmac.compare_digest(row["csrf_hash"], _hash_secret(csrf_token))):
            raise AuthenticationError("invalid CSRF token")

    def rotate_csrf(self, session: OperatorSession) -> str:
        """Issue a fresh in-memory browser CSRF token for an active session."""
        csrf = secrets.token_urlsafe(32)
        with self._connect() as conn:
            changed = conn.execute("""
                UPDATE operator_sessions SET csrf_hash=?
                WHERE session_id=? AND revoked_at IS NULL AND expires_at>?
            """, (_hash_secret(csrf), session.session_id,
                  _iso(_utcnow()))).rowcount
        if changed != 1:
            raise AuthenticationError("invalid operator session")
        return csrf

    def authorize(self, session: OperatorSession, *, scope: str,
                  company_session_id: str, project_id: int | None = None,
                  task_id: int | None = None) -> None:
        if scope not in session.scopes or scope not in session.principal.allowed_scopes:
            raise AuthorizationError("command scope denied")
        if scope == "trust_root.adopt":
            if session.principal.principal_id != "human_founder":
                raise AuthorizationError("Founder adoption authority required")
            live = self.authenticate(session._credential or "")
            if live.public() != session.public():
                raise AuthenticationError("caller-supplied principal is not authenticated")
            if self.verify_session_provenance(session.session_id)["authentication_method"] != "TAILSCALE_SERVE_UNIX_PEER":
                raise AuthorizationError("TrustRoot requires the configured authenticated Tailscale Founder path")
        if not hmac.compare_digest(session.company_session_id, company_session_id):
            raise AuthorizationError("Company Session binding denied")
        if project_id is not None and (not session.project_ids
                                       or int(project_id) not in session.project_ids):
            raise AuthorizationError("project target denied")
        if task_id is not None and (not session.task_ids
                                    or int(task_id) not in session.task_ids):
            raise AuthorizationError("task target denied")

    def revoke_session(self, session_id: str) -> bool:
        self.validate_existing()
        now = _iso(_utcnow())
        with self._connect() as conn:
            row = conn.execute(
                "SELECT * FROM operator_sessions WHERE session_id=?",
                (session_id,)).fetchone()
            if row is None:
                return False
            changed = conn.execute(
                "UPDATE operator_sessions SET revoked_at=? WHERE session_id=? AND revoked_at IS NULL",
                (now, session_id)).rowcount
            if changed:
                conn.execute("INSERT INTO auth_audit_receipts VALUES(?,?,?,?,?,?,?)",
                             ("oar_" + secrets.token_hex(16), "browser_session_revoked",
                              row["principal_id"], None, session_id, now, "{}"))
        if changed and _witnessed(json.loads(row["scopes_json"])):
            self._record_witness(session_id + "_revoked", {
                "company_session_id": row["company_session_id"], "revoked_at": now})
        return bool(changed)

    def revoke_grant(self, grant_id: str) -> bool:
        self.validate_existing()
        now = _iso(_utcnow())
        with self._connect() as conn:
            row = conn.execute(
                "SELECT * FROM exchange_grants WHERE grant_id=?", (grant_id,)).fetchone()
            if row is None:
                return False
            changed = conn.execute(
                "UPDATE exchange_grants SET revoked_at=? WHERE grant_id=? AND revoked_at IS NULL",
                (now, grant_id)).rowcount
            if changed:
                conn.execute("INSERT INTO auth_audit_receipts VALUES(?,?,?,?,?,?,?)",
                             ("oar_" + secrets.token_hex(16), "exchange_revoked",
                              row["principal_id"], grant_id, None, now, "{}"))
        if changed and _witnessed(json.loads(row["scopes_json"])):
            self._record_witness(grant_id + "_revoked", {
                "company_session_id": row["company_session_id"], "revoked_at": now})
        return bool(changed)

    def runner_pairing(self, session, project_id, request):
        """Delegate one narrow device scope using existing grants/sessions.

        The displayed one-use code ALSO requires the local device's private
        proof. Neither that proof nor the resulting session is a Provider login.
        """
        live=self.authenticate(session._credential or '')
        if live.public()!=session.public(): raise AuthenticationError('Live user required')
        for scope in ('harness.task.start','knowledge.manage'):
            self.authorize(live,scope=scope,company_session_id=session.company_session_id,project_id=project_id)
        if (not isinstance(request,dict) or set(request)!={'runner_id','device_hash','label','owner','project_id'}
                or request['owner']!=live.principal.company_id+'/'+live.principal.principal_id
                or type(request['project_id']) is not int or request['project_id']!=project_id
                or not isinstance(request['runner_id'],str) or len(request['runner_id'])!=35
                or not request['runner_id'].startswith('lr_')
                or any(c not in '0123456789abcdef' for c in request['runner_id'][3:])
                or not isinstance(request['device_hash'],str) or len(request['device_hash'])!=64
                or any(c not in '0123456789abcdef' for c in request['device_hash'])
                or not isinstance(request['label'],str) or not 1<=len(request['label'])<=48):
            raise AuthorizationError('Exact device request required')
        with self._connect() as conn:
            rows=conn.execute("SELECT details_json FROM auth_audit_receipts WHERE event_type='runner_pairing_bound'").fetchall()
            active=conn.execute("SELECT COUNT(*) FROM exchange_grants WHERE principal_id=? AND scopes_json=? AND expires_at>? AND revoked_at IS NULL",(live.principal.principal_id,_json([RUNNER_SCOPE]),_iso(_utcnow()))).fetchone()[0]
        if active>=20:raise AuthorizationError('Active pairing limit; revoke unused requests')
        if any(json.loads(r[0])['runner_id']==request['runner_id'] for r in rows):
            raise IdempotencyConflict('Device request already used; initialize a new request')
        grant=self.issue_exchange(principal_id=live.principal.principal_id,
            company_session_id=live.company_session_id,scopes=[RUNNER_SCOPE],project_ids=[project_id],ttl_seconds=300)
        binding={**request,'project_id':project_id,'grant_id':grant['grant_id'],
                 'authorizing_session_id':live.session_id,'principal_id':live.principal.principal_id,
                 'company_session_id':live.company_session_id,'expires_at':grant['expires_at']}
        self._record_witness(grant['grant_id']+'_runner',binding)
        with self._connect() as conn:
            conn.execute('INSERT INTO auth_audit_receipts VALUES(?,?,?,?,?,?,?)',
                ('runner_request_'+request['runner_id'],'runner_pairing_bound',live.principal.principal_id,
                 grant['grant_id'],None,_iso(_utcnow()),_json(binding)))
        return {**grant,'runner_id':request['runner_id'],'device_hash':request['device_hash']}

    def runner_exchange(self, credential, device_secret):
        if not isinstance(credential,str) or len(credential)>256 or '.' not in credential:
            raise AuthenticationError('Invalid pairing code')
        gid=credential.split('.',1)[0]
        binding=self._read_witness(gid+'_runner')
        with self._connect() as conn:
            conn.execute('BEGIN IMMEDIATE')
            failures=conn.execute("SELECT COUNT(*) FROM auth_audit_receipts WHERE grant_id=? AND event_type='runner_pairing_failed'",(gid,)).fetchone()[0]
            if failures>=3: raise AuthenticationError('Pairing attempt limit; create a new request')
            valid=isinstance(device_secret,str) and 32<=len(device_secret)<=128 and hmac.compare_digest(_hash_secret(device_secret+':'+binding['owner']+':'+str(binding['project_id'])+':'+binding['runner_id']),binding['device_hash'])
            if not valid:
                conn.execute('INSERT INTO auth_audit_receipts VALUES(?,?,?,?,?,?,?)',
                    ('oar_'+secrets.token_hex(16),'runner_pairing_failed',binding['principal_id'],gid,None,_iso(_utcnow()),'{}'))
        if not valid: raise AuthenticationError('Device proof mismatch')
        with self._connect() as conn:
            parent=conn.execute('SELECT * FROM operator_sessions WHERE session_id=?',(binding['authorizing_session_id'],)).fetchone()
        if not parent or parent['revoked_at'] or _parse_time(parent['expires_at'])<=_utcnow():
            raise AuthenticationError('Pairing user expired or revoked')
        ttl=min(1800,int((_parse_time(parent['expires_at'])-_utcnow()).total_seconds()))
        token,session=self.exchange(credential,session_ttl_seconds=ttl,_runner_grant_id=gid)
        return token,session,binding

    def runner_session(self, credential):
        session=self.authenticate(credential)
        if session.scopes!=frozenset({RUNNER_SCOPE}):
            raise AuthorizationError('Dedicated Runner credential required')
        proof=self.verify_session_provenance(session.session_id)
        binding=self._read_witness(proof['grant_id']+'_runner')
        if (binding['principal_id']!=session.principal.principal_id
                or session.project_ids!=frozenset({binding['project_id']})
                or binding['company_session_id']!=session.company_session_id):
            raise AuthorizationError('Runner binding mismatch')
        with self._connect() as conn:
            parent=conn.execute('SELECT * FROM operator_sessions WHERE session_id=?',(binding['authorizing_session_id'],)).fetchone()
        if (not parent or parent['revoked_at'] or _parse_time(parent['expires_at'])<=_utcnow()
                or not {'harness.task.start','knowledge.manage'}<=session.principal.allowed_scopes
                or binding['project_id'] not in json.loads(parent['project_ids_json'])
                or not {'harness.task.start','knowledge.manage'}<=set(json.loads(parent['scopes_json']))):
            raise AuthorizationError('Runner delegation expired/revoked; pair again')
        return session,binding

    def runner_registrations(self, session, project_id):
        self.authorize(session,scope='harness.task.start',company_session_id=session.company_session_id,project_id=project_id)
        with self._connect() as conn:
            rows=conn.execute("SELECT r.grant_id,r.details_json,s.session_id,s.expires_at,s.revoked_at FROM auth_audit_receipts r LEFT JOIN operator_sessions s ON s.session_id=(SELECT session_id FROM auth_audit_receipts WHERE grant_id=r.grant_id AND event_type='browser_session_created' ORDER BY occurred_at DESC LIMIT 1) WHERE r.event_type='runner_pairing_bound' AND r.principal_id=? ORDER BY r.occurred_at DESC LIMIT 100",(session.principal.principal_id,)).fetchall()
        result=[]
        for row in rows:
            value=json.loads(row['details_json'])
            if value['project_id']!=project_id or value['company_session_id']!=session.company_session_id:continue
            if self._read_witness(row['grant_id']+'_runner')!=value:raise AuthenticationError('Runner registration integrity mismatch')
            state='REVOKED' if row['revoked_at'] else 'REAUTH_REQUIRED' if row['expires_at'] and _parse_time(row['expires_at'])<=_utcnow() else 'REGISTERED' if row['session_id'] else 'PAIRING_PENDING'
            if not row['session_id'] and _parse_time(value['expires_at'])<=_utcnow():state='PAIRING_EXPIRED'
            with self._connect() as conn:
                parent=conn.execute('SELECT * FROM operator_sessions WHERE session_id=?',(value['authorizing_session_id'],)).fetchone()
            if (not parent or parent['revoked_at'] or _parse_time(parent['expires_at'])<=_utcnow()
                    or project_id not in json.loads(parent['project_ids_json'])
                    or not {'harness.task.start','knowledge.manage',RUNNER_SCOPE}<=session.principal.allowed_scopes):
                state='REAUTH_REQUIRED'
            result.append({**value,'session_id':row['session_id'],'status':state,'session_expires_at':row['expires_at']})
        return result

    def reserve_command(self, session: OperatorSession, *, command_name: str,
                        target_type: str, target_id: int, idempotency_key: str,
                        request_hash: str, expected_revision: str) -> dict:
        """Durably reserve one at-most-once canonical command.

        A crash after canonical mutation but before receipt completion remains
        ``PENDING`` and is never automatically replayed.
        """
        self.validate_existing()
        if command_name == "trust_root.adopt":
            self.authorize(session, scope=command_name, company_session_id=session.company_session_id)
        for value, label, maximum in (
            (command_name, "command_name", 120),
            (target_type, "target_type", 40),
            (idempotency_key, "idempotency_key", 200),
            (request_hash, "request_hash", 128),
            (expected_revision, "expected_revision", 128),
        ):
            if not isinstance(value, str) or not value.strip() or len(value) > maximum:
                raise AuthorizationError(f"{label} invalid")
        if int(target_id) < 1:
            raise AuthorizationError("target_id invalid")
        key_hash = _hash_secret(idempotency_key)
        now = _iso(_utcnow())
        with self._connect() as conn:
            conn.execute("BEGIN IMMEDIATE")
            existing = conn.execute("""
                SELECT * FROM command_audit_receipts
                WHERE company_id=? AND principal_id=? AND idempotency_hash=?
            """, (session.principal.company_id, session.principal.principal_id,
                  key_hash)).fetchone()
            if existing is not None:
                if (not hmac.compare_digest(existing["request_hash"], request_hash) or
                        existing["command_name"] != command_name or existing["target_type"] != target_type or
                        existing["target_id"] != int(target_id) or existing["expected_revision"] != expected_revision or
                        existing["company_session_id"] != session.company_session_id):
                    raise IdempotencyConflict("idempotency key request mismatch")
                if command_name == "trust_root.adopt" and existing["status"] == "SUCCEEDED":
                    self.verified_command_receipt(existing["receipt_id"])
                return {"created": False, "receipt_id": existing["receipt_id"],
                        "status": existing["status"],
                        "http_status": existing["http_status"],
                        "result": (json.loads(existing["result_json"])
                                   if existing["result_json"] else None)}
            receipt_id = "wcr_" + secrets.token_hex(16)
            conn.execute("""
                INSERT INTO command_audit_receipts
                (receipt_id,principal_id,operator_session_id,company_id,
                 company_session_id,command_name,target_type,target_id,
                 idempotency_hash,request_hash,expected_revision,status,
                 created_at)
                VALUES(?,?,?,?,?,?,?,?,?,?,?,?,?)
            """, (receipt_id, session.principal.principal_id, session.session_id,
                  session.principal.company_id, session.company_session_id,
                  command_name.strip(), target_type.strip(), int(target_id),
                  key_hash, request_hash, expected_revision.strip(), "PENDING", now))
            pending = dict(conn.execute("SELECT * FROM command_audit_receipts WHERE receipt_id=?", (receipt_id,)).fetchone())
        if command_name == "trust_root.adopt":
            self._record_witness(receipt_id + "_reserved", {
                "company_session_id": session.company_session_id, "receipt": pending})
        return {"created": True, "receipt_id": receipt_id, "status": "PENDING",
                "http_status": None, "result": None}

    def finish_command(self, receipt_id: str, *, status: str,
                       http_status: int, result: dict) -> None:
        if status not in {"SUCCEEDED", "REJECTED", "FAILED"}:
            raise ValueError("invalid command receipt status")
        safe_result = _json(result)
        with self._connect() as conn:
            row = conn.execute("SELECT * FROM command_audit_receipts WHERE receipt_id=?", (receipt_id,)).fetchone()
            # Exact adoption receipts include the reviewed target hashes. The
            # approved dependency scope can exceed the ordinary 8 KiB result
            # envelope. Keep a bounded exception on this existing command only;
            # reservation/auth witness verification below remains mandatory.
            limit = 65536 if row is not None and row["command_name"] == "trust_root.adopt" else 8192
            if len(safe_result.encode("utf-8")) > limit:
                raise ValueError("command result too large")
            if row is not None and row["command_name"] == "trust_root.adopt":
                if self._read_witness(receipt_id + "_reserved").get("receipt") != dict(row):
                    raise AuthenticationError("approval reservation integrity mismatch")
                self.verify_session_provenance(row["operator_session_id"])
            changed = conn.execute("""
                UPDATE command_audit_receipts
                SET status=?,http_status=?,result_json=?,completed_at=?
                WHERE receipt_id=? AND status='PENDING'
            """, (status, int(http_status), safe_result, _iso(_utcnow()),
                  receipt_id)).rowcount
            completed = dict(conn.execute("SELECT * FROM command_audit_receipts WHERE receipt_id=?", (receipt_id,)).fetchone()) if changed else None
        if changed != 1:
            raise IdempotencyConflict("command receipt is not pending")
        if completed["command_name"] == "trust_root.adopt":
            self._record_witness(receipt_id, {"company_session_id": completed["company_session_id"],
                "receipt": completed})

    def command_receipt(self, receipt_id: str,
                        session: OperatorSession) -> dict | None:
        with self._connect() as conn:
            row = conn.execute("""
                SELECT receipt_id,principal_id,operator_session_id,company_id,company_session_id,
                       command_name,target_type,target_id,request_hash,expected_revision,
                       status,http_status,result_json,created_at,completed_at
                FROM command_audit_receipts WHERE receipt_id=?
            """, (receipt_id,)).fetchone()
        if (row is None or row["principal_id"] != session.principal.principal_id
                or row["operator_session_id"] != session.session_id
                or row["company_id"] != session.principal.company_id
                or row["company_session_id"] != session.company_session_id):
            return None
        return {**dict(row),
                "result": json.loads(row["result_json"]) if row["result_json"] else None,
                "result_json": None}
