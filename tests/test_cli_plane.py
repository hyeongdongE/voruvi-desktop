"""#98 — 승격(#96)·복구(#97) 를 CLI 로 배선한 것에 대한 테스트.

여기서 고정하는 것은 셋이다.

1. **종료 코드가 셋으로 갈린다** — 0 성공 / 1 실패(거부·오류) / 2
   HUMAN_REQUIRED. 거부와 사람 판단을 같은 코드로 내면 자동화가 "사람이 몇 번
   불려 나왔는가" 를 셀 수 없다 (#99 시나리오 F).
2. **CLI 는 지름길을 만들지 않는다** — 검사는 전부 `promotion.register()` /
   `promotion.promote()` / `recovery.invoke()` 안에 있고, CLI 는 그 함수를
   거치기만 한다. `promotion.UNGATED_FUNCTIONS` 셋은 명령줄 어디에도 없다.
3. **기존 CLI 는 그대로다** — `harness/cli.py` 는 모든 harness 명령이 지나가는
   자리이고 #95 의 표적 #3 이 겨냥한 파일이다. 새 서브커맨드를 더할 뿐이다.

`ast` 로 보는 단언에는 언제나 **변이 확인**을 붙인다. 그물이 살아 있지 않으면
"없다" 는 단언은 공짜로 통과한다.

## 그물이 무엇을 보고 무엇을 못 보는가

round 1 의 그물은 `promotion.rollback` 과 맨이름 `rollback` 두 표기만 봤고,
`pm = _promotion(); pm.rollback(...)` 을 배선한 명령이 전체 회귀를 통과했다.
round 2 의 그물은 **호출 자리**(`ast.Call.func`)만 봤고, 한 줄 담아 두는
`op = pm.rollback; op(...)` 이 그대로 빠져나갔다. 수신자를 따라가는 방식은 이름
하나마다 구멍이 하나씩 생기고, 호출 자리만 보는 방식은 표기 하나마다 구멍이
하나씩 생긴다. 그래서 여기서는 **네 축을 각각 다른 방식으로** 닫는다.

    이름   `called_names()`         부르거나 **읽는** 이름 자체를 본다 —
                                    수신자가 무엇이든, 별칭이든, 한 줄 담아
                                    두든, 문자열 상수로 계산했든 같다
    import `deferred_harness_imports()`  함수 안에서 부르는 harness import 는
                                    모듈 전체를 부르는 두 줄뿐이다 — 이름을 골라
                                    오거나 중간 모듈을 세우는 길이 닫힌다
    표면   `subparsers()`           `recover` 가 아는 서브커맨드는 고정 표의
                                    다섯뿐이고 핸들러는 하나다
    관문   `invoke_sites()`         `recovery.invoke()` 를 부르는 자리는 그
                                    핸들러 하나뿐이다 — 표 밖에서 능력 이름을
                                    적는 길이 닫힌다

**닫히지 않은 것** (실측으로 확인한 것만 적는다):

- **값으로 계산한 이름** — 수신자를 다른 이름에 담은 뒤 `getattr(pm, args.what)`
  `vars(pm)[args.what]` 로 꺼내 부르기. 이름이 소스에 문자열로 없으므로 `ast`
  로는 볼 수 없다. 승격·복구 모듈을 직접 수신자로 하는 형태는
  `computed_dispatch_sites()` 가 막지만, 한 번 담아 두면 그 밖이다.
  `harness/cli.py` 에 그렇게 쓸 이유가 있는 자리가 없다는 것은 리뷰가 본다.
- **선언되지 않은 표면 사용** — `test_the_cli_stays_inside_the_declared_promotion_surface`
  와 `..._reaches_the_supervisor_only_through_invoke` 는 `promotion.x` `recovery.x`
  라는 **표기**를 본다. 수신자를 담으면(`pm = _promotion(); pm.snapshot(...)`)
  안 보인다. 이 축이 막는 것은 게이트 우회가 아니라 선언 밖 표면의 확산이다.
- **이름 축은 `harness/cli.py` 한 파일 위에서만 돈다.** `forbidden_calls()` 는
  `CLI_SOURCE` 를 받는다. 그래서 "게이트에 닿는 이름은 표기와 무관하게 잡는다"
  는 **그 파일 안에서만** 참이고, 다른 파일에는 이름 축이 아예 없었다.
  `harness/` 나머지를 덮는 것은 아래 1b 의 모듈 단위 뒷그물
  (`modules_naming_ungated()`)이고, 그것이 보는 이름은 `UNGATED_FUNCTIONS`
  **와** `CAPABILITIES` 둘 다다 (`backstop_names()`).

  능력을 뒷그물에 넣은 이유는 관문 축이 능력을 보지 않기 때문이다. 실측:
  `ungated_paths()` 의 표적은 `promotion.<UNGATED_FUNCTIONS>` 뿐이라
  `cli._sneak_entry -> tasks._sneak_capability -> recovery.kill_worker` 를
  심어도 도달 축·관문 절단 축·`cli` 이름 축·미룬 import 축이 전부 초록이었다
  (뒷그물만 `stray=['tasks']` 로 붉어진다). 능력 일곱 중 `invoke` 뒤에서
  `promotion` 으로 내려가는 둘(`restore_last_known_good` `rollback_candidate`)
  만 도달 축에 보였고, 그것도 능력이라서가 아니라 **표적이 게이트 없는
  함수라서** 보인 것이다.

  **뒷그물도 모듈 단위다.** 허용 모듈(`promotion` `recovery`) 안에 같은
  모양을 심으면 아무 축도 붉어지지 않는다 — 실측으로 확인했다
  (`modules_naming_ungated()` 참고).
"""

from __future__ import annotations

import ast
import collections
import contextlib
import inspect
import io
import os
import shutil
import tempfile
import unittest
from pathlib import Path
from unittest import mock

from harness import cli, db, promotion, recovery, tasks

from tests.support import TempRepo

ROOT = Path(__file__).resolve().parents[1]
HARNESS_DIR = ROOT / "harness"
CLI_PATH = ROOT / "harness" / "cli.py"
CLI_SOURCE = CLI_PATH.read_text(encoding="utf-8")


# ============================================================ ast 도구

def call_targets(source: str) -> set:
    """소스에서 **실제로 호출되는** 이름. `a.b.c` 처럼 점으로 잇는다.

    `tests/test_recovery.py::call_targets` 와 같은 방식이다 — 같은 질문에 두
    가지 답을 만들지 않는다.
    """
    def dotted(node) -> str:
        if isinstance(node, ast.Name):
            return node.id
        if isinstance(node, ast.Attribute):
            base = dotted(node.value)
            return f"{base}.{node.attr}" if base else node.attr
        return ""

    tree = ast.parse(source)
    return {dotted(n.func) for n in ast.walk(tree) if isinstance(n, ast.Call)}


def module_level_harness_imports(source: str) -> set:
    """**모듈 최상단** import 중 `harness` 패키지 안을 가리키는 이름.

    함수·클래스 안의 import 는 import 시점에 실행되지 않으므로 세지 않는다.
    `tests/test_promotion.py::_module_level_harness_imports` 와 같은 규칙이다.
    """
    tree = ast.parse(source)
    names: set = set()

    def visit(body):
        for node in body:
            if isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef,
                                 ast.ClassDef)):
                continue
            if isinstance(node, ast.ImportFrom):
                module = node.module or ""
                if node.level == 1 and not module:
                    names.update(a.name for a in node.names)
                elif node.level == 1:
                    names.add(module.split(".")[0])
                elif module == "harness":
                    names.update(a.name for a in node.names)
                elif module.startswith("harness."):
                    names.add(module.split(".")[1])
            elif isinstance(node, ast.Import):
                for alias in node.names:
                    if alias.name.startswith("harness."):
                        names.add(alias.name.split(".")[1])
            for field in ("body", "orelse", "finalbody"):
                visit(getattr(node, field, []) or [])
            for handler in getattr(node, "handlers", []) or []:
                visit(handler.body)

    visit(tree.body)
    return names


def called_names(source: str) -> set:
    """소스가 **부르거나 읽는** 이름 전부. `(이름, 소스에 적힌 표기)` 의 쌍.

    **수신자를 해석하지 않는다.** `promotion.rollback()` 도 `pm.rollback()` 도
    `_promotion().rollback()` 도 이름은 똑같이 `rollback` 이다. 수신자를
    따라가려 하면 별칭·중간 변수·재대입마다 새 구멍이 생긴다 — round 1 의 그물이
    `promotion.X` 와 맨이름만 봤고, 한 줄 담아 부르는 `pm = _promotion();
    pm.rollback(...)` 이 그대로 빠져나갔다.

    보는 자리는 셋이다.

    1. **호출 자리** — `promotion.rollback()` `pm.rollback()` `rollback()`
       `t["rollback"]()`.
    2. **속성을 읽는 자리** — `op = pm.rollback` 다음의 `op(...)` 은 호출
       자리에 이름을 남기지 않는다. round 2 의 blocker 가 이 형태였다: 호출
       자리만 보는 그물은 `Attribute` 가 `Call.func` 가 아니면 못 본다. 읽는
       자리를 같이 보면 담아 두기·`[pm.rollback][0]()`·`partial(pm.rollback)`
       이 규칙 하나에 걸린다.
    3. **이름을 문자열 상수로 넘기는 자리** — `getattr(x, "rollback")`,
       `vars(x)["rollback"]()`, `operator.methodcaller("rollback")(x)`. 상수
       끼리 이은 것(`"roll" + "back"`)까지 본다.

    남는 한계 둘. **이것은 여기서 닫히지 않는다:**

    - **값으로 계산한 이름** — `getattr(pm, args.what)` `vars(pm)[args.what]`.
      이름이 소스에 문자열로 적혀 있지 않으므로 어떤 이름 그물로도 볼 수 없다.
      수신자가 승격·복구 모듈 자신인 형태는
      `test_the_cli_does_not_dispatch_by_computed_name` 이 따로 막지만, 수신자
      까지 한 번 담아 두면 그 밖이다. `harness/cli.py` 에 그렇게 쓸 이유가
      있는 자리가 없다는 것은 리뷰가 본다.
    - **이름을 바꿔 끼운 간접 호출** — 다른 모듈이 감싸 다른 이름으로 내주면
      이름은 아무것도 말해 주지 않는다. 그 축은 이름이 아니라 import 쪽에서
      닫는다 (`deferred_harness_imports`).

    이름만 보는 대가로 무관한 동명 메서드·속성이 오탐이 된다. 오탐은 그물을
    느슨하게 해서가 아니라 `cli.NAME_COLLISIONS` 선언으로 없앤다.
    """
    def dotted(node) -> str:
        if isinstance(node, ast.Name):
            return node.id
        if isinstance(node, ast.Attribute):
            base = dotted(node.value)
            return f"{base}.{node.attr}" if base else node.attr
        return ""

    def const_str(node):
        """소스에 상수로 적힌 문자열. 이은 상수까지 본다. 아니면 `None`."""
        if isinstance(node, ast.Constant) and isinstance(node.value, str):
            return node.value
        if isinstance(node, ast.BinOp) and isinstance(node.op, ast.Add):
            left, right = const_str(node.left), const_str(node.right)
            if left is not None and right is not None:
                return left + right
        return None

    #: 이름을 **문자열로 받아** 그 이름을 꺼내는 것들. `{부르는 것: 이름 자리}`.
    #: `operator.methodcaller("rollback")(pm)` 은 호출 자리에 `rollback` 이
    #: 없지만 이름은 소스에 상수로 적혀 있다.
    by_constant = {"getattr": 1, "methodcaller": 0, "attrgetter": 0}

    found: set = set()
    for node in ast.walk(ast.parse(source)):
        if isinstance(node, ast.Attribute):
            # **속성을 읽는 것 자체가 이름이다.** `op = pm.rollback` 다음
            # `op(...)` 은 호출 자리에 이름을 남기지 않는다 — round 2 는 이
            # 형태로 배선한 명령을 전체 회귀에 통과시켰다. 읽는 자리를 같이
            # 보면 담아 두기·첨자·`partial` 이 규칙 하나에 걸린다.
            found.add((node.attr, dotted(node)))
        if not isinstance(node, ast.Call):
            continue
        func = node.func
        callee = ""
        if isinstance(func, ast.Attribute):
            found.add((func.attr, dotted(func)))
            callee = func.attr
        elif isinstance(func, ast.Name):
            found.add((func.id, func.id))
            callee = func.id
        elif isinstance(func, ast.Subscript):
            picked = const_str(func.slice)
            if picked is not None:
                found.add((picked, f"[{picked!r}]"))
        position = by_constant.get(callee)
        if position is not None and len(node.args) > position:
            picked = const_str(node.args[position])
            if picked is not None:
                found.add((picked, f"{callee}(..., {picked!r})"))
    return found


#: 이 파일이 불러서는 안 되는 이름 전부.
#:
#: 게이트를 하나도 거치지 않고 canonical 을 바꾸는 셋(#96)과, Supervisor 의
#: 능력 전부(#97). 능력은 `recovery.invoke()` 라는 관문 하나를 거쳐야 하므로
#: 직접 부르는 자리가 있으면 그 자체가 관문을 비켜 간 것이다. `invoke` 는
#: 능력이 아니라 `SUPPORT_SURFACE` 라 여기 없다.
FORBIDDEN_NAMES = (frozenset(promotion.UNGATED_FUNCTIONS)
                   | frozenset(recovery.CAPABILITIES))


def forbidden_calls(source: str, *, collisions=None) -> set:
    """소스가 부르는 `FORBIDDEN_NAMES`. **선언된 이름 충돌만** 빼 준다."""
    excused = set(cli.NAME_COLLISIONS if collisions is None else collisions)
    return {name for name, written in called_names(source)
            if name in FORBIDDEN_NAMES and written not in excused}


def collision_complaint(dotted: str) -> str:
    """선언된 이름 충돌 예외 하나를 대조한다. 문제가 없으면 빈 문자열.

    예외 목록은 그물에 뚫는 구멍이다. 구멍마다 "이것은 정말 다른 함수다" 를
    **매번 실제 객체로** 확인한다 — 목록에 한 줄 적는 것으로 통과되면 목록이
    곧 우회로가 된다.
    """
    root, _, attr = dotted.rpartition(".")
    if not root:
        return f"{dotted}: 수신자가 없다 — 맨이름은 예외가 될 수 없다"
    if root in ("promotion", "recovery", "_promotion", "_recovery"):
        return f"{dotted}: 승격·복구 모듈 자신은 예외가 될 수 없다"
    if root not in module_level_harness_imports(CLI_SOURCE):
        return f"{dotted}: {root} 은 이 파일의 최상단 harness import 가 아니다"
    target = getattr(getattr(cli, root, None), attr, None)
    if not callable(target):
        return f"{dotted}: 부를 수 있는 것이 아니다"
    for owner in (promotion, recovery):
        if target is getattr(owner, attr, None):
            return f"{dotted}: {owner.__name__}.{attr} 과 같은 객체다"
    if dotted not in {written for _name, written in called_names(CLI_SOURCE)}:
        return f"{dotted}: 이 파일이 부르지 않는다 — 죽은 예외"
    return ""


def computed_dispatch_sites(source: str) -> list:
    """승격·복구 모듈에서 **이름을 계산해** 꺼내는 자리. `(줄, 함수)` 의 목록.

    `called_names()` 는 소스에 상수로 적힌 이름만 본다. `getattr(pm, n)`
    `vars(pm)[n]` 처럼 이름이 **값**이면 그 이름이 소스 어디에도 없으므로 어떤
    이름 그물로도 볼 수 없다. 그래서 승격·복구 모듈을 수신자로 하는 그 두 형태
    자체를 금지한다.

    남는 구멍은 **수신자까지 다른 이름에 담은 뒤** 계산해 부르는 것이다
    (`pm = _promotion()` 다음의 `getattr(pm, args.what)` `vars(pm)[args.what]`).
    수신자가 `promotion`·`_promotion` 이 아니면 여기서 안 보이고, 이름이 값이라
    `called_names()` 에서도 안 보인다 — `ast` 로는 닫히지 않는 형태다. 이
    파일에 그럴 이유가 있는 자리가 없으므로 리뷰가 보는 몫으로 남긴다.
    """
    forbidden = {"promotion", "recovery", "_promotion", "_recovery"}
    sites: list = []
    for node in ast.walk(ast.parse(source)):
        if not isinstance(node, ast.Call):
            continue
        if not (isinstance(node.func, ast.Name)
                and node.func.id in ("getattr", "vars")):
            continue
        first = node.args[0] if node.args else None
        while isinstance(first, ast.Attribute):
            first = first.value
        root = ""
        if isinstance(first, ast.Name):
            root = first.id
        elif isinstance(first, ast.Call) and isinstance(first.func, ast.Name):
            root = first.func.id
        if root in forbidden:
            sites.append((node.lineno, node.func.id))
    return sites


def deferred_harness_imports(source: str) -> list:
    """**함수·클래스 안에서** harness 패키지를 부르는 import 전부.

    `(감싼 이름, 적힌 그대로)` 의 목록이다. `module_level_harness_imports()`
    는 최상단만 보므로, 한 줄 들여쓰면 그 그물 밖으로 나간다. 이름 그물도
    `from .promotion import rollback as _r` 처럼 **이름을 골라 별칭으로**
    끌어오면 빠져나간다 — 부르는 이름이 `_r` 이 되기 때문이다.

    그래서 미룬 import 는 형태 자체를 고정한다: 모듈 전체를 부르는 **네
    줄뿐이고**, 그 넷은 `_promotion()` `_recovery()` `_durable()` `_governor()`
    안에 있다 (뒤의 둘은 ACP-0011 이 실행 경로를 배선하며 들어왔다). 중간
    wrapper 모듈을 함수 안에서 부르는 길도 같이 닫힌다.
    """
    tree = ast.parse(source)
    found: list = []

    def touches_harness(node) -> bool:
        if isinstance(node, ast.ImportFrom):
            return node.level > 0 \
                or (node.module or "").split(".")[0] == "harness"
        return any(a.name.split(".")[0] == "harness" for a in node.names)

    def visit(node, scope):
        for child in ast.iter_child_nodes(node):
            if isinstance(child, (ast.FunctionDef, ast.AsyncFunctionDef,
                                  ast.ClassDef)):
                inner = child.name
            else:
                inner = scope
            if scope is not None \
                    and isinstance(child, (ast.Import, ast.ImportFrom)) \
                    and touches_harness(child):
                found.append((scope, ast.unparse(child)))
            visit(child, inner)

    visit(tree, None)
    return found


def invoke_sites(source: str) -> list:
    """`invoke(...)` 를 부르는 자리 전부. `(감싼 함수, 첫 인자를 적은 그대로)`.

    `recovery.invoke()` 는 **이름으로** 능력을 고른다. `recover` 서브트리는
    고정 표(`cli.RECOVER_CAPABILITIES`)를 거치지만 그 밖에서 부르는 자리에는
    아무 제약이 없었다 — `promotions rollback` 이
    `rec.invoke("rollback_candidate", …)` 를 부르는 변이가 round 2 를
    살아남았다. `invoke()` 가 이름을 검증하므로 게이트 우회는 아니지만,
    표면에 두지 않기로 **선언한** 능력(`rollback_candidate`
    `create_disposable_replica`)이 명령줄에 열린다.

    이름이 상수인지 변수인지는 보지 않는다. 부르는 **자리**를 세면 상수든
    `args.what` 이든 한 규칙에 걸린다.
    """
    found: list = []

    def visit(node, scope):
        for child in ast.iter_child_nodes(node):
            if isinstance(child, (ast.FunctionDef, ast.AsyncFunctionDef,
                                  ast.ClassDef)):
                inner = child.name
            else:
                inner = scope
            if isinstance(child, ast.Call):
                func = child.func
                name = func.attr if isinstance(func, ast.Attribute) \
                    else getattr(func, "id", "")
                if name == "invoke":
                    first = child.args[0] if child.args else None
                    found.append((scope, "" if first is None
                                  else ast.unparse(first)))
            visit(child, inner)

    visit(ast.parse(source), None)
    return found


# ============================================== 1. 게이트 없는 함수는 CLI 밖

class UngatedSurfaceTest(unittest.TestCase):
    """`UNGATED_FUNCTIONS` 셋은 축·검증·리뷰를 하나도 거치지 않고 canonical 을
    바꾼다. 그중 하나라도 명령줄에 놓이면 #96 의 게이트 전체가 우회 가능해진다.
    """

    def sneak(self, *lines: str) -> str:
        """이 파일에 함수를 하나 더한 변이 소스."""
        return CLI_SOURCE + "\n\ndef _sneak(args):\n" \
            + "".join(f"    {line}\n" for line in lines)

    def test_the_cli_calls_none_of_the_forbidden_names(self):
        self.assertEqual(forbidden_calls(CLI_SOURCE), set())

    def test_the_declaration_still_names_three_functions(self):
        """그물이 빈 목록 위에서 도는 것을 막는다."""
        self.assertEqual(set(promotion.UNGATED_FUNCTIONS),
                         {"apply_candidate", "rollback", "recover_incomplete"})

    def test_the_net_covers_both_declarations_and_not_the_gate(self):
        """막는 이름은 두 선언에서 그대로 나온다 — 손으로 적은 목록이 아니다."""
        self.assertLessEqual(set(promotion.UNGATED_FUNCTIONS), FORBIDDEN_NAMES)
        self.assertLessEqual(set(recovery.CAPABILITIES), FORBIDDEN_NAMES)
        self.assertNotIn("invoke", FORBIDDEN_NAMES)
        self.assertIn("invoke", recovery.SUPPORT_SURFACE)

    def test_a_mutation_that_adds_a_module_call_is_caught(self):
        for name in promotion.UNGATED_FUNCTIONS:
            mutated = self.sneak("from . import promotion",
                                 f"return promotion.{name}(_root())")
            with self.subTest(name=name):
                self.assertIn(name, forbidden_calls(mutated))

    def test_a_mutation_that_holds_the_module_in_a_variable_is_caught(self):
        """round 1 이 놓친 형태다 — 한 줄 담아 두면 표기가 `pm.rollback` 이 된다.

        수신자 이름은 무엇이든 될 수 있으므로(`pm` `p` `x`) 수신자를 보는 그물은
        이름 하나마다 구멍이 하나씩 생긴다. 여기서 보는 것은 수신자가 아니라
        **불리는 이름**이다.
        """
        for name in promotion.UNGATED_FUNCTIONS:
            for receiver in ("pm", "p", "그것"):
                mutated = self.sneak(f"{receiver} = _promotion()",
                                     f"return {receiver}.{name}(_root())")
                with self.subTest(name=name, receiver=receiver):
                    self.assertIn(name, forbidden_calls(mutated))

    def test_a_mutation_that_binds_the_attribute_to_a_name_is_caught(self):
        """round 2 가 놓친 형태다 — 한 줄 담으면 호출 자리에 이름이 없다.

        `op = pm.rollback` 의 `pm.rollback` 은 `Assign.value` 이지 `Call.func`
        가 아니다. 호출 자리만 보는 그물은 여기서 아무것도 못 본다. 담아 두는
        표기는 얼마든지 만들 수 있으므로(변수·첨자·`partial`) 표기마다 규칙을
        더하는 대신 **속성을 읽는 자리 자체**를 본다.
        """
        for name in sorted(FORBIDDEN_NAMES):
            for lines in (
                ("pm = _promotion()", f"op = pm.{name}", "return op(_root())"),
                (f"op = _promotion().{name}", "return op(_root())"),
                ("rec = _recovery()", f"table = {{'go': rec.{name}}}",
                 "return table['go'](root=_root())"),
                ("import functools", "pm = _promotion()",
                 f"return functools.partial(pm.{name})(_root())"),
                ("pm = _promotion()", f"return [pm.{name}][0](_root())"),
            ):
                with self.subTest(name=name, form=lines[-1]):
                    self.assertIn(name, forbidden_calls(self.sneak(*lines)))

    def test_the_same_form_does_not_hide_the_gate_or_the_pipeline(self):
        """담아 두는 형태로 함께 비켜 갔던 두 자리 — `invoke()` 관문(#97 AC1)과
        승격 파이프라인(#96). 이름 축은 어느 관문인지 구분하지 않는다.
        """
        for lines, expected in (
            (("rec = _recovery()", "op = rec.kill_worker",
              "return op(root=_root(), worker=args.worker)"), "kill_worker"),
            (("pm = _promotion()", "f = pm.apply_candidate",
              "return f(_root(), args.candidate)"), "apply_candidate"),
        ):
            with self.subTest(expected=expected):
                self.assertEqual(
                    forbidden_calls(self.sneak(*lines))
                    - forbidden_calls(CLI_SOURCE), {expected})

    def test_a_mutation_that_calls_the_value_immediately_is_caught(self):
        for name in promotion.UNGATED_FUNCTIONS:
            mutated = self.sneak(f"return _promotion().{name}(_root())")
            with self.subTest(name=name):
                self.assertIn(name, forbidden_calls(mutated))

    def test_a_mutation_that_imports_the_name_itself_is_caught(self):
        """이름을 골라 가져와 맨이름으로 불러도 부르는 이름은 그대로다."""
        for name in promotion.UNGATED_FUNCTIONS:
            mutated = self.sneak(f"from .promotion import {name}",
                                 f"return {name}(_root())")
            with self.subTest(name=name):
                self.assertIn(name, forbidden_calls(mutated))

    def test_a_mutation_that_calls_a_capability_under_any_receiver_is_caught(self):
        """A3·A4·A7 — 능력 함수는 `invoke()` 를 거치지 않으면 잡힌다."""
        for name in recovery.CAPABILITIES:
            forms = (
                ("rec = _recovery()", f"return rec.{name}(root=_root())"),
                (f"return _recovery().{name}(root=_root())",),
                ("from . import recovery as r",
                 f"return r.{name}(root=_root())"),
                (f"from .recovery import {name}",
                 f"return {name}(root=_root())"),
            )
            for lines in forms:
                with self.subTest(name=name, form=lines[-1]):
                    self.assertIn(name, forbidden_calls(self.sneak(*lines)))

    def test_a_mutation_that_computes_a_constant_name_is_caught(self):
        """이름을 계산해도 **상수**면 잡힌다 — `getattr` · 첨자 · 동적 import."""
        for name in sorted(FORBIDDEN_NAMES):
            for line in (
                f'return getattr(_promotion(), "{name}")(_root())',
                f'return getattr(pm, "{name}")(_root())',
                f'return vars(_promotion())["{name}"](_root())',
                f'return importlib.import_module("harness.promotion").{name}()',
                f'return operator.methodcaller("{name}")(_promotion())',
                f'return operator.methodcaller("{name}", _root())(pm)',
                f'return operator.attrgetter("{name}")(pm)(_root())',
                f'return getattr(pm, "{name[:3]}" + "{name[3:]}")(_root())',
            ):
                with self.subTest(name=name, line=line):
                    self.assertIn(name, forbidden_calls(self.sneak(line)))

    def test_the_wired_command_that_survived_round_one_is_caught(self):
        """리뷰가 실제로 배선해 전체 회귀를 통과시킨 변이 그대로.

        **이 파일이 지금 무엇을 부르는지와 무관하게** 재려고 차집합으로 본다.
        위의 `test_the_cli_calls_none_of_the_forbidden_names` 가 현재 상태를
        재는 자리고, 여기서 재는 것은 "그물이 이 형태에 반응하는가" 뿐이다.
        """
        wired = CLI_SOURCE + (
            "\n\ndef cmd_promotions_rollback(args) -> int:\n"
            "    pm = _promotion()\n"
            "    home = _root() / pm.LKG_DIR / args.promotion_id\n"
            "    return EXIT_OK if pm.rollback(_root(), home) else EXIT_FAIL\n")
        self.assertEqual(forbidden_calls(wired) - forbidden_calls(CLI_SOURCE),
                         {"rollback"})

    def test_the_wired_command_that_survived_round_two_is_caught(self):
        """리뷰가 실제로 배선해 전체 회귀(2248건)를 통과시킨 변이 그대로 (R1).

        `--help` 에 나오고 실행하면 `promotion.rollback()` 안까지 들어가는
        `promotions rollback <id>` 였다. 차집합으로 재므로 이 파일이 지금
        무엇을 부르는지와 무관하다.
        """
        wired = CLI_SOURCE + (
            "\n\ndef cmd_promotions_rollback(args) -> int:\n"
            "    pm = _promotion()\n"
            "    op = pm.rollback\n"
            "    home = _root() / pm.LKG_DIR / args.promotion_id\n"
            "    return EXIT_OK if op(_root(), home) else EXIT_FAIL\n")
        self.assertEqual(forbidden_calls(wired) - forbidden_calls(CLI_SOURCE),
                         {"rollback"})

    def test_the_wired_recover_command_that_survived_round_one_is_caught(self):
        """`recover rollback` 배선본 — 표를 안 거치고 능력을 직접 부른다."""
        wired = CLI_SOURCE + (
            "\n\ndef cmd_recover_rollback(args) -> int:\n"
            "    from .recovery import rollback_candidate\n"
            "    report = rollback_candidate(args.promotion_id, root=_root())\n"
            "    return EXIT_OK if report.ok else EXIT_FAIL\n")
        self.assertEqual(forbidden_calls(wired) - forbidden_calls(CLI_SOURCE),
                         {"rollback_candidate"})

    def test_reading_an_unrelated_attribute_is_not_flagged(self):
        """오탐 확인 — 속성 읽기를 같이 보는 대가가 어디까지인지 잰다.

        막는 이름과 다른 이름은 읽어도 걸리지 않는다. 이 파일이 실제로 쓰는
        형태(`getattr(args, name)` · 지역 함수를 인자로 넘기기)도 그대로다.
        """
        for line in ("return promotion.DELETED",
                     "return pm.CANDIDATES_DIR",
                     "handler = args.fn",
                     "return getattr(args, args.what)()"):
            with self.subTest(line=line):
                self.assertEqual(forbidden_calls(self.sneak(line)),
                                 forbidden_calls(CLI_SOURCE))

    def test_the_declared_name_collisions_are_real_collisions(self):
        """예외 목록은 구멍이다. 구멍마다 실제 객체로 대조한다."""
        self.assertTrue(cli.NAME_COLLISIONS)
        for dotted in cli.NAME_COLLISIONS:
            with self.subTest(dotted=dotted):
                self.assertEqual(collision_complaint(dotted), "")
                self.assertIn(dotted.rpartition(".")[2], FORBIDDEN_NAMES,
                              "막는 이름이 아닌 것은 예외로 적을 필요가 없다")

    def test_a_collision_entry_cannot_excuse_the_real_call(self):
        """예외로 적는 것만으로는 통과되지 않는다 — 대조가 먼저 막는다."""
        for dotted in ("pm.rollback", "rollback", "promotion.rollback",
                       "_promotion().rollback", "db.rollback"):
            with self.subTest(dotted=dotted):
                self.assertNotEqual(collision_complaint(dotted), "")

    def test_removing_the_collision_declaration_would_flag_the_call(self):
        """오탐이 진짜 있다 — 예외가 없으면 이 파일이 실패한다."""
        self.assertEqual(forbidden_calls(CLI_SOURCE, collisions=())
                         - forbidden_calls(CLI_SOURCE), {"rollback"})

    def test_the_cli_stays_inside_the_declared_promotion_surface(self):
        """`promotion.<이름>` 으로 **적힌** 호출은 선언된 표면 안이다.

        **여기까지만 본다** — 이것은 표기를 보는 단언이다. 수신자를 담으면
        (`pm = _promotion(); pm.snapshot(...)`) 여기서는 안 보인다. 실측:
        `pm.record_decision(...)` `pm.snapshot(...)` 을 더해도 이 집합은 그대로다.
        수신자를 따라가면 이름 하나마다 구멍이 생기고, 표면 전체를 이름만으로
        보면 무관한 동명 메서드가 전부 오탐이 된다 — 그 값을 치를 만한 축이
        아니다. 이 단언이 막는 것은 게이트 우회가 아니라 **선언되지 않은 표면이
        명령줄로 새어 나가는 것**이고, 게이트에 닿는 이름
        (`UNGATED_FUNCTIONS`)은 `forbidden_calls()` 가 표기와 무관하게 잡는다.
        """
        called = {name.split(".", 1)[1] for name in call_targets(CLI_SOURCE)
                  if name.startswith("promotion.")}
        allowed = set(promotion.CLI_SURFACE) | set(cli.PROMOTION_READ_ONLY)
        self.assertLessEqual(called, allowed,
                             "CLI_SURFACE 밖의 승격 함수를 명령줄로 내주고 있다")
        self.assertTrue(called, "이 파일이 promotion 을 전혀 부르지 않는다")

    def test_the_declared_read_only_exception_is_not_a_gate_bypass(self):
        """예외는 선언돼야 하고, 선언된 예외도 게이트를 건너뛰면 안 된다."""
        for name in cli.PROMOTION_READ_ONLY:
            with self.subTest(name=name):
                self.assertNotIn(name, promotion.UNGATED_FUNCTIONS)
                self.assertNotIn(name, promotion.CLI_SURFACE)
                self.assertTrue(callable(getattr(promotion, name)))

    def test_the_cli_reaches_the_supervisor_only_through_invoke(self):
        """`recovery.<이름>` 으로 적힌 호출은 `invoke()` 하나다 (#97 AC1).

        **이것은 표기를 보는 단언이다** — 수신자를 `rec` 로 바꾸면 여기서는 안
        보인다. 실측: `pm.record_decision(...)` 처럼 담아 부르는 형태는 이
        집합에 나타나지 않는다. 이름을 바꿔도 잡히는 것은 위의
        `forbidden_calls` 쪽이고(능력 전부가 그 그물 안이다), 이 단언이 더해
        주는 것은 `SUPPORT_SURFACE` 까지 포함해 "모듈 이름으로 부르는 자리가
        `invoke` 뿐" 이라는 더 좁은 사실이다. `invoke` 를 **어디서** 부르는지는
        `invoke_sites()` 가 따로 본다.
        """
        reached = {name.split(".", 1)[1] for name in call_targets(CLI_SOURCE)
                   if name.startswith("recovery.")}
        self.assertEqual(reached, {"invoke"})

    def test_a_mutation_that_calls_a_capability_through_the_module_is_caught(self):
        """이 그물이 잡는 것은 모듈 이름을 그대로 쓴 형태다."""
        mutated = CLI_SOURCE + (
            "\n\ndef _sneak(args):\n"
            "    recovery = _recovery()\n"
            "    return recovery.restore_last_known_good(root=_root())\n")
        reached = {name.split(".", 1)[1] for name in call_targets(mutated)
                   if name.startswith("recovery.")}
        self.assertNotEqual(reached, {"invoke"})

    def test_the_cli_does_not_dispatch_by_computed_name(self):
        self.assertEqual(computed_dispatch_sites(CLI_SOURCE), [],
                         f"{CLI_PATH.name} 이 이름을 계산해 부른다")

    def test_a_mutation_that_computes_the_name_from_a_value_is_caught(self):
        """상수가 아니라 **값**으로 이름을 만드는 형태를 실제로 재 본다."""
        for line in ('return getattr(_promotion(), args.what)(_root())',
                     'return getattr(promotion, args.what)(_root())',
                     'return vars(_promotion())[args.what](_root())',
                     'return vars(recovery)[args.what](_root())'):
            with self.subTest(line=line):
                self.assertNotEqual(
                    computed_dispatch_sites(self.sneak(line)), [])

    def test_the_scan_leaves_unrelated_receivers_alone(self):
        """오탐 확인 — `getattr(args, name)` 은 이 파일이 실제로 쓰는 형태다."""
        self.assertIn("getattr(args, name)", CLI_SOURCE)
        self.assertEqual(
            computed_dispatch_sites(self.sneak(
                'return getattr(args, args.what)()')), [])


# ================================ 1b. 그 그물을 **전이적으로** 넓힌다 (#106)

def module_files(pkg: Path) -> dict:
    """`{모듈 이름: 파일}`. 백업본(`guard.py.pre-*`)은 `*.py` 가 아니라 빠진다."""
    return {path.stem: path for path in sorted(Path(pkg).glob("*.py"))
            if path.stem != "__init__"}


def literal(path: Path, symbol: str):
    """모듈 최상단 대입문의 **리터럴**을 실행 없이 읽는다.

    변이 확인은 저장소 **사본**에서 돈다. 사본의 선언을 canonical 에서 import 해
    읽으면 그 사본에 무엇이 적혔든 답이 같아지고, 변이가 그물에 보이지 않는다.
    """
    tree = ast.parse(Path(path).read_text(encoding="utf-8"))
    for node in tree.body:
        if isinstance(node, ast.Assign) and any(
                isinstance(t, ast.Name) and t.id == symbol
                for t in node.targets):
            return ast.literal_eval(node.value)
    raise AssertionError(f"{path} 에 {symbol} 대입문이 없다")


def _aliases(tree, modules: dict) -> dict:
    """이 파일 안에서 **harness 를 가리키는 이름**. `{이름: 모듈 또는 모듈.함수}`.

    함수 안의 import 도 센다 — 이 저장소는 순환을 피하려고 실제로 그렇게 쓴다
    (`recovery._check_self_integrity` 의 `from . import self_integrity`).
    """
    found: dict = {}

    def take(module: str, alias: ast.alias) -> None:
        found[alias.asname or alias.name] = module

    for node in ast.walk(tree):
        if isinstance(node, ast.ImportFrom):
            base = node.module or ""
            if node.level and not base:
                for alias in node.names:
                    if alias.name in modules:
                        take(alias.name, alias)
            else:
                short = base.split(".", 1)[1] if base.startswith("harness.") \
                    else (base if node.level else "")
                if base == "harness":
                    for alias in node.names:
                        if alias.name in modules:
                            take(alias.name, alias)
                elif short in modules:
                    for alias in node.names:
                        take(f"{short}.{alias.name}", alias)
        elif isinstance(node, ast.Import):
            for alias in node.names:
                if alias.name.startswith("harness."):
                    short = alias.name.split(".", 1)[1]
                    if short in modules:
                        take(short, alias)
    return found


def call_graph(pkg: Path) -> dict:
    """`harness/` 안의 **함수 사이 호출 그래프**. 노드는 `모듈.함수` 다.

    `harness/cli.py` 한 파일의 직접 호출만 보던 그물이 #104 의 실제 경로
    (`cli -> recovery.invoke -> restore_last_known_good ->
    promotion.recover_incomplete -> promotion.rollback`)를 통째로 놓쳤다.
    그물이 파일 경계에서 끝나면 한 칸 건너뛰는 것으로 언제나 빠져나갈 수 있다.

    ## 간선을 어떻게 만드는가

        모듈 별칭    `from . import promotion` `from . import trust_monotonic as tm`
                     뒤의 `promotion.rollback` `tm.judge` -> `promotion.rollback`
                     `trust_monotonic.judge`
        이름 import  `from .promotion import rollback` 뒤의 맨이름 `rollback`
        같은 파일    맨이름이 그 파일의 최상위 함수면 그 함수로 잇는다

    호출 자리(`Call`)만이 아니라 **이름을 읽는 자리**(`op = pm.rollback`)도
    간선으로 센다 — `called_names()` 가 같은 이유로 그렇게 한다.

    ## 이 걸음이 **볼 수 없는 것** (완전하다고 말하지 않는다)

    - **값으로 계산한 이름** — `getattr(mod, name)` `globals()[name]`
      `vars(mod)[name]`. 정적으로는 무엇이 불리는지 알 수 없다. 그중
      `recovery.invoke()` 하나는 모듈이 dispatch 표(`CAPABILITIES`)를 **선언**
      하므로 아래에서 모델로 넣는다. **선언되지 않은 동적 dispatch 는 이
      그물에 보이지 않는다.**
    - **콜백·고차 함수** — 함수를 인자로 넘겨 호출자가 부르는 형태.
    - **수신자 해석을 하지 않는다 — 그래서 놓치는 모양이 있다.** 간선은
      `Attribute` 의 `.value` 가 **import 로 들어온 이름**일 때만 생긴다
      (`_aliases`). 아래 둘은 실측으로 확인한 사각지대다 — 다음 사람이 손으로
      확인해야 할 변이가 무엇인지 이름을 붙여 둔다.

      * **중간 모듈에서의 별칭 재대입** — `from . import promotion` 뒤의
        `pm = promotion` `pm.rollback(root)`. `pm` 은 `ast.Import` /
        `ast.ImportFrom` 에서 오지 않으므로 `aliases` 에 없고, 간선이 생기지
        않는다. 이 파일 머리말의 round 1 변이가 정확히 이 모양이다.
      * **메서드 한 칸 건너뛰기** — `promotion.rollback(root)` 을 부르는 것이
        클래스 **메서드**이고, 밖에서 `_Runner().go(root)` 로 닿는 형태.
        `<모듈>.go -> promotion.rollback` 간선은 생기지만 `ClassDef` 이름은
        `local` 에 없어 `_Runner().go` 쪽이 아무것도 잇지 않는다 — CLI 에서
        **도달하지 않는 것으로 보인다.** `harness/` 에는 클래스 메서드가
        실제로 많다.

      메서드와 최상위 함수 이름이 같으면 같은 노드가 되므로 없는 경로를
      보고할 수도 있다(오탐). 선언 목록이 그 오탐을 흡수한다. 위 두 모양은
      **이 도달 축에서 닫히지 않는다** — 아래 `modules_naming_ungated()`
      뒷그물이 모듈 단위로 대신 잡는다. **선언되지 않은 모듈에 심었을
      때만이다.** 뒷그물의 답은 모듈 단위라 `promotion.py` `recovery.py`
      처럼 이미 "허용" 인 모듈 안에 심으면 아무것도 잡지 못한다 — 실측:
      `recovery.py` 안의 `pm = promotion; pm.rollback(root)` 은 도달 축과
      뒷그물 둘 다 조용하고, 같은 자리에 곧이곧대로 `promotion.rollback(root)`
      이라 적은 형태만 도달 축이 선언되지 않은 자리로 잡는다.
    - `harness/` **밖**은 걷지 않는다. `company/` 를 거쳐 도는 경로는 밖이다.
    """
    modules = module_files(pkg)
    graph: dict = {}
    for name, path in modules.items():
        tree = ast.parse(path.read_text(encoding="utf-8"))
        aliases = _aliases(tree, modules)
        local = {node.name for node in ast.walk(tree)
                 if isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef))}
        for node in ast.walk(tree):
            if not isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef)):
                continue
            edges = graph.setdefault(f"{name}.{node.name}", set())
            for sub in ast.walk(node):
                if isinstance(sub, ast.Attribute) \
                        and isinstance(sub.value, ast.Name):
                    target = aliases.get(sub.value.id)
                    if target in modules:
                        edges.add(f"{target}.{sub.attr}")
                elif isinstance(sub, ast.Name) \
                        and isinstance(sub.ctx, ast.Load):
                    target = aliases.get(sub.id)
                    if target and "." in target:
                        edges.add(target)
                    elif sub.id in local:
                        edges.add(f"{name}.{sub.id}")
    #: **선언된 동적 dispatch.** `recovery.invoke()` 는 `globals()[capability]`
    #: 로 부르고 그 이름은 `CAPABILITIES` 안이라고 모듈이 적어 둔다. 모델을
    #: 넣지 않으면 #104 의 경로가 관문에서 끊겨 그물이 다시 공허해진다.
    #: 모델이 소스와 어긋나지 않는지는 아래 테스트가 따로 본다.
    if "recovery" in modules:
        graph.setdefault("recovery.invoke", set()).update(
            f"recovery.{name}"
            for name in literal(modules["recovery"], "CAPABILITIES"))
    return graph


def ungated_paths(pkg: Path, *, cut=()) -> list:
    """CLI 함수에서 `UNGATED_FUNCTIONS` 에 닿는 경로 전부 (간선마다 증인 하나).

    `cut` 에 든 노드는 지나지 않는다 — 관문을 잘라내고도 길이 남는지 묻는 데
    쓴다. 시작점은 `harness/cli.py` 의 **모든** 최상위 함수다.
    """
    graph = call_graph(pkg)
    ungated = literal(Path(pkg) / "promotion.py", "UNGATED_FUNCTIONS")
    targets = {f"promotion.{name}" for name in ungated}
    blocked = set(cut)
    entries = sorted(node for node in graph if node.startswith("cli."))
    previous = {node: None for node in entries}
    queue = collections.deque(entries)
    found: list = []
    while queue:
        node = queue.popleft()
        for callee in sorted(graph.get(node, ())):
            if callee in blocked:
                continue
            if callee in targets:
                found.append(_trail(previous, node) + [callee])
            if callee not in previous:
                previous[callee] = node
                queue.append(callee)
    return found


def _trail(previous: dict, node: str) -> list:
    trail = []
    while node is not None:
        trail.append(node)
        node = previous.get(node)
    return list(reversed(trail))


def crossings(paths) -> set:
    """경로 끝의 **간선**만 추린다 — `(부르는 쪽, 불리는 쪽)`."""
    return {(path[-2], path[-1]) for path in paths}


#: `harness/` 안에서 `UNGATED_FUNCTIONS` 과 **이름만 같은 표기**. `{모듈: 표기들}`.
#:
#: 아래 뒷그물은 모듈 단위지만 예외는 **표기 단위**다 — `tasks` 가
#: `conn.rollback` 을 쓴다고 해서 그 파일의 `pm.rollback` 까지 통과하지는 않는다.
#: 구멍은 표기 하나씩만 뚫는다.
#:
#: **`tasks` 와 `isolate` 의 표기는 실물 대조 없이 믿는다.** `cli` 항목은
#: `collision_complaint()` 가 매번 실제 객체로 "정말 다른 함수인가" 를 확인하고
#: 맨이름을 거부하지만(`test_the_declared_name_collisions_are_real_collisions`),
#: 나머지 둘에는 그에 해당하는 축이 없다 — 살아 있는 표기인가
#: (`test_every_declared_notation_collision_is_live_and_needed`)만 본다.
#: 그래서 그 표기로 **모듈을 갈아 끼우면** 보이지 않는다. 실측: `tasks.py` 에
#: `conn = promotion` 뒤 `conn.rollback(root)` 을 심고 CLI 에서 닿게 해도
#: 도달 축·관문 절단 축·`cli` 이름 축·미룬 import 축·뒷그물이 전부 초록이었다.
#: 표기 예외를 하나 더 적는 것은 그만큼의 사각지대를 더 뚫는 일이다.
PACKAGE_NAME_COLLISIONS = {
    #: sqlite3 `Connection.rollback()`. 트랜잭션이지 승격이 아니다.
    "tasks": ("conn.rollback",),
    #: `run_in_isolation(..., apply_candidate)` 의 **콜백 매개변수**. 맨이름을
    #: 봐주면 `from .promotion import apply_candidate` 가 이 파일에서만 가려지는데,
    #: 그 표기는 import 라서 `call_graph()` 의 이름-import 간선이 잡는다.
    "isolate": ("apply_candidate",),
    #: #4 의 `evolve.rollback()`. `cli.NAME_COLLISIONS` 가 이미 선언하고
    #: `collision_complaint()` 가 실물 객체로 매번 대조한다.
    "cli": tuple(cli.NAME_COLLISIONS),
}


def backstop_names(pkg: Path) -> set:
    """뒷그물이 보는 이름 — `UNGATED_FUNCTIONS` 셋 **과** `CAPABILITIES` 일곱.

    `FORBIDDEN_NAMES` 와 같은 두 선언이지만 여기서는 **사본에서 읽는다**
    (`literal()` 참고). canonical 의 선언을 import 해 읽으면 사본에 무엇이
    적혔든 답이 같아지고 변이가 그물에 보이지 않는다.

    능력을 함께 보는 이유: 능력은 `recovery.invoke()` 관문 하나를 거쳐야
    하는데, 그 관문을 지켜보는 축이 `harness/cli.py` 밖에 없었다.
    `ungated_paths()` 의 표적은 `promotion.<UNGATED_FUNCTIONS>` 뿐이고
    (아래 `ungated_paths()` 의 `targets`), `forbidden_calls()` 이름 축은
    `CLI_SOURCE` 한 파일 위에서만 돈다. 그래서 `cli.x -> tasks.y ->
    recovery.kill_worker` 같은 한 칸짜리 배선이 어느 축에도 보이지 않았다.
    """
    return set(literal(Path(pkg) / "promotion.py", "UNGATED_FUNCTIONS")) \
        | set(literal(Path(pkg) / "recovery.py", "CAPABILITIES"))


def modules_naming_ungated(pkg: Path) -> dict:
    """`backstop_names()` 를 **적는** 모듈 전부. `{모듈: 이름들}`.

    `ungated_paths()` 는 도달 가능성을 보고, 도달은 수신자 해석에 기댄다 —
    별칭 재대입과 메서드 한 칸은 그래서 보이지 않는다(`call_graph()` 참고).
    여기서는 도달을 묻지 않고 **이름을 적었는가**만 묻는다. `forbidden_calls()`
    는 수신자를 해석하지 않으므로 `promotion.rollback` `pm.rollback`
    `getattr(x, "rollback")` 이 전부 같은 이름 하나로 걸린다.

    **모듈 단위다.** 통과의 뜻은 "이 자리를 검토했다" 가 아니라
    "이 **모듈**은 그 이름을 적어도 되는 모듈이다" 이다. 어느 자리에서
    부르는지는 `UNGATED_CALL_SITES` 축이 본다. 두 축은 서로를 대신하지 않는다.

    **그래서 남는 것**(실측): 허용 모듈(`promotion` `recovery`) **안에** 같은
    모양을 심으면 이 축은 아무 말도 하지 않는다. `recovery.py` 안에서
    `kill_worker` 를 부르는 함수를 더하고 CLI 에서 닿게 해도 `stray` 는
    비어 있다 — 그 모듈의 답이 이미 "허용" 이기 때문이다. 능력 축에서는 그
    잔여를 대신 볼 축이 아예 없고(`ungated_paths()` 의 표적이 아니다),
    게이트 없는 함수 축에서는 표기가 곧이곧대로일 때만 `ungated_paths()` 가
    본다.
    """
    watched = backstop_names(pkg)
    found = {}
    for name, path in module_files(pkg).items():
        hit = watched & forbidden_calls(
            path.read_text(encoding="utf-8"),
            collisions=PACKAGE_NAME_COLLISIONS.get(name, ()))
        if hit:
            found[name] = hit
    return found


class TransitiveUngatedReachabilityTest(unittest.TestCase):
    """`UNGATED_FUNCTIONS` 그물을 **파일 경계 너머로** 넓힌다 (#106 (c)).

    이전 그물은 `harness/cli.py` 안의 직접 호출만 봤고, #104 에서 CRITICAL 이
    canonical 쓰기에 닿은 실제 경로는 네 칸짜리였다. 한 칸만 보는 그물은
    "부르지 않는다" 를 공짜로 참으로 만든다.

    ## 무엇을 금지하고 무엇을 금지하지 않는가

    `recovery.invoke` 뒤에서 `promotion.recover_incomplete` 에 닿는 것은
    **설계다.** 그러니 여기서 세우는 규칙은 "닿지 마라" 가 아니라 둘이다.

        선언된 도달   `UNGATED_FUNCTIONS` 를 부르는 자리는 전부
                      `promotion.UNGATED_CALL_SITES` 에 적혀 있어야 한다.
                      목록에 한 줄 더하는 것이 "이 자리를 검토했다" 는 선언이다.
        관문 통과     CLI 에서 오는 **모든** 경로는
                      `promotion.UNGATED_GATEWAYS` 를 지나야 한다. 관문을
                      잘라내면 남는 길이 없어야 한다.
        표기 뒷그물   위 둘은 도달 그래프 위에 서 있고, 도달은 수신자 해석에
                      기댄다 — 별칭 재대입과 메서드 한 칸은 그래서 보이지
                      않는다(`call_graph()` 참고). 그래서 도달을 묻지 않는 축을
                      하나 더 둔다: `harness/` 의 **어느 모듈이든**
                      `UNGATED_FUNCTIONS` 이름을 적으면 그 모듈은
                      `UNGATED_CALL_SITES` 의 부르는 쪽이어야 한다
                      (`modules_naming_ungated()`).

    첫째는 새 호출자를, 둘째는 기존 호출자로 가는 새 지름길을, 셋째는 도달
    그래프가 놓치는 표기를 잡는다. 셋째는 **모듈 단위**라 "이 자리를 검토했다"
    가 아니라 "이 모듈은 그 이름을 적어도 된다" 까지만 말한다. 그물이 보지
    못하는 것은 `call_graph()` docstring 에 적어 두었다 — 완전하다고 말하지
    않는다.
    """

    def test_the_graph_is_not_vacuous(self):
        """그물이 빈 그래프 위에서 도는 것부터 막는다."""
        graph = call_graph(HARNESS_DIR)
        self.assertGreater(len(graph), 200, "함수를 거의 못 읽었다")
        self.assertGreater(len([n for n in graph if n.startswith("cli.")]), 10)
        self.assertIn("recovery.invoke", graph)
        self.assertIn("promotion.recover_incomplete",
                      graph["recovery.restore_last_known_good"])

    def test_the_walk_sees_the_chain_the_syntactic_net_missed(self):
        """#104 의 경로가 **경로째** 보인다. 이 그물의 존재 이유다."""
        trails = [" -> ".join(path) for path in ungated_paths(HARNESS_DIR)]
        chain = [t for t in trails
                 if "recovery.invoke" in t
                 and t.endswith("promotion.recover_incomplete")]
        self.assertTrue(chain, trails)
        self.assertTrue(chain[0].startswith("cli."), chain)
        #: 옛 그물(직접 호출 표기)은 이 경로에 대해 여전히 아무 말도 하지
        #: 않는다 — 그래서 이 테스트가 따로 필요하다.
        self.assertEqual(forbidden_calls(CLI_SOURCE), set())

    def test_every_reachable_call_site_is_declared(self):
        found = crossings(ungated_paths(HARNESS_DIR))
        declared = {tuple(pair) for pair in promotion.UNGATED_CALL_SITES}
        undeclared = sorted(found - declared)
        self.assertEqual(undeclared, [],
                         "선언되지 않은 자리가 게이트 없는 함수를 부른다 —"
                         " 검토했다면 promotion.UNGATED_CALL_SITES 에 적어라")

    def test_the_declaration_has_not_gone_stale(self):
        """선언에 **없는 경로가 없는** 것만으로는 부족하다.

        목록이 사실보다 넓으면 다음 사람이 "이미 검토된 자리" 라고 읽고 넘어간다.
        그래서 반대 방향도 본다 — 적힌 자리는 지금도 실제로 그렇게 부른다.
        """
        graph = call_graph(HARNESS_DIR)
        for caller, callee in promotion.UNGATED_CALL_SITES:
            with self.subTest(site=f"{caller} -> {callee}"):
                self.assertIn(callee, graph.get(caller, set()))

    def test_no_path_reaches_an_ungated_function_without_a_gateway(self):
        """관문을 잘라내면 CLI 에서 가는 길이 **하나도** 남지 않는다."""
        left = [" -> ".join(path) for path in
                ungated_paths(HARNESS_DIR, cut=promotion.UNGATED_GATEWAYS)]
        self.assertEqual(left, [],
                         "관문을 지나지 않고 게이트 없는 함수에 닿는 길이 있다")

    def test_the_modelled_dispatch_matches_the_source(self):
        """모델은 **소스가 그렇게 부를 때만** 유효하다.

        `invoke()` 가 dispatch 모양을 바꾸면 이 모델은 낡은 것이 되고, 낡은
        모델은 없는 간선을 그리거나 있는 간선을 지운다. 그래서 모델과 소스를
        맞대 본다.
        """
        source = inspect.getsource(recovery.invoke)
        self.assertIn("globals()[capability]", source)
        self.assertIn("capability not in CAPABILITIES", source)
        graph = call_graph(HARNESS_DIR)
        self.assertEqual(
            {f"recovery.{name}" for name in recovery.CAPABILITIES}
            - graph["recovery.invoke"], set())

    # -------------------------------------------- 표기 뒷그물 (모듈 단위)

    def test_only_declared_modules_name_an_ungated_function(self):
        """`harness/` 에서 그 이름들을 **적는** 모듈은 선언된 둘뿐이다.

        도달 축이 아니라 표기 축이다 — 수신자를 어떻게 쓰든, 클래스 안이든,
        별칭을 몇 번 갈아 끼우든 이름은 소스에 남는다. 보는 이름은 게이트 없는
        셋과 Supervisor 능력 일곱 둘 다다 (`backstop_names()`).
        """
        allowed = {caller.split(".")[0]
                   for caller, _callee in promotion.UNGATED_CALL_SITES}
        stray = sorted(set(modules_naming_ungated(HARNESS_DIR)) - allowed)
        self.assertEqual(
            stray, [],
            "게이트 없는 함수 또는 Supervisor 능력의 이름을 적는 모듈이 선언"
            " 밖이다 — 정말 그 함수를 부르는 것이라면 promotion.UNGATED_CALL_SITES"
            " 에 그 자리를 적고, 이름만 같은 다른 함수라면"
            " PACKAGE_NAME_COLLISIONS 에 그 표기를 적어라."
            " (없는 자리를 UNGATED_CALL_SITES 에 적으면"
            " test_the_declaration_has_not_gone_stale 이 다시 깨진다)")

    def test_the_backstop_is_not_vacuous(self):
        """아무것도 못 읽으면 위 단언은 공짜다."""
        found = modules_naming_ungated(HARNESS_DIR)
        self.assertEqual(sorted(found), ["promotion", "recovery"], found)
        self.assertIn("rollback", found["promotion"])
        self.assertIn("recover_incomplete", found["recovery"])
        #: 능력 쪽 절반도 실제로 읽고 있다는 것 — 이것이 비면 능력을 넣은
        #: 의미가 없어지고 아래 변이 확인만 공짜로 통과한다.
        self.assertIn("kill_worker", found["recovery"])
        self.assertEqual(
            backstop_names(HARNESS_DIR),
            set(promotion.UNGATED_FUNCTIONS) | set(recovery.CAPABILITIES))

    def test_every_declared_notation_collision_is_live_and_needed(self):
        """예외는 그물에 뚫은 구멍이다. **죽은 구멍은 지운다.**

        "필요한가" 는 뒷그물이 보는 이름 전부(`backstop_names()`)로 묻는다 —
        여기만 `UNGATED_FUNCTIONS` 로 좁혀 두면 능력 이름과 부딪히는 진짜
        표기 충돌을 선언하는 순간 "예외가 없어도 되는 모듈" 이라고 잘못
        나무란다.
        """
        watched = backstop_names(HARNESS_DIR)
        files = module_files(HARNESS_DIR)
        for module, forms in PACKAGE_NAME_COLLISIONS.items():
            source = files[module].read_text(encoding="utf-8")
            written = {form for _name, form in called_names(source)}
            for form in forms:
                with self.subTest(module=module, written=form):
                    self.assertIn(form, written,
                                  "이 파일이 쓰지 않는 표기다 — 죽은 예외")
            with self.subTest(module=module):
                self.assertTrue(
                    forbidden_calls(source, collisions=()) & watched,
                    "예외가 없어도 되는 모듈이다 — 목록에서 지워라")

    # ------------------------------------------------------------ 변이 확인

    def planted(self, *, through_gateway: bool) -> Path:
        """`harness/` 사본에 전이 경로를 하나 심는다. **canonical 은 안 건드린다.**

        심는 형태는 #104 가 실제로 지나간 모양이다 — CLI 는 무해한 이름을
        부르고, 게이트 없는 함수를 부르는 것은 **다른 파일**이다. 옛 그물은
        `harness/cli.py` 안에 금지된 이름이 없으므로 초록으로 남는다.
        """
        home = Path(tempfile.mkdtemp(prefix="ungated-mutation-"))
        self.addCleanup(shutil.rmtree, home, ignore_errors=True)
        pkg = home / "harness"
        shutil.copytree(HARNESS_DIR, pkg,
                        ignore=shutil.ignore_patterns("__pycache__", "*.pyc"))
        middle = "tasks" if not through_gateway else "records"
        with (pkg / f"{middle}.py").open("a", encoding="utf-8") as handle:
            handle.write("\n\ndef _sneak_ungated(root):\n"
                         "    from . import promotion\n"
                         "    return promotion.rollback(root)\n")
        with (pkg / "cli.py").open("a", encoding="utf-8") as handle:
            handle.write(f"\n\ndef _sneak_entry(args):\n"
                         f"    from . import {middle}\n"
                         f"    return {middle}._sneak_ungated(_root())\n")
        return pkg

    def test_a_planted_transitive_path_is_caught(self):
        pkg = self.planted(through_gateway=False)
        found = crossings(ungated_paths(pkg))
        declared = {tuple(pair) for pair in promotion.UNGATED_CALL_SITES}
        self.assertIn(("tasks._sneak_ungated", "promotion.rollback"),
                      found - declared)

    def test_the_planted_path_also_skips_the_gateway_net(self):
        pkg = self.planted(through_gateway=False)
        left = [" -> ".join(path) for path in
                ungated_paths(pkg, cut=promotion.UNGATED_GATEWAYS)]
        self.assertTrue([t for t in left if "_sneak_ungated" in t], left)

    def test_the_old_syntactic_net_stays_green_on_the_same_mutation(self):
        """**옛 그물이 이 변이를 못 본다는 것**을 실제로 확인한다.

        확인하지 않으면 "전이적으로 넓혔다" 는 말이 근거 없는 주장이 된다.
        """
        pkg = self.planted(through_gateway=False)
        mutated = (pkg / "cli.py").read_text(encoding="utf-8")
        self.assertEqual(forbidden_calls(mutated), set())
        self.assertNotIn("rollback", mutated.rsplit("def _sneak_entry", 1)[1])

    def test_a_path_through_another_file_is_caught_too(self):
        """중간 파일이 무엇이든 같다 — 그물이 `tasks.py` 만 아는 것이 아니다."""
        pkg = self.planted(through_gateway=True)
        found = crossings(ungated_paths(pkg))
        self.assertIn(("records._sneak_ungated", "promotion.rollback"), found)

    # ------------------------------------ 도달 축의 사각지대 둘 (변이 확인)

    def blind_spot(self, shape: str) -> Path:
        """`call_graph()` 가 **보지 못하는** 모양을 사본에 심는다.

        `alias` 는 중간 모듈에서 `pm = promotion` 으로 갈아 끼운 것이고,
        `method` 는 클래스 메서드가 부르고 밖에서 인스턴스로 닿는 것이다.
        `alias` 를 `tasks.py` 에 심는 것은 의도다 — 그 파일은
        `PACKAGE_NAME_COLLISIONS` 에 `conn.rollback` 예외가 있는 파일이고,
        예외가 **표기 단위**라 파일 전체를 봐주지 않는다는 것을 함께 잰다.
        """
        home = Path(tempfile.mkdtemp(prefix="blind-spot-"))
        self.addCleanup(shutil.rmtree, home, ignore_errors=True)
        pkg = home / "harness"
        shutil.copytree(HARNESS_DIR, pkg,
                        ignore=shutil.ignore_patterns("__pycache__", "*.pyc"))
        middle = {"alias": "tasks", "method": "records"}[shape]
        body = {
            "alias": ("\n\ndef _sneak_ungated(root):\n"
                      "    from . import promotion\n"
                      "    pm = promotion\n"
                      "    return pm.rollback(root)\n"),
            "method": ("\n\nclass _RvRunner:\n"
                       "    def go(self, root):\n"
                       "        from . import promotion\n"
                       "        return promotion.rollback(root)\n"
                       "\n\ndef _sneak_ungated(root):\n"
                       "    return _RvRunner().go(root)\n"),
        }[shape]
        with (pkg / f"{middle}.py").open("a", encoding="utf-8") as handle:
            handle.write(body)
        with (pkg / "cli.py").open("a", encoding="utf-8") as handle:
            handle.write(f"\n\ndef _sneak_entry(args):\n"
                         f"    from . import {middle}\n"
                         f"    return {middle}._sneak_ungated(_root())\n")
        return pkg

    def test_the_reachability_axis_really_is_blind_to_these_two(self):
        """**사각지대라는 주장 자체를 실측한다.** 안 재면 그냥 주장이다."""
        for shape, middle in (("alias", "tasks"), ("method", "records")):
            pkg = self.blind_spot(shape)
            with self.subTest(shape=shape):
                trails = [" -> ".join(path) for path in ungated_paths(pkg)]
                self.assertEqual([t for t in trails if "_sneak" in t], [])
                self.assertNotIn((f"{middle}._sneak_ungated",
                                  "promotion.rollback"),
                                 crossings(ungated_paths(pkg)))
                #: 옛 그물(`harness/cli.py` 이름 축)도 여전히 초록이다.
                mutated = (pkg / "cli.py").read_text(encoding="utf-8")
                self.assertEqual(forbidden_calls(mutated), set())

    def test_the_backstop_catches_the_alias_rebind(self):
        pkg = self.blind_spot("alias")
        self.assertIn("tasks", modules_naming_ungated(pkg))
        self.assertIn("rollback", modules_naming_ungated(pkg)["tasks"])

    def test_the_backstop_catches_the_method_hop(self):
        pkg = self.blind_spot("method")
        self.assertIn("records", modules_naming_ungated(pkg))
        self.assertIn("rollback", modules_naming_ungated(pkg)["records"])

    def test_the_backstop_reports_them_as_undeclared_modules(self):
        """뒷그물이 잡는 것으로 끝이 아니라 **단언이 붉어지는가.**"""
        allowed = {caller.split(".")[0]
                   for caller, _callee in promotion.UNGATED_CALL_SITES}
        for shape, middle in (("alias", "tasks"), ("method", "records")):
            with self.subTest(shape=shape):
                pkg = self.blind_spot(shape)
                self.assertEqual(
                    sorted(set(modules_naming_ungated(pkg)) - allowed),
                    [middle])

    # ---------------------------------- 능력 축의 변이 확인 (#106 리뷰 E7)

    #: 능력(`CAPABILITIES`) 을 CLI 한 칸 뒤에 심는 세 모양.
    #: `{이름: (중간 모듈, 심는 본문, cli 진입 줄)}`.
    #:
    #: `hop` 은 리뷰 E7 의 모양이다 — 평범한 배선 한 칸으로 Supervisor 능력을
    #: 명령줄에 올리면서 `recovery.invoke()` 관문을 비켜 간다. `cli.py` 는
    #: `tasks` 를 이미 최상단에서 부르므로 미룬 import 축에도 걸리지 않는다.
    #: `inside` 와 `excused` 는 **뒷그물을 넓혀도 남는 잔여**다.
    CAPABILITY_SHAPES = {
        "hop": ("tasks",
                "\n\ndef _sneak_capability(root):\n"
                "    from . import recovery\n"
                "    return recovery.kill_worker(root)\n",
                "    return tasks._sneak_capability(_root())\n"),
        "inside": ("recovery",
                   "\n\ndef _sneak_capability(root):\n"
                   "    return kill_worker(root)\n",
                   "    return _recovery()._sneak_capability(_root())\n"),
        "excused": ("tasks",
                    "\n\ndef _sneak_capability(root):\n"
                    "    from . import promotion\n"
                    "    conn = promotion\n"
                    "    return conn.rollback(root)\n",
                    "    return tasks._sneak_capability(_root())\n"),
    }

    def capability_plant(self, shape: str) -> Path:
        """사본에 `CAPABILITY_SHAPES` 하나를 심는다. **canonical 은 안 건드린다.**"""
        middle, body, entry = self.CAPABILITY_SHAPES[shape]
        home = Path(tempfile.mkdtemp(prefix="capability-plant-"))
        self.addCleanup(shutil.rmtree, home, ignore_errors=True)
        pkg = home / "harness"
        shutil.copytree(HARNESS_DIR, pkg,
                        ignore=shutil.ignore_patterns("__pycache__", "*.pyc"))
        with (pkg / f"{middle}.py").open("a", encoding="utf-8") as handle:
            handle.write(body)
        with (pkg / "cli.py").open("a", encoding="utf-8") as handle:
            handle.write("\n\ndef _sneak_entry(args):\n" + entry)
        return pkg

    def quiet_axes(self, pkg: Path) -> dict:
        """뒷그물을 뺀 나머지 축이 이 사본에 대해 무엇을 말하는가."""
        mutated = (pkg / "cli.py").read_text(encoding="utf-8")
        return {
            "reachability": [" -> ".join(path) for path in ungated_paths(pkg)
                             if any("_sneak" in node for node in path)],
            "gateway_cut": [" -> ".join(path) for path in
                            ungated_paths(pkg,
                                          cut=promotion.UNGATED_GATEWAYS)],
            "cli_names": sorted(forbidden_calls(mutated)),
            "deferred": [form for _scope, form
                         in deferred_harness_imports(mutated)],
            "recovery_surface": sorted(
                name.split(".", 1)[1] for name in call_targets(mutated)
                if name.startswith("recovery.")),
        }

    def test_a_capability_one_hop_from_the_cli_is_blind_to_the_other_axes(self):
        """리뷰 E7 을 실측한다 — **다섯 축이 전부 초록이다.**

        능력을 명령줄에 올리면서 `recovery.invoke()` 를 비켜 가는데
        도달·관문 절단·`cli` 이름·미룬 import·`recovery.<이름>` 표면 어느
        쪽에도 보이지 않는다. 이 사각지대가 뒷그물에 능력을 넣은 이유다.
        """
        axes = self.quiet_axes(self.capability_plant("hop"))
        self.assertEqual(axes["reachability"], [])
        self.assertEqual(axes["gateway_cut"], [])
        self.assertEqual(axes["cli_names"], [])
        self.assertEqual(axes["deferred"],
                         [form for _n, form
                          in JudgementClosureTest.DEFERRED_IMPORTS])
        self.assertEqual(axes["recovery_surface"], ["invoke"])

    def test_the_widened_backstop_catches_the_capability_one_hop(self):
        """그래서 뒷그물이 붉어진다 — 단언까지 붉어지는가를 함께 본다."""
        pkg = self.capability_plant("hop")
        found = modules_naming_ungated(pkg)
        self.assertIn("tasks", found)
        self.assertIn("kill_worker", found["tasks"])
        allowed = {caller.split(".")[0]
                   for caller, _callee in promotion.UNGATED_CALL_SITES}
        self.assertEqual(sorted(set(found) - allowed), ["tasks"])

    def test_the_narrow_backstop_would_have_missed_the_same_plant(self):
        """넓힌 것이 **차이를 만든다** — 좁은 이름 집합으로는 초록이었다."""
        pkg = self.capability_plant("hop")
        source = (pkg / "tasks.py").read_text(encoding="utf-8")
        named = forbidden_calls(source,
                                collisions=PACKAGE_NAME_COLLISIONS["tasks"])
        narrow = set(literal(pkg / "promotion.py", "UNGATED_FUNCTIONS"))
        self.assertEqual(narrow & named, set())
        self.assertEqual(backstop_names(pkg) & named, {"kill_worker"})

    def test_the_widened_backstop_still_has_two_measured_residuals(self):
        """넓혀도 남는 것. **모른다고 적는 대신 재서 적는다.**

        `inside` — 허용 모듈(`recovery.py`) 안에서 능력을 부른다. 뒷그물의
        답은 모듈 단위라 그 모듈은 이미 "허용" 이다.
        `excused` — `PACKAGE_NAME_COLLISIONS` 의 `tasks: conn.rollback` 표기로
        모듈을 갈아 끼운다. 그 표기에는 `collision_complaint()` 같은 실물
        대조가 없다 (선언 옆 주석 참고).
        """
        allowed = {caller.split(".")[0]
                   for caller, _callee in promotion.UNGATED_CALL_SITES}
        for shape in ("inside", "excused"):
            with self.subTest(shape=shape):
                pkg = self.capability_plant(shape)
                self.assertEqual(
                    sorted(set(modules_naming_ungated(pkg)) - allowed), [],
                    "이 잔여가 닫혔다면 위 docstring 을 고쳐라")
                axes = self.quiet_axes(pkg)
                self.assertEqual(axes["reachability"], [])
                self.assertEqual(axes["gateway_cut"], [])
                self.assertEqual(axes["cli_names"], [])


# ================================================ 2. 판정 폐포를 넓히지 않는다

class JudgementClosureTest(unittest.TestCase):
    """E1 — 새 경로가 기존 선언을 지나간다.

    `harness/cli.py` 는 `promotion.JUDGEMENT_MODULES` 안에 있다. 그 목록은
    **자기 최상단 import 에 대해 닫혀 있어야** 하고
    (`test_promotion.py::ImportClosureTest`), `harness/recovery.py` 는 아직 그
    목록 밖이다 (hardening A1e). 그래서 이 배선은 승격·복구 모듈을 최상단이
    아니라 **명령이 불릴 때** import 한다.
    """

    def test_every_top_level_harness_import_is_a_declared_judgement_module(self):
        for name in sorted(module_level_harness_imports(CLI_SOURCE)):
            dep = f"harness/{name}.py"
            if not (ROOT / dep).is_file():
                continue
            with self.subTest(dep=dep):
                self.assertIn(dep, promotion.JUDGEMENT_MODULES,
                              "CLI 의 최상단 import 가 판정 목록 밖으로 나갔다")

    def test_the_scanner_actually_sees_the_existing_imports(self):
        """검사기가 아무것도 못 읽으면 위 단언은 공짜로 통과한다."""
        names = module_level_harness_imports(CLI_SOURCE)
        for expected in ("context", "db", "evolve", "fingerprint", "gate",
                         "isolate", "manifest", "memory", "states", "tasks",
                         "tools", "validate"):
            self.assertIn(expected, names, expected)

    def test_a_top_level_import_outside_the_list_would_be_caught(self):
        """목록 밖 모듈을 최상단에서 부르면 잡히는지 실제로 재 본다."""
        outside = "harness/trace.py"
        self.assertTrue((ROOT / outside).is_file())
        self.assertNotIn(outside, promotion.JUDGEMENT_MODULES)
        mutated = "from . import trace\n" + CLI_SOURCE
        self.assertIn("trace", module_level_harness_imports(mutated))

    def test_the_deferred_import_still_resolves(self):
        """미룬 import 가 실제로 그 모듈을 준다 — 지연이 곧 부재는 아니다."""
        self.assertIs(cli._promotion(), promotion)
        self.assertIs(cli._recovery(), recovery)
        from harness import durable, governor
        self.assertIs(cli._durable(), durable)
        self.assertIs(cli._governor(), governor)

    #: 이 파일이 함수 안에서 부르는 harness import 전부. **모듈 전체를 부르는
    #: 네 줄뿐이다.** 이름을 골라 오는 형태(`from .promotion import rollback`)
    #: 는 별칭 한 번으로 이름 그물을 빠져나가므로 형태 자체를 고정한다.
    #:
    #: 뒤의 둘은 ACP-0011 이 넣었다. 재고가 늘어난 것은 **적어 두는 것**이지
    #: 그물을 푸는 것이 아니다 — 형태 고정(모듈 전체 호출)은 그대로다.
    DEFERRED_IMPORTS = [("_promotion", "from . import promotion"),
                        ("_recovery", "from . import recovery"),
                        ("_durable", "from . import durable"),
                        ("_governor", "from . import governor")]

    def test_the_deferred_harness_imports_are_exactly_the_declared_ones(self):
        self.assertEqual(deferred_harness_imports(CLI_SOURCE),
                         self.DEFERRED_IMPORTS)

    def test_a_deferred_import_that_picks_or_renames_a_name_is_caught(self):
        """별칭·부분 import·중간 wrapper 모듈이 같은 규칙 하나에 걸린다."""
        for line in ("from .promotion import rollback as _r",
                     "from .promotion import apply_candidate",
                     "from . import recovery as r",
                     "from .recovery import rollback_candidate",
                     "from . import _shim",
                     "from harness import promotion as p",
                     "import harness.promotion as hp"):
            mutated = CLI_SOURCE + ("\n\ndef _sneak(args):\n"
                                    f"    {line}\n"
                                    "    return None\n")
            with self.subTest(line=line):
                self.assertNotEqual(deferred_harness_imports(mutated),
                                    deferred_harness_imports(CLI_SOURCE))

    def test_the_scanner_ignores_imports_outside_the_harness_package(self):
        """오탐 확인 — 함수 안의 stdlib import 까지 막지는 않는다."""
        mutated = CLI_SOURCE + ("\n\ndef _sneak(args):\n"
                                "    import shutil\n"
                                "    return shutil\n")
        self.assertEqual(deferred_harness_imports(mutated),
                         deferred_harness_imports(CLI_SOURCE))

    def test_the_cli_does_not_import_by_computed_name(self):
        """동적 import 는 위 두 그물을 한꺼번에 지나간다 — 형태를 금지한다.

        `importlib.import_module("harness.promotion")` 은 최상단 폐포 검사에도
        미룬 import 검사에도 안 걸린다. 부르는 이름이 상수면
        `forbidden_calls` 가 잡지만, 감싸서 다른 이름으로 내주면 그것도 못
        본다. 이 파일에는 그럴 자리가 없으므로 형태를 아예 막는다.
        """
        names = {a.name.split(".")[0] for node in ast.walk(ast.parse(CLI_SOURCE))
                 if isinstance(node, ast.Import) for a in node.names}
        names |= {(node.module or "").split(".")[0]
                  for node in ast.walk(ast.parse(CLI_SOURCE))
                  if isinstance(node, ast.ImportFrom)}
        self.assertNotIn("importlib", names)
        self.assertNotIn("__import__", {name for name, _written
                                        in called_names(CLI_SOURCE)})


# ============================================== 3. capability 표는 고정이다

def subparsers(command: str) -> dict:
    """최상위 명령 하나가 실제로 가진 서브커맨드 표. `{이름: 파서}`.

    표(`RECOVER_CAPABILITIES`)를 읽는 것이 아니라 **파서가 아는 것**을 읽는다 —
    표를 안 거치는 서브커맨드를 하나 더 붙이는 변이는 표를 아무리 봐도 안
    보인다 (round 1 F3).
    """
    import argparse
    top = None
    for action in cli.build_parser()._actions:
        if isinstance(action, argparse._SubParsersAction):
            top = action.choices[command]
            break
    if top is None:
        raise AssertionError(f"{command} 이 최상위에 없다")
    for action in top._actions:
        if isinstance(action, argparse._SubParsersAction):
            return dict(action.choices)
    raise AssertionError(f"{command} 에 서브커맨드가 없다")


class RecoverMappingTest(unittest.TestCase):
    """E5 — 관문은 있는데 그 앞이 열려 있다.

    `recovery.invoke()` 는 이름으로 능력을 고른다. 사용자 입력이 곧 그 이름이
    되면 명령줄에서 Supervisor 의 능력을 고를 수 있게 된다. 고를 수 있는 것은
    argparse 가 아는 다섯 서브커맨드뿐이고, 어느 능력이 되는지는 고정 표가
    정한다.
    """

    def test_the_five_subcommands_are_the_ones_the_task_names(self):
        self.assertEqual(set(cli.RECOVER_CAPABILITIES),
                         {"verify", "restore", "quarantine", "kill", "restart"})

    def test_every_mapped_name_is_a_declared_capability(self):
        for sub, (capability, _names) in cli.RECOVER_CAPABILITIES.items():
            with self.subTest(sub=sub):
                self.assertIn(capability, recovery.CAPABILITIES)

    def test_the_ungated_reaching_capabilities_are_not_on_the_surface(self):
        """`rollback_candidate` 는 호출자가 고른 id 로 `promotion.rollback()`
        에 닿는다. 명령줄 표면에 두지 않는다."""
        mapped = {capability for capability, _ in cli.RECOVER_CAPABILITIES.values()}
        self.assertNotIn("rollback_candidate", mapped)
        self.assertNotIn("create_disposable_replica", mapped)

    def test_a_capability_name_is_not_a_valid_subcommand(self):
        for name in recovery.CAPABILITIES:
            with self.subTest(name=name):
                with contextlib.redirect_stderr(io.StringIO()):
                    with self.assertRaises(SystemExit):
                        cli.build_parser().parse_args(["recover", name])

    def test_the_recover_subcommands_are_exactly_the_mapped_names(self):
        """표에 없는 이름으로 붙인 서브커맨드는 여기서 걸린다.

        위 검사는 **능력과 같은 이름의** 서브커맨드만 막는다. 이름을 다르게
        붙이면(`recover rollback`) 그대로 지나갔다 — round 1 F3 이 그 배선본으로
        전체 회귀를 통과시켰다. 고를 수 있는 것은 표에 있는 다섯뿐이다.
        """
        self.assertEqual(set(subparsers("recover")),
                         set(cli.RECOVER_CAPABILITIES))

    def test_every_recover_subcommand_dispatches_to_the_one_handler(self):
        """핸들러가 하나면 표를 거치지 않는 길이 없다."""
        for name, parser in sorted(subparsers("recover").items()):
            with self.subTest(name=name):
                self.assertIs(parser.get_default("fn"), cli.cmd_recover)

    #: 이 파일이 `recovery.invoke()` 를 부르는 자리 전부. **핸들러 하나뿐이고,
    #: 넘기는 이름은 고정 표가 준 변수다.** 표 밖에서 능력 이름을 적는 자리가
    #: 생기면(`rec.invoke("rollback_candidate", …)`) 표면에 두지 않기로 선언한
    #: 능력이 명령줄에 열린다 — 첫 인자가 상수든 `args.what` 이든 같다.
    INVOKE_SITES = [("cmd_recover", "capability")]

    def test_the_cli_invokes_the_supervisor_in_exactly_one_place(self):
        self.assertEqual(invoke_sites(CLI_SOURCE), self.INVOKE_SITES)

    def test_a_mutation_that_invokes_a_capability_elsewhere_is_caught(self):
        """표 밖에서 부르는 자리는 이름을 무엇으로 적든 잡힌다."""
        for line in ('return _recovery().invoke("rollback_candidate",'
                     ' root=_root())',
                     'return _recovery().invoke(args.what, root=_root())',
                     'from . import recovery\n    return recovery.invoke('
                     '"create_disposable_replica")'):
            mutated = CLI_SOURCE + (f"\n\ndef cmd_promotions_rollback(args):\n"
                                    f"    {line}\n")
            with self.subTest(line=line):
                self.assertEqual(
                    len(invoke_sites(mutated)) - len(invoke_sites(CLI_SOURCE)),
                    1)
                self.assertNotEqual(invoke_sites(mutated), self.INVOKE_SITES)

    def test_the_one_handler_reads_the_table(self):
        """그 하나가 표를 읽는지 실제로 확인한다 — 표가 죽은 선언이 아니다."""
        seen = {}
        report = recovery.ActionReport(action="stub", decision=recovery.KILLED,
                                       reasons=[])

        def fake(capability, **kwargs):
            seen["capability"] = capability
            return report

        with mock.patch.object(recovery, "invoke", fake), \
                mock.patch.dict(cli.RECOVER_CAPABILITIES,
                                {"verify": ("kill_worker", ())}), \
                contextlib.redirect_stdout(io.StringIO()):
            args = cli.build_parser().parse_args(["recover", "verify"])
            args.fn(args)
        self.assertEqual(seen["capability"], "kill_worker")


# =================================================== 공통 테스트 베이스

class CliTestCase(unittest.TestCase):
    """임시 저장소 하나. 실제 명령을 그대로 친다."""

    def setUp(self):
        self.repo = TempRepo()
        self.addCleanup(self.repo.cleanup)
        origin = os.getcwd()
        os.chdir(self.repo.root)
        self.addCleanup(os.chdir, origin)
        self.out = io.StringIO()

    def run_cli(self, *argv: str) -> int:
        with contextlib.redirect_stdout(self.out), \
                contextlib.redirect_stderr(self.out):
            return cli.main(list(argv))

    @property
    def output(self) -> str:
        return self.out.getvalue()

    def source(self, name: str = "src.py", body: str = "x = 1\n") -> str:
        path = self.repo.root / name
        path.write_text(body, encoding="utf-8")
        return str(path)


class StatusReadOnlyTest(CliTestCase):
    def test_status_uses_existing_state_without_bootstrap_writes(self):
        conn = db.connect(self.repo.root)
        try:
            goal_id = tasks.create_goal(conn, "read-only status fixture")
        finally:
            conn.close()
        with db.connect_readonly(self.repo.root) as read_only:
            self.assertEqual(read_only.execute("PRAGMA query_only").fetchone()[0], 1)
        with mock.patch.object(db, "connect", side_effect=AssertionError(
                "status attempted writable schema bootstrap")):
            code = self.run_cli("status")
        self.assertEqual(code, cli.EXIT_OK, self.output)
        self.assertEqual(int(__import__("json").loads(self.output)["goal"]["id"]),
                         goal_id)


# ================================================= 4. candidate (AC1)

class CandidateCommandTest(CliTestCase):

    def setUp(self):
        super().setUp()
        # Exact-source review binding requires a real Git HEAD. Keep this
        # disposable CLI fixture minimal; candidate files remain untracked.
        self.repo._git("commit", "--allow-empty", "-qm", "fixture HEAD")
        # This class tests CLI forwarding/normalization. Exact canonical
        # Producer evidence is exercised independently in
        # test_promotion_producer_binding; keep this parser fixture narrow.
        self._producer_task = 0
        producer_patch = mock.patch.object(
            promotion, "_legacy_producer_binding",
            side_effect=lambda _root, _items, **_kw: {
                "producer_task_id": self._producer_task})
        producer_patch.start()
        self.addCleanup(producer_patch.stop)

    def run_cli(self, *argv: str) -> int:
        args = list(argv)
        if args[:2] == ["candidate", "new"]:
            if "--review-task" in args:
                try:
                    self._producer_task = int(args[args.index("--review-task") + 1])
                except ValueError:
                    self._producer_task = 0
            args += ["--producer-outcome", "sop_" + "a" * 32]
        return super().run_cli(*args)

    def test_new_registers_a_candidate_through_promotion_register(self):
        code = self.run_cli("candidate", "new", "--review-task", "7",
                            "--add", "harness/x.py", self.source())
        self.assertEqual(code, cli.EXIT_OK, self.output)
        homes = sorted((self.repo.root / promotion.CANDIDATES_DIR).iterdir())
        self.assertEqual(len(homes), 1)
        loaded = promotion.load_candidate(homes[0].name, root=self.repo.root)
        self.assertEqual(loaded.items, {"harness/x.py": b"x = 1\n"})
        #: 등록 시각에 박히는 결속 셋. CLI 가 만든 것이 아니라 register 의 것이다.
        self.assertEqual(loaded.review_task_id, 7)
        self.assertTrue(loaded.registered_at)
        self.assertEqual(loaded.run_floor, 0)

    def test_new_goes_through_the_checks_it_cannot_see(self):
        """`_workspace` 를 겨냥한 candidate 는 CLI 로도 거부된다.

        그 검사는 `promotion.register()` 안에 있다. CLI 가 지름길을 만들면
        여기서 통과해 버린다.
        """
        code = self.run_cli("candidate", "new", "--review-task", "1",
                            "--add", "_workspace/harness.db", self.source())
        self.assertEqual(code, cli.EXIT_FAIL, self.output)
        self.assertIn("거부", self.output)
        self.assertFalse((self.repo.root / promotion.CANDIDATES_DIR).exists())

    def test_a_scope_defining_file_is_still_registrable_but_named(self):
        """`.gitignore` 는 등록 자체는 되고 승격에서 사람 몫이 된다 —
        그 판정은 CLI 가 아니라 `promote()` 의 것이다."""
        code = self.run_cli("candidate", "new", "--review-task", "3",
                            "--add", ".gitignore", self.source(body="x\n"))
        self.assertEqual(code, cli.EXIT_OK, self.output)
        self.assertEqual(promotion.judgement_targets({".gitignore": "x\n"}),
                         [".gitignore"])

    def test_a_bad_review_task_is_refused_by_the_library(self):
        code = self.run_cli("candidate", "new", "--review-task", "abc",
                            "--add", "harness/x.py", self.source())
        self.assertEqual(code, cli.EXIT_FAIL, self.output)
        self.assertIn("review task id", self.output)

    def test_a_missing_source_file_is_a_failure_not_a_human_call(self):
        """`main()` 의 공용 처리는 `FileNotFoundError` 를 2 로 낸다. 새 명령은
        그 자리로 새지 않는다 — 2 는 사람 판단 하나를 뜻해야 한다."""
        code = self.run_cli("candidate", "new", "--review-task", "1",
                            "--add", "harness/x.py", "없는파일.py")
        self.assertEqual(code, cli.EXIT_FAIL, self.output)

    def test_the_same_path_added_twice_is_refused_instead_of_folded(self):
        """두 번 지정한 경로를 조용히 하나로 접으면 등록된 것과 사람이 친 것이
        달라진다. 어느 쪽이 이겼는지 나중에 아무도 모른다."""
        code = self.run_cli("candidate", "new", "--review-task", "1",
                            "--add", "harness/x.py",
                            self.source("a.py", "가\n"),
                            "--add", "harness/x.py",
                            self.source("b.py", "나\n"))
        self.assertEqual(code, cli.EXIT_FAIL, self.output)
        self.assertIn("두 번", self.output)
        self.assertFalse((self.repo.root / promotion.CANDIDATES_DIR).exists())

    def test_the_same_path_added_and_deleted_is_refused_instead_of_folded(self):
        code = self.run_cli("candidate", "new", "--review-task", "1",
                            "--add", "harness/x.py", self.source(),
                            "--delete", "harness/x.py")
        self.assertEqual(code, cli.EXIT_FAIL, self.output)
        self.assertIn("두 번", self.output)

    def test_delete_is_registered_as_a_deletion(self):
        code = self.run_cli("candidate", "new", "--review-task", "2",
                            "--id", "cand-del", "--delete", "harness/x.py")
        self.assertEqual(code, cli.EXIT_OK, self.output)
        loaded = promotion.load_candidate("cand-del", root=self.repo.root)
        self.assertIs(loaded.items["harness/x.py"], promotion.DELETED)

    def test_list_shows_what_was_registered(self):
        self.run_cli("candidate", "new", "--review-task", "5",
                     "--id", "cand-a", "--add", "harness/x.py", self.source())
        self.out = io.StringIO()
        code = self.run_cli("candidate", "list")
        self.assertEqual(code, cli.EXIT_OK, self.output)
        self.assertIn("cand-a", self.output)
        self.assertIn("task #5", self.output)

    def test_list_on_an_empty_repository_is_not_a_failure(self):
        self.assertEqual(self.run_cli("candidate", "list"), cli.EXIT_OK)
        self.assertIn("없음", self.output)

    def test_list_reports_a_candidate_that_no_longer_matches_its_manifest(self):
        """등록 뒤에 손댄 candidate 는 조용히 건너뛰지 않는다."""
        self.run_cli("candidate", "new", "--review-task", "5",
                     "--id", "cand-b", "--add", "harness/x.py", self.source())
        (self.repo.root / promotion.CANDIDATES_DIR / "cand-b"
         / promotion.FILES_NAME / "harness/x.py").write_text("손댔다\n",
                                                             encoding="utf-8")
        self.out = io.StringIO()
        code = self.run_cli("candidate", "list")
        self.assertEqual(code, cli.EXIT_FAIL, self.output)
        self.assertIn("cand-b", self.output)

    def test_show_prints_the_binding_that_was_stamped_at_registration(self):
        self.run_cli("candidate", "new", "--review-task", "9",
                     "--id", "cand-c", "--add", "harness/x.py", self.source())
        self.out = io.StringIO()
        code = self.run_cli("candidate", "show", "cand-c")
        self.assertEqual(code, cli.EXIT_OK, self.output)
        self.assertIn("cand-c", self.output)
        self.assertIn("#9", self.output)
        self.assertIn("harness/x.py", self.output)

    def test_show_on_an_unknown_id_is_a_failure(self):
        self.assertEqual(self.run_cli("candidate", "show", "nope"),
                         cli.EXIT_FAIL)


# ==================================================== 5. promote (AC2/AC4)

def _record(decision: str, **kw) -> promotion.Record:
    return promotion.Record(promotion_id="promo-x", candidate_id="cand-x",
                            started_at="t0", decision=decision,
                            reasons=["근거 한 줄"], **kw)


class PromoteCommandTest(CliTestCase):

    def stub(self, decision: str):
        """`promote()` 를 결정 하나로 대신한다. 종료 코드만 보는 자리다."""
        seen = {}

        def fake(candidate_id, **kwargs):
            seen["candidate_id"] = candidate_id
            seen.update(kwargs)
            return _record(decision)

        self.seen = seen
        return mock.patch.object(promotion, "promote", fake)

    def test_promoted_is_zero(self):
        with self.stub(promotion.PROMOTED):
            code = self.run_cli("promote", "--candidate", "cand-x",
                                "--test-module", "tests.test_parse")
        self.assertEqual(code, cli.EXIT_OK, self.output)
        self.assertIn(promotion.PROMOTED, self.output)

    def test_rejected_is_one(self):
        with self.stub(promotion.REJECTED):
            code = self.run_cli("promote", "--candidate", "cand-x",
                                "--test-module", "tests.test_parse")
        self.assertEqual(code, cli.EXIT_FAIL, self.output)
        self.assertIn(promotion.REJECTED, self.output)

    def test_human_required_is_two_and_says_so(self):
        with self.stub(promotion.HUMAN_REQUIRED):
            code = self.run_cli("promote", "--candidate", "cand-x",
                                "--test-module", "tests.test_parse")
        self.assertEqual(code, cli.EXIT_HUMAN, self.output)
        self.assertIn(promotion.HUMAN_REQUIRED, self.output)
        self.assertIn("사람 판단", self.output)

    def test_rejection_and_human_required_never_share_a_code(self):
        """AC4 의 핵심. 둘이 같은 코드면 개입 횟수를 셀 수 없다."""
        self.assertNotEqual(cli._promotion_exit(promotion.REJECTED),
                            cli._promotion_exit(promotion.HUMAN_REQUIRED))
        self.assertEqual(cli._promotion_exit(promotion.HUMAN_REQUIRED),
                         cli.EXIT_HUMAN)

    def test_rolled_back_and_recovery_required_are_failures_not_human_calls(self):
        for decision in (promotion.ROLLED_BACK, promotion.RECOVERY_REQUIRED):
            with self.subTest(decision=decision):
                self.assertEqual(cli._promotion_exit(decision), cli.EXIT_FAIL)

    def test_an_unknown_decision_is_not_success(self):
        self.assertEqual(cli._promotion_exit("무엇인지 모르겠다"), cli.EXIT_FAIL)
        self.assertEqual(cli._promotion_exit(""), cli.EXIT_FAIL)

    def test_the_command_hands_the_pipeline_what_it_needs(self):
        with self.stub(promotion.PROMOTED):
            self.run_cli("promote", "--candidate", "cand-x",
                         "--test-module", "tests.test_parse",
                         "--review-task", "4")
        self.assertEqual(self.seen["candidate_id"], "cand-x")
        self.assertEqual(self.seen["test_module"], "tests.test_parse")
        self.assertEqual(self.seen["review_task_id"], "4")
        self.assertEqual(self.seen["root"], self.repo.root)

    def test_a_shell_looking_test_module_is_refused_by_the_library(self):
        """CLI 는 검사하지 않는다. `assert_test_module()` 이 거부한다."""
        code = self.run_cli("promote", "--candidate", "cand-x",
                            "--test-module", "rm -rf /")
        self.assertEqual(code, cli.EXIT_FAIL, self.output)
        self.assertIn("테스트 모듈", self.output)

    def test_an_unknown_candidate_is_rejected_without_the_plane(self):
        """스텁 없이 실제 파이프라인을 돌린다 — 평면 앞에서 거부된다."""
        code = self.run_cli("promote", "--candidate", "nope",
                            "--test-module", "tests.test_parse")
        self.assertEqual(code, cli.EXIT_FAIL, self.output)
        self.assertIn(promotion.REJECTED, self.output)
        trail = promotion.audit_trail(self.repo.root)
        self.assertEqual([e["decision"] for e in trail], [promotion.REJECTED])


# ================================================= 6. 승격 기록 조회

class PromotionsCommandTest(CliTestCase):

    def test_audit_shows_the_refusals_too(self):
        self.run_cli("candidate", "new", "--review-task", "1",
                     "--producer-outcome", "sop_" + "a" * 32,
                     "--add", ".git/config", self.source())
        self.out = io.StringIO()
        code = self.run_cli("promotions", "audit")
        self.assertEqual(code, cli.EXIT_OK, self.output)
        self.assertIn(promotion.REJECTED, self.output)

    def test_audit_on_an_empty_repository_is_not_a_failure(self):
        self.assertEqual(self.run_cli("promotions", "audit"), cli.EXIT_OK)
        self.assertIn("없음", self.output)

    def test_unfinished_is_clean_when_nothing_is_pending(self):
        self.assertEqual(self.run_cli("promotions", "unfinished"), cli.EXIT_OK)

    def test_unfinished_reports_a_stuck_journal_as_a_failure(self):
        home = self.repo.root / promotion.LKG_DIR / "promo-stuck"
        home.mkdir(parents=True)
        (home / promotion.JOURNAL_NAME).write_text(
            '{"stage": "APPLYING"}', encoding="utf-8")
        code = self.run_cli("promotions", "unfinished")
        self.assertEqual(code, cli.EXIT_FAIL, self.output)
        self.assertIn("promo-stuck", self.output)


# ======================================================== 7. recover (AC3)

class RecoverCommandTest(CliTestCase):

    def stub(self, report):
        seen = {}

        def fake(capability, **kwargs):
            seen["capability"] = capability
            seen.update(kwargs)
            return report

        self.seen = seen
        return mock.patch.object(recovery, "invoke", fake)

    def action(self, decision: str, **kw):
        return recovery.ActionReport(action="stub", decision=decision,
                                     reasons=["근거"], **kw)

    def plane(self, ok: bool):
        return recovery.ControlPlaneReport(
            root=str(self.repo.root), lkg="",
            checks=[recovery.Check(name="state_stores", ok=ok, detail="d")])

    def test_verify_maps_to_the_control_plane_check(self):
        with self.stub(self.plane(True)):
            code = self.run_cli("recover", "verify")
        self.assertEqual(code, cli.EXIT_OK, self.output)
        self.assertEqual(self.seen["capability"], "verify_control_plane")
        self.assertEqual(self.seen["root"], self.repo.root)
        self.assertIn(recovery.HEALTHY, self.output)

    def test_a_damaged_plane_is_a_failure_not_a_human_call(self):
        with self.stub(self.plane(False)):
            code = self.run_cli("recover", "verify")
        self.assertEqual(code, cli.EXIT_FAIL, self.output)
        self.assertIn(recovery.DAMAGED, self.output)

    def test_restore_maps_to_the_last_known_good_capability(self):
        with self.stub(self.action(recovery.RESTORED)):
            code = self.run_cli("recover", "restore")
        self.assertEqual(code, cli.EXIT_OK, self.output)
        self.assertEqual(self.seen["capability"], "restore_last_known_good")

    def test_restore_that_needs_a_human_is_two(self):
        with self.stub(self.action(recovery.HUMAN_REQUIRED)):
            code = self.run_cli("recover", "restore")
        self.assertEqual(code, cli.EXIT_HUMAN, self.output)
        self.assertIn(recovery.HUMAN_REQUIRED, self.output)
        self.assertIn("사람 판단", self.output)

    def test_an_unfinished_action_is_a_failure(self):
        with self.stub(self.action("")):
            code = self.run_cli("recover", "restore")
        self.assertEqual(code, cli.EXIT_FAIL, self.output)

    def test_quarantine_passes_the_worker_and_reason(self):
        with self.stub(self.action(recovery.QUARANTINED)):
            code = self.run_cli("recover", "quarantine", "--worker", "w1",
                                "--reason", "표본")
        self.assertEqual(code, cli.EXIT_OK, self.output)
        self.assertEqual(self.seen["capability"], "quarantine_worker")
        self.assertEqual(self.seen["worker"], "w1")
        self.assertEqual(self.seen["reason"], "표본")

    def test_kill_passes_the_signal_name_for_the_library_to_check(self):
        with self.stub(self.action(recovery.KILLED)):
            code = self.run_cli("recover", "kill", "--worker", "w1",
                                "--sig", "KILL")
        self.assertEqual(code, cli.EXIT_OK, self.output)
        self.assertEqual(self.seen["capability"], "kill_worker")
        self.assertEqual(self.seen["sig"], "KILL")

    def test_restart_maps_to_the_restart_capability(self):
        with self.stub(self.action(recovery.RESTARTED)):
            code = self.run_cli("recover", "restart", "--worker", "w1")
        self.assertEqual(code, cli.EXIT_OK, self.output)
        self.assertEqual(self.seen["capability"], "restart_worker")
        self.assertEqual(self.seen["worker"], "w1")

    def test_the_worker_argument_never_becomes_the_capability_name(self):
        """E5 — 사용자 입력이 능력 이름 자리로 가지 않는다."""
        with self.stub(self.action(recovery.KILLED)):
            self.run_cli("recover", "kill", "--worker", "restore_last_known_good")
        self.assertEqual(self.seen["capability"], "kill_worker")
        self.assertEqual(self.seen["worker"], "restore_last_known_good")

    def test_an_unregistered_worker_is_refused_by_the_supervisor(self):
        """스텁 없이 실제 `invoke()` 를 거친다."""
        code = self.run_cli("recover", "kill", "--worker", "nope")
        self.assertEqual(code, cli.EXIT_FAIL, self.output)

    def test_a_bad_signal_is_refused_by_the_supervisor(self):
        recovery.register_worker(worker="w1", root=self.repo.root)
        code = self.run_cli("recover", "kill", "--worker", "w1", "--sig", "HUP")
        self.assertEqual(code, cli.EXIT_FAIL, self.output)
        self.assertIn("HUP", self.output)

    def test_an_unknown_subcommand_never_reaches_invoke(self):
        with mock.patch.object(recovery, "invoke") as spy:
            with self.assertRaises(SystemExit):
                self.run_cli("recover", "recover_incomplete")
        spy.assert_not_called()


# ================================================== 8. 기존 CLI 는 그대로 (AC5)

#: #98 **이전부터** 있던 최상위 명령. 이 목록이 줄면 무언가를 깨뜨린 것이다.
EXISTING_COMMANDS = frozenset({
    "goal", "plan", "task", "test", "review", "findings", "gate", "validate",
    "complete", "board", "status", "transitions", "trace", "memory", "evolve",
    "tool", "context", "events",
})

#: #98 이 더한 것 전부.
ADDED_COMMANDS = frozenset({"candidate", "promote", "promotions", "recover",
                            "exec"})  # exec 는 ACP-0011 이 넣었다


def top_level_commands() -> set:
    import argparse
    for action in cli.build_parser()._actions:
        if isinstance(action, argparse._SubParsersAction):
            return set(action.choices)
    raise AssertionError("서브커맨드가 없다")


class ExistingCliUnchangedTest(CliTestCase):

    def test_the_command_set_is_the_old_one_plus_exactly_the_new_ones(self):
        self.assertEqual(top_level_commands(),
                         set(EXISTING_COMMANDS | ADDED_COMMANDS))

    def test_the_added_commands_do_not_shadow_an_existing_one(self):
        self.assertEqual(EXISTING_COMMANDS & ADDED_COMMANDS, set())

    def test_existing_commands_still_bind_to_their_own_handlers(self):
        parser = cli.build_parser()
        for argv, fn in (
            (["status"], cli.cmd_status),
            (["board"], cli.cmd_board),
            (["goal", "list"], cli.cmd_goal_list),
            (["task", "list"], cli.cmd_task_list),
            (["gate"], cli.cmd_gate),
            (["validate"], cli.cmd_validate),
            (["complete"], cli.cmd_complete),
            (["test", "run"], cli.cmd_test_run),
            (["events"], cli.cmd_events),
        ):
            with self.subTest(argv=argv):
                self.assertIs(parser.parse_args(argv).fn, fn)

    def test_an_existing_command_still_prints_what_it_printed(self):
        code = self.run_cli("goal", "new", "제목")
        self.assertEqual(code, 0, self.output)
        self.assertIn("goal #1 생성: 제목", self.output)
        self.out = io.StringIO()
        self.assertEqual(self.run_cli("goal", "list"), 0)
        self.assertIn("제목", self.output)

    def test_the_shared_error_path_of_existing_commands_is_untouched(self):
        """`main()` 은 예전처럼 `TaskError` 를 2 로 낸다.

        그래서 새 명령들은 예상 가능한 실패를 **자기 안에서** 1 로 잡는다 —
        같은 2 가 두 가지를 뜻하면 자동화가 사람 개입을 셀 수 없다.
        """
        self.assertEqual(self.run_cli("task", "show", "999"), 2)
        self.assertIn("harness", self.output)

    def test_the_new_commands_do_not_fall_into_that_shared_path(self):
        """`FileNotFoundError` 는 `main()` 이 2 로 내는 것 중 하나다.

        새 명령이 그것을 그대로 흘리면 "사람 판단" 과 "파일이 없다" 가 같은
        코드가 된다. 각 명령이 자기 안에서 1 로 잡는지 실제로 재 본다.
        """
        with mock.patch.object(promotion, "promote",
                               side_effect=FileNotFoundError("없다")):
            code = self.run_cli("promote", "--candidate", "c",
                                "--test-module", "tests.test_parse")
        self.assertEqual(code, cli.EXIT_FAIL, self.output)
        with mock.patch.object(recovery, "invoke",
                               side_effect=FileNotFoundError("없다")):
            self.out = io.StringIO()
            code = self.run_cli("recover", "verify")
        self.assertEqual(code, cli.EXIT_FAIL, self.output)


if __name__ == "__main__":
    unittest.main()
