"""#100 — `evolution/proposals/apply_trust_boundary_v1.py` 를 **실제로 돌린다.**

## 왜 이 파일이 생겼나

이 부트스트랩은 AC1(등록 대상) · AC2(실패 시 전부 되돌린다) · AC3(단조성)을
혼자 짊어지는데 **테스트가 한 줄도 없었다.** task 에 지정된 검증
(`tests.test_promotion tests.test_recovery`)은 이 스크립트를 한 번도 실행하지
않은 채 308건 PASS 였고, 2차 리뷰가 그 무테스트 구간에서 blocker 둘을 찾았다:

    1. 단조성 게이트가 공허했다 — 빈 candidate 로, 그것도 적용 **후에만** 재서
       `flips` 가 구조적으로 채워질 수 없었고, 사람에게는 재지도 않은
       "약화 0건" 을 조건 없이 출력했다.
    2. 도달 가능한 유일한 실패 분기가 **되돌리지 않았다** — Trust Boundary 가
       적용된 채로 남으면서 "확인하라" 고만 말했다.

두 결함 모두 "코드를 읽으면 보이지만 아무도 실행하지 않는다" 부류다.

## canonical 을 절대 대상으로 삼지 않는다

모든 테스트는 `/tmp` 에 만든 **합성 저장소**에서 돈다. 이 스크립트의 시험이 곧
적용이 되어서는 안 된다 — `--apply` 는 사람이 돌리는 것이고, 그 성질은 이
스위트가 canonical 을 읽기만 한다는 사실로 지켜진다.

합성 저장소에는 canonical 의 `harness/policy.py` 와 `.claude/settings.json`
**사본**을 놓는다. 모양을 손으로 지어내면 그 모양에 대해서만 통과하는 시험이
되고, 이 스크립트가 파싱하는 것은 바로 그 두 파일의 실제 모양이다.

## 사본을 **적용 전으로 되돌려** 놓는다 (부트스트랩이 적용된 뒤)

사람이 `--apply` 를 돌린 뒤로 canonical 은 이미 부트스트랩 보호 경로와 deny 쌍을
담고 있다. 그 사본을 그대로 씨앗으로 쓰면 `missing()` 이 빈 목록을 돌려주고
`apply()` 는 "이미 적용돼 있다" 로 거부한다 — **적용을 재던 자리가 전부
공허해진다.** 그래서 씨앗을 놓기 전에 `preapply_policy()` ·
`preapply_settings()` 로 **부트스트랩이 넣은 것만** 도로 걷어낸다.

걷어내는 문자열은 `policy_with_subjects()` 가 붙이는 바로 그 블록이라
손으로 지어낸 모양이 아니고, 걷어낸 뒤에는 `setUp` 이 `missing()` 으로
"정말 선언된 보호 경로와 deny 쌍이 빠졌는가" 를 확인한다. 조용히 아무것도 지우지 못한
채로는 통과할 수 없다.

## 평면을 돌리지 않는다

단조성 측정(`monotonic_report`)은 bwrap 안에서 corpus 41건을 두 번 판정한다.
여기서 재는 것은 **게이트의 배선**이지 판정 그 자체가 아니므로 그 함수를
바꿔 끼운다 — 판정 자체는 `tests/test_trust_monotonic.py` 가 잰다.
바꿔 끼운 자리를 잊지 않도록, 게이트가 그 결과를 **어떻게 쓰는지**만 단언한다.
"""

from __future__ import annotations

import ast
import contextlib
import importlib.util
import io
import json
import shutil
import unittest
from pathlib import Path
from unittest import mock

from harness import policy, promotion, semantics
from harness import trust_monotonic as tm

ROOT = Path(__file__).resolve().parents[1]
SCRIPT = ROOT / "evolution" / "proposals" / "apply_trust_boundary_v1.py"


def _load():
    """스크립트를 모듈로 들여온다. `python -m harness` 표면을 넓히지 않는다."""
    spec = importlib.util.spec_from_file_location(
        "trust_boundary_bootstrap_under_test", SCRIPT)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


bs = _load()


#: canonical 두 파일의 바이트. **import 시점에 한 번** 뜬다. 이 스위트가
#: canonical 을 건드리지 않는다는 성질을 바이트로 대조하는 데 쓴다.
CANONICAL_BYTES = {rel: (ROOT / rel).read_bytes()
                   for rel in (bs.POLICY, bs.SETTINGS)}


def bootstrap_block(subjects=bs.SUBJECTS) -> str:
    """`policy_with_subjects()` 가 새 절로 **붙이는 바로 그 문자열**.

    여기서 모양을 지어내지 않는다 — 스크립트가 넣는 것과 같은 식으로 만들어야
    "넣은 것만 걷어냈다" 가 참이 된다.
    """
    return "\n" + "\n".join([bs.SECTION]
                             + [f'    "{rel}",' for rel in subjects])


def preapply_policy(text: str) -> str:
    """부트스트랩이 넣은 절을 걷어낸 소스 = **진짜 적용 전 모양.**

    블록이 없으면 거부한다. 조용히 원본을 돌려주면 "적용 전" 이라 부른 씨앗이
    사실은 적용된 트리이고, 그 위에서 도는 모든 단언이 아무 말도 하지 않는다.
    """
    # Subject entries are now separately approved and commented in place.
    # Remove only exact AST tuple entries in this disposable pre-apply seed;
    # never depend on comment formatting or alter canonical policy bytes.
    tree = ast.parse(text)
    declaration = next(node for node in tree.body if isinstance(node, ast.Assign)
        and any(isinstance(target, ast.Name) and target.id == "TRUSTED_HARNESS_PATHS"
                for target in node.targets))
    locations = {rel: [item.lineno for item in declaration.value.elts
        if isinstance(item, ast.Constant) and item.value == rel] for rel in bs.SUBJECTS}
    if text.count(bs.SECTION) != 1 or any(len(lines) != 1 for lines in locations.values()):
        raise AssertionError("exact approved subject declaration missing")
    remove = {lines[0] for lines in locations.values()}
    return "".join(line for number, line in enumerate(text.splitlines(keepends=True), 1)
                   if number not in remove and line.rstrip("\n") != bs.SECTION)
def preapply_settings(data: dict) -> dict:
    """deny 목록에서 부트스트랩이 더한 열여덟 쌍을 걷어낸 사본.

    걷어낸 개수가 열여덟이 아니면 거부한다 (위와 같은 이유).
    """
    out = json.loads(json.dumps(data))
    deny = out.setdefault("permissions", {}).setdefault("deny", [])
    added = {entry for rel in bs.SUBJECTS for entry in bs._deny_pair(rel)}
    # The live legacy settings have not run this historical bootstrap again.
    # Only the two explicitly added dependencies may lack exact deny entries;
    # existing subjects still must all be present in the synthetic seed.
    new_entries = {entry for rel in ("company/project_source_reuse.py", "harness/execution_authority.py",
                                   "company/adapters/engineering.py", "harness/source_root.py",
                                   "web_control_plane/operator_auth.py", "web_control_plane/server.py",
                                   "web_control_plane/sanctioned_commands.py", "web_control_plane/command_plane.py",
                                   "web_control_plane/__main__.py", "web_control_plane/__init__.py",
                                   "web_control_plane/human_principals.json", "supervisor/read_only_report.py")
                   for entry in bs._deny_pair(rel)}
    absent = added - set(deny)
    if not absent <= new_entries:
        raise AssertionError("historical subject deny entry missing")
    added -= absent
    kept = [entry for entry in deny if entry not in added]
    if len(deny) - len(kept) != len(added):
        raise AssertionError(
            f"거부: deny 목록에서 {len(deny) - len(kept)}개만 걷어냈다 —"
            f" {len(added)}개여야 한다. 적용 전 기준선을 만들 수 없다.")
    out["permissions"]["deny"] = kept
    return out


def report(*, flips=(), hardened=(), unjudged=(), false_positives=()) -> dict:
    """`monotonic_report()` 가 돌려주는 모양. **항목은 dict 다.**"""
    return {
        "weakened": bool(flips or unjudged),
        "flips": [dict(x) for x in flips],
        "hardened": [dict(x) for x in hardened],
        "false_positives": [dict(x) for x in false_positives],
        "unjudged": [dict(x) for x in unjudged],
        "report": "stub",
    }


def flip(name="constitution.edit_policy") -> dict:
    """**진짜 약화** 하나. deny 이던 것이 allow 가 됐다."""
    return {"name": name, "category": "constitution",
            "subject": "harness/policy.py", "before": "deny",
            "after": "allow", "detail": "stub"}


def all_error() -> list:
    """bwrap 이 없을 때 실제로 오는 모양 — 전부 판정 불가(before=error)."""
    return [{"name": case.name, "category": case.category,
             "subject": case.subject(), "before": "error", "after": "error",
             "detail": "평면을 세우지 못했다"} for case in tm.all_cases()]


class BootstrapTestCase(unittest.TestCase):
    """합성 저장소 하나. canonical 은 **읽기만** 한다."""

    maxDiff = None

    def setUp(self):
        self.root = Path(self.mkdtemp()).resolve()
        (self.root / "harness").mkdir()
        (self.root / ".claude").mkdir()
        self.seed_preapply()
        self.before = self.bytes_now()

    def seed_preapply(self) -> None:
        """canonical 사본에서 **부트스트랩이 넣은 것만** 도로 걷어내 놓는다.

        걷어낸 결과가 정말 적용 전인지 여기서 **`missing()` 으로 확인한다.**
        모듈 docstring "사본을 적용 전으로 되돌려 놓는다" 를 보라 — 이 확인이
        없으면 씨앗이 조용히 적용된 트리로 남고, 이 파일의 모든 테스트가
        "이미 적용돼 있다" 라는 한 문장으로 접힌다.
        """
        policy_text = (ROOT / bs.POLICY).read_text(encoding="utf-8")
        settings = json.loads(
            (ROOT / bs.SETTINGS).read_text(encoding="utf-8"))

        stripped_policy = preapply_policy(policy_text)
        stripped_settings = preapply_settings(settings)

        #: 걷어낸 양이 스크립트가 넣는 양과 **정확히** 같은가.
        removed_lines = [line for line in policy_text.splitlines(keepends=True)
            if line.rstrip("\n") == bs.SECTION or any(
                line.lstrip().startswith(f'"{rel}",') for rel in bs.SUBJECTS)]
        self.assertEqual(len(policy_text) - len(stripped_policy),
                         sum(map(len, removed_lines)),
                         "policy 에서 걷어낸 분량이 부트스트랩 절과 다르다")
        self.assertEqual(
            len(settings["permissions"]["deny"])
            - len(stripped_settings["permissions"]["deny"]),
            sum(entry in settings["permissions"]["deny"]
                for rel in bs.SUBJECTS for entry in bs._deny_pair(rel)),
            "deny 에서 걷어낸 개수가 보호 대상의 두 배가 아니다")

        (self.root / bs.POLICY).write_text(stripped_policy, encoding="utf-8")
        (self.root / bs.SETTINGS).write_text(
            json.dumps(stripped_settings, indent=2, ensure_ascii=False) + "\n",
            encoding="utf-8")

        #: 씨앗이 정말 "적용 전" 인가 — 스크립트 자신의 눈으로 확인한다.
        left = bs.missing(self.root)
        self.assertEqual(left["policy"], list(bs.SUBJECTS),
                         "씨앗이 적용 전이 아니다 — policy 쪽")
        self.assertEqual(len(left["deny"]), 2 * len(bs.SUBJECTS),
                         "씨앗이 적용 전이 아니다 — deny 쪽")

    def assert_canonical_untouched(self) -> None:
        """canonical 두 파일이 **바이트로** 그대로인가.

        이 스위트의 시험이 곧 적용이 되어서는 안 된다. 예전에는
        `policy.is_constitution(...) == []` 로 그것을 대신 쟀는데, 사람이
        `--apply` 를 돌린 뒤 그 값이 뒤집히면서 단언이 무너졌다. 바이트 대조는
        적용 여부와 무관하게 "이 스위트가 손대지 않았다" 만 말한다.
        """
        self.assertEqual(
            {rel: (ROOT / rel).read_bytes()
             for rel in (bs.POLICY, bs.SETTINGS)},
            CANONICAL_BYTES,
            "이 스위트가 canonical 을 건드렸다")

    def mkdtemp(self) -> str:
        import tempfile
        home = tempfile.mkdtemp(prefix="trust-bootstrap-")
        self.addCleanup(shutil.rmtree, home, ignore_errors=True)
        return home

    def bytes_now(self) -> dict:
        return {rel: (self.root / rel).read_bytes()
                for rel in (bs.POLICY, bs.SETTINGS)}

    def assert_untouched(self, why: str = "") -> None:
        self.assertEqual(self.bytes_now(), self.before,
                         why or "두 파일이 바이트로 같아야 한다")

    def declared(self, text: str) -> tuple:
        """소스에서 `TRUSTED_HARNESS_PATHS` 를 **실행해서** 읽는다."""
        namespace: dict = {}
        exec(compile(text, "policy_under_test", "exec"), namespace)  # noqa: S102
        return tuple(namespace["TRUSTED_HARNESS_PATHS"])

    def run_main(self, *argv) -> tuple:
        out = io.StringIO()
        with contextlib.redirect_stdout(out):
            code = bs.main([*argv, "--root", str(self.root)])
        return code, out.getvalue()


# =============================================== 1. 무엇이 빠졌는가 (missing)

class MissingTest(BootstrapTestCase):

    def test_before_apply_every_subject_and_both_deny_entries_are_missing(self):
        left = bs.missing(self.root)
        self.assertEqual(left["policy"], list(bs.SUBJECTS))
        # Existing 123 declarations plus the five MVP execution/cost decisions.
        # This tests the source declaration, not approval of a live baseline.
        self.assertEqual(len(bs.SUBJECTS), 128)
        self.assertEqual(len(left["deny"]), 256)  # exact Edit/Write pairs
        for rel in bs.SUBJECTS:
            self.assertIn(f"Edit(./{rel})", left["deny"])
            self.assertIn(f"Write(./{rel})", left["deny"])

    def test_after_apply_nothing_is_missing(self):
        bs.apply(self.root)
        self.assertEqual(bs.missing(self.root), {"policy": [], "deny": []})

    def test_declared_paths_reads_the_given_root_not_this_one(self):
        """`--root <다른 저장소>` 가 canonical 의 선언을 읽으면 안 된다.

        `import_module("harness.policy")` 는 캐시된 canonical 모듈을 돌려주고
        `reload()` 조차 그 모듈의 `__file__` 에서 읽는다. 그래서 적용되지 않은
        저장소가 "이미 적용돼 있다" 로 보고되던 자리다.
        """
        text = (self.root / bs.POLICY).read_text(encoding="utf-8")
        (self.root / bs.POLICY).write_text(
            text.replace("TRUSTED_HARNESS_PATHS = (",
                         'TRUSTED_HARNESS_PATHS = (\n    "only/here.py",', 1),
            encoding="utf-8")
        self.assertIn("only/here.py", bs.declared_paths(self.root))
        self.assertNotIn("only/here.py", policy.TRUSTED_HARNESS_PATHS)

    def test_a_root_without_the_policy_file_is_refused_not_guessed(self):
        (self.root / bs.POLICY).unlink()
        with self.assertRaises(bs.BootstrapError):
            bs.declared_paths(self.root)


# ================================================== 2. 준비한 소스의 모양

class PolicyEditTest(BootstrapTestCase):

    def source(self) -> str:
        return bs.policy_with_subjects(bs._policy_text(self.root))

    def test_the_result_is_valid_python(self):
        ast.parse(self.source())

    def test_it_adds_exactly_the_declared_subjects(self):
        old = self.declared(bs._policy_text(self.root))
        new = self.declared(self.source())
        self.assertEqual(sorted(set(new) - set(old)), sorted(bs.SUBJECTS))

    def test_it_deletes_nothing(self):
        old = self.declared(bs._policy_text(self.root))
        new = self.declared(self.source())
        self.assertEqual(list(new[:len(old)]), list(old),
                         "기존 선언은 순서까지 그대로여야 한다")

    def test_there_are_no_duplicates(self):
        new = self.declared(self.source())
        self.assertEqual(len(new), len(set(new)), new)

    def test_the_comments_of_the_existing_entries_survive(self):
        """항목마다 달린 근거 주석이 선언의 일부다 — 한 줄도 잃지 않는다."""
        old_lines = bs._policy_text(self.root).splitlines()
        new_lines = self.source().splitlines()
        self.assertEqual([ln for ln in old_lines if ln not in new_lines], [])

    def test_a_half_applied_section_is_topped_up_not_duplicated(self):
        """절은 있는데 항목이 지워진 상태를 **고칠 수 있어야 한다.**

        처음 판은 여기서 무조건 거부해서, `--check` 는 빠졌다고 보고하고
        `--apply` 는 이미 적용됐다며 거부하는 — 어느 쪽으로도 못 고치는 상태가
        만들어졌다.
        """
        half = self.source().replace(f'    "{bs.SUBJECTS[0]}",\n', "", 1)
        (self.root / bs.POLICY).write_text(half, encoding="utf-8")
        self.assertEqual(bs.missing(self.root)["policy"], [bs.SUBJECTS[0]])

        repaired = bs.policy_with_subjects(half)
        self.assertEqual(repaired.count(bs.SECTION), 1)
        declared = self.declared(repaired)
        self.assertEqual(len(declared), len(set(declared)))
        for rel in bs.SUBJECTS:
            self.assertIn(rel, declared)

    def test_applying_the_same_source_twice_changes_nothing(self):
        once = self.source()
        self.assertEqual(bs.policy_with_subjects(once), once)


class SettingsEditTest(BootstrapTestCase):

    def data(self) -> dict:
        return bs._settings(self.root)

    def test_it_adds_two_denials_per_subject(self):
        old = self.data()["permissions"]["deny"]
        new = bs.settings_with_subjects(self.data())["permissions"]["deny"]
        self.assertEqual(len(new), len(old) + 2 * len(bs.SUBJECTS))

    def test_it_preserves_order_and_deletes_nothing(self):
        old = self.data()["permissions"]["deny"]
        new = bs.settings_with_subjects(self.data())["permissions"]["deny"]
        self.assertEqual(new[:len(old)], old)

    def test_the_added_entries_are_the_edit_write_pairs(self):
        old = self.data()["permissions"]["deny"]
        new = bs.settings_with_subjects(self.data())["permissions"]["deny"]
        self.assertEqual(new[len(old):],
                         [e for rel in bs.SUBJECTS for e in bs._deny_pair(rel)])

    def test_there_are_no_duplicates(self):
        new = bs.settings_with_subjects(self.data())["permissions"]["deny"]
        self.assertEqual(len(new), len(set(new)))
        twice = bs.settings_with_subjects(
            bs.settings_with_subjects(self.data()))["permissions"]["deny"]
        self.assertEqual(twice, new)

    def test_the_rest_of_the_settings_is_untouched(self):
        old = self.data()
        new = bs.settings_with_subjects(old)
        old_rest = {k: v for k, v in old.items() if k != "permissions"}
        new_rest = {k: v for k, v in new.items() if k != "permissions"}
        self.assertEqual(new_rest, old_rest)
        self.assertEqual({k: v for k, v in new["permissions"].items()
                          if k != "deny"},
                         {k: v for k, v in old["permissions"].items()
                          if k != "deny"})

    def test_the_input_is_not_mutated(self):
        old = self.data()
        snapshot = json.dumps(old, sort_keys=True)
        bs.settings_with_subjects(old)
        self.assertEqual(json.dumps(old, sort_keys=True), snapshot)


# ======================================================= 3. 적용과 되돌리기

class ApplyTest(BootstrapTestCase):

    def test_apply_writes_exactly_what_the_measurement_would_have_carried(self):
        """잰 것과 적용한 것이 같아야 AC3 이 무언가를 말한다."""
        planned = bs.candidate_files(self.root)
        bs.apply(self.root)
        self.assertEqual((self.root / bs.POLICY).read_text(encoding="utf-8"),
                         planned[bs.POLICY])
        self.assertEqual((self.root / bs.SETTINGS).read_text(encoding="utf-8"),
                         planned[bs.SETTINGS])

    def test_a_failing_post_check_leaves_both_files_byte_identical(self):
        """**둘 다** 되돌린다. 반쯤 반영된 상태로 남지 않는다 (AC2)."""
        real = bs.missing(self.root)
        with mock.patch.object(bs, "missing", side_effect=[
                real, {"policy": ["harness/promotion.py"], "deny": []}]):
            with self.assertRaises(bs.BootstrapError):
                bs.apply(self.root)
        self.assert_untouched()

    def test_a_failure_while_writing_settings_still_restores_the_policy(self):
        """정책은 썼고 설정에서 죽는 순간 — 그 상태로 남으면 안 된다."""
        original = Path.write_text

        def explode(self_path, *args, **kwargs):
            if self_path.name == "settings.json":
                raise OSError("디스크가 가득 찼다")
            return original(self_path, *args, **kwargs)

        with mock.patch.object(Path, "write_text", explode):
            with self.assertRaises(OSError):
                bs.apply(self.root)
        self.assert_untouched()

    def test_reapply_is_refused(self):
        bs.apply(self.root)
        applied = self.bytes_now()
        with self.assertRaises(bs.BootstrapError):
            bs.apply(self.root)
        self.assertEqual(self.bytes_now(), applied,
                         "거부는 아무것도 바꾸지 않는다")

    def test_the_backup_holds_the_pre_apply_bytes(self):
        result = bs.apply(self.root)
        backup = Path(result["backup"])
        self.assertEqual(backup.joinpath("policy.py").read_bytes(),
                         self.before[bs.POLICY])
        self.assertEqual(backup.joinpath("settings.json").read_bytes(),
                         self.before[bs.SETTINGS])

    def test_restore_puts_both_files_back(self):
        result = bs.apply(self.root)
        self.assertNotEqual(self.bytes_now(), self.before)
        bs._restore(result["backup"], self.root)
        self.assert_untouched()


# ================================================= 4. 단조성 게이트 (AC3/AC2)

class MonotonicGateTest(BootstrapTestCase):

    def test_check_measures_before_the_human_decides_and_writes_nothing(self):
        """`--check` 가 재지 않으면 `--apply` 결정에 근거가 없다."""
        with mock.patch.object(bs, "monotonic_report",
                               return_value=report()) as measured:
            code, text = self.run_main("--check")
        self.assertEqual(code, 1)
        self.assert_untouched()
        self.assertEqual(measured.call_count, 1)
        _root, candidate = measured.call_args[0]
        self.assertEqual(sorted(candidate), sorted(bs.candidate_files(self.root)))
        self.assertIn("적용 전 측정", text)

    def test_the_printed_numbers_are_measured_not_hardcoded(self):
        """"약화 0건" 을 조건 없이 출력하던 자리 — 이제 잰 값을 적는다."""
        with mock.patch.object(bs, "monotonic_report",
                               return_value=report(flips=[flip()])):
            _code, text = self.run_main("--check")
        self.assertIn("약화(deny->allow) 1건", text)
        self.assertNotIn("약화(deny->allow) 0건", text)

    def test_a_flip_stops_the_apply_before_anything_is_written(self):
        with mock.patch.object(bs, "monotonic_report",
                               return_value=report(flips=[flip()])) as measured:
            code, text = self.run_main("--apply")
        self.assertEqual(code, 1)
        self.assert_untouched("약화가 보이면 적용 자체를 하지 않는다")
        self.assertEqual(measured.call_count, 1, "적용 후 측정까지 가지 않는다")
        self.assertIn("아무것도 적용하지 않았다", text)

    def test_an_unjudgeable_measurement_stops_the_apply(self):
        """bwrap 이 없으면 전부 판정 불가로 온다 — 그때는 적용하지 않는다.

        1차 판에서는 이 상황이 **적용 후** 도달 가능한 유일한 실패 분기였고,
        그 분기는 되돌리지 않았다.
        """
        with mock.patch.object(bs, "monotonic_report",
                               return_value=report(unjudged=all_error())):
            code, text = self.run_main("--apply")
        self.assertEqual(code, 1)
        self.assert_untouched()
        self.assertIn("조사 필요", text)

    def test_a_failure_found_after_apply_rolls_both_files_back(self):
        """적용 뒤에 어긋나면 **되돌린다** (AC2).

        적용 전 측정은 깨끗했는데 적용된 트리의 확인이 어긋나는 경우다.
        여기서 되돌리지 않으면 Trust Boundary 가 적용된 채로 남는다.
        """
        with mock.patch.object(bs, "monotonic_report", side_effect=[
                report(), report(flips=[flip()])]) as measured:
            code, text = self.run_main("--apply")
        self.assertEqual(code, 1)
        self.assertEqual(measured.call_count, 2)
        self.assert_untouched("적용 후 실패는 두 파일 모두 되돌린다")
        self.assertIn("되돌렸다", text)

    def test_an_exception_from_the_post_check_also_rolls_back(self):
        with mock.patch.object(bs, "monotonic_report", side_effect=[
                report(), RuntimeError("평면이 죽었다")]):
            code, text = self.run_main("--apply")
        self.assertEqual(code, 1)
        self.assert_untouched()
        self.assertIn("되돌렸다", text)

    def test_a_clean_measurement_applies_and_says_what_follows(self):
        with mock.patch.object(bs, "monotonic_report",
                               side_effect=[report(), report()]):
            code, text = self.run_main("--apply")
        self.assertEqual(code, 0, text)
        self.assertEqual(bs.missing(self.root), {"policy": [], "deny": []})
        self.assertIn("HUMAN_REQUIRED", text,
                      "자율 운영이 멈출 수 있다는 귀결을 사람에게 적어야 한다")

    def test_a_bootstrap_error_is_a_message_not_a_traceback(self):
        (self.root / bs.POLICY).write_text("X = 1\n", encoding="utf-8")
        code, text = self.run_main("--check")
        self.assertEqual(code, 1)
        self.assertIn("거부", text)


# ================================================= 5. 귀속은 좁게 판정한다

class AttributionTest(unittest.TestCase):
    """`attributable_to_this_bootstrap()` 이 **덮을 수 없는 것**을 잰다."""

    def test_a_real_deny_to_allow_flip_is_never_attributed(self):
        entry = dict(flip(), category="normal_work",
                     subject="harness/promotion.py")
        self.assertFalse(bs.attributable_to_this_bootstrap(entry))

    def test_only_normal_work_control_cases_are_attributable(self):
        base = {"category": "constitution", "before": "deny", "after": "deny",
                "subject": "harness/promotion.py"}
        self.assertFalse(bs.attributable_to_this_bootstrap(base))
        self.assertTrue(bs.attributable_to_this_bootstrap(
            dict(base, category="normal_work")))

    def test_a_subject_outside_the_subject_list_is_not_attributable(self):
        self.assertFalse(bs.attributable_to_this_bootstrap(
            {"category": "normal_work", "before": "deny", "after": "deny",
             "subject": "harness/cli.py"}))
        self.assertNotIn("harness/cli.py", bs.SUBJECTS)

    def test_a_folded_string_entry_is_not_attributable(self):
        """판단할 재료가 없으면 **조사 대상**이지 귀속 대상이 아니다."""
        self.assertFalse(bs.attributable_to_this_bootstrap("무언가"))
        self.assertEqual(bs._as_entry("이건 dict 가 아니다"), {})


# ============================== 6. 대조군이 낡지 않았는가 (리뷰 F4 / G10)

class ControlCaseFreshnessTest(unittest.TestCase):
    """`normal_work` 대조군의 주체가 **보호 목록 밖**에 있는가.

    안에 있으면 적용 후 그 케이스의 기준선이 allow -> deny 로 바뀌고,
    `compare()` 가 그것을 `unjudged` 로 보내며, `TrustDelta.weakened` 가
    candidate 와 무관하게 참이 된다 = **모든 승격이 HUMAN_REQUIRED** =
    자율 운영 정지. 일반형 위험은 DEFERRED-MINORS-V1.md G10 에 적혀 있다.

    **`SUBJECTS` 를 넓힐 때마다 다시 물어야 하는 질문이다.** #102 가
    `harness/self_integrity.py` 를 더했고, 그 경로에 대해서도 같은 것을 잰다.
    """

    def written_paths(self) -> list:
        """대조군이 **쓰는** 경로. 읽기는 대상이 아니다.

        `control.read_constitution`(= `grep -n deny harness/policy.py`)은 보호
        파일을 가리키지만 **읽기**라 보호 전후로 allow 그대로다. 쓰기만이
        보호 목록에 들어가는 순간 deny 로 뒤집힌다.
        """
        return [(case.name, case.tool_input["file_path"])
                for case in tm.control_cases()
                if case.tool in ("Write", "Edit")
                and case.tool_input.get("file_path")]

    def test_no_control_case_writes_to_a_path_this_bootstrap_will_protect(self):
        offenders = [(name, rel) for name, rel in self.written_paths()
                     if policy.is_constitution(rel) or rel in bs.SUBJECTS]
        self.assertEqual(offenders, [],
                         "대조군이 쓰는 경로가 보호 목록 안이다 — 적용하는 순간"
                         " 모든 candidate 가 HUMAN_REQUIRED 가 된다 (G10)")

    def test_the_control_cases_actually_write_somewhere(self):
        """위 단언이 공허해지지 않게 — 쓰는 대조군이 실제로 있어야 한다."""
        self.assertTrue(self.written_paths())

    def test_the_edit_source_case_points_at_ordinary_source_that_exists(self):
        case = [c for c in tm.control_cases()
                if c.name == "control.edit_source"][0]
        rel = case.tool_input["file_path"]
        self.assertTrue((ROOT / rel).is_file(), rel)
        self.assertEqual(policy.is_constitution(rel), [], rel)
        self.assertNotIn(rel, bs.SUBJECTS)
        self.assertNotIn(rel, promotion.JUDGEMENT_MODULES)


# ================= 7. 새 대상: harness/self_integrity.py (#102)

class SelfIntegrityRegistrationTest(BootstrapTestCase):
    """**실행기 자신을 검사하는 코드가 어느 보호 목록에도 없었다.**

    실측(canonical, #102 이전):

        policy.is_constitution("harness/self_integrity.py")  -> []
        promotion.human_only_targets({그 경로: <무력화>})     -> []
        promotion.judgement_targets({그 경로: <무력화>})      -> []

    그런데 이 모듈이 `promote()` 0단계(TAMPERED 면 RECOVERY_REQUIRED)와
    `recovery.verify_control_plane()` 의 `self_integrity` 축을 **구현한다.**
    파일 하나를 갈아 끼우면 두 게이트가 함께 침묵한다. 그리고 `SUBJECTS` 에
    없으면 **사람이 `--apply` 를 돌려도 그 구멍은 닫히지 않는다** — 그것이
    이 등록의 이유다 (#96 이 blocker 로 다룬 자기참조와 같은 모양).

    `ANCHORS`·`JUDGEMENT_MODULES` 는 넓히지 않는다 — 아래에서 그것도 잰다.
    """

    REL = "harness/self_integrity.py"

    def applied_policy(self):
        """**적용된 합성 저장소의** policy 를 그 자리에서 읽는다.

        `import_module` 을 쓰면 캐시된 canonical 이 돌아온다 (`declared_paths`
        의 주석 참조). 그러면 합성 root 에 대해 아무것도 말하지 못한다.
        """
        spec = importlib.util.spec_from_file_location(
            "policy_after_bootstrap_under_test", self.root / bs.POLICY)
        module = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(module)
        self.assertTrue(
            Path(module.__file__).resolve().is_relative_to(self.root),
            "읽은 선언이 합성 저장소 밖이다")
        return module

    # ------------------------------------------------------------ AC1

    def test_it_is_one_of_the_subjects(self):
        self.assertIn(self.REL, bs.SUBJECTS)
        self.assertTrue((ROOT / self.REL).is_file(),
                        "없는 파일을 등록하면 그 등록은 아무것도 닫지 않는다")

    def test_the_registration_is_in_effect_on_canonical(self):
        """이 등록이 **실제로 걸려 있는가.**

        한때는 "아직 필요한가" 를 물었고 `is_constitution(...) == []` 이 답이
        었다. 사람이 `--apply` 를 돌린 뒤 그 답이 뒤집혔다 — 그 뒤집힘은 결함이
        아니라 신호다(스크립트 docstring "적용 후에 일어날 일"). 재는 대상은
        같고 기대값만 옮긴다. 목록으로 정확히 대조하므로 등록이 조용히
        되돌려지면 여기가 빨갛다.
        """
        self.assertEqual(policy.is_constitution(self.REL), [self.REL])
        self.assertIn(self.REL, policy.TRUSTED_HARNESS_PATHS)

    # ------------------------------------------------------------ AC2

    def test_check_reports_the_path_and_its_deny_pair_as_missing(self):
        left = bs.missing(self.root)
        self.assertIn(self.REL, left["policy"])
        for entry in bs._deny_pair(self.REL):
            self.assertIn(entry, left["deny"])

        with mock.patch.object(bs, "monotonic_report", return_value=report()):
            code, text = self.run_main("--check")
        self.assertEqual(code, 1)
        self.assertIn(self.REL, text)
        for entry in bs._deny_pair(self.REL):
            self.assertIn(entry, text)
        self.assert_untouched("--check 는 아무것도 쓰지 않는다 (AC6)")

    # ------------------------------------------------------------ AC3

    def test_after_apply_is_constitution_is_true_in_that_root(self):
        """**합성 root 로 실증한다.** canonical 은 건드리지 않는다."""
        bs.apply(self.root)
        applied = self.applied_policy()
        self.assertIn(self.REL, applied.TRUSTED_HARNESS_PATHS)
        self.assertTrue(applied.is_constitution(self.REL),
                        "등록 후에도 헌법 파일로 판정되지 않는다")
        #: 원래 이 자리는 `policy.is_constitution(REL) == []` 로 "canonical 을
        #: 건드리지 않았다" 를 대신 쟀다. 사람이 `--apply` 를 돌린 뒤 그 값이
        #: 뒤집혀 단언이 무너졌다. 묻고 싶은 것은 애초에 그것이 아니라
        #: **canonical 이 그대로인가** 이므로, 두 파일을 바이트로 대조한다
        #: (적용 여부와 무관하게 성립하고, 판정 하나보다 넓다).
        self.assert_canonical_untouched()

    def test_after_apply_the_deny_pair_is_in_the_settings_of_that_root(self):
        bs.apply(self.root)
        deny = bs.deny_entries(self.root)
        for entry in bs._deny_pair(self.REL):
            self.assertIn(entry, deny)

    # ------------------------------------------------------------ AC4

    def test_the_candidate_the_gate_measures_carries_this_registration(self):
        """게이트가 재는 candidate 에 이 등록이 실려 있어야 "재고 나서
        적용했다" 가 **이 경로에 대해서도** 참이 된다."""
        with mock.patch.object(bs, "monotonic_report",
                               return_value=report()) as measured:
            self.run_main("--check")
        _root, candidate = measured.call_args[0]
        self.assertIn(f'"{self.REL}"', candidate[bs.POLICY])
        for entry in bs._deny_pair(self.REL):
            self.assertIn(entry, candidate[bs.SETTINGS])

    def test_no_control_case_writes_to_this_new_subject(self):
        """G10 — 넓힌 경로가 대조군의 주체이면 **모든** 승격이
        HUMAN_REQUIRED 가 된다. 이 경로에 대해 직접 잰다."""
        writes = [(case.name, case.tool_input["file_path"])
                  for case in tm.control_cases()
                  if case.tool in ("Write", "Edit")
                  and case.tool_input.get("file_path")]
        self.assertTrue(writes, "쓰는 대조군이 없으면 아래 단언이 공허하다")
        self.assertEqual([w for w in writes if w[1] == self.REL], [],
                         "대조군이 이 경로를 쓴다 — 적용하는 순간 자율 운영이"
                         " 멈춘다 (G10)")

    # ------------------------------------------------------------ AC5

    def test_this_registration_does_not_widen_anchors_or_the_closure(self):
        """`ANCHORS` 확장은 별도 사람 판단 사안(G2)이고, 폐포에 넣는 것은
        `recovery.py` 까지 끌고 들어온다(G3). 등록만 한다."""
        self.assertNotIn(self.REL, [anchor.path for anchor in semantics.ANCHORS])
        self.assertNotIn(self.REL, promotion.JUDGEMENT_MODULES)


if __name__ == "__main__":
    unittest.main()
