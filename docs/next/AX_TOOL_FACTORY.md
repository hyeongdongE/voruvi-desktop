# Voruvi AX Tool Factory 감사와 첫 수직 기능

기준일 2026-11-04. 실제 제품은 C:/Dev/AI-Supervisor/desktop의 Electron44.8.0, Node CommonJS, 일반 DOM Renderer와 Python stdio/SQLite 구조입니다. 이름이 AI-Supervisor인 현재 저장소가 실제 Voruvi 데스크톱입니다. Voruvi-Website는 별도 소개 사이트이며 수정하지 않습니다. personal_tools와 personal-main은 이전의 독립 자료 관리 실험으로, 새 앱이나 새 AI 엔진을 만들 근거로 삼지 않습니다.

## 현재 감사
코드 및 기존 테스트 위치를 확인한 상태입니다. 실행한 시험 수는 최종 결과 영수증에 별도로 기록하며 과거 수치를 현재 PASS로 승격하지 않습니다.

| 기능 | 상태 | 근거와 한계 |
|---|---|---|
| Agent Registry | IMPLEMENTED | registry/catalog, supervisor/local_composition, local-composition; capability 기반 선택과 범위 검사 |
| Orchestration | IMPLEMENTED | local-runtime/local-composition, 순차·병렬·인계와 세션 결속. 실제 모델 신규 시험은 금지 |
| Verification | IMPLEMENTED | local-verification/worker와 supervisor/local_verification, 결정적 검사·현재 증거 판정 |
| Rework | IMPLEMENTED | 기존 제한된 재작업과 실행 예산. 이번 CSV 경로는 오류를 임의 수정하지 않음 |
| Execution State | IMPLEMENTED | lifecycle, operation-journal, 중단 복원 및 오래된 결과 차단. 새 경로도 결과를 자동 재실행하지 않음 |
| Second Brain | IMPLEMENTED | knowledge/gateway, desktop_brain/wiki, scoped include/검증 승격. 생산성·구매 효과 미입증 |
| Human Approval | IMPLEMENTED | local-approval/permissions, native trusted sender, 기존 권한 유지 |
| Evidence | IMPLEMENTED | verification/outcomes/report. 모델 완료 메시지는 판정 근거가 아님 |
| Sessions | IMPLEMENTED | local-conversations와 영속 local.state, 대화/실행 분리 |
| AI Integration | PARTIAL | 공식 Codex/Claude CLI 개인 연동은 존재. 관리형 API와 이번 문제 해석 모델은 미구현 |
| Desktop Runtime | IMPLEMENTED | 실제 Electron과 고정 Python, native picker, bounded file worker. OS 전체 sandbox 보장 아님 |
| Storage | IMPLEMENTED | 기존 SQLite/Gateway와 CAS local.state. 새 비파괴 별도 도구 DB를 같은 엔진 안에서 lazy-open |
| Security | PARTIAL | 권한·sender·allowlist·파일 경계 존재. 임의 생성 코드를 안전하게 실행하는 범용 sandbox는 미검증, Level3 비활성 |
| UI/UX | PARTIAL | 친숙한 팀·대화·접기 UI 존재. Problem-to-Tool과 승인 등록/재실행 연결은 신규 범위 |
| Testing | PARTIAL | Desktop 전체/관련 Python/실제 Electron 자산 존재. Windows company bootstrap은 fcntl, harness status는 WinError2로 실패 |

기준선: HEAD04a5c43, gui/windows-start, 버전0.4.1-beta.41. 다수 미커밋 작업을 전체 해시로 보존합니다. canonical harness 환경 문제는 우회하거나 성공 처리하지 않습니다. 실제 Provider 예산12/12 소진, 신규 평가0, 결제0, 공개 배포0 원칙입니다.

## 첫 구현 범위와 재사용
Use Case A의 CSV 합치기+정확한 기준의 중복 제거를 기존 Voruvi의 내 도구함에 통합합니다. 독립 제품/별도 main/Provider 엔진을 만들지 않습니다. 기존 desktop_engine dispatch, EngineClient/RuntimeHost, native read/ancestor 검사, 원자적 결과 저장과 렌더러 shell/action 경계를 재사용합니다. CSV 파싱은 personal_tools/importing.py의 기존 보수적 파서를 사용하며 실제 셀 문자열은 original에서 가져옵니다.

기존 도구처럼 등록된 프롬프트만 저장하는 것으로 끝내지 않습니다. 도구 정의(입출력/처리/권한/검사), 변경 버전과 실행 결과를 도구 전용 SQLite에 보관합니다. 기존 세션/지식 DB를 마이그레이션하지 않습니다. 원본 경로·원문·합성 외 고객 자료는 지식에 자동 저장하지 않습니다. 행 데이터는 사용자가 승인한 결과 파일에 해당하며 보관 범위를 화면에서 알리고 휴지통 복구와 별도 승인한 영구 삭제를 제공합니다.

## 실행 계약
기본 Level2: CSV 읽기 → 헤더/형식 검사와 명시적 열 매핑 → 병합 → 지정 키의 중복 검사 → 별도 검증기의 행/값/건수/정확한 합계 비교 → 미리보기 → 사용자의 승인 → 도구와 결과 원자적 보관 → native 새 파일 저장. 단일 CSV 중복 제거는 Level1입니다. 사용자 요청 분석은 제한된 결정 규칙이며 실제 AI 자연어 이해라고 표시하지 않습니다. 지원 밖/상충/모호한 요청은 BLOCKED로 설명합니다.

중복 키가 같지만 다른 열 값이 다른 경우 임의로 첫 행을 택하지 않고 차단합니다. 합계는 원본 문자열에서 Decimal로 계산하고 입력=출력+제거를 검사합니다. 수식 주입 위험 셀은 조용히 바꾸지 않고 지원 불가로 거절합니다. 원본을 수정하거나 덮어쓰지 않습니다. 헤더와 자료형이 바뀌면 명시적으로 매핑하거나 규칙 새 버전을 검증/승인해야 합니다.

저장된 처리 규칙은 새 입력을 매번 native picker로 선택해 재사용합니다. 선택은 이번 미리보기/실행의 읽기 권한이며 지속 폴더 권한이 아닙니다. 네트워크/명령/비밀정보/임의 HTML/생성 코드는 허용하지 않습니다. 저장은 새 경로만 허용합니다. 중단한 미리보기는 재시작 후 폐기하고 기존 정상 도구/결과는 유지합니다. 구성 복원도 사용자 승인하에 새 버전으로 기록하며 이전 실행을 소급 변경하지 않습니다.

## 제한과 후속 게이트
첫 범위 CSV만, 최대8개/파일512KiB/합계1.5MiB, 합계5000행/40열입니다. XLSX/사진 일괄 이름 변경/거래 자동 분류/임의 코드 생성/관리형 API/실제 과금은 미구현으로 남깁니다. 기존 Playground나 T021의 차단 게이트를 승격하지 않습니다.

Second Brain은 기존 Gateway를 통한 선택적 규칙 캡처 경계만 조사하고 현재 자동 포함하지 않습니다. 도구의 실행 기록과 장기 지식은 분리합니다. 실행 일반 비용/생성/검증/수정/AI 처리 항목을 기록하되 실제 청구액은 UNKNOWN, 결정적 경로 Provider0입니다.

## 실행 순서와 완료 기준
1. 보존 해시/기준선과 실패 기록. 관련 기존 테스트 먼저 실행.
2. CSV 계약·독립 검사·버전/CAS/실행 모델을 RED→GREEN으로 구현.
3. 기존 main/IPC/Renderer에 내 도구함 통합. native 파일 선택과 보존 저장 재사용.
4. 합성 파일의 첫 문제→미리보기→등록→새 파일 재실행→규칙 변경/복원→앱 재시작을 실제 패키지에서 확인.
5. 보안/복구 독립 검토, 전체 Desktop/관련 Python 회귀, 별도 평가 프로필 패키지 검증.
6. 검증한 변경만 제품에 통합하고 HEAD/Index/나머지 소스 보존과 미실행 영역을 기록.

제품 가치/외부 사용자 이해/실제 모델 자연어 생성/결제는 이번 로컬 기술 검증에서 완료로 선언하지 않습니다. 실제 명령·수치·스크린샷·수정 파일·남은 게이트는 작업 폴더 최종 보고서에 연결합니다.

## 최종 로컬 검증과 인수
최종 후보는 기존 Voruvi main/AppID를 쓰는0.4.1-beta.45입니다. 별도 제품이나 별도 AI 엔진이 아닙니다. 작업 폴더 C:/Dev/.artifacts/voruvi-ax-tools-20261104의 REPORT.txt/STATUS.json/INTEGRATION.json을 현재 근거로 사용합니다.

기준선 관련 Desktop71PASS/0FAIL/0SKIP, 최종 전체 Desktop807PASS/0FAIL/0SKIP, 관련 Python198PASS/0FAIL/0SKIP. Python 전체 POSIX 저장소 시험이라는 뜻은 아닙니다. 기존 company bootstrap/harness status 환경 오류는 그대로 기록했습니다. 새 도구 전용32Python/5Node 회귀와 실제 같은 앱의 native 파일 처리/SQLite/저장/재실행/복원을 확인했습니다.

최종 실제 패키지에서3해상도×2색상×3Electron확대=18조건,15화면270개 native 캡처를 검사했습니다. 색상은 실제 prefers-color-scheme을 전환해 검사하고 CSS전환 완료 후 전체 viewport를 캡처합니다. OS DPI 변경은 NOT_RUN입니다. 소스/패키지98app파일,53backend와34고정Python파일의 바이트 일치를 확인했습니다. 최종 시각 검토 범위는 VISUAL_QA.json에 기록합니다.

실제 흐름: 문제 입력→제한된 의도 규칙 분석→네이티브 CSV선택→열/자료형 검사→병합/중복 정리→독립 행/값/Decimal합계 검사→미리보기→승인 등록→새 입력 재실행→규칙 변경/복원→휴지통/복구→재시작입니다. 승인 응답 유실을 가정한 동일 요청도 재시작 후 기존 영수증을 돌려주고 중복 실행하지 않습니다. 등록 전 미리보기는 취소/확정/만료 때 캐시에서 지웁니다.

독립 검토에서 삭제 복구와 멱등성, 승인 영수증 복원, 기존 언어 인식기 의존, legacy schema/digest 호환, 가시성epoch/CAS와 복구 한도 함정을 수정했습니다. 정확히 일치하는 실험용v1도구DB만 트랜잭션 안에서 additive v2변환하며 실패 시 원래 상태로 돌아갑니다. 세션/지식DB는 마이그레이션하지 않습니다. 휴지통 이동/복구는 규칙 버전을 늘리지 않고 별도epoch를 사용합니다. 오래된 승인과 중복 확정은 거절하거나 기존 결과를 반환합니다.

UI에서는 표의 마지막 열이 공통 마지막 열1% 스타일을 상속하던 문제를 도구 전용 너비 규칙으로 수정했습니다. 결과가 입력 아래에 묻히는 문제를 결과 자동 이동/포커스로 수정했고, 작은 창에서 접힌 메뉴의 이름이 사라지는 문제를 아이콘/접근 가능한 이름으로 수정했습니다. 일반 사용자는 내부 식별자/원가/로그를 기본 화면에서 보지 않습니다. 검사는 실제 결과에만 표시하며 테스트 Agent가 수행한 것으로 꾸미지 않습니다.

상태: Phase0감사 완료, Phase1모델/Phase2런타임/Phase4UI/Phase5로컬 검증은 첫 CSV범위에서 확인됨. Phase3은 제한된 결정 규칙과Level1~2만 구현됨. 실제 모델의 자유로운 문제 이해는 NOT_RUN, Level3/Use CaseB,C/관리형API/결제/외부고객검증/공개출시는 미완료입니다. Second Brain은 Gateway 경계를 확인했으며 자동 지식 승격 없이 도구별 규칙과 이력으로 재설명을 줄이는 구조입니다.

잔여P3: 안전 복구를 막지 않기 위해 휴지통/복구/영구삭제 영수증은 일반 작업2000개 한도의 예외입니다. 매우 많은 가시성 전환을 반복하면 메타데이터가 증가하므로 별도 보존 정책이 후속 과제입니다. 정상 UI 사용에서 새HIGH/P1차단 결함은 독립 검토에서 확인되지 않았습니다.

빌드 캐시: 기존 제품 desktop/resources의 과거 engine 캐시는 보존합니다. 소스 재패키징은 stage_windows.py로 새 폴더에 현재53모듈을 staging한 뒤 진행해야 합니다. 이번 후보 builder.cjs는 격리된 engine-stage를 명시적으로 포함했습니다.

다음 인수 조건: 저장 정의의 명시적 format/capability 계약 유지, 현재 버전별 결과 검사 근거 표시, 제한된 repair만 허용, 영수증 보존 정책, 신규 허용 블록마다 원본/권한/복구 독립 검사. 실제 자연어 생성은 새 승인 예산과 관리형 API/전송 동의/원가 상한을 준비한 뒤 검증합니다. 실제 설치/업그레이드와 사용자 모집/공개 배포는 별도 승인 범위입니다.


## beta.46 — 자연어 Problem-to-Tool 통합 (2026-11-04, 로컬 CSV 경로 검증)

beta.45 보고 수치를 그대로 재사용하지 않고 현재 코드와 새 기준선을 확인했습니다. 격리 작업본은 C:/Dev/.artifacts/voruvi-beta46-20261104/source입니다. 기존1194개 소스 파일과 HEAD/index를 해시로 보존했습니다. 초기 전체 Desktop은806PASS/1환경FAIL/0SKIP였으며, 격리 엔진 연결이 시험 시작보다 늦었던 personal-engine 시험을 연결 후2/2PASS로 재확인했습니다. 관련 Python 기준선198PASS입니다. canonical company bootstrap의 Windows fcntl 부재 및 harness status WinError2는 여전히 별도 환경 제한이며 게이트를 우회하지 않습니다.

| 감사 대상 | 코드 기준 상태 | 연결과 한계 |
|---|---|---|
| Agent Registry | IMPLEMENTED | 기존 역할/capability 기반 선택 유지. 새 팀원/모델 프로세스 추가 없음 |
| Agent Orchestration | IMPLEMENTED | 기존 RuntimeHost/EngineClient와 local runtime 유지. 새 CSV 경로는 같은 엔진의 선언적 작업을 조합 |
| Provider Integration | PARTIAL | 기존 Claude 어댑터에 도구 없는 제안 옵션, native 동의/예산/취소/스키마/추정 비용 경계 추가. 실제 평가 예산0으로 호출 비활성, live SDK/E2E NOT_RUN |
| Execution State | IMPLEMENTED | 기존 실행 수명 주기와 만료 미리보기, 규칙 버전/가시성epoch, 승인 영수증 사용 |
| Independent Verification | IMPLEMENTED | 생산자와 별개 CSV 재파싱, 행/값/순서/Decimal 합계 및 지정 식별자 빈 값 검사 |
| Evidence Management | IMPLEMENTED | recipe digest, 실제 출력 SHA, 검사 결과와 해당 버전. 모델 응답만으로 통과시키지 않음 |
| Human Approval | IMPLEMENTED | 검증된 미리보기 승인 후 확정. 바뀐 파일/버전/epoch, 중복 요청과 만료 영수증 차단 |
| Rework / Repair | PARTIAL | 기존 제한된 재작업 유지. 새 CSV 규칙 오류는 자동 추측 수정하지 않고 안전하게 중단 |
| Second Brain | PARTIAL | 기존 Gateway/지식 기능은 유지. 도구 규칙/실행 이력과 구분하며 원문이나 제안을 자동 지식으로 승격하지 않음 |
| Tool Registry | IMPLEMENTED | 기존 SQLite 개인 도구 정의를 재사용하고 현재6개 실행 기능의 버전/계약을 조회. 이름으로 Agent를 늘리지 않음 |
| Tool Runtime | IMPLEMENTED | 기존 native 파일 선택·안전한 새 파일 저장, 같은 Python 실행 엔진. 임의 코드/명령/네트워크 작업 금지 |
| Personal Tool Storage | IMPLEMENTED | 별도 factory.sqlite3. 정확한v1/v2만 비파괴v3 변환, 도구/버전/결과는 영수증 정리 대상 아님 |
| CSV Processing | IMPLEMENTED | 쉼표 구분 UTF-8/CP949 CSV,8파일/5000행/40열 한도. XLSX/집계/분류는 미지원 |
| Tool Versioning | IMPLEMENTED | 새 규칙 검증 후 새 버전. 복원도 별도 승인, 과거 결과 변경 없음 |
| Desktop UI | PARTIAL | 같은 Voruvi 내 도구함에 자동 제목/키, 빠진 조건 질문, 기존 도구 재사용 표시. 실제 패키지18조건/414캡처 및 시각 검수 확인. 외부 사용자 이해도는 미검증 |
| Persistent Storage | IMPLEMENTED | SQLite 트랜잭션, 원본과 승인 결과/규칙 보존, 재시작. 실제 패키지에서 beta.45 합성v2 복사본의 도구1/버전3/결과3 보존 및v3 복원 확인 |
| Token / Cost Measurement | PARTIAL | 결정적 재사용의 모델 호출0 기록. Provider별 기존 계측 재사용, 공급자 추정과 실제 청구 분리. 실 청구 및 실제 모델 정확도 미측정 |

P0 정책: 완료된 영수증만90일/2000건/8MiB 중 먼저 닿는 한도로 정리합니다. 현재 도구 정의·규칙 버전·실행 결과·Evidence·출력 파일은 자동 정리하지 않습니다. active/검증 중 미리보기는 영수증과 별개이며 정리가 원자적 확정에 간섭하지 않습니다. 정확한v2의4100건 합성 영수증도 초기화 때 SQLite에서 먼저 개수 한도를 적용한 뒤 시각을 채워 메모리 적재를 제한합니다. v3의 누락·문자열·무한대·음수·미래 시각과 알 수 없는 종류는 유효한 영수증을 밀어내기 전에 제거하고 재생을 차단합니다. 조회는 단일 JOIN으로 시각과 본문을 같은 snapshot에서 확인합니다. 기간/건수 정리 이후의 옛 승인은 token/버전/epoch로 다시 차단되며 정확한 이전 영수증 형식의 유효 재시도는 호환됩니다.

문제 분석은 현재 제한된 지원 문법입니다. 요청에서 주문번호 같은 명시적 열을 그대로 가져오고 복합 키/따옴표 안의 이름을 보존합니다. 부정·추가 작업·해석되지 않은 동작을 임의로 생략하지 않고 차단합니다. CSV 형식이나 중복 정리 의도가 빠지면 그 항목만 묻습니다. AI 제안도 이 확인을 우회해 자료 형식·동작·키를 새로 확정할 수 없습니다. 실제 모델의 자유로운 자연어 이해로 검증됐다는 뜻은 아닙니다.

구성 우선순위: 현재 입출력·처리 규칙·권한과 검증 근거가 일치하는 기존 도구가 있으면 먼저 재사용합니다. 없으면 검증된6개 기능을 고정 순서로 조합합니다. 도구 이름을 새로 지정한 경우에는 의도적인 별도 등록을 허용합니다. 존재하지 않는 기능/버전/순서와 빠진 매개변수는 거부하며 Level3은 비활성입니다.

Provider 정책: 기존 프로젝트 실행을 단순 재사용하지 않습니다. 제안 모드는 tools/allowedTools/MCP/설정 원본/세션 영속화를 제한하고 사용자 설명·확인 조건·기능 목록만 전달하도록 준비했습니다. native 평가 grant는0으로 고정되어 로그인 또는 UI 동의만으로 호출되지 않습니다. 실제 연결 검증은 NOT_RUN입니다. 향후0이 아닌 예산을 활성화하기 전에는 재시작을 견디는 예산/제안 영수증 장부가 추가로 필요합니다. 현재 테스트의 Mock 응답을 실 모델 성과나 실제 청구로 집계하지 않습니다.

계측 범위: AX_METRICS.json은 합성 문제14개와 도구3개, 정상 첫 실행/재사용, 오류 차단3개, 복구2개의 관측 결과입니다. 모델 정확도나 외부 고객 지표가 아닙니다. 저장된 승인 실행에서 확인할 수 있는 AI 없는 재사용만 제품 상태에 집계하며, 전체 시도 수를 알 수 없는 완료율·구매·사용자 시간은 NOT_MEASURED/UNKNOWN입니다.

최종 로컬 검증: 전체 Desktop817PASS/0FAIL/0SKIP(기존807+신규10), 관련 Python226PASS/0FAIL/0SKIP(기존198+신규28). 독립 검토의 부정문/복합 키/AI 제안의 임의 확정/영수증 시각/기존 도구 재사용/비용 표시 문제를 RED→GREEN으로 수정하고 재검토했습니다. 실제 beta.46 패키지에서 native 파일 선택·독립 검사·승인 저장·새 입력 재사용·중복 승인·규칙 복원·휴지통/복구·재시작을 확인했습니다.23화면×18조건=414캡처를 생성하고 전체 contact sheet와 주요 원본7개를 직접 검토했습니다. OS DPI가 아닌 Electron 확대 검사입니다.

beta.45 합성 프로필 복사본만 사용해 별도 실제 패키지에서v2→v3 변환을 실행했습니다. 도구1/버전3/실행3의 의미 값과 출력 SHA를 보존했고 합성 영수증4100건을 정책에 따라2000건 이하로 정리했습니다. NSIS 설치·업그레이드 검증을 뜻하지 않습니다. 소스/패키지99app파일·54backend·34고정Python파일의 바이트 일치를 확인했습니다. 기존 과거 engine 캐시는 보존하며 다음 빌드도 현재54모듈을 새 폴더에 staging해야 합니다.

현재 판정: LOCAL_CSV_PROBLEM_TO_TOOL_VERIFIED / REAL_PROVIDER_E2E_NOT_RUN. 자연어 UI의 제한된 결정 규칙과 합성 Provider 경계만 확인했으므로 실제 모델 이해 품질이나 비용을 입증하지 않습니다. 실제 호출0/외부 전송0/결제0/Commit0/Push0입니다. NSIS 후보는 미서명이며 실제 설치·업그레이드/작업 표시줄 시각 확인/OS DPI/외부 사용자 평가는 NOT_RUN입니다. 실제 사용자 데이터와 주 설치본은 사용하지 않습니다. 최소 코드 통합과 보존 결과는 작업 폴더 INTEGRATION.json, 최종 명령과 수치는 REPORT.txt/STATUS.json에서 확인합니다.

beta.47 선행조건: 실제 Provider를 활성화하기 전 재시작을 견디는 예산·제안 영수증 장부를 구현하고 새 평가 예산을 승인받아야 합니다. 이후 제한된 실제 요청에서 구조화/기능 선택/실패/토큰·청구 추정의 정확도를 따로 검사합니다. 사용자 평가·인터뷰·결제·공개 배포·주 설치본 교체는 이번 범위 밖입니다.


## beta.47 — 실제 AI 제안 경계와 영속 비용 장부 (2026-11-05)

전체 판정: PROVIDER_INTEGRATION_PARTIAL / LOCAL_AND_MOCK_PATH_VERIFIED. 실제 Provider 평가의 누적12/12 예산은 그대로이며 새 승인이 없어 호출0입니다. 실제 모델의 자유 표현 이해·비용·비교 우월성은 NOT_RUN/NOT_MEASURED입니다. 새 평가 질문은 필요 호출 수/전체·요청별 상한/합성 요청 전송 동의를 요청했으며, 답변을 승인으로 추정하지 않습니다.

| 감사 항목 | 코드 기준 상태 | 확인 범위와 한계 |
|---|---|---|
| Problem Understanding | PARTIAL | 기존 지원 문법 유지, schema_version1의 AI 제안 계약·허용 기능·권한 검증. 실제 모델 품질 미측정 |
| Capability Selection | IMPLEMENTED | 기존6개 CSV 기능과 버전/순서/매개변수 allowlist. 임의 기능/코드 실행 없음 |
| Tool Composition | IMPLEMENTED | 기존 recipe format1, input/schema/key/blank/conflict 검증. 같은 검증된 도구 우선 재사용 |
| Tool Registry | IMPLEMENTED | 기존 factory.sqlite3 도구/버전 재사용. 새 Registry 프레임워크 없음 |
| Tool Runtime | IMPLEMENTED | 실제 native picker/선택권한/안전한 새 결과 파일 저장. 처리와 반복 실행은 결정적 |
| Verification | IMPLEMENTED | 기존 독립 행/값/순서/키/Decimal 합계 비교와 승인 직전 재검사 |
| Human Approval | IMPLEMENTED | 현재 미리보기·파일·버전·epoch 결속. AI 분석 동의와 도구 등록 승인은 별도 |
| Provider Adapter | PARTIAL | 기존 Claude 제안 모드 재사용, 예약→dispatch→사용량 정산→제안 검증. live SDK E2E 미실행 |
| Provider Authentication | PARTIAL | 기존 공식 CLI 인증 흐름 보존. 인증정보를 복사/조회/로그에 노출하지 않음. 이번 live 연결 미검증 |
| Token Measurement | PARTIAL | 기존 SDK allowlist 카운터와 model ID 보존, 미관측은 UNKNOWN. 실제 토큰 계측 미실행 |
| Cost Ledger | IMPLEMENTED | 기존 엔진의 별도 provider.sqlite3, 원자 예약/전체·요청별 한도/동일 요청·정산 차단. SDK 비용은 추정, 공급자 청구 UNKNOWN |
| Execution State | IMPLEMENTED | 요청/attempt/owner/execution/승인/상태/원인/시각/hold. 민감한 프롬프트·키는 장부에 저장하지 않음 |
| Execution Recovery | IMPLEMENTED | 만료 lease만 회수, 미시작 취소는 환급, dispatch 후 불확실은 full hold. 자동 재호출 없음 |
| Evidence | IMPLEMENTED | actual CSV 근거 및 현재 요청의 출처/좁힌 범위를 실행별 requestPlanning에 영속 보관. 이전 도구 재사용에도 보존 |
| Second Brain | PARTIAL | 기존 Gateway 유지, 실행 장부/규칙과 분리. 새 AI 제안의 자동 지식 승격이나 효과 입증 없음 |
| Personal Tool Storage | IMPLEMENTED | 기존 도구 DB v3 그대로. Provider 장부는 별도 정확한 schema1, 다른 DB 거부 |
| Desktop UI | IMPLEMENTED | 같은 도구함과 대화의 명시적 도구 만들기 진입, 간결한 조건 확인·비용 기록·승인. 외부 사용자 이해도 미검증 |
| Windows Packaging | IMPLEMENTED | beta47 별도 x64 패키지/미서명 NSIS 후보. 실행·캡처와 설치 성공은 별도 판정 |

기준선은 새로 실행한 Desktop817PASS/0FAIL/0SKIP, 관련 Python226PASS/0FAIL/0SKIP입니다. 기존 bootstrap의 fcntl와 harness status WinError2는 여전히 환경 실패이며 canonical 상태나 의존성 게이트를 우회하지 않았습니다.1200개 소스 파일/HEAD/Index를 격리 작업 전 해시로 보존했습니다.

장부 계약: native 승인 ID/provider/만료/호출 수/전체·요청별 microUSD 한도를 불변 정책으로 저장합니다. BEGIN IMMEDIATE에서 예약과 allowance를 확인하고 dispatch를 먼저 기록합니다. 예약 후 미시작 취소·lease 만료만 hold를 해제합니다. 외부 호출 이후 타임아웃/취소/알 수 없는 사용량은 full hold와 호출 카운트를 유지합니다. 실제 청구액을 추정값으로 덮어쓰지 않습니다. 관측 추정액이 예약보다 높으면 더 큰 hold를 기록하고 제안을 적용하지 않습니다. SDK 상한의 실제 공급자 청구 강제 여부는 live 미검증이며 실 청구 상한을 보장한다고 주장하지 않습니다.

재시작과 늦은 결과: 기존 request ID는 재시작 후에도 다시 dispatch하지 않습니다.120초 lease가 만료된 dispatch는 UNCERTAIN, 늦은 사용량은 정산 가능하되 제안은 적용 불가입니다. OS 프로세스 사망을 확인했다는 뜻이 아닙니다. 이미 dispatch가 기록된 owner가 지연 후 외부 프로세스를 물리적으로 시작할 가능성까지 제거하지는 않으며, 그 경우에도 full hold/호출 카운트와 결과 fencing이 유지됩니다. 자동 재시도는 없고 ledger 한도10000건에 도달하면 거절합니다.

AI 제안 계약: schema_version1의15개 필드와 기존6개 capability/순서/버전/권한/검증을 확인합니다. 실제 샘플은 독립 CSV 검증 후에만 승인 등록합니다. CSV 형식/키/의도를 임의로 만들지 않습니다. 알려진 암호화·집계·삭제·전송·명령은 차단합니다. 지원 문법 밖 표현이나 알 수 없는 추가 요구를 Provider만의 판단으로 통과시키지 않습니다. 그런 경우 NEEDS_REVIEW로 두고 native가 고정한 CSV 처리 범위로 바꿀지 사용자가 명시적으로 확인해야 합니다. 그 선택은 유효한 draft-bound clarify에만 허용하고, Provider JSON이나 초기 analyze/propose의 context에서는 거부합니다. 원래 요청을 전부 해결했다고 표시하지 않으며 좁힌 범위를 실행별로 남깁니다. 추가 질문에는 AI 재호출이 필요하지 않습니다.

50개 요청의 정답은 평가 전에 QUALITY_CASES.json에 고정했습니다. 규칙 기반 초기 상태 일치30/50, 수작업 정답 제안을 넣은 Mock 경계44/50입니다. 후자는 모델 정확도가 아닙니다. 기대보다 추가 범위 확인이 필요한6개 사례(일반 표현1/자유 표현5)를 숨기거나 정답을 바꾸지 않았습니다. 실제 AI Intent/Capability/Clarification/완료율/비용과 규칙 대비 개선은 NOT_MEASURED입니다. 합성 제안→실제 CSV→명시적 API 승인→저장/재사용3경로는 모델을 호출하지 않은 계약 E2E입니다.

최종 명령·테스트·별도 실제 Windows 패키지·UI 시각 검토·beta46 합성 프로필 복원·소스/번들 일치·최소 코드 통합은 C:/Dev/.artifacts/voruvi-beta47-20261105의 REPORT.txt/STATUS.json/FINAL_VERIFICATION.json/INTEGRATION.json/PACKAGE_PARITY.json/VISUAL_QA.json을 근거로 사용합니다. 이전 로그나 중복 시험을 새 PASS 수에 더하지 않습니다. Mock UI에서는 실제 Provider 호출0임을 표시한 별도 시험 프로필만 사용합니다.

남은 게이트: 명시적 live 평가 호출 수/전체·요청별 상한/전송 동의, 공식 연결 준비 상태와 실제 SDK 동작, 실제 모델의50사례 품질/오류/비용, OS DPI/작업 표시줄 시각 확인/실제 NSIS 설치·업그레이드. 결제·공개 배포·인터뷰·주 설치본 교체는 이번 범위 밖입니다. beta48은 승인된 소규모 live pilot과 오해 사례를 바탕으로 지원 범위 확인의 부담을 줄이는 작업부터 진행합니다. 기존6개 블록 이외 새 작업 유형은 본 검증 후 별도 인수합니다.


beta.47 최종 로컬 인수 기록: 전체 Desktop826PASS/0FAIL/0SKIP(기존817+신규9), 관련 Python251PASS/0FAIL/0SKIP(기존226+신규25). 마지막 독립 검토에서 terminal note의 역전·충돌, 늦은 정산의 timeout 사유 유실, 비적용 결과를 note 충돌로 잘못 처리하는 경로를 RED→GREEN으로 수정했습니다. per-request overrun은 grant 자체를 영속 차단합니다. 재검토16Python/12Node 통과, 해당 보안·무결성 범위의 남은 차단 결함은 없습니다.

최종 별도 beta47 패키지의 실제 파일/SQLite/합성 AI 경계 E2E504캡처와 펼친 비용 기록18캡처, 총29상태×18조건=522캡처를 확인했습니다. 모든 신규6상태와 기존 핵심8상태의 contact sheet14개 및 주요 원본6개를 실제 시각 검토했습니다. 전체522개를 각각 텍스트 단위로 수동 검토했다고 주장하지 않습니다. 비용 상세가 resize 때 접히는 문제는 실제 패키지에서 재현 후 기존 disclosure 키로 수정하고18조건 재검증했습니다. beta46 합성 프로필의 도구2/결과5와 출력 SHA를 최종 실제 앱에서 유지했습니다. 소스/번들99app/56backend/34Python파일 일치, HEAD/Index와 비관련 소스 보존은 통합 로그로 연결합니다.

기존 제품의 desktop/resources 과거 engine 캐시와 주 설치본은 교체하지 않습니다. 개발용 소스 실행/재빌드는 현재56모듈을 새 경로에 staging한 뒤 수행해야 합니다. 직접 확인은 최종 후보의 별도 launcher를 사용합니다. 실제 AI 분석은 native grant0으로 비활성인 PARTIAL이며, 상용 공개 준비나 실제 Provider E2E 완료로 승격하지 않습니다.


## beta.47.1 — 2026-11-05 검증 릴리스

최종 판정 PARTIAL. 실제 AI 호출 승인 예산은 0회로 유지했습니다. 로컬 구현/합성 E2E는 검증했으나 실제 Provider E2E는 NOT_RUN, 실제 AI 품질은 NOT_MEASURED, 경제성은 UNKNOWN입니다. 새로운 Capability와 결제, 외부 전송, 주 설치본 교체는 없습니다.

기준선을 별도로 재실행해 Desktop826/Python251 통과를 확인했습니다. 최종 Desktop829PASS(기존826+신규3), 관련 Python268PASS(기존251+신규17), FAIL/SKIP0입니다. 반복/표적 시험은 이 수에 합산하지 않습니다. 실제 SQLite 프로세스 강제 종료 6시험, 잘못된 제안12종의 안전 차단, 허위 성공 선언의 등록 차단을 포함합니다.

기존6불일치 중 clear-4의 '행은' 불필요한 보류를 수정하고 낯선 표현5건의 native 범위 확인은 유지했습니다. 원본50건과 이전 결과의 바이트/정답은 보존했습니다. 원본 기준 재실행은 Rule31/50, 정답을 참고한 Mock 경계 검사45/50이며 서로 다른 지표입니다. 별도 사전 동결 정책 기준의 Rule 요청 계약35/50, 상태36/50, 열24/30, 질문17/30, Capability16/30, 미지원 거부20/20입니다. 고객 성능이나 실제 AI 정확도로 일반화하지 않습니다.

실제 AI 꺼짐은 접힌 패널 제목에서 즉시 확인할 수 있습니다. 시험용 Mock은 제안/비용 예시/등록 후 이력/재시작 뒤 이력까지 합성임을 표시합니다. production native grant와 Provider client/ledger는 변경하지 않았습니다. SDK maxBudgetUsd는 공급사 청구액의 절대 상한 보장이 아니며 실제 청구는 UNKNOWN입니다.

최종 별도 Windows 패키지에서 등록/새 입력 재실행/규칙 변경/복원/휴지통/SQLite 재시작/원본 SHA 보존과 합성 proposal+장부 E2E를 실행했습니다. 이전 beta47 합성 프로필 복사본의 도구2/실행7/Provider영수증1 및 결과 해시를 보존했습니다. matrix29상태×18조건=522캡처, 별도 복원/실제 AI 꺼짐 화면2개를 기록했습니다. 수동 시각 검토 범위는 VISUAL_QA.json에 한정합니다. OS DPI, 실제 NSIS 설치·업그레이드는 NOT_RUN입니다. 설치 후보는 미서명입니다.

원본 설치·프로필·세션·Brain과 Git HEAD/Index, 비관련 소스는 보존했습니다. 근거는 C:/Dev/.artifacts/voruvi-beta471-20261105 의 REPORT.txt, BENCHMARK.json, SIX_CASES.json, INTEGRATION.json, PACKAGE_PARITY.json, VISUAL_QA.json입니다. 주 저장소의 과거 engine cache는 덮어쓰지 않았으므로 소스 개발 실행/재빌드는 현재56모듈을 새 경로에 staging해야 합니다. 직접 확인은 별도 패키지 launcher를 사용합니다.

beta48은 새 기능 확대보다 승인된 소규모 실제 Provider 평가를 우선합니다. Provider/모델, 공식 인증 방식, 호출 수, 전체·요청별 USD 한도, 만료 및 전송 범위를 명시적으로 승인한 뒤 고정 정답과 동일 scorer로 측정합니다. 현재 Rule-only/AI-only/하이브리드의 우열과 결제 가치는 미입증입니다. Windows bootstrap의 fcntl 및 harness status의 WinError2는 별도 미해결 환경 제한으로 남기며 게이트를 통과시킨 것으로 표시하지 않습니다.


## beta.47.2 — 2026-11-05 모델·승인·비용 검증

전체 판정 PARTIAL. REAL_PROVIDER_CALLS=0, REAL_PROVIDER_E2E=NOT_RUN, REAL_AI_ACCURACY=NOT_MEASURED, REAL_AI_COST=UNKNOWN. 현재 로그인 상태와 평가 승인은 구분합니다. CLI2.1.302의 비침습적 auth metadata 확인은 로그인 true/SUBSCRIPTION이며 인증 원문/토큰은 저장하지 않았습니다. 실제 모델과 공식 상용 제공 범위는 미확인입니다.

현재1219소스/HEAD/Index를 보존한 managed worktree에서 작업했습니다. 기준선 Python268PASS, Desktop828PASS/1브라우저 load timeout을 기록했고 같은 시험은 코드 변경 없이 단독 재실행1PASS였습니다. 검증 기준·timeout을 바꾸지 않고 process concurrency2로 제한한 최종 전수 시험은 Desktop838PASS(기존829+신규9)/Python287PASS(기존268+신규19), FAIL/SKIP0입니다. 기준선·표적·재실행을 합산하지 않습니다.

새 평가 승인은 기존 JSON grant 안에 모델과 VORUVI_BETA47_2_EVALUATION scope를 명시해야 합니다. 승인 모델은 기존 SDK 옵션에 전달하고 init/modelUsage가 모두 일치해야 제안을 적용합니다. 모델 불일치는 예약·이미 예약된 dispatch·진행 결과·최종 성공 note를 차단하고, 늦은 사용량이 이전 불일치나 timeout 사유를 지우지 못합니다. 실패 SDK run에서 관측한 비용도 보존합니다.

네이티브 승인 취소는 기존 grants.policy에 취소 시각만 기록합니다. 미사용 승인도 호출 예약 없이 취소하고 재시작 뒤 재사용을 차단합니다. 미실행 예약만 해제하며 dispatch 뒤 비용 hold는 유지합니다. 취소와 최종 note 경합을 차단했습니다. 과거 모델 없는 grant는 읽기/명시적 취소가 가능하지만 새 호출 승인이 되지 않습니다. SQLite DDL/user_version, ToolFactory·세션·Brain 스키마는 변경하지 않았습니다. Renderer 권한과 production native grant0도 유지합니다.

독립 검토에서 발견한 mismatch-dispatch, SDK init/usage 불일치, 미사용 grant 취소 및 취소 중 성공 note 경합을 각각 재현한 뒤 수정했습니다. 로컬 장부/모델/복구41Python 및 Provider 경계22Node 표적 시험 통과, 최종 재검토에 남은 검토 범위의 차단 결함이 없습니다. 신규 Capability/Provider 프레임워크/결제/전면 UI 개편은 없습니다.

원본50건/정답 해시와 공통 scorer는 그대로입니다. Rule 요청 계약35/50, 상태36/50, 열24/30, 질문17/30, Capability16/30, 미지원 거부20/20으로 이전과 같습니다. 별도 사전 동결 보충8건은8/8이며 원본50건과 합산하지 않습니다. REAL_AI/Hybrid의 품질·원가·우열은 미측정이며 Mock 안전성 성공을 도구 생성 성공으로 계산하지 않습니다.

최종 Windows 별도 패키지에서 CSV 등록/새 입력 반복/규칙 복원/휴지통/재시작, 이전 beta47.1 합성 프로필의 도구2/실행7/Provider영수증1과 모든 출력/주요 레코드 보존을 확인했습니다. 실제 패키지의 모델 불일치/추정 비용 유지/사용 전 grant 취소/재시작 차단도 합성 transport로 검증했습니다. 29상태×18조건522캡처와 별도3화면, 수동 시각 검토 범위는 VISUAL_QA.json입니다. app99/backend56/Python34 파일 해시 일치. 실제 NSIS 설치·업그레이드/OS DPI 변경은 NOT_RUN이며 설치 후보는 미서명입니다.

SDK maxBudgetUsd는 공급사 절대 청구 상한을 증명하지 않습니다. 모델 지정/예약/취소 통제와 실제 공급사 청구액·단위경제를 혼동하지 않습니다. 현재 명시적 호출/모델/비용/전송 승인이 없고 엄격한 비용 제한의 증거도 없어 실호출을 보류합니다. beta48 신규 기능 확대는 실제 AI의 유효한 계획·규칙 대비 개선·안전 차단·수용 가능한 원가·무AI 재사용을 확인한 뒤 판단합니다. 그 전에는 검증/품질 보완만 진행합니다.

근거: C:/Dev/.artifacts/voruvi-beta472-20261105 의 REPORT.txt, STATUS.json, BENCHMARK.json, AUTH_AUDIT.json, REVIEW.json, PACKAGE_PARITY.json, INTEGRATION.json, VISUAL_QA.json. 원본 설치·프로필·인증·다른 프로젝트·웹사이트는 변경하지 않습니다. Commit/Push0. primary의 과거 engine cache는 보존했으므로 소스 개발 실행/재빌드는 현56모듈을 별도 staging해야 합니다. 실제 확인은 별도 패키지 launcher를 사용합니다. 기존 bootstrap fcntl/harness WinError2 환경 실패는 별도 기록하고 통과로 표시하지 않습니다.
