# ACP-0011 — durable / governor 를 실제 실행 경로에 배선한다

**상태**: 사람 결정 대기. 에이전트가 적용하지 않는다.
**분류**: 배선. 새 판정 로직이 없다 — 이미 있고 이미 시험된 함수로 가는 길만 낸다.
**바꾸는 파일**: `harness/cli.py` **하나**.

## 무엇이 문제인가

`harness/durable.py` 와 `harness/governor.py` 는 구현·시험이 끝났지만
**아무도 부르지 않는다.** 두 모듈이 자기 docstring 에 그렇게 적어 두고 있고
(`nothing_calls_this_module_yet`), 실측도 같다:

    grep -rn "durable|governor" harness/cli.py harness/tasks.py .claude/hooks/*.py
    -> 아무것도 없다

그래서 crash reclaim · provider retry · safe resume · 예산 · 정지는 **부를 수
있는 판정**이었지 지나가는 관문이 아니었다.

## 왜 `harness/cli.py` 하나면 되는가 (실측)

`RUNNING` 으로 보내는 자리는 `tasks.start()` 하나이고, 그 함수를 시험 밖에서
부르는 곳은 `harness/cli.py:281` **한 줄뿐**이다. `company/` 는 goal·task 를 만들 뿐
착수하지 않는다 (`create_goal` · `create_task` · `refresh_ready` · `goal_tasks`).

`tasks.py` 안에 관문을 넣는 길도 재 봤다. `tasks.start()` 를 직접 부르는 시험이
22곳이고 그중 `tests/test_durable.py` 12곳은 **일부러** `start()` 뒤에
`acquire()` 를 부른다 — 안쪽에 넣으면 그 시험들이 "이미 살아 있는 단위" 로
서로 막는다. 그것을 고치는 것은 배선이 아니라 재설계다. 그래서 바깥 한 자리다.

## 착수 경로 — 전 / 후

    전:  task start ─▶ tasks.start()  ─▶ RUNNING (attempt +1)
                       (그게 전부다)

    후:  task start ─▶ durable.sweep()          죽은 자리 회수 (실패하면 착수 안 함)
                    ─▶ unit_for_task()          살아 있으면 시도 쓰기 전에 거부
                    ─▶ tasks.start()            RUNNING (attempt +1)
                    ─▶ governed_acquire()       예산 + lease (넘으면 BLOCKED)
                    ─▶ detect()                 폭주 **판정만** (안 죽인다)
                    ─▶ journal_state()          열린 효과가 있으면 재개 금지

         task verify ─▶ release()               RUNNING 을 떠나며 lease 반납
         task block  ─▶ release()               같음

         exec sweep · supervise · provider-failure · resolve   (나머지 넷의 입구)

## 순서에서 한 번 틀렸고, 모듈이 그것을 잡아 줬다

처음에는 `enforce()` 를 `tasks.start()` **앞**에 놓았다. 예산 거부가 시도를
먹지 않게 하려는 것이었다. 폐기 사본에서 재 보니 **자리 한도 4에서 다섯째
실행이 들어왔다.** 이유는 `admit()` 의 docstring 에 이미 적혀 있다:

> `live_units` 는 `>` 에서 막는다. 자리 셈에는 **지금 들이려는 실행이 이미
> 들어 있기** 때문이다 … `>=` 로 막으면 넷째가 아니라 셋째에서 막힌다.

`admit()` 은 **묻는 task 가 이미 `RUNNING` 인 것**을 전제한다. 앞으로 당기면
그 전제가 깨지고 한도가 한 칸 헐거워진다. 그래서 손으로 조립하지 않고
그 조합을 위해 이미 있는 `governed_acquire()`(= `enforce` + `acquire`) 를 쓴다.
시도 한 칸과 한도 한 칸 중 **한도가 이긴다** — 예산 거부는 `tasks.block()` 으로
사람 앞에 서고, 해제는 `tasks.unblock()` 이 actor 를 `"human"` 으로 못박는다.

## lease 는 ACP-0013 이 실제 주체에 매단다

이 패치의 이전 판은 lease 를 14400초로 늘려 오탐을 피했다. 그것은 문제를 푼
것이 아니라 미룬 것이었고, 그래서 **ACP-0013** 이 lease 를 실제로 살아 있는
실행 주체(에이전트 프로세스)에 매단다. 그 결과 이 패치는

    lease 길이   `durable.DEFAULT_LEASE_SECONDS` (300초) 를 그대로 쓴다
    갱신         `_pick_task()` 가 task 를 만지는 명령마다 갱신한다
    오탐         주체가 살아 있으면 `judge()` 가 구조적으로 회수하지 않는다

**ACP-0013 없이 이 패치만 적용하면 안 된다** — 갱신이 불가능한 채로 300초
lease 를 쓰게 되어, 5분 넘게 걸리는 정상 작업이 회수된다.

## 실측 (폐기 사본, `evolution/.../verify_wiring` 시나리오 A~H)

    A  exec 네 하위 명령이 선다
    B  task start 가 ACTIVE 단위를 연다        lease 14400s · attempts_before 0
    C  자리 한도 4에서 다섯째가 거부된다        task BLOCKED · governor 원장 1건
    D  task verify 가 lease 를 놓는다          ACTIVE 4 -> 3
    E  provider-failure: VERIFYING 이면 거부 · 418 이면 거부(분류 실패) ·
       529 면 RETRY_SCHEDULED, 예산 1/8, 시도 소비 없음
    F  lease 를 과거로 돌리고 신원을 어긋내면 다음 start 가 **회수한다**
       (unit state -> RECLAIMED)
    G  exec sweep · supervise · resolve 가 돈다. resolve 는 잘못된 key 와
       관찰 아닌 값을 **거부한다** (어휘의 근거는 durable 쪽 하나뿐이다)
    H  열린 효과가 journal 에 OPEN 으로 남고, 착수 때 "다시 하지 마라" 로 뜬다

## semantics 영향

    Trust      없음. ANCHORS·trust_root_files·승격 경로를 건드리지 않는다.
    Authority  없음. 새 actor 도 새 상태도 만들지 않는다. 예산·lease 거부는
               전부 기존 `BLOCKED` 로 가고 해제는 `tasks.unblock()`(actor=human).
    Gate       없음. `complete` 의 네 항목(acceptance/build/tests/regression)과
               `validate.evaluate` 를 건드리지 않는다.
    Evidence   없음. run·finding·review 기록의 뜻이 그대로다. 실행 원장과
               journal 은 **따로** 쌓이고 완료 판정의 근거가 되지 않는다.

`HUMAN_REQUIRED` 라는 낱말을 쓰지 않는다 — 그것은 승격·복구 판정의 어휘다.

## 적용

    git apply --check evolution/proposals/ACP-0011-execution-path-wiring.diff
    git apply         evolution/proposals/ACP-0011-execution-path-wiring.diff

pre-image  harness/cli.py  4179492135cc0869ee7fcc970ab276534b665ad86f7ffa228eaca3e16d1db5a2

**ACP-0012 와 함께 가야 한다.** 배선만 하고 그 둘을 보호하지 않으면, 헌법
파일인 `cli.py` 가 에이전트가 고칠 수 있는 관문을 불러 주게 된다.
