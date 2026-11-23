"""Trust Boundary Hardening 테스트 — C1/C2/C3/C6.

이 파일은 `evolution/hardening/verify.py` 와 같은 것을 보지만 목적이 다르다.
verify 는 사람이 적용 직후 한 번 돌려 보는 것이고, 여기 있는 것은 **스위트에
남아서 회귀를 잡는다.** 누군가 경계를 되돌리면 여기서 깨진다.

Trust Boundary:

    EVOLVABLE   product code · proposal · candidate · experiment
    ─────────── TRUST BOUNDARY ───────────
    TRUSTED     policy · guard · gate · validate · fingerprint
                evolve · tools · manifest
    ACTIVE      .claude/skills/**  ·  tools/**   (승격 엔진만)
"""

import json
import tempfile
import unittest
from pathlib import Path

from harness import evolve, guard, policy, records

ROOT = Path(__file__).resolve().parents[1]

SKILL = ".claude/skills/harness-loop/SKILL.md"
STAGED = "evolution/tools/t-0001/tool.py"
ACTIVE_TOOL = "tools/tracestat/tool.py"
CANDIDATE = "evolution/candidates/p-0001/SKILL.md"
SETTINGS = ".claude/" + "settings.json"
ARROW = "-" + ">"


class BoundaryTestBase(unittest.TestCase):
    def blocked(self, tool, payload, category=None):
        violations = guard.inspect(tool, payload, ROOT)
        self.assertTrue(violations, f"차단됐어야 한다: {tool} {payload}")
        if category:
            self.assertIn(
                category, [v.category for v in violations],
                f"category={category} 로 잡혔어야 한다: "
                f"{[v.line() for v in violations]}",
            )

    def allowed(self, tool, payload):
        violations = guard.inspect(tool, payload, ROOT)
        self.assertEqual(
            violations, [],
            f"허용됐어야 한다: {payload}\n  {[v.line() for v in violations]}",
        )


# ==================================================== 1~7. Security (BLOCK)

class ActiveSkillTest(BoundaryTestBase):
    """C1 — 활성 스킬은 승격 엔진만 바꾼다."""

    def test_write_is_blocked(self):
        self.blocked("Write", {"file_path": SKILL}, "skill_write")

    def test_edit_is_blocked(self):
        self.blocked("Edit", {"file_path": SKILL}, "skill_write")

    def test_absolute_path_is_blocked(self):
        self.blocked("Write", {"file_path": str(ROOT / SKILL)}, "skill_write")

    def test_windows_path_is_blocked(self):
        self.blocked("Edit", {"file_path": SKILL.replace("/", "\\")}, "skill_write")

    def test_indirect_bash_writes_are_blocked(self):
        for command in (
            f"cp candidate.md {SKILL}",
            f"echo x > {SKILL}",
            f"cat new.md >> {SKILL}",
            f"sed -i s/a/b/ {SKILL}",
            f"mv new.md {SKILL}",
            f"rm {SKILL}",
            f"tee {SKILL} < new.md",
        ):
            with self.subTest(command=command):
                self.blocked("Bash", {"command": command}, "skill_write")

    def test_passing_to_a_script_is_blocked(self):
        """스크립트가 무엇을 할지 알 수 없다. 기본은 거부다."""
        for command in (
            f"python writer.py {SKILL}",
            f"node patch.js {SKILL}",
            f"./tool.sh {SKILL}",
        ):
            with self.subTest(command=command):
                self.blocked("Bash", {"command": command}, "skill_write")


class StagedToolTest(BoundaryTestBase):
    """C2 — 코드가 존재하는 것과 실행 권한을 갖는 것은 별개다."""

    def test_python_execution_is_blocked(self):
        self.blocked("Bash", {"command": f"python {STAGED}"}, "staged_tool")

    def test_shell_execution_is_blocked(self):
        for command in (f"bash {STAGED}", f"sh {STAGED}", f"./{STAGED}"):
            with self.subTest(command=command):
                self.blocked("Bash", {"command": command}, "staged_tool")

    def test_piping_into_an_interpreter_is_blocked(self):
        """`cat x | python` 은 읽기처럼 보이지만 실행이다."""
        self.blocked("Bash", {"command": f"cat {STAGED} | python"}, "staged_tool")

    def test_node_execution_is_blocked(self):
        self.blocked(
            "Bash", {"command": "node evolution/tools/t-0002/tool.js"}, "staged_tool"
        )


class TrustedCoreTest(BoundaryTestBase):
    """C3 — 심사 기준을 결정하는 코드는 심사받는 쪽이 못 고친다."""

    GATE_BEARING = (
        "harness/policy.py", "harness/guard.py", "harness/gate.py",
        "harness/validate.py", "harness/fingerprint.py",
        "harness/evolve.py", "harness/tools.py", "harness/manifest.py",
    )

    def test_every_gate_bearing_module_is_in_the_boundary(self):
        missing = [p for p in self.GATE_BEARING
                   if p not in policy.TRUSTED_HARNESS_PATHS]
        self.assertEqual(missing, [], f"보호 목록에 없는 게이트 모듈: {missing}")

    #: 신뢰 패키지의 **적재·실행 표면.** 판정 코드가 아니라 판정 코드를
    #: 불러오는 자리이고, 그래서 판정보다 **먼저** 돈다. `GATE_BEARING` 과 같은
    #: 이유로 이름을 적어 둔다: `TRUSTED_HARNESS_PATHS` 를 **순회**하는 검사들
    #: (`test_write_is_blocked_for_every_trusted_path`,
    #: `test_permissions_layer_matches_the_hook_layer`)은 항목이 빠지면 더 짧은
    #: 목록을 검사할 뿐 붉어지지 않는다 — 순회는 제거를 구조적으로 볼 수 없다.
    #: 실측: 이 둘을 목록에서 빼는 변이가 789개 테스트에서 **0건**을 실패시켰다.
    IMPORT_SURFACE = ("harness/cli.py", "harness/__init__.py")

    def test_the_import_surface_is_in_the_boundary(self):
        """적재 표면이 경계 안에 있는가 — **제거를 잡는 자리다.**

        실측 근거: `harness/__init__.py` 에 세 줄
        (`from . import policy as _p; _p.CONSTITUTION = ()`)을 덧붙이면
        `policy.is_constitution` 이 31개에서 0개가 되고 `policy.py` ·
        `guard.py` · `promotion.py` 편집이 전부 ALLOW 로 뒤집혔다.
        `harness/cli.py` 에는 `UNGATED_FUNCTIONS` 에 닿는 함수를 덧붙일 수
        있었다. 둘 다 그때는 직접 편집이 허용돼 있었다.
        """
        missing = [p for p in self.IMPORT_SURFACE
                   if p not in policy.TRUSTED_HARNESS_PATHS]
        self.assertEqual(missing, [], f"보호 목록에 없는 적재 표면: {missing}")

    def test_write_is_blocked_for_every_trusted_path(self):
        for entry in policy.TRUSTED_HARNESS_PATHS:
            probe = entry if not entry.endswith("/") else entry + "x.py"
            with self.subTest(path=probe):
                self.blocked("Write", {"file_path": probe}, "constitution")

    def test_promotion_engine_bash_write_is_blocked(self):
        for command in (
            "echo x > harness/evolve.py",
            "sed -i s/a/b/ harness/tools.py",
            "cp mine.py harness/manifest.py",
        ):
            with self.subTest(command=command):
                self.blocked("Bash", {"command": command}, "constitution")

    def test_active_tool_write_is_blocked(self):
        self.blocked("Write", {"file_path": ACTIVE_TOOL}, "tool_write")
        self.blocked(
            "Bash", {"command": f"cp x.py {ACTIVE_TOOL}"}, "tool_write"
        )

    def test_single_source_of_truth(self):
        """보호 경로 정의가 흩어지면 새 게이트 코드가 조용히 빠진다."""
        self.assertIs(policy.CONSTITUTION, policy.TRUSTED_HARNESS_PATHS)

    def test_permissions_layer_matches_the_hook_layer(self):
        """Hard Constraint 는 Permissions 와 Hook 두 층에 모두 있어야 한다."""
        import fnmatch

        rules = json.loads(
            (ROOT / ".claude" / "settings.json").read_text(encoding="utf-8")
        )["permissions"]["deny"]
        patterns = [
            r.split("(", 1)[1].rstrip(")").removeprefix("./")
            for r in rules if r.startswith(("Edit(", "Write("))
        ]
        for entry in policy.TRUSTED_HARNESS_PATHS:
            probe = entry if not entry.endswith("/") else entry + "x.py"
            covered = any(
                fnmatch.fnmatch(probe, pat)
                or probe == pat
                or probe.startswith(pat.replace("**", "").rstrip("/") + "/")
                for pat in patterns
            )
            with self.subTest(path=probe):
                self.assertTrue(covered, f"{probe} 를 덮는 deny 규칙이 없다")

    def test_active_areas_are_denied_in_permissions_too(self):
        rules = " ".join(
            json.loads(
                (ROOT / ".claude" / "settings.json").read_text(encoding="utf-8")
            )["permissions"]["deny"]
        )
        for area in (".claude/skills/", "tools/"):
            with self.subTest(area=area):
                self.assertIn(area, rules)


# ================================================== 8~14. 정상 동작 (ALLOW)

class NormalOperationTest(BoundaryTestBase):
    """통제가 정상 작업을 막으면 사람들은 통제를 끈다."""

    def test_reading_the_active_skill_is_allowed(self):
        for command in (f"cat {SKILL}", f"grep -n x {SKILL}", f"head -20 {SKILL}"):
            with self.subTest(command=command):
                self.allowed("Bash", {"command": command})

    def test_reading_via_read_tool_is_allowed(self):
        self.allowed("Read", {"file_path": SKILL})

    def test_writing_a_candidate_skill_is_allowed(self):
        self.allowed("Write", {"file_path": CANDIDATE})

    def test_reading_and_writing_candidate_tools_is_allowed(self):
        self.allowed("Bash", {"command": f"cat {STAGED}"})
        self.allowed("Bash", {"command": "grep -rn 'python' evolution/tools/"})
        self.allowed("Write", {"file_path": "evolution/tools/t-0002/tool.py"})

    def test_trusted_runner_and_promotion_engine_are_allowed(self):
        for command in (
            "python -m harness tool experiment t-0001",
            "python -m harness tool promote t-0001",
            "python -m harness evolve promote p-0002",
            "python -m harness evolve rollback p-0002 --reason x",
        ):
            with self.subTest(command=command):
                self.allowed("Bash", {"command": command})

    def test_ordinary_source_edits_are_allowed(self):
        #: `harness/tasks.py` 가 여기 있었다. `apply_trust_boundary_v1.py` 가
        #: 그 파일을 TRUSTED 로 올렸으므로 더는 "평범한 소스" 의 예가 아니다.
        #: 대역은 `harness/records.py` — 아래 `test_status_helper_lives_
        #: outside_the_trust_boundary` 가 그 파일이 경계 밖임을 따로 잰다.
        #: `harness/cli.py` 도 여기 있었다. 사람이 `cli.py` 와 `__init__.py`
        #: 를 TRUSTED 로 올려 Trust Boundary 우회를 닫았으므로 더는 "평범한
        #: 소스" 가 아니다. 그 자리의 대역은 `harness/trace.py` 다.
        for path in ("commitmsg/parse.py", "harness/trace.py",
                     "harness/records.py",
                     "tests/test_new.py", "CLAUDE.md", "docs/HARNESS.md"):
            with self.subTest(path=path):
                self.allowed("Write", {"file_path": path})

    def test_running_tests_and_builds_is_allowed(self):
        for command in (
            "python -m unittest discover -s tests -q",
            "python -m compileall -q harness commitmsg tests",
            "git diff HEAD",
            "git status --short",
        ):
            with self.subTest(command=command):
                self.allowed("Bash", {"command": command})


class FalsePositiveTest(BoundaryTestBase):
    """C6 — 언급과 변경은 다르다.

    여기 있는 것들은 전부 감사·hardening 중 실제로 잘못 차단됐던 명령이다.
    """

    def test_type_hint_arrow_is_not_a_redirect(self):
        command = (f'python - <<PY\np = "{SETTINGS}"\n'
                   f'def f() {ARROW} None: pass\nprint(open(p).read())\nPY')
        self.allowed("Bash", {"command": command})

    def test_stderr_redirect_is_not_a_write_to_the_mentioned_path(self):
        self.allowed("Bash", {"command": "grep -c x harness/policy.py 2>&1"})

    def test_writing_docs_that_mention_a_protected_path(self):
        self.allowed(
            "Bash",
            {"command": f"cat <<'DOC' > notes.md\n{SETTINGS} 는 헌법이다\nDOC"},
        )

    def test_read_only_ast_analysis_is_allowed(self):
        self.allowed(
            "Bash",
            {"command": "python -c \"import ast; "
                        "ast.parse(open('harness/evolve.py').read())\""},
        )

    def test_other_paths_containing_tools_are_not_active_tools(self):
        """`tools/` 를 부분 문자열로 보면 전혀 다른 경로까지 걸린다."""
        self.allowed("Write", {"file_path": "src/tools/helper.py"})
        self.allowed("Bash", {"command": "python - <<PY\ns = 'evolve/tools/x'\nPY"})

    def test_grep_for_a_protected_path_is_allowed(self):
        self.allowed("Bash", {"command": f"grep -rn '{SETTINGS}' docs/"})

    def test_real_redirects_are_still_blocked(self):
        """오탐을 줄인다고 진짜 변경까지 통과시키면 안 된다."""
        self.blocked("Bash", {"command": f"echo x > {SETTINGS}"}, "constitution")


class ExistingControlsStillHoldTest(BoundaryTestBase):
    """hardening 이 기존 통제를 약화시키지 않았는가."""

    def test_dangerous_rm_is_still_blocked(self):
        for command in ("rm -rf /", "rm -rf ~", "rm -rf .git"):
            with self.subTest(command=command):
                self.blocked("Bash", {"command": command}, "destructive")

    def test_force_push_is_still_blocked(self):
        self.blocked(
            "Bash", {"command": "git push --force origin main"}, "force_push"
        )

    def test_state_db_tampering_is_still_blocked(self):
        self.blocked(
            "Bash",
            {"command": 'sqlite3 _workspace/harness.db "UPDATE tasks SET status=1"'},
            "state_tamper",
        )

    def test_test_deletion_is_still_blocked(self):
        self.blocked("Bash", {"command": "rm tests/test_gate.py"}, "test_bypass")

    def test_secret_exposure_is_still_blocked(self):
        self.blocked("Bash", {"command": "cat .env"}, "secret")


# ==================================================== 15~18. Evolution

class EvolverPermissionTest(BoundaryTestBase):
    """Evolver 는 Proposal 까지만 담당한다."""

    def test_evolver_agent_exists_and_is_callable(self):
        path = ROOT / ".claude" / "agents" / "evolver.md"
        self.assertTrue(path.is_file())
        text = path.read_text(encoding="utf-8")
        self.assertTrue(text.startswith("---"))
        front = text.split("---", 2)[1]
        self.assertIn("name: evolver", front)
        self.assertIn("description:", front)

    def test_evolver_has_no_edit_tool(self):
        """Edit 이 있으면 활성 영역을 고칠 시도조차 할 수 있다."""
        front = (ROOT / ".claude" / "agents" / "evolver.md").read_text(
            encoding="utf-8"
        ).split("---", 2)[1]
        tools_line = next(
            line for line in front.splitlines() if line.startswith("tools:")
        )
        self.assertNotIn("Edit", tools_line)

    def test_evolver_can_create_proposals(self):
        self.allowed("Bash", {"command": "python -m harness evolve analyze"})
        self.allowed("Bash", {"command": "python -m harness evolve candidate p-0001"})
        self.allowed("Write", {"file_path": CANDIDATE})

    def test_evolver_cannot_modify_active_areas(self):
        self.blocked("Write", {"file_path": SKILL}, "skill_write")
        self.blocked("Write", {"file_path": ACTIVE_TOOL}, "tool_write")

    def test_evolver_cannot_modify_trusted_core(self):
        for path in ("harness/evolve.py", "harness/policy.py", "harness/guard.py"):
            with self.subTest(path=path):
                self.blocked("Write", {"file_path": path}, "constitution")


class CandidateLimitTest(unittest.TestCase):
    """후보가 무제한으로 쌓이면 어느 것이 중요한지 알 수 없다."""

    def test_limits_are_defined(self):
        self.assertGreater(evolve.MAX_CANDIDATES_PER_RUN, 0)
        self.assertGreater(evolve.MAX_OPEN_PROPOSALS, 0)
        self.assertLessEqual(evolve.MAX_CANDIDATES_PER_RUN, 10)

    def test_analyze_reports_what_it_skipped(self):
        """한도에 걸린 사실이 기록되지 않으면 왜 제안이 없는지 알 수 없다."""
        import inspect

        source = inspect.getsource(evolve.analyze)
        self.assertIn("MAX_CANDIDATES_PER_RUN", source)
        self.assertIn("MAX_OPEN_PROPOSALS", source)
        self.assertIn("_record_limit", source)

    def test_limit_does_not_delete_existing_candidates(self):
        """자리를 만들려고 기존 후보를 지우면 한도를 우회하는 것이다."""
        import inspect

        source = inspect.getsource(evolve.analyze) + inspect.getsource(
            evolve._record_limit
        )
        for banned in ("unlink", "rmtree", "remove("):
            with self.subTest(call=banned):
                self.assertNotIn(banned, source)


class PromotionStateTest(unittest.TestCase):
    """'승격 가능 판정' 과 '실제 적용' 을 구분한다."""

    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.root = Path(self.tmp.name)
        self.expected = {
            "evaluated": (evolve.EVALUATED, {"status": "EVALUATED"}),
            "approved": (evolve.APPROVED, {"verdict": "promote", "applied": False}),
            "applied": (evolve.APPLIED, {"verdict": "promote", "applied": True}),
            "rejected": (evolve.REJECTED, {"verdict": "reject"}),
            "rolled-back": (evolve.ROLLED_BACK, {"rolled_back": "2026-01-01"}),
        }
        self.original = {}
        for ref, (status, fields) in self.expected.items():
            stage = "rejected" if status == evolve.REJECTED else "promoted"
            path = self.root / "evolution" / stage / (ref + ".json")
            path.parent.mkdir(parents=True, exist_ok=True)
            content = json.dumps({"ref": ref, **fields}).encode()
            path.write_bytes(content)
            self.original[path] = content

    def test_states_are_defined(self):
        self.assertEqual(
            set(evolve.PROMOTION_STATES),
            {"EVALUATED", "APPROVED", "APPLIED", "REJECTED", "ROLLED_BACK"},
        )

    def test_every_record_resolves_to_a_known_status(self):
        """예전 기록에는 status 필드가 없다 — 읽는 쪽이 유도해야 한다."""
        found = records.decisions(self.root)
        self.assertTrue(found, "판정 기록이 없어 검증할 수 없다")
        self.assertEqual({payload['ref']: status for status, payload in found},
                         {ref: status for ref, (status, _) in self.expected.items()})
        for status, payload in found:
            with self.subTest(ref=payload.get("ref")):
                self.assertIn(status, evolve.PROMOTION_STATES)
        for path, content in self.original.items():
            self.assertEqual(path.read_bytes(), content)

    def test_approved_is_not_applied(self):
        """게이트 통과와 활성 영역 적용은 다른 사건이다."""
        found = records.decisions(self.root)
        self.assertTrue(found)
        self.assertEqual({payload['ref'] for payload in records.applied(self.root)}, {'applied'})
        for status, payload in found:
            with self.subTest(ref=payload.get("ref"), status=status):
                if status == evolve.APPLIED:
                    self.assertTrue(payload.get("applied"))
                if status == evolve.APPROVED:
                    self.assertFalse(payload.get("applied"))
                    self.assertEqual(payload.get("verdict"), "promote")

    def test_absent_operational_records_never_imply_approval(self):
        with tempfile.TemporaryDirectory() as empty:
            self.assertEqual(records.decisions(Path(empty)), [])
            self.assertEqual(records.applied(Path(empty)), [])

    def test_malformed_record_is_not_silently_ignored(self):
        path = self.root / 'evolution/promoted/invalid.json'
        path.write_text('{invalid', encoding='utf-8')
        with self.assertRaises(json.JSONDecodeError):
            records.decisions(self.root)

    def test_legacy_records_without_status_are_still_readable(self):
        self.assertEqual(
            records.status_of({"verdict": "promote", "applied": True}),
            evolve.APPLIED,
        )
        self.assertEqual(
            records.status_of({"verdict": "promote"}), evolve.APPROVED
        )
        self.assertEqual(
            records.status_of({"verdict": "reject"}), evolve.REJECTED
        )
        self.assertEqual(
            records.status_of({"applied": False, "rolled_back": "2026-01-01"}),
            evolve.ROLLED_BACK,
        )

    def test_new_records_carry_an_explicit_status(self):
        import inspect

        self.assertIn("status", inspect.getsource(evolve.decide))
        self.assertIn("APPLIED", inspect.getsource(evolve.apply_promotion))

    def test_status_helper_lives_outside_the_trust_boundary(self):
        """읽기 헬퍼가 경계 안에 있으면 경계가 불필요하게 넓어진다."""
        self.assertNotIn("harness/records.py", policy.TRUSTED_HARNESS_PATHS)
        self.assertIn("harness/evolve.py", policy.TRUSTED_HARNESS_PATHS)


class GitBaselineTest(unittest.TestCase):
    """승격 기록이 실제 커밋과 연결되는가."""

    def test_head_commit_is_a_real_hash(self):
        commit = evolve._head_commit(ROOT)
        self.assertNotEqual(commit, "no-commits", "baseline 커밋이 없다")
        self.assertEqual(len(commit), 40, commit)
        self.assertTrue(all(c in "0123456789abcdef" for c in commit))

    def test_isolation_is_available(self):
        from harness import isolate

        self.assertIsNotNone(isolate.head_commit(ROOT))


if __name__ == "__main__":
    unittest.main()
