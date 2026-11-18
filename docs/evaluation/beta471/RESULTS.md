# beta.47.1 최종 결과


## beta.47.1 — 2026-11-05 검증 릴리스

최종 판정 PARTIAL. 실제 AI 호출 승인 예산은 0회로 유지했습니다. 로컬 구현/합성 E2E는 검증했으나 실제 Provider E2E는 NOT_RUN, 실제 AI 품질은 NOT_MEASURED, 경제성은 UNKNOWN입니다. 새로운 Capability와 결제, 외부 전송, 주 설치본 교체는 없습니다.

기준선을 별도로 재실행해 Desktop826/Python251 통과를 확인했습니다. 최종 Desktop829PASS(기존826+신규3), 관련 Python268PASS(기존251+신규17), FAIL/SKIP0입니다. 반복/표적 시험은 이 수에 합산하지 않습니다. 실제 SQLite 프로세스 강제 종료 6시험, 잘못된 제안12종의 안전 차단, 허위 성공 선언의 등록 차단을 포함합니다.

기존6불일치 중 clear-4의 '행은' 불필요한 보류를 수정하고 낯선 표현5건의 native 범위 확인은 유지했습니다. 원본50건과 이전 결과의 바이트/정답은 보존했습니다. 원본 기준 재실행은 Rule31/50, 정답을 참고한 Mock 경계 검사45/50이며 서로 다른 지표입니다. 별도 사전 동결 정책 기준의 Rule 요청 계약35/50, 상태36/50, 열24/30, 질문17/30, Capability16/30, 미지원 거부20/20입니다. 고객 성능이나 실제 AI 정확도로 일반화하지 않습니다.

실제 AI 꺼짐은 접힌 패널 제목에서 즉시 확인할 수 있습니다. 시험용 Mock은 제안/비용 예시/등록 후 이력/재시작 뒤 이력까지 합성임을 표시합니다. production native grant와 Provider client/ledger는 변경하지 않았습니다. SDK maxBudgetUsd는 공급사 청구액의 절대 상한 보장이 아니며 실제 청구는 UNKNOWN입니다.

최종 별도 Windows 패키지에서 등록/새 입력 재실행/규칙 변경/복원/휴지통/SQLite 재시작/원본 SHA 보존과 합성 proposal+장부 E2E를 실행했습니다. 이전 beta47 합성 프로필 복사본의 도구2/실행7/Provider영수증1 및 결과 해시를 보존했습니다. matrix29상태×18조건=522캡처, 별도 복원/실제 AI 꺼짐 화면2개를 기록했습니다. 수동 시각 검토 범위는 VISUAL_QA.json에 한정합니다. OS DPI, 실제 NSIS 설치·업그레이드는 NOT_RUN입니다. 설치 후보는 미서명입니다.

원본 설치·프로필·세션·Brain과 Git HEAD/Index, 비관련 소스는 보존했습니다. 근거는 C:/Dev/.artifacts/voruvi-beta471-20261105 의 REPORT.txt, BENCHMARK.json, SIX_CASES.json, INTEGRATION.json, PACKAGE_PARITY.json, VISUAL_QA.json입니다. 주 저장소의 과거 engine cache는 덮어쓰지 않았으므로 소스 개발 실행/재빌드는 현재56모듈을 새 경로에 staging해야 합니다. 직접 확인은 별도 패키지 launcher를 사용합니다.

beta48은 새 기능 확대보다 승인된 소규모 실제 Provider 평가를 우선합니다. Provider/모델, 공식 인증 방식, 호출 수, 전체·요청별 USD 한도, 만료 및 전송 범위를 명시적으로 승인한 뒤 고정 정답과 동일 scorer로 측정합니다. 현재 Rule-only/AI-only/하이브리드의 우열과 결제 가치는 미입증입니다. Windows bootstrap의 fcntl 및 harness status의 WinError2는 별도 미해결 환경 제한으로 남기며 게이트를 통과시킨 것으로 표시하지 않습니다.
