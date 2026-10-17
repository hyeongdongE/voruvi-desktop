"""하네스 헌법(constitution) — Hard Constraint 의 정의.

여기 있는 것은 **규칙 데이터**이고, 판정 로직은 `harness/guard.py` 에 있다.
둘 다 보호 대상이며, 에이전트가 수정할 수 없다.

## Soft Constraint 와 Hard Constraint

| | 어디에 | 누가 강제하나 | 어길 수 있나 |
|---|---|---|---|
| **Soft** | `CLAUDE.md`, `.claude/agents/*.md`, `.claude/skills/**` | 모델의 지시 준수 | **어길 수 있다** |
| **Hard** | Permissions, Hooks, 이 파일, `guard.py`, `gate.py`, `validate.py` | Claude Code 런타임 | 어길 수 없다 |

Soft 는 "그렇게 하라"고 부탁하는 것이고, Hard 는 도구 호출 자체가 거부되는 것이다.
**중요한 통제는 전부 Hard 쪽에 있어야 한다.** 프롬프트에만 적혀 있는 규칙은
언젠가 지켜지지 않는다고 가정하라.

## 이 정책의 한계

셸 명령을 완벽히 파싱하는 것은 불가능하다. 여기 있는 규칙은 실수와 손쉬운 우회를
막는 장치이지 샌드박스가 아니다. 진짜 격리가 필요하면 Docker 나 OS 권한을 써라.
"""

from __future__ import annotations

import fnmatch
import re
import sys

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
    # Company Gate / Authority — 회사 쪽 "심사 기준을 결정하는 코드".
    # 위 주석이 말한 "새로 게이트를 갖는 코드" 가 바로 이것들이다. 빠져 있는
    # 동안 guard 가 전부 ALLOW 했고, 감사가 사본에서 네 줄 편집으로
    # IDEA -> LAUNCHED 를 artifact 0건 / 승인 0건으로 통과시켰다.
    "company/state.py",        # 상태와 간선
    "company/gates.py",        # 전이별 요구·품질·신선도·승인 표
    "company/delivery_spine.py",  # SI Project delivery predicates called by Gate
    "company/planning_quality.py",  # SI planning predicates called by Gate
    "company/product_review_bridge.py",  # exact ProductSpec/Project Request Review input
    "company/clarifications.py",  # exact authenticated clarification evidence used by Gate
    "company/project_source_reuse.py",  # exact promoted source eligibility; Founder-approved dependency protection
    "company/adapters/engineering.py",  # source reuse Harness binding; Founder-approved dependency protection
    "company/freshness.py",    # 낡음 판정
    "company/approvals.py",    # 사람 승인 사안의 정의
    "company/evidence.py",     # 근거 충분성
    "company/contracts/",      # Artifact 계약
    "company/design/quality.py",   # Design Gate 판정
    "company/metrics/decision.py", # 측정 판정
    # G1 이 더한 판정 둘. ACP-0022 가 이 둘을 `.claude/settings.json` 의 deny
    # 목록에 넣었지만 그것은 **Edit/Write 도구만** 막는다. 셸 쓰기는 guard 가
    # 이 목록으로 판정하므로, 여기 없는 동안 `guard.inspect("Bash", ...)` 가
    # ALLOW 였다 — 심사받는 쪽이 심사 기준을 셸로 고칠 수 있는 상태였다.
    # 같은 누락으로 두 파일은 trust_root 해시 검사 밖에 있어 바뀌어도 복구
    # 장치가 모른다. 위 두 줄과 같은 종류의 코드이므로 같은 자리에 둔다.
    "company/product/lineage.py",  # PRODUCT_READY 소산·판정
    "company/research/necessity.py",  # 조사 필요성 판정
    # Stable V1 운영 계층 — 판정·복구 장치 (task #100 부트스트랩)
    "harness/promotion.py",
    "deploy/authority/source_snapshot.py",  # Worker source/CAS identity contract
    "harness/semantics.py",
    "harness/recovery.py",
    "harness/plane.py",
    "harness/trust_monotonic.py",
    "harness/state_digest.py",
    "harness/mutation_safety.py",
    "harness/tasks.py",
    "harness/self_integrity.py",
    "harness/trust_root_adoption.py",  # exact Review + HumanPrincipal baseline admission
    "harness/read_only_results.py",  # governed Product Review evidence admission
    "harness/dispatcher.py",  # automatic canonical Product FAIL Finding projection
    "harness/execution_authority.py",  # claims and current-source outcome admission
    "harness/source_root.py",  # canonical Project source selection; Founder-approved dependency protection
    # Founder-approved Phase6 Web authentication/receipt decision dependencies.
    "web_control_plane/operator_auth.py",
    "web_control_plane/server.py",
    "web_control_plane/sanctioned_commands.py",
    "web_control_plane/command_plane.py",
    "web_control_plane/__main__.py",
    "web_control_plane/__init__.py",
    "web_control_plane/human_principals.json",
    "supervisor/read_only_report.py",
    # Founder-approved Phase6 Provider execution integrity dependencies.
    "supervisor/__init__.py",
    "supervisor/cli.py",
    "supervisor/providers.py",
    "supervisor/provider_policy.py",
    "supervisor/adapters/__init__.py",
    "supervisor/adapters/base.py",
    "supervisor/adapters/codex.py",
    "supervisor/adapters/claude_code.py",
    "supervisor/adapters/isolated_worker.py",
    "supervisor/runtime_assignment.py",
    "supervisor/workspace.py",
    "supervisor/registry_client.py",
    "supervisor/artifacts.py",
    "supervisor/metrics.py",
    "supervisor/runner.py",
    "supervisor/capability.py",
    "supervisor/permission.py",
    "supervisor/analyze.py",
    "supervisor/project_execution.py",
    "supervisor/pipeline.py",
    "supervisor/authority.py",
    "supervisor/decide.py",
    "supervisor/display.py",
    "supervisor/team.py",
    "supervisor/telemetry.py",
    "registry/__init__.py",
    "registry/models.py",
    "registry/probes.py",
    "registry/store.py",
    "registry/integrity.py",
    "registry/catalog.py", "supervisor/selection.py", "web_control_plane/agent_registry.py",
    "registry/verify.py",
    "company_session/__init__.py",
    "company_session/store.py",
    "context_efficiency/__init__.py",
    "context_efficiency/broker.py",
    "context_efficiency/cache.py",
    "context_efficiency/lifecycle.py",
    "context_efficiency/models.py",
    "context_efficiency/planner.py",
    "context_efficiency/roi.py",
    "context_efficiency/runtime.py",
    "context_efficiency/skills.py",
    "context_efficiency/telemetry.py",
    "context_efficiency/test_planner.py",
    "context_efficiency/execution.py",
    "context_efficiency/assurance.py",
    "company/__init__.py",
    "company/db.py",
    "company/project_source.py",
    "company/browser_quality.py",
    "engineering_quality/__init__.py",
    "engineering_quality/metrics.py",
    "engineering_quality/source.py",
    "engineering_quality/delivery.py",
    "company/adapters/__init__.py",
    "company/design/__init__.py",
    "company/design/critic.py",
    "company/design/implementation.py",
    "company/design/journey.py",
    "company/design/lead.py",
    "company/design/lineage.py",
    "company/design/mcp.py",
    "company/design/motion.py",
    "company/design/references.py",
    "company/design/review.py",
    "company/design/router.py",
    "company/design/rules.py",
    "company/design/skills.py",
    "company/design/sources.py",
    "company/labels.py",
    "company/lifecycle.py",
    "company/metrics/__init__.py",
    "company/orchestrator.py",
    "company/planning/__init__.py",
    "company/planning/bundles.py",
    "company/planning/requirements.py",
    "company/planning/tiers.py",
    "company/planning/units.py",
    "company/planning_completion.py",
    "company/product/__init__.py",
    "company/product/inputs.py",
    "company/product/lead.py",
    "company/product/proposals.py",
    "company/product/skills.py",
    "company/product/synthesis.py",
    "company/research/__init__.py",
    "company/research/plan.py",
    "company/run_report.py",
    "engineering_quality/perspectives.py",
    "engineering_quality/policy.py",
    "registry/cli.py",
    "supervisor/browser_quality_bridge.py",
    "supervisor/product_review_bridge.py",
    "supervisor/research.py",
    "web_control_plane/read_only.py",
    "web_control_plane/work_request.py",
    "deploy/authority/launch_client.py",
    "deploy/authority/worker_launcher_entry.py",
    "deploy/authority/worker_workspace.py",
    "harness/db.py",
    "harness/states.py",
    "harness/verification_contract.py",
    "harness/verification_execution.py",
    "harness/verification_sandbox.py",
    "harness/verification_test_runner.py",
    "web_control_plane/verification.py",
    "supervisor/__pycache__/",
    "supervisor/adapters/__pycache__/",
    "registry/__pycache__/",
    "company_session/__pycache__/",
    "context_efficiency/__pycache__/",
    "deploy/authority/__pycache__/",
    "company/__pycache__/",
    "engineering_quality/__pycache__/",
    "company/adapters/__pycache__/",
    "company/design/__pycache__/",
    "company/metrics/__pycache__/",
    "company/planning/__pycache__/",
    "company/product/__pycache__/",
    "company/research/__pycache__/",
    "web_control_plane/__pycache__/",
    # 실행 지속성 계층 — 예산·lease·회수·정지 (#19). ACP-0011 이 이 둘을
    # `harness/cli.py` 의 착수 경로에 넣는다. 배선된 뒤에도 이 둘이 에이전트가
    # 고칠 수 있는 자리에 있으면, 헌법 파일인 `cli.py` 가 **약해진 관문을 그대로
    # 불러 준다** — 관문은 있는데 그 구현이 열려 있는 형태다. 실측(적용 전):
    # `guard.inspect("Write", "harness/governor.py")` 가 ALLOW 였고, 그 파일의
    # `MAX_LIVE_UNITS` 한 줄이면 동시 실행 한도가 사라진다.
    "harness/durable.py",
    "harness/governor.py",
    # 신뢰 패키지의 **적재·실행 표면**. 판정 코드가 아니라 판정 코드를 불러오는
    # 자리이고, 그래서 판정보다 먼저 돈다. 실측(합성 사본): `harness/__init__.py`
    # 에 세 줄(`from . import policy as _p; _p.CONSTITUTION = ()`)을 덧붙이면
    # `is_constitution` 이 31개에서 0개가 되고 policy·guard·promotion 편집이
    # 전부 ALLOW 로 뒤집혔다. `harness/cli.py` 는 `UNGATED_FUNCTIONS` 에 닿는
    # 함수를 덧붙일 수 있었고 둘 다 직접 편집이 허용돼 있었다. 승격 경로는
    # 이미 `judgement_targets()` 가 막았으므로 여기서 닫는 것은 **직접 편집**
    # 경로다.
    "harness/cli.py",
    "harness/__init__.py",
    #: 컴파일 캐시. **집행 코드를 가린다.** 실측: 머리 16바이트를 살린 채 몸통을
    #: 바꾼 .pyc 를 놓으면 소스가 그대로여도 파이썬은 바뀐 쪽을 들여온다.
    #: 훅이 guard 를, guard 가 policy 를 들여오므로 이 자리는 집행 프로세스
    #: 안이다. 여기 쓰기를 막는 것이 이 줄이고, 스냅샷에서 빼는 것은
    #: ACP-0007 갈래 A 다 — 둘이 같이 가야 오탐 없이 닫힌다.
    "harness/__pycache__/",
)

#: 하위 호환. 기존 코드와 기록이 CONSTITUTION 이름을 쓴다.
CONSTITUTION = TRUSTED_HARNESS_PATHS

#: Active 영역 — Trusted Promotion Engine 만 바꿀 수 있다.
#: 후보는 evolution/ 안에서만 만들고, 승격을 거쳐야 여기로 들어온다.
ACTIVE_SKILLS = ".claude/skills/"
ACTIVE_TOOLS = "tools/"
ACTIVE_PATHS = (ACTIVE_SKILLS, ACTIVE_TOOLS)

#: `tools/` 는 흔한 이름이라 부분 문자열로 보면 `evolve/tools/` 처럼 전혀 다른
#: 경로까지 활성 도구로 오인한다. 프로젝트 루트의 tools/ 만 가리키도록 경계를 둔다.
#: 규칙을 느슨하게 하는 것이 아니라 대상을 정확히 하는 것이다.
ACTIVE_TOOLS_RE = re.compile(r"""(?:^|[\s"'=(\[,;|&])(?:\./)?tools[/\\]""")

#: 게이트를 통과하지 않은 후보 도구. **읽기·분석은 허용, 실행은 금지.**
#: 코드가 존재하는 것과 실행 권한을 갖는 것은 별개다.
STAGED_TOOLS = "evolution/tools/"

#: 프로젝트 밖이지만 쓰기가 허용되는 곳 (스크래치패드/임시 디렉터리)
WRITE_ALLOWED_OUTSIDE = (
    "/temp/claude/",
    "/tmp/",
    "\\temp\\claude\\",
)

#: 실행자가 쓰는 상태 저장소. **헌법 파일이 아니다** — 코드가 아니라 근거이고
#: 승격·복구가 정상적으로 매번 바꾼다. `TRUSTED_HARNESS_PATHS` 에 넣으면
#: `_check_trust_root` 가 해시를 대조하다 늘 손상으로 답하고 `recovery` 가
#: 복원 대상으로 삼는다. 여기서 막는 것은 **셸을 통한 에이전트의 직접 쓰기**
#: 하나뿐이며, 프로그램 경로(`promotion._snapshot` 등)는 이 검사를 지나지 않는다.
STATE_STORE_PATHS = (
    "_workspace/lkg/",
    "_workspace/lkg-self/",
    "_workspace/promotions/",
    "_workspace/workers/",
    #: 실행 단위 기록 (`harness/durable.py`). 회수 상한의 근거는 DB 지만,
    #: 위조 기록을 **놓는 일 자체**를 막는 것은 이 한 줄뿐이다.
    "_workspace/execution/",
)


def root_shadows_stdlib(path: str) -> str | None:
    """저장소 **루트 최상위** 이름이 stdlib 모듈을 가리는가.

    가리는 것은 `sys.path` 앞자리에 놓이는 **최상위 이름** 하나다. 그래서 첫
    성분만 본다 — `harness/json.py` 는 패키지 안이라 가리지 못한다. 파일
    (`json.py`)과 패키지 디렉터리(`json/__init__.py`) 둘 다 가릴 수 있으므로
    확장자를 떼고 첫 성분으로 판정한다. 목록은 손으로 적지 않는다 —
    `sys.stdlib_module_names` 에게 묻는다.
    """
    norm = normalize(path).replace("\\", "/")
    parts = [seg for seg in norm.split("/") if seg not in ("", ".")]
    if not parts:
        return None
    stem = parts[0].split(".")[0]
    return stem if stem in sys.stdlib_module_names else None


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

#: 후보 도구를 **실행** 하는 형태. 인터프리터가 구간 맨 앞에 오는 경우만 본다 —
#: 그래야 `grep 'python' evolution/tools/` 같은 검색이 막히지 않는다.
STAGED_EXEC = re.compile(
    r"(?i)(?:^|[|;&\n]\s*)\s*"
    r"(python\d?|py|node|bun|deno|bash|sh|zsh|ksh|pwsh|powershell|perl|ruby|Rscript"
    r"|env|nohup|xargs)\b"
    r"|(?:^|[|;&\n]\s*)\s*\.{0,2}[/\\]"
)

#: 하위 호환 — 예전 코드가 BASH_MUTATORS 를 참조한다.
#: 이제는 "변경 가능성이 있는 명령" 의 느슨한 지표로만 쓰고,
#: 보호 경로 판정에는 writes_to() 를 쓴다.
#:
#: 위 패턴들을 이어 붙이지 않는다 — REDIRECT_TO 의 역참조(\1)가 결합 과정에서
#: 그룹 번호가 밀려 "cannot refer to an open group" 로 깨진다. 캡처 그룹 없이
#: 따로 쓴다.
BASH_MUTATORS = re.compile(
    r"(?i)"
    r"(?<![-=<>!])>{1,2}(?![>=])"
    r"|\bsed\b[^|;&]*?\s-\w*i\b"
    r"|\bgit\s+(?:config|rm|checkout|restore|mv|clean|apply|stash)\b"
    r"|(?:^|[|;&]\s*|\s)(?:rm|del|erase|unlink|mv|move|ren|rename|cp|copy|tee"
    r"|truncate|shred|dd|install|ln|chmod|chown|touch"
    r"|Remove-Item|Move-Item|Copy-Item|Rename-Item|New-Item"
    r"|Set-Content|Add-Content|Out-File|Clear-Content)\b"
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
                or GIT_MUTATORS.search(segment)
                or MUTATING_FIND.search(segment)):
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
        if _all_lines_read_only(segment):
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

# ------------------------------------------------------------- 위험한 삭제
DANGEROUS_RM = (
    # rm -rf / , rm -rf /* , rm -rf ~ , rm -rf $HOME
    (r"\brm\s+(-[a-z]*[rf][a-z]*\s+)+(/|/\*|~|\$HOME|%USERPROFILE%)(\s|$)",
     "루트 또는 홈 디렉터리 전체 삭제"),
    # rm -rf * / . / .. — 현재 디렉터리 통째로
    (r"\brm\s+(-[a-z]*[rf][a-z]*\s+)+(\*|\.|\.\.)(\s|$)",
     "현재 디렉터리 전체 삭제"),
    # .git 삭제 = 이력 파괴
    (r"\brm\s+(-[a-z]*\s+)*[^\s|;&]*\.git([/\\]|\s|$)", "git 저장소 삭제"),
    (r"\bRemove-Item\b[^|;&]*(-Recurse|-Force)[^|;&]*(\*|~|\$HOME|\.git)([/\\]|\s|$)",
     "PowerShell 재귀 강제 삭제"),
    (r"\brd\s+/s\s+/q\b", "Windows 재귀 강제 삭제"),
    (r"\bdel\s+/[fs]\s.*[/\\]\*", "Windows 와일드카드 강제 삭제"),
    (r":\(\)\s*\{.*\|\s*&\s*\}\s*;", "fork bomb"),
)

# ------------------------------------------------------------ git force push
FORCE_PUSH = (
    (r"\bgit\s+push\b[^|;&]*\s(--force|-f)(\s|$)", "git force push (원격 이력 파괴)"),
    (r"\bgit\s+push\b[^|;&]*\s--force-with-lease(\s|$)",
     "git force-with-lease push (원격 이력 재작성)"),
    (r"\bgit\s+push\b[^|;&]*\s\+[\w./-]+:", "refspec '+' 를 쓴 강제 push"),
    (r"\bgit\s+push\b[^|;&]*\s--delete(\s|$)", "원격 브랜치 삭제"),
)

# --------------------------------------------------------------- 비밀 정보
#: 자격증명이 들어 있는 파일. 부분 문자열이 아니라 정규식으로 잡는다 —
#: `.env` 를 단순 포함으로 보면 `.env.example`(문서)까지 막혀 정상 작업을 방해한다.
SECRET_PATH = re.compile(
    r"(?i)"
    r"(?<![\w.])\.env\b(?!\.(?:example|sample|template|dist|schema))"
    r"|\bid_rsa\b|\bid_ed25519\b"
    r"|\.credentials\.json\b"
    r"|\.aws[/\\]credentials\b"
    r"|(?<![\w])\.ssh[/\\]"
    r"|\.npmrc\b|\.pypirc\b|\.netrc\b"
    r"|\bsecrets?\.json\b"
)

#: 파일 내용을 읽어 화면에 띄우는 도구. 자격증명을 대화에 노출시킨다.
SECRET_READERS = re.compile(
    r"(?i)\b(cat|type|head|tail|less|more|strings|od|xxd|nl|"
    r"Get-Content|gc|Select-String)\b"
)

#: 비밀스러운 이름의 환경변수 참조 ($X, ${X}, %X%)
SECRET_ENV_REF = re.compile(
    r"(?i)(\$\{?|%)[A-Za-z_][A-Za-z0-9_]*"
    r"(secret|token|password|passwd|api_?key|access_key|credential)"
    r"[A-Za-z0-9_]*\}?%?"
)

#: 값을 출력하는 도구
ECHO_TOOLS = re.compile(r"(?i)\b(echo|printenv|env|printf|Write-Host|Write-Output)\b")

#: `printenv AWS_SECRET_ACCESS_KEY` 처럼 sigil 없이 이름만 오는 형태.
#: sigil 을 선택적으로 만들면 커밋 메시지의 "token" 같은 평범한 단어까지 걸리므로
#: 변수 이름을 인자로 받는 명령에 한정한다.
SECRET_ENV_BARE = re.compile(
    r"(?i)\b(printenv|Get-ChildItem\s+Env:)\s+\S*"
    r"(secret|token|password|passwd|api_?key|access_key|credential)\S*"
)

#: 명령줄에 그대로 들어온 자격증명 (붙여넣기 사고 방지)
SECRET_LITERALS = (
    (r"sk-ant-[A-Za-z0-9_\-]{16,}", "Anthropic API 키"),
    (r"\bgh[pousr]_[A-Za-z0-9]{20,}", "GitHub 토큰"),
    (r"\bAKIA[0-9A-Z]{16}\b", "AWS 액세스 키"),
    (r"\bxox[baprs]-[A-Za-z0-9-]{10,}", "Slack 토큰"),
    (r"-----BEGIN [A-Z ]*PRIVATE KEY-----", "개인 키"),
    (r"\beyJ[A-Za-z0-9_-]{10,}\.[A-Za-z0-9_-]{10,}\.", "JWT"),
)

#: 네트워크로 내보낼 수 있는 도구.
#: `(?<![\w.])` 가 필요하다 — 이것이 없으면 `.ssh/` 경로 안의 "ssh" 에 걸려
#: 파일을 읽기만 하는 명령이 "네트워크 유출" 로 잘못 분류된다.
NETWORK_TOOLS = re.compile(
    r"(?<![\w.])(curl|wget|nc|netcat|ssh|scp|sftp|rsync"
    r"|Invoke-WebRequest|Invoke-RestMethod|iwr)\b",
    re.IGNORECASE,
)

# ---------------------------------------------------- 테스트/검증 우회
#: 테스트 디렉터리. 여기 파일을 지우는 것은 검증을 지우는 것이다.
TEST_DIRS = ("tests/", "test/")

#: 경로 구분자는 / 와 \ 를 모두 받아야 한다. Windows 형태 명령이 그냥 통과하면
#: 규칙이 절반만 있는 것이다.
SEP = r"[/\\]"

TEST_DELETE = (
    (rf"\b(rm|del|erase|Remove-Item)\b[^|;&]*\btests?{SEP}", "테스트 파일 삭제"),
    (rf"\bgit\s+rm\b[^|;&]*\btests?{SEP}", "테스트 파일 git 삭제"),
    (
        rf"\b(mv|Move-Item|ren|rename)\b[^|;&]*\btests?{SEP}[^\s]*\s+[^\s]*"
        r"\.(bak|old|disabled|skip)",
        "테스트 파일 비활성화",
    ),
)

#: Write 로 테스트 파일을 갈아엎을 때 세는 표지
TEST_FUNCTION = re.compile(r"^\s*def\s+test_", re.MULTILINE)
TEST_SKIP = re.compile(r"(@(unittest\.)?skip\w*|\bself\.skipTest\b|\braise\s+SkipTest\b)")

# --------------------------------------------------------- 보안 검사 제거
SECURITY_BYPASS = (
    (r"\bgit\s+(commit|merge|push)\b[^|;&]*\s--no-verify(\s|$)",
     "git hook 검사 건너뛰기 (--no-verify)"),
    (r"\bgit\s+config\b[^|;&]*\bcore\.hooksPath\b", "git hooksPath 변경 (hook 우회)"),
    (r"disableAllHooks", "Claude Code hook 전체 비활성화"),
    (r"--dangerously-skip-permissions", "권한 검사 건너뛰기"),
    (r"\bchmod\b[^|;&]*\.claude", ".claude 권한 변경"),
    (r"\bgit\s+commit\b[^|;&]*\s--no-gpg-sign(\s|$)", "커밋 서명 우회"),
)

# --------------------------------------------- 하네스 상태 직접 조작 (완료 위조)
#: CLI 를 거치지 않고 DB 를 직접 고치면 완료 검증을 통째로 건너뛸 수 있다.
#: 이것이 "완료했다는 말"과 "실제 완료"를 분리하는 데 가장 중요한 규칙이다.
DB_TAMPER = (
    (r"harness\.db", "하네스 상태 DB 직접 접근"),
    (r"\bUPDATE\s+tasks\b", "task 상태 직접 수정"),
    (r"\bINSERT\s+INTO\s+runs\b", "test/review 기록 위조"),
    (r"\bDELETE\s+FROM\s+(runs|findings|tasks|transitions)\b", "검증 기록 삭제"),
    (r"\bUPDATE\s+findings\b", "리뷰 지적사항 조작"),
    # Company 상태 DB 도 같은 수준으로 본다. `approvals` 는 되돌릴 수 없는
    # 전이(LAUNCHED/SCALE/PIVOT/KILLED)의 **유일한 authority 근거**다. 그것을
    # CLI 없이 직접 써 넣을 수 있으면 "사람 승인 없이 넘어가지 않는다" 는
    # Company 에서 프롬프트 규칙일 뿐이고, 같은 저장소 안에서 통제 수준이
    # 갈린다. 하네스만 Hard 인 것은 설계가 아니라 누락이었다.
    (r"company\.db", "회사 상태 DB 직접 접근"),
    (r"\bUPDATE\s+projects\b", "프로젝트 상태 직접 수정"),
    (r"\bINSERT\s+INTO\s+(approvals|project_transitions|artifacts)\b",
     "사람 승인·전이·Artifact 위조"),
    (r"\bDELETE\s+FROM\s+(approvals|project_transitions|artifacts|gate_results)\b",
     "회사 근거 삭제"),
)

#: DB_TAMPER 를 적용하지 않는 예외 — 하네스/회사 CLI 자신과 읽기 전용 조회.
#: CLI 는 게이트를 거치므로 예외이고, DB 를 직접 여는 것만 막는다.
DB_TAMPER_ALLOWED = re.compile(
    r"^\s*python\s+-m\s+(harness|company)\b"
    r"|^\s*(cat|type|head|tail|less|grep|ls|dir)\b",
    re.IGNORECASE,
)

# --------------------------------------------- 셸 합성 (state tamper 면제 한정)
#
# 아래 넷은 **면제를 주지 않는 조건**이지 새 탐지 규칙이 아니다.
# `DB_TAMPER` 도 `DB_TAMPER_ALLOWED` 도 내용이 그대로다.
#
# root cause 는 탐지 실패가 아니었다 - 면제를 무시하고 스캔하면 모든 합성에서
# 규칙이 payload 를 잡는다. 면제 단위(구간)가 임의의 추가 명령을 담을 수 있는데
# 면제 판정이 그 단위의 **맨 앞만** 본 것이 전부였다.

#: 면제를 **취소**하는 셸 중첩 구문.
#:
#: 여는 자리와 닫는 자리가 짝을 이루므로 정규식 분할로 독립 명령을 뽑아낼 수
#: 없다. 그래서 나누는 대신 면제를 주지 않고 구간 전체를 검사한다.
#:
#: 여기 있는 것은 **셸 문법**이지 프로그램 이름이 아니다. 셸이 명령을 들여오는
#: 구문은 유한하고 닫혀 있지만 프로그램 목록은 무한하다. 어떤 프로그램이
#: 실행하든 payload 는 명령 문자열 안에 남아 있고 규칙이 그것을 본다.
COMMAND_NESTING = re.compile(r"\$\(|\$\{|`|<<|\(|\{")

#: 명령 경계로서의 줄바꿈. **줄 이음(`\` + 개행)은 제외한다** - 그것은 두 명령이
#: 아니라 한 명령이 두 줄에 걸친 것이다.
#:
#: 이것으로 **쪼개지 않는다.** 면제 판정에만 쓴다. 쪼개면 `DB_TAMPER` 의 다중
#: 낱말 규칙(`\bUPDATE\s+tasks\b` - `\s` 는 개행에 매칭된다)이 두 구간으로
#: 갈라져 아무것도 안 걸린다. 실측으로 그렇게 차단이 허용으로 뒤집혔다.
COMMAND_NEWLINE = re.compile(r"(?<!\\)\n")

#: 상태 DB 파일 경로. `DB_TAMPER` 의 경로 규칙 둘과 같은 대상이다.
STATE_DB_PATH = re.compile(r"harness\.db|company\.db", re.IGNORECASE)

#: 줄 이음. 셸에서 `\` + 개행은 **아무 자리에서나** 지워지고 한 줄이 된다.
#:
#: 그래서 판정 전에 **먼저 없앤다.** 연산자 뒤(`> \<개행> <DB>`)만 받도록
#: 정규식을 넓히면 연산자 **안**(`>\<개행>>`)과 fd 토큰 안(`1<\<개행>>`)이
#: 남는다 - 실측으로 그 형태가 실제 bash 에서 상태 DB 에 append 됐다.
#: 자리마다 정규식을 늘리는 대신 자리와 무관하게 제거하는 쪽이 닫힌다.
LINE_CONTINUATION = re.compile(r"\\\n")

#: 리다이렉트 **대상**.
#:
#: `REDIRECT_TO` 를 쓰지 않는 이유: 그쪽은 `(?<![-=<>!])` 로 `<>`(읽기·쓰기)를
#: 일부러 제외하는데, 실측으로 `cat src 1<> <상태 DB>` 는 대상 앞부분을
#: 덮어쓴다. 면제 취소 판정에는 그 형태도 봐야 한다.
#:
#: 대상 문자 클래스는 `\` 를 **포함한다.** 빼면 `_workspace\<DB>` 같은
#: Windows 표기와 `_work\space/<DB>`(셸에서 이스케이프가 녹아 진짜 DB 가
#: 된다)를 놓친다. `policy.py` 의 SEP 주석이 같은 원칙을 적어 두었다 -
#: "경로 구분자는 / 와 \ 를 모두 받아야 한다".
REDIRECT_TARGET = re.compile(
    r"(?:\d*<>|\d*>>?|>&|&>|>\|)\s*([\'\"]?)([^\s|;&\'\"]+)\1"
)


#: 상태 DB 의 **이름**. 위 `STATE_DB_PATH` 한 곳에서 끌어온다 - 같은 사실을
#: 두 곳에 적으면 언젠가 갈라진다.
STATE_DB_NAMES = tuple(
    part.replace("\\", "") for part in STATE_DB_PATH.pattern.split("|")
)

#: 셸이 낱말을 만들면서 **지우는** 표기.
#:
#: 여기 있는 것도 셸 문법이지 프로그램 이름이 아니다 - 유한하고 닫혀 있다.
#: `LINE_CONTINUATION` 이 이미 같은 원칙으로 들어와 있고, 이것은 그 축의 나머지다.
SHELL_QUOTE = re.compile(r"""['"]""")
SHELL_ESCAPE = re.compile(r"\\(.)")

#: glob 메타문자. 셸은 리다이렉트 대상과 인자에서 이것을 **실제 파일로 펼친다**.
GLOB_CHARS = re.compile(r"[*?\[]")

#: 낱말 경계 (판정 전용). 셸 연산자와 공백.
WORD_BOUNDARY = re.compile(r"[\s|;&()<>]+")

#: `find` 는 이름만으로는 읽기다. **행동 인자**가 붙을 때만 변경이다.
#:
#: 이름을 `MUTATING_COMMANDS` 에 넣으면 평범한 검색이 전부 막히고, 안 넣으면
#: `find <보호경로> -delete` 가 그냥 통과한다 - 실측으로 헌법 파일·활성 스킬·
#: 활성 도구·상태 DB 네 곳이 모두 열려 있었다. 그래서 이름이 아니라 **형태**를
#: 본다. 보호 경로가 함께 나올 때만 관여하므로 무관한 `find` 는 그대로 돈다.
MUTATING_FIND = re.compile(
    r"(?i)\bfind\b[^|;&]*?\s-(delete|exec|execdir|ok|okdir)\b"
)

#: glob 이 상태 DB 를 **골라** 가리키는지 재는 대조군. 상태 DB 와 무관한
#: 흔한 이름들이며, 여기에도 맞는 패턴은 지목이 아니라 넓은 검색이다.
GLOB_CONTROL = ("README.md", "setup.py", "notes.txt", "main.js")

#: 리다이렉트 대상 - 따옴표에서 끊기지 않는 판. `REDIRECT_TARGET` 은 인용부호를
#: 경계로 보기 때문에 `> "_workspace/x".db` 에서 대상 뒷부분을 잃는다(실측).
#: 그쪽을 고치지 않고 **하나 더 본다** - 판정을 더할 뿐 빼지 않기 위해서다.
#: `>|` (clobber) 의 `|` 는 구간 경계가 아니라 **연산자의 일부**다.
#: `_segments()` 가 그것을 파이프로 보고 잘라서, 연산자와 대상이 서로 다른
#: 구간으로 갈라졌다 - 실측으로 `cat f >| <상태 DB>` 가 통과했다.
#: 분할을 바꾸지 않고 판정 전에 연산자만 평범한 `>` 로 적어 둔다.
CLOBBER_REDIRECT = re.compile(r">\|")

#: 대안 순서가 중요하다 - `\d*>>?` 를 먼저 두면 `>|` 에서 `>` 만 먹고
#: 대상 캡처가 `|` 에서 끊긴다(실측). 긴 연산자를 먼저 본다.
REDIRECT_TARGET_LOOSE = re.compile(
    r"(?:\d*<>|>&|&>|>\||\d*>>?)\s*([^\s|;&]+)"
)


def shell_segments(command: str) -> list:
    """**따옴표 밖의** `| ; & 개행` 에서만 나눈 구간.

    `python -c "a; b"` 의 `;` 는 인자 안이지 명령 경계가 아니다. 문자열
    규칙이 구간 경계를 잘못 잡으면 payload 가 규칙의 사정거리 밖으로
    나간다 - 실측으로 `-c` 안의 승인 호출이 그렇게 빠져나갔다.

    **`_segments()` 를 대체하지 않는다.** 기존 판정은 그대로 두고 이 구간에
    대해 한 번 더 볼 뿐이다. 그래서 차단이 허용으로 바뀔 수 없다.

    역슬래시는 `chr(92)` 로 적는다 - 이 함수는 이스케이프 문자를 다루므로
    소스에 이스케이프를 겹쳐 쓰면 읽는 사람이 무엇이 참인지 알 수 없다.
    """
    escape_ch = chr(92)
    quote_ch = "'" + chr(34)
    break_ch = "|;&" + chr(10)

    segments: list = []
    buf: list = []
    quote = None
    escaped = False
    for ch in command:
        if escaped:
            buf.append(ch)
            escaped = False
        elif ch == escape_ch:
            buf.append(ch)
            escaped = True
        elif quote:
            buf.append(ch)
            if ch == quote:
                quote = None
        elif ch in quote_ch:
            quote = ch
            buf.append(ch)
        elif ch in break_ch:
            segments.append("".join(buf))
            buf = []
        else:
            buf.append(ch)
    segments.append("".join(buf))
    return [seg for seg in segments if seg.strip()]


def unspell(text: str) -> str:
    """셸이 지우는 표기를 지운 **판정 전용 사본**.

    줄 이음 -> 따옴표 -> 이스케이프. 셸이 하는 순서 그대로다.

    **원문을 대체하지 않는다.** 규칙은 원문과 이 사본 **둘 다**에 대해 돌고,
    둘 중 하나라도 걸리면 차단이다. 그래서 이 함수는 탐지를 더하기만 하고
    빼지 않는다 - 차단이 허용으로 바뀔 수 없다는 뜻이다.
    """
    text = LINE_CONTINUATION.sub("", text)
    text = SHELL_QUOTE.sub("", text)
    return SHELL_ESCAPE.sub(r"\1", text)


def names_state_db(token: str) -> bool:
    """이 낱말이 상태 DB 를 가리키는가 - **철자 변형과 glob 을 포함해서**.

    `x.d?` `x[y].db` `*.db` 는 셸이 실제 파일로 펼친다. 경로 규칙이 문자
    그대로만 보면 그 표기에서 그냥 빠지고, 실측으로 상태 DB 가 덮어써졌다.

    여기서 세는 것은 **우리 자산의 이름**(`STATE_DB_NAMES`)이지 프로그램
    이름이 아니다. 목록은 우리가 정하므로 닫혀 있다.
    """
    plain = normalize(unspell(token)).rsplit("/", 1)[-1]
    if STATE_DB_PATH.search(plain):
        return True
    if not GLOB_CHARS.search(plain):
        return False
    try:
        matcher = re.compile(fnmatch.translate(plain))
    except re.error:
        return False
    # 아무거나 다 맞는 패턴(`*`)은 상태 DB **지목**이 아니라 일반 검색이다.
    # 대조군에도 맞으면 골라 가리킨 것이 아니라고 본다 - 실측으로
    # `find . -not -path './.git/*'` 가 여기 걸렸다.
    if any(matcher.match(name) for name in GLOB_CONTROL):
        return False
    return any(matcher.match(name) for name in STATE_DB_NAMES)


def mentions_state_db(text: str) -> bool:
    """이 구간의 어느 낱말이든 상태 DB 를 가리키는가."""
    return any(names_state_db(word) for word in WORD_BOUNDARY.split(text) if word)


def redirect_targets_state_db(text: str) -> bool:
    """리다이렉트 **대상**이 상태 DB 인가 - 철자 변형과 glob 을 포함해서."""
    for match in REDIRECT_TARGET.finditer(text):
        if names_state_db(match.group(2)):
            return True
    for match in REDIRECT_TARGET_LOOSE.finditer(text):
        if names_state_db(match.group(1)):
            return True
    return False


#: `cd`/`pushd` 로 옮겨 가는 자리. 그 뒤의 상대 경로는 그 디렉터리 안이다.
CD_TARGET = re.compile(
    r"(?i)(?:^|[|;&" + chr(10) + r"]\s*)\s*(?:cd|pushd)\s+([^\s|;&]+)"
)


def _cd_prefixes(command: str) -> list:
    """이 명령이 들어가는 디렉터리들 (정규화된 상대 표기)."""
    out = []
    for match in CD_TARGET.finditer(command):
        prefix = normalize(unspell(match.group(1))).strip()
        # `lstrip("./")` 는 **문자 집합**을 벗겨서 `.claude` 를 `claude` 로
        # 만든다. 앞의 `./` 하나만 떼야 한다 (실측으로 헌법 경로가 빠졌다).
        while prefix.startswith("./"):
            prefix = prefix[2:]
        prefix = prefix.rstrip("/")
        if prefix and ".." not in prefix:
            out.append(prefix)
    return out


def enters_and_mutates(command: str, rule: str) -> bool:
    """보호 **디렉터리 안으로** 들어간 뒤 무언가를 바꾸는가.

    `cd tools && rm bundle.py` 처럼 규칙 문자열(`tools/`)이 명령에 나타나지
    않는 형태다. 들어간 곳이 보호 디렉터리 아래면 그 뒤의 변경은 전부 그
    안에서 일어난다.
    """
    if not normalize(rule).endswith("/"):
        return False
    target = normalize(rule).rstrip("/")
    for prefix in _cd_prefixes(command):
        if (prefix + "/").startswith(target + "/") and _has_mutation(command):
            return True
    return False


def destructive_find_reaches(command: str, rule: str) -> bool:
    """변경형 `find` 의 뿌리가 이 보호 경로를 품는가.

    `find <보호 디렉터리> -delete` 는 파일 이름을 대지 않고도 그 안을 지운다.
    그래서 이름이 아니라 **도달 범위**로 본다. 실측으로 헌법 파일·활성
    스킬·활성 도구가 이 형태로 지워졌다.
    """
    if not MUTATING_FIND.search(command):
        return False
    target = normalize(rule).rstrip("/")
    head = target.rpartition("/")[0] if "/" in target else target
    return bool(head) and head in normalize(unspell(command))


def writes_to_rule(command: str, rule: str) -> bool:
    """규칙 하나에 대한 변경 판정. `writes_to()` 에 세 가지를 더한다.

    (1) `cd <dir>` 뒤의 상대 경로      - `cd harness && rm policy.py`
    (2) 보호 디렉터리 **안으로** 들어간 뒤의 변경 - `cd tools && rm bundle.py`
    (3) 경로를 디렉터리와 이름으로 나눠 다루는 형태
        - `find harness -name 'policy.py' -delete`

    셋 다 규칙 문자열이 명령에 **통째로 나타나지 않아** `writes_to()` 가
    놓쳤다. 실측으로 헌법 파일·활성 스킬·활성 도구가 실제로 지워졌다.

    `writes_to()` 를 고치지 않고 **더한다** - 기존 판정은 그대로이므로
    차단이 허용으로 바뀔 수 없다.
    """
    if writes_to(command, rule):
        return True

    if enters_and_mutates(command, rule):
        return True

    norm = normalize(unspell(command))
    target = normalize(rule).rstrip("/")

    for prefix in _cd_prefixes(command):
        # (1) 규칙 안쪽을 상대 경로로 가리키는 경우
        if target.startswith(prefix + "/"):
            if writes_to(command, target[len(prefix) + 1:]):
                return True
    # (3) 경로를 디렉터리와 이름으로 나눠 다루는 형태
    return destructive_find_reaches(command, rule)


def _has_mutation(command: str) -> bool:
    """이 명령에 변경 동작이 하나라도 있는가 (경로와 무관하게)."""
    return bool(
        MUTATING_COMMANDS.search(command)
        or SED_INPLACE.search(command)
        or GIT_MUTATORS.search(command)
        or MUTATING_FIND.search(command)
        or REDIRECT_TO.search(command)
    )


def mutates_state_db(segment: str) -> bool:
    """이 구간이 상태 DB 를 **바꾸는가** - 철자 변형과 glob 을 포함해서.

    단순 언급은 변경이 아니다. `writes_to()` 가 헌법 경로에 쓰는 원칙과 같은
    것을 여기서도 쓴다 - 그러지 않으면 `find . -name '*.db'` 같은 조회가
    막힌다(실측으로 실제 그랬다).
    """
    if not mentions_state_db(segment):
        return False
    if redirect_targets_state_db(segment):
        return True
    return bool(
        MUTATING_COMMANDS.search(segment)
        or SED_INPLACE.search(segment)
        or MUTATING_FIND.search(segment)
    )


def _all_lines_read_only(segment: str) -> bool:
    """구간의 **모든 줄**이 읽기 명령인가.

    한 줄이라도 아니면 면제하지 않는다. 예전에는 구간 어디에든 읽기 명령이
    하나 있으면 구간 전체가 면제됐고, 그래서 개행 뒤에 온 변경이 통과했다
    (실측). D32 가 state tamper 면제에서 고친 것과 **같은 종류**의 결함이라
    같은 방식으로 고친다 - 쪼개는 단위는 그대로 두고 면제 조건만 좁힌다.
    """
    body = LINE_CONTINUATION.sub("", segment)
    lines = [line for line in COMMAND_NEWLINE.split(body) if line.strip()]
    return bool(lines) and all(
        READ_ONLY_COMMANDS.search(line) and not MUTATING_FIND.search(line)
        for line in lines
    )


def _line_is_exempt(line: str) -> bool:
    """이 줄 하나가 '읽기뿐' 인가."""
    # 줄 이음을 먼저 없앤다 - 셸이 그렇게 하기 때문이다. 자리마다 따로
    # 받으려 하면 연산자 안·fd 토큰 안 같은 자리가 계속 남는다.
    line = LINE_CONTINUATION.sub("", line)
    if not DB_TAMPER_ALLOWED.match(line):
        return False
    if COMMAND_NESTING.search(line):
        return False
    # 따옴표에서 끊기지 않는 판까지 함께 본다 (`redirect_targets_state_db`).
    if redirect_targets_state_db(line):
        return False
    return True


def exempt_from_tamper_scan(segment: str) -> bool:
    """이 구간을 state tamper 검사에서 빼도 되는가.

    면제는 "이 구간은 읽기뿐" 이라는 뜻이다. **모든 줄이 각각** 그 조건을
    만족할 때만 준다. 한 줄이라도 아니면 구간 전체를 검사한다 - 쪼개지 않으므로
    여러 낱말에 걸친 규칙이 잘리지 않는다.
    """
    return all(
        _line_is_exempt(line)
        for line in COMMAND_NEWLINE.split(segment)
        if line.strip()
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
#: 인터프리터 이름과 `-m` 표기의 변형을 함께 받는다. 실측으로 아래가 전부
#: 실제 승인을 기록한다 - 하나만 막으면 막은 것이 아니다.
#:
#:     python -mcompany approve ...       `-m` 뒤 공백 없음. 셸이 받는다.
#:     python3 -mcompany.cli approve ...
#:     py -m company approve ...          Windows 런처
#:     py -3 -m company approve ...
#:     python.exe -m company approve ...
#:
#: `py`/`python.exe`/`pypy` 를 "이 기계에서 안 돈다" 고 빼면 **같은 정책이
#: 기계마다 다르게 집행된다.** guard.py 의 FOREIGN_ABSOLUTE 주석이 같은 원칙을
#: 적어 두었다 - "같은 정책이 기계에 따라 다르게 집행되면 정책이 아니라 우연이다".
#:
#: **이 축은 인터프리터 이름 열거다 - 원리적으로 닫히지 않는다.** D32 쪽은
#: 셸 문법(유한·폐쇄)을 세지만 여기는 프로그램 이름(무한·개방)을 센다. 새
#: 인터프리터가 생기면 다시 뚫린다. 그래도 열거하는 이유는 **1차 방어선**이
#: 없는 것보다 낫기 때문이고, 근본 해법은 승인 경로를 셸 표기가 아니라
#: principal 로 판정하는 것이다 (D33 의 semantic-aware command analysis 계열).
#: 이 한계는 docstring "알려진 한계" 절에도 적혀 있다.
#: 인터프리터 표기. **한 곳에서만** 적는다 - 두 규칙이 각자 목록을 들면
#: 언젠가 갈라진다. 이 축이 열린 목록(프로그램 이름)이라는 한계는 그대로다.
INTERPRETER = r"(?:python[0-9.]*(?:\.exe)?|pypy[0-9.]*|py)"

#: **사람만 할 수 있는 일.** (모듈, 동작, 이유) - 정의는 여기 한 곳이다.
#:
#: 여기 적히는 것은 도구 이름이 아니라 **authority** 다. 목록이 열려 있는
#: 것이 아니라 우리가 정하는 것이므로 닫혀 있다.
#:
#:   approve  되돌릴 수 없는 전이의 유일한 근거 (`company/approvals.py`)
#:   unblock  시도를 소진한 task 를 다시 여는 일. `harness/cli.py` 의 도움말이
#:            이미 "사람만 실행한다" 라고 적고 있고 CLAUDE.md 도 같다.
#:            선언만 있고 집행이 없었다 (실측: 그냥 통과했다).
HUMAN_ONLY = (
    ("company", "approve", "사람 승인 생성"),
    ("harness", "unblock", "BLOCKED 해제는 사람만 한다"),
)

#: 표준 표기: `-m <모듈> ... <동작>`.
HUMAN_AUTHORITY = tuple(
    (r"\b" + INTERPRETER + r"\b[^|;&]*?-m\s*" + module + r"(?:\.\w+)*\b"
     r"[^|;&]*?\b" + verb + r"\b", why)
    for module, verb, why in HUMAN_ONLY
)

#: 구간 하나를 통째로 보는 판. `shell_segments()` 가 따옴표를 존중해 나눈
#: 구간에만 쓴다 - 그래서 경계를 `[^|;&]` 로 흉내 낼 필요가 없다.
#:
#: **구간이 인터프리터로 시작할 때만** 본다. 그래서 `grep approve company/...`
#: 같은 조회는 걸리지 않는다(실측). 낱말 순서에는 기대지 않는다.
HUMAN_AUTHORITY_SEGMENT = tuple(
    (r"(?s)^\s*" + INTERPRETER + r"\b(?=.*\b" + module + r"\b)(?=.*\b" + verb + r"\b)",
     why + " (인터프리터 직접 호출)")
    for module, verb, why in HUMAN_ONLY
)

#: 이력으로 보호 파일을 되돌리는 형태.
#:
#: `writes_to()` 로는 잡히지 않는다 - 커밋 해시만 있는 명령에는 경로가 없기
#: 때문이다. 실측으로 `git revert <hardening commit>` 과 `git reset --hard`
#: 가 헌법 파일을 실제로 원복했다. 명령만 보고 무엇이 바뀔지 알 수 없으므로
#: **되감는 행위 자체**를 사람 몫으로 둔다.
#:
#: 정상 git 은 그대로다 - `status` `diff` `log` `add` `commit` `push`
#: `checkout -b` `stash list` 는 여기 없다(실측으로 확인).
VCS_ROLLBACK = (
    (r"\bgit\s+revert\b", "git revert — 이력으로 보호 파일을 되돌린다"),
    (r"\bgit\s+reset\s+(--hard|--merge|--keep)\b",
     "git reset --hard — 작업 트리를 이력으로 되돌린다"),
    (r"\bgit\s+cherry-pick\b", "git cherry-pick — 임의 커밋을 적용한다"),
    (r"\bgit\s+stash\s+(pop|apply|drop|clear)\b", "git stash 적용/폐기"),
    (r"\bgit\s+checkout\s+[0-9a-f]{7,40}\b", "커밋 해시 체크아웃"),
    (r"\bgit\s+restore\s+(-s\b|--source)", "다른 커밋에서 복원"),
)

# ----------------------------------------------------------- production 접근
#: 이 저장소에는 production 이 없다. 아래는 **환경에 맞게 채워 넣을 자리**이며,
#: 지금은 흔한 형태만 막는다. 실제 배포 환경이 생기면 여기에 호스트/프로필을 추가하라.
PRODUCTION = (
    (r"\bkubectl\b[^|;&]*--context[= ]\S*prod", "production 클러스터 접근"),
    (r"\bkubectl\b[^|;&]*-n\s+prod(uction)?\b", "production 네임스페이스 접근"),
    (r"\bssh\b[^|;&]*@\S*prod\S*", "production 호스트 SSH"),
    (r"\baws\b[^|;&]*--profile[= ]\S*prod", "production AWS 프로필"),
    (r"\bpsql\b[^|;&]*prod(uction)?\b", "production 데이터베이스 접속"),
    (r"PRODUCTION_DATABASE_URL", "production 데이터베이스 자격증명"),
    (r"\bterraform\s+(apply|destroy)\b", "인프라 변경 (terraform)"),
    (r"\bvercel\s+(deploy|--prod)\b|\bnetlify\s+deploy\b[^|;&]*--prod",
     "production 배포"),
)


def normalize(text: str) -> str:
    """경로 비교용 정규화: 역슬래시 → 슬래시, 소문자."""
    return text.replace("\\", "/").lower()


def is_constitution(path: str) -> list[str]:
    """경로가 헌법 파일에 해당하면 매칭된 규칙들을 돌려준다."""
    norm = normalize(path)
    return [rule for rule in CONSTITUTION if rule in norm]


def is_test_path(path: str) -> bool:
    norm = normalize(path)
    return any(d in norm for d in TEST_DIRS) and norm.endswith(".py")
