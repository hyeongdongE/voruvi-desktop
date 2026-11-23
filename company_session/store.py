"""Canonical logical company session stored beside the deterministic harness.

The existing ``_workspace/harness.db`` remains the single durable store.  This
module adds provider-neutral tables without changing the harness schema or its
gate semantics.  Every mutation uses an expected state version and appends an
event in the same SQLite transaction.
"""
from __future__ import annotations

import hashlib
import json
import sqlite3
import subprocess
import uuid
from dataclasses import asdict, dataclass
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Iterable


RUN_STATUSES = frozenset({
    "COMPLETED", "FAILED", "INTERRUPTED", "USAGE_LIMIT", "TIMEOUT",
    "CANCELLED", "HUMAN_REQUIRED", "NOT_RUN", "UNSUPPORTED",
})
PROVIDERS = frozenset({"codex", "claude"})


class ConflictError(RuntimeError):
    code = "STATE_CONFLICT"


class StaleState(ConflictError):
    code = "STALE_STATE"


class GitStateConflict(ConflictError):
    code = "GIT_STATE_CONFLICT"


class HandoffError(ConflictError):
    code = "INVALID_HANDOFF"


class StaleHandoff(HandoffError):
    code = "STALE_HANDOFF"


class MissingEvidence(HandoffError):
    code = "MISSING_EVIDENCE"


class EvidenceConflict(ConflictError):
    """An artifact is already registered under different provenance.

    Registration indexes an artifact; it never rewrites one.  When the same
    artifact is presented again with provenance that does not match the row
    already recorded, neither answer is safe to pick automatically, so the
    operator is told instead of one silently winning.
    """

    code = "EVIDENCE_CONFLICT"


def _now() -> str:
    return datetime.now(timezone.utc).isoformat(timespec="seconds")


def _json(value: Any) -> str:
    return json.dumps(value, ensure_ascii=False, sort_keys=True,
                      separators=(",", ":"))


def _load(value: str | None, default: Any) -> Any:
    return json.loads(value) if value else default


def _id(prefix: str) -> str:
    return f"{prefix}_{uuid.uuid4().hex}"


def _task_ref(value: Any) -> str:
    if isinstance(value, dict):
        value = value.get("task_id", value.get("id", ""))
    return str(value)


@dataclass(frozen=True)
class GitState:
    head: str
    branch: str
    dirty: bool
    changed_files: tuple[str, ...]

    @classmethod
    def inspect(cls, root: Path) -> "GitState":
        def git(*args: str) -> str:
            done = subprocess.run(["git", *args], cwd=root, capture_output=True,
                                  text=True, timeout=30)
            if done.returncode:
                raise GitStateConflict(
                    f"git {' '.join(args)} failed: {done.stderr.strip()}")
            # Preserve the leading status column.  ``str.strip`` would remove
            # the first line's leading space and shift its path by one byte.
            return done.stdout.rstrip("\n")

        head = git("rev-parse", "HEAD").strip()
        branch = git("branch", "--show-current").strip() or "(detached)"
        status = git("status", "--porcelain=v1", "-uall")
        files = []
        for line in status.splitlines():
            xy = line[:2]
            path = line[3:].strip()
            if " -> " in path:
                path = path.split(" -> ", 1)[1]
            # Untracked SQLite scratch appears only while a connection is open.
            # The canonical DB and every tracked/noncanonical path stay visible.
            if xy == '??' and path in ('_workspace/harness.db-wal','_workspace/harness.db-shm'):
                continue
            files.append(path)
        return cls(head, branch, bool(files), tuple(sorted(files)))


SCHEMA = """
CREATE TABLE IF NOT EXISTS company_sessions (
    company_session_id TEXT PRIMARY KEY,
    goal_id INTEGER,
    goal TEXT NOT NULL,
    status TEXT NOT NULL,
    state_version INTEGER NOT NULL,
    created_at TEXT NOT NULL,
    updated_at TEXT NOT NULL
);
CREATE UNIQUE INDEX IF NOT EXISTS one_active_company_session
    ON company_sessions(status) WHERE status = 'ACTIVE';

CREATE TABLE IF NOT EXISTS company_session_providers (
    company_session_id TEXT NOT NULL REFERENCES company_sessions(company_session_id),
    provider TEXT NOT NULL,
    provider_session_ref TEXT,
    last_seen_at TEXT NOT NULL,
    PRIMARY KEY(company_session_id, provider)
);

CREATE TABLE IF NOT EXISTS company_session_events (
    event_id TEXT PRIMARY KEY,
    company_session_id TEXT NOT NULL REFERENCES company_sessions(company_session_id),
    timestamp TEXT NOT NULL,
    actor TEXT NOT NULL,
    provider TEXT,
    event_type TEXT NOT NULL,
    entity_type TEXT NOT NULL,
    entity_id TEXT NOT NULL,
    summary TEXT NOT NULL,
    state_version INTEGER NOT NULL,
    payload_json TEXT NOT NULL
);
CREATE UNIQUE INDEX IF NOT EXISTS company_event_version
    ON company_session_events(company_session_id, state_version);

CREATE TABLE IF NOT EXISTS company_requirements (
    requirement_id TEXT PRIMARY KEY,
    company_session_id TEXT NOT NULL REFERENCES company_sessions(company_session_id),
    text TEXT NOT NULL,
    status TEXT NOT NULL,
    authority TEXT NOT NULL,
    created_at TEXT NOT NULL,
    updated_at TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS company_decisions (
    decision_id TEXT PRIMARY KEY,
    company_session_id TEXT NOT NULL REFERENCES company_sessions(company_session_id),
    topic TEXT NOT NULL,
    decision TEXT NOT NULL,
    reason_summary TEXT NOT NULL,
    evidence_refs_json TEXT NOT NULL,
    made_by TEXT NOT NULL,
    provider TEXT,
    supersedes TEXT,
    timestamp TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS company_artifacts (
    artifact_id TEXT PRIMARY KEY,
    company_session_id TEXT NOT NULL REFERENCES company_sessions(company_session_id),
    task_id INTEGER,
    path TEXT NOT NULL,
    sha256 TEXT NOT NULL,
    kind TEXT NOT NULL,
    provider TEXT,
    created_at TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS company_evidence_provenance (
    evidence_id TEXT PRIMARY KEY,
    company_session_id TEXT NOT NULL REFERENCES company_sessions(company_session_id),
    task_id INTEGER,
    run_id TEXT,
    provider TEXT NOT NULL,
    model TEXT,
    producer TEXT NOT NULL,
    artifact_id TEXT,
    artifact_hash TEXT NOT NULL,
    git_commit TEXT NOT NULL,
    created_at TEXT NOT NULL,
    validator TEXT,
    status TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS company_provider_runs (
    provider_run_id TEXT PRIMARY KEY,
    company_session_id TEXT NOT NULL REFERENCES company_sessions(company_session_id),
    provider TEXT NOT NULL,
    provider_session_ref TEXT,
    model TEXT,
    status TEXT NOT NULL,
    started_at TEXT NOT NULL,
    finished_at TEXT,
    error_class TEXT,
    output_json TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS company_checkpoints (
    checkpoint_id TEXT PRIMARY KEY,
    company_session_id TEXT NOT NULL REFERENCES company_sessions(company_session_id),
    provider TEXT NOT NULL,
    phase TEXT NOT NULL,
    summary_json TEXT NOT NULL,
    git_json TEXT NOT NULL,
    state_version INTEGER NOT NULL,
    created_at TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS company_handoffs (
    handoff_id TEXT PRIMARY KEY,
    company_session_id TEXT NOT NULL REFERENCES company_sessions(company_session_id),
    checkpoint_id TEXT NOT NULL REFERENCES company_checkpoints(checkpoint_id),
    from_provider TEXT NOT NULL,
    to_provider TEXT NOT NULL,
    status TEXT NOT NULL,
    payload_json TEXT NOT NULL,
    state_version INTEGER NOT NULL,
    created_at TEXT NOT NULL,
    accepted_at TEXT
);

CREATE TABLE IF NOT EXISTS company_provider_verification (
    company_session_id TEXT NOT NULL REFERENCES company_sessions(company_session_id),
    boundary TEXT NOT NULL,
    provider TEXT NOT NULL,
    status TEXT NOT NULL,
    evidence_refs_json TEXT NOT NULL,
    updated_at TEXT NOT NULL,
    PRIMARY KEY(company_session_id, boundary, provider)
);
"""


class _Connection(sqlite3.Connection):
    """A session-owned context commits/rolls back before releasing its handle."""
    def __exit__(self, *args):
        try:
            return super().__exit__(*args)
        finally:
            self.close()


class SessionStore:
    def __init__(self, root: Path | str, db_path: Path | str | None = None) -> None:
        self.root = Path(root).resolve()
        self.path = Path(db_path) if db_path else self.root / "_workspace" / "harness.db"

    def connect(self) -> sqlite3.Connection:
        self.path.parent.mkdir(parents=True, exist_ok=True)
        conn = sqlite3.connect(self.path, timeout=30, factory=_Connection)
        try:
            conn.row_factory = sqlite3.Row
            conn.execute("PRAGMA foreign_keys=ON")
            conn.execute("PRAGMA journal_mode=WAL")
            conn.executescript(SCHEMA)
            conn.commit()
            return conn
        except BaseException:
            conn.close()
            raise

    def connect_readonly(self) -> sqlite3.Connection:
        """Observe existing canonical state without schema or journal-mode writes."""
        conn = sqlite3.connect(self.path.resolve().as_uri() + '?mode=ro', timeout=30,
                               uri=True, factory=_Connection)
        try:
            conn.row_factory = sqlite3.Row
            conn.execute('PRAGMA query_only=ON')
            return conn
        except BaseException:
            conn.close()
            raise

    def active(self, conn: sqlite3.Connection) -> sqlite3.Row | None:
        return conn.execute(
            "SELECT * FROM company_sessions WHERE status='ACTIVE' "
            "ORDER BY created_at DESC LIMIT 1").fetchone()

    def create(self, goal: str, *, provider: str, provider_session_ref: str | None = None,
               goal_id: int | None = None) -> dict:
        self._provider(provider)
        if not goal.strip():
            raise ValueError("goal is required")
        sid, timestamp = _id("cs"), _now()
        with self.connect() as conn:
            conn.execute("BEGIN IMMEDIATE")
            if self.active(conn):
                raise ConflictError("an ACTIVE company session already exists")
            conn.execute(
                "INSERT INTO company_sessions VALUES(?,?,?,?,?,?,?)",
                (sid, goal_id, goal.strip(), "ACTIVE", 1, timestamp, timestamp))
            conn.execute(
                "INSERT INTO company_session_providers VALUES(?,?,?,?)",
                (sid, provider, provider_session_ref, timestamp))
            self._event(conn, sid, 1, provider, provider, "SESSION_CREATED",
                        "session", sid, goal.strip(), {"goal_id": goal_id})
        return self.bootstrap(sid)

    def bind_provider(self, sid: str, *, provider: str,
                      provider_session_ref: str | None, expected_version: int) -> int:
        self._provider(provider)
        if provider_session_ref == sid:
            raise ValueError("native provider session cannot equal company_session_id")
        with self._mutation(sid, expected_version) as (conn, version):
            conn.execute(
                "INSERT INTO company_session_providers VALUES(?,?,?,?) "
                "ON CONFLICT(company_session_id,provider) DO UPDATE SET "
                "provider_session_ref=excluded.provider_session_ref,last_seen_at=excluded.last_seen_at",
                (sid, provider, provider_session_ref, _now()))
            self._event(conn, sid, version, provider, provider, "PROVIDER_CHANGED",
                        "provider", provider, f"bound {provider}",
                        {"provider_session_ref": provider_session_ref})
            return version

    def add_requirement(self, sid: str, text: str, *, authority: str, provider: str,
                        expected_version: int) -> tuple[str, int]:
        rid = _id("req")
        with self._mutation(sid, expected_version) as (conn, version):
            now = _now()
            conn.execute("INSERT INTO company_requirements VALUES(?,?,?,?,?,?,?)",
                         (rid, sid, text, "ACTIVE", authority, now, now))
            self._event(conn, sid, version, provider, provider, "REQUIREMENT_ADDED",
                        "requirement", rid, text, {"authority": authority})
        return rid, version

    def add_decision(self, sid: str, *, topic: str, decision: str,
                     reason_summary: str, evidence_refs: Iterable[str], made_by: str,
                     provider: str, expected_version: int,
                     supersedes: str | None = None) -> tuple[str, int]:
        did = _id("dec")
        refs = tuple(evidence_refs)
        with self._mutation(sid, expected_version) as (conn, version):
            conn.execute("INSERT INTO company_decisions VALUES(?,?,?,?,?,?,?,?,?,?)",
                         (did, sid, topic, decision, reason_summary, _json(refs),
                          made_by, provider, supersedes, _now()))
            self._event(conn, sid, version, made_by, provider, "DECISION_RECORDED",
                        "decision", did, decision, {"evidence_refs": refs})
        return did, version

    def add_evidence(self, sid: str, *, task_id: int | None, run_id: str | None,
                     provider: str, producer: str, artifact_path: str,
                     validator: str | None, status: str, expected_version: int,
                     model: str | None = None) -> tuple[str, int]:
        path = (self.root / artifact_path).resolve()
        if self.root not in path.parents and path != self.root:
            raise ValueError("artifact is outside repository")
        if not path.is_file():
            raise MissingEvidence(f"artifact does not exist: {artifact_path}")
        digest = hashlib.sha256(path.read_bytes()).hexdigest()
        git = GitState.inspect(self.root)
        evidence_id, artifact_id = _id("ev"), _id("artifact")
        with self._mutation(sid, expected_version) as (conn, version):
            conn.execute("INSERT INTO company_artifacts VALUES(?,?,?,?,?,?,?,?)",
                         (artifact_id, sid, task_id, artifact_path, digest,
                          "evidence", provider, _now()))
            conn.execute(
                "INSERT INTO company_evidence_provenance VALUES(?,?,?,?,?,?,?,?,?,?,?,?,?)",
                (evidence_id, sid, task_id, run_id, provider, model, producer, artifact_id,
                 digest, git.head, _now(), validator, status))
            self._event(conn, sid, version, producer, provider, "EVIDENCE_ADDED",
                        "evidence", evidence_id, artifact_path,
                        {"sha256": digest, "git_commit": git.head, "status": status})
        return evidence_id, version

    def evidence_for_artifact(self, artifact_path: str) -> list[dict]:
        """Rows already recorded for this artifact path.  **SELECT only.**

        Registration has to know whether an artifact is already indexed before
        it writes, because :meth:`add_evidence` mints a fresh ``evidence_id``
        on every call and nothing in the schema makes a second row for the
        same artifact impossible.  Without this read, an operator retry after a
        dropped connection would quietly create a duplicate provenance row.
        """
        with self.connect() as conn:
            rows = conn.execute(
                "SELECT e.evidence_id,e.company_session_id,e.task_id,e.run_id,"
                "e.provider,e.model,e.producer,e.artifact_hash,e.git_commit,"
                "e.created_at,e.validator,e.status,a.path "
                "FROM company_evidence_provenance e "
                "LEFT JOIN company_artifacts a ON a.artifact_id=e.artifact_id "
                "WHERE a.path=? ORDER BY e.created_at", (artifact_path,)
            ).fetchall()
        return [dict(row) for row in rows]

    def register_evidence(self, sid: str, *, artifact_path: str, provider: str,
                          producer: str, status: str, expected_version: int,
                          task_id: int | None = None, run_id: str | None = None,
                          validator: str | None = None,
                          model: str | None = None) -> dict:
        """Index an existing artifact into `company_evidence_provenance`.

        This is the sanctioned path behind `python -m company session
        evidence-register`.  It exists because producing an Evidence artifact
        and registering it were reachable by different means: the artifact is
        an ordinary file write, while :meth:`add_evidence` was callable only
        from Python.  An operator who would not bypass the state-tamper guard
        therefore could not finish the job, and the artifact stayed invisible
        to every official Evidence query.

        The registration itself is **not** reimplemented here — the transaction,
        the hash, the git stamp, the version bump and the event all remain
        :meth:`add_evidence`'s.  This method only decides whether calling it is
        the right move, which is the part that needs a read first.

        Registration indexes Evidence.  It never rewrites it: the artifact is
        opened read-only and its bytes are never touched.
        """
        relative = self._repo_relative(artifact_path)
        path = (self.root / relative).resolve()
        if not path.is_file():
            raise MissingEvidence(f"artifact does not exist: {relative}")
        digest = hashlib.sha256(path.read_bytes()).hexdigest()
        self._artifact_agrees_with_session(path, sid)

        wanted = {"company_session_id": sid, "provider": provider,
                  "producer": producer, "status": status,
                  "artifact_hash": digest, "task_id": task_id,
                  "run_id": run_id, "validator": validator, "model": model}
        for row in self.evidence_for_artifact(relative):
            differs = sorted(k for k, v in wanted.items() if row.get(k) != v)
            if not differs:
                return {"evidence_id": row["evidence_id"],
                        "company_session_id": row["company_session_id"],
                        "artifact_path": relative, "artifact_hash": digest,
                        "status": row["status"],
                        "already_registered": True,
                        "state_version": self.state_version(sid)}
            raise EvidenceConflict(
                f"artifact is already registered as {row['evidence_id']} with "
                f"different provenance ({', '.join(differs)}); registration "
                f"does not overwrite Evidence")

        evidence_id, version = self.add_evidence(
            sid, task_id=task_id, run_id=run_id, provider=provider,
            producer=producer, artifact_path=relative, validator=validator,
            status=status, expected_version=expected_version, model=model)
        return {"evidence_id": evidence_id, "company_session_id": sid,
                "artifact_path": relative, "artifact_hash": digest,
                "status": status, "already_registered": False,
                "state_version": version}

    def state_version(self, sid: str) -> int:
        with self.connect() as conn:
            row = conn.execute(
                "SELECT state_version FROM company_sessions WHERE company_session_id=?",
                (sid,)).fetchone()
        if not row:
            raise KeyError(sid)
        return int(row["state_version"])

    def _repo_relative(self, artifact_path: str) -> str:
        """Store the path the way `_verify_handoff` later resolves it.

        Every reader does ``self.root / row["path"]``, so a path recorded
        relative to the repository keeps working when the checkout moves.
        """
        candidate = Path(artifact_path)
        resolved = (candidate if candidate.is_absolute()
                    else self.root / candidate).resolve()
        try:
            return resolved.relative_to(self.root).as_posix()
        except ValueError:
            raise ValueError("artifact is outside repository") from None

    @staticmethod
    def _artifact_agrees_with_session(path: Path, sid: str) -> None:
        """A self-describing artifact may not name a different session.

        Artifacts are not required to be JSON — `add_evidence` accepts any file
        and the existing tests register a plain ``.txt``.  So this checks only
        what the artifact itself claims: if it parses as a JSON object and
        carries ``company_session_id``, that claim has to match the session it
        is being filed under.  Nothing is inferred when the field is absent.
        """
        try:
            payload = json.loads(path.read_text(encoding="utf-8"))
        except (ValueError, UnicodeDecodeError, OSError):
            return
        if not isinstance(payload, dict):
            return
        claimed = payload.get("company_session_id")
        if claimed and str(claimed) != sid:
            raise EvidenceConflict(
                f"artifact declares company_session_id {claimed} but is being "
                f"registered under {sid}")

    def checkpoint(self, sid: str, *, provider: str, phase: str, summary: dict,
                   expected_version: int) -> dict:
        self._provider(provider)
        required = {"completed", "current", "next", "decisions", "changed_files",
                    "tests", "failures", "blockers", "company_session_state",
                    "provider_state"}
        missing = sorted(required - summary.keys())
        if missing:
            raise ValueError(f"checkpoint fields missing: {', '.join(missing)}")
        git = GitState.inspect(self.root)
        cid = _id("cp")
        with self._mutation(sid, expected_version) as (conn, version):
            conn.execute("INSERT INTO company_checkpoints VALUES(?,?,?,?,?,?,?,?)",
                         (cid, sid, provider, phase, _json(summary),
                          _json(asdict(git)), version, _now()))
            self._event(conn, sid, version, provider, provider, "CHECKPOINT_CREATED",
                        "checkpoint", cid, phase, {"git": asdict(git)})
        return {"checkpoint_id": cid, "state_version": version, "git": asdict(git)}

    def create_handoff(self, sid: str, *, checkpoint_id: str, from_provider: str,
                       to_provider: str, payload: dict, expected_version: int) -> dict:
        self._provider(from_provider); self._provider(to_provider)
        if from_provider == to_provider:
            raise HandoffError("handoff providers must differ")
        required = {"goal", "completed", "current", "next", "changed_files", "git",
                    "tasks", "decisions", "findings", "evidence", "tests",
                    "background_processes", "unresolved_questions", "required_authority"}
        missing = sorted(required - payload.keys())
        if missing:
            raise HandoffError(f"handoff fields missing: {', '.join(missing)}")
        self._completed_have_evidence(payload)
        hid = _id("ho")
        with self._mutation(sid, expected_version) as (conn, version):
            cp = conn.execute(
                "SELECT * FROM company_checkpoints WHERE checkpoint_id=? AND company_session_id=?",
                (checkpoint_id, sid)).fetchone()
            if not cp or cp["provider"] != from_provider:
                raise HandoffError("checkpoint missing or owned by another provider")
            conn.execute("INSERT INTO company_handoffs VALUES(?,?,?,?,?,?,?,?,?,?)",
                         (hid, sid, checkpoint_id, from_provider, to_provider,
                          "PENDING", _json(payload), version, _now(), None))
            self._event(conn, sid, version, from_provider, from_provider,
                        "HANDOFF_CREATED", "handoff", hid,
                        f"{from_provider} -> {to_provider}", {})
        return {"handoff_id": hid, "state_version": version, "status": "PENDING"}

    def accept_handoff(self, sid: str, handoff_id: str, *, provider: str,
                       expected_version: int) -> dict:
        self._provider(provider)
        with self._mutation(sid, expected_version) as (conn, version):
            handoff = conn.execute(
                "SELECT * FROM company_handoffs WHERE handoff_id=? AND company_session_id=?",
                (handoff_id, sid)).fetchone()
            if not handoff or handoff["status"] != "PENDING":
                raise StaleHandoff("handoff missing or already accepted")
            if handoff["to_provider"] != provider:
                raise HandoffError("provider impersonation: receiver does not match")
            if int(handoff["state_version"]) != expected_version:
                raise StaleHandoff("handoff does not describe current state version")
            payload = _load(handoff["payload_json"], {})
            self._verify_handoff(conn, sid, payload)
            conn.execute("UPDATE company_handoffs SET status='ACCEPTED',accepted_at=? "
                         "WHERE handoff_id=?", (_now(), handoff_id))
            self._event(conn, sid, version, provider, provider, "HANDOFF_ACCEPTED",
                        "handoff", handoff_id, f"accepted by {provider}", {})
        return {"handoff_id": handoff_id, "status": "ACCEPTED",
                "state_version": version}

    def record_run(self, sid: str, *, provider: str, status: str,
                   expected_version: int, provider_session_ref: str | None = None,
                   model: str | None = None, error_class: str | None = None,
                   output: dict | None = None) -> tuple[str, int]:
        self._provider(provider)
        if status not in RUN_STATUSES:
            raise ValueError(f"unknown run status: {status}")
        rid = _id("run")
        now = _now()
        with self._mutation(sid, expected_version) as (conn, version):
            conn.execute("INSERT INTO company_provider_runs VALUES(?,?,?,?,?,?,?,?,?,?)",
                         (rid, sid, provider, provider_session_ref, model, status,
                          now, now, error_class, _json(output or {})))
            self._event(conn, sid, version, provider, provider, "PROVIDER_RUN_RECORDED",
                        "provider_run", rid, status, {"error_class": error_class})
        return rid, version

    def set_verification(self, sid: str, *, boundary: str, provider: str,
                         status: str, evidence_refs: Iterable[str],
                         expected_version: int) -> int:
        self._provider(provider)
        if status not in {"VERIFIED", "REVIEW_REQUIRED", "UNSUPPORTED"}:
            raise ValueError(f"unknown verification status: {status}")
        refs = tuple(evidence_refs)
        with self._mutation(sid, expected_version) as (conn, version):
            conn.execute(
                "INSERT INTO company_provider_verification VALUES(?,?,?,?,?,?) "
                "ON CONFLICT(company_session_id,boundary,provider) DO UPDATE SET "
                "status=excluded.status,evidence_refs_json=excluded.evidence_refs_json,"
                "updated_at=excluded.updated_at",
                (sid, boundary, provider, status, _json(refs), _now()))
            self._event(conn, sid, version, "deterministic-harness", provider,
                        "PROVIDER_VERIFICATION_RECORDED", "provider_boundary",
                        boundary, f"{provider}: {status}", {"evidence_refs": refs})
        return version

    def correct_run_reference(self, sid: str, provider_run_id: str, *,
                              provider: str, provider_session_ref: str | None,
                              reason: str, expected_version: int) -> int:
        """Correct metadata without erasing that a correction occurred."""
        self._provider(provider)
        with self._mutation(sid, expected_version) as (conn, version):
            run = conn.execute(
                "SELECT provider FROM company_provider_runs WHERE provider_run_id=? "
                "AND company_session_id=?", (provider_run_id, sid)).fetchone()
            if not run or run["provider"] != provider:
                raise ValueError("provider run missing or owned by another provider")
            conn.execute("UPDATE company_provider_runs SET provider_session_ref=? "
                         "WHERE provider_run_id=?",
                         (provider_session_ref, provider_run_id))
            self._event(conn, sid, version, "deterministic-harness", provider,
                        "PROVIDER_RUN_METADATA_CORRECTED", "provider_run",
                        provider_run_id, reason,
                        {"provider_session_ref": provider_session_ref})
        return version

    def bootstrap(self, sid: str | None = None) -> dict:
        if not self.path.is_file():
            raise KeyError("no active company session")
        with self.connect_readonly() as conn:
            if not self._table(conn, 'company_sessions'):
                raise KeyError("no active company session")
            session = (conn.execute("SELECT * FROM company_sessions WHERE company_session_id=?",
                                    (sid,)).fetchone() if sid else self.active(conn))
            if not session:
                raise KeyError("no active company session")
            sid = session["company_session_id"]
            one = lambda sql: [dict(r) for r in conn.execute(sql, (sid,)).fetchall()]
            checkpoint = conn.execute(
                "SELECT * FROM company_checkpoints WHERE company_session_id=? "
                "ORDER BY created_at DESC LIMIT 1", (sid,)).fetchone()
            handoff = conn.execute(
                "SELECT * FROM company_handoffs WHERE company_session_id=? "
                "ORDER BY created_at DESC LIMIT 1", (sid,)).fetchone()
            active_tasks = []
            if self._table(conn, "tasks") and session["goal_id"] is not None:
                active_tasks = [dict(r) for r in conn.execute(
                    "SELECT * FROM tasks WHERE goal_id=? AND status!='COMPLETED' "
                    "ORDER BY priority,id", (session["goal_id"],)).fetchall()]
            return {
                "session": dict(session),
                "git": asdict(GitState.inspect(self.root)),
                "providers": one("SELECT * FROM company_session_providers WHERE company_session_id=?"),
                "requirements": one("SELECT * FROM company_requirements WHERE company_session_id=? AND status='ACTIVE'"),
                "decisions": one("SELECT * FROM company_decisions WHERE company_session_id=? ORDER BY timestamp DESC"),
                "active_tasks": active_tasks,
                "latest_checkpoint": self._checkpoint_dict(checkpoint),
                "latest_handoff": self._handoff_dict(handoff),
                "blockers": [t for t in active_tasks if t.get("status") == "BLOCKED"],
                "next_actions": [t for t in active_tasks if t.get("status") in ("READY", "RUNNING", "VERIFYING", "REVIEWING")],
                "provider_verification": one("SELECT * FROM company_provider_verification WHERE company_session_id=? ORDER BY boundary,provider"),
            }

    def _verify_handoff(self, conn: sqlite3.Connection, sid: str, payload: dict) -> None:
        recorded = payload.get("git") or {}
        current = asdict(GitState.inspect(self.root))
        if recorded.get("head") != current["head"]:
            raise GitStateConflict("handoff HEAD differs from repository HEAD")
        if bool(recorded.get("dirty")) != current["dirty"]:
            raise GitStateConflict("handoff dirty state differs from repository")
        if sorted(recorded.get("changed_files") or []) != sorted(current["changed_files"]):
            raise GitStateConflict("handoff changed files differ from repository")
        for rel in payload.get("changed_files") or []:
            if not (self.root / rel).exists():
                raise HandoffError(f"referenced file is missing: {rel}")
        refs = payload.get("evidence") or []
        for ref in refs:
            eid = ref if isinstance(ref, str) else ref.get("evidence_id")
            found = conn.execute(
                "SELECT e.artifact_hash,a.path FROM company_evidence_provenance e "
                "LEFT JOIN company_artifacts a ON a.artifact_id=e.artifact_id "
                "WHERE e.evidence_id=?", (eid,)).fetchone()
            if not found or not found["path"]:
                raise MissingEvidence(f"evidence does not exist: {eid}")
            artifact = (self.root / found["path"]).resolve()
            if (not artifact.is_file() or
                    hashlib.sha256(artifact.read_bytes()).hexdigest() != found["artifact_hash"]):
                raise MissingEvidence(f"evidence artifact missing or changed: {eid}")
        session = conn.execute(
            "SELECT goal_id FROM company_sessions WHERE company_session_id=?",
            (sid,)).fetchone()
        if session and session["goal_id"] is not None and self._table(conn, "tasks"):
            canonical = {str(r["id"]): r["status"] for r in conn.execute(
                "SELECT id,status FROM tasks WHERE goal_id=?", (session["goal_id"],))}
            groups = payload.get("tasks") or {}
            claimed_blocked = {_task_ref(v) for v in groups.get("blocked", [])}
            actual_blocked = {tid for tid, status in canonical.items()
                              if status == "BLOCKED"}
            if claimed_blocked != actual_blocked:
                raise HandoffError("handoff blocker set differs from canonical tasks")
            for value in groups.get("active", []):
                tid = _task_ref(value)
                if tid not in canonical or canonical[tid] in ("COMPLETED", "BLOCKED"):
                    raise HandoffError(f"active task is missing or inactive: {tid}")
            for value in groups.get("completed", []):
                tid = _task_ref(value)
                if canonical.get(tid) != "COMPLETED":
                    raise HandoffError(f"task is not canonically completed: {tid}")

    @staticmethod
    def _completed_have_evidence(payload: dict) -> None:
        tasks = payload.get("tasks") or {}
        completed = tasks.get("completed", []) if isinstance(tasks, dict) else []
        normalized = [_task_ref(item) for item in completed]
        if len(normalized) != len(set(normalized)):
            raise HandoffError("duplicate task completion claim")
        refs = payload.get("evidence") or []
        if completed and not refs:
            raise MissingEvidence("completed tasks require evidence")

    def _mutation(self, sid: str, expected: int):
        store = self
        class Mutation:
            def __enter__(self_nonlocal):
                self_nonlocal.conn = store.connect()
                self_nonlocal.conn.execute("BEGIN IMMEDIATE")
                row = self_nonlocal.conn.execute(
                    "SELECT state_version FROM company_sessions WHERE company_session_id=?",
                    (sid,)).fetchone()
                if not row:
                    self_nonlocal.conn.close(); raise KeyError(sid)
                if int(row["state_version"]) != expected:
                    self_nonlocal.conn.close()
                    raise StaleState(f"expected version {expected}, current {row['state_version']}")
                version = expected + 1
                changed = self_nonlocal.conn.execute(
                    "UPDATE company_sessions SET state_version=?,updated_at=? "
                    "WHERE company_session_id=? AND state_version=?",
                    (version, _now(), sid, expected)).rowcount
                if changed != 1:
                    self_nonlocal.conn.close(); raise StaleState("concurrent update")
                return self_nonlocal.conn, version
            def __exit__(self_nonlocal, kind, value, tb):
                try:
                    if kind is None: self_nonlocal.conn.commit()
                    else: self_nonlocal.conn.rollback()
                finally:
                    self_nonlocal.conn.close()
        return Mutation()

    @staticmethod
    def _event(conn: sqlite3.Connection, sid: str, version: int, actor: str,
               provider: str | None, event_type: str, entity_type: str,
               entity_id: str, summary: str, payload: dict) -> None:
        conn.execute("INSERT INTO company_session_events VALUES(?,?,?,?,?,?,?,?,?,?,?)",
                     (_id("evt"), sid, _now(), actor, provider, event_type,
                      entity_type, entity_id, summary, version, _json(payload)))

    @staticmethod
    def _provider(provider: str) -> None:
        if provider not in PROVIDERS:
            raise ValueError(f"unsupported provider: {provider}")

    @staticmethod
    def _table(conn: sqlite3.Connection, name: str) -> bool:
        return conn.execute("SELECT 1 FROM sqlite_master WHERE type='table' AND name=?",
                            (name,)).fetchone() is not None

    @staticmethod
    def _checkpoint_dict(row: sqlite3.Row | None) -> dict | None:
        if not row: return None
        out = dict(row); out["summary"] = _load(out.pop("summary_json"), {})
        out["git"] = _load(out.pop("git_json"), {}); return out

    @staticmethod
    def _handoff_dict(row: sqlite3.Row | None) -> dict | None:
        if not row: return None
        out = dict(row); out["payload"] = _load(out.pop("payload_json"), {}); return out
