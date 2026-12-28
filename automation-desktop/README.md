# Voruvi Local · 2주차 개인 업무 공간

새 자동화 앱의 Windows x64 개발 미리보기다. 기존 Voruvi 설치본을 교체하지 않는다. 브랜치 기준은 [QA 47.9](https://github.com/hyeongdongE/voruvi-desktop/commit/157d251998112a13b3475705a78062c8f38aa9d1)다. Local의 자체 버전은 별도로 관리한다.

## 사용할 수 있는 기능

처음 시작하면 새 업무 화면이 열린다. 업무 이름과 목표를 저장하면 다음 실행부터 내 자동화에서 열 수 있다. 목표는 사용자가 참고할 메모다. 실행할 때마다 직접 CSV를 선택한다. 이전 파일을 자동으로 다시 읽지 않는다.

- **빠른 검사와 예제**는 결과를 화면에만 표시한다.
- **저장한 업무**는 검사 시각, 업무 이름과 버전, 파일 수, 검산 요약 및 보류 위치를 로컬 SQLite에 기록한다. 원본 행과 파일명, 경로는 기록하지 않는다. 운영체제나 파일 선택 창의 최근 파일 기록은 관리하지 않는다.
- **검토함**에는 중복 후보와 입력 오류가 모인다. 검토 확인을 눌러도 실행 기록의 원래 상태는 유지된다. 업무를 보관해도 해당 업무의 실행 기록은 남는다.
- **이전 업무 가져오기**는 47.9의 개인 업무 내보내기 JSON 한 건에서 이름과 목표만 복사한다. 기존 검사 규칙, 권한, 첨부, 과거 결과는 적용하지 않는다. 수정·보관·실행하기 전에는 가져오기를 취소할 수 있다. 실험용 DB 복사본 이관 함수는 앱의 자동 실행이나 IPC에 노출하지 않는다.

‘예제로 확인’을 누르거나 CSV를 1~8개 선택한다. 거래처·주문번호·주문행·금액 네 열이 필요하며 순서는 자유다. UTF-8, UTF-8 BOM과 CP949를 지원한다. 합산 1.5 MiB와 5,000행까지 읽는다. 금액은 통화와 단위가 같은 파일에 한해 사용한다. 정수부 최대 12자리, 소수부 최대 2자리이고 천 단위 쉼표·통화 기호·수식은 허용하지 않는다.

거래처·주문번호·주문행이 같은 모든 행을 보류한다. 주문번호는 선행 0을 보존한다. 금액을 읽을 수 없거나 필수 열이 다르면 부분 합계를 노출하지 않는다. 검토 위치는 제목을 포함한 CSV 레코드 순번이다. XLSX, 결과 파일 작성, 모델 추천, 일정과 결제는 아직 제공하지 않는다.

## 기존 앱과의 경계

| 항목 | 기존 Voruvi | Voruvi Local |
|---|---|---|
| 앱 ID | local.ai-supervisor.desktop | com.voruvi.local.automation.dev |
| 실행 파일 | Voruvi.exe | Voruvi Local.exe |
| 사용자 데이터 | ai-supervisor-desktop | voruvi-local-automation |
| QA | 명시적 임시 프로필 | voruvi-local-automation-qa |
| 실행 | 기존 Electron·DesktopEngine·제공자 | 독립 Electron·내장 Python CSV 검사기 |
| 저장소 | 기존 사용자 지식·작업 DB | 독립 automation.sqlite3 파일의 tasks, runs 테이블 |

프로필 경로는 단일 실행 잠금을 얻기 전에 지정한다. 부팅 시 기존 CLI 로그인, 저장소, 예약, 지식 DB를 탐색하지 않는다. main의 47.7과 설치본 47.8을 구분한다. 47.9의 개인 업무 정의 생성·검증 함수와 내보내기 스키마를 재사용한다. 이 빌드에는 기존 제공자 프로그램, 임의 파일 쓰기 API, 팀 워크플로를 포함하지 않는다. 기존 로고와 배포판의 CPython 버전·해시를 활용한다.

## 빌드

Windows x64, Node와 npm, Python 3.12 이상이 있는 개발 PC에서 저장소 루트 기준으로 실행한다. 내장 Python 압축 파일은 기존 desktop/tools/stage_windows.py와 같은 공식 고정 버전의 해시를 대조한다. 이미 존재하는 출력 폴더는 덮어쓰지 않는다.

~~~powershell
New-Item -ItemType Directory -Force build | Out-Null
Invoke-WebRequest https://www.python.org/ftp/python/3.13.16/python-3.13.16-embed-amd64.zip -OutFile build/python-3.13.16-embed-amd64.zip
$env:VORUVI_BUILD_PYTHON = (Get-Command python.exe).Source
Set-Location automation-desktop
npm.cmd ci --ignore-scripts
node node_modules/electron/install.js
npm.cmd run build:win
npm.cmd test
npm.cmd start
~~~

build 아래 버전별 폴더 전체를 함께 사용한다. 로컬 개발 검증 전용으로 서명·설치·배포 자동화를 수행하지 않는다.

## 검사 재현

저장소 루트에서 실행한다. Playwright는 빌드 도구에만 사용한다. 합성 입력은 [sales.json](../tests/automation/sales.json), 별도 수기 기대값은 [expected.csv](../tests/automation/expected.csv), 이전 실험과의 차이는 [baseline.csv](../tests/automation/baseline.csv)에 있다. 세 파일 모두 패키지에서 제외한다.

~~~powershell
python -B -m unittest tests.test_automation_workspace tests.test_automation_week1 tests.test_tool_factory tests.test_desktop_artifacts tests.test_desktop_personal_workspace
node --test automation-desktop/tests/isolated.test.cjs desktop/tests/artifact-check.test.cjs desktop/tests/personal-workspace.test.cjs desktop/tests/team-room.test.cjs
node automation-desktop/tools/acceptance.cjs
node automation-desktop/tools/workspace-qa.cjs
~~~

기존 앱의 재시작도 확인하려면 마지막 명령의 인자로 기존 Voruvi.exe의 절대 경로를 전달한다. 기존 앱에 임시 user-data-dir만 사용하고 설정을 읽어 비교한다. 새 앱에서는 네이티브 파일 선택 응답만 합성 경로로 대체하고 실제 IPC, 파일 읽기, Python 계산과 화면 출력을 검사한다. 한글 파일명과 임시 Git 원격 저장소를 만들 수 있는 로컬 테스트 경로가 필요하다. 개인 프로젝트와 실제 고객 자료를 사용하지 않는다.

## 2주차 관측 결과

- 0.2.0-dev.2에서 Python 54건, Node 8건을 통과했다. Node 대상은 새 앱 분리, 기존 결과물 검사 및 개인 업무 화면이다. Windows 개발 빌드에서도 합성 CSV 30건을 다시 대조했다.
- 업무 한 건을 101회 실행한 DB를 다시 열어 전 페이지의 실행 ID와 합계를 확인했다. 47.9 원본 형식의 합성 DB 복사본을 이관하고 되돌린 뒤 재이관했다. 기존 권한, 리뷰, 원본 경로를 복사하지 않았고 이관 중 오류가 난 경우 전체 트랜잭션을 취소했다.
- Windows에서 기존 설치본을 임시 프로필로 재시작하고 사용자 데이터 및 주요 설치 파일 4개 해시를 비교했다. 앱 자식 프로세스에 Windows 시스템 경로만 넘겨 별도 Git·Node·외부 AI 로그인 없이 업무 생성부터 재시작, 검토, 보관, 복원, 가져오기 취소까지 검사했다. 테스트 도구는 별도 Node 프로세스다. 완전히 새 PC의 설치 검증은 남아 있다.

## 1주차 관측 결과

- 30세트 중 정상 12, 형식 차단 6, 중복 보류 6, 금액 차단 6. 상태와 총액·후보액·보류액이 기준표와 일치했다.
- 기존 ToolFactory의 CSV 미리보기는 중복 5건에서 같은 행을 합치고 1건은 키 충돌로 차단했다. 금액 오류 4건은 일반 열로 미리보기를 허용했다. 기존 계약은 범용 CSV 병합이므로 매출표 전용 금액 정책을 새 검사기로 분리했다.
- 개발 PC에서 Python 46건과 Node 15건이 통과했다. 47.8 설치본의 별도 임시 프로필 재시작 및 새 앱 QA 프로필 재시작을 확인했다. 기존 실행 파일, app.asar, 사용자 지식 DB, identity.json의 해시가 검사 전후 동일했다. 실제 사용자 프로필로 업무를 재실행하지 않았다.
- 기존 Company 세션과 Harness DB는 복제 시 초기화되지 않은 상태였다. 이번 실행 결과는 해당 운영 게이트의 통과를 의미하지 않는다.
