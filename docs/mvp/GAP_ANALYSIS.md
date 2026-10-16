# 사업계획 대비 구현 공백

근거는 2026-10-14 사업계획서 v2의 동봉 추출본과 Audit-First v5다. 경쟁사, 시장 수치와 가격을 새로 검증한 결과는 아니다.

| 사업 요구 | 재사용 기반 | 실제 공백과 우선순위 |
|---|---|---|
| p4 Living Outcome Contract | Task acceptance_criteria와 구조화 요청, Company ProductSpec 및 Artifact 버전 | 고객이 대상과 기준 버전을 편집하고 명시 승인하는 GUI 연결. P0 |
| p4, p8 Proof of Outcome | runs, Findings, 독립 Review, Evidence 해시와 실행 provenance | 사용자가 원본 요청과 실제 검증 기록을 한 작업 공간에서 읽는 연결. 첫 P0 |
| p4 변경 후 효력 평가 | source fingerprint, exact artifact lineage와 Gate freshness | 새 고객 대상 선택과 criterion 단위 현재 결과의 보수적 계산을 UI와 연결. P0 |
| p7 호출 비용 통제 | 실행 시간과 횟수 제약, 일부 Provider 비용 telemetry | 원자적 고객 예산 예약, 통화 및 단가 버전, 불명확 청구 정산. 유료 AI 대화 이전 P0 |
| p8 고객 코드 격리 | cross-root 계약과 authority 관련 소스 | 외부 고객에게 제공할 실행 격리 검증. 현재 LEGACY를 격리 완료로 표시하면 안 됨 |
| p9, p11 셀프서비스와 영문 GUI | 현재 운영자 웹, request intake와 read-only API | 대화 저장, 고객 소유권, 기준 승인, GitHub 연결과 재검증을 순차 연결 |
| p15 효과 측정 | derived engineering metrics와 실제 실행 이력 | 동일 과제 A/B/C와 사람 개입 시간 측정. 비교 기준선 없이 개선율 주장 금지 |

첫 작업 공간은 기존 영속 기록을 읽는 기반이다. 현재 Evidence 등록이나 Task COMPLETED만으로 최신 대상이 VERIFIED라고 표시하지 않는다. 새 대상의 freshness와 criterion coverage를 평가할 서버 계약이 연결될 때까지 현재 검증은 UNKNOWN으로 표시한다.

일반 고객 인증, 사전 예산 원장, 실제 GitHub 및 공식 AI 연동과 안전한 검사 경로가 아직 연결되지 않아 외부 GUI 베타와 유료 준비 게이트는 BLOCKED다. 상품의 공개나 결제는 이번 개발 요청의 자동 승인 범위가 아니다.
