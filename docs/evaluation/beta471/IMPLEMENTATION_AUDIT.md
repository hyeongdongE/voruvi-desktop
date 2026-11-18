# beta.47.1 코드 기준 현황

실제 제품 저장소는 `C:/Dev/AI-Supervisor`, 별도 실험 작업본은 `C:/Dev/.artifacts/voruvi-beta471-20261105/source`입니다. 기준 HEAD는 `04a5c43031ae2b12f01b42e6a68204b60f2d014f`, 브랜치는 `gui/windows-start`입니다. 기존 미커밋 소스 1207개의 시작 해시와 Index 해시를 보존했습니다. 이전 beta.47 보고서를 확인한 뒤 이번 작업에서 별도로 Desktop 826, 관련 Python 251 기준선을 실행해 모두 통과했습니다. 과거 결과를 새 결과로 합산하지 않습니다.

| 구성요소 | 상태 | 실제 코드/검증 범위 |
|---|---|---|
| Problem Understanding | PARTIAL | `personal_tools/problem.py`, `problem_ai.py`: 제한 문법/미신뢰 제안 검증 구현. 실제 모델 해석 품질 미측정 |
| Capability Selection | IMPLEMENTED | 기존 6개 CSV 블록 allowlist와 버전/순서 검사. 실제 AI 선택 정확도는 별도 미측정 |
| Tool Composition/Registry | IMPLEMENTED | 고정 선언형 CSV recipe, 기존 검증 도구 우선 재사용. 임의 코드 생성 비활성 |
| Tool Runtime | IMPLEMENTED | 실제 CSV 읽기/매핑/병합/정확한 중복 제거/새 파일 저장 |
| Verification | IMPLEMENTED | 원본 값/순서/행 수/키/Decimal 합계 독립 비교. 모델의 성공 문장은 증거로 사용하지 않음 |
| Human Approval | IMPLEMENTED | preview와 원본/규칙/버전에 묶인 토큰, 오래된 승인 및 재확정 차단. 자동 시험 승인은 실제 사람 승인과 구분 |
| Provider Adapter | PARTIAL | 기존 Claude SDK 경로와 예산/외부전송 경계 연결. Mock 검증됨, 실제 SDK 모델 요청 NOT_RUN |
| Provider Authentication | UNKNOWN | CLI binary 존재만 확인. 인증 상태·계정별 공식 사용 범위는 미확인 |
| Token Measurement | PARTIAL | 기존 Provider 이벤트 파서와 modelUsage 처리 시험. 실제 이번 모델 사용량 없음 |
| Cost Ledger | IMPLEMENTED | 별도 SQLite의 immutable grant/예약/정산/중복/복구/예산 경합 검사. 실제 청구 정합성 UNKNOWN |
| Execution State/Recovery | IMPLEMENTED | 예약/전송/확정/불확실/취소와 lease 기반 복구. 불확실 외부 호출 자동 재시도 없음 |
| Evidence | IMPLEMENTED | 실제 파일 해시와 도구/버전/실행 결과 연결. 분석 제안만으로 evidence 생성 안 됨 |
| Agent Orchestration/Rework | IMPLEMENTED | 기존 실행·협업/검증·재작업 회귀 유지. 단순 CSV 생성에 새로운 다중 Agent 호출 추가 안 함 |
| Second Brain | IMPLEMENTED | 기존 Gateway 및 로컬 지식 경로 유지. 파일 원문을 자동으로 Brain에 승격하지 않음 |
| Personal Tool Storage | IMPLEMENTED | 기존 factory.sqlite3 스키마/버전/이력/휴지통/복원. 이번 버전은 기존 DB 마이그레이션 변경 없음 |
| Desktop UI | IMPLEMENTED | 기존 입력/질문/미리보기/승인/도구함 유지. 실제 AI 꺼짐과 합성 harness 표기를 구분 |
| Windows Packaging | PARTIAL | 별도 dir/NSIS 후보 빌드와 실행 검증은 작업 산출물로 기록. 실제 NSIS 설치·업그레이드는 NOT_RUN |

IMPLEMENTED는 해당 로컬 코드와 시험 범위를 뜻하며 실제 AI 또는 실제 고객 검증을 의미하지 않습니다. 결제·상용 경제성·사용자 가치 검증은 이번 범위에서 수행하지 않습니다.

## 변경과 재사용

기존 장부, Provider framework, CSV 런타임, SQLite 스키마, UI 구조를 재사용합니다. 제품 동작 수정은 `행은`처럼 명사 뒤의 지정된 조사를 제한 문법에서 수용하는 범위입니다. 알려지지 않은 후속 지시와 미지원 기능은 계속 보류/차단합니다. 새로운 작업 유형이나 실행 권한은 추가하지 않습니다.

## 환경상 별도 차단

저장소 bootstrap 명령은 기존 `harness/promotion.py`의 Unix 전용 fcntl import로, harness status는 WinError 2로 Windows에서 실행되지 않았습니다. 이 실패 로그는 이번 작업 루트 BOOTSTRAP.txt/HARNESS.txt에 별도로 보존합니다. 이를 Desktop/Python 회귀 통과에 포함하지 않으며, 무관한 실행 하네스를 임의 변경해 게이트를 우회하지 않습니다. 실제 Electron 도구 실행은 기존 로컬 desktop engine 경로로 별도 검증합니다.

## 제품/사업 판정 경계

로컬 실행 및 안전한 차단 성공은 고객의 구매 의사 또는 AI 우수성의 증거가 아닙니다. 기존 평가의 Mock이 더 높은 점수를 얻은 것은 정답을 사용한 제안 검사의 결과입니다. 실제 모델 결과가 없으므로 Rule-only/AI-only/하이브리드의 우열, 도구당 실제 AI 원가, 과금의 경제성은 UNKNOWN으로 유지합니다.
