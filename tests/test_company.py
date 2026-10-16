"""Company DB / Gate / Orchestrator — Stage C1 통합 검증.

상태 기계와 계약 자체는 `tests/test_company_contracts.py` 에서 본다.
여기서는 저장소를 끼고 도는 것만 본다.
"""

from __future__ import annotations

import ast
import json
import sqlite3
import unittest
from pathlib import Path

from company import (contracts, db, freshness, gates, labels, lifecycle,
                     run_report, state)
from company.metrics import decision as metrics_decision
from company.orchestrator import Orchestrator
from harness import db as harness_db
from tests.support import TempRepo
from tests.company_fixtures import engineering_lineage
from tests.test_company_contracts import sample

ROOT = Path(__file__).resolve().parents[1]


class CompanyTestBase(unittest.TestCase):
    def setUp(self) -> None:
        self.repo = TempRepo()
        self.addCleanup(self.repo.cleanup)
        self.conn = db.connect(self.repo.root)
        self.addCleanup(self.conn.close)
        self.company = Orchestrator(self.conn)

    def save(self, project_id: int, artifact_type: str, **overrides) -> dict:
        if artifact_type == contracts.ENGINEERING_RESULT:
            # freshness 게이트가 출처를 본다. 명시 override 가 이긴다.
            overrides = {**engineering_lineage(self.company, project_id),
                         **overrides}
        payload = sample(artifact_type, project_id, **overrides)
        body = {k: v for k, v in payload.items()
                if k not in ("artifact_id", "project_id", "schema_version",
                             "artifact_type", "created_at")}
        return self.company.save_artifact(project_id, artifact_type, **body)

    def advance(self, project_id: int, to_state: str) -> None:
        """to_state 로 가기 위해 필요한 것을 갖추고 넘어간다.

        Stage C6 부터 두 가지가 더 필요하다. 측정 뒤 판정은 어느 측정을 보고
        내린 것인지 이어져야 하고, 되돌리기 어려운 전이는 사람 승인이 있어야
        한다. 여기서는 사람이 승인한 상황을 흉내 낸다.
        """
        from_state = self.company.state_of(project_id)
        for artifact_type in self.company.required_for(to_state):
            if self.company.artifact(project_id, artifact_type) is None:
                self.save(project_id, artifact_type)

        if from_state == state.MEASURING:
            self._link_metric_decision(project_id)

        subject = gates.APPROVAL_REQUIRED.get((from_state, to_state))
        if subject is not None:
            db.record_approval(
                self.conn, project_id, subject, "사람", gates.APPROVED)

        self.company.transition(project_id, to_state)

    def _link_metric_decision(self, project_id: int) -> None:
        """측정과 결정을 잇는다. 결정 내용은 측정이 정한다."""
        snapshot = self.company.artifact(project_id, contracts.METRICS_SNAPSHOT)
        product_spec = self.company.artifact(project_id, contracts.PRODUCT_SPEC)
        assessment = metrics_decision.assess(product_spec, snapshot)
        self.save(
            project_id, contracts.DECISION_RECORD,
            decision=metrics_decision.DECISION_OF[assessment.outcome],
            metrics_ref=snapshot["artifact_id"],
            next_hypothesis="다음 구간에서 같은 지표를 다시 본다",
        )


# ============================================================ 프로젝트

class ProjectTest(CompanyTestBase):
    def test_new_project_starts_at_idea(self):
        project_id = self.company.create_project("첫 제품")
        self.assertEqual(self.company.state_of(project_id), state.IDEA)

    def test_creation_is_recorded_in_history(self):
        project_id = self.company.create_project("첫 제품")
        history = self.company.history(project_id)
        self.assertEqual(len(history), 1)
        self.assertIsNone(history[0]["from_state"])
        self.assertEqual(history[0]["to_state"], state.IDEA)

    def test_empty_name_is_refused(self):
        for name in ("", "   "):
            with self.subTest(name=name), self.assertRaises(ValueError):
                self.company.create_project(name)

    def test_unknown_project_is_refused(self):
        with self.assertRaises(ValueError):
            self.company.state_of(9999)


# ============================================================ Artifact

class ArtifactStoreTest(CompanyTestBase):
    def setUp(self) -> None:
        super().setUp()
        self.project_id = self.company.create_project("제품")

    def test_saved_artifact_can_be_read_back(self):
        saved = self.save(self.project_id, contracts.PRODUCT_SPEC)
        loaded = self.company.artifact(self.project_id, contracts.PRODUCT_SPEC)
        self.assertEqual(loaded, saved)

    def test_reading_a_missing_artifact_returns_none(self):
        self.assertIsNone(
            self.company.artifact(self.project_id, contracts.DESIGN_SPEC)
        )

    def test_latest_artifact_wins(self):
        self.save(self.project_id, contracts.PRODUCT_SPEC, problem="처음")
        second = self.save(self.project_id, contracts.PRODUCT_SPEC, problem="나중")
        loaded = self.company.artifact(self.project_id, contracts.PRODUCT_SPEC)
        self.assertEqual(loaded["artifact_id"], second["artifact_id"])
        self.assertEqual(loaded["problem"], "나중")

    def test_invalid_artifact_is_refused_at_save(self):
        with self.assertRaises(contracts.ArtifactError):
            self.company.save_artifact(
                self.project_id, contracts.PRODUCT_SPEC,
                problem="p", scope=[],  # acceptance_criteria / non_goals 없음
            )
        self.assertIsNone(
            self.company.artifact(self.project_id, contracts.PRODUCT_SPEC)
        )

    def test_enum_violation_is_refused_at_save(self):
        with self.assertRaises(contracts.ArtifactError):
            self.company.save_artifact(
                self.project_id, contracts.VALIDATION_REPORT,
                hypothesis="h", method="m", evidence=[], verdict="아마도",
            )

    def test_artifact_for_a_missing_project_is_refused(self):
        with self.assertRaises(ValueError):
            self.save(9999, contracts.PRODUCT_SPEC)

    def test_decision_records_are_indexed(self):
        saved = self.save(self.project_id, contracts.DECISION_RECORD)
        rows = db.rows(self.conn, "decisions", self.project_id)
        self.assertEqual(len(rows), 1)
        self.assertEqual(rows[0]["artifact_id"], saved["artifact_id"])
        self.assertEqual(rows[0]["decision"], "proceed")

    def test_every_type_round_trips(self):
        for artifact_type in contracts.ALL_TYPES:
            with self.subTest(artifact_type=artifact_type):
                saved = self.save(self.project_id, artifact_type)
                self.assertEqual(
                    self.company.artifact(self.project_id, artifact_type), saved
                )


# ================================================================ Gate

class GateTest(CompanyTestBase):
    def setUp(self) -> None:
        super().setUp()
        self.project_id = self.company.create_project("제품")

    def test_gate_passes_when_everything_is_in_place(self):
        result = self.company.evaluate(self.project_id, state.DISCOVERY)
        self.assertTrue(result.ok, result.report())

    def test_illegal_transition_is_blocked(self):
        result = self.company.evaluate(self.project_id, state.BUILDING)
        self.assertFalse(result.ok)
        self.assertTrue(any("허용되지 않는다" in r for r in result.reasons))

    def test_missing_required_artifact_is_blocked(self):
        self.company.transition(self.project_id, state.DISCOVERY)
        result = self.company.evaluate(self.project_id, state.VALIDATION)
        self.assertFalse(result.ok)
        self.assertTrue(
            any(contracts.OPPORTUNITY_BRIEF in r for r in result.reasons),
            result.report(),
        )

    def test_present_required_artifact_passes(self):
        self.company.transition(self.project_id, state.DISCOVERY)
        self.save(self.project_id, contracts.OPPORTUNITY_BRIEF)
        result = self.company.evaluate(self.project_id, state.VALIDATION)
        self.assertTrue(result.ok, result.report())
        self.assertIn(contracts.OPPORTUNITY_BRIEF, result.evidence)

    def test_stored_artifact_with_a_broken_schema_is_blocked(self):
        """게이트는 저장소를 신뢰하지 않는다.

        저장 시점 검증만 있으면, 손으로 넣은 행이나 예전 스키마로 남은 행이
        그대로 통과한다. 그런 게이트는 있으나 마나다.
        """
        self.company.transition(self.project_id, state.DISCOVERY)
        broken = sample(contracts.OPPORTUNITY_BRIEF, self.project_id)
        del broken["hypotheses"]
        self.conn.execute(
            "INSERT INTO artifacts(project_id, artifact_id, artifact_type,"
            " schema_version, payload, created_at) VALUES (?, ?, ?, ?, ?, ?)",
            (self.project_id, broken["artifact_id"], broken["artifact_type"],
             broken["schema_version"], json.dumps(broken), broken["created_at"]),
        )
        self.conn.commit()

        result = self.company.evaluate(self.project_id, state.VALIDATION)
        self.assertFalse(result.ok, result.report())
        self.assertTrue(any("hypotheses" in r for r in result.reasons))

    def test_unreadable_payload_is_blocked(self):
        self.company.transition(self.project_id, state.DISCOVERY)
        self.conn.execute(
            "INSERT INTO artifacts(project_id, artifact_id, artifact_type,"
            " schema_version, payload, created_at) VALUES (?, ?, ?, ?, ?, ?)",
            (self.project_id, "broken-1", contracts.OPPORTUNITY_BRIEF,
             1, "{not json", db.now()),
        )
        self.conn.commit()
        result = self.company.evaluate(self.project_id, state.VALIDATION)
        self.assertFalse(result.ok)
        self.assertTrue(any("읽을 수 없다" in r for r in result.reasons))

    def test_every_state_with_a_requirement_names_known_types(self):
        for to_state, required in gates.REQUIRED.items():
            with self.subTest(state=to_state):
                self.assertIn(to_state, state.ALL)
                for artifact_type in required:
                    self.assertIn(artifact_type, contracts.ALL_TYPES)

    def test_ending_a_project_needs_a_reason(self):
        """근거 없는 중단은 기록이 아니다."""
        self.assertIn(contracts.DECISION_RECORD, gates.required_for(state.KILLED))
        self.assertIn(contracts.DECISION_RECORD, gates.required_for(state.PIVOT))

    def test_evaluate_has_no_side_effects(self):
        before = self.company.state_of(self.project_id)
        self.company.evaluate(self.project_id, state.BUILDING)
        self.company.evaluate(self.project_id, state.DISCOVERY)
        self.assertEqual(self.company.state_of(self.project_id), before)
        self.assertEqual(self.company.gate_history(self.project_id), [])

    def test_gate_on_a_missing_project_is_blocked(self):
        result = gates.evaluate(self.conn, 9999, state.DISCOVERY)
        self.assertFalse(result.ok)


# ========================================================== Transition

class TransitionTest(CompanyTestBase):
    def setUp(self) -> None:
        super().setUp()
        self.project_id = self.company.create_project("제품")

    def test_gate_pass_moves_the_state(self):
        self.assertEqual(
            self.company.transition(self.project_id, state.DISCOVERY),
            state.DISCOVERY,
        )
        self.assertEqual(self.company.state_of(self.project_id), state.DISCOVERY)

    def test_gate_failure_leaves_the_state_untouched(self):
        with self.assertRaises(gates.GateError):
            self.company.transition(self.project_id, state.BUILDING)
        self.assertEqual(self.company.state_of(self.project_id), state.IDEA)

    def test_gate_failure_records_no_transition(self):
        with self.assertRaises(gates.GateError):
            self.company.transition(self.project_id, state.BUILDING)
        # 생성 기록 하나만 남아 있어야 한다
        self.assertEqual(len(self.company.history(self.project_id)), 1)

    def test_missing_artifact_blocks_the_transition(self):
        self.company.transition(self.project_id, state.DISCOVERY)
        with self.assertRaises(gates.GateError) as ctx:
            self.company.transition(self.project_id, state.VALIDATION)
        self.assertIn(contracts.OPPORTUNITY_BRIEF, str(ctx.exception))
        self.assertEqual(self.company.state_of(self.project_id), state.DISCOVERY)

    def test_supplying_the_artifact_unblocks_it(self):
        self.company.transition(self.project_id, state.DISCOVERY)
        self.save(self.project_id, contracts.OPPORTUNITY_BRIEF)
        self.company.transition(self.project_id, state.VALIDATION)
        self.assertEqual(self.company.state_of(self.project_id), state.VALIDATION)

    def test_both_pass_and_failure_are_recorded_as_gate_results(self):
        with self.assertRaises(gates.GateError):
            self.company.transition(self.project_id, state.BUILDING)
        self.company.transition(self.project_id, state.DISCOVERY)
        results = self.company.gate_history(self.project_id)
        self.assertEqual([bool(r["ok"]) for r in results], [False, True])
        blocked = json.loads(results[0]["reasons"])
        self.assertTrue(blocked)

    def test_history_records_the_whole_path(self):
        for to_state in (state.DISCOVERY, state.VALIDATION, state.PRODUCT_READY,
                         state.DESIGNING, state.DESIGN_READY, state.BUILDING):
            self.advance(self.project_id, to_state)

        history = self.company.history(self.project_id)
        self.assertEqual(
            [row["to_state"] for row in history],
            [state.IDEA, state.DISCOVERY, state.VALIDATION, state.PRODUCT_READY,
             state.DESIGNING, state.DESIGN_READY, state.BUILDING],
        )
        self.assertEqual(history[1]["from_state"], state.IDEA)

    def test_actor_and_note_are_recorded(self):
        self.company.transition(
            self.project_id, state.DISCOVERY, actor="human", note="사람이 승인"
        )
        row = self.company.history(self.project_id)[-1]
        self.assertEqual(row["actor"], "human")
        self.assertEqual(row["note"], "사람이 승인")

    def test_full_loop_reaches_measuring_and_iterates(self):
        for to_state in (state.DISCOVERY, state.VALIDATION, state.PRODUCT_READY,
                         state.DESIGNING, state.DESIGN_READY, state.BUILDING,
                         state.BUILD_READY, state.RELEASE_READY, state.LAUNCHED,
                         state.MEASURING, state.ITERATING, state.PRODUCT_READY):
            self.advance(self.project_id, to_state)
        self.assertEqual(self.company.state_of(self.project_id), state.PRODUCT_READY)

    def test_killed_is_the_end_of_the_line(self):
        self.advance(self.project_id, state.DISCOVERY)
        self.advance(self.project_id, state.VALIDATION)
        self.advance(self.project_id, state.KILLED)
        with self.assertRaises(gates.GateError):
            self.company.transition(self.project_id, state.DISCOVERY)


# ======================================================== 부서 / 승인 기록

class LedgerTest(CompanyTestBase):
    def setUp(self) -> None:
        super().setUp()
        self.project_id = self.company.create_project("제품")

    def test_department_runs_are_recorded(self):
        db.record_department_run(
            self.conn, self.project_id, "product", state.DISCOVERY, "ok"
        )
        rows = db.rows(self.conn, "department_runs", self.project_id)
        self.assertEqual(rows[0]["department"], "product")

    def test_approvals_are_recorded_with_who_decided(self):
        db.record_approval(
            self.conn, self.project_id, "PRODUCT_READY 전환", "사람", "approved"
        )
        rows = db.rows(self.conn, "approvals", self.project_id)
        self.assertEqual(rows[0]["decided_by"], "사람")
        self.assertEqual(rows[0]["decision"], "approved")

    def test_unknown_table_is_refused(self):
        with self.assertRaises(ValueError):
            db.rows(self.conn, "projects; DROP TABLE artifacts", self.project_id)


# ============================================ Engineering 과의 분리

class SeparationTest(unittest.TestCase):
    """Company 는 Engineering Harness 와 섞이지 않는다."""

    def setUp(self) -> None:
        self.repo = TempRepo()
        self.addCleanup(self.repo.cleanup)

    def test_the_two_databases_are_different_files(self):
        self.assertNotEqual(
            db.db_path(self.repo.root), harness_db.db_path(self.repo.root)
        )
        self.assertEqual(db.db_path(self.repo.root).name, "company.db")

    def test_neither_database_contains_the_others_tables(self):
        company_conn = db.connect(self.repo.root)
        self.addCleanup(company_conn.close)
        harness_conn = harness_db.connect(self.repo.root)
        self.addCleanup(harness_conn.close)

        def tables(conn: sqlite3.Connection) -> set[str]:
            # `sqlite_sequence` 같은 내부 표는 AUTOINCREMENT 때문에 양쪽에
            # 생긴다. 도메인 표가 아니므로 비교 대상이 아니다.
            return {
                row["name"] for row in conn.execute(
                    "SELECT name FROM sqlite_master WHERE type = 'table'"
                )
                if not row["name"].startswith("sqlite_")
            }

        company_tables = tables(company_conn)
        harness_tables = tables(harness_conn)
        self.assertIn("projects", company_tables)
        self.assertIn("tasks", harness_tables)
        # 스키마 판번호를 담는 `meta` 만 이름이 겹친다. 도메인 표는 하나도
        # 공유하지 않는다 - 공유하는 순간 한쪽 변경이 다른 쪽을 깨뜨린다.
        self.assertEqual(company_tables & harness_tables, {"meta"})

    def test_writing_to_company_does_not_touch_harness(self):
        harness_conn = harness_db.connect(self.repo.root)
        self.addCleanup(harness_conn.close)
        before = harness_db.db_path(self.repo.root).read_bytes()

        company_conn = db.connect(self.repo.root)
        self.addCleanup(company_conn.close)
        Orchestrator(company_conn).create_project("제품")

        self.assertEqual(harness_db.db_path(self.repo.root).read_bytes(), before)

    def test_only_the_adapter_imports_harness(self):
        """이음매는 정확히 한 파일이어야 한다.

        Stage C1 에서는 `company/` 전체가 harness 를 import 하지 못했다.
        C2 가 Adapter 를 들이면서 그 규칙을 **한 파일에 대해서만** 열었다.
        여러 곳에서 import 하기 시작하면 그때부터는 경계가 아니라 습관이다.
        """
        seam = ROOT / "company" / "adapters" / "engineering.py"
        offenders = []
        seam_imports_harness = False

        for path in sorted((ROOT / "company").rglob("*.py")):
            for node in ast.walk(ast.parse(path.read_text(encoding="utf-8"))):
                names = []
                if isinstance(node, ast.Import):
                    names = [alias.name for alias in node.names]
                elif isinstance(node, ast.ImportFrom) and node.level == 0:
                    names = [node.module or ""]
                if not any(name.split(".")[0] == "harness" for name in names):
                    continue
                if path == seam:
                    seam_imports_harness = True
                else:
                    offenders.append(
                        f"{path.relative_to(ROOT).as_posix()}:{node.lineno}"
                    )

        self.assertEqual(
            offenders, [],
            "Adapter 밖에서 harness 를 import 한다. 이음매는 한 곳뿐이어야 한다",
        )
        self.assertTrue(
            seam_imports_harness,
            f"{seam.name} 이 harness 를 쓰지 않는다. 이음매가 옮겨 갔는지 확인하라",
        )

    def test_harness_never_imports_company(self):
        offenders = []
        for path in sorted((ROOT / "harness").glob("*.py")):
            source = path.read_text(encoding="utf-8")
            for node in ast.walk(ast.parse(source)):
                names = []
                if isinstance(node, ast.Import):
                    names = [alias.name for alias in node.names]
                elif isinstance(node, ast.ImportFrom) and node.level == 0:
                    names = [node.module or ""]
                if any(name.split(".")[0] == "company" for name in names):
                    offenders.append(f"{path.name}:{node.lineno}")
        self.assertEqual(offenders, [], "harness 가 company 를 import 한다")


# ============================================== Engineering 결과의 신선도

class EngineeringFreshnessGateTest(CompanyTestBase):
    """RELEASE_READY / LAUNCHED 는 현재 명세에서 나온 결과만 통과시킨다.

    Project 3 의 실측 결함이 이 게이트의 존재 이유다: 명세가 개정된 뒤에도
    옛 EngineeringResult 하나로 RELEASE_READY 가 유지됐다. 규칙 자체는
    `company/freshness.py` 에 있고 여기서는 게이트를 통해 본다.
    """

    #: Project 3 에서 실제로 적재됐던 요청. 이 두 id 의 지문이 338987fc3e2c 다.
    LEGACY_SOURCES = ("ProductSpec-8453adfa6923", "DesignSpec-4c06bf1ec644")

    def setUp(self) -> None:
        super().setUp()
        self.project_id = self.company.create_project("제품")
        for to_state in (state.DISCOVERY, state.VALIDATION, state.PRODUCT_READY,
                         state.DESIGNING, state.DESIGN_READY, state.BUILDING,
                         state.BUILD_READY):
            self.advance(self.project_id, to_state)

    def current_id(self, artifact_type: str) -> str:
        return self.company.artifact(self.project_id, artifact_type)["artifact_id"]

    def save_orphan_result(self, goal_ref: str = "run-legacy") -> dict:
        """lineage 칸이 없는 예전 모양의 EngineeringResult."""
        return self.company.save_artifact(
            self.project_id, contracts.ENGINEERING_RESULT,
            goal_ref=goal_ref, tasks_completed=1, tests_passed=True,
            fingerprint="f")

    # ---------------------------------------------------- 정상 케이스

    def test_result_from_current_specs_passes(self):
        """현재 명세에서 나온 결과는 RELEASE_READY 도 LAUNCHED 도 통과한다."""
        self.advance(self.project_id, state.RELEASE_READY)
        self.advance(self.project_id, state.LAUNCHED)
        self.assertEqual(
            self.company.state_of(self.project_id), state.LAUNCHED)

    # ---------------------------------------------------- 실패 케이스

    def test_revised_product_spec_blocks_release(self):
        """ProductSpec 만 개정돼도 막힌다. 이유에 두 id 가 다 담긴다."""
        stale_product = self.current_id(contracts.PRODUCT_SPEC)
        self.save(self.project_id, contracts.PRODUCT_SPEC, problem="개정판")

        with self.assertRaises(gates.GateError) as ctx:
            self.company.transition(self.project_id, state.RELEASE_READY)
        message = str(ctx.exception)
        self.assertIn(self.current_id(contracts.PRODUCT_SPEC), message)
        self.assertIn(stale_product, message)
        self.assertEqual(
            self.company.state_of(self.project_id), state.BUILD_READY)

    def test_revised_design_spec_blocks_release(self):
        """DesignSpec 만 개정돼도 막힌다."""
        stale_design = self.current_id(contracts.DESIGN_SPEC)
        self.save(self.project_id, contracts.DESIGN_SPEC)

        with self.assertRaises(gates.GateError) as ctx:
            self.company.transition(self.project_id, state.RELEASE_READY)
        message = str(ctx.exception)
        self.assertIn(self.current_id(contracts.DESIGN_SPEC), message)
        self.assertIn(stale_design, message)
        self.assertEqual(
            self.company.state_of(self.project_id), state.BUILD_READY)

    def test_revised_spec_blocks_launch_too(self):
        """RELEASE_READY 를 넘은 뒤 개정돼도 LAUNCHED 에서 다시 막힌다."""
        self.advance(self.project_id, state.RELEASE_READY)
        stale_product = self.current_id(contracts.PRODUCT_SPEC)
        self.save(self.project_id, contracts.PRODUCT_SPEC, problem="개정판")
        db.record_approval(
            self.conn, self.project_id,
            gates.APPROVAL_REQUIRED[(state.RELEASE_READY, state.LAUNCHED)],
            "사람", gates.APPROVED)

        with self.assertRaises(gates.GateError) as ctx:
            self.company.transition(self.project_id, state.LAUNCHED)
        message = str(ctx.exception)
        self.assertIn(self.current_id(contracts.PRODUCT_SPEC), message)
        self.assertIn(stale_product, message)
        self.assertEqual(
            self.company.state_of(self.project_id), state.RELEASE_READY)

    def test_result_without_any_provenance_is_blocked(self):
        """출처를 알 수 없는 결과는 통과하지 않는다. 풀리는 길도 알려준다."""
        self.save_orphan_result()

        with self.assertRaises(gates.GateError) as ctx:
            self.company.transition(self.project_id, state.RELEASE_READY)
        message = str(ctx.exception)
        self.assertIn("다시 적재", message)
        self.assertIn("다시 collect", message)
        self.assertEqual(
            self.company.state_of(self.project_id), state.BUILD_READY)

    # ------------------------------------- lineage 없는 예전 결과의 되짚기

    def test_legacy_result_is_judged_by_submit_note(self):
        """source 칸이 없으면 적재 기록의 request= 토큰으로 판정한다."""
        legacy_ref = freshness.request_fingerprint(self.LEGACY_SOURCES)
        self.assertEqual(legacy_ref, "338987fc3e2c")
        self.save_orphan_result(goal_ref="run-legacy")
        db.record_department_run(
            self.conn, self.project_id, freshness.DEPARTMENT, state.BUILDING,
            freshness.SUBMITTED, note=f"request={legacy_ref} tasks=3",
            external_ref="run-legacy")

        with self.assertRaises(gates.GateError) as ctx:
            self.company.transition(self.project_id, state.RELEASE_READY)
        message = str(ctx.exception)
        current_ref = freshness.request_fingerprint(
            [self.current_id(contracts.PRODUCT_SPEC),
             self.current_id(contracts.DESIGN_SPEC)])
        self.assertIn(legacy_ref, message)
        self.assertIn(current_ref, message)

    def test_legacy_result_matching_current_specs_passes(self):
        """적재 기록이 현재 명세를 가리키면 lineage 칸이 없어도 통과한다."""
        current_ref = freshness.request_fingerprint(
            [self.current_id(contracts.PRODUCT_SPEC),
             self.current_id(contracts.DESIGN_SPEC)])
        self.save_orphan_result(goal_ref="run-legacy")
        db.record_department_run(
            self.conn, self.project_id, freshness.DEPARTMENT, state.BUILDING,
            freshness.SUBMITTED, note=f"request={current_ref} tasks=3",
            external_ref="run-legacy")

        self.company.transition(self.project_id, state.RELEASE_READY)
        self.assertEqual(
            self.company.state_of(self.project_id), state.RELEASE_READY)

    # ------------------------------------- 적재 쪽과 판정 쪽이 같은 계산인가

    def test_adapter_and_gate_share_the_fingerprint(self):
        """지문 계산이 갈라지면 낡은 결과가 통과하거나 신선한 결과가 막힌다."""
        from company.adapters import engineering as adapter

        self.assertEqual(
            adapter._request_ref(self.LEGACY_SOURCES),
            freshness.request_fingerprint(self.LEGACY_SOURCES))
        self.assertEqual(adapter.DEPARTMENT, freshness.DEPARTMENT)
        self.assertEqual(adapter.SUBMITTED, freshness.SUBMITTED)

    def test_build_ready_is_guarded_too(self):
        """BUILD_READY 로 들어오는 길에도 신선도가 걸려 있다.

        처음에는 걸지 않았다 - "만드는 것까지는 낡은 명세로도 된다" 였다.
        그 유예가 만든 결함은 `BuildReadyFreshnessGateTest` 가 고정한다.
        """
        self.assertIn((state.BUILDING, state.BUILD_READY), gates.FRESHNESS)
        self.assertEqual(
            sorted(gates.FRESHNESS),
            [(state.BUILDING, state.BUILD_READY),
             (state.BUILD_READY, state.RELEASE_READY),
             (state.RELEASE_READY, state.LAUNCHED)])


# ================================ 낡음이 태어나는 자리 - BUILDING -> BUILD_READY

class BuildReadyFreshnessGateTest(CompanyTestBase):
    """결과가 만들어지는 자리에서부터 출처를 본다.

    freshness 는 처음에 `RELEASE_READY` / `LAUNCHED` 에만 걸렸다. 그래서
    낡은 EngineeringResult 로도 `BUILD_READY` 에는 들어갈 수 있었고,
    `gates.revalidate()` 가 같은 표를 `(entered_from, current)` 로 읽는 탓에
    **이미 들어와 있는 BUILD_READY 의 재평가도 freshness 를 건너뛰었다.**
    그 결과 낡음이 태어나는 단 하나의 자리가 "지금 다시 봐도 만족한다" 고
    말하고, 반드시 freshness 로 막힐 다음 행동(릴리스 준비)을 지시했다.

    아래 세 테스트는 대비쌍이다: 현재 명세의 결과는 그대로 통과하고,
    낡은 결과만 진입에서 막히고 점유 중에도 드러난다.
    """

    def setUp(self) -> None:
        super().setUp()
        self.project_id = self.company.create_project("제품")
        for to_state in (state.DISCOVERY, state.VALIDATION, state.PRODUCT_READY,
                         state.DESIGNING, state.DESIGN_READY, state.BUILDING):
            self.advance(self.project_id, to_state)

    def current_id(self, artifact_type: str) -> str:
        return self.company.artifact(self.project_id, artifact_type)["artifact_id"]

    def enter_build_ready(self) -> None:
        """현재 명세에서 나온 결과를 적고 BUILD_READY 로 들어간다."""
        self.save(self.project_id, contracts.ENGINEERING_RESULT)
        self.company.transition(self.project_id, state.BUILD_READY)

    def revise_product_spec(self) -> str:
        """명세를 개정한다. 개정 전 id 를 돌려준다."""
        stale = self.current_id(contracts.PRODUCT_SPEC)
        self.save(self.project_id, contracts.PRODUCT_SPEC, problem="개정판")
        self.assertNotEqual(self.current_id(contracts.PRODUCT_SPEC), stale)
        return stale

    # ------------------------------------------------ 대비쌍 (가) 현재 명세

    def test_a_result_from_current_specs_enters_build_ready(self):
        """현재 명세에서 나온 결과는 그대로 들어가고, 라벨도 조용하다."""
        self.enter_build_ready()
        self.assertEqual(
            self.company.state_of(self.project_id), state.BUILD_READY)

        check = gates.revalidate(self.conn, self.project_id)
        self.assertTrue(check.ok, check.reasons)
        self.assertEqual(check.from_state, state.BUILDING)

        text = lifecycle.show(self.conn, self.project_id)
        self.assertIn("아직 만족한다", text)
        self.assertIn(state.NEXT_ACTION[state.BUILD_READY], text)
        # 목록 줄은 만족하면 한 글자도 달라지지 않는다.
        line = f"#{self.project_id} 제품 [{state.BUILD_READY}]"
        self.assertEqual(
            labels.annotate(line, check, state.BUILD_READY), line)

    # ------------------------------------------------ 대비쌍 (나) 낡은 결과

    def test_a_stale_result_cannot_enter_build_ready(self):
        """낡은 결과로는 BUILD_READY 에 들어가지 못한다. 상태는 BUILDING 그대로."""
        self.save(self.project_id, contracts.ENGINEERING_RESULT)
        stale_product = self.revise_product_spec()

        with self.assertRaises(gates.GateError) as ctx:
            self.company.transition(self.project_id, state.BUILD_READY)
        message = str(ctx.exception)
        self.assertIn(stale_product, message)
        self.assertIn(self.current_id(contracts.PRODUCT_SPEC), message)
        self.assertIn(freshness.REMEDY, message)
        self.assertEqual(
            self.company.state_of(self.project_id), state.BUILDING)

    def test_an_occupied_build_ready_no_longer_claims_to_be_healthy(self):
        """이미 들어와 있어도 개정 뒤에는 재평가가 막고 화면이 낡음을 드러낸다.

        고치기 전에는 여기서 `ok=True` 와 "지금 다시 봐도 BUILD_READY" 가
        나왔다. 그 아래 안내는 "릴리스 준비" 였는데, 그 전이는 정작
        freshness 로 막히는 길이었다.
        """
        self.enter_build_ready()
        before = gates.revalidate(self.conn, self.project_id)
        self.assertTrue(before.ok, before.reasons)

        stale_product = self.revise_product_spec()

        after = gates.revalidate(self.conn, self.project_id)
        self.assertFalse(after.ok)
        joined = " ".join(after.reasons)
        self.assertIn(stale_product, joined)
        self.assertIn(self.current_id(contracts.PRODUCT_SPEC), joined)

        text = lifecycle.show(self.conn, self.project_id)
        self.assertIn(f"[{state.BUILD_READY}]", text)      # 라벨은 그대로다
        self.assertNotIn("아직 만족한다", text)
        self.assertIn(stale_product, text)
        # 목록 줄에도 표시가 붙는다.
        line = f"#{self.project_id} 제품 [{state.BUILD_READY}]"
        self.assertIn(
            labels.MARK, labels.annotate(line, after, state.BUILD_READY))
        self.assertIn(freshness.REMEDY, text)
        # 반드시 막힐 다음 행동을 더 이상 지시하지 않는다.
        self.assertNotIn(state.NEXT_ACTION[state.BUILD_READY], text)
        # 판정은 말할 뿐이다. 강등하지 않는다.
        self.assertEqual(
            self.company.state_of(self.project_id), state.BUILD_READY)

    def test_a_result_without_provenance_cannot_enter_build_ready_either(self):
        """출처를 알 수 없는 결과도 만드는 자리에서 막힌다."""
        self.company.save_artifact(
            self.project_id, contracts.ENGINEERING_RESULT,
            goal_ref="run-legacy", tasks_completed=1, tests_passed=True,
            fingerprint="f")

        with self.assertRaises(gates.GateError) as ctx:
            self.company.transition(self.project_id, state.BUILD_READY)
        self.assertIn("어느 명세에서 나왔는지 알 수 없다", str(ctx.exception))
        self.assertEqual(
            self.company.state_of(self.project_id), state.BUILDING)


# ============================================ 점유 중인 상태의 재평가

class OccupiedStateRevalidationTest(CompanyTestBase):
    """게이트는 전이 시점에만 소비된다 - 그 뒤 명세가 개정되면?

    Project 3 의 실측: 상태는 `RELEASE_READY` 인데 그 근거인
    EngineeringResult 는 개정 전 명세의 산물이었다. 출시는 다음 게이트가
    막았지만 **라벨을 읽는 사람에게는 그 사실이 어디에도 없었다.**
    `gates.revalidate()` 가 그 물음에 답한다. 라벨을 바꾸지는 않는다.
    """

    def setUp(self) -> None:
        super().setUp()
        self.project_id = self.company.create_project("제품")
        for to_state in (state.DISCOVERY, state.VALIDATION, state.PRODUCT_READY,
                         state.DESIGNING, state.DESIGN_READY, state.BUILDING,
                         state.BUILD_READY):
            self.advance(self.project_id, to_state)

    def current_id(self, artifact_type: str) -> str:
        return self.company.artifact(self.project_id, artifact_type)["artifact_id"]

    def counts(self) -> dict:
        """부작용을 볼 때 세는 것들."""
        tally = {
            table: self.conn.execute(
                f"SELECT COUNT(*) AS n FROM {table}").fetchone()["n"]
            for table in ("projects", "artifacts", "project_transitions",
                          "gate_results", "approvals", "department_runs")
        }
        tally["state"] = self.company.state_of(self.project_id)
        return tally

    # ------------------------------------------------ 부작용이 없는가

    def test_revalidate_changes_nothing(self):
        """판정은 말할 뿐이다. 어떤 표에도 쓰지 않고 상태도 그대로다."""
        self.advance(self.project_id, state.RELEASE_READY)
        before = self.counts()
        gates.revalidate(self.conn, self.project_id)
        self.assertEqual(self.counts(), before)

    def test_revalidate_of_a_stale_label_still_changes_nothing(self):
        """막혔을 때도 강등하지 않는다. 상태를 되돌리는 경로는 없다."""
        self.advance(self.project_id, state.RELEASE_READY)
        self.save(self.project_id, contracts.PRODUCT_SPEC, problem="개정판")
        before = self.counts()
        result = gates.revalidate(self.conn, self.project_id)
        self.assertFalse(result.ok)
        self.assertEqual(self.counts(), before)
        self.assertEqual(
            self.company.state_of(self.project_id), state.RELEASE_READY)

    # -------------------------------------------- M1b 재현 시나리오 고정

    def test_a_release_ready_from_current_specs_is_still_true(self):
        """개정 전: 라벨이 지금도 사실이다. 낡았다는 이유는 없다."""
        self.advance(self.project_id, state.RELEASE_READY)
        result = gates.revalidate(self.conn, self.project_id)
        self.assertTrue(result.ok, result.reasons)
        self.assertEqual(result.reasons, [])
        self.assertEqual(result.to_state, state.RELEASE_READY)
        self.assertEqual(result.from_state, state.BUILD_READY)

    def test_a_revision_makes_the_release_ready_label_stale(self):
        """개정 후: 상태는 그대로인데 라벨은 더 이상 사실이 아니다.

        이유에 **현재 명세 id 와 결과가 나온 명세 id** 가 함께 담긴다.
        "낡았다"만으로는 무엇을 다시 만들어야 하는지 알 수 없다.
        """
        self.advance(self.project_id, state.RELEASE_READY)
        stale_product = self.current_id(contracts.PRODUCT_SPEC)
        self.save(self.project_id, contracts.PRODUCT_SPEC, problem="개정판")
        current_product = self.current_id(contracts.PRODUCT_SPEC)
        self.assertNotEqual(current_product, stale_product)

        self.assertEqual(
            self.company.state_of(self.project_id), state.RELEASE_READY)
        result = gates.revalidate(self.conn, self.project_id)
        self.assertFalse(result.ok)
        message = " ".join(result.reasons)
        self.assertIn(current_product, message)
        self.assertIn(stale_product, message)

    def test_the_stale_reason_appears_only_after_the_revision(self):
        """전/후 대비. 개정 전에는 그 이유가 아예 없다."""
        self.advance(self.project_id, state.RELEASE_READY)
        stale_product = self.current_id(contracts.PRODUCT_SPEC)

        before = gates.revalidate(self.conn, self.project_id)
        self.assertNotIn(stale_product, " ".join(before.reasons))
        self.assertTrue(before.ok, before.reasons)

        self.save(self.project_id, contracts.PRODUCT_SPEC, problem="개정판")
        after = gates.revalidate(self.conn, self.project_id)
        self.assertFalse(after.ok)
        self.assertIn(stale_product, " ".join(after.reasons))

    # ------------------------------------------ evaluate 와 무엇이 다른가

    def test_revalidate_does_not_ask_whether_the_edge_exists(self):
        """RELEASE_READY -> RELEASE_READY 는 간선이 없다. 그래도 재평가는 된다."""
        self.advance(self.project_id, state.RELEASE_READY)
        blocked = gates.evaluate(self.conn, self.project_id, state.RELEASE_READY)
        self.assertFalse(blocked.ok)  # 전이로는 갈 수 없는 길이다

        result = gates.revalidate(self.conn, self.project_id)
        self.assertTrue(result.ok, result.reasons)

    def test_the_required_artifact_rule_runs_on_the_occupied_state_too(self):
        """규칙은 공유된다: 요구 Artifact 가 사라지면 재평가도 막는다."""
        self.conn.execute(
            "DELETE FROM artifacts WHERE project_id = ? AND artifact_type = ?",
            (self.project_id, contracts.ENGINEERING_RESULT))
        self.conn.commit()

        result = gates.revalidate(self.conn, self.project_id)
        self.assertFalse(result.ok)
        self.assertIn(contracts.ENGINEERING_RESULT, " ".join(result.reasons))

    def test_the_quality_key_comes_from_the_transition_history(self):
        """(출발, 목표) 로 키잉된 검사는 들어올 때의 출발 상태로 찾는다."""
        project_id = self.company.create_project("설계까지")
        for to_state in (state.DISCOVERY, state.VALIDATION, state.PRODUCT_READY,
                         state.DESIGNING, state.DESIGN_READY):
            self.advance(project_id, to_state)
        result = gates.revalidate(self.conn, project_id)
        self.assertEqual(result.from_state, state.DESIGNING)
        self.assertIn((state.DESIGNING, state.DESIGN_READY), gates.QUALITY)
        self.assertTrue(result.ok, result.reasons)

    # ----------------------------------------- 이력도 규칙도 없는 상태

    def test_the_entry_state_is_the_last_one_not_the_first(self):
        """같은 상태로 여러 번 들어왔으면 **마지막** 진입이 지금의 출발 상태다.

        `PRODUCT_READY` 는 처음에는 `VALIDATION` 에서 들어오고, 그 뒤 제품
        주기를 돌 때마다 `ITERATING` 에서 다시 들어온다. 첫 진입을 고르면
        재평가는 이미 지나간 맥락으로 판정한다 - 그때와 지금은 (출발, 목표)
        키가 달라서 걸리는 검사도 달라진다.
        """
        cycle = (state.RELEASE_READY, state.LAUNCHED, state.MEASURING,
                 state.ITERATING, state.PRODUCT_READY)
        again = (state.DESIGNING, state.DESIGN_READY, state.BUILDING,
                 state.BUILD_READY) + cycle
        for to_state in cycle + again:      # 두 주기를 돈다
            self.advance(self.project_id, to_state)

        entries = [row["from_state"]
                   for row in self.company.history(self.project_id)
                   if row["to_state"] == state.PRODUCT_READY]
        self.assertEqual(
            entries,
            [state.VALIDATION, state.ITERATING, state.ITERATING])

        # 첫 진입(VALIDATION)이 아니라 마지막 진입(ITERATING)이어야 한다.
        self.assertEqual(
            gates._entered_from(self.conn, self.project_id,
                                state.PRODUCT_READY),
            state.ITERATING)
        result = gates.revalidate(self.conn, self.project_id)
        self.assertEqual(result.to_state, state.PRODUCT_READY)
        self.assertEqual(result.from_state, state.ITERATING)

    def test_a_brand_new_project_is_judged_without_history(self):
        """IDEA 는 들어온 출발 상태가 없다. 지어내지 않고 그냥 판정한다."""
        project_id = self.company.create_project("갓 만든 것")
        self.assertEqual(self.company.state_of(project_id), state.IDEA)
        result = gates.revalidate(self.conn, project_id)
        self.assertTrue(result.ok, result.reasons)
        self.assertEqual(result.to_state, state.IDEA)
        self.assertEqual(result.from_state, "?")

    def test_a_state_without_quality_or_freshness_keys_is_judged(self):
        """(출발, 목표) 로 키잉된 검사가 하나도 없는 상태도 판정은 된다.

        `BUILDING` 이 그런 자리다. `BUILD_READY` 는 더 이상 아니다 - 낡음이
        태어나는 자리라서 freshness 가 걸렸다.
        """
        project_id = self.company.create_project("만드는 중")
        for to_state in (state.DISCOVERY, state.VALIDATION, state.PRODUCT_READY,
                         state.DESIGNING, state.DESIGN_READY, state.BUILDING):
            self.advance(project_id, to_state)

        key = (state.DESIGN_READY, state.BUILDING)
        self.assertNotIn(key, gates.QUALITY)
        self.assertNotIn(key, gates.FRESHNESS)
        self.assertNotIn(key, gates.APPROVAL_REQUIRED)

        result = gates.revalidate(self.conn, project_id)
        self.assertTrue(result.ok, result.reasons)
        self.assertEqual(result.to_state, state.BUILDING)
        self.assertEqual(result.from_state, state.DESIGN_READY)

    def test_revalidate_on_a_missing_project_is_blocked(self):
        result = gates.revalidate(self.conn, 9999)
        self.assertFalse(result.ok)

    # -------------------------------------------- 규칙을 복제하지 않았는가

    def test_both_judgements_run_the_same_body(self):
        """규칙이 두 벌이면 두 판정은 언젠가 어긋난다. 한 벌인지 본다."""
        source = (ROOT / "company" / "gates.py").read_text(encoding="utf-8")
        tree = ast.parse(source)
        called = {}
        for node in tree.body:
            if isinstance(node, ast.FunctionDef) and node.name in (
                    "evaluate", "revalidate"):
                called[node.name] = {
                    sub.func.id for sub in ast.walk(node)
                    if isinstance(sub, ast.Call)
                    and isinstance(sub.func, ast.Name)
                }
        self.assertIn("_judge", called["evaluate"])
        self.assertIn("_judge", called["revalidate"])
        # 판정 표를 읽는 자리는 각각 한 곳뿐이다 (= _judge 안).
        for table in ("SUFFICIENCY.get(", "NON_EMPTY.get(", "QUALITY.get(",
                      "FRESHNESS.get(", "APPROVAL_REQUIRED.get("):
            self.assertEqual(source.count(table), 1, table)
        # 전이 허용 검사는 evaluate 에만 있다.
        self.assertIn("state.check", called_names(tree, "evaluate"))
        self.assertNotIn("state.check", called_names(tree, "revalidate"))
        self.assertNotIn("state.check", called_names(tree, "_judge"))


def called_names(tree: ast.Module, function: str) -> set[str]:
    """그 함수 본문이 부르는 이름들 (`a.b` 는 'a.b' 로)."""
    found: set[str] = set()
    for node in tree.body:
        if not (isinstance(node, ast.FunctionDef) and node.name == function):
            continue
        for sub in ast.walk(node):
            if isinstance(sub, ast.Call):
                found.add(ast.unparse(sub.func))
    return found


# ==================================== 라벨 옆에 재평가 결과가 보이는가

class ShowRevalidationTest(CompanyTestBase):
    """`show()` 는 라벨만 보여 주고 그 라벨이 아직 사실인지는 말하지 않았다."""

    def setUp(self) -> None:
        super().setUp()
        self.project_id = self.company.create_project("제품")
        for to_state in (state.DISCOVERY, state.VALIDATION, state.PRODUCT_READY,
                         state.DESIGNING, state.DESIGN_READY, state.BUILDING,
                         state.BUILD_READY, state.RELEASE_READY):
            self.advance(self.project_id, to_state)

    def test_a_satisfied_label_says_so(self):
        text = lifecycle.show(self.conn, self.project_id)
        self.assertIn(f"[{state.RELEASE_READY}]", text)
        self.assertIn("아직 만족한다", text)

    def test_a_stale_label_shows_what_went_wrong(self):
        """라벨은 그대로 두고, 어긋난 이유를 그 아래에 적는다."""
        stale_product = self.company.artifact(
            self.project_id, contracts.PRODUCT_SPEC)["artifact_id"]
        self.save(self.project_id, contracts.PRODUCT_SPEC, problem="개정판")
        current_product = self.company.artifact(
            self.project_id, contracts.PRODUCT_SPEC)["artifact_id"]

        text = lifecycle.show(self.conn, self.project_id)
        self.assertIn(f"[{state.RELEASE_READY}]", text)   # 라벨은 그대로다
        self.assertIn(stale_product, text)
        self.assertIn(current_product, text)
        self.assertNotIn("아직 만족한다", text)
        self.assertEqual(
            self.company.state_of(self.project_id), state.RELEASE_READY)

    def test_show_writes_nothing(self):
        before = (self.company.state_of(self.project_id),
                  len(self.company.gate_history(self.project_id)),
                  len(self.company.history(self.project_id)))
        lifecycle.show(self.conn, self.project_id)
        self.assertEqual(
            (self.company.state_of(self.project_id),
             len(self.company.gate_history(self.project_id)),
             len(self.company.history(self.project_id))),
            before)

    def test_the_note_is_a_single_line(self):
        """한 줄이다. 여러 줄이면 목록이 무너진다."""
        self.save(self.project_id, contracts.PRODUCT_SPEC, problem="개정판")
        lines = lifecycle.show(self.conn, self.project_id).splitlines()
        note = [line for line in lines if "라벨은" in line]
        self.assertEqual(len(note), 1)

    # ------------------------------- 경고와 안내가 서로 모순되지 않는가

    def advice(self) -> str:
        """`show()` 가 내놓은 '다음 할 일' 한 줄."""
        lines = [line for line in
                 lifecycle.show(self.conn, self.project_id).splitlines()
                 if line.strip().startswith("다음 할 일:")]
        self.assertEqual(len(lines), 1, lines)
        return lines[0]

    def test_a_satisfied_label_keeps_the_usual_next_action(self):
        """라벨이 아직 사실이면 예전과 같은 안내가 나온다."""
        self.assertEqual(
            self.advice().strip(),
            f"다음 할 일: {state.NEXT_ACTION[state.RELEASE_READY]}")

    def test_a_stale_label_is_not_told_to_carry_on(self):
        """경고 바로 아래에 '출시' 가 붙으면 그 화면은 스스로와 모순된다.

        대신 무엇을 해야 라벨이 다시 참이 되는지를 보여준다. 그 문구는 새로
        짓지 않고 판정이 돌려준 이유에 담긴 안내(freshness.REMEDY)를 쓴다 -
        두 곳에서 다른 말을 하면 언젠가 어긋난다.
        """
        self.save(self.project_id, contracts.PRODUCT_SPEC, problem="개정판")
        advice = self.advice()
        self.assertNotIn(state.NEXT_ACTION[state.RELEASE_READY], advice)
        self.assertIn(freshness.REMEDY, advice)
        self.assertIn(state.RELEASE_READY, advice)

    def test_the_next_action_table_itself_is_untouched(self):
        """표를 고쳐서 해결하지 않았다. 상태의 다음 할 일은 그대로다."""
        self.assertEqual(state.NEXT_ACTION[state.RELEASE_READY], "출시")


# ==================================== 보고서도 같은 사실을 말하는가

class RunReportRevalidationTest(CompanyTestBase):
    """`report()` 도 라벨을 찍는다. 맨 라벨만 찍으면 `show()` 와 다른 말을 한다."""

    def setUp(self) -> None:
        super().setUp()
        self.project_id = self.company.create_project("제품")
        for to_state in (state.DISCOVERY, state.VALIDATION, state.PRODUCT_READY,
                         state.DESIGNING, state.DESIGN_READY, state.BUILDING,
                         state.BUILD_READY, state.RELEASE_READY):
            self.advance(self.project_id, to_state)

    def state_line(self) -> str:
        lines = [line for line in
                 run_report.build(self.conn, self.project_id).report().splitlines()
                 if "현재 상태" in line]
        self.assertEqual(len(lines), 1, lines)
        return lines[0]

    def test_a_satisfied_label_adds_no_noise(self):
        """만족하면 조용하다 - 예전 보고서와 한 글자도 다르지 않다."""
        self.assertEqual(
            self.state_line(), f"  현재 상태 : {state.RELEASE_READY}")
        self.assertNotIn(labels.MARK, self.state_line())

    def test_a_stale_label_is_visible_in_the_report(self):
        stale_product = self.company.artifact(
            self.project_id, contracts.PRODUCT_SPEC)["artifact_id"]
        self.save(self.project_id, contracts.PRODUCT_SPEC, problem="개정판")
        current_product = self.company.artifact(
            self.project_id, contracts.PRODUCT_SPEC)["artifact_id"]

        line = self.state_line()
        self.assertIn(state.RELEASE_READY, line)   # 라벨은 그대로다
        self.assertIn(labels.MARK, line)
        self.assertIn(stale_product, line)
        self.assertIn(current_product, line)

    def test_building_the_report_still_writes_nothing(self):
        """관찰이 기록을 바꾸면 그것은 관찰이 아니다."""
        self.save(self.project_id, contracts.PRODUCT_SPEC, problem="개정판")
        tables = ("projects", "artifacts", "project_transitions",
                  "gate_results", "approvals", "department_runs")

        def counts() -> dict:
            return {table: self.conn.execute(
                f"SELECT COUNT(*) AS n FROM {table}").fetchone()["n"]
                for table in tables}

        before = counts()
        run_report.build(self.conn, self.project_id).report()
        self.assertEqual(counts(), before)
        self.assertEqual(
            self.company.state_of(self.project_id), state.RELEASE_READY)

    def test_the_module_still_has_no_writing_function(self):
        """읽기 전용은 이 모듈의 성질이다. 재평가를 붙여도 그대로여야 한다."""
        source = (ROOT / "company" / "run_report.py").read_text(encoding="utf-8")
        for writing in ("INSERT", "UPDATE", "DELETE", "commit(", "record_",
                        "save_artifact", "transition("):
            with self.subTest(writing=writing):
                self.assertNotIn(writing, source)


if __name__ == "__main__":
    unittest.main()
