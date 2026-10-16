# AI Supervisor 재사용 맵

| 기존 자산 | 판단 | 개발 적용 |
|---|---|---|
| Company Project와 lifecycle, Artifact | 유지 | 프로젝트와 산출물 상태의 정본을 바꾸지 않음 |
| Harness Task, claim, 실행, Test, Review, Finding, Rework와 Gate | 유지 | 새로운 작업 완료 엔진이나 검증 DB를 만들지 않음 |
| Shared Session와 Evidence provenance | 유지와 연결 보완 | 기존 증거 ID, 해시, 대상 버전과 이력을 화면에 연결 |
| Agent Registry, manifest와 Permission | 유지 | 지원 구성을 재사용하고 미검증 구성을 자동 신뢰하지 않음 |
| 기존 Web server와 Task Detail API | 기존 코드 확장 | 새 서버나 SPA 프레임워크 없이 현재 HTML, CSS와 JavaScript 확장 |
| 기존 오피스, 업무와 시스템 승인 화면 | 유지 | 별도 작업 공간 진입점 추가. 기존 화면과 인증 동작을 대체하지 않음 |
| Provider adapter와 RuntimeAssignment | 후속 연결 | 현행 계약을 재사용하되 고객 자격과 비용 경계 전에는 새 유료 대화 실행을 열지 않음 |
| cross-root fingerprint와 freshness | 유지와 후속 연결 | 기존 Task 완료와 새 대상의 현재 검증 상태를 혼동하지 않음 |
| 고객별 예산 예약과 정산, GitHub 연결 | 신규 경계 필요 | 기존 기능과 중복되지 않는 최소 연결만 계획. 아직 구현 완료 아님 |
| 원본 브랜드 | 필요한 이미지 바이트만 재사용 | 사업 자료를 public에 복사하지 않음. 원본 비율과 색 유지 |

자료 안에 남아 있는 신규 프로젝트 전제 문장은 최신 사용자 요청과 v5 감사 지침보다 우선하지 않는다. v4의 신규 앱 생성 지시는 철회됐다.
