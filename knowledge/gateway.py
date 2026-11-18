"""Knowledge Gateway — Provider-independent 지식 표면.

Codex 도 Claude 도 사람도 **같은 이 표면**을 지난다. Vault 를 shared writable
folder 로 만들어 마지막 저장이 이기게 하는 구조는 실패다 (§9, §58).

    Codex ───┐
             │
    Claude ──┼── Knowledge Gateway ──▶ Write Coordinator ──▶ version/conflict
             │                                             ──▶ atomic write
    Agents ──┘                                             ──▶ Obsidian Vault

## Provider 대칭성 (§8)

    Codex  READ  allowed    Codex  WRITE  allowed
    Claude READ  allowed    Claude WRITE  allowed

Claude 를 read-only consumer 로 제한하지 않는다. 독립 검증 중에 발견한
correction·finding·new invariant 를 Knowledge Candidate 로 낼 수 있어야
검증이 조직 기억이 된다. 다만 **어느 provider 도 자기 candidate 를 자기가
canonical 로 만들지 못한다** — `promote()` 는 결정론적 검사를 통과해야만
commit 한다 (§16).

## Authority

Wiki 는 derived layer 다. 이 모듈은 `company_evidence_provenance` 를 **읽기만**
한다. Evidence·approvals·gate_results·project_transitions 에 INSERT/UPDATE 하는
구문이 이 파일에 존재하지 않고, 그 사실을 테스트가 소스로 단언한다.
"""

from __future__ import annotations

import sqlite3
import hashlib
from pathlib import Path
from typing import Any, Iterable

from . import conflict as conflict_mod
from . import ledger as ledger_mod
from . import schema, search
from .errors import (
    CandidateRejected,
    ExternalEdit,
    KnowledgeConflict,
    KnowledgeUnavailable,
    LifecycleViolation,
    SchemaViolation,
    WriteConflict,
)
from .vault import Vault, default_vault_path, disabled

#: `external` — MCP 로 붙은 그 밖의 AI 클라이언트. 누구인지는 writer 칸
#: (`mcp:<client>`)에 남는다. 권한은 다른 provider 와 똑같다: 후보만 낼 수 있다.
PROVIDERS = frozenset({"codex", "claude", "human", "harness", "external"})

#: `candidate` 는 **lifecycle 주장이 아니다** — 아직 승격되지 않았다는 표식이고
#: template 이 기본값으로 쓴다. 그래서 후보 frontmatter 에 이 값이 있어도
#: "lifecycle 을 이것으로 바꿔 달라" 로 읽지 않는다.
LIFECYCLE_NEUTRAL = "candidate"

CANDIDATE_KINDS = frozenset({
    "new", "update", "correction", "link", "synthesis", "supersede",
    "archive", "source-summary",
})

#: Wiki → provenance 로 되돌아가는 참조 형식 (§27). 형식마다 **실제로 확인**한다.
#: 확인할 수 없는 형식은 받지 않는다 — 받으면 provenance 가 장식이 된다.
SOURCE_PREFIXES = ("source:", "evidence:", "repo:", "wiki:", "checkpoint:",
                   "task:", "run:")


class Gateway:
    def __init__(self, repository: Path | str, *, vault: Path | str | None = None,
                 db_path: Path | str | None = None,
                 company_session_id: str | None = None) -> None:
        self.root = Path(repository).resolve()
        self.vault = Vault(vault if vault else default_vault_path(self.root))
        self.ledger = ledger_mod.Ledger(self.root, db_path)
        self.company_session_id = company_session_id

    # ============================================================== 상태

    def status(self) -> dict:
        info: dict[str, Any] = {
            "vault": str(self.vault.root),
            "disabled": disabled(),
            "available": False,
        }
        if disabled():
            info["reason"] = "AI_COMPANY_BRAIN_DISABLED"
            return info
        if not self.vault.exists():
            info["reason"] = "VAULT_NOT_INITIALIZED"
            return info
        try:
            with self.ledger.connect() as conn:
                info["available"] = True
                info["notes"] = len(self.ledger.notes(conn))
                info["canonical"] = len(self.ledger.notes(conn, status="canonical"))
                info["candidates"] = len(
                    self.ledger.candidates(conn, status="CANDIDATE"))
                info["open_conflicts"] = len(self.ledger.conflicts(conn))
                info["sources"] = len(self.ledger.sources(conn))
        except KnowledgeUnavailable as exc:
            info["reason"] = str(exc)
        return info

    def require(self) -> None:
        self.vault.require()

    # ============================================================== 읽기

    def managed_sources(self, *, owner_id: str, project_id: int):
        """Scoped RAW source operations, never canonical promotion or Authority."""
        from .managed import ManagedSources
        return ManagedSources(self, owner_id, project_id)

    def task_contexts(self, *, scope_id):
        from .task_context import TaskContexts
        return TaskContexts(self, scope_id)

    @staticmethod
    def has_customer_context(conn, task_id):
        from .task_context import TaskContexts
        return TaskContexts.has_context(conn, task_id)

    @staticmethod
    def preview_folder(files: list) -> dict:
        """Explicit browser-selected bytes, not ingestion or promotion."""
        from .workspace import preview
        return preview(files)

    def workspace_view(self, *, note_ids: list[str], task_ids: list[int]) -> dict:
        """Read-only projection after the trusted adapter validates ownership."""
        if disabled():
            raise KnowledgeUnavailable("Knowledge layer disabled")
        from .workspace import project_view
        return project_view(self, note_ids, task_ids)

    def read(self, note_id: str, *, section: str | None = None) -> dict:
        """Note 한 장. **version 과 hash 를 함께 준다** — 그것이 §11 의 전제다.

        읽기는 lock 을 잡지 않는다. 동시 읽기는 §10 대로 병렬이다.
        """
        self.require()
        with self.ledger.connect() as conn:
            row = self.ledger.note(conn, note_id)
            if row is None:
                raise KnowledgeUnavailable(f"note 가 없다: {note_id}")
            path = row["path"]
            disk_hash = self.vault.digest(path)
            external = bool(disk_hash) and disk_hash != row["content_hash"]
            if external:
                ledger_mod.Ledger.record_conflict(
                    conn, kind="EXTERNAL_EDIT_DETECTED", note_id=note_id,
                    candidate_id=None,
                    detail={"ledger_hash": row["content_hash"],
                            "disk_hash": disk_hash, "path": path,
                            "note": "사람의 Obsidian 편집으로 보인다. "
                                    "덮어쓰지 않는다."})
                conn.commit()
            note = self.vault.read_note(path) if disk_hash else schema.Note()
            out = {
                "note_id": note_id,
                "path": path,
                "type": row["type"],
                "status": row["status"],
                "title": row["title"],
                "version": int(row["version"]),
                "content_hash": row["content_hash"],
                "disk_hash": disk_hash,
                "external_edit": external,
                "sources": note.sources,
                "links": note.links(),
                "headings": note.headings(),
            }
            if section is not None:
                out["section"] = section
                out["content"] = note.section(section)
            else:
                out["content"] = note.body
            out["bytes"] = len(out["content"].encode("utf-8"))
            return out

    def search(self, query: str, *, limit: int = 8, type: str | None = None,
               include_body: bool = False) -> list[dict]:
        """Vault 검색. ledger 의 요약 축 + page 본문으로 순위를 매긴다.

        ## 왜 요약 축만으로는 안 되는가

        처음에는 ledger 의 요약 축(title·summary·type·links)으로 먼저 좁히고
        상위 후보의 본문만 읽는 2단 구조로 만들었다. **실측으로 실패했다** —
        "HIGH risk 와 Claude 호출 조건" 같은 질의는 요약 축과 한 낱말도 겹치지
        않아 1단에서 후보가 0이 되고, 2단이 볼 것이 없었다. 지식은 요약이 아니라
        본문에 있다.

        그래서 한 번에 본문까지 읽어 순위를 매긴다. §45 가 초기 전략으로
        `ripgrep/full-text` 를 명시한 것과 같은 선택이다. page 수백 장 규모에서
        수백 KB 를 읽는 비용은 측정할 수 없을 만큼 작고, 그 규모를 넘어
        **실제 retrieval 문제를 측정한 뒤** qmd·BM25·hybrid vector 를 도입한다.

        §38 이 제약하는 것은 **provider context 에 무엇이 들어가는가**이고,
        그것은 `knowledge/context.py` 의 예산이 지킨다. 검색이 디스크에서 무엇을
        읽는지와는 다른 축이다.
        """
        self.require()
        with self.ledger.connect() as conn:
            rows = self.ledger.notes(conn, type=type)
            by_id = {row["note_id"]: row for row in rows}
            documents: dict[str, str] = {}
            bodies: dict[str, str] = {}
            for row in rows:
                if row["status"] not in ("canonical", "candidate"):
                    continue
                note_id = row["note_id"]
                try:
                    bodies[note_id] = self.vault.read(row["path"])
                except OSError:
                    bodies[note_id] = ""
                documents[note_id] = "\n".join([
                    note_id.replace("-", " "), row["title"], row["summary"],
                    row["type"], " ".join(self.ledger.links(conn, note_id)),
                    bodies[note_id],
                ])
            ranked = search.rank(query, documents, limit=limit)
            out = []
            for note_id, score in ranked:
                row = by_id[note_id]
                hit = {
                    "note_id": note_id, "score": score, "type": row["type"],
                    "status": row["status"], "title": row["title"],
                    "summary": row["summary"], "path": row["path"],
                    "version": int(row["version"]),
                    "content_hash": row["content_hash"],
                }
                if include_body:
                    hit["content"] = bodies.get(note_id, "")
                out.append(hit)
            return out

    def related(self, note_id: str) -> dict:
        self.require()
        with self.ledger.connect() as conn:
            row = self.ledger.note(conn, note_id)
            if row is None:
                raise KnowledgeUnavailable(f"note 가 없다: {note_id}")
            return {
                "note_id": note_id,
                "links": self.ledger.links(conn, note_id),
                "backlinks": self.ledger.backlinks(conn, note_id),
                "same_type": [r["note_id"] for r in
                              self.ledger.notes(conn, type=row["type"])
                              if r["note_id"] != note_id],
            }

    def index(self) -> dict:
        """`index.md` 의 기계 표현. content-oriented navigation (§22)."""
        self.require()
        with self.ledger.connect() as conn:
            rows = self.ledger.notes(conn)
            entries = [{
                "note_id": row["note_id"], "title": row["title"],
                "type": row["type"], "status": row["status"],
                "summary": row["summary"],
                "source_count": int(row["source_count"]),
                "updated": row["updated_at"][:10],
            } for row in rows]
        return {"entries": entries, "count": len(entries)}

    def active_company_session(self) -> str | None:
        """ACTIVE Company Session 을 **읽기만** 해서 찾는다.

        revision lineage 에 session 을 남기려면 그 id 가 필요하고, 호출자가
        매번 `--session` 을 적게 하면 잊는다 — 실측으로 첫 두 revision 이
        session 없이 기록됐다. 못 찾으면 `None` 이고, 그것 때문에 write 가
        실패하지는 않는다.
        """
        try:
            with self.ledger.connect() as conn:
                row = conn.execute(
                    "SELECT company_session_id FROM company_sessions "
                    "WHERE status='ACTIVE' ORDER BY created_at DESC LIMIT 1"
                ).fetchone()
        except (sqlite3.Error, KnowledgeUnavailable):
            return None
        return str(row["company_session_id"]) if row else None

    def company_evidence(self, *, limit: int = 50) -> list[dict]:
        """Wiki 저자가 `evidence:` provenance 를 적을 수 있게 **읽기만** 한다.

        §27 은 Wiki → Source/Evidence 로 되돌아갈 수 있어야 한다고 한다. 그
        연결을 적으려면 어떤 Evidence 가 있는지 알아야 하고, agent 는 상태 DB
        를 직접 열 수 없다 (`harness/policy.py` 의 state tamper 규칙). 그래서
        이 조회를 Gateway 표면에 둔다 — SELECT 뿐이고 쓰기 구문이 없다.
        """
        with self.ledger.connect() as conn:
            try:
                rows = conn.execute(
                    "SELECT e.evidence_id,e.provider,e.producer,e.status,"
                    "e.git_commit,e.created_at,a.path FROM "
                    "company_evidence_provenance e LEFT JOIN company_artifacts a "
                    "ON a.artifact_id=e.artifact_id ORDER BY e.created_at DESC "
                    "LIMIT ?", (int(limit),)).fetchall()
            except sqlite3.Error as exc:
                # 표가 없다는 것은 **이 DB 에 Company Evidence 가 기록된 적이
                # 없다**는 뜻이고 그것은 "없다" 이지 "고장" 이 아니다. 두
                # 낱말로 접지 않는다 — 하나는 정상이고 하나는 조사할 일이다.
                if "no such table" in str(exc):
                    return []
                raise KnowledgeUnavailable(
                    f"Company Evidence 를 읽을 수 없다: {exc}") from exc
        return [dict(row) for row in rows]

    def revisions(self, note_id: str) -> list[dict]:
        self.require()
        with self.ledger.connect() as conn:
            return self.ledger.revisions(conn, note_id)

    def conflicts(self, *, status: str = "OPEN") -> list[dict]:
        self.require()
        with self.ledger.connect() as conn:
            return self.ledger.conflicts(conn, status=status)

    def candidates(self, *, status: str | None = None) -> list[dict]:
        self.require()
        with self.ledger.connect() as conn:
            return self.ledger.candidates(conn, status=status)

    # ============================================================== Candidate

    def submit_candidate(self, content: str, *, writer: str, provider: str,
                         reason: str, kind: str = "update",
                         base_version: int | None = None,
                         base_hash: str | None = None,
                         task_id: int | None = None,
                         evidence_refs: Iterable[str] = (),
                         dedupe_key: str | None = None) -> dict:
        """장기 기억 가치가 있다고 **제안**한다. canonical 이 되지는 않는다.

        Candidate 는 unique identity 를 갖는다 (§59). Codex candidate A 와
        Claude candidate B 는 같은 note 를 겨냥해도 서로를 덮어쓰지 않는다 —
        둘 다 행으로 남고, canonical namespace 로 들어갈 때 판정된다.
        """
        self.require()
        if provider not in PROVIDERS:
            raise ValueError(f"알 수 없는 provider: {provider}")
        if kind not in CANDIDATE_KINDS:
            raise ValueError(f"알 수 없는 candidate kind: {kind}")
        if not reason.strip():
            raise ValueError("candidate 에는 이유가 필요하다")
        note = schema.parse(content)
        if not note.note_id:
            raise SchemaViolation("frontmatter `id` 가 없다")
        if note.note_id.startswith("mkn-"):
            raise SchemaViolation("Managed raw identities are not Company candidates")
        secrets = schema.scan_secrets(content)
        if secrets:
            from .errors import SecretDetected
            raise SecretDetected(f"자격증명으로 보이는 내용: {', '.join(secrets)}")

        with self.ledger.connect() as conn:
            conn.execute("BEGIN IMMEDIATE")
            candidate_id = ("kcand_" + hashlib.sha256(dedupe_key.encode()).hexdigest()
                            if dedupe_key is not None else ledger_mod.new_id("kcand"))
            previous = conn.execute("SELECT * FROM knowledge_candidates WHERE candidate_id=?",
                                    (candidate_id,)).fetchone()
            if previous:
                if previous['note_id'] != note.note_id:
                    raise ValueError("candidate dedupe identity mismatch")
                return dict(candidate_id=candidate_id,note_id=note.note_id,
                            status=previous['status'],kind=previous['kind'],base_version=previous['base_version'])
            row = self.ledger.note(conn, note.note_id)
            current_version = int(row["version"]) if row else 0
            current_hash = row["content_hash"] if row else ""
            resolved_version = (current_version if base_version is None
                                else int(base_version))
            resolved_hash = current_hash if base_hash is None else base_hash
            stamp = ledger_mod.now()
            conn.execute(
                "INSERT INTO knowledge_candidates VALUES"
                "(?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?)",
                (candidate_id, note.note_id, kind, note.type or "concept",
                 "CANDIDATE", writer, provider, self.company_session_id,
                 task_id, resolved_version, resolved_hash, content,
                 reason.strip(), ledger_mod.dumps(sorted(set(evidence_refs))),
                 None, stamp, stamp, None))
            conn.commit()
        self._log("candidate", f"{kind} | {note.note_id} | {provider}/{writer}")
        return {"candidate_id": candidate_id, "note_id": note.note_id,
                "status": "CANDIDATE", "kind": kind,
                "base_version": resolved_version}

    def update_candidate(self, candidate_id: str, *, content: str | None = None,
                         reason: str | None = None,
                         base_version: int | None = None,
                         base_hash: str | None = None) -> dict:
        """충돌한 provider 가 최신을 읽고 의도를 다시 반영할 수 있어야 한다 (§P4)."""
        self.require()
        with self.ledger.connect() as conn:
            conn.execute("BEGIN IMMEDIATE")
            row = conn.execute(
                "SELECT * FROM knowledge_candidates WHERE candidate_id=?",
                (candidate_id,)).fetchone()
            if row is None:
                raise KnowledgeUnavailable(f"candidate 가 없다: {candidate_id}")
            if row["status"] in ("PROMOTED", "REJECTED", "SUPERSEDED"):
                raise CandidateRejected(
                    f"이미 {row['status']} 된 candidate 는 고칠 수 없다")
            new_content = content if content is not None else row["content"]
            if content is not None and schema.scan_secrets(content):
                from .errors import SecretDetected
                raise SecretDetected("자격증명으로 보이는 내용")
            conn.execute(
                "UPDATE knowledge_candidates SET content=?,reason=?,"
                "base_version=?,base_hash=?,status='CANDIDATE',updated_at=? "
                "WHERE candidate_id=?",
                (new_content, (reason or row["reason"]),
                 int(base_version) if base_version is not None else row["base_version"],
                 base_hash if base_hash is not None else row["base_hash"],
                 ledger_mod.now(), candidate_id))
            conn.commit()
        return {"candidate_id": candidate_id, "status": "CANDIDATE"}

    def reject_candidate(self, candidate_id: str, *, reason: str) -> dict:
        self.require()
        with self.ledger.connect() as conn:
            conn.execute('BEGIN IMMEDIATE')
            row=conn.execute('SELECT status FROM knowledge_candidates WHERE candidate_id=?',(candidate_id,)).fetchone()
            if row is None:raise KnowledgeUnavailable(f'candidate 가 없다: {candidate_id}')
            if row['status']=='REJECTED':return dict(candidate_id=candidate_id,status='REJECTED')
            if row['status'] in ('PROMOTED','SUPERSEDED') or conn.execute('SELECT 1 FROM knowledge_revisions WHERE candidate_id=?',(candidate_id,)).fetchone():
                raise CandidateRejected('Terminal or durably committed candidate cannot be rejected')
            conn.execute(
                "UPDATE knowledge_candidates SET status='REJECTED',decision=?,"
                "decided_at=? WHERE candidate_id=? AND status IN ('CANDIDATE','VALIDATED')",
                (reason, ledger_mod.now(), candidate_id))
            conn.commit()
        return {"candidate_id": candidate_id, "status": "REJECTED"}

    # ------------------------------------------------------- 결정론적 검증

    def validate_candidate(self, candidate_id: str) -> dict:
        """CANDIDATE → VALIDATED. **provider 가 아니라 이 코드가 판정한다.**

        검사하는 것: schema, 경로 일관성, provenance 실체, base version 신선도,
        의미 충돌, 중복. 하나라도 걸리면 VALIDATED 가 되지 않는다.
        """
        self.require()
        with self.ledger.connect() as conn:
            conn.execute('BEGIN IMMEDIATE')
            row = conn.execute(
                "SELECT * FROM knowledge_candidates WHERE candidate_id=?",
                (candidate_id,)).fetchone()
            if row is None:
                raise KnowledgeUnavailable(f"candidate 가 없다: {candidate_id}")
            if row['status'] in ('PROMOTED','REJECTED','SUPERSEDED'):
                raise CandidateRejected('Terminal candidate cannot be revalidated')
            report = self._validate(conn, dict(row))
            if report["ok"]:
                conn.execute(
                    "UPDATE knowledge_candidates SET status='VALIDATED',"
                    "updated_at=? WHERE candidate_id=?",
                    (ledger_mod.now(), candidate_id))
            self._record_conflicts(conn, row["note_id"], candidate_id, report)
            conn.commit()
        return report

    @staticmethod
    def _record_conflicts(conn: sqlite3.Connection, note_id: str,
                          candidate_id: str, report: dict) -> None:
        """찾은 모순을 **통과했든 막혔든** 기록한다.

        `accept_conflict` 로 통과시킨 경우에도 남겨야 한다 — §18 은 모순을
        지우지 말라고 하고, 통과가 곧 해소는 아니다.
        """
        detail = report["conflict"]
        if detail["contradictions"] or detail["declared_contradicts"]:
            ledger_mod.Ledger.record_conflict(
                conn, kind="KNOWLEDGE_CONFLICT", note_id=note_id,
                candidate_id=candidate_id, detail=detail)
        for duplicate in detail["near_duplicates"]:
            ledger_mod.Ledger.record_conflict(
                conn, kind="DUPLICATE_PAGE", note_id=note_id,
                candidate_id=candidate_id,
                detail={"duplicate_of": duplicate["note_id"],
                        "overlap": duplicate["overlap"]})

    def _validate(self, conn: sqlite3.Connection, candidate: dict) -> dict:
        note = schema.parse(candidate["content"])
        problems = list(schema.validate(
            note, strict_provenance=candidate["kind"] != "archive"))

        if note.note_id != candidate["note_id"]:
            problems.append("candidate 의 note_id 가 본문 frontmatter 와 다르다")
        try:
            expected_path = schema.path_for(note)
        except SchemaViolation as exc:
            problems.append(str(exc))
            expected_path = ""

        row = self.ledger.note(conn, note.note_id)
        if row is not None:
            if int(candidate["base_version"]) != int(row["version"]):
                problems.append(
                    f"STALE_BASE: base_version={candidate['base_version']} "
                    f"현재={row['version']} — 최신을 읽고 다시 제출해야 한다")
            elif candidate["base_hash"] and candidate["base_hash"] != row["content_hash"]:
                problems.append("STALE_BASE: base_hash 가 현재 내용과 다르다")
            if expected_path and row["path"] != expected_path:
                problems.append(
                    f"type 변경으로 경로가 달라진다: {row['path']} → {expected_path}. "
                    "supersede 로 처리해야 한다")
        elif int(candidate["base_version"]) != 0:
            problems.append("새 note 인데 base_version 이 0 이 아니다")

        problems.extend(self._check_provenance(conn, note))

        if candidate["kind"] == "correction" and not candidate["reason"].strip():
            problems.append("correction 에는 reason 이 필요하다 (§41)")

        existing = self._canonical_notes(conn, exclude=note.note_id)
        report = conflict_mod.detect(note, existing)
        if report.contradictions:
            problems.append(
                f"KNOWLEDGE_CONFLICT: 기존 canonical 주장과 모순 "
                f"{len(report.contradictions)}건")
        if report.duplicates:
            problems.append(
                "DUPLICATE_PAGE: 거의 같은 내용의 page 가 이미 있다 "
                f"({report.duplicates[0][0]})")
        if report.declared:
            problems.append(
                f"명시적 contradicts 선언: {', '.join(report.declared)} — "
                "`## Contradictions` 로 관리하거나 supersedes 로 대체해야 한다")

        return {
            "candidate_id": candidate["candidate_id"],
            "note_id": note.note_id,
            "ok": not problems,
            "problems": problems,
            "conflict": report.to_dict(),
            "expected_path": expected_path,
        }

    def _check_provenance(self, conn: sqlite3.Connection,
                          note: schema.Note) -> list[str]:
        """`sources:` 의 **모든 참조를 실제로 확인한다** (§27).

        형식만 맞으면 통과시키면 provenance 는 장식이 된다. `harness` 의 memory
        가 같은 규칙을 쓴다 — "기계가 확인할 수 있는 참조가 필요하고, 저장 전에
        실제로 확인한다".
        """
        problems: list[str] = []
        for ref in note.sources:
            if not ref.startswith(SOURCE_PREFIXES):
                problems.append(
                    f"확인할 수 없는 source 형식: {ref} "
                    f"(허용: {', '.join(SOURCE_PREFIXES)})")
                continue
            prefix, _, value = ref.partition(":")
            value = value.strip()
            if prefix == "source":
                found = conn.execute(
                    "SELECT 1 FROM knowledge_sources WHERE source_id=? AND classification<>'customer-managed-raw'",
                    (value,)).fetchone()
                if not found:
                    problems.append(f"raw source 가 없다: {ref}")
            elif prefix == "evidence":
                found = self._evidence_exists(conn, value)
                if not found:
                    problems.append(f"Company Evidence 가 없다: {ref}")
            elif prefix == "checkpoint":
                found = self._checkpoint_exists(conn, value)
                if not found:
                    problems.append(f"Checkpoint 가 없다: {ref}")
            elif prefix in ("task", "run"):
                if not self._harness_row_exists(conn, prefix, value):
                    problems.append(f"Harness {prefix} 가 없다: {ref}")
            elif prefix == "repo":
                if not (self.root / value).exists():
                    problems.append(f"저장소 파일이 없다: {ref}")
            elif prefix == "wiki":
                if self.ledger.note(conn, value) is None:
                    problems.append(f"Wiki note 가 없다: {ref}")
        return problems

    @staticmethod
    def _evidence_exists(conn: sqlite3.Connection, evidence_id: str) -> bool:
        """Company Evidence 를 **읽기만** 한다. 쓰지 않는다."""
        try:
            return conn.execute(
                "SELECT 1 FROM company_evidence_provenance WHERE evidence_id=?",
                (evidence_id,)).fetchone() is not None
        except sqlite3.Error:
            return False

    @staticmethod
    def _harness_row_exists(conn: sqlite3.Connection, kind: str,
                            value: str) -> bool:
        """Harness task / run 을 **읽기만** 한다. 표 이름은 고정 목록에서 고른다."""
        table = {"task": "tasks", "run": "runs"}[kind]
        if not value.isdigit():
            return False
        try:
            return conn.execute(f"SELECT 1 FROM {table} WHERE id=?",
                                (int(value),)).fetchone() is not None
        except sqlite3.Error:
            return False

    @staticmethod
    def _checkpoint_exists(conn: sqlite3.Connection, checkpoint_id: str) -> bool:
        try:
            return conn.execute(
                "SELECT 1 FROM company_checkpoints WHERE checkpoint_id=?",
                (checkpoint_id,)).fetchone() is not None
        except sqlite3.Error:
            return False

    def _canonical_notes(self, conn: sqlite3.Connection, *,
                         exclude: str = "") -> dict[str, schema.Note]:
        out: dict[str, schema.Note] = {}
        for row in self.ledger.notes(conn, status="canonical"):
            if row["note_id"] == exclude:
                continue
            try:
                out[row["note_id"]] = self.vault.read_note(row["path"])
            except OSError:
                continue
        return out

    # ============================================================== Promote

    def promote(self, candidate_id: str, *,
                accept_conflict: bool = False) -> dict:
        """VALIDATED candidate 를 canonical 로 commit 한다.

        `accept_conflict` 는 충돌을 **무시**하는 스위치가 아니다. 후보가
        `## Contradictions` 로 모순을 명시적으로 관리하고 있을 때만 통과시키고,
        그때도 KNOWLEDGE_CONFLICT 기록은 남는다 (§18 — 모순을 지우지 않는다).
        """
        self.require()
        with self.ledger.connect() as conn:
            row = conn.execute(
                "SELECT * FROM knowledge_candidates WHERE candidate_id=?",
                (candidate_id,)).fetchone()
            if row is None:
                raise KnowledgeUnavailable(f"candidate 가 없다: {candidate_id}")
            if row["status"] in ('PROMOTED','REJECTED','SUPERSEDED'):
                raise CandidateRejected("Terminal candidate cannot be promoted")
            committed=conn.execute(
                'SELECT r.*,n.path,n.status AS note_status FROM knowledge_revisions r '
                'JOIN knowledge_notes n ON n.note_id=r.note_id AND n.version=r.version '
                'AND n.content_hash=r.new_hash WHERE r.candidate_id=? AND r.note_id=?',
                (candidate_id,row['note_id'])).fetchone()
            if committed and self.vault.digest(committed['path'])==committed['new_hash']:
                # A durable canonical commit may precede an index/log I/O failure.
                # Retry that derived projection, never create a second revision.
                self.rebuild_index()
                changed=conn.execute("UPDATE knowledge_candidates SET status='PROMOTED',decision=?,decided_at=? WHERE candidate_id=? AND status IN ('CANDIDATE','VALIDATED')",
                                     ('Recovered committed revision; index rebuilt',ledger_mod.now(),candidate_id)).rowcount
                if changed!=1:raise CandidateRejected('Candidate lifecycle changed during projection recovery')
                conn.commit()
                return dict(note_id=row['note_id'],path=committed['path'],version=committed['version'],content_hash=committed['new_hash'],previous_version=committed['previous_version'],operation=committed['operation'],status=committed['note_status'],candidate_id=candidate_id,recovered=True)
            candidate = dict(row)
            report = self._validate(conn, candidate)
            self._record_conflicts(conn, candidate["note_id"], candidate_id,
                                   report)
            conn.commit()

        # ## source-summary 의 모순은 막지 않는다
        #
        # source summary 는 **그 source 가 무엇이라고 말하는가** 의 기록이다.
        # 기존 지식과 모순된다는 이유로 기록 자체를 거부하면, 기존 synthesis 를
        # challenge 하는 source 가 Vault 에 들어오지 못한다 — §18 이 정확히
        # 금지하는 것이다. 그래서 여기서는 conflict 를 **기록하고 통과**시키고,
        # 해결은 concept/decision 층에서 한다.
        #
        # concept·decision·synthesis 의 모순은 계속 막는다. 그것은 Wiki 자신의
        # 주장이고, 모순된 주장을 canonical 로 둘 수는 없다.
        conflict_ok = accept_conflict or candidate["kind"] == "source-summary"
        blocking = [p for p in report["problems"]
                    if not (conflict_ok and p.startswith(
                        ("KNOWLEDGE_CONFLICT", "명시적 contradicts")))]
        if accept_conflict:
            note = schema.parse(candidate["content"])
            if not any(h in note.headings()
                       for h in schema.CONTRADICTION_HEADINGS):
                blocking.append(
                    "accept_conflict 는 `## Contradictions` section 이 있을 때만 "
                    "쓸 수 있다 — 모순을 조용히 남기지 않는다 (§18)")
        if blocking:
            stale = [p for p in blocking if p.startswith("STALE_BASE")]
            with self.ledger.connect() as conn:
                conn.execute(
                    "UPDATE knowledge_candidates SET status='CANDIDATE',"
                    "decision=?,updated_at=? WHERE candidate_id=?",
                    ("; ".join(blocking)[:900], ledger_mod.now(), candidate_id))
                if stale:
                    # ## 왜 별도 code 인가
                    #
                    # stale base 는 "후보가 틀렸다" 가 아니라 "그 사이 누가
                    # 먼저 썼다" 다. 거부와 충돌을 한 code 로 접으면 호출자가
                    # 재시도할 수 있는 경우와 없는 경우를 구분할 수 없고,
                    # §P3/§P4 가 요구하는 것이 정확히 그 구분이다.
                    ledger_mod.Ledger.record_conflict(
                        conn, kind="WRITE_CONFLICT",
                        note_id=candidate["note_id"],
                        candidate_id=candidate_id,
                        detail={"problems": stale,
                                "given_base_version": int(candidate["base_version"])})
                conn.commit()
            if stale:
                raise WriteConflict("; ".join(stale))
            raise CandidateRejected("; ".join(blocking))

        result = self.commit(
            candidate["content"], base_version=int(candidate["base_version"]),
            base_hash=candidate["base_hash"], writer=candidate["writer"],
            provider=candidate["provider"] or "harness",
            operation=candidate["kind"], candidate_id=candidate_id,
            task_id=candidate["task_id"],
            evidence_refs=ledger_mod.loads(candidate["evidence_refs_json"], []),
            summary=candidate["reason"])
        with self.ledger.connect() as conn:
            changed=conn.execute(
                "UPDATE knowledge_candidates SET status='PROMOTED',decision=?,"
                "decided_at=? WHERE candidate_id=? AND status IN ('CANDIDATE','VALIDATED')",
                ("deterministic validation PASS", ledger_mod.now(), candidate_id)).rowcount
            if changed!=1:raise CandidateRejected('Candidate lifecycle changed during promotion')
            conn.commit()
        result["candidate_id"] = candidate_id
        return result

    # ============================================================== Commit

    def commit(self, content: str, *, base_version: int, base_hash: str,
               writer: str, provider: str, operation: str,
               candidate_id: str | None = None, task_id: int | None = None,
               attempt: int | None = None, evidence_refs: Iterable[str] = (),
               summary: str = "", status: str | None = None,
               provider_metadata: dict | None = None) -> dict:
        """Write Coordinator — **여기가 유일한 canonical write 경로다.**

        순서가 중요하다:

            1. schema 검증 (거부되면 디스크를 건드리지 않는다)
            2. 내용을 temp 로 내구화 (stage)
            3. BEGIN IMMEDIATE — 외부 편집 / version / hash 대조
            4. ledger UPDATE + revision INSERT + links 재작성
            5. os.replace (atomic)
            6. COMMIT

        version/hash 대조 없이 파일을 쓰는 분기는 이 함수에 **없다.** 그것이
        last-writer-wins 가 코드에 존재하지 않는다는 뜻이고,
        `tests/test_knowledge_concurrency.py` 가 그것을 소스로 단언한다.

        ## `status` 는 lifecycle **전이 요청**이다

        `None` 이면 전이하지 않는다 — 기존 note 는 저장된 lifecycle 을 그대로
        유지하고, 새 note 만 `canonical` 로 시작한다.

        예전에는 기본값이 `"canonical"` 이었고 그 값을 frontmatter 위에
        무조건 덮어썼다. 그래서 **내용만 고치는 update 가 lifecycle 전이를
        몰래 수행**했다 — superseded note 를 한 번 고치면 canonical 로
        되살아났고, 실제 운영에서 `q-obsidian-headless-sync` 가 그렇게
        v4 에서 부활했다. content mutation 과 lifecycle transition 은 다른
        일이고, 이제 후자는 호출자가 명시해야 한다.
        """
        self.require()
        if provider not in PROVIDERS:
            raise ValueError(f"알 수 없는 provider: {provider}")
        note = schema.parse(content)
        if note.note_id.startswith("mkn-"):
            raise SchemaViolation("Managed raw identities cannot enter Company canonical notes")
        note.meta["status"] = self._effective_status(note, status)
        note.meta["updated"] = schema.today()
        note.meta.setdefault("created", schema.today())
        note.meta["source_count"] = str(len(note.sources))
        rendered = schema.render(note)
        schema.assert_valid(note, strict_provenance=operation != "archive")
        path = schema.path_for(note)

        staged_hash, temp_name = self.vault.stage(path, rendered)
        conn = self.ledger.connect()
        try:
            conn.execute("BEGIN IMMEDIATE")
            if candidate_id:
                candidate_state=conn.execute('SELECT status FROM knowledge_candidates WHERE candidate_id=?',(candidate_id,)).fetchone()
                if candidate_state and candidate_state['status'] not in ('CANDIDATE','VALIDATED'):
                    raise CandidateRejected('Candidate lifecycle changed before canonical commit')
            row = self.ledger.note(conn, note.note_id)
            disk_hash = self.vault.digest(path)

            if row is None:
                if disk_hash:
                    ledger_mod.Ledger.record_conflict(
                        conn, kind="EXTERNAL_EDIT_DETECTED",
                        note_id=note.note_id, candidate_id=candidate_id,
                        detail={"path": path, "disk_hash": disk_hash,
                                "ledger_hash": "",
                                "note": "ledger 에 없는 파일이 이미 있다"})
                    conn.commit()
                    raise ExternalEdit(
                        f"ledger 에 없는 파일이 이미 있다: {path} "
                        f"(`knowledge reconcile {note.note_id}` 로 받아들인다)")
                if int(base_version) != 0:
                    ledger_mod.Ledger.record_conflict(
                        conn, kind="WRITE_CONFLICT", note_id=note.note_id,
                        candidate_id=candidate_id,
                        detail={"expected_base_version": 0,
                                "given_base_version": int(base_version)})
                    conn.commit()
                    raise WriteConflict(
                        f"새 note 인데 base_version={base_version} 이다 (0 이어야 한다)")
                previous_version, previous_hash = 0, ""
            else:
                if disk_hash and disk_hash != row["content_hash"]:
                    ledger_mod.Ledger.record_conflict(
                        conn, kind="EXTERNAL_EDIT_DETECTED",
                        note_id=note.note_id, candidate_id=candidate_id,
                        detail={"path": path, "disk_hash": disk_hash,
                                "ledger_hash": row["content_hash"],
                                "note": "사람의 편집이 provider 변경보다 높다"})
                    conn.commit()
                    raise ExternalEdit(
                        f"외부 편집이 감지됐다: {path} — 덮어쓰지 않는다 "
                        f"(`knowledge reconcile {note.note_id}`)")
                if (int(base_version) != int(row["version"])
                        or (base_hash and base_hash != row["content_hash"])):
                    ledger_mod.Ledger.record_conflict(
                        conn, kind="WRITE_CONFLICT", note_id=note.note_id,
                        candidate_id=candidate_id,
                        detail={"current_version": int(row["version"]),
                                "given_base_version": int(base_version),
                                "current_hash": row["content_hash"],
                                "given_base_hash": base_hash})
                    conn.commit()
                    raise WriteConflict(
                        f"stale write: base_version={base_version} "
                        f"현재={row['version']} — 최신을 읽고 다시 시도한다")
                previous_version = int(row["version"])
                previous_hash = row["content_hash"]

            version = previous_version + 1
            stamp = ledger_mod.now()
            created = row["created_at"] if row else stamp
            if row:
                conn.execute(
                    "UPDATE knowledge_notes SET path=?,type=?,status=?,title=?,"
                    "summary=?,version=?,content_hash=?,source_count=?,updated_at=? "
                    "WHERE note_id=? AND version=?",
                    (path, note.type, note.status, note.title, note.summary,
                     version, staged_hash, len(note.sources), stamp,
                     note.note_id, previous_version))
            else:
                conn.execute(
                    "INSERT INTO knowledge_notes VALUES(?,?,?,?,?,?,?,?,?,?,?)",
                    (note.note_id, path, note.type, note.status, note.title,
                     note.summary, version, staged_hash, len(note.sources),
                     created, stamp))
            conn.execute(
                "INSERT INTO knowledge_revisions VALUES(?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?)",
                (ledger_mod.new_id("krev"), note.note_id, version,
                 previous_version, previous_hash, staged_hash, operation,
                 writer, provider,
                 ledger_mod.dumps(provider_metadata or {}),
                 self.company_session_id, task_id, attempt, candidate_id,
                 ledger_mod.dumps(sorted(set(evidence_refs))),
                 (summary or operation)[:500], stamp))
            ledger_mod.Ledger.replace_links(conn, note.note_id, note.links())
            ledger_mod.Ledger.resolve_conflicts_for(
                conn, note.note_id, ("WRITE_CONFLICT",),
                f"superseded by version {version}")
            self.vault.commit_staged(path, temp_name)
            temp_name = ""
            conn.commit()
        except BaseException:
            conn.rollback()
            raise
        finally:
            if temp_name:
                self.vault.discard_staged(temp_name)
            conn.close()

        self.rebuild_index()
        self._log("update", f"{operation} | {note.note_id} v{version} | "
                            f"{provider}/{writer}")
        return {"note_id": note.note_id, "path": path, "version": version,
                "content_hash": staged_hash, "previous_version": previous_version,
                "operation": operation, "status": note.status}

    def _effective_status(self, note: schema.Note,
                          requested: str | None) -> str:
        """이 write 가 남길 lifecycle status.

        ## 규칙

            새 note          requested 가 있으면 그것, 없으면 canonical
            기존 note        requested 가 있으면 그것(명시적 전이),
                             없으면 **저장된 lifecycle 을 보존**

        후보 frontmatter 는 lifecycle 권한을 갖지 않는다. 신뢰하면 provider 가
        일반 update 에 `status: canonical` 을 적어 superseded note 를 되살릴 수
        있다. 그렇다고 조용히 무시하지도 않는다 — 제출한 것과 저장된 것이
        말없이 달라지는 것은 이 버그와 같은 종류의 문제다. 그래서 **다른
        lifecycle 을 주장하면 거부**한다.

        `candidate` 는 예외다 (`LIFECYCLE_NEUTRAL`). template 기본값이고
        lifecycle 주장이 아니라 "아직 승격 전" 표식이다.

        ## 동시성

        여기서 읽는 행은 transaction 밖이지만 경쟁에 열려 있지 않다. status 를
        바꾸는 경로는 전부 version 을 올리므로, 아래 transaction 의
        `base_version`/`base_hash` 대조가 통과했다면 그것은 여기서 본 바로 그
        행이다. 바뀌었다면 `WRITE_CONFLICT` 로 거부된다.
        """
        note_id = note.note_id
        existing = None
        if note_id:
            with self.ledger.connect() as conn:
                existing = self.ledger.note(conn, note_id)

        if existing is None:
            return requested or "canonical"

        persisted = str(existing["status"] or "").strip()
        if not persisted or persisted == LIFECYCLE_NEUTRAL:
            persisted = "canonical"
        effective = requested or persisted

        declared = str(note.meta.get("status") or "").strip()
        if declared and declared != LIFECYCLE_NEUTRAL and declared != effective:
            raise LifecycleViolation(
                f"내용 수정으로 lifecycle 을 바꿀 수 없다: {note_id} 는 "
                f"'{persisted}' 인데 후보가 '{declared}' 를 요구한다. "
                f"lifecycle 전이는 전용 operation(예: supersede)으로만 한다")
        return effective

    # ============================================================== 충돌 해소

    def resolve_conflict(self, conflict_id: str, *, resolution: str) -> dict:
        """충돌 하나를 명시적으로 닫는다.

        해소할 수 없는 queue 는 queue 가 아니다 — §17 은 충돌을 "해결 대상에
        넣는다" 고 하고, 넣은 것을 꺼내는 경로가 없으면 report 는 자라기만 한다.

        닫는 것은 **report** 이고 지식이 아니다. note 내용은 건드리지 않는다.
        """
        self.require()
        if not resolution.strip():
            raise ValueError("충돌을 닫으려면 이유가 필요하다")
        with self.ledger.connect() as conn:
            row = conn.execute(
                "SELECT * FROM knowledge_conflicts WHERE conflict_id=?",
                (conflict_id,)).fetchone()
            if row is None:
                raise KnowledgeUnavailable(f"충돌이 없다: {conflict_id}")
            ledger_mod.Ledger.resolve_conflict(conn, conflict_id,
                                               resolution.strip())
            conn.commit()
        self._log("resolve", f"{row['kind']} | {conflict_id} | {resolution[:80]}")
        return {"conflict_id": conflict_id, "status": "RESOLVED",
                "kind": row["kind"]}

    def recheck_conflicts(self) -> dict:
        """열린 충돌을 **현재 내용에 대해 다시 판정**한다.

        탐지기를 고치거나 note 가 갱신되면 옛 기록이 남는다. 그것을 손으로
        닫게 하면 사람이 진짜 충돌과 지나간 충돌을 구분해야 하고, 그 구분은
        기계가 할 수 있다.

        재현되지 않는 것만 닫는다. **재현되는 것은 건드리지 않는다** — 그것이
        자동 destructive correction 과 다른 점이다 (§33).
        """
        self.require()
        closed, kept = [], []
        with self.ledger.connect() as conn:
            open_conflicts = self.ledger.conflicts(conn, status="OPEN")
            canonical = self._canonical_notes(conn)
            for record in open_conflicts:
                note_id = record["note_id"] or ""
                row = self.ledger.note(conn, note_id) if note_id else None
                verdict = self._reproduces(conn, record, row, canonical)
                if verdict is None:
                    ledger_mod.Ledger.resolve_conflict(
                        conn, record["conflict_id"],
                        f"recheck: 현재 내용에서 재현되지 않는다 "
                        f"(version={row['version'] if row else 'none'})")
                    closed.append({"conflict_id": record["conflict_id"],
                                   "kind": record["kind"], "note_id": note_id})
                else:
                    kept.append({"conflict_id": record["conflict_id"],
                                 "kind": record["kind"], "note_id": note_id,
                                 "reason": verdict})
            conn.commit()
        if closed:
            self._log("recheck", f"closed={len(closed)} kept={len(kept)}")
        return {"closed": closed, "still_open": kept}

    def _reproduces(self, conn: sqlite3.Connection, record: dict,
                    row: sqlite3.Row | None,
                    canonical: dict[str, schema.Note]) -> str | None:
        """이 충돌이 지금도 사실인가. 사실이면 이유, 아니면 None."""
        kind, note_id = record["kind"], record["note_id"] or ""
        if kind == "WRITE_CONFLICT":
            # 기록된 base 보다 note 가 앞서 있으면 그 경합은 이미 지나갔다.
            if row is None:
                return None
            given = record["detail"].get("given_base_version")
            if given is None or int(given) < int(row["version"]):
                return None
            return "base version 이 아직 현재와 같다"
        if kind == "EXTERNAL_EDIT_DETECTED":
            if row is None:
                return None
            disk = self.vault.digest(row["path"])
            if not disk or disk == row["content_hash"]:
                return None
            return "디스크가 여전히 ledger 와 다르다"
        if kind == "DUPLICATE_PAGE":
            other = record["detail"].get("duplicate_of")
            left = canonical.get(note_id)
            right = canonical.get(str(other))
            if left is None or right is None:
                return None
            score = conflict_mod.overlap(left.body, right.body)
            if score < conflict_mod.DUPLICATE_THRESHOLD:
                return None
            return f"여전히 거의 같다 (겹침 {score:.2f})"
        if kind == "KNOWLEDGE_CONFLICT":
            candidate = canonical.get(note_id)
            if candidate is None:
                return None
            others = {k: v for k, v in canonical.items() if k != note_id}
            report = conflict_mod.detect(candidate, others)
            if not report.contradictions and not report.declared:
                return None
            return f"모순 {len(report.contradictions)}건이 여전히 탐지된다"
        return "알 수 없는 kind — 사람이 판단한다"

    # ============================================================== 외부 편집

    def reconcile(self, note_id: str, *, writer: str = "human",
                  summary: str = "external Obsidian edit accepted") -> dict:
        """디스크 내용을 **새 external revision 으로 받아들인다** (§14).

        사람 변경은 provider 변경보다 높은 authority 다. 그래서 ledger 를
        디스크에 맞추고, 그 반대로는 하지 않는다. revision lineage 에
        `writer='human'`, `provider=NULL` 로 남으므로 누가 고쳤는지 보인다.
        """
        self.require()
        conn = self.ledger.connect()
        try:
            conn.execute("BEGIN IMMEDIATE")
            row = self.ledger.note(conn, note_id)
            if row is None:
                raise KnowledgeUnavailable(f"note 가 없다: {note_id}")
            path = row["path"]
            disk_hash = self.vault.digest(path)
            if not disk_hash:
                raise KnowledgeUnavailable(f"파일이 없다: {path}")
            if disk_hash == row["content_hash"]:
                conn.rollback()
                return {"note_id": note_id, "changed": False,
                        "version": int(row["version"])}
            note = self.vault.read_note(path)
            problems = schema.validate(note)
            version = int(row["version"]) + 1
            stamp = ledger_mod.now()
            conn.execute(
                "UPDATE knowledge_notes SET title=?,summary=?,status=?,type=?,"
                "version=?,content_hash=?,source_count=?,updated_at=? "
                "WHERE note_id=? AND version=?",
                (note.title, note.summary, note.status or row["status"],
                 note.type or row["type"], version, disk_hash,
                 len(note.sources), stamp, note_id, int(row["version"])))
            conn.execute(
                "INSERT INTO knowledge_revisions VALUES(?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?)",
                (ledger_mod.new_id("krev"), note_id, version,
                 int(row["version"]), row["content_hash"], disk_hash,
                 "external-edit", writer, None,
                 ledger_mod.dumps({"schema_problems": problems}),
                 self.company_session_id, None, None, None,
                 ledger_mod.dumps([]), summary[:500], stamp))
            ledger_mod.Ledger.replace_links(conn, note_id, note.links())
            ledger_mod.Ledger.resolve_conflicts_for(
                conn, note_id, ("EXTERNAL_EDIT_DETECTED",),
                f"accepted as external revision {version}")
            conn.commit()
        finally:
            conn.close()
        self.rebuild_index()
        self._log("reconcile", f"external-edit | {note_id} v{version}")
        return {"note_id": note_id, "changed": True, "version": version,
                "content_hash": disk_hash, "schema_problems": problems}

    # ============================================================== link / supersede

    def link(self, note_id: str, target: str, *, writer: str, provider: str,
             reason: str = "") -> dict:
        """의미 있는 관계를 추가한다. 내용 변경이므로 candidate 를 지난다.

        모든 고유명사를 wikilink 로 만들지 않는다 (§35) — 이 호출은 한 번에
        관계 하나만 추가한다. graph 를 예쁘게 만들기 위한 일괄 링크 생성
        기능은 두지 않는다.
        """
        self.require()
        with self.ledger.connect() as conn:
            row = self.ledger.note(conn, note_id)
            if row is None:
                raise KnowledgeUnavailable(f"note 가 없다: {note_id}")
            if self.ledger.note(conn, target) is None:
                raise KnowledgeUnavailable(f"link 대상 note 가 없다: {target}")
            note = self.vault.read_note(row["path"])
            version, content_hash = int(row["version"]), row["content_hash"]
        if target in note.links():
            return {"note_id": note_id, "target": target, "already": True}
        related = note.section("## Related")
        if related:
            note.body = note.body.replace(
                related, related.rstrip() + f"\n- [[{target}]]", 1)
        else:
            note.body = note.body.rstrip() + f"\n\n## Related\n\n- [[{target}]]\n"
        meta_related = [str(x) for x in note.meta.get("related", [])]
        if target not in meta_related:
            note.meta["related"] = meta_related + [target]
        return self.submit_candidate(
            schema.render(note), writer=writer, provider=provider, kind="link",
            reason=reason or f"link {note_id} → {target}",
            base_version=version, base_hash=content_hash)

    def supersede(self, note_id: str, *, by: str, writer: str,
                  provider: str, reason: str) -> dict:
        """기존 page 를 지우지 않고 `superseded` 로 표시한다 (§18).

        내용을 삭제하는 경로를 두지 않는다 — 대체된 것도 이력이다.
        """
        self.require()
        with self.ledger.connect() as conn:
            row = self.ledger.note(conn, note_id)
            if row is None:
                raise KnowledgeUnavailable(f"note 가 없다: {note_id}")
            if self.ledger.note(conn, by) is None:
                raise KnowledgeUnavailable(f"대체하는 note 가 없다: {by}")
            note = self.vault.read_note(row["path"])
            version, content_hash = int(row["version"]), row["content_hash"]
        note.meta["status"] = "superseded"
        note.meta["related"] = sorted(
            {*(str(x) for x in note.meta.get("related", [])), by})
        marker = f"\n\n## Superseded Claims\n\n이 page 는 [[{by}]] 로 대체됐다.\n\n- {reason}\n"
        if "## Superseded Claims" not in note.body:
            note.body = note.body.rstrip() + marker
        result = self.commit(
            schema.render(note), base_version=version, base_hash=content_hash,
            writer=writer, provider=provider, operation="supersede",
            summary=reason, status="superseded")
        return result

    # ============================================================== index / log

    def rebuild_index(self) -> str:
        """`index.md` 를 ledger 에서 **생성한다**.

        index 는 지식이 아니라 projection 이다. 그래서 candidate 를 지나지
        않고 직접 쓴다 — 사람이 고칠 대상이 아니고, ledger 와 다르면 그것이
        버그다 (§63 이 lint 로 확인하는 것).
        """
        self.require()
        with self.ledger.connect() as conn:
            rows = self.ledger.notes(conn)
        lines = [
            "# Index",
            "",
            "이 파일은 `python -m company knowledge reindex` 가 ledger 에서",
            "생성한다. 직접 고치지 말 것 — 다음 갱신에 덮어쓰인다.",
            "",
        ]
        by_type: dict[str, list[dict]] = {}
        for row in rows:
            by_type.setdefault(row["type"], []).append(row)
        for page_type in sorted(by_type):
            lines.append(f"## {page_type}")
            lines.append("")
            for row in sorted(by_type[page_type], key=lambda r: r["note_id"]):
                lines.append(f"- [[{row['note_id']}]] — {row['summary'] or row['title']}")
                lines.append(f"    - type: {row['type']} · status: {row['status']}"
                             f" · sources: {row['source_count']}"
                             f" · updated: {row['updated_at'][:10]}")
            lines.append("")
        text = "\n".join(lines)
        self.vault.atomic_write("wiki/index.md", text)
        return text

    def _log(self, operation: str, summary: str) -> None:
        """`log.md` 는 append-only 다 (§23, §62). 과거 entry 를 다시 쓰지 않는다."""
        try:
            self.vault.append(
                "wiki/log.md",
                f"\n## [{schema.today()}] {operation} | {summary}\n")
        except OSError:
            # log 를 못 써도 canonical write 를 되돌리지 않는다. ledger 의
            # revision 이 이미 사실을 담고 있고, log 는 사람이 grep 하는 사본이다.
            pass

    def log(self, operation: str, summary: str) -> None:
        self._log(operation, summary)

    # ============================================================== 복구

    def reindex_from_vault(self) -> dict:
        """디스크의 Wiki 로 ledger 를 재구성한다.

        ledger 를 잃어도 canonical 지식은 Markdown 에 남아 있어야 한다 —
        그것이 Obsidian 을 쓰는 이유의 절반이다. version 은 1 로 재설정되고
        revision lineage 는 `rebuild` 한 줄로 시작한다. **이력을 복원한다고
        주장하지 않는다.**
        """
        self.require()
        adopted, failed = [], []
        conn = self.ledger.connect()
        try:
            conn.execute("BEGIN IMMEDIATE")
            for path in self.vault.note_paths():
                try:
                    note = self.vault.read_note(path)
                    if not note.note_id:
                        failed.append({"path": path, "reason": "frontmatter id 없음"})
                        continue
                    digest = self.vault.digest(path)
                    stamp = ledger_mod.now()
                    row = self.ledger.note(conn, note.note_id)
                    if row and row["content_hash"] == digest:
                        continue
                    if row:
                        continue  # 살아 있는 ledger 는 건드리지 않는다
                    conn.execute(
                        "INSERT INTO knowledge_notes VALUES(?,?,?,?,?,?,?,?,?,?,?)",
                        (note.note_id, path, note.type or "concept",
                         note.status or "canonical", note.title, note.summary,
                         1, digest, len(note.sources), stamp, stamp))
                    conn.execute(
                        "INSERT INTO knowledge_revisions VALUES"
                        "(?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?)",
                        (ledger_mod.new_id("krev"), note.note_id, 1, 0, "",
                         digest, "rebuild", "harness", None,
                         ledger_mod.dumps({}), self.company_session_id, None,
                         None, None, ledger_mod.dumps([]),
                         "ledger rebuilt from vault", stamp))
                    ledger_mod.Ledger.replace_links(conn, note.note_id,
                                                    note.links())
                    adopted.append(note.note_id)
                except (OSError, ValueError, SchemaViolation) as exc:
                    failed.append({"path": path, "reason": str(exc)})
            conn.commit()
        finally:
            conn.close()
        self.rebuild_index()
        return {"adopted": adopted, "failed": failed}
