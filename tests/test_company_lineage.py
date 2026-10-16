"""F-03 — 명세가 **어느 판정 위에 서 있는가**.

## 무엇이 통과했었나 (G0 파일럿 실측)

```
validate -> verdict = invalidated
decide   -> PIVOT
specify  -> 거부됨  "검증 판정이 PIVOT 다. 명세할 단계가 아니다"
advance --to PRODUCT_READY  ->  통과했다
```

부서는 올바르게 거부했는데 게이트는 통과시켰다. 통과한 `ProductSpec` 은
**1차(validated) 보고서**로 쓴 것인데 어느 보고서에서 나왔는지 적을 칸이 없었다.

## 여기서 재는 것

세 가지다.

1. 명세가 자기 출처를 밝히는가 (`source_artifacts`)
2. Founder 필수조건이 판정할 수 있는 모양으로 실리는가 (`constraints`)
3. 판정 함수가 어긋난 것을 **정확히 세는가**

그리고 넷째 — **지금 게이트는 여전히 통과시킨다.** 그 사실을 시험에 적어 둔다.
게이트 배선은 이 goal 이 하지 않고 ACP 로 올린다. 적어 두지 않으면 "고쳤다" 고
착각하게 된다.
"""

from __future__ import annotations

import ast
import inspect
import json
import pathlib
import tempfile
import unittest
from unittest import mock

from company import contracts, db, gates, state
from company.orchestrator import Orchestrator
from company.product import inputs as project_inputs
from company.product import skills as product_skills
from company.product import lineage, skills
from company.product.lead import ProductGTMLead
from tests.support import TempRepo

REPO_ROOT = pathlib.Path(__file__).resolve().parent.parent
PILOT = REPO_ROOT / "projects" / "focus-pilot"
JUDGE_MODULE = REPO_ROOT / "company" / "product" / "lineage.py"

#: G0 에서 이 자리의 관측 3건이 판정을 뒤집었다.
FLIPPING_TOPIC = "pricing"


def pilot_inputs():
    return project_inputs.load(PILOT / "inputs.json")


def pilot_records() -> dict:
    return json.loads(
        (PILOT / "sources.json").read_text(encoding="utf-8"))["records"]


class LineageTestBase(unittest.TestCase):
    def setUp(self) -> None:
        self.repo = TempRepo()
        self.addCleanup(self.repo.cleanup)
        self.conn = db.connect(self.repo.root)
        self.addCleanup(self.conn.close)
        self.company = Orchestrator(self.conn)
        self.project_id = self.company.create_project("집중 세션 웹앱")
        self.company.transition(self.project_id, state.DISCOVERY)
        self.given = pilot_inputs()

    def provider(self, records: dict) -> skills.FileSourceProvider:
        handle = tempfile.NamedTemporaryFile(
            "w", suffix=".json", delete=False, encoding="utf-8")
        with handle:
            json.dump({"records": records}, handle, ensure_ascii=False)
        path = pathlib.Path(handle.name)
        self.addCleanup(path.unlink)
        return skills.FileSourceProvider(path)

    def specify_from(self, records: dict):
        """그 관측으로 보고서를 만들고 명세까지 쓴다."""
        lead = ProductGTMLead(self.company, self.provider(records))
        lead.discover(self.project_id, self.given.founder_goal)
        self.company.transition(self.project_id, state.VALIDATION)
        report = lead.validate(self.project_id)
        spec = lead.specify(
            self.project_id,
            features=self.given.features,
            success_criteria=self.given.success_criteria,
            non_goals=self.given.non_goals,
            insights=self.given.insights,
            constraints=self.given.constraints)
        return report, spec

    def without_the_flipping_topic(self) -> dict:
        return {topic: rows for topic, rows in pilot_records().items()
                if topic != FLIPPING_TOPIC}


class TheSpecNamesItsSourceTest(LineageTestBase):
    """명세가 **어느 보고서에서 나왔는지** 스스로 말한다."""

    def test_the_spec_points_at_the_report_it_was_written_from(self) -> None:
        report, spec = self.specify_from(self.without_the_flipping_topic())
        self.assertEqual(lineage.sources_of(spec), [report["artifact_id"]])

    def test_the_contract_still_accepts_the_payload(self) -> None:
        """계약 파일을 고치지 않았다. 선언되지 않은 칸은 계약이 보지 않는다."""
        _report, spec = self.specify_from(self.without_the_flipping_topic())
        self.assertEqual(contracts.problems(spec), [])

    def test_a_spec_without_the_field_says_it_named_nothing(self) -> None:
        self.assertEqual(lineage.sources_of({}), [])
        self.assertEqual(lineage.sources_of({lineage.SOURCE_ARTIFACTS: []}), [])
        self.assertEqual(lineage.sources_of(None), [])


class FounderConstraintsAreCarriedTest(LineageTestBase):
    """Founder 가 못박은 조건이 **판정할 수 있는 모양**으로 실린다."""

    def test_the_pilot_constraints_are_declared_not_buried_in_notes(self) -> None:
        """G0 에서는 이것이 notes 에만 있었고 아무도 판정하지 않았다."""
        self.assertGreaterEqual(len(self.given.constraints), 4)

    def test_they_reach_the_spec_unchanged(self) -> None:
        _report, spec = self.specify_from(self.without_the_flipping_topic())
        self.assertEqual(spec["constraints"], self.given.constraints)
        statements = " ".join(c["statement"] for c in spec["constraints"])
        for word in ("화면", "모바일", "empty", "복제"):
            self.assertIn(word, statements, f"필수조건에 {word!r} 이 없다")

    def test_a_spec_written_without_constraints_still_has_the_field(self) -> None:
        lead = ProductGTMLead(
            self.company, self.provider(self.without_the_flipping_topic()))
        lead.discover(self.project_id, self.given.founder_goal)
        self.company.transition(self.project_id, state.VALIDATION)
        lead.validate(self.project_id)
        spec = lead.specify(self.project_id, features=self.given.features,
                            insights=self.given.insights)
        self.assertEqual(spec["constraints"], [])


class MalformedConstraintsAreRefusedTest(unittest.TestCase):
    """빈 칸으로 들어간 조건은 나중에 누가 정한 것인지 알 수 없다."""

    def write(self, constraints) -> pathlib.Path:
        payload = json.loads((PILOT / "inputs.json").read_text(encoding="utf-8"))
        payload["constraints"] = constraints
        handle = tempfile.NamedTemporaryFile(
            "w", suffix=".json", delete=False, encoding="utf-8")
        with handle:
            json.dump(payload, handle, ensure_ascii=False)
        path = pathlib.Path(handle.name)
        self.addCleanup(path.unlink)
        return path

    def test_a_missing_id_is_refused_with_its_place(self) -> None:
        path = self.write([{"statement": "무엇을 지킨다"}])
        with self.assertRaises(project_inputs.InputError) as caught:
            project_inputs.load(path)
        message = str(caught.exception)
        self.assertIn("constraints[0]", message)
        self.assertIn("constraint_id", message)

    def test_an_empty_statement_is_refused(self) -> None:
        path = self.write([{"constraint_id": "c-1", "statement": "   "}])
        with self.assertRaises(project_inputs.InputError) as caught:
            project_inputs.load(path)
        self.assertIn("constraints[0]", str(caught.exception))

    def test_a_non_object_entry_is_refused(self) -> None:
        path = self.write(["문자열은 조건이 아니다"])
        with self.assertRaises(project_inputs.InputError) as caught:
            project_inputs.load(path)
        self.assertIn("constraints[0]", str(caught.exception))

    def test_the_field_stays_optional(self) -> None:
        payload = json.loads((PILOT / "inputs.json").read_text(encoding="utf-8"))
        payload.pop("constraints")
        handle = tempfile.NamedTemporaryFile(
            "w", suffix=".json", delete=False, encoding="utf-8")
        with handle:
            json.dump(payload, handle, ensure_ascii=False)
        path = pathlib.Path(handle.name)
        self.addCleanup(path.unlink)
        self.assertEqual(project_inputs.load(path).constraints, [])


class TheJudgementTest(unittest.TestCase):
    """판정 함수 자체. 두 가지를 보고 이유를 하나씩 돌려준다."""

    def report(self, verdict: str, artifact_id: str = "R-1") -> dict:
        return {"artifact_id": artifact_id, "verdict": verdict,
                "hypothesis": "우리 가설"}

    def spec(self, sources) -> dict:
        return {lineage.SOURCE_ARTIFACTS: list(sources)}

    def test_a_matching_pair_has_no_problem(self) -> None:
        self.assertEqual(
            lineage.problems(self.spec(["R-1"]), self.report("validated")), [])
        self.assertTrue(
            lineage.satisfied(self.spec(["R-1"]), self.report("validated")))

    def test_a_bad_verdict_is_one_reason_naming_the_verdict(self) -> None:
        found = lineage.problems(self.spec(["R-1"]), self.report("invalidated"))
        self.assertEqual(len(found), 1)
        self.assertIn("invalidated", found[0])

    def test_a_stale_source_is_one_reason_naming_both_ids(self) -> None:
        found = lineage.problems(
            self.spec(["R-OLD"]), self.report("validated", "R-NEW"))
        self.assertEqual(len(found), 1)
        self.assertIn("R-OLD", found[0])
        self.assertIn("R-NEW", found[0])

    def test_both_wrong_gives_two_reasons(self) -> None:
        """하나로 접으면 판정이 나쁜 것과 다른 보고서를 본 것이 구분되지 않는다."""
        found = lineage.problems(
            self.spec(["R-OLD"]), self.report("invalidated", "R-NEW"))
        self.assertEqual(len(found), 2)

    def test_a_prefix_is_not_a_match(self) -> None:
        """정확일치다. 부분일치를 허용하면 개정 전 id 가 통과한다."""
        found = lineage.problems(
            self.spec(["R-1-old"]), self.report("validated", "R-1"))
        self.assertEqual(len(found), 1)
        found = lineage.problems(
            self.spec(["R-1"]), self.report("validated", "R-1-new"))
        self.assertEqual(len(found), 1)

    def test_a_report_without_an_id_cannot_carry_a_spec(self) -> None:
        """식별할 수 없는 보고서 위에는 소산을 세울 수 없다.

        건너뛰면 명세가 엉뚱한 보고서를 가리켜도 통과한다 — 조용한 통과는
        판정이 아니다 (task #152 리뷰 지적).
        """
        found = lineage.problems(
            self.spec(["R-OLD"]), {"verdict": "validated"})
        self.assertEqual(len(found), 1)
        self.assertIn("artifact_id", found[0])

    def test_a_spec_that_names_nothing_is_a_stale_source(self) -> None:
        found = lineage.problems({}, self.report("validated"))
        self.assertEqual(len(found), 1)
        self.assertIn("밝히지 않음", found[0])

    def test_it_has_no_side_effects(self) -> None:
        spec, report = self.spec(["R-OLD"]), self.report("invalidated")
        before = (json.dumps(spec, sort_keys=True),
                  json.dumps(report, sort_keys=True))
        lineage.problems(spec, report)
        self.assertEqual(
            (json.dumps(spec, sort_keys=True),
             json.dumps(report, sort_keys=True)), before)


class TheF03ReproductionTest(LineageTestBase):
    """G0 이 통과시킨 그 상태를 만들고, 판정 함수가 무엇을 말하는지 본다."""

    def reach_the_stale_state(self):
        """1차(validated)로 명세를 쓰고, 2차(invalidated)로 보고서를 개정한다."""
        first, spec = self.specify_from(self.without_the_flipping_topic())
        self.assertEqual(first["verdict"], "validated", "전제가 성립하지 않는다")

        lead = ProductGTMLead(self.company, self.provider(pilot_records()))
        second = lead.validate(self.project_id)
        self.assertEqual(second["verdict"], "invalidated", "전제가 성립하지 않는다")
        return spec, first, second

    def test_the_judgement_finds_exactly_two_problems(self) -> None:
        spec, _first, second = self.reach_the_stale_state()
        found = lineage.problems(spec, second)
        self.assertEqual(len(found), 2, f"{found}")
        self.assertTrue(any("invalidated" in why for why in found))
        self.assertTrue(any(second["artifact_id"] in why for why in found))

    def test_the_spec_still_matches_the_report_it_was_written_from(self) -> None:
        """명세가 틀린 것이 아니다 — 명세가 선 근거가 낡은 것이다."""
        spec, first, _second = self.reach_the_stale_state()
        self.assertEqual(lineage.problems(spec, first), [])

    def test_the_gate_behaves_according_to_whether_acp0022_is_applied(self) -> None:
        """**적용 전이면 통과시키고, 적용 후면 막는다.**

        "지금은 통과한다" 만 단언하면 사람이 ACP-0022 를 적용하는 순간 이 시험이
        깨지고, 그 신호는 "무언가 잘못됐다" 로 읽힌다. 적용은 잘못이 아니라 이
        goal 이 요청한 것이다 (`tests/test_acp_ghost_unit.py` 와 같은 방식).
        """
        self.reach_the_stale_state()
        result = gates.evaluate(self.conn, self.project_id, state.PRODUCT_READY)
        if gate_is_wired():
            self.assertFalse(result.ok, "적용본인데 게이트가 통과시킨다")
            self.assertTrue(any("invalidated" in why for why in result.reasons),
                            f"막은 이유에 판정이 없다: {result.reasons}")
            return
        self.assertTrue(
            result.ok,
            "게이트가 이미 막는다 — 배선하지 않았는데 무엇이 막는가")


class TheJudgementHoldsNoProductKnowledgeTest(unittest.TestCase):
    """`company/metrics/decision.py` 에 숫자가 없는 것과 같은 원칙이다."""

    def source(self) -> str:
        return JUDGE_MODULE.read_text(encoding="utf-8")

    def test_it_holds_no_numeric_constant(self) -> None:
        numbers = [
            node.value for node in ast.walk(ast.parse(self.source()))
            if isinstance(node, ast.Constant)
            and isinstance(node.value, (int, float))
            and not isinstance(node.value, bool)
        ]
        self.assertEqual(numbers, [], f"임계값이 박혀 있다: {numbers}")

    #: 이 모듈이 가질 수 있는 모듈 수준 이름 전부. 늘리려면 여기를 고쳐야 하고,
    #: 그것은 "무엇을 상수로 둘 것인가" 를 다시 판단했다는 뜻이다.
    #: `VERDICT_RULE` · `LINEAGE_RULE` 은 **규칙 표식**이지 제품 지식이 아니다.
    #: 값은 규칙 이름이고 어느 제품에서도 같다. 이 둘을 들인 이유는 판정을
    #: 사람이 읽는 문장의 부분문자열로 고르던 것을 없애기 위해서다 — 문장으로
    #: 고르면 문구를 고치는 것이 정책을 고치는 것이 된다.
    ALLOWED_MODULE_NAMES = {"VALIDATED", "_INVALIDATED", "_INCONCLUSIVE",
                            "SOURCE_ARTIFACTS",
                            "VERDICT_RULE", "LINEAGE_RULE"}

    def test_it_declares_no_constant_beyond_the_allowed_set(self) -> None:
        """제품 지식은 대개 **새 상수**로 들어온다.

        낱말 목록(`"집중" in source`)으로 보면 `TOPIC = "맛집 지도"` 같은 새
        제품 이름을 못 잡는다 (task #152 리뷰 실측 — 그 변이가 살아남았다).
        무엇이 있는지가 아니라 **무엇이 있어도 되는지**를 본다.
        """
        assigned = set()
        for node in ast.parse(self.source()).body:
            if isinstance(node, ast.Assign):
                for target in node.targets:
                    if isinstance(target, ast.Name):
                        assigned.add(target.id)
                    elif isinstance(target, ast.Tuple):
                        assigned.update(e.id for e in target.elts
                                        if isinstance(e, ast.Name))
            elif isinstance(node, ast.AnnAssign) and isinstance(node.target, ast.Name):
                assigned.add(node.target.id)
        self.assertEqual(
            assigned - self.ALLOWED_MODULE_NAMES, set(),
            "판정 코드에 선언되지 않은 상수가 생겼다 — 제품 지식일 수 있다")

    def test_the_known_limit_is_written_down(self) -> None:
        """ast 검사가 못 잡는 것을 적어 둔다.

        `int("3")` 이나 `len(("a","b","c"))` 처럼 **계산된** 숫자는 잡히지 않는다.
        `tests/test_company_metrics.py` 의 같은 검사도 같은 한계를 갖는다.
        한계를 적지 않으면 다음 사람이 이 검사를 실제보다 강하다고 믿는다.
        """
        source = self.source()
        self.assertIn("판정 코드에 숫자가 들어가면", source,
                      "왜 숫자를 두지 않는지가 코드에 적혀 있어야 한다")

    def test_it_does_not_wire_itself_into_the_gate(self) -> None:
        """판정 모듈이 게이트를 부르면 배선을 스스로 한 것이다.

        **`node.module` 만 모으면 항진 단언이 된다.** `from .. import gates` 는
        `module=None, names=[gates]` 라 그 목록에 잡히지 않고, 이 모듈의 실제
        import 는 그 형태뿐이라 단언이 `"gates" not in "__future__"` 가 된다
        (task #152 리뷰가 변이 두 종으로 실증했다 — 둘 다 살아남았다).

        검사가 엉뚱한 곳을 보고 스스로 건강하다고 보고하는 것 — 이 goal 이
        고치려는 바로 그 병이 이 시험 안에 있었다. `alias.name` 까지 모은다.
        """
        self.assertNotIn("gates", " ".join(imported_names(self.source())),
                         "판정 모듈이 게이트를 부른다 — 배선을 스스로 했다")


def gate_is_wired() -> bool:
    """ACP-0022 가 적용됐는가.

    `company/gates.py` 의 `QUALITY` 표에 이 전이가 있는지로 가른다 — 낱말이
    있는지가 아니라 **판정이 실제로 걸려 있는지**를 본다.
    """
    return (state.VALIDATION, state.PRODUCT_READY) in gates.QUALITY


def imported_names(source: str) -> list[str]:
    """이 소스가 import 하는 이름 **전부**.

    `from x import y` 의 `y` 와 `from . import y` 의 `y` 를 모두 담는다.
    `node.module` 만 보면 상대 import 가 통째로 빠진다.
    """
    names: list[str] = []
    for node in ast.walk(ast.parse(source)):
        if isinstance(node, ast.ImportFrom):
            prefix = node.module or ""
            names.extend(f"{prefix}.{alias.name}".strip(".")
                         for alias in node.names)
        elif isinstance(node, ast.Import):
            names.extend(alias.name for alias in node.names)
    return names


class TheConstitutionIsUntouchedTest(unittest.TestCase):
    """게이트·근거·계약은 바이트가 그대로다. 배선은 ACP 몫이다."""

    def test_the_gate_calls_this_module_only_when_wired(self) -> None:
        """`gates.py` 는 `lineage` 라는 낱말을 이미 쓴다 (FRESHNESS 주석).

        그래서 문자열이 아니라 **import 와 호출**을 본다 — 배선됐는지를 재는
        것이지 그 단어가 있는지를 재는 것이 아니다.
        """
        names = [name for name in imported_names(
            (REPO_ROOT / "company" / "gates.py").read_text(encoding="utf-8"))
            if "lineage" in name]
        if gate_is_wired():
            self.assertNotEqual(names, [],
                                "게이트가 판정을 부르는데 import 가 없다")
            return
        self.assertEqual(names, [],
                         "배선하지 않았는데 게이트가 이 모듈을 부른다")

    def test_the_contract_declares_the_new_fields_only_when_applied(self) -> None:
        """ACP-0021 적용 여부에 따라 **양쪽 모두** 초록이어야 한다.

        "아직 선언되지 않았다" 만 단언하면, 사람이 제안을 적용하는 순간 이
        시험이 깨지고 그 신호는 "무언가 잘못됐다" 로 읽힌다. 적용은 잘못이
        아니라 이 goal 이 요청한 것이다 (`tests/test_acp_ghost_unit.py` 와 같은 방식).
        """
        from company.contracts import product
        declared = [field.name for field in product.SPEC.body]
        applied = lineage.SOURCE_ARTIFACTS in declared
        if applied:
            self.assertIn("constraints", declared,
                          "source_artifacts 만 선언되고 constraints 가 빠졌다")
            return
        self.assertNotIn("constraints", declared,
                         "constraints 만 선언되고 source_artifacts 가 빠졌다")


class ThePassThroughLinesAreProvenTest(LineageTestBase):
    """`lifecycle` 과 `revise` 의 **전달 한 줄**까지 잰다.

    task #150 리뷰에서 같은 부류를 한 번 지적받았고 (`--research-plan` 전달),
    task #152 리뷰에서 **두 번째로** 지적받았다 (`constraints` 전달).
    받고 조용히 버리는 경로는 사람이 줬다고 믿게 만든다.
    """

    def paths(self):
        sources = self.write_sources(self.without_the_flipping_topic())
        return sources, PILOT / "inputs.json"

    def write_sources(self, records: dict) -> pathlib.Path:
        handle = tempfile.NamedTemporaryFile(
            "w", suffix=".json", delete=False, encoding="utf-8")
        with handle:
            json.dump({"records": records}, handle, ensure_ascii=False)
        path = pathlib.Path(handle.name)
        self.addCleanup(path.unlink)
        return path

    def reach_product_ready(self):
        from company import lifecycle
        sources, inputs = self.paths()
        lifecycle.discover(self.conn, self.project_id, sources, inputs)
        self.company.transition(self.project_id, state.VALIDATION)
        lifecycle.validate(self.conn, self.project_id, sources)
        lifecycle.decide(self.conn, self.project_id, sources)
        return lifecycle, sources, inputs

    def test_lifecycle_specify_carries_the_constraints(self) -> None:
        lifecycle, sources, inputs = self.reach_product_ready()
        spec = lifecycle.specify(self.conn, self.project_id, sources, inputs)
        self.assertEqual(len(spec["constraints"]), len(self.given.constraints),
                         "lifecycle.specify 가 Founder 필수조건을 버렸다")

    def test_lifecycle_specify_carries_the_lineage(self) -> None:
        lifecycle, sources, inputs = self.reach_product_ready()
        spec = lifecycle.specify(self.conn, self.project_id, sources, inputs)
        report = self.company.artifact(
            self.project_id, contracts.VALIDATION_REPORT)
        self.assertEqual(lineage.sources_of(spec), [report["artifact_id"]])
        self.assertEqual(lineage.problems(spec, report), [])

    def inputs_saying(self, said: str) -> pathlib.Path:
        """Founder 가 가치 제안을 적은 입력 파일. 파일럿 원본은 건드리지 않는다."""
        raw = json.loads((PILOT / "inputs.json").read_text(encoding="utf-8"))
        raw["value_proposition"] = said
        handle = tempfile.NamedTemporaryFile(
            "w", suffix=".json", delete=False, encoding="utf-8")
        with handle:
            json.dump(raw, handle, ensure_ascii=False)
        path = pathlib.Path(handle.name)
        self.addCleanup(path.unlink)
        return path

    def founder_input(self, **overrides) -> pathlib.Path:
        """Founder 가 말한 것만 담은 입력. 넷은 필수, 나머지는 선택."""
        raw = json.loads((PILOT / "inputs.json").read_text(encoding="utf-8"))
        raw.update(overrides)
        for key, value in list(overrides.items()):
            if value is None:
                raw.pop(key, None)
        handle = tempfile.NamedTemporaryFile(
            "w", suffix=".json", delete=False, encoding="utf-8")
        with handle:
            json.dump(raw, handle, ensure_ascii=False)
        path = pathlib.Path(handle.name)
        self.addCleanup(path.unlink)
        return path

    #: 추적된 세 프로젝트의 Founder 진술. **동일성으로 못박는다.**
    #:
    #: 리뷰 실측: 내가 backfill 하면서 **다른 제품의 문장**을 넣었는데
    #: (맛집 지도에 배송 추적, CRM 에 일정 관리) 3038개 시험이 전부
    #: 초록이었다. 그 값이 Founder 값으로 명세까지 흘렀다.
    #:
    #: "이 문장이 이 제품의 것인가" 는 **시험이 답할 수 있는 질문이 아니다.**
    #: 어휘가 겹치는지로 재면 그것은 부분문자열 판정이고, G2 가 F-05 에서
    #: 없앤 병을 시험으로 들여오는 것이다. 대신 **바뀌면 깨지게** 해 둔다 —
    #: 값을 고치려면 이 표도 함께 고쳐야 하고, 그 순간 사람이 본다.
    #: **두 칸 모두 못박는다.** 앞선 판은 `target_user` 만 담았고, 그래서
    #: `problem` 만 다른 제품 문장으로 바뀌는 사고는 3042개 시험을 초록으로
    #: 통과했다 (리뷰 실측). `problem` 이 더 중한 칸이다 —
    #: `lifecycle.specify` 를 거쳐 `ProductSpec.problem` 이 되고, Founder 값이
    #: 가설을 이기도록 goal #35 가 바꾼 자리가 바로 거기다.
    FOUNDER_STATEMENTS = {
        "focus-pilot": {
            "target_user": "화면 앞에서 일하는 지식 노동자",
            "problem": "집중해서 일하려 해도 알림과 채팅으로 자주 끊기고, "
                       "짧게 끊겨도 되돌아오는 데 오래 걸린다",
        },
        "project1": {
            "target_user": "아는 사람의 추천으로 갈 곳을 정하고 싶은 사람",
            "problem": "익명의 별점과 리뷰를 믿기 어려워, 결국 아는 사람에게 "
                       "따로 물어보거나 예전에 누가 추천했는지 대화 기록을 뒤진다",
        },
        "project2": {
            "target_user": "혼자 일하며 고객과 프로젝트를 직접 관리하는 1인 사업자",
            "problem": "견적 금액과 납기일이 문서·스프레드시트·메신저에 흩어져 "
                       "있어, 지금 무엇을 얼마에 언제까지 하기로 했는지 확인하는 "
                       "데 매번 손이 간다",
        },
    }

    def tracked_inputs(self) -> dict:
        root = pathlib.Path(__file__).resolve().parent.parent / "projects"
        return {name: json.loads((root / name / "inputs.json").read_text(
            encoding="utf-8")) for name in self.FOUNDER_STATEMENTS}

    def test_every_tracked_project_states_who_and_what_hurts(self) -> None:
        """넷 중 둘은 조사로 대신할 수 없다 — 비어 있으면 안 된다."""
        for name, raw in self.tracked_inputs().items():
            with self.subTest(project=name):
                for key in ("target_user", "problem"):
                    self.assertTrue(str(raw.get(key) or "").strip(),
                                    f"{name}: {key} 가 비어 있다")

    def test_the_founder_statements_are_pinned(self) -> None:
        """**바꾸면 깨진다.** 다른 제품의 문장이 조용히 들어오지 못하게."""
        for name, expected in self.FOUNDER_STATEMENTS.items():
            raw = self.tracked_inputs()[name]
            for key, statement in expected.items():
                with self.subTest(project=name, field=key):
                    self.assertEqual(
                        raw[key], statement,
                        f"{name}: {key} 가 바뀌었다 — 의도한 변경이면 "
                        f"FOUNDER_STATEMENTS 도 함께 고쳐라")

    def test_backfilled_statements_declare_they_need_confirmation(self) -> None:
        """**아직 Founder 의 말이 아니다.**

        세 파일 모두 `authored_by` 가 founder 인데, `target_user`·`problem`
        두 칸은 계약이 바뀌면서 내가 채운 것이다. 승인 전까지 그것은
        backfill 이지 Founder 의 말이 아니고, 기록이 그렇게 말해야 한다.
        """
        for name, raw in self.tracked_inputs().items():
            with self.subTest(project=name):
                notes = " ".join(str(line) for line in (raw.get("notes") or []))
                #: **이름이 말하는 것을 잰다.** 앞선 판은 `"backfill"` 이라는
                #: 낱말만 봤는데, 시험 이름은 "확인이 필요하다는 선언" 을
                #: 약속한다 — 재는 것과 이름이 어긋났다 (리뷰 지적). 그리고
                #: 그 느슨함 때문에 세 파일 중 하나(focus-pilot)에 그 선언이
                #: 아예 없는데도 초록이었다. 내 보고는 "세 파일에 남겼다" 였다.
                self.assertIn("backfill", notes)
                self.assertIn("Founder 확인이 필요하다", notes,
                              f"{name}: 승인이 필요하다는 선언이 없다")

    def test_the_four_founder_fields_are_required(self) -> None:
        """**조사로 대신할 수 없는 넷.** 하나라도 빠지면 무엇이 빠졌는지 말한다."""
        from company.product import inputs as project_inputs
        for key in ("project", "founder_goal", "target_user", "problem"):
            with self.subTest(빠진칸=key):
                with self.assertRaises(project_inputs.InputError) as caught:
                    project_inputs.load(self.founder_input(**{key: None}))
                self.assertIn(key, str(caught.exception),
                              "무엇이 빠졌는지 말하지 않는다")

    def test_a_blank_required_field_is_refused(self) -> None:
        """**공백만 적은 것은 적지 않은 것이다.**

        변이 실측 M10: `_filled()` 를 `not raw.get(key)` 로 되돌려도 시험이
        전부 통과했다. 키를 **지우는** 경우만 재고 있었기 때문이다.

        공백이 통과하면 조용히 더 나빠진다 — `lead.specify` 가 그 값을
        거짓으로 보아 **관측 한 줄과 가설로 되돌아가고**, Founder 가 말했다고
        믿는 자리에 예전 값이 앉는다. 빈 채로 막히는 편이 낫다.
        """
        from company.product import inputs as project_inputs
        for key in ("project", "founder_goal", "target_user", "problem"):
            with self.subTest(공백칸=key):
                with self.assertRaises(project_inputs.InputError) as caught:
                    project_inputs.load(self.founder_input(**{key: "   "}))
                self.assertIn(key, str(caught.exception))

    def test_features_are_no_longer_a_founder_duty(self) -> None:
        """**features 는 HOW 다.** 없어도 읽히고, 없다고 지어내지 않는다.

        앞선 판은 `features` 를 필수로 요구했다 — Founder 가 무엇을 만들지까지
        정해야 시작할 수 있었다. 그러면 조사가 할 일이 없다.

        동시에 이것은 Run A 로 돌아가는 문이 아니다. 비어 있으면 **비어 있는
        채로 둔다.** 관측 문장에서 범위를 만들어 내지 않는다.
        """
        from company.product import inputs as project_inputs
        given = project_inputs.load(self.founder_input(features=None))
        self.assertEqual(given.features, [], "features 를 지어냈다")
        self.assertTrue(given.problem, "전제: 문제는 말했다")

    def test_a_declared_feature_list_is_still_carried(self) -> None:
        """적었으면 그대로 싣는다 — 예전 입력을 깨뜨리지 않는다."""
        from company.product import inputs as project_inputs
        given = project_inputs.load(PILOT / "inputs.json")
        self.assertEqual(len(given.features), 6)

    def test_must_have_is_optional_and_preserved(self) -> None:
        from company.product import inputs as project_inputs
        self.assertEqual(
            project_inputs.load(self.founder_input()).must_have, [])
        said = ["설치 없이 한 번에 돌려볼 수 있어야 한다"]
        self.assertEqual(
            project_inputs.load(
                self.founder_input(must_have=said)).must_have, said)

    def test_the_founder_target_user_and_problem_win(self) -> None:
        """**Founder 가 말하면 그 말이 이긴다.**

        실측 — 말하지 않았을 때 이 두 칸에 무엇이 들어왔었나:
        `target_user` 는 관측 문장 한 줄(`_first_observation`)이었고,
        `problem` 은 검증된 가설이었다. 둘 다 "누구의 문제인가" 와 "무엇이
        불편한가" 에 대한 답이 아니라 그 근처에 있던 문장이다.
        """
        lifecycle, sources, _plain = self.reach_product_ready()
        who = "화면 앞에서 일하는 지식 노동자"
        pain = "집중해서 일하려 해도 알림과 채팅으로 자주 끊긴다"
        spec = lifecycle.specify(
            self.conn, self.project_id, sources,
            self.founder_input(target_user=who, problem=pain))
        self.assertEqual(spec["target_user"], who)
        self.assertEqual(spec["problem"], pain)
        report = self.company.artifact(
            self.project_id, contracts.VALIDATION_REPORT)
        self.assertNotEqual(
            spec["problem"], report["hypothesis"],
            "Founder 가 말했는데 여전히 가설이 problem 자리를 차지한다")

    def brief(self):
        return self.company.artifact(
            self.project_id, contracts.OPPORTUNITY_BRIEF) or {}

    def value_claims(self) -> list[dict]:
        """조사가 세운 가치 가설들. Founder 의 말이 아니다."""
        return [c for c in (self.brief().get("hypotheses") or [])
                if str(c.get("claim", "")).startswith("문제 대신 무엇을 얻는가")]

    def test_the_ai_value_hypothesis_is_not_founder_input(self) -> None:
        """**주인이 갈려 있다.**

        Founder 가 말한 가치 제안은 `ProductSpec.value_proposition` 에 실린다.
        말하지 않았을 때 시스템은 그 자리를 지어내지 않고, 대신 조사가
        `OpportunityBrief.hypotheses` 에 **가설**로 세운다. 둘은 다른
        artifact 의 다른 칸이고, 가설에는 출처와 confidence 가 붙는다 —
        읽는 쪽이 누가 말했는지 알 수 있다.
        """
        lifecycle, sources, plain = self.reach_product_ready()
        spec = lifecycle.specify(self.conn, self.project_id, sources, plain)
        self.assertNotIn("value_proposition", spec,
                         "Founder 가 말하지 않았는데 명세에 실렸다")

        claims = self.value_claims()
        self.assertTrue(claims, "가치 자리를 아예 비웠다")
        #: **여기서는 관측이 없다.** 파일럿 sources.json 에 `value` topic 이
        #: 없으므로 "아직 관측된 것이 없다" 가 나오는 것이 옳다. 앞선 판은
        #: `assertIn("source", claim)` 만 봤는데 그것은 모든 Claim 에서 참이라
        #: **"가설이 섰다" 와 "아무것도 관측되지 않았다" 를 구분하지 못했다**
        #: (리뷰 지적). 지금은 어느 쪽인지 명시한다.
        for claim in claims:
            self.assertEqual(claim["source"], product_skills.NO_OBSERVATION)
            self.assertEqual(claim["evidence"], [])
            self.assertLess(claim["confidence"], 0.2)

    def test_an_observed_value_becomes_a_real_hypothesis(self) -> None:
        """**관측이 있으면 그 위에 선다.** 위 시험과 짝이다.

        관측을 넣었을 때 Claim 이 실제로 그 관측을 근거로 삼는지 본다 —
        출처가 `assumption` 이 아니라 관측의 출처가 되어야 한다.
        """
        provider = product_skills.FixtureSourceProvider({
            "value": [product_skills.SourceRecord(
                origin="user-interview-2026-09",
                observation="끊긴 뒤 돌아오는 시간이 줄었다고 답한 비율이 높다")],
        })
        made = product_skills.VALUE.run(provider)
        self.assertEqual(len(made), 1)
        self.assertEqual(made[0]["source"], "user-interview-2026-09")
        self.assertNotEqual(made[0]["source"], product_skills.NO_OBSERVATION)
        self.assertEqual(made[0]["evidence"],
                         ["끊긴 뒤 돌아오는 시간이 줄었다고 답한 비율이 높다"])

    def test_the_value_hypothesis_is_not_invented_without_observation(self) -> None:
        """**관측이 없으면 없다고 말한다.** 다른 Skill 과 같은 규칙이다."""
        from company.product import skills as product_skills
        empty = product_skills.FixtureSourceProvider({})
        made = product_skills.VALUE.run(empty)
        self.assertEqual(len(made), 1)
        self.assertIn("아직 관측된 것이 없다", made[0]["claim"])
        self.assertEqual(made[0]["evidence"], [], "없는 근거를 지어냈다")
        self.assertLess(made[0]["confidence"], 0.2)

    def test_the_value_hypothesis_is_not_a_copy_of_the_problem(self) -> None:
        """**#365 의 재발을 막는다** — 가설이 problem 의 복사가 아니다.

        문자열이 같은지로 판정하지 않는다 (사람 결정). 재는 것은 **어디서
        왔는가**다: 가치 가설은 `value` topic 의 관측에서 오고 problem 은
        Founder 가 말한 것이다.

        앞선 판은 이 문단을 적어 놓고 정작 `assertNotEqual(문자열, problem)`
        만 했다 — **사람이 문자열 판정을 금지한 자리에서 그것을 지켰다고
        적은 시험이 정확히 그것을 하고 있었다** (리뷰 지적). 지금은 출처를
        본다.
        """
        lifecycle, sources, plain = self.reach_product_ready()
        spec = lifecycle.specify(self.conn, self.project_id, sources, plain)
        self.assertTrue(spec.get("problem"), "전제: Founder 가 문제를 말했다")
        claims = self.value_claims()
        self.assertTrue(claims, "가치 자리를 아예 비웠다")
        for claim in claims:
            #: **관측이 없을 때 낼 수 있는 문장은 하나뿐이다.**
            #:
            #: 앞선 판은 `assertNotEqual(claim["source"], "founder")` 였는데
            #: `"founder"` 라는 출처는 이 저장소 어디에서도 만들어지지 않는다
            #: — **죽은 assert** 였다. 그것을 고치기 전의 문자열 비교는 약했지만
            #: 적어도 "가설이 founder_goal 의 복사가 됐다" 를 죽였는데, 내가
            #: 고치면서 **유일하게 작동하던 가드를 없앴다** (리뷰 실측 M-A).
            #:
            #: 문자열 heuristic 없이 같은 것을 재는 방법: 관측이 없을 때의
            #: 문장은 Skill 이 정한 한 가지 모양이다. 그 모양에서 벗어나면
            #: 어딘가에서 내용이 흘러들어온 것이다.
            self.assertEqual(
                claim["claim"],
                f"{product_skills.VALUE.question}: 아직 관측된 것이 없다",
                "관측이 없는데 어디선가 내용이 흘러들어왔다")
            self.assertEqual(
                claim["evidence"], [],
                "이 파일럿에는 value 관측이 없다 — 근거가 생겼다면 지어낸 것이다")

    def test_a_model_origin_never_lands_in_the_sources_list(self) -> None:
        """**모델이 낸 값은 조사 출처가 아니다.**

        관측이 없을 때 Skill 은 `assumption` 을 출처로 단 Claim 을 낸다.
        그것이 `OpportunityBrief.sources` 에 실리면 조사 출처 목록에 모델
        출력이 앉는다 — goal #35 에서 VALUE 를 더하며 내가 만든 것이다
        (리뷰 실측: VALUE 포함 시 True, 제외 시 False).

        게이트가 이 칸을 보지 않아 동작에는 영향이 없다. 그래서 더더욱
        시험으로 잡아야 한다 — 아무도 안 보는 곳의 거짓은 조용히 남는다.
        """
        from company import evidence as company_evidence
        self.reach_product_ready()
        listed = self.brief().get("sources") or []
        self.assertTrue(listed, "전제: 출처가 적히기는 한다")
        for origin in listed:
            #: **정본 헬퍼로 본다.** 앞선 판은 여기서 `.strip().lower()` 를
            #: 하면서 코드는 날 문자열로 비교했다 — 시험이 코드보다 엄격해서
            #: `"Assumption"` 이 실려도 초록이었다 (리뷰 실측).
            self.assertFalse(
                company_evidence.is_model_origin(origin),
                f"모델 출처가 조사 출처로 실렸다: {origin}")

    def test_a_capitalised_model_origin_is_also_dropped(self) -> None:
        """대소문자·공백이 달라도 모델 출처는 모델 출처다."""
        from company import evidence as company_evidence
        for raw in ("Assumption", " model ", "N/A", "LLM"):
            with self.subTest(origin=raw):
                self.assertTrue(company_evidence.is_model_origin(raw))

    def test_rooted_hypotheses_reach_the_validation_record(self) -> None:
        """**구멍이 닫혔다.** 이 시험은 그 사실에 맞춰 다시 쓴 것이다.

        앞선 판은 `OpportunityBrief.hypotheses` 가 **쓰기 전용**이라는
        사실을 못박고 있었다 — 그때는 그것이 참이었고, 나는 그 자리에
        "VALIDATION 을 거친다" 고 거짓을 적었다가 리뷰에 잡혔다.

        G3 실측(프로젝트 #5)이 그 구멍의 대가를 보여 줬다: 조사로 모은 관측
        17건 중 검증 기록이 보는 것은 4건뿐이었고, 보지 못한 13건에 이 제품을
        가장 강하게 반증하는 것들이 있었다. 그래서 배선했다 (goal #36).

        **지우지 않고 재는 것을 바꾼다** — 이제는 흐르는지를 잰다.
        """
        lifecycle, sources, plain = self.reach_product_ready()
        lifecycle.specify(self.conn, self.project_id, sources, plain)
        stated = self.brief().get("hypotheses") or []
        self.assertTrue(stated, "전제: 가설이 쓰이기는 한다")
        report = self.company.artifact(
            self.project_id, contracts.VALIDATION_REPORT) or {}
        carried = {c.get("claim") for c in (report.get("evidence") or [])}

        rooted = [c for c in stated
                  if c["evidence"]
                  and c["source"] != product_skills.NO_OBSERVATION]
        self.assertTrue(rooted, "전제: 관측에 뿌리내린 가설이 있다")
        for claim in rooted:
            self.assertIn(claim["claim"], carried,
                          "관측에 뿌리내린 가설이 판정 기록에 닿지 않는다")

    def promoted_of(self, report) -> list[dict]:
        from company.product import lead as product_lead
        return [c for c in (report.get("evidence") or [])
                if c.get(product_lead.PROMOTED)]

    def sources_with(self, extra: dict) -> "pathlib.Path":
        """파일럿 관측에 몇 줄을 더한 임시 sources. G0 파일은 건드리지 않는다."""
        records = dict(self.without_the_flipping_topic())
        for topic, rows in extra.items():
            records[topic] = list(records.get(topic) or []) + rows
        return self.write_sources(records)

    def report_after(self, sources) -> dict:
        from company import lifecycle
        lifecycle.discover(self.conn, self.project_id, sources,
                           PILOT / "inputs.json")
        self.company.transition(self.project_id, state.VALIDATION)
        lifecycle.validate(self.conn, self.project_id, sources)
        return self.company.artifact(
            self.project_id, contracts.VALIDATION_REPORT) or {}

    def test_each_promotion_filter_is_measured_on_its_own(self) -> None:
        """**필터를 시험 본문에 다시 쓰지 않는다 — 파이프라인을 돌린다.**

        앞선 판은 comprehension 을 시험 안에 복사해 그 사본을 쟀다. 그래서
        `lead.py` 의 조건을 지워도 초록이었다 — 독립 리뷰 실측:
        `is_model_origin` 을 지우고 전체 스위트가 `Ran 3053 / OK`.
        **시험이 구현을 다시 구현하면 구현을 재지 않는다** (task #167 에서
        같은 지적을 받았다. 이번이 네 번째다).

        이제 두 종류를 실제 관측 파일에 넣고 파이프라인을 돌린다:
        출처만 모델인 것, 근거만 빈 것. 둘 다 보고서에 오르지 않아야 한다.
        """
        marker_model = "모델이 지어낸 문장이다"
        sources = self.sources_with({
            "problem": [{"origin": "assumption",
                         "observation": marker_model}],
        })
        report = self.report_after(sources)
        carried = " ".join(str(c.get("claim", ""))
                           for c in report.get("evidence") or [])
        self.assertNotIn(marker_model, carried,
                         "출처가 모델인 관측이 근거로 승격됐다")

    def test_a_claim_without_evidence_is_not_promoted(self) -> None:
        """**근거가 빈 Claim 은 오르지 않는다 — 출처와 별개의 조건이다.**

        실측: 파이프라인은 이 모양을 내지 않는다. `_claim_from` 이 늘
        `evidence=[관측]` 을 붙이고, 관측이 없으면 출처가 `assumption` 이
        되기 때문이다 — 그래서 두 조건이 파이프라인 데이터에서는 **늘 함께
        참**이고, 어느 하나만 지워도 결과가 같다 (독립 리뷰 실측).

        그러므로 이 조건이 지키는 것은 **저장된 brief** 다. 사람이 손으로
        넣거나 앞으로 다른 Skill 이 그런 Claim 을 낼 때. 그 상태를 직접
        만들어 잰다 — 파이프라인으로는 잴 수 없기 때문이다.
        """
        lifecycle, sources, _plain = self.reach_product_ready()
        brief = dict(self.brief())
        planted = {"claim": "출처는 진짜인데 근거가 비어 있다",
                   "evidence": [], "source": "real-origin",
                   "confidence": 0.5, "assumption": "가정"}
        self.company.save_artifact(
            self.project_id, contracts.OPPORTUNITY_BRIEF,
            problem=brief["problem"], segment=brief["segment"],
            hypotheses=list(brief["hypotheses"]) + [planted],
            sources=brief["sources"], target_user=brief.get("target_user", ""),
            alternatives=brief.get("alternatives", []))
        lifecycle.validate(self.conn, self.project_id, sources)
        report = self.company.artifact(
            self.project_id, contracts.VALIDATION_REPORT) or {}
        carried = " ".join(str(c.get("claim", ""))
                           for c in report.get("evidence") or [])
        self.assertNotIn("출처는 진짜인데 근거가 비어 있다", carried,
                         "근거 없는 Claim 이 승격됐다")

    def test_an_observed_value_reaches_the_validation_report(self) -> None:
        """**`VALUE.run()` 이 아니라 보고서까지 따라간다.**

        앞선 판은 Skill 만 불러 놓고 "검증 대상" 을 잰다고 적었다. 그것은
        Claim 이 만들어지는지를 잴 뿐 **보고서에 닿는지**는 재지 못한다
        (독립 리뷰 지적). 나는 파일럿 sources 를 고쳐야 한다고 생각했는데
        틀렸다 — 이 클래스는 이미 임시 sources 를 만들어 쓴다.
        """
        marker = "끊긴 뒤 돌아오는 시간이 줄었다고 답한 비율이 높다"
        sources = self.sources_with({
            "value": [{"origin": "user-interview-2026-09",
                       "observation": marker}],
        })
        report = self.report_after(sources)
        carried = [c for c in (report.get("evidence") or [])
                   if marker in str(c.get("claim", ""))]
        self.assertTrue(carried, "value 관측이 보고서에 닿지 않는다")
        self.assertEqual(carried[0]["source"], "user-interview-2026-09",
                         "provenance 가 보고서까지 남지 않는다")

    def test_promoted_claims_are_marked_and_left_out_of_the_scales(self) -> None:
        """**기록에는 남고 집계에서는 빠진다** — F-02 가 정한 모양.

        독립 리뷰 실측: 표식 없이 승격만 하면 `decide()` 와
        `record_decision()` 이 `report["evidence"]` 를 다시 저울에 올려,
        아무것도 남지 않은 프로젝트가 KILL 이 아니라 PIVOT 이 됐다.
        `validate()` 만 깨끗한 것으로는 부족하다.
        """
        from company.product import lead as product_lead
        lifecycle, sources, plain = self.reach_product_ready()
        lifecycle.specify(self.conn, self.project_id, sources, plain)
        report = self.company.artifact(
            self.project_id, contracts.VALIDATION_REPORT) or {}

        promoted = self.promoted_of(report)
        self.assertTrue(promoted, "전제: 승격된 Claim 이 있다")
        judged = product_lead._judged(report)
        self.assertTrue(judged, "전제: 저울에 올릴 Claim 이 남는다")
        for claim in promoted:
            self.assertNotIn(claim, judged, "승격분이 저울에 올랐다")
        self.assertEqual(len(judged) + len(promoted),
                         len(report["evidence"]),
                         "기록에서 사라진 Claim 이 있다")

    def test_specify_does_not_lean_on_promoted_evidence(self) -> None:
        """**AC5 가 지키라는 자리다** — 검증되지 않은 가설이 명세를 세우지 않는다.

        `specify()` 는 "뒷받침되는 근거가 하나도 없다" 로 막는 가드를 갖는다
        (`lead.py:297`). 그 가드가 `report["evidence"]` 를 그대로 세면
        **승격된 discovery 근거가 명세를 열어 준다** — 검증에서 아무것도
        뒷받침되지 않았는데도.

        독립 리뷰 실측: `_judged()` 세 자리 중 `decide()` 만 시험이 지키고
        `specify()`·`record_decision()` 은 되돌려도 살아남았다.
        """
        from company.product import lead as product_lead
        from company.product.lead import LeadError

        #: 검증 topic 은 전부 반박, discovery 는 뒷받침 그대로 —
        #: 승격분을 세면 열리고, 세지 않으면 막혀야 한다.
        refuted = {
            "customer": [{"origin": "인터뷰", "observation": "아무도 원하지 않는다",
                          "stance": "refutes"}],
            "pricing": [{"origin": "인터뷰", "observation": "돈을 낼 생각이 없다",
                         "stance": "refutes"}],
            "distribution": [{"origin": "파트너", "observation": "채널이 없다",
                              "stance": "refutes"}],
        }
        records = dict(self.without_the_flipping_topic())
        records.update(refuted)
        sources = self.write_sources(records)
        report = self.report_after(sources)

        self.assertTrue(self.promoted_of(report), "전제: 승격분이 있다")
        judged = product_lead._judged(report)
        supporting, _ = product_lead._weigh(judged, report["hypothesis"])
        self.assertEqual(supporting, [],
                         "전제: 검증 근거만 세면 뒷받침이 없다")

        from company import lifecycle
        with self.assertRaises(LeadError) as caught:
            lifecycle.specify(self.conn, self.project_id, sources,
                              PILOT / "inputs.json")
        self.assertIn("뒷받침되는 근거가 하나도 없다", str(caught.exception))

    def test_the_decision_rationale_counts_only_judged_evidence(self) -> None:
        """**판정 근거 수도 승격분을 세지 않는다.**

        앞선 판은 승격분이 뒷받침 수를 **바꾸지 않는** 보고서로 재서, 되돌림
        변이가 살아남았다 (독립 리뷰 실측). 두 수가 갈리는 상황을 만든다:
        검증은 전부 반박, discovery 는 뒷받침. 그러면 승격분을 세면 근거가
        있고, 세지 않으면 0건이다.
        """
        from company.product import lead as product_lead
        records = dict(self.without_the_flipping_topic())
        records.update({
            "customer": [{"origin": "인터뷰", "observation": "아무도 원하지 않는다",
                          "stance": "refutes"}],
            "pricing": [{"origin": "인터뷰", "observation": "돈을 낼 생각이 없다",
                         "stance": "refutes"}],
            "distribution": [{"origin": "파트너", "observation": "채널이 없다",
                              "stance": "refutes"}],
        })
        sources = self.write_sources(records)
        report = self.report_after(sources)

        full = len(product_lead._weigh(
            report["evidence"], report["hypothesis"])[0])
        judged = len(product_lead._weigh(
            product_lead._judged(report), report["hypothesis"])[0])
        self.assertNotEqual(full, judged,
                            "전제: 승격분이 뒷받침 수를 바꾸는 상황이어야 한다")
        self.assertEqual(judged, 0, "전제: 검증만 세면 뒷받침이 없다")

        lead = product_lead.ProductGTMLead(
            self.company, provider=product_skills.FileSourceProvider(sources))
        record = lead.record_decision(self.project_id, product_lead.PIVOT)
        #: **부분문자열로 세지 않는다** — `"10건"` 은 `"0건"` 을 품는다.
        #: 앞선 판은 `assertIn("0건", ...)` 이라 승격분을 세는 변이가
        #: 그대로 살아남았다 (변이 R4). 수를 정확히 못박는다.
        self.assertIn(f"근거 {judged}건", record["rationale"],
                      "판정 근거 수가 승격분까지 세고 있다")
        self.assertNotIn(f"근거 {full}건", record["rationale"])

    def test_an_unrooted_claim_is_never_promoted_to_evidence(self) -> None:
        """**"아직 관측된 것이 없다" 는 관측이 아니다.**

        근거 없는 주장이 근거로 보이면 게이트의 충분성 검사가 그것을 막는다 —
        실측: 거르지 않고 전부 흘리면 전체 회귀가 140·124건 깨진다(변이 A·B).
        거르는 기준은 **뿌리**다: 출처가 모델이거나 근거가 비어 있으면 아니다.
        """
        from company import evidence as company_evidence
        lifecycle, sources, plain = self.reach_product_ready()
        lifecycle.specify(self.conn, self.project_id, sources, plain)
        report = self.company.artifact(
            self.project_id, contracts.VALIDATION_REPORT) or {}
        carried = report.get("evidence") or []

        #: **검증 자신이 낸 Claim 은 이 규칙의 대상이 아니다.** 관측이 없는
        #: topic 에 대해 "아직 관측된 것이 없다" 를 남기는 것은 예전부터의
        #: 동작이고, 그것이 게이트를 막는 것이 옳다. 이 변경이 정하는 것은
        #: **discovery 가설을 승격할지**뿐이므로 승격된 것만 본다.
        fresh = {c["claim"] for c in product_skills.run_all(
            product_skills.VALIDATION_SKILLS,
            product_skills.FileSourceProvider(sources), None)}
        promoted = [c for c in carried if c["claim"] not in fresh]
        self.assertTrue(promoted, "전제: 승격된 가설이 있다")
        for claim in promoted:
            self.assertFalse(
                company_evidence.is_model_origin(claim.get("source", "")),
                f"모델 출처가 근거로 승격됐다: {claim.get('claim','')[:50]}")
            self.assertTrue(
                claim.get("evidence"),
                f"근거 없는 Claim 이 근거로 승격됐다: {claim.get('claim','')[:50]}")

    def test_a_founder_statement_still_wins_in_the_spec(self) -> None:
        """가설을 세운다고 Founder 의 말이 밀리지 않는다."""
        lifecycle, sources, _plain = self.reach_product_ready()
        said = "묻지 않아도 알 수 있게"
        spec = lifecycle.specify(self.conn, self.project_id, sources,
                                 self.inputs_saying(said))
        self.assertEqual(spec["value_proposition"], said)

    def test_lifecycle_specify_carries_the_value_proposition(self) -> None:
        """**Founder 가 말하면 명세까지 닿는다.**

        실측(#410): 이 경로가 없어서 CLI 로 만든 모든 ProductSpec 에 가치
        제안이 없었고, 두 제품의 `visual_direction` 이 바이트 단위로 같아졌다.
        """
        lifecycle, sources, _inputs = self.reach_product_ready()
        said = "묻지 않아도 알 수 있게"
        spec = lifecycle.specify(self.conn, self.project_id, sources,
                                 self.inputs_saying(said))
        self.assertEqual(spec["value_proposition"], said)

    def test_lifecycle_specify_leaves_it_out_when_unsaid(self) -> None:
        """말하지 않으면 비운다 — 빈 문자열로도 만들어 내지 않는다."""
        lifecycle, sources, inputs = self.reach_product_ready()
        spec = lifecycle.specify(self.conn, self.project_id, sources, inputs)
        self.assertNotIn("value_proposition", spec,
                         "아무도 말하지 않았는데 가치 제안이 적혀 있다")

    def test_it_is_not_derived_from_the_problem(self) -> None:
        """`problem` 만 있는 입력에서 가치 제안이 솟아나지 않는다."""
        lifecycle, sources, inputs = self.reach_product_ready()
        spec = lifecycle.specify(self.conn, self.project_id, sources, inputs)
        self.assertTrue(spec["problem"], "전제: 이 명세에는 problem 이 있다")
        self.assertNotIn("value_proposition", spec)

    def test_revise_keeps_the_value_proposition(self) -> None:
        """**개정이 사람의 말을 지우지 않는다.**

        실측(#411): `revise()` 가 이 값을 넘기지 않아서, Founder 가 적어 둔
        가치 제안이 개정 한 번에 사라졌다. 개정은 feature 를 다시 쓰는 일이지
        사람이 말한 것을 지우는 일이 아니다.
        """
        lifecycle, sources, _inputs = self.reach_product_ready()
        said = "묻지 않아도 알 수 있게"
        stated = self.inputs_saying(said)
        lifecycle.specify(self.conn, self.project_id, sources, stated)
        feedback = self.company.save_artifact(
            self.project_id, contracts.DESIGN_FEEDBACK,
            design_issue="무엇이 문제인가", reason="왜 문제인가",
            affected_requirement="c1", suggested_change="이렇게 고친다",
            severity="major")
        revised = lifecycle.revise(
            self.conn, self.project_id, sources, stated,
            [feedback["artifact_id"]])
        self.assertEqual(revised["value_proposition"], said,
                         "revise 가 Founder 의 가치 제안을 버렸다")

    def test_revise_keeps_it_even_when_the_caller_stops_saying_it(self) -> None:
        """**이어받기 — 넘기지 않아도 지워지지 않는다.**

        변이 실측 M3: 이어받기를 지워도 시험이 전부 통과했다. 위 시험이
        개정에도 같은 입력 파일을 넘겨서, 값이 매번 새로 들어오느라
        **이어받는 길을 한 번도 밟지 않았기** 때문이다.

        진짜 #411 은 이 모양이다 — 처음엔 말했고, 개정할 때는 그 말이 담긴
        입력을 쓰지 않는다. 그때 사람의 말이 사라졌다.
        """
        lifecycle, sources, plain = self.reach_product_ready()
        said = "묻지 않아도 알 수 있게"
        lifecycle.specify(self.conn, self.project_id, sources,
                          self.inputs_saying(said))
        feedback = self.company.save_artifact(
            self.project_id, contracts.DESIGN_FEEDBACK,
            design_issue="무엇이 문제인가", reason="왜 문제인가",
            affected_requirement="c1", suggested_change="이렇게 고친다",
            severity="major")
        #: 가치 제안이 **없는** 원본 입력으로 개정한다.
        revised = lifecycle.revise(
            self.conn, self.project_id, sources, plain,
            [feedback["artifact_id"]])
        self.assertEqual(revised["value_proposition"], said,
                         "개정 입력에 없다는 이유로 사람의 말을 지웠다")

    def test_two_products_are_not_forced_to_share_a_visual_direction(self) -> None:
        """**서로 다른 말을 하면 서로 다른 인상이 된다.**

        #410 이 남긴 결과는 "거짓으로 다르던 것이 정직하게 같아진" 것이었다 —
        아무도 말할 수 없으니 모든 제품의 `brand_tone` 이 같은 상수였다.
        말할 수 있게 된 지금, 두 제품이 갈리는지 잰다.
        """
        from company.design import references, skills as design_skills
        lifecycle, sources, _plain = self.reach_product_ready()
        neutral = references.interpret(None)
        tones = []
        for said in ("묻지 않아도 알 수 있게", "한 번에 하나만 보게"):
            #: **명세를 손으로 짓지 않는다.** 앞선 판은 dict 를 직접 만들어
            #: `visual_direction` 에 넣었다 — 그러면 `lifecycle.specify` 가
            #: 이 칸을 싣지 않게 돼도 시험은 초록이다. 재려던 것은 경로인데
            #: 경로를 건너뛰었다 (리뷰 #414, task #168·#169 와 같은 병).
            spec = lifecycle.specify(self.conn, self.project_id, sources,
                                     self.inputs_saying(said))
            tones.append(
                design_skills.visual_direction(spec, neutral)["brand_tone"])
        self.assertEqual(len(set(tones)), 2,
                         f"서로 다른 가치 제안인데 인상이 같다: {tones}")

    def test_a_blank_value_proposition_counts_as_unsaid(self) -> None:
        """**공백만 적은 것은 말한 것이 아니다.**

        리뷰 #415: 로더의 `.strip()` 을 지워도 스위트가 전부 초록이었다.
        빈 값을 실어 보내면 "말했는데 내용이 없다" 와 "말하지 않았다" 가
        구분되지 않고, 그 빈 문자열이 `brand_tone` 자리까지 흘러간다.
        """
        from company.product import inputs as project_inputs

        #: **로더에 직접 묻는다.** 명세까지 끌고 가서 보면 `lead.specify` 의
        #: 가드가 같은 일을 또 해서 로더의 `.strip()` 을 지워도 초록이다
        #: (변이 실측 M5: 살아남았다). 두 곳이 함께 막는 것은 좋지만, 재려면
        #: 그 동작이 사는 곳에 물어야 한다.
        self.assertEqual(
            project_inputs.load(self.inputs_saying("   ")).value_proposition,
            "", "공백만 적은 것을 말한 것으로 읽는다")
        self.assertEqual(
            project_inputs.load(self.inputs_saying(" 묻지 않아도 ")).value_proposition,
            "묻지 않아도", "앞뒤 공백을 그대로 싣는다")

        #: 그리고 끝까지 흘러도 실리지 않는다 — 두 겹을 다 본다.
        lifecycle, sources, _plain = self.reach_product_ready()
        spec = lifecycle.specify(self.conn, self.project_id, sources,
                                 self.inputs_saying("   "))
        self.assertNotIn("value_proposition", spec,
                         "공백만 적었는데 말한 것으로 실렸다")

    def test_revise_carries_the_constraints_too(self) -> None:
        """개정판이 필수조건을 잃으면 개정할 때마다 조건이 사라진다."""
        lifecycle, sources, inputs = self.reach_product_ready()
        lifecycle.specify(self.conn, self.project_id, sources, inputs)
        feedback = self.company.save_artifact(
            self.project_id, contracts.DESIGN_FEEDBACK,
            design_issue="무엇이 문제인가", reason="왜 문제인가",
            affected_requirement="c1", suggested_change="이렇게 고친다",
            severity="major")
        revised = lifecycle.revise(
            self.conn, self.project_id, sources, inputs,
            [feedback["artifact_id"]])
        self.assertEqual(len(revised["constraints"]),
                         len(self.given.constraints),
                         "revise 가 Founder 필수조건을 버렸다")

# ============================== 문구를 고쳐도 정책은 그대로여야 한다

class ThePolicyDoesNotReadItsOwnProseTest(unittest.TestCase):
    """**판정을 사람이 읽는 문장으로 고르지 않는다.**

    `gate_problems()` 는 소산을 밝히지 않은 명세에 대해 verdict 규칙만 남긴다.
    앞선 판은 그것을 `if VALIDATED in why` 로 골랐다 — 판정 문장 안에 판정값이
    들어 있다는 사실에 기댄 것이다. 그래서 **문구를 다듬는 것이 정책을 지우는
    것**이 됐다: 메시지에서 판정값을 빼면 verdict 규칙이 게이트에서 조용히
    사라지고 `inconclusive` 명세가 통과했는데, 두 스위트가 모두 초록이었다
    (task #154 3차 리뷰 M13).

    여기서 재는 것은 **문장을 바꿔도 판정이 그대로인가** 다.
    """

    def spec(self, **over):
        body = {"source_artifacts": []}
        body.update(over)
        return body

    def report(self, verdict, artifact_id="ValidationReport-abc123"):
        return {"verdict": verdict, "artifact_id": artifact_id}

    def test_every_verdict_behaves_the_same_without_stated_lineage(self):
        """세 verdict 의 현재 동작을 못박는다 — `inconclusive` 포함.

        살아남았던 변이가 정확히 이 자리였다: `inconclusive` + 소산 미기재가
        조용히 통과했다.
        """
        for verdict, blocked in ((lineage.VALIDATED, False),
                                 ("invalidated", True),
                                 ("inconclusive", True)):
            with self.subTest(verdict=verdict):
                found = lineage.gate_problems(self.spec(), self.report(verdict))
                self.assertEqual(bool(found), blocked,
                                 f"{verdict}: {found}")

    def test_rewriting_the_message_does_not_change_the_verdict_policy(self):
        """**문장을 통째로 바꿔치우고 같은 것을 다시 잰다.**

        `findings()` 를 감싸 모든 이유 문장을 판정값이 들어 있지 않은 글로
        갈아 끼운다. 표식으로 고르면 결과가 같고, 문장으로 고르면 달라진다.
        """
        real = lineage.findings

        def scrubbed(spec, report):
            return [(rule, "이유를 다른 말로 적었다") for rule, _ in real(spec, report)]

        for verdict in (lineage.VALIDATED, "invalidated", "inconclusive"):
            before = lineage.gate_problems(self.spec(), self.report(verdict))
            with mock.patch.object(lineage, "findings", scrubbed):
                after = lineage.gate_problems(self.spec(), self.report(verdict))
            with self.subTest(verdict=verdict):
                self.assertEqual(len(before), len(after),
                                 f"{verdict}: 문구를 바꾸자 판정이 달라졌다")

    def test_the_selection_never_matches_on_a_message(self):
        """고르는 코드가 이유 문자열을 뒤지지 않는다 — 원문으로 확인한다."""
        body = inspect.getsource(lineage.gate_problems)
        code = "\n".join(line.split("#", 1)[0] for line in body.splitlines())
        self.assertNotIn("in why", code, "이유 문장을 부분문자열로 뒤진다")
        self.assertIn("VERDICT_RULE", code, "표식으로 고르지 않는다")

    def test_findings_tag_every_reason(self):
        """표식 없는 이유가 생기면 고르는 쪽이 다시 문장을 뒤지게 된다."""
        found = lineage.findings(self.spec(), self.report("invalidated",
                                                          artifact_id=""))
        self.assertNotEqual(found, [])
        for rule, why in found:
            self.assertIn(rule, (lineage.VERDICT_RULE, lineage.LINEAGE_RULE))
            self.assertTrue(why.strip())

    def test_problems_and_findings_stay_in_step(self):
        """두 창구가 같은 것을 말한다 — 하나만 고치면 여기서 걸린다."""
        for verdict in (lineage.VALIDATED, "invalidated", "inconclusive"):
            for stated in ([], ["ValidationReport-abc123"], ["다른-보고서"]):
                spec = self.spec(source_artifacts=stated)
                report = self.report(verdict)
                with self.subTest(verdict=verdict, stated=stated):
                    self.assertEqual(
                        lineage.problems(spec, report),
                        [why for _rule, why in lineage.findings(spec, report)])


if __name__ == "__main__":
    unittest.main()
