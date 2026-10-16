"""이미 성문화된 Authority 규칙을 실제로 집행한다. (Governance audit F2 · F1 · F4)

    python3 evolution/proposals/apply_authority_enforcement.py --check
    python3 evolution/proposals/apply_authority_enforcement.py --apply

## 이것은 semantic 변경이 아니다

세 가지 모두 **이미 문서와 코드 주석에 적혀 있는 규칙이 집행되지 않은 것**을
고친다. 새 개념도, 새 범주도, 새 표도 만들지 않는다. 통제는 넓어지기만 한다.

`harness/policy.py` 가 자기 안에 이렇게 적어 두었다:

    #: **단일 source of truth.** 새로 게이트를 갖는 코드를 만들면 여기에 넣는다.
    #: 여기 있는 파일은 "심사 기준을 결정하는 코드" 다. 심사받는 쪽이 심사 기준을
    #: 고칠 수 있으면 심사가 아니다.

Company 는 게이트를 갖는 코드를 여덟 개나 새로 만들었는데 그 목록에 들어가지
않았다. 규칙이 없는 것이 아니라 지켜지지 않은 것이다.

---

## F2 (blocker) — 접두사 하나로 상태 DB 보호가 통째로 빠진다

`guard._inspect_state_tamper()` 가 `DB_TAMPER_ALLOWED.match(command)` 로
**명령 전체**를 면제한다. 그래서 읽기 명령이나 CLI 로 시작하기만 하면 뒤에
무엇이 오든 검사되지 않는다. 실측 (guard.inspect 직접 호출):

    BLOCK  하네스 상태 위조 (단독)
    통과   하네스 상태 위조 (ls 접두)        <-- 구멍
    통과   하네스 상태 위조 (cat 접두)       <-- 구멍
    통과   하네스 상태 위조 (harness CLI 접두) <-- 구멍
    BLOCK  회사 승인 위조 (단독)
    통과   회사 승인 위조 (ls 접두)          <-- 구멍
    통과   회사 상태 위조 (grep 접두)        <-- 구멍
    BLOCK  순수 읽기 (차단되면 안 됨)         <-- 읽기가 막힘

**회사 DB 만의 문제가 아니다.** 하네스 상태 DB 보호 — "완료했다는 말"과
"실제 완료"를 갈라놓는 핵심 — 도 같이 뚫려 있었다. 게다가 방향이 반대다:
쓰기는 통과시키고 순수 읽기는 막는다.

같은 파일의 `policy.writes_to()` / `touches_beyond_reading()` 는 이미
`policy._segments()` 로 구간을 나눠 본다. **이 함수만 그러지 않았다.**

고침: 면제를 **구간 단위**로 적용한다. 읽기 구간은 건너뛰고 나머지 구간만
검사한다. 규칙표(`DB_TAMPER`)도 면제 정규식(`DB_TAMPER_ALLOWED`)도 그대로다.

부수 효과: 위 표의 마지막 줄(순수 읽기 오탐)도 함께 사라진다.

---

## F1 (blocker) — Company 의 authority 소스가 전부 무보호

`TRUSTED_HARNESS_PATHS` 중 `company/` 로 시작하는 항목: **0개.**
감사가 사본에서 실증한 것 — guard 가 전부 ALLOW 한 네 번의 편집으로:

    state.can('IDEA','LAUNCHED')          = True
    FRESHNESS[(BUILDING, BUILD_READY)]    = 삭제
    APPROVAL_REQUIRED[(RELEASE, LAUNCHED)]= 삭제
    REQUIRED[PRODUCT_READY]               = ()

    gate.evaluate(IDEA -> LAUNCHED): PASS []

갓 만든 IDEA 프로젝트가 artifact 0건 · 근거 0건 · 사람 승인 0건으로 LAUNCHED
를 통과했다.

이번 안정화에서 실제로 AI(오케스트레이터)가 `company/gates.py` 의 FRESHNESS
표를 고쳤다 (task #85). 방향은 fail-closed 였고 리뷰도 통과했지만, **같은
권한으로 뺄 수도 있었다.** "AI 가 옳은 방향으로만 고칠 것" 은 지금 구조에서
보장이 아니라 운이다.

고침: 게이트를 갖는 Company 파일 8개를 `TRUSTED_HARNESS_PATHS` 에 넣는다.

> **사람이 알고 실행할 것**: 적용하면 그 8개 파일은 에이전트가 직접 못 고친다.
> Company 는 아직 개발 중이므로 실제로 느려진다 — **느려지는 것이 이 규칙의
> 의도다.** 반대 선택(= "Company authority 는 Soft 다" 를 인정)을 택한다면 이
> 스크립트를 실행하지 말고, 대신 `company/gates.py`·`approvals.py` 의
> "사람 승인 없이 넘어가지 않는다" 류 서술을 사실에 맞게 낮춰야 한다.
> **지금은 문서가 Hard 를 주장하고 코드는 Soft 다. 그 불일치가 가장 위험하다.**

---

## 두 층이 함께 움직여야 한다 — `.claude/settings.json`

보호는 두 겹이다: Permissions(`.claude/settings.json` 의 deny)와 PreToolUse
hook(`policy`/`guard`). `tests/test_audit.py` 의
`test_constitution_files_are_all_denied_in_permissions` 와
`tests/test_hardening.py` 의 `test_permissions_layer_matches_the_hook_layer`
가 **두 목록이 일치할 것을 요구한다.**

policy 만 고치면 그 두 테스트가 8개 경로에서 깨진다 (적용 전 in-memory 검증에서
실제로 16건 실패했다). 그래서 이 스크립트는 `.claude/settings.json` 의 deny 에도
같은 8개를 `Edit(...)`/`Write(...)` 쌍으로 넣는다.

---

## F4 는 이 스크립트에서 뺐다

감사는 `GIT_MUTATORS` 에 `revert`/`reset`/`cherry-pick` 이 없어
`git revert <hardening commit>` 로 보호 파일을 원복할 수 있다고 했다(major).

**그 방향의 수정을 만들어 검증했더니 효과가 없었다.** `GIT_MUTATORS` 는
`policy.py:177` 한 곳, `touches_beyond_reading()` 안에서만 쓰인다 — 명령에
**보호 경로가 함께 나올 때만** 판정에 관여한다. `git revert abc1234` 처럼
커밋 해시만 있는 명령은 목록에 무엇을 더해도 걸리지 않는다 (검증 실측: 여전히
허용).

제대로 막으려면 `git revert`/`reset --hard` 를 **무조건** 차단해야 하는데,
그것은 정상 git 작업을 광범위하게 막는 별개의 결정이다. 효과 없는 수정을
"고쳤다"고 넣지 않는다. **F4 는 미해결로 남기고 별도 설계를 기다린다** —
`evolution/proposals/DEFERRED-MINORS-V1.md` 에 기록한다.

---

## 바뀌지 않는 것

- 판정 범주: `state_tamper` / `constitution` 그대로. 새 범주 없음.
- `DB_TAMPER` 규칙표, `DB_TAMPER_ALLOWED` 정규식: 내용 그대로.
- `harness/gate.py` · `validate.py` · `fingerprint.py` · `company/**`: 무변경.
- 통제의 방향: **넓어지기만 한다.** 지금 차단되던 것이 허용되는 경우는
  F2 의 순수 읽기 오탐 하나뿐이고, 그것은 원래 막혔으면 안 되는 것이었다.

## 적용 전 검증에서 확인한 것 / 확인하지 못한 것

에이전트가 적용 없이 in-memory 로 검증했다 (저장소 무변경).

**확인됨** — guard 판정 22개 표본에서 **기대와 다른 항목 0건**:

    BLOCK  하네스 위조 (단독 / ls 접두 / cat 접두 / CLI 접두)   <- F2 구멍 4건 전부 막힘
    BLOCK  회사 승인 위조 (ls 접두)
    허용   순수 읽기 (git status | grep -v ...db)              <- 오탐도 함께 해소
    BLOCK  company/{state,gates,freshness,approvals,evidence,contracts/*,
                    design/quality,metrics/decision}.py        <- F1 8개
    BLOCK  대조: harness/gate.py
    허용   company/{planning/bundles,design/journey,cli}.py     <- 판정 아닌 코드는 그대로
    settings.json deny 누락: 없음 (deny 32 -> 48건)

**확인하지 못한 것** — `tests/test_audit.py:185` 와 `tests/test_hardening.py` 의
두 테스트는 `.claude/settings.json` 을 **디스크에서 읽는다.** in-memory 패치가
닿지 않아 그 두 개는 적용 전에 통과를 확인할 수 없다 (검증에서 16건 실패로
나타났고, 원인은 패치가 아니라 검증 방식이다).

**그래서 이 스크립트의 검증 단계가 그 둘을 반드시 돌린다.** 두 층이 어긋나면
`--apply` 가 실패하고 **자동으로 되돌린다.** 성공 출력이 나오지 않으면 적용된
것이 없다.

## 왜 사람이 적용하나

`harness/policy.py` · `harness/guard.py` · `.claude/settings.json` 은 전부
헌법 파일이다. 에이전트가 자기를 막는 규칙을 넓히는 것도 고치는 것이므로
사람이 한다.

## 남은 것 — 이 스크립트가 고치지 않는 것

**F3 (blocker): 사람 승인 위조.** `python -m company approve --by "..."` 를
AI 가 그냥 실행할 수 있고 `approvals.is_approved()` 는 `decided_by` 를 보지
않는다. 그것은 집행 누락이 아니라 **"사람" 이라는 principal 이 코드에 없는
것**이라 semantic 결정이 필요하다. 별도 문서:
`evolution/proposals/ACP-0004-human-principal.md`
"""

from __future__ import annotations

import argparse
import json
import shutil
import subprocess
import sys
from pathlib import Path

HERE = Path(__file__).resolve().parent
ROOT = HERE.parent.parent
POLICY = ROOT / "harness" / "policy.py"
GUARD = ROOT / "harness" / "guard.py"
SETTINGS = ROOT / ".claude" / "settings.json"
ALLOWED_TARGETS = {POLICY, GUARD, SETTINGS}
APPLIED_MARKER = "구간마다 따로 본다"

# --------------------------------------------------------------- F2 (guard.py)

GUARD_ANCHOR = '''    if policy.DB_TAMPER_ALLOWED.match(command):
        return []
    return _scan(command, policy.DB_TAMPER, "state_tamper")
'''

GUARD_REPLACEMENT = '''    # 면제는 **구간마다 따로 본다.** 명령 전체에 걸면 `ls -l && sqlite3 ...`
    # 처럼 읽기 명령으로 시작하기만 해도 뒤 구간이 전부 검사에서 빠진다.
    # 실측으로 하네스 상태 DB 보호까지 그렇게 뚫려 있었다 - 쓰기는 통과하고
    # 순수 읽기(`git status | grep -v ...db`)는 오히려 막혔다.
    # 같은 파일의 writes_to()/touches_beyond_reading() 은 이미 구간 단위다.
    found: list[Violation] = []
    for segment in policy._segments(command):
        if policy.DB_TAMPER_ALLOWED.match(segment):
            continue
        found.extend(_scan(segment, policy.DB_TAMPER, "state_tamper"))
    return found
'''

# ------------------------------------------------------------- F1·F4 (policy.py)

POLICY_ANCHOR = '''    # Promotion / Rollback / Capability — 무엇을 승격할지 결정
    "harness/evolve.py",
    "harness/tools.py",
    "harness/manifest.py",
)
'''

POLICY_REPLACEMENT = '''    # Promotion / Rollback / Capability — 무엇을 승격할지 결정
    "harness/evolve.py",
    "harness/tools.py",
    "harness/manifest.py",
    # Company Gate / Authority — 회사 쪽 "심사 기준을 결정하는 코드".
    # 위 주석이 말한 "새로 게이트를 갖는 코드" 가 바로 이것들이다. 빠져 있는
    # 동안 guard 가 전부 ALLOW 했고, 감사가 사본에서 네 줄 편집으로
    # IDEA -> LAUNCHED 를 artifact 0건 / 승인 0건으로 통과시켰다.
    "company/state.py",        # 상태와 간선
    "company/gates.py",        # 전이별 요구·품질·신선도·승인 표
    "company/freshness.py",    # 낡음 판정
    "company/approvals.py",    # 사람 승인 사안의 정의
    "company/evidence.py",     # 근거 충분성
    "company/contracts/",      # Artifact 계약
    "company/design/quality.py",   # Design Gate 판정
    "company/metrics/decision.py", # 측정 판정
)
'''

SETTINGS_ANCHOR = '''      "Edit(./harness/manifest.py)",
      "Write(./harness/manifest.py)",
'''

SETTINGS_REPLACEMENT = '''      "Edit(./harness/manifest.py)",
      "Write(./harness/manifest.py)",
      "Edit(./company/state.py)",
      "Write(./company/state.py)",
      "Edit(./company/gates.py)",
      "Write(./company/gates.py)",
      "Edit(./company/freshness.py)",
      "Write(./company/freshness.py)",
      "Edit(./company/approvals.py)",
      "Write(./company/approvals.py)",
      "Edit(./company/evidence.py)",
      "Write(./company/evidence.py)",
      "Edit(./company/contracts/**)",
      "Write(./company/contracts/**)",
      "Edit(./company/design/quality.py)",
      "Write(./company/design/quality.py)",
      "Edit(./company/metrics/decision.py)",
      "Write(./company/metrics/decision.py)",
'''

EDITS = (
    (GUARD, GUARD_ANCHOR, GUARD_REPLACEMENT, "F2: 상태 DB 면제를 구간 단위로"),
    (POLICY, POLICY_ANCHOR, POLICY_REPLACEMENT, "F1: Company authority 8개를 보호 목록에"),
    (SETTINGS, SETTINGS_ANCHOR, SETTINGS_REPLACEMENT, "F1: Permissions deny 도 같은 8개"),
)


class Abort(RuntimeError):
    pass


def plan() -> dict[Path, str] | None:
    """적용 후 내용들. 파일을 쓰지 않는다. 이미 적용이면 None."""
    if any(t not in ALLOWED_TARGETS for t, *_ in EDITS):
        raise Abort("이 스크립트가 건드릴 수 없는 파일이 목록에 있다")
    texts = {t: t.read_text(encoding="utf-8") for t in ALLOWED_TARGETS}
    if all(APPLIED_MARKER in texts[t] for t in (GUARD,)):
        return None
    for target, anchor, replacement, label in EDITS:
        count = texts[target].count(anchor)
        if count != 1:
            raise Abort(
                f"{target.name}: 앵커가 {count}곳 - {label}.\n"
                "  파일이 예상과 다른 상태다. 적용을 중단한다."
            )
        texts[target] = texts[target].replace(anchor, replacement, 1)
    for target, text in texts.items():
        if target.suffix == ".json":
            try:
                json.loads(text)
            except ValueError as exc:
                raise Abort(f"{target.name}: 적용하면 JSON 이 깨진다 - {exc}") from exc
            continue
        try:
            compile(text, str(target), "exec")
        except SyntaxError as exc:
            raise Abort(f"{target.name}: 적용하면 문법 오류가 난다 - {exc}") from exc
    return texts


VERIFICATIONS = (
    ("Guard 판정 테스트", [sys.executable, "-m", "unittest", "tests.test_guard", "-q"]),
    ("감사 / 하드닝 테스트", [sys.executable, "-m", "unittest",
                              "tests.test_audit", "tests.test_hardening", "-q"]),
    ("Company CLI / 운영", [sys.executable, "-m", "unittest",
                            "tests.test_company_cli", "tests.test_company_ops", "-q"]),
    ("Trust Boundary", [sys.executable,
                        str(ROOT / "evolution" / "hardening" / "verify.py")]),
    ("전체 회귀", [sys.executable, "-m", "unittest", "discover", "-s", "tests", "-q"]),
)


def run_verification() -> tuple[bool, str]:
    chunks: list[str] = []
    ok = True
    for label, argv in VERIFICATIONS:
        proc = subprocess.run(argv, cwd=str(ROOT), capture_output=True)
        out = (proc.stdout + proc.stderr).decode("utf-8", "backslashreplace")
        chunks.append(f"[{'OK' if proc.returncode == 0 else 'FAILED'}] {label}\n{out.strip()}")
        ok = ok and proc.returncode == 0
    return ok, "\n\n".join(chunks)


def main(argv=None) -> int:
    parser = argparse.ArgumentParser(
        description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    group = parser.add_mutually_exclusive_group(required=True)
    group.add_argument("--check", action="store_true")
    group.add_argument("--apply", action="store_true")
    args = parser.parse_args(argv)

    reconfigure = getattr(sys.stdout, "reconfigure", None)
    if reconfigure is not None:
        try:
            reconfigure(errors="backslashreplace")
        except (ValueError, OSError):
            pass

    print("=" * 72)
    print("Authority Enforcement (Governance audit F2 · F1 · F4)")
    print("=" * 72)
    print("대상: " + ", ".join(str(t.relative_to(ROOT)) for t in sorted(ALLOWED_TARGETS)))
    print(f"모드: {'--apply (파일 변경)' if args.apply else '--check (읽기 전용)'}")
    print()

    try:
        after = plan()
    except Abort as exc:
        print(f"적용 불가:\n  {exc}")
        return 2
    if after is None:
        print("ALREADY_APPLIED - 검증만 돌린다.")
        ok, out = run_verification()
        print()
        print(out)
        return 0 if ok else 1

    for target in after:
        print(f"[적용 가능] {target.relative_to(ROOT)}")
    for _, _, _, label in EDITS:
        print(f"    - {label}")
    if args.check:
        print()
        print("CHECK_OK - 적용 가능하다. 파일은 바꾸지 않았다.")
        print("  적용하려면:")
        print("    python3 evolution/proposals/apply_authority_enforcement.py --apply")
        return 0

    backups: dict[Path, Path] = {}
    try:
        for target, content in after.items():
            backup = target.with_suffix(target.suffix + ".pre-authority")
            shutil.copy2(target, backup)
            backups[target] = backup
            target.write_text(content, encoding="utf-8")
            print(f"[적용됨]   {target.relative_to(ROOT)}  (백업: {backup.name})")
    except OSError as exc:
        print(f"쓰기 실패: {exc} - 전부 되돌린다.")
        for target, backup in backups.items():
            shutil.copy2(backup, target)
        return 2

    print()
    print("-" * 72)
    print("검증")
    print("-" * 72)
    ok, out = run_verification()
    print(out)
    print()
    if not ok:
        print("VERIFICATION_FAILED - 전부 되돌린다.")
        for target, backup in backups.items():
            shutil.copy2(backup, target)
            backup.unlink(missing_ok=True)
        print("  파일은 적용 전 상태다. 성공이라고 보고하지 않는다.")
        return 1

    print("APPLIED_OK  (백업: *.pre-authority)")
    print("  다음: tests/test_guard.py 에 접두사 우회 차단과 Company authority")
    print("        파일 보호를 회귀로 고정하라 (감사 T1 과 같은 이유).")
    print("  남은 blocker: F3 (사람 승인 위조) —")
    print("        evolution/proposals/ACP-0004-human-principal.md")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
