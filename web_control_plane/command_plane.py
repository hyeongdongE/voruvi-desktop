"""Security envelope for allowlisted sanctioned Company/Harness commands.

Business lifecycle semantics do not live here.  This module validates the HTTP
command envelope and provides at-most-once audit coordination for adapters that
invoke an existing canonical application service.
"""
from __future__ import annotations

import hashlib
import json
import re

from .operator_auth import OperatorAuthStore, OperatorSession


IDEMPOTENCY_RE = re.compile(r"^[A-Za-z0-9_-]{16,128}$")
REVISION_RE = re.compile(r"^[a-f0-9]{64}$")


class CommandEnvelopeError(ValueError):
    pass


def request_digest(command_name: str, payload: dict) -> str:
    encoded = json.dumps({"command": command_name, "payload": payload},
                         ensure_ascii=False, sort_keys=True,
                         separators=(",", ":")).encode("utf-8")
    return hashlib.sha256(encoded).hexdigest()


def validate_envelope(payload: dict, *, allowed_fields: set[str]) -> tuple[str, str]:
    if not isinstance(payload, dict) or set(payload) != allowed_fields:
        raise CommandEnvelopeError("command fields do not match contract")
    idempotency_key = payload.get("idempotency_key")
    expected_revision = payload.get("expected_revision")
    if not isinstance(idempotency_key, str) or not IDEMPOTENCY_RE.fullmatch(idempotency_key):
        raise CommandEnvelopeError("idempotency_key invalid")
    if not isinstance(expected_revision, str) or not REVISION_RE.fullmatch(expected_revision):
        raise CommandEnvelopeError("expected_revision invalid")
    return idempotency_key, expected_revision


class CommandCoordinator:
    def __init__(self, auth_store: OperatorAuthStore) -> None:
        self.auth_store = auth_store

    def reserve(self, session: OperatorSession, *, command_name: str,
                target_type: str, target_id: int, idempotency_key: str,
                expected_revision: str, payload: dict) -> dict:
        return self.auth_store.reserve_command(
            session, command_name=command_name, target_type=target_type,
            target_id=target_id, idempotency_key=idempotency_key,
            request_hash=request_digest(command_name, payload),
            expected_revision=expected_revision)
