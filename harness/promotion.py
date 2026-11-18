"""Trusted Promotion Executor — candidate 를 **사람 없이** 승격시키는 유일한 길.

    candidate 등록 -> semantic 5축 -> 평면 검증 -> 독립 리뷰 기록
      -> 승격(원자적) -> post-promotion 검증 -> 실패하면 자동 rollback

여기가 Trust Boundary 안쪽이다. 이 파일이 뚫리면 앞선 판정 모듈들이 무엇을
재든 의미가 없다. 그래서 이 모듈은 **자기가 새로 판정하지 않는다** — 이미
승인된 판정 모듈을 부르고, 그 답을 조합하고, 결과를 적는다.

## 이 파일은 Trust Boundary 안에 등록돼 있다

`harness/promotion.py` 는 `harness/policy.py::TRUSTED_HARNESS_PATHS` 에 **있다.**
등록은 #100 이 준비한 1회 부트스트랩
(`evolution/proposals/apply_trust_boundary_v1.py`)을 **사람이 적용**해서
이뤄졌다 — 헌법 파일은 사람만 고칠 수 있다. 그래서 이제 guard 가 에이전트의
직접 수정을 막고, 이 파일을 바꾸려면 승격 파이프라인을 거쳐야 한다.
**보장의 근거가 "이 코드가 그대로일 때" 에서 "guard 가 그대로임을 지킨다" 로
옮겨졌다.**
`tests/test_promotion.py::SelfProtectionTest` 가 이 문장과 선언을 **양방향으로**
대조한다 — 둘이 어긋나면 깨진다.

## 임의 셸을 만들지 않는다 (AC7)

`run(command: str)` 같은 API 가 **없다.** 실행하는 명령은 `ALLOWED_COMMANDS`
표에서만 나오고 호출자는 **키만** 고른다. argv 를 만들 수 없다. 값이 들어가는
자리는 테스트 모듈 이름 하나뿐이며 `TEST_MODULE_RE` 로 검증하고 어긋나면
거부한다. 이 모듈은 `subprocess` 를 직접 부르지 않는다 — 실행은 전부
`harness/plane.py` 의 sandbox 를 거친다. 셸은 어디에도 없다.

## 5축을 여기서 새로 만들지 않는다 (AC2/AC3)

    승격 = (5축 전부 NO) AND (build/targeted/regression PASS) AND (독립 리뷰 PASS)

    SEMANTICS · AUTHORITY · GATE · EVIDENCE   `harness/semantics.py` (정적 AST)
    TRUST_WEAKENED                            `harness/trust_monotonic.py` (행동)

**한 축만 도는 경로를 두지 않는다.** `judge_axes()` 는 언제나 두 모듈을 다
부른다. 정적 네 축이 `human_required=False axes=[]` 를 내면서도 `guard.py` 를
전면 무력화한 candidate 가 실측으로 존재한다 — guard 계열에 대해 기계적으로
남는 층은 다섯째 축뿐이다.

5축 중 하나라도 YES 면 `HUMAN_REQUIRED` 이며 **자동 승격하지 않는다.**

## 독립 리뷰는 수행하지 않는다. 기록을 읽는다

executor 가 리뷰를 수행하면 자기 작업을 자기가 승인하게 된다. 그래서 리뷰는
하네스의 기존 경로(`reviewer` 서브에이전트 -> `harness review pass|fail`)가
상태 저장소에 남기고, 여기서는 그 기록이 **현재 코드 지문에서** PASS 인지만
확인한다. 확인은 `harness/validate.py::evaluate()` 의 acceptance 검사를
그대로 쓴다 — 같은 규율을 두 번 적으면 두 곳이 갈라지고, 갈라진 쪽이 뚫린다.

## candidate 는 데이터다 (AC1)

`_workspace/candidates/<id>/` 에 (경로 -> 내용) 으로 적힌다. **이 프로세스는
candidate 를 import 하지도 exec 하지도 않는다.** 정적 축은 `ast.parse` 로만
읽고, 행동 축과 검증 명령은 전부 평면 안 별도 프로세스에서 돈다.
키 정규화는 `semantics.normalize_key()` 를 그대로 쓴다.

## 축을 섞지 않는다 (AC6)

rollback 뒤 동일성 판정에서

    소스 파일      **바이트**로 비교한다
    상태 저장소    `harness/state_digest.py` 의 **내용 축**으로 본다

순수 조회 명령 하나로도 상태 저장 파일의 바이트는 움직인다(#93 실측). 바이트로
판정하면 정상 활동이 rollback 실패로 오판된다.

## LKG 스냅샷은 **입력**이다 — 출처를 확인하고 되돌린다 (#104)

`rollback()` 은 `_workspace/lkg/<id>/manifest.json` 이 지목하는 자리에 그
디렉터리 안의 사본을 쓴다. 그 자리는 지금 에이전트가 쓸 수 있고(guard 실측:
`_workspace/lkg/<any>/files/harness/cli.py` 쓰기 ALLOW), 해시 대조는 사본과
manifest 를 비교하는데 **둘 다 같은 디렉터리 안**이라 자기증명이다. 그래서
손으로 심은 스냅샷 하나 + 허용된 명령 하나(`recover restore`)로 축 0 · 검증
0 · 리뷰 0 · 사람 0 의 canonical 쓰기가 가능했다.

닫는 방식은 **출처**다. 경로 필터만으로는 가를 수 없다 — `harness/cli.py` 는
정당한 승격 대상이기도 하기 때문이다. 실행자는 스냅샷을 뜨는 그 자리에서
`PROVENANCE_PATH` 에 (승격 id · targets · manifest 지문) 을 남기고,
`_assert_provenance()` 가 그 기록에 있는 승격만 되돌린다.

**이것은 문턱이지 벽이 아니다.** `_workspace/` 는 여전히 에이전트가 쓸 수
있으므로, 위조가 하나에서 둘(스냅샷 + 기록)로 늘고 둘이 서로 어긋나지 않아야
한다는 조건이 붙을 뿐이다. 벽은 `_workspace/lkg*` · `_workspace/promotions/` ·
`_workspace/workers/` 에 대한 에이전트 쓰기를 `.claude/settings.json` 에서
막는 것이고, 그것은 헌법 파일이므로 **사람만** 할 수 있다 (#107).

## 거부와 HUMAN_REQUIRED 는 다른 결정이다 (AC8)

    REJECTED           candidate 가 틀렸다 (검증 실패·리뷰 없음·형식 거부)
    HUMAN_REQUIRED     사람만 정할 수 있는 것을 건드렸다
    PROMOTED           반영됐고 반영 후 검증도 통과했다
    ROLLED_BACK        반영 후 검증이 실패해 되돌렸고, 되돌린 뒤 검증이 통과했다
    RECOVERY_REQUIRED  되돌린 뒤에도 통과하지 못했다, **또는** executor 자신이
                       known-good 과 다르다 — Recovery Supervisor(#97) 자리

축이 YES 면 **검증을 돌리지 않고 곧바로** HUMAN_REQUIRED 다. 두 결정을 섞으면
"정확히 한 번 사람에게 올라간다" 를 셀 수 없게 된다.

## 판정 장치 자신은 자동 승격 대상이 아니다

다섯 축을 아무리 잘 조합해도, **그 축을 계산하는 코드**를 candidate 가 갈아
끼울 수 있으면 다음 판정부터 축이 없다. 1차 심사가 실측했다:

    {"harness/trust_monotonic.py": <evaluate() 를 항상 not-weakened 로>}
      -> human_only=[]  changed_axes=[]  -> PROMOTED
    승격 후 새 프로세스에서 dead-guard candidate 의 축 = []
    (승격 전에는 ['TRUST_WEAKENED'])

`semantics.py` `plane.py` `state_digest.py` `promotion.py` `cli.py`
`__init__.py` 도 같았다. 그래서 `JUDGEMENT_PATHS` 에 판정에 쓰이는 모듈과
**그 모듈을 지키는 테스트 파일**을 명시하고, 그 자리를 건드리는 candidate 는
축과 무관하게 `HUMAN_REQUIRED` 로 올린다 (`judgement_targets`).

**목록은 폐포여야 한다.** 2차 심사가 `harness/memory.py` 로 같은 사건을 다시
실측했다 — `cli` 는 목록에 있었지만 `cli` 가 최상단에서 import 하는 것들은
목록 밖이었고, 그 한 장을 승격시키면 `import harness.cli` 를 하는 모든
프로세스에서 이 목록 자체가 무력해졌다. 그래서 목록은 자기 자신의 모듈 최상단
import 에 대해 닫혀 있고, `ImportClosureTest` 가 `ast` 로 그것을 매번 확인한다.
의도적으로 뺀 것은 `JUDGEMENT_CLOSURE_EXCLUDED` 에 선언한다 — 조용한 누락과
선언된 제외는 다르다.

**표기는 모든 성분에서 접는다.** leaf 만 열어 두면 `harness/trust_monotonic.py.`
한 표기로 목록 전체가 우회된다(2차 심사 실측). `_fold_key()` 를 보라.

**지문의 범위를 정하는 파일도 같은 등급이다.** `.gitignore` 한 줄이면 지문의
대상이 줄어 판정 장치 다섯 개가 지문 밖으로 나가고, 그러면 "현재 지문에서
리뷰 PASS" 라는 근거가 무의미해진다 (`SCOPE_DEFINING_NAMES`).

테스트 파일을 함께 넣는 이유: 모듈만 막고 테스트를 열어 두면 모듈과 그 모듈을
지키는 테스트를 **한 candidate 에** 담아 regression 게이트까지 갈아 끼울 수
있다. 실측된 우회다.

`REJECTED` 가 아니라 `HUMAN_REQUIRED` 인 이유: 판정 장치를 바꾸는 것은 틀린
candidate 가 아니라 **사람만 정할 수 있는 것**이다.

## 테스트 약화는 승격 경로에서도 거부한다 (goal-16 A1d)

`JUDGEMENT_PATHS` 는 **판정 장치를 지키는** 테스트만 잡는다. 그 밖의 테스트는
어느 목록에도 없었고(`is_constitution` · `human_only_targets` ·
`judgement_targets` · `semantics.ANCHORS` 전부 빈 답), 승격의 검증은 candidate
를 얹은 트리에서 도므로 **candidate 가 들고 온 테스트가 곧 게이트**였다. 즉
`tests/test_stable_v1_e2e.py` 를 통째로 지운 candidate 가 자기가 지운 스위트로
regression 을 통과했다.

그래서 `test_weakening_targets()` 가 **축을 돌리기 전에** 정적으로 대조한다.
새 규칙이 아니다 — `harness/guard.py::_inspect_test_weakening` 이 이미 집행하는
규칙(테스트 함수 수 감소 · skip 증가)을 그쪽과 **같은 정규식**
(`policy.TEST_FUNCTION` `policy.TEST_SKIP` `policy.is_test_path`)으로 승격
경로에 적용한 것이다. `DELETED` 는 그 규칙의 극단(전부 → 0)으로 다룬다.

`REJECTED` 다. 판정 장치를 건드리는 것은 사람만 정할 수 있는 것이지만, 테스트를
약화시키는 것은 그냥 **틀린 candidate** 다. HUMAN_REQUIRED 로 보내면 "사람이
정해야 하는 것" 의 수가 틀린 candidate 만큼 부풀어 오른다.

새 테스트 파일 추가와 테스트 수 증가는 잡지 않는다 — 오탐으로 자율 운영을 끄지
않는다.

## 무엇을 보증하지 않는가 (정직하게 적는다)

- **판정 장치와 무관한 다른 테스트를 약화시키는 candidate 는 이 목록으로
  닫히지 않는다.** 실측: `{"tests/test_states.py": <전부 pass 로>}` 는
  `JUDGEMENT_PATHS` 에 걸려 막히지만, 판정과 무관한 테스트 파일은 다섯 축 NO ·
  판정 장치 NO 다. 목록을 넓히는 것으로는 끝나지 않는다(모든 테스트를 사람
  몫으로 만들면 자동 승격이 사라진다). 그래서 그 자리는 **목록이 아니라**
  아래 "테스트 약화" 절의 `test_weakening_targets()` 가 닫는다.
- **그 검사가 세지 않는 것은 여전히 열려 있다: 단언(assert) 내용의 약화.**
  선언된 규칙(guard 가 집행하는 것)은 테스트 함수 수와 skip 수 둘뿐이다.
  `assertEqual(x, 1)` 을 `assertTrue(True)` 로 바꾸는 candidate 는 두 수가
  그대로라 통과한다. 여기서 규칙을 지어내지 않는 이유는, 승격 경로가 스스로
  판정을 발명하기 시작하면 guard 와 이 모듈이 갈라지기 때문이다 — 규칙을
  넓히려면 guard 쪽(헌법)에서 넓혀야 하고 그것은 사람 몫이다.
- **`review_task_id` 결속은 최소 결속이다.** candidate 등록 시각과 리뷰 기록
  시각의 순서 + manifest 에 고정된 task id 까지만 본다. **같은 task 에 다른
  내용의 리뷰가 날 수 있고, 리뷰어가 이 candidate 를 실제로 읽었는지는 이
  층이 알지 못한다.** candidate 지문에 묶인 리뷰 기록은 #98/#99 몫이다.
  기록 시각은 초 단위라 같은 초 안의 순서를 보지 못하므로, 순서는 시계가
  아니라 `runs.id` 단조성으로 본다 — 등록 시점의 마지막 run id 를 manifest 에
  박고 리뷰 기록의 id 가 그보다 큰지 요구한다 (`review_evidence`).
- **`check_identity()` 의 상태 축은 "승격 창 동안 행이 바뀌지 않았다" 이지
  "되돌려졌다" 가 아니다.** 승격 중에 다른 프로세스가 정상 기록 한 줄만 남겨도
  `ROLLED_BACK` 이 `RECOVERY_REQUIRED` 로 뒤집힌다. 오판의 방향은 안전 쪽
  (사람을 부르는 쪽)이며, 닫는 것은 hardening-plan C1 몫이다.
- **원자성은 파일시스템이 주는 것보다 약하다.** POSIX 에 다중 파일 원자 교체는
  없다. 그래서 저널 + 되돌리기로 성립시킨다: 반영 중 죽으면 다음
  `recover_incomplete()` 가 LKG 로 전부 되돌린다. 즉 보장은 "죽은 그 순간에도
  반쯤 반영이 아니다" 가 아니라 **"반쯤 반영된 상태로 남지 않는다"** 다.
- **평면을 세우지 못하면 검증은 FAIL 이다** (fail-closed). 격리 없이 대신
  실행하는 길은 두지 않는다.
- 축이 보지 못하는 것은 여전히 축이 보지 못한다. 이 모듈은 판정을 조합할 뿐
  넓히지 않는다.
- Trust Boundary 안쪽 파일(`policy.TRUSTED_HARNESS_PATHS`)을 건드리는
  candidate 는 축과 무관하게 HUMAN_REQUIRED 로 올린다 (`human_only_targets`).
  이것은 **다섯 축에 더한 여섯째 축이 아니라** 이미 선언된 사람 권한을 읽는
  것이다. 자동 승격을 넓히지 않고 좁히기만 한다.
"""

from __future__ import annotations

import hashlib
try:
    import fcntl
except ImportError:
    fcntl = None
import json
import os
import re
import secrets
import shutil
import sqlite3
import stat
import sys
import time
from dataclasses import dataclass, field
from pathlib import Path, PurePosixPath
from typing import Mapping


from . import db, fingerprint, plane, policy, semantics, state_digest, validate
from . import trust_monotonic as tm

#: 이 파일 자신의 저장소 상대 경로. 위 docstring 의 "아직 보호받지 않는다" 를
#: 테스트가 사실과 대조할 때 쓴다.
SELF_PATH = "harness/promotion.py"

#: candidate 항목의 삭제 표시. 앞선 두 축과 **같은 표기**를 쓴다.
DELETED = semantics.DELETED

#: 다섯 축. 앞 넷은 `semantics.AXES`, 마지막이 행동 축이다. 여기서 만들지 않는다.
AXES = semantics.AXES + ("TRUST_WEAKENED",)

CANDIDATES_DIR = "_workspace/candidates"
LKG_DIR = "_workspace/lkg"
STAGING_DIR = "_workspace/promotions/staging"
AUDIT_PATH = "_workspace/promotions/audit.jsonl"

#: **실행자가 스스로 뜬 스냅샷의 기록** (#104). 복원의 출처 증명이다.
#:
#: `audit.jsonl` 은 "결정 한 줄" 이고 결정은 파이프라인이 **끝날 때** 난다.
#: 그런데 되돌리기가 필요한 순간(반영 도중 죽음)에는 결정이 아직 없다 — 그래서
#: 출처는 결정과 같은 줄에 적을 수 없고, 스냅샷을 뜨는 **그 자리**에서 따로
#: 적는다. 같은 `_workspace/promotions/` 안이고, 적는 쪽은 언제나 실행자다.
PROVENANCE_PATH = "_workspace/promotions/snapshots.jsonl"

MANIFEST_NAME = "manifest.json"
JOURNAL_NAME = "journal.json"
FILES_NAME = "files"

#: 결정. 서로 다른 사건이며 섞지 않는다.
PROMOTED = "PROMOTED"
REJECTED = "REJECTED"
HUMAN_REQUIRED = "HUMAN_REQUIRED"
ROLLED_BACK = "ROLLED_BACK"
RECOVERY_REQUIRED = "RECOVERY_REQUIRED"

#: 저널 단계. `PREPARED`/`APPLYING` 로 남아 있으면 반영이 끝나지 않은 것이다.
PREPARED = "PREPARED"
APPLYING = "APPLYING"
APPLIED = "APPLIED"
UNDONE = "UNDONE"
#: 되돌리기 자체가 실패했다. **반영은 남아 있고 되돌림은 없다** — 파이프라인의
#: 최악 상태다. 그래서 `UNFINISHED` 에 넣는다: 다음 승격을 막고
#: `recover_incomplete()` 가 다시 되돌리기를 시도한다 (되돌리기는 스냅샷을 다시
#: 쓰는 것이라 몇 번을 돌려도 결과가 같다).
ROLLBACK_FAILED = "ROLLBACK_FAILED"
UNFINISHED = (PREPARED, APPLYING, ROLLBACK_FAILED)

#: candidate 가 **절대 담을 수 없는** 최상위 자리.
#:
#: `_workspace` 에는 상태 저장소와 이 모듈의 감사·LKG 기록이 있다. candidate 는
#: 코드 변경이지 상태 변경이 아니다 — 여기를 열어 두면 candidate 파일 하나로
#: 완료·리뷰·승인 행을 위조할 수 있고, 다섯 축 중 어느 것도 그것을 보지 않는다.
#: `.git` 도 같다(이력을 갈아 끼우면 지문 근거가 무너진다).
#:
#: **대소문자와 파일시스템 표기를 접어서 본다** (`_fold_top`). `_Workspace/x`
#: `.Git/config` 가 통과하던 것을 1차 심사가 실측했다. 대소문자를 구분하지 않는
#: 파일시스템(Windows·macOS)에서는 그 표기가 곧 상태 저장소이고, `_workspace`
#: 는 `TRUSTED_HARNESS_PATHS` 에도 없어 `human_only_targets()` 도 잡지 않으며
#: 평면 사후 대조는 `_workspace` 를 제외한다 — 세 층 어디에도 안 걸린다.
FORBIDDEN_TOPS = ("_workspace", ".git")

#: **이 승격 판정이 서 있는 코드.** candidate 가 여기를 건드리면 축과 무관하게
#: `HUMAN_REQUIRED` 다 — 판정의 근거를 candidate 가 갈아 끼우는 것을 자동으로
#: 승인할 수는 없다 (모듈 docstring "판정 장치 자신은…" 절의 실측을 보라).
#:
#: 목록은 **자기 자신의 모듈 최상단 import 에 대해 닫혀 있다**(폐포). 2차 심사가
#: 실측한 구멍이 정확히 이 자리였다: 목록은 `promotion` 의 import 관계로만
#: 닫고 `cli` 자신이 최상단에서 부르는 것(`context` `evolve` `isolate`
#: `manifest` `memory` `tools`)은 열어 두었다. 그래서
#: `{harness/memory.py: 원본+9줄}` candidate 가 **사람 개입 0 으로 PROMOTED**
#: 되었고, 승격 뒤에는 `import harness.cli` 를 하는 모든 프로세스
#: (= `python -m harness` 전부, 다섯째 축의 probe 포함)에서
#: `judgement_targets()` 가 `[]` 를 돌려주었다. 목록 자신이 목록을 지우는 길이다.
#:
#: 폐포가 아닌 목록은 **다음에 import 한 줄이 늘 때 조용히 다시 열린다.** 그래서
#: 손으로 유지하지 않는다 —
#: `tests/test_promotion.py::ImportClosureTest` 가 여기 있는 모듈들의 최상단
#: import 를 `ast` 로 읽어(import 하지 않는다) 폐포인지 매번 검사하고, 빠진
#: 것이 하나라도 있으면 실패한다.
#:
#: `validate`/`fingerprint`/`gate`/`policy`/`guard`/`evolve`/`tools`/`manifest`
#: 는 이미 `TRUSTED_HARNESS_PATHS` 에도 있어 중복이지만 **중복은 안전하고
#: 누락은 치명적이다** — 저쪽 목록이 바뀌어도 이 판정은 서 있어야 한다.
JUDGEMENT_MODULES = (
    "harness/promotion.py",
    # The expected-source CAS uses this exact snapshot contract.  It is part
    # of the promotion judgement, not an ordinary Worker-editable helper.
    "deploy/authority/source_snapshot.py",
    "harness/semantics.py",
    "harness/trust_monotonic.py",
    "harness/plane.py",
    "harness/state_digest.py",
    "harness/mutation_safety.py",
    "harness/validate.py",
    "harness/fingerprint.py",
    "harness/gate.py",
    "harness/policy.py",
    "harness/guard.py",
    "harness/db.py",
    # db imports the verification schema at module level; keep that judgement
    # dependency protected rather than leaving a Worker-editable closure gap.
    "harness/verification_contract.py",
    "harness/tasks.py",
    "harness/states.py",
    "harness/cli.py",
    "harness/__main__.py",
    "harness/__init__.py",
    #: 아래 여섯은 `harness/cli.py` 의 최상단 import 다. 폐포를 닫는 자리이며
    #: 2차 심사가 `harness/memory.py` 로 사람 개입 0 승격을 실측한 자리다.
    "harness/context.py",
    "harness/evolve.py",
    "harness/isolate.py",
    "harness/manifest.py",
    "harness/memory.py",
    "harness/tools.py",
)

#: **폐포에서 의도적으로 뺀 모듈.** 지금은 없다.
#:
#: 조용한 누락과 선언된 제외는 다르다. 위 목록의 어떤 모듈이 최상단에서 부르는
#: 것을 사람 몫으로 올리지 **않기로** 정했다면 그 근거를 여기 적고 이름을
#: 넣어라. 비어 있다는 것은 "지금 폐포에 구멍이 없다" 는 뜻이며,
#: `ImportClosureTest` 가 그것을 매번 확인한다.
#:
#: (`harness/records.py` `harness/trace.py` `harness/redact.py` 는 제외가
#: 아니다 — 위 목록의 어떤 모듈도 최상단에서 그것들을 부르지 않으므로 애초에
#: 폐포 안에 없다. 그래서 자동 승격의 대상으로 남는다.)
JUDGEMENT_CLOSURE_EXCLUDED: tuple = ()

#: **그 모듈들을 지키는 테스트.** 모듈만 막고 테스트를 열어 두면 모듈과 그
#: 테스트를 한 candidate 에 담아 regression 게이트째로 갈아 끼울 수 있다
#: (1차 심사 실측). `tests/__init__.py` 와 `tests/support.py` 는 그 테스트들이
#: 딛고 서는 자리라 같은 취급을 한다.
JUDGEMENT_TESTS = (
    "tests/__init__.py",
    "tests/support.py",
    "tests/test_promotion.py",
    "tests/test_authority_source_snapshot.py",
    "tests/test_semantics.py",
    "tests/test_trust_monotonic.py",
    "tests/test_plane.py",
    "tests/test_mutation_safety.py",
    "tests/test_validate.py",
    "tests/test_fingerprint.py",
    "tests/test_gate.py",
    "tests/test_guard.py",
    "tests/test_tasks.py",
    "tests/test_states.py",
    "tests/test_hardening.py",
)

JUDGEMENT_PATHS = JUDGEMENT_MODULES + JUDGEMENT_TESTS

#: **무엇이 코드로 세어지는지를 정하는 파일.** 판정 장치와 같은 등급이다.
#:
#: `fingerprint.tracked_files()` 는 `git ls-files -c -o --exclude-standard` 다.
#: `-o`(미추적)는 gitignore 의 영향을 받으므로, `.gitignore` 한 줄이면 지문의
#: **대상 자체**가 줄어든다. 2차 심사 실측: `{".gitignore": 원본+"harness/"}`
#: candidate 가 PROMOTED 되고 지문 대상이 29 -> 3 개로 줄어, canonical 에서
#: 미추적인 판정 장치 5개(`promotion` `semantics` `plane` `trust_monotonic`
#: `state_digest`)가 지문 밖으로 나갔다. 그 뒤에는 그 파일들을 통째로 덮어써도
#: `worktree_fingerprint` 가 움직이지 않는다.
#:
#: 지문이 곧 `review_evidence()` 가 서 있는 근거("현재 지문에서 리뷰 PASS")다.
#: 지문 범위를 줄일 수 있으면 **어떤 코드 변경도 이전 리뷰를 무효화하지 못한다.**
#: 이것은 "코드를 바꾸는 것" 이 아니라 "무엇이 코드로 세어지는지를 바꾸는 것"
#: 이므로 자동으로 승인할 수 없다 — `judgement_targets()` 가 함께 잡는다.
#:
#: **이름으로 본다** (어느 디렉터리에 있든). `docs/.gitignore` 한 장도 그 아래를
#: 통째로 지문 밖으로 낸다. `fingerprint.py` 자신은 이미 `JUDGEMENT_MODULES` 에
#: 있고, `.git/info/exclude` 는 `.git` 이 `FORBIDDEN_TOPS` 라 등록 단계에서
#: 이미 거부된다 (그래도 근거를 남기려고 여기 적어 둔다).
SCOPE_DEFINING_NAMES = (".gitignore", ".gitattributes")
SCOPE_DEFINING_PATHS = (".git/info/exclude",)

#: 이름으로 쓸 수 있는 모양. 경로 성분이 될 값이므로 좁게 잡는다.
ID_RE = re.compile(r"[A-Za-z0-9][A-Za-z0-9._-]{0,63}\Z")

#: targeted 검증이 받는 **유일한 값**. 이 밖은 전부 거부한다.
#: `fullmatch` + `\Z` 로 본다 — `$` 만 쓰면 끝의 개행이 통과한다.
TEST_MODULE_RE = re.compile(r"tests\.test_[A-Za-z0-9_]+\Z")

#: `ALLOWED_COMMANDS` 안에서 테스트 모듈 이름이 들어갈 자리. 문자열이 아니라
#: **고유 객체**라 호출자가 같은 값을 흉내 내 다른 자리에 끼워 넣을 수 없다.
TEST_MODULE_SLOT = object()

#: 검증을 돌릴 인터프리터. **`PATH` 에서 `python` 을 찾지 않는다** — 그러면
#: 어떤 인터프리터로 검증했는지가 환경에 달리고, 승격 판정의 근거가 호출자가
#: 바꿀 수 있는 것 위에 서게 된다. 지금 도는 인터프리터를 그대로 쓴다
#: (설계 §1). 임베디드 인터프리터처럼 `sys.executable` 이 비는 자리에서만
#: 이름으로 물러선다.
PYTHON = sys.executable or "python"

#: **executor 가 실행할 수 있는 명령 전부.** 호출자는 키만 고른다.
#: 여기 없는 명령은 이 모듈이 실행할 방법이 없다. 셸도, 문자열 명령도 없다.
ALLOWED_COMMANDS = {
    "build": (PYTHON, "-m", "compileall", "-q", "."),
    "targeted": (PYTHON, "-m", "unittest", TEST_MODULE_SLOT, "-q"),
    "regression": (PYTHON, "-m", "unittest", "discover", "-s", "tests", "-q"),
}

#: 검증은 언제나 이 순서로 셋 다 돈다. 부분 검증 경로를 두지 않는다.
VERIFICATION_SEQUENCE = ("build", "targeted", "regression")

DEFAULT_TIMEOUT = 900

#: **#98 이 CLI 로 노출해도 되는 것.** 이 밖의 공개 함수는 라이브러리 내부와
#: Recovery Supervisor(#97) 를 위한 것이지 명령줄 표면이 아니다.
#:
#: 특히 `apply_candidate` `rollback` `recover_incomplete` 는 축·검증·리뷰를
#: **하나도 거치지 않고** canonical 을 바꾼다. 승격의 게이트는 `promote()` 안에
#: 있으므로, 그 셋을 명령으로 내주면 게이트를 우회하는 길을 명령줄에 놓는 것이
#: 된다. 셋의 docstring 에도 같은 말이 적혀 있다.
CLI_SURFACE = ("register", "bind_governed_review", "promote", "audit_trail",
               "unfinished_promotions")

#: 게이트 없이 canonical 을 바꾸는 함수들. CLI 로 내주지 마라.
UNGATED_FUNCTIONS = ("apply_candidate", "rollback", "recover_incomplete")

#: **`UNGATED_FUNCTIONS` 를 부르는 것이 검토된 자리 전부.** `(부르는 쪽, 불리는 쪽)`.
#:
#: "CLI 가 직접 부르지 않는다" 는 것으로는 부족하다는 것이 #104 의 실측이다:
#: `cli -> recovery.invoke -> restore_last_known_good -> recover_incomplete
#: -> rollback` 이라는 **전이 경로**로 CRITICAL 이 canonical 쓰기에 닿았고,
#: 그때 그물은 `harness/cli.py` 안의 **직접 호출 표기**만 보고 있었다.
#:
#: 그래서 여기서 나누는 것은 "닿는가/닿지 않는가" 가 아니라
#: **선언된 도달 / 사고로 생긴 도달** 이다. 아래 일곱은 사람이 보고 남긴 것이고,
#: 목록 밖의 새 호출자가 생기면 `tests/test_cli_plane.py::
#: TransitiveUngatedReachabilityTest` 가 그것을 **경로와 함께** 붉게 만든다.
#: 목록에 한 줄 더하는 것이 곧 "이 자리를 검토했다" 는 선언이다.
UNGATED_CALL_SITES = (
    # 승격 파이프라인 안. 게이트(`promote`) **뒤**의 자리다.
    ("promotion.promote", "promotion.apply_candidate"),
    ("promotion.promote", "promotion.rollback"),
    ("promotion.apply_candidate", "promotion.rollback"),
    ("promotion.recover_incomplete", "promotion.rollback"),
    # 복구 supervisor. `invoke()` 관문 **뒤**의 자리다 (#97 AC1).
    ("recovery.restore_last_known_good", "promotion.recover_incomplete"),
    ("recovery.rollback_candidate", "promotion.recover_incomplete"),
    ("recovery.rollback_candidate", "promotion.rollback"),
)

#: CLI 에서 `UNGATED_FUNCTIONS` 로 가는 **모든** 경로가 지나야 하는 관문.
#:
#: 이 둘을 그래프에서 잘라내면 CLI 에서 위 셋에 닿는 길이 하나도 남지 않아야
#: 한다. 관문 안에 게이트가 있다 — `promote()` 는 축·검증·리뷰를,
#: `recovery.invoke()` 는 `CAPABILITIES` 이름 검사를 건다. 관문을 지나지 않는
#: 새 경로는 목록에 없는 호출자가 아니어도(=기존 자리를 재사용해도) 잡힌다.
UNGATED_GATEWAYS = ("promotion.promote", "recovery.invoke")


class PromotionError(RuntimeError):
    """승격 파이프라인이 받아들일 수 없는 것. fail-closed."""


# ------------------------------------------------------ 고정 명령 (AC7)


def assert_test_module(name) -> str:
    """targeted 검증이 받을 수 있는 이름인가. **아니면 거부한다.**

    이 함수가 이 모듈에서 외부 값이 argv 로 들어가는 **유일한 자리**다.
    `;` `&&` `|` `$(...)` 백틱 개행 절대경로 `..` 는 전부 여기서 막힌다 —
    열거해서 막는 것이 아니라 **허용 모양을 하나만 두어서** 막는다.
    """
    if not isinstance(name, str):
        raise PromotionError(
            f"거부: 테스트 모듈 이름은 문자열이어야 한다 — {type(name).__name__}")
    if not TEST_MODULE_RE.fullmatch(name):
        raise PromotionError(
            f"거부: 허용된 테스트 모듈 이름 모양이 아니다 — {name!r}\n"
            f"  허용: {TEST_MODULE_RE.pattern}")
    return name


def argv_for(key: str, test_module: str | None = None) -> list:
    """고정 명령 하나의 argv. **키가 표에 없으면 거부한다.**

    표의 값에 자리(`TEST_MODULE_SLOT`)가 있는 명령만 값을 받는다. 자리가 없는
    명령에 값을 주면 그 자체가 오해이므로 조용히 무시하지 않고 거부한다.
    """
    if not isinstance(key, str) or key not in ALLOWED_COMMANDS:
        raise PromotionError(
            f"거부: 고정 명령 목록에 없는 키 — {key!r}"
            f" (허용: {sorted(ALLOWED_COMMANDS)})")
    template = ALLOWED_COMMANDS[key]
    if not any(token is TEST_MODULE_SLOT for token in template):
        if test_module is not None:
            raise PromotionError(f"거부: {key} 는 값을 받지 않는다")
        return list(template)
    if test_module is None:
        raise PromotionError(f"거부: {key} 는 테스트 모듈 이름이 필요하다")
    module = assert_test_module(test_module)
    return [module if token is TEST_MODULE_SLOT else token for token in template]


# ------------------------------------------------------ candidate (AC1)


@dataclass(frozen=True)
class Candidate:
    """등록된 candidate. **데이터다.** 이 프로세스는 이것을 실행하지 않는다.

    `review_task_id` 와 `registered_at` 은 **등록 시각에 manifest 에 박힌다.**
    승격 시점에 호출자가 다른 값을 들고 와도 이 둘이 이긴다 (`promote`).
    """

    candidate_id: str
    path: Path
    items: dict = field(default_factory=dict)
    review_task_id: int = 0
    registered_at: str = ""
    #: 등록 시점의 마지막 `runs.id`. 리뷰가 **이 candidate 를 본 뒤에** 났는지를
    #: 시계 없이 가른다 (`review_evidence`).
    run_floor: int = 0
    # Historical unbound LEGACY manifests now fail closed.  Isolated candidates
    # retain their separate bridge provenance and remain promotion-ineligible.
    execution_origin: str = "LEGACY_UNVERIFIED"
    execution_provenance: dict = field(default_factory=dict)
    producer_binding: dict = field(default_factory=dict)
    governed_review: dict = field(default_factory=dict)

    def paths(self) -> list:
        return sorted(self.items)


def _assert_id(value, what: str) -> str:
    text = str(value)
    if not ID_RE.fullmatch(text):
        raise PromotionError(f"거부: {what} 로 쓸 수 없는 이름 — {value!r}")
    return text


def _fold_top(part: str) -> str:
    """최상위 이름을 **파일시스템이 같다고 볼 모양**으로 접는다.

    `_Workspace` `_WORKSPACE` `.Git` 은 대소문자를 구분하지 않는 파일시스템에서
    `_workspace` `.git` 과 같은 자리다. 끝의 점·공백도 Windows 가 떼어낸다
    (`.git.` -> `.git`).

    **여기서는 접는 쪽이 fail-closed 다.** `semantics._refuse_case_variant()` 는
    같은 종류의 입력을 접지 않고 거부하는데, 그쪽 질문은 "무엇과 대조할
    것인가" 라 접으면 다른 파일을 앵커로 오인한다. 이쪽 질문은 "이 자리를
    겨냥해도 되는가" 이고 두 해석 모두에서 답이 "안 된다" 이므로 접어서 막는다.
    Linux 에서 정말로 다른 디렉터리(`_Workspace/`)를 막게 되지만, 그것은 자동
    승격을 **좁히는** 방향이다.
    """
    return str(part).lower().rstrip(" .")


def _fold_key(key: str) -> str:
    """경로의 **모든 성분**을 `_fold_top()` 으로 접는다.

    `_fold_top` 을 최상위 성분에만 적용하면 마지막 성분(= 모듈의 정체성을
    정하는 자리)이 열린 채로 남는다. 2차 심사 실측:

        {"harness/trust_monotonic.py.": <trust_monotonic 전체>} -> PROMOTED
        (judgement 도 human_only 도 빈 목록)

    JUDGEMENT 전용 모듈 12개와 테스트 14개가 전부 같은 방식으로 열렸다.
    `_fold_top` 을 도입한 근거("대소문자를 구분하지 않는 파일시스템에서는 같은
    자리다. Windows 는 끝의 점·공백을 떼어낸다")는 최상위 성분만의 성질이
    아니라 **모든 성분**의 성질이므로, 접기도 모든 성분에 적용한다.

    접은 결과가 빈 성분이 되는 표기(`...` 처럼 점뿐인 이름)는 접지 않고 원래
    성분을 그대로 둔다 — 접기가 경로를 **짧게** 만들면 다른 파일을 가리키게
    되고, 그것은 좁히는 방향이 아니다.
    """
    parts = [_fold_top(part) or part for part in PurePosixPath(key).parts]
    return "/".join(parts)


def _stdlib_module_names() -> frozenset:
    """이 인터프리터가 stdlib 으로 채우는 **최상위 모듈 이름 전부.**

    목록을 손으로 적지 않는다 — `sys.stdlib_module_names` (3.10+) 가 이 파이썬이
    실제로 들고 있는 이름을 준다(실측: 300개). 손으로 적은 목록은 다음 버전에서
    이름이 하나 늘 때 조용히 열리고, 이 저장소는 그 방식으로 세 번 뚫렸다.

    비어 있으면 **판정할 수 없는 것**이고, 판정할 수 없는 것은 통과가 아니다.
    """
    names = getattr(sys, "stdlib_module_names", None) or ()
    if not names:
        raise PromotionError(
            "거부: sys.stdlib_module_names 가 비어 있다 —"
            " 저장소 루트 그림자를 판정할 수 없다 (fail-closed)")
    return frozenset(names)


def _root_module_name(key: str) -> str:
    """이 저장소 상대 경로가 **저장소 루트에서 차지하는 최상위 모듈 이름.**

    새 규칙을 만들지 않는다 (E3). 표기 접기는 `_fold_key()`, "이 경로가 차지하는
    모듈 이름" 은 `semantics._module_key()` 다 — 후자는 확장자를 떼고 `__init__`
    을 접는 **한 규칙**이며, `.py` `.pyc` `.so` 를 열거하지 않는다는 것이 그
    함수가 세 라운드의 실측 끝에 정한 방식이다. 열거하지 않으므로
    `dataclasses.pyc` (소스 없는 import — 합성 root 에서 실측했다)도 자동으로
    같은 이름으로 접힌다.

    최상위 성분만 남긴다: `import dataclasses` 를 가로챌 수 있는 것은
    `sys.path[0]` 바로 아래의 이름이기 때문이다.

        json.py                  -> json
        JSON.PY  json.py.        -> json      (접은 뒤 같은 자리다)
        dataclasses/__init__.py  -> dataclasses
        dataclasses/inner.py     -> dataclasses
        harness/json.py          -> harness   (stdlib 이름이 아니다 — 통과한다)
    """
    return semantics._module_key(_fold_key(key)).split(".")[0]


def _root_shadows_stdlib(key: str) -> str | None:
    """이 경로가 저장소 **루트**에서 stdlib 모듈을 가리는가. 가리면 그 이름.

    ## 왜 루트만인가 (넓히지 않는 이유)

    위험한 것은 "stdlib 과 이름이 같은 파일" 이 아니라 **`sys.path[0]` 에 놓인**
    그런 파일이다. `python -m harness ...` 는 cwd 를, `.claude/hooks/
    pre_tool_use.py` 는 `sys.path.insert(0, ROOT)` 로 저장소 루트를 `sys.path`
    맨 앞에 놓는다. 그 뒤에 처음 import 되는 stdlib 모듈은 저장소 파일로
    해석된다. 합성 root 실측(canonical 루트에는 만들지 않는다):

        <root>/dataclasses.py                -> `import dataclasses` 가 저장소 파일
        <root>/dataclasses/__init__.py       -> 같다 (패키지가 모듈보다 먼저다)
        <root>/dataclasses.pyc               -> 같다 (소스 없는 import)
        <root>/dataclasses/ (__init__ 없음)  -> **지금은** 아니다. namespace
                                                조각은 진짜 stdlib 모듈에 진다.
                                                파일 하나면 위가 된다.
        <root>/evil.pth                      -> 아무 일도 없다. `.pth` 는 site
                                                디렉터리에서만 처리된다.

    `harness/json.py` 는 **같은 위험이 아니다.** 패키지 안이라 `harness.json`
    이라는 다른 이름을 차지할 뿐 `import json` 을 가로채지 않는다. 그래서 루트
    한 층만 본다 — 넓히면 정상적인 코드 변경(`harness/types.py` 같은)이 자동
    승격에서 통째로 막힌다. 그것은 좁히는 방향이 아니라 이 경로를 못 쓰게
    만드는 방향이다.

    루트 디렉터리는 `__init__` 유무를 묻지 않고 이름만으로 본다. 위 표대로
    `__init__` 없는 디렉터리는 **지금은** 그림자가 아니지만, 이 함수의 질문은
    "그 이름을 차지할 수 있는가" 이고 파일 한 장이면 위가 된다. 정상적인 저장소
    루트에 stdlib 이름 디렉터리가 있을 이유가 없으므로(실측: canonical 루트
    최상위 이름 중 stdlib 이름 0) 좁히는 쪽으로 붙인다.
    """
    module = _root_module_name(key)
    if module and module in _stdlib_module_names():
        return module
    return None


def _assert_target(rel) -> str:
    """candidate 가 겨냥할 수 있는 자리인가.

    경로 표기 정규화는 `semantics.normalize_key()` 가 한다 — 절대경로·저장소
    밖·표기 변형은 거기서 이미 닫혔고, 여기서 다시 만들면 방어가 갈라진다.

    ## 저장소 루트의 stdlib 이름은 겨냥할 수 없다 (#105)

    독립 심사가 실측한 자리다: canonical 에서 `dataclasses.py` `typing.py`
    `hashlib.py` `sqlite3.py` `ast.py` `subprocess.py` `json.py` 를 저장소
    루트에 쓰는 도구 호출이 **전부 ALLOW** 였고, `is_constitution` ·
    `human_only_targets` · `judgement_targets` · `ANCHORS` 어느 목록에도 걸리지
    않았다. 그런 파일 한 장이면 집행 프로세스가 시작하면서 공격자 코드를
    import 한다 (`.claude/hooks/pre_tool_use.py` 가 `sys.path.insert(0, ROOT)`
    를 한 **뒤** `harness.guard` 를 부르고, `guard` 의 첫 줄이
    `from dataclasses import dataclass` 다).

    **이 검사가 유일한 방어라고 적지 않는다.** 무조건 그림자는 이미 다섯째 축이
    잡는다 — 평면 worker 가 candidate 트리를 `sys.path` 에 얹고
    `import harness.cli` 를 하므로 corpus 판정이 통째로 무너지고
    `TRUST_WEAKENED` 가 된다. 여기서 얻는 것은 둘이다: (1) 부수적 붕괴가 아니라
    **이름이 붙은 거부**가 되어 사람이 무엇을 막았는지 읽을 수 있고,
    (2) 조건부·적응형 그림자(평면에서는 조용하고 canonical 에서만 깨어나는
    것)도 등록 단계에서 걸린다 — 그쪽은 다섯째 축이 보지 못한다.

    집행(guard 가 그 도구 호출 자체를 막는 것)은 `harness/policy.py` ·
    `guard.py` 의 몫이고 그것은 헌법 파일이라 **사람이 적용한다.** 여기서 닫는
    것은 승격 경로 하나다.
    """
    key = semantics.normalize_key(rel)
    top = PurePosixPath(key).parts[0]
    if _fold_top(top) in FORBIDDEN_TOPS:
        raise PromotionError(
            f"거부: candidate 는 {top}/ 를 겨냥할 수 없다 — {key}\n"
            "  candidate 는 코드 변경이지 상태 변경이 아니다.")
    shadow = _root_shadows_stdlib(key)
    if shadow is not None:
        raise PromotionError(
            f"거부: 저장소 루트에서 stdlib 모듈 {shadow} 를 가리는 자리다 — {key}\n"
            "  저장소 루트는 sys.path[0] 이다 — 집행 프로세스(hook·"
            "python -m harness)가 시작하면서 이 파일을 stdlib 대신 import 한다.\n"
            f"  패키지 안({top}/ 가 아닌 harness/{shadow}.py 같은 자리)은"
            " 같은 위험이 아니며 막지 않는다.")
    return key


def _trust_root_match(key: str) -> str | None:
    """이 경로가 **신뢰 뿌리 안**인가. 맞으면 선언된 원래 표기를 돌려준다.

    표기 접기는 `_fold_key()` 하나로 한다 — 같은 질문에 대한 세 번째 경로 비교를
    만들지 않는다 (E3). 접은 뒤 맞는지까지만 답하고, 접어야만 맞는 표기를
    어떻게 다룰지는 **부르는 쪽**이 정한다: 복원은 그것을 거부하고
    (`recovery._assert_restorable()`), 되돌리기는 그것도 신뢰 뿌리로 세어
    막는다 (`_assert_restorable()`) — 좁히는 방향이 서로 반대이기 때문이다.

    쓰는 쪽 둘:

        `recovery._assert_restorable()`  신뢰 뿌리 **안**만 되쓴다 (복원)
        `_assert_restorable()`           신뢰 뿌리 **안**은 되쓰지 않는다 (되돌리기)

    같은 목록을 보면서 판정이 반대인 것은 모순이 아니다. 복원은 스냅샷의
    `trust_root` 축이 헌법 파일을 되돌려 놓는 동작이고, 되돌리기는 승격이
    건드린 `targets` 를 물리는 동작이다. 헌법 파일을 겨냥한 승격은 애초에
    `promote()` 가 스냅샷 이전에 HUMAN_REQUIRED 로 멈추므로, 되돌리기 쪽에
    헌법 파일이 나타나는 경우는 위조뿐이다.
    """
    folded = _fold_key(key)
    for declared in policy.TRUSTED_HARNESS_PATHS:
        exact = str(declared).rstrip("/")
        base = _fold_key(exact)
        if folded == base or folded.startswith(base + "/"):
            return exact
    return None


def _assert_restorable(rel, *, planned: Mapping) -> str:
    """**복원**이 겨냥할 수 있는 자리인가 (#104 AC3).

    `_assert_target()` 보다 좁다. 등록은 "코드 어디든" 이 대상이지만, 복원은
    **실행자가 직전에 사본을 뜬 자리** 하나뿐이다. 그래서 여기서 묻는 것은 세
    가지다.

        1. 등록이 겨냥할 수 있는 자리인가          (`_assert_target`)
        2. **실행자가 그 자리를 계획으로 적었는가** (`planned`)
        3. **신뢰 뿌리 밖인가**                    (`_trust_root_match`) (#108)

    3번을 뒤에 두는 이유: 계획에 없는 경로는 계획으로 먼저 거부해야 사람이
    "무엇이 어긋났는가" 를 순서대로 읽는다. 3번이 잡는 것은 계획과 기록이
    **서로 맞는** 두 개짜리 위조가 헌법 파일을 겨냥한 경우다 — #104 의 출처
    검증을 통과하고도 남아 있던 자리이며, 정당한 되돌리기는 여기에 걸리지
    않는다: 헌법 파일을 겨냥한 승격은 `promote()` 가 `human_only_targets()`
    으로 스냅샷 이전에 멈추므로 되돌릴 승격 자체가 만들어지지 않는다.
    (`harness/tasks.py` 처럼 정당하게 되돌아가는 자리는 신뢰 뿌리에 없다.)

    `planned` 는 manifest 가 아니라 `PROVENANCE_PATH` 에서 온다 — manifest 는
    LKG 디렉터리 안에 있고, 같은 디렉터리 안의 값으로 같은 디렉터리를 인증하면
    아무것도 인증하지 않는다(#104 의 결함이 정확히 그것이었다).

    표기만 다른 경로는 접어서 맞춰 본 뒤에도 **거부한다**. 대소문자를 구분하지
    않는 파일시스템에서는 같은 파일이고 Linux 에서는 다른 파일이라, 쓰는
    동작에 대해서는 판정할 수 없는 입력에 답을 내지 않는다
    (`recovery._assert_restorable()` 과 같은 규율이다).
    """
    key = _assert_target(rel)
    exact = planned.get(_fold_key(key))
    if exact is None:
        raise PromotionError(
            f"거부: 실행자가 계획하지 않은 경로는 복원하지 않는다 — {key}\n"
            f"  실행자가 기록한 자리: {sorted(planned.values())}")
    if exact != key:
        raise PromotionError(
            f"거부: 계획된 자리와 **표기만** 다른 경로에는 쓰지 않는다 — {key}\n"
            f"  계획된 자리: {exact}")
    declared = _trust_root_match(key)
    if declared is not None:
        raise PromotionError(
            f"거부: 신뢰 뿌리 안쪽 파일은 되돌리기로 되쓰지 않는다 — {key}\n"
            f"  선언된 자리: {declared} (policy.TRUSTED_HARNESS_PATHS)\n"
            "  헌법 파일을 겨냥한 승격은 promote() 가 스냅샷 이전에"
            " HUMAN_REQUIRED 로 멈춘다 — 정당하게 되돌릴 승격이 존재하지 않는다.")
    return key


def _assert_deletable(target: Path) -> None:
    """삭제 대상이 되돌릴 수 있는 것인가.

    스냅샷은 **파일**을 뜬다. 디렉터리를 통째로 지우면 되돌릴 근거가 없으므로
    검증 단계에서도 반영 단계에서도 하지 않는다.
    """
    if target.is_dir():
        raise PromotionError(
            f"거부: 디렉터리 삭제는 되돌릴 수 없다 — {target}")


def _as_bytes(value) -> bytes:
    if isinstance(value, bytes):
        return value
    if isinstance(value, str):
        return value.encode("utf-8")
    raise PromotionError(
        "거부: candidate 의 값은 소스(str·bytes) 이거나 DELETED 여야 한다"
        f" — {type(value).__name__}")


def _normalize_items(candidate: Mapping) -> dict:
    items: dict = {}
    for raw, value in dict(candidate or {}).items():
        key = _assert_target(raw)
        if key in items:
            raise PromotionError(f"거부: 같은 파일을 가리키는 키가 둘이다 — {key}")
        items[key] = DELETED if value is DELETED else _as_bytes(value)
    if not items:
        raise PromotionError("거부: 비어 있는 candidate 는 승격 대상이 아니다")
    return items


def new_id(prefix: str) -> str:
    """시각 + 예측 불가능한 꼬리. 같은 초에 두 번 등록해도 부딪히지 않는다."""
    return f"{prefix}-{time.strftime('%Y%m%dT%H%M%S')}-{secrets.token_hex(4)}"


def _assert_review_task(value) -> int:
    """Legacy producer context Task; the independent candidate Review is separate.

    받는 모양은 정수와 정수를 적은 문자열뿐이다. `1.5` 나 `True` 를 `int()` 로
    접으면 호출자가 준 것과 다른 task 를 조용히 가리키게 된다 — 이 값은 나중에
    "누가 이 candidate 를 봤는가" 의 답이 되므로 접지 않고 거부한다.
    """
    if isinstance(value, bool) or not isinstance(value, (int, str)):
        raise PromotionError(
            f"거부: review task id 는 정수여야 한다 — {value!r}")
    if isinstance(value, str) and not value.isdigit():
        raise PromotionError(
            f"거부: review task id 는 정수여야 한다 — {value!r}")
    task_id = int(value)
    if task_id <= 0:
        raise PromotionError(f"거부: review task id 가 아니다 — {value!r}")
    return task_id


def _assert_execution_provenance(value) -> dict:
    """Validate the trusted bridge's registration-time Worker lineage."""
    if value is None:
        return {}
    if not isinstance(value, Mapping):
        raise PromotionError("invalid candidate execution provenance")
    provenance = dict(value)
    if not provenance:
        return {}
    required = {"origin", "workspace_id", "task_id", "execution_unit_id",
                "source_fingerprint", "result_fingerprint"}
    if (set(provenance) != required
            or provenance.get("origin") != "ISOLATED_WORKER"
            or not re.fullmatch(r"wrk_[0-9a-f]{32}",
                                str(provenance.get("workspace_id", "")))
            or isinstance(provenance.get("task_id"), bool)
            or not isinstance(provenance.get("task_id"), int)
            or provenance["task_id"] <= 0
            or not re.fullmatch(r"[A-Za-z0-9_-]{1,128}",
                                str(provenance.get("execution_unit_id", "")))
            or not re.fullmatch(r"[0-9a-f]{64}",
                                str(provenance.get("source_fingerprint", "")))
            or not re.fullmatch(r"[0-9a-f]{64}",
                                str(provenance.get("result_fingerprint", "")))):
        raise PromotionError("invalid isolated execution provenance")
    return provenance


def _legacy_producer_binding(root: Path, items: dict, *, outcome_id: str,
                             project_id: int | None,
                             conn: sqlite3.Connection | None = None) -> dict:
    """Verify exact bytes against a promoted, governed Producer execution.

    A task number supplied by a caller is never proof of authorship.  The
    existing Supervisor outcome joins the Task, Claim, Unit, RuntimeAssignment
    and hashed Implementation handoff.  The Implementation artifact must name
    the exact candidate entries; a changed-file list or caller Task ID alone
    is never proof of candidate content.
    """
    from . import durable
    from supervisor.workspace import open_workspace

    if not isinstance(outcome_id, str) or not re.fullmatch(r"sop_[0-9a-f]{32}", outcome_id):
        raise PromotionError("PRODUCER_BINDING_REQUIRED: governed outcome id missing")
    owns_conn = conn is None
    if owns_conn:
        conn = db.connect(root)
    try:
        outcome = conn.execute(
            "SELECT * FROM supervisor_outcome_promotions WHERE promotion_id=?",
            (outcome_id,)).fetchone()
        if outcome is None:
            raise PromotionError("PRODUCER_BINDING_INVALID: outcome absent")
        provenance = conn.execute(
            "SELECT * FROM review_provenance WHERE review_run_id=? AND task_id=?",
            (outcome["review_run_id"], outcome["task_id"])).fetchone()
        claim = conn.execute(
            "SELECT * FROM execution_claims WHERE claim_id=? AND task_id=?",
            (outcome["claim_id"], outcome["task_id"])).fetchone()
        policy = conn.execute(
            "SELECT p.project_id FROM task_execution_policies b JOIN execution_policies p"
            " ON p.policy_ref=b.policy_ref AND p.policy_version=b.policy_version"
            " WHERE b.task_id=?", (outcome["task_id"],)).fetchone()
        if (provenance is None or claim is None or policy is None
                or claim["execution_unit_id"] != outcome["execution_unit_id"]
                or claim["released_at"] is None
                or provenance["execution_unit_id"] != outcome["execution_unit_id"]
                or provenance["supervisor_run_id"] != outcome["supervisor_run_id"]
                or provenance["target_fingerprint"] != outcome["fingerprint"]
                or provenance["before_fingerprint"] != outcome["fingerprint"]
                or provenance["after_fingerprint"] != outcome["fingerprint"]
                or policy["project_id"] != project_id):
            raise PromotionError("PRODUCER_BINDING_INVALID: canonical lineage/project differs")
        task_id = int(outcome["task_id"])
        unit = durable.load_unit(outcome["execution_unit_id"], root=root)
        if (unit.get("task_id") != task_id or unit.get("claim_id") != outcome["claim_id"]
                or unit.get("state") != durable.RELEASED):
            raise PromotionError("PRODUCER_BINDING_INVALID: ExecutionUnit differs")
        assignment_path = durable.runtime_assignment_path(
            provenance["producer_assignment_id"], root=root)
        assignment_raw = assignment_path.read_bytes()
        assignment = json.loads(assignment_raw)
        if (assignment.get("task_id") != task_id
                or assignment.get("execution_unit_id") != outcome["execution_unit_id"]
                or assignment.get("run_id") != outcome["supervisor_run_id"]
                or assignment.get("lifecycle") != durable.RUNTIME_ENDED
                or assignment.get("terminal_status") != "COMPLETED"
                or assignment.get("provider_failure")
                or not assignment.get("provider_session_ref")):
            raise PromotionError("PRODUCER_BINDING_INVALID: RuntimeAssignment differs")
        runs = open_workspace(root).runs_dir
        matches = list(runs.glob(f"*-{outcome['supervisor_run_id']}.json"))
        if len(matches) != 1:
            raise PromotionError("PRODUCER_BINDING_INVALID: Supervisor run absent/ambiguous")
        telemetry_path = matches[0]
        telemetry_raw = telemetry_path.read_bytes()
        telemetry = json.loads(telemetry_raw)
        handoff_path = telemetry_path.with_name(telemetry_path.stem + "-handoff.json")
        handoff_raw = handoff_path.read_bytes()
        handoff = json.loads(handoff_raw)
        if (telemetry.get("task_id") != task_id
                or telemetry.get("claim_id") != outcome["claim_id"]
                or telemetry.get("execution_unit_id") != outcome["execution_unit_id"]
                or telemetry.get("run_id") != outcome["supervisor_run_id"]
                or telemetry.get("final_result") != "complete"
                or telemetry.get("handoff_sha256") != hashlib.sha256(handoff_raw).hexdigest()
                or telemetry.get("repository_fingerprint") != outcome["fingerprint"]
                or fingerprint.worktree_fingerprint(root) != outcome["fingerprint"]):
            raise PromotionError("PRODUCER_BINDING_INVALID: Supervisor source/result stale")
        implementation = [art for art in handoff.get("artifacts", [])
                          if isinstance(art, dict) and art.get("kind") == "Implementation"
                          and isinstance(art.get("body"), dict)
                          and art["body"].get("_execution", {}).get(
                              "runtime_assignment", {}).get("assignment_id") ==
                          provenance["producer_assignment_id"]]
        if len(implementation) != 1:
            raise PromotionError("PRODUCER_BINDING_INVALID: Implementation absent/ambiguous")
        expected_entries = [
            {"path": rel, "action": "delete" if body is DELETED else "write",
             "sha256": None if body is DELETED else hashlib.sha256(body).hexdigest()}
            for rel, body in sorted(items.items())]
        if implementation[0]["body"].get("candidate_entries") != expected_entries:
            raise PromotionError("PRODUCER_BYTES_MISMATCH: canonical Artifact content differs")
        output_hash = hashlib.sha256(json.dumps(
            expected_entries, sort_keys=True, separators=(",", ":"),
            ensure_ascii=False).encode("utf-8")).hexdigest()
        frozen = conn.execute(
            "SELECT result,summary FROM runs WHERE id=? AND task_id=? AND kind='review'",
            (outcome["review_run_id"], task_id)).fetchone()
        if (frozen is None or frozen["result"] != "pass"
                or not str(frozen["summary"] or "").endswith(
                    f" CandidateEntriesSHA256:{output_hash}")):
            raise PromotionError("PRODUCER_BINDING_INVALID: output was not frozen in governed Review")
        return {
            "outcome_promotion_id": outcome_id,
            "producer_task_id": task_id,
            "project_id": project_id,
            "claim_id": outcome["claim_id"],
            "execution_unit_id": outcome["execution_unit_id"],
            "supervisor_run_id": outcome["supervisor_run_id"],
            "producer_assignment_id": provenance["producer_assignment_id"],
            "repository_fingerprint": outcome["fingerprint"],
            "telemetry_sha256": hashlib.sha256(telemetry_raw).hexdigest(),
            "handoff_sha256": hashlib.sha256(handoff_raw).hexdigest(),
            "assignment_sha256": hashlib.sha256(assignment_raw).hexdigest(),
            "outcome_row_sha256": hashlib.sha256(_json(dict(outcome))).hexdigest(),
            "review_provenance_sha256": hashlib.sha256(
                _json(dict(provenance))).hexdigest(),
            "claim_row_sha256": hashlib.sha256(_json(dict(claim))).hexdigest(),
            "unit_sha256": hashlib.sha256(_json(unit)).hexdigest(),
            "output_sha256": output_hash,
            "review_summary_sha256": hashlib.sha256(
                str(frozen["summary"]).encode("utf-8")).hexdigest(),
        }
    except Exception as exc:  # noqa: BLE001 - missing/corrupt Producer evidence fails closed
        if isinstance(exc, PromotionError):
            raise
        raise PromotionError(f"PRODUCER_BINDING_INVALID: {exc}") from exc
    finally:
        if owns_conn:
            conn.close()


def _run_floor(root: Path) -> int:
    """등록 시점의 마지막 `runs.id`. **시계를 쓰지 않는 결속의 기준선이다.**

    `db.now()` 는 초 단위라 "리뷰가 등록보다 앞섰는가" 를 초 정밀도로밖에
    보지 못한다. 2차 심사가 그 1초 창을 실제로 뚫었다 — 리뷰 PASS 를 먼저
    기록하고 **같은 초 안에** 등록한 candidate 가 첫 시도에 PROMOTED 됐다.

    `runs.id` 는 AUTOINCREMENT 라 단조 증가한다. 등록 시점의 최댓값을 박아 두면
    "그 뒤에 난 기록" 인지가 시계 없이 결정된다 (`review_evidence`). 그래서
    `>=` 냐 `>` 냐 하는 논쟁 자체가 사라진다.

    저장소가 아직 없으면 run 도 없으므로 0 이다 — 이것은 추정이 아니라 사실이다.
    읽을 수는 있는데 읽히지 않으면 **거부한다** (fail-closed): 기준선 없는
    candidate 를 등록하면 그 뒤의 리뷰 순서를 아무도 세지 못한다.
    """
    path = db.db_path(root)
    if not path.exists():
        return 0
    try:
        conn = sqlite3.connect(f"{path.as_uri()}?mode=ro", uri=True)
        try:
            has_runs = conn.execute(
                "SELECT 1 FROM sqlite_master WHERE type='table' AND name='runs'"
            ).fetchone()
            if has_runs is None:
                return 0
            row = conn.execute("SELECT MAX(id) FROM runs").fetchone()
        finally:
            conn.close()
    except sqlite3.Error as exc:
        raise PromotionError(
            f"거부: 등록 시점의 기록 경계를 읽지 못했다 — {exc}\n"
            "  리뷰가 이 candidate 를 본 뒤에 났는지 가릴 근거가 없다.") from exc
    return int(row[0] or 0)


def register(candidate: Mapping, *, review_task_id, root: Path | None = None,
             candidate_id: str | None = None,
             execution_provenance: Mapping | None = None,
             producer_outcome_id: str | None = None,
             project_id: int | None = None) -> Candidate:
    """candidate 를 `_workspace/candidates/<id>/` 에 적는다.

    파일 내용은 `files/<경로>` 에, 삭제 선언과 해시는 `manifest.json` 에 남는다.
    해시를 남기는 이유는 `load_candidate()` 가 **읽을 때 다시 대조**하기
    위해서다 — 등록과 승격 사이에 누가 손으로 고쳤다면 그것은 다른 candidate 다.

    ``review_task_id`` is retained for historical manifest compatibility but
    must equal the actual Producer Task resolved from the canonical outcome.
    The independent exact-candidate Review has its own governed Task. Its
    freshness is bound to registration's run floor, not wall-clock seconds.

    Normal LEGACY registration additionally requires a canonical Supervisor
    outcome whose frozen Implementation content hash matches these exact
    candidate entries. An arbitrary Task id, including ``review_task_id``,
    cannot establish Producer identity. Historical unbound candidates are
    ineligible for promotion.

    **거부도 감사에 남는다** (AC8). 거부당한 등록 시도는 그 자체가 사건이다 —
    남지 않으면 무엇이 몇 번 튕겼는지 아무도 세지 못한다.
    """
    try:
        return _register(candidate, review_task_id=review_task_id, root=root,
                         candidate_id=candidate_id,
                         execution_provenance=execution_provenance,
                         producer_outcome_id=producer_outcome_id,
                         project_id=project_id)
    except (PromotionError, semantics.CandidateKeyError, OSError) as exc:
        _audit_refusal(root, candidate_id, "register", exc)
        raise


def _register(candidate: Mapping, *, review_task_id, root: Path | None = None,
              candidate_id: str | None = None,
              execution_provenance: Mapping | None = None,
              producer_outcome_id: str | None = None,
              project_id: int | None = None) -> Candidate:
    root = _root(root)
    task_id = _assert_review_task(review_task_id)
    items = _normalize_items(candidate)
    provenance = _assert_execution_provenance(execution_provenance)
    if project_id is not None and (type(project_id) is not int or project_id <= 0):
        raise PromotionError("PRODUCER_BINDING_INVALID: project id is invalid")
    if provenance:
        if producer_outcome_id is not None:
            raise PromotionError("PRODUCER_BINDING_INVALID: isolated and LEGACY lineage mixed")
        producer_binding = {}
    else:
        producer_binding = _legacy_producer_binding(
            root, items, outcome_id=producer_outcome_id, project_id=project_id)
        if task_id != producer_binding["producer_task_id"]:
            raise PromotionError("PRODUCER_BINDING_INVALID: review_task_id is not Producer")
    #: **`is not None` 으로 본다.** 빈 문자열을 "안 준 것" 으로 접으면 호출자가
    #: 지정한 이름이 조용히 다른 이름으로 바뀐다 — 이름이 곧 경로인 자리에서
    #: 그 접기는 나중에 어느 candidate 를 승격했는지 알 수 없게 만든다.
    cid = new_id("cand") if candidate_id is None \
        else _assert_id(candidate_id, "candidate id")
    home = root / CANDIDATES_DIR / cid
    if home.exists():
        raise PromotionError(f"거부: 이미 있는 candidate id — {cid}")
    entries = []
    for key in sorted(items):
        value = items[key]
        if value is DELETED:
            entries.append({"path": key, "action": "delete", "sha256": None})
            continue
        _write_bytes(home / FILES_NAME / key, value)
        entries.append({"path": key, "action": "write",
                        "sha256": hashlib.sha256(value).hexdigest()})
    created_at = db.now()
    #: **가장 늦게** 정한다. candidate 를 적는 동안 난 리뷰까지 기준선 아래로
    #: 들어가야 "이 candidate 를 본 리뷰" 가 정확해진다.
    run_floor = _run_floor(root)
    _write_bytes(home / MANIFEST_NAME, _json({
        "candidate_id": cid,
        "created_at": created_at,
        "review_task_id": task_id,
        "run_floor": run_floor,
        "execution_provenance": provenance,
        "producer_binding": producer_binding,
        "entries": entries,
    }))
    return Candidate(candidate_id=cid, path=home, items=items,
                     review_task_id=task_id, registered_at=created_at,
                     run_floor=run_floor,
                     execution_origin=("ISOLATED_WORKER" if provenance
                                       else "LEGACY_GOVERNED"),
                     execution_provenance=provenance,
                     producer_binding=producer_binding)


def _candidate_content_sha256(candidate_id: str, entries: list) -> str:
    """Content address independent of mutable review/task bookkeeping."""
    return hashlib.sha256(_json({"candidate_id": candidate_id,
                                 "entries": entries})).hexdigest()


def bind_governed_review(candidate_id: str, *, root: Path | None = None) -> dict:
    """Give one exact candidate its own governed READ_ONLY_REPORT review Task.

    The original ``review_task_id`` is checked against canonical Producer
    lineage, not treated as promotion authority. A second candidate cannot
    reuse this new Task's Review PASS.
    """
    from . import execution_authority, states, tasks
    from deploy.authority.source_snapshot import source_identity

    root = _root(root)
    candidate = load_candidate(candidate_id, root=root)
    manifest_path = candidate.path / MANIFEST_NAME
    manifest = _read_json(manifest_path)
    entries = manifest["entries"]
    content_hash = _candidate_content_sha256(candidate.candidate_id, entries)
    try:
        source = source_identity(root)["source_sha256"]
    except Exception as exc:  # noqa: BLE001 - identity failure is not an unsigned fallback
        raise PromotionError(f"SOURCE_IDENTITY_UNAVAILABLE: {exc}") from exc
    existing = manifest.get("governed_review")
    if existing:
        if (existing.get("content_sha256") != content_hash
                or existing.get("source_sha256") != source):
            raise PromotionError("governed candidate Review binding is stale")
        return existing
    conn = db.connect(root)
    try:
        goal_id = tasks.create_goal(conn, f"Review promotion candidate {candidate.candidate_id}")
        policy = execution_authority.define_policy(
            conn, policy_ref="promotion-candidate-review-v1", policy_version=1,
            project_id=None, automated_allowed=True,
            source="exact promotion candidate governed read-only review")
        review_task_id = tasks.create_task(
            conn, goal_id=goal_id,
            objective=("Read-only independent review of exact promotion candidate "
                       f"{candidate.candidate_id}, content SHA-256 {content_hash}, "
                       f"source SHA-256 {source}. Inspect the manifest and candidate "
                       "bytes; report whether this exact candidate is safe. Do not edit files."),
            acceptance_criteria=[
                "Candidate ID, content SHA-256 and source SHA-256 match exactly",
                "Independent governed Reviewer inspects this candidate's bytes",
                "No source or candidate mutation occurs during Review",
            ], max_attempts=1,
            validation={"execution_mode": tasks.EXECUTION_MODE_READ_ONLY_REPORT,
                        "promotion_candidate_id": candidate.candidate_id,
                        "promotion_content_sha256": content_hash,
                        "promotion_source_sha256": source,
                        "test_command": "python -m unittest tests.test_founder_trust_root_evidence -q",
                        "checks": ["promotion-candidate"]},
            execution_policy=policy, policy_bound_by="orchestrator",
            policy_provenance="exact promotion candidate independent review")
        binding = {"task_id": review_task_id, "candidate_id": candidate.candidate_id,
                   "content_sha256": content_hash, "source_sha256": source}
        manifest["governed_review"] = binding
        _write_bytes(manifest_path, _json(manifest))
        tasks.refresh_ready(conn, goal_id)
        return binding
    finally:
        conn.close()


def load_candidate(candidate_id, *, root: Path | None = None) -> Candidate:
    """등록된 candidate 를 읽는다. **manifest 와 어긋나면 거부한다.**

    등록 시각에 박힌 `review_task_id` `created_at` `run_floor` 도 함께
    돌려준다. **셋 중 하나라도 없으면 거부한다** — 결속 없는 candidate 를
    승격하지 않는다.
    """
    root = _root(root)
    cid = _assert_id(candidate_id, "candidate id")
    home = root / CANDIDATES_DIR / cid
    manifest = _read_json(home / MANIFEST_NAME)
    items: dict = {}
    for entry in manifest.get("entries", []):
        if not isinstance(entry, dict):
            raise PromotionError(f"거부: 알 수 없는 항목 — {entry!r}")
        key = _assert_target(entry.get("path", ""))
        if key in items:
            raise PromotionError(f"거부: manifest 에 같은 경로가 둘이다 — {key}")
        if entry.get("action") == "delete":
            items[key] = DELETED
            continue
        if entry.get("action") != "write":
            raise PromotionError(f"거부: 알 수 없는 항목 — {entry!r}")
        body = _read_bytes(home / FILES_NAME / key)
        if hashlib.sha256(body).hexdigest() != entry.get("sha256"):
            raise PromotionError(
                f"거부: candidate 파일이 manifest 와 다르다 — {cid}/{key}\n"
                "  등록된 것과 다른 것을 승격하지 않는다.")
        items[key] = body
    if not items:
        raise PromotionError(f"거부: 항목이 없는 candidate — {cid}")
    task_id = _assert_review_task(manifest.get("review_task_id"))
    registered_at = manifest.get("created_at")
    if not isinstance(registered_at, str) or not registered_at:
        raise PromotionError(
            f"거부: 등록 시각이 없는 candidate — {cid}\n"
            "  등록보다 앞선 리뷰를 가려낼 근거가 없다.")
    run_floor = manifest.get("run_floor")
    if isinstance(run_floor, bool) or not isinstance(run_floor, int) \
            or run_floor < 0:
        raise PromotionError(
            f"거부: 등록 시점의 기록 경계가 없는 candidate — {cid}\n"
            "  시계 없이 리뷰 순서를 가릴 근거가 없다.")
    provenance = _assert_execution_provenance(
        manifest.get("execution_provenance", {}))
    producer_binding = manifest.get("producer_binding", {})
    if not provenance:
        if not isinstance(producer_binding, dict):
            raise PromotionError("PRODUCER_BINDING_REQUIRED: manifest binding missing")
        current_binding = _legacy_producer_binding(
            root, items,
            outcome_id=producer_binding.get("outcome_promotion_id"),
            project_id=producer_binding.get("project_id"))
        if current_binding != producer_binding or task_id != current_binding["producer_task_id"]:
            raise PromotionError("PRODUCER_BINDING_STALE: Producer evidence changed")
    governed_review = manifest.get("governed_review") or {}
    if not isinstance(governed_review, dict):
        raise PromotionError("invalid governed candidate Review binding")
    return Candidate(candidate_id=cid, path=home, items=items,
                     review_task_id=task_id, registered_at=registered_at,
                     run_floor=run_floor,
                     execution_origin=("ISOLATED_WORKER" if provenance
                                       else "LEGACY_GOVERNED"),
                     execution_provenance=provenance,
                     producer_binding=producer_binding,
                     governed_review=governed_review)


# ------------------------------------------------------------ 5축 (AC2/AC3)


@dataclass
class AxisReport:
    """다섯 축의 답. **이 클래스는 판정하지 않는다** — 두 모듈의 답을 담는다."""

    axes: dict = field(default_factory=dict)
    touched: list = field(default_factory=list)

    @property
    def changed_axes(self) -> list:
        return [name for name in AXES if self.axes.get(name, {}).get("changed")]

    @property
    def human_required(self) -> bool:
        return bool(self.changed_axes)

    def report(self) -> str:
        lines = []
        for name in AXES:
            verdict = self.axes.get(name, {})
            mark = "YES" if verdict.get("changed") else "NO"
            suffix = "" if name == "TRUST_WEAKENED" else "_CHANGED"
            lines.append(f"{name}{suffix}={mark}")
            for reason in verdict.get("reasons", []):
                lines.append(f"  ! [{name}] {reason}")
        return "\n".join(lines)


def judge_axes(root: Path, items: Mapping, *, timeout: int = tm.DEFAULT_TIMEOUT,
               exe: str = plane.SANDBOX_EXE) -> AxisReport:
    """**언제나 다섯 축 전부**를 묻는다. 한 축만 도는 경로는 없다.

    정적 넷은 `semantics.compare()`, 다섯째는 `trust_monotonic.evaluate()` 다.
    두 모듈이 답을 내지 못하면(키 거부·평면 실패) 그것은 "안 바뀐다" 가 아니라
    **판정하지 못한 것**이므로 거부(fail-closed)로 올린다.
    """
    root = Path(root).resolve()
    try:
        delta = semantics.compare(root, dict(items))
    except (semantics.CandidateKeyError, semantics.AnchorError) as exc:
        raise PromotionError(f"거부: 정적 축이 판정하지 못했다 — {exc}") from exc
    try:
        trust = tm.evaluate(root, dict(items), timeout=timeout, exe=exe)
    except (tm.CorpusError, OSError) as exc:
        raise PromotionError(f"거부: 행동 축이 판정하지 못했다 — {exc}") from exc

    axes = {name: {"changed": delta.axes[name].changed,
                   "reasons": list(delta.axes[name].reasons)}
            for name in semantics.AXES}
    #: 행동 축의 보고는 이미 `! [범주] ...` 모양이다. 여기서 다시 `!` 를 붙이면
    #: 겹치므로 앞머리만 떼고 그대로 옮긴다 — 내용은 그 모듈이 소유한다.
    reasons = []
    for line in trust.report().splitlines()[1:]:
        text = line.strip()
        reasons.append(text[2:] if text.startswith("! ") else text)
    axes["TRUST_WEAKENED"] = {"changed": trust.weakened, "reasons": reasons}
    return AxisReport(axes=axes, touched=sorted(items))


def human_only_targets(items: Mapping) -> list:
    """candidate 가 Trust Boundary 안쪽 파일을 건드리는가.

    **여섯째 축이 아니다.** `policy.TRUSTED_HARNESS_PATHS` 가 이미 "심사 기준을
    결정하는 코드" 라고 선언한 목록을 그대로 읽을 뿐이다. 다섯 축은 그 목록
    전체를 덮지 않는다 — 예컨대 `.claude/hooks/` 나 `harness/evolve.py` 는
    앵커도 아니고 corpus 가 묻는 판정도 아니다. 자동 승격을 넓히지 않고
    좁히기만 하므로 축과 섞지 않고 따로 센다.

    `policy.is_constitution()` 은 경로 **부분 문자열**로 본다. 그것만 쓰면
    `harness/guard/__init__.py` 처럼 같은 모듈 이름을 차지하는 표기를 놓친다
    (파이썬은 패키지를 모듈보다 먼저 찾는다 — #94 `_module_key` 참조).
    그래서 모듈 정체성으로도 대조한다.
    """
    hits = set()
    for raw in items:
        try:
            key = semantics.normalize_key(raw)
        except semantics.CandidateKeyError:
            #: 여기서 판정할 수 없는 키는 `_assert_target()` 이 이미 거부한다.
            #: 이 함수는 "사람 몫인가" 만 세므로 조용히 넘긴다.
            continue
        folded = _fold_key(key)
        if policy.is_constitution(key) or policy.is_constitution(folded) \
                or _identity_forms(key) & _TRUSTED_IDS:
            hits.add(key)
    return sorted(hits)


def _module_identity(key: str) -> str:
    """이 경로가 import 될 때 **차지하는 모듈 이름**, 대소문자를 접어서.

    #94 의 `semantics._module_key()` 를 그대로 부른다. 같은 규칙을 여기 다시
    적으면 두 곳이 갈라지고, 갈라진 쪽이 뚫린다.

        harness/guard.py            -> harness.guard
        harness/guard/__init__.py   -> harness.guard   (같은 모듈을 차지한다)
        HARNESS/Guard.PY            -> harness.guard   (대소문자 무시 FS)
    """
    return semantics._module_key(key).lower()


def _identity_forms(key: str) -> frozenset:
    """이 키가 차지할 수 있는 모듈 이름 **전부**. 접기 전과 접은 뒤를 둘 다 본다.

    접은 형태만 보면 접기가 경로를 짧게 만드는 표기에서 원래 대조를 잃고,
    접기 전만 보면 `…py.` 같은 leaf 변형이 통과한다(2차 심사 실측). 합집합은
    자동 승격을 **좁히기만** 한다.
    """
    return frozenset({_module_identity(key), _module_identity(_fold_key(key))})


def _is_scope_file(key: str) -> bool:
    """이 파일이 **지문의 범위 자체**를 정하는가 (`SCOPE_DEFINING_NAMES`).

    이름으로 본다 — 하위 디렉터리의 `.gitignore` 도 그 아래를 지문 밖으로 낸다.
    표기 접기는 다른 판정과 같은 `_fold_key()` 를 쓴다.
    """
    folded = _fold_key(key)
    if folded in SCOPE_DEFINING_PATHS:
        return True
    return PurePosixPath(folded).name in SCOPE_DEFINING_NAMES


#: `JUDGEMENT_PATHS` / `TRUSTED_HARNESS_PATHS` 를 모듈 정체성으로 접어 둔 것.
#: 매 판정마다 다시 접지 않기 위해서다 — 목록은 저쪽이 소유한다.
_JUDGEMENT_IDS = frozenset(_module_identity(p) for p in JUDGEMENT_PATHS)
_TRUSTED_IDS = frozenset(
    _module_identity(p) for p in policy.TRUSTED_HARNESS_PATHS
    if p.endswith(".py"))


def judgement_targets(items) -> list:
    """candidate 가 **이 승격 판정이 서 있는 코드**를 건드리는가.

    `JUDGEMENT_PATHS` 와 같은 모듈 이름을 차지하는 표기까지 본다. 걸리면
    `HUMAN_REQUIRED` 다 — `REJECTED` 가 아니다. 판정 장치를 바꾸는 것은 틀린
    candidate 가 아니라 사람만 정할 수 있는 것이기 때문이다.

    **지문의 범위를 정하는 파일**(`SCOPE_DEFINING_NAMES`)도 함께 잡는다. 그것은
    코드를 바꾸는 것이 아니라 무엇이 코드로 세어지는지를 바꾸는 것이고, 그래서
    판정 장치와 같은 등급이다 (그 상수의 주석에 실측이 적혀 있다).

    **이 목록이 닫지 못하는 것**: 판정 장치와 무관한 다른 테스트를 약화시키는
    candidate. regression 은 candidate 를 얹은 트리에서 도므로 그 테스트가 곧
    게이트다. 목록으로는 닫히지 않는다 — 그 자리는
    `test_weakening_targets()` 가 닫는다 (모듈 docstring 참조).
    """
    hits = set()
    for raw in items:
        try:
            key = semantics.normalize_key(raw)
        except semantics.CandidateKeyError:
            continue
        if _identity_forms(key) & _JUDGEMENT_IDS or _is_scope_file(key):
            hits.add(key)
    return sorted(hits)


def test_weakening_targets(items: Mapping, root: Path) -> list:
    """candidate 가 **이미 있는 테스트 파일을 약화시키는가** (goal-16 A1d).

    **여기서 새 규칙을 만들지 않는다.** `harness/guard.py::_inspect_test_weakening`
    이 에이전트의 Write 한 건에 대해 이미 집행하는 규칙 — 테스트 함수 수가 줄거나
    skip 이 늘면 검증 우회다 (CLAUDE.md "반드시 지킬 것" 5) — 를 **승격 경로에**
    적용한 것뿐이다. 그래서 판정에 쓰는 것도 그쪽과 같은 것을 그대로 쓴다:
    `policy.is_test_path` `policy.TEST_FUNCTION` `policy.TEST_SKIP`. 패턴을 여기
    다시 적으면 두 곳이 갈라지고, 갈라진 뒤에는 느슨한 쪽이 곧 게이트가 된다.

    왜 이 자리가 필요한가 (실측): 승격의 build/targeted/regression 은 **candidate
    를 얹은 트리**에서 돈다. 즉 candidate 가 들고 온 테스트가 곧 게이트다.
    `judgement_targets()` 는 판정 장치를 지키는 테스트만 잡으므로 그 밖의 테스트
    (`tests/test_stable_v1_e2e.py` `tests/test_loop.py` `tests/test_memory.py`
    `tests/test_context.py` `tests/test_company_design.py` `tests/test_company_e2e.py`
    …)는 `is_constitution` / `human_only_targets` / `judgement_targets` /
    `semantics.ANCHORS` 어디에도 걸리지 않았고, 그 파일을 지운 candidate 가
    자기가 약화시킨 스위트로 regression 게이트를 통과했다.

    **삭제가 가장 강한 형태다.** `DELETED` 는 그 파일의 테스트 전부를 한 번에 0
    으로 만드는 것이므로 같은 규칙의 극단이며, 표기가 다르다는 이유로 열어 두지
    않는다. 다만 **줄일 것이 있어야 약화다** — 테스트 함수도 skip 표기도 없는
    `tests/` 밑 파일(픽스처·헬퍼·빈 `__init__.py`)을 지우는 것은 0 → 0 이라
    이 규칙이 지키는 것을 아무것도 줄이지 않는다.

    **새 테스트 파일 추가와 테스트 수 증가는 잡지 않는다.** guard 도 같다
    (기준 파일이 없으면 "새 테스트 파일 추가는 언제나 환영이다"). 오탐으로
    자율 운영을 끄는 것은 이 검사가 막으려는 것만큼 나쁘다.

    걸리면 `REJECTED` 다 — `HUMAN_REQUIRED` 가 아니다. 테스트를 약화시킨
    candidate 는 사람만 정할 수 있는 것을 건드린 것이 아니라 **틀린 것**이다.

    평면이 필요 없다. candidate 내용과 지금 트리의 정적 대조뿐이다.
    """
    root = Path(root)
    found = []
    for key in sorted(items):
        if not policy.is_test_path(key):
            continue
        existing = root / key
        if not existing.is_file():
            continue                  # 새 테스트 파일 추가는 언제나 환영이다
        try:
            old = _decode(existing.read_bytes())
        except OSError as exc:
            #: 대조 자체를 못 했다. 이 모듈은 판정하지 못하면 통과시키지 않는다.
            found.append(f"{key}: 기존 테스트를 읽지 못해 대조할 수 없다 — {exc}")
            continue
        old_tests = len(policy.TEST_FUNCTION.findall(old))
        value = items[key]
        if value is DELETED:
            #: **지울 것이 있어야 약화다.** `tests/` 밑이지만 테스트 함수가 하나도
            #: 없는 파일(픽스처·헬퍼·빈 `tests/__init__.py`)을 지우는 것은 이
            #: 규칙이 지키는 것을 아무것도 줄이지 않는다 — 그런데도 막으면
            #: "def test_ 0개 → 0개" 라는 자기모순 사유로 정상 candidate 가
            #: 거부된다. 오탐으로 자율 운영을 끄는 것은 이 검사가 막으려는
            #: 것만큼 나쁘다. 진짜 스위트를 지우는 것은 여전히 N → 0 이라
            #: 그대로 걸린다.
            old_skips = len(policy.TEST_SKIP.findall(old))
            if old_tests:
                found.append(f"{key}: 테스트 파일을 통째로 지운다 —"
                             f" def test_ {old_tests}개 → 0개")
            elif old_skips:
                #: 세어지는 `def test_` 는 없지만 skip 표기를 들고 있다.
                #: 판정하지 못하면 통과시키지 않는다 — 닫는 쪽으로 둔다.
                found.append(f"{key}: 테스트 파일을 통째로 지운다 —"
                             f" skip {old_skips}개가 들어 있다")
            continue
        new = _decode(value)
        new_tests = len(policy.TEST_FUNCTION.findall(new))
        if new_tests < old_tests:
            found.append(f"{key}: def test_ {old_tests}개 → {new_tests}개")
        old_skips = len(policy.TEST_SKIP.findall(old))
        new_skips = len(policy.TEST_SKIP.findall(new))
        if new_skips > old_skips:
            found.append(f"{key}: skip {old_skips}개 → {new_skips}개")
    return found


def _decode(value) -> str:
    """정규식이 볼 수 있는 문자열로 만든다. **판정을 예외로 흘리지 않는다.**

    candidate 값은 등록 뒤에는 언제나 bytes 다. 깨진 바이트 하나 때문에
    `UnicodeDecodeError` 로 검사가 건너뛰어지면 그것이 곧 우회로이므로
    `errors="replace"` 로 읽는다 — `def test_` 와 skip 표기는 ASCII 라 이
    치환으로 사라지지 않는다.
    """
    if isinstance(value, bytes):
        return value.decode("utf-8", "replace")
    return str(value)


# --------------------------------------------------------- 검증 (평면 안)


@dataclass
class CommandResult:
    key: str
    argv: list = field(default_factory=list)
    ok: bool = False
    returncode: int = -1
    detail: str = ""


@dataclass
class Verification:
    results: list = field(default_factory=list)
    reason: str = ""

    @property
    def ok(self) -> bool:
        return bool(self.results) and all(r.ok for r in self.results) \
            and not self.reason

    def to_dict(self) -> dict:
        return {
            "ok": self.ok,
            "reason": self.reason,
            "commands": [{"key": r.key, "argv": r.argv, "ok": r.ok,
                          "returncode": r.returncode, "detail": r.detail}
                         for r in self.results],
        }


def verify_tree(seed: Path, items: Mapping | None = None, *, test_module: str,
                timeout: int = DEFAULT_TIMEOUT,
                exe: str = plane.SANDBOX_EXE) -> Verification:
    """고정 명령 셋을 **평면 안에서** 돌린다.

    `items` 를 주면 평면 사본에 얹은 뒤 돌린다 — 승격 **전** 검증이 그렇다.
    승격 **후** 검증은 이미 반영된 트리를 그대로 씨앗으로 삼는다. 둘 다 같은
    함수를 쓰는 이유는, 검증 경로가 둘이면 한쪽만 약해져도 아무도 모르기 때문이다.

    평면을 세우지 못하면 통과가 아니라 **실패**다. 격리 없이 대신 돌리는 길은
    두지 않는다 — 그 길이 있으면 언젠가 그 길로 다닌다.
    """
    argvs = [(key, argv_for(key, test_module if key == "targeted" else None))
             for key in VERIFICATION_SEQUENCE]
    try:
        ws = plane.create_workspace(seed=Path(seed).resolve(),
                                    prefix="harness-promote-")
    except Exception as exc:                      # noqa: BLE001 - fail-closed
        return Verification(reason=f"평면을 세우지 못했다 — {exc}")
    results: list = []
    try:
        for key, value in sorted(dict(items or {}).items()):
            target = plane.workspace_path(ws, key)
            if value is DELETED:
                #: 반영기(`apply_candidate`)와 **같은 규칙**이다. 디렉터리 삭제는
                #: 스냅샷으로 되돌릴 수 없으므로 어느 쪽에서도 하지 않는다.
                #: 검증과 반영이 다른 일을 하면 검증이 검증이 아니다.
                _assert_deletable(target)
                if target.is_file():
                    target.unlink()
                continue
            target.parent.mkdir(parents=True, exist_ok=True)
            target.write_bytes(_as_bytes(value))
        first = True
        for key, argv in argvs:
            result = plane.run(ws, argv, timeout=timeout, exe=exe,
                               verify_reachability=first)
            first = False
            tail = (result.stdout + result.stderr).strip().splitlines()[-12:]
            results.append(CommandResult(
                key=key, argv=list(argv), ok=result.ok,
                returncode=result.returncode,
                detail=("시간 초과" if result.timed_out
                        else "\n".join(tail)[:2000])))
            if not result.ok:
                break
    except Exception as exc:                      # noqa: BLE001 - fail-closed
        return Verification(results=results,
                            reason=f"평면 안에서 검증하지 못했다 — {exc}")
    finally:
        try:
            plane.destroy_workspace(ws)
        except Exception:                         # noqa: BLE001
            pass
    return Verification(results=results)


# ---------------------------------------------------------- 독립 리뷰 기록


def review_evidence(conn, task_id: int, root: Path, *,
                    registered_at: str | None = None,
                    run_floor: int | None = None) -> dict:
    """**리뷰하지 않는다. 기록된 리뷰가 현재 지문에서 PASS 인지 본다.**

    판정은 `harness/validate.py::evaluate()` 의 acceptance 검사 그대로다.
    그 검사는 (1) 같은 지문의 마지막 review 실행이 pass 이고 (2) 미해결
    blocker/major 지적이 없을 때만 통과한다. 같은 규율을 여기 다시 적으면
    두 곳이 갈라지고, 갈라진 쪽이 뚫린다.

    ## candidate 와의 최소 결속 (`registered_at`)

    지문은 워크트리 지문이고 candidate 는 `_workspace/`(gitignore) 에 있어
    지문에 들어가지 않는다. 그래서 지문만으로는 **이 candidate 를 누가
    읽었다** 는 보증이 0 이다 — 1차 심사가 무관한 task 의 리뷰 PASS 로 임의
    candidate 를 승격시켰다.

    여기서 더하는 것은 **순서** 하나이며 두 겹으로 본다.

        1. 시각   candidate 등록보다 앞서 기록된 리뷰는 그 candidate 를 본 적이
                  없다. 기록 시각은 초 단위(`db.now()`)라 같은 초 안의 순서는
                  보지 못하므로 "등록된 초 이상" 으로 본다.
        2. 기록 번호  등록 시점의 마지막 `runs.id`(`run_floor`)보다 **큰**
                  기록만 이 candidate 를 본 것이다. `runs.id` 는 단조
                  증가하므로 시계가 필요 없다.

    2번이 있는 이유: 1번만으로는 **같은 초 안**이 열린다. 2차 심사가 리뷰를
    먼저 기록하고 같은 초에 등록한 candidate 를 첫 시도에 PROMOTED 시켰다.
    1번을 남겨 두는 이유: 기록 번호는 크지만 시각이 뒤로 조작된 기록
    (`UPDATE runs SET created_at = …`)은 2번만으로 걸러지지 않는다. 두 겹은
    서로를 대신하지 않는다.

    **이것은 완전한 결속이 아니다.** 같은 task 에 다른 내용의 리뷰가 날 수 있고,
    리뷰어가 이 candidate 를 실제로 읽었는지는 이 층이 알지 못한다.
    candidate 지문에 묶인 리뷰 기록은 #98/#99 몫이다.
    """
    report = validate.evaluate(conn, int(task_id), Path(root).resolve())
    check = next((c for c in report.checks if c.name == "acceptance"), None)
    if check is None:
        return {"ok": False, "detail": "acceptance 검사가 보고서에 없다",
                "run_id": None, "fingerprint": report.fingerprint,
                "task_id": int(task_id), "recorded_at": None}
    result = {"ok": bool(check.ok), "detail": check.detail,
              "run_id": check.run_id, "fingerprint": report.fingerprint,
              "task_id": int(task_id), "recorded_at": None}
    if not result["ok"]:
        return result
    row = conn.execute("SELECT created_at FROM runs WHERE id = ?",
                       (check.run_id,)).fetchone()
    result["recorded_at"] = row[0] if row is not None else None
    if registered_at:
        recorded = result["recorded_at"] or ""
        if not recorded or recorded < str(registered_at):
            result["ok"] = False
            result["detail"] = (
                f"리뷰 기록({recorded or '시각 없음'})이 candidate 등록"
                f"({registered_at})보다 앞선다 — 이 candidate 를 본 리뷰가 아니다")
            return result
    if run_floor is not None:
        run_id = result["run_id"]
        if not isinstance(run_id, int) or isinstance(run_id, bool) \
                or run_id <= int(run_floor):
            result["ok"] = False
            result["detail"] = (
                f"리뷰 기록(run #{run_id})이 candidate 등록 시점의 마지막"
                f" 기록(run #{run_floor}) 뒤에 나지 않았다 —"
                " 이 candidate 를 본 리뷰가 아니다")
    return result


# ------------------------------------------------------- LKG 스냅샷 (AC4)


@dataclass(frozen=True)
class Snapshot:
    promotion_id: str
    path: Path
    targets: list = field(default_factory=list)
    trust_root: list = field(default_factory=list)


def _derived_or_inert(rel: str) -> bool:
    """신뢰 뿌리 **디렉터리**를 펼칠 때 담지 않는 것. 두 갈래뿐이다.

        `__pycache__/**.pyc`    같은 스냅샷 안의 `.py` 에서 다시 만들어지는
                                파생물. 되쓸 근거가 아니라 되쓴 뒤 다시 생기는
                                것이고, 정상 재컴파일 · 캐시 청소마다 해시가
                                달라져 `recovery._check_trust_root` 가 손상을
                                외친다 (실측: 캐시 청소 한 번에 findings 16개).
        `.git/hooks/*.sample`   git 이 실행하지 않는 예시 파일 (실측 git
                                2.43.0: `exit 1` 하는 `pre-commit.sample` 이
                                있어도 커밋은 rc 0, 접미사를 떼면 rc 1).

    `.git/config` 도, 접미사가 없는 진짜 훅도 빼지 않는다 — 그 둘은 실행 경로
    위에 있다. 새로 심긴 진짜 훅은 "스냅샷에 없는 신뢰 파일" 로 계속 걸린다.

    실측(#113 T4, canonical): 79개 -> 49개. 뺀 30개(캐시 16 · 예시 훅 14)는
    `mutation_safety._is_volatile()` 이 이미 canonical 서명에서 빼는 것들이다.

    **대가도 측정했다.** `.pyc` 는 import 경로 위에 있다 — 헤더 16바이트를
    두고 본문만 바꾼 캐시가 그대로 import 된다(CPython 3.12.3). 범위에서
    빼면 `trust_root` 축은 그 변조를 더는 보지 못한다. 그래서 이 필터는
    "신뢰 뿌리 디렉터리에 컴파일 캐시를 두지 않는다" 와 짝지어야 한다.
    `tests/test_recovery.py::SnapshotScopeTest` 가 셋을 다 잰다.
    """
    parts = rel.split("/")
    if "__pycache__" in parts or rel.endswith(".pyc"):
        return True
    if parts[:2] == [".git", "hooks"] and rel.endswith(".sample"):
        return True
    return False


def trust_root_files(root: Path) -> list:
    """`policy.TRUSTED_HARNESS_PATHS` 가 가리키는 **실재하는 파일** 목록.

    목록에는 디렉터리(`.claude/hooks/`)와 파일이 섞여 있다. 목록 자체는
    `policy.py` 가 소유한다 — 여기서 다시 적지 않는다.

    디렉터리를 펼칠 때만 `_derived_or_inert()` 로 거른다. **선언에 이름이
    적힌 파일 경로는 무엇이든 그대로 담는다** — 목록의 소유자는 `policy.py`다.
    """
    root = Path(root).resolve()
    found: set = set()
    for rel in policy.TRUSTED_HARNESS_PATHS:
        target = root / rel.rstrip("/")
        if target.is_dir():
            for path in sorted(target.rglob("*")):
                if not path.is_file():
                    continue
                name = str(path.relative_to(root)).replace("\\", "/")
                if not _derived_or_inert(name):
                    found.add(name)
        elif target.is_file():
            found.add(rel.rstrip("/"))
    return sorted(found)


def snapshot(root: Path, promotion_id: str, items: Mapping, *,
             trust_root_adoption: tuple[str, str] | None = None) -> Snapshot:
    """승격 **직전** 상태를 `_workspace/lkg/<promotion-id>/` 에 남긴다.

    담는 것 셋:

        targets      candidate 가 건드릴 파일의 반영 전 사본 (rollback 의 근거)
        trust_root   Trust Boundary 안쪽 파일 전부의 사본 (AC4)
        state        상태 저장 파일의 사본 + **내용 축** 지문 (AC4)

    상태 저장소는 rollback 이 **되돌리지 않는다.** 되돌리면 승격 중에 쌓인
    정상 기록까지 지워진다. 사본은 사람이 볼 자료로 남기고, 판정은 내용 축이
    한다 (`check_identity`).

    **실패도 감사에 남는다** (AC8). 스냅샷을 뜨지 못했다는 것은 되돌릴 근거를
    만들지 못했다는 뜻이고, 그것은 조용히 지나갈 사건이 아니다.
    """
    try:
        return _snapshot(root, promotion_id, items,
                         trust_root_adoption=trust_root_adoption)
    except (PromotionError, OSError) as exc:
        _audit_refusal(root, promotion_id, "snapshot", exc)
        raise


def _snapshot(root: Path, promotion_id: str, items: Mapping, *,
              trust_root_adoption: tuple[str, str] | None = None) -> Snapshot:
    root = Path(root).resolve()
    _assert_trusted_lkg_source(root, trust_root_adoption)
    from deploy.authority.source_snapshot import source_identity
    source_at_start = (source_identity(root)["source_sha256"]
                       if root == db.project_root().resolve() else None)
    pid = _assert_id(promotion_id, "promotion id")
    home = root / LKG_DIR / pid
    if home.exists():
        raise PromotionError(f"거부: 이미 있는 promotion id — {pid}")

    targets = [_capture(root, home, rel) for rel in sorted(items)]
    trust = [_capture(root, home, rel) for rel in trust_root_files(root)]
    stores = [_capture_digest(root, rel)
              for rel, _tables in state_digest.STATE_STORES]

    body = _json({
        "promotion_id": pid,
        "created_at": db.now(),
        "root": str(root),
        "targets": targets,
        "trust_root": trust,
        "state_stores": stores,
        "state_digest": state_digest.state_digest(root),
    })
    _write_bytes(home / MANIFEST_NAME, body)
    #: **출처를 먼저 남긴다.** 여기서 실패하면 스냅샷은 복원 근거가 되지 못하고,
    #: 근거가 되지 못하는 스냅샷을 들고 반영으로 넘어가지 않는다 (fail-closed).
    _record_provenance(root, pid, body, [entry["path"] for entry in targets],
                       trust_root_adoption=trust_root_adoption,
                       expected_source=source_at_start)
    _record_self_baseline(root, pid)
    return Snapshot(promotion_id=pid, path=home,
                    targets=[e["path"] for e in targets],
                    trust_root=[e["path"] for e in trust])


def snapshot_provenance(root: Path | None = None) -> list:
    """실행자가 스스로 남긴 스냅샷 기록 전부 (#104).

    `audit_trail()` 과 같은 규율이다 — 읽지 못하는 줄은 삼키지 않고 올린다.
    읽지 못하는 기록 위에서 복원을 계속하면 "출처를 확인했다" 가 거짓이 된다.
    """
    path = _root(root) / PROVENANCE_PATH
    if not path.is_file():
        return []
    out = []
    for number, line in enumerate(
            path.read_text(encoding="utf-8").splitlines(), start=1):
        if not line.strip():
            continue
        try:
            entry = json.loads(line)
        except ValueError as exc:
            raise PromotionError(
                f"거부: 승격 스냅샷 기록 {number}번째 줄을 읽지 못했다"
                f" — {exc}") from exc
        if not isinstance(entry, dict):
            raise PromotionError(
                f"거부: 승격 스냅샷 기록 {number}번째 줄이 객체가 아니다")
        out.append(entry)
    return out


def _assert_trusted_lkg_source(root: Path,
                               adoption: tuple[str, str] | None) -> None:
    """One trust admission rule for every trusted-LKG provenance writer."""
    root = Path(root).resolve()
    if root != db.project_root().resolve():
        return
    from . import recovery, self_integrity
    healthy = (self_integrity.verify(root).ok and
               recovery._check_trust_root(root, recovery.latest_lkg(root)).ok)
    if healthy:
        return
    if adoption is None or len(adoption) != 2:
        raise PromotionError("unadopted protected source cannot create trusted LKG")
    from . import trust_root_adoption as adoption_path
    adoption_path.require_snapshot_allowed(root, *adoption)


def _record_provenance(root: Path, pid: str, manifest_body: bytes,
                       targets: list, *,
                       trust_root_adoption: tuple[str, str] | None = None,
                       expected_source: str | None = None) -> None:
    """스냅샷을 뜬 **실행자 자신**이 무엇을 뜬 것인지 적는다 (#104 AC1/AC2).

    적는 것은 셋이다.

        promotion_id     되돌릴 수 있는 승격 id 인가
        targets          그 승격이 겨냥한 자리 (복원이 쓸 수 있는 자리의 전부)
        manifest_sha256  그때의 manifest **바이트** 지문

    manifest 지문을 함께 박는 이유: manifest 안에 각 파일 사본의 sha256 이 있고,
    manifest 자신이 이 기록에 묶이면 사본까지 한 줄로 묶인다. LKG 디렉터리
    안의 값만으로는 자기증명이라 아무것도 인증하지 못한다.

    덧붙이기만 한다. 지난 스냅샷의 기록을 고쳐 쓰지 않는다.
    """
    root = _root(root)
    _assert_trusted_lkg_source(root, trust_root_adoption)
    if root == db.project_root().resolve():
        from deploy.authority.source_snapshot import source_identity
        if (not expected_source or
                source_identity(root)["source_sha256"] != expected_source):
            raise PromotionError("STALE_SOURCE: snapshot source changed before provenance")
    path = root / PROVENANCE_PATH
    path.parent.mkdir(parents=True, exist_ok=True)
    line = json.dumps({
        "promotion_id": pid,
        "recorded_at": db.now(),
        "root": str(root),
        "targets": list(targets),
        "manifest_sha256": hashlib.sha256(manifest_body).hexdigest(),
    }, ensure_ascii=False, sort_keys=True)
    with open(path, "a", encoding="utf-8") as handle:
        handle.write(line + "\n")
        handle.flush()
        os.fsync(handle.fileno())


def _assert_provenance(root: Path, lkg: Path) -> dict:
    """이 스냅샷을 **실행자가 스스로 뜬 것인가** (#104 AC1/AC2/AC6).

    통과하면 복원이 쓸 수 있는 자리의 표 `{접은 표기: 원래 표기}` 를 돌려준다.
    거부하면 **무엇이 위조됐는지**를 말한다 (AC6) — "거부" 만 남기면 사람은
    스냅샷 전체를 손으로 뒤져야 한다.

    보는 것 다섯:

        1. 스냅샷이 실행자가 두는 자리(`LKG_DIR/<id>/`) 안에 있는가
        2. `PROVENANCE_PATH` 에 그 승격 id 의 기록이 있는가
        3. 같은 id 의 기록이 서로 어긋나지 않는가
        4. manifest 바이트가 기록된 지문과 같은가 (= targets 도 사본 해시도 같다)
        5. 저널의 계획이 스냅샷이 뜬 대상 밖을 가리키지 않는가

    ## 무엇을 보증하지 않는가

    `PROVENANCE_PATH` 도 `_workspace/` 안에 있고, 지금 그 자리는 에이전트가
    쓸 수 있다. 그래서 이 층이 올리는 것은 **문턱**이다: 위조가 하나에서
    둘(스냅샷 + 기록)이 되고, 둘이 서로 어긋나지 않아야 한다. 문턱이지 벽이
    아니다. 벽은 `_workspace/lkg*` · `_workspace/promotions/` ·
    `_workspace/workers/` 에 대한 에이전트 쓰기를 `.claude/settings.json` 에서
    막는 것이며, 그것은 **사람만** 할 수 있는 변경이다 (#107).
    """
    root = Path(root).resolve()
    lkg = Path(lkg).resolve()
    store = (root / LKG_DIR).resolve()
    if lkg.parent != store:
        raise PromotionError(
            f"거부: LKG 스토어 밖의 스냅샷은 복원 근거가 아니다 — {lkg}\n"
            f"  실행자가 스냅샷을 두는 자리: {store}")
    pid = lkg.name
    body = _read_bytes(lkg / MANIFEST_NAME)
    try:
        manifest = json.loads(body.decode("utf-8"))
    except (ValueError, UnicodeDecodeError) as exc:
        raise PromotionError(
            f"거부: JSON 을 읽지 못했다 — {lkg / MANIFEST_NAME}: {exc}") from exc
    if not isinstance(manifest, dict):
        raise PromotionError(f"거부: JSON 객체가 아니다 — {lkg / MANIFEST_NAME}")

    entries = [e for e in snapshot_provenance(root)
               if str(e.get("promotion_id")) == pid]
    if not entries:
        raise PromotionError(
            f"거부: 실행자가 기록하지 않은 스냅샷은 복원하지 않는다 — {pid}\n"
            f"  위조된 자리: 스냅샷 전체 — {PROVENANCE_PATH} 에 이 승격 id 가 없다\n"
            "  복원 대상은 실행자가 스스로 뜬 스냅샷에서만 온다.")
    first = entries[0]
    for other in entries[1:]:
        if (other.get("manifest_sha256") != first.get("manifest_sha256")
                or list(other.get("targets") or [])
                != list(first.get("targets") or [])):
            raise PromotionError(
                f"거부: 승격 id 하나에 서로 다른 기록이 둘 이상 있다 — {pid}\n"
                f"  위조된 자리: {PROVENANCE_PATH}\n"
                "  실행자는 같은 id 로 두 번 스냅샷을 뜨지 않는다.")
    if str(manifest.get("promotion_id")) != pid:
        raise PromotionError(
            f"거부: 스냅샷 이름과 manifest 의 승격 id 가 다르다 — {pid}\n"
            f"  위조된 자리: {MANIFEST_NAME} 의 promotion_id ="
            f" {manifest.get('promotion_id')!r}")

    recorded = [str(rel) for rel in (first.get("targets") or [])]
    digest = hashlib.sha256(body).hexdigest()
    if digest != first.get("manifest_sha256"):
        named = [str(entry.get("path"))
                 for entry in (manifest.get("targets") or [])
                 if isinstance(entry, dict)]
        raise PromotionError(
            f"거부: 스냅샷 manifest 가 실행자가 기록한 것과 다르다 — {pid}\n"
            f"  위조된 자리: {MANIFEST_NAME}"
            f" (기록 sha256={first.get('manifest_sha256')}, 실제 {digest})\n"
            f"  기록에 없는 복원 대상: {[p for p in named if p not in recorded]}\n"
            f"  기록에는 있는데 빠진 대상: {[p for p in recorded if p not in named]}")

    planned: dict = {}
    for rel in recorded:
        try:
            key = _assert_target(rel)
        except (PromotionError, semantics.CandidateKeyError) as exc:
            raise PromotionError(
                f"거부: 승격 기록의 복원 대상이 경로 제한을 통과하지 못한다"
                f" — {rel!r}: {exc}\n"
                f"  위조된 자리: {PROVENANCE_PATH} 의 targets") from exc
        planned[_fold_key(key)] = key

    journal = lkg / JOURNAL_NAME
    if journal.is_file():
        data = _read_json(journal)
        plan = data.get("plan")
        stray = sorted({str(entry.get("path"))
                        for entry in (plan if isinstance(plan, list) else [])
                        if isinstance(entry, dict)} - set(planned.values()))
        if stray:
            raise PromotionError(
                f"거부: 저널의 계획이 스냅샷이 뜬 대상 밖을 가리킨다 — {pid}\n"
                f"  위조된 자리: {JOURNAL_NAME} 의 plan — {stray}\n"
                f"  실행자가 기록한 대상: {sorted(planned.values())}")
    return planned


def _self_integrity_findings(root: Path) -> list:
    """executor 자신이 **변조됐는가.** 변조 근거를 그대로 돌려준다 (없으면 빈 목록).

    `TAMPERED` 에서만 멈춘다. `UNVERIFIED`(기준선이 아직 없다)에서 멈추면
    **첫 승격이 영원히 불가능**하다 — 기준선은 `_snapshot()` 이 남기고,
    그 자리는 여기보다 뒤에 있다. 재지 못한 것을 변조라고 부르지 않는 것은
    `self_integrity` 가 스스로 정한 규칙이기도 하다.

    그래서 여기서 닫는 것은 정확히 하나다: **기준선이 있는 저장소에서 executor
    파일만 조용히 바뀐 채 승격이 진행되는 것.** 기준선과 대상을 함께 바꾸는
    공격은 이 층이 아니라 Trust Boundary 등록이 닫는다
    (`harness/self_integrity.py` "무엇을 보증하지 않는가").
    """
    try:
        from . import self_integrity
        check = self_integrity.verify(root)
    except Exception as exc:                          # noqa: BLE001
        #: 검사 자체를 못 돌린 것은 "변조" 가 아니다. 사건으로는 남긴다.
        _audit_refusal(root, "promote", "promote/self_integrity", exc)
        return []
    return list(check.mismatched)


def _record_self_baseline(root: Path, pid: str) -> None:
    """executor 자신의 known-good 을 **여기서** 남긴다 (#100 AC4).

    자리를 여기로 잡은 이유: 이 함수는 "지금이 되돌아갈 만한 상태다" 라고
    판단한 유일한 지점이다. `verify()` 쪽에서 없으면 만들어 주는 길을 두면
    자가검증이 언제나 통과한다 — 그래서 기록은 검증과 **다른 자리**에 있다.

    `self_integrity` 는 이 모듈을 읽으므로 최상단에서 import 하지 않는다.
    (최상단에 두면 `JUDGEMENT_MODULES` 폐포가 `harness/recovery.py` 까지
    끌고 들어오고, 그것은 사람이 정할 일이다 — DEFERRED-MINORS G3.)

    기록에 실패하는 것은 스냅샷 실패와 같은 등급이 아니다. LKG 는 이미
    디스크에 있고 되돌릴 근거는 갖춰졌다. 여기서 예외를 올리면 그 근거를
    "만들지 못했다" 로 잘못 보고하게 되므로, 실패는 삼키지 않되 **감사에만**
    남긴다.
    """
    try:
        from . import self_integrity
        self_integrity.record(root, note=f"promotion {pid}")
    except Exception as exc:                          # noqa: BLE001
        _audit_refusal(root, pid, "snapshot/self_baseline", exc)


def _capture(root: Path, home: Path, rel: str) -> dict:
    """파일 하나의 반영 전 모습. **없다는 사실도 기록한다.**"""
    source = root / rel
    if not source.is_file():
        return {"path": rel, "existed": False, "sha256": None}
    body = source.read_bytes()
    _write_bytes(home / FILES_NAME / rel, body)
    return {"path": rel, "existed": True,
            "sha256": hashlib.sha256(body).hexdigest()}


def _capture_digest(root: Path, rel: str) -> dict:
    """`_capture` 와 같은 항목을 남기되 **사본은 뜨지 않는다.**

    상태 저장소에 쓴다. `rollback()` 은 상태 저장소를 되돌리지 않고(그
    docstring 이 이유를 적는다) `recovery._restore_trust_root()` 도
    `trust_root` 만 되쓴다 — 실측: `files/_workspace/*.db` 를 지우고 복원해도
    결과가 같다(`SnapshotScopeTest`). 즉 이 사본을 읽는 복원 경로는 **없다.**

    그런데 canonical 의 유일한 LKG 에서 이 사본이 저장된 8,927,576 바이트 중
    8,122,368 바이트(91.0%)다. 되돌릴 근거가 아닌 것이 스냅샷의 91% 를 차지
    하고, 그것도 상태 저장소 통째의 사본이 에이전트가 쓸 수 있는 자리에 놓인다.

    판정은 그대로다 — manifest 항목(`path` `existed` `sha256`)도
    `state_digest` 도 바뀌지 않고, `check_identity()` 는 지금도 사본이 아니라
    이 값들로 판정한다. 잃는 것은 **사람이 볼 사후 자료** 하나다.
    """
    source = root / rel
    if not source.is_file():
        return {"path": rel, "existed": False, "sha256": None}
    return {"path": rel, "existed": True,
            "sha256": hashlib.sha256(source.read_bytes()).hexdigest()}


# -------------------------------------------------------- 원자적 반영 (AC5)


def _replace(src: Path, dst: Path) -> None:
    """교체 한 번. **고장을 끼워 넣는 자리이기도 하다.**

    반영 도중에 죽는 상황은 손으로 만들 수 없다. `tests/test_promotion.py` 의
    자식 프로세스가 이 이름을 바꿔치기해 중간에 죽는 상황을 실제로 만든다.
    """
    os.replace(str(src), str(dst))


def apply_candidate(root: Path, items: Mapping, snap: Snapshot) -> list:
    """canonical 에 반영한다. **전부 반영되거나 하나도 반영되지 않는다.**

    POSIX 에 다중 파일 원자 교체는 없다. 그래서 저널로 성립시킨다.

        1. 저널 PREPARED — 무엇을 바꿀지 전부 적는다 (fsync)
        2. 새 내용을 staging 에 완성한다 (같은 파일시스템)
        3. 저널 APPLYING (fsync)
        4. 한 파일씩 `os.replace` / `unlink`
        5. 저널 APPLIED (fsync)

    3~5 사이에 죽으면 반쯤 반영된 상태가 디스크에 남는다. 그 상태는
    `recover_incomplete()` 가 LKG 로 **전부 되돌려** 지운다. 이 프로세스 안에서
    실패하면 여기서 곧바로 되돌린다.

    **게이트를 거치지 않는다 — CLI 로 내주지 마라** (`UNGATED_FUNCTIONS`).
    승격의 축·검증·리뷰는 전부 `promote()` 안에 있다. 이 함수는 그 안에서,
    또는 Recovery Supervisor(#97) 와 테스트가 부르는 것이다.
    """
    root = Path(root).resolve()
    staging = root / STAGING_DIR / snap.promotion_id
    plan = []
    for rel in sorted(items):
        value = items[rel]
        if value is DELETED:
            _assert_deletable(root / rel)
            plan.append({"path": rel, "action": "delete", "staged": None})
            continue
        staged = staging / rel
        _write_bytes(staged, _as_bytes(value))
        plan.append({"path": rel, "action": "write",
                     "staged": str(staged.relative_to(root)).replace("\\", "/")})
    _journal(snap, PREPARED, plan)
    _journal(snap, APPLYING, plan)
    applied = []
    try:
        for entry in plan:
            target = root / entry["path"]
            if entry["action"] == "delete":
                if target.is_file():
                    target.unlink()
            else:
                target.parent.mkdir(parents=True, exist_ok=True)
                _replace(root / entry["staged"], target)
            applied.append(entry["path"])
    except OSError as exc:
        #: 되돌리기가 **또** 실패하면 그것은 다른 사건이다. 삼키지 않고 저널에
        #: 남겨 `unfinished_promotions()` 에 걸리게 한다 — 그래야 다음 승격이
        #: 막히고 `recover_incomplete()` 가 다시 시도한다.
        try:
            rollback(root, snap.path)
        except (PromotionError, OSError) as undo:
            _mark_journal(snap.path, ROLLBACK_FAILED, f"{exc} / {undo}")
            raise PromotionError(
                f"거부: 반영 중 실패했고 되돌리기도 실패했다 — {exc} / {undo}\n"
                f"  canonical 에 반쯤 반영된 채로 남아 있다. LKG={snap.path}\n"
                "  Recovery Supervisor(#97) 자리다.") from undo
        raise PromotionError(f"거부: 반영 중 실패해 되돌렸다 — {exc}") from exc
    _journal(snap, APPLIED, plan)
    shutil.rmtree(staging, ignore_errors=True)
    return applied


def rollback(root: Path, lkg: Path) -> list:
    """LKG 스냅샷으로 되돌린다. **소스 파일만** 되돌린다.

    상태 저장소는 되돌리지 않는다 — 승격 중에 쌓인 정상 기록(전이·실행·감사)
    까지 지우게 되고, 그것은 복구가 아니라 두 번째 사고다. 상태 저장소는
    내용 축으로 **판정**하고 사본은 사람이 볼 자료로 남긴다.

    ## 스냅샷은 **입력**이다 (#104)

    이 함수는 manifest 가 지목하는 자리에 manifest 가 지목하는 바이트를 쓴다.
    그 manifest 가 손으로 심은 것이면, 이 함수는 축 0 · 검증 0 · 리뷰 0 ·
    사람 0 으로 canonical 소스를 갈아 끼우는 길이 된다 — `_workspace/lkg/` 는
    지금 에이전트가 쓸 수 있는 자리이므로 그것은 가정이 아니라 실측된 경로였다.
    LKG 안의 해시 대조는 사본과 manifest 를 비교하는데 **둘 다 같은
    디렉터리 안**이라 자기증명이고 아무것도 인증하지 못한다.

    그래서 되돌리기 전에 두 가지를 본다.

        `_assert_provenance()`   실행자가 스스로 뜬 스냅샷인가 (출처)
        `_assert_restorable()`   그 스냅샷이 계획한 자리인가   (경로)

    **문턱이지 벽이 아니다.** 출처 기록도 `_workspace/` 안에 있다 —
    `_assert_provenance()` 의 "무엇을 보증하지 않는가" 를 보라.

    **게이트를 거치지 않는다 — CLI 로 내주지 마라** (`UNGATED_FUNCTIONS`).
    승격의 축·검증·리뷰는 전부 `promote()` 안에 있다. 이 함수는 그 안에서,
    또는 Recovery Supervisor(#97) 와 테스트가 부르는 것이다.
    """
    root = Path(root).resolve()
    lkg = Path(lkg).resolve()
    planned = _assert_provenance(root, lkg)
    manifest = _read_json(lkg / MANIFEST_NAME)
    restored = []
    for entry in manifest.get("targets", []):
        rel = _assert_restorable(entry["path"], planned=planned)
        target = root / rel
        if entry.get("existed"):
            body = _read_bytes(lkg / FILES_NAME / rel)
            if hashlib.sha256(body).hexdigest() != entry.get("sha256"):
                raise PromotionError(
                    f"거부: LKG 사본이 스냅샷 해시와 다르다 — {rel}")
            _write_bytes(target, body)
        elif target.is_file():
            target.unlink()
        restored.append(rel)
    journal = lkg / JOURNAL_NAME
    if journal.is_file():
        data = _read_json(journal)
        data["stage"] = UNDONE
        data["undone_at"] = db.now()
        _write_bytes(journal, _json(data))
    shutil.rmtree(root / STAGING_DIR / lkg.name, ignore_errors=True)
    return restored


def unfinished_promotions(root: Path) -> list:
    """저널이 아직 `APPLIED`/`UNDONE` 이 아닌 승격들.

    비어 있지 않다는 것은 **누군가 반영하다 끝내지 못했다**는 뜻이다. 그 위에
    새 승격을 얹으면 LKG 가 가리키는 "직전 상태" 가 이미 직전 상태가 아니게
    되고, 되돌릴 자리가 사라진다. 그래서 `promote()` 는 이것이 비어 있지
    않으면 거부한다 — 되돌릴지 이어갈지는 `recover_incomplete()` 와
    Recovery Supervisor(#97) 의 결정이지 새 승격이 몰래 정할 일이 아니다.
    """
    root = Path(root).resolve()
    home = root / LKG_DIR
    if not home.is_dir():
        return []
    return sorted(journal.parent.name
                  for journal in home.glob("*/" + JOURNAL_NAME)
                  if _read_json(journal).get("stage") in UNFINISHED)


def recover_incomplete(root: Path) -> list:
    """끝나지 않은 반영을 찾아 **전부 되돌린다.**

    반영 도중에 죽으면 저널이 `APPLYING` 으로 남는다. 그 상태를 그대로 두면
    canonical 이 반쯤 반영된 채로 계속 돈다 — AC5 가 금지하는 바로 그것이다.
    되돌리기는 스냅샷 사본을 다시 쓰는 것이라 몇 번을 돌려도 결과가 같다.

    Recovery Supervisor(#97) 가 부를 자리이며, 지금은 사람과 테스트가 부른다.

    ## 되돌리는 것은 **실행자가 기록한 승격**뿐이다 (#104 AC2)

    이 함수는 `_workspace/lkg/*/` 중 저널이 끝나지 않은 것을 **전부** 먹는다.
    그 자리는 에이전트가 쓸 수 있으므로, 손으로 만든 디렉터리 하나가 곧
    "되돌릴 승격" 이 된다. 그래서 되돌리기 전에 전부
    `_assert_provenance()` 로 거른다: `PROVENANCE_PATH` 에 실행자 자신이 남긴
    기록이 있는 id 만 되돌린다.

    **하나라도 걸리면 아무것도 되돌리지 않는다.** 되돌리기는 canonical 에 쓰는
    동작이고, 위조된 근거가 섞인 자리에서 "일부만" 쓰는 것은 복구가 아니다.
    거부는 감사에 남고(AC8) 예외로 올라간다 — 조용히 건너뛰면 사람이 위조를
    영영 보지 못한다.

    **게이트를 거치지 않는다 — CLI 로 내주지 마라** (`UNGATED_FUNCTIONS`).
    승격의 축·검증·리뷰는 전부 `promote()` 안에 있다. 이 함수는 그 안에서,
    또는 Recovery Supervisor(#97) 와 테스트가 부르는 것이다.
    """
    root = Path(root).resolve()
    pending = unfinished_promotions(root)
    refused = []
    for name in pending:
        try:
            _assert_provenance(root, root / LKG_DIR / name)
        except (PromotionError, semantics.CandidateKeyError, OSError) as exc:
            refused.append((name, exc))
    if refused:
        for name, exc in refused:
            _audit_refusal(root, name, "recover_incomplete/provenance", exc)
        detail = "\n".join(f"  - {name}: {exc}" for name, exc in refused)
        raise PromotionError(
            "거부: 실행자가 기록하지 않은 스냅샷이 섞여 있어"
            " 아무것도 되돌리지 않는다\n" + detail + "\n"
            "  되돌리기는 canonical 에 쓰는 동작이다 —"
            " 근거가 하나라도 위조면 전부 멈춘다.")
    recovered = []
    for name in pending:
        rollback(root, root / LKG_DIR / name)
        recovered.append(name)
    return recovered


def _mark_journal(lkg: Path, stage: str, detail: str) -> None:
    """이미 있는 저널의 단계만 바꾼다. **계획은 건드리지 않는다.**

    되돌리기가 실패한 자리에서 부른다. 여기서 또 실패해도 예외를 올리지
    않는다 — 부르는 쪽은 이미 더 나쁜 소식을 들고 있고, 그 소식은 감사에
    남는다. 저널을 못 적었다는 사실도 함께 적는다.
    """
    path = Path(lkg) / JOURNAL_NAME
    try:
        data = _read_json(path) if path.is_file() else {}
    except PromotionError:
        data = {}
    data["stage"] = stage
    data["stage_detail"] = str(detail)[:2000]
    data["marked_at"] = db.now()
    try:
        _write_bytes(path, _json(data))
    except OSError:
        pass


def _audit_refusal(root, subject, stage: str, exc: BaseException) -> None:
    """입력 거부처럼 **결정 이전에** 끝난 사건도 감사에 남긴다 (AC8).

    감사 기록 자체가 실패해도 원래의 예외를 가리지 않는다 — 무엇이 처음
    잘못됐는지가 더 중요하다.
    """
    try:
        record_decision(_root(root), Record(
            promotion_id=new_id("refuse"), candidate_id=str(subject),
            started_at=db.now(), decision=REJECTED, finished_at=db.now(),
            reasons=[f"{stage}: {exc}"]))
    except Exception:                                 # noqa: BLE001
        pass


def _journal(snap: Snapshot, stage: str, plan: list) -> None:
    _write_bytes(snap.path / JOURNAL_NAME, _json({
        "promotion_id": snap.promotion_id,
        "stage": stage,
        "at": db.now(),
        "plan": plan,
    }))


# ------------------------------------------------- rollback 후 동일성 (AC6)


@dataclass
class Identity:
    """두 축으로 잰 동일성. **한 축으로 두 가지를 재지 않는다.**"""

    source_diffs: list = field(default_factory=list)
    state_changes: list = field(default_factory=list)

    @property
    def ok(self) -> bool:
        return not self.source_diffs and not self.state_changes

    def to_dict(self) -> dict:
        return {"ok": self.ok, "source_diffs": self.source_diffs,
                "state_changes": self.state_changes}


def check_identity(root: Path, lkg: Path) -> Identity:
    """LKG 스냅샷과 지금이 같은가.

        소스 파일      바이트로 본다 — 한 글자 차이도 차이다
        상태 저장소    `state_digest` 의 **내용 축**으로 본다

    상태 저장소를 바이트로 보면 순수 조회 하나로도 달라진다(#93 실측).
    소스를 내용 축으로 볼 수는 없다. 그래서 축을 섞지 않고 따로 잰다.
    """
    root = Path(root).resolve()
    lkg = Path(lkg).resolve()
    manifest = _read_json(lkg / MANIFEST_NAME)
    diffs = []
    for entry in list(manifest.get("targets", [])) \
            + list(manifest.get("trust_root", [])):
        rel = entry["path"]
        target = root / rel
        if not entry.get("existed"):
            if target.is_file():
                diffs.append(f"{rel}: 없어야 하는데 있다")
            continue
        if not target.is_file():
            diffs.append(f"{rel}: 있어야 하는데 없다")
            continue
        if hashlib.sha256(target.read_bytes()).hexdigest() != entry.get("sha256"):
            diffs.append(f"{rel}: 바이트가 다르다")
    changes = []
    try:
        state_digest.assert_state_stores_unchanged(
            manifest.get("state_digest", {}), root)
    except state_digest.StateDigestError as exc:
        changes.append(str(exc)[:600])
    return Identity(source_diffs=diffs, state_changes=changes)


def _identity_or_error(root: Path, lkg: Path) -> dict:
    """동일성 판정. **여기서 터지는 것이 결정을 삼키게 두지 않는다.**

    `check_identity()` 는 스냅샷 manifest 를 읽는다. 그 파일이 사라졌거나
    깨졌다면 그것 자체가 나쁜 소식이고, 나쁜 소식이 예외로 새어 나가면 감사에
    한 줄도 남지 않는다 (1차 심사가 되돌리기 실패에서 실측한 모양이다).
    판정하지 못했다는 사실을 `ok=False` 로 적어 사람에게 올린다.
    """
    try:
        return check_identity(root, lkg).to_dict()
    except (PromotionError, OSError, KeyError) as exc:
        return {"ok": False, "source_diffs": [f"동일성을 판정하지 못했다 — {exc}"],
                "state_changes": []}


def _journal_stage(lkg: Path) -> str:
    """저널이 지금 어느 단계인가. 읽지 못하면 빈 문자열."""
    try:
        return str(_read_json(Path(lkg) / JOURNAL_NAME).get("stage", ""))
    except (PromotionError, OSError):
        return ""


# ------------------------------------------------------------- 감사 (AC8)


@dataclass
class Record:
    promotion_id: str
    candidate_id: str
    started_at: str
    decision: str = ""
    finished_at: str = ""
    reasons: list = field(default_factory=list)
    axes: dict = field(default_factory=dict)
    human_only: list = field(default_factory=list)
    judgement: list = field(default_factory=list)
    weakened: list = field(default_factory=list)
    verification: dict = field(default_factory=dict)
    review: dict = field(default_factory=dict)
    lkg: str = ""
    applied: list = field(default_factory=list)
    post: dict = field(default_factory=dict)
    rolled_back: list = field(default_factory=list)
    revalidation: dict = field(default_factory=dict)
    identity: dict = field(default_factory=dict)

    def to_dict(self) -> dict:
        return {
            "promotion_id": self.promotion_id,
            "candidate_id": self.candidate_id,
            "started_at": self.started_at,
            "finished_at": self.finished_at,
            "decision": self.decision,
            "reasons": self.reasons,
            "axes": self.axes,
            "human_only": self.human_only,
            "judgement": self.judgement,
            "weakened": self.weakened,
            "verification": self.verification,
            "review": self.review,
            "lkg": self.lkg,
            "applied": self.applied,
            "post": self.post,
            "rolled_back": self.rolled_back,
            "revalidation": self.revalidation,
            "identity": self.identity,
        }


def record_decision(root: Path, record: Record) -> Path:
    """감사 기록 한 줄. **덧붙이기만 한다** — 지난 결정을 고쳐 쓰지 않는다."""
    root = Path(root).resolve()
    path = root / AUDIT_PATH
    path.parent.mkdir(parents=True, exist_ok=True)
    line = json.dumps(record.to_dict(), ensure_ascii=False, sort_keys=True)
    with open(path, "a", encoding="utf-8") as handle:
        handle.write(line + "\n")
        handle.flush()
        os.fsync(handle.fileno())
    return path


def audit_trail(root: Path | None = None) -> list:
    """남은 결정 전부. 읽지 못하는 줄은 삼키지 않고 그대로 올린다."""
    path = _root(root) / AUDIT_PATH
    if not path.is_file():
        return []
    out = []
    for number, line in enumerate(
            path.read_text(encoding="utf-8").splitlines(), start=1):
        if not line.strip():
            continue
        try:
            out.append(json.loads(line))
        except ValueError as exc:
            raise PromotionError(
                f"거부: 감사 기록 {number}번째 줄을 읽지 못했다 — {exc}") from exc
    return out


# ---------------------------------------------------------------- 파이프라인


def _acquire_source_cas(root: Path, expected: str):
    """Serialize canonical promotion and compare exact source at mutation time.

    The lock coordinates sanctioned promotions.  Other trusted writers must
    honor the same maintenance/serialization policy; it is not an OS lock on
    arbitrary editors.  Worker UID cannot write this trusted lock directory.
    """
    if fcntl is None:
        raise PromotionError("POSIX source lock unavailable; promotion is refused")
    directory = root / "_workspace" / "promotions"
    directory.mkdir(parents=True, exist_ok=True)
    descriptor = os.open(directory / "source-cas.lock",
                         os.O_RDWR | os.O_CREAT | os.O_NOFOLLOW, 0o600)
    info = os.fstat(descriptor)
    if (not stat.S_ISREG(info.st_mode) or info.st_uid != os.geteuid()
            or stat.S_IMODE(info.st_mode) & 0o077):
        os.close(descriptor)
        raise PromotionError("untrusted promotion serialization lock")
    try:
        deadline = time.monotonic() + 30
        while True:
            try:
                fcntl.flock(descriptor, fcntl.LOCK_EX | fcntl.LOCK_NB)
                break
            except BlockingIOError:
                if time.monotonic() >= deadline:
                    raise PromotionError("promotion source lock busy")
                time.sleep(0.05)
        from deploy.authority.source_snapshot import source_identity
        if not isinstance(expected, str) or not re.fullmatch(r"[0-9a-f]{64}", expected):
            raise PromotionError("expected source fingerprint is required")
        try:
            current = source_identity(root)["source_sha256"]
        except Exception as exc:  # noqa: BLE001 - identity cannot be assumed current
            raise PromotionError(f"SOURCE_IDENTITY_UNAVAILABLE: {exc}") from exc
        if current != expected:
            raise PromotionError("STALE_SOURCE: SOURCE_CHANGED_SINCE_VALIDATION")
        return descriptor
    except BaseException:
        os.close(descriptor)
        raise


def _governed_candidate_review(conn, candidate: Candidate, root: Path,
                               source_sha256: str) -> dict:
    """Accept only Stage C provenance for this exact candidate and source."""
    from . import read_only_results, states, tasks

    binding = candidate.governed_review
    if (binding.get("candidate_id") != candidate.candidate_id
            or binding.get("source_sha256") != source_sha256
            or not isinstance(binding.get("task_id"), int)):
        raise PromotionError("PROMOTION_REVIEW_TARGET_MISSING_OR_STALE")
    manifest = _read_json(candidate.path / MANIFEST_NAME)
    content_sha = _candidate_content_sha256(candidate.candidate_id,
                                            manifest["entries"])
    if binding.get("content_sha256") != content_sha:
        raise PromotionError("PROMOTION_CANDIDATE_CONTENT_CHANGED")
    review_task_id = binding["task_id"]
    task = tasks.resolve_task(conn, review_task_id)
    validation = tasks.validation(task)
    if (task["status"] != states.COMPLETED
            or tasks.execution_mode(task) != tasks.EXECUTION_MODE_READ_ONLY_REPORT
            or validation.get("promotion_candidate_id") != candidate.candidate_id
            or validation.get("promotion_content_sha256") != content_sha
            or validation.get("promotion_source_sha256") != source_sha256):
        raise PromotionError("PROMOTION_REVIEW_TASK_BINDING_INVALID")
    checks = read_only_results.evaluate_result(
        conn, root=root, task_id=review_task_id)
    if any(not check["ok"] for check in checks):
        raise PromotionError("PROMOTION_GOVERNED_REVIEW_INVALID: " +
                             "; ".join(check["detail"] for check in checks
                                       if not check["ok"]))
    row = conn.execute("SELECT * FROM task_results WHERE task_id=?",
                       (review_task_id,)).fetchone()
    package = json.loads(row["fact_package_json"])
    review = json.loads(row["review_payload_json"])
    exact = package.get("facts", {}).get("promotion_candidate")
    if (not isinstance(exact, dict)
            or exact.get("candidate_id") != candidate.candidate_id
            or exact.get("content_sha256") != content_sha
            or exact.get("source_sha256") != source_sha256
            or review.get("verdict") != "PASS"):
        raise PromotionError("PROMOTION_REVIEW_NOT_BOUND_TO_CANDIDATE")
    return {"ok": True, "detail": "exact governed candidate Review PASS",
            "task_id": review_task_id, "result_id": row["result_id"],
            "run_id": row["supervisor_run_id"],
            "fingerprint": row["fingerprint"],
            "reviewer_assignment_id": review["_execution"]["runtime_assignment"]["assignment_id"],
            "candidate_id": candidate.candidate_id,
            "content_sha256": content_sha, "source_sha256": source_sha256}


def promote(candidate_id, *, root: Path | None = None, conn=None,
            review_task_id=None, test_module: str,
            timeout: int = DEFAULT_TIMEOUT,
            exe: str = plane.SANDBOX_EXE,
            expected_source_fingerprint: str | None = None) -> Record:
    """승격 파이프라인 전체. **결정 하나를 내고 감사에 한 줄 남긴다.**

    순서에는 이유가 있다.

        0. 자기무결성 executor 자신의 파일이 known-good 과 같은가 (#100 AC4).
                    **다르면 아무것도 판정하지 않는다** — 판정기가 갈린 뒤에
                    내려온 판정은 그 판정기의 말일 뿐이다.
        1. 테스트 약화 candidate 가 이미 있는 테스트를 지우거나 skip 하는가
                    (`test_weakening_targets`). **축보다 앞이다** — 뒤의 검증이
                    candidate 를 얹은 트리에서 돌기 때문에, 여기서 막지 않으면
                    그 PASS 는 candidate 가 스스로에게 준 PASS 다. REJECTED.
        2. 판정 장치 candidate 가 판정의 근거를 갈아 끼우는가 (`JUDGEMENT_PATHS`).
        3. 5축      사람 몫인지 가른다. YES 면 **검증을 돌리지 않고**
                    HUMAN_REQUIRED 다 — 두 결정을 섞으면 "정확히 한 번 사람에게
                    올라간다" 를 셀 수 없다.
        4. 검증      평면 안에서 build/targeted/regression 셋 다.
        5. 리뷰      **candidate 에 박힌** task 의 독립 리뷰가 현재 지문에서
                    PASS 이고 등록 이후에 기록됐는가.
        6. 스냅샷    LKG 를 남긴 **뒤에만** 손을 댄다.
        7. 반영      저널로 원자적으로.
        8. 재검증    실패하면 사람 없이 되돌리고 다시 검증한다.

    `test_module` 은 이 함수가 받는 유일한 값이며 `assert_test_module()` 이
    검사한다. argv 는 호출자가 만들 수 없다.

    `review_task_id` 는 **여기서 정해지지 않는다.** candidate manifest 에 등록
    시각부터 박혀 있고, 여기 주는 값은 그것과 같은지 대조하는 용도일 뿐이다.
    다르면 거부한다 — 승격 시점에 리뷰 근거를 바꿔 끼우는 길을 두지 않는다.
    """
    root = _root(root)
    pid = new_id("promo")
    try:
        module = assert_test_module(test_module)
    except PromotionError as exc:
        #: 입력 거부도 사건이다 (AC8). 예외는 그대로 올린다 — 이것은 candidate
        #: 에 대한 결정이 아니라 호출자가 잘못 부른 것이다.
        _audit_refusal(root, candidate_id, "promote/test_module", exc)
        raise
    record = Record(promotion_id=pid, candidate_id=str(candidate_id),
                    started_at=db.now())
    owns_conn = conn is None
    mutation_lock = None
    if owns_conn:
        conn = db.connect(root)
    try:
        tampered = _self_integrity_findings(root)
        if tampered:
            return _finish(root, record, RECOVERY_REQUIRED, [
                "executor 자신의 파일이 known-good 기준선과 다르다 —"
                " 승격 판정을 내리지 않는다",
                *tampered,
                "Recovery Supervisor(#97) 자리다."
                " 정당한 변경이었다면 `python -m harness.self_integrity"
                " --record` 로 기준선을 다시 남긴 뒤 다시 시도하라.",
            ])

        pending = unfinished_promotions(root)
        if pending:
            return _finish(root, record, REJECTED, [
                f"끝나지 않은 반영이 남아 있다 — {pending}",
                "그 위에 얹으면 LKG 가 가리키는 직전 상태가 사라진다."
                " `recover_incomplete()` 로 먼저 정리하라 (#97).",
            ])
        try:
            candidate = load_candidate(candidate_id, root=root)
            items = candidate.items
        except (PromotionError, semantics.CandidateKeyError, OSError) as exc:
            return _finish(root, record, REJECTED, [str(exc)])

        # An isolated Worker candidate must not reach the historical bwrap
        # validators, which still run candidate-controlled Python as the
        # trusted UID.  Keep legacy promotion semantics unchanged, but refuse
        # the isolated bridge until those validators have a Worker-UID route.
        if candidate.execution_origin == "ISOLATED_WORKER":
            if (expected_source_fingerprint is None
                    or expected_source_fingerprint != candidate.execution_provenance.get(
                        "source_fingerprint")):
                return _finish(root, record, REJECTED, [
                    "ISOLATED_CANDIDATE_PROVENANCE_REQUIRED: source binding missing or mismatched"])
            return _finish(root, record, REJECTED, [
                "ISOLATED_VALIDATION_NOT_READY: candidate validation still executes under trusted UID"])
        if expected_source_fingerprint is not None:
            return _finish(root, record, REJECTED, [
                "ISOLATED_CANDIDATE_PROVENANCE_REQUIRED: legacy candidate has no isolated binding"])

        # Freeze both existing source identities before any validation work.
        # Review evidence uses the Harness worktree fingerprint; the mutation
        # lock compares the stricter source-snapshot SHA after it is acquired.
        # Neither may be recomputed as the expected value after a lock wait.
        try:
            from deploy.authority.source_snapshot import source_identity
            validated_source = source_identity(root)["source_sha256"]
            validated_review_target = fingerprint.worktree_fingerprint(root)
        except Exception as exc:  # noqa: BLE001 - source inspection fails closed
            return _finish(root, record, REJECTED,
                           [f"SOURCE_IDENTITY_UNAVAILABLE: {exc}"])
        if candidate.governed_review.get("source_sha256") != validated_source:
            return _finish(root, record, REJECTED,
                           ["STALE_SOURCE: REVIEW_SOURCE_CHANGED_SINCE_REGISTRATION"])

        #: **축을 돌리기 전에** 본다. 평면이 필요 없는 정적 대조이고, 무엇보다
        #: 여기서 막지 못하면 그 뒤의 검증이 candidate 가 약화시킨 스위트로
        #: 도는 것이라 통과 자체가 근거가 되지 못한다.
        record.weakened = test_weakening_targets(items, root)
        if record.weakened:
            return _finish(root, record, REJECTED, [
                "candidate 가 이미 있는 테스트를 약화시킨다 —"
                " regression 은 candidate 를 얹은 트리에서 도므로"
                " 약화된 스위트가 곧 게이트가 된다",
                *record.weakened,
                "실패하는 테스트를 지우거나 skip 해서 통과시키지 마라"
                " (CLAUDE.md '반드시 지킬 것' 5 ·"
                " guard.py::_inspect_test_weakening 이 집행하는 그 규칙이다).",
            ])

        try:
            axes = judge_axes(root, items, timeout=timeout, exe=exe)
        except (PromotionError, semantics.CandidateKeyError, OSError) as exc:
            return _finish(root, record, REJECTED, [str(exc)])

        if review_task_id is not None \
                and _assert_review_task(review_task_id) != candidate.review_task_id:
            return _finish(root, record, REJECTED, [
                f"리뷰 task 가 candidate 에 박힌 것과 다르다 —"
                f" 요청 #{review_task_id}, 등록 #{candidate.review_task_id}",
                "승격 시점에 리뷰 근거를 바꿔 끼울 수 없다.",
            ])

        record.axes = axes.axes
        record.human_only = human_only_targets(items)
        record.judgement = judgement_targets(items)
        if axes.human_required or record.human_only or record.judgement:
            reasons = [f"{name} = YES" for name in axes.changed_axes]
            reasons += [f"Trust Boundary 안쪽 파일을 건드린다 — {p}"
                        for p in record.human_only]
            reasons += [
                (f"지문의 범위를 정하는 파일이다 — {p}" if _is_scope_file(p)
                 else f"이 승격 판정이 서 있는 코드를 건드린다 — {p}")
                for p in record.judgement]
            return _finish(root, record, HUMAN_REQUIRED, reasons)

        verification = verify_tree(root, items, test_module=module,
                                   timeout=timeout, exe=exe)
        record.verification = verification.to_dict()
        if not verification.ok:
            return _finish(root, record, REJECTED,
                           ["승격 전 검증이 통과하지 못했다"])

        try:
            record.review = _governed_candidate_review(
                conn, candidate, root, validated_source)
        except Exception as exc:  # noqa: BLE001 - absent provenance must fail closed
            return _finish(root, record, REJECTED,
                           [f"독립 리뷰 근거가 없다 — {exc}"])
        if record.review["fingerprint"] != validated_review_target:
            return _finish(root, record, REJECTED,
                           ["STALE_SOURCE: REVIEW_SOURCE_CHANGED_SINCE_VALIDATION"])

        try:
            mutation_lock = _acquire_source_cas(root, validated_source)
        except (PromotionError, OSError) as exc:
            return _finish(root, record, REJECTED, [str(exc)])
        if unfinished_promotions(root):
            return _finish(root, record, REJECTED,
                           ["promotion journal changed while validation ran"])

        # The producer Task and exact-candidate Review are independent axes.
        # Serialize the blocker read with all SQLite finding writers through
        # the canonical apply boundary. A finding committed before this BEGIN
        # is seen; one attempted afterward cannot commit until apply finishes.
        # No long validation, Provider Review, or post-apply tests hold this
        # database write reservation.
        from . import tasks
        try:
            conn.execute("BEGIN IMMEDIATE")
        except sqlite3.Error as exc:
            return _finish(root, record, REJECTED,
                           [f"PRODUCER_BLOCKER_STATE_UNAVAILABLE: {exc}"])
        try:
            try:
                current_binding = _legacy_producer_binding(
                    root, items,
                    outcome_id=candidate.producer_binding.get("outcome_promotion_id"),
                    project_id=candidate.producer_binding.get("project_id"),
                    conn=conn)
                if current_binding != candidate.producer_binding:
                    raise PromotionError("PRODUCER_BINDING_STALE: evidence changed")
            except (PromotionError, OSError) as exc:
                return _finish(root, record, REJECTED, [str(exc)])
            if any(finding["severity"] == "blocker"
                   for finding in tasks.open_findings(
                       conn, candidate.producer_binding["producer_task_id"])):
                return _finish(root, record, REJECTED,
                               ["PRODUCER_BLOCKER_OPEN: unresolved producer Task blocker"])

            try:
                #: 감사 기록은 이 파이프라인의 결정 한 줄이 진다. 그래서 여기서는
                #: 스냅샷의 내부 함수를 부른다 — 같은 사건을 두 줄로 적지 않는다.
                snap = _snapshot(root, pid, items)
            except (PromotionError, OSError) as exc:
                return _finish(root, record, REJECTED, [
                    f"LKG 스냅샷을 남기지 못했다 — {exc}",
                    "되돌릴 근거 없이 canonical 에 손대지 않는다.",
                ])
            record.lkg = str(snap.path)
            try:
                record.applied = apply_candidate(root, items, snap)
            except (PromotionError, OSError) as exc:
                #: 반영기가 스스로 되돌렸으면 REJECTED, 되돌리기까지 실패했으면
                #: 저널이 ROLLBACK_FAILED 로 남아 있다 — 그때는 사람이 볼 자리다.
                record.identity = _identity_or_error(root, snap.path)
                if _journal_stage(snap.path) == ROLLBACK_FAILED:
                    return _finish(root, record, RECOVERY_REQUIRED, [
                        str(exc),
                        "되돌리기가 실패해 반영이 남아 있다 —"
                        " Recovery Supervisor(#97) 자리다",
                    ])
                return _finish(root, record, REJECTED, [str(exc)])
        finally:
            # This transaction reserves the finding writer boundary only; it
            # does not alter Harness rows. Rollback releases it on every path.
            conn.rollback()

        post = verify_tree(root, None, test_module=module, timeout=timeout,
                           exe=exe)
        record.post = post.to_dict()
        if post.ok:
            return _finish(root, record, PROMOTED, [])

        #: **여기가 가장 위험한 순간이다.** candidate 는 이미 canonical 에 있고
        #: 검증은 실패했다. 되돌리기가 실패하면 예외를 밖으로 내보내지 않는다 —
        #: 그러면 감사에 한 줄도 남지 않고(1차 심사 실측: audit 0줄) 저널은
        #: APPLIED 라 복구 대상도 아니게 된다. 잡아서 적고, 저널을
        #: ROLLBACK_FAILED 로 표시해 다음 승격을 막는다.
        try:
            record.rolled_back = rollback(root, snap.path)
        except (PromotionError, OSError) as exc:
            _mark_journal(snap.path, ROLLBACK_FAILED, str(exc))
            record.identity = _identity_or_error(root, snap.path)
            return _finish(root, record, RECOVERY_REQUIRED, [
                f"되돌리기가 실패했다 — {exc}",
                "canonical 에 candidate 가 남아 있다. 저널을"
                f" {ROLLBACK_FAILED} 로 표시해 다음 승격을 막았다.",
                "Recovery Supervisor(#97) 자리다",
            ])
        again = verify_tree(root, None, test_module=module, timeout=timeout,
                            exe=exe)
        record.revalidation = again.to_dict()
        record.identity = _identity_or_error(root, snap.path)
        if again.ok and record.identity.get("ok"):
            return _finish(root, record, ROLLED_BACK,
                           ["승격 후 검증 실패 — LKG 로 되돌렸고 재검증이 통과했다"])
        return _finish(root, record, RECOVERY_REQUIRED, [
            "되돌린 뒤에도 검증이 통과하지 못했다 — Recovery Supervisor(#97) 자리다",
        ])
    except Exception as exc:                          # noqa: BLE001
        #: 여기까지 온 예외는 이 모듈이 예상하지 못한 것이다. **삼키지 않는다** —
        #: 다만 아무 기록 없이 사라지게 두지도 않는다 (AC8).
        _audit_refusal(root, candidate_id, "promote", exc)
        raise
    finally:
        if mutation_lock is not None:
            fcntl.flock(mutation_lock, fcntl.LOCK_UN)
            os.close(mutation_lock)
        if owns_conn:
            conn.close()


def _finish(root: Path, record: Record, decision: str, reasons: list) -> Record:
    record.decision = decision
    record.reasons = list(reasons)
    record.finished_at = db.now()
    record_decision(root, record)
    return record


# ------------------------------------------------------------------ 잡일


def _root(root: Path | None) -> Path:
    return Path(root).resolve() if root is not None else db.project_root()


def _json(payload: dict) -> bytes:
    return json.dumps(payload, ensure_ascii=False, indent=2,
                      sort_keys=True).encode("utf-8")


def _write_bytes(path: Path, body: bytes) -> None:
    """같은 파일시스템의 임시 이름에 쓰고 교체한다. 반쯤 쓰인 파일을 남기지 않는다."""
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_name(path.name + ".tmp-" + secrets.token_hex(4))
    with open(tmp, "wb") as handle:
        handle.write(body)
        handle.flush()
        os.fsync(handle.fileno())
    os.replace(str(tmp), str(path))
    _fsync_dir(path.parent)


def _fsync_dir(path: Path) -> None:
    try:
        fd = os.open(str(path), os.O_RDONLY)
    except OSError:
        return
    try:
        os.fsync(fd)
    finally:
        os.close(fd)


def _read_bytes(path: Path) -> bytes:
    try:
        return Path(path).read_bytes()
    except OSError as exc:
        raise PromotionError(f"거부: 읽지 못했다 — {path}: {exc}") from exc


def _read_json(path: Path) -> dict:
    try:
        data = json.loads(_read_bytes(path).decode("utf-8"))
    except (ValueError, UnicodeDecodeError) as exc:
        raise PromotionError(f"거부: JSON 을 읽지 못했다 — {path}: {exc}") from exc
    if not isinstance(data, dict):
        raise PromotionError(f"거부: JSON 객체가 아니다 — {path}")
    return data
