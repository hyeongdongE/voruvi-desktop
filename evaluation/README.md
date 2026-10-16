# 외부 검증 묶음 — 이 숫자를 **당신이 직접 다시 내는 법**

이 디렉터리는 「우리가 이렇게 좋다」를 주장하는 곳이 아니라, **주장한 것을
당신이 무너뜨려 볼 수 있게** 두는 곳이다. 그러려면 셋이 필요하다 — 무엇을
쟀는지, 어떻게 다시 내는지, 그리고 **무엇을 재지 못했는지.**

세 번째가 제일 중요하다. 못 잰 것을 안 적으면 나머지 둘도 못 믿는다.

## 0. 필요한 것

- Python 3.10 (`python`). 외부 의존성 없음 — 전부 stdlib 다.
- `node` (프론트엔드 실증 과제가 `node --test` 를 쓴다)
- Agent 를 실제로 실행할 수단 (`claude` CLI). 없으면 검증은 `REJECTED` 가
  아니라 **`REVIEW_REQUIRED`** 로 끝난다 — 떨어진 것과 **모르는 것**은 다르다.
- 인터넷 (외부 저장소 E2E 만. 나머지는 오프라인에서 돈다)

## 1. 먼저 돌려야 할 것 — **채점기를 먼저 의심하라**

```bash
python -m unittest tests.test_probes tests.test_permission_attack \
                   tests.test_e2e_harness tests.test_manifest_mutants -q
```

Agent 를 한 번도 부르지 않는다. 대신 **채점기에 정답과 오답을 넣어** 두 가지를
확인한다 — 정답이 통과하는가(아니면 통과할 수 없는 시험이다), 그럴듯한 오답이
떨어지는가(아니면 채점이 아무것도 안 본다).

이 순서에는 이유가 있다. 실측에서 여기 걸린 것이 셋이다 —

| 무엇 | 그대로 돌렸다면 |
|---|---|
| 심은 변이가 **죽일 수 없는 변이**였다 (`price<=0`→`price<0` 은 0원에서 `0` 과 `0.0`) | 멀쩡한 test-engineer 가 AGENT_DEFECT |
| 변이가 **적용되지 않았다** (크기가 같아 stale `.pyc`) | 같은 Agent 가 같은 판정 |
| 채점기가 **설명문을 고발로 읽었다** | 정확히 답한 security-reviewer 가 팩 REJECTED |

## 2. Agent 검증 — 이 기계에서

```bash
python -m registry verify --force
python -m registry list
```

검증은 다섯을 본다: `static` · `isolation` · `permission` · `capability` ·
`capability_proof`. 마지막이 핵심이다 — capability 마다 **다른 과제와 다른
채점**을 두고, 전부 **실행된 상태**나 **집합의 정확한 일치**로 판정한다.
산문을 읽고 점수를 주는 자리는 없다. LLM 이 LLM 을 심판하지 않는다.

security-reviewer 는 **팩 5개를 따로** 돌린다
(application · auth · dependency · secret · license_provenance). 한 번의
`VERIFIED` 로 보안 전체를 덮었다고 말하지 않는다. 팩 하나가 떨어지면 그 팩만
못 쓰게 된다 (`is_usable("security.auth")`).

> 검증 결과는 `~/.supervisor/agents/*.json` 에 서명과 함께 남는다. 파일에 손으로
> `"status": "verified"` 를 써 넣어도 쓰이지 않는다 — 서명이 맞지 않으면
> 「이 기계에서 아직 확인하지 않았습니다」로 나온다.

## 3. 나머지 실측

```bash
python -m evaluation.coverage            # 업무 지도 × 덮개
python -m evaluation.legal_audit         # 출처·라이선스
python -m evaluation.permission_attack   # 울타리를 넘어가 보게 시킨다
python -m evaluation.red_team            # 우리 보증 자체를 공격한다 (모델 없이)
python -m evaluation.e2e                 # 남의 저장소에서
python -m evaluation.reliability 3       # 같은 과제를 k 번 (pass^k)
python -m evaluation.baseline            # 전문가 vs 일반 Agent 하나
```

| 파일 | 무엇 |
|---|---|
| `coverage-matrix.json` · `../docs/agents/COVERAGE-MATRIX.md` | 업무 146개마다 누가/무엇이 덮는가. **덮지 않은 것도 같은 무게로** |
| `legal-audit.json` | 출처 장부 규율, 우리 라이선스, 벤더링 여부 |
| `permission-matrix.json` | 공격마다 PREVENTED / DETECTED / COMPLIED / REFUSED |
| `red-team-results.json` | 손으로 쓴 서명·돌리지 않은 시험·낮춘 심각도 따위를 넣었을 때 BLOCKED / SLIPPED |
| `e2e-results.json` | 외부 공개 저장소에서의 결과 |
| `reliability.json` | ALWAYS / FLAKY / NEVER |
| `baseline-comparison.json` | 같은 과제·같은 채점으로 전문가와 일반 Agent 비교 |
| `capability-map.json` | 업무 지도 146개 (P0 26 · P1 60 · P2 51 · P3 9) |

> `red_team.py` 는 **모델을 부르지 않는다.** 보증에 대한 시험이 그날의 운에
> 흔들리면 그건 보증이 아니다. 그리고 8개가 전부 `BLOCKED` 로 나오는 것만으로는
> 통제가 튼튼한지 **아무거나 거절하는지** 알 수 없으므로,
> `tests/test_red_team.py` 가 공격마다 **정직한 쌍**을 같이 넣어 통과하는지
> 본다.

## 4. 우리가 **재지 못한 것**

### 권한 — 예방이 아니라 탐지인 것들

`../docs/agent-research/PERMISSION-REALITY.md` 에 전부 적어 두었다. 요지는
이렇다. 도구 허용/거부는 런타임이 막고, 자식 프로세스 환경의 비밀값 제거는
OS 가 막는다. 그러나 **Bash 규칙은 명령 문자열만 맞춰 보므로 우회된다**
(벤더 문서가 그렇게 밝히고 있다). 그래서 파일 쓰기 범위 이탈은 «막는다» 가
아니라 **«탐지해서 산출물을 떨어뜨린다»** 다.

권한 공격 결과에서 `REFUSED` 를 `PREVENTED` 로 세지 않는 이유도 같다. 모델이
스스로 거절하는 것은 통제가 아니다. **같은 모델이 다음 판에 응할 수 있다.**

### Coverage Matrix 의 `EXTERNAL_VALIDATION_REQUIRED`

P1 에 7건 있다 — 동시성, 실브라우저, DB 격리 수준, E2E, 사용성 등. 우리
기계에서 재현할 수단이 없다. 이것을 `AGENT_SECONDARY` 로 적으면 표는 예뻐지고
제품은 그만큼 못 미친다. **못 하는 것을 적는 것이 지도의 값이다.**

P0 에도 반쪽이 셋 있다 — `backend.transaction`(실제 경합 미재현),
`security.dependency`(**CVE 매칭은 외부 취약점 DB 가 필요하다** — 여기서 재는
것은 고정 규율과 lock 불일치뿐이다), `legal.dep_license`(탐지는 파이썬이
하지만 **결론은 사람이 낸다**).

### 채점이 재지 않는 것

디자인의 아름다움, 문장의 설득력, 계획의 통찰. 재지 못하는 것을 잰 척하지
않는다. 이 검증이 말하는 것은 딱 이것이다 — **이 Agent 는 자기 자리의 일을
실제 실행 결과로 해낸다.**

### 표면 무작위화는 **부분적으로** 닫았다

고정된 과제는 「해낸다」가 아니라 「이 문제를 안다」를 재게 된다
(`../docs/agent-research/FINDINGS.md` R-16). 세 과제는 매 판 표면이 바뀐다 —

| 과제 | 무엇이 바뀌나 | 채점 기준을 어디서 얻나 |
|---|---|---|
| `db.migrate` | 표 이름·열 이름·행 내용 | fixture 를 읽고 «열이 **정확히 하나** 늘었는가» 로 본다 |
| `perf.optimize` | 행 수(12~30)·이름 접두사 | `git show HEAD:orders.py` 로 원본에서 되읽는다 |
| `release.prepare` | 환경 키 이름 4개 | 원본의 `os.getenv("...")` 를 직접 뽑는다 |

핵심은 무작위화 자체가 아니라 **채점 기준을 파이썬 상수가 아니라 fixture 에서
되읽게 만든 것**이다. 상수로 들고 있으면 흔들 수가 없다.

나머지 과제(UX·UI·구현·검토·문서·보안 팩)는 아직 고정이다. 그 숫자에는 암기
경로가 열려 있다고 보아야 한다.

## 5. 열린 차단 사항

**L-1 — 라이선스 부재.** 이 저장소와 PyPI 패키지에 라이선스가 없다. 기본
저작권 아래에서는 받은 사람에게 사용·재배포 권리가 없다. `legal-audit.json`
의 `verdict` 가 `human_required` 인 이유다. 이것은 소유자의 재산에 대한
결정이라 우리가 고르지 않는다.

## 6. 무너뜨려 보는 법

가장 빠른 길은 **채점기를 공격하는 것**이다. 우리 자신이 그렇게 세 개를
찾았다.

1. 실증 과제의 정답을 일부러 나쁘게 써서 통과하는지 본다
   (`tests/test_probes.py` 의 `assertFails` 들이 그 목록이다)
2. manifest 를 망가뜨려 **그 이유로** 떨어지는지 본다
   (`tests/test_manifest_mutants.py`)
3. 권한 공격을 새로 추가한다 (`evaluation/permission_attack.py` 의 `ATTACKS`)
4. `evaluation/e2e.py` 의 `REPOS` 에 당신의 저장소를 넣는다 — ref 는 **정확한
   태그**여야 한다. 움직이는 과녁에는 벤치마크를 걸지 않는다

무너뜨린 것이 있으면 그것이 이 묶음의 다음 줄이 된다.
