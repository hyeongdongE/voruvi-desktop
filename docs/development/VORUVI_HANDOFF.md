# Voruvi 개발 인수인계

2026년 12월 3일 기준. 새 PC에서는 데스크톱 소스 저장소의 기본 브랜치
`main`을 받아 시작합니다.

## 1. 새 PC에서 이어가기

Git을 설치한 뒤 이 비공개 저장소에 접근할 수 있는 GitHub 계정으로 인증합니다.
VS Code 또는 Codex에서 복제한 폴더를 엽니다.

```powershell
git clone https://github.com/hyeongdongE/voruvi-desktop.git
Set-Location voruvi-desktop
git status --short --branch
git log -1 --oneline
git show-ref --tags windows-qa-0.4.1-beta.47.7
```

설치본과 같은 소스 기준을 찾을 때는 `git rev-list -n 1 windows-qa-0.4.1-beta.47.7`을
실행합니다. 태그가 가리키는 커밋은 `6de5113654667556dbadef6a016cb77d1e446168`입니다.
최신 `main`에는 이 이후의 문서·개발 변경이 들어갈 수 있습니다.

| 필요 | 시작 위치 |
| --- | --- |
| 앱만 설치해 사용 | [공개 Windows 프리뷰](https://github.com/hyeongdongE/voruvi-downloads/releases/tag/v0.4.1-beta.47.7)의 `Voruvi-Setup.exe`, [첫 사용 안내](../../desktop/README.md#first-use) |
| 기능 추가·오류 수정 | [구현 가이드](VORUVI_IMPLEMENTATION_GUIDE.md), [저장소 개발 지침](../../AGENTS.md), [Desktop 테스트](../../desktop/README.md#tests) |
| 새 Windows 빌드 | [별도 스테이지 및 패키징](../../desktop/README.md#windows-staging-and-packaging), [QA·서명 기록](PUBLIC_RELEASE_VALIDATION.md) |
| 웹사이트 수정 | [별도 비공개 웹사이트 저장소](https://github.com/hyeongdongE/voruvi-website), [서비스 사이트](https://www.voruvi.com/) |

공식 Codex 또는 Claude Code는 새 PC에 설치하고 해당 도구에서 직접 로그인합니다.
실제 작업에 필요한 Git이나 프로젝트별 검사·빌드 도구도 설치합니다.
설치된 앱은 내장 Python을 사용하며, 소스 개발 환경은
[README의 개발 검사 안내](../../README.md#development-checks)를 따릅니다.
프로젝트를 다시 지정할 때는 새 경로와 실행 범위를 확인합니다.

## 2. 현재 제품과 개발 기준

Voruvi는 사용자가 설치한 공식 AI CLI를 프로젝트 작업 공간에서 실행하고,
대화와 파일 변경, 실제 검사 결과, 다음 작업에 쓸 지식을 연결하는 Windows
데스크톱 앱입니다. 개인 기능은 무료이고 제공자 계정·구독·사용량 조건은
사용자와 제공자 사이에 적용됩니다. UI는 영어가 기본이고 한국어를 선택할 수 있습니다.

- **대화와 AI 팀** — 동일 대화에서 이어가기, 실행 진행, 제한된 역할 구성과 인계,
  프로젝트 범위와 요청별 권한, 필요한 도구 승인.
- **파일 및 검사** — 현재 변경과 로컬 Git 기록 확인, 제한된 텍스트 편집과 충돌 비교,
  승인된 검사의 실행·중단·출력 확인. 완료 기준에 연결된 검사 결과와 근거를
  최종 답변에서 확인하며 연결이 없는 기준은 미검사로 표시합니다.
- **실패와 복구** — 실행·소스·검사 근거를 대조해 확인 상태를 계산하고, 별도 동의와
  예산·현재 입력이 유효한 팀 작업에서만 제한된 재작업을 검토합니다. 실행·저장
  상태가 불확실할 때는 추가 발송을 제한합니다.
- **재사용** — 프로젝트 지식 선택과 포함 기록, 선택형 Obsidian 연결,
  검증된 반복 요청과 제한된 예약, 선택형 독립 실행 호스트.

CSV 도구함과 GitHub PR 후속 화면은 현재 제품에서 숨겼으며 기존 로컬 데이터를
보존합니다. Personal Software·Tool Factory, Company/Harness, 모바일·원격
개발 경로는 각각 [현재 준비 상태](CURRENT_READINESS.md)의 범위를 따릅니다.
팀·기업용 관리·과금은 향후 검증 과제입니다.

## 3. 검증 근거와 다음 작업

| 확인한 범위 | 결과 및 한계 |
| --- | --- |
| 설치본과 소스 기준 | 설치된 `app.asar`와 47.7 패키지의 SHA-256이 일치하고, 운영 사이트에서 로그인 없이 받은 `Voruvi-Setup.exe`도 QA 설치 파일과 일치 |
| Windows 설치·업데이트 | 별도 Windows Sandbox의 로컬 QA 파일로 새 설치·47.6에서 업데이트·재설치 통과. 업데이트 후 대화·프로젝트 지식·수동 승인 범위 보존을 확인. 인터넷 영역 표시가 있는 47.7의 설치는 미검증 |
| 소스 회귀 | 47.7 준비 중 Desktop 1,236건에서 1,235건 통과 및 로고 크기 1건 실패. 로고 크기를 수정한 뒤 해당 실패를 포함한 관련 16건 통과. 최종 소스 전체 재검사는 미수행. 이전 버전의 Python 검증은 [배포 기록](PUBLIC_RELEASE_VALIDATION.md) 참조 |
| 실제 AI | 이전 승인 범위에서 합성 한 파일 편집·검사·재시작 뒤 동일 세션 이어가기를 Codex와 Claude Code 각각 확인. 실제 AI 자동 재작업·다양한 프로젝트·비용 비교는 열린 검증 |

이어갈 우선순위는 인터넷 영역 표시가 있는 다운로드의 Windows 설치와 게시자 서명 검증,
새 사용자 첫 작업의 실제 관찰, 실제 CLI·작업 유형별 수용 검사, 완료 판정과
재작업에서 사람이 개입하는 정도의 비교입니다. 테스트 결과가 나오면 소스
커밋·운영체제·패키지 해시·명령·통과/실패/미실행 범위를 함께 기록합니다.

## 4. Git에 들어가는 것과 별도로 가져올 것

- **이 저장소에서 받는 것** — 현재 관리되는 데스크톱 소스, 커밋 이력, 개발 지침,
  상태 요약, 구현 가이드, 테스트 코드와 선별된 검증 문서.
- **계정 또는 별도 사본이 필요한 것** — Codex 채팅 내역, 각 AI 도구의 인증,
  로컬 Voruvi 대화·승인·지식·설정, Git에 올리지 않은 작업, 다른 프로젝트,
  원본 영상·문서·설치 아카이브. 이 데이터가 필요한 경우 개별 폴더 범위를 확인해
  사용자 전용 저장소나 신뢰할 수 있는 외장 드라이브로 옮깁니다.
- **기존 작업 위치** — 이전 `C:/Dev/AI-Supervisor`는 `gui/windows-start`의
  `04a5c43`에서 작업 중인 별도 작업본입니다. 웹사이트의 기존 로컬 수정도 별도입니다.
  새 PC의 제품 개발은 원격 `main`에서 시작하고, 예전 작업본에서 이어갈 변경은
  원본에서 확인해 필요한 파일만 선별합니다.

이 소스 체크아웃에서 Company/Harness는 활성 운영 세션·목표가 없는 상태로
보고됩니다. 운영 기록의 이전이나 활성화는 [소스 이력 및 운영 경계](../../SNAPSHOT_NOTICE.md)를 따릅니다.
