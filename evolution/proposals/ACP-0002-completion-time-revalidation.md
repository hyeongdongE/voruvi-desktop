# ACP-0002 — 완료 시점 test 재검증(C안) + `test run --command` Trust 결함

> **상태: 두 변경 모두 적용됨 (2026-08-21). 아래 §1~§10 은 적용 전에 쓰인
> 제안이며 기록으로 그대로 남긴다.**
>
> 처음 머리말은 `상태: 사람 검토 대기. 적용하지 않았다. harness/** 는 한 줄도
> 바꾸지 않았다.` 였다. 그 문장은 **더 이상 사실이 아니다.** 최종 독립 감사
> (`_workspace/reviews/architecture-audit-v1-final.md` R1) 가 "헌법 파일 변경의
> 사람 결정 기록이 사실과 반대로 적혀 있다" 고 지적했다. 다음 세션이 이 문서를
> 읽고 "게이트는 안 바뀌었다" 로 오독할 자리였다.
>
> **§결정 항목 의 실제 답**
>
> | # | 물음 | 결정 | 적용 경로 |
> |---|---|---|---|
> | 1 | 변경 1 (완료 시점 test 재검증) 을 적용하는가 | **적용했다** | 사람이 `apply_completion_time_test_revalidation.py --apply` 실행 (대상이 헌법 파일이므로) |
> | 2 | 변경 2 를 diagnostic 강등으로 하는가, `--command` 완전 제거로 하는가 | **완전 제거** (§10 의 더 작은 안) | task #82, harness loop (`cli.py` 는 헌법 파일이 아니다) |
> | 3 | `test_command` 없는 task 를 금지하는가 | **미결.** §7 "남는 구멍" 그대로다 | - |
> | 4 | `*.pre-*` 백업을 지우는가, `.gitignore` 에 넣는가 | **`.gitignore`** 로 정리됐다 (1차 감사 m10 닫힘) | 사람 |
>
> **지금 코드에서 확인되는 것**
>
> - `validate.collect()` 의 실행 목록에 `("test", tasks.test_command(task))` 가
>   있다 (변경 1).
> - `cmd_complete` 의 재실행 조건이 `{"build", "tests", "regression"}` 이고
>   안내 문구도 `build/test/regression` 이다 (변경 1 동반).
> - `cmd_test_run` 은 `tasks.test_command(task)` 만 쓰고 파서에서 `--command` 가
>   사라졌다 (변경 2). 그래서 §2-3 의 diagnostic 분기와 §2-4 의 표시 폭 변경은
>   **적용되지 않았고 필요도 없다** — `runs.kind` 에 `diagnostic` 은 생기지 않았다.
> - 최종 감사 F2/F3/F5 가 샌드박스 실주행으로 이것들을 확인했다.
>
> **이 문서에 없는 후속 결정 — 같은 시기에 사람이 함께 적용했다**
>
> 변경 1 이 켜지면서 같은 지문에 `pass` 뒤 `fail` 이 실제로 쌓일 수 있게 됐고,
> 그러자 완료 근거 조회(`WHERE result = 'pass' ... LIMIT 1`)가 뒤의 fail 을 앞의
> pass 로 가리는 것이 드러났다 (감사 M3, pass-shadowing). 사람이
> `evolution/proposals/apply_latest_run_must_pass.py --apply` 로 근거의 정의를
> **"같은 지문의 마지막 실행이 pass 여야 한다"** 로 좁혔다. 이 수정에는 별도 ACP
> 가 없고 그 스크립트의 docstring 이 유일한 설계 기록이다 — **이 절이 그 결정을
> 여기에도 남긴다.** 회귀 보호는 task #85 가 `tests/test_gate.py` 와
> `tests/test_validate.py` 에 넣었다 (감사 T1).

두 변경을 한 문서로 낸다. 서로 맞물려야 목적을 달성하기 때문이다(§9).

- **변경 1 (C안)** — stale test evidence 를 build/regression 과 같은 방식으로
  완료 시점에 재검증한다.
- **변경 2** — 임의 ad-hoc command 의 성공이 gate-valid evidence 가 되지
  못하게 한다.

ACP-0001 의 D안(`REVIEWING → VERIFYING` 전이 신설)은 **폐기**한다.

---

## 1. 변경 파일 전체

| 파일 | 헌법 | 변경 | 적용 경로 |
|---|---|---|---|
| `harness/validate.py` | **예** | `collect()` 에 test 추가 | `apply_completion_time_test_revalidation.py` (사람 실행) |
| `harness/cli.py` | 아니오 | `cmd_complete` 재실행 조건·문구, `cmd_test_run` 권위 분리 | harness loop (승인 후 에이전트) |
| `tests/test_validate.py` | 아니오 | 단언 확장 2건 | harness loop |
| `tests/test_gate.py` | 아니오 | diagnostic 비권위 테스트 추가 | harness loop |

`gate.py` · `fingerprint.py` · `states.py` · `tasks.py` · `db.py` · `policy.py` ·
`guard.py` 는 **손대지 않는다.** DB 마이그레이션 없음. 새 상태 없음. 새 전이 없음.

---

## 2. 정확한 before/after diff

### 2-1. `harness/validate.py` `collect()` — 변경 1 (헌법)

`195행 -> 219행`. docstring 을 뺀 실질 변경은 **한 줄**이다.

```diff
     for kind, command in (
         ("build", validation.get("build_command") or db.DEFAULT_BUILD_COMMAND),
+        ("test", tasks.test_command(task)),
         (
             "regression",
             validation.get("regression_command") or db.DEFAULT_REGRESSION_COMMAND,
         ),
     ):
```

docstring 은 "build 와 regression 을 실행한다 / test 는 `harness test run` 이
기록한다" 에서 "build / test / regression 을 실행한다" 로 바뀌고, 왜 비대칭을
없애는지와 왜 게이트가 넓어지지 않는지를 적는다.

`tasks.test_command(task)` 를 쓴다 — `validation.get("test_command")` 를 직접
읽지 않는다. **canonical command 의 출처를 한 곳으로 묶기 위해서다**(§7).

### 2-2. `harness/cli.py` `cmd_complete` — 변경 1 동반

```diff
-    if {c.name for c in report.failures} & {"build", "regression"}:
+    if {c.name for c in report.failures} & {"build", "tests", "regression"}:
         # 근거가 없을 뿐인지 실제로 실패하는지는 실행해 봐야 안다.
-        print("build/regression 근거가 없다. 지금 실행한다.\n")
+        print("build/test/regression 근거가 없다. 지금 실행한다.\n")
```

이 두 줄이 없으면 **tests 만 STALE 인 경우에 `collect()` 가 호출되지 않는다.**
`{"build","regression"}` 교집합이 비기 때문이다.

### 2-3. `harness/cli.py` `cmd_test_run` — 변경 2

```diff
 def cmd_test_run(args) -> int:
-    """테스트를 실제로 실행하고 종료 코드로 pass/fail 을 기록한다."""
+    """테스트를 실행하고 결과를 기록한다.
+
+    gate 가 보는 근거는 **task 가 소유한 canonical validation command** 에서만
+    나온다 (`tasks.test_command()`). `--command` 로 준 임의 명령은
+    kind='diagnostic' 으로만 남는다 - 게이트가 조회하지 않고 상태도 옮기지
+    않는다. 실행해 보는 것과 그 결과에 권위를 주는 것은 다른 일이다.
+    """
     conn = db.connect()
     task = _pick_task(conn, args.task)
+
+    if args.command:
+        print(f"$ {args.command}")
+        print("  (diagnostic — 완료 게이트는 이 결과를 근거로 보지 않는다)")
+        proc = subprocess.run(args.command, shell=True, cwd=_root())
+        result = "pass" if proc.returncode == 0 else "fail"
+        run_id = tasks.record_run(
+            conn, task["id"], "diagnostic", result, _root(),
+            args.command, f"exit={proc.returncode}",
+        )
+        print(f"\ndiagnostic {result} 기록 (run#{run_id}). 상태는 그대로다.")
+        print(f"  게이트 근거는 `python -m harness test run --task {task['id']}`"
+              " (인자 없이) 로만 만든다.")
+        return 0 if proc.returncode == 0 else 1
+
     if task["status"] != states.VERIFYING:
         raise TaskError(
             f"task #{task['id']} 는 {task['status']} 다. 테스트는 VERIFYING 에서 돌린다.\n"
             f"  다음 할 일: {states.NEXT_ACTION[task['status']]}"
         )

-    command = args.command or tasks.test_command(task)
+    command = tasks.test_command(task)
```

`--command` 인자 자체는 남긴다(진단 용도). 다만 **권위를 잃는다.**

### 2-4. `harness/cli.py` `cmd_task_show` — 표시 폭 (변경 2 동반, 미관)

```diff
-        print(f"  run#{r['id']:>3} a{r['attempt']} {r['kind']:<7} {r['result']:<5}"
+        print(f"  run#{r['id']:>3} a{r['attempt']} {r['kind']:<10} {r['result']:<5}"
```

`"diagnostic"` 은 10자라 `:<7` 로는 열이 어긋난다. 판정에는 영향이 없다.
`--command` 를 완전 제거하는 선택지(§10)를 택하면 이 변경은 불필요하다.

---

## 3. 바뀌는 state / evidence semantics

| | before | after |
|---|---|---|
| `runs.kind` 종류 | build / test / regression / review | + **diagnostic** (게이트가 보지 않음) |
| gate-valid test 근거를 만드는 곳 | `cmd_test_run` (임의 명령 허용) | `cmd_test_run`(canonical 만) + `validate.collect()`(canonical) |
| `collect()` 가 실행하는 것 | build, regression | build, **test**, regression |
| `complete` 가 재실행하는 조건 | build/regression 근거 결손 | build/**tests**/regression 근거 결손 |
| 상태 전이 | — | **변화 없음.** 새 전이 없음 |
| attempts 회계 | — | **변화 없음** |
| `CHECKS` / `CHECK_KIND` / `REQUIRED_KINDS` | — | **변화 없음** |

`runs.kind` 의 주석은 이미 `-- 'test' | 'review'` 로 낡아 있다(build/regression
이 이미 위반). CHECK 제약은 **없다**(직접 확인: `sqlite_master` 의 runs DDL).
따라서 diagnostic 추가에 마이그레이션이 필요 없다.

---

## 4. Trust 가 약해지지 않는 근거

### 4-1. "테스트를 통과한 적 없는 구현" 은 여전히 완료되지 않는다
REVIEWING 에 들어오는 유일한 경로가 `cmd_test_run` 의 pass 분기다
(`VERIFYING → REVIEWING` 을 하는 코드가 그것뿐이다). `complete` 는 REVIEWING
에서만 가능하다. 따라서 **최소 한 번의 실제 테스트 통과**는 그대로 강제된다.

### 4-2. "고친 뒤 재리뷰 없이 완료" 는 여전히 막힌다 — 이것이 D안 대비 핵심
코드가 바뀌면 지문이 바뀌고 **review 근거도 함께 무효**가 된다.
`validate.evaluate()` 의 acceptance 검사가
`_latest_pass(conn, task_id, "review", fp)` 로 **현재 지문의** review 를
요구하므로, `collect()` 가 test 를 다시 통과시켜도 acceptance 에서 막힌다.

D안(새 전이)은 이 성질을 코드로 새로 보장해야 했지만, C안은 **이미 있는
불변식을 그대로 물려받는다.**

### 4-3. 게이트 자체는 한 글자도 바뀌지 않는다
`harness/gate.py` 무변경. 완료는 여전히 현재 지문의 test + review pass 를 요구.
`harness/fingerprint.py` 무변경. 무엇이 근거를 무효화하는지도 그대로.

### 4-4. implementation attempt 와 evidence regeneration 이 분리된다
증거 재생성은 **상태 전이가 아니다** — `collect()` 안에서 일어난다. 그래서
`attempts` 를 건드리지 않는다. 구현을 다시 하려면 여전히
`review fail → retry → start` 를 거쳐야 하고 그때만 `attempts` 가 오른다.

### 4-5. 재검증은 "통과시키기" 가 아니라 "다시 돌리기" 다
`collect()` 는 결과를 그대로 기록한다. 실패하면 `result='fail'` 이 남고
`_latest_pass` 가 찾지 못해 완료가 거부된다. 실패를 통과로 바꾸는 경로가 없다.

### 4-6. 권위의 출처가 좁아진다 (변경 2)
before 에는 `harness test run --command "true"` 로 gate-valid test 근거를 만들
수 있었다. after 에는 불가능하다. **이 변경은 Trust 를 넓히는 것이 아니라
좁힌다.**

---

## 5. stale evidence 재검증 흐름 before/after

### before (지금)

```
REVIEWING, test 근거 STALE
  └─ complete
       ├─ evaluate() -> tests FAIL (STALE)
       ├─ failures ∩ {build, regression} 이 비지 않으면 collect()
       │     └─ build, regression 만 다시 돈다.  test 는 그대로 STALE
       └─ 여전히 BLOCKED
  정직한 탈출구 없음:
    (a) 없는 결함으로 review fail -> retry -> start  (attempts +1, 거짓 finding)
    (b) 사람이 task block/unblock  (max_attempts 까지 흔들린다)
    (c) 바뀐 파일을 되돌린다  (타 작업 산출물이면 불가능)
```

### after

```
REVIEWING, test 근거 STALE
  └─ complete
       ├─ evaluate() -> tests FAIL (STALE)
       ├─ failures ∩ {build, tests, regression} -> collect()
       │     ├─ build       재실행 -> 기록
       │     ├─ test        재실행 -> 기록   (canonical command)
       │     └─ regression  재실행 -> 기록
       ├─ evaluate() 다시
       │     ├─ 전부 통과 + 현재 지문 review 있음 -> COMPLETED
       │     ├─ test 실패                        -> BLOCKED (정직하게)
       │     └─ review 가 STALE                  -> BLOCKED (재리뷰 필요)
       └─ 거짓 finding 도, attempts 소모도 없다
```

리뷰가 STALE 인 경우의 정상 절차는 그대로다 — reviewer 를 다시 띄워
`review pass` 를 현재 지문에서 기록한 뒤 `complete`.

---

## 6. targeted / integration / full regression 계획

| 단계 | 대상 | 언제 |
|---|---|---|
| **targeted** | `tests.test_validate` | `collect()` 변경 직후 |
| **targeted** | `tests.test_gate` | 게이트 불변식 확인 |
| **integration** | `tests.test_loop` | 루프 전체가 완료까지 도달하는지 |
| **integration** | `tests.test_audit` + `tests.test_hardening` | Trust Boundary |
| **full** | `python -m unittest discover -s tests -q` | 적용 스크립트 마지막 |

**이미 실측했다** (저장소를 바꾸지 않고 `collect()` 만 메모리에서 교체):

```
tests.test_validate + test_gate + test_loop + test_audit + test_hardening
Ran 144 tests in 41.673s   OK   (실패 0 / 오류 0)
```

### 고쳐야 할 기존 테스트 2건 (약화 아님, 단언 확장)

1. `tests/test_validate.py:136` `test_collect_runs_and_records_build_and_regression`
   — `assertIn` 이라 지금도 통과하지만 이름과 범위가 불완전하다.
   `test` 를 단언에 더하고 이름을 바꾼다.
2. `tests/test_validate.py:243` `test_complete_runs_build_and_regression_when_missing`
   — `"build/regression 근거가 없다"` 문자열을 단언한다. §2-2 의 문구 변경과
   함께 고친다.

### 새로 넣을 테스트

- `collect()` 가 `test` 를 기록하고, 그 명령이 `tasks.test_command(task)` 와 같다
- tests **만** STALE 인 상태에서 `complete` 가 재실행을 시도한다
- test 재실행이 실패하면 완료가 거부된다
- review 가 STALE 이면 test 를 다시 통과시켜도 완료가 거부된다 (§4-2)
- `test run --command` 가 `kind='diagnostic'` 으로 기록되고 **상태를 옮기지 않는다**
- diagnostic pass 만으로는 `gate.evaluate()` 가 열리지 않는다
- diagnostic 은 `_evidence_check` 의 STALE 카운트에 잡히지 않는다

---

## 7. canonical validation command 의 authority 는 어디에 있나

```
harness plan load <파일> / plan add --test-command
      └─> tasks.validation_requirements["test_command"]   (DB 열, task 소유)
              └─> tasks.test_command(task)                 ← 유일한 접근자
                      ├─> cmd_test_run   (변경 2 이후 우회 불가)
                      └─> validate.collect()  (변경 1)
```

**변경 후에는 gate-valid test evidence 를 만드는 모든 경로가
`tasks.test_command()` 를 통과한다.** 그 값은 계획이 task 에 심은 것이고,
에이전트가 실행 시점에 바꿀 수 없다.

### 남는 구멍 (정직하게)

`tasks.test_command()` 는 값이 없으면 `db.DEFAULT_TEST_COMMAND`
(`"python -m unittest discover -s tests -q"`) 로 떨어진다. 이것은 **task 가
소유한 값이 아니라 저장소 기본값**이다. 계획이 `test_command` 를 빠뜨리면
권위가 계획 밖에서 온다.

이 문서는 그것을 고치지 않는다 — 고치려면 "test_command 없는 task 는 만들 수
없다" 로 계획 단계를 조여야 하고, 그것은 기존 계획 데이터와의 호환 문제를
동반한다. **별도 결정 사안으로 남긴다.**

---

## 8. hardening 영향

- `evolution/hardening/verify.py` 41건은 `guard`/`policy` 판정만 본다. 두 변경
  모두 그 파일들을 손대지 않으므로 **영향 없음.** 그래도 두 적용 경로의 검증
  단계에 포함한다.
- `tests/test_hardening.py` + `tests/test_audit.py` 83건: 위 실측에 포함되어
  통과 확인됨.
- 새 파일 쓰기 없음. 새 subprocess 없음 — `--command` 의 `shell=True` 는
  **이미 있던 것**이고, 이 변경은 그 결과의 **권위를 낮춘다.**
- 권한 상승 없음. 네트워크 접근 없음.

---

## 9. 두 변경 사이의 상호작용

**서로 없으면 목적을 달성하지 못한다.**

- 변경 1만 하면: `collect()` 는 canonical command 를 쓰지만
  `cmd_test_run --command` 로 여전히 gate-valid 근거를 위조할 수 있다.
  재검증 경로를 열면서 위조 경로를 남기는 셈이다 — **더 나빠질 수 있다.**
- 변경 2만 하면: 위조는 막히지만 REVIEWING 의 STALE 탈출구가 여전히 없다.
  오히려 `--command` 라는 (부정직한) 우회 수단이 사라져 **더 막힌다.**
- 둘을 함께 하면: gate-valid test 근거의 출처가 `tasks.test_command()` 하나로
  좁혀지고(변경 2), 그 하나가 완료 시점에 자동으로 다시 돌아(변경 1) 정직한
  재검증 경로가 생긴다.

**적용 순서: 변경 1 → 변경 2.** 변경 1 이 사람 실행이고 변경 2 는 그 뒤
harness loop 로 적용하는데, 그 loop 자체가 완료되려면 변경 1 이 필요하다.

---

## 10. 더 작은 대안

| 안 | 크기 | 왜 채택/기각 |
|---|---|---|
| **채택: C안 + 권위 분리** | 헌법 1줄 + cli 2곳 | 기존 불변식을 한 kind 더 적용. 새 개념 0 |
| D안 (`REVIEWING → VERIFYING` 신설) | 헌법 0 / states+tasks+cli | **기각(사람 결정).** 새 전이는 §4-2 를 코드로 새로 보장해야 한다 |
| `collect()` 대신 `cmd_complete` 에서만 test 재실행 | 헌법 0 | 같은 규칙이 두 곳에 흩어진다. `harness validate` 는 여전히 test 를 안 돌린다 |
| `--command` 완전 제거 | cli 1곳 | 더 작다. 진단 수단이 사라진다. 사용처는 0건이므로 **선택지로 남긴다** |
| 지문에서 문서 제외 | 헌법 | 기각 — `test_memory_boundary` 가 `CLAUDE.md` 를 단언한다 |
| 절차만 (A+B) | 0 | 이미 채택했다(`docs/EVIDENCE-HYGIENE.md`). 재발 방지일 뿐 복구 수단이 아니다 |

`--command` 를 아예 없애는 쪽이 더 작고 더 안전하다. `tests/`, `docs/`,
`.claude/skills/` 어디에서도 쓰이지 않는 것을 확인했다. **사람이 고를 항목이다.**

---

## 결정 항목

**넷 다 답이 나왔다 (3번은 "미결" 이 답이다). 머리말의 표를 보라.** 아래는
결정 전에 적힌 물음 그대로다.

1. 변경 1 을 적용하는가? (`apply_completion_time_test_revalidation.py --apply`)
2. 변경 2 를 **diagnostic 강등**으로 하는가, **`--command` 완전 제거**로 하는가?
3. `test_command` 없는 task 를 금지할 것인가? (§7 남는 구멍, 별도 사안)
4. `harness/guard.py.pre-path-fix` 백업을 지울 것인가, `.gitignore` 에 넣을 것인가?
   (지금 지문에 들어가 있다 — `docs/EVIDENCE-HYGIENE.md` §3)
