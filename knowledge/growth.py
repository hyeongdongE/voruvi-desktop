"""Knowledge Growth Report — 회사가 일할수록 지식이 실제로 쌓이는가.

**읽기 전용이다.** 상태 DB 를 `mode=ro` URI 로 열고 SELECT 만 한다. 이 파일에
INSERT/UPDATE/DELETE/CREATE 구문이 없고, 그 사실을 테스트가 소스로 단언한다.
`Ledger.connect()` 를 쓰지 않는 이유도 같다 — 그것은 열 때 knowledge 표를
만들고(`CREATE TABLE IF NOT EXISTS`) journal mode 를 바꾼다. 측정이 측정 대상을
건드리면 측정이 아니다.

## 무엇을 세는가

    Task      tasks · transitions · runs · task_results
    Evidence  company_evidence_provenance
    Knowledge knowledge_notes · knowledge_revisions · knowledge_candidates
    기타 기억 memories (Harness Long-Term Memory) · company_checkpoints

## 세지 못하는 것은 0 이 아니다

계측 표(`knowledge_harvests`, `knowledge_reuse`)가 아직 없는 DB 에서는 그 지표를
`0` 이 아니라 `{"value": null, "status": "NOT_INSTRUMENTED"}` 로 낸다.
"일어나지 않았다" 와 "잴 장치가 없다" 는 다른 사실이다 — 섞으면 보고서가 과장한다.

비율의 분모가 0 이면 비율도 `null` 이다. 0/0 을 0% 로 적지 않는다.
"""

from __future__ import annotations

import json
import sqlite3
from datetime import datetime, timedelta, timezone
from pathlib import Path
from typing import Any, Iterable

from . import ledger, schema

#: 계측 표가 없을 때 NOT_INSTRUMENTED 로 내는 지표와 그 표.
INSTRUMENTED_BY = {"harvest_attempts": "knowledge_harvests",
                   "harvest_failures": "knowledge_harvests",
                   "knowledge_reuse_events": "knowledge_reuse"}
NOT_INSTRUMENTED = tuple(INSTRUMENTED_BY)

#: 교훈 판정 중 "기억하지 않기로 한" 결말.
NOISE_VERDICTS = frozenset({"NOISE", "REJECTED_MALFORMED"})

WINDOWS = (7, 30)


def _state_db(root: Path, db_path: Path | str | None) -> Path:
    return Path(db_path) if db_path else root / "_workspace" / "harness.db"


def _open_read_only(path: Path) -> sqlite3.Connection | None:
    if not path.is_file():
        return None
    conn = sqlite3.connect(f"{path.resolve().as_uri()}?mode=ro", uri=True,
                           timeout=30)
    conn.row_factory = sqlite3.Row
    return conn


def _tables(conn: sqlite3.Connection) -> set[str]:
    return {row[0] for row in conn.execute(
        "SELECT name FROM sqlite_master WHERE type='table'")}


def _rows(conn: sqlite3.Connection, tables: set[str], table: str,
          sql: str, params: Iterable[Any] = ()) -> list[dict]:
    """표가 없으면 빈 목록. 표가 없다는 것은 "기록된 적 없다" 이다."""
    if table not in tables:
        return []
    return [dict(row) for row in conn.execute(sql, tuple(params))]


def _since(now: datetime, days: int) -> str:
    return (now - timedelta(days=days)).isoformat(timespec="seconds")


def _in(rows: list[dict], field: str, since: str) -> list[dict]:
    return [r for r in rows if (r.get(field) or "") >= since]


def _rate(numerator: int, denominator: int) -> float | None:
    return round(numerator / denominator, 4) if denominator else None


def _refs_from_candidate(content: str | None) -> list[str]:
    if not content:
        return []
    try:
        return [str(ref) for ref in schema.parse(content).meta.get("sources") or []]
    except Exception:  # noqa: BLE001 — 깨진 후보도 보고서를 멈추지 않는다
        return []


def collect(root: Path | str, *, db_path: Path | str | None = None,
            now: datetime | None = None, recent: int = 20) -> dict:
    """전체 보고서. DB 가 없으면 `available: false` 와 이유만 낸다."""
    root = Path(root).resolve()
    now = now or datetime.now(timezone.utc)
    path = _state_db(root, db_path)
    report: dict[str, Any] = {"generated_at": now.isoformat(timespec="seconds"),
                              "read_only": True}
    try:
        conn = _open_read_only(path)
    except sqlite3.Error as exc:
        report.update(available=False, reason=f"STATE_DB_UNREADABLE: {exc}")
        return report
    if conn is None:
        report.update(available=False, reason="STATE_DB_MISSING")
        return report
    try:
        report.update(available=True)
        report.update(_collect(conn, now, recent))
    except sqlite3.Error as exc:
        report.update(available=False, reason=f"STATE_DB_UNREADABLE: {exc}")
    finally:
        conn.close()
    return report


def _collect(conn: sqlite3.Connection, now: datetime, recent: int) -> dict:
    t = _tables(conn)
    tasks = _rows(conn, t, "tasks", "SELECT id,status,created_at,updated_at FROM tasks")
    transitions = _rows(conn, t, "transitions",
                        "SELECT task_id,to_status,created_at FROM transitions")
    runs = _rows(conn, t, "runs",
                 "SELECT task_id,kind,result,created_at FROM runs")
    results = _rows(conn, t, "task_results",
                    "SELECT task_id,created_at FROM task_results")
    evidence = _rows(conn, t, "company_evidence_provenance",
                     "SELECT evidence_id,task_id,created_at FROM "
                     "company_evidence_provenance")
    notes = _rows(conn, t, "knowledge_notes",
                  "SELECT note_id,type,status,created_at,updated_at "
                  "FROM knowledge_notes")
    revisions = _rows(conn, t, "knowledge_revisions",
                      "SELECT note_id,version,operation,writer,provider,task_id,"
                      "candidate_id,evidence_refs_json,summary,created_at "
                      "FROM knowledge_revisions WHERE operation NOT LIKE 'managed-%'")
    candidates = _rows(conn, t, "knowledge_candidates",
                       "SELECT candidate_id,note_id,kind,status,writer,provider,"
                       "task_id,content,created_at,decided_at "
                       "FROM knowledge_candidates")
    sources = _rows(conn, t, "knowledge_sources",
                    "SELECT source_id,ingested_at FROM knowledge_sources WHERE classification<>'customer-managed-raw'")
    memories = _rows(conn, t, "memories",
                     "SELECT kind,status,source_task,created_at FROM memories")
    checkpoints = _rows(conn, t, "company_checkpoints",
                        "SELECT checkpoint_id,created_at FROM company_checkpoints")
    harvests = _rows(conn, t, "knowledge_harvests",
                     "SELECT harvest_id,source_kind,source_ref,status,attempts,"
                     "decisions_json,candidate_ids_json,error,created_at,updated_at "
                     "FROM knowledge_harvests")
    reuse = _rows(conn, t, "knowledge_reuse",
                  "SELECT note_id,candidate_id,stage,task_id,detail_json,created_at "
                  "FROM knowledge_reuse WHERE consumer NOT LIKE 'customer-context-v1:%'")

    by_status = _count(tasks, "status")
    evidence_tasks = ({r["task_id"] for r in runs if r["result"] == "pass"}
                      | {r["task_id"] for r in results}
                      | {r["task_id"] for r in evidence if r["task_id"] is not None})
    knowledge_tasks = {r["task_id"] for r in revisions if r["task_id"] is not None}
    promotion_tasks = {r["task_id"] for r in revisions
                       if r["task_id"] is not None and r["candidate_id"]}
    completed = by_status.get("COMPLETED", 0)
    candidate_status = _count(candidates, "status")
    promoted = candidate_status.get("PROMOTED", 0)
    decided = promoted + candidate_status.get("REJECTED", 0)

    windows = {}
    for days in WINDOWS:
        since = _since(now, days)
        revs = _in(revisions, "created_at", since)
        into = _in(transitions, "created_at", since)
        windows[f"{days}d"] = {
            "since": since,
            "notes_created": sum(1 for r in revs if r["version"] == 1),
            "notes_updated": sum(1 for r in revs if r["version"] > 1),
            "candidates_created": len(_in(candidates, "created_at", since)),
            "candidates_promoted": sum(
                1 for r in _in(candidates, "decided_at", since)
                if r["status"] == "PROMOTED"),
            "candidates_rejected": sum(
                1 for r in _in(candidates, "decided_at", since)
                if r["status"] == "REJECTED"),
            "supersedes": sum(1 for r in revs if r["operation"] == "supersede"),
            "sources_ingested": len(_in(sources, "ingested_at", since)),
            "tasks_completed": len({r["task_id"] for r in into
                                    if r["to_status"] == "COMPLETED"}),
            "tasks_blocked": len({r["task_id"] for r in into
                                  if r["to_status"] == "BLOCKED"}),
            "evidence_registered": len(_in(evidence, "created_at", since)),
            "checkpoints": len(_in(checkpoints, "created_at", since)),
            "harness_memories_created": len(_in(memories, "created_at", since)),
        }

    last_write = max((r["created_at"] for r in revisions), default=None)
    last_completion = max((r["created_at"] for r in transitions
                           if r["to_status"] == "COMPLETED"), default=None)

    by_candidate = {c["candidate_id"]: c for c in candidates}
    recent_writes = []
    for r in sorted(revisions, key=lambda r: r["created_at"], reverse=True)[:recent]:
        refs = _refs_from_candidate(
            (by_candidate.get(r["candidate_id"] or "") or {}).get("content"))
        recent_writes.append({
            "created_at": r["created_at"], "note_id": r["note_id"],
            "operation": r["operation"], "producer": r["writer"],
            "provider": r["provider"], "task_id": r["task_id"],
            "evidence_refs": json.loads(r["evidence_refs_json"] or "[]"),
            "source_refs": refs,
            "source_types": sorted({ref.split(":", 1)[0] for ref in refs}),
            "summary": r["summary"],
        })

    metrics = {
        "task_count": len(tasks),
        "evidence_producing_tasks": len(evidence_tasks),
        "knowledge_candidates_created": len(candidates),
        "knowledge_candidates_rejected": candidate_status.get("REJECTED", 0),
        "validated_knowledge": candidate_status.get("VALIDATED", 0),
        "canonical_promotions": promoted,
        "tasks_with_knowledge_write": len(knowledge_tasks),
        "tasks_with_knowledge_promotion": len(promotion_tasks),
    }
    instrumented = {
        "harvest_attempts": sum(int(h["attempts"] or 0) for h in harvests),
        "harvest_failures": sum(1 for h in harvests if h["status"] == "FAILED"),
        "knowledge_reuse_events": len(reuse),
    }
    for name, table in INSTRUMENTED_BY.items():
        metrics[name] = (instrumented[name] if table in t
                         else {"value": None, "status": "NOT_INSTRUMENTED"})
    decisions = [d for h in harvests
                 for d in json.loads(h["decisions_json"] or "[]")]
    metrics["experience_candidates_created"] = sum(
        1 for c in candidates if c["kind"] == "new"
        and c["writer"] == "knowledge-harvester")
    metrics["lessons_rejected_as_noise"] = sum(
        1 for d in decisions if d.get("verdict") in NOISE_VERDICTS)
    metrics["duplicate_lessons_rejected"] = sum(
        1 for d in decisions if d.get("relation") == "DUPLICATE")
    metrics["contradictions_discovered"] = sum(
        1 for d in decisions if d.get("relation") == "CONTRADICTS_EXISTING")
    outcome_stages = ("APPLIED", "SUPPORTED_BY_OUTCOME",
                      "CONTRADICTED_BY_OUTCOME", "INCONCLUSIVE")
    if "knowledge_reuse" in t:
        metrics["knowledge_outcome_events"] = {
            stage: sum(1 for r in reuse if r["stage"] == stage)
            for stage in outcome_stages
        }
        metrics["knowledge_applied_projects"] = len({
            ledger.loads(r.get("detail_json"), {}).get("project_id")
            for r in reuse if r["stage"] == "APPLIED" and
            ledger.loads(r.get("detail_json"), {}).get("project_id") is not None
        })
    else:
        metrics["knowledge_outcome_events"] = {
            "value": None, "status": "NOT_INSTRUMENTED"}
        metrics["knowledge_applied_projects"] = {
            "value": None, "status": "NOT_INSTRUMENTED"}
    reused_tasks = {r["task_id"] for r in reuse
                    if r["stage"] == "INCLUDED" and r["task_id"] is not None}

    return {
        "knowledge": {
            "notes_total": len(notes),
            "notes_by_status": _count(notes, "status"),
            "notes_by_type": _count(notes, "type"),
            "raw_sources": len(sources),
            "candidates_by_status": candidate_status,
            "revisions_total": len(revisions),
            "last_knowledge_write": last_write,
        },
        "company": {
            "tasks_by_status": by_status,
            "tasks_completed": completed,
            "tasks_blocked": by_status.get("BLOCKED", 0),
            "tasks_with_evidence": len(evidence_tasks),
            "evidence_total": len(evidence),
            "checkpoints_total": len(checkpoints),
            "last_task_completion": last_completion,
        },
        "harness_memory": {
            "total": len(memories),
            "by_kind": _count(memories, "kind"),
            "with_source_task": sum(1 for m in memories if m["source_task"]),
        },
        "windows": windows,
        "metrics": metrics,
        "derived": {
            "task_to_evidence_rate": _rate(len(evidence_tasks), len(tasks)),
            "task_to_knowledge_candidate_rate": _rate(
                len({c["task_id"] for c in candidates if c["task_id"] is not None}),
                len(tasks)),
            "candidate_to_promoted_rate": _rate(promoted, decided),
            "knowledge_reuse_rate": (
                _rate(len(reused_tasks), len(tasks)) if "knowledge_reuse" in t
                else None),
        },
        "harvest": {
            "by_status": _count(harvests, "status"),
            "by_source_kind": _count(harvests, "source_kind"),
            "failed": [{"harvest_id": h["harvest_id"],
                        "source": f"{h['source_kind']}:{h['source_ref']}",
                        "attempts": h["attempts"], "error": h["error"]}
                       for h in harvests if h["status"] == "FAILED"][:recent],
            "recent": [{"harvest_id": h["harvest_id"],
                        "source": f"{h['source_kind']}:{h['source_ref']}",
                        "status": h["status"], "updated_at": h["updated_at"],
                        "candidate_ids": json.loads(h["candidate_ids_json"] or "[]")}
                       for h in sorted(harvests, key=lambda h: h["updated_at"],
                                       reverse=True)[:recent]],
        },
        "reuse": {
            "by_stage": _count(reuse, "stage"),
            "tasks_with_prior_knowledge": len(reused_tasks),
        },
        "recent_knowledge_writes": recent_writes,
    }


def _count(rows: list[dict], field: str) -> dict[str, int]:
    out: dict[str, int] = {}
    for row in rows:
        key = str(row.get(field))
        out[key] = out.get(key, 0) + 1
    return dict(sorted(out.items()))


def learned(root: Path | str, *, db_path: Path | str | None = None,
            days: int = 7, now: datetime | None = None) -> dict:
    """"이번 주에 회사가 무엇을 배웠나" — 실제 기록에서만 유도한다."""
    root = Path(root).resolve()
    now = now or datetime.now(timezone.utc)
    since = _since(now, days)
    out: dict[str, Any] = {"generated_at": now.isoformat(timespec="seconds"),
                           "since": since, "days": days, "read_only": True}
    try:
        conn = _open_read_only(_state_db(root, db_path))
    except sqlite3.Error as exc:
        out.update(available=False, reason=f"STATE_DB_UNREADABLE: {exc}")
        return out
    if conn is None:
        out.update(available=False, reason="STATE_DB_MISSING")
        return out
    try:
        t = _tables(conn)
        candidates = _rows(conn, t, "knowledge_candidates",
                           "SELECT candidate_id,note_id,type,status,writer,"
                           "created_at,decided_at,updated_at,reason "
                           "FROM knowledge_candidates WHERE type='experience'")
        revisions = _rows(conn, t, "knowledge_revisions",
                          "SELECT note_id,operation,created_at FROM knowledge_revisions WHERE operation NOT LIKE 'managed-%'")
        harvests = _rows(conn, t, "knowledge_harvests",
                         "SELECT harvest_id,source_kind,source_ref,status,"
                         "decisions_json,error,updated_at FROM knowledge_harvests")
        reuse = _rows(conn, t, "knowledge_reuse",
                      "SELECT note_id,candidate_id,stage,task_id,created_at "
                      "FROM knowledge_reuse WHERE consumer NOT LIKE 'customer-context-v1:%'")
    except sqlite3.Error as exc:
        out.update(available=False, reason=f"STATE_DB_UNREADABLE: {exc}")
        return out
    finally:
        conn.close()
    experience_ids = {c["note_id"] for c in candidates}
    recent_harvests = _in(harvests, "updated_at", since)
    noise = []
    for h in recent_harvests:
        for d in json.loads(h["decisions_json"] or "[]"):
            if d.get("verdict") in NOISE_VERDICTS or d.get("relation") == "DUPLICATE":
                noise.append({"source": f"{h['source_kind']}:{h['source_ref']}",
                              "title": d.get("title"), "verdict": d.get("verdict"),
                              "relation": d.get("relation"),
                              "failed": d.get("failed") or d.get("reason")})
    new = _in(candidates, "created_at", since)
    out.update(available=True, **{
        "new_experiences": [{"candidate_id": c["candidate_id"],
                             "note_id": c["note_id"], "status": c["status"]}
                            for c in new],
        "validated": [c["note_id"] for c in new if c["status"] == "VALIDATED"],
        "canonicalized": sorted({r["note_id"] for r in _in(revisions, "created_at", since)
                                 if r["note_id"] in experience_ids
                                 and r["operation"] == "new"}),
        "superseded": sorted({r["note_id"] for r in _in(revisions, "created_at", since)
                              if r["operation"] == "supersede"}),
        "rejected_as_noise": noise,
        "reused_by_later_tasks": sorted(
            {(r["note_id"] or r["candidate_id"], r["task_id"])
             for r in _in(reuse, "created_at", since)
             if r["stage"] in ("INCLUDED", "REFERENCED") and r["task_id"] is not None},
            key=lambda pair: (str(pair[0]), pair[1])),
        "harvest_failures": [{"source": f"{h['source_kind']}:{h['source_ref']}",
                              "error": h["error"]}
                             for h in recent_harvests if h["status"] == "FAILED"],
        "harvests_by_status": _count(recent_harvests, "status"),
    })
    return out
