# ACP-0013 — lease 를 **실제로 살아 있는 실행 주체**에 매단다

**상태**: 사람 결정 대기. 에이전트가 적용하지 않는다.
**바꾸는 파일**: `harness/durable.py` 하나. 새 엔진도 새 프로세스도 새 상태도 만들지 않는다.

## 문제 — lease 가 갱신될 수 없었다

`durable` 의 lease 는 **오래 사는 worker 프로세스**를 전제한다. 이 하네스에는
그런 프로세스가 없다: `python -m harness` 는 명령마다 새로 뜨고 곧 죽는다.

    _assert_owned()   자기 자신이거나 자손만 등록할 수 있다 (부모는 안 된다)
    heartbeat()       소유 프로세스가 사라졌으면 거부한다

둘이 같이 서면 CLI 가 잡은 lease 는 **한 번도 갱신될 수 없다.** 그래서 lease
길이가 곧 크래시 탐지 지연이 되고, 그것을 14400초로 늘려 오탐을 피하는 것은
문제를 푼 것이 아니라 미룬 것이다.

## 실측 — 진짜 실행 주체는 누구인가

    tmux: server   342890   6일째    ppid 1
      bash         342891   6일째
        claude    1223131   4.9일째   <- 자율 실행의 주체
          bash -c 4119622   0초       <- Bash 호출마다 새로 뜬다
            python          0초       <- 하네스 CLI

`claude` 가 명령들을 가로질러 살아 있는 유일한 주체다. 그런데 그것은 CLI 의
**조상**이고, `_assert_owned` 는 조상을 거부한다(그럴 이유가 있다 — 아래).

## 규칙 하나 — 내 세션 밖에 있는 가장 가까운 조상

Claude Code 는 Bash 호출마다 **새 세션**을 만든다(`setsid`). 실측:

    python(cli)  session 4120805
    bash -c      session 4120805   <- 세션 리더. 명령과 함께 죽는다
    claude       session  342891   <- 세션이 다르다. **닻**
    bash         session  342891
    tmux         session  342890   (ppid 1)

그래서 "내 세션을 벗어나는 첫 조상" 은 정확히 그 명령을 띄운 주체다.
실측 결과 `session_anchor()` 는 `claude`(pid 1223131)를 고른다.

## 왜 이것이 `_assert_owned` 의 관문을 무너뜨리지 않는가

`_assert_owned` 가 막는 것은 **부르는 쪽이 pid 를 고르는 것**이다. 고를 수
있으면 두 길이 열린다 — 곧 죽을 pid 를 적어 두고 회수(=시도 환불)를 받는 길,
영원히 사는 pid 를 적어 두고 회수를 막는 길.

`session_anchor()` 는 **인자를 받지 않는다.** 조상 사슬과 세션 경계는 커널이
정하고 이 프로세스가 바꿀 수 없다. 고를 수 없는 값이므로 그 두 길이 열리지
않는다. `_assert_owned` 자체는 그대로 두고(취득 pid 에 계속 적용된다), 닻은
그 옆에 따로 박힌다.

pid 1 의 직계 자식(`tmux` 같은 데몬 뿌리)에는 매지 않는다 — 사람이 로그아웃해도
남아서 거기 매인 단위는 영영 회수되지 않는다. 닻을 찾지 못하면 `None` 이고
그때는 취득 프로세스가 주체다(예전 그대로, fallback 실측 확인).

## 무엇이 바뀌나

    session_anchor()   새 함수. 커널에서 닻을 읽는다
    acquire()          anchor_pid · anchor_key 를 함께 박는다
    liveness()         닻이 있으면 **닻**을 본다 (없으면 예전 그대로)
    heartbeat()        판정을 새로 쓰지 않고 `liveness()` 를 그대로 쓴다

`judge()` 는 손대지 않는다 — 여전히 **lease 만료 AND 주체 부재** 둘 다여야
`DEAD` 다. 회수 규칙도, 상태도, 어휘도 그대로다.

## 오탐이 없다는 근거는 TTL 이 아니라 구조다

`judge()` 가 `DEAD` 를 내려면 주체가 없어야 한다. 주체는 이제 **에이전트
자신**이다. 그러므로 **에이전트가 살아 있는 한 회수는 구조적으로 일어나지
않는다.** lease 가 끊겨도 마찬가지다 — 실측 K 가 그것을 잰다.

## 크래시 탐지 지연

    lease TTL        300초 (`DEFAULT_LEASE_SECONDS`, 원래 값)
    갱신             task 를 만지는 CLI 명령마다 (`_pick_task`)
    최악 탐지 지연    마지막 명령으로부터 300초
    회수 시점        다음 `task start` 또는 `exec sweep`

14400초에서 300초로 줄었고, 줄인 근거가 "짧게 잡아 보자" 가 아니라 "주체가
살아 있으면 회수하지 않는다" 이다.

## semantics 영향

    Trust / Authority / Gate / Evidence   전부 없음.
    새 상태·새 actor·새 어휘 없음. `judge()`·`reclaim()`·`MAX_RECLAIMS` 불변.

## 적용

    git apply --check evolution/proposals/ACP-0013-lease-execution-anchor.diff
    git apply         evolution/proposals/ACP-0013-lease-execution-anchor.diff

pre-image  harness/durable.py  2a84c83e8fbbec9e306b53d3ab76478992d5bd3584bd4ef552567f110a3ef0ca
