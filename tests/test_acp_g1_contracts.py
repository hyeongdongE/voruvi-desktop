"""ACP-0021 — G1 이 선택 칸으로 실은 것을 계약에 등록하는 제안이 준비돼 있는가.

`tests/test_acp_ghost_unit.py` 와 같은 방식이다. 산출물이 저장소 안에 있고 지금
트리와 맞는지 보고, **적용하지는 않는다.**

그리고 하나 더 — 산출물이 있다는 것과 그것이 **무언가를 고친다**는 것은 다르다.
그래서 적용본을 임시로 만들어 계약이 실제로 오타를 잡는 것까지 본다. 조건부인
이유는 사람이 언제 적용할지 모르기 때문이다: **적용 전에도 적용 후에도 이 파일은
초록이어야 한다.**

canonical `company/contracts/` 는 읽기만 한다.
"""

from __future__ import annotations

import hashlib
import json
import shutil
import subprocess
import tempfile
import unittest
from pathlib import Path

from company import contracts
from company.contracts.claim import CLAIM
from company.contracts.product import SPEC as PRODUCT_SPEC
from harness import promotion

REPO_ROOT = Path(__file__).resolve().parent.parent
PROPOSALS = REPO_ROOT / "evolution" / "proposals"
DOC = PROPOSALS / "ACP-0021-g1-contracts.md"

CLAIM_FILE = "company/" + "contracts/claim.py"
PRODUCT_FILE = "company/" + "contracts/product.py"
REGISTRY_FILE = "company/" + "contracts/__init__.py"
CONSTRAINT_FILE = "company/" + "contracts/constraint.py"
RESEARCH_FILE = "company/" + "contracts/research_plan.py"

#: 실측 (2026-08-28). 적용되면 달라진다.
PRE_IMAGE = {
    CLAIM_FILE: ("b43ec02c761d1017fcf642053d15cff1"
                 "6be7cb0ef03e5926ac6757a01cbfe5d3"),
    PRODUCT_FILE: ("ba950600b888e021ac7e23db942a6918"
                   "e975990efb88f2098600cedfe096f1b5"),
    REGISTRY_FILE: ("af02515ae9f67f21ea60b9bb95412740"
                    "bf5839a89a4e997723c220c3f263d084"),
}

#: 적용 순서. 새 파일이 먼저이고 그것을 참조하는 쪽이 나중이다.
HUNKS = (
    "ACP-0021-hunk-A-claim-hypothesis-ref.diff",
    "ACP-0021-hunk-B-constraint-record.diff",
    "ACP-0021-hunk-C1-productspec-import.diff",
    "ACP-0021-hunk-C-productspec-lineage.diff",
    "ACP-0021-hunk-D-researchplan-contract.diff",
    "ACP-0021-hunk-E1-registry-import.diff",
    "ACP-0021-hunk-E2-registry-name.diff",
    "ACP-0021-hunk-E3-registry-all-types.diff",
    "ACP-0021-hunk-E4-registry-exports.diff",
    "ACP-0021-hunk-E5-registry-constraint-export.diff",
    "ACP-0021-hunk-F-contract-count.diff",
)

#: 적용 여부를 가르는 표식. 하나씩 적용할 수 있으므로 hunk 마다 따로 본다.
MARKERS = {
    "ACP-0021-hunk-A-claim-hypothesis-ref.diff":
        (CLAIM_FILE, 'Field("hypothesis_ref", str, required=False)'),
    "ACP-0021-hunk-C-productspec-lineage.diff":
        (PRODUCT_FILE, 'Field("source_artifacts", list, required=False)'),
    "ACP-0021-hunk-E3-registry-all-types.diff":
        (REGISTRY_FILE, "RESEARCH_PLAN,"),
}


def sha256_of(rel: str) -> str:
    return hashlib.sha256((REPO_ROOT / rel).read_bytes()).hexdigest()


def applied(rel: str, marker: str) -> bool:
    target = REPO_ROOT / rel
    if not target.is_file():
        return False
    return marker in target.read_text(encoding="utf-8")


def fully_applied() -> bool:
    return all(applied(rel, marker) for rel, marker in MARKERS.values())


class ProposalArtifactsTest(unittest.TestCase):
    """산출물이 있고, 지금 트리와 맞고, 실제로 적용 가능한가."""

    def text(self, path: Path) -> str:
        self.assertTrue(path.is_file(), f"산출물이 없다 — {path}")
        return path.read_text(encoding="utf-8")

    def test_the_document_and_every_hunk_exist(self) -> None:
        doc = self.text(DOC)
        for name in HUNKS:
            self.assertTrue((PROPOSALS / name).is_file(), f"{name} 이 없다")
            self.assertIn(name, doc, f"문서가 {name} 을 가리키지 않는다")

    def test_the_document_carries_the_standard_header(self) -> None:
        doc = self.text(DOC)
        for required in ("pre-image sha256", "## 적용", "## 재현", "분류"):
            self.assertIn(required, doc, f"머리에 {required!r} 가 없다")
        #: **상태 문구는 트리를 따라간다.** 무조건 "사람 결정 대기" 를 요구하면,
        #: 적용된 뒤에도 문서가 거짓을 유지해야 통과한다 — 시험이 기록을
        #: 낡은 채로 붙들어 두는 셈이다. 위 pre-image 검사가 이미 같은 방식으로
        #: 갈라져 있고, 여기서도 같게 한다.
        if fully_applied():
            self.assertIn("상태: 적용됨", doc,
                          "적용본인데 문서가 아직 미적용이라고 적고 있다")
            self.assertNotIn("상태: 사람 결정 대기", doc)
            return
        self.assertIn("상태: 사람 결정 대기", doc,
                      "미적용 트리인데 문서가 적용됐다고 적고 있다")
        self.assertNotIn("상태: 적용됨", doc)

    def test_the_pre_image_hashes_match_this_tree(self) -> None:
        for rel, recorded in PRE_IMAGE.items():
            with self.subTest(target=rel):
                if fully_applied():
                    self.assertNotEqual(
                        sha256_of(rel), recorded,
                        f"{rel} 이 적용본인데 pre-image 해시와 같다")
                    continue
                self.assertEqual(
                    sha256_of(rel), recorded,
                    f"{rel} 이 바뀌었는데 문서의 pre-image sha256 이 그대로다")
                self.assertIn(recorded, self.text(DOC),
                              "문서에 지금 해시가 없다")

    def test_every_hunk_applies_cleanly_in_order(self) -> None:
        """`git apply --check` 를 **순서대로** 실제로 돌린다.

        C1 은 B 뒤에, C 는 C1 뒤에만 적용된다. 순서를 검사하지 않으면
        "각각은 적용된다" 만 확인하고 실제 적용은 실패한다.
        """
        if fully_applied():
            self.skipTest("적용본이다 — 순서 검사는 미적용 트리의 것이다")
        with tempfile.TemporaryDirectory() as workspace:
            copy = Path(workspace) / "repo"
            shutil.copytree(
                REPO_ROOT, copy,
                ignore=shutil.ignore_patterns(".git", "node_modules",
                                              "__pycache__", "*.pyc",
                                              "_workspace"))
            subprocess.run(["git", "init", "-q"], cwd=copy, check=True,
                           capture_output=True)
            for name in HUNKS:
                done = subprocess.run(
                    ["git", "apply", f"evolution/proposals/{name}"],
                    cwd=copy, capture_output=True, text=True)
                self.assertEqual(done.returncode, 0,
                                 f"{name} 이 적용되지 않는다 — {done.stderr.strip()}")

    def test_the_document_names_every_measurement_it_stands_on(self) -> None:
        """근거가 없으면 제안이 아니라 의견이다."""
        doc = self.text(DOC)
        for fact in ("F-01", "F-02", "F-03", "invalidated", "PRODUCT_READY"):
            self.assertIn(fact, doc, f"실측 {fact!r} 가 문서에 없다")

    def test_the_document_explains_the_schema_version_decision(self) -> None:
        doc = self.text(DOC)
        self.assertIn("schema_version", doc)
        self.assertIn("required=False", doc,
                      "예전 기록이 왜 계약 위반이 되지 않는지가 없다")

    def test_the_proposal_is_not_applied_by_this_repository_itself(self) -> None:
        doc = self.text(DOC)
        self.assertIn("에이전트는 적용하지 않았다", doc)


class TheFieldsWorkDeclaredOrNotTest(unittest.TestCase):
    """**적용 전에도 적용 후에도 같은 payload 가 계약을 지킨다.**

    그것이 "지금 적용하지 않아도 동작한다" 는 이 제안의 근거다.
    """

    def test_a_claim_carrying_the_ref_satisfies_the_contract(self) -> None:
        record = contracts.claim("무엇", evidence=["관측"], source="출처",
                                 confidence=0.5)
        record["hypothesis_ref"] = "어느 가설"
        self.assertEqual(CLAIM.problems(record), [])

    def test_a_spec_carrying_lineage_and_constraints_satisfies_it(self) -> None:
        payload = {
            "artifact_id": "ProductSpec-000000000000", "project_id": 1,
            "schema_version": PRODUCT_SPEC.schema_version,
            "artifact_type": contracts.PRODUCT_SPEC,
            "created_at": "2026-08-28T00:00:00+00:00",
            "problem": "무엇", "scope": [], "acceptance_criteria": [],
            "non_goals": ["없다"],
            "source_artifacts": ["ValidationReport-000000000000"],
            "constraints": [{"constraint_id": "c-1", "statement": "무엇을 지킨다"}],
        }
        self.assertEqual(contracts.problems(payload), [])

    def test_an_old_spec_without_the_fields_still_satisfies_it(self) -> None:
        """칸이 **넓어지기만** 한다 — 예전 기록이 계약 위반이 되지 않는다."""
        payload = {
            "artifact_id": "ProductSpec-000000000001", "project_id": 1,
            "schema_version": PRODUCT_SPEC.schema_version,
            "artifact_type": contracts.PRODUCT_SPEC,
            "created_at": "2026-08-20T00:00:00+00:00",
            "problem": "무엇", "scope": [], "acceptance_criteria": [],
            "non_goals": ["없다"],
        }
        self.assertEqual(contracts.problems(payload), [])

    def test_what_the_declaration_adds_is_shape_checking(self) -> None:
        """선언 전에는 모양을 보지 않고, 선언 뒤에는 본다."""
        record = contracts.claim("무엇", evidence=["관측"], source="출처",
                                 confidence=0.5)
        record["hypothesis_ref"] = 123
        declared = [field.name for field in CLAIM.fields]
        if "hypothesis_ref" in declared:
            self.assertNotEqual(CLAIM.problems(record), [],
                                "선언됐는데 모양을 보지 않는다")
        else:
            self.assertEqual(CLAIM.problems(record), [],
                             "선언 전인데 모양을 본다 — 전제가 바뀌었다")


class TheContractIsUntouchedTest(unittest.TestCase):
    """저장소 자신은 제안을 적용하지 않았다."""

    def test_the_contract_files_are_unchanged(self) -> None:
        if fully_applied():
            self.skipTest("사람이 적용했다 — 그때는 해시가 달라지는 것이 맞다")
        for rel, recorded in PRE_IMAGE.items():
            with self.subTest(target=rel):
                self.assertEqual(sha256_of(rel), recorded)

    def test_the_new_files_do_not_exist_yet(self) -> None:
        if fully_applied():
            self.skipTest("적용본이다")
        for rel in (CONSTRAINT_FILE, RESEARCH_FILE):
            with self.subTest(target=rel):
                self.assertFalse((REPO_ROOT / rel).exists(),
                                 f"{rel} 이 이미 있다 — 적용된 것인가")


class TheAppliedTreeIsGreenTest(unittest.TestCase):
    """**적용본에서 계약이 실제로 오타를 잡는가.**

    "적용 가능하다" 와 "적용하면 무언가를 더 막는다" 는 다른 사실이다. 앞의 것만
    확인하면, 아무것도 하지 않는 제안도 통과한다.
    """

    def applied_copy(self) -> Path:
        workspace = tempfile.mkdtemp(prefix="acp0021-check-")
        self.addCleanup(shutil.rmtree, workspace, ignore_errors=True)
        copy = Path(workspace) / "repo"
        shutil.copytree(
            REPO_ROOT, copy,
            ignore=shutil.ignore_patterns(".git", "node_modules",
                                          "__pycache__", "*.pyc", "_workspace"))
        subprocess.run(["git", "init", "-q"], cwd=copy, check=True,
                       capture_output=True)
        for name in HUNKS:
            subprocess.run(["git", "apply", f"evolution/proposals/{name}"],
                           cwd=copy, check=True, capture_output=True)
        return copy

    def probe(self, copy: Path, body: str) -> str:
        script = copy / "probe_acp0021.py"
        script.write_text(
            "import sys, json\nsys.path.insert(0, '.')\n"
            "from company import contracts\n"
            "from company.contracts.claim import CLAIM\n" + body,
            encoding="utf-8")
        done = subprocess.run(["python", str(script.name)], cwd=copy,
                              capture_output=True, text=True)
        self.assertEqual(done.returncode, 0, done.stderr)
        return done.stdout.strip()

    def test_the_applied_tree_catches_a_malformed_ref(self) -> None:
        if fully_applied():
            self.skipTest("이미 적용본이다 — 다른 시험이 그 사실을 확인한다")
        copy = self.applied_copy()
        found = self.probe(copy, '''
record = contracts.claim("무엇", evidence=["관측"], source="출처", confidence=0.5)
record["hypothesis_ref"] = 123
print(json.dumps(CLAIM.problems(record), ensure_ascii=False))
''')
        self.assertNotEqual(json.loads(found), [],
                            "적용본인데 틀린 모양을 잡지 않는다")

    def test_the_applied_tree_registers_the_new_type(self) -> None:
        if fully_applied():
            self.skipTest("이미 적용본이다")
        copy = self.applied_copy()
        found = self.probe(copy, '''
print(json.dumps({"count": len(contracts.ALL_TYPES),
                  "has": "ResearchPlan" in contracts.ALL_TYPES},
                 ensure_ascii=False))
''')
        payload = json.loads(found)
        self.assertTrue(payload["has"], "ResearchPlan 이 ALL_TYPES 에 없다")
        self.assertEqual(payload["count"], len(contracts.ALL_TYPES) + 1)

    def test_the_applied_tree_grows_the_trust_root(self) -> None:
        """**적용하면 신뢰 뿌리가 51 -> 53 이 된다.**

        `company/contracts/` 는 `policy.TRUSTED_HARNESS_PATHS` 안이다. 새 파일
        둘이 그 안에 들어가므로 뿌리가 커지고, 그 수를 못박은 자리가 함께 낡는다.
        제안서 §적용하면 함께 움직이는 것이 이 사실을 적는다 — 여기서 그 숫자가
        진짜인지 확인한다. 문서만 있고 실측이 없으면 문서는 추측이다.
        """
        if fully_applied():
            self.skipTest("이미 적용본이다")
        here = len(promotion.trust_root_files(REPO_ROOT))
        self.assertEqual(here, 51, "미적용 트리의 뿌리 수가 51 이 아니다")
        copy = self.applied_copy()
        done = subprocess.run(
            ["python", "-c",
             "import pathlib, sys; sys.path.insert(0, '.')\n"
             "from harness import promotion\n"
             "print(len(promotion.trust_root_files(pathlib.Path('.'))))"],
            cwd=copy, capture_output=True, text=True)
        self.assertEqual(done.returncode, 0, done.stderr)
        self.assertEqual(int(done.stdout.strip()), here + 2,
                         "새 파일 둘이 뿌리에 들어가지 않았다면 이 제안의 전제가 틀렸다")

    def test_the_document_says_what_goes_stale(self) -> None:
        """숫자가 바뀌면 무엇이 낡는지 문서가 이름으로 말해야 한다.

        task #153 첫 판의 반려 사유였다 — 문서에 trust / ACP-0007 언급이 0건인데
        적용 절은 사람에게 전체 회귀를 시켰다. **회귀가 깨질 것을 알면서 시키는
        지시는 함정이다.**
        """
        doc = DOC.read_text(encoding="utf-8")
        for required in ("TRUSTED_HARNESS_PATHS",
                         "tests/test_recovery.py", "ACP-0007"):
            self.assertIn(required, doc, f"문서에 {required!r} 가 없다")
        #: **수를 맨 숫자로 찾지 않는다.** `"53"` 은 sha256 조각에도 들어 있어서
        #: 문서가 `51 -> 52` 라고 잘못 적어도 통과한다 (3차 리뷰 minor). 지금
        #: 트리에서 재는 수와 적용 뒤의 수를, 그 수가 서 있는 문장에 붙여서 본다.
        if fully_applied():
            #: **적용본에서 이 수를 다시 유도하지 않는다.** 문서가 적은 51 -> 53
            #: 은 *미적용 트리에 적용하면 무슨 일이 나는가* 라는 과거 측정이고,
            #: 적용본에서는 이미 53 이다. 여기서 live 값을 요구하면 문서에
            #: "53 -> 55" 를 쓰라고 조르게 된다 — 측정 기록을 현재 값으로
            #: 계속 고치게 만드는 결합이고, 그것이 바로 이 제안이 ACP-0007 에
            #: 대해 문제 삼는 결합이다. 같은 덫을 여기서 다시 놓지 않는다.
            self.assertRegex(doc, r"Trust Root 가 \d+ → \d+ 이 된다")
            return
        #: 미적용 트리에서만 수를 붙든다 — 제안이 말하는 "적용 전" 이 지금이다.
        here = len(promotion.trust_root_files(REPO_ROOT))
        self.assertRegex(doc, rf"Trust Root 가 {here} → {here + 2} 이 된다")
        self.assertRegex(doc, rf"`{here} -> {here + 2}`")

    def test_the_counting_test_is_raised_not_loosened(self) -> None:
        """**hunk F 는 세는 것을 그만두게 하지 않는다.**

        타입이 늘면 `len(ALL_TYPES)` 를 세는 시험이 깨진다. 고치는 방법은 둘이고
        하나는 함정이다 — 수를 올리거나(정직), 세지 않게 바꾸거나(그 시험이
        지키던 것을 버린다).

        2차 리뷰가 잡은 것이 정확히 그 함정이었다: 저장소에 `assertGreaterEqual`
        이 **제안 밖에서** 들어가 있었다. 여기서 그 방향을 못박는다.
        """
        diff = (PROPOSALS / "ACP-0021-hunk-F-contract-count.diff").read_text(
            encoding="utf-8")
        added = [line[1:].strip() for line in diff.splitlines()
                 if line.startswith("+") and not line.startswith("+++")]
        removed = [line[1:].strip() for line in diff.splitlines()
                   if line.startswith("-") and not line.startswith("---")]
        self.assertIn("self.assertEqual(len(contracts.ALL_TYPES), 9)", added)
        self.assertIn("self.assertEqual(len(contracts.ALL_TYPES), 8)", removed)
        #: 주석 안의 이름은 규칙이 아니다 — 그 hunk 의 주석이 바로 "이것을
        #: 쓰지 않는다" 고 적고 있다. 코드 줄만 본다.
        code = "\n".join(line.split("#", 1)[0] for line in added)
        for banned in ("assertGreaterEqual", "assertGreater", "assertLess",
                       "hasattr", "skipTest"):
            self.assertNotIn(banned, code, f"세는 대신 {banned} 로 비켜갔다")

    def test_this_repository_is_not_pre_adapted_to_the_proposal(self) -> None:
        """**제안이 할 일을 저장소가 미리 해 두지 않았다.**

        미리 해 두면 "적용해도 아무것도 안 깨진다" 가 참처럼 보인다 — 참이 아니라
        **이미 치른 것**인데. 2차 리뷰의 반려 사유가 이것이었다.
        """
        target = REPO_ROOT / "tests" / "test_company_contracts.py"
        body = target.read_text(encoding="utf-8")
        if fully_applied():
            self.assertIn("len(contracts.ALL_TYPES), 10", body)
            return
        self.assertIn("self.assertEqual(len(contracts.ALL_TYPES), 8)", body,
                      "미적용 트리인데 타입 수를 정확히 세지 않는다")
        self.assertNotIn("assertGreaterEqual(len(contracts.ALL_TYPES)", body)
        self.assertNotIn('hasattr(contracts, "RESEARCH_PLAN")', body,
                         "제안이 만들 타입을 시험이 미리 알고 있다")

    def test_the_applied_tree_keeps_the_contract_suite_green(self) -> None:
        """적용이 기존 계약 시험을 깨뜨리지 않는다."""
        if fully_applied():
            self.skipTest("이미 적용본이다")
        copy = self.applied_copy()
        done = subprocess.run(
            ["python", "-m", "unittest", "tests.test_company_contracts", "-q"],
            cwd=copy, capture_output=True, text=True)
        self.assertEqual(done.returncode, 0,
                         f"적용본에서 계약 시험이 깨진다:\n{done.stderr[-1500:]}")


if __name__ == "__main__":
    unittest.main()
