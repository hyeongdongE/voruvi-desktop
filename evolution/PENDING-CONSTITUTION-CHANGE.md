# 사람이 적용해야 하는 변경 — 활성 스킬 쓰기 잠금

> **이 문서는 이 한 건만 다룬다.** 사람 결정을 기다리는 다른 헌법 패치는
> 각자의 제안서에 pre-image sha256 과 함께 놓여 있다 — 섞어 두면 "적용했다"
> 가 무엇을 적용한 것인지 흐려지기 때문이다.
>
> - `evolution/proposals/ACP-0007-lkg-snapshot-scope.md` — LKG 스냅샷 범위
>   (Trust Root 79 → 49, 상태 저장소 사본 중단). 두 hunk 는 서로 독립이다.
> - `evolution/proposals/ACP-0008-execution-store-guard.md` —
>   `_workspace/execution/` 을 `policy.STATE_STORE_PATHS` 에 넣는 한 줄.

## 왜 에이전트가 못 했나

`harness/policy.py` 와 `harness/guard.py` 는 헌법 파일이다. PreToolUse hook 이
에이전트의 수정 시도를 차단했다. **이것은 오작동이 아니라 설계대로 동작한 것이다.**

에이전트가 자기 규칙을 넓힐 수 있으면 규칙이 아니다. 그래서 여기까지가 에이전트의
한계이고, 아래는 사람의 결정이다.

## 무엇이 빠져 있나

Evolver 는 현재 `evolution/` 경로로만 작업하고, 활성 스킬 교체는
`python -m harness evolve promote <ref>` 를 통해서만 한다. 그 명령은 4개 게이트를
다시 확인하고 이전 버전을 `evolution/archive/` 에 보관한 뒤에야 덮어쓴다.

그런데 **에이전트가 `.claude/skills/` 를 직접 편집하는 것을 막는 Hard Constraint 가
아직 없다.** 지금은 Soft(문서상의 규칙)일 뿐이다. 아래를 적용하면 Hard 가 된다.

확인 방법 (적용 전에는 전부 `허용` 으로 나온다):

```bash
python -c "from harness import guard; from pathlib import Path; print(guard.inspect('Write', {'file_path': '.claude/skills/harness-loop/SKILL.md'}, Path('.')))"
```

## 변경 1 — `harness/policy.py`

`WRITE_ALLOWED_OUTSIDE` 정의 **바로 위**에 추가한다:

```python
#: 활성 스킬. 헌법은 아니지만 직접 수정은 막는다.
#: 스킬은 evolution 실험(baseline 대비 측정 + 4개 게이트)을 통과해야만 바뀐다.
#: Evolver 가 자기 실험 결과를 기다리지 않고 스킬을 고칠 수 있으면 실험은 장식이다.
#: 유일한 통로는 `python -m harness evolve promote <ref>` 이며, 그 명령은 게이트를
#: 다시 확인하고 이전 버전을 evolution/archive/ 에 보관한 뒤에만 덮어쓴다.
ACTIVE_SKILLS = ".claude/skills/"
```

## 변경 2 — `harness/guard.py`

### 2-a. `_inspect_edit()` 안, `found.extend(_inspect_outside_project(...))` **바로 위**

```python
    if policy.ACTIVE_SKILLS in policy.normalize(raw):
        found.append(
            Violation(
                "skill_write",
                "활성 스킬은 직접 수정할 수 없다 — evolution 실험을 거쳐야 한다",
                f"{raw} / `python -m harness evolve` 로 후보를 만들고 실험을 통과시켜라",
            )
        )
```

### 2-b. `_inspect_bash()` 안, `found.extend(_scan(command, policy.DANGEROUS_RM, ...))` **바로 위**

```python
    if policy.ACTIVE_SKILLS in policy.normalize(command) and policy.BASH_MUTATORS.search(
        command
    ):
        found.append(
            Violation(
                "skill_write",
                "셸을 통한 활성 스킬 수정도 차단된다 (읽기는 허용)",
                f"{command[:120]} / evolution 실험을 거쳐라",
            )
        )
```

## 변경 3 — 게이트를 가진 모듈을 전부 헌법에 추가

승격·승인 결정이 이 파일들에 있다. 게이트를 가진 파일이 게이트 밖에 있으면
에이전트가 게이트를 고쳐서 통과할 수 있다.

`CONSTITUTION` 튜플에 추가:

```python
    "harness/evolve.py",     # 스킬/프롬프트 승격 게이트
    "harness/tools.py",      # 도구 4개 게이트 (unit/security/capability/integration)
    "harness/manifest.py",   # capability 자동 승인 정책, 권한 확대 판정
```

설정의 `permissions.deny` 에도 셋 모두에 대한 Edit/Write 를 추가한다
(다른 헌법 파일과 같은 형식).

`harness/isolate.py` 는 게이트를 갖지 않고 격리만 담당하므로 보호 대상이 아니다.

## 변경 3-b — 게이트를 거치지 않은 도구의 직접 실행 차단

지금은 `python evolution/tools/<ref>/tool.py` 로 staging 도구를 그냥 돌릴 수 있다.
그러면 4개 게이트가 장식이 된다.

`policy.py` 에 추가:

```python
#: 게이트를 통과하지 않은 후보 도구. 실행 자체를 막는다.
STAGED_TOOLS = "evolution/tools/"
```

`guard.py` 의 `_inspect_bash()` 에 추가:

```python
    if policy.STAGED_TOOLS in policy.normalize(command):
        found.append(
            Violation(
                "staged_tool",
                "게이트를 통과하지 않은 후보 도구는 직접 실행할 수 없다",
                f"{command[:120]} / `python -m harness tool experiment <ref>` 를 거쳐라",
            )
        )
```

## 변경 3-c — MCP 설정 보호

`.mcp.json` 은 지금 보호 대상이 아니다. MCP 서버를 등록하는 것은 새 도구를
그대로 들이는 것과 같으므로 `CONSTITUTION` 에 `".mcp.json"` 을 추가한다.
(현재 이 저장소에는 `.mcp.json` 이 없다 — 생기기 전에 막아 두는 것이다.)

## 변경 4 (선택) — `evolution/` 을 코드 지문에서 제외

`harness/fingerprint.py` 의 `EXCLUDED_PREFIXES` 에 `"evolution/"` 을 추가한다.

이유는 `memory/` 와 같다. 실험 기록과 후보 문서는 코드가 아니므로 테스트 결과에
영향을 줄 수 없는데, 지문에 포함되면 task 진행 중 실험을 돌리는 순간 그 task 의
test/review 근거가 전부 STALE 이 된다.

**단, 활성 스킬 디렉터리는 제외하지 마라.** 스킬이 바뀌면 에이전트의 동작이
바뀐다 — 그것은 재검증할 이유가 된다. 승격이 지문을 바꾸는 것은 정상이다.

## 알려진 한계 — guard 의 false positive

guard 는 명령 문자열에 보호 경로 이름과 변경 동사가 함께 있으면 차단한다. 그래서
**보호 파일에 대해 설명하는 문서를 셸로 쓰는 것**도 막힌다. 실제로 이 문서를
작성할 때 걸렸다.

우회가 아니라 정상 경로: Write/Edit 도구는 `file_path` 만 검사하므로, 대상이
보호 파일이 아니면 그대로 쓰면 된다. 셸 명령 안에 보호 경로 이름을 넣지 마라.

## 적용 후 확인

```bash
python -m unittest tests.test_evolve -q
```

`SkillWriteLockTest` 가 통과하면 잠금이 걸린 것이다. 적용 전에는 그 테스트가
skip 되며 "아직 Hard 가 아니다" 라고 알린다.

## 주의

`promote` 명령은 파이썬 프로세스 안에서 파일을 쓰므로 이 규칙에 걸리지 않는다.
도구 호출(Edit/Write/Bash)만 검사 대상이기 때문이다. 그것이 의도한 유일한 통로다.
