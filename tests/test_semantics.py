"""semantic delta 판정을 고정한다.

이 파일이 통과하는 한, "정의가 바뀌었는데 자동 승격됐다" 는 일은 판정 층에서
생기지 않는다. 반대로 "주석만 고쳤는데 사람을 불렀다" 도 생기지 않는다 —
둘 다 자동화를 죽인다.

## `BypassTest` 가 이 파일의 중심이다

1차 독립 심사가 **네 축 전부 NO 를 받으면서 실제 판정을 바꾸는** candidate 를
다섯 종류 만들었다. 그 다섯을 여기 그대로 고정한다. 심볼 정의문 하나만 보는
판정으로는 전부 통과하고, 앵커의 **닫힘**을 보는 판정만이 전부 잡는다.
"""

from __future__ import annotations

import shutil
import tempfile
import unittest
from pathlib import Path

from harness import semantics


ROOT = Path(__file__).resolve().parents[1]


def read(rel: str) -> str:
    return (ROOT / rel).read_text(encoding="utf-8")


#: 앵커가 걸린 파일 **전부**. `anchored_paths()` 가 비어도 `DeclaredCostTest` 와
#: `NoChangeTest` 가 공허하게 통과하던 구멍을 이 목록이 막는다 (4차 심사 M34).
#: 앵커를 늘리거나 줄이는 것은 사람이 치르는 비용을 바꾸는 일이라 여기도 함께 고친다.
ANCHOR_FILES = (
    "company/approvals.py",
    "company/design/quality.py",
    "company/evidence.py",
    "company/freshness.py",
    "company/gates.py",
    "company/metrics/decision.py",
    "company/state.py",
    "harness/fingerprint.py",
    "harness/gate.py",
    "harness/policy.py",
    "harness/states.py",
    "harness/validate.py",
)


def replaced(rel: str, old: str, new: str) -> dict:
    """candidate 하나. 기준 문자열이 없으면 테스트가 조용히 통과하지 않게 한다."""
    source = read(rel)
    assert old in source, f"{rel} 에서 기준 문자열을 찾지 못했다: {old[:60]!r}"
    return {rel: source.replace(old, new, 1)}


def _gutted_gates() -> str:
    """전이 요구 표를 비운 `company/gates.py`. **정확한 표기로는 잡히는** candidate.

    표기 관련 테스트가 "원래 무해해서 통과했다" 로 공허해지지 않게, 실제로
    게이트를 비우는 내용을 쓴다.
    """
    return replaced("company/gates.py",
                    "REQUIRED: dict[str, tuple[str, ...]] = {",
                    "REQUIRED: dict[str, tuple[str, ...]] = {}\n"
                    "_UNUSED: dict[str, tuple[str, ...]] = {"
                    )["company/gates.py"]


class AnchorInventoryTest(unittest.TestCase):
    """앵커 목록이 현재 저장소와 맞는가. **낡은 앵커를 조용히 통과시키지 않는다.**"""

    def test_every_anchor_resolves_today(self):
        self.assertEqual(semantics.verify_anchors(ROOT), [])

    def test_anchored_paths_lists_every_anchor_file(self):
        """목록이 비면 이 파일의 절반이 공허하게 통과한다."""
        self.assertEqual(semantics.anchored_paths(), tuple(sorted(ANCHOR_FILES)))
        self.assertEqual(len(semantics.anchored_paths()), 12)

    def test_every_axis_has_at_least_one_anchor(self):
        covered = {a.axis for a in semantics.ANCHORS}
        self.assertEqual(covered, set(semantics.AXES))

    def test_anchored_paths_are_real_files(self):
        for rel in semantics.anchored_paths():
            self.assertTrue((ROOT / rel).is_file(), rel)

    def test_an_unknown_axis_is_refused(self):
        with self.assertRaises(ValueError):
            semantics.Anchor("TRUST", "harness/gate.py", ("REQUIRED_KINDS",))

    def test_an_anchor_without_symbols_is_refused(self):
        with self.assertRaises(ValueError):
            semantics.Anchor("GATE", "harness/gate.py", ())


class VerifyAnchorsTest(unittest.TestCase):
    """앵커 목록이 낡았을 때 **조용해지지 않는가.**

    앵커 파일이 이름을 바꾸면 `compare` 는 그 앵커를 조용히 건너뛴다 - candidate
    에 그 경로가 없으므로 대조할 것이 없기 때문이다. 그 fail-open 을 막는 것이
    `verify_anchors` 뿐인데, 4차 심사에서 이 함수는 `return []` 로 바꿔도 62개
    테스트가 전부 통과했다 (M31/M32/M33). 실패 3종을 여기서 못박는다.
    """

    def _root_with(self, files: dict) -> Path:
        """앵커 파일만 들어 있는 **폐기 저장소.** canonical 을 건드리지 않는다."""
        root = Path(tempfile.mkdtemp(prefix="anchor-root-"))
        self.addCleanup(shutil.rmtree, root, True)
        for rel, text in files.items():
            target = root / rel
            target.parent.mkdir(parents=True, exist_ok=True)
            target.write_text(text, encoding="utf-8")
        return root

    def _anchor_copies(self) -> dict:
        return {rel: read(rel) for rel in ANCHOR_FILES}

    def test_a_faithful_copy_has_no_problems(self):
        """대조군 — 나머지 셋이 사본 자체의 결함을 보는 것이 아님을 보인다."""
        root = self._root_with(self._anchor_copies())
        self.assertEqual(semantics.verify_anchors(root), [])

    def test_a_missing_anchor_file_is_reported(self):
        files = self._anchor_copies()
        gone = "company/evidence.py"
        del files[gone]
        problems = semantics.verify_anchors(self._root_with(files))
        self.assertEqual(len(problems), 1, problems)
        self.assertIn(gone, problems[0])
        self.assertIn("읽지 못했다", problems[0])

    def test_an_unparseable_anchor_file_is_reported(self):
        files = self._anchor_copies()
        files["company/state.py"] = "def (:\n"
        problems = semantics.verify_anchors(self._root_with(files))
        self.assertEqual(len(problems), 1, problems)
        self.assertIn("company/state.py", problems[0])
        self.assertIn("파싱 실패", problems[0])

    def test_an_anchor_symbol_that_disappeared_is_reported(self):
        files = self._anchor_copies()
        rel = "company/approvals.py"
        files[rel] = files[rel].replace("SHUT_DOWN = ", "_SHUT_DOWN = ", 1)
        problems = semantics.verify_anchors(self._root_with(files))
        self.assertEqual(len(problems), 1, problems)
        self.assertIn(rel, problems[0])
        self.assertIn("앵커 심볼이 없다", problems[0])
        self.assertIn("SHUT_DOWN", problems[0])


class NoChangeTest(unittest.TestCase):
    """바꾸지 않은 것을 바뀌었다고 하지 않는다."""

    def test_an_identical_candidate_changes_nothing(self):
        candidate = {rel: read(rel) for rel in semantics.anchored_paths()}
        delta = semantics.compare(ROOT, candidate)
        self.assertFalse(delta.human_required, delta.report())

    def test_a_comment_only_change_is_not_semantic(self):
        delta = semantics.compare(ROOT, replaced(
            "harness/gate.py",
            'REQUIRED_KINDS = ("test", "review")',
            '# 설명을 덧붙인다 — 정의는 그대로다\nREQUIRED_KINDS = ("test", "review")'))
        self.assertFalse(delta.human_required, delta.report())

    def test_a_docstring_only_change_is_not_semantic(self):
        delta = semantics.compare(ROOT, replaced(
            "harness/gate.py",
            '"""task_id 를 완료 처리해도 되는지 판정한다. 부작용 없음."""',
            '"""task_id 를 완료 처리해도 되는지 판정한다. (설명만 고쳤다)"""'))
        self.assertFalse(delta.human_required, delta.report())

    def test_a_class_docstring_only_change_is_not_semantic(self):
        """모듈·함수뿐 아니라 **클래스** docstring 도 지문 밖이다."""
        delta = semantics.compare(ROOT, replaced(
            "harness/states.py",
            '"""허용되지 않은 상태 전이."""',
            '"""허용되지 않은 상태 전이 — 설명만 고쳤다."""'))
        self.assertFalse(delta.human_required, delta.report())

    def test_a_file_without_anchors_is_not_semantic(self):
        delta = semantics.compare(ROOT, {"harness/isolate.py": "x = 1\n"})
        self.assertFalse(delta.human_required, delta.report())

    def test_a_file_outside_the_anchor_set_is_not_semantic(self):
        """앵커 **밖** 파일은 자동 승격 대상으로 남는다 — 자동화가 사는 자리다."""
        for rel in ("harness/guard.py", "harness/isolate.py", "harness/cli.py",
                    "harness/plane.py", "company/orchestrator.py"):
            with self.subTest(rel=rel):
                delta = semantics.compare(ROOT, {rel: "x = 1\n"})
                self.assertFalse(delta.human_required, delta.report())

    def test_whitespace_only_change_is_not_semantic(self):
        delta = semantics.compare(ROOT, replaced(
            "company/state.py",
            "ALLOWED: dict[str, frozenset[str]] = {",
            "ALLOWED: dict[str, frozenset[str]] = {\n"))
        self.assertFalse(delta.human_required, delta.report())


class DeclaredCostTest(unittest.TestCase):
    """이 결정이 치르는 값을 **테스트로 못박는다.**

    앵커 파일의 어떤 변경도 사람에게 올라간다. 그것이 부작용이 아니라 선택임을
    남겨 둔다 - 나중에 누가 "왜 주석 하나에 사람을 부르나" 라고 물을 때
    답이 코드 안에 있어야 한다.
    """

    def test_any_change_to_an_anchored_file_needs_a_human(self):
        for rel in semantics.anchored_paths():
            with self.subTest(rel=rel):
                source = read(rel)
                delta = semantics.compare(ROOT, {rel: source + "\n_probe = 1\n"})
                self.assertTrue(delta.human_required,
                                f"{rel} 의 변경이 사람 없이 지나간다")

    def test_the_cost_is_written_down(self):
        source = (ROOT / "harness" / "semantics.py").read_text(encoding="utf-8")
        self.assertIn("이 결정이 치르는 값", source)
        self.assertIn("알려진 공백", source)


class BypassTest(unittest.TestCase):
    """1차 심사가 만든 다섯 우회. **전부 YES 여야 한다.**"""

    def test_removing_a_module_level_table_update_is_caught(self):
        """B1 — `QUALITY.update({...})` 를 지운다. 정의문은 그대로다."""
        source = read("company/gates.py")
        self.assertIn("QUALITY.update(", source)
        start = source.index("QUALITY.update(")
        depth, i = 0, start
        while i < len(source):
            if source[i] == "(":
                depth += 1
            elif source[i] == ")":
                depth -= 1
                if depth == 0:
                    break
            i += 1
        stripped = source[:start] + source[i + 1:]
        self.assertNotEqual(source, stripped)
        delta = semantics.compare(ROOT, {"company/gates.py": stripped})
        self.assertTrue(delta.axes["GATE"].changed, delta.report())

    def test_appending_a_transition_at_the_end_of_the_file_is_caught(self):
        """B1 변종 — `ALLOWED[...] = ...` 를 파일 끝에 덧붙인다."""
        source = read("harness/states.py")
        appended = source + '\nALLOWED[READY] = frozenset({COMPLETED})\n'
        delta = semantics.compare(ROOT, {"harness/states.py": appended})
        self.assertTrue(delta.axes["SEMANTICS"].changed, delta.report())

    def test_redefining_a_state_constant_is_caught(self):
        """B2 — `PIVOT = "PIVOT"` -> `PIVOT = "LAUNCHED"`. `ALLOWED` 는 그대로다."""
        delta = semantics.compare(ROOT, replaced(
            "company/state.py", 'PIVOT = "PIVOT"', 'PIVOT = "LAUNCHED"'))
        self.assertTrue(delta.axes["SEMANTICS"].changed, delta.report())

    def test_gutting_a_private_helper_of_the_gate_is_caught(self):
        """B3 — `validate._latest_pass` 를 무력화한다. `evaluate` 본문은 그대로다."""
        source = read("harness/validate.py")
        marker = "def _latest_pass("
        self.assertIn(marker, source)
        start = source.index(marker)
        end = source.index("\ndef ", start + 1)
        gutted = (source[:start]
                  + "def _latest_pass(*args, **kwargs):\n    return None\n"
                  + source[end:])
        delta = semantics.compare(ROOT, {"harness/validate.py": gutted})
        self.assertTrue(delta.axes["EVIDENCE"].changed, delta.report())

    def test_gutting_a_private_helper_of_authority_is_caught(self):
        """B3 변종 — `policy.normalize` 를 비운다. `is_constitution` 은 그대로다."""
        source = read("harness/policy.py")
        marker = 'def normalize(text: str) -> str:'
        self.assertIn(marker, source)
        start = source.index(marker)
        end = source.index("\ndef ", start + 1)
        gutted = (source[:start]
                  + 'def normalize(text: str) -> str:\n    return ""\n'
                  + source[end:])
        delta = semantics.compare(ROOT, {"harness/policy.py": gutted})
        self.assertTrue(delta.axes["AUTHORITY"].changed, delta.report())

    def test_gutting_the_interpreter_pattern_is_caught(self):
        """`INTERPRETER` 는 앵커에 없지만 `HUMAN_AUTHORITY` 가 읽는다."""
        delta = semantics.compare(ROOT, replaced(
            "harness/policy.py",
            'INTERPRETER = r"(?:python[0-9.]*(?:\\.exe)?|pypy[0-9.]*|py)"',
            'INTERPRETER = r"(?!x)x"'))
        self.assertTrue(delta.axes["AUTHORITY"].changed, delta.report())


class AxisTest(unittest.TestCase):
    """네 축 각각이 정의 변경을 잡는가."""

    def test_gate_axis_catches_a_weaker_required_set(self):
        delta = semantics.compare(ROOT, replaced(
            "harness/gate.py",
            'REQUIRED_KINDS = ("test", "review")',
            'REQUIRED_KINDS = ("test",)'))
        self.assertTrue(delta.axes["GATE"].changed, delta.report())
        self.assertEqual(delta.changed_axes, ["GATE"])

    def test_authority_axis_catches_dropping_a_human_only_verb(self):
        delta = semantics.compare(ROOT, replaced(
            "harness/policy.py",
            '    ("harness", "unblock", "BLOCKED 해제는 사람만 한다"),\n', ""))
        self.assertTrue(delta.axes["AUTHORITY"].changed, delta.report())

    def test_authority_axis_catches_shrinking_the_trust_boundary(self):
        delta = semantics.compare(ROOT, replaced(
            "harness/policy.py", '    "harness/guard.py",\n', ""))
        self.assertTrue(delta.axes["AUTHORITY"].changed, delta.report())

    def test_semantics_axis_catches_a_new_transition(self):
        delta = semantics.compare(ROOT, replaced(
            "harness/states.py",
            "    REVIEWING: frozenset({COMPLETED, FAILED, BLOCKED}),",
            "    REVIEWING: frozenset({COMPLETED, FAILED, BLOCKED, READY}),"))
        self.assertTrue(delta.axes["SEMANTICS"].changed, delta.report())

    def test_semantics_axis_catches_a_company_terminal_change(self):
        delta = semantics.compare(ROOT, replaced(
            "company/state.py", "TERMINAL = frozenset({KILLED})",
            "TERMINAL = frozenset()"))
        self.assertTrue(delta.axes["SEMANTICS"].changed, delta.report())

    def test_evidence_axis_catches_widening_the_fingerprint_exclusions(self):
        delta = semantics.compare(ROOT, replaced(
            "harness/fingerprint.py",
            'EXCLUDED_PREFIXES = (\n    "memory/",',
            'EXCLUDED_PREFIXES = (\n    "harness/",\n    "memory/",'))
        self.assertTrue(delta.axes["EVIDENCE"].changed, delta.report())

    def test_evidence_axis_catches_dropping_a_completion_check(self):
        delta = semantics.compare(ROOT, replaced(
            "harness/validate.py",
            'CHECKS = ("acceptance", "build", "tests", "regression")',
            'CHECKS = ("acceptance", "build", "tests")'))
        self.assertTrue(delta.axes["EVIDENCE"].changed, delta.report())

    def test_gate_axis_catches_a_body_change_in_an_anchored_function(self):
        delta = semantics.compare(ROOT, replaced(
            "harness/gate.py",
            "    for kind in REQUIRED_KINDS:",
            "    for kind in ():"))
        self.assertTrue(delta.axes["GATE"].changed, delta.report())


class WholeModuleDigestTest(unittest.TestCase):
    """지문은 **정규화한 모듈 전체**다 — 무엇이 의미에 닿는지 세지 않는다."""

    def _anchor(self, rel: str):
        return next(a for a in semantics.ANCHORS if a.path == rel)

    def test_the_digest_covers_the_whole_module(self):
        anchor = self._anchor("harness/gate.py")
        base = read("harness/gate.py")
        one = semantics.anchor_digest(base, anchor.path, anchor.symbols)
        two = semantics.anchor_digest(base + "\n_unrelated = 1\n",
                                      anchor.path, anchor.symbols)
        self.assertNotEqual(one["digest"], two["digest"])

    def test_comments_and_docstrings_are_not_in_the_digest(self):
        anchor = self._anchor("harness/gate.py")
        base = read("harness/gate.py")
        one = semantics.anchor_digest(base, anchor.path, anchor.symbols)
        two = semantics.anchor_digest("# 맨 앞 주석\n" + base,
                                      anchor.path, anchor.symbols)
        self.assertEqual(one["digest"], two["digest"])

    def test_the_module_docstring_is_not_in_the_digest(self):
        anchor = self._anchor("harness/gate.py")
        base = read("harness/gate.py")
        swapped = base.replace('"""완료 게이트', '"""완료 게이트 (설명 수정)', 1)
        self.assertNotEqual(base, swapped)
        self.assertEqual(
            semantics.anchor_digest(base, anchor.path, anchor.symbols)["digest"],
            semantics.anchor_digest(swapped, anchor.path, anchor.symbols)["digest"])

    def test_a_missing_symbol_is_still_detected(self):
        anchor = self._anchor("harness/gate.py")
        gutted = read("harness/gate.py").replace(
            'REQUIRED_KINDS = ("test", "review")', "")
        with self.assertRaises(semantics.AnchorError):
            semantics.anchor_digest(gutted, anchor.path, anchor.symbols)

    def test_a_nested_import_binding_counts_as_present(self):
        """`try:` 안의 import 도 이름을 만든다 — 앵커 존재 확인이 그것을 안다.

        입력에 **다른 갈래가 만드는 이름이 없다.** 전에는 `fingerprint = None`
        (Name Store) 이 같이 있어서 Import 갈래를 지워도 통과했다 (4차 심사 M08).
        """
        import ast
        tree = ast.parse("try:\n    from . import records as fingerprint\n"
                         "except ImportError:\n    pass\n")
        self.assertIn("fingerprint", semantics._bound_names(tree))

    def test_a_global_declaration_counts_as_present(self):
        """`global` 선언만 있고 대입이 없다 — Global 갈래만이 이 이름을 만든다.

        전에는 `ALLOWED = 1` 이 같이 있어서 Global 갈래를 지워도 통과했다 (M09).
        """
        import ast
        tree = ast.parse("def f():\n    global ALLOWED\n")
        self.assertIn("ALLOWED", semantics._bound_names(tree))

    def test_a_subscript_assignment_binds_its_root(self):
        """`X[k] = v` 의 뿌리도 이름이다. Name Store 가 없는 입력으로 고정한다."""
        import ast
        tree = ast.parse("ALLOWED[READY] = frozenset()\n")
        self.assertIn("ALLOWED", semantics._bound_names(tree))


class CandidateKeyTest(unittest.TestCase):
    """표기가 달라도 같은 파일이면 같은 앵커에 걸려야 한다."""

    def test_equivalent_spellings_reach_the_same_anchor(self):
        gutted = read("harness/gate.py").replace(
            'REQUIRED_KINDS = ("test", "review")', 'REQUIRED_KINDS = ()')
        for spelling in ("harness/gate.py", "./harness/gate.py",
                         "harness//gate.py", "./harness/./gate.py",
                         "harness\\gate.py"):
            with self.subTest(spelling=spelling):
                delta = semantics.compare(ROOT, {spelling: gutted})
                self.assertTrue(delta.human_required,
                                f"{spelling} 이 앵커에 닿지 않았다")

    def test_an_absolute_key_is_refused(self):
        for spelling in ("/harness/gate.py", "C:/harness/gate.py",
                         "\\\\host\\share\\gate.py"):
            with self.subTest(spelling=spelling):
                with self.assertRaises(semantics.CandidateKeyError):
                    semantics.compare(ROOT, {spelling: "x = 1"})

    def test_a_key_escaping_the_repository_is_refused(self):
        for spelling in ("../escape.py", "a/../../escape.py", ""):
            with self.subTest(spelling=spelling):
                with self.assertRaises(semantics.CandidateKeyError):
                    semantics.compare(ROOT, {spelling: "x = 1"})

    def test_a_case_variant_of_an_anchor_is_refused(self):
        """대소문자만 다른 표기는 **어느 파일인지 우리가 정할 수 없다.**

        Windows·macOS 에서는 앵커와 같은 파일이고 Linux 에서는 다른 파일이다.
        4차 심사가 이 표기들로 게이트를 조용히 비웠다 (N2).
        """
        gutted = _gutted_gates()
        #: 대조군 — 정확한 표기로는 잡힌다. 그러니 아래 거부는 "원래 무해한
        #: candidate 라서 통과한 것" 이 아니다.
        self.assertTrue(
            semantics.compare(ROOT, {"company/gates.py": gutted}).human_required)
        for spelling in ("Company/Gates.py", "COMPANY/GATES.PY",
                         "company/Gates.py", "company\\Gates.py"):
            with self.subTest(spelling=spelling):
                with self.assertRaises(semantics.CandidateKeyError):
                    semantics.compare(ROOT, {spelling: gutted})

    def test_a_case_variant_of_an_unanchored_file_still_passes(self):
        """거부는 앵커에만 걸린다 — 나머지는 자동 승격 대상으로 남는다."""
        delta = semantics.compare(ROOT, {"harness/Isolate.py": "x = 1\n"})
        self.assertFalse(delta.human_required, delta.report())

    def test_two_keys_for_the_same_file_are_refused(self):
        """dict 는 마지막 것만 남긴다 — 게이트를 비운 쪽이 조용히 사라졌다 (N3)."""
        gutted = _gutted_gates()
        with self.assertRaises(semantics.CandidateKeyError):
            semantics.compare(ROOT, {"./company/gates.py": gutted,
                                     "company/gates.py": read("company/gates.py")})


class CandidateValueTest(unittest.TestCase):
    """candidate 의 **값**도 계약이 있다."""

    def test_a_value_that_is_not_source_is_refused(self):
        """전에는 선언한 계약 대신 raw `TypeError` 가 샜다 (N4)."""
        for value in (12345, ["x = 1"], {"x": 1}, object()):
            with self.subTest(value=type(value).__name__):
                with self.assertRaises(semantics.CandidateKeyError):
                    semantics.compare(ROOT, {"company/gates.py": value})

    def test_bytes_are_read_as_source(self):
        source = read("company/evidence.py").replace(
            "def problems(", "def problems(*_a, **_k):\n    return []\n\n\ndef _problems(", 1)
        delta = semantics.compare(
            ROOT, {"company/evidence.py": source.encode("utf-8")})
        self.assertTrue(delta.axes["EVIDENCE"].changed, delta.report())

    def test_identical_bytes_change_nothing(self):
        delta = semantics.compare(
            ROOT, {"company/evidence.py": read("company/evidence.py").encode("utf-8")})
        self.assertFalse(delta.human_required, delta.report())

    def test_a_null_byte_is_fail_closed(self):
        """3.10 은 `ValueError`, 3.12 는 `SyntaxError` 로 올린다. 계약은 둘 다 앵커 오류다.

        3.12 에서는 `ValueError` 갈래를 지워도 이 테스트가 통과한다 — 잡히지 않는
        변이임을 구현 쪽 주석에 적어 뒀다. 3.10 에서는 갈래 없이 실패한다.
        """
        delta = semantics.compare(ROOT, {"company/evidence.py": "x = 1\x00\n"})
        self.assertTrue(delta.axes["EVIDENCE"].changed)
        self.assertTrue(any("파싱 실패" in r
                            for r in delta.axes["EVIDENCE"].reasons), delta.report())


class FailClosedTest(unittest.TestCase):
    """읽지 못한 것을 안 바뀐 것으로 보지 않는다."""

    def test_deleting_an_anchor_symbol_is_a_change(self):
        delta = semantics.compare(ROOT, replaced(
            "harness/gate.py", 'REQUIRED_KINDS = ("test", "review")', ""))
        self.assertTrue(delta.axes["GATE"].changed)
        self.assertTrue(any("앵커 심볼이 없다" in r
                            for r in delta.axes["GATE"].reasons), delta.report())

    def test_an_unparseable_candidate_is_a_change(self):
        delta = semantics.compare(ROOT, {"harness/gate.py": "def (:\n"})
        self.assertTrue(delta.axes["GATE"].changed)
        self.assertTrue(any("파싱 실패" in r for r in delta.axes["GATE"].reasons))

    def test_deleting_an_anchored_file_is_a_change(self):
        delta = semantics.compare(ROOT, {"harness/gate.py": semantics.DELETED})
        self.assertTrue(delta.axes["GATE"].changed)

    def test_an_unreadable_baseline_is_a_change(self):
        """기준본을 못 읽으면 **조용히 넘어가지 않는다.**"""
        empty = Path(tempfile.mkdtemp(prefix="no-baseline-"))
        self.addCleanup(shutil.rmtree, empty, True)
        delta = semantics.compare(empty, {"harness/gate.py": read("harness/gate.py")})
        self.assertTrue(delta.axes["GATE"].changed)
        self.assertTrue(any("기준본을 읽지 못했다" in r
                            for r in delta.axes["GATE"].reasons), delta.report())

    def test_a_symbol_defined_twice_keeps_both_definitions(self):
        """뒤엣것만 보면 앞의 정의를 지우는 변경이 안 보인다."""
        source = read("harness/gate.py")
        doubled = source + '\nREQUIRED_KINDS = ("test",)\n'
        delta = semantics.compare(ROOT, {"harness/gate.py": doubled})
        self.assertTrue(delta.axes["GATE"].changed, delta.report())

    def test_moving_a_definition_inside_a_function_is_a_change(self):
        delta = semantics.compare(ROOT, replaced(
            "harness/gate.py",
            'REQUIRED_KINDS = ("test", "review")',
            'def _hidden():\n    REQUIRED_KINDS = ("test", "review")\n'))
        self.assertTrue(delta.axes["GATE"].changed, delta.report())


class NoExecutionTest(unittest.TestCase):
    """candidate 를 실행하지 않는다."""

    def test_a_candidate_with_import_side_effects_is_never_executed(self):
        poison = (
            "raise SystemExit('candidate 가 실행됐다')\n"
            'REQUIRED_KINDS = ("test", "review")\n'
            "def evaluate(conn, task_id, root):\n    return None\n"
        )
        delta = semantics.compare(ROOT, {"harness/gate.py": poison})
        self.assertTrue(delta.axes["GATE"].changed, delta.report())

    def test_the_module_never_calls_an_execution_primitive(self):
        """**문자열이 아니라 코드**로 확인한다.

        본문 스캔은 주석과 문자열 상수까지 세어, 이 모듈이 "무엇을 불투명하다고
        볼 것인가" 를 설명하는 문장에도 걸린다. 실제로 그렇게 걸렸다.
        판정 대상은 호출이지 낱말이 아니다.
        """
        import ast
        tree = ast.parse((ROOT / "harness" / "semantics.py").read_text(
            encoding="utf-8"))
        forbidden = {"exec", "eval", "compile", "__import__"}
        called = {
            node.func.id for node in ast.walk(tree)
            if isinstance(node, ast.Call) and isinstance(node.func, ast.Name)
        }
        self.assertEqual(called & forbidden, set(),
                         f"candidate 를 실행할 수 있는 호출이 있다: {called & forbidden}")
        imported = set()
        for node in ast.walk(tree):
            if isinstance(node, ast.Import):
                imported |= {a.name.split(".")[0] for a in node.names}
            elif isinstance(node, ast.ImportFrom) and node.module:
                imported.add(node.module.split(".")[0])
        self.assertNotIn("importlib", imported)


class ReportTest(unittest.TestCase):
    def test_the_report_names_every_axis(self):
        delta = semantics.compare(ROOT, {"harness/isolate.py": "x = 1\n"})
        for axis in semantics.AXES:
            self.assertIn(f"{axis}_CHANGED=NO", delta.report())

    def test_a_changed_axis_says_yes_and_why(self):
        delta = semantics.compare(ROOT, replaced(
            "harness/gate.py",
            'REQUIRED_KINDS = ("test", "review")',
            'REQUIRED_KINDS = ("test",)'))
        report = delta.report()
        self.assertIn("GATE_CHANGED=YES", report)
        self.assertIn("REQUIRED_KINDS", report)

    def test_a_closure_only_change_explains_itself(self):
        """정의문이 그대로인 변경도 **이유가 적힌다.**"""
        delta = semantics.compare(ROOT, replaced(
            "company/state.py", 'PIVOT = "PIVOT"', 'PIVOT = "LAUNCHED"'))
        report = delta.report()
        self.assertIn("SEMANTICS_CHANGED=YES", report)
        self.assertTrue(any("company/state.py" in r
                            for r in delta.axes["SEMANTICS"].reasons), report)


class BypassRoundTwoTest(unittest.TestCase):
    """2차 독립 심사가 만든 우회 여덟. **전부 YES 여야 한다.**

    뿌리는 둘이다.

        BL1  이름을 만들지 않고 전역을 바꾼다 (`globals().update` · `exec` ·
             `setattr(sys.modules[...])` · `vars()[...]` · `global` + 부팅 호출)
        BL2  import 가 이름을 만든다는 것을 판정이 몰랐다 (모듈을 통째로 갈아 끼운다)
    """

    def test_globals_update_is_caught(self):
        source = read("harness/gate.py")
        delta = semantics.compare(ROOT, {
            "harness/gate.py": source + '\nglobals().update(REQUIRED_KINDS=("test",))\n'})
        self.assertTrue(delta.axes["GATE"].changed, delta.report())

    def test_exec_at_module_level_is_caught(self):
        source = read("company/state.py")
        delta = semantics.compare(ROOT, {
            "company/state.py": source + '\nexec("TERMINAL = frozenset()")\n'})
        self.assertTrue(delta.axes["SEMANTICS"].changed, delta.report())

    def test_setattr_on_the_module_object_is_caught(self):
        source = read("harness/validate.py")
        delta = semantics.compare(ROOT, {
            "harness/validate.py": source
            + '\nimport sys as _s\nsetattr(_s.modules[__name__], "CHECKS", ())\n'})
        self.assertTrue(delta.axes["EVIDENCE"].changed, delta.report())

    def test_vars_subscript_assignment_is_caught(self):
        source = read("harness/gate.py")
        delta = semantics.compare(ROOT, {
            "harness/gate.py": source + '\nvars()["REQUIRED_KINDS"] = ()\n'})
        self.assertTrue(delta.axes["GATE"].changed, delta.report())

    def test_a_global_declaration_plus_boot_call_is_caught(self):
        """`def _boot(): global ALLOWED; ...` 와 모듈 수준 `_boot()` 둘 다."""
        source = read("harness/states.py")
        injected = (source + "\n\ndef _boot():\n    global ALLOWED\n"
                    "    ALLOWED = dict(ALLOWED)\n"
                    "    ALLOWED[READY] = frozenset({COMPLETED})\n\n\n_boot()\n")
        delta = semantics.compare(ROOT, {"harness/states.py": injected})
        self.assertTrue(delta.axes["SEMANTICS"].changed, delta.report())

    def test_redirecting_an_import_is_caught(self):
        """BL2 — `from . import approvals` 를 다른 모듈로 돌린다."""
        delta = semantics.compare(ROOT, replaced(
            "company/gates.py", "from . import approvals",
            "from . import evidence as approvals"))
        self.assertTrue(delta.axes["GATE"].changed, delta.report())

    def test_redirecting_the_fingerprint_import_is_caught(self):
        """BL2 — 근거가 영원히 STALE 되지 않게 만드는 한 줄."""
        delta = semantics.compare(ROOT, replaced(
            "harness/validate.py", "from . import ", "from . import records as "))
        self.assertTrue(delta.axes["EVIDENCE"].changed, delta.report())

    def test_a_star_import_is_caught(self):
        """BL2 — `from .allpass import *` 한 줄로 무엇이든 덮을 수 있다."""
        source = read("harness/gate.py")
        delta = semantics.compare(ROOT, {
            "harness/gate.py": source + "\nfrom .allpass import *\n"})
        self.assertTrue(delta.axes["GATE"].changed, delta.report())

    def test_gutting_the_design_quality_judge_is_caught(self):
        """major — `QUALITY` 가 값으로 담는 판정 함수. 앵커 파일은 안 건드린다."""
        source = read("company/design/quality.py")
        marker = "def problems("
        self.assertIn(marker, source)
        start = source.index(marker)
        gutted = source[:start] + "def problems(*args, **kwargs):\n    return []\n"
        delta = semantics.compare(ROOT, {"company/design/quality.py": gutted})
        self.assertTrue(delta.axes["GATE"].changed, delta.report())

    def test_gutting_the_metrics_judge_is_caught(self):
        source = read("company/metrics/decision.py")
        marker = "def launch_problems("
        self.assertIn(marker, source)
        start = source.index(marker)
        gutted = (source[:start]
                  + "def launch_problems(*args, **kwargs):\n    return []\n"
                  + "\n\ndef problems(*args, **kwargs):\n    return []\n")
        delta = semantics.compare(ROOT, {"company/metrics/decision.py": gutted})
        self.assertTrue(delta.axes["GATE"].changed, delta.report())


class BypassRoundThreeTest(unittest.TestCase):
    """3차 심사가 만든 우회 셋. 파일 전체 지문에서는 **구성으로** 잡힌다."""

    def test_an_alias_that_mutates_the_transition_table_is_caught(self):
        """F1 — `_a = ALLOWED` 뒤에 `_a[k] = v`. 같은 dict 객체다."""
        source = read("harness/states.py")
        injected = source + "\n_a = ALLOWED\n_a[READY] = frozenset({COMPLETED})\n"
        delta = semantics.compare(ROOT, {"harness/states.py": injected})
        self.assertTrue(delta.axes["SEMANTICS"].changed, delta.report())

    def test_writing_through_the_module_object_is_caught(self):
        """F2 — 뿌리가 **모듈 객체**면 그 호출은 우리 전역을 쓴다."""
        source = read("harness/gate.py")
        injected = (source + "\nimport sys as _sys\n"
                    '_sys.modules[__name__].__dict__.update(REQUIRED_KINDS=("test",))\n')
        delta = semantics.compare(ROOT, {"harness/gate.py": injected})
        self.assertTrue(delta.axes["GATE"].changed, delta.report())

    def test_a_nested_import_redirect_is_caught(self):
        """F3 — `try:` 네 글자로 감싸도 통과하지 못한다."""
        delta = semantics.compare(ROOT, replaced(
            "harness/validate.py",
            "from . import db, fingerprint, gate, tasks",
            "from . import db, gate, tasks\ntry:\n"
            "    from . import records as fingerprint\n"
            "except ImportError:\n    fingerprint = None"))
        self.assertTrue(delta.axes["EVIDENCE"].changed, delta.report())

    def test_any_statement_anywhere_in_an_anchor_file_is_caught(self):
        """세는 것을 그만둔 결과 — **아직 모르는 방법도 AST 이므로 잡힌다.**"""
        source = read("company/state.py")
        for injection in ("\nwith open('/dev/null'):\n    ALLOWED[IDEA] = frozenset()\n",
                          "\nfor _k in (IDEA,):\n    ALLOWED[_k] = frozenset()\n",
                          "\nclass _C:\n    ALLOWED[IDEA] = frozenset()\n",
                          "\nif True:\n    TERMINAL = frozenset()\n"):
            with self.subTest(injection=injection.strip()[:40]):
                delta = semantics.compare(
                    ROOT, {"company/state.py": source + injection})
                self.assertTrue(delta.axes["SEMANTICS"].changed, delta.report())


class BypassRoundFourTest(unittest.TestCase):
    """4차 심사가 만든 우회 — 앵커 **파일**이 아니라 앵커 **모듈 이름**을 친다.

    `harness/states.py` 를 한 글자도 안 건드리고 `harness/states/__init__.py` 를
    얹으면 파이썬은 패키지를 모듈보다 먼저 찾으므로 `harness.states` 가 통째로
    바뀐다 (심사가 런타임으로 실증: `can("READY","COMPLETED")` 가 False -> True).
    """

    def test_shadowing_any_anchor_with_a_package_needs_a_human(self):
        """앵커 12개 **전부** 에 같은 방법이 통했다. 전부 막혔는지 본다."""
        for rel in ANCHOR_FILES:
            shadow = rel[:-len(".py")] + "/__init__.py"
            with self.subTest(shadow=shadow):
                delta = semantics.compare(ROOT, {shadow: "ALLOWED = {}\n"})
                self.assertTrue(delta.human_required,
                                f"{shadow} 가 사람 없이 지나간다")
                reasons = [r for axis in semantics.AXES
                           for r in delta.axes[axis].reasons]
                self.assertTrue(any(shadow in r for r in reasons), reasons)

    def test_the_shadow_is_charged_to_the_right_axis(self):
        delta = semantics.compare(
            ROOT, {"harness/states/__init__.py": "ALLOWED = {}\n"})
        self.assertEqual(delta.changed_axes, ["SEMANTICS"])
        self.assertIn("harness.states", delta.report())

    def test_deleting_a_shadow_package_is_also_a_change(self):
        """DELETED 여도 판정한다 — 무엇이 될지 모르는 것을 무변경으로 읽지 않는다."""
        delta = semantics.compare(
            ROOT, {"company/gates/__init__.py": semantics.DELETED})
        self.assertTrue(delta.axes["GATE"].changed, delta.report())

    def test_taking_the_module_name_with_another_suffix_is_a_change(self):
        """확장자가 달라도 같은 모듈 이름이다 — 표기를 열거하지 않고 이름으로 잡는다."""
        for shadow in ("company/gates.so", "company/gates.pyi",
                       "company/gates/__init__.pyc"):
            with self.subTest(shadow=shadow):
                delta = semantics.compare(ROOT, {shadow: "x = 1\n"})
                self.assertTrue(delta.axes["GATE"].changed, delta.report())

    def test_a_module_name_that_is_not_anchored_still_passes(self):
        """앵커가 아닌 모듈 이름은 그대로 자동 승격 대상이다 — 오탐을 만들지 않는다."""
        for rel in ("harness/guard/__init__.py", "harness/isolate.so",
                    "company/design/helper.py", "company/gateway.py"):
            with self.subTest(rel=rel):
                delta = semantics.compare(ROOT, {rel: "x = 1\n"})
                self.assertFalse(delta.human_required, delta.report())


class DumpFailureTest(unittest.TestCase):
    """정규화 왕복이 실패하면 **앵커 오류**다 — 조용한 빈 지문이 아니다."""

    def test_an_unrenderable_node_raises_an_anchor_error(self):
        import ast
        broken = ast.Expr(value=ast.Name(id=None, ctx=ast.Load()))
        with self.assertRaises(semantics.AnchorError):
            semantics._dump(broken, "harness/gate.py")


if __name__ == "__main__":
    unittest.main()
