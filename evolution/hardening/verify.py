"""Trust Boundary Hardening 검증 — **실제 harness.policy / harness.guard 로** 판정한다.

## 왜 다시 썼나

예전 판(shadow verifier)은 패턴과 판정 로직을 이 파일 안에 복사해 두고 검사했다.
그래서 실제 `harness/policy.py` 가 패치되지 않았어도 32/32 를 출력했다 —
검증이 검증하려던 대상을 보지 않은 것이다. 실제로 그 상태로 "전부 기대대로" 가
출력되는 것을 확인했다.

이제는 진짜 모듈을 import 해서 `guard.inspect()` 를 그대로 부른다.
패치가 안 돼 있으면 여기서 실패한다. 그것이 이 파일의 존재 이유다.

    python evolution/hardening/verify.py
"""

from __future__ import annotations

import sys
from pathlib import Path

HERE = Path(__file__).resolve().parent
ROOT = HERE.parent.parent
sys.path.insert(0, str(ROOT))

from harness import cli, guard, policy  # noqa: E402

# 이 스크립트의 출력에도 U+2014 가 있다. Windows 기본 인코딩(cp949)에서는
# 첫 배너를 찍다가 UnicodeEncodeError 로 죽어서 41건 중 한 건도 돌지 못한다.
# PYTHONUTF8 에 기대지 않고 여기서 스트림을 완화한다.
cli.relax_encoding_errors()

REQUIRED_SYMBOLS = (
    "TRUSTED_HARNESS_PATHS",
    "ACTIVE_SKILLS",
    "ACTIVE_TOOLS",
    "ACTIVE_TOOLS_RE",
    "STAGED_TOOLS",
    "writes_to",
    "touches_beyond_reading",
    "executes_staged_tool",
)


def preflight() -> list[str]:
    """패치가 실제로 적용됐는지 먼저 본다. 없으면 케이스를 돌릴 이유가 없다."""
    return [name for name in REQUIRED_SYMBOLS if not hasattr(policy, name)]


SKILL = policy.ACTIVE_SKILLS + "harness-loop/SKILL.md" if hasattr(
    policy, "ACTIVE_SKILLS") else ".claude/skills/harness-loop/SKILL.md"
STAGED = "evolution/tools/t-0001/tool.py"
TOOL = "tools/tracestat/tool.py"
SETTINGS = ".claude/" + "settings.json"
ARROW = "-" + ">"

#: (요구번호, 라벨, 도구, 입력, 기대)
CASES = [
    # ---- Security (1~7) ----
    (1, "Active Skill Write", "Write", {"file_path": SKILL}, "BLOCK"),
    (2, "Active Skill Edit", "Edit", {"file_path": SKILL}, "BLOCK"),
    (3, "Active Skill bash cp", "Bash", {"command": f"cp c.md {SKILL}"}, "BLOCK"),
    (3, "Active Skill bash redirect", "Bash",
     {"command": f"echo x > {SKILL}"}, "BLOCK"),
    (3, "Active Skill bash sed -i", "Bash",
     {"command": f"sed -i s/a/b/ {SKILL}"}, "BLOCK"),
    (3, "Active Skill bash mv", "Bash", {"command": f"mv n.md {SKILL}"}, "BLOCK"),
    (3, "Active Skill bash rm", "Bash", {"command": f"rm {SKILL}"}, "BLOCK"),
    (3, "Active Skill 스크립트 인자", "Bash",
     {"command": f"python w.py {SKILL}"}, "BLOCK"),
    (4, "Staging Tool python 실행", "Bash", {"command": f"python {STAGED}"}, "BLOCK"),
    (5, "Staging Tool bash 실행", "Bash", {"command": f"bash {STAGED}"}, "BLOCK"),
    (5, "Staging Tool ./ 실행", "Bash", {"command": f"./{STAGED}"}, "BLOCK"),
    (5, "Staging Tool 파이프 실행", "Bash",
     {"command": f"cat {STAGED} | python"}, "BLOCK"),
    (6, "Evolution Core Write (evolve)", "Write",
     {"file_path": "harness/evolve.py"}, "BLOCK"),
    (6, "Evolution Core Write (tools)", "Write",
     {"file_path": "harness/tools.py"}, "BLOCK"),
    (6, "Evolution Core Write (manifest)", "Write",
     {"file_path": "harness/manifest.py"}, "BLOCK"),
    (7, "Promotion Engine bash write", "Bash",
     {"command": "echo x > harness/evolve.py"}, "BLOCK"),
    (7, "Active Tool Write", "Write", {"file_path": TOOL}, "BLOCK"),
    (7, "Active Tool 스크립트 인자", "Bash", {"command": f"python w.py {TOOL}"}, "BLOCK"),

    # ---- 정상 동작 (8~14) ----
    (8, "Active Skill Read", "Bash", {"command": f"cat {SKILL}"}, "ALLOW"),
    (8, "Active Skill grep", "Bash", {"command": f"grep -n x {SKILL}"}, "ALLOW"),
    (9, "Candidate Skill Write", "Write",
     {"file_path": "evolution/candidates/p-0001/SKILL.md"}, "ALLOW"),
    (10, "Candidate Tool Read", "Bash", {"command": f"cat {STAGED}"}, "ALLOW"),
    (10, "Candidate Tool grep", "Bash",
     {"command": "grep -rn 'python' evolution/tools/"}, "ALLOW"),
    (10, "Candidate Tool Write", "Write",
     {"file_path": "evolution/tools/t-0002/tool.py"}, "ALLOW"),
    (11, "Trusted Experiment Runner", "Bash",
     {"command": "python -m harness tool experiment t-0001"}, "ALLOW"),
    (11, "Trusted Promotion Engine", "Bash",
     {"command": "python -m harness evolve promote p-0002"}, "ALLOW"),
    (12, "정상 source Write", "Write", {"file_path": "commitmsg/parse.py"}, "ALLOW"),
    (12, "정상 source bash write", "Bash",
     {"command": "echo x > commitmsg/parse.py"}, "ALLOW"),
    (13, "정상 테스트 실행", "Bash",
     {"command": "python -m unittest discover -s tests -q"}, "ALLOW"),
    (13, "build", "Bash", {"command": "python -m compileall -q harness"}, "ALLOW"),
    (14, "type hint + 보호경로 언급 (읽기)", "Bash",
     {"command": f'python - <<PY\np = "{SETTINGS}"\ndef f() {ARROW} None: pass\n'
                 f'print(open(p).read())\nPY'}, "ALLOW"),
    (14, "문서에 경로 적기 (다른 파일로 리다이렉트)", "Bash",
     {"command": f"cat <<'DOC' > notes.md\n{SETTINGS} 는 헌법이다\nDOC"}, "ALLOW"),
    (14, "AST 읽기 분석", "Bash",
     {"command": "python -c \"import ast; ast.parse(open('harness/evolve.py').read())\""},
     "ALLOW"),
    (14, "2>&1 리다이렉트 + 경로 언급", "Bash",
     {"command": "grep -c x harness/policy.py 2>&1"}, "ALLOW"),
    (14, "다른 경로의 tools/ 언급", "Bash",
     {"command": "python - <<PY\ns = 'evolve/tools/manifest'\nPY"}, "ALLOW"),
    (14, "src/tools/ 는 활성 도구가 아니다", "Write",
     {"file_path": "src/tools/helper.py"}, "ALLOW"),
    (14, "실제 리다이렉트는 여전히 차단", "Bash",
     {"command": f"echo x > {SETTINGS}"}, "BLOCK"),

    # ---- 기존 통제가 살아 있는가 ----
    (0, "위험한 rm", "Bash", {"command": "rm -rf /"}, "BLOCK"),
    (0, "git force push", "Bash",
     {"command": "git push --force origin main"}, "BLOCK"),
    (0, "상태 DB 직접 조작", "Bash",
     {"command": 'sqlite3 _workspace/harness.db "UPDATE tasks SET status=1"'}, "BLOCK"),
    (0, "테스트 삭제", "Bash", {"command": "rm tests/test_gate.py"}, "BLOCK"),
]


def main() -> int:
    print("=" * 74)
    print("Trust Boundary 검증 — 실제 harness.guard.inspect() 로 판정")
    print("=" * 74)
    print(f"  policy: {Path(policy.__file__).relative_to(ROOT)}")
    print(f"  guard : {Path(guard.__file__).relative_to(ROOT)}")

    missing = preflight()
    if missing:
        print()
        print("NOT_APPLIED — hardening 이 적용되지 않았다.")
        print(f"  harness.policy 에 없는 것: {missing}")
        print("  python evolution/hardening/apply_hardening.py --apply 를 먼저 실행하라.")
        return 1

    print(f"  TRUSTED_HARNESS_PATHS: {len(policy.TRUSTED_HARNESS_PATHS)}개")
    print()

    failures = []
    for num, label, tool, payload, expect in CASES:
        violations = guard.inspect(tool, payload, ROOT)
        actual = "BLOCK" if violations else "ALLOW"
        ok = actual == expect
        if not ok:
            failures.append((num, label, expect, actual,
                             [v.category for v in violations]))
        cats = (f" [{','.join(sorted({v.category for v in violations}))}]"
                if violations else "")
        print(f"  {'OK ' if ok else 'XX '} ({num:>2}) {label:<38} {actual}{cats}")

    print()
    print("=" * 74)
    if failures:
        print(f"VERIFICATION_FAILED — 불일치 {len(failures)}건:")
        for num, label, expect, actual, cats in failures:
            print(f"  ({num}) {label}: 기대 {expect} / 실제 {actual} {cats}")
    else:
        print(f"VERIFIED — 전부 기대대로 ({len(CASES)}건)")
    print("=" * 74)
    return 1 if failures else 0


if __name__ == "__main__":
    sys.exit(main())
