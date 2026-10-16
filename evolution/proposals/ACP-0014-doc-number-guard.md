# ACP-0014 — 문서 대조를 붙들 수 있는 수에만 건다

**상태**: 사람 결정 대기. 에이전트가 적용하지 않는다.
**분류**: 결함 수정. 이 시험 하나가 **정상 승격을 구조적으로 막는다.**
**바꾸는 파일**: `tests/test_recovery.py` 하나. 시험 하나의 단언 목록.

## 무엇이 막혔나 (실측)

`promo-20260826T224957-865bd614` — 승인된 일회성 verification task #115 의
정상 승격이 `REJECTED` 됐다. 아무것도 반영되지 않았고 LKG 도 만들어지지
않았다. 거부한 자리는 승격 **전** 검증이고, 그 안에서 실패한 것은 하나다:

    ProposalArtifactTest.test_the_document_states_the_measured_numbers
    pattern='신뢰 뿌리 …[^|]*114 → 51'  가 문서에 없다
    문서는 '112 → 51' 이라고 적혀 있다

## 왜 문서를 고쳐서는 풀 수 없나

그 시험은 **자기가 도는 트리에서 직접 재서** 그 수를 문서에 요구한다. 그런데
재는 수(`unfiltered_trust_root_files`)에는 `__pycache__` 의 `.pyc` 가 들어
있고, 그 개수는 트리마다 다르다. 같은 커밋에서 실측한 값:

    87    캐시를 지운 갓 만든 사본
    108   같은 사본에서 전체 회귀를 한 번 돌린 뒤
    110   또 다른 사본
    112   canonical (지금)
    114   승격 격리 평면

승격은 **반드시 격리 평면에서** 검증한다 — `verify_tree()` 는 평면을 세우지
못하면 통과가 아니라 실패로 답하고, "격리 없이 대신 돌리는 길은 두지 않는다"
고 그 함수가 적어 두었다. 평면 사본의 캐시가 canonical 과 같을 수 없으므로,
**문서가 어떤 수를 적어도 두 트리에서 동시에 참일 수 없다.** 즉 이 단언이
서 있는 한 canonical 승격은 영원히 불가능하다.

## 무엇을 바꾸나

여섯 패턴 중 **펼친 수와 빠지는 수에 의존하는 넷을 뺀다.** 남기는 셋은 전부
줄인 뒤의 수(`reduced`)에 걸리고, 그 수는 `policy.TRUSTED_HARNESS_PATHS`
선언에서 나오며 파생 캐시를 포함하지 않아 트리와 무관하다.

    남는다   A 적용 후 {reduced}개
    남는다   Trust Root \d+ → {reduced}
    남는다   신뢰 뿌리 **디렉터리를 펼칠 때만** … → {reduced}
    뺀다     지금 {live}개 · 빠지는 것 {dropped}개 · 빠지는 {dropped}개는
             · Trust Root {live} → …

문장 자체는 계속 요구하므로 **문단이 조용히 사라지지는 못한다.** 바이트 표·
`.git` 표·대가 절·이행 구간을 보는 나머지 단언은 한 줄도 건드리지 않는다.

## 이것이 약화인가

**덮는 범위는 줄어든다.** 정직하게 적는다: 이제 이 시험은 "펼친 수가 문서와
같은가" 를 묻지 않는다. 대신 그 단언은 **어느 트리에서도 동시에 참이 될 수
없는 단언**이었고, 참이 될 수 없는 단언은 무엇도 지키지 못한 채 정상 경로만
막는다. 잃는 것은 휘발성 수치의 문서 동기화이고, 지키는 것은 승격 경로다.

더 센 대안(캐시를 신뢰 뿌리 펼침에서 아예 빼기)은 `harness/promotion.py` 를
바꾸는 일이고 그것은 ACP-0007 갈래 A 가 이미 한 일이다 — 지금 남은 것은
**펼치기 전** 목록이라 그 패치의 범위 밖이다. 여기서 정하지 않는다.

## semantics 영향

    Trust / Authority / Gate / Evidence   전부 없음.
    집행 코드·정책·권한·게이트를 건드리지 않는다. 시험 하나의 단언 목록이다.

## 적용

    git apply --check evolution/proposals/ACP-0014-doc-number-guard.diff
    git apply         evolution/proposals/ACP-0014-doc-number-guard.diff

pre-image  tests/test_recovery.py  53aa59966d6a27e2b2203f6f3bd19122ef3999bff3cce9848b7cd6fca111424a
