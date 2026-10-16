# AI Supervisor 작업 공간 화면 검수

## 현재 API blocker의 원인·조치 표시

기존 화면에 접이식 `Why Review cannot run`만 추가했다. 기존 scoped Task detail이 반환한 CURRENT blocker만 표시하고, 비용 계약과 실제 독립 실행 근거를 분리해 설명한다. 테스트 예산을 재승인해도 해결되지 않는다고 명시한다. 알려지지 않은 사유는 서버 원문을 textContent로 표시하며 별도 승인 경로를 추측하지 않는다. STALE/미승인/누락 projection에서는 이전 사유를 현재 조건으로 보여주지 않는다.

Chromium의 실제 TEST API/Dispatcher/격리 테스트 뒤 reload 및 새 버전 재검증을 시험하고 1440/390px 캡처를 직접 읽었다. 새 경로는 `_workspace/mvp-provider-decision/test-pass-review-blocked-{1440,390}.png`다. 기존 Evidence 캡처를 덮지 않았다. 접었을 때 기본 정보량을 유지하고 펼친 상태의 긴 조치 문구, 줄바꿈, 상세 서버 사유, 영어/한국어 전환을 검사했다. 기존 브랜드/로고/상태 의미를 바꾸지 않았고 새 Review 실행 버튼이나 모의 대화는 없다. scoped axe 위반 및 가로 넘침 0이다.

## Review / 최종 완료 구분 보완

기존 레이아웃, 로고, 브랜드를 유지하며 서버가 매번 평가한 Test / Independent Review / Final completion을 별도 행으로 표시한다. Test PASS에서도 Review BLOCKED와 Not complete가 보이며 기록된 수동 PASS를 승격하지 않는다. UNKNOWN 정산은 0으로 표시하지 않는다. AI usage charge $0과 Hosting / compute 미측정, Total cost unknown을 분리했다.

실제 Chromium 1440 및 390px에서 authenticated 기준 승인 → 실제 격리 테스트 → reload → 새 버전/승인/재검증을 시험했다. 새 캡처는 `_workspace/mvp-review-readiness/test-pass-review-blocked-1440.png`와 `test-pass-review-blocked-390.png`다. 두 이미지를 직접 열어 상태 위계, 비용 줄바꿈, 모바일 패널과 버튼을 확인했다. 새 로고/모의 채팅/전체 재설계는 없다. scoped axe 위반 0, 가로 넘침 없음이다. 초기 언어 전환 시험이 닫힌 모바일 navigation을 선택해 timeout했으며 실제 사용 흐름대로 menu를 열어 전환하도록 고친 뒤 전체 Node/Chromium 114개가 통과했다. 영어/한국어 상태 문구를 전환하되 원문/기준/Evidence는 바꾸지 않는다.

## 실제 격리 테스트 결과 연결

기존 고객 Workspace에서 authenticated request/approval → Dispatcher → 실제 namespace/cgroup test → Test/Evidence → Gate의 Review 누락 차단을 Chromium으로 검증했다. 새로고침 뒤 TEST PASS와 NOT_VERIFIED가 함께 유지되며 새 버전 저장/승인/재검증도 실제 동작한다. 테스트 성공을 AI 답변 또는 전체 VERIFIED로 표시하지 않는다.

캡처: `_workspace/mvp-isolated-verification/test-pass-review-blocked-1440.png`, `test-pass-review-blocked-390.png`. 임시 TEST Project이며 LIVE 고객 결과가 아니다. 직접 이미지를 읽어 긴 승인 panel 아래에 결과가 묻히는 것을 확인하고, 실행 요약을 위로 옮기고 승인된 budget 입력을 접었다. desktop/mobile 정렬, 줄바꿈, 탭, 버튼, reload, scope 및 axe를 재검증했다. 원본 로고와 딥 그린/아이보리 토큰은 유지한다. 일반 제품 전체의 디자인/접근성 인증을 선언하지 않는다.

## 최신 재설계 검수

기존 배치 유지 요구는 취소되었다. 새 제품 화면 구조 및 이번 실제 검수는 `GUI_DESIGN.md`와 `STATUS.md`의 최신 절에 기록한다. 아래 내용은 최초 읽기 전용 화면의 이력이며 최신 디자인 완료 판정이 아니다. 새 대표 화면은 5개 viewport, 실제 접수 API 연결, reload, 영어/한국어 라벨과 scoped axe로 검증했다. 모바일 select-name 위반과 Office 의존 접수 context 오류를 발견하고 수정했다.

## 범위와 방향

2026-10-15 V5-A01과 V5-A02의 내부 읽기 전용 화면을 검수했다. 기존 오피스와 시스템 화면은 유지하고 새 검증 작업 공간을 추가했다. 딥 그린 `#0F2D23`, 웜 아이보리 `#F7F5EF`, 흰 기록 면과 분명한 UNKNOWN 안내를 사용한다. 원본 512x512 앱 아이콘은 변경 없는 PNG 바이트를 data URL로 표시한다. 보호된 서버의 static 허용 목록을 바꾸지 않기 위한 한정된 선택이며 원본 자료나 사업계획서는 public에 복사하지 않았다.

대화형 중앙 영역은 원본 요청과 서버의 기록을 보여주고, 오른쪽은 기준과 근거를 보여준다. 별도 AI 대화처럼 가장하지 않는다. 작은 화면은 두 패널 전환을 사용하며 현재 Task 상태와 UNKNOWN은 패널 밖에도 표시한다.

## 실제 실행과 결과

| 범위 | 수행과 관측 | 판정 |
|---|---|---|
| 기존 화면 기준선 | 기존 Web 앱을 실제 Chromium에서 열고 Task 373 API의 HTTP 200과 BLOCKED 확인. 최초 캡처는 Office 로딩 상태 | 실제 조회 확인. 기존 디자인 완료 판정 아님 |
| 새 작업 공간의 실제 기록 | 같은 앱과 API의 `/#workspace/task/373`, 기존 canonical DB, 명령 비활성 서버 사용 | 조회 전후 DB 바이트 동일, Task는 BLOCKED 유지 |
| 원본 로고 | inline PNG를 원본과 바이트 대조, 실제 이미지 512x512 로드 확인, 비율 유지 | PASS |
| 반응형 | 1440x1000, 1024x768, 768x1024, 390x844, 320x640. 실제 Task 및 TEST 데이터에서 검사 | 문서 전역 가로 넘침 없음 |
| 긴 요청과 입력 안전 | TEST 데이터에 긴 한국어 요청과 HTML onerror 문자열을 넣고 실제 서버에서 조회 | 코드 실행 없음, textContent 표시, 긴 요청 키보드 스크롤 가능 |
| 기록 탐색 | 로컬 Evidence ID 검색, 결과 없음, 새로고침, URL 복원, 다른 Task 전환과 실패 복구 | PASS. 검색은 네트워크와 모델 호출 없음 |
| 잘못된 성공 방지 | 완료 Task와 과거 test pass를 표시 | 기록은 보존하고 현재 검증은 UNKNOWN 유지 |
| 접근성 | 실제 canonical 화면의 `#assurance-workspace`에 axe WCAG A/AA 관련 검사 | violations 0, incomplete 0. 패널 범위만 해당 |

실제 캡처 `_workspace/audit-first-v5-workspace/canonical-task373-1440.png`와 `canonical-task373-390.png`를 직접 열어 브랜드, 원본 요청과 상태, 패널 구조 및 모바일 줄바꿈을 확인했다. 작은 화면에서는 아래 근거로 세로 스크롤이 필요하지만 전역 가로 스크롤은 없다. 캡처 5개, UI 파일 해시와 데이터 모드, 시각은 `canonical-inspection.json`에 기록했다. 기존 업무 원문이 있으므로 공개 자료에 포함하지 않는다.

## 발견과 수정

- 실제 긴 원본을 읽는 패널에서 axe의 `scrollable-region-focusable` 위반을 발견했다. 해당 region과 검색 결과에 키보드 초점과 가시적인 focus 스타일을 추가했다. 긴 요청을 End 키로 읽는 회귀를 추가하여 재검사했다.
- 최초 axe 도구 실행은 implicit browser context를 지원하지 않아 실패했다. 명시적 `browser.newContext`를 사용하는 검사 도구로 수정했다. 이 도구 실패를 앱 검증 PASS로 계산하지 않았다.
- 실제 페이지 읽기와 TEST fixture의 결과를 구분했다. TEST 데이터는 시험 전용 임시 canonical store에서만 생성하며 운영 DB에 주입하지 않는다.

## 아직 검증하지 않은 제품 범위

영속 AI 대화와 한국어 채팅 IME, 스트리밍, 비용 승인, 실행 취소, GitHub 연결, criterion별 현재 freshness, 실제 고객 이해 시험은 이 단계의 완료 범위가 아니다. 전체 UIX 20개 또는 GUI 수용 경로 전체를 통과했다고 주장하지 않는다. 상단 기존 오피스의 연결 표시는 새 작업 공간과 별개의 monitor 상태로 유지되며 읽기 실패를 성공으로 바꾸지 않는다.

## 재현

기존 API의 명령 비활성 개발 서버를 root `/srv/ai-company/repo`, session `cs_1ee926f7be5b444f88a0bc8ab9e35f35`, loopback port 8876에서 실행한 뒤 다음을 수행했다.

```bash
NODE_PATH=/srv/ai-company/repo/tests/browser/node_modules node tests/browser/assurance_live_capture.cjs
NODE_PATH=/srv/ai-company/repo/tests/browser/node_modules node --test tests/browser/assurance_workspace.test.cjs
```

두 번째 명령은 실제 앱 코드와 API를 사용하되 임시 TEST 저장소를 자체 생성하고 정리한다. 첫 명령은 기존 canonical store를 읽기만 한다. 어떤 명령도 채택, Gate 전이 또는 Provider 실행을 수행하지 않는다.
