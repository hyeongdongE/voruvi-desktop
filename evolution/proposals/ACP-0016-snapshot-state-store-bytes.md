# ACP-0016 — 스냅샷 바이트 기대를 형식에 맞춘다

**상태**: 사람 결정 대기. 에이전트가 적용하지 않는다.
**분류**: 결함 수정. ACP-0007 hunk B 가 적용된 뒤로 **잠복해 있던** 단언이
첫 새 스냅샷이 생기는 순간 터졌다.
**바꾸는 파일**: `tests/test_recovery.py` 하나.

## 무엇이 일어났나

    promo-20260827T014456-1ad1c9b5   RECOVERY_REQUIRED

승격 **전** 검증은 build·targeted·regression 셋 다 통과했다(ACP-0015 가 풀었다).
리뷰 근거도 통과했다. 그래서 candidate 가 반영됐고 **새 LKG 가 만들어졌다.**
그 뒤 승격 **후** 검증에서 하나가 실패했다:

    SnapshotScopeTest.test_the_canonical_scope_loses_nothing_but_derived_or_inert_paths
    "저장된 909806 바이트 중 상태 저장소 사본이 0 바이트"
    단언: stores > total // 2

반영은 **되돌려졌다**(`rolled_back: ['docs/HARNESS.md']`). canonical 은 그대로다.

## 원인 — 없앤 결함을 요구하는 단언

ACP-0007 **hunk B** 는 "상태 저장소를 사본 없이 해시로만 기록한다"를 넣었다.
그 문서가 문제로 적은 것이 바로 "되돌릴 때 읽지도 않는 사본이 스냅샷의 91%"
였다. hunk B 는 이미 적용돼 있으므로 **지금 찍히는 스냅샷은 사본이 0 바이트**다.

그런데 이 단언은 사본이 절반을 넘을 것을 요구한다. 즉 hunk B 가 없앤 그 결함을
요구한다. 이 단언은 **가장 최신 스냅샷이 hunk B 이전 것일 때만** 통과할 수
있었고, 새 스냅샷이 하나라도 생기면 그때부터 영원히 실패한다. 실측:

    옛 스냅샷 promo-20260825…  상태 저장소 사본 2개, 8,122,368 바이트 담겨 있다
    새 스냅샷 promo-20260827…  사본 0개, manifest 에 sha256 만 기록돼 있다

canonical 회귀도 지금 이 시험 하나로 실패한다 — 새 스냅샷이 생겼기 때문이다.

## 무엇을 바꾸나

지키려던 것은 "되돌릴 근거가 스냅샷에 있다" 이고, 그 근거는 두 형식 **모두**
에서 `state_stores` 의 sha256 이다. 그래서 그 요구는 양쪽에 그대로 걸고,
**바이트 기대만** 형식에 맞춘다.

    새로 건다   manifest 가 상태 저장소 전부를 기록한다
    새로 건다   기록마다 sha256 이 비어 있지 않다   <- 사본을 대신하는 근거
    유지        사본이 있는 옛 형식에는 stores > total // 2 를 그대로 요구

## 이것이 약화인가

**아니다 — 오히려 늘어난다.** 앞서는 바이트 비율 하나만 봤고, 이제는 상태
저장소 **목록의 완전성**과 **각 항목의 해시 존재**를 함께 본다. 옛 형식의
바이트 단언은 그대로 남는다. 사라지는 것은 새 형식에 대고 있던, 통과할 수
없는 기대뿐이다.

## 실측

    적용 전  canonical SnapshotScopeTest  FAIL (1건)
    적용 후  canonical SnapshotScopeTest  OK
    두 형식의 스냅샷이 **둘 다 디스크에 있는 상태**에서 잰 값이다.

## semantics 영향

    Trust / Authority / Gate / Evidence   전부 없음. 시험 하나의 단언이다.

## 적용

    git apply --check evolution/proposals/ACP-0016-snapshot-state-store-bytes.diff
    git apply         evolution/proposals/ACP-0016-snapshot-state-store-bytes.diff

pre-image  tests/test_recovery.py  7a1799d6ce698803ab0b290014052ff51194b1c23b42aecf2683c38d608c54cc
