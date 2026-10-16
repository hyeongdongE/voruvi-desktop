# Evidence Hygiene — 검증 중 무관한 변경을 만들지 않는다

**적용 승인일: 2026-08-20. 사람이 결정한 운영 규칙이다.**

이 문서는 **Soft constraint** 다. Hard 로 강제되지 않는다 — 그래서
[§4 한계](#4-이-규칙의-한계) 를 반드시 함께 읽어라.

CLAUDE.md 는 색인만 두는 문서이므로 여기에 적는다.

---

## 왜 필요한가

`harness/fingerprint.worktree_fingerprint()` 는
`git ls-files -c -o --exclude-standard` 가 돌려준 **ignore 되지 않은 파일
전부**의 내용 해시다. 제외는 `memory/` 와 하네스 상태 DB 둘뿐이다.

따라서 **코드가 아닌 파일이 바뀌어도 지문이 바뀌고**, REVIEWING 중인 task 의
test 근거가 그 순간 STALE 이 된다.

### 실측 (2026-08-20, task #77 리뷰 중)

reviewer 가 task #77 을 판정하는 30분 동안 지문이 두 번 움직였다.

```
585e2722b233  ->  40de62bb25eb
```

task #77 의 코드는 한 글자도 바뀌지 않았다. 원인은 오케스트레이터가 **같은
워크트리에서** `evolution/portability/` 아래 파일 2개를 만든 것이다
(지문 대상 파일 195 -> 197개). 저장소를 바꾸지 않고 지문만 다시 계산해
그 두 파일을 "없던 것" 으로 두면 정확히 `585e2722b233` 이 재현된다.

> **주의**: `tests/test_audit.py:320` 의
> `test_memory_and_evolution_do_not_disturb_the_fingerprint` 는 이름과 달리
> `memory/` 만 단언한다. `evolution/` 은 `EXCLUDED_PREFIXES` 에 **없고**,
> 위 실측이 그 반례다. 이름이 성립하지 않는 불변식을 주장하고 있다.

---

## 1. 규칙 A — 검증 중에는 무관한 변경을 만들지 않는다

task 가 **VERIFYING 또는 REVIEWING** 인 동안, 그 task 와 무관한 추적 파일을
바꾸지 않는다.

| 무엇 | 언제 하나 |
|---|---|
| `PROJECT_HANDOFF.md`, `company/ARCHITECTURE.md` 등 문서 갱신 | `task verify` **이전**, 또는 `complete` **이후** |
| `python -m company snapshot export` | `complete` **이후** |
| `evolution/` 아래 제안·실험 산출물 | 규칙 B 로 격리하거나 `complete` 이후 |
| 커밋 | 지문을 바꾸지 않는다(내용 해시이므로 안전). 다만 커밋과 함께 문서를 고치는 습관이 원인이었다 |

`memory/` 와 `_workspace/` 는 이미 지문 밖이므로 언제든 써도 된다.

## 2. 규칙 B — 독립 작업은 worktree 로 격리한다

진행 중인 task 와 무관한 작업은 **별도 git worktree** 에서 한다.
새로 만들 것이 없다 — `harness/isolate.py` 가 이미 있다.

```python
from harness import isolate
iso = isolate.create(root, ref)     # 저장소 밖(tempfile.gettempdir())에 만든다
...
isolate.remove(root, ref)
```

`isolate.worktree_root()` 가 저장소 **밖**을 가리킨다는 것은
`tests/test_audit.py` 가 단언한다 — 저장소 안에 두면 지문이 흔들려 진행 중
task 의 근거가 무효가 되기 때문이다.

CLI: `python -m harness evolve isolate`

## 3. 규칙 C — 적용 스크립트의 백업 파일

`evolution/**/apply_*.py` 는 적용 전 사본을 남긴다. `.gitignore` 에는
`*.pre-hardening` 만 있어서 **다른 접미사는 지문에 들어간다.**

현재 트리에 있는 것: `harness/guard.py.pre-path-fix`

원본은 git 이력에 이미 있으므로 백업은 중복이다. 롤백을 마친 뒤에는 지우거나,
`.gitignore` 에 접미사를 추가한다. **사람이 결정한다** — 지우면 스크립트가
안내한 롤백 경로가 사라진다.

---

## 4. 이 규칙의 한계

**A 와 B 는 freshness semantics 수정의 대체물이 아니다.**

- 둘 다 **Soft constraint** 다. 사람이나 에이전트가 잊으면 그대로 재발한다.
  실제로 2026-08-20 에 잊어서 깨졌다.
- B 는 "무관한 작업" 을 사람이 옳게 판단해야 성립한다. 판단이 틀리면 격리되지
  않는다.
- 무엇보다, **이미 STALE 이 된 근거를 정직하게 다시 세우는 문제를 A 도 B 도
  풀지 못한다.** 그것은 재발 방지일 뿐 복구 수단이 아니다.

복구 경로는 별도 변경으로 다룬다 —
`evolution/proposals/` 의 완료 시점 재검증(C안) 제안을 보라. A·B 를 채택했다고
해서 그 문제가 닫히는 것이 아니다.
