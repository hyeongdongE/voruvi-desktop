# ACP-0010 — 실행 저장소의 나머지 절반 (ACP-0008 완결)

**상태**: 사람 결정 대기. 에이전트가 적용하지 않는다.
**분류**: ACP-0008 의 미완 부분. 새 결정이 아니라 같은 결정의 빠진 절반이다.

## 무엇이 빠졌나 (실측)

ACP-0008 은 `policy.STATE_STORE_PATHS` 에 한 줄을 더했다. 그것이 닫는 것은
**셸 경로**뿐이다 — guard 가 그 목록을 읽어 `state_tamper` 로 막는다. 확인:

    rm -f _workspace/execution/x.json          DENY
    echo x > _workspace/execution/u.json       DENY
    cd _workspace/execution && rm -f a.json    DENY
    cp /tmp/f _workspace/execution/unit.json   DENY

그러나 **도구 경로**는 열려 있다. permissions 의 deny 목록은 별개 층이고
ACP-0008 은 `.claude/settings.json` 을 건드리지 않았다. 실증: Write 도구로
`_workspace/execution/_acp8_probe.txt` 를 만들었더니 **성공했다.**

나머지 상태 저장소 넷은 두 층을 다 갖고 있다 (C1 이 함께 넣었다):

    _workspace/lkg/          셸 DENY · deny 항목 4
    _workspace/lkg-self/     셸 DENY · deny 항목 2
    _workspace/promotions/   셸 DENY · deny 항목 2
    _workspace/workers/      셸 DENY · deny 항목 2
    _workspace/execution/    셸 DENY · deny 항목 **0**   <- 이 패치

## 왜 아무도 못 잡았나

`tests/test_hardening.py` 의 두 층 대조 시험은 `TRUSTED_HARNESS_PATHS` 만
순회한다. `STATE_STORE_PATHS` 를 deny 목록과 묶는 시험은 없다. 그래서 한쪽만
넣어도 초록이었다. (그 시험을 만드는 것은 이 패치의 범위가 아니다 — 사람이
따로 정할 일로 남긴다.)

## 무엇이 바뀌나

    Edit(./_workspace/execution/**)
    Write(./_workspace/execution/**)

두 줄. 다른 상태 저장소와 같은 모양이다.

## semantics

`ANCHORS` 도 gate 도 evidence 도 `HUMAN_REQUIRED` 도 건드리지 않는다.
보호 대상 집합이 이미 정해진 대로 두 번째 층까지 덮일 뿐이다.

## 적용

    git apply --check evolution/proposals/ACP-0010-execution-store-deny.diff
    git apply         evolution/proposals/ACP-0010-execution-store-deny.diff

pre-image  settings.json  ec00099aed9649fd0f130ac331784174a37b2ab1fb38ff40bdf4b3835157bcd9

## 함께 치울 것

검증 중에 만든 `_workspace/execution/_acp8_probe.txt` 가 남아 있다. 확장자가
`.json` 이 아니라 `durable.scan_units()` 의 glob 에 걸리지 않으므로 동작에는
영향이 없지만, 셸 삭제가 이미 DENY 라 에이전트가 치울 수 없다. 적용하실 때
함께 지워 주십시오.
