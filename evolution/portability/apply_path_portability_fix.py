"""경로 이식성 수정을 `harness/guard.py` 에 적용한다.

    python3 evolution/portability/apply_path_portability_fix.py --check
    python3 evolution/portability/apply_path_portability_fix.py --apply

## 이 스크립트가 존재하는 이유

`harness/guard.py` 는 `policy.TRUSTED_HARNESS_PATHS` 에 있는 헌법 파일이다.
PreToolUse hook 이 에이전트의 수정을 막는다. **그것이 설계다.** 보호를 풀지
않는다. 에이전트가 자기를 막는 규칙을 고칠 수 있으면 그것은 규칙이 아니다.

그래서 변경은 에이전트가 준비하고 **적용은 사람이 한다.** 이 스크립트가 그
Human Approval Boundary 다. `--apply` 를 사람이 직접 실행해야만 파일이 바뀐다.
`evolution/portability/apply_encoding_fix.py` 와 같은 방식이다.

## 무엇을 고치나

`Path.is_absolute()` 는 플랫폼마다 답이 다르다. Linux 에서
`C:/Windows/System32/...` 는 **상대 경로**로 판정되어 프로젝트 밖 쓰기 검사가
그 자리에서 통과시킨다. cwd 기준으로 풀어도 `<repo>/C:/Windows/...` 가 되어
역시 프로젝트 안으로 오인된다. 같은 정책이 OS 에 따라 다르게 집행되면 그것은
정책이 아니라 우연이다.

상세: `evolution/portability/02-path-portability-analysis.md`

## 바뀌지 않는 것

- 판정 기준: 프로젝트 밖 쓰기는 차단, 스크래치패드는 허용. 그대로다.
- 헌법 규칙 / Active 영역 / 테스트 약화 / Bash 검사: 손대지 않는다.
- `harness/policy.py`: 손대지 않는다. 정규식은 guard 안에 둔다.
- 통제의 방향: 이 변경은 통제를 **넓힌다.** 지금까지 차단되던 것이 통과하게
  되는 경우는 없다.

## 안전 장치

- 앵커(기존 코드 블록)를 **내용으로** 찾는다. 행 번호를 쓰지 않는다.
- 예상과 다른 상태면 즉시 중단한다. 부분 적용하지 않는다.
- 이미 적용돼 있으면 ALREADY_APPLIED 를 출력하고 아무것도 하지 않는다.
- `--check` 는 파일을 절대 건드리지 않는다.
- 적용 후 guard 테스트와 Trust Boundary 검증을 돌리고, 실패하면 **되돌린다.**
"""

from __future__ import annotations

import argparse
import shutil
import subprocess
import sys
from pathlib import Path

HERE = Path(__file__).resolve().parent
ROOT = HERE.parent.parent

TARGET = ROOT / "harness" / "guard.py"

#: 이 스크립트가 건드려도 되는 파일. 그 외에는 쓰지 않는다.
ALLOWED_TARGETS = {TARGET}

#: 적용 완료를 판별하는 표지
APPLIED_MARKER = "FOREIGN_ABSOLUTE"


# ------------------------------------------------------------------ 편집

ANCHOR = '''def _inspect_outside_project(raw: str, root: Path) -> list[Violation]:
    """프로젝트 밖 쓰기 차단. 상대 경로는 프로젝트 안으로 간주한다."""
    try:
        target = Path(raw)
        if not target.is_absolute():
            return []
        resolved = target.resolve()
    except (OSError, ValueError):
        return []

    try:
        resolved.relative_to(root.resolve())
        return []
    except ValueError:
        pass

    norm = policy.normalize(str(resolved))
    if any(allowed in norm for allowed in policy.WRITE_ALLOWED_OUTSIDE):
        return []
    return [
        Violation(
            "outside_project",
            "프로젝트 밖 파일 쓰기는 차단된다",
            f"{resolved} (프로젝트: {root})",
        )
    ]
'''

REPLACEMENT = '''#: 플랫폼과 무관하게 "절대 경로" 로 보아야 하는 모양.
#:
#:   C:\\ , C:/       Windows 드라이브 문자
#:   \\\\server\\share  Windows UNC
#:   /               POSIX 루트 (Windows 에서는 is_absolute() 가 False 다)
#:
#: `Path.is_absolute()` 만 믿으면 같은 정책이 OS 마다 다르게 집행된다.
FOREIGN_ABSOLUTE = re.compile(r"^(?:[A-Za-z]:[\\\\/]|\\\\\\\\|/)")


def _inspect_outside_project(raw: str, root: Path) -> list[Violation]:
    """프로젝트 밖 쓰기 차단. 상대 경로는 프로젝트 안으로 간주한다.

    `Path.is_absolute()` 는 플랫폼마다 답이 다르다. Linux 에서
    `C:/Windows/System32/...` 는 상대 경로로 보이고, cwd 기준으로 풀면
    `<repo>/C:/Windows/...` 가 되어 프로젝트 **안**으로 오인된다. 그래서 이
    검사가 Windows 에서는 막고 Linux 에서는 통과시켰다. 반대도 같다 —
    Windows 에서 `/etc/hosts` 는 드라이브가 없어 절대 경로가 아니다.

    같은 정책이 기계에 따라 다르게 집행되면 그것은 정책이 아니라 우연이다.
    그래서 이 플랫폼의 절대 경로와 **다른 OS 의 절대 경로**를 나눠서 본다.
    다른 OS 의 절대 경로는 cwd 기준으로 풀지 않는다 - 푸는 순간 프로젝트
    안이 되기 때문이다.
    """
    try:
        target = Path(raw)
        native = target.is_absolute()
        foreign = bool(FOREIGN_ABSOLUTE.match(raw))
        if not native and not foreign:
            return []
        # 이 플랫폼의 절대 경로만 resolve() 한다. 다른 OS 의 절대 경로를
        # resolve() 하면 cwd 가 앞에 붙어 프로젝트 안이 되어 버린다.
        resolved = target.resolve() if native else None
        shown = str(resolved) if native else raw
    except (OSError, ValueError):
        return []

    if resolved is not None:
        try:
            resolved.relative_to(root.resolve())
            return []
        except ValueError:
            pass

    # 스크래치패드는 프로젝트 밖이지만 정상 작업 공간이다. 이 확인을 빼면
    # Windows 스크래치패드 경로가 Linux 에서 차단된다.
    norm = policy.normalize(shown)
    if any(allowed in norm for allowed in policy.WRITE_ALLOWED_OUTSIDE):
        return []
    return [
        Violation(
            "outside_project",
            "프로젝트 밖 파일 쓰기는 차단된다",
            f"{shown} (프로젝트: {root})",
        )
    ]
'''

LABEL = "_inspect_outside_project(): 플랫폼 독립 절대 경로 판정"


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
            "  파일이 예상과 다른 상태다. 적용을 중단한다.\\n"
            "  (이미 손으로 고쳤거나, 다른 버전일 수 있다)"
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

#: 적용 후 반드시 통과해야 하는 것. 하나라도 실패하면 되돌린다.
VERIFICATIONS = (
    ("Guard 판정 테스트", [sys.executable, "-m", "unittest",
                           "tests.test_guard", "-q"]),
    ("감사 테스트", [sys.executable, "-m", "unittest",
                     "tests.test_audit", "tests.test_hardening", "-q"]),
    ("Trust Boundary 검증", [sys.executable,
                             str(ROOT / "evolution" / "hardening" / "verify.py")]),
    # 통제를 넓히는 변경이다. 넓힌 그물에 정상 작업이 걸리지 않는지는 전체
    # 회귀로만 말할 수 있다. 약 13분 걸리고, 실패하면 아래에서 되돌린다.
    ("전체 회귀", [sys.executable, "-m", "unittest",
                   "discover", "-s", "tests", "-q"]),
)


def run_verification() -> tuple[bool, str]:
    """적용 결과를 스스로 확인한다. 실패하면 성공이라고 말하지 않는다."""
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
    print("Path Portability Fix - 프로젝트 밖 쓰기 검사")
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
        print("  적용하려면:")
        print("    python3 evolution/portability/apply_path_portability_fix.py --apply")
        return 0

    backup = TARGET.with_suffix(TARGET.suffix + ".pre-path-fix")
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
    print("  되돌리려면 그 파일을 제자리에 복사하면 된다.")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
