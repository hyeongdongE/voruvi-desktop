"""Knowledge Harvest — 끝난 일에서 배운 것을 **후보로** 거둔다.

## Task 완료의 일부가 아니다

    Task COMPLETED / BLOCKED  ──(끝)──  Harness 는 여기서 멈춘다
            │
            └─ 나중에, 따로: harvest 스캐너가 canonical 기록을 **읽고**
               Knowledge Gateway 에 Candidate 를 낸다

Harness 는 이 모듈을 모른다 (`tests/test_knowledge_nonregression.py`). 이 모듈은
Harness 표를 **읽기만** 한다 — tasks·transitions·runs·findings·
finding_resolutions·company_checkpoints 에 쓰는 구문이 이 파일에 없고, 그
사실을 테스트가 소스로 단언한다. Harvest 가 실패해도 Task 는 그대로 완료다.

## 무엇을 보는가 (명시된 milestone 만)

    checkpoint   Company Checkpoint. 요약의 `lessons` 가 교훈의 유일한 입력이다
    task         COMPLETED / BLOCKED 에 닿은 Task. 신호만 본다

Task 는 **신호만** 기록한다 (BLOCKED 사유·보안 finding·재시도·해소된 finding).
결정론적 코드는 사실에서 교훈을 **지어낼 수 없다.** 신호가 강한데 명시된 교훈이
없으면 `NEEDS_SEMANTIC_EXTRACTION` 으로 남긴다 — 나중에 붙일 추출기(LLM)의
작업 목록이고, 교훈이 없다는 것을 숨기지 않는다.

## 멱등성

    harvest_id = sha256(schema 판 | 출처 종류 | 출처 ref | 출처 지문)

같은 출처를 다시 보면 같은 행에 닿는다. 출처가 바뀌면(새 run, 새 finding)
지문이 바뀌어 **새 판**으로 따로 본다. 교훈의 note id 는 교훈 내용에서
나오므로 같은 교훈이 두 번 들어오면 두 번째는 `DUPLICATE` 로 기록되고 note 가
늘지 않는다.

## 재시작 안전성

    claim(PENDING + lease) → 추출 → Gateway 후보 → 결말 기록

어느 틈에서 죽어도: lease 가 끝난 PENDING 은 다음 실행이 다시 잡는다. 후보를
낸 뒤 결말을 적기 전에 죽었으면, 다시 잡은 실행이 같은 `harvest_id` 를 가진
후보를 찾아 **재사용**한다 — 두 번 내지 않는다.

## Gateway 를 우회하지 않는다

후보는 `Gateway.submit_candidate()` 로만 내고, `validate_candidate()` (결정론적
검사)까지만 부른다. **`promote()` 는 부르지 않는다** — 교훈을 거둔 쪽이 그것을
canonical 로 만들 수 없다.
"""

from __future__ import annotations

import hashlib
import json
import os
import socket
import sqlite3
from dataclasses import dataclass, field
from datetime import datetime, timedelta, timezone
from typing import Any, Callable, Iterable, Protocol

from . import experience as experience_mod
from . import ledger as ledger_mod
from .errors import KnowledgeError, KnowledgeUnavailable
from .gateway import Gateway

HARVEST_SCHEMA_VERSION = 1
WRITER = "knowledge-harvester"
PROVIDER = "harness"

TERMINAL_TASK_STATUSES = ("COMPLETED", "BLOCKED")
DONE_STATUSES = frozenset({"CANDIDATE_CREATED", "NO_REUSABLE_KNOWLEDGE",
                           "NEEDS_SEMANTIC_EXTRACTION"})
MAX_ATTEMPTS = 5
LEASE_SECONDS = 300

#: Task 신호 중 "배울 것이 있을 가능성이 높다" 는 것. 신호 이름은 보고서에 그대로 나온다.
STRONG_SIGNALS = frozenset({"blocked_with_reason", "security_finding",
                            "architecture_finding", "retried_then_passed",
                            "finding_resolved_with_reason",
                            # checkpoint: 실패를 적었는데 교훈은 적지 않았다
                            "failures"})


@dataclass(frozen=True)
class SourceRecord:
    kind: str
    ref: str
    fingerprint: str
    payload: dict[str, Any]
    created_at: str = ""

    @property
    def harvest_id(self) -> str:
        return "kh_" + hashlib.sha256(
            f"{HARVEST_SCHEMA_VERSION}|{self.kind}|{self.ref}|{self.fingerprint}"
            .encode("utf-8")).hexdigest()[:32]


class Extractor(Protocol):
    """출처 하나에서 명시된 교훈 목록을 꺼낸다. LLM 추출기는 이 모양으로 붙는다.

    반환하는 dict 는 `experience.parse_lesson()` 이 받는 모양이다. 추출기는
    Gateway 를 모르고, 가치 판정도 하지 않는다 — 그것은 harvester 의 일이다.
    """

    def __call__(self, source: SourceRecord) -> list[dict[str, Any]]: ...


def explicit_checkpoint_lessons(source: SourceRecord) -> list[dict[str, Any]]:
    lessons = source.payload.get("summary", {}).get("lessons") or []
    return list(lessons) if isinstance(lessons, list) else [lessons]


DEFAULT_EXTRACTORS: dict[str, Extractor] = {"checkpoint": explicit_checkpoint_lessons}


@dataclass
class HarvestReport:
    available: bool = True
    reason: str = ""
    scanned: int = 0
    already_processed: int = 0
    skipped_leased: int = 0
    processed: list[dict[str, Any]] = field(default_factory=list)

    def to_dict(self) -> dict[str, Any]:
        counts: dict[str, int] = {}
        for entry in self.processed:
            counts[entry["status"]] = counts.get(entry["status"], 0) + 1
        return {"available": self.available, "reason": self.reason,
                "scanned": self.scanned,
                "already_processed": self.already_processed,
                "skipped_leased": self.skipped_leased,
                "processed_by_status": dict(sorted(counts.items())),
                "processed": self.processed}


def _now() -> datetime:
    return datetime.now(timezone.utc)


def _iso(value: datetime) -> str:
    return value.isoformat(timespec="seconds")


def _digest(value: Any) -> str:
    return hashlib.sha256(json.dumps(value, sort_keys=True, ensure_ascii=False,
                                     default=str).encode("utf-8")).hexdigest()


def _tables(conn: sqlite3.Connection) -> set[str]:
    return {row[0] for row in conn.execute(
        "SELECT name FROM sqlite_master WHERE type='table'")}


# ================================================================= 출처 읽기

def _checkpoint_sources(conn: sqlite3.Connection, tables: set[str],
                        since: str) -> list[SourceRecord]:
    if "company_checkpoints" not in tables:
        return []
    out = []
    for row in conn.execute(
            "SELECT checkpoint_id,provider,phase,summary_json,git_json,created_at "
            "FROM company_checkpoints WHERE created_at>=? ORDER BY created_at,"
            "checkpoint_id", (since,)):
        summary = ledger_mod.loads(row["summary_json"], {})
        git = ledger_mod.loads(row["git_json"], {})
        out.append(SourceRecord(
            "checkpoint", str(row["checkpoint_id"]),
            hashlib.sha256((row["summary_json"] or "").encode("utf-8")).hexdigest(),
            {"summary": summary, "phase": row["phase"],
             "provider": row["provider"], "git_head": git.get("head", "")},
            str(row["created_at"])))
    return out


def _task_sources(conn: sqlite3.Connection, tables: set[str],
                  since: str) -> list[SourceRecord]:
    if not {"tasks", "transitions"} <= tables:
        return []
    marks = ",".join("?" for _ in TERMINAL_TASK_STATUSES)
    rows = conn.execute(
        f"SELECT id,objective,status,attempts,blocked_reason,"
        f"validation_requirements,updated_at FROM tasks "
        f"WHERE status IN ({marks}) ORDER BY id", TERMINAL_TASK_STATUSES).fetchall()
    out = []
    for task in rows:
        task_id = int(task["id"])
        reached = conn.execute(
            "SELECT MAX(created_at) FROM transitions WHERE task_id=? AND to_status=?",
            (task_id, task["status"])).fetchone()[0] or task["updated_at"]
        if (reached or "") < since:
            continue
        runs = ([dict(r) for r in conn.execute(
            "SELECT id,kind,result,command,summary,created_at FROM runs "
            "WHERE task_id=? ORDER BY id",
            (task_id,))] if "runs" in tables else [])
        findings = ([dict(r) for r in conn.execute(
            "SELECT id,run_id,category,severity,detail,evidence,resolved "
            "FROM findings WHERE task_id=? "
            "ORDER BY id", (task_id,))] if "findings" in tables else [])
        resolutions = ([dict(r) for r in conn.execute(
            "SELECT id,finding_id,evidence_run FROM finding_resolutions "
            "WHERE task_id=? ORDER BY id", (task_id,))]
            if "finding_resolutions" in tables else [])
        validation = ledger_mod.loads(task["validation_requirements"], {})
        quality = {}
        if isinstance(validation, dict):
            quality = validation.get("engineering_quality") or {}
        payload = {"task_id": task_id, "objective": task["objective"],
                   "status": task["status"],
                   "required_capability": validation.get("required_capability") if isinstance(
                       validation, dict) else None,
                   "stack_profile": quality.get("stack_profile") if isinstance(
                       quality, dict) else None,
                   "attempts": int(task["attempts"] or 0),
                   "blocked_reason": task["blocked_reason"] or "",
                   "runs": runs, "findings": findings, "resolutions": resolutions}
        # Keep the existing Harvest identity stable. Richer read-only excerpts
        # feed semantic extraction, but cannot turn every historical Task into
        # a new Harvest source merely because this scanner gained fields.
        legacy = {"task_id": task_id, "status": task["status"],
                  "attempts": int(task["attempts"] or 0),
                  "blocked_reason": task["blocked_reason"] or "",
                  "runs": [{key: run[key] for key in ("id", "kind", "result", "created_at")}
                           for run in runs],
                  "findings": [{key: finding[key] for key in
                                ("id", "category", "severity", "resolved")}
                               for finding in findings],
                  "resolutions": resolutions}
        out.append(SourceRecord("task", str(task_id), _digest(legacy), payload,
                                str(reached)))
    return out


def task_signals(payload: dict[str, Any]) -> list[str]:
    """Task 가 배울 것을 남겼을 가능성. **교훈이 아니라 신호다.**"""
    signals = []
    if payload["status"] == "BLOCKED" and payload["blocked_reason"].strip():
        signals.append("blocked_with_reason")
    categories = {f["category"] for f in payload["findings"]}
    if "security" in categories:
        signals.append("security_finding")
    if "architecture" in categories:
        signals.append("architecture_finding")
    tests = [r["result"] for r in payload["runs"] if r["kind"] == "test"]
    if "fail" in tests and tests and tests[-1] == "pass":
        signals.append("retried_then_passed")
    if payload["resolutions"]:
        signals.append("finding_resolved_with_reason")
    if not signals:
        signals.append("routine")
    return signals


# ================================================================= 실행

class Harvester:
    def __init__(self, gateway: Gateway, *,
                 extractors: dict[str, Extractor] | None = None,
                 owner: str | None = None,
                 clock: Callable[[], datetime] = _now,
                 writer: str = WRITER, provider: str = PROVIDER) -> None:
        self.gateway = gateway
        self.writer = writer
        self.provider = provider
        self.extractors = dict(DEFAULT_EXTRACTORS if extractors is None
                               else extractors)
        self.owner = owner or f"{socket.gethostname()}:{os.getpid()}"
        self.clock = clock

    # ------------------------------------------------------------ 진입점

    def run(self, *, since: str = "", limit: int = 200,
            kinds: Iterable[str] = ("checkpoint", "task"),
            dry_run: bool = False) -> HarvestReport:
        """milestone 을 훑는다. **어떤 예외도 밖으로 내보내지 않는다.**

        Vault 장애·충돌·잘못된 교훈은 이 실행의 보고서에만 남는다. Company 의
        어떤 상태도 바꾸지 않는다.
        """
        report = HarvestReport()
        try:
            self.gateway.require()
            with self.gateway.ledger.connect() as conn:
                tables = _tables(conn)
                sources: list[SourceRecord] = []
                if "checkpoint" in kinds:
                    sources += _checkpoint_sources(conn, tables, since)
                if "task" in kinds:
                    sources += _task_sources(conn, tables, since)
        except (KnowledgeError, sqlite3.Error, OSError) as exc:
            report.available = False
            report.reason = f"{type(exc).__name__}: {exc}"[:300]
            return report
        sources.sort(key=lambda s: (s.created_at, s.kind, s.ref))
        for source in sources:
            if len(report.processed) >= limit:
                break
            report.scanned += 1
            try:
                self._one(source, report, dry_run=dry_run)
            except (KnowledgeError, sqlite3.Error, OSError, ValueError) as exc:
                if not dry_run:
                    self._fail(source, exc)
                report.processed.append({"harvest_id": source.harvest_id,
                                         "source": f"{source.kind}:{source.ref}",
                                         "status": "FAILED",
                                         "error": _safe_error(exc)})
        return report

    # ------------------------------------------------------------ 한 건

    def _one(self, source: SourceRecord, report: HarvestReport, *,
             dry_run: bool) -> None:
        state = self._state(source)
        extractable_backlog = (state and state["status"] == "NEEDS_SEMANTIC_EXTRACTION"
                               and source.kind in self.extractors)
        if state and state["status"] in DONE_STATUSES and not extractable_backlog:
            report.already_processed += 1
            return
        if state and state["status"] == "FAILED" and state["attempts"] >= MAX_ATTEMPTS:
            report.already_processed += 1
            return
        if not dry_run and not self._claim(source):
            report.skipped_leased += 1
            return
        outcome = self._evaluate(source, dry_run=dry_run)
        if not dry_run:
            self._finish(source, outcome)
        report.processed.append({"harvest_id": source.harvest_id,
                                 "source": f"{source.kind}:{source.ref}",
                                 **outcome})

    def _evaluate(self, source: SourceRecord, *, dry_run: bool) -> dict[str, Any]:
        signals = (task_signals(source.payload) if source.kind == "task"
                   else self._checkpoint_signals(source))
        extractor = self.extractors.get(source.kind)
        raw_lessons = (extractor(source) if extractor and
                       (source.kind != "task" or STRONG_SIGNALS & set(signals))
                       else [])
        decisions: list[dict[str, Any]] = []
        candidate_ids: list[str] = []
        for index, raw in enumerate(raw_lessons):
            decision = self._lesson(source, index, raw, dry_run=dry_run)
            decisions.append(decision)
            if decision.get("candidate_id"):
                candidate_ids.append(decision["candidate_id"])
        if candidate_ids:
            status = "CANDIDATE_CREATED"
        elif dry_run and any(d.get("verdict") == "WORTHY" for d in decisions):
            # dry-run 은 쓰지 않았을 뿐 교훈은 있었다. "배울 것이 없다" 로 적지 않는다.
            status = "WOULD_CREATE_CANDIDATE"
        elif not raw_lessons and source.kind == "task" and extractor is not None:
            # 명시적 추출기가 한 번 보고도 재사용 교훈을 찾지 못했다. 매 주기
            # 같은 Task 에 Provider 비용을 다시 쓰지 않는다.
            status = "NO_REUSABLE_KNOWLEDGE"
        elif not raw_lessons and STRONG_SIGNALS & set(signals):
            status = "NEEDS_SEMANTIC_EXTRACTION"
        else:
            status = "NO_REUSABLE_KNOWLEDGE"
        return {"status": status, "signals": signals, "decisions": decisions,
                "candidate_ids": candidate_ids}

    @staticmethod
    def _checkpoint_signals(source: SourceRecord) -> list[str]:
        summary = source.payload.get("summary", {})
        signals = [name for name in ("lessons", "decisions", "failures")
                   if summary.get(name)]
        return signals or ["routine"]

    def _lesson(self, source: SourceRecord, index: int, raw: Any, *,
                dry_run: bool) -> dict[str, Any]:
        try:
            lesson = experience_mod.parse_lesson(raw)
        except experience_mod.LessonError as exc:
            return {"index": index, "verdict": "REJECTED_MALFORMED",
                    "reason": str(exc)}
        base = {"index": index, "note_id": lesson.note_id, "type": lesson.type,
                "title": lesson.title}

        refs = self._resolved_refs(lesson)
        worth = experience_mod.judge(lesson, resolvable_refs=refs)
        relation, related_ref = self._relation(lesson, source)
        if relation == "DUPLICATE":
            worth.set("NOVEL", False, f"같은 교훈이 이미 있다: {related_ref}")
        else:
            worth.set("NOVEL", True, "같은 교훈 없음" if relation == "NEW"
                      else f"{relation}: {related_ref}")
        decision = {**base, "relation": relation, **worth.to_dict()}
        if related_ref:
            decision["related_ref"] = related_ref
        if relation == "OWN_NOTE_PROMOTED":
            decision.update(verdict="WORTHY", relation="NEW",
                            candidate_id=related_ref, validated=True,
                            note="재시작: 이 harvest 가 낸 후보가 이미 승격됐다")
            return decision
        if relation == "REUSE_OWN_CANDIDATE":
            # 후보를 낸 뒤 결말을 적기 전에 죽었다. 다시 내지 않고 이어 간다.
            decision.update(verdict="WORTHY", candidate_id=related_ref,
                            relation="NEW", note="재시작: 이 harvest 가 이미 낸 후보")
            if not dry_run:
                decision["validated"] = bool(
                    self.gateway.validate_candidate(related_ref)["ok"])
            return decision
        if not worth.worthy or dry_run:
            return decision

        sources = ([f"checkpoint:{source.ref}"] if source.kind == "checkpoint"
                   else [])
        sources += refs
        content = experience_mod.render(
            lesson, harvest_id=source.harvest_id, sources=sources,
            observed_commit=str(source.payload.get("git_head", ""))[:40])
        submitted = self.gateway.submit_candidate(
            content, writer=self.writer, provider=self.provider, kind="new",
            base_version=0, base_hash="",
            task_id=lesson.task_refs[0] if lesson.task_refs else None,
            evidence_refs=[ref for ref in refs if ref.startswith("evidence:")],
            reason=f"harvest {source.kind}:{source.ref} lesson[{index}] "
                   f"({lesson.type})")
        candidate_id = submitted["candidate_id"]
        validation = self.gateway.validate_candidate(candidate_id)
        decision["candidate_id"] = candidate_id
        decision["validated"] = bool(validation["ok"])
        if not validation["ok"]:
            decision["validation_problems"] = validation["problems"][:5]
            conflict = validation.get("conflict", {})
            if conflict.get("contradictions"):
                decision["relation"] = "CONTRADICTS_EXISTING"
            elif conflict.get("near_duplicates"):
                decision["relation"] = "DUPLICATE_CANDIDATE_OF"
                decision["related_ref"] = conflict["near_duplicates"][0]["note_id"]
        return decision

    def _note_harvest_id(self, path: str) -> str:
        try:
            return str(self.gateway.vault.read_note(path).meta.get("harvest_id", ""))
        except OSError:
            return ""

    def _resolved_refs(self, lesson: experience_mod.Lesson) -> list[str]:
        """실제-일 참조 중 **실제로 있는 것**만. 읽기만 한다."""
        refs = []
        with self.gateway.ledger.connect() as conn:
            for task_id in lesson.task_refs:
                if self.gateway._harness_row_exists(conn, "task", str(task_id)):  # noqa: SLF001
                    refs.append(f"task:{task_id}")
            for run_id in lesson.run_refs:
                if self.gateway._harness_row_exists(conn, "run", str(run_id)):  # noqa: SLF001
                    refs.append(f"run:{run_id}")
            for evidence_id in lesson.evidence_refs:
                value = evidence_id.removeprefix("evidence:")
                if self.gateway._evidence_exists(conn, value):  # noqa: SLF001
                    refs.append(f"evidence:{value}")
        return refs

    def _relation(self, lesson: experience_mod.Lesson,
                  source: SourceRecord) -> tuple[str, str]:
        """정확히 같은 교훈이 Vault·후보에 있는가. 비슷함은 Gateway 검증이 본다."""
        with self.gateway.ledger.connect() as conn:
            note = self.gateway.ledger.note(conn, lesson.note_id)
            if note is not None:
                if self._note_harvest_id(note["path"]) == source.harvest_id:
                    # 이 harvest 가 낸 후보가 그 사이 승격됐다. 중복이 아니다.
                    own = next((row["candidate_id"] for row in
                                self.gateway.ledger.candidates(
                                    conn, note_id=lesson.note_id)
                                if experience_mod.schema.parse(row["content"])
                                .meta.get("harvest_id") == source.harvest_id), "")
                    return "OWN_NOTE_PROMOTED", own
                return "DUPLICATE", f"wiki:{lesson.note_id}"
            for row in self.gateway.ledger.candidates(conn, note_id=lesson.note_id):
                if row["status"] == "REJECTED":
                    continue
                meta = experience_mod.schema.parse(row["content"]).meta
                if meta.get("harvest_id") == source.harvest_id:
                    return "REUSE_OWN_CANDIDATE", row["candidate_id"]
                return "DUPLICATE", f"candidate:{row['candidate_id']}"
        if lesson.supersedes:
            return "SUPERSEDES_EXISTING", ",".join(lesson.supersedes)
        if lesson.related:
            return "EXTENDS_EXISTING", ",".join(lesson.related)
        return "NEW", ""

    # ------------------------------------------------------------ 기록

    def _state(self, source: SourceRecord) -> dict[str, Any] | None:
        with self.gateway.ledger.connect() as conn:
            row = conn.execute("SELECT * FROM knowledge_harvests WHERE harvest_id=?",
                               (source.harvest_id,)).fetchone()
        return dict(row) if row else None

    def _claim(self, source: SourceRecord) -> bool:
        """PENDING + lease. 다른 실행이 lease 를 쥐고 있으면 False."""
        now = self.clock()
        expires = _iso(now + timedelta(seconds=LEASE_SECONDS))
        with self.gateway.ledger.connect() as conn:
            conn.execute("BEGIN IMMEDIATE")
            row = conn.execute(
                "SELECT status,lease_expires_at,attempts FROM knowledge_harvests "
                "WHERE harvest_id=?", (source.harvest_id,)).fetchone()
            if row is None:
                conn.execute(
                    "INSERT INTO knowledge_harvests VALUES"
                    "(?,?,?,?,?,?,?,?,?,?,?,?,?,?,?)",
                    (source.harvest_id, source.kind, source.ref,
                     source.fingerprint, HARVEST_SCHEMA_VERSION, "PENDING",
                     "[]", "[]", "[]", 1, self.owner, expires, None,
                     _iso(now), _iso(now)))
                conn.commit()
                return True
            if row["status"] in DONE_STATUSES and not (
                    row["status"] == "NEEDS_SEMANTIC_EXTRACTION"
                    and source.kind in self.extractors):
                conn.rollback()
                return False
            if (row["status"] == "PENDING"
                    and (row["lease_expires_at"] or "") > _iso(now)):
                conn.rollback()
                return False
            conn.execute(
                "UPDATE knowledge_harvests SET status='PENDING',lease_owner=?,"
                "lease_expires_at=?,attempts=attempts+1,updated_at=? "
                "WHERE harvest_id=?",
                (self.owner, expires, _iso(now), source.harvest_id))
            conn.commit()
            return True

    def _finish(self, source: SourceRecord, outcome: dict[str, Any]) -> None:
        with self.gateway.ledger.connect() as conn:
            conn.execute(
                "UPDATE knowledge_harvests SET status=?,signals_json=?,"
                "decisions_json=?,candidate_ids_json=?,lease_owner=NULL,"
                "lease_expires_at=NULL,error=NULL,updated_at=? WHERE harvest_id=?",
                (outcome["status"], ledger_mod.dumps(outcome["signals"]),
                 ledger_mod.dumps(outcome["decisions"]),
                 ledger_mod.dumps(outcome["candidate_ids"]),
                 _iso(self.clock()), source.harvest_id))
            conn.commit()

    def _fail(self, source: SourceRecord, exc: BaseException) -> None:
        try:
            with self.gateway.ledger.connect() as conn:
                conn.execute(
                    "UPDATE knowledge_harvests SET status='FAILED',error=?,"
                    "lease_owner=NULL,lease_expires_at=NULL,updated_at=? "
                    "WHERE harvest_id=?",
                    (_safe_error(exc), _iso(self.clock()), source.harvest_id))
                conn.commit()
        except (KnowledgeUnavailable, sqlite3.Error):
            pass  # 실패 기록조차 못 하면 lease 만료가 다음 실행에 넘긴다

    # ------------------------------------------------------------ 외부 제출

    def submit_lesson(self, raw: dict[str, Any], *, client: str) -> dict[str, Any]:
        """MCP 로 들어온 교훈 하나. harvest 와 **같은 판정·중복·멱등 경로**를 탄다.

        출처 ref 는 교훈 내용의 해시다 — 같은 클라이언트가 같은 교훈을 다시 내면
        같은 harvest 행에 닿아 `already_processed` 가 된다.
        """
        ref = f"{client}:{_digest(raw)[:16]}"
        source = SourceRecord("mcp", ref, _digest(raw), {"lesson": raw},
                              _iso(self.clock()))
        self.extractors["mcp"] = lambda s: [s.payload["lesson"]]
        report = HarvestReport()
        try:
            self._one(source, report, dry_run=False)
        except (KnowledgeError, sqlite3.Error, OSError, ValueError) as exc:
            self._fail(source, exc)
            return {"status": "FAILED", "error": _safe_error(exc),
                    "harvest_id": source.harvest_id}
        if report.already_processed:
            state = self._state(source) or {}
            return {"status": "ALREADY_PROCESSED", "harvest_id": source.harvest_id,
                    "previous_status": state.get("status"),
                    "candidate_ids": ledger_mod.loads(
                        state.get("candidate_ids_json"), [])}
        if report.skipped_leased:
            return {"status": "IN_PROGRESS", "harvest_id": source.harvest_id}
        entry = report.processed[0]
        return {"status": entry["status"], "harvest_id": source.harvest_id,
                "decisions": entry["decisions"],
                "candidate_ids": entry["candidate_ids"]}




def _safe_error(exc: BaseException) -> str:
    text = f"{type(exc).__name__}: {exc}"[:300]
    return ("secret-like content redacted" if experience_mod.schema.scan_secrets(text)
            else text)


# ================================================================= 조회

def status(gateway: Gateway, *, recent: int = 20) -> dict[str, Any]:
    """Harvest 건강 상태. Vault 가 없어도 ledger 만으로 답한다."""
    try:
        with gateway.ledger.connect() as conn:
            counts = {row["status"]: row["n"] for row in conn.execute(
                "SELECT status,COUNT(*) AS n FROM knowledge_harvests GROUP BY status")}
            rows = [dict(r) for r in conn.execute(
                "SELECT harvest_id,source_kind,source_ref,status,attempts,error,"
                "candidate_ids_json,signals_json,updated_at FROM knowledge_harvests "
                "ORDER BY updated_at DESC, harvest_id LIMIT ?", (int(recent),))]
    except (KnowledgeUnavailable, sqlite3.Error) as exc:
        return {"available": False, "reason": f"{type(exc).__name__}: {exc}"[:300]}
    for row in rows:
        row["candidate_ids"] = ledger_mod.loads(row.pop("candidate_ids_json"), [])
        row["signals"] = ledger_mod.loads(row.pop("signals_json"), [])
    return {"available": True, "by_status": dict(sorted(counts.items())),
            "recent": rows}
