"""Provider-independent logical sessions for AI Company."""

from .store import (
    ConflictError,
    GitStateConflict,
    HandoffError,
    SessionStore,
    StaleHandoff,
    StaleState,
)

__all__ = [
    "ConflictError", "GitStateConflict", "HandoffError", "SessionStore",
    "StaleHandoff", "StaleState",
]
