"""실행 단위(ExecutionUnit)의 lease 와 crash reclaim — 죽은 실행을 되살린다.

## 무엇을 푸는가 (실측된 문제)

`tasks` 표에는 owner·lease·heartbeat 열이 없다. 그래서 `RUNNING` 인 task 를
누가 들고 있는지, 그 프로세스가 아직 살아 있는지 아무도 모른다. 실행 중이던
프로세스가 죽으면 task 는 영원히 `RUNNING` 으로 남고, 상태표상 `RUNNING` 에서
갈 수 있는 곳은 `VERIFYING·FAILED·BLOCKED` 뿐이며 `attempts` 를 올리는 자리는
`tasks.start()` 한 곳뿐이다. 결국 되살리는 길은 `FAILED → retry → READY →
start` 하나이고, **그 길은 구현 시도 예산을 한 칸 먹는다.** 죽은 것은
프로세스인데 값을 치르는 것은 구현 품질 예산이다.

이 모듈은 그 사이에 **실행 단위**라는 기록을 하나 둔다. 무엇이 실행 중인가
(task·attempt·pid·시작 시각)를 이름 붙여 적고, lease 로 유효기간을 주고,
heartbeat 로 살아 있음을 알리고, 죽었다고 **판정된** 단위만 되돌린다.
되돌릴 때 `attempts` 를 그 단위가 시작하기 직전의 값으로 복원하므로 죽은
실행은 시도 예산을 먹지 않는다.

## 판정 규율 (fail-closed)

죽었다고 말하려면 **두 가지가 모두** 필요하다.

    1. lease 가 만료됐다            (약속이 끊겼다)
    2. 그 pid 의 프로세스가 없다     (사실이 확인됐다)

2번은 약속이 아니라 사실이어야 한다. pid 는 재사용되므로 pid 만으로는 신원이
되지 않는다 — `harness/recovery.py` 의 `process_identity()`(= `/proc/<pid>/stat`
22번 필드, 부팅 이후 clock tick)를 그대로 쓴다. 등록 시점에 신원을 박고,
판정 시점에 다시 읽어 대조한다.

**판정하지 못하면 살아 있는 것으로 본다.** `/proc` 이 없다, 기록에 신원이
없다, lease 시각을 읽지 못한다 — 전부 `UNKNOWN` 이고 `UNKNOWN` 은 회수하지
않는다. 살아 있는 단위를 회수하면 같은 task 를 둘이 동시에 밀게 되고, 그것은
죽은 단위 하나를 놓치는 것보다 훨씬 나쁘다.

## 두 번째 판정: provider 실패인가 implementation 실패인가

crash 회수와 같은 문제의 다른 얼굴이다. 지난 세션에 Anthropic API 가 **529
Overloaded** 를 반복해 background agent 여러 개가 죽었다. 죽은 이유는 구현
결함이 아니라 외부 장애인데, 되살리는 길은 여전히 `FAILED → retry → READY →
start` 하나뿐이고 그 길은 시도 예산을 한 칸 먹는다. 그래서 판정이 하나 더
필요하다 — **이 실패는 우리 것인가 저쪽 것인가.**

`classify()` 는 `PROVIDER` 와 `IMPLEMENTATION` 둘 중 하나를 돌려준다.
**세 번째 값은 없다.** 판정하지 못한 것은 `UNKNOWN` 이 아니라
`IMPLEMENTATION` 이다. 여기서 닫는 방향이 crash 판정과 반대인 이유: 모르는
실패를 provider 라고 부르면 진짜 결함이 시도 예산을 비껴가고, 예산은 구현
품질을 재는 장치이므로 그 순간 아무것도 재지 않게 된다. 반대로 진짜 provider
장애를 implementation 이라고 부르면 시도 한 칸을 헛되이 쓴다. 한 칸을 잃는
쪽이 싸다 — 두 판정 모두 **잃는 쪽으로 틀린다.**

근거로 인정하는 것은 **구조화된 신호 둘뿐**이다.

    status  HTTP 상태 코드(int). `PROVIDER_STATUSES` 안이면 provider,
            밖이면 implementation — 응답이 왔는데 인식되지 않는 코드라면
            그것은 저쪽의 과부하가 아니라 우리가 보낸 것의 문제다.
    error   예외 객체 또는 예외 클래스. `PROVIDER_ERRORS` 의 부분형이면
            provider (연결 끊김·타임아웃).

`detail` 은 기록에만 쓰고 **판정에 쓰지 않는다.** 자유 텍스트에 529 가
있다고 provider 라고 부르기 시작하면, 그 숫자가 섞인 테스트 출력을 가진 진짜
결함이 예산을 비껴간다 (실측: `classify(detail="API Error: 529 overloaded")`
는 `IMPLEMENTATION` 이다). 같은 이유로 문자열 `"529"` 도 상태 코드가 아니다 —
바꿔 주기 시작하면 어디까지 바꿔 주는지가 규칙이 아니라 취향이 된다.

## provider 예산과 backoff

provider 실패는 **자기 예산**을 쓴다(`MAX_PROVIDER_RETRIES`). 그 셈도 DB 에
있다 — `PROVIDER_NOTE_PREFIX` 를 단 `→ READY` 전이 줄의 개수다. 회수 표식과
문자열이 다르므로 두 예산은 서로를 세지 않는다.

되돌리는 방법은 crash 회수와 **같은 통로**다(`_restore_attempts`):
`RUNNING → FAILED → READY` 두 전이를 밟고 두 번째에서 `attempts` 를 한 칸
되돌린다. 새 통로를 파지 않은 것은 정직하게 말하면 **팔 수 없기 때문**이다 —
`attempts` 를 올리는 자리는 `tasks.start()` 하나이고 `tasks.py` 는 헌법
파일이다. 이 모듈은 올라가는 것을 막지 못하고 되돌릴 뿐이다. `max_attempts`
는 어느 쪽에서도 올리지 않는다.

backoff 는 `base * factor**n` 을 `cap` 에서 자른 **결정적** 수열이다
(5·10·20·40·80·160·300·300…). 지터를 넣지 않았다 — 결정적이지 않은 값은
시험이 잡지 못하고, 이 하네스에는 동시에 같은 provider 를 두드릴 실행자
무리가 없다. 서버가 `Retry-After` 를 주면 계산값과 그것 중 **큰 쪽**을 쓴다
(더 기다리는 것은 위험한 방향이 아니다). 다만 그 값도
`RETRY_AFTER_CAP_SECONDS` 에서 자른다 — 헤더 하나로 무한정 세워 둘 수는 없다.

**이 모듈은 잠들지 않는다.** 언제 다시 시도할지를 계산해 돌려줄 뿐이고
기다리는 것은 부르는 쪽의 일이다. 그래야 시험이 시계를 주입할 수 있다.

예산이 끝나면 `tasks.block()` 으로 **BLOCKED** 에 세운다. 새 결정을 만들지
않았고 `HUMAN_REQUIRED` 를 넓히지도 않았다 — `HUMAN_REQUIRED` 는
`promotion`·`recovery` 의 승격·복구 판정 어휘이고, task 하나를 사람 앞에
세우는 어휘는 이미 `BLOCKED` 다(실측: `tasks.unblock()` 은 해제 전이의 actor
를 `"human"` 으로 못박는다).

## 세 번째 문제: 되살린 실행이 같은 일을 두 번 하는가

앞의 둘은 **다시 실행할 자격**을 만든다 — 죽은 단위를 되돌리고, 외부 장애로
끊긴 실행을 다시 세운다. 그런데 되살린 실행이 처음부터 다시 달리면, 이미
적용된 side effect 가 한 번 더 적용된다. 그것은 복구가 아니라 **두 번째
사고**다. 그래서 재개에는 "어디까지 갔는가" 에 대한 답이 필요하다.

세 조각으로 답한다.

    idempotency key   같은 내용의 효과는 같은 이름을 갖는다.
                      `idempotency_key(name, payload)` = canonical JSON
                      (`sort_keys`) 의 sha256 앞 32 hex. 내용에서만 오므로
                      프로세스가 달라도, dict 키 순서가 달라도 같다.
    journal           그 이름이 언제 열렸고 언제 닫혔는지를 append-only 로
                      적는다 (`_workspace/execution/journal/<run>.jsonl`).
                      한 줄씩 `os.fsync` 하고, 각 줄은 앞 줄의 서명을 먹는
                      사슬(`sig`)로 이어진다.
    cursor            journal 만 읽어 "어디까지 갔는가" 에 답한다
                      (`cursor()`). 따로 세는 자리를 두지 않는다 — 근거가
                      둘이면 어긋나고, 어긋나면 어느 쪽이 답인지가 규칙이
                      아니라 취향이 된다.

## 순서: journal 이 먼저다 (write-ahead)

효과와 기록 사이에서 프로세스가 죽는 창은 어느 순서로 두든 남는다. 남는
창에서 **무엇을 잃을 것인가**만 고를 수 있다.

    효과 → 기록      기록 직전에 죽으면 재개가 흔적을 못 본다 → **다시 한다**
    기록 → 효과      효과 직전에 죽으면 흔적만 남는다        → **일을 잃는다**

이 모듈은 두 번째를 고른다. 잃은 일은 사람이 다시 시킬 수 있지만, 두 번
적용된 효과는 되돌릴 방법이 이 모듈에 없다. 그래서 `BEGIN` 을 먼저 적고
(fsync), 효과를 실행하고, `COMMIT` 을 적는다.

그 대가로 **두 창이 같은 모양으로 수렴한다** — 어느 쪽에서 죽든 journal 에는
`BEGIN` 만 남는다(`OPEN`). 그리고 `OPEN` 은 이 모듈이 **답할 수 없는** 상태다:
효과가 적용됐는지 아닌지를 journal 만 보고는 알 수 없다. 그래서 재개는
`OPEN` 을 만나면 **거부한다.** 낙관하면 두 번 적용하고, 비관하면 없는 일을
없다고 단정한다 — 둘 다 근거가 없다.

`OPEN` 을 푸는 것은 추론이 아니라 **관찰**이다. 세상을 보고 그 답을 journal
에 적는 통로가 `resolve_open(run, key, APPLIED | NOT_APPLIED)` 이고,
`Step.probe` 는 그 관찰을 부르는 쪽이 함수로 건네는 형태다. 관찰이 없으면
그 자리는 사람 자리다. 이것은 crash 판정과 같은 규율이다 — **모르는 것을
판정하지 않는다.**

## journal 이 깨졌으면 재개하지 않는다

`_assert_readable` 이 읽지 못한 단위 기록 앞에서 닫는 것과 같은 방향이다.
`journal_records()` 는 다음 중 하나라도 걸리면 거부한다.

    줄이 JSON 객체가 아니다              읽지 못한 것은 없는 것이 아니다
    필수 칸이 없거나 형이 다르다
    `seq` 가 줄 번호와 다르다             줄이 지워졌거나 순서가 바뀌었다
    `sig` 가 사슬과 맞지 않는다           내용이 손대졌다
    마지막 줄이 개행으로 끝나지 않는다      쓰다가 끊긴 줄이다
    `phase` 접힘이 성립하지 않는다         COMMIT 인데 연 적이 없다 등

깨진 journal 을 "읽을 수 있는 데까지" 읽으면, 잘려 나간 뒷부분에 있던
`COMMIT` 이 사라지고 그 효과가 다시 적용된다. 재개가 만드는 사고 중 가장
비싼 모양이 그것이다. 그래서 부분 복구를 하지 않는다.

## 이 모듈이 강제하지 못하는 것 (한계 — 정확히 적는다)

- **`tasks` 표의 주인이 아니다.** 스키마를 바꾸지 않고 `tasks.py` 도 고치지
  않는다(헌법 파일). 그래서 `tasks.start()` 가 `attempts` 를 올리는 것을 막을
  수 없다. 이 모듈이 하는 일은 **막는 것이 아니라 되돌리는 것**이다 — 죽었다고
  판정된 단위에 한해, 그 단위가 시작하기 직전 값으로 `attempts` 를 복원한다
  (`tasks.transition(..., attempts=...)`. `tasks.unblock()` 이 `max_attempts`
  를 같은 방식으로 되돌리는 것과 같은 통로다). `max_attempts` 는 **올리지
  않는다** — 예산을 넓히는 것과 헛되이 쓴 한 칸을 돌려주는 것은 다르다.
  다만 "예산을 넓히지 않는다" 를 "이 모듈을 지나면 예산이 절대 늘지 않는다"
  로 읽으면 안 된다: provider 예산이 끝나 `BLOCKED` 로 나간 task 를 사람이
  `tasks.unblock()` 으로 풀면 **그 함수가** `max_attempts` 를 `attempts + 1`
  로 올린다 (실측: `harness/tasks.py` 의 `unblock()` 은 `attempts >=
  max_attempts` 일 때 `max_attempts = attempts + 1` 을 함께 쓴다). 그것은 이
  모듈이 새로 여는 능력이 아니라 **소진된 모든 task 가 이미 받는** 사람 전용
  해제의 일부다 — 이 모듈의 코드에서 `max_attempts` 가 나오는 자리는
  `acquire()` 가 그 값을 기록에 **베껴 적는** 한 줄뿐이고, 어느 전이에도
  넘기지 않는다 (실측: `grep -n max_attempts harness/durable.py` 의 코드 줄은
  `"max_attempts": int(task["max_attempts"])` 하나다).
- **lease 취득을 강제하지 못한다.** `acquire()` 를 부르지 않고 시작한 실행은
  이 모듈에 보이지 않고, 보이지 않는 것은 회수되지도 않는다. 강제하려면
  `tasks.start()`(헌법 파일)가 이 모듈을 불러야 하며 그것은 사람의 패치다.
- **위조된 기록을 프로세스가 사라진 뒤에 가려내지 못한다.**
  `_workspace/execution/` 은 에이전트가 셸로 쓸 수 있는 자리다 (실측:
  `guard.inspect` 는 `rm -f _workspace/execution/*.json` 을 ALLOW 한다.
  같은 명령이 `_workspace/promotions/`·`_workspace/workers/` 에는
  `state_tamper` 로 DENY 되는데, 그 자리들만 `policy.STATE_STORE_PATHS` 에
  있기 때문이다). 취득 시점에는 출처(이 프로세스 자신이거나 그 자손,
  `recovery._assert_descendant`)와 신원을 확인하지만, 프로세스가 이미 없는
  회수 시점에는 그 사실을 다시 확인할 방법이 없다. 그래서 회수는 세 겹으로
  좁혀 둔다 — (a) DB 와 대조(task 가 아직 `RUNNING` 이고 `attempts` 가 기록과
  같아야 한다), (b) 복원값은 기록된 `attempts_before` 하나뿐, (c) task 당
  회수 횟수 상한(`MAX_RECLAIMS`).

- **`MAX_RECLAIMS` 가 묶는 것과 묶지 못하는 것 (문장 하나하나가 사실이어야
  한다 — 다음 사람이 이 문단을 안전 근거로 읽는다).**

  *근거는 DB 다.* 상한을 셀 때 세는 것은 기록 파일이 아니라 `transitions`
  표다 — 이 task 의 `→ READY` 전이 중 회수 표식(`RECLAIM_NOTE_PREFIX`,
  `"crash reclaim:"`)을 단 줄의 개수다. 그래서 **기록 파일을 지워도 셈은 0
  으로 돌아가지 않는다** — 셈의 자리가 그 파일이 아니기 때문이다. 전에는
  셈의 출처가 `_workspace/execution/` 자체였고, 그래서 `RECLAIMED` 파일을
  지우면 상한이 리셋됐다 (실측: `max_attempts=2` 인 task 에 환불 12회).

  *DB 쪽 보호를 과장하지 않는다.* 상태 DB 에는 `policy.DB_TAMPER` 가 걸려
  있지만 그것은 **모양을 보는 규칙 목록**이다 (실측: `policy.py` 의
  `DB_TAMPER` 는 `(정규식, 사유)` 쌍의 튜플이고, 명령 문자열에 그 정규식이
  걸릴 때 `state_tamper` 로 막는다). 그러므로 정확한 문장은 "상태 DB 는
  셸로 고칠 수 없다" 가 아니라 **"규칙에 걸리는 모양의 셸 명령이 막힌다"**
  이다. 앞 문장으로 읽으면 DB 를 위조 불가능한 근거로 착각하게 된다. 위
  단락의 주장은 그 착각에 기대지 않는다 — 파일을 지워도 셈이 줄지 않는
  이유는 DB 가 난공불락이어서가 아니라 셈이 거기 없기 때문이다.

  *상한이 실제로 묶는 것.* 한 task 가 이 모듈을 통해 받을 수 있는 환불의
  **총 횟수**다 — 진짜 crash 든 위조된 기록이든 구분 없이 `MAX_RECLAIMS`
  회. 넘으면 거부하고 사람에게 넘긴다.

  *상한이 묶지 못하는 것.* 위조 자체는 여전히 통한다. `RUNNING` 이고
  `attempts` 가 맞는 task 에 손으로 써 둔 기록 하나는, 그 pid 가 이미 죽어
  있으면 회수된다 — `acquire()` 를 부른 적이 없는 task 라도 그렇다 (실측).
  즉 이 모듈은 위조를 **막지 못하고 횟수만 묶는다.** 파일 원장
  (`_workspace/execution/*.json`)은 이제 근거가 아니라 **방증**이다: DB 셈과
  원장 셈이 다르면 작은 쪽을 고르지 않고 **거부한다.** 그래서 원장을 지우는
  것은 상한을 되돌리는 길이 아니라 그 task 의 회수를 통째로 막는 길이 된다
  (잃는 쪽으로 틀린다 — 이 모듈의 일관된 방향이다).

  *열린 채로 남는 것.* `_workspace/execution/` 이 셸로 쓸 수 있는 한, 위조
  기록을 **놓는 일 자체**는 막히지 않는다. 이것을 닫는 최소 패치는
  `policy.STATE_STORE_PATHS` 에 `"_workspace/execution/"` 한 줄을 더하는
  것이고 (실측: 그 한 줄이면 위 `rm -f` 가 `state_tamper` DENY 로 바뀐다),
  `policy.py` 는 헌법 파일이므로 **사람의 패치**다. 이 모듈은 그것을 대신하지
  않고, 대신한 척하지도 않는다.

  *다만 이 모듈이 기준선을 낮추지는 않는다 (실측).* 에이전트에게는 이 모듈
  없이도 더 센 길이 이미 있다 — `tasks.transition(..., attempts=0)` 을 부르는
  셸 명령은 `guard.inspect` 에서 ALLOW 다. 시도 예산을 되돌리는 능력은 이
  모듈이 새로 연 것이 아니며, 이 모듈을 지나는 길에는 오히려 판정·DB 대조·
  상한이 붙어 있다.

- **읽지 못한 기록 하나가 모든 task 를 막는다 (범위가 전역이다).** 깨진
  파일이 어느 task 의 것인지는 읽을 수 없으므로 좁힐 수 없고, 그래서
  `_assert_readable` 는 `_workspace/execution/` 에 읽지 못한 `*.json` 이
  하나라도 있으면 `acquire`·`unit_for_task`·`reclaim_count`(따라서
  `reclaim`·`provider_retry` 도)를 **그 파일과 무관한 task 에 대해서도**
  거부한다 (실측: 시험 `an_unreadable_ledger_stops_the_reclaim_count` 는
  다른 이름의 깨진 파일 하나로 멀쩡한 task 의 셈을 막는다). 닫는 쪽으로
  틀리는 선택이지만, 뒤집어 말하면 **파일 하나를 놓아 두는 것으로 이 모듈
  전체를 세울 수 있다**는 뜻이다. 위 "열린 채로 남는 것" 과 같은 뿌리이고,
  같은 최소 패치(`policy.STATE_STORE_PATHS` 한 줄)로 닫힌다.
- **provider 라고 말한 것이 사실인지 확인하지 못한다.** `classify()` 가 보는
  것은 **부르는 쪽이 건네준 신호**(`status`·`error`)다. 이 모듈은 HTTP 를
  걸지 않으므로 그 신호가 정말 저쪽에서 온 것인지 알 방법이 없다 —
  `provider_retry(conn, id, status=529)` 는 실제로는 구현이 터진 자리에서도
  부를 수 있다. 그래서 회수와 같은 방식으로 **횟수만 묶는다**
  (`MAX_PROVIDER_RETRIES`, 셈은 DB). 판정을 사실로 만드는 최소 패치는 요청
  계층이 응답 코드를 직접 이 함수에 넘기는 것이고, 그 계층은 아직 이
  저장소에 없다. 지금 이 함수가 주는 것은 "분류가 존재하고, 분류가 예산을
  가르고, 두 예산이 섞이지 않는다" 까지다.
- **이제 실행 경로가 지나간다** (ACP-0011). `harness/cli.py` 가
  `task start` 에서 `sweep()` 과 `acquire()` 를, `task verify`/`task block`
  에서 `release()` 를, `_pick_task()` 에서 `heartbeat()` 를 부른다. 부르는
  곳은 `cli.py` **하나**이고 그 파일은 헌법 파일이다 (실측: 시험
  `test_only_the_cli_and_execution_authority_call_this_module`). 그 전까지 이 모듈은
  **부를 수 있는 판정**이었지 지나가는 관문이 아니었다.
- **`recovery` 에 의도적으로 얹혀 있다.** 같은 질문에 더 약한 답을 새로
  만들면 약한 쪽이 통로가 된다. 그래서 네 곳을 그대로 쓴다 —
  `recovery._assert_descendant`(취득 시점의 출처 확인),
  `recovery._assert_pid`(pid 모양 검사; `acquire`·`liveness` 둘 다),
  `recovery.process_identity`(신원 = `/proc/<pid>/stat` 22번 필드),
  `recovery.PROC_DIR`(신원을 읽는 자리 — 시험이 이것을 갈아끼워 "`/proc` 이
  없는 플랫폼" 을 만든다). 밑줄 이름 둘에 기대는 것은 **의도된 결합**이다:
  recovery 가 그 판정을 바꾸면 이 모듈의 판정도 같이 바뀌어야 한다.
- **살아 있지만 멈춘(hang) worker 는 회수하지 않는다.** 판정 규율상 프로세스가
  살아 있으면 `ALIVE` 다. 멈춘 실행을 끊는 것은 다른 문제다.
- **`/proc` 이 없는 플랫폼에서는 아무것도 회수하지 않는다.** 모든 판정이
  `UNKNOWN` 이 된다. 기능이 조용히 넓어지는 것보다 조용히 닫히는 것이 낫다.
- **journal 은 side effect 를 관찰하지 못한다.** 아는 것은 `BEGIN` 을 적었다는
  사실과 `COMMIT` 을 적었다는 사실뿐이고, 그 사이에 세상이 정말 바뀌었는지는
  모른다. 그래서 `OPEN` 인 항목 앞에서 `apply_once()` 는 **거부한다** — 답은
  관찰에서만 온다(`resolve_open()`, 또는 그것을 부르는 `Step.probe`). 관찰을
  주지 않으면 그 run 은 그 자리에서 멈춘다 (실측: 시험
  `an_interrupted_effect_refuses_to_resume_on_its_own`).
- **잃는 쪽으로 틀린다 — 그리고 그 값을 실제로 치른다.** `BEGIN` 뒤 효과
  앞에서 끊기면 그 일은 관찰이 `NOT_APPLIED` 를 적어 주기 전까지 다시 되지
  않는다. 자동 재개만으로는 그 일이 영영 안 될 수 있다. 이것은 사고가 아니라
  선택이다 — 두 번 적용된 효과를 되돌리는 통로가 이 모듈에 없기 때문이다.
- **손상의 범위는 그 run 하나다 (단위 기록과 다르다).** 깨진 단위 기록은 누구
  것인지 읽을 수 없어서 `_assert_readable` 이 전부 닫지만, journal 은 **파일
  이름이 run 을 말한다.** 그래서 A 의 journal 이 깨져도 B 는 진행한다 (실측:
  시험 `a_damaged_journal_does_not_stop_a_different_run`). 좁힐 근거가 있을
  때만 좁힌다.
- **서명 사슬은 위조를 막지 못한다. 손상을 숨기지 못하게 할 뿐이다.** `sig` 는
  비밀 없는 sha256 사슬이므로, 줄을 지우거나 순서를 바꾸거나 내용을 고치면
  읽기가 거부되지만(실측), journal 전체를 처음부터 다시 서명해 쓰는 것은
  그대로 통한다. `_workspace/execution/` 은 셸로 쓸 수 있는 자리이므로(위
  "열린 채로 남는 것" 과 같은 뿌리, 같은 최소 패치
  `policy.STATE_STORE_PATHS`) 이 사슬을 위조 방지로 읽지 마라. 사슬이 실제로
  주는 것은 **부분 손상이 조용히 지나가지 않는다** 는 것 하나다.
- **끝에서 잘린 journal 은 잘렸다는 것을 모른다.** 사슬이 앞에서 뒤로
  이어지므로 마지막 줄을 지우는 것은 그 줄을 처음부터 안 쓴 것과 구별되지
  않는다. 잘린 것이 `COMMIT` 이면 그 키는 `OPEN` 이 되어 재개가 멈추지만(닫는
  쪽), 잘린 것이 `BEGIN` 이면 `ABSENT` 가 되어 그 효과는 **다시 적용된다**
  (여는 쪽). 이것이 이 모듈의 가장 큰 구멍이고 사슬로는 닫히지 않는다 (실측:
  닫는 쪽은 시험 `truncation_from_the_end_is_not_detectable`, 여는 쪽은 시험
  `truncating_a_begin_makes_the_effect_run_again` — 이미 난 효과의 `BEGIN` 을
  끝에서 지우면 재개가 같은 효과를 한 번 더 부르는 것을 세상에서 잰다).
  **다만 crash 는 이 모양을 만들지 못한다** — `fsync` 가 돌아온 줄은 프로세스가
  죽어도 남고, 쓰다 만 줄은 "마지막 줄이 개행으로 끝나지 않는다" 에서 걸린다.
  손으로 지웠을 때의 구멍이고, 위 "열린 채로 남는 것" 과 같은 뿌리·같은 최소
  패치(`policy.STATE_STORE_PATHS`)다.
- **같은 run 을 둘이 동시에 열면 — 잠금이 덮는 자리와 덮지 못하는 자리.**

  `seq` 는 지금 있는 줄 수에서 온다. 그래서 "읽어서 세고 → 덧쓴다" 가 떨어져
  있으면 같은 run 을 함께 시작한 두 프로세스가 둘 다 빈 journal 을 보고 둘 다
  같은 `seq` 로 열고 **둘 다 효과를 부른다.** 좁은 창이 아니다 — 잠금이 없던
  판에서 60회 중 53회가 그랬고, 그 53회의 journal 은 같은 `seq` 가 두 줄이라
  이후 **영원히 읽히지 않았다** (실측: 시험
  `two_processes_starting_together_apply_the_effect_once` 를 잠금 없는 판에서
  돌렸을 때. 지금 판에서는 60회 모두 세상이 한 줄이고 journal 이 읽힌다).

  그래서 `record_begin`·`record_commit`·`resolve_open` 은 읽기와 덧쓰기를
  `_journal_lock`(그 journal 파일에 건 `fcntl.flock(LOCK_EX)`) 안에서 한
  덩어리로 한다. 늦게 온 쪽은 `OPEN` 을 보고 **거부된다** (실측: 같은 시험이
  60회 내내 한 쪽만 끝까지 가는 것을, 그리고 시험
  `the_loser_of_a_race_is_refused_not_duplicated` 가 진 쪽의 거부 문구를
  잰다). 거부는 일을 잃는 쪽이고, 이 모듈은 일관되게 그쪽으로 튼다.

  *잠금이 덮지 못하는 것 — 단일 기록자 전제는 사라지지 않는다.* 잠금은 효과가
  도는 동안은 잡고 있지 않다 (실측: 시험
  `the_lock_is_not_held_while_the_effect_runs`. 잡고 있으면 그 잠금이 죽은
  프로세스와 함께 남아 뒤를 세운다). 그리고 journal 은 **지금 도는 중인 것**과
  **죽어서 남은 것**을 구별하지 못한다. 그래서 관찰(`probe`)을 든 두 번째
  실행이 `OPEN` 을 `NOT_APPLIED` 로 되돌리면 그 효과는 도는 것과 함께 두 번
  난다 (실측: 시험 `an_observation_reopens_a_key_that_is_still_in_flight`).
  `apply_once` 의 "많아야 한 번" 은 **run 하나에 기록자가 하나**일 때의
  약속이고, 그 전제를 세워 주는 층은 아직 없다 — `acquire()` 도 살아 있는
  단위를 읽고 나서 적으므로 그 사이에 끼어들면 lease 가 둘 나가고 (실측:
  시험 `the_lease_does_not_establish_the_single_writer_either`),
  `apply_once`·`run_plan` 은 임의의 `run_id` 를 받으며 lease 를 보지 않는다.
  전제 없이 이 잠금이 주는 것은 **중복 대신 거부**까지다.

  *`flock` 이 없으면 적지 않는다.* 단일 기록자를 세우지 못하는 채로 적으면
  같은 `seq` 가 두 줄이 되고 그 run 은 그때부터 읽히지 않는다. 그래서
  `fcntl` 이 없는 플랫폼에서는 journal 쓰기를 **거부한다** (실측: 시험
  `a_platform_without_flock_does_not_write_the_journal`). `/proc` 이 없으면
  아무것도 회수하지 않는 것과 같은 방향이다 — 조용히 넓어지는 것보다 조용히
  닫히는 것이 낫다. 같은 파일을 보는 프로세스들 사이의 잠금이므로, 이 약속은
  한 파일 시스템 안에서만 성립한다.

- **한 줄을 다 적지 못하면 이어 적는다.** `os.write` 의 반환값을 버리고
  `fsync` 로 넘어가면 마지막 줄이 찢어진 채 디스크에 남고, 그 run 은 이후
  영원히 "적다가 끊긴 줄" 로 거부되면서 원인을 crash 라고 **잘못** 말한다.
  그래서 남은 만큼 이어 쓰고, 한 바이트도 나아가지 못하면 거부한다 (실측:
  시험 `a_short_write_is_finished_instead_of_leaving_a_torn_line`,
  `a_write_that_does_not_advance_is_refused_not_ignored`).

- **그 이어쓰기는 `os.write` 가 *돌아왔을 때*만 덮는다.** 절반을 내보낸 뒤
  예외가 나면 이어 쓸 자리가 없고, 막으려던 찢어진 줄이 그대로 남는다 (실측:
  시험 `a_write_that_raises_midline_leaves_the_torn_line_it_was_meant_to_prevent`
  — 한 줄의 절반을 쓰고 `OSError` 를 내면 그 run 은 이후 `journal_records()`
  에서 "마지막 줄이 끝나지 않았다" 로 **영원히** 거부되고, `apply_once` 도
  그 자리에서 멈춘다). 이 구멍은 `_append` 안에서 닫을 수 없다 — 어디까지
  나갔는지는 알지만 그 fd 가 아직 쓸 수 있는지는 모르기 때문이다. 닫으려면
  줄이 아니라 **파일 단위**로 원자적이어야 하고(임시 파일 + `os.replace`),
  그것은 append-only journal 이 아니라 다른 자료구조다.

- **잠금은 journal *파일*이 아니라 그 inode 에 걸린다.** 그래서 journal 을
  지우면 앞의 기록과 함께 **잠금의 근거도 사라진다.** 실측: 다른 프로세스가
  그 journal 에 `flock(LOCK_EX)` 를 쥐고 있는 동안 파일을 지우고 같은 이름을
  다시 열면 잠금이 곧바로 잡히고(경합이 없다), 그 뒤의 `apply_once` 는 빈
  journal 을 보고 이미 난 효과를 **한 번 더** 부른다 (시험
  `deleting_the_journal_drops_the_lock_that_was_protecting_it`). 위
  "끝에서 잘린 journal" 과 같은 뿌리이고 같은 최소 패치
  (`policy.STATE_STORE_PATHS`)로 닫힌다 — 사슬로도 잠금으로도 닫히지 않는다.

- **잠금을 기다리는 데에는 시간 제한도 진단도 없다.** `fcntl.flock(LOCK_EX)`
  는 `LOCK_NB` 없이 부르므로, 앞사람이 놓을 때까지 그냥 기다린다. 실측:
  다른 프로세스가 1.0초 동안 쥐고 있으면 `record_begin` 은 그 1.0초를 고스란히
  기다리고 그동안 아무 말도 남기지 않는다 (시험
  `a_held_lock_makes_the_writer_wait_with_no_diagnostic`). 쥔 쪽이 영영 놓지
  않으면 영영 기다린다 — 이 모듈에는 그 상태를 끊는 장치가 없다. 끊는 것은
  `harness/governor.py` 의 kill switch 이고, 그것도 **등록된 자손**에만 닿는다.

- **journal 에는 payload 를 적지 않는다.** 적는 것은 `payload_digest`(canonical
  JSON 의 sha256 앞 16 hex)뿐이다. 그래서 journal 만 보고 효과를 **재구성할 수
  없다** — 이 모듈은 재개를 돕지, 재실행을 대신하지 않는다.
- **key 는 canonical JSON 이 같으면 같다.** dict 키 순서가 달라도, 프로세스가
  달라도 같은 키다(실측: 다른 `PYTHONHASHSEED` 의 자식 프로세스에서 같은 값).
  뒤집으면 JSON 에서 구분되지 않는 것은 이 모듈에서도 구분되지 않는다 —
  튜플 `("a",)` 와 리스트 `["a"]` 는 **같은 키**다(실측). JSON 으로 굳지 않는
  내용은 키를 만들지 않고 거부한다.
- **run id 가 바뀌면 중복 방지도 없다.** journal 은 run 마다 한 파일이므로,
  재개할 때 다른 `run_id` 로 열면 그 journal 은 비어 있고 모든 효과가 다시
  적용된다. `run_id_for_task()` 가 attempt 를 넣지 않고 task 번호만 넣는 이유가
  그것이다 — attempt 1 에 적용된 효과를 attempt 2 가 다시 하지 않게 하려면
  **두 attempt 가 같은 journal 을 봐야 한다.** 같은 run id 를 다시 여는 것은
  부르는 쪽의 책임이고, 이 모듈은 그것을 강제하지 못한다.

## 상태

    ACTIVE ──(release)──▶ RELEASED      정상 종료. 회수 대상이 아니다.
       └────(reclaim)───▶ RECLAIMED     죽었다고 판정돼 되돌려졌다.

**provider 재시도는 단위 상태를 새로 만들지 않는다.** 만들려면 "그 실행은
끝났다" 고 말해야 하는데, provider 재시도에는 그것을 뒷받침할 사실이 없다
(프로세스는 살아 있을 수도 있다). 근거 없이 단위를 접으면 같은 task 에 두
번째 lease 가 나갈 수 있고, 그것이 lease 가 막으려던 바로 그 일이다. 그래서
`provider_retry()` 는 살아 있는 단위가 있으면 **거부한다** — 먼저
`release()` 하거나(정상 종료), 죽었으면 판정에 맡기라는 뜻이다.

**side effect 하나의 상태는 journal 을 접어서 얻는다.** 따로 적어 두지 않는다.

    ABSENT ──(BEGIN)──▶ OPEN ──(COMMIT)──────────────▶ DONE
                          │                             ▲
                          ├─(OBSERVE: APPLIED)──────────┘
                          └─(OBSERVE: NOT_APPLIED)──▶ ABSENT  다시 할 수 있다

`OPEN` 에서 나가는 길 셋 중 둘은 **관찰**이다. 접힘이 이 그림에서 벗어나면
(연 적 없는 키의 `COMMIT`, 이미 닫힌 키의 `BEGIN`) journal 이 정합하지 않은
것이고, 그때는 재개하지 않는다.

기록은 `_workspace/execution/<unit-id>.json` 이고 지우지 않는다 — 회수 이력이
곧 "이 시도는 소비된 것이 아니라 회수된 것" 이라는 **방증**이다 (근거는 DB
쪽 전이 기록이다. 위 한계 절을 보라). 지우면 셈이 어긋나 그 task 의 회수가
막힌다.
"""

from __future__ import annotations

import hashlib
import json
import math
import os
import re
import sqlite3
import uuid
from collections import namedtuple
from contextlib import contextmanager
from datetime import datetime, timedelta, timezone
from pathlib import Path

try:                                   # POSIX 파일 잠금. 없는 플랫폼에서는 닫는다.
    import fcntl
except ImportError:                    # pragma: no cover - 이 저장소는 POSIX 다
    fcntl = None

from . import db, recovery, states, tasks

__all__ = [
    "DurableError",
    "session_anchor",
    "EXECUTION_DIR",
    "ACTIVE",
    "RELEASED",
    "RECLAIMED",
    "ALIVE",
    "DEAD",
    "UNKNOWN",
    "PROVIDER",
    "IMPLEMENTATION",
    "RETRY_SCHEDULED",
    "ESCALATED",
    "DEFAULT_LEASE_SECONDS",
    "MAX_RECLAIMS",
    "MAX_PROVIDER_RETRIES",
    "PROVIDER_STATUSES",
    "PROVIDER_ERRORS",
    "PROVIDER_BACKOFF_BASE_SECONDS",
    "PROVIDER_BACKOFF_FACTOR",
    "PROVIDER_BACKOFF_CAP_SECONDS",
    "RETRY_AFTER_CAP_SECONDS",
    "PROVIDER_BLOCK_REASON",
    "RECLAIM_NOTE_PREFIX",
    "PROVIDER_NOTE_PREFIX",
    "Judgement",
    "execution_dir",
    "unit_path",
    "acquire",
    "heartbeat",
    "release",
    "load_unit",
    "scan_units",
    "list_units",
    "unreadable_units",
    "active_units",
    "unit_for_task",
    "lease_remaining",
    "liveness",
    "judge",
    "is_dead",
    "reclaim",
    "reclaim_count",
    "db_reclaim_count",
    "ledger_reclaim_count",
    "reclaims",
    "sweep",
    "classify",
    "backoff_seconds",
    "provider_retry_count",
    "provider_retry",
    "JOURNAL_DIR",
    "BEGIN",
    "COMMIT",
    "OBSERVE",
    "JOURNAL_PHASES",
    "ABSENT",
    "OPEN",
    "DONE",
    "APPLIED",
    "SKIPPED",
    "NOT_APPLIED",
    "OBSERVATIONS",
    "Step",
    "idempotency_key",
    "step_key",
    "run_id_for_task",
    "begin_runtime_assignment",
    "end_runtime_assignment",
    "runtime_assignment_liveness",
    "list_runtime_assignments",
    "journal_dir",
    "journal_path",
    "journal_records",
    "journal_state",
    "effect_status",
    "record_begin",
    "record_commit",
    "resolve_open",
    "apply_once",
    "run_plan",
    "cursor",
]

#: 실행 단위 기록이 사는 자리. `_workspace/workers/` 도 `lkg*` 도 아닌 **새**
#: 디렉터리다 — 그 자리들은 각각 Supervisor 와 승격 엔진의 것이고, 남의 자리에
#: 얹으면 두 장치의 한계가 서로에게 옮는다.
EXECUTION_DIR = "_workspace/execution"

ACTIVE = "ACTIVE"
RELEASED = "RELEASED"
RECLAIMED = "RECLAIMED"
UNIT_STATES = (ACTIVE, RELEASED, RECLAIMED)

RUNTIME_ACTIVE = "ACTIVE"
RUNTIME_ENDED = "ENDED"
RUNTIME_DIR = EXECUTION_DIR + "/runtime"

ALIVE = "ALIVE"
DEAD = "DEAD"
UNKNOWN = "UNKNOWN"

#: 실패의 출처. **이 판정에 `UNKNOWN` 은 없다** — 모르면 `IMPLEMENTATION` 이다.
PROVIDER = "PROVIDER"
IMPLEMENTATION = "IMPLEMENTATION"

#: `provider_retry()` 의 결과. 물러섰거나(재시도 예약) 사람에게 올라갔거나.
RETRY_SCHEDULED = "RETRY_SCHEDULED"
ESCALATED = "ESCALATED"

#: lease 기본 길이(초). heartbeat 없이 이만큼 지나면 "약속이 끊겼다" 로 본다.
#: 끊긴 것만으로는 죽은 것이 아니다 — 프로세스 사실 확인이 함께 있어야 한다.
DEFAULT_LEASE_SECONDS = 300

#: task 하나가 받을 수 있는 회수 횟수 상한. 세는 자리는 **DB 의 `transitions`
#: 표**다 (`RECLAIM_NOTE_PREFIX` 참고) — 에이전트가 지울 수 있는 기록 파일을
#: 세면 상한이 아니라 장식이 된다. 무엇을 묶고 무엇을 못 묶는지는 모듈
#: docstring 의 "한계" 절에 적어 두었다.
MAX_RECLAIMS = 5

#: 회수가 DB 에 남기는 표식. `→ READY` 전이 note 의 맨 앞에 붙는다. 상한의
#: 셈은 이 표식을 단 전이 줄의 개수다. 바꾸면 과거 회수가 셈에서 사라지므로,
#: 이 문자열은 **기록 형식의 일부**다.
RECLAIM_NOTE_PREFIX = "crash reclaim:"

#: provider 장애 하나에 허용하는 재시도 횟수. `max_attempts` 와 **다른
#: 예산**이고 서로를 세지 않는다. 셈의 자리는 회수와 같은 `transitions` 표이며
#: 표식만 다르다(`PROVIDER_NOTE_PREFIX`).
#:
#: 값이 8 인 근거는 backoff 수열이다 — 5·10·20·40·80·160·300·300 초를 모두
#: 기다리면 약 15분이다. 그만큼 기다려도 저쪽이 살아나지 않으면 그것은
#: 재시도로 넘길 장애가 아니라 사람이 볼 장애다.
MAX_PROVIDER_RETRIES = 8

#: provider 쪽 실패로 **인정하는** HTTP 상태 코드. 닫힌 목록이고, 여기 없는
#: 코드는 provider 가 아니다 — 응답이 왔는데 이 목록 밖이면 (400·401·404·422
#: 같은) 우리가 보낸 것의 문제이지 저쪽의 과부하가 아니다.
#: 529 는 Anthropic API 의 `overloaded_error` 다 (이 task 의 출발점).
PROVIDER_STATUSES = frozenset({429, 500, 502, 503, 504, 529})

#: provider 쪽 실패로 인정하는 예외. `ConnectionError` 는
#: `ConnectionResetError`·`BrokenPipeError`·`ConnectionAbortedError` 를 모두
#: 덮고, `http.client.RemoteDisconnected` 도 그 부분형이다. 응답을 받지 못한
#: 실패만 여기 있다 — 받고 나서 터진 것은 우리 코드가 터진 것이다.
PROVIDER_ERRORS = (ConnectionError, TimeoutError)

#: backoff 수열: `base * factor**n` 을 `cap` 에서 자른다. 결정적이다(지터 없음).
PROVIDER_BACKOFF_BASE_SECONDS = 5.0
PROVIDER_BACKOFF_FACTOR = 2.0
PROVIDER_BACKOFF_CAP_SECONDS = 300.0

#: 서버가 준 `Retry-After` 도 여기서 자른다. 헤더 하나로 실행을 무한정 세워
#: 둘 수는 없다. 계산된 backoff 의 상한(`PROVIDER_BACKOFF_CAP_SECONDS`)보다
#: 크게 잡는 이유: 저쪽이 명시적으로 말한 시간은 우리 추측보다 낫다.
RETRY_AFTER_CAP_SECONDS = 3600.0

#: provider 재시도가 DB 에 남기는 표식. 회수 표식과 **문자열이 달라야** 두
#: 예산이 서로를 세지 않는다. 바꾸면 과거 재시도가 셈에서 사라지므로 이
#: 문자열도 기록 형식의 일부다.
PROVIDER_NOTE_PREFIX = "provider retry:"

#: 예산 소진으로 사람 앞에 세울 때 `blocked_reason` 의 앞머리. 새 결정을
#: 만들지 않는다 — `BLOCKED` 은 이미 있는 어휘이고 해제는 사람의 일이다.
PROVIDER_BLOCK_REASON = "provider 재시도 예산 소진"

#: 단위 id 로 쓸 수 있는 모양. 경로 성분이 되므로 좁게 잡는다.
UNIT_ID_RE = re.compile(r"[A-Za-z0-9][A-Za-z0-9._-]{0,63}\Z")

#: side effect journal 이 사는 자리. 실행 단위 기록과 같은 지붕 아래 두되
#: **하위 디렉터리**다 — `scan_units()` 의 `glob("*.json")` 은 재귀하지 않으므로
#: journal 파일(`*.jsonl`)이 단위 기록으로 잘못 읽히지 않는다.
JOURNAL_DIR = EXECUTION_DIR + "/journal"

#: run id 로 쓸 수 있는 모양. 단위 id 와 같은 규율이다 — 경로 성분이 된다.
RUN_ID_RE = re.compile(r"[A-Za-z0-9][A-Za-z0-9._-]{0,63}\Z")

#: journal 한 줄의 종류.
BEGIN = "BEGIN"        #: 이 효과를 지금부터 한다 (효과보다 **먼저** 적힌다)
COMMIT = "COMMIT"      #: 그 효과가 끝났다
OBSERVE = "OBSERVE"    #: 열린 채 끊긴 효과를 **관찰해서** 답을 적는다
JOURNAL_PHASES = (BEGIN, COMMIT, OBSERVE)

#: journal 을 접어서 얻는 효과 하나의 상태.
ABSENT = "ABSENT"      #: 흔적이 없다. 해도 된다.
OPEN = "OPEN"          #: BEGIN 만 있다. **적용됐는지 알 수 없다** — 재개하지 않는다.
DONE = "DONE"          #: 적용된 것으로 기록돼 있다. 건너뛴다.

#: `apply_once()` 의 결과. 했거나, 이미 돼 있어서 건너뛰었거나.
APPLIED = "APPLIED"
SKIPPED = "SKIPPED"

#: 관찰이 말할 수 있는 것. `APPLIED` 는 위와 같은 낱말이다 — "적용됐다" 는
#: 사실은 그것을 우리가 했든 앞의 죽은 실행이 했든 같은 사실이기 때문이다.
NOT_APPLIED = "NOT_APPLIED"
OBSERVATIONS = (APPLIED, NOT_APPLIED)

#: idempotency key 의 모양. `apply_once()` 는 이 모양만 받는다 — 아무 문자열이나
#: 받으면 "내용에서 온 이름" 이라는 성질이 부르는 쪽의 예의에 달리게 된다.
KEY_RE = re.compile(r"k[0-9a-f]{32}\Z")

#: journal 한 줄에 반드시 있어야 하는 칸과 그 형.
JOURNAL_FIELDS = (("seq", int), ("at", str), ("phase", str),
                  ("key", str), ("sig", str))

Judgement = namedtuple("Judgement", "verdict reason")

#: 재개 가능한 계획의 한 칸. `name`·`payload` 가 **키를 만드는 내용**이고
#: `run` 은 효과, `probe` 는 "이미 적용돼 있는가" 를 세상에 묻는 관찰이다
#: (없으면 열린 채 끊긴 자리에서 멈춘다).
Step = namedtuple("Step", "name payload run probe",
                  defaults=(None, None, None))


class DurableError(RuntimeError):
    """실행 단위 규율이 받아들일 수 없는 것. fail-closed."""


# ------------------------------------------------------------------ 경로·시각


def _root(root) -> Path:
    return Path(root).resolve() if root is not None else db.project_root()


def execution_dir(root=None) -> Path:
    return _root(root) / EXECUTION_DIR


def unit_path(unit_id, root=None) -> Path:
    """`_workspace/execution/<unit-id>.json`. 디렉터리 밖 이름은 거부한다."""
    name = str(unit_id)
    if not UNIT_ID_RE.fullmatch(name):
        raise DurableError(f"거부: 실행 단위 id 로 쓸 수 없는 이름 — {unit_id!r}")
    home = execution_dir(root)
    path = (home / f"{name}.json").resolve()
    if path.parent != home.resolve():
        raise DurableError(f"거부: 실행 기록 디렉터리 밖이다 — {path}")
    return path


def _now() -> datetime:
    return datetime.now(timezone.utc)


def _iso(moment: datetime) -> str:
    return moment.astimezone(timezone.utc).isoformat()


def _parse(text) -> datetime | None:
    """ISO 시각을 읽는다. 읽지 못하면 `None` — 그것은 **판정 불가**다."""
    if not isinstance(text, str) or not text:
        return None
    try:
        moment = datetime.fromisoformat(text)
    except ValueError:
        return None
    return moment if moment.tzinfo else moment.replace(tzinfo=timezone.utc)


def _read(path: Path) -> dict:
    try:
        data = json.loads(Path(path).read_text(encoding="utf-8"))
    except (OSError, ValueError) as exc:
        raise DurableError(f"거부: 실행 기록을 읽지 못했다 — {path}: {exc}") from exc
    if not isinstance(data, dict):
        raise DurableError(f"거부: 실행 기록이 객체가 아니다 — {path}")
    return data


def _write(path: Path, payload: dict) -> None:
    """원자적으로 적는다. 반쯤 적힌 기록은 기록이 아니다."""
    path = Path(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_name(path.name + ".tmp")
    tmp.write_text(json.dumps(payload, ensure_ascii=False, sort_keys=True,
                              indent=2) + "\n", encoding="utf-8")
    os.replace(tmp, path)


def _event(entry: dict, event: str, detail: str = "") -> None:
    entry.setdefault("events", []).append(
        {"at": db.now(), "event": event, "detail": str(detail)[:400]})


def _save(entry: dict, root) -> dict:
    _write(unit_path(entry["id"], root), entry)
    return entry


def runtime_assignment_dir(root=None) -> Path:
    return _root(root) / RUNTIME_DIR


def runtime_assignment_path(assignment_id, root=None) -> Path:
    name = str(assignment_id)
    if not UNIT_ID_RE.fullmatch(name):
        raise DurableError(
            f"거부: runtime assignment id 로 쓸 수 없는 이름 — {assignment_id!r}")
    home = runtime_assignment_dir(root)
    path = (home / f"{name}.json").resolve()
    if path.parent != home.resolve():
        raise DurableError(f"거부: runtime assignment 디렉터리 밖이다 — {path}")
    return path


@contextmanager
def _runtime_lock(assignment_id, root=None):
    """Serialize updates of one independent runtime-assignment record."""
    if fcntl is None:
        raise DurableError(
            "거부: 이 플랫폼에는 flock 이 없다 — runtime assignment 를 적지 않는다")
    path = runtime_assignment_path(assignment_id, root)
    lock = path.with_suffix(path.suffix + ".lock")
    lock.parent.mkdir(parents=True, exist_ok=True)
    fd = os.open(lock, os.O_CREAT | os.O_RDWR, 0o600)
    try:
        fcntl.flock(fd, fcntl.LOCK_EX)
        yield
    finally:
        fcntl.flock(fd, fcntl.LOCK_UN)
        os.close(fd)


def _runtime_text(value, field: str, *, optional: bool = False) -> str | None:
    if value is None and optional:
        return None
    text = str(value or "").strip()
    if not text:
        if optional:
            return None
        raise DurableError(f"거부: runtime assignment {field} 가 비어 있다")
    if len(text) > 160:
        raise DurableError(f"거부: runtime assignment {field} 가 너무 길다")
    return text


def begin_runtime_assignment(task_id: int, *, agent_manifest_id: str,
                             root=None, run_id: str | None = None,
                             provider: str | None = None,
                             role: str | None = None, pid=None,
                             worker_uid: int | None = None,
                             process_start_key: str | None = None,
                             workspace_id: str | None = None,
                             source_fingerprint: str | None = None,
                             launcher_execution_id: str | None = None,
                             project_source_root: Path | None = None) -> dict:
    """Record one actual Agent invocation inside an existing task lease.

    Selection is not execution.  Call this immediately before the provider
    runtime is invoked.  The ExecutionUnit remains the task/attempt owner;
    this sidecar record only names the concrete runtime actor and assignment.
    """
    unit = unit_for_task(int(task_id), root=root)
    if unit is None:
        raise DurableError(
            f"거부: task #{int(task_id)} 에 ACTIVE ExecutionUnit 이 없다")
    manifest = _runtime_text(agent_manifest_id, "agent_manifest_id")
    run = _runtime_text(run_id, "run_id", optional=True)
    provider_name = _runtime_text(provider, "provider", optional=True)
    role_name = _runtime_text(role, "role", optional=True)
    number = recovery._assert_pid(os.getpid() if pid is None else pid)
    identity = _identity(number)
    if identity is None:
        raise DurableError(
            f"거부: 이 플랫폼에서는 runtime pid 신원을 확인할 수 없다 — {number}")
    if not identity:
        raise DurableError(f"거부: runtime process 가 존재하지 않는다 — pid {number}")
    _assert_owned(number)
    if worker_uid is not None:
        if not isinstance(worker_uid, int) or worker_uid < 1:
            raise DurableError("거부: Worker UID 가 올바르지 않다")
        try:
            actual_uid = os.stat(f"/proc/{number}").st_uid
        except OSError as exc:
            raise DurableError("거부: Worker process UID 를 확인할 수 없다") from exc
        if actual_uid != worker_uid or identity != process_start_key:
            raise DurableError("거부: launcher start identity 와 실제 Worker process 가 다르다")
        for value, name in ((workspace_id, "workspace_id"),
                            (source_fingerprint, "source_fingerprint"),
                            (launcher_execution_id, "launcher_execution_id")):
            _runtime_text(value, name)
    elif any(value is not None for value in
             (process_start_key, workspace_id, source_fingerprint,
              launcher_execution_id)):
        raise DurableError("거부: Worker 출처는 검증된 Worker UID 와 함께 기록해야 한다")
    project_source = None
    if project_source_root is not None:
        from . import db as harness_db, fingerprint
        from .source_root import for_task
        with harness_db.connect_readonly(root) as conn:
            expected = for_task(conn, Path(root), int(task_id))
        supplied = Path(project_source_root).resolve()
        if expected != supplied or expected == Path(root).resolve():
            raise DurableError("Project RuntimeAssignment source root mismatch")
        project_source = {
            "project_source_root": str(expected),
            "project_source_start_fingerprint": fingerprint.worktree_fingerprint(
                expected, project_source=True),
        }
    now = _iso(_now())
    item = {
        "assignment_id": f"ra_{uuid.uuid4().hex}",
        "runtime_instance_id": f"ri_{uuid.uuid4().hex}",
        "execution_unit_id": unit["id"],
        "agent_manifest_id": manifest,
        "task_id": int(task_id),
        "attempt_number": int(unit["attempt"]),
        "run_id": run,
        "provider": provider_name,
        "role": role_name,
        "lifecycle": RUNTIME_ACTIVE,
        "started_at": now,
        "ended_at": None,
        "runtime_pid": number,
        "runtime_pid_key": identity,
    }
    if worker_uid is not None:
        item.update({"worker_uid": worker_uid,
                     "workspace_id": workspace_id,
                     "source_fingerprint": source_fingerprint,
                     "launcher_execution_id": launcher_execution_id})
    if project_source is not None:
        item.update(project_source)
    with _runtime_lock(item["assignment_id"], root=root):
        current = load_unit(unit["id"], root=root)
        if current.get("state") != ACTIVE or current.get("task_id") != int(task_id):
            raise DurableError("거부: runtime 시작 전에 ExecutionUnit 이 더 이상 ACTIVE 가 아니다")
        path = runtime_assignment_path(item["assignment_id"], root)
        if path.exists():
            raise DurableError("거부: runtime assignment id 가 이미 존재한다")
        _write(path, item)
    return dict(item)


def list_runtime_assignments(*, root=None) -> list[dict]:
    home = runtime_assignment_dir(root)
    if not home.is_dir():
        return []
    records = []
    for path in sorted(home.glob("*.json")):
        item = _read(path)
        if item.get("assignment_id") != path.stem:
            raise DurableError(
                f"거부: runtime assignment id 가 파일 이름과 다르다 — {path.name}")
        records.append(item)
    return records


def runtime_assignment_liveness(item: dict) -> Judgement:
    """Whether the process that opened this runtime record is still itself."""
    if item.get("lifecycle") != RUNTIME_ACTIVE:
        return Judgement(UNKNOWN, "runtime assignment 가 ACTIVE 가 아니다")
    try:
        number = recovery._assert_pid(item.get("runtime_pid"))
    except recovery.RecoveryError as exc:
        return Judgement(UNKNOWN, f"runtime pid 를 읽지 못했다 — {exc}")
    recorded = str(item.get("runtime_pid_key") or "")
    if not recorded:
        return Judgement(UNKNOWN, "runtime 시작 시점의 process identity 가 없다")
    current = _identity(number)
    if current is None:
        return Judgement(UNKNOWN, "이 플랫폼에서는 runtime pid 신원을 확인할 수 없다")
    if current == "":
        return Judgement(DEAD, f"runtime process 가 사라졌다 — pid {number}")
    if current != recorded:
        return Judgement(DEAD, f"runtime pid 가 재사용됐다 — {number}")
    return Judgement(ALIVE, f"runtime process 가 살아 있다 — pid {number}")


def end_runtime_assignment(unit_id, assignment_id: str, *, root=None,
                           terminal_status: str,
                           provider_failure: bool = False,
                           provider_session_ref: str | None = None) -> dict:
    """Close one actual invocation. Repeating the same close is idempotent."""
    assignment = _runtime_text(assignment_id, "assignment_id")
    status = _runtime_text(terminal_status, "terminal_status")
    with _runtime_lock(assignment, root=root):
        item = _read(runtime_assignment_path(assignment, root))
        if item.get("execution_unit_id") != str(unit_id):
            raise DurableError("거부: runtime assignment 의 ExecutionUnit owner 가 다르다")
        if item.get("lifecycle") == RUNTIME_ENDED:
            if (item.get("terminal_status") == status
                    and bool(item.get("provider_failure")) == bool(provider_failure)
                    and item.get("provider_session_ref") == provider_session_ref):
                return dict(item)
            raise DurableError("거부: 이미 종료된 runtime assignment 의 결론이 다르다")
        if item.get("lifecycle") != RUNTIME_ACTIVE:
            raise DurableError("거부: 알 수 없는 runtime assignment lifecycle")
        item["lifecycle"] = RUNTIME_ENDED
        item["ended_at"] = _iso(_now())
        item["terminal_status"] = status
        item["provider_failure"] = bool(provider_failure)
        item["provider_session_ref"] = provider_session_ref
        if item.get("project_source_root"):
            from . import db as harness_db, fingerprint
            from .source_root import for_task
            with harness_db.connect_readonly(root) as conn:
                expected = for_task(conn, Path(root), int(item["task_id"]))
            if str(expected) != item["project_source_root"]:
                raise DurableError("Project source binding changed during execution")
            item["project_source_end_fingerprint"] = (
                fingerprint.worktree_fingerprint(expected, project_source=True))
        _write(runtime_assignment_path(assignment, root), item)
        return dict(item)


# -------------------------------------------------------------- 소유권 확인


def _assert_owned(pid: int) -> str:
    """이 pid 를 **이 프로세스가 책임질 수 있는가.**

    자기 자신이거나 자기 자손이어야 한다. `recovery._assert_descendant` 를
    그대로 쓴다 — 같은 질문에 더 약한 답을 새로 만들면 약한 쪽이 통로가 된다.
    등록이 아무 pid 에나 열려 있으면 "죽은 단위만 회수한다" 는 관문이 아무것도
    막지 못한다(아무 pid 나 적어 두고 그것이 죽기를 기다리면 된다).
    """
    if pid == os.getpid():
        return "self"
    try:
        recovery._assert_descendant(pid)
    except recovery.RecoveryError as exc:
        raise DurableError(
            f"거부: 이 프로세스가 책임질 수 있는 pid 가 아니다 — {pid}\n  {exc}"
        ) from exc
    return "descendant"


def session_anchor(pid=None) -> dict | None:
    """이 실행을 띄운 **오래 사는 주체**를 조상 사슬에서 찾는다.

    ## 규칙은 하나다 — 내 세션 밖에 있는 가장 가까운 조상

    자율 실행에서 명령 하나는 **자기 세션에 격리돼** 뜬다(`setsid`). 그래서
    "내 세션을 벗어나는 첫 조상" 은 정확히 그 명령을 띄운 주체다. 이 저장소
    에서 실제로 잰 사슬:

        python(cli)  sess 4120805
        bash -c      sess 4120805   (세션 리더, 명령과 함께 죽는다)
        claude       sess  342891   <- 세션이 다르다. **닻**. 그때 4.9일째였다
        bash         sess  342891
        tmux         sess  342890   (ppid 1)

    ## 왜 인자로 받지 않는가

    pid 를 받으면 두 길이 함께 열린다 — 곧 죽을 pid 를 적어 두고 회수(=시도
    환불)를 받는 길, 영원히 사는 pid 를 적어 두고 회수를 막는 길.
    `_assert_owned` 가 막는 것이 바로 그것이다. 조상 사슬과 세션 경계는
    커널이 정하고 이 프로세스가 바꿀 수 없으므로, **고를 수 없는 값**이다.

    ## 무엇을 닻으로 쓰지 않는가

    pid 1 의 직계 자식(데몬·고아 뿌리, 위 사슬의 `tmux`)에는 매지 않는다.
    그런 것은 사람이 로그아웃해도 남아서, 거기 매인 단위는 **영영 회수되지
    않는다.** 닻을 찾지 못하면 `None` 이고 그때는 취득 프로세스 자신이
    주체다 — 예전 그대로다. 판정하지 못한 것을 지어내지 않는다.
    """
    number = recovery._assert_pid(os.getpid() if pid is None else pid)
    try:
        mine = os.getsid(number)
    except (OSError, AttributeError):
        return None                       # 세션을 묻지 못하면 닻이 없다
    fields = recovery._proc_stat_fields(number)
    if not fields:
        return None
    current, seen = int(fields[1]), {number}
    while current > 1 and current not in seen:
        seen.add(current)
        fields = recovery._proc_stat_fields(current)
        if not fields:
            return None                   # 사슬을 끝까지 읽지 못했다
        parent, session = int(fields[1]), int(fields[3])
        if session != mine:
            if parent <= 1:
                return None               # 데몬 뿌리에는 매지 않는다
            return {"pid": current, "key": f"starttime:{fields[19]}"}
        current = parent
    return None


def _identity(pid: int) -> str | None:
    """지금 그 pid 의 신원. 없으면 `""`, **판정하지 못하면 `None`.**"""
    try:
        return recovery.process_identity(pid)
    except recovery.RecoveryError:
        return None


# ------------------------------------------------------------------ 취득·갱신


def acquire(conn: sqlite3.Connection, task_id: int, *, root=None, pid=None,
            lease_seconds: int = DEFAULT_LEASE_SECONDS,
            owner: str = "implementer", claim_id: str | None = None) -> dict:
    """`RUNNING` 인 task 하나에 실행 단위를 연다.

    `tasks.start()` 가 이미 `attempts` 를 한 칸 올린 뒤에 부르는 것이 정상
    순서다. 그래서 지금 값(`attempts`)이 이 단위가 쓰고 있는 시도이고,
    `attempts - 1` 이 회수 시 복원할 값(`attempts_before`)이다. 두 값을 여기서
    함께 박아 두는 이유는, 죽은 뒤에는 무엇을 되돌려야 하는지 물어볼 상대가
    없기 때문이다.
    """
    task = tasks.resolve_task(conn, task_id)
    if task["status"] != states.RUNNING:
        raise DurableError(
            f"거부: task #{task_id} 는 {task['status']} 다. "
            f"{states.RUNNING} 인 실행에만 lease 를 준다.")
    attempt = int(task["attempts"])
    if attempt < 1:
        raise DurableError(
            f"거부: task #{task_id} 의 attempts 가 {attempt} 다. "
            "start() 를 거치지 않은 실행에는 회수할 시도가 없다.")
    if not isinstance(lease_seconds, int) or isinstance(lease_seconds, bool) \
            or lease_seconds < 0:
        raise DurableError(f"거부: lease 길이는 0 이상 정수여야 한다 — {lease_seconds!r}")

    live = unit_for_task(task_id, root=root)
    if live is not None:
        raise DurableError(
            f"거부: task #{task_id} 에 이미 살아 있는 실행 단위가 있다 — {live['id']}\n"
            "  같은 task 를 둘이 동시에 밀지 않게 하는 것이 lease 의 목적이다.")

    #: 신원(사실)을 먼저 읽고, 그다음에 출처(권한)를 묻는다. 순서를 바꾸면
    #: 이미 죽은 pid 가 "출처를 확인하지 못했다" 로 거부되어, 왜 거부됐는지가
    #: 흐려진다. 어느 쪽이든 통과해야 lease 가 나간다.
    number = recovery._assert_pid(os.getpid() if pid is None else pid)
    identity = _identity(number)
    if identity is None:
        raise DurableError(
            f"거부: 이 플랫폼에서는 pid 신원을 확인할 수 없다 — {number}\n"
            "  신원을 박지 못한 실행은 나중에 죽음을 판정할 수도 없다.")
    if not identity:
        raise DurableError(
            f"거부: 그런 프로세스가 없다 — pid {number}\n"
            "  취득 시점에 살아 있지 않은 pid 에는 lease 를 주지 않는다.")
    origin = _assert_owned(number)
    #: 닻은 **취득 프로세스 자신이 주체일 때만** 쓴다.
    #:
    #: `pid=` 로 자손을 지목한 호출은 "저 프로세스가 이 일을 하고 있다" 고
    #: 말한 것이고, 그 프로세스는 실제로 살아 있는 주체다. 그것을 조상으로
    #: 갈아치우면 **그 자손이 죽어도 죽었다고 말하지 못한다** (실측: 그렇게
    #: 했더니 `test_a_killed_process_is_detected_as_dead` 와
    #: `test_heartbeat_refuses_when_the_owner_is_gone` 이 무너졌다).
    #:
    #: 닻이 필요한 것은 `origin == "self"` 인 경우뿐이다 — CLI 가 자기 자신을
    #: 주체로 적는데 그 자신이 명령과 함께 곧 죽는, 바로 그 자리다.
    anchor = session_anchor(number) if origin == "self" else None

    started = _now()
    entry = {
        "id": f"u{int(task_id):04d}-a{attempt}-{uuid.uuid4().hex[:8]}",
        "task_id": int(task_id),
        "goal_id": int(task["goal_id"]),
        "attempt": attempt,
        "attempts_before": attempt - 1,
        "max_attempts": int(task["max_attempts"]),
        "owner": str(owner)[:120],
        "claim_id": str(claim_id) if claim_id is not None else None,
        "pid": number,
        "pid_key": identity,
        "origin": origin,
        "anchor_pid": anchor["pid"] if anchor else None,
        "anchor_key": anchor["key"] if anchor else "",
        "state": ACTIVE,
        "lease_seconds": int(lease_seconds),
        "acquired_at": _iso(started),
        "heartbeat_at": _iso(started),
        "lease_expires_at": _iso(started + timedelta(seconds=lease_seconds)),
        "events": [],
    }
    _event(entry, "acquire",
           f"task #{task_id} attempt {attempt} pid {number}"
           + (f" 닻 {anchor['pid']}" if anchor else " 닻 없음"))
    return _save(entry, root)


def heartbeat(unit_id, *, root=None, lease_seconds: int | None = None) -> dict:
    """lease 를 지금부터 다시 센다. **죽은 단위의 lease 는 갱신하지 않는다.**

    갱신은 "아직 살아 있다" 는 주장이므로, 주장만 받고 넘기면 lease 는 아무것도
    재지 않는다. 그래서 여기서 신원을 다시 읽어 대조한다 — 소유 프로세스가
    사라졌거나 pid 가 재사용됐으면 거부한다. 신원을 **읽지 못하면**(`/proc` 이
    없다) 갱신을 허용한다: 판정하지 못한 것을 죽음으로 취급하지 않는다.
    """
    entry = load_unit(unit_id, root=root)
    if entry["state"] != ACTIVE:
        raise DurableError(
            f"거부: {entry['state']} 인 단위의 lease 는 갱신하지 않는다 — {entry['id']}")
    #: 갱신은 "아직 살아 있다" 는 주장이다. 그래서 **주체에게** 다시 묻는다.
    #: 판정을 여기서 새로 쓰지 않고 `liveness()` 를 그대로 쓴다 — 같은 질문에
    #: 답이 둘이면 어느 쪽이 답인지가 규칙이 아니라 취향이 된다.
    #: 판정하지 못했으면(`UNKNOWN`) 갱신을 허용한다: 모르는 것을 죽음으로
    #: 취급하지 않는다.
    verdict = liveness(entry)
    if verdict.verdict == DEAD:
        raise DurableError(
            f"거부: 소유 프로세스가 이미 없다 — {entry['id']}\n"
            f"  {verdict.reason}\n"
            "  죽은 단위의 lease 는 갱신하지 않는다. 회수(reclaim)에 맡겨라.")
    if lease_seconds is not None:
        if not isinstance(lease_seconds, int) or isinstance(lease_seconds, bool) \
                or lease_seconds < 0:
            raise DurableError(
                f"거부: lease 길이는 0 이상 정수여야 한다 — {lease_seconds!r}")
        entry["lease_seconds"] = int(lease_seconds)
    moment = _now()
    entry["heartbeat_at"] = _iso(moment)
    entry["lease_expires_at"] = _iso(
        moment + timedelta(seconds=int(entry["lease_seconds"])))
    return _save(entry, root)


def release(unit_id, *, root=None, note: str = "") -> dict:
    """정상 종료. 회수 대상에서 뺀다 (기록은 남긴다)."""
    entry = load_unit(unit_id, root=root)
    if entry["state"] != ACTIVE:
        raise DurableError(
            f"거부: {entry['state']} 인 단위를 다시 놓을 수 없다 — {entry['id']}")
    entry["state"] = RELEASED
    entry["released_at"] = _iso(_now())
    _event(entry, "release", note)
    return _save(entry, root)


# ---------------------------------------------------------------------- 조회


def load_unit(unit_id, *, root=None) -> dict:
    entry = _read(unit_path(unit_id, root))
    if entry.get("id") != str(unit_id):
        raise DurableError(f"거부: 기록의 id 가 파일 이름과 다르다 — {unit_id}")
    return entry


def scan_units(*, root=None) -> tuple:
    """`(읽은 기록들, 읽지 못한 [(파일이름, 이유)]들)`.

    **읽지 못한 기록을 조용히 건너뛰지 않는다.** 건너뛰면 그 기록은 없는 것이
    되고, 없는 것이 되면 `unit_for_task()` 가 `None` 을 돌려주어 이미 lease 를
    가진 task 에 **두 번째 lease** 가 나간다 — lease 가 막으려던 바로 그 일이다.
    그래서 읽지 못한 것은 목록으로 돌려주고, 부르는 쪽이 닫는 방향으로 쓴다.
    """
    home = execution_dir(root)
    if not home.is_dir():
        return [], []
    found, broken = [], []
    for path in sorted(home.glob("*.json")):
        try:
            found.append(_read(path))
        except DurableError as exc:
            broken.append((path.name, str(exc)))
    return found, broken


def list_units(*, root=None) -> list:
    """읽힌 기록들만. 읽지 못한 것이 있는지는 `unreadable_units()` 에 묻는다."""
    return scan_units(root=root)[0]


def unreadable_units(*, root=None) -> list:
    return scan_units(root=root)[1]


def active_units(*, root=None) -> list:
    return [e for e in list_units(root=root) if e.get("state") == ACTIVE]


def _assert_readable(root, what: str) -> None:
    """읽지 못한 기록이 하나라도 있으면 거부한다.

    깨진 파일이 어느 task 의 것인지는 **읽을 수 없으니 알 수 없다.** 그래서
    "그 task 만" 좁힐 수 없고, 전부 닫는다. 살아 있는 단위를 못 본 채 두 번째
    lease 를 주는 것보다 취득 한 번을 거절하는 쪽이 싸다.
    """
    broken = unreadable_units(root=root)
    if broken:
        lines = "\n".join(f"  {name}: {reason}" for name, reason in broken)
        raise DurableError(
            f"거부: 읽지 못한 실행 기록이 있다 — {what} 를 판단할 수 없다.\n"
            f"{lines}\n"
            "  깨진 기록이 누구 것인지 알 수 없으므로 닫는 쪽으로 답한다.")


def unit_for_task(task_id: int, *, root=None) -> dict | None:
    """이 task 의 살아 있는 단위. **읽지 못한 기록이 있으면 거부한다.**"""
    _assert_readable(root, f"task #{int(task_id)} 의 살아 있는 단위")
    for entry in active_units(root=root):
        if entry.get("task_id") == int(task_id):
            return entry
    return None


def reclaims(task_id: int, *, root=None) -> list:
    """이 task 에서 **소비된 것이 아니라 회수된** 시도들의 기록."""
    return [e for e in list_units(root=root)
            if e.get("task_id") == int(task_id) and e.get("state") == RECLAIMED]


def ledger_reclaim_count(task_id: int, *, root=None) -> int:
    """파일 원장이 말하는 회수 횟수 — **방증이지 근거가 아니다.**

    `reclaim_error` 를 단 기록은 세지 않는다: 단위는 봉인됐지만 DB 되돌리기가
    실패한 자리라 **환불이 일어나지 않았다.** 그것을 세면 DB 셈과 항상 어긋나
    이후 회수가 통째로 막힌다.
    """
    _assert_readable(root, f"task #{int(task_id)} 의 회수 횟수")
    return len([e for e in reclaims(task_id, root=root)
                if not e.get("reclaim_error")])


def db_reclaim_count(conn: sqlite3.Connection, task_id: int) -> int:
    """DB 가 말하는 회수 횟수 — **상한의 근거는 이쪽이다.**

    `reclaim()` 이 남긴 `→ READY` 전이 중 회수 표식을 단 줄을 센다. 기록
    파일을 지워도 이 셈은 줄지 않는다 — 셈의 자리가 그 파일이 아니기
    때문이다. (`policy.DB_TAMPER` 가 상태 DB 를 건드리는 셸 명령을 막지만,
    그것은 모양을 보는 규칙 목록이지 불가능성이 아니다. 모듈 docstring 의
    "한계" 절을 보라.)
    """
    row = conn.execute(
        "SELECT COUNT(*) FROM transitions"
        " WHERE task_id = ? AND to_status = ? AND note LIKE ?",
        (int(task_id), states.READY, RECLAIM_NOTE_PREFIX + "%")).fetchone()
    return int(row[0])


def reclaim_count(task_id: int, *, root=None,
                  conn: sqlite3.Connection | None = None) -> int:
    """이 task 가 이미 받은 회수 횟수.

    `conn` 을 주면 **DB 셈이 답이고, 원장은 대조용**이다. 둘이 다르면 작은
    쪽을 고르지 않고 거부한다 — 원장을 지워 상한을 되돌리는 길을 닫는 것이
    이 대조의 목적이다. `conn` 없이 부르면 원장 셈만 돌려준다(조회용).
    """
    ledger = ledger_reclaim_count(task_id, root=root)
    if conn is None:
        return ledger
    recorded = db_reclaim_count(conn, task_id)
    if recorded != ledger:
        raise DurableError(
            f"거부: task #{int(task_id)} 의 회수 셈이 어긋난다 — "
            f"DB {recorded} / 원장 {ledger}\n"
            "  기록 파일은 방증일 뿐이고, 어긋남은 원장이 손대졌다는 뜻이다.\n"
            "  작은 쪽을 고르지 않는다. 사람이 볼 자리다.")
    return recorded


# ---------------------------------------------------------------------- 판정


def lease_remaining(entry: dict, *, now: datetime | None = None) -> float | None:
    """lease 잔여 초. 시각을 읽지 못하면 `None` — **판정 불가**다."""
    expires = _parse(entry.get("lease_expires_at"))
    if expires is None:
        return None
    return (expires - (now or _now())).total_seconds()


def liveness(entry: dict) -> Judgement:
    """**실행 주체**가 아직 그 프로세스인가. 사실 하나만 본다.

    주체는 닻(`anchor_pid`)이 있으면 닻이고, 없으면 취득 프로세스다. 닻이
    있는 단위에서 취득 프로세스의 죽음은 **정상**이다 (명령 하나가 끝난 것뿐
    이다). 그것을 죽음의 근거로 쓰면 살아 있는 작업이 회수된다.
    """
    anchored = bool(entry.get("anchor_pid"))
    try:
        number = recovery._assert_pid(
            entry.get("anchor_pid") if anchored else entry.get("pid"))
    except recovery.RecoveryError as exc:
        return Judgement(UNKNOWN, f"pid 를 읽지 못했다 — {exc}")
    recorded = str((entry.get("anchor_key") if anchored
                    else entry.get("pid_key")) or "")
    if not recorded:
        return Judgement(UNKNOWN, "취득 시점의 신원이 기록에 없다")
    current = _identity(number)
    if current is None:
        return Judgement(UNKNOWN, "이 플랫폼에서는 pid 신원을 확인할 수 없다 (/proc 이 없다)")
    if current == "":
        #: 닻이 없을 때의 문장은 **예전 그대로** 둔다 — 다른 시험이 이
        #: 문장을 잰다. 뜻이 같아도 문구를 바꾸면 그 시험이 무너진다.
        return Judgement(DEAD,
                         f"실행 주체가 사라졌다 — pid {number}" if anchored
                         else f"그런 프로세스가 없다 — pid {number}")
    if current != recorded:
        return Judgement(
            DEAD, f"pid 가 재사용됐다 — {number} (취득 {recorded} / 지금 {current})")
    return Judgement(ALIVE,
                     f"실행 주체가 살아 있다 — pid {number}" if anchored
                     else f"프로세스가 살아 있다 — pid {number}")


def judge(entry: dict, *, now: datetime | None = None) -> Judgement:
    """이 단위는 죽었는가. **판정하지 못하면 살아 있는 것으로 답한다.**

    `DEAD` 는 lease 만료(약속이 끊겼다)와 프로세스 부재(사실이 확인됐다)가
    **둘 다** 성립할 때만 나온다. 살아 있는 단위를 회수하면 같은 task 를 둘이
    동시에 밀게 되므로, 놓치는 쪽으로 틀린다.
    """
    if entry.get("state") != ACTIVE:
        return Judgement(UNKNOWN, f"{entry.get('state')} 인 단위는 판정 대상이 아니다")
    remaining = lease_remaining(entry, now=now)
    if remaining is None:
        return Judgement(UNKNOWN, "lease 시각을 읽지 못했다")
    if remaining > 0:
        return Judgement(ALIVE, f"lease 가 {remaining:.0f}초 남았다")
    verdict = liveness(entry)
    if verdict.verdict == ALIVE:
        return Judgement(ALIVE, f"lease 는 끊겼지만 {verdict.reason}")
    if verdict.verdict == UNKNOWN:
        return Judgement(UNKNOWN, f"lease 는 끊겼지만 판정 불가 — {verdict.reason}")
    return Judgement(DEAD, f"lease 만료 + {verdict.reason}")


def is_dead(entry: dict, *, now: datetime | None = None) -> bool:
    return judge(entry, now=now).verdict == DEAD


# ---------------------------------------------------------------------- 회수


def _restore_attempts(conn: sqlite3.Connection, task, *, attempts_before: int,
                      marker: str, actor: str, failure_note: str,
                      tail: str):
    """시도 한 칸을 되돌리는 **유일한 통로.** crash 회수와 provider 재시도가
    같은 함수를 쓴다.

    `RUNNING → FAILED → READY` 두 전이를 `tasks.transition()` 으로 밟고, 두
    번째에서 `attempts` 를 되돌린다. 전이표를 넓히지 않는다 — 상태 기계는
    그대로다. `max_attempts` 는 건드리지 않는다.

    통로가 하나인 것은 설계이기도 하고 **제약이기도 하다.** `attempts` 를
    올리는 자리는 `tasks.start()` 하나이고 `tasks.py` 는 헌법 파일이라 올라가는
    것 자체를 막을 수 없다. 그래서 되돌리는 길밖에 없고, 되돌리는 길이 둘이면
    둘 중 약한 쪽이 통로가 된다.

    `marker` 는 `→ READY` 전이 note 의 앞머리이고 **예산의 셈이 그 표식을
    센다.** 두 예산이 서로를 세지 않는 이유가 여기 있다.
    """
    tasks.transition(conn, task["id"], states.FAILED, actor, failure_note)
    return tasks.transition(
        conn, task["id"], states.READY, actor,
        f"{marker} attempts {task['attempts']} → {attempts_before} ({tail})",
        attempts=int(attempts_before))


def reclaim(conn: sqlite3.Connection, unit_id, *, root=None,
            actor: str = "orchestrator", now: datetime | None = None,
            note: str = "") -> dict:
    """죽은 단위를 다시 실행 가능한 상태로 되돌린다 — **시도 예산을 먹지 않고.**

    `RUNNING → FAILED → READY` 두 전이를 `tasks.transition()` 으로 밟는다
    (전이표를 넓히지 않는다. 상태 기계는 그대로다). 두 번째 전이에서 `attempts`
    를 기록된 `attempts_before` 로 되돌린다 — 그 시도는 소비된 것이 아니라
    프로세스와 함께 사라진 것이기 때문이다. `max_attempts` 는 건드리지 않는다.

    ## 무엇을 대조하는가

    기록 파일 하나만 믿고 시도를 환불하면, 기록을 쓸 수 있는 쪽이 예산을
    무한히 늘릴 수 있다. 그래서 DB 쪽 사실과 대조한다.

        task 가 아직 RUNNING 인가          아니면 그 실행은 이미 흘러갔다
        attempts 가 기록의 attempt 와 같은가  아니면 이 단위는 낡았다
        attempts_before == attempt - 1 인가   기록 자체의 정합성
        회수 횟수가 상한 아래인가             무제한 환불을 막는다

    마지막 셈은 **DB 의 `transitions` 표**에서 온다(`db_reclaim_count`).
    기록 파일 원장은 대조용이고, 둘이 어긋나면 거부한다 — 원장을 지워 상한을
    0 으로 되돌리는 길을 닫기 위해서다. `actor` 는 `tasks.ACTORS` 안의 값이어야
    한다("recovery" 는 그 목록에 없다).

    ## 순서와 그 이유

    단위를 먼저 `RECLAIMED` 로 봉인하고 그다음에 DB 를 되돌린다. 사이에서
    프로세스가 또 죽으면 task 는 `RUNNING` 인 채 남고 그 단위는 다시 회수되지
    않는다 — 시도 한 칸을 잃는다. 반대 순서였다면 환불이 두 번 일어날 수
    있었다. 잃는 쪽으로 틀리는 것이 이 모듈의 일관된 방향이다.
    """
    entry = load_unit(unit_id, root=root)
    if entry["state"] != ACTIVE:
        raise DurableError(
            f"거부: {entry['state']} 인 단위는 회수 대상이 아니다 — {entry['id']}")
    runtime_records = [item for item in list_runtime_assignments(root=root)
                       if item.get("execution_unit_id") == entry["id"]]
    if runtime_records:
        raise DurableError(
            f"거부: {entry['id']} 에 Provider RuntimeAssignment provenance 가 있다. "
            "pre-invocation reclaim 으로 다시 실행할 수 없다 — "
            "execution authority recovery 가 interruption 을 판정해야 한다.")
    verdict = judge(entry, now=now)
    if verdict.verdict != DEAD:
        raise DurableError(
            f"거부: 죽었다고 판정되지 않았다 ({verdict.verdict}) — {entry['id']}\n"
            f"  {verdict.reason}\n"
            "  판정하지 못한 단위는 살아 있는 것으로 본다.")

    task = tasks.resolve_task(conn, entry["task_id"])
    if task["status"] != states.RUNNING:
        raise DurableError(
            f"거부: task #{task['id']} 는 {task['status']} 다. "
            f"{states.RUNNING} 인 실행만 회수한다 — 그 실행은 이미 흘러갔다.")
    if int(task["attempts"]) != int(entry["attempt"]):
        raise DurableError(
            f"거부: 낡은 기록이다 — {entry['id']}\n"
            f"  기록의 attempt {entry['attempt']} / 지금 attempts {task['attempts']}")
    if int(entry["attempts_before"]) != int(entry["attempt"]) - 1 \
            or int(entry["attempts_before"]) < 0:
        raise DurableError(
            f"거부: 기록의 시도 값이 정합하지 않다 — {entry['id']}\n"
            f"  attempts_before {entry['attempts_before']} / attempt {entry['attempt']}")
    already = reclaim_count(entry["task_id"], root=root, conn=conn)
    if already >= MAX_RECLAIMS:
        raise DurableError(
            f"거부: task #{task['id']} 의 회수 횟수 상한에 닿았다 ({already}/{MAX_RECLAIMS})\n"
            "  같은 자리에서 계속 죽는 실행은 회수가 아니라 사람 판단이 필요하다.")

    reason = note or verdict.reason
    entry["state"] = RECLAIMED
    entry["reclaimed_at"] = _iso(now or _now())
    entry["reclaim_reason"] = verdict.reason
    entry["attempts_restored_to"] = int(entry["attempts_before"])
    entry["attempt_consumed"] = False
    _event(entry, "reclaim", verdict.reason)
    _save(entry, root)

    try:
        row = _restore_attempts(
            conn, task, attempts_before=int(entry["attempts_before"]),
            marker=RECLAIM_NOTE_PREFIX, actor=actor,
            failure_note=f"실행 단위 {entry['id']} 사망: {reason}",
            tail="시도 소비 아님")
    except Exception as exc:            # 되돌리지 못했음을 기록에 남긴다
        entry["reclaim_error"] = str(exc)[:400]
        _event(entry, "reclaim-failed", str(exc))
        _save(entry, root)
        raise
    return {"unit": entry, "task": row, "judgement": verdict}


def sweep(conn: sqlite3.Connection, *, root=None,
          actor: str = "orchestrator", now: datetime | None = None) -> list:
    """살아 있는 단위를 전부 판정하고, 죽은 것만 회수한다.

    회수에 실패한 단위가 있어도 나머지를 계속 본다 — 한 건의 거부가 전체
    청소를 멈추면, 멈춘 동안 살아 있는 task 들이 `RUNNING` 에 갇힌다.

    **읽지 못한 기록도 줄로 보고한다** (`UNKNOWN` + 읽지 못한 이유). 조용히
    빠지면 그 기록은 없는 것이 되고, 없는 것은 아무도 고치지 않는다.
    """
    entries, broken = scan_units(root=root)
    report = [{"unit": name, "task_id": None, "verdict": UNKNOWN,
               "reason": reason, "reclaimed": False, "error": None}
              for name, reason in broken]
    for entry in [e for e in entries if e.get("state") == ACTIVE]:
        verdict = judge(entry, now=now)
        line = {"unit": entry["id"], "task_id": entry.get("task_id"),
                "verdict": verdict.verdict, "reason": verdict.reason,
                "reclaimed": False, "error": None}
        if verdict.verdict == DEAD:
            try:
                reclaim(conn, entry["id"], root=root, actor=actor, now=now)
                line["reclaimed"] = True
            except Exception as exc:
                line["error"] = str(exc)
        report.append(line)
    return report


# ------------------------------------------------- provider 실패: 분류·예산·backoff


def classify(*, status=None, error=None, detail: str = "") -> Judgement:
    """이 실패는 저쪽 것인가 우리 것인가. **답은 둘뿐이다.**

    `PROVIDER` 는 인정된 신호가 있을 때만 나온다. 나머지는 전부
    `IMPLEMENTATION` 이다 — 모르는 것, 신호가 없는 것, 신호를 읽지 못한 것,
    신호끼리 어긋나는 것 모두. 이 방향이 fail-closed 인 이유는 예산이
    무엇을 재는 장치인지에 있다: 모르는 실패를 provider 로 부르면 진짜 결함이
    `max_attempts` 를 비껴가고, 그 순간 예산은 아무것도 재지 않는다.

    ## 순서와 그 이유

        1. status 가 있으면 그것으로 끝낸다.  응답이 왔다는 뜻이므로
           목록 밖 코드는 저쪽의 과부하가 아니라 우리가 보낸 것의 문제다.
           (그래서 `status=400` + `error=ConnectionError` 는 IMPLEMENTATION
           이다 — 신호가 어긋나면 닫는 쪽으로 답한다.)
        2. status 가 없고 error 가 인정 목록의 부분형이면 PROVIDER.
        3. 그 밖은 전부 IMPLEMENTATION.

    ## `detail` 을 받되 쓰지 않는 이유

    자유 텍스트는 판정 근거가 아니다. 텍스트에서 529 를 찾기 시작하면, 그
    숫자가 섞인 출력을 가진 진짜 결함이 예산을 비껴간다. 그런데도 인자를
    **받는** 것은, 받지 않으면 "텍스트로는 분류하지 않는다" 는 규율을 시험이
    잴 수 없기 때문이다. 이 인자는 기록용이다.
    """
    if status is not None:
        if isinstance(status, bool) or not isinstance(status, int):
            return Judgement(
                IMPLEMENTATION,
                f"상태 코드가 정수가 아니다 — {status!r} "
                "(문자열을 숫자로 바꿔 주지 않는다)")
        if status in PROVIDER_STATUSES:
            return Judgement(PROVIDER, f"provider 가 {status} 를 돌려줬다")
        return Judgement(
            IMPLEMENTATION,
            f"{status} 는 provider 장애로 인정하는 코드가 아니다 "
            f"(인정 목록: {sorted(PROVIDER_STATUSES)})")
    if error is not None:
        kind = error if isinstance(error, type) else type(error)
        if issubclass(kind, PROVIDER_ERRORS):
            return Judgement(PROVIDER, f"{kind.__name__} — 응답을 받지 못했다")
        return Judgement(
            IMPLEMENTATION,
            f"{kind.__name__} 는 provider 장애로 인정하는 예외가 아니다")
    return Judgement(
        IMPLEMENTATION,
        "provider 를 가리키는 구조화된 신호가 없다 — 분류하지 못한 실패는 "
        "우리 것으로 센다")


def _retry_after_seconds(value) -> float | None:
    """서버가 말한 대기 시간. **읽지 못하면 `None`** — 없는 것으로 본다.

    읽지 못한 값을 0 으로 보면 backoff 가 그대로 살아 있으므로 잃는 쪽이
    아니지만, 큰 값으로 보면 실행이 멈춘다. 그래서 모르면 무시한다.

    `float()` 이 넘치는 정수(`10**400`)도 **읽지 못한 값**이다. 여기서
    `OverflowError` 를 밖으로 내보내면 `provider_retry()` 가 이미 `attempts`
    를 되돌린 **뒤에** 터진다 — 부르는 쪽은 예외를 받는데 상태는 바뀌어 있다.
    이 함수의 약속은 "읽지 못하면 `None`" 이므로 넘치는 값도 그 약속대로 답한다.
    """
    if value is None or isinstance(value, bool) or \
            not isinstance(value, (int, float)):
        return None
    try:
        number = float(value)
    except (OverflowError, ValueError):   # 10**400 같은 정수는 float 이 못 담는다
        return None
    if not math.isfinite(number) or number < 0:
        return None
    return min(number, RETRY_AFTER_CAP_SECONDS)


def backoff_seconds(retry_index: int, *, retry_after=None,
                    base: float = PROVIDER_BACKOFF_BASE_SECONDS,
                    factor: float = PROVIDER_BACKOFF_FACTOR,
                    cap: float = PROVIDER_BACKOFF_CAP_SECONDS) -> float:
    """`retry_index` 번째 재시도 전에 기다릴 초. 결정적이고 상한이 있다.

        0 → 5    1 → 10   2 → 20   3 → 40
        4 → 80   5 → 160  6 → 300  7 → 300  ...

    지수는 `cap` 에서 잘린다 — 자르지 않으면 열 번째 재시도가 하루를 넘긴다.
    서버가 `Retry-After` 를 줬으면 계산값과 그것 중 **큰 쪽**을 쓴다. 저쪽이
    명시한 시간보다 일찍 두드리는 것이 위험한 방향이고, 더 기다리는 것은
    아니기 때문이다. 그 값도 `RETRY_AFTER_CAP_SECONDS` 에서 자른다.

    **여기서 잠들지 않는다.** 값을 돌려줄 뿐이다 — 시험이 시계를 주입할 수
    있어야 backoff 를 잴 수 있고, 잴 수 없는 규율은 규율이 아니다.
    """
    if isinstance(retry_index, bool) or not isinstance(retry_index, int) \
            or retry_index < 0:
        raise DurableError(
            f"거부: 재시도 번호는 0 이상 정수여야 한다 — {retry_index!r}")
    try:
        raw = float(base) * (float(factor) ** retry_index)
    except OverflowError:          # 아주 큰 번호도 상한 안에서 답이 나와야 한다
        raw = float("inf")
    wait = min(raw, float(cap))
    declared = _retry_after_seconds(retry_after)
    return wait if declared is None else max(wait, declared)


def provider_retry_count(conn: sqlite3.Connection, task_id: int) -> int:
    """이 task 가 이미 쓴 provider 재시도 횟수. **근거는 DB 다.**

    `provider_retry()` 가 남긴 `→ READY` 전이 중 provider 표식을 단 줄을
    센다. 회수 표식(`RECLAIM_NOTE_PREFIX`)과 문자열이 다르므로 두 예산은
    서로를 세지 않는다. 파일 원장을 두지 않은 것은 의도다 — 원장은 방증일
    뿐인데 어긋나면 거부해야 하고(회수 쪽이 그렇다), 그 어긋남을 만들 수
    있는 자리가 셸에 열려 있다. 근거가 하나뿐이면 어긋날 일도 없다.
    """
    row = conn.execute(
        "SELECT COUNT(*) FROM transitions"
        " WHERE task_id = ? AND to_status = ? AND note LIKE ?",
        (int(task_id), states.READY, PROVIDER_NOTE_PREFIX + "%")).fetchone()
    return int(row[0])


def provider_retry(conn: sqlite3.Connection, task_id: int, *, status=None,
                   error=None, detail: str = "", root=None,
                   actor: str = "orchestrator", retry_after=None,
                   now: datetime | None = None) -> dict:
    """외부 장애로 끊긴 실행을 **시도 예산을 먹지 않고** 다시 세운다.

    ## 무엇을 하는가

        1. 분류한다. provider 가 아니면 거부한다 (아무것도 건드리지 않는다).
        2. task 가 `RUNNING` 이고 시작한 시도가 있는지 본다.
        3. provider 예산이 남았는지 본다 (셈은 DB).
           남지 않았으면 `tasks.block()` — 사람 앞에 세우고 끝낸다.
        4. `_restore_attempts()` 로 `attempts` 를 한 칸 되돌린다
           (회수와 **같은 통로**, 표식만 다르다).
        5. 다음 시도까지 기다릴 시간을 계산해 돌려준다. 잠들지 않는다.

    ## 거부하는 자리와 그 이유

    분류가 provider 가 아니면 **예외**를 던진다. 조용히 "안 했다" 를 돌려주면
    부르는 쪽이 그것을 성공과 구분하지 않을 수 있고, 그러면 구현 실패가
    provider 예산으로 새어 들어간다.

    살아 있는 실행 단위가 있으면 거부한다. provider 재시도는 그 실행이
    끝났다고 말할 근거를 갖고 있지 않다(프로세스는 살아 있을 수 있다). 먼저
    `release()` 하거나, 죽었으면 `reclaim()` 의 판정에 맡겨야 한다. 근거
    없이 접으면 같은 task 를 둘이 밀게 된다.

    ## 예산이 끝났을 때

    `BLOCKED` 에 세운다. `BLOCKED` 해제는 `tasks.unblock()` 이고 그 함수는
    전이 actor 를 `"human"` 으로 못박는다 — 이미 있는 "사람 앞에 세우는"
    어휘다. `HUMAN_REQUIRED` 를 쓰지 않는다: 그것은 승격·복구 판정의 어휘이고
    task 하나의 진행을 멈추는 결정이 아니다. 뜻을 넓히지 않는 가장 싼 방법은
    **그 낱말을 쓰지 않는 것**이다.

    ## 돌려주는 모양은 두 길에서 같다

    `RETRY_SCHEDULED` 와 `ESCALATED` 는 **같은 키 집합**을 돌려준다. 값만
    다르다 — 물러선 길은 `blocked_reason` 이 `None` 이고, 올라간 길은
    `retry_index`·`wait_seconds`·`retry_at` 이 `None` 이다. 키 집합이 갈리면
    `result["retry_index"]` 를 읽는 부르는 쪽이 에스컬레이션 경로에서만
    `KeyError` 를 맞는다 — 드물게 가는 길에서만 터지는 것이 가장 나쁜 종류의
    깨짐이다.
    """
    verdict = classify(status=status, error=error, detail=detail)
    if verdict.verdict != PROVIDER:
        raise DurableError(
            f"거부: provider 장애로 분류되지 않았다 ({verdict.verdict}) — "
            f"{verdict.reason}\n"
            "  분류하지 못한 실패는 구현 실패로 센다. 여기서 낙관하면 진짜 "
            "결함이 시도 예산을 비껴간다.")

    task = tasks.resolve_task(conn, task_id)
    if task["status"] != states.RUNNING:
        raise DurableError(
            f"거부: task #{task['id']} 는 {task['status']} 다. "
            f"{states.RUNNING} 인 실행만 물릴 수 있다.")
    attempt = int(task["attempts"])
    if attempt < 1:
        raise DurableError(
            f"거부: task #{task['id']} 의 attempts 가 {attempt} 다. "
            "start() 를 거치지 않은 실행에는 되돌릴 시도가 없다.")
    live = unit_for_task(task["id"], root=root)
    if live is not None:
        raise DurableError(
            f"거부: task #{task['id']} 에 아직 살아 있는 실행 단위가 있다 — "
            f"{live['id']}\n"
            "  그 실행이 끝났다고 말할 근거가 이 함수에는 없다. 먼저 "
            "release() 하거나 판정(reclaim)에 맡겨라.")

    used = provider_retry_count(conn, task["id"])
    said = str(detail)[:200]
    if used >= MAX_PROVIDER_RETRIES:
        reason = (f"{PROVIDER_BLOCK_REASON} ({used}/{MAX_PROVIDER_RETRIES})"
                  f" — {verdict.reason}. 외부 장애가 계속된다: 사람 판단이 필요하다.")
        row = tasks.block(conn, task["id"], reason, actor=actor)
        return {"outcome": ESCALATED, "decision": PROVIDER,
                "reason": verdict.reason, "detail": said, "task": row,
                "attempt": attempt, "used": used,
                "budget": MAX_PROVIDER_RETRIES, "retry_index": None,
                "wait_seconds": None, "retry_at": None,
                "blocked_reason": reason}

    note = f"provider 장애: {verdict.reason}" + (f" — {said}" if said else "")
    row = _restore_attempts(
        conn, task, attempts_before=attempt - 1,
        marker=PROVIDER_NOTE_PREFIX, actor=actor, failure_note=note,
        tail="provider 장애, 시도 소비 아님")

    wait = backoff_seconds(used, retry_after=retry_after)
    moment = now or _now()
    return {"outcome": RETRY_SCHEDULED, "decision": PROVIDER,
            "reason": verdict.reason, "detail": said, "task": row,
            "attempt": attempt, "used": used + 1,
            "budget": MAX_PROVIDER_RETRIES, "retry_index": used,
            "wait_seconds": wait,
            "retry_at": _iso(moment + timedelta(seconds=wait)),
            "blocked_reason": None}


# --------------------------------------- 안전한 resume: key · journal · cursor


def _canonical(value) -> str:
    """내용을 **하나의 문자열**로 굳힌다. 굳지 않으면 거부한다.

    `sort_keys` 라서 dict 키 순서가 달라도 같은 문자열이고, `allow_nan=False`
    라서 `NaN`·`Infinity` 처럼 JSON 밖의 값은 거부된다. 같은 내용이 같은
    문자열이 되지 않으면 그 위에 얹은 키는 신원이 아니다.
    """
    try:
        return json.dumps(value, ensure_ascii=False, sort_keys=True,
                          separators=(",", ":"), allow_nan=False)
    except (TypeError, ValueError) as exc:
        raise DurableError(
            f"거부: 내용을 canonical JSON 으로 굳히지 못했다 — {exc}\n"
            "  같은 내용이 같은 문자열이 되지 않으면 키가 신원이 아니다.") from exc


def _digest(text: str) -> str:
    return hashlib.sha256(text.encode("utf-8")).hexdigest()


def idempotency_key(name, payload=None, *, scope: str = "") -> str:
    """이 side effect 의 **내용에서 온 이름.** 같은 내용이면 언제나 같은 값.

    `hash()` 를 쓰지 않는다 — 파이썬의 문자열 해시는 프로세스마다 다르고
    (`PYTHONHASHSEED`), 재개는 **다른 프로세스**에서 일어난다. 프로세스가
    바뀌면 이름이 바뀌는 키는 재개에서 아무것도 알아보지 못한다.

    `name`·`payload`·`scope` 는 그대로 canonical JSON 에 들어간다 (`str()` 로
    바꾸지 않는다). 기본 `repr` 을 가진 객체를 `str()` 로 눌러 담으면 그 안에
    메모리 주소가 섞여 들어와 키가 매번 달라지기 때문이다 — 굳지 않는 내용은
    조용히 바꿔 주는 대신 거부한다.
    """
    body = _canonical({"scope": scope, "name": name, "payload": payload})
    return "k" + _digest(body)[:32]


def step_key(step: "Step", *, scope: str = "") -> str:
    """`Step` 의 키. 계획 안의 위치가 아니라 **내용**에서 온다."""
    return idempotency_key(step.name, step.payload, scope=scope)


def run_id_for_task(task_id: int) -> str:
    """task 하나에 붙는 안정된 run id. **attempt 를 넣지 않는다.**

    attempt 를 넣으면 재시도마다 journal 이 새로 생기고, 그러면 attempt 1 이
    적용한 효과를 attempt 2 가 다시 적용한다 — 이 모듈이 막으려는 바로 그
    일이다.
    """
    return f"run-t{int(task_id):04d}"


def _assert_key(key) -> str:
    if not isinstance(key, str) or not KEY_RE.fullmatch(key):
        raise DurableError(
            f"거부: idempotency key 의 모양이 아니다 — {key!r}\n"
            "  키는 `idempotency_key()` 로 내용에서 만들어야 한다. 손으로 지은 "
            "이름을 받으면 '같은 내용이면 같은 키' 가 규칙이 아니라 예의가 된다.")
    return key


# ------------------------------------------------------------- journal 파일


def journal_dir(root=None) -> Path:
    return _root(root) / JOURNAL_DIR


def journal_path(run_id, root=None) -> Path:
    """`_workspace/execution/journal/<run-id>.jsonl`. 디렉터리 밖 이름은 거부한다."""
    name = str(run_id)
    if not RUN_ID_RE.fullmatch(name):
        raise DurableError(f"거부: run id 로 쓸 수 없는 이름 — {run_id!r}")
    home = journal_dir(root)
    path = (home / f"{name}.jsonl").resolve()
    if path.parent != home.resolve():
        raise DurableError(f"거부: journal 디렉터리 밖이다 — {path}")
    return path


def _sign(record: dict, previous: str) -> str:
    """앞 줄의 서명을 먹는 사슬. 줄 하나가 바뀌면 그 뒤가 전부 어긋난다."""
    return _digest(previous + "\n" + _canonical(record))[:32]


def _fsync_dir(path: Path) -> None:
    """디렉터리 항목도 내려쓴다. 플랫폼이 거부하면 넘어간다 (파일 fsync 는 이미 했다)."""
    try:
        fd = os.open(path, os.O_RDONLY)
    except OSError:
        return
    try:
        os.fsync(fd)
    except OSError:
        pass
    finally:
        os.close(fd)


@contextmanager
def _journal_lock(path: Path):
    """이 journal 파일에 대한 **배타 잠금.** 읽기와 덧쓰기 사이를 닫는다.

    `seq` 는 지금 있는 줄 수에서 온다. 그래서 "읽어서 세고 → 덧쓴다" 사이에
    다른 프로세스가 끼어들면 둘 다 같은 `seq` 를 쓰고 둘 다 효과를 부른다
    (실측: 잠금 없는 판에서 60회 중 53회 중복, 그리고 그 53회의 journal 은
    영구히 읽히지 않게 됐다 — 같은 `seq` 가 두 줄이므로). 잠금이 없으면
    "많아야 한 번" 은 약속이 아니라 운이다.

    잠금은 **journal 파일 자신**에 건다. 따로 `.lock` 파일을 두지 않는 이유는
    그 파일이 또 하나의 지울 수 있는 상태가 되기 때문이다. 효과가 도는 동안은
    잡고 있지 않다 — 아래 한계 절을 보라.
    """
    if fcntl is None:                    # 시험은 `fcntl` 을 None 으로 갈아끼워 온다
        raise DurableError(
            "거부: 이 플랫폼에는 flock 이 없다 — journal 에 적지 않는다.\n"
            "  단일 기록자를 세우지 못하는 채로 적으면 같은 seq 가 두 줄이 되고, "
            "그 run 은 그때부터 읽히지 않는다. 닫는 쪽으로 튼다.")
    try:
        path.parent.mkdir(parents=True, exist_ok=True)
        fresh = not path.exists()
        fd = os.open(path, os.O_RDWR | os.O_CREAT, 0o644)
    except OSError as exc:
        raise DurableError(
            f"거부: journal 잠금을 열지 못했다 — {path}: {exc}") from exc
    try:
        try:
            fcntl.flock(fd, fcntl.LOCK_EX)
        except OSError as exc:
            raise DurableError(
                f"거부: journal 잠금을 잡지 못했다 — {path}: {exc}") from exc
        if fresh:
            _fsync_dir(path.parent)
        yield
    finally:
        try:
            fcntl.flock(fd, fcntl.LOCK_UN)
        except OSError:                  # pragma: no cover - 닫으면 어차피 풀린다
            pass
        os.close(fd)


def _append(path: Path, record: dict, previous: str) -> dict:
    """journal 한 줄을 **디스크까지** 적는다.

    `O_APPEND` 로 열어 줄 전체를 넣고 `fsync` 한다. 버퍼에만 있는 기록은 crash
    앞에서 없는 기록이고, 없는 기록은 효과를 두 번 부른다.

    `os.write` 가 다 쓰지 못하면 **남은 만큼 이어서 쓴다.** 반환값을 버리고
    `fsync` 로 넘어가면 마지막 줄이 찢어진 채 디스크에 남고, 그 run 은 그때부터
    "적다가 끊긴 줄" 로 영원히 거부되면서 원인을 crash 라고 잘못 말한다.
    한 바이트도 나아가지 못하면 이어 쓸 수 없으므로 거부한다.
    """
    entry = {k: v for k, v in record.items() if k != "sig"}
    entry["sig"] = _sign(entry, previous)
    line = (_canonical(entry) + "\n").encode("utf-8")
    try:
        path.parent.mkdir(parents=True, exist_ok=True)
        fresh = not path.exists()
        fd = os.open(path, os.O_WRONLY | os.O_CREAT | os.O_APPEND, 0o644)
        try:
            view = memoryview(line)
            while view:
                written = os.write(fd, view)
                if written <= 0:
                    raise DurableError(
                        f"거부: journal 에 한 줄을 다 적지 못했다 — {path}\n"
                        "  쓰기가 나아가지 않는다. 찢어진 줄을 남기고 넘어가면 그 "
                        "run 은 이후 영원히 거부된다.")
                view = view[written:]
            os.fsync(fd)
        finally:
            os.close(fd)
        if fresh:
            _fsync_dir(path.parent)
    except OSError as exc:
        raise DurableError(f"거부: journal 에 적지 못했다 — {path}: {exc}") from exc
    return entry


def journal_records(run_id, *, root=None) -> list:
    """journal 의 모든 줄. **하나라도 이상하면 아무것도 돌려주지 않는다.**

    부분 복구를 하지 않는 이유는 잘려 나간 뒷부분에 `COMMIT` 이 있을 수 있기
    때문이다. 읽을 수 있는 데까지 읽으면 그 `COMMIT` 이 사라지고, 사라진
    `COMMIT` 은 효과를 한 번 더 부른다 — 재개가 만드는 가장 비싼 사고다.
    """
    path = journal_path(run_id, root)
    if not path.exists():
        return []
    try:
        text = path.read_text(encoding="utf-8")
    except (OSError, ValueError) as exc:
        raise DurableError(
            f"거부: journal 을 읽지 못했다 — {path}: {exc}\n"
            "  읽지 못한 기록은 없는 기록이 아니다. 재개하지 않는다.") from exc

    lines = text.split("\n")
    if lines and lines[-1] == "":
        lines.pop()
    elif lines:
        raise DurableError(
            f"거부: journal 의 마지막 줄이 끝나지 않았다 — {path.name}\n"
            "  적다가 끊긴 줄이다. 그 줄이 BEGIN 인지 COMMIT 인지 알 수 없다.")

    records, previous = [], ""
    for index, line in enumerate(lines):
        where = f"{path.name} {index}번째 줄"
        try:
            entry = json.loads(line)
        except ValueError as exc:
            raise DurableError(f"거부: {where} 을 읽지 못했다 — {exc}") from exc
        if not isinstance(entry, dict):
            raise DurableError(f"거부: {where} 이 객체가 아니다")
        for field, kind in JOURNAL_FIELDS:
            value = entry.get(field)
            if isinstance(value, bool) or not isinstance(value, kind):
                raise DurableError(
                    f"거부: {where} 의 {field} 칸이 {kind.__name__} 가 아니다 — "
                    f"{value!r}")
        if entry["seq"] != index:
            raise DurableError(
                f"거부: {where} 의 seq 가 {entry['seq']} 다 — 줄이 지워졌거나 "
                "순서가 바뀌었다.")
        if entry["phase"] not in JOURNAL_PHASES:
            raise DurableError(
                f"거부: {where} 의 phase 를 모른다 — {entry['phase']!r}")
        body = {k: v for k, v in entry.items() if k != "sig"}
        if _sign(body, previous) != entry["sig"]:
            raise DurableError(
                f"거부: {where} 의 서명이 사슬과 맞지 않는다 — 내용이 손대졌거나 "
                "앞줄이 바뀌었다.")
        previous = entry["sig"]
        records.append(entry)
    return records


def _fold(records: list) -> dict:
    """줄들을 접어 **효과 하나하나의 상태**를 얻는다. 접히지 않으면 거부한다.

    따로 상태를 적어 두지 않는 이유: 근거가 둘이면 어긋나고, 어긋나면 어느
    쪽이 답인지가 규칙이 아니라 취향이 된다.
    """
    state: dict = {}
    for entry in records:
        key, phase, seq = entry["key"], entry["phase"], entry["seq"]
        current = state.get(key) or {"phase": ABSENT}
        if phase == BEGIN:
            if current["phase"] != ABSENT:
                raise DurableError(
                    f"거부: journal 이 정합하지 않다 — {current['phase']} 인 키를 "
                    f"다시 열었다 ({key}, seq {seq})")
            state[key] = {"phase": OPEN, "opened_seq": seq,
                          "name": entry.get("name"), "opened_at": entry["at"],
                          "payload_digest": entry.get("payload_digest", ""),
                          "observed": False}
        elif phase == COMMIT:
            if current["phase"] != OPEN:
                raise DurableError(
                    f"거부: journal 이 정합하지 않다 — 열린 적 없는 키를 닫았다 "
                    f"({key}, seq {seq}, 지금 {current['phase']})")
            state[key] = {**current, "phase": DONE, "closed_seq": seq,
                          "closed_at": entry["at"],
                          "outcome": entry.get("outcome", "")}
        else:                                    # OBSERVE
            decision = entry.get("decision")
            if decision not in OBSERVATIONS:
                raise DurableError(
                    f"거부: 관찰이 말할 수 없는 값이다 — {decision!r} "
                    f"({key}, seq {seq})")
            if current["phase"] != OPEN:
                raise DurableError(
                    f"거부: journal 이 정합하지 않다 — 열려 있지 않은 키를 "
                    f"관찰했다 ({key}, seq {seq}, 지금 {current['phase']})")
            if decision == APPLIED:
                state[key] = {**current, "phase": DONE, "closed_seq": seq,
                              "closed_at": entry["at"], "observed": True,
                              "outcome": "관찰: 이미 적용돼 있다"}
            else:
                state[key] = {**current, "phase": ABSENT, "observed": True,
                              "reopened_seq": seq}
    return state


def journal_state(run_id, *, root=None) -> dict:
    """`{key: {"phase": ABSENT|OPEN|DONE, ...}}`. 손상되면 거부한다."""
    return _fold(journal_records(run_id, root=root))


def effect_status(run_id, key, *, root=None) -> str:
    """이 효과는 어디까지 갔는가 — `ABSENT` · `OPEN` · `DONE`."""
    entry = journal_state(run_id, root=root).get(_assert_key(key))
    return entry["phase"] if entry else ABSENT


# ------------------------------------------------------------- journal 쓰기


def record_begin(run_id, key, *, root=None, name=None, payload=None,
                 detail: str = "") -> dict:
    """"지금부터 이 효과를 한다" 를 **효과보다 먼저** 적는다 (write-ahead).

    이미 열려 있거나 끝난 키는 거부한다 — 같은 키가 두 번 열리면 journal 을
    접었을 때 "몇 번 적용됐는가" 에 답이 없어진다.

    읽기와 덧쓰기는 **배타 잠금 안에서** 한 덩어리로 일어난다. 둘을 떼어 놓으면
    같은 run 을 동시에 연 두 프로세스가 둘 다 빈 journal 을 보고 둘 다 같은
    `seq` 로 열고 둘 다 효과를 부른다. 잠금 안에서는 늦은 쪽이 `OPEN` 을 보고
    거부된다 — **일을 잃는 쪽이지 두 번 하는 쪽이 아니다.**
    """
    _assert_key(key)
    path = journal_path(run_id, root)
    with _journal_lock(path):
        records = journal_records(run_id, root=root)
        state = _fold(records)
        phase = (state.get(key) or {"phase": ABSENT})["phase"]
        if phase != ABSENT:
            raise DurableError(
                f"거부: {phase} 인 키를 다시 열 수 없다 — {key} ({run_id})")
        record = {"seq": len(records), "at": db.now(), "phase": BEGIN,
                  "key": key, "name": name,
                  "payload_digest": _digest(_canonical(payload))[:16],
                  "detail": str(detail)[:200]}
        return _append(path, record, records[-1]["sig"] if records else "")


def _outcome_text(outcome) -> str:
    """결과를 기록용 문자열로. 굳지 않으면 형 이름만 적는다 (기록일 뿐 근거가 아니다)."""
    try:
        text = _canonical(outcome)
    except DurableError:
        text = f"<{type(outcome).__name__}>"
    return text[:400]


def record_commit(run_id, key, *, root=None, outcome=None,
                  detail: str = "") -> dict:
    """"그 효과가 끝났다" 를 적는다. 열려 있는 키에만 적을 수 있다.

    `record_begin` 과 같은 잠금 안에서 읽고 적는다.
    """
    _assert_key(key)
    path = journal_path(run_id, root)
    with _journal_lock(path):
        records = journal_records(run_id, root=root)
        state = _fold(records)
        phase = (state.get(key) or {"phase": ABSENT})["phase"]
        if phase != OPEN:
            raise DurableError(
                f"거부: 열려 있지 않은 키를 닫을 수 없다 — {key} "
                f"({run_id}, 지금 {phase})")
        record = {"seq": len(records), "at": db.now(), "phase": COMMIT,
                  "key": key, "outcome": _outcome_text(outcome),
                  "detail": str(detail)[:200]}
        return _append(path, record, records[-1]["sig"] if records else "")


def resolve_open(run_id, key, decision, *, root=None, actor: str = "human",
                 reason: str = "") -> dict:
    """열린 채 끊긴 효과에 **관찰의 답**을 적는다.

    이 모듈은 세상을 보지 못한다. `OPEN` 은 "적용됐는지 모른다" 이고, 모르는
    것을 아는 것으로 바꾸는 유일한 길은 추론이 아니라 관찰이다. 그래서 이
    함수는 판정하지 않고 **받아 적는다** — 답의 책임은 부르는 쪽에 있다.

        APPLIED       적용돼 있음을 보았다 → 그 키는 DONE. 다시 하지 않는다.
        NOT_APPLIED   적용돼 있지 않음을 보았다 → 그 키는 ABSENT. 다시 한다.
    """
    _assert_key(key)
    if decision not in OBSERVATIONS:
        raise DurableError(
            f"거부: 관찰은 {OBSERVATIONS} 중 하나여야 한다 — {decision!r}")
    path = journal_path(run_id, root)
    with _journal_lock(path):
        records = journal_records(run_id, root=root)
        state = _fold(records)
        phase = (state.get(key) or {"phase": ABSENT})["phase"]
        if phase != OPEN:
            raise DurableError(
                f"거부: 열려 있지 않은 키에는 관찰을 적지 않는다 — {key} "
                f"({run_id}, 지금 {phase})")
        record = {"seq": len(records), "at": db.now(), "phase": OBSERVE,
                  "key": key, "decision": decision, "actor": str(actor)[:120],
                  "detail": str(reason)[:200]}
        return _append(path, record, records[-1]["sig"] if records else "")


# ------------------------------------------------------------------ 적용·재개


def _observe(probe, key: str) -> bool:
    """관찰을 부른다. **`True`/`False` 가 아니면 거부한다.**

    "아마 됐을 것" 은 관찰이 아니다. 진릿값이 아닌 것을 진릿값으로 눌러 담으면
    (`bool(어떤 객체)`) 관찰이 아니라 추측이 journal 에 적힌다.
    """
    if not callable(probe):
        raise DurableError(f"거부: 관찰은 부를 수 있어야 한다 — {probe!r}")
    try:
        verdict = probe()
    except Exception as exc:                       # 관찰이 실패한 것도 모름이다
        raise DurableError(
            f"거부: 관찰이 실패했다 — {key}: {exc}\n"
            "  관찰하지 못한 것은 적용되지 않은 것이 아니다.") from exc
    if not isinstance(verdict, bool):
        raise DurableError(
            f"거부: 관찰은 True/False 여야 한다 — {verdict!r} ({key})")
    return verdict


def apply_once(run_id, key, effect, *, root=None, name=None, payload=None,
               probe=None, actor: str = "orchestrator") -> dict:
    """이 효과를 **많아야 한 번** 적용한다 — run 하나에 기록자가 하나일 때.

    그 전제는 이 함수가 세우지 못한다. 세워 주는 층도 아직 없다 (위 한계 절
    "같은 run 을 둘이 동시에 열면"). 전제가 깨진 채로도 `record_begin` 의
    배타 잠금이 **중복 대신 거부**를 만들지만, 관찰(`probe`)을 든 두 번째
    실행은 도는 중인 효과를 "아직 안 됐다" 로 보고 되살릴 수 있다.

    ## 순서

        1. journal 을 읽는다. 손상됐으면 아무것도 하지 않고 거부한다.
        2. DONE 이면 건너뛴다 (효과를 부르지 않는다).
        3. OPEN 이면 — 적용됐는지 알 수 없다. `probe` 가 없으면 **거부한다.**
           있으면 관찰해 답을 적고, 적용돼 있으면 건너뛰고 아니면 다시 한다.
        4. BEGIN 을 적고(fsync), 효과를 부르고, COMMIT 을 적는다.

    4번의 순서가 이 함수의 전부다. 효과를 먼저 하고 기록을 나중에 하면, 그
    사이의 죽음이 재개에서 **두 번째 적용**이 된다. 기록을 먼저 하면 같은
    죽음이 "했는지 모르는 자리" 가 되고, 모르는 자리에서 우리는 멈춘다.
    일을 잃는 쪽이 싸다.

    효과가 예외를 던지면 `COMMIT` 을 적지 않으므로 그 키는 `OPEN` 으로 남는다.
    예외가 효과 **앞에서** 났는지 **뒤에서** 났는지 이 함수는 모르기 때문이다 —
    모르는 것을 "안 됐다" 로 적지 않는다.
    """
    _assert_key(key)
    if not callable(effect):
        raise DurableError(f"거부: 효과는 부를 수 있어야 한다 — {effect!r}")

    entry = journal_state(run_id, root=root).get(key) or {"phase": ABSENT}
    phase = entry["phase"]
    if phase == DONE:
        return {"outcome": SKIPPED, "run_id": str(run_id), "key": key,
                "name": name, "applied": False,
                "observed": bool(entry.get("observed")),
                "reason": "이미 적용된 것으로 journal 에 기록돼 있다"}

    observed = False
    if phase == OPEN:
        if probe is None:
            raise DurableError(
                f"거부: 열린 채로 끊긴 효과다 — {key} ({run_id})\n"
                "  BEGIN 은 있는데 COMMIT 이 없다. 효과가 적용됐는지 journal 만 "
                "보고는 알 수 없다.\n"
                "  다시 적용하면 두 번째 사고이므로 재개하지 않는다. 세상을 "
                "관찰해 resolve_open() 으로 답을 적어라.")
        verdict = _observe(probe, key)
        resolve_open(run_id, key, APPLIED if verdict else NOT_APPLIED,
                     root=root, actor=actor, reason="probe")
        observed = True
        if verdict:
            return {"outcome": SKIPPED, "run_id": str(run_id), "key": key,
                    "name": name, "applied": False, "observed": True,
                    "reason": "관찰이 이미 적용돼 있다고 답했다"}

    record_begin(run_id, key, root=root, name=name, payload=payload)
    result = effect()
    record_commit(run_id, key, root=root, outcome=result)
    return {"outcome": APPLIED, "run_id": str(run_id), "key": key,
            "name": name, "applied": True, "observed": observed,
            "result": result,
            "reason": "journal 에 흔적이 없어 적용했다"}


def _as_step(step) -> "Step":
    if isinstance(step, Step):
        return step
    raise DurableError(f"거부: 계획의 칸은 Step 이어야 한다 — {step!r}")


def _plan_keys(steps: list, scope: str) -> list:
    keys = [step_key(step, scope=scope) for step in steps]
    if len(set(keys)) != len(keys):
        raise DurableError(
            "거부: 같은 내용의 step 이 계획 안에 두 번 있다.\n"
            "  키가 내용에서 오므로 둘은 같은 효과 하나가 되고, 두 번째는 조용히 "
            "건너뛰어진다. 두 번 하고 싶다면 내용이 달라야 한다.")
    return keys


def cursor(run_id, *, root=None, steps=None, scope: str = "") -> dict:
    """어디까지 갔는가 — **journal 만 보고** 답한다.

    따로 세는 자리를 두지 않는다. 근거가 둘이면 어긋나고, 어긋난 순간 "어디까지
    갔는가" 는 답이 아니라 의견이 된다. journal 이 손상됐으면 답하지 않는다.

    계획(`steps`)을 함께 주면 그 계획 위에서의 자리도 답한다.

        position    **앞에서부터** 연달아 끝난 칸 수. 3번이 끝나고 2번이 안
                    끝났으면 자리는 1 이다 — 재개는 순서대로 이어져야 하므로
                    "끝난 칸의 개수" 가 아니라 "이어진 앞부분" 이 자리다.
        done_count  순서를 따지지 않은 끝난 칸 수. 위와 다르면 건너뛴 칸이 있다.
        next        다음에 할 칸의 이름. 다 끝났으면 `None`.
        blocked_on  열린 채 끊긴 키. 있으면 재개는 여기서 멈춘다.
    """
    records = journal_records(run_id, root=root)
    state = _fold(records)
    open_keys = sorted((k for k, v in state.items() if v["phase"] == OPEN),
                       key=lambda k: state[k]["opened_seq"])
    done_keys = sorted((k for k, v in state.items() if v["phase"] == DONE),
                       key=lambda k: state[k]["closed_seq"])
    answer = {
        "run_id": str(run_id),
        "records": len(records),
        "last_seq": records[-1]["seq"] if records else -1,
        "last_at": records[-1]["at"] if records else None,
        "done": done_keys,
        "done_count": len(done_keys),
        "open": open_keys,
        "blocked_on": open_keys[0] if open_keys else None,
        "position": len(done_keys),
        "next": None,
        "remaining": [],
        "complete": None,
    }
    if steps is None:
        return answer
    prepared = [_as_step(step) for step in steps]
    keys = _plan_keys(prepared, scope)
    finished = {k for k in done_keys}
    position = 0
    for key in keys:
        if key not in finished:
            break
        position += 1
    remaining = [step.name for step, key in zip(prepared, keys)
                 if key not in finished]
    answer.update({
        "position": position,
        "steps": len(prepared),
        "next": remaining[0] if remaining else None,
        "remaining": remaining,
        "complete": position == len(prepared),
    })
    return answer


def run_plan(run_id, steps, *, root=None, scope: str = "",
             actor: str = "orchestrator") -> dict:
    """계획을 순서대로 적용한다 — **이미 된 칸은 건너뛰고.**

    같은 계획을 두 번 돌리면 두 번째는 전부 건너뛴다. 그래서 두 번 돌린 결과가
    한 번 돌린 결과와 같다 — 그것이 이 함수가 존재하는 이유다.

    열린 채 끊긴 칸을 만나면 **거기서 멈춘다** (`probe` 로 관찰이 오지 않는
    한). 넘어가면 뒤 칸이 앞 칸 없이 적용되고, 순서가 있는 계획에서 그것은
    중복만큼 나쁘다.
    """
    prepared = [_as_step(step) for step in steps]
    keys = _plan_keys(prepared, scope)
    applied, skipped = [], []
    for step, key in zip(prepared, keys):
        result = apply_once(run_id, key, step.run, root=root, name=step.name,
                            payload=step.payload, probe=step.probe, actor=actor)
        (applied if result["outcome"] == APPLIED else skipped).append(step.name)
    return {"run_id": str(run_id), "applied": applied, "skipped": skipped,
            "cursor": cursor(run_id, root=root, steps=prepared, scope=scope)}
