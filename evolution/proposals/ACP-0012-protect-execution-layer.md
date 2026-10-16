# ACP-0012 — 배선된 관문의 구현을 보호한다 (ACP-0011 의 짝)

**상태**: 사람 결정 대기. 에이전트가 적용하지 않는다.

## 정정 — 앞선 판에서 내가 틀리게 적었다

이 문서의 이전 판은 "`durable.py`·`governor.py` 는 git 이 추적하지 않으므로
fingerprint 가 두 파일의 변경을 보지 못한다" 고 적었다. **틀렸다.**

`fingerprint.tracked_files()` 는 `git ls-files -c -o --exclude-standard` 를
쓴다 — 추적 중인 것 **그리고 추적 예정인(=ignore 되지 않은)** 것을 함께 센다.
그 함수의 docstring 이 그렇게 말하고 있고, 실측도 같다:

    git ls-files -c -o --exclude-standard | grep harness/governor.py   -> 나온다
    governor.py 를 고치면 worktree_fingerprint 가 바뀐다               -> 바뀐다

즉 두 모듈은 **이미** 지문 안에 있고 evidence freshness 의 대상이다.

## 그러나 그 가시성은 **철회될 수 있다**

`-o` 로 잡히는 것은 추적되지 않는 파일이고, 그것은 `.gitignore` 한 줄로
사라진다. `.gitignore` 는 헌법 파일이 아니고 쓰기가 ALLOW 다(실측). 실측한
공격:

    .gitignore 에 `harness/governor.py` 한 줄 추가
      -> tracked_files() 에서 사라진다
      -> MAX_LIVE_UNITS = 9999 로 고쳐도 **지문이 움직이지 않는다**

추적되는 파일은 이 공격에 면역이다. `git ls-files -c` 는 색인 항목을
ignore 규칙과 무관하게 낸다. 실측:

    git add harness/governor.py  뒤에 같은 .gitignore 줄을 넣어도
      -> tracked_files() 에 그대로 있다
      -> MAX_LIVE_UNITS 를 고치면 지문이 움직인다

## 그래서 필요한 것은 두 가지고, 하나는 패치가 아니다

**(a) 사람이 실행할 것 — 두 모듈을 추적 대상으로 만든다.** 이것이 지문
가시성을 되돌릴 수 없게 만드는 **가장 작은 방법**이다. 코드 변경이 없다.

    git add harness/durable.py harness/governor.py tests/test_durable.py

커밋 여부는 사람이 지시할 일이라 이 문서가 정하지 않는다(`git add` 만으로도
`ls-files -c` 에는 들어간다).

**(b) 이 패치 — 쓰기를 막는다.** 지문은 **변경을 보이게** 할 뿐 막지는 않는다.
ACP-0011 이 적용되면 헌법 파일 `cli.py` 가 이 둘을 부르므로, 지키는 쪽이 관문의
구현을 다시 쓸 수 있으면 안 된다.

    파일                    헌법?   신뢰뿌리?  도구 쓰기 (적용 전)
    harness/cli.py          예      예         DENY
    harness/durable.py      아니오  아니오     **ALLOW**
    harness/governor.py     아니오  아니오     **ALLOW**

## 무엇이 바뀌나

    policy.TRUSTED_HARNESS_PATHS  + harness/durable.py · harness/governor.py
    permissions.deny              + 네 줄 (Edit/Write 각 둘)

ACP-0009·C1 과 같은 모양이다. 새 축도 새 어휘도 없다.

## 부작용 — 신뢰 뿌리가 49 -> 51

**새 LKG 스냅샷은 모든 패치를 적용한 뒤에** 떠야 한다. 먼저 뜨면 곧 낡는다.

## semantics 영향

    Trust      보호 **대상 집합**이 넓어진다. `semantics.ANCHORS` 는 그대로다.
    Authority / Gate / Evidence   없음.

## 적용

    git apply --check evolution/proposals/ACP-0012-protect-execution-layer.diff
    git apply         evolution/proposals/ACP-0012-protect-execution-layer.diff

pre-image  harness/policy.py  b509955f1e406856f6698b5eab6efb761406bbcddd195750f7c371d9e9c028ed
pre-image  .claude/settings.json  5aa9bff54ad116a8b1c4a8dddb4cfc18483af2b03fcaebcdddca1b1e1db61baf
