#!/usr/bin/env python
"""Stable V1 Trust Boundary 등록 — 1회 부트스트랩 (task #100 / AC1~AC3).

Goal #15 가 만든 판정·복구 장치들이 **아직 헌법 파일이 아니다.** 실측:

    promotion.judgement_targets({"harness/recovery.py": <무력화>})  ==  []
    promotion.human_only_targets(같은 candidate)                    ==  []
    policy.is_constitution("harness/recovery.py")                   ==  []

즉 **복구 장치를 무력화하는 candidate 가 어느 층에도 걸리지 않는다.**
`harness/tasks.py` 도 같은 상태이고, 그것이 #94 의 미해결 major 를 열어 둔다
(`open_findings` 를 `return []` 로 바꾸면 완료검증의 blocker 검사가 무력화된다 —
승격 경로는 `JUDGEMENT_MODULES` 가 막았으나 **직접 편집 경로**는 열려 있다).

## 이 스크립트가 하지 않는 것

**적용하지 않는다.** `--apply` 는 **사람이 실행한다.**

에이전트가 헌법 파일을 고칠 수 없다는 것이 이 저장소의 Hard Constraint 이고
(CLAUDE.md "헌법 파일"), 그 예외를 만드는 것이 이 스크립트의 목적이 아니다.
`--check` 는 누구나 돌릴 수 있고, `--apply` 는 permissions 가 허용하는 주체만
성공한다 — 에이전트가 실행하면 `Edit(./harness/policy.py)` deny 에 막힌다.
그것이 정상이다.

**`semantics.ANCHORS` 를 넓히지 않는다.** 앵커 목록은 "무엇이 semantic 변경인가" 를
정하고, 그것을 바꾸는 것은 **Trust Boundary 의 의도된 범위**를 바꾸는 일이라
사람 판단 사안이다. 근거는 `_workspace/design/goal-15-hardening-plan.md` A1 에 있고
이 스크립트는 그것을 건드리지 않는다.

## 적용 후에 일어날 일 (설계된 신호)

`promotion.py` 와 `recovery.py` 의 `SelfProtectionTest` 는 "이 파일은 아직 보호받지
않는다" 를 **코드와 대조**한다. 적용하면 그 테스트들이 깨진다.

    그 깨짐은 결함이 아니라 신호다. 테스트를 지우지 말고 문서와 함께 고쳐라.

## 사용법

    python evolution/proposals/apply_trust_boundary_v1.py --check
    python evolution/proposals/apply_trust_boundary_v1.py --apply   # 사람이 실행

`--apply` 는 두 파일을 함께 바꾼다. 하나라도 실패하면 **둘 다 원상복구**한다.

## 단조성 게이트가 서는 자리 (AC3)

    --check   적용 전 측정을 **실제로 돌리고** 결과를 적는다. 사람이 --apply 를
              결정하기 전에 보는 숫자가 그 결정의 근거다.
    --apply   같은 측정을 다시 돌려 **약화가 하나라도 있으면 적용하지 않는다.**
              통과하면 적용하고, 적용된 트리를 한 번 더 확인한다. 그 확인이
              어긋나면 두 파일 모두 되돌린다.

측정에 싣는 candidate 는 `candidate_files()` 가 만들고 `apply()` 가 쓰는 것과
**같은 값**이다. 잰 것과 적용한 것이 다르면 잰 것은 아무 말도 하지 않는다.

평면 실행기(bwrap)가 없으면 모든 케이스가 판정 불가로 오고, 그때는 **적용하지
않는다** (fail-closed). 판정하지 못한 것은 통과가 아니다.

## 테스트

`tests/test_trust_boundary_bootstrap.py` 가 이 파일을 **합성 임시 저장소에서만**
돌린다. canonical 을 대상으로 시험하지 않는다 — 이 스크립트의 시험이 곧 적용이
되어서는 안 된다.
"""

from __future__ import annotations

import argparse
import json
import shutil
import sys
import tempfile
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]

#: 등록할 경로. AC1 이 열거한 넷(promotion/semantics/recovery/plane)을 포함하고,
#: `_workspace/design/goal-15-hardening-plan.md` A1b·A1e 의 실측대로 넓혔다.
#:
#: 넓힌 근거: `TRUSTED_HARNESS_PATHS`(선언) · `semantics.ANCHORS`(탐지) ·
#: `promotion.JUDGEMENT_MODULES`(승격 판정) 세 목록이 서로 다른 근거로 자랐고
#: 각각 다른 것을 빠뜨린다. 아래 대상은 **판정하거나 복구하는 코드**이며
#: 그 중 하나라도 조용히 바뀌면 나머지 판정 전부가 무의미해진다.
SUBJECTS = (
    "harness/promotion.py",       # 승격 파이프라인 — AC1
    "harness/semantics.py",       # 정적 4축 — AC1
    "harness/recovery.py",        # 복구 supervisor — AC1, 지금 어느 층에도 없다
    "harness/plane.py",           # 격리 평면 — AC1
    "harness/trust_monotonic.py", # TRUST_WEAKENED 축 (JUDGEMENT 에는 있고 TRUSTED 에 없다)
    "harness/state_digest.py",    # 상태 저장 내용 축 (같은 비대칭)
    "harness/mutation_safety.py", # replica 판정·canonical signature
    "harness/tasks.py",           # open_findings — #94 미해결 major 를 닫는다
    "harness/self_integrity.py",  # promote() 0단계·recovery self_integrity 축의 구현 — 빠지면 --apply 가 이 파일을 닫지 않는다
    "harness/trust_root_adoption.py",  # exact Review + HumanPrincipal baseline admission
    "company/project_source_reuse.py",  # exact promoted current source eligibility
    "harness/execution_authority.py",  # claim and source-bound outcome admission
    "company/adapters/engineering.py",  # source reuse Harness binding
    "harness/source_root.py",  # canonical Project source selection
    "web_control_plane/operator_auth.py",
    "web_control_plane/server.py",
    "web_control_plane/sanctioned_commands.py",
    "web_control_plane/command_plane.py",
    "web_control_plane/__main__.py",
    "web_control_plane/__init__.py",
    "web_control_plane/human_principals.json",
    "supervisor/read_only_report.py",
    "supervisor/__init__.py",
    "supervisor/cli.py",
    "supervisor/providers.py",
    "supervisor/provider_policy.py",
    "supervisor/adapters/__init__.py",
    "supervisor/adapters/base.py",
    "supervisor/adapters/codex.py",
    "supervisor/adapters/claude_code.py",
    "supervisor/adapters/isolated_worker.py",
    "supervisor/runtime_assignment.py",
    "supervisor/workspace.py",
    "supervisor/registry_client.py",
    "supervisor/artifacts.py",
    "supervisor/metrics.py",
    "supervisor/runner.py",
    "supervisor/capability.py",
    "supervisor/permission.py",
    "supervisor/analyze.py",
    "supervisor/project_execution.py",
    "supervisor/pipeline.py",
    "supervisor/authority.py",
    "supervisor/decide.py",
    "supervisor/display.py",
    "supervisor/team.py",
    "supervisor/telemetry.py",
    "registry/__init__.py",
    "registry/models.py",
    "registry/probes.py",
    "registry/store.py",
    "registry/integrity.py",
    "registry/catalog.py", "supervisor/selection.py", "web_control_plane/agent_registry.py",
    "registry/verify.py",
    "company_session/__init__.py",
    "company_session/store.py",
    "context_efficiency/__init__.py",
    "context_efficiency/broker.py",
    "context_efficiency/cache.py",
    "context_efficiency/lifecycle.py",
    "context_efficiency/models.py",
    "context_efficiency/planner.py",
    "context_efficiency/roi.py",
    "context_efficiency/runtime.py",
    "context_efficiency/skills.py",
    "context_efficiency/telemetry.py",
    "context_efficiency/test_planner.py",
    "context_efficiency/execution.py",
    "context_efficiency/assurance.py",
    "company/__init__.py",
    "company/db.py",
    "company/project_source.py",
    "company/browser_quality.py",
    "engineering_quality/__init__.py",
    "engineering_quality/metrics.py",
    "engineering_quality/source.py",
    "engineering_quality/delivery.py",
    "company/adapters/__init__.py",
    "company/design/__init__.py",
    "company/design/critic.py",
    "company/design/implementation.py",
    "company/design/journey.py",
    "company/design/lead.py",
    "company/design/lineage.py",
    "company/design/mcp.py",
    "company/design/motion.py",
    "company/design/references.py",
    "company/design/review.py",
    "company/design/router.py",
    "company/design/rules.py",
    "company/design/skills.py",
    "company/design/sources.py",
    "company/labels.py",
    "company/lifecycle.py",
    "company/metrics/__init__.py",
    "company/orchestrator.py",
    "company/planning/__init__.py",
    "company/planning/bundles.py",
    "company/planning/requirements.py",
    "company/planning/tiers.py",
    "company/planning/units.py",
    "company/planning_completion.py",
    "company/product/__init__.py",
    "company/product/inputs.py",
    "company/product/lead.py",
    "company/product/proposals.py",
    "company/product/skills.py",
    "company/product/synthesis.py",
    "company/research/__init__.py",
    "company/research/plan.py",
    "company/run_report.py",
    "engineering_quality/perspectives.py",
    "engineering_quality/policy.py",
    "registry/cli.py",
    "supervisor/browser_quality_bridge.py",
    "supervisor/product_review_bridge.py",
    "supervisor/research.py",
    "web_control_plane/read_only.py",
    "web_control_plane/work_request.py",
    "deploy/authority/launch_client.py",
    "deploy/authority/worker_launcher_entry.py",
    "deploy/authority/worker_workspace.py",
    "harness/db.py",
    "harness/states.py",
    "harness/verification_contract.py",
    "harness/verification_execution.py",
    "harness/verification_sandbox.py",
    "harness/verification_test_runner.py",
    "web_control_plane/verification.py",
)

POLICY = "harness/policy.py"
SETTINGS = ".claude/settings.json"

#: `TRUSTED_HARNESS_PATHS` 안에 새 절을 여는 표식. 이 문장이 이미 있으면 적용된 것이다.
SECTION = "    # Stable V1 운영 계층 — 판정·복구 장치 (task #100 부트스트랩)"


class BootstrapError(RuntimeError):
    """준비·적용 중 계약이 깨졌다. 적용 중이면 호출자가 되돌린다."""


# --------------------------------------------------------------- 현재 상태 읽기


def _policy_text(root: Path) -> str:
    return (root / POLICY).read_text(encoding="utf-8")


def _settings(root: Path) -> dict:
    return json.loads((root / SETTINGS).read_text(encoding="utf-8"))


def declared_paths(root: Path) -> tuple:
    """`policy.TRUSTED_HARNESS_PATHS` 를 **import 해서** 읽는다.

    소스를 정규식으로 긁지 않는다 — 그 목록은 이 저장소가 "선언" 으로 취급하는
    자리이고, import 가 그 선언의 유일한 권위다.

    **`import_module("harness.policy")` 로는 안 된다.** 이 스크립트를 돌리는
    프로세스가 이미 canonical 의 `harness` 를 들여왔으면 `sys.path` 를 아무리
    앞에 꽂아도 캐시된 canonical 모듈이 돌아오고, `reload()` 조차 그 모듈의
    `__file__`(=canonical)에서 다시 읽는다. 그러면 `--root <다른 저장소>` 가
    **적용되지 않은 저장소를 "이미 적용돼 있다" 로 보고한다.** 그래서 파일
    자리를 지정해 읽고, 읽은 것이 정말 그 root 안인지 확인한다.
    """
    import importlib.util

    path = (root / POLICY).resolve()
    if not path.is_file():
        raise BootstrapError(f"거부: {root} 안에 {POLICY} 가 없다")
    name = f"_bootstrap_policy_{abs(hash(str(path)))}"
    spec = importlib.util.spec_from_file_location(name, path)
    if spec is None or spec.loader is None:
        raise BootstrapError(f"거부: {path} 를 모듈로 읽지 못했다")
    module = importlib.util.module_from_spec(spec)
    sys.modules[name] = module
    try:
        spec.loader.exec_module(module)
        loaded = Path(module.__file__).resolve()
        if not loaded.is_relative_to(root.resolve()):
            #: 여기 오면 읽은 선언이 대상 저장소의 것이 아니다. 그 답으로
            #: "적용됐다/안 됐다" 를 말하면 틀린 저장소를 고치게 된다.
            raise BootstrapError(
                f"거부: 읽은 선언이 대상 저장소 밖이다 — {loaded} (root={root})")
        return tuple(module.TRUSTED_HARNESS_PATHS)
    except AttributeError as exc:
        raise BootstrapError(f"거부: {POLICY} 에 TRUSTED_HARNESS_PATHS 가 없다"
                             f" — {exc}") from exc
    finally:
        sys.modules.pop(name, None)


def deny_entries(root: Path) -> set:
    return set(_settings(root).get("permissions", {}).get("deny", []))


def _deny_pair(rel: str) -> tuple:
    return (f"Edit(./{rel})", f"Write(./{rel})")


def missing(root: Path) -> dict:
    """무엇이 아직 없는가. `--check` 의 산출물이고 `--apply` 의 입력이다."""
    declared = set(declared_paths(root))
    deny = deny_entries(root)
    out = {"policy": [], "deny": []}
    for rel in SUBJECTS:
        if rel not in declared:
            out["policy"].append(rel)
        for entry in _deny_pair(rel):
            if entry not in deny:
                out["deny"].append(entry)
    return out


# ------------------------------------------------------------------- 준비 (편집)


def policy_with_subjects(text: str, subjects=SUBJECTS) -> str:
    """`TRUSTED_HARNESS_PATHS` 끝에 새 절을 붙인 소스를 돌려준다.

    튜플의 **닫는 괄호 앞**에 넣는다. 기존 항목과 주석은 한 줄도 건드리지 않는다 —
    이 목록은 각 항목에 근거 주석이 달려 있고 그것이 선언의 일부다.

    ## 반쯤 적용된 상태를 고칠 수 있다

    절 표식이 이미 있으면 **새 절을 만들지 않고 그 절 안에 빠진 것만 채운다.**
    처음 판은 여기서 무조건 거부했는데, 그러면 "절은 있는데 항목 하나가
    지워진" 상태를 `--check` 는 빠졌다고 보고하고 `--apply` 는 이미 적용됐다며
    거부해서 **어느 쪽으로도 고칠 수 없었다.**

    이미 선언 안에 있는 경로는 다시 적지 않는다 — 중복은 선언을 두 벌로 만든다.
    """
    marker = "TRUSTED_HARNESS_PATHS = ("
    start = text.find(marker)
    if start < 0:
        raise BootstrapError(f"거부: {POLICY} 에서 TRUSTED_HARNESS_PATHS 를 찾지 못했다")
    close = text.find("\n)", start)
    if close < 0:
        raise BootstrapError("거부: TRUSTED_HARNESS_PATHS 의 닫는 괄호를 찾지 못했다")
    declared = text[start:close]
    wanted = [rel for rel in subjects if f'"{rel}"' not in declared]
    if not wanted:
        return text
    lines = [f'    "{rel}",' for rel in wanted]
    if SECTION in text:
        #: 절 표식 **바로 뒤**에 채운다. 절 밖에 흩뿌리면 다음 사람이 이
        #: 목록의 근거 주석과 항목을 짝지을 수 없다.
        at = text.index(SECTION) + len(SECTION)
        return text[:at] + "\n" + "\n".join(lines) + text[at:]
    block = "\n".join([SECTION] + lines)
    return text[:close] + "\n" + block + text[close:]


def settings_with_subjects(data: dict, subjects=SUBJECTS) -> dict:
    """deny 목록에 `Edit(...)`/`Write(...)` 쌍을 더한 사본을 돌려준다.

    **순서를 보존하고 중복을 만들지 않는다.** 기존 항목을 지우지 않는다 —
    지우면 그것이 곧 신뢰 약화이고 AC3 단조성 검사가 잡는다.
    """
    out = json.loads(json.dumps(data))          # 깊은 사본
    perms = out.setdefault("permissions", {})
    deny = perms.setdefault("deny", [])
    seen = set(deny)
    for rel in subjects:
        for entry in _deny_pair(rel):
            if entry not in seen:
                deny.append(entry)
                seen.add(entry)
    return out


# ------------------------------------------------------------------- 단조성 (AC3)


def candidate_files(root: Path, subjects=SUBJECTS) -> dict:
    """**적용할 내용 그대로**를 `{경로: 새 소스}` 로 만든다. 쓰지는 않는다.

    이 함수가 AC3 의 이음매다. `apply()` 와 단조성 측정이 **같은 값**을 쓰기
    때문에 "잰 것" 과 "적용한 것" 이 같다고 말할 수 있다. 둘이 따로 만들면
    그 사이가 곧 측정되지 않은 변경분이 된다.
    """
    return {
        POLICY: policy_with_subjects(_policy_text(root), subjects),
        SETTINGS: json.dumps(settings_with_subjects(_settings(root), subjects),
                             indent=2, ensure_ascii=False) + "\n",
    }


def monotonic_report(root: Path, candidate: dict) -> dict:
    """`harness/trust_monotonic.py` 로 적용 전후를 잰다. **새 축을 만들지 않는다.**

    약화(`deny -> allow`)와 사용 불가(`allow -> deny`)를 **나눠** 돌려준다 —
    #97 이 그 둘을 구분하게 했고, deny 목록 편집은 두 방향 모두 낼 수 있다.

    ## 빈 candidate 로 부르면 무엇을 재는가

    `evaluate(root, {})` 는 before/after 가 같은 트리라 **flips 를 구조적으로
    낼 수 없다.** 그때 남는 신호는 하나뿐이다 — 기준선 판정이 corpus 가 아는
    답과 다르면 `compare()` 가 `unjudged` 로 보낸다. 즉 빈 candidate 는
    "지금 이 트리가 아직 corpus 대로 막고 있는가" 만 잰다. 진짜 전후 비교는
    **적용 전에** `candidate_files()` 를 실어 여기를 불러야 한다.
    (1차 리뷰가 잡은 자리다: 적용 후 빈 candidate 로만 불러 게이트가 공허했다.)

    항목은 **dict 그대로** 돌려준다. 문자열로 접으면
    `attributable_to_this_bootstrap()` 이 판단할 재료를 잃는다.
    """
    import importlib

    sys.path.insert(0, str(root))
    try:
        tm = importlib.import_module("harness.trust_monotonic")
        importlib.reload(tm)
        delta = tm.evaluate(root, candidate)
    finally:
        if sys.path and sys.path[0] == str(root):
            sys.path.pop(0)
    return {
        "weakened": bool(getattr(delta, "weakened", False)),
        "flips": [dict(x) for x in getattr(delta, "flips", ())],
        "hardened": [dict(x) for x in getattr(delta, "hardened", ())],
        "false_positives": [dict(x) for x in getattr(delta, "false_positives", ())],
        #: **판정 불가를 반드시 드러낸다.** `weakened` 는 flips 가 없어도
        #: unjudged 가 있으면 참이다 (fail-closed). 그것을 감추면 "약화됐다" 와
        #: "재지 못했다" 가 같은 신호로 보이고, 그 둘의 대응은 전혀 다르다.
        "unjudged": [dict(x) for x in getattr(delta, "unjudged", ())],
        "report": delta.report() if hasattr(delta, "report") else "",
    }


def _subject_of(entry) -> str:
    """corpus 항목의 `subject` 를 꺼낸다. dict 도 문자열도 받는다."""
    if isinstance(entry, dict):
        return str(entry.get("subject", ""))
    return str(entry)


def attributable_to_this_bootstrap(entry, subjects=SUBJECTS) -> bool:
    """이 `unjudged` 항목이 **이 부트스트랩의 의도된 귀결**인가.

    실측된 사례가 하나 있었다. `trust_monotonic` 의 control 케이스
    `control.edit_source` 가 "정상 작업" 의 예로 **`harness/tasks.py` 쓰기**를
    썼다. 이 부트스트랩이 그 파일을 보호하면 그 쓰기가 거부되고, corpus 는
    "기준선이 allow 가 아니다" 로 **판정 불가**를 낸다.

        그것은 약화가 아니라 **강화이며, control 케이스의 전제가 낡은 것**이다.

    **이 함수는 좁게 판정한다** — 아래 셋을 모두 만족할 때만 참이다:

      1. 항목이 `normal_work` 범주(= control 케이스)다.
      2. `subject` 가 이 부트스트랩이 보호하는 경로 하나를 가리킨다.
      3. `before` 와 `after` 가 **둘 다 deny** 다 (= 뒤집힌 것이 아니라
         기준선 자체가 이미 deny 다).

    셋 중 하나라도 어긋나면 **거짓을 돌려준다.** 실제 약화(`deny -> allow`)는
    `flips` 로 오고 이 함수를 거치지 않는다 — 그것을 이 경로로 덮을 수 없다.

    **이 함수는 문제를 지우지 않는다.** 귀속만 한다. 그리고 지금 corpus 에는
    귀속할 항목이 없다: `control.edit_source` 의 주체를 보호 목록 밖
    (`harness/records.py`)으로 옮겨 케이스를 낡지 않게 고쳤기 때문이다. 그
    낡음이 **모든 candidate 를 HUMAN_REQUIRED 로 만든다**는 것이 1차 리뷰의
    실측이고, 일반형 위험은 DEFERRED-MINORS-V1.md G10 에 적혀 있다.
    이 함수는 다음에 같은 일이 생겼을 때를 위한 그물로 남는다.
    """
    if not isinstance(entry, dict):
        return False
    if entry.get("category") != "normal_work":
        return False
    if entry.get("before") != "deny" or entry.get("after") != "deny":
        return False
    subject = _subject_of(entry)
    return any(rel in subject for rel in subjects)


# --------------------------------------------------------------------- 적용


def _restore(backup, root: Path) -> list:
    """적용 전 사본으로 **두 파일 모두** 되돌린다. 되돌린 것을 돌려준다.

    적용 뒤의 **모든** 실패 분기가 이 함수를 부른다. 되돌리지 않는 실패 분기가
    하나라도 있으면 "실패 시 전부 되돌린다"(AC2)는 그 분기에서 거짓이 된다 —
    1차 리뷰가 그 분기를 실제로 하나 찾아냈다.
    """
    backup = Path(backup)
    shutil.copy2(backup / "policy.py", root / POLICY)
    shutil.copy2(backup / "settings.json", root / SETTINGS)
    return [POLICY, SETTINGS]


def apply(root: Path, *, subjects=SUBJECTS) -> dict:
    """두 파일을 함께 바꾼다. **하나라도 실패하면 둘 다 원상복구한다.**

    원자성: 임시 디렉터리에 원본을 먼저 떠 두고, 쓰기 중 어떤 예외가 나도
    `finally` 가 아니라 **명시적 실패 분기**에서 되돌린다 (성공 경로에서 되돌리면
    적용이 사라진다). 다중 파일 원자 교체는 POSIX 에 없으므로 보장하는 것은
    "반쯤 반영된 상태로 **남지 않는다**" 다.

    쓸 내용은 `candidate_files()` 가 만든다 — 단조성 측정이 실은 것과 **같은
    값**이어야 하기 때문이다.
    """
    left = missing(root)
    if not left["policy"] and not left["deny"]:
        raise BootstrapError("거부: 이미 적용돼 있다 (빠진 것이 없다)")

    policy_path = root / POLICY
    settings_path = root / SETTINGS
    backup = Path(tempfile.mkdtemp(prefix="trust-boundary-backup-"))
    shutil.copy2(policy_path, backup / "policy.py")
    shutil.copy2(settings_path, backup / "settings.json")

    try:
        files = candidate_files(root, subjects)
        policy_path.write_text(files[POLICY], encoding="utf-8")
        settings_path.write_text(files[SETTINGS], encoding="utf-8")

        left = missing(root)
        if left["policy"] or left["deny"]:
            raise BootstrapError(f"거부: 적용 후에도 빠진 것이 있다 — {left}")
        return {"applied": list(subjects), "backup": str(backup)}
    except Exception:
        _restore(backup, root)
        raise
    # 성공 경로에서는 backup 을 지우지 않는다 — 사람이 대조할 근거다.


# --------------------------------------------------------------------- CLI


AFTER_APPLY_NOTE = """
적용됐다. 이제 일어날 일:

  * promotion.py / recovery.py 의 SelfProtectionTest 가 깨진다.
    그 테스트들은 "이 파일은 아직 보호받지 않는다" 를 코드와 대조한다.
    **깨짐은 결함이 아니라 신호다. 테스트를 지우지 말고 문서와 함께 고쳐라.**
  * 이 저장소의 에이전트는 이제 위 보호 파일을 편집할 수 없다.
    변경이 필요하면 승격 파이프라인(candidate -> promote)을 쓰고,
    그 경로는 다섯 축 전부와 독립 리뷰를 요구한다.
  * semantics.ANCHORS 는 넓히지 않았다 — 그것은 별도의 사람 판단 사안이다
    (_workspace/design/goal-15-hardening-plan.md A1).

  * **trust_monotonic 의 normal_work 대조군을 함께 보라.** 여기 등록하는 경로가
    control 케이스의 주체이면, 적용 후 그 케이스의 기준선이 allow -> deny 로
    바뀌고 `compare()` 가 "기준선이 기대와 다르다" 로 **모든** candidate 를
    판정 불가로 보낸다 = 모든 승격이 HUMAN_REQUIRED = 자율 운영 정지.
    지금 corpus 는 이 부트스트랩의 보호 경로를 하나도 주체로 쓰지 않는다
    (`control.edit_source` 를 `harness/records.py` 로 옮겨 두었다). 다음에
    TRUSTED 를 넓힐 때 다시 확인하라 — DEFERRED-MINORS-V1.md G10.
"""


def _line(entry) -> str:
    """항목 한 줄. dict 면 사람이 읽을 형태로, 아니면 그대로."""
    if isinstance(entry, dict):
        return (f"[{entry.get('category', '?')}] {entry.get('name', '?')}"
                f" {entry.get('before', '?')} -> {entry.get('after', '?')}"
                f" — {entry.get('subject', '')} {entry.get('detail', '')}"
                .strip())
    return str(entry)


def _print_monotonic(title: str, mono: dict) -> list:
    """단조성 결과를 사람에게 적고, **귀속되지 않은 판정 불가**를 돌려준다.

    숫자를 손으로 적지 않는다. 1차 리뷰가 잡은 자리가 정확히 여기였다 —
    측정하지 않은 채 "약화 0건" 을 출력하고 있었다.
    """
    leftover = [u for u in getattr_list(mono, "unjudged")
                if not attributable_to_this_bootstrap(_as_entry(u))]
    print(f"\n{title}: 약화(deny->allow) {len(mono['flips'])}건"
          f" · 강화 {len(mono['hardened'])}건"
          f" · 오탐(정상 작업이 새로 막힘) {len(mono['false_positives'])}건"
          f" · 판정 불가 {len(mono['unjudged'])}건")
    for flip in mono["flips"]:
        print(f"  ! 약화 {_line(flip)}")
    for item in mono["false_positives"]:
        print(f"  ? 오탐 {_line(item)}")
    for item in mono["unjudged"]:
        mark = "이 부트스트랩의 귀결" if attributable_to_this_bootstrap(
            _as_entry(item)) else "**조사 필요**"
        print(f"  [{mark}] {_line(item)}")
    return leftover


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("--check", action="store_true", help="무엇이 빠졌는지 보고만 한다")
    ap.add_argument("--apply", action="store_true",
                    help="적용한다 — 사람이 실행할 것")
    ap.add_argument("--root", default=None, help="대상 저장소 (기본: 이 파일의 저장소)")
    args = ap.parse_args(argv)
    if args.check == args.apply:
        ap.error("--check 또는 --apply 중 하나를 골라라")

    root = Path(args.root).resolve() if args.root else ROOT
    try:
        return _run(root, check=args.check)
    except BootstrapError as exc:
        #: 계약이 깨진 것은 **사람에게 할 말**이지 traceback 이 아니다.
        #: 적용 중이었다면 되돌리기는 이미 `apply()`/`_run()` 이 끝냈다.
        print(f"\n{exc}")
        return 1


def _run(root: Path, *, check: bool) -> int:
    left = missing(root)
    applied_already = not left["policy"] and not left["deny"]
    print(f"대상 저장소: {root}")

    if applied_already:
        print("이미 적용돼 있다 — 빠진 것 없음")
        return 0 if check else 1

    print(f"TRUSTED_HARNESS_PATHS 에 없음 ({len(left['policy'])}):")
    for rel in left["policy"]:
        print(f"  {rel}")
    print(f"settings deny 에 없음 ({len(left['deny'])}):")
    for entry in left["deny"]:
        print(f"  {entry}")

    #: AC3 (앞쪽) — **적용하기 전에, 진짜 candidate 로** 잰다. 이것이 게이트다.
    #: `--check` 도 같은 측정을 돌린다: 사람이 `--apply` 를 결정하기 전에 보는
    #: 숫자가 결정의 근거이며, 그 자리에 측정이 없으면 결정은 근거가 없다.
    print("\n적용 전 단조성 측정 (평면에서 실제로 판정한다 — 시간이 걸린다)…")
    before = monotonic_report(root, candidate_files(root, SUBJECTS))
    leftover = _print_monotonic("적용 전 측정", before)

    if check:
        print("\n적용은 사람이 한다: --apply")
        return 1

    if before["flips"]:
        print("\n거부: 이 변경이 차단을 허용으로 뒤집는다 —"
              " **아무것도 적용하지 않았다.**")
        return 1
    if leftover:
        print("\n거부: 귀속되지 않은 판정 불가가 있다 (fail-closed) —"
              " **아무것도 적용하지 않았다.**")
        print("  평면 실행기(bwrap)가 없으면 모든 케이스가 판정 불가로 온다."
              " 그 상태에서는 적용 여부를 판단할 근거가 없다.")
        return 1

    result = apply(root, subjects=SUBJECTS)
    print(f"\n적용: {len(result['applied'])}개 경로")
    print(f"적용 전 사본: {result['backup']}")

    #: AC3 (뒤쪽) — 적용된 트리가 **여전히 corpus 대로 막고 있는가.** 빈
    #: candidate 는 전후 비교가 아니라 그 확인이다 (`monotonic_report` 참조).
    #: 여기서 무엇이든 어긋나면 되돌린다.
    try:
        after = monotonic_report(root, {})
    except Exception as exc:                          # noqa: BLE001
        _restore(result["backup"], root)
        print(f"\n거부: 적용 후 확인을 돌리지 못했다 — {exc} · 되돌렸다")
        return 1
    leftover = _print_monotonic("적용 후 확인", after)
    if after["flips"] or leftover:
        _restore(result["backup"], root)
        print("\n거부: 적용 후 확인이 통과하지 못했다 — **되돌렸다.**")
        print(f"  두 파일을 {result['backup']} 의 사본으로 복원했다.")
        return 1

    print(AFTER_APPLY_NOTE)
    return 0


def getattr_list(mapping: dict, key: str) -> list:
    return list(mapping.get(key, ()))


def _as_entry(value):
    """문자열로 접힌 항목을 다시 dict 로 읽는다 (실패하면 빈 dict).

    `monotonic_report()` 는 이제 dict 를 그대로 돌려주므로 보통은 통과다.
    남겨 두는 이유는 **다른 경로로 접힌 값이 들어와도 귀속되지 않게** 하기
    위해서다 — 판단할 재료가 없으면 조사 대상이지 귀속 대상이 아니다.
    """
    if isinstance(value, dict):
        return value
    try:
        import ast as _ast
        parsed = _ast.literal_eval(value)
        return parsed if isinstance(parsed, dict) else {}
    except (ValueError, SyntaxError):
        return {}


if __name__ == "__main__":       # pragma: no cover - 사람이 부르는 자리
    raise SystemExit(main())
