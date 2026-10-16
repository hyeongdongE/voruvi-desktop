"""자율 성장 루프 — 사람 대신 **결과**가 교훈을 판정한다.

    VALIDATED 교훈 후보
      ├─ SECURITY_BOUNDARY · supersedes 가 있음      → HUMAN_REQUIRED (사람 승인)
      ├─ 결정론적 재검증 실패 · 열린 충돌             → 대기
      ├─ 독립 검토 (제안한 AI 가 아닌 AI)
      │     FAIL  → 후보 거부 (이유 기록)
      │     ERROR → 다음 주기에 다시 (3회면 HUMAN_REQUIRED)
      │     PASS  ↓
      ├─ 대기 기간 (COOLING_HOURS) 동안 충돌 없음
      └─ Gateway.promote()  → canonical, trust=provisional

    승격된 지식 (trust)
      ├─ 서로 다른 Project/Task 의 독립 결과 지지 2건 이상 → established
      └─ 관련 독립 결과의 강한 반박 1건                 → contested
                                                    (working set 에서 빠진다)

## 자기 승인이 아니다

`promote()` 는 여전히 Gateway 의 결정론적 검사를 통과해야만 commit 한다. 이
모듈이 더하는 조건은 **독립 검토 PASS 와 대기 기간**이다. 제안한 AI 와 같은
provider 의 검토는 받아들이지 않는다.

## 범위

교훈(`type: experience`, `kind: new`) 후보만 다룬다. 일반 note 후보·기존 note
수정·대체는 사람이 승인한다. 이 모듈은 Harness 를 모르고, Task·Gate·권한에
닿는 코드가 없다 — 틀린 교훈의 피해는 working set 의 "나쁜 힌트" 에서 멈춘다.

## 끄기

`AI_COMPANY_BRAIN_AUTONOMY_DISABLED=1` 이면 아무것도 하지 않는다. 이미 승격된
지식은 그대로다 (되돌리는 것은 사람의 supersede 다).
"""

from __future__ import annotations

import hashlib
import os
import sqlite3
from dataclasses import dataclass, field
from datetime import datetime, timedelta, timezone
from typing import Any, Callable

from . import ledger as ledger_mod
from . import review as review_mod
from . import schema
from .errors import KnowledgeError
from .gateway import Gateway

COOLING_HOURS = 24
ESTABLISH_SUPPORTED_TASKS = 2
ESTABLISH_SUPPORTED_PROJECTS = 2
MAX_REVIEWS_PER_RUN = 2
MAX_REVIEW_ERRORS = 3
DISABLED_ENV = "AI_COMPANY_BRAIN_AUTONOMY_DISABLED"
HUMAN_TYPES = frozenset({"SECURITY_BOUNDARY"})
ACTOR = "knowledge-autonomy"


def disabled() -> bool:
    return os.environ.get(DISABLED_ENV, "").strip() in ("1", "true", "yes")


def _now() -> datetime:
    return datetime.now(timezone.utc)


def _iso(value: datetime) -> str:
    return value.isoformat(timespec="seconds")


def _parse(value: str) -> datetime:
    parsed = datetime.fromisoformat(value)
    return parsed if parsed.tzinfo else parsed.replace(tzinfo=timezone.utc)


def content_sha(content: str) -> str:
    return hashlib.sha256(content.encode("utf-8")).hexdigest()


@dataclass
class CycleReport:
    available: bool = True
    reason: str = ""
    events: list[dict[str, Any]] = field(default_factory=list)
    reviews_called: int = 0

    def to_dict(self) -> dict[str, Any]:
        counts: dict[str, int] = {}
        for event in self.events:
            counts[event["kind"]] = counts.get(event["kind"], 0) + 1
        return {"available": self.available, "reason": self.reason,
                "reviews_called": self.reviews_called,
                "events_by_kind": dict(sorted(counts.items())),
                "events": self.events}


class Autonomy:
    def __init__(self, gateway: Gateway, *,
                 reviewer: review_mod.Runner = review_mod.run_reviewer,
                 clock: Callable[[], datetime] = _now,
                 max_reviews: int = MAX_REVIEWS_PER_RUN) -> None:
        self.gateway = gateway
        self.reviewer = reviewer
        self.clock = clock
        self.max_reviews = max_reviews

    # ------------------------------------------------------------ 진입점

    def run(self) -> CycleReport:
        """한 주기. **어떤 예외도 밖으로 내보내지 않는다** (harvest 와 같은 계약)."""
        report = CycleReport()
        if disabled():
            report.available, report.reason = False, DISABLED_ENV
            return report
        try:
            self.gateway.require()
            for candidate in self._pending():
                try:
                    self._candidate(candidate, report)
                except (KnowledgeError, sqlite3.Error, OSError, ValueError) as exc:
                    self._log(report, "ERROR", candidate["candidate_id"],
                              candidate["note_id"], f"{type(exc).__name__}: {exc}"[:300])
            self._update_trust(report)
        except (KnowledgeError, sqlite3.Error, OSError) as exc:
            report.available = False
            report.reason = f"{type(exc).__name__}: {exc}"[:300]
        return report

    # ------------------------------------------------------------ 후보

    def _pending(self) -> list[dict]:
        with self.gateway.ledger.connect() as conn:
            return [c for c in self.gateway.ledger.candidates(conn, status="VALIDATED")
                    if c["type"] == "experience" and c["kind"] == "new"]

    def _candidate(self, candidate: dict, report: CycleReport) -> None:
        cid, note_id = candidate["candidate_id"], candidate["note_id"]
        note = schema.parse(candidate["content"])
        human = self._human_reason(note)
        if human:
            self._log_once(report, "HUMAN_REQUIRED", cid, note_id, human)
            return
        validation = self.gateway.validate_candidate(cid)
        if not validation["ok"]:
            self._log_once(report, "BLOCKED", cid, note_id,
                           "; ".join(validation["problems"])[:300])
            return
        if self._open_conflicts(note_id, cid):
            self._log_once(report, "BLOCKED", cid, note_id, "열린 충돌이 있다")
            return

        author = self._author(candidate)
        reviewer = review_mod.reviewer_for(author)
        verdict = self._review(candidate, note, author, reviewer, report)
        if verdict is None:
            return
        if verdict == "FAIL":
            self.gateway.reject_candidate(
                cid, reason=f"independent review FAIL by {reviewer} ({ACTOR})")
            self._log(report, "REJECTED", cid, note_id,
                      f"독립 검토({reviewer}) FAIL")
            return

        ready_at = _parse(candidate["created_at"]) + timedelta(hours=COOLING_HOURS)
        if self.clock() < ready_at:
            self._log_once(report, "COOLING", cid, note_id,
                           f"검토 PASS({reviewer}). {_iso(ready_at)} 이후 승격")
            return
        try:
            promoted = self.gateway.promote(cid)
        except KnowledgeError as exc:
            self._log(report, "BLOCKED", cid, note_id,
                      f"promote 거부: {exc}"[:300])
            return
        now = _iso(self.clock())
        with self.gateway.ledger.connect() as conn:
            conn.execute("INSERT OR REPLACE INTO knowledge_trust VALUES(?,?,?,?,?,?)",
                         (promoted["note_id"], cid, "provisional",
                          f"auto-promoted after {reviewer} review PASS", now, now))
            conn.commit()
        self._log(report, "PROMOTED", cid, note_id,
                  f"독립 검토({reviewer}) PASS · 대기 {COOLING_HOURS}h 경과 · "
                  f"충돌 없음 → canonical (trust provisional)")

    @staticmethod
    def _human_reason(note: schema.Note) -> str:
        kind = str(note.meta.get("experience_type", ""))
        if kind in HUMAN_TYPES:
            return f"{kind} 는 사람이 승인한다"
        if note.meta.get("supersedes"):
            return "기존 지식을 대체(supersedes)하는 교훈은 사람이 승인한다"
        return ""

    def _review(self, candidate: dict, note: schema.Note, author: str,
                reviewer: str, report: CycleReport) -> str | None:
        """이 내용에 대한 유효한 판정. 없으면 (예산 안에서) 묻는다. 못 정하면 None."""
        cid, sha = candidate["candidate_id"], content_sha(candidate["content"])
        with self.gateway.ledger.connect() as conn:
            rows = conn.execute(
                "SELECT verdict,reviewer_provider,author_provider FROM knowledge_reviews "
                "WHERE candidate_id=? AND content_sha256=? ORDER BY created_at",
                (cid, sha)).fetchall()
        independent = [r for r in rows if r["reviewer_provider"] != r["author_provider"]]
        decided = [r["verdict"] for r in independent if r["verdict"] in ("PASS", "FAIL")]
        if decided:
            return decided[-1]
        errors = sum(1 for r in independent if r["verdict"] == "ERROR")
        if errors >= MAX_REVIEW_ERRORS:
            self._log_once(report, "HUMAN_REQUIRED", cid, candidate["note_id"],
                           f"독립 검토가 {errors}번 실패했다 — 사람이 본다")
            return None
        if report.reviews_called >= self.max_reviews:
            self._log_once(report, "REVIEW_QUEUED", cid, candidate["note_id"],
                           "이번 주기 검토 예산 소진 — 다음 주기")
            return None
        prompt = review_mod.build_prompt(
            note, review_mod.evidence_excerpts(self.gateway, note))
        report.reviews_called += 1
        result = self.reviewer(reviewer, prompt, review_mod.DEFAULT_TIMEOUT)
        if result.reviewer == author:   # 독립성은 호출 결과로도 다시 확인한다
            result.verdict, result.error = "ERROR", "reviewer equals author"
        with self.gateway.ledger.connect() as conn:
            conn.execute(
                "INSERT INTO knowledge_reviews VALUES(?,?,?,?,?,?,?,?,?,?)",
                (ledger_mod.new_id("krv"), cid, sha, author, result.reviewer,
                 result.verdict, ledger_mod.dumps(result.to_detail()),
                 result.prompt_sha256 or hashlib.sha256(prompt.encode()).hexdigest(),
                 int(result.duration_ms), _iso(self.clock())))
            conn.commit()
        self._log(report, "REVIEWED", cid, candidate["note_id"],
                  f"{result.reviewer}: {result.verdict}"
                  + (f" — {result.error}" if result.error else "")
                  + (f" — {'; '.join(result.issues[:2])}" if result.issues else ""))
        return result.verdict if result.verdict in ("PASS", "FAIL") else None

    def _author(self, candidate: dict) -> str:
        """교훈을 **처음 적은** provider. harvest 후보는 출처 checkpoint 의 provider 다."""
        provider = str(candidate.get("provider") or "")
        harvest_id = schema.parse(candidate["content"]).meta.get("harvest_id")
        if not harvest_id:
            return provider or "external"
        with self.gateway.ledger.connect() as conn:
            row = conn.execute("SELECT source_kind,source_ref FROM knowledge_harvests "
                               "WHERE harvest_id=?", (harvest_id,)).fetchone()
            if row and row["source_kind"] == "checkpoint":
                try:
                    cp = conn.execute("SELECT provider FROM company_checkpoints "
                                      "WHERE checkpoint_id=?",
                                      (row["source_ref"],)).fetchone()
                except sqlite3.Error:
                    cp = None
                if cp:
                    return str(cp["provider"])
        return provider or "external"

    def _open_conflicts(self, note_id: str, candidate_id: str) -> bool:
        with self.gateway.ledger.connect() as conn:
            return conn.execute(
                "SELECT 1 FROM knowledge_conflicts WHERE status='OPEN' AND "
                "(note_id=? OR candidate_id=?)", (note_id, candidate_id)
            ).fetchone() is not None

    # ------------------------------------------------------------ 신뢰

    def _update_trust(self, report: CycleReport) -> None:
        # 로그는 커밋 **뒤에** 남긴다 — 쓰기를 쥔 연결 안에서 다른 연결로 쓰면
        # SQLite 가 잠긴다(실측: database is locked).
        from .outcome import current_outcomes

        pending: list[tuple[str, str | None, str, str]] = []
        with self.gateway.ledger.connect() as conn:
            rows = [dict(r) for r in conn.execute(
                "SELECT * FROM knowledge_trust WHERE trust!='contested'")]
            for row in rows:
                outcomes = current_outcomes(self.gateway, conn, row)
                contradicted = [u for u in outcomes
                                if u["stage"] == "CONTRADICTED_BY_OUTCOME"]
                if contradicted:
                    self._set_trust(conn, row, "contested",
                                    "relevant independent outcome contradicted current revision")
                    ledger_mod.Ledger.record_conflict(
                        conn, kind="KNOWLEDGE_CONFLICT", note_id=row["note_id"],
                        candidate_id=None,
                        detail={"reason": "later work contradicted this lesson",
                                "application_id": contradicted[-1]["application_id"],
                                "task_id": contradicted[-1]["task_id"]})
                    pending.append(("CONTESTED", row["candidate_id"], row["note_id"],
                                    "나중 일이 반박했다 — working set 에서 제외"))
                    continue
                supported = [u for u in outcomes
                             if u["stage"] == "SUPPORTED_BY_OUTCOME"]
                tasks = {u["task_id"] for u in supported}
                projects = {u["project_id"] for u in supported}
                if (row["trust"] == "provisional" and
                        len(tasks) >= ESTABLISH_SUPPORTED_TASKS and
                        len(projects) >= ESTABLISH_SUPPORTED_PROJECTS):
                    self._set_trust(conn, row, "established",
                                    f"{len(tasks)} Tasks/{len(projects)} Projects supported current revision")
                    pending.append(("ESTABLISHED", row["candidate_id"], row["note_id"],
                                    f"독립 결과로 지지된 {len(tasks)} Tasks/{len(projects)} Projects"))
                elif (row["trust"] == "established" and
                      (len(tasks) < ESTABLISH_SUPPORTED_TASKS or
                       len(projects) < ESTABLISH_SUPPORTED_PROJECTS)):
                    self._set_trust(conn, row, "provisional",
                                    "current revision no longer has sufficient verifiable outcomes")
                    pending.append(("REVALIDATION_DOWNGRADE", row["candidate_id"],
                                    row["note_id"], "검증 가능한 지지 근거가 임계값 아래로 감소"))
            conn.commit()
        for kind, candidate_id, note_id, reason in pending:
            self._log(report, kind, candidate_id, note_id, reason)

    def _set_trust(self, conn, row: dict, trust: str, reason: str) -> None:
        if trust not in ledger_mod.TRUST_LEVELS:
            raise ValueError(trust)
        conn.execute("UPDATE knowledge_trust SET trust=?,reason=?,updated_at=? "
                     "WHERE note_id=?", (trust, reason, _iso(self.clock()),
                                         row["note_id"]))

    # ------------------------------------------------------------ 기록

    def _log(self, report: CycleReport, kind: str, candidate_id: str | None,
             note_id: str | None, reason: str) -> None:
        with self.gateway.ledger.connect() as conn:
            conn.execute("INSERT INTO knowledge_autonomy_log VALUES(?,?,?,?,?,?)",
                         (ledger_mod.new_id("kae"), kind, candidate_id, note_id,
                          reason, _iso(self.clock())))
            conn.commit()
        report.events.append({"kind": kind, "candidate_id": candidate_id,
                              "note_id": note_id, "reason": reason})

    def _log_once(self, report: CycleReport, kind: str, candidate_id: str,
                  note_id: str, reason: str) -> None:
        """같은 후보의 같은 상태는 한 번만 적는다 — 10분마다 같은 줄이 쌓이지 않게."""
        with self.gateway.ledger.connect() as conn:
            last = conn.execute(
                "SELECT kind,reason FROM knowledge_autonomy_log WHERE candidate_id=? "
                "ORDER BY created_at DESC, rowid DESC LIMIT 1", (candidate_id,)).fetchone()
        if last and last["kind"] == kind and last["reason"] == reason:
            report.events.append({"kind": kind, "candidate_id": candidate_id,
                                  "note_id": note_id, "reason": reason, "repeat": True})
            return
        self._log(report, kind, candidate_id, note_id, reason)


def trust_map(gateway: Gateway) -> dict[str, str]:
    """note_id → trust. 표가 없거나 읽지 못하면 빈 dict (사람이 승격한 note 는 없다)."""
    try:
        with gateway.ledger.connect() as conn:
            return {r["note_id"]: r["trust"] for r in conn.execute(
                "SELECT note_id,trust FROM knowledge_trust")}
    except (KnowledgeError, sqlite3.Error):
        return {}
