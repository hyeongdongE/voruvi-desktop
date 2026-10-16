"""Knowledge Layer 오류 — **코드를 낱말로 접지 않는다.**

`company_session/store.py` 가 `ConflictError.code` 로 하는 것과 같은 방식이다.
기계가 읽는 `code` 와 사람이 읽는 메시지를 분리하면 CLI·MCP·테스트가 같은
판정을 쓴다.

기술적 충돌(`WRITE_CONFLICT`)과 의미 충돌(`KNOWLEDGE_CONFLICT`)을 **다른
예외로** 둔다. 하나로 접으면 "동시에 고쳤다" 와 "서로 모순된다" 를 구분해
셀 수 없고, §17 이 요구하는 것이 바로 그 구분이다.
"""

from __future__ import annotations


class KnowledgeError(RuntimeError):
    code = "KNOWLEDGE_ERROR"


class KnowledgeUnavailable(KnowledgeError):
    """Vault 나 ledger 에 닿을 수 없다. **Company 장애가 아니다.**"""

    code = "KNOWLEDGE_UNAVAILABLE"


class SchemaViolation(KnowledgeError):
    code = "SCHEMA_VIOLATION"


class WriteConflict(KnowledgeError):
    """같은 note 를 stale base_version/base_hash 로 쓰려 했다."""

    code = "WRITE_CONFLICT"


class ExternalEdit(KnowledgeError):
    """디스크 내용이 ledger 기록과 다르다 — 사람이 Obsidian 에서 고쳤다.

    덮어쓰지 않는다. 사람 입력은 provider 변경보다 높은 authority 다 (§14).
    """

    code = "EXTERNAL_EDIT_DETECTED"


class KnowledgeConflict(KnowledgeError):
    """내용 의미가 기존 canonical 지식과 모순된다."""

    code = "KNOWLEDGE_CONFLICT"


class DuplicateSource(KnowledgeError):
    code = "DUPLICATE_SOURCE"


class SecretDetected(KnowledgeError):
    """Vault 에 자격증명을 넣지 않는다 (§67)."""

    code = "SECRET_DETECTED"


class CandidateRejected(KnowledgeError):
    code = "CANDIDATE_REJECTED"


class LifecycleViolation(KnowledgeError):
    """내용 수정이 lifecycle 전이를 요구했다.

    `WRITE_CONFLICT` 와 섞지 않는다. 저것은 "그 사이 누가 먼저 썼다" 이고
    이것은 "이 경로로는 그 전이를 할 수 없다" 다. 한 낱말로 접으면 호출자가
    재시도하면 되는 경우와 안 되는 경우를 구분할 수 없다.
    """

    code = "LIFECYCLE_VIOLATION"
