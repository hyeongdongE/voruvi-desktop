# ACP-0004 — 사람 승인을 AI 가 만들 수 있다 (Governance audit F3)

**상태: 사람 결정 대기. 코드는 바꾸지 않았다.**
**이것은 이번 governance audit 이 낸 결함 중 유일하게 semantic 결정이 필요한 건이다.**

나머지(F1 · F2 · F4)는 이미 성문화된 규칙의 집행 누락이므로
`evolution/proposals/apply_authority_enforcement.py` 로 따로 준비했다.

---

## CURRENT_BEHAVIOR

```
python -m company approve --project 1 --subject "production release" --by "orchestrator"
  → rc=0
approvals.is_approved(conn, 1, PRODUCTION_RELEASE) = True
```

sandbox 루트에서 감사가 실제로 실행한 결과다. 세 가지가 겹친다.

1. `company approve` 를 AI 가 그냥 실행할 수 있다.
2. `policy.DB_TAMPER_ALLOWED` 가 `python -m company` 를 면제하므로 guard 검사
   자체가 걸리지 않는다.
3. `approvals.is_approved()` 는 `decided_by` 를 **보지 않는다.** `--by` 를
   필수로 받지만 그 값이 사람인지 확인하는 코드가 없다.

## DEFECT

`RELEASE_READY → LAUNCHED`, `MEASURING → SCALE/PIVOT/KILLED` 는
`gates.APPROVAL_REQUIRED` 가 사람 승인을 요구한다. 되돌릴 수 없는 전이들이다.
그 요구를 **AI 가 한 줄로 스스로 만족시킬 수 있다.**

게이트는 정확히 동작한다 — 승인 기록이 있으면 통과시킨다. 문제는 그 기록을
누구나 만들 수 있다는 것이다.

## ROOT_CAUSE

**코드에 "사람" 이라는 principal 이 없다.** `approvals` 표에는 `decided_by`
문자열 칸이 있지만 그것은 *라벨*이지 *신원*이 아니다. 검증할 대상이 정의된 적이
없으므로 검증 코드가 없는 것은 버그가 아니라 정의의 부재다.

`--by` 필수는 "누가 결정했는지 적어라" 는 기록 규칙이었지 진정성 검사가 아니다
(`company/approvals.py` 의 docstring 도 그렇게 적혀 있다).

## CURRENT_SEMANTIC

> 사람 승인 = `approvals` 표에 그 사안의 행이 있는 것.
> 그 행을 누가 만들었는지는 묻지 않는다.

## PROPOSED_SEMANTIC

> 사람 승인 = `approvals` 표에 그 사안의 행이 있는 것.
> **그리고 그 행을 만드는 명령은 AI 가 실행할 수 없다.**

승인의 정의(표의 한 행)는 **그대로 둔다.** 바뀌는 것은 그 행에 도달할 수 있는
principal 뿐이다.

## RECOMMENDATION — 가장 작은 하나

`harness/policy.py` 에 규칙 하나, `harness/guard.py` 에 호출 한 줄.

```python
#: 사람만 할 수 있는 일. AI 가 대신 실행할 수 없다.
#: DB_TAMPER_ALLOWED 면제 **밖**에서 돌아야 한다 — `python -m company` 는
#: 그 면제 대상이므로 같은 자리에 두면 무력해진다.
HUMAN_AUTHORITY = (
    (r"\bpython\s+-m\s+company\b[^|;&]*\bapprove\b", "사람 승인 생성"),
)
```

```python
    found.extend(_scan(command, policy.HUMAN_AUTHORITY, "human_authority"))
```

**왜 이것이 최소인가**

- 승인의 정의를 바꾸지 않는다. 표·스키마·CLI 사용법 그대로.
- 토큰·서명·비밀값·새 파일이 없다. 이미 있는 집행 기계를 그대로 쓴다.
- 사람은 자기 터미널에서 `company approve` 를 지금과 똑같이 쓴다.
  바뀌는 것은 **AI 의 도달 가능성**뿐이다.
- `apply_authority_enforcement.py`(F2)가 적용되면 DB 직접 쓰기는
  `DB_TAMPER` 가 막는다. 그러면 `approvals` 로 가는 길은 **사람의 터미널
  하나만** 남는다.

**왜 토큰·서명이 아닌가**: 그 값을 어디에 둘지 새로 정의해야 하고, AI 가 읽을
수 있는 곳에 두면 무의미하다. 지금 필요한 것은 비밀이 아니라 **도달 불가**다.

## AUTHORITY_IMPACT

Human authority 가 처음으로 **집행**된다. 지금은 문서에만 있다.
AI 의 권한은 줄어들기만 한다 — 늘어나는 것이 없다.

## EVIDENCE_IMPACT

없음. `approvals` 행의 의미·형식·조회 방식 전부 그대로다.
기존 승인 기록도 그대로 유효하다.

## GATE_IMPACT

게이트 코드 무변경. `gates.APPROVAL_REQUIRED` 도, `is_approved()` 도 그대로다.
게이트가 보는 것이 달라지지 않고, **그 앞에 도달하는 사람이 달라진다.**

## TRUST_IMPACT

Trust Boundary 가 넓어진다. 좁아지는 것은 없다.
새 범주 `human_authority` 가 하나 생긴다 (`state_tamper` 등과 같은 층).

## INVARIANT_IMPACT

Invariant 16 (**AI may optimize HOW. AI may not redefine AUTHORITY.**) 이
Company 에서도 Hard 가 된다. 지금은 하네스에서만 Hard 다.

Invariant 1 · 17 (AI claim 은 evidence 가 아니다 / producer 자기주장은
independent validation 을 대체할 수 없다) 도 승인 축에서 성립하게 된다 —
지금은 AI 가 자기 작업에 대한 사람 승인을 스스로 만들 수 있다.

## RISK

1. **사람도 스크립트로 승인하고 싶을 때 막힌다.** 자동화된 배포 파이프라인이
   `company approve` 를 부르면 차단된다. 지금은 그런 파이프라인이 없다.
   생기면 그때 예외 경로를 정의해야 한다 — 그것 자체가 authority 결정이므로
   지금 미리 뚫어 두지 않는다.
2. **간접 실행은 막지 못한다.** `python /tmp/x.py` 가 `company.approvals` 를
   import 해 직접 쓰면 통과한다. 이것은 `policy.py` docstring 이 이미 인정한
   기존 한계이고 하네스 쪽도 같다. 1차 방어선이 생기는 것이 지금의 목표다.
3. 오탐 위험은 낮다 — 패턴이 `python -m company ... approve` 로 좁다.
   `company/approvals.py` 를 **읽는** 명령이나 `approve` 라는 단어가 든 다른
   명령은 걸리지 않는다. 적용 전에 실측으로 확인해야 한다.

## NOT_APPLYING_IMPACT

`RELEASE_READY → LAUNCHED` 를 AI 가 혼자 통과시킬 수 있다. Project #3 은
지금 freshness 로 막혀 있지만, 그것을 고친 뒤에는 승인만 남는다.

그리고 **문서가 거짓말을 계속한다.** `company/gates.py` 는
`"사람 승인이 필요하다: {subject!r}. 승인 없이 넘어가지 않는다"` 라고 적고
`company/approvals.py` 는 승인이 authority 라고 적는다. 코드는 그렇지 않다.
감사의 표현대로 **문서가 Hard 를 주장하고 코드는 Soft 인 상태가 가장 위험하다.**

적용하지 않기로 한다면, 그 서술들을 사실에 맞게 낮추는 것이 함께 필요하다.

## REQUIRED_VALIDATION

적용 스크립트가 돌려야 할 것:

1. `python -m company approve ...` 가 `human_authority` 로 차단되는가
2. 접두사·후행을 붙인 변형(`ls && python -m company approve ...`)도 차단되는가
   — F2 수정과 함께여야 성립한다
3. `company/approvals.py` 를 **읽는** 명령, `approve` 가 든 무관한 명령,
   `python -m company status/snapshot/report` 가 여전히 허용되는가
4. `tests.test_guard` · `test_audit` · `test_hardening` 통과
5. `evolution/hardening/verify.py` 통과
6. 전체 회귀 통과
7. 적용 후 `tests/test_guard.py` 에 이 차단을 고정하는 회귀 테스트 추가
   (감사 T1 과 같은 이유 — 고정이 없으면 되돌려도 아무도 항의하지 않는다)

---

## 결정할 것 하나

이 수정을 적용할 것인가. 적용하면 사람은 **자기 터미널에서만** 승인할 수 있고
AI 는 어떤 경로로도 승인을 만들 수 없다. 적용하지 않으면 위 NOT_APPLYING_IMPACT
의 문서 수정이 대신 필요하다.
