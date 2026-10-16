"""Knowledge MCP 서버 — 어느 AI, 어느 세션이든 **같은 브레인을 같은 규칙으로**.

    Claude Code ─┐
    Codex ───────┼── stdio (로컬 · SSH) ── 이 서버 ── Knowledge Gateway ── Vault
    Cursor 등 ───┘

## 권한은 CLI 와 같다 — 더 넓지 않다

    읽기   search · read · working-set · 후보 목록 · 학습 리포트 · 상태
    쓰기   교훈 제안 · note 제안 · 재사용 표시     → **후보까지만**

`promote` `reject` `supersede` `reconcile` 도구는 **없다.** 어떤 AI 도 자기(또는
다른 AI 의) 제안을 canonical 로 만들 수 없다. 승인은 사람이 CLI 로 한다.
교훈 제안은 harvest 와 같은 가치 판정·중복·멱등 경로(`Harvester.submit_lesson`)를
탄다 — 통로가 달라도 기준은 하나다.

## 왜 SDK 없이 쓰는가

이 저장소는 stdlib 만 쓴다 (`test_knowledge_is_stdlib_only`). stdio MCP 는
줄 단위 JSON-RPC 2.0 이고, 필요한 메서드는 다섯 개다(initialize · ping ·
tools/list · tools/call · 알림). SDK 를 들이면 브레인이 외부 패키지 가용성에
묶인다.

## 누가 썼는가

`initialize` 의 `clientInfo.name` 으로 provider 를 정한다 — 이름에 claude/codex 가
있으면 그것, 아니면 `external`. writer 는 `mcp:<client>` 로 남는다. 신원 증명이
아니라 **기록**이다. 권한이 이름에 따라 달라지지 않으므로 이름을 속여 얻는 것이
없다.

## stdout 은 프로토콜 전용이다

로그·경고는 stderr 로만 간다. stdout 에 한 줄이라도 섞이면 클라이언트가
프로토콜 오류로 끊는다.
"""

from __future__ import annotations

import json
import sys
from pathlib import Path
from typing import Any, Callable, TextIO

from . import growth, schema
from .context import compile_working_set, record_reuse_events
from .errors import KnowledgeError
from .gateway import CANDIDATE_KINDS, Gateway
from .harvest import Harvester

SERVER_NAME = "ai-company-brain"
SERVER_VERSION = "1.0.0"
SUPPORTED_PROTOCOLS = ("2025-06-18", "2025-03-26", "2024-11-05")

#: 한 번에 받는 제안 크기 상한. 브레인은 지식이지 파일 저장소가 아니다.
MAX_CONTENT_BYTES = 64 * 1024

#: MCP 로 낼 수 있는 note 후보 종류. lifecycle 을 바꾸는 종류는 뺐다.
PROPOSABLE_KINDS = ("new", "update", "correction", "link", "synthesis")
assert set(PROPOSABLE_KINDS) <= CANDIDATE_KINDS

INSTRUCTIONS = """\
AI Company main brain (Obsidian vault behind a deterministic Knowledge Gateway).
- Before non-trivial work call brain_working_set with the task in one sentence;
  it returns the few relevant canonical notes and typed Experiences.
- Each experience carries a trust label. approved/established: current knowledge.
  provisional: auto-promoted after an independent AI review, not yet proven by
  use - treat as a strong hint. validated-candidate: not reviewed yet - a hint.
  Contested and superseded items are never returned.
- When work teaches a reusable, evidence-backed lesson, call brain_propose_lesson.
  A different AI reviews it; if it passes and nothing conflicts for 24h it is
  promoted automatically. Security-boundary and superseding lessons need a human.
  Generic advice, unsupported claims and inferred mechanisms stated as facts fail.
- brain_mark_reuse records only usage or a reported concern. It cannot establish
  or contest trust. Exact Artifact application and an independent relevant
  outcome are required for trust updates.
- Never put credentials, private reasoning or transcripts into the brain.
"""


def _provider_for(client: str) -> str:
    name = client.lower()
    if "claude" in name:
        return "claude"
    if "codex" in name:
        return "codex"
    return "external"


# ================================================================= 도구 정의

def _schema(properties: dict, required: tuple[str, ...] = ()) -> dict:
    return {"type": "object", "properties": properties,
            "required": list(required), "additionalProperties": False}


_STR = {"type": "string"}
_STRS = {"type": "array", "items": {"type": "string"}}
_INTS = {"type": "array", "items": {"type": "integer"}}

TOOLS: list[dict[str, Any]] = [
    {"name": "brain_status",
     "description": "Brain availability, note and candidate counts, harvest health.",
     "inputSchema": _schema({}),
     "annotations": {"readOnlyHint": True}},
    {"name": "brain_search",
     "description": "Search canonical notes (superseded excluded).",
     "inputSchema": _schema({"query": _STR, "limit": {"type": "integer"},
                             "type": _STR}, ("query",)),
     "annotations": {"readOnlyHint": True}},
    {"name": "brain_read",
     "description": "Read one note (optionally one '## Section') with version/hash.",
     "inputSchema": _schema({"note_id": _STR, "section": _STR}, ("note_id",)),
     "annotations": {"readOnlyHint": True}},
    {"name": "brain_working_set",
     "description": "Minimum relevant knowledge for a task: a few canonical notes "
                    "and typed Experiences (validated candidates marked). Records "
                    "that the items were retrieved/included.",
     "inputSchema": _schema({"task": _STR, "task_id": {"type": "integer"},
                             "budget_bytes": {"type": "integer"}}, ("task",))},
    {"name": "brain_candidates",
     "description": "Lessons and notes waiting for human approval.",
     "inputSchema": _schema({}),
     "annotations": {"readOnlyHint": True}},
    {"name": "brain_learned",
     "description": "What the company learned in the last N days (new, noise, reuse).",
     "inputSchema": _schema({"days": {"type": "integer"}}),
     "annotations": {"readOnlyHint": True}},
    {"name": "brain_propose_lesson",
     "description": "Propose a reusable lesson learned from real work. Becomes a "
                    "candidate only after the five-axis worthiness gate "
                    "(evidence-backed, specific, reusable, durable, novel). Needs at "
                    "least one real reference: task_refs, run_refs or evidence_refs.",
     "inputSchema": _schema({
         "type": {"type": "string", "enum": sorted(schema.EXPERIENCE_TYPES)},
         "title": _STR, "problem": _STR, "observed_facts": _STRS, "lesson": _STR,
         "applies_when": _STRS, "does_not_apply_when": _STRS,
         "attempted_approaches": _STRS, "failed_approaches": _STRS,
         "resolution": _STR, "task_refs": _INTS, "run_refs": _INTS,
         "evidence_refs": _STRS, "related": _STRS, "supersedes": _STRS},
         ("type", "title", "problem", "observed_facts", "lesson",
          "applies_when", "does_not_apply_when"))},
    {"name": "brain_propose_note",
     "description": "Propose a new or changed wiki note (full Markdown with "
                    "frontmatter). Candidate only; deterministic validation runs. "
                    "Read the note first and pass its version/hash for updates.",
     "inputSchema": _schema({
         "content": _STR, "reason": _STR,
         "kind": {"type": "string", "enum": list(PROPOSABLE_KINDS)},
         "base_version": {"type": "integer"}, "base_hash": _STR},
         ("content", "reason", "kind"))},
    {"name": "brain_mark_reuse",
     "description": "Record use (REFERENCED) or a reported concern (CONTRADICTED). "
                    "Neither changes trust without exact application and outcome evidence.",
     "inputSchema": _schema({
         "stage": {"type": "string", "enum": ["REFERENCED", "CONTRADICTED"]},
         "note_id": _STR, "candidate_id": _STR, "task_id": {"type": "integer"},
         "reason": _STR}, ("stage", "reason"))},
]

FORBIDDEN_TOOL_WORDS = ("promote", "reject", "supersede", "reconcile", "archive",
                        "resolve", "delete")


class ToolError(ValueError):
    """호출자가 고칠 수 있는 입력 오류. isError 결과로 돌려준다."""


# ================================================================= 서버

class BrainServer:
    def __init__(self, gateway_factory: Callable[[], Gateway],
                 *, db_path: Path | str | None = None) -> None:
        self._factory = gateway_factory
        self.db_path = db_path
        self.client = "unknown"
        self.provider = "external"

    # ------------------------------------------------------------ 프로토콜

    def handle(self, message: dict[str, Any]) -> dict[str, Any] | None:
        method = message.get("method")
        msg_id = message.get("id")
        if msg_id is None:           # 알림 — 응답하지 않는다
            return None
        try:
            if method == "initialize":
                result = self._initialize(message.get("params") or {})
            elif method == "ping":
                result = {}
            elif method == "tools/list":
                result = {"tools": TOOLS}
            elif method == "tools/call":
                result = self._call(message.get("params") or {})
            elif method in ("resources/list", "prompts/list"):
                result = {method.split("/")[0]: []}
            else:
                return _error(msg_id, -32601, f"method not found: {method}")
        except _ProtocolError as exc:
            return _error(msg_id, exc.code, str(exc))
        return {"jsonrpc": "2.0", "id": msg_id, "result": result}

    def _initialize(self, params: dict) -> dict:
        info = params.get("clientInfo") or {}
        self.client = str(info.get("name") or "unknown")[:80]
        self.provider = _provider_for(self.client)
        requested = str(params.get("protocolVersion") or "")
        version = requested if requested in SUPPORTED_PROTOCOLS else SUPPORTED_PROTOCOLS[0]
        return {"protocolVersion": version,
                "capabilities": {"tools": {"listChanged": False}},
                "serverInfo": {"name": SERVER_NAME, "version": SERVER_VERSION},
                "instructions": INSTRUCTIONS}

    def _call(self, params: dict) -> dict:
        name = params.get("name")
        arguments = params.get("arguments") or {}
        handler = getattr(self, f"_tool_{str(name).removeprefix('brain_')}", None)
        if not str(name).startswith("brain_") or handler is None:
            raise _ProtocolError(-32602, f"unknown tool: {name}")
        if not isinstance(arguments, dict):
            raise _ProtocolError(-32602, "arguments must be an object")
        try:
            payload = handler(arguments)
            is_error = False
        except (ToolError, KnowledgeError, ValueError) as exc:
            code = getattr(exc, "code", type(exc).__name__)
            payload, is_error = {"ok": False, "error": code, "detail": str(exc)}, True
        text = json.dumps(payload, ensure_ascii=False, default=str)
        return {"content": [{"type": "text", "text": text}],
                "structuredContent": payload if isinstance(payload, dict)
                else {"result": payload}, "isError": is_error}

    # ------------------------------------------------------------ 도구

    @property
    def gateway(self) -> Gateway:
        return self._factory()

    @property
    def writer(self) -> str:
        return f"mcp:{self.client}"

    def _tool_status(self, args: dict) -> dict:
        from .harvest import status as harvest_status
        gateway = self.gateway
        return {"brain": gateway.status(),
                "harvest": harvest_status(gateway, recent=5)}

    def _tool_search(self, args: dict) -> dict:
        query = _text(args, "query")
        limit = max(1, min(int(args.get("limit") or 8), 20))
        return {"hits": self.gateway.search(query, limit=limit,
                                            type=args.get("type") or None)}

    def _tool_read(self, args: dict) -> dict:
        return self.gateway.read(_text(args, "note_id"),
                                 section=args.get("section") or None)

    def _tool_working_set(self, args: dict) -> dict:
        task = _text(args, "task")
        budget = max(1000, min(int(args.get("budget_bytes") or 6000), 20000))
        result = compile_working_set(self.gateway, task, budget_bytes=budget,
                                     consumer=self.writer,
                                     task_id=args.get("task_id"))
        return {"available": result.available, "reason": result.reason,
                "telemetry": result.telemetry(),
                "items": [{"kind": i["kind"], "tier": i["tier"], "value": i["value"]}
                          for i in result.items]}

    def _tool_candidates(self, args: dict) -> dict:
        gateway = self.gateway
        with gateway.ledger.connect() as conn:
            state = {}
            for row in conn.execute(
                    "SELECT candidate_id,kind,reason FROM knowledge_autonomy_log "
                    "ORDER BY created_at, rowid"):
                state[row["candidate_id"]] = {"decision": row["kind"],
                                              "reason": row["reason"]}
        out = []
        for c in gateway.candidates():
            if c["status"] not in ("CANDIDATE", "VALIDATED"):
                continue
            note = schema.parse(c["content"])
            out.append({"candidate_id": c["candidate_id"], "note_id": c["note_id"],
                        "status": c["status"], "type": c["type"],
                        "title": note.title, "writer": c["writer"],
                        "lesson": note.section("## Lesson") or note.summary,
                        "autonomy": state.get(c["candidate_id"])})
        return {"pending": out,
                "approval": ("experience lessons: independent AI review + 24h cooling, "
                             "then automatic; security-boundary, superseding lessons "
                             "and other notes: human only")}

    def _tool_learned(self, args: dict) -> dict:
        days = max(1, min(int(args.get("days") or 7), 365))
        gateway = self.gateway
        return growth.learned(gateway.root, db_path=self.db_path, days=days)

    def _tool_propose_lesson(self, args: dict) -> dict:
        _limit(args)
        harvester = Harvester(self.gateway, writer=self.writer,
                              provider=self.provider)
        return harvester.submit_lesson(args, client=self.client)

    def _tool_propose_note(self, args: dict) -> dict:
        _limit(args)
        kind = _text(args, "kind")
        if kind not in PROPOSABLE_KINDS:
            raise ToolError(f"kind 는 {', '.join(PROPOSABLE_KINDS)} 중 하나다")
        gateway = self.gateway
        submitted = gateway.submit_candidate(
            _text(args, "content"), writer=self.writer, provider=self.provider,
            reason=_text(args, "reason"), kind=kind,
            base_version=args.get("base_version"), base_hash=args.get("base_hash"))
        report = gateway.validate_candidate(submitted["candidate_id"])
        return {"candidate_id": submitted["candidate_id"],
                "note_id": submitted["note_id"], "validated": report["ok"],
                "problems": report["problems"][:10],
                "approval": "human only"}

    def _tool_mark_reuse(self, args: dict) -> dict:
        stage = _text(args, "stage")
        if stage not in ("REFERENCED", "CONTRADICTED"):
            raise ToolError("stage 는 REFERENCED 또는 CONTRADICTED 다")
        note_id, candidate_id = args.get("note_id"), args.get("candidate_id")
        if not note_id and not candidate_id:
            raise ToolError("note_id 또는 candidate_id 가 필요하다")
        reason = _text(args, "reason")
        count = record_reuse_events(
            self.gateway, [(stage, note_id, candidate_id)], consumer=self.writer,
            task_id=args.get("task_id"), query=reason, detail={"reason": reason})
        return {"recorded": count, "stage": stage,
                "meaning": "use was recorded; correctness was not judged"}


class _ProtocolError(Exception):
    def __init__(self, code: int, message: str) -> None:
        super().__init__(message)
        self.code = code


def _error(msg_id: Any, code: int, message: str) -> dict:
    return {"jsonrpc": "2.0", "id": msg_id,
            "error": {"code": code, "message": message}}


def _text(args: dict, name: str) -> str:
    value = args.get(name)
    if not isinstance(value, str) or not value.strip():
        raise ToolError(f"{name} 가 필요하다")
    return value


def _limit(args: dict) -> None:
    size = len(json.dumps(args, ensure_ascii=False).encode("utf-8"))
    if size > MAX_CONTENT_BYTES:
        raise ToolError(f"제안이 너무 크다: {size} bytes > {MAX_CONTENT_BYTES}")


# ================================================================= stdio 루프

def serve(server: BrainServer, stdin: TextIO = sys.stdin,
          stdout: TextIO = sys.stdout) -> int:
    for line in stdin:
        line = line.strip()
        if not line:
            continue
        try:
            message = json.loads(line)
        except ValueError:
            _write(stdout, _error(None, -32700, "parse error"))
            continue
        messages = message if isinstance(message, list) else [message]
        replies = []
        for item in messages:
            if not isinstance(item, dict):
                replies.append(_error(None, -32600, "invalid request"))
                continue
            try:
                reply = server.handle(item)
            except Exception as exc:  # noqa: BLE001 — 서버는 한 요청 때문에 죽지 않는다
                print(f"[brain-mcp] internal error: {type(exc).__name__}: {exc}",
                      file=sys.stderr)
                reply = _error(item.get("id"), -32603, "internal error")
            if reply is not None:
                replies.append(reply)
        if replies:
            _write(stdout, replies if isinstance(message, list) else replies[0])
    return 0


def _write(stdout: TextIO, payload: Any) -> None:
    stdout.write(json.dumps(payload, ensure_ascii=False, default=str) + "\n")
    stdout.flush()
