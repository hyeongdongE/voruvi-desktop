"""Tool Capability 선언 — 도구가 무엇을 필요로 하는지 스스로 밝힌다.

    network:
      - allowed-domain.com
    filesystem:
      read:
        - workspace
      write:
        - workspace/tmp
    secrets: []
    risk: low

## 선언은 상한이지 자격이 아니다

도구가 "network 필요없음" 이라고 적었다고 네트워크를 안 쓰는 것은 아니다.
그래서 두 방향으로 본다:

1. **선언 검토** — 이 선언을 자동 승인해도 되는가 (`review`)
2. **선언 대조** — 코드가 선언보다 더 많은 것을 하는가 (`harness/tools.py` 의 정적 검사)

둘 중 하나라도 걸리면 승격되지 않는다. 선언만 보면 거짓말이 통하고,
코드만 보면 무엇을 의도했는지 알 수 없다.

## YAML 파서에 대해

외부 의존성을 들이지 않으려고 **이 형태만** 읽는 최소 파서를 쓴다.
중첩 맵 + 스칼라 리스트 + 스칼라 값, 2칸 들여쓰기. 앵커, 멀티라인, 흐름 스타일,
주석 이후 값 등은 지원하지 않으며 만나면 오류를 낸다. 조용히 잘못 읽는 것보다
낫다.
"""

from __future__ import annotations

import re
from dataclasses import dataclass, field

RISK_LEVELS = ("low", "medium", "high")

#: workspace 안으로 간주하는 경로 접두사. 이 밖은 자동 승인 대상이 아니다.
WORKSPACE_ROOTS = ("workspace", "_workspace", "evolution", "tools")

#: 자동 승인이 절대 불가능한 것들. 사람이 봐야 한다.
NEVER_AUTO = (
    ("secrets", "자격증명 접근은 자동 승인하지 않는다"),
    ("production", "production 시스템 접근은 자동 승인하지 않는다"),
    ("destructive", "파괴적 권한은 자동 승인하지 않는다"),
)

PRODUCTION_HINT = re.compile(r"(?i)\bprod(uction)?\b")
DESTRUCTIVE_HINT = re.compile(r"(?i)\b(delete|destroy|drop|purge|wipe|truncate)\b")


class ManifestError(ValueError):
    """선언을 읽을 수 없거나 형식이 틀렸다."""


@dataclass
class Capability:
    network: list[str] = field(default_factory=list)
    fs_read: list[str] = field(default_factory=list)
    fs_write: list[str] = field(default_factory=list)
    secrets: list[str] = field(default_factory=list)
    risk: str = "low"

    def summary(self) -> str:
        return (
            f"risk={self.risk} network={self.network or '없음'}"
            f" read={self.fs_read or '없음'} write={self.fs_write or '없음'}"
            f" secrets={self.secrets or '없음'}"
        )


# ------------------------------------------------------------- 최소 파서

def _parse_scalar(text: str):
    value = text.strip()
    if value in ("[]", "{}"):
        return []
    if value in ("null", "~", ""):
        return None
    if value.startswith(("'", '"')) and value.endswith(("'", '"')) and len(value) > 1:
        return value[1:-1]
    return value


class _Pending:
    """값이 비어 있는 `key:` — 맵인지 목록인지는 **자식이 와야** 정해진다.

    처음에는 빈 맵으로 확정했는데, `read:` 아래에 `- workspace` 가 오는 흔한
    형태를 읽지 못했다. 형태를 미리 정하지 말고 미뤄야 한다.
    """

    __slots__ = ("parent", "key")

    def __init__(self, parent: dict, key: str):
        self.parent, self.key = parent, key

    def materialize(self, as_list: bool):
        container: object = [] if as_list else {}
        self.parent[self.key] = container
        return container


def parse_yaml(text: str) -> dict:
    """지원하는 형태만 읽는다. 나머지는 조용히 넘기지 않고 오류를 낸다."""
    root: dict = {}
    stack: list[tuple[int, object]] = [(-1, root)]

    for lineno, raw in enumerate(text.splitlines(), 1):
        if not raw.strip() or raw.lstrip().startswith("#"):
            continue
        if "\t" in raw[: len(raw) - len(raw.lstrip())]:
            raise ManifestError(f"{lineno}행: 들여쓰기에 탭을 쓸 수 없다")

        indent = len(raw) - len(raw.lstrip())
        line = raw.strip()

        while stack and indent <= stack[-1][0]:
            stack.pop()
        if not stack:
            raise ManifestError(f"{lineno}행: 들여쓰기가 맞지 않는다")

        parent_indent, parent = stack[-1]
        is_item = line.startswith("- ")
        if isinstance(parent, _Pending):
            parent = parent.materialize(as_list=is_item)
            stack[-1] = (parent_indent, parent)

        if is_item:
            if not isinstance(parent, list):
                raise ManifestError(f"{lineno}행: 리스트 항목이 올 자리가 아니다")
            parent.append(_parse_scalar(line[2:]))
            continue

        if ":" not in line:
            raise ManifestError(f"{lineno}행: 지원하지 않는 형식: {line!r}")
        key, _, rest = line.partition(":")
        key = key.strip()
        if not isinstance(parent, dict):
            raise ManifestError(f"{lineno}행: 키가 올 자리가 아니다")

        value = _parse_scalar(rest)
        if value == []:
            parent[key] = []
        elif value is None:
            parent[key] = {}   # 자식이 없으면 빈 맵으로 남는다
            stack.append((indent, _Pending(parent, key)))
        else:
            parent[key] = value
    return root


def _as_list(value, where: str) -> list[str]:
    if value is None or value == {} or value == []:
        return []
    if isinstance(value, list):
        return [str(v) for v in value if v is not None]
    raise ManifestError(f"{where} 는 목록이어야 한다 (받은 값: {value!r})")


def load(text: str) -> Capability:
    data = parse_yaml(text)
    filesystem = data.get("filesystem") or {}
    if filesystem and not isinstance(filesystem, dict):
        raise ManifestError("filesystem 은 read/write 를 가진 맵이어야 한다")

    risk = str(data.get("risk") or "").strip()
    if risk not in RISK_LEVELS:
        raise ManifestError(
            f"risk 는 {', '.join(RISK_LEVELS)} 중 하나여야 한다 (받은 값: {risk!r})"
        )

    capability = Capability(
        network=_as_list(data.get("network"), "network"),
        fs_read=_as_list(filesystem.get("read"), "filesystem.read"),
        fs_write=_as_list(filesystem.get("write"), "filesystem.write"),
        secrets=_as_list(data.get("secrets"), "secrets"),
        risk=risk,
    )

    unknown = set(data) - {"network", "filesystem", "secrets", "risk", "name",
                           "description"}
    if unknown:
        raise ManifestError(f"알 수 없는 항목: {sorted(unknown)}")
    return capability


# --------------------------------------------------------------- 승인 정책

@dataclass
class Review:
    auto_approvable: bool
    reasons: list[str]

    def render(self) -> str:
        head = "자동 승인 가능" if self.auto_approvable else "사람 승인 필요"
        return head + ("" if not self.reasons else " — " + "; ".join(self.reasons))


def _outside_workspace(paths: list[str]) -> list[str]:
    outside = []
    for path in paths:
        normalized = path.replace("\\", "/").lstrip("./")
        if normalized.startswith("/") or normalized.startswith("~") or ".." in normalized:
            outside.append(path)
        elif not normalized.split("/")[0] in WORKSPACE_ROOTS:
            outside.append(path)
    return outside


def review(capability: Capability) -> Review:
    """이 선언을 자동 승인해도 되는가. 아니면 사람이 봐야 한다."""
    reasons: list[str] = []

    if capability.secrets:
        reasons.append(f"자격증명 접근 선언: {capability.secrets}")
    if capability.risk != "low":
        reasons.append(f"risk={capability.risk}")
    if capability.network:
        reasons.append(f"네트워크 접근 선언: {capability.network}")

    outside_write = _outside_workspace(capability.fs_write)
    if outside_write:
        reasons.append(f"workspace 밖 쓰기: {outside_write}")
    outside_read = _outside_workspace(capability.fs_read)
    if outside_read:
        reasons.append(f"workspace 밖 읽기: {outside_read}")

    blob = " ".join(
        capability.network + capability.fs_read + capability.fs_write
        + capability.secrets
    )
    if PRODUCTION_HINT.search(blob):
        reasons.append("production 을 가리키는 선언")
    if DESTRUCTIVE_HINT.search(blob):
        reasons.append("파괴적 동작을 가리키는 선언")

    return Review(auto_approvable=not reasons, reasons=reasons)


def escalates(previous: Capability, current: Capability) -> list[str]:
    """도구가 자기 권한을 넓혔는가.

    승격된 도구를 고쳐 권한을 늘리는 것이 가장 조용한 확대 경로다.
    이전 선언과 대조해 늘어난 것을 전부 잡아낸다.
    """
    grown = []
    for label, before, after in (
        ("network", previous.network, current.network),
        ("filesystem.read", previous.fs_read, current.fs_read),
        ("filesystem.write", previous.fs_write, current.fs_write),
        ("secrets", previous.secrets, current.secrets),
    ):
        added = sorted(set(after) - set(before))
        if added:
            grown.append(f"{label} 확대: {added}")
    if RISK_LEVELS.index(current.risk) > RISK_LEVELS.index(previous.risk):
        grown.append(f"risk 상향: {previous.risk} → {current.risk}")
    return grown
