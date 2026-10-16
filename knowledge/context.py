"""Context Planner 통합 — **fail-soft 한 방향 bridge**.

## 왜 여기 있고 planner 안에 없는가

`context_efficiency/planner.py` 는 canonical Company Session 만 읽는다. 그것이
그 모듈의 계약이다. Knowledge 조회 코드를 그 안에 넣으면 planner 가 Vault
가용성에 의존하게 되고, Vault 가 없는 환경에서 **기존 context 계획 자체가
실패**한다 (§54 위반).

그래서 planner 는 optional provider 를 **호출만** 하고, 실패 처리는 전부
이 파일이 한다. planner 쪽 변경은 세 줄이다.

## Vault 전체를 넣지 않는다 (§37, §38)

확장 순서는 기존 것과 같다.

    index          → ledger projection. 본문을 읽지 않는다
    summary        → 후보 page 의 한 줄 요약
    selective page → 상위 page 의 관련 절만
    raw source     → 필요할 때만, expansion 으로

tier 배치:

    HOT   현재 작업에 직접 필요한 canonical knowledge (상위 page 의 절)
    WARM  관련 architecture / decision 의 요약, knowledge index
    COLD  필요 시 펼칠 background / raw source 포인터

Knowledge kind 는 `CRITICAL_KINDS` 에 **넣지 않는다.** 넣으면 COLD 로 내릴 수
없게 되어(`ContextItem.__post_init__`) Knowledge 가 context 예산에서 특권을
갖는다. 파생 지식이 canonical 요구사항보다 강하면 안 된다.
"""

from __future__ import annotations

import hashlib
from dataclasses import dataclass
from pathlib import Path
from typing import Any, Callable, Iterable

from .gateway import Gateway

#: HOT 으로 올리는 page 수 상한. 나머지는 요약(WARM)과 포인터(COLD)다.
HOT_PAGES = 2
WARM_PAGES = 4

#: Knowledge 가 쓸 수 있는 context byte 예산. 기존 context 를 밀어내지 않도록
#: 작게 둔다 — Knowledge 때문에 기존 context reduction 이 무력화되면 §38 위반이다.
DEFAULT_BUDGET = 6000

KNOWLEDGE_KINDS = ("knowledge_index", "knowledge_page", "knowledge_summary",
                   "knowledge_source", "knowledge_experience")

#: Working Set 에 넣는 Experience 상한. Brain 전체가 아니라 몇 장이다.
EXPERIENCE_LIMIT = 3

EXPANSIONS = ("knowledge", "knowledge_section", "raw_source")


@dataclass(frozen=True)
class KnowledgeContext:
    """planner 에 넘기는 값. planner 는 이것의 타입을 알 필요가 없다."""

    items: tuple[dict[str, Any], ...] = ()
    available: bool = False
    reason: str = ""
    scanned: int = 0
    selected: int = 0
    bytes: int = 0

    def telemetry(self) -> dict[str, int | str]:
        return {
            "knowledge_available": int(self.available),
            "knowledge_pages_scanned": self.scanned,
            "knowledge_pages_selected": self.selected,
            "knowledge_context_bytes": self.bytes,
        }


def plan_knowledge(gateway: Gateway, query: str, *,
                   budget_bytes: int = DEFAULT_BUDGET,
                   limit: int = HOT_PAGES + WARM_PAGES) -> KnowledgeContext:
    """질의에 대한 knowledge context. **어떤 예외도 밖으로 내보내지 않는다.**

    광범위한 `except` 는 게으름이 아니라 계약이다. 이 함수가 예외를 내보내면
    Knowledge 장애가 Company 장애가 된다 (§5, §54). 여기서 잡을 수 없는 것이
    있다면 그것은 이 bridge 의 버그이고, 그 대가가 task 실패여서는 안 된다.
    """
    try:
        return _plan(gateway, query, budget_bytes=budget_bytes, limit=limit)
    except BaseException as exc:  # noqa: BLE001 — 위 docstring 이 이유다
        if isinstance(exc, (KeyboardInterrupt, SystemExit)):
            raise
        return KnowledgeContext(available=False,
                                reason=f"{type(exc).__name__}: {exc}"[:200])


def _plan(gateway: Gateway, query: str, *, budget_bytes: int,
          limit: int, exclude_types: tuple[str, ...] = ()) -> KnowledgeContext:
    status = gateway.status()
    if not status.get("available"):
        return KnowledgeContext(available=False,
                                reason=str(status.get("reason", "UNAVAILABLE")))
    hits = [hit for hit in gateway.search(query, limit=limit + len(exclude_types) * 4)
            if hit["type"] not in exclude_types][:limit]
    scanned = int(status.get("notes", 0))
    if not hits:
        return KnowledgeContext(available=True, reason="NO_MATCH",
                                scanned=scanned)

    budget = _Budget(budget_bytes)
    items: list[dict[str, Any]] = []

    # index 는 가장 값싸고 가장 쓸모 있는 항목이다. 그래도 예산 밖에 두지
    # 않는다 — 한 항목만 예외로 두면 "예산" 이라는 말이 뜻을 잃는다. 대신
    # 예산에 맞게 **깎아서** 넣는다.
    index_value = _trim_index(hits, budget.share(0.4))
    if index_value and budget.fits(index_value):
        items.append({"kind": "knowledge_index", "tier": "WARM",
                      "value": budget.take(index_value)})

    from . import query as query_mod

    selected = 0
    for position, hit in enumerate(hits):
        try:
            note = gateway.vault.read_note(hit["path"])
        except OSError:
            continue
        if position < HOT_PAGES:
            section, content = query_mod._select(note, query)  # noqa: SLF001
            tier, kind = "HOT", "knowledge_page"
        else:
            section, content = "summary", note.summary
            tier, kind = "WARM", "knowledge_summary"
        value = {
            "note_id": hit["note_id"], "title": hit["title"],
            "type": hit["type"], "section": section, "content": content,
            "version": hit["version"], "content_hash": hit["content_hash"],
            "sources": note.sources,
        }
        if not budget.fits(value):
            # 예산을 넘으면 본문을 넣지 않고 **펼칠 수 있는 포인터**만 남긴다.
            pointer = {"note_id": hit["note_id"], "path": hit["path"],
                       "expansion": "knowledge", "reason": "context budget"}
            if budget.fits(pointer):
                items.append({"kind": "knowledge_source", "tier": "COLD",
                              "value": budget.take(pointer)})
            continue
        selected += 1
        items.append({"kind": kind, "tier": tier, "value": budget.take(value)})
        for ref in note.sources:
            pointer = {"ref": ref, "note_id": hit["note_id"],
                       "expansion": "raw_source"}
            if budget.fits(pointer):
                items.append({"kind": "knowledge_source", "tier": "COLD",
                              "value": budget.take(pointer)})
    return KnowledgeContext(tuple(items), True, "", scanned, selected,
                            budget.used)


class _Budget:
    """넣기 전에 물어보는 예산. **넣은 뒤에 재지 않는다.**

    사후에 재면 이미 넘긴 항목을 되돌려야 하고, 그 되돌리기를 잊는 순간
    예산은 그냥 보고용 숫자가 된다.
    """

    def __init__(self, limit: int) -> None:
        self.limit = max(int(limit), 0)
        self.used = 0

    def share(self, fraction: float) -> int:
        return int(self.limit * fraction)

    def fits(self, value: Any) -> bool:
        return self.used + _size(value) <= self.limit

    def take(self, value: Any) -> Any:
        self.used += _size(value)
        return value


def _trim_index(hits: list[dict], cap: int) -> list[dict]:
    """index 항목을 예산에 맞게 깎는다. 요약부터 버리고 그다음 항목 수를 줄인다."""
    full = [{"note_id": hit["note_id"], "type": hit["type"],
             "summary": hit["summary"], "score": hit["score"]} for hit in hits]
    if _size(full) <= cap:
        return full
    lean = [{"note_id": entry["note_id"], "type": entry["type"]}
            for entry in full]
    while lean and _size(lean) > cap:
        lean.pop()
    return lean


def _size(value: Any) -> int:
    import json
    return len(json.dumps(value, ensure_ascii=False, default=str).encode("utf-8"))


def context_items(repository: Path | str, query: str, *,
                  vault: Path | str | None = None,
                  db_path: Path | str | None = None,
                  company_session_id: str | None = None,
                  budget_bytes: int = DEFAULT_BUDGET) -> KnowledgeContext:
    """planner 가 부르는 단일 진입점. Gateway 생성 실패도 여기서 삼킨다."""
    try:
        gateway = Gateway(repository, vault=vault, db_path=db_path,
                          company_session_id=company_session_id)
    except BaseException as exc:  # noqa: BLE001
        if isinstance(exc, (KeyboardInterrupt, SystemExit)):
            raise
        return KnowledgeContext(available=False,
                                reason=f"{type(exc).__name__}: {exc}"[:200])
    return plan_knowledge(gateway, query, budget_bytes=budget_bytes)


def expansion_loader(repository: Path | str, *,
                     vault: Path | str | None = None,
                     db_path: Path | str | None = None) -> Callable[[str], Any]:
    """`ContextPlanner.expand(kind='knowledge', loader=...)` 용 loader.

    planner 의 expansion 계약(`canonical_version` 과 `git_head` 가 그대로여야
    한다)은 그대로 적용된다 — Knowledge 라고 해서 stale context 에 덧붙이는
    예외를 만들지 않는다.
    """
    gateway = Gateway(repository, vault=vault, db_path=db_path)

    def load(target: str) -> Any:
        note_id, _, section = target.partition("#")
        return gateway.read(note_id, section=section or None)

    return load


def merge_into(items: Iterable[Any], knowledge: KnowledgeContext,
               factory: Callable[..., Any]) -> list[Any]:
    """기존 ContextItem 목록에 knowledge item 을 덧붙인다.

    `factory` 로 ContextItem 을 만든다 — 이 모듈이 `context_efficiency` 를
    import 하면 순환이 생기고, 더 나쁘게는 Knowledge 가 Context 계층의 필수
    의존성이 된다.
    """
    out = list(items)
    for index, entry in enumerate(knowledge.items):
        out.append(factory(f"knowledge:{entry['kind']}:{index}", entry["kind"],
                           entry["value"], entry["tier"]))
    return out


# ====================================================== Working Set Compiler

@dataclass(frozen=True)
class WorkingSet(KnowledgeContext):
    """`KnowledgeContext` + Experience 와 재사용 기록. planner 에는 같은 모양이다."""

    experiences_considered: int = 0
    experiences_selected: int = 0
    reuse_recorded: int = 0

    def telemetry(self) -> dict[str, int | str]:
        out = dict(super().telemetry())
        out.update(knowledge_experiences_considered=self.experiences_considered,
                   knowledge_experiences_selected=self.experiences_selected,
                   knowledge_reuse_recorded=self.reuse_recorded)
        return out


def compile_working_set(gateway: Gateway, query: str, *,
                        budget_bytes: int = DEFAULT_BUDGET,
                        consumer: str = "unknown", task_id: int | None = None,
                        record_reuse: bool = True, role: str = "",
                        stack_profile: str = "") -> WorkingSet:
    """Task 하나에 필요한 **최소한의** 지식. 어떤 예외도 밖으로 내보내지 않는다.

    우선순위는 lifecycle 이다 — canonical 이 먼저, 그다음 결정론적 검증을
    통과한 후보(VALIDATED). 검증되지 않은 후보·superseded note 는 넣지 않는다.
    후보는 WARM 에만 두고 `lifecycle: validated-candidate` 로 표시한다 — 현재
    진실처럼 보이면 안 된다.
    """
    try:
        return _compile(gateway, query, budget_bytes=budget_bytes,
                        consumer=consumer, task_id=task_id,
                        record_reuse=record_reuse, role=role,
                        stack_profile=stack_profile)
    except BaseException as exc:  # noqa: BLE001 — plan_knowledge 와 같은 계약
        if isinstance(exc, (KeyboardInterrupt, SystemExit)):
            raise
        return WorkingSet(available=False,
                          reason=f"{type(exc).__name__}: {exc}"[:200])


def _compile(gateway: Gateway, query: str, *, budget_bytes: int, consumer: str,
             task_id: int | None, record_reuse: bool, role: str,
             stack_profile: str) -> WorkingSet:
    general = _plan(gateway, query, budget_bytes=int(budget_bytes * 0.6),
                    limit=HOT_PAGES + WARM_PAGES, exclude_types=("experience",))
    if not general.available:
        return WorkingSet(available=False, reason=general.reason)
    ranked, considered = retrieve_experiences(
        gateway, query, role=role, stack_profile=stack_profile)
    budget = _Budget(budget_bytes - general.bytes)
    items = list(general.items)
    selected = []
    for entry in ranked:
        # 사람이 승인했거나 실제 일로 확립된 것만 HOT. 자동 승격 직후(provisional)와
        # 후보는 WARM — 아직 결과로 검증되지 않았다.
        tier = "HOT" if entry.get("trust") in ("approved", "established") else "WARM"
        if not budget.fits(entry):
            continue
        items.append({"kind": "knowledge_experience", "tier": tier,
                      "value": budget.take(entry)})
        selected.append(entry)

    recorded = 0
    if record_reuse:
        page_ids = [item["value"]["note_id"] for item in general.items
                    if item["kind"] in ("knowledge_page", "knowledge_summary")]
        rows = [("RETRIEVED", e.get("note_id"), e.get("candidate_id"))
                for e in ranked]
        rows += [("INCLUDED", note_id, None) for note_id in page_ids]
        recorded = record_reuse_events(gateway, rows, consumer=consumer,
                                       task_id=task_id, query=query)
        for entry in selected:
            recorded += record_reuse_events(
                gateway, [("INCLUDED", entry["note_id"], entry["candidate_id"])],
                consumer=consumer, task_id=task_id, query=query,
                detail={"revision_hash": entry["revision_hash"],
                        "revision_version": entry["revision_version"],
                        "selection": "relevant experience working set"})
    reason = general.reason if not selected else ""
    return WorkingSet(tuple(items), True, reason, general.scanned,
                      general.selected + len(selected),
                      general.bytes + budget.used,
                      experiences_considered=considered,
                      experiences_selected=len(selected),
                      reuse_recorded=recorded)


def retrieve_experiences(gateway: Gateway, query: str, *,
                         limit: int = EXPERIENCE_LIMIT, role: str = "",
                         stack_profile: str = "") -> tuple[list[dict], int]:
    """구조가 비슷한 일을 전에 풀었는가.

    낱말이 겹친다는 이유만으로 고르지 않는다. **문제·적용 조건·관측 사실**
    축으로 순위를 매기고, 질의가 `Does Not Apply When` 쪽에 더 잘 맞으면
    뺀다 — 그 교훈이 스스로 "여기엔 해당하지 않는다" 고 말한 경우다.
    """
    from . import search
    from .autonomy import trust_map
    from .schema import parse

    #: 자동 승격된 지식의 신뢰 단계. 표에 없는 canonical 은 사람이 승인한 것이다.
    #: `contested` (나중 일이 반박함) 는 넣지 않는다.
    trust = trust_map(gateway)
    pool: dict[str, dict] = {}
    with gateway.ledger.connect() as conn:
        for row in gateway.ledger.notes(conn, status="canonical", type="experience"):
            level = trust.get(row["note_id"], "approved")
            if level == "contested":
                continue
            try:
                note = gateway.vault.read_note(row["path"])
            except OSError:
                continue
            pool[f"wiki:{row['note_id']}"] = {"note": note, "lifecycle": "canonical",
                                              "trust": level,
                                              "note_id": row["note_id"],
                                              "candidate_id": None,
                                              "revision_hash": row["content_hash"],
                                              "revision_version": int(row["version"])}
        for row in gateway.ledger.candidates(conn, status="VALIDATED"):
            if row["type"] != "experience" or f"wiki:{row['note_id']}" in pool:
                continue
            pool[f"candidate:{row['candidate_id']}"] = {
                "note": parse(row["content"]), "lifecycle": "validated-candidate",
                "trust": "unreviewed", "note_id": row["note_id"],
                "candidate_id": row["candidate_id"],
                "revision_hash": hashlib.sha256(
                    row["content"].encode()).hexdigest(),
                "revision_version": int(row["base_version"]) + 1}
    if not pool:
        return [], 0
    def applicable(note) -> bool:
        tags = set(note.meta.get("tags") or [])
        roles = {tag.removeprefix("role:") for tag in tags if tag.startswith("role:")}
        stacks = {tag.removeprefix("stack:") for tag in tags if tag.startswith("stack:")}
        # Scoped lessons must not leak into an unknown or different role/stack.
        return (not roles or role in roles) and (not stacks or stack_profile in stacks)

    pool = {key: entry for key, entry in pool.items() if applicable(entry["note"])}
    if not pool:
        return [], 0
    fit = {key: " ".join((
        str(e["note"].meta.get("experience_type", "")).replace("_", " "),
        e["note"].title, e["note"].section("## Problem"),
        e["note"].section("## Applies When"),
        e["note"].section("## Observed Facts"))) for key, e in pool.items()}
    against = {key: e["note"].section("## Does Not Apply When")
               for key, e in pool.items()}
    positive = dict(search.rank(query, fit, limit=len(fit)))
    negative = dict(search.rank(query, against, limit=len(against), min_score=0.0))
    chosen = [key for key in positive if positive[key] > negative.get(key, 0.0)]
    rank_of = {"approved": 0, "established": 0, "provisional": 1, "unreviewed": 2}
    chosen.sort(key=lambda key: (rank_of.get(pool[key]["trust"], 3),
                                 -positive[key], key))
    out = []
    for key in chosen[:limit]:
        entry, note = pool[key], pool[key]["note"]
        out.append({
            "note_id": entry["note_id"], "candidate_id": entry["candidate_id"],
            "lifecycle": entry["lifecycle"], "trust": entry["trust"],
            "revision_hash": entry["revision_hash"],
            "revision_version": entry["revision_version"],
            "experience_type": note.meta.get("experience_type", ""),
            "role": next((tag.removeprefix("role:") for tag in
                          note.meta.get("tags", []) if tag.startswith("role:")), ""),
            "stack_profile": next((tag.removeprefix("stack:") for tag in
                                   note.meta.get("tags", []) if tag.startswith("stack:")), ""),
            "title": note.title, "lesson": note.section("## Lesson"),
            "applies_when": note.section("## Applies When"),
            "does_not_apply_when": note.section("## Does Not Apply When"),
            "sources": note.sources, "score": positive[key],
        })
    return out, len(pool)


def record_reuse_events(gateway: Gateway, rows: Iterable[tuple], *,
                        consumer: str, task_id: int | None, query: str,
                        detail: dict | None = None) -> int:
    """재사용 **사실**만 남긴다 — 그 지식이 옳았다는 뜻이 아니다. 실패해도 0 이다."""
    from . import ledger as ledger_mod

    rows = [row for row in rows if row[1] or row[2]]
    if not rows:
        return 0
    try:
        with gateway.ledger.connect() as conn:
            for stage, note_id, candidate_id in rows:
                if stage not in ("RETRIEVED", "INCLUDED", "REFERENCED",
                                 "CONTRADICTED"):
                    raise ValueError(f"governed outcome stage requires its canonical path: {stage}")
                conn.execute(
                    "INSERT INTO knowledge_reuse VALUES(?,?,?,?,?,?,?,?,?,?)",
                    (ledger_mod.new_id("kru"), note_id, candidate_id, stage,
                     consumer, gateway.company_session_id, task_id,
                     query[:500], ledger_mod.dumps(detail or {}),
                     ledger_mod.now()))
            conn.commit()
    except ValueError:
        raise
    except BaseException as exc:  # noqa: BLE001 — 기록 실패가 context 실패가 되면 안 된다
        if isinstance(exc, (KeyboardInterrupt, SystemExit)):
            raise
        return 0
    return len(rows)


def record_provider_inclusion(gateway: Gateway, bindings: Iterable[dict], *,
                              task_id: int, provider: str, run_id: str,
                              provider_view_sha256: str) -> int:
    """Record only revisions actually delivered by a completed Provider call.

    Failure is fail-soft like all Knowledge telemetry; mandatory Task context
    and the Supervisor result never depend on this derived record.
    """
    from .outcome import _identity

    count = 0
    for binding in bindings:
        note_id, candidate_id = binding.get("note_id"), binding.get("candidate_id")
        if not note_id or not binding.get("revision_hash"):
            continue
        try:
            with gateway.ledger.connect() as conn:
                current = _identity(conn, note_id, candidate_id)
            if (binding.get("revision_hash") != current["revision_hash"] or
                    binding.get("revision_version") != current["revision_version"]):
                continue
            count += record_reuse_events(
                gateway, [("INCLUDED", note_id, candidate_id)],
                consumer=provider, task_id=task_id, query=f"provider run {run_id}",
                detail={**current, "provider_run_id": run_id,
                        "provider_view_sha256": provider_view_sha256})
        except (OSError, ValueError):
            continue
    return count
