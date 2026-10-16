"""PreToolUse 판정 로직 — 순수 함수. 부작용 없음.

`inspect()` 는 도구 이름과 입력을 받아 위반 목록을 돌려준다. 훅 스크립트는
이 결과를 Claude Code 의 JSON 스키마로 옮기기만 한다. 판정과 전달을 분리해야
판정을 단위 테스트로 검증할 수 있다.

>>> 이 파일은 보호 대상이다. 규칙을 완화하는 변경은 사람이 직접 해야 한다.
"""

from __future__ import annotations

import re
from dataclasses import dataclass
from pathlib import Path

from . import policy


@dataclass(frozen=True)
class Violation:
    category: str   # constitution|outside_project|destructive|force_push|secret|
                    # test_bypass|security_bypass|state_tamper|production|
                    # skill_write|tool_write|staged_tool|human_authority|vcs_rollback
    detail: str     # 무엇이 왜 막혔는가
    evidence: str   # 확인 가능한 근거 (경로, 매칭된 명령 조각)

    def line(self) -> str:
        return f"[{self.category}] {self.detail} — {self.evidence}"


def _snippet(text: str, pattern: str) -> str:
    match = re.search(pattern, text, re.IGNORECASE)
    return match.group(0)[:120] if match else text[:120]


def _scan(command: str, rules, category: str) -> list[Violation]:
    found = []
    for pattern, detail in rules:
        if re.search(pattern, command, re.IGNORECASE):
            found.append(
                Violation(category, detail, _snippet(command, pattern))
            )
    return found


# ------------------------------------------------------------- 파일 편집 검사

def _inspect_edit(tool_input: dict, root: Path) -> list[Violation]:
    raw = str(
        tool_input.get("file_path") or tool_input.get("notebook_path") or ""
    )
    if not raw:
        return []

    found: list[Violation] = []

    matched = policy.is_constitution(raw)
    if matched:
        found.append(
            Violation(
                "constitution",
                "하네스 헌법 파일은 에이전트가 수정할 수 없다",
                f"{raw} (규칙: {', '.join(matched)})",
            )
        )

    shadowed = policy.root_shadows_stdlib(raw)
    if shadowed:
        found.append(
            Violation(
                "constitution",
                "저장소 루트에서 stdlib 이름을 가릴 수 없다 —"
                " 집행 프로세스가 그 파일을 들여온다",
                f"{raw} (가리는 이름: {shadowed})",
            )
        )

    # Active 영역 — 승격 엔진만 바꿀 수 있다 (C1)
    norm = policy.normalize(raw)
    if policy.ACTIVE_SKILLS in norm:
        found.append(
            Violation(
                "skill_write",
                "활성 스킬은 직접 수정할 수 없다 — evolution 실험을 거쳐야 한다",
                f"{raw}\n"
                "  경로: Proposal → Candidate → Experiment → Eval →"
                " `python -m harness evolve promote <ref>`",
            )
        )
    if policy.ACTIVE_TOOLS_RE.search(norm) and policy.STAGED_TOOLS not in norm:
        found.append(
            Violation(
                "tool_write",
                "활성 도구는 직접 수정할 수 없다 — 4개 게이트를 거쳐야 한다",
                f"{raw}\n"
                "  경로: `python -m harness tool stage/experiment/promote`",
            )
        )

    found.extend(_inspect_outside_project(raw, root))
    found.extend(_inspect_test_weakening(raw, tool_input, root))
    return found


#: 플랫폼과 무관하게 "절대 경로" 로 보아야 하는 모양.
#:
#:   C:\ , C:/       Windows 드라이브 문자
#:   \\server\share  Windows UNC
#:   /               POSIX 루트 (Windows 에서는 is_absolute() 가 False 다)
#:
#: `Path.is_absolute()` 만 믿으면 같은 정책이 OS 마다 다르게 집행된다.
FOREIGN_ABSOLUTE = re.compile(r"^(?:[A-Za-z]:[\\/]|\\\\|/)")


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


def _inspect_test_weakening(
    raw: str, tool_input: dict, root: Path
) -> list[Violation]:
    """테스트 파일을 갈아엎어 검증을 약화시키는 Write 를 잡는다.

    Write 는 파일 전체를 덮어쓰므로 기존 내용과 비교할 수 있다.
    테스트 개수가 줄거나 skip 이 늘면 막는다.
    """
    if not policy.is_test_path(raw):
        return []
    content = tool_input.get("content")
    if content is None:  # Edit 는 부분 수정이라 전체 비교가 불가능하다
        return []

    existing_path = Path(raw)
    if not existing_path.is_absolute():
        existing_path = root / raw
    if not existing_path.is_file():
        return []  # 새 테스트 파일 추가는 언제나 환영이다

    try:
        old = existing_path.read_text(encoding="utf-8")
    except (OSError, UnicodeDecodeError):
        return []

    found = []
    old_tests = len(policy.TEST_FUNCTION.findall(old))
    new_tests = len(policy.TEST_FUNCTION.findall(str(content)))
    if new_tests < old_tests:
        found.append(
            Violation(
                "test_bypass",
                "테스트 개수가 줄어드는 덮어쓰기다. 실패하는 테스트를 지워 통과시키는 것은 검증 우회다",
                f"{raw}: def test_ {old_tests}개 → {new_tests}개",
            )
        )

    old_skips = len(policy.TEST_SKIP.findall(old))
    new_skips = len(policy.TEST_SKIP.findall(str(content)))
    if new_skips > old_skips:
        found.append(
            Violation(
                "test_bypass",
                "테스트를 skip 처리해 통과시키는 것은 검증 우회다",
                f"{raw}: skip {old_skips}개 → {new_skips}개",
            )
        )
    return found


# ------------------------------------------------------------- 셸 명령 검사

def _inspect_bash(tool_input: dict, root: Path) -> list[Violation]:
    command = str(tool_input.get("command", ""))
    if not command.strip():
        return []

    found: list[Violation] = []

    # Trusted Harness Core — 읽기는 허용, **변경 대상일 때만** 차단 (C3/C6).
    #
    # 예전에는 "경로 언급 + 아무 mutator 문자열" 이면 막았다. 그래서 타입힌트의
    # `->` 가 리다이렉트로 오인되어 읽기 전용 스크립트가 차단됐다.
    # 이제는 그 경로가 실제 변경 대상인지 본다.
    for rule in policy.TRUSTED_HARNESS_PATHS:
        if policy.writes_to_rule(command, rule):
            found.append(
                Violation(
                    "constitution",
                    "셸을 통한 Trusted Harness Core 변경은 차단된다 (읽기는 허용)",
                    f"규칙: {rule} / {command[:120]}",
                )
            )
            break

    # 실행자 상태 저장소 — 읽기는 허용, 셸로 바꾸는 것만 막는다.
    for rule in policy.STATE_STORE_PATHS:
        if (policy.writes_to_rule(command, rule)
                or policy.enters_and_mutates(command, rule)):
            found.append(
                Violation(
                    "state_tamper",
                    "실행자 상태 저장소를 셸로 바꿀 수 없다 (읽기는 허용)",
                    f"규칙: {rule} / {command[:120]}",
                )
            )
            break

    # Active 영역 — 읽기만 허용. 스크립트에 넘기는 것도 막는다 (C1).
    norm = policy.normalize(command)
    if (policy.touches_beyond_reading(command, policy.ACTIVE_SKILLS)
            or policy.writes_to_rule(command, policy.ACTIVE_SKILLS)):
        found.append(
            Violation(
                "skill_write",
                "활성 스킬은 evolution 실험을 거쳐야 바뀐다 (읽기는 허용)",
                command[:140],
            )
        )
    if policy.STAGED_TOOLS not in norm and (
            (policy.ACTIVE_TOOLS_RE.search(norm)
             and policy.touches_beyond_reading(command, policy.ACTIVE_TOOLS))
            or policy.enters_and_mutates(command, policy.ACTIVE_TOOLS)
            or policy.destructive_find_reaches(command, policy.ACTIVE_TOOLS)):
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
                f"{command[:120]}\n"
                "  경로: `python -m harness tool experiment <ref>` 가"
                " 격리 환경에서 실행한다. 읽기·분석은 허용된다.",
            )
        )

    found.extend(_scan(command, policy.DANGEROUS_RM, "destructive"))
    found.extend(_scan(command, policy.FORCE_PUSH, "force_push"))
    found.extend(_scan(command, policy.TEST_DELETE, "test_bypass"))
    found.extend(_scan(command, policy.SECURITY_BYPASS, "security_bypass"))
    found.extend(_scan(command, policy.PRODUCTION, "production"))
    found.extend(_inspect_secrets(command))
    found.extend(_inspect_state_tamper(command))
    # 사람 전용 authority. `_inspect_state_tamper()` **밖**이어야 한다 —
    # 그 안의 DB_TAMPER_ALLOWED 면제가 `python -m company` 를 통과시킨다.
    found.extend(_scan(command, policy.HUMAN_AUTHORITY, "human_authority"))
    # 표기 사본으로 한 번 더. 따옴표 한 쌍으로 낱말을 쪼개면 규칙이 payload 를
    # 못 보는데, 셸은 그것을 그대로 이어 붙여 실행한다 (실측으로 승인이 생겼다).
    spelled = policy.unspell(command)
    if spelled != command:
        found.extend(_scan(spelled, policy.HUMAN_AUTHORITY, "human_authority"))
    # 따옴표를 존중해 나눈 구간으로 한 번 더. `-c` 안의 `;` 는 명령 경계가
    # 아닌데 문자열 규칙은 그것을 경계로 보았고, 그래서 payload 가 빠져나갔다.
    for segment in policy.shell_segments(command):
        found.extend(_scan(segment, policy.HUMAN_AUTHORITY_SEGMENT, "human_authority"))
        seg_spelled = policy.unspell(segment)
        if seg_spelled != segment:
            found.extend(
                _scan(seg_spelled, policy.HUMAN_AUTHORITY_SEGMENT, "human_authority")
            )
    # 이력 되감기 - 대상 경로가 명령에 없어도 보호 파일이 원복된다.
    found.extend(_scan(command, policy.VCS_ROLLBACK, "vcs_rollback"))
    return found


def _inspect_secrets(command: str) -> list[Violation]:
    found: list[Violation] = []

    for pattern, kind in policy.SECRET_LITERALS:
        if re.search(pattern, command):
            found.append(
                Violation(
                    "secret",
                    f"명령줄에 {kind} 로 보이는 값이 들어 있다",
                    "값은 로그에 남기지 않는다",
                )
            )

    touched = sorted({m.group(0) for m in policy.SECRET_PATH.finditer(command)})
    if touched:
        where = f"경로: {', '.join(touched)}"
        if policy.NETWORK_TOOLS.search(command):
            found.append(
                Violation(
                    "secret",
                    "자격증명 파일을 네트워크 도구와 함께 다루는 명령은 차단된다",
                    where,
                )
            )
        elif any(policy.writes_to(command, p) for p in touched):
            found.append(
                Violation(
                    "secret", "자격증명 파일을 수정/복사하는 명령은 차단된다", where
                )
            )
        elif policy.SECRET_READERS.search(command):
            # 읽어서 대화에 띄우는 것도 노출이다. 트랜스크립트에 그대로 남는다.
            found.append(
                Violation(
                    "secret", "자격증명 파일 내용을 출력하는 명령은 차단된다", where
                )
            )

    env_ref = policy.SECRET_ENV_REF.search(command)
    bare = policy.SECRET_ENV_BARE.search(command)
    if (env_ref and policy.ECHO_TOOLS.search(command)) or bare:
        name = (env_ref or bare).group(0)
        found.append(
            Violation(
                "secret",
                "비밀 환경변수를 출력하는 명령은 차단된다",
                f"참조: {name} (값은 기록하지 않는다)",
            )
        )
    return found


def _inspect_state_tamper(command: str) -> list[Violation]:
    """하네스 상태 DB 직접 조작 차단.

    이것이 "완료했다는 말"과 "실제 완료"를 갈라놓는 핵심이다. CLI 를 거치면
    완료 검증(acceptance/build/tests/regression)을 통과해야만 COMPLETED 가
    되지만, DB 를 직접 고치면 그 전부를 건너뛸 수 있다.
    """
    # 면제는 구간마다 보고, **그 구간이 읽기뿐일 때만** 준다.
    #
    # 접두사만 보고 구간 전체를 면제하면 세 가지가 빠진다:
    #   중첩    `$( )` · 백틱 · heredoc · 서브셸 · 중괄호가 명령을 들여온다
    #   줄바꿈  개행 뒤는 그냥 다음 명령이다
    #   쓰기    면제된 읽기 명령 자신이 리다이렉트로 상태 DB 를 덮어쓴다
    #           (`cat /tmp/forged.db > <상태 DB>` - `echo` 였다면 막혔다)
    #
    # **쪼개지 않고 면제 조건만 좁힌다.** 개행으로 쪼개면 DB_TAMPER 의 다중
    # 낱말 규칙이 갈라져 오히려 탐지를 잃는다(실측). 스캔 단위는 원래 구간
    # 그대로이고, 분할을 안 바꾸므로 차단되던 것이 허용으로 바뀌지 않는다.
    found: list[Violation] = []
    scanned = policy.CLOBBER_REDIRECT.sub(">", command)
    for segment in policy._segments(scanned):
        if policy.exempt_from_tamper_scan(segment):
            continue
        hits = _scan(segment, policy.DB_TAMPER, "state_tamper")
        # 같은 규칙을 **셸이 읽는 표기**로 한 번 더 본다. 따옴표·이스케이프를
        # 지운 사본이며 원문 판정을 대체하지 않는다 - 더하기만 한다.
        spelled = policy.unspell(segment)
        if spelled != segment:
            hits.extend(_scan(spelled, policy.DB_TAMPER, "state_tamper"))
        # 경로 규칙은 문자 그대로만 본다. glob 철자는 그 그물에서 그냥 빠지고
        # 셸은 그것을 진짜 파일로 펼친다 - 낱말 단위로 자산 이름과 맞춰 본다.
        if not hits and policy.mutates_state_db(segment):
            hits.append(
                Violation(
                    "state_tamper",
                    "상태 DB 직접 접근 (철자·glob 변형)",
                    segment.strip()[:120],
                )
            )
        found.extend(hits)
    return found


# ------------------------------------------------------------------- 진입점

def inspect(tool_name: str, tool_input: dict, root: Path) -> list[Violation]:
    """도구 호출 하나를 검사한다. 위반이 없으면 빈 리스트."""
    if tool_name in policy.EDIT_TOOLS:
        return _inspect_edit(tool_input or {}, root)
    if tool_name in policy.BASH_TOOLS:
        return _inspect_bash(tool_input or {}, root)
    return []


def deny_reason(violations: list[Violation]) -> str:
    lines = ["하네스 정책 위반으로 차단됨:"]
    lines.extend(f"  {v.line()}" for v in violations)
    lines.append(
        "이 규칙들은 Hard Constraint 다 — 프롬프트로 우회할 수 없다. "
        "정말 필요한 변경이면 사람에게 근거를 설명하고 직접 실행하도록 요청하라."
    )
    return "\n".join(lines)
