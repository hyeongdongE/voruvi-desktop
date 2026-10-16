from __future__ import annotations

from pathlib import Path

from company_session.store import SessionStore

from .broker import ToolOutputBroker
from .cache import ContextReadCache
from .lifecycle import SessionLifecycle
from .planner import ContextPlanner, SharedSessionSource
from .roi import MCPROIPolicy, SubagentROIGate
from .skills import SkillRouter, SkillSpec
from .telemetry import ContextTelemetry
from .test_planner import TestPlanner


class ContextEfficiencyLayer:
    """One provider-neutral composition root; no provider owns canonical state."""

    def __init__(self, repository: str | Path, company_session_id: str,
                 *, run_id: str, task_id: int | None, provider: str,
                 skills: list[SkillSpec] | None = None) -> None:
        self.repository = Path(repository).resolve()
        self.telemetry = ContextTelemetry(run_id, task_id, provider)
        source = SharedSessionSource(SessionStore(self.repository), company_session_id)
        self.planner = ContextPlanner(source, self.repository)
        self.cache = ContextReadCache(self.repository, self.telemetry.record)
        self.broker = ToolOutputBroker(self.repository, "_workspace/context/tool-logs")
        self.skills = SkillRouter(skills or [])
        self.lifecycle = SessionLifecycle(self.planner, self.telemetry.record)
        self.tests = TestPlanner()
        self.subagents = SubagentROIGate()
        self.mcp = MCPROIPolicy()
