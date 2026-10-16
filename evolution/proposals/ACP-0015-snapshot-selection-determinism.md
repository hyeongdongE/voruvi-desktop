# ACP-0015 — 되쓸 스냅샷을 시계가 아니라 이름으로 고른다

**상태**: 사람 결정 대기. 에이전트가 적용하지 않는다.
**분류**: 결함 수정. 이 시험 하나가 **정상 승격을 막는다** (두 번 연속 REJECTED).
**바꾸는 파일**: `tests/test_recovery.py` 하나. 시험 하나의 두 줄.

## 무엇이 막혔나

    promo-20260827T001814-0268ca94   REJECTED
    promo-20260827T002953-d72c852b   REJECTED   (같은 candidate, 재시도)

둘 다 승격 **전** 검증에서 멈췄고, 실패한 것은 하나다:

    SnapshotScopeTest.test_the_reduction_gives_up_exactly_the_caches_and_the_samples
    좁힌 범위로 되쓴 목록이 51개가 아니라 **81개**였다
    (차이 30 = company/contracts 15 + .claude/hooks 1 + .git/hooks *.sample 14)

## 원인 — 초 단위 시계에 매달린 선택

그 시험은 스냅샷 둘을 잇달아 찍는다: `p-wide`(펼친 범위 81개)와
`p-narrow`(줄인 범위 51개). 그리고 `restore_last_known_good()` 을 **어느
스냅샷인지 말하지 않고** 부른다. 그러면 `recovery.latest_lkg()` 가 고르는데,
그 함수는 manifest 의 `created_at` 으로 고르고 **그 값은 초 단위**다.

실측:

    이 기계(직접 실행)   p-wide 15:29:33 · p-narrow 15:29:34  -> 갈린다, 통과
    승격 격리 평면       둘이 **같은 초**            -> 동률, p-wide 가 뽑힌다, 실패

평면은 매번 같은 초에 들어간다 — 재시도해도 결과가 같았다. 즉 **이 시험이
서 있는 한 승격은 통과할 수 없다.** 시험이 재려던 성질이 아니라 기계 속도가
결과를 정한다.

## 무엇을 바꾸나

`self.snapshot(name)` 은 이미 그 스냅샷의 경로를 돌려주고,
`restore_last_known_good()` 은 이미 `lkg=` 로 스냅샷을 직접 받는다. 두 줄이다.

    home = self.snapshot(name)
    ... restore_last_known_good(root=self.root, lkg=home)

지목하면 이 시험이 재려던 것 — "**이** 스냅샷을 되쓰면 정확히 이 목록이
돌아온다" — 을 그대로 재면서 시계 의존이 사라진다.

## 이것이 약화인가

**아니다. 단언을 한 줄도 줄이지 않는다.** 되쓴 목록·해시·차집합·개수 30 을
보는 네 단언이 그대로 남는다. 없어지는 것은 "둘 중 어느 것이 최신인가" 라는
**시험의 의도가 아닌 우연**뿐이다. 오히려 지목이 더 정확하다 — 앞서는 통과할
때조차 `latest_lkg()` 가 우연히 맞은 것을 보고 있었다.

`latest_lkg()` 자체의 동률 처리는 건드리지 않는다. 그것은 복구 경로의 판정이고
이 패치의 범위가 아니다. 실제 운영에서 스냅샷 둘이 같은 초에 찍히는 일은
승격이 연달아 두 번 일어날 때뿐이며, 그 판단은 사람의 몫으로 남긴다.

## 실측 (격리 평면에서, canonical 은 읽기만)

    적용 전  targeted rc=1  위 시험 FAIL
    적용 후  targeted rc=0  Ran 227 tests — OK (skipped=2)

두 경우 모두 candidate 항목(`docs/HARNESS.md` 주석 한 줄)을 얹은 상태다.

## semantics 영향

    Trust / Authority / Gate / Evidence   전부 없음.
    집행 코드·정책·권한·게이트를 건드리지 않는다. 시험 하나의 두 줄이다.

## 적용

    git apply --check evolution/proposals/ACP-0015-snapshot-selection-determinism.diff
    git apply         evolution/proposals/ACP-0015-snapshot-selection-determinism.diff

pre-image  tests/test_recovery.py  45db235babf922619a14baf346f18f85508d522dc2a6f3809c15532d9e91baff
