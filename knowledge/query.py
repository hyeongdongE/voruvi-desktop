"""Query — Wiki-first retrieval. 매번 처음부터 synthesis 하지 않는다.

## 이번에 만들지 않는 것

    Raw documents → Embedding DB → 매 질문마다 raw chunk 검색
                  → 매번 처음부터 synthesis

## 이번에 만드는 것

    Question
      ↓ index (ledger projection — 본문을 읽지 않는다)
      ↓ Wiki page 후보
      ↓ 필요한 page / 필요한 절만
      ↓ 필요할 때만 Raw Source / Evidence 확인
    Answer

`knowledge is compiled once and maintained continuously` 가 핵심이다. 질문
시점에 하는 일은 **이미 컴파일된 지식을 고르는 것**이고, raw source 는
검증이 필요할 때만 펼친다.

## 답을 만들지 않는다

이 모듈은 retrieval plan 을 돌려준다. 답을 쓰는 것은 provider 다 —
결정론적 control plane 이 자연어 답을 만들기 시작하면 그 답의 근거를
검증할 방법이 없다. 여기서 보장하는 것은 "어떤 근거를 어떤 순서로 봤는가"
뿐이고, 그것이 검증 가능한 부분이다.
"""

from __future__ import annotations

from dataclasses import dataclass, field

from . import schema, search
from .gateway import Gateway

#: 절 단위로 펼칠 때 우선하는 heading 순서.
PREFERRED_SECTIONS = ("## Current Synthesis", "## Claims", "## Summary",
                      "## Decision", "## Contradictions")

#: 본문 전체를 주는 대신 절만 주는 기준 byte. 넘으면 절로 자른다.
SECTION_CUTOFF = 1800


@dataclass
class QueryResult:
    question: str
    route: list[str] = field(default_factory=list)
    pages: list[dict] = field(default_factory=list)
    sources: list[dict] = field(default_factory=list)
    open_questions: list[str] = field(default_factory=list)
    writeback: dict = field(default_factory=dict)
    bytes: int = 0

    def to_dict(self) -> dict:
        return {
            "question": self.question,
            "route": self.route,
            "pages": self.pages,
            "sources": self.sources,
            "open_questions": self.open_questions,
            "writeback_hint": self.writeback,
            "knowledge_context_bytes": self.bytes,
        }


def query(gateway: Gateway, question: str, *, limit: int = 5,
          verify_sources: bool = False, budget_bytes: int = 12000) -> QueryResult:
    gateway.require()
    result = QueryResult(question=question, route=["index"])
    hits = gateway.search(question, limit=limit)
    if not hits:
        result.route.append("empty")
        return result
    result.route.append("wiki")

    used = 0
    for hit in hits:
        note = gateway.vault.read_note(hit["path"])
        section_name, content = _select(note, question)
        encoded = len(content.encode("utf-8"))
        if used + encoded > budget_bytes:
            # 예산을 넘으면 본문 대신 요약만 준다. Vault 전체를 넣지 않는다 (§38).
            content, section_name = note.summary, "summary"
            encoded = len(content.encode("utf-8"))
            if used + encoded > budget_bytes:
                break
        used += encoded
        result.pages.append({
            "note_id": hit["note_id"], "title": hit["title"],
            "type": hit["type"], "score": hit["score"],
            "version": hit["version"], "content_hash": hit["content_hash"],
            "section": section_name, "content": content,
            "sources": note.sources,
            "bytes": encoded,
        })
        if note.type == "question":
            result.open_questions.append(hit["note_id"])

    result.bytes = used
    cited = sorted({ref for page in result.pages for ref in page["sources"]})
    if verify_sources and cited:
        result.route.append("source")
        result.sources = _expand_sources(gateway, cited)
    else:
        result.sources = [{"ref": ref, "expanded": False} for ref in cited]

    result.writeback = writeback_hint(gateway, question, result)
    return result


def _select(note: schema.Note, question: str) -> tuple[str, str]:
    """page 전체가 아니라 **관련된 절**을 고른다 (§38 selective section)."""
    body_bytes = len(note.body.encode("utf-8"))
    if body_bytes <= SECTION_CUTOFF:
        return "full", note.body.strip()
    best, best_score = "", -1.0
    for heading in note.headings():
        if not heading.startswith("## "):
            continue
        text = note.section(heading)
        if not text:
            continue
        score = search.overlap(question, text)
        if heading in PREFERRED_SECTIONS:
            score += 0.05
        if score > best_score:
            best, best_score = heading, score
    if not best:
        return "full", note.body.strip()[:SECTION_CUTOFF]
    return best, note.section(best)


def _expand_sources(gateway: Gateway, refs: list[str]) -> list[dict]:
    out = []
    with gateway.ledger.connect() as conn:
        for ref in refs:
            prefix, _, value = ref.partition(":")
            record: dict = {"ref": ref, "expanded": False}
            if prefix == "source":
                row = conn.execute(
                    "SELECT * FROM knowledge_sources WHERE source_id=? AND classification<>'customer-managed-raw'",
                    (value,)).fetchone()
                if row:
                    record.update({
                        "expanded": True, "path": row["path"],
                        "source_type": row["source_type"],
                        "content_hash": row["content_hash"],
                        "ingested_at": row["ingested_at"],
                    })
            elif prefix == "evidence":
                try:
                    row = conn.execute(
                        "SELECT evidence_id,provider,producer,status,git_commit,"
                        "artifact_hash FROM company_evidence_provenance "
                        "WHERE evidence_id=?", (value,)).fetchone()
                except Exception:  # noqa: BLE001 — 표가 없을 수도 있다
                    row = None
                if row:
                    record.update({"expanded": True, **dict(row)})
            elif prefix == "repo":
                path = gateway.root / value
                record.update({"expanded": path.exists(), "path": str(path)})
            out.append(record)
    return out


def writeback_hint(gateway: Gateway, question: str,
                   result: QueryResult) -> dict:
    """이 질문의 답이 **재사용 가치**가 있는가 (§31, §32).

    모든 질문과 답을 저장하지 않는다. 기계가 판단할 수 있는 축만 본다:

        - 여러 page 를 엮었는가          (새 연결이 생겼다는 신호)
        - 그 조합을 이미 다루는 synthesis 가 있는가
        - 답의 근거가 canonical 인가

    "새 decision 인가" 나 "중요한가" 는 기계가 정할 수 없다. 그래서 여기서
    하는 것은 **후보 제안**이고, 저장 여부는 호출자가 정한다.
    """
    note_ids = [page["note_id"] for page in result.pages]
    if len(note_ids) < 2:
        return {"suggest": False,
                "reason": "page 한 장으로 답한다 — 새 synthesis 가 아니다"}
    with gateway.ledger.connect() as conn:
        existing = gateway.ledger.notes(conn, type="synthesis")
        existing += gateway.ledger.notes(conn, type="comparison")
        covered = []
        for row in existing:
            links = set(gateway.ledger.links(conn, row["note_id"]))
            if len(links & set(note_ids)) >= 2:
                covered.append(row["note_id"])
    if covered:
        return {"suggest": False, "covered_by": covered,
                "reason": "이 조합을 이미 다루는 synthesis 가 있다"}
    return {
        "suggest": True,
        "reason": f"{len(note_ids)} 장을 엮은 새 연결이고 이를 다루는 "
                  "synthesis 가 없다",
        "proposed_type": "synthesis",
        "proposed_links": note_ids,
        "proposed_sources": sorted({ref for page in result.pages
                                    for ref in page["sources"]}),
    }
