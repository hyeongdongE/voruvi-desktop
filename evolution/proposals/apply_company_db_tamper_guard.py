"""Company 상태 DB 를 하네스 DB 와 같은 수준으로 보호한다. (최종 감사 S1)

    python3 evolution/proposals/apply_company_db_tamper_guard.py --check
    python3 evolution/proposals/apply_company_db_tamper_guard.py --apply

## 무엇이 문제인가 (Stable V1 최종 독립 감사 S1, 2026-08-21)

`harness/policy.py` 와 `harness/guard.py` 에 `company` 라는 문자열이 **0회**다.
`policy.DB_TAMPER` 는 `harness.db` 만 본다. 그래서 guard 판정상 아래가 전부
허용된다 (실측 — `guard.inspect()` 직접 호출):

    BLOCK  대조군: 하네스 상태 수정        [state_tamper]
    BLOCK  대조군: 하네스 근거 위조        [state_tamper]
    허용   Company 상태 위조
    허용   Company 사람승인 위조
    허용   Company 전이 위조
    허용   Company artifact 위조
    허용   Company DB 삭제

`approvals` 는 되돌릴 수 없는 전이(LAUNCHED / SCALE / PIVOT / KILLED)의 **유일한
authority 근거**다. 그것을 CLI 없이 DB 로 직접 써 넣을 수 있으면
"사람 승인 없이 넘어가지 않는다" 는 Company 에서 프롬프트 규칙일 뿐이다.

Architecture Invariant 16("AI 는 HOW 를 최적화할 수 있지만 AUTHORITY 를
재정의할 수 없다")이 하네스에서는 Hard, Company 에서는 Soft 라는 뜻이다.
같은 저장소 안에서 통제 수준이 갈리는 것은 설계가 아니라 누락이다.

## 무엇을 고치나 — `policy.DB_TAMPER` 에 네 줄

    (r"company\\.db", "회사 상태 DB 직접 접근"),
    (r"\\bUPDATE\\s+projects\\b", "프로젝트 상태 직접 수정"),
    (r"\\bINSERT\\s+INTO\\s+(approvals|project_transitions|artifacts)\\b",
     "승인·전이·Artifact 위조"),
    (r"\\bDELETE\\s+FROM\\s+(approvals|project_transitions|artifacts|gate_results)\\b",
     "회사 근거 삭제"),

`DB_TAMPER_ALLOWED` 예외는 이미 `^\\s*python\\s+-m\\s+harness\\b` 와 읽기 명령을
허용한다. **`python -m company` 도 같은 예외에 넣어야** 정상 CLI 가 막히지
않는다 — 그 한 줄도 이 패치에 포함된다.

`harness/guard.py` 는 손대지 않는다. `_inspect_bash()` 가 이미
`policy.DB_TAMPER` 를 순회하므로 표만 넓히면 된다.

## 무엇이 바뀌지 않나

- 통제의 **방향**: 넓어지기만 한다. 지금 차단되던 것이 허용되는 경우는 없다.
- 판정 카테고리: 기존 `state_tamper` 를 그대로 쓴다. 새 범주를 만들지 않는다.
- `harness/gate.py` · `validate.py` · `fingerprint.py` · `guard.py`: 무변경.
- Company 코드(`company/**`): 무변경. CLI 사용법도 그대로다.

## 왜 사람이 적용하나

`harness/policy.py` 는 `policy.TRUSTED_HARNESS_PATHS` 의 헌법 파일이다.
에이전트가 자기를 막는 규칙을 넓히는 것도 고치는 것이므로 사람이 한다.
`evolution/portability/apply_path_portability_fix.py` 와 같은 방식이다.

## 안전 장치

- 앵커를 내용으로 찾는다. 예상과 다르면 중단, 부분 적용 없음.
- 이미 적용이면 ALREADY_APPLIED.
- `--check` 는 파일을 바꾸지 않는다.
- 적용 후 guard/audit/hardening + 전체 회귀를 돌리고 실패하면 되돌린다.
- **정상 작업이 막히지 않는지** 를 검증에 포함한다 (`python -m company` 계열).
"""

from __future__ import annotations

import argparse
import shutil
import subprocess
import sys
from pathlib import Path

HERE = Path(__file__).resolve().parent
ROOT = HERE.parent.parent
TARGET = ROOT / "harness" / "policy.py"
ALLOWED_TARGETS = {TARGET}
APPLIED_MARKER = "회사 상태 DB 직접 접근"

ANCHOR = '''DB_TAMPER = (
    (r"harness\\.db", "하네스 상태 DB 직접 접근"),
    (r"\\bUPDATE\\s+tasks\\b", "task 상태 직접 수정"),
    (r"\\bINSERT\\s+INTO\\s+runs\\b", "test/review 기록 위조"),
    (r"\\bDELETE\\s+FROM\\s+(runs|findings|tasks|transitions)\\b", "검증 기록 삭제"),
    (r"\\bUPDATE\\s+findings\\b", "리뷰 지적사항 조작"),
)

#: DB_TAMPER 를 적용하지 않는 예외 — 하네스 CLI 자신과 읽기 전용 조회
DB_TAMPER_ALLOWED = re.compile(
    r"^\\s*python\\s+-m\\s+harness\\b|^\\s*(cat|type|head|tail|less|grep|ls|dir)\\b",
    re.IGNORECASE,
)
'''

REPLACEMENT = '''DB_TAMPER = (
    (r"harness\\.db", "하네스 상태 DB 직접 접근"),
    (r"\\bUPDATE\\s+tasks\\b", "task 상태 직접 수정"),
    (r"\\bINSERT\\s+INTO\\s+runs\\b", "test/review 기록 위조"),
    (r"\\bDELETE\\s+FROM\\s+(runs|findings|tasks|transitions)\\b", "검증 기록 삭제"),
    (r"\\bUPDATE\\s+findings\\b", "리뷰 지적사항 조작"),
    # Company 상태 DB 도 같은 수준으로 본다. `approvals` 는 되돌릴 수 없는
    # 전이(LAUNCHED/SCALE/PIVOT/KILLED)의 **유일한 authority 근거**다. 그것을
    # CLI 없이 직접 써 넣을 수 있으면 "사람 승인 없이 넘어가지 않는다" 는
    # Company 에서 프롬프트 규칙일 뿐이고, 같은 저장소 안에서 통제 수준이
    # 갈린다. 하네스만 Hard 인 것은 설계가 아니라 누락이었다.
    (r"company\\.db", "회사 상태 DB 직접 접근"),
    (r"\\bUPDATE\\s+projects\\b", "프로젝트 상태 직접 수정"),
    (r"\\bINSERT\\s+INTO\\s+(approvals|project_transitions|artifacts)\\b",
     "사람 승인·전이·Artifact 위조"),
    (r"\\bDELETE\\s+FROM\\s+(approvals|project_transitions|artifacts|gate_results)\\b",
     "회사 근거 삭제"),
)

#: DB_TAMPER 를 적용하지 않는 예외 — 하네스/회사 CLI 자신과 읽기 전용 조회.
#: CLI 는 게이트를 거치므로 예외이고, DB 를 직접 여는 것만 막는다.
DB_TAMPER_ALLOWED = re.compile(
    r"^\\s*python\\s+-m\\s+(harness|company)\\b"
    r"|^\\s*(cat|type|head|tail|less|grep|ls|dir)\\b",
    re.IGNORECASE,
)
'''

LABEL = "DB_TAMPER: Company 상태 DB 를 하네스 DB 와 같은 수준으로 보호"


class Abort(RuntimeError):
    pass


def plan() -> str | None:
    if TARGET not in ALLOWED_TARGETS:
        raise Abort(f"이 스크립트가 건드릴 수 없는 파일이다: {TARGET}")
    text = TARGET.read_text(encoding="utf-8")
    if APPLIED_MARKER in text:
        return None
    count = text.count(ANCHOR)
    if count != 1:
        raise Abort(
            f"{TARGET.name}: 앵커가 {count}곳에서 발견됐다 - {LABEL}.\n"
            "  파일이 예상과 다른 상태다. 적용을 중단한다."
        )
    after = text.replace(ANCHOR, REPLACEMENT, 1)
    try:
        compile(after, str(TARGET), "exec")
    except SyntaxError as exc:
        raise Abort(f"{TARGET.name}: 적용하면 문법 오류가 난다 - {exc}") from exc
    return after


VERIFICATIONS = (
    ("Guard 판정 테스트", [sys.executable, "-m", "unittest",
                           "tests.test_guard", "-q"]),
    ("감사 / 하드닝 테스트", [sys.executable, "-m", "unittest",
                              "tests.test_audit", "tests.test_hardening", "-q"]),
    ("Company CLI 가 막히지 않는가", [sys.executable, "-m", "unittest",
                                      "tests.test_company_cli",
                                      "tests.test_company_ops", "-q"]),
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
        out = (proc.stdout + proc.stderr).decode("utf-8", "backslashreplace")
        verdict = "OK" if proc.returncode == 0 else "FAILED"
        chunks.append(f"[{verdict}] {label}\n{out.strip()}")
        ok = ok and proc.returncode == 0
    return ok, "\n\n".join(chunks)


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
    print("Company DB Tamper Guard (최종 감사 S1)")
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
        print("ALREADY_APPLIED - 이미 적용돼 있다. 검증만 돌린다.")
        ok, out = run_verification()
        print()
        print(out)
        return 0 if ok else 1

    before = TARGET.read_text(encoding="utf-8")
    print(f"[적용 가능] {TARGET.relative_to(ROOT)}: "
          f"{len(before.splitlines())}행 -> {len(after.splitlines())}행")
    print(f"    - {LABEL}")
    if args.check:
        print()
        print("CHECK_OK - 적용 가능하다. 파일은 바꾸지 않았다.")
        print("  적용하려면:")
        print("    python3 evolution/proposals/apply_company_db_tamper_guard.py --apply")
        return 0

    backup = TARGET.with_suffix(TARGET.suffix + ".pre-companyguard")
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
    ok, out = run_verification()
    print(out)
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
    print("  다음: tests/test_guard.py 에 Company DB 대조군 테스트를 넣어")
    print("        이 보호가 회귀로 고정되게 하라 (감사 T1 과 같은 이유).")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
