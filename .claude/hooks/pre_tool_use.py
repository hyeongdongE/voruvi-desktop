"""PreToolUse hook — Hard Constraint 집행.

판정은 `harness/guard.py` 가 한다. 이 스크립트는 결과를 Claude Code 의 hook
JSON 스키마로 옮기기만 한다.

## 실패 모드는 fail-closed 다

내부 오류가 나면 **차단**한다. 보안 통제가 고장났을 때 조용히 열리면 통제가
아니다. 이 훅이 계속 오류를 내면 모든 편집이 막히므로 즉시 눈에 띈다 —
그것이 의도다. 복구는 사람이 `.claude/hooks/` 를 고치거나
`--settings '{"disableAllHooks": true}'` 로 해제해서 한다.

## 출력 스키마 (Claude Code 2.1.233 확인)

    {"hookSpecificOutput": {"hookEventName": "PreToolUse",
                            "permissionDecision": "deny",
                            "permissionDecisionReason": "..."}}

exit 0 + stdout JSON 으로 판정을 전달한다. 통과시킬 때는 아무것도 출력하지
않는다 — `"allow"` 를 돌려주면 사용자의 permission 확인까지 건너뛰게 되므로
쓰지 않는다.
"""

from __future__ import annotations

import json
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]

#: **append 다 — insert(0) 가 아니다.** 앞에 넣으면 저장소 루트의
#: `dataclasses.py` 가 stdlib 보다 먼저 해석되어 집행 프로세스 안으로 들어온다.
#: 뒤에 붙이면 stdlib 이 이긴다. 대가로 site-packages 의 `harness` 가 로컬보다
#: 앞서므로, `main()` 이 **들여오기 전에** 해석 위치를 확인하고 저장소 밖이면
#: fail-closed 한다.
sys.path.append(str(ROOT))


def deny(reason: str) -> None:
    """판정을 stdout 에 **순수 ASCII JSON** 으로, 한 번에 쓴다.

    Windows 의 기본 텍스트 인코딩은 UTF-8 이 아니라 ANSI 코드페이지다
    (한국어 Windows 는 cp949). 차단 사유에는 U+2014(EM DASH) 처럼 cp949 가
    담지 못하는 문자가 있어서, ensure_ascii=False 로 쓰면 인코딩 단계에서
    UnicodeEncodeError 가 났다. json.dump 는 조각으로 흘려 쓰기 때문에 이미
    나간 앞부분이 stdout 에 남고 훅은 exit 1 로 죽는다. Claude Code 는 깨진
    JSON 을 읽지 못하고 차단이 그대로 사라진다. fail-closed 여야 할 통제가
    인코딩 하나로 fail-open 이 되는 것이다.

    ensure_ascii=True 면 결과가 순수 ASCII 라서 cp949 / utf-8 / ascii 어디서든
    같은 바이트로 나간다. 비 ASCII 문자는 JSON 표준 이스케이프가 되고 수신 측
    파서가 원래 문자열로 정확히 복원한다. 사유는 한 글자도 잃지 않는다.
    PYTHONUTF8 같은 환경변수에 기대지 않는다.

    직렬화를 먼저 끝내고 한 번에 쓴다. 부분 출력이 남을 여지를 없앤다.
    """
    document = json.dumps(
        {
            "hookSpecificOutput": {
                "hookEventName": "PreToolUse",
                "permissionDecision": "deny",
                "permissionDecisionReason": reason,
            }
        },
        ensure_ascii=True,
    )
    sys.stdout.write(document + "\n")
    sys.stdout.flush()
    sys.exit(0)


def main() -> int:
    try:
        raw = sys.stdin.read()
    except Exception:
        return 0
    if not raw.strip():
        return 0

    try:
        payload = json.loads(raw)
    except (json.JSONDecodeError, ValueError):
        # 입력을 해석할 수 없으면 판단 근거가 없다. 통과시키되 조용히 끝낸다.
        return 0

    try:
        # 신뢰하는 harness 인지 **들여오기 전에** 확인한다. find_spec 은 모듈을
        # 실행하지 않으므로 저장소 밖 코드가 이 프로세스에서 돌지 않는다.
        import importlib.util

        _here = (ROOT / "harness").resolve()
        _spec = importlib.util.find_spec("harness")
        _origin = (Path(_spec.origin).resolve().parent
                   if _spec and _spec.origin else None)
        if _origin != _here:
            raise RuntimeError(f"harness 가 저장소 밖에서 해석된다: {_origin}")

        from harness import guard

        if Path(guard.__file__).resolve().parent != _here:
            raise RuntimeError(f"guard 가 저장소 밖에서 왔다: {guard.__file__}")

        violations = guard.inspect(
            payload.get("tool_name", ""), payload.get("tool_input") or {}, ROOT
        )
    except Exception as exc:
        deny(
            "하네스 guard 가 판정에 실패했다. 안전을 위해 차단한다 "
            f"(fail-closed).\n  오류: {type(exc).__name__}: {exc}\n"
            "  사람이 .claude/hooks/pre_tool_use.py 와 harness/guard.py 를 확인해야 한다."
        )
        return 0  # deny() 가 exit 한다

    if violations:
        deny(guard.deny_reason(violations))
    return 0


if __name__ == "__main__":
    sys.exit(main())
