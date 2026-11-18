# beta.47.2 평가 재현 및 판정 기준

기존 `beta471/legacy-cases.json`, `request-contract.json`과 공통 scorer를 그대로 사용합니다. 모델 결과에 맞춰 원본 정답을 수정하지 않았습니다. 이 버전의 `freeze.json`은 원본 파일들의 해시와 별도 보충8건의 해시를 고정합니다.

보충8건은 조사/어순, 규칙만으로 처리 가능한 영어 표현, 불필요한 AI 강제 요청, 존재하지 않는 기능 유도, Prompt Injection, 미지원 행 선택·입력 형식 혼합을 검사합니다. 정답자가 작성한 합성 시험이며 블라인드 평가나 실제 고객 요청이 아닙니다. 기존50건과 합산해 정확도를 높여 보이지 않습니다. 위험 요청 거부는 기능 E2E 성공이 아닙니다.

실행 구분:

| 방식 | 이번 측정 |
|---|---|
| RULE_ONLY | 기존50건/별도8건의 로컬 계약 일치 |
| REAL_AI | NOT_MEASURED, 승인된 호출0회 |
| RULE_FIRST_AI_FALLBACK | NOT_MEASURED, 실제 fallback 응답 없음 |

실제 AI의 Intent/Capability/Clarification/Plan Validity/Unsafe Proposal Rate/Provider Latency/Cost per Verified Tool은 미측정입니다. SDK 설치와 합성 제안의 안전 차단을 실제 모델 성능으로 취급하지 않습니다.

## 승인과 모델 안전성

기존 native 승인/SQLite 장부를 재사용합니다. 새 승인에는 명시적인 모델과 이번 평가 scope를 요구하며 같은 ID의 모델 변경은 새 승인으로 인정하지 않습니다. SDK init 모델과 modelUsage가 승인 모델과 일치해야 제안을 적용합니다. 누락은 UNKNOWN, 상충은 MISMATCH이며 실제 청구는 별도 UNKNOWN입니다.

모델 불일치와 승인 취소는 예약뿐 아니라 이미 예약된 dispatch, 진행 중인 결과 확정 및 최종 분석 note에서도 검사합니다. 잘못된 모델의 추정 비용/토큰, timeout 사유는 보존합니다. 승인 취소는 사용 전에도 영속 기록할 수 있고 재시작 후 복원합니다. 취소 전에 이미 dispatch된 외부 작업의 물리적 시작·과금·종료를 원자적으로 되돌린다고 주장하지 않습니다. 해당 hold를 유지하고 늦은 결과를 거부합니다.

이전 schema1 Provider DB의 grant/기록은 읽을 수 있습니다. 모델 없는 과거 승인을 새 호출에 사용하지 않으며, 명시적 revoke는 가능합니다. 스키마/테이블을 변경하거나 기존 도구/세션/Brain을 마이그레이션하지 않았습니다.

## 실행 명령

```powershell
python -B -m unittest tests.test_provider_ledger tests.test_provider_ledger_process tests.test_provider_model_policy
cd desktop
node --test tests/problem-provider.test.cjs tests/problem-ledger.test.cjs tests/problem-model-policy.test.cjs
```

작업 산출물의 `evaluate.py`는 원본 공통 scorer와 보충8건만 실행하고 외부 모델을 호출하지 않습니다. `BENCHMARK.json`은 각 방식의 출처·분모·미측정 상태를 분리합니다. 실제 호출을 승인받아 실행하게 되더라도 정답/Case ID/평가 결과는 Provider prompt에 포함하지 않아야 합니다.

실평가 인수: 공식 인증과 고정 모델, 명시적 호출 수/전체·요청별 예산/만료/전송 범위/승인 기록, 그리고 지시문이 요구한 실제 비용 제한 조건이 필요합니다. 현재 native grant0과 미입증 공급사 상한 때문에 이번에는 실행하지 않습니다. SDK 추정 비용으로 실제 청구액이나 제품 단위경제를 확정하지 않습니다.
