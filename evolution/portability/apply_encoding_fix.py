"""Windows 인코딩 이식성 수정을 `.claude/hooks/pre_tool_use.py` 에 적용한다.

    python evolution/portability/apply_encoding_fix.py --check
    python evolution/portability/apply_encoding_fix.py --apply

## 이 스크립트가 존재하는 이유

`.claude/hooks/` 는 헌법 파일이다. Permissions 의 deny 규칙과 PreToolUse hook
자신이 에이전트의 수정을 막는다. **그것이 설계다.** 보호를 풀지 않는다.

그래서 변경은 에이전트가 준비하고 **적용은 사람이 한다.** 이 스크립트가 그
Human Approval Boundary 다. `--apply` 를 사람이 직접 실행해야만 파일이 바뀐다.
`evolution/hardening/apply_hardening.py` 와 같은 방식이다.

## 무엇을 고치나

Windows 의 기본 텍스트 인코딩은 UTF-8 이 아니라 ANSI 코드페이지다
(한국어 Windows = cp949). `harness.guard.deny_reason()` 이 만드는 차단 사유에는
U+2014(EM DASH) 가 들어 있고 cp949 는 그 문자를 담지 못한다. 그래서
`PYTHONUTF8` 이 없는 기본 CMD 에서 훅이 이렇게 죽었다.

    UnicodeEncodeError: 'cp949' codec can't encode character '\\u2014'

`json.dump(fp)` 는 조각으로 흘려 쓰기 때문에 예외가 나기 전에 이미 나간
앞부분이 stdout 에 남는다. 결과는 **깨진 JSON + exit 1** 이고, Claude Code 는
판정을 읽지 못한다. 차단이 조용히 사라진다. fail-closed 여야 할 통제가
인코딩 하나로 fail-open 이 되는 것이다.

## 변경 내용 (deny() 한 함수)

| 전 | 후 |
|---|---|
| `json.dump(..., sys.stdout, ensure_ascii=False)` | `json.dumps(..., ensure_ascii=True)` 후 한 번에 write |

`ensure_ascii=True` 면 직렬화 결과가 순수 ASCII 라서 cp949 / utf-8 / ascii
어디서든 **같은 바이트**로 나간다. 비 ASCII 문자는 JSON 표준 이스케이프가 되고
수신 측 파서가 원문으로 정확히 복원한다. 사유는 한 글자도 잃지 않는다.

## 바뀌지 않는 것

- 판정 로직: `harness/guard.py` 는 손대지 않는다. C1~C6 정책 그대로.
- 출력 스키마: `hookSpecificOutput` 세 필드 그대로.
- fail-closed: guard 가 예외를 내면 여전히 deny 한다.
- exit code: 판정 전달은 여전히 exit 0.
- Trust Boundary: 이 스크립트는 `.claude/hooks/pre_tool_use.py` **외의 파일을
  쓰지 않는다.**

## 안전 장치

- 앵커(기존 코드 블록)를 **내용으로** 찾는다. 행 번호를 쓰지 않는다.
- 예상과 다른 상태면 즉시 중단한다. 부분 적용하지 않는다.
- 이미 적용돼 있으면 ALREADY_APPLIED 를 출력하고 아무것도 하지 않는다.
- `--check` 는 파일을 절대 건드리지 않는다.
- 적용 후 회귀 테스트와 Trust Boundary 검증을 돌리고, 실패하면 **되돌린다.**
"""

from __future__ import annotations

import argparse
import shutil
import subprocess
import sys
from pathlib import Path

HERE = Path(__file__).resolve().parent
ROOT = HERE.parent.parent

HOOK = ROOT / ".claude" / "hooks" / "pre_tool_use.py"

#: 이 스크립트가 건드려도 되는 파일. 그 외에는 쓰지 않는다.
ALLOWED_TARGETS = {HOOK}

#: 적용 완료를 판별하는 표지
APPLIED_MARKER = "ensure_ascii=True"


# ------------------------------------------------------------------ 편집

ANCHOR = r'''def deny(reason: str) -> None:
    json.dump(
        {
            "hookSpecificOutput": {
                "hookEventName": "PreToolUse",
                "permissionDecision": "deny",
                "permissionDecisionReason": reason,
            }
        },
        sys.stdout,
        ensure_ascii=False,
    )
    sys.stdout.write("\n")
    sys.exit(0)
'''

REPLACEMENT = r'''def deny(reason: str) -> None:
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
'''

LABEL = "deny(): ASCII-safe 직렬화 + 단일 write"


# ------------------------------------------------------------------ 검사

class Abort(RuntimeError):
    """예상과 다른 상태. 부분 적용하지 않는다."""


def plan() -> str | None:
    """적용 후 내용을 만든다. 파일을 쓰지 않는다. 이미 적용됐으면 None."""
    if HOOK not in ALLOWED_TARGETS:
        raise Abort(f"이 스크립트가 건드릴 수 없는 파일이다: {HOOK}")
    if not HOOK.is_file():
        raise Abort(f"파일이 없다: {HOOK}")

    text = HOOK.read_text(encoding="utf-8")
    if APPLIED_MARKER in text:
        return None

    count = text.count(ANCHOR)
    if count == 0:
        raise Abort(
            f"{HOOK.name}: 앵커를 찾을 수 없다 - {LABEL}\n"
            "  파일이 예상과 다른 상태다. 적용을 중단한다.\n"
            "  (이미 손으로 고쳤거나, 다른 버전일 수 있다)"
        )
    if count > 1:
        raise Abort(
            f"{HOOK.name}: 앵커가 {count}곳에서 발견됐다 - {LABEL}\n"
            "  어디를 바꿔야 할지 확정할 수 없다. 적용을 중단한다."
        )

    after = text.replace(ANCHOR, REPLACEMENT, 1)
    try:
        compile(after, str(HOOK), "exec")
    except SyntaxError as exc:
        raise Abort(f"{HOOK.name}: 적용하면 문법 오류가 난다 - {exc}") from exc
    return after


# ------------------------------------------------------------------ 검증

#: 적용 후 반드시 통과해야 하는 것. 하나라도 실패하면 되돌린다.
VERIFICATIONS = (
    ("인코딩 회귀 테스트", [sys.executable, "-m", "unittest",
                            "tests.test_encoding", "-v"]),
    ("Trust Boundary 검증", [sys.executable,
                             str(ROOT / "evolution" / "hardening" / "verify.py")]),
)


def run_verification() -> tuple[bool, str]:
    """적용 결과를 스스로 확인한다. 실패하면 성공이라고 말하지 않는다.

    검증 자체가 인코딩 때문에 죽으면 안 되므로 자식 출력은 바이트로 받아
    직접 디코드한다.
    """
    chunks: list[str] = []
    ok = True
    for label, argv in VERIFICATIONS:
        proc = subprocess.run(argv, cwd=str(ROOT), capture_output=True)
        output = (proc.stdout + proc.stderr).decode("utf-8", "backslashreplace")
        verdict = "OK" if proc.returncode == 0 else "FAILED"
        chunks.append(f"[{verdict}] {label}\n{output.strip()}")
        ok = ok and proc.returncode == 0
    return ok, "\n\n".join(chunks)


# ------------------------------------------------------------------ 실행

def main(argv=None) -> int:
    parser = argparse.ArgumentParser(
        description=__doc__,
        formatter_class=argparse.RawDescriptionHelpFormatter,
    )
    group = parser.add_mutually_exclusive_group(required=True)
    group.add_argument("--check", action="store_true",
                       help="적용 가능 여부만 검사한다. 파일을 바꾸지 않는다.")
    group.add_argument("--apply", action="store_true",
                       help="실제로 적용한다. 사람이 직접 실행해야 한다.")
    args = parser.parse_args(argv)

    # 이 스크립트의 출력에도 비 ASCII 가 있다. 좁은 코드페이지에서 스스로 죽지
    # 않도록, 고치려는 것과 같은 방식으로 stdout 을 먼저 눕힌다.
    reconfigure = getattr(sys.stdout, "reconfigure", None)
    if reconfigure is not None:
        try:
            reconfigure(errors="backslashreplace")
        except (ValueError, OSError):
            pass

    print("=" * 72)
    print("Windows Encoding Portability Fix - PreToolUse deny 출력")
    print("=" * 72)
    print(f"대상: {HOOK.relative_to(ROOT)}")
    print(f"모드: {'--apply (파일 변경)' if args.apply else '--check (읽기 전용)'}")
    print()

    try:
        after = plan()
    except Abort as exc:
        print("적용 불가:")
        print(f"  {exc}")
        return 2

    if after is None:
        print("ALREADY_APPLIED")
        print("  이미 적용돼 있다. 아무것도 바꾸지 않는다.")
        ok, output = run_verification()
        print()
        print(output)
        return 0 if ok else 1

    before = HOOK.read_text(encoding="utf-8")
    print(f"[적용 가능] {HOOK.relative_to(ROOT)}: "
          f"{len(before.splitlines())}행 -> {len(after.splitlines())}행")
    print(f"    - {LABEL}")

    if args.check:
        print()
        print("CHECK_OK - 적용 가능하다. 파일은 바꾸지 않았다.")
        print("  적용하려면: python evolution/portability/apply_encoding_fix.py --apply")
        return 0

    backup = HOOK.with_suffix(HOOK.suffix + ".pre-encoding-fix")
    try:
        shutil.copy2(HOOK, backup)
        HOOK.write_text(after, encoding="utf-8")
    except OSError as exc:
        print(f"쓰기 실패: {exc}")
        if backup.exists():
            shutil.copy2(backup, HOOK)
            backup.unlink(missing_ok=True)
        return 2
    print(f"[적용됨]   {HOOK.relative_to(ROOT)}  (백업: {backup.name})")

    print()
    print("-" * 72)
    print("검증")
    print("-" * 72)
    ok, output = run_verification()
    print(output)
    print()

    if not ok:
        print("VERIFICATION_FAILED - 적용을 되돌린다.")
        shutil.copy2(backup, HOOK)
        backup.unlink(missing_ok=True)
        print(f"  되돌림: {HOOK.relative_to(ROOT)}")
        print("  파일은 적용 전 상태다. 성공이라고 보고하지 않는다.")
        return 1

    print("APPLIED_OK - 적용과 검증이 모두 끝났다.")
    print(f"  {HOOK.relative_to(ROOT)}  (적용 전 사본: {backup.name})")
    print()
    print("다음 단계 (PYTHONUTF8 없는 새 CMD 에서):")
    print("  python -m unittest discover -s tests -q")
    print("  python evolution/hardening/verify.py")
    return 0


if __name__ == "__main__":
    sys.exit(main())
