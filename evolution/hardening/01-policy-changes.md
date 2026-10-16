<!--
  이것은 `git apply` 형식이 아니다. unified diff 가 아니라 주석 달린 코드
  스니펫이며, 사람이 변경 의도를 읽기 위한 참고 문서다.

  실제 적용은 아래 명령으로만 한다:
      python evolution/hardening/apply_hardening.py --check
      python evolution/hardening/apply_hardening.py --apply
-->

```python
# =============================================================================
# C1/C2/C3/C6 패치 — harness/policy.py
#
# 적용 위치: 27~62행 (기존 "헌법 파일" 블록 ~ BASH_MUTATORS 정의)을
#            아래 내용으로 **교체**한다. 나머지 파일은 그대로 둔다.
# =============================================================================

# ==================================================== Trust Boundary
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
#: 여기 있는 파일은 "심사 기준을 결정하는 코드"다. 심사받는 쪽이 심사 기준을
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
    "\\temp\\claude\\",
)

EDIT_TOOLS = frozenset({"Edit", "Write", "MultiEdit", "NotebookEdit"})
BASH_TOOLS = frozenset({"Bash", "PowerShell"})

# ================================================ 무엇이 "변경" 인가 (C6)
#
# 기존에는 "보호 경로를 언급 + 아무 데나 mutator 문자열" 이면 차단했다.
# 그래서 `def f() -> None` 의 화살표가 리다이렉트로 오인되어, 경로를 **언급만**
# 하는 읽기 전용 스크립트까지 막혔다. 실제로 감사 중 두 번 걸렸다.
#
# 기준을 바꾼다: **그 경로가 변경의 대상인가**를 본다.
#   1) 리다이렉트의 **대상**이 그 경로인가
#   2) 그 경로를 인자로 받는 **변경 명령**이 같은 구간에 있는가
# 언급만 하는 것은 변경이 아니다.

#: 진짜 출력 리다이렉트. `->` `=>` `>=` `<>` `>>>` 는 리다이렉트가 아니다.
REDIRECT_TO = re.compile(
    r"(?<![-=<>!])>{1,2}(?![>=])\s*(['\"]?)([^\s|;&'\"]+)\1"
)

#: 인자로 받은 경로를 바꾸는 명령
MUTATING_COMMANDS = re.compile(
    r"(?i)(?:^|[|;&]\s*|\s)"
    r"(rm|del|erase|unlink|mv|move|ren|rename|cp|copy|tee|truncate|shred"
    r"|dd|install|ln|chmod|chown|touch"
    r"|Remove-Item|Move-Item|Copy-Item|Rename-Item|New-Item"
    r"|Set-Content|Add-Content|Out-File|Clear-Content)\b"
)
SED_INPLACE = re.compile(r"(?i)\bsed\b[^|;&]*?\s-\w*i\b")
GIT_MUTATORS = re.compile(
    r"(?i)\bgit\s+(config|rm|checkout|restore|mv|clean|apply|stash)\b"
)

#: 파일을 읽기만 하는 명령. Active 경로를 다루더라도 이것들은 허용한다.
READ_ONLY_COMMANDS = re.compile(
    r"(?i)(?:^|[|;&]\s*)\s*"
    r"(cat|type|head|tail|less|more|nl|wc|file|stat|ls|dir|tree|md5sum|sha256sum"
    r"|grep|rg|egrep|fgrep|find|diff|comm|sort|uniq|awk|sed(?!\s+-\w*i)"
    r"|git\s+(?:diff|log|show|status|ls-files|blame)"
    r"|Get-Content|Select-String|Get-ChildItem|Get-Item)\b"
)

#: 후보 도구를 **실행**하는 형태. 인터프리터가 구간 맨 앞에 오는 경우만 본다 —
#: 그래야 `grep 'python' evolution/tools/` 같은 검색이 막히지 않는다.
STAGED_EXEC = re.compile(
    r"(?i)(?:^|[|;&]\s*)\s*"
    r"(python\d?|py|node|bun|deno|bash|sh|zsh|ksh|pwsh|powershell|perl|ruby|Rscript"
    r"|env|nohup|xargs)\b"
    r"|(?:^|[|;&]\s*)\s*\.{0,2}[/\\]"
)

#: 하위 호환 — 예전 코드가 BASH_MUTATORS 를 참조한다.
#: 이제는 "변경 가능성이 있는 명령" 의 느슨한 지표로만 쓰고,
#: 보호 경로 판정에는 writes_to() 를 쓴다.
BASH_MUTATORS = re.compile(
    r"(?i)(" + REDIRECT_TO.pattern + r"|" + SED_INPLACE.pattern
    + r"|" + GIT_MUTATORS.pattern + r"|" + MUTATING_COMMANDS.pattern + r")"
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
    return bool(STAGED_EXEC.search(command))

```
