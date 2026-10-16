<!--
  이것은 `git apply` 형식이 아니다. unified diff 가 아니라 주석 달린 코드
  스니펫이며, 사람이 변경 의도를 읽기 위한 참고 문서다.

  실제 적용은 아래 명령으로만 한다:
      python evolution/hardening/apply_hardening.py --check
      python evolution/hardening/apply_hardening.py --apply
-->

```python
# =============================================================================
# C1/C2/C3/C6 패치 — harness/guard.py
#
# 두 함수만 바꾼다. 나머지는 그대로 둔다.
# =============================================================================

# -----------------------------------------------------------------------------
# [1] _inspect_edit() 안에서 CONSTITUTION 검사 **바로 다음**에 추가
#     (found.extend(_inspect_outside_project(raw, root)) 바로 위)
# -----------------------------------------------------------------------------

    # Active 영역 — 승격 엔진만 바꿀 수 있다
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
    if policy.ACTIVE_TOOLS in norm and policy.STAGED_TOOLS not in norm:
        found.append(
            Violation(
                "tool_write",
                "활성 도구는 직접 수정할 수 없다 — 4개 게이트를 거쳐야 한다",
                f"{raw}\n"
                "  경로: `python -m harness tool stage/experiment/promote`",
            )
        )


# -----------------------------------------------------------------------------
# [2] _inspect_bash() 를 아래로 **교체**
# -----------------------------------------------------------------------------

def _inspect_bash(tool_input: dict, root: Path) -> list[Violation]:
    command = str(tool_input.get("command", ""))
    if not command.strip():
        return []

    found: list[Violation] = []

    # Trusted Harness Core — 읽기는 허용, **변경 대상일 때만** 차단.
    #
    # 예전에는 "경로 언급 + 아무 mutator 문자열" 이면 막았다. 그래서 타입힌트의
    # `->` 가 리다이렉트로 오인되어 읽기 전용 스크립트가 차단됐다(C6).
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

    # Active 영역 — 읽기만 허용. 스크립트에 넘기는 것도 막는다.
    for rule, category, detail in (
        (policy.ACTIVE_SKILLS, "skill_write",
         "활성 스킬은 evolution 실험을 거쳐야 바뀐다 (읽기는 허용)"),
        (policy.ACTIVE_TOOLS, "tool_write",
         "활성 도구는 4개 게이트를 거쳐야 바뀐다 (읽기는 허용)"),
    ):
        norm = policy.normalize(command)
        if rule == policy.ACTIVE_TOOLS and policy.STAGED_TOOLS in norm:
            continue  # evolution/tools/ 는 staging 이지 active 가 아니다
        if policy.touches_beyond_reading(command, rule):
            found.append(Violation(category, detail, command[:140]))

    # 게이트를 통과하지 않은 후보 도구 실행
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
    return found


# -----------------------------------------------------------------------------
# [3] _inspect_secrets() 안의 한 줄 교체
#     elif policy.BASH_MUTATORS.search(command):
#       ->
#     elif any(policy.writes_to(command, p) for p in touched):
# -----------------------------------------------------------------------------

```
