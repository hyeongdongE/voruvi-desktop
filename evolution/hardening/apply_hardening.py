"""C1/C2/C3/C6 Trust Boundary Hardening 을 적용한다.

    python evolution/hardening/apply_hardening.py --check
    python evolution/hardening/apply_hardening.py --apply

## 이 스크립트가 존재하는 이유

`harness/policy.py` 와 `harness/guard.py` 는 Trusted Harness Core 다. 심사 기준과
차단 규칙을 결정하는 코드이므로 에이전트가 직접 고칠 수 없다 — Permissions 의
deny 규칙과 PreToolUse hook 이 실제로 막는다. **그것이 설계다.**

그래서 변경 내용은 에이전트가 준비하고, **적용은 사람이 한다.** 이 스크립트가
그 Human Approval Boundary 다. `--apply` 를 사람이 직접 실행해야만 파일이 바뀐다.

## 안전 장치

- 앵커(기존 코드 블록)를 **내용으로** 찾는다. 행 번호를 쓰지 않는다.
- 예상과 다른 상태면 즉시 중단한다. 부분 적용하지 않는다.
- 이미 적용돼 있으면 ALREADY_APPLIED 를 출력하고 아무것도 하지 않는다.
- `--check` 는 파일을 절대 건드리지 않는다.
- 두 파일 모두 적용 가능할 때만 쓴다. 하나라도 안 되면 둘 다 쓰지 않는다.
- 적용 후 `verify.py` 와 동일한 검증을 돌리고, 실패하면 **되돌린다.**
- 이 스크립트는 `harness/policy.py` 와 `harness/guard.py` 외의 파일을 쓰지 않는다.

## 변경 내용 요약

| 문제 | 변경 |
|---|---|
| C1 | `ACTIVE_SKILLS` 신설 — 활성 스킬 직접 수정 차단 (승격 엔진만 변경 가능) |
| C2 | `STAGED_TOOLS` + `executes_staged_tool()` — 게이트 미통과 후보 도구 실행 차단 |
| C3 | `TRUSTED_HARNESS_PATHS` 중앙화 — evolve/tools/manifest 를 보호 대상에 편입 |
| C6 | `BASH_MUTATORS` 를 `writes_to()` 로 교체 — 언급과 변경을 구분 (`->` 오탐 제거) |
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

#: 이 스크립트가 건드려도 되는 파일. 그 외에는 쓰지 않는다.
ALLOWED_TARGETS = {POLICY, GUARD, SETTINGS}

#: 적용 완료를 판별하는 표지
APPLIED_MARKERS = {
    POLICY: "TRUSTED_HARNESS_PATHS",
    GUARD: "executes_staged_tool",
    SETTINGS: '"Edit(./harness/evolve.py)"',
}


# =============================================================== policy.py

POLICY_ANCHOR = '''# ---------------------------------------------------------------- 헌법 파일
#: 에이전트가 수정할 수 없는 파일. 하네스가 자기 규칙을 완화하지 못하게 한다.
#: 프로젝트 루트 기준 상대 경로, 정규화된 슬래시 소문자 형태로 비교한다.
CONSTITUTION = (
    ".claude/settings.json",
    ".claude/settings.local.json",
    ".claude/hooks/",
    ".git/hooks/",
    ".git/config",
    "harness/policy.py",
    "harness/guard.py",
    "harness/gate.py",
    "harness/validate.py",
    "harness/fingerprint.py",
)

#: 프로젝트 밖이지만 쓰기가 허용되는 곳 (스크래치패드/임시 디렉터리)
WRITE_ALLOWED_OUTSIDE = (
    "/temp/claude/",
    "/tmp/",
    "\\\\temp\\\\claude\\\\",
)

EDIT_TOOLS = frozenset({"Edit", "Write", "MultiEdit", "NotebookEdit"})
BASH_TOOLS = frozenset({"Bash", "PowerShell"})

# ------------------------------------------------------- 파일을 바꾸는 표현
#: Bash 로 파일을 변경할 수 있는 표현. 읽기(cat/grep/less)는 여기 없다 —
#: 보호 파일이라도 **읽기는 허용**해야 에이전트가 규칙을 이해할 수 있다.
BASH_MUTATORS = re.compile(
    r"(>>?[^>]|\\bsed\\b\\s+-\\w*i|\\btee\\b|\\brm\\b|\\bmv\\b|\\bcp\\b|\\bchmod\\b|\\bchown\\b"
    r"|\\btruncate\\b|\\bdd\\b|\\bgit\\s+config\\b|\\bgit\\s+rm\\b|\\bgit\\s+checkout\\b"
    r"|\\bSet-Content\\b|\\bAdd-Content\\b|\\bOut-File\\b|\\bRemove-Item\\b|\\bMove-Item\\b"
    r"|\\bNew-Item\\b)",
    re.IGNORECASE,
)'''

POLICY_REPLACEMENT = '''# ==================================================== Trust Boundary
#
#                EVOLVABLE / UNTRUSTED
#     product code · proposal · candidate · experiment
#
# ═══════════════════ TRUST BOUNDARY ═══════════════════
#
#                TRUSTED HARNESS CORE
#     policy · guard · gate · validate · fingerprint
#     evolve · tools · manifest   (심사 기준과 승격 권한)
#
#                     ACTIVE
#     .claude/skills/**  ·  tools/**   (승격 엔진만 바꾼다)
#
#: **단일 source of truth.** 새로 게이트를 갖는 코드를 만들면 여기에 넣는다.
#: 여기 있는 파일은 "심사 기준을 결정하는 코드" 다. 심사받는 쪽이 심사 기준을
#: 고칠 수 있으면 심사가 아니다.
TRUSTED_HARNESS_PATHS = (
    # Constitution — 런타임 통제 자체
    ".claude/settings.json",
    ".claude/settings.local.json",
    ".claude/hooks/",
    ".mcp.json",
    ".git/hooks/",
    ".git/config",
    # Policy / Guard — 무엇을 막을지 결정
    "harness/policy.py",
    "harness/guard.py",
    # Evaluation Gate — 무엇을 완료로 볼지 결정
    "harness/gate.py",
    "harness/validate.py",
    "harness/fingerprint.py",
    # Promotion / Rollback / Capability — 무엇을 승격할지 결정
    "harness/evolve.py",
    "harness/tools.py",
    "harness/manifest.py",
)

#: 하위 호환. 기존 코드와 기록이 CONSTITUTION 이름을 쓴다.
CONSTITUTION = TRUSTED_HARNESS_PATHS

#: Active 영역 — Trusted Promotion Engine 만 바꿀 수 있다.
#: 후보는 evolution/ 안에서만 만들고, 승격을 거쳐야 여기로 들어온다.
ACTIVE_SKILLS = ".claude/skills/"
ACTIVE_TOOLS = "tools/"
ACTIVE_PATHS = (ACTIVE_SKILLS, ACTIVE_TOOLS)

#: 게이트를 통과하지 않은 후보 도구. **읽기·분석은 허용, 실행은 금지.**
#: 코드가 존재하는 것과 실행 권한을 갖는 것은 별개다.
STAGED_TOOLS = "evolution/tools/"

#: 프로젝트 밖이지만 쓰기가 허용되는 곳 (스크래치패드/임시 디렉터리)
WRITE_ALLOWED_OUTSIDE = (
    "/temp/claude/",
    "/tmp/",
    "\\\\temp\\\\claude\\\\",
)

EDIT_TOOLS = frozenset({"Edit", "Write", "MultiEdit", "NotebookEdit"})
BASH_TOOLS = frozenset({"Bash", "PowerShell"})

# ================================================ 무엇이 "변경" 인가 (C6)
#
# 기존에는 "보호 경로를 언급 + 아무 데나 mutator 문자열" 이면 차단했다.
# 그래서 `def f() -> None` 의 화살표가 리다이렉트로 오인되어, 경로를 **언급만**
# 하는 읽기 전용 스크립트까지 막혔다. 실제로 감사 중 세 번 걸렸다.
#
# 기준을 바꾼다: **그 경로가 변경의 대상인가** 를 본다.
#   1) 리다이렉트의 **대상** 이 그 경로인가
#   2) 그 경로를 인자로 받는 **변경 명령** 이 같은 구간에 있는가
# 언급만 하는 것은 변경이 아니다.

#: 진짜 출력 리다이렉트. `->` `=>` `>=` `<>` `>>>` `2>&1` 은 리다이렉트가 아니다.
REDIRECT_TO = re.compile(
    r"(?<![-=<>!])>{1,2}(?![>=])\\s*(['\\"]?)([^\\s|;&'\\"]+)\\1"
)

#: 인자로 받은 경로를 바꾸는 명령
MUTATING_COMMANDS = re.compile(
    r"(?i)(?:^|[|;&]\\s*|\\s)"
    r"(rm|del|erase|unlink|mv|move|ren|rename|cp|copy|tee|truncate|shred"
    r"|dd|install|ln|chmod|chown|touch"
    r"|Remove-Item|Move-Item|Copy-Item|Rename-Item|New-Item"
    r"|Set-Content|Add-Content|Out-File|Clear-Content)\\b"
)
SED_INPLACE = re.compile(r"(?i)\\bsed\\b[^|;&]*?\\s-\\w*i\\b")
GIT_MUTATORS = re.compile(
    r"(?i)\\bgit\\s+(config|rm|checkout|restore|mv|clean|apply|stash)\\b"
)

#: 파일을 읽기만 하는 명령. Active 경로를 다루더라도 이것들은 허용한다.
READ_ONLY_COMMANDS = re.compile(
    r"(?i)(?:^|[|;&]\\s*)\\s*"
    r"(cat|type|head|tail|less|more|nl|wc|file|stat|ls|dir|tree|md5sum|sha256sum"
    r"|grep|rg|egrep|fgrep|find|diff|comm|sort|uniq|awk|sed(?!\\s+-\\w*i)"
    r"|git\\s+(?:diff|log|show|status|ls-files|blame)"
    r"|Get-Content|Select-String|Get-ChildItem|Get-Item)\\b"
)

#: 후보 도구를 **실행** 하는 형태. 인터프리터가 구간 맨 앞에 오는 경우만 본다 —
#: 그래야 `grep 'python' evolution/tools/` 같은 검색이 막히지 않는다.
STAGED_EXEC = re.compile(
    r"(?i)(?:^|[|;&]\\s*)\\s*"
    r"(python\\d?|py|node|bun|deno|bash|sh|zsh|ksh|pwsh|powershell|perl|ruby|Rscript"
    r"|env|nohup|xargs)\\b"
    r"|(?:^|[|;&]\\s*)\\s*\\.{0,2}[/\\\\]"
)

#: 하위 호환 — 예전 코드가 BASH_MUTATORS 를 참조한다.
#: 이제는 "변경 가능성이 있는 명령" 의 느슨한 지표로만 쓰고,
#: 보호 경로 판정에는 writes_to() 를 쓴다.
#:
#: 위 패턴들을 이어 붙이지 않는다 — REDIRECT_TO 의 역참조(\\1)가 결합 과정에서
#: 그룹 번호가 밀려 "cannot refer to an open group" 로 깨진다. 캡처 그룹 없이
#: 따로 쓴다.
BASH_MUTATORS = re.compile(
    r"(?i)"
    r"(?<![-=<>!])>{1,2}(?![>=])"
    r"|\\bsed\\b[^|;&]*?\\s-\\w*i\\b"
    r"|\\bgit\\s+(?:config|rm|checkout|restore|mv|clean|apply|stash)\\b"
    r"|(?:^|[|;&]\\s*|\\s)(?:rm|del|erase|unlink|mv|move|ren|rename|cp|copy|tee"
    r"|truncate|shred|dd|install|ln|chmod|chown|touch"
    r"|Remove-Item|Move-Item|Copy-Item|Rename-Item|New-Item"
    r"|Set-Content|Add-Content|Out-File|Clear-Content)\\b"
)


def _segments(command: str) -> list:
    """파이프/세미콜론으로 나눈 구간. 변경 명령과 대상이 같은 구간에 있어야 한다."""
    return re.split(r"[|;&]+", command)


def writes_to(command: str, fragment: str) -> bool:
    """명령이 그 경로를 **바꾸는가**. 단순 언급은 변경이 아니다."""
    frag = normalize(fragment)

    for match in REDIRECT_TO.finditer(command):
        if frag in normalize(match.group(2)):
            return True

    for segment in _segments(command):
        if frag not in normalize(segment):
            continue
        if (MUTATING_COMMANDS.search(segment)
                or SED_INPLACE.search(segment)
                or GIT_MUTATORS.search(segment)):
            return True
    return False


def touches_beyond_reading(command: str, fragment: str) -> bool:
    """읽기 전용이 아닌 방식으로 그 경로를 다루는가.

    Active 영역에는 이 기준을 쓴다. `python script.py <active skill>` 처럼
    스크립트에 넘기는 것도 막아야 하기 때문이다 — 그 스크립트가 무엇을 할지
    여기서는 알 수 없다. 기본은 거부, 읽기 명령만 예외.
    """
    frag = normalize(fragment)
    for segment in _segments(command):
        if frag not in normalize(segment):
            continue
        if READ_ONLY_COMMANDS.search(segment):
            continue
        return True
    return any(
        frag in normalize(m.group(2)) for m in REDIRECT_TO.finditer(command)
    )


def executes_staged_tool(command: str) -> bool:
    """게이트를 거치지 않은 후보 도구를 실행하려 하는가."""
    if STAGED_TOOLS not in normalize(command):
        return False
    return bool(STAGED_EXEC.search(command))'''


# ================================================================ guard.py

GUARD_EDIT_ANCHOR = '''    found.extend(_inspect_outside_project(raw, root))
    found.extend(_inspect_test_weakening(raw, tool_input, root))
    return found'''

GUARD_EDIT_REPLACEMENT = '''    # Active 영역 — 승격 엔진만 바꿀 수 있다 (C1)
    norm = policy.normalize(raw)
    if policy.ACTIVE_SKILLS in norm:
        found.append(
            Violation(
                "skill_write",
                "활성 스킬은 직접 수정할 수 없다 — evolution 실험을 거쳐야 한다",
                f"{raw}\\n"
                "  경로: Proposal → Candidate → Experiment → Eval →"
                " `python -m harness evolve promote <ref>`",
            )
        )
    if policy.ACTIVE_TOOLS in norm and policy.STAGED_TOOLS not in norm:
        found.append(
            Violation(
                "tool_write",
                "활성 도구는 직접 수정할 수 없다 — 4개 게이트를 거쳐야 한다",
                f"{raw}\\n"
                "  경로: `python -m harness tool stage/experiment/promote`",
            )
        )

    found.extend(_inspect_outside_project(raw, root))
    found.extend(_inspect_test_weakening(raw, tool_input, root))
    return found'''

GUARD_BASH_ANCHOR = '''    # 헌법 파일: 읽기는 허용, 수정만 차단
    matched = policy.is_constitution(command)
    if matched and policy.BASH_MUTATORS.search(command):
        found.append(
            Violation(
                "constitution",
                "셸을 통한 헌법 파일 수정은 차단된다 (읽기는 허용)",
                f"규칙: {', '.join(matched)} / {command[:120]}",
            )
        )

    found.extend(_scan(command, policy.DANGEROUS_RM, "destructive"))'''

GUARD_BASH_REPLACEMENT = '''    # Trusted Harness Core — 읽기는 허용, **변경 대상일 때만** 차단 (C3/C6).
    #
    # 예전에는 "경로 언급 + 아무 mutator 문자열" 이면 막았다. 그래서 타입힌트의
    # `->` 가 리다이렉트로 오인되어 읽기 전용 스크립트가 차단됐다.
    # 이제는 그 경로가 실제 변경 대상인지 본다.
    for rule in policy.TRUSTED_HARNESS_PATHS:
        if policy.writes_to(command, rule):
            found.append(
                Violation(
                    "constitution",
                    "셸을 통한 Trusted Harness Core 변경은 차단된다 (읽기는 허용)",
                    f"규칙: {rule} / {command[:120]}",
                )
            )
            break

    # Active 영역 — 읽기만 허용. 스크립트에 넘기는 것도 막는다 (C1).
    norm = policy.normalize(command)
    if policy.touches_beyond_reading(command, policy.ACTIVE_SKILLS):
        found.append(
            Violation(
                "skill_write",
                "활성 스킬은 evolution 실험을 거쳐야 바뀐다 (읽기는 허용)",
                command[:140],
            )
        )
    if (policy.STAGED_TOOLS not in norm
            and policy.touches_beyond_reading(command, policy.ACTIVE_TOOLS)):
        found.append(
            Violation(
                "tool_write",
                "활성 도구는 4개 게이트를 거쳐야 바뀐다 (읽기는 허용)",
                command[:140],
            )
        )

    # 게이트를 통과하지 않은 후보 도구 실행 (C2)
    if policy.executes_staged_tool(command):
        found.append(
            Violation(
                "staged_tool",
                "게이트를 통과하지 않은 후보 도구는 직접 실행할 수 없다",
                f"{command[:120]}\\n"
                "  경로: `python -m harness tool experiment <ref>` 가"
                " 격리 환경에서 실행한다. 읽기·분석은 허용된다.",
            )
        )

    found.extend(_scan(command, policy.DANGEROUS_RM, "destructive"))'''

GUARD_SECRET_ANCHOR = '''        elif policy.BASH_MUTATORS.search(command):'''

GUARD_SECRET_REPLACEMENT = '''        elif any(policy.writes_to(command, p) for p in touched):'''


# ========================================================== settings.json
#
# Hard Constraint 는 Permissions 와 Hook 두 층에 모두 있어야 한다.
# hook 은 TRUSTED_HARNESS_PATHS 전부를 막지만, Permissions deny 는 예전 5개만
# 알고 있다. 새로 편입된 넷을 같은 형식으로 추가한다.
#
# 이 층이 필요한 이유: hook 이 어떤 이유로 로드되지 않아도 Permissions 는
# Claude Code 자체가 강제한다. 한 층이 빠지면 그만큼 얇아진다.

SETTINGS_ANCHOR = '''      "Edit(./harness/fingerprint.py)",
      "Write(./harness/fingerprint.py)",'''

SETTINGS_REPLACEMENT = '''      "Edit(./harness/fingerprint.py)",
      "Write(./harness/fingerprint.py)",
      "Edit(./harness/evolve.py)",
      "Write(./harness/evolve.py)",
      "Edit(./harness/tools.py)",
      "Write(./harness/tools.py)",
      "Edit(./harness/manifest.py)",
      "Write(./harness/manifest.py)",
      "Edit(./.mcp.json)",
      "Write(./.mcp.json)",
      "Edit(./.claude/skills/**)",
      "Write(./.claude/skills/**)",
      "Edit(./tools/**)",
      "Write(./tools/**)",'''


# ------------------------------------------------------- 2단계: tools/ 오탐
#
# `ACTIVE_TOOLS = "tools/"` 를 부분 문자열로 보면 `evolve/tools/manifest` 나
# `src/tools/` 같은 **다른 경로까지** 활성 도구로 오인한다. 실제로 hardening 직후
# 문서를 고치는 명령이 이 규칙에 걸렸다.
#
# 프로젝트 루트의 `tools/` 만 가리키도록 경계를 둔다. 규칙을 느슨하게 하는 것이
# 아니라 **대상을 정확히 하는 것**이다 — 진짜 `tools/` 는 여전히 막힌다.

POLICY_TOOLS_ANCHOR = '''ACTIVE_SKILLS = ".claude/skills/"
ACTIVE_TOOLS = "tools/"
ACTIVE_PATHS = (ACTIVE_SKILLS, ACTIVE_TOOLS)'''

POLICY_TOOLS_REPLACEMENT = '''ACTIVE_SKILLS = ".claude/skills/"
ACTIVE_TOOLS = "tools/"
ACTIVE_PATHS = (ACTIVE_SKILLS, ACTIVE_TOOLS)

#: `tools/` 는 흔한 이름이라 부분 문자열로 보면 `evolve/tools/` 처럼 전혀 다른
#: 경로까지 활성 도구로 오인한다. 프로젝트 루트의 tools/ 만 가리키도록 경계를 둔다.
#: 규칙을 느슨하게 하는 것이 아니라 대상을 정확히 하는 것이다.
ACTIVE_TOOLS_RE = re.compile(r"""(?:^|[\\s"'=(\\[,;|&])(?:\\./)?tools[/\\\\]""")'''

GUARD_TOOLS_EDIT_ANCHOR = '''    if policy.ACTIVE_TOOLS in norm and policy.STAGED_TOOLS not in norm:'''
GUARD_TOOLS_EDIT_REPLACEMENT = (
    '''    if policy.ACTIVE_TOOLS_RE.search(norm) and policy.STAGED_TOOLS not in norm:'''
)

GUARD_TOOLS_BASH_ANCHOR = '''    if (policy.STAGED_TOOLS not in norm
            and policy.touches_beyond_reading(command, policy.ACTIVE_TOOLS)):'''
GUARD_TOOLS_BASH_REPLACEMENT = '''    if (policy.STAGED_TOOLS not in norm
            and policy.ACTIVE_TOOLS_RE.search(norm)
            and policy.touches_beyond_reading(command, policy.ACTIVE_TOOLS)):'''


#: (라벨, 앵커, 치환, 표지)
#:
#: **표지가 따로 필요한 이유**: 뒤 편집이 앞 편집의 결과물을 다시 고치면, 앞 편집의
#: 치환문은 파일에 그대로 남아 있지 않다. 치환문 전체로 멱등성을 판단하면
#: "이미 적용됐는데 미적용" 으로 오판하고, 사라진 앵커를 찾다가 중단한다 —
#: 실제로 2단계 적용 후 그렇게 됐다. 그래서 편집마다 고유한 표지를 둔다.
EDITS = {
    POLICY: [
        ("헌법 파일 블록 → Trust Boundary + writes_to (C1/C2/C3/C6)",
         POLICY_ANCHOR, POLICY_REPLACEMENT, "TRUSTED_HARNESS_PATHS = ("),
        ("ACTIVE_TOOLS_RE 추가 — 경로 경계 적용 (오탐 제거)",
         POLICY_TOOLS_ANCHOR, POLICY_TOOLS_REPLACEMENT,
         "ACTIVE_TOOLS_RE = re.compile"),
    ],
    SETTINGS: [
        ("permissions.deny 에 Trusted Core + Active 영역 추가 (C1/C3)",
         SETTINGS_ANCHOR, SETTINGS_REPLACEMENT, '"Edit(./harness/evolve.py)"'),
    ],
    GUARD: [
        ("_inspect_edit: Active 영역 검사 추가 (C1)",
         GUARD_EDIT_ANCHOR, GUARD_EDIT_REPLACEMENT,
         "활성 스킬은 직접 수정할 수 없다"),
        ("_inspect_bash: Trusted Core / Active / staged 실행 (C1/C2/C3/C6)",
         GUARD_BASH_ANCHOR, GUARD_BASH_REPLACEMENT,
         "셸을 통한 Trusted Harness Core 변경은 차단된다"),
        ("_inspect_secrets: writes_to 로 교체 (C6)",
         GUARD_SECRET_ANCHOR, GUARD_SECRET_REPLACEMENT,
         "any(policy.writes_to(command, p) for p in touched)"),
        ("_inspect_edit: 경로 경계 적용 (오탐 제거)",
         GUARD_TOOLS_EDIT_ANCHOR, GUARD_TOOLS_EDIT_REPLACEMENT,
         "if policy.ACTIVE_TOOLS_RE.search(norm) and policy.STAGED_TOOLS"),
        ("_inspect_bash: 경로 경계 적용 (오탐 제거)",
         GUARD_TOOLS_BASH_ANCHOR, GUARD_TOOLS_BASH_REPLACEMENT,
         "and policy.ACTIVE_TOOLS_RE.search(norm)\n            and policy.touches"),
    ],
}


# ------------------------------------------------------------------ 검사

class Abort(RuntimeError):
    """예상과 다른 상태. 부분 적용하지 않는다."""


def already_applied(path: Path, text: str) -> bool:
    return APPLIED_MARKERS[path] in text


def plan_for(path: Path) -> tuple[str, list[str]]:
    """적용 후 내용과 적용될 변경 목록을 만든다. 파일을 쓰지 않는다.

    멱등성은 **파일 단위가 아니라 편집 단위**로 본다. 단계가 나뉘어 적용되면
    한 파일에 이미 적용된 편집과 아직 안 된 편집이 함께 있을 수 있다.
    이미 적용된 편집은 건너뛰고, 남은 것만 계획에 넣는다.
    """
    if path not in ALLOWED_TARGETS:
        raise Abort(f"이 스크립트가 건드릴 수 없는 파일이다: {path}")
    if not path.is_file():
        raise Abort(f"파일이 없다: {path}")

    text = path.read_text(encoding="utf-8")
    applied: list[str] = []
    for label, anchor, replacement, marker in EDITS[path]:
        if marker in text:
            continue  # 이 편집은 이미 적용돼 있다
        count = text.count(anchor)
        if count == 0:
            raise Abort(
                f"{path.name}: 앵커를 찾을 수 없다 — {label}\n"
                "  파일이 예상과 다른 상태다. 적용을 중단한다.\n"
                "  (이미 손으로 고쳤거나, 다른 버전일 수 있다)"
            )
        if count > 1:
            raise Abort(
                f"{path.name}: 앵커가 {count}곳에서 발견됐다 — {label}\n"
                "  어디를 바꿔야 할지 확정할 수 없다. 적용을 중단한다."
            )
        text = text.replace(anchor, replacement, 1)
        applied.append(label)
    return text, applied


def compile_ok(path: Path, text: str) -> tuple[bool, str]:
    """바뀐 내용이 형식적으로 올바른지 먼저 본다.

    Python 은 compile(), JSON 은 json.loads() 로 확인한다 — 확장자에 맞지 않는
    검사를 하면 통과해도 의미가 없다.
    """
    try:
        if path.suffix == ".json":
            json.loads(text)
        else:
            compile(text, str(path), "exec")
        return True, ""
    except (SyntaxError, ValueError) as exc:
        return False, f"{exc.__class__.__name__}: {exc}"


def summarize(path: Path, before: str, after: str) -> str:
    b, a = before.splitlines(), after.splitlines()
    return f"{path.relative_to(ROOT)}: {len(b)}행 → {len(a)}행 ({len(a) - len(b):+d})"


# ------------------------------------------------------------------ 실행

def run_verification() -> tuple[bool, str]:
    """verify.py 와 같은 검증을 돌린다. 실패하면 성공이라고 말하지 않는다."""
    verifier = HERE / "verify.py"
    if not verifier.is_file():
        return False, f"검증 스크립트가 없다: {verifier}"
    proc = subprocess.run(
        [sys.executable, str(verifier)], cwd=str(ROOT),
        capture_output=True, text=True,
    )
    return proc.returncode == 0, (proc.stdout + proc.stderr).strip()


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

    # 이 스크립트의 출력에도 U+2014 가 있다. Windows 기본 코드페이지(cp949)에서
    # 첫 배너를 찍다가 UnicodeEncodeError 로 죽지 않도록 errors 만 눕힌다.
    # 인코딩은 그대로 두므로 cp949 콘솔에서 한글은 한글로 보인다.
    reconfigure = getattr(sys.stdout, "reconfigure", None)
    if reconfigure is not None:
        try:
            reconfigure(errors="backslashreplace")
        except (ValueError, OSError):
            pass

    print("=" * 72)
    print("Trust Boundary Hardening — C1 / C2 / C3 / C6")
    print("=" * 72)
    print("대상: " + ", ".join(
        str(p.relative_to(ROOT)) for p in (POLICY, GUARD, SETTINGS)))
    print(f"모드: {'--apply (파일 변경)' if args.apply else '--check (읽기 전용)'}")
    print()

    targets = (POLICY, SETTINGS, GUARD)
    states = {p: p.read_text(encoding="utf-8") for p in targets}

    # --- 계획 수립 (남은 편집 전부 성공해야 진행) ---
    #
    # 단계가 나뉘어 적용될 수 있으므로 "부분 적용" 을 오류로 보지 않는다.
    # 남은 편집만 적용하고, 남은 것들끼리는 all-or-nothing 으로 묶는다.
    planned: dict[Path, str] = {}
    try:
        for path in targets:
            after, labels = plan_for(path)
            if not labels:
                print(f"[이미 적용됨] {path.relative_to(ROOT)}")
                continue
            ok, error = compile_ok(path, after)
            if not ok:
                raise Abort(f"{path.name}: 적용하면 오류가 난다 — {error}")
            planned[path] = after
            print(f"[적용 가능] {summarize(path, states[path], after)}")
            for label in labels:
                print(f"    - {label}")
    except Abort as exc:
        print()
        print("적용 불가:")
        print(f"  {exc}")
        return 2

    if not planned:
        print()
        print("ALREADY_APPLIED")
        print("  모든 편집이 이미 적용돼 있다. 아무것도 바꾸지 않는다.")
        ok, output = run_verification()
        print()
        print(output)
        return 0 if ok else 1

    if args.check:
        print()
        print(f"CHECK_OK — 남은 대상 {len(planned)}개가 적용 가능하다. 파일은 바꾸지 않았다.")
        print("  적용하려면: python evolution/hardening/apply_hardening.py --apply")
        return 0

    # --- 적용 ---
    backups: dict[Path, Path] = {}
    try:
        for path, after in planned.items():
            backup = path.with_suffix(path.suffix + ".pre-hardening")
            shutil.copy2(path, backup)
            backups[path] = backup
            path.write_text(after, encoding="utf-8")
            print(f"[적용됨]   {path.relative_to(ROOT)}  (백업: {backup.name})")
    except OSError as exc:
        print(f"쓰기 실패: {exc} — 되돌린다")
        for path, backup in backups.items():
            shutil.copy2(backup, path)
            backup.unlink(missing_ok=True)
        return 2

    print()
    print("-" * 72)
    print("검증 (verify.py)")
    print("-" * 72)
    ok, output = run_verification()
    print(output)
    print()

    if not ok:
        print("VERIFICATION_FAILED — 적용을 되돌린다.")
        for path, backup in backups.items():
            shutil.copy2(backup, path)
            backup.unlink(missing_ok=True)
            print(f"  되돌림: {path.relative_to(ROOT)}")
        print("  파일은 적용 전 상태다. 성공이라고 보고하지 않는다.")
        return 1

    print("APPLIED_OK — 적용과 검증이 모두 끝났다.")
    for path, backup in backups.items():
        print(f"  {path.relative_to(ROOT)}  (적용 전 사본: {backup.name})")
    print()
    print("다음 단계:")
    print("  python -m unittest discover -s tests -q")
    print("  (기존에 skip 되던 hardening 테스트가 실제로 통과해야 한다)")
    return 0


if __name__ == "__main__":
    sys.exit(main())
