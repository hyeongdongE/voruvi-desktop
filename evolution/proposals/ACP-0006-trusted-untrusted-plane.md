# ACP-0006 — Trusted Control Plane / Untrusted Execution Plane (Stable V1 운영 계층)

> **상태: 자율 결정(AUTO DECISION). 사람 결정 항목은 §7 하나뿐이다.**
>
> `ACP-0005-trust-root-v1.md` §5 가 사람에게 올린 단 하나의 질문 —
> *"에이전트가 스스로 만든 코드를 실행하는 것을 Trust Boundary 안으로 볼 것인가"* —
> 에 대해 **아니오(Untrusted)** 라는 답이 내려왔다. 이 문서는 그 답을 구조로 옮긴다.

---

## PROBLEM

세 가지가 동시에 걸려 있다.

1. **`ACP-0005` §5 의 구조적 실명(失明)**
   명령 문자열을 검사하는 층은 payload 가 문자열 안에 있을 때만 본다.
   `bash /tmp/x.sh` · `source` · `make` · `python file.py` 로 한 칸만 미루면
   상태 DB 위조 11/11, 사람 승인 위조 5/5 가 **적용 후에도** 성공한다(실측).
   정규식으로 좁힐 문제가 아니다 — 내용 검사는 저장소 기존 파일 59개를 걸어
   정상 작업을 불가능하게 만든다(실측 기각).

2. **보호 파일 변경마다 사람이 `--apply` 를 친다**
   `apply_authority_enforcement.py` · `apply_composition_enforcement.py` ·
   `apply_human_authority.py` · `apply_trust_root_v1.py` — 지금까지 7개.
   전부 **semantic 을 바꾸지 않는 implementation 수정**이었다. 사람은
   "게이트를 바꿀 것인가" 를 판단한 것이 아니라 스크립트를 실행했을 뿐이다.
   그 사람 게이트는 authority 를 지키지 않고 **처리량만 줄인다.**

3. **손상 시 사람이 SSH 로 들어와야 한다**
   Guard / Hook / Worker 가 fail-closed 되면 복구 경로가 사람의 손밖에 없다.
   2026-08-22 의 사고 복구가 전부 수동이었다.

## ROOT CAUSE

**신뢰 경계가 "누가 실행하는가" 가 아니라 "명령이 어떻게 적혔는가" 위에 그어져 있다.**

철자를 세는 층은 철자의 수만큼 구멍이 있다. `ACP-0005` 가 표기 축 407건을
0으로 닫고도 간접 축이 그대로 남은 것이 그 증거다. 표기를 아무리 정확히 세도
**실행 주체가 authoritative state 에 도달할 수 있는 한** 경계가 아니다.

## INVARIANTS

새로 세우는 둘:

    I-A  UNTRUSTED_EXECUTION_CANNOT_MUTATE_TRUST_ROOT
         AI 가 만들거나 고친 코드의 실행은 authoritative Trust Root 에
         write 로 **도달할 수 없다.** 판정이 아니라 도달 가능성의 부재로 성립한다.

    I-B  DESTRUCTIVE_SECURITY_MUTATION_MUST_USE_DISPOSABLE_REPLICA
         (`harness/mutation_safety.py` 가 이미 집행 중. 이번에 실행 평면까지 확장한다.)

유지하는 기존 것 (하나도 바꾸지 않는다):

    Human Authority 정의            `policy.HUMAN_ONLY`
    Company lifecycle semantic      `company/state.py`
    Gate semantic                   `harness/gate.py` · `company/gates.py`
    authoritative Evidence 정의     `harness/validate.py` · `fingerprint.py` · `company/evidence.py`
    Trust Boundary 의 의도된 범위   `policy.TRUSTED_HARNESS_PATHS`
    단조성                          차단이 허용으로 바뀌는 변경 0

## ARCHITECTURE DECISION

### D1 — 두 평면으로 나눈다. 경계는 **파일시스템 도달 가능성**이다.

    Trusted Control Plane          Untrusted Execution Plane
    (canonical repo, 이 프로세스)   (bwrap sandbox, disposable replica)
    -------------------------      ----------------------------------
    Company Graph                  worker 가 만든 코드
    Authority / Constitution       shell / script
    Gate / Evidence 정의           build / test
    Company / Harness State        candidate artifact 생성
    Trusted Promotion Executor     hostile mutation corpus
    Recovery Supervisor
                                   canonical 은 **mount 되지 않는다**

canonical 을 sandbox 에 붙이지 않으므로 안에서는 경로 자체가 존재하지 않는다.
"쓰지 못하게 한다" 가 아니라 **쓸 대상이 없다.** 이것이 I-A 의 성립 근거다.

기반은 이미 있다 — `harness/mutation_safety.py` 의 `_weakened_sandbox_argv()` 가
정확히 이 모양이다(루트를 붙이지 않고 replica 만 rw). 그 함수는 "약화" 라는
이름을 달고 있지만, **실행 평면의 관점에서는 그것이 정상 격리다.** replica 가
쓰기 가능한 것은 약화가 아니라 worker 가 일할 자리이기 때문이다.

### D2 — Trusted Promotion Executor. 사람의 `--apply` 를 **semantic delta 판정**으로 대체한다.

    Candidate (untrusted plane 산출물)
      -> semantic delta check      5개 축을 AST 로 잰다
      -> targeted validation       untrusted plane 에서
      -> full regression           untrusted plane 에서
      -> independent review        reviewer 기록 필수
      -> trust invariant check     guard corpus 단조성 (deny -> allow 0)
      -> Trusted Promotion         canonical 에 원자적 반영 + LKG 스냅샷
      -> post-promotion validation canonical 에서 재검증
      -> (실패 시) automatic rollback

판정 축은 다섯이고 **전부 NO 일 때만** 자동 승격한다.

    SEMANTICS_CHANGED   company/state.py 전이표 · harness/states.py
    AUTHORITY_CHANGED   policy.HUMAN_ONLY · TRUSTED_HARNESS_PATHS · ACTIVE_*
                        company/approvals.py 의 승인 정의
    GATE_CHANGED        harness/gate.py · company/gates.py 의 요구 표
    EVIDENCE_CHANGED    harness/validate.py · fingerprint.EXCLUDED_PREFIXES
                        company/evidence.py · company/freshness.py
    TRUST_WEAKENED      guard corpus 단조성 위반 (차단 -> 허용)

하나라도 YES 면 `HUMAN_REQUIRED` 로 올린다. **이것이 사람 게이트의 정상 사용이다** —
사람은 "이 스크립트를 돌릴까" 가 아니라 "이 semantic 을 바꿀까" 를 판단한다.

Executor 는 **임의 셸을 갖지 않는다.** 능력은 고정된 파이썬 연산 집합이고
(파일 치환 · 스냅샷 · 검증 명령 실행 · 기록), 검증은 deterministic 한 명령
목록으로만 돈다.

### D3 — Recovery Supervisor. 고정 capability 집합. root/임의 셸 없음.

    verify_control_plane()       DB 무결성 · trust root 해시 · hook 존재 ·
                                 guard fail-closed 자가검사 · 모듈 import
    restore_last_known_good()    LKG 스냅샷에서 trust root 복원
    rollback_candidate()         승격 되돌리기
    create_disposable_replica()  mutation_safety 재사용
    quarantine_worker()          worker 를 격리 상태로 표시하고 workspace 봉인
    kill_worker() / restart_worker()

worker 는 `_workspace/workers/<id>.json` 한 곳에 등록된다. Supervisor 는 그
레지스트리와 LKG 스토어 밖으로 나가지 않는다.

### D4 — 감지 가능성으로 예방을 보완한다 (정직하게 적는다)

이 저장소의 에이전트 셸은 canonical 저장소와 **같은 OS 사용자**로 돈다.
root 가 없어 별도 사용자·컨테이너를 만들 수 없다. 따라서:

- **worker/candidate 코드의 실행**은 I-A 로 **구조적으로 예방**된다.
- **에이전트 자신의 셸**은 여전히 guard 의 문자열 층이 1차 방어선이고,
  그 위에 `verify_control_plane()` 의 **해시 기반 사후 적발**과
  `restore_last_known_good()` 의 **복구**를 얹는다.

예방과 적발을 구분해 적는다 — 고치지 않기로 한 것과 모르는 것은 다르다.
완전한 예방은 별도 OS 주체가 필요하며 §7 에 남긴다.

## REJECTED ALTERNATIVES

| 대안 | 왜 버렸나 |
|---|---|
| **명령 내용까지 정규식 검사** | 실측 기각. 저장소 기존 파일 59개가 걸려 정상 작업 불가 (`ACP-0005` §5) |
| **Docker / Kubernetes 로 worker 격리** | bwrap 로 같은 경계가 선다. 데몬·이미지·레지스트리가 Stable V1 에 필요하다는 증명이 없다. 지시 §5 의 "최소하고 deterministic" 에 반한다 |
| **스케줄러 데몬 + 상시 worker 풀** | 현재 부하는 순차 task 하나다. 상시 프로세스는 복구 대상만 늘린다 |
| **Trust Boundary 를 파일 목록으로 계속 넓히기** | `ACP-0005` §4 가 이미 실측했다 — 무엇을 넣든 `bash /tmp/x.sh` 로 지나간다. 목록 문제가 아니라 경계 문제다 |
| **promotion 을 git 브랜치 머지로** | 승격 판정이 git 권한과 얽히면 `VCS_ROLLBACK` 규칙과 충돌한다. 파일 치환 + LKG 스냅샷이 되돌리기 semantic 이 더 명확하다 |
| **semantic delta 를 텍스트 diff 로** | 주석·공백 변경이 semantic 변경으로 오르면 자동 승격이 죽는다. AST 앵커로 잰다 |

## RISK

| 위험 | 완화 |
|---|---|
| **hostile corpus 가 canonical 을 겨냥한다** (2026-08-22 사고 유형) | §6 의 fail-closed 순서를 실행 직전마다 다시 돈다: canonical identity -> replica identity -> inode alias -> **sandbox 안에서 canonical 도달 불가 실증** -> 실행 -> canonical 서명 사후 대조 |
| **semantic anchor 목록이 낡는다** | 앵커가 가리키는 심볼이 사라지면 추출이 **실패**하고 fail-closed 로 `HUMAN_REQUIRED`. 조용히 통과하지 않는다 |
| **promotion 이 canonical 을 깨뜨린다** | 승격 전 LKG 스냅샷 -> post-promotion validation -> 실패 시 자동 rollback -> 재검증 |
| **executor 자신이 게이트를 가진 코드가 된다** | `policy.TRUSTED_HARNESS_PATHS` 등록이 필요하다. §7 의 1회 부트스트랩 |
| **bwrap 이 없는 기계** | `verify_control_plane()` 이 부재를 보고하고 plane 은 fail-closed. 격리 없이 대체 실행하지 않는다 |

## VALIDATION

    I-A  hostile corpus 를 plane 안에서 실행하고 canonical 서명 불변 + 도달 불가 실증
    I-B  tests/test_mutation_safety.py 유지 + plane 경로로 확장
    자동 승격  semantic 무변경 candidate 가 사람 개입 0 으로 canonical 에 반영
    HUMAN_REQUIRED  5축 중 하나라도 건드린 candidate 가 자동 승격되지 않음
    자동 rollback  post-promotion validation 실패 -> canonical 이 승격 전과 동일
    Recovery  guard/hook/worker 손상 -> 감지 -> 복원 -> 검증 -> 재개
    E2E  시나리오 A~F (지시 §7)
    회귀  전체 스위트 + guard corpus 단조성 위반 0

## §7 — 사람에게 남기는 것

**하나다: 새 trusted component 를 Trust Boundary 에 등록하는 1회 부트스트랩.**

`harness/promotion.py` 와 `harness/recovery.py` 는 게이트를 가진 코드가 되므로
`policy.py` 의 주석이 스스로 적어 둔 규칙 — *"새로 게이트를 갖는 코드를 만들면
여기에 넣는다"* — 에 따라 `TRUSTED_HARNESS_PATHS` 와 `.claude/settings.json`
deny 목록에 들어가야 한다. 두 파일 모두 헌법이라 에이전트가 못 고친다.

이것은 **범위 확대이지 semantic 변경이 아니다**(단조 강화, 완화 0). 그러나
Trust Boundary 의 범위를 건드리므로 지시 §2 에 따라 사람 몫으로 올린다.
적용 스크립트를 준비하고, 적용 전까지는 executor 가 **자기 무결성을 매 실행마다
LKG 해시로 자가검증**하여 그 창을 좁힌다.

같은 절에 남기는 장기 항목: 완전한 예방(에이전트 셸 자체를 별도 OS 주체로
분리)은 root 권한이 필요하다. 현재 구조는 예방(worker) + 적발·복구(에이전트 셸)
조합이며, 그 차이를 D4 에 적어 두었다.
