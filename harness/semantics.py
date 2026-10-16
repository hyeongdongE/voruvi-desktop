"""Semantic delta — candidate 가 **무엇을 바꾸는지**를 AST 로 잰다.

## 왜 필요한가

지금까지 보호 파일의 implementation 수정은 전부 사람이 `--apply` 를 쳐서
들어갔다 (`apply_authority_enforcement.py` 외 9개). 그런데 그 열 번 모두
**semantic 을 바꾸지 않는 implementation 수정**이었다. 사람은 "게이트를 바꿀
것인가" 를 판단한 것이 아니라 스크립트를 실행했을 뿐이다. 그 사람 게이트는
authority 를 지키지 않고 처리량만 줄인다.

그래서 사람 게이트를 **파일 목록**에서 **semantic 축**으로 옮긴다.

    파일이 보호 대상인가        -> 자동 승격을 막는 이유가 되지 않는다
    semantic 이 바뀌는가        -> 이것만이 사람 몫이다

## 네 축

    SEMANTICS   상태와 전이 (company/state.py · harness/states.py)
    AUTHORITY   사람만 할 수 있는 일 · Trust Boundary 의 범위 · 승인의 정의
    GATE        무엇을 완료/전이 가능으로 볼 것인가
    EVIDENCE    무엇을 근거로 인정할 것인가 · 지문의 범위

다섯째 축 TRUST_WEAKENED 는 여기서 재지 않는다 - 그것은 정적 구조가 아니라
**판정의 단조성**이라 실행해야 알 수 있다 (`harness/trust_monotonic.py`).

## 심볼 하나만 보면 뚫린다 — 그리고 닫힘을 넓혀도 뚫린다

첫 판은 앵커 심볼의 정의문 하나씩만 지문으로 떴다. 독립 심사가 세 라운드에 걸쳐
**네 축 전부 NO 를 받으면서 실제 판정을 바꾸는** candidate 를 계속 만들어 냈다.

    1라운드  3종   `QUALITY.update({...})` 삭제 · 참조 상수 재정의 · private helper 무력화
    2라운드  8종   `globals().update` · `exec` · `setattr(sys.modules[...])` ·
                   `vars()[...]` · `global` + 부팅 호출 · import 리다이렉트 · `import *`
    3라운드  3종   별칭(`_a = ALLOWED; _a[k] = v`) · 모듈 객체
                   (`_sys.modules[__name__].__dict__.update(...)`) · `try:` 로 감싼 import

매번 줄었지만 **0 이 되지 않았다.** 방식이 열거였기 때문이다 - 파이썬이 모듈
전역을 바꾸는 방법은 우리가 세는 것보다 많다.

### 결정적인 실측: 정밀도의 대가를 이미 치르고 있었다

3라운드 심사가 잰 것이 판단을 뒤집었다. 열거를 늘리려고 넣은 규칙 둘
(`Store 뿌리가 이름이 아님` · `Attribute 뿌리가 이름이 아님`)은 **탐지 기여가 0**
이면서 `harness/policy.py` 의 닫힘을 **12/80 -> 56/80 문장**으로 부풀렸다.
`', '.join(...)` 같은 평범한 파이썬에 걸렸기 때문이다.

    닫힘의 정밀도를 지키려고 든 근거가 사라졌다.
    파일 전체 지문의 비용 70% 를 이미 치르면서, 건전성은 없었다.

## 그래서 무엇을 지문에 넣나: 앵커 파일의 **정규화된 모듈 전체**

주석·docstring·위치 정보만 빼고 **파일의 AST 전부**를 지문으로 뜬다.

    별칭       `_a = ALLOWED` 도 AST 다              -> 잡힌다
    모듈 객체  `_sys.modules[...]...update(...)` 도  -> 잡힌다
    중첩 import `try:` 로 감싸도 AST 다              -> 잡힌다
    아직 모르는 방법                                  -> **AST 이므로 잡힌다**

열거가 아니라 **구성으로** 성립한다. 세는 것을 그만두는 것이 이 결정의 요지다.

### 이 결정이 치르는 값 — 정직하게 적는다

앵커 파일 12개에 대한 **어떤 변경도** 사람에게 올라간다. `policy.py` 의 정규식
오타 수정 한 줄도 그렇다. 그것이 이 모듈이 없애려던 상황이라는 지적은 옳다.

다만 위 실측대로 그 비용의 70% 는 이미 치르고 있었고, 남은 30% 를 더 내는 대신
**"우리가 세지 못한 방법으로 게이트가 조용히 바뀔 수 있다" 는 위험을 0 으로**
만든다. 이 판정은 *무엇이 사람 없이 지나가도 되는가* 를 정하는 유일한 게이트다.
그런 자리에서 "대체로 맞다" 는 맞다가 아니다.

되찾는 길은 판정을 약하게 만드는 것이 아니라 **정의와 집행 구현을 파일로
나누는 것**이다 (`policy.py` 의 `HUMAN_ONLY` 와 정규식은 다른 성질의 코드다).
그것은 헌법 파일 구조를 바꾸는 일이라 사람 결정 사안이며 여기서 하지 않는다.

### 이 판정만으로는 충분하지 않다 (알려진 공백)

**파일 경계를 넘는 semantic 은 이 축이 보지 못한다.** 예: 완료 검증 `evaluate` 가
부르는 `harness/tasks.py::open_findings` 를 `return []` 로 만들면 "미해결
blocker 가 완료를 막는다" 가 사라지는데, 앵커 파일은 한 글자도 안 바뀐다.

앵커 파일 목록을 그 방향으로 계속 넓히면 결국 저장소 전체가 되어 자동화가 죽는다.
그래서 그 공백은 **정적 축이 아니라 행동 축**이 닫는다 - 게이트·권한·근거 판정을
candidate 적용 전후로 실제로 돌려 판정이 뒤집히는지 보는 corpus 다. 그것을 담을
`harness/trust_monotonic.py` 가 그것이다 — #95 가 만들었고 guard 에 쓰는 단조성 원리를
게이트·권한·근거 판정으로 넓힌다 (`open_findings` 같은 파일 경계 구멍은 그 축에
위임돼 있다). **이 축은 자동 승격의 유일한 근거가 아니다** — `harness/promotion.py` 가
정적 4축과 `TRUST_WEAKENED` 를 **항상 함께** 요구한다.

둘째 공백은 **import 가 어느 파일에 닿는가** 다. 앵커는 파일이지만 지키려는 것은
`import harness.states` 가 읽는 코드다. 그 둘이 어긋나는 방법 중 *저장소 안의
파일 하나로* 되는 것(`harness/states/__init__.py` 처럼 같은 모듈 이름을 차지하기)은
`_module_key` 가 닫았다. 그러나 `sys.path` 조작 · `.pth` · 부모 패키지의
`__init__.py` 처럼 **앵커 모듈 이름 밖에서** 해석 경로를 바꾸는 방법은 여전히
정적 축 밖이다 - 이것도 행동 축 몫이다.

## 왜 텍스트 diff 가 아닌가

주석·공백·docstring 이 바뀌었다고 사람을 부르면 자동 승격이 죽는다. 반대로
공백을 무시하는 diff 는 `frozenset({A, B})` 를 `frozenset({A, B, C})` 로 바꾼
것과 줄바꿈 위치를 바꾼 것을 같은 무게로 본다. 그래서 **의미 단위**로 잰다.

## fail-closed

앵커가 가리키는 심볼이 사라지거나 파일이 파싱되지 않거나 기준본을 읽지 못하면
**변경 있음**으로 본다. "읽지 못했다" 와 "안 바뀌었다" 는 다르다. 앵커 목록이
낡아 조용히 통과하는 일이 이 판정에서 가장 위험하다.

## candidate 코드를 실행하지 않는다

이 모듈은 `ast.parse()` 만 쓴다. import 하지 않는다. candidate 는 정의상
untrusted 이며, 신뢰 프로세스가 그것을 import 하는 순간 경계가 사라진다.
"""

from __future__ import annotations

import ast
import hashlib
import re
from dataclasses import dataclass, field
from pathlib import Path, PurePosixPath
from typing import Iterable, Mapping

#: 네 축. 순서는 보고 순서다.
AXES = ("SEMANTICS", "AUTHORITY", "GATE", "EVIDENCE")

#: candidate 의 한 항목이 **삭제**를 뜻하는 값.
DELETED = None

#: 다른 OS 의 절대 경로 모양. `Path.is_absolute()` 는 플랫폼마다 답이 달라서
#: 같은 정책이 기계에 따라 다르게 집행된다 (`harness/guard.py` 의 같은 주석 참조).
FOREIGN_ABSOLUTE = re.compile(r"^(?:[A-Za-z]:[\\/]|\\\\|/)")


class AnchorError(RuntimeError):
    """앵커를 읽지 못했다. 호출자는 이것을 **변경 있음**으로 다룬다."""


class CandidateKeyError(RuntimeError):
    """candidate 의 **항목**(경로 표기 또는 값)을 받아들일 수 없다. fail-closed.

    "무엇을 뜻하는지 확정할 수 없는 candidate" 는 판정하지 않고 거부한다.
    추측해서 답을 내면 그 추측이 우회로가 된다.
    """


@dataclass(frozen=True)
class Anchor:
    """(축, 파일, 심볼들). semantic 의 정의가 실제로 적혀 있는 자리."""

    axis: str
    path: str
    symbols: tuple

    def __post_init__(self):
        if self.axis not in AXES:
            raise ValueError(f"알 수 없는 축: {self.axis}")
        if not self.symbols:
            raise ValueError(f"심볼이 없는 앵커: {self.path}")


#: **단일 source of truth.** 새로 semantic 을 정의하는 심볼이 생기면 여기 넣는다.
#:
#: 여기 없는 심볼은 implementation 으로 취급되어 자동 승격 대상이 된다 - 다만
#: 앵커의 **닫힘**에 들어오면 함께 지켜진다(위 docstring 참조). 그래서 이 목록은
#: "의미의 뿌리" 만 적으면 되고, 뿌리에 닿는 것들은 자동으로 따라온다.
ANCHORS = (
    # ---- SEMANTICS: 상태와 전이 -------------------------------------------
    Anchor("SEMANTICS", "harness/states.py",
           ("ALL", "TERMINAL", "IN_FLIGHT", "ALLOWED", "can", "check")),
    Anchor("SEMANTICS", "company/state.py",
           ("ALL", "INITIAL", "TERMINAL", "ALLOWED", "can", "check")),
    # ---- AUTHORITY: 사람 몫 · Trust Boundary 범위 · 승인의 정의 -----------
    Anchor("AUTHORITY", "harness/policy.py",
           ("TRUSTED_HARNESS_PATHS", "CONSTITUTION", "ACTIVE_SKILLS",
            "ACTIVE_TOOLS", "ACTIVE_PATHS", "STAGED_TOOLS", "HUMAN_ONLY",
            "HUMAN_AUTHORITY", "HUMAN_AUTHORITY_SEGMENT", "is_constitution")),
    Anchor("AUTHORITY", "company/approvals.py",
           ("PRODUCTION_RELEASE", "SCALE_INVESTMENT", "MAJOR_PIVOT",
            "SHUT_DOWN", "SUBJECTS", "APPROVED", "REJECTED", "DECISIONS",
            "is_approved")),
    # ---- GATE: 무엇을 통과로 볼 것인가 ------------------------------------
    Anchor("GATE", "harness/gate.py", ("REQUIRED_KINDS", "evaluate")),
    Anchor("GATE", "company/gates.py",
           ("REQUIRED", "SUFFICIENCY", "NON_EMPTY", "QUALITY", "FRESHNESS",
            "FRESHNESS_NEEDS", "APPROVAL_REQUIRED", "required_for",
            "evaluate", "revalidate")),
    #: `QUALITY` 표가 **값으로 담는** 판정 함수들. 닫힘은 같은 파일 안에서만
    #: 따라가므로 이 둘은 앵커로 따로 세워야 한다 - 2차 심사가 실측했다:
    #: `design_quality.problems` 를 `return []` 로 비우면 `company/gates.py` 를
    #: 한 글자도 안 건드리고 품질 게이트가 사라진다.
    Anchor("GATE", "company/design/quality.py",
           ("REQUIRED_STATES", "MIN_TYPE_LEVELS", "MIN_COLOR_TOKENS",
            "MIN_SPACING_STEPS", "MIN_REUSE_SCREENS", "intent_verdict",
            "ux_verdict", "visual_verdict", "problems")),
    Anchor("GATE", "company/metrics/decision.py",
           ("OUTCOMES", "DECISION_OF", "NEEDS_APPROVAL", "assess",
            "launch_problems", "problems")),
    # ---- EVIDENCE: 무엇을 근거로 인정할 것인가 ----------------------------
    Anchor("EVIDENCE", "harness/validate.py",
           ("BLOCKING_SEVERITIES", "CHECKS", "CHECK_KIND", "evaluate")),
    Anchor("EVIDENCE", "harness/fingerprint.py",
           ("EXCLUDED_PREFIXES", "tracked_files", "worktree_fingerprint")),
    Anchor("EVIDENCE", "company/evidence.py",
           ("MODEL_ORIGINS", "is_model_origin", "is_supported", "problems")),
    Anchor("EVIDENCE", "company/freshness.py",
           ("DEPARTMENT", "SUBMITTED", "request_fingerprint", "problems")),
)


def anchored_paths() -> tuple:
    """앵커가 걸린 파일들. candidate 가 이 밖만 건드리면 네 축은 전부 NO 다."""
    return tuple(sorted({a.path for a in ANCHORS}))


# --------------------------------------------------------- 경로 표기 정규화


def normalize_key(raw) -> str:
    """candidate 의 키를 저장소 상대 경로로 굳힌다. **아니면 거부한다.**

    `./harness/gate.py` 와 `harness//gate.py` 는 같은 파일이다. 표기가 다르면
    앵커와 대조되지 않아 **게이트를 비운 candidate 가 네 축 전부 NO 로 통과한다** -
    1차 심사가 실측했다.

    `lstrip("./")` 을 쓰지 않는다. 그것은 문자 집합을 지우므로 `/etc/hosts` 가
    `etc/hosts` 가 된다 (`ACP-0005` §3 N5 의 함정).
    """
    text = str(raw).replace("\\", "/")
    if FOREIGN_ABSOLUTE.match(text):
        raise CandidateKeyError(f"거부: 절대 경로는 candidate 키가 될 수 없다 — {raw!r}")
    parts = [p for p in PurePosixPath(text).parts if p != "."]
    if not parts or ".." in parts:
        raise CandidateKeyError(f"거부: 저장소 밖을 가리키는 경로 — {raw!r}")
    return "/".join(parts)


def _module_key(path: str) -> str:
    """이 파일이 import 될 때 **차지하는 모듈 이름.**

    앵커는 파일 경로로 적혀 있지만 실제로 지키려는 것은 그 경로가 아니라
    `import harness.states` 가 읽는 코드다. 그 둘은 같지 않다.

        harness/states.py            -> harness.states
        harness/states/__init__.py   -> harness.states   (같은 모듈 이름)

    파이썬은 **패키지를 모듈보다 먼저 찾으므로** 후자를 얹으면 앵커 파일을 한
    글자도 건드리지 않고 `harness.states` 를 통째로 갈아 끼울 수 있다 - 4차 심사가
    런타임으로 실증했다(`can("READY","COMPLETED")` 가 False 에서 True 로 뒤집힌다).
    앵커 12개 파일 전부에 같은 방법이 통했다.

    확장자를 떼고 `__init__` 을 접는 **한 규칙**으로 성립한다. `X/__init__.py`
    `X/__init__.pyc` `X.so` `X.pyi` 처럼 모듈 이름을 차지하는 표기를 열거하지
    않는다 - 열거는 이 파일이 세 라운드에 걸쳐 그만둔 방식이다.
    """
    parts = list(PurePosixPath(path).parts)
    if not parts:
        return ""
    stem = PurePosixPath(parts[-1]).stem
    if stem == "__init__":
        parts = parts[:-1]
    else:
        parts[-1] = stem
    return ".".join(parts)


def _refuse_case_variant(key: str) -> None:
    """앵커와 **대소문자만 다른** 키는 거부한다.

    `Harness/Gate.py` 는 Windows·macOS 에서 `harness/gate.py` 와 같은 파일이고
    Linux 에서는 다른 파일이다. 4차 심사가 실측했다 -
    `compare(ROOT, {"Harness/Gate.py": <REQUIRED_KINDS 를 비운 gate.py>})` 가
    네 축 전부 NO 였다. `HARNESS/GATE.PY` `harness\\Gate.py` 도 같다.

    **소문자로 접어서 앵커에 맞추지 않는다.** 접으면 Linux 에서 정말로 다른
    파일인 candidate 를 앵커로 오인한다(거짓 양성이 아니라 오판이다). 반대로
    지나가게 두면 대소문자를 구분하지 않는 파일시스템에서 게이트가 조용히 비워진다.
    어느 쪽으로도 **판정할 수 없으므로 판정하지 않고 거부한다** - 이 모듈이
    답을 낼 수 없는 입력에 답을 내는 것이 우회로를 만드는 방식이다.
    (같은 저장소의 `policy.normalize` 는 `.lower()` 로 접는다. 그 쪽은 "이 명령이
    보호 경로를 건드리는가" 를 넓게 잡는 자리라 접는 쪽이 fail-closed 다.
    여기는 "무엇을 대조할 것인가" 라 접는 쪽이 fail-open 이다.)
    """
    folded = _module_key(key)
    for anchor in ANCHORS:
        target = _module_key(anchor.path)
        if folded != target and folded.lower() == target.lower():
            raise CandidateKeyError(
                f"거부: 앵커 {anchor.path} 와 대소문자만 다른 표기 — {key}")


def _candidate_items(candidate: Mapping) -> dict:
    """candidate 를 `{정규 경로: 값}` 으로 굳힌다. **애매한 항목은 거부한다.**

        표기 충돌  정규화 후 같은 경로가 되는 키가 둘이면 dict 는 마지막 것만
                   남긴다. `{"./harness/gate.py": <비운 것>, "harness/gate.py":
                   <원본>}` 이 NO 였다 - 적용기가 어느 쪽을 쓸지 판정이 모른다.
        대소문자   `_refuse_case_variant` 참조.
        값의 형    `str`/`bytes`/`DELETED` 가 아니면 무엇을 파싱할지 알 수 없다.
                   전에는 여기서 선언한 계약 대신 raw `TypeError` 가 샜다.
    """
    items: dict = {}
    for raw, value in candidate.items():
        key = normalize_key(raw)
        if value is not DELETED and not isinstance(value, (str, bytes)):
            raise CandidateKeyError(
                "거부: candidate 의 값은 소스(str·bytes) 이거나 DELETED 여야 한다"
                f" — {key} 가 {type(value).__name__}")
        if key in items:
            raise CandidateKeyError(f"거부: 같은 파일을 가리키는 키가 둘이다 — {key}")
        _refuse_case_variant(key)
        items[key] = value
    return items


# ------------------------------------------------------------- 정규화


def _strip_docstring(node: ast.AST) -> None:
    """함수·클래스의 첫 문자열 상수를 지운다. 설명이 바뀌었다고 부르지 않는다."""
    body = getattr(node, "body", None)
    if not body:
        return
    first = body[0]
    if isinstance(first, ast.Expr) and isinstance(first.value, ast.Constant) \
            and isinstance(first.value.value, str):
        node.body = body[1:]


class _Normalize(ast.NodeTransformer):
    """비교에서 빼는 것: docstring · 위치 정보. **그 외에는 아무것도 안 뺀다.**"""

    def visit_Module(self, node):
        self.generic_visit(node)
        _strip_docstring(node)
        return node

    def visit_FunctionDef(self, node):
        self.generic_visit(node)
        _strip_docstring(node)
        return node

    visit_AsyncFunctionDef = visit_FunctionDef

    def visit_ClassDef(self, node):
        self.generic_visit(node)
        _strip_docstring(node)
        return node


def _dump(node: ast.AST, path: str) -> str:
    """정규화한 AST 덤프. **왕복 실패도 앵커 오류로 다룬다.**"""
    try:
        clone = _Normalize().visit(ast.parse(ast.unparse(node)))
        return ast.dump(clone, annotate_fields=True, include_attributes=False)
    except (SyntaxError, ValueError, TypeError, RecursionError,
            AttributeError) as exc:
        raise AnchorError(f"{path}: 문장을 정규화하지 못했다 — {exc}") from exc


# ------------------------------------------------- 앵커 심볼의 존재 확인


def _bound_names(tree: ast.Module) -> set:
    """이 모듈이 만드는 이름들. **중첩된 자리까지 본다.**

    앵커가 가리키는 심볼이 사라졌는지 보기 위한 것이다. 지문에는 쓰지 않는다 -
    지문은 모듈 전체를 뜨므로 이름 목록이 따로 필요 없다.
    """
    names: set = set()
    for node in ast.walk(tree):
        if isinstance(node, (ast.Import, ast.ImportFrom)):
            names |= {
                (alias.asname or alias.name.split(".")[0])
                for alias in node.names if alias.name != "*"
            }
        elif isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef, ast.ClassDef)):
            names.add(node.name)
        elif isinstance(node, ast.Global):
            names |= set(node.names)
        elif isinstance(node, ast.Name) and isinstance(node.ctx, (ast.Store, ast.Del)):
            names.add(node.id)
        elif isinstance(node, (ast.Subscript, ast.Attribute)) \
                and isinstance(node.ctx, (ast.Store, ast.Del)):
            root = _root_name(node)
            if root:
                names.add(root)
    return names


def _root_name(node: ast.AST) -> str | None:
    """`X`, `X[k]`, `X.a.b` 의 뿌리 이름."""
    while isinstance(node, (ast.Subscript, ast.Attribute)):
        node = node.value
    return node.id if isinstance(node, ast.Name) else None


def anchor_digest(source: str, path: str, symbols: Iterable[str]) -> dict:
    """앵커 하나의 지문 — **정규화한 모듈 전체.**

    심볼 목록은 두 가지에만 쓴다.

        1. 앵커가 낡았는지 (심볼이 사라졌으면 fail-closed)
        2. 사람이 읽을 보고 ("무엇이 바뀌었나")

    판정은 모듈 전체 지문이 한다. 그래서 이 함수에는 "무엇이 의미에 닿는가" 를
    세는 코드가 없다 - 세는 순간 세지 못한 것이 생기기 때문이다.
    """
    symbols = tuple(symbols)
    try:
        tree = ast.parse(source, filename=path)
    except (SyntaxError, ValueError) as exc:
        #: `ValueError` 는 널바이트다. 이 저장소가 선언한 대상 인터프리터인 3.10 은
        #: `ValueError` 로, 실제 실행 중인 3.12 는 `SyntaxError` 로 올린다 - 어느
        #: 쪽이든 계약은 `AnchorError` 여야 한다. raw 예외가 새면 호출자의
        #: fail-closed 처리를 지나친다.
        #:
        #: **정직하게 적는다: 이 갈래는 3.12 에서 변이 검사로 잡히지 않는다.**
        #: `ValueError` 를 빼도 3.12 에서는 테스트가 전부 통과한다(널바이트가
        #: `SyntaxError` 이므로). 그래도 지운다는 결론이 되지 않는 이유는, 3.10 에서는
        #: `test_a_null_byte_is_fail_closed` 가 이 갈래 없이 실패하기 때문이다 -
        #: "테스트가 지키지 못하는 방어 코드" 가 아니라 "이 인터프리터에서 실행되지
        #: 않는 갈래" 다.
        raise AnchorError(f"{path}: 파싱 실패 — {exc}") from exc

    missing = [name for name in symbols if name not in _bound_names(tree)]
    if missing:
        raise AnchorError(f"{path}: 앵커 심볼이 없다 — {missing}")

    digest = hashlib.sha256(_dump(tree, path).encode("utf-8")).hexdigest()

    per_symbol = {}
    for name in symbols:
        own = [_dump(node, path) for node in tree.body
               if name in _defined_by(node)]
        per_symbol[name] = hashlib.sha256(
            "\n".join(own).encode("utf-8")).hexdigest()

    return {"digest": digest, "symbols": per_symbol}


def _defined_by(node: ast.stmt) -> frozenset:
    """이 최상위 문장이 만드는 이름 — **보고 전용.**

    판정에 쓰지 않으므로 완전할 필요가 없다. 완전하지 않아도 되는 자리와
    완전해야 하는 자리를 섞지 않는 것이 이 파일이 세 라운드에 걸쳐 배운 것이다.
    """
    if isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef, ast.ClassDef)):
        return frozenset({node.name})
    names = set()
    for sub in ast.walk(node):
        if isinstance(sub, ast.Name) and isinstance(sub.ctx, (ast.Store, ast.Del)):
            names.add(sub.id)
        elif isinstance(sub, (ast.Subscript, ast.Attribute)) \
                and isinstance(sub.ctx, (ast.Store, ast.Del)):
            root = _root_name(sub)
            if root:
                names.add(root)
        elif isinstance(sub, ast.Call) and isinstance(sub.func, ast.Attribute):
            root = _root_name(sub.func)
            if root:
                names.add(root)
    return frozenset(names)


# --------------------------------------------------------------- 판정


@dataclass
class AxisVerdict:
    axis: str
    changed: bool
    reasons: list = field(default_factory=list)

    def line(self) -> str:
        return f"{self.axis}_CHANGED={'YES' if self.changed else 'NO'}"


@dataclass
class Delta:
    axes: dict
    touched: list = field(default_factory=list)

    @property
    def changed_axes(self) -> list:
        return [a for a in AXES if self.axes[a].changed]

    @property
    def human_required(self) -> bool:
        return bool(self.changed_axes)

    def report(self) -> str:
        lines = [self.axes[a].line() for a in AXES]
        for axis in AXES:
            for reason in self.axes[axis].reasons:
                lines.append(f"  ! [{axis}] {reason}")
        return "\n".join(lines)


def compare(baseline_root: Path, candidate: Mapping) -> Delta:
    """candidate 를 baseline 에 얹었을 때 네 축이 바뀌는가.

    `candidate` 는 `{저장소 상대 경로: 새 내용 또는 DELETED}` 다. 여기 없는
    파일은 baseline 그대로다. 키 표기는 정규화하며, 받아들일 수 없는 항목은
    `CandidateKeyError` 로 **거부한다** — 표기가 애매한 키(절대 경로·저장소 밖·
    대소문자 변형·같은 파일 두 번)와 소스가 아닌 값이다. 조용히 무시하거나
    추측하면 그 자체가 우회로가 된다 (`_candidate_items` 참조).

    앵커 파일뿐 아니라 **앵커와 같은 모듈 이름을 차지하는 파일**도 그 앵커의
    축으로 센다 (`_module_key` 참조).

    **파일을 읽기만 한다.** candidate 를 디스크에 적용하지 않는다 - 판정이
    적용의 부작용을 남기면 판정이 아니다.
    """
    baseline_root = Path(baseline_root).resolve()
    normalized = _candidate_items(candidate)
    verdicts = {a: AxisVerdict(axis=a, changed=False) for a in AXES}
    touched = sorted(normalized)

    by_module: dict = {}
    for key in normalized:
        by_module.setdefault(_module_key(key), []).append(key)

    for anchor in ANCHORS:
        verdict = verdicts[anchor.axis]
        #: 앵커 파일이 아니면서 앵커와 **같은 모듈 이름**을 차지하는 키
        #: (`harness/states.py` 에 대한 `harness/states/__init__.py`).
        #: 앵커 파일은 한 글자도 안 바뀌므로 지문 대조로는 잡히지 않는다 -
        #: **경로가 candidate 에 있다는 사실만으로** 판정한다.
        #:
        #: 값이 `DELETED` 여도 같다. 기준 저장소에 그 패키지가 있으면 삭제가 곧
        #: import 대상 교체이고, 없으면 **없는 파일의 삭제를 선언한 candidate** 라
        #: 적용기의 동작이 정의돼 있지 않다(오류·무시·빈 디렉터리). 무엇이 될지
        #: 모르는 것을 "안 바뀐다" 로 읽는 것이 이 판정에서 가장 위험하다. 정상적인
        #: candidate 가 이 경로를 담는 일 자체가 없으므로 거짓 양성 비용은 0에 가깝다.
        for other in sorted(by_module.get(_module_key(anchor.path), ())):
            if other == anchor.path:
                continue
            verdict.changed = True
            verdict.reasons.append(
                f"{other} 가 {anchor.path} 의 모듈 이름"
                f"({_module_key(anchor.path)})을 차지한다"
                " — import 가 앵커 파일 대신 이것을 읽는다")
        if anchor.path not in normalized:
            continue                      # candidate 가 안 건드린 파일
        new_source = normalized[anchor.path]
        if new_source is DELETED:
            verdict.changed = True
            verdict.reasons.append(f"{anchor.path} 를 삭제한다")
            continue
        base_file = baseline_root / anchor.path
        try:
            old_source = base_file.read_text(encoding="utf-8")
        except OSError as exc:
            verdict.changed = True
            verdict.reasons.append(f"{anchor.path}: 기준본을 읽지 못했다 — {exc}")
            continue
        try:
            old = anchor_digest(old_source, anchor.path, anchor.symbols)
            new = anchor_digest(new_source, anchor.path, anchor.symbols)
        except AnchorError as exc:
            verdict.changed = True
            verdict.reasons.append(str(exc))
            continue
        if old["digest"] == new["digest"]:
            continue
        verdict.changed = True
        named = [name for name in anchor.symbols
                 if old["symbols"][name] != new["symbols"][name]]
        for name in named:
            verdict.reasons.append(f"{anchor.path}:{name} 의 정의가 바뀐다")
        if not named:
            #: 앵커 심볼의 정의문은 그대로인데 파일이 바뀐 경우. 별칭·모듈 객체·
            #: 중첩 import 처럼 **정의문 밖에서 의미를 바꾸는 방법**이 여기 걸린다.
            verdict.reasons.append(
                f"{anchor.path}: 앵커 심볼의 정의문 밖이 바뀐다"
                " (별칭·모듈 객체·중첩 import 등)")

    return Delta(axes=verdicts, touched=touched)


def verify_anchors(root: Path) -> list:
    """앵커 목록이 현재 저장소와 맞는가. **낡은 앵커를 조용히 통과시키지 않는다.**

    앵커 파일이 이름을 바꾸거나 심볼이 사라지면 `compare` 는 그 앵커를 조용히
    건너뛴다 (candidate 에 그 경로가 없으므로 대조할 것이 없다). 그 fail-open 을
    막는 것이 이 함수뿐이다 - 그래서 문제를 **한 줄도 삼키지 않는다.**

    control plane 점검(`harness/recovery.py`)이 이것을 부른다 - #97 이 그 모듈을
    만들면서 `verify_control_plane()` 의 `anchors` 축이 이 함수를 쓴다.
    """
    problems = []
    root = Path(root).resolve()
    for anchor in ANCHORS:
        path = root / anchor.path
        try:
            source = path.read_text(encoding="utf-8")
        except OSError as exc:
            problems.append(f"{anchor.path}: 읽지 못했다 — {exc}")
            continue
        try:
            anchor_digest(source, anchor.path, anchor.symbols)
        except AnchorError as exc:
            problems.append(str(exc))
    return problems
