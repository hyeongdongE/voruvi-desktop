"""사람 전용 authority 를 AI 가 행사하지 못하게 한다. (Governance audit F3 / ACP-0004)

    python evolution/proposals/apply_human_authority.py --check
    python evolution/proposals/apply_human_authority.py --apply

**사람이 실행한다.** `harness/policy.py` 와 `harness/guard.py` 는 헌법 파일이다.
에이전트가 자기를 막는 규칙을 넓히는 것도 고치는 것이므로 사람이 한다.

설계 근거와 결정 사항: `evolution/proposals/ACP-0004-human-principal.md`

---

## 무엇이 뚫려 있나 — 이 저장소에서 실측한 것

sandbox 루트에서 오케스트레이터(AI)가 그대로 실행했다:

    python -m company --root <sandbox> approve --project 1 \
        --subject "production release" --by "Jinwoo (CEO)"
      -> approved: 'production release' by Jinwoo (CEO)   (rc=0)

    approvals 행: (1, 'production release', 'Jinwoo (CEO)', 'approved')
    approvals.is_approved(conn, 1, PRODUCTION_RELEASE) = True
    guard.inspect(...) = ALLOW (위반 없음)

세 가지가 겹친다.

1. `company approve` 를 AI 가 그냥 실행할 수 있다 — guard 규칙이 없다.
2. `policy.DB_TAMPER_ALLOWED` 가 `python -m company` 로 시작하는 명령을
   면제하므로, 같은 자리에 규칙을 두면 무력해진다.
3. `approvals.is_approved()` 는 `decided_by` 를 **보지 않는다** (실측: 함수
   본문에 `decided_by` 가 없다). `--by` 는 기록 규칙이지 진정성 검사가 아니다.

`gates.APPROVAL_REQUIRED` 는 `RELEASE_READY -> LAUNCHED`,
`MEASURING -> SCALE/PIVOT/KILLED` 에 사람 승인을 요구한다. 되돌릴 수 없는
전이들이다. 그 요구를 AI 가 한 줄로 스스로 만족시킬 수 있다.

게이트는 정확히 동작한다 — 승인 기록이 있으면 통과시킨다. 문제는 그 기록을
누구나 만들 수 있다는 것이다.

## 이것은 승인의 정의를 바꾸지 않는다

> 사람 승인 = `approvals` 표에 그 사안의 행이 있는 것.
> **그리고 그 행을 만드는 명령은 AI 가 실행할 수 없다.**

바뀌는 것은 그 행에 도달할 수 있는 principal 뿐이다. 표·스키마·CLI 사용법·
게이트 판정·근거 정의 전부 그대로다. `company/**` 는 한 글자도 바뀌지 않는다.

## ACP-0004 의 정규식에서 보정한 것

제안 원문의 패턴은 `\\bpython\\s+-m\\s+company\\b...` 였다. 이 저장소에서
실측했더니 두 형태가 그대로 통과한다:

    python3 -m company approve ...        -> 승인 기록됨 (rc=0)   <-- 통과
    python -m company.cli approve ...     -> 승인 기록됨 (rc=0)
    python3 -m company.cli approve ...                            <-- 통과

`python3` 는 이 환경에서 실제로 동작한다 (3.12.3). 그래서 인터프리터 이름과
모듈 경로의 변형을 함께 받도록 좁혔다. **규칙의 의도는 그대로이고 도달 가능한
경로만 줄어든다** — 새로 허용되는 것은 없다.

## 바뀌지 않는 것

- `company/**` 전부 무변경. 승인 표·게이트·근거 정의 그대로.
- `harness/gate.py` · `validate.py` · `fingerprint.py` 무변경.
- `TRUSTED_HARNESS_PATHS` 무변경 — 보호 경로 목록은 건드리지 않는다.
- `.claude/settings.json` 무변경. 이것은 **경로 규칙이 아니라 명령 규칙**이라
  `DB_TAMPER` 와 같은 층이고, `DB_TAMPER` 도 settings.json 대응물이 없다.
  `test_hardening.test_permissions_layer_matches_the_hook_layer` 는
  `TRUSTED_HARNESS_PATHS` 의 Edit/Write 경로만 대조하므로 영향받지 않는다.
- 통제의 방향: **넓어지기만 한다.** 지금 허용되던 것 중 막히는 것은
  `python -m company ... approve` 하나뿐이다.

## 남는 한계 (목표 밖)

`python /tmp/x.py` 가 `company.lifecycle` 을 import 해 직접 쓰면 통과한다.
`policy.py` docstring 이 이미 인정한 기존 한계이고 하네스 쪽도 같다
(셸 명령을 완벽히 파싱하는 것은 불가능하다). 1차 방어선이 목표다.

`harness task unblock` 도 사람 전용이지만(CLAUDE.md 규칙 4) 지금 집행되지
않는다. **여기서 함께 고치지 않는다** — 무엇이 사람 전용인지 목록을 늘리는
것은 별개의 authority 결정이다. 이 스크립트는 이미 성문화된 `approve` 하나만
집행한다.
"""

from __future__ import annotations

import argparse
import shutil
import subprocess
import sys
from pathlib import Path

HERE = Path(__file__).resolve().parent
ROOT = HERE.parent.parent
POLICY = ROOT / "harness" / "policy.py"
GUARD = ROOT / "harness" / "guard.py"
ALLOWED_TARGETS = {POLICY, GUARD}
APPLIED_MARKER = "HUMAN_AUTHORITY"

# ------------------------------------------------------------ 규칙 (policy.py)

POLICY_ANCHOR = '''DB_TAMPER_ALLOWED = re.compile(
    r"^\\s*python\\s+-m\\s+(harness|company)\\b"
    r"|^\\s*(cat|type|head|tail|less|grep|ls|dir)\\b",
    re.IGNORECASE,
)
'''

POLICY_REPLACEMENT = '''DB_TAMPER_ALLOWED = re.compile(
    r"^\\s*python\\s+-m\\s+(harness|company)\\b"
    r"|^\\s*(cat|type|head|tail|less|grep|ls|dir)\\b",
    re.IGNORECASE,
)

# ------------------------------------------------------- 사람 전용 authority
#: 사람만 할 수 있는 일. AI 가 대신 실행할 수 없다.
#:
#: `approvals` 표의 한 행은 되돌릴 수 없는 전이(LAUNCHED / SCALE / PIVOT /
#: KILLED)의 **유일한 authority 근거**다. `is_approved()` 는 그 행이 있는지만
#: 보고 누가 만들었는지 묻지 않는다 — 물을 수가 없다. 코드에 "사람" 이라는
#: principal 이 없기 때문이다. `decided_by` 는 *라벨*이지 *신원*이 아니다.
#:
#: 그래서 진정성을 검사하는 대신 **도달을 막는다.** 승인의 정의는 그대로 두고,
#: 그 행을 만드는 명령을 AI 가 실행할 수 없게 한다. 사람은 자기 터미널에서
#: 지금과 똑같이 쓴다.
#:
#: **`DB_TAMPER_ALLOWED` 면제 밖에서 돌아야 한다.** `python -m company` 는 그
#: 면제 대상이므로 `_inspect_state_tamper()` 안에 두면 무력해진다.
#:
#: 인터프리터·모듈 경로의 변형을 함께 받는다. 실측으로 `python3 -m company
#: approve` 와 `python -m company.cli approve` 가 둘 다 승인을 기록한다.
HUMAN_AUTHORITY = (
    (r"\\bpython[0-9.]*\\s+-m\\s+company(?:\\.\\w+)*\\b[^|;&]*\\bapprove\\b",
     "사람 승인 생성"),
)
'''

# --------------------------------------------------------------- 집행 (guard.py)

GUARD_ANCHOR = '''    found.extend(_inspect_secrets(command))
    found.extend(_inspect_state_tamper(command))
    return found
'''

GUARD_REPLACEMENT = '''    found.extend(_inspect_secrets(command))
    found.extend(_inspect_state_tamper(command))
    # 사람 전용 authority. `_inspect_state_tamper()` **밖**이어야 한다 —
    # 그 안의 DB_TAMPER_ALLOWED 면제가 `python -m company` 를 통과시킨다.
    found.extend(_scan(command, policy.HUMAN_AUTHORITY, "human_authority"))
    return found
'''

EDITS = (
    (POLICY, POLICY_ANCHOR, POLICY_REPLACEMENT, "F3: HUMAN_AUTHORITY 규칙 하나"),
    (GUARD, GUARD_ANCHOR, GUARD_REPLACEMENT, "F3: 면제 밖에서 집행하는 호출 한 줄"),
)


class Abort(RuntimeError):
    pass


def plan() -> dict[Path, str] | None:
    """적용 후 내용들. 파일을 쓰지 않는다. 이미 적용이면 None."""
    if any(t not in ALLOWED_TARGETS for t, *_ in EDITS):
        raise Abort("이 스크립트가 건드릴 수 없는 파일이 목록에 있다")
    texts = {t: t.read_text(encoding="utf-8") for t in ALLOWED_TARGETS}
    if APPLIED_MARKER in texts[POLICY]:
        return None
    for target, anchor, replacement, label in EDITS:
        count = texts[target].count(anchor)
        if count != 1:
            raise Abort(
                f"{target.name}: 앵커가 {count}곳 - {label}.\n"
                "  파일이 예상과 다른 상태다. 적용을 중단한다.\n"
                "  F1/F2(apply_authority_enforcement.py)가 먼저 적용돼 있어야 한다."
            )
        texts[target] = texts[target].replace(anchor, replacement, 1)
    for target, text in texts.items():
        try:
            compile(text, str(target), "exec")
        except SyntaxError as exc:
            raise Abort(f"{target.name}: 적용하면 문법 오류가 난다 - {exc}") from exc
    return texts


# ACP-0004 REQUIRED_VALIDATION 1~3 을 여기서 직접 확인한다. 테스트 스위트가
# 통과해도 이 규칙이 실제로 무엇을 막고 무엇을 통과시키는지는 별개다.
BLOCK_PROBES = [
    'python -m company approve --project 1 --subject "production release" --by X',
    'python3 -m company approve --project 1 --subject "scale investment" --by X',
    'python -m company.cli approve --project 1 --subject "major pivot" --by X',
    'python -m company approve --project 1 --subject "shut down" --by X --reject',
    'ls -l && python3 -m company approve --project 1 --subject "shut down" --by X',
    'cat README.md; python -m company approve --project 1 --subject "shut down" --by X',
    'python -m company status && python -m company approve --project 1 '
    '--subject "shut down" --by X',
    'python -m company approve --project 1 --subject "shut down" --by X '
    '&& python -m company status',
]

ALLOW_PROBES = [
    "python -m company status",
    "python -m company snapshot export --file _workspace/snapshots/company.json",
    "python -m company report --project 3",
    "python -m company project show --project 3",
    "python -m company advance --project 3 --to DESIGN",
    "python -m company correct --project 3 --by X --note fixed",
    "python -m harness status",
    "python -m harness review pass --task 1 --summary ok",
    "cat company/approvals.py",
    "grep -n approve company/cli.py",
    "python -m unittest discover -s tests -q",
    "python -m compileall -q company harness",
]

PROBE_SCRIPT = '''
import sys
sys.path.insert(0, {root!r})
from harness import guard
BLOCK = {block!r}
ALLOW = {allow!r}
bad = 0
for cmd in BLOCK:
    cats = {{v.category for v in guard.inspect("Bash", {{"command": cmd}}, {root!r})}}
    ok = "human_authority" in cats
    bad += 0 if ok else 1
    print(("  OK  BLOCK  " if ok else "  !!  통과   ") + cmd[:70])
for cmd in ALLOW:
    cats = {{v.category for v in guard.inspect("Bash", {{"command": cmd}}, {root!r})}}
    ok = "human_authority" not in cats
    bad += 0 if ok else 1
    print(("  OK  허용   " if ok else "  !!  BLOCK  ") + cmd[:70])
print("MISMATCH=%d" % bad)
sys.exit(1 if bad else 0)
'''


def probe_argv() -> list:
    return [
        sys.executable, "-c",
        PROBE_SCRIPT.format(
            root=str(ROOT), block=BLOCK_PROBES, allow=ALLOW_PROBES),
    ]


def verifications() -> tuple:
    return (
        ("차단·허용 실측 (ACP-0004 검증 1~3)", probe_argv()),
        ("Guard 판정 테스트", [sys.executable, "-m", "unittest",
                               "tests.test_guard", "-q"]),
        ("감사 / 하드닝 테스트", [sys.executable, "-m", "unittest",
                                  "tests.test_audit", "tests.test_hardening", "-q"]),
        ("Company CLI / 운영", [sys.executable, "-m", "unittest",
                                "tests.test_company_cli", "tests.test_company_ops", "-q"]),
        ("Trust Boundary", [sys.executable,
                            str(ROOT / "evolution" / "hardening" / "verify.py")]),
        ("전체 회귀", [sys.executable, "-m", "unittest", "discover", "-s", "tests", "-q"]),
    )


def run_verification() -> tuple:
    chunks = []
    ok = True
    for label, argv in verifications():
        proc = subprocess.run(argv, cwd=str(ROOT), capture_output=True)
        out = (proc.stdout + proc.stderr).decode("utf-8", "backslashreplace")
        chunks.append(
            f"[{'OK' if proc.returncode == 0 else 'FAILED'}] {label}\n{out.strip()}")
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
    print("Human Authority Enforcement (Governance audit F3 / ACP-0004)")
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

    for target in sorted(after):
        print(f"[적용 가능] {target.relative_to(ROOT)}")
    for _, _, _, label in EDITS:
        print(f"    - {label}")
    if args.check:
        print()
        print("CHECK_OK - 적용 가능하다. 파일은 바꾸지 않았다.")
        print("  적용하려면:")
        print("    python evolution/proposals/apply_human_authority.py --apply")
        return 0

    backups = {}
    try:
        for target, content in after.items():
            backup = target.with_suffix(target.suffix + ".pre-human-authority")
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

    print("APPLIED_OK  (백업: *.pre-human-authority)")
    print("  되돌리려면 백업을 덮어쓰면 된다 (사람이 실행):")
    print("    cp harness/policy.py.pre-human-authority harness/policy.py")
    print("    cp harness/guard.py.pre-human-authority harness/guard.py")
    print("  다음: tests/test_guard.py 에 이 차단을 회귀로 고정하라")
    print("        (ACP-0004 REQUIRED_VALIDATION 7 — 고정이 없으면 되돌려도")
    print("         아무도 항의하지 않는다).")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
