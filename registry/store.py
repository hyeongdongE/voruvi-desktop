"""Registry 저장 — JSON 파일 하나에 Agent 하나.

## 왜 파일인가

Closed Beta 규모는 Agent 3~5개다. 그 규모에 DB 를 두면 **읽는 사람이 내용을
확인할 수 없다.** 파일이면 `git diff` 로 무엇이 어떻게 바뀌었는지 그대로
보인다 — 검증 결과를 손으로 고쳤는지도 함께 보인다.

규모가 커지면 바꾼다. 지금 바꾸면 확인할 수 없는 것을 얻는 대신 확인할 수
있는 것을 잃는다.
"""
from __future__ import annotations

import hashlib
import json
import os
import shutil
from pathlib import Path

from .models import AgentManifest, dumps, shape_problems


class StoreError(ValueError):
    """등록할 수 없다. 무엇이 왜 안 되는지 메시지에 담는다."""


#: 패키지와 함께 오는 **읽기 전용 원본**. 여기에는 아무것도 쓰지 않는다.
def seed_dir() -> Path:
    return Path(__file__).resolve().parent / "seed"


def registry_home() -> Path:
    """Agent 와 **검증 결과**가 사는 곳 — 사용자 홈이다.

    패키지 디렉터리 안에 두던 판이 있었다. 그러면 `pip install --upgrade` 가
    seed 파일을 덮어써서 **사용자가 방금 한 검증이 지워진다**(실측). 게다가
    site-packages 는 읽기 전용일 수 있고, 여러 사용자가 한 자리를 공유하게
    된다. 검증은 기계마다 다르므로 상태는 사람 쪽에 있어야 한다.
    """
    override = os.environ.get("REGISTRY_HOME")
    if override:
        return Path(override)
    home = os.environ.get("SUPERVISOR_HOME")
    base = Path(home) if home else Path.home() / ".supervisor"
    return base / "agents"


def _manifest_body(path: Path) -> dict:
    """검증 결과를 뺀 manifest. **여기가 같아야 같은 Agent 다.**

    `verification` 은 기계마다 다르므로 비교에서 뺀다. 나머지가 다르면 홈
    사본이 낡은 것이다 — 그대로 두면 검증이 옛 manifest 를 본다.
    """
    try:
        body = json.loads(path.read_text(encoding="utf-8"))
    except (ValueError, OSError):
        return {"__unreadable__": path.name}
    if isinstance(body, dict):
        body.pop("verification", None)
        # AgentManifest serialization materializes the optional empty deny
        # list. Treat that default as identical to older built-in manifests;
        # otherwise saving a real verification immediately makes seed sync
        # overwrite it on the next read.
        body.setdefault("write_deny", [])
        body.setdefault("runtime", {})
    return body


class Store:
    def __init__(self, home: Path | str | None = None, *, sync_seed=True) -> None:
        self.home = Path(home) if home else registry_home()
        self.home.mkdir(parents=True, exist_ok=True)
        self.sync_notes: list[str] = []
        if sync_seed:
            self._sync_seed()

    #: 어떤 seed 를 어떤 내용으로 깔았는지 적어 두는 장부.
    LEDGER = ".seeded.json"

    def _sync_seed(self) -> None:
        """패키지 원본과 홈 저장소를 맞춘다.

        예전에는 "여기 없는 것만 복사" 였다. 실측에서 두 가지가 터졌다 —

        1. **판올림이 전달되지 않는다.** seed 의 manifest 에 필수 칸이 늘었는데
           홈에 있던 옛 사본은 그대로라, 검증이 15개 중 8개를 «category 가
           없다» 로 떨어뜨렸다. Agent 가 못한 것이 아니라 새 manifest 가
           배달되지 않은 것이다.
        2. **지운 Agent 가 남는다.** seed 에서 지운 `test-runner` 가 홈에
           살아남아 검증 목록에 계속 나왔다. 유령은 지운 줄 아는 사람이 낸다.

        그래서 규칙을 하나로 세운다 — **홈의 manifest 는 seed 와 같아야 하고,
        홈에만 있어도 되는 것은 `verification` 하나뿐이다.** 검증 결과는
        기계마다 다르므로 홈에 남고, 나머지가 어긋나면 seed 쪽으로 맞춘다.
        갈아 끼울 때 **검증 결과는 따라오지 않는다** — manifest 가 바뀌었는데
        옛 검증을 붙여 두면 확인하지 않은 것을 확인했다고 말하게 된다.

        지우기는 장부를 본다. 장부에 없는 파일은 **사람이 직접 등록한 것**이라
        건드리지 않는다.
        """
        source = seed_dir()
        if not source.is_dir() or source.resolve() == self.home.resolve():
            return
        ledger = self._read_ledger()
        first_run = not (self.home / self.LEDGER).exists()
        seen = {}
        for path in sorted(source.glob("*.json")):
            seen[path.name] = hashlib.sha256(path.read_bytes()).hexdigest()
            target = self.home / path.name
            if not target.exists():
                shutil.copy(path, target)
                self.sync_notes.append(f"새 Agent 를 가져왔다: {path.stem}")
            elif _manifest_body(target) != _manifest_body(path):
                shutil.copy(path, target)
                self.sync_notes.append(
                    f"원본과 어긋나 갈아 끼웠다 (재검증 필요): {path.stem}")
        for name in sorted(set(ledger) - set(seen)):
            target = self.home / name
            if target.exists():
                target.unlink()
                self.sync_notes.append(f"원본에서 사라져 지웠다: {target.stem}")
        #: **장부가 생기기 전에 깔린 것들은 지우지 않고 알린다.**
        #:
        #: 장부 없이 살던 홈에는 두 종류가 섞여 있다 — 예전 seed 가 남긴
        #: 유령과 사람이 직접 등록한 Agent. 파일만 봐서는 가릴 수 없다.
        #: 가릴 수 없는 것을 지우는 쪽이 훨씬 나쁘다(사람의 Agent 가 사라진다).
        #: 그래서 지우지 않고 **눈에 띄게 적는다.** 실측: `test-runner` 를
        #: seed 에서 지운 뒤에도 검증 목록에 계속 나왔다.
        if first_run:
            for path in self._manifest_files():
                if path.name not in seen:
                    self.sync_notes.append(
                        f"원본에 없는 Agent 가 홈에 있다: {path.stem} — "
                        f"직접 등록한 것이 아니면 지워라")
        self._write_ledger(seen)

    def _read_ledger(self) -> dict:
        path = self.home / self.LEDGER
        if not path.exists():
            return {}
        try:
            data = json.loads(path.read_text(encoding="utf-8"))
        except (ValueError, OSError):
            return {}
        return data if isinstance(data, dict) else {}

    def _write_ledger(self, seen: dict) -> None:
        (self.home / self.LEDGER).write_text(
            json.dumps(seen, ensure_ascii=False, indent=2) + "\n",
            encoding="utf-8")

    def path_for(self, agent_id: str) -> Path:
        #: 경로 조작을 막는다. id 는 파일 이름이 되므로 여기서 좁힌다.
        safe = "".join(c for c in agent_id if c.isalnum() or c in "-_")
        if safe != agent_id or not safe:
            raise StoreError(f"agent_id 에 쓸 수 없는 글자가 있다: {agent_id!r}")
        return self.home / f"{safe}.json"

    def register(self, raw: dict) -> AgentManifest:
        problems = shape_problems(raw)
        if problems:
            raise StoreError("manifest 가 모양을 지키지 않았다: "
                             + "; ".join(problems))
        agent = AgentManifest.from_dict(raw)
        #: 등록은 **검증이 아니다.** 새로 등록된 것은 아직 아무 상태도 아니다.
        agent.verification = None
        self.path_for(agent.agent_id).write_text(dumps(agent), encoding="utf-8")
        return agent

    def save(self, agent: AgentManifest) -> None:
        self.path_for(agent.agent_id).write_text(dumps(agent), encoding="utf-8")

    def get(self, agent_id: str) -> AgentManifest | None:
        path = self.path_for(agent_id)
        if not path.is_file():
            return None
        return AgentManifest.from_dict(json.loads(path.read_text(encoding="utf-8")))

    def _manifest_files(self) -> list[Path]:
        """Agent 파일만. **장부를 Agent 로 읽지 않는다** — `glob` 은 숨은
        파일도 집어 온다."""
        return [p for p in sorted(self.home.glob("*.json"))
                if p.name != self.LEDGER]

    def all(self) -> list[AgentManifest]:
        out = []
        for path in self._manifest_files():
            try:
                out.append(AgentManifest.from_dict(
                    json.loads(path.read_text(encoding="utf-8"))))
            except (json.JSONDecodeError, TypeError) as exc:
                #: 읽을 수 없는 파일을 조용히 건너뛰지 않는다 — 그러면 Agent 가
                #: 사라진 것을 아무도 모른다.
                raise StoreError(f"{path.name} 를 읽을 수 없다: {exc}") from exc
        return out

    def usable(self, capability: str | None = None) -> list[AgentManifest]:
        """Supervisor 가 **자동으로 쓸 수 있는** 것만."""
        found = [a for a in self.all() if a.is_usable(capability)]
        if capability:
            found = [a for a in found if a.covers(capability)]
        return found
