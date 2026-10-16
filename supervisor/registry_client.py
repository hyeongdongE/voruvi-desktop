"""Registry REST 클라이언트.

SC-4 가 「Supervisor ↔ Registry 조회 = REST API」라고 정했다. 로컬에서
같은 파일을 직접 읽으면 지금은 편하지만, Registry 가 다른 자리로 가는 순간
Supervisor 를 고쳐야 한다.

그래서 **REST 를 먼저**로 두고, 서버에 닿지 못하면 로컬 저장소로 떨어진다.
떨어졌다는 사실을 숨기지 않는다 — `source` 로 남긴다.
"""
from __future__ import annotations

import json
import os
import urllib.error
import urllib.request

from registry.models import AgentManifest
from registry.store import Store


class RegistryClient:
    def __init__(self, base_url: str | None = None, home=None) -> None:
        self.base_url = (base_url or os.environ.get("REGISTRY_URL") or "").rstrip("/")
        self.home = home
        self.source = ""

    def _get(self, path: str):
        url = f"{self.base_url}{path}"
        with urllib.request.urlopen(url, timeout=10) as res:
            return json.loads(res.read().decode("utf-8"))

    def all(self) -> list[AgentManifest]:
        if self.base_url:
            try:
                payload = self._get("/api/agents")
                self.source = f"REST {self.base_url}"
                return [AgentManifest.from_dict(a) for a in payload["agents"]]
            except (urllib.error.URLError, OSError, KeyError, ValueError):
                self.source = f"로컬 (REST {self.base_url} 에 닿지 못했다)"
        else:
            self.source = "로컬 (REGISTRY_URL 이 없다)"
        return Store(self.home).all()

    def usable(self, capability: str | None = None) -> list[AgentManifest]:
        found = [a for a in self.all() if a.is_usable()]
        if capability:
            found = [a for a in found if a.covers(capability)]
        return found

    def get(self, agent_id: str) -> AgentManifest | None:
        return next((a for a in self.all() if a.agent_id == agent_id), None)

    def save(self, agent: AgentManifest) -> None:
        """검증 결과를 남긴다. **검증은 이 기계의 일이라 언제나 로컬에 쓴다** —
        원격 Registry 는 남의 기계에서 난 결과를 받아 주지 않는다."""
        Store(self.home).save(agent)
