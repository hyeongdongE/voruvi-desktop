"""Closed Beta 측정 — **주장이 아니라 센 것.**

지원서가 확인하겠다고 적은 것을 그대로 센다. 사람이 손으로 적지 않는다.
"""
from __future__ import annotations

import json
from dataclasses import asdict, dataclass, field
from pathlib import Path


@dataclass
class Metrics:
    """한 번의 Supervisor 실행에서 센 것."""

    total_ms: int = 0
    #: 사람이 끼어든 횟수 (승인 요청 등)
    human_intervention: int = 0
    #: 사람이 다시 지시한 횟수
    reinstruction: int = 0
    #: 같은 Agent 를 다시 돌린 횟수
    agent_retry: int = 0
    #: 다른 Agent 로 갈아 끼운 횟수
    agent_replacement: int = 0
    #: 증거 판정에서 떨어진 횟수
    validation_failure: int = 0
    #: 재작업 횟수 (구현을 다시 돌린 횟수)
    rework: int = 0
    #: Supervisor 가 Agent 를 거부한 횟수와 이유
    agent_rejected: int = 0
    rejection_reasons: list[str] = field(default_factory=list)
    #: 곁수치 — 비용과 턴은 사람이 궁금해한다
    agent_runs: int = 0
    total_turns: int = 0
    cost_usd: float = 0.0

    def reject(self, reason: str) -> None:
        self.agent_rejected += 1
        self.rejection_reasons.append(reason)

    def as_dict(self) -> dict:
        return asdict(self)

    def render(self) -> str:
        return "\n".join([
            f"  전체 시간            {self.total_ms/1000:.1f}s",
            f"  human intervention  {self.human_intervention}",
            f"  재지시               {self.reinstruction}",
            f"  agent retry         {self.agent_retry}",
            f"  agent replacement   {self.agent_replacement}",
            f"  validation failure  {self.validation_failure}",
            f"  재작업               {self.rework}",
            f"  Agent 거부           {self.agent_rejected}"
            + (f" — {'; '.join(self.rejection_reasons)}"
               if self.rejection_reasons else ""),
            f"  (Agent 실행 {self.agent_runs}회 · {self.total_turns} turns "
            f"· ${self.cost_usd:.4f})",
        ])


def save(metrics: Metrics, path: Path) -> None:
    path.write_text(json.dumps(metrics.as_dict(), ensure_ascii=False, indent=2)
                    + "\n", encoding="utf-8")
