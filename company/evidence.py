"""근거 충분성 — 적혀 있는 것과 뒷받침되는 것을 가른다.

## 왜 계약과 따로인가

`company/contracts/` 는 **모양**을 본다. "Claim 기록에 다섯 칸이 있는가."
여기서 보는 것은 **내용**이다. "그 근거가 실제로 무언가를 가리키는가."

모양만 보면 이런 것이 통과한다.

    {"claim": "사람들이 이걸 원한다", "evidence": [], "source": "model",
     "confidence": 0.95, "assumption": ""}

다섯 칸이 다 있고 타입도 맞다. 그런데 아무것도 관측하지 않았다.
`confidence` 만 높다. **이것이 통과하면 게이트는 자기 서명이다.**

## 판정 규칙

주장이 뒷받침된다(supported)는 것은 두 가지가 모두 참일 때다.

1. `evidence` 에 빈 문자열이 아닌 항목이 하나 이상 있다
2. `source` 가 모델 자신이 아니다

`confidence` 는 **판정에 쓰지 않는다.** 기록될 뿐이다. 스스로 매긴 숫자로
문을 열 수 있으면 그 문은 잠겨 있지 않다.

`assumption` 도 판정에 쓰지 않는다. 가정을 적었다는 것은 정직한 것이지
근거가 생긴 것이 아니다.
"""

from __future__ import annotations

#: 모델이 스스로 만들어 낸 것을 가리키는 출처. 근거로 치지 않는다.
#: 외부에서 관측된 것만 근거다.
MODEL_ORIGINS = frozenset({
    "model", "llm", "assistant", "ai",
    "assumption", "guess", "prior", "self",
    "", "unknown", "n/a",
})


def is_model_origin(source: str) -> bool:
    return str(source).strip().lower() in MODEL_ORIGINS


def observations(record: dict) -> list[str]:
    """실제로 무언가를 가리키는 근거 항목만."""
    raw = record.get("evidence")
    if not isinstance(raw, list):
        return []
    return [item for item in raw if isinstance(item, str) and item.strip()]


def is_supported(record: dict) -> bool:
    """이 주장이 외부 관측으로 뒷받침되는가."""
    if not isinstance(record, dict):
        return False
    return bool(observations(record)) and not is_model_origin(record.get("source", ""))


def unsupported(records: list) -> list[str]:
    """뒷받침되지 않는 주장들. 왜 그런지까지 적어 돌려준다."""
    found: list[str] = []
    for index, record in enumerate(records or []):
        if not isinstance(record, dict):
            found.append(f"[{index}] Claim 기록이 아니다")
            continue
        if is_supported(record):
            continue
        text = str(record.get("claim", ""))[:40]
        if not observations(record):
            why = "근거가 비어 있다"
        else:
            why = f"출처가 모델 자신이다 ({record.get('source')!r})"
        found.append(f"[{index}] {text!r}: {why}")
    return found


def problems(records: list, label: str, minimum: int = 1) -> list[str]:
    """근거 목록이 판정에 쓰일 만한지. 빈 목록이면 그것부터 문제다."""
    if not isinstance(records, list) or len(records) < minimum:
        return [f"{label}: 근거가 {minimum}건 이상 있어야 한다 (지금 {len(records or [])}건)"]
    return [f"{label}{why}" for why in unsupported(records)]
