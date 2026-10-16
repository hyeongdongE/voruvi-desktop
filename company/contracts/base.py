"""Artifact 계약의 공통 부분 — 스키마와 검증만.

## 무엇을 정하고 무엇을 정하지 않나

여기서 정하는 것은 **모양**이다. "OpportunityBrief 에는 problem 이 문자열로
있어야 한다" 같은 것. AI 가 무엇을 써 넣을지는 정하지 않는다 — Stage C1 에는
생성기가 없다.

## 공통 필드

    artifact_id      전역 식별자 (문자열)
    project_id       어느 프로젝트의 산출물인가
    schema_version   이 타입의 스키마 판번호
    artifact_type    타입 이름 (레지스트리 키)
    created_at       생성 시각 (UTC ISO-8601)

## 왜 저장할 때와 읽을 때 두 번 검증하나

`Orchestrator.save_artifact()` 가 넣을 때 검증하고, Gate 가 읽을 때 다시 검증한다.
중복처럼 보이지만 아니다 — **게이트는 저장소를 신뢰하지 않는다.** 손으로 넣은
행이나 예전 스키마로 들어온 행이 통과하면, 게이트가 있으나 마나가 된다.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from datetime import datetime, timezone
from uuid import uuid4

#: 모든 Artifact 가 공통으로 갖는 필드와 기대 타입
COMMON_FIELDS: tuple[tuple[str, type], ...] = (
    ("artifact_id", str),
    ("project_id", int),
    ("schema_version", int),
    ("artifact_type", str),
    ("created_at", str),
)


class ArtifactError(ValueError):
    """Artifact 가 계약을 지키지 않았다. 메시지에 무엇이 틀렸는지 전부 담는다."""


@dataclass(frozen=True)
class Field:
    """본문 필드 하나의 계약.

    `choices` 는 열거형이다. 자유 문자열이면 오타가 그대로 저장되고, 나중에
    그것을 근거로 판정하게 된다. 값이 정해진 자리는 여기서 막는다.

    `items` 는 리스트 원소의 계약이다. 근거 기록처럼 **원소 하나하나가
    모양을 지켜야 하는** 자리에 쓴다. 리스트라는 것만 확인하고 안을 보지
    않으면, 문자열 한 줄과 제대로 된 근거 기록이 같은 것으로 취급된다.

    `value_type` 은 dict 값의 타입이다. 지표처럼 **값이 전부 같은 종류**여야
    하는 자리에 쓴다. 숫자여야 할 자리에 문자열이 들어오면 비교가 조용히
    틀어진다.

    `keys` 는 dict 가 반드시 담아야 하는 칸이다. Design Token 처럼 **빠진
    칸이 곧 빠진 결정**인 자리에 쓴다. dict 라는 것만 확인하면 빈 dict 도
    통과하고, 그러면 "정의했다" 와 "정의하지 않았다" 가 같아진다.

    `required=False` 는 나중에 추가된 선택 필드다. 이미 저장된 예전 기록을
    한꺼번에 고치지 않고도 계약을 넓힐 수 있어야 한다.
    """

    name: str
    type: type | tuple[type, ...]
    choices: tuple[str, ...] = ()
    required: bool = True
    items: RecordSpec | None = None
    bounds: tuple[float, float] | None = None
    keys: tuple[str, ...] = ()
    value_type: type | tuple[type, ...] | None = None

    def problems(self, payload: dict) -> list[str]:
        if self.name not in payload:
            return [] if not self.required else [f"필수 필드 없음: {self.name}"]
        value = payload[self.name]
        if isinstance(value, bool) and self.type is not bool:
            # bool 은 int 의 하위 타입이라 isinstance 로는 걸러지지 않는다.
            return [f"{self.name}: bool 은 허용되지 않는다 ({self.type})"]
        if not isinstance(value, self.type):
            expected = getattr(self.type, "__name__", str(self.type))
            return [f"{self.name}: {expected} 가 아니다 ({type(value).__name__})"]
        if self.choices and value not in self.choices:
            return [f"{self.name}: {value!r} 은 허용되지 않는다. 가능: {list(self.choices)}"]

        found: list[str] = []
        if self.bounds is not None:
            low, high = self.bounds
            if not low <= value <= high:
                found.append(f"{self.name}: {value!r} 은 {low}~{high} 범위 밖이다")
        if self.items is not None and isinstance(value, list):
            for index, entry in enumerate(value):
                found.extend(
                    f"{self.name}[{index}].{problem}"
                    for problem in self.items.problems(entry)
                )
        if self.keys and isinstance(value, dict):
            for key in self.keys:
                if key not in value:
                    found.append(f"{self.name}: 빠진 칸 {key!r}")
        if self.value_type is not None and isinstance(value, dict):
            for key, entry in sorted(value.items()):
                if isinstance(entry, bool) or not isinstance(entry, self.value_type):
                    found.append(
                        f"{self.name}[{key!r}]: 숫자가 아니다"
                        f" ({type(entry).__name__})")
        return found


@dataclass(frozen=True)
class RecordSpec:
    """리스트 안에 들어가는 기록 하나의 계약.

    Artifact 는 아니다 — 공통 필드도 레지스트리도 없다. `Field(items=...)` 로
    붙여 쓰는 부품이다.
    """

    name: str
    fields: tuple[Field, ...]

    def problems(self, entry) -> list[str]:
        if not isinstance(entry, dict):
            return [f"{self.name} 이 아니다 ({type(entry).__name__})"]
        found: list[str] = []
        for spec_field in self.fields:
            found.extend(spec_field.problems(entry))
        return found


@dataclass(frozen=True)
class Spec:
    """한 Artifact 타입의 계약."""

    artifact_type: str
    schema_version: int
    body: tuple[Field, ...] = field(default_factory=tuple)

    def problems(self, payload: dict) -> list[str]:
        found: list[str] = []
        if not isinstance(payload, dict):
            return [f"artifact 는 dict 여야 한다 ({type(payload).__name__})"]

        for name, expected in COMMON_FIELDS:
            if name not in payload:
                found.append(f"공통 필드 없음: {name}")
            elif not isinstance(payload[name], expected) or isinstance(
                payload[name], bool
            ):
                found.append(
                    f"{name}: {expected.__name__} 가 아니다"
                    f" ({type(payload[name]).__name__})"
                )

        if payload.get("artifact_type") not in (None, self.artifact_type):
            found.append(
                f"artifact_type 불일치: {payload['artifact_type']!r}"
                f" != {self.artifact_type!r}"
            )
        if payload.get("schema_version") != self.schema_version:
            found.append(
                f"schema_version 불일치: {payload.get('schema_version')!r}"
                f" != {self.schema_version}"
            )
        if isinstance(payload.get("artifact_id"), str) and not payload["artifact_id"]:
            found.append("artifact_id 가 비어 있다")

        for spec_field in self.body:
            found.extend(spec_field.problems(payload))
        return found


#: artifact_type -> Spec. 각 contracts 모듈이 import 될 때 채워진다.
REGISTRY: dict[str, Spec] = {}


def register(spec: Spec) -> Spec:
    if spec.artifact_type in REGISTRY:
        raise ArtifactError(f"이미 등록된 artifact_type: {spec.artifact_type}")
    REGISTRY[spec.artifact_type] = spec
    return spec


def spec_for(artifact_type: str) -> Spec:
    try:
        return REGISTRY[artifact_type]
    except KeyError:
        known = ", ".join(sorted(REGISTRY)) or "(없음)"
        raise ArtifactError(
            f"알 수 없는 artifact_type: {artifact_type!r}. 등록된 것: {known}"
        ) from None


def now() -> str:
    return datetime.now(timezone.utc).isoformat(timespec="seconds")


def new(artifact_type: str, project_id: int, **body) -> dict:
    """공통 필드를 채운 Artifact 를 만든다. 검증은 하지 않는다.

    검증을 여기서 하지 않는 이유: 잘못된 것도 **만들 수는 있어야** 테스트가
    게이트를 시험할 수 있다. 막는 자리는 저장과 게이트다.
    """
    spec = spec_for(artifact_type)
    payload = {
        "artifact_id": f"{artifact_type}-{uuid4().hex[:12]}",
        "project_id": project_id,
        "schema_version": spec.schema_version,
        "artifact_type": artifact_type,
        "created_at": now(),
    }
    payload.update(body)
    return payload


def problems(payload: dict) -> list[str]:
    """계약 위반 목록. 빈 목록이면 정상이다."""
    if not isinstance(payload, dict):
        return [f"artifact 는 dict 여야 한다 ({type(payload).__name__})"]
    artifact_type = payload.get("artifact_type")
    if not isinstance(artifact_type, str) or artifact_type not in REGISTRY:
        return [f"알 수 없는 artifact_type: {artifact_type!r}"]
    return REGISTRY[artifact_type].problems(payload)


def check(payload: dict) -> dict:
    """계약을 어기면 ArtifactError. 통과하면 payload 를 그대로 돌려준다."""
    found = problems(payload)
    if found:
        raise ArtifactError(
            "artifact 가 계약을 지키지 않았다:\n" + "\n".join(f"  - {p}" for p in found)
        )
    return payload
