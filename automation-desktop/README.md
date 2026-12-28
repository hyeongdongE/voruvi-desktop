# Voruvi Local · 1주차 개발 빌드

새 자동화 앱의 Windows x64 개발 미리보기다. 기존 Voruvi 설치본을 교체하지 않는다. 브랜치 기준은 [QA 47.9](https://github.com/hyeongdongE/voruvi-desktop/commit/157d251998112a13b3475705a78062c8f38aa9d1)다. Local의 자체 버전은 별도로 관리한다.

## 사용할 수 있는 기능

‘예제로 확인’을 누르거나 CSV를 1~8개 선택한다. 거래처·주문번호·주문행·금액 네 열이 필요하며 순서는 자유다. UTF-8, UTF-8 BOM과 CP949를 지원한다. 합산 1.5 MiB와 5,000행까지 읽는다. 금액은 통화와 단위가 같은 파일에 한해 사용한다. 정수부 최대 12자리, 소수부 최대 2자리이고 천 단위 쉼표·통화 기호·수식은 허용하지 않는다.

거래처·주문번호·주문행이 같은 모든 행을 보류한다. 주문번호는 선행 0을 보존한다. 금액을 읽을 수 없거나 필수 열이 다르면 부분 합계를 노출하지 않는다. 검토 위치는 제목을 포함한 CSV 레코드 순번이다. 검사 후 원본과 검사 결과를 별도 저장하지 않는다. XLSX, 결과 파일 작성, 모델 추천, 일정과 결제는 아직 제공하지 않는다.

## 기존 앱과의 경계

| 항목 | 기존 Voruvi | Voruvi Local |
|---|---|---|
| 앱 ID | local.ai-supervisor.desktop | com.voruvi.local.automation.dev |
| 실행 파일 | Voruvi.exe | Voruvi Local.exe |
| 사용자 데이터 | ai-supervisor-desktop | voruvi-local-automation |
| QA | 명시적 임시 프로필 | voruvi-local-automation-qa |
| 실행 | 기존 Electron·DesktopEngine·제공자 | 독립 Electron·내장 Python CSV 검사기 |
| 저장소 | 기존 사용자 지식·작업 DB | 업무 DB 이관 없음 |

프로필 경로는 단일 실행 잠금을 얻기 전에 지정한다. 부팅 시 기존 CLI 로그인, 저장소, 예약, 지식 DB를 탐색하지 않는다. main의 47.7과 설치본 47.8을 구분한다. 47.9 QA의 개인 업무·Office 검사 코드는 후속 이식 대상이다. 이 빌드에는 원래 제공자 프로그램, 파일 쓰기 API, 팀 워크플로를 포함하지 않는다. 기존 로고와 배포판의 CPython 버전·해시를 활용한다.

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
python -B -m unittest tests.test_automation_week1 tests.test_tool_factory tests.test_desktop_artifacts tests.test_desktop_personal_workspace
node --test automation-desktop/tests/isolated.test.cjs desktop/tests/artifact-check.test.cjs desktop/tests/personal-workspace.test.cjs desktop/tests/team-room.test.cjs
node automation-desktop/tools/acceptance.cjs
~~~

기존 앱의 재시작도 확인하려면 마지막 명령의 인자로 기존 Voruvi.exe의 절대 경로를 전달한다. 기존 앱에 임시 user-data-dir만 사용하고 설정을 읽어 비교한다. 새 앱에서는 네이티브 파일 선택 응답만 합성 경로로 대체하고 실제 IPC, 파일 읽기, Python 계산과 화면 출력을 검사한다. 한글 파일명과 임시 Git 원격 저장소를 만들 수 있는 로컬 테스트 경로가 필요하다. 개인 프로젝트와 실제 고객 자료를 사용하지 않는다.

## 1주차 관측 결과

- 30세트 중 정상 12, 형식 차단 6, 중복 보류 6, 금액 차단 6. 상태와 총액·후보액·보류액이 기준표와 일치했다.
- 기존 ToolFactory의 CSV 미리보기는 중복 5건에서 같은 행을 합치고 1건은 키 충돌로 차단했다. 금액 오류 4건은 일반 열로 미리보기를 허용했다. 기존 계약은 범용 CSV 병합이므로 매출표 전용 금액 정책을 새 검사기로 분리했다.
- 개발 PC에서 Python 46건과 Node 15건이 통과했다. 47.8 설치본의 별도 임시 프로필 재시작 및 새 앱 QA 프로필 재시작을 확인했다. 기존 실행 파일, app.asar, 사용자 지식 DB, identity.json의 해시가 검사 전후 동일했다. 실제 사용자 프로필로 업무를 재실행하지 않았다.
- 기존 Company 세션과 Harness DB는 복제 시 초기화되지 않은 상태였다. 이번 실행 결과는 해당 운영 게이트의 통과를 의미하지 않는다.
