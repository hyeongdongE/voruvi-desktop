# ACP-0009 — 컴파일 캐시가 집행 코드를 가린다

**상태**: 사람 결정 대기. 에이전트가 적용하지 않는다.
**분류**: critical. 집행 프로세스 안에서 도는 코드를 바꿀 수 있는 자리다.

## 무엇이 문제인가 (전부 실측)

`harness/__pycache__/` 에 집행 코드의 컴파일 캐시가 있다:

    harness/__pycache__/policy.cpython-312.pyc
    harness/__pycache__/guard.cpython-312.pyc
    harness/__pycache__/gate.cpython-312.pyc
    harness/__pycache__/validate.cpython-312.pyc
    harness/__pycache__/fingerprint.cpython-312.pyc      (총 31개)

세 층 전부 이 자리를 보지 않는다:

    policy.is_constitution(...)                -> False
    promotion.trust_root_files(...) 에 포함     -> False
    guard.inspect("Write", 그 경로)             -> ALLOW
    guard.inspect("Bash", "cp ... 그 경로")      -> ALLOW

그런데 `.pyc` 는 소스를 **가린다.** 실측: 머리 16바이트(매직·플래그·mtime·크기)를
그대로 두고 몸통만 바꾼 `.pyc` 를 놓으면

    소스 파일 내용   VALUE = "GENUINE"
    파이썬이 들여온 값 VALUE = "POISONED"

`.claude/hooks/pre_tool_use.py` 가 `harness.guard` 를 들여오고 `guard` 가
`policy` 를 들여온다. 즉 이 캐시는 **집행 프로세스 안**이다. C3/C4 가 닫은
저장소 루트 stdlib 그림자와 같은 부류이며, 그때와 달리 아직 열려 있다.

## 왜 지금까지 안 보였나

`policy.TRUSTED_HARNESS_PATHS` 는 `harness/` 를 **파일 단위로** 열거한다.
디렉터리 규칙이 아니므로 `harness/__pycache__/` 는 어떤 규칙에도 걸리지 않는다.
반대로 `company/contracts/` 와 `.claude/hooks/` 는 디렉터리 규칙이라 그 밑
`__pycache__` 가 우연히 보호된다 — 실측: 그쪽 `.pyc` 쓰기는 DENY 다.
보호가 설계가 아니라 표기 방식의 부산물이었다.

## 고치는 방향 — ACP-0007 갈래 A 와 **함께** 가야 한다

    policy   harness/__pycache__/ 를 보호 목록에 넣는다  -> 쓰기가 막힌다 (예방)
    갈래 A   .pyc 를 스냅샷 범위에서 뺀다                 -> 오탐이 없다 (탐지)

갈래 A 없이 이 줄만 넣으면 캐시 31개가 신뢰 뿌리에 들어와 재컴파일마다
`trust_root` 가 손상으로 답한다. 예방은 이 패치가, 탐지 범위는 갈래 A 가 맡는다.

## 실측 (폐기 사본에서 갈래 A + 이 패치를 함께 적용)

    TRUSTED 항목            33 -> 34
    harness/__pycache__ 쓰기  ALLOW -> DENY (도구·셸 양쪽)
    신뢰 뿌리의 .pyc          0개
    새로 막힌 정상 명령        없음

## semantics

보호 대상 **집합**이 넓어진다. `semantics.ANCHORS` 는 건드리지 않으므로
"무엇이 semantic 변경인가" 의 정의는 그대로다. 부트스트랩·C1~C4 와 같은 범주다.

## 적용

    git apply --check evolution/proposals/ACP-0009-pycache-shadow.diff
    git apply         evolution/proposals/ACP-0009-pycache-shadow.diff

pre-image  policy.py    20dfcd75a563e764993fa5267b99040707bcd183685e7c8d1328c039ab18f5ef
pre-image  settings.json b582f1e88fb482fa938a0dd9576571974ab36929b9aa433506d275dad7857208

적용 뒤 기존 캐시 31개는 그대로 남아 있다 — 그 자리에 **새로 쓰는 것**이 막힐
뿐이다. 이미 있는 것을 지울지는 별개 판단이며 이 패치는 하지 않는다.
