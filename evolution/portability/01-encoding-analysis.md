# Windows 인코딩 이식성 — 원인 분석과 수정

`PYTHONUTF8` 없이 동작하게 만든다. 환경변수에 기대는 것은 이식성이 아니다.

## 1. 증상

새 PC Migration Validation 에서 `set PYTHONUTF8=1` 환경은 479 tests PASS,
`verify.py` 41/41 이었다. 환경변수를 빼면 아래가 깨졌다.

```
UnicodeEncodeError: 'cp949' codec can't encode character '—'
```

## 2. 재현 (실측)

Python 3.10.11 / Windows 11 / 기본 CP949, `PYTHONUTF8` 미설정.

```
$ python -c "import sys; print(sys.stdout.encoding, sys.stdout.errors)"
cp949 surrogateescape          # 파이프일 때. 콘솔이면 strict
$ python -c "import sys; print(sys.stderr.encoding, sys.stderr.errors)"
cp949 backslashreplace
```

여기서 이미 답이 절반 나온다. **stderr 는 CPython 이 처음부터
`backslashreplace` 로 열어 준다. 터지는 것은 stdout 뿐이다.**
(`surrogateescape` 는 짝 없는 서로게이트만 통과시킬 뿐, U+2014 는 그대로 막는다.)

| # | 실행 | 결과 |
|---|---|---|
| 1 | `echo {...} \| python .claude/hooks/pre_tool_use.py` | **exit 1**, 깨진 JSON |
| 2 | `python -m harness board` | **크래시** |
| 3 | `python evolution/hardening/verify.py` | **크래시**, 41건 중 0건 실행 |
| 4 | `python -m unittest discover -s tests -q` | 479 중 **2 FAIL** |

2번 실측 출력:

```
UnicodeEncodeError: 'cp949' codec can't encode character '—'
  File "harness\cli.py", line 507, in cmd_board
    print(f"\n다음: task #{nxt['id']} — {states.NEXT_ACTION[...]}")
```

## 3. 원인

Windows 의 기본 텍스트 인코딩은 UTF-8 이 아니라 ANSI 코드페이지다
(한국어 Windows = cp949). 이 코드베이스의 산문은 U+2014(EM DASH)를 즐겨 쓰고,
**cp949 에는 U+2014 가 없다.** 소스 파일 32개에 들어 있다. 같은 부류로
U+2550 `═` 도 두 파일에 있고 역시 cp949 밖이다.

소스 안에 있는 것 자체는 문제가 아니다. Python 3 는 로케일과 무관하게 소스를
UTF-8 로 읽는다. 문제는 **그 문자열이 stdout 인코더를 통과할 때** 뿐이다.

### 3.1 왜 훅이 가장 위험한가

```python
# .claude/hooks/pre_tool_use.py (수정 전)
json.dump({...}, sys.stdout, ensure_ascii=False)
```

`json.dump(fp)` 는 조각으로 흘려 쓴다. 예외는 사유 문자열을 만나는 중간에
난다. 그래서 stdout 에는 **이미 나간 앞부분이 남는다.**

```
{"hookSpecificOutput": {"hookEventName": "PreToolUse", "permissionDecision":
 "deny", "permissionDecisionReason": ← 여기서 끊기고 exit 1
```

Claude Code 입장에서 이것은 파싱 불가 + 비정상 종료다. **차단 판정이 사라진다.**
guard 는 정확히 위반을 잡아냈는데 전달 계층에서 증발한다.
fail-closed 로 설계한 통제가 인코딩 하나로 **fail-open** 이 된 것이다.
CP949 PC 에서만, 조용히.

### 3.2 왜 기존 스위트가 못 잡았나

`tests/test_guard.py::HookScriptTest` 는 훅을 진짜 서브프로세스로 돌리므로 이
2건은 잡았다. 하지만 CLI 테스트는 출력을 `io.StringIO` 로 받는다.

```python
with contextlib.redirect_stdout(self.out):   # self.out = io.StringIO()
    return cli.main(list(argv))
```

**StringIO 에는 인코더가 없다.** 어떤 문자든 통과한다. 그래서 `board` 가
CP949 에서 죽는데도 스위트는 초록불이었다. 인코딩 버그는 진짜 인코더가 붙은
스트림에서만 드러난다 — 새 회귀 테스트가 서브프로세스 + `PYTHONIOENCODING`
을 쓰는 이유다.

## 4. 수정 원칙

출력의 성격에 따라 다르게 다룬다. 하나의 규칙으로 뭉개면 둘 다 나빠진다.

| 출력 | 방법 | 이유 |
|---|---|---|
| **machine-readable JSON** | `ensure_ascii=True` | 순수 ASCII 라서 어떤 인코딩에서도 **같은 바이트**. 이스케이프는 수신 측 파서가 원문으로 정확히 복원 → 손실 0 |
| **사람이 읽는 콘솔 출력** | 인코딩 유지 + `errors="backslashreplace"` | cp949 콘솔에서 한글은 한글 그대로 보인다. UTF-8 로 갈아 끼우면 코드페이지 949 인 CMD 에서 한글이 전부 깨진다 |

stderr 는 이미 `backslashreplace` 이므로 손대지 않는다. `stop.py` /
`post_tool_use.py` 는 수정할 것이 없다 — **필요 없는 곳은 건드리지 않는다.**

## 5. 변경 목록

| 파일 | 변경 | 누가 적용 |
|---|---|---|
| `.claude/hooks/pre_tool_use.py` | `deny()` : `json.dumps(ensure_ascii=True)` 후 단일 write | **사람** (헌법 파일) |
| `harness/cli.py` | `relax_encoding_errors()` 추가 + `main()` 진입점 호출, stdout JSON 2곳 `ensure_ascii=True` | 에이전트 |
| `evolution/hardening/verify.py` | 배너 전에 `relax_encoding_errors()` | 에이전트 |
| `tests/test_encoding.py` | 회귀 테스트 15건 (신규) | 에이전트 |

### 바뀌지 않는 것

- **C1~C6 정책**: `harness/policy.py`, `harness/guard.py` 를 건드리지 않는다.
- **Guard 완화 없음**: 판정 로직·경로·카테고리 전부 그대로. `verify.py` 41/41.
- **deny reason 손실 없음**: 파싱 후 문자열이 `guard.deny_reason()` 결과와
  **바이트 단위로 동일**함을 테스트가 확인한다.
- **출력 스키마**: `hookSpecificOutput` 세 필드 그대로, exit 0 그대로.
- **Trust Boundary**: 훅 수정은 여전히 에이전트가 못 한다. 보호를 풀지 않았다.

## 6. 적용 (사람이 실행)

`.claude/hooks/` 는 헌법 파일이다. Permissions deny 규칙과 PreToolUse 훅 자신이
에이전트의 수정을 막는다. 그래서 이전 Hardening 과 같은 방식으로,
**준비는 에이전트 / 적용은 사람**이다.

```bash
python evolution/portability/apply_encoding_fix.py --check   # 읽기 전용
python evolution/portability/apply_encoding_fix.py --apply   # 사람이 직접
```

`--apply` 는 앵커를 내용으로 찾고, 백업을 남기고, 적용 후 회귀 테스트와
Trust Boundary 검증을 돌린다. 하나라도 실패하면 **되돌린다.**

## 7. 적용 후 검증 (PYTHONUTF8 없는 새 CMD)

```bat
set PYTHONUTF8=
python -m unittest discover -s tests -q
python evolution/hardening/verify.py
```

기대: 494 tests OK / skip 0, `VERIFIED — 전부 기대대로 (41건)`.

## 7-1. 1차 적용 실패 — 검사가 산문을 코드로 오인했다

첫 `--apply` 는 15건 중 1건 실패로 자동 rollback 됐다. 실패한 것은
`test_no_hook_serializes_non_ascii_json` 이고, 원인은 **패치가 아니라 검사**였다.

당시 검사는 문자열 검색이었다.

```python
self.assertFalse("ensure_ascii=False" in source, ...)
```

그런데 패치된 `deny()` 의 docstring 이 "왜 예전 방식이 실패했나" 를 설명하면서
그 토큰을 그대로 적고 있었다. 호출은 이미 `ensure_ascii=True` 인데
**설명문 때문에** 검사가 걸린 것이다.

구문 트리로 실측한 결과 (`ast`):

| 대상 | 실제 호출 인자 | 문자열 검색 결과 |
|---|---|---|
| 패치 전 훅 | `json.dump(..., ensure_ascii=False)` (line 35) | line 44 |
| 패치 후 내용 | `json.dumps(..., ensure_ascii=True)` (line 52) | **line 39 (docstring)** |

훅 전체에서 JSON 출력 경로는 `deny()` **하나뿐**이다. `json.loads`(line 59)는
입력 파싱이고, `print()` 도 allow 응답 JSON 도 없다 — 통과는 무출력이다.
즉 **다른 직렬화 경로가 남아 있던 것이 아니다.** 패치는 처음부터 완전했다.

### 고친 방식

문자열 검색을 버리고 구문 트리로 본다. **커버리지는 줄지 않고 늘어난다.**

- `json.dump` / `json.dumps` **호출**을 찾아 `ensure_ascii` 인자를 본다.
  넘긴다면 리터럴 `True` 여야 하고, `**opts` 로 감추면 통과시키지 않는다.
- 훅에서 `json.dump(fp)` 사용 자체를 금지한다 (부분 출력 위험).
- `deny()` 의 모양을 확인한다: `json.dumps` 1회 + `sys.stdout.write` 1회.

문자열 검색이 놓치던 `ensure_ascii = False`(공백), `**opts` 우회도 이제 걸린다.
실패 메시지도 파일 전체 대신 `pre_tool_use.py:35` 처럼 정확한 줄을 짚는다.

검증: 같은 검사를 패치 전 훅에 돌리면 3건 전부 실패하고(회귀 탐지 유지),
패치 후 내용에 돌리면 3건 전부 통과한다(오탐 제거).

## 8. 회귀 방지

`tests/test_encoding.py` 가 스위트에 남는다.

- 훅 deny 출력을 `ascii` / `cp949` / `cp437` / `latin-1` / `utf-8` 5개
  인코딩에서 서브프로세스로 실행하고, **바이트가 전부 동일**한지 본다.
- 파싱한 사유가 `guard.deny_reason()` 원문과 같은지 본다 (손실 0).
- 훅의 직렬화 호출이 ASCII 를 보장하지 못하면 구문 트리 검사가 실패한다.
- `harness board` 를 임시 저장소에서 cp949 stdout 으로 끝까지 돌린다.
- `verify.py` 가 cp949 에서 41건을 **다 돌았는지** 센다 (배너에서 죽으면 0건).

cp949 코덱은 CPython 기본 포함이라 Linux / macOS 에서도 같은 검사가 돈다.
