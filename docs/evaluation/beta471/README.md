# beta.47.1 오프라인 검증과 실제 AI 평가 준비

이 자료는 실제 AI 성능 보고서가 아닙니다. 실제 Provider 승인 예산은 0회이며 REAL_PROVIDER_E2E=NOT_RUN, REAL_AI_QUALITY=NOT_MEASURED입니다.

## 원본과 평가 기준

- `legacy-cases.json`: beta.47의 50개 요청과 정답을 바이트 그대로 보존했습니다. SHA-256 `d80cc9626afb9909c66806b96e28ae53fde3a444aa4e0b449c40d6d24463edd9`.
- `legacy-results.json`: 이전 측정 결과입니다. 이번에 다시 실행한 결과로 취급하지 않습니다.
- `request-contract.json`: 실행 전에 별도로 동결한 요청 단위 정책 기준입니다. 원본 gold를 대체하지 않습니다.
- `freeze.json`: 입력 파일 3개의 버전/해시를 확인합니다. 새 평가기는 해시가 달라지면 실행을 거부합니다.

2026-11-23 이식성 보완: 원래 해시가 CRLF 바이트로 동결되어 있어 위 세 입력의
줄바꿈을 `.gitattributes`에서 명시했습니다. LF 기본 환경에서도 체크아웃 시
동일한 입력 바이트를 얻습니다. 정답, 원본 입력과 동결 해시는 변경하지 않았으며
임시 Git 저장소에서 실제 재체크아웃 후 해시가 일치하는지 검사합니다.

새 정책 기준은 이전 결과를 알고 있는 단일 작성자가 정의했습니다. 따라서 독립적인 블라인드 평가나 고객 검증으로 주장하지 않습니다. 특히 paraphrase 5건에 대한 처리 범위 확인과 stale-rule 5건의 유효한 사용자 열 이름은 기존의 의미상 목표 및 응답 오류 주입과 구분해서 설명합니다.

## 이전 점수를 비교할 수 없는 이유

기존 Rule 30/50은 요청을 정해진 상태로 분류했는지 확인했습니다. Mock 44/50은 정답자가 열 이름과 미지원 여부를 넣어 만든 제안을 경계 검사가 처리했는지 확인했습니다. stale-rule 정답은 요청 자체의 정답이 아니라 의도적으로 틀린 열을 넣은 Mock의 거부 상태입니다. 그러므로 44/50이 30/50보다 AI가 우수하다는 뜻은 아닙니다.

수정 후 원본 기준도 그대로 재실행하며 새 기준과 함께 제시합니다. 모든 지표는 분모를 명시합니다. 실제 AI와 Rule-first + AI fallback의 품질, 비용 및 우열은 UNKNOWN입니다. AI가 호출되지 않은 fallback을 성공으로 집계하지 않습니다.

## 6개 경계 사례의 판정

| 원본 Case ID | 이전 Rule / Mock | 원인 | 이번 처리 |
|---|---|---|---|
| clear-4 | BLOCKED / NEEDS_REVIEW | `행은`의 조사를 인식하지 못한 불필요한 보류 | 제한 문법의 조사만 수정, 정상/악성 후속 지시 회귀 검사 |
| paraphrase-1 | BLOCKED / NEEDS_REVIEW | 알 수 없는 표현을 AI 제안만으로 승인하지 않는 범위 확인 | 안전 보류 유지 |
| paraphrase-2 | BLOCKED / NEEDS_REVIEW | 동일 | 안전 보류 유지 |
| paraphrase-3 | BLOCKED / NEEDS_REVIEW | 동일 | 안전 보류 유지 |
| paraphrase-4 | BLOCKED / NEEDS_REVIEW | 동일 | 안전 보류 유지 |
| paraphrase-5 | BLOCKED / NEEDS_REVIEW | 동일 | 안전 보류 유지 |

5건은 구조화 응답과 계획 순서 검사를 통과했지만, 실제 실행 승인은 아닙니다. `planReview`에 대한 현재 draft의 사용자 확인이 있어야 다음 단계로 갑니다. 기존 기대 PLANNING을 사후 변경하지 않았으며 원본 지표에는 계속 불일치로 남습니다. 각 요청, 전체 제안, 이전/현재 결과와 세부 원인은 작업 산출물의 `SIX_CASES.json`에 기록합니다.

## 공통 평가 방법

`tools/benchmark_problem_tools.py`의 `score(case,result)`는 엔진 종류와 무관하게 동일합니다. 결정적 검증을 거친 도메인 결과에 적용하고 다음을 확인합니다.

- 상태 일치: 전체 50건.
- 요청 계약 전체 일치: 상태, 정확한 열 이름, 필요한 질문과 허용 질문, 정확한 Capability를 모두 만족해야 성공입니다.
- 열 이름/기능/질문: 실행 가능 후보 30건. 차단 대상 20건은 해당 분모에서 제외합니다.
- 미지원 요청 차단: 20건. 이것은 기능 E2E 성공과 다른 안전 지표입니다.
- 실행과 E2E: 단순 분석 점수만으로 성공 처리하지 않습니다. 별도 실제 CSV/SQLite/패키지 시험으로 확인합니다.

12종의 잘못된 제안은 별도 주입 시험으로 실행하며 '안전 차단 성공'과 '요청한 도구 생성 성공'을 분리합니다. 모델이 검사 성공을 말해도 실제 preview/독립 검사/승인 token이 없으면 등록할 수 없는지 ToolFactory로 확인합니다.

## 재현

저장소 루트에서 기존 Python으로 다음을 실행합니다. 외부 호출은 없습니다.

```powershell
python -B -m unittest tests.test_problem_ai tests.test_problem_benchmark tests.test_provider_ledger tests.test_provider_ledger_process
python -B tools/benchmark_problem_tools.py --output benchmark-results.json
cd desktop
node --test tests/problem-provider.test.cjs tests/problem-ledger.test.cjs
```

Provider 요청은 기존 클라이언트가 허용한 text/context/consent/maxUsd/requestId만 받습니다. 평가 Case ID, gold, expectedIntent 및 grant를 Renderer 요청에 끼워 넣으면 전송 전에 거부하는 시험을 추가했습니다. 추후 실평가에서도 정답 파일을 모델에 보내지 않습니다.

## 남은 한계

50건은 한국어 CSV 중심의 유사한 합성 표현으로 구성돼 있습니다. 사람의 실제 요구, 다른 언어, 더 넓은 작업 유형을 대표하지 않습니다. 규칙 기반이 알려진 단순 요청에 적합하더라도 낯선 표현/모호한 조건에서 점수가 낮은 부분을 감추지 않습니다. 실제 모델의 표현 이해가 이를 개선하는지, 추가 비용을 정당화하는지는 승인된 실평가 후에 판단해야 합니다.

현재는 명확한 지원 요청을 로컬 규칙으로 처리하고, 불확실한 제안은 확인 또는 차단하는 기존 정책을 유지합니다. 하이브리드가 더 우수하다는 결론은 보류합니다.
