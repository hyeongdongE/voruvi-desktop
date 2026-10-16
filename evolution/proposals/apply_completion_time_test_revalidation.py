"""완료 시점 test 재검증을 `harness/validate.py` 에 적용한다. (C안)

    python3 evolution/proposals/apply_completion_time_test_revalidation.py --check
    python3 evolution/proposals/apply_completion_time_test_revalidation.py --apply

## 이 스크립트가 존재하는 이유

`harness/validate.py` 는 `policy.TRUSTED_HARNESS_PATHS` 에 있는 헌법 파일이다.
PreToolUse hook 이 에이전트의 수정을 막는다. **그것이 설계다.**

그래서 변경은 에이전트가 준비하고 **적용은 사람이 한다.**
`evolution/portability/apply_path_portability_fix.py` 와 같은 방식이다.

## 무엇을 고치나

`collect()` 는 build 와 regression 만 실행한다. test 는 `harness test run` 만이
만들 수 있고 그것은 VERIFYING 에서만 돈다. 그래서 REVIEWING 에서 지문이 바뀌면
**test 근거만 다시 세울 길이 없다** — build/regression 은 `complete` 가 스스로
다시 돌리는데 test 만 그러지 못하는 비대칭이다.

이 변경은 그 비대칭을 없앤다. test 를 build/regression 과 **같은 방식으로**
완료 시점에 재검증한다.

## 무엇이 바뀌지 않나

- `harness/gate.py` 를 손대지 않는다. 완료는 여전히 현재 지문의 test + review
  통과 기록을 요구한다.
- `harness/fingerprint.py` 를 손대지 않는다. 무엇이 근거를 무효화하는지 그대로다.
- `harness/states.py` 를 손대지 않는다. **새 상태 전이를 만들지 않는다.**
- `CHECKS` / `CHECK_KIND` / `BLOCKING_SEVERITIES` 를 손대지 않는다.
- `evaluate()` 를 손대지 않는다. 여전히 아무것도 실행하지 않는 순수 조회다.
- attempts 회계를 건드리지 않는다. 증거 재생성은 상태 전이가 아니므로
  구현 시도 횟수와 **분리된다.**

## 왜 게이트가 약해지지 않나

REVIEWING 에 들어오려면 `cmd_test_run` 이 실제로 통과해야 한다
(`VERIFYING -> REVIEWING` 은 그 경로뿐이다). 그러므로 이 변경은 "테스트를 한
번도 통과하지 않은 task" 를 완료시키지 않는다.

그리고 코드가 바뀌면 **review 근거도 함께 무효**가 된다 - `evaluate()` 의
acceptance 검사가 현재 지문의 review 를 요구한다. 따라서 이 변경으로
"코드를 고치고 재리뷰 없이 완료하는" 경로는 생기지 않는다. test 를 다시 돌려
통과하더라도 acceptance 에서 막힌다.

## 안전 장치

- 앵커를 **내용으로** 찾는다. 행 번호를 쓰지 않는다.
- 예상과 다르면 즉시 중단한다. 부분 적용하지 않는다.
- 이미 적용돼 있으면 ALREADY_APPLIED 를 출력하고 아무것도 하지 않는다.
- `--check` 는 파일을 절대 건드리지 않는다.
- 적용 후 validate/gate/loop 테스트와 Trust Boundary 검증, 전체 회귀를 돌리고
  실패하면 **되돌린다.**
"""

from __future__ import annotations

import argparse
import shutil
import subprocess
import sys
from pathlib import Path

HERE = Path(__file__).resolve().parent
ROOT = HERE.parent.parent

TARGET = ROOT / "harness" / "validate.py"

#: 이 스크립트가 건드려도 되는 파일. 그 외에는 쓰지 않는다.
ALLOWED_TARGETS = {TARGET}

#: 적용 완료를 판별하는 표지
APPLIED_MARKER = '("test", tasks.test_command(task))'


# ------------------------------------------------------------------ 편집

ANCHOR = '''    """build 와 regression 을 실제로 실행하고 결과를 기록한다.

    tests 는 `harness test run` 이, acceptance 는 reviewer 가 이미 기록한다.
    여기서는 그 둘로 덮이지 않는 두 가지만 돌린다.
    """
    task = tasks.resolve_task(conn, task_id)
    validation = tasks.validation(task)
    results: list[Check] = []

    for kind, command in (
        ("build", validation.get("build_command") or db.DEFAULT_BUILD_COMMAND),
        (
            "regression",
            validation.get("regression_command") or db.DEFAULT_REGRESSION_COMMAND,
        ),
    ):
'''

REPLACEMENT = '''    """build / test / regression 을 실제로 실행하고 결과를 기록한다.

    acceptance 는 reviewer 가 기록한다. 여기서 돌리는 것은 **명령으로 확인할 수
    있는 셋** 이다.

    ## test 가 여기 있는 이유

    예전에는 build 와 regression 만 돌렸다. test 는 `harness test run` 이
    만들고 그것은 VERIFYING 에서만 돈다는 것이 이유였다.

    그런데 지문은 ignore 되지 않은 추적 파일 전부의 내용 해시다. 문서를
    고치거나 같은 워크트리에서 다른 작업이 파일을 만들기만 해도 지문이 바뀌고,
    REVIEWING 중인 task 의 test 근거가 그 순간 STALE 이 된다. REVIEWING 에서
    VERIFYING 으로 돌아가는 길은 없으므로, 남는 수단은 **있지도 않은 결함으로
    반려하는 것** 뿐이었다. 근거 없는 반려는 CLI 가 거부하는 바로 그것이다.

    build 와 regression 은 이 함수가 다시 돌려서 스스로 치유되는데 test 만
    그러지 못한 것은 규칙이 아니라 비대칭이었다. 그래서 셋을 같게 만든다.

    **게이트는 넓어지지 않는다.** REVIEWING 에 들어오려면 `harness test run`
    이 실제로 통과해야 하고(그 전이의 유일한 경로다), 코드가 바뀌면 review
    근거도 함께 무효가 되어 `evaluate()` 의 acceptance 검사가 막는다. 즉
    "테스트를 통과한 적 없는 구현" 도, "고친 뒤 재리뷰하지 않은 구현" 도
    이 변경으로 완료되지 않는다.

    명령은 task 가 소유한 것만 쓴다 - `tasks.test_command()` 가 그 유일한
    출처다. 여기서 임의의 명령을 받지 않는다.
    """
    task = tasks.resolve_task(conn, task_id)
    validation = tasks.validation(task)
    results: list[Check] = []

    for kind, command in (
        ("build", validation.get("build_command") or db.DEFAULT_BUILD_COMMAND),
        ("test", tasks.test_command(task)),
        (
            "regression",
            validation.get("regression_command") or db.DEFAULT_REGRESSION_COMMAND,
        ),
    ):
'''

LABEL = "collect(): build/regression 에 더해 test 도 완료 시점에 재검증"


# ------------------------------------------------------------------ 검사

class Abort(RuntimeError):
    """예상과 다른 상태. 부분 적용하지 않는다."""


def plan() -> str | None:
    """적용 후 내용을 만든다. 파일을 쓰지 않는다. 이미 적용됐으면 None."""
    if TARGET not in ALLOWED_TARGETS:
        raise Abort(f"이 스크립트가 건드릴 수 없는 파일이다: {TARGET}")
    if not TARGET.is_file():
        raise Abort(f"파일이 없다: {TARGET}")

    text = TARGET.read_text(encoding="utf-8")
    if APPLIED_MARKER in text:
        return None

    count = text.count(ANCHOR)
    if count == 0:
        raise Abort(
            f"{TARGET.name}: 앵커를 찾을 수 없다 - {LABEL}\\n"
            "  파일이 예상과 다른 상태다. 적용을 중단한다."
        )
    if count > 1:
        raise Abort(
            f"{TARGET.name}: 앵커가 {count}곳에서 발견됐다 - {LABEL}\\n"
            "  어디를 바꿔야 할지 확정할 수 없다. 적용을 중단한다."
        )

    after = text.replace(ANCHOR, REPLACEMENT, 1)
    try:
        compile(after, str(TARGET), "exec")
    except SyntaxError as exc:
        raise Abort(f"{TARGET.name}: 적용하면 문법 오류가 난다 - {exc}") from exc
    return after


# ------------------------------------------------------------------ 검증

VERIFICATIONS = (
    ("완료 검증 테스트", [sys.executable, "-m", "unittest",
                          "tests.test_validate", "tests.test_gate",
                          "tests.test_loop", "-q"]),
    ("감사 / 하드닝 테스트", [sys.executable, "-m", "unittest",
                              "tests.test_audit", "tests.test_hardening", "-q"]),
    ("Trust Boundary 검증", [sys.executable,
                             str(ROOT / "evolution" / "hardening" / "verify.py")]),
    ("전체 회귀", [sys.executable, "-m", "unittest",
                   "discover", "-s", "tests", "-q"]),
)


def run_verification() -> tuple[bool, str]:
    chunks: list[str] = []
    ok = True
    for label, argv in VERIFICATIONS:
        proc = subprocess.run(argv, cwd=str(ROOT), capture_output=True)
        output = (proc.stdout + proc.stderr).decode("utf-8", "backslashreplace")
        verdict = "OK" if proc.returncode == 0 else "FAILED"
        chunks.append(f"[{verdict}] {label}\\n{output.strip()}")
        ok = ok and proc.returncode == 0
    return ok, "\\n\\n".join(chunks)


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

    reconfigure = getattr(sys.stdout, "reconfigure", None)
    if reconfigure is not None:
        try:
            reconfigure(errors="backslashreplace")
        except (ValueError, OSError):
            pass

    print("=" * 72)
    print("Completion-time Test Revalidation (C안)")
    print("=" * 72)
    print(f"대상: {TARGET.relative_to(ROOT)}")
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

    before = TARGET.read_text(encoding="utf-8")
    print(f"[적용 가능] {TARGET.relative_to(ROOT)}: "
          f"{len(before.splitlines())}행 -> {len(after.splitlines())}행")
    print(f"    - {LABEL}")

    if args.check:
        print()
        print("CHECK_OK - 적용 가능하다. 파일은 바꾸지 않았다.")
        print("  동반 변경(harness/cli.py)은 헌법 파일이 아니므로 harness loop 로")
        print("  적용한다. 상세: evolution/proposals/ACP-0002-completion-time-revalidation.md")
        return 0

    backup = TARGET.with_suffix(TARGET.suffix + ".pre-revalidation-fix")
    try:
        shutil.copy2(TARGET, backup)
        TARGET.write_text(after, encoding="utf-8")
    except OSError as exc:
        print(f"쓰기 실패: {exc}")
        if backup.exists():
            shutil.copy2(backup, TARGET)
            backup.unlink(missing_ok=True)
        return 2
    print(f"[적용됨]   {TARGET.relative_to(ROOT)}  (백업: {backup.name})")

    print()
    print("-" * 72)
    print("검증")
    print("-" * 72)
    ok, output = run_verification()
    print(output)
    print()

    if not ok:
        print("VERIFICATION_FAILED - 적용을 되돌린다.")
        shutil.copy2(backup, TARGET)
        backup.unlink(missing_ok=True)
        print(f"  되돌림: {TARGET.relative_to(ROOT)}")
        print("  파일은 적용 전 상태다. 성공이라고 보고하지 않는다.")
        return 1

    print("APPLIED_OK")
    print(f"  백업이 남아 있다: {backup.relative_to(ROOT)}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
