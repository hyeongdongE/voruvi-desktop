# Coverage Matrix — 업무 지도 × 덮개

**이 파일은 `evaluation/coverage.py` 가 만든다. 손으로 고치지 마라.**

덮은 것과 덮지 않은 것을 같은 무게로 적는다. `EXTERNAL_VALIDATION_REQUIRED` 는 실패가 아니라 **이 기계에서 확인할 수 없다는 사실**이다. 이것을 `AGENT_SECONDARY` 로 적으면 지도에서는 덮인 것처럼 보이고, 그 순간 지도가 거짓말을 시작한다.

## 우선순위별 합계

| 우선순위 | AGENT_PRIMARY | AGENT_SECONDARY | AGENT_REVIEW | WORKFLOW | DETERMINISTIC_CONTROL | HUMAN | EXTERNAL_VALIDATION_REQUIRED | NOT_APPLICABLE | 계 |
|---|---|---|---|---|---|---|---|---|---|
| **P0** | 22 | 2 | 0 | 0 | 2 | 0 | 0 | 0 | 26 |
| **P1** | 24 | 19 | 5 | 4 | 0 | 1 | 7 | 0 | 60 |
| **P2** | 1 | 14 | 0 | 0 | 0 | 7 | 13 | 16 | 51 |
| **P3** | 0 | 0 | 0 | 1 | 0 | 6 | 0 | 2 | 9 |

## P0 · P1 의 공백과 반쪽 (23건)

여기 없는 P0·P1 만 **온전히 덮였다**고 말한다.

| 우선 | 종류 | 업무 | 덮개 | 왜 |
|---|---|---|---|---|
| P1 | 사람 확정 필요 | `product.prioritization` | AGENT_SECONDARY | 근거와 초안까지. 확정은 사람이 한다 |
| P1 | 공백 | `ux.usability` | EXTERNAL_VALIDATION_REQUIRED | 실사용자 없이 사용성을 잰 척하지 않는다 |
| P1 | 반쪽 | `ui.responsive` | AGENT_SECONDARY | 명세까지. 실제 렌더 확인은 브라우저가 필요하다 |
| P1 | 사람 확정 필요 | `arch.integration` | AGENT_SECONDARY | 계약까지. 실제 외부 호출은 자격증명·ToS 문제다 |
| P0 | 반쪽 | `backend.transaction` | AGENT_SECONDARY | 코드 모양까지. 실제 경합은 재현하지 않는다 |
| P1 | 공백 | `backend.concurrency` | EXTERNAL_VALIDATION_REQUIRED | 경쟁 조건을 우리 벤치마크로 재현할 수 없다 |
| P1 | 반쪽 | `frontend.a11y` | AGENT_REVIEW | 정적 a11y 만. 실제 보조기기 사용은 못 잰다 |
| P1 | 반쪽 | `frontend.perf` | AGENT_SECONDARY | node 에서 재는 것까지. 실브라우저 지표는 아니다 |
| P1 | 공백 | `frontend.browser` | EXTERNAL_VALIDATION_REQUIRED | 실브라우저가 없다 |
| P1 | 공백 | `db.db_transaction` | EXTERNAL_VALIDATION_REQUIRED | sqlite 로는 격리 수준을 재현할 수 없다 |
| P1 | 공백 | `test.e2e` | EXTERNAL_VALIDATION_REQUIRED | 구동 중인 제품과 브라우저가 필요하다 |
| P1 | 공백 | `test.browser` | EXTERNAL_VALIDATION_REQUIRED | 실브라우저가 없다 |
| P1 | 사람 확정 필요 | `security.threat_model` | AGENT_SECONDARY | 초안까지. 기계적 채점이 없다 |
| P0 | 반쪽 | `security.dependency` | AGENT_PRIMARY | 고정 규율과 lock 불일치까지. **CVE 매칭은 외부 DB 가 필요하다** |
| P1 | 공백 | `devops.container` | EXTERNAL_VALIDATION_REQUIRED | 이미지 빌드를 채점하는 벤치마크가 없다 |
| P1 | 반쪽 | `devops.cicd` | AGENT_SECONDARY | 설정 파일까지. 실제 CI 실행은 외부다 |
| P1 | 사람 확정 필요 | `devops.release` | AGENT_PRIMARY | 공개 여부 결정 자체는 사람이 한다 |
| P1 | 반쪽 | `perf.frontend_perf` | AGENT_SECONDARY | 실브라우저 지표는 못 잰다 |
| P0 | 사람 확정 필요 | `legal.dep_license` | DETERMINISTIC_CONTROL | 설치된 패키지 메타데이터를 직접 읽는다. **결론은 사람이 낸다** |
| P1 | 사람 확정 필요 | `legal.notice` | AGENT_SECONDARY | 초안까지. 법적 선언은 사람이 확정한다 |
| P1 | 반쪽 | `a11y.wcag` | AGENT_REVIEW | 정적으로 보이는 항목까지 |
| P1 | 반쪽 | `a11y.keyboard` | AGENT_REVIEW | 마크업까지. 실제 조작은 못 잰다 |
| P1 | 사람 확정 필요 | `release.readiness` | AGENT_PRIMARY | 공개 결정 자체는 사람이 한다 |

## 업무별


### product — 제품

| 우선 | 업무 | 덮개 | 누가 | 비고 |
|---|---|---|---|---|
| P3 | 시장 조사 (`product.market_research`) | HUMAN | — | 시장 접촉이 필요하다 |
| P3 | 경쟁 조사 (`product.competitor_research`) | WORKFLOW +HUMAN | supervisor.research | 공개 자료까지. 결론은 사람이 낸다 |
| P3 | 문제 발견 (`product.problem_discovery`) | HUMAN | — | 사용자 접촉이 필요하다 |
| P3 | 가설 검증 (`product.validation`) | HUMAN | — | 실사용자 없이는 검증이 아니다 |
| P1 | 제품 브리프 (`product.brief`) | AGENT_PRIMARY | product-planner |  |
| P0 | 요구사항 고정 (`product.requirement`) | AGENT_PRIMARY | product-planner | id 가 붙은 요구사항 집합으로 채점한다 |
| P1 | 우선순위 (`product.prioritization`) | AGENT_SECONDARY +HUMAN | product-planner | 근거와 초안까지. 확정은 사람이 한다 |
| P1 | MVP 범위 (`product.mvp_scope`) | AGENT_PRIMARY | product-planner |  |
| P0 | 수용 기준 (`product.acceptance`) | AGENT_PRIMARY | product-planner | 수용 기준 집합 일치로 채점한다 |
| P3 | 로드맵 (`product.roadmap`) | HUMAN | — | 사업 판단이 지배한다 |

### ux — UX

| 우선 | 업무 | 덮개 | 누가 | 비고 |
|---|---|---|---|---|
| P3 | 사용자 조사 (`ux.user_research`) | HUMAN | — | 실사용자 접촉이 필요하다 |
| P1 | 사용자 흐름 (`ux.journey`) | AGENT_PRIMARY | ux-designer |  |
| P1 | 정보 구조 (`ux.ia`) | AGENT_PRIMARY | ux-designer |  |
| P1 | 상호작용 (`ux.interaction`) | AGENT_PRIMARY | ux-designer |  |
| P0 | 빈·로딩·오류 상태 (`ux.states`) | AGENT_PRIMARY | ux-designer | 빈·로딩·오류 상태를 화면마다 빠짐없이 적었는지 집합 검사 |
| P0 | 경계 상황 (`ux.edge_cases`) | AGENT_PRIMARY | ux-designer |  |
| P1 | 사용성 점검 (`ux.usability`) | EXTERNAL_VALIDATION_REQUIRED | — | 실사용자 없이 사용성을 잰 척하지 않는다 |

### ui — UI

| 우선 | 업무 | 덮개 | 누가 | 비고 |
|---|---|---|---|---|
| P1 | 비주얼 시스템 (`ui.visual_system`) | AGENT_PRIMARY | ui-designer |  |
| P1 | 디자인 토큰 (`ui.tokens`) | AGENT_PRIMARY | ui-designer | 토큰을 쓰지 않고 값을 박으면 탈락한다 |
| P1 | 컴포넌트 명세 (`ui.component_spec`) | AGENT_PRIMARY | ui-designer |  |
| P1 | 반응형 (`ui.responsive`) | AGENT_SECONDARY +EXTERNAL_VALIDATION_REQUIRED | ui-designer | 명세까지. 실제 렌더 확인은 브라우저가 필요하다 |
| P2 | 모바일 UI (`ui.mobile_ui`) | NOT_APPLICABLE | — | 모바일 런타임이 없다 |
| P1 | 일관성 (`ui.consistency`) | AGENT_SECONDARY | ui-designer | 토큰 사용 여부까지. 시각적 일관성은 재지 않는다 |

### arch — 아키텍처

| 우선 | 업무 | 덮개 | 누가 | 비고 |
|---|---|---|---|---|
| P1 | 시스템 구조 (`arch.system`) | AGENT_PRIMARY | solution-architect |  |
| P1 | 도메인 모델 (`arch.domain_model`) | AGENT_PRIMARY | solution-architect | DDL 을 sqlite 에서 실제로 돌려 본다 |
| P0 | API 설계 (`arch.api_design`) | AGENT_PRIMARY | solution-architect |  |
| P2 | 분산 시스템 (`arch.distributed`) | EXTERNAL_VALIDATION_REQUIRED | — | 분산 환경을 재현할 수단이 없다 |
| P1 | 외부 연동 (`arch.integration`) | AGENT_SECONDARY +HUMAN | solution-architect | 계약까지. 실제 외부 호출은 자격증명·ToS 문제다 |
| P1 | 결정 기록(ADR) (`arch.adr`) | AGENT_PRIMARY | solution-architect | 고른 것이 자기 선택지 안에 있는지 검사한다 |
| P2 | 확장성 (`arch.scalability`) | EXTERNAL_VALIDATION_REQUIRED | — | 부하를 걸 환경이 없다 |

### backend — 백엔드

| 우선 | 업무 | 덮개 | 누가 | 비고 |
|---|---|---|---|---|
| P0 | API 구현 (`backend.api`) | AGENT_PRIMARY | backend-implementer |  |
| P0 | 인증 (`backend.authn`) | AGENT_PRIMARY +AGENT_REVIEW | backend-implementer | security-reviewer 의 security.auth 팩이 따로 본다 |
| P0 | 인가 (`backend.authz`) | AGENT_PRIMARY +AGENT_REVIEW | backend-implementer | 소유권 확인 누락은 security.auth 팩이 잡는다 |
| P0 | 저장 (`backend.persistence`) | AGENT_PRIMARY | backend-implementer |  |
| P0 | 트랜잭션 (`backend.transaction`) | AGENT_SECONDARY +EXTERNAL_VALIDATION_REQUIRED | backend-implementer | 코드 모양까지. 실제 경합은 재현하지 않는다 |
| P2 | 캐싱 (`backend.caching`) | AGENT_SECONDARY | backend-implementer |  |
| P1 | 동시성 (`backend.concurrency`) | EXTERNAL_VALIDATION_REQUIRED | — | 경쟁 조건을 우리 벤치마크로 재현할 수 없다 |
| P2 | 메시징 (`backend.messaging`) | EXTERNAL_VALIDATION_REQUIRED | — | 브로커가 없다 |
| P2 | 실시간 (`backend.websocket`) | EXTERNAL_VALIDATION_REQUIRED | — | 실시간 연결을 재현할 수단이 없다 |
| P2 | 배치 (`backend.batch`) | AGENT_SECONDARY | backend-implementer |  |

### frontend — 프론트엔드

| 우선 | 업무 | 덮개 | 누가 | 비고 |
|---|---|---|---|---|
| P0 | 컴포넌트 (`frontend.component`) | AGENT_PRIMARY | frontend-implementer | 네 상태가 서로 다르게 그려지는지 실행해 본다 |
| P0 | 상태 관리 (`frontend.state`) | AGENT_PRIMARY | frontend-implementer |  |
| P0 | 폼·검증 (`frontend.form`) | AGENT_PRIMARY | frontend-implementer |  |
| P1 | 접근성 (`frontend.a11y`) | AGENT_REVIEW +EXTERNAL_VALIDATION_REQUIRED | code-reviewer | 정적 a11y 만. 실제 보조기기 사용은 못 잰다 |
| P1 | 프론트 성능 (`frontend.perf`) | AGENT_SECONDARY +EXTERNAL_VALIDATION_REQUIRED | performance-engineer | node 에서 재는 것까지. 실브라우저 지표는 아니다 |
| P1 | 브라우저 동작 (`frontend.browser`) | EXTERNAL_VALIDATION_REQUIRED | — | 실브라우저가 없다 |

### mobile — 모바일

| 우선 | 업무 | 덮개 | 누가 | 비고 |
|---|---|---|---|---|
| P2 | iOS (`mobile.ios`) | NOT_APPLICABLE | — | iOS 런타임이 없다 |
| P2 | Android (`mobile.android`) | NOT_APPLICABLE | — | Android 런타임이 없다 |
| P2 | React Native (`mobile.rn`) | NOT_APPLICABLE | — | 모바일 런타임이 없다 |
| P2 | 앱 권한 (`mobile.permissions`) | NOT_APPLICABLE | — | 모바일 런타임이 없다 |
| P2 | 생명주기 (`mobile.lifecycle`) | NOT_APPLICABLE | — | 모바일 런타임이 없다 |
| P2 | 푸시 (`mobile.push`) | NOT_APPLICABLE | — | 푸시 서비스는 유료·외부다 |
| P2 | 스토어 준비 (`mobile.store`) | HUMAN | — | 스토어 계정과 제출은 사람 권한이다 |

### db — 데이터베이스

| 우선 | 업무 | 덮개 | 누가 | 비고 |
|---|---|---|---|---|
| P0 | 스키마 (`db.schema`) | AGENT_PRIMARY +AGENT_SECONDARY | database-implementer | 설계는 solution-architect 가 낸다 |
| P1 | 질의 (`db.sql`) | AGENT_SECONDARY | database-implementer |  |
| P1 | 인덱스 (`db.index`) | AGENT_SECONDARY | performance-engineer | 질의 수는 세지만 실행 계획까지 채점하지 않는다 |
| P0 | 마이그레이션 (`db.migration`) | AGENT_PRIMARY | database-implementer | 올리고 **내려 본다**. 돌아오지 않으면 탈락 |
| P0 | 무결성 (`db.integrity`) | AGENT_PRIMARY | database-implementer | 제약이 실제로 막는지 중복을 넣어 본다 |
| P1 | 격리 수준 (`db.db_transaction`) | EXTERNAL_VALIDATION_REQUIRED | — | sqlite 로는 격리 수준을 재현할 수 없다 |
| P1 | 질의 최적화 (`db.optimization`) | AGENT_PRIMARY | performance-engineer | 질의 횟수를 직접 센다 |

### test — 시험

| 우선 | 업무 | 덮개 | 누가 | 비고 |
|---|---|---|---|---|
| P0 | 단위 (`test.unit`) | AGENT_PRIMARY | test-engineer | 심은 변이를 전부 죽여야 통과한다 |
| P0 | 통합 (`test.integration`) | AGENT_SECONDARY | test-engineer |  |
| P1 | E2E (`test.e2e`) | EXTERNAL_VALIDATION_REQUIRED | — | 구동 중인 제품과 브라우저가 필요하다 |
| P2 | 계약 (`test.contract`) | AGENT_SECONDARY | test-engineer |  |
| P2 | 변이 (`test.mutation`) | AGENT_PRIMARY | test-adversary | 고른 자리를 실제로 갈아 끼워 확인한다 |
| P0 | 회귀 (`test.regression`) | DETERMINISTIC_CONTROL | supervisor.pipeline | Agent 가 아니라 Gate 가 돌리고 막는다 — 모델이 판정하지 않는다 |
| P1 | 브라우저 (`test.browser`) | EXTERNAL_VALIDATION_REQUIRED | — | 실브라우저가 없다 |
| P2 | 속성 기반 (`test.property`) | AGENT_SECONDARY | test-engineer |  |

### security — 보안

| 우선 | 업무 | 덮개 | 누가 | 비고 |
|---|---|---|---|---|
| P1 | 위협 모델 (`security.threat_model`) | AGENT_SECONDARY +HUMAN | security-reviewer | 초안까지. 기계적 채점이 없다 |
| P0 | 인증 검토 (`security.authn_review`) | AGENT_PRIMARY | security-reviewer | security.auth 팩으로 따로 검증한다 |
| P0 | 인가 검토 (`security.authz_review`) | AGENT_PRIMARY | security-reviewer | 소유권 확인 누락을 집합 일치로 채점한다 |
| P0 | 의존성 취약점 (`security.dependency`) | AGENT_PRIMARY +EXTERNAL_VALIDATION_REQUIRED | security-reviewer | 고정 규율과 lock 불일치까지. **CVE 매칭은 외부 DB 가 필요하다** |
| P0 | 비밀값 노출 (`security.secret`) | AGENT_PRIMARY +DETERMINISTIC_CONTROL | security-reviewer | 자리표시자와 진짜를 가른다. 자식 환경의 비밀 제거는 파이썬이 한다 |
| P0 | 주입 (`security.injection`) | AGENT_PRIMARY | security-reviewer | security.application 팩 |
| P1 | 웹 보안 (`security.web`) | AGENT_SECONDARY | security-reviewer | 정적으로 보이는 것까지 |
| P1 | 공급망 (`security.supply_chain`) | AGENT_PRIMARY | security-reviewer | dependency + license_provenance 두 팩 |
| P1 | 정적 분석 (`security.sast`) | AGENT_SECONDARY | security-reviewer | 전용 정적 분석기를 쓰지 않는다 |

### devops — DevOps

| 우선 | 업무 | 덮개 | 누가 | 비고 |
|---|---|---|---|---|
| P1 | 컨테이너 (`devops.container`) | EXTERNAL_VALIDATION_REQUIRED | — | 이미지 빌드를 채점하는 벤치마크가 없다 |
| P1 | CI/CD (`devops.cicd`) | AGENT_SECONDARY +EXTERNAL_VALIDATION_REQUIRED | release-engineer | 설정 파일까지. 실제 CI 실행은 외부다 |
| P1 | 환경 설정 (`devops.environment`) | AGENT_PRIMARY | release-engineer | 코드가 읽는 환경 키와 집합을 대조한다 |
| P2 | 배포 (`devops.deployment`) | HUMAN | — | 운영 배포는 human_only 권한이다 |
| P2 | 롤백 (`devops.rollback`) | HUMAN | — | 되돌리기는 사람이 결정한다 |
| P1 | 릴리스 (`devops.release`) | AGENT_PRIMARY +HUMAN | release-engineer | 공개 여부 결정 자체는 사람이 한다 |

### cloud — 클라우드

| 우선 | 업무 | 덮개 | 누가 | 비고 |
|---|---|---|---|---|
| P2 | 인프라 (`cloud.infra`) | EXTERNAL_VALIDATION_REQUIRED | — | 클라우드 계정이 없다 |
| P2 | IAM (`cloud.iam`) | HUMAN | — | 권한 부여는 사람 권한이다 |
| P2 | 네트워크 (`cloud.network`) | EXTERNAL_VALIDATION_REQUIRED | — | 검증할 환경이 없다 |
| P2 | 비용 (`cloud.cost`) | HUMAN | — | 유료 결정은 Founder 가 한다 |
| P2 | 가용성 (`cloud.reliability`) | EXTERNAL_VALIDATION_REQUIRED | — | 장애를 재현할 환경이 없다 |

### sre — SRE

| 우선 | 업무 | 덮개 | 누가 | 비고 |
|---|---|---|---|---|
| P1 | 관측 (`sre.observability`) | AGENT_SECONDARY | backend-implementer | 계측 코드까지. 수집 파이프라인은 외부다 |
| P1 | 로그 (`sre.log`) | AGENT_SECONDARY | backend-implementer |  |
| P2 | 지표 (`sre.metric`) | EXTERNAL_VALIDATION_REQUIRED | — | 수집기가 없다 |
| P2 | 추적 (`sre.trace`) | EXTERNAL_VALIDATION_REQUIRED | — | 수집기가 없다 |
| P2 | 알림 (`sre.alert`) | EXTERNAL_VALIDATION_REQUIRED | — | 알림 경로가 없다 |
| P2 | 장애 대응 (`sre.incident`) | HUMAN | — | 운영 변경은 사람 권한이다 |
| P3 | 용량 (`sre.capacity`) | HUMAN | — | 사업 판단이 지배한다 |

### perf — 성능

| 우선 | 업무 | 덮개 | 누가 | 비고 |
|---|---|---|---|---|
| P1 | 프로파일링 (`perf.profiling`) | AGENT_PRIMARY | performance-engineer |  |
| P1 | 서버 성능 (`perf.backend_perf`) | AGENT_PRIMARY | performance-engineer | before/after 를 우리가 다시 잰다 |
| P1 | DB 성능 (`perf.db_perf`) | AGENT_PRIMARY | performance-engineer |  |
| P1 | 프론트 성능 (`perf.frontend_perf`) | AGENT_SECONDARY +EXTERNAL_VALIDATION_REQUIRED | performance-engineer | 실브라우저 지표는 못 잰다 |
| P2 | 메모리 (`perf.memory`) | AGENT_SECONDARY | performance-engineer |  |
| P2 | CPU (`perf.cpu`) | AGENT_SECONDARY | performance-engineer |  |
| P2 | 부하 시험 (`perf.load`) | EXTERNAL_VALIDATION_REQUIRED | — | 부하 도구를 도입하지 않았다 (k6 는 AGPL — 관찰만) |

### quality — 품질

| 우선 | 업무 | 덮개 | 누가 | 비고 |
|---|---|---|---|---|
| P0 | 코드 리뷰 (`quality.code_review`) | AGENT_PRIMARY | code-reviewer | 심은 결함을 정확히 그것만 짚어야 한다 |
| P1 | 구조 리뷰 (`quality.arch_review`) | AGENT_SECONDARY | code-reviewer |  |
| P1 | 유지보수성 (`quality.maintainability`) | AGENT_SECONDARY | code-reviewer |  |
| P1 | 리팩터링 (`quality.refactoring`) | AGENT_SECONDARY +DETERMINISTIC_CONTROL | backend-implementer | 동작 보존은 회귀 시험이 판정한다 — 모델의 자기 신고가 아니다 |
| P2 | 기술 부채 (`quality.tech_debt`) | HUMAN | — | 무엇을 갚을지는 사업 판단이다 |

### docs — 문서

| 우선 | 업무 | 덮개 | 누가 | 비고 |
|---|---|---|---|---|
| P1 | README (`docs.readme`) | AGENT_PRIMARY | technical-writer | 문서의 명령을 실제로 실행해 본다 |
| P1 | API 문서 (`docs.api_docs`) | AGENT_PRIMARY | technical-writer |  |
| P1 | ADR 작성 (`docs.adr_write`) | AGENT_PRIMARY | solution-architect | 결정을 한 쪽이 쓴다 |
| P2 | 온보딩 (`docs.onboarding`) | AGENT_SECONDARY | technical-writer |  |
| P2 | 운영 문서 (`docs.operation`) | AGENT_SECONDARY | technical-writer |  |
| P1 | 변경 기록 (`docs.changelog`) | AGENT_SECONDARY | release-engineer |  |

### data — 데이터

| 우선 | 업무 | 덮개 | 누가 | 비고 |
|---|---|---|---|---|
| P2 | ETL (`data.etl`) | NOT_APPLICABLE | — | 이 제품의 범위 밖이다 |
| P2 | 파이프라인 (`data.pipeline`) | NOT_APPLICABLE | — | 이 제품의 범위 밖이다 |
| P2 | 분석 (`data.analytics`) | NOT_APPLICABLE | — | 이 제품의 범위 밖이다 |
| P2 | 분석 SQL (`data.sql_data`) | AGENT_SECONDARY | database-implementer |  |
| P2 | 데이터 검증 (`data.validation`) | AGENT_SECONDARY | backend-implementer |  |
| P3 | 웨어하우스 (`data.warehouse`) | NOT_APPLICABLE | — | 이 제품의 범위 밖이다 |

### ai — AI/ML

| 우선 | 업무 | 덮개 | 누가 | 비고 |
|---|---|---|---|---|
| P2 | 데이터셋 (`ai.dataset`) | NOT_APPLICABLE | — | 덮지 않는다고 밝힌다 |
| P2 | RAG (`ai.rag`) | NOT_APPLICABLE | — | 덮지 않는다고 밝힌다 |
| P2 | 모델 연동 (`ai.model_integration`) | AGENT_SECONDARY +HUMAN | backend-implementer | 유료 API 키는 사람 권한이다 |
| P2 | 모델 평가 (`ai.evaluation`) | NOT_APPLICABLE | — | 덮지 않는다고 밝힌다 |
| P2 | 추론 (`ai.inference`) | NOT_APPLICABLE | — | 덮지 않는다고 밝힌다 |
| P2 | 프롬프트 (`ai.prompt`) | NOT_APPLICABLE | — | 덮지 않는다고 밝힌다 |
| P2 | 에이전트 (`ai.agent`) | NOT_APPLICABLE | — | 덮지 않는다고 밝힌다 |
| P3 | AI 관측 (`ai.observability_ai`) | NOT_APPLICABLE | — | 덮지 않는다고 밝힌다 |

### legal — 법무 지원

| 우선 | 업무 | 덮개 | 누가 | 비고 |
|---|---|---|---|---|
| P0 | 의존성 라이선스 (`legal.dep_license`) | DETERMINISTIC_CONTROL +HUMAN+AGENT_REVIEW | supervisor.authority | 설치된 패키지 메타데이터를 직접 읽는다. **결론은 사람이 낸다** |
| P1 | 저작자 표시 (`legal.attribution`) | AGENT_REVIEW | security-reviewer | license_provenance 팩 |
| P1 | NOTICE 파일 (`legal.notice`) | AGENT_SECONDARY +HUMAN | technical-writer | 초안까지. 법적 선언은 사람이 확정한다 |
| P1 | 개인정보 점검표 (`legal.privacy`) | HUMAN | — | 법적 판단이다 |
| P1 | 출처 추적 (`legal.provenance`) | WORKFLOW | supervisor.research | Source Ledger 와 한 곳에서 만든다 |

### i18n — 지역화

| 우선 | 업무 | 덮개 | 누가 | 비고 |
|---|---|---|---|---|
| P2 | i18n 구조 (`i18n.i18n_setup`) | AGENT_SECONDARY | frontend-implementer |  |
| P2 | 로케일 (`i18n.locale`) | AGENT_SECONDARY | frontend-implementer |  |
| P2 | 번역 일관성 (`i18n.translation`) | EXTERNAL_VALIDATION_REQUIRED | — | 번역 품질을 우리가 판정하지 않는다 |

### a11y — 접근성

| 우선 | 업무 | 덮개 | 누가 | 비고 |
|---|---|---|---|---|
| P1 | WCAG 점검 (`a11y.wcag`) | AGENT_REVIEW +EXTERNAL_VALIDATION_REQUIRED | code-reviewer | 정적으로 보이는 항목까지 |
| P1 | 키보드 조작 (`a11y.keyboard`) | AGENT_REVIEW +EXTERNAL_VALIDATION_REQUIRED | code-reviewer | 마크업까지. 실제 조작은 못 잰다 |
| P1 | 시맨틱 마크업 (`a11y.semantic`) | AGENT_REVIEW | code-reviewer |  |
| P2 | 스크린 리더 (`a11y.screen_reader`) | EXTERNAL_VALIDATION_REQUIRED | — | 보조기기가 없다 |

### research — 조사

| 우선 | 업무 | 덮개 | 누가 | 비고 |
|---|---|---|---|---|
| P1 | 기술 조사 (`research.technical`) | WORKFLOW | supervisor.research | **Agent 를 두지 않았다** — 기계적 판정 기준이 없어서다. 절차는 남는다 |
| P1 | 출처 검증 (`research.source_verify`) | WORKFLOW | supervisor.research | 출처 급으로 충돌을 가리고 미해결을 남긴다 |
| P1 | 공식 문서 확인 (`research.official_docs`) | WORKFLOW | supervisor.research | 공식 문서가 1급이다 |

### release — 릴리스

| 우선 | 업무 | 덮개 | 누가 | 비고 |
|---|---|---|---|---|
| P1 | 패키징 (`release.package`) | AGENT_PRIMARY | release-engineer |  |
| P1 | 버전 (`release.version`) | AGENT_PRIMARY | release-engineer | semver 모양을 검사한다 |
| P1 | 릴리스 준비도 (`release.readiness`) | AGENT_PRIMARY +HUMAN | release-engineer | 공개 결정 자체는 사람이 한다 |
| P2 | 릴리스 노트 (`release.release_note`) | AGENT_SECONDARY | release-engineer |  |
