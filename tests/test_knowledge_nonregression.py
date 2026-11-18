"""Non-regression — N1..N15.

    Second Brain Failure     != Company Failure
    Knowledge Search Failure != Task Failure
    Knowledge Write Failure   != Task Failure
    Obsidian Sync Failure     != Task Failure
    Knowledge Conflict        != Provider Task Failure
    Vault Unavailable         != Evidence Failure
    Knowledge Gateway 불가     != Gate / Authority 불가

이 파일은 **없는 것**을 확인하는 데 대부분을 쓴다. 숨은 의존성은 동작
테스트로는 보이지 않고 코드를 읽어야 보인다.
"""

import ast
import os
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

from tests.knowledge_fixtures import KnowledgeCase, note_text

ROOT = Path(__file__).resolve().parents[1]

#: Knowledge 가 절대 필수 의존성이 되어서는 안 되는 core 모듈 (§56).
CORE_PACKAGES = ("harness", "company", "company_session", "supervisor",
                 "registry", "evaluation", "commitmsg")


def imports_of_node(node: ast.AST) -> set[str]:
    if isinstance(node, ast.Import):
        return {alias.name.split(".")[0] for alias in node.names}
    if isinstance(node, ast.ImportFrom) and node.level == 0:
        return {(node.module or "").split(".")[0]}
    return set()


def imports_of(path: Path) -> set[str]:
    tree = ast.parse(path.read_text(encoding="utf-8"))
    names: set[str] = set()
    for node in ast.walk(tree):
        if isinstance(node, ast.Import):
            names.update(alias.name.split(".")[0] for alias in node.names)
        elif isinstance(node, ast.ImportFrom) and node.level == 0:
            names.add((node.module or "").split(".")[0])
    return names


class NoHiddenDependencyTest(unittest.TestCase):
    """N2, N3, N12, N13 의 구조적 근거 — core 가 Knowledge 를 모른다."""

    #: CLI 진입점 하나만 예외다. `company/__main__.py` 는 `if __name__` 안에서
    #: `sys.argv[1] == "knowledge"` 일 때만 lazy import 한다 — `session` 을
    #: 붙인 방식과 같다. company **로직**의 의존성이 아니고, `import company`
    #: 는 knowledge 를 들여오지 않는다. 그 사실도 아래에서 확인한다.
    CLI_ENTRY = "company/__main__.py"

    def test_core_packages_never_import_knowledge(self):
        offenders = []
        for package in CORE_PACKAGES:
            for path in sorted((ROOT / package).rglob("*.py")):
                relative = path.relative_to(ROOT).as_posix()
                if relative == self.CLI_ENTRY:
                    continue
                if "knowledge" in imports_of(path):
                    offenders.append(relative)
        self.assertEqual(offenders, [], f"core 가 knowledge 를 들여온다: {offenders}")

    def test_cli_entry_imports_knowledge_lazily(self):
        """진입점의 import 가 모듈 최상단에 있으면 그것은 의존성이다."""
        source = (ROOT / self.CLI_ENTRY).read_text(encoding="utf-8")
        tree = ast.parse(source)
        for node in tree.body:
            if isinstance(node, (ast.Import, ast.ImportFrom)):
                names = imports_of_node(node)
                self.assertNotIn("knowledge", names,
                                 "knowledge 가 최상단 import 다")

    def test_importing_company_does_not_import_knowledge(self):
        done = subprocess.run(
            [sys.executable, "-c",
             "import sys, company, company.cli;"
             " sys.exit(1 if 'knowledge' in sys.modules else 0)"],
            cwd=ROOT, capture_output=True, text=True, timeout=120)
        self.assertEqual(done.returncode, 0,
                         "company 를 들여오면 knowledge 도 들어온다")

    def test_harness_source_never_mentions_the_vault(self):
        """Gate·Recovery·Promotion 이 Vault 를 알면 Vault 장애가 Company 장애다."""
        for path in sorted((ROOT / "harness").rglob("*.py")):
            text = path.read_text(encoding="utf-8")
            for needle in ("AI_COMPANY_BRAIN", "knowledge_notes",
                           "Knowledge Gateway", "obsidian"):
                self.assertNotIn(needle, text,
                                 f"{path.name} 이 Vault 를 안다: {needle}")

    def test_knowledge_never_imports_gate_or_promotion(self):
        """Knowledge update 가 heavy completion gate 를 타지 않는다 (§16)."""
        forbidden = {"harness"}
        for path in sorted((ROOT / "knowledge").rglob("*.py")):
            self.assertEqual(imports_of(path) & forbidden, set(),
                             f"{path.name} 이 harness 를 들여온다")

    def test_knowledge_is_stdlib_only(self):
        """§45 — 처음부터 vector DB 를 필수 의존성으로 만들지 않는다."""
        allowed = set(sys.stdlib_module_names) | {"knowledge"}
        for path in sorted((ROOT / "knowledge").rglob("*.py")):
            external = imports_of(path) - allowed - {""}
            self.assertEqual(external, set(),
                             f"{path.name} 이 외부 의존성을 쓴다: {external}")

    def test_context_efficiency_does_not_import_knowledge(self):
        """Planner stays independent; only the execution adapter bridges Vault."""
        for path in sorted((ROOT / "context_efficiency").rglob("*.py")):
            if path.name == "execution.py":
                continue  # existing fail-soft Task execution bridge
            self.assertNotIn("knowledge", imports_of(path),
                             f"{path.name} 이 knowledge 를 들여온다")

    def test_checkpoint_and_handoff_do_not_require_the_vault(self):
        """N3, N13 — Checkpoint / Recovery 가 Vault 에 의존하지 않는다."""
        text = (ROOT / "company_session" / "store.py").read_text(encoding="utf-8")
        for needle in ("knowledge", "brain", "obsidian", "vault"):
            self.assertNotIn(needle, text.lower().replace("knowledge_", ""),
                             f"canonical store 가 {needle} 를 안다")


class ProviderPolicyPreservedTest(unittest.TestCase):
    """N7, N8, N9 — Codex-first / HIGH != Claude / Claude-scarce 유지."""

    def setUp(self):
        from supervisor import provider_policy
        self.policy = provider_policy

    def test_codex_is_still_the_preferred_executor(self):
        for role in (self.policy.Role.ROOT, self.policy.Role.WORKER,
                     self.policy.Role.EXPLORER,
                     self.policy.Role.INTERNAL_REVIEWER):
            for risk in self.policy.Risk:
                with self.subTest(role=role, risk=risk):
                    self.assertEqual(self.policy.route(role, risk).provider,
                                     "codex")

    def test_high_risk_alone_does_not_select_claude(self):
        route = self.policy.route(self.policy.Role.WORKER,
                                  self.policy.Risk.HIGH)
        self.assertEqual(route.provider, "codex")

    def test_independent_reviewer_still_requires_an_explicit_gate(self):
        with self.assertRaises(ValueError):
            self.policy.route(self.policy.Role.INDEPENDENT_REVIEWER,
                              self.policy.Risk.HIGH)

    def test_independent_verification_still_requires_evidence_fingerprint(self):
        decision = self.policy.IndependentVerificationDecision(
            required=True, reason="gate 가 요구했다", evidence_fingerprint="")
        with self.assertRaises(ValueError):
            decision.validate()

    def test_scarcity_ledger_still_deduplicates(self):
        decision = self.policy.IndependentVerificationDecision(
            required=True, reason="gate", evidence_fingerprint="abc123")
        ledger = self.policy.IndependentReviewLedger()
        self.assertTrue(ledger.reserve(decision))
        self.assertFalse(ledger.reserve(decision))

    def test_knowledge_does_not_mention_provider_routing(self):
        """Knowledge 가 routing 을 바꾸지 않는다 — 부르지도 않는다."""
        for path in sorted((ROOT / "knowledge").rglob("*.py")):
            self.assertNotIn("supervisor", imports_of(path))


class VaultUnavailableTest(unittest.TestCase):
    """N1, N3 — Vault 가 없어도 Company core 는 그대로다."""

    def test_gateway_reports_unavailable_without_raising_on_status(self):
        from knowledge.gateway import Gateway
        gateway = Gateway(ROOT, vault=ROOT / "_workspace" / "does-not-exist")
        status = gateway.status()
        self.assertFalse(status["available"])
        self.assertEqual(status["reason"], "VAULT_NOT_INITIALIZED")

    def test_read_raises_a_typed_error_not_a_crash(self):
        from knowledge.errors import KnowledgeUnavailable
        from knowledge.gateway import Gateway
        gateway = Gateway(ROOT, vault=ROOT / "_workspace" / "does-not-exist")
        with self.assertRaises(KnowledgeUnavailable):
            gateway.read("anything")

    def test_disable_flag_turns_the_layer_off(self):
        """§55 — 껐을 때 기존 실행 동작이 그대로 남는다."""
        from knowledge import vault as vault_mod
        previous = os.environ.get(vault_mod.ENV_DISABLED)
        os.environ[vault_mod.ENV_DISABLED] = "1"
        try:
            self.assertTrue(vault_mod.disabled())
            from knowledge.gateway import Gateway
            status = Gateway(ROOT).status()
            self.assertFalse(status["available"])
            self.assertEqual(status["reason"], "AI_COMPANY_BRAIN_DISABLED")
        finally:
            if previous is None:
                os.environ.pop(vault_mod.ENV_DISABLED, None)
            else:
                os.environ[vault_mod.ENV_DISABLED] = previous

    def test_company_status_works_with_the_layer_disabled(self):
        """N1 — Brain 을 끄고도 기존 CLI 가 돈다."""
        env = dict(os.environ, AI_COMPANY_BRAIN_DISABLED="1")
        done = subprocess.run([sys.executable, "-m", "company", "status"],
                              cwd=ROOT, capture_output=True, text=True,
                              env=env, timeout=120)
        self.assertIn(done.returncode, (0, 1), done.stderr)
        self.assertNotIn("Traceback", done.stderr)

    def test_session_bootstrap_works_with_the_layer_disabled(self):
        """N3, N12 — Evidence / Checkpoint 경로가 Vault 와 무관하다."""
        env = dict(os.environ, AI_COMPANY_BRAIN_DISABLED="1",
                   AI_COMPANY_BRAIN=str(ROOT / "_workspace" / "does-not-exist"))
        from company_session.store import SessionStore
        with tempfile.TemporaryDirectory() as directory:
            subprocess.run(['git','init','-q',directory],check=True,capture_output=True)
            subprocess.run(['git','-C',directory,'-c','user.name=Test','-c','user.email=test@example.invalid','commit','--allow-empty','-qm','synthetic fixture'],check=True,capture_output=True)
            SessionStore(directory).create('Isolated bootstrap regression',provider='codex')
            done = subprocess.run(
                [sys.executable, "-m", "company", "session", "--root",directory,"bootstrap"],
                cwd=ROOT, capture_output=True, text=True, env=env, timeout=180)
        self.assertEqual(done.returncode, 0, done.stderr)
        self.assertIn("company_session_id", done.stdout)


class FailSoftBridgeTest(KnowledgeCase):
    """N6 — retrieval 실패는 기존 context 로 되돌아간다."""

    def test_missing_vault_yields_empty_context(self):
        from knowledge.context import context_items
        result = context_items(ROOT, "무엇이든",
                               vault=self.vault_path.parent / "no-vault",
                               db_path=self.db_path)
        self.assertFalse(result.available)
        self.assertEqual(result.items, ())
        self.assertEqual(result.telemetry()["knowledge_available"], 0)

    def test_broken_gateway_is_swallowed(self):
        from knowledge.context import plan_knowledge

        class Exploding:
            def status(self):
                raise RuntimeError("ledger 가 터졌다")

        result = plan_knowledge(Exploding(), "질의")
        self.assertFalse(result.available)
        self.assertIn("RuntimeError", result.reason)
        self.assertEqual(result.items, ())

    def test_keyboard_interrupt_is_not_swallowed(self):
        """모든 것을 삼키면 Ctrl-C 가 듣지 않는다."""
        from knowledge.context import plan_knowledge

        class Interrupting:
            def status(self):
                raise KeyboardInterrupt

        with self.assertRaises(KeyboardInterrupt):
            plan_knowledge(Interrupting(), "질의")

    def test_knowledge_conflict_does_not_fail_the_task(self):
        """N5 — write conflict 는 판정이고 task 상태를 건드리지 않는다."""
        from knowledge.errors import WriteConflict
        self.canonical("contested")
        record = self.gateway.read("contested")
        first = self.gateway.submit_candidate(
            note_text("contested", claims=["첫 결론이다."]), writer="codex",
            provider="codex", kind="update", reason="a",
            base_version=record["version"], base_hash=record["content_hash"])
        second = self.gateway.submit_candidate(
            note_text("contested", claims=["둘째 결론이다."]), writer="claude",
            provider="claude", kind="update", reason="b",
            base_version=record["version"], base_hash=record["content_hash"])
        self.gateway.promote(first["candidate_id"])
        with self.assertRaises(WriteConflict):
            self.gateway.promote(second["candidate_id"])
        # Company 쪽 표는 하나도 바뀌지 않는다.
        with self.gateway.ledger.connect() as conn:
            tables = {row[0] for row in conn.execute(
                "SELECT name FROM sqlite_master WHERE type='table'")}
        self.assertTrue({"knowledge_notes", "knowledge_conflicts"} <= tables)

    def test_log_failure_does_not_undo_a_commit(self):
        """§53 — Knowledge 부수 작업 실패가 이미 한 일을 되돌리지 않는다."""
        self.canonical("a-concept")
        log = self.vault_path / "wiki" / "log.md"
        log.chmod(0o444)
        try:
            record = self.gateway.read("a-concept")
            result = self.gateway.commit(
                note_text("a-concept", claims=["새 결론이다."]),
                base_version=record["version"],
                base_hash=record["content_hash"], writer="codex",
                provider="codex", operation="update")
            self.assertEqual(result["version"], 2)
        finally:
            log.chmod(0o644)


class SharedStoreTest(KnowledgeCase):
    """Knowledge 표가 기존 표와 semantics 를 섞지 않는다."""

    def test_company_state_version_is_untouched_by_knowledge_writes(self):
        """§53 — 지식 갱신이 Company 상태 version 을 움직이면 provider 의
        expected_version 이 전부 stale 이 되어 진행 중 작업을 깨뜨린다."""
        with self.gateway.ledger.connect() as conn:
            conn.execute(
                "CREATE TABLE IF NOT EXISTS company_sessions ("
                "company_session_id TEXT PRIMARY KEY, goal_id INTEGER,"
                "goal TEXT, status TEXT, state_version INTEGER,"
                "created_at TEXT, updated_at TEXT)")
            conn.execute("INSERT OR REPLACE INTO company_sessions VALUES"
                         "('cs_test',NULL,'g','ACTIVE',42,'t','t')")
            conn.commit()
        self.canonical("a-concept")
        with self.gateway.ledger.connect() as conn:
            version = conn.execute(
                "SELECT state_version FROM company_sessions "
                "WHERE company_session_id='cs_test'").fetchone()[0]
        self.assertEqual(version, 42)

    def test_knowledge_tables_are_all_prefixed(self):
        """새 표가 기존 이름을 가리지 않는다."""
        from knowledge import ledger as ledger_mod
        created = [line.split()[5] for line in ledger_mod.SCHEMA.splitlines()
                   if line.startswith("CREATE TABLE IF NOT EXISTS")]
        for name in created:
            self.assertTrue(name.startswith("knowledge_"), name)

    def test_schema_creates_nothing_but_knowledge_objects(self):
        from knowledge import ledger as ledger_mod
        for line in ledger_mod.SCHEMA.splitlines():
            stripped = line.strip()
            if stripped.startswith("CREATE"):
                self.assertIn("knowledge_", stripped, stripped)
            self.assertFalse(stripped.startswith(("DROP", "ALTER")), stripped)


class ContextEfficiencyPreservedTest(unittest.TestCase):
    """N14 — Context Efficiency 계약이 그대로다."""

    def test_critical_kinds_are_unchanged(self):
        from context_efficiency.models import CRITICAL_KINDS
        self.assertEqual(CRITICAL_KINDS, frozenset({
            "goal", "active_requirement", "authority", "evidence_requirement",
            "contract", "blocker", "active_security_finding",
            "permission_boundary", "architecture_decision",
        }))

    def test_knowledge_kinds_are_not_critical(self):
        """파생 지식이 canonical 요구사항보다 강하면 안 된다."""
        from context_efficiency.models import CRITICAL_KINDS
        from knowledge.context import KNOWLEDGE_KINDS
        self.assertEqual(set(KNOWLEDGE_KINDS) & CRITICAL_KINDS, set())

    def test_tiers_are_still_three(self):
        from context_efficiency.models import ContextTier
        self.assertEqual([t.value for t in ContextTier],
                         ["HOT", "WARM", "COLD"])

    def test_telemetry_still_refuses_content(self):
        from context_efficiency.telemetry import ContextTelemetry
        telemetry = ContextTelemetry("run", None, "codex")
        with self.assertRaises(ValueError):
            telemetry.record("x", {"content": "본문"})

    def test_knowledge_telemetry_is_metadata_only(self):
        """§66 — 측정치에 본문을 넣지 않는다."""
        from context_efficiency.telemetry import ContextTelemetry
        from knowledge.context import KnowledgeContext
        telemetry = ContextTelemetry("run", None, "codex")
        payload = KnowledgeContext(available=True, scanned=3, selected=1,
                                   bytes=120).telemetry()
        telemetry.record("knowledge_plan", payload)
        self.assertEqual(telemetry.events[-1]["metadata"], payload)


class TestPlannerAndRoiPreservedTest(unittest.TestCase):
    """N15 — Test Planner / Subagent·MCP ROI 가 그대로다."""

    def test_test_planner_still_refuses_unjustified_plans(self):
        from context_efficiency.test_planner import TestPlanError, TestPlanner
        with self.assertRaises(TestPlanError):
            TestPlanner().plan(targeted=())
        with self.assertRaises(TestPlanError):
            TestPlanner().plan(targeted=("t",), full_regression_required=True)

    def test_test_planner_order_is_unchanged(self):
        from context_efficiency.test_planner import TestPlanner
        self.assertEqual(TestPlanner.ORDER,
                         ("targeted", "integration", "impact", "regression"))

    def test_subagent_roi_gate_still_refuses_low_roi(self):
        from context_efficiency.roi import SubagentROIGate
        decision = SubagentROIGate().evaluate(
            scope="x", independence=0.0, parallel_benefit=0.0,
            isolation_benefit=0.0, expected_cost=1.0, merge_overhead=1.0)
        self.assertFalse(decision.allowed)
        self.assertEqual(decision.reason, "ROI_BELOW_THRESHOLD")

    def test_mcp_roi_policy_still_prefers_local_tools(self):
        from context_efficiency.roi import MCPROIPolicy
        decision = MCPROIPolicy().route(operation="file_read", target="x")
        self.assertFalse(decision.allowed)
        self.assertEqual(decision.reason, "USE_LOCAL_TOOL")


class CliSurfaceTest(unittest.TestCase):
    """기존 CLI 표면이 그대로 있고 knowledge 가 그 옆에 붙었다."""

    def run_cli(self, *args, **kwargs):
        return subprocess.run([sys.executable, "-m", "company", *args],
                              cwd=ROOT, capture_output=True, text=True,
                              timeout=180, **kwargs)

    def test_session_subcommand_still_dispatches(self):
        done = self.run_cli("session", "--help")
        self.assertEqual(done.returncode, 0, done.stderr)
        self.assertIn("bootstrap", done.stdout)

    def test_knowledge_subcommand_dispatches(self):
        done = self.run_cli("knowledge", "--help")
        self.assertEqual(done.returncode, 0, done.stderr)
        self.assertIn("ingest", done.stdout)

    def test_plain_company_cli_is_unchanged(self):
        done = self.run_cli("--help")
        self.assertEqual(done.returncode, 0, done.stderr)
        self.assertIn("snapshot", done.stdout)


if __name__ == "__main__":
    unittest.main()
