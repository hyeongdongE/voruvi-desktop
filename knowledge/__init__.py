"""Persistent Knowledge Layer — AI Company Organizational Memory.

이 package 는 AI Company 의 **파생 지식 계층**이다. 기존 core 를 대체하지
않는다. 의존 방향은 한쪽이다:

    knowledge          ──reads──▶  company_session (canonical)
    context_efficiency ──optional, fail-soft──▶  knowledge
    harness            ──✗ never ──▶  knowledge

`harness` 가 이것을 import 하면 Vault 장애가 곧 Gate·Recovery 장애가 된다.
그 금지를 테스트(`tests/test_knowledge_nonregression.py`)가 소스로 단언한다.

Authority 우선순위는 바뀌지 않는다:

    Raw Source + Company Evidence + Checkpoint + Gate/Authority
        = authoritative provenance
    Wiki
        = derived, maintained knowledge

충돌하면 Evidence / Raw Source 가 이긴다. Wiki 를 맞추려고 Evidence 를
고치는 경로는 이 package 에 존재하지 않는다 — Evidence 표에 쓰지 않는다.
"""

from .errors import (
    ExternalEdit,
    KnowledgeConflict,
    KnowledgeError,
    KnowledgeUnavailable,
    SchemaViolation,
    WriteConflict,
)
from .vault import Vault, VaultLayout

__all__ = [
    "ExternalEdit", "KnowledgeConflict", "KnowledgeError",
    "KnowledgeUnavailable", "SchemaViolation", "Vault", "VaultLayout",
    "WriteConflict",
]
