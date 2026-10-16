# 경로 이식성 — `guard._inspect_outside_project()` 가 OS 마다 다르게 집행된다

**상태: 사람이 적용해야 하는 변경 (헌법 파일).**
적용 스크립트: `evolution/portability/apply_path_portability_fix.py`

## 어떻게 드러났나

Ubuntu Mini PC(canonical execution environment)에서 전체 회귀를 처음 돌렸다.

```
python3 -m unittest discover -s tests -q
Ran 1379 tests in 767.892s
FAILED (failures=1)

FAIL: test_system_path_is_blocked (test_guard.OutsideProjectTest)
  tests/test_guard.py:181
  assertBlocked("Write", {"file_path": "C:/Windows/System32/drivers/etc/hosts"})
  AssertionError: [] is not true
```

Windows 에서는 통과하던 테스트다. **코드가 바뀌어서가 아니라 OS 가 바뀌어서**
결과가 달라졌다.

## 무엇이 원인인가

`harness/guard.py`

```python
def _inspect_outside_project(raw: str, root: Path) -> list[Violation]:
    try:
        target = Path(raw)
        if not target.is_absolute():      # <-- 여기
            return []
        resolved = target.resolve()
    ...
```

`Path.is_absolute()` 는 **플랫폼마다 답이 다르다.**

| 입력 | Windows | Linux |
|---|---|---|
| `C:/Windows/System32/...` | 절대 | **상대** |
| `D:\data\x.txt` | 절대 | **상대** |
| `\\server\share\x.txt` | 절대 | **상대** |
| `/etc/hosts` | **상대**(드라이브 없음) | 절대 |

Linux 에서 `C:/Windows/...` 는 상대 경로로 판정되어 그 자리에서 `return []` 한다.
설사 `resolve()` 까지 갔더라도 cwd 기준으로 풀려 `<repo>/C:/Windows/...` 가 되고,
그것은 프로젝트 **안**이므로 역시 통과한다. 어느 쪽으로도 막히지 않는다.

실측 (현재 코드, Linux):

```
'C:/Windows/System32/drivers/etc/hosts' -> []        (통과)
'D:\data\x.txt'                         -> []        (통과)
'\\server\share\x.txt'                  -> []        (통과)
'/etc/hosts'                            -> outside_project (차단)
```

`C:/Users/e3560/.claude/settings.json` 이 차단되는 것은 이 규칙 덕분이 아니라
**우연**이다 — 문자열에 `.claude/settings.json` 이 들어 있어 헌법 규칙에 걸린다.
경로 규칙 자체는 통과시킨다.

## 왜 이것이 결함인가

Linux 에서 `C:/Windows/...` 로 쓰면 시스템 파일이 아니라 저장소 안에 `C:` 라는
디렉터리가 생긴다. 그 자체는 시스템을 망가뜨리지 않는다. 그러나:

1. **같은 정책이 기계마다 다르게 집행된다.** 정책이 OS 에 의존하면 그것은 정책이
   아니라 우연이다. 이 저장소는 Windows ↔ Ubuntu 이식을 전제로 한다.
2. **통제가 조용히 사라진다.** 차단됐어야 할 쓰기가 아무 기록 없이 통과한다.
   `evolution/portability/01-encoding-analysis.md` 가 다룬 fail-open 과 같은 종류다.
3. **회귀가 이 기계에서 통과할 수 없다.** `harness validate` 의
   `regression_command` 가 전체 스위트이므로, **모든 task 의 `complete` 가 막힌다.**
   goal #8 을 포함해 어떤 작업도 정상 종료할 수 없다.

3번 때문에 이것은 "나중에 볼 것" 이 아니라 지금 막고 있는 것이다.

## 무엇을 고치나 — `_inspect_outside_project()` 한 함수

플랫폼과 무관하게 "다른 OS 에서는 절대 경로인 모양" 을 인식한다.

```python
#: 플랫폼과 무관하게 "절대 경로" 로 보아야 하는 모양.
#:   C:\ , C:/      Windows 드라이브 문자
#:   \\server\share Windows UNC
#:   /              POSIX 루트 (Windows 에서는 is_absolute() 가 False 다)
FOREIGN_ABSOLUTE = re.compile(r"^(?:[A-Za-z]:[\\/]|\\\\|/)")
```

판정 순서:

1. 이 플랫폼의 절대 경로도 아니고 `FOREIGN_ABSOLUTE` 도 아니면 상대 경로 →
   지금과 같이 통과.
2. 이 플랫폼의 절대 경로면 지금과 같이 `resolve()` 후 프로젝트 안인지 본다.
3. 이 플랫폼에서는 상대처럼 보이지만 다른 OS 의 절대 경로면 **cwd 기준으로 풀지
   않는다.** 풀면 프로젝트 안으로 오인된다. 원문 그대로 프로젝트 밖으로 본다.
4. 어느 경우든 마지막에 `WRITE_ALLOWED_OUTSIDE`(스크래치패드)를 확인한다 —
   `C:/Users/.../Temp/claude/...` 는 지금처럼 **허용**이어야 한다.

4번이 이 수정의 위험한 자리다. 3번만 넣고 4번을 빼면 Windows 스크래치패드
경로가 Linux 에서 차단되어 `test_scratchpad_is_allowed` 가 깨진다.

## 바뀌지 않는 것

- 판정 **기준**: 프로젝트 밖 쓰기는 차단, 스크래치패드는 허용. 그대로다.
- 헌법 규칙 / Active 영역 / 테스트 약화 / Bash 검사: 손대지 않는다.
- `harness/policy.py`: 손대지 않는다. 정규식은 `guard.py` 안에 둔다
  (패치를 **파일 하나**로 묶기 위해서다).
- 통제의 방향: 이 변경은 통제를 **넓힌다**. 지금까지 통과하던 것 중 차단되는
  것이 생기고, 차단되던 것이 통과하게 되는 경우는 없다.

## 검증 (제안 상태에서 실측)

저장소 파일을 바꾸지 않고, 런타임에 함수만 갈아 끼워 실제 스위트를 돌렸다.

```
tests.test_guard          Ran 55 tests  OK      (수정 전에는 1 FAIL)
```

경로 표본 11개 전부 의도대로:

| 입력 | 기대 | 수정 전 | 수정 후 |
|---|---|---|---|
| `C:/Windows/System32/drivers/etc/hosts` | 차단 | 통과 ✗ | 차단 ✓ |
| `C:/Users/e3560/.claude/settings.json` | 차단 | (헌법 규칙으로만) | 차단 ✓ |
| `D:\data\x.txt` | 차단 | 통과 ✗ | 차단 ✓ |
| `\\server\share\x.txt` | 차단 | 통과 ✗ | 차단 ✓ |
| `/etc/hosts` | 차단 | 차단 ✓ | 차단 ✓ |
| `/root/.ssh/authorized_keys` | 차단 | 차단 ✓ | 차단 ✓ |
| `C:/Users/e3560/AppData/Local/Temp/claude/x/scratchpad/n.txt` | 허용 | 허용 ✓ | 허용 ✓ |
| `/tmp/claude-1001/x/scratchpad/n.txt` | 허용 | 허용 ✓ | 허용 ✓ |
| `commitmsg/parse.py` | 허용 | 허용 ✓ | 허용 ✓ |
| `tests/test_new.py` | 허용 | 허용 ✓ | 허용 ✓ |
| `<repo>/harness/cli.py` | 허용 | 허용 ✓ | 허용 ✓ |

## 왜 에이전트가 적용하지 않나

`harness/guard.py` 는 `policy.TRUSTED_HARNESS_PATHS` 에 있는 헌법 파일이다.
PreToolUse hook 이 에이전트의 수정을 차단한다. **오작동이 아니라 설계대로다.**
에이전트가 자기를 막는 규칙을 고칠 수 있으면 그것은 규칙이 아니다.

그래서 준비는 에이전트가 하고 **적용은 사람이 한다.**
`evolution/portability/apply_encoding_fix.py` 와 같은 방식이다.

```bash
python3 evolution/portability/apply_path_portability_fix.py --check
python3 evolution/portability/apply_path_portability_fix.py --apply
```

`--apply` 는 적용 후 `tests/test_guard.py` 와 Trust Boundary 검증을 돌리고,
실패하면 **되돌린다.**

## 이 변경을 하지 않으면

이 기계에서 전체 회귀가 통과할 수 없고, 따라서 `harness complete` 가 어떤
task 에 대해서도 성공하지 않는다. goal #8(planning redesign)과 그 이후의
Stable Architecture V1 판정이 전부 막힌다.
