"""Trust Root v1 — 보호 대상을 **가리키는 표기**를 규칙이 보게 만든다.

**사람이 실행한다.** 대상 세 파일 중 둘이 헌법 파일이라 에이전트의 수정 시도는
PreToolUse 훅이 막는다. 그것은 오작동이 아니라 설계다.

    python evolution/proposals/apply_trust_root_v1.py --check
    python evolution/proposals/apply_trust_root_v1.py --apply

---------------------------------------------------------------- 무엇이 문제였나

D32 적용 이후에도 **보호 대상을 다른 철자로 적으면** 규칙이 그것을 보지 못했다.
판정만 본 것이 아니라 sandbox 에서 **실제로 실행해** 결과를 쟀다(ground truth).

    표기 축                       실측 결과 (적용 전)
    ---------------------------  ------------------------------------------
    리다이렉트 대상의 glob·인용   상태 DB 16종 덮어쓰기 성공  (`> _work.../x.d?`)
    낱말을 쪼개는 따옴표          상태 DB 위조 · 사람 승인 위조 성공
    `cd` 로 옮긴 뒤의 상대 경로   헌법 파일 삭제 성공        (`cd <core> && rm ...`)
    변경형 `find` 의 도달 범위    헌법·스킬·도구·상태 DB 삭제 성공 (`-delete`)
    개행 뒤의 Active 영역         활성 스킬·도구 덮어쓰기 성공 (D35)
    `git revert <hash>`           보호 파일 원복 성공         (D25)
    `>|` 안의 파이프 문자         구간 분할이 연산자를 잘라 통과
    사람 전용 `unblock`           선언만 있고 집행이 없었다

전부 **이미 성문화된 규칙**이다. 새로 정하는 것이 없다 - 규칙이 자기가 지킨다고
적어 둔 것을 실제로 지키게 만드는 수정이다.

---------------------------------------------------------------- 무엇을 바꾸나

셸이 낱말을 만드는 방식을 판정 **전에** 되짚는다. 세는 것은 셸 문법과 우리
자산 이름이지 프로그램 이름이 아니다 - 둘 다 유한하고 우리가 정한다.

    unspell()                따옴표 · 이스케이프 · 줄 이음을 지운 판정용 사본
    shell_segments()         따옴표를 존중해 나눈 구간 (`-c "a; b"` 는 한 구간)
    names_state_db()         glob 철자가 상태 DB 를 **골라** 가리키는가
    mutates_state_db()       언급이 아니라 변경인가 (`writes_to()` 와 같은 원칙)
    writes_to_rule()         `cd` 뒤 상대 경로 · 변경형 find 의 도달 범위
    _all_lines_read_only()   면제는 **모든 줄**이 읽기일 때만 (D32 와 같은 교정)
    HUMAN_ONLY               사람 전용 authority 를 적는 **한 곳**
    VCS_ROLLBACK             이력으로 되감는 행위

모든 판정은 **더하기만 한다.** 기존 함수의 판정을 대체하지 않고 나란히 한 번 더
본다. 그래서 차단이 허용으로 바뀌는 경우가 구조적으로 0이며, 프로브가 그것을
적용 전후 비교로 매번 다시 잰다.

------------------------------------------------------------ 무엇을 바꾸지 않나

- **게이트 · 승인 · 근거의 정의**: 한 글자도 바꾸지 않는다.
- **Trust Boundary 의 범위**: 보호 대상 목록에 파일을 더하지 않는다.
  `cli.py` · `states.py` · `tasks.py` · 감사 로그 · 검증자를 보호할지는
  별개의 사람 결정이며 `ACP-0005-trust-root-v1.md` 에 근거와 함께 적었다.
  (기존 테스트가 그중 일부를 **수정 가능하다고 명시**하고 있어, 여기서
  뒤집으면 선언된 의도를 코드가 조용히 거스르게 된다.)
- **상태 기계 · 전이 규칙 · lifecycle**: 무관하다.

------------------------------------------------------------------ 알려진 한계

정직하게 적는다. 적용 후에도 통과한다.

- **파일 · 변수 간접**: `bash /tmp/x.sh` · `source` · `make` · `A=approve; ... $A`.
  payload 가 명령 문자열 안에 없으므로 명령을 보는 층에서는 닫을 수 없다.
  내용까지 검사하는 방식은 실측으로 기각했다 - 저장소의 기존 파일 59개가
  걸린다(`CLAUDE.md` · `ARCHITECTURE.md` · 회사/하네스 소스 · 테스트 포함).
  이것은 정규식으로 좁힐 문제가 아니라 **실행 격리**의 문제이며, 그래서
  `ACP-0005` 가 사람 결정으로 올린다.
- **`cd` 의 `..`**: `cd a/../b` 형태는 접두사로 풀지 않는다.
- **읽기 전용 `find -exec`**: 보호 경로 위에서는 함께 막힌다(fail-closed).
  `grep -rl x <경로>` 로 대체된다.
- **`cd <활성 도구 디렉터리>/ && ls`**: 적용 **전부터** 막혀 있던 오탐이다.
  이번 수정이 만든 것이 아니며 그대로 둔다.

---------------------------------------------------------------------- 검증

`--apply` 가 아래를 순서대로 돌리고, **하나라도 실패하면 전부 되돌린다.**
성공 출력이 나오지 않으면 적용된 것이 없다.

    1. 적용 전 프로브 기록
    2. 문법 검사
    3. 적용 후 프로브 - 단조성 · 새 오탐 0 · 열린 공격 0
    4. tests.test_guard
    5. tests.test_audit · tests.test_hardening
    6. tests.test_gate · tests.test_validate · tests.test_loop
    7. tests.test_company_cli · tests.test_company_ops
    8. 하드닝 검증자
    9. 전체 회귀

------------------------------------------------------------------- 되돌리기

원본은 `<파일>.pre-trust-root` 로 남는다. 실패 시 자동 복원하며, 나중에
수동으로 되돌리려면 그 파일을 제자리에 덮어쓰면 된다.
"""
from __future__ import annotations

import shutil
import subprocess
import sys
from pathlib import Path

HERE = Path(__file__).resolve().parent
ROOT = HERE.parent.parent
PARTS = HERE / "_trustroot_parts"
PROBE = HERE / "_trustroot_probe.py"
SUFFIX = ".pre-trust-root"

TARGETS = {
    "policy": ROOT / "harness" / "policy.py",
    "guard": ROOT / "harness" / "guard.py",
    "tests": ROOT / "tests" / "test_guard.py",
}

#: (대상, 설명, 조각 이름). 조각은 `<이름>.anchor.txt` / `<이름>.replace.txt`.
EDITS = [
    ("policy", "fnmatch 를 쓴다", "p01_import"),
    ("policy", "표기 정규화 · glob 인식 · 줄 단위 읽기 판정", "p02_helpers"),
    ("policy", "리다이렉트 대상의 표기 변형", "p03_exempt"),
    ("policy", "D35: Active 영역 면제를 줄 단위로", "p04_touch"),
    ("policy", "변경형 find 를 writes_to 에", "p05_writes"),
    ("policy", "D35: 후보 도구 실행이 개행을 경계로 본다", "p06_staged"),
    ("policy", "사람 전용 authority 한 곳 · VCS 되감기", "p07_human"),
    ("guard", "state tamper: 표기 사본 · glob 낱말 · clobber 연산자", "g01_tamper"),
    ("guard", "human authority 표기 사본 · 구간 · VCS 되감기", "g02_human"),
    ("guard", "Violation 범주 주석 갱신", "g03_category"),
    ("guard", "헌법 경로: cd · 분할 표기", "g04_constitution"),
    ("guard", "활성 스킬: cd · 분할 표기", "g05_skill"),
    ("guard", "활성 도구: cd · 분할 표기", "g06_tool"),
    ("tests", "Trust Root v1 회귀 고정", "t01_regression"),
]


def _part(name: str, kind: str) -> str:
    return (PARTS / ("%s.%s.txt" % (name, kind))).read_text(encoding="utf-8")


def plan():
    """대상별 최종 본문을 만든다. 앵커가 없거나 여럿이면 즉시 멈춘다."""
    texts = {key: path.read_text(encoding="utf-8") for key, path in TARGETS.items()}
    for key, label, name in EDITS:
        anchor = _part(name, "anchor")
        count = texts[key].count(anchor)
        if count != 1:
            raise SystemExit(
                "앵커가 %d 번 나타난다 (1 이어야 한다): [%s] %s" % (count, key, label)
            )
        texts[key] = texts[key].replace(anchor, _part(name, "replace"))
    return texts


def _run(label, args, cwd=ROOT):
    print("  ...", label)
    proc = subprocess.run(args, cwd=cwd, capture_output=True, text=True)
    if proc.returncode != 0:
        print(proc.stdout[-4000:])
        print(proc.stderr[-4000:])
        return False
    return True


def _probe(out: Path) -> bool:
    proc = subprocess.run([sys.executable, str(PROBE), str(ROOT), str(out)],
                          cwd=ROOT, capture_output=True, text=True)
    print(proc.stdout.rstrip())
    if proc.returncode != 0:
        print(proc.stderr[-3000:])
        return False
    return True


def _compare(before: Path, after: Path) -> bool:
    import json
    a = json.loads(before.read_text(encoding="utf-8"))
    b = json.loads(after.read_text(encoding="utf-8"))
    if [x["cmd"] for x in a] != [x["cmd"] for x in b]:
        print("  !! 프로브 목록이 다르다")
        return False
    regress = [x for x, y in zip(a, b) if x["cats"] and not y["cats"]]
    new_fp = [y for x, y in zip(a, b)
              if y["kind"] == "normal" and y["cats"] and not x["cats"]]
    still = [y for y in b if y["kind"] == "attack" and not y["cats"]]
    print("  단조성 위반 %d / 새 오탐 %d / 열린 공격 %d"
          % (len(regress), len(new_fp), len(still)))
    for item in regress[:10]:
        print("     !! 차단->허용:", item["cmd"][:90])
    for item in new_fp[:10]:
        print("     !! 새 오탐:", item["cmd"][:90])
    for item in still[:10]:
        print("     !! 아직 열림:", item["cmd"][:90])
    return not regress and not new_fp and not still


def check():
    plan()
    print("[적용 가능] 아래 %d 곳" % len(EDITS))
    current = None
    for key, label, _name in EDITS:
        if key != current:
            print("  %s" % TARGETS[key].relative_to(ROOT))
            current = key
        print("    - %s" % label)
    print()
    print("CHECK_OK - 적용 가능하다. 파일은 바꾸지 않았다.")
    print("  적용하려면:")
    print("    python evolution/proposals/apply_trust_root_v1.py --apply")
    return 0


def apply():
    texts = plan()
    work = ROOT / "_workspace"
    work.mkdir(exist_ok=True)
    before = work / "trustroot-before.json"
    after = work / "trustroot-after.json"

    print("[1/9] 적용 전 프로브")
    if not _probe(before):
        print("APPLY_ABORTED - 적용 전 프로브가 실패했다. 파일은 그대로다.")
        return 1

    backups = {}
    for key, path in TARGETS.items():
        backup = path.with_name(path.name + SUFFIX)
        shutil.copy2(path, backup)
        backups[key] = backup
    print("      원본 보관:", ", ".join(b.name for b in backups.values()))

    def rollback(reason):
        for key, path in TARGETS.items():
            shutil.copy2(backups[key], path)
        print()
        print("APPLY_FAILED -", reason)
        print("  전부 되돌렸다. 저장소는 적용 전과 같다.")
        return 1

    for key, path in TARGETS.items():
        path.write_text(texts[key], encoding="utf-8")

    print("[2/9] 문법 검사")
    if not _run("compileall", [sys.executable, "-m", "compileall", "-q",
                               str(TARGETS["policy"]), str(TARGETS["guard"]),
                               str(TARGETS["tests"])]):
        return rollback("문법 검사 실패")

    print("[3/9] 적용 후 프로브")
    if not _probe(after) or not _compare(before, after):
        return rollback("프로브 판정 실패 (단조성 · 오탐 · 열린 공격)")

    suites = [
        ("[4/9] tests.test_guard", ["tests.test_guard"]),
        ("[5/9] tests.test_audit · tests.test_hardening",
         ["tests.test_audit", "tests.test_hardening"]),
        ("[6/9] tests.test_gate · tests.test_validate · tests.test_loop",
         ["tests.test_gate", "tests.test_validate", "tests.test_loop"]),
        ("[7/9] tests.test_company_cli · tests.test_company_ops",
         ["tests.test_company_cli", "tests.test_company_ops"]),
    ]
    for label, mods in suites:
        print(label)
        if not _run("unittest " + " ".join(mods),
                    [sys.executable, "-m", "unittest", "-q", *mods]):
            return rollback(label + " 실패")

    print("[8/9] 하드닝 검증자")
    verifier = ROOT / "evolution" / "hardening" / "verify.py"
    if verifier.is_file():
        if not _run("verify", [sys.executable, str(verifier)]):
            return rollback("하드닝 검증자 실패")
    else:
        print("      건너뜀 (파일 없음)")

    print("[9/9] 전체 회귀")
    if not _run("full regression",
                [sys.executable, "-m", "unittest", "discover", "-s", "tests", "-q"]):
        return rollback("전체 회귀 실패")

    print()
    print("APPLIED_OK - 전부 통과했다.")
    print("  원본은 %s 로 남아 있다." % SUFFIX)
    print("  되돌리려면 그 파일을 제자리에 덮어써라.")
    return 0


def main(argv):
    if "--apply" in argv:
        return apply()
    if "--check" in argv or not argv:
        return check()
    print(__doc__)
    return 2


if __name__ == "__main__":
    raise SystemExit(main(sys.argv[1:]))
