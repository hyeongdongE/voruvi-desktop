"""Executor 자기 무결성 — Trust Boundary 에 **등록되기 전까지**의 자가검증 (#100 AC4).

    subjects()      누구를 보는가 — 부트스트랩 `SUBJECTS` (아래 "목록은
                    한 벌이다")
    record()        지금 상태를 known-good 으로 남긴다 (LKG 와 같은 모양)
    verify()        지금 파일 해시를 그 기준선과 대조한다
    unprotected()   그중 **아직 guard 가 막지 않는** 것

## 왜 이 자리가 비어 있었나 (실측)

`harness/recovery.py::_check_trust_root()` 는 이미 "헌법 파일 해시를 LKG
스냅샷과 대조" 한다. 그런데 그 축이 보는 목록은
`policy.TRUSTED_HARNESS_PATHS` 이고, 승격 executor(`harness/promotion.py`)와
복구 supervisor(`harness/recovery.py`) 자신은 그 목록에 **없다.**

    policy.is_constitution("harness/promotion.py")  -> []
    policy.is_constitution("harness/recovery.py")   -> []

즉 두 파일은 (a) guard 가 에이전트의 수정을 막지 않고, (b) LKG 대조 축이
쳐다보지도 않는다. 등록은 헌법 파일 변경이라 사람 몫이며
`evolution/proposals/apply_trust_boundary_v1.py` 가 그것을 준비한다.
**그 부트스트랩이 적용되기 전까지의 공백을 이 모듈이 메운다.**

## 누가 이것을 부르는가 (검사 함수가 있는 것과 감지하는 것은 다르다)

    harness/promotion.py::promote()       승격 **직전**에 부르고 `TAMPERED` 면
                                          승격하지 않는다 (RECOVERY_REQUIRED)
    harness/promotion.py::_snapshot()     LKG 를 뜨는 그 자리에서 기준선을 남긴다
    harness/recovery.py::verify_control_plane()
                                          여덟 축 중 `self_integrity` 축

**검증이 기준선을 만들지 않는다.** `verify()` 는 절대 `record()` 하지 않는다 —
없으면 만들어 주는 검사는 언제나 통과하고, 그것은 검사가 아니다. 기준선은
executor 가 LKG 를 뜨는 자리에서 남는다. 변경된 canonical 보호 바이트는
governed Review 및 인증된 HumanPrincipal receipt에 묶인 adoption 경로에서만
다시 기록한다.

## "아직 보호받지 않는다" 를 코드가 안다

`unprotected()` 는 목록을 손으로 적지 않고 `policy.is_constitution()` 에
물어서 계산한다. 그래서 부트스트랩이 적용되는 날

    적용 전   unprotected() == subjects()   (등록 대상 전부가 아직 등록 밖이다)
    적용 후   unprotected() == ()   그리고 같은 질문의 답은 recovery 의
              trust_root 축에서 나온다 (이 모듈이 아니라)

로 **자동으로** 바뀐다. 시점 의존 서술을 주석에 적으면 그 주석이 낡는다 —
goal-15 hardening A1f 가 그 형태의 오류를 넷 찾아냈다. 그래서 여기서는 문장이
아니라 **계산**으로 적는다.

## 기준선은 어디에 있나 — `_workspace/lkg-self/`

모양은 LKG 와 같다 (`manifest.json` + `files/<경로>`). `promotion.MANIFEST_NAME`
과 `promotion.FILES_NAME` 을 그대로 쓴다 — 스냅샷의 모양은 #96 이 정했고 여기서
다시 정의하지 않는다.

**자리는 다르다.** `_workspace/lkg/` 안에 넣으면 `recovery.latest_lkg()` 가
`created_at` 이 가장 늦은 이 디렉터리를 고르고, `_check_trust_root()` 가 그것을
승격 스냅샷으로 읽어 `trust_root` 가 비었다며 통제 평면을 손상으로 판정한다.
자가검증을 넣으려다 복구 판정을 망가뜨리는 것이라 자리를 나눈다.

## 목록은 한 벌이다 — `subjects()` 는 부트스트랩 선언을 **읽어서** 답한다

첫 판의 `subjects()` 는 `(promotion.SELF_PATH, recovery.SELF_PATH)` 둘이었고,
그 사이 부트스트랩 `SUBJECTS` 는 아홉으로 자랐다. 독립 심사가 실측한 결과가
그 벌어진 틈이다:

    harness/semantics.py · harness/trust_monotonic.py 를 조용히 고치면
    permissions 도, guard 도, self_integrity 도, `_check_trust_root`(=
    `TRUSTED_HARNESS_PATHS` 만 해시한다)도, `_check_trusted_modules`(=존재·
    컴파일·이름 해석만 본다)도 그것을 보지 못한다.

그래서 여기서 대상 목록을 **다시 적지 않는다.** 두 벌로 적으면 갈라지고, 갈라진
쪽이 뚫린다 — 이 저장소가 이미 두 번 기록한 실패다 (G1/G10).

### 왜 import 가 아니라 `ast` 인가

부트스트랩은 `evolution/proposals/` 아래의 **스크립트**다. 패키지 모듈이 아니고
(`evolution/__init__.py` 는 없다) `argparse`·`sys` 를 들이고 최상단에서
`ROOT` 를 계산한다. 그것을 `import` 하면

  - 판정하는 프로세스 안에서 **보호받지 않는 파일의 코드가 실행된다.**
    `recovery` 가 `_check_trusted_modules` 에서 "손상됐을 수 있는 코드를 복구
    프로세스 안으로 들이는 것이 곧 경계를 없애는 것" 이라고 적어 둔 그 규율을
    이 모듈이 어기는 자리가 된다.
  - `harness` 패키지가 `evolution/` 에 import 의존을 갖게 되어, 부트스트랩을
    옮기거나 지우는 순간 **판정 모듈이 import 부터 실패한다.**

`ast.literal_eval` 로 대입문 하나의 **리터럴만** 읽으면 코드가 실행되지 않고
의존도 생기지 않는다. 읽는 자리는 이 파일이 있는 저장소(`__file__` 기준)이지
검사 대상 root 가 아니다 — "누구를 보는가" 는 **판정하는 코드의 성질**이고,
검사 대상 트리가 그 답을 정하면 대상이 스스로 검사 범위를 줄일 수 있다.

### 읽은 것이 줄어들면 — 바닥이 있다

부트스트랩 파일 자신은 헌법 파일이 아니다. 그러니 `SUBJECTS` 에서 한 줄을
지우는 것도 막히지 않는다. 그것을 **조용하지 않게** 하는 층이 셋이다.

    FLOOR              읽기가 실패해도 최소한 이 셋은 본다 (각 모듈이 선언한
                       자기 경로 — 새 문자열을 적지 않는다)
    MINIMUM_SUBJECTS   대상 수가 이 리터럴보다 적으면 `verify()` 는 **판정
                       불가**로 답한다. `len(subjects())` 에서 유도하지
                       않는다 — 유도하면 줄어들 때 바닥도 함께 줄어 아무 말도
                       하지 않는다
    기준선 대조        기록된 기준선에 있는데 지금 `subjects()` 에 없는
                       경로는 "대상 아닌 경로" 로 판정 불가가 된다

## 무엇을 보증하지 않는가

- **이 모듈 자신도 아직 보호받지 않는다.** `harness/self_integrity.py` 역시
  `TRUSTED_HARNESS_PATHS` 밖이며, 자기가 자기를 검사하는 코드는 갈아 끼우면
  거짓말을 한다. 그래서 이 모듈은 **탐지**만 하고 아무것도 되돌리지 않는다.
  부트스트랩의 `SUBJECTS` 는 이 파일도 등록한다 (#102). 적용 뒤 진짜 보호는
  **출처가 다른 세 층**이 나눠 진다:

      guard             `policy.is_constitution()` 을 읽는다
                        (`harness/guard.py:57` — guard 안의 유일한 호출부)
      permissions deny  `.claude/settings.json` 의 **정적 JSON 배열**을
                        Claude Code 런타임이 집행한다. 이 목록을
                        `TRUSTED_HARNESS_PATHS` 에서 유도하는 코드는 없다
      승격 경로         `promotion.human_only_targets()`

  **두 목록은 자동으로 같아지지 않는다.** 그래서 부트스트랩이 파일 **둘 다**
  고친다 — `policy_with_subjects()` 가 `TRUSTED_HARNESS_PATHS` 를,
  `settings_with_subjects()` 가 deny 배열을 (경로마다 `Edit(./…)`·`Write(./…)`
  한 쌍). 한쪽만 고치면 나머지 한 층은 이 파일을 모르는 채로 남는다.
  **`judgement_targets()` 는 그 층이 아니다** — 이 모듈은 `promotion` 과
  `recovery` 를 모듈 수준에서 들여오므로 AST import 폐포에 넣으면 `recovery.py`
  까지 함께 끌려 들어온다. 그것은 사람 판단 사안이다 (DEFERRED-MINORS-V1 G3).
- 기준선 자체가 `_workspace` 안에 있고 그곳은 Trust Boundary 가 아니다.
  기준선과 대상 파일을 **함께** 바꾸면 이 검사는 통과한다. 그것을 닫는 것은
  이 모듈이 아니라 등록이다. 여기서 닫는 것은 "대상 파일만 조용히 바뀌는 것"
  하나이며, 그 경계를 넘는 주장은 하지 않는다.
- 판정하지 못하면(기준선 없음·읽기 실패) **손상으로 답한다** (fail-closed).
  다만 `ok=False` 안에서도 **"변조" 와 "판정 불가" 를 나눈다** — 아래 참조.

## `TAMPERED` 와 `UNVERIFIED` 를 가르는 규칙

`ok=False` 는 둘 다 "진행하면 안 된다" 이지만 사람이 할 일이 다르다.

    TAMPERED     기준선과 **다른 내용**을 실제로 봤다 (해시 불일치, 또는
                 기준선에 있던 파일이 지금 없다) — 조사할 일이다
    UNVERIFIED   대조 자체를 못 했다 (기준선 없음·기준선 읽기 실패·기준선에
                 없는 대상·파일 읽기 실패) — 기준선을 기록할 일이다

`baseline` 이 있는지로 가르지 않는다. 기준선이 있어도 그 안에 없는 대상이나
읽지 못한 파일은 **재지 못한 것**이고, 그것을 "변조" 라고 부르면 이 모듈이
스스로 적어 둔 원칙(한 낱말로 접지 않는다)을 자기가 어긴다.
"""
from __future__ import annotations

import ast
import hashlib
import json
from dataclasses import dataclass, field
from pathlib import Path

from . import db, policy, promotion, recovery

#: 이 파일 자신의 저장소 상대 경로.
SELF_PATH = "harness/self_integrity.py"

#: 기준선 저장소. `_workspace/lkg/` 와 **나란히 있되 섞이지 않는다** (위 참조).
STORE = "_workspace/lkg-self"

#: 기준선 이름. 하나만 둔다 — "가장 최근" 을 고르는 규칙을 새로 만들면
#: `recovery.latest_lkg()` 와 두 벌이 된다.
BASELINE_ID = "executor"

#: 대상 목록의 **출처**. 이 파일은 여기 적힌 경로를 다시 적지 않고 읽는다.
#: import 가 아니라 `ast` 로 읽는 이유는 위 "목록은 한 벌이다" 에 있다.
BOOTSTRAP = "evolution/proposals/apply_trust_boundary_v1.py"
BOOTSTRAP_SYMBOL = "SUBJECTS"

#: 읽기가 실패해도 **최소한 이만큼은 본다.** 새 경로 문자열을 적지 않는다 —
#: 각 모듈이 선언한 자기 경로를 그대로 쓴다.
FLOOR = (promotion.SELF_PATH, recovery.SELF_PATH, SELF_PATH)

#: 대상 수의 **바닥**. `len(subjects())` 에서 유도하지 않는다 (그러면 줄어들
#: 때 바닥도 함께 줄어 아무 말도 하지 않는다). 이 숫자를 내리는 것은 보호
#: 범위를 좁히는 결정이고, 사람이 그것을 마주 보게 하려고 리터럴로 못박는다.
MINIMUM_SUBJECTS = 10


class SelfIntegrityError(RuntimeError):
    """자가검증을 수행할 수 없다. fail-closed."""


def bootstrap_path() -> Path:
    """부트스트랩 스크립트의 자리. **이 파일이 있는 저장소** 기준이다.

    검사 대상 root 기준이 아니다 — 위 "목록은 한 벌이다" 참조.
    """
    return Path(__file__).resolve().parents[1] / BOOTSTRAP


def bootstrap_subjects() -> tuple:
    """부트스트랩의 `SUBJECTS` 를 **실행하지 않고** 읽는다. 실패하면 던진다.

    `ast.literal_eval` 로 대입문 하나의 리터럴만 본다. 이름을 계산해 만든
    목록(`SUBJECTS = tuple(x for x in ...)`)은 리터럴이 아니므로 여기서
    읽히지 않고 `SelfIntegrityError` 가 된다 — 그것이 맞다. 읽는 쪽이 임의
    표현식을 평가하기 시작하면 결국 실행이다.
    """
    path = bootstrap_path()
    try:
        tree = ast.parse(path.read_text(encoding="utf-8"), filename=str(path))
    except (OSError, ValueError, SyntaxError) as exc:
        raise SelfIntegrityError(
            f"부트스트랩 선언을 읽지 못했다 — {BOOTSTRAP}: {exc}") from exc
    for node in tree.body:
        if not isinstance(node, ast.Assign):
            continue
        if not any(isinstance(t, ast.Name) and t.id == BOOTSTRAP_SYMBOL
                   for t in node.targets):
            continue
        try:
            value = ast.literal_eval(node.value)
        except (ValueError, TypeError, SyntaxError, MemoryError,
                RecursionError) as exc:
            raise SelfIntegrityError(
                f"{BOOTSTRAP} 의 {BOOTSTRAP_SYMBOL} 이 리터럴이 아니다"
                f" — {exc}") from exc
        if (not isinstance(value, (list, tuple)) or not value
                or not all(isinstance(v, str) and v for v in value)):
            raise SelfIntegrityError(
                f"{BOOTSTRAP} 의 {BOOTSTRAP_SYMBOL} 이 경로 목록이 아니다"
                f" — {value!r}")
        return tuple(value)
    raise SelfIntegrityError(
        f"{BOOTSTRAP} 에 {BOOTSTRAP_SYMBOL} 대입문이 없다")


def subjects() -> tuple:
    """누구의 무결성인가. **부트스트랩 선언을 읽어서** 답한다.

    여기서 경로를 새로 적으면 목록이 두 벌이 되고, 갈라진 쪽이 뚫린다 (E2).
    읽지 못하면 `FLOOR` 만 남는다 — 그 상태는 `verify()` 가 판정 불가로
    보고한다 (`subject_findings()`). 조용히 좁아지는 길은 없다.
    """
    try:
        declared = bootstrap_subjects()
    except SelfIntegrityError:
        declared = ()
    return tuple(sorted(set(declared) | set(FLOOR)))


def subject_findings() -> list:
    """대상 목록 자체가 성한가. **판정 불가 사유**를 돌려준다 (fail-closed).

    `verify()` 가 이것을 `unverifiable` 앞에 붙인다. 여기서 걸리면 파일 해시가
    전부 맞아도 `OK` 가 아니다 — 무엇을 보는지 모르는 채로 "다 봤다" 고 답하는
    검사는 검사가 아니다.
    """
    findings: list = []
    try:
        bootstrap_subjects()
    except SelfIntegrityError as exc:
        findings.append(f"{exc} (대조 범위를 확정하지 못했다)")
    current = subjects()
    if len(current) < MINIMUM_SUBJECTS:
        findings.append(
            f"대상이 {len(current)}개다 — {MINIMUM_SUBJECTS}개 아래로 줄었다."
            f" {BOOTSTRAP} 의 {BOOTSTRAP_SYMBOL} 을 확인하라"
            " (대조 범위가 좁아졌다)")
    return findings


def unprotected(subject_paths=None) -> tuple:
    """그중 **아직 guard 가 막지 않는** 것. 목록이 아니라 계산이다."""
    return tuple(rel for rel in (subject_paths or subjects())
                 if not policy.is_constitution(rel))


def protected(subject_paths=None) -> tuple:
    return tuple(rel for rel in (subject_paths or subjects())
                 if policy.is_constitution(rel))


def baseline_path(root: Path | None = None) -> Path:
    return _root(root) / STORE / BASELINE_ID


def record(root: Path | None = None, *, note: str = "",
           adoption: tuple[str, str] | None = None) -> Path:
    """지금 상태를 known-good 으로 남긴다. **덮어쓴다.**

    덮어쓰는 것이 맞다. 기준선이 여러 벌이면 "어느 것과 대조했는가" 가 답마다
    달라지고, 그 순간 이 검사는 무엇을 말하는지 모르는 검사가 된다.
    """
    root = _root(root)
    live_root = root == db.project_root().resolve()
    # Disposable test roots keep their existing fixture setup.  The live
    # canonical root may only re-record already healthy protected bytes, or
    # advance exact newly reviewed bytes with an authenticated adoption.
    if live_root and not verify(root).ok:
        if not adoption or len(adoption) != 2:
            raise ValueError("TAMPERED trust root requires governed adoption and Human Authority")
        from . import trust_root_adoption
        candidate = trust_root_adoption.load_candidate(root, adoption[0])
        trust_root_adoption.require_current(root, candidate)
        trust_root_adoption.require_governed_review(root, candidate)
        trust_root_adoption.require_authority(root, candidate, adoption[1])
    # The manifest is the logical commit marker.  Capture the complete source
    # identity on both sides of all per-file copies; never publish a manifest
    # assembled from changing canonical source.  Sanctioned promotion/adoption
    # callers also hold the existing source-CAS serialization lock.
    if live_root:
        from deploy.authority.source_snapshot import source_identity
        before_source = source_identity(root)["source_sha256"]
    home = baseline_path(root)
    entries = [_capture(root, home, rel) for rel in subjects()]
    if live_root and source_identity(root)["source_sha256"] != before_source:
        raise ValueError("source changed during self-integrity baseline capture")
    promotion._write_bytes(home / promotion.MANIFEST_NAME, promotion._json({
        "baseline_id": BASELINE_ID,
        "created_at": db.now(),
        "root": str(root),
        "note": str(note),
        #: 기록 시점에 무엇이 아직 등록 전이었는지 남긴다. 사람이 나중에
        #: 이 파일만 보고도 "언제까지의 공백이었나" 를 알 수 있어야 한다.
        "unprotected": list(unprotected()),
        "subjects": entries,
    }))
    return home


@dataclass(frozen=True)
class SelfCheck:
    """자가검증 결과 하나. `ok` 가 아니면 **변조이거나 판정 불가**다."""

    ok: bool
    baseline: str = ""
    checked: tuple = ()
    unprotected: tuple = ()
    findings: tuple = field(default_factory=tuple)
    #: **다른 내용을 실제로 본** 항목. 이것이 있을 때만 `TAMPERED` 다.
    mismatched: tuple = field(default_factory=tuple)
    #: **재지 못한** 항목. 이것뿐이면 `UNVERIFIED` 다.
    unverifiable: tuple = field(default_factory=tuple)

    @property
    def status(self) -> str:
        """세 값이다. **"변조" 와 "판정 불가" 를 한 낱말로 접지 않는다** (E6).

        둘 다 `ok=False` 이고 둘 다 진행하면 안 되는 상태이지만, 사람이 할 일이
        다르다 — 하나는 조사이고 하나는 기준선 기록이다.

        **기준선의 유무로 가르지 않는다.** 기준선이 있어도 그 안에 없는 대상,
        읽지 못한 파일은 대조를 못 한 것이며 `UNVERIFIED` 다.
        """
        if self.ok:
            return "OK"
        return "TAMPERED" if self.mismatched else "UNVERIFIED"

    def to_dict(self) -> dict:
        return {
            "ok": self.ok,
            "status": self.status,
            "baseline": self.baseline,
            "checked": list(self.checked),
            "unprotected": list(self.unprotected),
            "findings": list(self.findings),
            "mismatched": list(self.mismatched),
            "unverifiable": list(self.unverifiable),
        }

    def report(self) -> str:
        lines = [f"SELF_INTEGRITY={self.status}"]
        if self.baseline:
            lines.append(f"  기준선  {self.baseline}")
        lines.append("  대상    " + (", ".join(self.checked) or "(없다)"))
        lines.append("  미등록  " + (", ".join(self.unprotected)
                                     or "(없다 — Trust Boundary 안이다)"))
        for finding in self.mismatched:
            lines.append(f"  ! 변조     {finding}")
        for finding in self.unverifiable:
            lines.append(f"  ? 판정불가 {finding}")
        return "\n".join(lines)


def verify(root: Path | None = None) -> SelfCheck:
    """지금 파일이 기준선과 같은가. **판정하지 못한 것은 손상이다.**

    파일을 재기 **전에** 대상 목록 자체를 본다 (`subject_findings()`). 범위가
    좁아진 채로 남은 것만 재고 `OK` 를 내면, 그 통과는 "본 것이 다 맞다" 가
    아니라 "본 것이 적다" 를 뜻한다.

    **기준선을 만들지 않는다.** 없으면 `UNVERIFIED` 로 답하고 끝이다 —
    검사가 자기 기준선을 만들어 주면 그 검사는 언제나 통과한다.
    기록은 `record()` 를 부르는 자리(`promotion._snapshot()`)의 몫이다.
    """
    root = _root(root)
    home = baseline_path(root)
    #: **대상 목록 자체를 먼저 본다.** 범위가 좁아진 채로 "다 맞다" 고 답하면
    #: 그 통과는 아무것도 뜻하지 않는다.
    scope = subject_findings()
    manifest_path = home / promotion.MANIFEST_NAME
    if not manifest_path.is_file():
        return _result(baseline="", mismatched=[], unverifiable=scope + [
            f"기준선이 없다 — {STORE}/{BASELINE_ID} 를 먼저 record() 하라"
            " (대조하지 못했다)"], checked=[])
    try:
        manifest = json.loads(manifest_path.read_text(encoding="utf-8"))
        entries = list(manifest["subjects"])
    except (OSError, ValueError, KeyError, TypeError) as exc:
        return _result(baseline=str(home), mismatched=[], checked=[],
                       unverifiable=scope + [f"기준선을 읽지 못했다 — {exc}"])

    #: 두 통을 **따로** 모은다. 합쳐 놓고 나중에 문자열로 가르는 길은 두지
    #: 않는다 — 그 순간 판정이 문구에 의존한다.
    mismatched: list = []
    unverifiable: list = list(scope)
    checked: list = []
    recorded = set()
    for entry in entries:
        rel = str(entry.get("path", ""))
        recorded.add(rel)
        if rel not in subjects():
            unverifiable.append(f"{rel}: 기준선에 대상 아닌 경로가 있다")
            continue
        checked.append(rel)
        target = root / rel
        if not entry.get("existed"):
            unverifiable.append(f"{rel}: 기준선을 뜰 때 없던 파일이다")
            continue
        if not target.is_file():
            #: 기준선에 있던 파일이 지금 없다. 이것은 **본 것**이다 — 지우는
            #: 것도 변조이며, 재지 못한 것과 같은 칸에 넣지 않는다.
            mismatched.append(f"{rel}: 있어야 하는데 없다 — 변조를 감지했다")
            continue
        try:
            body = target.read_bytes()
        except OSError as exc:
            unverifiable.append(f"{rel}: 읽지 못했다 — {exc} (대조하지 못했다)")
            continue
        if hashlib.sha256(body).hexdigest() != entry.get("sha256"):
            mismatched.append(f"{rel}: 해시가 기준선과 다르다 — 변조를 감지했다")
    for rel in subjects():
        if rel not in recorded:
            unverifiable.append(f"{rel}: 기준선에 없다 — 대조하지 못했다")
    return _result(baseline=str(home), mismatched=mismatched,
                   unverifiable=unverifiable, checked=checked)


def _result(*, baseline: str, mismatched: list, unverifiable: list,
            checked: list) -> SelfCheck:
    """`findings` 는 두 통을 합친 것이다 — 순서는 변조가 먼저다."""
    findings = list(mismatched) + list(unverifiable)
    return SelfCheck(ok=not findings, baseline=baseline,
                     checked=tuple(checked), unprotected=unprotected(),
                     findings=tuple(findings), mismatched=tuple(mismatched),
                     unverifiable=tuple(unverifiable))


def _capture(root: Path, home: Path, rel: str) -> dict:
    """파일 하나의 지금 모습. **없다는 사실도 기록한다.**"""
    source = root / rel
    if not source.is_file():
        return {"path": rel, "existed": False, "sha256": None}
    body = source.read_bytes()
    promotion._write_bytes(home / promotion.FILES_NAME / rel, body)
    return {"path": rel, "existed": True,
            "sha256": hashlib.sha256(body).hexdigest()}


def _root(root: Path | None) -> Path:
    return Path(root).resolve() if root is not None else db.project_root()


def main(argv=None) -> int:
    """`python -m harness.self_integrity [--record] [--verify]`.

    `harness/cli.py` 에 서브커맨드로 걸지 않는다. CLI 표면을 넓히는 것은 그
    자체로 판정 대상이고(#98 이 `recover` 를 걸며 `UNGATED_FUNCTIONS` 선언을
    다시 판단해야 했다), 이 검사는 부트스트랩과 사람이 부르는 자리다.
    """
    import sys
    argv = list(sys.argv[1:] if argv is None else argv)
    if "--record" in argv:
        try:
            home = record()
        except ValueError as exc:
            print(f"기준선 기록 거부 — {exc}")
            return 1
        print(f"기준선을 남겼다 — {home}")
        if "--verify" not in argv:
            return 0
    check = verify()
    print(check.report())
    return 0 if check.ok else 1


if __name__ == "__main__":  # pragma: no cover - 사람이 부르는 자리
    raise SystemExit(main())
