"""Ingest — Raw Source 하나가 들어오면 Wiki 를 **증분 갱신**한다.

## 실패하는 구조

    source1-summary.md
    source2-summary.md
    source3-summary.md

요약만 쌓이면 LLM Wiki 의 목적을 달성하지 못한다 (§29). 그래서 ingest 는
source summary 를 만드는 데서 멈추지 않고, **정보가 실제로 달라지는 기존
page** 를 함께 갱신 대상으로 올린다.

## 관련 있다고 다 고치지 않는다 (§28 후단)

page 를 고치는 조건은 둘 다 만족해야 한다.

    1. 주제 관련성이 임계값을 넘는다        (search.rank)
    2. 이 source 가 **그 page 에 없는 주장**을 가져온다
                                            (claim overlap < 재언급 임계값)

2 번이 없으면 "관련 있다" 는 이유만으로 열 장이 매번 갱신되고, revision
lineage 가 의미를 잃는다.

## 왜 LLM 추출을 쓰지 않는가

Gateway 는 결정론적 쪽이다. 추출을 provider 에게 맡기면 같은 source 를 두 번
ingest 했을 때 결과가 달라진다. 그래서 여기서는 df 가중 문장 선택이라는
**되풀이 가능한** 추출만 한다.

provider 의 판단이 필요한 더 깊은 synthesis 는 없어지는 것이 아니다 —
`submit_candidate` 로 들어온다. 결정론적 ingest 가 바닥을 깔고, provider 가
그 위에 쌓는다.
"""

from __future__ import annotations

import json
import shutil
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

from . import ledger as ledger_mod
from . import schema, search
from .errors import (
    CandidateRejected,
    DuplicateSource,
    ExternalEdit,
    KnowledgeUnavailable,
    SecretDetected,
    WriteConflict,
)
from .gateway import Gateway
from .vault import sha256_file

#: 본문을 읽어 지식으로 쓰는 확장자. 나머지는 asset 으로 **기록만** 한다.
TEXT_SUFFIXES = frozenset({
    ".md", ".markdown", ".txt", ".rst", ".json", ".jsonl", ".yaml", ".yml",
    ".csv", ".tsv", ".py", ".sql", ".sh", ".toml", ".ini", ".cfg", ".log",
})

SOURCE_TYPES = {
    ".md": "markdown", ".markdown": "markdown", ".txt": "text",
    ".rst": "text", ".json": "data", ".jsonl": "data", ".yaml": "data",
    ".yml": "data", ".csv": "data", ".tsv": "data", ".py": "code",
    ".sql": "code", ".sh": "code", ".toml": "config", ".ini": "config",
    ".cfg": "config", ".log": "log", ".pdf": "document", ".png": "image",
    ".jpg": "image", ".jpeg": "image", ".gif": "image", ".svg": "image",
}

#: 관련 page 로 볼 최소 점수.
RELATED_THRESHOLD = 0.14

#: 이 page 가 이미 그 말을 하고 있는가. 넘으면 갱신하지 않는다.
ALREADY_COVERED = 0.55

#: 한 source 에서 뽑는 주장 수 상한. 넘게 뽑으면 요약이 아니라 사본이 된다.
CLAIM_LIMIT = 6

MAX_TEXT_BYTES = 4 * 1024 * 1024


@dataclass
class IngestResult:
    source_id: str = ""
    source_path: str = ""
    content_hash: str = ""
    source_type: str = ""
    summary_note: str = ""
    created: list[str] = field(default_factory=list)
    updated: list[str] = field(default_factory=list)
    candidates: list[dict] = field(default_factory=list)
    conflicts: list[dict] = field(default_factory=list)
    skipped: list[dict] = field(default_factory=list)
    claims: list[str] = field(default_factory=list)

    def to_dict(self) -> dict:
        return {
            "source_id": self.source_id,
            "source_path": self.source_path,
            "content_hash": self.content_hash,
            "source_type": self.source_type,
            "summary_note": self.summary_note,
            "pages_created": self.created,
            "pages_updated": self.updated,
            "candidates": self.candidates,
            "conflicts": self.conflicts,
            "skipped": self.skipped,
            "extracted_claims": self.claims,
        }


# ------------------------------------------------------------------ 추출

def extract_claims(text: str, *, limit: int = CLAIM_LIMIT) -> list[str]:
    """df 가중 문장 선택. 되풀이하면 같은 결과가 나온다."""
    lines: list[str] = []
    for raw in text.splitlines():
        line = raw.strip()
        if not line or line.startswith(("```", "|", "---", "<!--")):
            continue
        # heading 은 주장이 아니다 — 문서 제목이 "추출된 주장" 으로 올라가면
        # page 에 정보 없는 줄이 쌓인다. 실측으로 첫 ingest 에서 바로 나왔다.
        if line.startswith("#"):
            continue
        line = line.lstrip("-*>0123456789. ").strip()
        if len(line) < 20:
            continue
        lines.append(line)
    if not lines:
        return []
    tokenized = [search.tokenize(line) for line in lines]
    scorer = search.Scorer(tokenized)
    scored = []
    for line, tokens in zip(lines, tokenized):
        if not tokens:
            continue
        weight = sum(scorer.weight(t) for t in set(tokens)) / (len(set(tokens)) ** 0.5)
        scored.append((weight, line))
    scored.sort(key=lambda pair: -pair[0])
    seen: list[str] = []
    for _, line in scored:
        if any(search.overlap(line, kept) > 0.6 for kept in seen):
            continue
        seen.append(line)
        if len(seen) >= limit:
            break
    return seen


def extract_title(text: str, fallback: str) -> str:
    for line in text.splitlines():
        if line.startswith("# "):
            return line[2:].strip()
    for line in text.splitlines():
        stripped = line.strip()
        if stripped and not stripped.startswith(("---", "#", "|")):
            return stripped[:120]
    return fallback


def slugify(value: str) -> str:
    out = []
    for char in value.lower():
        if char.isalnum() and char.isascii():
            out.append(char)
        elif out and out[-1] != "-":
            out.append("-")
    return "".join(out).strip("-")[:60] or "source"


# ------------------------------------------------------------------ ingest

def ingest(gateway: Gateway, path: Path | str, *, writer: str, provider: str,
           origin: str | None = None, task_id: int | None = None,
           classification: str = "internal",
           auto_promote: bool = True) -> IngestResult:
    gateway.require()
    source = Path(path).expanduser()
    if not source.is_file():
        raise KnowledgeUnavailable(f"source 파일이 없다: {source}")

    suffix = source.suffix.lower()
    digest = sha256_file(source)
    result = IngestResult(content_hash=digest,
                          source_type=SOURCE_TYPES.get(suffix, "binary"))

    with gateway.ledger.connect() as conn:
        existing = gateway.ledger.source(conn, digest)
        if existing:
            raise DuplicateSource(
                f"같은 내용이 이미 ingest 됐다: {existing['source_id']} "
                f"({existing['path']})")

    is_text = suffix in TEXT_SUFFIXES and source.stat().st_size <= MAX_TEXT_BYTES
    text = ""
    if is_text:
        text = source.read_text(encoding="utf-8", errors="replace")
        secrets = schema.scan_secrets(text)
        if secrets:
            raise SecretDetected(
                f"source 에 자격증명으로 보이는 내용이 있다: {', '.join(secrets)} — "
                "Vault 에 넣지 않는다 (§67). 원본에서 제거한 뒤 다시 ingest 하라")

    source_id = ledger_mod.new_id("ksrc")
    stem = slugify(source.stem)
    destination = ("raw/sources" if is_text else "raw/assets")
    relative = f"{destination}/{source_id}__{stem}{suffix}"
    target = gateway.vault.resolve(relative)
    target.parent.mkdir(parents=True, exist_ok=True)
    shutil.copy2(source, target)
    # Ingest 후 Source 는 immutable 이다. 쓰기 권한을 떨어뜨려 실수로 고치는
    # 것을 막는다 — LLM 이 "더 보기 좋게" 고치는 것이 §19 가 금지하는 것이다.
    try:
        target.chmod(0o444)
    except OSError:
        pass
    result.source_id = source_id
    result.source_path = relative

    with gateway.ledger.connect() as conn:
        conn.execute("BEGIN IMMEDIATE")
        conn.execute("INSERT INTO knowledge_sources VALUES(?,?,?,?,?,?,?,?,?,?,?)",
                     (source_id, source.name, relative, result.source_type,
                      digest, target.stat().st_size, origin, classification,
                      gateway.company_session_id, task_id, ledger_mod.now()))
        conn.commit()
    _append_manifest(gateway, {
        "source_id": source_id, "original_name": source.name,
        "path": relative, "source_type": result.source_type,
        "content_hash": digest, "size_bytes": target.stat().st_size,
        "origin": origin, "task_id": task_id,
        "classification": classification, "ingested_at": ledger_mod.now(),
    })

    if source.parent.resolve() == gateway.vault.layout.inbox.resolve():
        try:
            source.unlink()
        except OSError:
            pass

    claims = extract_claims(text) if is_text else []
    result.claims = claims
    title = extract_title(text, source.stem) if is_text else source.name

    summary_id = f"src-{stem}"[:60].strip("-")
    summary_content = _summary_page(summary_id, title, source_id, relative,
                                    result.source_type, claims, origin)
    submitted = gateway.submit_candidate(
        summary_content, writer=writer, provider=provider, kind="source-summary",
        reason=f"ingest {source.name}", base_version=0, base_hash="",
        task_id=task_id)
    result.summary_note = summary_id
    result.candidates.append(submitted)

    related = _related_pages(gateway, text or title, claims)
    for note_id, score, note, version, content_hash in related:
        new_claims = [c for c in claims
                      if max((search.overlap(c, existing)
                              for existing in note.claims()), default=0.0)
                      < ALREADY_COVERED]
        if not new_claims:
            result.skipped.append({"note_id": note_id, "score": score,
                                   "reason": "이 source 가 새 주장을 가져오지 않는다"})
            continue
        updated = _apply_source_to_note(note, source_id, summary_id, new_claims)
        candidate = gateway.submit_candidate(
            schema.render(updated), writer=writer, provider=provider,
            kind="update",
            reason=f"ingest {source.name} → {note_id} ({len(new_claims)} 주장)",
            base_version=version, base_hash=content_hash, task_id=task_id)
        result.candidates.append(candidate)

    for candidate in result.candidates:
        report = gateway.validate_candidate(candidate["candidate_id"])
        if report["conflict"]["contradictions"]:
            result.conflicts.append({
                "candidate_id": candidate["candidate_id"],
                "note_id": candidate["note_id"],
                "kind": "KNOWLEDGE_CONFLICT",
                "contradictions": report["conflict"]["contradictions"],
            })
        if not auto_promote:
            continue
        # 승격 판정을 여기서 다시 하지 않는다. `promote` 가 유일한 판정자이고,
        # source-summary 의 모순을 막지 않는 규칙도 거기 한 곳에만 있다.
        # 여기서 `report["ok"]` 로 미리 거르면 같은 정책이 두 곳에 생긴다.
        try:
            committed = gateway.promote(candidate["candidate_id"])
        except (CandidateRejected, WriteConflict, ExternalEdit) as exc:
            result.skipped.append({"note_id": candidate["note_id"],
                                   "code": exc.code, "reason": str(exc)})
            continue
        target_list = (result.created if committed["previous_version"] == 0
                       else result.updated)
        target_list.append(candidate["note_id"])

    gateway.log("ingest", f"{source.name} | {source_id} | "
                          f"+{len(result.created)} ~{len(result.updated)} "
                          f"conflicts={len(result.conflicts)}")
    return result


def _append_manifest(gateway: Gateway, record: dict[str, Any]) -> None:
    """Source manifest 는 append-only JSONL 이다.

    ledger 표가 원본이지만, Vault 만 복사해 가도 provenance 를 잃지 않게
    사람이 읽는 사본을 함께 남긴다 (§20).
    """
    gateway.vault.layout.manifests.mkdir(parents=True, exist_ok=True)
    gateway.vault.append("_system/manifests/sources.jsonl",
                         json.dumps(record, ensure_ascii=False,
                                    sort_keys=True) + "\n")


def _summary_page(note_id: str, title: str, source_id: str, relative: str,
                  source_type: str, claims: list[str],
                  origin: str | None) -> str:
    note = schema.Note({
        "id": note_id,
        "type": "source-summary",
        "status": "candidate",
        "created": schema.today(),
        "updated": schema.today(),
        "sources": [f"source:{source_id}"],
        "tags": ["ai-company", "source"],
    }, "")
    lines = [f"# {title}", "",
             f"`{source_type}` source. 원본은 Vault 안 `{relative}` 에 immutable 로 있다.",
             ""]
    if origin:
        lines += [f"출처: {origin}", ""]
    lines += ["## Current Synthesis", ""]
    if claims:
        lines += [f"- {claim}" for claim in claims]
    else:
        lines.append("- 본문을 텍스트로 읽지 않는 source 다 (asset). "
                     "provenance 만 기록한다.")
    lines += ["", "## Sources", "",
              f"- `source:{source_id}` — `{relative}`", ""]
    note.body = "\n".join(lines)
    return schema.render(note)


def _related_pages(gateway: Gateway, text: str, claims: list[str]):
    query = "\n".join([text[:4000], *claims])
    hits = gateway.search(query, limit=6)
    out = []
    for hit in hits:
        if hit["score"] < RELATED_THRESHOLD or hit["status"] != "canonical":
            continue
        if hit["type"] == "source-summary":
            continue
        note = gateway.vault.read_note(hit["path"])
        out.append((hit["note_id"], hit["score"], note, hit["version"],
                    hit["content_hash"]))
    return out


def _apply_source_to_note(note: schema.Note, source_id: str, summary_id: str,
                          new_claims: list[str]) -> schema.Note:
    """기존 page 에 **정보를 더한다.** 기존 내용을 지우지 않는다 (§18)."""
    sources = [str(x) for x in note.meta.get("sources", [])]
    reference = f"source:{source_id}"
    if reference not in sources:
        note.meta["sources"] = sources + [reference]
    related = [str(x) for x in note.meta.get("related", [])]
    if summary_id not in related:
        note.meta["related"] = related + [summary_id]

    body = note.body.rstrip()
    addition = ["", f"### From [[{summary_id}]]", ""]
    addition += [f"- {claim} (`{reference}`)" for claim in new_claims]
    if "## Sources" in body:
        head, _, tail = body.partition("## Sources")
        source_lines = [line for line in tail.splitlines()]
        source_lines.append(f"- `{reference}` — [[{summary_id}]]")
        body = head + "\n".join(["## Sources", *source_lines[1:]])
        body = body.rstrip()
        note.body = _insert_before_sources(body, addition)
    else:
        note.body = (body + "\n".join(addition)
                     + f"\n\n## Sources\n\n- `{reference}` — [[{summary_id}]]\n")
    return note


def _insert_before_sources(body: str, addition: list[str]) -> str:
    marker = "\n## Sources"
    position = body.find(marker)
    if position < 0:
        return body + "\n".join(addition) + "\n"
    return (body[:position].rstrip() + "\n" + "\n".join(addition) + "\n"
            + body[position:])
