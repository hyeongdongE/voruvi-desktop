# AI Supervisor 제품 GUI

## 정보 구조

Workspace가 제품 입구다. Project/Task 이력에서 정확한 작업을 선택하고 요청, 실제 활동과 결과를 읽는다. 같은 화면의 inspector가 기준, 검사 기록, Findings와 Evidence 및 이력을 보여준다. Office는 내부 실행 투영, Tasks는 운영 목록, System은 기존 인증과 권한 처리다. 프로젝트나 대화가 실제로 저장되지 않았는데 사이드바에 가상 항목을 만들지 않는다.

중앙 composer는 자연어 원문과 제안 기준을 기존 정식 접수 명령으로 전송한다. 요청 접수, 기준 승인, 실행 권한, 검증 결과는 별개다. 현재 지원되지 않는 후속 대화 및 기준 승인 동작을 임의로 만들지 않는다. 새 요청은 새 Task이며 기존 대화의 자식이라고 주장하지 않는다.

## 디자인 기준

- 원본 PNG 로고는 변경 없이 유지한다. 새로운 이미지나 외부 폰트 의존성을 추가하지 않는다.
- canvas `#fcfbf8`, navigation `#142e25`, brand `#173f32`, request surface `#e7eddf`, line `#e2e4dc`, muted text `#536359`.
- 시스템 sans-serif 기반. 제목 28px, 모바일 29px, 본문 14px, 상세 및 metadata 11~12px. 넓은 행간과 작은 범위의 굵기 차이로 우선순위를 준다.
- sidebar 224px, 중앙/inspector 비율 1.5:1. 1000px 이하에서는 context/evidence 전환, 600px 이하에서는 작업 selector와 언어/권한 접근을 상단에 배치한다.
- 클릭 대상 44px를 기본으로 하고 키보드 focus 표시를 유지한다. 긴 원본과 hash는 줄바꿈하고 스크롤 영역에 접근 가능한 이름과 focus를 준다.

## 상태와 진실성

초기 상태는 자연어 요청, 로딩은 canonical 기록 읽는 중, 실패는 이전 결과를 지우고 오류와 재조회 경로, 빈 기록은 미실행과 미기록임을 명시한다. 완료 Task 및 기록된 PASS를 현재 VERIFIED로 바꾸지 않는다. 현재 freshness API가 없으므로 UNKNOWN을 유지한다. 미인증 제출은 disabled이며 인증 화면으로 이동할 수 있다.

한국어 사전은 presentation label에만 적용한다. 사용자 원문, 기준, 상태 값, Evidence ID 및 해시는 수정하지 않는다. 나머지 운영 화면과 모든 동적 메시지의 완전한 국제화는 별도 미완료 항목이다.

## 실제 검수

### 기능적 고객 작업 공간

선택형 `--customer-workspace`는 별도 앱이 아니라 같은 Web server의 인증된 API 모드다. 전체 운영 조회 및 명령 표면은 이 모드에서 차단한다. Project/Task 선택, 버전 저장, 기준 및 예산 승인은 기존 canonical DB와 인증을 사용한다. 후속 요청과 기준 변경은 새 Task 버전이고, 과거 요청을 서버 기록에서 표시한다. 상세 원시 Evidence는 기본 화면에서 접어 두며 모바일의 Project 및 이력은 Projects and history 버튼으로 연다.

`tests/browser/verification_product.test.cjs`에서 실제 HTTP 인증과 command, reload와 STALE, 모바일 탐색 및 scoped axe를 확인했다. 최종 캡처는 `_workspace/mvp-verification-workspace/approved-1440.png`와 `approved-390.png`다. 두 이미지를 직접 확인했다. 캡처에는 임시 TEST Project와 미검증 상태가 표시된다. Run verification은 실제 비용/검증 profile 연결 전에는 비활성이다. GUI 승인 성공은 검증 성공이 아니다.

`tests/browser/assurance_workspace.test.cjs`는 실제 서버/API와 임시 TEST DB로 5개 viewport, 실패 및 응답 역전, XSS, URL reload, 모바일 탐색, 언어 전환과 scoped axe를 검사한다. `supervisor_intake.test.cjs`는 실제 인증 교환 및 CSRF 명령으로 정식 Task를 생성한 뒤 reload와 DB 원문을 대조한다. 이 테스트는 모델 실행이나 유료 검증의 증거가 아니다.

직접 확인한 이미지: `_workspace/audit-first-v5-workspace/product-task-1440.png`, `product-task-390.png`, `product-new-390.png`. screenshot의 TEST 요청은 실제 고객 요청이 아니다. 전체 상용화 디자인 완료 판정이나 사용자 연구 결과로 해석하지 않는다.
