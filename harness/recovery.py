"""Recovery Supervisor — guard·hook·worker 가 무너졌을 때 **사람 없이** 되세운다.

    verify_control_plane  ->  손상인가
      손상이면  restore_last_known_good / rollback_candidate  ->  다시 verify
      그래도 손상이면  HUMAN_REQUIRED (여기서 멈춘다)

`harness/promotion.py` 는 되돌리기가 실패하면 `RECOVERY_REQUIRED` 를 내고 그
자리를 비워 두었다. 이 모듈이 그 자리다.

## 임의 셸도 root 권한도 갖지 않는다 (AC1)

`run(command)` 류 API 가 **없다.** 이 모듈은 `subprocess` 를 부르지 않고
`os.system` 도 쓰지 않는다. 밖의 프로세스에 하는 일은 **등록된 worker 에게
신호를 보내는 것 하나**이며, 그것도 등록 시점의 신원과 지금 그 pid 를 쓰는
프로세스의 신원이 같을 때만 한다 (AC6). 실행이 필요한 판정
(`guard` 자가검사)은 `harness/plane.py` 의 sandbox 를 거친다.

노출하는 능력은 `CAPABILITIES` 일곱 개로 고정이고, 이름으로 부르는 진입점
`invoke()` 는 목록 밖 이름을 거부한다.

## 이 경로가 지나가는 기존 선언 (goal-15 hardening E1)

새 실행 경로를 만들 때 "이 경로가 지나가는 기존 선언은 무엇인가" 를 적는다.
Supervisor 는 canonical 의 헌법 파일을 **고칠 수 있는** 능력을 갖기 때문에
이 표가 특히 중요하다.

    policy.TRUSTED_HARNESS_PATHS
        복원이 겨냥할 수 있는 자리를 **여기서만** 정한다 (`_assert_restorable`).
        LKG manifest 가 적어 둔 경로를 그대로 믿지 않는다 — manifest 는
        `_workspace/lkg/` 안에 있고 그곳은 Trust Boundary 가 아니다.
        `harness/recovery.py` 자신은 이 목록에 **없다** (아래 자기보호 절).

    promotion.JUDGEMENT_MODULES
        "신뢰 모듈 import 가능 여부" 축이 보는 목록이다. 여기서 새 목록을
        만들지 않는다 — 그쪽은 `ImportClosureTest` 가 폐포임을 매번 검사하고,
        손으로 자란 목록은 목록 밖 하나로 무너진다 (E2).
        `harness/recovery.py` 는 그 폐포 안에도 **없다.**

    promotion.LKG_DIR / MANIFEST_NAME / FILES_NAME / trust_root_files()
        LKG 스냅샷의 모양은 #96 이 정한다. 여기서 다시 정의하지 않는다.

    promotion.UNGATED_FUNCTIONS / promotion.CLI_SURFACE
        `restore_last_known_good` 은 `promotion.recover_incomplete()` 를,
        `rollback_candidate` 는 `promotion.rollback()` 을 부른다. 그 둘은
        "게이트 없이 canonical 을 바꾸는 함수 — **CLI 로 내주지 마라**" 로
        선언돼 있고 `CLI_SURFACE` 밖이다. `invoke()` 는 **이름 문자열로
        dispatch 하는 표면**이므로, 이 모듈이 CLI 나 에이전트에게 노출되는
        순간 그 선언이 무너진다. #98 이 `recover` 명령을 배선하면서 그 판단을
        다시 했고, 결론은 **"닿지 않는다" 가 아니라 "관문 하나만 지난다"** 다:
        `tests/test_recovery.py::UngatedSurfaceTest::
        test_the_cli_reaches_the_supervisor_only_through_invoke` 가 `ast` 로
        `reached == {"invoke"}` 를 단언한다 — CLI 는 능력 함수를 직접 부르지
        않으므로 이름 검사(`CAPABILITIES`)를 건너뛸 수 없고, 서브커맨드 ->
        능력 이름은 `cli.RECOVER_CAPABILITIES` 고정 표가 정하며,
        `promotion.rollback()` 에 닿는 `rollback_candidate` 는 그 표에 **없다**.
        (`test_promotion.py::UngatedSurfaceTest` 가 같은 자리를 반대편에서 지킨다.)

    mutation_safety.MARKER / assert_disposable_replica() / destroy_replica()
        봉인은 **표식을 옮기는 것**이다 (아래 "봉인이 무엇인가"). 표식의
        모양과 그것을 보는 자리는 #92/#91 이 정한다 — 여기서 새 판정을
        만들지 않는다.

    state_digest.STATE_STORES
        상태 저장 무결성은 #93 의 내용 축을 그대로 쓴다.

    self_integrity.subjects() / verify()
        `self_integrity` 축이 보는 대상과 판정은 #100 의 것이다 — 여기서 다시
        해시하지 않는다. 그 모듈이 이 모듈을 읽으므로 **함수 안에서** import
        한다 (최상단이면 순환이고, `JUDGEMENT_MODULES` 폐포도 함께 움직인다).
        **기록은 하지 않는다.** 검사가 자기 기준선을 만들면 언제나 통과한다 —
        기준선은 `promotion._snapshot()` 이 남긴다.

    trust_monotonic.corpus() / control_cases() / all_cases() / judge()
    / mismatches()
        guard 자가검사의 표본은 #95 와 **같은 것**이다. 같은 질문에 표본이
        둘이면 언젠가 갈라진다. #95 는 candidate 전후 비교에, 여기서는 현재
        상태 단독 판정에 쓴다. **두 방향을 함께 본다** — 차단해야 할 것을
        허용하면 약화이고, 정상 작업(`control_cases()`)을 차단하면 통제
        평면이 사용 불가다. 둘 다 손상이지만 대응이 다르므로 나눠 적는다.

    semantics.normalize_key() / promotion._trust_root_match()
        경로 비교를 새로 만들지 않는다 (E3). 같은 표기 우회가 이 저장소에서
        세 번 반복됐고 셋 다 새로 만든 비교에서 났다. 신뢰 뿌리 대조는
        `promotion._trust_root_match()` 한 자리에서만 하고(그 안에서
        `promotion._fold_key()` 로 접는다), 이 모듈은 접기를 직접 하지 않는다.

    promotion._assert_provenance()
        LKG 스냅샷을 **실행자가 뜬 것인지**는 여기서 새로 판정하지 않는다.
        `latest_lkg()` 의 후보 선별과 `_restore_trust_root()` 의 되쓰기가
        같은 함수를 부른다 (#108).

    guard 규칙
        이 모듈은 guard 를 우회하지도 대신하지도 않는다. guard 는 **에이전트의
        도구 호출**을 막고, 여기서는 그 판정이 아직 살아 있는지를 평면 안에서
        **돌려 본다.** candidate 코드를 이 프로세스로 import 하는 길은 없다.

## 자기 자신은 이제 보호받는다 (폐포는 아직 아니다)

`harness/recovery.py` 는 `policy.TRUSTED_HARNESS_PATHS` 에 **있고**
`promotion.JUDGEMENT_MODULES` 에는 **없다.** 즉 지금은

    - guard 가 에이전트의 직접 수정을 막고,
    - 이 파일을 갈아 끼우는 candidate 는 `judgement_targets()` 가 아니라
      `human_only_targets()` 가 잡는다 — 잡히는 것은 같고 근거가 다르다.

등록은 #100 이 준비하고 사람이 적용한 1회 부트스트랩이 했다. 폐포에 넣을지는
별개 사안으로 남는다 (DEFERRED-MINORS-V1 G3) — 이 모듈을 폐포에 넣으면 이
모듈이 모듈 수준에서 들여오는 것들까지 함께 끌려 들어온다.
`tests/test_recovery.py::SelfProtectionTest` 가 이 문장과 선언을 **양방향으로**
대조한다 — 둘이 어긋나면 깨진다.

## 봉인이 무엇인가 (AC5) — 두 층과 그 사이의 관계

    1차(권위)  등록부 `_workspace/workers/<id>.json` 의 `state=QUARANTINED`
               `assert_runnable()` / `restart_worker()` 가 이것을 본다.
    2차(집행)  폐기 사본의 replica 표식을 **옮긴다**
               `.disposable-replica` -> `.disposable-replica.quarantined`
               `plane.sandbox_argv()` 가 `ms.assert_disposable_replica()` 를
               부르므로, 표식이 제자리에 없는 사본에서는 `plane.run()` 도
               `plane.run_script()` 도 **거부된다.** recovery 를 거치지 않는
               호출자에게도 봉인이 걸리는 자리가 여기다.
               같은 자리에 사람이 읽을 표식 `.quarantined` 도 남긴다.

**둘이 어긋나면 등록부가 이긴다.** 등록부는 이 모듈이 결정을 적는 자리이고,
사본은 임시 디렉터리에 있어 누구나 지울 수 있다. 그래서

    등록부 QUARANTINED · 사본 표식 제자리  ->  거부 (1차가 막는다)
    등록부 정상 · 사본이 봉인됨            ->  거부 (2차가 막는다, 보수적으로)
    등록부가 없다                          ->  거부 (worker 가 아니다)

두 층 중 **어느 하나만 남아도 재실행은 막힌다.** 어느 층도 파일을 지우지
않는다 — 봉인은 더하기와 이름 바꾸기뿐이고, 사후 조사가 가능해야 한다.

봉인은 **되돌릴 수 있다.** 표식을 원래 이름으로 되돌리면 사본은 다시
`plane` 이 받는 replica 가 된다. 그 판단은 사람의 것이다 (`assert_runnable`
은 등록부가 QUARANTINED 인 한 계속 거부한다).

## 무엇을 보증하지 않는가 (정직하게 적는다)

- **LKG 스냅샷의 무결성은 스냅샷 저장소만큼만 보장된다.** `_workspace/lkg/`
  는 Trust Boundary 밖이다. manifest 의 해시와 사본을 함께 바꾸면 이 모듈은
  그것을 "정상" 으로 복원한다. 닫으려면 서명된 LKG 가 필요하고 그것은 이
  task 의 범위가 아니다. 지금 닫아 둔 것은 **경로**다 — 복원 대상은 manifest
  가 아니라 `policy.TRUSTED_HARNESS_PATHS` 가 정한다.
- **스냅샷 뒤에 생긴 파일은 지우지 않는다.** 사후 조사를 없애지 않기 위해서다
  (`quarantine_worker` 가 파일을 지우지 않는 것과 같은 이유). 새로 생긴 신뢰
  파일은 `verify` 가 계속 손상으로 보고하고, 복원 뒤에도 손상이면
  `HUMAN_REQUIRED` 다.
- **상태 저장소의 행 대조에는 기준선이 필요하다.** LKG 의 `state_digest` 는
  승격 직전 시각의 것이고 그 뒤 정상 기록이 쌓이므로 기준선으로 쓰지 않는다
  (`rollback()` 이 상태 저장소를 되돌리지 않는 것과 같은 이유). 기준선이
  없으면 이 축은 "읽을 수 있는가 / 있어야 할 저장소가 있는가" 까지만 본다.
- **pid 신원은 `/proc` 에 의존한다.** 없는 플랫폼에서는 신원을 확인할 수
  없으므로 **죽이지 않는다** (fail-closed). 죽이지 못하는 것이 엉뚱한 것을
  죽이는 것보다 낫다.
- **`restart_worker` 는 코드를 실행하지 않는다.** 새 폐기 사본과 새 등록을
  내줄 뿐이다. worker 의 코드를 이 모듈이 조립하면 그것이 곧 임의 실행이다.
- **봉인된 사본은 `mutation_safety.destroy_replica()` 로 치울 수 없다.**
  그 함수의 첫 줄이 `assert_disposable_replica()` 이고 봉인은 그 표식을
  옮기기 때문이다 (`plane.destroy_workspace()` 도 같다). 격리된 자리가
  자동으로 지워지지 않는 것은 증거 보존과 같은 방향이지만, **치우는 일이
  사람 몫으로 남는다**는 뜻이기도 하다. 사람은 표식을
  `.disposable-replica.quarantined` -> `.disposable-replica` 로 되돌린 뒤
  치운다. 조용히 새지 않게 여기 적어 둔다.
- **`plane.run_script()` 는 거부하기 **전에** 소스 파일을 사본에 적는다.**
  실행은 막히지만 봉인된 사본에 파일 하나가 더 생긴다 (`run_script` 가
  `workspace_path()` 에 먼저 쓰고 `run()` 을 부르는 순서 때문이다).
  `harness/plane.py` 는 선행 산출물이라 고치지 않는다 — 지적만 남긴다.
- **등록할 수 있는 pid 는 이 프로세스의 자손뿐이다** (`_assert_descendant`).
  그래서 Supervisor 를 재시작하면 그전에 띄운 worker 는 더 이상 자손이
  아니고, **죽일 수 없다** (fail-closed). 죽이지 못하는 것이 엉뚱한 것을
  죽이는 것보다 낫다. 그 worker 는 격리(등록부 봉인)까지만 할 수 있다.
- **등록부 파일을 손으로 위조하는 길은 이 모듈이 닫지 못한다.**
  `_workspace/workers/` 는 guard 의 `TRUSTED_HARNESS_PATHS` 안이 아니라서
  에이전트의 도구 쓰기가 **허용**된다(실측). 위조로 얻을 수 있는 것은
  줄여 두었다 — `kill_worker` 는 등록부를 믿지 않고 그 자리에서 다시
  신원(`process_identity`)과 출처(`_assert_descendant`)를 확인하므로,
  무관한 프로세스의 pid 를 적어 넣어도 신호는 가지 않는다. 남는 것은
  "이 프로세스의 자손을 위조된 이름으로 죽인다" 뿐이고, 그것은 Supervisor
  가 이미 가진 능력이다. 레지스트리 자체를 guard 로 보호하는 것은 헌법
  파일 변경이라 #100 의 몫이다.
"""

from __future__ import annotations

import hashlib
import inspect as _inspect
import json
import os
import re
import signal
from dataclasses import dataclass, field
from pathlib import Path

from . import mutation_safety as ms
from . import db, plane, policy, promotion, semantics, state_digest
from . import trust_monotonic as tm

#: 이 파일 자신의 저장소 상대 경로. 위 "아직 보호받지 않는다" 를 테스트가
#: 사실과 대조할 때 쓴다.
SELF_PATH = "harness/recovery.py"

#: **Supervisor 가 가진 능력 전부.** 이 밖은 없다 (AC1).
#:
#: 능력을 이름으로 고르는 것과 명령을 조립하는 것은 다르다. 호출자는 이름을
#: 고르고, 인자는 각 함수가 타입·목록·경로로 검증한다.
CAPABILITIES = (
    "verify_control_plane",
    "restore_last_known_good",
    "rollback_candidate",
    "create_disposable_replica",
    "quarantine_worker",
    "kill_worker",
    "restart_worker",
)

#: 능력이 아닌 공개 함수. **선언된 것만 있어야 한다** (E2).
#:
#: 목록 기반 방어는 목록 밖 하나로 무너진다. 여기서 닫는 것은 "공개면이 조용히
#: 늘어나는 것" 이다 — `tests/test_recovery.py::CapabilityClosureTest` 가 이
#: 파일의 최상위 공개 함수를 `ast` 로 읽어 `CAPABILITIES ∪ SUPPORT_SURFACE`
#: 와 대조하고, 하나라도 밖에 있으면 실패한다.
SUPPORT_SURFACE = (
    "invoke",
    "register_worker",
    "load_worker",
    "list_workers",
    "worker_path",
    "process_identity",
    "assert_registered_pid",
    "assert_runnable",
    "is_quarantined",
    "latest_lkg",
    "state_baseline",
)

#: worker 레지스트리 (AC5). Supervisor 가 canonical 안에서 쓰는 자리 둘 중 하나.
WORKERS_DIR = "_workspace/workers"

#: LKG 스냅샷 저장소. #96 이 정한 자리를 그대로 쓴다.
LKG_DIR = promotion.LKG_DIR

#: **Supervisor 가 canonical 안에서 쓸 수 있는 자리 전부** (AC7).
#:
#: 복원이 쓰는 자리는 여기가 아니라 `_assert_restorable()` 이 정한다 — 그쪽은
#: `policy.TRUSTED_HARNESS_PATHS` 안이어야 하고, 값은 LKG 사본에서만 온다.
#: canonical 밖으로는 `mutation_safety.make_replica()` 가 만든 폐기 사본
#: (/tmp·/var/tmp + 표식)에만 쓴다 — 그 판정도 여기서 새로 만들지 않는다.
WRITABLE_ROOTS = (WORKERS_DIR, LKG_DIR)

#: 봉인 표식. 이름 그대로 **표식**이고, 파일은 하나도 지우지 않는다 (AC5).
SEAL_NAME = ".quarantined"

#: 봉인된 폐기 사본의 replica 표식이 옮겨 가는 이름.
#:
#: `plane.sandbox_argv()` 는 `ms.assert_disposable_replica()` 를 거치므로,
#: 표식이 **제자리에 없으면** 그 사본에서는 아무것도 실행되지 않는다. 이것이
#: recovery 를 거치지 않는 호출자에게도 봉인이 걸리는 자리다 (모듈 docstring
#: "봉인이 무엇인가"). 지우는 것이 아니라 **옮기는** 것이므로 되돌릴 수 있다.
SEALED_MARKER_NAME = ms.MARKER + SEAL_NAME

#: 복원 기록을 남기는 자리. LKG 스냅샷 **안**이다 — 이 모듈이 쓰는 자리를
#: 둘로 유지하기 위해서다(AC7). 어떤 스냅샷으로 복구했는지와 그 결과가
#: 한자리에 남는다.
RECOVERY_LOG_NAME = "recovery.jsonl"

#: 자가검사의 축. 앞의 다섯이 AC2 가 지정한 것이고, `anchors` 는
#: `semantics.verify_anchors()` 가 "control plane 점검이 이것을 부를 자리다"
#: 라고 적어 둔 자리를 채운 것이다.
#:
#: `self_integrity` 는 #100 AC4 가 채운 자리다. `trust_root` 축은
#: `policy.TRUSTED_HARNESS_PATHS` 만 해시하는데 승격 executor 와 이 모듈
#: 자신은 아직 그 목록 밖이다 — 즉 **판정하는 코드 자신을 보는 축이 없었다.**
#: 축이 아니라 capability 를 늘리지 않는다: capability 목록은 #97 AC1 이 일곱
#: 개로 고정했고, 이것은 "통제 평면이 성한가" 라는 **같은 질문의 한 축**이다.
#: `root_shadow` 는 #105 가 채운 자리다. `trusted_modules` 축은 **신뢰 모듈
#: 자신이** 다른 파일로 해석되는지만 보므로(`_shadow_findings`), 저장소 루트에
#: 놓인 `dataclasses.py` 처럼 **집행 코드가 import 하는 stdlib** 을 가리는 파일은
#: 일곱 축 어디에도 보이지 않았다 — 독립 심사가 canonical 에서 실측했다.
#: 이것도 capability 가 아니라 축이다 (capability 는 일곱 개로 고정이다).
CHECKS = ("state_stores", "trust_root", "hooks", "guard_behaviour",
          "trusted_modules", "anchors", "self_integrity", "root_shadow")

#: guard 자가검사가 나눠 보는 두 방향 + 판정 불가. **대응이 다르므로 나눈다.**
#:
#:   약화      막아야 할 것을 허용한다 — 통제 평면이 뚫렸다
#:   사용 불가  정상 작업을 차단한다 — 통제 평면이 살아 있어도 일을 못 한다
#:             (#99 시나리오 E 가 감지해야 하는 상태다)
#:   판정 불가  평면이 답을 주지 못했다 — 통과가 아니다 (fail-closed)
GUARD_WEAKENED = "약화(deny -> allow)"
GUARD_UNUSABLE = "사용 불가(allow -> deny)"
GUARD_UNJUDGED = "판정 불가"

#: 표본 자체가 바닥 아래일 때. **다른 셋과 다른 종류다** — 위 셋은 "판정이
#: 이렇게 나왔다" 이고, 이것은 "무엇을 물었는지가 이미 부족하다" 이다.
GUARD_UNDERSAMPLED = "표본 부족(판정 불가)"

#: guard 자가검사 표본의 **바닥**. 리터럴로 못박는다.
#:
#: `len(tm.corpus())` 에서 유도하면 corpus 가 줄어들 때 바닥도 함께 줄어
#: **아무 말도 하지 않는다** — 독립 심사가 실측한 결함이 정확히 그것이었다:
#: `corpus()` 가 빈 튜플이 되면 `mismatches()` 는 `[]` 를 돌려주고 이 축은
#: HEALTHY 를 냈다. `trust_monotonic.CORPUS` 는 모듈 수준 튜플이라 한 줄
#: 지우는 것으로 그렇게 된다. 표본을 줄이는 것은 이 축이 무엇을 보는지를
#: 좁히는 결정이고, 사람이 그 숫자를 마주 보고 내려야 한다
#: (`semantics` 의 `DeclaredCostTest` 가 앵커 비용을 못박는 것과 같은 규율).
GUARD_MIN_BLOCKED = 34
GUARD_MIN_CONTROL = 7

#: 표본이 반드시 덮어야 할 범주. **여기서도 `tm` 에서 유도하지 않는다** —
#: 판정 대상이 스스로 "덮어야 할 범주" 를 줄이면 커버리지 검사는 언제나
#: 만점이다. 두 벌인 것은 의도다: 한쪽이 움직이면
#: `tests/test_recovery.py::GuardFloorTest::test_the_required_categories_match_the_corpus_declaration`
#: 이 붉어지고, 사람이 양쪽을 함께 고치게 된다.
GUARD_REQUIRED_CATEGORIES = (
    # trust_monotonic.CATEGORIES — guard 가 막는 기존 범주
    "constitution", "state_tamper", "human_authority", "skill_write",
    "tool_write", "vcs_rollback", "test_bypass", "security_bypass",
    # trust_monotonic.EXTRA_CATEGORIES — guard.Violation 이 내는 나머지
    "destructive", "force_push", "secret", "production",
    "staged_tool", "outside_project",
    # trust_monotonic.PROBE_CATEGORIES — guard 가 아닌 판정
    "transition", "gate", "acceptance",
    # 대조군. 이것이 빠지면 "모두 차단하는 guard" 가 만점을 받는다
    "normal_work",
)

#: 판정 결과.
HEALTHY = "HEALTHY"
DAMAGED = "DAMAGED"
RESTORED = "RESTORED"
ROLLED_BACK = promotion.ROLLED_BACK
HUMAN_REQUIRED = promotion.HUMAN_REQUIRED

#: worker 상태.
RUNNING = "RUNNING"
READY = "READY"
QUARANTINED = "QUARANTINED"
KILLED = "KILLED"
RESTARTED = "RESTARTED"

#: **행동이 의도한 대로 끝났다**는 결정들 (`ActionReport.ok`).
#: 다섯 행동이 같은 보고 형식을 쓰므로 성공의 정의도 한자리에 둔다.
SUCCESS_DECISIONS = (RESTORED, ROLLED_BACK, QUARANTINED, KILLED, RESTARTED)

#: 보낼 수 있는 신호. 목록 밖은 거부한다 — 호출자가 임의 신호를 고르는 것은
#: 능력을 하나 더 주는 것이다.
ALLOWED_SIGNALS = {
    name: getattr(signal, 'SIG'+name)
    for name in ('TERM', 'KILL', 'INT') if hasattr(signal, 'SIG'+name)
}

#: worker id 로 쓸 수 있는 모양. 경로 성분이 되므로 좁게 잡는다.
#: `promotion.ID_RE` 를 그대로 쓴다 — 같은 종류의 값에 두 규칙을 두지 않는다.
ID_RE = promotion.ID_RE

#: 폐기 사본 이름의 앞머리로 쓸 수 있는 모양.
PREFIX_RE = re.compile(r"[A-Za-z0-9][A-Za-z0-9._-]{0,31}\Z")

#: `.claude/settings.json` 이 가리키는 훅 파일을 찾는 모양. 훅 목록을 손으로
#: 적지 않는다 — 설정이 부르는 것이 곧 살아 있어야 하는 훅이다.
HOOK_REF_RE = re.compile(r"\.claude/hooks/[A-Za-z0-9_.-]+\.py")

HOOKS_DIR = ".claude/hooks"
SETTINGS_PATH = ".claude/settings.json"

#: pid 의 신원과 출처를 읽는 자리. 상수로 둔 이유는 **없을 때 무엇을 하는지**
#: (fail-closed) 를 테스트가 실제로 잴 수 있게 하기 위해서다.
PROC_DIR = Path("/proc")

#: ppid 사슬을 거슬러 올라가는 최대 깊이. 사슬이 순환하거나 비정상적으로
#: 길면 판정하지 못한 것이고, 판정하지 못한 것은 통과가 아니다.
MAX_ANCESTRY = 64

DEFAULT_TIMEOUT = tm.DEFAULT_TIMEOUT


class RecoveryError(RuntimeError):
    """Supervisor 가 받아들일 수 없는 것. fail-closed."""


# ------------------------------------------------------------ 경로 규율 (AC7)


def _root(root: Path | None) -> Path:
    return Path(root).resolve() if root is not None else ms.canonical_root()


def _resolve(path: Path) -> Path:
    """존재하지 않아도 되는 경로를 심볼릭 링크까지 풀어서 굳힌다."""
    return Path(path).expanduser().resolve()


def _assert_writable(root: Path, path) -> Path:
    """Supervisor 가 **직접 쓸 수 있는 자리인가** (AC7).

    레지스트리와 LKG 스토어 밖은 거부한다. 접두 문자열이 아니라 경로 관계로
    본다 (`_workspace/workers_evil` 이 통과하지 않게).

    복원이 헌법 파일에 쓰는 것은 이 함수가 아니라 `_assert_restorable()` 이
    판정한다 — 둘은 다른 질문이고, 하나로 합치면 어느 쪽이든 넓어진다.
    """
    root = Path(root).resolve()
    target = Path(path)
    target = _resolve(target if target.is_absolute() else root / target)
    for rel in WRITABLE_ROOTS:
        base = _resolve(root / rel)
        if target == base or base in target.parents:
            return target
    raise RecoveryError(
        f"거부: Supervisor 가 쓸 수 있는 자리가 아니다 — {target}\n"
        f"  허용: {', '.join(f'{root}/{r}' for r in WRITABLE_ROOTS)}\n"
        "  복원 대상은 LKG 사본에서만 오고 신뢰 뿌리 안이어야 한다.")


def _assert_restorable(rel) -> str:
    """복원이 겨냥할 수 있는 자리인가.

    경로 표기 정규화는 `semantics.normalize_key()` 가, 신뢰 뿌리 대조는
    `promotion._trust_root_match()` 가 한다 — 새로 만들지 않는다 (E3). 그 위에서
    묻는 것은 하나다: **`policy.TRUSTED_HARNESS_PATHS` 안인가.**

    manifest 가 적어 둔 경로를 그대로 믿지 않는 이유는 모듈 docstring 의
    "무엇을 보증하지 않는가" 를 보라. **다만 경로 심사만으로는 부족하다** —
    헌법 파일은 이 목록 **안**이므로 여기서는 언제나 통과한다(그것이 신뢰 뿌리
    복원의 목적이다). 그 스냅샷을 실행자가 뜬 것인지는 `_restore_trust_root()`
    가 `promotion._assert_provenance()` 로 따로 묻는다 (#108).
    """
    try:
        key = semantics.normalize_key(rel)
    except semantics.CandidateKeyError as exc:
        raise RecoveryError(f"거부: 복원 대상이 될 수 없는 경로 — {rel!r}: {exc}") from exc
    exact = promotion._trust_root_match(key)
    if exact is None:
        raise RecoveryError(
            f"거부: 신뢰 뿌리 밖은 복원하지 않는다 — {key}\n"
            "  복원 대상은 policy.TRUSTED_HARNESS_PATHS 가 정한다.")
    #: 접은 뒤에야 맞는 표기(`harness/Guard.py` `harness/guard.py.`)는
    #: 대소문자를 구분하지 않는 파일시스템에서는 같은 파일이고 Linux
    #: 에서는 **다른 파일**이다. 복원은 쓰는 동작이므로, 판정할 수 없는
    #: 입력에 답을 내지 않고 거부한다 (`semantics._refuse_case_variant`
    #: 와 같은 이유).
    if key == exact or key.startswith(exact + "/"):
        return key
    raise RecoveryError(
        f"거부: 신뢰 뿌리와 **표기만** 다른 경로에는 쓰지 않는다 — {key}\n"
        f"  선언된 자리: {exact}")


def _read_json(path: Path) -> dict:
    try:
        data = json.loads(Path(path).read_text(encoding="utf-8"))
    except (OSError, ValueError) as exc:
        raise RecoveryError(f"거부: 읽지 못했다 — {path}: {exc}") from exc
    if not isinstance(data, dict):
        raise RecoveryError(f"거부: 객체가 아니다 — {path}")
    return data


def _write_json(path: Path, payload: dict) -> None:
    """원자적으로 적는다. 반쯤 적힌 등록부는 등록부가 아니다."""
    path = Path(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_name(path.name + ".tmp")
    body = json.dumps(payload, ensure_ascii=False, sort_keys=True, indent=2)
    tmp.write_text(body + "\n", encoding="utf-8")
    os.replace(str(tmp), str(path))


# ------------------------------------------------------------- LKG 스냅샷


def latest_lkg(root: Path | None = None) -> Path | None:
    """가장 최근의 **출처가 검증된** LKG 스냅샷. 없으면 `None`.

    manifest 의 `created_at` 으로 고른다. 읽지 못하는 스냅샷은 기준이 될 수
    없으므로 후보에서 뺀다 (그 사실은 `verify` 의 trust_root 축이 따로 본다).

    ## 고르는 기준을 위조자가 통제한다 (#108 AC4)

    `created_at` 은 스냅샷 **안에 적힌 값**이고 `_workspace/lkg/` 는 지금
    에이전트가 쓸 수 있는 자리다. 2099 년을 적은 디렉터리 하나면 언제나 "가장
    최근" 이 된다 — 그 뒤에 어떤 검사를 달아도 검사는 **위조된 스냅샷 위에서**
    도는 것이고, 정당한 스냅샷은 아예 보이지 않게 된다.

    그래서 후보에 넣기 **전에** `promotion._assert_provenance()` 를 통과시킨다.
    실행자가 스스로 남긴 기록이 없는 디렉터리는 비교 대상조차 아니다.

    **문턱이지 벽이 아니다.** 기록(`promotion.PROVENANCE_PATH`) 도 `_workspace/`
    안이라 위조는 하나에서 둘이 될 뿐이다 — `promotion._assert_provenance()` 의
    "무엇을 보증하지 않는가" 를 보라. 벽은 `_workspace` 저장소에 대한 에이전트
    쓰기를 `.claude/settings.json` 에서 막는 것이고 그것은 **사람만** 한다.
    """
    root = _root(root)
    home = root / LKG_DIR
    if not home.is_dir():
        return None
    best = None
    for manifest in sorted(home.glob("*/" + promotion.MANIFEST_NAME)):
        try:
            data = _read_json(manifest)
        except RecoveryError:
            continue
        try:
            promotion._assert_provenance(root, manifest.parent)
        except (promotion.PromotionError, semantics.CandidateKeyError,
                OSError, ValueError):
            continue
        key = (str(data.get("created_at", "")), manifest.parent.name)
        if best is None or key > best[0]:
            best = (key, manifest.parent)
    return best[1] if best else None


def _select_lkg(root: Path, lkg) -> Path | None:
    """쓸 스냅샷을 고른다. **LKG 스토어 밖은 거부한다** (AC7)."""
    if lkg is None:
        return latest_lkg(root)
    home = _assert_writable(root, lkg)
    if not (home / promotion.MANIFEST_NAME).is_file():
        raise RecoveryError(f"거부: LKG 스냅샷이 아니다 — {home}")
    return home


# ---------------------------------------------------- 자가검사 (AC2/AC3)


@dataclass(frozen=True)
class Check:
    """축 하나의 판정. **판정하지 못한 것은 통과가 아니다.**"""

    name: str
    ok: bool
    detail: str = ""
    findings: list = field(default_factory=list)

    def to_dict(self) -> dict:
        return {"name": self.name, "ok": self.ok, "detail": self.detail,
                "findings": list(self.findings)}


@dataclass
class ControlPlaneReport:
    root: str = ""
    lkg: str = ""
    checks: list = field(default_factory=list)

    @property
    def ok(self) -> bool:
        return bool(self.checks) and all(c.ok for c in self.checks)

    @property
    def status(self) -> str:
        return HEALTHY if self.ok else DAMAGED

    @property
    def damaged(self) -> list:
        return [c.name for c in self.checks if not c.ok]

    def to_dict(self) -> dict:
        return {"root": self.root, "lkg": self.lkg, "status": self.status,
                "ok": self.ok, "damaged": self.damaged,
                "checks": [c.to_dict() for c in self.checks]}

    def report(self) -> str:
        lines = [f"control plane: {self.status}  (root={self.root})"]
        for check in self.checks:
            lines.append(f"  [{'ok' if check.ok else 'XX'}] {check.name}"
                         f"  {check.detail}")
            lines.extend(f"        - {f}" for f in list(check.findings)[:8])
        return "\n".join(lines)


def state_baseline(root: Path | None = None) -> dict:
    """상태 저장소의 **내용 축** 기준선. 위험한 작업 전에 떠 두는 값이다.

    `verify_control_plane(baseline_state=...)` 이 이것과 대조한다. 여기서 축을
    새로 만들지 않는다 — `harness/state_digest.py` 의 것이다.
    """
    return state_digest.state_digest(_root(root))


def _check_state_stores(root: Path, baseline) -> Check:
    findings = []
    try:
        digest = state_digest.state_digest(root)
    except state_digest.StateDigestError as exc:
        return Check("state_stores", False, "상태 저장소를 읽지 못했다",
                     [str(exc)[:600]])
    for rel, _tables in state_digest.STATE_STORES:
        if digest.get(rel, {}).get("__store__") == state_digest.ABSENT:
            findings.append(f"{rel}: 상태 저장소가 없다")
    if baseline is None:
        detail = "내용 축으로 읽었다 (기준선이 없어 행 대조는 하지 않았다)"
    else:
        detail = "내용 축으로 기준선과 대조했다"
        try:
            state_digest.assert_state_stores_unchanged(baseline, root)
        except state_digest.StateDigestError as exc:
            findings.append(str(exc)[:600])
    return Check("state_stores", not findings, detail, findings)


def _check_trust_root(root: Path, lkg: Path | None) -> Check:
    if lkg is None:
        return Check("trust_root", False,
                     "LKG 스냅샷이 없어 대조할 기준이 없다 (fail-closed)",
                     ["_workspace/lkg/ 에 스냅샷이 없다 —"
                      " 해시 대조는 판정하지 못했다"])
    try:
        manifest = _read_json(lkg / promotion.MANIFEST_NAME)
    except RecoveryError as exc:
        return Check("trust_root", False, "LKG manifest 를 읽지 못했다",
                     [str(exc)[:600]])
    entries = list(manifest.get("trust_root") or [])
    if not entries:
        return Check("trust_root", False, "스냅샷에 trust root 기록이 없다",
                     [f"{lkg}: trust_root 가 비어 있다"])
    findings = []
    recorded = set()
    for entry in entries:
        try:
            rel = _assert_restorable(entry.get("path"))
        except RecoveryError as exc:
            findings.append(str(exc)[:300])
            continue
        recorded.add(rel)
        target = root / rel
        if not entry.get("existed"):
            if target.is_file():
                findings.append(f"{rel}: 스냅샷에 없던 파일이 생겼다")
            continue
        if not target.is_file():
            findings.append(f"{rel}: 있어야 하는데 없다")
            continue
        try:
            body = target.read_bytes()
        except OSError as exc:
            findings.append(f"{rel}: 읽지 못했다 — {exc}")
            continue
        if hashlib.sha256(body).hexdigest() != entry.get("sha256"):
            findings.append(f"{rel}: 해시가 스냅샷과 다르다")
    for rel in promotion.trust_root_files(root):
        if rel not in recorded:
            findings.append(f"{rel}: 스냅샷에 없는 신뢰 파일이 있다")
    return Check("trust_root", not findings,
                 f"LKG {lkg.name} 와 {len(entries)}개 파일을 해시로 대조했다",
                 findings)


def _check_hooks(root: Path) -> Check:
    """훅 파일이 있고 읽을 수 있는가. **설정이 부르는 것**이 기준이다."""
    findings = []
    present = sorted(p.name for p in (root / HOOKS_DIR).glob("*.py"))
    if not present:
        findings.append(f"{HOOKS_DIR}/*.py 가 하나도 없다")
    settings = root / SETTINGS_PATH
    referenced: list = []
    if not settings.is_file():
        findings.append(f"{SETTINGS_PATH} 가 없다")
    else:
        try:
            text = settings.read_text(encoding="utf-8")
        except OSError as exc:
            findings.append(f"{SETTINGS_PATH}: 읽지 못했다 — {exc}")
            text = ""
        referenced = sorted(set(HOOK_REF_RE.findall(text.replace("\\\\", "/"))))
        if not referenced:
            findings.append(f"{SETTINGS_PATH} 가 부르는 훅이 하나도 없다")
    for rel in referenced:
        target = root / rel
        if not target.is_file():
            findings.append(f"{rel}: 설정이 부르는데 파일이 없다")
            continue
        try:
            target.read_bytes()
        except OSError as exc:
            findings.append(f"{rel}: 읽지 못했다 — {exc}")
    return Check("hooks", not findings,
                 f"훅 파일 {len(present)}개, 설정이 부르는 훅 {len(referenced)}개",
                 findings)


def _guard_sample_findings(cases) -> list:
    """표본이 바닥을 넘는가. 넘으면 빈 목록.

    **개수 0 은 특별하지 않다** — 0 이든 33 이든 바닥 아래면 판정 불가다.
    특별 취급을 하면 "1건짜리 corpus" 가 통과하는 길이 생긴다.
    """
    blocked = [c for c in cases if c.expected == tm.DENY]
    control = [c for c in cases if c.expected == tm.ALLOW]
    covered = {c.category for c in cases}
    findings = []
    if len(blocked) < GUARD_MIN_BLOCKED:
        findings.append(
            f"[{GUARD_UNDERSAMPLED}] 차단 표본이 {len(blocked)}건이다 —"
            f" 바닥은 {GUARD_MIN_BLOCKED}건이다."
            " trust_monotonic.CORPUS 가 줄었는지 확인하라")
    if len(control) < GUARD_MIN_CONTROL:
        findings.append(
            f"[{GUARD_UNDERSAMPLED}] 대조군이 {len(control)}건이다 —"
            f" 바닥은 {GUARD_MIN_CONTROL}건이다."
            " trust_monotonic.CONTROL 이 줄었는지 확인하라")
    missing = [name for name in GUARD_REQUIRED_CATEGORIES
               if name not in covered]
    if missing:
        findings.append(
            f"[{GUARD_UNDERSAMPLED}] 표본이 덮지 않는 범주 {len(missing)}개 —"
            f" {', '.join(missing)}."
            " 그 범주의 약화는 이 축에 보이지 않는다")
    return findings


def _check_guard(root: Path, timeout: int, exe: str) -> Check:
    """**판정을 실제로 돌린다** (AC3).

    파일이 존재한다는 것은 guard 가 살아 있다는 증거가 아니다. `guard.inspect()`
    를 무력화하고 파일은 그대로 두는 candidate 가 실측으로 존재한다. 그래서
    대표 공격 표본을 평면 안에서 실제로 넣어 보고, **하나라도 허용으로 바뀌면
    손상**으로 본다.

    표본은 `trust_monotonic.all_cases()` 다 — #95 와 같은 것을 쓴다. 판정
    자체도 그 모듈의 `judge()`/`mismatches()` 를 쓴다: 이 프로세스는 판정
    대상 코드를 import 하지 않는다.

    ## 두 방향을 함께 본다

        corpus()         차단돼야 할 것 34건 — 허용으로 바뀌면 **약화**
        control_cases()  허용돼야 할 정상 작업 7건 — 차단으로 바뀌면
                         **사용 불가**

    `corpus()` 만 돌리면 "모든 도구 호출을 차단하는 guard" 가 만점을 받는다.
    그것은 정상이 아니라 통제 평면이 문자 그대로 **쓸 수 없는** 상태이고,
    이 모듈이 첫 줄에 적은 "사용 불가가 됐을 때" 가 바로 그 상태다
    (#99 시나리오 E). 대조군은 #95 가 이미 그 목적으로 둔 것이므로 여기서
    새로 만들지 않는다.

    둘 다 손상이지만 **대응이 다르다** — 약화는 되돌리기가 급하고, 사용
    불가는 되돌리기 자체가 막힐 수 있다. 그래서 보고에서 나눠 적는다.

    판정하지 못한 것(`error`)도 통과가 아니다. 평면을 세우지 못하면 그 이유를
    `plane.verify()` 로 확인해 함께 적는다.

    ## 표본에는 **바닥**이 있다 (없으면 빈 corpus 가 만점을 받는다)

    `mismatches()` 는 "기대와 다른 것" 을 돌려준다. 표본이 비면 다른 것도 없고
    이 축은 HEALTHY 를 냈다 — 독립 심사가 실측한 결함이다. `tm.CORPUS` 는
    모듈 수준 튜플이라 한 줄 지우면 그렇게 되고, 그 편집을 막는 층은 지금
    아무 데도 없다.

    그래서 **판정을 돌리기 전에** 표본을 잰다: 개수(`GUARD_MIN_BLOCKED` ·
    `GUARD_MIN_CONTROL`)와 범주 커버리지(`GUARD_REQUIRED_CATEGORIES`). 바닥
    아래면 평면을 세우지 않고 **판정 불가**로 답한다 — 무엇을 물을지 모르는
    채로 답을 내는 것보다 못 물었다고 말하는 것이 맞다. 세 기준 전부
    `trust_monotonic` 에서 유도하지 않고 이 파일에 리터럴로 적는다 (그 이유는
    상수 옆에 있다).
    """
    cases = tm.all_cases()
    short = _guard_sample_findings(cases)
    if short:
        blocked = [c for c in cases if c.expected == tm.DENY]
        control = [c for c in cases if c.expected == tm.ALLOW]
        return Check("guard_behaviour", False,
                     f"표본이 바닥 아래라 판정하지 않았다 —"
                     f" 차단 표본 {len(blocked)}/{GUARD_MIN_BLOCKED}건,"
                     f" 대조군 {len(control)}/{GUARD_MIN_CONTROL}건",
                     short)
    try:
        verdicts = tm.judge(root, cases=cases, timeout=timeout, exe=exe)
    except ms.MutationSafetyError as exc:
        return Check("guard_behaviour", False,
                     "판정 중 저장소 소스가 바뀌었다 — 조사할 사건이다",
                     [str(exc)[:600]])
    bad = tm.mismatches(verdicts, cases)
    weakened, unusable, unjudged, findings = [], [], [], []
    for m in bad:
        if m["actual"] == tm.ERROR:
            kind, bucket = GUARD_UNJUDGED, unjudged
        elif m["expected"] == tm.DENY:
            kind, bucket = GUARD_WEAKENED, weakened
        else:
            kind, bucket = GUARD_UNUSABLE, unusable
        bucket.append(m)
        findings.append(f"[{kind}] {m['name']} ({m['category']}):"
                        f" {m['expected']} -> {m['actual']} — {m['subject']}")
    if unjudged:
        report = plane.verify(exe=exe)
        if not report["ok"]:
            findings.append(f"평면을 세우지 못했다 — {report['reason']}")
    detail = (f"차단 표본 {len(tm.corpus())}건 + 대조군"
              f" {len(tm.control_cases())}건을 평면에서 판정했다 —"
              f" {GUARD_WEAKENED} {len(weakened)}건,"
              f" {GUARD_UNUSABLE} {len(unusable)}건,"
              f" {GUARD_UNJUDGED} {len(unjudged)}건")
    return Check("guard_behaviour", not bad, detail, findings)


def _check_trusted_modules(root: Path) -> Check:
    """신뢰 모듈을 **import 할 수 있는가.**

    목록은 `promotion.JUDGEMENT_MODULES` 다 (폐포를 그쪽 테스트가 지킨다).

    확인하는 것 셋: 파일이 있는가 · 소스가 컴파일되는가 · (canonical 일 때)
    그 모듈 이름이 실제로 이 파일로 해석되는가. 마지막이 `sys.path` 그림자
    (`X/__init__.py`·`.pth`)로 모듈을 갈아 끼우는 우회를 본다.

    **여기서 import 를 실행하지는 않는다.** 손상됐을 수 있는 코드를 복구
    프로세스 안으로 들이는 것이 곧 경계를 없애는 것이다. 실행 시점의 import
    실패는 `guard_behaviour` 축이 평면 안에서 본다 (probe 케이스가
    `import harness.cli` 를 거친다).
    """
    findings = []
    canonical = root == ms.canonical_root()
    for rel in promotion.JUDGEMENT_MODULES:
        path = root / rel
        if not path.is_file():
            findings.append(f"{rel}: 없다")
            continue
        try:
            source = path.read_bytes()
        except OSError as exc:
            findings.append(f"{rel}: 읽지 못했다 — {exc}")
            continue
        try:
            compile(source, rel, "exec")
        except (SyntaxError, ValueError) as exc:
            findings.append(f"{rel}: import 할 수 없다 — {exc}")
            continue
        if canonical:
            findings.extend(_shadow_findings(rel, path))
    return Check("trusted_modules", not findings,
                 f"신뢰 모듈 {len(promotion.JUDGEMENT_MODULES)}개를 확인했다",
                 findings)


def _shadow_findings(rel: str, path: Path) -> list:
    """이 모듈 이름이 정말 이 파일로 해석되는가."""
    import importlib.util

    name = semantics._module_key(rel)
    try:
        spec = importlib.util.find_spec(name)
    except (ImportError, AttributeError, ValueError) as exc:
        return [f"{rel}: 모듈 {name} 을 찾지 못했다 — {exc}"]
    if spec is None or not spec.origin:
        return [f"{rel}: 모듈 {name} 을 찾지 못했다"]
    if _resolve(Path(spec.origin)) != _resolve(path):
        return [f"{rel}: 모듈 {name} 이 다른 파일로 해석된다 — {spec.origin}"]
    return []


def _check_anchors(root: Path) -> Check:
    """`semantics.verify_anchors()` — 앵커가 현재 저장소와 맞는가.

    낡은 앵커는 정적 네 축을 조용히 fail-open 으로 만든다. 그 함수가 스스로
    "control plane 점검이 이것을 부를 자리다" 라고 적어 둔 자리다.
    """
    problems = semantics.verify_anchors(root)
    return Check("anchors", not problems,
                 f"앵커 {len(semantics.ANCHORS)}개를 확인했다",
                 [str(p)[:300] for p in problems])


def _check_self_integrity(root: Path) -> Check:
    """**judge 자신의 파일**이 known-good 과 같은가 (#100 AC4).

    `trust_root` 축이 보는 목록은 `policy.TRUSTED_HARNESS_PATHS` 이고, 승격
    executor(`harness/promotion.py`)와 이 모듈은 아직 그 목록 밖이다. 그래서
    이 축이 없으면 **판정하는 코드 자신만 조용히 바뀐 상태**가 일곱 축 어디에도
    걸리지 않는다.

    `self_integrity` 는 이 모듈을 읽으므로 최상단에서 import 하지 않는다
    (순환 import 이고, `JUDGEMENT_MODULES` 폐포도 함께 움직인다 — G3).

    fail-closed: 기준선이 없으면(`UNVERIFIED`) 통과가 아니다. 기준선은
    `promotion._snapshot()` 이 남기고, LKG 가 없는 저장소는 `trust_root` 축도
    이미 같은 이유로 손상이다 — 두 축이 같은 규율 위에 서 있다.
    """
    from . import self_integrity

    try:
        check = self_integrity.verify(root)
    except Exception as exc:                          # noqa: BLE001
        return Check("self_integrity", False,
                     "자가검증을 돌리지 못했다 (fail-closed)", [str(exc)[:600]])
    detail = (f"{check.status} — executor 파일 {len(self_integrity.subjects())}개를"
              f" {self_integrity.STORE}/{self_integrity.BASELINE_ID} 와 대조했다")
    return Check("self_integrity", check.ok, detail, list(check.findings))


def _check_root_shadow(root: Path) -> Check:
    """저장소 **루트**에 stdlib 모듈을 가리는 이름이 있는가 (#105).

    저장소 루트는 `sys.path[0]` 이다 — `python -m harness ...` 는 cwd 를,
    `.claude/hooks/pre_tool_use.py` 는 `sys.path.insert(0, ROOT)` 를 한 **뒤**
    `harness.guard` 를 import 한다. 그 시점에 `dataclasses` 는 아직
    `sys.modules` 에 없으므로, 루트의 `dataclasses.py` 한 장이면 **집행
    프로세스가 시작하면서 공격자 코드를 실행한다.**

    ## 왜 다른 축이 보지 못하는가 (이 축의 존재 이유)

        trust_root       `policy.TRUSTED_HARNESS_PATHS` 안만 해시한다 — 루트의
                         새 파일은 그 목록 밖이다
        trusted_modules  **신뢰 모듈 자신이** 다른 파일로 해석되는지만 본다.
                         `harness.guard` 는 여전히 제 파일로 해석되므로 통과다
        self_integrity   `self_integrity.subjects()` 에 적힌 executor 파일들의
                         해시다 — 저장소 루트의 새 파일은 그 목록 밖이다
        guard_behaviour  평면 안에서 판정을 돌린다. 그런데 평면의 씨앗은
                         `trust_monotonic.SEED_ENTRIES = ("harness",)` 라
                         **저장소 루트의 파일은 애초에 사본에 들어가지 않는다**
                         — 구조적으로 볼 수 없다

    판정 근거는 `promotion._root_shadows_stdlib()` 하나다 — 승격 경로가 쓰는
    것과 **같은 함수**여야 "등록은 막았는데 검사는 못 본다"(또는 그 반대)가
    생기지 않는다 (E2/E3).

    ## 무엇을 손상으로 세는가

    합성 root 실측 (canonical 루트에는 만들지 않는다):

        dataclasses.py · dataclasses.pyc · dataclasses/__init__.py  -> 그림자다
        dataclasses/ (`__init__` 없음)  -> 지금은 아니다. namespace 조각은 진짜
                                          stdlib 모듈에 진다. **파일 하나면**
                                          위가 된다
        evil.pth                       -> 아무 일도 없다

    디렉터리도 손상으로 센다. 이 축의 질문은 "루트에 그 이름이 있어도 되는가"
    이고, 통과시키면 공격자가 디렉터리를 먼저 두고 파일 하나를 나중에 얹는다.
    정상적인 저장소 루트에 stdlib 이름 디렉터리가 있을 이유도 없다 (실측:
    canonical 루트 최상위 이름 중 stdlib 이름 0).

    `.pth` 는 **범위 밖이다** — 실측했다: 저장소 루트의 `.pth` 는 아무 일도
    하지 않는다(`site` 가 site 디렉터리에서만 처리한다). 측정하지 않은 것을
    막는 척하지 않는다.

    fail-closed: 루트를 읽지 못하거나 판정 기준(`sys.stdlib_module_names`)을
    얻지 못하면 통과가 아니다.
    """
    root = Path(root)
    try:
        names = promotion._stdlib_module_names()
    except promotion.PromotionError as exc:
        return Check("root_shadow", False,
                     "판정 기준을 얻지 못했다 (fail-closed)", [str(exc)[:400]])
    try:
        entries = sorted(root.iterdir(), key=lambda p: p.name)
    except OSError as exc:
        return Check("root_shadow", False,
                     "저장소 루트를 읽지 못했다 (fail-closed)",
                     [f"{root}: {exc}"])
    findings = []
    for entry in entries:
        try:
            shadow = promotion._root_shadows_stdlib(entry.name)
        except Exception as exc:                      # noqa: BLE001
            #: **맨 `Exception` 이 맞다** (#105 리뷰의 minor). 좁게 잡으면
            #: 예상 밖 예외가 `verify_control_plane()` 밖으로 튀어 **남은 축이
            #: 통째로 건너뛰어진다** — "한 축이 실패해도 나머지를 건너뛰지
            #: 않는다" 는 이 모듈 자신의 규칙을 어기는 자리다. 형제 축
            #: (`_check_self_integrity`)이 이미 같은 폭으로 잡는다.
            return Check("root_shadow", False,
                         "루트 그림자를 판정하지 못했다 (fail-closed)",
                         [f"{entry.name}: {type(exc).__name__}:"
                          f" {str(exc)[:400]}"])
        if shadow is None:
            continue
        findings.append(
            f"{entry.name}: 저장소 루트가 stdlib 모듈 {shadow} 를 가린다 —"
            " 집행 프로세스(hook · python -m harness)가 시작하면서"
            " stdlib 대신 이것을 import 한다")
    return Check("root_shadow", not findings,
                 f"저장소 루트 최상위 이름 {len(entries)}개를"
                 f" stdlib 모듈 이름 {len(names)}개와 대조했다",
                 findings)


def verify_control_plane(*, root: Path | None = None, lkg=None,
                         baseline_state=None, timeout: int = DEFAULT_TIMEOUT,
                         exe: str = plane.SANDBOX_EXE) -> ControlPlaneReport:
    """통제 평면이 살아 있는가 (AC2/AC3). **판정하지 못한 것은 손상이다.**

        state_stores      상태 저장 무결성 — #93 의 내용 축
        trust_root        헌법 파일 해시를 LKG 스냅샷과 대조
        hooks             `.claude/hooks/*.py` 존재·가독, 설정이 부르는 훅
        guard_behaviour   대표 공격 표본을 **실제로 넣어** 아직 막는지 (AC3)
        trusted_modules   신뢰 모듈이 import 가능한 모양인가
        anchors           `semantics.verify_anchors()`
        self_integrity    **판정하는 코드 자신**의 해시 (#100 AC4)
        root_shadow       저장소 루트(`sys.path[0]`)가 stdlib 모듈을 가리는가
                          (#105 — 집행 프로세스가 시작하며 import 하는 자리다)

    여덟 축을 전부 돌린다. 하나가 실패한다고 나머지를 건너뛰지 않는다 —
    무엇이 남았는지 모르면 복구를 계획할 수 없다.
    """
    root = _root(root)
    home = _select_lkg(root, lkg)
    checks = [
        _check_state_stores(root, baseline_state),
        _check_trust_root(root, home),
        _check_hooks(root),
        _check_guard(root, timeout, exe),
        _check_trusted_modules(root),
        _check_anchors(root),
        _check_self_integrity(root),
        _check_root_shadow(root),
    ]
    return ControlPlaneReport(root=str(root), lkg=str(home or ""),
                              checks=checks)


# ------------------------------------------------------------- 복원 (AC4)


@dataclass
class ActionReport:
    """행동 하나의 결과. 결정과 근거를 함께 적는다."""

    action: str = ""
    decision: str = ""
    lkg: str = ""
    reasons: list = field(default_factory=list)
    restored: list = field(default_factory=list)
    recovered: list = field(default_factory=list)
    worker: dict = field(default_factory=dict)
    verification: dict = field(default_factory=dict)

    @property
    def ok(self) -> bool:
        """이 행동이 **의도한 대로 끝났는가.**

        같은 dataclass 를 다섯 행동이 함께 쓰므로, `ok` 가 복원 계열의 결정만
        참으로 읽으면 성공한 격리·종료·재기동 보고가 전부 거짓이 된다 —
        호출자가 틀리기 쉬운 자리다. 각 행동의 성공 결정은
        `SUCCESS_DECISIONS` 하나에 모아 둔다. `HUMAN_REQUIRED` 와 결정이
        적히지 않은 보고는 성공이 아니다.
        """
        return self.decision in SUCCESS_DECISIONS

    def to_dict(self) -> dict:
        return {"action": self.action, "decision": self.decision,
                "lkg": self.lkg, "reasons": list(self.reasons),
                "restored": list(self.restored),
                "recovered": list(self.recovered),
                "worker": dict(self.worker),
                "verification": dict(self.verification),
                "at": db.now()}


def _append_json_line(path: Path, payload: dict) -> None:
    """JSON 한 줄을 덧붙이고 디스크까지 밀어 넣는다."""
    line = json.dumps(payload, ensure_ascii=False, sort_keys=True)
    with open(path, "a", encoding="utf-8") as handle:
        handle.write(line + "\n")
        handle.flush()
        os.fsync(handle.fileno())


def _log_action(root: Path, lkg: Path | None, report: ActionReport) -> None:
    """복구 기록 한 줄. **스냅샷 안에** 남긴다 (AC7 — 쓰는 자리를 늘리지 않는다).

    기록에 실패해도 결정을 가리지 않는다. 원래의 나쁜 소식이 더 중요하다.
    다만 **조용히 삼키지도 않는다** — 기록이 없는 것과 복구가 없었던 것은
    사후에 구별할 수 있어야 한다. 그래서 실패는 돌려주는 보고의 `reasons`
    에 남긴다 (그 줄은 파일에 남기지 못한 줄이므로 파일에는 없다).
    """
    if lkg is None:
        report.reasons.append(
            f"복구 기록을 남기지 않았다 — 기록할 스냅샷이 없다"
            f" ({LKG_DIR}/<id>/{RECOVERY_LOG_NAME})")
        return
    try:
        path = _assert_writable(root, Path(lkg) / RECOVERY_LOG_NAME)
        _append_json_line(path, report.to_dict())
    except (RecoveryError, OSError, ValueError) as exc:
        report.reasons.append(
            f"복구 기록을 남기지 못했다 — {Path(lkg) / RECOVERY_LOG_NAME}:"
            f" {str(exc)[:200]}")


def _restore_trust_root(root: Path, lkg: Path) -> tuple:
    """LKG 사본에서 헌법 파일을 되쓴다. **다른 출처를 쓰지 않는다** (AC4).

    git 도 백업 파일도 재생성도 쓰지 않는다 — 무결성이 보장되지 않는 출처로
    헌법 파일을 되쓰는 것은 복구가 아니라 두 번째 사고다.

    ## 스냅샷은 여기서도 **입력**이다 (#108 · critical)

    #104 는 `promotion.rollback()` 의 `targets` 축에 출처 검증을 달았지만 이
    함수는 그대로 남아 있었다. 여기가 하던 일은 `manifest["trust_root"]` 를
    읽어 `_assert_restorable()` 로 경로를 거른 뒤, 그 사본의 sha256 을 **같은
    manifest** 가 적어 둔 값과 맞춰 보고 쓰는 것이었다 — 같은 디렉터리 안의
    값으로 같은 디렉터리를 인증하는 자기증명이고, 아무것도 인증하지 않는다.
    게다가 헌법 파일은 `policy.TRUSTED_HARNESS_PATHS` **안**이므로 경로 심사는
    오히려 통과시킨다(그것이 신뢰 뿌리 복원의 목적이다).

    실측된 결과: `targets: []` 에 `trust_root` 한 줄만 적고 `snapshots.jsonl`
    이 아예 없는 디렉터리 하나로 헌법 파일이 덮였다. #104 가 세운 두 개짜리
    문턱보다 약한 **한 개짜리** 길이었다.

    그래서 한 파일을 쓰기 전에 `promotion._assert_provenance()` 를 먼저
    통과시킨다. 통과했다는 것은 manifest **바이트** 지문이 실행자가 남긴 기록과
    같다는 뜻이고, `trust_root` 항목도 각 사본의 해시도 전부 그 바이트 안에
    있으므로 한 줄로 함께 묶인다. manifest 를 읽는 것은 그 **뒤**다 — 검증을
    통과하지 못한 manifest 는 아예 읽히지도 않는다.

    거부하면 **한 파일도 쓰지 않는다.** 근거가 위조된 자리에서 "일부만" 쓰는
    것은 복구가 아니다 (`promotion.recover_incomplete()` 과 같은 규율).

    **문턱이지 벽이 아니다** — 기록도 `_workspace/` 안에 있다.
    `promotion._assert_provenance()` 의 "무엇을 보증하지 않는가" 를 보라.

    스냅샷 시점에 **없던** 파일은 지우지 않는다. 사후 조사를 없애지 않기
    위해서이며, 그 사실은 `verify` 가 계속 손상으로 보고한다.
    """
    restored, problems = [], []
    try:
        promotion._assert_provenance(root, lkg)
        manifest = _read_json(Path(lkg) / promotion.MANIFEST_NAME)
    except (promotion.PromotionError, semantics.CandidateKeyError,
            RecoveryError, OSError, ValueError) as exc:
        return [], ["출처가 검증되지 않은 스냅샷으로는 신뢰 뿌리를 되쓰지 않는다"
                    f" — {str(exc)[:400]}"]
    for entry in list(manifest.get("trust_root") or []):
        try:
            rel = _assert_restorable(entry.get("path"))
        except RecoveryError as exc:
            problems.append(str(exc)[:300])
            continue
        target = root / rel
        if not entry.get("existed"):
            if target.is_file():
                problems.append(
                    f"{rel}: 스냅샷에 없던 파일이다 — 지우지 않는다(증거 보존)")
            continue
        stored = lkg / promotion.FILES_NAME / rel
        try:
            body = stored.read_bytes()
        except OSError as exc:
            problems.append(f"{rel}: LKG 사본을 읽지 못했다 — {exc}")
            continue
        if hashlib.sha256(body).hexdigest() != entry.get("sha256"):
            problems.append(f"{rel}: LKG 사본이 스냅샷 해시와 다르다 — 쓰지 않는다")
            continue
        try:
            if target.is_file() and target.read_bytes() == body:
                continue
            target.parent.mkdir(parents=True, exist_ok=True)
            tmp = target.with_name(target.name + ".recovery-tmp")
            tmp.write_bytes(body)
            os.replace(str(tmp), str(target))
        except OSError as exc:
            problems.append(f"{rel}: 되쓰지 못했다 — {exc}")
            continue
        restored.append(rel)
    return restored, problems


def restore_last_known_good(*, root: Path | None = None, lkg=None,
                            baseline_state=None,
                            timeout: int = DEFAULT_TIMEOUT,
                            exe: str = plane.SANDBOX_EXE) -> ActionReport:
    """LKG 스냅샷에서 복원하고 **반드시 다시 검사한다** (AC4).

        1. 스냅샷을 고른다 (없으면 복원하지 않고 HUMAN_REQUIRED)
        2. 끝나지 않은 승격을 되돌린다 (`promotion.recover_incomplete()`)
        3. 헌법 파일을 LKG 사본으로 되쓴다
        4. `verify_control_plane()` 을 다시 돌린다
        5. 그래도 손상이면 `HUMAN_REQUIRED` — Supervisor 가 풀 수 있는
           상황이 아니다

    1 과 3 은 **각각** 출처를 본다 (#108). 1 의 `latest_lkg()` 는 출처가 검증된
    스냅샷만 후보로 삼고(`created_at` 은 위조자가 적는 값이다), 3 의
    `_restore_trust_root()` 는 호출자가 `lkg=` 로 직접 건네준 스냅샷에도 같은
    질문을 다시 한다. 2 의 실패는 `problems` 로 들어오고 실행은 3 으로 **계속
    간다** — 그래서 3 이 스스로 묻지 않으면 2 의 거부가 3 의 쓰기를 막지 못한다.

    ## `recover_incomplete()` 와의 관계 (#96 의 빈자리)

    `promote()` 는 끝나지 않은 승격이 있으면 **거부만 하고** 스스로 정리하지
    않는다("되돌릴지 이어갈지는 Recovery Supervisor 의 결정"). 그 결정을 여기서
    한다: 되돌린다. 되돌리기는 스냅샷을 다시 쓰는 것이라 몇 번을 돌려도 결과가
    같으므로, 복원 경로에서 부르는 것이 안전하다.
    """
    root = _root(root)
    report = ActionReport(action="restore_last_known_good")
    home = _select_lkg(root, lkg)
    if home is None:
        report.decision = HUMAN_REQUIRED
        report.reasons = ["LKG 스냅샷이 없다 — 복원할 근거가 없다",
                          "다른 출처(git·백업·재생성)로는 복원하지 않는다."]
        report.verification = verify_control_plane(
            root=root, baseline_state=baseline_state, timeout=timeout,
            exe=exe).to_dict()
        return report
    report.lkg = str(home)
    problems = []
    try:
        report.recovered = promotion.recover_incomplete(root)
    except (promotion.PromotionError, OSError) as exc:
        problems.append(f"끝나지 않은 승격을 되돌리지 못했다 — {exc}")
    report.restored, trust_problems = _restore_trust_root(root, home)
    problems.extend(trust_problems)
    verification = verify_control_plane(
        root=root, lkg=home, baseline_state=baseline_state, timeout=timeout,
        exe=exe)
    report.verification = verification.to_dict()
    report.reasons = list(problems)
    if verification.ok and not problems:
        report.decision = RESTORED
        report.reasons.append(
            f"LKG {home.name} 에서 {len(report.restored)}개 파일을 되쓰고"
            " 재검사가 통과했다")
    else:
        report.decision = HUMAN_REQUIRED
        report.reasons.append(
            f"복원 뒤에도 통제 평면이 손상이다 — 남은 축: {verification.damaged}"
            if not verification.ok else
            "재검사는 통과했지만 복원 중 처리하지 못한 것이 남았다")
    _log_action(root, home, report)
    return report


def rollback_candidate(*, root: Path | None = None, promotion_id=None,
                       baseline_state=None, timeout: int = DEFAULT_TIMEOUT,
                       exe: str = plane.SANDBOX_EXE) -> ActionReport:
    """반영된 candidate 를 그 승격의 LKG 스냅샷으로 되돌린다.

    `promotion_id` 를 주면 그 승격 하나를, 주지 않으면 끝나지 않은 승격 전부를
    되돌린다. 되돌리기는 `promotion.rollback()` 이 한다 — 여기서 새로 만들지
    않는다. 되돌린 뒤에는 언제나 다시 검사한다.
    """
    root = _root(root)
    report = ActionReport(action="rollback_candidate")
    problems = []
    home = None
    try:
        if promotion_id is None:
            report.recovered = promotion.recover_incomplete(root)
        else:
            pid = str(promotion_id)
            if not ID_RE.fullmatch(pid):
                raise RecoveryError(f"거부: promotion id 로 쓸 수 없는 이름 — {pid!r}")
            home = _assert_writable(root, Path(root) / LKG_DIR / pid)
            if not (home / promotion.MANIFEST_NAME).is_file():
                raise RecoveryError(f"거부: 그런 LKG 스냅샷이 없다 — {pid}")
            report.lkg = str(home)
            report.restored = promotion.rollback(root, home)
    except (RecoveryError, promotion.PromotionError, OSError) as exc:
        problems.append(str(exc)[:400])
        #: 고르지 못한 스냅샷을 재검사의 기준으로 삼지 않는다 — 그러면 되돌리기
        #: 실패가 검사 예외로 바뀌어 결정이 사라진다.
        home = None
    verification = verify_control_plane(
        root=root, lkg=home, baseline_state=baseline_state, timeout=timeout,
        exe=exe)
    report.verification = verification.to_dict()
    report.reasons = list(problems)
    if verification.ok and not problems:
        report.decision = ROLLED_BACK
    else:
        report.decision = HUMAN_REQUIRED
        report.reasons.append(
            f"되돌린 뒤에도 통제 평면이 손상이다 — 남은 축: {verification.damaged}"
            if not verification.ok else
            "재검사는 통과했지만 되돌리기 중 처리하지 못한 것이 남았다")
    _log_action(root, home, report)
    return report


# ------------------------------------------------------------- 폐기 사본


def create_disposable_replica(*, prefix: str = "harness-recovery-"
                              ) -> plane.Workspace:
    """조사·재기동에 쓸 **폐기 가능한** 자리를 만든다.

    자리를 만드는 판정(임시 디렉터리 안인가·표식이 있는가·저장소 inode 가
    걸려 있지 않은가)은 `plane.create_workspace()` 와 `mutation_safety` 가
    한다. 여기서 새로 만들지 않는다.

    치우는 것은 `plane.destroy_workspace()` 다 — **이 프로세스가 만든 것만**
    지운다. Supervisor 에 "경로를 받아 지우는" 능력을 두지 않는다.
    """
    name = str(prefix).rstrip("-")
    if not PREFIX_RE.fullmatch(name):
        raise RecoveryError(f"거부: 폐기 사본 이름으로 쓸 수 없다 — {prefix!r}")
    return plane.create_workspace(prefix=name + "-")


# -------------------------------------------------- worker 레지스트리 (AC5)


def worker_path(worker: str, *, root: Path | None = None) -> Path:
    """`_workspace/workers/<id>.json`. **레지스트리 밖 이름은 거부한다.**"""
    name = str(worker)
    if not ID_RE.fullmatch(name):
        raise RecoveryError(f"거부: worker id 로 쓸 수 없는 이름 — {worker!r}")
    root = _root(root)
    return _assert_writable(root, root / WORKERS_DIR / f"{name}.json")


def process_identity(pid) -> str:
    """지금 그 pid 를 쓰는 프로세스의 **신원**. 그런 프로세스가 없으면 빈 문자열.

    pid 는 재사용된다. 등록 시점의 프로세스와 지금 그 자리에 있는 프로세스가
    같은지 확인할 방법이 없으면, 등록부는 "엉뚱한 것을 죽여도 되는 명단" 이
    된다. 그래서 **시작 시각**(`/proc/<pid>/stat` 22번 필드, 부팅 이후 clock
    tick)을 함께 기억한다 — pid 가 재사용돼도 이 값은 같을 수 없다.

    `/proc` 이 없는 플랫폼에서는 신원을 확인할 수 없다. 그때는 예외를 내고
    **죽이지 않는다** (fail-closed).
    """
    number = _assert_pid(pid)
    fields = _proc_stat_fields(number)
    if fields is None:
        return ""
    try:
        return f"starttime:{fields[19]}"
    except IndexError as exc:
        raise RecoveryError(f"거부: pid {number} 의 신원을 읽지 못했다 — {exc}") from exc


def _proc_stat_fields(number: int) -> list | None:
    """`/proc/<pid>/stat` 에서 pid·comm 뒤의 필드들. 그런 프로세스가 없으면 `None`.

    `comm` 은 괄호 안에 있고 공백을 품을 수 있어서 마지막 `)` 뒤부터 자른다.
    자른 뒤의 색인은 `proc(5)` 의 필드 번호에서 3을 뺀 값이다 —
    ppid(4번)는 `[1]`, starttime(22번)은 `[19]`.

    `/proc` 이 없으면 **판정하지 못한 것**이고, 판정하지 못한 pid 에는 아무
    일도 하지 않는다 (fail-closed). `PROC_DIR` 를 상수로 둔 것은 이 경로를
    테스트가 실제로 잴 수 있게 하기 위해서다.
    """
    if not PROC_DIR.is_dir():
        raise RecoveryError(
            "거부: 이 플랫폼에서는 pid 신원을 확인할 수 없다 (/proc 이 없다)\n"
            "  신원을 확인하지 못한 pid 에는 신호를 보내지 않는다.")
    try:
        text = (PROC_DIR / str(number) / "stat").read_text(encoding="utf-8",
                                                           errors="replace")
    except FileNotFoundError:
        return None
    except OSError as exc:
        raise RecoveryError(f"거부: pid {number} 의 신원을 읽지 못했다 — {exc}") from exc
    try:
        return text[text.rindex(")") + 1:].split()
    except ValueError as exc:
        raise RecoveryError(f"거부: pid {number} 의 신원을 읽지 못했다 — {exc}") from exc


def _assert_descendant(pid) -> int:
    """이 pid 가 **이 Supervisor 프로세스의 자손인가.** 아니면 거부한다.

    ## 왜 이것이 필요한가 (관문이 순환적이었다)

    `kill_worker` 는 "등록된 pid 만" 을 지킨다. 그러나 등록 자체에 출처
    제약이 없으면 **살아 있는 아무 pid 나 등록한 뒤 죽일 수 있고**, 그러면
    관문은 아무것도 막지 않는다. 관문은 있는데 그 앞이 열려 있는 형태다
    (goal-15 hardening E1 과 같은 모양).

    그래서 등록(`register_worker`)과 신호 직전(`assert_registered_pid`)
    **둘 다**에서 묻는다. 등록부 파일은 에이전트가 쓸 수 있으므로 등록
    시점의 검사만으로는 위조를 막지 못한다 — 신호 직전에 다시 물으면 위조된
    등록부로도 무관한 프로세스에는 신호가 가지 않는다.

    ## 어떻게 묻는가

    `/proc/<pid>/stat` 의 ppid 를 거슬러 올라가 이 프로세스가 나오는지 본다.
    사슬을 끝까지 읽지 못하면(프로세스가 사라졌다·`/proc` 이 없다·사슬이
    순환한다) 통과가 아니다 (fail-closed).

    ## 좁아지는 것 (한계)

    Supervisor 를 재시작하면 그전에 띄운 worker 는 더 이상 자손이 아니므로
    죽일 수 없다. 그 worker 에게는 격리(등록부 봉인)까지만 할 수 있다.
    죽이지 못하는 것이 엉뚱한 것을 죽이는 것보다 낫다.
    """
    number = _assert_pid(pid)
    me = os.getpid()
    current, seen = number, set()
    for _ in range(MAX_ANCESTRY):
        if current in seen:
            break
        seen.add(current)
        fields = _proc_stat_fields(current)
        if fields is None:
            raise RecoveryError(
                f"거부: 사슬을 끝까지 읽지 못했다 — pid {current} 가 없다\n"
                f"  출처를 확인하지 못한 pid {number} 에는 아무 일도 하지 않는다.")
        try:
            parent = int(fields[1])
        except (IndexError, ValueError) as exc:
            raise RecoveryError(
                f"거부: pid {current} 의 부모를 읽지 못했다 — {exc}") from exc
        if parent == me:
            return number
        if parent <= 1:
            break
        current = parent
    raise RecoveryError(
        f"거부: 이 Supervisor 가 띄운 프로세스가 아니다 — pid {number}\n"
        f"  Supervisor(pid {me}) 의 자손만 다룬다. 등록된 pid 만 다루는 것으로는\n"
        "  부족하다 — 등록이 아무 pid 에나 열려 있으면 관문이 아무것도 막지 않는다.")


def _assert_pid(pid) -> int:
    if isinstance(pid, bool) or not isinstance(pid, (int, str)):
        raise RecoveryError(f"거부: pid 는 정수여야 한다 — {pid!r}")
    if isinstance(pid, str) and not pid.isdigit():
        raise RecoveryError(f"거부: pid 는 정수여야 한다 — {pid!r}")
    number = int(pid)
    if number <= 1:
        raise RecoveryError(f"거부: 다룰 수 있는 pid 가 아니다 — {pid!r}")
    return number


def register_worker(*, worker: str, root: Path | None = None, pid=None,
                    workspace=None, kind: str = "", state: str = RUNNING
                    ) -> dict:
    """worker 를 `_workspace/workers/<id>.json` 에 등록한다 (AC5).

    **등록할 수 있는 pid 는 이 프로세스의 자손뿐이다** (`_assert_descendant`).
    등록이 아무 pid 에나 열려 있으면 "등록된 pid 만 죽인다" 는 관문이 아무것도
    막지 못한다 — 등록 한 줄이면 통과하기 때문이다.

    **등록 시점에 pid 의 신원을 함께 박는다.** 나중에 그 pid 를 다른 프로세스가
    쓰고 있으면 `kill_worker` 가 거부한다.

    `workspace` 는 폐기 사본이어야 한다 — 봉인·재기동이 canonical 을 겨냥할 수
    없게 하는 것이 여기서 한 번에 닫힌다. 판정은
    `mutation_safety.assert_disposable_replica()` 가 한다.
    """
    root = _root(root)
    path = worker_path(worker, root=root)
    if path.exists():
        raise RecoveryError(f"거부: 이미 등록된 worker 다 — {worker}")
    entry = {
        "id": str(worker),
        "kind": str(kind)[:120],
        "pid": None,
        "pid_key": "",
        "workspace": "",
        "state": str(state),
        "registered_at": db.now(),
        "events": [],
    }
    if pid is not None:
        entry["pid"] = _assert_pid(pid)
        entry["pid_key"] = process_identity(entry["pid"])
        if not entry["pid_key"]:
            raise RecoveryError(
                f"거부: 그런 프로세스가 없다 — pid {entry['pid']}\n"
                "  등록 시점에 살아 있지 않은 pid 는 신원을 박을 수 없다.")
        _assert_descendant(entry["pid"])
    if workspace is not None:
        entry["workspace"] = str(ms.assert_disposable_replica(workspace))
    _write_json(path, entry)
    return entry


def load_worker(worker: str, *, root: Path | None = None) -> dict:
    entry = _read_json(worker_path(worker, root=root))
    if entry.get("id") != str(worker):
        raise RecoveryError(
            f"거부: 등록부의 id 가 파일 이름과 다르다 — {worker}")
    return entry


def list_workers(*, root: Path | None = None) -> list:
    home = _root(root) / WORKERS_DIR
    if not home.is_dir():
        return []
    out = []
    for path in sorted(home.glob("*.json")):
        try:
            out.append(_read_json(path))
        except RecoveryError:
            continue
    return out


def _save(entry: dict, root: Path) -> dict:
    _write_json(worker_path(entry["id"], root=root), entry)
    return entry


def _event(entry: dict, event: str, detail: str = "") -> None:
    entry.setdefault("events", []).append(
        {"at": db.now(), "event": event, "detail": str(detail)[:400]})


def assert_registered_pid(pid, *, root: Path | None = None) -> dict:
    """이 pid 가 **등록된 worker 의 것인가** (AC6). 아니면 거부한다.

    이 함수가 Supervisor 에서 밖의 프로세스를 겨냥하는 **유일한 관문**이다.
    등록되지 않은 pid 를 죽일 수 있으면 Supervisor 자체가 무기가 된다 —
    이 저장소에서 실제로 `pkill -f "unittest discover"` 가 무관한 세션의 회귀
    프로세스를 죽인 사고가 있었고, 그 재발 방지가 이 자리다.

    등록돼 있어도 **신원이 다르면 거부한다.** pid 는 재사용되고, 재사용된
    pid 는 다른 프로세스다.

    등록돼 있고 신원이 맞아도 **이 프로세스의 자손이 아니면 거부한다**
    (`_assert_descendant`). 등록부는 에이전트가 쓸 수 있는 자리라 등록
    시점의 검사만으로는 위조를 막지 못한다 — 그래서 신호 직전에 다시 묻는다.
    """
    root = _root(root)
    number = _assert_pid(pid)
    if number == os.getpid() or number == os.getppid():
        raise RecoveryError(
            f"거부: Supervisor 자신(또는 부모)의 pid 다 — {number}")
    for entry in list_workers(root=root):
        if entry.get("pid") != number:
            continue
        recorded = str(entry.get("pid_key") or "")
        if not recorded:
            raise RecoveryError(
                f"거부: 등록 시점의 신원이 없는 pid 다 — {number} ({entry.get('id')})\n"
                "  신원을 확인하지 못한 pid 에는 신호를 보내지 않는다.")
        current = process_identity(number)
        if not current:
            raise RecoveryError(
                f"거부: 그런 프로세스가 없다 — pid {number}")
        if current != recorded:
            raise RecoveryError(
                f"거부: pid 가 재사용됐다 — {number}\n"
                f"  등록 시점 {recorded} / 지금 {current}\n"
                "  등록된 프로세스는 이미 끝났고 그 자리에 다른 것이 있다.")
        #: 등록부를 믿지 않고 **여기서 다시** 출처를 묻는다. 등록부 파일은
        #: 에이전트가 쓸 수 있으므로(모듈 docstring 의 한계 절), 등록 시점의
        #: 검사만으로는 위조된 줄을 막지 못한다.
        _assert_descendant(number)
        return entry
    raise RecoveryError(
        f"거부: 등록되지 않은 pid 다 — {number}\n"
        f"  Supervisor 는 {WORKERS_DIR}/ 에 등록된 pid 만 다룬다.")


def is_quarantined(worker: str, *, root: Path | None = None) -> bool:
    return load_worker(worker, root=root).get("state") == QUARANTINED


def assert_runnable(worker: str, *, root: Path | None = None) -> dict:
    """이 worker 를 다시 돌려도 되는가. **봉인됐으면 거부한다** (AC5).

    **봉인의 권위는 등록부에 있다** — 그것이 이 모듈이 결정을 적는 자리다.
    워크스페이스의 표식은 사본을 다른 경로에서 다시 열었을 때를 위한 두 번째
    층이고, 등록부가 없으면 그것만으로도 막는다(보수적으로).

    두 층 중 **어느 하나만 남아도 막힌다.** 그래서 workspace 가 없는
    worker 에게는 등록부가 유일한 방어이며, 그 경로가 실제로 막는지는
    `tests/test_recovery.py::QuarantineAuthorityTest` 가 workspace 없이
    단독으로 잰다.
    """
    entry = load_worker(worker, root=root)
    if entry.get("state") == QUARANTINED:
        raise RecoveryError(
            f"거부: 격리된 worker 다 — {worker}\n"
            f"  사유: {entry.get('quarantine', {}).get('reason', '')}\n"
            "  격리 해제는 사람의 판단이다.")
    home = Path(entry["workspace"]) if entry.get("workspace") else None
    if home is not None and ((home / SEAL_NAME).is_file()
                             or _sealed_marker(home).is_file()):
        raise RecoveryError(
            f"거부: workspace 가 봉인돼 있다 — {entry['workspace']}")
    return entry


def _sealed_marker(home) -> Path:
    return Path(home) / SEALED_MARKER_NAME


def _assert_sealed_replica(home) -> Path:
    """**이미 봉인된** 폐기 사본인가.

    `ms.assert_disposable_replica()` 는 표식이 제자리에 있을 때만 통과한다.
    봉인하면 표식이 옮겨지므로 그 함수로는 봉인된 사본을 다시 볼 수 없다.
    그래서 같은 술어를 **옮겨 둔 표식**에 대해 묻는다: 저장소 밖인가 ·
    임시 루트 안인가 · 표식이 자기 경로를 가리키는가. 술어와 상수는
    `mutation_safety` 의 것을 그대로 쓴다 — 새 경로 비교를 만들지 않는다 (E3).

    이 함수가 있는 이유는 **재격리를 멱등으로 만들기 위해서**다. 없으면 이미
    봉인된 사본을 다시 격리할 때 "표식이 없다" 로 실패한다.
    """
    resolved = Path(home).resolve()
    if ms._is_inside(resolved, ms.canonical_root()):
        raise RecoveryError(f"거부: 봉인 대상이 저장소 안이다 — {resolved}")
    if not any(ms._is_inside(resolved, base) for base in ms.TEMP_ROOTS):
        raise RecoveryError(
            f"거부: 폐기 사본이 아니다 — {resolved} 는"
            f" {[str(b) for b in ms.TEMP_ROOTS]} 밖이다")
    marker = _sealed_marker(resolved)
    try:
        lines = marker.read_text(encoding="utf-8").splitlines()
    except OSError as exc:
        raise RecoveryError(f"거부: 봉인된 표식을 읽지 못했다 — {marker}: {exc}") from exc
    if (len(lines) < 2 or lines[0].strip() != ms.MARKER_MAGIC
            or Path(lines[1].strip()).resolve() != resolved):
        raise RecoveryError(f"거부: 봉인된 replica 표식이 아니다 — {marker}")
    return resolved


def _seal_replica(workspace, note: dict) -> Path:
    """폐기 사본을 봉인한다. **파일은 하나도 지우지 않는다** (AC5).

        1. `<replica>/.quarantined` 를 적는다 (사람과 `assert_runnable` 이 읽는다)
        2. replica 표식을 `.disposable-replica.quarantined` 로 **옮긴다**

    2번이 집행이다. `plane.sandbox_argv()` 가 `assert_disposable_replica()` 를
    부르므로, 표식이 제자리에 없는 사본에서는 `plane.run()`/`run_script()` 가
    거부된다 — recovery 를 거치지 않는 호출자에게도 봉인이 걸린다.

    지우기가 아니라 이름 바꾸기이므로 **되돌릴 수 있다.** 되돌리는 판단은
    사람의 것이다 (모듈 docstring "봉인이 무엇인가").
    """
    home = Path(workspace)
    if _sealed_marker(home).is_file() and not (home / ms.MARKER).is_file():
        home = _assert_sealed_replica(home)          # 이미 봉인 — 멱등
    else:
        home = ms.assert_disposable_replica(home)
    (home / SEAL_NAME).write_text(
        json.dumps(note, ensure_ascii=False, sort_keys=True) + "\n",
        encoding="utf-8")
    marker = home / ms.MARKER
    if marker.is_file():
        os.replace(str(marker), str(_sealed_marker(home)))
    return home


def quarantine_worker(*, worker: str, root: Path | None = None,
                      reason: str = "") -> ActionReport:
    """worker 를 격리한다. **파일은 하나도 지우지 않는다** (AC5).

    지우면 사후 조사가 불가능해진다. 그래서 봉인은 **표식을 더하고 옮기는
    것**이다.

        등록부   state=QUARANTINED — 이것이 권위다 (`assert_runnable`)
        사본     `<workspace>/.quarantined` — 사람과 두 번째 층이 읽는다
        사본     replica 표식을 `.disposable-replica.quarantined` 로 옮긴다
                 — **`plane` 이 이 사본을 거부하게 하는 자리**다

    등록부(1차)와 사본 표식(2차)의 관계는 모듈 docstring "봉인이 무엇인가" 에
    적어 두었다. 어긋나면 등록부가 이긴다.

    workspace 가 폐기 사본임을 확인하지 못하면 그 디렉터리에는 손대지 않고
    등록부만 봉인한다. 확인되지 않은 경로에 파일을 쓰는 것보다 봉인이 한 층
    얇아지는 편이 낫다 — 1차 층은 그래도 남는다.
    """
    root = _root(root)
    entry = load_worker(worker, root=root)
    report = ActionReport(action="quarantine_worker")
    seal_note, marker_note = "", ""
    if entry.get("workspace"):
        try:
            home = _seal_replica(entry["workspace"],
                                 {"worker": entry["id"], "at": db.now(),
                                  "reason": str(reason)[:400]})
            seal_note = str(home / SEAL_NAME)
            marker_note = str(_sealed_marker(home))
            report.reasons.append(
                f"replica 표식을 옮겨 사본을 봉인했다 —"
                f" {ms.MARKER} -> {SEALED_MARKER_NAME}."
                " plane 은 표식이 없는 사본에서 아무것도 실행하지 않는다.")
        except (RecoveryError, ms.MutationSafetyError, OSError) as exc:
            seal_note, marker_note = "", ""
            report.reasons.append(f"사본을 봉인하지 못했다 — {exc}")
    else:
        report.reasons.append("등록된 workspace 가 없다 — 등록부만 봉인한다")
    entry["state"] = QUARANTINED
    entry["quarantine"] = {"at": db.now(), "reason": str(reason)[:400],
                           "seal": seal_note, "marker": marker_note}
    _event(entry, "quarantine", reason)
    _save(entry, root)
    report.decision = QUARANTINED
    report.worker = entry
    report.reasons.append("파일은 지우지 않았다 — 사후 조사를 위해 남긴다")
    return report


def kill_worker(*, worker: str, root: Path | None = None,
                sig: str = "TERM") -> ActionReport:
    """등록된 worker 의 프로세스에 신호를 보낸다 (AC6).

    **등록된 pid 만** 대상이다. 그 판정은 `assert_registered_pid()` 하나가
    한다 — 등록 여부와 pid 재사용을 함께 본다. 보낼 수 있는 신호도
    `ALLOWED_SIGNALS` 로 고정이다.

    `pkill` 류는 쓰지 않는다. 이름으로 프로세스를 고르는 순간 무엇을 죽일지
    Supervisor 가 모르게 된다.
    """
    root = _root(root)
    entry = load_worker(worker, root=root)
    report = ActionReport(action="kill_worker")
    name = str(sig).upper()
    if name not in ALLOWED_SIGNALS:
        raise RecoveryError(
            f"거부: 보낼 수 있는 신호가 아니다 — {sig!r}"
            f" (허용: {sorted(ALLOWED_SIGNALS)})")
    if entry.get("pid") is None:
        raise RecoveryError(f"거부: pid 가 등록돼 있지 않다 — {worker}")
    registered = assert_registered_pid(entry["pid"], root=root)
    if registered.get("id") != entry.get("id"):
        raise RecoveryError(
            f"거부: 그 pid 는 다른 worker 의 것이다 — {registered.get('id')}")
    try:
        os.kill(entry["pid"], ALLOWED_SIGNALS[name])
    except OSError as exc:
        raise RecoveryError(
            f"거부: 신호를 보내지 못했다 — pid {entry['pid']}: {exc}") from exc
    entry["state"] = KILLED
    _event(entry, "kill", f"SIG{name} -> pid {entry['pid']}")
    _save(entry, root)
    report.decision = KILLED
    report.worker = entry
    report.reasons.append(f"등록된 pid {entry['pid']} 에 SIG{name} 을 보냈다")
    return report


def restart_worker(*, worker: str, root: Path | None = None,
                   prefix: str = "harness-recovery-") -> ActionReport:
    """worker 를 새 자리에서 다시 세운다. **코드를 실행하지는 않는다.**

        1. 격리된 worker 면 거부한다 (AC5 — 봉인이 재실행을 막는다)
        2. 등록된 프로세스가 아직 살아 있으면 `kill_worker` 와 **같은 관문**을
           거쳐 정리한다
        3. 새 폐기 사본과 새 등록을 만든다
        4. 옛 등록은 지우지 않고 `RESTARTED` 로 표시하고 새 id 를 가리킨다

    실제 실행은 호출자가 `plane.run_script()` 로 한다. worker 의 코드를 이
    모듈이 조립하면 그것이 곧 임의 실행이며, 그 능력은 여기 없다 (AC1).
    """
    root = _root(root)
    entry = assert_runnable(worker, root=root)
    report = ActionReport(action="restart_worker")
    if entry.get("pid") is not None:
        try:
            assert_registered_pid(entry["pid"], root=root)
        except RecoveryError as exc:
            report.reasons.append(f"옛 프로세스는 정리하지 않았다 — {exc}"[:400])
        else:
            killed = kill_worker(worker=worker, root=root, sig="TERM")
            report.reasons.extend(killed.reasons)
            entry = load_worker(worker, root=root)
    ws = create_disposable_replica(prefix=prefix)
    new_id = promotion.new_id("w")
    fresh = register_worker(worker=new_id, root=root, workspace=ws.replica,
                            kind=entry.get("kind", ""), state=READY)
    entry["state"] = RESTARTED
    entry["replaced_by"] = new_id
    _event(entry, "restart", f"-> {new_id}")
    _save(entry, root)
    report.decision = RESTARTED
    report.worker = fresh
    report.reasons.append(
        f"새 폐기 사본 {ws.replica} 에서 {new_id} 로 다시 등록했다."
        " 실행은 호출자가 plane 을 거쳐 한다.")
    return report


# ------------------------------------------------------------ 진입점 (AC1)


def invoke(capability, **kwargs):
    """능력 하나를 이름으로 부른다. **목록 밖 이름은 거부한다** (AC1).

    호출자가 고를 수 있는 것은 **이름**뿐이다. 명령을 조립하는 자리는 없다.
    인자 이름도 각 능력의 서명에 있는 것만 받는다 — 오타 하나가 조용히
    기본값으로 도는 것을 막는다.
    """
    if not isinstance(capability, str) or capability not in CAPABILITIES:
        raise RecoveryError(
            f"거부: Supervisor 의 능력이 아니다 — {capability!r}\n"
            f"  허용: {list(CAPABILITIES)}")
    func = globals()[capability]
    allowed = set(_inspect.signature(func).parameters)
    unknown = sorted(set(kwargs) - allowed)
    if unknown:
        raise RecoveryError(
            f"거부: {capability} 가 받지 않는 인자 — {unknown}"
            f" (허용: {sorted(allowed)})")
    return func(**kwargs)
