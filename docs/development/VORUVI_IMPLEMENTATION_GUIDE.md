# Voruvi 현재 구현과 개발 실습

현재 Windows 프리뷰는 **0.4.1-beta.47.7**, 소스는 **6de5113**입니다. Git과
새 PC 설정은 [인수인계 문서](VORUVI_HANDOFF.md), 실행한 시험의 범위는
[준비 상태](CURRENT_READINESS.md)와 [배포 기록](PUBLIC_RELEASE_VALIDATION.md)을
참고합니다. 본문의 기존 코드 줄 번호는 이 가이드를 작성한 `94b929a`를 기준으로 합니다.

처음에는 **프로세스와 데이터 흐름 → 한 요청의 전체 실행 경로 → 완료 기준·검사
근거·자동 재작업**을 읽으세요. 이어서 실습 A~D에서 버튼, 상태, 호스트 실행, 근거
저장을 직접 연결하고, 실습 E~F에서는 작은 기능을 바꾼 뒤 회귀 검증을 연습합니다.

## 1. 버전과 제품 범위

**제품 기준** Windows QA 태그 `windows-qa-0.4.1-beta.47.7`은 소스 `6de5113`을 가리킵니다. 설치한 프리뷰와 개발 브랜치의 시간 차이가 생길 수 있으므로 버전·태그·현재 커밋을 따로 확인합니다.

**작업본 기준** 모든 코드는 데스크톱 저장소 루트 기준입니다. 새 PC의 복제 경로와 현재 작업 범위는 [인수인계 문서](VORUVI_HANDOFF.md)를 확인합니다.

**제품의 범위** Windows에서 공식 Codex·Claude Code CLI를 연결해 프로젝트 작업을 맡기고, 대화·파일·검사 결과·프로젝트 지식을 관리합니다. 개인 기능은 무료입니다. 설치본에는 Python 엔진이 포함되며 AI CLI 설치·로그인, Git, 각 프로젝트 빌드·테스트 도구는 별도로 필요합니다. 모델 추론은 제공자에게 요청됩니다. 이때 사용자가 선택한 범위에서 프로젝트 맥락이 제공자에게 전달될 수 있습니다.

**구현 상태를 읽는 법** 이 가이드에서 ‘탑재’는 기본 또는 지원 설정에서 연결되는 코드, ‘선택’은 별도 설정이나 조건에서 열리는 코드, ‘실험’은 소스나 테스트에 존재하되 기본 기능으로 열리지 않는 코드입니다. ‘검증’은 해당 환경에서 실행한 증거가 있는 경우에만 사용합니다. 릴리스 노트, 앱 소스, 과거 실험, 실사용 검증은 각각 적용 범위를 확인해야 합니다.

**코드에서 찾기** [`README.md`](../../README.md) · [`desktop/README.md`](../../desktop/README.md) · [`docs/development/CURRENT_READINESS.md`](../../docs/development/CURRENT_READINESS.md) · [`docs/development/PUBLIC_RELEASE_VALIDATION.md`](../../docs/development/PUBLIC_RELEASE_VALIDATION.md)

[공개 Windows 프리뷰](https://github.com/hyeongdongE/voruvi-downloads/releases/tag/v0.4.1-beta.47.7)

## 2. 프로세스와 데이터 흐름

```text
사용자 → Electron Renderer → 제한된 Preload API → Electron Main
Electron Main → LocalRuntime 또는 선택형 독립 실행 호스트
LocalRuntime → 제공자 Worker → 공식 Codex 또는 Claude Code CLI
LocalRuntime → 검사 Worker → 승인된 로컬 명령·파일 검사
Main 또는 독립 호스트 → Python DesktopEngine → SQLite·지식 저장소
```

화면은 대화·미리보기·결과를 그립니다. Preload가 정해진 IPC 요청만 연결하며, Main이 발신 창과 입력 형식을 확인합니다. LocalRuntime이 실행·세션·프로젝트·권한·작업 상태를 묶어 관리합니다. AI 제공자 Worker와 검사용 Worker는 서로 다른 책임을 맡습니다. Python 엔진은 검증 계약·판정, 역할 구성, 지식·런타임 상태의 저장을 처리합니다.

데스크톱 Python 엔진과 Main 사이에는 표준입출력으로 연결하는 비공개 RPC가 있습니다. RPC는 요청 ID로 응답과 연결되며, 기본 경로에서 운영 HTTP 서버가 필요하지 않습니다. Codex App Server 연결, Claude 도구의 제한된 로컬 MCP 연결, 독립 호스트 연결은 각각 다른 통신 경계입니다. 서비스를 서로 바꿔 끼울 수 있는 하나의 통신 계층으로 간주하면 권한·장애 분석이 어긋납니다.

**권위의 방향** 모델 답변은 제안과 작업 설명입니다. 승인은 사용자와 정책에서 오고, 검증은 그 실행 시점과 작업 공간에 연결된 근거에서 나옵니다. SQLite에 저장된 대화, 승인, 검사 결과도 최신 작업에 대응하는지 별도로 판단합니다.

**공부할 것** Electron의 Main·Renderer·Preload, Node.js 자식 프로세스와 이벤트 루프, 파이프와 IPC, NDJSON, RPC 요청·응답과 이벤트, 애플리케이션의 신뢰 경계, 쓰기 소유권을 그려 보세요.

**확인 과제** 각 화살표에 전달되는 정보와 검사를 한 개씩 써 보세요. 예를 들어 Renderer의 ‘검사 실행’ 클릭이 승인된 argv를 실행하게 되는 동안 어느 계층이 원본 승인과 작업 공간을 확인하는지 찾습니다.

**코드에서 찾기** [`desktop/main.cjs:29`](../../desktop/main.cjs#L29) · [`desktop/preload.cjs:1`](../../desktop/preload.cjs#L1) · [`desktop/security.cjs:46`](../../desktop/security.cjs#L46) · [`desktop/local-runtime.cjs:35`](../../desktop/local-runtime.cjs#L35) · [`desktop/engine-client.cjs:18`](../../desktop/engine-client.cjs#L18) · [`desktop_engine/__main__.py:26`](../../desktop_engine/__main__.py#L26)

[Electron 보안 및 IPC 발신자 검증](https://www.electronjs.org/docs/latest/tutorial/security/)

## 3. 한 요청의 전체 실행 경로

예제로 합성 프로젝트의 answer.txt에 EXPECTED 한 줄을 쓰고, 이미 등록한 로컬 검사로 확인하는 상황을 고릅니다. 제시된 파일명은 학습용 예시입니다. 자신의 운영 프로젝트나 계정 대신 복제된 테스트 환경에서 재현하세요.

1. 사용자가 프로젝트를 선택하면 실제 경로를 확인해 프로젝트에 기록합니다. 화면에서 AI 연결 상태와 해당 프로젝트의 허용 범위를 확인합니다. 프로젝트 권한, 요청별 적용 범위, 위험 도구 승인, 추가 호출 동의는 서로 다른 확인입니다.
2. 일반 AI 대화는 session.create → session.send 경로를 사용합니다. 구성형 작업은 workflow.inspect/configure와 plan preview/save/approve 또는 workflow.start 경로를 따릅니다. 빠른 시작도 현재 프로젝트 설정과 권한 확인을 거칩니다.
3. 저장된 대화의 providerSessionId와 이번 실행의 runId를 구분합니다. 제공자 로그인과 실행 가능 조건을 확인하고, 필요한 경우 현재 권한 안에서 선택한 프로젝트 지식과 선행 작업 결과를 준비합니다. 런타임이 해당 실행을 기록하고 Provider Worker를 시작합니다.
4. Worker가 CLI 응답과 도구 이벤트를 읽어 대화·작업 진행에 반영합니다. 승인 요구가 오면 작업 종류·경로·형태를 미리 보여줍니다. 거부나 중단, CLI 연결 실패는 각각 별도 상태와 근거로 남습니다.
5. 파일 검토는 Git 관측 결과를 보여줍니다. 검증 계약이 있는 경로에서는 호스트가 해당 파일 또는 지정 명령을 검사합니다. 모델이 “끝났다”고 답한 것과 실제 검사의 종료 코드와 출력은 서로 다른 데이터입니다.
6. Renderer는 실제 근거를 최종 답변 옆에 표시합니다. 실행하지 않았거나 연결되지 않은 완료 기준은 미검사로 남깁니다. 저장된 응답을 다시 열었을 때도 이전 PASS가 현재 파일의 PASS인지 확인합니다.
7. 추가 호출 동의와 조건이 있는 팀 작업에서만 자동 재작업 후보가 됩니다. 현재 실행과 변경의 연결이 명확하고 예산이 남아야 출발합니다. 수정 결과도 기존 실패와 독립적으로 재검사합니다.
8. 사용자가 앱을 재시작하면 세션과 작업 기록을 복원합니다. 후속 요청으로 이어가는 경우 이전 제공자 세션의 정확한 ID를 사용합니다. 중단된 작업을 임의로 재전송하는 동작과 구별합니다.

**확인 과제** 위 흐름을 직접 순서도로 그려 로컬 대화 ID, 제공자 세션 ID, 실행 ID, 계획 ID·버전, 작업 ID, 검사 근거 ID를 표시하세요. 하나의 대화에 여러 실행이 생기고, 여러 작업이 하나의 계획에 속할 수 있다는 점부터 설명할 수 있어야 합니다.

**코드에서 찾기** [`desktop/main.cjs:78-107`](../../desktop/main.cjs#L78) · [`desktop/local-runtime.cjs:89-143`](../../desktop/local-runtime.cjs#L89) · [`desktop/local-composition.cjs:115-135`](../../desktop/local-composition.cjs#L115) · [`desktop/renderer/local-workflow.js:212`](../../desktop/renderer/local-workflow.js#L212)

## 4. Electron·Python 연결과 저장

**Main과 Renderer** Main은 기본 화면을 supervisor://app/index.html에서 엽니다. 고정된 렌더러와 제한된 경로만 노출됩니다. main.cjs에서 BrowserWindow 초기화, 이벤트, 로컬 액션 분기를 읽고 preload.cjs에서 노출하는 API와 대조하세요. Renderer는 브라우저 JS 모듈, CSS, 한·영 번역 자원으로 구성됩니다. 화면 상태에서 ‘바로 보이는 결과’와 저장소에 남아 다시 구성되는 상태를 나눠 보세요.

**엔진 연결** EngineClient는 준비 응답과 프로토콜 버전을 확인하고 요청 ID, 타임아웃, 읽기 버퍼와 실패 처리를 관리합니다. Python은 한 줄씩 {id, method, params}를 읽습니다. 요청은 4MiB, 응답은 32MiB 상한이 있습니다. 엔진 시작 실패, 형식 오류, 처리 실패가 앱에 어떤 코드로 올라오는지를 읽어 보세요. Windows에서 Python 호스트는 부모 프로세스 생명주기와도 연결됩니다.

**저장 구조** 앱의 기본 프로필은 Electron userData 아래 local-profile입니다. identity.json, preferences.json, knowledge.sqlite3, knowledge-vault, local-repository가 서로 다른 역할을 합니다. Python 서비스는 프로필 구성 요소와 SQLite quick_check를 확인합니다. 불완전한 프로필은 원본을 보존한 채 차단됩니다.

**동시 쓰기** LocalRuntime은 저장할 스냅샷을 복제하고 쓰기 순서를 직렬화하며 revision을 전달합니다. Python의 local_trusted_runtime은 단일행에 revision과 JSON 상태를 저장합니다. BEGIN IMMEDIATE로 쓰기를 전개하고 기대 revision과 실제 revision이 다르면 이전 상태로 덮어쓰지 않습니다. 프로젝트·세션·워크트리·계획·예약은 이 기록의 일부입니다. 앱의 JSON 상태와 지식 테이블은 같은 종류의 데이터 모델이 아닙니다.

**공부할 것** 트랜잭션·잠금·낙관적 동시성 제어, 장애가 났을 때 durable state와 화면 상태의 차이, 임시파일과 원자적 교체, 상태 스냅샷과 이벤트 로그 설계의 차이를 학습하세요. 코드에서 사용 중인 SQLite 옵션은 실측하세요.

**확인 과제** 동일 revision을 기대하는 쓰기 2개를 가정해 어느 쓰기가 거부되는지 그리세요. 복원 과정에서는 이전 실행이 실제로 끝났는지 모르는 경우와 정상 종료된 경우를 분리하세요.

**코드에서 찾기** [`desktop/engine-client.cjs`](../../desktop/engine-client.cjs) · [`desktop/local-runtime.cjs:35-45`](../../desktop/local-runtime.cjs#L35) · [`desktop_engine/__main__.py:26`](../../desktop_engine/__main__.py#L26) · [`desktop_engine/service.py:263,395,419,426`](../../desktop_engine/service.py#L263)

[SQLite 트랜잭션 문서](https://sqlite.org/lang_transaction.html)

## 5. Codex·Claude Code 연결

**Codex 경로** 설치된 공식 Codex를 찾고 사용 가능 상태를 확인합니다. Worker는 Codex App Server와 통신하며 초기화, thread/start 또는 thread/resume, turn/start, 이벤트와 승인 응답을 연결합니다. 모델 또는 계정 설정, 현재 turn과 관련되지 않은 이벤트를 어떻게 처리하는지 local-providers.cjs에서 보세요. 같은 대화와 같은 제공자 스레드, 그리고 재실행 횟수는 별도로 추적해야 합니다.

**Claude Code 경로** 정상 대화는 별도 실험용 SDK 대신 로컬 CLI의 print/stream-json 실행을 사용합니다. 공식 CLI가 인증을 관리하며 앱은 자격 증명을 수집하거나 중계하지 않습니다. 실행별 권한과 저장된 세션 ID를 확인하고 필요한 경우 --resume을 사용합니다. 앱은 최소 CLI 버전 2.1.207을 검사합니다. 시작과 종료 대기, 시간 제한, 부분 응답과 오류 처리를 코드에서 확인하세요.

**Claude 승인 전달** 제한된 실행별 로컬 MCP 브리지가 공식 권한 요청과 할당된 팀 메시지를 연결합니다. 경계 조건과 인증을 확인하고 실행이 끝나면 닫습니다. 브리지의 승인은 사용자의 요청을 전달하는 통로이며 브리지 자체가 파일을 수정하거나 명령을 실행하지 않습니다. 공식 CLI에서 별도 상호작용이 필요한 질문은 무조건 승인되지 않습니다.

**공부할 것** JSON-RPC, 스트리밍 메시지와 완료 이벤트, 프로세스 트리와 신호, 세션 재연결, 제공자 버전별 호환성, API·구독·CLI 로그인 차이를 익히세요. “Voruvi에서 보낸 실행 요청 수”, “제공자가 보고한 모델 단계”, “실제 네트워크 요청”, “청구 데이터”를 네 열로 나눠 기록하세요.

**확인 과제** 한 파일의 기존 줄 수정 요청이 실패하거나 사용자 거부가 일어났을 때, 다음 메시지가 이전 실행 재전송으로 이어지지 않는 경로를 읽으세요. 실요청을 쓰지 않아도 Worker fixture로 승인과 상태 변화를 공부할 수 있습니다.

**코드에서 찾기** [`desktop/local-providers.cjs:22,56,65,137`](../../desktop/local-providers.cjs#L22) · [`desktop/local-provider-worker.cjs`](../../desktop/local-provider-worker.cjs) · [`desktop/claude-cli-host.cjs:5,21,24`](../../desktop/claude-cli-host.cjs#L5) · [`desktop/claude-cli-mcp.cjs`](../../desktop/claude-cli-mcp.cjs)

[공식 Codex App Server 규격](https://developers.openai.com/codex/app-server/)

[Claude Code CLI 참고](https://code.claude.com/docs/en/cli-reference)

## 6. 승인과 권한

**UI 경계** BrowserWindow는 contextIsolation과 sandbox, webSecurity를 켜고 nodeIntegration을 끕니다. 새 창과 임의 탐색을 막습니다. Main은 신뢰된 메인 프레임인지 검사한 뒤 액션별 형식과 제한을 검증합니다. 승인 화면에 안전하게 표시하는 일과 실제 작업에 권한을 주는 일은 각각 따로 확인하세요.

**실행 경계** projectId·정규화된 실제 경로·worktree·제공자·허용 모드·계획 버전·실행 식별자를 일관되게 확인합니다. local-permissions.cjs의 MANUAL, PROJECT_AUTO, FULL_ACCESS가 공식 CLI에 어떻게 번역되는지 비교하세요. 같은 표시명이라도 제공자별 실제 보장 차이가 있습니다. Codex에서는 요청 권한과 제공자가 보고한 유효 설정의 대응을 따로 확인합니다. Electron Renderer 샌드박스, 제공자 CLI 권한, Windows 실험 격리 프로브는 적용 대상이 모두 다릅니다.

**도구 승인 미리보기** 변경 경로와 create/modify/delete 등 형식을 구조화합니다. 사람의 승인을 특정 요청과 현재 실행에 결합합니다. 오래된 승인이나 다른 실행의 승인으로 작업하게 두면, 화면에서 확인한 범위와 실제 범위가 갈라집니다. 문서에 기록된 Codex 합성 시험에서는 기존 파일을 대상으로 한 추가 형식 제안을 거부했고, 수정 형식을 명확히 지정한 별도 시험은 통과했습니다.

**공부할 것** 최소 권한, 승인과 인증, allowlist, 사용자 전송 동의, 경로 정규화와 Windows 재분석 지점, TOCTOU, 재생 방지, 비밀과 개인정보의 로그 최소화, 간접 프롬프트 주입의 방어 범위를 익히세요. 실제 제3자 시스템 공격은 필요하지 않습니다. 가짜 대상과 격리된 자료만 사용하세요.

**확인 과제** ‘AI가 요청한 작업’, ‘사용자가 승인 창에서 본 범위’, ‘호스트가 보낸 실제 실행’, ‘Git이 발견한 변경’의 차이를 네 열로 정리하세요. 승인한 범위 밖 변경 발견 시 사용자의 기존 작업을 자동 삭제하거나 되돌리면 안 되는 이유도 적습니다.

**코드에서 찾기** [`desktop/security.cjs:144`](../../desktop/security.cjs#L144) · [`desktop/main.cjs:156-175`](../../desktop/main.cjs#L156) · [`desktop/local-permissions.cjs`](../../desktop/local-permissions.cjs) · [`desktop/local-approval.cjs`](../../desktop/local-approval.cjs) · [`desktop_engine/windows_sandbox.py`](../../desktop_engine/windows_sandbox.py)

## 7. AI 팀 구성과 작업 의존성

**역할 정의** Registry의 manifest에는 역할 ID, 역량과 제한, 요구 실행 환경, 입출력 계약이 담깁니다. 기본 시드는 registry/seed에 있습니다. desktop의 Python 구성기는 역할을 읽어 요구를 만족하는 최소 역할 조합을 탐색하고, 가능한 제공자와 요청한 우선순위, 실행의 쏠림, 선언 권한 수와 안정적인 순서 등을 반영합니다. 이는 역할 적합성의 구현 규칙입니다. 모델의 실제 성능·정확도 랭킹이나 학습 모델을 학습시키는 기능은 확인 범위 밖입니다.

**룰 기반 초안** 요청 문구와 프로젝트 신호에서 할 일을 추론합니다. AUTO, PLANNING, DEVELOPMENT, DOCUMENTATION은 요구·근거 기준에 영향을 줍니다. 선택기가 독립 검사를 수행하는 새로운 AI를 자동으로 늘리지 않는 경우도 있습니다. 호스트가 승인된 검사를 대신할 수 있다는 유효한 범위 stamp가 있고 요구사항이 조건에 맞아야 합니다.

**의존 관계** 작업별 dependsOn과 workspace가 있습니다. 구성 검증에서 지원 능력, 역할 해시, 제공자, 경로, 순환을 확인합니다. 기본 체인은 여러 역할이 같은 작업 공간을 순서대로 사용합니다. 분리한 작업 영역에서만 독립 작업을 병렬로 배치할 수 있으며, 같은 작업 공간에 대한 실행 또는 검증의 충돌을 방지합니다. 작업을 멈춘 뒤에는 새 실행과 이전 실행의 결과가 섞이지 않도록 기록을 확인합니다.

**팀 메시지** TeamBridge와 LocalTeamCoordination은 계획과 버전, 송수신 실행, 사용자 권한, 질문의 만료 등을 확인합니다. 이전 작업을 인계할 때는 답변의 출처와 제한을 함께 남깁니다. AI의 일반 메시지를 상위 권한이나 새로운 승인으로 사용하지 않습니다.

**확인 과제** 구현과 검사를 요청하는 문장, 독립 병렬 작업을 요청하는 문장, 읽기 전용 분석 요청을 비교하세요. 예상 역할과 실제 preview 결과, 누락 역량·질문·준비 상태를 표로 적습니다.

**코드에서 찾기** [`supervisor/local_composition.py:16,30,44,76,132`](../../supervisor/local_composition.py#L16) · [`registry/catalog.py`](../../registry/catalog.py) · [`registry/models.py`](../../registry/models.py) · [`desktop/local-composition.cjs`](../../desktop/local-composition.cjs) · [`desktop/local-team-coordination.cjs`](../../desktop/local-team-coordination.cjs) · [`desktop/local-team-tools.cjs`](../../desktop/local-team-tools.cjs)

## 8. 완료 기준과 검사 계약

**사용자가 기대하는 결과** 완료 기준 제안은 렌더러에서 요청의 단어·문맥과 등록된 검사 후보를 이용해 작성하는 초안입니다. 기준을 수정할 수 있고, 기존 승인 검사·변경 범위 확인에 연결하거나 연결 없이 둘 수 있습니다. 요청이 바뀌면 연결이 그대로 유효하다고 보지 않습니다.

**검사 계약** supervisor/local_verification.py의 contract가 taskId, ID와 필수 여부, 종류, 경로, 명령 인자, 시간 제한, 고정할 검사 파일, 재작업 정책, 제공자별 추가 호출 상한을 검증합니다. 지원 종류는 manual, file_exists, file_contains, file_json, changed, command, review, change_scope입니다. 현재 한 계약에는 기준 1~24개, command는 최대 32개 인자의 배열, 시간 제한 1~120초, maxRework는 최대 2회입니다. 숫자는 코드에 정의된 한도이며 매 작업에 해당 횟수가 자동으로 주어지는 것은 아닙니다.

**암묵적 통과를 막는 설계** 기준과 검사의 관계는 승인·계약 해시와 함께 저장됩니다. 검사가 없는 경우, 실제 실행을 못 한 경우, 검사 실패, 결과가 오래된 경우, 근거가 부족한 경우는 구별합니다. 텍스트 기준을 승인 명령에 연결했다고 해서 그 명령이 기준의 의미를 논리적으로 검증한다고까지 보장하지 않습니다.

**공부할 것** 테스트 오라클, 명세와 실행 가능한 조건의 관계, 필수/선택 기준, 공개 테스트와 독립 검사, 확인 범위와 false positive, 명령 출력의 해석 및 자료 무결성을 읽으세요.

**확인 과제** ① 로컬 명령 종료 0 ② 종료 1 ③ 검사 미연결 ④ 통과 후 파일 변경을 같은 UI에서 대응시켜 보세요. 모델 답변이 모두 성공이라고 적혀 있어도 독립 결과는 동일하면 안 됩니다.

**코드에서 찾기** [`desktop/renderer/local-workflow.js:60,66,212`](../../desktop/renderer/local-workflow.js#L60) · [`desktop/local-composition.cjs:75-79`](../../desktop/local-composition.cjs#L75) · [`supervisor/local_verification.py:33,75`](../../supervisor/local_verification.py#L33) · [`desktop/renderer/local-final-report.js:61`](../../desktop/renderer/local-final-report.js#L61)

## 9. 파일 변경과 검사 근거

**스냅샷 구성** 작업 공간에서 Git HEAD와 범위 안 파일을 열거하고 상대 경로·크기·내용 SHA-256 또는 누락 상태를 수집합니다. 변경 범위 확인에는 Git이 무시한 파일도 포함하는 경로가 있습니다. 파일은 읽기 전후의 상태를 확인하며, 파일 목록을 다시 대조합니다. 검증 읽기 한도는 파일별 16MiB, 파일 수 5,000개, 입력 약 256MiB입니다. 스냅샷은 관측 범위가 있으며 스캔 중 변화나 누락으로 범위를 입증 못 하면 제한 상태로 다룹니다.

**검사 결과가 기록하는 것** 근거에는 planId, taskId, runId 또는 sourceExecutionId, 세션과 관련 근거의 연결, 설정·소스 지문, 결과 종류와 결과가 포함됩니다. 파일 증거와 검사 명령의 stdout·stderr·종료 코드는 역할이 다릅니다. CLI 성공 이벤트로 검사 근거를 만들 수 없도록 최종 답변의 모델 요약과 호스트 사실을 분리합니다.

**판정** assess는 현재 지문과 다른 근거를 STALE로 변환합니다. 필수 기준의 FAIL, BLOCKED, STALE, INCONCLUSIVE 상태를 우선 보고, 필수 기준이 모두 PASS일 때만 계약 판정을 PASS로 만듭니다. 개별 기준의 NOT_RUN과 전체 판정은 화면에서 다른 층으로 보일 수 있습니다.

**검사 명령 자체의 영향** 명령이 종료 0이어도 파일 상태가 검사 도중 바뀌었는지 확인해야 합니다. 검증 Worker의 stdout 스크린샷이나 Git diff만으로 전체 상태를 증명할 수 없습니다. 사전에 알려진 검사 스크립트와 오라클을 보존하는 이유도 설명해 보세요.

**확인 과제** 런타임, Python 평가, UI에서 같은 evidence ID와 fingerprint가 어디에 쓰이는지 찾으세요. 동일 HEAD, 다른 파일 내용 또는 동일 파일 내용, 다른 HEAD인 사례를 비교하세요.

**코드에서 찾기** [`desktop/local-verification-io.cjs:7,15,26,31,43`](../../desktop/local-verification-io.cjs#L7) · [`desktop/local-verification.cjs:49-71,139-142`](../../desktop/local-verification.cjs#L49) · [`supervisor/local_verification.py:75`](../../supervisor/local_verification.py#L75) · [`desktop/renderer/local-final-report.js`](../../desktop/renderer/local-final-report.js)

## 10. 자동 재작업 조건

**재작업의 전제** 필수 검사에 실제 실패가 있으며, 뒤늦은 변경 때문에 근거가 낡지 않았는지 검사합니다. 권한을 초과한 변경, 출처를 입증할 수 없는 상태, 정책 비활성화, 호출 예산 소진, 같은 실패 반복은 자동 복구를 멈추는 이유입니다. 독립 Reviewer 호출을 사용하는 경로도 추가 동의·예산 조건을 따릅니다.

**관측 구간의 연결** 각 실행 전후 스냅샷을 이어 붙입니다. 확인할 파일이 특정된 조건은 해당 경로를 보고, 명령 검사처럼 영향을 받는 파일을 좁히기 어려운 경우 작업 공간 범위로 보수적으로 다룹니다. 중간 구간 공백, 혼합 실행, 외부 변화, 호스트 검사 중 변화, HEAD 변경이 있으면 보류합니다. “해당 실행 구간 안에 변화가 관찰됨”을 실제 사람이나 프로세스의 변경자 추적과 구분하세요. 이 기법은 스냅샷 사이에 관측하지 못한 일까지 증명하지 않습니다.

**실제 출발 허가** RepairPermits의 영속 저장 기록은 설명용입니다. 권한을 소비할 수 있는 실제 값은 현재 호스트 프로세스의 메모리에만 있습니다. 계획·계약·실행·실패·작업 공간에 묶고 실제 전달 내용의 지문을 봉인합니다. 준비 후, Worker 실행 직전에도 비교합니다. 한 번 사용한 허가의 재사용과 재시작 후 복구를 막으며, 이미 사용된 시도는 기록으로 남습니다.

**수정 요청 본문** 실패 이유와 대상, 현재 실행에서 얻은 근거를 연결하여 수정 요청을 만듭니다. 변경의 관측 구간을 확정할 수 없으면 보류합니다. 실제 전달할 메시지가 바뀌었을 때 발송이 거부되는 위치를 추적하세요.

**확인 과제** 같은 실패를 다섯 번 발생시켜 ① 원래 실행의 관측 변화 ② 다른 역할의 변경 ③ 외부 변경 ④ 검사 Worker가 남긴 변화 ⑤ 재시작을 나눕니다. 각 경우에 상태, 근거, 실제 재작업 발송 횟수를 적으세요.

**코드에서 찾기** [`desktop/local-repair-provenance.cjs:18,62`](../../desktop/local-repair-provenance.cjs#L18) · [`desktop/local-verification.cjs:93-134`](../../desktop/local-verification.cjs#L93) · [`desktop/local-runtime.cjs:102,116`](../../desktop/local-runtime.cjs#L102) · [`desktop/tests/local-repair-provenance.test.cjs`](../../desktop/tests/local-repair-provenance.test.cjs) · [`desktop/tests/local-verification.test.cjs`](../../desktop/tests/local-verification.test.cjs)

## 11. 파일 검토와 작업 공간

**Git과 worktree** 같은 저장소의 다른 checkout을 병렬 작업에 사용할 수 있습니다. Git 객체는 공유할 수 있지만 작업 파일 트리는 각각 다릅니다. 프로젝트 범위가 저장소의 하위 폴더라면 Git 루트가 같다는 이유로 상위 폴더 접근을 허용할 수 없습니다. workspace 경로와 저장소 관계를 확인하고 UI의 변경 목록·diff와 검사에 쓰는 파일 스냅샷을 비교하세요.

**변경 검토** 파일 목록과 diff, 최근 Git 이력 조회, 선택한 diff를 기준으로 검토 초안을 만드는 흐름이 있습니다. 운영자의 작업을 별도 커밋·push까지 진행하는 기능을 현재 파일 화면에 있다고 전제하지 않습니다. 기존 diff를 검토한 뒤 변경이 발생하면 그때의 승인과 검토 의견이 현재 파일과 맞는지 다시 확인해야 합니다.

**내장 편집기** 현재 변경 목록에서 선택한 범위 안 UTF-8 텍스트를 최대 1MiB로 엽니다. 저장에는 파일 상태에 묶인 편집용 티켓을 사용합니다. 읽은 뒤 다른 프로그램이 파일을 바꾸면 외부 변경과 사용자 초안을 비교하고, 저장은 다시 명시적으로 요청합니다. LF/CRLF와 기존 BOM은 보존하며, 혼합 줄바꿈이나 새로운 BOM 삽입은 거부합니다. 현재 검증된 쓰기 경로는 Windows이며 같은 볼륨의 복구 조건과 개인 프로필 영역의 복구 사본을 확인해야 합니다.

**검사용 터미널** 등록·승인한 명령 배열을 실행하고 현재 또는 과거 출력·결과를 표시합니다. 중단 요청 버튼과 OS가 실제로 종료했다는 상태는 분리됩니다. 파일 저장 자체는 AI 호출이나 자동 검사를 뜻하지 않습니다.

**공부와 확인 과제** Git HEAD, Index, Working Tree, untracked와 ignored, 파일 인코딩, 해시와 diff, 파일 핸들·원자적 교체를 각각 한 문장으로 설명하세요. ‘열기 → 외부 편집 → 과거 티켓으로 저장 요청 → 현재 파일 보존’의 기록에 필요한 필드를 적으세요.

**코드에서 찾기** [`desktop/local-runtime.cjs:13,26`](../../desktop/local-runtime.cjs#L13) · [`desktop/local-file-review.cjs`](../../desktop/local-file-review.cjs) · [`desktop/local-editor.cjs:5,43,44`](../../desktop/local-editor.cjs#L5) · [`desktop/local-review.cjs`](../../desktop/local-review.cjs) · [`desktop/recovery-storage.cjs`](../../desktop/recovery-storage.cjs)

[Git worktree 공식 문서](https://git-scm.com/docs/git-worktree)

## 12. 종료·재시작·업데이트 보호

**기본 실행과 선택 실행** 기본은 Electron 앱에 연결된 로컬 런타임입니다. 사용자가 선택한 독립 실행에서는 별도 호스트가 실행과 쓰기 소유권을 담당합니다. 구현 파일에서 프로필별 lifetime owner, Windows named pipe, 연결 정보 파일, 인증과 재생 방지, 빌드·프로필 식별자 일치 여부를 찾아보세요. Renderer가 같은 상태 저장소를 직접 수정하는 경로는 독립 실행에서 제한됩니다.

**모호한 장애** 앱이 종료되었다는 사실과 CLI 또는 검사 Worker가 실제로 죽었다는 사실은 다릅니다. 승인 대기, 작업 실행, 취소 요청 시점, 검사 또는 저장 도중 장애가 날 수 있습니다. 작업과 Worker 생명주기, 기록 원본 보존, 호스트 연결 종료 확인이라는 축을 각각 읽으세요. 실행 여부를 확신하지 못한 요청을 통째로 다시 보내면 이미 적용된 수정이나 실제 사용량이 중복될 수 있습니다.

**패키지 인계** 독립 호스트가 남아 있을 때 빌드 호환성과 유휴 상태를 확인합니다. 작업 실행·승인·검사·배치·예약 및 미저장 편집이 진행 중이면 업데이트 인계를 유보하는 경로를 찾으세요. 적법한 인계나 명시적인 중단과, 활성 상태 기록을 삭제해 더 이상 보이지 않게 만드는 조치는 결과가 다릅니다. 전체 Windows 재부팅·절전은 현재 문서에서 별도 검증 과제로 제시됩니다.

**공부와 확인 과제** crash consistency, durable intent, 멱등성, 재전송 방지, 소유권과 PID 재사용, graceful shutdown, 프로세스 트리, timeout을 공부하세요. 테스트 프로필에서 ‘시작 직전·승인 대기·결과 수신 직후·저장 직전’의 복구 행렬을 작성하세요. 파일이 남아 있다는 이유만으로 작업 결과를 다시 보내도 안전하다고 결론내리지 마세요.

**코드에서 찾기** [`desktop/lifecycle.cjs`](../../desktop/lifecycle.cjs) · [`desktop/operation-journal.cjs`](../../desktop/operation-journal.cjs) · [`desktop/execution-connection.cjs`](../../desktop/execution-connection.cjs) · [`desktop/execution-service.cjs:12,60,113`](../../desktop/execution-service.cjs#L12) · [`desktop/execution-host.cjs`](../../desktop/execution-host.cjs) · [`desktop/execution-upgrade.cjs:3`](../../desktop/execution-upgrade.cjs#L3) · [`desktop/tests/native_independent_execution.cjs`](../../desktop/tests/native_independent_execution.cjs)

## 13. 내 지식과 맥락 재사용

**저장과 투입의 구분** 내 지식은 프로젝트 지식의 목록·검색·그래프와 출처 탐색을 제공하고, 외부 Obsidian 연결은 선택입니다. 정형 지식 후보, 사용자가 기록한 항목, 자동 캡처된 경험, 검증 결과가 서로 어떤 ID와 출처로 이어지는지 공부하세요. 지식 테이블과 vault 안의 노트, 사용자에게 보이는 그래프는 같은 표현이 아닙니다.

**실행과 지식** LocalBrain은 현재 요청, 작업 범위, 관련 경로, 실행 모드, 도구·스택 등의 맥락으로 관련 지식을 고릅니다. 준비된 텍스트 가운데 제한을 만족하는 일부만 CLI에 전달될 입력에 포함합니다. 코드에서 지식 상한과 선택 영수증, 실제 포함 영수증, 결과 연결을 각각 확인하세요. 적합한 지식을 못 읽어도 실행 자체가 계속될 수 있는 이유가 여기 있습니다.

**신뢰와 개인정보** 프로젝트 범위와 개인 항목 포함 여부, 민감정보 필터, 후보 승인·검증, 근거의 신선도를 봅니다. 과거 검증 기록이 있는 항목도 새 실행의 검사 통과를 대체할 수 없습니다. 사용자가 실제로 검토할 수 있는 승인·삭제 범위와 제공자 호출 시 포함되는 내용을 따로 관찰하세요.

**아직 필요한 증거** 저장된 건수, 추천된 건수, 실제 프롬프트에 포함한 건수, 올바르게 사용한 건수, 재설명 시간의 감소는 각각 다른 지표입니다. 현재 코드는 이 중 일부 추적 지표를 제공하고 있으나 사용자 시간의 감소나 비용 절감을 입증할 비교 실험은 별개입니다.

**확인 과제** ① 다른 프로젝트의 지식 ② 현재 프로젝트의 관련 지식 ③ 오래된 근거를 달고 있는 지식을 만들어 보세요. 검색 결과와 실제 적용 여부, 지문과 출처를 따라가며 각 단계에서 무엇이 제외되는지 설명합니다.

**코드에서 찾기** [`desktop/local-brain.cjs:6`](../../desktop/local-brain.cjs#L6) · [`knowledge/desktop_brain.py:142,215,272,388,446,468`](../../knowledge/desktop_brain.py#L142) · [`knowledge/desktop_wiki.py:31`](../../knowledge/desktop_wiki.py#L31) · [`knowledge/ledger.py`](../../knowledge/ledger.py) · [`desktop/local-obsidian.cjs`](../../desktop/local-obsidian.cjs) · [`desktop/renderer/local-wiki.js`](../../desktop/renderer/local-wiki.js)

## 14. 반복 업무·예약·사용량

**반복 방법** 검증으로 완료된 작업에서 재사용 가능한 방법을 저장합니다. 예전 허가를 그대로 복사해 실행하는 방식이 아니라, 현재 프로젝트·입력·검사·권한·역할 설정을 다시 확인합니다. 입력 및 규칙의 지문, worktree 선택과 배치의 예약 한도는 상태 기계로 읽으세요.

**예약 실행** 지원되는 방식에서 일일·주간 실행 시각과 시간대를 정하고, 자동 CLI 요청임을 사용자가 동의합니다. 약 30초 간격으로 열린 앱 또는 실행 호스트가 예약을 확인합니다. 실행 호스트가 열리지 않은 동안의 누락 슬롯은 재생하지 않습니다. 설정·입력 지문이 변하거나 상태가 불확실하면 멈추고, 전체 권한을 사용하는 방법은 예약 대상에서 제외됩니다. 현재 문서 기준으로 30일 내 최대 30회입니다.

**사용량 분류** 운영자가 보낸 시도, 제공자 보고 이벤트와 토큰, API 환산 비용, 실제 청구액을 나눠 보존합니다. 앱 측 추가 호출 한도는 호스트의 출발 시도에 적용됩니다. 내부 HTTP 시도, 모델 단계, 실제 사용료까지 자동으로 세는 수단은 아닙니다. 관측 실패는 UNKNOWN으로 남겨야 합니다.

**제품 모델** 개인 기능은 무료입니다. CLI 제공자의 별도 구독, 크레딧, 요금이 있을 수 있습니다. 멤버십·관리형 크레딧 시험 코드를 본다고 현재 결제 기능이 작동한다고 해석하지 않습니다. 팀 유료화, 역할 기반 조직 접근 통제, 중앙 감사, 공유 지식은 별도의 검증·구현 주제입니다.

**확인 과제** 검사 실행 한 번, 같은 세션의 Provider Worker 실행 한 번, 내부 모델 여러 단계, 사용자가 직접 고친 한 번을 별도 계수하세요. 실패 이후 대기 시간과 사람이 한 실제 조작 시간도 나눠 기록합니다.

**코드에서 찾기** [`desktop/local-runtime.cjs:49`](../../desktop/local-runtime.cjs#L49) · [`desktop/local-repeat.cjs`](../../desktop/local-repeat.cjs) · [`desktop/local-schedules.cjs`](../../desktop/local-schedules.cjs) · [`desktop/local-batches.cjs`](../../desktop/local-batches.cjs) · [`desktop/local-execution-limits.cjs`](../../desktop/local-execution-limits.cjs) · [`desktop/local-usage.cjs`](../../desktop/local-usage.cjs) · [`desktop/local-outcomes.cjs`](../../desktop/local-outcomes.cjs) · [`desktop/local-membership.cjs`](../../desktop/local-membership.cjs)

## 15. UI 상태와 최종 답변

대화 중심 화면에는 프로젝트 범위, 현재 대화, 간단한 작업 진행과 답변, 변경 파일, 검사 기록이 모입니다. 기술 상태를 그대로 내보내기보다 ‘실패’, ‘미검사’, ‘이전 결과’, ‘사용자 확인 필요’를 분명히 구별할 수 있어야 합니다. 실행을 멈춘 경우 다시 시도할 버튼이 실제로 어느 기존 승인·확인 화면으로 연결되는지도 확인하세요.

최종 보고 렌더러는 계획 버전과 현재 실행, 검사의 호스트 증거를 함께 확인합니다. 팀원의 요약은 출처가 맞는 현재 보고를 택하더라도, 요약문만으로 판정 결과를 바꿀 수 없습니다. 한·영 화면 모두에서 긴 문장과 접근성, 입력 조합, 키보드 접근, 실패 오류가 동등하게 전달되는지 점검하세요.

**공부할 것** Renderer 액션과 이벤트 설계, view model·DTO, 전환 시 draft 보존, 한글 입력기 조합, 불확실성 표현, 접근성, 사용자 실패 상태의 자연스러운 재시도 안내, 실제 검사 로그의 최소 공개 범위를 공부하세요.

**확인 과제** 실제 사용자에게 PASS, FAIL, STALE, NOT_RUN 사례를 보여주되 모델 답변의 어조는 동일하게 유지합니다. 각 화면에서 ‘지금 넘겨도 되는 상태’를 선택하게 하고, 어떤 근거를 열었는지 관찰합니다. 이는 제품으로서의 판정 정확도 실험이며 별도 사용자 검증이 필요합니다.

**코드에서 찾기** [`desktop/renderer/app.js`](../../desktop/renderer/app.js) · [`desktop/renderer/local-workflow.js`](../../desktop/renderer/local-workflow.js) · [`desktop/renderer/local-final-report.js`](../../desktop/renderer/local-final-report.js) · [`desktop/renderer/local-conversations.js`](../../desktop/renderer/local-conversations.js) · [`desktop/renderer/local-view.js`](../../desktop/renderer/local-view.js) · [`desktop/tests/final-report-ui.test.cjs`](../../desktop/tests/final-report-ui.test.cjs) · [`desktop/tests/language-journey.test.cjs`](../../desktop/tests/language-journey.test.cjs)

## 16. Windows 패키징

**배포 구조** Electron의 앱 코드·화면 자산은 ASAR에, 고정 버전의 내장 Python과 제한된 backend 소스는 별도 엔진 리소스에 담깁니다. stage_windows.py는 Python 임베디드 아카이브를 검증하고 backend-files.json을 바탕으로 스테이지를 만듭니다. verify-engine-bundle.cjs는 번들 소스 해시를 검사합니다. QA 설치 후보와 서명용 배포 명령은 분리돼 있습니다.

**현재 증거** 공개 미서명 프리뷰의 설치 파일 해시는 Windows Sandbox에서 검증한 로컬 QA 후보와 일치합니다. 로컬 후보 새 설치·업데이트·재설치와 인터넷에서 내려받은 파일의 실행 대기 시간 초과 기록을 [배포 검증](PUBLIC_RELEASE_VALIDATION.md)에서 구분해 확인합니다.

**운영과 개발의 분리** 서명 검증과 설치 마법사 통과, 엔진 시작, 가입·설정, 실제 AI 작업 성공은 각각 검사해야 합니다. NSIS QA 설치 성공을 일반 사용자 환경, 관리형 Windows 정책, 광범위한 업데이트 보존, 프로덕션 배포 준비 완료로 확대 해석하지 않습니다.

**확인 과제** ① 소스 커밋과 트리 ② ASAR 및 내장 엔진 해시 ③ 설치 파일 해시·서명 ④ 설치·업그레이드 증거 ⑤ CLI 기능 시험을 다섯 줄로 정리하세요. 새 테스트는 운영 프로필이 아닌 격리된 곳에서 하세요.

**코드에서 찾기** [`desktop/package.json`](../../desktop/package.json) · [`desktop/tools/stage_windows.py`](../../desktop/tools/stage_windows.py) · [`desktop/tools/backend-files.json`](../../desktop/tools/backend-files.json) · [`desktop/tools/verify-engine-bundle.cjs`](../../desktop/tools/verify-engine-bundle.cjs) · [`desktop/tools/windows-release.cjs`](../../desktop/tools/windows-release.cjs) · [`docs/development/PUBLIC_RELEASE_VALIDATION.md`](../../docs/development/PUBLIC_RELEASE_VALIDATION.md)

## 17. 선택 기능과 개발 실험

**Company와 Harness** company, company_session, harness, supervisor의 운영 경로는 제품·단계·요구사항, 운영 세션, 결정적 Evidence/Gate, 인계·승인, worker·검증 도구를 담습니다. Python 코드 일부는 데스크톱에 재사용되지만 canonical 운영 세션인 _workspace/harness.db와 사용자 데스크톱 지식 DB는 별개입니다. 현재 이 작업본에서 Company bootstrap과 Harness status는 활성 운영 세션·스키마가 없다고 보고했습니다. 데스크톱의 정상 사용 여부와 같은 지표가 아닙니다.

**실험 및 중단 경로** CSV My Tools, GitHub PR 후속 검토, 개인용 자연어 도구 생성, 실험용 Agent SDK, Playground는 각각 별도 상태를 확인합니다. CSV 및 PR 화면이 빠져도 일부 기록·호환성 코드와 테스트가 남을 수 있습니다. Playground 파일 도구는 코드에서 fixture/QA 설정일 때만 열리는 경로입니다. SDK 제안 경로는 일반 Claude 대화의 CLI 실행 경로와 분리되며 현재 Windows 배포에서는 SDK 제외가 기록돼 있습니다.

**원격과 구성** Companion은 현재 로컬에서 만드는 읽기 전용 표시 자료의 경로가 있으며, 공개 모바일/원격 실행·페어링을 갖춘 서비스로 확대하지 않습니다. 웹사이트 repo는 현재 제품 소개와 릴리스 다운로드에 관련되고, 조직 단위 제어면이나 사용자 PC의 작업 실행 서버는 별도 범위입니다.

**확인 과제** 발견한 컴포넌트마다 ① 소스 존재 ② 번들 포함 ③ 일반 사용자 진입점 ④ 선택/실험 조건 ⑤ 실제 검증 범위를 한 줄로 표시하세요. 개발에서는 사용자가 볼 수 없는 코드까지 제공 기능 수에 더하지 않습니다.

**코드에서 찾기** [`docs/README.md`](../../docs/README.md) · [`company/ARCHITECTURE.md`](../../company/ARCHITECTURE.md) · [`company_session/store.py`](../../company_session/store.py) · [`docs/CANONICAL_EXECUTION_AUTHORITY.md`](../../docs/CANONICAL_EXECUTION_AUTHORITY.md) · [`desktop/main.cjs:17-19,142-143`](../../desktop/main.cjs#L17) · [`desktop/tools/backend-files.json`](../../desktop/tools/backend-files.json)

## 코드 따라가기와 로컬 실습

### 실습 A. 대화 보내기 | 버튼에서 Worker까지

**먼저 잡을 개념** 이벤트 핸들러, 비동기 호출, IPC, 입력 검증, 프로세스 간 메시지, 세션과 실행의 수명주기.

**1. Renderer** desktop/renderer/local.js의 send()에서 현재 대화와 초안을 읽고 sendReason()으로 보낼 수 있는 상태인지 확인합니다. localPending은 화면에서 처리 중인 요청을 표시합니다. local.session.send에는 sessionId, text, consent와 적용할 설정이 들어갑니다. 같은 초안이 그대로 있을 때에만 성공 후 비웁니다.

**2. Preload와 Main** preload.cjs의 aiSupervisor.invoke는 supervisor:invoke 채널을 통과합니다. main.cjs의 핸들러는 신뢰된 발신자 여부와 입력을 확인한 뒤 local.session.send를 localHost.send에 연결합니다. 화면에서 비활성화한 버튼만으로 실행 권한이 강제되는 구조라면 호스트 단계의 검사를 찾을 수 없을 것입니다. 이 프로젝트에는 별도 호스트 검사가 있습니다.

**3. LocalRuntime과 Worker** local-runtime.cjs의 send()에서 현재 실행·동의·텍스트·작업 범위를 확인하는 구간을 읽습니다. 내부 대화에는 별도의 새 runId가 생깁니다. 실제 Worker 시작 메시지에는 providerSessionId, cwd, text, permission이 들어갑니다. 받은 실행 이벤트에서 현재 세션과 실행에 해당하는 결과만 연결하는 지점을 찾아보세요.

**4. 상태가 화면으로 오는 길** Worker는 실행 이벤트를 보내고 LocalRuntime이 저장과 상태 발행을 맡습니다. Preload의 onLocal은 상태를 화면 쪽에 전달합니다. 클릭 직후 처리 중 표시, 호스트가 기록한 RUNNING, CLI의 마지막 응답, 검사 완료를 타임라인에 각각 적으세요.

```text
local.js send → aiSupervisor.invoke → supervisor:invoke
→ main.cjs localHost.send → LocalRuntime.send → Worker start
```

**실습** 승인이 거부된 경우, 정상 완료 후 같은 대화를 다시 보낸 경우, 다른 실행의 늦은 이벤트가 온 경우를 따로 그립니다. 각 경우에 내부 대화 ID, 제공자 세션 ID, runId 중 무엇이 유지되는지 비교합니다.

**코드에서 찾기** [`desktop/renderer/local.js:44,103`](../../desktop/renderer/local.js#L44) · [`desktop/preload.cjs`](../../desktop/preload.cjs) · [`desktop/main.cjs:98,99,169`](../../desktop/main.cjs#L98) · [`desktop/local-runtime.cjs:102,116,117,143`](../../desktop/local-runtime.cjs#L102) · [`desktop/tests/conversation-state.test.cjs`](../../desktop/tests/conversation-state.test.cjs)

### 실습 B. 데이터와 복구 | 저장된 상태, 실행 중 상태, 외부 상태

**기본 데이터 흐름** LocalRuntime의 init()은 local.state.read의 revision과 value를 읽습니다. persist()는 호출 당시 데이터를 복제해 Node 쓰기 체인에 넣습니다. Python 서비스에서 local.state.write를 찾아 JSON 제한과 스키마를 읽은 뒤, 기대 revision을 쓰기 트랜잭션에서 비교하는 지점을 확인합니다.

**동시 저장 예시** 두 실행 주체가 모두 revision 12를 읽었다고 가정합니다. A가 13으로 올린 뒤 B가 12를 갖고 쓰면 Python에서 LOCAL_STATE_CONFLICT가 발생합니다. Node는 저장 오류 상태를 기록하고 실행을 제한합니다. 저장 실패가 난 시점에 화면에 보이던 값과 디스크의 마지막 성공 값이 서로 다를 수 있습니다.

**재시작 때 분리할 값** 프로젝트·대화·계획처럼 디스크에서 읽을 수 있는 기록, 현재 프로세스와 연결된 Worker·타이머·재작업 허가, 그리고 Git·파일·CLI가 보유한 외부 상태를 따로 추적하세요. JSON에 어떤 실행 ID가 남아 있어도 외부 작업이 완료됐는지는 후속 확인이 필요합니다.

**코드 읽기 순서** Node의 persist()를 먼저 읽고 Python 핸들러와 SQLite 테이블을 확인합니다. 다음으로 init()과 복구 상태 갱신을 읽습니다. 마지막으로 독립 호스트 경로의 작업 연결 기록을 읽고 프로세스가 종료되기 전후에 어떤 기록이 유지되는지 확인합니다.

**실습** 로컬 fixture에서 ① 정상 저장 ② 동일 revision으로 두 번 쓰기 ③ 실행 중 상태가 저장된 뒤 재시작을 표로 정리합니다. 각 행에는 기대 revision, 반환 오류 또는 상태, 보존된 이전 값, 자동으로 재개할 수 있는지를 적습니다.

**읽고 나면** 트랜잭션은 SQLite 상태의 원자성을 설명하고, 작업 일지는 로컬 작업의 복구를 설명합니다. Provider에서 이미 요청을 받았는지 모르는 상황에는 별도 확인이 필요하다는 점을 코드와 함께 설명해 보세요.

**코드에서 찾기** [`desktop/local-runtime.cjs:35-43`](../../desktop/local-runtime.cjs#L35) · [`desktop_engine/service.py:322,483-489`](../../desktop_engine/service.py#L322) · [`desktop/operation-journal.cjs:30`](../../desktop/operation-journal.cjs#L30) · [`desktop/execution-service.cjs`](../../desktop/execution-service.cjs) · [`desktop/execution-connection.cjs`](../../desktop/execution-connection.cjs)

### 실습 C. 검사 판정 | 실패·미검사·오래된 근거를 직접 구분하기

**검사 입력** 사용자 기준, 검사 계약, 근거를 별도 객체로 읽습니다. 계약은 검사할 대상과 방법을 고정합니다. 근거에는 검사 ID와 sourceFingerprint 등이 들어갑니다. 화면에서 읽는 완료 기준 문구 자체는 파일의 현재 상태를 증명하지 않습니다.

**정상 흐름** file_contains 후보를 예로 들면, 지정 파일의 해시와 기대 문자열을 확인합니다. 현재 스냅샷과 근거 지문이 일치하고 필수 기준이 모두 PASS라면 판정은 PASS입니다. 명령 검사라면 종료 상태와 검사 전후 파일 상태도 함께 봅니다.

**실패 흐름** 실행한 현재 검사에서 기대 문자열이 없거나 지정 명령이 실패하면 FAIL 근거가 생길 수 있습니다. 기준을 검사에 연결하지 않았으면 사용자에게 미검사로 남습니다. 필수 검사가 빠진 전체 집계는 INCONCLUSIVE일 수 있어 개별 행과 전체 판정을 구분해야 합니다.

**오래된 근거** 해당 검사가 처음에는 PASS였어도 대상 지문이 바뀌면 Python assess()가 STALE로 분류할 수 있습니다. Renderer의 facts(), completionFacts()에서 최신 근거, 검사 연결과 화면 상태를 다시 확인하는 코드를 읽으세요.

**실습** answer.txt를 사용한 합성 fixture로 ① 현재 PASS ② 현재 FAIL ③ 연결 없음 ④ 검사 뒤 파일 변경을 만듭니다. 각 경우에 기준 ID, 근거 ID, 현재 지문, 화면 표시 값을 적고, 모델 답변을 모두 같은 성공 문장으로 고정해도 검사 판정은 달라짐을 설명해 보세요.

**테스트에서 확인할 것** 완료 기준에 연결된 현재 근거, 사용자 동작으로만 확인할 기준, 모순되는 변경 범위 결과, 모델 보고만으로 PASS를 생성할 수 없는 조건을 테스트 이름과 대조합니다.

**코드에서 찾기** [`supervisor/local_verification.py:33,75-89`](../../supervisor/local_verification.py#L33) · [`desktop/local-verification.cjs:49-74,139-142`](../../desktop/local-verification.cjs#L49) · [`desktop/renderer/local-final-report.js:44,60,78`](../../desktop/renderer/local-final-report.js#L44) · [`desktop/tests/final-report.test.cjs`](../../desktop/tests/final-report.test.cjs)

### 실습 D. 자동 재작업 | 실패 판정에서 실제 발송까지

**첫 단계** assessRepairLineage()는 현재 실패 근거를 요구합니다. 경로 검사는 해당 파일을, 명령 검사처럼 단일 경로로 좁혀지지 않는 경우는 작업 공간을 관련 범위로 잡습니다. 소스 실행별 전후 스냅샷이 완전하고 이어지는지, HEAD가 유지됐는지, 관련 변경이 목표 실행의 관측 구간과 일관되는지 확인합니다.

**보류 조건을 먼저 읽기** 간격이 없어야 연결됩니다. 이전 구간의 after와 다음 구간의 before가 어긋나면 INTERVAL_GAP입니다. 호스트 검사 자체가 관련 파일을 변경한 경우 HOST_CHECK_INTERVAL이 될 수 있고, 여러 실행 구간이 관련 경로를 바꿨으면 MIXED_OWNERS로 보류할 수 있습니다. 스냅샷은 변화가 관측된 구간을 알려줍니다.

**허가와 발송** ELIGIBLE 결과의 authorizesDispatch는 false입니다. 별도 조정 계층이 현재 승인과 추가 호출 조건을 확인한 뒤 RepairPermits에 일회성 허가를 발급합니다. 실제 Worker 시작 메시지의 봉인과 발송 직전 바인딩 확인을 따라가면, 승인된 조건과 실제 전달 사이에 어디서 중단될 수 있는지 찾을 수 있습니다.

**재시작** 발송 기록은 무슨 시도가 있었는지 설명합니다. 허가 자체는 해당 호스트 객체의 메모리에서만 유효합니다. 이전 기록을 그대로 읽은 새 프로세스에서 기존 허가를 사용할 수 있는지 테스트로 대조하세요.

**실습** 동일 실패 근거에 네 가지 상황을 대입합니다. ① 목표 작업만 관련 파일을 바꿈 ② 스냅샷 사이 외부 변경 ③ 다른 역할도 같은 파일을 변경 ④ 허가 발급 뒤 재시작. 사례마다 출처 판정, 추가 호출 조건, 최종 발송 여부를 각각 기록합니다.

**코드에서 찾기** [`desktop/local-repair-provenance.cjs:18,62`](../../desktop/local-repair-provenance.cjs#L18) · [`desktop/local-verification.cjs:93-134`](../../desktop/local-verification.cjs#L93) · [`desktop/local-runtime.cjs:116-117`](../../desktop/local-runtime.cjs#L116) · [`desktop/tests/local-repair-provenance.test.cjs`](../../desktop/tests/local-repair-provenance.test.cjs)

### 실습 E. 사용자 기능 하나를 고칠 때의 개발 순서

**예시 1 | 완료 기준 표시 개선** 화면 표현을 바꾸려면 local-final-report.js에서 사실을 만드는 함수와 Renderer의 출력 경로를 구분합니다. PASS와 미검사 사이의 결정 조건을 확인한 뒤 언어와 표현을 변경합니다. 연결된 검사가 실패 또는 STALE일 때도 기존 판정이 그대로 전달되는지 테스트합니다.

**예시 2 | 파일 저장 충돌 안내 개선** local-editor.cjs에서 열기와 저장 사이에 어떤 티켓·원본 지문·경로 검사가 있는지 확인합니다. 파일이 바뀌었을 때 호스트가 거부하는 이유를 먼저 읽고, 화면에서 현재 파일 다시 열기와 변경 비교가 이어지는지 확인합니다. 정상 저장 회귀도 같이 실행합니다.

**예시 3 | 지식 선택 표시 개선** 후보 선택, 실제 요청에 들어간 항목, 검증된 작업에서 나중에 기록한 항목의 상태를 함께 보면 어디에 라벨을 붙여야 할지 결정할 수 있습니다. local-brain.cjs의 confirm(), includedSession(), completed()와 Python 쪽 저장 경로를 따라갑니다.

**기능별 개발 절차** 재현 입력과 기대 결과 고정 → UI 액션과 호스트 처리점 추적 → 영향을 받는 데이터·권한 표시 → 좁은 단위 또는 통합 시험 → 필요할 경우 별도 프로필에서 데스크톱 화면 점검 → 파일 변경과 시험 로그 검토.

**리뷰할 때 먼저 볼 것** 기존 데이터를 열 수 있는가, 이전 승인이나 다른 프로젝트 정보가 새 요청에 연결되지 않는가, 실패·취소·사용 중 상태를 완료로 표시하지 않는가, 새 실행 경로에서 실제 Provider 호출 여부를 알 수 있는가.

**코드에서 찾기** [`desktop/renderer/local-final-report.js`](../../desktop/renderer/local-final-report.js) · [`desktop/local-editor.cjs:44-47`](../../desktop/local-editor.cjs#L44) · [`desktop/local-brain.cjs:14-18`](../../desktop/local-brain.cjs#L14) · [`desktop/tests/final-report-ui.test.cjs`](../../desktop/tests/final-report-ui.test.cjs) · [`desktop/tests/editor-native-integrity.test.cjs`](../../desktop/tests/editor-native-integrity.test.cjs)

### 실습 F. 개발 실습과 자가 점검

**1단계 | 실행 지도** 저장소 루트에서 HEAD를 확인하고 대화 보내기 버튼부터 Worker 메시지까지 연결합니다. 자바스크립트 모듈, 이벤트와 Promise, Python 함수, JSON이 처음이면 한 요청의 입력과 출력부터 읽으세요.

**2단계 | 권한과 저장** 승인 요청의 식별자와 사용자 응답이 결합되는 곳을 찾습니다. 복원 코드에서 저장된 대화와 새 실행을 구분하고, SQLite revision 충돌의 발생 조건을 설명합니다.

**3단계 | 검증과 예외** PASS·FAIL·미검사·STALE 표를 만들고 각각의 결정 함수와 테스트를 표시합니다. 변경 구간이 끊어졌을 때 자동 재작업과 결과 표시가 어떻게 달라지는지 확인합니다.

**4단계 | 기능을 끝까지 수정** 연습용 복제본에서 안내 문구나 결과 카드 한 가지부터 바꿉니다. 새 입력과 기존 입력에 대해 같은 호스트 판정이 유지되는지 봅니다. 영어·한국어, 좁은 창, 키보드 이동까지 확인하면 렌더링 변경의 효과를 분리해 관찰할 수 있습니다.

**기본 재현 명령** 저장소 루트에서 실행합니다. 테스트가 요구하는 Node와 Python 버전, 테스트 이름, 결과를 기록하세요. 합성 fixture는 사용자 프로젝트, 실제 계정, 기존 앱 프로필과 분리합니다.

```powershell
git rev-parse --short HEAD
git status --short --branch
node --test desktop/tests/final-report.test.cjs
node --test desktop/tests/local-repair-provenance.test.cjs
node --test desktop/tests/local-editor.test.cjs
python -m unittest tests.test_desktop_bundle -v
```

**완료 기준** 새 개발자에게 ‘대화 이어가기’, ‘검사에 실패했는데 자동 수정을 보내지 않은 이유’, ‘다른 편집기가 파일을 수정했을 때 저장이 거부된 이유’를 각각 실제 함수와 상태 값으로 설명할 수 있으면 핵심 경로를 이해한 것입니다.

**코드에서 찾기** [`desktop/README.md`](../../desktop/README.md) · [`desktop/tests/conversation-state.test.cjs`](../../desktop/tests/conversation-state.test.cjs) · [`desktop/tests/final-report.test.cjs`](../../desktop/tests/final-report.test.cjs) · [`desktop/tests/local-repair-provenance.test.cjs`](../../desktop/tests/local-repair-provenance.test.cjs) · [`desktop/tests/local-editor.test.cjs`](../../desktop/tests/local-editor.test.cjs) · [`tests/test_desktop_bundle.py`](../../tests/test_desktop_bundle.py)
